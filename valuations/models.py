"""
Enterprise Valuation Models
Real-world IFRS 17 valuation models with accurate calculations
"""
import re
import uuid
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.core.validators import MinValueValidator
# models.py
from django.db import models
from django.utils import timezone
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from decimal import Decimal

from assumptions.models import AssumptionSet
from core.models import BusinessUnit, Currency
from ifrs17_multitenant.base_model import BaseAuditModel
from .models_base import BaseValuationResult
from insurance_contracts.models import CohortGroup, InsuranceContract

User = get_user_model()


def generate_entry_number():
    """Generate a default entry number for migrations"""
    from datetime import datetime
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    return f"JE-DEFAULT-{timestamp}"


class ValuationRun(BaseAuditModel):
    """Enterprise-grade valuation run with comprehensive tracking"""

    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('INITIALIZING', 'Initializing'),
        ('LOADING_DATA', 'Loading Data'),
        ('CALCULATING_CASHFLOWS', 'Calculating Cash Flows'),
        ('CALCULATING_LRC', 'Calculating LRC'),
        ('CALCULATING_CSM', 'Calculating CSM'),
        ('CALCULATING_RISK_ADJUSTMENT', 'Calculating Risk Adjustment'),
        ('GENERATING_REPORTS', 'Generating Reports'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed'),
        ('CANCELLED', 'Cancelled'),
    ]

    CALCULATION_METHOD_CHOICES = [
        ('DETERMINISTIC', 'Deterministic'),
        ('STOCHASTIC', 'Stochastic Monte Carlo'),
        ('NESTED_STOCHASTIC', 'Nested Stochastic'),
    ]

    # Basic identification
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run_name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    # Valuation parameters
    valuation_date = models.DateField(db_index=True)
    business_unit = models.ForeignKey(BusinessUnit, on_delete=models.PROTECT)
    measurement_period = models.ForeignKey('MeasurementPeriod', blank=True, null=True, on_delete=models.PROTECT)

    # Calculation configuration
    calculation_method = models.CharField(
        max_length=20,
        choices=CALCULATION_METHOD_CHOICES,
        default='DETERMINISTIC'
    )
    monte_carlo_simulations = models.PositiveIntegerField(
        default=1000,
        help_text="Number of Monte Carlo simulations for stochastic calculations"
    )
    confidence_level = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=Decimal('0.99'),
        help_text="Confidence level for risk adjustment calculations"
    )

    # Assumptions
    assumption_set = models.ForeignKey(
        AssumptionSet,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        help_text="Optional assumption set for valuation calculations"
    )

    # Measurement Period (reversed relationship)
    measurement_period = models.ForeignKey(
        'MeasurementPeriod',
        on_delete=models.CASCADE,
        related_name='valuation_runs',
        help_text="Measurement period for this valuation run"
    )

    # Scope
    cohort_groups = models.ManyToManyField(CohortGroup, blank=True)
    include_all_active_contracts = models.BooleanField(default=True)

    # Status and progress
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='PENDING')
    progress_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))]
    )

    # Execution tracking
    start_time = models.DateTimeField(null=True, blank=True)
    end_time = models.DateTimeField(null=True, blank=True)

    # Results summary
    total_contracts_processed = models.PositiveIntegerField(default=0)
    contracts_with_errors = models.PositiveIntegerField(default=0)
    total_lrc = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    total_csm = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    total_risk_adjustment = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    total_lic = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True, help_text="Total Liability for Incurred Claims")

    # Error tracking
    error_log = models.TextField(blank=True)
    has_critical_errors = models.BooleanField(default=False)

    class Meta:
        db_table = 'enterprise_valuation_run'
        ordering = ['-valuation_date', '-created_at']
        indexes = [
            models.Index(fields=['valuation_date', 'status']),
            models.Index(fields=['business_unit', 'valuation_date']),
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f"{self.run_name} - {self.valuation_date}"

    @property
    def run_code(self):
        """Generate a run code based on run name and valuation date"""
        if self.run_name:
            # Take first 3 characters of run name and format valuation date
            name_prefix = self.run_name[:3].upper()
            date_suffix = self.valuation_date.strftime('%Y%m%d') if self.valuation_date else ''
            return f"{name_prefix}-{date_suffix}"
        return f"RUN-{str(self.id)[:8].upper()}"

    @property
    def execution_duration_seconds(self):
        """Calculate execution duration in seconds from start_time and end_time"""
        if self.start_time and self.end_time:
            duration = self.end_time - self.start_time
            return int(duration.total_seconds())
        return None

    @property
    def duration_formatted(self):
        """Return formatted execution duration"""
        if self.execution_duration_seconds:
            hours = self.execution_duration_seconds // 3600
            minutes = (self.execution_duration_seconds % 3600) // 60
            seconds = self.execution_duration_seconds % 60
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return "00:00:00"

    @property
    def is_completed(self):
        return self.status == 'COMPLETED'

    @property
    def is_running(self):
        return self.status not in ['PENDING', 'COMPLETED', 'FAILED', 'CANCELLED']

    def clean(self):
        """Validate model fields for date consistency"""
        super().clean()

        # Ensure valuation_date falls within measurement period dates
        if hasattr(self, 'validate_ifrs17_compliance') and self.measurement_period and self.valuation_date:
            if (self.valuation_date < self.measurement_period.start_date or
                    self.valuation_date > self.measurement_period.end_date):
                from django.core.exceptions import ValidationError
                raise ValidationError({
                    'valuation_date': f'Valuation date must be between {self.measurement_period.start_date} and {self.measurement_period.end_date}'
                })

    def save(self, *args, **kwargs):
        """Custom save method to ensure data integrity"""
        # Validate before saving
        self.clean()
        super().save(*args, **kwargs)

    # IFRS 17 Building Block Approach - Fulfillment Cash Flows (FCF)
    def calculate_present_value_cash_flows(self, contract_group, projection_years=None):
        """
        Calculate Present Value of Future Cash Flows (PVCF) for a contract group
        PVCF = PV(Premiums) - PV(Claims) - PV(Expenses) - PV(Taxes)
        """
        if projection_years is None:
            projection_years = range(1, 31)  # Default 30-year projection

        total_pvcf = Decimal('0.00')

        for year in projection_years:
            # Get discount factor for the year
            discount_factor = self._get_discount_factor(year)

            # Calculate cash flows for the year
            premiums = self._calculate_premium_cash_flows(contract_group, year)
            claims = self._calculate_claim_cash_flows(contract_group, year)
            expenses = self._calculate_expense_cash_flows(contract_group, year)
            taxes = self._calculate_tax_cash_flows(contract_group, year)

            # Net cash flow for the year
            net_cash_flow = premiums - claims - expenses - taxes

            # Present value of year's cash flows
            pv_cash_flow = net_cash_flow * discount_factor
            total_pvcf += pv_cash_flow

        return total_pvcf

    def _get_discount_factor(self, year):
        """
        Get discount factor for a given year based on discount curves
        """
        # Get the appropriate discount curve from assumption set
        discount_curves = self.assumption_set.discount_curves.all()

        if not discount_curves:
            # Default risk-free rate if no curves available
            default_rate = Decimal('0.03')  # 3% default
            return (1 + default_rate) ** (-year)

        # Use the first available discount curve
        discount_curve = discount_curves.first()

        # Get rate for the year (simplified - in practice would interpolate)
        try:
            rate_data = discount_curve.curve_data.get(str(year), '0.03')
            rate = Decimal(str(rate_data))
            return (1 + rate) ** (-year)
        except (ValueError, TypeError):
            # Fallback to 3% if data is invalid
            return (Decimal('1.03')) ** (-year)

    def _calculate_premium_cash_flows(self, contract_group, year):
        """
        Calculate probability-weighted expected premium cash flows for a year
        """
        # Get contracts in the group
        contracts = contract_group.contracts.filter(status='ACTIVE')

        total_premiums = Decimal('0.00')

        for contract in contracts:
            # Calculate survival probability to year
            survival_prob = self._calculate_survival_probability(contract, year)

            # Calculate lapse probability
            lapse_prob = self._calculate_lapse_probability(contract, year)

            # Probability of premium payment (survived and not lapsed)
            payment_prob = survival_prob * (1 - lapse_prob)

            # Expected premium for the year
            if hasattr(contract, 'annual_premium'):
                expected_premium = contract.annual_premium * payment_prob
                total_premiums += expected_premium

        return total_premiums

    def _calculate_claim_cash_flows(self, contract_group, year):
        """
        Calculate probability-weighted expected claim cash flows for a year
        Includes death, surrender, maturity, and annuity payments
        """
        contracts = contract_group.contracts.filter(status='ACTIVE')

        total_claims = Decimal('0.00')

        for contract in contracts:
            # Death claims
            death_prob = self._calculate_death_probability(contract, year)
            if hasattr(contract, 'sum_assured'):
                death_claim = contract.sum_assured * death_prob
                total_claims += death_claim

            # Surrender claims
            surrender_prob = self._calculate_surrender_probability(contract, year)
            surrender_value = self._calculate_surrender_value(contract, year)
            surrender_claim = surrender_value * surrender_prob
            total_claims += surrender_claim

            # Maturity claims
            if self._is_maturity_year(contract, year):
                maturity_prob = self._calculate_survival_probability(contract, year)
                if hasattr(contract, 'maturity_benefit'):
                    maturity_claim = contract.maturity_benefit * maturity_prob
                    total_claims += maturity_claim

            # Annuity payments (for annuity contracts)
            if hasattr(contract, 'annuity_amount') and contract.annuity_amount:
                annuity_prob = self._calculate_survival_probability(contract, year)
                annuity_payment = contract.annuity_amount * annuity_prob
                total_claims += annuity_payment

        return total_claims

    def _calculate_expense_cash_flows(self, contract_group, year):
        """
        Calculate probability-weighted expected expense cash flows for a year
        Includes acquisition, maintenance, and investment management expenses
        """
        contracts = contract_group.contracts.filter(status='ACTIVE')

        total_expenses = Decimal('0.00')

        for contract in contracts:
            # Acquisition expenses (typically in first year only)
            if year == 1:
                acquisition_expense = self._calculate_acquisition_expense(contract)
                total_expenses += acquisition_expense

            # Maintenance expenses (ongoing)
            survival_prob = self._calculate_survival_probability(contract, year)
            lapse_prob = self._calculate_lapse_probability(contract, year)
            active_prob = survival_prob * (1 - lapse_prob)

            maintenance_expense = self._calculate_maintenance_expense(contract, year)
            expected_maintenance = maintenance_expense * active_prob
            total_expenses += expected_maintenance

            # Investment management expenses
            investment_expense = self._calculate_investment_expense(contract, year)
            expected_investment = investment_expense * active_prob
            total_expenses += expected_investment

        return total_expenses

    def _calculate_tax_cash_flows(self, contract_group, year):
        """
        Calculate probability-weighted expected tax cash flows for a year
        """
        # Simplified tax calculation - in practice would be more complex
        # Tax on investment income and profits

        # Get investment income for the year
        investment_income = self._calculate_investment_income(contract_group, year)

        # Apply tax rate (could be from assumptions)
        tax_rate = Decimal('0.25')  # 25% default corporate tax rate

        tax_cash_flow = investment_income * tax_rate

        return tax_cash_flow

    # Helper methods for cash flow calculations
    def _calculate_survival_probability(self, contract, year):
        """
        Calculate survival probability for a contract at a given year
        """
        # Get mortality table from assumption set
        mortality_tables = self.assumption_set.mortality_tables.all()

        if not mortality_tables:
            return Decimal('0.95')  # Default 95% survival

        # Use first available mortality table
        mortality_table = mortality_tables.first()

        # Calculate cumulative survival probability
        # This is simplified - in practice would use actual mortality rates by age/gender
        base_mortality_rate = Decimal('0.01')  # 1% base mortality rate

        # Adjust for contract characteristics
        if hasattr(contract, 'insured_age'):
            age_factor = max(1, contract.insured_age / 50)  # Increase with age
            mortality_rate = base_mortality_rate * age_factor
        else:
            mortality_rate = base_mortality_rate

        # Cumulative survival probability
        survival_prob = (1 - mortality_rate) ** year

        return min(survival_prob, Decimal('1.00'))

    def _calculate_death_probability(self, contract, year):
        """
        Calculate death probability for a contract in a given year
        """
        if year == 1:
            survival_prev = Decimal('1.00')
        else:
            survival_prev = self._calculate_survival_probability(contract, year - 1)

        survival_current = self._calculate_survival_probability(contract, year)

        death_prob = survival_prev - survival_current

        return max(death_prob, Decimal('0.00'))

    def _calculate_lapse_probability(self, contract, year):
        """
        Calculate lapse probability for a contract in a given year
        """
        # Get lapse assumptions from assumption set
        lapse_assumptions = self.assumption_set.lapse_assumptions.all()

        if not lapse_assumptions:
            return Decimal('0.05')  # Default 5% lapse rate

        # Use first available lapse assumption
        lapse_assumption = lapse_assumptions.first()

        # Simplified lapse rate calculation
        base_lapse_rate = Decimal('0.05')  # 5% base lapse rate

        # Adjust for policy year (higher in early years)
        if year <= 2:
            year_factor = Decimal('2.0')
        elif year <= 5:
            year_factor = Decimal('1.5')
        else:
            year_factor = Decimal('1.0')

        lapse_rate = base_lapse_rate * year_factor

        return min(lapse_rate, Decimal('0.50'))  # Cap at 50%

    def _calculate_surrender_probability(self, contract, year):
        """
        Calculate surrender probability (subset of lapse probability)
        """
        lapse_prob = self._calculate_lapse_probability(contract, year)

        # Assume 80% of lapses are surrenders
        surrender_prob = lapse_prob * Decimal('0.80')

        return surrender_prob

    def _calculate_surrender_value(self, contract, year):
        """
        Calculate surrender value for a contract in a given year
        """
        if hasattr(contract, 'sum_assured'):
            # Simplified surrender value calculation
            # In practice would consider reserves, surrender charges, etc.
            base_value = contract.sum_assured

            # Surrender charges (higher in early years)
            if year <= 5:
                surrender_charge_rate = Decimal('0.10') - (Decimal('0.02') * (year - 1))
            else:
                surrender_charge_rate = Decimal('0.00')

            surrender_value = base_value * (1 - surrender_charge_rate)

            return max(surrender_value, Decimal('0.00'))

        return Decimal('0.00')

    def _is_maturity_year(self, contract, year):
        """
        Check if the given year is the maturity year for the contract
        """
        if hasattr(contract, 'policy_term'):
            return year == contract.policy_term
        return False

    def _calculate_acquisition_expense(self, contract):
        """
        Calculate acquisition expenses for a contract
        """
        # Get expense assumptions from assumption set
        expense_assumptions = self.assumption_set.expense_assumptions.all()

        if not expense_assumptions:
            # Default acquisition expense as percentage of premium
            if hasattr(contract, 'annual_premium'):
                return contract.annual_premium * Decimal('0.15')  # 15% of premium
            return Decimal('1000.00')  # Fixed default

        # Use first available expense assumption
        expense_assumption = expense_assumptions.first()

        # Simplified calculation
        if hasattr(contract, 'annual_premium'):
            return contract.annual_premium * Decimal('0.15')
        return Decimal('1000.00')

    def _calculate_maintenance_expense(self, contract, year):
        """
        Calculate maintenance expenses for a contract in a given year
        """
        # Base maintenance expense per policy
        base_expense = Decimal('100.00')

        # Inflation adjustment
        inflation_rate = Decimal('0.03')  # 3% inflation
        inflated_expense = base_expense * ((1 + inflation_rate) ** (year - 1))

        return inflated_expense

    def _calculate_investment_expense(self, contract, year):
        """
        Calculate investment management expenses for a contract in a given year
        """
        # Investment expense as percentage of fund value
        if hasattr(contract, 'fund_value'):
            expense_rate = Decimal('0.01')  # 1% of fund value
            return contract.fund_value * expense_rate

        # Default investment expense
        return Decimal('50.00')

    def _calculate_investment_income(self, contract_group, year):
        """
        Calculate investment income for a contract group in a given year
        """
        # Simplified investment income calculation
        # In practice would consider actual investment portfolio

        contracts = contract_group.contracts.filter(status='ACTIVE')
        total_income = Decimal('0.00')

        for contract in contracts:
            if hasattr(contract, 'fund_value'):
                # Investment return rate
                return_rate = Decimal('0.06')  # 6% return
                income = contract.fund_value * return_rate
                total_income += income

        return total_income

    # IFRS 17 Risk Adjustment Calculations
    def calculate_risk_adjustment(self, contract_group, method='COST_OF_CAPITAL'):
        """
        Calculate Risk Adjustment using specified method
        Methods: COST_OF_CAPITAL, CONFIDENCE_LEVEL, QUANTILE_BASED
        """
        if method == 'COST_OF_CAPITAL':
            return self._calculate_risk_adjustment_cost_of_capital(contract_group)
        elif method == 'CONFIDENCE_LEVEL':
            return self._calculate_risk_adjustment_confidence_level(contract_group)
        elif method == 'QUANTILE_BASED':
            return self._calculate_risk_adjustment_quantile_based(contract_group)
        else:
            # Default to cost of capital method
            return self._calculate_risk_adjustment_cost_of_capital(contract_group)

    def _calculate_risk_adjustment_cost_of_capital(self, contract_group):
        """
        Cost of Capital Method: 6% of regulatory capital requirements
        Risk_Adjustment = 0.06 × Regulatory_Capital
        """
        # Calculate regulatory capital requirements
        regulatory_capital = self._calculate_regulatory_capital(contract_group)

        # Apply 6% cost of capital rate
        cost_of_capital_rate = Decimal('0.06')
        risk_adjustment = regulatory_capital * cost_of_capital_rate

        return risk_adjustment

    def _calculate_risk_adjustment_confidence_level(self, contract_group):
        """
        Confidence Level Method: 75th percentile of loss distributions
        Risk_Adjustment = VaR_75th_percentile - Expected_Claims
        """
        # Calculate expected claims
        expected_claims = self._calculate_expected_claims(contract_group)

        # Calculate 75th percentile of claims distribution
        var_75th_percentile = self._calculate_var_75th_percentile(contract_group)

        # Risk adjustment is the difference
        risk_adjustment = var_75th_percentile - expected_claims

        return max(risk_adjustment, Decimal('0.00'))

    def _calculate_risk_adjustment_quantile_based(self, contract_group):
        """
        Quantile-based Method: Value-at-Risk minus expected value
        Risk_Adjustment = max(0.06 × Regulatory_Capital, VaR_75th_percentile - Expected_Claims)
        """
        # Calculate both methods
        cost_of_capital_ra = self._calculate_risk_adjustment_cost_of_capital(contract_group)
        confidence_level_ra = self._calculate_risk_adjustment_confidence_level(contract_group)

        # Take the maximum of both approaches
        risk_adjustment = max(cost_of_capital_ra, confidence_level_ra)

        return risk_adjustment

    def _calculate_regulatory_capital(self, contract_group):
        """
        Calculate regulatory capital requirements for a contract group
        Simplified calculation based on sum assured and risk factors
        """
        contracts = contract_group.contracts.filter(status='ACTIVE')
        total_capital = Decimal('0.00')

        for contract in contracts:
            if hasattr(contract, 'sum_assured'):
                # Base capital requirement as percentage of sum assured
                base_capital_rate = Decimal('0.04')  # 4% of sum assured
                base_capital = contract.sum_assured * base_capital_rate

                # Risk factors
                mortality_risk_factor = self._get_mortality_risk_factor(contract)
                longevity_risk_factor = self._get_longevity_risk_factor(contract)
                lapse_risk_factor = self._get_lapse_risk_factor(contract)
                expense_risk_factor = self._get_expense_risk_factor(contract)

                # Combined risk factor
                combined_risk_factor = (
                        mortality_risk_factor +
                        longevity_risk_factor +
                        lapse_risk_factor +
                        expense_risk_factor
                )

                # Adjusted capital requirement
                contract_capital = base_capital * combined_risk_factor
                total_capital += contract_capital

        return total_capital

    def _calculate_expected_claims(self, contract_group):
        """
        Calculate expected claims for the entire projection period
        """
        projection_years = range(1, 31)  # 30-year projection
        total_expected_claims = Decimal('0.00')

        for year in projection_years:
            # Get discount factor
            discount_factor = self._get_discount_factor(year)

            # Calculate claims for the year
            year_claims = self._calculate_claim_cash_flows(contract_group, year)

            # Present value of claims
            pv_claims = year_claims * discount_factor
            total_expected_claims += pv_claims

        return total_expected_claims

    def _calculate_var_75th_percentile(self, contract_group):
        """
        Calculate 75th percentile Value-at-Risk for claims
        Simplified approach using standard deviation scaling
        """
        # Calculate expected claims
        expected_claims = self._calculate_expected_claims(contract_group)

        # Estimate standard deviation of claims
        # In practice, this would use Monte Carlo simulation or analytical methods
        claims_volatility = self._estimate_claims_volatility(contract_group)

        # 75th percentile corresponds to approximately 0.674 standard deviations
        # for a normal distribution
        z_score_75th = Decimal('0.674')

        var_75th_percentile = expected_claims + (claims_volatility * z_score_75th)

        return var_75th_percentile

    def _estimate_claims_volatility(self, contract_group):
        """
        Estimate volatility (standard deviation) of claims
        Simplified approach based on contract characteristics
        """
        contracts = contract_group.contracts.filter(status='ACTIVE')
        total_variance = Decimal('0.00')

        for contract in contracts:
            if hasattr(contract, 'sum_assured'):
                # Base volatility as percentage of sum assured
                base_volatility_rate = Decimal('0.15')  # 15% volatility

                # Adjust for contract type and characteristics
                volatility_factor = self._get_volatility_factor(contract)

                contract_volatility = contract.sum_assured * base_volatility_rate * volatility_factor

                # Add to total variance (assuming independence)
                total_variance += contract_volatility ** 2

        # Return standard deviation
        total_volatility = total_variance.sqrt() if total_variance > 0 else Decimal('0.00')

        return total_volatility

    def _get_mortality_risk_factor(self, contract):
        """
        Get mortality risk factor for a contract
        """
        # Base mortality risk factor
        base_factor = Decimal('1.2')

        # Adjust based on contract characteristics
        if hasattr(contract, 'product_type'):
            if contract.product_type in ['TERM_LIFE', 'WHOLE_LIFE']:
                return base_factor * Decimal('1.5')  # Higher mortality risk
            elif contract.product_type in ['ANNUITY']:
                return base_factor * Decimal('0.5')  # Lower mortality risk

        return base_factor

    def _get_longevity_risk_factor(self, contract):
        """
        Get longevity risk factor for a contract
        """
        # Base longevity risk factor
        base_factor = Decimal('1.1')

        # Adjust based on contract characteristics
        if hasattr(contract, 'product_type'):
            if contract.product_type in ['ANNUITY', 'PENSION']:
                return base_factor * Decimal('1.8')  # Higher longevity risk
            elif contract.product_type in ['TERM_LIFE']:
                return base_factor * Decimal('0.3')  # Lower longevity risk

        return base_factor

    def _get_lapse_risk_factor(self, contract):
        """
        Get lapse risk factor for a contract
        """
        # Base lapse risk factor
        base_factor = Decimal('1.3')

        # Adjust based on contract characteristics
        if hasattr(contract, 'policy_term'):
            if contract.policy_term <= 5:
                return base_factor * Decimal('1.5')  # Higher lapse risk for short-term
            elif contract.policy_term >= 20:
                return base_factor * Decimal('0.8')  # Lower lapse risk for long-term

        return base_factor

    def _get_expense_risk_factor(self, contract):
        """
        Get expense risk factor for a contract
        """
        # Base expense risk factor
        base_factor = Decimal('1.15')

        # Adjust based on contract characteristics
        if hasattr(contract, 'distribution_channel'):
            if contract.distribution_channel == 'AGENT':
                return base_factor * Decimal('1.2')  # Higher expense risk
            elif contract.distribution_channel == 'DIRECT':
                return base_factor * Decimal('0.9')  # Lower expense risk

        return base_factor

    def _get_volatility_factor(self, contract):
        """
        Get volatility factor for a contract based on its characteristics
        """
        # Base volatility factor
        base_factor = Decimal('1.0')

        # Adjust based on contract type
        if hasattr(contract, 'product_type'):
            if contract.product_type in ['UNIT_LINKED', 'VARIABLE_ANNUITY']:
                return base_factor * Decimal('2.0')  # Higher volatility
            elif contract.product_type in ['TRADITIONAL_LIFE']:
                return base_factor * Decimal('0.7')  # Lower volatility

        # Adjust based on policy term
        if hasattr(contract, 'policy_term'):
            if contract.policy_term <= 5:
                return base_factor * Decimal('1.3')  # Higher volatility for short-term
            elif contract.policy_term >= 20:
                return base_factor * Decimal('0.8')  # Lower volatility for long-term

        return base_factor

    # IFRS 17 Contractual Service Margin (CSM) Calculations
    def calculate_initial_csm(self, contract_group):
        """
        Calculate Initial CSM for a contract group
        Initial CSM = -min(0, PVCF + Risk_Adjustment)
        If Initial_CSM = 0: Contract is onerous (loss recognized immediately)
        If Initial_CSM > 0: Contract is profitable (margin released over time)
        """
        # Calculate Present Value of Cash Flows
        pvcf = self.calculate_present_value_cash_flows(contract_group)

        # Calculate Risk Adjustment
        risk_adjustment = self.calculate_risk_adjustment(contract_group)

        # Initial CSM calculation
        # If PVCF + Risk_Adjustment is negative, CSM is the absolute value
        # If PVCF + Risk_Adjustment is positive or zero, CSM is zero (onerous contract)
        combined_value = pvcf + risk_adjustment

        if combined_value < 0:
            initial_csm = abs(combined_value)
            is_onerous = False
        else:
            initial_csm = Decimal('0.00')
            is_onerous = True

        return {
            'initial_csm': initial_csm,
            'is_onerous': is_onerous,
            'pvcf': pvcf,
            'risk_adjustment': risk_adjustment,
            'combined_value': combined_value
        }

    def calculate_csm_release_pattern(self, contract_group, opening_csm, projection_years=None):
        """
        Calculate CSM release pattern based on coverage units
        CSM is released over the coverage period based on the pattern of coverage units
        """
        if projection_years is None:
            projection_years = range(1, 31)  # Default 30-year projection

        # Calculate coverage units for each period
        coverage_units = self._calculate_coverage_units(contract_group, projection_years)

        # Calculate total coverage units
        total_coverage_units = sum(coverage_units.values())

        if total_coverage_units == 0:
            return {year: Decimal('0.00') for year in projection_years}

        # Calculate CSM release for each period
        csm_releases = {}
        remaining_csm = opening_csm

        for year in projection_years:
            if remaining_csm <= 0:
                csm_releases[year] = Decimal('0.00')
                continue

            # Calculate release rate for this period
            period_coverage_units = coverage_units.get(year, Decimal('0.00'))
            release_rate = period_coverage_units / total_coverage_units

            # Calculate CSM release for this period
            csm_release = opening_csm * release_rate
            csm_releases[year] = csm_release

            # Update remaining CSM
            remaining_csm -= csm_release

        return csm_releases

    def _calculate_coverage_units(self, contract_group, projection_years):
        """
        Calculate coverage units for each projection period
        Coverage units represent the quantity of coverage provided in each period
        """
        coverage_units = {}

        for year in projection_years:
            period_coverage_units = Decimal('0.00')

            contracts = contract_group.contracts.filter(status='ACTIVE')

            for contract in contracts:
                # Calculate coverage units for this contract in this period
                contract_coverage_units = self._calculate_contract_coverage_units(
                    contract, year
                )
                period_coverage_units += contract_coverage_units

            coverage_units[year] = period_coverage_units

        return coverage_units

    def _calculate_contract_coverage_units(self, contract, year):
        """
        Calculate coverage units for a single contract in a given year
        Coverage units = sum_assured × expected_claims × time_value
        """
        # Check if contract is still active in this year
        survival_prob = self._calculate_survival_probability(contract, year)
        lapse_prob = self._calculate_lapse_probability(contract, year)
        active_prob = survival_prob * (1 - lapse_prob)

        if active_prob <= 0:
            return Decimal('0.00')

        # Base coverage units calculation
        coverage_units = Decimal('0.00')

        if hasattr(contract, 'sum_assured'):
            # Sum assured component
            sum_assured_component = contract.sum_assured * active_prob

            # Expected claims component
            expected_claims_component = self._calculate_expected_claims_for_contract(
                contract, year
            )

            # Time value component (weight by period length)
            time_value_component = Decimal('1.0')  # Assuming annual periods

            # Combined coverage units
            coverage_units = (
                    sum_assured_component *
                    expected_claims_component *
                    time_value_component
            )

        return max(coverage_units, Decimal('0.00'))

    def _calculate_expected_claims_for_contract(self, contract, year):
        """
        Calculate expected claims for a single contract in a given year
        Used in coverage units calculation
        """
        total_expected_claims = Decimal('0.00')

        # Death claims
        death_prob = self._calculate_death_probability(contract, year)
        if hasattr(contract, 'sum_assured'):
            death_claim = contract.sum_assured * death_prob
            total_expected_claims += death_claim

        # Surrender claims
        surrender_prob = self._calculate_surrender_probability(contract, year)
        surrender_value = self._calculate_surrender_value(contract, year)
        surrender_claim = surrender_value * surrender_prob
        total_expected_claims += surrender_claim

        # Maturity claims
        if self._is_maturity_year(contract, year):
            maturity_prob = self._calculate_survival_probability(contract, year)
            if hasattr(contract, 'maturity_benefit'):
                maturity_claim = contract.maturity_benefit * maturity_prob
                total_expected_claims += maturity_claim

        # Annuity payments
        if hasattr(contract, 'annuity_amount') and contract.annuity_amount:
            annuity_prob = self._calculate_survival_probability(contract, year)
            annuity_payment = contract.annuity_amount * annuity_prob
            total_expected_claims += annuity_payment

        return total_expected_claims

    def calculate_csm_subsequent_measurement(self, contract_group, opening_csm,
                                             actual_experience, assumption_changes):
        """
        Calculate CSM subsequent measurement including:
        - CSM release for services provided
        - Adjustments for changes in estimates
        - Experience adjustments
        """
        # Calculate CSM release for current period
        csm_releases = self.calculate_csm_release_pattern(
            contract_group, opening_csm, [1]  # Current period only
        )
        current_period_release = csm_releases.get(1, Decimal('0.00'))

        # Calculate adjustments for changes in future cash flows
        future_cf_adjustments = self._calculate_future_cashflow_adjustments(
            contract_group, assumption_changes
        )

        # Calculate experience adjustments (only affect P&L, not CSM for most items)
        experience_adjustments = self._calculate_experience_adjustments(
            contract_group, actual_experience
        )

        # Calculate closing CSM
        closing_csm = (
                opening_csm -
                current_period_release +
                future_cf_adjustments['csm_adjustment']
        )

        # Ensure CSM doesn't go negative
        closing_csm = max(closing_csm, Decimal('0.00'))

        return {
            'opening_csm': opening_csm,
            'csm_release': current_period_release,
            'future_cf_adjustments': future_cf_adjustments,
            'experience_adjustments': experience_adjustments,
            'closing_csm': closing_csm
        }

    def _calculate_future_cashflow_adjustments(self, contract_group, assumption_changes):
        """
        Calculate adjustments to CSM for changes in future cash flow estimates
        """
        # Calculate impact of assumption changes on future cash flows
        base_pvcf = self.calculate_present_value_cash_flows(contract_group)

        # Apply assumption changes and recalculate
        # This is simplified - in practice would apply specific assumption changes
        adjusted_pvcf = base_pvcf  # Placeholder for actual calculation

        # Calculate the difference
        pvcf_change = adjusted_pvcf - base_pvcf

        # For profitable contracts, changes in future cash flows adjust CSM
        # For onerous contracts, unfavorable changes go to P&L immediately
        csm_adjustment = Decimal('0.00')
        pl_adjustment = Decimal('0.00')

        if pvcf_change < 0:  # Unfavorable change (higher outflows/lower inflows)
            # Check if contract is onerous
            initial_csm_data = self.calculate_initial_csm(contract_group)
            if initial_csm_data['is_onerous']:
                pl_adjustment = abs(pvcf_change)  # Goes to P&L
            else:
                csm_adjustment = abs(pvcf_change)  # Increases CSM
        else:  # Favorable change
            csm_adjustment = -pvcf_change  # Decreases CSM

        return {
            'pvcf_change': pvcf_change,
            'csm_adjustment': csm_adjustment,
            'pl_adjustment': pl_adjustment
        }

    def _calculate_experience_adjustments(self, contract_group, actual_experience):
        """
        Calculate experience adjustments for actual vs expected variances
        Most experience adjustments go to P&L, not CSM
        """
        adjustments = {
            'claims_experience': Decimal('0.00'),
            'expense_experience': Decimal('0.00'),
            'lapse_experience': Decimal('0.00'),
            'investment_experience': Decimal('0.00')
        }

        # Claims experience variance
        if 'actual_claims' in actual_experience:
            expected_claims = self._calculate_expected_claims(contract_group)
            actual_claims = actual_experience['actual_claims']
            adjustments['claims_experience'] = expected_claims - actual_claims

        # Expense experience variance
        if 'actual_expenses' in actual_experience:
            expected_expenses = self._calculate_expected_expenses(contract_group)
            actual_expenses = actual_experience['actual_expenses']
            adjustments['expense_experience'] = expected_expenses - actual_expenses

        # Lapse experience variance
        if 'actual_lapses' in actual_experience:
            expected_lapses = self._calculate_expected_lapses(contract_group)
            actual_lapses = actual_experience['actual_lapses']
            adjustments['lapse_experience'] = expected_lapses - actual_lapses

        # Investment experience variance
        if 'actual_investment_return' in actual_experience:
            expected_return = self._calculate_expected_investment_return(contract_group)
            actual_return = actual_experience['actual_investment_return']
            adjustments['investment_experience'] = actual_return - expected_return

        return adjustments

    def _calculate_expected_expenses(self, contract_group):
        """
        Calculate expected expenses for the current period
        """
        return self._calculate_expense_cash_flows(contract_group, 1)

    def _calculate_expected_lapses(self, contract_group):
        """
        Calculate expected lapses for the current period
        """
        contracts = contract_group.contracts.filter(status='ACTIVE')
        total_expected_lapses = Decimal('0.00')

        for contract in contracts:
            lapse_prob = self._calculate_lapse_probability(contract, 1)
            if hasattr(contract, 'sum_assured'):
                expected_lapse_amount = contract.sum_assured * lapse_prob
                total_expected_lapses += expected_lapse_amount

        return total_expected_lapses

    def _calculate_expected_investment_return(self, contract_group):
        """
        Calculate expected investment return for the current period
        """
        return self._calculate_investment_income(contract_group, 1)

    # IFRS 17 Experience Adjustment Tracking and Variance Analysis
    def track_experience_adjustments(self, contract_group, period_start, period_end):
        """
        Track and analyze experience adjustments over a reporting period
        Returns detailed variance analysis for claims, expenses, lapses, and investment returns
        """
        # Get actual experience data for the period
        actual_experience = self._get_actual_experience_data(
            contract_group, period_start, period_end
        )

        # Get expected values for the same period
        expected_values = self._get_expected_values_for_period(
            contract_group, period_start, period_end
        )

        # Calculate variances
        variance_analysis = self._perform_variance_analysis(
            actual_experience, expected_values
        )

        # Determine P&L and CSM impacts
        impact_analysis = self._analyze_experience_impact(
            contract_group, variance_analysis
        )

        return {
            'period_start': period_start,
            'period_end': period_end,
            'actual_experience': actual_experience,
            'expected_values': expected_values,
            'variance_analysis': variance_analysis,
            'impact_analysis': impact_analysis
        }

    def _get_actual_experience_data(self, contract_group, period_start, period_end):
        """
        Retrieve actual experience data for the reporting period
        This would typically come from claims systems, expense tracking, etc.
        """
        # In practice, this would query actual data from various systems
        # For now, returning structure with placeholder values
        return {
            'actual_claims': {
                'death_claims': Decimal('0.00'),
                'surrender_claims': Decimal('0.00'),
                'maturity_claims': Decimal('0.00'),
                'annuity_payments': Decimal('0.00'),
                'total_claims': Decimal('0.00')
            },
            'actual_expenses': {
                'acquisition_expenses': Decimal('0.00'),
                'maintenance_expenses': Decimal('0.00'),
                'investment_expenses': Decimal('0.00'),
                'total_expenses': Decimal('0.00')
            },
            'actual_lapses': {
                'lapse_count': 0,
                'lapse_amount': Decimal('0.00'),
                'lapse_rate': Decimal('0.00')
            },
            'actual_investment_returns': {
                'bond_returns': Decimal('0.00'),
                'equity_returns': Decimal('0.00'),
                'property_returns': Decimal('0.00'),
                'total_returns': Decimal('0.00')
            },
            'actual_new_business': {
                'policies_issued': 0,
                'premiums_collected': Decimal('0.00'),
                'sum_assured_issued': Decimal('0.00')
            }
        }

    def _get_expected_values_for_period(self, contract_group, period_start, period_end):
        """
        Calculate expected values for the reporting period based on assumptions
        """
        # Calculate expected claims
        expected_claims = self._calculate_expected_claims_detailed(contract_group)

        # Calculate expected expenses
        expected_expenses = self._calculate_expected_expenses_detailed(contract_group)

        # Calculate expected lapses
        expected_lapses = self._calculate_expected_lapses_detailed(contract_group)

        # Calculate expected investment returns
        expected_returns = self._calculate_expected_investment_returns_detailed(contract_group)

        return {
            'expected_claims': expected_claims,
            'expected_expenses': expected_expenses,
            'expected_lapses': expected_lapses,
            'expected_investment_returns': expected_returns
        }

    def _calculate_expected_claims_detailed(self, contract_group):
        """
        Calculate detailed expected claims breakdown
        """
        contracts = contract_group.contracts.filter(status='ACTIVE')

        expected_claims = {
            'death_claims': Decimal('0.00'),
            'surrender_claims': Decimal('0.00'),
            'maturity_claims': Decimal('0.00'),
            'annuity_payments': Decimal('0.00'),
            'total_claims': Decimal('0.00')
        }

        for contract in contracts:
            # Death claims
            death_prob = self._calculate_death_probability(contract, 1)
            if hasattr(contract, 'sum_assured'):
                death_claim = contract.sum_assured * death_prob
                expected_claims['death_claims'] += death_claim

            # Surrender claims
            surrender_prob = self._calculate_surrender_probability(contract, 1)
            surrender_value = self._calculate_surrender_value(contract, 1)
            surrender_claim = surrender_value * surrender_prob
            expected_claims['surrender_claims'] += surrender_claim

            # Maturity claims
            if self._is_maturity_year(contract, 1):
                survival_prob = self._calculate_survival_probability(contract, 1)
                if hasattr(contract, 'maturity_benefit'):
                    maturity_claim = contract.maturity_benefit * survival_prob
                    expected_claims['maturity_claims'] += maturity_claim

            # Annuity payments
            if hasattr(contract, 'annuity_amount') and contract.annuity_amount:
                survival_prob = self._calculate_survival_probability(contract, 1)
                annuity_payment = contract.annuity_amount * survival_prob
                expected_claims['annuity_payments'] += annuity_payment

        # Calculate total
        expected_claims['total_claims'] = sum([
            expected_claims['death_claims'],
            expected_claims['surrender_claims'],
            expected_claims['maturity_claims'],
            expected_claims['annuity_payments']
        ])

        return expected_claims

    def _calculate_expected_expenses_detailed(self, contract_group):
        """
        Calculate detailed expected expenses breakdown
        """
        contracts = contract_group.contracts.filter(status='ACTIVE')

        expected_expenses = {
            'acquisition_expenses': Decimal('0.00'),
            'maintenance_expenses': Decimal('0.00'),
            'investment_expenses': Decimal('0.00'),
            'total_expenses': Decimal('0.00')
        }

        for contract in contracts:
            # Acquisition expenses (typically for new business only)
            if hasattr(contract, 'acquisition_expense_rate'):
                if hasattr(contract, 'annual_premium'):
                    acq_expense = contract.annual_premium * contract.acquisition_expense_rate
                    expected_expenses['acquisition_expenses'] += acq_expense

            # Maintenance expenses
            if hasattr(contract, 'maintenance_expense_rate'):
                if hasattr(contract, 'annual_premium'):
                    maint_expense = contract.annual_premium * contract.maintenance_expense_rate
                    expected_expenses['maintenance_expenses'] += maint_expense

            # Investment management expenses
            if hasattr(contract, 'investment_expense_rate'):
                if hasattr(contract, 'fund_value'):
                    inv_expense = contract.fund_value * contract.investment_expense_rate
                    expected_expenses['investment_expenses'] += inv_expense

        # Calculate total
        expected_expenses['total_expenses'] = sum([
            expected_expenses['acquisition_expenses'],
            expected_expenses['maintenance_expenses'],
            expected_expenses['investment_expenses']
        ])

        return expected_expenses

    def _calculate_expected_lapses_detailed(self, contract_group):
        """
        Calculate detailed expected lapses breakdown
        """
        contracts = contract_group.contracts.filter(status='ACTIVE')

        expected_lapses = {
            'lapse_count': 0,
            'lapse_amount': Decimal('0.00'),
            'lapse_rate': Decimal('0.00')
        }

        total_policies = contracts.count()
        total_sum_assured = Decimal('0.00')

        for contract in contracts:
            lapse_prob = self._calculate_lapse_probability(contract, 1)

            # Expected lapse count
            expected_lapses['lapse_count'] += lapse_prob

            # Expected lapse amount
            if hasattr(contract, 'sum_assured'):
                lapse_amount = contract.sum_assured * lapse_prob
                expected_lapses['lapse_amount'] += lapse_amount
                total_sum_assured += contract.sum_assured

        # Calculate overall lapse rate
        if total_policies > 0:
            expected_lapses['lapse_rate'] = expected_lapses['lapse_count'] / total_policies

        return expected_lapses

    def _calculate_expected_investment_returns_detailed(self, contract_group):
        """
        Calculate detailed expected investment returns breakdown
        """
        # This would typically use the investment strategy and market assumptions
        # For now, using simplified calculation

        expected_returns = {
            'bond_returns': Decimal('0.00'),
            'equity_returns': Decimal('0.00'),
            'property_returns': Decimal('0.00'),
            'total_returns': Decimal('0.00')
        }

        # Get investment allocation (simplified)
        total_assets = self._get_total_assets_for_group(contract_group)

        # Apply expected return rates by asset class
        bond_allocation = Decimal('0.60')  # 60% bonds
        equity_allocation = Decimal('0.30')  # 30% equities
        property_allocation = Decimal('0.10')  # 10% property

        bond_return_rate = Decimal('0.04')  # 4% expected return
        equity_return_rate = Decimal('0.08')  # 8% expected return
        property_return_rate = Decimal('0.06')  # 6% expected return

        expected_returns['bond_returns'] = total_assets * bond_allocation * bond_return_rate
        expected_returns['equity_returns'] = total_assets * equity_allocation * equity_return_rate
        expected_returns['property_returns'] = total_assets * property_allocation * property_return_rate

        expected_returns['total_returns'] = sum([
            expected_returns['bond_returns'],
            expected_returns['equity_returns'],
            expected_returns['property_returns']
        ])

        return expected_returns

    def _get_total_assets_for_group(self, contract_group):
        """
        Calculate total assets backing the contract group
        """
        contracts = contract_group.contracts.filter(status='ACTIVE')
        total_assets = Decimal('0.00')

        for contract in contracts:
            if hasattr(contract, 'fund_value'):
                total_assets += contract.fund_value
            elif hasattr(contract, 'mathematical_reserve'):
                total_assets += contract.mathematical_reserve

        return total_assets

    def _perform_variance_analysis(self, actual_experience, expected_values):
        """
        Perform detailed variance analysis between actual and expected values
        """
        variance_analysis = {
            'claims_variances': {},
            'expense_variances': {},
            'lapse_variances': {},
            'investment_variances': {},
            'summary': {}
        }

        # Claims variances
        actual_claims = actual_experience['actual_claims']
        expected_claims = expected_values['expected_claims']

        for claim_type in actual_claims.keys():
            actual_val = actual_claims[claim_type]
            expected_val = expected_claims.get(claim_type, Decimal('0.00'))
            variance = actual_val - expected_val
            variance_pct = (variance / expected_val * 100) if expected_val != 0 else Decimal('0.00')

            variance_analysis['claims_variances'][claim_type] = {
                'actual': actual_val,
                'expected': expected_val,
                'variance': variance,
                'variance_percentage': variance_pct,
                'favorable': variance <= 0  # Lower claims are favorable
            }

        # Expense variances
        actual_expenses = actual_experience['actual_expenses']
        expected_expenses = expected_values['expected_expenses']

        for expense_type in actual_expenses.keys():
            actual_val = actual_expenses[expense_type]
            expected_val = expected_expenses.get(expense_type, Decimal('0.00'))
            variance = actual_val - expected_val
            variance_pct = (variance / expected_val * 100) if expected_val != 0 else Decimal('0.00')

            variance_analysis['expense_variances'][expense_type] = {
                'actual': actual_val,
                'expected': expected_val,
                'variance': variance,
                'variance_percentage': variance_pct,
                'favorable': variance <= 0  # Lower expenses are favorable
            }

        # Lapse variances
        actual_lapses = actual_experience['actual_lapses']
        expected_lapses = expected_values['expected_lapses']

        lapse_rate_variance = actual_lapses['lapse_rate'] - expected_lapses['lapse_rate']
        lapse_amount_variance = actual_lapses['lapse_amount'] - expected_lapses['lapse_amount']

        variance_analysis['lapse_variances'] = {
            'lapse_rate': {
                'actual': actual_lapses['lapse_rate'],
                'expected': expected_lapses['lapse_rate'],
                'variance': lapse_rate_variance,
                'favorable': abs(lapse_rate_variance) <= Decimal('0.01')  # Within 1% is favorable
            },
            'lapse_amount': {
                'actual': actual_lapses['lapse_amount'],
                'expected': expected_lapses['lapse_amount'],
                'variance': lapse_amount_variance,
                'favorable': abs(lapse_amount_variance) <= expected_lapses['lapse_amount'] * Decimal('0.1')
            }
        }

        # Investment variances
        actual_returns = actual_experience['actual_investment_returns']
        expected_returns = expected_values['expected_investment_returns']

        for return_type in actual_returns.keys():
            actual_val = actual_returns[return_type]
            expected_val = expected_returns.get(return_type, Decimal('0.00'))
            variance = actual_val - expected_val
            variance_pct = (variance / expected_val * 100) if expected_val != 0 else Decimal('0.00')

            variance_analysis['investment_variances'][return_type] = {
                'actual': actual_val,
                'expected': expected_val,
                'variance': variance,
                'variance_percentage': variance_pct,
                'favorable': variance >= 0  # Higher returns are favorable
            }

        # Summary statistics
        total_claims_variance = variance_analysis['claims_variances']['total_claims']['variance']
        total_expense_variance = variance_analysis['expense_variances']['total_expenses']['variance']
        total_investment_variance = variance_analysis['investment_variances']['total_returns']['variance']

        variance_analysis['summary'] = {
            'total_claims_variance': total_claims_variance,
            'total_expense_variance': total_expense_variance,
            'total_investment_variance': total_investment_variance,
            'net_experience_variance': total_investment_variance - total_claims_variance - total_expense_variance
        }

        return variance_analysis

    def _analyze_experience_impact(self, contract_group, variance_analysis):
        """
        Analyze the impact of experience variances on P&L and CSM
        """
        impact_analysis = {
            'pl_impact': {
                'claims_experience': Decimal('0.00'),
                'expense_experience': Decimal('0.00'),
                'lapse_experience': Decimal('0.00'),
                'investment_experience': Decimal('0.00'),
                'total_pl_impact': Decimal('0.00')
            },
            'csm_impact': {
                'assumption_changes': Decimal('0.00'),
                'model_refinements': Decimal('0.00'),
                'total_csm_impact': Decimal('0.00')
            },
            'risk_adjustment_impact': {
                'uncertainty_changes': Decimal('0.00'),
                'confidence_level_changes': Decimal('0.00'),
                'total_ra_impact': Decimal('0.00')
            }
        }

        # Most experience variances go to P&L immediately
        summary = variance_analysis['summary']

        # Claims experience impact (unfavorable = negative P&L impact)
        impact_analysis['pl_impact']['claims_experience'] = -summary['total_claims_variance']

        # Expense experience impact (unfavorable = negative P&L impact)
        impact_analysis['pl_impact']['expense_experience'] = -summary['total_expense_variance']

        # Investment experience impact (favorable = positive P&L impact)
        impact_analysis['pl_impact']['investment_experience'] = summary['total_investment_variance']

        # Lapse experience impact (depends on profitability of lapsed contracts)
        lapse_variance = variance_analysis['lapse_variances']['lapse_amount']['variance']
        # Simplified: assume average impact
        impact_analysis['pl_impact']['lapse_experience'] = lapse_variance * Decimal('0.1')

        # Total P&L impact
        impact_analysis['pl_impact']['total_pl_impact'] = sum([
            impact_analysis['pl_impact']['claims_experience'],
            impact_analysis['pl_impact']['expense_experience'],
            impact_analysis['pl_impact']['lapse_experience'],
            impact_analysis['pl_impact']['investment_experience']
        ])

        # CSM impact (only for changes in future expectations, not current period experience)
        # This would be calculated based on assumption changes, not experience variances
        # For now, setting to zero as experience variances typically don't affect CSM directly

        return impact_analysis

    def generate_experience_variance_report(self, contract_group, period_start, period_end):
        """
        Generate a comprehensive experience variance report
        """
        # Get experience tracking data
        experience_data = self.track_experience_adjustments(
            contract_group, period_start, period_end
        )

        # Format report
        report = {
            'report_title': f'Experience Variance Analysis - {period_start} to {period_end}',
            'contract_group': str(contract_group),
            'reporting_period': {
                'start_date': period_start,
                'end_date': period_end
            },
            'executive_summary': self._create_executive_summary(experience_data),
            'detailed_analysis': experience_data,
            'recommendations': self._generate_recommendations(experience_data),
            'generated_at': timezone.now()
        }

        return report

    def _create_executive_summary(self, experience_data):
        """
        Create executive summary of experience variances
        """
        variance_analysis = experience_data['variance_analysis']
        impact_analysis = experience_data['impact_analysis']

        summary = variance_analysis['summary']

        return {
            'net_experience_variance': summary['net_experience_variance'],
            'total_pl_impact': impact_analysis['pl_impact']['total_pl_impact'],
            'key_drivers': self._identify_key_variance_drivers(variance_analysis),
            'materiality_assessment': self._assess_materiality(impact_analysis),
            'overall_assessment': self._provide_overall_assessment(summary)
        }

    def _identify_key_variance_drivers(self, variance_analysis):
        """
        Identify the key drivers of experience variances
        """
        drivers = []

        # Check claims variances
        for claim_type, variance_data in variance_analysis['claims_variances'].items():
            if abs(variance_data['variance']) > Decimal('10000'):  # Material threshold
                drivers.append({
                    'category': 'Claims',
                    'type': claim_type,
                    'variance': variance_data['variance'],
                    'impact': 'Unfavorable' if variance_data['variance'] > 0 else 'Favorable'
                })

        # Check expense variances
        for expense_type, variance_data in variance_analysis['expense_variances'].items():
            if abs(variance_data['variance']) > Decimal('5000'):  # Material threshold
                drivers.append({
                    'category': 'Expenses',
                    'type': expense_type,
                    'variance': variance_data['variance'],
                    'impact': 'Unfavorable' if variance_data['variance'] > 0 else 'Favorable'
                })

        # Check investment variances
        for return_type, variance_data in variance_analysis['investment_variances'].items():
            if abs(variance_data['variance']) > Decimal('15000'):  # Material threshold
                drivers.append({
                    'category': 'Investment Returns',
                    'type': return_type,
                    'variance': variance_data['variance'],
                    'impact': 'Favorable' if variance_data['variance'] > 0 else 'Unfavorable'
                })

        return drivers

    def _assess_materiality(self, impact_analysis):
        """
        Assess the materiality of experience variances
        """
        total_impact = abs(impact_analysis['pl_impact']['total_pl_impact'])

        if total_impact > Decimal('100000'):
            return 'High - Requires immediate attention'
        elif total_impact > Decimal('50000'):
            return 'Medium - Monitor closely'
        elif total_impact > Decimal('10000'):
            return 'Low - Normal variance range'
        else:
            return 'Minimal - Within expected tolerance'

    def _provide_overall_assessment(self, summary):
        """
        Provide overall assessment of experience
        """
        net_variance = summary['net_experience_variance']

        if net_variance > Decimal('50000'):
            return 'Favorable experience - Better than expected performance'
        elif net_variance < Decimal('-50000'):
            return 'Unfavorable experience - Worse than expected performance'
        else:
            return 'Experience in line with expectations'

    def _generate_recommendations(self, experience_data):
        """
        Generate recommendations based on experience analysis
        """
        recommendations = []

        variance_analysis = experience_data['variance_analysis']

        # Claims recommendations
        claims_variance = variance_analysis['summary']['total_claims_variance']
        if claims_variance > Decimal('25000'):
            recommendations.append({
                'category': 'Claims Management',
                'priority': 'High',
                'recommendation': 'Review claims processes and consider tightening underwriting standards',
                'rationale': f'Claims exceeded expectations by {claims_variance}'
            })

        # Expense recommendations
        expense_variance = variance_analysis['summary']['total_expense_variance']
        if expense_variance > Decimal('10000'):
            recommendations.append({
                'category': 'Expense Management',
                'priority': 'Medium',
                'recommendation': 'Implement cost control measures and review expense allocation',
                'rationale': f'Expenses exceeded budget by {expense_variance}'
            })

        # Investment recommendations
        investment_variance = variance_analysis['summary']['total_investment_variance']
        if investment_variance < Decimal('-20000'):
            recommendations.append({
                'category': 'Investment Strategy',
                'priority': 'High',
                'recommendation': 'Review investment strategy and consider portfolio rebalancing',
                'rationale': f'Investment returns fell short by {abs(investment_variance)}'
            })

        return recommendations

    # IFRS 17 Subsequent Measurement and Actual vs Expected Analysis
    def perform_subsequent_measurement(self, contract_group, measurement_date,
                                       previous_measurement_date=None):
        """
        Perform complete IFRS 17 subsequent measurement including:
        - Liability for Remaining Coverage (LRC)
        - Liability for Incurred Claims (LIC)
        - CSM movement analysis
        - Risk adjustment changes
        """
        # Get opening balances
        opening_balances = self._get_opening_balances(
            contract_group, previous_measurement_date
        )

        # Calculate current period cash flows
        current_period_cashflows = self._calculate_current_period_cashflows(
            contract_group, measurement_date
        )

        # Calculate experience adjustments
        experience_adjustments = self._calculate_period_experience_adjustments(
            contract_group, measurement_date
        )

        # Calculate assumption changes impact
        assumption_changes = self._calculate_assumption_changes_impact(
            contract_group, measurement_date
        )

        # Calculate CSM movements
        csm_movements = self._calculate_csm_movements(
            contract_group, opening_balances, experience_adjustments, assumption_changes
        )

        # Calculate risk adjustment movements
        ra_movements = self._calculate_risk_adjustment_movements(
            contract_group, opening_balances, experience_adjustments, assumption_changes
        )

        # Calculate closing balances
        closing_balances = self._calculate_closing_balances(
            opening_balances, current_period_cashflows,
            experience_adjustments, assumption_changes,
            csm_movements, ra_movements
        )

        return {
            'measurement_date': measurement_date,
            'opening_balances': opening_balances,
            'current_period_cashflows': current_period_cashflows,
            'experience_adjustments': experience_adjustments,
            'assumption_changes': assumption_changes,
            'csm_movements': csm_movements,
            'risk_adjustment_movements': ra_movements,
            'closing_balances': closing_balances,
            'profit_loss_impact': self._calculate_pl_impact(
                experience_adjustments, csm_movements, ra_movements
            )
        }

    def _get_opening_balances(self, contract_group, previous_measurement_date):
        """
        Get opening balances for the measurement period
        """
        # In practice, this would retrieve from previous period's closing balances
        return {
            'lrc_excluding_csm': Decimal('0.00'),  # Liability for Remaining Coverage excluding CSM
            'csm': Decimal('0.00'),  # Contractual Service Margin
            'risk_adjustment_lrc': Decimal('0.00'),  # Risk Adjustment for LRC
            'lic': Decimal('0.00'),  # Liability for Incurred Claims
            'risk_adjustment_lic': Decimal('0.00'),  # Risk Adjustment for LIC
            'total_insurance_liability': Decimal('0.00')
        }

    def _calculate_current_period_cashflows(self, contract_group, measurement_date):
        """
        Calculate actual cash flows for the current measurement period
        """
        return {
            'premiums_received': Decimal('0.00'),
            'claims_paid': Decimal('0.00'),
            'expenses_incurred': Decimal('0.00'),
            'investment_income': Decimal('0.00'),
            'net_cashflows': Decimal('0.00')
        }

    def _calculate_period_experience_adjustments(self, contract_group, measurement_date):
        """
        Calculate experience adjustments for the current period
        """
        # Get period start date (previous measurement date)
        period_start = measurement_date.replace(month=1, day=1)  # Simplified to year start

        # Track experience adjustments for the period
        experience_data = self.track_experience_adjustments(
            contract_group, period_start, measurement_date
        )

        return {
            'claims_experience': experience_data['impact_analysis']['pl_impact']['claims_experience'],
            'expense_experience': experience_data['impact_analysis']['pl_impact']['expense_experience'],
            'lapse_experience': experience_data['impact_analysis']['pl_impact']['lapse_experience'],
            'investment_experience': experience_data['impact_analysis']['pl_impact']['investment_experience'],
            'total_experience_adjustment': experience_data['impact_analysis']['pl_impact']['total_pl_impact']
        }

    def _calculate_assumption_changes_impact(self, contract_group, measurement_date):
        """
        Calculate impact of changes in assumptions on future cash flows
        """
        # This would compare current assumptions with previous period assumptions
        # and calculate the impact on future cash flows

        return {
            'mortality_assumption_change': Decimal('0.00'),
            'lapse_assumption_change': Decimal('0.00'),
            'expense_assumption_change': Decimal('0.00'),
            'discount_rate_change': Decimal('0.00'),
            'total_assumption_impact': Decimal('0.00'),
            'csm_adjustment': Decimal('0.00'),  # Amount that adjusts CSM
            'pl_adjustment': Decimal('0.00')  # Amount that goes to P&L (for onerous contracts)
        }

    def _calculate_csm_movements(self, contract_group, opening_balances,
                                 experience_adjustments, assumption_changes):
        """
        Calculate all CSM movements for the period
        """
        opening_csm = opening_balances['csm']

        # CSM release for services provided
        csm_release = self._calculate_csm_release_for_period(contract_group)

        # CSM adjustments for assumption changes
        csm_assumption_adjustment = assumption_changes['csm_adjustment']

        # Interest accretion on CSM
        csm_interest_accretion = self._calculate_csm_interest_accretion(
            opening_csm, contract_group
        )

        # Calculate closing CSM
        closing_csm = (
                opening_csm +
                csm_assumption_adjustment +
                csm_interest_accretion -
                csm_release
        )

        # Ensure CSM doesn't go negative
        closing_csm = max(closing_csm, Decimal('0.00'))

        return {
            'opening_csm': opening_csm,
            'csm_release': csm_release,
            'csm_assumption_adjustment': csm_assumption_adjustment,
            'csm_interest_accretion': csm_interest_accretion,
            'closing_csm': closing_csm,
            'csm_movement': closing_csm - opening_csm
        }

    def _calculate_csm_release_for_period(self, contract_group):
        """
        Calculate CSM release for the current period based on coverage units
        """
        # This would use the coverage units approach
        # For now, using simplified calculation

        contracts = contract_group.contracts.filter(status='ACTIVE')
        total_release = Decimal('0.00')

        for contract in contracts:
            if hasattr(contract, 'csm_balance') and contract.csm_balance:
                # Simplified release calculation
                # In practice, would use coverage units pattern
                annual_release_rate = Decimal('0.1')  # 10% per year
                contract_release = contract.csm_balance * annual_release_rate
                total_release += contract_release

        return total_release

    def _calculate_csm_interest_accretion(self, opening_csm, contract_group):
        """
        Calculate interest accretion on CSM using locked-in discount rates
        """
        # Get locked-in discount rate for the contract group
        locked_in_rate = self._get_locked_in_discount_rate(contract_group)

        # Calculate interest accretion
        interest_accretion = opening_csm * locked_in_rate

        return interest_accretion

    def _get_locked_in_discount_rate(self, contract_group):
        """
        Get the locked-in discount rate for the contract group
        """
        # This would retrieve the discount rate locked in at initial recognition
        # For now, using a placeholder rate
        return Decimal('0.04')  # 4% locked-in rate

    def _calculate_risk_adjustment_movements(self, contract_group, opening_balances,
                                             experience_adjustments, assumption_changes):
        """
        Calculate risk adjustment movements for the period
        """
        opening_ra_lrc = opening_balances['risk_adjustment_lrc']
        opening_ra_lic = opening_balances['risk_adjustment_lic']

        # Risk adjustment release for LRC (as uncertainty reduces)
        ra_release_lrc = self._calculate_ra_release_lrc(contract_group)

        # Risk adjustment changes due to new incurred claims
        ra_incurred_claims = self._calculate_ra_incurred_claims(contract_group)

        # Risk adjustment changes due to assumption changes
        ra_assumption_changes = self._calculate_ra_assumption_changes(
            contract_group, assumption_changes
        )

        # Interest accretion on risk adjustment
        ra_interest_accretion = self._calculate_ra_interest_accretion(
            opening_ra_lrc + opening_ra_lic, contract_group
        )

        # Calculate closing risk adjustments
        closing_ra_lrc = opening_ra_lrc - ra_release_lrc + ra_assumption_changes
        closing_ra_lic = opening_ra_lic + ra_incurred_claims

        return {
            'opening_ra_lrc': opening_ra_lrc,
            'opening_ra_lic': opening_ra_lic,
            'ra_release_lrc': ra_release_lrc,
            'ra_incurred_claims': ra_incurred_claims,
            'ra_assumption_changes': ra_assumption_changes,
            'ra_interest_accretion': ra_interest_accretion,
            'closing_ra_lrc': closing_ra_lrc,
            'closing_ra_lic': closing_ra_lic,
            'total_ra_movement': (closing_ra_lrc + closing_ra_lic) - (opening_ra_lrc + opening_ra_lic)
        }

    def _calculate_ra_release_lrc(self, contract_group):
        """
        Calculate risk adjustment release for LRC as uncertainty reduces
        """
        # Simplified calculation - in practice would be based on detailed uncertainty analysis
        return Decimal('1000.00')  # Placeholder

    def _calculate_ra_incurred_claims(self, contract_group):
        """
        Calculate risk adjustment for newly incurred claims
        """
        # This would be based on the uncertainty around incurred but not reported claims
        return Decimal('500.00')  # Placeholder

    def _calculate_ra_assumption_changes(self, contract_group, assumption_changes):
        """
        Calculate risk adjustment changes due to assumption changes
        """
        # Changes in assumptions may affect the level of uncertainty
        total_assumption_impact = abs(assumption_changes['total_assumption_impact'])

        # Risk adjustment typically changes by 5-10% of the assumption impact
        ra_change = total_assumption_impact * Decimal('0.075')  # 7.5%

        return ra_change

    def _calculate_ra_interest_accretion(self, opening_ra_total, contract_group):
        """
        Calculate interest accretion on risk adjustment
        """
        # Risk adjustment earns interest at the current discount rate
        current_discount_rate = self._get_current_discount_rate(contract_group)

        interest_accretion = opening_ra_total * current_discount_rate

        return interest_accretion

    def _get_current_discount_rate(self, contract_group):
        """
        Get current discount rate for risk adjustment interest accretion
        """
        # This would retrieve current market discount rates
        return Decimal('0.035')  # 3.5% current rate

    def _calculate_closing_balances(self, opening_balances, current_period_cashflows,
                                    experience_adjustments, assumption_changes,
                                    csm_movements, ra_movements):
        """
        Calculate closing balances for all liability components
        """
        # LRC excluding CSM
        closing_lrc_ex_csm = (
                opening_balances['lrc_excluding_csm'] +
                current_period_cashflows['premiums_received'] -
                experience_adjustments['total_experience_adjustment'] +
                assumption_changes['pl_adjustment']
        )

        # CSM
        closing_csm = csm_movements['closing_csm']

        # Risk adjustments
        closing_ra_lrc = ra_movements['closing_ra_lrc']
        closing_ra_lic = ra_movements['closing_ra_lic']

        # LIC
        closing_lic = (
                opening_balances['lic'] +
                current_period_cashflows['claims_paid'] +
                experience_adjustments['claims_experience']
        )

        # Total insurance liability
        total_insurance_liability = (
                closing_lrc_ex_csm + closing_csm + closing_ra_lrc +
                closing_lic + closing_ra_lic
        )

        return {
            'lrc_excluding_csm': closing_lrc_ex_csm,
            'csm': closing_csm,
            'risk_adjustment_lrc': closing_ra_lrc,
            'lic': closing_lic,
            'risk_adjustment_lic': closing_ra_lic,
            'total_insurance_liability': total_insurance_liability
        }

    def _calculate_pl_impact(self, experience_adjustments, csm_movements, ra_movements):
        """
        Calculate total profit and loss impact for the period
        """
        # Insurance service result
        insurance_service_result = (
                csm_movements['csm_release'] +  # CSM release (positive)
                ra_movements['ra_release_lrc'] +  # RA release (positive)
                experience_adjustments['total_experience_adjustment']  # Experience adjustments
        )

        # Insurance finance income/expense
        insurance_finance_result = (
                csm_movements['csm_interest_accretion'] +
                ra_movements['ra_interest_accretion'] +
                experience_adjustments['investment_experience']
        )

        # Total P&L impact
        total_pl_impact = insurance_service_result + insurance_finance_result

        return {
            'insurance_service_result': insurance_service_result,
            'insurance_finance_result': insurance_finance_result,
            'total_pl_impact': total_pl_impact,
            'breakdown': {
                'csm_release': csm_movements['csm_release'],
                'ra_release': ra_movements['ra_release_lrc'],
                'experience_adjustments': experience_adjustments['total_experience_adjustment'],
                'csm_interest': csm_movements['csm_interest_accretion'],
                'ra_interest': ra_movements['ra_interest_accretion'],
                'investment_experience': experience_adjustments['investment_experience']
            }
        }

    def generate_ifrs17_movement_analysis(self, contract_group, measurement_date,
                                          previous_measurement_date=None):
        """
        Generate comprehensive IFRS 17 movement analysis report
        """
        # Perform subsequent measurement
        measurement_results = self.perform_subsequent_measurement(
            contract_group, measurement_date, previous_measurement_date
        )

        # Create detailed movement analysis
        movement_analysis = {
            'report_title': f'IFRS 17 Liability Movement Analysis - {measurement_date}',
            'contract_group': str(contract_group),
            'measurement_date': measurement_date,
            'previous_measurement_date': previous_measurement_date,

            # Balance sheet movements
            'balance_sheet_movements': {
                'opening_balances': measurement_results['opening_balances'],
                'closing_balances': measurement_results['closing_balances'],
                'net_movement': self._calculate_net_movements(
                    measurement_results['opening_balances'],
                    measurement_results['closing_balances']
                )
            },

            # P&L analysis
            'profit_loss_analysis': measurement_results['profit_loss_impact'],

            # Detailed component movements
            'component_movements': {
                'csm_movements': measurement_results['csm_movements'],
                'risk_adjustment_movements': measurement_results['risk_adjustment_movements'],
                'experience_adjustments': measurement_results['experience_adjustments'],
                'assumption_changes': measurement_results['assumption_changes']
            },

            # Cash flow analysis
            'cashflow_analysis': measurement_results['current_period_cashflows'],

            # Key metrics and ratios
            'key_metrics': self._calculate_key_metrics(measurement_results),

            'generated_at': timezone.now()
        }

        return movement_analysis

    def _calculate_net_movements(self, opening_balances, closing_balances):
        """
        Calculate net movements between opening and closing balances
        """
        net_movements = {}

        for key in opening_balances.keys():
            opening = opening_balances.get(key, Decimal('0.00'))
            closing = closing_balances.get(key, Decimal('0.00'))
            net_movements[key] = closing - opening

        return net_movements

    def _calculate_key_metrics(self, measurement_results):
        """
        Calculate key IFRS 17 metrics and ratios
        """
        closing_balances = measurement_results['closing_balances']
        pl_impact = measurement_results['profit_loss_impact']

        total_liability = closing_balances['total_insurance_liability']
        csm = closing_balances['csm']
        total_ra = closing_balances['risk_adjustment_lrc'] + closing_balances['risk_adjustment_lic']

        return {
            'csm_ratio': (csm / total_liability * 100) if total_liability != 0 else Decimal('0.00'),
            'risk_adjustment_ratio': (total_ra / total_liability * 100) if total_liability != 0 else Decimal('0.00'),
            'insurance_service_margin': pl_impact['insurance_service_result'],
            'insurance_finance_result': pl_impact['insurance_finance_result'],
            'total_liability_change': measurement_results['closing_balances']['total_insurance_liability'] -
                                      measurement_results['opening_balances']['total_insurance_liability']
        }

    # IFRS 17 Premium Allocation Approach (PAA) Implementation
    def calculate_unearned_premium_rollforward(self, cohort, period, premiums_received,
                                               earning_pattern_factor=None):
        """
        Calculate monthly unearned premium roll-forward for PAA contracts
        
        Args:
            cohort: Contract cohort/group
            period: Reporting period
            premiums_received: Premiums received in the period
            earning_pattern_factor: Factor for premium earning pattern
        """
        # Get opening balance (previous period's closing balance)
        opening_balance = self._get_previous_unearned_premium_balance(cohort, period)

        # Calculate earning pattern factor if not provided
        if earning_pattern_factor is None:
            earning_pattern_factor = self._calculate_earning_pattern_factor(cohort, period)

        # Calculate premiums earned in the period
        premiums_earned = premiums_received * earning_pattern_factor

        # Calculate closing balance
        closing_balance = opening_balance + premiums_received - premiums_earned

        # Store the roll-forward data
        rollforward_data = {
            'cohort_id': cohort.id if hasattr(cohort, 'id') else str(cohort),
            'period': period,
            'opening_balance': opening_balance,
            'premiums_received': premiums_received,
            'premiums_earned': premiums_earned,
            'closing_balance': closing_balance,
            'earning_pattern_factor': earning_pattern_factor
        }

        return rollforward_data

    def _get_previous_unearned_premium_balance(self, cohort, current_period):
        """
        Get the unearned premium balance from the previous period
        """
        # In practice, this would query the database for previous period's closing balance
        # For now, returning a placeholder value
        return Decimal('100000.00')  # Placeholder

    def _calculate_earning_pattern_factor(self, cohort, period):
        """
        Calculate the earning pattern factor based on coverage period and risk profile
        """
        # For most short-term contracts, premiums are earned evenly over time
        # For contracts with seasonal risk patterns, adjust accordingly

        coverage_months = self._get_coverage_months(cohort)

        if coverage_months <= 12:
            # Short-term contracts - straight-line earning
            earning_factor = Decimal('1.0') / Decimal(str(coverage_months))
        else:
            # Long-term contracts - may have different earning patterns
            earning_factor = self._get_long_term_earning_pattern(cohort, period)

        return earning_factor

    def _get_coverage_months(self, cohort):
        """
        Get the coverage period in months for the cohort
        """
        # This would calculate based on contract terms
        return 12  # Placeholder for 12-month coverage

    def _get_long_term_earning_pattern(self, cohort, period):
        """
        Get earning pattern for long-term contracts based on risk emergence
        """
        # For long-term contracts, earning may not be straight-line
        # Consider risk emergence patterns, seasonal factors, etc.
        return Decimal('0.083')  # Placeholder for monthly earning (1/12)

    def assess_onerous_contracts(self, cohort, current_date=None):
        """
        Quarterly onerous contract assessment for PAA contracts
        
        Returns:
            dict: Onerous contract assessment results including loss component
        """
        if current_date is None:
            current_date = timezone.now().date()

        # Calculate remaining coverage period
        coverage_end = self._get_coverage_end_date(cohort)
        remaining_coverage_period = (coverage_end - current_date).days

        # Get current unearned premium balance
        unearned_premium = self._get_current_unearned_premium_balance(cohort)

        # Project expected claims for remaining coverage period
        expected_claims = self._project_claims(cohort, remaining_coverage_period)

        # Project expected expenses for remaining coverage period
        expected_expenses = self._project_expenses(cohort, remaining_coverage_period)

        # Calculate total expected outflows
        total_expected_outflows = expected_claims + expected_expenses

        # Assess if contract is onerous
        if total_expected_outflows > unearned_premium:
            loss_component = total_expected_outflows - unearned_premium
            is_onerous = True
        else:
            loss_component = Decimal('0.00')
            is_onerous = False

        # Calculate loss component ratio
        loss_ratio = (loss_component / unearned_premium * 100) if unearned_premium > 0 else Decimal('0.00')

        assessment_result = {
            'cohort_id': cohort.id if hasattr(cohort, 'id') else str(cohort),
            'assessment_date': current_date,
            'remaining_coverage_days': remaining_coverage_period,
            'unearned_premium': unearned_premium,
            'expected_claims': expected_claims,
            'expected_expenses': expected_expenses,
            'total_expected_outflows': total_expected_outflows,
            'loss_component': loss_component,
            'is_onerous': is_onerous,
            'loss_ratio': loss_ratio,
            'coverage_end_date': coverage_end
        }

        return assessment_result

    def _get_coverage_end_date(self, cohort):
        """
        Get the coverage end date for the cohort
        """
        # This would be based on contract terms
        # For now, assuming 1 year from current date
        current_date = timezone.now().date()
        return current_date + timedelta(days=365)

    def _get_current_unearned_premium_balance(self, cohort):
        """
        Get the current unearned premium balance for the cohort
        """
        # In practice, this would query the latest unearned premium balance
        return Decimal('50000.00')  # Placeholder

    def _project_claims(self, cohort, remaining_days):
        """
        Project expected claims for the remaining coverage period
        """
        # Get historical claims experience
        historical_claims_rate = self._get_historical_claims_rate(cohort)

        # Get exposure measures (e.g., sum insured, number of policies)
        exposure = self._get_exposure_measures(cohort)

        # Calculate expected claims based on remaining period
        remaining_years = Decimal(str(remaining_days)) / Decimal('365')
        expected_claims = historical_claims_rate * exposure * remaining_years

        # Apply trend factors and adjustments
        trend_factor = self._get_claims_trend_factor(cohort)
        expected_claims *= trend_factor

        return expected_claims

    def _project_expenses(self, cohort, remaining_days):
        """
        Project expected expenses for the remaining coverage period
        """
        # Get expense rates (acquisition, maintenance, claims handling)
        acquisition_expense_rate = self._get_acquisition_expense_rate(cohort)
        maintenance_expense_rate = self._get_maintenance_expense_rate(cohort)
        claims_handling_rate = self._get_claims_handling_rate(cohort)

        # Get premium and claims base for expense calculation
        premium_base = self._get_current_unearned_premium_balance(cohort)
        expected_claims = self._project_claims(cohort, remaining_days)

        # Calculate different expense components
        # Acquisition expenses are typically incurred upfront, so minimal for remaining period
        remaining_acquisition_expenses = premium_base * acquisition_expense_rate * Decimal('0.1')  # 10% remaining

        # Maintenance expenses over remaining period
        remaining_years = Decimal(str(remaining_days)) / Decimal('365')
        maintenance_expenses = premium_base * maintenance_expense_rate * remaining_years

        # Claims handling expenses
        claims_handling_expenses = expected_claims * claims_handling_rate

        total_expected_expenses = (
                remaining_acquisition_expenses +
                maintenance_expenses +
                claims_handling_expenses
        )

        return total_expected_expenses

    def _get_historical_claims_rate(self, cohort):
        """
        Get historical claims rate for the cohort
        """
        # This would analyze historical claims experience
        return Decimal('0.65')  # 65% claims ratio

    def _get_exposure_measures(self, cohort):
        """
        Get exposure measures for claims projection
        """
        # This would be sum insured, policy count, etc.
        return Decimal('1000000.00')  # Placeholder exposure

    def _get_claims_trend_factor(self, cohort):
        """
        Get claims trend factor for future projections
        """
        # Consider inflation, claims inflation, regulatory changes
        return Decimal('1.05')  # 5% annual trend

    def _get_acquisition_expense_rate(self, cohort):
        """
        Get acquisition expense rate as percentage of premium
        """
        return Decimal('0.15')  # 15% of premium

    def _get_maintenance_expense_rate(self, cohort):
        """
        Get maintenance expense rate as percentage of premium
        """
        return Decimal('0.05')  # 5% of premium annually

    def _get_claims_handling_rate(self, cohort):
        """
        Get claims handling expense rate as percentage of claims
        """
        return Decimal('0.08')  # 8% of claims

    def generate_paa_liability_rollforward(self, cohort, period_start, period_end):
        """
        Generate comprehensive PAA liability roll-forward report
        """
        # Calculate unearned premium movements
        unearned_premium_data = []
        current_date = period_start

        while current_date <= period_end:
            # Get monthly data (simplified to monthly periods)
            monthly_premiums = self._get_monthly_premiums(cohort, current_date)

            rollforward = self.calculate_unearned_premium_rollforward(
                cohort, current_date, monthly_premiums
            )
            unearned_premium_data.append(rollforward)

            # Move to next month
            if current_date.month == 12:
                current_date = current_date.replace(year=current_date.year + 1, month=1)
            else:
                current_date = current_date.replace(month=current_date.month + 1)

        # Perform onerous contract assessment
        onerous_assessment = self.assess_onerous_contracts(cohort, period_end)

        # Calculate summary metrics
        total_premiums_received = sum(data['premiums_received'] for data in unearned_premium_data)
        total_premiums_earned = sum(data['premiums_earned'] for data in unearned_premium_data)
        final_unearned_balance = unearned_premium_data[-1]['closing_balance'] if unearned_premium_data else Decimal(
            '0.00')

        paa_report = {
            'report_title': f'PAA Liability Roll-forward - {period_start} to {period_end}',
            'cohort_id': cohort.id if hasattr(cohort, 'id') else str(cohort),
            'period_start': period_start,
            'period_end': period_end,

            # Unearned premium movements
            'unearned_premium_rollforward': unearned_premium_data,

            # Summary metrics
            'summary_metrics': {
                'total_premiums_received': total_premiums_received,
                'total_premiums_earned': total_premiums_earned,
                'final_unearned_balance': final_unearned_balance,
                'earning_rate': (
                            total_premiums_earned / total_premiums_received * 100) if total_premiums_received > 0 else Decimal(
                    '0.00')
            },

            # Onerous contract assessment
            'onerous_contract_assessment': onerous_assessment,

            # Key ratios and indicators
            'key_indicators': {
                'loss_ratio': onerous_assessment['loss_ratio'],
                'is_onerous': onerous_assessment['is_onerous'],
                'remaining_coverage_months': onerous_assessment['remaining_coverage_days'] / 30,
                'unearned_premium_adequacy': (onerous_assessment['unearned_premium'] /
                                              onerous_assessment['total_expected_outflows'] * 100) if
                onerous_assessment['total_expected_outflows'] > 0 else Decimal('100.00')
            },

            'generated_at': timezone.now()
        }

        return paa_report

    def _get_monthly_premiums(self, cohort, period_date):
        """
        Get premiums received for a specific month
        """
        # This would query actual premium data
        # For now, using a placeholder calculation
        base_premium = Decimal('10000.00')

        # Add some seasonality
        seasonal_factor = Decimal('1.0')
        if period_date.month in [12, 1]:  # Higher premiums in Dec/Jan
            seasonal_factor = Decimal('1.2')
        elif period_date.month in [6, 7]:  # Lower in summer
            seasonal_factor = Decimal('0.8')

        return base_premium * seasonal_factor

    # ===== LIABILITY FOR INCURRED CLAIMS (LIC) METHODS =====

    def calculate_lic(self, cohort, valuation_date):
        """
        Calculate liability for incurred claims under PAA
        """
        # Reported claims reserves
        case_reserves = self._calculate_case_reserves(cohort)

        # IBNR reserves using development triangles
        ibnr_reserves = self._calculate_ibnr_reserves(cohort)

        # Discount to present value if material (settlement period > 12 months)
        settlement_period = self._get_settlement_period(cohort)
        if settlement_period > 12:
            discount_rate = self._get_discount_rate(cohort)
            pv_factor = self._calculate_present_value_factor(
                cohort, discount_rate
            )
            total_reserves = (case_reserves + ibnr_reserves) * pv_factor
        else:
            pv_factor = Decimal('1.0')
            total_reserves = case_reserves + ibnr_reserves

        return {
            'case_reserves': case_reserves,
            'ibnr_reserves': ibnr_reserves,
            'total_undiscounted': case_reserves + ibnr_reserves,
            'discount_factor': pv_factor,
            'total_discounted': total_reserves,
            'valuation_date': valuation_date,
            'settlement_period_months': settlement_period
        }

    def _calculate_case_reserves(self, cohort):
        """
        Calculate case reserves for reported but not settled claims
        """
        case_reserves = Decimal('0.00')

        # Get reported claims for the cohort
        reported_claims = getattr(cohort, 'reported_claims', [])

        for claim in reported_claims:
            if not claim.get('settled', False):
                case_reserves += Decimal(str(claim.get('case_reserve', 0)))

        return case_reserves

    def _calculate_ibnr_reserves(self, cohort):
        """
        Calculate IBNR reserves using chain ladder method
        """
        claims_triangle = getattr(cohort, 'claims_triangle', {})
        development_factors = getattr(cohort, 'development_factors', {})

        if not claims_triangle or not development_factors:
            # Use simplified IBNR calculation if triangle data not available
            return self._calculate_simplified_ibnr(cohort)

        return self._chain_ladder_method(claims_triangle, development_factors)

    def _chain_ladder_method(self, claims_triangle, development_factors):
        """
        Apply chain ladder method for IBNR calculation
        """
        ultimate_claims = {}
        total_paid = Decimal('0.00')

        for accident_year, triangle_row in claims_triangle.items():
            if not triangle_row:
                continue

            # Get latest cumulative claims for this accident year
            latest_cumulative = max(Decimal(str(val)) for val in triangle_row.values())
            total_paid += latest_cumulative

            # Apply development factors to project ultimate claims
            current_development_period = len(triangle_row)
            ultimate = latest_cumulative

            # Apply remaining development factors
            for period in range(current_development_period, len(development_factors)):
                factor = Decimal(str(development_factors.get(period, 1.0)))
                ultimate *= factor

            ultimate_claims[accident_year] = ultimate

        # IBNR = Ultimate - Paid to date
        total_ultimate = sum(ultimate_claims.values())
        ibnr = max(Decimal('0.00'), total_ultimate - total_paid)

        return ibnr

    def _calculate_simplified_ibnr(self, cohort):
        """
        Calculate simplified IBNR when triangle data is not available
        """
        # Use percentage of earned premium or incurred claims
        earned_premium = getattr(cohort, 'earned_premium', Decimal('0.00'))
        incurred_claims = getattr(cohort, 'incurred_claims', Decimal('0.00'))

        # IBNR as percentage of earned premium (industry benchmark)
        ibnr_rate = Decimal('0.05')  # 5% of earned premium

        if incurred_claims > 0:
            # Alternative: IBNR as percentage of incurred claims
            ibnr_rate_claims = Decimal('0.15')  # 15% of incurred claims
            ibnr_from_claims = incurred_claims * ibnr_rate_claims
            ibnr_from_premium = earned_premium * ibnr_rate

            # Use the higher of the two estimates
            return max(ibnr_from_claims, ibnr_from_premium)

        return earned_premium * ibnr_rate

    def _get_settlement_period(self, cohort):
        """
        Get average settlement period in months for the cohort
        """
        return getattr(cohort, 'average_settlement_period_months', 6)

    def _get_discount_rate(self, cohort):
        """
        Calculate discount rate for present value calculation
        """
        risk_free_rate = getattr(cohort, 'risk_free_rate', Decimal('0.03'))
        illiquidity_premium = getattr(cohort, 'illiquidity_premium', Decimal('0.005'))

        return risk_free_rate + illiquidity_premium

    def _calculate_present_value_factor(self, cohort, discount_rate):
        """
        Calculate present value factor based on payment pattern
        """
        payment_pattern = getattr(cohort, 'payment_pattern', {})

        if not payment_pattern:
            # Default to average settlement period
            settlement_months = self._get_settlement_period(cohort)
            settlement_years = settlement_months / 12
            return Decimal('1.0') / (Decimal('1.0') + discount_rate) ** Decimal(str(settlement_years))

        # Weighted average present value factor
        total_pv_factor = Decimal('0.00')
        total_weight = Decimal('0.00')

        for period_months, payment_proportion in payment_pattern.items():
            period_years = Decimal(str(period_months)) / Decimal('12')
            pv_factor = Decimal('1.0') / (Decimal('1.0') + discount_rate) ** period_years
            weight = Decimal(str(payment_proportion))

            total_pv_factor += pv_factor * weight
            total_weight += weight

        return total_pv_factor / total_weight if total_weight > 0 else Decimal('1.0')

    def generate_lic_movement_analysis(self, cohort, period_start, period_end):
        """
        Generate LIC movement analysis for the period
        """
        opening_lic = self.calculate_lic(cohort, period_start)
        closing_lic = self.calculate_lic(cohort, period_end)

        # Calculate movements during the period
        claims_incurred = getattr(cohort, 'claims_incurred_period', Decimal('0.00'))
        claims_paid = getattr(cohort, 'claims_paid_period', Decimal('0.00'))
        reserve_adjustments = getattr(cohort, 'reserve_adjustments_period', Decimal('0.00'))

        # Calculate discount rate impact
        discount_rate_impact = (
                closing_lic['total_discounted'] - closing_lic['total_undiscounted'] -
                (opening_lic['total_discounted'] - opening_lic['total_undiscounted'])
        )

        movement_analysis = {
            'report_title': f'LIC Movement Analysis - {period_start} to {period_end}',
            'cohort_id': getattr(cohort, 'id', str(cohort)),
            'period_start': period_start,
            'period_end': period_end,

            'opening_balance': opening_lic['total_discounted'],
            'movements': {
                'claims_incurred': claims_incurred,
                'claims_paid': -claims_paid,
                'reserve_adjustments': reserve_adjustments,
                'discount_rate_changes': discount_rate_impact
            },
            'closing_balance': closing_lic['total_discounted'],
            'net_movement': closing_lic['total_discounted'] - opening_lic['total_discounted'],

            'breakdown': {
                'case_reserves': {
                    'opening': opening_lic['case_reserves'],
                    'closing': closing_lic['case_reserves'],
                    'movement': closing_lic['case_reserves'] - opening_lic['case_reserves']
                },
                'ibnr_reserves': {
                    'opening': opening_lic['ibnr_reserves'],
                    'closing': closing_lic['ibnr_reserves'],
                    'movement': closing_lic['ibnr_reserves'] - opening_lic['ibnr_reserves']
                }
            },

            'key_metrics': {
                'case_to_total_ratio': (
                        closing_lic['case_reserves'] / closing_lic['total_discounted'] * 100
                ) if closing_lic['total_discounted'] > 0 else Decimal('0.00'),
                'ibnr_to_total_ratio': (
                        closing_lic['ibnr_reserves'] / closing_lic['total_discounted'] * 100
                ) if closing_lic['total_discounted'] > 0 else Decimal('0.00'),
                'discount_impact': discount_rate_impact,
                'settlement_period': closing_lic['settlement_period_months']
            },

            'generated_at': timezone.now()
        }

        return movement_analysis

    # ===== VARIABLE FEE APPROACH (VFA) METHODS =====

    def calculate_underlying_items_fair_value_change(self, contract, period):
        """
        Calculate fair value changes in underlying items for VFA contracts
        """
        underlying_items = self._get_underlying_items(contract)

        total_fair_value_change = Decimal('0.00')

        # Equity funds fair value changes
        for fund in underlying_items.get('equity_funds', []):
            fair_value_change = fund.get('fair_value_change', Decimal('0.00'))
            total_fair_value_change += Decimal(str(fair_value_change))

        # Bond funds fair value changes
        for fund in underlying_items.get('bond_funds', []):
            fair_value_change = fund.get('fair_value_change', Decimal('0.00'))
            total_fair_value_change += Decimal(str(fair_value_change))

        # Other underlying items (real estate, alternatives, etc.)
        for item in underlying_items.get('other_items', []):
            fair_value_change = item.get('fair_value_change', Decimal('0.00'))
            total_fair_value_change += Decimal(str(fair_value_change))

        return {
            'total_fair_value_change': total_fair_value_change,
            'equity_component': sum(
                Decimal(str(fund.get('fair_value_change', 0)))
                for fund in underlying_items.get('equity_funds', [])
            ),
            'bond_component': sum(
                Decimal(str(fund.get('fair_value_change', 0)))
                for fund in underlying_items.get('bond_funds', [])
            ),
            'other_component': sum(
                Decimal(str(item.get('fair_value_change', 0)))
                for item in underlying_items.get('other_items', [])
            ),
            'period': period
        }

    def _get_underlying_items(self, contract):
        """
        Get underlying items for a VFA contract
        """
        return {
            'equity_funds': getattr(contract, 'unit_linked_funds', []),
            'bond_funds': getattr(contract, 'bond_allocations', []),
            'guarantee_reserves': getattr(contract, 'minimum_guarantees', []),
            'expense_charges': getattr(contract, 'management_fees', []),
            'other_items': getattr(contract, 'other_underlying_items', [])
        }

    def calculate_variable_fee(self, contract, period):
        """
        Calculate entity's share of underlying items (variable fee)
        """
        # Get underlying items fair value change
        underlying_change = self.calculate_underlying_items_fair_value_change(contract, period)
        total_underlying_change = underlying_change['total_fair_value_change']

        # Management fees (explicit fee)
        account_value = getattr(contract, 'account_value', Decimal('0.00'))
        management_fee_rate = getattr(contract, 'management_fee_rate', Decimal('0.01'))  # 1% default
        management_fee = account_value * management_fee_rate

        # Implicit participation in returns
        participation_rate = self._get_entity_participation_rate(contract)
        implicit_fee = total_underlying_change * participation_rate

        # Guarantee charges
        guarantee_fee = self._calculate_guarantee_charges(contract, period)

        # Mortality and expense charges
        me_charges = self._calculate_mortality_expense_charges(contract, period)

        # Surrender charges
        surrender_charges = self._calculate_surrender_charges(contract, period)

        total_variable_fee = (
                management_fee +
                implicit_fee +
                guarantee_fee +
                me_charges +
                surrender_charges
        )

        return {
            'total_variable_fee': total_variable_fee,
            'components': {
                'management_fee': management_fee,
                'implicit_participation_fee': implicit_fee,
                'guarantee_charges': guarantee_fee,
                'mortality_expense_charges': me_charges,
                'surrender_charges': surrender_charges
            },
            'underlying_change': total_underlying_change,
            'entity_participation_rate': participation_rate,
            'period': period
        }

    def _get_entity_participation_rate(self, contract):
        """
        Get entity's participation rate in underlying items
        """
        participation_feature = getattr(contract, 'participation_feature', {})
        return Decimal(str(participation_feature.get('entity_share', 0.1)))  # 10% default

    def _calculate_guarantee_charges(self, contract, period):
        """
        Calculate guarantee charges for minimum return guarantees
        """
        guarantee_reserves = getattr(contract, 'minimum_guarantees', [])
        total_charges = Decimal('0.00')

        for guarantee in guarantee_reserves:
            guarantee_amount = Decimal(str(guarantee.get('guarantee_amount', 0)))
            charge_rate = Decimal(str(guarantee.get('charge_rate', 0.005)))  # 0.5% default

            # Calculate charge based on guarantee exposure
            guarantee_exposure = max(Decimal('0.00'), guarantee_amount -
                                     getattr(contract, 'account_value', Decimal('0.00')))

            period_charge = guarantee_exposure * charge_rate
            total_charges += period_charge

        return total_charges

    def _calculate_mortality_expense_charges(self, contract, period):
        """
        Calculate mortality and expense charges
        """
        account_value = getattr(contract, 'account_value', Decimal('0.00'))
        me_charge_rate = getattr(contract, 'me_charge_rate', Decimal('0.015'))  # 1.5% default

        return account_value * me_charge_rate

    def _calculate_surrender_charges(self, contract, period):
        """
        Calculate surrender charges for the period
        """
        surrenders = getattr(contract, 'surrenders_period', Decimal('0.00'))
        surrender_charge_rate = self._get_surrender_charge_rate(contract, period)

        return surrenders * surrender_charge_rate

    def _get_surrender_charge_rate(self, contract, period):
        """
        Get surrender charge rate based on contract duration
        """
        contract_duration = getattr(contract, 'duration_years', 0)

        # Typical surrender charge schedule (decreasing over time)
        if contract_duration <= 1:
            return Decimal('0.07')  # 7% in first year
        elif contract_duration <= 2:
            return Decimal('0.06')  # 6% in second year
        elif contract_duration <= 3:
            return Decimal('0.05')  # 5% in third year
        elif contract_duration <= 5:
            return Decimal('0.03')  # 3% in years 4-5
        else:
            return Decimal('0.00')  # No charges after 5 years

    def adjust_csm_vfa(self, contract, period):
        """
        CSM adjustments specific to VFA contracts
        """
        opening_csm = getattr(contract, 'csm_balance', Decimal('0.00'))

        # Changes in entity's share of underlying items
        underlying_change = self.calculate_underlying_items_fair_value_change(contract, period)
        entity_participation_rate = self._get_entity_participation_rate(contract)
        entity_share_change = underlying_change['total_fair_value_change'] * entity_participation_rate

        # Changes in fulfillment cash flows (non-economic assumptions only)
        fcf_changes = self._calculate_fcf_changes_non_economic(contract, period)

        # CSM release based on coverage units
        csm_release = self._calculate_csm_release_vfa(contract, period)

        # Interest accretion on CSM
        csm_interest = self._calculate_csm_interest_accretion(contract, period)

        # Calculate closing CSM
        closing_csm = (
                opening_csm +
                entity_share_change +
                fcf_changes -
                csm_release +
                csm_interest
        )

        # CSM cannot be negative
        closing_csm = max(Decimal('0.00'), closing_csm)

        return {
            'opening_csm': opening_csm,
            'closing_csm': closing_csm,
            'movements': {
                'entity_share_change': entity_share_change,
                'fcf_changes_non_economic': fcf_changes,
                'csm_release': -csm_release,
                'csm_interest_accretion': csm_interest
            },
            'net_csm_movement': closing_csm - opening_csm,
            'underlying_items_change': underlying_change['total_fair_value_change'],
            'entity_participation_rate': entity_participation_rate,
            'period': period
        }

    def _calculate_fcf_changes_non_economic(self, contract, period):
        """
        Calculate changes in FCF due to non-economic assumption changes
        (Economic changes go to P&L for VFA contracts)
        """
        # Non-economic assumption changes (mortality, lapse, expenses)
        mortality_change = getattr(contract, 'mortality_assumption_change', Decimal('0.00'))
        lapse_change = getattr(contract, 'lapse_assumption_change', Decimal('0.00'))
        expense_change = getattr(contract, 'expense_assumption_change', Decimal('0.00'))

        total_fcf_change = mortality_change + lapse_change + expense_change

        return total_fcf_change

    def _calculate_csm_release_vfa(self, contract, period):
        """
        Calculate CSM release for VFA contracts based on coverage units
        """
        csm_balance = getattr(contract, 'csm_balance', Decimal('0.00'))

        # Coverage units for current period
        current_coverage_units = self._get_coverage_units(contract, period)

        # Total remaining coverage units
        total_remaining_coverage_units = self._get_total_remaining_coverage_units(contract, period)

        if total_remaining_coverage_units > 0:
            release_rate = current_coverage_units / total_remaining_coverage_units
            csm_release = csm_balance * release_rate
        else:
            csm_release = Decimal('0.00')

        return csm_release

    def _calculate_csm_interest_accretion(self, contract, period):
        """
        Calculate interest accretion on CSM balance
        """
        csm_balance = getattr(contract, 'csm_balance', Decimal('0.00'))
        discount_rate = getattr(contract, 'discount_rate', Decimal('0.05'))  # 5% default

        # Assuming monthly periods
        monthly_rate = discount_rate / Decimal('12')
        interest_accretion = csm_balance * monthly_rate

        return interest_accretion

    def _get_coverage_units(self, contract, period):
        """
        Get coverage units for the specific period
        """
        # Coverage units typically based on sum assured or account value
        account_value = getattr(contract, 'account_value', Decimal('0.00'))
        sum_assured = getattr(contract, 'sum_assured', Decimal('0.00'))

        # Use the higher of account value and sum assured
        return max(account_value, sum_assured)

    def _get_total_remaining_coverage_units(self, contract, period):
        """
        Get total remaining coverage units from current period onwards
        """
        # This would typically involve projecting future coverage units
        # For simplification, using a multiple of current coverage units
        current_coverage_units = self._get_coverage_units(contract, period)
        remaining_years = getattr(contract, 'remaining_term_years', 10)

        # Assuming coverage units remain constant (simplified)
        return current_coverage_units * Decimal(str(remaining_years * 12))  # Monthly periods

    def generate_vfa_analysis_report(self, contract, period_start, period_end):
        """
        Generate comprehensive VFA analysis report
        """
        # Calculate variable fee for the period
        variable_fee = self.calculate_variable_fee(contract, period_end)

        # Calculate underlying items changes
        underlying_changes = self.calculate_underlying_items_fair_value_change(contract, period_end)

        # Calculate CSM adjustments
        csm_adjustments = self.adjust_csm_vfa(contract, period_end)

        # Calculate key VFA metrics
        vfa_metrics = self._calculate_vfa_key_metrics(contract, variable_fee, underlying_changes, csm_adjustments)

        vfa_report = {
            'report_title': f'VFA Analysis Report - {period_start} to {period_end}',
            'contract_id': getattr(contract, 'id', str(contract)),
            'period_start': period_start,
            'period_end': period_end,

            # Variable fee analysis
            'variable_fee_analysis': variable_fee,

            # Underlying items analysis
            'underlying_items_analysis': underlying_changes,

            # CSM movements
            'csm_analysis': csm_adjustments,

            # Key metrics and ratios
            'key_metrics': vfa_metrics,

            # P&L impact
            'pnl_impact': {
                'insurance_service_result': csm_adjustments['movements']['csm_release'],
                'insurance_finance_result': (
                        underlying_changes['total_fair_value_change'] -
                        csm_adjustments['movements']['entity_share_change']
                ),
                'total_pnl_impact': (
                        csm_adjustments['movements']['csm_release'] +
                        underlying_changes['total_fair_value_change'] -
                        csm_adjustments['movements']['entity_share_change']
                )
            },

            'generated_at': timezone.now()
        }

        return vfa_report

    def _calculate_vfa_key_metrics(self, contract, variable_fee, underlying_changes, csm_adjustments):
        """
        Calculate key VFA metrics and ratios
        """
        account_value = getattr(contract, 'account_value', Decimal('0.00'))
        csm_balance = csm_adjustments['closing_csm']

        return {
            'variable_fee_rate': (
                    variable_fee['total_variable_fee'] / account_value * 100
            ) if account_value > 0 else Decimal('0.00'),

            'entity_participation_rate': csm_adjustments['entity_participation_rate'] * 100,

            'csm_to_account_value_ratio': (
                    csm_balance / account_value * 100
            ) if account_value > 0 else Decimal('0.00'),

            'underlying_return_rate': (
                    underlying_changes['total_fair_value_change'] / account_value * 100
            ) if account_value > 0 else Decimal('0.00'),

            'fee_margin': (
                    variable_fee['total_variable_fee'] / underlying_changes['total_fair_value_change'] * 100
            ) if underlying_changes['total_fair_value_change'] != 0 else Decimal('0.00')
        }


# IFRS 4 Component Choices for transition support
IFRS4_COMPONENT_CHOICES = [
    ('NONE', 'Not Applicable'),

    # Insurance contract liabilities under IFRS 4
    ('UNEARNED_PREMIUM', 'Unearned Premium Reserve'),
    ('PREMIUM_DEFICIENCY', 'Premium Deficiency Reserve'),
    ('CLAIM_RESERVES', 'Outstanding Claims Reserve'),
    ('IBNR_RESERVES', 'Incurred But Not Reported Reserve'),
    ('UNEXPIRED_RISK', 'Unexpired Risk Reserve'),
    ('CATASTROPHE_RESERVE', 'Catastrophe Reserve'),
    ('EQUALIZATION_RESERVE', 'Equalization Reserve'),
    
    # Reinsurance assets under IFRS 4
    ('REINS_RECOVERABLE', 'Reinsurance Recoverable'),
    ('REINS_PREPAID', 'Prepaid Reinsurance Premium'),
    ('REINS_COMMISSION', 'Reinsurance Commission'),
    
    # Deferred acquisition costs
    ('DAC', 'Deferred Acquisition Costs'),
    ('DEFERRED_COMMISSION', 'Deferred Commission'),
    
    # Premium and claims related
    ('PREMIUM_RECEIVABLE', 'Premium Receivable'),
    ('PREMIUM_PAYABLE', 'Premium Payable'),
    ('CLAIMS_PAYABLE', 'Claims Payable'),
    ('SALVAGE_RECOVERABLE', 'Salvage and Subrogation Recoverable'),
    
    # Investment related (insurance funds)
    ('INSURANCE_FUND', 'Insurance Fund Investment'),
    ('UNIT_LINKED_FUND', 'Unit Linked Fund'),
    ('PARTICIPATING_FUND', 'Participating Fund'),
    
    # Other IFRS 4 components
    ('SHADOW_ACCOUNTING', 'Shadow Accounting Adjustment'),
    ('UNREALIZED_GAINS', 'Unrealized Investment Gains'),
    ('UNREALIZED_LOSSES', 'Unrealized Investment Losses'),
    ('BONUS_PROVISION', 'Bonus and Rebate Provision'),
    ('POLICYHOLDERS_DIVIDEND', 'Policyholders Dividend Payable'),
    
]

IFRS17_COMPONENT_CHOICES = [
    # Insurance contract components
    ('LRC', 'Liability for Remaining Coverage'),
    ('LIC', 'Liability for Incurred Claims'),
    ('CSM', 'Contractual Service Margin'),
    ('RA', 'Risk Adjustment'),
    ('LC', 'Loss Component'),
    ('FCF', 'Fulfilment Cash Flows'),

    # Reinsurance components
    ('REINS_LRC', 'Reinsurance Liability for Remaining Coverage'),
    ('REINS_LIC', 'Reinsurance Liability for Incurred Claims'),
    ('REINS_CSM', 'Reinsurance Contractual Service Margin'),
    ('REINS_RA', 'Reinsurance Risk Adjustment'),
    ('REINS_REC', 'Reinsurance Receivable'),
    ('REINS_PAY', 'Reinsurance Payable'),

    # Income statement components
    ('INS_REV', 'Insurance Revenue'),
    ('INS_EXP', 'Insurance Service Expense'),
    ('INS_FIN_INC', 'Insurance Finance Income'),
    ('INS_FIN_EXP', 'Insurance Finance Expense'),
    ('REINS_REV', 'Reinsurance Revenue'),
    ('REINS_EXP', 'Reinsurance Expense'),
    ('REINS_FIN_INC', 'Reinsurance Finance Income'),
    ('REINS_FIN_EXP', 'Reinsurance Finance Expense'),

    # Cash flow components
    ('ACQ_CASH_FLOWS', 'Acquisition Cash Flows'),
    ('CASH_EQUIV', 'Cash and Cash Equivalents'),
    ('INVEST_CASH_FLOWS', 'Investment Cash Flows'),
    ('FINANCING_CASH_FLOWS', 'Financing Cash Flows'),
    ('OPERATING_CASH_FLOWS', 'Operating Cash Flows'),

    # Other components
    ('PREMIUM_REC', 'Premium Receivable'),
    ('CLAIM_PAY', 'Claim Payable'),
    ('COMMISSION_REC', 'Commission Receivable'),
    ('COMMISSION_PAY', 'Commission Payable'),
    ('DEFERRED_ACQ_COST', 'Deferred Acquisition Cost'),
    ('INS_REC', 'Insurance Receivable'),
    ('NONE', 'Not Applicable'),
]

class ChartOfAccounts(BaseAuditModel):
    """
    Enterprise Chart of Accounts with IFRS 17-specific classifications.
    This is the core structure for financial reporting.
    """

    # --- ACCOUNT TYPE CLASSIFICATIONS ---
    ACCOUNT_TYPE_CHOICES = [
        # Balance Sheet Accounts
        ('OTHER_NON_CURRENT_ASSET', 'Other Non Current Asset'),
        ('OTHER_CURRENT_ASSET', 'Other Current Asset'),
        ('FIXED_ASSET', 'Property, Plant and Equipment'),
        ('INVENTORIES', 'Inventories'),
        ('INVESTMENTS', 'Investments'),
        ('TRADE_RECEIVABLES', 'Trade Receivables'),
        ('CASH_AND_CASH_EQUIVALENTS', 'Cash and Cash Equivalents'),

        ('NON_CURRENT_LIABILITY', 'Non Current Liability'),
        ('OTHER_CURRENT_LIABILITY', 'Other Current Liability'),
        ('TRADE_PAYABLES', 'Trade Payables'),
        ('TAXATION_LIABILITY', 'Taxation Liability'),
        ('DEFERRED_TAX', 'Deferred Tax'),

        ('EQUITY', 'Equity'),
        ('RETAINED_EARNINGS', 'Retained Earnings'),
        ('SHARE_CAPITAL', 'Share Capital'),
        ('DIVIDENDS_PAID', 'Dividends Paid'),

        # Income Statement Accounts
        ('REVENUE', 'Revenue'),
        ('EXPENSE', 'Expense'),
        ('COST_OF_SALES', 'Cost Of Revenue'),
        ('OTHER_INCOME', 'Other Income'),
        ('OTHER_EXPENSE', 'Other Expense'),

        # Special IFRS 17 Accounts
        ('INSURANCE_CONTRACT', 'Insurance Contract'),
        ('REINSURANCE_CONTRACT', 'Reinsurance Contract'),

        # Other Comprehensive Income
        ('OCI', 'Other Comprehensive Income'),
        ('SUSPENSE', 'Suspense'),
    ]

    # --- IFRS 17 COMPONENT MAPPING ---


    # --- FINANCIAL STATEMENT CATEGORIES ---
    FINANCIAL_STATEMENT_CATEGORY_CHOICES = [
        ('BALANCE_SHEET', 'Balance Sheet'),
        ('INCOME_STATEMENT', 'Income Statement'),
        ('CASH_FLOW', 'Statement of Cash Flows'),
        ('OCI', 'Statement of Comprehensive Income'),
    ]

    # --- ACCOUNT IDENTIFICATION ---
    account_code = models.CharField(
        max_length=20,
        unique=True,
        db_index=True,
        help_text="Unique account code (e.g., 1010, 2010.100)"
    )

    account_name = models.CharField(
        max_length=200,
        help_text="Descriptive account name"
    )

    description = models.TextField(
        blank=True,
        help_text="Detailed account description and usage guidelines"
    )

    # --- ACCOUNT CLASSIFICATION ---
    account_type = models.CharField(
        max_length=25,
        choices=ACCOUNT_TYPE_CHOICES,
        help_text="High-level account type classification"
    )

    # financial_statement_category = models.CharField(
    #     max_length=20,
    #     choices=FINANCIAL_STATEMENT_CATEGORY_CHOICES,
    #     help_text="Which financial statement this account appears on"
    # )

    ifrs17_component = models.CharField(
        max_length=50,
        choices=IFRS17_COMPONENT_CHOICES,
        default='NONE',
        help_text="IFRS 17 component this account relates to"
    )

    ifrs4_component = models.CharField(
        max_length=22,
        choices=IFRS4_COMPONENT_CHOICES,
        default='NONE',
        help_text="IFRS 4 component this account relates to (for transition purposes)"
    )

    # --- HIERARCHICAL STRUCTURE ---
    parent_account = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='child_accounts',
        help_text="Parent account in the hierarchy"
    )

    # level is now a computed property - see @property level below

    is_group_header = models.BooleanField(
        default=False,
        help_text="Whether this account is a group header (no postings allowed)"
    )

    # --- FINANCIAL REPORTING ATTRIBUTES ---
    # Financial statement appearances - now computed properties based on account_type
    # appears_in_balance_sheet, appears_in_income_statement, appears_in_oci
    # See @property methods below

    appears_in_cash_flow = models.BooleanField(
        default=False,
        help_text="Appears on Statement of Cash Flows"
    )

    # appears_in_oci is now a computed property - see @property appears_in_oci below
        # help_text="Appears on Statement of Comprehensive Income"
    # )

    # --- IFRS 17 SPECIFIC FIELDS ---
    # is_ifrs17_account is now a computed property based on ifrs17_component
    # See @property is_ifrs17_account below

    insurance_contract_type = models.CharField(
        max_length=20,
        choices=[
            ('INSURANCE', 'Insurance Contract'),
            ('REINSURANCE_HELD', 'Reinsurance Contract Held'),
            ('REINSURANCE_ISSUED', 'Reinsurance Contract Issued'),
            ('NONE', 'Not Applicable'),
        ],
        default='NONE',
        help_text="Type of insurance contract this account relates to"
    )

    measurement_model = models.CharField(
        max_length=10,
        choices=[
            ('PAA', 'Premium Allocation Approach'),
            ('GMM', 'General Measurement Model'),
            ('VFA', 'Variable Fee Approach'),
            ('NONE', 'Not Applicable'),
        ],
        default='NONE',
        help_text="Measurement model this account relates to"
    )

    # --- OPERATIONAL CONTROL ---
    is_active = models.BooleanField(
        default=True,
        help_text="Whether this account is active for use"
    )

    allow_posting = models.BooleanField(
        default=True,
        help_text="Whether journal entries can be posted to this account"
    )

    is_system_account = models.BooleanField(
        default=False,
        help_text="Whether this is a system-generated account (cannot be modified)"
    )

    # --- INITIAL BALANCE ---
    initial_balance_amount = models.DecimalField(
        max_digits=20,
        decimal_places=6,
        default=Decimal('0.00'),
        help_text="Opening balance amount for this account"
    )

    initial_balance_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date when the initial balance was recorded"
    )

    initial_balance_journal_entry = models.ForeignKey(
        'JournalEntry',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='opening_balance_accounts',
        help_text="Journal entry created for this account's opening balance"
    )

    # --- TAX AND REGULATORY ---
    is_tax_affected = models.BooleanField(
        default=False,
        help_text="Whether transactions on this account affect tax calculations"
    )

    tax_classification = models.CharField(
        max_length=20,
        blank=True,
        choices=[
            ('TAXABLE', 'Taxable'),
            ('NON_TAXABLE', 'Non-Taxable'),
            ('DEFERRED_TAX', 'Deferred Tax'),
            ('', 'Not Applicable'),
        ],
        default='',
        help_text="Tax classification for this account"
    )

    # --- CURRENCY AND CONSOLIDATION ---
    currency = models.ForeignKey(
        Currency,
        on_delete=models.PROTECT,
        help_text="Account currency"
    )

    is_consolidation_account = models.BooleanField(
        default=False,
        help_text="Whether this is a consolidation account"
    )

    # --- PRODUCT AND SEGMENT MAPPING ---
    product_line = models.CharField(
        max_length=100,
        blank=True,
        help_text="Product line this account maps to for segment reporting"
    )

    business_unit = models.ForeignKey(
        BusinessUnit,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        help_text="Business unit this account belongs to"
    )

    # --- VALIDATION RULES ---
    # normal_balance is now a computed property based on account_type
    # See @property normal_balance below

    balance_validation_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('10.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
        help_text="Maximum percentage variance allowed from expected balance"
    )

    class Meta:
        db_table = 'chart_of_accounts'
        ordering = ['account_code']
        indexes = [
            models.Index(fields=['account_code']),
            models.Index(fields=['account_type']),
            models.Index(fields=['ifrs17_component']),
            models.Index(fields=['ifrs4_component']),
            models.Index(fields=['parent_account']),
            models.Index(fields=['is_active', 'allow_posting']),
            models.Index(fields=['product_line', 'business_unit']),
        ]
        verbose_name = 'Chart of Accounts'
        verbose_name_plural = 'Chart of Accounts'

    def __str__(self):
        return f"{self.account_code} - {self.account_name}"

    def clean(self):
        """Validate account structure and relationships."""
        from django.core.exceptions import ValidationError

        super().clean()

        # Validate account code format (e.g., 1000, 1100, 2000, etc.)
        if not re.match(r'^\d{4}$', self.account_code):
            raise ValidationError({
                'account_code': 'Account code must be a 4-digit number (e.g., 1000, 2000)'
            })

        # Group headers cannot allow posting
        if self.is_group_header and self.allow_posting:
            raise ValidationError({
                'allow_posting': 'Group header accounts cannot allow posting'
            })

        # Validate parent-child relationship
        if self.parent_account:
            if self.parent_account.level >= 4:  # Maximum hierarchy depth
                raise ValidationError('Maximum hierarchy depth exceeded')

            if self.parent_account.account_code >= self.account_code:
                raise ValidationError('Child account code must be greater than parent account code')

    # def clean(self):
    #     """Validate account structure and relationships."""
    #     from django.core.exceptions import ValidationError
    #
    #     super().clean()
    #
    #     # Validate account code format (e.g., 1010, 1010.100)
    #     if not re.match(r'^\d{4}(\.\d{3})?$', self.account_code):
    #         raise ValidationError({
    #             'account_code': 'Account code must be in format 1010 or 1010.100'
    #         })
    #
    #     # Group headers cannot allow posting
    #     if self.is_group_header and self.allow_posting:
    #         raise ValidationError({
    #             'allow_posting': 'Group header accounts cannot allow posting'
    #         })
    #
    #     # Validate parent-child relationship
    #     if self.parent_account:
    #         if self.parent_account.level >= 4:  # Maximum hierarchy depth
    #             raise ValidationError('Maximum hierarchy depth exceeded')
    #
    #         if self.parent_account.account_code >= self.account_code:
    #             raise ValidationError('Child account code must be greater than parent account code')

    def save(self, *args, **kwargs):
        """Custom save logic for account hierarchy and validation."""
        # Note: level, appears_in_*, is_ifrs17_account, and normal_balance
        # are now computed properties and don't need to be set here
        
        self.clean()
        super().save(*args, **kwargs)

    # --- BUSINESS LOGIC METHODS ---

    def get_full_account_path(self):
        """Get the full hierarchical path of the account."""
        path = [self.account_code]
        parent = self.parent_account
        while parent:
            path.insert(0, parent.account_code)
            parent = parent.parent_account
        return ' > '.join(path)

    def get_descendants(self, include_self=False):
        """Get all descendant accounts recursively."""
        descendants = []
        if include_self:
            descendants.append(self)

        for child in self.child_accounts.filter(is_active=True):
            descendants.append(child)
            descendants.extend(child.get_descendants())

        return descendants

    def get_balance(self, measurement_period, include_children=True):
        """
        Get account balance for a specific measurement period.
        include_children: Whether to include balances from child accounts
        """

        if include_children and not self.is_group_header:
            # Get all descendant accounts including self
            accounts = self.get_descendants(include_self=True)
            account_ids = [acc.id for acc in accounts]

            # Get all ledger entries for the period
            ledger_entries = GeneralLedger.objects.filter(
                account_id__in=account_ids,
                entry_date__gte=measurement_period.start_date,
                entry_date__lte=measurement_period.end_date
            ).select_related('account')
            
            # Calculate net balance manually to handle normal_balance logic
            net_balance = Decimal('0.00')
            for entry in ledger_entries:
                account = entry.account
                if account.normal_balance == 'DEBIT':
                    net_balance += (entry.closing_balance_debit - entry.closing_balance_credit)
                else:
                    net_balance += (entry.closing_balance_credit - entry.closing_balance_debit)
            
            balance = net_balance

        else:
            # Get balance for this account only
            try:
                ledger_entry = GeneralLedger.objects.get(
                    account=self,
                    entry_date__gte=measurement_period.start_date,
                    entry_date__lte=measurement_period.end_date
                )
                if self.normal_balance == 'DEBIT':
                    balance = ledger_entry.closing_balance_debit - ledger_entry.closing_balance_credit
                else:
                    balance = ledger_entry.closing_balance_credit - ledger_entry.closing_balance_debit
            except GeneralLedger.DoesNotExist:
                balance = Decimal('0.00')

        return balance

    def validate_balance(self, period, expected_balance=None):
        """Validate if account balance is within expected parameters."""
        actual_balance = self.get_balance(period)

        if expected_balance is None:
            # For revenue/expense accounts, expected balance might be based on history
            if self.account_type in ['REVENUE', 'EXPENSE']:
                # Get historical average (simplified)
                historical_avg = self.get_historical_average(period)
                expected_balance = historical_avg
            else:
                expected_balance = Decimal('0.00')

        variance = abs(actual_balance - expected_balance)
        variance_percentage = (variance / abs(expected_balance)) * 100 if expected_balance != 0 else 0

        return {
            'actual_balance': actual_balance,
            'expected_balance': expected_balance,
            'variance': variance,
            'variance_percentage': variance_percentage,
            'is_within_tolerance': variance_percentage <= self.balance_validation_percentage
        }

    def get_historical_average(self, current_period, lookback_periods=12):
        """Get historical average balance for trend analysis."""
        from dateutil.relativedelta import relativedelta

        # Get previous periods
        periods = []
        for i in range(1, lookback_periods + 1):
            period_date = current_period.start_date - relativedelta(months=i)
            # This would need to map to actual period objects
            periods.append(period_date)

        # Calculate historical average (simplified)
        historical_balances = []
        for period in periods:
            balance = self.get_balance(period, include_children=False)
            historical_balances.append(balance)

        if historical_balances:
            return sum(historical_balances) / len(historical_balances)
        return Decimal('0.00')

    def is_leaf_account(self):
        """Check if this is a leaf account (no children)."""
        return not self.child_accounts.exists()

    def can_be_deleted(self):
        """Check if account can be safely deleted."""

        if self.is_system_account:
            return False, "System accounts cannot be deleted"

        if GeneralLedger.objects.filter(account=self).exists():
            return False, "Account has transaction history"

        if self.child_accounts.exists():
            return False, "Account has child accounts"

        return True, "Account can be deleted"

    @classmethod
    def get_ifrs17_mapping(cls):
        """Get mapping of IFRS 17 components to accounts."""
        mapping = {}
        for component in cls.IFRS17_COMPONENT_CHOICES:
            component_code = component[0]
            accounts = cls.objects.filter(
                ifrs17_component=component_code,
                is_active=True
            )
            mapping[component_code] = {
                'name': component[1],
                'accounts': list(accounts.values('account_code', 'account_name'))
            }
        return mapping

    @classmethod
    def generate_ifrs17_disclosure_report(cls, period):
        """Generate IFRS 17 disclosure report based on account balances."""
        report = {
            'generated_date': timezone.now(),
            'period': period.period_name,
            'components': {}
        }

        # Get balances for each IFRS 17 component
        for component in cls.IFRS17_COMPONENT_CHOICES:
            component_code = component[0]
            if component_code == 'NONE':
                continue

            accounts = cls.objects.filter(
                ifrs17_component=component_code,
                is_active=True
            )

            component_balance = Decimal('0.00')
            account_details = []

            for account in accounts:
                balance = account.get_balance(period)
                component_balance += balance
                account_details.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': balance
                })

            report['components'][component_code] = {
                'component_name': component[1],
                'total_balance': component_balance,
                'accounts': account_details
            }

        return report

    @property
    def level(self):
        """Compute hierarchy level based on parent account chain."""
        if self.parent_account:
            return self.parent_account.level + 1
        return 1

    # @property
    # def appears_in_balance_sheet(self):
    #     """Determine if account appears in Balance Sheet based on account type."""
    #     return self.account_type in ['ASSET', 'LIABILITY', 'EQUITY']
    @property
    def appears_in_balance_sheet(self):
        """Determine if account appears in Balance Sheet based on account type."""
        balance_sheet_types = [
            'OTHER_NON_CURRENT_ASSET',
            'OTHER_CURRENT_ASSET',
            'FIXED_ASSET',
            'INVENTORIES',
            'INVESTMENTS',
            'CASH_AND_CASH_EQUIVALENTS',
            'NON_CURRENT_LIABILITY',
            'OTHER_CURRENT_LIABILITY',
            'TRADE_PAYABLES',
            'TAXATION_LIABILITY',
            'DEFERRED_TAX',
            'EQUITY',
            'RETAINED_EARNINGS',
            'SHARE_CAPITAL',
            'INSURANCE_CONTRACT',
            'REINSURANCE_CONTRACT',
        ]
        return self.account_type in balance_sheet_types

    @property
    def appears_in_income_statement(self):
        """Determine if account appears in Income Statement based on account type."""
        income_statement_types = [
            'REVENUE',
            'EXPENSE',
            'COST_OF_REVENUE',
            'OTHER_INCOME',
            'OTHER_EXPENSE',
        ]
        return self.account_type in income_statement_types

    @property
    def appears_in_oci(self):
        """Determine if account appears in Other Comprehensive Income based on account type."""
        return self.account_type == 'OCI'

    # @property
    # def appears_in_income_statement(self):
    #     """Determine if account appears in Income Statement based on account type."""
    #     return self.account_type in ['REVENUE', 'EXPENSE']
    #
    # @property
    # def appears_in_oci(self):
    #     """Determine if account appears in Other Comprehensive Income based on account type."""
    #     return self.account_type == 'OCI'

    @property
    def is_ifrs17_account(self):
        """Determine if account is for IFRS 17 reporting based on ifrs17_component."""
        return self.ifrs17_component != 'NONE'

    # @property
    # def normal_balance(self):
    #     """Determine normal balance based on account type."""
    #     if self.account_type in ['ASSET', 'EXPENSE', 'COST_OF_REVENUE']:
    #         return 'DEBIT'
    #     elif self.account_type in ['LIABILITY', 'EQUITY', 'REVENUE']:
    #         return 'CREDIT'
    #     elif self.account_type == 'OCI':
    #         return 'CREDIT'  # OCI typically has credit balance
    #     else:
    #         return 'DEBIT'  # Default fallback
    @property
    def normal_balance(self):
        """Determine normal balance based on account type."""
        # Debit normal balance accounts
        debit_account_types = [
            'OTHER_NON_CURRENT_ASSET',
            'OTHER_CURRENT_ASSET',
            'FIXED_ASSET',
            'INVENTORIES',
            'INVESTMENTS',
            'CASH_AND_CASH_EQUIVALENTS',
            # 'EXPENSE',
            'COST_OF_REVENUE',
            'OTHER_EXPENSE',
            'INSURANCE_CONTRACT',  # Typically asset/expense related
            'DIVIDENDS_PAID',
            'TRADE_RECEIVABLES'
        ]

        # Credit normal balance accounts
        credit_account_types = [
            'NON_CURRENT_LIABILITY',
            'OTHER_CURRENT_LIABILITY',
            'TRADE_PAYABLES',
            'TAXATION_LIABILITY',
            'DEFERRED_TAX',
            'EQUITY',
            'RETAINED_EARNINGS',
            'SHARE_CAPITAL',
            'REVENUE',
            'OTHER_INCOME',
            'REINSURANCE_CONTRACT',  # Typically liability/income related
            'OCI',  # Other Comprehensive Income typically credit
            'SUSPENSE',  # Suspense accounts typically credit
        ]

        if self.account_type in debit_account_types:
            return 'DEBIT'
        elif self.account_type in credit_account_types:
            return 'CREDIT'
        else:
            # Default fallback - you might want to log this for debugging
            return 'DEBIT'


    def get_entries(self):
        return  self.ledger_entries.filter(entry_status='POSTED')

    @property
    def balance(self):
        """
        Calculate current account balance from GeneralLedger entries.
        Returns the net balance based on account's normal balance type.
        """
        from django.db.models import Sum, Case, When, Value, DecimalField
        
        # Get all ledger entries for this account
        ledger_entries = self.ledger_entries.filter(entry_status='POSTED')
        
        # Calculate total debits and credits
        totals = ledger_entries.aggregate(
            total_debits=Sum('debit_amount') or Decimal('0.00'),
            total_credits=Sum('credit_amount') or Decimal('0.00')
        )
        
        total_debits = totals['total_debits'] or Decimal('0.00')
        total_credits = totals['total_credits'] or Decimal('0.00')
        
        # Calculate balance based on account's normal balance
        if self.normal_balance == 'DEBIT':
            # For debit accounts (Assets, Expenses): Debits increase, Credits decrease
            balance = total_debits - total_credits
        else:
            # For credit accounts (Liabilities, Equity, Revenue): Credits increase, Debits decrease
            balance = total_credits - total_debits
            
        return balance

    @property
    def side(self):
        if self.normal_balance == 'DEBIT':
            side = "DEBIT"
            if self.balance < 0:
                side = "CREDIT"
        else:
            side = "CREDIT"
            if self.balance < 0:
                side = "DEBIT"
        return side

    def balance_by_date(self, as_of_date):
        """
        Calculate account balance as of a specific date using GeneralLedger entries.
        Returns the net balance based on account's normal balance type.
        """
        from django.db.models import Sum, Q
        from decimal import Decimal
        
        # Get all ledger entries for this account up to the specified date
        ledger_entries = self.ledger_entries.filter(
            Q(entry_status='POSTED') &
            Q(entry_date__lte=as_of_date)
        )
        
        # Calculate total debits and credits
        totals = ledger_entries.aggregate(
            total_debits=Sum('debit_amount') or Decimal('0.00'),
            total_credits=Sum('credit_amount') or Decimal('0.00')
        )
        
        total_debits = totals['total_debits'] or Decimal('0.00')
        total_credits = totals['total_credits'] or Decimal('0.00')
        
        # Calculate balance based on account's normal balance
        if self.normal_balance == 'DEBIT':
            # For debit accounts (Assets, Expenses): Debits increase, Credits decrease
            balance = total_debits - total_credits
        else:
            # For credit accounts (Liabilities, Equity, Revenue): Credits increase, Debits decrease
            balance = total_credits - total_debits
            
        return balance


    def adjustments_balance_by_date(self, as_of_date, start_date=None):
        """
        Calculate account balance as of a specific date using GeneralLedger entries.
        Returns the net balance based on account's normal balance type.
        """
        from django.db.models import Sum, Q
        from decimal import Decimal

        # Get all ledger entries for this account up to the specified date


        if start_date:
            ledger_entries = self.ledger_entries.filter(
                Q(entry_status='POSTED') &
                Q(journal_entry__entry_type='ADJUSTING') &
                Q(entry_date__gte=start_date) &
                Q(entry_date__lte=as_of_date)
            )
        else:
            ledger_entries = self.ledger_entries.filter(
                Q(entry_status='POSTED') &
                Q(journal_entry__entry_type='ADJUSTING') &
                Q(entry_date__lte=as_of_date)
            )

        # Calculate total debits and credits
        totals = ledger_entries.aggregate(
            total_debits=Sum('debit_amount') or Decimal('0.00'),
            total_credits=Sum('credit_amount') or Decimal('0.00')
        )

        total_debits = totals['total_debits'] or Decimal('0.00')
        total_credits = totals['total_credits'] or Decimal('0.00')

        # Calculate balance based on account's normal balance
        if self.normal_balance == 'DEBIT':
            # For debit accounts (Assets, Expenses): Debits increase, Credits decrease
            balance = total_debits - total_credits
        else:
            # For credit accounts (Liabilities, Equity, Revenue): Credits increase, Debits decrease
            balance = total_credits - total_debits

        return balance


