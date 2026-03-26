from decimal import Decimal

from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.contrib.auth import get_user_model

from core.models import Country, Currency
from ifrs17_multitenant.base_model import BaseAuditModel
from insurance_contracts.models import ProductType

User = get_user_model()

class MortalityTable(BaseAuditModel):
    """Mortality assumption tables"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    # Table characteristics
    table_type = models.CharField(
        max_length=20,
        choices=[
            ('LIFE', 'Life Insurance'),
            ('ANNUITY', 'Annuity'),
            ('DISABILITY', 'Disability'),
            ('CRITICAL_ILLNESS', 'Critical Illness')
        ]
    )
    gender = models.CharField(
        max_length=10,
        choices=[('MALE', 'Male'), ('FEMALE', 'Female'), ('UNISEX', 'Unisex')]
    )
    smoking_status = models.CharField(
        max_length=15,
        choices=[('SMOKER', 'Smoker'), ('NON_SMOKER', 'Non-Smoker'), ('AGGREGATE', 'Aggregate')],
        default='AGGREGATE'
    )

    # Validity and source
    effective_date = models.DateField(db_index=True)
    expiry_date = models.DateField(null=True, blank=True)
    country = models.ForeignKey(Country, on_delete=models.PROTECT)
    source_organization = models.CharField(max_length=200, blank=True)
    publication_year = models.PositiveIntegerField(null=True, blank=True)

    # Table specifications
    minimum_age = models.PositiveSmallIntegerField(default=0)
    maximum_age = models.PositiveSmallIntegerField(default=120)
    base_year = models.PositiveIntegerField(help_text="Base year for mortality improvements")
    improvement_scale = models.CharField(max_length=50, blank=True, help_text="Mortality improvement scale")

    class Meta:
        db_table = 'ifrs17_mortality_table'
        indexes = [
            models.Index(fields=['effective_date', 'country']),
            models.Index(fields=['table_type', 'gender', 'smoking_status'])
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"


class ReinsuranceAssumption(BaseAuditModel):
    """
    Reinsurance-specific assumptions for IFRS 17 calculations
    """

    REINSURANCE_TYPE_CHOICES = [
        ('QUOTA_SHARE', 'Quota Share'),
        ('SURPLUS', 'Surplus'),
        ('EXCESS_OF_LOSS', 'Excess of Loss'),
        ('STOP_LOSS', 'Stop Loss'),
        ('CATASTROPHE', 'Catastrophe'),
        ('FACULTATIVE', 'Facultative'),
        ('TREATY', 'Treaty'),
    ]

    CREDIT_RATING_CHOICES = [
        ('AAA', 'AAA'),
        ('AA+', 'AA+'),
        ('AA', 'AA'),
        ('AA-', 'AA-'),
        ('A+', 'A+'),
        ('A', 'A'),
        ('A-', 'A-'),
        ('BBB+', 'BBB+'),
        ('BBB', 'BBB'),
        ('BBB-', 'BBB-'),
        ('BB+', 'BB+'),
        ('BB', 'BB'),
        ('BB-', 'BB-'),
        ('B+', 'B+'),
        ('B', 'B'),
        ('B-', 'B-'),
        ('CCC', 'CCC'),
        ('CC', 'CC'),
        ('C', 'C'),
        ('D', 'D'),
        ('NR', 'Not Rated'),
    ]

    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    # Reinsurance contract details
    reinsurance_type = models.CharField(max_length=20, choices=REINSURANCE_TYPE_CHOICES)
    reinsurer_name = models.CharField(max_length=200)
    reinsurer_credit_rating = models.CharField(max_length=10, choices=CREDIT_RATING_CHOICES, default='NR')

    # Validity period
    effective_date = models.DateField(db_index=True)
    expiry_date = models.DateField(null=True, blank=True)

    # Coverage assumptions
    base_coverage_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
        help_text="Base coverage percentage (0-100%)"
    )
    retention_amount = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0,
        help_text="Retention amount for excess of loss contracts"
    )
    coverage_limit = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Coverage limit amount"
    )

    # Premium and commission assumptions
    reinsurance_premium_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Reinsurance premium rate as percentage of ceded premiums"
    )
    commission_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0,
        help_text="Commission rate from reinsurer"
    )
    profit_commission_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0,
        help_text="Profit commission rate"
    )
    profit_commission_threshold = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0,
        help_text="Loss ratio threshold for profit commission"
    )

    # Credit risk assumptions
    probability_of_default = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0,
        help_text="Annual probability of default"
    )
    loss_given_default = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0.5,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))],
        help_text="Loss given default (0-1)"
    )
    recovery_time_months = models.PositiveIntegerField(
        default=12,
        help_text="Expected recovery time in months"
    )

    # Operational assumptions
    claims_processing_delay_days = models.PositiveIntegerField(
        default=30,
        help_text="Average delay in claims processing (days)"
    )
    settlement_delay_days = models.PositiveIntegerField(
        default=60,
        help_text="Average delay in settlement (days)"
    )
    dispute_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0,
        help_text="Rate of disputed claims"
    )

    class Meta:
        db_table = 'ifrs17_reinsurance_assumption'
        indexes = [
            models.Index(fields=['reinsurance_type', 'effective_date']),
            models.Index(fields=['reinsurer_credit_rating', 'effective_date']),
            models.Index(fields=['effective_date', 'expiry_date']),
        ]

    def __str__(self):
        return f"{self.name} ({self.code}) - {self.reinsurer_name}"

    @property
    def is_active(self):
        """Check if assumption is currently active"""
        from django.utils import timezone
        today = timezone.now().date()
        return (self.effective_date <= today and
                (self.expiry_date is None or self.expiry_date >= today))

    @property
    def expected_credit_loss_rate(self):
        """Calculate expected credit loss rate"""
        return self.probability_of_default * self.loss_given_default


class ReinsuranceRecoveryAssumption(BaseAuditModel):
    """
    Assumptions for reinsurance recovery calculations by claim type
    """

    CLAIM_TYPE_CHOICES = [
        ('DEATH', 'Death Claims'),
        ('MATURITY', 'Maturity Claims'),
        ('SURRENDER', 'Surrender Claims'),
        ('DISABILITY', 'Disability Claims'),
        ('CRITICAL_ILLNESS', 'Critical Illness Claims'),
        ('ACCIDENT', 'Accident Claims'),
        ('CATASTROPHE', 'Catastrophe Claims'),
        ('OTHER', 'Other Claims'),
    ]

    reinsurance_assumption = models.ForeignKey(ReinsuranceAssumption, on_delete=models.CASCADE,
                                               related_name='recovery_assumptions')
    claim_type = models.CharField(max_length=20, choices=CLAIM_TYPE_CHOICES)

    # Recovery rates by claim size bands
    small_claims_threshold = models.DecimalField(max_digits=20, decimal_places=2, default=10000)
    medium_claims_threshold = models.DecimalField(max_digits=20, decimal_places=2, default=100000)
    large_claims_threshold = models.DecimalField(max_digits=20, decimal_places=2, default=1000000)

    small_claims_recovery_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))],
        help_text="Recovery rate for small claims (0-1)"
    )
    medium_claims_recovery_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))],
        help_text="Recovery rate for medium claims (0-1)"
    )
    large_claims_recovery_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))],
        help_text="Recovery rate for large claims (0-1)"
    )
    catastrophe_recovery_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))],
        help_text="Recovery rate for catastrophe claims (0-1)"
    )

    # Time-based recovery assumptions
    immediate_recovery_percentage = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0.8,
        help_text="Percentage recovered immediately"
    )
    delayed_recovery_months = models.PositiveIntegerField(
        default=6,
        help_text="Months for delayed recovery"
    )

    class Meta:
        db_table = 'ifrs17_reinsurance_recovery_assumption'
        unique_together = [['reinsurance_assumption', 'claim_type']]
        indexes = [
            models.Index(fields=['claim_type']),
        ]

    def __str__(self):
        return f"{self.reinsurance_assumption.code} - {self.claim_type} Recovery"

    def get_recovery_rate(self, claim_amount):
        """Get recovery rate based on claim amount"""
        if claim_amount <= self.small_claims_threshold:
            return self.small_claims_recovery_rate
        elif claim_amount <= self.medium_claims_threshold:
            return self.medium_claims_recovery_rate
        elif claim_amount <= self.large_claims_threshold:
            return self.large_claims_recovery_rate
        else:
            return self.catastrophe_recovery_rate


class ReinsuranceCreditRiskAssumption(BaseAuditModel):
    """
    Credit risk assumptions for reinsurance counterparties
    """

    reinsurance_assumption = models.ForeignKey(ReinsuranceAssumption, on_delete=models.CASCADE,
                                               related_name='credit_risk_assumptions')

    # Credit risk parameters by time horizon
    one_year_pd = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        help_text="1-year probability of default"
    )
    five_year_pd = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        help_text="5-year probability of default"
    )
    ten_year_pd = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        help_text="10-year probability of default"
    )

    # Loss given default assumptions
    senior_lgd = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0.4,
        help_text="Loss given default for senior claims"
    )
    subordinated_lgd = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0.7,
        help_text="Loss given default for subordinated claims"
    )

    # Exposure at default
    current_exposure = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    potential_future_exposure = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # Correlation assumptions
    correlation_with_underlying = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0,
        help_text="Correlation between reinsurer default and underlying losses"
    )

    # Collateral and guarantees
    collateral_amount = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    guarantee_amount = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    class Meta:
        db_table = 'ifrs17_reinsurance_credit_risk_assumption'
        indexes = [
            models.Index(fields=['one_year_pd', 'five_year_pd']),
        ]

    def __str__(self):
        return f"{self.reinsurance_assumption.code} - Credit Risk"

    @property
    def net_exposure(self):
        """Calculate net exposure after collateral and guarantees"""
        return max(0, self.current_exposure + self.potential_future_exposure -
                   self.collateral_amount - self.guarantee_amount)


class MortalityRate(BaseAuditModel):
    """Individual mortality rates by age"""
    mortality_table = models.ForeignKey(MortalityTable, on_delete=models.CASCADE, related_name='rates')
    age = models.PositiveSmallIntegerField(validators=[MinValueValidator(0), MaxValueValidator(120)])
    mortality_rate = models.DecimalField(
        max_digits=12,
        decimal_places=10,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))]
    )
    improvement_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=0,
        help_text="Annual mortality improvement rate"
    )

    class Meta:
        db_table = 'ifrs17_mortality_rate'
        unique_together = [['mortality_table', 'age']]
        indexes = [
            models.Index(fields=['mortality_table', 'age'])
        ]

    def __str__(self):
        return f"{self.mortality_table.code} - Age {self.age}: {self.mortality_rate}"


class LapseAssumption(BaseAuditModel):
    """Lapse rate assumptions"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    product_type = models.ForeignKey(ProductType, on_delete=models.PROTECT)

    # Validity period
    effective_date = models.DateField(db_index=True)
    expiry_date = models.DateField(null=True, blank=True)

    # Lapse characteristics
    lapse_type = models.CharField(
        max_length=20,
        choices=[
            ('VOLUNTARY', 'Voluntary Lapse'),
            ('NON_PAYMENT', 'Non-Payment of Premium'),
            ('PARTIAL', 'Partial Surrender'),
            ('FULL', 'Full Surrender')
        ],
        default='VOLUNTARY'
    )

    # Economic sensitivity
    base_economic_scenario = models.CharField(max_length=50, blank=True)
    interest_rate_sensitivity = models.DecimalField(max_digits=8, decimal_places=6, default=0)

    class Meta:
        db_table = 'ifrs17_lapse_assumption'
        indexes = [
            models.Index(fields=['product_type', 'effective_date']),
            models.Index(fields=['lapse_type', 'effective_date'])
        ]

    def __str__(self):
        return f"{self.name} ({self.code}) - {self.product_type.name}"


