import os
import tablib
from django.core.management.base import BaseCommand
from django_tenants.utils import tenant_context
from django.contrib.auth import get_user_model
from tenants.models import Tenant
from insurance_contracts.resources import InsuranceContractResource
from insurance_contracts.models import ImportHistory

User = get_user_model()


class Command(BaseCommand):
    help = 'Import data from Excel file to a specific tenant'

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant',
            type=str,
            required=True,
            help='Name of the tenant to import data into'
        )
        parser.add_argument(
            '--file',
            type=str,
            required=True,
            help='Path to the Excel file to import'
        )
        parser.add_argument(
            '--resource',
            type=str,
            default='insurance_contracts',
            choices=['insurance_contracts'],
            help='Type of resource to import'
        )

    def handle(self, *args, **options):
        tenant_name = options['tenant']
        file_path = options['file']
        resource_type = options['resource']

        # Get the tenant
        try:
            tenant = Tenant.objects.get(name=tenant_name)
        except Tenant.DoesNotExist:
            self.stderr.write(self.style.ERROR(f"Tenant '{tenant_name}' not found"))
            return

        # Check if file exists
        if not os.path.exists(file_path):
            self.stderr.write(self.style.ERROR(f"File '{file_path}' not found"))
            return

        # Process import within tenant context
        with tenant_context(tenant):
            self.stdout.write(
                self.style.SUCCESS(f"Importing data into tenant '{tenant_name}' from file '{file_path}'")
            )

            try:
                # Read the Excel file
                with open(file_path, 'rb') as f:
                    file_content = f.read()

                # Get the appropriate resource class
                if resource_type == 'insurance_contracts':
                    resource = InsuranceContractResource()
                else:
                    self.stderr.write(self.style.ERROR(f"Unsupported resource type: {resource_type}"))
                    return

                # Load dataset from Excel
                dataset = tablib.Dataset().load(file_content, format='xlsx')

                # Create import history record
                system_user = User.objects.filter(is_superuser=True).first()
                import_record = ImportHistory.objects.create(
                    resource_type=resource_type,
                    file_name=os.path.basename(file_path),
                    file_size=len(file_content),
                    created_by=system_user,  # System import
                    status='IN_PROGRESS'
                )

                import_record.total_rows = len(dataset)
                import_record.save()

                # Perform dry run first
                result = resource.import_data(dataset, dry_run=True)

                if result.has_errors():
                    import_record.status = 'FAILED'
                    import_record.error_count = len(result.row_errors())
                    import_record.error_message = 'Data validation failed'
                    import_record.save()

                    self.stderr.write(self.style.ERROR('Data validation failed:'))
                    for row_number, row_errors in result.row_errors():
                        for error in row_errors:
                            self.stderr.write(f"Row {row_number + 1}: {error.error}")
                    return

                # Perform actual import
                result = resource.import_data(dataset, dry_run=False)

                # Update import record
                import_record.imported_count = len([row for row in result.rows if not row.errors])
                import_record.updated_count = result.totals.get('update', 0)
                import_record.created_count = result.totals.get('new', 0)
                import_record.skipped_count = result.totals.get('skip', 0)
                import_record.status = 'WARNING' if result.has_validation_errors() else 'SUCCESS'

                if result.has_validation_errors():
                    import_record.error_count = len(result.invalid_rows)

                import_record.save()

                # Print results
                self.stdout.write(self.style.SUCCESS(
                    f"Import completed successfully!"
                ))
                self.stdout.write(f"Total rows processed: {import_record.total_rows}")
                self.stdout.write(f"Created: {import_record.created_count}")
                self.stdout.write(f"Updated: {import_record.updated_count}")
                self.stdout.write(f"Skipped: {import_record.skipped_count}")

                if import_record.error_count > 0:
                    self.stdout.write(self.style.WARNING(
                        f"Warnings: {import_record.error_count} rows had validation issues"
                    ))

            except Exception as e:
                if 'import_record' in locals():
                    import_record.status = 'FAILED'
                    import_record.error_message = f'Import failed: {str(e)}'
                    import_record.save()

                self.stderr.write(self.style.ERROR(f"Import failed: {str(e)}"))
                raise