class MeasurementPeriod(BaseAuditModel):
    """Measurement Period for IFRS 17 Financial Reporting"""

    PERIOD_TYPE_CHOICES = [
        ('MONTHLY', 'Monthly'),
        ('QUARTERLY', 'Quarterly'),
        ('SEMI_ANNUAL', 'Semi-Annual'),
        ('ANNUAL', 'Annual'),
        ('CUSTOM', 'Custom Period'),
    ]

    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('OPEN', 'Open'),
        ('CLOSED', 'Closed'),
        ('LOCKED', 'Locked'),
        ('ARCHIVED', 'Archived'),
    ]

    # Removed valuation_run foreign key - now EnterpriseValuationRun references MeasurementPeriod

    # Period identification
    period_name = models.CharField(max_length=100)
    period_code = models.CharField(max_length=20, db_index=True)
    period_type = models.CharField(max_length=20, choices=PERIOD_TYPE_CHOICES)

    # Period dates
    start_date = models.DateField()
    end_date = models.DateField()
    reporting_date = models.DateField(help_text="Date for financial reporting")

    # Period status
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    is_current_period = models.BooleanField(default=False, help_text="Is this the current reporting period?")

    # Financial year information
    financial_year = models.IntegerField(help_text="Financial year this period belongs to")
    period_number = models.PositiveIntegerField(help_text="Period number within the financial year")

    # Comparison periods
    prior_period = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='subsequent_periods',
        help_text="Previous measurement period for comparison"
    )

    # Currency and exchange rates
    functional_currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    presentation_currency = models.ForeignKey(
        Currency,
        on_delete=models.PROTECT,
        related_name='presentation_periods',
        null=True,
        blank=True
    )
    exchange_rate = models.DecimalField(
        max_digits=15,
        decimal_places=6,
        default=1.000000,
        help_text="Exchange rate from functional to presentation currency"
    )

    # Closing information
    closed_date = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='closed_periods'
    )

    # Audit trail
    notes = models.TextField(blank=True, help_text="Period-specific notes and comments")

    class Meta:
        db_table = 'measurement_period'
        ordering = ['-reporting_date', '-period_number']
        indexes = [
            models.Index(fields=['period_code']),
            models.Index(fields=['financial_year', 'period_number']),
            models.Index(fields=['start_date', 'end_date']),
            models.Index(fields=['status', 'is_current_period']),
            models.Index(fields=['reporting_date']),
        ]
        unique_together = [
            ('period_code', 'financial_year', 'period_number'),
        ]
        verbose_name = 'Measurement Period'
        verbose_name_plural = 'Measurement Periods'

    def __str__(self):
        return f"{self.period_name} ({self.start_date} to {self.end_date})"

    def clean(self):
        """Validate period dates and constraints"""
        from django.core.exceptions import ValidationError

        if self.start_date and self.end_date:
            if self.start_date >= self.end_date:
                raise ValidationError("Start date must be before end date")

        if self.reporting_date and self.end_date:
            if self.reporting_date < self.end_date:
                raise ValidationError("Reporting date cannot be before period end date")

    def save(self, *args, **kwargs):
        self.clean()

        # Ensure only one current period
        if self.is_current_period:
            MeasurementPeriod.objects.filter(
                is_current_period=True
            ).exclude(pk=self.pk).update(is_current_period=False)

        super().save(*args, **kwargs)

    def get_period_duration_days(self):
        """Get the duration of the period in days"""
        return (self.end_date - self.start_date).days + 1

    def is_period_closed(self):
        """Check if the period is closed or locked"""
        return self.status in ['CLOSED', 'LOCKED', 'ARCHIVED']

    def can_be_modified(self):
        """Check if the period can be modified"""
        return self.status in ['DRAFT', 'OPEN']

    def get_next_period(self):
        """Get the next measurement period"""
        return MeasurementPeriod.objects.filter(
            start_date__gt=self.end_date
        ).order_by('start_date').first()

    def get_previous_period(self):
        """Get the previous measurement period"""
        return MeasurementPeriod.objects.filter(
            end_date__lt=self.start_date
        ).order_by('-end_date').first()