# Market Data Models for IFRS 17
class MarketDataCategory(BaseAuditModel):
    """Categories for organizing market data"""
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    class Meta:
        db_table = 'ifrs17_market_data_category'
        verbose_name_plural = 'Market Data Categories'

    def __str__(self):
        return f"{self.name} ({self.code})"


class RiskFreeYieldCurve(BaseAuditModel):
    """Risk-free yield curves for multiple currencies"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(MarketDataCategory, on_delete=models.PROTECT)

    # Curve identification
    curve_date = models.DateField(db_index=True)
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    country = models.ForeignKey(Country, on_delete=models.PROTECT)

    # Curve characteristics
    curve_type = models.CharField(
        max_length=20,
        choices=[
            ('GOVERNMENT', 'Government Bond Curve'),
            ('SWAP', 'Interest Rate Swap Curve'),
            ('OIS', 'Overnight Index Swap'),
            ('TREASURY', 'Treasury Curve'),
            ('LIBOR', 'LIBOR Curve'),
            ('SOFR', 'SOFR Curve'),
            ('SONIA', 'SONIA Curve'),
            ('ESTR', 'ESTR Curve')
        ]
    )

    # Curve construction methodology
    interpolation_method = models.CharField(
        max_length=20,
        choices=[
            ('LINEAR', 'Linear Interpolation'),
            ('LOG_LINEAR', 'Log-Linear Interpolation'),
            ('CUBIC_SPLINE', 'Cubic Spline'),
            ('NELSON_SIEGEL', 'Nelson-Siegel'),
            ('SMITH_WILSON', 'Smith-Wilson')
        ],
        default='LINEAR'
    )

    extrapolation_method = models.CharField(
        max_length=20,
        choices=[
            ('FLAT', 'Flat Extrapolation'),
            ('LINEAR', 'Linear Extrapolation'),
            ('SMITH_WILSON', 'Smith-Wilson'),
            ('ULTIMATE_FORWARD', 'Ultimate Forward Rate')
        ],
        default='FLAT'
    )

    # Ultimate forward rate for long-term extrapolation
    ultimate_forward_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Ultimate forward rate for long-term extrapolation"
    )

    # Data source and quality
    data_source = models.CharField(max_length=100, blank=True)
    data_provider = models.CharField(max_length=100, blank=True)
    quality_score = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('10'))],
        null=True,
        blank=True,
        help_text="Quality score from 0-10"
    )

    # Validation and approval
    is_validated = models.BooleanField(default=False)
    validation_date = models.DateTimeField(null=True, blank=True)
    validated_by = models.CharField(max_length=100, blank=True)

    class Meta:
        db_table = 'ifrs17_risk_free_yield_curve'
        unique_together = [['curve_date', 'currency', 'curve_type']]
        indexes = [
            models.Index(fields=['curve_date', 'currency']),
            models.Index(fields=['currency', 'curve_type']),
            models.Index(fields=['is_validated', 'curve_date'])
        ]

    def __str__(self):
        return f"{self.name} - {self.currency.code} - {self.curve_date}"


class RiskFreeYieldPoint(BaseAuditModel):
    """Individual yield points in a risk-free curve"""
    yield_curve = models.ForeignKey(
        RiskFreeYieldCurve,
        on_delete=models.CASCADE,
        related_name='yield_points'
    )

    maturity_years = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        validators=[MinValueValidator(Decimal('0'))],
        help_text="Maturity in years"
    )

    yield_rate = models.DecimalField(
        max_digits=10,
        decimal_places=6,
        help_text="Annual yield rate as decimal (e.g., 0.05 for 5%)"
    )

    discount_factor = models.DecimalField(
        max_digits=15,
        decimal_places=12,
        help_text="Discount factor for this maturity"
    )

    forward_rate = models.DecimalField(
        max_digits=10,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Forward rate for this period"
    )

    class Meta:
        db_table = 'ifrs17_risk_free_yield_point'
        unique_together = [['yield_curve', 'maturity_years']]
        ordering = ['yield_curve', 'maturity_years']
        indexes = [
            models.Index(fields=['yield_curve', 'maturity_years'])
        ]

    def __str__(self):
        return f"{self.yield_curve.name} - {self.maturity_years}y - {self.yield_rate}"


class CreditSpread(BaseAuditModel):
    """Credit spreads and liquidity premiums"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(MarketDataCategory, on_delete=models.PROTECT)

    # Spread identification
    observation_date = models.DateField(db_index=True)
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)

    # Credit characteristics
    credit_rating = models.CharField(
        max_length=10,
        choices=[
            ('AAA', 'AAA'), ('AA+', 'AA+'), ('AA', 'AA'), ('AA-', 'AA-'),
            ('A+', 'A+'), ('A', 'A'), ('A-', 'A-'),
            ('BBB+', 'BBB+'), ('BBB', 'BBB'), ('BBB-', 'BBB-'),
            ('BB+', 'BB+'), ('BB', 'BB'), ('BB-', 'BB-'),
            ('B+', 'B+'), ('B', 'B'), ('B-', 'B-'),
            ('CCC+', 'CCC+'), ('CCC', 'CCC'), ('CCC-', 'CCC-'),
            ('CC', 'CC'), ('C', 'C'), ('D', 'D')
        ]
    )

    sector = models.CharField(
        max_length=50,
        choices=[
            ('FINANCIAL', 'Financial Services'),
            ('INSURANCE', 'Insurance'),
            ('GOVERNMENT', 'Government'),
            ('CORPORATE', 'Corporate'),
            ('UTILITIES', 'Utilities'),
            ('ENERGY', 'Energy'),
            ('TECHNOLOGY', 'Technology'),
            ('HEALTHCARE', 'Healthcare'),
            ('CONSUMER', 'Consumer Goods'),
            ('INDUSTRIAL', 'Industrial'),
            ('REAL_ESTATE', 'Real Estate'),
            ('OTHER', 'Other')
        ]
    )

    # Spread components
    credit_spread_bps = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        help_text="Credit spread in basis points"
    )

    liquidity_premium_bps = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        help_text="Liquidity premium in basis points"
    )

    # Reference benchmark
    benchmark_curve = models.ForeignKey(
        RiskFreeYieldCurve,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        help_text="Reference risk-free curve"
    )

    # Data source
    data_source = models.CharField(max_length=100, blank=True)
    data_provider = models.CharField(max_length=100, blank=True)

    class Meta:
        db_table = 'ifrs17_credit_spread'
        indexes = [
            models.Index(fields=['observation_date', 'credit_rating']),
            models.Index(fields=['currency', 'sector']),
            models.Index(fields=['credit_rating', 'sector'])
        ]

    def __str__(self):
        return f"{self.name} - {self.credit_rating} - {self.observation_date}"

    @property
    def total_spread_bps(self):
        """Total spread including credit and liquidity components"""
        return self.credit_spread_bps + self.liquidity_premium_bps

    @property
    def total_spread_decimal(self):
        """Total spread as decimal"""
        return self.total_spread_bps / Decimal('10000')


