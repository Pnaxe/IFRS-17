

# Data Import Mixin
import os
import logging
import tablib
from django.contrib import messages
from django.http import JsonResponse
from django.utils import timezone
from django.db import models
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.core.exceptions import SuspiciousFileOperation
from django.urls import reverse

from insurance_contracts.models import ImportHistory

logger = logging.getLogger('ifrs17_multitenant')


class DataImportMixin:
    """Mixin for handling data import functionality with enhanced security and features"""

    resource_class = None
    import_template_name = None
    success_url = None
    batch_size = 1000  # For large file processing

    def get_resource_class(self):
        """Get the resource class with better error handling"""
        if self.resource_class is None:
            raise NotImplementedError(
                f"{self.__class__.__name__} must define resource_class or override get_resource_class()"
            )

        # Validate that resource_class has required methods
        if not hasattr(self.resource_class, 'import_data'):
            raise TypeError("resource_class must be a tablib Resource subclass")

        return self.resource_class

    def validate_file_extension(self, filename):
        """Validate file extension securely"""
        allowed_extensions = ['.xlsx', '.xls', '.csv']
        ext = os.path.splitext(filename)[1].lower()
        if ext not in allowed_extensions:
            raise SuspiciousFileOperation(
                f"File extension '{ext}' is not allowed. Allowed extensions: {', '.join(allowed_extensions)}")
        return ext

    def validate_file_content(self, uploaded_file):
        """Validate file content beyond extension"""
        # Basic content type validation
        valid_content_types = [
            'application/vnd.ms-excel',
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'text/csv',
            'application/csv',
            'text/plain'  # Some CSV files may have this
        ]

        if uploaded_file.content_type not in valid_content_types:
            # For some browsers that don't send proper content types
            if not uploaded_file.name.lower().endswith(('.xlsx', '.xls', '.csv')):
                raise SuspiciousFileOperation("Invalid file content type")

        # Additional security: check file signature if needed
        return True

    def read_file_data(self, uploaded_file):
        """Read and parse file data based on format"""
        file_extension = self.validate_file_extension(uploaded_file.name)

        try:
            if file_extension in ['.xlsx', '.xls']:
                # Excel file
                dataset = tablib.Dataset().load(uploaded_file.read(), format='xlsx')
            elif file_extension == '.csv':
                # CSV file - try different encodings
                file_content = uploaded_file.read()
                encodings = ['utf-8', 'utf-8-sig', 'latin-1', 'cp1252']

                for encoding in encodings:
                    try:
                        decoded_content = file_content.decode(encoding)
                        dataset = tablib.Dataset().load(decoded_content, format='csv')
                        break
                    except UnicodeDecodeError:
                        continue
                else:
                    raise ValueError("Unable to decode CSV file. Please ensure it uses UTF-8 encoding.")
            else:
                raise ValueError(f"Unsupported file format: {file_extension}")

            return dataset

        except Exception as e:
            logger.error(f"Error reading file {uploaded_file.name}: {str(e)}")
            raise ValueError(f"Error reading file: {str(e)}")

    def process_import_file(self, uploaded_file, user, resource_type):
        """Process the uploaded file with enhanced error handling"""
        import_record = None

        try:
            # Validate file first
            self.validate_file_extension(uploaded_file.name)
            self.validate_file_content(uploaded_file)

            # Create import history record
            import_record = ImportHistory.objects.create(
                resource_type=resource_type,
                file_name=uploaded_file.name,
                file_size=uploaded_file.size,
                created_by=user,
                status='IN_PROGRESS',
                start_time=timezone.now()
            )

            # Read the file
            dataset = self.read_file_data(uploaded_file)
            import_record.total_rows = len(dataset)
            import_record.save()

            # Get the resource class
            resource = self.get_resource_class()()

            # Perform dry run first
            result = resource.import_data(dataset, dry_run=True, user=user)

            if result.has_errors():
                import_record.status = 'FAILED'
                import_record.error_count = len(result.row_errors())
                import_record.error_message = 'Data validation failed during dry run'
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
            # Use batch processing for large files
            if len(dataset) > self.batch_size:
                result = self.process_large_dataset(dataset, resource, user)
            else:
                result = resource.import_data(dataset, dry_run=False, user=user)


            logger.debug(f'results: {result}')
            # Update import record with results based on actual import only
            updated_count = result.totals.get('update', 0)
            created_count = result.totals.get('new', 0)
            skipped_count = result.totals.get('skip', 0)

            # Error rows from actual import
            error_rows = [row for row in getattr(result, 'rows', []) if getattr(row, 'errors', None)]
            error_count = len(error_rows)

            import_record.updated_count = updated_count
            import_record.created_count = created_count
            import_record.skipped_count = skipped_count
            import_record.error_count = error_count

            # Imported rows = total rows - errors - skipped
            import_record.imported_count = max(
                0,
                (import_record.total_rows or 0) - error_count - skipped_count
            )

            # Status reflects whether there were errors in actual import
            import_record.status = 'WARNING' if error_count > 0 else 'SUCCESS'

            if error_count > 0:
                import_record.error_details = self.format_import_errors(result)

            import_record.end_time = timezone.now()
            import_record.save()

            # Send notification for large imports
            if len(dataset) > 1000:
                self.send_import_notification(import_record, user)

            return {
                'success': True,
                'imported_count': import_record.imported_count,
                'updated_count': import_record.updated_count,
                'created_count': import_record.created_count,
                'total_rows': import_record.total_rows,
                'skipped_count': import_record.skipped_count,
                'validation_errors': self.format_import_errors(result) if result.has_validation_errors() else [],
                'import_id': import_record.id
            }

        except Exception as e:
            logger.error(
                f"Import failed for {uploaded_file.name}: {str(e)}",
                exc_info=True,
                extra={'user': user.username, 'resource_type': resource_type}
            )

            if import_record:
                import_record.status = 'FAILED'
                import_record.error_message = str(e)
                import_record.end_time = timezone.now()
                import_record.save()

            return {
                'success': False,
                'error': 'Import process failed',
                'details': str(e),
                'import_id': import_record.id if import_record else None
            }

    def process_large_dataset(self, dataset, resource, user):
        """Process large datasets in batches to prevent memory issues"""
        results = []

        for i in range(0, len(dataset), self.batch_size):
            batch = dataset[i:i + self.batch_size]
            try:
                logger.info(f"Processing batch {i // self.batch_size + 1} with {len(batch)} rows")
                result = resource.import_data(batch, dry_run=False, user=user)
                results.append(result)
            except Exception as e:
                logger.warning(f"Batch {i // self.batch_size + 1} failed: {str(e)}")
                # Continue with next batch for partial imports
                continue

        return self.consolidate_results(results)

    def consolidate_results(self, results):
        """Consolidate multiple import results"""
        if not results:
            from import_export.results import Result
            return Result()

        # Use the first result as base
        consolidated = results[0]

        # Add additional results if there are multiple batches
        for result in results[1:]:
            consolidated.rows.extend(result.rows)
            consolidated.totals = {
                key: consolidated.totals.get(key, 0) + result.totals.get(key, 0)
                for key in set(consolidated.totals.keys()) | set(result.totals.keys())
            }

        return consolidated

    def format_import_errors(self, result):
        """Format import errors for display"""
        errors = []

        # Helper to serialize error details safely
        def serialize_detail(value):
            try:
                from django.core.exceptions import ValidationError
                if isinstance(value, ValidationError):
                    # Return plain data that's JSON serializable
                    detail = {
                        'messages': getattr(value, 'messages', []),
                        'message': getattr(value, 'message', None),
                        'code': getattr(value, 'code', None),
                        'params': getattr(value, 'params', None),
                    }
                    # Include field-level mapping if available
                    message_dict = getattr(value, 'message_dict', None)
                    if message_dict:
                        detail['message_dict'] = message_dict
                    error_dict = getattr(value, 'error_dict', None)
                    if error_dict:
                        # Convert ErrorList to plain strings
                        detail['error_dict'] = {
                            k: [str(e) for e in v]
                            for k, v in error_dict.items()
                        }
                    return detail
            except Exception:
                # If django isn't available in this context, fall back to str
                pass
            # Fallback: ensure a string representation
            try:
                return str(value)
            except Exception:
                return 'Unserializable error detail'

        # Handle row errors
        for row_number, row_errors in result.row_errors():
            for error in row_errors:
                err = getattr(error, 'error', None)
                field_name = getattr(error, 'field', 'Unknown')
                # Try to include the offending value if available
                offending_value = None
                try:
                    row_data = getattr(error, 'row', None)
                    if row_data and field_name in row_data:
                        offending_value = row_data[field_name]
                except Exception:
                    pass
                errors.append({
                    'row': row_number + 1,  # Make it 1-indexed for user display
                    'error': serialize_detail(err),
                    'field': field_name,
                    'value': offending_value,
                    'type': 'validation'
                })

        # Handle invalid rows
        for row in getattr(result, 'invalid_rows', []):
            errors.append({
                'row': row.number + 1,
                'error': 'Row failed validation',
                'details': serialize_detail(getattr(row, 'error', 'Unknown error')),
                # Provide field-level breakdown when ValidationError carries message_dict/error_dict
                'field_errors': (
                    lambda err: (
                        [
                            {'field': f, 'messages': msgs}
                            for f, msgs in getattr(err, 'message_dict', {}).items()
                        ]
                        or [
                            {'field': f, 'messages': [str(e) for e in errs]}
                            for f, errs in getattr(err, 'error_dict', {}).items()
                        ]
                    ) if hasattr(row, 'error') and row.error else []
                )(getattr(row, 'error', None)),
                'type': 'invalid'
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
                            'severity': 'critical',
                            'type': 'missing_column'
                        })
                        continue

                    # Check if value is empty or None
                    if value is None or str(value).strip() == '':
                        field_display = field_name.replace('_', ' ').title()
                        errors.append({
                            'row': row_index + 1,
                            'error': f'{field_display} is required and cannot be empty. Please provide a valid value for "{column_name}".',
                            'field': field_name,
                            'severity': 'error',
                            'type': 'missing_value'
                        })

                    # Additional validation for specific fields
                    elif field_name == 'maturity_date' and str(value).strip().lower() in ['null', 'none', '']:
                        errors.append({
                            'row': row_index + 1,
                            'error': f'Maturity Date cannot be null. This violates the database constraint for insurance contracts.',
                            'field': field_name,
                            'severity': 'critical',
                            'type': 'invalid_value'
                        })

                except (IndexError, ValueError) as e:
                    errors.append({
                        'row': row_index + 1,
                        'error': f'Error validating field "{column_name}": {str(e)}. Please check the data format.',
                        'field': field_name,
                        'severity': 'error',
                        'type': 'validation_error'
                    })

        return errors

    def get_import_context_data(self):
        """Provide context data for import templates"""
        return {
            'allowed_formats': ['XLSX', 'XLS', 'CSV'],
            'max_file_size': '50MB',
            'resource_type': self.get_resource_type(),
            'template_url': self.get_template_url(),
            'import_statistics': self.get_import_statistics(self.request.user) if hasattr(self, 'request') else None
        }

    def generate_import_template(self):
        """Generate a template file for users"""
        resource = self.get_resource_class()()

        # Create dataset with headers only
        headers = [field.column_name for field in resource.get_fields()]
        dataset = tablib.Dataset(headers=headers)

        # Add example row with placeholder values
        example_row = []
        for field in resource.get_fields():
            example_value = self.get_example_value(field)
            example_row.append(example_value)

        dataset.append(example_row)

        return dataset.export('xlsx')

    def get_example_value(self, field):
        """Get example value for template based on field type"""
        field_name = getattr(field, 'column_name', '').lower()

        # Common field patterns
        if 'email' in field_name:
            return 'example@company.com'
        elif 'phone' in field_name:
            return '+1-555-0123'
        elif 'date' in field_name:
            return '2024-01-15'
        elif 'amount' in field_name or 'price' in field_name or 'value' in field_name:
            return '1000.00'
        elif 'percentage' in field_name:
            return '5.5'
        elif 'id' in field_name or 'code' in field_name:
            return 'REF001'
        elif 'name' in field_name or 'title' in field_name:
            return 'Example Name'
        else:
            return f"Example_{field.column_name}"

    def get_template_url(self):
        """Provide URL to download import template"""
        # This should be implemented in your URL configuration
        # Example: reverse('import-template', kwargs={'resource_type': self.get_resource_type()})
        return None

    def get_import_statistics(self, user, days=30):
        """Get import statistics for user"""
        since_date = timezone.now() - timezone.timedelta(days=days)

        stats = ImportHistory.objects.filter(
            created_by=user,
            created_at__gte=since_date
        ).aggregate(
            total_imports=models.Count('id'),
            successful_imports=models.Count('id', filter=models.Q(status='SUCCESS')),
            failed_imports=models.Count('id', filter=models.Q(status='FAILED')),
            total_rows_imported=models.Sum('imported_count')
        )

        return stats

    def send_import_notification(self, import_record, user):
        """Send notification when import completes"""
        try:
            # This would integrate with your notification system
            # For now, just log the notification
            logger.info(
                f"Import {import_record.status}: {import_record.file_name} "
                f"by {user.username}. Records: {import_record.imported_count}/"
                f"{import_record.total_rows}"
            )

            # Example email integration:
            # from django.core.mail import send_mail
            # send_mail(
            #     subject=f"Import {import_record.status}: {import_record.file_name}",
            #     message=f"Import completed with status: {import_record.status}",
            #     from_email='noreply@yourapp.com',
            #     recipient_list=[user.email],
            #     fail_silently=True
            # )

        except Exception as e:
            logger.error(f"Failed to send import notification: {str(e)}")

    def get_resource_type(self):
        """Get the resource type identifier for import history"""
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

    @method_decorator(csrf_exempt)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        """Handle file upload and import with enhanced validation"""
        if 'file' not in request.FILES:
            return JsonResponse({
                'success': False,
                'error': 'No file uploaded. Please select a file to import.'
            })

        uploaded_file = request.FILES['file']

        # Validate file size (50MB limit)
        if uploaded_file.size > 50 * 1024 * 1024:
            return JsonResponse({
                'success': False,
                'error': 'File size exceeds 50MB limit. Please use a smaller file.'
            })

        # Validate empty file
        if uploaded_file.size == 0:
            return JsonResponse({
                'success': False,
                'error': 'Uploaded file is empty. Please provide a valid file.'
            })

        try:
            # Process the import
            import_result = self.process_import_file(
                uploaded_file,
                request.user,
                self.get_resource_type()
            )

            # Add appropriate message
            if import_result['success']:
                messages.success(
                    request,
                    f"Successfully imported {import_result['imported_count']} records. "
                    f"Created: {import_result['created_count']}, "
                    f"Updated: {import_result['updated_count']}, "
                    f"Skipped: {import_result['skipped_count']}"
                )
            else:
                error_count = import_result.get('error_count', 0)
                if error_count > 0:
                    messages.error(
                        request,
                        f"Import completed with {error_count} error(s). Please check the error details."
                    )
                else:
                    messages.error(request, f"Import failed: {import_result['error']}")

            return JsonResponse(import_result)

        except Exception as e:
            logger.error(f"Import processing failed: {str(e)}", exc_info=True)
            return JsonResponse({
                'success': False,
                'error': 'Import processing failed',
                'details': str(e)
            })


class SecureDataImportMixin(DataImportMixin):
    """Version with CSRF protection for secure endpoints"""

    @method_decorator(ensure_csrf_cookie)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)