class JournalEntry(BaseAuditModel):
    """Journal Entries for IFRS 17 Financial Reporting"""

    ENTRY_TYPE_CHOICES = [
        ('STANDARD', 'Standard Entry'),
        ('ADJUSTING', 'Adjusting Entry'),
        # ('OPENING', 'Opening Entry'),
        ('CLOSING', 'Closing Entry'),
        ('REVERSING', 'Reversing Entry'),
        ('RECLASSIFICATION', 'Reclassification Entry'),
        ('IFRS17_INITIAL', 'IFRS 17 Initial Recognition'),
        ('IFRS17_SUBSEQUENT', 'IFRS 17 Subsequent Measurement'),
        ('IFRS17_DERECOGNITION', 'IFRS 17 Derecognition'),
        ('IFRS17_MODIFICATION', 'IFRS 17 Contract Modification'),
    ]

    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('PENDING', 'Pending Approval'),
        ('APPROVED', 'Approved'),
        ('POSTED', 'Posted'),
        ('REVERSED', 'Reversed'),
        ('CANCELLED', 'Cancelled'),
    ]

    # IFRS17_COMPONENT_CHOICES = [
    #     ('LRC', 'Liability for Remaining Coverage'),
    #     ('LIC', 'Liability for Incurred Claims'),
    #     ('CSM', 'Contractual Service Margin'),
    #     ('RA', 'Risk Adjustment'),
    #     ('LC', 'Loss Component'),
    #     ('PAA', 'Premium Allocation Approach'),
    #     ('VFA', 'Variable Fee Approach'),
    #     ('GMM', 'General Measurement Model'),
    #     ('OTHER', 'Other'),
    #     ('N/A', 'Not Applicable'),
    # ]

    # Entry identification
    entry_number = models.CharField(max_length=50, db_index=True)
    entry_date = models.DateField()
    posting_date = models.DateField(null=True, blank=True)

    # Entry details
    entry_type = models.CharField(max_length=20, choices=ENTRY_TYPE_CHOICES)
    description = models.TextField()
    reference = models.CharField(max_length=100, blank=True, help_text="External reference number")

    # Status and workflow
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')

    # Accounts and amounts
    debit_account = models.ForeignKey(
        ChartOfAccounts,
        on_delete=models.PROTECT,
        related_name='debit_entries'
    )
    credit_account = models.ForeignKey(
        ChartOfAccounts,
        on_delete=models.PROTECT,
        related_name='credit_entries'
    )

    # Amounts
    amount = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        help_text="Entry amount (always positive)"
    )
    functional_currency_amount = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        help_text="Amount in functional currency"
    )

    # Currency information
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    exchange_rate = models.DecimalField(
        max_digits=15,
        decimal_places=6,
        default=1.000000,
        help_text="Exchange rate used for conversion"
    )

    # IFRS 17 specific fields
    ifrs17_component = models.CharField(
        max_length=30,
        choices=IFRS17_COMPONENT_CHOICES,
        default='N/A',
        help_text="IFRS 17 component classification"
    )

    # Contract and portfolio information
    contract = models.ForeignKey(
        'insurance_contracts.InsuranceContract',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='journal_entries'
    )
    cohort_group = models.ForeignKey(
        'insurance_contracts.CohortGroup',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='journal_entries'
    )
    valuation_run = models.ForeignKey(
        'ValuationRun',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='journal_entries',
        help_text="Valuation run that generated this journal entry"
    )
    product_line = models.CharField(
        max_length=100,
        blank=True,
        help_text="Product line for reconciliation purposes"
    )

    # Reversal tracking
    is_reversal = models.BooleanField(default=False)
    original_entry = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reversals'
    )
    reversal_reason = models.TextField(blank=True)

    # Approval workflow
    prepared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prepared_entries'
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_entries'
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='posted_entries'
    )

    # Timestamps
    approved_date = models.DateTimeField(null=True, blank=True)
    posted_date = models.DateTimeField(null=True, blank=True)

    # Additional metadata
    source_system = models.CharField(
        max_length=50,
        blank=True,
        help_text="Source system that generated this entry"
    )
    batch_id = models.CharField(
        max_length=50,
        blank=True,
        help_text="Batch identifier for grouped entries"
    )
    notes = models.TextField(blank=True)

    class Meta:
        db_table = 'journal_entries'
        ordering = ['-entry_date', '-entry_number']
        indexes = [
            models.Index(fields=['entry_date', 'posting_date']),
            models.Index(fields=['status', 'entry_type']),
            models.Index(fields=['debit_account', 'credit_account']),
            models.Index(fields=['ifrs17_component']),
            models.Index(fields=['contract', 'cohort_group']),
            models.Index(fields=['valuation_run']),
            models.Index(fields=['product_line']),
            models.Index(fields=['batch_id']),
        ]
        unique_together = []
        verbose_name = 'Journal Entry'
        verbose_name_plural = 'Journal Entries'

    def __str__(self):
        return f"{self.entry_number} - {self.description[:50]}"

    def clean(self):
        """Validate journal entry constraints"""
        from django.core.exceptions import ValidationError

        # Check if accounts are set before validation
        if not self.debit_account_id:
            raise ValidationError("Debit account is required")
        
        if not self.credit_account_id:
            raise ValidationError("Credit account is required")

        # Validate that debit and credit accounts are different
        if self.debit_account == self.credit_account:
            raise ValidationError("Debit and credit accounts must be different")

        # Validate that accounts allow posting
        if not self.debit_account.allow_posting:
            raise ValidationError(f"Debit account {self.debit_account} does not allow posting")

        if not self.credit_account.allow_posting:
            raise ValidationError(f"Credit account {self.credit_account} does not allow posting")

        # Validate amount is positive
        if self.amount <= 0:
            raise ValidationError("Entry amount must be positive")

    def save(self, *args, **kwargs):
        self.clean()

        # Auto-generate entry number if not provided
        if not self.entry_number:
            self.entry_number = self.generate_entry_number()

        # Calculate functional currency amount
        # For now, assume functional currency is the same as transaction currency
        self.functional_currency_amount = self.amount
        self.exchange_rate = 1.000000

        super().save(*args, **kwargs)

    def generate_entry_number(self):
        """Generate a unique entry number"""
        year = self.entry_date.year

        # Get the next sequence number for this year
        last_entry = JournalEntry.objects.filter(
            entry_number__startswith=f"JE-{year}"
        ).order_by('-entry_number').first()

        if last_entry:
            # Extract sequence number from last entry
            try:
                last_seq = int(last_entry.entry_number.split('-')[-1])
                next_seq = last_seq + 1
            except (ValueError, IndexError):
                next_seq = 1
        else:
            next_seq = 1

        return f"JE-{year}-{next_seq:06d}"

    def _get_measurement_model(self):
        """Determine measurement model based on IFRS 17 component"""
        component_to_model = {
            'LRC': 'PAA',
            'LIC': 'PAA', 
            'CSM': 'GMM',
            'RA': 'GMM',
            'LC': 'GMM',
            'PAA': 'PAA',
            'VFA': 'VFA',
            'GMM': 'GMM',
        }
        return component_to_model.get(self.ifrs17_component, 'NONE')

    def post(self, user=None):
        """Post the journal entry"""
        if self.status != 'APPROVED':
            raise ValueError("Entry must be approved before posting")

        self.status = 'POSTED'
        self.posted_date = timezone.now()
        self.posted_by = user
        self.posting_date = timezone.now().date()
        self.save()

    def approve(self, user=None):
        """Post the journal entry"""
        if not self.can_be_modified():
            raise ValueError("Entry must be pending or draft before approving")

        self.status = 'APPROVED'
        self.approved_date = timezone.now()
        self.approved_by = user
        self.approved_date = timezone.now().date()
        self.save()

    @property
    def is_posted(self):
        return  self.status == 'POSTED'

    def can_be_modified(self):
        """Check if the entry can be modified"""
        return self.status in ['DRAFT', 'PENDING']

    def can_be_posted(self):
        """Check if the entry can be posted"""
        return self.status == 'APPROVED'


