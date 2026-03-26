"""
Variable Fee Approach (VFA) Calculation Engine for IFRS 17.
Implements the VFA approach for contracts with direct participation features.
"""

import logging
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional

from django.db import transaction

from insurance_contracts.models import InsuranceContract
from tenants.models import Tenant
from valuations.models import ValuationRun, ContractValuationResult
from .base_engine import CalculationEngine

logger = logging.getLogger(__name__)


class VFAEngine(CalculationEngine):
    """Variable Fee Approach calculation engine for IFRS 17."""

    def __init__(self, valuation_run: ValuationRun, tenant: Tenant):
        """Initialize the VFA calculation engine."""
        super().__init__(valuation_run, tenant)
        self.contract_results: List[ContractValuationResult] = []

    def _execute_calculations(self) -> bool:
        """Execute VFA calculations for all contracts."""
        try:
            logger.info(f"Starting VFA calculations for valuation run {self.valuation_run.id}")
            
            # Update status
            self.valuation_run.status = 'RUNNING'
            self.valuation_run.save()

            # Get contracts to process
            contracts = self._get_contracts_to_process()
            total_contracts = len(contracts)
            
            if total_contracts == 0:
                self._add_error(
                    error_type='DATA_VALIDATION',
                    severity='CRITICAL',
                    message='No contracts found for VFA calculation',
                    component='VFAEngine',
                    affects_compliance=True
                )
                return False

            logger.info(f"Processing {total_contracts} contracts with VFA")

            # Process each contract
            for i, contract in enumerate(contracts):
                try:
                    # Calculate VFA results for this contract
                    result = self._calculate_vfa_for_contract(contract)
                    
                    if result:
                        self.contract_results.append(result)
                        # Increment processed contracts counter
                        self.contracts_processed += 1
                    
                    # Update progress
                    progress = Decimal((i + 1) / total_contracts * 100).quantize(
                        Decimal('0.01'), rounding=ROUND_HALF_UP
                    )
                    self.valuation_run.progress_percentage = progress
                    self.valuation_run.total_contracts_processed = i + 1
                    self.valuation_run.save()

                except Exception as e:
                    logger.error(f"VFA calculation failed for contract {contract.id}: {str(e)}")
                    self._add_error(
                        error_type='CALCULATION',
                        severity='HIGH',
                        message=f"VFA calculation failed for contract {contract.contract_number}: {str(e)}",
                        component='VFAEngine',
                        contract_id=contract.id,
                        affects_compliance=True
                    )

            logger.info(f"VFA calculations completed. Processed {len(self.contract_results)} contracts successfully")
            return True

        except Exception as e:
            logger.error(f"VFA calculation execution failed: {str(e)}", exc_info=True)
            self._add_error(
                error_type='SYSTEM',
                severity='CRITICAL',
                message=f"VFA calculation execution failed: {str(e)}",
                component='VFAEngine',
                affects_compliance=True
            )
            return False

    def _calculate_vfa_for_contract(self, contract: InsuranceContract) -> Optional[ContractValuationResult]:
        """Calculate VFA results for a single contract."""
        try:
            # Basic VFA calculation - this is a simplified implementation
            # In a real system, this would involve complex actuarial calculations
            # with direct participation features
            
            # Calculate present value of premiums
            pv_premiums = self._calculate_pv_premiums(contract)
            
            # Calculate present value of benefits and expenses
            pv_benefits = self._calculate_pv_benefits(contract)
            pv_expenses = self._calculate_pv_expenses(contract)
            
            # Calculate risk adjustment
            risk_adjustment = self._calculate_risk_adjustment(contract)
            
            # Calculate CSM (Contractual Service Margin) with VFA adjustments
            csm = self._calculate_vfa_csm(contract, pv_premiums, pv_benefits, pv_expenses, risk_adjustment)
            
            # Calculate total LRC (Liability for Remaining Coverage)
            total_lrc = pv_benefits + pv_expenses + risk_adjustment + csm
            
            # Create result object
            result = ContractValuationResult(
                valuation_run=self.valuation_run,
                contract=contract,
                total_lrc=total_lrc,
                closing_csm=csm,
                risk_adjustment=risk_adjustment,
                pv_premiums=pv_premiums,
                pv_benefits=pv_benefits,
                pv_expenses=pv_expenses,
                has_errors=False,
                created_by=self.valuation_run.created_by,
                updated_by=self.valuation_run.updated_by
            )
            
            return result

        except Exception as e:
            logger.error(f"VFA calculation failed for contract {contract.id}: {str(e)}")
            self._add_error(
                error_type='CALCULATION',
                severity='HIGH',
                message=f"VFA calculation failed for contract {contract.contract_number}: {str(e)}",
                component='VFAEngine',
                contract_id=contract.id,
                affects_compliance=True
            )
            return None

    def _calculate_pv_premiums(self, contract: InsuranceContract) -> Decimal:
        """Calculate present value of premiums for VFA contracts."""
        # Simplified calculation - in reality this would use discount curves
        # and detailed cash flow projections with participation features
        return contract.sum_assured * Decimal('0.06')  # 6% of sum assured as example

    def _calculate_pv_benefits(self, contract: InsuranceContract) -> Decimal:
        """Calculate present value of benefits for VFA contracts."""
        # Simplified calculation with participation features
        return contract.sum_assured * Decimal('0.80')  # 80% of sum assured as example

    def _calculate_pv_expenses(self, contract: InsuranceContract) -> Decimal:
        """Calculate present value of expenses for VFA contracts."""
        # Simplified calculation
        return contract.sum_assured * Decimal('0.07')  # 7% of sum assured as example

    def _calculate_risk_adjustment(self, contract: InsuranceContract) -> Decimal:
        """Calculate risk adjustment for VFA contracts."""
        # Simplified calculation
        return contract.sum_assured * Decimal('0.025')  # 2.5% of sum assured as example

    def _calculate_vfa_csm(self, contract: InsuranceContract, pv_premiums: Decimal, 
                          pv_benefits: Decimal, pv_expenses: Decimal, risk_adjustment: Decimal) -> Decimal:
        """Calculate Contractual Service Margin with VFA adjustments."""
        # CSM = PV Premiums - PV Benefits - PV Expenses - Risk Adjustment
        # VFA includes adjustments for changes in underlying items
        base_csm = pv_premiums - pv_benefits - pv_expenses - risk_adjustment
        
        # Add VFA-specific adjustments (simplified)
        vfa_adjustment = contract.sum_assured * Decimal('0.01')  # 1% adjustment for participation
        
        csm = base_csm + vfa_adjustment
        return max(csm, Decimal('0'))

    def _get_contracts_to_process(self) -> List[InsuranceContract]:
        """Get contracts that should be processed with VFA."""
        if self.valuation_run.include_all_active_contracts:
            # Get all active contracts with VFA measurement model
            contracts = InsuranceContract.objects.filter(
                contract_status='ACTIVE',
                inception_date__lte=self.valuation_run.valuation_date,
                maturity_date__gt=self.valuation_run.valuation_date,
                product_type__measurement_model='VFA'
            ).select_related('product_type', 'business_unit')
        else:
            # Get contracts from selected cohort groups with VFA measurement model
            contracts = InsuranceContract.objects.filter(
                cohort_group__in=self.valuation_run.cohort_groups.all(),
                contract_status='ACTIVE',
                inception_date__lte=self.valuation_run.valuation_date,
                maturity_date__gt=self.valuation_run.valuation_date,
                product_type__measurement_model='VFA'
            ).select_related('product_type', 'business_unit', 'cohort_group')

        return list(contracts)

    def _store_engine_specific_results(self):
        """Store VFA-specific calculation results."""
        try:
            with transaction.atomic():
                # Store contract results
                for contract_result in self.contract_results:
                    contract_result.save()

        except Exception as e:
            logger.error(f"VFA result storage failed: {str(e)}", exc_info=True)
            self._add_error(
                error_type='SYSTEM',
                severity='CRITICAL',
                message=f"VFA result storage failed: {str(e)}",
                component='ResultStorage',
                affects_compliance=True
            )