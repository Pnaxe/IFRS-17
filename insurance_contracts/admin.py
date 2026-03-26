from django.contrib import admin
from django.contrib.auth import get_user_model
from import_export import resources, fields
from import_export.admin import ImportExportModelAdmin
from import_export.widgets import ForeignKeyWidget

from core.admin import BaseResource, BaseModelAdmin
from core.widgets import SafeDecimalWidget
from core.models import Currency, Country, BusinessUnit
from .models import (
    ProductLine, ProductType, Portfolio, CohortGroup, InsuranceContract,
    ImportHistory, ContractBoundary, CoverageUnit, LiabilityComponent,
    ContractModification, InvestmentComponent, DiscretionaryParticipationFeature,
    Claim, ClaimPayment, PremiumPayment
)
from .resources import ProductLineResource, ProductTypeResource, PortfolioResource, CohortGroupResource, InsuranceContractResource

User = get_user_model()


@admin.register(ProductLine)
class ProductLineAdmin(BaseModelAdmin):
    resource_class = ProductLineResource
    list_display = ['code', 'name', 'business_unit', 'created_by', 'created_at']
    search_fields = ['code', 'name']
    list_filter = ['business_unit']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    ordering = ['code']

@admin.register(ProductType)
class ProductTypeAdmin(BaseModelAdmin):
    resource_class = ProductTypeResource
    list_display = [
        'code', 'name', 'product_line', 'measurement_model', 
        'coverage_period_months', 'created_by', 'created_at'
    ]
    search_fields = ['code', 'name']
    list_filter = [
        'measurement_model', 'product_line',
        'has_discretionary_participation'
    ]
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    ordering = ['code']

@admin.register(Portfolio)
class PortfolioAdmin(BaseModelAdmin):
    resource_class = PortfolioResource
    list_display = ['code', 'name', 'currency','business_unit', 'created_by', 'created_at']
    search_fields = ['code', 'name']
    list_filter = ['business_unit']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    ordering = ['code']

@admin.register(CohortGroup)
class CohortGroupAdmin(BaseModelAdmin):
    resource_class = CohortGroupResource
    list_display = [
        'code', 'name', 'portfolio', 'issue_year',
        'profitability_group', 'valuation_status', 'created_by', 'created_at'
    ]
    search_fields = ['code', 'name']
    list_filter = [
        'portfolio', 'issue_year', 'profitability_group',
        'valuation_status'
    ]
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    ordering = ['-issue_year', 'code']

@admin.register(InsuranceContract)
class InsuranceContractAdmin(BaseModelAdmin):
    resource_class = InsuranceContractResource
    list_display = [
        'contract_number', 'product_type', 'inception_date',
        'sum_assured', 'modal_premium', 'premium_frequency','total_premium',  'contract_status',
        'created_by', 'created_at'
    ]
    search_fields = [
        'contract_number', 'product_type__code',
        'product_type__name'
    ]
    list_filter = [
        'contract_status', 'premium_frequency',
        'insured_gender', 'insured_smoking_status',
        'contract_currency',
        'product_type__portfolio'
    ]
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    date_hierarchy = 'inception_date'
    ordering = ['-inception_date']

    fieldsets = (
        ('Basic Information', {
            'fields': (
                'contract_number', 'cohort_group', 'contract_status',
                'created_by', 'created_at', 'updated_by', 'updated_at'
            )
        }),
        ('Dates', {
            'fields': (
                'inception_date', 'issue_date',
                'maturity_date'
            )
        }),
        ('Financial Details', {
            'fields': (
                'sum_assured',
                'modal_premium', 'premium_frequency',
            )
        }),
        ('Reinsurance Financial Details', {
            'fields': (
                'reinsurance_type', 'reinsurer_name', 'reinsurer_rating',
                'coverage_percentage', 'retention_amount', 'limit_amount',
                'reinsurance_premium_amount', 'commission_amount', 'profit_commission_amount',
                'cedent', 'reinsurance_contract',
            ),
            'classes': ('collapse',)
        }),
        ('Insured Details', {
            'fields': (
                'date_of_birth', 'insured_gender',
                'insured_smoking_status'
            )
        }),
        ('Geography and Currency', {
            'fields': (
                'contract_currency',
            )
        }),
        ('Additional Features', {
            'fields': (
                'riders', 'bonus_options', 'surrender_charge_schedule'
            ),
            'classes': ('collapse',)
        })
    )


# Resources for additional models
class ImportHistoryResource(BaseResource):
    class Meta:
        model = ImportHistory
        import_id_fields = ['id']
        fields = (
            'resource_type', 'file_name', 'file_size', 'status',
            'total_rows', 'imported_count', 'created_count', 'updated_count',
            'skipped_count', 'error_count', 'start_time', 'end_time',
            'duration_seconds', 'created_by', 'updated_by'
        )
        export_order = fields

