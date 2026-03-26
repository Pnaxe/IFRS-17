"""
Enterprise Valuations Admin Configuration
"""
from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse
from django.utils import timezone
from import_export import resources
from import_export.admin import ImportExportModelAdmin
from import_export.widgets import ForeignKeyWidget
from decimal import Decimal

from core.admin import BaseResource
from core.widgets import SafeDecimalWidget
from core.models import Currency, BusinessUnit
from .models import (
    AssumptionSet,
    ValuationRun,
    ChartOfAccounts,
    MeasurementPeriod,
    JournalEntry,
    GeneralLedger,
    ProfitAndLoss,
    ProductLineReconciliation,
    BalanceSheet,
    ContractValuationResult,
    CohortGroupValuationResult,
    PAAValuationResult,
    ValuationError,
    ValuationConfiguration,
    InsuranceContractLiabilityReconciliation,
)


# Import/Export Resources
class AssumptionSetResource(resources.ModelResource):
    class Meta:
        model = AssumptionSet
        fields = ('id', 'name', 'description', 'version', 'is_active', 'effective_date', 'created_by__username', 'created_at')


class ValuationRunResource(resources.ModelResource):
    class Meta:
        model = ValuationRun
        fields = ('id', 'run_name', 'description', 'valuation_date', 'status', 
                 'calculation_method', 'total_contracts_processed', 'created_by__username', 'created_at')


class ChartOfAccountsResource(BaseResource):
    currency = resources.Field(
        column_name='currency',
        attribute='currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )
    parent_account = resources.Field(
        column_name='parent_account',
        attribute='parent_account',
        widget=ForeignKeyWidget(ChartOfAccounts, 'account_code')
    )
    business_unit = resources.Field(
        column_name='business_unit',
        attribute='business_unit',
        widget=ForeignKeyWidget(BusinessUnit, 'name')
    )
    
    # Decimal fields with safe handling
    balance_validation_percentage = resources.Field(
        column_name='balance_validation_percentage',
        attribute='balance_validation_percentage',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('10.00'))
    )
    initial_balance_amount = resources.Field(
        column_name='initial_balance_amount',
        attribute='initial_balance_amount',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('0.00'))
    )

    class Meta:
        model = ChartOfAccounts
        import_id_fields = ('account_code',)
        fields = (
            'id', 'account_code', 'account_name', 'account_description', 'account_type', 
            'account_category', 'parent_account', 'level', 'is_group_header',
            'appears_in_balance_sheet', 'appears_in_income_statement', 'appears_in_oci',
            'is_ifrs17_account', 'ifrs17_component', 'ifrs4_component', 'insurance_contract_type',
            'measurement_model', 'currency', 'is_active', 'allow_posting',
            'is_system_account', 'is_tax_affected', 'tax_classification',
            'is_consolidation_account', 'product_line', 'business_unit',
            'balance_validation_percentage', 'initial_balance_amount', 'initial_balance_date',
            'initial_balance_journal_entry', 'created_by', 'updated_by',
            'created_at', 'updated_at'
        )


class MeasurementPeriodResource(resources.ModelResource):
    class Meta:
        model = MeasurementPeriod
        fields = ('id', 'period_name', 'period_code', 'start_date', 'end_date', 'status', 'period_type')


class GeneralLedgerResource(resources.ModelResource):
    class Meta:
        model = GeneralLedger
        fields = ('id', 'journal_entry__entry_number', 'account__account_code', 'entry_date', 
                 'debit_amount', 'credit_amount', 'entry_status', 'ifrs17_component')


class JournalEntryResource(resources.ModelResource):
    class Meta:
        model = JournalEntry
        fields = (
            'id', 'entry_number', 'entry_date', 'posting_date', 'entry_type', 
            'description', 'reference', 'status', 'debit_account__account_code', 
            'credit_account__account_code', 'amount', 'functional_currency_amount',
            'currency__code', 'exchange_rate', 'ifrs17_component', 
            'contract__contract_number', 'cohort_group__name', 
            'valuation_run__run_name', 'product_line', 'is_reversal', 
            'original_entry__entry_number', 'reversal_reason', 'prepared_by__username',
            'approved_by__username', 'posted_by__username', 'approved_date', 
            'posted_date', 'source_system', 'batch_id', 'notes', 'created_at', 
            'updated_at'
        )


class ProfitAndLossResource(resources.ModelResource):
    class Meta:
        model = ProfitAndLoss
        fields = ('id', 'statement_date', 'insurance_revenue', 'incurred_claims')


