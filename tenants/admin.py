from django.contrib import admin
from .models import Tenant, Domain

# Register your models here.

@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ('name', 'schema_name', 'get_primary_domain', 'ifrs17_transition_date', 'company_color', 'is_active', 'is_staging', 'created_on')
    search_fields = ('name', 'schema_name')
    list_filter = ('is_active', 'is_staging', 'ifrs17_transition_date', 'created_on')
    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'schema_name', 'description', 'is_active', 'is_staging')
        }),
        ('IFRS 17 Configuration', {
            'fields': ('ifrs17_transition_date',),
            'description': 'Date when IFRS 17 transition occurred or will occur. Used for transition reports and calculations.'
        }),
        ('Branding', {
            'fields': ('logo', 'company_color'),
            'description': 'Company branding settings for reports and exports'
        }),
        ('Fiscal Year Configuration', {
            'fields': ('fiscal_year_start_month', 'fiscal_year_start_day')
        }),
    )
    
    def get_primary_domain(self, obj):
        """Get the primary domain for this tenant"""
        primary_domain = obj.domains.filter(is_primary=True).first()
        return primary_domain.domain if primary_domain else '-'
    get_primary_domain.short_description = 'Primary Domain'


@admin.register(Domain)
class DomainAdmin(admin.ModelAdmin):
    list_display = ('domain', 'tenant', 'is_primary')
    search_fields = ('domain',)
    list_filter = ('is_primary',)