class CreditSpreadTerm(BaseAuditModel):
    """Term structure of credit spreads"""
    credit_spread = models.ForeignKey(
        CreditSpread,
        on_delete=models.CASCADE,
        related_name='term_structure'
    )

    maturity_years = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        validators=[MinValueValidator(Decimal('0'))],
        help_text="Maturity in years"
    )

    spread_bps = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        help_text="Spread in basis points for this maturity"
    )

    class Meta:
        db_table = 'ifrs17_credit_spread_term'
        unique_together = [['credit_spread', 'maturity_years']]
        ordering = ['credit_spread', 'maturity_years']
        indexes = [
            models.Index(fields=['credit_spread', 'maturity_years'])
        ]

    def __str__(self):
        return f"{self.credit_spread.name} - {self.maturity_years}y - {self.spread_bps}bps"


class EquityMarketIndex(BaseAuditModel):
    """Equity market indices and their characteristics"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(MarketDataCategory, on_delete=models.PROTECT)

    # Index characteristics
    index_type = models.CharField(
        max_length=20,
        choices=[
            ('BROAD_MARKET', 'Broad Market'),
            ('LARGE_CAP', 'Large Cap'),
            ('MID_CAP', 'Mid Cap'),
            ('SMALL_CAP', 'Small Cap'),
            ('SECTOR', 'Sector Specific'),
            ('INTERNATIONAL', 'International'),
            ('EMERGING', 'Emerging Markets'),
            ('DIVIDEND', 'Dividend Focused'),
            ('GROWTH', 'Growth'),
            ('VALUE', 'Value')
        ]
    )

    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    country = models.ForeignKey(Country, on_delete=models.PROTECT)

    # Index provider
    index_provider = models.CharField(max_length=100, blank=True)
    bloomberg_ticker = models.CharField(max_length=50, blank=True)
    reuters_ric = models.CharField(max_length=50, blank=True)

    # Index composition
    number_of_constituents = models.PositiveIntegerField(null=True, blank=True)
    market_cap_billions = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Total market capitalization in billions"
    )

    class Meta:
        db_table = 'ifrs17_equity_market_index'
        indexes = [
            models.Index(fields=['currency', 'country']),
            models.Index(fields=['index_type', 'currency'])
        ]

    def __str__(self):
        return f"{self.name} ({self.code}) - {self.currency.code}"


class EquityMarketData(BaseAuditModel):
    """Daily equity market data points"""
    equity_index = models.ForeignKey(
        EquityMarketIndex,
        on_delete=models.CASCADE,
        related_name='market_data'
    )

    observation_date = models.DateField(db_index=True)

    # Price data
    index_level = models.DecimalField(
        max_digits=15,
        decimal_places=4,
        help_text="Index level at close"
    )

    daily_return = models.DecimalField(
        max_digits=10,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Daily return as decimal"
    )

    # Volume and volatility
    volume = models.BigIntegerField(null=True, blank=True)
    realized_volatility = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Realized volatility (annualized)"
    )

    # Dividend information
    dividend_yield = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Dividend yield as decimal"
    )

    class Meta:
        db_table = 'ifrs17_equity_market_data'
        unique_together = [['equity_index', 'observation_date']]
        ordering = ['equity_index', '-observation_date']
        indexes = [
            models.Index(fields=['equity_index', 'observation_date']),
            models.Index(fields=['observation_date'])
        ]

    def __str__(self):
        return f"{self.equity_index.code} - {self.observation_date} - {self.index_level}"


class VolatilitySurface(BaseAuditModel):
    """Implied volatility surfaces for equity indices"""
    equity_index = models.ForeignKey(
        EquityMarketIndex,
        on_delete=models.CASCADE,
        related_name='volatility_surfaces'
    )

    observation_date = models.DateField(db_index=True)

    # Surface characteristics
    surface_type = models.CharField(
        max_length=20,
        choices=[
            ('IMPLIED', 'Implied Volatility'),
            ('REALIZED', 'Realized Volatility'),
            ('FORECAST', 'Forecast Volatility')
        ],
        default='IMPLIED'
    )

    # Data source
    data_source = models.CharField(max_length=100, blank=True)
    data_provider = models.CharField(max_length=100, blank=True)

    class Meta:
        db_table = 'ifrs17_volatility_surface'
        unique_together = [['equity_index', 'observation_date', 'surface_type']]
        indexes = [
            models.Index(fields=['equity_index', 'observation_date']),
            models.Index(fields=['observation_date', 'surface_type'])
        ]

    def __str__(self):
        return f"{self.equity_index.code} - {self.surface_type} - {self.observation_date}"


class VolatilityPoint(BaseAuditModel):
    """Individual volatility points in a surface"""
    volatility_surface = models.ForeignKey(
        VolatilitySurface,
        on_delete=models.CASCADE,
        related_name='volatility_points'
    )

    # Option characteristics
    time_to_expiry_days = models.PositiveIntegerField(
        help_text="Time to expiry in days"
    )

    moneyness = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        help_text="Strike/Spot ratio (moneyness)"
    )

    # Volatility data
    implied_volatility = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        help_text="Implied volatility as decimal (annualized)"
    )

    bid_volatility = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Bid implied volatility"
    )

    ask_volatility = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Ask implied volatility"
    )

    class Meta:
        db_table = 'ifrs17_volatility_point'
        unique_together = [['volatility_surface', 'time_to_expiry_days', 'moneyness']]
        ordering = ['volatility_surface', 'time_to_expiry_days', 'moneyness']
        indexes = [
            models.Index(fields=['volatility_surface', 'time_to_expiry_days']),
            models.Index(fields=['time_to_expiry_days', 'moneyness'])
        ]

    def __str__(self):
        return f"{self.volatility_surface} - {self.time_to_expiry_days}d - {self.moneyness} - {self.implied_volatility}"


class RealEstateIndex(BaseAuditModel):
    """Real estate market indices"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(MarketDataCategory, on_delete=models.PROTECT)

    # Index characteristics
    property_type = models.CharField(
        max_length=20,
        choices=[
            ('RESIDENTIAL', 'Residential'),
            ('COMMERCIAL', 'Commercial'),
            ('INDUSTRIAL', 'Industrial'),
            ('RETAIL', 'Retail'),
            ('OFFICE', 'Office'),
            ('HOTEL', 'Hotel'),
            ('MIXED_USE', 'Mixed Use'),
            ('LAND', 'Land'),
            ('REIT', 'REIT Index')
        ]
    )

    geographic_scope = models.CharField(
        max_length=20,
        choices=[
            ('NATIONAL', 'National'),
            ('REGIONAL', 'Regional'),
            ('METROPOLITAN', 'Metropolitan'),
            ('LOCAL', 'Local'),
            ('GLOBAL', 'Global')
        ]
    )

    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    country = models.ForeignKey(Country, on_delete=models.PROTECT)

    # Index methodology
    index_methodology = models.CharField(
        max_length=20,
        choices=[
            ('PRICE_BASED', 'Price Based'),
            ('APPRAISAL_BASED', 'Appraisal Based'),
            ('TRANSACTION_BASED', 'Transaction Based'),
            ('HYBRID', 'Hybrid Methodology')
        ]
    )

    # Index provider
    index_provider = models.CharField(max_length=100, blank=True)
    data_frequency = models.CharField(
        max_length=15,
        choices=[
            ('DAILY', 'Daily'),
            ('WEEKLY', 'Weekly'),
            ('MONTHLY', 'Monthly'),
            ('QUARTERLY', 'Quarterly'),
            ('ANNUAL', 'Annual')
        ],
        default='MONTHLY'
    )

    class Meta:
        db_table = 'ifrs17_real_estate_index'
        indexes = [
            models.Index(fields=['property_type', 'country']),
            models.Index(fields=['currency', 'geographic_scope'])
        ]

    def __str__(self):
        return f"{self.name} ({self.code}) - {self.property_type} - {self.country.name}"


