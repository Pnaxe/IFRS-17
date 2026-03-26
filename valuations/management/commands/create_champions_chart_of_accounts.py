from decimal import Decimal
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.db import transaction
from django_tenants.utils import tenant_context
from tenants.models import Tenant
from core.models import Currency, BusinessUnit
from valuations.models import ChartOfAccounts

User = get_user_model()


class Command(BaseCommand):
    help = 'Create chart of accounts for champions tenant based on the provided account structure'

    def add_arguments(self, parser):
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
        dry_run = options['dry_run']
        overwrite = options['overwrite']

        try:
            # Get the champions tenant
            tenant = Tenant.objects.get(schema_name='champions')
            self.stdout.write(f'Processing tenant: {tenant.name} ({tenant.schema_name})')
            
            with tenant_context(tenant):
                self.process_tenant(tenant, dry_run, overwrite)
                
        except Tenant.DoesNotExist:
            self.stdout.write(
                self.style.ERROR('Champions tenant not found. Please create the tenant first.')
            )
            return

        self.stdout.write(self.style.SUCCESS('Chart of accounts creation completed successfully!'))

    def process_tenant(self, tenant, dry_run, overwrite):
        """Process a single tenant"""
        system_user = self.get_system_user()
        
        # Get default currency (assuming USD exists)
        try:
            currency = Currency.objects.get(code='USD')
        except Currency.DoesNotExist:
            self.stdout.write(
                self.style.ERROR('USD currency not found. Please create currencies first.')
            )
            return

        # Get default business unit if exists
        business_unit = BusinessUnit.objects.filter(is_active=True).first()

        if overwrite:
            if not dry_run:
                deleted_count = ChartOfAccounts.objects.all().delete()[0]
                self.stdout.write(f'Deleted {deleted_count} existing accounts')
            else:
                existing_count = ChartOfAccounts.objects.count()
                self.stdout.write(f'Would delete {existing_count} existing accounts')

        accounts_created = self.create_champions_accounts(currency, business_unit, system_user, dry_run)
        
        if dry_run:
            self.stdout.write(f'Would create {accounts_created} accounts for {tenant.name}')
        else:
            self.stdout.write(f'Created {accounts_created} accounts for {tenant.name}')

    def create_champions_accounts(self, currency, business_unit, system_user, dry_run):
        """Create the specific chart of accounts from the image"""
        
        accounts_data = [
            # Assets
            {
                'account_code': '1000',
                'account_name': 'Opening Balance Component',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'is_group_header': True,
                'description': 'Opening balance component for asset accounts'
            },
            {
                'account_code': '1010',
                'account_name': 'Cash & Bank Balances',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'description': 'Cash and bank account balances'
            },
            {
                'account_code': '1020',
                'account_name': 'Premiums Receivable',
                'account_type': 'ASSET',
                'ifrs17_component': 'FCF',
                'description': 'Outstanding premiums receivable from policyholders'
            },
            {
                'account_code': '1030',
                'account_name': 'Reinsurance Assets (Recoveries)',
                'account_type': 'ASSET',
                'ifrs17_component': 'LIC',
                'insurance_contract_type': 'REINSURANCE_HELD',
                'description': 'Reinsurance recoveries on claims and benefits'
            },
            {
                'account_code': '1040',
                'account_name': 'Govt Bonds (Investments)',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'description': 'Government bond investments'
            },
            {
                'account_code': '1050',
                'account_name': 'Listed Equities',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'description': 'Listed equity investments'
            },
            {
                'account_code': '1060',
                'account_name': 'Investment Properties',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'description': 'Investment properties held for rental income'
            },
            {
                'account_code': '1070',
                'account_name': 'Term Deposits',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'description': 'Fixed term deposit investments'
            },
            {
                'account_code': '1080',
                'account_name': 'Property, Plant & Equipment (PPE)',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'description': 'Property, plant and equipment assets'
            },
            {
                'account_code': '1090',
                'account_name': 'Intangible Assets',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'description': 'Intangible assets including software and licenses'
            },
            {
                'account_code': '1100',
                'account_name': 'Other Assets',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'description': 'Other miscellaneous assets'
            },
            {
                'account_code': '1110',
                'account_name': 'Income Tax Assets',
                'account_type': 'ASSET',
                'ifrs17_component': 'NONE',
                'is_tax_affected': True,
                'tax_classification': 'DEFERRED_TAX',
                'description': 'Income tax assets and prepaid taxes'
            },

            # Liabilities
            {
                'account_code': '2000',
                'account_name': 'Liability for Remaining Coverage (LRC)',
                'account_type': 'LIABILITY',
                'ifrs17_component': 'LRC',
                'insurance_contract_type': 'INSURANCE',
                'description': 'IFRS 17 Liability for Remaining Coverage'
            },
            {
                'account_code': '2010',
                'account_name': 'Outstanding Reported Claims (RBNS)',
                'account_type': 'LIABILITY',
                'ifrs17_component': 'LIC',
                'insurance_contract_type': 'INSURANCE',
                'description': 'Outstanding reported but not settled claims'
            },
            {
                'account_code': '2020',
                'account_name': 'IBNR',
                'account_type': 'LIABILITY',
                'ifrs17_component': 'LIC',
                'insurance_contract_type': 'INSURANCE',
                'description': 'Incurred but not reported claims liability'
            },
            {
                'account_code': '2030',
                'account_name': 'Liability for Incurred Claims (LIC)',
                'account_type': 'LIABILITY',
                'ifrs17_component': 'LIC',
                'insurance_contract_type': 'INSURANCE',
                'description': 'IFRS 17 Liability for Incurred Claims'
            },
            {
                'account_code': '2040',
                'account_name': 'Accounts Payable / Creditors',
                'account_type': 'LIABILITY',
                'ifrs17_component': 'NONE',
                'description': 'Trade creditors and accounts payable'
            },
            {
                'account_code': '2050',
                'account_name': 'Borrowings',
                'account_type': 'LIABILITY',
                'ifrs17_component': 'NONE',
                'description': 'Bank loans and borrowings'
            },
            {
                'account_code': '2060',
                'account_name': 'Provisions',
                'account_type': 'LIABILITY',
                'ifrs17_component': 'NONE',
                'description': 'Provisions for contingent liabilities'
            },
            {
                'account_code': '2070',
                'account_name': 'Income Tax Payable',
                'account_type': 'LIABILITY',
                'ifrs17_component': 'NONE',
                'is_tax_affected': True,
                'tax_classification': 'TAXABLE',
                'description': 'Income tax payable and deferred tax liabilities'
            },
            {
                'account_code': '2080',
                'account_name': 'Other Liabilities',
                'account_type': 'LIABILITY',
                'ifrs17_component': 'NONE',
                'description': 'Other miscellaneous liabilities'
            },

            # Equity
            {
                'account_code': '3000',
                'account_name': 'Share Capital',
                'account_type': 'EQUITY',
                'ifrs17_component': 'NONE',
                'description': 'Issued share capital'
            },
            {
                'account_code': '3010',
                'account_name': 'Retained Earnings',
                'account_type': 'EQUITY',
                'ifrs17_component': 'NONE',
                'description': 'Accumulated retained earnings'
            },
            {
                'account_code': '3020',
                'account_name': 'Other Reserves',
                'account_type': 'EQUITY',
                'ifrs17_component': 'NONE',
                'description': 'Other equity reserves and accumulated OCI'
            }
        ]

        # Set default values and remove computed fields
        for account_data in accounts_data:
            # Set defaults for required fields
            account_data.setdefault('currency', currency)
            account_data.setdefault('is_active', True)
            account_data.setdefault('allow_posting', not account_data.get('is_group_header', False))
            account_data.setdefault('is_group_header', False)
            account_data.setdefault('appears_in_cash_flow', False)
            account_data.setdefault('insurance_contract_type', 'NONE')
            account_data.setdefault('measurement_model', 'NONE')
            account_data.setdefault('is_tax_affected', False)
            account_data.setdefault('tax_classification', '')
            account_data.setdefault('is_consolidation_account', False)
            account_data.setdefault('product_line', '')
            account_data.setdefault('business_unit', business_unit)
            account_data.setdefault('balance_validation_percentage', Decimal('10.00'))
            account_data.setdefault('created_by', system_user)
            account_data.setdefault('updated_by', system_user)

        accounts_created = 0
        
        with transaction.atomic():
            for account_data in accounts_data:
                if dry_run:
                    self.stdout.write(f'Would create: {account_data["account_code"]} - {account_data["account_name"]}')
                    accounts_created += 1
                else:
                    account, created = ChartOfAccounts.objects.get_or_create(
                        account_code=account_data['account_code'],
                        defaults=account_data
                    )
                    
                    if created:
                        self.stdout.write(f'Created: {account.account_code} - {account.account_name}')
                        accounts_created += 1
                    else:
                        self.stdout.write(f'Already exists: {account.account_code} - {account.account_name}')

        return accounts_created