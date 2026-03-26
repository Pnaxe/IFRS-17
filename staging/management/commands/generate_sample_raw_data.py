"""
Management command to generate sample raw contract and claim data with real-world inconsistencies
"""

import random
from decimal import Decimal
from datetime import date, timedelta, datetime
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_tenants.utils import tenant_context
from django.utils import timezone
from tenants.models import Tenant
from staging.models import (
    RawContract, RawClaim, RawDataImport, ValuationPeriod,
    LineOfBusiness, Currency
)


class Command(BaseCommand):
    help = 'Generate sample raw contract and claim data with real-world inconsistencies (tenant-aware)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant',
            type=str,
            help='Tenant schema name to generate data for (required if not in tenant context)'
        )
        parser.add_argument(
            '--all-tenants',
            action='store_true',
            help='Generate data for all active tenants'
        )
        parser.add_argument(
            '--list-tenants',
            action='store_true',
            help='List all available tenants and exit'
        )
        parser.add_argument(
            '--contracts',
            type=int,
            default=10000,
            help='Number of contracts to generate (default: 10000)'
        )
        parser.add_argument(
            '--claims-ratio',
            type=float,
            default=0.35,
            help='Ratio of contracts that will have claims (default: 0.35 = 35%%)'
        )
        parser.add_argument(
            '--valuation-period',
            type=str,
            help='Valuation period identifier (year-quarter or year-month). If not provided, uses most recent period or creates one.'
        )
        parser.add_argument(
            '--missing-fields-ratio',
            type=float,
            default=0.15,
            help='Ratio of records with missing/null fields to simulate real-world inconsistencies (default: 0.15 = 15%%)'
        )
        parser.add_argument(
            '--batch-size',
            type=int,
            default=500,
            help='Number of records to create per batch (default: 500)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be generated without actually creating data'
        )

    def handle(self, *args, **options):
        list_tenants = options.get('list_tenants', False)
        
        # If --list-tenants is specified, show tenants and exit
        if list_tenants:
            self.list_tenants()
            return
        
        tenant_schema = options.get('tenant')
        all_tenants = options.get('all_tenants', False)
        num_contracts = options['contracts']
        claims_ratio = options['claims_ratio']
        valuation_period_id = options.get('valuation_period')
        missing_fields_ratio = options['missing_fields_ratio']
        batch_size = options['batch_size']
        dry_run = options['dry_run']

        if dry_run:
            self.stdout.write(self.style.WARNING('DRY RUN MODE - No data will be created'))

        # Determine which tenants to process
        if all_tenants:
            tenants = Tenant.objects.filter(is_active=True)
            if not tenants.exists():
                self.stdout.write(self.style.WARNING('No active tenants found.'))
                return
        elif tenant_schema:
            try:
                tenants = [Tenant.objects.get(schema_name=tenant_schema)]
            except Tenant.DoesNotExist:
                raise CommandError(f'Tenant with schema "{tenant_schema}" not found.')
        else:
            # Try to get current tenant from context
            from django.db import connection
            if hasattr(connection, 'schema_name') and connection.schema_name:
                try:
                    tenants = [Tenant.objects.get(schema_name=connection.schema_name)]
                except Tenant.DoesNotExist:
                    raise CommandError(
                        f'Current tenant schema "{connection.schema_name}" not found. '
                        'Use --tenant or --all-tenants to specify tenant(s).'
                    )
            else:
                raise CommandError(
                    'No tenant context found. Use --tenant or --all-tenants to specify tenant(s).'
                )

        # Process each tenant
        for tenant in tenants:
            self.stdout.write(self.style.WARNING(f'\n{"="*60}'))
            self.stdout.write(self.style.WARNING(f'Processing tenant: {tenant.name} ({tenant.schema_name})'))
            self.stdout.write(self.style.WARNING(f'{"="*60}\n'))

            with tenant_context(tenant):
                try:
                    # Get or create valuation period
                    valuation_period = self.get_or_create_valuation_period(valuation_period_id)
                    
                    # Get system user for audit fields
                    system_user = self.get_system_user()
                    
                    # Get or create LOBs and currencies
                    lobs = self.get_or_create_lobs()
                    currencies = self.get_or_create_currencies()
                    
                    if dry_run:
                        self.stdout.write(f'Would generate:')
                        self.stdout.write(f'  - {num_contracts:,} contracts')
                        self.stdout.write(f'  - ~{int(num_contracts * claims_ratio):,} claims')
                        self.stdout.write(f'  - Using {len(lobs)} LOBs')
                        self.stdout.write(f'  - Using {len(currencies)} currencies')
                        self.stdout.write(f'  - Missing fields ratio: {missing_fields_ratio*100:.1f}%')
                        continue
                    
                    # Create import session
                    import_session = RawDataImport.objects.create(
                        source_system='SAMPLE_DATA_GENERATOR',
                        file_name=f'sample_data_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx',
                        status='COMPLETED',
                        valuation_period=valuation_period,
                        total_records=num_contracts,
                        imported_records=0,
                        error_count=0,
                        created_by=system_user,
                        updated_by=system_user,
                    )
                    
                    # Generate contracts
                    self.stdout.write(f'Generating {num_contracts:,} contracts...')
                    contracts = self.generate_contracts(
                        num_contracts, lobs, currencies, import_session,
                        valuation_period, missing_fields_ratio, batch_size, system_user
                    )
                    
                    # Generate claims
                    num_claims = int(num_contracts * claims_ratio)
                    self.stdout.write(f'Generating {num_claims:,} claims...')
                    claims = self.generate_claims(
                        num_claims, contracts, lobs, currencies, import_session,
                        valuation_period, missing_fields_ratio, batch_size, system_user
                    )
                    
                    # Update import session
                    import_session.imported_records = len(contracts) + len(claims)
                    import_session.save(update_fields=['imported_records'])
                    
                    self.stdout.write(self.style.SUCCESS(
                        f'\nSuccessfully generated for {tenant.name}:'
                        f'\n  - {len(contracts):,} contracts'
                        f'\n  - {len(claims):,} claims'
                        f'\n  - Import session: {import_session.id}\n'
                    ))
                    
                except Exception as e:
                    self.stdout.write(self.style.ERROR(f'Error generating data for {tenant.name}: {str(e)}'))
                    import traceback
                    self.stdout.write(traceback.format_exc())
                    raise CommandError(f'Generation failed for {tenant.name}: {str(e)}')

        if all_tenants or len(tenants) > 1:
            self.stdout.write(self.style.SUCCESS('\n' + '='*60))
            self.stdout.write(self.style.SUCCESS('Completed processing all tenants.'))
            self.stdout.write(self.style.SUCCESS('='*60))

    def list_tenants(self):
        """List all available tenants"""
        from tenants.models import Domain
        
        tenants = Tenant.objects.all().order_by('name', 'schema_name')
        
        if not tenants.exists():
            self.stdout.write(self.style.WARNING('No tenants found in the system.'))
            return
        
        self.stdout.write(self.style.SUCCESS('\n' + '='*80))
        self.stdout.write(self.style.SUCCESS('Available Tenants'))
        self.stdout.write(self.style.SUCCESS('='*80))
        self.stdout.write(f'\n{"Name":<30} {"Schema Name":<30} {"Status":<10} {"Domain":<20}')
        self.stdout.write('-' * 80)
        
        for tenant in tenants:
            status = self.style.SUCCESS('ACTIVE') if tenant.is_active else self.style.ERROR('INACTIVE')
            # Get primary domain for tenant
            try:
                primary_domain = Domain.objects.filter(tenant=tenant, is_primary=True).first()
                domain = str(primary_domain.domain) if primary_domain else 'N/A'
            except:
                domain = 'N/A'
            self.stdout.write(f'{tenant.name:<30} {tenant.schema_name:<30} {status:<10} {domain:<20}')
        
        active_count = tenants.filter(is_active=True).count()
        total_count = tenants.count()
        
        self.stdout.write('-' * 80)
        self.stdout.write(f'\nTotal: {total_count} tenant(s) ({active_count} active, {total_count - active_count} inactive)')
        self.stdout.write('\nUsage examples:')
        self.stdout.write(f'  python manage.py generate_sample_raw_data --tenant <schema_name>')
        self.stdout.write(f'  python manage.py generate_sample_raw_data --all-tenants')
        self.stdout.write(self.style.SUCCESS('='*80 + '\n'))

    def get_system_user(self):
        """Get or create a system user for audit fields"""
        from django.contrib.auth import get_user_model
        User = get_user_model()
        
        try:
            user = User.objects.filter(is_superuser=True).first() or User.objects.first()
            if not user:
                raise CommandError(
                    'No users found in the system. Please create a user first. '
                    'created_by field is required for all records.'
                )
            return user
        except Exception as e:
            raise CommandError(f'Error getting system user: {str(e)}')

    def get_or_create_valuation_period(self, period_id=None):
        """Get or create a valuation period"""
        if period_id:
            # Try to parse period_id (format: "2024-Q1" or "2024-03")
            parts = period_id.split('-')
            if len(parts) == 2:
                year = int(parts[0])
                if parts[1].startswith('Q'):
                    quarter = int(parts[1][1:])
                    try:
                        return ValuationPeriod.objects.get(year=year, quarter=quarter)
                    except ValuationPeriod.DoesNotExist:
                        pass
                else:
                    month = int(parts[1])
                    try:
                        return ValuationPeriod.objects.get(year=year, month=month)
                    except ValuationPeriod.DoesNotExist:
                        pass
        
        # Get most recent period or create a default one
        period = ValuationPeriod.objects.order_by('-year', '-quarter', '-month').first()
        if not period:
            # Create a default period for current year Q4
            from datetime import date
            today = date.today()
            period_start = date(today.year, 10, 1)
            period_end = date(today.year, 12, 31)
            period = ValuationPeriod.objects.create(
                year=today.year,
                quarter=4,
                period_start=period_start,
                period_end=period_end,
                is_year_end=False,
                status='DRAFT',
            )
        return period

    def get_or_create_lobs(self):
        """Get or create common lines of business"""
        lobs_data = [
            {'code': 'MOTOR', 'name': 'Motor Insurance'},
            {'code': 'FIRE', 'name': 'Fire Insurance'},
            {'code': 'ENGINEERING', 'name': 'Engineering Insurance'},
            {'code': 'MARINE', 'name': 'Marine Insurance'},
            {'code': 'ACCIDENT', 'name': 'Accident Insurance'},
            {'code': 'AVIATION', 'name': 'Aviation Insurance'},
            {'code': 'LIABILITY', 'name': 'Liability Insurance'},
            {'code': 'HEALTH', 'name': 'Health Insurance'},
            {'code': 'LIFE', 'name': 'Life Insurance'},
            {'code': 'TRAVEL', 'name': 'Travel Insurance'},
        ]
        
        lobs = []
        system_user = self.get_system_user()
        for lob_data in lobs_data:
            lob, _ = LineOfBusiness.objects.get_or_create(
                code=lob_data['code'],
                defaults={
                    'name': lob_data['name'],
                    'zicarp_risk_margin': Decimal(str(random.uniform(10, 25))),
                    'created_by': system_user,
                    'updated_by': system_user,
                }
            )
            lobs.append(lob)
        return lobs

    def get_or_create_currencies(self):
        """Get or create currencies (USD and ZWL only)"""
        currencies_data = [
            {'code': 'USD', 'name': 'US Dollar', 'symbol': '$'},
            {'code': 'ZWL', 'name': 'Zimbabwean Dollar', 'symbol': 'Z$'},
        ]
        
        currencies = []
        system_user = self.get_system_user()
        for curr_data in currencies_data:
            currency, _ = Currency.objects.get_or_create(
                code=curr_data['code'],
                defaults={
                    'name': curr_data['name'],
                    'symbol': curr_data['symbol'],
                    'created_by': system_user,
                    'updated_by': system_user,
                }
            )
            currencies.append(currency)
        return currencies

    def should_have_missing_field(self, missing_fields_ratio):
        """Determine if a field should be missing based on ratio"""
        return random.random() < missing_fields_ratio

    def generate_contract_number(self, lob_code, index):
        """Generate a realistic contract number"""
        # Sometimes return empty (missing field)
        if random.random() < 0.05:  # 5% have no contract number
            return ''
        
        # Various formats
        formats = [
            f"{lob_code}-{index:06d}",
            f"POL-{random.randint(100000, 999999)}",
            f"CNT-{random.randint(2020, 2024)}-{random.randint(1000, 9999)}",
            f"{lob_code}{random.randint(100000, 999999)}",
        ]
        return random.choice(formats)

    def generate_contracts(self, num_contracts, lobs, currencies, import_session,
                          valuation_period, missing_fields_ratio, batch_size, system_user):
        """Generate sample contracts with inconsistencies"""
        contracts = []
        today = date.today()
        period_start = valuation_period.period_start
        period_end = valuation_period.period_end
        
        # Distribute contracts across LOBs (weighted)
        lob_weights = [0.25, 0.20, 0.15, 0.12, 0.10, 0.08, 0.05, 0.03, 0.01, 0.01]
        lob_distribution = random.choices(lobs, weights=lob_weights[:len(lobs)], k=num_contracts)
        
        # Distribute across currencies (USD most common, then ZWL)
        currency_weights = [0.70, 0.30]  # 70% USD, 30% ZWL
        currency_distribution = random.choices(currencies, weights=currency_weights, k=num_contracts)
        
        for i in range(num_contracts):
            lob = lob_distribution[i]
            currency = currency_distribution[i]
            
            # Determine if dates should be present
            has_inception = not self.should_have_missing_field(missing_fields_ratio * 1.5)
            has_expiry = not self.should_have_missing_field(missing_fields_ratio * 1.2)
            has_issue = not self.should_have_missing_field(missing_fields_ratio * 2)
            
            # Generate dates if needed
            if has_inception:
                # Inception can be before or during period
                days_before = random.randint(0, 730)  # Up to 2 years before
                inception_date = period_start - timedelta(days=days_before)
            else:
                inception_date = None
            
            if has_expiry and inception_date:
                # For PAA eligibility, contracts must not be greater than 1 year
                # Generate durations: 1 quarter (90 days), 2 quarters (180 days), or 1 year (365 days)
                policy_duration = random.choice([90, 180, 365])  # 1 quarter, 2 quarters, or 1 year
                expiry_date = inception_date + timedelta(days=policy_duration)
            else:
                expiry_date = None
            
            if has_issue and inception_date:
                # Issue date is usually same as or slightly before inception
                issue_date = inception_date - timedelta(days=random.randint(0, 30))
            else:
                issue_date = None
            
            # Generate premium amount (realistic ranges)
            premium_ranges = {
                'MOTOR': (500, 5000),
                'FIRE': (1000, 20000),
                'ENGINEERING': (5000, 100000),
                'MARINE': (2000, 50000),
                'ACCIDENT': (300, 3000),
                'AVIATION': (10000, 500000),
                'LIABILITY': (1000, 15000),
                'HEALTH': (200, 2000),
                'LIFE': (500, 10000),
                'TRAVEL': (50, 500),
            }
            min_premium, max_premium = premium_ranges.get(lob.code, (500, 5000))
            premium_amount = Decimal(str(random.uniform(min_premium, max_premium))).quantize(Decimal('0.01'))
            
            # Sometimes premium is missing
            if self.should_have_missing_field(missing_fields_ratio):
                premium_amount = None
            
            # Generate commission paid (typically 5-20% of premium)
            if premium_amount and not self.should_have_missing_field(missing_fields_ratio * 1.5):
                commission_rate = random.uniform(0.05, 0.20)  # 5% to 20%
                commission_paid = (premium_amount * Decimal(str(commission_rate))).quantize(Decimal('0.01'))
            else:
                commission_paid = None
            
            # Generate reinsurance premium ceded (typically 10-40% of premium)
            if premium_amount and not self.should_have_missing_field(missing_fields_ratio * 2):
                ri_premium_rate = random.uniform(0.10, 0.40)  # 10% to 40%
                reinsurance_premium_ceded = (premium_amount * Decimal(str(ri_premium_rate))).quantize(Decimal('0.01'))
            else:
                reinsurance_premium_ceded = None
            
            # Generate reinsurance commission received (typically 5-15% of reinsurance premium)
            if reinsurance_premium_ceded and not self.should_have_missing_field(missing_fields_ratio * 2.5):
                ri_commission_rate = random.uniform(0.05, 0.15)  # 5% to 15%
                reinsurance_commission_received = (reinsurance_premium_ceded * Decimal(str(ri_commission_rate))).quantize(Decimal('0.01'))
            else:
                reinsurance_commission_received = None
            
            contract = RawContract(
                raw_import=import_session,
                contract_number=self.generate_contract_number(lob.code, i+1),
                line_of_business_code=lob.code if not self.should_have_missing_field(missing_fields_ratio * 0.3) else '',
                line_of_business_name=lob.name if not self.should_have_missing_field(missing_fields_ratio * 0.4) else '',
                inception_date=inception_date,
                expiry_date=expiry_date,
                issue_date=issue_date,
                premium_amount=premium_amount,
                commission_paid=commission_paid,
                reinsurance_premium_ceded=reinsurance_premium_ceded,
                reinsurance_commission_received=reinsurance_commission_received,
                currency_code=currency.code if not self.should_have_missing_field(missing_fields_ratio * 0.2) else '',
                created_by=system_user,
                updated_by=system_user,
            )
            contracts.append(contract)
            
            # Batch insert
            if len(contracts) >= batch_size:
                RawContract.objects.bulk_create(contracts)
                self.stdout.write(f'  Created {len(contracts)} contracts (total: {i+1:,}/{num_contracts:,})')
                contracts = []
        
        # Insert remaining
        if contracts:
            RawContract.objects.bulk_create(contracts)
            self.stdout.write(f'  Created {len(contracts)} contracts (total: {num_contracts:,})')
        
        # Return all created contracts for claim generation
        return list(RawContract.objects.filter(raw_import=import_session))

    def generate_claims(self, num_claims, contracts, lobs, currencies, import_session,
                       valuation_period, missing_fields_ratio, batch_size, system_user):
        """Generate sample claims with inconsistencies"""
        claims = []
        period_start = valuation_period.period_start
        period_end = valuation_period.period_end
        
        # Select contracts that will have claims (some may have multiple)
        contracts_with_claims = random.sample(contracts, min(num_claims, len(contracts)))
        
        # Distribute remaining claims across contracts that already have claims
        for i in range(num_claims):
            if i < len(contracts_with_claims):
                contract = contracts_with_claims[i]
            else:
                # Some contracts have multiple claims
                contract = random.choice(contracts_with_claims)
            
            # Determine which dates should be present
            has_claim_date = not self.should_have_missing_field(missing_fields_ratio * 0.8)
            has_reported = not self.should_have_missing_field(missing_fields_ratio * 1.2)
            has_paid = not self.should_have_missing_field(missing_fields_ratio * 1.5)
            has_settlement = not self.should_have_missing_field(missing_fields_ratio * 2)
            
            # Generate dates
            if has_claim_date:
                # Claim date is usually during or before the period
                days_before = random.randint(0, 365)
                claim_date = period_end - timedelta(days=days_before)
                if claim_date < period_start:
                    claim_date = period_start + timedelta(days=random.randint(0, (period_end - period_start).days))
            else:
                claim_date = None
            
            if has_reported and claim_date:
                # Reported date is usually same day or a few days after claim
                reported_date = claim_date + timedelta(days=random.randint(0, 30))
            else:
                reported_date = None
            
            if has_paid and claim_date:
                # Paid date is usually after claim date
                paid_date = claim_date + timedelta(days=random.randint(1, 180))
                if paid_date > period_end:
                    paid_date = None  # Not paid yet
            else:
                paid_date = None
            
            if has_settlement and paid_date:
                settlement_date = paid_date
            else:
                settlement_date = None
            
            # Generate amounts
            # Claim amount is usually higher than paid amount
            claim_amount = Decimal(str(random.uniform(100, 50000))).quantize(Decimal('0.01'))
            if self.should_have_missing_field(missing_fields_ratio):
                claim_amount = None
            
            if paid_date and claim_amount:
                # Paid amount is usually 60-100% of claim amount
                paid_ratio = random.uniform(0.6, 1.0)
                paid_amount = (claim_amount * Decimal(str(paid_ratio))).quantize(Decimal('0.01'))
            else:
                paid_amount = None if self.should_have_missing_field(missing_fields_ratio) else Decimal('0')
            
            if claim_amount and (not paid_date or paid_amount < claim_amount):
                # Reserved amount is the difference
                reserved_amount = (claim_amount - (paid_amount or Decimal('0'))).quantize(Decimal('0.01'))
            else:
                reserved_amount = None if self.should_have_missing_field(missing_fields_ratio) else Decimal('0')
            
            # Use contract's LOB and currency, but sometimes they're missing
            lob_code = contract.line_of_business_code if contract.line_of_business_code and not self.should_have_missing_field(missing_fields_ratio * 0.3) else ''
            lob_name = contract.line_of_business_name if contract.line_of_business_name and not self.should_have_missing_field(missing_fields_ratio * 0.4) else ''
            currency_code = contract.currency_code if contract.currency_code and not self.should_have_missing_field(missing_fields_ratio * 0.2) else ''
            
            # Generate claim number
            claim_number = f"CLM-{random.randint(100000, 999999)}-{i+1:04d}"
            
            claim = RawClaim(
                raw_import=import_session,
                claim_number=claim_number,
                contract_number=contract.contract_number if not self.should_have_missing_field(missing_fields_ratio * 0.4) else '',
                line_of_business_code=lob_code,
                line_of_business_name=lob_name,
                claim_date=claim_date,
                reported_date=reported_date,
                paid_date=paid_date,
                settlement_date=settlement_date,
                claim_amount=claim_amount,
                paid_amount=paid_amount,
                reserved_amount=reserved_amount,
                currency_code=currency_code,
                created_by=system_user,
                updated_by=system_user,
            )
            claims.append(claim)
            
            # Batch insert
            if len(claims) >= batch_size:
                RawClaim.objects.bulk_create(claims)
                self.stdout.write(f'  Created {len(claims)} claims (total: {i+1:,}/{num_claims:,})')
                claims = []
        
        # Insert remaining
        if claims:
            RawClaim.objects.bulk_create(claims)
            self.stdout.write(f'  Created {len(claims)} claims (total: {num_claims:,})')
        
        return list(RawClaim.objects.filter(raw_import=import_session))

