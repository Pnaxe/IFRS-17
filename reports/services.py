from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from decimal import Decimal
import logging
from datetime import date

from core.models import Currency
from valuations.models import ChartOfAccounts, IFRS4_COMPONENT_CHOICES

logger = logging.getLogger('ifrs17_multitenant')


class IFRS17TransitionService:
    """
    Service class to handle IFRS4 to IFRS17 PAA transition using ifrs4_component mapping
    """

    # IFRS17 PAA specific account mappings (without predefined account codes)
    IFRS17_PAA_ACCOUNTS = {
        'INSURANCE_REVENUE': {
            'account_name': 'Insurance Revenue',
            'account_type': 'REVENUE',
            'ifrs17_component': 'INS_REV',
            'description': 'IFRS17 PAA - Insurance revenue recognized from LRC',
        },
        'INSURANCE_SERVICE_EXPENSE': {
            'account_name': 'Insurance Service Expenses',
            'account_type': 'EXPENSE',
            'ifrs17_component': 'INS_EXP',
            'description': 'IFRS17 PAA - Total insurance service expenses',
        },
        'INCURRED_CLAIMS': {
            'account_name': 'Incurred Claims',
            'account_type': 'EXPENSE',
            'ifrs17_component': 'LIC',
            'description': 'IFRS17 PAA - Claims incurred during period',
        },
        'DAC_AMORTIZATION': {
            'account_name': 'Amortization of DAC',
            'account_type': 'EXPENSE',
            'ifrs17_component': 'DAC',
            'description': 'IFRS17 PAA - Amortization of deferred acquisition costs',
        },
        'LRC_MOVEMENT': {
            'account_name': 'Change in Liability for Remaining Coverage',
            'account_type': 'EXPENSE',
            'ifrs17_component': 'LRC_MOVEMENT',
            'description': 'IFRS17 PAA - Movement in LRC (recognized as revenue)',
        },
        'LIC_MOVEMENT': {
            'account_name': 'Change in Liability for Incurred Claims',
            'account_type': 'EXPENSE',
            'ifrs17_component': 'LIC_MOVEMENT',
            'description': 'IFRS17 PAA - Movement in incurred claims liability',
        },
        'LRC': {
            'account_name': 'Liability for Remaining Coverage (LRC)',
            'account_type': 'LIABILITY',
            'ifrs17_component': 'LRC',
            'description': 'IFRS17 PAA - Liability for remaining coverage (net of DAC)',
        },
        'LIC': {
            'account_name': 'Liability for Incurred Claims (LIC)',
            'account_type': 'LIABILITY',
            'ifrs17_component': 'LIC',
            'description': 'IFRS17 PAA - Liability for incurred claims (IBNR + Outstanding)',
        },
        'CSM': {
            'account_name': 'Contractual Service Margin (CSM)',
            'account_type': 'LIABILITY',
            'ifrs17_component': 'CSM',
            'description': 'IFRS17 - Contractual service margin (if PAA not applicable)',
        }
    }

    # Account type to code range mapping for dynamic generation
    ACCOUNT_TYPE_CODE_RANGES = {
        'ASSET': (1000, 1999),
        'LIABILITY': (2000, 2999),
        'EQUITY': (3000, 3999),
        'REVENUE': (4000, 4999),
        'EXPENSE': (5000, 5999),
        'COST_OF_REVENUE': (5000, 5999),
        'INSURANCE_CONTRACT': (6000, 6999),
        'REINSURANCE_CONTRACT': (7000, 7999),
        'OCI': (8000, 8999),
        'SUSPENSE': (9000, 9999),
    }

    # IFRS4 to IFRS17 component mapping
    IFRS4_TO_IFRS17_MAPPING = {
        'UNEARNED_PREMIUM': 'LRC',  # UPR maps to Liability for Remaining Coverage
        'IBNR_RESERVES': 'LIC',  # IBNR maps to Liability for Incurred Claims
        'CLAIM_RESERVES': 'LIC',  # Outstanding Claims map to LIC
        'DAC': 'DAC_ASSET',  # DAC maps to itself but as asset
        'POLICYHOLDERS_DIVIDEND': 'INSURANCE_LIABILITY',  # Policyholder dividends
        'NONE': 'NONE'  # No specific mapping
    }

    @classmethod
    def _generate_next_account_code(cls, account_type):
        """
        Generate the next available account code for the given account type
        
        Args:
            account_type: The account type (ASSET, LIABILITY, REVENUE, etc.)
            
        Returns:
            str: Next available account code
        """
        # Get the code range for this account type
        if account_type not in cls.ACCOUNT_TYPE_CODE_RANGES:
            raise ValueError(f"Unknown account type: {account_type}")
        
        start_code, end_code = cls.ACCOUNT_TYPE_CODE_RANGES[account_type]
        
        # Find existing account codes in this range
        existing_codes = set(
            ChartOfAccounts.objects.filter(
                account_code__regex=r'^\d{4}$',  # Only 4-digit codes
                account_code__gte=str(start_code),
                account_code__lte=str(end_code)
            ).values_list('account_code', flat=True)
        )
        
        # Find the next available code
        for code in range(start_code, end_code + 1):
            code_str = str(code)
            if code_str not in existing_codes:
                return code_str
        
        # If no codes available in range, raise an error
        raise ValueError(f"No available account codes for account type {account_type}")

    @classmethod
    def _get_initial_balance_for_component(cls, ifrs17_component, transition_balances):
        """
        Get the appropriate initial balance for an IFRS17 component based on transition calculations
        
        Args:
            ifrs17_component: The IFRS17 component code
            transition_balances: Dictionary of calculated transition balances
            
        Returns:
            Decimal: Initial balance amount for the component
        """
        # Map IFRS17 components to their calculated balances
        component_balance_mapping = {
            'LRC': 'calculated_lrc',
            'LIC': 'calculated_lic', 
            'INS_REV': 'insurance_revenue',
            'INS_EXP': 'insurance_expenses',
            'DAC': lambda: abs(transition_balances.get('DAC', {}).get('total_balance', Decimal('0.00'))),
            'CSM': Decimal('0.00'),  # CSM starts at zero for PAA
            'LRC_MOVEMENT': Decimal('0.00'),  # Movement accounts start at zero
            'LIC_MOVEMENT': Decimal('0.00'),  # Movement accounts start at zero
        }
        
        if ifrs17_component in component_balance_mapping:
            balance_key = component_balance_mapping[ifrs17_component]
            
            # Handle callable (for DAC special case)
            if callable(balance_key):
                return balance_key()
            # Handle direct decimal values
            elif isinstance(balance_key, Decimal):
                return balance_key
            # Handle string keys to lookup in transition_balances
            else:
                return transition_balances.get(balance_key, Decimal('0.00'))
        
        # Default to zero for unknown components
        return Decimal('0.00')

    @classmethod
    def transition_to_ifrs17_paa(cls, transition_date=date(2023, 1, 1), created_by=None, currency=None):
        """
        Main function to transition from IFRS4 to IFRS17 PAA model
        
        This method follows a comprehensive process:
        1. Create IFRS17 accounts first (without initial balances)
        2. Calculate transition balances using enhanced PAA methodology
        3. Create transition journal entries to establish opening balances

        Args:
            transition_date: Date of transition (default: Jan 1, 2023)
            created_by: User who initiated the transition
            currency: Optional Currency object. If not provided, will detect from existing IFRS4 accounts

        Returns:
            dict: Transition results including created accounts, journal entries, and calculated balances
        """

        logger.info(f"Starting IFRS4 to IFRS17 PAA transition for {transition_date}")

        try:
            with transaction.atomic():
                # Detect currency from existing IFRS4 accounts if not provided
                if currency is None:
                    # Try to get currency from existing IFRS4 accounts
                    existing_account = ChartOfAccounts.objects.filter(
                        ifrs4_component__in=['UNEARNED_PREMIUM', 'DAC', 'CLAIM_RESERVES', 'IBNR_RESERVES'],
                        is_active=True
                    ).select_related('currency').first()
                    
                    if existing_account and existing_account.currency:
                        currency = existing_account.currency
                        logger.info(f"Detected currency from existing accounts: {currency.code}")
                    else:
                        # Fallback: try USD first, then ZWL, then any currency
                        try:
                            currency = Currency.objects.get(code='USD')
                        except Currency.DoesNotExist:
                            try:
                                currency = Currency.objects.get(code='ZWL')
                            except Currency.DoesNotExist:
                                currency = Currency.objects.first()
                                if not currency:
                                    raise ValueError("No currency found in system. Please create a currency first.")
                        logger.info(f"Using fallback currency: {currency.code}")

                # Step 1: Create IFRS17 PAA accounts first (without initial balances)
                logger.info("Step 1: Creating IFRS17 PAA accounts...")
                created_accounts = cls._create_ifrs17_accounts(created_by=created_by, currency=currency)

                # Step 2: Calculate transition balances using enhanced PAA methodology
                logger.info("Step 2: Calculating transition balances using IFRS17 PAA methods...")
                transition_balances = cls._calculate_transition_balances_by_component(transition_date)

                # Step 3: Create transition journal entries to establish opening balances
                logger.info("Step 3: Creating transition journal entries...")
                journal_entries_result = cls._create_transition_journal_entries(
                    transition_balances=transition_balances,
                    transition_date=transition_date,
                    created_by=created_by,
                    currency=currency
                )

                # Step 4: Prepare transition data for any additional processing
                logger.info("Step 4: Preparing transition data...")
                transition_data = cls._prepare_transition_data(transition_balances)

                # Log calculation method used
                calculation_method = transition_balances.get('calculation_method', 'UNKNOWN')
                logger.info(f"IFRS17 PAA transition completed successfully using {calculation_method} calculation method")

                return {
                    'success': True,
                    'transition_date': transition_date,
                    'created_accounts': created_accounts,
                    'journal_entries': journal_entries_result,
                    'transition_balances': transition_balances,
                    'transition_data': transition_data,
                    'calculation_method': calculation_method,
                    'message': f'Transition completed using {calculation_method}. IFRS17 accounts created and transition journal entries posted.'
                }

        except Exception as e:
            logger.error(f"IFRS17 transition failed: '{str(e)}'")
            return {
                'success': False,
                'error': str(e),
                'transition_date': transition_date
            }

    @classmethod
    def _create_ifrs17_accounts(cls, created_by=None, currency=None):
        """
        Create missing IFRS17 PAA accounts with dynamically generated account codes
        without setting initial balances (accounts are created first, then transition journal entries are made)
        
        Args:
            created_by: User who initiated the creation
            currency: Currency object to use for accounts. If None, will try to detect from existing accounts.
        """
        created_accounts = []
        
        # Get currency - use provided or detect from existing accounts
        if currency is None:
            # Try to get currency from existing IFRS4 accounts
            existing_account = ChartOfAccounts.objects.filter(
                ifrs4_component__in=['UNEARNED_PREMIUM', 'DAC', 'CLAIM_RESERVES', 'IBNR_RESERVES'],
                is_active=True
            ).select_related('currency').first()
            
            if existing_account and existing_account.currency:
                currency = existing_account.currency
            else:
                # Fallback: try USD first, then ZWL, then any currency
                try:
                    currency = Currency.objects.get(code='USD')
                except Currency.DoesNotExist:
                    try:
                        currency = Currency.objects.get(code='ZWL')
                    except Currency.DoesNotExist:
                        currency = Currency.objects.first()
                        if not currency:
                            raise ValueError("No currency found in system. Please create a currency first.")

        for ifrs17_component, account_config in cls.IFRS17_PAA_ACCOUNTS.items():

            logger.debug(f"IFRS17 PAA accounts for {account_config}")
            # Check if account already exists by ifrs17_component and currency
            if not ChartOfAccounts.objects.filter(
                ifrs17_component=account_config['ifrs17_component'],
                currency=currency,
                is_active=True
            ).exists():
                # Generate dynamic account code based on account type
                account_code = cls._generate_next_account_code(account_config['account_type'])
                logger.info(f"Creating IFRS17 PAA accounts for {account_code}")

                account = ChartOfAccounts(
                    account_code=account_code,  # Dynamically generated
                    account_name=account_config['account_name'],
                    account_type=account_config['account_type'],
                    ifrs17_component=account_config['ifrs17_component'],
                    ifrs4_component='NONE',  # These are pure IFRS17 accounts
                    description=account_config['description'],
                    currency=currency,
                    is_active=True,
                    allow_posting=True,
                    is_system_account=True,  # Mark as system account
                    # No initial balance set - will be handled by transition journal entries
                    created_by=created_by
                )

                # Save the account without initial balance
                account.save()
                created_accounts.append({
                    'account_code': account_code,  # Use dynamically generated code
                    'account_name': account_config['account_name'],
                    'ifrs17_component': account_config['ifrs17_component'],
                    'status': 'created'
                })

                logger.info(
                    f"Created IFRS17 account: {account_code} - {account_config['account_name']} (without initial balance)")
            else:
                existing_account = ChartOfAccounts.objects.filter(ifrs17_component=account_config['ifrs17_component']).first()
                created_accounts.append({
                    'account_code': existing_account.account_code,
                    'account_name': account_config['account_name'],
                    'ifrs17_component': account_config['ifrs17_component'],
                    'status': 'already_exists'
                })

        return created_accounts

    @classmethod
    def _create_transition_journal_entries(cls, transition_balances, transition_date, created_by=None, currency=None):
        """
        Create direct journal entries for IFRS17 transition.
        
        This method creates direct journal entries between IFRS4 and IFRS17 accounts
        based on the predefined account mappings without complex balance calculations.
        
        Args:
            transition_balances (dict): Not used - kept for compatibility
            transition_date (date): The date of the IFRS17 transition
            created_by: User who initiated the transition
            currency: Currency object to use. If None, will detect from existing accounts.
            
        Returns:
            dict: Results of journal entry creation including entries created
        """
        from valuations.models import JournalEntry
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        import uuid
        
        logger.info(f"Creating direct journal entries for IFRS17 transition on {transition_date}")
        
        # Get currency - use provided or detect from existing accounts
        if currency is None:
            # Try to get currency from existing IFRS4 accounts
            existing_account = ChartOfAccounts.objects.filter(
                ifrs4_component__in=['UNEARNED_PREMIUM', 'DAC', 'CLAIM_RESERVES', 'IBNR_RESERVES'],
                is_active=True
            ).select_related('currency').first()
            
            if existing_account and existing_account.currency:
                default_currency = existing_account.currency
            else:
                # Fallback: try USD first, then ZWL, then any currency
                try:
                    default_currency = Currency.objects.get(code='USD')
                except Currency.DoesNotExist:
                    try:
                        default_currency = Currency.objects.get(code='ZWL')
                    except Currency.DoesNotExist:
                        default_currency = Currency.objects.first()
                        if not default_currency:
                            raise ValueError("No currency found in the system. Please create a currency first.")
        else:
            default_currency = currency
        
        # Generate a unique batch ID for all transition entries
        batch_id = f"IFRS17_TRANSITION_{transition_date.strftime('%Y%m%d')}_{uuid.uuid4().hex[:8]}"
        
        journal_entries_created = []
        total_debit = Decimal('0.00')
        total_credit = Decimal('0.00')
        
        # Get actual balances for IFRS4 accounts to transfer
        # Calculate balances as of the day before transition (IFRS4 closing balances)
        from datetime import timedelta
        balance_date = transition_date - timedelta(days=1)
        
        # Define direct account mappings for journal entries
        account_mappings = []
        
        # Map UNEARNED_PREMIUM to LRC
        upr_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='UNEARNED_PREMIUM',
            is_active=True,
            currency=default_currency
        )
        total_upr = Decimal('0.00')
        for account in upr_accounts:
            balance = account.balance_by_date(balance_date)
            if balance != Decimal('0.00'):
                total_upr += balance
        
        if total_upr != Decimal('0.00'):
            account_mappings.append({
                'ifrs4_component': 'UNEARNED_PREMIUM',
                'ifrs17_component': 'LRC',
                'description': 'Transfer Unearned Premium to Liability for Remaining Coverage',
                'amount': total_upr
            })
        
        # Map CLAIM_RESERVES to LIC
        claim_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='CLAIM_RESERVES',
            is_active=True,
            currency=default_currency
        )
        total_claims = Decimal('0.00')
        for account in claim_accounts:
            balance = account.balance_by_date(balance_date)
            if balance != Decimal('0.00'):
                total_claims += balance
        
        if total_claims != Decimal('0.00'):
            account_mappings.append({
                'ifrs4_component': 'CLAIM_RESERVES',
                'ifrs17_component': 'LIC', 
                'description': 'Transfer Claims Reserves to Liability for Incurred Claims',
                'amount': total_claims
            })
        
        # Map IBNR_RESERVES to LIC
        ibnr_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='IBNR_RESERVES',
            is_active=True,
            currency=default_currency
        )
        total_ibnr = Decimal('0.00')
        for account in ibnr_accounts:
            balance = account.balance_by_date(balance_date)
            if balance != Decimal('0.00'):
                total_ibnr += balance
        
        if total_ibnr != Decimal('0.00'):
            account_mappings.append({
                'ifrs4_component': 'IBNR_RESERVES',
                'ifrs17_component': 'LIC',
                'description': 'Transfer IBNR Reserves to Liability for Incurred Claims',
                'amount': total_ibnr
            })
        
        # Note: DAC is not mapped because it typically remains as an asset under IFRS17
        # If DAC needs to be transferred, it should be handled separately
        
        logger.info(f"Creating direct journal entries based on {len(account_mappings)} mappings:")
        
        if not account_mappings:
            logger.warning("No account mappings found with balances. Skipping journal entry creation.")
            return {
                'batch_id': batch_id,
                'entries_created': [],
                'total_entries': 0,
                'total_debit': Decimal('0.00'),
                'total_credit': Decimal('0.00'),
                'account_mappings': []
            }
        
        for mapping in account_mappings:
            ifrs4_component = mapping['ifrs4_component']
            ifrs17_component = mapping['ifrs17_component']
            amount = mapping['amount']
            description = mapping['description']
            
            logger.info(f"\nProcessing mapping: {ifrs4_component} → {ifrs17_component}")
            
            # Find IFRS4 account
            ifrs4_account = None
            try:
                ifrs4_account = ChartOfAccounts.objects.filter(
                    ifrs4_component=ifrs4_component,
                    is_active=True
                ).first()
            except Exception as e:
                logger.warning(f"Could not find IFRS4 account for {ifrs4_component}: {e}")
                continue
            
            # Find IFRS17 account
            ifrs17_account = None
            for account_key, account_config in cls.IFRS17_PAA_ACCOUNTS.items():
                if account_config['ifrs17_component'] == ifrs17_component:
                    try:
                        ifrs17_account = ChartOfAccounts.objects.filter(
                            ifrs17_component=ifrs17_component,
                            account_type=account_config['account_type'],
                            currency=default_currency,
                            is_active=True
                        ).first()
                        if ifrs17_account:
                            break
                    except Exception as e:
                        logger.warning(f"Error finding IFRS17 account for component {ifrs17_component}: {e}")
                        continue
            
            if not ifrs17_account:
                logger.warning(f"IFRS17 account not found for component {ifrs17_component} with currency {default_currency.code}")
                continue
            
            if not ifrs4_account or not ifrs17_account:
                logger.warning(f"Skipping mapping - missing accounts: IFRS4={ifrs4_account}, IFRS17={ifrs17_account}")
                continue
            
            # Skip if accounts are the same (e.g., DAC mapping to DAC with same account)
            if ifrs4_account.id == ifrs17_account.id:
                logger.warning(f"Skipping mapping - IFRS4 and IFRS17 accounts are the same: {ifrs4_account.account_code} ({ifrs4_component} → {ifrs17_component})")
                continue
            
            # Create direct journal entry
            # For most transitions: Debit IFRS4 account (to clear it), Credit IFRS17 account (to establish it)
            if ifrs4_account.account_type in ['LIABILITY', 'REVENUE']:
                # Clear liability/revenue by debiting it
                debit_account = ifrs4_account
                credit_account = ifrs17_account
            else:
                # For assets, transfer by crediting IFRS4 and debiting IFRS17
                debit_account = ifrs17_account
                credit_account = ifrs4_account
            
            # Ensure debit and credit accounts are different
            if debit_account.id == credit_account.id:
                logger.error(f"Cannot create journal entry - debit and credit accounts are the same: {debit_account.account_code}")
                continue
            
            # Create the journal entry
            journal_entry = JournalEntry.objects.create(
                entry_date=transition_date,
                description=f"IFRS17 Transition - {description}",
                debit_account=debit_account,
                credit_account=credit_account,
                amount=amount,
                currency=default_currency,
                batch_id=batch_id,
                created_by=created_by,
                entry_type='ADJUSTING',
                posted_by=created_by,
                status='POSTED',
                posted_date=transition_date,
            )
            
            journal_entries_created.append({
                'entry_number': journal_entry.entry_number,
                'ifrs4_component': ifrs4_component,
                'ifrs17_component': ifrs17_component,
                'ifrs4_account': ifrs4_account.account_code,
                'ifrs4_account_name': ifrs4_account.account_name,
                'ifrs17_account': ifrs17_account.account_code,
                'ifrs17_account_name': ifrs17_account.account_name,
                'debit_account': debit_account.account_code,
                'debit_account_name': debit_account.account_name,
                'credit_account': credit_account.account_code,
                'credit_account_name': credit_account.account_name,
                'amount': amount,
                'mapping': f"{ifrs4_component} → {ifrs17_component}"
            })
            
            total_debit += amount
            total_credit += amount
            
            logger.info(f"  Created entry {journal_entry.entry_number}: "
                       f"Dr {debit_account.account_code} ({debit_account.account_name}) / "
                       f"Cr {credit_account.account_code} ({credit_account.account_name}) - {amount}")
        
        logger.info(f"\nIFRS17 transition journal entries completed. "
                   f"Total entries: {len(journal_entries_created)}, "
                   f"Total debits: {total_debit}, Total credits: {total_credit}")
        
        # Print summary of account mappings
        logger.info("\n=== ACCOUNT MAPPING SUMMARY ===")
        for entry in journal_entries_created:
            logger.info(f"{entry['mapping']}: {entry['ifrs4_account']} → {entry['ifrs17_account']} (Amount: {entry['amount']})")
        
        return {
            'batch_id': batch_id,
            'entries_created': journal_entries_created,
            'total_entries': len(journal_entries_created),
            'total_debit': total_debit,
            'total_credit': total_credit,
            'account_mappings': [entry['mapping'] for entry in journal_entries_created]
        }

    @classmethod
    def _get_ifrs4_accounts_to_clear(cls, transition_date):
        """
        Identify IFRS4 accounts with balances that need to be cleared during transition.
        
        Args:
            transition_date (date): The date of the IFRS17 transition
            
        Returns:
            dict: Dictionary containing IFRS4 accounts grouped by component with their balances
        """
        from valuations.models import IFRS4_COMPONENT_CHOICES
        
        logger.info(f"Identifying IFRS4 accounts to clear on {transition_date}")
        
        accounts_to_clear = {}
        
        # Get all IFRS4 components except 'NONE'
        ifrs4_components = dict(IFRS4_COMPONENT_CHOICES)
        
        for ifrs4_component, component_name in ifrs4_components.items():
            if ifrs4_component == 'NONE':
                continue
                
            # Get all accounts with this IFRS4 component that have balances
            accounts = ChartOfAccounts.objects.filter(
                ifrs4_component=ifrs4_component,
                is_active=True
            )
            
            component_accounts = []
            total_component_balance = Decimal('0.00')
            
            for account in accounts:
                account_balance = account.balance_by_date(transition_date)
                
                # Only include accounts with non-zero balances
                if account_balance != Decimal('0.00'):
                    component_accounts.append({
                        'account': account,
                        'account_code': account.account_code,
                        'account_name': account.account_name,
                        'account_type': account.account_type,
                        'balance': account_balance
                    })
                    total_component_balance += account_balance
            
            # Only include components that have accounts with balances
            if component_accounts:
                accounts_to_clear[ifrs4_component] = {
                    'component_name': component_name,
                    'total_balance': total_component_balance,
                    'accounts': component_accounts,
                    'mapped_ifrs17_component': cls.IFRS4_TO_IFRS17_MAPPING.get(ifrs4_component, 'NONE')
                }
        
        logger.info(f"Found {len(accounts_to_clear)} IFRS4 components with balances to clear")
        return accounts_to_clear

    @classmethod
    def _calculate_lrc_paa(cls, transition_date):
        """
        Calculate Liability for Remaining Coverage (LRC) under PAA approach
        
        LRC = Unearned Premium Reserve (UPR) - Deferred Acquisition Costs (DAC)
        
        For PAA, LRC represents the obligation to provide insurance coverage
        for the remaining coverage period.
        """
        from accounting.models import ChartOfAccounts
        from decimal import Decimal
        
        # Get UPR balance (liability - positive balance)
        upr_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='UNEARNED_PREMIUM',
            is_active=True
        )
        
        total_upr = Decimal('0.00')
        upr_details = []
        
        for account in upr_accounts:
            balance = account.balance_by_date(transition_date)
            if balance != 0:
                total_upr += balance
                upr_details.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': balance
                })
        
        # Get DAC balance (asset - negative balance in liability context)
        dac_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='DAC',
            is_active=True
        )
        
        total_dac = Decimal('0.00')
        dac_details = []
        
        for account in dac_accounts:
            balance = account.balance_by_date(transition_date)
            if balance != 0:
                total_dac += abs(balance)  # DAC is an asset, so we take absolute value
                dac_details.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': balance
                })
        
        # Calculate LRC = UPR - DAC
        calculated_lrc = total_upr - total_dac
        
        return {
            'calculated_lrc': calculated_lrc,
            'upr_total': total_upr,
            'dac_total': total_dac,
            'upr_details': upr_details,
            'dac_details': dac_details,
            'calculation_method': 'PAA',
            'calculation_date': transition_date
        }
    
    @classmethod
    def _calculate_lic_paa(cls, transition_date):
        """
        Calculate Liability for Incurred Claims (LIC) under PAA approach
        
        LIC = Outstanding Claims + IBNR Reserves + Risk Adjustment
        
        For PAA, LIC represents the obligation to pay claims that have been
        incurred but not yet settled.
        """
        from accounting.models import ChartOfAccounts
        from decimal import Decimal
        
        # Get Outstanding Claims balance
        outstanding_claims_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='CLAIM_RESERVES',
            is_active=True
        )
        
        total_outstanding_claims = Decimal('0.00')
        outstanding_claims_details = []
        
        for account in outstanding_claims_accounts:
            balance = account.balance_by_date(transition_date)
            if balance != 0:
                total_outstanding_claims += balance
                outstanding_claims_details.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': balance
                })
        
        # Get IBNR Reserves balance
        ibnr_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='IBNR_RESERVES',
            is_active=True
        )
        
        total_ibnr = Decimal('0.00')
        ibnr_details = []
        
        for account in ibnr_accounts:
            balance = account.balance_by_date(transition_date)
            if balance != 0:
                total_ibnr += balance
                ibnr_details.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': balance
                })
        
        # Calculate basic LIC = Outstanding Claims + IBNR
        basic_lic = total_outstanding_claims + total_ibnr
        
        # Calculate Risk Adjustment (simplified approach - 5% of basic LIC)
        # In practice, this should be based on actuarial calculations
        risk_adjustment = basic_lic * Decimal('0.05')
        
        # Total LIC including Risk Adjustment
        calculated_lic = basic_lic + risk_adjustment
        
        return {
            'calculated_lic': calculated_lic,
            'outstanding_claims_total': total_outstanding_claims,
            'ibnr_total': total_ibnr,
            'risk_adjustment': risk_adjustment,
            'basic_lic': basic_lic,
            'outstanding_claims_details': outstanding_claims_details,
            'ibnr_details': ibnr_details,
            'calculation_method': 'PAA',
            'calculation_date': transition_date
        }
    
    @classmethod
    def _calculate_insurance_revenue_paa(cls, transition_date):
        """
        Calculate Insurance Revenue under PAA approach
        
        For transition purposes, this represents the revenue that would be
        recognized from the release of LRC over the coverage period.
        
        Insurance Revenue = Premium Income - Change in LRC
        """
        from accounting.models import ChartOfAccounts
        from decimal import Decimal
        
        # Get Premium Income (Revenue accounts)
        premium_revenue_accounts = ChartOfAccounts.objects.filter(
            account_type='REVENUE',
            ifrs4_component='NONE',  # Regular revenue accounts
            is_active=True
        ).filter(
            account_name__icontains='premium'
        ) | ChartOfAccounts.objects.filter(
            account_type='REVENUE',
            ifrs4_component='NONE',
            is_active=True
        ).filter(
            account_name__icontains='insurance'
        )
        
        total_premium_revenue = Decimal('0.00')
        premium_revenue_details = []
        
        for account in premium_revenue_accounts:
            balance = account.balance_by_date(transition_date)
            if balance != 0:
                total_premium_revenue += abs(balance)  # Revenue is typically negative, so we take absolute
                premium_revenue_details.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': balance
                })
        
        # Get all revenue accounts if no specific premium accounts found
        if total_premium_revenue == 0:
            all_revenue_accounts = ChartOfAccounts.objects.filter(
                account_type='REVENUE',
                ifrs4_component='NONE',
                is_active=True
            )
            
            for account in all_revenue_accounts:
                balance = account.balance_by_date(transition_date)
                if balance != 0:
                    total_premium_revenue += abs(balance)
                    premium_revenue_details.append({
                        'account_code': account.account_code,
                        'account_name': account.account_name,
                        'balance': balance
                    })
        
        # For transition, insurance revenue equals the premium revenue earned
        # In ongoing operations, this would be calculated as LRC release
        calculated_insurance_revenue = total_premium_revenue
        
        return {
            'calculated_insurance_revenue': calculated_insurance_revenue,
            'premium_revenue_total': total_premium_revenue,
            'premium_revenue_details': premium_revenue_details,
            'calculation_method': 'PAA_TRANSITION',
            'calculation_date': transition_date,
            'notes': 'Transition calculation - ongoing revenue would be based on LRC release pattern'
        }
    
    @classmethod
    def _calculate_insurance_service_expenses_paa(cls, transition_date):
        """
        Calculate Insurance Service Expenses under PAA approach
        
        Insurance Service Expenses = Incurred Claims + Acquisition Costs + Other Insurance Expenses
        """
        from valuations.models import ChartOfAccounts
        from decimal import Decimal
        
        # Get Claims Expenses
        claims_expense_accounts = ChartOfAccounts.objects.filter(
            account_type__in=['EXPENSE', 'COST_OF_REVENUE'],
            is_active=True
        ).filter(
            account_name__icontains='claim'
        )
        
        total_claims_expenses = Decimal('0.00')
        claims_expense_details = []
        
        for account in claims_expense_accounts:
            balance = account.balance_by_date(transition_date)
            if balance != 0:
                total_claims_expenses += abs(balance)
                claims_expense_details.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': balance
                })
        
        # Get Acquisition Costs (Commission, etc.)
        acquisition_cost_accounts = ChartOfAccounts.objects.filter(
            account_type__in=['EXPENSE', 'COST_OF_REVENUE'],
            is_active=True
        ).filter(
            account_name__icontains='commission'
        ) | ChartOfAccounts.objects.filter(
            account_type__in=['EXPENSE', 'COST_OF_REVENUE'],
            is_active=True
        ).filter(
            account_name__icontains='acquisition'
        )
        
        total_acquisition_costs = Decimal('0.00')
        acquisition_cost_details = []
        
        for account in acquisition_cost_accounts:
            balance = account.balance_by_date(transition_date)
            if balance != 0:
                total_acquisition_costs += abs(balance)
                acquisition_cost_details.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': balance
                })
        
        # Get Other Insurance Expenses
        other_insurance_expenses = ChartOfAccounts.objects.filter(
            account_type__in=['EXPENSE', 'COST_OF_REVENUE'],
            ifrs4_component='NONE',
            is_active=True
        ).exclude(
            account_name__icontains='claim'
        ).exclude(
            account_name__icontains='commission'
        ).exclude(
            account_name__icontains='acquisition'
        )
        
        total_other_expenses = Decimal('0.00')
        other_expense_details = []
        
        for account in other_insurance_expenses:
            balance = account.balance_by_date(transition_date)
            if balance != 0:
                total_other_expenses += abs(balance)
                other_expense_details.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': balance
                })
        
        # Total Insurance Service Expenses
        calculated_insurance_service_expenses = total_claims_expenses + total_acquisition_costs + total_other_expenses
        
        return {
            'calculated_insurance_service_expenses': calculated_insurance_service_expenses,
            'claims_expenses_total': total_claims_expenses,
            'acquisition_costs_total': total_acquisition_costs,
            'other_expenses_total': total_other_expenses,
            'claims_expense_details': claims_expense_details,
            'acquisition_cost_details': acquisition_cost_details,
            'other_expense_details': other_expense_details,
            'calculation_method': 'PAA',
            'calculation_date': transition_date
        }

    @classmethod
    def _calculate_transition_balances_by_component(cls, transition_date):
        """
        Calculate transition balances by IFRS4 component and map to IFRS17 components
        Uses new PAA calculation methods for proper IFRS17 compliance
        """
        balances = {}

        # Get balances by IFRS4 component (legacy approach for reference)
        ifrs4_components = dict(IFRS4_COMPONENT_CHOICES)

        for ifrs4_component, component_name in ifrs4_components.items():
            if ifrs4_component == 'NONE':
                continue

            # Get all accounts with this IFRS4 component
            accounts = ChartOfAccounts.objects.filter(
                ifrs4_component=ifrs4_component,
                is_active=True
            )

            component_balance = Decimal('0.00')
            account_balances = []

            for account in accounts:
                account_balance = account.balance_by_date(transition_date)
                component_balance += account_balance
                account_balances.append({
                    'account_code': account.account_code,
                    'account_name': account.account_name,
                    'balance': account_balance
                })

            balances[ifrs4_component] = {
                'component_name': component_name,
                'total_balance': component_balance,
                'accounts': account_balances,
                'mapped_ifrs17_component': cls.IFRS4_TO_IFRS17_MAPPING.get(ifrs4_component, 'NONE')
            }

        # Calculate IFRS17 PAA balances using new methods
        try:
            # Calculate LRC using proper PAA methodology
            lrc_calculation = cls._calculate_lrc_paa(transition_date)
            balances['calculated_lrc'] = lrc_calculation['calculated_lrc']
            balances['lrc_calculation_details'] = lrc_calculation
            
            # Calculate LIC using proper PAA methodology
            lic_calculation = cls._calculate_lic_paa(transition_date)
            balances['calculated_lic'] = lic_calculation['calculated_lic']
            balances['lic_calculation_details'] = lic_calculation
            
            # Calculate Insurance Revenue using proper PAA methodology
            revenue_calculation = cls._calculate_insurance_revenue_paa(transition_date)
            balances['insurance_revenue'] = revenue_calculation['calculated_insurance_revenue']
            balances['insurance_revenue_details'] = revenue_calculation
            
            # Calculate Insurance Service Expenses using proper PAA methodology
            expense_calculation = cls._calculate_insurance_service_expenses_paa(transition_date)
            balances['insurance_expenses'] = expense_calculation['calculated_insurance_service_expenses']
            balances['insurance_expenses_details'] = expense_calculation
            
            # Add calculation metadata
            balances['calculation_method'] = 'IFRS17_PAA'
            balances['calculation_date'] = transition_date
            
        except Exception as e:
            logger.error(f"Error in PAA calculations: {str(e)}")
            # Fallback to legacy calculations if new methods fail
            
            # Legacy LRC calculation
            upr_balance = balances.get('UNEARNED_PREMIUM', {}).get('total_balance', Decimal('0.00'))
            dac_balance = balances.get('DAC', {}).get('total_balance', Decimal('0.00'))
            balances['calculated_lrc'] = upr_balance - abs(dac_balance)

            # Legacy LIC calculation
            ibnr_balance = balances.get('IBNR_RESERVES', {}).get('total_balance', Decimal('0.00'))
            claims_balance = balances.get('CLAIM_RESERVES', {}).get('total_balance', Decimal('0.00'))
            balances['calculated_lic'] = ibnr_balance + claims_balance

            # Legacy revenue calculation
            revenue_accounts = ChartOfAccounts.objects.filter(
                account_type='REVENUE',
                ifrs4_component='NONE',
                is_active=True
            )
            balances['insurance_revenue'] = Decimal('0.00')
            for account in revenue_accounts:
                balances['insurance_revenue'] += account.balance_by_date(transition_date)

            # Legacy expense calculation
            expense_accounts = ChartOfAccounts.objects.filter(
                account_type__in=['EXPENSE', 'COST_OF_REVENUE'],
                is_active=True
            ).exclude(ifrs4_component__in=['DAC', 'IBNR_RESERVES', 'CLAIM_RESERVES'])

            balances['insurance_expenses'] = Decimal('0.00')
            for account in expense_accounts:
                balances['insurance_expenses'] += account.balance_by_date(transition_date)
            
            balances['calculation_method'] = 'LEGACY_FALLBACK'
            balances['fallback_reason'] = str(e)

        logger.info(f"Transition balances by component calculated using {balances.get('calculation_method', 'UNKNOWN')}: {balances}")
        return balances

    @classmethod
    def _update_initial_balances(cls, balances, transition_date):
        """
        Create journal entries to update IFRS17 account balances during transition.
        
        This method creates journal entries for each IFRS17 account with non-zero balances,
        using a suspense account as the offsetting entry to maintain double-entry bookkeeping.
        
        Args:
            balances (dict): Dictionary containing calculated transition balances by component
            transition_date (date): The date of the IFRS17 transition
        """
        from valuations.models import JournalEntry
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        import uuid
        
        logger.info(f"Creating journal entries for IFRS17 initial balance updates on {transition_date}")
        
        # Get or create a suspense account for offsetting entries
        suspense_account, _ = ChartOfAccounts.objects.get_or_create(
            account_code='9999',
            defaults={
                'account_name': 'IFRS17 Transition Suspense',
                'account_type': 'SUSPENSE',
                'ifrs17_component': 'SUSPENSE',
                'description': 'Suspense account for IFRS17 transition journal entries',
                'allow_posting': True,
                'is_active': True,
                'parent_account': None
            }
        )
        
        # Generate a unique batch ID for all transition entries
        batch_id = f"IFRS17_TRANSITION_{transition_date.strftime('%Y%m%d')}_{uuid.uuid4().hex[:8]}"
        
        # Get the system user for journal entry creation
        User = get_user_model()
        system_user = User.objects.filter(is_superuser=True).first()
        
        journal_entries_created = []
        entry_counter = 1
        
        # Create journal entries for each IFRS17 component with non-zero balance
        for component_name, component_data in balances.items():
            if component_name == 'total_ifrs4_balances':
                continue  # Skip the total summary
                
            balance_amount = component_data.get('balance', Decimal('0.00'))
            
            if balance_amount == Decimal('0.00'):
                logger.info(f"Skipping {component_name} - zero balance")
                continue
            
            # Find the corresponding IFRS17 account
            ifrs17_account = None
            for account_key, account_config in cls.IFRS17_PAA_ACCOUNTS.items():
                if account_config['ifrs17_component'] == component_name:
                    try:
                        ifrs17_account = ChartOfAccounts.objects.get(
                            ifrs17_component=component_name,
                            account_type=account_config['account_type']
                        )
                        break
                    except ChartOfAccounts.DoesNotExist:
                        logger.warning(f"IFRS17 account not found for component {component_name}")
                        continue
            
            if not ifrs17_account:
                logger.warning(f"No IFRS17 account found for component {component_name}")
                continue
            
            # Determine debit and credit accounts based on account type and balance
            if ifrs17_account.account_type in ['ASSET', 'EXPENSE']:
                # For assets and expenses: positive balance = debit the account, credit suspense
                if balance_amount > 0:
                    debit_account = ifrs17_account
                    credit_account = suspense_account
                else:
                    # Negative balance = credit the account, debit suspense
                    debit_account = suspense_account
                    credit_account = ifrs17_account
                    balance_amount = abs(balance_amount)
            else:  # LIABILITY, REVENUE, EQUITY
                # For liabilities, revenue, equity: positive balance = credit the account, debit suspense
                if balance_amount > 0:
                    debit_account = suspense_account
                    credit_account = ifrs17_account
                else:
                    # Negative balance = debit the account, credit suspense
                    debit_account = ifrs17_account
                    credit_account = suspense_account
                    balance_amount = abs(balance_amount)
            
            # Generate unique entry number
            entry_number = f"IFRS17-INIT-{transition_date.strftime('%Y%m%d')}-{entry_counter:04d}"
            
            # Create the journal entry
            try:
                journal_entry = JournalEntry.objects.create(
                    entry_number=entry_number,
                    entry_date=transition_date,
                    posting_date=transition_date,
                    entry_type='ADJUSTING',
                    description=f'IFRS17 Initial Balance - {ifrs17_account.account_name}',
                    reference=f'IFRS17 Transition for {component_name}',
                    status='DRAFT',
                    debit_account=debit_account,
                    credit_account=credit_account,
                    amount=balance_amount,
                    functional_currency_amount=balance_amount,
                    currency=Currency.objects.get(code='USD'),  # Assuming USD as base currency
                    exchange_rate=Decimal('1.00'),
                    ifrs17_component=component_name,
                    prepared_by=system_user,
                    source_system='IFRS17_TRANSITION',
                    batch_id=batch_id,
                    notes=f'Initial balance journal entry for IFRS17 component {component_name} during transition'
                )
                
                journal_entries_created.append(journal_entry)
                entry_counter += 1
                
                logger.info(f"Created journal entry {entry_number}: "
                          f"Dr. {debit_account.account_name} / Cr. {credit_account.account_name} "
                          f"Amount: {balance_amount}")
                
            except Exception as e:
                logger.error(f"Failed to create journal entry for {component_name}: {str(e)}")
                continue
        
        logger.info(f"Successfully created {len(journal_entries_created)} journal entries for IFRS17 initial balances")
        logger.info(f"Batch ID: {batch_id}")
        
        return {
            'journal_entries_created': len(journal_entries_created),
            'batch_id': batch_id,
            'entries': journal_entries_created
        }

    @classmethod
    def _prepare_transition_data(cls, balances):
        """
        Prepare transition data for signals to create journal entries
        Returns structured data that signals can use to create appropriate entries
        """
        transition_data = {
            'reclassification_entries': [],
            'liability_establishment_entries': [],
            'dac_reclassification_entries': []
        }

        # Revenue reclassification data
        if 'insurance_revenue' in balances and balances['insurance_revenue'] != Decimal('0.00'):
            transition_data['reclassification_entries'].append({
                'type': 'REVENUE_RECLASSIFICATION',
                'amount': balances['insurance_revenue'],
                'source_components': ['NONE'],  # Regular revenue accounts
                'target_component': 'INSURANCE_REVENUE',
                'description': 'Reclassify IFRS4 revenue to IFRS17 Insurance Revenue'
            })

        # Expense reclassification data
        if 'insurance_expenses' in balances and balances['insurance_expenses'] != Decimal('0.00'):
            transition_data['reclassification_entries'].append({
                'type': 'EXPENSE_RECLASSIFICATION',
                'amount': balances['insurance_expenses'],
                'source_components': ['NONE'],  # Regular expense accounts
                'target_component': 'INS_EXP',
                'description': 'Reclassify IFRS4 expenses to IFRS17 Insurance Service Expenses'
            })

        # Liability establishment data
        if 'calculated_lrc' in balances and balances['calculated_lrc'] != Decimal('0.00'):
            transition_data['liability_establishment_entries'].append({
                'type': 'LRC_ESTABLISHMENT',
                'amount': balances['calculated_lrc'],
                'source_components': ['UNEARNED_PREMIUM', 'DAC'],  # UPR and DAC
                'target_component': 'LRC',
                'description': 'Establish Liability for Remaining Coverage (net of DAC)'
            })

        if 'calculated_lic' in balances and balances['calculated_lic'] != Decimal('0.00'):
            transition_data['liability_establishment_entries'].append({
                'type': 'LIC_ESTABLISHMENT',
                'amount': balances['calculated_lic'],
                'source_components': ['IBNR_RESERVES', 'CLAIM_RESERVES'],  # IBNR and Outstanding Claims
                'target_component': 'LIC',
                'description': 'Establish Liability for Incurred Claims'
            })

        # DAC reclassification data (from expense to asset)
        dac_balance = balances.get('DAC', {}).get('total_balance', Decimal('0.00'))
        if dac_balance != Decimal('0.00'):
            transition_data['dac_reclassification_entries'].append({
                'type': 'DAC_CAPITALIZATION',
                'amount': abs(dac_balance),  # Convert negative expense to positive asset
                'source_component': 'DAC',
                'description': 'Capitalize deferred acquisition costs as asset'
            })

        return transition_data

    @classmethod
    def get_ifrs4_component_balances(cls, as_of_date):
        """
        Utility method to get current balances by IFRS4 component
        """
        components_balance = {}

        for ifrs4_component, component_name in dict(ChartOfAccounts.IFRS4_COMPONENT_CHOICES).items():
            if ifrs4_component == 'NONE':
                continue

            accounts = ChartOfAccounts.objects.filter(
                ifrs4_component=ifrs4_component,
                is_active=True
            )

            total_balance = Decimal('0.00')
            for account in accounts:
                total_balance += account.balance_by_date(as_of_date)

            components_balance[ifrs4_component] = {
                'name': component_name,
                'balance': total_balance,
                'account_count': accounts.count()
            }

        return components_balance

    @classmethod
    def validate_transition_readiness(cls, transition_date):
        """
        Validate if system is ready for IFRS17 transition
        """
        validation_results = {
            'is_ready': True,
            'issues': [],
            'warnings': []
        }

        # Check if all required IFRS4 components have accounts
        required_components = ['UNEARNED_PREMIUM', 'IBNR_RESERVES', 'CLAIM_RESERVES', 'DAC']

        for component in required_components:
            accounts = ChartOfAccounts.objects.filter(
                ifrs4_component=component,
                is_active=True
            )

            if not accounts.exists():
                validation_results['is_ready'] = False
                validation_results['issues'].append(f'No accounts found for IFRS4 component: {component}')

            # Check if accounts have balances
            total_balance = Decimal('0.00')
            for account in accounts:
                total_balance += account.balance_by_date(transition_date)

            if total_balance == Decimal('0.00'):
                validation_results['warnings'].append(f'IFRS4 component {component} has zero balance')

        # Check if IFRS17 accounts already exist (should not for clean transition)
        ifrs17_accounts = ChartOfAccounts.objects.filter(
            ifrs17_component__isnull=False
        ).exclude(ifrs17_component='NONE')

        if ifrs17_accounts.exists():
            validation_results['warnings'].append(
                f'{ifrs17_accounts.count()} IFRS17 accounts already exist. They will be reused.'
            )

        return validation_results


# Signal handler example (to be placed in signals.py)
def create_ifrs17_transition_entries(sender, instance, created, **kwargs):
    """
    Example signal handler to create journal entries when IFRS17 transition is prepared
    This would be connected to whatever model stores the transition preparation data
    """
    if created and hasattr(instance, 'transition_data'):
        transition_data = instance.transition_data

        # Process reclassification entries
        for entry in transition_data.get('reclassification_entries', []):
            # Your journal entry creation logic here
            pass

        # Process liability establishment entries
        for entry in transition_data.get('liability_establishment_entries', []):
            # Your journal entry creation logic here
            pass

        # Process DAC reclassification entries
        for entry in transition_data.get('dac_reclassification_entries', []):
            # Your journal entry creation logic here
            pass


# Usage example