class GeneralLedger(BaseAuditModel):
    """
    Enterprise General Ledger system for IFRS 17 financial reporting.
    Tracks all financial transactions and maintains account balances.
    """

    # --- LEDGER ENTRY IDENTIFICATION ---
    ENTRY_SOURCE_CHOICES = [
        ('MANUAL', 'Manual Entry'),
        ('AUTOMATED', 'Automated System'),
        ('IFRS17_ENGINE', 'IFRS 17 Calculation Engine'),
        ('SUBSYSTEM', 'Subsystem Integration'),
        ('ADJUSTMENT', 'Adjusting Entry'),
        ('RECLASS', 'Reclassification'),
        ('CLOSING', 'Closing Entry'),
    ]

    ENTRY_STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('POSTED', 'Posted'),
        ('LOCKED', 'Locked'),
        ('REVERSED', 'Reversed'),
        ('ARCHIVED', 'Archived'),
    ]

    # --- CORE RELATIONSHIPS ---
    account = models.ForeignKey(
        ChartOfAccounts,
        on_delete=models.PROTECT,
        related_name='ledger_entries',
        help_text="Chart of Accounts entry"
    )

    # Optional links to specific contracts or cohorts
    contract = models.ForeignKey(
        'insurance_contracts.InsuranceContract',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ledger_entries'
    )

    cohort_group = models.ForeignKey(
        'insurance_contracts.CohortGroup',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ledger_entries'
    )

    # Direct relationship to Journal Entry
    journal_entry = models.ForeignKey(
        'JournalEntry',
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='general_ledger_entries',
        help_text="Journal entry that created this ledger entry"
    )

    # --- ENTRY IDENTIFICATION ---
    entry_number = models.CharField(
        max_length=50,
        db_index=True,
        help_text="Unique journal entry number"
    )

    entry_date = models.DateField(
        help_text="Effective date of the entry"
    )

    posting_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date when entry was posted to GL"
    )

    entry_source = models.CharField(
        max_length=20,
        choices=ENTRY_SOURCE_CHOICES,
        default='AUTOMATED',
        help_text="Source system of this entry"
    )

    entry_status = models.CharField(
        max_length=20,
        choices=ENTRY_STATUS_CHOICES,
        default='DRAFT',
        help_text="Current status of the entry"
    )

    # --- AMOUNTS AND BALANCES ---
    # Local currency amounts
    debit_amount = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="Debit amount in transaction currency"
    )

    credit_amount = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="Credit amount in transaction currency"
    )

    # Functional currency amounts (for consolidation)
    debit_amount_functional = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="Debit amount in functional currency"
    )

    credit_amount_functional = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text="Credit amount in functional currency"
    )

    # --- BALANCE TRACKING ---
    opening_balance_debit = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Opening debit balance for the period"
    )

    opening_balance_credit = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Opening credit balance for the period"
    )

    closing_balance_debit = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Closing debit balance after this entry"
    )

    closing_balance_credit = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Closing credit balance after this entry"
    )

    # --- CURRENCY INFORMATION ---
    transaction_currency = models.ForeignKey(
        Currency,
        on_delete=models.PROTECT,
        related_name='transaction_ledger_entries',
        help_text="Currency of the original transaction"
    )

    exchange_rate = models.DecimalField(
        max_digits=15,
        decimal_places=6,
        default=Decimal('1.000000'),
        help_text="Exchange rate used for conversion"
    )

    # --- IFRS 17 SPECIFIC FIELDS ---
    ifrs17_component = models.CharField(
        max_length=20,
        choices=IFRS17_COMPONENT_CHOICES,
        default='NONE',
        help_text="IFRS 17 component this entry relates to"
    )

    measurement_model = models.CharField(
        max_length=10,
        choices=[
            ('PAA', 'Premium Allocation Approach'),
            ('GMM', 'General Measurement Model'),
            ('VFA', 'Variable Fee Approach'),
            ('NONE', 'Not Applicable'),
        ],
        default='NONE',
        help_text="Measurement model for insurance contracts"
    )

    is_insurance_contract_entry = models.BooleanField(
        default=False,
        help_text="Whether this entry relates to insurance contract accounting"
    )

    # --- REFERENCE AND DESCRIPTIVE FIELDS ---
    reference = models.CharField(
        max_length=100,
        blank=True,
        help_text="External reference number"
    )

    description = models.TextField(
        blank=True,
        help_text="Description of the journal entry"
    )

    narrative = models.TextField(
        blank=True,
        help_text="Detailed narrative explaining the entry"
    )

    # --- AUDIT AND CONTROL FIELDS ---
    batch_id = models.CharField(
        max_length=50,
        blank=True,
        help_text="Batch identifier for grouped entries"
    )

    subsystem_reference = models.CharField(
        max_length=100,
        blank=True,
        help_text="Reference from source subsystem"
    )

    is_reversal = models.BooleanField(
        default=False,
        help_text="Whether this is a reversal entry"
    )

    reversed_entry = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reversals',
        help_text="Original entry that was reversed"
    )

    reversal_reason = models.TextField(
        blank=True,
        help_text="Reason for reversal"
    )

    # --- APPROVAL WORKFLOW ---
    prepared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prepared_ledger_entries'
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_ledger_entries'
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_ledger_entries'
    )

    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='posted_ledger_entries'
    )

    # --- TIMESTAMPS ---
    prepared_date = models.DateTimeField(null=True, blank=True)
    reviewed_date = models.DateTimeField(null=True, blank=True)
    approved_date = models.DateTimeField(null=True, blank=True)
    posted_date = models.DateTimeField(null=True, blank=True)
    reversed_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'general_ledger'
        ordering = ['entry_date', 'entry_number', 'account__account_code']
        indexes = [
            models.Index(fields=['account']),
            models.Index(fields=['entry_date', 'entry_status']),
            models.Index(fields=['entry_number']),
            models.Index(fields=['ifrs17_component', 'measurement_model']),
            models.Index(fields=['contract', 'cohort_group']),
            models.Index(fields=['batch_id']),
            models.Index(fields=['entry_status', 'posting_date']),
        ]
        unique_together = []

    def __str__(self):
        return f"{self.entry_number} - {self.account.account_code} - {self.entry_date}"

    def clean(self):
        """Validate ledger entry constraints."""
        from django.core.exceptions import ValidationError

        super().clean()

        # Validate debit/credit amounts
        if self.debit_amount > 0 and self.credit_amount > 0:
            raise ValidationError("Entry cannot have both debit and credit amounts")

        if self.debit_amount == 0 and self.credit_amount == 0:
            raise ValidationError("Entry must have either debit or credit amount")

        # Validate account allows posting
        if not self.account.allow_posting:
            raise ValidationError(f"Account {self.account.account_code} does not allow posting")

        # Validate currency consistency
        if self.transaction_currency != self.account.currency:
            raise ValidationError("Transaction currency must match account currency")

    def save(self, *args, **kwargs):
        """Custom save logic for ledger entries."""
        # Generate entry number if not provided
        if not self.entry_number:
            self.entry_number = self._generate_entry_number()

        # Calculate functional currency amounts
        self._calculate_functional_amounts()

        # Calculate balances if posting
        if self.entry_status == 'POSTED' and not self.posting_date:
            self._calculate_balances()
            self.posting_date = timezone.now().date()

        self.clean()
        super().save(*args, **kwargs)

    def _generate_entry_number(self):
        """Generate unique journal entry number."""
        from django.db.models import Max

        # Get max entry number for all entries
        max_entry = GeneralLedger.objects.all().aggregate(
            max_number=Max('entry_number')
        )['max_number']

        if max_entry:
            try:
                # Extract numeric part and increment
                numeric_part = int(max_entry.split('-')[-1])
                next_number = numeric_part + 1
            except (ValueError, IndexError):
                next_number = 1
        else:
            next_number = 1

        year = self.entry_date.year
        return f"GL-{year}-{next_number:06d}"

    def _calculate_functional_amounts(self):
        """Calculate functional currency amounts."""
        # For now, assume functional currency is the same as transaction currency
        self.debit_amount_functional = self.debit_amount
        self.credit_amount_functional = self.credit_amount
        self.exchange_rate = Decimal('1.000000')

    def _calculate_balances(self):
        """Calculate opening and closing balances."""
        # Get previous entry for this account
        previous_entry = GeneralLedger.objects.filter(
            account=self.account,
            entry_status='POSTED',
            entry_date__lt=self.entry_date
        ).order_by('-entry_date', '-id').first()

        if previous_entry:
            # Continue from previous entry's closing balance
            self.opening_balance_debit = previous_entry.closing_balance_debit
            self.opening_balance_credit = previous_entry.closing_balance_credit
        else:
            # First entry for this account
            self.opening_balance_debit = Decimal('0.00')
            self.opening_balance_credit = Decimal('0.00')

        # Calculate closing balance
        if self.account.normal_balance == 'DEBIT':
            self.closing_balance_debit = (
                    self.opening_balance_debit + self.debit_amount - self.credit_amount
            )
            self.closing_balance_credit = self.opening_balance_credit
        else:
            self.closing_balance_credit = (
                    self.opening_balance_credit + self.credit_amount - self.debit_amount
            )
            self.closing_balance_debit = self.opening_balance_debit

        # Ensure balances don't go negative (for demonstration - real accounting would handle differently)
        if self.closing_balance_debit < 0:
            self.closing_balance_credit += abs(self.closing_balance_debit)
            self.closing_balance_debit = Decimal('0.00')

        if self.closing_balance_credit < 0:
            self.closing_balance_debit += abs(self.closing_balance_credit)
            self.closing_balance_credit = Decimal('0.00')

    # --- BUSINESS LOGIC METHODS ---

    def post(self, user=None):
        """Post the journal entry to the general ledger."""
        if self.entry_status != 'DRAFT':
            raise ValueError("Only draft entries can be posted")

        self.entry_status = 'POSTED'
        self.posted_by = user
        self.posted_date = timezone.now().date()
        self.save()

        # Update account balances
        self._update_account_balances()

    def reverse(self, reversal_date, reason, user=None):
        """Create a reversal entry for this journal entry."""
        if self.entry_status != 'POSTED':
            raise ValueError("Only posted entries can be reversed")

        reversal = GeneralLedger.objects.create(
            account=self.account,
            entry_date=reversal_date,
            entry_source='ADJUSTMENT',
            entry_status='POSTED',
            debit_amount=self.credit_amount,  # Swap amounts
            credit_amount=self.debit_amount,
            transaction_currency=self.transaction_currency,
            exchange_rate=self.exchange_rate,
            description=f"Reversal of {self.entry_number}: {reason}",
            reference=self.reference,
            ifrs17_component=self.ifrs17_component,
            measurement_model=self.measurement_model,
            is_reversal=True,
            reversed_entry=self,
            reversal_reason=reason,
            prepared_by=user,
            reviewed_by=user,
            approved_by=user,
            posted_by=user,
            posted_date=timezone.now().date()
        )

        # Mark original as reversed
        self.entry_status = 'REVERSED'
        self.reversed_date = timezone.now()
        self.save()

        return reversal

    def get_net_amount(self):
        """Get net amount for this entry."""
        if self.debit_amount > 0:
            return self.debit_amount
        else:
            return -self.credit_amount  # Negative for credits

    def get_net_amount_functional(self):
        """Get net amount in functional currency."""
        if self.debit_amount_functional > 0:
            return self.debit_amount_functional
        else:
            return -self.credit_amount_functional

    def validate_balance(self):
        """Validate that the entry maintains accounting equation."""
        # For a single entry, debits should equal credits
        if self.debit_amount != self.credit_amount:
            return False, "Debits do not equal credits in this entry"

        # Check if entry would cause negative balance
        if self.account.normal_balance == 'DEBIT':
            if (self.opening_balance_debit + self.debit_amount - self.credit_amount) < 0:
                return False, "Would result in negative debit balance"
        else:
            if (self.opening_balance_credit + self.credit_amount - self.debit_amount) < 0:
                return False, "Would result in negative credit balance"

        return True, "Balance validation passed"

    def _update_account_balances(self):
        """Update running balances for subsequent entries."""
        subsequent_entries = GeneralLedger.objects.filter(
            account=self.account,
            period=self.period,
            entry_date__gte=self.entry_date,
            entry_status='POSTED'
        ).exclude(id=self.id).order_by('entry_date', 'id')

        for entry in subsequent_entries:
            entry.save()  # This


