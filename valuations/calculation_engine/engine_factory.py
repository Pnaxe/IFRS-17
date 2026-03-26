"""
Engine Factory for IFRS 17 Calculation Engines.
Provides a factory pattern for creating appropriate calculation engines based on measurement model.

CORRECTED VERSION - Uses cohort_group.measurement_model instead of product_type.measurement_model
"""

import logging
from typing import Set, List, Dict

from tenants.models import Tenant
from valuations.models import ValuationRun
from insurance_contracts.models import InsuranceContract, CohortGroup
from .base_engine import CalculationEngine
from .paa_engine import PAAEngine
from .gmm_engine import GMMEngine
from .vfa_engine import VFAEngine

logger = logging.getLogger('ifrs17_multitenant')


class EngineFactory:
    """Factory class for creating IFRS 17 calculation engines."""

    @staticmethod
    def create_engine(measurement_model: str, valuation_run: ValuationRun, tenant: Tenant) -> CalculationEngine:
        """
        Create an appropriate calculation engine based on the measurement model.

        Args:
            measurement_model: The measurement model code ('PAA', 'GMM', 'VFA')
            valuation_run: The valuation run instance
            tenant: The tenant instance

        Returns:
            CalculationEngine: An instance of the appropriate calculation engine

        Raises:
            ValueError: If the measurement model is not supported
        """
        # Map measurement models to their corresponding engine classes
        engine_map = {
            'PAA': PAAEngine,
            'GMM': GMMEngine,
            'VFA': VFAEngine,
        }

        if measurement_model not in engine_map:
            supported_models = ', '.join(engine_map.keys())
            raise ValueError(
                f"Unsupported measurement model '{measurement_model}'. "
                f"Supported models are: {supported_models}"
            )

        engine_class = engine_map[measurement_model]
        logger.info(f"Creating {engine_class.__name__} for measurement model {measurement_model}")

        return engine_class(valuation_run, tenant)

    @staticmethod
    def get_supported_measurement_models() -> Set[str]:
        """
        Get the set of supported measurement models.

        Returns:
            Set[str]: Set of supported measurement model codes
        """
        return {'PAA', 'GMM', 'VFA'}

    @staticmethod
    def validate_measurement_model(measurement_model: str) -> bool:
        """
        Validate if a measurement model is supported.

        Args:
            measurement_model: The measurement model code to validate

        Returns:
            bool: True if supported, False otherwise
        """
        return measurement_model in EngineFactory.get_supported_measurement_models()

    @staticmethod
    def get_required_measurement_models(valuation_run: ValuationRun) -> Set[str]:
        """
        Determine which measurement models are required for a valuation run.

        CRITICAL: Uses cohort_group.measurement_model per IFRS 17 requirements,
        NOT product_type.measurement_model.

        Args:
            valuation_run: The valuation run instance

        Returns:
            Set[str]: Set of measurement model codes needed for this valuation run
        """
        try:
            if valuation_run.include_all_active_contracts:
                # Get measurement models from all active contracts via their cohort groups
                # CORRECTED: Query cohort_group__measurement_model instead of product_type__measurement_model
                measurement_models = InsuranceContract.objects.filter(
                    product_type__product_line__business_unit=valuation_run.business_unit,
                    contract_status='ACTIVE',
                    inception_date__lte=valuation_run.valuation_date,
                    maturity_date__gt=valuation_run.valuation_date,
                    cohort_group__isnull=False  # Ensure contract has cohort group
                ).values_list('cohort_group__measurement_model', flat=True).distinct()
            else:
                # Get measurement models from selected cohort groups
                # CORRECTED: Query cohort_group__measurement_model
                if not valuation_run.cohort_groups.exists():
                    logger.warning(f"No cohort groups selected for valuation run {valuation_run.id}")
                    return set()

                measurement_models = InsuranceContract.objects.filter(
                    cohort_group__in=valuation_run.cohort_groups.all(),
                    contract_status='ACTIVE',
                    inception_date__lte=valuation_run.valuation_date,
                    maturity_date__gt=valuation_run.valuation_date
                ).values_list('cohort_group__measurement_model', flat=True).distinct()

            # Filter out None values and return only supported models
            valid_models = {model for model in measurement_models
                            if model and EngineFactory.validate_measurement_model(model)}

            if not valid_models:
                logger.warning(
                    f"No valid measurement models found for valuation run {valuation_run.id}. "
                    f"This may indicate contracts without cohort groups or unsupported measurement models."
                )
            else:
                logger.info(f"Required measurement models for valuation run {valuation_run.id}: {valid_models}")

            return valid_models

        except Exception as e:
            logger.error(f"Failed to determine required measurement models: {str(e)}", exc_info=True)
            return set()

    @staticmethod
    def get_cohort_groups_by_measurement_model(valuation_run: ValuationRun, measurement_model: str) -> List[
        CohortGroup]:
        """
        Get cohort groups for a specific measurement model.

        This is useful for processing contracts by measurement model and cohort.

        Args:
            valuation_run: The valuation run instance
            measurement_model: The measurement model code ('PAA', 'GMM', 'VFA')

        Returns:
            List[CohortGroup]: List of cohort groups using the specified measurement model
        """
        try:
            if valuation_run.include_all_active_contracts:
                # Get all cohort groups with this measurement model
                cohort_groups = CohortGroup.objects.filter(
                    portfolio__product_types__product_line__business_unit=valuation_run.business_unit,
                    measurement_model=measurement_model,
                    contracts__contract_status='ACTIVE',
                    contracts__inception_date__lte=valuation_run.valuation_date,
                    contracts__maturity_date__gt=valuation_run.valuation_date
                ).distinct()
            else:
                # Get only selected cohort groups with this measurement model
                cohort_groups = valuation_run.cohort_groups.filter(
                    measurement_model=measurement_model
                )

            logger.info(
                f"Found {cohort_groups.count()} cohort groups with measurement model "
                f"{measurement_model} for valuation run {valuation_run.id}"
            )

            return list(cohort_groups)

        except Exception as e:
            logger.error(
                f"Failed to get cohort groups for measurement model {measurement_model}: {str(e)}",
                exc_info=True
            )
            return []

    @staticmethod
    def create_engines_for_valuation(valuation_run: ValuationRun, tenant: Tenant) -> Dict[str, CalculationEngine]:
        """
        Create all required calculation engines for a valuation run.

        CORRECTED: Uses cohort-level measurement models per IFRS 17 requirements.

        Args:
            valuation_run: The valuation run instance
            tenant: The tenant instance

        Returns:
            Dict[str, CalculationEngine]: Dictionary mapping measurement models to their engines
        """
        required_models = EngineFactory.get_required_measurement_models(valuation_run)
        engines = {}

        if not required_models:
            logger.error(
                f"No measurement models found for valuation run {valuation_run.id}. "
                f"Check that contracts have cohort groups assigned with valid measurement models."
            )
            return engines

        for measurement_model in required_models:
            try:
                engine = EngineFactory.create_engine(measurement_model, valuation_run, tenant)
                engines[measurement_model] = engine

                # Log cohort groups that will be processed by this engine
                cohort_groups = EngineFactory.get_cohort_groups_by_measurement_model(
                    valuation_run, measurement_model
                )
                cohort_count = len(cohort_groups)

                logger.info(
                    f"Created {engine.__class__.__name__} for measurement model {measurement_model} "
                    f"({cohort_count} cohort groups)"
                )

            except ValueError as e:
                logger.error(f"Failed to create engine for measurement model {measurement_model}: {e}")
                raise
            except Exception as e:
                logger.error(
                    f"Unexpected error creating engine for measurement model {measurement_model}: {e}",
                    exc_info=True
                )
                raise

        if not engines:
            logger.warning(
                f"No engines created for valuation run {valuation_run.id}. "
                f"This indicates no active contracts with valid measurement models were found."
            )
        else:
            logger.info(
                f"Created {len(engines)} engine(s) for valuation run {valuation_run.id}: "
                f"{', '.join(engines.keys())}"
            )

        return engines

    @staticmethod
    def validate_cohort_measurement_models(business_unit) -> Dict[str, List[str]]:
        """
        Validate that all cohort groups have valid measurement models assigned.

        Returns a report of cohorts with missing or invalid measurement models.

        Args:
            business_unit: The business unit to validate

        Returns:
            Dict with 'valid', 'missing', and 'invalid' cohort lists
        """
        try:
            all_cohorts = CohortGroup.objects.filter(
                portfolio__product_types__product_line__business_unit=business_unit,
                cohort_type='INSURANCE'  # Only check insurance cohorts
            ).distinct()

            valid_cohorts = []
            missing_cohorts = []
            invalid_cohorts = []

            supported_models = EngineFactory.get_supported_measurement_models()

            for cohort in all_cohorts:
                if not cohort.measurement_model:
                    missing_cohorts.append(cohort.name)
                elif cohort.measurement_model not in supported_models:
                    invalid_cohorts.append(f"{cohort.name} ({cohort.measurement_model})")
                else:
                    valid_cohorts.append(cohort.name)

            report = {
                'valid': valid_cohorts,
                'missing': missing_cohorts,
                'invalid': invalid_cohorts,
                'total': all_cohorts.count(),
                'valid_count': len(valid_cohorts),
                'missing_count': len(missing_cohorts),
                'invalid_count': len(invalid_cohorts)
            }

            if missing_cohorts or invalid_cohorts:
                logger.warning(
                    f"Cohort measurement model validation found issues: "
                    f"{len(missing_cohorts)} missing, {len(invalid_cohorts)} invalid"
                )
            else:
                logger.info(f"All {len(valid_cohorts)} cohort groups have valid measurement models")

            return report

        except Exception as e:
            logger.error(f"Cohort measurement model validation failed: {str(e)}", exc_info=True)
            return {
                'valid': [],
                'missing': [],
                'invalid': [],
                'error': str(e)
            }