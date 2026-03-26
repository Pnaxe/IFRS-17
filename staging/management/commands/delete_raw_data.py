"""
Management command to delete all raw import data (contracts, claims, premiums, and import sessions)
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_tenants.utils import tenant_context
from tenants.models import Tenant
from staging.models import RawContract, RawClaim, RawPremium, RawDataImport, BalanceCalculationResult


class Command(BaseCommand):
    help = 'Delete all raw import data including contracts, claims, premiums, and import sessions'

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant',
            type=str,
            help='Tenant schema name to delete raw data for (required if not in tenant context)'
        )
        parser.add_argument(
            '--all-tenants',
            action='store_true',
            help='Delete raw data for all active tenants'
        )
        parser.add_argument(
            '--confirm',
            action='store_true',
            help='Confirm deletion (required to actually delete data)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be deleted without actually deleting it'
        )

    def handle(self, *args, **options):
        tenant_schema = options.get('tenant')
        all_tenants = options.get('all_tenants', False)
        confirm = options['confirm']
        dry_run = options['dry_run']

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
                # Count records
                contracts_count = RawContract.objects.count()
                claims_count = RawClaim.objects.count()
                premiums_count = RawPremium.objects.count()
                imports_count = RawDataImport.objects.count()
                balance_calc_count = BalanceCalculationResult.objects.count()

                total_count = contracts_count + claims_count + premiums_count + imports_count + balance_calc_count

                if total_count == 0:
                    self.stdout.write(self.style.SUCCESS('No raw data to delete for this tenant.'))
                    continue

                # Display counts
                self.stdout.write(self.style.WARNING('Raw Data Summary:'))
                self.stdout.write(f'  Contracts: {contracts_count:,}')
                self.stdout.write(f'  Claims: {claims_count:,}')
                self.stdout.write(f'  Premiums: {premiums_count:,}')
                self.stdout.write(f'  Import Sessions: {imports_count:,}')
                self.stdout.write(f'  Balance Calculations: {balance_calc_count:,}')
                self.stdout.write(f'  Total Records: {total_count:,}\n')

                if dry_run:
                    self.stdout.write(self.style.WARNING('DRY RUN - No data will be deleted.'))
                    self.stdout.write('Run with --confirm to actually delete the data.\n')
                    continue

                if not confirm:
                    self.stdout.write(self.style.ERROR(
                        'ERROR: This will delete ALL raw import data for this tenant!\n'
                        'Use --confirm flag to proceed with deletion.'
                    ))
                    raise CommandError('Deletion not confirmed. Use --confirm to proceed.')

                # Delete in transaction
                try:
                    with transaction.atomic():
                        # Delete in order to respect foreign key constraints
                        # First delete balance calculations (they reference valuation periods, not raw data directly)
                        self.stdout.write('Deleting balance calculations...')
                        balance_calc_deleted, _ = BalanceCalculationResult.objects.all().delete()
                        self.stdout.write(self.style.SUCCESS(f'  Deleted {balance_calc_deleted:,} balance calculations'))

                        self.stdout.write('Deleting contracts...')
                        contracts_deleted, _ = RawContract.objects.all().delete()
                        self.stdout.write(self.style.SUCCESS(f'  Deleted {contracts_deleted:,} contracts'))

                        self.stdout.write('Deleting claims...')
                        claims_deleted, _ = RawClaim.objects.all().delete()
                        self.stdout.write(self.style.SUCCESS(f'  Deleted {claims_deleted:,} claims'))

                        self.stdout.write('Deleting premiums...')
                        premiums_deleted, _ = RawPremium.objects.all().delete()
                        self.stdout.write(self.style.SUCCESS(f'  Deleted {premiums_deleted:,} premiums'))

                        self.stdout.write('Deleting import sessions...')
                        imports_deleted, _ = RawDataImport.objects.all().delete()
                        self.stdout.write(self.style.SUCCESS(f'  Deleted {imports_deleted:,} import sessions'))

                    self.stdout.write(self.style.SUCCESS(
                        f'\nSuccessfully deleted all raw import data for {tenant.name}!'
                        f'\nTotal records deleted: {balance_calc_deleted + contracts_deleted + claims_deleted + premiums_deleted + imports_deleted:,}\n'
                    ))

                except Exception as e:
                    self.stdout.write(self.style.ERROR(f'Error deleting raw data for {tenant.name}: {str(e)}'))
                    raise CommandError(f'Deletion failed for {tenant.name}: {str(e)}')

        if all_tenants or len(tenants) > 1:
            self.stdout.write(self.style.SUCCESS('\n' + '='*60))
            self.stdout.write(self.style.SUCCESS('Completed processing all tenants.'))
            self.stdout.write(self.style.SUCCESS('='*60))

