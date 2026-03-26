"""
IFRS 17 PAA Calculation Engine - Django Models
Implements aggregate-level PAA calculations based on IFRS 4 balances
"""

from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.conf import settings
from decimal import Decimal
from datetime import date
from types import SimpleNamespace

from ifrs17_multitenant.base_model import BaseAuditModel


class LineOfBusiness(BaseAuditModel):
    """Master data for Lines of Business"""
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    zicarp_risk_margin = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="ZICARP risk margin percentage"
    )

    class Meta:
        db_table = 'ifrs17_line_of_business'
        verbose_name = 'Line of Business'
        verbose_name_plural = 'Lines of Business'

    def __str__(self):
        return f"{self.code} - {self.name}"

    @property
    def ifrs4_balances_count(self):
        """Count of IFRS4 balances for this line of business"""
        return self.ifrs4balances_set.count()


class ValuationPeriod(BaseAuditModel):
    """Reporting periods for IFRS 17 valuations"""
    period_start = models.DateField()
    period_end = models.DateField()
    year = models.IntegerField()
    quarter = models.IntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(4)],
        help_text="Quarter of the valuation period (1-4). Required for quarterly periods, optional for monthly periods."
    )
    month = models.IntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
        help_text="Month of the valuation period (1-12). Required for monthly periods, optional for quarterly periods."
    )
    is_year_end = models.BooleanField(default=False)
    status = models.CharField(
        max_length=20,
        choices=[
            ('DRAFT', 'Draft'),
            ('REVIEW', 'Under Review'),
            ('APPROVED', 'Approved'),
            ('FINALIZED', 'Finalized')
        ],
        default='DRAFT'
    )
    configuration_json = models.JSONField(
        null=True,
        blank=True,
        help_text="Stored configuration used for calculation as JSON"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ifrs17_valuation_period'
        # Note: unique_together with nullable fields requires special handling
        # We'll use model validation in clean() method to ensure uniqueness
        # For quarterly periods: year+quarter must be unique
        # For monthly periods: year+month must be unique
        constraints = [
            models.UniqueConstraint(
                fields=['year', 'quarter'],
                condition=models.Q(quarter__isnull=False),
                name='unique_quarterly_period'
            ),
            models.UniqueConstraint(
                fields=['year', 'month'],
                condition=models.Q(month__isnull=False),
                name='unique_monthly_period'
            ),
        ]
        ordering = ['-year', '-quarter', '-month']

    @property
    def name(self):
        """Return formatted name of the period"""
        return str(self)
    
    def __str__(self):
        """Return string representation of the period"""
        if self.is_year_end:
            return f"Year-End {self.year}"
        elif self.month:
            month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", 
                          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
            return f"{month_names[self.month - 1]} {self.year}"
        elif self.quarter:
            return f"Q{self.quarter} {self.year}"
        else:
            return f"{self.year}"
    
    def clean(self):
        """Validate that either quarter or month is provided (unless year-end), and ensure uniqueness"""
        from django.core.exceptions import ValidationError
        
        # Year-end periods don't require quarter or month
        if not self.is_year_end:
            if not self.quarter and not self.month:
                raise ValidationError("Either quarter or month must be provided for a valuation period (unless it's a year-end period).")
        
        # Validate uniqueness (only if not year-end or if quarter/month is provided)
        if self.is_year_end:
            # For year-end, check for duplicate year with is_year_end=True
            existing = ValuationPeriod.objects.filter(
                year=self.year,
                is_year_end=True
            ).exclude(pk=self.pk if self.pk else None)
            if existing.exists():
                raise ValidationError(f"A year-end valuation period for {self.year} already exists.")
        else:
            # For non-year-end periods, validate quarter/month uniqueness
            if self.quarter:
                # Check for duplicate year+quarter combination
                existing = ValuationPeriod.objects.filter(
                    year=self.year, 
                    quarter=self.quarter
                ).exclude(pk=self.pk if self.pk else None)
                if existing.exists():
                    raise ValidationError(f"A valuation period for Q{self.quarter} {self.year} already exists.")
            
            if self.month:
                # Check for duplicate year+month combination
                existing = ValuationPeriod.objects.filter(
                    year=self.year, 
                    month=self.month
                ).exclude(pk=self.pk if self.pk else None)
                if existing.exists():
                    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", 
                                  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
                    month_name = month_names[self.month - 1]
                    raise ValidationError(f"A valuation period for {month_name} {self.year} already exists.")
        
        super().clean()


class IFRS4Balances(BaseAuditModel):
    """IFRS 4 balances as starting point for IFRS 17 calculations"""
    valuation_period = models.ForeignKey(
        ValuationPeriod, 
        on_delete=models.CASCADE,
        help_text="The valuation period (quarter/year) for which these balances are reported"
    )
    line_of_business = models.ForeignKey(
        LineOfBusiness, 
        on_delete=models.CASCADE,
        help_text="The line of business (LOB) for which these balances are recorded"
    )
    currency = models.ForeignKey(
        'Currency',
        on_delete=models.PROTECT,
        related_name='ifrs4_balances',
        null=True,
        blank=True,
        help_text="Currency in which these balances are denominated"
    )

    # Premium data
    gross_written_premium = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="Gross Written Premium (GWP)",
        help_text="Total premium written before deducting reinsurance ceded. This is the gross amount of all premiums written during the period."
    )
    # Note: net_written_premium is now a property calculated from gross_written_premium - reinsurance_premium_ceded
    # Unearned Premium Reserve (UPR) - Opening and Closing Balances
    unearned_premium_reserve_opening = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="UPR Opening Balance",
        help_text="Opening balance of Unearned Premium Reserve (UPR) at the start of the period. UPR represents the portion of written premium that relates to future coverage periods."
    )
    unearned_premium_reserve = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="UPR Closing Balance",
        help_text="Closing balance of Unearned Premium Reserve (UPR) at the end of the period. Used in LRC calculations: LRC = UPR - DAC + Loss Component."
    )
    
    # Deferred Acquisition Costs (DAC) - Opening and Closing Balances
    deferred_acquisition_costs_opening = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="DAC Opening Balance",
        help_text="Opening balance of Deferred Acquisition Costs (DAC) at the start of the period. DAC represents acquisition costs deferred and amortized over the coverage period."
    )
    deferred_acquisition_costs = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="DAC Closing Balance",
        help_text="Closing balance of Deferred Acquisition Costs (DAC) at the end of the period. DAC is an asset that reduces LRC: LRC = UPR - DAC + Loss Component."
    )

    # Claims Reserves - Opening and Closing Balances
    outstanding_claims_reserve_opening = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="OCR Opening Balance",
        help_text="Opening balance of Outstanding Claims Reserve (OCR) at the start of the period. OCR represents estimated liability for claims that have been reported but not yet paid."
    )
    outstanding_claims_reserve = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="OCR Closing Balance",
        help_text="Closing balance of Outstanding Claims Reserve (OCR) at the end of the period. Part of LIC (Liability for Incurred Claims) calculation."
    )
    ibnr_reserve_opening = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="IBNR Opening Balance",
        help_text="Opening balance of Incurred But Not Reported (IBNR) reserve at the start of the period. IBNR represents estimated liability for claims that have occurred but have not yet been reported."
    )
    ibnr_reserve = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="IBNR Closing Balance",
        help_text="Closing balance of Incurred But Not Reported (IBNR) reserve at the end of the period. Part of LIC (Liability for Incurred Claims) calculation."
    )
    claims_paid = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="Claims Paid",
        help_text="Total amount of claims paid during the period. Used for loss ratio calculations and claims incurred calculation."
    )
    claims_incurred = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        null=True,
        blank=True,
        verbose_name="Claims Incurred",
        help_text="Total claims incurred during the period. If not set or 0, will be auto-calculated as Claims Paid + Change in Reserves (OCR + IBNR). Can be manually entered."
    )

    # Expense data
    commission_paid = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="Commission Paid",
        help_text="Commission expenses paid to agents/brokers during the period. Part of acquisition costs that may be deferred as DAC. Used in commission ratio calculations."
    )
    commission_income = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="Commission Income",
        help_text="Commission income received from reinsurers. Reduces net commission expense. Net commission = Commission Paid - Commission Income."
    )
    acquisition_expenses = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="Acquisition Expenses",
        help_text="Expenses directly attributable to acquiring new insurance contracts (excluding commissions). These costs may be deferred as DAC and amortized over the coverage period. Used in expense ratio and DAC calculations."
    )
    attributable_expenses = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="Attributable Expenses",
        help_text="Expenses that can be directly attributed to the insurance contracts. Used in expense ratio calculations: Attributable Expenses / Gross Written Premium."
    )

    # Reinsurance
    reinsurance_premium_ceded = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="Reinsurance Premium Ceded",
        help_text="Premium ceded to reinsurers during the period. Used to calculate Net Written Premium = Gross Written Premium - Reinsurance Premium Ceded."
    )
    reinsurance_commission_received = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="Reinsurance Commission Received",
        help_text="Commission received from reinsurers. Reduces net commission expenses and is included in commission income."
    )
    reinsurance_recoveries = models.DecimalField(
        max_digits=15, 
        decimal_places=2, 
        default=0,
        verbose_name="Reinsurance Recoveries",
        help_text="Amounts recovered from reinsurers for claims during the period. Used in net liability calculations."
    )

    # Metadata
    data_source = models.CharField(
        max_length=200, 
        blank=True,
        help_text="Source system or method from which this data was imported (e.g., 'Core System Export', 'Manual Entry', 'API Integration')"
    )
    notes = models.TextField(
        blank=True,
        help_text="Additional notes, comments, or explanations about this balance record"
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Whether this balance record is active. Inactive records are excluded from calculations and reports."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ifrs17_ifrs4_balances'
        unique_together = [['valuation_period', 'line_of_business', 'currency']]
        verbose_name = 'IFRS 4 Balance'
        verbose_name_plural = 'IFRS 4 Balances'

    def __str__(self):
        return f"{self.line_of_business.code} - {self.valuation_period}"

    def save(self, *args, **kwargs):
        """Override save to auto-calculate claims_incurred if not set or zero"""
        # Auto-calculate claims_incurred if it's None, blank, or zero
        # If a non-zero value is set, use that value instead
        if self.claims_incurred is None or self.claims_incurred == 0:
            self.auto_calculate_claims_incurred(save=False)
        super().save(*args, **kwargs)

    @property
    def net_written_premium(self):
        """Net written premium = Gross Written Premium - Reinsurance Premium Ceded"""
        return self.gross_written_premium - self.reinsurance_premium_ceded
    
    def calculate_claims_incurred(self):
        """
        Calculate claims incurred from components.
        Claims incurred = Claims Paid + Change in Reserves
        Change in reserves = (Closing OCR - Opening OCR) + (Closing IBNR - Opening IBNR)
        
        Returns:
            Decimal: Calculated claims incurred
        """
        change_in_ocr = self.outstanding_claims_reserve - self.outstanding_claims_reserve_opening
        change_in_ibnr = self.ibnr_reserve - self.ibnr_reserve_opening
        return self.claims_paid + change_in_ocr + change_in_ibnr
    
    def auto_calculate_claims_incurred(self, save=False):
        """
        Auto-calculate and populate the claims_incurred field from components.
        
        Args:
            save: If True, save the instance after updating the field
        
        Returns:
            Decimal: The calculated claims incurred value
        """
        calculated_value = self.calculate_claims_incurred()
        self.claims_incurred = calculated_value
        if save:
            self.save(update_fields=['claims_incurred'])
        return calculated_value
    
    @property
    def net_commission(self):
        """Net commission = paid - received"""
        return self.commission_paid - self.commission_income
    
    @property
    def net_claims_reserve(self):
        """Net claims reserve = Outstanding Claims Reserve + IBNR Reserve"""
        return self.outstanding_claims_reserve + self.ibnr_reserve
    
    @property
    def net_claims_reserve_opening(self):
        """Net claims reserve opening = Outstanding Claims Reserve Opening + IBNR Reserve Opening"""
        return self.outstanding_claims_reserve_opening + self.ibnr_reserve_opening
    
    @classmethod
    def get_consolidated_summary(cls, valuation_period, to_currency=None):
        """
        Get consolidated summary of all IFRS4 balances for a period.
        
        Args:
            valuation_period: ValuationPeriod instance
            to_currency: Target currency (defaults to base currency)
            
        Returns:
            dict: Consolidated totals by currency and overall
        """
        if to_currency is None:
            to_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
        
        balances = cls.objects.filter(valuation_period=valuation_period, is_active=True)
        
        # Group by currency
        by_currency = {}
        for balance in balances:
            # Handle None currency
            if balance.currency:
                currency_code = balance.currency.code
            else:
                currency_code = 'UNKNOWN'
            
            if currency_code not in by_currency:
                by_currency[currency_code] = {
                    'currency': balance.currency,
                    'gross_written_premium': Decimal('0'),
                    'net_written_premium': Decimal('0'),
                    'unearned_premium_reserve_opening': Decimal('0'),
                    'unearned_premium_reserve': Decimal('0'),
                    'deferred_acquisition_costs_opening': Decimal('0'),
                    'deferred_acquisition_costs': Decimal('0'),
                    'outstanding_claims_reserve_opening': Decimal('0'),
                    'outstanding_claims_reserve': Decimal('0'),
                    'ibnr_reserve_opening': Decimal('0'),
                    'ibnr_reserve': Decimal('0'),
                }
            
            by_currency[currency_code]['gross_written_premium'] += balance.gross_written_premium
            by_currency[currency_code]['net_written_premium'] += balance.net_written_premium
            by_currency[currency_code]['unearned_premium_reserve_opening'] += balance.unearned_premium_reserve_opening
            by_currency[currency_code]['unearned_premium_reserve'] += balance.unearned_premium_reserve
            by_currency[currency_code]['deferred_acquisition_costs_opening'] += balance.deferred_acquisition_costs_opening
            by_currency[currency_code]['deferred_acquisition_costs'] += balance.deferred_acquisition_costs
            by_currency[currency_code]['outstanding_claims_reserve_opening'] += balance.outstanding_claims_reserve_opening
            by_currency[currency_code]['outstanding_claims_reserve'] += balance.outstanding_claims_reserve
            by_currency[currency_code]['ibnr_reserve_opening'] += balance.ibnr_reserve_opening
            by_currency[currency_code]['ibnr_reserve'] += balance.ibnr_reserve
        
        # Consolidate to target currency
        consolidated = {
            'gross_written_premium': Decimal('0'),
            'net_written_premium': Decimal('0'),
            'unearned_premium_reserve_opening': Decimal('0'),
            'unearned_premium_reserve': Decimal('0'),
            'deferred_acquisition_costs_opening': Decimal('0'),
            'deferred_acquisition_costs': Decimal('0'),
            'outstanding_claims_reserve_opening': Decimal('0'),
            'outstanding_claims_reserve': Decimal('0'),
            'ibnr_reserve_opening': Decimal('0'),
            'ibnr_reserve': Decimal('0'),
        }
        
        if to_currency:
            for currency_code, amounts in by_currency.items():
                source_currency = amounts['currency']
                
                # Skip if source currency is None (UNKNOWN currency)
                if source_currency is None:
                    continue
                
                if source_currency == to_currency:
                    # Same currency, add directly
                    for key in consolidated:
                        consolidated[key] += amounts[key]
                else:
                    # Convert using exchange rate
                    exchange_rate_obj = ExchangeRate.get_rate(
                        valuation_period,
                        source_currency,
                        to_currency,
                        rate_type='PERIOD_END'
                    )
                    if exchange_rate_obj:
                        rate = exchange_rate_obj.rate
                        for key in consolidated:
                            consolidated[key] += amounts[key] * rate
        
        return {
            'by_currency': by_currency,
            'consolidated': consolidated,
            'consolidation_currency': to_currency
        }


class BalanceCalculationResult(BaseAuditModel):
    """
    Stores calculated balance results from raw contract and claim data
    These can be reviewed and copied to IFRS4Balances if the user agrees
    """
    valuation_period = models.ForeignKey(
        ValuationPeriod,
        on_delete=models.CASCADE,
        related_name='balance_calculations',
        help_text="The valuation period for which these balances were calculated"
    )
    line_of_business = models.ForeignKey(
        LineOfBusiness,
        on_delete=models.CASCADE,
        related_name='balance_calculations',
        help_text="The line of business (LOB) for which these balances were calculated"
    )
    currency = models.ForeignKey(
        'Currency',
        on_delete=models.PROTECT,
        related_name='balance_calculations',
        null=True,
        blank=True,
        help_text="Currency in which these balances are denominated"
    )

    # Premium data
    gross_written_premium = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="Gross Written Premium (GWP)",
        help_text="Total premium written calculated from raw contract data"
    )
    unearned_premium_reserve_opening = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="UPR Opening Balance",
        help_text="Opening balance of Unearned Premium Reserve calculated from raw data"
    )
    unearned_premium_reserve = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="UPR Closing Balance",
        help_text="Closing balance of Unearned Premium Reserve calculated from raw data"
    )

    # Deferred Acquisition Costs (DAC)
    deferred_acquisition_costs_opening = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="DAC Opening Balance",
        help_text="Opening balance of Deferred Acquisition Costs"
    )
    deferred_acquisition_costs = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="DAC Closing Balance",
        help_text="Closing balance of Deferred Acquisition Costs"
    )

    # Claims Reserves
    outstanding_claims_reserve_opening = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="OCR Opening Balance",
        help_text="Opening balance of Outstanding Claims Reserve calculated from raw data"
    )
    outstanding_claims_reserve = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="OCR Closing Balance",
        help_text="Closing balance of Outstanding Claims Reserve calculated from raw data"
    )
    ibnr_reserve_opening = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="IBNR Opening Balance",
        help_text="Opening balance of IBNR reserve"
    )
    ibnr_reserve = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="IBNR Closing Balance",
        help_text="Closing balance of IBNR reserve"
    )
    claims_paid = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="Claims Paid",
        help_text="Total claims paid calculated from raw claim data"
    )

    # Expense data
    commission_paid = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="Commission Paid"
    )
    commission_income = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="Commission Income"
    )
    acquisition_expenses = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="Acquisition Expenses"
    )
    attributable_expenses = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="Attributable Expenses"
    )

    # Reinsurance
    reinsurance_premium_ceded = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="Reinsurance Premium Ceded"
    )
    reinsurance_commission_received = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="Reinsurance Commission Received"
    )
    reinsurance_recoveries = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        verbose_name="Reinsurance Recoveries"
    )

    # Metadata
    calculation_date = models.DateTimeField(auto_now_add=True, help_text="When this calculation was performed")
    is_approved = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Whether this calculation has been approved for copying to IFRS4Balances"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_balance_calculations',
        help_text="User who approved this calculation"
    )
    approved_at = models.DateTimeField(null=True, blank=True, help_text="When this calculation was approved")
    notes = models.TextField(
        blank=True,
        help_text="Additional notes about this calculation"
    )

    class Meta:
        db_table = 'ifrs17_balance_calculation_result'
        unique_together = [['valuation_period', 'line_of_business', 'currency']]
        verbose_name = 'Balance Calculation Result'
        verbose_name_plural = 'Balance Calculation Results'
        ordering = ['-calculation_date']

    def __str__(self):
        return f"{self.line_of_business.code} - {self.valuation_period} (Calculated)"

    @property
    def net_written_premium(self):
        """Net written premium = Gross Written Premium - Reinsurance Premium Ceded"""
        return self.gross_written_premium - self.reinsurance_premium_ceded

    def calculate_claims_incurred(self):
        """
        Calculate claims incurred from components.
        Claims incurred = Claims Paid + Change in Reserves
        Change in reserves = (Closing OCR - Opening OCR) + (Closing IBNR - Opening IBNR)
        
        Returns:
            Decimal: Calculated claims incurred
        """
        change_in_ocr = self.outstanding_claims_reserve - self.outstanding_claims_reserve_opening
        change_in_ibnr = self.ibnr_reserve - self.ibnr_reserve_opening
        return self.claims_paid + change_in_ocr + change_in_ibnr

    @property
    def net_commission(self):
        """Net commission = paid - received"""
        return self.commission_paid - self.commission_income

    @property
    def net_claims_reserve(self):
        """Net claims reserve = Outstanding Claims Reserve + IBNR Reserve"""
        return self.outstanding_claims_reserve + self.ibnr_reserve

    @property
    def net_claims_reserve_opening(self):
        """Net claims reserve opening = Outstanding Claims Reserve Opening + IBNR Reserve Opening"""
        return self.outstanding_claims_reserve_opening + self.ibnr_reserve_opening


