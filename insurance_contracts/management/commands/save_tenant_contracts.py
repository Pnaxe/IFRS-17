import logging

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_tenants.utils import tenant_context
from tenants.models import Tenant
from insurance_contracts.models import InsuranceContract
from datetime import datetime

logger = logging.getLogger('django')

class Command(BaseCommand):
    help = 'Save all insurance contracts for a given tenant to trigger save events for cohort assignment and contract status updates'

    def add_arguments(self, parser):
        parser.add_argument(
            'tenant_name',
            type=str,
            help='Name of the tenant whose contracts should be saved'
        )
        parser.add_argument(
            '--batch-size',
            type=int,
            default=100,
            help='Number of contracts to process in each batch (default: 100)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be done without actually saving contracts'
        )
        parser.add_argument(
            '--status-filter',
            type=str,
            choices=['ACTIVE', 'LAPSED', 'SURRENDERED', 'MATURED', 'DEATH_CLAIM', 'CANCELLED', 'EXPIRED', 'SUSPENDED'],
            help='Only process contracts with this status'
        )
        parser.add_argument(
            '--verbose',
            action='store_true',
            help='Show detailed progress information'
        )

    def handle(self, *args, **options):
        schema_name = options['tenant_name']
        batch_size = options['batch_size']
        dry_run = options['dry_run']
        status_filter = options['status_filter']
        verbose = options['verbose']

        # Find the tenant
        try:
            logger.info(f'Processing tenant: {schema_name}')
            tenant = Tenant.objects.get(schema_name=schema_name)
        except Tenant.DoesNotExist:
            raise CommandError(f'Tenant "{schema_name}" does not exist')
        except Tenant.MultipleObjectsReturned:
            raise CommandError(f'Multiple tenants found with name "{schema_name}"')

        self.stdout.write(
            self.style.SUCCESS(f'Found tenant: {tenant.name} (Schema: {tenant.schema_name})')
        )

        # Switch to tenant context
        with tenant_context(tenant):
            # Get contracts queryset
            contracts_qs = InsuranceContract.objects.all()
            
            if status_filter:
                contracts_qs = contracts_qs.filter(contract_status=status_filter)
                self.stdout.write(f'Filtering contracts by status: {status_filter}')

            total_contracts = contracts_qs.count()
            
            if total_contracts == 0:
                self.stdout.write(
                    self.style.WARNING('No contracts found for the specified criteria')
                )
                return

            self.stdout.write(
                f'Found {total_contracts} contracts to process'
            )

            if dry_run:
                self.stdout.write(
                    self.style.WARNING('DRY RUN MODE - No contracts will be actually saved')
                )
                # Show sample contracts that would be processed
                sample_contracts = contracts_qs[:5]
                for contract in sample_contracts:
                    self.stdout.write(
                        f'  - {contract.contract_number} ({contract.contract_status}) - '
                        f'Cohort: {contract.cohort_group or "None"} - '
                        f'Product: {contract.product_type or "None"}'
                    )
                if total_contracts > 5:
                    self.stdout.write(f'  ... and {total_contracts - 5} more contracts')
                return

            # Process contracts in batches
            processed_count = 0
            error_count = 0
            start_time = datetime.now()

            self.stdout.write('Starting contract processing...')
            
            # Process in batches to avoid memory issues
            for batch_start in range(0, total_contracts, batch_size):
                batch_end = min(batch_start + batch_size, total_contracts)
                batch_contracts = contracts_qs[batch_start:batch_end]
                
                if verbose:
                    self.stdout.write(
                        f'Processing batch {batch_start + 1}-{batch_end} of {total_contracts}'
                    )

                # Process each contract in the batch
                with transaction.atomic():
                    for contract in batch_contracts:
                        try:
                            # Store original values for comparison
                            original_cohort = contract.cohort_group
                            original_status = contract.contract_status
                            
                            # Save the contract to trigger save() method and signals
                            contract.save()
                            
                            processed_count += 1
                            
                            if verbose:
                                # Check if cohort or status changed
                                changes = []
                                if contract.cohort_group != original_cohort:
                                    changes.append(f'Cohort: {original_cohort} -> {contract.cohort_group}')
                                if contract.contract_status != original_status:
                                    changes.append(f'Status: {original_status} -> {contract.contract_status}')
                                
                                change_info = f' ({";".join(changes)})' if changes else ''
                                self.stdout.write(
                                    f'  ✓ {contract.contract_number}{change_info}'
                                )
                                
                        except Exception as e:
                            error_count += 1
                            self.stdout.write(
                                self.style.ERROR(
                                    f'  ✗ Error processing {contract.contract_number}: {str(e)}'
                                )
                            )
                            if verbose:
                                import traceback
                                self.stdout.write(traceback.format_exc())

                # Show progress
                if not verbose:
                    progress = (batch_end / total_contracts) * 100
                    self.stdout.write(
                        f'Progress: {batch_end}/{total_contracts} ({progress:.1f}%) - '
                        f'Processed: {processed_count}, Errors: {error_count}'
                    )

            # Final summary
            end_time = datetime.now()
            duration = end_time - start_time
            
            self.stdout.write('\n' + '='*50)
            self.stdout.write('PROCESSING COMPLETE')
            self.stdout.write('='*50)
            self.stdout.write(f'Tenant: {tenant.name}')
            self.stdout.write(f'Total contracts found: {total_contracts}')
            self.stdout.write(f'Successfully processed: {processed_count}')
            self.stdout.write(f'Errors encountered: {error_count}')
            self.stdout.write(f'Processing time: {duration}')
            
            if status_filter:
                self.stdout.write(f'Status filter applied: {status_filter}')
            
            if error_count == 0:
                self.stdout.write(
                    self.style.SUCCESS('All contracts processed successfully!')
                )
            elif processed_count > 0:
                self.stdout.write(
                    self.style.WARNING(
                        f'Processing completed with {error_count} errors. '
                        f'{processed_count} contracts were successfully processed.'
                    )
                )
            else:
                self.stdout.write(
                    self.style.ERROR('Processing failed - no contracts were successfully processed.')
                )

    def get_tenant_info(self, tenant):
        """Get additional information about the tenant"""
        with tenant_context(tenant):
            contract_count = InsuranceContract.objects.count()
            active_count = InsuranceContract.objects.filter(contract_status='ACTIVE').count()
            
        return {
            'total_contracts': contract_count,
            'active_contracts': active_count
        }