class ProfitAndLoss(BaseAuditModel):
    """Profit and Loss Statement for IFRS 17 Financial Reporting"""

    # Link to measurement period
    measurement_period = models.ForeignKey(
        MeasurementPeriod,
        on_delete=models.CASCADE,
        related_name='profit_and_loss_statements'
    )

    # Statement identification
    statement_name = models.CharField(max_length=200, default="Profit and Loss Statement")
    statement_date = models.DateField(help_text="Statement as of date")

    # Currency information
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)

    # Product line breakdown
    product_line = models.CharField(
        max_length=100,
        blank=True,
        help_text="Product line for segment reporting"
    )

    # IFRS 17 Insurance Revenue
    insurance_revenue = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance revenue under IFRS 17"
    )

    # IFRS 17 Insurance Service Expenses
    incurred_claims = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Incurred claims and other insurance service expenses"
    )

    amortization_of_acquisition_costs = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Amortization of insurance acquisition cash flows"
    )

    changes_in_liabilities_for_remaining_coverage = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Changes in liabilities for remaining coverage"
    )

    changes_in_liabilities_for_incurred_claims = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Changes in liabilities for incurred claims"
    )

    # Insurance Service Result
    insurance_service_result = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance service result (calculated)"
    )

    # Investment Income/Expenses
    investment_income = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Investment income"
    )

    investment_expenses = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Investment expenses"
    )

    # Insurance Finance Income/Expenses
    insurance_finance_income = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance finance income"
    )

    insurance_finance_expenses = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance finance expenses"
    )

    # Net Insurance Finance Result
    net_insurance_finance_result = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Net insurance finance result (calculated)"
    )

    # Other Income and Expenses
    other_income = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Other income"
    )

    other_expenses = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Other expenses"
    )

    # Operating Expenses
    administrative_expenses = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Administrative expenses"
    )

    distribution_expenses = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Distribution expenses"
    )

    # Finance Costs
    finance_costs = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Finance costs"
    )

    # Profit Before Tax
    profit_before_tax = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Profit before tax (calculated)"
    )

    # Tax
    income_tax_expense = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Income tax expense"
    )

    # Net Profit
    net_profit = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Net profit for the period (calculated)"
    )

    # IFRS 17 Component Breakdown
    csm_release = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Contractual Service Margin release"
    )

    risk_adjustment_release = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Risk adjustment release"
    )

    loss_component_changes = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Changes in loss component"
    )

    # Functional currency amounts
    insurance_revenue_functional = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance revenue in functional currency"
    )

    net_profit_functional = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Net profit in functional currency"
    )

    # Exchange rate information
    average_exchange_rate = models.DecimalField(
        max_digits=15,
        decimal_places=6,
        default=1.000000,
        help_text="Average exchange rate for the period"
    )

    # Status and control
    is_finalized = models.BooleanField(
        default=False,
        help_text="Whether the statement is finalized"
    )

    finalized_date = models.DateTimeField(null=True, blank=True)
    finalized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='finalized_pl_statements'
    )

    # Audit and approval
    prepared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prepared_pl_statements'
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_pl_statements'
    )

    notes = models.TextField(blank=True, help_text="Statement notes and comments")

    class Meta:
        db_table = 'profit_and_loss'
        ordering = ['-statement_date', 'product_line']
        indexes = [
            models.Index(fields=['measurement_period', 'statement_date']),
            models.Index(fields=['product_line']),
            models.Index(fields=['currency']),
            models.Index(fields=['is_finalized']),
            models.Index(fields=['statement_date']),
        ]
        unique_together = [
            ('measurement_period', 'product_line'),
        ]
        verbose_name = 'Profit and Loss Statement'
        verbose_name_plural = 'Profit and Loss Statements'

    def __str__(self):
        product_suffix = f" - {self.product_line}" if self.product_line else ""
        return f"P&L {self.measurement_period.period_name}{product_suffix}"

    def calculate_totals(self):
        """Calculate derived totals"""
        # Calculate Insurance Service Result
        self.insurance_service_result = (
                self.insurance_revenue -
                self.incurred_claims -
                self.amortization_of_acquisition_costs -
                self.changes_in_liabilities_for_remaining_coverage -
                self.changes_in_liabilities_for_incurred_claims
        )

        # Calculate Net Insurance Finance Result
        self.net_insurance_finance_result = (
                self.insurance_finance_income - self.insurance_finance_expenses
        )

        # Calculate Profit Before Tax
        self.profit_before_tax = (
                self.insurance_service_result +
                self.investment_income -
                self.investment_expenses +
                self.net_insurance_finance_result +
                self.other_income -
                self.other_expenses -
                self.administrative_expenses -
                self.distribution_expenses -
                self.finance_costs
        )

        # Calculate Net Profit
        self.net_profit = self.profit_before_tax - self.income_tax_expense

        # Calculate functional currency amounts
        if self.currency != self.measurement_period.functional_currency:
            self.insurance_revenue_functional = self.insurance_revenue * self.average_exchange_rate
            self.net_profit_functional = self.net_profit * self.average_exchange_rate
        else:
            self.insurance_revenue_functional = self.insurance_revenue
            self.net_profit_functional = self.net_profit
            self.average_exchange_rate = 1.000000

    # def refresh_from_general_ledger(self):
    #     """Refresh P&L from general ledger balances"""
    #     from django.db.models import Sum
    #
    #     # Get general ledger entries for this period and product line
    #     gl_filter = {
    #         'measurement_period': self.measurement_period,
    #         'account__account_type__in': ['REVENUE', 'EXPENSE']
    #     }
    #
    #     if self.product_line:
    #         gl_filter['product_line'] = self.product_line
    #
    #     gl_entries = GeneralLedger.objects.filter(**gl_filter)
    #
    #     # Reset all amounts
    #     revenue_accounts = gl_entries.filter(account__account_type='REVENUE')
    #     expense_accounts = gl_entries.filter(account__account_type='EXPENSE')
    #
    #     # Map specific account categories to P&L line items
    #     # This would need to be customized based on your chart of accounts
    #
    #     # Insurance Revenue
    #     insurance_revenue_total = revenue_accounts.filter(
    #         account__account_category='INSURANCE_REVENUE'
    #     ).aggregate(total=Sum('closing_balance'))['total'] or 0
    #     self.insurance_revenue = insurance_revenue_total
    #
    #     # Claims and expenses
    #     claims_total = expense_accounts.filter(
    #         account__account_category='CLAIMS_EXPENSE'
    #     ).aggregate(total=Sum('closing_balance'))['total'] or 0
    #     self.incurred_claims = claims_total
    #
    #     # Administrative expenses
    #     admin_total = expense_accounts.filter(
    #         account__account_category='ADMINISTRATIVE_EXPENSE'
    #     ).aggregate(total=Sum('closing_balance'))['total'] or 0
    #     self.administrative_expenses = admin_total
    #
    #     # Investment income
    #     investment_income_total = revenue_accounts.filter(
    #         account__account_category='INVESTMENT_INCOME'
    #     ).aggregate(total=Sum('closing_balance'))['total'] or 0
    #     self.investment_income = investment_income_total
    #
    #     # Calculate totals
    #     self.calculate_totals()
    #
    def get_total_revenue(self):
        """Get total revenue"""
        return (
                self.insurance_revenue +
                self.investment_income +
                self.insurance_finance_income +
                self.other_income
        )

    def get_total_expenses(self):
        """Get total expenses"""
        return (
                self.incurred_claims +
                self.amortization_of_acquisition_costs +
                self.changes_in_liabilities_for_remaining_coverage +
                self.changes_in_liabilities_for_incurred_claims +
                self.investment_expenses +
                self.insurance_finance_expenses +
                self.other_expenses +
                self.administrative_expenses +
                self.distribution_expenses +
                self.finance_costs +
                self.income_tax_expense
        )

    def get_margin_percentage(self):
        """Get profit margin percentage"""
        total_revenue = self.get_total_revenue()
        if total_revenue > 0:
            return (self.net_profit / total_revenue) * 100
        return 0

    def save(self, *args, **kwargs):
        # Calculate totals before saving
        self.calculate_totals()

        # Set statement date from measurement period if not set
        if not self.statement_date:
            self.statement_date = self.measurement_period.end_date

        super().save(*args, **kwargs)

    def finalize(self, user=None):
        """Finalize the statement"""
        if self.is_finalized:
            raise ValueError("Statement is already finalized")

        self.is_finalized = True
        self.finalized_date = timezone.now()
        self.finalized_by = user
        self.save()

    def can_be_modified(self):
        """Check if the statement can be modified"""
        return not self.is_finalized and self.measurement_period.can_be_modified()


