# Product and Portfolio Models
import logging
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Dict, Any

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models.functions import Extract
from django.utils import timezone

from core.models import BusinessUnit, Currency, Country
from ifrs17_multitenant.base_model import BaseAuditModel


logger = logging.getLogger('django')
User = get_user_model()


class ProductLine(BaseAuditModel):
    """High-level product groupings"""
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    business_unit = models.ForeignKey(BusinessUnit, on_delete=models.PROTECT)

    @property
    def contract_count(self):
        return InsuranceContract.objects.filter(product_type__product_line=self).count()

    def contracts(self):
        return InsuranceContract.objects.filter(product_type__product_line=self)

    class Meta:
        db_table = 'ifrs17_product_line'
        ordering = ('code',)

    def __str__(self):
        return f"{self.name} ({self.code})"



class Portfolio(BaseAuditModel):
    """IFRS 17.14 - Portfolios of contracts with similar risks managed together"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    business_unit = models.ForeignKey(BusinessUnit, on_delete=models.PROTECT)
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT, help_text="Default currency for this portfolio", null=True, blank=True)

    # Portfolios can include multiple product types
    # product_types = models.ManyToManyField(ProductType, related_name='portfolios')

    # Risk characteristics
    risk_profile = models.TextField(blank=True, help_text="Description of similar risks")
    # Add portfolio type to distinguish insurance vs reinsurance
    PORTFOLIO_TYPE_CHOICES = [
        ('INSURANCE', 'Insurance Portfolio'),
        ('REINSURANCE_HELD', 'Reinsurance Held Portfolio'),
        ('REINSURANCE_ISSUED', 'Reinsurance Issued Portfolio'),
    ]
    portfolio_type = models.CharField(
        max_length=20,
        choices=PORTFOLIO_TYPE_CHOICES,
        default='INSURANCE',
        db_index=True
    )

    # For reinsurance portfolios, link to underlying insurance portfolio
    underlying_insurance_portfolio = models.ForeignKey(
        'self',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='reinsurance_portfolios',
        help_text="For reinsurance portfolios: the insurance portfolio being reinsured"
    )

    class Meta:
        db_table = 'ifrs17_portfolio'
        ordering = ('code',)

    def __str__(self):
        return f"{self.name} ({self.code})"

    @property
    def is_reinsurance_portfolio(self):
        return self.portfolio_type == 'REINSURANCE'

    @property
    def is_insurance_portfolio(self):
        return self.portfolio_type == 'INSURANCE'
    
    def validate_portfolio_structure(self):
        """
        Validate portfolio structure and IFRS 17 compliance
        """
        errors = []
        warnings = []
        
        # Check if portfolio has product types
        product_types_count = self.product_types.count()
        if product_types_count == 0:
            warnings.append('Portfolio has no product types defined')
        
        # Check if portfolio has cohort groups
        cohort_groups_count = self.cohort_groups.count()
        if cohort_groups_count == 0:
            warnings.append('Portfolio has no cohort groups defined')
        
        # Check currency consistency
        if self.currency:
            inconsistent_products = self.product_types.exclude(currency=self.currency)
            if inconsistent_products.exists():
                warnings.append(f'{inconsistent_products.count()} product types have different currency than portfolio default')
        
        # Check reinsurance portfolio structure
        if self.portfolio_type in ['REINSURANCE_HELD', 'REINSURANCE_ISSUED']:
            if not self.underlying_insurance_portfolio:
                errors.append('Reinsurance portfolio must have an underlying insurance portfolio')
            elif self.underlying_insurance_portfolio.portfolio_type != 'INSURANCE':
                errors.append('Underlying portfolio must be an insurance portfolio')
        
        # Check for circular references in reinsurance
        if self.underlying_insurance_portfolio:
            if self.underlying_insurance_portfolio == self:
                errors.append('Portfolio cannot be its own underlying portfolio')
        
        # Check business unit consistency
        inconsistent_cohorts = self.cohort_groups.exclude(
            portfolio__business_unit=self.business_unit
        )
        if inconsistent_cohorts.exists():
            errors.append(f'{inconsistent_cohorts.count()} cohort groups have different business unit')
        
        return {
            'is_valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings,
            'product_types_count': product_types_count,
            'cohort_groups_count': cohort_groups_count
        }
    
    def validate_ifrs17_compliance(self):
        """
        Validate IFRS 17 specific requirements for portfolios
        """
        errors = []
        warnings = []
        
        # IFRS 17.14 - Similar risks and managed together
        if not self.risk_profile:
            warnings.append('Risk profile description is missing - required for IFRS 17.14 compliance')
        
        # Check measurement model consistency within portfolio
        measurement_models = set()
        for product_type in self.product_types.all():
            measurement_models.add(product_type.measurement_model)
        
        if len(measurement_models) > 2:
            warnings.append(f'Portfolio contains {len(measurement_models)} different measurement models - consider splitting')
        
        # Check annual cohort requirements
        cohorts_without_year = self.cohort_groups.filter(issue_year__isnull=True)
        if cohorts_without_year.exists():
            errors.append(f'{cohorts_without_year.count()} cohort groups missing issue year')
        
        # Check profitability grouping
        cohorts_without_profitability = self.cohort_groups.filter(profitability_group__isnull=True)
        if cohorts_without_profitability.exists():
            errors.append(f'{cohorts_without_profitability.count()} cohort groups missing profitability group')
        
        return {
            'is_compliant': len(errors) == 0,
            'errors': errors,
            'warnings': warnings,
            'measurement_models': list(measurement_models)
        }

class ProductType(BaseAuditModel):
    """Detailed insurance product types"""
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    product_line = models.ForeignKey(ProductLine, on_delete=models.PROTECT, related_name='product_types')
    portfolio = models.ForeignKey(Portfolio, on_delete=models.PROTECT, related_name='product_types')
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    MEASUREMENT_MODEL_CHOICES = [
            ('GMM', 'General Measurement Model'),
            ('PAA', 'Premium Allocation Approach'),
            ('VFA', 'Variable Fee Approach')
        ]
    # IFRS 17 Classification
    measurement_model = models.CharField(
        max_length=10,
        choices=MEASUREMENT_MODEL_CHOICES,
        db_index=True
    )

    PREMIUM_FREQUENCY_CHOICES = [
        ('UPFRONT', 'Upfront'),
        ('SINGLE', 'Single Premium'),
        ('ANNUAL', 'Annual'),
        ('SEMI_ANNUAL', 'Semi-Annual'),
        ('QUARTERLY', 'Quarterly'),
        ('MONTHLY', 'Monthly')
    ]

    premium_pattern = models.CharField(max_length=11, choices=PREMIUM_FREQUENCY_CHOICES, default='SINGLE')
    # Eligibility criteria for measurement models
    coverage_period_months = models.PositiveIntegerField(help_text="Coverage period in months", null=True, blank=True)
    has_discretionary_participation = models.BooleanField(default=False)
    # Expected loss ratio
    risk_adjustment_rate = models.DecimalField(max_digits=8, decimal_places=6, default=0.00, validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('1.00'))])
    expected_loss_ratio = models.DecimalField(max_digits=8, decimal_places=6, default=0, validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('1.00'))])
    expense_ratio = models.DecimalField(max_digits=8, decimal_places=6, default=0, validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('1.00'))])
    # Development Factor
    development_factor = models.DecimalField(max_digits=8, decimal_places=6, default=0, validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('1.00'))])

    # Product configuration
    minimum_sum_assured = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    maximum_sum_assured = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    minimum_age = models.PositiveSmallIntegerField(default=18)
    maximum_age = models.PositiveSmallIntegerField(default=65)

    class Meta:
        db_table = 'ifrs17_product_type'
        ordering = ['code']

    @property
    def contract_count(self):
        return InsuranceContract.objects.filter(product_type=self).count()

    def contracts(self):
        return InsuranceContract.objects.filter(product_type=self)

    def __str__(self):
        return f"{self.name} ({self.code}) - {self.measurement_model}"
    
    def validate_measurement_model_eligibility(self):
        """
        Validate if the product type is eligible for its assigned measurement model
        """
        errors = []
        warnings = []
        
        # PAA Eligibility checks
        if self.measurement_model == 'PAA':
            if self.coverage_period_months and self.coverage_period_months > 12:
                warnings.append(f'Coverage period {self.coverage_period_months} months may not be suitable for PAA')
            
            if self.has_discretionary_participation:
                errors.append('Products with discretionary participation features cannot use PAA')
            
            if self.premium_pattern in ['UPFRONT', 'SINGLE']:
                # Single premium products may be suitable for PAA
                pass
            elif self.premium_pattern in ['ANNUAL', 'SEMI_ANNUAL', 'QUARTERLY', 'MONTHLY']:
                # Regular premium products - check coverage period
                if self.coverage_period_months and self.coverage_period_months <= 12:
                    pass  # Suitable for PAA
                else:
                    warnings.append('Long-term regular premium products may not be suitable for PAA')
        
        # VFA Eligibility checks
        elif self.measurement_model == 'VFA':
            if not self.has_discretionary_participation:
                errors.append('VFA requires products with discretionary participation features')
            
            # Check if product has underlying items (simplified check)
            if not hasattr(self, 'underlying_items') or not self.underlying_items:
                warnings.append('VFA products should have underlying items defined')
        
        # GMM is the default and can be used for any product
        elif self.measurement_model == 'GMM':
            # GMM can be used for any contract, but check for optimization opportunities
            if not self.has_discretionary_participation and self.coverage_period_months and self.coverage_period_months <= 12:
                warnings.append('This product may be eligible for PAA which could simplify measurement')
        
        return {
            'is_eligible': len(errors) == 0,
            'errors': errors,
            'warnings': warnings,
            'measurement_model': self.measurement_model
        }
    
    def validate_product_configuration(self):
        """
        Validate product type configuration for data consistency
        """
        errors = []
        warnings = []
        
        # Currency consistency
        if self.currency != self.portfolio.currency:
            if self.portfolio.currency:
                warnings.append(f'Product currency {self.currency} differs from portfolio currency {self.portfolio.currency}')
        
        # Age limits validation
        if self.minimum_age >= self.maximum_age:
            errors.append(f'Minimum age {self.minimum_age} must be less than maximum age {self.maximum_age}')
        
        if self.minimum_age < 0 or self.maximum_age > 120:
            errors.append('Age limits must be between 0 and 120')
        
        # Sum assured limits
        if self.maximum_sum_assured and self.minimum_sum_assured > self.maximum_sum_assured:
            errors.append(f'Minimum sum assured {self.minimum_sum_assured} cannot exceed maximum {self.maximum_sum_assured}')
        
        if self.minimum_sum_assured < 0:
            errors.append('Minimum sum assured cannot be negative')
        
        # Risk ratios validation
        if self.expected_loss_ratio > Decimal('1.00'):
            warnings.append(f'Expected loss ratio {self.expected_loss_ratio} exceeds 100%')
        
        if self.expense_ratio > Decimal('0.50'):
            warnings.append(f'Expense ratio {self.expense_ratio} is unusually high (>50%)')
        
        if self.risk_adjustment_rate > Decimal('0.20'):
            warnings.append(f'Risk adjustment rate {self.risk_adjustment_rate} is unusually high (>20%)')
        
        # Coverage period validation
        if self.coverage_period_months:
            if self.coverage_period_months <= 0:
                errors.append('Coverage period must be positive')
            elif self.coverage_period_months > 600:  # 50 years
                warnings.append(f'Coverage period {self.coverage_period_months} months is unusually long')
        
        # Premium pattern consistency
        if self.premium_pattern == 'SINGLE' and self.coverage_period_months and self.coverage_period_months > 12:
            warnings.append('Single premium pattern with long coverage period - consider measurement model implications')
        
        return {
            'is_valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings
        }
    
    def validate_ifrs17_compliance(self):
        """
        Validate IFRS 17 specific requirements for product types
        """
        errors = []
        warnings = []
        
        # Check measurement model assignment
        if not self.measurement_model:
            errors.append('Measurement model must be assigned for IFRS 17 compliance')
        
        # Validate measurement model eligibility
        eligibility_result = self.validate_measurement_model_eligibility()
        errors.extend(eligibility_result['errors'])
        warnings.extend(eligibility_result['warnings'])
        
        # Check portfolio consistency
        if self.portfolio.portfolio_type == 'REINSURANCE_HELD':
            if self.measurement_model == 'VFA':
                warnings.append('VFA for reinsurance held contracts requires careful consideration')
        
        # Check for annual cohort requirements
        cohort_groups = self.portfolio.cohort_groups.all()
        if not cohort_groups.exists():
            errors.append('Product type must have associated cohort groups for IFRS 17 compliance')
        else:
            # Check measurement model consistency across cohorts
            cohort_models = set(cg.measurement_model for cg in cohort_groups if cg.measurement_model)
            if len(cohort_models) > 1:
                warnings.append(f'Multiple measurement models in cohorts: {cohort_models}')
            elif cohort_models and self.measurement_model not in cohort_models:
                warnings.append(f'Product measurement model {self.measurement_model} differs from cohort models {cohort_models}')
        
        return {
            'is_compliant': len(errors) == 0,
            'errors': errors,
            'warnings': warnings,
            'measurement_model': self.measurement_model
        }

class CohortGroup(BaseAuditModel):
    """IFRS 17.22 - Annual cohorts within a portfolio by profitability"""
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    portfolio = models.ForeignKey(Portfolio, on_delete=models.PROTECT, null=True, blank=True, related_name='cohort_groups')
    
    # Cohort type to distinguish between insurance and reinsurance cohorts
    COHORT_TYPE_CHOICES = [
        ('INSURANCE', 'Insurance Cohort'),
        ('REINSURANCE', 'Reinsurance Cohort')
    ]
    cohort_type = models.CharField(
        max_length=20,
        choices=COHORT_TYPE_CHOICES,
        default='INSURANCE',
        db_index=True,
        help_text="Type of cohort (insurance or reinsurance)"
    )
    
    # For reinsurance cohorts, link to underlying insurance cohorts
    underlying_insurance_cohorts = models.ManyToManyField(
        'self',
        through='ReinsuranceCoverage',
        through_fields=('reinsurance_cohort', 'insurance_cohort'),
        symmetrical=False,
        related_name='covering_reinsurance_cohorts',
        limit_choices_to={'cohort_type': 'INSURANCE'},
        blank=True,
        help_text="Insurance cohorts covered by this reinsurance cohort"
    )

    # Existing fields remain the same...
    issue_year = models.PositiveIntegerField(db_index=True)
    issue_quarter = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(4)],
        null=True, blank=True
    )
    profitability_group = models.CharField(
        max_length=20,
        choices=[
            ('ONEROUS', 'Onerous at Initial Recognition'),
            ('NO_GAIN', 'No Significant Possibility of Becoming Onerous'),
            ('REMAINING', 'Remaining Contracts')
        ],
        db_index=True
    )

    # IFRS 17 measurement model (set at cohort/group level)
    measurement_model = models.CharField(
        max_length=10,
        choices=[
            ('GMM', 'General Measurement Model'),
            ('PAA', 'Premium Allocation Approach'),
            ('VFA', 'Variable Fee Approach')
        ],
        null=True,
        blank=True,
        db_index=True,
        help_text="IFRS 17 measurement model for this cohort"
    )

    # Business metrics are now calculated properties

    # Status tracking
    valuation_status = models.CharField(
        max_length=20,
        choices=[
            ('ACTIVE', 'Active'),
            ('MATURE', 'Matured'),
            ('LAPSED', 'Lapsed'),
            ('SURRENDERED', 'Surrendered')
        ],
        default='ACTIVE'
    )

    class Meta:
        db_table = 'ifrs17_cohort_group'
        unique_together = [['portfolio', 'issue_year', 'profitability_group']]
        ordering = ['-issue_year', 'code']
        indexes = [
            models.Index(fields=['issue_year', 'profitability_group']),
            models.Index(fields=['portfolio', 'valuation_status']),
            models.Index(fields=['cohort_type', 'issue_year']),  # New index
        ]

    @property
    def is_reinsurance_cohort(self):
        return self.cohort_type == 'REINSURANCE'

    @property
    def is_insurance_cohort(self):
        return self.cohort_type == 'INSURANCE'

    def get_underlying_insurance_contracts(self):
        """Get all insurance contracts covered by this reinsurance cohort"""
        if not self.is_reinsurance_cohort:
            return InsuranceContract.objects.none()

        # Get insurance cohorts covered by this reinsurance cohort
        insurance_cohorts = self.underlying_insurance_cohorts.all()
        return InsuranceContract.objects.filter(
            cohort_group__in=insurance_cohorts,
            contract_type='DIRECT'
        )

    def validate_ifrs17_reinsurance_cohort(self):
        """Validate reinsurance cohort compliance with IFRS 17"""
        if not self.is_reinsurance_cohort:
            return {'is_compliant': True, 'issues': []}

        issues = []

        # Reinsurance cohorts must have underlying insurance cohorts
        if not self.underlying_insurance_cohorts.exists():
            issues.append("Reinsurance cohort must cover at least one insurance cohort")

        # Reinsurance cohort portfolio must be reinsurance type
        if self.portfolio and not self.portfolio.is_reinsurance_portfolio:
            issues.append("Reinsurance cohort must be in a reinsurance portfolio")

        return {
            'is_compliant': len(issues) == 0,
            'issues': issues
        }

    @property
    def inception_year(self):
        """
        Alias for issue_year to maintain backward compatibility with IFRS 17 engine.
        IFRS 17.22 requires annual cohorts based on inception/issue year.
        """
        return self.issue_year

    @property
    def total_contracts(self):
        """Calculate total number of contracts in this cohort group"""
        return self.contracts.count()

    @property
    def total_sum_assured(self):
        """Calculate total sum assured for all contracts in this cohort group"""
        from django.db.models import Sum
        result = self.contracts.aggregate(total=Sum('sum_assured'))['total']
        return result or 0

    @property
    def total_total_premium(self):
        """Calculate total premium for all contracts in this cohort group"""
        from django.db.models import Sum
        result = self.contracts.aggregate(total=Sum('total_premium'))['total']
        return result or 0

    @property
    def average_issue_age(self):
        """Calculate average issue age for all contracts in this cohort group"""
        from django.db.models import Avg

        # Calculate age at inception for each contract and then average
        # Age = year difference between inception_date and date_of_birth
        contracts_with_age = self.contracts.annotate(
            age_at_inception=Extract('inception_date', 'year') - Extract('date_of_birth', 'year')
        )
        result = contracts_with_age.aggregate(avg=Avg('age_at_inception'))['avg']
        return result

    def get_active_contracts(self):
        """
        Get active contracts in this cohort group.
        Optimized with select_related for better performance.
        """
        return self.contracts.select_related('contract_currency').filter(
            contract_status='ACTIVE'
        )

    def validate_ifrs17_annual_cohort(self) -> Dict[str, Any]:
        """
        Validate IFRS 17.22 annual cohort compliance.
        
        Returns:
            Dict containing validation results and compliance status
        """
        validation_result = {
            'is_compliant': True,
            'issues': [],
            'warnings': [],
            'cohort_year': self.issue_year,
            'profitability_group': self.profitability_group
        }

        try:
            # Check if all contracts in cohort have same issue year
            contract_years = set(
                self.contracts.values_list('inception_date__year', flat=True)
            )

            if len(contract_years) > 1:
                validation_result['is_compliant'] = False
                validation_result['issues'].append(
                    f"Contracts span multiple years: {sorted(contract_years)}"
                )

            # Check if cohort year matches contract inception years
            if contract_years and self.issue_year not in contract_years:
                validation_result['is_compliant'] = False
                validation_result['issues'].append(
                    f"Cohort issue_year {self.issue_year} doesn't match contract years {sorted(contract_years)}"
                )

            # Check profitability group consistency
            if self.profitability_group not in ['ONEROUS', 'NO_GAIN', 'REMAINING']:
                validation_result['is_compliant'] = False
                validation_result['issues'].append(
                    f"Invalid profitability group: {self.profitability_group}"
                )

            # Performance warning for large cohorts
            contract_count = self.total_contracts
            if contract_count > 10000:
                validation_result['warnings'].append(
                    f"Large cohort with {contract_count} contracts may impact performance"
                )

        except Exception as e:
            validation_result['is_compliant'] = False
            validation_result['issues'].append(f"Validation error: {str(e)}")

        return validation_result

    def __str__(self):
        return f"{self.name} - {self.issue_year} - {self.profitability_group}"

class ReinsuranceCoverage(BaseAuditModel):
    """
    Junction table defining reinsurance coverage relationships:
    1. Between reinsurance cohorts and insurance cohorts
    2. Between reinsurance contracts and insurance cohorts
    """
    # Cohort-to-cohort relationship
    reinsurance_cohort = models.ForeignKey(
        CohortGroup,
        on_delete=models.CASCADE,
        limit_choices_to={'cohort_type': 'REINSURANCE'},
        related_name='reinsurance_coverages',
        null=True,
        blank=True
    )
    insurance_cohort = models.ForeignKey(
        CohortGroup,
        on_delete=models.CASCADE,
        limit_choices_to={'cohort_type': 'INSURANCE'},
        related_name='insurance_coverages'
    )

    # Contract-to-cohort relationship
    reinsurance_contract = models.ForeignKey(
        'InsuranceContract',
        on_delete=models.CASCADE,
        limit_choices_to={'contract_type__in': ['REINSURANCE_HELD', 'REINSURANCE_ISSUED']},
        related_name='cohort_coverages',
        null=True,
        blank=True
    )

    # Coverage specifics
    effective_date = models.DateField()
    termination_date = models.DateField(null=True, blank=True)
    coverage_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
        help_text="Percentage of risk ceded for this specific cohort"
    )

    # Reinsurance treaty terms
    attachment_point = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Attachment point for excess of loss treaties"
    )
    limit_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Coverage limit for excess of loss treaties"
    )

    class Meta:
        db_table = 'reinsurance_coverage'
        unique_together = [
            ['reinsurance_cohort', 'insurance_cohort'],
            ['reinsurance_contract', 'insurance_cohort']
        ]
        indexes = [
            models.Index(fields=['effective_date', 'termination_date']),
            models.Index(fields=['reinsurance_contract', 'insurance_cohort']),
            models.Index(fields=['reinsurance_cohort', 'insurance_cohort']),
        ]

    def clean(self):
        """Validate reinsurance coverage consistency"""
        # Ensure either reinsurance_cohort or reinsurance_contract is set, but not both
        if bool(self.reinsurance_cohort) == bool(self.reinsurance_contract):
            raise ValidationError(
                "Either reinsurance_cohort or reinsurance_contract must be set, but not both"
            )

        # Validate cohort-to-cohort relationship
        if self.reinsurance_cohort:
            if (self.reinsurance_cohort.portfolio and self.insurance_cohort.portfolio and
                    self.reinsurance_cohort.portfolio.portfolio_type == 'REINSURANCE_HELD' and
                    self.reinsurance_cohort.portfolio.underlying_insurance_portfolio != self.insurance_cohort.portfolio):
                raise ValidationError(
                    "Reinsurance held portfolio must match the underlying insurance portfolio"
                )

        # Validate contract-to-cohort relationship
        if self.reinsurance_contract:
            if self.reinsurance_contract.contract_type not in ['REINSURANCE_HELD', 'REINSURANCE_ISSUED']:
                raise ValidationError(
                    "Only reinsurance contracts can be linked to insurance cohorts"
                )

    def __str__(self):
        if self.reinsurance_cohort:
            return f"{self.reinsurance_cohort} covers {self.insurance_cohort} ({self.coverage_percentage}%)"
        return f"{self.reinsurance_contract} covers {self.insurance_cohort} ({self.coverage_percentage}%)"

class InsuranceContract(BaseAuditModel):
    """
    Unified insurance and reinsurance contracts model
    Supports both direct insurance and reinsurance contracts
    """
    CONTRACT_TYPE_CHOICES = [
        ('DIRECT', 'Insurance'),
        ('REINSURANCE_HELD', 'Reinsurance Held'),
        ('REINSURANCE_ISSUED', 'Reinsurance Issued'),
    ]
    CONTRACT_STATUS_CHOICES=[
            ('ACTIVE', 'Active'),
            ('LAPSED', 'Lapsed'),
            ('SURRENDERED', 'Surrendered'),
            ('MATURED', 'Matured'),
            ('DEATH_CLAIM', 'Death Claim Paid'),
            ('CANCELLED', 'Cancelled'),
            ('EXPIRED', 'Expired'),
            ('SUSPENDED', 'Suspended')
        ]
    REINSURANCE_TYPE_CHOICES = [
        ('QUOTA_SHARE', 'Quota Share'),
        ('SURPLUS', 'Surplus'),
        ('EXCESS_OF_LOSS', 'Excess of Loss'),
        ('STOP_LOSS', 'Stop Loss'),
        ('CATASTROPHE', 'Catastrophe'),
        ('FACULTATIVE', 'Facultative'),
        ('TREATY', 'Treaty'),
    ]


    PREMIUM_FREQUENCY_CHOICES=[
        ('UPFRONT', 'Upfront'),
        ('SINGLE', 'Single Premium'),
            ('ANNUAL', 'Annual'),
            ('SEMI_ANNUAL', 'Semi-Annual'),
            ('QUARTERLY', 'Quarterly'),
            ('MONTHLY', 'Monthly')
        ]

    GENDER_CHOICE=[('MALE', 'Male'), ('FEMALE', 'Female'), ('OTHER', 'Other')]
    SMOKING_STATUS_CHOICE=[('SMOKER', 'Smoker'), ('NON_SMOKER', 'Non-Smoker'), ('UNKNOWN', 'Unknown')]
    contract_number = models.CharField(max_length=50, unique=True, db_index=True, help_text="Will be automatically generate if you leave blank")
    contract_type = models.CharField(max_length=20,choices=CONTRACT_TYPE_CHOICES,default='DIRECT',db_index=True)
    cohort_group = models.ForeignKey(CohortGroup, on_delete=models.PROTECT, related_name='contracts', null=True, blank=True)
    product_type = models.ForeignKey(ProductType, on_delete=models.PROTECT, related_name='contracts', help_text="Product type for automatic cohort assignment")

    # Contract dates
    issue_date = models.DateField()
    inception_date = models.DateField(db_index=True)
    maturity_date = models.DateField(db_index=True)

    # Contract amounts
    sum_assured = models.DecimalField(max_digits=25, decimal_places=2, default=0)
    modal_premium = models.DecimalField(max_digits=25, decimal_places=2, default=0)
    gross_premium = models.DecimalField(max_digits=25, decimal_places=2, default=0, help_text="Gross premium amount (alternative to modal premium)")
    premium_frequency = models.CharField(max_length=25,choices=PREMIUM_FREQUENCY_CHOICES,default='SINGLE')
    # policy_term - converted to property

    # Insured details
    date_of_birth = models.DateField(blank=True, null=True,help_text="Date of birth of the insured")
    insured_gender = models.CharField(max_length=10,choices=GENDER_CHOICE, default="OTHER")
    insured_smoking_status = models.CharField(max_length=15, choices=SMOKING_STATUS_CHOICE,default='UNKNOWN')

    # Contract status
    contract_status = models.CharField(max_length=20,choices=CONTRACT_STATUS_CHOICES, default='ACTIVE', db_index=True)

    # Currency and geography
    contract_currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    
    # Reinsurance-specific fields
    reinsurance_type = models.CharField(max_length=20, choices=REINSURANCE_TYPE_CHOICES,blank=True, null=True,help_text="Reinsurance type (for reinsurance contracts only)")
    reinsurer_name = models.CharField(max_length=200, blank=True, help_text="Reinsurer name")
    reinsurer_rating = models.CharField(max_length=10, blank=True, help_text="Credit rating (e.g., AAA, AA+)")
    coverage_percentage = models.DecimalField(max_digits=11, decimal_places=2, validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))], default=0, help_text="Percentage of risk ceded (0-100%)")
    retention_amount = models.DecimalField(max_digits=25, decimal_places=2, default=0, help_text="Retention amount for excess of loss contracts")
    limit_amount = models.DecimalField(max_digits=25, decimal_places=2, null=True, blank=True, help_text="Coverage limit for excess of loss contracts")
    reinsurance_premium_amount = models.DecimalField(max_digits=25, decimal_places=2, default=0, help_text="Total reinsurance premium amount (not percentage)")
    commission_amount = models.DecimalField(max_digits=15,decimal_places=2,default=0,help_text="Total commission amount from reinsurer (not percentage)")
    reinsurance_share = models.DecimalField(max_digits=11, decimal_places=6, default=0, blank=True, null=True, validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))])
    reinsurance_commission_amount = models.DecimalField(max_digits=15,decimal_places=2,default=0, help_text="Total reinsurance commission amount (not percentage)")
    profit_commission_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text="Total profit commission amount (not percentage)"
    )
    cedent = models.ForeignKey(
        BusinessUnit,
        on_delete=models.PROTECT,
        related_name='ceded_reinsurance_contracts',
        blank=True,
        null=True,
        help_text="The ceding company (insurance company) that cedes risk to the reinsurer"
    )
    
    # Reinsurance coverage relationships
    reinsurance_contract = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        related_name='covered_contracts',
        blank=True,
        null=True,
        help_text="Reinsurance contract covering this insurance contract"
    )
    covered_cohort_groups = models.ManyToManyField(
        CohortGroup,
        through='ReinsuranceCoverage',
        through_fields=('reinsurance_contract', 'insurance_cohort'),
        related_name='reinsurance_covered_contracts',
        blank=True,
        help_text="Insurance cohorts covered by this reinsurance contract"
    )

    def validate_paa_eligibility(self, paa_config=None):
        """
        Validate if this contract is eligible for PAA measurement model
        based on PAAConfiguration criteria
        """
        from core.models import PAAConfiguration
        
        if not paa_config:
            try:
                paa_config = PAAConfiguration.objects.get(is_active=True)
            except PAAConfiguration.DoesNotExist:
                return {
                    'is_eligible': False,
                    'errors': ['No active PAA configuration found'],
                    'warnings': []
                }
        
        errors = []
        warnings = []
        
        # Check coverage period
        if self.product_type.coverage_period_months:
            if self.product_type.coverage_period_months > paa_config.max_coverage_period_months:
                errors.append(f'Coverage period ({self.product_type.coverage_period_months} months) exceeds PAA limit ({paa_config.max_coverage_period_months} months)')
        
        # Check if cohort has explicit PAA designation
        if self.cohort_group and self.cohort_group.measurement_model:
            if self.cohort_group.measurement_model != 'PAA':
                errors.append(f'Cohort measurement model is {self.cohort_group.measurement_model}, not PAA')
        
        # Check contract status
        if self.contract_status not in ['ACTIVE', 'SUSPENDED']:
            warnings.append(f'Contract status is {self.contract_status}, may not be suitable for PAA')
        
        # Check premium frequency
        if self.premium_frequency in ['MONTHLY'] and paa_config.max_coverage_period_months <= 12:
            warnings.append('Monthly premium frequency with short coverage period may not be optimal for PAA')
        
        return {
            'is_eligible': len(errors) == 0,
            'errors': errors,
            'warnings': warnings,
            'measurement_model': 'PAA'
        }
    
    def validate_gmm_eligibility(self):
        """
        Validate if this contract is eligible for GMM measurement model
        """
        errors = []
        warnings = []
        
        # GMM is the default model, so most contracts are eligible
        # Check for specific exclusions
        
        # Check if contract has discretionary participation features
        if self.product_type.has_discretionary_participation:
            warnings.append('Contract has discretionary participation features - consider VFA instead')
        
        # Check contract complexity
        if self.reinsurance_type and self.contract_type == 'REINSURANCE_HELD':
            warnings.append('Reinsurance contracts may require special GMM considerations')
        
        # Check for long-term contracts
        if self.product_type.coverage_period_months and self.product_type.coverage_period_months > 120:
            warnings.append('Long-term contract (>10 years) - ensure appropriate discount rates')
        
        return {
            'is_eligible': True,  # GMM is generally applicable to all contracts
            'errors': errors,
            'warnings': warnings,
            'measurement_model': 'GMM'
        }
    
    def validate_vfa_eligibility(self):
        """
        Validate if this contract is eligible for VFA measurement model
        """
        errors = []
        warnings = []
        
        # VFA requires discretionary participation features
        if not self.product_type.has_discretionary_participation:
            errors.append('VFA requires contracts with discretionary participation features')
        
        # Check if contract has underlying items
        if not hasattr(self, 'underlying_items') or not self.product_type.has_discretionary_participation:
            errors.append('VFA requires contracts with underlying items that determine participation')
        
        # Check contract type
        if self.contract_type in ['REINSURANCE_HELD', 'REINSURANCE_ISSUED']:
            warnings.append('Reinsurance contracts typically do not qualify for VFA')
        
        # Check for variable fee structure
        if self.product_type.expected_loss_ratio == 0:
            warnings.append('No expected loss ratio defined - verify variable fee structure')
        
        return {
            'is_eligible': len(errors) == 0,
            'errors': errors,
            'warnings': warnings,
            'measurement_model': 'VFA'
        }
    
    def validate_data_consistency(self):
        """
        Validate data consistency for this contract
        """
        errors = []
        warnings = []
        
        # Date consistency checks
        if self.inception_date < self.issue_date:
            errors.append('Inception date cannot be before issue date')
        
        if self.maturity_date <= self.inception_date:
            errors.append('Maturity date must be after inception date')
        
        # Amount consistency checks
        if self.sum_assured < 0:
            errors.append('Sum assured cannot be negative')
        
        if self.modal_premium < 0:
            errors.append('Modal premium cannot be negative')
        
        # Product type consistency
        if self.product_type.portfolio != self.cohort_group.portfolio:
            errors.append('Contract product type portfolio does not match cohort group portfolio')
        
        # Currency consistency
        if self.contract_currency != self.product_type.currency:
            warnings.append('Contract currency differs from product type currency')
        
        # Age validation for life insurance
        if self.date_of_birth:
            from datetime import date
            age_at_issue = (self.issue_date - self.date_of_birth).days // 365
            if age_at_issue < self.product_type.minimum_age:
                errors.append(f'Insured age at issue ({age_at_issue}) below minimum age ({self.product_type.minimum_age})')
            if age_at_issue > self.product_type.maximum_age:
                errors.append(f'Insured age at issue ({age_at_issue}) above maximum age ({self.product_type.maximum_age})')
        
        # Sum assured limits
        if self.sum_assured < self.product_type.minimum_sum_assured:
            errors.append(f'Sum assured ({self.sum_assured}) below minimum ({self.product_type.minimum_sum_assured})')
        
        if self.product_type.maximum_sum_assured and self.sum_assured > self.product_type.maximum_sum_assured:
            errors.append(f'Sum assured ({self.sum_assured}) above maximum ({self.product_type.maximum_sum_assured})')
        
        # Reinsurance specific validations
        if self.contract_type in ['REINSURANCE_HELD', 'REINSURANCE_ISSUED']:
            if not self.reinsurance_type:
                errors.append('Reinsurance contracts must have a reinsurance type')
            
            if self.coverage_percentage < 0 or self.coverage_percentage > 100:
                errors.append('Coverage percentage must be between 0 and 100')
            
            if self.contract_type == 'REINSURANCE_HELD' and not self.reinsurer_name:
                warnings.append('Reinsurer name should be specified for reinsurance held contracts')
        
        return {
            'is_consistent': len(errors) == 0,
            'errors': errors,
            'warnings': warnings
        }

    covering_reinsurance_contract = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        related_name='covered_insurance_contracts',
        blank=True,
        null=True,
        limit_choices_to={'contract_type': 'REINSURANCE_ISSUED'},
        help_text="Reinsurance contract that covers this insurance contract"
    )

    # Additional contract features
    riders = models.JSONField(default=list, blank=True, help_text="List of rider codes")
    bonus_options = models.JSONField(default=dict, blank=True)
    surrender_charge_schedule = models.JSONField(default=list, blank=True)

    """
    Updated InsuranceContract.clean() method with proper validation
    Handles different requirements for PAA vs GMM/VFA
    """

    def clean(self):
        """
        Validate contract consistency based on contract type and measurement model.

        Validates:
        - Contract type specific requirements
        - Measurement model specific requirements
        - IFRS 17 cohort assignment consistency
        - Required fields based on product characteristics
        """
        from django.core.exceptions import ValidationError

        # =================================================================
        # REINSURANCE CONTRACT VALIDATION
        # =================================================================
        if self.contract_type == 'REINSURANCE_ISSUED':
            # Reinsurance contracts should not have direct cohort assignment
            if self.cohort_group:
                raise ValidationError(
                    "Reinsurance contracts should not be directly associated with cohort groups. "
                    "Use ReinsuranceCoverage model to link reinsurance to cohort groups."
                )

            # Reinsurance-specific required fields
            if not self.reinsurance_type:
                raise ValidationError("Reinsurance type is required for reinsurance contracts")

            if not self.reinsurer_name:
                raise ValidationError("Reinsurer name is required for reinsurance contracts")

            return  # Skip insurance-specific validation

        # =================================================================
        # REINSURANCE HELD VALIDATION
        # =================================================================
        if self.contract_type == 'REINSURANCE_HELD':
            if not self.reinsurance_type:
                raise ValidationError("Reinsurance type is required for reinsurance held contracts")

            if not self.reinsurer_name:
                raise ValidationError("Reinsurer name is required for reinsurance held contracts")

            return  # Skip insurance-specific validation

        # =================================================================
        # DIRECT INSURANCE CONTRACT VALIDATION
        # =================================================================
        if self.contract_type == 'DIRECT':

            # Insurance contracts should not have reinsurance fields populated
            if self.reinsurance_type or self.reinsurer_name:
                raise ValidationError(
                    "Reinsurance fields should only be used for reinsurance contracts. "
                    "Use reinsurance_contract FK to link to covering reinsurance."
                )

            # ----- Required fields for all insurance contracts -----
            # if not self.product_type:
            #     raise ValidationError("Product type is required for insurance contracts")

            if not self.inception_date:
                raise ValidationError("Inception date is required for insurance contracts")

            if not self.issue_date:
                raise ValidationError("Issue date is required for insurance contracts")

            if not self.maturity_date:
                raise ValidationError("Maturity date is required for insurance contracts")

            # Premium is always required (PAA and GMM/VFA) - either modal or gross premium
            modal_premium_valid = self.modal_premium and self.modal_premium > Decimal('0')
            gross_premium_valid = self.gross_premium and self.gross_premium > Decimal('0')
            
            if not modal_premium_valid and not gross_premium_valid:
                raise ValidationError("Either modal premium or gross premium must be greater than 0 for insurance contracts")
            
            # Ensure only one premium type is used
            if modal_premium_valid and gross_premium_valid:
                raise ValidationError("Please specify either modal premium or gross premium, not both")

            # ----- Date logic validation -----
            if self.maturity_date <= self.inception_date:
                raise ValidationError(
                    f"Maturity date ({self.maturity_date}) must be after inception date ({self.inception_date})"
                )

            if self.issue_date > self.inception_date:
                raise ValidationError(
                    f"Issue date ({self.issue_date}) cannot be after inception date ({self.inception_date})"
                )

            # ----- Measurement model specific validation -----
            measurement_model = self.product_type.measurement_model

            # GMM/VFA require sum assured
            if measurement_model in ['GMM', 'VFA']:
                if not self.sum_assured or self.sum_assured <= Decimal('0'):
                    raise ValidationError(
                        f"Sum assured must be greater than 0 for {measurement_model} contracts. "
                        f"GMM and VFA require defined coverage amounts."
                    )

                # Life insurance specific fields for GMM/VFA
                if not self.date_of_birth:
                    raise ValidationError(
                        f"Date of birth is required for {measurement_model} contracts "
                        f"(needed for mortality/longevity risk assessment)"
                    )

                # Validate age is within product limits
                age_at_entry = self.insured_age_at_entry
                if age_at_entry < self.product_type.minimum_age:
                    raise ValidationError(
                        f"Insured age at entry ({age_at_entry}) is below minimum age "
                        f"({self.product_type.minimum_age}) for this product"
                    )

                if age_at_entry > self.product_type.maximum_age:
                    raise ValidationError(
                        f"Insured age at entry ({age_at_entry}) exceeds maximum age "
                        f"({self.product_type.maximum_age}) for this product"
                    )

            # PAA validation
            elif measurement_model == 'PAA':
                # Sum assured is optional for PAA (many PAA products are indemnity-based)
                # But if provided, validate it's reasonable
                if self.sum_assured and self.sum_assured < Decimal('0'):
                    raise ValidationError("Sum assured cannot be negative")

                # PAA coverage period validation (IFRS 17.53)
                if self.product_type.coverage_period_months:
                    if self.product_type.coverage_period_months > 12:
                        raise ValidationError(
                            "PAA is typically used for coverage periods of 12 months or less. "
                            f"This product has {self.product_type.coverage_period_months} months. "
                            "Consider using GMM instead."
                        )

            # VFA specific validation
            if measurement_model == 'VFA':
                if not self.product_type.has_discretionary_participation:
                    raise ValidationError(
                        "VFA requires discretionary participation features (IFRS 17.B101). "
                        "Product type must have has_discretionary_participation=True"
                    )

            # ----- Portfolio validation -----
            if not self.product_type.portfolio:
                raise ValidationError(
                    f"Product type '{self.product_type.name}' must be linked to a portfolio "
                    f"for IFRS 17 cohort assignment"
                )

            # ----- Cohort group validation (if manually assigned) -----
            if self.cohort_group:

                # Ensure cohort portfolio matches product type portfolio
                if self.cohort_group.portfolio != self.product_type.portfolio:
                    raise ValidationError(
                        f"Cohort group portfolio ({self.cohort_group.portfolio.name}) "
                        f"must match product type portfolio ({self.product_type.portfolio.name})"
                    )

                # IFRS 17.22: Validate annual cohort requirement
                if self.cohort_group.issue_year != self.inception_date.year:
                    raise ValidationError(
                        f"IFRS 17.22 violation: Cohort issue year ({self.cohort_group.issue_year}) "
                        f"must match contract inception year ({self.inception_date.year}). "
                        "Contracts issued more than one year apart cannot be in the same group."
                    )

                # Validate quarterly cohorts if used
                if self.cohort_group.issue_quarter:
                    contract_quarter = (self.inception_date.month - 1) // 3 + 1
                    if self.cohort_group.issue_quarter != contract_quarter:
                        raise ValidationError(
                            f"Cohort issue quarter (Q{self.cohort_group.issue_quarter}) "
                            f"must match contract inception quarter (Q{contract_quarter})"
                        )

            # ----- Sum assured validation against product limits -----
            if self.sum_assured:
                if self.product_type.minimum_sum_assured:
                    if self.sum_assured < self.product_type.minimum_sum_assured:
                        raise ValidationError(
                            f"Sum assured ({self.sum_assured:,.2f}) is below minimum "
                            f"({self.product_type.minimum_sum_assured:,.2f}) for this product"
                        )

                if self.product_type.maximum_sum_assured:
                    if self.sum_assured > self.product_type.maximum_sum_assured:
                        raise ValidationError(
                            f"Sum assured ({self.sum_assured:,.2f}) exceeds maximum "
                            f"({self.product_type.maximum_sum_assured:,.2f}) for this product"
                        )

            # ----- Premium frequency validation -----
            if self.premium_frequency not in dict(self.PREMIUM_FREQUENCY_CHOICES):
                raise ValidationError(f"Invalid premium frequency: {self.premium_frequency}")

            # ----- Currency validation -----
            if hasattr(self, 'contract_currency') and not self.contract_currency:
                raise ValidationError("Contract currency is required for insurance contracts")

            # Validate currency matches product type currency (or allow multi-currency products)
            if (hasattr(self, 'contract_currency') and self.contract_currency and 
                hasattr(self, 'product_type') and self.product_type and 
                hasattr(self.product_type, 'currency') and self.product_type.currency and
                self.product_type.currency != self.contract_currency):
                # This could be a warning rather than error if multi-currency is allowed
                logger.warning(
                    f"Contract {self.contract_number}: Contract currency "
                    f"({self.contract_currency.code}) differs from product type currency "
                    f"({self.product_type.currency.code})"
                )

    def clean_fields(self, exclude=None):
        """
        Override clean_fields to add field-level validation
        Called before clean() during full_clean()
        """
        super().clean_fields(exclude=exclude)

        # Additional field-level validations
        if 'sum_assured' not in (exclude or []):
            if self.sum_assured and self.sum_assured < Decimal('0'):
                raise ValidationError({
                    'sum_assured': 'Sum assured cannot be negative'
                })

        if 'commission_amount' not in (exclude or []):
            if self.commission_amount and self.commission_amount < Decimal('0'):
                raise ValidationError({
                    'commission_amount': 'Commission amount cannot be negative'
                })

        if 'modal_premium' not in (exclude or []):
            if self.modal_premium and self.modal_premium < Decimal('0'):
                raise ValidationError({
                    'modal_premium': 'Modal premium cannot be negative'
                })

        # Validate reinsurance percentages
        if 'coverage_percentage' not in (exclude or []):
            if self.coverage_percentage and (self.coverage_percentage < Decimal('0') or self.coverage_percentage > Decimal('100')):
                raise ValidationError({
                    'coverage_percentage': 'Coverage percentage must be between 0 and 100'
                })

    # Optional: Add a method to validate on demand
    def validate_ifrs17_compliance(self):
        """
        Comprehensive IFRS 17 compliance validation.

        Can be called manually to check compliance without saving.

        Returns:
            dict: Validation results with issues and warnings
        """
        issues = []
        warnings = []

        try:
            self.full_clean()
        except ValidationError as e:
            issues.extend(e.messages if hasattr(e, 'messages') else [str(e)])

        # Check cohort assignment
        if self.contract_type == 'DIRECT' and not self.cohort_group:
            warnings.append("Contract not assigned to cohort group (will be auto-assigned on save)")

        # Check if profitability group matches current calculation
        if self.cohort_group:
            calculated_profitability = self._determine_profitability_group()
            if calculated_profitability != self.cohort_group.profitability_group:
                warnings.append(
                    f"Calculated profitability ({calculated_profitability}) differs from "
                    f"cohort profitability ({self.cohort_group.profitability_group})"
                )

        # Check contract boundary
        if not hasattr(self, 'boundary'):
            warnings.append("Contract boundary not defined (IFRS 17.34)")

        # Check if contract has liability components
        if self.contract_type == 'DIRECT' and not self.liability_components.exists():
            warnings.append("No liability components recorded (needed for IFRS 17 measurement)")

        return {
            'is_compliant': len(issues) == 0,
            'issues': issues,
            'warnings': warnings
        }


    # Additional reinsurance properties
    @property
    def covered_insurance_cohorts(self):
        """Get insurance cohorts covered by this reinsurance contract"""
        if self.contract_type in ['REINSURANCE_HELD', 'REINSURANCE_ISSUED'] and self.cohort_group:
            return self.cohort_group.underlying_insurance_cohorts.all()
        return CohortGroup.objects.none()

    @property
    def total_covered_exposure(self):
        """Calculate total exposure covered by this reinsurance contract"""
        if not self.cohort_group or not self.cohort_group.is_reinsurance_cohort:
            return 0

        total_exposure = 0
        for insurance_cohort in self.covered_insurance_cohorts:
            total_exposure += insurance_cohort.total_sum_assured

        return total_exposure * (self.coverage_percentage / 100)

    @property
    def is_reinsurance_contract(self):
        """Check if this is a reinsurance contract"""
        return self.contract_type == 'REINSURANCE_ISSUED'

    @property
    def is_insurance_contract(self):
        """Check if this is an insurance contract"""
        return self.contract_type == 'DIRECT'

    @property
    def reinsurance_coverage_details(self):
        """Get reinsurance coverage details for insurance contracts"""
        if self.is_insurance_contract and self.reinsurance_contract:
            return {
                'reinsurer': self.reinsurance_contract.reinsurer_name,
                'coverage_percentage': self.reinsurance_contract.coverage_percentage,
                'reinsurance_type': self.reinsurance_contract.reinsurance_type
            }
        return None

    @property
    def covered_insurance_contracts(self):
        """Get insurance contracts covered by this reinsurance contract"""
        if self.is_reinsurance_contract:
            return InsuranceContract.objects.filter(
                reinsurance_contract=self,
                contract_type='INSURANCE'
            )
        return InsuranceContract.objects.none()

    @property
    def total_covered_sum_assured(self):
        """Calculate total sum assured covered by this reinsurance contract"""
        if self.is_reinsurance_contract:
            from django.db.models import Sum
            result = self.covered_insurance_contracts.aggregate(
                total=Sum('sum_assured')
            )['total']
            return result or 0
        return 0

    @property
    def calculated_reinsurance_premium(self):
        """Get reinsurance premium amount (now stored as total amount)"""
        if self.is_reinsurance_contract:
            return self.reinsurance_premium_amount
        return 0

    @property
    def first_premium_due_date(self):
        """
        Calculate first premium due date based on inception date and premium frequency.
        For most cases, this is the same as inception date.
        """

        # For single premium, due date is inception date
        if self.premium_frequency == 'SINGLE':
            return self.inception_date

        # For regular premiums, typically due on inception date
        # Could be adjusted based on business rules
        return self.inception_date

    @property
    def last_valuation_date(self):
        """
        Get the last valuation date from the most recent valuation run.
        Returns None if no valuations have been performed.
        """
        try:
            # Import here to avoid circular imports
            from valuations.models import ContractValuationResult

            latest_result = ContractValuationResult.objects.filter(
                contract=self
            ).order_by('-valuation_run__valuation_date').first()

            return latest_result.valuation_run.valuation_date if latest_result else None
        except:
            return None

    @property
    def policy_term(self):
        """
        Calculate policy term in years based on inception date and maturity date.
        """
        if self.maturity_date and self.inception_date:
            return (self.maturity_date - self.inception_date).days / 365.25
        return 0

    @property
    def current_age(self):
        """Calculate current age of the insured based on date of birth."""
        if not self.date_of_birth:
            return None
        from datetime import date
        today = date.today()
        age = today.year - self.date_of_birth.year

        # Adjust if birthday hasn't occurred this year
        if today.month < self.date_of_birth.month or (
                today.month == self.date_of_birth.month and today.day < self.date_of_birth.day
        ):
            age -= 1

        return age

    @property
    def insured_age_at_entry(self):
        """Calculate age at entry based on date of birth and inception date."""
        if self.date_of_birth and self.inception_date:
            age = self.inception_date.year - self.date_of_birth.year

            # Adjust if birthday hadn't occurred at inception
            if self.inception_date.month < self.date_of_birth.month or (
                    self.inception_date.month == self.date_of_birth.month and
                    self.inception_date.day < self.date_of_birth.day
            ):
                age -= 1

            return age
        return 0

    @property
    def years_to_maturity(self):
        """Calculate years remaining to maturity from today."""
        if not self.maturity_date:
            return None
        from datetime import date
        if self.maturity_date <= date.today():
            return 0
        return (self.maturity_date - date.today()).days / 365.25

    @property
    def is_active(self):
        """Check if contract is currently active."""
        return self.contract_status == 'ACTIVE'

    @property
    def is_single_premium(self):
        """Check if this is a single premium contract."""
        return self.premium_frequency in ['SINGLE', 'UPFRONT']

    @property
    def annual_premium(self):
        """Calculate annual premium."""
        if self.is_single_premium:
            return self.modal_premium

        frequency_factors = {
            'ANNUAL': 1,
            'SEMI_ANNUAL': 2,
            'QUARTERLY': 4,
            'MONTHLY': 12
        }

        frequency_factor = frequency_factors.get(self.premium_frequency, 1)
        return self.modal_premium * frequency_factor

    @property
    def total_premium(self):
        """Calculate total premium amount over the life of the contract."""
        # Use gross_premium if available, otherwise use modal_premium
        base_premium = self.gross_premium if self.gross_premium > 0 else self.modal_premium
        
        if self.is_single_premium:
            return base_premium

        frequency_factors = {
            'ANNUAL': 1,
            'SEMI_ANNUAL': 2,
            'QUARTERLY': 4,
            'MONTHLY': 12
        }

        frequency_factor = frequency_factors.get(self.premium_frequency, 1)
        return base_premium * frequency_factor

    @property
    def years_in_force(self):
        """Calculate years the contract has been in force from inception date to today."""
        from datetime import date
        if self.inception_date:
            today = date.today()
            if today >= self.inception_date:
                return (today - self.inception_date).days / 365.25
        return 0

    @property
    def remaining_term(self):
        """Calculate remaining term in years from today to maturity."""
        return self.years_to_maturity

    @property
    def is_lapsed(self):
        """Check if contract is lapsed."""
        return self.contract_status == 'LAPSED'

    @property
    def is_matured(self):
        """Check if contract is matured."""
        return self.contract_status == 'MATURED'

    @property
    def is_surrendered(self):
        """Check if contract is surrendered."""
        return self.contract_status == 'SURRENDERED'

    @property
    def product_line(self):
        """Get the product line through cohort group and product type."""
        if self.product_type:
            return self.product_type.product_line
        return None

    @property
    def measurement_model(self):
        """Measurement model resolved at cohort level with product type fallback.

        Returns the cohort group's measurement model if set; otherwise falls back
        to the product type's measurement model. If neither is available, returns None.
        """
        if self.product_type:
            return self.product_type.measurement_model
        return None

    @property
    def total_premiums_paid(self):
        """Calculate total premiums paid to date (placeholder - would need payment history)."""
        # This would typically require payment history data
        # For now, return 0 as a placeholder
        return 0

    @property
    def surrender_value(self):
        """Calculate current surrender value (placeholder - would need valuation data)."""
        # This would typically require valuation calculations
        # For now, return 0 as a placeholder
        return 0

    @property
    def last_premium_date(self):
        """Get the last premium payment date (placeholder - would need payment history)."""
        # This would typically require payment history data
        # For now, return None as a placeholder
        return None

    def _assign_reinsurance_cohort(self, *args, **kwargs):
        """
        Auto-assign reinsurance contracts to reinsurance cohorts
        """
        if self.cohort_group_id:
            super().save(*args, **kwargs)
            return

        if not self.inception_date:
            raise ValidationError("Inception date is required for reinsurance cohort assignment")

        # Find or create reinsurance portfolio
        reinsurance_portfolio = self._get_or_create_reinsurance_portfolio()

        # Determine profitability group for reinsurance
        profitability_group = self._determine_reinsurance_profitability()

        # Build cohort code and name
        issue_year = self.inception_date.year
        cohort_code = f"{reinsurance_portfolio.code}_{issue_year}_{profitability_group}"
        cohort_name = f"{reinsurance_portfolio.name} {issue_year} - {profitability_group}"

        # Find or create reinsurance cohort
        cohort_defaults = {
            'code': cohort_code,
            'name': cohort_name,
            'cohort_type': 'REINSURANCE',
            'portfolio': reinsurance_portfolio,
            'measurement_model': 'GMM',  # Reinsurance typically uses GMM
            'valuation_status': 'ACTIVE',
        }

        # Add audit fields
        if hasattr(self, 'created_by') and self.created_by:
            cohort_defaults['created_by'] = self.created_by
        if hasattr(self, 'updated_by') and self.updated_by:
            cohort_defaults['updated_by'] = self.updated_by

        cohort_group, created = CohortGroup.objects.get_or_create(
            portfolio=reinsurance_portfolio,
            issue_year=issue_year,
            profitability_group=profitability_group,
            cohort_type='REINSURANCE',
            defaults=cohort_defaults
        )

        self.cohort_group = cohort_group
        super().save(*args, **kwargs)

    def _get_or_create_reinsurance_portfolio(self):
        """Get or create reinsurance portfolio based on contract details"""
        import re

        # Create portfolio code based on reinsurer and type
        # portfolio_code = f"RE_{self.reinsurance_type}_{self.reinsurer_name[:10]}".upper()
        portfolio_name = f"Reinsurance {self.reinsurance_type} - {self.reinsurer_name}"

        sanitized_name = re.sub(r'[^A-Z0-9]', '', self.reinsurer_name[:10].upper())
        portfolio_code = f"RE_{self.reinsurance_type}_{sanitized_name}"[:30]  # Limit to 30 chars

        portfolio, created = Portfolio.objects.get_or_create(
            code=portfolio_code,
            defaults={
                'name': portfolio_name,
                'portfolio_type': 'REINSURANCE_HELD' if self.contract_type == 'REINSURANCE_HELD' else 'REINSURANCE_ISSUED',
                'business_unit': self.product_type.product_line.business_unit,
                'created_by': self.created_by,
                'updated_by': self.updated_by,
            }
        )
        return portfolio

        # def _determine_reinsurance_profitability(self):
        #     """
        #     Determine profitability group for reinsurance contracts
        #     Based on reinsurance premium adequacy and expected recovery patterns
        #     """
        #     # Simple heuristic - can be enhanced with actuarial analysis
        #     if self.reinsurance_premium_amount and self.commission_amount:
        #         net_cost_ratio = (self.reinsurance_premium_amount - self.commission_amount) / self.reinsurance_premium_amount
        #         if net_cost_ratio > 0.15:  # High net cost
        #             return 'ONEROUS'
        #         elif net_cost_ratio < 0.05:  # Very low net cost
        #             return 'NO_GAIN'
        #
        #     return 'REMAINING'

    def _determine_reinsurance_profitability(self):
        """
        Enhanced profitability assessment for reinsurance contracts
        Based on IFRS 17 requirements and reinsurance-specific factors
        """
        # Check if we have sufficient data for assessment
        if not self._has_sufficient_reinsurance_data():
            logger.warning(
                f"Insufficient data for reinsurance profitability assessment for contract {self.contract_number}")
            return 'REMAINING'

        # Calculate multiple profitability metrics
        profitability_score = self._calculate_reinsurance_profitability_score()

        # Classify based on comprehensive assessment
        if profitability_score <= Decimal('-0.1'):  # Clearly unprofitable
            logger.info(
                f"Reinsurance contract {self.contract_number} classified as ONEROUS (score: {profitability_score:.3f})")
            return 'ONEROUS'
        elif profitability_score >= Decimal('0.25'):  # Highly profitable with safety margin
            return 'NO_GAIN'
        else:  # Moderate profitability
            return 'REMAINING'

    def _has_sufficient_reinsurance_data(self):
        """Check if we have minimum required data for profitability assessment"""
        return (self.reinsurance_premium_amount and
                self.reinsurance_premium_amount > 0 and
                self.reinsurance_type is not None)

    def _calculate_reinsurance_profitability_score(self):
        """
        Calculate comprehensive reinsurance profitability score
        Returns score from -1.0 (very unprofitable) to 1.0 (very profitable)
        """
        score = Decimal(0.0)

        # 1. Net Cost Ratio (Primary metric)
        if self.reinsurance_premium_amount and self.commission_amount:
            net_cost_ratio = (self.reinsurance_premium_amount - self.commission_amount) / self.reinsurance_premium_amount
            # Lower net cost ratio is better (less net cost to cedant)
            score += (Decimal(0.5) - net_cost_ratio) * Decimal(2.0)  # Convert to -1 to +1 scale

        # 2. Reinsurance Type Adjustment
        score += self._get_reinsurance_type_adjustment()

        # 3. Reinsurer Credit Quality
        score += self._get_reinsurer_quality_adjustment()

        # 4. Coverage Terms Adjustment
        score += self._get_coverage_terms_adjustment()

        # 5. Historical Performance (if available)
        score += self._get_historical_performance_adjustment()

        return max(Decimal('-1.0'), min(Decimal('1.0'), score))  # Clamp between -1 and 1

    def _get_reinsurance_type_adjustment(self):
        """Adjust score based on reinsurance type risk profile"""
        adjustments = {
            'QUOTA_SHARE': Decimal('0.1'),  # Lower risk, predictable
            'SURPLUS': Decimal('0.05'),  # Moderate risk
            'EXCESS_OF_LOSS': Decimal('-0.1'),  # Higher risk, volatile
            'STOP_LOSS': Decimal('-0.15'),  # High risk, tail exposure
            'CATASTROPHE': Decimal('-0.2'),  # Very high risk
            'FACULTATIVE': Decimal('0.0'),  # Case-by-case
            'TREATY': Decimal('0.05'),  # Portfolio approach
        }
        return adjustments.get(self.reinsurance_type, Decimal('0.0'))

    def _get_reinsurer_quality_adjustment(self):
        """Adjust score based on reinsurer credit rating"""
        if not self.reinsurer_rating:
            return Decimal('-0.05')  # Unknown rating - slight penalty

        rating_adjustments = {
            'AAA': Decimal('0.15'), 'AA+': Decimal('0.12'), 'AA': Decimal('0.10'), 'AA-': Decimal('0.08'),
            'A+': Decimal('0.06'), 'A': Decimal('0.04'), 'A-': Decimal('0.02'),
            'BBB+': Decimal('0.0'), 'BBB': Decimal('-0.02'), 'BBB-': Decimal('-0.04'),
            'BB+': Decimal('-0.08'), 'BB': Decimal('-0.10'), 'BB-': Decimal('-0.12'),
            'B+': Decimal('-0.15'), 'B': Decimal('-0.18'), 'B-': Decimal('-0.20'),
            'CCC': Decimal('-0.25'), 'CC': Decimal('-0.30'), 'C': Decimal('-0.35'), 'D': Decimal('-0.50')
        }
        return rating_adjustments.get(self.reinsurer_rating.upper(), Decimal('-0.05'))

    def _get_coverage_terms_adjustment(self):
        """Adjust score based on coverage terms"""
        adjustment = Decimal(0.0)

        # Higher coverage percentage might indicate better risk transfer
        if self.coverage_percentage:
            if self.coverage_percentage >= Decimal('80'):
                adjustment += Decimal('0.05')
            elif self.coverage_percentage <= Decimal('20'):
                adjustment -= Decimal('0.05')

        # Profit commission indicates performance-based terms (favorable)
        if self.profit_commission_amount and self.profit_commission_amount > Decimal('0'):
            adjustment += Decimal('0.08')

        return Decimal(adjustment)

    def _get_historical_performance_adjustment(self):
        """Adjust based on historical performance with this reinsurer/type"""
        # This would require historical data - placeholder for future enhancement
        return Decimal(0.0)

    @property
    def next_premium_due_date(self):
        """Calculate next premium due date based on frequency and last payment."""
        from datetime import date
        from dateutil.relativedelta import relativedelta

        if self.premium_frequency == 'SINGLE':
            return None  # Single premium contracts don't have recurring payments

        if self.contract_status != 'ACTIVE':
            return None  # Inactive contracts don't have premium due dates

        # Calculate based on inception date and frequency
        today = date.today()

        frequency_deltas = {
            'ANNUAL': relativedelta(years=1),
            'SEMI_ANNUAL': relativedelta(months=6),
            'QUARTERLY': relativedelta(months=3),
            'MONTHLY': relativedelta(months=1)
        }

        delta = frequency_deltas.get(self.premium_frequency)
        if not delta:
            return None

        # Start from inception date and find next due date after today
        next_due = self.inception_date
        while next_due <= today:
            next_due += delta

        return next_due

    class Meta:
        db_table = 'ifrs17_insurance_contract'
        indexes = [
            models.Index(fields=['inception_date', 'contract_status']),
            # models.Index(fields=['cohort_group', 'contract_status']),
            models.Index(fields=['maturity_date', 'contract_status'])
        ]

    def __str__(self):
        cohort_info = 'No Cohort'
        # if self.cohort_group:
        #     cohort_info = self.cohort_group.portfolio.name
        if self.product_type:
            cohort_info = f"{self.product_type.name}"
        return f"{self.contract_number} - {cohort_info}"

    def __repr__(self):
        return f"<InsuranceContract: {self.contract_number}>"
        

        
    def get_absolute_url(self):
        from django.urls import reverse
        return reverse('admin:insurance_contracts_insurancecontract_change', args=[str(self.id)])

    """
    Updated InsuranceContract.save() method with proper IFRS 17 cohort assignment
    Includes validation, error handling, and support for both annual and quarterly cohorts
    """

    def save(self, *args, **kwargs):
        """
        Override save method to automatically assign cohort group for insurance and reinsurance contracts.

        IFRS 17 Compliance:
        - IFRS 17.14: Assigns to portfolio based on product type
        - IFRS 17.22: Creates annual cohorts (contracts issued >1 year apart in different groups)
        - IFRS 17.16-17: Classifies by profitability at initial recognition

        For insurance contracts, automatically find or create cohort group based on:
        1. Portfolio (from product type)
        2. Issue year (from inception date)
        3. Issue quarter (optional, if using quarterly cohorts)
        4. Profitability assessment (calculated at inception)

        For reinsurance contracts, automatically find or create cohort group based on:
        1. Reinsurance portfolio (created from reinsurer and type)
        2. Issue year (from inception date)
        3. Profitability assessment (based on net cost ratio)
        """
        
        # Auto-generate contract number if not provided
        if not self.contract_number:
            self.contract_number = self._generate_contract_number()
            
            # Ensure uniqueness
            counter = 1
            original_number = self.contract_number
            while InsuranceContract.objects.filter(contract_number=self.contract_number).exists():
                self.contract_number = f"{original_number}-{counter:03d}"
                counter += 1

        # Handle reinsurance contracts
        if self.contract_type in ['REINSURANCE_HELD', 'REINSURANCE_ISSUED'] and not self.cohort_group_id:
            self._assign_reinsurance_cohort(*args, **kwargs)
            return

        # Handle direct insurance contracts
        if self.contract_type != 'DIRECT':
            super().save(*args, **kwargs)
            return

        # Skip auto-assignment if cohort already exists (manual assignment or update)
        if self.cohort_group_id:
            super().save(*args, **kwargs)
            return
        # Get the portfolio from product type
        portfolio = self.product_type.portfolio

        if not portfolio:
            logger.error(
                f"Product type {self.product_type.code} is not linked to any portfolio. "
                f"Cannot auto-assign cohort for contract {self.contract_number}"
            )
            raise ValidationError(
                f"Product type '{self.product_type.name}' must be linked to a portfolio "
                f"for automatic cohort assignment"
            )

        # Determine profitability group at initial recognition (IFRS 17.16)
        profitability_group = self._determine_profitability_group()

        # Extract cohort period identifiers
        issue_year = self.inception_date.year
        issue_quarter = None  # Set to self.inception_date.quarter if using quarterly cohorts

        # Determine measurement model (from product type or cohort-specific logic)
        measurement_model = self.product_type.measurement_model

        # Build cohort code and name
        if issue_quarter:
            # Quarterly cohort naming
            cohort_code = f"{portfolio.code}_{issue_year}_Q{issue_quarter}_{profitability_group}"
            cohort_name = (
                f"{portfolio.name} {issue_year} Q{issue_quarter} - "
                f"{profitability_group.replace('_', ' ').title()}"
            )
        else:
            # Annual cohort naming
            cohort_code = f"{portfolio.code}_{issue_year}_{profitability_group}"
            cohort_name = (
                f"{portfolio.name} {issue_year} - "
                f"{profitability_group.replace('_', ' ').title()}"
            )

        # Find or create cohort group (IFRS 17.22)
        try:
            cohort_defaults = {
                'code': cohort_code,
                'name': cohort_name,
                'measurement_model': measurement_model,
                'valuation_status': 'ACTIVE',
            }

            # Add audit fields if available
            if hasattr(self, 'created_by') and self.created_by:
                cohort_defaults['created_by'] = self.created_by
            if hasattr(self, 'updated_by') and self.updated_by:
                cohort_defaults['updated_by'] = self.updated_by

            # Define lookup fields based on quarterly vs annual cohorts
            lookup_fields = {
                'portfolio': portfolio,
                'issue_year': issue_year,
                'profitability_group': profitability_group,
            }

            if issue_quarter:
                lookup_fields['issue_quarter'] = issue_quarter

            cohort_group, created = CohortGroup.objects.get_or_create(
                **lookup_fields,
                defaults=cohort_defaults
            )

            # Assign cohort to this contract
            self.cohort_group = cohort_group

            # Log cohort assignment
            if created:
                logger.info(
                    f"Created new cohort group: {cohort_group.name} "
                    f"for contract {self.contract_number}"
                )
            else:
                logger.debug(
                    f"Assigned contract {self.contract_number} to existing "
                    f"cohort group: {cohort_group.name}"
                )

            # Validate cohort consistency before saving
            self._validate_cohort_assignment(cohort_group)

        except Exception as e:
            logger.error(
                f"Failed to assign cohort group for contract {self.contract_number}: {str(e)}"
            )
            raise ValidationError(
                f"Could not assign cohort group: {str(e)}"
            )

        # Save the contract with cohort assignment
        super().save(*args, **kwargs)

    def _validate_cohort_assignment(self, cohort_group):
        """
        Validate that the cohort assignment is consistent with IFRS 17 requirements

        Args:
            cohort_group: The CohortGroup being assigned to this contract

        Raises:
            ValidationError: If cohort assignment violates IFRS 17 rules
        """

        # IFRS 17.22: Contracts must be issued in the same year as cohort
        if cohort_group.issue_year != self.inception_date.year:
            raise ValidationError(
                f"IFRS 17.22 violation: Contract inception year ({self.inception_date.year}) "
                f"does not match cohort issue year ({cohort_group.issue_year})"
            )

        # Validate quarterly assignment if using quarterly cohorts
        if cohort_group.issue_quarter:
            contract_quarter = (self.inception_date.month - 1) // 3 + 1
            if cohort_group.issue_quarter != contract_quarter:
                raise ValidationError(
                    f"Contract inception quarter (Q{contract_quarter}) does not match "
                    f"cohort issue quarter (Q{cohort_group.issue_quarter})"
                )

        # Ensure portfolio consistency via product type
        if cohort_group.portfolio != self.product_type.portfolio:
            raise ValidationError(
                f"Cohort portfolio ({cohort_group.portfolio.name}) does not match "
                f"contract's product type portfolio ({self.product_type.portfolio.name})"
            )

        # Profitability group should match (but this is determined by algorithm, so just log warning)
        calculated_profitability = self._determine_profitability_group()
        if calculated_profitability != cohort_group.profitability_group:
            logger.warning(
                f"Contract {self.contract_number}: Calculated profitability "
                f"({calculated_profitability}) differs from assigned cohort "
                f"({cohort_group.profitability_group}). This may indicate pricing changes."
            )

    def _determine_profitability_group(self):
        """
        Determine profitability group based on contract characteristics at inception.

        IFRS 17.16-17 requires classification into:
        - ONEROUS: Contracts that are loss-making at initial recognition
        - NO_GAIN: Contracts with no significant possibility of becoming onerous
        - REMAINING: All other contracts

        Returns:
            str: One of 'ONEROUS', 'NO_GAIN', or 'REMAINING'
        """

        # Get measurement model from product type
        measurement_model = self.product_type.measurement_model

        # PAA profitability assessment (IFRS 17.53-59)
        if measurement_model == 'PAA':
            return self._assess_paa_profitability()

        # GMM/VFA profitability assessment (IFRS 17.32-46, B101-B118)
        elif measurement_model in ['GMM', 'VFA']:
            return self._assess_gmm_profitability()

        # Fallback if measurement model not set
        else:
            logger.warning(
                f"Contract {self.contract_number}: Measurement model not set, "
                f"defaulting to REMAINING profitability group"
            )
            return 'REMAINING'

    def _assess_paa_profitability(self):
        """
        Assess profitability for PAA contracts.

        PAA focuses on premium adequacy vs expected claims.
        Uses expected loss ratio from product type pricing.

        Returns:
            str: Profitability classification
        """

        # Use expected loss ratio from product pricing
        expected_loss_ratio = self.product_type.expected_loss_ratio

        # Add margin for acquisition costs and risk adjustment
        expense_ratio = self.product_type.expense_ratio or Decimal(0.15) # Typical 15% for acquisition and admin
        risk_margin = self.product_type.risk_adjustment_rate or Decimal(0.05)

        # Combined ratio = Loss Ratio + Expense Ratio + Risk Margin
        combined_ratio = expected_loss_ratio + expense_ratio + risk_margin

        # IFRS 17.47: Onerous if expected cash outflows exceed inflows
        if combined_ratio > Decimal('1.0'):
            logger.info(
                f"Contract {self.contract_number}: Classified as ONEROUS "
                f"(combined ratio: {combined_ratio:.2%})"
            )
            return 'ONEROUS'

        # High profitability - no significant possibility of becoming onerous
        elif combined_ratio < Decimal('0.70'):  # >30% profit margin
            return 'NO_GAIN'

        # Moderate profitability
        else:
            return 'REMAINING'

    def _assess_gmm_profitability(self):
        """
        Assess profitability for GMM/VFA contracts (long-term insurance).

        Uses premium to sum assured ratio as proxy for profitability,
        adjusted for risk factors.

        Returns:
            str: Profitability classification
        """

        # Validate required fields
        if not self.modal_premium or not self.sum_assured or self.sum_assured <= 0:
            logger.warning(
                f"Contract {self.contract_number}: Insufficient data for profitability "
                f"assessment (premium: {self.modal_premium}, sum assured: {self.sum_assured}). "
                f"Defaulting to REMAINING."
            )
            return 'REMAINING'

        # Calculate annual premium
        annual_premium = self.annual_premium

        # Calculate premium to sum assured ratio (pricing metric)
        try:
            premium_ratio = annual_premium / self.sum_assured

            # Cap ratio to prevent overflow
            if premium_ratio > Decimal('50'):
                premium_ratio = Decimal('50')
            elif premium_ratio < Decimal('0'):
                premium_ratio = Decimal('0')

        except (ZeroDivisionError, OverflowError, ValueError) as e:
            logger.error(
                f"Contract {self.contract_number}: Error calculating premium ratio: {e}"
            )
            return 'REMAINING'

        # Base profitability thresholds (actuarial rules of thumb)
        # These should be calibrated based on your company's experience

        # Very high premium ratio suggests inadequate pricing (onerous)
        if premium_ratio > Decimal('0.15'):  # 15% or more
            return 'ONEROUS'

        # Very low premium ratio suggests excellent pricing (no significant risk)
        elif premium_ratio < Decimal('0.02'):  # 2% or less
            return 'NO_GAIN'

        # Moderate premium ratio - assess risk factors
        else:
            risk_score = self._calculate_risk_score()

            # High risk factors may make moderate pricing onerous
            if risk_score >= Decimal('2.0'):
                return 'ONEROUS'
            # Low risk factors with moderate pricing is very safe
            elif risk_score <= Decimal('0.5'):
                return 'NO_GAIN'
            # Average risk profile
            else:
                return 'REMAINING'

    def _calculate_risk_score(self):
        """
        Calculate risk score based on contract characteristics.

        Higher scores indicate higher risk of contract becoming onerous.

        Returns:
            Decimal: Risk score (0 to 5+)
        """
        risk_score = Decimal('0.0')

        # Age-based risk
        if self.insured_age_at_entry:
            if self.insured_age_at_entry > 60:
                risk_score += Decimal('1.0')  # Higher mortality/morbidity risk
            elif self.insured_age_at_entry > 50:
                risk_score += Decimal('0.5')
            elif self.insured_age_at_entry < 25:
                risk_score += Decimal('0.3')  # Young age may have lifestyle risks

        # Smoking status risk
        if self.insured_smoking_status == 'SMOKER':
            risk_score += Decimal('1.0')

        # Gender-based risk (mortality differences)
        if self.insured_gender == 'MALE':
            risk_score += Decimal('0.2')  # Statistically higher mortality

        # Policy term risk
        policy_term = self.policy_term
        if policy_term > 30:
            risk_score += Decimal('0.5')  # Very long terms increase uncertainty
        elif policy_term > 20:
            risk_score += Decimal('0.3')

        # High sum assured (potential anti-selection)
        if self.sum_assured > Decimal('1000000'):
            risk_score += Decimal('0.5')
        elif self.sum_assured > Decimal('5000000'):
            risk_score += Decimal('1.0')

        # Premium frequency risk (higher lapse risk for frequent payments)
        if self.premium_frequency in ['MONTHLY', 'QUARTERLY']:
            risk_score += Decimal('0.3')

        return risk_score

    # Additional helper method for quarterly cohort support
    def _get_inception_quarter(self):
        """
        Get the quarter of the inception date (1-4).

        Returns:
            int: Quarter number (1, 2, 3, or 4)
        """
        return (self.inception_date.month - 1) // 3 + 1

    def _generate_contract_number(self):
        """
        Generate a unique contract number if not provided.
        
        Format: CON-YYYY-MMDD-XXXX
        Where:
        - CON: Contract prefix
        - YYYY: Current year
        - MMDD: Current month and day
        - XXXX: Random 4-character alphanumeric string
        
        Returns:
            str: Generated contract number
        """
        now = timezone.now()
        date_part = now.strftime("%Y-%m%d")
        random_part = str(uuid.uuid4()).replace('-', '').upper()[:4]
        return f"CON-{date_part}-{random_part}"


