from django.contrib import admin
from django.contrib.auth import get_user_model
from import_export import fields
from import_export.widgets import ForeignKeyWidget
from django.utils.translation import gettext_lazy as _
from decimal import Decimal

from core.admin import BaseResource, BaseModelAdmin
from core.widgets import SafeDecimalWidget
from core.models import Country, Currency
from insurance_contracts.models import ProductType
from .models import (
    MortalityTable, MortalityRate, LapseAssumption,
    LapseRate, DiscountCurve, DiscountRate, ExpenseAssumption, ExpenseRate,
    RiskAdjustment, RiskAdjustmentRate, DiversificationBenefit,
    # Market Data Models
    MarketDataCategory, RiskFreeYieldCurve, RiskFreeYieldPoint, CreditSpread,
    CreditSpreadTerm, EquityMarketIndex, EquityMarketData, VolatilitySurface,
    VolatilityPoint, RealEstateIndex, RealEstateData, ExchangeRate, ExchangeRateData,
    ReinsuranceAssumption, ReinsuranceRecoveryAssumption, ReinsuranceCreditRiskAssumption
)
# from financial_statements.models import ValuationRunError

User = get_user_model()


# Resources

class MortalityTableResource(BaseResource):
    country = fields.Field(
        column_name='country_code',
        attribute='country',
        widget=ForeignKeyWidget(Country, 'code')
    )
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

    class Meta:
        model = MortalityTable
        fields = ['code', 'name', 'description', 'table_type', 'gender',
                  'smoking_status', 'effective_date', 'expiry_date', 'country',
                  'source_organization', 'publication_year', 'minimum_age',
                  'maximum_age', 'base_year', 'improvement_scale', 'created_by', 'updated_by']
        import_id_fields = ['code']


class MortalityRateResource(BaseResource):
    mortality_table = fields.Field(
        column_name='mortality_table_code',
        attribute='mortality_table',
        widget=ForeignKeyWidget(MortalityTable, 'code')
    )
    
    # Decimal fields with safe handling
    mortality_rate = fields.Field(
        column_name='mortality_rate',
        attribute='mortality_rate',
        widget=SafeDecimalWidget(allow_null=False)
    )
    improvement_rate = fields.Field(
        column_name='improvement_rate',
        attribute='improvement_rate',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('0'))
    )

    class Meta:
        model = MortalityRate
        fields = ['mortality_table', 'age', 'mortality_rate', 'improvement_rate', 'created_by', 'updated_by']
        import_id_fields = ['mortality_table', 'age']


class LapseAssumptionResource(BaseResource):
    product_type = fields.Field(
        column_name='product_type_code',
        attribute='product_type',
        widget=ForeignKeyWidget(ProductType, 'code')
    )

    class Meta:
        model = LapseAssumption
        # skip_unchanged = True
        # report_skipped = False
        import_id_fields = ['code']
        fields = (
            'code', 'name', 'description', 'product_type',
            'effective_date', 'expiry_date', 'lapse_type',
            'base_economic_scenario', 'interest_rate_sensitivity',
            'created_by', 'updated_by'
        )
        # export_order = fields


class LapseRateResource(BaseResource):
    lapse_assumption = fields.Field(
        column_name='lapse_assumption_code',
        attribute='lapse_assumption',
        widget=ForeignKeyWidget(LapseAssumption, 'code')
    )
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
    
    # Decimal fields with safe handling
    lapse_rate = fields.Field(
        column_name='lapse_rate',
        attribute='lapse_rate',
        widget=SafeDecimalWidget(allow_null=False)
    )

    class Meta:
        model = LapseRate
        fields = ['lapse_assumption', 'duration', 'lapse_rate',
                  'attained_age_band', 'sum_assured_band', 'premium_frequency',
                  'created_by', 'updated_by']
        import_id_fields = ['lapse_assumption', 'duration', 'attained_age_band', 'sum_assured_band']