class ProductLineReconciliation(BaseAuditModel):
    """Reconciliation of product lines between measurement periods"""

    # Base measurement period (current period)
    base_measurement_period = models.ForeignKey(
        MeasurementPeriod,
        on_delete=models.CASCADE,
        related_name='base_reconciliations'
    )

    # Comparison measurement period (previous period)
    comparison_measurement_period = models.ForeignKey(
        MeasurementPeriod,
        on_delete=models.CASCADE,
        related_name='comparison_reconciliations'
    )

    # Product line being reconciled
    product_line = models.CharField(
        max_length=100,
        help_text="Product line being reconciled"
    )

    # Reconciliation identification
    reconciliation_name = models.CharField(
        max_length=200,
        help_text="Name of the reconciliation"
    )

    reconciliation_type = models.CharField(
        max_length=50,
        choices=[
            ('PROFIT_LOSS', 'Profit & Loss Reconciliation'),
            ('BALANCE_SHEET', 'Balance Sheet Reconciliation'),
            ('TRIAL_BALANCE', 'Trial Balance Reconciliation'),
            ('GENERAL_LEDGER', 'General Ledger Reconciliation'),
            ('IFRS17_COMPONENTS', 'IFRS 17 Components Reconciliation'),
        ],
        help_text="Type of reconciliation"
    )

    # Currency
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)

    # Base period amounts
    base_opening_balance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Opening balance in base period"
    )

    base_closing_balance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Closing balance in base period"
    )

    base_period_movement = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Net movement in base period"
    )

    # Comparison period amounts
    comparison_opening_balance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Opening balance in comparison period"
    )

    comparison_closing_balance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Closing balance in comparison period"
    )

    comparison_period_movement = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Net movement in comparison period"
    )

    # Variance analysis
    opening_balance_variance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Variance in opening balances"
    )

    closing_balance_variance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Variance in closing balances"
    )

    period_movement_variance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Variance in period movements"
    )

    # Variance percentages
    opening_balance_variance_pct = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=0.0000,
        help_text="Opening balance variance percentage"
    )

    closing_balance_variance_pct = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=0.0000,
        help_text="Closing balance variance percentage"
    )

    period_movement_variance_pct = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=0.0000,
        help_text="Period movement variance percentage"
    )

    # IFRS 17 specific reconciliation fields
    ifrs17_component = models.CharField(
        max_length=50,
        choices=[
            ('LRC', 'Liability for Remaining Coverage'),
            ('LIC', 'Liability for Incurred Claims'),
            ('CSM', 'Contractual Service Margin'),
            ('RA', 'Risk Adjustment'),
            ('LC', 'Loss Component'),
            ('FCF', 'Fulfilment Cash Flows'),
        ],
        blank=True,
        help_text="IFRS 17 component being reconciled"
    )

    # Contract and portfolio information
    contract_group = models.CharField(
        max_length=100,
        blank=True,
        help_text="Contract group identifier"
    )

    portfolio = models.CharField(
        max_length=100,
        blank=True,
        help_text="Portfolio identifier"
    )

    cohort = models.CharField(
        max_length=100,
        blank=True,
        help_text="Cohort identifier"
    )

    # Reconciliation status
    reconciliation_status = models.CharField(
        max_length=50,
        choices=[
            ('DRAFT', 'Draft'),
            ('IN_REVIEW', 'In Review'),
            ('APPROVED', 'Approved'),
            ('REJECTED', 'Rejected'),
        ],
        default='DRAFT',
        help_text="Status of the reconciliation"
    )

    # Tolerance and materiality
    materiality_threshold = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Materiality threshold for variances"
    )

    tolerance_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0.00,
        help_text="Tolerance percentage for variances"
    )

    is_within_tolerance = models.BooleanField(
        default=True,
        help_text="Whether variances are within tolerance"
    )

    # Explanations and comments
    variance_explanation = models.TextField(
        blank=True,
        help_text="Explanation for significant variances"
    )

    reconciliation_notes = models.TextField(
        blank=True,
        help_text="Additional reconciliation notes"
    )

    # Approval workflow
    prepared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prepared_reconciliations'
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_reconciliations'
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_reconciliations'
    )

    approved_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'product_line_reconciliation'
        ordering = ['-base_measurement_period__end_date', 'product_line', 'reconciliation_type']
        indexes = [
            models.Index(fields=['base_measurement_period', 'product_line']),
            models.Index(fields=['comparison_measurement_period', 'product_line']),
            models.Index(fields=['reconciliation_type']),
            models.Index(fields=['reconciliation_status']),
            models.Index(fields=['ifrs17_component']),
            models.Index(fields=['is_within_tolerance']),
        ]
        unique_together = [
            ('base_measurement_period', 'comparison_measurement_period', 'product_line', 'reconciliation_type',
             'ifrs17_component'),
        ]
        verbose_name = 'Product Line Reconciliation'
        verbose_name_plural = 'Product Line Reconciliations'

    def __str__(self):
        return f"{self.reconciliation_type} - {self.product_line} ({self.base_measurement_period.period_name} vs {self.comparison_measurement_period.period_name})"

    def calculate_variances(self):
        """Calculate all variances and percentages"""
        # Calculate absolute variances
        self.opening_balance_variance = self.base_opening_balance - self.comparison_opening_balance
        self.closing_balance_variance = self.base_closing_balance - self.comparison_closing_balance
        self.period_movement_variance = self.base_period_movement - self.comparison_period_movement

        # Calculate percentage variances
        if self.comparison_opening_balance != 0:
            self.opening_balance_variance_pct = (self.opening_balance_variance / abs(
                self.comparison_opening_balance)) * 100
        else:
            self.opening_balance_variance_pct = 0

        if self.comparison_closing_balance != 0:
            self.closing_balance_variance_pct = (self.closing_balance_variance / abs(
                self.comparison_closing_balance)) * 100
        else:
            self.closing_balance_variance_pct = 0

        if self.comparison_period_movement != 0:
            self.period_movement_variance_pct = (self.period_movement_variance / abs(
                self.comparison_period_movement)) * 100
        else:
            self.period_movement_variance_pct = 0

        # Check if within tolerance
        max_variance_pct = max(
            abs(self.opening_balance_variance_pct),
            abs(self.closing_balance_variance_pct),
            abs(self.period_movement_variance_pct)
        )

        max_variance_amount = max(
            abs(self.opening_balance_variance),
            abs(self.closing_balance_variance),
            abs(self.period_movement_variance)
        )

        self.is_within_tolerance = (
                max_variance_pct <= self.tolerance_percentage and
                max_variance_amount <= self.materiality_threshold
        )

    def refresh_from_source_data(self):
        """Refresh reconciliation data from source models"""
        if self.reconciliation_type == 'PROFIT_LOSS':
            self._refresh_from_profit_loss()
        elif self.reconciliation_type == 'BALANCE_SHEET':
            self._refresh_from_balance_sheet()
        elif self.reconciliation_type == 'TRIAL_BALANCE':
            self._refresh_from_trial_balance()
        elif self.reconciliation_type == 'GENERAL_LEDGER':
            self._refresh_from_general_ledger()
        elif self.reconciliation_type == 'IFRS17_COMPONENTS':
            self._refresh_from_ifrs17_components()

        # Calculate variances after refreshing data
        self.calculate_variances()

    def _refresh_from_profit_loss(self):
        """Refresh from Profit & Loss statements"""
        try:
            base_pl = ProfitAndLoss.objects.get(
                measurement_period=self.base_measurement_period,
                product_line=self.product_line
            )
            self.base_closing_balance = base_pl.net_profit
            self.base_period_movement = base_pl.net_profit
        except ProfitAndLoss.DoesNotExist:
            self.base_closing_balance = 0
            self.base_period_movement = 0

        try:
            comparison_pl = ProfitAndLoss.objects.get(
                measurement_period=self.comparison_measurement_period,
                product_line=self.product_line
            )
            self.comparison_closing_balance = comparison_pl.net_profit
            self.comparison_period_movement = comparison_pl.net_profit
        except ProfitAndLoss.DoesNotExist:
            self.comparison_closing_balance = 0
            self.comparison_period_movement = 0

    def _refresh_from_balance_sheet(self):
        """Refresh from Balance Sheet statements"""
        try:
            base_bs = BalanceSheet.objects.get(
                measurement_period=self.base_measurement_period,
                product_line=self.product_line
            )
            self.base_closing_balance = base_bs.total_equity
        except BalanceSheet.DoesNotExist:
            self.base_closing_balance = 0

        try:
            comparison_bs = BalanceSheet.objects.get(
                measurement_period=self.comparison_measurement_period,
                product_line=self.product_line
            )
            self.comparison_closing_balance = comparison_bs.total_equity
        except BalanceSheet.DoesNotExist:
            self.comparison_closing_balance = 0

        # For balance sheet, opening balance is the previous period's closing
        self.base_opening_balance = self.comparison_closing_balance
        self.comparison_opening_balance = 0  # Would need previous period data

        # Period movement is the change in equity
        self.base_period_movement = self.base_closing_balance - self.base_opening_balance
        self.comparison_period_movement = self.comparison_closing_balance - self.comparison_opening_balance

    # def _refresh_from_trial_balance(self):
    #     """Refresh from Trial Balance"""
    #     from django.db.models import Sum
    #
    #     # Base period trial balance
    #     base_tb = TrialBalance.objects.filter(
    #         measurement_period=self.base_measurement_period,
    #         product_line=self.product_line
    #     ).aggregate(
    #         opening=Sum('opening_balance_debit') - Sum('opening_balance_credit'),
    #         closing=Sum('closing_balance_debit') - Sum('closing_balance_credit')
    #     )
    #
    #     self.base_opening_balance = base_tb['opening'] or 0
    #     self.base_closing_balance = base_tb['closing'] or 0
    #     self.base_period_movement = self.base_closing_balance - self.base_opening_balance
    #
    #     # Comparison period trial balance
    #     comparison_tb = TrialBalance.objects.filter(
    #         measurement_period=self.comparison_measurement_period,
    #         product_line=self.product_line
    #     ).aggregate(
    #         opening=Sum('opening_balance_debit') - Sum('opening_balance_credit'),
    #         closing=Sum('closing_balance_debit') - Sum('closing_balance_credit')
    #     )
    #
    #     self.comparison_opening_balance = comparison_tb['opening'] or 0
    #     self.comparison_closing_balance = comparison_tb['closing'] or 0
    #     self.comparison_period_movement = self.comparison_closing_balance - self.comparison_opening_balance
    #
    # def _refresh_from_general_ledger(self):
    #     """Refresh from General Ledger"""
    #     from django.db.models import Sum
    #
    #     # Base period general ledger
    #     base_gl = GeneralLedger.objects.filter(
    #         measurement_period=self.base_measurement_period,
    #         product_line=self.product_line
    #     ).aggregate(
    #         opening=Sum('opening_balance_local'),
    #         closing=Sum('closing_balance_local')
    #     )
    #
    #     self.base_opening_balance = base_gl['opening'] or 0
    #     self.base_closing_balance = base_gl['closing'] or 0
    #     self.base_period_movement = self.base_closing_balance - self.base_opening_balance
    #
    #     # Comparison period general ledger
    #     comparison_gl = GeneralLedger.objects.filter(
    #         measurement_period=self.comparison_measurement_period,
    #         product_line=self.product_line
    #     ).aggregate(
    #         opening=Sum('opening_balance_local'),
    #         closing=Sum('closing_balance_local')
    #     )
    #
    #     self.comparison_opening_balance = comparison_gl['opening'] or 0
    #     self.comparison_closing_balance = comparison_gl['closing'] or 0
    #     self.comparison_period_movement = self.comparison_closing_balance - self.comparison_opening_balance
    #
    # def _refresh_from_ifrs17_components(self):
    #     """Refresh from IFRS 17 component data"""
    #     # This would be implemented based on specific IFRS 17 component tracking
    #     # For now, we'll use general ledger data filtered by IFRS 17 component
    #     from django.db.models import Sum
    #
    #     if not self.ifrs17_component:
    #         return
    #
    #     # Base period IFRS 17 component data
    #     base_component = GeneralLedger.objects.filter(
    #         measurement_period=self.base_measurement_period,
    #         product_line=self.product_line,
    #         ifrs17_component=self.ifrs17_component
    #     ).aggregate(
    #         opening=Sum('opening_balance_local'),
    #         closing=Sum('closing_balance_local')
    #     )
    #
    #     self.base_opening_balance = base_component['opening'] or 0
    #     self.base_closing_balance = base_component['closing'] or 0
    #     self.base_period_movement = self.base_closing_balance - self.base_opening_balance
    #
    #     # Comparison period IFRS 17 component data
    #     comparison_component = GeneralLedger.objects.filter(
    #         measurement_period=self.comparison_measurement_period,
    #         product_line=self.product_line,
    #         ifrs17_component=self.ifrs17_component
    #     ).aggregate(
    #         opening=Sum('opening_balance_local'),
    #         closing=Sum('closing_balance_local')
    #     )
    #
    #     self.comparison_opening_balance = comparison_component['opening'] or 0
    #     self.comparison_closing_balance = comparison_component['closing'] or 0
    #     self.comparison_period_movement = self.comparison_closing_balance - self.comparison_opening_balance
    #
    def save(self, *args, **kwargs):
        # Calculate variances before saving
        self.calculate_variances()

        # Set reconciliation name if not provided
        if not self.reconciliation_name:
            self.reconciliation_name = f"{self.reconciliation_type} - {self.product_line}"

        super().save(*args, **kwargs)

    def approve(self, user=None):
        """Approve the reconciliation"""
        if self.reconciliation_status == 'APPROVED':
            raise ValueError("Reconciliation is already approved")

        self.reconciliation_status = 'APPROVED'
        self.approved_by = user
        self.approved_date = timezone.now()
        self.save()

    def reject(self, reason=None):
        """Reject the reconciliation"""
        self.reconciliation_status = 'REJECTED'
        if reason:
            self.reconciliation_notes = f"{self.reconciliation_notes}\n\nRejection Reason: {reason}"
        self.save()

    @classmethod
    def generate_reconciliations(cls, base_period, comparison_period, product_lines=None, reconciliation_types=None):
        """Generate reconciliations for multiple product lines and types"""
        if product_lines is None:
            # Get all product lines from both periods
            base_products = set()
            comparison_products = set()

            # Add logic to get product lines from various models
            # This would need to be customized based on your data structure

            product_lines = list(base_products.union(comparison_products))

        if reconciliation_types is None:
            reconciliation_types = ['PROFIT_LOSS', 'BALANCE_SHEET', 'TRIAL_BALANCE']

        reconciliations = []
        for product_line in product_lines:
            for recon_type in reconciliation_types:
                recon, created = cls.objects.get_or_create(
                    base_measurement_period=base_period,
                    comparison_measurement_period=comparison_period,
                    product_line=product_line,
                    reconciliation_type=recon_type,
                    defaults={
                        'currency': base_period.functional_currency,
                        'materiality_threshold': 1000.00,
                        'tolerance_percentage': 5.00,
                    }
                )

                if created or not recon.is_within_tolerance:
                    recon.refresh_from_source_data()
                    recon.save()

                reconciliations.append(recon)

        return reconciliations


