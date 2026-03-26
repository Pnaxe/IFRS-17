"""
Management command to create default currencies and exchange rates
"""

from decimal import Decimal
from datetime import date
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.contrib.auth import get_user_model
from django_tenants.utils import tenant_context
from tenants.models import Tenant
from staging.models import Currency, ExchangeRate, ValuationPeriod

User = get_user_model()


class Command(BaseCommand):
    help = 'Create default currencies and exchange rates for tenant(s)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant',
            type=str,
            help='Tenant schema name or name to create currencies for (required if not in tenant context)'
        )
        parser.add_argument(
            '--all-tenants',
            action='store_true',
            help='Create currencies for all active tenants'
        )
        parser.add_argument(
            '--overwrite',
            action='store_true',
            help='Overwrite existing currencies if they exist'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be created without actually creating it'
        )
        parser.add_argument(
            '--create-exchange-rates',
            action='store_true',
            help='Also create sample exchange rates for existing valuation periods'
        )
        parser.add_argument(
            '--base-currency',
            type=str,
            default='ZWL',
            help='Currency code to set as base currency (default: ZWL for Zimbabwe)'
        )

    def get_system_user(self):
        """Get or create system user for audit fields"""
        system_user, created = User.objects.get_or_create(
            username='system',
            defaults={
                'email': 'system@company.com',
                'first_name': 'System',
                'last_name': 'User',
                'is_active': True,
                'is_staff': False,
                'is_superuser': False
            }
        )
        if created:
            self.stdout.write(f'Created system user: {system_user.username}')
        return system_user

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        overwrite = options['overwrite']
        tenant_name = options.get('tenant')
        all_tenants = options.get('all_tenants', False)
        create_exchange_rates = options.get('create_exchange_rates', False)
        base_currency_code = options.get('base_currency', 'ZWL').upper()

        if dry_run:
            self.stdout.write(self.style.WARNING('DRY RUN MODE - No changes will be made'))

        system_user = self.get_system_user()

        # Determine which tenants to process
        if all_tenants:
            tenants = Tenant.objects.filter(is_active=True)
            if not tenants.exists():
                raise CommandError('No active tenants found')
            self.stdout.write(f'Processing {tenants.count()} tenant(s)...\n')
        elif tenant_name:
            try:
                # Try to find by schema_name first, then by name
                try:
                    tenant = Tenant.objects.get(schema_name=tenant_name)
                except Tenant.DoesNotExist:
                    tenant = Tenant.objects.get(name=tenant_name)
                tenants = [tenant]
            except Tenant.DoesNotExist:
                raise CommandError(f'Tenant "{tenant_name}" not found')
        else:
            # Check if we're already in a tenant context
            from django_tenants.utils import get_tenant
            try:
                tenant = get_tenant()
                tenants = [tenant]
                self.stdout.write(f'Using current tenant context: {tenant.name} ({tenant.schema_name})\n')
            except Exception:
                raise CommandError(
                    'No tenant specified and not in tenant context. '
                    'Use --tenant <schema_name> or --all-tenants'
                )

        # Process each tenant
        total_currencies_created = 0
        total_currencies_updated = 0
        total_exchange_rates_created = 0

        for tenant in tenants:
            self.stdout.write(
                self.style.SUCCESS(f'\n{"="*60}')
            )
            self.stdout.write(
                self.style.SUCCESS(f'Processing tenant: {tenant.name} (Schema: {tenant.schema_name})')
            )
            self.stdout.write(
                self.style.SUCCESS(f'{"="*60}\n')
            )

            with tenant_context(tenant):
                currencies_created, currencies_updated = self.create_currencies_for_tenant(
                    tenant, system_user, dry_run, overwrite, base_currency_code
                )
                total_currencies_created += currencies_created
                total_currencies_updated += currencies_updated

                if create_exchange_rates:
                    exchange_rates_created = self.create_exchange_rates_for_tenant(
                        tenant, system_user, dry_run, base_currency_code
                    )
                    total_exchange_rates_created += exchange_rates_created

        # Summary
        if not dry_run:
            self.stdout.write(
                self.style.SUCCESS(
                    f'\n{"="*60}'
                )
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f'Successfully created {total_currencies_created} and updated {total_currencies_updated} currency(ies)'
                )
            )
            if create_exchange_rates:
                self.stdout.write(
                    self.style.SUCCESS(
                        f'Successfully created {total_exchange_rates_created} exchange rate(s)'
                    )
                )
        else:
            self.stdout.write(
                self.style.WARNING(
                    f'\nWould create {total_currencies_created} and update {total_currencies_updated} currency(ies)'
                )
            )
            if create_exchange_rates:
                self.stdout.write(
                    self.style.WARNING(
                        f'Would create {total_exchange_rates_created} exchange rate(s)'
                    )
                )

    def create_currencies_for_tenant(self, tenant, system_user, dry_run, overwrite, base_currency_code):
        """Create currencies for a specific tenant"""
        
        # Default currencies for Zimbabwean context
        # Zimbabwe uses multiple currencies, with USD and ZWL being primary
        default_currencies = [
            {
                'code': 'ZWL',
                'name': 'Zimbabwean Dollar',
                'symbol': 'Z$',
                'numeric_code': '932',
                'decimal_places': 2,
                'is_base_currency': False,  # Will be set based on base_currency_code
                'is_presentation_currency': False,
                'country': 'Zimbabwe',
                'description': 'Zimbabwean Dollar - Official currency of Zimbabwe (reintroduced in 2019)'
            },
            {
                'code': 'USD',
                'name': 'US Dollar',
                'symbol': '$',
                'numeric_code': '840',
                'decimal_places': 2,
                'is_base_currency': False,
                'is_presentation_currency': False,
                'country': 'United States',
                'description': 'US Dollar - Widely used in Zimbabwe for transactions and as functional currency'
            },
            {
                'code': 'ZAR',
                'name': 'South African Rand',
                'symbol': 'R',
                'numeric_code': '710',
                'decimal_places': 2,
                'is_base_currency': False,
                'is_presentation_currency': False,
                'country': 'South Africa',
                'description': 'South African Rand - Important regional currency for Zimbabwe trade'
            },
            {
                'code': 'EUR',
                'name': 'Euro',
                'symbol': '€',
                'numeric_code': '978',
                'decimal_places': 2,
                'is_base_currency': False,
                'is_presentation_currency': False,
                'country': 'European Union',
                'description': 'Euro - Used for international transactions with European partners'
            },
            {
                'code': 'GBP',
                'name': 'British Pound',
                'symbol': '£',
                'numeric_code': '826',
                'decimal_places': 2,
                'is_base_currency': False,
                'is_presentation_currency': False,
                'country': 'United Kingdom',
                'description': 'British Pound Sterling - Historical ties and trade currency'
            },
            {
                'code': 'BWP',
                'name': 'Botswana Pula',
                'symbol': 'P',
                'numeric_code': '072',
                'decimal_places': 2,
                'is_base_currency': False,
                'is_presentation_currency': False,
                'country': 'Botswana',
                'description': 'Botswana Pula - Regional trading partner currency'
            },
            {
                'code': 'ZMW',
                'name': 'Zambian Kwacha',
                'symbol': 'ZK',
                'numeric_code': '967',
                'decimal_places': 2,
                'is_base_currency': False,
                'is_presentation_currency': False,
                'country': 'Zambia',
                'description': 'Zambian Kwacha - Regional trading partner currency'
            },
            {
                'code': 'MZN',
                'name': 'Mozambican Metical',
                'symbol': 'MT',
                'numeric_code': '943',
                'decimal_places': 2,
                'is_base_currency': False,
                'is_presentation_currency': False,
                'country': 'Mozambique',
                'description': 'Mozambican Metical - Regional trading partner currency'
            },
            {
                'code': 'CNY',
                'name': 'Chinese Yuan',
                'symbol': '¥',
                'numeric_code': '156',
                'decimal_places': 2,
                'is_base_currency': False,
                'is_presentation_currency': False,
                'country': 'China',
                'description': 'Chinese Yuan Renminbi - Important for trade with China'
            },
            {
                'code': 'INR',
                'name': 'Indian Rupee',
                'symbol': '₹',
                'numeric_code': '356',
                'decimal_places': 2,
                'is_base_currency': False,
                'is_presentation_currency': False,
                'country': 'India',
                'description': 'Indian Rupee - Trade currency with India'
            },
        ]

        # Set base currency
        for currency_data in default_currencies:
            if currency_data['code'] == base_currency_code:
                currency_data['is_base_currency'] = True
                currency_data['is_presentation_currency'] = True
                break
        else:
            # If base currency code not found, default to ZWL
            self.stdout.write(
                self.style.WARNING(
                    f'Base currency code "{base_currency_code}" not found in default currencies. Using ZWL as base.'
                )
            )
            for currency_data in default_currencies:
                if currency_data['code'] == 'ZWL':
                    currency_data['is_base_currency'] = True
                    currency_data['is_presentation_currency'] = True
                    break

        created_count = 0
        updated_count = 0

        with transaction.atomic():
            for currency_data in default_currencies:
                code = currency_data['code']
                
                # Check if currency already exists
                existing_currency = Currency.objects.filter(code=code).first()
                
                if existing_currency:
                    if overwrite:
                        if not dry_run:
                            # Update existing currency
                            for key, value in currency_data.items():
                                setattr(existing_currency, key, value)
                            existing_currency.updated_by = system_user
                            existing_currency.save()
                            updated_count += 1
                            self.stdout.write(
                                self.style.SUCCESS(
                                    f'  Updated: {code} - {currency_data["name"]}'
                                    f'{" (Base Currency)" if currency_data["is_base_currency"] else ""}'
                                )
                            )
                        else:
                            self.stdout.write(
                                self.style.WARNING(
                                    f'  Would update: {code} - {currency_data["name"]}'
                                    f'{" (Base Currency)" if currency_data["is_base_currency"] else ""}'
                                )
                            )
                    else:
                        self.stdout.write(
                            self.style.WARNING(f'  Skipped (already exists): {code} - {currency_data["name"]}')
                        )
                else:
                    if not dry_run:
                        # Create new currency
                        currency_data['created_by'] = system_user
                        currency_data['updated_by'] = system_user
                        currency = Currency.objects.create(**currency_data)
                        created_count += 1
                        self.stdout.write(
                            self.style.SUCCESS(
                                f'  Created: {code} - {currency_data["name"]}'
                                f'{" (Base Currency)" if currency_data["is_base_currency"] else ""}'
                            )
                        )
                    else:
                        self.stdout.write(
                            self.style.WARNING(
                                f'  Would create: {code} - {currency_data["name"]}'
                                f'{" (Base Currency)" if currency_data["is_base_currency"] else ""}'
                            )
                        )

        # Show base currency for this tenant
        try:
            base_currency = Currency.get_base_currency()
            if base_currency:
                self.stdout.write(
                    self.style.SUCCESS(f'\nBase currency for {tenant.name}: {base_currency.code} - {base_currency.name}')
                )
        except Exception:
            self.stdout.write(
                self.style.WARNING(f'\nNo base currency found for {tenant.name}')
            )

        return created_count, updated_count

    def create_exchange_rates_for_tenant(self, tenant, system_user, dry_run, base_currency_code):
        """Create sample exchange rates for existing valuation periods"""
        
        # Get base currency
        try:
            base_currency = Currency.objects.get(code=base_currency_code)
        except Currency.DoesNotExist:
            base_currency = Currency.get_base_currency()
            if not base_currency:
                self.stdout.write(
                    self.style.WARNING(
                        f'  No base currency found. Skipping exchange rate creation.'
                    )
                )
                return 0
        
        # Get all other currencies
        other_currencies = Currency.objects.exclude(code=base_currency.code).filter(is_active=True)
        
        if not other_currencies.exists():
            self.stdout.write(
                self.style.WARNING(
                    f'  No other currencies found. Skipping exchange rate creation.'
                )
            )
            return 0
        
        # Get all valuation periods
        valuation_periods = ValuationPeriod.objects.filter(is_active=True).order_by('-year', '-quarter')
        
        if not valuation_periods.exists():
            self.stdout.write(
                self.style.WARNING(
                    f'  No valuation periods found. Skipping exchange rate creation.'
                )
            )
            return 0
        
        # Sample exchange rates for Zimbabwean context (approximate rates - should be updated with real data)
        # Rates are: 1 unit of foreign currency = X units of base currency (ZWL)
        # Note: ZWL rates are highly volatile - these are example rates only
        # Actual rates should be obtained from Reserve Bank of Zimbabwe or market sources
        sample_rates = {
            'USD': Decimal('30.00000000'),   # 1 USD = ~30 ZWL (example rate - update with actual)
            'ZAR': Decimal('1.60000000'),     # 1 ZAR = ~1.6 ZWL (example rate)
            'EUR': Decimal('32.50000000'),   # 1 EUR = ~32.5 ZWL (example rate)
            'GBP': Decimal('38.00000000'),   # 1 GBP = ~38 ZWL (example rate)
            'BWP': Decimal('2.20000000'),    # 1 BWP = ~2.2 ZWL (example rate)
            'ZMW': Decimal('1.50000000'),    # 1 ZMW = ~1.5 ZWL (example rate)
            'MZN': Decimal('0.48000000'),    # 1 MZN = ~0.48 ZWL (example rate)
            'CNY': Decimal('4.20000000'),    # 1 CNY = ~4.2 ZWL (example rate)
            'INR': Decimal('0.36000000'),    # 1 INR = ~0.36 ZWL (example rate)
        }
        
        created_count = 0
        
        with transaction.atomic():
            for period in valuation_periods[:5]:  # Limit to last 5 periods
                for currency in other_currencies:
                    # Check if exchange rate already exists
                    existing_rate = ExchangeRate.objects.filter(
                        valuation_period=period,
                        from_currency=currency,
                        to_currency=base_currency,
                        rate_type='PERIOD_END'
                    ).first()
                    
                    if existing_rate:
                        self.stdout.write(
                            self.style.WARNING(
                                f'  Exchange rate already exists: {currency.code}/{base_currency.code} for {period}'
                            )
                        )
                        continue
                    
                    # Get rate from sample or use 1.0 as default
                    rate = sample_rates.get(currency.code, Decimal('1.00000000'))
                    
                    if not dry_run:
                        exchange_rate = ExchangeRate.objects.create(
                            valuation_period=period,
                            from_currency=currency,
                            to_currency=base_currency,
                            rate=rate,
                            effective_date=period.period_end,
                            rate_type='PERIOD_END',
                            data_source='Default Setup',
                            notes=f'Default exchange rate created by management command',
                            created_by=system_user,
                            updated_by=system_user
                        )
                        created_count += 1
                        self.stdout.write(
                            self.style.SUCCESS(
                                f'  Created: {currency.code}/{base_currency.code} = {rate} for {period}'
                            )
                        )
                    else:
                        self.stdout.write(
                            self.style.WARNING(
                                f'  Would create: {currency.code}/{base_currency.code} = {rate} for {period}'
                            )
                        )
        
        return created_count