class ProductLineReconciliationResource(resources.ModelResource):
    class Meta:
        model = ProductLineReconciliation
        fields = ('id', 'base_measurement_period__period_name', 'product_line', 'reconciliation_type', 'base_opening_balance')


class BalanceSheetResource(resources.ModelResource):
    class Meta:
        model = BalanceSheet
        fields = ('id', 'statement_date', 'currency__code', 'cash_and_cash_equivalents')





class ContractValuationResultResource(resources.ModelResource):
    class Meta:
        model = ContractValuationResult
        fields = ('id', 'valuation_run__run_name', 'contract__contract_number', 
                 'risk_adjustment', 'has_errors')


class CohortGroupValuationResultResource(resources.ModelResource):
    class Meta:
        model = CohortGroupValuationResult
        fields = (
            'id', 'valuation_run__run_name', 'cohort_group__name', 
            'total_contracts', 'active_contracts', 'contracts_with_errors', 'onerous_contracts',
            'total_initial_lrc', 'total_lrc_amortization', 'total_lrc_interest_accretion', 'total_closing_lrc',
            'total_reported_claims', 'total_ibnr_claims', 'total_lic_risk_adjustment', 'total_lic_interest_accretion', 'total_lic',
            'total_premiums_received', 'total_commission_paid', 'total_reinsurance_premiums_ceded', 'total_ceding_commission_received',
            'total_insurance_revenue', 'total_incurred_claims', 'total_reinsurance_recovery_on_claims', 'total_claim_payments',
            'total_insurance_finance_expense', 'total_reinsurance_recoverables', 'total_reinsurance_asset', 'total_expected_credit_loss',
            'total_net_lic', 'total_onerous_loss', 'total_current_coverage_units', 'total_remaining_coverage_units',
            'total_coverage_period_days', 'total_elapsed_period_days', 'total_coverage_units_current', 'total_coverage_units_remaining',
            'weighted_avg_discount_rate', 'weighted_avg_risk_adjustment', 'loss_ratio', 'reinsurance_ratio', 'coverage_utilization',
            'created_at', 'updated_at'
        )


class PAAValuationResultResource(resources.ModelResource):
    class Meta:
        model = PAAValuationResult
        fields = ('id', 'valuation_run__run_name', 'contract__contract_number', 
                 'initial_lrc', 'closing_lrc', 'total_lic', 'is_onerous', 'has_errors')


class ValuationErrorResource(resources.ModelResource):
    class Meta:
        model = ValuationError
        fields = ('id', 'valuation_run__run_name', 'error_type', 'error_message', 'severity', 'created_at')


class ValuationConfigurationResource(resources.ModelResource):
    class Meta:
        model = ValuationConfiguration
        fields = ('id', 'name', 'description', 'default_calculation_method', 
                 'is_active', 'created_by__username', 'created_at')





class InsuranceContractLiabilityReconciliationResource(resources.ModelResource):
    class Meta:
        model = InsuranceContractLiabilityReconciliation
        fields = ('id', 'valuation_run__run_name', 'period_start', 'period_end', 'insurance_revenue', 'cash_flows')


@admin.register(ValuationRun)
class ValuationRunAdmin(ImportExportModelAdmin):
    """Admin interface for Enterprise Valuation Runs"""
    resource_class = ValuationRunResource
    
    list_display = [
        'run_name', 'status', 'valuation_date', 'calculation_method',
        'total_contracts_processed', 'progress_percentage', 'created_by', 'created_at'
    ]
    
    list_filter = [
        'status', 'calculation_method',
        'include_all_active_contracts', 'created_at'
    ]
    
    search_fields = ['run_name', 'description', 'created_by__username']
    
    readonly_fields = [
    #     'status', 'progress_percentage', 'start_time', 'end_time',
    #     'execution_duration_seconds', 'total_contracts_processed',
    #     'contracts_with_errors', 'total_lrc', 'total_csm',
    #     'total_risk_adjustment', 
     'created_at', 'updated_at'
    ]

    fieldsets = (
        ('Basic Information', {
            'fields': ('run_name', 'description', 'valuation_date', 'business_unit', 'created_by')
        }),
        ('Configuration', {
            'fields': (
                'assumption_set', 'calculation_method',
                'monte_carlo_simulations', 'confidence_level'
            )
        }),
        ('Scope', {
            'fields': ('include_all_active_contracts', 'cohort_groups')
        }),
        ('Execution Status', {
            'fields': (
                'status', 'progress_percentage', 'start_time', 'end_time'
            )
        }),
        ('Results Summary', {
            'fields': (
                'total_contracts_processed', 'contracts_with_errors',
                'total_lrc', 'total_csm', 'total_risk_adjustment'
            )
        }),

        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        })
    )
    
    filter_horizontal = ['cohort_groups']
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'created_by', 'assumption_set', 'business_unit', 'measurement_period'
        )


