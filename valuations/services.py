import logging
from decimal import Decimal

from django.utils import timezone
from django.contrib.auth import get_user_model

from core.models import Currency
from tenants.models import Tenant
from valuations.models import ValuationRun, ValuationError, PAAValuationResult, ChartOfAccounts, JournalEntry
from django_tenants.utils import schema_context, tenant_context
from reports.services import IFRS17TransitionService

logger = logging.getLogger('ifrs17_multitenant')
User = get_user_model()

def get_or_create_suspense_account(user: User, currency: Currency):
    """
    Get or create a suspense account for handling unbalanced journal entries.
    Uses currency-specific 4-digit account codes since account_code is globally unique.
    Maps common currencies to specific codes in the 999x range.
    
    Returns:
        ChartOfAccounts: The suspense account instance
    """
    # Map currency codes to unique 4-digit account codes (must be 4 digits per validation)
    currency_code_mapping = {
        'USD': '9999',
        'ZWG': '9998',
        'EUR': '9997',
        'GBP': '9996',
        'ZAR': '9995',
    }
    
    # Get account code for this currency, defaulting to 9999 if not in mapping
    account_code = currency_code_mapping.get(currency.code, '9999')
    
    # If 9999 is already taken by a different currency, find next available code
    if account_code == '9999':
        existing_9999 = ChartOfAccounts.objects.filter(account_code='9999').first()
        if existing_9999 and existing_9999.currency != currency:
            # Find next available code in 999x range
            for code in ['9998', '9997', '9996', '9995', '9994', '9993', '9992', '9991', '9990']:
                existing = ChartOfAccounts.objects.filter(account_code=code).first()
                if not existing or (existing and existing.currency == currency):
                    account_code = code
                    break
    
    # Try to get existing suspense account by type and currency first (most reliable)
    suspense_account = ChartOfAccounts.objects.filter(
        account_type='SUSPENSE',
        currency=currency
    ).first()
    
    if suspense_account:
        # Update account code if it's different (for consistency)
        if suspense_account.account_code != account_code:
            # Check if target code is available
            code_taken = ChartOfAccounts.objects.filter(
                account_code=account_code
            ).exclude(id=suspense_account.id).exists()
            
            if not code_taken:
                suspense_account.account_code = account_code
                suspense_account.save(update_fields=['account_code'])
        return suspense_account
    
    # Check if account_code is already taken by a different currency
    existing_by_code = ChartOfAccounts.objects.filter(account_code=account_code).first()
    if existing_by_code and existing_by_code.currency != currency:
        # Find next available code in 999x range
        for code in ['9998', '9997', '9996', '9995', '9994', '9993', '9992', '9991', '9990']:
            existing = ChartOfAccounts.objects.filter(account_code=code).first()
            if not existing or (existing and existing.currency == currency):
                account_code = code
                break
    
    # Create suspense account if it doesn't exist
    try:
        suspense_account, created = ChartOfAccounts.objects.get_or_create(
            account_code=account_code,
            defaults={
                'account_name': f'Suspense Account ({currency.code})',
                'description': f'Temporary account for unbalanced journal entries and system adjustments ({currency.code})',
                'account_type': 'SUSPENSE',
                'ifrs17_component': 'NONE',
                'ifrs4_component': 'NONE',
                'currency': currency,
                'is_active': True,
                'allow_posting': True,
                'is_group_header': False,
                'insurance_contract_type': 'NONE',
                'measurement_model': 'NONE',
                'is_tax_affected': False,
                'tax_classification': '',
                'product_line': '',
                'balance_validation_percentage': Decimal('10.00'),
                'created_by': user,
                'updated_by': user
            }
        )
        
        if created:
            logger.info(f"Created suspense account: {suspense_account.account_code} - {suspense_account.account_name}")
        else:
            logger.debug(f"Retrieved existing suspense account: {suspense_account.account_code}")
        
        return suspense_account
        
    except Exception as e:
        logger.error(f"Error creating suspense account: {str(e)}")
        raise

