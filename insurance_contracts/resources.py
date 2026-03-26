from import_export import fields
from import_export.widgets import ForeignKeyWidget, DateWidget

from core.admin import BaseResource
from core.models import BusinessUnit, Currency
from core.widgets import SafeDecimalWidget
from .models import ProductLine, ProductType, Portfolio, CohortGroup, InsuranceContract


class ProductLineResource(BaseResource):
    """Resource for importing/exporting Product Lines"""
    business_unit = fields.Field(
        column_name='business_unit',
        attribute='business_unit',
        widget=ForeignKeyWidget(BusinessUnit, 'name')
    )

    class Meta:
        model = ProductLine
        fields = ('code', 'name', 'description', 'business_unit', 'created_by', 'updated_by')
        export_order = ('code', 'name', 'description', 'business_unit')
        import_id_fields = ('code',)


class ProductTypeResource(BaseResource):
    """Resource for importing/exporting Product Types"""
    product_line = fields.Field(
        column_name='product_line',
        attribute='product_line',
        widget=ForeignKeyWidget(ProductLine, 'code')
    )
    portfolio = fields.Field(
        column_name='portfolio',
        attribute='portfolio',
        widget=ForeignKeyWidget(Portfolio, 'code')
    )
    currency = fields.Field(
        column_name='currency',
        attribute='currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )

    class Meta:
        model = ProductType
        fields = (
            'code', 'name', 'description', 'product_line', 'portfolio',  'measurement_model',
            'coverage_type', 'coverage_period_months', 'has_significant_financing',
            'has_discretionary_participation', 'minimum_sum_assured',
            'maximum_sum_assured', 'minimum_age', 'maximum_age', 'currency', 'development_factor',
            'expected_loss_ratio', 'risk_adjustment_rate',
            'created_by', 'updated_by'
        )
        export_order = (
            'code', 'name', 'description', 'product_line', 'portfolio', 'currency', 'measurement_model',
            'coverage_type', 'coverage_period_months', 'has_significant_financing',
            'has_discretionary_participation', 'minimum_sum_assured',
            'maximum_sum_assured', 'minimum_age', 'maximum_age',
        )
        import_id_fields = ('code',)


class PortfolioResource(BaseResource):
    """Resource for importing/exporting Portfolios"""
    business_unit = fields.Field(
        column_name='business_unit',
        attribute='business_unit',
        widget=ForeignKeyWidget(BusinessUnit, 'name')
    )

    currency = fields.Field(
        column_name='currency',
        attribute='currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )

    # Export/import product_types by code list (comma-separated)
    # product_types = fields.Field(column_name='product_types')

    class Meta:
        model = Portfolio
        fields = (
            'code', 'name', 'description', 'currency', 'business_unit', 'risk_profile',
            'created_by', 'updated_by'
        )
        export_order = (
            'code', 'name', 'description', 'currency', 'business_unit', 'risk_profile', 'product_types'
        )
        import_id_fields = ('code',)

    def dehydrate_product_types(self, obj):
        return ",".join(obj.product_types.values_list('code', flat=True))

    def before_import_row(self, row, **kwargs):
        # Resolve product_types codes into M2M after object creation
        self._pending_product_types = row.get('product_types', '')

    def after_import_instance(self, instance, new, **kwargs):
        codes = getattr(self, '_pending_product_types', '')
        if codes:
            codes_list = [c.strip() for c in codes.split(',') if c.strip()]
            pts = ProductType.objects.filter(code__in=codes_list)
            instance.product_types.set(pts)


class CohortGroupResource(BaseResource):
    """Resource for importing/exporting Cohort Groups"""
    portfolio = fields.Field(
        column_name='portfolio',
        attribute='portfolio',
        widget=ForeignKeyWidget(Portfolio, 'code')
    )

    class Meta:
        model = CohortGroup
        fields = (
            'code', 'name', 'portfolio', 'issue_year', 'issue_quarter',
            'issue_month', 'profitability_group', 'total_contracts',
            'total_sum_assured', 'total_total_premium', 'average_issue_age',
            'valuation_status'
        )
        export_order = (
            'code', 'name', 'portfolio', 'issue_year', 'issue_quarter',
            'issue_month', 'profitability_group', 'total_contracts',
            'total_sum_assured', 'total_total_premium', 'average_issue_age',
            'valuation_status'
        )
        import_id_fields = ('code',)


class InsuranceContractResource(BaseResource):
    """Resource for importing/exporting Insurance Contracts"""
    cohort_group = fields.Field(
        column_name='cohort_group',
        attribute='cohort_group',
        widget=ForeignKeyWidget(CohortGroup, 'code')
    )
    product_type = fields.Field(
        column_name='product_type',
        attribute='product_type',
        widget=ForeignKeyWidget(ProductType, 'code')
    )
    contract_currency = fields.Field(
        column_name='contract_currency',
        attribute='contract_currency',
        widget=ForeignKeyWidget(Currency, 'code')
    )
    cedent = fields.Field(
        column_name='cedent',
        attribute='cedent',
        widget=ForeignKeyWidget(BusinessUnit, 'code')
    )
    reinsurance_contract = fields.Field(
        column_name='reinsurance_contract',
        attribute='reinsurance_contract',
        widget=ForeignKeyWidget(InsuranceContract, 'contract_number')
    )

    # Date fields
    inception_date = fields.Field(
        column_name='inception_date',
        attribute='inception_date',
        widget=DateWidget('%Y-%m-%d')
    )
    issue_date = fields.Field(
        column_name='issue_date',
        attribute='issue_date',
        widget=DateWidget('%Y-%m-%d')
    )
    maturity_date = fields.Field(
        column_name='maturity_date',
        attribute='maturity_date',
        widget=DateWidget('%Y-%m-%d')
    )
    date_of_birth = fields.Field(
        column_name='date_of_birth',
        attribute='date_of_birth',
        widget=DateWidget('%Y-%m-%d')
    )
    
    # Decimal fields with safe handling
    sum_assured = fields.Field(
        column_name='sum_assured',
        attribute='sum_assured',
        widget=SafeDecimalWidget(allow_null=False)  # has default=0
    )
    modal_premium = fields.Field(
        column_name='modal_premium',
        attribute='modal_premium',
        widget=SafeDecimalWidget(allow_null=False)  # has default=0
    )
    coverage_percentage = fields.Field(
        column_name='coverage_percentage',
        attribute='coverage_percentage',
        widget=SafeDecimalWidget(allow_null=False)  # has default=0
    )
    retention_amount = fields.Field(
        column_name='retention_amount',
        attribute='retention_amount',
        widget=SafeDecimalWidget(allow_null=False)  # has default=0
    )
    limit_amount = fields.Field(
        column_name='limit_amount',
        attribute='limit_amount',
        widget=SafeDecimalWidget(allow_null=True)  # has null=True, blank=True
    )
    reinsurance_premium_amount = fields.Field(
        column_name='reinsurance_premium_amount',
        attribute='reinsurance_premium_amount',
        widget=SafeDecimalWidget(allow_null=False)  # has default=0
    )
    commission_amount = fields.Field(
        column_name='commission_amount',
        attribute='commission_amount',
        widget=SafeDecimalWidget(allow_null=False)  # has default=0
    )
    reinsurance_commission_amount = fields.Field(
        column_name='reinsurance_commission_amount',
        attribute='reinsurance_commission_amount',
        widget=SafeDecimalWidget(allow_null=False)  # has default=0
    )
    profit_commission_amount = fields.Field(
        column_name='profit_commission_amount',
        attribute='profit_commission_amount',
        widget=SafeDecimalWidget(allow_null=False)  # has default=0
    )
    reinsurance_share = fields.Field(
        column_name='reinsurance_share',
        attribute='reinsurance_share',
        widget=SafeDecimalWidget(allow_null=True)  # has null=True, blank=True
    )

    class Meta:
        model = InsuranceContract
        import_id_fields = ['contract_number']
        fields = (
            'contract_number', 'contract_type', 'cohort_group', 'product_type',
            'issue_date', 'inception_date', 'maturity_date',
            'sum_assured', 'modal_premium', 'premium_frequency',
            'date_of_birth', 'insured_gender', 'insured_smoking_status',
            'contract_status', 'contract_currency',
            'reinsurance_type', 'reinsurer_name', 'reinsurer_rating',
            'coverage_percentage', 'retention_amount', 'limit_amount',
            'reinsurance_premium_amount', 'commission_amount', 'reinsurance_share', 'reinsurance_commission_amount',
            'profit_commission_amount',
            'cedent', 'reinsurance_contract',
            'created_by', 'updated_by'
        )
        export_order = (
            'contract_number', 'contract_type', 'cohort_group', 'product_type',
            'issue_date', 'inception_date', 'maturity_date',
            'sum_assured', 'modal_premium', 'premium_frequency',
            'date_of_birth', 'insured_gender', 'insured_smoking_status',
            'contract_status', 'contract_currency',
            'reinsurance_type', 'reinsurer_name', 'reinsurer_rating',
            'coverage_percentage', 'retention_amount', 'limit_amount',
            'reinsurance_premium_amount', 'commission_amount', 'reinsurance_share', 'reinsurance_commission_amount',
            'profit_commission_amount',
            'cedent', 'reinsurance_contract',
            'created_by', 'updated_by'
        )