class IFRS17CalculationConfig(BaseAuditModel):
    """
    Configuration model for IFRS 17 aggregate calculations
    Stores onerous thresholds, risk adjustment settings, and other calculation parameters
    """
    name = models.CharField(
        max_length=200,
        help_text="Name/description of this configuration"
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Only one active configuration should exist at a time"
    )
    effective_date = models.DateField(
        default=date.today,
        help_text="Date from which this configuration becomes effective"
    )
    expiry_date = models.DateField(
        null=True,
        blank=True,
        help_text="Optional expiry date for this configuration"
    )

    # Profitability Thresholds (Combined Ratio thresholds in percentage)
    profitable_threshold = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        default=Decimal('90.0000'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('200'))],
        help_text="Combined ratio below this value is considered Profitable (P)"
    )
    marginal_threshold = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        default=Decimal('95.0000'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('200'))],
        help_text="Combined ratio at or above profitable_threshold but below this value is Marginal (M). Above this is Onerous (L)"
    )

    # Risk Adjustment Settings
    risk_adjustment_method = models.CharField(
        max_length=30,
        choices=[
            ('PERCENTAGE_OF_CLAIMS', 'Percentage of Claims'),
            ('COST_OF_CAPITAL', 'Cost of Capital'),
            ('CONFIDENCE_LEVEL', 'Confidence Level'),
            ('EXPLICIT_AMOUNT', 'Explicit Amount'),
            ('ZICARP', 'ZICARP Risk Margin')
        ],
        default='PERCENTAGE_OF_CLAIMS',
        help_text="Method for calculating Risk Adjustment for LIC"
    )
    risk_adjustment_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('5.00'),
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('50.00'))],
        help_text="Percentage of incurred claims to use for risk adjustment (if percentage method)"
    )
    risk_adjustment_confidence_level = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('75.00'),
        validators=[MinValueValidator(Decimal('50.00')), MaxValueValidator(Decimal('99.99'))],
        help_text="Confidence level percentage for risk adjustment (if confidence level method)"
    )
    cost_of_capital_rate = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal('0.0600'),
        validators=[MinValueValidator(Decimal('0.0001')), MaxValueValidator(Decimal('0.2000'))],
        help_text="Cost of capital rate as decimal (e.g., 0.06 for 6%)"
    )

    # LIC Calculation Settings
    lic_calculation_method = models.CharField(
        max_length=30,
        choices=[
            ('EXPECTED_LOSS_RATIO', 'Expected Loss Ratio'),
            ('CHAIN_LADDER', 'Chain Ladder'),
            ('BORNHUETTER_FERGUSON', 'Bornhuetter-Ferguson'),
            ('CAPE_COD', 'Cape Cod')
        ],
        default='EXPECTED_LOSS_RATIO',
        help_text="Method for calculating the Liability for Incurred Claims (LIC)"
    )

    # IBNR and DAC Percentages
    ibnr_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('5.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
        help_text="IBNR as percentage of Net Written Premium (GWP - Reinsurance Ceded)"
    )
    dac_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('15.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
        help_text="DAC as percentage of Unearned Premium Reserve (UPR)"
    )

    # Additional Calculation Parameters
    apply_discounting = models.BooleanField(
        default=False,
        help_text="Apply discounting to LRC and LIC for contracts with coverage > 12 months"
    )
    discount_rate_source = models.CharField(
        max_length=30,
        choices=[
            ('TREASURY', 'Treasury Yield Curve'),
            ('ISSUER', 'Issuer Specific Curve'),
            ('PORTFOLIO', 'Portfolio Specific Curve'),
            ('FIXED_RATE', 'Fixed Rate')
        ],
        default='TREASURY',
        help_text="Source of discount rates for liability measurement"
    )
    default_discount_rate = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal('0.0500'),
        validators=[MinValueValidator(Decimal('0.0001')), MaxValueValidator(Decimal('0.2000'))],
        help_text="Default discount rate as decimal (e.g., 0.05 for 5%) if fixed rate is used"
    )

    # Notes and metadata
    notes = models.TextField(
        blank=True,
        help_text="Additional notes about this configuration"
    )

    class Meta:
        db_table = 'ifrs17_calculation_config'
        verbose_name = 'IFRS 17 Calculation Configuration'
        verbose_name_plural = 'IFRS 17 Calculation Configurations'
        ordering = ['-effective_date', '-created_at']

    def __str__(self):
        status = "Active" if self.is_active else "Inactive"
        return f"{self.name} ({status}) - Effective: {self.effective_date}"

    @classmethod
    def get_active_config(cls):
        """
        Get the currently active configuration.
        Returns the most recent active configuration, or creates a default one if none exists.
        """
        try:
            config = cls.objects.filter(is_active=True).latest('effective_date', 'created_at')
            return config
        except cls.DoesNotExist:
            # Create a default configuration if none exists
            # Get a system user (first superuser) for created_by
            from accounts.models import User
            system_user = User.objects.filter(is_superuser=True).first()
            if not system_user:
                # If no superuser exists, get the first user or raise an error
                system_user = User.objects.first()
                if not system_user:
                    raise ValueError("No users exist in the system. Please create a user first.")
            
            default_config = cls.objects.create(
                name="Default Configuration",
                is_active=True,
                effective_date=date.today(),
                created_by=system_user,
                updated_by=None
            )
            return default_config

    def save(self, *args, **kwargs):
        """
        Override save to ensure only one active configuration exists at a time
        """
        if self.is_active:
            # Deactivate all other configurations
            IFRS17CalculationConfig.objects.filter(is_active=True).exclude(pk=self.pk).update(is_active=False)
        super().save(*args, **kwargs)