class RealEstateData(BaseAuditModel):
    """Real estate index data points"""
    real_estate_index = models.ForeignKey(
        RealEstateIndex,
        on_delete=models.CASCADE,
        related_name='index_data'
    )

    observation_date = models.DateField(db_index=True)

    # Index values
    index_level = models.DecimalField(
        max_digits=15,
        decimal_places=4,
        help_text="Index level"
    )

    period_return = models.DecimalField(
        max_digits=10,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Period return as decimal"
    )

    # Market metrics
    average_price_per_sqm = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Average price per square meter"
    )

    rental_yield = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Rental yield as decimal"
    )

    vacancy_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Vacancy rate as decimal"
    )

    # Volume metrics
    transaction_volume = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Transaction volume in currency units"
    )

    number_of_transactions = models.PositiveIntegerField(
        null=True,
        blank=True
    )

    class Meta:
        db_table = 'ifrs17_real_estate_data'
        unique_together = [['real_estate_index', 'observation_date']]
        ordering = ['real_estate_index', '-observation_date']
        indexes = [
            models.Index(fields=['real_estate_index', 'observation_date']),
            models.Index(fields=['observation_date'])
        ]

    def __str__(self):
        return f"{self.real_estate_index.code} - {self.observation_date} - {self.index_level}"


