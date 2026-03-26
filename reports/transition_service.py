import logging
from decimal import Decimal

from django.db import transaction

from valuations.services import get_or_create_suspense_account

logger = logging.getLogger('ifrs17_multitenant')


class IFRS17TransitionService:
    """
    Simplified IFRS17 Transition Service focusing on:
    1. Calculate LRC and LIC
    2. Show equity impact
    3. Calculate risk adjustment
    4. Create transition journal entries
    """

    # Risk adjustment configuration
    RISK_ADJUSTMENT_RATES = {
        'SHORT_TERM': Decimal('0.03'),  # 3% for short-term contracts
        'LONG_TERM': Decimal('0.08'),  # 8% for long-term contracts
        'HEALTH': Decimal('0.06'),  # 6% for health contracts
        'DEFAULT': Decimal('0.05')  # 5% default
    }

    # IFRS17 Component to Account Type mapping
    IFRS17_COMPONENT_CONFIG = {
        'LRC': {
            'account_type': 'OTHER_CURRENT_LIABILITY',
            'account_name': 'Liability for Remaining Coverage',
            'description': 'IFRS17 Liability for Remaining Coverage'
        },
        'LIC': {
            'account_type': 'OTHER_CURRENT_LIABILITY',
            'account_name': 'Liability for Incurred Claims',
            'description': 'IFRS17 Liability for Incurred Claims'
        },
        'RA': {
            'account_type': 'OTHER_CURRENT_LIABILITY',
            'account_name': 'Risk Adjustment',
            'description': 'IFRS17 Risk Adjustment for Non-Financial Risk'
        },
        'TRANSITION_EQUITY': {
            'account_type': 'EQUITY',
            'account_name': 'IFRS17 Transition Adjustment',
            'description': 'Equity adjustment from IFRS17 transition'
        },
        'INSURANCE_REVENUE': {
            'account_type': 'REVENUE',
            'account_name': 'Insurance Revenue',
            'description': 'IFRS17 Insurance Revenue'
        },
        'INS_EXP': {
            'account_type': 'EXPENSE',
            'account_name': 'Insurance Service Expenses',
            'description': 'IFRS17 Insurance Service Expenses'
        }
    }

    # Account type to code range mapping for auto-generation
    ACCOUNT_TYPE_RANGES = {
        'ASSET': (1000, 1999),
        'LIABILITY': (2000, 2999),
        'EQUITY': (3000, 3999),
        'REVENUE': (4000, 4999),
        'EXPENSE': (5000, 5999)
    }

    @classmethod
    def _get_ifrs17_component_config(cls, ifrs17_component):
        """
        Get configuration for an IFRS17 component
        """
        return cls.IFRS17_COMPONENT_CONFIG.get(ifrs17_component, {
            'account_type': 'LIABILITY',
            'account_name': f'IFRS17 {ifrs17_component}',
            'description': f'IFRS17 Component - {ifrs17_component}'
        })

    @classmethod
    def _generate_account_code(cls, account_type, ifrs17_component=None):
        """
        Auto-generate account code based on account type and IFRS17 component

        Args:
            account_type: The type of account (LIABILITY, ASSET, EQUITY, etc.)
            ifrs17_component: Optional IFRS17 component for specific coding

        Returns:
            str: Generated account code
        """
        from valuations.models import ChartOfAccounts

        if account_type not in cls.ACCOUNT_TYPE_RANGES:
            raise ValueError(f"Unknown account type: {account_type}")

        start_range, end_range = cls.ACCOUNT_TYPE_RANGES[account_type]

        # Try to find the next available code in the range
        existing_codes = ChartOfAccounts.objects.filter(
            account_code__regex=r'^\d{4}$'  # Only 4-digit codes
        ).values_list('account_code', flat=True)

        existing_codes = {int(code) for code in existing_codes if code.isdigit()}

        # Find first available code in range
        for code in range(start_range, end_range + 1):
            if code not in existing_codes:
                return str(code)

        # If no codes available, use the start code with a suffix
        return f"{start_range}A"

    @classmethod
    def _get_or_create_account(cls, ifrs17_component, user, currency=None, account_name=None, account_type=None):
        """
        Get existing account or create new one for IFRS17 with auto-generated code

        Args:
            ifrs17_component: The IFRS17 component code
            account_name: Optional custom account name
            account_type: Optional custom account type

        Returns:
            ChartOfAccounts: The account object
        """
        from valuations.models import ChartOfAccounts

        if currency:
            # Try to find existing account first
            existing_account = ChartOfAccounts.objects.filter(
                ifrs17_component=ifrs17_component,
                currency=currency,
                is_active=True
            ).first()
        else:
            # Try to find existing account first
            existing_account = ChartOfAccounts.objects.filter(
                ifrs17_component=ifrs17_component,
                # currency=currency,
                is_active=True
            ).first()

        if existing_account:
            logger.info(f"Found existing account for {ifrs17_component}: {existing_account.account_code}")
            return existing_account

        # Get configuration for this component
        config = cls._get_ifrs17_component_config(ifrs17_component)

        # Use provided values or fall back to config
        final_account_type = account_type or config['account_type']
        final_account_name = account_name or config['account_name']

        # Generate account code
        account_code = cls._generate_account_code(final_account_type, ifrs17_component)

        # Get default currency
        if currency is None:
            from valuations.models import Currency
            try:
                currency = Currency.objects.get(code='ZWL')
            except Currency.DoesNotExist:
                currency = Currency.objects.first()
                if not currency:
                    raise ValueError("No currency found in system")

        # Create new account
        account = ChartOfAccounts.objects.create(
            account_code=account_code,
            account_name=final_account_name,
            account_type=final_account_type,
            ifrs17_component=ifrs17_component,
            ifrs4_component='NONE',  # Pure IFRS17 account
            description=config.get('description', f'IFRS17 Account for {ifrs17_component}'),
            currency=currency,
            is_active=True,
            allow_posting=True,
            is_system_account=True,
            created_by=user,
        )

        logger.info(f"Created new IFRS17 account: {account_code} - {final_account_name} for {ifrs17_component}")
        return account

    @classmethod
    def calculate_lrc(cls, transition_date, created_by=None):
        """
        Calculate Liability for Remaining Coverage (LRC) and create journal entries
        LRC = Unearned Premium Reserve - Deferred Acquisition Costs
        """
        from valuations.models import ChartOfAccounts, JournalEntry

        # Get Unearned Premium Reserve (UPR) accounts
        upr_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='UNEARNED_PREMIUM',
            is_active=True
        )

        # Get Deferred Acquisition Costs (DAC) accounts
        dac_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='DAC',
            is_active=True
        )

        total_upr = Decimal('0.00')
        total_dac = Decimal('0.00')
        journal_entries = []
        # Clear UPR accounts
        for account in upr_accounts:
            balance = account.balance_by_date(transition_date)
            if balance != Decimal('0.00'):
                # Determine clearing entry based on normal balance
                if account.normal_balance == 'CREDIT':
                    # For credit normal balance, debit to clear (reduce liability)
                    debit_account = account
                    credit_account = cls._get_or_create_account('LRC', created_by, account.currency)
                    amount = abs(balance)
                else:
                    # For debit normal balance, credit to clear (reduce asset)
                    debit_account = cls._get_or_create_account('LRC', created_by, account.currency)
                    credit_account = account
                    amount = abs(balance)

                je = JournalEntry.objects.create(
                    entry_date=transition_date,
                    description=f'IFRS17 Transition - Clear UPR ({account.account_code})',
                    debit_account=debit_account,
                    credit_account=credit_account,
                    amount=amount,
                    currency=account.currency,
                    entry_type='ADJUSTING',
                    status='POSTED',
                    created_by=created_by
                )
                journal_entries.append(je)
                total_upr += balance

        # Clear DAC accounts
        for account in dac_accounts:
            balance = account.balance_by_date(transition_date)
            if balance != Decimal('0.00'):
                # Determine clearing entry based on normal balance
                if account.normal_balance == 'DEBIT':
                    # For debit normal balance, credit to clear (reduce asset)
                    debit_account = cls._get_or_create_account('LRC', created_by, account.currency)
                    credit_account = account
                else:
                    # For credit normal balance, debit to clear (reduce liability)
                    debit_account = account
                    credit_account = cls._get_or_create_account('LRC', created_by, account.currency)
                amount = abs(balance)
                je = JournalEntry.objects.create(
                    entry_date=transition_date,
                    description=f'IFRS17 Transition - Clear DAC ({account.account_code})',
                    debit_account=debit_account,
                    credit_account=credit_account,
                    amount=amount,
                    currency=account.currency,
                    entry_type='ADJUSTING',
                    status='POSTED',
                    created_by=created_by
                )
                journal_entries.append(je)
                total_dac += abs(balance)  # DAC is typically negative, so take absolute

        # Calculate LRC
        calculated_lrc = total_upr - total_dac

        return {
            'lrc_amount': calculated_lrc,
            'components': {
                'unearned_premium_reserve': total_upr,
                'deferred_acquisition_costs': total_dac
            },
            'journal_entries': journal_entries,
            'calculation': f"LRC = UPR ({total_upr}) - DAC ({total_dac}) = {calculated_lrc}"
        }

    @classmethod
    def calculate_lic(cls, transition_date, contract_type='DEFAULT', config_instance=None, created_by=None):
        """
        Calculate Liability for Incurred Claims (LIC) and create journal entries
        LIC = Outstanding Claims + IBNR Reserves + Risk Adjustment
        """
        from valuations.models import ChartOfAccounts, JournalEntry

        # Get Outstanding Claims accounts
        claims_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='CLAIM_RESERVES',
            is_active=True
        )

        # Get IBNR Reserves accounts
        ibnr_accounts = ChartOfAccounts.objects.filter(
            ifrs4_component='IBNR_RESERVES',
            is_active=True
        )

        total_claims = Decimal('0.00')
        total_ibnr = Decimal('0.00')
        journal_entries = []

        default_currency = None

        # Clear Claims Reserves accounts
        for account in claims_accounts:
            balance = account.balance_by_date(transition_date)
            default_currency = account.currency
            if balance != Decimal('0.00'):
                # Determine clearing entry based on normal balance
                if account.normal_balance == 'CREDIT':
                    debit_account = account
                    credit_account = cls._get_or_create_account('LIC', created_by, account.currency)
                else:
                    # For debit normal balance, credit to clear (reduce asset)
                    debit_account = cls._get_or_create_account('LIC', created_by, account.currency)
                    credit_account = account
                amount = abs(balance)
                je = JournalEntry.objects.create(
                    entry_date=transition_date,
                    description=f'IFRS17 Transition - Clear Claims Reserves ({account.account_code})',
                    debit_account=debit_account,
                    credit_account=credit_account,
                    amount=amount,
                    currency=account.currency,
                    entry_type='ADJUSTING',
                    status='POSTED',
                    created_by=created_by
                )
                journal_entries.append(je)
                total_claims += balance

        # Clear IBNR Reserves accounts
        for account in ibnr_accounts:
            default_currency = account.currency
            balance = account.balance_by_date(transition_date)
            if balance != Decimal('0.00'):
                # Determine clearing entry based on normal balance
                if account.normal_balance == 'CREDIT':
                    # For credit normal balance, debit to clear (reduce liability)
                    debit_account = account
                    credit_account = cls._get_or_create_account('LIC', created_by, account.currency)
                else:
                    # For debit normal balance, credit to clear (reduce asset)
                    debit_account = cls._get_or_create_account('LIC', created_by, account.currency)
                    credit_account = account
                amount = abs(balance)
                je = JournalEntry.objects.create(
                    entry_date=transition_date,
                    description=f'IFRS17 Transition - Clear IBNR Reserves ({account.account_code})',
                    debit_account=debit_account,
                    credit_account=credit_account,
                    amount=amount,
                    currency=account.currency,
                    entry_type='ADJUSTING',
                    status='POSTED',
                    created_by=created_by
                )
                journal_entries.append(je)
                total_ibnr += balance

        # Calculate basic LIC without risk adjustment
        basic_lic = total_claims + total_ibnr

        # Calculate risk adjustment using PAAConfiguration
        risk_adjustment = cls.calculate_risk_adjustment(
            basic_lic,
            contract_type,
            config_instance
        )

        # Create journal entry for risk adjustment
        if risk_adjustment != Decimal('0.00'):
            lic_account = cls._get_or_create_account('INS_EXP', created_by, default_currency)
            risk_adj_account = cls._get_or_create_account('RA', created_by, default_currency)

            je_ra = JournalEntry.objects.create(
                entry_date=transition_date,
                description='IFRS17 Transition - Risk Adjustment for LIC',
                debit_account=lic_account,  # DEBIT: Increase LIC liability
                credit_account=risk_adj_account,  #Establish risk adjustment liability
                amount=risk_adjustment,
                currency=default_currency,
                entry_type='ADJUSTING',
                status='POSTED',
                created_by=created_by
            )
            journal_entries.append(je_ra)

        # Total LIC including risk adjustment
        calculated_lic = basic_lic + risk_adjustment

        return {
            'lic_amount': calculated_lic,
            'components': {
                'outstanding_claims': total_claims,
                'ibnr_reserves': total_ibnr,
                'risk_adjustment': risk_adjustment,
                'basic_lic_before_ra': basic_lic
            },
            'journal_entries': journal_entries,
            'calculation': f"LIC = Claims ({total_claims}) + IBNR ({total_ibnr}) + Risk Adj ({risk_adjustment}) = {calculated_lic}"
        }

    # @classmethod
    # def calculate_lrc(cls, transition_date):
    #     """
    #     Calculate Liability for Remaining Coverage (LRC)
    #     LRC = Unearned Premium Reserve - Deferred Acquisition Costs
    #     """
    #     from valuations.models import ChartOfAccounts
    #
    #     # Get Unearned Premium Reserve (UPR)
    #     upr_accounts = ChartOfAccounts.objects.filter(
    #         ifrs4_component='UNEARNED_PREMIUM',
    #         is_active=True
    #     )
    #     total_upr = Decimal('0.00')
    #     for account in upr_accounts:
    #         total_upr += account.balance_by_date(transition_date)
    #
    #     # Get Deferred Acquisition Costs (DAC) - typically negative (asset)
    #     dac_accounts = ChartOfAccounts.objects.filter(
    #         ifrs4_component='DAC',
    #         is_active=True
    #     )
    #     total_dac = Decimal('0.00')
    #     for account in dac_accounts:
    #         total_dac += abs(account.balance_by_date(transition_date))  # Take absolute value
    #
    #     # Calculate LRC
    #     calculated_lrc = total_upr - total_dac
    #
    #     return {
    #         'lrc_amount': calculated_lrc,
    #         'components': {
    #             'unearned_premium_reserve': total_upr,
    #             'deferred_acquisition_costs': total_dac
    #         },
    #         'calculation': f"LRC = UPR ({total_upr}) - DAC ({total_dac}) = {calculated_lrc}"
    #     }
    #
    #
    # @classmethod
    # def calculate_lic(cls, transition_date, contract_type='DEFAULT', config_instance=None):
    #     """
    #     Calculate Liability for Incurred Claims (LIC)
    #     LIC = Outstanding Claims + IBNR Reserves + Risk Adjustment
    #     """
    #     from valuations.models import ChartOfAccounts
    #
    #     # Get Outstanding Claims
    #     claims_accounts = ChartOfAccounts.objects.filter(
    #         ifrs4_component='CLAIM_RESERVES',
    #         is_active=True
    #     )
    #     total_claims = Decimal('0.00')
    #     for account in claims_accounts:
    #         total_claims += account.balance_by_date(transition_date)
    #
    #     # Get IBNR Reserves
    #     ibnr_accounts = ChartOfAccounts.objects.filter(
    #         ifrs4_component='IBNR_RESERVES',
    #         is_active=True
    #     )
    #     total_ibnr = Decimal('0.00')
    #     for account in ibnr_accounts:
    #         total_ibnr += account.balance_by_date(transition_date)
    #
    #     # Calculate basic LIC without risk adjustment
    #     basic_lic = total_claims + total_ibnr
    #
    #     # Calculate risk adjustment using PAAConfiguration
    #     risk_adjustment = cls.calculate_risk_adjustment(
    #         basic_lic,
    #         contract_type,
    #         config_instance
    #     )
    #
    #     # Total LIC including risk adjustment
    #     calculated_lic = basic_lic + risk_adjustment
    #
    #     return {
    #         'lic_amount': calculated_lic,
    #         'components': {
    #             'outstanding_claims': total_claims,
    #             'ibnr_reserves': total_ibnr,
    #             'risk_adjustment': risk_adjustment,
    #             'basic_lic_before_ra': basic_lic
    #         },
    #         'calculation': f"LIC = Claims ({total_claims}) + IBNR ({total_ibnr}) + Risk Adj ({risk_adjustment}) = {calculated_lic}"
    #     }

    @classmethod
    def validate_transition_readiness(cls, transition_date):
        """
        Validate if system is ready for IFRS17 transition
        """
        from valuations.models import ChartOfAccounts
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

    @classmethod
    def calculate_risk_adjustment(cls, base_amount, contract_type='DEFAULT', config_instance=None):
        """
        Calculate risk adjustment for non-financial risk using PAAConfiguration settings

        Args:
            base_amount: The base amount (typically incurred claims) to apply risk adjustment to
            contract_type: Type of contract for potential rate variations
            config_instance: Optional PAAConfiguration instance, will use latest if not provided

        Returns:
            Decimal: Calculated risk adjustment amount
        """
        from core.models import PAAConfiguration

        try:
            # Get configuration - use provided instance or get the latest
            if config_instance is None:
                config_instance = PAAConfiguration.objects.filter(is_active=True).latest('created_at')

            method = config_instance.risk_adjustment_method
            percentage = config_instance.risk_adjustment_percentage
            logger.info(f"Calculating risk adjustment using method: {method}, percentage: {percentage}%")
            if method == 'PERCENTAGE_OF_CLAIMS':
                # Simple percentage of claims method
                risk_adjustment = base_amount * (percentage / Decimal('100.00'))
            elif method == 'COST_OF_CAPITAL':
                # Cost of capital method
                cost_of_capital_rate = config_instance.cost_of_capital_rate
                risk_adjustment = base_amount * cost_of_capital_rate
            elif method == 'CONFIDENCE_LEVEL':
                # Confidence level method (using risk_adjustment_level as confidence %)
                confidence_level = config_instance.risk_adjustment_level / Decimal('100.00')
                # Simplified implementation - in practice this would involve statistical calculations
                risk_adjustment = base_amount * (Decimal('1.00') - confidence_level) * Decimal('0.1')

            elif method == 'EXPLICIT_AMOUNT':
                # For explicit amount, we'd need additional configuration
                # Using percentage as fallback for now
                risk_adjustment = base_amount * (percentage / Decimal('100.00'))
                logger.warning("Explicit amount method selected, but using percentage as fallback")

            else:
                # Fallback to default percentage method
                risk_adjustment = base_amount * (percentage / Decimal('100.00'))
                logger.warning(f"Unknown risk adjustment method: {method}, using percentage fallback")

            logger.info(f"Risk adjustment calculated: {base_amount} × {method} = {risk_adjustment}")
            return risk_adjustment

        except PAAConfiguration.DoesNotExist:
            # Fallback to original method if no configuration exists
            logger.warning("No PAAConfiguration found, using default risk adjustment calculation")
            if contract_type in cls.RISK_ADJUSTMENT_RATES:
                rate = cls.RISK_ADJUSTMENT_RATES[contract_type]
            else:
                rate = cls.RISK_ADJUSTMENT_RATES['DEFAULT']

            risk_adjustment = base_amount * rate
            logger.info(f"Fallback risk adjustment: {base_amount} × {rate} = {risk_adjustment}")
            return risk_adjustment

        except Exception as e:
            logger.error(f"Error calculating risk adjustment: {str(e)}")
            # Ultimate fallback
            risk_adjustment = base_amount * Decimal('0.05')  # 5% default
            logger.info(f"Error fallback risk adjustment: {base_amount} × 0.05 = {risk_adjustment}")
            return risk_adjustment

    @classmethod
    def calculate_equity_impact(cls, lrc_amount, lic_amount, total_ifrs4_liabilities):
        """
        Calculate the impact on equity from the transition
        Equity Impact = (LRC + LIC) - Total IFRS4 Liabilities
        """
        total_ifrs17_liabilities = lrc_amount + lic_amount
        equity_impact = total_ifrs17_liabilities - total_ifrs4_liabilities

        impact_type = "Increase" if equity_impact > 0 else "Decrease"

        return {
            'equity_impact_amount': equity_impact,
            'impact_type': impact_type,
            'components': {
                'total_ifrs4_liabilities': total_ifrs4_liabilities,
                'total_ifrs17_liabilities': total_ifrs17_liabilities,
                'lrc_contribution': lrc_amount,
                'lic_contribution': lic_amount
            },
            'calculation': f"Equity Impact = (LRC {lrc_amount} + LIC {lic_amount}) - IFRS4 Liabilities {total_ifrs4_liabilities} = {equity_impact} ({impact_type})"
        }

    @classmethod
    def get_total_ifrs4_liabilities(cls, transition_date):
        """
        Get total IFRS4 insurance liabilities to be transitioned
        """
        from valuations.models import ChartOfAccounts

        ifrs4_components = ['UNEARNED_PREMIUM', 'CLAIM_RESERVES', 'IBNR_RESERVES']

        total_liabilities = Decimal('0.00')
        component_details = {}

        for component in ifrs4_components:
            accounts = ChartOfAccounts.objects.filter(
                ifrs4_component=component,
                is_active=True
            )
            component_balance = Decimal('0.00')
            for account in accounts:
                component_balance += account.balance_by_date(transition_date)

            total_liabilities += component_balance
            component_details[component] = component_balance

        return {
            'total_liabilities': total_liabilities,
            'component_details': component_details
        }

    @classmethod
    def create_transition_journal_entries(cls, transition_date, lrc_amount, lic_amount, equity_impact, created_by=None):
        """
        Create journal entries for IFRS17 transition using auto-generated accounts
        """
        from valuations.models import JournalEntry

        logger.info("Creating IFRS17 transition journal entries...")

        # Get or create required accounts using IFRS17 components
        lrc_account = cls._get_or_create_account('LRC', created_by)
        lic_account = cls._get_or_create_account('LIC', created_by)
        transition_equity_account = cls._get_or_create_account('TRANSITION_EQUITY', created_by)

        # Get IFRS4 accounts to clear
        ifrs4_accounts = cls._get_ifrs4_accounts_to_clear(transition_date)

        journal_entries = []

        # Journal Entry 1: Establish LRC and clear IFRS4 UPR/DAC
        if lrc_amount != Decimal('0.00'):
            je1 = JournalEntry.objects.create(
                entry_date=transition_date,
                description='IFRS17 Transition - Establish LRC',
                debit_account=ifrs4_accounts['UNEARNED_PREMIUM']['account'],
                credit_account=lrc_account,
                amount=lrc_amount,
                entry_type='ADJUSTING',
                currency=lrc_account.currency,
                status='POSTED',
                created_by=created_by
            )
            journal_entries.append(je1)
            logger.info(f"Created LRC entry: {lrc_amount} using account {lrc_account.account_code}")

        # Journal Entry 2: Establish LIC and clear IFRS4 claims reserves
        if lic_amount != Decimal('0.00'):
            je2 = JournalEntry.objects.create(
                entry_date=transition_date,
                description='IFRS17 Transition - Establish LIC',
                debit_account=ifrs4_accounts['CLAIM_RESERVES']['account'],
                credit_account=lic_account,
                amount=lic_amount,
                entry_type='ADJUSTING',
                status='POSTED',
                currency=lic_account.currency,
                created_by=created_by
            )
            journal_entries.append(je2)
            logger.info(f"Created LIC entry: {lic_amount} using account {lic_account.account_code}")

        # Journal Entry 3: Equity adjustment for transition difference
        if equity_impact != Decimal('0.00'):
            if equity_impact > 0:
                # Debit equity (decrease), credit LRC (increase liability)
                debit_account = transition_equity_account
                credit_account = lrc_account
            else:
                # Credit equity (increase), debit LRC (decrease liability)
                debit_account = lrc_account
                credit_account = transition_equity_account

            je3 = JournalEntry.objects.create(
                entry_date=transition_date,
                description='IFRS17 Transition - Equity Adjustment',
                debit_account=debit_account,
                credit_account=credit_account,
                amount=abs(equity_impact),
                entry_type='ADJUSTING',
                currency=lrc_account.currency,
                created_by=created_by,
                status='POSTED',
            )
            journal_entries.append(je3)
            logger.info(f"Created equity adjustment entry: {equity_impact}")

        return {
            'journal_entries_created': len(journal_entries),
            'entries': journal_entries,
            'accounts_used': {
                'lrc_account': lrc_account.account_code,
                'lic_account': lic_account.account_code,
                'equity_account': transition_equity_account.account_code
            },
            'summary': {
                'lrc_established': lrc_amount,
                'lic_established': lic_amount,
                'equity_adjustment': equity_impact
            }
        }

    @classmethod
    def _get_ifrs4_accounts_to_clear(cls, transition_date):
        """
        Get the main IFRS4 accounts that need to be cleared
        """
        from valuations.models import ChartOfAccounts

        accounts = {}
        components = ['UNEARNED_PREMIUM', 'CLAIM_RESERVES', 'IBNR_RESERVES', 'DAC']

        for component in components:
            account = ChartOfAccounts.objects.filter(
                ifrs4_component=component,
                is_active=True
            ).first()

            if account:
                balance = account.balance_by_date(transition_date)
                accounts[component] = {
                    'account': account,
                    'balance': balance
                }
            else:
                logger.warning(f"No account found for IFRS4 component: {component}")

        return accounts

    @classmethod
    def execute_transition(cls, transition_date, contract_type='DEFAULT', config_instance=None, created_by=None):
        """
        Execute the complete IFRS17 transition process
        First clears existing ADJUSTING journal entries for the transition date
        """
        logger.info(f"Starting IFRS17 transition for {transition_date}")

        try:
            with transaction.atomic():
                # Clear existing ADJUSTING journal entries for this transition date first
                cleared_count = cls._clear_existing_adjusting_entries(transition_date)
                logger.info(f"Cleared {cleared_count} existing ADJUSTING journal entries for {transition_date}")

                # 1. Calculate LRC and create journal entries
                lrc_result = cls.calculate_lrc(transition_date, created_by)
                lrc_amount = lrc_result['lrc_amount']

                # 2. Calculate LIC with risk adjustment and create journal entries
                lic_result = cls.calculate_lic(transition_date, contract_type, config_instance, created_by)
                lic_amount = lic_result['lic_amount']

                # 3. Get total IFRS4 liabilities
                ifrs4_liabilities = cls.get_total_ifrs4_liabilities(transition_date)
                total_ifrs4_liabilities = ifrs4_liabilities['total_liabilities']

                # 4. Calculate equity impact
                equity_result = cls.calculate_equity_impact(
                    lrc_amount,
                    lic_amount,
                    total_ifrs4_liabilities
                )
                equity_impact = equity_result['equity_impact_amount']

                logger.info(f"IFRS17 transition complete for {transition_date}: {equity_impact}")
                # 5. Create equity adjustment journal entry if needed
                equity_journal_entries = []
                if equity_impact != Decimal('0.00'):
                    from valuations.models import Currency
                    try:
                        currency = Currency.objects.get(code='ZWL')
                    except Currency.DoesNotExist:
                        currency = Currency.objects.first()
                        if not currency:
                            raise ValueError("No currency found in system")
                    equity_entry = cls._create_equity_adjustment_entry(
                        transition_date, equity_impact, created_by, currency
                    )
                    if equity_entry:
                        equity_journal_entries.append(equity_entry)

                # Combine all journal entries
                all_journal_entries = (
                        lrc_result.get('journal_entries', []) +
                        lic_result.get('journal_entries', []) +
                        equity_journal_entries
                )

                # Prepare final results
                transition_results = {
                    'success': True,
                    'transition_date': transition_date,
                    'cleared_existing_entries': cleared_count,
                    'calculations': {
                        'lrc': lrc_result,
                        'lic': lic_result,
                        'equity_impact': equity_result,
                        'ifrs4_liabilities': ifrs4_liabilities
                    },
                    'journal_entries': {
                        'total_created': len(all_journal_entries),
                        'lrc_entries': len(lrc_result.get('journal_entries', [])),
                        'lic_entries': len(lic_result.get('journal_entries', [])),
                        'equity_entries': len(equity_journal_entries),
                        'all_entries': all_journal_entries
                    },
                    'summary': {
                        'lrc_established': lrc_amount,
                        'lic_established': lic_amount,
                        'risk_adjustment': lic_result['components']['risk_adjustment'],
                        'equity_impact': equity_impact,
                        'equity_impact_type': equity_result['impact_type']
                    }
                }

                logger.info("IFRS17 transition completed successfully")
                return transition_results

        except Exception as e:
            logger.error(f"IFRS17 transition failed: {str(e)}")
            return {
                'success': False,
                'error': str(e),
                'transition_date': transition_date
            }

    @classmethod
    def _create_equity_adjustment_entry(cls, transition_date, equity_impact, created_by=None, currency=None):
        """
        Create equity adjustment journal entry - CORRECT TREATMENT
        """
        from valuations.models import JournalEntry

        if equity_impact == Decimal('0.00'):
            return None

        transition_equity_account = cls._get_or_create_account('TRANSITION_EQUITY', created_by)
        suspense_account = get_or_create_suspense_account(user=created_by, currency=currency)

        if equity_impact > 0:
            # IFRS17 liabilities > IFRS4 liabilities → EQUITY DECREASE
            # DEBIT: Equity (decrease), CREDIT: Temporary Suspense Account
            debit_account = transition_equity_account
            credit_account = suspense_account
            description = 'IFRS17 Transition - Equity Decrease (Higher Liabilities)'

        else:
            # IFRS17 liabilities < IFRS4 liabilities → EQUITY INCREASE
            # DEBIT: Temporary Suspense Account, CREDIT: Equity (increase)
            debit_account = suspense_account
            credit_account = transition_equity_account
            description = 'IFRS17 Transition - Equity Increase (Lower Liabilities)'

        je = JournalEntry.objects.create(
            entry_date=transition_date,
            description=description,
            debit_account=debit_account,
            credit_account=credit_account,
            amount=abs(equity_impact),
            currency=transition_equity_account.currency,
            entry_type='ADJUSTING',
            status='POSTED',
            created_by=created_by
        )

        return je

    @classmethod
    def _clear_existing_adjusting_entries(cls, transition_date):
        """
        Clear existing ADJUSTING journal entries for the transition date
        This prevents duplicate entries when re-running the transition

        Args:
            transition_date: Date for which to clear adjusting entries

        Returns:
            int: Number of entries cleared
        """
        from valuations.models import JournalEntry

        try:
            # Find and delete ADJUSTING entries for the transition date
            adjusting_entries = JournalEntry.objects.filter(
                entry_date=transition_date,
                entry_type='ADJUSTING',
                description__icontains='IFRS17 Transition'  # More specific to avoid deleting other adjusting entries
            )

            count = adjusting_entries.count()

            if count > 0:
                logger.info(f"Found {count} existing IFRS17 transition adjusting entries for {transition_date}")
                deleted_count, _ = adjusting_entries.delete()
                logger.info(f"Deleted {deleted_count} existing IFRS17 transition adjusting entries")
                return deleted_count
            else:
                logger.info(f"No existing IFRS17 transition adjusting entries found for {transition_date}")
                return 0

        except Exception as e:
            logger.error(f"Error clearing existing adjusting entries: {str(e)}")
            # Don't raise the exception - we still want to attempt the transition
            # but log the error clearly
            return 0

    @classmethod
    def generate_transition_report(cls, transition_results):
        """
        Generate a simple transition report
        """
        if not transition_results['success']:
            return f"Transition failed: {transition_results['error']}"

        calculations = transition_results['calculations']
        summary = transition_results['summary']
        journal_info = transition_results['journal_entries']['accounts_used']

        report = f"""
    IFRS17 TRANSITION REPORT
    ========================
    Transition Date: {transition_results['transition_date']}

    CLEANUP:
    --------
    - Existing adjusting entries cleared: {transition_results.get('cleared_existing_entries', 0)}

    CALCULATIONS:
    -------------
    1. Liability for Remaining Coverage (LRC):
       {calculations['lrc']['calculation']}

    2. Liability for Incurred Claims (LIC):
       {calculations['lic']['calculation']}

    3. Equity Impact:
       {calculations['equity_impact']['calculation']}

    ACCOUNTS USED:
    --------------
    - LRC Account: {journal_info['lrc_account']}
    - LIC Account: {journal_info['lic_account']} 
    - Equity Account: {journal_info['equity_account']}

    SUMMARY:
    --------
    - LRC Established: {summary['lrc_established']:,.2f}
    - LIC Established: {summary['lic_established']:,.2f}
    - Risk Adjustment: {summary['risk_adjustment']:,.2f}
    - Equity Impact: {summary['equity_impact']:,.2f} ({summary['equity_impact_type']})

    JOURNAL ENTRIES:
    ----------------
    {transition_results['journal_entries']['journal_entries_created']} journal entries created
        """

        return report

'''
Example
def run_ifrs17_transition(request):
    """
    Example of how to use the transition service
    """
    from datetime import date

    # Execute transition
    results = IFRS17TransitionService.execute_transition(
        transition_date=date(2023, 1, 1),
        risk_adjustment_rate=Decimal('0.05'),  # Optional: override default rate
        created_by=request.user  # If in Django view context
    )

    # Generate report
    if results['success']:
        report = IFRS17TransitionService.generate_transition_report(results)
        logger.debug(report)
    else:
        logger.error(f"Transition failed: {results['error']}")

    return results

'''
