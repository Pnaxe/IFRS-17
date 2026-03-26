from decimal import Decimal
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.db import transaction
from django_tenants.utils import tenant_context
from tenants.models import Tenant
from core.models import Currency
from valuations.models import ChartOfAccounts

User = get_user_model()


class Command(BaseCommand):
    help = 'Create sample chart of accounts for all tenants'

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant',
            type=str,
            help='Specific tenant schema name to create accounts for (if not provided, creates for all tenants)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be created without actually creating accounts'
        )
        parser.add_argument(
            '--overwrite',
            action='store_true',
            help='Delete existing accounts and create new ones'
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
        tenant_name = options.get('tenant')
        dry_run = options['dry_run']
        overwrite = options['overwrite']

        if tenant_name:
            # Process specific tenant
            try:
                tenant = Tenant.objects.get(schema_name=tenant_name)
                self.process_tenant(tenant, dry_run, overwrite)
            except Tenant.DoesNotExist:
                self.stdout.write(
                    self.style.ERROR(f'Tenant "{tenant_name}" does not exist')
                )
        else:
            # Process all tenants
            tenants = Tenant.objects.exclude(schema_name='public')
            total_tenants = tenants.count()
            
            self.stdout.write(
                self.style.SUCCESS(f'Found {total_tenants} tenants to process')
            )
            
            for i, tenant in enumerate(tenants, 1):
                self.stdout.write(
                    f'Processing tenant {i}/{total_tenants}: {tenant.name} ({tenant.schema_name})'
                )
                self.process_tenant(tenant, dry_run, overwrite)

    def process_tenant(self, tenant, dry_run, overwrite):
        """Process a single tenant to create chart of accounts"""
        with tenant_context(tenant):
            try:
                # Check if accounts already exist
                existing_accounts = ChartOfAccounts.objects.count()
                
                if existing_accounts > 0 and not overwrite:
                    self.stdout.write(
                        self.style.WARNING(
                            f'  Tenant {tenant.name} already has {existing_accounts} accounts. '
                            f'Use --overwrite to replace them.'
                        )
                    )
                    return
                
                if overwrite and existing_accounts > 0:
                    if not dry_run:
                        ChartOfAccounts.objects.all().delete()
                    self.stdout.write(
                        self.style.WARNING(
                            f'  Deleted {existing_accounts} existing accounts for {tenant.name}'
                        )
                    )
                
                # Get default currency (USD or first available)
                try:
                    currency = Currency.objects.get(code='USD')
                except Currency.DoesNotExist:
                    currency = Currency.objects.first()
                    if not currency:
                        self.stdout.write(
                            self.style.ERROR(
                                f'  No currency found for tenant {tenant.name}. Skipping.'
                            )
                        )
                        return
                
                # Get system user for audit fields
                system_user = self.get_system_user()
                
                # Create sample accounts
                accounts_created = self.create_sample_accounts(currency, system_user, dry_run)
                
                if dry_run:
                    self.stdout.write(
                        self.style.SUCCESS(
                            f'  [DRY RUN] Would create {accounts_created} accounts for {tenant.name}'
                        )
                    )
                else:
                    self.stdout.write(
                        self.style.SUCCESS(
                            f'  Created {accounts_created} accounts for {tenant.name}'
                        )
                    )
                    
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(
                        f'  Error processing tenant {tenant.name}: {str(e)}'
                    )
                )

    def create_sample_accounts(self, currency, system_user, dry_run):
        """Create sample chart of accounts"""
        accounts_data = [
            # ASSETS
            {
                'account_code': '1000',
                'account_name': 'Cash and Cash Equivalents',
                'account_type': 'ASSET',
                'account_category': 'CASH_AND_EQUIVALENTS',
                'appears_in_balance_sheet': True,
                'appears_in_cash_flow': True,
            },
            {
                'account_code': '1100',
                'account_name': 'Short-term Investments',
                'account_type': 'ASSET',
                'account_category': 'INVESTMENTS',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '1200',
                'account_name': 'Accounts Receivable',
                'account_type': 'ASSET',
                'account_category': 'CURRENT_ASSETS',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '1300',
                'account_name': 'Prepaid Expenses',
                'account_type': 'ASSET',
                'account_category': 'CURRENT_ASSETS',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '1400',
                'account_name': 'Property, Plant & Equipment',
                'account_type': 'ASSET',
                'account_category': 'PROPERTY_PLANT_EQUIPMENT',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '1500',
                'account_name': 'Insurance Contract Assets',
                'account_type': 'ASSET',
                'account_category': 'INSURANCE_CONTRACT_ASSETS',
                'appears_in_balance_sheet': True,
                'is_ifrs17_account': True,
                'ifrs17_component': 'LRC',
            },
            {
                'account_code': '1600',
                'account_name': 'Reinsurance Contract Assets',
                'account_type': 'ASSET',
                'account_category': 'REINSURANCE_CONTRACT_ASSETS',
                'appears_in_balance_sheet': True,
                'is_ifrs17_account': True,
                'ifrs17_component': 'LRC',
            },
            {
                'account_code': '1700',
                'account_name': 'Deferred Tax Assets',
                'account_type': 'ASSET',
                'account_category': 'DEFERRED_TAX_ASSETS',
                'appears_in_balance_sheet': True,
            },
            
            # LIABILITIES
            {
                'account_code': '2000',
                'account_name': 'Accounts Payable',
                'account_type': 'LIABILITY',
                'account_category': 'CURRENT_LIABILITIES',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '2100',
                'account_name': 'Accrued Expenses',
                'account_type': 'LIABILITY',
                'account_category': 'CURRENT_LIABILITIES',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '2200',
                'account_name': 'Short-term Borrowings',
                'account_type': 'LIABILITY',
                'account_category': 'BORROWINGS',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '2300',
                'account_name': 'Long-term Debt',
                'account_type': 'LIABILITY',
                'account_category': 'NON_CURRENT_LIABILITIES',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '2400',
                'account_name': 'Insurance Contract Liabilities',
                'account_type': 'LIABILITY',
                'account_category': 'INSURANCE_CONTRACT_LIABILITIES',
                'appears_in_balance_sheet': True,
                'is_ifrs17_account': True,
                'ifrs17_component': 'LRC',
            },
            {
                'account_code': '2500',
                'account_name': 'Liability for Incurred Claims',
                'account_type': 'LIABILITY',
                'account_category': 'INSURANCE_CONTRACT_LIABILITIES',
                'appears_in_balance_sheet': True,
                'is_ifrs17_account': True,
                'ifrs17_component': 'LIC',
            },
            {
                'account_code': '2600',
                'account_name': 'Deferred Tax Liabilities',
                'account_type': 'LIABILITY',
                'account_category': 'DEFERRED_TAX_LIABILITIES',
                'appears_in_balance_sheet': True,
            },
            
            # EQUITY
            {
                'account_code': '3000',
                'account_name': 'Share Capital',
                'account_type': 'EQUITY',
                'account_category': 'SHARE_CAPITAL',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '3100',
                'account_name': 'Retained Earnings',
                'account_type': 'EQUITY',
                'account_category': 'RETAINED_EARNINGS',
                'appears_in_balance_sheet': True,
            },
            {
                'account_code': '3200',
                'account_name': 'Other Comprehensive Income',
                'account_type': 'EQUITY',
                'account_category': 'ACCUMULATED_OCI',
                'appears_in_balance_sheet': True,
                'appears_in_oci': True,
            },
            
            # REVENUE
            {
                'account_code': '4000',
                'account_name': 'Insurance Revenue',
                'account_type': 'REVENUE',
                'account_category': 'INSURANCE_REVENUE',
                'appears_in_profit_loss': True,
                'is_ifrs17_account': True,
                'ifrs17_component': 'CSM',
            },
            {
                'account_code': '4100',
                'account_name': 'Investment Income',
                'account_type': 'REVENUE',
                'account_category': 'INVESTMENT_INCOME',
                'appears_in_profit_loss': True,
            },
            {
                'account_code': '4200',
                'account_name': 'Other Revenue',
                'account_type': 'REVENUE',
                'account_category': 'OTHER_REVENUE',
                'appears_in_profit_loss': True,
            },
            
            # EXPENSES
            {
                'account_code': '5000',
                'account_name': 'Insurance Service Expenses',
                'account_type': 'EXPENSE',
                'account_category': 'INSURANCE_SERVICE_EXPENSES',
                'appears_in_profit_loss': True,
                'is_ifrs17_account': True,
                'ifrs17_component': 'RISK_ADJUSTMENT',
            },
            {
                'account_code': '5100',
                'account_name': 'Claims Expenses',
                'account_type': 'EXPENSE',
                'account_category': 'CLAIMS_EXPENSES',
                'appears_in_profit_loss': True,
                'is_ifrs17_account': True,
                'ifrs17_component': 'LIC',
            },
            {
                'account_code': '5200',
                'account_name': 'Acquisition Expenses',
                'account_type': 'EXPENSE',
                'account_category': 'ACQUISITION_EXPENSES',
                'appears_in_profit_loss': True,
                'is_ifrs17_account': True,
                'ifrs17_component': 'ACQUISITION_CASHFLOWS',
            },
            {
                'account_code': '5300',
                'account_name': 'Administrative Expenses',
                'account_type': 'EXPENSE',
                'account_category': 'ADMINISTRATIVE_EXPENSES',
                'appears_in_profit_loss': True,
            },
            {
                'account_code': '5400',
                'account_name': 'Finance Costs',
                'account_type': 'EXPENSE',
                'account_category': 'FINANCE_COSTS',
                'appears_in_profit_loss': True,
            },
        ]
        
        accounts_created = 0
        
        for account_data in accounts_data:
            # Remove computed properties from account_data if they exist
            computed_fields = ['level', 'appears_in_balance_sheet', 'appears_in_income_statement', 
                             'appears_in_oci', 'appears_in_profit_loss', 'is_ifrs17_account', 'normal_balance']
            for field in computed_fields:
                account_data.pop(field, None)
            
            # Set default values for actual database fields only
            account_data.setdefault('currency', currency)
            account_data.setdefault('is_active', True)
            account_data.setdefault('allow_posting', True)
            account_data.setdefault('is_system_account', False)
            account_data.setdefault('appears_in_cash_flow', False)
            account_data.setdefault('ifrs17_component', 'NONE')
            account_data.setdefault('created_by', system_user)
            account_data.setdefault('updated_by', system_user)
            
            if not dry_run:
                with transaction.atomic():
                    ChartOfAccounts.objects.create(**account_data)
            
            accounts_created += 1
        
        return accounts_created