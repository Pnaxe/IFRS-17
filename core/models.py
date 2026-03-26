from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from ifrs17_multitenant.base_model import BaseAuditModel


# Core Reference Data Models
class Country(BaseAuditModel):
    """ISO country codes and details"""
    code = models.CharField(max_length=3, unique=True, help_text="ISO 3166-1 alpha-3")
    name = models.CharField(max_length=100)
    alpha_2_code = models.CharField(max_length=2, unique=True, help_text="ISO 3166-1 alpha-2")
    numeric_code = models.CharField(max_length=3, help_text="ISO 3166-1 numeric")

    class Meta:
        db_table = 'ifrs17_country'
        verbose_name_plural = 'Countries'

    def __str__(self):
        return f"{self.name} ({self.code})"


class Currency(BaseAuditModel):
    """ISO currency codes and details"""
    code = models.CharField(max_length=3, unique=True, help_text="ISO 4217 currency code")
    name = models.CharField(max_length=100)
    symbol = models.CharField(max_length=10)
    decimal_places = models.PositiveSmallIntegerField(default=2)

    class Meta:
        db_table = 'ifrs17_currency'
        verbose_name_plural = 'Currencies'

    def __str__(self):
        return f"{self.name} ({self.code})"


class BusinessUnit(BaseAuditModel):
    """Business units/legal entities"""
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    legal_name = models.CharField(max_length=500)
    country = models.ForeignKey(Country, on_delete=models.PROTECT)
    functional_currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name='business_units')
    presentation_currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name='presentation_units')
    regulatory_jurisdiction = models.CharField(max_length=100)
    license_number = models.CharField(max_length=50, blank=True)

    class Meta:
        db_table = 'ifrs17_business_unit'

    def __str__(self):
        return f"{self.name} ({self.code})"


class PAAConfiguration(BaseAuditModel):
    """Premium Allocation Approach (PAA) Configuration for IFRS 17"""

    # Basic Settings
    default_coverage_period_months = models.PositiveIntegerField(
        default=12,
        help_text="Default coverage period in months for PAA eligibility check"
    )

    auto_detect_from_contract_data = models.BooleanField(
        default=True,
        help_text="Auto-detect coverage period from contract data if available"
    )

    maximum_paa_period_months = models.PositiveIntegerField(  # Renamed for clarity
        default=24,
        help_text="Maximum coverage period (months) for which PAA is automatically allowed without materiality assessment"
    )

    # Liability for Remaining Coverage (LRC) Settings
    lrc_amortization_pattern = models.CharField(  # Renamed and refocused
        max_length=20,
        choices=[
            ('TIME_PROPORTION', 'Time Proportion'),
            ('PREMIUM_PATTERN', 'Premium Receipt Pattern'),
            ('EXPECTED_CLAIMS', 'Expected Claims Pattern'),
            ('CUSTOM', 'Custom Pattern')
        ],
        default='TIME_PROPORTION',
        help_text="Pattern for amortizing the Liability for Remaining Coverage (LRC)"
    )

    # Acquisition Cost Treatment
    acquisition_cost_treatment = models.CharField(
        max_length=30,
        choices=[
            ('DEFER_AMORTIZE', 'Defer and Amortize over Coverage Period'),
            ('IMMEDIATE_EXPENSE', 'Expense when Incurred (Simplified)')
        ],
        default='DEFER_AMORTIZE',
        help_text="Treatment of acquisition costs for LRC calculation"
    )

    # Onerous Contract Test Settings
    onerous_test_frequency = models.CharField(  # Simplified name
        max_length=20,
        choices=[
            ('MONTHLY', 'Monthly'),
            ('QUARTERLY', 'Quarterly'),
            ('ANNUALLY', 'Annual'),
            ('AT_INCEPTION', 'At Inception Only')
        ],
        default='QUARTERLY',
        help_text="Frequency of onerous contract testing for PAA contracts"
    )

    onerous_threshold_ratio = models.DecimalField(  # NEW: Added threshold
        max_digits=8,
        decimal_places=6,
        default=Decimal('1.0'),
        validators=[MinValueValidator(Decimal('0.5')), MaxValueValidator(Decimal('2.0'))],
        help_text="Expected claims to premium ratio threshold for onerous contract detection"
    )

    # Materiality Assessment Settings
    materiality_threshold = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('1000000.00'),
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text="Materiality threshold amount for PAA eligibility assessment (in functional currency)"
    )

    # Liability for Incurred Claims (LIC) Settings - SEPARATE from LRC
    lic_calculation_method = models.CharField(  # Renamed for clarity
        max_length=30,
        choices=[
            ('CHAIN_LADDER', 'Chain Ladder'),
            ('BORNHUETTER_FERGUSON', 'Bornhuetter-Ferguson'),
            ('CAPE_COD', 'Cape Cod'),
            ('EXPECTED_LOSS_RATIO', 'Expected Loss Ratio')
        ],
        default='EXPECTED_LOSS_RATIO',  # More appropriate default for PAA
        help_text="Method for calculating the Liability for Incurred Claims (LIC)"
    )

    # Risk Adjustment Method (for LIC, not LRC)
    risk_adjustment_method = models.CharField(
        max_length=20,
        choices=[
            ('COST_OF_CAPITAL', 'Cost of Capital'),
            ('CONFIDENCE_LEVEL', 'Confidence Level'),
            ('PERCENTAGE_OF_CLAIMS', 'Percentage of Claims'),
            ('EXPLICIT_AMOUNT', 'Explicit Amount')
        ],
        default='PERCENTAGE_OF_CLAIMS',  # More practical default
        help_text="Method for calculating Risk Adjustment for LIC"
    )

    risk_adjustment_percentage = models.DecimalField(  # NEW: More practical than confidence level
        max_digits=5,
        decimal_places=2,
        default=Decimal('5.00'),
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('50.00'))],
        help_text="Percentage of incurred claims to use for risk adjustment (if percentage method)"
    )
    risk_adjustment_level = models.DecimalField(  # NEW: More practical than confidence level
        max_digits=5,
        decimal_places=2,
        default=Decimal('5.00'),
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('100.00'))],
        help_text="Percentage of incurred claims to use for risk adjustment (if percentage method)"
    )

    # Discounting Settings
    apply_discounting = models.BooleanField(
        default=False,
        help_text="Apply discounting to LRC and LIC for contracts with coverage > 12 months"
    )

    discount_rate_curve = models.CharField(
        max_length=20,
        choices=[
            ('TREASURY', 'Treasury Yield Curve'),
            ('ISSUER', 'Issuer Specific Curve'),
            ('PORTFOLIO', 'Portfolio Specific Curve')
        ],
        default='TREASURY',
        help_text="Source of discount rates for liability measurement"
    )

    cost_of_capital_rate = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal('0.06'),
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('0.20'))],
        help_text="Cost of capital rate for interest accretion calculations (as decimal, e.g., 0.06 for 6%)"
    )

    # Automation Options
    auto_evaluate_paa_eligibility = models.BooleanField(
        default=True,
        help_text="Automatically evaluate PAA eligibility for new contracts"
    )

    auto_run_onerous_test = models.BooleanField(
        default=True,
        help_text="Automatically run onerous contract test on new contracts"
    )

    class Meta:
        db_table = 'ifrs17_paa_configuration'
        verbose_name = 'PAA Configuration'
        verbose_name_plural = 'PAA Configurations'

    def __str__(self):
        return f"PAA Configuration - {self.get_lic_calculation_method_display()} Method"