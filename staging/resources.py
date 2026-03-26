"""
Import/Export Resources for IFRS17 Staging Models
Uses natural keys instead of primary keys/UUIDs for better data portability
"""

import re
from import_export import resources, fields, widgets
from import_export.widgets import ForeignKeyWidget, DecimalWidget, DateWidget

from core.admin import BaseResource
from core.widgets import SafeDecimalWidget
from .models import (
    LineOfBusiness,
    ValuationPeriod,
    IFRS4Balances,
    FinancialRatios,
    Cohort,
    LiabilityForIncurredClaims,
    LiabilityForRemainingCoverage,
    IFRS17IncomeStatement,
    Currency,
    ExchangeRate
)



class LineOfBusinessResource(BaseResource):
    """Import/Export resource for Line of Business using code as natural key"""

    class Meta:
        model = LineOfBusiness
        fields = ('code', 'name', 'zicarp_risk_margin', 'is_active', 'created_by', 'updated_by')
        export_order = ('code', 'name', 'zicarp_risk_margin', 'is_active')
        import_id_fields = ['code']


class ValuationPeriodWidget(ForeignKeyWidget):
    """Custom widget to handle ValuationPeriod using year, quarter, and month as natural key"""

    def clean(self, value, row=None, *args, **kwargs):
        """Parse various formats to ValuationPeriod object"""
        if not value:
            return None

        value = str(value).strip()
        
        # Handle year-end format: "Year-End 2024", "Year End 2024", "YE 2024", "Y/E 2024"
        value_upper = value.upper()
        if 'YEAR-END' in value_upper or 'YEAR END' in value_upper or value_upper.startswith('YE ') or value_upper.startswith('Y/E '):
            # Extract year from the string
            year_match = re.search(r'\d{4}', value)
            if year_match:
                year = int(year_match.group())
                try:
                    # Find year-end period for this year
                    return self.model.objects.get(year=year, is_year_end=True)
                except self.model.DoesNotExist:
                    return None
                except self.model.MultipleObjectsReturned:
                    return self.model.objects.filter(year=year, is_year_end=True).first()
        
        # Handle quarter format: "Q1 2024" or "2024-Q1" or "2024 Q1"
        if 'Q' in value.upper():
            parts = value.replace('-', ' ').split()
            if len(parts) == 2:
                # Handle both "Q1 2024" and "2024 Q1" formats
                if parts[0].upper().startswith('Q'):
                    quarter_str, year_str = parts
                else:
                    year_str, quarter_str = parts

                quarter = int(quarter_str.replace('Q', '').replace('q', ''))
                year = int(year_str)

                try:
                    return self.model.objects.get(year=year, quarter=quarter)
                except self.model.DoesNotExist:
                    return None
                except self.model.MultipleObjectsReturned:
                    return self.model.objects.filter(year=year, quarter=quarter).first()

        # Handle month format: "2024-01", "2024-1", "01/2024", "1/2024", "Jan 2024", "January 2024"
        # Month names mapping
        month_names = {
            'jan': 1, 'january': 1, 'feb': 2, 'february': 2, 'mar': 3, 'march': 3,
            'apr': 4, 'april': 4, 'may': 5, 'jun': 6, 'june': 6,
            'jul': 7, 'july': 7, 'aug': 8, 'august': 8, 'sep': 9, 'september': 9,
            'oct': 10, 'october': 10, 'nov': 11, 'november': 11, 'dec': 12, 'december': 12
        }
        
        # Try parsing month name format: "Jan 2024" or "January 2024"
        parts = value.replace('-', ' ').replace('/', ' ').split()
        if len(parts) == 2:
            month_part = parts[0].lower()
            year_part = parts[1]
            
            # Check if first part is a month name
            if month_part in month_names:
                month = month_names[month_part]
                try:
                    year = int(year_part)
                    # Try to find by year and month
                    period = self.model.objects.filter(year=year, month=month).first()
                    if period:
                        return period
                    # If not found, try to find by year and quarter (infer quarter from month)
                    quarter = ((month - 1) // 3) + 1
                    return self.model.objects.filter(year=year, quarter=quarter).first()
                except (ValueError, TypeError):
                    pass
            
            # Try parsing numeric format: "2024-01" or "01/2024"
            try:
                # Try "2024-01" or "2024-1" format
                if '-' in value or '/' in value:
                    if value.count('-') == 1 or value.count('/') == 1:
                        if '-' in value:
                            year_str, month_str = value.split('-')
                        else:
                            month_str, year_str = value.split('/')
                        
                        year = int(year_str.strip())
                        month = int(month_str.strip())
                        
                        if 1 <= month <= 12:
                            # Try to find by year and month
                            period = self.model.objects.filter(year=year, month=month).first()
                            if period:
                                return period
                            # If not found, try to find by year and quarter (infer quarter from month)
                            quarter = ((month - 1) // 3) + 1
                            return self.model.objects.filter(year=year, quarter=quarter).first()
            except (ValueError, TypeError):
                pass

        return None

    def render(self, value, obj=None, **kwargs):
        """Render ValuationPeriod with month if available, year-end format, or 'Q1 2024' format"""
        if value is None:
            return ""
        
        # If it's a year-end period, return "Year-End YYYY" format
        if hasattr(value, 'is_year_end') and value.is_year_end:
            return f"Year-End {value.year}"
        
        # If month is available, include it in the format
        if hasattr(value, 'month') and value.month:
            month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", 
                          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
            month_name = month_names[value.month - 1]
            return f"{month_name} {value.year}"
        
        # Fallback to quarter format or string representation
        return str(value)


class LineOfBusinessWidget(ForeignKeyWidget):
    """Custom widget to handle Line of Business using code as natural key"""

    def clean(self, value, row=None, *args, **kwargs):
        """Get LineOfBusiness by code"""
        if not value:
            return None
        return self.model.objects.get(code=value)

    def render(self, value, obj=None, **kwargs):
        """Render LineOfBusiness as code"""
        if value is None:
            return ""
        return value.code


class CurrencyWidget(ForeignKeyWidget):
    """Custom widget to handle Currency using code as natural key"""

    def clean(self, value, row=None, *args, **kwargs):
        """Get Currency by code"""
        if not value:
            return None
        return self.model.objects.get(code=value)

    def render(self, value, obj=None, **kwargs):
        """Render Currency as code"""
        if value is None:
            return ""
        return value.code


class ValuationPeriodResource(BaseResource):
    """Import/Export resource for Valuation Period using year+quarter as natural key"""

    period_identifier = fields.Field(
        column_name='period',
        attribute='period',
        readonly=True
    )

    class Meta:
        model = ValuationPeriod
        fields = ('year', 'quarter', 'period_identifier', 'period_start', 'period_end', 'is_year_end', 'status')
        export_order = ('year', 'quarter', 'period_identifier', 'period_start', 'period_end', 'is_year_end', 'status')
        import_id_fields = ['year', 'quarter']

    def dehydrate_period_identifier(self, period):
        """Add a readable period identifier for export"""
        return str(period)


class IFRS4BalancesResource(BaseResource):
    """Import/Export resource for IFRS4 Balances using natural keys"""

    valuation_period = fields.Field(
        column_name='period',
        attribute='valuation_period',
        widget=ValuationPeriodWidget(ValuationPeriod, 'year')
    )

    line_of_business = fields.Field(
        column_name='lob_code',
        attribute='line_of_business',
        widget=LineOfBusinessWidget(LineOfBusiness, 'code')
    )

    currency = fields.Field(
        column_name='currency_code',
        attribute='currency',
        widget=CurrencyWidget(Currency, 'code')
    )
    
    # Decimal fields with SafeDecimalWidget to handle Excel formatting
    gross_written_premium = fields.Field(
        column_name='gross_written_premium',
        attribute='gross_written_premium',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    reinsurance_premium_ceded = fields.Field(
        column_name='reinsurance_premium_ceded',
        attribute='reinsurance_premium_ceded',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    unearned_premium_reserve_opening = fields.Field(
        column_name='unearned_premium_reserve_opening',
        attribute='unearned_premium_reserve_opening',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    unearned_premium_reserve = fields.Field(
        column_name='unearned_premium_reserve',
        attribute='unearned_premium_reserve',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    deferred_acquisition_costs_opening = fields.Field(
        column_name='deferred_acquisition_costs_opening',
        attribute='deferred_acquisition_costs_opening',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    deferred_acquisition_costs = fields.Field(
        column_name='deferred_acquisition_costs',
        attribute='deferred_acquisition_costs',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    outstanding_claims_reserve_opening = fields.Field(
        column_name='outstanding_claims_reserve_opening',
        attribute='outstanding_claims_reserve_opening',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    outstanding_claims_reserve = fields.Field(
        column_name='outstanding_claims_reserve',
        attribute='outstanding_claims_reserve',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    ibnr_reserve_opening = fields.Field(
        column_name='ibnr_reserve_opening',
        attribute='ibnr_reserve_opening',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    ibnr_reserve = fields.Field(
        column_name='ibnr_reserve',
        attribute='ibnr_reserve',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    claims_paid = fields.Field(
        column_name='claims_paid',
        attribute='claims_paid',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    commission_paid = fields.Field(
        column_name='commission_paid',
        attribute='commission_paid',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    commission_income = fields.Field(
        column_name='commission_income',
        attribute='commission_income',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    acquisition_expenses = fields.Field(
        column_name='acquisition_expenses',
        attribute='acquisition_expenses',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    attributable_expenses = fields.Field(
        column_name='attributable_expenses',
        attribute='attributable_expenses',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    reinsurance_commission_received = fields.Field(
        column_name='reinsurance_commission_received',
        attribute='reinsurance_commission_received',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    reinsurance_recoveries = fields.Field(
        column_name='reinsurance_recoveries',
        attribute='reinsurance_recoveries',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    # Computed fields - export only (readonly=True prevents import)
    net_written_premium = fields.Field(
        column_name='net_written_premium',
        attribute='net_written_premium',
        readonly=True
    )
    
    claims_incurred = fields.Field(
        column_name='claims_incurred',
        attribute='claims_incurred',
        widget=SafeDecimalWidget(allow_null=False)
    )
    
    net_commission = fields.Field(
        column_name='net_commission',
        attribute='net_commission',
        readonly=True
    )
    
    def import_field(self, field, obj, data, is_m2m=False, **kwargs):
        """Override to skip computed/readonly fields during import"""
        # Skip readonly/computed fields during import
        if field.readonly:
            return
        super().import_field(field, obj, data, is_m2m=is_m2m, **kwargs)

    class Meta:
        model = IFRS4Balances
        fields = (
            'valuation_period', 'line_of_business', 'currency',
            'gross_written_premium', 'net_written_premium', 
            'unearned_premium_reserve_opening', 'unearned_premium_reserve',
            'deferred_acquisition_costs_opening', 'deferred_acquisition_costs',
            'outstanding_claims_reserve_opening', 'outstanding_claims_reserve',
            'ibnr_reserve_opening', 'ibnr_reserve',
            'claims_paid', 'claims_incurred',
            'commission_paid', 'commission_income', 'net_commission',
            'acquisition_expenses', 'attributable_expenses',
            'reinsurance_premium_ceded', 'reinsurance_commission_received', 'reinsurance_recoveries',
            'data_source', 'notes', 'is_active', 'created_by', 'updated_by'
        )
        export_order = (
            'valuation_period', 'line_of_business', 'currency',
            'gross_written_premium', 'reinsurance_premium_ceded', 'net_written_premium', 
            'unearned_premium_reserve_opening', 'unearned_premium_reserve',
            'deferred_acquisition_costs_opening', 'deferred_acquisition_costs',
            'outstanding_claims_reserve_opening', 'outstanding_claims_reserve',
            'ibnr_reserve_opening', 'ibnr_reserve',
            'claims_paid', 'claims_incurred',
            'commission_paid', 'commission_income', 'net_commission',
            'acquisition_expenses', 'attributable_expenses',
            'reinsurance_commission_received', 'reinsurance_recoveries',
            'data_source', 'notes', 'is_active'
        )
        import_id_fields = ['valuation_period', 'line_of_business', 'currency']


class FinancialRatiosResource(BaseResource):
    """Import/Export resource for Financial Ratios"""

    valuation_period = fields.Field(
        column_name='period',
        attribute='ifrs4_balance__valuation_period',
        widget=ValuationPeriodWidget(ValuationPeriod, 'year'),
        readonly=True
    )

    line_of_business = fields.Field(
        column_name='lob_code',
        attribute='ifrs4_balance__line_of_business',
        widget=LineOfBusinessWidget(LineOfBusiness, 'code'),
        readonly=True
    )

    class Meta:
        model = FinancialRatios
        fields = (
            'valuation_period', 'line_of_business',
            'loss_ratio', 'commission_ratio', 'expense_ratio', 'combined_ratio',
            'profitability', 'calculated_at'
        )
        export_order = (
            'valuation_period', 'line_of_business',
            'loss_ratio', 'commission_ratio', 'expense_ratio', 'combined_ratio',
            'profitability', 'calculated_at'
        )


class CohortWidget(ForeignKeyWidget):
    """Custom widget to handle Cohort using code as natural key"""

    def clean(self, value, row=None, *args, **kwargs):
        """Get Cohort by code"""
        if not value:
            return None
        return self.model.objects.get(code=value)

    def render(self, value, obj=None, **kwargs):
        """Render Cohort as code"""
        if value is None:
            return ""
        return value.code


class CohortResource(BaseResource):
    """Import/Export resource for Cohort using code as natural key"""

    line_of_business = fields.Field(
        column_name='lob_code',
        attribute='line_of_business',
        widget=LineOfBusinessWidget(LineOfBusiness, 'code')
    )
    
    currency = fields.Field(
        column_name='currency_code',
        attribute='currency',
        widget=CurrencyWidget(Currency, 'code')
    )

    class Meta:
        model = Cohort
        fields = (
            'code', 'line_of_business', 'currency', 'inception_year', 'inception_quarter',
            'profitability', 'is_active'
        )
        export_order = (
            'code', 'line_of_business', 'currency', 'inception_year', 'inception_quarter',
            'profitability', 'is_active'
        )
        import_id_fields = ['code']


class LiabilityForIncurredClaimsResource(BaseResource):
    """Import/Export resource for LIC using natural keys"""

    valuation_period = fields.Field(
        column_name='period',
        attribute='valuation_period',
        widget=ValuationPeriodWidget(ValuationPeriod, 'year')
    )

    cohort = fields.Field(
        column_name='cohort_code',
        attribute='cohort',
        widget=CohortWidget(Cohort, 'code')
    )

    currency = fields.Field(
        column_name='currency_code',
        attribute='currency',
        widget=CurrencyWidget(Currency, 'code')
    )

    class Meta:
        model = LiabilityForIncurredClaims
        fields = (
            'valuation_period', 'cohort', 'currency',
            'gross_ocr', 'gross_ibnr', 'gross_best_estimate', 'gross_risk_adjustment', 'gross_lic_total',
            'reinsurance_ocr', 'reinsurance_ibnr', 'reinsurance_best_estimate',
            'reinsurance_risk_adjustment', 'reinsurance_lic_total',
            'net_lic_total', 'calculated_at'
        )
        export_order = (
            'valuation_period', 'cohort', 'currency',
            'gross_ocr', 'gross_ibnr', 'gross_best_estimate', 'gross_risk_adjustment', 'gross_lic_total',
            'reinsurance_ocr', 'reinsurance_ibnr', 'reinsurance_best_estimate',
            'reinsurance_risk_adjustment', 'reinsurance_lic_total',
            'net_lic_total', 'calculated_at'
        )
        import_id_fields = ['valuation_period', 'cohort', 'currency']


class LiabilityForRemainingCoverageResource(BaseResource):
    """Import/Export resource for LRC using natural keys"""

    valuation_period = fields.Field(
        column_name='period',
        attribute='valuation_period',
        widget=ValuationPeriodWidget(ValuationPeriod, 'year')
    )

    cohort = fields.Field(
        column_name='cohort_code',
        attribute='cohort',
        widget=CohortWidget(Cohort, 'code')
    )

    currency = fields.Field(
        column_name='currency_code',
        attribute='currency',
        widget=CurrencyWidget(Currency, 'code')
    )

    class Meta:
        model = LiabilityForRemainingCoverage
        fields = (
            'valuation_period', 'cohort', 'currency',
            'gross_upr', 'gross_dac', 'gross_loss_component', 'gross_lrc_total',
            'reinsurance_upr', 'reinsurance_lrc_total',
            'net_lrc_total', 'calculated_at'
        )
        export_order = (
            'valuation_period', 'cohort', 'currency',
            'gross_upr', 'gross_dac', 'gross_loss_component', 'gross_lrc_total',
            'reinsurance_upr', 'reinsurance_lrc_total',
            'net_lrc_total', 'calculated_at'
        )
        import_id_fields = ['valuation_period', 'cohort', 'currency']


class IFRS17IncomeStatementResource(BaseResource):
    """Import/Export resource for IFRS17 Income Statement using natural keys"""

    valuation_period = fields.Field(
        column_name='period',
        attribute='valuation_period',
        widget=ValuationPeriodWidget(ValuationPeriod, 'year')
    )

    cohort = fields.Field(
        column_name='cohort_code',
        attribute='cohort',
        widget=CohortWidget(Cohort, 'code')
    )

    currency = fields.Field(
        column_name='currency_code',
        attribute='currency',
        widget=CurrencyWidget(Currency, 'code')
    )

    class Meta:
        model = IFRS17IncomeStatement
        fields = (
            'valuation_period', 'cohort', 'currency',
            'insurance_revenue',
            'incurred_claims', 'amortization_of_acquisition_costs', 'other_expenses',
            'total_insurance_service_expenses',
            'reinsurance_expenses', 'reinsurance_income', 'net_reinsurance_result',
            'insurance_service_result', 'calculated_at'
        )
        export_order = (
            'valuation_period', 'cohort', 'currency',
            'insurance_revenue',
            'incurred_claims', 'amortization_of_acquisition_costs', 'other_expenses',
            'total_insurance_service_expenses',
            'reinsurance_expenses', 'reinsurance_income', 'net_reinsurance_result',
            'insurance_service_result', 'calculated_at'
        )
        import_id_fields = ['valuation_period', 'cohort', 'currency']


class CurrencyResource(BaseResource):
    """Import/Export resource for Currency using code as natural key"""

    class Meta:
        model = Currency
        fields = ('code', 'name', 'symbol', 'numeric_code', 'decimal_places', 'is_base_currency', 'is_presentation_currency', 'country', 'description', 'created_by', 'updated_by')
        export_order = ('code', 'name', 'symbol', 'numeric_code', 'decimal_places', 'is_base_currency', 'is_presentation_currency', 'country', 'description')
        import_id_fields = ['code']


class ExchangeRateResource(BaseResource):
    """Import/Export resource for Exchange Rate using natural keys"""

    valuation_period = fields.Field(
        column_name='period',
        attribute='valuation_period',
        widget=ValuationPeriodWidget(ValuationPeriod, 'year')
    )

    from_currency = fields.Field(
        column_name='from_currency_code',
        attribute='from_currency',
        widget=CurrencyWidget(Currency, 'code')
    )

    to_currency = fields.Field(
        column_name='to_currency_code',
        attribute='to_currency',
        widget=CurrencyWidget(Currency, 'code')
    )

    class Meta:
        model = ExchangeRate
        fields = (
            'valuation_period', 'from_currency', 'to_currency',
            'rate', 'effective_date', 'rate_type', 'is_active', 'created_by', 'updated_by'
        )
        export_order = (
            'valuation_period', 'from_currency', 'to_currency',
            'rate', 'effective_date', 'rate_type', 'is_active', 'created_by', 'updated_by'
        )
        import_id_fields = ['valuation_period', 'from_currency', 'to_currency']
