"""
Premium Allocation Approach (PAA) Calculation Engine for IFRS 17.
Enhanced to work with cohort-level measurement models per IFRS 17 requirements.

CORRECTED VERSION - Uses cohort_group.measurement_model for PAA eligibility
"""

import logging
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple

from django.db import transaction, models

from insurance_contracts.models import InsuranceContract, Claim, ProductType, PremiumPayment
from tenants.models import Tenant
from valuations.models import (
    ValuationRun, PAAValuationResult, CohortGroupValuationResult, ValuationError
)
from .base_engine import CalculationEngine

logger = logging.getLogger('ifrs17_multitenant')


class PAAEngine(CalculationEngine):
    """Premium Allocation Approach calculation engine for IFRS 17."""

    def __init__(self, valuation_run: ValuationRun, tenant: Tenant):
        """Initialize the PAA calculation engine."""
        super().__init__(valuation_run, tenant)
        self.paa_results: List[PAAValuationResult] = []
        self.cohort_group_results: List[CohortGroupValuationResult] = []
        self.paa_eligibility_warnings: List[Dict] = []  # Store PAA eligibility warnings
        self.tenant = tenant

    def _execute_calculations(self) -> bool:
        """Execute PAA-specific valuation calculations."""
        try:
            # Update run status
            self.valuation_run.status = 'CALCULATING_PAA'
            self.valuation_run.save()

            logger.info(f"Calculating PAA for {self.contracts.count()} contracts")

            # Calculate PAA results for each contract
            for contract in self.contracts:
                logger.debug(f'Processing contract {contract.contract_number}')

                # Check PAA eligibility
                if not self._is_paa_eligible(contract):
                    logger.debug(f"Contract {contract.contract_number} not eligible for PAA")
                    continue

                # Calculate contract-level PAA results
                paa_result = self._calculate_contract_paa(contract)

                if paa_result:
                    # Add to results list
                    self.paa_results.append(paa_result)

                    # Increment processed contracts counter
                    self.contracts_processed += 1

            logger.info(f"Processed {self.contracts_processed} PAA-eligible contracts")

            # Aggregate results by cohort group
            self._aggregate_cohort_group_results()

            return True

        except Exception as e:
            logger.error(f"PAA calculation failed: {str(e)}", exc_info=True)
            self._add_error(
                error_type='CALCULATION',
                severity='CRITICAL',
                message=f"PAA calculation failed: {str(e)}",
                component='PAAEngine',
                affects_compliance=True
            )
            return False

    def _is_paa_eligible(self, contract: InsuranceContract) -> bool:
        """
        Check if a contract is eligible for PAA treatment per IFRS 17.

        CORRECTED: Uses cohort_group.measurement_model instead of product_type.measurement_model
        """
        try:
            # First validate contract boundary per IFRS 17 paragraph 34
            if not self._validate_contract_boundary(contract):
                logger.debug(
                    f"Contract {contract.contract_number} failed contract boundary validation for PAA"
                )
                return False

            # Get contract dates for proper coverage period calculation
            if not contract.inception_date or not contract.maturity_date:
                warning_msg = (
                    f"Contract {contract.contract_number} missing inception or maturity date "
                    f"for PAA eligibility check"
                )
                logger.warning(warning_msg)
                # Store warning
                self.paa_eligibility_warnings.append({
                    'contract_number': contract.contract_number,
                    'contract_id': contract.id,
                    'warning_type': 'MISSING_DATES',
                    'message': warning_msg,
                    'severity': 'HIGH'
                })
                return False

            # Calculate coverage period in months using proper calendar calculation
            coverage_months = self._calculate_coverage_period_months(contract)

            # IFRS 17 PAA eligibility criteria (paragraphs B93-B95):
            # 1. Coverage period must be <= 12 months, OR
            # 2. If coverage > 12 months, must pass materiality assessment and be explicitly designated for PAA

            if coverage_months <= 12:
                # Short-term contracts are automatically eligible for PAA
                logger.debug(
                    f"Contract {contract.contract_number} eligible for PAA: "
                    f"coverage period = {coverage_months} months"
                )
                return True

            # For longer-term contracts, check explicit PAA designation
            # CORRECTED: Check cohort_group.measurement_model, NOT product_type.measurement_model
            cohort_group = getattr(contract, 'cohort_group', None)

            if not cohort_group:
                warning_msg = (
                    f"Contract {contract.contract_number} has no cohort group assigned. "
                    f"Cannot determine PAA eligibility for coverage > 12 months."
                )
                logger.warning(warning_msg)
                # Store warning
                self.paa_eligibility_warnings.append({
                    'contract_number': contract.contract_number,
                    'contract_id': contract.id,
                    'warning_type': 'NO_COHORT_GROUP',
                    'message': warning_msg,
                    'severity': 'HIGH'
                })
                return False

            # CRITICAL FIX: Use cohort measurement model per IFRS 17 requirements
            is_explicitly_designated = (
                    cohort_group.measurement_model == 'PAA'
            )

            if is_explicitly_designated:
                # Perform materiality assessment for longer-term contracts
                if self._passes_materiality_assessment(contract):
                    logger.debug(
                        f"Contract {contract.contract_number} eligible for PAA: "
                        f"explicitly designated at cohort level and passes materiality assessment"
                    )
                    return True
                else:
                    warning_msg = (
                        f"Contract {contract.contract_number} not eligible for PAA: "
                        f"fails materiality assessment despite explicit designation"
                    )
                    logger.warning(warning_msg)
                    # Store warning
                    self.paa_eligibility_warnings.append({
                        'contract_number': contract.contract_number,
                        'contract_id': contract.id,
                        'warning_type': 'MATERIALITY_ASSESSMENT_FAILED',
                        'message': warning_msg,
                        'severity': 'MEDIUM'
                    })
                    return False

            # Default to not eligible for longer-term contracts without explicit designation
            warning_msg = (
                f"Contract {contract.contract_number} not eligible for PAA: "
                f"coverage period = {coverage_months} months > 12, "
                f"cohort measurement model is {cohort_group.measurement_model} (not PAA)"
            )
            logger.warning(warning_msg)
            # Store warning
            self.paa_eligibility_warnings.append({
                'contract_number': contract.contract_number,
                'contract_id': contract.id,
                'warning_type': 'COVERAGE_PERIOD_EXCEEDS_12_MONTHS',
                'message': warning_msg,
                'severity': 'MEDIUM',
                'coverage_months': coverage_months,
                'measurement_model': cohort_group.measurement_model
            })
            return False

        except Exception as e:
            error_msg = f"PAA eligibility check failed for contract {contract.contract_number}: {str(e)}"
            logger.error(error_msg, exc_info=True)
            # Store error as warning
            self.paa_eligibility_warnings.append({
                'contract_number': contract.contract_number,
                'contract_id': contract.id,
                'warning_type': 'ELIGIBILITY_CHECK_ERROR',
                'message': error_msg,
                'severity': 'CRITICAL'
            })
            # In case of error, default to not eligible to avoid incorrect PAA application
            return False

    def _calculate_coverage_period_months(self, contract: InsuranceContract) -> int:
        """Calculate coverage period in months using proper calendar calculation."""
        try:
            if not contract.inception_date or not contract.maturity_date:
                return 0

            # Calculate exact months between dates
            total_days = (contract.maturity_date - contract.inception_date).days

            # Convert to months using average month length (more accurate than 30 days)
            # This provides better alignment with IFRS 17's 12-month threshold
            coverage_months = total_days / 30.436875  # Average days per month (365.2425 / 12)

            # Round to nearest integer and ensure at least 1 month
            return max(1, round(coverage_months))

        except Exception as e:
            logger.error(
                f"Coverage period calculation failed for contract {contract.contract_number}: {str(e)}"
            )
            return 0

    def _passes_materiality_assessment(self, contract: InsuranceContract) -> bool:
        """
        Perform materiality assessment for longer-term contracts considering PAA.

        IFRS 17 requires that for contracts longer than 12 months, PAA can only be applied
        if the difference between PAA and GMM/VFA results would not be material.
        """
        try:
            # Materiality assessment criteria:
            # 1. Check if contract has low complexity and predictable cash flows
            # 2. Check if the difference between PAA and other methods would be immaterial
            # 3. Consider contract size, risk profile, and business significance

            # Simple materiality assessment based on premium amount
            # In practice, this should be more sophisticated and configurable
            materiality_threshold = self.paa_config.materiality_threshold if hasattr(
                self.paa_config, 'materiality_threshold'
            ) else Decimal('100000')  # Default threshold

            if contract.total_premium and contract.total_premium < materiality_threshold:
                logger.debug(
                    f"Contract {contract.contract_number} passes materiality assessment: "
                    f"premium {contract.total_premium} below threshold {materiality_threshold}"
                )
                return True

            # Additional checks could include:
            # - Risk profile complexity
            # - Cash flow predictability
            # - Historical experience
            # - Management override flags

            # For now, default to requiring explicit materiality override
            # This ensures conservative application of PAA for longer-term contracts
            has_materiality_override = getattr(contract, 'paa_materiality_override', False)

            if has_materiality_override:
                logger.debug(
                    f"Contract {contract.contract_number} passes materiality assessment: "
                    f"explicit override"
                )
                return True

            logger.warning(
                f"Contract {contract.contract_number} fails materiality assessment: "
                f"premium = {contract.total_premium}, threshold = {materiality_threshold}, "
                f"requires explicit override for PAA"
            )
            return False

        except Exception as e:
            logger.error(
                f"Materiality assessment failed for contract {contract.contract_number}: {str(e)}"
            )
            # Conservative approach: if assessment fails, assume not material
            return False

    def _calculate_actual_premiums_received(self, contract: InsuranceContract) -> Decimal:
        """Calculate actual premiums received based on PremiumPayment history."""
        try:
            # Get all premium payments for this contract that are paid
            premium_payments = PremiumPayment.objects.filter(
                contract=contract,
                payment_status='PAID',
                payment_date__lte=self.valuation_run.valuation_date
            )

            # Sum all actual payment amounts
            total_paid = premium_payments.aggregate(
                total_paid=models.Sum('payment_amount')
            )['total_paid'] or Decimal('0')

            logger.debug(
                f"Contract {contract.contract_number}: "
                f"{premium_payments.count()} premium payments, "
                f"total paid = {total_paid}"
            )

            return total_paid

        except Exception as e:
            logger.error(
                f"Premium payment calculation failed for contract {contract.contract_number}: {str(e)}"
            )
            # Fall back to contractual premium if payment data is unavailable
            return contract.total_premium or Decimal('0')

    def _calculate_contract_paa(self, contract: InsuranceContract) -> Optional[PAAValuationResult]:
        """Calculate PAA results for an individual contract."""
        try:
            # Get coverage information
            coverage_days = self._get_coverage_period_days(contract)
            elapsed_days = self._get_elapsed_period_days(contract)

            # Calculate coverage units per IFRS 17
            current_coverage_units, remaining_coverage_units = self._calculate_coverage_units(contract)

            # Calculate initial LRC (at contract inception)
            initial_lrc, is_onerous, onerous_loss = self._calculate_initial_lrc(contract)

            # Calculate LRC amortization for the period
            lrc_amortization = self._calculate_lrc_amortization(
                contract, initial_lrc, elapsed_days, coverage_days
            )

            # Calculate interest accretion if discounting is applied
            lrc_interest = self._calculate_interest_accretion(
                initial_lrc - lrc_amortization
            ) if self.paa_config.apply_discounting else Decimal('0')

            # Calculate closing LRC
            closing_lrc = initial_lrc - lrc_amortization + lrc_interest

            # Calculate Liability for Incurred Claims (LIC)
            reported_claims, ibnr_claims, risk_adjustment = self._calculate_lic_components(contract)
            lic_interest = self._calculate_interest_accretion(
                reported_claims + ibnr_claims
            ) if self.paa_config.apply_discounting else Decimal('0')
            total_lic = reported_claims + ibnr_claims + risk_adjustment + lic_interest

            # Calculate reinsurance components
            reinsurance_recoverables = self._calculate_reinsurance_recoverables(
                contract, reported_claims + ibnr_claims
            )

            # Calculate net LIC (total LIC minus reinsurance recoverables)
            net_lic = total_lic - reinsurance_recoverables

            # Calculate journal entry fields - USE ACTUAL PREMIUM PAYMENTS
            premiums_received = self._calculate_actual_premiums_received(contract)
            commission_paid = contract.commission_amount or Decimal('0')
            reinsurance_premiums_ceded = contract.reinsurance_premium_amount or Decimal('0')
            ceding_commission_received = contract.reinsurance_commission_amount or Decimal('0')
            insurance_revenue = lrc_amortization  # LRC amortization represents insurance revenue
            incurred_claims = reported_claims + ibnr_claims  # Total incurred claims
            reinsurance_recovery_on_claims = reinsurance_recoverables  # Reinsurance recoveries
            claim_payments = reported_claims  # Assume reported claims are paid
            insurance_finance_expense = lrc_interest + lic_interest  # Total finance expense

            # Create PAA result object
            paa_result = PAAValuationResult(
                valuation_run=self.valuation_run,
                contract=contract,
                initial_lrc=initial_lrc,
                lrc_amortization=lrc_amortization,
                lrc_interest_accretion=lrc_interest,
                closing_lrc=closing_lrc,
                reported_claims=reported_claims,
                ibnr_claims=ibnr_claims,
                lic_risk_adjustment=risk_adjustment,
                lic_interest_accretion=lic_interest,
                total_lic=total_lic,
                reinsurance_recoverables=reinsurance_recoverables,
                net_lic=net_lic,
                is_onerous=is_onerous,
                onerous_loss=onerous_loss,
                coverage_period_days=coverage_days,
                elapsed_period_days=elapsed_days,
                current_coverage_units=current_coverage_units,
                remaining_coverage_units=remaining_coverage_units,
                calculation_parameters=self._get_calculation_parameters(contract),
                created_by=self.valuation_run.created_by,
                updated_by=self.valuation_run.updated_by,
                # Journal entry fields
                premiums_received=premiums_received,
                commission_paid=commission_paid,
                reinsurance_premiums_ceded=reinsurance_premiums_ceded,
                ceding_commission_received=ceding_commission_received,
                insurance_revenue=insurance_revenue,
                incurred_claims=incurred_claims,
                reinsurance_recovery_on_claims=reinsurance_recovery_on_claims,
                claim_payments=claim_payments,
                insurance_finance_expense=insurance_finance_expense
            )

            return paa_result

        except Exception as e:
            logger.error(
                f"Contract PAA calculation failed for {contract.contract_number}: {str(e)}"
            )
            self._add_error(
                error_type='CALCULATION',
                severity='HIGH',
                message=f"PAA calculation failed for contract {contract.contract_number}: {str(e)}",
                component='PAAEngine',
                contract_id=contract.id,
                affects_compliance=False
            )
            return None

    # Helper methods for PAA calculations
    def _get_coverage_period_days(self, contract: InsuranceContract) -> int:
        """Get coverage period in days for a contract."""
        if contract.inception_date and contract.maturity_date:
            return (contract.maturity_date - contract.inception_date).days
        return self.paa_config.default_coverage_period_months * 30

    def _get_elapsed_period_days(self, contract: InsuranceContract) -> int:
        """Get elapsed coverage period in days as of valuation date."""
        if contract.inception_date:
            elapsed = (self.valuation_run.valuation_date - contract.inception_date).days
            return max(0, min(elapsed, self._get_coverage_period_days(contract)))
        return 0

    def _calculate_coverage_units(self, contract: InsuranceContract) -> Tuple[Decimal, Decimal]:
        """Calculate coverage units based on IFRS 17 requirements."""
        try:
            coverage_days = self._get_coverage_period_days(contract)
            elapsed_days = self._get_elapsed_period_days(contract)

            # For PAA, coverage units are typically based on time or sum insured
            if hasattr(contract, 'sum_assured') and contract.sum_assured:
                # Coverage units based on sum assured and time (exposure-based)
                total_coverage_units = contract.sum_assured * Decimal(str(coverage_days))
                current_coverage_units = contract.sum_assured * Decimal(str(elapsed_days))
            else:
                # Coverage units based on time only (time-based)
                total_coverage_units = Decimal(str(coverage_days))
                current_coverage_units = Decimal(str(elapsed_days))

            remaining_coverage_units = total_coverage_units - current_coverage_units

            return current_coverage_units, remaining_coverage_units

        except Exception as e:
            logger.error(
                f"Coverage units calculation failed for {contract.contract_number}: {str(e)}"
            )
            return Decimal('0'), Decimal('0')

    def _validate_contract_boundary(self, contract: InsuranceContract) -> bool:
        """Validate contract boundary per IFRS 17 paragraph 34."""
        try:
            # Check if contract has substantive obligations beyond current period
            if not contract.inception_date or not contract.maturity_date:
                logger.warning(
                    f"Contract {contract.contract_number} missing inception or maturity date"
                )
                return False

            # Validate coverage period is reasonable
            coverage_days = self._get_coverage_period_days(contract)
            if coverage_days <= 0 or coverage_days > 36500:  # Max 100 years
                logger.warning(
                    f"Contract {contract.contract_number} has invalid coverage period: "
                    f"{coverage_days} days"
                )
                return False

            # Validate that cash flows are within the boundary
            # Premium should be collectible within the coverage period
            if contract.total_premium and contract.total_premium <= Decimal('0'):
                logger.warning(
                    f"Contract {contract.contract_number} has invalid premium amount"
                )
                return False

            return True

        except Exception as e:
            logger.error(
                f"Contract boundary validation failed for {contract.contract_number}: {str(e)}"
            )
            return False

    # Continue in next part due to length...
    """
    PAA Engine Helper Methods (Part 2)
    Add these methods to the PAAEngine class from Part 1
    """

    def _calculate_initial_lrc(self, contract: InsuranceContract) -> Tuple[Decimal, bool, Decimal]:
        """Calculate initial LRC and determine if contract is onerous."""
        try:
            # Calculate net acquisition costs
            acquisition_costs = self._calculate_acquisition_costs(contract)

            # Basic LRC calculation: Premium - Acquisition Costs
            initial_lrc = (contract.total_premium or Decimal('0')) - acquisition_costs

            # Check if contract is onerous
            is_onerous = self._is_contract_onerous(contract)
            onerous_loss = Decimal('0')

            if is_onerous:
                # For onerous contracts, LRC is measured at expected claims + risk adjustment
                expected_claims = self._estimate_expected_claims(contract)
                risk_adjustment = self._calculate_risk_adjustment(expected_claims)
                onerous_lrc = expected_claims + risk_adjustment

                # The loss is the difference between the basic LRC and the onerous LRC
                onerous_loss = max(Decimal('0'), onerous_lrc - initial_lrc)

                # Use the higher value for LRC
                initial_lrc = onerous_lrc

            return initial_lrc, is_onerous, onerous_loss

        except Exception as e:
            logger.error(f"Initial LRC calculation failed for {contract.contract_number}: {str(e)}")
            return Decimal('0'), False, Decimal('0')

    def _calculate_acquisition_costs(self, contract: InsuranceContract) -> Decimal:
        """Calculate net acquisition costs for the contract."""
        try:
            commission_paid = contract.commission_amount or Decimal('0')
            commission_received = contract.reinsurance_commission_amount or Decimal('0')
            other_costs = getattr(contract, 'other_acquisition_costs', Decimal('0')) or Decimal('0')

            net_costs = commission_paid + other_costs - commission_received
            return max(Decimal('0'), net_costs)

        except Exception as e:
            logger.warning(f"Acquisition cost calculation failed for {contract.contract_number}: {str(e)}")
            return Decimal('0')

    def _calculate_lrc_amortization(self, contract: InsuranceContract, initial_lrc: Decimal,
                                    elapsed_days: int, total_days: int) -> Decimal:
        """Calculate LRC amortization for the period using time-proportionate method."""
        try:
            if total_days <= 0:
                return Decimal('0')

            amortization_ratio = Decimal(elapsed_days) / Decimal(total_days)
            amortization_amount = (initial_lrc * amortization_ratio).quantize(
                Decimal('0.01'), ROUND_HALF_UP
            )

            return min(amortization_amount, initial_lrc)

        except Exception as e:
            logger.error(f"LRC amortization calculation failed for {contract.contract_number}: {str(e)}")
            return Decimal('0')

    def _calculate_interest_accretion(self, amount: Decimal) -> Decimal:
        """Calculate interest accretion for discounted amounts."""
        try:
            if not self.paa_config.apply_discounting or amount <= 0:
                return Decimal('0')

            interest_rate = self.paa_config.cost_of_capital_rate or Decimal('0.05')
            days_in_year = 365
            daily_rate = interest_rate / Decimal(days_in_year)
            days_elapsed = 30  # Standard month

            interest = amount * daily_rate * Decimal(days_elapsed)
            return interest.quantize(Decimal('0.01'), ROUND_HALF_UP)

        except Exception as e:
            logger.error(f"Interest accretion calculation failed: {str(e)}")
            return Decimal('0')

    def _is_contract_onerous(self, contract: InsuranceContract) -> bool:
        """Check if a contract is onerous using expected loss ratio approach."""
        try:
            expected_ratio = self.paa_config.onerous_threshold_ratio or Decimal('1.0')
            expected_claims = self._estimate_expected_claims(contract)
            return expected_claims > (contract.total_premium * expected_ratio)

        except Exception as e:
            logger.warning(f"Onerous contract test failed for {contract.contract_number}: {str(e)}")
            return False

    def _estimate_expected_claims(self, contract: InsuranceContract) -> Decimal:
        """Estimate expected claims for the contract using expected loss ratio."""
        try:
            elr = self._get_expected_loss_ratio(contract)
            expected_claims = (contract.total_premium or Decimal('0')) * elr
            return max(Decimal('0'), expected_claims)

        except Exception as e:
            logger.warning(f"Expected claims estimation failed for {contract.contract_number}: {str(e)}")
            return Decimal('0')

    def _get_expected_loss_ratio(self, contract: InsuranceContract) -> Decimal:
        """Get expected loss ratio for a contract from product type (pricing data)."""
        try:
            # CORRECT: Get from product type (this is pricing/actuarial data, not IFRS 17 measurement)
            product_type = getattr(contract, 'product_type', None)
            if product_type and hasattr(product_type, 'expected_loss_ratio') and product_type.expected_loss_ratio:
                return product_type.expected_loss_ratio

            # Default expected loss ratio
            return Decimal('0.60')  # 60% default

        except Exception as e:
            logger.warning(f"Expected loss ratio retrieval failed for {contract.contract_number}: {str(e)}")
            return Decimal('0.60')

    def _calculate_risk_adjustment(self, claims_amount: Decimal) -> Decimal:
        """Calculate risk adjustment using the configured method."""
        try:
            method = self.paa_config.risk_adjustment_method

            if method == 'PERCENTAGE_OF_CLAIMS':
                percentage = self.paa_config.risk_adjustment_percentage or Decimal('5.0')
                return claims_amount * (percentage / Decimal('100'))

            elif method == 'COST_OF_CAPITAL':
                cost_of_capital = self.paa_config.cost_of_capital_rate or Decimal('0.06')
                return claims_amount * cost_of_capital

            elif method == 'CONFIDENCE_LEVEL':
                confidence_level = self.paa_config.risk_adjustment_level or Decimal('75.0')
                confidence = confidence_level / Decimal('100')
                return claims_amount * (Decimal('1') - confidence)

            else:
                return claims_amount * Decimal('0.05')

        except Exception as e:
            logger.warning(f"Risk adjustment calculation failed: {str(e)}")
            return claims_amount * Decimal('0.05')

    def _calculate_lic_components(self, contract: InsuranceContract) -> Tuple[Decimal, Decimal, Decimal]:
        """Calculate components of the Liability for Incurred Claims."""
        reported_claims = self._get_reported_claims(contract)
        ibnr_claims = self._calculate_ibnr(contract, reported_claims)
        risk_adjustment = self._calculate_risk_adjustment(reported_claims + ibnr_claims)

        return reported_claims, ibnr_claims, risk_adjustment

    def _get_reported_claims(self, contract: InsuranceContract) -> Decimal:
        """Get total reported claims for the contract."""
        try:
            reported_claims = Claim.objects.filter(
                contract=contract,
                claim_date__lte=self.valuation_run.valuation_date
            ).aggregate(total=models.Sum('claim_amount'))['total'] or Decimal('0')

            return reported_claims
        except Exception as e:
            logger.warning(f"Error getting reported claims for {contract.contract_number}: {str(e)}")
            return Decimal('0')

    def _calculate_ibnr(self, contract: InsuranceContract, reported_claims: Decimal) -> Decimal:
        """Calculate IBNR using the configured method."""
        method = self.paa_config.lic_calculation_method

        try:
            if method == 'EXPECTED_LOSS_RATIO':
                elr = self._get_expected_loss_ratio(contract)
                expected_claims = contract.total_premium * elr
                return max(Decimal('0'), expected_claims - reported_claims)

            elif method == 'CHAIN_LADDER':
                development_factor = self._get_development_factor(contract.product_type)
                return reported_claims * (development_factor - Decimal('1')) if development_factor > Decimal(
                    '1') else Decimal('0')

            else:
                return reported_claims * Decimal('0.10')

        except Exception as e:
            logger.warning(f"IBNR calculation failed for {contract.contract_number}: {str(e)}")
            return Decimal('0')

    def _get_development_factor(self, product_type: ProductType) -> Decimal:
        """Get development factor for a product type."""
        if hasattr(product_type, 'development_factor') and product_type.development_factor:
            return product_type.development_factor
        return Decimal('1.00')

    def _calculate_reinsurance_recoverables(self, contract: InsuranceContract, gross_claims: Decimal) -> Decimal:
        """Calculate reinsurance recoverables."""
        if hasattr(contract, 'reinsurance_share') and contract.reinsurance_share and contract.reinsurance_share > 0:
            return gross_claims * (contract.reinsurance_share / Decimal('100'))
        return Decimal('0')

    def _get_discount_rate_for_liability(self) -> Decimal:
        """Get the appropriate discount rate for liability measurement."""
        return Decimal('0.05')  # Default 5% rate

    def _get_calculation_parameters(self, contract: InsuranceContract) -> Dict:
        """Get calculation parameters for storage in results."""
        return {
            'coverage_period_days': self._get_coverage_period_days(contract),
            'elapsed_days': self._get_elapsed_period_days(contract),
            'risk_adjustment_method': self.paa_config.risk_adjustment_method,
            'risk_adjustment_percentage': float(self.paa_config.risk_adjustment_percentage or Decimal('0')),
            'lic_calculation_method': self.paa_config.lic_calculation_method,
            'apply_discounting': self.paa_config.apply_discounting,
            'discount_rate_curve': self.paa_config.discount_rate_curve,
        }

    def _aggregate_cohort_group_results(self):
        """Aggregate contract results by cohort group for IFRS 17 compliance."""
        try:
            cohort_groups = {}

            for paa_result in self.paa_results:
                contract = paa_result.contract
                cohort_group = getattr(contract, 'cohort_group', None)

                if not cohort_group:
                    logger.warning(f"Contract {contract.contract_number} has no cohort group assigned")
                    continue

                if cohort_group.id not in cohort_groups:
                    cohort_groups[cohort_group.id] = {
                        'cohort_group': cohort_group,
                        'contracts': [],
                        'paa_results': [],
                        'onerous_count': 0
                    }

                cohort_groups[cohort_group.id]['contracts'].append(contract)
                cohort_groups[cohort_group.id]['paa_results'].append(paa_result)
                if paa_result.is_onerous:
                    cohort_groups[cohort_group.id]['onerous_count'] += 1

            # Create aggregated results for each cohort group
            for cohort_data in cohort_groups.values():
                cohort_result = self._create_cohort_group_result(cohort_data)
                if cohort_result:
                    self.cohort_group_results.append(cohort_result)

            logger.info(f"Created {len(self.cohort_group_results)} cohort group results")

        except Exception as e:
            logger.error(f"Cohort group aggregation failed: {str(e)}", exc_info=True)
            self._add_error(
                error_type='AGGREGATION',
                severity='HIGH',
                message=f"Cohort group aggregation failed: {str(e)}",
                component='CohortAggregation',
                affects_compliance=True
            )

    def _create_cohort_group_result(self, cohort_data: Dict) -> Optional[CohortGroupValuationResult]:
        """Create aggregated cohort group valuation result."""
        try:
            cohort_group = cohort_data['cohort_group']
            paa_results = cohort_data['paa_results']
            contracts = cohort_data['contracts']

            # Count contracts with errors
            contracts_with_errors = sum(
                1 for result in paa_results
                if hasattr(result, 'has_errors') and result.has_errors
            )

            # Aggregate financial amounts
            total_initial_lrc = sum(result.initial_lrc or Decimal('0') for result in paa_results)
            total_lrc_amortization = sum(result.lrc_amortization or Decimal('0') for result in paa_results)
            total_lrc_interest_accretion = sum(result.lrc_interest_accretion or Decimal('0') for result in paa_results)
            total_closing_lrc = sum(result.closing_lrc or Decimal('0') for result in paa_results)
            total_reported_claims = sum(result.reported_claims or Decimal('0') for result in paa_results)
            total_ibnr_claims = sum(result.ibnr_claims or Decimal('0') for result in paa_results)
            total_lic_risk_adjustment = sum(result.lic_risk_adjustment or Decimal('0') for result in paa_results)
            total_lic_interest_accretion = sum(result.lic_interest_accretion or Decimal('0') for result in paa_results)
            total_lic = sum(result.total_lic or Decimal('0') for result in paa_results)
            total_reinsurance_recoverables = sum(
                result.reinsurance_recoverables or Decimal('0') for result in paa_results)
            total_net_lic = sum(result.net_lic or Decimal('0') for result in paa_results)
            total_onerous_loss = sum(result.onerous_loss or Decimal('0') for result in paa_results)

            # Aggregate journal entry fields (actual premium payments)
            total_premiums_received = sum(result.premiums_received or Decimal('0') for result in paa_results)
            total_commission_paid = sum(result.commission_paid or Decimal('0') for result in paa_results)
            total_reinsurance_premiums_ceded = sum(
                result.reinsurance_premiums_ceded or Decimal('0') for result in paa_results)
            total_ceding_commission_received = sum(
                result.ceding_commission_received or Decimal('0') for result in paa_results)
            total_insurance_revenue = sum(result.insurance_revenue or Decimal('0') for result in paa_results)
            total_incurred_claims = sum(result.incurred_claims or Decimal('0') for result in paa_results)
            total_reinsurance_recovery_on_claims = sum(
                result.reinsurance_recovery_on_claims or Decimal('0') for result in paa_results)
            total_claim_payments = sum(result.claim_payments or Decimal('0') for result in paa_results)
            total_insurance_finance_expense = sum(
                result.insurance_finance_expense or Decimal('0') for result in paa_results)

            # Aggregate coverage units
            total_coverage_units_current = sum(result.current_coverage_units or Decimal('0') for result in paa_results)
            total_coverage_units_remaining = sum(
                result.remaining_coverage_units or Decimal('0') for result in paa_results)

            # Calculate weighted average discount rate
            total_lrc_for_weighting = sum(result.closing_lrc or Decimal('0') for result in paa_results if
                                          result.closing_lrc and result.closing_lrc > 0)
            if total_lrc_for_weighting > 0:
                weighted_discount_rate = sum(
                    (result.closing_lrc or Decimal('0')) * self._get_discount_rate_for_liability()
                    for result in paa_results if result.closing_lrc and result.closing_lrc > 0
                ) / total_lrc_for_weighting
                # Ensure the rate is within valid decimal range for database storage
                weighted_discount_rate = min(max(weighted_discount_rate, Decimal('0')), Decimal('99.999999'))
            else:
                weighted_discount_rate = self._get_discount_rate_for_liability()

            # Calculate total premiums from contracts
            total_premiums = sum(contract.total_premium or Decimal('0') for contract in contracts)

            # Create cohort group result
            cohort_result = CohortGroupValuationResult(
                valuation_run=self.valuation_run,
                cohort_group=cohort_group,
                total_contracts=len(contracts),
                active_contracts=len(contracts),
                contracts_with_errors=contracts_with_errors,
                onerous_contracts=cohort_data['onerous_count'],

                # PAA-specific aggregations
                total_initial_lrc=total_initial_lrc,
                total_lrc_amortization=total_lrc_amortization,
                total_lrc_interest_accretion=total_lrc_interest_accretion,
                total_closing_lrc=total_closing_lrc,
                total_reported_claims=total_reported_claims,
                total_ibnr_claims=total_ibnr_claims,
                total_lic_risk_adjustment=total_lic_risk_adjustment,
                total_lic_interest_accretion=total_lic_interest_accretion,
                total_lic=total_lic,
                total_reinsurance_recoverables=total_reinsurance_recoverables,
                total_net_lic=total_net_lic,
                total_onerous_loss=total_onerous_loss,

                # Journal entry fields
                total_premiums_received=total_premiums_received,
                total_commission_paid=total_commission_paid,
                total_reinsurance_premiums_ceded=total_reinsurance_premiums_ceded,
                total_ceding_commission_received=total_ceding_commission_received,
                total_insurance_revenue=total_insurance_revenue,
                total_incurred_claims=total_incurred_claims,
                total_reinsurance_recovery_on_claims=total_reinsurance_recovery_on_claims,
                total_claim_payments=total_claim_payments,
                total_insurance_finance_expense=total_insurance_finance_expense,

                # Coverage units
                total_coverage_units_current=total_coverage_units_current,
                total_coverage_units_remaining=total_coverage_units_remaining,
                weighted_avg_discount_rate=weighted_discount_rate,

                # Calculate ratios with validation to prevent numeric overflow
                loss_ratio=min(
                    max((total_lic / total_premiums * 100) if total_premiums > 0 else Decimal('0'), Decimal('0')),
                    Decimal('99.999999')
                ),
                reinsurance_ratio=min(
                    max((total_reinsurance_recoverables / total_lic * 100) if total_lic > 0 else Decimal('0'),
                        Decimal('0')),
                    Decimal('99.999999')
                ),
                coverage_utilization=min(
                    max(
                        (total_coverage_units_current / (
                                    total_coverage_units_current + total_coverage_units_remaining) * 100)
                        if (total_coverage_units_current + total_coverage_units_remaining) > 0 else Decimal('0'),
                        Decimal('0')
                    ),
                    Decimal('99.999999')
                ),

                created_by=self.valuation_run.created_by,
                updated_by=self.valuation_run.updated_by
            )

            return cohort_result

        except Exception as e:
            logger.error(f"Cohort group result creation failed: {str(e)}", exc_info=True)
            return None

    def _store_paa_eligibility_warnings(self):
        """Store PAA eligibility warnings to the database using ValuationError model."""
        try:
            if not self.paa_eligibility_warnings:
                logger.debug("No PAA eligibility warnings to store")
                return

            with transaction.atomic():
                for warning in self.paa_eligibility_warnings:
                    # Get contract object if contract_id is provided
                    contract = None
                    if warning.get('contract_id'):
                        try:
                            contract = InsuranceContract.objects.get(id=warning['contract_id'])
                        except InsuranceContract.DoesNotExist:
                            logger.warning(f"Contract with ID {warning['contract_id']} not found")

                    # Map warning severity to ValuationError severity
                    severity_mapping = {
                        'CRITICAL': 'CRITICAL',
                        'HIGH': 'HIGH',
                        'MEDIUM': 'MEDIUM',
                        'LOW': 'LOW',
                        'INFO': 'INFO'
                    }
                    
                    # Create ValuationError record for the warning
                    # Convert UUID objects to strings for JSON serialization
                    contract_id = warning.get('contract_id')
                    contract_id_str = str(contract_id) if contract_id else None
                    
                    ValuationError.objects.create(
                        valuation_run=self.valuation_run,
                        contract=contract,
                        error_code=f"PAA_ELIGIBILITY_{warning.get('warning_type', 'UNKNOWN')}",
                        error_type='COMPLIANCE',
                        severity=severity_mapping.get(warning.get('severity', 'MEDIUM'), 'MEDIUM'),
                        title=f"PAA Eligibility Warning: {warning.get('warning_type', 'Unknown')}",
                        error_message=warning.get('message', 'PAA eligibility warning'),
                        description=f"PAA eligibility assessment warning for contract {warning.get('contract_number', 'Unknown')}",
                        error_details={
                            'warning_type': warning.get('warning_type'),
                            'contract_number': warning.get('contract_number'),
                            'contract_id': contract_id_str,  # Convert UUID to string
                            'coverage_months': warning.get('coverage_months'),
                            'measurement_model': warning.get('measurement_model'),
                            'context': warning.get('context', 'PAA eligibility assessment')
                        },
                        calculation_stage='PAA_ELIGIBILITY_CHECK',
                        module_name='PAAEngine',
                        function_name='_is_paa_eligible',
                        affects_compliance=True,
                        compliance_standards_impacted=['IFRS17_PAA_ELIGIBILITY'],
                        compliance_impact=f"PAA eligibility warning may affect measurement model selection: {warning.get('message', '')}",
                        resolution_status='OPEN',
                        created_by=self.valuation_run.created_by,
                        updated_by=self.valuation_run.updated_by
                    )

                logger.info(f"Stored {len(self.paa_eligibility_warnings)} PAA eligibility warnings to database")

        except Exception as e:
            logger.error(f"Failed to store PAA eligibility warnings: {str(e)}", exc_info=True)
            # Don't raise exception as this is not critical to the calculation process
            self._add_error(
                error_type='SYSTEM',
                severity='MEDIUM',
                message=f"Failed to store PAA eligibility warnings: {str(e)}",
                component='PAAEngine',
                affects_compliance=False
            )

    def _store_engine_specific_results(self):
        """Store PAA-specific calculation results."""
        try:
            with transaction.atomic():
                # Store PAA eligibility warnings first
                self._store_paa_eligibility_warnings()
                
                # Store PAA results
                for paa_result in self.paa_results:
                    paa_result.save()

                # Store cohort group results
                for cohort_result in self.cohort_group_results:
                    cohort_result.save()

                logger.info(
                    f"Stored {len(self.paa_results)} PAA results and "
                    f"{len(self.cohort_group_results)} cohort group results"
                )

        except Exception as e:
            logger.error(f"PAA result storage failed: {str(e)}", exc_info=True)
            self._add_error(
                error_type='SYSTEM',
                severity='CRITICAL',
                message=f"PAA result storage failed: {str(e)}",
                component='ResultStorage',
                affects_compliance=True
            )