class FinancialRatios(BaseAuditModel):
    """Calculated financial ratios for profitability assessment"""
    ifrs4_balance = models.OneToOneField(
        IFRS4Balances,
        on_delete=models.CASCADE,
        related_name='ratios'
    )

    # Calculated ratios
    loss_ratio = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    commission_ratio = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    expense_ratio = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    combined_ratio = models.DecimalField(max_digits=8, decimal_places=4, default=0)

    # Profitability classification
    PROFITABILITY_CHOICES = [
        ('P', 'Profitable'),
        ('M', 'At Risk (Marginal)'),
        ('L', 'Onerous (Loss-making)')
    ]
    profitability = models.CharField(max_length=1, choices=PROFITABILITY_CHOICES)

    calculated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ifrs17_financial_ratios'
        verbose_name = 'Financial Ratio'
        verbose_name_plural = 'Financial Ratios'

    def calculate_ratios(self, config=None):
        """
        Calculate all financial ratios using the provided configuration or active config
        
        Args:
            config: Optional IFRS17CalculationConfig instance. If not provided, uses active config.
        """
        balance = self.ifrs4_balance

        # Get configuration
        if config is None:
            config = IFRS17CalculationConfig.get_active_config()

        # Avoid division by zero
        nwp = balance.net_written_premium if balance.net_written_premium != 0 else Decimal('0.01')

        # Maximum value for precision 8, scale 4 is 9999.9999
        MAX_RATIO_VALUE = Decimal('9999.9999')
        MIN_RATIO_VALUE = Decimal('-9999.9999')

        # Loss Ratio = (Claims Incurred - Reinsurance Recoveries) / Net Written Premium
        # Note: claims_incurred is now a database field, but can be auto-calculated from Claims Paid + Change in Reserves
        # Reinsurance recoveries reduce the net cost of claims to the insurer
        net_claims_incurred = balance.claims_incurred - balance.reinsurance_recoveries
        loss_ratio_raw = (net_claims_incurred / nwp) * 100
        self.loss_ratio = max(MIN_RATIO_VALUE, min(MAX_RATIO_VALUE, loss_ratio_raw))

        # Commission Ratio = Net Commission / Net Written Premium
        # Note: net_commission is a computed property = Commission Paid - Commission Income
        net_comm = balance.net_commission
        commission_ratio_raw = (net_comm / nwp) * 100
        self.commission_ratio = max(MIN_RATIO_VALUE, min(MAX_RATIO_VALUE, commission_ratio_raw))

        # Expense Ratio = Attributable Expenses / Gross Written Premium
        expense_ratio_raw = (balance.attributable_expenses / balance.gross_written_premium) * 100
        self.expense_ratio = max(MIN_RATIO_VALUE, min(MAX_RATIO_VALUE, expense_ratio_raw))

        # Combined Ratio = Sum of all ratios (also clamp to prevent overflow)
        combined_ratio_raw = self.loss_ratio + self.commission_ratio + self.expense_ratio
        self.combined_ratio = max(MIN_RATIO_VALUE, min(MAX_RATIO_VALUE, combined_ratio_raw))

        # Determine profitability using configuration thresholds
        profitable_threshold = config.profitable_threshold
        marginal_threshold = config.marginal_threshold

        if self.combined_ratio < profitable_threshold:
            self.profitability = 'P'
        elif profitable_threshold <= self.combined_ratio < marginal_threshold:
            self.profitability = 'M'
        else:
            self.profitability = 'L'

        self.save()