class ImportHistory(BaseAuditModel):
    """Track data import operations"""

    STATUS_CHOICES = [
        ('SUCCESS', 'Completed Successfully'),
        ('WARNING', 'Completed with Warnings'),
        ('FAILED', 'Failed'),
        ('IN_PROGRESS', 'In Progress'),
    ]

    RESOURCE_TYPE_CHOICES = [
        ('countries', 'Countries'),
        ('currencies', 'Currencies'),
        ('business_units', 'Business Units'),
        ('product_lines', 'Product Lines'),
        ('product_types', 'Product Types'),
        ('cohort_groups', 'Cohort Groups'),
        ('contracts', 'Insurance Contracts'),
        ('mortality', 'Mortality Tables'),
        ('lapse', 'Lapse Assumptions'),
        ('expense', 'Expense Assumptions'),
        ('discount', 'Discount Curves'),
        ('risk', 'Risk Adjustments'),
    ]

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
    error_details = models.JSONField(default=list, blank=True)

    # Execution time
    start_time = models.DateTimeField(auto_now_add=True)
    end_time = models.DateTimeField(null=True, blank=True)
    # duration_seconds = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        db_table = 'ifrs17_import_history'
        ordering = ['-start_time']
        verbose_name_plural = 'Import History'

    @property
    def duration_seconds(self):
        """Calculate duration between start_time and end_time"""
        if self.end_time and self.start_time:
            delta = self.end_time - self.start_time
            return delta.total_seconds()
        # elif self.duration_seconds:
        #     return self.duration_seconds
        return None

    def __str__(self):
        return f"{self.get_resource_type_display()} - {self.status} - {self.start_time.strftime('%Y-%m-%d %H:%M')}"