class BalanceSheet(BaseAuditModel):
    """Balance Sheet for IFRS 17 Financial Reporting"""

    # Link to measurement period
    measurement_period = models.ForeignKey(
        MeasurementPeriod,
        on_delete=models.CASCADE,
        related_name='balance_sheets'
    )

    # Statement identification
    statement_name = models.CharField(max_length=200, default="Balance Sheet")
    statement_date = models.DateField(help_text="Balance sheet as of date")

    # Currency information
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)

    # Product line breakdown
    product_line = models.CharField(
        max_length=100,
        blank=True,
        help_text="Product line for segment reporting"
    )

    # === ASSETS ===

    # Current Assets
    cash_and_cash_equivalents = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Cash and cash equivalents"
    )

    short_term_investments = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Short-term investments"
    )

    trade_receivables = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Trade and other receivables"
    )

    insurance_receivables = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance receivables"
    )

    reinsurance_receivables = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Reinsurance receivables"
    )

    prepaid_expenses = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Prepaid expenses"
    )

    other_current_assets = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Other current assets"
    )

    # Non-Current Assets
    long_term_investments = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Long-term investments"
    )

    property_plant_equipment = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Property, plant and equipment"
    )

    intangible_assets = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Intangible assets"
    )

    deferred_tax_assets = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Deferred tax assets"
    )

    other_non_current_assets = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Other non-current assets"
    )

    # IFRS 17 Insurance Contract Assets
    insurance_contract_assets_lrc = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance contract assets - Liability for Remaining Coverage"
    )

    insurance_contract_assets_lic = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance contract assets - Liability for Incurred Claims"
    )

    reinsurance_contract_assets = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Reinsurance contract assets"
    )

    # Total Assets (calculated)
    total_current_assets = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total current assets (calculated)"
    )

    total_non_current_assets = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total non-current assets (calculated)"
    )

    total_assets = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total assets (calculated)"
    )

    # === LIABILITIES ===

    # Current Liabilities
    trade_payables = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Trade and other payables"
    )

    insurance_payables = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance payables"
    )

    reinsurance_payables = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Reinsurance payables"
    )

    short_term_borrowings = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Short-term borrowings"
    )

    accrued_expenses = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Accrued expenses"
    )

    current_tax_liabilities = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Current tax liabilities"
    )

    other_current_liabilities = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Other current liabilities"
    )

    # Non-Current Liabilities
    long_term_borrowings = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Long-term borrowings"
    )

    deferred_tax_liabilities = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Deferred tax liabilities"
    )

    employee_benefit_obligations = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Employee benefit obligations"
    )

    other_non_current_liabilities = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Other non-current liabilities"
    )

    # IFRS 17 Insurance Contract Liabilities
    insurance_contract_liabilities_lrc = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance contract liabilities - Liability for Remaining Coverage"
    )

    insurance_contract_liabilities_lic = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Insurance contract liabilities - Liability for Incurred Claims"
    )

    # IFRS 17 Component Breakdown
    csm_balance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Contractual Service Margin balance"
    )

    risk_adjustment_balance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Risk adjustment balance"
    )

    loss_component_balance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Loss component balance"
    )

    # Total Liabilities (calculated)
    total_current_liabilities = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total current liabilities (calculated)"
    )

    total_non_current_liabilities = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total non-current liabilities (calculated)"
    )

    total_liabilities = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total liabilities (calculated)"
    )

    # === EQUITY ===

    share_capital = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Share capital"
    )

    share_premium = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Share premium"
    )

    retained_earnings = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Retained earnings"
    )

    other_comprehensive_income = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Other comprehensive income"
    )

    revaluation_reserves = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Revaluation reserves"
    )

    other_reserves = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Other reserves"
    )

    # Total Equity (calculated)
    total_equity = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total equity (calculated)"
    )

    # Total Liabilities and Equity (calculated)
    total_liabilities_and_equity = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total liabilities and equity (calculated)"
    )

    # Functional currency amounts
    total_assets_functional = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total assets in functional currency"
    )

    total_liabilities_functional = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total liabilities in functional currency"
    )

    total_equity_functional = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Total equity in functional currency"
    )

    # Exchange rate information
    closing_exchange_rate = models.DecimalField(
        max_digits=15,
        decimal_places=6,
        default=1.000000,
        help_text="Exchange rate at statement date"
    )

    # Balance sheet validation
    is_balanced = models.BooleanField(
        default=True,
        help_text="Whether the balance sheet is balanced"
    )

    balance_variance = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0.00,
        help_text="Variance if not balanced"
    )

    # Status and control
    is_finalized = models.BooleanField(
        default=False,
        help_text="Whether the statement is finalized"
    )

    finalized_date = models.DateTimeField(null=True, blank=True)
    finalized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='finalized_balance_sheets'
    )

    # Audit and approval
    prepared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prepared_balance_sheets'
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_balance_sheets'
    )

    notes = models.TextField(blank=True, help_text="Balance sheet notes and comments")

    class Meta:
        db_table = 'balance_sheet'
        ordering = ['-statement_date', 'product_line']
        indexes = [
            models.Index(fields=['measurement_period', 'statement_date']),
            models.Index(fields=['product_line']),
            models.Index(fields=['currency']),
            models.Index(fields=['is_finalized']),
            models.Index(fields=['statement_date']),
            models.Index(fields=['is_balanced']),
        ]
        unique_together = [
            ('measurement_period', 'product_line'),
        ]
        verbose_name = 'Balance Sheet'
        verbose_name_plural = 'Balance Sheets'

    def __str__(self):
        product_suffix = f" - {self.product_line}" if self.product_line else ""
        return f"BS {self.measurement_period.period_name}{product_suffix}"

    def calculate_totals(self):
        """Calculate all totals and subtotals"""
        from decimal import Decimal

        # Convert all values to Decimal to avoid type errors
        cash_and_cash_equivalents = Decimal(str(self.cash_and_cash_equivalents))
        short_term_investments = Decimal(str(self.short_term_investments))
        trade_receivables = Decimal(str(self.trade_receivables))
        insurance_receivables = Decimal(str(self.insurance_receivables))
        reinsurance_receivables = Decimal(str(self.reinsurance_receivables))
        prepaid_expenses = Decimal(str(self.prepaid_expenses))
        other_current_assets = Decimal(str(self.other_current_assets))

        long_term_investments = Decimal(str(self.long_term_investments))
        property_plant_equipment = Decimal(str(self.property_plant_equipment))
        intangible_assets = Decimal(str(self.intangible_assets))
        deferred_tax_assets = Decimal(str(self.deferred_tax_assets))
        other_non_current_assets = Decimal(str(self.other_non_current_assets))
        insurance_contract_assets_lrc = Decimal(str(self.insurance_contract_assets_lrc))
        insurance_contract_assets_lic = Decimal(str(self.insurance_contract_assets_lic))
        reinsurance_contract_assets = Decimal(str(self.reinsurance_contract_assets))

        trade_payables = Decimal(str(self.trade_payables))
        insurance_payables = Decimal(str(self.insurance_payables))
        reinsurance_payables = Decimal(str(self.reinsurance_payables))
        short_term_borrowings = Decimal(str(self.short_term_borrowings))
        accrued_expenses = Decimal(str(self.accrued_expenses))
        current_tax_liabilities = Decimal(str(self.current_tax_liabilities))
        other_current_liabilities = Decimal(str(self.other_current_liabilities))

        long_term_borrowings = Decimal(str(self.long_term_borrowings))
        deferred_tax_liabilities = Decimal(str(self.deferred_tax_liabilities))
        employee_benefit_obligations = Decimal(str(self.employee_benefit_obligations))
        other_non_current_liabilities = Decimal(str(self.other_non_current_liabilities))
        insurance_contract_liabilities_lrc = Decimal(str(self.insurance_contract_liabilities_lrc))
        insurance_contract_liabilities_lic = Decimal(str(self.insurance_contract_liabilities_lic))

        share_capital = Decimal(str(self.share_capital))
        share_premium = Decimal(str(self.share_premium))
        retained_earnings = Decimal(str(self.retained_earnings))
        other_comprehensive_income = Decimal(str(self.other_comprehensive_income))
        revaluation_reserves = Decimal(str(self.revaluation_reserves))
        other_reserves = Decimal(str(self.other_reserves))

        # Calculate current assets
        self.total_current_assets = (
                cash_and_cash_equivalents +
                short_term_investments +
                trade_receivables +
                insurance_receivables +
                reinsurance_receivables +
                prepaid_expenses +
                other_current_assets
        )

        # Calculate non-current assets
        self.total_non_current_assets = (
                long_term_investments +
                property_plant_equipment +
                intangible_assets +
                deferred_tax_assets +
                other_non_current_assets +
                insurance_contract_assets_lrc +
                insurance_contract_assets_lic +
                reinsurance_contract_assets
        )

        # Calculate total assets
        self.total_assets = self.total_current_assets + self.total_non_current_assets

        # Calculate current liabilities
        self.total_current_liabilities = (
                trade_payables +
                insurance_payables +
                reinsurance_payables +
                short_term_borrowings +
                accrued_expenses +
                current_tax_liabilities +
                other_current_liabilities
        )

        # Calculate non-current liabilities
        self.total_non_current_liabilities = (
                long_term_borrowings +
                deferred_tax_liabilities +
                employee_benefit_obligations +
                other_non_current_liabilities +
                insurance_contract_liabilities_lrc +
                insurance_contract_liabilities_lic
        )

        # Calculate total liabilities
        self.total_liabilities = self.total_current_liabilities + self.total_non_current_liabilities

        # Calculate total equity
        self.total_equity = (
                share_capital +
                share_premium +
                retained_earnings +
                other_comprehensive_income +
                revaluation_reserves +
                other_reserves
        )

        # Calculate total liabilities and equity
        self.total_liabilities_and_equity = self.total_liabilities + self.total_equity

        # Check if balanced
        self.balance_variance = abs(self.total_assets - self.total_liabilities_and_equity)
        self.is_balanced = self.balance_variance < 0.01  # Allow for rounding differences

        # Calculate functional currency amounts
        if self.currency != self.measurement_period.functional_currency:
            self.total_assets_functional = self.total_assets * self.closing_exchange_rate
            self.total_liabilities_functional = self.total_liabilities * self.closing_exchange_rate
            self.total_equity_functional = self.total_equity * self.closing_exchange_rate
        else:
            self.total_assets_functional = self.total_assets
            self.total_liabilities_functional = self.total_liabilities
            self.total_equity_functional = self.total_equity
            self.closing_exchange_rate = 1.000000

    # def refresh_from_trial_balance(self):
    #     """Refresh balance sheet from trial balance"""
    #     from django.db.models import Sum
    #
    #     # Get trial balance entries for this period and product line
    #     tb_filter = {
    #         'measurement_period': self.measurement_period,
    #         'account__account_type__in': ['ASSET', 'LIABILITY', 'EQUITY']
    #     }
    #
    #     if self.product_line:
    #         tb_filter['product_line'] = self.product_line
    #
    #     tb_entries = TrialBalance.objects.filter(**tb_filter)
    #
    #     # Reset all amounts
    #     asset_accounts = tb_entries.filter(account__account_type='ASSET')
    #     liability_accounts = tb_entries.filter(account__account_type='LIABILITY')
    #     equity_accounts = tb_entries.filter(account__account_type='EQUITY')
    #
    #     # Map specific account categories to balance sheet line items
    #     # This would need to be customized based on your chart of accounts
    #
    #     # Cash and equivalents
    #     cash_total = asset_accounts.filter(
    #         account__account_category='CASH'
    #     ).aggregate(total=Sum('closing_balance_debit'))['total'] or 0
    #     self.cash_and_cash_equivalents = cash_total
    #
    #     # Investments
    #     investment_total = asset_accounts.filter(
    #         account__account_category='INVESTMENT'
    #     ).aggregate(total=Sum('closing_balance_debit'))['total'] or 0
    #     self.long_term_investments = investment_total
    #
    #     # Insurance contract liabilities
    #     icl_lrc_total = liability_accounts.filter(
    #         account__account_category='INSURANCE_LIABILITY',
    #         ifrs17_component='LRC'
    #     ).aggregate(total=Sum('closing_balance_credit'))['total'] or 0
    #     self.insurance_contract_liabilities_lrc = icl_lrc_total
    #
    #     icl_lic_total = liability_accounts.filter(
    #         account__account_category='INSURANCE_LIABILITY',
    #         ifrs17_component='LIC'
    #     ).aggregate(total=Sum('closing_balance_credit'))['total'] or 0
    #     self.insurance_contract_liabilities_lic = icl_lic_total
    #
    #     # Share capital
    #     share_capital_total = equity_accounts.filter(
    #         account__account_category='SHARE_CAPITAL'
    #     ).aggregate(total=Sum('closing_balance_credit'))['total'] or 0
    #     self.share_capital = share_capital_total
    #
    #     # Retained earnings
    #     retained_earnings_total = equity_accounts.filter(
    #         account__account_category='RETAINED_EARNINGS'
    #     ).aggregate(total=Sum('closing_balance_credit'))['total'] or 0
    #     self.retained_earnings = retained_earnings_total
    #
    #     # Calculate totals
    #     self.calculate_totals()
    #
    def get_current_ratio(self):
        """Calculate current ratio"""
        if self.total_current_liabilities > 0:
            return self.total_current_assets / self.total_current_liabilities
        return 0

    def get_debt_to_equity_ratio(self):
        """Calculate debt to equity ratio"""
        if self.total_equity > 0:
            return self.total_liabilities / self.total_equity
        return 0

    def get_asset_turnover_ratio(self, revenue):
        """Calculate asset turnover ratio"""
        if self.total_assets > 0:
            return revenue / self.total_assets
        return 0

    def save(self, *args, **kwargs):
        # Calculate totals before saving
        self.calculate_totals()

        # Set statement date from measurement period if not set
        if not self.statement_date:
            self.statement_date = self.measurement_period.end_date

        super().save(*args, **kwargs)

    def finalize(self, user=None):
        """Finalize the balance sheet"""
        if self.is_finalized:
            raise ValueError("Balance sheet is already finalized")

        if not self.is_balanced:
            raise ValueError("Cannot finalize an unbalanced balance sheet")

        self.is_finalized = True
        self.finalized_date = timezone.now()
        self.finalized_by = user
        self.save()

    def can_be_modified(self):
        """Check if the balance sheet can be modified"""
        return not self.is_finalized and self.measurement_period.can_be_modified()


class ContractValuationResult(BaseValuationResult):
    """Individual contract valuation results for both insurance and reinsurance contracts"""

    # Override the valuation_run field to add the correct related_name
    valuation_run = models.ForeignKey(
        'ValuationRun',
        on_delete=models.CASCADE,
        related_name='contract_results'
    )

    paa_result = models.ForeignKey(
        'PAAValuationResult',
        on_delete=models.PROTECT,
        blank=True,
        null=True,
    )

    CONTRACT_TYPE_CHOICES = [
        ('INSURANCE', 'Insurance Contract'),
        ('REINSURANCE', 'Reinsurance Contract'),
    ]

    # contract_type = models.CharField(max_length=20, choices=CONTRACT_TYPE_CHOICES, default='INSURANCE')

    # Present Value of Future Cash Flows
    # pv_future_premiums = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # pv_future_benefits = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # pv_future_expenses = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # pv_future_commissions = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # # Reinsurance-specific cash flows (for reinsurance contracts held)
    # pv_reinsurance_premiums = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # pv_reinsurance_recoveries = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # pv_reinsurance_commissions = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # pv_reinsurance_expenses = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # net_pv_reinsurance_cashflows = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # Risk Adjustment
    # risk_adjustment = models.DecimalField(max_digits=20, decimal_places=2)
    # risk_adjustment_reinsurance = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # # Coverage Units
    # coverage_units_current = models.DecimalField(max_digits=15, decimal_places=2)
    # coverage_units_remaining = models.DecimalField(max_digits=15, decimal_places=2)

    # Reinsurance-specific fields
    # total_reinsurance_asset = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # total_reinsurance_liability = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # credit_risk_adjustment = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # expected_credit_loss = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    # loss_recovery_ratio = models.DecimalField(max_digits=8, decimal_places=6, default=0)
    # reinsurance_efficiency_ratio = models.DecimalField(max_digits=8, decimal_places=6, default=0)

    # Discount rates used
    # discount_rate_liability = models.DecimalField(max_digits=8, decimal_places=6)
    # discount_rate_csm = models.DecimalField(max_digits=8, decimal_places=6)

    # Calculation metadata
    # calculation_date = models.DateTimeField(auto_now_add=True)

    # Override the inheri`ted fields to add explicit related_name
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='enterprise_contract_valuation_results_created'
    )
    updated_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='enterprise_contract_valuation_results_updated',
        null=True,
        blank=True
    )

    class Meta:
        db_table = 'enterprise_contract_valuation_result'
        unique_together = [['valuation_run', 'contract']]
        indexes = [
            models.Index(fields=['valuation_run', 'has_errors']),
        ]

    def __str__(self):
        return f"{self.contract.contract_number} - {self.valuation_run.valuation_date}"

    @property
    def net_reinsurance_position(self):
        """Calculate net reinsurance position (asset or liability)"""
        return self.total_reinsurance_asset - self.total_reinsurance_liability

    @property
    def is_asset_position(self):
        """Check if reinsurance contract is in asset position"""
        return self.net_reinsurance_position > 0


# class CohortGroupValuationResult(BaseAuditModel):
#     """Aggregated valuation results by cohort group"""
#
#     valuation_run = models.ForeignKey(
#         ValuationRun,
#         on_delete=models.CASCADE,
#         related_name='cohort_results'
#     )
#     cohort_group = models.ForeignKey(CohortGroup, on_delete=models.CASCADE)
#
#     # Contract counts
#     total_contracts = models.PositiveIntegerField()
#     active_contracts = models.PositiveIntegerField()
#     contracts_with_errors = models.PositiveIntegerField(default=0)
#
#     # Aggregated cash flows
#     total_pv_premiums = models.DecimalField(max_digits=20, decimal_places=2)
#     total_pv_benefits = models.DecimalField(max_digits=20, decimal_places=2)
#     total_pv_expenses = models.DecimalField(max_digits=20, decimal_places=2)
#     total_pv_commissions = models.DecimalField(max_digits=20, decimal_places=2)
#
#     # Aggregated LRC
#     total_lrc_excluding_loss = models.DecimalField(max_digits=20, decimal_places=2)
#     total_loss_component = models.DecimalField(max_digits=20, decimal_places=2)
#     total_lrc = models.DecimalField(max_digits=20, decimal_places=2)
#     total_lic = models.DecimalField(max_digits=20, decimal_places=2, default=0)
#
#     # Aggregated CSM
#     total_opening_csm = models.DecimalField(max_digits=20, decimal_places=2)
#     total_interest_accretion = models.DecimalField(max_digits=20, decimal_places=2)
#     total_service_released = models.DecimalField(max_digits=20, decimal_places=2)
#     total_experience_adjustments = models.DecimalField(max_digits=20, decimal_places=2)
#     total_closing_csm = models.DecimalField(max_digits=20, decimal_places=2)
#
#     # Aggregated Risk Adjustment
#     total_risk_adjustment = models.DecimalField(max_digits=20, decimal_places=2)
#
#     # Coverage Units
#     total_coverage_units_current = models.DecimalField(max_digits=20, decimal_places=2)
#     total_coverage_units_remaining = models.DecimalField(max_digits=20, decimal_places=2)
#
#     # Weighted average rates
#     weighted_avg_discount_rate = models.DecimalField(max_digits=8, decimal_places=6)
#
#     class Meta:
#         db_table = 'enterprise_cohort_valuation_result'
#         unique_together = [['valuation_run', 'cohort_group']]
#         indexes = [
#             models.Index(fields=['valuation_run', 'cohort_group']),
#         ]
#
#     def __str__(self):
#         return f"{self.cohort_group.name} - {self.valuation_run.valuation_date}"