class Cohort(BaseAuditModel):
    """Insurance contract cohorts for IFRS 17 measurement"""
    code = models.CharField(max_length=100, unique=True)
    line_of_business = models.ForeignKey(LineOfBusiness, on_delete=models.CASCADE)
    currency = models.ForeignKey(
        'Currency',
        on_delete=models.PROTECT,
        related_name='cohorts',
        null=True,
        blank=True,
        help_text="Currency for this cohort. Each currency has its own cohort."
    )
    inception_period = models.ForeignKey(
        'ValuationPeriod',
        on_delete=models.PROTECT,
        related_name='cohorts',
        null=True,
        blank=True,
        help_text="The valuation period when contracts in this cohort were issued"
    )
    inception_year = models.IntegerField(help_text="Year of inception (derived from inception_period)")
    inception_quarter = models.IntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(4)],
        null=True,
        blank=True,
        help_text="Quarter of inception (calculated from period if needed, nullable for monthly periods)"
    )

    PROFITABILITY_CHOICES = [
        ('P', 'Profitable'),
        ('M', 'At Risk'),
        ('L', 'Onerous')
    ]
    profitability = models.CharField(max_length=1, choices=PROFITABILITY_CHOICES)

    class Meta:
        db_table = 'ifrs17_cohort'
        ordering = ['inception_period', 'line_of_business', 'currency']
        unique_together = [['line_of_business', 'currency', 'inception_period', 'profitability']]

    def __str__(self):
        return self.code

    def save(self, *args, **kwargs):
        """Override save to populate inception_year and inception_quarter from inception_period"""
        if self.inception_period:
            self.inception_year = self.inception_period.year
            # Calculate quarter from period if not set
            if not self.inception_quarter:
                if self.inception_period.quarter:
                    self.inception_quarter = self.inception_period.quarter
                elif self.inception_period.month:
                    # Calculate quarter from month: 1-3=Q1, 4-6=Q2, 7-9=Q3, 10-12=Q4
                    self.inception_quarter = (self.inception_period.month - 1) // 3 + 1
        super().save(*args, **kwargs)

    @classmethod
    def generate_code(cls, lob_code, period, profitability, currency_code=None):
        """Generate cohort code following naming convention using period and currency"""
        period_str = str(period)  # Uses ValuationPeriod.__str__ which handles all period types
        # Replace spaces and special chars for code compatibility
        period_str = period_str.replace(' ', '_').replace('-', '_')
        
        # Include currency code in cohort naming
        if currency_code:
            return f"{lob_code}_{currency_code}_{period_str}_{profitability}"
        else:
            return f"{lob_code}_{period_str}_{profitability}"


class LiabilityForIncurredClaims(BaseAuditModel):
    """LIC - Liability for Incurred Claims"""
    valuation_period = models.ForeignKey(ValuationPeriod, on_delete=models.CASCADE)
    cohort = models.ForeignKey(Cohort, on_delete=models.CASCADE)
    currency = models.ForeignKey(
        'Currency',
        on_delete=models.PROTECT,
        related_name='lic_results',
        null=True,
        blank=True,
        help_text="Currency in which this LIC result is denominated"
    )

    # Gross amounts
    gross_ocr = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Outstanding Claims Reserve"
    )
    gross_ibnr = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Incurred But Not Reported"
    )
    gross_best_estimate = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    gross_risk_adjustment = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    gross_lic_total = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    # Reinsurance amounts
    reinsurance_ocr = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    reinsurance_ibnr = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    reinsurance_best_estimate = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    reinsurance_risk_adjustment = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    reinsurance_lic_total = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    # Net amounts (calculated)
    net_lic_total = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    
    # Consolidated amounts (in base/presentation currency)
    gross_lic_total_consolidated = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Gross LIC Total converted to base/presentation currency"
    )
    net_lic_total_consolidated = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Net LIC Total converted to base/presentation currency"
    )
    exchange_rate_used = models.DecimalField(
        max_digits=15,
        decimal_places=8,
        null=True,
        blank=True,
        help_text="Exchange rate used for consolidation"
    )

    calculated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ifrs17_lic'
        unique_together = [['valuation_period', 'cohort', 'currency']]
        verbose_name = 'Liability for Incurred Claims'
        verbose_name_plural = 'Liabilities for Incurred Claims'

    def calculate_lic(self, ifrs4_balance, config=None):
        """
        Calculate LIC from IFRS 4 balances using the provided configuration or active config
        
        Args:
            ifrs4_balance: IFRS4Balances instance
            config: Optional IFRS17CalculationConfig instance. If not provided, uses active config.
        
        Note: Uses closing balances for OCR and IBNR reserves. The change in reserves
        (opening to closing) is already reflected in the claims_incurred calculation.
        """
        # Get configuration
        if config is None:
            config = IFRS17CalculationConfig.get_active_config()

        # Gross calculations - use closing balances
        self.gross_ocr = ifrs4_balance.outstanding_claims_reserve  # Closing balance
        self.gross_ibnr = ifrs4_balance.ibnr_reserve  # Closing balance
        self.gross_best_estimate = self.gross_ocr + self.gross_ibnr

        # Calculate risk adjustment using configured method
        self.gross_risk_adjustment = self._calculate_risk_adjustment(
            self.gross_best_estimate,
            config,
            ifrs4_balance.line_of_business
        )
        self.gross_lic_total = self.gross_best_estimate + self.gross_risk_adjustment

        # Reinsurance calculations (simplified - could be enhanced)
        # Assume proportional recovery based on reinsurance ceded ratio
        if ifrs4_balance.gross_written_premium > 0:
            ri_ratio = ifrs4_balance.reinsurance_premium_ceded / ifrs4_balance.gross_written_premium
            self.reinsurance_best_estimate = self.gross_best_estimate * ri_ratio
            self.reinsurance_risk_adjustment = self.gross_risk_adjustment * ri_ratio
            self.reinsurance_lic_total = self.reinsurance_best_estimate + self.reinsurance_risk_adjustment

        # Net amount
        self.net_lic_total = self.gross_lic_total - self.reinsurance_lic_total
        
        # Set currency from ifrs4_balance
        self.currency = ifrs4_balance.currency
        
        self.save()
    
    def consolidate(self, to_currency=None, exchange_rate=None):
        """
        Consolidate LIC amounts to base/presentation currency.
        
        Args:
            to_currency: Target currency (defaults to base currency)
            exchange_rate: Optional exchange rate to use (if not provided, will look up)
        """
        if to_currency is None:
            to_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
            if to_currency is None:
                return  # No base currency set
        
        # Same currency, no conversion needed
        if self.currency == to_currency:
            self.gross_lic_total_consolidated = self.gross_lic_total
            self.net_lic_total_consolidated = self.net_lic_total
            self.exchange_rate_used = Decimal('1.00000000')
            self.save()
            return
        
        # Get exchange rate if not provided
        if exchange_rate is None:
            exchange_rate_obj = ExchangeRate.get_rate(
                self.valuation_period,
                self.currency,
                to_currency,
                rate_type='PERIOD_END'
            )
            if exchange_rate_obj:
                exchange_rate = exchange_rate_obj.rate
            else:
                return  # No exchange rate found
        
        # Convert amounts
        self.gross_lic_total_consolidated = self.gross_lic_total * exchange_rate
        self.net_lic_total_consolidated = self.net_lic_total * exchange_rate
        self.exchange_rate_used = exchange_rate
        self.save()
    
    @classmethod
    def consolidate_all_for_period(cls, valuation_period, to_currency=None):
        """
        Consolidate all LIC results for a valuation period.
        
        Args:
            valuation_period: ValuationPeriod instance
            to_currency: Target currency (defaults to base currency)
            
        Returns:
            dict: Summary of consolidation
        """
        if to_currency is None:
            to_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
        
        lic_results = cls.objects.filter(valuation_period=valuation_period)
        consolidated_count = 0
        
        for lic in lic_results:
            lic.consolidate(to_currency=to_currency)
            if lic.exchange_rate_used:
                consolidated_count += 1
        
        return {
            'total_records': lic_results.count(),
            'consolidated_count': consolidated_count,
            'consolidation_currency': to_currency
        }

    def _calculate_risk_adjustment(self, base_amount, config, line_of_business):
        """
        Calculate risk adjustment using the configured method
        
        Args:
            base_amount: Base amount (typically best estimate) to apply risk adjustment to
            config: IFRS17CalculationConfig instance
            line_of_business: LineOfBusiness instance (for ZICARP method)
        
        Returns:
            Decimal: Calculated risk adjustment amount
        """
        method = config.risk_adjustment_method

        if method == 'PERCENTAGE_OF_CLAIMS':
            percentage = config.risk_adjustment_percentage or Decimal('5.00')
            return base_amount * (percentage / Decimal('100'))

        elif method == 'COST_OF_CAPITAL':
            cost_of_capital = config.cost_of_capital_rate or Decimal('0.06')
            return base_amount * cost_of_capital

        elif method == 'CONFIDENCE_LEVEL':
            confidence_level = config.risk_adjustment_confidence_level or Decimal('75.00')
            confidence = confidence_level / Decimal('100')
            return base_amount * (Decimal('1') - confidence)

        elif method == 'ZICARP':
            # Use ZICARP risk margin from Line of Business
            risk_margin_pct = line_of_business.zicarp_risk_margin / Decimal('100')
            return base_amount * risk_margin_pct

        elif method == 'EXPLICIT_AMOUNT':
            # For explicit amount, would need additional field in config
            # For now, default to percentage method
            percentage = config.risk_adjustment_percentage or Decimal('5.00')
            return base_amount * (percentage / Decimal('100'))

        else:
            # Default fallback
            percentage = config.risk_adjustment_percentage or Decimal('5.00')
            return base_amount * (percentage / Decimal('100'))