class ContractBoundary(BaseAuditModel):
    """
    IFRS 17.34 Contract Boundary Determination
    Defines the boundary of cash flows that are within the scope of the contract
    """
    contract = models.OneToOneField('InsuranceContract', on_delete=models.CASCADE, related_name='boundary')

    # Boundary dates
    boundary_start_date = models.DateField(help_text="Start date of contract boundary")
    boundary_end_date = models.DateField(help_text="End date of contract boundary")

    # Substantive rights assessment
    has_substantive_rights = models.BooleanField(
        default=False,
        help_text="Whether the insurer has substantive rights to reassess risks"
    )
    reassessment_frequency = models.CharField(
        max_length=20,
        choices=[
            ('NONE', 'No Reassessment Rights'),
            ('ANNUAL', 'Annual Reassessment'),
            ('CLAIM_EVENT', 'At Claim Event'),
            ('RENEWAL', 'At Renewal'),
            ('OTHER', 'Other')
        ],
        default='NONE'
    )

    # Cash flow inclusion criteria
    includes_premiums_after_boundary = models.BooleanField(default=False)
    includes_claims_after_boundary = models.BooleanField(default=False)

    # Boundary assessment details
    assessment_date = models.DateField(auto_now=True)
    assessment_reason = models.TextField(blank=True)

    class Meta:
        db_table = 'ifrs17_contract_boundary'
        verbose_name = 'Contract Boundary'
        verbose_name_plural = 'Contract Boundaries'

    def __str__(self):
        return f"Boundary for {self.contract.contract_number}"