class DiscountCurveResource(BaseResource):
    currency = fields.Field(
        column_name='currency_code',
        attribute='currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )

    class Meta:
        model = DiscountCurve
        fields = ['code', 'name', 'description', 'curve_date',
                  'currency', 'curve_type', 'interpolation_method',
                  'extrapolation_method', 'data_source', 'validation_status',
                  'created_by', 'updated_by']
        import_id_fields = ['code']


class DiscountRateResource(BaseResource):
    discount_curve = fields.Field(
        column_name='discount_curve_code',
        attribute='discount_curve',
        widget=ForeignKeyWidget(DiscountCurve, 'code')
    )
    
    # Decimal fields with safe handling
    discount_factor = fields.Field(
        column_name='discount_factor',
        attribute='discount_factor',
        widget=SafeDecimalWidget(allow_null=False)
    )
    spot_rate = fields.Field(
        column_name='spot_rate',
        attribute='spot_rate',
        widget=SafeDecimalWidget(allow_null=False)
    )
    forward_rate = fields.Field(
        column_name='forward_rate',
        attribute='forward_rate',
        widget=SafeDecimalWidget(allow_null=True)
    )

    class Meta:
        model = DiscountRate
        fields = ['discount_curve', 'maturity_years', 'discount_factor', 'spot_rate',
                  'forward_rate', 'created_by', 'updated_by']
        import_id_fields = ['discount_curve', 'maturity_years']


class ExpenseAssumptionResource(BaseResource):
    product_type = fields.Field(
        column_name='product_type_code',
        attribute='product_type',
        widget=ForeignKeyWidget(ProductType, 'code')
    )
    
    # Decimal fields with safe handling
    inflation_rate = fields.Field(
        column_name='inflation_rate',
        attribute='inflation_rate',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('0'))
    )
    escalation_rate = fields.Field(
        column_name='escalation_rate',
        attribute='escalation_rate',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('0'))
    )

    class Meta:
        model = ExpenseAssumption
        fields = ['code', 'name', 'description', 'product_type',
                  'expense_type', 'calculation_basis', 'inflation_rate',
                  'escalation_rate', 'effective_date', 'expiry_date',
                  'created_by', 'updated_by']
        import_id_fields = ['code']


class ExpenseRateResource(BaseResource):
    expense_assumption = fields.Field(
        column_name='expense_assumption_code',
        attribute='expense_assumption',
        widget=ForeignKeyWidget(ExpenseAssumption, 'code')
    )
    
    # Decimal fields with safe handling
    expense_rate = fields.Field(
        column_name='expense_rate',
        attribute='expense_rate',
        widget=SafeDecimalWidget(allow_null=False)
    )
    base_amount = fields.Field(
        column_name='base_amount',
        attribute='base_amount',
        widget=SafeDecimalWidget(allow_null=True)
    )


    class Meta:
        model = ExpenseRate
        fields = ['expense_assumption', 'year', 'expense_rate', 'base_amount',
                  'created_by', 'updated_by']
        import_id_fields = ['expense_assumption', 'year']


class RiskAdjustmentResource(BaseResource):
    product_type = fields.Field(
        column_name='product_type_code',
        attribute='product_type',
        widget=ForeignKeyWidget(ProductType, 'code')
    )
    
    # Decimal fields with safe handling
    confidence_level = fields.Field(
        column_name='confidence_level',
        attribute='confidence_level',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('75.0'))
    )
    cost_of_capital_rate = fields.Field(
        column_name='cost_of_capital_rate',
        attribute='cost_of_capital_rate',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('0.06'))
    )

    class Meta:
        model = RiskAdjustment
        fields = ['code', 'name', 'description', 'product_type',
                  'risk_type', 'calculation_method', 'confidence_level',
                  'cost_of_capital_rate', 'effective_date', 'expiry_date',
                  'created_by', 'updated_by']
        import_id_fields = ['code']