class LiabilityForRemainingCoverage(BaseAuditModel):
    """LRC - Liability for Remaining Coverage"""
    valuation_period = models.ForeignKey(ValuationPeriod, on_delete=models.CASCADE)
    cohort = models.ForeignKey(Cohort, on_delete=models.CASCADE)
    currency = models.ForeignKey(
        'Currency',
        on_delete=models.PROTECT,
        related_name='lrc_results',
        null=True,
        blank=True,
        help_text="Currency in which this LRC result is denominated"
    )

    # Gross amounts
    gross_upr = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Unearned Premium Reserve"
    )
    gross_dac = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Deferred Acquisition Costs"
    )
    gross_loss_component = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    gross_lrc_total = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    # Reinsurance amounts
    reinsurance_upr = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    reinsurance_lrc_total = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    # Net amounts
    net_lrc_total = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    
    # Consolidated amounts (in base/presentation currency)
    gross_lrc_total_consolidated = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Gross LRC Total converted to base/presentation currency"
    )
    net_lrc_total_consolidated = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Net LRC Total converted to base/presentation currency"
    )
    exchange_rate_used = models.DecimalField(
        max_digits=15,
        decimal_places=8,
        null=True,
        blank=True,
        help_text="Exchange rate used for consolidation"
    )

    calculated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ifrs17_lrc'
        unique_together = [['valuation_period', 'cohort', 'currency']]
        verbose_name = 'Liability for Remaining Coverage'
        verbose_name_plural = 'Liabilities for Remaining Coverage'

    def calculate_lrc(self, ifrs4_balance, financial_ratios):
        """
        Calculate LRC from IFRS 4 balances
        
        Note: Uses closing balances for UPR and DAC. The change in UPR (opening to closing)
        represents the movement during the period and is reflected in the income statement.
        """
        # Gross UPR - use closing balance
        self.gross_upr = ifrs4_balance.unearned_premium_reserve  # Closing balance

        # Use DAC closing balance from IFRS4 balance
        # If DAC is not provided, fall back to acquisition_expenses as a proxy
        if ifrs4_balance.deferred_acquisition_costs > 0:
            self.gross_dac = ifrs4_balance.deferred_acquisition_costs  # Closing balance
        elif ifrs4_balance.gross_written_premium > 0:
            # Fallback: calculate DAC from acquisition expenses if not provided
            # This maintains backward compatibility
            self.gross_dac = ifrs4_balance.acquisition_expenses
        else:
            self.gross_dac = Decimal('0')

        # Calculate loss component if onerous
        if financial_ratios.profitability == 'L':
            # Loss component = shortfall between expected outflows and inflows
            expected_claims = self.gross_upr * (financial_ratios.loss_ratio / 100)
            expected_expenses = self.gross_upr * (financial_ratios.expense_ratio / 100)
            expected_commission = self.gross_upr * (financial_ratios.commission_ratio / 100)
            total_expected_outflows = expected_claims + expected_expenses + expected_commission

            shortfall = total_expected_outflows - self.gross_upr
            self.gross_loss_component = max(shortfall, Decimal('0'))

        # LRC = UPR - DAC + Loss Component
        self.gross_lrc_total = self.gross_upr - self.gross_dac + self.gross_loss_component

        # Reinsurance LRC (simplified)
        if ifrs4_balance.gross_written_premium > 0:
            ri_ratio = ifrs4_balance.reinsurance_premium_ceded / ifrs4_balance.gross_written_premium
            self.reinsurance_upr = self.gross_upr * ri_ratio
            self.reinsurance_lrc_total = self.reinsurance_upr

        # Net amount
        self.net_lrc_total = self.gross_lrc_total - self.reinsurance_lrc_total
        
        # Set currency from ifrs4_balance
        self.currency = ifrs4_balance.currency
        
        self.save()
    
    def consolidate(self, to_currency=None, exchange_rate=None):
        """
        Consolidate LRC amounts to base/presentation currency.
        
        Args:
            to_currency: Target currency (defaults to base currency)
            exchange_rate: Optional exchange rate to use (if not provided, will look up)
        """
        if to_currency is None:
            to_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
            if to_currency is None:
                return  # No base currency set
        
        # Same currency, no conversion needed
        if self.currency == to_currency:
            self.gross_lrc_total_consolidated = self.gross_lrc_total
            self.net_lrc_total_consolidated = self.net_lrc_total
            self.exchange_rate_used = Decimal('1.00000000')
            self.save()
            return
        
        # Get exchange rate if not provided
        if exchange_rate is None:
            exchange_rate_obj = ExchangeRate.get_rate(
                self.valuation_period,
                self.currency,
                to_currency,
                rate_type='PERIOD_END'
            )
            if exchange_rate_obj:
                exchange_rate = exchange_rate_obj.rate
            else:
                return  # No exchange rate found
        
        # Convert amounts
        self.gross_lrc_total_consolidated = self.gross_lrc_total * exchange_rate
        self.net_lrc_total_consolidated = self.net_lrc_total * exchange_rate
        self.exchange_rate_used = exchange_rate
        self.save()
    
    @classmethod
    def consolidate_all_for_period(cls, valuation_period, to_currency=None):
        """
        Consolidate all LRC results for a valuation period.
        
        Args:
            valuation_period: ValuationPeriod instance
            to_currency: Target currency (defaults to base currency)
            
        Returns:
            dict: Summary of consolidation
        """
        if to_currency is None:
            to_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
        
        lrc_results = cls.objects.filter(valuation_period=valuation_period)
        consolidated_count = 0
        
        for lrc in lrc_results:
            lrc.consolidate(to_currency=to_currency)
            if lrc.exchange_rate_used:
                consolidated_count += 1
        
        return {
            'total_records': lrc_results.count(),
            'consolidated_count': consolidated_count,
            'consolidation_currency': to_currency
        }


class IFRS17IncomeStatement(BaseAuditModel):
    """IFRS 17 Insurance Service Result"""
    valuation_period = models.ForeignKey(ValuationPeriod, on_delete=models.CASCADE)
    cohort = models.ForeignKey(Cohort, on_delete=models.CASCADE)
    currency = models.ForeignKey(
        'Currency',
        on_delete=models.PROTECT,
        related_name='income_statements',
        null=True,
        blank=True,
        help_text="Currency in which this income statement is denominated"
    )

    # Insurance revenue
    insurance_revenue = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    # Insurance service expenses
    incurred_claims = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    amortization_of_acquisition_costs = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    other_expenses = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    total_insurance_service_expenses = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    # Reinsurance result
    reinsurance_expenses = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    reinsurance_income = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    net_reinsurance_result = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    # Insurance service result
    insurance_service_result = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    
    # Consolidated amounts (in base/presentation currency)
    insurance_revenue_consolidated = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Insurance Revenue converted to base/presentation currency"
    )
    total_insurance_service_expenses_consolidated = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Total Insurance Service Expenses converted to base/presentation currency"
    )
    insurance_service_result_consolidated = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Insurance Service Result converted to base/presentation currency"
    )
    exchange_rate_used = models.DecimalField(
        max_digits=15,
        decimal_places=8,
        null=True,
        blank=True,
        help_text="Exchange rate used for consolidation"
    )

    calculated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ifrs17_income_statement'
        unique_together = [['valuation_period', 'cohort', 'currency']]
        verbose_name = 'IFRS 17 Income Statement'
        verbose_name_plural = 'IFRS 17 Income Statements'

    # def calculate_income_statement(self, ifrs4_balance, lrc_opening, lrc_closing, lic_opening, lic_closing):
    #     """Calculate IFRS 17 income statement items"""
    #     # Insurance revenue = Premium earned + Release of risk adjustment
    #     # Use UPR from IFRS4Balances since opening LRC may not be available
    #     change_in_upr = ifrs4_balance.unearned_premium_reserve - ifrs4_balance.unearned_premium_reserve_opening
    #     premium_earned = ifrs4_balance.net_written_premium - change_in_upr
    #     self.insurance_revenue = premium_earned

    #     # Insurance service expenses
    #     # Use claims_incurred field from IFRS4Balances (can be manually entered or auto-calculated)
    #     # If not set or zero, auto-calculate it from components
    #     if ifrs4_balance.claims_incurred is None or ifrs4_balance.claims_incurred == 0:
    #         ifrs4_balance.auto_calculate_claims_incurred(save=False)
    #     self.incurred_claims = ifrs4_balance.claims_incurred
    #     self.amortization_of_acquisition_costs = ifrs4_balance.acquisition_expenses
    #     self.other_expenses = ifrs4_balance.attributable_expenses
    #     self.total_insurance_service_expenses = (
    #             self.incurred_claims +
    #             self.amortization_of_acquisition_costs +
    #             self.other_expenses
    #     )

    #     # Reinsurance
    #     self.reinsurance_expenses = ifrs4_balance.reinsurance_premium_ceded
    #     self.reinsurance_income = ifrs4_balance.reinsurance_recoveries
    #     self.net_reinsurance_result = self.reinsurance_income - self.reinsurance_expenses

    #     # Insurance service result
    #     self.insurance_service_result = (
    #             self.insurance_revenue -
    #             self.total_insurance_service_expenses +
    #             self.net_reinsurance_result
    #     )
        
    #     # Set currency from ifrs4_balance
    #     self.currency = ifrs4_balance.currency

    #     self.save()
    def calculate_income_statement(self, ifrs4_balance, lrc_opening, lrc_closing, lic_opening, lic_closing):
        """Calculate IFRS 17 income statement items"""
        
        # 1. Insurance Revenue (Gross Earned Premium)
        # Premium Earned = GWP + Opening UPR - Closing UPR
        change_in_upr = (ifrs4_balance.unearned_premium_reserve - 
                        ifrs4_balance.unearned_premium_reserve_opening)
        premium_earned = ifrs4_balance.gross_written_premium - change_in_upr
        self.insurance_revenue = premium_earned
        
        # 2. Incurred Claims
        if ifrs4_balance.claims_incurred is None or ifrs4_balance.claims_incurred == 0:
            ifrs4_balance.auto_calculate_claims_incurred(save=False)
        self.incurred_claims = ifrs4_balance.claims_incurred
        
        # 3. Amortization of Acquisition Costs (DAC amortization + commission amortization)
        # DAC Movement = Opening + Additions - Closing
        # Amortization = Additions - Increase in DAC
        change_in_dac = (ifrs4_balance.deferred_acquisition_costs - 
                        ifrs4_balance.deferred_acquisition_costs_opening)
        
        # Total acquisition costs incurred in period
        total_acquisition_costs_incurred = (ifrs4_balance.acquisition_expenses + 
                                        ifrs4_balance.commission_paid)
        
        # Amount amortized = Costs incurred - Increase in DAC asset
        self.amortization_of_acquisition_costs = total_acquisition_costs_incurred - change_in_dac
        
        # 4. Other Expenses (attributable expenses)
        self.other_expenses = ifrs4_balance.attributable_expenses
        
        # 5. Total Insurance Service Expenses
        self.total_insurance_service_expenses = (
            self.incurred_claims +
            self.amortization_of_acquisition_costs +
            self.other_expenses
        )
        
        # 6. Reinsurance (simplified - may need adjustment for earned vs written)
        # For more accuracy, should consider change in reinsurance UPR
        self.reinsurance_expenses = ifrs4_balance.reinsurance_premium_ceded
        self.reinsurance_income = ifrs4_balance.reinsurance_recoveries + ifrs4_balance.reinsurance_commission_received
        self.net_reinsurance_result = self.reinsurance_income - self.reinsurance_expenses
        
        # 7. Insurance Service Result
        self.insurance_service_result = (
            self.insurance_revenue -
            self.total_insurance_service_expenses +
            self.net_reinsurance_result
        )
        
        # Set currency from ifrs4_balance
        self.currency = ifrs4_balance.currency
        
        self.save()
    def consolidate(self, to_currency=None, exchange_rate=None):
        """
        Consolidate Income Statement amounts to base/presentation currency.
        
        Args:
            to_currency: Target currency (defaults to base currency)
            exchange_rate: Optional exchange rate to use (if not provided, will look up)
        """
        if to_currency is None:
            to_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
            if to_currency is None:
                return  # No base currency set
        
        # Same currency, no conversion needed
        if self.currency == to_currency:
            self.insurance_revenue_consolidated = self.insurance_revenue
            self.total_insurance_service_expenses_consolidated = self.total_insurance_service_expenses
            self.insurance_service_result_consolidated = self.insurance_service_result
            self.exchange_rate_used = Decimal('1.00000000')
            self.save()
            return
        
        # Get exchange rate if not provided
        if exchange_rate is None:
            exchange_rate_obj = ExchangeRate.get_rate(
                self.valuation_period,
                self.currency,
                to_currency,
                rate_type='PERIOD_END'
            )
            if exchange_rate_obj:
                exchange_rate = exchange_rate_obj.rate
            else:
                return  # No exchange rate found
        
        # Convert amounts
        self.insurance_revenue_consolidated = self.insurance_revenue * exchange_rate
        self.total_insurance_service_expenses_consolidated = self.total_insurance_service_expenses * exchange_rate
        self.insurance_service_result_consolidated = self.insurance_service_result * exchange_rate
        self.exchange_rate_used = exchange_rate
        self.save()
    
    @classmethod
    def consolidate_all_for_period(cls, valuation_period, to_currency=None):
        """
        Consolidate all Income Statement results for a valuation period.
        
        Args:
            valuation_period: ValuationPeriod instance
            to_currency: Target currency (defaults to base currency)
            
        Returns:
            dict: Summary of consolidation
        """
        if to_currency is None:
            to_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
        
        income_statements = cls.objects.filter(valuation_period=valuation_period)
        consolidated_count = 0
        
        for income in income_statements:
            income.consolidate(to_currency=to_currency)
            if income.exchange_rate_used:
                consolidated_count += 1
        
        return {
            'total_records': income_statements.count(),
            'consolidated_count': consolidated_count,
            'consolidation_currency': to_currency
        }


