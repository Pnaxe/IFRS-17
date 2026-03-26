from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from import_export.admin import ImportExportModelAdmin

from .models import (
    LineOfBusiness,
    ValuationPeriod,
    IFRS4Balances,
    FinancialRatios,
    Cohort,
    LiabilityForIncurredClaims,
    LiabilityForRemainingCoverage,
    IFRS17IncomeStatement,
    IFRS17CalculationConfig,
    RawDataImport,
    RawContract,
    RawClaim,
    RawPremium
)
from .resources import (
    LineOfBusinessResource,
    ValuationPeriodResource,
    IFRS4BalancesResource,
    FinancialRatiosResource,
    CohortResource,
    LiabilityForIncurredClaimsResource,
    LiabilityForRemainingCoverageResource,
    IFRS17IncomeStatementResource
)


@admin.register(LineOfBusiness)
class LineOfBusinessAdmin(ImportExportModelAdmin):
    resource_class = LineOfBusinessResource
    list_display = ['code', 'name', 'zicarp_risk_margin', 'is_active', 'created_at']
    list_filter = ['is_active']
    search_fields = ['code', 'name']
    ordering = ['code']


@admin.register(ValuationPeriod)
class ValuationPeriodAdmin(ImportExportModelAdmin):
    resource_class = ValuationPeriodResource
    list_display = ['__str__', 'period_start', 'period_end', 'is_year_end', 'status', 'action_links']
    list_filter = ['year', 'quarter', 'status', 'is_year_end']
    search_fields = ['year', 'quarter', 'month']
    ordering = ['-year', '-quarter']
    readonly_fields = ['created_at', 'updated_at']

    fieldsets = (
        ('Period Information', {
            'fields': ('year', 'quarter', 'period_start', 'period_end', 'is_year_end')
        }),
        ('Status', {
            'fields': ('status',)
        }),
        ('Metadata', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )

    def action_links(self, obj):
        detail_url = reverse('staging:valuation_period_detail', args=[obj.id])
        return format_html(
            '<a class="button" href="{}">View Details</a>',
            detail_url
        )

    action_links.short_description = 'Actions'


class FinancialRatiosInline(admin.TabularInline):
    model = FinancialRatios
    extra = 0
    readonly_fields = ['loss_ratio', 'commission_ratio', 'expense_ratio', 'combined_ratio', 'profitability']
    can_delete = False


@admin.register(IFRS4Balances)
class IFRS4BalancesAdmin(ImportExportModelAdmin):
    resource_class = IFRS4BalancesResource
    list_display = [
        'valuation_period', 'line_of_business', 'currency', 'gross_written_premium',
        'unearned_premium_reserve', 'outstanding_claims_reserve', 'profitability_indicator'
    ]
    list_filter = ['valuation_period', 'line_of_business', 'currency']
    search_fields = ['line_of_business__name', 'line_of_business__code']
    ordering = ['-valuation_period', 'line_of_business']
    readonly_fields = ['net_written_premium', 'net_commission', 'created_at', 'updated_at']
    inlines = [FinancialRatiosInline]

    fieldsets = (
        ('Identification', {
            'fields': ('valuation_period', 'line_of_business', 'currency')
        }),
        ('Premium Data', {
            'fields': (
                'gross_written_premium',
                'net_written_premium',
                'unearned_premium_reserve'
            )
        }),
        ('Claims Data', {
            'fields': (
                'outstanding_claims_reserve',
                'ibnr_reserve',
                'claims_paid',
                'claims_incurred'
            )
        }),
        ('Expense Data', {
            'fields': (
                'commission_paid',
                'commission_income',
                'acquisition_expenses',
                'attributable_expenses'
            )
        }),
        ('Reinsurance', {
            'fields': (
                'reinsurance_premium_ceded',
                'reinsurance_commission_received',
                'reinsurance_recoveries'
            ),
            'classes': ('collapse',)
        }),
        ('Metadata', {
            'fields': ('data_source', 'notes', 'created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )

    def profitability_indicator(self, obj):
        try:
            ratio = obj.ratios
            color_map = {
                'P': 'green',
                'M': 'orange',
                'L': 'red'
            }
            color = color_map.get(ratio.profitability, 'gray')
            return format_html(
                '<span style="color: {}; font-weight: bold;">{} ({}%)</span>',
                color,
                ratio.get_profitability_display(),
                f"{float(ratio.combined_ratio):.2f}"
            )
        except:
            return '-'

    profitability_indicator.short_description = 'Profitability'


@admin.register(FinancialRatios)
class FinancialRatiosAdmin(ImportExportModelAdmin):
    resource_class = FinancialRatiosResource
    list_display = [
        'get_lob', 'get_period', 'loss_ratio_display', 'commission_ratio_display',
        'expense_ratio_display', 'combined_ratio_display', 'profitability_badge'
    ]
    list_filter = ['profitability', 'ifrs4_balance__valuation_period', 'ifrs4_balance__line_of_business']
    search_fields = ['ifrs4_balance__line_of_business__name']
    readonly_fields = [
        'loss_ratio', 'commission_ratio', 'expense_ratio',
        'combined_ratio', 'profitability', 'calculated_at'
    ]

    def get_lob(self, obj):
        return obj.ifrs4_balance.line_of_business.name

    get_lob.short_description = 'Line of Business'
    get_lob.admin_order_field = 'ifrs4_balance__line_of_business__name'

    def get_period(self, obj):
        return str(obj.ifrs4_balance.valuation_period)

    get_period.short_description = 'Period'
    get_period.admin_order_field = 'ifrs4_balance__valuation_period'

    def loss_ratio_display(self, obj):
        return f"{float(obj.loss_ratio):.2f}%"

    loss_ratio_display.short_description = 'Loss Ratio'

    def commission_ratio_display(self, obj):
        return f"{float(obj.commission_ratio):.2f}%"

    commission_ratio_display.short_description = 'Commission Ratio'

    def expense_ratio_display(self, obj):
        return f"{float(obj.expense_ratio):.2f}%"

    expense_ratio_display.short_description = 'Expense Ratio'

    def combined_ratio_display(self, obj):
        ratio_value = float(obj.combined_ratio)
        color = 'green' if ratio_value < 90 else 'orange' if ratio_value < 95 else 'red'
        return format_html(
            '<span style="color: {}; font-weight: bold;">{}%</span>',
            color,
            f"{ratio_value:.2f}"
        )

    combined_ratio_display.short_description = 'Combined Ratio'

    def profitability_badge(self, obj):
        badge_map = {
            'P': ('✓ Profitable', 'green'),
            'M': ('⚠ At Risk', 'orange'),
            'L': ('✗ Onerous', 'red')

        }

        text, color = badge_map.get(obj.profitability, ('Unknown', 'gray'))
        return format_html(
            '<span style="background-color: {}; color: white; padding: 3px 8px; border-radius: 3px;">{}</span>',
            color,
            text
        )


    profitability_badge.short_description = 'Status'


@admin.register(Cohort)
class CohortAdmin(ImportExportModelAdmin):
    resource_class = CohortResource
    list_display = ['code', 'line_of_business', 'currency', 'inception_year', 'inception_quarter', 'profitability_badge',
                    'is_active']
    list_filter = ['profitability', 'inception_year', 'inception_quarter', 'is_active', 'line_of_business', 'currency']
    search_fields = ['code', 'line_of_business__name', 'currency__code']
    ordering = ['-inception_year', '-inception_quarter', 'line_of_business', 'currency']

    def profitability_badge(self, obj):
        badge_map = {
            'P': ('Profitable', 'green'),
            'M': ('At Risk', 'orange'),
            'L': ('Onerous', 'red')
        }
        text, color = badge_map.get(obj.profitability, ('Unknown', 'gray'))
        return format_html(
            '<span style="background-color: {}; color: white; padding: 3px 8px; border-radius: 3px;">{}</span>',
            color,
            text
        )

    profitability_badge.short_description = 'Profitability'


@admin.register(LiabilityForIncurredClaims)
class LiabilityForIncurredClaimsAdmin(ImportExportModelAdmin):
    resource_class = LiabilityForIncurredClaimsResource
    list_display = [
        'cohort', 'valuation_period', 'gross_best_estimate_display',
        'gross_risk_adjustment_display', 'gross_lic_total_display', 'net_lic_total_display'
    ]
    list_filter = ['valuation_period', 'cohort__line_of_business']
    search_fields = ['cohort__code']
    readonly_fields = [
        'gross_best_estimate', 'gross_risk_adjustment', 'gross_lic_total',
        'reinsurance_best_estimate', 'reinsurance_risk_adjustment', 'reinsurance_lic_total',
        'net_lic_total', 'calculated_at'
    ]

    fieldsets = (
        ('Identification', {
            'fields': ('valuation_period', 'cohort')
        }),
        ('Gross Amounts', {
            'fields': (
                'gross_ocr',
                'gross_ibnr',
                'gross_best_estimate',
                'gross_risk_adjustment',
                'gross_lic_total'
            )
        }),
        ('Reinsurance Amounts', {
            'fields': (
                'reinsurance_ocr',
                'reinsurance_ibnr',
                'reinsurance_best_estimate',
                'reinsurance_risk_adjustment',
                'reinsurance_lic_total'
            ),
            'classes': ('collapse',)
        }),
        ('Net Amount', {
            'fields': ('net_lic_total', 'calculated_at')
        })
    )

    def gross_best_estimate_display(self, obj):
        return f"{float(obj.gross_best_estimate):,.2f}"

    gross_best_estimate_display.short_description = 'Best Estimate'

    def gross_risk_adjustment_display(self, obj):
        return f"{float(obj.gross_risk_adjustment):,.2f}"

    gross_risk_adjustment_display.short_description = 'Risk Adjustment'

    def gross_lic_total_display(self, obj):
        return format_html('<strong>{}</strong>', f"{float(obj.gross_lic_total):,.2f}")

    gross_lic_total_display.short_description = 'Gross LIC'

    def net_lic_total_display(self, obj):
        return format_html('<strong>{}</strong>', f"{float(obj.net_lic_total):,.2f}")

    net_lic_total_display.short_description = 'Net LIC'


@admin.register(LiabilityForRemainingCoverage)
class LiabilityForRemainingCoverageAdmin(ImportExportModelAdmin):
    resource_class = LiabilityForRemainingCoverageResource
    list_display = [
        'cohort', 'valuation_period', 'gross_upr_display', 'gross_dac_display',
        'gross_loss_component_display', 'gross_lrc_total_display', 'net_lrc_total_display'
    ]
    list_filter = ['valuation_period', 'cohort__line_of_business']
    search_fields = ['cohort__code']
    readonly_fields = [
        'gross_lrc_total', 'reinsurance_lrc_total', 'net_lrc_total', 'calculated_at'
    ]

    fieldsets = (
        ('Identification', {
            'fields': ('valuation_period', 'cohort')
        }),
        ('Gross Amounts', {
            'fields': (
                'gross_upr',
                'gross_dac',
                'gross_loss_component',
                'gross_lrc_total'
            )
        }),
        ('Reinsurance Amounts', {
            'fields': (
                'reinsurance_upr',
                'reinsurance_lrc_total'
            ),
            'classes': ('collapse',)
        }),
        ('Net Amount', {
            'fields': ('net_lrc_total', 'calculated_at')
        })
    )

    def gross_upr_display(self, obj):
        return f"{float(obj.gross_upr):,.2f}"

    gross_upr_display.short_description = 'UPR'

    def gross_dac_display(self, obj):
        return f"{float(obj.gross_dac):,.2f}"

    gross_dac_display.short_description = 'DAC'

    def gross_loss_component_display(self, obj):
        if obj.gross_loss_component > 0:
            return format_html('<span style="color: red; font-weight: bold;">{}</span>', f"{float(obj.gross_loss_component):,.2f}")
        return f"{float(obj.gross_loss_component):,.2f}"

    gross_loss_component_display.short_description = 'Loss Component'

    def gross_lrc_total_display(self, obj):
        return format_html('<strong>{}</strong>', f"{float(obj.gross_lrc_total):,.2f}")

    gross_lrc_total_display.short_description = 'Gross LRC'

    def net_lrc_total_display(self, obj):
        return format_html('<strong>{}</strong>', f"{float(obj.net_lrc_total):,.2f}")

    net_lrc_total_display.short_description = 'Net LRC'


@admin.register(IFRS17IncomeStatement)
class IFRS17IncomeStatementAdmin(ImportExportModelAdmin):
    resource_class = IFRS17IncomeStatementResource
    list_display = [
        'cohort', 'valuation_period', 'insurance_revenue_display',
        'total_insurance_service_expenses_display', 'insurance_service_result_display'
    ]
    list_filter = ['valuation_period', 'cohort__line_of_business']
    search_fields = ['cohort__code']
    readonly_fields = [
        'total_insurance_service_expenses', 'net_reinsurance_result',
        'insurance_service_result', 'calculated_at'
    ]

    fieldsets = (
        ('Identification', {
            'fields': ('valuation_period', 'cohort')
        }),
        ('Insurance Revenue', {
            'fields': ('insurance_revenue',)
        }),
        ('Insurance Service Expenses', {
            'fields': (
                'incurred_claims',
                'amortization_of_acquisition_costs',
                'other_expenses',
                'total_insurance_service_expenses'
            )
        }),
        ('Reinsurance Result', {
            'fields': (
                'reinsurance_expenses',
                'reinsurance_income',
                'net_reinsurance_result'
            ),
            'classes': ('collapse',)
        }),
        ('Insurance Service Result', {
            'fields': ('insurance_service_result', 'calculated_at')
        })
    )

    def insurance_revenue_display(self, obj):
        return f"{float(obj.insurance_revenue):,.2f}"

    insurance_revenue_display.short_description = 'Revenue'

    def total_insurance_service_expenses_display(self, obj):
        return f"({float(obj.total_insurance_service_expenses):,.2f})"

    total_insurance_service_expenses_display.short_description = 'Total Expenses'

    def insurance_service_result_display(self, obj):
        if obj.insurance_service_result >= 0:
            return format_html(
                '<span style="color: green; font-weight: bold;">{}</span>',
                f"{float(obj.insurance_service_result):,.2f}"
            )
        else:
            return format_html(
                '<span style="color: red; font-weight: bold;">({})</span>',
                f"{float(abs(obj.insurance_service_result)):,.2f}"
            )

    insurance_service_result_display.short_description = 'Service Result'


@admin.register(IFRS17CalculationConfig)
class IFRS17CalculationConfigAdmin(admin.ModelAdmin):
    """Admin interface for IFRS 17 Calculation Configuration"""
    list_display = [
        'name', 'is_active_badge', 'effective_date', 'expiry_date',
        'profitable_threshold', 'marginal_threshold', 'risk_adjustment_method_display',
        'created_at'
    ]
    list_filter = ['is_active', 'risk_adjustment_method', 'lic_calculation_method', 'effective_date']
    search_fields = ['name', 'notes']
    ordering = ['-effective_date', '-created_at']
    readonly_fields = ['created_at', 'updated_at', 'created_by', 'updated_by']

    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'is_active', 'effective_date', 'expiry_date', 'notes')
        }),
        ('Profitability Thresholds', {
            'fields': (
                'profitable_threshold',
                'marginal_threshold',
            ),
            'description': 'Combined ratio thresholds for profitability classification (in percentage)'
        }),
        ('IBNR & DAC Settings', {
            'fields': (
                'ibnr_percentage',
                'dac_percentage',
            ),
            'description': 'IBNR as % of Net Written Premium, DAC as % of UPR'
        }),
        ('Risk Adjustment Settings', {
            'fields': (
                'risk_adjustment_method',
                'risk_adjustment_percentage',
                'risk_adjustment_confidence_level',
                'cost_of_capital_rate',
            ),
            'description': 'Settings for calculating risk adjustment for LIC'
        }),
        ('LIC Calculation Settings', {
            'fields': ('lic_calculation_method',)
        }),
        ('Discounting Settings', {
            'fields': (
                'apply_discounting',
                'discount_rate_source',
                'default_discount_rate',
            ),
            'classes': ('collapse',)
        }),
        ('Metadata', {
            'fields': ('created_at', 'updated_at', 'created_by', 'updated_by'),
            'classes': ('collapse',)
        })
    )

    def is_active_badge(self, obj):
        """Display active status with badge"""
        if obj.is_active:
            return format_html(
                '<span style="background-color: green; color: white; padding: 3px 8px; border-radius: 3px;">Active</span>'
            )
        else:
            return format_html(
                '<span style="background-color: gray; color: white; padding: 3px 8px; border-radius: 3px;">Inactive</span>'
            )

    is_active_badge.short_description = 'Status'

    def risk_adjustment_method_display(self, obj):
        """Display risk adjustment method with percentage if applicable"""
        method = obj.get_risk_adjustment_method_display()
        if obj.risk_adjustment_method == 'PERCENTAGE_OF_CLAIMS':
            return f"{method} ({obj.risk_adjustment_percentage}%)"
        elif obj.risk_adjustment_method == 'COST_OF_CAPITAL':
            return f"{method} ({obj.cost_of_capital_rate * 100:.2f}%)"
        return method

    risk_adjustment_method_display.short_description = 'Risk Adjustment'

    def save_model(self, request, obj, form, change):
        """Set created_by/updated_by on save"""
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


# ============================================================================
# RAW DATA ADMIN
# ============================================================================

@admin.register(RawDataImport)
class RawDataImportAdmin(admin.ModelAdmin):
    list_display = ['source_system', 'file_name', 'valuation_period', 'status', 'imported_records', 'error_count', 'import_date']
    list_filter = ['status', 'source_system', 'valuation_period', 'import_date']
    search_fields = ['file_name', 'source_system']
    readonly_fields = ['import_date', 'created_at', 'updated_at']
    ordering = ['-import_date']
    autocomplete_fields = ['valuation_period']


@admin.register(RawContract)
class RawContractAdmin(admin.ModelAdmin):
    list_display = ['contract_number', 'line_of_business_code', 'premium_amount', 'currency_code', 'is_processed', 'inception_date', 'expiry_date']
    list_filter = ['is_processed', 'line_of_business_code', 'currency_code', 'inception_date', 'expiry_date']
    search_fields = ['contract_number', 'line_of_business_code']
    readonly_fields = ['import_date', 'created_at', 'updated_at']
    ordering = ['-import_date']


@admin.register(RawClaim)
class RawClaimAdmin(admin.ModelAdmin):
    list_display = ['claim_number', 'contract_number', 'line_of_business_code', 'paid_amount', 'currency_code', 'is_processed', 'import_date']
    list_filter = ['is_processed', 'line_of_business_code', 'currency_code', 'import_date']
    search_fields = ['claim_number', 'contract_number', 'line_of_business_code']
    readonly_fields = ['import_date', 'created_at', 'updated_at']
    ordering = ['-import_date']


@admin.register(RawPremium)
class RawPremiumAdmin(admin.ModelAdmin):
    list_display = ['premium_id', 'contract_number', 'line_of_business_code', 'premium_amount', 'currency_code', 'is_processed', 'import_date']
    list_filter = ['is_processed', 'line_of_business_code', 'currency_code', 'import_date']
    search_fields = ['premium_id', 'contract_number', 'line_of_business_code']
    readonly_fields = ['import_date', 'created_at', 'updated_at']
    ordering = ['-import_date']