def validate_ifrs17_compliance(valuation_run: ValuationRun, user):
    """
    Perform IFRS 17 compliance validation for a valuation run.

    Args:
        valuation_run: The ValuationRun instance to validate
        user: The user performing the validation (for error logging)

    Returns:
        tuple: (is_valid: bool, validation_errors: list)
    """
    validation_errors = []

    # Validate cohort groups (only if not including all active contracts)
    if not valuation_run.include_all_active_contracts and not valuation_run.cohort_groups.exists():
        validation_errors.append("At least one cohort group must be selected for valuation.")

    # Validate contract data exists for selected cohort groups (only if not including all active contracts)
    if not valuation_run.include_all_active_contracts:
        cohort_groups = valuation_run.cohort_groups.all()
        for cohort_group in cohort_groups:
            # contract_count = InsuranceContract.objects.filter(cohort_group=cohort_group).count()
            if cohort_group.total_contracts == 0:
                validation_errors.append(f"No contracts found for cohort group '{cohort_group.name}'.")

        # IFRS 17 Measurement Model Validation for selected cohort groups (cohort-level)
        for cohort_group in cohort_groups:
            measurement_model = getattr(cohort_group, 'measurement_model', None)
            if measurement_model not in ['GMM', 'PAA', 'VFA']:
                validation_errors.append(
                    f"Cohort group '{cohort_group.name}' must have a valid IFRS 17 measurement model set at cohort level. "
                    f"Found: {measurement_model or 'None'}. Valid options: GMM (General Measurement Model), PAA (Premium Allocation Approach), VFA (Variable Fee Approach)."
                )
    else:
        # When including all active contracts, validate that active contracts exist
        from insurance_contracts.models import InsuranceContract
        active_contract_count = InsuranceContract.objects.filter(
            contract_status='ACTIVE',
            inception_date__lte=valuation_run.valuation_date,
            maturity_date__gt=valuation_run.valuation_date
        ).count()
        if active_contract_count == 0:
            validation_errors.append("No active contracts found for the valuation date.")

    # Calculation Method Validation
    if valuation_run.calculation_method not in ['DETERMINISTIC', 'STOCHASTIC', 'NESTED_STOCHASTIC']:
        validation_errors.append(
            f"Invalid calculation method: {valuation_run.calculation_method}. "
            f"Must be one of: DETERMINISTIC, STOCHASTIC, NESTED_STOCHASTIC."
        )

    # If validation errors exist, create error records
    if validation_errors:
        for error in validation_errors:
            ValuationError.objects.create(
                valuation_run=valuation_run,
                error_type='COMPLIANCE',
                severity='CRITICAL',
                error_code='IFRS17_VALIDATION',
                error_message=error,
                created_by=user
            )

        valuation_run.status = 'FAILED'
        valuation_run.validation_status = 'FAILED'
        valuation_run.save()

        return False, validation_errors

    # If validation passes, update status
    valuation_run.status = 'PENDING'
    valuation_run.validation_status = 'PASSED'
    valuation_run.start_time = timezone.now()
    valuation_run.save()

    return True, []