class StagingImportSession(BaseAuditModel):
    """Track staging data import operations from Import Center"""
    
    STATUS_CHOICES = [
        ('SUCCESS', 'Completed Successfully'),
        ('WARNING', 'Completed with Warnings'),
        ('FAILED', 'Failed'),
        ('IN_PROGRESS', 'In Progress'),
        ('PREVIEW', 'Preview Only'),
    ]
    
    RESOURCE_TYPE_CHOICES = [
        ('line_of_business', 'Line of Business'),
        ('valuation_period', 'Valuation Period'),
        ('ifrs4_balances', 'IFRS4 Balances'),
        ('financial_ratios', 'Financial Ratios'),
        ('cohort', 'Cohort'),
        ('lic', 'Liability for Incurred Claims (LIC)'),
        ('lrc', 'Liability for Remaining Coverage (LRC)'),
        ('income_statement', 'IFRS17 Income Statement'),
    ]
    
    # Session identification
    session_type = models.CharField(
        max_length=20,
        choices=[
            ('PREVIEW', 'Preview'),
            ('COMMIT', 'Commit'),
        ],
        default='COMMIT'
    )
    resource_type = models.CharField(max_length=50, choices=RESOURCE_TYPE_CHOICES)
    file_name = models.CharField(max_length=255)
    file_size = models.PositiveIntegerField(help_text="File size in bytes")
    
    # Import results
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='IN_PROGRESS')
    total_rows = models.PositiveIntegerField(default=0)
    imported_count = models.PositiveIntegerField(default=0)
    created_count = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    
    # Error details
    error_message = models.TextField(blank=True)
    error_details = models.JSONField(default=list, blank=True, help_text="Detailed error information by row")
    
    # Execution time
    start_time = models.DateTimeField(auto_now_add=True)
    end_time = models.DateTimeField(null=True, blank=True)
    
    # Additional metadata
    preview_data = models.JSONField(
        default=dict, 
        blank=True, 
        help_text="Preview data snapshot (for preview sessions)"
    )
    
    class Meta:
        db_table = 'ifrs17_staging_import_session'
        ordering = ['-start_time']
        verbose_name = 'Staging Import Session'
        verbose_name_plural = 'Staging Import Sessions'
        indexes = [
            models.Index(fields=['-start_time']),
            models.Index(fields=['resource_type', 'status']),
            models.Index(fields=['created_by', '-start_time']),
        ]
    
    def __str__(self):
        return f"{self.get_resource_type_display()} - {self.file_name} ({self.get_status_display()})"
    
    @property
    def duration_seconds(self):
        """Calculate duration between start_time and end_time"""
        if self.end_time and self.start_time:
            delta = self.end_time - self.start_time
            return int(delta.total_seconds())
        return None
    
    @property
    def duration_display(self):
        """Human-readable duration"""
        seconds = self.duration_seconds
        if seconds is None:
            return "N/A"
        if seconds < 60:
            return f"{seconds}s"
        elif seconds < 3600:
            return f"{seconds // 60}m {seconds % 60}s"
        else:
            hours = seconds // 3600
            minutes = (seconds % 3600) // 60
            return f"{hours}h {minutes}m"
    
    @property
    def success_rate(self):
        """Calculate success rate percentage"""
        if self.total_rows == 0:
            return 0
        successful = self.created_count + self.updated_count
        return round((successful / self.total_rows) * 100, 2)
    
    @property
    def is_completed(self):
        """Check if import session is completed"""
        return self.status in ['SUCCESS', 'WARNING', 'FAILED']
    
    @property
    def is_successful(self):
        """Check if import session was successful"""
        return self.status == 'SUCCESS'
    
    @property
    def has_errors(self):
        """Check if import session has errors"""
        return self.error_count > 0 or bool(self.error_message)
    
    def get_resource_display_name(self):
        """Get display name for resource type"""
        return dict(self.RESOURCE_TYPE_CHOICES).get(self.resource_type, self.resource_type)


class Currency(BaseAuditModel):
    """
    Currency master data for multi-currency IFRS 17 operations.
    Stores currency information used for exchange rate conversions and multi-currency reporting.
    """
    # Override BaseAuditModel fields to avoid conflicts with core.Currency
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='staging_currency_created'
    )
    updated_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='staging_currency_updated',
        null=True,
        blank=True
    )
    
    code = models.CharField(
        max_length=3,
        unique=True,
        help_text="ISO 4217 currency code (e.g., USD, EUR, GBP, JPY)"
    )
    name = models.CharField(
        max_length=100,
        help_text="Full name of the currency (e.g., US Dollar, Euro, British Pound)"
    )
    symbol = models.CharField(
        max_length=10,
        help_text="Currency symbol (e.g., $, €, £, ¥)"
    )
    numeric_code = models.CharField(
        max_length=3,
        blank=True,
        help_text="ISO 4217 numeric code (e.g., 840 for USD, 978 for EUR)"
    )
    decimal_places = models.PositiveSmallIntegerField(
        default=2,
        validators=[MinValueValidator(0), MaxValueValidator(8)],
        help_text="Number of decimal places used for this currency (e.g., 2 for USD, 0 for JPY)"
    )
    
    # Currency classification
    is_base_currency = models.BooleanField(
        default=False,
        help_text="Whether this is the base/functional currency for the company"
    )
    is_presentation_currency = models.BooleanField(
        default=False,
        help_text="Whether this is the presentation currency for financial reporting"
    )
    
    # Additional metadata
    country = models.CharField(
        max_length=100,
        blank=True,
        help_text="Primary country or region where this currency is used"
    )
    description = models.TextField(
        blank=True,
        help_text="Additional description or notes about this currency"
    )
    
    class Meta:
        db_table = 'ifrs17_staging_currency'
        verbose_name = 'Currency'
        verbose_name_plural = 'Currencies'
        ordering = ['code']
        indexes = [
            models.Index(fields=['code']),
            models.Index(fields=['is_base_currency']),
            models.Index(fields=['is_presentation_currency']),
        ]
    
    def __str__(self):
        return f"{self.name} ({self.code})"
    
    def clean(self):
        """
        Validate that only one base currency and one presentation currency can exist.
        This validation ensures data integrity, but the save() method will automatically
        unset other currencies when setting this one, allowing users to switch currencies.
        """
        from django.core.exceptions import ValidationError
        
        # Note: We don't raise errors here because save() will automatically unset others
        # This allows users to switch base/presentation currencies seamlessly
        # The validation here is mainly for documentation and potential future constraints
        
        # Check for base currency uniqueness (informational only - save() handles it)
        if self.is_base_currency:
            existing_base = Currency.objects.filter(is_base_currency=True).exclude(pk=self.pk)
            if existing_base.exists():
                # Log a warning but don't block - save() will unset the other currency
                import logging
                logger = logging.getLogger(__name__)
                existing_currency = existing_base.first()
                logger.info(
                    f'Setting {self.code} as base currency. '
                    f'Previous base currency ({existing_currency.code}) will be automatically unset.'
                )
        
        # Check for presentation currency uniqueness (informational only - save() handles it)
        if self.is_presentation_currency:
            existing_presentation = Currency.objects.filter(is_presentation_currency=True).exclude(pk=self.pk)
            if existing_presentation.exists():
                # Log a warning but don't block - save() will unset the other currency
                import logging
                logger = logging.getLogger(__name__)
                existing_currency = existing_presentation.first()
                logger.info(
                    f'Setting {self.code} as presentation currency. '
                    f'Previous presentation currency ({existing_currency.code}) will be automatically unset.'
                )
    
    def save(self, *args, **kwargs):
        """
        Override save to automatically unset other currencies when setting this one as base/presentation.
        This ensures only one base currency and one presentation currency exist at any time.
        """
        # If setting this currency as base currency, unset others first
        if self.is_base_currency:
            Currency.objects.filter(is_base_currency=True).exclude(pk=self.pk).update(is_base_currency=False)
        
        # If setting this currency as presentation currency, unset others first
        if self.is_presentation_currency:
            Currency.objects.filter(is_presentation_currency=True).exclude(pk=self.pk).update(is_presentation_currency=False)
        
        # Call clean before saving (for any other validations)
        self.full_clean()
        super().save(*args, **kwargs)
    
    @classmethod
    def get_base_currency(cls):
        """Get the base/functional currency"""
        return cls.objects.filter(is_base_currency=True).first()
    
    @classmethod
    def get_presentation_currency(cls):
        """Get the presentation currency"""
        return cls.objects.filter(is_presentation_currency=True).first()
    
    def format_amount(self, amount):
        """
        Format an amount according to this currency's decimal places.
        
        Args:
            amount: Decimal amount to format
            
        Returns:
            str: Formatted amount string
        """
        from decimal import Decimal
        return f"{amount:.{self.decimal_places}f}"