class CoverageUnit(BaseAuditModel):
    """
    IFRS 17.44 Coverage Units for CSM Release
    Represents the quantity of coverage provided by the contract
    """
    contract = models.ForeignKey('InsuranceContract', on_delete=models.CASCADE, related_name='coverage_units')

    # Coverage period
    period_start_date = models.DateField()
    period_end_date = models.DateField()

    # Coverage metrics
    coverage_units_current = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        help_text="Coverage units for current period"
    )
    coverage_units_remaining = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        help_text="Total remaining coverage units"
    )

    # Coverage basis
    coverage_basis = models.CharField(
        max_length=20,
        choices=[
            ('SUM_ASSURED', 'Sum Assured'),
            ('PREMIUM', 'Premium'),
            ('TIME', 'Time-based'),
            ('CLAIMS', 'Expected Claims'),
            ('BENEFITS', 'Expected Benefits'),
            ('OTHER', 'Other')
        ],
        default='SUM_ASSURED'
    )

    # Release pattern
    release_pattern = models.CharField(
        max_length=20,
        choices=[
            ('STRAIGHT_LINE', 'Straight Line'),
            ('CLAIMS_PATTERN', 'Claims Pattern'),
            ('PREMIUM_PATTERN', 'Premium Pattern'),
            ('CUSTOM', 'Custom Pattern')
        ],
        default='STRAIGHT_LINE'
    )

    class Meta:
        db_table = 'ifrs17_coverage_unit'
        unique_together = [['contract', 'period_start_date']]
        ordering = ['contract', 'period_start_date']

    def __str__(self):
        return f"Coverage Units for {self.contract.contract_number} - {self.period_start_date}"


