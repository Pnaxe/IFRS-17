# """
# Base Calculation Engine for IFRS 17 valuation calculations.
#
# This module provides the foundation for all measurement model calculation engines.
# It handles common functionality like data validation, error handling, and result storage.
# """
#
# import logging
# from decimal import Decimal
# from typing import Dict, List, Any
#
# from django.db import transaction
# from django.db.models import Q
# from django.utils import timezone
#
# from core.models import PAAConfiguration
# from insurance_contracts.models import Claim
# from insurance_contracts.models import InsuranceContract
# from tenants.models import Tenant
# from valuations.models import ValuationRun, ValuationError
#
# logger = logging.getLogger('ifrs17_multitenant')
#
#
# class CalculationEngine:
#     """Base calculation engine for IFRS 17 valuation calculations."""
#
#     def __init__(self, valuation_run: ValuationRun, tenant: Tenant):
#         """
#         Initialize the calculation engine with a valuation run.
#
#         Args:
#             valuation_run: The valuation run to process
#         """
#         self.valuation_run = valuation_run
#         # Get tenant from django-tenants context instead of business_unit
#         # from django.db import connection
#         self.tenant = tenant
#         self.errors: List[Dict[str, Any]] = []
#         self.results: List[Dict[str, Any]] = []
#         self.contracts_processed = 0
#
#     def execute_valuation(self) -> bool:
#         """
#         Execute the complete valuation process.
#
#         Returns:
#             bool: True if successful, False otherwise
#         """
#         try:
#             # Update run status
#             self.valuation_run.status = 'INITIALIZING'
#             self.valuation_run.save()
#
#             # Load data
#             if not self._load_data():
#                 return False
#             logger.debug(f"Successfully loaded data for {self.valuation_run}")
#             # Validate data
#             if not self._validate_data():
#                 return False
#
#             # Execute calculations
#             if not self._execute_calculations():
#                 return False
#
#             # Store results
#             if not self._store_results():
#                 return False
#
#             # Finalize run
#             self.valuation_run.status = 'COMPLETED'
#             self.valuation_run.end_time = timezone.now()
#             self.valuation_run.save()
#
#             return True
#         except Exception as e:
#             logger.error(f"Valuation execution failed: {str(e)}", exc_info=True)
#             self._add_error(
#                 error_type='SYSTEM',
#                 severity='CRITICAL',
#                 message=f"Valuation execution failed: {str(e)}",
#                 component='CalculationEngine',
#                 affects_compliance=True
#             )
#
#             self.valuation_run.status = 'FAILED'
#             self.valuation_run.end_time = timezone.now()
#             self.valuation_run.save()
#
#             return False
#
#     def _load_data(self) -> bool:
#         """Load data including run-off contracts (matured but with outstanding liabilities)."""
#         logger.debug(f"Loading data from {self.valuation_run}")
#         try:
#
#             # Main filter for active contracts as of valuation date
#             active_contracts_filter = Q(
#                 contract_status='ACTIVE',
#                 inception_date__lte=self.valuation_run.valuation_date,
#                 maturity_date__gte=self.valuation_run.valuation_date
#             )
#
#             # Additional filter for run-off contracts (matured but may have outstanding claims)
#             runoff_contracts_filter = Q(
#                 contract_status__in=['LAPSED', 'SURRENDERED'],
#                 inception_date__lte=self.valuation_run.valuation_date,
#                 maturity_date__lt=self.valuation_run.valuation_date
#             )
#
#             self.contracts = InsuranceContract.objects.filter(
#                 Q(product_type__product_line__business_unit=self.valuation_run.business_unit) &
#                 (active_contracts_filter | runoff_contracts_filter)
#             ).select_related('product_type', 'cohort_group')
#
#             # Load claims for these contracts
#             contract_ids = self.contracts.values_list('id', flat=True)
#             self.claims = Claim.objects.filter(
#                 contract_id__in=contract_ids,
#                 claim_date__lte=self.valuation_run.valuation_date
#             )
#
#             # Track which contracts are in run-off
#             self.runoff_contracts = set(
#                 self.contracts.filter(maturity_date__lt=self.valuation_run.valuation_date)
#                 .values_list('id', flat=True)
#             )
#
#             # Load PAA configuration
#             self.paa_config = PAAConfiguration.objects.first()
#
#
#             if not self.paa_config:
#                 logger.error(f"Data loading failed: PAA Configurations are not set", exc_info=True)
#                 self._add_error(
#                     error_type='SYSTEM',
#                     severity='CRITICAL',
#                     message=f"Data loading failed: PAA Configurations are not set",
#                     component='DataLoading',
#                     affects_compliance=True
#                 )
#                 return False
#             return True
#
#         except Exception as e:
#             logger.error(f"Data loading failed: {str(e)}", exc_info=True)
#             self._add_error(
#                 error_type='SYSTEM',
#                 severity='CRITICAL',
#                 message=f"Data loading failed: {str(e)}",
#                 component='DataLoading',
#                 affects_compliance=True
#             )
#             return False
#
#     def _validate_data(self) -> bool:
#         """Validate loaded data for calculations."""
#         logger.debug(f"Validating data from {self.valuation_run}")
#         try:
#             # Check if we have contracts to process
#             if not self.contracts.exists():
#                 self._add_error(
#                     error_type='DATA_QUALITY',
#                     severity='MEDIUM',
#                     message="No active contracts found for valuation",
#                     component='DataValidation',
#                     affects_compliance=False
#                 )
#                 return False
#
#             # Validate contract data
#             for contract in self.contracts:
#                 self._validate_contract(contract)
#
#             # Validate claim data
#             for claim in self.claims:
#                 self._validate_claim(claim)
#
#             return len(self.errors) == 0
#
#         except Exception as e:
#             logger.error(f"Data validation failed: {str(e)}", exc_info=True)
#             self._add_error(
#                 error_type='SYSTEM',
#                 severity='CRITICAL',
#                 message=f"Data validation failed: {str(e)}",
#                 component='DataValidation',
#                 affects_compliance=True
#             )
#             return False
#
#     # def _validate_contract(self, contract: InsuranceContract):
#     #     """Validate individual contract data."""
#     #     # Basic validation - can be extended by specific engines
#     #     if contract.cohort_group.product_type.measurement_model == "GMM" and (not contract.sum_assured or contract.sum_assured <= Decimal('0')):
#     #         self._add_error(
#     #             error_type='DATA_QUALITY',
#     #             severity='MEDIUM',
#     #             message=f"Contract {contract.contract_number} has invalid sum assured",
#     #             component='ContractValidation',
#     #             contract_id=contract.id,
#     #             affects_compliance=False
#     #         )
#
#     def _validate_contract(self, contract: InsuranceContract):
#         """Validate individual contract data with valuation date considerations."""
#         validation_errors = []
#
#         # Basic validation
#         if contract.product_type.measurement_model == "GMM" and (
#                 not contract.sum_assured or contract.sum_assured <= Decimal('0')):
#             validation_errors.append("invalid sum assured")
#
#         # Valuation date specific validations
#         if contract.inception_date and contract.inception_date > self.valuation_run.valuation_date:
#             validation_errors.append(
#                 f"contract inception date ({contract.inception_date}) is after valuation date ({self.valuation_run.valuation_date})")
#
#         if contract.maturity_date and contract.maturity_date < self.valuation_run.valuation_date:
#             validation_errors.append(
#                 f"contract maturity date ({contract.maturity_date}) is before valuation date ({self.valuation_run.valuation_date})")
#
#         # Log validation errors if any
#         if validation_errors:
#             error_message = f"Contract {contract.contract_number} validation failed: {', '.join(validation_errors)}"
#             self._add_error(
#                 error_type='DATA_QUALITY',
#                 severity='MEDIUM',
#                 message=error_message,
#                 component='ContractValidation',
#                 contract_id=contract.id,
#                 affects_compliance=False
#             )
#
#     # def _validate_claim(self, claim: Claim):
#     #     """Validate individual claim data."""
#     #     # Basic validation - can be extended by specific engines
#     #     if not claim.claim_amount or claim.claim_amount <= Decimal('0'):
#     #         self._add_error(
#     #             error_type='DATA_QUALITY',
#     #             severity='MEDIUM',
#     #             message=f"Claim {claim.claim_id} has invalid claim amount",
#     #             component='ClaimValidation',
#     #             claim_id=claim.id,
#     #             affects_compliance=False
#     #         )
#
#     def _validate_claim(self, claim: Claim):
#         """Validate individual claim data with valuation date considerations."""
#         validation_errors = []
#
#         # Basic validation
#         if not claim.claim_amount or claim.claim_amount <= Decimal('0'):
#             validation_errors.append("invalid claim amount")
#
#         # Valuation date specific validation
#         if claim.claim_date > self.valuation_run.valuation_date:
#             validation_errors.append(
#                 f"claim date ({claim.claim_date}) is after valuation date ({self.valuation_run.valuation_date})")
#
#         # Log validation errors if any
#         if validation_errors:
#             error_message = f"Claim {claim.claim_id} validation failed: {', '.join(validation_errors)}"
#             self._add_error(
#                 error_type='DATA_QUALITY',
#                 severity='MEDIUM',
#                 message=error_message,
#                 component='ClaimValidation',
#                 claim_id=claim.id,
#                 affects_compliance=False
#             )
#
#     def _execute_calculations(self) -> bool:
#         """Execute the actual valuation calculations."""
#         # This should be implemented by specific measurement model engines
#         raise NotImplementedError("Subclasses must implement _execute_calculations")
#
#     def _store_results(self) -> bool:
#         """Store calculation results in database."""
#         try:
#             with transaction.atomic():
#                 # Errors are now saved immediately in _add_error method
#                 # Only store engine-specific results here
#                 self._store_engine_specific_results()
#
#             return True
#
#         except Exception as e:
#             logger.error(f"Result storage failed: {str(e)}", exc_info=True)
#             self._add_error(
#                 error_type='SYSTEM',
#                 severity='CRITICAL',
#                 message=f"Result storage failed: {str(e)}",
#                 component='ResultStorage',
#                 affects_compliance=True
#             )
#             return False
#
#     def _store_engine_specific_results(self):
#         """Store engine-specific calculation results."""
#         # To be implemented by specific engines
#         pass
#
#     def _add_error(self, **kwargs):
#         """Add an error and save it immediately to the ValuationError model."""
#         try:
#             # Extract contract_id if provided and get the contract object
#             contract = None
#             if 'contract_id' in kwargs:
#                 contract_id = kwargs.pop('contract_id')
#                 try:
#                     contract = InsuranceContract.objects.get(id=contract_id)
#                 except InsuranceContract.DoesNotExist:
#                     logger.warning(f"Contract with ID {contract_id} not found")
#
#             # Map common field names to ValuationError model fields
#             if 'message' in kwargs:
#                 kwargs['error_message'] = kwargs.pop('message')
#             if 'component' in kwargs:
#                 kwargs['module_name'] = kwargs.pop('component')
#
#             # Set default values for required fields if not provided
#             if 'error_code' not in kwargs:
#                 kwargs['error_code'] = kwargs.get('error_type', 'UNKNOWN')
#             if 'error_message' not in kwargs:
#                 kwargs['error_message'] = 'Unknown error occurred'
#             if 'severity' not in kwargs:
#                 kwargs['severity'] = 'ERROR'
#
#             # Prepare error data for ValuationError model
#             error_data = {
#                 'valuation_run': self.valuation_run,
#                 'contract': contract,
#                 'created_by': self.valuation_run.created_by,
#                 'updated_by': self.valuation_run.updated_by,
#                 'resolution_status': 'OPEN',
#                 **kwargs
#             }
#
#             # Save error immediately to database
#             ValuationError.objects.create(**error_data)
#
#             # Also keep in memory list for backward compatibility (with original field names)
#             memory_error = {
#                 'created_by': self.valuation_run.created_by,
#                 'updated_by': self.valuation_run.updated_by,
#                 'resolution_status': 'OPEN',
#             }
#             # Restore original field names for backward compatibility
#             if 'error_message' in kwargs:
#                 memory_error['message'] = kwargs['error_message']
#             if 'module_name' in kwargs:
#                 memory_error['component'] = kwargs['module_name']
#             # Add other fields
#             for key, value in kwargs.items():
#                 if key not in ['error_message', 'module_name']:
#                     memory_error[key] = value
#
#             self.errors.append(memory_error)
#
#         except Exception as e:
#             logger.error(f"Failed to save error to database: {str(e)}", exc_info=True)
#             # Fallback to memory-only storage
#             error_data = {
#                 'created_by': self.valuation_run.created_by,
#                 'updated_by': self.valuation_run.updated_by,
#                 'resolution_status': 'OPEN',
#                 **kwargs
#             }
#             self.errors.append(error_data)
#
#     def _add_result(self, **kwargs):
#         """Add a result to the results list."""
#         result_data = {
#             'valuation_run': self.valuation_run,
#             'created_by': self.valuation_run.created_by,
#             'updated_by': self.valuation_run.updated_by,
#             **kwargs
#         }
#         self.results.append(result_data)