class ExchangeRate(BaseAuditModel):
    """Foreign exchange rates"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    # category = models.ForeignKey(MarketDataCategory, on_delete=models.PROTECT)

    # Currency pair
    base_currency = models.ForeignKey(
        Currency,
        on_delete=models.PROTECT,
        related_name='base_exchange_rates'
    )
    quote_currency = models.ForeignKey(
        Currency,
        on_delete=models.PROTECT,
        related_name='quote_exchange_rates'
    )

    # Rate characteristics
    rate_type = models.CharField(
        max_length=15,
        choices=[
            ('SPOT', 'Spot Rate'),
            ('FORWARD', 'Forward Rate'),
            ('CROSS', 'Cross Rate'),
            ('CENTRAL_BANK', 'Central Bank Rate'),
            ('FIXING', 'Daily Fixing')
        ],
        default='SPOT'
    )

    # Data source
    data_source = models.CharField(max_length=100, blank=True)
    data_provider = models.CharField(max_length=100, blank=True)

    class Meta:
        db_table = 'ifrs17_exchange_rate'
        unique_together = [['base_currency', 'quote_currency', 'rate_type']]
        indexes = [
            models.Index(fields=['base_currency', 'quote_currency']),
            models.Index(fields=['rate_type'])
        ]

    def __str__(self):
        return f"{self.base_currency.code}/{self.quote_currency.code} - {self.rate_type}"


class ExchangeRateData(BaseAuditModel):
    """Daily exchange rate data"""
    exchange_rate = models.ForeignKey(
        ExchangeRate,
        on_delete=models.CASCADE,
        related_name='rate_data'
    )

    observation_date = models.DateField(db_index=True)

    # Rate data
    rate = models.DecimalField(
        max_digits=15,
        decimal_places=8,
        help_text="Exchange rate (1 base currency = X quote currency)"
    )

    bid_rate = models.DecimalField(
        max_digits=15,
        decimal_places=8,
        null=True,
        blank=True,
        help_text="Bid rate"
    )

    ask_rate = models.DecimalField(
        max_digits=15,
        decimal_places=8,
        null=True,
        blank=True,
        help_text="Ask rate"
    )

    # Market data
    daily_change = models.DecimalField(
        max_digits=10,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Daily change as decimal"
    )

    volatility = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Realized volatility (annualized)"
    )

    # Volume (if available)
    volume = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Trading volume in base currency"
    )

    class Meta:
        db_table = 'ifrs17_exchange_rate_data'
        unique_together = [['exchange_rate', 'observation_date']]
        ordering = ['exchange_rate', '-observation_date']
        indexes = [
            models.Index(fields=['exchange_rate', 'observation_date']),
            models.Index(fields=['observation_date'])
        ]

    def __str__(self):
        return f"{self.exchange_rate} - {self.observation_date} - {self.rate}"

    @property
    def bid_ask_spread(self):
        """Calculate bid-ask spread"""
        if self.bid_rate and self.ask_rate:
            return self.ask_rate - self.bid_rate
        return None

    @property
    def mid_rate(self):
        """Calculate mid rate"""
        if self.bid_rate and self.ask_rate:
            return (self.bid_rate + self.ask_rate) / 2
        return self.rate


class LapseRate(BaseAuditModel):
    """Lapse rates by duration"""
    lapse_assumption = models.ForeignKey(LapseAssumption, on_delete=models.CASCADE, related_name='rates')
    duration = models.PositiveIntegerField(help_text="Policy year")
    lapse_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))]
    )

    # Additional dimensions
    attained_age_band = models.CharField(max_length=20, blank=True, help_text="e.g., '18-30', '31-50'")
    sum_assured_band = models.CharField(max_length=30, blank=True, help_text="e.g., '0-50K', '50K-100K'")
    premium_frequency = models.CharField(max_length=15, blank=True)

    class Meta:
        db_table = 'ifrs17_lapse_rate'
        unique_together = [['lapse_assumption', 'duration', 'attained_age_band', 'sum_assured_band']]
        indexes = [
            models.Index(fields=['lapse_assumption', 'duration'])
        ]

    def __str__(self):
        return f"{self.lapse_assumption.code} - Duration {self.duration}: {self.lapse_rate}"


class DiscountCurve(BaseAuditModel):
    """Risk-free discount curves"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    # Curve identification
    curve_date = models.DateField(db_index=True)
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    curve_type = models.CharField(
        max_length=20,
        choices=[
            ('RISK_FREE', 'Risk Free Rate'),
            ('SWAP', 'Swap Curve'),
            ('GOVERNMENT', 'Government Bond'),
            ('CORPORATE', 'Corporate Bond'),
            ('TREASURY', 'Treasury Curve')
        ]
    )

    # Curve construction details
    interpolation_method = models.CharField(
        max_length=20,
        choices=[
            ('LINEAR', 'Linear'),
            ('LOG_LINEAR', 'Log-Linear'),
            ('CUBIC_SPLINE', 'Cubic Spline'),
            ('NELSON_SIEGEL', 'Nelson-Siegel')
        ],
        default='LINEAR'
    )
    extrapolation_method = models.CharField(
        max_length=20,
        choices=[
            ('FLAT', 'Flat Extrapolation'),
            ('LINEAR', 'Linear Extrapolation'),
            ('SMITH_WILSON', 'Smith-Wilson')
        ],
        default='FLAT'
    )

    # Source and validation
    data_source = models.CharField(max_length=100, blank=True)
    validation_status = models.CharField(
        max_length=20,
        choices=[
            ('RISK_FREE', 'Risk Free'),
            ('ILLIQUIDITY', 'Illiquidity Premium Adjusted'),
            ('MARKET', 'Market Consistent'),
            ('OTHER', 'Other')
        ],
        default='RISK_FREE',
        help_text=_("Type of discount curve")
    )

    # currency = models.CharField(
    #     max_length=3,
    #     help_text=_("ISO currency code for the curve")
    # )

    class Meta:
        unique_together = [['curve_date', 'curve_type', 'currency']]
        indexes = [
            models.Index(fields=['curve_date', 'curve_type']),
            models.Index(fields=['currency', 'curve_date'])
        ]

    def __str__(self):
        return f"{self.name} - {self.curve_date} - {self.currency}"