@admin.register(ContractValuationResult)
class ContractValuationResultAdmin(ImportExportModelAdmin):
    """Admin interface for Contract Valuation Results"""
    resource_class = ContractValuationResultResource
    
    list_display = [
        'valuation_run', 'contract', 'has_errors', 'calculation_method', 'net_reinsurance_position'
    ]
    
    list_filter = [
        'valuation_run__status', 'calculation_method', 'has_errors',
        'valuation_run__valuation_date'
    ]
    
    search_fields = [
        'valuation_run__run_name', 'contract__contract_number',
        'contract__cohort_group__name'
    ]
    
    readonly_fields = ['created_at', 'updated_at']
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'valuation_run', 'contract__cohort_group'
        )


@admin.register(CohortGroupValuationResult)
class CohortGroupValuationResultAdmin(ImportExportModelAdmin):
    """Admin interface for Cohort Group Valuation Result"""
    resource_class = CohortGroupValuationResultResource
    
    list_display = [
        'valuation_run', 'cohort_group', 'total_contracts',
        'total_closing_lrc', 'total_lic', 'weighted_avg_risk_adjustment'
    ]
    
    list_filter = [
        'valuation_run__status', 'cohort_group__portfolio',
        'valuation_run__valuation_date'
    ]
    
    search_fields = [
        'valuation_run__run_name', 'cohort_group__name',
        'cohort_group__portfolio__name'
    ]
    
    readonly_fields = ['created_at', 'updated_at']
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'valuation_run', 'cohort_group__portfolio'
        )


@admin.register(PAAValuationResult)
class PAAValuationResultAdmin(ImportExportModelAdmin):
    """Admin interface for PAA Valuation Result"""
    resource_class = PAAValuationResultResource
    
    list_display = [
        'valuation_run', 'contract', 'initial_lrc', 'closing_lrc',
        'total_lic', 'is_onerous', 'has_errors'
    ]
    
    list_filter = [
        'valuation_run__status', 'is_onerous', 'has_errors',
        'valuation_run__valuation_date'
    ]
    
    search_fields = [
        'valuation_run__run_name', 'contract__contract_number'
    ]
    
    readonly_fields = ['created_at', 'updated_at']
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'valuation_run', 'contract'
        )


@admin.register(ValuationError)
class ValuationErrorAdmin(ImportExportModelAdmin):
    """Admin interface for Valuation Error"""
    resource_class = ValuationErrorResource
    
    list_display = [
        'valuation_run', 'error_code', 'severity', 'error_category',
        'calculation_stage', 'contract', 'created_at'
    ]
    
    list_filter = [
        'severity', 'error_category', 'calculation_stage',
        'valuation_run__status', 'created_at'
    ]
    
    search_fields = [
        'valuation_run__run_name', 'error_code', 'error_message',
        'contract__contract_number'
    ]
    readonly_fields = ['created_at', 'updated_at', 'contract', 'severity']
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'valuation_run', 'contract'
        )


# ValuationAuditTrailAdmin removed - will be replaced with django-audit-library


@admin.register(ValuationConfiguration)
class ValuationConfigurationAdmin(ImportExportModelAdmin):
    """Admin interface for Valuation Configuration"""
    resource_class = ValuationConfigurationResource
    
    list_display = [
        'name', 'default_calculation_method', 'is_active',
        'created_by', 'created_at'
    ]
    
    list_filter = [
        'is_active', 'default_calculation_method', 'created_at'
    ]
    
    search_fields = ['name', 'description', 'created_by__username']
    
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('name', 'description', 'is_active', 'created_by')
        }),
        ('Default Calculation Settings', {
            'fields': (
                'default_calculation_method', 'default_monte_carlo_simulations',
                'default_confidence_level'
            )
        }),
        ('Performance Settings', {
            'fields': (
                'max_parallel_contracts', 'batch_size', 'memory_limit_mb'
            )
        }),
        ('Validation Settings', {
            'fields': (
                'enable_data_validation', 'enable_business_rule_validation',
                'fail_on_critical_errors'
            )
        }),
        ('Output Settings', {
            'fields': (
                'generate_detailed_reports', 'export_to_excel', 'export_to_pdf'
            )
        }),
        ('Notification Settings', {
            'fields': (
                'email_on_completion', 'email_on_failure', 'notification_recipients'
            )
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        })
    )
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related('created_by')