"""
Base Calculation Engine for IFRS 17 valuation calculations.

This module provides the foundation for all measurement model calculation engines.
It handles common functionality like data validation, error handling, and result storage.

CORRECTED VERSION - Uses cohort_group.measurement_model and proper cohort filtering
"""

import logging
from decimal import Decimal
from typing import Dict, List, Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.models import PAAConfiguration
from insurance_contracts.models import Claim
from insurance_contracts.models import InsuranceContract
from tenants.models import Tenant
from valuations.models import ValuationRun, ValuationError

logger = logging.getLogger('ifrs17_multitenant')


class CalculationEngine:
    """Base calculation engine for IFRS 17 valuation calculations."""

    def __init__(self, valuation_run: ValuationRun, tenant: Tenant):
        """
        Initialize the calculation engine with a valuation run.

        Args:
            valuation_run: The valuation run to process
            tenant: The tenant context for multi-tenancy
        """
        self.valuation_run = valuation_run
        self.tenant = tenant
        self.errors: List[Dict[str, Any]] = []
        self.results: List[Dict[str, Any]] = []
        self.contracts_processed = 0

    def execute_valuation(self) -> bool:
        """
        Execute the complete valuation process.

        Returns:
            bool: True if successful, False otherwise
        """
        try:
            # Update run status
            self.valuation_run.status = 'INITIALIZING'
            self.valuation_run.save()

            # Load data
            if not self._load_data():
                return False
            logger.info(f"Successfully loaded {self.contracts.count()} contracts for {self.valuation_run}")

            # Validate data
            if not self._validate_data():
                return False

            # Execute calculations
            if not self._execute_calculations():
                return False

            # Store results
            if not self._store_results():
                return False

            # Finalize run
            self.valuation_run.status = 'COMPLETED'
            self.valuation_run.end_time = timezone.now()
            self.valuation_run.save()

            return True

        except Exception as e:
            logger.error(f"Valuation execution failed: {str(e)}", exc_info=True)
            self._add_error(
                error_type='SYSTEM',
                severity='CRITICAL',
                message=f"Valuation execution failed: {str(e)}",
                component='CalculationEngine',
                affects_compliance=True
            )

            self.valuation_run.status = 'FAILED'
            self.valuation_run.end_time = timezone.now()
            self.valuation_run.save()

            return False

    def _load_data(self) -> bool:
        """
        Load data including run-off contracts (matured but with outstanding liabilities).
        
        Uses measurement period to filter contracts that fall within the period.
        CORRECTED: Properly filters by cohort groups when specified.
        """
        logger.debug(f"Loading data for {self.valuation_run}")
        try:
            # Get measurement period dates
            measurement_period = self.valuation_run.measurement_period
            if measurement_period:
                period_start = measurement_period.start_date
                period_end = measurement_period.end_date
                logger.info(f"Using measurement period: {period_start} to {period_end}")
            else:
                # Fallback to valuation date if no measurement period
                period_start = self.valuation_run.valuation_date
                period_end = self.valuation_run.valuation_date
                logger.warning("No measurement period found, using valuation date")

            # Main filter for active contracts that fall within the measurement period
            # Include contracts that are active during any part of the measurement period
            active_contracts_filter = Q(
                contract_status='ACTIVE',
                inception_date__lte=period_end,  # Contract started before or during period
                # Contract is still active (no maturity or maturity after period start)
            ) & (Q(maturity_date__isnull=True) | Q(maturity_date__gte=period_start))

            # Additional filter for run-off contracts (matured but may have outstanding claims)
            # Include contracts that matured during or before the measurement period
            runoff_contracts_filter = Q(
                contract_status__in=['MATURED', 'LAPSED', 'SURRENDERED'],
                inception_date__lte=period_end,
                maturity_date__gte=period_start  # Matured during or after period start
            )

            # Base query with business unit filter
            base_query = Q(
                product_type__product_line__business_unit=self.valuation_run.business_unit,
                cohort_group__isnull=False  # Ensure contracts have cohort groups
            )

            # CORRECTED: Add cohort group filter if not including all contracts
            if not self.valuation_run.include_all_active_contracts:
                if self.valuation_run.cohort_groups.exists():
                    base_query &= Q(cohort_group__in=self.valuation_run.cohort_groups.all())
                    logger.info(
                        f"Filtering by {self.valuation_run.cohort_groups.count()} selected cohort groups"
                    )
                else:
                    logger.error(
                        "No cohort groups selected but include_all_active_contracts is False"
                    )
                    self._add_error(
                        error_type='DATA_QUALITY',
                        severity='CRITICAL',
                        message="No cohort groups selected for valuation",
                        component='DataLoading',
                        affects_compliance=True
                    )
                    return False

            # Execute query with proper select_related for performance
            self.contracts = InsuranceContract.objects.filter(
                base_query & (active_contracts_filter | runoff_contracts_filter)
            ).select_related(
                'product_type',
                'product_type__product_line',
                'product_type__portfolio',
                'cohort_group',
                'cohort_group__portfolio',
                'contract_currency'
            ).prefetch_related(
                'premium_payments',
                'claims'
            )

            # Log loading results
            total_contracts = self.contracts.count()
            if total_contracts == 0:
                logger.warning(
                    f"No contracts found for valuation run {self.valuation_run.id}. "
                    f"Check cohort group selection and contract status filters."
                )
                self._add_error(
                    error_type='DATA_QUALITY',
                    severity='MEDIUM',
                    message="No active contracts found for valuation",
                    component='DataLoading',
                    affects_compliance=False
                )
                return False

            logger.info(f"Loaded {total_contracts} contracts for valuation")

            # Load claims for these contracts within the measurement period
            contract_ids = self.contracts.values_list('id', flat=True)
            self.claims = Claim.objects.filter(
                contract_id__in=contract_ids,
                claim_date__lte=period_end  # Use measurement period end date
            ).select_related('contract')

            logger.info(f"Loaded {self.claims.count()} claims for valuation")

            # Track which contracts are in run-off (matured before measurement period end)
            self.runoff_contracts = set(
                self.contracts.filter(
                    maturity_date__lt=period_end
                ).values_list('id', flat=True)
            )

            if self.runoff_contracts:
                logger.info(f"{len(self.runoff_contracts)} contracts are in run-off")

            # Load PAA configuration
            self.paa_config = PAAConfiguration.objects.first()

            if not self.paa_config:
                logger.error("PAA Configurations are not set")
                self._add_error(
                    error_type='SYSTEM',
                    severity='CRITICAL',
                    message="PAA Configurations are not set",
                    component='DataLoading',
                    affects_compliance=True
                )
                return False

            logger.info("Successfully loaded PAA configuration")
            return True

        except Exception as e:
            logger.error(f"Data loading failed: {str(e)}", exc_info=True)
            self._add_error(
                error_type='SYSTEM',
                severity='CRITICAL',
                message=f"Data loading failed: {str(e)}",
                component='DataLoading',
                affects_compliance=True
            )
            return False

    def _validate_data(self) -> bool:
        """Validate loaded data for calculations."""
        logger.debug(f"Validating data for {self.valuation_run}")
        try:
            # Check if we have contracts to process
            if not self.contracts.exists():
                self._add_error(
                    error_type='DATA_QUALITY',
                    severity='MEDIUM',
                    message="No active contracts found for valuation",
                    component='DataValidation',
                    affects_compliance=False
                )
                return False

            # Validate contract data
            contracts_with_errors = 0
            for contract in self.contracts:
                had_errors_before = len(self.errors)
                self._validate_contract(contract)
                if len(self.errors) > had_errors_before:
                    contracts_with_errors += 1

            if contracts_with_errors > 0:
                logger.warning(
                    f"{contracts_with_errors} contracts have validation errors out of "
                    f"{self.contracts.count()} total contracts"
                )

            # Validate claim data
            claims_with_errors = 0
            for claim in self.claims:
                had_errors_before = len(self.errors)
                self._validate_claim(claim)
                if len(self.errors) > had_errors_before:
                    claims_with_errors += 1

            if claims_with_errors > 0:
                logger.warning(
                    f"{claims_with_errors} claims have validation errors out of "
                    f"{self.claims.count()} total claims"
                )

            # Allow processing to continue even with some validation errors
            # Critical errors would have returned False already
            logger.info("Data validation completed")
            return True

        except Exception as e:
            logger.error(f"Data validation failed: {str(e)}", exc_info=True)
            self._add_error(
                error_type='SYSTEM',
                severity='CRITICAL',
                message=f"Data validation failed: {str(e)}",
                component='DataValidation',
                affects_compliance=True
            )
            return False

    def _validate_contract(self, contract: InsuranceContract):
        """
        Validate individual contract data with valuation date considerations.

        CORRECTED: Uses cohort_group.measurement_model instead of product_type.measurement_model
        """
        validation_errors = []

        # Get measurement model from cohort group (IFRS 17 compliant)
        measurement_model = None
        if contract.cohort_group:
            measurement_model = contract.cohort_group.measurement_model

        if not measurement_model:
            # Fallback to product type (not IFRS 17 compliant, but prevents processing failure)
            if contract.product_type:
                measurement_model = contract.product_type.measurement_model
                logger.warning(
                    f"Contract {contract.contract_number} has no cohort group with measurement model, "
                    f"using product type measurement model as fallback. This is not IFRS 17 compliant."
                )
            else:
                validation_errors.append("no measurement model available (missing cohort group)")

        # GMM/VFA require sum assured
        if measurement_model in ["GMM", "VFA"]:
            if not contract.sum_assured or contract.sum_assured <= Decimal('0'):
                validation_errors.append(
                    f"invalid or missing sum assured for {measurement_model} contract"
                )

        # Valuation date specific validations
        if contract.inception_date and contract.inception_date > self.valuation_run.valuation_date:
            validation_errors.append(
                f"contract inception date ({contract.inception_date}) is after "
                f"valuation date ({self.valuation_run.valuation_date})"
            )

        # For active contracts, validate against measurement period if available
        measurement_period = self.valuation_run.measurement_period
        if measurement_period and contract.contract_status == 'ACTIVE':
            # Contract should have some overlap with measurement period
            if (contract.maturity_date and 
                contract.maturity_date < measurement_period.start_date):
                validation_errors.append(
                    f"active contract maturity date ({contract.maturity_date}) is before "
                    f"measurement period start ({measurement_period.start_date})"
                )
            if contract.inception_date > measurement_period.end_date:
                validation_errors.append(
                    f"contract inception date ({contract.inception_date}) is after "
                    f"measurement period end ({measurement_period.end_date})"
                )
        elif (contract.contract_status == 'ACTIVE' and
                contract.maturity_date and
                contract.maturity_date < self.valuation_run.valuation_date):
            # Fallback to valuation date validation if no measurement period
            validation_errors.append(
                f"active contract maturity date ({contract.maturity_date}) is before "
                f"valuation date ({self.valuation_run.valuation_date})"
            )

        # Validate premium exists for PAA contracts
        if measurement_model == 'PAA':
            if not contract.modal_premium or contract.modal_premium <= Decimal('0'):
                validation_errors.append("missing or invalid premium for PAA contract")

        # Validate cohort group relationship
        if not contract.cohort_group:
            validation_errors.append(
                "contract not assigned to cohort group (required for IFRS 17 compliance)"
            )
        elif contract.cohort_group.issue_year != contract.inception_date.year:
            validation_errors.append(
                f"cohort issue year ({contract.cohort_group.issue_year}) does not match "
                f"contract inception year ({contract.inception_date.year})"
            )

        # Log validation errors if any
        if validation_errors:
            error_message = (
                f"Contract {contract.contract_number} validation failed: "
                f"{'; '.join(validation_errors)}"
            )
            self._add_error(
                error_type='DATA_QUALITY',
                severity='MEDIUM',
                message=error_message,
                component='ContractValidation',
                contract_id=contract.id,
                affects_compliance=not contract.cohort_group  # Missing cohort affects compliance
            )

    def _validate_claim(self, claim: Claim):
        """Validate individual claim data with valuation date considerations."""
        validation_errors = []

        # Basic validation
        if not claim.claim_amount or claim.claim_amount <= Decimal('0'):
            validation_errors.append("invalid or missing claim amount")

        # Valuation date specific validation
        if claim.claim_date > self.valuation_run.valuation_date:
            validation_errors.append(
                f"claim date ({claim.claim_date}) is after "
                f"valuation date ({self.valuation_run.valuation_date})"
            )

        # Validate claim belongs to a contract in scope
        if not hasattr(claim, 'contract') or not claim.contract:
            validation_errors.append("claim not linked to a contract")

        # Log validation errors if any
        if validation_errors:
            error_message = (
                f"Claim {claim.claim_id} validation failed: "
                f"{'; '.join(validation_errors)}"
            )
            self._add_error(
                error_type='DATA_QUALITY',
                severity='MEDIUM',
                message=error_message,
                component='ClaimValidation',
                claim_id=claim.id,
                affects_compliance=False
            )

    def _execute_calculations(self) -> bool:
        """Execute the actual valuation calculations."""
        # This should be implemented by specific measurement model engines
        raise NotImplementedError("Subclasses must implement _execute_calculations")

    def _store_results(self) -> bool:
        """Store calculation results in database."""
        try:
            with transaction.atomic():
                # Errors are now saved immediately in _add_error method
                # Only store engine-specific results here
                self._store_engine_specific_results()

            logger.info(f"Successfully stored results for {self.contracts_processed} contracts")
            return True

        except Exception as e:
            logger.error(f"Result storage failed: {str(e)}", exc_info=True)
            self._add_error(
                error_type='SYSTEM',
                severity='CRITICAL',
                message=f"Result storage failed: {str(e)}",
                component='ResultStorage',
                affects_compliance=True
            )
            return False

    def _store_engine_specific_results(self):
        """Store engine-specific calculation results."""
        # To be implemented by specific engines
        pass

    def _add_error(self, **kwargs):
        """Add an error and save it immediately to the ValuationError model."""
        try:
            # Extract contract_id if provided and get the contract object
            contract = None
            if 'contract_id' in kwargs:
                contract_id = kwargs.pop('contract_id')
                try:
                    contract = InsuranceContract.objects.get(id=contract_id)
                except InsuranceContract.DoesNotExist:
                    logger.warning(f"Contract with ID {contract_id} not found")

            # Map common field names to ValuationError model fields
            if 'message' in kwargs:
                kwargs['error_message'] = kwargs.pop('message')
            if 'component' in kwargs:
                kwargs['module_name'] = kwargs.pop('component')

            # Set default values for required fields if not provided
            if 'error_code' not in kwargs:
                kwargs['error_code'] = kwargs.get('error_type', 'UNKNOWN')
            if 'error_message' not in kwargs:
                kwargs['error_message'] = 'Unknown error occurred'
            if 'severity' not in kwargs:
                kwargs['severity'] = 'ERROR'

            # Prepare error data for ValuationError model
            error_data = {
                'valuation_run': self.valuation_run,
                'contract': contract,
                'created_by': self.valuation_run.created_by,
                'updated_by': self.valuation_run.updated_by,
                'resolution_status': 'OPEN',
                **kwargs
            }

            # Save error immediately to database
            ValuationError.objects.create(**error_data)

            # Also keep in memory list for backward compatibility
            memory_error = {
                'created_by': self.valuation_run.created_by,
                'updated_by': self.valuation_run.updated_by,
                'resolution_status': 'OPEN',
            }
            # Restore original field names for backward compatibility
            if 'error_message' in kwargs:
                memory_error['message'] = kwargs['error_message']
            if 'module_name' in kwargs:
                memory_error['component'] = kwargs['module_name']
            # Add other fields
            for key, value in kwargs.items():
                if key not in ['error_message', 'module_name']:
                    memory_error[key] = value

            self.errors.append(memory_error)

        except Exception as e:
            logger.error(f"Failed to save error to database: {str(e)}", exc_info=True)
            # Fallback to memory-only storage
            error_data = {
                'created_by': self.valuation_run.created_by,
                'updated_by': self.valuation_run.updated_by,
                'resolution_status': 'OPEN',
                **kwargs
            }
            self.errors.append(error_data)

    def _add_result(self, **kwargs):
        """Add a result to the results list."""
        result_data = {
            'valuation_run': self.valuation_run,
            'created_by': self.valuation_run.created_by,
            'updated_by': self.valuation_run.updated_by,
            **kwargs
        }
        self.results.append(result_data)