class DiscountRate(BaseAuditModel):
    """Individual discount rates for different maturities in a curve"""

    discount_curve = models.ForeignKey(
        DiscountCurve,
        on_delete=models.CASCADE,
        related_name='rates',
        help_text=_("The discount curve this rate belongs to")
    )

    maturity_years = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        validators=[MinValueValidator(0)],
        help_text=_("Maturity in years")
    )

    spot_rate = models.DecimalField(
        max_digits=10,
        decimal_places=6,
        help_text=_("Annual spot rate as a decimal (e.g., 0.05 for 5%)")
    )

    forward_rate = models.DecimalField(
        max_digits=10,
        decimal_places=6,
        null=True,
        blank=True,
        help_text=_("Annual forward rate as a decimal")
    )

    discount_factor = models.DecimalField(
        max_digits=15,
        decimal_places=12,
        help_text=_("Discount factor for this maturity")
    )

    class Meta:
        unique_together = [['discount_curve', 'maturity_years']]
        ordering = ['discount_curve', 'maturity_years']
        indexes = [
            models.Index(fields=['discount_curve', 'maturity_years'])
        ]

    def __str__(self):
        return f"{self.discount_curve.name} - {self.maturity_years}y - {self.spot_rate}"

    def save(self, *args, **kwargs):
        # Calculate discount factor if not provided
        if not self.discount_factor:
            self.discount_factor = 1 / ((1 + self.spot_rate) ** self.maturity_years)
        super().save(*args, **kwargs)


