from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django_tenants.utils import schema_context

from tenants.models import Tenant, Domain
from core.models import Country, Currency, BusinessUnit, PAAConfiguration
from insurance_contracts.models import (
    ProductLine, Portfolio, ProductType, CohortGroup, InsuranceContract,
    Claim, ClaimPayment, Commission
)
from assumptions.models import AssumptionSet, DiscountCurve, DiscountRate
from valuations.models import ChartOfAccounts, MeasurementPeriod, ValuationRun
from reports.services import IFRS17TransitionService

User = get_user_model()


@dataclass(frozen=True)
class ProductSeed:
    code: str
    name: str
    line_code: str
    portfolio_code: str
    currency_code: str
    expected_loss_ratio: Decimal
    expense_ratio: Decimal
    risk_adjustment_rate: Decimal


class Command(BaseCommand):
    help = "Create a Zimbabwe funeral policy tenant using PAA with products, contracts, curves, runs, and IFRS4→IFRS17 transition."

    def add_arguments(self, parser):
        parser.add_argument("--schema_name", type=str, default="funeral_paa_zw", help="Tenant schema name")
        parser.add_argument("--name", type=str, default="Funeral PAA Zimbabwe", help="Tenant display name")
        parser.add_argument("--domain", type=str, default="funeral-zw.localhost", help="Tenant domain")
        parser.add_argument("--contracts", type=int, default=900, help="Number of contracts to create")
        parser.add_argument("--seed", type=int, default=17, help="Random seed for reproducibility")
        parser.add_argument("--skip-contracts", action="store_true", help="Skip contract data creation and go straight to chart of accounts")

    def handle(self, *args, **options):
        schema_name: str = options["schema_name"]
        tenant_name: str = options["name"]
        domain_name: str = options["domain"]
        contracts_total: int = int(options["contracts"])
        random_seed: int = int(options["seed"])
        skip_contracts: bool = options.get("skip_contracts", False)

        random.seed(random_seed)

        with transaction.atomic():
            system_user = self._get_or_create_system_user()

            tenant = self._get_or_create_tenant(schema_name=schema_name, name=tenant_name, domain=domain_name)

            with schema_context(tenant.schema_name):
                # 1) Country (Zimbabwe) + 2) currencies (USD, ZWG)
                zimbabwe = self._get_or_create_zimbabwe(system_user)
                usd = self._get_or_create_currency(code="USD", name="US Dollar", symbol="$", system_user=system_user)
                zwg = self._get_or_create_currency(code="ZWG", name="Zimbabwe Gold", symbol="ZWG", system_user=system_user)

                # 3) two business units (same country, different functional currencies)
                bu_usd = self._get_or_create_business_unit(
                    code="ZW_FUN_USD",
                    name="FuneralCo Zimbabwe (USD)",
                    legal_name="FuneralCo Zimbabwe (Private) Limited",
                    country=zimbabwe,
                    functional_currency=usd,
                    presentation_currency=usd,
                    jurisdiction="Zimbabwe (USD reporting)",
                    license_number="ZIM-INS-FUN-USD-2025",
                    system_user=system_user,
                )
                bu_zwg = self._get_or_create_business_unit(
                    code="ZW_FUN_ZWG",
                    name="FuneralCo Zimbabwe (ZWG)",
                    legal_name="FuneralCo Zimbabwe (Private) Limited",
                    country=zimbabwe,
                    functional_currency=zwg,
                    presentation_currency=zwg,
                    jurisdiction="Zimbabwe (ZWG reporting)",
                    license_number="ZIM-INS-FUN-ZWG-2025",
                    system_user=system_user,
                )

                curve_date = date(2024, 12, 31)

                if not skip_contracts:
                    # 9) discount curves for both currencies + assumption set
                    usd_curve = self._create_discount_curve_with_rates(
                        code="USD_RF_2024_12_31",
                        name="USD Risk-Free Curve (2024-12-31)",
                        currency=usd,
                        curve_date=curve_date,
                        system_user=system_user,
                        base_rate=Decimal("0.04"),
                        long_rate=Decimal("0.055"),
                    )
                    zwg_curve = self._create_discount_curve_with_rates(
                        code="ZWG_RF_2024_12_31",
                        name="ZWG Risk-Free Curve (2024-12-31)",
                        currency=zwg,
                        curve_date=curve_date,
                        system_user=system_user,
                        base_rate=Decimal("0.20"),
                        long_rate=Decimal("0.35"),
                    )

                    assumption_set = self._get_or_create_assumption_set(system_user, curve_date, [usd_curve, zwg_curve])

                    # 10) PAA configuration
                    self._get_or_create_paa_configuration(system_user)

                    # 4) product lines, 5) portfolios, 6) product types
                    product_lines = self._create_product_lines(bu_usd, system_user)
                    portfolios = self._create_portfolios(bu_usd, usd, zwg, system_user)
                    product_types = self._create_product_types(product_lines, portfolios, system_user)

                    # 7) 3 cohort groups (2 profitable, 1 onerous) - created but valuation runs use include_all_active_contracts
                    self._create_cohort_groups(portfolios, system_user)

                    # 8) 900 contracts evenly distributed across 9 product types
                    contracts = self._create_contracts_evenly(
                        total_contracts=contracts_total,
                        product_types=product_types,
                        system_user=system_user,
                    )

                    # 8b) Create claims and commissions for contracts
                    claims = self._create_claims_for_contracts(contracts, system_user)
                    claim_payments = self._create_claim_payments_for_claims(claims, system_user)
                    commissions = self._create_commissions_for_contracts(contracts, system_user)

                    # 11) one measurement period - 2025 full year
                    mp = self._get_or_create_measurement_period_2025(functional_currency=usd, presentation_currency=usd, system_user=system_user)

                    # 12) two valuation runs (draft -> validated -> engine in app can run later)
                    runs = self._create_two_valuation_runs(
                        business_unit=bu_usd,
                        measurement_period=mp,
                        assumption_set=assumption_set,
                        system_user=system_user,
                    )
                else:
                    self.stdout.write(self.style.WARNING("Skipping contract data creation (curves, products, contracts, claims, commissions, valuation runs)..."))
                    contracts = []
                    claims = []
                    claim_payments = []
                    commissions = []
                    runs = []

                # 13) chart of accounts with IFRS4 balances from 2024-12-31 (creates POSTED opening journals via signals)
                self.stdout.write("Creating chart of accounts with IFRS4 opening balances...")
                self._seed_ifrs4_opening_balances(system_user, bu_usd, usd, zwg, opening_date=curve_date)

                # 14) transition IFRS4 -> IFRS17 on 2025-01-01 (creates POSTED transition journals and IFRS17 accounts)
                self.stdout.write("Running IFRS4 to IFRS17 transition...")
                try:
                    transition_result = IFRS17TransitionService.transition_to_ifrs17_paa(
                        transition_date=date(2025, 1, 1),
                        created_by=system_user,
                    )
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Transition completed. Created {len(transition_result.get('created_accounts', []))} IFRS17 accounts."
                        )
                    )
                    
                    # Verify IFRS17 accounts were created
                    ifrs17_accounts = ChartOfAccounts.objects.filter(
                        ifrs17_component__in=['LRC', 'LIC', 'RA', 'INS_REV', 'INS_EXP'],
                        is_active=True
                    ).count()
                    self.stdout.write(f"Total IFRS17 accounts found: {ifrs17_accounts}")
                    
                except Exception as e:
                    self.stdout.write(
                        self.style.ERROR(f"Transition failed: {str(e)}")
                    )
                    raise
                
                # Final summary
                if skip_contracts:
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Created tenant '{tenant_name}' ({schema_name}) with chart of accounts and IFRS17 transition."
                        )
                    )
                else:
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Created tenant '{tenant_name}' ({schema_name}). "
                            f"Contracts: {len(contracts)}. Claims: {len(claims)}. "
                            f"Claim Payments: {len(claim_payments)}. Commissions: {len(commissions)}. "
                            f"Valuation runs: {len(runs)}."
                        )
                    )
    
    def _ensure_opening_balance_journals(self, system_user, opening_date: date):
        """
        Ensure all accounts with initial balances have corresponding journal entries.
        This handles cases where accounts were created via get_or_create and signals didn't fire.
        """
        from valuations.models import JournalEntry
        from valuations.services import get_or_create_suspense_account
        
        accounts_with_balances = ChartOfAccounts.objects.filter(
            initial_balance_amount__gt=0,
            initial_balance_date=opening_date,
            is_active=True
        )
        
        for account in accounts_with_balances:
            # Check if journal entry already exists
            if account.initial_balance_journal_entry:
                continue
            
            # Get or create suspense account for the opening balance
            suspense_account = get_or_create_suspense_account(system_user, account.currency)
            
            # Determine debit/credit accounts based on normal balance
            if account.normal_balance == 'DEBIT':
                if account.initial_balance_amount > 0:
                    debit_account = account
                    credit_account = suspense_account
                else:
                    credit_account = account
                    debit_account = suspense_account
            else:  # CREDIT
                if account.initial_balance_amount > 0:
                    debit_account = suspense_account
                    credit_account = account
                else:
                    credit_account = suspense_account
                    debit_account = account
            
            # Generate unique entry number using JournalEntry's method
            temp_entry = JournalEntry(
                entry_date=opening_date,
                debit_account=debit_account,
                credit_account=credit_account,
                amount=abs(account.initial_balance_amount),
                currency=account.currency,
                entry_type='ADJUSTING',
                status='POSTED',
                description=f"Opening balance for {account.account_code}",
            )
            entry_number = temp_entry.generate_entry_number()
            
            # Ensure uniqueness
            counter = 1
            original_entry_number = entry_number
            while JournalEntry.objects.filter(entry_number=entry_number).exists():
                entry_number = f"{original_entry_number}-{counter:03d}"
                counter += 1
            
            # Create the journal entry
            journal_entry = JournalEntry.objects.create(
                entry_number=entry_number,
                entry_date=opening_date,
                posting_date=opening_date,
                debit_account=debit_account,
                credit_account=credit_account,
                amount=abs(account.initial_balance_amount),
                currency=account.currency,
                exchange_rate=Decimal('1.0000'),
                functional_currency_amount=abs(account.initial_balance_amount),
                entry_type='ADJUSTING',
                status='POSTED',
                ifrs17_component='NONE',
                reference=f"Opening balance for {account.account_code}",
                description=f"Opening balance entry for account {account.account_code} - {account.account_name}",
                notes=f"Automatically generated opening balance entry for account {account.account_code}",
                source_system='SYSTEM',
                batch_id=f"OPENING-BALANCE-{opening_date.strftime('%Y%m%d')}",
                prepared_by=system_user,
                approved_by=system_user,
                posted_by=system_user,
                created_by=system_user,
            )
            
            # Link journal entry to account
            account.initial_balance_journal_entry = journal_entry
            account.save(update_fields=['initial_balance_journal_entry'])
            
            # Ensure GeneralLedger entries are created (signal should fire, but verify)
            from valuations.models import GeneralLedger
            gl_count = GeneralLedger.objects.filter(journal_entry=journal_entry).count()
            if gl_count == 0:
                # Signal didn't fire or failed - create GL entries manually
                GeneralLedger.objects.create(
                    journal_entry=journal_entry,
                    account=debit_account,
                    entry_number=journal_entry.entry_number,
                    entry_date=journal_entry.entry_date,
                    posting_date=journal_entry.posting_date,
                    entry_source='SYSTEM',
                    entry_status='POSTED',
                    debit_amount=abs(account.initial_balance_amount),
                    credit_amount=Decimal('0.00'),
                    debit_amount_functional=abs(account.initial_balance_amount),
                    credit_amount_functional=Decimal('0.00'),
                    transaction_currency=account.currency,
                    exchange_rate=Decimal('1.0000'),
                    ifrs17_component='NONE',
                    reference=journal_entry.reference,
                    description=f"Debit entry for {journal_entry.entry_number}",
                    narrative=f"Opening balance: {account.account_code}",
                    batch_id=journal_entry.batch_id,
                    created_by=system_user,
                    posted_by=system_user,
                )
                GeneralLedger.objects.create(
                    journal_entry=journal_entry,
                    account=credit_account,
                    entry_number=journal_entry.entry_number,
                    entry_date=journal_entry.entry_date,
                    posting_date=journal_entry.posting_date,
                    entry_source='SYSTEM',
                    entry_status='POSTED',
                    debit_amount=Decimal('0.00'),
                    credit_amount=abs(account.initial_balance_amount),
                    debit_amount_functional=Decimal('0.00'),
                    credit_amount_functional=abs(account.initial_balance_amount),
                    transaction_currency=account.currency,
                    exchange_rate=Decimal('1.0000'),
                    ifrs17_component='NONE',
                    reference=journal_entry.reference,
                    description=f"Credit entry for {journal_entry.entry_number}",
                    narrative=f"Opening balance: {account.account_code}",
                    batch_id=journal_entry.batch_id,
                    created_by=system_user,
                    posted_by=system_user,
                )
    
    def _ensure_gl_entries_for_journals(self, system_user):
        """
        Ensure all POSTED journal entries have corresponding GeneralLedger entries.
        This fixes cases where signals didn't fire or failed.
        """
        from valuations.models import JournalEntry, GeneralLedger
        from decimal import Decimal
        
        # Find all POSTED journal entries without GL entries
        posted_journals = JournalEntry.objects.filter(status='POSTED')
        
        for journal in posted_journals:
            gl_count = GeneralLedger.objects.filter(journal_entry=journal).count()
            if gl_count == 0:
                # Create GL entries manually
                self.stdout.write(f"Creating missing GL entries for journal entry {journal.entry_number}")
                
                # Debit entry
                GeneralLedger.objects.create(
                    journal_entry=journal,
                    account=journal.debit_account,
                    entry_number=journal.entry_number,
                    entry_date=journal.entry_date,
                    posting_date=journal.posting_date or journal.entry_date,
                    entry_source='SYSTEM',
                    entry_status='POSTED',
                    debit_amount=journal.amount,
                    credit_amount=Decimal('0.00'),
                    debit_amount_functional=journal.functional_currency_amount,
                    credit_amount_functional=Decimal('0.00'),
                    transaction_currency=journal.currency,
                    exchange_rate=journal.exchange_rate,
                    ifrs17_component=journal.ifrs17_component,
                    reference=journal.reference,
                    description=f"Debit entry for {journal.entry_number}",
                    narrative=journal.description or "",
                    batch_id=journal.batch_id,
                    contract=journal.contract,
                    cohort_group=journal.cohort_group,
                    created_by=system_user,
                    posted_by=journal.posted_by or system_user,
                )
                
                # Credit entry
                GeneralLedger.objects.create(
                    journal_entry=journal,
                    account=journal.credit_account,
                    entry_number=journal.entry_number,
                    entry_date=journal.entry_date,
                    posting_date=journal.posting_date or journal.entry_date,
                    entry_source='SYSTEM',
                    entry_status='POSTED',
                    debit_amount=Decimal('0.00'),
                    credit_amount=journal.amount,
                    debit_amount_functional=Decimal('0.00'),
                    credit_amount_functional=journal.functional_currency_amount,
                    transaction_currency=journal.currency,
                    exchange_rate=journal.exchange_rate,
                    ifrs17_component=journal.ifrs17_component,
                    reference=journal.reference,
                    description=f"Credit entry for {journal.entry_number}",
                    narrative=journal.description or "",
                    batch_id=journal.batch_id,
                    contract=journal.contract,
                    cohort_group=journal.cohort_group,
                    created_by=system_user,
                    posted_by=journal.posted_by or system_user,
                )
    
    def _balance_opening_balances(self, system_user, business_unit: BusinessUnit, usd: Currency, zwg: Currency, opening_date: date):
        """
        Calculate and adjust retained earnings to ensure balance sheet balances.
        This fixes any imbalances in opening balances by adjusting retained earnings.
        """
        from valuations.models import GeneralLedger
        
        for currency in [usd, zwg]:
            # Calculate actual balances from GeneralLedger
            accounts = ChartOfAccounts.objects.filter(currency=currency, is_active=True).exclude(account_type='SUSPENSE')
            
            total_assets = Decimal("0.00")
            total_liabilities = Decimal("0.00")
            total_equity_before_re = Decimal("0.00")
            
            asset_types = [
                "CASH_AND_CASH_EQUIVALENTS", "INVESTMENTS", "TRADE_RECEIVABLES",
                "OTHER_CURRENT_ASSET", "FIXED_ASSET", "OTHER_NON_CURRENT_ASSET", "INVENTORIES"
            ]
            liability_types = [
                "TRADE_PAYABLES", "OTHER_CURRENT_LIABILITY", "TAXATION_LIABILITY",
                "NON_CURRENT_LIABILITY", "DEFERRED_TAX"
            ]
            equity_types_no_re = ["SHARE_CAPITAL", "EQUITY"]
            
            retained_earnings_account = None
            
            for account in accounts:
                balance = account.balance_by_date(opening_date)
                
                if account.account_type in asset_types:
                    if account.normal_balance == 'DEBIT':
                        total_assets += balance
                    else:
                        total_assets -= balance
                elif account.account_type in liability_types:
                    if account.normal_balance == 'CREDIT':
                        total_liabilities += balance
                    else:
                        total_liabilities -= balance
                elif account.account_type == 'RETAINED_EARNINGS':
                    retained_earnings_account = account
                elif account.account_type in equity_types_no_re:
                    if account.normal_balance == 'CREDIT':
                        total_equity_before_re += balance
                    else:
                        total_equity_before_re -= balance
            
            # Calculate required retained earnings to balance
            # Assets = Liabilities + Equity
            # Assets = Liabilities + (Share Capital + Other Equity + Retained Earnings)
            # Retained Earnings = Assets - Liabilities - Share Capital - Other Equity
            required_retained_earnings = total_assets - total_liabilities - total_equity_before_re
            
            # Update retained earnings account if it exists
            if retained_earnings_account:
                current_re_balance = retained_earnings_account.balance_by_date(opening_date)
                adjustment_needed = required_retained_earnings - current_re_balance
                
                if abs(adjustment_needed) > Decimal("1.00"):  # Only adjust if difference is significant
                    self.stdout.write(
                        f"Adjusting Retained Earnings for {currency.code}: "
                        f"Current={current_re_balance:,.2f}, Required={required_retained_earnings:,.2f}, "
                        f"Adjustment={adjustment_needed:,.2f}"
                    )
                    
                    # Update the initial balance amount
                    new_initial_balance = required_retained_earnings
                    retained_earnings_account.initial_balance_amount = new_initial_balance
                    retained_earnings_account.initial_balance_date = opening_date
                    retained_earnings_account.updated_by = system_user
                    retained_earnings_account.save()
                    
                    # Delete existing opening balance journal entry if it exists
                    if retained_earnings_account.initial_balance_journal_entry:
                        old_je = retained_earnings_account.initial_balance_journal_entry
                        # Delete GL entries first
                        GeneralLedger.objects.filter(journal_entry=old_je).delete()
                        # Delete journal entry
                        old_je.delete()
                        retained_earnings_account.initial_balance_journal_entry = None
                        retained_earnings_account.save()
                    
                    # Create new opening balance journal entry
                    from valuations.services import get_or_create_suspense_account
                    suspense_account = get_or_create_suspense_account(system_user, currency)
                    
                    # Retained earnings is credit normal, so if positive, debit suspense, credit RE
                    if new_initial_balance > 0:
                        debit_account = suspense_account
                        credit_account = retained_earnings_account
                    else:
                        debit_account = retained_earnings_account
                        credit_account = suspense_account
                    
                    # Generate unique entry number
                    temp_entry = JournalEntry(
                        entry_date=opening_date,
                        debit_account=debit_account,
                        credit_account=credit_account,
                        amount=abs(new_initial_balance),
                        currency=currency,
                        entry_type='ADJUSTING',
                        status='POSTED',
                        description=f"Adjusted opening balance for {retained_earnings_account.account_code}",
                    )
                    entry_number = temp_entry.generate_entry_number()
                    
                    # Ensure uniqueness
                    counter = 1
                    original_entry_number = entry_number
                    while JournalEntry.objects.filter(entry_number=entry_number).exists():
                        entry_number = f"{original_entry_number}-{counter:03d}"
                        counter += 1
                    
                    # Create the journal entry
                    journal_entry = JournalEntry.objects.create(
                        entry_number=entry_number,
                        entry_date=opening_date,
                        posting_date=opening_date,
                        debit_account=debit_account,
                        credit_account=credit_account,
                        amount=abs(new_initial_balance),
                        currency=currency,
                        exchange_rate=Decimal('1.0000'),
                        functional_currency_amount=abs(new_initial_balance),
                        entry_type='ADJUSTING',
                        status='POSTED',
                        ifrs17_component='NONE',
                        reference=f"Balanced opening balance for {retained_earnings_account.account_code}",
                        description=f"Balanced opening balance entry for account {retained_earnings_account.account_code} - {retained_earnings_account.account_name}",
                        notes=f"Automatically adjusted to balance opening balances for {currency.code}",
                        source_system='SYSTEM',
                        batch_id=f"BALANCE-ADJUSTMENT-{opening_date.strftime('%Y%m%d')}",
                        prepared_by=system_user,
                        approved_by=system_user,
                        posted_by=system_user,
                        created_by=system_user,
                    )
                    
                    # Link journal entry to account
                    retained_earnings_account.initial_balance_journal_entry = journal_entry
                    retained_earnings_account.save(update_fields=['initial_balance_journal_entry'])
                    
                    # Ensure GL entries are created
                    gl_count = GeneralLedger.objects.filter(journal_entry=journal_entry).count()
                    if gl_count == 0:
                        GeneralLedger.objects.create(
                            journal_entry=journal_entry,
                            account=debit_account,
                            entry_number=journal_entry.entry_number,
                            entry_date=journal_entry.entry_date,
                            posting_date=journal_entry.posting_date,
                            entry_source='SYSTEM',
                            entry_status='POSTED',
                            debit_amount=abs(new_initial_balance),
                            credit_amount=Decimal('0.00'),
                            debit_amount_functional=abs(new_initial_balance),
                            credit_amount_functional=Decimal('0.00'),
                            transaction_currency=currency,
                            exchange_rate=Decimal('1.0000'),
                            ifrs17_component='NONE',
                            reference=journal_entry.reference,
                            description=f"Debit entry for {journal_entry.entry_number}",
                            narrative=f"Balance adjustment: {retained_earnings_account.account_code}",
                            batch_id=journal_entry.batch_id,
                            created_by=system_user,
                            posted_by=system_user,
                        )
                        GeneralLedger.objects.create(
                            journal_entry=journal_entry,
                            account=credit_account,
                            entry_number=journal_entry.entry_number,
                            entry_date=journal_entry.entry_date,
                            posting_date=journal_entry.posting_date,
                            entry_source='SYSTEM',
                            entry_status='POSTED',
                            debit_amount=Decimal('0.00'),
                            credit_amount=abs(new_initial_balance),
                            debit_amount_functional=Decimal('0.00'),
                            credit_amount_functional=abs(new_initial_balance),
                            transaction_currency=currency,
                            exchange_rate=Decimal('1.0000'),
                            ifrs17_component='NONE',
                            reference=journal_entry.reference,
                            description=f"Credit entry for {journal_entry.entry_number}",
                            narrative=f"Balance adjustment: {retained_earnings_account.account_code}",
                            batch_id=journal_entry.batch_id,
                            created_by=system_user,
                            posted_by=system_user,
                        )
            else:
                self.stdout.write(
                    self.style.WARNING(
                        f"Retained Earnings account not found for {currency.code}. "
                        f"Cannot auto-balance. Assets={total_assets:,.2f}, "
                        f"Liabilities={total_liabilities:,.2f}, Equity={total_equity_before_re:,.2f}"
                    )
                )
    
    def _verify_balance_sheet_balances(self, system_user, usd: Currency, zwg: Currency, as_of_date: date):
        """
        Verify that balance sheet accounts balance (Assets = Liabilities + Equity).
        This is a sanity check to ensure the seeded accounts create balanced financial statements.
        """
        for currency in [usd, zwg]:
            # Get all accounts for this currency
            accounts = ChartOfAccounts.objects.filter(currency=currency, is_active=True)
            
            total_assets = Decimal("0.00")
            total_liabilities = Decimal("0.00")
            total_equity = Decimal("0.00")
            
            asset_types = [
                "CASH_AND_CASH_EQUIVALENTS", "INVESTMENTS", "TRADE_RECEIVABLES",
                "OTHER_CURRENT_ASSET", "FIXED_ASSET", "OTHER_NON_CURRENT_ASSET"
            ]
            liability_types = [
                "TRADE_PAYABLES", "OTHER_CURRENT_LIABILITY", "TAXATION_LIABILITY",
                "NON_CURRENT_LIABILITY"
            ]
            equity_types = ["SHARE_CAPITAL", "RETAINED_EARNINGS", "EQUITY"]
            
            for account in accounts:
                balance = account.balance_by_date(as_of_date) if hasattr(account, 'balance_by_date') else (
                    account.initial_balance_amount if account.initial_balance_date == as_of_date else Decimal("0.00")
                )
                
                if account.account_type in asset_types:
                    # Assets have debit normal balance
                    if account.normal_balance == 'DEBIT':
                        total_assets += balance
                    else:
                        total_assets -= balance
                elif account.account_type in liability_types:
                    # Liabilities have credit normal balance
                    if account.normal_balance == 'CREDIT':
                        total_liabilities += balance
                    else:
                        total_liabilities -= balance
                elif account.account_type in equity_types:
                    # Equity has credit normal balance
                    if account.normal_balance == 'CREDIT':
                        total_equity += balance
                    else:
                        total_equity -= balance
            
            # Check if balance sheet balances
            total_liab_equity = total_liabilities + total_equity
            difference = abs(total_assets - total_liab_equity)
            
            if difference > Decimal("1.00"):  # Allow small rounding differences
                self.stdout.write(
                    self.style.WARNING(
                        f"Balance sheet imbalance for {currency.code}: "
                        f"Assets={total_assets:,.2f}, Liabilities={total_liabilities:,.2f}, "
                        f"Equity={total_equity:,.2f}, Difference={difference:,.2f}"
                    )
                )
            else:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Balance sheet balanced for {currency.code}: "
                        f"Assets={total_assets:,.2f} = Liabilities+Equity={total_liab_equity:,.2f}"
                    )
                )

    # ----------------------------
    # Tenant + system user
    # ----------------------------
    def _get_or_create_system_user(self):
        system_user, _ = User.objects.get_or_create(
            username="system",
            defaults={
                "email": "system@funeralco.local",
                "first_name": "System",
                "last_name": "User",
                "is_active": True,
                "is_staff": False,
                "is_superuser": False,
            },
        )
        return system_user

    def _get_or_create_tenant(self, schema_name: str, name: str, domain: str) -> Tenant:
        tenant, created = Tenant.objects.get_or_create(
            schema_name=schema_name,
            defaults={
                "name": name,
                "description": "Zimbabwe funeral policy company seeded for IFRS 17 PAA (multi-currency USD/ZWG).",
            },
        )
        if created:
            Domain.objects.create(domain=domain, tenant=tenant, is_primary=True)
        else:
            Domain.objects.get_or_create(domain=domain, tenant=tenant, defaults={"is_primary": True})
        return tenant

    # ----------------------------
    # Core reference data
    # ----------------------------
    def _get_or_create_zimbabwe(self, system_user):
        country, _ = Country.objects.get_or_create(
            code="ZWE",
            defaults={
                "name": "Zimbabwe",
                "alpha_2_code": "ZW",
                "numeric_code": "716",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return country

    def _get_or_create_currency(self, code: str, name: str, symbol: str, system_user):
        currency, _ = Currency.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "symbol": symbol,
                "decimal_places": 2,
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return currency

    def _get_or_create_business_unit(
        self,
        code: str,
        name: str,
        legal_name: str,
        country: Country,
        functional_currency: Currency,
        presentation_currency: Currency,
        jurisdiction: str,
        license_number: str,
        system_user,
    ):
        bu, _ = BusinessUnit.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "legal_name": legal_name,
                "country": country,
                "functional_currency": functional_currency,
                "presentation_currency": presentation_currency,
                "regulatory_jurisdiction": jurisdiction,
                "license_number": license_number,
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return bu

    # ----------------------------
    # Assumptions: discount curves
    # ----------------------------
    def _create_discount_curve_with_rates(
        self,
        code: str,
        name: str,
        currency: Currency,
        curve_date: date,
        system_user,
        base_rate: Decimal,
        long_rate: Decimal,
    ) -> DiscountCurve:
        curve, _ = DiscountCurve.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "description": "Seeded curve for valuation discounting.",
                "curve_date": curve_date,
                "currency": currency,
                "curve_type": "RISK_FREE",
                "interpolation_method": "LINEAR",
                "extrapolation_method": "FLAT",
                "data_source": "Seeded",
                "validation_status": "RISK_FREE",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )

        # Create 1..30Y term structure with linear ramp base->long.
        for y in range(1, 31):
            t = Decimal(str((y - 1) / (30 - 1)))  # 0..1
            spot = (base_rate + (long_rate - base_rate) * t).quantize(Decimal("0.000001"))
            DiscountRate.objects.get_or_create(
                discount_curve=curve,
                maturity_years=Decimal(str(y)),
                defaults={
                    "spot_rate": spot,
                    "forward_rate": None,
                    "discount_factor": (Decimal("1") / ((Decimal("1") + spot) ** Decimal(str(y)))).quantize(
                        Decimal("0.000000000001")
                    ),
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )

        return curve

    def _get_or_create_assumption_set(self, system_user, effective_date: date, discount_curves: list[DiscountCurve]):
        aset, _ = AssumptionSet.objects.get_or_create(
            code="ZW_FUN_PAA_2024_BASE",
            defaults={
                "name": "Zimbabwe Funeral PAA Base Assumptions (2024-12-31)",
                "description": "Base assumption set seeded for Zimbabwe funeral PAA tenant.",
                "effective_date": effective_date,
                "assumption_date": effective_date,
                "status": "APPROVED",
                "set_type": "BEST_ESTIMATE",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        if discount_curves:
            aset.discount_curves.set(discount_curves)
        return aset

    # ----------------------------
    # PAA configuration
    # ----------------------------
    def _get_or_create_paa_configuration(self, system_user):
        # BaseAuditModel typically includes is_active; if not, get_or_create still works with defaults.
        paa_config, created = PAAConfiguration.objects.get_or_create(
            defaults={
                "default_coverage_period_months": 12,
                "auto_detect_from_contract_data": True,
                "maximum_paa_period_months": 24,
                "materiality_threshold": Decimal("1000000.00"),
                "lrc_amortization_pattern": "TIME_PROPORTION",
                "acquisition_cost_treatment": "DEFER_AMORTIZE",
                "onerous_test_frequency": "QUARTERLY",
                "onerous_threshold_ratio": Decimal("1.0"),
                "lic_calculation_method": "EXPECTED_LOSS_RATIO",
                "risk_adjustment_method": "PERCENTAGE_OF_CLAIMS",
                "risk_adjustment_percentage": Decimal("5.00"),
                "risk_adjustment_level": Decimal("5.00"),
                "apply_discounting": True,
                "discount_rate_curve": "TREASURY",
                "auto_evaluate_paa_eligibility": True,
                "auto_run_onerous_test": True,
                "created_by": system_user,
                "updated_by": system_user,
            }
        )
        # If there is an is_active field, ensure one is active.
        if hasattr(paa_config, "is_active"):
            if not paa_config.is_active:
                paa_config.is_active = True
                paa_config.updated_by = system_user
                paa_config.save()
        return paa_config

    # ----------------------------
    # Product structure
    # ----------------------------
    def _create_product_lines(self, business_unit: BusinessUnit, system_user):
        seeds = [
            ("FUNERAL", "Funeral Cover", "Short-term funeral policies (PAA)."),
            ("ACCIDENT", "Personal Accident", "Accident top-up benefits (PAA)."),
            ("CREDIT", "Credit Life", "Credit life and loan protection (PAA)."),
        ]
        lines: dict[str, ProductLine] = {}
        for code, name, desc in seeds:
            pl, _ = ProductLine.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "description": desc,
                    "business_unit": business_unit,
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            lines[code] = pl
        return lines

    def _create_portfolios(self, business_unit: BusinessUnit, usd: Currency, zwg: Currency, system_user):
        seeds = [
            ("ZW_FUN_RETAIL_USD", "Zimbabwe Retail Funeral (USD)", usd, "Retail funeral risks (USD)."),
            ("ZW_FUN_RETAIL_ZWG", "Zimbabwe Retail Funeral (ZWG)", zwg, "Retail funeral risks (ZWG)."),
            ("ZW_FUN_GROUP_USD", "Zimbabwe Group Funeral (USD)", usd, "Group funeral risks (USD)."),
        ]
        portfolios: dict[str, Portfolio] = {}
        for code, name, ccy, risk_profile in seeds:
            p, _ = Portfolio.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "description": "Portfolio of similar risks managed together (IFRS 17.14).",
                    "business_unit": business_unit,
                    "currency": ccy,
                    "risk_profile": risk_profile,
                    "portfolio_type": "INSURANCE",
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            portfolios[code] = p
        return portfolios

    def _create_product_types(
        self,
        product_lines: dict[str, ProductLine],
        portfolios: dict[str, Portfolio],
        system_user,
    ) -> list[ProductType]:
        # 9 product types total.
        seeds: list[ProductSeed] = [
            # Funeral (USD retail) - profitable/low loss
            ProductSeed("FUN_RET_STD_USD", "Retail Funeral Standard (USD)", "FUNERAL", "ZW_FUN_RETAIL_USD", "USD", Decimal("0.45"), Decimal("0.10"), Decimal("0.05")),
            ProductSeed("FUN_RET_FAM_USD", "Retail Funeral Family (USD)", "FUNERAL", "ZW_FUN_RETAIL_USD", "USD", Decimal("0.50"), Decimal("0.11"), Decimal("0.05")),
            ProductSeed("FUN_RET_PREM_USD", "Retail Funeral Premium (USD)", "FUNERAL", "ZW_FUN_RETAIL_USD", "USD", Decimal("0.55"), Decimal("0.12"), Decimal("0.06")),
            # Funeral (ZWG retail) - higher expected loss / inflationary
            ProductSeed("FUN_RET_STD_ZWG", "Retail Funeral Standard (ZWG)", "FUNERAL", "ZW_FUN_RETAIL_ZWG", "ZWG", Decimal("0.60"), Decimal("0.15"), Decimal("0.08")),
            ProductSeed("FUN_RET_FAM_ZWG", "Retail Funeral Family (ZWG)", "FUNERAL", "ZW_FUN_RETAIL_ZWG", "ZWG", Decimal("0.65"), Decimal("0.16"), Decimal("0.09")),
            ProductSeed("FUN_RET_PREM_ZWG", "Retail Funeral Premium (ZWG)", "FUNERAL", "ZW_FUN_RETAIL_ZWG", "ZWG", Decimal("0.70"), Decimal("0.17"), Decimal("0.10")),
            # Group (USD) - one intentionally onerous-ish profile via higher ELR
            ProductSeed("FUN_GRP_BASIC_USD", "Group Funeral Basic (USD)", "FUNERAL", "ZW_FUN_GROUP_USD", "USD", Decimal("0.85"), Decimal("0.10"), Decimal("0.07")),
            ProductSeed("ACC_TOPUP_USD", "Accident Top-Up (USD)", "ACCIDENT", "ZW_FUN_GROUP_USD", "USD", Decimal("0.55"), Decimal("0.08"), Decimal("0.05")),
            ProductSeed("CRD_LIFE_USD", "Credit Life (USD)", "CREDIT", "ZW_FUN_GROUP_USD", "USD", Decimal("0.65"), Decimal("0.09"), Decimal("0.06")),
        ]

        currency_by_code = {c.code: c for c in Currency.objects.filter(code__in=["USD", "ZWG"])}
        created: list[ProductType] = []
        for s in seeds:
            pt, _ = ProductType.objects.get_or_create(
                code=s.code,
                defaults={
                    "name": s.name,
                    "description": "Seeded PAA product type for funeral company.",
                    "product_line": product_lines[s.line_code],
                    "portfolio": portfolios[s.portfolio_code],
                    "currency": currency_by_code[s.currency_code],
                    "measurement_model": "PAA",
                    "premium_pattern": "MONTHLY",
                    "coverage_period_months": 12,
                    "has_discretionary_participation": False,
                    "risk_adjustment_rate": s.risk_adjustment_rate,
                    "expected_loss_ratio": s.expected_loss_ratio,
                    "expense_ratio": s.expense_ratio,
                    "development_factor": Decimal("0.15"),
                    "minimum_sum_assured": Decimal("0.00"),
                    "maximum_sum_assured": Decimal("0.00"),
                    "minimum_age": 18,
                    "maximum_age": 70,
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            created.append(pt)
        return created

    def _create_cohort_groups(self, portfolios: dict[str, Portfolio], system_user):
        # 3 cohort groups in total: 2 profitable, 1 onerous (one per portfolio).
        cohort_specs = [
            ("ZW_FUN_COH_2025_NO_GAIN", "2025 No-Gain Cohort", "ZW_FUN_RETAIL_USD", "NO_GAIN"),
            ("ZW_FUN_COH_2025_REMAIN", "2025 Remaining Cohort", "ZW_FUN_RETAIL_ZWG", "REMAINING"),
            ("ZW_FUN_COH_2025_ONEROUS", "2025 Onerous Cohort", "ZW_FUN_GROUP_USD", "ONEROUS"),
        ]
        for code, name, portfolio_code, prof in cohort_specs:
            CohortGroup.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "portfolio": portfolios[portfolio_code],
                    "issue_year": 2025,
                    "issue_quarter": None,
                    "profitability_group": prof,
                    "measurement_model": "PAA",
                    "valuation_status": "ACTIVE",
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )

    # ----------------------------
    # Contracts
    # ----------------------------
    def _create_contracts_evenly(self, total_contracts: int, product_types: list[ProductType], system_user):
        if total_contracts <= 0:
            return []

        if not product_types:
            raise ValueError("No product types found/created to seed contracts.")

        per_type = total_contracts // len(product_types)
        remainder = total_contracts % len(product_types)

        contracts: list[InsuranceContract] = []
        
        # Find the highest existing contract number to avoid duplicates
        existing_contracts = InsuranceContract.objects.filter(
            contract_number__startswith="ZW-FUN-"
        ).order_by('-contract_number').first()
        
        if existing_contracts:
            # Extract number from existing contract (e.g., "ZW-FUN-2025000001" -> 2025000001)
            try:
                existing_num = int(existing_contracts.contract_number.split('-')[-1])
                base_number = existing_num + 1
            except (ValueError, IndexError):
                base_number = 2_025_000_000
        else:
            base_number = 2_025_000_000

        for idx, pt in enumerate(product_types):
            count = per_type + (1 if idx < remainder else 0)

            for i in range(count):
                # Generate unique contract number
                contract_number = f"ZW-FUN-{base_number}"
                
                # Ensure uniqueness by checking if it exists
                while InsuranceContract.objects.filter(contract_number=contract_number).exists():
                    base_number += 1
                    contract_number = f"ZW-FUN-{base_number}"
                
                issue_dt = self._random_date_in_2025()
                inception_dt = issue_dt
                maturity_dt = inception_dt + timedelta(days=365)

                # Simple premium model, scaled by currency
                if pt.currency.code == "USD":
                    modal_premium = Decimal(str(random.uniform(5, 25))).quantize(Decimal("0.01"))
                else:
                    modal_premium = Decimal(str(random.uniform(50, 250))).quantize(Decimal("0.01"))

                # Funeral cover often indemnity-based under PAA; keep sum_assured optional (0)
                contract = InsuranceContract.objects.create(
                    contract_number=contract_number,
                    contract_type="DIRECT",
                    cohort_group=None,  # valuation runs will include all active contracts
                    product_type=pt,
                    issue_date=issue_dt,
                    inception_date=inception_dt,
                    maturity_date=maturity_dt,
                    sum_assured=Decimal("0.00"),
                    modal_premium=modal_premium,
                    gross_premium=Decimal("0.00"),
                    premium_frequency="MONTHLY",
                    date_of_birth=None,
                    insured_gender=random.choice(["MALE", "FEMALE", "OTHER"]),
                    insured_smoking_status="UNKNOWN",
                    contract_status="ACTIVE",
                    contract_currency=pt.currency,
                    riders=[],
                    bonus_options={},
                    surrender_charge_schedule=[],
                    created_by=system_user,
                    updated_by=system_user,
                )
                contracts.append(contract)
                base_number += 1

        return contracts

    def _random_date_in_2025(self) -> date:
        start = date(2025, 1, 1)
        end = date(2025, 12, 31)
        delta_days = (end - start).days
        return start + timedelta(days=random.randint(0, delta_days))
    
    def _random_date_in_range(self, start_date: date, end_date: date) -> date:
        """Generate a random date within a range"""
        delta_days = (end_date - start_date).days
        if delta_days <= 0:
            return start_date
        return start_date + timedelta(days=random.randint(0, delta_days))
    
    # ----------------------------
    # Claims and Commissions
    # ----------------------------
    def _create_claims_for_contracts(self, contracts: list[InsuranceContract], system_user) -> list[Claim]:
        """
        Create claims for approximately 8-12% of contracts.
        Mix of reported, investigating, approved, and settled claims.
        """
        if not contracts:
            return []
        
        # Select 8-12% of contracts to have claims
        num_claims = max(1, int(len(contracts) * random.uniform(0.08, 0.12)))
        contracts_with_claims = random.sample(contracts, min(num_claims, len(contracts)))
        
        # Find highest existing claim ID to avoid duplicates
        existing_claims = Claim.objects.filter(
            claim_id__startswith="ZW-FUN-CLM-2025-"
        ).order_by('-claim_id').first()
        
        claim_counter = 1
        if existing_claims:
            try:
                # Extract counter from existing claim (e.g., "ZW-FUN-CLM-2025-00001" -> 1)
                existing_num = int(existing_claims.claim_id.split('-')[-1])
                claim_counter = existing_num + 1
            except (ValueError, IndexError):
                claim_counter = 1
        
        claims: list[Claim] = []
        
        for contract in contracts_with_claims:
            # Generate unique claim ID
            claim_id = f"ZW-FUN-CLM-2025-{claim_counter:05d}"
            
            # Ensure uniqueness
            while Claim.objects.filter(claim_id=claim_id).exists():
                claim_counter += 1
                claim_id = f"ZW-FUN-CLM-2025-{claim_counter:05d}"
            
            # Claim date should be between inception and maturity
            claim_date = self._random_date_in_range(contract.inception_date, contract.maturity_date)
            # Reported date is typically 0-30 days after claim date
            reported_date = claim_date + timedelta(days=random.randint(0, 30))
            
            # Claim amount - for funeral policies, typically 50-100% of annual premium
            annual_premium = contract.modal_premium * Decimal("12") if contract.modal_premium else Decimal("1000")
            claim_amount = (annual_premium * Decimal(str(random.uniform(0.5, 1.0)))).quantize(Decimal("0.01"))
            
            # Determine claim status and settled details
            status_roll = random.random()
            settled_date = None
            settled_amount = None
            
            if status_roll < 0.4:  # 40% settled
                settled_date = reported_date + timedelta(days=random.randint(15, 90))
                # Settled amount is typically 80-100% of claim amount
                settled_amount = (claim_amount * Decimal(str(random.uniform(0.8, 1.0)))).quantize(Decimal("0.01"))
            elif status_roll < 0.7:  # 30% approved but not settled
                settled_amount = (claim_amount * Decimal(str(random.uniform(0.7, 0.95)))).quantize(Decimal("0.01"))
            
            claim = Claim.objects.create(
                claim_id=claim_id,
                contract=contract,
                claim_date=claim_date,
                reported_date=reported_date,
                settled_date=settled_date,
                claim_amount=claim_amount,
                settled_amount=settled_amount,
                reinsurer_recovery_amount=None,  # No reinsurance for this simple setup
                reinsurer_recovery_date=None,
                assessor_notes=f"Funeral claim for contract {contract.contract_number}. "
                              f"Claim event occurred on {claim_date.strftime('%Y-%m-%d')}.",
                created_by=system_user,
                updated_by=system_user,
            )
            claims.append(claim)
            claim_counter += 1
        
        return claims
    
    def _create_claim_payments_for_claims(self, claims: list[Claim], system_user) -> list[ClaimPayment]:
        """
        Create claim payments for settled claims (and some approved claims).
        """
        if not claims:
            return []
        
        payments: list[ClaimPayment] = []
        
        # Find highest existing payment reference to avoid duplicates
        existing_payments = ClaimPayment.objects.filter(
            reference_number__startswith="ZW-FUN-PMT-"
        ).order_by('-reference_number').first()
        
        payment_counter = 1
        if existing_payments:
            try:
                # Extract counter from reference (e.g., "ZW-FUN-PMT-20250101-0001" -> 1)
                ref_parts = existing_payments.reference_number.split('-')
                if len(ref_parts) >= 4:
                    existing_num = int(ref_parts[-1])
                    payment_counter = existing_num + 1
            except (ValueError, IndexError):
                payment_counter = 1
        
        for claim in claims:
            # Only create payments for settled or approved claims with settled_amount
            if not claim.settled_amount:
                continue
            
            # 80% of settled claims get payments
            if random.random() > 0.8:
                continue
            
            # Payment date is typically 0-30 days after settlement (or report if not settled)
            payment_base_date = claim.settled_date if claim.settled_date else claim.reported_date
            payment_date = payment_base_date + timedelta(days=random.randint(0, 30))
            
            # Payment amount is typically the full settled amount (or partial for some)
            if random.random() < 0.9:  # 90% full payment
                payment_amount = claim.settled_amount
            else:  # 10% partial payment
                payment_amount = (claim.settled_amount * Decimal(str(random.uniform(0.5, 0.9)))).quantize(Decimal("0.01"))
            
            # Get payee name from contract if available
            payee_name = f"Beneficiary - {claim.contract.contract_number}"
            
            # Generate unique reference number
            reference_number = f"ZW-FUN-PMT-{payment_date.strftime('%Y%m%d')}-{payment_counter:04d}"
            
            # Ensure uniqueness
            while ClaimPayment.objects.filter(reference_number=reference_number).exists():
                payment_counter += 1
                reference_number = f"ZW-FUN-PMT-{payment_date.strftime('%Y%m%d')}-{payment_counter:04d}"
            
            payment = ClaimPayment.objects.create(
                claim=claim,
                payment_date=payment_date,
                payment_amount=payment_amount,
                payment_method=random.choice(["BANK_TRANSFER", "ELECTRONIC", "CHEQUE"]),
                reference_number=reference_number,
                payee_name=payee_name,
                bank_details="Bank transfer details for claim payment",
                payment_notes=f"Payment for claim {claim.claim_id}. "
                             f"Settled amount: {claim.settled_amount}.",
                created_by=system_user,
                updated_by=system_user,
            )
            payments.append(payment)
            payment_counter += 1
        
        return payments
    
    def _create_commissions_for_contracts(self, contracts: list[InsuranceContract], system_user) -> list[Commission]:
        """
        Create commission records for contracts.
        Typically agent/broker commissions paid on premium.
        """
        if not contracts:
            return []
        
        commissions: list[Commission] = []
        agent_names = [
            "Zimbabwe Insurance Agency Ltd",
            "Harare Brokers Group",
            "Bulawayo Agents Co",
            "Premium Sales Partners",
            "Funeral Cover Specialists",
        ]
        agent_codes = ["ZW-AGT-001", "ZW-BRK-002", "ZW-AGT-003", "ZW-BRK-004", "ZW-AGT-005"]
        
        # Create commissions for 70-80% of contracts
        num_commissions = max(1, int(len(contracts) * random.uniform(0.70, 0.80)))
        contracts_with_commissions = random.sample(contracts, min(num_commissions, len(contracts)))
        
        for contract in contracts_with_commissions:
            # Commission is typically 10-20% of annual premium
            annual_premium = contract.modal_premium * Decimal("12") if contract.modal_premium else Decimal("1000")
            commission_rate = Decimal(str(random.uniform(0.10, 0.20)))
            commission_amount = (annual_premium * commission_rate).quantize(Decimal("0.01"))
            
            # Commission due date is typically 30-60 days after contract inception
            due_date = contract.inception_date + timedelta(days=random.randint(30, 60))
            
            # 60% of commissions are paid, 40% pending
            payment_status = "PAID" if random.random() < 0.6 else "PENDING"
            payment_date = None
            paid_amount = None
            
            if payment_status == "PAID":
                payment_date = due_date + timedelta(days=random.randint(0, 15))
                # Some commissions are partially paid
                if random.random() < 0.9:  # 90% full payment
                    paid_amount = commission_amount
                else:  # 10% partial
                    paid_amount = (commission_amount * Decimal(str(random.uniform(0.5, 0.9)))).quantize(Decimal("0.01"))
                    payment_status = "PARTIAL"
            
            # Select random agent
            agent_idx = random.randint(0, len(agent_names) - 1)
            
            commission = Commission.objects.create(
                contract=contract,
                commission_type=random.choice(["AGENT_PAID", "BROKER_PAID"]),
                base_amount=annual_premium,
                commission_rate=commission_rate,
                commission_amount=commission_amount,
                paid_amount=paid_amount,
                due_date=due_date,
                payment_date=payment_date,
                payment_status=payment_status,
                payee_name=agent_names[agent_idx],
                payee_code=agent_codes[agent_idx],
                reference_number=f"ZW-FUN-COMM-{contract.contract_number}-{due_date.strftime('%Y%m%d')}",
                notes=f"Commission for contract {contract.contract_number}. "
                     f"Rate: {commission_rate * 100:.2f}% of annual premium.",
                created_by=system_user,
                updated_by=system_user,
            )
            commissions.append(commission)
        
        return commissions

    # ----------------------------
    # Measurement period + valuation runs
    # ----------------------------
    def _get_or_create_measurement_period_2025(self, functional_currency: Currency, presentation_currency: Currency, system_user):
        mp, _ = MeasurementPeriod.objects.get_or_create(
            period_code="FY2025",
            financial_year=2025,
            period_number=1,
            defaults={
                "period_name": "Financial Year 2025",
                "period_type": "ANNUAL",
                "start_date": date(2025, 1, 1),
                "end_date": date(2025, 12, 31),
                "reporting_date": date(2025, 12, 31),
                "status": "OPEN",
                "is_current_period": True,
                "functional_currency": functional_currency,
                "presentation_currency": presentation_currency,
                "exchange_rate": Decimal("1.000000"),
                "notes": "Seeded measurement period for FY2025 (full year).",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return mp

    def _create_two_valuation_runs(
        self,
        business_unit: BusinessUnit,
        measurement_period: MeasurementPeriod,
        assumption_set: AssumptionSet,
        system_user,
    ) -> list[ValuationRun]:
        runs: list[ValuationRun] = []
        seeds = [
            ("FuneralCo PAA Valuation - H1 2025", date(2025, 6, 30)),
            ("FuneralCo PAA Valuation - FY 2025", date(2025, 12, 31)),
        ]
        for name, vdate in seeds:
            vr, _ = ValuationRun.objects.get_or_create(
                run_name=name,
                valuation_date=vdate,
                business_unit=business_unit,
                measurement_period=measurement_period,
                defaults={
                    "description": "Seeded valuation run (PAA). Use UI to run calculation engines if needed.",
                    "calculation_method": "DETERMINISTIC",
                    "monte_carlo_simulations": 1000,
                    "confidence_level": Decimal("0.99"),
                    "assumption_set": assumption_set,
                    "include_all_active_contracts": True,
                    "status": "PENDING",
                    "progress_percentage": Decimal("0.00"),
                    "total_contracts_processed": 0,
                    "contracts_with_errors": 0,
                    "total_lrc": Decimal("0.00"),
                    "total_csm": Decimal("0.00"),
                    "total_risk_adjustment": Decimal("0.00"),
                    "total_lic": Decimal("0.00"),
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            runs.append(vr)
        return runs

    # ----------------------------
    # Chart of accounts + opening balances (IFRS4)
    # ----------------------------
    def _seed_ifrs4_opening_balances(
        self,
        system_user,
        business_unit: BusinessUnit,
        usd: Currency,
        zwg: Currency,
        opening_date: date,
    ):
        """
        Create a complete chart of accounts with IFRS4 opening balances as of 2024-12-31.
        Includes ordinary accounts (assets, liabilities, equity, revenue, expenses) to ensure
        balanced financial statements. The ChartOfAccounts post_save signal will auto-create
        POSTED opening balance journal entries.
        
        Note: Account codes must be unique globally. We use different codes for USD vs ZWG.
        """
        # USD accounts - complete chart of accounts
        seeds_usd = [
            # ASSETS (Debit normal balance)
            ("1000", "Cash and Cash Equivalents", "CASH_AND_CASH_EQUIVALENTS", "NONE", Decimal("500000.00")),
            ("1010", "Short-term Investments", "INVESTMENTS", "NONE", Decimal("300000.00")),
            ("1020", "Premium Receivables", "TRADE_RECEIVABLES", "NONE", Decimal("150000.00")),
            ("1030", "Reinsurance Recoverables", "OTHER_CURRENT_ASSET", "NONE", Decimal("80000.00")),
            ("1200", "Deferred Acquisition Costs (DAC)", "OTHER_CURRENT_ASSET", "DAC", Decimal("45000.00")),
            ("1400", "Property, Plant and Equipment", "FIXED_ASSET", "NONE", Decimal("200000.00")),
            
            # LIABILITIES (Credit normal balance)
            ("2000", "Trade Payables", "TRADE_PAYABLES", "NONE", Decimal("60000.00")),
            ("2010", "Accrued Expenses", "OTHER_CURRENT_LIABILITY", "NONE", Decimal("40000.00")),
            ("2020", "Tax Payable", "TAXATION_LIABILITY", "NONE", Decimal("25000.00")),
            ("2100", "Unearned Premium Reserve (UPR)", "OTHER_CURRENT_LIABILITY", "UNEARNED_PREMIUM", Decimal("250000.00")),
            ("2110", "Outstanding Claims Reserve", "OTHER_CURRENT_LIABILITY", "CLAIM_RESERVES", Decimal("120000.00")),
            ("2120", "IBNR Reserve", "OTHER_CURRENT_LIABILITY", "IBNR_RESERVES", Decimal("80000.00")),
            
            # EQUITY (Credit normal balance)
            ("3000", "Share Capital", "SHARE_CAPITAL", "NONE", Decimal("500000.00")),
            ("3100", "Retained Earnings", "RETAINED_EARNINGS", "NONE", Decimal("200000.00")),
            
            # REVENUE (Credit normal balance) - typically zero opening balance
            ("4000", "Premium Revenue", "REVENUE", "NONE", Decimal("0.00")),
            ("4010", "Investment Income", "OTHER_INCOME", "NONE", Decimal("0.00")),
            
            # EXPENSES (Debit normal balance) - typically zero opening balance
            ("5000", "Claims Incurred", "EXPENSE", "NONE", Decimal("0.00")),
            ("5010", "Acquisition Costs", "EXPENSE", "NONE", Decimal("0.00")),
            ("5020", "Administrative Expenses", "EXPENSE", "NONE", Decimal("0.00")),
            ("5030", "Operating Expenses", "EXPENSE", "NONE", Decimal("0.00")),
        ]
        
        # ZWG accounts - complete chart of accounts (scaled amounts)
        seeds_zwg = [
            # ASSETS (Debit normal balance)
            ("1100", "Cash and Cash Equivalents", "CASH_AND_CASH_EQUIVALENTS", "NONE", Decimal("5000000.00")),
            ("1110", "Short-term Investments", "INVESTMENTS", "NONE", Decimal("3000000.00")),
            ("1120", "Premium Receivables", "TRADE_RECEIVABLES", "NONE", Decimal("1500000.00")),
            ("1130", "Reinsurance Recoverables", "OTHER_CURRENT_ASSET", "NONE", Decimal("800000.00")),
            ("1300", "Deferred Acquisition Costs (DAC)", "OTHER_CURRENT_ASSET", "DAC", Decimal("450000.00")),
            ("1500", "Property, Plant and Equipment", "FIXED_ASSET", "NONE", Decimal("2000000.00")),
            
            # LIABILITIES (Credit normal balance)
            ("2300", "Trade Payables", "TRADE_PAYABLES", "NONE", Decimal("600000.00")),
            ("2310", "Accrued Expenses", "OTHER_CURRENT_LIABILITY", "NONE", Decimal("400000.00")),
            ("2320", "Tax Payable", "TAXATION_LIABILITY", "NONE", Decimal("250000.00")),
            ("2200", "Unearned Premium Reserve (UPR)", "OTHER_CURRENT_LIABILITY", "UNEARNED_PREMIUM", Decimal("2500000.00")),
            ("2210", "Outstanding Claims Reserve", "OTHER_CURRENT_LIABILITY", "CLAIM_RESERVES", Decimal("1200000.00")),
            ("2220", "IBNR Reserve", "OTHER_CURRENT_LIABILITY", "IBNR_RESERVES", Decimal("800000.00")),
            
            # EQUITY (Credit normal balance)
            ("3300", "Share Capital", "SHARE_CAPITAL", "NONE", Decimal("5000000.00")),
            ("3310", "Retained Earnings", "RETAINED_EARNINGS", "NONE", Decimal("2000000.00")),
            
            # REVENUE (Credit normal balance) - typically zero opening balance
            ("4100", "Premium Revenue", "REVENUE", "NONE", Decimal("0.00")),
            ("4110", "Investment Income", "OTHER_INCOME", "NONE", Decimal("0.00")),
            
            # EXPENSES (Debit normal balance) - typically zero opening balance
            ("5100", "Claims Incurred", "EXPENSE", "NONE", Decimal("0.00")),
            ("5110", "Acquisition Costs", "EXPENSE", "NONE", Decimal("0.00")),
            ("5120", "Administrative Expenses", "EXPENSE", "NONE", Decimal("0.00")),
            ("5130", "Operating Expenses", "EXPENSE", "NONE", Decimal("0.00")),
        ]

        currency_seeds = [
            (usd, seeds_usd, Decimal("1.0")),
            (zwg, seeds_zwg, Decimal("1.0")),  # Already scaled in seeds_zwg amounts
        ]

        for currency, seeds, multiplier in currency_seeds:
            for code, name, acc_type, ifrs4_component, amount in seeds:
                account, created = ChartOfAccounts.objects.get_or_create(
                    account_code=code,  # Unique per currency via different codes
                    defaults={
                        "account_name": f"{name} ({currency.code})",
                        "description": f"Seeded opening balance account for {currency.code} reporting. "
                                     + ("IFRS4 component for transition to IFRS17." if ifrs4_component != "NONE" else "Ordinary account for financial reporting."),
                        "account_type": acc_type,
                        "ifrs17_component": "NONE",
                        "ifrs4_component": ifrs4_component,
                        "parent_account": None,
                        "is_group_header": False,
                        "appears_in_cash_flow": acc_type in ["CASH_AND_CASH_EQUIVALENTS", "INVESTMENTS", "TRADE_RECEIVABLES"],
                        "insurance_contract_type": "INSURANCE" if ifrs4_component != "NONE" else "NONE",
                        "measurement_model": "PAA" if ifrs4_component != "NONE" else "NONE",
                        "is_active": True,
                        "allow_posting": True,
                        "is_system_account": False,
                        "initial_balance_amount": (amount * multiplier).quantize(Decimal("0.01")),
                        "initial_balance_date": opening_date,
                        "currency": currency,
                        "product_line": "FUNERAL" if ifrs4_component != "NONE" else "",
                        "business_unit": business_unit,
                        "is_tax_affected": acc_type in ["REVENUE", "EXPENSE", "OTHER_INCOME"],
                        "tax_classification": "TAXABLE" if acc_type in ["REVENUE", "OTHER_INCOME"] else ("NON_TAXABLE" if acc_type == "EXPENSE" else ""),
                        "balance_validation_percentage": Decimal("10.00"),
                        "created_by": system_user,
                        "updated_by": system_user,
                    },
                )
                
                # If account already exists, ensure it has the correct initial balance
                if not created:
                    target_balance = (amount * multiplier).quantize(Decimal("0.01"))
                    needs_update = False
                    
                    # Update initial balance if missing or different
                    if account.initial_balance_amount != target_balance or account.initial_balance_date != opening_date:
                        account.initial_balance_amount = target_balance
                        account.initial_balance_date = opening_date
                        account.updated_by = system_user
                        needs_update = True
                    
                    # If account doesn't have opening balance journal entry, we'll create it in _ensure_opening_balance_journals
                    # Just save the account update if needed
                    if needs_update:
                        account.save()
        
        # Manually ensure opening balance journal entries exist for accounts that need them
        self._ensure_opening_balance_journals(system_user, opening_date)
        
        # Ensure all journal entries have corresponding GL entries
        self._ensure_gl_entries_for_journals(system_user)
        
        # Balance the opening balances by adjusting retained earnings
        self._balance_opening_balances(system_user, business_unit, usd, zwg, opening_date)
        
        # Verify balance sheet balances
        self._verify_balance_sheet_balances(system_user, usd, zwg, opening_date)