class ExchangeRate(BaseAuditModel):
    """
    Exchange rates for multi-currency IFRS 17 calculations.
    Stores exchange rates used for converting foreign currency balances to functional/presentation currency.
    """
    # Override BaseAuditModel fields to avoid conflicts with assumptions.ExchangeRate
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='staging_exchangerate_created'
    )
    updated_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='staging_exchangerate_updated',
        null=True,
        blank=True
    )
    
    valuation_period = models.ForeignKey(
        ValuationPeriod,
        on_delete=models.CASCADE,
        related_name='exchange_rates',
        help_text="The valuation period for which this exchange rate is applicable"
    )
    
    from_currency = models.ForeignKey(
        Currency,
        on_delete=models.PROTECT,
        related_name='exchange_rates_from',
        help_text="Source currency (currency to convert from)"
    )
    
    to_currency = models.ForeignKey(
        Currency,
        on_delete=models.PROTECT,
        related_name='exchange_rates_to',
        help_text="Target currency (currency to convert to, typically functional or presentation currency)"
    )
    
    rate = models.DecimalField(
        max_digits=15,
        decimal_places=8,
        validators=[MinValueValidator(Decimal('0.00000001'))],
        help_text="Exchange rate: 1 unit of from_currency = rate units of to_currency"
    )
    
    effective_date = models.DateField(
        help_text="Date from which this exchange rate is effective. Typically the period end date or reporting date."
    )
    
    RATE_TYPE_CHOICES = [
        ('SPOT', 'Spot Rate'),
        ('AVERAGE', 'Average Rate'),
        ('PERIOD_END', 'Period End Rate'),
        ('HISTORICAL', 'Historical Rate'),
        ('FORWARD', 'Forward Rate'),
    ]
    
    rate_type = models.CharField(
        max_length=20,
        choices=RATE_TYPE_CHOICES,
        default='PERIOD_END',
        help_text="Type of exchange rate. Period End is typically used for IFRS 17 reporting."
    )
    
    data_source = models.CharField(
        max_length=200,
        blank=True,
        help_text="Source of the exchange rate data (e.g., 'Central Bank', 'Bloomberg', 'Manual Entry', 'API')"
    )
    
    notes = models.TextField(
        blank=True,
        help_text="Additional notes or comments about this exchange rate"
    )
    
    class Meta:
        db_table = 'ifrs17_staging_exchange_rate'
        unique_together = [
            ['valuation_period', 'from_currency', 'to_currency', 'rate_type', 'effective_date']
        ]
        indexes = [
            models.Index(fields=['valuation_period', 'from_currency', 'to_currency']),
            models.Index(fields=['effective_date']),
            models.Index(fields=['rate_type']),
        ]
        verbose_name = 'Exchange Rate'
        verbose_name_plural = 'Exchange Rates'
        ordering = ['-effective_date', 'from_currency', 'to_currency']
    
    def __str__(self):
        return f"{self.from_currency.code}/{self.to_currency.code} - {self.rate} - {self.effective_date}"
    
    def convert_amount(self, amount):
        """
        Convert an amount from from_currency to to_currency using this exchange rate.
        
        Args:
            amount: Decimal amount in from_currency
            
        Returns:
            Decimal: Converted amount in to_currency
        """
        return amount * self.rate
    
    @classmethod
    def get_rate(cls, valuation_period, from_currency, to_currency, rate_type='PERIOD_END', effective_date=None):
        """
        Get exchange rate for a given currency pair and period.
        If direct rate doesn't exist, tries to use inverse rate (1 / rate).
        
        Args:
            valuation_period: ValuationPeriod instance
            from_currency: Currency instance or code
            to_currency: Currency instance or code
            rate_type: Type of rate to retrieve (default: PERIOD_END)
            effective_date: Optional date to use (defaults to period end date)
            
        Returns:
            ExchangeRate instance or None if not found
        """
        # Handle currency codes
        if isinstance(from_currency, str):
            from_currency = Currency.objects.get(code=from_currency)
        if isinstance(to_currency, str):
            to_currency = Currency.objects.get(code=to_currency)
        
        # Same currency, return rate of 1
        if from_currency == to_currency:
            # Create a temporary ExchangeRate-like object with rate 1
            # Use a simple object that mimics ExchangeRate structure
            temp_rate = SimpleNamespace()
            temp_rate.rate = Decimal('1.00000000')
            temp_rate.from_currency = from_currency
            temp_rate.to_currency = to_currency
            temp_rate.rate_type = rate_type
            temp_rate.effective_date = effective_date or valuation_period.period_end
            temp_rate.valuation_period = valuation_period
            return temp_rate
        
        # Use period end date if not specified
        if effective_date is None:
            effective_date = valuation_period.period_end
        
        # Try to get direct rate
        try:
            return cls.objects.get(
                valuation_period=valuation_period,
                from_currency=from_currency,
                to_currency=to_currency,
                rate_type=rate_type,
                effective_date=effective_date
            )
        except cls.DoesNotExist:
            # Try to find the most recent direct rate for this period
            direct_rate = cls.objects.filter(
                valuation_period=valuation_period,
                from_currency=from_currency,
                to_currency=to_currency,
                rate_type=rate_type,
                effective_date__lte=effective_date
            ).order_by('-effective_date').first()
            
            if direct_rate:
                return direct_rate
        
        # If direct rate not found, try inverse rate (to_currency to from_currency)
        try:
            inverse_rate_obj = cls.objects.get(
                valuation_period=valuation_period,
                from_currency=to_currency,
                to_currency=from_currency,
                rate_type=rate_type,
                effective_date=effective_date
            )
            # Calculate inverse rate: if EUR/USD = 1.1, then USD/EUR = 1/1.1
            inverse_rate = Decimal('1') / inverse_rate_obj.rate
            
            # Create a temporary ExchangeRate-like object with inverse rate
            inverse_rate_wrapper = SimpleNamespace()
            inverse_rate_wrapper.rate = inverse_rate
            inverse_rate_wrapper.from_currency = from_currency
            inverse_rate_wrapper.to_currency = to_currency
            inverse_rate_wrapper.rate_type = inverse_rate_obj.rate_type
            inverse_rate_wrapper.effective_date = inverse_rate_obj.effective_date
            inverse_rate_wrapper.valuation_period = inverse_rate_obj.valuation_period
            inverse_rate_wrapper._is_inverse = True
            inverse_rate_wrapper._original_rate = inverse_rate_obj.rate
            
            return inverse_rate_wrapper
        except cls.DoesNotExist:
            # Try to find the most recent inverse rate
            inverse_rate_obj = cls.objects.filter(
                valuation_period=valuation_period,
                from_currency=to_currency,
                to_currency=from_currency,
                rate_type=rate_type,
                effective_date__lte=effective_date
            ).order_by('-effective_date').first()
            
            if inverse_rate_obj:
                # Calculate inverse rate
                inverse_rate = Decimal('1') / inverse_rate_obj.rate
                
                # Create a temporary ExchangeRate-like object with inverse rate
                inverse_rate_wrapper = SimpleNamespace()
                inverse_rate_wrapper.rate = inverse_rate
                inverse_rate_wrapper.from_currency = from_currency
                inverse_rate_wrapper.to_currency = to_currency
                inverse_rate_wrapper.rate_type = inverse_rate_obj.rate_type
                inverse_rate_wrapper.effective_date = inverse_rate_obj.effective_date
                inverse_rate_wrapper.valuation_period = inverse_rate_obj.valuation_period
                inverse_rate_wrapper._is_inverse = True
                inverse_rate_wrapper._original_rate = inverse_rate_obj.rate
                
                return inverse_rate_wrapper
        
        # No rate found (neither direct nor inverse)
        return None
    
    @classmethod
    def convert(cls, amount, valuation_period, from_currency, to_currency, rate_type='PERIOD_END', effective_date=None):
        """
        Convert an amount using the appropriate exchange rate.
        
        Args:
            amount: Decimal amount in from_currency
            valuation_period: ValuationPeriod instance
            from_currency: Currency instance or code
            to_currency: Currency instance or code
            rate_type: Type of rate to use
            effective_date: Optional date to use
            
        Returns:
            Decimal: Converted amount in to_currency, or original amount if currencies are the same or rate not found
        """
        # Handle currency codes
        if isinstance(from_currency, str):
            from_currency = Currency.objects.get(code=from_currency)
        if isinstance(to_currency, str):
            to_currency = Currency.objects.get(code=to_currency)
        
        # Same currency, no conversion needed
        if from_currency == to_currency:
            return amount
        
        # Get exchange rate
        exchange_rate = cls.get_rate(valuation_period, from_currency, to_currency, rate_type, effective_date)
        
        if exchange_rate:
            return exchange_rate.convert_amount(amount)
        
        # If rate not found, return original amount (could raise exception instead)
        return amount