class ExpenseAssumption(BaseAuditModel):
    """Expense assumptions"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    product_type = models.ForeignKey(ProductType, on_delete=models.PROTECT)

    # Expense classification
    expense_type = models.CharField(
        max_length=20,
        choices=[
            ('ACQUISITION', 'Acquisition Expenses'),
            ('MAINTENANCE', 'Maintenance Expenses'),
            ('CLAIM', 'Claim Settlement Expenses'),
            ('INVESTMENT', 'Investment Management'),
            ('OVERHEAD', 'Overhead Allocation')
        ]
    )

    # Basis of calculation
    calculation_basis = models.CharField(
        max_length=20,
        choices=[
            ('PER_POLICY', 'Per Policy'),
            ('PERCENT_PREMIUM', 'Percentage of Premium'),
            ('PERCENT_SA', 'Percentage of Sum Assured'),
            ('PERCENT_RESERVE', 'Percentage of Reserve')
        ]
    )

    # Inflation and escalation
    inflation_rate = models.DecimalField(max_digits=6, decimal_places=4, default=0)
    escalation_rate = models.DecimalField(max_digits=6, decimal_places=4, default=0)

    effective_date = models.DateField(db_index=True)
    expiry_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = 'ifrs17_expense_assumption'
        indexes = [
            models.Index(fields=['product_type', 'expense_type']),
            models.Index(fields=['effective_date', 'expense_type'])
        ]

    def __str__(self):
        return f"{self.name} ({self.code}) - {self.expense_type}"


class ExpenseRate(BaseAuditModel):
    """Expense rates by duration/year"""
    expense_assumption = models.ForeignKey(ExpenseAssumption, on_delete=models.CASCADE, related_name='rates')
    year = models.PositiveIntegerField(help_text="Expense year or duration")
    expense_rate = models.DecimalField(max_digits=15, decimal_places=4)
    base_amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)

    class Meta:
        db_table = 'ifrs17_expense_rate'
        unique_together = [['expense_assumption', 'year']]

    def __str__(self):
        return f"{self.expense_assumption.code} - Year {self.year}: {self.expense_rate}"


class RiskAdjustment(BaseAuditModel):
    """Risk adjustment for non-financial risk
    
    Note: Actual adjustment rates are stored in related RiskAdjustmentRate objects,
    not directly on this model. Use .rates.all() to access adjustment_rate values.
    """
    """Risk adjustment for non-financial risk"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    product_type = models.ForeignKey(ProductType, on_delete=models.PROTECT)

    # Risk classification
    risk_type = models.CharField(
        max_length=20,
        choices=[
            ('MORTALITY', 'Mortality Risk'),
            ('LONGEVITY', 'Longevity Risk'),
            ('LAPSE', 'Lapse Risk'),
            ('EXPENSE', 'Expense Risk'),
            ('MORBIDITY', 'Morbidity Risk'),
            ('DISABILITY', 'Disability Risk'),
            ('CALAMITY', 'Calamity Risk')
        ]
    )

    # Risk adjustment methodology
    calculation_method = models.CharField(
        max_length=20,
        choices=[
            ('COC', 'Cost of Capital'),
            ('PERCENTILE', 'Percentile Approach'),
            ('MARGIN', 'Margin over Central'),
            ('STOCHASTIC', 'Stochastic Modeling')
        ],
        default='COC'
    )

    # Parameters
    confidence_level = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=75.0,
        validators=[MinValueValidator(50), MaxValueValidator(99.9)]
    )
    cost_of_capital_rate = models.DecimalField(max_digits=6, decimal_places=4, default=0.06)

    effective_date = models.DateField(db_index=True)
    expiry_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = 'ifrs17_risk_adjustment'
        indexes = [
            models.Index(fields=['product_type', 'risk_type']),
            models.Index(fields=['effective_date', 'risk_type'])
        ]

    def get_effective_rate(self, duration: int) -> Decimal:
        """Get the effective adjustment rate for a specific duration"""
        try:
            rate = self.rates.get(duration=duration)
            return rate.adjustment_rate * rate.diversification_factor
        except RiskAdjustmentRate.DoesNotExist:
            return Decimal('0')

    def __str__(self):
        return f"{self.name} ({self.code}) - {self.risk_type}"


class RiskAdjustmentRate(BaseAuditModel):
    """Risk adjustment rates by duration"""
    risk_adjustment = models.ForeignKey(RiskAdjustment, on_delete=models.CASCADE, related_name='rates')
    duration = models.PositiveIntegerField(help_text="Duration in years")
    adjustment_rate = models.DecimalField(max_digits=8, decimal_places=6)
    diversification_factor = models.DecimalField(max_digits=6, decimal_places=4, default=1.0)

    class Meta:
        db_table = 'ifrs17_risk_adjustment_rate'
        unique_together = [['risk_adjustment', 'duration']]

    def __str__(self):
        return f"{self.risk_adjustment.code} - Duration {self.duration}: {self.adjustment_rate}"


