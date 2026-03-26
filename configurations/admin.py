from django.contrib import admin

from core.models import PAAConfiguration


@admin.register(PAAConfiguration)
class PAAConfigurationAdmin(admin.ModelAdmin):
    list_display = [
        'default_coverage_period_months',
        'auto_detect_from_contract_data',
        'maximum_paa_period_months',
        'materiality_threshold',
        'lrc_amortization_pattern',
        'lic_calculation_method',
        'created_at',
        'updated_at'
    ]
    
    list_filter = [
        'auto_detect_from_contract_data',
        'lrc_amortization_pattern',
        'acquisition_cost_treatment',
        'lic_calculation_method',
        'onerous_test_frequency',
        'auto_evaluate_paa_eligibility',
        'auto_run_onerous_test'
    ]
    
    search_fields = ['default_coverage_period_months']
    
    fieldsets = (
        ('Basic Settings', {
            'fields': (
                'default_coverage_period_months',
                'auto_detect_from_contract_data',
                'maximum_paa_period_months'
            )
        }),
        ('Materiality Assessment', {
            'fields': (
                'c',
            )
        }),
        ('Liability for Remaining Coverage', {
            'fields': (
                'lrc_amortization_pattern',
            )
        }),
        ('Acquisition Cost Treatment', {
            'fields': (
                'acquisition_cost_treatment',
            )
        }),
        ('Onerous Contract Testing', {
            'fields': (
                'onerous_test_frequency',
                'onerous_threshold_ratio'
            )
        }),
        ('Liability for Incurred Claims', {
            'fields': (
                'lic_calculation_method',
            )
        }),
        ('Automation Options', {
            'fields': (
                'auto_evaluate_paa_eligibility',
                'auto_run_onerous_test'
            )
        })
    )
#
#
# @admin.register(ProductGroupConfiguration)
# class ProductGroupConfigurationAdmin(admin.ModelAdmin):
#     list_display = [
#         'product_type',
#         'coverage_period_months',
#         'premium_pattern',
#         'risk_adjustment_percentage',
#         'created_at',
#         'updated_at'
#     ]
#
#     list_filter = [
#         'premium_pattern',
#         'product_type__product_line',
#         'product_type__measurement_model'
#     ]
#
#     search_fields = [
#         'product_type__name',
#         'product_type__code'
#     ]
#
#     raw_id_fields = ['product_type']
#
#     fieldsets = (
#         ('Product Information', {
#             'fields': ('product_type',)
#         }),
#         ('PAA Configuration', {
#             'fields': (
#                 'coverage_period_months',
#                 'premium_pattern',
#                 'risk_adjustment_percentage'
#             )
#         }),
#         ('Additional Settings', {
#             'fields': ('notes',),
#             'classes': ('collapse',)
#         })
#     )
