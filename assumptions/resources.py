from import_export import resources, fields
from import_export.widgets import ForeignKeyWidget, DateWidget, DecimalWidget
from .models import MortalityTable, LapseAssumption, ExpenseAssumption, DiscountCurve, RiskAdjustment, DiversificationBenefit
from core.models import Currency, Country


class MortalityTableResource(resources.ModelResource):
    """Resource for importing/exporting Mortality Tables"""
    currency = fields.Field(
        column_name='currency',
        attribute='currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )
    country = fields.Field(
        column_name='country', 
        attribute='country',
        widget=ForeignKeyWidget(Country, 'code')
    )
    effective_date = fields.Field(
        column_name='effective_date',
        attribute='effective_date',
        widget=DateWidget('%Y-%m-%d')
    )
    
    class Meta:
        model = MortalityTable
        fields = (
            'code', 'name', 'description', 'table_type', 'gender',
            'smoking_status', 'effective_date', 'country', 'currency',
            'source', 'base_table', 'improvement_scale'
        )
        export_order = (
            'code', 'name', 'description', 'table_type', 'gender',
            'smoking_status', 'effective_date', 'country', 'currency',
            'source', 'base_table', 'improvement_scale'
        )
        import_id_fields = ('code',)


class LapseAssumptionResource(resources.ModelResource):
    """Resource for importing/exporting Lapse Assumptions"""
    effective_date = fields.Field(
        column_name='effective_date',
        attribute='effective_date',
        widget=DateWidget('%Y-%m-%d')
    )
    
    class Meta:
        model = LapseAssumption
        fields = (
            'code', 'name', 'description', 'product_category', 'effective_date',
            'assumption_basis', 'data_source', 'base_lapse_rate',
            'dynamic_factor', 'shock_factor'
        )
        export_order = (
            'code', 'name', 'description', 'product_category', 'effective_date',
            'assumption_basis', 'data_source', 'base_lapse_rate',
            'dynamic_factor', 'shock_factor'
        )
        import_id_fields = ('code',)


class ExpenseAssumptionResource(resources.ModelResource):
    """Resource for importing/exporting Expense Assumptions"""
    currency = fields.Field(
        column_name='currency',
        attribute='currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )
    effective_date = fields.Field(
        column_name='effective_date',
        attribute='effective_date',
        widget=DateWidget('%Y-%m-%d')
    )
    
    class Meta:
        model = ExpenseAssumption
        fields = (
            'code', 'name', 'description', 'expense_type', 'expense_category',
            'effective_date', 'currency', 'amount_per_policy', 'percentage_of_premium',
            'amount_per_sum_assured', 'inflation_rate', 'expense_basis'
        )
        export_order = (
            'code', 'name', 'description', 'expense_type', 'expense_category',
            'effective_date', 'currency', 'amount_per_policy', 'percentage_of_premium',
            'amount_per_sum_assured', 'inflation_rate', 'expense_basis'
        )
        import_id_fields = ('code',)


class DiscountCurveResource(resources.ModelResource):
    """Resource for importing/exporting Discount Curves"""
    currency = fields.Field(
        column_name='currency',
        attribute='currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )
    effective_date = fields.Field(
        column_name='effective_date',
        attribute='effective_date',
        widget=DateWidget('%Y-%m-%d')
    )
    
    class Meta:
        model = DiscountCurve
        fields = (
            'code', 'name', 'description', 'curve_type', 'currency',
            'effective_date', 'data_source', 'interpolation_method',
            'extrapolation_method', 'risk_free_rate', 'credit_spread',
            'liquidity_premium', 'volatility_adjustment'
        )
        export_order = (
            'code', 'name', 'description', 'curve_type', 'currency',
            'effective_date', 'data_source', 'interpolation_method',
            'extrapolation_method', 'risk_free_rate', 'credit_spread',
            'liquidity_premium', 'volatility_adjustment'
        )
        import_id_fields = ('code',)


class RiskAdjustmentResource(resources.ModelResource):
    """Resource for importing/exporting Risk Adjustments"""
    currency = fields.Field(
        column_name='currency',
        attribute='currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )
    effective_date = fields.Field(
        column_name='effective_date',
        attribute='effective_date',
        widget=DateWidget('%Y-%m-%d')
    )
    
    class Meta:
        model = RiskAdjustment
        fields = (
            'code', 'name', 'description', 'risk_type', 'currency',
            'effective_date', 'confidence_level', 'time_horizon',
            'calculation_method', 'base_percentage',
            'management_actions', 'data_quality_adjustment'
        )
        export_order = (
            'code', 'name', 'description', 'risk_type', 'currency',
            'effective_date', 'confidence_level', 'time_horizon',
            'calculation_method', 'base_percentage',
            'management_actions', 'data_quality_adjustment'
        )
        import_id_fields = ('code',)


class DiversificationBenefitResource(resources.ModelResource):
    """Resource for importing/exporting Diversification Benefits"""
    effective_date = fields.Field(
        column_name='effective_date',
        attribute='effective_date',
        widget=DateWidget('%Y-%m-%d')
    )
    
    class Meta:
        model = DiversificationBenefit
        fields = (
            'code', 'name', 'description', 'product_type', 'calculation_method',
            'base_diversification_factor', 'min_portfolio_size', 'max_portfolio_size',
            'mortality_factor', 'lapse_factor', 'expense_factor',
            'geographic_diversification', 'business_line_diversification',
            'effective_date', 'expiry_date', 'regulatory_approval', 'validation_method'
        )
        export_order = (
            'code', 'name', 'description', 'product_type', 'calculation_method',
            'base_diversification_factor', 'min_portfolio_size', 'max_portfolio_size',
            'mortality_factor', 'lapse_factor', 'expense_factor',
            'geographic_diversification', 'business_line_diversification',
            'effective_date', 'expiry_date', 'regulatory_approval', 'validation_method'
        )
        import_id_fields = ('code',)