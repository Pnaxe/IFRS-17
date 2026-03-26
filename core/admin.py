from django.contrib import admin
from django.contrib.auth import get_user_model
from import_export import resources, fields
from import_export.admin import ImportExportModelAdmin
from import_export.widgets import ForeignKeyWidget
from django.utils import timezone

from .models import Country, Currency, BusinessUnit

User = get_user_model()

# Resources
class BaseResource(resources.ModelResource):
    created_by = fields.Field(
        column_name='created_by',
        attribute='created_by',
        widget=ForeignKeyWidget(User, 'username')
    )
    updated_by = fields.Field(
        column_name='updated_by',
        attribute='updated_by',
        widget=ForeignKeyWidget(User, 'username')
    )

    def before_import(self, dataset, using_transactions=True, dry_run=False, **kwargs):
        """Get the user from the import context"""
        self.user = kwargs.get('user')
        if not self.user:
            # Fallback to first superuser only if no user provided
            self.user = User.objects.filter(is_superuser=True).first()
        
        # Add created_by and updated_by columns if they don't exist
        if 'created_by' not in dataset.headers:
            dataset.append_col([self.user.username] * dataset.height, header='created_by')
        if 'updated_by' not in dataset.headers:
            dataset.append_col([self.user.username] * dataset.height, header='updated_by')
            
        super().before_import(dataset, using_transactions=using_transactions, dry_run=dry_run, **kwargs)

    def before_import_row(self, row, row_number=None, **kwargs):
        """Set the audit fields for every row"""
        if self.user:
            # Always set updated_by to current user
            row['updated_by'] = self.user.username
            
            # Only set created_by if not already set
            if not row.get('created_by'):
                row['created_by'] = self.user.username
        return True

    def before_save_instance(self, instance, row, **kwargs):
        """Run Django model validation prior to saving the instance"""
        # Use full_clean to run field validation, model.clean, and unique checks
        # This ensures we rely on model-level rules instead of manual field checks
        from django.core.exceptions import ValidationError
        try:
            instance.full_clean()
        except ValidationError as exc:
            # Re-raise so import-export captures it as a row error
            raise exc

    def get_instance(self, instance_loader, row):
        """Handle existing instances"""
        instance = super().get_instance(instance_loader, row)
        if instance:
            # For existing instances, only update updated_by
            if self.user:
                instance.updated_by = self.user
                # Remove created_by from row to prevent overwriting
                row.pop('created_by', None)
        return instance

    def import_field(self, field, obj, data, is_m2m=False, **kwargs):
        """Handle special case for audit fields"""
        if field.column_name in ['created_by', 'updated_by']:
            if field.column_name == 'created_by' and getattr(obj, field.attribute, None):
                # Skip if created_by is already set
                return
            if field.column_name == 'updated_by' or not getattr(obj, field.attribute, None):
                # Always set updated_by or set created_by if not set
                super().import_field(field, obj, data, is_m2m=is_m2m, **kwargs)
        else:
            super().import_field(field, obj, data, is_m2m=is_m2m, **kwargs)

class CountryResource(BaseResource):
    class Meta:
        model = Country
        import_id_fields = ['code']
        fields = ('code', 'name', 'alpha_2_code', 'numeric_code', 'created_by', 'updated_by')
        export_order = fields

class CurrencyResource(BaseResource):
    class Meta:
        model = Currency
        import_id_fields = ['code']
        fields = ('code', 'name', 'symbol', 'decimal_places', 'created_by', 'updated_by')
        export_order = fields

class BusinessUnitResource(BaseResource):
    country = fields.Field(
        column_name='country_code',
        attribute='country',
        widget=ForeignKeyWidget(Country, 'code')
    )
    functional_currency = fields.Field(
        column_name='functional_currency_code',
        attribute='functional_currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )
    presentation_currency = fields.Field(
        column_name='presentation_currency_code',
        attribute='presentation_currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )

    class Meta:
        model = BusinessUnit
        import_id_fields = ['code']
        fields = (
            'code', 'name', 'legal_name', 'country', 'functional_currency',
            'presentation_currency', 'regulatory_jurisdiction', 'license_number',
            'created_by', 'updated_by'
        )
        export_order = fields

# Admin Classes
class BaseModelAdmin(ImportExportModelAdmin):
    def get_import_resource_kwargs(self, request, *args, **kwargs):
        # Pass the current user to the resource
        kwargs.update({'user': request.user})
        return super().get_import_resource_kwargs(request, *args, **kwargs)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

@admin.register(Country)
class CountryAdmin(BaseModelAdmin):
    resource_class = CountryResource
    list_display = ['code', 'name', 'alpha_2_code', 'numeric_code', 'created_by', 'created_at']
    search_fields = ['code', 'name', 'alpha_2_code']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    ordering = ['name']

@admin.register(Currency)
class CurrencyAdmin(BaseModelAdmin):
    resource_class = CurrencyResource
    list_display = ['code', 'name', 'symbol', 'decimal_places', 'created_by', 'created_at']
    search_fields = ['code', 'name']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    ordering = ['code']

@admin.register(BusinessUnit)
class BusinessUnitAdmin(BaseModelAdmin):
    resource_class = BusinessUnitResource
    list_display = [
        'code', 'name', 'country', 'functional_currency',
        'presentation_currency', 'created_by', 'created_at'
    ]
    search_fields = ['code', 'name', 'legal_name']
    list_filter = ['country', 'functional_currency']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    ordering = ['name']