class LiabilityComponent(BaseAuditModel):
    """
    IFRS 17 Liability Components
    Tracks the different components of insurance contract liabilities
    """
    contract = models.ForeignKey('InsuranceContract', on_delete=models.CASCADE, related_name='liability_components')
    valuation_date = models.DateField(db_index=True)

    # Liability for Remaining Coverage (LRC)
    lrc_excluding_loss_component = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0,
        help_text="LRC excluding loss component"
    )
    loss_component = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0,
        help_text="Loss component for onerous contracts"
    )

    # Contractual Service Margin (CSM)
    opening_csm = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    csm_interest_accretion = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    csm_service_released = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    csm_experience_adjustments = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    csm_assumption_changes = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    closing_csm = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # Risk Adjustment
    risk_adjustment = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0,
        help_text="Risk adjustment for non-financial risk"
    )

    # Liability for Incurred Claims (LIC)
    lic_claims_outstanding = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    lic_claims_handling_costs = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # Present value components
    pv_future_premiums = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    pv_future_benefits = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    pv_future_expenses = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    pv_future_commissions = models.DecimalField(max_digits=20, decimal_places=2, default=0)

    # Discount rates
    discount_rate_liability = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        help_text="Discount rate for liability measurement"
    )
    discount_rate_csm = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        help_text="Discount rate for CSM accretion"
    )

    @property
    def total_lrc(self):
        """Total Liability for Remaining Coverage"""
        return self.lrc_excluding_loss_component + self.loss_component

    @property
    def total_lic(self):
        """Total Liability for Incurred Claims"""
        return self.lic_claims_outstanding + self.lic_claims_handling_costs

    @property
    def total_liability(self):
        """Total contract liability"""
        return self.total_lrc + self.total_lic

    @property
    def fulfillment_cash_flows(self):
        """Fulfillment cash flows (PV + Risk Adjustment)"""
        return (self.pv_future_benefits + self.pv_future_expenses +
                self.pv_future_commissions - self.pv_future_premiums +
                self.risk_adjustment)

    class Meta:
        db_table = 'ifrs17_liability_component'
        unique_together = [['contract', 'valuation_date']]
        ordering = ['contract', '-valuation_date']

    def __str__(self):
        return f"Liability for {self.contract.contract_number} - {self.valuation_date}"