def run_valuation_background(valuation_run: ValuationRun, tenant: Tenant):
    """Shared function to run valuation in background thread for both create and rerun views"""

    logger.debug(f"Running valuation {valuation_run}")
    logger.debug(f"Tenant: {tenant}")
    with tenant_context(tenant):
        try:

            logger.debug(f"Running valuation {valuation_run.run_name}")
            logger.debug(f"Tenant {tenant.id}: {tenant.name}")

            # Update status to running
            valuation_run.status = 'PENDING'
            valuation_run.save()

            # Initialize and run calculation engines for all measurement models
            from .calculation_engine.engine_factory import EngineFactory
            engines = EngineFactory.create_engines_for_valuation(valuation_run, tenant)

            # Track overall success across all engines
            overall_success = True
            total_contracts_processed = 0

            # Execute valuation for each measurement model
            for measurement_model, engine in engines.items():
                logger.debug(f"Processing contracts with measurement model: {measurement_model}")
                try:
                    engine_success = engine.execute_valuation()
                    if not engine_success:
                        overall_success = False
                        logger.error(f"Engine for {measurement_model} failed")
                    else:
                        logger.info(f"Engine for {measurement_model} completed successfully")

                    # Update total contracts processed
                    total_contracts_processed += getattr(engine, 'contracts_processed', 0)

                except Exception as e:
                    overall_success = False
                    logger.error(f"Exception in {measurement_model} engine: {str(e)}")

                    # Create error record for engine failure
                    ValuationError.objects.create(
                        valuation_run=valuation_run,
                        error_type='ENGINE',
                        severity='CRITICAL',
                        error_code=f'{measurement_model}_ENGINE_ERROR',
                        error_message=f"Failed during {measurement_model} engine execution: {str(e)}",
                        created_by=valuation_run.created_by
                    )

            # Update total contracts processed
            valuation_run.total_contracts_processed = total_contracts_processed
            success = overall_success

            # Update status based on result
            if success:
                valuation_run.status = 'COMPLETED'
                valuation_run.end_time = timezone.now()
                valuation_run.progress_percentage = Decimal('100.0')

                # Log successful completion
                # TODO: Replace with django-audit-library logging
                logger.info(f"Valuation run {valuation_run.id} completed successfully")
            else:
                valuation_run.status = 'FAILED'
                valuation_run.end_time = timezone.now()

                # Log failure
                # TODO: Replace with django-audit-library logging
                logger.error(f"Valuation run {valuation_run.id} failed with {valuation_run.errors.count()} errors")

            valuation_run.save()
        except Exception as e:
            # Log error and update status
            valuation_run.status = 'FAILED'
            valuation_run.error_log = str(e)
            valuation_run.end_time = timezone.now()
            valuation_run.save()

            # Create error record
            ValuationError.objects.create(
                valuation_run=valuation_run,
                error_type='SYSTEM',
                severity='CRITICAL',
                error_code='CREATE_EXECUTION_ERROR',
                error_message=f"Failed during valuation execution: {str(e)}",
                created_by=valuation_run.created_by
            )

            # Log audit action for failure
            # TODO: Replace with django-audit-library logging
            logger.error(f"Valuation run {valuation_run.id} failed with exception: {str(e)}")

            logger.error(f"Error running valuation {valuation_run.pk}: {str(e)}", exc_info=True)