class RiskAdjustmentRateResource(BaseResource):
    risk_adjustment = fields.Field(
        column_name='risk_adjustment_code',
        attribute='risk_adjustment',
        widget=ForeignKeyWidget(RiskAdjustment, 'code')
    )
    
    # Decimal fields with safe handling
    adjustment_rate = fields.Field(
        column_name='adjustment_rate',
        attribute='adjustment_rate',
        widget=SafeDecimalWidget(allow_null=False)
    )
    diversification_factor = fields.Field(
        column_name='diversification_factor',
        attribute='diversification_factor',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('1.0'))
    )

    class Meta:
        model = RiskAdjustmentRate
        fields = ['risk_adjustment', 'duration', 'adjustment_rate', 'diversification_factor',
                  'created_by', 'updated_by']
        import_id_fields = ['risk_adjustment', 'duration']


class DiversificationBenefitResource(BaseResource):
    product_type = fields.Field(
        column_name='product_type_code',
        attribute='product_type',
        widget=ForeignKeyWidget(ProductType, 'code')
    )
    
    # Decimal fields with safe handling
    base_diversification_factor = fields.Field(
        column_name='base_diversification_factor',
        attribute='base_diversification_factor',
        widget=SafeDecimalWidget(allow_null=False)
    )
    mortality_factor = fields.Field(
        column_name='mortality_factor',
        attribute='mortality_factor',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('1.0'))
    )
    lapse_factor = fields.Field(
        column_name='lapse_factor',
        attribute='lapse_factor',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('1.0'))
    )
    expense_factor = fields.Field(
        column_name='expense_factor',
        attribute='expense_factor',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('1.0'))
    )
    geographic_diversification = fields.Field(
        column_name='geographic_diversification',
        attribute='geographic_diversification',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('1.0'))
    )
    business_line_diversification = fields.Field(
        column_name='business_line_diversification',
        attribute='business_line_diversification',
        widget=SafeDecimalWidget(allow_null=False, default_value=Decimal('1.0'))
    )

    class Meta:
        model = DiversificationBenefit
        fields = ['code', 'name', 'description', 'product_type',
                  'calculation_method', 'base_diversification_factor',
                  'min_portfolio_size', 'max_portfolio_size',
                  'mortality_factor', 'lapse_factor', 'expense_factor',
                  'geographic_diversification', 'business_line_diversification',
                  'effective_date', 'expiry_date', 'regulatory_approval',
                  'validation_method', 'created_by', 'updated_by']
        import_id_fields = ['code']


# Admin Classes

@admin.register(MortalityTable)
class MortalityTableAdmin(BaseModelAdmin):
    resource_class = MortalityTableResource
    list_display = ['code', 'name', 'table_type', 'gender', 'smoking_status', 'country', 'effective_date']
    search_fields = ['code', 'name']
    list_filter = ['table_type', 'gender', 'smoking_status', 'country']
    date_hierarchy = 'effective_date'


@admin.register(MortalityRate)
class MortalityRateAdmin(BaseModelAdmin):
    resource_class = MortalityRateResource
    list_display = ['mortality_table', 'age', 'mortality_rate', 'improvement_rate']
    list_filter = ['mortality_table']
    search_fields = ['mortality_table__code']


@admin.register(LapseAssumption)
class LapseAssumptionAdmin(BaseModelAdmin):
    resource_class = LapseAssumptionResource
    list_display = ['code', 'name', 'product_type', 'lapse_type', 'effective_date']
    search_fields = ['code', 'name']
    list_filter = ['lapse_type', 'product_type']
    date_hierarchy = 'effective_date'


@admin.register(LapseRate)
class LapseRateAdmin(BaseModelAdmin):
    resource_class = LapseRateResource
    list_display = ['lapse_assumption', 'duration', 'lapse_rate', 'attained_age_band', 'sum_assured_band']
    list_filter = ['lapse_assumption']
    search_fields = ['lapse_assumption__code']