# Admin classes for additional models
@admin.register(ImportHistory)
class ImportHistoryAdmin(BaseModelAdmin):
    resource_class = ImportHistoryResource
    list_display = [
        'resource_type', 'file_name', 'status', 'total_rows',
        'imported_count', 'error_count', 'start_time', 'duration_seconds'
    ]
    list_filter = ['resource_type', 'status', 'start_time']
    search_fields = ['file_name', 'resource_type']
    readonly_fields = [
        'created_by', 'created_at', 'updated_by', 'updated_at',
        'start_time', 'end_time', 'duration_seconds'
    ]
    ordering = ['-start_time']


@admin.register(ContractBoundary)
class ContractBoundaryAdmin(BaseModelAdmin):
    list_display = [
        'contract', 'boundary_start_date', 'boundary_end_date',
        'has_substantive_rights', 'reassessment_frequency', 'assessment_date'
    ]
    list_filter = ['has_substantive_rights', 'reassessment_frequency']
    search_fields = ['contract__contract_number']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    date_hierarchy = 'boundary_start_date'


@admin.register(CoverageUnit)
class CoverageUnitAdmin(BaseModelAdmin):
    list_display = [
        'contract', 'period_start_date', 'period_end_date',
        'coverage_units_current', 'coverage_basis', 'release_pattern'
    ]
    list_filter = ['coverage_basis', 'release_pattern']
    search_fields = ['contract__contract_number']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    date_hierarchy = 'period_start_date'


@admin.register(LiabilityComponent)
class LiabilityComponentAdmin(BaseModelAdmin):
    list_display = [
        'contract', 'valuation_date', 'total_lrc', 'total_lic',
        'closing_csm', 'risk_adjustment'
    ]
    list_filter = ['valuation_date']
    search_fields = ['contract__contract_number']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    date_hierarchy = 'valuation_date'


@admin.register(ContractModification)
class ContractModificationAdmin(BaseModelAdmin):
    list_display = [
        'contract', 'modification_date', 'modification_type',
        'is_substantive', 'accounting_treatment', 'approved_by'
    ]
    list_filter = ['modification_type', 'is_substantive', 'accounting_treatment']
    search_fields = ['contract__contract_number', 'modification_reason']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    date_hierarchy = 'modification_date'


@admin.register(InvestmentComponent)
class InvestmentComponentAdmin(BaseModelAdmin):
    list_display = [
        'contract', 'component_name', 'component_type',
        'initial_amount', 'current_value', 'is_separated'
    ]
    list_filter = ['component_type', 'is_separated', 'accounting_standard']
    search_fields = ['contract__contract_number', 'component_name']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']


@admin.register(DiscretionaryParticipationFeature)
class DiscretionaryParticipationFeatureAdmin(BaseModelAdmin):
    list_display = [
        'contract', 'has_direct_participation', 'participation_rate',
        'variable_fee_basis', 'has_minimum_guarantee'
    ]
    list_filter = ['has_direct_participation', 'variable_fee_basis', 'has_minimum_guarantee']
    search_fields = ['contract__contract_number']
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']

# Claims and Payments Admin
class ClaimResource(BaseResource):
    contract = fields.Field(
        column_name='contract_number',
        attribute='contract',
        widget=ForeignKeyWidget(InsuranceContract, 'contract_number')
    )
    
    # Decimal fields with safe handling
    claim_amount = fields.Field(
        column_name='claim_amount',
        attribute='claim_amount',
        widget=SafeDecimalWidget(allow_null=True)  # has null=True, blank=True
    )
    settled_amount = fields.Field(
        column_name='settled_amount',
        attribute='settled_amount',
        widget=SafeDecimalWidget(allow_null=True)  # has null=True, blank=True
    )
    reinsurer_recovery_amount = fields.Field(
        column_name='reinsurer_recovery_amount',
        attribute='reinsurer_recovery_amount',
        widget=SafeDecimalWidget(allow_null=True)  # has null=True, blank=True
    )

    class Meta:
        model = Claim
        import_id_fields = ['claim_id']
        fields = (
            'claim_id', 'contract', 'claim_date', 'reported_date',
            'settled_date', 'claim_amount', 'settled_amount',
            'assessor_notes', 'reinsurer_recovery_amount',
            'reinsurer_recovery_date', 'created_by', 'updated_by'
        )
        export_order = fields


class ClaimPaymentInline(admin.TabularInline):
    model = ClaimPayment
    extra = 0
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    fields = [
        'payment_date', 'payment_amount', 'payment_method',
        'reference_number', 'payee_name', 'payment_notes'
    ]