def generate_journal_entries_background(valuation_run: ValuationRun, tenant: Tenant, user):
    """Background function to generate journal entries from valuation results using ifrs17_component field"""

    logger.debug(f"Generating journal entries for valuation run {valuation_run}")
    logger.debug(f"Tenant: {tenant}")

    with tenant_context(tenant):
        try:

            logger.debug(f"Processing journal entries for valuation run {valuation_run.run_name}")
            logger.debug(f"Tenant {tenant.id}: {tenant.name}")

            # Get all cohort group valuation results for this run
            from valuations.models import CohortGroupValuationResult
            cohort_results = CohortGroupValuationResult.objects.filter(
                valuation_run=valuation_run
            ).select_related('cohort_group', 'cohort_group__portfolio')

            if not cohort_results.exists():
                logger.warning(f"No cohort group valuation results found for valuation run {valuation_run.id}")
                return False

            # First, collect all unique currencies from cohort portfolios
            portfolio_currencies = set()
            default_currency = None
            
            for cohort_result in cohort_results:
                if cohort_result.cohort_group.portfolio and cohort_result.cohort_group.portfolio.currency:
                    portfolio_currencies.add(cohort_result.cohort_group.portfolio.currency)
                    if default_currency is None:
                        default_currency = cohort_result.cohort_group.portfolio.currency
            
            # If no currencies found in portfolios, use ZWL as fallback
            if not portfolio_currencies:
                try:
                    default_currency = Currency.objects.get(code='ZWL')
                    portfolio_currencies.add(default_currency)
                    logger.warning("No currencies found in portfolios, using ZWL as fallback")
                except Currency.DoesNotExist:
                    logger.error("Default currency ZWL not found in database")
                    return False
            
            logger.info(f"Found {len(portfolio_currencies)} unique currencies in portfolios: {[c.code for c in portfolio_currencies]}")

            # Get accounts based on ifrs17_component field, creating accounts for each currency
            try:
                # Get accounts for IFRS 17 components using ifrs17_component field
                accounts_by_component_currency = {}  # Structure: {component: {currency: account}}
                ifrs17_components = ['LRC', 'LIC', 'RA', 'CSM', 'REINS_REC', 'REINS_PAY', 'INS_REC',
                                     'PREMIUM_REC', 'CASH', 'COMMISSION_EXP', 'REINS_PREM_PAY',
                                     'CEDING_COMM_REC', 'INS_REV', 'CLAIM_EXP', 'FINANCE_EXP']

                account_name_map = {
                    'LRC': 'Liability for Remaining Coverage',
                    'LIC': 'Liability for Incurred Claims',
                    'RA': 'Risk Adjustment',
                    'CSM': 'Contractual Service Margin',
                    'REINS_REC': 'Reinsurance Receivable',
                    'REINS_PAY': 'Reinsurance Payable',
                    'INS_REC': 'Insurance Receivable',
                    'PREMIUM_REC': 'Premiums Receivable',
                    'CASH': 'Cash and Cash Equivalents',
                    'COMMISSION_EXP': 'Commission Expense',
                    'REINS_PREM_PAY': 'Reinsurance Premiums Payable',
                    'CEDING_COMM_REC': 'Ceding Commission Receivable',
                    'INS_REV': 'Insurance Revenue',
                    'CLAIM_EXP': 'Claims Expense',
                    'FINANCE_EXP': 'Finance Expense'
                }

                # Account type mapping for automatic code generation
                account_type_map = {
                    'LRC': 'LIABILITY',
                    'LIC': 'LIABILITY', 
                    'CSM': 'LIABILITY',
                    'RA': 'LIABILITY',
                    'REINS_REC': 'ASSET',
                    'REINS_PAY': 'LIABILITY',
                    'INS_REC': 'ASSET',
                    'PREMIUM_REC': 'ASSET',
                    'CASH': 'ASSET',
                    'COMMISSION_EXP': 'EXPENSE',
                    'REINS_PREM_PAY': 'LIABILITY',
                    'CEDING_COMM_REC': 'ASSET',
                    'INS_REV': 'REVENUE',
                    'CLAIM_EXP': 'EXPENSE',
                    'FINANCE_EXP': 'EXPENSE'
                }

                # Create accounts for each component and currency combination
                for component in ifrs17_components:
                    accounts_by_component_currency[component] = {}
                    
                    for currency in portfolio_currencies:
                        # Try to find existing account for this component and currency
                        account = ChartOfAccounts.objects.filter(
                            ifrs17_component=component,
                            currency=currency,
                            is_active=True
                        ).first()

                        if not account:
                            # Create account if it doesn't exist
                            account_type = account_type_map.get(component, 'LIABILITY')

                            # Generate automatic account code using the transition service
                            # Account codes must be 4-digit numbers, so we use base_code only
                            # Currency is already a separate field, so we don't need it in the code
                            try:
                                account_code = IFRS17TransitionService._generate_next_account_code(account_type)
                                # Ensure it's a 4-digit string
                                account_code = str(account_code).zfill(4)
                            except ValueError as e:
                                logger.error(f"Failed to generate account code for {account_type}: {str(e)}")
                                # Fallback to a simple sequential approach if the service fails
                                # Find the highest existing 4-digit code for this currency and account_type
                                existing_codes = ChartOfAccounts.objects.filter(
                                    currency=currency,
                                    account_type=account_type,
                                    account_code__regex=r'^\d{4}$'  # Only 4-digit codes
                                ).values_list('account_code', flat=True)
                                
                                max_code = 1000
                                for code in existing_codes:
                                    try:
                                        code_int = int(code)
                                        max_code = max(max_code, code_int)
                                    except (ValueError, TypeError):
                                        continue
                                
                                # Find next available code in the range
                                account_code = None
                                for code in range(max_code + 1, 9999):
                                    code_str = str(code).zfill(4)
                                    if not ChartOfAccounts.objects.filter(
                                        account_code=code_str,
                                        currency=currency
                                    ).exists():
                                        account_code = code_str
                                        break
                                
                                if not account_code:
                                    # Last resort: use a code based on component
                                    component_codes = {
                                        'LRC': '6000', 'LIC': '6100', 'RA': '6500', 'CSM': '6200',
                                        'INS_REV': '6300', 'INS_EXP': '6400', 'CLAIM_EXP': '5000',
                                        'COMMISSION_EXP': '5010', 'FINANCE_EXP': '5030'
                                    }
                                    account_code = component_codes.get(component, '6999')
                            
                            account_name = f"{account_name_map[component]} ({currency.code})"

                            account, created = ChartOfAccounts.objects.get_or_create(
                                ifrs17_component=component,
                                currency=currency,
                                defaults={
                                    'account_name': account_name,
                                    'account_code': account_code,
                                    'account_type': account_type,
                                    'ifrs17_component': component,
                                    'currency': currency,
                                    'is_active': True,
                                    'allow_posting': True,
                                    'created_by': user,
                                }
                            )
                            
                            if created:
                                logger.info(f"Created account {account_code} for component {component} in currency {currency.code}")

                        accounts_by_component_currency[component][currency] = account

            except Exception as e:
                logger.error(f"Error setting up chart of accounts: {str(e)}")
                return False

            journal_entries_created = 0

            # Process each cohort group result
            for cohort_result in cohort_results:
                try:
                    # Skip cohort groups with errors (if all contracts have errors)
                    if cohort_result.contracts_with_errors == cohort_result.total_contracts:
                        logger.warning(f"Skipping cohort group {cohort_result.cohort_group.name} - all contracts have errors")
                        continue

                    cohort_group = cohort_result.cohort_group
                    
                    # Get currency from portfolio or use default fallback
                    portfolio_currency = cohort_group.portfolio.currency if cohort_group.portfolio and cohort_group.portfolio.currency else None
                    if portfolio_currency:
                        current_currency = portfolio_currency
                    else:
                        # Fallback to default currency if portfolio doesn't have a currency set
                        current_currency = default_currency
                        logger.warning(f"Portfolio {cohort_group.portfolio.name if cohort_group.portfolio else 'Unknown'} has no currency set, using {default_currency.code} as fallback")

                    # Get currency-specific accounts for this cohort group
                    current_accounts = {}
                    for component in accounts_by_component_currency:
                        if current_currency in accounts_by_component_currency[component]:
                            current_accounts[component] = accounts_by_component_currency[component][current_currency]
                        else:
                            # Fallback to default currency account if current currency account doesn't exist
                            current_accounts[component] = accounts_by_component_currency[component][default_currency]
                            logger.warning(f"No {component} account found for currency {current_currency.code}, using {default_currency.code} account")

                    # --- INITIAL RECOGNITION JOURNAL ENTRIES ---
                    # Only create initial recognition entries for the first valuation run
                    # or when there's a significant contract modification
                    if cohort_result.total_initial_lrc and cohort_result.total_initial_lrc != 0:
                        # Initial recognition: Debit Insurance Receivable, Credit LRC
                        initial_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='INITIAL_RECOGNITION',
                            description=f'Initial recognition for cohort group {cohort_group.name} - PAA ({current_currency.code})',
                            debit_account=current_accounts['INS_REC'],
                            credit_account=current_accounts['LRC'],
                            amount=Decimal(cohort_result.total_initial_lrc),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='LRC',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created initial recognition journal entry {initial_entry.entry_number} in {current_currency.code}")

                    # --- SUBSEQUENT MEASUREMENT JOURNAL ENTRIES ---

                    # LRC amortization (insurance revenue recognition)
                    if cohort_result.total_lrc_amortization and cohort_result.total_lrc_amortization != 0:
                        amort_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='REVENUE_RECOGNITION',
                            description=f'LRC amortization for cohort group {cohort_group.name} - Valuation Run {valuation_run.run_name} ({current_currency.code})',
                            debit_account=current_accounts['LRC'],
                            credit_account=current_accounts['CSM'],  # CSM represents unearned revenue
                            amount=Decimal(cohort_result.total_lrc_amortization),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='LRC',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created LRC amortization journal entry {amort_entry.entry_number} in {current_currency.code}")

                    # LRC interest accretion
                    if cohort_result.total_lrc_interest_accretion and cohort_result.total_lrc_interest_accretion != 0:
                        interest_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='INTEREST_ACCRETION',
                            description=f'Interest accretion on LRC for cohort group {cohort_group.name} ({current_currency.code})',
                            debit_account=current_accounts['LRC'],
                            credit_account=current_accounts['CSM'],
                            amount=Decimal(cohort_result.total_lrc_interest_accretion),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='LRC',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created LRC interest accretion journal entry {interest_entry.entry_number} in {current_currency.code}")

                    # Liability for Incurred Claims (LIC) recognition
                    if cohort_result.total_lic and cohort_result.total_lic != 0:
                        lic_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='CLAIM_RECOGNITION',
                            description=f'LIC recognition for cohort group {cohort_group.name} ({current_currency.code})',
                            debit_account=current_accounts['LIC'],
                            credit_account=current_accounts['LRC'],  # Claims reduce the LRC balance
                            amount=Decimal(cohort_result.total_lic),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='LIC',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created LIC journal entry {lic_entry.entry_number} in {current_currency.code}")

                    # Risk Adjustment
                    if cohort_result.total_lic_risk_adjustment and cohort_result.total_lic_risk_adjustment != 0:
                        ra_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='RISK_ADJUSTMENT',
                            description=f'Risk adjustment for cohort group {cohort_group.name} ({current_currency.code})',
                            debit_account=current_accounts['RA'],
                            credit_account=current_accounts['LIC'],
                            amount=Decimal(cohort_result.total_lic_risk_adjustment),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='RA',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created risk adjustment journal entry {ra_entry.entry_number} in {current_currency.code}")

                    # Reinsurance recoverables
                    if cohort_result.total_reinsurance_recoverables and cohort_result.total_reinsurance_recoverables != 0:
                        reins_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='REINSURANCE_RECOVERY',
                            description=f'Reinsurance recovery for cohort group {cohort_group.name} ({current_currency.code})',
                            debit_account=current_accounts['REINS_REC'],
                            credit_account=current_accounts['LIC'],  # Reduces the gross LIC
                            amount=Decimal(cohort_result.total_reinsurance_recoverables),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='REINS_REC',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created reinsurance recovery journal entry {reins_entry.entry_number} in {current_currency.code}")

                    # --- ADDITIONAL JOURNAL ENTRIES FOR COMPLETE ACCOUNTING ---

                    # 1. Entry to Record Premiums Received
                    if cohort_result.total_premiums_received and cohort_result.total_premiums_received != 0:
                        premium_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='PREMIUM_RECEIPT',
                            description=f'Premium receipt for cohort group {cohort_group.name} ({current_currency.code})',
                            debit_account=current_accounts['CASH'],
                            credit_account=current_accounts['PREMIUM_REC'],
                            amount=Decimal(cohort_result.total_premiums_received),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='PREMIUM_REC',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created premium receipt journal entry {premium_entry.entry_number} in {current_currency.code}")

                    # 2. Entry to Record Commission Paid to Agents
                    if cohort_result.total_commission_paid and cohort_result.total_commission_paid != 0:
                        commission_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='COMMISSION_PAYMENT',
                            description=f'Commission payment for cohort group {cohort_group.name} ({current_currency.code})',
                            debit_account=current_accounts['COMMISSION_EXP'],
                            credit_account=current_accounts['CASH'],
                            amount=Decimal(cohort_result.total_commission_paid),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='COMMISSION_EXP',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created commission payment journal entry {commission_entry.entry_number} in {current_currency.code}")

                    # 3. Entry to Record Reinsurance Premiums Ceded
                    if cohort_result.total_reinsurance_premiums_ceded and cohort_result.total_reinsurance_premiums_ceded != 0:
                        reins_prem_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='REINSURANCE_PREMIUM',
                            description=f'Reinsurance premium ceded for cohort group {cohort_group.name}',
                            debit_account=current_accounts['REINS_PREM_PAY'],
                            credit_account=current_accounts['CASH'],
                            amount=Decimal(cohort_result.total_reinsurance_premiums_ceded),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='REINS_PREM_PAY',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created reinsurance premium journal entry {reins_prem_entry.entry_number} in {current_currency.code}")

                    # 4. Entry to Record Ceding Commission Received from Reinsurers
                    if cohort_result.total_ceding_commission_received and cohort_result.total_ceding_commission_received != 0:
                        ceding_comm_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='CEDING_COMMISSION',
                            description=f'Ceding commission received for cohort group {cohort_group.name}',
                            debit_account=current_accounts['CASH'],
                            credit_account=current_accounts['CEDING_COMM_REC'],
                            amount=Decimal(cohort_result.total_ceding_commission_received),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='CEDING_COMM_REC',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created ceding commission journal entry {ceding_comm_entry.entry_number} in {current_currency.code}")

                    # 5. Entry to Recognize Insurance Revenue
                    if cohort_result.total_insurance_revenue and cohort_result.total_insurance_revenue != 0:
                        revenue_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='REVENUE_RECOGNITION',
                            description=f'Insurance revenue recognition for cohort group {cohort_group.name}',
                            debit_account=current_accounts['PREMIUM_REC'],
                            credit_account=current_accounts['INS_REV'],
                            amount=Decimal(cohort_result.total_insurance_revenue),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='INS_REV',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created insurance revenue journal entry {revenue_entry.entry_number} in {current_currency.code}")

                    # 6. Entry to Recognize Incurred Claims (As claims are reported)
                    if cohort_result.total_incurred_claims and cohort_result.total_incurred_claims != 0:
                        claim_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='CLAIM_RECOGNITION',
                            description=f'Incurred claims recognition for cohort group {cohort_group.name}',
                            debit_account=current_accounts['CLAIM_EXP'],
                            credit_account=current_accounts['LIC'],
                            amount=Decimal(cohort_result.total_incurred_claims),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='CLAIM_EXP',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created incurred claims journal entry {claim_entry.entry_number} in {current_currency.code}")

                    # 7. Entry to Recognize Reinsurance Recovery on Claims
                    if cohort_result.total_reinsurance_recovery_on_claims and cohort_result.total_reinsurance_recovery_on_claims != 0:
                        reins_recovery_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='REINSURANCE_RECOVERY',
                            description=f'Reinsurance recovery on claims for cohort group {cohort_group.name}',
                            debit_account=current_accounts['CASH'],
                            credit_account=current_accounts['CLAIM_EXP'],
                            amount=Decimal(cohort_result.total_reinsurance_recovery_on_claims),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='CLAIM_EXP',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(
                            f"Created reinsurance recovery on claims journal entry {reins_recovery_entry.entry_number} in {current_currency.code}")

                    # 8. Entry to Pay a Claim
                    if cohort_result.total_claim_payments and cohort_result.total_claim_payments != 0:
                        claim_payment_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='CLAIM_PAYMENT',
                            description=f'Claim payment for cohort group {cohort_group.name}',
                            debit_account=current_accounts['LIC'],
                            credit_account=current_accounts['CASH'],
                            amount=Decimal(cohort_result.total_claim_payments),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='LIC',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created claim payment journal entry {claim_payment_entry.entry_number} in {current_currency.code}")

                    # 9. Entry for Insurance Finance Expense
                    if cohort_result.total_insurance_finance_expense and cohort_result.total_insurance_finance_expense != 0:
                        finance_entry = JournalEntry.objects.create(
                            entry_date=valuation_run.valuation_date,
                            entry_type='FINANCE_EXPENSE',
                            description=f'Insurance finance expense for cohort group {cohort_group.name}',
                            debit_account=current_accounts['FINANCE_EXP'],
                            credit_account=current_accounts['LRC'],
                            amount=Decimal(cohort_result.total_insurance_finance_expense),
                            currency=current_currency,
                            contract=None,
                            cohort_group=cohort_group,
                            ifrs17_component='FINANCE_EXP',
                            status='DRAFT',
                            created_by=user,
                            valuation_run=valuation_run
                        )
                        journal_entries_created += 1
                        logger.debug(f"Created finance expense journal entry {finance_entry.entry_number} in {current_currency.code}")

                except Exception as e:
                    logger.error(
                        f"Error creating journal entries for cohort group {cohort_result.cohort_group.name}: {str(e)}")
                    continue

            logger.info(
                f"Successfully created {journal_entries_created} journal entries for cohort group valuation run {valuation_run.id}")
            return True
        except Exception as e:
            logger.error(f"Error generating journal entries for valuation run {valuation_run.id}: {str(e)}", exc_info=True)
            return False

