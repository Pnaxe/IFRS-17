#Data Import Mixin
import tablib
from django.contrib import messages
from django.http import JsonResponse
from django.utils import timezone
from django.db import models
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

from insurance_contracts.models import ImportHistory


class DataImportMixin:
    """Mixin for handling data import functionality"""
    resource_class = None
    import_template_name = None
    success_url = None

    def get_resource_class(self):
        """Get the resource class for import/export"""
        if self.resource_class is None:
            raise NotImplementedError("resource_class must be defined")
        return self.resource_class

    def process_import_file(self, uploaded_file, user, resource_type):
        """Process the uploaded file and return import results"""
        import_record = None

        try:
            # Create import history record
            import_record = ImportHistory.objects.create(
                resource_type=resource_type,
                file_name=uploaded_file.name,
                file_size=uploaded_file.size,
                created_by=user,
                status='IN_PROGRESS'
            )

            # Get the resource class
            resource = self.get_resource_class()()

            # Read the file content
            if uploaded_file.name.endswith(('.xlsx', '.xls')):
                # Excel file
                dataset = tablib.Dataset().load(uploaded_file.read(), format='xlsx')
            elif uploaded_file.name.endswith('.csv'):
                # CSV file
                dataset = tablib.Dataset().load(uploaded_file.read().decode('utf-8'), format='csv')
            else:
                import_record.status = 'FAILED'
                import_record.error_message = 'Unsupported file format. Please use Excel (.xlsx, .xls) or CSV (.csv) files.'
                import_record.save()
                return {
                    'success': False,
                    'error': 'Unsupported file format. Please use Excel (.xlsx, .xls) or CSV (.csv) files.'
                }

            import_record.total_rows = len(dataset)
            import_record.save()

            # Rely on model-level validation during dry run via BaseResource
            # (full_clean is called in BaseResource.before_save_instance)

            # Perform dry run first
            result = resource.import_data(dataset, dry_run=True, user=user)

            if result.has_errors():
                import_record.status = 'FAILED'
                import_record.error_count = len(result.row_errors())
                import_record.error_message = 'Data validation failed'
                import_record.error_details = self.format_import_errors(result)
                import_record.end_time = timezone.now()
                import_record.save()

                return {
                    'success': False,
                    'error': 'Data validation failed',
                    'errors': self.format_import_errors(result),
                    'total_rows': len(dataset),
                    'error_count': len(result.row_errors())
                }

            # If dry run successful, perform actual import
            result = resource.import_data(dataset, dry_run=False, user=user)

            # Update import record with results
            import_record.imported_count = len([row for row in result.rows if not row.errors])
            import_record.updated_count = result.totals.get('update', 0)
            import_record.created_count = result.totals.get('new', 0)
            import_record.skipped_count = result.totals.get('skip', 0)
            import_record.status = 'WARNING' if result.has_validation_errors() else 'SUCCESS'

            if result.has_validation_errors():
                import_record.error_count = len(result.invalid_rows)
                import_record.error_details = self.format_import_errors(result)
            import_record.end_time = timezone.now()
            import_record.save()

            return {
                'success': True,
                'imported_count': import_record.imported_count,
                'updated_count': import_record.updated_count,
                'created_count': import_record.created_count,
                'total_rows': import_record.total_rows,
                'skipped_count': import_record.skipped_count,
                'validation_errors': self.format_import_errors(result) if result.has_validation_errors() else []
            }

        except Exception as e:
            if import_record:
                import_record.status = 'FAILED'
                import_record.error_message = f'Import failed: {str(e)}'
                import_record.end_time = timezone.now()
                import_record.save()

            return {
                'success': False,
                'error': f'Import failed: {str(e)}',
                'details': 'An unexpected error occurred during the import process. Please check your data format and try again.'
            }

    def format_import_errors(self, result):
        """Format import errors for display"""
        errors = []
        for row_number, row_errors in result.row_errors():
            for error in row_errors:
                errors.append({
                    'row': row_number + 1,  # Make it 1-indexed for user display
                    'error': str(error.error),
                    'field': getattr(error, 'field', 'Unknown')
                })
        return errors

    def validate_required_fields(self, dataset, resource):
        """Validate required fields in the dataset before import"""
        errors = []
        model = resource._meta.model

        # Get required fields from the model
        required_fields = []
        # Fields that should be excluded from validation (audit fields set automatically)
        excluded_fields = ['created_by', 'updated_by', 'created_at', 'updated_at', 'id']

        for field in model._meta.fields:
            # Skip excluded audit fields
            if field.name in excluded_fields:
                continue

            # Check if field is required (not null and no default)
            if not field.null and not field.blank and field.default == models.NOT_PROVIDED:
                # Skip auto fields and fields with auto_now/auto_now_add
                if not (field.auto_created or getattr(field, 'auto_now', False) or getattr(field, 'auto_now_add',
                                                                                           False)):
                    required_fields.append(field.name)

        # Special handling for InsuranceContract model
        if model.__name__ == 'InsuranceContract':
            # maturity_date is required for insurance contracts
            if 'maturity_date' not in required_fields:
                required_fields.append('maturity_date')
            # inception_date is also critical
            if 'inception_date' not in required_fields:
                required_fields.append('inception_date')
            # contract_number is unique and required
            if 'contract_number' not in required_fields:
                required_fields.append('contract_number')

        # Get column headers from dataset
        headers = dataset.headers if hasattr(dataset, 'headers') else []

        # Map resource field names to column names
        field_column_mapping = {}
        for field_name in required_fields:
            # Check if field is defined in resource
            if hasattr(resource, field_name):
                field_obj = getattr(resource, field_name)
                if hasattr(field_obj, 'column_name'):
                    field_column_mapping[field_name] = field_obj.column_name
                else:
                    field_column_mapping[field_name] = field_name
            else:
                field_column_mapping[field_name] = field_name

        # Check each row for missing required fields
        for row_index, row in enumerate(dataset):
            for field_name, column_name in field_column_mapping.items():
                try:
                    # Find column index
                    if column_name in headers:
                        col_index = headers.index(column_name)
                        value = row[col_index] if col_index < len(row) else None
                    else:
                        # Column not found in headers
                        errors.append({
                            'row': row_index + 1,
                            'error': f'Required column "{column_name}" not found in import file. This field is mandatory for {model.__name__}.',
                            'field': field_name,
                            'severity': 'critical'
                        })
                        continue

                    # Check if value is empty or None
                    if value is None or str(value).strip() == '':
                        field_display = field_name.replace('_', ' ').title()
                        errors.append({
                            'row': row_index + 1,
                            'error': f'{field_display} is required and cannot be empty. Please provide a valid value for "{column_name}".',
                            'field': field_name,
                            'severity': 'error'
                        })

                    # Additional validation for specific fields
                    elif field_name == 'maturity_date' and str(value).strip().lower() in ['null', 'none', '']:
                        errors.append({
                            'row': row_index + 1,
                            'error': f'Maturity Date cannot be null. This violates the database constraint for insurance contracts.',
                            'field': field_name,
                            'severity': 'critical'
                        })

                except (IndexError, ValueError) as e:
                    errors.append({
                        'row': row_index + 1,
                        'error': f'Error validating field "{column_name}": {str(e)}. Please check the data format.',
                        'field': field_name,
                        'severity': 'error'
                    })

        return errors

    @method_decorator(csrf_exempt)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def get_resource_type(self):
        """Get the resource type identifier for import history"""
        # Default mapping based on resource class
        resource_type_map = {
            'CountryResource': 'countries',
            'BusinessUnitResource': 'business_units',
            'CurrencyResource': 'currencies',
            'ProductLineResource': 'product_lines',
            'ProductTypeResource': 'product_types',
            'CohortGroupResource': 'cohort_groups',
            'InsuranceContractResource': 'contracts',
            'MortalityTableResource': 'mortality',
            'LapseAssumptionResource': 'lapse',
            'ExpenseAssumptionResource': 'expense',
            'DiscountCurveResource': 'discount',
            'RiskAdjustmentResource': 'risk',
        }
        resource_class_name = self.get_resource_class().__name__
        return resource_type_map.get(resource_class_name, 'unknown')

    def post(self, request, *args, **kwargs):
        """Handle file upload and import"""
        if 'file' not in request.FILES:
            return JsonResponse({
                'success': False,
                'error': 'No file uploaded'
            })

        uploaded_file = request.FILES['file']

        # Validate file size (50MB limit)
        if uploaded_file.size > 50 * 1024 * 1024:
            return JsonResponse({
                'success': False,
                'error': 'File size exceeds 50MB limit'
            })

        # Process the import
        import_result = self.process_import_file(
            uploaded_file,
            request.user,
            self.get_resource_type()
        )

        # Add success message if import was successful
        if import_result['success']:
            messages.success(
                request,
                f"Successfully imported {import_result['imported_count']} records. "
                f"Created: {import_result['created_count']}, "
                f"Updated: {import_result['updated_count']}"
            )
        else:
            messages.error(request, f"Import failed: {import_result['error']}")
        return JsonResponse(import_result)