# ============================================================================
# RAW DATA MODELS - For importing data from external admin systems
# ============================================================================

class RawDataImport(BaseAuditModel):
    """
    Tracks raw data imports from external admin systems
    """
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('IMPORTING', 'Importing'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed'),
    ]
    
    import_date = models.DateTimeField(auto_now_add=True)
    source_system = models.CharField(
        max_length=100,
        default='ADMIN',
        help_text="Source system name (e.g., ADMIN, CORE_SYSTEM)"
    )
    file_name = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    total_records = models.PositiveIntegerField(default=0)
    imported_records = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    valuation_period = models.ForeignKey(
        'ValuationPeriod',
        on_delete=models.PROTECT,
        related_name='raw_data_imports',
        help_text="Valuation period associated with this import"
    )
    
    class Meta:
        db_table = 'ifrs17_raw_data_import'
        ordering = ['-import_date']
        verbose_name = 'Raw Data Import'
        verbose_name_plural = 'Raw Data Imports'
    
    def __str__(self):
        return f"{self.source_system} - {self.import_date.strftime('%Y-%m-%d %H:%M')}"


class RawContract(BaseAuditModel):
    """
    Raw contract data imported from admin system
    Stores data as-is without validation to handle inconsistencies
    """
    raw_import = models.ForeignKey(
        RawDataImport,
        on_delete=models.CASCADE,
        related_name='raw_contracts',
        null=True,
        blank=True
    )
    
    # Raw fields - accept data as-is
    contract_number = models.CharField(max_length=100, blank=True, db_index=True, help_text="Contract/Policy number. Some contracts may not have this.")
    line_of_business_code = models.CharField(max_length=50, blank=True)
    line_of_business_name = models.CharField(max_length=200, blank=True)
    
    # Dates
    inception_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    issue_date = models.DateField(null=True, blank=True)
    
    # Premium amounts - accept any value
    premium_amount = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    
    # Commission - accept any value
    commission_paid = models.DecimalField(
        max_digits=20, 
        decimal_places=2, 
        null=True, 
        blank=True,
        help_text="Commission paid to agents/brokers for this contract"
    )
    
    # Reinsurance fields
    reinsurance_premium_ceded = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Reinsurance premium ceded for this contract"
    )
    reinsurance_commission_received = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Reinsurance commission received for this contract"
    )
    
    # Currency
    currency_code = models.CharField(max_length=10, blank=True)
    
    # Raw JSON to store any additional fields
    raw_data = models.JSONField(default=dict, blank=True, help_text="Store any additional raw fields as JSON")
    
    # Metadata
    import_date = models.DateTimeField(auto_now_add=True)
    is_processed = models.BooleanField(default=False, db_index=True)
    processed_date = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        db_table = 'ifrs17_raw_contract'
        indexes = [
            models.Index(fields=['contract_number']),
            models.Index(fields=['line_of_business_code', 'is_processed']),
            models.Index(fields=['inception_date', 'expiry_date']),
        ]
        verbose_name = 'Raw Contract'
        verbose_name_plural = 'Raw Contracts'
    
    def __str__(self):
        contract_id = self.contract_number or "NO_CONTRACT"
        return f"{contract_id} - {self.line_of_business_code}"
    
    @property
    def status(self):
        """
        Computed property: Contract status based on dates
        Returns: 'ACTIVE', 'EXPIRED', 'PENDING', or 'UNKNOWN'
        """
        from datetime import date
        today = date.today()
        
        if not self.inception_date or not self.expiry_date:
            return 'UNKNOWN'
        
        if today < self.inception_date:
            return 'PENDING'
        elif today > self.expiry_date:
            return 'EXPIRED'
        else:
            return 'ACTIVE'
    
    @property
    def earned_premium(self):
        """
        Computed property: Earned premium = Premium Amount - Unearned Premium
        Returns: Decimal
        """
        from decimal import Decimal
        if self.premium_amount and self.unearned_premium:
            return self.premium_amount - self.unearned_premium
        return Decimal('0')


class RawClaim(BaseAuditModel):
    """
    Raw claim data imported from admin system
    Stores data as-is without validation to handle inconsistencies
    """
    raw_import = models.ForeignKey(
        RawDataImport,
        on_delete=models.CASCADE,
        related_name='raw_claims',
        null=True,
        blank=True
    )
    
    # Raw fields - accept data as-is
    claim_number = models.CharField(max_length=100, db_index=True)
    contract_number = models.CharField(max_length=100, blank=True, db_index=True, help_text="Contract/Policy number. Some claims may not link to a contract.")
    line_of_business_code = models.CharField(max_length=50, blank=True)
    line_of_business_name = models.CharField(max_length=200, blank=True)
    
    # Dates
    claim_date = models.DateField(null=True, blank=True)
    reported_date = models.DateField(null=True, blank=True)
    paid_date = models.DateField(null=True, blank=True)
    settlement_date = models.DateField(null=True, blank=True)
    
    # Amounts - accept any value
    claim_amount = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    paid_amount = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    reserved_amount = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    
    # Currency
    currency_code = models.CharField(max_length=10, blank=True)
    
    # Raw JSON to store any additional fields
    raw_data = models.JSONField(default=dict, blank=True, help_text="Store any additional raw fields as JSON")
    
    # Metadata
    import_date = models.DateTimeField(auto_now_add=True)
    is_processed = models.BooleanField(default=False, db_index=True)
    processed_date = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        db_table = 'ifrs17_raw_claim'
        indexes = [
            models.Index(fields=['claim_number']),
            models.Index(fields=['contract_number']),
            models.Index(fields=['line_of_business_code', 'is_processed']),
            models.Index(fields=['paid_date', 'claim_date']),
        ]
        verbose_name = 'Raw Claim'
        verbose_name_plural = 'Raw Claims'
    
    def __str__(self):
        return f"{self.claim_number} - {self.line_of_business_code}"
    
    @property
    def status(self):
        """
        Computed property: Claim status based on dates and amounts
        Returns: 'OPEN', 'CLOSED', 'SETTLED', 'PARTIALLY_PAID', or 'UNKNOWN'
        """
        from decimal import Decimal
        
        if not self.claim_amount:
            return 'UNKNOWN'
        
        # Check if fully paid
        if self.paid_amount and self.claim_amount:
            if self.paid_amount >= self.claim_amount:
                if self.settlement_date:
                    return 'SETTLED'
                return 'CLOSED'
            elif self.paid_amount > Decimal('0'):
                return 'PARTIALLY_PAID'
        
        # Check if settlement date exists
        if self.settlement_date:
            return 'SETTLED'
        
        # Check if paid date exists
        if self.paid_date:
            return 'CLOSED'
        
        # Default to open if claim exists but not paid
        return 'OPEN'
    
    @property
    def outstanding_amount(self):
        """
        Computed property: Outstanding amount = Claim Amount - Paid Amount
        Returns: Decimal
        """
        from decimal import Decimal
        if self.claim_amount and self.paid_amount:
            outstanding = self.claim_amount - self.paid_amount
            return max(outstanding, Decimal('0'))
        elif self.claim_amount:
            return self.claim_amount
        return Decimal('0')


class RawPremium(BaseAuditModel):
    """
    Raw premium data imported from admin system
    Stores data as-is without validation to handle inconsistencies
    """
    raw_import = models.ForeignKey(
        RawDataImport,
        on_delete=models.CASCADE,
        related_name='raw_premiums',
        null=True,
        blank=True
    )
    
    # Raw fields - accept data as-is
    premium_id = models.CharField(max_length=100, db_index=True)
    contract_number = models.CharField(max_length=100, blank=True, db_index=True, help_text="Contract/Policy number. Some premiums may not link to a contract.")
    line_of_business_code = models.CharField(max_length=50, blank=True)
    line_of_business_name = models.CharField(max_length=200, blank=True)
    
    # Dates
    premium_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    received_date = models.DateField(null=True, blank=True)
    
    # Amounts - accept any value
    premium_amount = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    written_premium = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    unearned_premium = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    
    # Currency
    currency_code = models.CharField(max_length=10, blank=True)
    
    # Raw JSON to store any additional fields
    raw_data = models.JSONField(default=dict, blank=True, help_text="Store any additional raw fields as JSON")
    
    # Metadata
    import_date = models.DateTimeField(auto_now_add=True)
    is_processed = models.BooleanField(default=False, db_index=True)
    processed_date = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        db_table = 'ifrs17_raw_premium'
        indexes = [
            models.Index(fields=['premium_id']),
            models.Index(fields=['contract_number']),
            models.Index(fields=['line_of_business_code', 'is_processed']),
            models.Index(fields=['premium_date']),
        ]
        verbose_name = 'Raw Premium'
        verbose_name_plural = 'Raw Premiums'
    
    def __str__(self):
        return f"{self.premium_id} - {self.line_of_business_code}"
    
    @property
    def status(self):
        """
        Computed property: Premium status based on dates
        Returns: 'PAID', 'OUTSTANDING', 'OVERDUE', or 'UNKNOWN'
        """
        from datetime import date
        today = date.today()
        
        if self.received_date:
            return 'PAID'
        
        if self.due_date:
            if today > self.due_date:
                return 'OVERDUE'
            else:
                return 'OUTSTANDING'
        
        if self.premium_date:
            # If premium date exists but no received date, assume outstanding
            return 'OUTSTANDING'
        
        return 'UNKNOWN'
    
    @property
    def earned_premium(self):
        """
        Computed property: Earned premium = Premium Amount - Unearned Premium
        Returns: Decimal
        """
        from decimal import Decimal
        if self.premium_amount and self.unearned_premium:
            return self.premium_amount - self.unearned_premium
        return Decimal('0')