class DiversificationBenefit(BaseAuditModel):
    """Diversification benefits for risk adjustment calculations per IFRS 17"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    # Product type association
    product_type = models.ForeignKey(ProductType, on_delete=models.PROTECT)

    # Diversification methodology
    calculation_method = models.CharField(
        max_length=20,
        choices=[
            ('FIXED_FACTOR', 'Fixed Diversification Factor'),
            ('PORTFOLIO_SIZE', 'Portfolio Size Based'),
            ('CORRELATION', 'Correlation Based'),
            ('COPULA', 'Copula Based'),
            ('MONTE_CARLO', 'Monte Carlo Simulation')
        ],
        default='FIXED_FACTOR'
    )

    # Base diversification parameters
    base_diversification_factor = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))],
        help_text="Base diversification factor (0.0 = no benefit, 1.0 = full diversification)"
    )

    # Portfolio size thresholds for size-based calculations
    min_portfolio_size = models.PositiveIntegerField(
        default=1,
        help_text="Minimum portfolio size for diversification benefit"
    )
    max_portfolio_size = models.PositiveIntegerField(
        default=10000,
        help_text="Portfolio size at which maximum diversification is achieved"
    )

    # Risk type specific factors
    mortality_factor = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal('1.0'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))]
    )
    lapse_factor = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal('1.0'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))]
    )
    expense_factor = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal('1.0'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))]
    )

    # Geographic and business line diversification
    geographic_diversification = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal('1.0'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))]
    )
    business_line_diversification = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal('1.0'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('1'))]
    )

    # Validity period
    effective_date = models.DateField(db_index=True)
    expiry_date = models.DateField(null=True, blank=True)

    # Validation and compliance
    regulatory_approval = models.BooleanField(
        default=False,
        help_text="Whether this diversification benefit has regulatory approval"
    )
    validation_method = models.CharField(
        max_length=50,
        blank=True,
        help_text="Method used to validate diversification benefit"
    )

    class Meta:
        db_table = 'ifrs17_diversification_benefit'
        indexes = [
            models.Index(fields=['product_type', 'effective_date']),
            models.Index(fields=['calculation_method', 'effective_date'])
        ]
        unique_together = [['product_type', 'effective_date']]

    def calculate_diversification_factor(self, portfolio_size: int = None, risk_type: str = None) -> Decimal:
        """Calculate the effective diversification factor based on portfolio characteristics"""
        if self.calculation_method == 'FIXED_FACTOR':
            factor = self.base_diversification_factor
        elif self.calculation_method == 'PORTFOLIO_SIZE' and portfolio_size:
            # Scale factor based on portfolio size
            if portfolio_size <= self.min_portfolio_size:
                factor = Decimal('0')
            elif portfolio_size >= self.max_portfolio_size:
                factor = self.base_diversification_factor
            else:
                # Linear interpolation between min and max
                size_ratio = (portfolio_size - self.min_portfolio_size) / (
                            self.max_portfolio_size - self.min_portfolio_size)
                factor = self.base_diversification_factor * Decimal(str(size_ratio))
        else:
            factor = self.base_diversification_factor

        # Apply risk-specific adjustments
        if risk_type == 'MORTALITY':
            factor *= self.mortality_factor
        elif risk_type == 'LAPSE':
            factor *= self.lapse_factor
        elif risk_type == 'EXPENSE':
            factor *= self.expense_factor

        # Apply geographic and business line diversification
        factor *= self.geographic_diversification * self.business_line_diversification

        # Ensure factor is within valid range
        return max(Decimal('0'), min(factor, Decimal('1')))

    def __str__(self):
        return f"{self.name} ({self.code}) - {self.product_type.name}"


class AssumptionSet(BaseAuditModel):
    """Set of assumptions for valuation runs"""
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    # Effective period
    effective_date = models.DateField()
    expiry_date = models.DateField(null=True, blank=True)

    # Status
    status = models.CharField(
        max_length=20,
        choices=[
            ('DRAFT', 'Draft'),
            ('REVIEW', 'Under Review'),
            ('APPROVED', 'Approved'),
            ('SUPERSEDED', 'Superseded')
        ],
        default='DRAFT'
    )

    # Set characteristics
    assumption_date = models.DateField()
    set_type = models.CharField(
        max_length=20,
        choices=[
            ('BEST_ESTIMATE', 'Best Estimate'),
            ('CONSERVATIVE', 'Conservative'),
            ('STRESSED', 'Stressed'),
            ('REGULATORY', 'Regulatory Required')
        ],
        default='BEST_ESTIMATE'
    )

    # Many-to-many relationships with assumption models
    mortality_tables = models.ManyToManyField(
        MortalityTable,
        related_name='assumption_sets',
        blank=True
    )
    lapse_assumptions = models.ManyToManyField(
        LapseAssumption,
        related_name='assumption_sets',
        blank=True
    )
    expense_assumptions = models.ManyToManyField(
        ExpenseAssumption,
        related_name='assumption_sets',
        blank=True
    )
    discount_curves = models.ManyToManyField(
        DiscountCurve,
        related_name='assumption_sets',
        blank=True
    )
    risk_adjustments = models.ManyToManyField(
        RiskAdjustment,
        related_name='assumption_sets',
        blank=True
    )

    # Adjustment factors stored as JSON
    mortality_adjustment_factors = models.JSONField(
        default=dict,
        help_text="Adjustment factors by mortality table ID",
        blank=True,
        null=True
    )
    lapse_adjustment_factors = models.JSONField(
        default=dict,
        help_text="Adjustment factors by lapse assumption ID",
        blank=True,
        null=True
    )
    expense_adjustment_factors = models.JSONField(
        default=dict,
        help_text="Adjustment factors by expense assumption ID",
        blank=True,
        null=True
    )
    discount_curve_adjustments = models.JSONField(
        default=dict,
        help_text="Adjustment in basis points by discount curve ID",
        blank=True,
        null=True
    )
    risk_adjustment_factors = models.JSONField(
        default=dict,
        help_text="Adjustment factors by risk adjustment ID",
        blank=True,
        null=True
    )

    # Approval tracking
    approved_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='approved_assumption_sets'
    )
    approval_date = models.DateTimeField(null=True, blank=True)

    # Version control
    version = models.CharField(max_length=20, default='1.0')
    parent_set = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='child_sets'
    )

    class Meta:
        db_table = 'ifrs17_assumption_set'
        unique_together = [['code', 'version']]
        indexes = [
            models.Index(fields=['effective_date', 'status']),
            models.Index(fields=['status', 'approval_date'])
        ]

    def __str__(self):
        return f"{self.code} v{self.version} - {self.name}"