@admin.register(AssumptionSet)
class AssumptionSetAdmin(ImportExportModelAdmin):
    """Admin interface for Assumption Sets"""
    resource_class = AssumptionSetResource
    
    list_display = [
        'code', 'name', 'status', 'effective_date', 'expiry_date',
        'set_type', 'approved_by', 'created_at'
    ]
    
    list_filter = [
        'status', 'set_type', 'effective_date', 'approval_date', 'created_at'
    ]
    
    search_fields = ['code', 'name', 'description', 'created_by__username']
    
    readonly_fields = ['created_at', 'updated_at', 'approval_date']
    
    filter_horizontal = [
        'mortality_tables', 'lapse_assumptions', 'expense_assumptions',
        'discount_curves', 'risk_adjustments'
    ]
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('code', 'name', 'description', 'status')
        }),
        ('Effective Period', {
            'fields': ('effective_date', 'expiry_date')
        }),
        ('Configuration', {
            'fields': ('assumption_date', 'set_type', 'version', 'parent_set')
        }),
        ('Assumptions', {
            'fields': (
                'mortality_tables', 'lapse_assumptions', 'expense_assumptions',
                'discount_curves', 'risk_adjustments'
            )
        }),
        ('Adjustment Factors', {
            'fields': (
                'mortality_adjustment_factors', 'lapse_adjustment_factors',
                'expense_adjustment_factors', 'discount_curve_adjustments',
                'risk_adjustment_factors'
            ),
            'classes': ('collapse',)
        }),
        ('Approval', {
            'fields': ('approved_by', 'approval_date')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        })
    )


@admin.register(ChartOfAccounts)
class ChartOfAccountsAdmin(ImportExportModelAdmin):
    """Admin interface for Chart of Accounts"""
    resource_class = ChartOfAccountsResource
    
    list_display = [
        'account_code', 'account_name', 'account_type', 'parent_account',
        'is_active', 'created_at'
    ]
    
    list_filter = ['account_type', 'is_active', 'created_at']
    
    search_fields = ['account_code', 'account_name', 'description']
    
    readonly_fields = ['created_at', 'updated_at']


@admin.register(MeasurementPeriod)
class MeasurementPeriodAdmin(ImportExportModelAdmin):
    """Admin interface for Measurement Periods"""
    resource_class = MeasurementPeriodResource
    
    list_display = [
        'period_name', 'start_date', 'end_date', 'status', 'period_type'
    ]
    
    list_filter = ['status', 'period_type']
    
    search_fields = ['period_name', 'period_code']
    
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('period_name', 'period_code', 'period_type')
        }),
        ('Dates', {
            'fields': ('start_date', 'end_date', 'reporting_date')
        }),
        ('Status', {
            'fields': ('status', 'financial_year', 'period_number')
        }),
        ('Currency', {
            'fields': ('functional_currency', 'exchange_rate')
        }),
        ('Audit Information', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )


@admin.register(JournalEntry)
class JournalEntryAdmin(ImportExportModelAdmin):
    """Admin interface for Journal Entries"""
    resource_class = JournalEntryResource
    
    list_display = [
        'entry_date', 'description', 'entry_type', 'status', 'valuation_run'
    ]

    list_filter = ['status', 'entry_date', 'entry_type', 'valuation_run']

    search_fields = ['description', 'reference', 'valuation_run__run_name']
    
    readonly_fields = ['created_at', 'updated_at', 'entry_number']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('entry_number', 'entry_date', 'posting_date', 'description', 'reference')
        }),
        ('Entry Details', {
            'fields': ('entry_type', 'status', 'debit_account', 'credit_account', 'valuation_run')
        }),
        ('Audit Information', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )

@admin.register(GeneralLedger)
class GeneralLedgerAdmin(ImportExportModelAdmin):
    """Admin interface for General Ledger"""
    resource_class = GeneralLedgerResource
    
    list_display = [
        'journal_entry', 'account', 'entry_date', 'debit_amount', 
        'credit_amount', 'entry_status', 'ifrs17_component'
    ]
    
    list_filter = [
        'entry_status', 'ifrs17_component', 'entry_date', 
        'account__account_type', 'journal_entry__entry_type'
    ]
    
    search_fields = [
        'journal_entry__entry_number', 'account__account_code', 
        'account__account_name', 'description'
    ]
    
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('journal_entry', 'account', 'entry_date', 'description')
        }),
        ('Amounts', {
            'fields': ('debit_amount', 'credit_amount', 'transaction_currency')
        }),
        ('Classification', {
            'fields': ('entry_status', 'ifrs17_component', 'cohort_group')
        }),
        ('Audit Information', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )

@admin.register(ProfitAndLoss)
class ProfitAndLossAdmin(ImportExportModelAdmin):
    """Admin interface for Profit and Loss"""
    resource_class = ProfitAndLossResource
    
    list_display = [
        'statement_date', 'product_line', 'insurance_revenue', 'incurred_claims'
    ]
    
    list_filter = ['statement_date', 'product_line']
    
    search_fields = ['product_line', 'statement_name']
    
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('statement_name', 'statement_date', 'currency', 'product_line')
        }),
        ('IFRS 17 Revenue', {
            'fields': ('insurance_revenue',)
        }),
        ('IFRS 17 Service Expenses', {
            'fields': ('incurred_claims', 'amortization_of_acquisition_costs', 'changes_in_liabilities_for_remaining_coverage')
        }),
        ('Audit Information', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )


@admin.register(ProductLineReconciliation)
class ProductLineReconciliationAdmin(ImportExportModelAdmin):
    """Admin interface for Product Line Reconciliation"""
    resource_class = ProductLineReconciliationResource
    """Admin interface for Product Line Reconciliation"""
    
    list_display = [
        'base_measurement_period', 'product_line', 'reconciliation_type', 'base_opening_balance', 'base_closing_balance'
    ]
    
    list_filter = ['base_measurement_period', 'product_line', 'reconciliation_type']
    
    search_fields = ['product_line', 'reconciliation_name', 'base_measurement_period__period_name']
    
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('base_measurement_period', 'comparison_measurement_period', 'product_line', 'reconciliation_name', 'reconciliation_type', 'currency')
        }),
        ('Base Period', {
            'fields': ('base_opening_balance', 'base_closing_balance', 'base_period_movement')
        }),
        ('Comparison Period', {
            'fields': ('comparison_opening_balance', 'comparison_closing_balance', 'comparison_period_movement')
        }),
        ('Audit Information', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )


@admin.register(BalanceSheet)
class BalanceSheetAdmin(ImportExportModelAdmin):
    """Admin interface for Balance Sheet"""
    resource_class = BalanceSheetResource
    """Admin interface for Balance Sheet"""
    
    list_display = [
        'statement_date', 'currency', 'product_line', 'cash_and_cash_equivalents'
    ]
    
    list_filter = ['statement_date', 'currency', 'product_line']
    
    search_fields = ['product_line']
    
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('statement_name', 'statement_date', 'currency', 'product_line')
        }),
        ('Assets', {
            'fields': ('cash_and_cash_equivalents', 'short_term_investments', 'trade_receivables', 'insurance_receivables')
        }),
        ('Liabilities', {
            'fields': ('other_current_assets', 'long_term_investments', 'property_plant_equipment')
        }),
        ('Audit Information', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )


@admin.register(InsuranceContractLiabilityReconciliation)
class InsuranceContractLiabilityReconciliationAdmin(ImportExportModelAdmin):
    """Admin interface for Insurance Contract Liability Reconciliation"""
    resource_class = InsuranceContractLiabilityReconciliationResource
    """Admin interface for Insurance Contract Liability Reconciliation"""
    
    list_display = [
        'valuation_run',
        'net_insurance_contract_liabilities_opening_balance',
        'net_insurance_contract_liabilities_closing_balance',
        'created_at'
    ]
    
    list_filter = ['currency', 'created_at']
    
    search_fields = ['valuation_run__run_name']
    
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('valuation_run', 'period_start', 'period_end', 'currency')
        }),
        ('Opening Balances', {
            'fields': (
                'opening_insurance_contract_liabilities',
                'opening_insurance_contract_assets',
                'net_insurance_contract_liabilities_opening_balance'
            )
        }),
        ('Income Statement Changes', {
            'fields': (
                'insurance_revenue', 'insurance_service_expenses',
                'incurred_claims_and_other_directly_attributable_expenses',
                'changes_to_liabilities_for_incurred_claims',
                'losses_on_onerous_contracts', 'investment_components',
                'net_income_from_insurance_contracts_held',
                'total_changes_in_statement_of_comprehensive_income'
            )
        }),
        ('Cash Flows', {
            'fields': (
                'cash_flows', 'premiums_received',
                'claims_and_other_expenses_paid',
                'insurance_acquisition_cash_flows', 'total_cash_flows'
            )
        }),
        ('Closing Balances', {
            'fields': (
                'other_movements',
                'net_insurance_contract_liabilities_closing_balance',
                'closing_insurance_contract_liabilities',
                'current_liabilities', 'non_current_liabilities'
            )
        }),
        ('Audit Trail', {
            'fields': ('created_by', 'updated_by', 'created_at', 'updated_at')
        })
    )