class ContractModification(BaseAuditModel):
    """
    IFRS 17.72-77 Contract Modifications
    Tracks changes to insurance contracts and their accounting treatment
    """
    contract = models.ForeignKey('InsuranceContract', on_delete=models.CASCADE, related_name='modifications')

    # Modification details
    modification_date = models.DateField(db_index=True)
    modification_type = models.CharField(
        max_length=30,
        choices=[
            ('SCOPE_CHANGE', 'Change in Scope'),
            ('PRICE_CHANGE', 'Change in Price'),
            ('TERM_EXTENSION', 'Term Extension'),
            ('TERM_REDUCTION', 'Term Reduction'),
            ('BENEFIT_CHANGE', 'Benefit Change'),
            ('PREMIUM_CHANGE', 'Premium Change'),
            ('RIDER_ADDITION', 'Rider Addition'),
            ('RIDER_REMOVAL', 'Rider Removal'),
            ('OTHER', 'Other Modification')
        ]
    )

    # Modification assessment
    is_substantive = models.BooleanField(
        help_text="Whether the modification is substantive per IFRS 17.72"
    )

    # Accounting treatment
    accounting_treatment = models.CharField(
        max_length=30,
        choices=[
            ('DERECOGNITION', 'Derecognition and New Contract'),
            ('MODIFICATION', 'Modification Accounting'),
            ('PROSPECTIVE', 'Prospective Adjustment')
        ]
    )

    # Financial impact
    csm_adjustment = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0,
        help_text="Adjustment to CSM"
    )
    loss_component_adjustment = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0,
        help_text="Adjustment to loss component"
    )

    # Original vs Modified terms
    original_terms = models.JSONField(
        default=dict,
        help_text="Original contract terms before modification"
    )
    modified_terms = models.JSONField(
        default=dict,
        help_text="Modified contract terms"
    )

    # Modification reason and description
    modification_reason = models.TextField()
    modification_description = models.TextField(blank=True)

    # Approval and documentation
    approved_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='approved_modifications'
    )
    approval_date = models.DateTimeField()
    supporting_documentation = models.TextField(blank=True)

    class Meta:
        db_table = 'ifrs17_contract_modification'
        ordering = ['contract', '-modification_date']

    def __str__(self):
        return f"Modification of {self.contract.contract_number} - {self.modification_date}"


class InvestmentComponent(BaseAuditModel):
    """
    IFRS 17.11-13 Investment Components
    Tracks investment components within insurance contracts
    """
    contract = models.ForeignKey('InsuranceContract', on_delete=models.CASCADE, related_name='investment_components')

    # Component identification
    component_type = models.CharField(
        max_length=20,
        choices=[
            ('DISTINCT', 'Distinct Investment Component'),
            ('NON_DISTINCT', 'Non-Distinct Investment Component'),
            ('EMBEDDED_DERIVATIVE', 'Embedded Derivative')
        ]
    )

    # Component details
    component_name = models.CharField(max_length=100)
    component_description = models.TextField(blank=True)

    # Financial details
    initial_amount = models.DecimalField(max_digits=15, decimal_places=2)
    current_value = models.DecimalField(max_digits=15, decimal_places=2, default=0)

    # Accounting treatment
    is_separated = models.BooleanField(
        default=False,
        help_text="Whether component is separated from insurance contract"
    )
    accounting_standard = models.CharField(
        max_length=10,
        choices=[
            ('IFRS17', 'IFRS 17'),
            ('IFRS9', 'IFRS 9'),
            ('IFRS15', 'IFRS 15')
        ],
        default='IFRS17'
    )

    # Valuation details
    valuation_method = models.CharField(
        max_length=20,
        choices=[
            ('FAIR_VALUE', 'Fair Value'),
            ('AMORTIZED_COST', 'Amortized Cost'),
            ('UNIT_LINKED', 'Unit-Linked'),
            ('OTHER', 'Other')
        ]
    )

    class Meta:
        db_table = 'ifrs17_investment_component'
        ordering = ['contract', 'component_name']

    def __str__(self):
        return f"{self.component_name} - {self.contract.contract_number}"


class DiscretionaryParticipationFeature(BaseAuditModel):
    """
    IFRS 17.B101-B118 Discretionary Participation Features
    For contracts with Variable Fee Approach (VFA) eligibility
    """
    contract = models.OneToOneField(
        'InsuranceContract',
        on_delete=models.CASCADE,
        related_name='discretionary_participation'
    )

    # VFA eligibility
    has_direct_participation = models.BooleanField(
        default=False,
        help_text="Contract has direct participation features per IFRS 17.B101"
    )

    # Participation details
    participation_rate = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        help_text="Participation rate (e.g., 0.8000 for 80%)"
    )

    # Underlying items
    underlying_items = models.JSONField(
        default=list,
        help_text="List of underlying items for participation"
    )

    # Variable fee calculation
    variable_fee_basis = models.CharField(
        max_length=20,
        choices=[
            ('FAIR_VALUE', 'Fair Value of Underlying Items'),
            ('RETURNS', 'Returns on Underlying Items'),
            ('CASH_FLOWS', 'Cash Flows from Underlying Items'),
            ('OTHER', 'Other Basis')
        ]
    )

    # Minimum guarantees
    has_minimum_guarantee = models.BooleanField(default=False)
    minimum_guarantee_rate = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        null=True,
        blank=True
    )

    class Meta:
        db_table = 'ifrs17_discretionary_participation'
        verbose_name = 'Discretionary Participation Feature'
        verbose_name_plural = 'Discretionary Participation Features'

    def __str__(self):
        return f"DPF for {self.contract.contract_number}"

class Claim(BaseAuditModel):
    """
    Individual insurance claims tracking
    """
    CLAIM_STATUS_CHOICES = [
        ('REPORTED', 'Reported'),
        ('INVESTIGATING', 'Under Investigation'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ('SETTLED', 'Settled'),
        ('CLOSED', 'Closed'),
    ]

    RECOVERY_STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('SUBMITTED', 'Submitted to Reinsurer'),
        ('APPROVED', 'Approved by Reinsurer'),
        ('RECEIVED', 'Recovery Received'),
        ('REJECTED', 'Rejected by Reinsurer'),
        ('NOT_APPLICABLE', 'Not Applicable'),
    ]

    claim_id = models.CharField(max_length=50, unique=True, db_index=True)
    contract = models.ForeignKey(
        InsuranceContract,
        on_delete=models.PROTECT,
        related_name='claims'
    )

    # Claim details
    claim_date = models.DateField(help_text="Date when the claim event occurred")
    reported_date = models.DateField(help_text="Date when the claim was reported")
    settled_date = models.DateField(null=True, blank=True, help_text="Date when the claim was settled")

    # Financial details
    claim_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Initial claimed amount"
    )
    settled_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Final settled amount"
    )

    # Reinsurer recovery details
    reinsurer_recovery_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Amount recovered from reinsurer"
    )
    reinsurer_recovery_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date when reinsurer recovery was received"
    )


    # Essential processing details
    assessor_notes = models.TextField(blank=True, null=True, help_text="Assessor's notes and comments")

    class Meta:
        db_table = 'insurance_claim'
        ordering = ['-claim_date', '-reported_date']
        indexes = [
            models.Index(fields=['reported_date', 'settled_date']),
        ]

    def __str__(self):
        return f"{self.claim_id} - {self.contract.contract_number}"

    @property
    def claim_status(self):
        """Determine claim status based on dates and amounts"""
        if self.settled_date and self.settled_amount:
            return 'SETTLED'
        elif self.settled_amount and not self.settled_date:
            return 'APPROVED'
        elif self.claim_amount:
            return 'INVESTIGATING'
        else:
            return 'REPORTED'

    @property
    def claim_status_display(self):
        """Get display value for claim status"""
        status_dict = dict(self.CLAIM_STATUS_CHOICES)
        return status_dict.get(self.claim_status, 'Unknown')

    @property
    def is_settled(self):
        """Check if claim is settled"""
        return self.claim_status == 'SETTLED'

    @property
    def days_to_settle(self):
        """Calculate days from report to settlement"""
        if self.settled_date and self.reported_date:
            return (self.settled_date - self.reported_date).days
        return None

    @property
    def net_claim_amount(self):
        """Calculate net claim amount after reinsurer recovery"""
        if self.settled_amount and self.reinsurer_recovery_amount:
            return self.settled_amount - self.reinsurer_recovery_amount
        elif self.settled_amount:
            return self.settled_amount
        return None

    @property
    def recovery_ratio(self):
        """Calculate recovery ratio (recovered/settled)"""
        if self.reinsurer_recovery_amount and self.settled_amount:
            return float(self.reinsurer_recovery_amount / self.settled_amount)
        return None

    @property
    def reinsurer_recovery_status(self):
        """Determine reinsurer recovery status based on amounts and dates"""
        # Check if recovery is applicable (has recovery amount or is settled with potential recovery)
        if not self.reinsurer_recovery_amount and not self.settled_amount:
            return 'NOT_APPLICABLE'
        
        # If there's a recovery amount and recovery date, it's received
        if self.reinsurer_recovery_amount and self.reinsurer_recovery_date:
            return 'RECEIVED'
        
        # If there's a recovery amount but no recovery date, it's approved but not received
        if self.reinsurer_recovery_amount and not self.reinsurer_recovery_date:
            return 'APPROVED'
        
        # If claim is settled but no recovery amount, check if recovery is expected
        if self.settled_amount and not self.reinsurer_recovery_amount:
            # If claim is settled recently (within reasonable time), recovery might be pending
            if self.settled_date:
                from django.utils import timezone
                days_since_settlement = (timezone.now().date() - self.settled_date).days
                if days_since_settlement <= 90:  # Within 90 days of settlement
                    return 'PENDING'
                else:
                    return 'NOT_APPLICABLE'  # Too old, likely no recovery expected
        
        # Default case - if there's potential for recovery but no clear status
        return 'PENDING'

    @property
    def reinsurer_recovery_status_display(self):
        """Get display value for reinsurer recovery status"""
        status_dict = dict(self.RECOVERY_STATUS_CHOICES)
        return status_dict.get(self.reinsurer_recovery_status, 'Unknown')

    def save(self, *args, **kwargs):
        """
        Override save method to auto-generate claim_id if not provided.
        """
        # Auto-generate claim ID if not provided
        if not self.claim_id:
            self.claim_id = self._generate_claim_id()
            
            # Ensure uniqueness
            counter = 1
            original_id = self.claim_id
            while Claim.objects.filter(claim_id=self.claim_id).exists():
                self.claim_id = f"{original_id}-{counter:03d}"
                counter += 1
        
        super().save(*args, **kwargs)

    def _generate_claim_id(self):
        """
        Generate a unique claim ID if not provided.
        
        Format: CLM-YYYY-MMDD-XXXX
        Where:
        - CLM: Claim prefix
        - YYYY: Current year
        - MMDD: Current month and day
        - XXXX: Random 4-character alphanumeric string
        
        Returns:
            str: Generated claim ID
        """
        now = timezone.now()
        date_part = now.strftime("%Y-%m%d")
        random_part = str(uuid.uuid4()).replace('-', '').upper()[:4]
        return f"CLM-{date_part}-{random_part}"

    def validate_claim_data_consistency(self):
        """
        Validate claim data consistency for IFRS 17 compliance.
        
        Returns:
            dict: Validation results with errors and warnings
        """
        errors = []
        warnings = []
        
        # Date consistency checks
        if self.claim_date and self.reported_date:
            if self.claim_date > self.reported_date:
                errors.append({
                    'field': 'claim_date',
                    'code': 'CLAIM_DATE_AFTER_REPORTED',
                    'message': 'Claim date cannot be after reported date',
                    'current_value': str(self.claim_date),
                    'expected_value': f'Date on or before {self.reported_date}'
                })
        
        if self.settled_date:
            if self.claim_date and self.settled_date < self.claim_date:
                errors.append({
                    'field': 'settled_date',
                    'code': 'SETTLED_DATE_BEFORE_CLAIM',
                    'message': 'Settled date cannot be before claim date',
                    'current_value': str(self.settled_date),
                    'expected_value': f'Date on or after {self.claim_date}'
                })
            
            if self.reported_date and self.settled_date < self.reported_date:
                errors.append({
                    'field': 'settled_date',
                    'code': 'SETTLED_DATE_BEFORE_REPORTED',
                    'message': 'Settled date cannot be before reported date',
                    'current_value': str(self.settled_date),
                    'expected_value': f'Date on or after {self.reported_date}'
                })
        
        # Amount consistency checks
        if self.claim_amount and self.claim_amount <= 0:
            errors.append({
                'field': 'claim_amount',
                'code': 'INVALID_CLAIM_AMOUNT',
                'message': 'Claim amount must be positive',
                'current_value': str(self.claim_amount),
                'expected_value': 'Positive decimal value'
            })
        
        if self.settled_amount:
            if self.settled_amount < 0:
                errors.append({
                    'field': 'settled_amount',
                    'code': 'NEGATIVE_SETTLED_AMOUNT',
                    'message': 'Settled amount cannot be negative',
                    'current_value': str(self.settled_amount),
                    'expected_value': 'Non-negative decimal value'
                })
            
            # Warning if settled amount significantly differs from claim amount
            if self.claim_amount and abs(self.settled_amount - self.claim_amount) > (self.claim_amount * Decimal('0.5')):
                warnings.append({
                    'field': 'settled_amount',
                    'code': 'LARGE_SETTLEMENT_VARIANCE',
                    'message': 'Settled amount differs significantly from claimed amount',
                    'current_value': str(self.settled_amount),
                    'expected_value': f'Amount close to {self.claim_amount}'
                })
        
        # Reinsurance recovery validation
        if self.reinsurer_recovery_amount:
            if self.reinsurer_recovery_amount < 0:
                errors.append({
                    'field': 'reinsurer_recovery_amount',
                    'code': 'NEGATIVE_RECOVERY_AMOUNT',
                    'message': 'Reinsurer recovery amount cannot be negative',
                    'current_value': str(self.reinsurer_recovery_amount),
                    'expected_value': 'Non-negative decimal value'
                })
            
            # Check if recovery exceeds settled amount
            if self.settled_amount and self.reinsurer_recovery_amount > self.settled_amount:
                errors.append({
                    'field': 'reinsurer_recovery_amount',
                    'code': 'RECOVERY_EXCEEDS_SETTLEMENT',
                    'message': 'Reinsurer recovery cannot exceed settled amount',
                    'current_value': str(self.reinsurer_recovery_amount),
                    'expected_value': f'Amount not exceeding {self.settled_amount}'
                })
            
            # Recovery date validation
            if self.reinsurer_recovery_date:
                if self.settled_date and self.reinsurer_recovery_date < self.settled_date:
                    warnings.append({
                        'field': 'reinsurer_recovery_date',
                        'code': 'RECOVERY_BEFORE_SETTLEMENT',
                        'message': 'Reinsurer recovery date is before settlement date',
                        'current_value': str(self.reinsurer_recovery_date),
                        'expected_value': f'Date on or after {self.settled_date}'
                    })
        
        # Contract relationship validation
        if self.contract:
            # Check if claim date is within contract coverage period
            if self.claim_date:
                if self.contract.inception_date and self.claim_date < self.contract.inception_date:
                    errors.append({
                        'field': 'claim_date',
                        'code': 'CLAIM_BEFORE_INCEPTION',
                        'message': 'Claim date is before contract inception date',
                        'current_value': str(self.claim_date),
                        'expected_value': f'Date on or after {self.contract.inception_date}'
                    })
                
                if self.contract.maturity_date and self.claim_date > self.contract.maturity_date:
                    warnings.append({
                        'field': 'claim_date',
                        'code': 'CLAIM_AFTER_MATURITY',
                        'message': 'Claim date is after contract maturity date',
                        'current_value': str(self.claim_date),
                        'expected_value': f'Date on or before {self.contract.maturity_date}'
                    })
            
            # Check if claim amount is reasonable relative to sum assured
            if self.claim_amount and self.contract.sum_assured:
                if self.claim_amount > self.contract.sum_assured:
                    warnings.append({
                        'field': 'claim_amount',
                        'code': 'CLAIM_EXCEEDS_SUM_ASSURED',
                        'message': 'Claim amount exceeds contract sum assured',
                        'current_value': str(self.claim_amount),
                        'expected_value': f'Amount not exceeding {self.contract.sum_assured}'
                    })
        
        return {
            'is_valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings,
            'total_issues': len(errors) + len(warnings)
        }

    def validate_ifrs17_compliance(self):
        """
        Validate IFRS 17 specific requirements for claims.
        
        Returns:
            dict: Validation results with compliance status
        """
        errors = []
        warnings = []
        
        # IFRS 17 requires proper documentation and timing
        if not self.assessor_notes or len(self.assessor_notes.strip()) < 10:
            warnings.append({
                'field': 'assessor_notes',
                'code': 'INSUFFICIENT_DOCUMENTATION',
                'message': 'Insufficient claim documentation for IFRS 17 compliance',
                'current_value': self.assessor_notes or 'None',
                'expected_value': 'Detailed assessor notes (minimum 10 characters)'
            })
        
        # Timely reporting requirements
        if self.claim_date and self.reported_date:
            days_to_report = (self.reported_date - self.claim_date).days
            if days_to_report > 30:  # Assuming 30-day reporting requirement
                warnings.append({
                    'field': 'reported_date',
                    'code': 'LATE_CLAIM_REPORTING',
                    'message': 'Claim reported more than 30 days after occurrence',
                    'current_value': f'{days_to_report} days',
                    'expected_value': 'Within 30 days of claim date'
                })
        
        # Settlement timing for liability adequacy
        if self.is_settled and self.days_to_settle and self.days_to_settle > 365:
            warnings.append({
                'field': 'settled_date',
                'code': 'LONG_SETTLEMENT_PERIOD',
                'message': 'Claim took more than 1 year to settle',
                'current_value': f'{self.days_to_settle} days',
                'expected_value': 'Settlement within reasonable timeframe'
            })
        
        # Reinsurance recovery compliance
        if self.contract and self.contract.is_reinsurance_contract:
            if not self.reinsurer_recovery_amount and self.settled_amount:
                warnings.append({
                    'field': 'reinsurer_recovery_amount',
                    'code': 'MISSING_REINSURANCE_RECOVERY',
                    'message': 'Reinsurance contract claim missing recovery amount',
                    'current_value': 'None',
                    'expected_value': 'Recovery amount for reinsurance claims'
                })
        
        # Measurement model specific validations
        if self.contract and hasattr(self.contract, 'cohort_group') and self.contract.cohort_group:
            measurement_model = self.contract.cohort_group.measurement_model
            
            if measurement_model == 'PAA':
                # PAA specific claim validations
                if self.claim_amount and self.contract.modal_premium:
                    claim_to_premium_ratio = self.claim_amount / self.contract.modal_premium
                    if claim_to_premium_ratio > 10:  # Unusually high claim ratio
                        warnings.append({
                            'field': 'claim_amount',
                            'code': 'HIGH_PAA_CLAIM_RATIO',
                            'message': 'Claim amount is unusually high relative to premium for PAA contract',
                            'current_value': f'Ratio: {claim_to_premium_ratio:.2f}',
                            'expected_value': 'Reasonable claim-to-premium ratio'
                        })
            
            elif measurement_model in ['GMM', 'VFA']:
                # GMM/VFA specific validations
                if not self.settled_date and self.claim_date:
                    days_outstanding = (timezone.now().date() - self.claim_date).days
                    if days_outstanding > 180:  # Long outstanding claims affect liability calculations
                        warnings.append({
                            'field': 'settled_date',
                            'code': 'LONG_OUTSTANDING_CLAIM',
                            'message': 'Long outstanding claim affects GMM/VFA liability calculations',
                            'current_value': f'{days_outstanding} days outstanding',
                            'expected_value': 'Timely settlement or regular review'
                        })
        
        return {
            'is_compliant': len(errors) == 0,
            'errors': errors,
            'warnings': warnings,
            'total_issues': len(errors) + len(warnings)
        }