@admin.register(DiscountCurve)
class DiscountCurveAdmin(BaseModelAdmin):
    resource_class = DiscountCurveResource
    list_display = ('code', 'name', 'curve_date', 'currency', 'curve_type', 'validation_status')
    list_filter = ('curve_type', 'validation_status', 'curve_date')
    search_fields = ('code', 'name', 'description')
    date_hierarchy = 'curve_date'
    readonly_fields = ('created_at', 'updated_at', 'created_by', 'updated_by')
    fieldsets = (
        (None, {
            'fields': ('code', 'name', 'description')
        }),
        (_('Curve Details'), {
            'fields': ('curve_date', 'currency', 'curve_type')
        }),
        (_('Construction Methods'), {
            'fields': ('interpolation_method', 'extrapolation_method')
        }),
        (_('Source and Validation'), {
            'fields': ('data_source', 'validation_status')
        }),
        (_('Audit'), {
            'fields': ('created_at', 'created_by', 'updated_at', 'updated_by'),
            'classes': ('collapse',)
        }),
    )


@admin.register(DiscountRate)
class DiscountRateAdmin(BaseModelAdmin):
    resource_class = DiscountRateResource
    list_display = ('discount_curve', 'maturity_years', 'spot_rate', 'forward_rate', 'discount_factor')
    list_filter = ('discount_curve__curve_type', 'discount_curve__curve_date')
    search_fields = ('discount_curve__code', 'discount_curve__name')
    readonly_fields = ('created_at', 'updated_at', 'created_by', 'updated_by')
    
    fieldsets = (
        (None, {
            'fields': ('discount_curve', 'maturity_years', 'spot_rate')
        }),
        (_('Additional Rates'), {
            'fields': ('forward_rate', 'discount_factor')
        }),
        (_('Audit'), {
            'fields': ('created_at', 'created_by', 'updated_at', 'updated_by'),
            'classes': ('collapse',)
        }),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('discount_curve')


@admin.register(ExpenseAssumption)
class ExpenseAssumptionAdmin(BaseModelAdmin):
    resource_class = ExpenseAssumptionResource
    list_display = ['code', 'name', 'product_type', 'expense_type', 'calculation_basis', 'effective_date']
    search_fields = ['code', 'name']
    list_filter = ['expense_type', 'calculation_basis', 'product_type']
    date_hierarchy = 'effective_date'


@admin.register(ExpenseRate)
class ExpenseRateAdmin(BaseModelAdmin):
    resource_class = ExpenseRateResource
    list_display = ['expense_assumption', 'year', 'expense_rate', 'base_amount']
    list_filter = ['expense_assumption']
    search_fields = ['expense_assumption__code']


@admin.register(RiskAdjustment)
class RiskAdjustmentAdmin(BaseModelAdmin):
    resource_class = RiskAdjustmentResource
    list_display = ['code', 'name', 'product_type', 'risk_type', 'calculation_method', 'effective_date']
    search_fields = ['code', 'name']
    list_filter = ['risk_type', 'calculation_method', 'product_type']
    date_hierarchy = 'effective_date'


@admin.register(RiskAdjustmentRate)
class RiskAdjustmentRateAdmin(BaseModelAdmin):
    resource_class = RiskAdjustmentRateResource
    list_display = ['risk_adjustment', 'duration', 'adjustment_rate', 'diversification_factor']
    list_filter = ['risk_adjustment']
    search_fields = ['risk_adjustment__code']


@admin.register(DiversificationBenefit)
class DiversificationBenefitAdmin(BaseModelAdmin):
    resource_class = DiversificationBenefitResource
    list_display = ['code', 'name', 'product_type', 'calculation_method', 'base_diversification_factor', 'effective_date']
    search_fields = ['code', 'name']
    list_filter = ['calculation_method', 'product_type', 'regulatory_approval']
    date_hierarchy = 'effective_date'
    
    fieldsets = (
        (None, {
            'fields': ('code', 'name', 'description', 'category', 'product_type')
        }),
        (_('Diversification Method'), {
            'fields': ('calculation_method', 'base_diversification_factor')
        }),
        (_('Portfolio Size Parameters'), {
            'fields': ('min_portfolio_size', 'max_portfolio_size'),
            'classes': ('collapse',)
        }),
        (_('Risk Type Factors'), {
            'fields': ('mortality_factor', 'lapse_factor', 'expense_factor'),
            'classes': ('collapse',)
        }),
        (_('Geographic & Business Line'), {
            'fields': ('geographic_diversification', 'business_line_diversification'),
            'classes': ('collapse',)
        }),
        (_('Validity & Compliance'), {
            'fields': ('effective_date', 'expiry_date', 'regulatory_approval', 'validation_method')
        }),
        (_('Audit'), {
            'fields': ('created_at', 'created_by', 'updated_at', 'updated_by'),
            'classes': ('collapse',)
        }),
    )


# Market Data Admin Classes
@admin.register(MarketDataCategory)
class MarketDataCategoryAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['code', 'name', 'description']
    search_fields = ['code', 'name']
    ordering = ['code']


# Inline classes need to be defined before they're used
class RiskFreeYieldPointInline(admin.TabularInline):
    model = RiskFreeYieldPoint
    extra = 0
    fields = ['maturity_years', 'yield_rate', 'discount_factor', 'forward_rate']
    ordering = ['maturity_years']


class CreditSpreadTermInline(admin.TabularInline):
    model = CreditSpreadTerm
    extra = 0
    fields = ['maturity_years', 'spread_bps']
    ordering = ['maturity_years']


class VolatilityPointInline(admin.TabularInline):
    model = VolatilityPoint
    extra = 0
    fields = ['time_to_expiry_days', 'moneyness', 'implied_volatility', 'bid_volatility', 'ask_volatility']
    ordering = ['time_to_expiry_days', 'moneyness']


class ReinsuranceRecoveryAssumptionInline(admin.TabularInline):
    model = ReinsuranceRecoveryAssumption
    extra = 0
    fields = ['claim_type', 'small_claims_recovery_rate', 'medium_claims_recovery_rate', 'large_claims_recovery_rate']


@admin.register(RiskFreeYieldCurve)
class RiskFreeYieldCurveAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['code', 'name', 'currency', 'country', 'curve_type', 'curve_date', 'is_validated']
    list_filter = ['currency', 'country', 'curve_type', 'is_validated', 'interpolation_method']
    search_fields = ['code', 'name']
    date_hierarchy = 'curve_date'
    ordering = ['-curve_date', 'currency']
    inlines = [RiskFreeYieldPointInline]
    
    fieldsets = (
        (None, {
            'fields': ('code', 'name', 'description')
        }),
        (_('Curve Identification'), {
            'fields': ('curve_date', 'currency', 'country', 'curve_type')
        }),
        (_('Methodology'), {
            'fields': ('interpolation_method', 'extrapolation_method', 'ultimate_forward_rate')
        }),
        (_('Data Quality'), {
            'fields': ('data_source', 'data_provider', 'quality_score')
        }),
        (_('Validation'), {
            'fields': ('is_validated', 'validation_date', 'validated_by')
        }),
    )


@admin.register(RiskFreeYieldPoint)
class RiskFreeYieldPointAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['yield_curve', 'maturity_years', 'yield_rate', 'discount_factor']
    list_filter = ['yield_curve__currency', 'yield_curve__curve_type']
    search_fields = ['yield_curve__code', 'yield_curve__name']
    ordering = ['yield_curve', 'maturity_years']


@admin.register(CreditSpread)
class CreditSpreadAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['code', 'name', 'credit_rating', 'sector', 'currency', 'observation_date', 'total_spread_bps']
    list_filter = ['credit_rating', 'sector', 'currency', 'observation_date']
    search_fields = ['code', 'name']
    date_hierarchy = 'observation_date'
    ordering = ['-observation_date', 'credit_rating']
    inlines = [CreditSpreadTermInline]
    
    fieldsets = (
        (None, {
            'fields': ('code', 'name', 'description')
        }),
        (_('Spread Identification'), {
            'fields': ('observation_date', 'currency', 'credit_rating', 'sector')
        }),
        (_('Spread Components'), {
            'fields': ('credit_spread_bps', 'liquidity_premium_bps')
        }),
        (_('Reference'), {
            'fields': ('benchmark_curve', 'data_source', 'data_provider')
        }),
    )


@admin.register(CreditSpreadTerm)
class CreditSpreadTermAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['credit_spread', 'maturity_years', 'spread_bps']
    list_filter = ['credit_spread__credit_rating', 'credit_spread__sector']
    search_fields = ['credit_spread__code', 'credit_spread__name']
    ordering = ['credit_spread', 'maturity_years']


@admin.register(EquityMarketIndex)
class EquityMarketIndexAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['code', 'name', 'index_type', 'currency', 'country', 'index_provider']
    list_filter = ['index_type', 'currency', 'country', 'index_provider']
    search_fields = ['code', 'name', 'bloomberg_ticker', 'reuters_ric']
    ordering = ['currency', 'code']
    
    fieldsets = (
        (None, {
            'fields': ('code', 'name', 'description')
        }),
        (_('Index Characteristics'), {
            'fields': ('index_type', 'currency', 'country')
        }),
        (_('Provider Information'), {
            'fields': ('index_provider', 'bloomberg_ticker', 'reuters_ric')
        }),
        (_('Composition'), {
            'fields': ('number_of_constituents', 'market_cap_billions')
        }),
    )


@admin.register(EquityMarketData)
class EquityMarketDataAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['equity_index', 'observation_date', 'index_level', 'daily_return', 'realized_volatility']
    list_filter = ['equity_index', 'observation_date']
    search_fields = ['equity_index__code', 'equity_index__name']
    date_hierarchy = 'observation_date'
    ordering = ['-observation_date', 'equity_index']


@admin.register(VolatilitySurface)
class VolatilitySurfaceAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['equity_index', 'observation_date', 'surface_type', 'data_provider']
    list_filter = ['equity_index', 'surface_type', 'observation_date']
    search_fields = ['equity_index__code', 'equity_index__name']
    date_hierarchy = 'observation_date'
    ordering = ['-observation_date', 'equity_index']
    inlines = [VolatilityPointInline]


@admin.register(VolatilityPoint)
class VolatilityPointAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['volatility_surface', 'time_to_expiry_days', 'moneyness', 'implied_volatility']
    list_filter = ['volatility_surface__equity_index', 'time_to_expiry_days']
    search_fields = ['volatility_surface__equity_index__code']
    ordering = ['volatility_surface', 'time_to_expiry_days', 'moneyness']


@admin.register(RealEstateIndex)
class RealEstateIndexAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['code', 'name', 'property_type', 'geographic_scope', 'currency', 'country']
    list_filter = ['property_type', 'geographic_scope', 'currency', 'country', 'index_methodology']
    search_fields = ['code', 'name']
    ordering = ['country', 'property_type', 'code']
    
    fieldsets = (
        (None, {
            'fields': ('code', 'name', 'description')
        }),
        (_('Index Characteristics'), {
            'fields': ('property_type', 'geographic_scope', 'currency', 'country')
        }),
        (_('Methodology'), {
            'fields': ('index_methodology', 'data_frequency')
        }),
        (_('Provider'), {
            'fields': ('index_provider',)
        }),
    )


@admin.register(RealEstateData)
class RealEstateDataAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['real_estate_index', 'observation_date', 'index_level', 'period_return', 'rental_yield']
    list_filter = ['real_estate_index', 'observation_date']
    search_fields = ['real_estate_index__code', 'real_estate_index__name']
    date_hierarchy = 'observation_date'
    ordering = ['-observation_date', 'real_estate_index']


@admin.register(ExchangeRate)
class ExchangeRateAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['code', 'base_currency', 'quote_currency', 'rate_type', 'data_provider']
    list_filter = ['base_currency', 'quote_currency', 'rate_type']
    search_fields = ['code', 'name', 'base_currency__code', 'quote_currency__code']
    ordering = ['base_currency', 'quote_currency']
    
    fieldsets = (
        (None, {
            'fields': ('code', 'name', 'description')
        }),
        (_('Currency Pair'), {
            'fields': ('base_currency', 'quote_currency', 'rate_type')
        }),
        (_('Data Source'), {
            'fields': ('data_source', 'data_provider')
        }),
    )


@admin.register(ExchangeRateData)
class ExchangeRateDataAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['exchange_rate', 'observation_date', 'rate', 'daily_change', 'volatility']
    list_filter = ['exchange_rate', 'observation_date']
    search_fields = ['exchange_rate__code', 'exchange_rate__base_currency__code', 'exchange_rate__quote_currency__code']
    date_hierarchy = 'observation_date'
    ordering = ['-observation_date', 'exchange_rate']


@admin.register(ReinsuranceAssumption)
class ReinsuranceAssumptionAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['code', 'name', 'reinsurance_type', 'reinsurer_name', 'reinsurer_credit_rating', 'effective_date']
    list_filter = ['reinsurance_type', 'reinsurer_credit_rating', 'effective_date']
    search_fields = ['code', 'name', 'reinsurer_name']
    date_hierarchy = 'effective_date'
    ordering = ['-effective_date', 'reinsurer_name']
    inlines = [ReinsuranceRecoveryAssumptionInline]
    
    fieldsets = (
        (None, {
            'fields': ('code', 'name', 'description')
        }),
        (_('Reinsurance Details'), {
            'fields': ('reinsurance_type', 'reinsurer_name', 'reinsurer_credit_rating')
        }),
        (_('Validity'), {
            'fields': ('effective_date', 'expiry_date')
        }),
        (_('Coverage Assumptions'), {
            'fields': ('base_coverage_percentage', 'retention_amount', 'coverage_limit')
        }),
        (_('Premium & Commission'), {
            'fields': ('reinsurance_premium_rate', 'commission_rate', 'profit_commission_rate', 'profit_commission_threshold')
        }),
        (_('Credit Risk'), {
            'fields': ('probability_of_default', 'loss_given_default', 'recovery_time_months')
        }),
        (_('Operational'), {
            'fields': ('claims_processing_delay_days', 'settlement_delay_days', 'dispute_rate')
        }),
    )


@admin.register(ReinsuranceRecoveryAssumption)
class ReinsuranceRecoveryAssumptionAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['reinsurance_assumption', 'claim_type', 'small_claims_recovery_rate', 'large_claims_recovery_rate']
    list_filter = ['claim_type', 'reinsurance_assumption__reinsurance_type']
    search_fields = ['reinsurance_assumption__code', 'reinsurance_assumption__name']
    ordering = ['reinsurance_assumption', 'claim_type']


@admin.register(ReinsuranceCreditRiskAssumption)
class ReinsuranceCreditRiskAssumptionAdmin(BaseModelAdmin):
    resource_class = None
    list_display = ['reinsurance_assumption', 'one_year_pd', 'five_year_pd', 'current_exposure', 'net_exposure']
    list_filter = ['reinsurance_assumption__reinsurer_credit_rating']
    search_fields = ['reinsurance_assumption__code', 'reinsurance_assumption__reinsurer_name']
    ordering = ['reinsurance_assumption']