@admin.register(Claim)
class ClaimAdmin(BaseModelAdmin):
    resource_class = ClaimResource
    list_display = [
        'claim_id', 'contract', 'claim_date',
        'reported_date', 'claim_amount', 'settled_amount',
        'claim_status_display', 'is_settled'
    ]
    list_filter = [
        'claim_date', 'reported_date'
    ]
    search_fields = [
        'claim_id', 'contract__contract_number'
    ]
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at', 'claim_status_display']
    date_hierarchy = 'claim_date'
    ordering = ['-claim_date']
    inlines = [ClaimPaymentInline]
    
    fieldsets = (
        ('Basic Information', {
            'fields': (
                'claim_id', 'contract', 'claim_status_display',
                'created_by', 'created_at', 'updated_by', 'updated_at'
            )
        }),
        ('Dates', {
            'fields': (
                'claim_date', 'reported_date', 'settled_date'
            )
        }),
        ('Financial Details', {
            'fields': (
                'claim_amount', 'settled_amount'
            )
        }),
        ('Reinsurer Recovery', {
            'fields': (
                'reinsurer_recovery_amount', 'reinsurer_recovery_date'
            )
        }),
        ('Processing Details', {
            'fields': (
                'assessor_notes',
            )
        })
    )


class ClaimPaymentResource(BaseResource):
    claim = fields.Field(
        column_name='claim_id',
        attribute='claim',
        widget=ForeignKeyWidget(Claim, 'claim_id')
    )

    class Meta:
        model = ClaimPayment
        import_id_fields = ['reference_number']
        fields = (
            'claim', 'payment_date', 'payment_amount', 'payment_method',
            'reference_number', 'payee_name', 'bank_details',
            'payment_notes', 'created_by', 'updated_by'
        )
        export_order = fields


@admin.register(ClaimPayment)
class ClaimPaymentAdmin(BaseModelAdmin):
    resource_class = ClaimPaymentResource
    list_display = [
        'reference_number', 'claim', 'payment_date',
        'payment_amount', 'payment_method', 'payee_name'
    ]
    list_filter = [
        'payment_method', 'payment_date'
    ]
    search_fields = [
        'reference_number', 'claim__claim_id',
        'claim__contract__contract_number', 'payee_name'
    ]
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    date_hierarchy = 'payment_date'
    ordering = ['-payment_date']


class PremiumPaymentResource(BaseResource):
    contract = fields.Field(
        column_name='contract_number',
        attribute='contract',
        widget=ForeignKeyWidget(InsuranceContract, 'contract_number')
    )
    
    # Decimal fields with safe handling
    premium_amount = fields.Field(
        column_name='premium_amount',
        attribute='premium_amount',
        widget=SafeDecimalWidget(allow_null=True)  # has null=True, blank=True
    )
    payment_amount = fields.Field(
        column_name='payment_amount',
        attribute='payment_amount',
        widget=SafeDecimalWidget(allow_null=True)  # has null=True, blank=True
    )
    late_fees = fields.Field(
        column_name='late_fees',
        attribute='late_fees',
        widget=SafeDecimalWidget(allow_null=False)  # has default=Decimal('0.00')
    )

    class Meta:
        model = PremiumPayment
        import_id_fields = ['reference_number']
        fields = (
            'contract', 'due_date', 'payment_date', 'premium_amount',
            'payment_amount', 'late_fees', 'payment_method',
            'payment_status', 'reference_number', 'payment_notes',
            'grace_period_days', 'created_by', 'updated_by'
        )
        export_order = fields


class PremiumPaymentInline(admin.TabularInline):
    model = PremiumPayment
    extra = 0
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    fields = [
        'due_date', 'payment_date', 'premium_amount', 'payment_amount',
        'late_fees', 'payment_status', 'payment_method', 'reference_number'
    ]
    ordering = ['-due_date']


@admin.register(PremiumPayment)
class PremiumPaymentAdmin(BaseModelAdmin):
    resource_class = PremiumPaymentResource
    list_display = [
        'contract', 'due_date', 'payment_date', 'premium_amount',
        'payment_amount', 'payment_status', 'is_overdue', 'days_overdue'
    ]
    list_filter = [
        'payment_status', 'payment_method', 'due_date', 'payment_date'
    ]
    search_fields = [
        'contract__contract_number', 'reference_number'
    ]
    readonly_fields = ['created_by', 'created_at', 'updated_by', 'updated_at']
    date_hierarchy = 'due_date'
    ordering = ['-due_date']
    
    fieldsets = (
        ('Basic Information', {
            'fields': (
                'contract', 'payment_status',
                'created_by', 'created_at', 'updated_by', 'updated_at'
            )
        }),
        ('Dates', {
            'fields': (
                'due_date', 'payment_date', 'grace_period_days'
            )
        }),
        ('Financial Details', {
            'fields': (
                'premium_amount', 'payment_amount', 'late_fees'
            )
        }),
        ('Payment Details', {
            'fields': (
                'payment_method', 'reference_number', 'payment_notes'
            )
        })
    )