class ClaimPayment(BaseAuditModel):
    """
    Individual claim payment records
    """
    PAYMENT_METHOD_CHOICES = [
        ('BANK_TRANSFER', 'Bank Transfer'),
        ('CHEQUE', 'Cheque'),
        ('CASH', 'Cash'),
        ('ELECTRONIC', 'Electronic Payment'),
        ('OTHER', 'Other'),
    ]

    claim = models.ForeignKey(
        Claim,
        on_delete=models.CASCADE,
        related_name='payments'
    )

    payment_date = models.DateField(null=True, blank=True)
    payment_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))]
    )
    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default='BANK_TRANSFER',
        null=True,
        blank=True
    )
    reference_number = models.CharField(
        max_length=100,
        blank=True,
        help_text="Payment reference or transaction number"
    )

    # Additional payment details
    payee_name = models.CharField(
        max_length=200,
        help_text="Name of the payment recipient"
    )
    bank_details = models.TextField(
        blank=True,
        help_text="Bank account details for payment"
    )
    payment_notes = models.TextField(
        blank=True,
        help_text="Additional notes about the payment"
    )

    class Meta:
        db_table = 'claim_payment'
        ordering = ['-payment_date']
        indexes = [
            models.Index(fields=['payment_date', 'claim']),
            models.Index(fields=['payment_method', 'payment_date']),
        ]

    def __str__(self):
        return f"Payment {self.reference_number} - {self.claim.claim_id} ({self.payment_amount})"

    def validate_payment_data_consistency(self):
        """
        Validate premium payment data consistency
        """
        errors = []
        warnings = []
        
        # Date consistency checks
        if self.payment_date and self.due_date:
            if self.payment_date < self.due_date:
                warnings.append("Payment made before due date")
        
        # Amount consistency checks
        if self.premium_amount and self.premium_amount <= 0:
            errors.append("Premium amount must be positive")
            
        if self.payment_amount and self.payment_amount < 0:
            errors.append("Payment amount cannot be negative")
            
        if self.late_fees < 0:
            errors.append("Late fees cannot be negative")
            
        # Payment status consistency
        if self.payment_status == 'PAID':
            if not self.payment_date:
                errors.append("Payment date required for paid status")
            if not self.payment_amount:
                errors.append("Payment amount required for paid status")
            elif self.payment_amount < self.premium_amount:
                warnings.append("Payment amount less than premium amount for paid status")
                
        if self.payment_status == 'PARTIAL':
            if not self.payment_amount:
                errors.append("Payment amount required for partial payment status")
            elif self.payment_amount >= self.premium_amount:
                warnings.append("Payment amount equals or exceeds premium for partial status")
                
        if self.payment_status == 'OVERDUE':
            from django.utils import timezone
            today = timezone.now().date()
            if self.due_date >= today:
                warnings.append("Payment marked overdue but due date not passed")
                
        # Payment method consistency
        if self.payment_status in ['PAID', 'PARTIAL'] and not self.payment_method:
            warnings.append("Payment method should be specified for paid/partial payments")
            
        # Contract relationship validation
        if self.contract:
            # Check if payment is within contract period
            if self.due_date < self.contract.inception_date:
                errors.append("Payment due date before contract inception")
            if self.contract.maturity_date and self.due_date > self.contract.maturity_date:
                errors.append("Payment due date after contract maturity")
                
            # Check currency consistency
            if self.contract.currency != self.contract.product_type.currency:
                warnings.append("Contract currency mismatch with product type")
                
        return {
            'is_valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings
        }
    
    def validate_ifrs17_compliance(self):
        """
        Validate IFRS 17 compliance for premium payments
        """
        errors = []
        warnings = []
        
        # Premium recognition timing (IFRS 17.38)
        if self.contract and self.contract.measurement_model:
            if self.contract.measurement_model == 'PAA':
                # For PAA, premiums should be recognized over coverage period
                if self.payment_status == 'PAID' and not self.payment_date:
                    errors.append("PAA requires accurate payment dates for premium recognition")
                    
            elif self.contract.measurement_model in ['GMM', 'VFA']:
                # For GMM/VFA, more detailed tracking required
                if not self.reference_number:
                    warnings.append("Reference number recommended for GMM/VFA premium tracking")
                    
        # Grace period compliance
        if self.is_overdue and self.days_overdue > self.grace_period_days:
            warnings.append(f"Payment overdue beyond grace period ({self.grace_period_days} days)")
            
        # Late fee calculation compliance
        if self.late_fees > 0:
            if not self.is_overdue:
                errors.append("Late fees applied but payment not overdue")
            if self.payment_status == 'PAID' and self.late_fees > 0:
                # Check if late fees are reasonable (e.g., not more than 10% of premium)
                if self.premium_amount and self.late_fees > (self.premium_amount * Decimal('0.10')):
                    warnings.append("Late fees exceed 10% of premium amount")
                    
        # Documentation requirements
        if self.payment_status in ['PAID', 'PARTIAL'] and not self.reference_number:
            warnings.append("Payment reference number recommended for audit trail")
            
        # Measurement model specific validations
        if self.contract and hasattr(self.contract, 'product_type'):
            product_type = self.contract.product_type
            
            # PAA specific checks
            if product_type.measurement_model == 'PAA':
                # Check premium frequency alignment
                if product_type.premium_pattern == 'UPFRONT' and self.due_date != self.contract.inception_date:
                    warnings.append("Upfront premium should be due at inception date")
                    
            # VFA specific checks
            elif product_type.measurement_model == 'VFA':
                if product_type.has_discretionary_participation:
                    if not self.payment_notes:
                        warnings.append("VFA with discretionary participation should document premium details")
                        
        return {
            'is_valid': len(errors) == 0,
            'errors': errors,
            'warnings': warnings
        }

    def save(self, *args, **kwargs):
        """
        Override save method to auto-generate reference_number if not provided.
        """
        # Auto-generate reference number if not provided
        if not self.reference_number:
            self.reference_number = self._generate_reference_number()
            
            # Ensure uniqueness
            counter = 1
            original_ref = self.reference_number
            while ClaimPayment.objects.filter(reference_number=self.reference_number).exists():
                self.reference_number = f"{original_ref}-{counter:03d}"
                counter += 1
        
        super().save(*args, **kwargs)

    def _generate_reference_number(self):
        """
        Generate a unique reference number if not provided.
        
        Format: CPM-YYYY-MMDD-XXXX
        Where:
        - CPM: Claim Payment prefix
        - YYYY: Current year
        - MMDD: Current month and day
        - XXXX: Random 4-character alphanumeric string
        
        Returns:
            str: Generated reference number
        """
        now = timezone.now()
        date_part = now.strftime("%Y-%m%d")
        random_part = str(uuid.uuid4()).replace('-', '').upper()[:4]
        return f"CPM-{date_part}-{random_part}"


class PremiumPayment(BaseAuditModel):
    """
    Premium payment history tracking
    """
    PAYMENT_STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('PAID', 'Paid'),
        ('OVERDUE', 'Overdue'),
        ('PARTIAL', 'Partially Paid'),
        ('WAIVED', 'Waived'),
    ]

    PAYMENT_METHOD_CHOICES = [
        ('BANK_TRANSFER', 'Bank Transfer'),
        ('DIRECT_DEBIT', 'Direct Debit'),
        ('CHEQUE', 'Cheque'),
        ('CASH', 'Cash'),
        ('CREDIT_CARD', 'Credit Card'),
        ('ELECTRONIC', 'Electronic Payment'),
        ('OTHER', 'Other'),
    ]

    contract = models.ForeignKey(
        InsuranceContract,
        on_delete=models.CASCADE,
        related_name='premium_payments'
    )

    # Payment timing
    due_date = models.DateField(help_text="Date when premium payment is due")
    payment_date = models.DateField(
        null=True,
        blank=True,
        help_text="Actual payment date"
    )

    # Financial details
    premium_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Premium amount due"
    )
    payment_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Actual amount paid"
    )
    late_fees = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text="Late payment fees"
    )

    # Payment details
    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        null=True,
        blank=True
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default='PENDING',
        db_index=True
    )
    reference_number = models.CharField(
        max_length=100,
        blank=True,
        help_text="Payment reference or transaction number"
    )

    # Additional information
    payment_notes = models.TextField(
        blank=True,
        help_text="Additional notes about the payment"
    )
    grace_period_days = models.PositiveSmallIntegerField(
        default=30,
        help_text="Grace period in days for late payment"
    )

    class Meta:
        db_table = 'premium_payment'
        ordering = ['-due_date', '-payment_date']
        indexes = [
            models.Index(fields=['payment_status', 'due_date']),
            models.Index(fields=['contract', 'due_date']),
            models.Index(fields=['payment_date', 'payment_status']),
        ]

    def __str__(self):
        return f"{self.contract.contract_number} - {self.due_date} ({self.payment_status})"

    @property
    def is_overdue(self):
        """Check if payment is overdue"""
        from django.utils import timezone
        today = timezone.now().date()
        return (self.payment_status in ['PENDING', 'PARTIAL'] and
                self.due_date < today)

    @property
    def days_overdue(self):
        """Calculate days overdue"""
        from django.utils import timezone
        today = timezone.now().date()
        if self.is_overdue:
            return (today - self.due_date).days
        return 0

    @property
    def total_amount_due(self):
        """Calculate total amount due including late fees"""
        return self.premium_amount + self.late_fees

    @property
    def outstanding_amount(self):
        """Calculate outstanding amount"""
        paid = self.payment_amount or Decimal('0.00')
        return self.total_amount_due - paid

    def save(self, *args, **kwargs):
        """
        Override save method to auto-generate reference_number if not provided.
        """
        # Auto-generate reference number if not provided
        if not self.reference_number:
            self.reference_number = self._generate_reference_number()
            
            # Ensure uniqueness
            counter = 1
            original_ref = self.reference_number
            while PremiumPayment.objects.filter(reference_number=self.reference_number).exists():
                self.reference_number = f"{original_ref}-{counter:03d}"
                counter += 1
        
        super().save(*args, **kwargs)

    def _generate_reference_number(self):
        """
        Generate a unique reference number if not provided.
        
        Format: PPM-YYYY-MMDD-XXXX
        Where:
        - PPM: Premium Payment prefix
        - YYYY: Current year
        - MMDD: Current month and day
        - XXXX: Random 4-character alphanumeric string
        
        Returns:
            str: Generated reference number
        """
        now = timezone.now()
        date_part = now.strftime("%Y-%m%d")
        random_part = str(uuid.uuid4()).replace('-', '').upper()[:4]
        return f"PPM-{date_part}-{random_part}"