class CohortGroupValuationResult(BaseAuditModel):
    """Aggregated valuation results by cohort group for PAA and reinsurance"""

    valuation_run = models.ForeignKey(
        ValuationRun,
        on_delete=models.CASCADE,
        related_name='cohort_results'
    )
    cohort_group = models.ForeignKey(CohortGroup, on_delete=models.CASCADE)

    # --- CONTRACT COUNTS ---
    total_contracts = models.PositiveIntegerField()
    active_contracts = models.PositiveIntegerField()
    contracts_with_errors = models.PositiveIntegerField(default=0)
    onerous_contracts = models.PositiveIntegerField(default=0)  # Added for PAA

    # --- PAA-SPECIFIC AGGREGATIONS ---
    total_initial_lrc = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_lrc_amortization = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_lrc_interest_accretion = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_closing_lrc = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    total_reported_claims = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_ibnr_claims = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_lic_risk_adjustment = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_lic_interest_accretion = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_lic = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # --- JOURNAL ENTRY AGGREGATIONS ---
    total_premiums_received = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_commission_paid = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_reinsurance_premiums_ceded = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_ceding_commission_received = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_insurance_revenue = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_incurred_claims = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_reinsurance_recovery_on_claims = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_claim_payments = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_insurance_finance_expense = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # --- REINSURANCE AGGREGATIONS ---
    total_reinsurance_recoverables = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_reinsurance_asset = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_expected_credit_loss = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_net_lic = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # --- ONEROUS CONTRACT TRACKING ---
    total_onerous_loss = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # --- COVERAGE UNITS TRACKING ---
    total_current_coverage_units = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    total_remaining_coverage_units = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # --- METADATA & VALIDATION ---
    total_coverage_period_days = models.PositiveIntegerField(default=0)
    total_elapsed_period_days = models.PositiveIntegerField(default=0)

    # --- COVERAGE UNITS ---
    total_coverage_units_current = models.DecimalField(max_digits=20, decimal_places=2)
    total_coverage_units_remaining = models.DecimalField(max_digits=20, decimal_places=2)

    # --- WEIGHTED AVERAGES ---
    weighted_avg_discount_rate = models.DecimalField(max_digits=8, decimal_places=6)
    weighted_avg_risk_adjustment = models.DecimalField(max_digits=8, decimal_places=6, default=0)

    # --- METRICS & RATIOS ---
    loss_ratio = models.DecimalField(max_digits=8, decimal_places=6, default=0)
    reinsurance_ratio = models.DecimalField(max_digits=8, decimal_places=6, default=0)
    coverage_utilization = models.DecimalField(max_digits=8, decimal_places=6, default=0)

    class Meta:
        db_table = 'enterprise_cohort_valuation_result'
        unique_together = [['valuation_run', 'cohort_group']]
        indexes = [
            models.Index(fields=['valuation_run', 'cohort_group']),
            # models.Index(fields=['cohort_group', 'valuation_date']),
        ]

    def __str__(self):
        return f"{self.cohort_group.name} - {self.valuation_run.valuation_date}"

    # --- PAA-SPECIFIC PROPERTIES ---
    @property
    def total_insurance_liability(self):
        """Total insurance liability (LRC + LIC)"""
        return self.total_closing_lrc + self.total_lic

    @property
    def net_insurance_liability(self):
        """Net insurance liability after reinsurance"""
        return self.total_insurance_liability - self.total_reinsurance_recoverables

    @property
    def calculated_insurance_revenue(self):
        """Insurance revenue from LRC amortization"""
        return self.total_lrc_amortization

    @property
    def onerous_ratio(self):
        """Percentage of contracts that are onerous"""
        if self.active_contracts > 0:
            return (self.onerous_contracts / self.active_contracts) * 100
        return 0

    # --- REINSURANCE PROPERTIES ---
    @property
    def net_reinsurance_asset(self):
        """Net reinsurance asset after credit adjustments"""
        return self.total_reinsurance_asset - self.total_expected_credit_loss

    @property
    def reinsurance_coverage_ratio(self):
        """What percentage of claims are covered by reinsurance"""
        if self.total_lic > 0:
            return (self.total_reinsurance_recoverables / self.total_lic) * 100
        return 0

    # --- VALIDATION METHODS ---
    def clean(self):
        super().clean()

        if self.total_contracts < self.active_contracts:
            raise ValidationError("Active contracts cannot exceed total contracts")

        if self.total_contracts < self.onerous_contracts:
            raise ValidationError("Onerous contracts cannot exceed total contracts")

    # --- UPDATE METHODS ---
    def update_from_contracts(self, contract_results):
        """Update cohort results from individual contract results"""
        from django.db.models import Sum, Avg, Count

        # Aggregate PAA results
        paa_results = PAAValuationResult.objects.filter(
            valuation_run=self.valuation_run,
            contract__cohort_group=self.cohort_group
        ).aggregate(
            total_initial_lrc=Sum('initial_lrc'),
            total_closing_lrc=Sum('closing_lrc'),
            total_lrc_amortization=Sum('lrc_amortization'),
            total_lrc_interest_accretion=Sum('lrc_interest_accretion'),
            total_lic=Sum('total_lic'),
            total_reported_claims=Sum('reported_claims'),
            total_ibnr_claims=Sum('ibnr_claims'),
            total_lic_risk_adjustment=Sum('lic_risk_adjustment'),
            total_lic_interest_accretion=Sum('lic_interest_accretion'),
            total_reinsurance_recoverables=Sum('reinsurance_recoverables'),
            total_net_lic=Sum('net_lic'),
            total_onerous_loss=Sum('onerous_loss'),
            total_current_coverage_units=Sum('current_coverage_units'),
            total_remaining_coverage_units=Sum('remaining_coverage_units'),
            total_coverage_period_days=Sum('coverage_period_days'),
            total_elapsed_period_days=Sum('elapsed_period_days'),
            total_premiums_received=Sum('premiums_received'),
            total_commission_paid=Sum('commission_paid'),
            total_reinsurance_premiums_ceded=Sum('reinsurance_premiums_ceded'),
            total_ceding_commission_received=Sum('ceding_commission_received'),
            total_insurance_revenue=Sum('insurance_revenue'),
            total_incurred_claims=Sum('incurred_claims'),
            total_reinsurance_recovery_on_claims=Sum('reinsurance_recovery_on_claims'),
            total_claim_payments=Sum('claim_payments'),
            total_insurance_finance_expense=Sum('insurance_finance_expense'),
            onerous_count=Count('id', filter=models.Q(is_onerous=True))
        )

        # Update fields
        self.total_initial_lrc = paa_results['total_initial_lrc'] or 0
        self.total_closing_lrc = paa_results['total_closing_lrc'] or 0
        self.total_lrc_amortization = paa_results['total_lrc_amortization'] or 0
        self.total_lrc_interest_accretion = paa_results['total_lrc_interest_accretion'] or 0
        self.total_lic = paa_results['total_lic'] or 0
        self.total_reported_claims = paa_results['total_reported_claims'] or 0
        self.total_ibnr_claims = paa_results['total_ibnr_claims'] or 0
        self.total_lic_risk_adjustment = paa_results['total_lic_risk_adjustment'] or 0
        self.total_lic_interest_accretion = paa_results['total_lic_interest_accretion'] or 0
        self.total_reinsurance_recoverables = paa_results['total_reinsurance_recoverables'] or 0
        self.total_net_lic = paa_results['total_net_lic'] or 0
        self.total_onerous_loss = paa_results['total_onerous_loss'] or 0
        self.total_current_coverage_units = paa_results['total_current_coverage_units'] or 0
        self.total_remaining_coverage_units = paa_results['total_remaining_coverage_units'] or 0
        self.total_coverage_period_days = paa_results['total_coverage_period_days'] or 0
        self.total_elapsed_period_days = paa_results['total_elapsed_period_days'] or 0
        self.total_premiums_received = paa_results['total_premiums_received'] or 0
        self.total_commission_paid = paa_results['total_commission_paid'] or 0
        self.total_reinsurance_premiums_ceded = paa_results['total_reinsurance_premiums_ceded'] or 0
        self.total_ceding_commission_received = paa_results['total_ceding_commission_received'] or 0
        self.total_insurance_revenue = paa_results['total_insurance_revenue'] or 0
        self.total_incurred_claims = paa_results['total_incurred_claims'] or 0
        self.total_reinsurance_recovery_on_claims = paa_results['total_reinsurance_recovery_on_claims'] or 0
        self.total_claim_payments = paa_results['total_claim_payments'] or 0
        self.total_insurance_finance_expense = paa_results['total_insurance_finance_expense'] or 0
        self.onerous_contracts = paa_results['onerous_count'] or 0

        # Calculate ratios
        if self.total_lic > 0:
            self.reinsurance_ratio = (self.total_reinsurance_recoverables / self.total_lic) * 100

        self.save()


class ValuationError(BaseAuditModel):
    """Enhanced error tracking for valuation runs with comprehensive compliance focus"""

    ERROR_TYPE_CHOICES = [
        ('VALIDATION', 'Validation Error'),
        ('CALCULATION', 'Calculation Error'),
        ('COMPLIANCE', 'Compliance Error'),
        ('DATA_QUALITY', 'Data Quality Error'),
        ('BUSINESS_RULE', 'Business Rule Error'),
        ('SYSTEM', 'System Error'),
        ('PERFORMANCE', 'Performance Error'),
        # Legacy categories for backward compatibility
        ('DATA_VALIDATION', 'Data Validation'),
        ('ASSUMPTION_MISSING', 'Missing Assumption'),
        ('CALCULATION_ERROR', 'Calculation Error'),
        ('SYSTEM_ERROR', 'System Error'),
    ]

    ERROR_SEVERITY_CHOICES = [
        ('INFO', 'Information'),
        ('WARNING', 'Warning'),
        ('ERROR', 'Error'),
        ('CRITICAL', 'Critical'),
        # Additional severity levels
        ('LOW', 'Low'),
        ('MEDIUM', 'Medium'),
        ('HIGH', 'High'),
    ]

    RESOLUTION_STATUS_CHOICES = [
        ('OPEN', 'Open'),
        ('IN_PROGRESS', 'In Progress'),
        ('RESOLVED', 'Resolved'),
        ('DEFERRED', 'Deferred'),
        ('ACCEPTED_RISK', 'Accepted Risk'),
    ]

    valuation_run = models.ForeignKey(
        ValuationRun,
        on_delete=models.CASCADE,
        related_name='errors'
    )
    contract = models.ForeignKey(
        InsuranceContract,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Specific contract if error is contract-related"
    )

    # Error identification and classification
    error_id = models.CharField(max_length=100, blank=True, help_text="Unique error identifier")
    error_code = models.CharField(max_length=50)
    error_type = models.CharField(max_length=30, choices=ERROR_TYPE_CHOICES, default='VALIDATION')
    error_category = models.CharField(max_length=30, choices=ERROR_TYPE_CHOICES, blank=True)  # Legacy field
    severity = models.CharField(max_length=10, choices=ERROR_SEVERITY_CHOICES)

    # Error content
    title = models.CharField(max_length=200, blank=True, help_text="Brief error title")
    error_message = models.TextField()
    description = models.TextField(blank=True, help_text="Detailed error description")
    error_details = models.JSONField(default=dict, blank=True)

    # Context and location
    calculation_stage = models.CharField(max_length=50, blank=True)
    module_name = models.CharField(max_length=100, blank=True, help_text="Module where error occurred")
    function_name = models.CharField(max_length=100, blank=True, help_text="Function where error occurred")
    line_number = models.PositiveIntegerField(null=True, blank=True, help_text="Line number where error occurred")
    stack_trace = models.TextField(blank=True, null=True, help_text="Full stack trace if available")

    # Compliance and standards tracking
    affected_standards = models.JSONField(default=list, blank=True,
                                          help_text="IFRS 17 standards affected by this error")
    compliance_impact = models.TextField(blank=True, help_text="Impact on compliance")
    affects_compliance = models.BooleanField(default=False, help_text="Whether this error affects IFRS 17 compliance")
    compliance_standards_impacted = models.JSONField(default=list, blank=True,
                                                     help_text="Specific IFRS 17 standards impacted")

    # Resolution tracking
    resolution_status = models.CharField(max_length=15, choices=RESOLUTION_STATUS_CHOICES, default='OPEN')
    resolution_notes = models.TextField(blank=True, help_text="Notes on error resolution")
    resolved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='resolved_enterprise_valuation_errors'
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    # Additional metadata and context
    error_context = models.JSONField(default=dict, blank=True, help_text="Additional error context and metadata")

    # Occurrence tracking
    first_occurred = models.DateTimeField(auto_now_add=True)
    last_occurred = models.DateTimeField(auto_now=True)
    occurrence_count = models.PositiveIntegerField(default=1, help_text="Number of times this error has occurred")

    class Meta:
        db_table = 'enterprise_valuation_error'
        ordering = ['-severity', '-first_occurred']
        indexes = [
            models.Index(fields=['valuation_run', 'severity']),
            models.Index(fields=['error_type', 'severity']),
            models.Index(fields=['error_category', 'severity']),  # Legacy index
            models.Index(fields=['resolution_status', 'severity']),
            models.Index(fields=['first_occurred']),
            models.Index(fields=['affects_compliance']),
        ]

    def __str__(self):
        if self.title:
            return f"{self.title} ({self.severity})"
        return f"{self.error_code} - {self.severity}"

    def save(self, *args, **kwargs):
        # Auto-generate error_id if not provided
        if not self.error_id:
            self.error_id = f"{self.error_type}_{timezone.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"

        # Set title from error_message if not provided
        if not self.title and self.error_message:
            self.title = self.error_message[:200]

        # Backward compatibility: set error_category from error_type
        if not self.error_category:
            self.error_category = self.error_type

        super().save(*args, **kwargs)

    @property
    def is_resolved(self):
        """Check if error is resolved"""
        return self.resolution_status in ['RESOLVED', 'ACCEPTED_RISK']

    @property
    def is_critical(self):
        """Check if error is critical"""
        return self.severity in ['CRITICAL', 'HIGH']

    @property
    def is_compliance_related(self):
        """Check if error affects IFRS 17 compliance"""
        return self.affects_compliance or bool(self.compliance_standards_impacted)

    def mark_resolved(self, user, notes=""):
        """Mark error as resolved"""
        self.resolution_status = 'RESOLVED'
        self.resolved_by = user
        self.resolved_at = timezone.now()
        if notes:
            self.resolution_notes = notes
        self.save()

    def increment_occurrence(self):
        """Increment occurrence count and update last_occurred"""
        self.occurrence_count += 1
        self.last_occurred = timezone.now()
        self.save()


class ValuationConfiguration(BaseAuditModel):
    """Configuration settings for enterprise valuations"""

    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    # Calculation settings
    default_calculation_method = models.CharField(
        max_length=20,
        choices=ValuationRun.CALCULATION_METHOD_CHOICES,
        default='DETERMINISTIC'
    )
    default_monte_carlo_simulations = models.PositiveIntegerField(default=1000)
    default_confidence_level = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=Decimal('0.9950')
    )

    # Performance settings
    max_parallel_contracts = models.PositiveIntegerField(default=100)
    batch_size = models.PositiveIntegerField(default=1000)
    memory_limit_mb = models.PositiveIntegerField(default=4096)

    # Validation settings
    enable_data_validation = models.BooleanField(default=True)
    enable_business_rule_validation = models.BooleanField(default=True)
    fail_on_critical_errors = models.BooleanField(default=True)

    # Output settings
    generate_detailed_reports = models.BooleanField(default=True)
    export_to_excel = models.BooleanField(default=True)
    export_to_pdf = models.BooleanField(default=False)

    # Notification settings
    email_on_completion = models.BooleanField(default=True)
    email_on_failure = models.BooleanField(default=True)
    notification_recipients = models.JSONField(default=list, blank=True)

    # Active configuration
    is_active = models.BooleanField(default=False)

    class Meta:
        db_table = 'enterprise_valuation_configuration'
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        # Ensure only one active configuration
        if self.is_active:
            ValuationConfiguration.objects.filter(is_active=True).update(is_active=False)
        super().save(*args, **kwargs)


class InsuranceContractLiabilityReconciliation(BaseAuditModel):
    """
    IFRS 17 Insurance Contract Liability Reconciliation
    Tracks the detailed movements of insurance contract liabilities as required by IFRS 17
    This matches the standard reconciliation format showing opening balance to closing balance
    """

    valuation_run = models.OneToOneField(
        ValuationRun,
        on_delete=models.CASCADE,
        related_name='liability_reconciliation'
    )

    # Statement period
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)

    # OPENING BALANCES
    opening_insurance_contract_liabilities = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Opening insurance contract liabilities"
    )
    opening_insurance_contract_assets = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Opening insurance contract assets"
    )
    net_insurance_contract_liabilities_opening_balance = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Net insurance contract liabilities opening balance"
    )

    # INSURANCE REVENUE
    insurance_revenue = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Insurance revenue for contracts under PPA and other approaches"
    )

    # INSURANCE SERVICE EXPENSES
    insurance_service_expenses = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Insurance service expenses"
    )
    incurred_claims_and_other_directly_attributable_expenses = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Incurred claims and other directly attributable expenses"
    )
    changes_to_liabilities_for_incurred_claims = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Changes to liabilities for incurred claims"
    )
    losses_on_onerous_contracts = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Losses on onerous contracts and reversal of those losses"
    )

    # INVESTMENT COMPONENTS
    investment_components = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Investment components"
    )

    # NET INCOME FROM INSURANCE CONTRACTS HELD
    net_income_from_insurance_contracts_held = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Net income from insurance contracts held"
    )

    # TOTAL CHANGES IN STATEMENT OF COMPREHENSIVE INCOME
    total_changes_in_statement_of_comprehensive_income = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Total changes in the statement of comprehensive income"
    )

    # CASH FLOWS
    cash_flows = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Cash flows"
    )
    premiums_received = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Premiums received"
    )
    claims_and_other_expenses_paid = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Claims and other expenses paid"
    )
    insurance_acquisition_cash_flows = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Insurance acquisition cash flows"
    )
    total_cash_flows = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Total cash flows"
    )

    # OTHER MOVEMENTS
    other_movements = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Other movements"
    )

    # NET INSURANCE CONTRACT LIABILITIES/(ASSETS) CLOSING BALANCE
    net_insurance_contract_liabilities_closing_balance = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Net insurance contract liabilities/(assets) closing balance"
    )

    # CLOSING BALANCES
    closing_insurance_contract_liabilities = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Closing insurance contract liabilities"
    )

    # CURRENT/NON-CURRENT SPLIT
    current_liabilities = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Current portion of insurance contract liabilities"
    )
    non_current_liabilities = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Non-current portion of insurance contract liabilities"
    )

    class Meta:
        db_table = 'enterprise_insurance_contract_liability_reconciliation'
        unique_together = [['valuation_run']]
        verbose_name = 'Insurance Contract Liability Reconciliation'
        verbose_name_plural = 'Insurance Contract Liability Reconciliations'

    def __str__(self):
        return f"Liability Reconciliation - {self.valuation_run.run_name}"

    def calculate_totals(self):
        """Calculate derived totals"""
        # Net opening balance
        self.net_insurance_contract_liabilities_opening_balance = (
                self.opening_insurance_contract_liabilities - self.opening_insurance_contract_assets
        )

        # Total cash flows
        self.total_cash_flows = (
                self.premiums_received -
                self.claims_and_other_expenses_paid +
                self.insurance_acquisition_cash_flows
        )

        # Total changes in comprehensive income
        self.total_changes_in_statement_of_comprehensive_income = (
                self.insurance_revenue -
                self.insurance_service_expenses -
                self.incurred_claims_and_other_directly_attributable_expenses +
                self.changes_to_liabilities_for_incurred_claims -
                self.losses_on_onerous_contracts +
                self.investment_components +
                self.net_income_from_insurance_contracts_held
        )

        # Net closing balance
        self.net_insurance_contract_liabilities_closing_balance = (
                self.net_insurance_contract_liabilities_opening_balance +
                self.total_changes_in_statement_of_comprehensive_income +
                self.total_cash_flows +
                self.other_movements
        )

        # Total closing liabilities
        self.closing_insurance_contract_liabilities = (
                self.current_liabilities + self.non_current_liabilities
        )

    def save(self, *args, **kwargs):
        self.calculate_totals()
        super().save(*args, **kwargs)

    @property
    def is_reconciled(self):
        """Check if the reconciliation balances"""
        return abs(
            self.closing_insurance_contract_liabilities -
            self.net_insurance_contract_liabilities_closing_balance
        ) < Decimal('0.01')


class PAAValuationResult(BaseValuationResult):
    """
    Valuation results specifically for contracts measured under Premium Allocation Approach (PAA).
    This model separates PAA-specific results from GMM-specific results.
    """

    # Override the valuation_run field to add the correct related_name
    valuation_run = models.ForeignKey(
        'ValuationRun',
        on_delete=models.CASCADE,
        related_name='paa_results'
    )

    # --- LIABILITY FOR REMAINING COVERAGE (LRC) ---
    # Initial measurement: Premium - Acquisition Costs (or higher if onerous)
    initial_lrc = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        help_text="Initial LRC measurement at contract recognition"
    )

    # Period movement
    lrc_amortization = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        help_text="Amount of LRC recognized as insurance revenue this period"
    )

    lrc_interest_accretion = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Interest accretion on discounted LRC (if coverage > 12 months)"
    )

    closing_lrc = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        help_text="Closing balance of Liability for Remaining Coverage"
    )

    # --- LIABILITY FOR INCURRED CLAIMS (LIC) ---
    # Separate from LRC - for claims that have already occurred
    reported_claims = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Case reserves for reported claims (Gross)"
    )

    ibnr_claims = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Incurred But Not Reported claims estimate"
    )

    lic_risk_adjustment = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Risk Adjustment for non-financial risk on incurred claims"
    )

    lic_interest_accretion = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Interest accretion on discounted LIC (if coverage > 12 months)"
    )

    total_lic = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        help_text="Total Liability for Incurred Claims (Gross)"
    )

    # --- REINSURANCE COMPONENTS ---
    reinsurance_recoverables = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Amount recoverable from reinsurers for incurred claims"
    )

    net_lic = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        help_text="Net Liability for Incurred Claims after reinsurance"
    )

    # --- ONEROUS CONTRACT TRACKING ---
    is_onerous = models.BooleanField(
        default=False,
        help_text="Whether this contract/group is considered onerous"
    )

    onerous_loss = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Loss recognized immediately for onerous contracts"
    )

    # --- COVERAGE UNITS TRACKING ---
    current_coverage_units = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Coverage units consumed/elapsed as of valuation date"
    )

    remaining_coverage_units = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Coverage units remaining after valuation date"
    )

    # --- METADATA & VALIDATION ---
    coverage_period_days = models.PositiveIntegerField(
        help_text="Total coverage period in days used for amortization"
    )

    elapsed_period_days = models.PositiveIntegerField(
        help_text="Elapsed coverage period in days as of valuation date"
    )

    calculation_parameters = models.JSONField(
        default=dict,
        blank=True,
        help_text="Detailed parameters and assumptions used in calculation"
    )

    # --- JOURNAL ENTRY FIELDS ---
    premiums_received = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Premiums received during the period"
    )

    commission_paid = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Commission paid to agents/brokers during the period"
    )

    reinsurance_premiums_ceded = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Premiums ceded to reinsurers during the period"
    )

    ceding_commission_received = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Commission received from reinsurers during the period"
    )

    insurance_revenue = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Insurance revenue recognized during the period"
    )

    incurred_claims = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Incurred claims recognized during the period"
    )

    reinsurance_recovery_on_claims = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Recoveries from reinsurers for claims during the period"
    )

    claim_payments = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Claim payments made during the period"
    )

    insurance_finance_expense = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Insurance finance expense recognized during the period"
    )

    class Meta:
        db_table = 'ifrs17_paa_valuation_result'
        verbose_name = 'PAA Valuation Result'
        verbose_name_plural = 'PAA Valuation Results'
        unique_together = [['valuation_run', 'contract']]
        indexes = [
            models.Index(fields=['valuation_run', 'is_onerous']),
            models.Index(fields=['contract', 'valuation_run']),
        ]

    def __str__(self):
        return f"PAA - {self.contract.contract_number} - {self.valuation_run.valuation_date}"

    @property
    def total_insurance_liability(self):
        """Total insurance contract liability (LRC + LIC)"""
        return self.closing_lrc + self.total_lic

    @property
    def calculated_insurance_revenue(self):
        """Insurance revenue recognized from LRC amortization"""
        return self.lrc_amortization

    @property
    def insurance_service_expense(self):
        """Insurance service expense from claims incurred"""
        # This would include changes in LIC and risk adjustment
        # Simplified for demonstration
        return self.total_lic - self.lic_risk_adjustment  # Basic approximation
class ReinsuranceContractHeldResult(BaseValuationResult):
    """
    Separate model for reinsurance contracts held under PAA
    """
    valuation_run = models.ForeignKey(
        'ValuationRun',
        on_delete=models.CASCADE,
        related_name='reinsurance_held_results'
    )

    # --- PREMIUM ALLOCATION ---
    initial_reinsurance_asset = models.DecimalField(
        max_digits=20, decimal_places=2,
        help_text="Initial reinsurance asset (premium paid to reinsurer)"
    )

    reinsurance_asset_amortization = models.DecimalField(
        max_digits=20, decimal_places=2,
        help_text="Amortization of reinsurance asset to P&L"
    )

    closing_reinsurance_asset = models.DecimalField(
        max_digits=20, decimal_places=2,
        help_text="Closing balance of reinsurance asset"
    )

    # --- RECOVERIES FROM REINSURER ---
    expected_recoveries = models.DecimalField(
        max_digits=20, decimal_places=2,
        help_text="Expected recoveries from reinsurer for incurred claims"
    )

    actual_recoveries_received = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Actual cash received from reinsurer during period"
    )

    # --- CREDIT RISK ---
    expected_credit_loss = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Expected credit loss on reinsurance recoverables"
    )

    credit_risk_adjustment = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Risk adjustment for credit risk"
    )

    # --- CONTRACT METADATA ---
    reinsurance_premium = models.DecimalField(
        max_digits=20, decimal_places=2,
        help_text="Total premium ceded to reinsurer"
    )

    reinsurance_commission = models.DecimalField(
        max_digits=20, decimal_places=2, default=0,
        help_text="Commission received from reinsurer"
    )

    # --- COVERAGE TRACKING ---
    coverage_period_days = models.PositiveIntegerField()
    elapsed_period_days = models.PositiveIntegerField()

    class Meta:
        db_table = 'ifrs17_reinsurance_held_result'
        unique_together = [['valuation_run', 'contract']]