class Commission(BaseAuditModel):
    """
    Commission tracking for insurance contracts
    Supports both agent commission paid and reinsurance commission received
    """
    COMMISSION_TYPE_CHOICES = [
        ('AGENT_PAID', 'Agent Commission Paid'),
        ('BROKER_PAID', 'Broker Commission Paid'),
        ('REINSURANCE_RECEIVED', 'Reinsurance Commission Received'),
        ('OVERRIDE', 'Override Commission'),
        ('BONUS', 'Bonus Commission'),
    ]
    
    PAYMENT_STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('PAID', 'Paid'),
        ('OVERDUE', 'Overdue'),
        ('PARTIAL', 'Partially Paid'),
        ('WAIVED', 'Waived'),
    ]
    
    contract = models.ForeignKey(
        InsuranceContract,
        on_delete=models.CASCADE,
        related_name='commissions'
    )
    
    # Commission details
    commission_type = models.CharField(
        max_length=25,
        choices=COMMISSION_TYPE_CHOICES,
        db_index=True
    )
    
    # Financial details
    base_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        help_text="Base amount for commission calculation (usually premium)"
    )
    commission_rate = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        validators=[MinValueValidator(Decimal('0.0000')), MaxValueValidator(Decimal('1.0000'))],
        help_text="Commission rate as decimal (e.g., 0.15 for 15%)"
    )
    commission_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        help_text="Calculated commission amount"
    )
    paid_amount = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Actual amount paid"
    )
    
    # Timing
    due_date = models.DateField(help_text="Date when commission is due")
    payment_date = models.DateField(
        null=True,
        blank=True,
        help_text="Actual payment date"
    )
    
    # Status and details
    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default='PENDING',
        db_index=True
    )
    
    # Payee information
    payee_name = models.CharField(
        max_length=200,
        help_text="Name of commission recipient"
    )
    payee_code = models.CharField(
        max_length=50,
        blank=True,
        help_text="Agent/broker code"
    )
    
    # Additional details
    reference_number = models.CharField(
        max_length=100,
        blank=True,
        help_text="Payment reference number"
    )
    notes = models.TextField(
        blank=True,
        help_text="Additional notes about the commission"
    )
    
    class Meta:
        db_table = 'commission'
        ordering = ['-due_date', 'commission_type']
        indexes = [
            models.Index(fields=['contract', 'commission_type']),
            models.Index(fields=['payment_status', 'due_date']),
            models.Index(fields=['payee_code', 'commission_type']),
        ]
    
    def __str__(self):
        return f"{self.contract.contract_number} - {self.get_commission_type_display()} ({self.commission_amount})"
    
    @property
    def outstanding_amount(self):
        """Calculate outstanding commission amount"""
        paid = self.paid_amount or Decimal('0.00')
        return self.commission_amount - paid
    
    @property
    def is_overdue(self):
        """Check if commission payment is overdue"""
        from django.utils import timezone
        today = timezone.now().date()
        return (self.payment_status in ['PENDING', 'PARTIAL'] and 
                self.due_date < today)


class IFRS17ValidationSession(BaseAuditModel):
    """
    Track IFRS 17 validation sessions to ensure data consistency and compliance
    """
    VALIDATION_TYPE_CHOICES = [
        ('FULL_COMPLIANCE', 'Full IFRS 17 Compliance Check'),
        ('MEASUREMENT_MODEL', 'Measurement Model Eligibility'),
        ('DATA_CONSISTENCY', 'Data Consistency Check'),
        ('PAA_ELIGIBILITY', 'PAA Eligibility Assessment'),
        ('GMM_ELIGIBILITY', 'GMM Eligibility Assessment'),
        ('VFA_ELIGIBILITY', 'VFA Eligibility Assessment'),
        ('COHORT_VALIDATION', 'Annual Cohort Validation'),
        ('PORTFOLIO_VALIDATION', 'Portfolio Structure Validation'),
        ('REINSURANCE_VALIDATION', 'Reinsurance Compliance Check'),
    ]
    
    VALIDATION_STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('RUNNING', 'Running'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed'),
        ('CANCELLED', 'Cancelled'),
    ]
    
    VALIDATION_SCOPE_CHOICES = [
        ('ALL_DATA', 'All Data'),
        ('PORTFOLIO', 'Specific Portfolio'),
        ('PRODUCT_TYPE', 'Specific Product Type'),
        ('COHORT_GROUP', 'Specific Cohort Group'),
        ('CONTRACT_RANGE', 'Contract Range'),
        ('BUSINESS_UNIT', 'Business Unit'),
    ]
    
    # Session identification
    session_id = models.CharField(
        max_length=100,
        unique=True,
        db_index=True,
        help_text="Unique session identifier"
    )
    session_name = models.CharField(
        max_length=200,
        help_text="Descriptive name for the validation session"
    )
    
    # Validation configuration
    validation_type = models.CharField(
        max_length=30,
        choices=VALIDATION_TYPE_CHOICES,
        db_index=True
    )
    validation_scope = models.CharField(
        max_length=20,
        choices=VALIDATION_SCOPE_CHOICES,
        default='ALL_DATA'
    )
    
    # Scope filters
    target_portfolio = models.ForeignKey(
        Portfolio,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Target portfolio for validation (if scope is PORTFOLIO)"
    )
    target_product_type = models.ForeignKey(
        ProductType,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Target product type for validation (if scope is PRODUCT_TYPE)"
    )
    target_cohort_group = models.ForeignKey(
        CohortGroup,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Target cohort group for validation (if scope is COHORT_GROUP)"
    )
    target_business_unit = models.ForeignKey(
        BusinessUnit,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Target business unit for validation (if scope is BUSINESS_UNIT)"
    )
    
    # Contract range filters (for CONTRACT_RANGE scope)
    contract_number_from = models.CharField(
        max_length=50,
        blank=True,
        help_text="Starting contract number for range validation"
    )
    contract_number_to = models.CharField(
        max_length=50,
        blank=True,
        help_text="Ending contract number for range validation"
    )
    inception_date_from = models.DateField(
        null=True,
        blank=True,
        help_text="Starting inception date for range validation"
    )
    inception_date_to = models.DateField(
        null=True,
        blank=True,
        help_text="Ending inception date for range validation"
    )
    
    # Session status and timing
    validation_status = models.CharField(
        max_length=20,
        choices=VALIDATION_STATUS_CHOICES,
        default='PENDING',
        db_index=True
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    
    # Results summary
    total_items_checked = models.BigIntegerField(default=0)
    total_errors_found = models.BigIntegerField(default=0)
    total_warnings_found = models.BigIntegerField(default=0)
    total_passed = models.BigIntegerField(default=0)
    
    # Compliance status
    is_compliant = models.BooleanField(
        default=False,
        help_text="Overall compliance status"
    )
    compliance_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
        help_text="Percentage of items that passed validation"
    )
    
    # Configuration reference
    paa_configuration = models.ForeignKey(
        'core.PAAConfiguration',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        help_text="PAA configuration used for validation"
    )
    
    # Additional metadata
    validation_parameters = models.JSONField(
        default=dict,
        help_text="Additional validation parameters and settings"
    )
    execution_log = models.TextField(
        blank=True,
        help_text="Detailed execution log"
    )
    
    class Meta:
        db_table = 'ifrs17_validation_session'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['validation_status', 'validation_type']),
            models.Index(fields=['started_at', 'completed_at']),
            models.Index(fields=['target_portfolio', 'validation_type']),
            models.Index(fields=['is_compliant', 'validation_type']),
        ]
    
    def __str__(self):
        return f"{self.session_name} ({self.get_validation_type_display()}) - {self.get_validation_status_display()}"
    
    @property
    def duration_seconds(self):
        """Calculate validation duration in seconds"""
        if self.started_at and self.completed_at:
            return (self.completed_at - self.started_at).total_seconds()
        return None
    
    @property
    def duration_formatted(self):
        """Get formatted duration string"""
        duration = self.duration_seconds
        if duration is None:
            return "N/A"
        
        hours = int(duration // 3600)
        minutes = int((duration % 3600) // 60)
        seconds = int(duration % 60)
        
        if hours > 0:
            return f"{hours}h {minutes}m {seconds}s"
        elif minutes > 0:
            return f"{minutes}m {seconds}s"
        else:
            return f"{seconds}s"
    
    def save(self, *args, **kwargs):
        """Override save to auto-generate session_id if not provided"""
        if not self.session_id:
            self.session_id = self._generate_session_id()
        super().save(*args, **kwargs)
    
    def _generate_session_id(self):
        """Generate unique session ID"""
        now = timezone.now()
        date_part = now.strftime("%Y%m%d-%H%M%S")
        random_part = str(uuid.uuid4()).replace('-', '').upper()[:6]
        return f"VAL-{date_part}-{random_part}"
    
    def start_validation(self):
        """Mark validation as started"""
        self.validation_status = 'RUNNING'
        self.started_at = timezone.now()
        self.save(update_fields=['validation_status', 'started_at'])
    
    def complete_validation(self, is_compliant=False):
        """Mark validation as completed"""
        self.validation_status = 'COMPLETED'
        self.completed_at = timezone.now()
        self.is_compliant = is_compliant
        
        # Calculate compliance percentage
        if self.total_items_checked > 0:
            self.compliance_percentage = Decimal(
                (self.total_passed / self.total_items_checked) * 100
            ).quantize(Decimal('0.01'))
        
        self.save(update_fields=[
            'validation_status', 'completed_at', 'is_compliant', 'compliance_percentage'
        ])
    
    def fail_validation(self, error_message=""):
        """Mark validation as failed"""
        self.validation_status = 'FAILED'
        self.completed_at = timezone.now()
        if error_message:
            self.execution_log += f"\nFAILED: {error_message}"
        self.save(update_fields=['validation_status', 'completed_at', 'execution_log'])


class IFRS17ValidationError(BaseAuditModel):
    """
    Store specific validation errors and issues found during IFRS 17 compliance checks
    """
    ERROR_TYPE_CHOICES = [
        ('DATA_CONSISTENCY', 'Data Consistency Error'),
        ('MEASUREMENT_MODEL', 'Measurement Model Error'),
        ('PAA_ELIGIBILITY', 'PAA Eligibility Error'),
        ('GMM_ELIGIBILITY', 'GMM Eligibility Error'),
        ('VFA_ELIGIBILITY', 'VFA Eligibility Error'),
        ('COHORT_VALIDATION', 'Annual Cohort Error'),
        ('PORTFOLIO_STRUCTURE', 'Portfolio Structure Error'),
        ('REINSURANCE_COMPLIANCE', 'Reinsurance Compliance Error'),
        ('BUSINESS_RULE', 'Business Rule Violation'),
        ('CALCULATION_ERROR', 'Calculation Error'),
        ('MISSING_DATA', 'Missing Required Data'),
        ('INVALID_DATA', 'Invalid Data Format/Value'),
    ]
    
    SEVERITY_CHOICES = [
        ('CRITICAL', 'Critical'),
        ('ERROR', 'Error'),
        ('WARNING', 'Warning'),
        ('INFO', 'Information'),
    ]
    
    ENTITY_TYPE_CHOICES = [
        ('PORTFOLIO', 'Portfolio'),
        ('PRODUCT_TYPE', 'Product Type'),
        ('COHORT_GROUP', 'Cohort Group'),
        ('CONTRACT', 'Insurance Contract'),
        ('CLAIM', 'Claim'),
        ('PREMIUM_PAYMENT', 'Premium Payment'),
        ('COMMISSION', 'Commission'),
        ('REINSURANCE_COVERAGE', 'Reinsurance Coverage'),
    ]
    
    # Link to validation session
    validation_session = models.ForeignKey(
        IFRS17ValidationSession,
        on_delete=models.CASCADE,
        related_name='validation_errors'
    )
    
    # Error classification
    error_type = models.CharField(
        max_length=30,
        choices=ERROR_TYPE_CHOICES,
        db_index=True
    )
    severity = models.CharField(
        max_length=10,
        choices=SEVERITY_CHOICES,
        db_index=True
    )
    
    # Error details
    error_code = models.CharField(
        max_length=50,
        help_text="Standardized error code for categorization"
    )
    error_message = models.TextField(
        help_text="Detailed error description"
    )
    suggested_action = models.TextField(
        blank=True,
        help_text="Suggested corrective action"
    )
    
    # Entity information
    entity_type = models.CharField(
        max_length=20,
        choices=ENTITY_TYPE_CHOICES,
        help_text="Type of entity that failed validation"
    )
    entity_id = models.BigIntegerField(
        help_text="ID of the specific entity that failed"
    )
    entity_identifier = models.CharField(
        max_length=200,
        help_text="Human-readable identifier (e.g., contract number, portfolio code)"
    )
    
    # Context information
    field_name = models.CharField(
        max_length=100,
        blank=True,
        help_text="Specific field that caused the error"
    )
    current_value = models.TextField(
        blank=True,
        help_text="Current value that failed validation"
    )
    expected_value = models.TextField(
        blank=True,
        help_text="Expected value or format"
    )
    
    # Resolution tracking
    is_resolved = models.BooleanField(
        default=False,
        help_text="Whether this error has been resolved"
    )
    resolved_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the error was resolved"
    )
    resolved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='resolved_validation_errors',
        help_text="User who resolved the error"
    )
    resolution_notes = models.TextField(
        blank=True,
        help_text="Notes about how the error was resolved"
    )
    
    # Additional metadata
    validation_context = models.JSONField(
        default=dict,
        help_text="Additional context data for the validation error"
    )
    
    class Meta:
        db_table = 'ifrs17_validation_error'
        ordering = ['-created_at', 'severity']
        indexes = [
            models.Index(fields=['validation_session', 'error_type']),
            models.Index(fields=['severity', 'is_resolved']),
            models.Index(fields=['entity_type', 'entity_id']),
            models.Index(fields=['error_code', 'entity_type']),
        ]
    
    def __str__(self):
        return f"{self.get_severity_display()}: {self.error_code} - {self.entity_identifier}"
    
    def resolve(self, user, notes=""):
        """Mark error as resolved"""
        self.is_resolved = True
        self.resolved_at = timezone.now()
        self.resolved_by = user
        self.resolution_notes = notes
        self.save(update_fields=['is_resolved', 'resolved_at', 'resolved_by', 'resolution_notes'])


class IFRS17ValidationRule(BaseAuditModel):
    """
    Define validation rules for IFRS 17 compliance checking
    """
    RULE_TYPE_CHOICES = [
        ('PAA_ELIGIBILITY', 'PAA Eligibility Rule'),
        ('GMM_ELIGIBILITY', 'GMM Eligibility Rule'),
        ('VFA_ELIGIBILITY', 'VFA Eligibility Rule'),
        ('DATA_CONSISTENCY', 'Data Consistency Rule'),
        ('BUSINESS_RULE', 'Business Rule'),
        ('CALCULATION_RULE', 'Calculation Rule'),
        ('COHORT_RULE', 'Annual Cohort Rule'),
        ('PORTFOLIO_RULE', 'Portfolio Structure Rule'),
        ('REINSURANCE_RULE', 'Reinsurance Rule'),
    ]
    
    # Rule identification
    rule_code = models.CharField(
        max_length=30,
        unique=True,
        help_text="Unique rule identifier"
    )
    rule_name = models.CharField(
        max_length=200,
        help_text="Descriptive rule name"
    )
    rule_type = models.CharField(
        max_length=20,
        choices=RULE_TYPE_CHOICES,
        db_index=True
    )
    
    # Rule definition
    description = models.TextField(
        help_text="Detailed description of the validation rule"
    )
    ifrs17_reference = models.CharField(
        max_length=50,
        blank=True,
        help_text="IFRS 17 paragraph reference (e.g., 'IFRS 17.22')"
    )
    
    # Rule configuration
    is_active = models.BooleanField(
        default=True,
        help_text="Whether this rule is active for validation"
    )
    severity_level = models.CharField(
        max_length=10,
        choices=IFRS17ValidationError.SEVERITY_CHOICES,
        default='ERROR'
    )
    
    # Rule logic (stored as JSON for flexibility)
    validation_logic = models.JSONField(
        default=dict,
        help_text="JSON configuration defining the validation logic"
    )
    
    # Applicability
    applicable_entity_types = models.JSONField(
        default=list,
        help_text="List of entity types this rule applies to"
    )
    applicable_measurement_models = models.JSONField(
        default=list,
        help_text="List of measurement models this rule applies to"
    )
    
    class Meta:
        db_table = 'ifrs17_validation_rule'
        ordering = ['rule_code']
        indexes = [
            models.Index(fields=['rule_type', 'is_active']),
            models.Index(fields=['severity_level', 'is_active']),
        ]
    
    def __str__(self):
        return f"{self.rule_code}: {self.rule_name}"
