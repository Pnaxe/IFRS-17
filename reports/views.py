from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Sum, Q
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.decorators.http import require_http_methods
from django.views.generic import TemplateView, ListView, CreateView, DetailView, UpdateView

from core.models import PAAConfiguration
from ifrs17_multitenant import settings
from valuations.forms import ChartOfAccountsForm, JournalEntryForm
from valuations.models import ChartOfAccounts, JournalEntry, ValuationRun, BalanceSheet, ProfitAndLoss, \
    MeasurementPeriod, CohortGroupValuationResult, PAAValuationResult, ContractValuationResult
from django.db.models import Sum, Q
from core.models import BusinessUnit, Currency
from insurance_contracts.models import CohortGroup
from tenants.models import Tenant


# Create your views here.


class ReportsIndexView(View):
    def get(self, request, *args, **kwargs):
        return redirect('reports:dashboard')


# Base Views
class ReportsBaseView(LoginRequiredMixin):
    """Base view for all enterprise valuation views"""
    extra_context = {'sidebar': 'reports.html'}


# Dashboard View
class ReportsDashboardView(ReportsBaseView, TemplateView):
    template_name = 'pages/core/reports/dashboard.html'
    model = ValuationRun
    context_object_name = 'valuation_run'

    def get_context_data(self, **kwargs):
        """Add financial statements context data"""
        context = super().get_context_data(**kwargs)

        # Get financial statements
        measurement_periods = MeasurementPeriod.objects.filter().order_by('-end_date')

        profit_loss_statements = ProfitAndLoss.objects.select_related(
            'measurement_period'
        ).filter(
            measurement_period__in=measurement_periods
        ).order_by('-measurement_period__end_date')

        balance_sheets = BalanceSheet.objects.select_related(
            'measurement_period'
        ).filter(
            measurement_period__in=measurement_periods
        ).order_by('-measurement_period__end_date')

        # Get latest statements
        latest_profit_loss = profit_loss_statements.first()
        latest_balance_sheet = balance_sheets.first()

        # Get latest valuation run and insurance revenue from it
        latest_valuation_run = ValuationRun.objects.filter(status='COMPLETED').order_by('-created_at').first()
        insurance_revenue_from_run = Decimal('0.00')
        
        if latest_valuation_run:
            # Get insurance revenue from cohort group results (aggregated)
            cohort_results = CohortGroupValuationResult.objects.filter(valuation_run=latest_valuation_run)
            insurance_revenue_from_run = cohort_results.aggregate(
                total=Sum('total_insurance_revenue')
            )['total'] or Decimal('0.00')
            
            # If no cohort results, try PAA results
            if insurance_revenue_from_run == Decimal('0.00'):
                paa_results = PAAValuationResult.objects.filter(valuation_run=latest_valuation_run)
                insurance_revenue_from_run = paa_results.aggregate(
                    total=Sum('insurance_revenue')
                )['total'] or Decimal('0.00')

        # Calculate total assets from ChartOfAccounts (asset accounts)
        asset_account_types = [
            'CASH_AND_CASH_EQUIVALENTS',
            'TRADE_RECEIVABLES',
            'INVENTORIES',
            'INVESTMENTS',
            'FIXED_ASSET',
            'OTHER_CURRENT_ASSET',
            'OTHER_NON_CURRENT_ASSET',
        ]
        
        asset_accounts = ChartOfAccounts.objects.filter(
            is_active=True,
            account_type__in=asset_account_types
        )
        
        total_assets_from_chart = Decimal('0.00')
        for account in asset_accounts:
            account_balance = account.balance
            if account_balance > Decimal('0'):  # Only sum positive balances for assets
                total_assets_from_chart += account_balance

        # Calculate total equity from ChartOfAccounts (equity accounts)
        equity_account_types = [
            'EQUITY',
            'RETAINED_EARNINGS',
            'SHARE_CAPITAL',
        ]
        
        equity_accounts = ChartOfAccounts.objects.filter(
            is_active=True,
            account_type__in=equity_account_types
        )
        
        total_equity_from_chart = Decimal('0.00')
        for account in equity_accounts:
            account_balance = account.balance
            if account_balance > Decimal('0'):  # Only sum positive balances for equity
                total_equity_from_chart += account_balance

        # Calculate total liabilities from ChartOfAccounts (liability accounts)
        liability_account_types = [
            'TRADE_PAYABLES',
            'TAXATION_LIABILITY',
            'DEFERRED_TAX',
            'NON_CURRENT_LIABILITY',
            'OTHER_CURRENT_LIABILITY',
        ]
        
        liability_accounts = ChartOfAccounts.objects.filter(
            is_active=True,
            account_type__in=liability_account_types
        )
        
        total_liabilities_from_chart = Decimal('0.00')
        for account in liability_accounts:
            # Liability accounts have CREDIT normal balance
            # The balance property returns: credits - debits for credit accounts
            # For liabilities, a positive balance means we owe that amount
            account_balance = account.balance
            if account.normal_balance == 'CREDIT':
                # For credit accounts, positive balance = liability
                if account_balance > Decimal('0'):
                    total_liabilities_from_chart += account_balance
                # If negative, it means we have an asset (overpayment), ignore or could be netted
            else:
                # If somehow a liability account has debit normal balance, take absolute value
                total_liabilities_from_chart += abs(account_balance)

        # Calculate financial summary (use insurance revenue from latest run if available)
        financial_summary = self._get_financial_summary(
            latest_profit_loss, 
            latest_balance_sheet, 
            insurance_revenue_from_run,
            total_assets_from_chart,
            total_equity_from_chart,
            total_liabilities_from_chart
        )

        # Get statistics
        stats = {
            'total_profit_loss_statements': profit_loss_statements.count(),
            'total_balance_sheets': balance_sheets.count(),
            'total_journal_entries': JournalEntry.objects.count(),
            'total_chart_accounts': ChartOfAccounts.objects.count(),
            'posted_journal_entries': JournalEntry.objects.filter(status='POSTED').count(),
        }

        # Get recent journal entries
        recent_journal_entries = JournalEntry.objects.select_related(
            'created_by'
        ).order_by('-entry_date', '-created_at')[:10]

        # Get chart of accounts (active accounts, grouped by account type)
        chart_of_accounts = ChartOfAccounts.objects.filter(is_active=True).order_by('account_code')[:20]
        
        # Group chart of accounts by account type
        chart_accounts_by_type = {}
        for account in chart_of_accounts:
            account_type = account.get_account_type_display()
            if account_type not in chart_accounts_by_type:
                chart_accounts_by_type[account_type] = []
            chart_accounts_by_type[account_type].append(account)

        # Get latest update
        latest_journal = JournalEntry.objects.order_by('-created_at').first()
        last_updated = latest_journal.created_at if latest_journal else None

        context.update({
            'title': 'Financial Reports Dashboard',
            'profit_loss_statements': profit_loss_statements[:5],
            'balance_sheets': balance_sheets[:5],
            'latest_profit_loss': latest_profit_loss,
            'latest_balance_sheet': latest_balance_sheet,
            'financial_summary': financial_summary,
            'stats': stats,
            'recent_journal_entries': recent_journal_entries,
            'last_updated': last_updated,
            'chart_of_accounts': chart_of_accounts,
            'chart_accounts_by_type': chart_accounts_by_type,
            'latest_valuation_run': latest_valuation_run,
            'insurance_revenue_from_run': insurance_revenue_from_run,
            'total_assets_from_chart': total_assets_from_chart,
            'total_equity_from_chart': total_equity_from_chart,
            'total_liabilities_from_chart': total_liabilities_from_chart,
            'can_generate_statements': True,
        })

        return context

    def _get_financial_summary(self, profit_loss, balance_sheet, insurance_revenue_from_run=None, total_assets_from_chart=None, total_equity_from_chart=None, total_liabilities_from_chart=None):
        """Calculate financial summary metrics"""
        summary = {
            'insurance_revenue': Decimal('0'),
            'total_liabilities': Decimal('0'),
            'total_assets': Decimal('0'),
            'total_equity': Decimal('0'),
        }

        # Use insurance revenue from latest valuation run if provided, otherwise from profit & loss
        if insurance_revenue_from_run and insurance_revenue_from_run > Decimal('0'):
            summary['insurance_revenue'] = insurance_revenue_from_run
        elif profit_loss:
            summary['insurance_revenue'] = profit_loss.insurance_revenue or Decimal('0')

        # Use total assets from chart of accounts if provided, otherwise from balance sheet
        if total_assets_from_chart and total_assets_from_chart > Decimal('0'):
            summary['total_assets'] = total_assets_from_chart
        elif balance_sheet:
            summary['total_assets'] = balance_sheet.total_assets or Decimal('0')

        # Use total equity from chart of accounts if provided, otherwise from balance sheet
        if total_equity_from_chart and total_equity_from_chart > Decimal('0'):
            summary['total_equity'] = total_equity_from_chart
        elif balance_sheet:
            summary['total_equity'] = balance_sheet.total_equity or Decimal('0')

        # Use total liabilities from chart of accounts if provided, otherwise from balance sheet
        if total_liabilities_from_chart and total_liabilities_from_chart > Decimal('0'):
            summary['total_liabilities'] = total_liabilities_from_chart
        elif balance_sheet:
            summary['total_liabilities'] = balance_sheet.total_liabilities or Decimal('0')

        return summary


# =========================================================================================
#   Chart Of Accounts
# =========================================================================================

class ChartOfAccountsTemplateView(ReportsBaseView, TemplateView):
    template_name = 'pages/core/reports/chart-of-accounts.html'


class ChartOfAccountsListView(ReportsBaseView, ListView):
    """List view for chart of accounts with filtering and pagination"""
    model = ChartOfAccounts
    template_name = 'pages/core/reports/partials/chart_of_accounts_list.html'
    context_object_name = 'accounts'
    ordering = ['account_code']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        """Filter accounts based on search parameters and tenant"""
        queryset = super().get_queryset().all()

        # Search functionality
        search = self.request.GET.get('search')
        if search:
            queryset = queryset.filter(
                Q(account_name__icontains=search) |
                Q(account_code__icontains=search) |
                Q(description__icontains=search)
            )

        # Account type filter
        account_type = self.request.GET.get('account_type')
        if account_type:
            queryset = queryset.filter(account_type=account_type)

        # Status filter
        status = self.request.GET.get('status')
        if status:
            queryset = queryset.filter(is_active=(status == 'active'))

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'search_query': self.request.GET.get('search', ''),
            'selected_account_type': self.request.GET.get('account_type', ''),
            'selected_status': self.request.GET.get('status', ''),
            'account_types': [
                ('ASSET', 'Asset'),
                ('LIABILITY', 'Liability'),
                ('EQUITY', 'Equity'),
                ('REVENUE', 'Revenue'),
                ('EXPENSE', 'Expense'),
            ],
        })
        return context


class ChartOfAccountsCreateView(ReportsBaseView, CreateView):
    model = ChartOfAccounts
    template_name = 'pages/core/reports/forms/chart_of_accounts_form.html'
    form_class = ChartOfAccountsForm
    # fields = ['account_code', 'account_name', 'account_type', 'parent_account', 'ifrs17_component','currency', 'description', 'is_active']

    def form_valid(self, form):
        # Set audit fields
        form.instance.created_by = self.request.user
        form.save()
        messages.success(self.request, 'Account Created')
        response = HttpResponse(status=200)
        response["HX-Redirect"] = self.get_success_url()
        return response

    def get_success_url(self):
        return reverse_lazy('reports:chart_of_accounts')


class ChartOfAccountsDetailView(ReportsBaseView, DetailView):
    """Detailed view for a single chart of account"""
    model = ChartOfAccounts
    template_name = 'pages/core/reports/chart_of_accounts_detail.html'
    context_object_name = 'account'

    def get_context_data(self, **kwargs):
        """Add comprehensive context data for the detail view including general ledger items"""
        context = super().get_context_data(**kwargs) or {}
        account = self.object

        # Get related journal entries for this account (General Ledger Items)
        from valuations.models import JournalEntry
        from django.db.models import Q, Sum, Count
        from django.core.paginator import Paginator
        
        # Build comprehensive general ledger query
        general_ledger_entries = JournalEntry.objects.filter(
            Q(debit_account=account) | Q(credit_account=account)
        ).select_related(
            'currency', 'debit_account', 'credit_account',
            'contract', 'cohort_group', 'prepared_by', 'approved_by'
        ).order_by('-entry_date', '-created_at')

        # Get recent entries for quick view (limit to 20 for better overview)
        recent_entries = general_ledger_entries[:20]

        # Calculate comprehensive account balance and transaction summary
        debit_entries = JournalEntry.objects.filter(debit_account=account)
        credit_entries = JournalEntry.objects.filter(credit_account=account)
        
        debit_total = debit_entries.aggregate(total=Sum('amount'))['total'] or 0
        credit_total = credit_entries.aggregate(total=Sum('amount'))['total'] or 0

        # Calculate balance based on account type
        if account.account_type in ['ASSET', 'EXPENSE']:
            balance = debit_total - credit_total
        else:  # LIABILITY, EQUITY, REVENUE
            balance = credit_total - debit_total

        # Enhanced transaction summary with more details
        transaction_summary = {
            'total_debits': debit_total,
            'total_credits': credit_total,
            'current_balance': balance,
            'total_entries': general_ledger_entries.count(),
            'debit_entries_count': debit_entries.count(),
            'credit_entries_count': credit_entries.count(),
        }

        # Get entries by status for better overview
        entries_by_status = general_ledger_entries.values('status').annotate(
            count=Count('id'),
            total_amount=Sum('amount')
        ).order_by('status')

        # Get entries by IFRS 17 component
        entries_by_component = general_ledger_entries.exclude(
            ifrs17_component__in=['N/A', '']
        ).values('ifrs17_component').annotate(
            count=Count('id'),
            total_amount=Sum('amount')
        ).order_by('ifrs17_component')

        # Get entries by entry type
        entries_by_type = general_ledger_entries.values('entry_type').annotate(
            count=Count('id'),
            total_amount=Sum('amount')
        ).order_by('entry_type')

        # Get child accounts if this is a parent account
        child_accounts = ChartOfAccounts.objects.filter(
            parent_account=account
        ).order_by('account_code')

        # Get related contracts and cohort groups
        related_contracts = general_ledger_entries.filter(
            contract__isnull=False
        ).values_list('contract__contract_number', flat=True).distinct()[:10]

        related_cohort_groups = general_ledger_entries.filter(
            cohort_group__isnull=False
        ).values_list('cohort_group__name', flat=True).distinct()[:10]

        context.update({
            'title': f'Account Details - {account.account_code}',
            'journal_entries': recent_entries,  # Recent entries for display
            'general_ledger_entries': general_ledger_entries,  # Full queryset for pagination
            'transaction_summary': transaction_summary,
            'entries_by_status': entries_by_status,
            'entries_by_component': entries_by_component,
            'entries_by_type': entries_by_type,
            'child_accounts': child_accounts,
            'related_contracts': related_contracts,
            'related_cohort_groups': related_cohort_groups,
        })

        return context


class ChartOfAccountsUpdateView(ReportsBaseView, UpdateView):
    model = ChartOfAccounts
    template_name = 'pages/core/reports/forms/chart_of_accounts_form.html'
    form_class = ChartOfAccountsForm
    # fields = ['account_code', 'account_name', 'account_type', 'parent_account', 'description', 'is_active']

    def form_valid(self, form):
        # Set audit fields
        messages.success(self.request, 'Account Updated')
        form.instance.updated_by = self.request.user
        form.save()
        response = HttpResponse(status=200)
        response['HX-Redirect'] = self.get_success_url()
        return response

    def get_success_url(self):

        if self.request.GET.get('account_view'):
            if self.request.GET.get('from_transition'):
                return reverse_lazy('reports:chart_of_accounts_detail', kwargs={'pk': self.object.pk})+"?from_transition=1"
            return reverse_lazy('reports:chart_of_accounts_detail', kwargs={'pk': self.object.pk})
        return reverse_lazy('reports:chart_of_accounts')


# =========================================================================================
#   Journal Entries
# =========================================================================================

class JournalEntriesCreateView(ReportsBaseView, CreateView):
    model = JournalEntry
    form_class = JournalEntryForm
    template_name = 'pages/core/reports/forms/journal_entries_form.html'

    def form_valid(self, form):
        messages.success(self.request, 'Account Created')
        form.instance.created_by = self.request.user
        form.save()
        response = HttpResponse(status=200)
        response['HX-Redirect'] = self.get_success_url()
        return response

    def get_success_url(self):
        return reverse_lazy('reports:journal_entries')


class JournalEntriesTemplateView(ReportsBaseView, TemplateView):
    template_name = 'pages/core/reports/journal-entries.html'


class JournalEntriesListView(ReportsBaseView, ListView):
    """List view for Journal Entries with filtering, search, and pagination"""
    model = JournalEntry
    template_name = 'pages/core/reports/partials/journal_entries_list.html'
    context_object_name = 'journal_entries'
    ordering = ['-created_at']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = super().get_queryset().filter()

        # Search functionality
        search_query = self.request.GET.get('search', '')
        if search_query:
            queryset = queryset.filter(
                Q(entry_number__icontains=search_query) |
                Q(description__icontains=search_query) |
                Q(reference__icontains=search_query)
            )

        # Filter by entry type
        entry_type = self.request.GET.get('entry_type', '')
        if entry_type:
            queryset = queryset.filter(entry_type=entry_type)

        # Filter by status
        status = self.request.GET.get('status', '')
        if status:
            queryset = queryset.filter(status=status)

        # Account filter - filter by debit or credit account
        account = self.request.GET.get('account')
        if account:
            queryset = queryset.filter(
                Q(debit_account_id=account) | Q(credit_account_id=account)
            )

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # Get all accounts for the account filter dropdown
        from valuations.models import ChartOfAccounts
        accounts = ChartOfAccounts.objects.filter(is_active=True).order_by('account_code')
        
        context.update({
            'search_query': self.request.GET.get('search', ''),
            'selected_entry_type': self.request.GET.get('entry_type', ''),
            'selected_status': self.request.GET.get('status', ''),
            'selected_account': self.request.GET.get('account', ''),
            'entry_types': [
                ('debit', 'Debit'),
                ('credit', 'Credit'),
            ],
            'accounts': accounts,
            'sidebar': 'financial_statements.html'
        })
        return context


class JournalEntriesUpdateView(ReportsBaseView, UpdateView):
    model = JournalEntry
    form_class = JournalEntryForm
    template_name = 'pages/core/reports/forms/journal_entries_form.html'

    def form_valid(self, form):
        messages.success(self.request, 'Account Updated')
        form.instance.updated_by = self.request.user
        form.save()
        response = HttpResponse(status=200)
        response['HX-Redirect'] = self.get_success_url()
        return response

    def get_queryset(self):
        return super().get_queryset().filter()

    def get_success_url(self):
        return reverse_lazy('reports:journal_entries')


class JournalEntriesDetailView(ReportsBaseView, DetailView):
    model = JournalEntry
    template_name = 'pages/core/reports/journal_entries_detail.html'
    context_object_name = 'journal_entry'

    def get_queryset(self):
        return super().get_queryset().filter()


# =========================================================================================
#   Financials
# =========================================================================================


class BalanceSheetListView(ReportsBaseView, ListView):
    """List view for balance sheets across all valuation runs"""

    model = BalanceSheet
    template_name = 'pages/core/reports/balance_sheet_list.html'
    context_object_name = 'balance_sheets'
    ordering = ['-measurement_period__end_date']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        """Filter balance sheets by completed valuation runs"""
        return BalanceSheet.objects.filter(
            measurement_period__valuation_runs__status='COMPLETED'
        ).select_related(
            'measurement_period',
            'currency'
        ).order_by('-measurement_period__end_date')

    def get_context_data(self, **kwargs):
        """Add additional context data"""
        context = super().get_context_data(**kwargs)
        context.update({
            'title': 'Balance Sheets',
            'total_balance_sheets': self.get_queryset().count(),
        })
        return context


class BalanceSheetView(ReportsBaseView, TemplateView):
    """Dynamic balance sheet view generated from ChartOfAccounts"""
    template_name = 'pages/core/reports/balance_sheet.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from core.models import BusinessUnit, Currency
        from datetime import date
        from decimal import Decimal

        # Get filter parameters
        reporting_date_str = self.request.GET.get('reporting_date')
        business_unit_id = self.request.GET.get('business_unit')
        product_line = self.request.GET.get('product_line')
        currency_id = self.request.GET.get('currency')

        # Default to today if no date provided
        if reporting_date_str:
            try:
                reporting_date = date.fromisoformat(reporting_date_str)
            except ValueError:
                reporting_date = date.today()
        else:
            reporting_date = date.today()

        # Get filter objects
        business_unit = None
        if business_unit_id:
            try:
                business_unit = BusinessUnit.objects.get(id=business_unit_id)
            except BusinessUnit.DoesNotExist:
                pass

        currency = None
        if currency_id:
            try:
                currency = Currency.objects.get(id=currency_id)
            except Currency.DoesNotExist:
                pass

        # Build account query - filter by account types that appear in balance sheet
        balance_sheet_account_types = [
            'OTHER_NON_CURRENT_ASSET',
            'OTHER_CURRENT_ASSET',
            'FIXED_ASSET',
            'INVENTORIES',
            'INVESTMENTS',
            'CASH_AND_CASH_EQUIVALENTS',
            'TRADE_RECEIVABLES',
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
        
        accounts_query = ChartOfAccounts.objects.filter(
            is_active=True,
            account_type__in=balance_sheet_account_types
        ).exclude(
            account_type='SUSPENSE'  # Explicitly exclude suspense accounts from balance sheet
        )
        
        # Check suspense account balance for debugging
        suspense_accounts = ChartOfAccounts.objects.filter(
            account_type='SUSPENSE',
            is_active=True
        )
        if currency:
            suspense_accounts = suspense_accounts.filter(currency=currency)
        
        suspense_balance = Decimal('0')
        for suspense_account in suspense_accounts:
            suspense_balance += suspense_account.balance_by_date(reporting_date)

        if business_unit:
            accounts_query = accounts_query.filter(business_unit=business_unit)
        if currency:
            accounts_query = accounts_query.filter(currency=currency)
        if product_line:
            # product_line is a string field in ChartOfAccounts, not a FK
            accounts_query = accounts_query.filter(product_line=product_line)

        accounts = accounts_query.select_related('currency', 'business_unit')
        
        # Initialize debug tracking
        account_debug_info = []
        total_debit_balance = Decimal('0')
        total_credit_balance = Decimal('0')

        # Initialize balance sheet totals
        balance_sheet_data = {
            # Assets
            'cash_and_cash_equivalents': Decimal('0'),
            'short_term_investments': Decimal('0'),
            'trade_receivables': Decimal('0'),
            'insurance_receivables': Decimal('0'),
            'reinsurance_receivables': Decimal('0'),
            'prepaid_expenses': Decimal('0'),
            'other_current_assets': Decimal('0'),
            'investments': Decimal('0'),
            'deferred_tax_assets': Decimal('0'),
            'other_assets': Decimal('0'),
            'insurance_contract_assets': Decimal('0'),
            'reinsurance_contract_assets': Decimal('0'),
            'insurance_acquisition_cashflow_assets': Decimal('0'),
            
            # Liabilities
            'trade_payables': Decimal('0'),
            'insurance_payables': Decimal('0'),
            'reinsurance_payables': Decimal('0'),
            'accrued_expenses': Decimal('0'),
            'current_tax_liabilities': Decimal('0'),
            'other_current_liabilities': Decimal('0'),
            'deferred_tax_liabilities': Decimal('0'),
            'other_liabilities': Decimal('0'),
            'insurance_contract_liabilities': Decimal('0'),
            'reinsurance_contract_liabilities': Decimal('0'),
            
            # Equity
            'share_capital': Decimal('0'),
            'retained_earnings': Decimal('0'),
            'other_comprehensive_income': Decimal('0'),
        }

        # Calculate balances for each account
        uncategorized_accounts = []
        account_debug_info = []
        for account in accounts:
            balance = account.balance_by_date(reporting_date)
            
            # Track balance by normal balance type for debugging
            if account.normal_balance == 'DEBIT':
                total_debit_balance += balance
            else:
                total_credit_balance += balance
            
            account_debug_info.append({
                'code': account.account_code,
                'name': account.account_name,
                'type': account.account_type,
                'ifrs17': account.ifrs17_component,
                'ifrs4': account.ifrs4_component,
                'balance': balance,
                'normal_balance': account.normal_balance
            })
            
            # Map accounts to balance sheet categories based on account_type and ifrs17_component
            account_type = account.account_type
            ifrs17_component = account.ifrs17_component
            ifrs4_component = account.ifrs4_component
            categorized = False

            # Assets - check account_type first, then ifrs17_component
            if account_type == 'CASH_AND_CASH_EQUIVALENTS':
                balance_sheet_data['cash_and_cash_equivalents'] += balance
                categorized = True
            elif account_type == 'INVESTMENTS':
                balance_sheet_data['investments'] += balance
                balance_sheet_data['short_term_investments'] += balance
                categorized = True
            elif account_type == 'TRADE_RECEIVABLES':
                balance_sheet_data['trade_receivables'] += balance
                categorized = True
            elif account_type == 'OTHER_CURRENT_ASSET':
                if ifrs4_component == 'DAC':
                    balance_sheet_data['insurance_acquisition_cashflow_assets'] += balance
                else:
                    balance_sheet_data['other_current_assets'] += balance
                categorized = True
            elif account_type == 'FIXED_ASSET':
                balance_sheet_data['other_assets'] += balance
                categorized = True
            elif account_type == 'OTHER_NON_CURRENT_ASSET':
                balance_sheet_data['other_assets'] += balance
                categorized = True
            elif account_type == 'INVENTORIES':
                balance_sheet_data['other_current_assets'] += balance
                categorized = True
            
            # Liabilities
            elif account_type == 'TRADE_PAYABLES':
                balance_sheet_data['trade_payables'] += balance
                categorized = True
            elif account_type == 'OTHER_CURRENT_LIABILITY':
                if ifrs4_component == 'UNEARNED_PREMIUM':
                    balance_sheet_data['insurance_contract_liabilities'] += balance
                elif ifrs4_component == 'CLAIM_RESERVES':
                    balance_sheet_data['insurance_contract_liabilities'] += balance
                elif ifrs4_component == 'IBNR_RESERVES':
                    balance_sheet_data['insurance_contract_liabilities'] += balance
                else:
                    balance_sheet_data['other_current_liabilities'] += balance
                categorized = True
            elif account_type == 'NON_CURRENT_LIABILITY':
                balance_sheet_data['other_liabilities'] += balance
                categorized = True
            elif account_type == 'TAXATION_LIABILITY':
                balance_sheet_data['current_tax_liabilities'] += balance
                categorized = True
            elif account_type == 'DEFERRED_TAX':
                if account.normal_balance == 'DEBIT':
                    balance_sheet_data['deferred_tax_assets'] += balance
                else:
                    balance_sheet_data['deferred_tax_liabilities'] += balance
                categorized = True
            
            # Equity
            elif account_type == 'SHARE_CAPITAL':
                balance_sheet_data['share_capital'] += balance
                categorized = True
            elif account_type == 'RETAINED_EARNINGS':
                balance_sheet_data['retained_earnings'] += balance
                categorized = True
            elif account_type == 'EQUITY':
                balance_sheet_data['other_comprehensive_income'] += balance
                categorized = True
            
            # IFRS 17 components - check after account_type to avoid double counting
            if not categorized:
                if ifrs17_component == 'LRC':
                    if account.normal_balance == 'DEBIT':
                        balance_sheet_data['insurance_contract_assets'] += balance
                    else:
                        balance_sheet_data['insurance_contract_liabilities'] += balance
                    categorized = True
                elif ifrs17_component == 'LIC':
                    if account.normal_balance == 'DEBIT':
                        balance_sheet_data['insurance_contract_assets'] += balance
                    else:
                        balance_sheet_data['insurance_contract_liabilities'] += balance
                    categorized = True
                elif ifrs17_component == 'RA':
                    if account.normal_balance == 'DEBIT':
                        balance_sheet_data['insurance_contract_assets'] += balance
                    else:
                        balance_sheet_data['insurance_contract_liabilities'] += balance
                    categorized = True
                elif ifrs17_component == 'REINSURANCE_CONTRACT_ASSET':
                    balance_sheet_data['reinsurance_contract_assets'] += balance
                    categorized = True
                elif ifrs17_component == 'REINSURANCE_CONTRACT_LIABILITY':
                    balance_sheet_data['reinsurance_contract_liabilities'] += balance
                    categorized = True
                elif account_type == 'INSURANCE_CONTRACT':
                    # Generic insurance contract account - categorize by normal balance
                    if account.normal_balance == 'DEBIT':
                        balance_sheet_data['insurance_contract_assets'] += balance
                    else:
                        balance_sheet_data['insurance_contract_liabilities'] += balance
                    categorized = True
                elif account_type == 'REINSURANCE_CONTRACT':
                    # Generic reinsurance contract account - categorize by normal balance
                    if account.normal_balance == 'DEBIT':
                        balance_sheet_data['reinsurance_contract_assets'] += balance
                    else:
                        balance_sheet_data['reinsurance_contract_liabilities'] += balance
                    categorized = True
            
            # Track uncategorized accounts for debugging
            if not categorized:
                uncategorized_accounts.append({
                    'code': account.account_code,
                    'name': account.account_name,
                    'type': account_type,
                    'ifrs17': ifrs17_component,
                    'ifrs4': ifrs4_component,
                    'balance': balance,
                    'normal_balance': account.normal_balance
                })

        # Calculate totals
        total_other_assets = (
            balance_sheet_data['investments'] +
            balance_sheet_data['cash_and_cash_equivalents'] +
            balance_sheet_data['trade_receivables'] +
            balance_sheet_data['deferred_tax_assets'] +
            balance_sheet_data['other_assets']
        )
        
        total_insurance_assets = (
            balance_sheet_data['insurance_contract_assets'] +
            balance_sheet_data['reinsurance_contract_assets'] +
            balance_sheet_data['insurance_acquisition_cashflow_assets']
        )
        
        total_assets = total_insurance_assets + total_other_assets
        
        total_other_liabilities = (
            balance_sheet_data['deferred_tax_liabilities'] +
            balance_sheet_data['trade_payables'] +
            balance_sheet_data['other_current_liabilities'] +
            balance_sheet_data['current_tax_liabilities'] +
            balance_sheet_data['other_liabilities']
        )
        
        total_insurance_liabilities = (
            balance_sheet_data['insurance_contract_liabilities'] +
            balance_sheet_data['reinsurance_contract_liabilities']
        )
        
        total_liabilities = total_insurance_liabilities + total_other_liabilities
        
        total_equity = (
            balance_sheet_data['share_capital'] +
            balance_sheet_data['retained_earnings'] +
            balance_sheet_data['other_comprehensive_income']
        )
        
        # Calculate difference for debugging
        difference = total_assets - (total_liabilities + total_equity)
        
        # Calculate expected balance: Assets (debit) should equal Liabilities + Equity (credit)
        # If accounts are properly categorized, total_debit_balance should equal total_credit_balance
        balance_check_by_type = abs(total_debit_balance - total_credit_balance)
        
        # The suspense account balance should equal the difference if opening balances aren't balanced
        # Suspense account accumulates: Credits (from asset debits) - Debits (from liability/equity credits)
        # = Total Asset Opening Balances - Total Liability/Equity Opening Balances
        # = Assets - (Liabilities + Equity) = difference
        
        # Create a mock balance sheet object for template compatibility
        class BalanceSheetData:
            def __init__(self, data, reporting_date, business_unit, currency, uncategorized_accounts, difference, account_debug_info, total_debit_balance, total_credit_balance, suspense_balance):
                for key, value in data.items():
                    setattr(self, key, value)
                self.reporting_date = reporting_date
                self.statement_date = reporting_date
                self.business_unit = business_unit
                self.currency = currency
                self.balance_check = abs(difference) < Decimal('0.01')
                self.total_assets = total_assets
                self.total_liabilities = total_liabilities
                self.total_equity = total_equity
                self.difference = difference
                self.uncategorized_accounts = uncategorized_accounts
                self.account_debug_info = account_debug_info
                self.total_debit_balance = total_debit_balance
                self.total_credit_balance = total_credit_balance
                self.balance_check_by_type = abs(total_debit_balance - total_credit_balance)
                self.suspense_balance = suspense_balance
                # For template compatibility
                self.cash_and_equivalents = data['cash_and_cash_equivalents']
                self.receivables = data['trade_receivables'] + data['insurance_receivables'] + data['reinsurance_receivables']
                self.payables = data['trade_payables']
                self.other_liabilities = data['other_current_liabilities'] + data['other_liabilities']

        balance_sheet = BalanceSheetData(
            balance_sheet_data,
            reporting_date,
            business_unit,
            currency or (accounts.first().currency if accounts.exists() else None),
            uncategorized_accounts,
            difference,
            account_debug_info,
            total_debit_balance,
            total_credit_balance,
            suspense_balance
        )

        # Get filter options
        business_units = BusinessUnit.objects.filter(is_active=True).order_by('name')
        currencies = Currency.objects.all().order_by('code')
        
        # Get product lines - ChartOfAccounts.product_line is a CharField, so get distinct values
        product_line_values = ChartOfAccounts.objects.filter(
            product_line__isnull=False,
            product_line__gt=''
        ).values_list('product_line', flat=True).distinct().order_by('product_line')
        
        # Create a simple list of dicts for template compatibility
        product_lines = [{'id': pl, 'name': pl} for pl in product_line_values]

        context.update({
            'balance_sheet': balance_sheet,
            'business_units': business_units,
            'currencies': currencies,
            'product_lines': product_lines,
            'reporting_date': reporting_date_str or reporting_date.isoformat(),
        })
        
        return context


@login_required
@require_http_methods(["POST"])
def post_journal_entry(request, pk):
    """Post a journal entry (mark as posted)"""
    try:
        journal_entry = JournalEntry.objects.get(pk=pk)
        journal_entry.post(request.user)
        print("after", journal_entry.status)

        messages.success(request, f'Journal entry {journal_entry.entry_number} has been posted successfully.')
    except JournalEntry.DoesNotExist:
        messages.error(request, 'Journal entry not found.')
    except ValueError as e:
        messages.error(request, f'Error posting journal entry {e}')

    return redirect('reports:journal_entries')

@login_required
@require_http_methods(["POST"])
def approve_journal_entry(request, pk):
    """Post a journal entry (mark as posted)"""
    try:
        journal_entry = JournalEntry.objects.get(pk=pk)
        journal_entry.approve(request.user)
        messages.success(request, f'Journal entry {journal_entry.entry_number} has been approved successfully.')
    except JournalEntry.DoesNotExist:
        messages.error(request, 'Journal entry not found.')
    except ValueError as e:
        messages.error(request, f'Error posting journal entry {e}')

    return redirect('reports:journal_entries')


class IncomeStatementListView(ReportsBaseView, ListView):
    """List view for income statements (profit and loss) across all valuation runs"""

    model = ProfitAndLoss
    template_name = 'pages/core/reports/income_statement_list.html'
    context_object_name = 'income_statements'
    ordering = ['-measurement_period__end_date']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        """Filter income statements by completed valuation runs"""
        return ProfitAndLoss.objects.filter(
            measurement_period__valuation_runs__status='COMPLETED'
        ).select_related(
            'measurement_period',
            'currency'
        ).order_by('-measurement_period__end_date')

    def get_context_data(self, **kwargs):
        """Add additional context data"""
        context = super().get_context_data(**kwargs)
        context.update({
            'title': 'Income Statements',
            'total_income_statements': self.get_queryset().count(),
        })
        return context


class IncomeStatementView(ReportsBaseView, TemplateView):
    """Dynamic income statement view generated from ChartOfAccounts"""
    template_name = 'pages/core/reports/income_statement.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from datetime import date
        from decimal import Decimal

        # Get filter parameters
        period_start_str = self.request.GET.get('period_start')
        period_end_str = self.request.GET.get('period_end')
        business_unit_id = self.request.GET.get('business_unit')
        product_line = self.request.GET.get('product_line')
        currency_id = self.request.GET.get('currency')

        # Default to current year if no dates provided
        today = date.today()
        if period_start_str:
            try:
                period_start = date.fromisoformat(period_start_str)
            except ValueError:
                period_start = date(today.year, 1, 1)
        else:
            period_start = date(today.year, 1, 1)

        if period_end_str:
            try:
                period_end = date.fromisoformat(period_end_str)
            except ValueError:
                period_end = today
        else:
            period_end = today

        # Get filter objects
        business_unit = None
        if business_unit_id:
            try:
                business_unit = BusinessUnit.objects.get(id=business_unit_id)
            except BusinessUnit.DoesNotExist:
                pass

        currency = None
        if currency_id:
            try:
                currency = Currency.objects.get(id=currency_id)
            except Currency.DoesNotExist:
                pass

        # Build account query - filter by account types that appear in income statement
        income_statement_account_types = [
            'REVENUE',
            'EXPENSE',
            'COST_OF_SALES',
            'OTHER_INCOME',
            'OTHER_EXPENSE',
            'INSURANCE_CONTRACT',  # Can have revenue/expense components
            'REINSURANCE_CONTRACT',  # Can have revenue/expense components
        ]
        
        accounts_query = ChartOfAccounts.objects.filter(
            is_active=True,
            account_type__in=income_statement_account_types
        ).exclude(
            account_type='SUSPENSE'
        )

        if business_unit:
            accounts_query = accounts_query.filter(business_unit=business_unit)
        if currency:
            accounts_query = accounts_query.filter(currency=currency)
        if product_line:
            accounts_query = accounts_query.filter(product_line=product_line)

        accounts = accounts_query.select_related('currency', 'business_unit')

        # Initialize income statement totals
        income_statement_data = {
            # Insurance Revenue
            'insurance_revenue_csm_release': Decimal('0'),
            'insurance_revenue_risk_adjustment_release': Decimal('0'),
            'insurance_revenue_experience_adjustments': Decimal('0'),
            'insurance_revenue_other': Decimal('0'),
            
            # Insurance Service Expenses
            'incurred_claims_current_period': Decimal('0'),
            'incurred_claims_past_periods': Decimal('0'),
            'amortization_acquisition_cashflows': Decimal('0'),
            'other_insurance_service_expenses': Decimal('0'),
            
            # Insurance Finance Result
            'insurance_finance_income': Decimal('0'),
            'insurance_finance_expenses': Decimal('0'),
            
            # Reinsurance Result
            'reinsurance_revenue': Decimal('0'),
            'reinsurance_expenses': Decimal('0'),
            'reinsurance_finance_income': Decimal('0'),
            'reinsurance_finance_expenses': Decimal('0'),
            
            # Other Income and Expenses
            'investment_income': Decimal('0'),
            'other_income': Decimal('0'),
            'other_expenses': Decimal('0'),
            
            # Tax
            'income_tax_expense': Decimal('0'),
        }

        # Calculate period balances for each account
        # For income statement, we need the change during the period, not the balance
        uncategorized_accounts = []
        for account in accounts:
            # Get balance at end of period (inclusive)
            balance_end = account.balance_by_date(period_end)
            # Get balance at start of period (exclusive - day before period starts)
            # Use the day before period_start to exclude opening balances on period_start
            balance_start_date = period_start - timedelta(days=1)
            balance_start = account.balance_by_date(balance_start_date) if balance_start_date >= account.created_at.date() else Decimal('0')
            # Period activity = change during period (includes transactions on period_start and period_end)
            period_activity = balance_end - balance_start
            
            # For revenue accounts (credit normal), positive activity is revenue
            # For expense accounts (debit normal), positive activity is expense
            account_type = account.account_type
            ifrs17_component = account.ifrs17_component
            ifrs4_component = account.ifrs4_component
            account_name_lower = account.account_name.lower()
            categorized = False

            # Insurance Revenue - IFRS 17 components
            if ifrs17_component == 'INS_REV':
                if 'csm' in account_name_lower or 'service margin' in account_name_lower:
                    income_statement_data['insurance_revenue_csm_release'] += period_activity if account.normal_balance == 'CREDIT' else -period_activity
                elif 'risk' in account_name_lower or 'adjustment' in account_name_lower:
                    income_statement_data['insurance_revenue_risk_adjustment_release'] += period_activity if account.normal_balance == 'CREDIT' else -period_activity
                elif 'experience' in account_name_lower:
                    income_statement_data['insurance_revenue_experience_adjustments'] += period_activity if account.normal_balance == 'CREDIT' else -period_activity
                else:
                    income_statement_data['insurance_revenue_other'] += period_activity if account.normal_balance == 'CREDIT' else -period_activity
                categorized = True
            
            # Insurance Service Expenses - IFRS 17 components
            elif ifrs17_component == 'INS_EXP':
                if 'claim' in account_name_lower:
                    income_statement_data['incurred_claims_current_period'] += period_activity if account.normal_balance == 'DEBIT' else -period_activity
                elif 'acquisition' in account_name_lower or 'dac' in account_name_lower:
                    income_statement_data['amortization_acquisition_cashflows'] += period_activity if account.normal_balance == 'DEBIT' else -period_activity
                else:
                    income_statement_data['other_insurance_service_expenses'] += period_activity if account.normal_balance == 'DEBIT' else -period_activity
                categorized = True
            
            # Reinsurance
            elif ifrs17_component == 'REINSURANCE_REVENUE' or (account_type == 'REINSURANCE_CONTRACT' and account.normal_balance == 'CREDIT'):
                income_statement_data['reinsurance_revenue'] += period_activity if account.normal_balance == 'CREDIT' else -period_activity
                categorized = True
            elif ifrs17_component == 'REINSURANCE_EXPENSE' or (account_type == 'REINSURANCE_CONTRACT' and account.normal_balance == 'DEBIT'):
                income_statement_data['reinsurance_expenses'] += period_activity if account.normal_balance == 'DEBIT' else -period_activity
                categorized = True
            
            # Other Revenue and Income
            elif account_type == 'REVENUE':
                if 'investment' in account_name_lower or 'interest' in account_name_lower:
                    income_statement_data['investment_income'] += period_activity if account.normal_balance == 'CREDIT' else -period_activity
                else:
                    income_statement_data['insurance_revenue_other'] += period_activity if account.normal_balance == 'CREDIT' else -period_activity
                categorized = True
            elif account_type == 'OTHER_INCOME':
                income_statement_data['other_income'] += period_activity if account.normal_balance == 'CREDIT' else -period_activity
                categorized = True
            
            # Expenses
            elif account_type == 'EXPENSE':
                if 'claim' in account_name_lower:
                    income_statement_data['incurred_claims_current_period'] += period_activity if account.normal_balance == 'DEBIT' else -period_activity
                elif 'tax' in account_name_lower:
                    income_statement_data['income_tax_expense'] += period_activity if account.normal_balance == 'DEBIT' else -period_activity
                else:
                    income_statement_data['other_expenses'] += period_activity if account.normal_balance == 'DEBIT' else -period_activity
                categorized = True
            elif account_type == 'OTHER_EXPENSE':
                income_statement_data['other_expenses'] += period_activity if account.normal_balance == 'DEBIT' else -period_activity
                categorized = True
            elif account_type == 'COST_OF_SALES':
                income_statement_data['other_insurance_service_expenses'] += period_activity if account.normal_balance == 'DEBIT' else -period_activity
                categorized = True
            
            # Track uncategorized accounts
            if not categorized:
                uncategorized_accounts.append({
                    'code': account.account_code,
                    'name': account.account_name,
                    'type': account_type,
                    'ifrs17': ifrs17_component,
                    'ifrs4': ifrs4_component,
                    'period_activity': period_activity,
                    'normal_balance': account.normal_balance
                })

        # Calculate totals
        total_insurance_revenue = (
            income_statement_data['insurance_revenue_csm_release'] +
            income_statement_data['insurance_revenue_risk_adjustment_release'] +
            income_statement_data['insurance_revenue_experience_adjustments'] +
            income_statement_data['insurance_revenue_other']
        )
        
        total_insurance_service_expenses = (
            income_statement_data['incurred_claims_current_period'] +
            income_statement_data['incurred_claims_past_periods'] +
            income_statement_data['amortization_acquisition_cashflows'] +
            income_statement_data['other_insurance_service_expenses']
        )
        
        insurance_service_result = total_insurance_revenue - total_insurance_service_expenses
        
        net_insurance_finance_result = (
            income_statement_data['insurance_finance_income'] -
            income_statement_data['insurance_finance_expenses']
        )
        
        net_reinsurance_result = (
            income_statement_data['reinsurance_revenue'] +
            income_statement_data['reinsurance_finance_income'] -
            income_statement_data['reinsurance_expenses'] -
            income_statement_data['reinsurance_finance_expenses']
        )
        
        net_other_income = (
            income_statement_data['investment_income'] +
            income_statement_data['other_income'] -
            income_statement_data['other_expenses']
        )
        
        profit_before_tax = (
            insurance_service_result +
            net_insurance_finance_result +
            net_reinsurance_result +
            net_other_income
        )
        
        net_income = profit_before_tax - income_statement_data['income_tax_expense']
        
        # Calculate ratios
        total_revenue = total_insurance_revenue + income_statement_data['investment_income'] + income_statement_data['other_income']
        profit_margin = (net_income / total_revenue * 100) if total_revenue > 0 else Decimal('0')
        combined_ratio = ((total_insurance_service_expenses + income_statement_data['other_expenses']) / total_revenue * 100) if total_revenue > 0 else Decimal('0')
        expense_ratio = (income_statement_data['other_expenses'] / total_revenue * 100) if total_revenue > 0 else Decimal('0')
        claims_ratio = (total_insurance_service_expenses / total_revenue * 100) if total_revenue > 0 else Decimal('0')

        # Create a mock income statement object for template compatibility
        class IncomeStatementData:
            def __init__(self, data, period_start, period_end, business_unit, currency, uncategorized_accounts):
                for key, value in data.items():
                    setattr(self, key, value)
                self.reporting_period_start = period_start
                self.reporting_period_end = period_end
                self.business_unit = business_unit
                self.currency = currency
                self.uncategorized_accounts = uncategorized_accounts
                # Calculated fields
                self.total_insurance_revenue = total_insurance_revenue
                self.total_insurance_service_expenses = total_insurance_service_expenses
                self.insurance_service_result = insurance_service_result
                self.net_insurance_finance_result = net_insurance_finance_result
                self.net_reinsurance_result = net_reinsurance_result
                self.profit_before_tax = profit_before_tax
                self.net_income = net_income
                self.profit_margin = profit_margin
                self.combined_ratio = combined_ratio
                self.expense_ratio = expense_ratio
                self.claims_ratio = claims_ratio

        income_statement = IncomeStatementData(
            income_statement_data,
            period_start,
            period_end,
            business_unit,
            currency or (accounts.first().currency if accounts.exists() else None),
            uncategorized_accounts
        )

        # Get filter options
        business_units = BusinessUnit.objects.filter(is_active=True).order_by('name')
        currencies = Currency.objects.all().order_by('code')
        
        # Get product lines
        product_line_values = ChartOfAccounts.objects.filter(
            product_line__isnull=False,
            product_line__gt=''
        ).values_list('product_line', flat=True).distinct().order_by('product_line')
        
        product_lines = [{'id': pl, 'name': pl} for pl in product_line_values]

        context.update({
            'income_statement': income_statement,
            'business_units': business_units,
            'currencies': currencies,
            'product_lines': product_lines,
            'period_start': period_start_str or period_start.isoformat(),
            'period_end': period_end_str or period_end.isoformat(),
        })
        
        return context


class CashFlowStatementListView(ReportsBaseView, ListView):
    """List view for cash flow statements across all valuation runs"""

    model = BalanceSheet  # Using BalanceSheet as it contains cash flow data
    template_name = 'pages/core/reports/cash_flow_statement_list.html'
    context_object_name = 'cash_flow_statements'
    ordering = ['-measurement_period__end_date']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        """Filter cash flow data by completed valuation runs"""
        return BalanceSheet.objects.filter(
            measurement_period__valuation_runs__status='COMPLETED'
        ).select_related(
            'measurement_period',
            'currency'
        ).order_by('-measurement_period__end_date')

    def get_context_data(self, **kwargs):
        """Add additional context data"""
        context = super().get_context_data(**kwargs)
        context.update({
            'title': 'Cash Flow Statements',
            'total_cash_flow_statements': self.get_queryset().count(),
        })
        return context


# Create your views here.
class StatementOfFinancialPositionView(ReportsBaseView, TemplateView):
    template_name = "pages/core/reports/statement-of-financial-position.html"


class StatementOfFinancialPositionReinsurerView(ReportsBaseView, TemplateView):
    template_name = "pages/core/reports/statement-of-financial-position-reinsurer.html"


class StatementOfComprehensiveIncomeView(ReportsBaseView, TemplateView):
    template_name = "pages/core/reports/statement-of-comprehensive-income.html"


class StatementOfComprehensiveIncomeReinsurerView(ReportsBaseView, TemplateView):
    template_name = "pages/core/reports/statement-of-comprehensive-income-reinsurer.html"


class DisclosureNotesView(ReportsBaseView, TemplateView):
    template_name = "pages/core/reports/disclosure-notes.html"


class ReconciliationView(ReportsBaseView, TemplateView):
    template_name = "pages/core/reports/reconciliation.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from datetime import date
        from decimal import Decimal
        from django.db.models import Sum, Q
        from core.models import BusinessUnit, Currency
        from insurance_contracts.models import Portfolio

        # Get filter parameters
        reporting_date_str = self.request.GET.get('reporting_date')
        business_unit_id = self.request.GET.get('business_unit')
        currency_id = self.request.GET.get('currency')
        valuation_run_id = self.request.GET.get('valuation_run')

        # Default to today if no date provided
        if reporting_date_str:
            try:
                reporting_date = date.fromisoformat(reporting_date_str)
            except ValueError:
                reporting_date = date.today()
        else:
            reporting_date = date.today()

        # Get filter objects
        business_unit = None
        if business_unit_id:
            try:
                business_unit = BusinessUnit.objects.get(id=business_unit_id)
            except BusinessUnit.DoesNotExist:
                pass

        currency = None
        if currency_id:
            try:
                currency = Currency.objects.get(id=currency_id)
            except Currency.DoesNotExist:
                pass

        # Get valuation run
        valuation_run = None
        if valuation_run_id:
            try:
                valuation_run = ValuationRun.objects.get(id=valuation_run_id, status='COMPLETED')
            except ValuationRun.DoesNotExist:
                pass
        
        # If no valuation run specified, get the latest completed one
        if not valuation_run:
            valuation_run_query = ValuationRun.objects.filter(status='COMPLETED')
            if business_unit:
                valuation_run_query = valuation_run_query.filter(business_unit=business_unit)
            valuation_run = valuation_run_query.order_by('-created_at').first()

        # Get portfolio-level reconciliation data from cohort results
        portfolio_reconciliation = {}
        portfolios = []
        
        if valuation_run:
            # Get cohort results for this valuation run
            cohort_results_query = CohortGroupValuationResult.objects.filter(
                valuation_run=valuation_run
            ).select_related('cohort_group__portfolio', 'cohort_group__portfolio__currency', 'cohort_group__portfolio__business_unit')
            
            if business_unit:
                cohort_results_query = cohort_results_query.filter(
                    cohort_group__portfolio__business_unit=business_unit
                )
            if currency:
                cohort_results_query = cohort_results_query.filter(
                    cohort_group__portfolio__currency=currency
                )
            
            cohort_results = cohort_results_query.all()
            
            # Get previous period for opening balances
            previous_run = None
            if valuation_run.measurement_period:
                # Try to find previous period's run
                previous_periods = MeasurementPeriod.objects.filter(
                    end_date__lt=valuation_run.measurement_period.start_date
                ).order_by('-end_date')
                if previous_periods.exists():
                    previous_period = previous_periods.first()
                    previous_runs = ValuationRun.objects.filter(
                        measurement_period=previous_period,
                        status='COMPLETED'
                    )
                    if business_unit:
                        previous_runs = previous_runs.filter(business_unit=business_unit)
                    previous_run = previous_runs.order_by('-created_at').first()
            
            # Get previous cohort results for opening balances
            previous_cohort_results = {}
            if previous_run:
                prev_results = CohortGroupValuationResult.objects.filter(
                    valuation_run=previous_run
                ).select_related('cohort_group__portfolio')
                for prev_result in prev_results:
                    portfolio_id = prev_result.cohort_group.portfolio.id if prev_result.cohort_group.portfolio else None
                    if portfolio_id:
                        if portfolio_id not in previous_cohort_results:
                            previous_cohort_results[portfolio_id] = {}
                        cohort_id = prev_result.cohort_group.id
                        previous_cohort_results[portfolio_id][cohort_id] = prev_result
            
            # Aggregate by portfolio
            for result in cohort_results:
                portfolio = result.cohort_group.portfolio
                if not portfolio:
                    continue
                
                portfolio_id = portfolio.id
                if portfolio_id not in portfolio_reconciliation:
                    portfolio_reconciliation[portfolio_id] = {
                        'portfolio': portfolio,
                        'lrc': {
                            'opening_balance': Decimal('0'),
                            'premiums_received': Decimal('0'),
                            'acquisition_cash_flows': Decimal('0'),
                            'insurance_service_expenses': Decimal('0'),
                            'insurance_revenue': Decimal('0'),
                            'insurance_finance_expenses': Decimal('0'),
                            'closing_balance': Decimal('0'),
                        },
                        'lic': {
                            'opening_balance': Decimal('0'),
                            'incurred_claims': Decimal('0'),
                            'claims_paid': Decimal('0'),
                            'changes_in_risk_adjustment': Decimal('0'),
                            'insurance_finance_income': Decimal('0'),
                            'closing_balance': Decimal('0'),
                        },
                        'csm': {
                            'opening_balance': Decimal('0'),
                            'new_business': Decimal('0'),
                            'changes_in_estimates': Decimal('0'),
                            'interest_accretion': Decimal('0'),
                            'csm_released': Decimal('0'),
                            'closing_balance': Decimal('0'),
                        },
                        'revenue': {
                            'csm_released': Decimal('0'),
                            'risk_adjustment_released': Decimal('0'),
                            'expected_claims_recovered': Decimal('0'),
                            'experience_adjustments': Decimal('0'),
                            'total_revenue': Decimal('0'),
                        },
                        'loss_component': {
                            'opening_balance': Decimal('0'),
                            'onerous_contracts': Decimal('0'),
                            'reversals': Decimal('0'),
                            'unwinding_discount': Decimal('0'),
                            'closing_balance': Decimal('0'),
                        },
                    }
                    portfolios.append(portfolio)
                
                # Get previous period opening balance for this cohort
                prev_result = None
                if portfolio_id in previous_cohort_results:
                    cohort_id = result.cohort_group.id
                    if cohort_id in previous_cohort_results[portfolio_id]:
                        prev_result = previous_cohort_results[portfolio_id][cohort_id]
                
                port_data = portfolio_reconciliation[portfolio_id]
                
                # LRC Reconciliation
                # Note: In IFRS 17 reconciliation, movements are shown from LRC perspective:
                # - Premiums received increase LRC (positive)
                # - Acquisition cash flows (commissions paid) decrease LRC (negative, shown as outflows)
                # - Insurance revenue recognized decreases LRC (shown as negative movement, but positive revenue)
                # - Finance expenses increase LRC (positive)
                if prev_result:
                    port_data['lrc']['opening_balance'] += prev_result.total_closing_lrc or Decimal('0')
                port_data['lrc']['premiums_received'] += result.total_premiums_received or Decimal('0')
                # Acquisition cash flows are outflows (commissions paid), so negative from LRC perspective
                port_data['lrc']['acquisition_cash_flows'] -= (result.total_commission_paid or Decimal('0'))
                # Insurance revenue reduces LRC (credit to LRC, debit to revenue)
                # In LRC reconciliation, this is shown as a negative movement (reduces liability)
                # Note: The value itself is positive (revenue amount), but the movement is negative
                port_data['lrc']['insurance_revenue'] -= (result.total_insurance_revenue or Decimal('0'))
                port_data['lrc']['insurance_finance_expenses'] += (result.total_insurance_finance_expense or Decimal('0'))
                port_data['lrc']['closing_balance'] += result.total_closing_lrc or Decimal('0')
                
                # LIC Reconciliation
                if prev_result:
                    port_data['lic']['opening_balance'] += prev_result.total_lic or Decimal('0')
                port_data['lic']['incurred_claims'] += result.total_incurred_claims or Decimal('0')
                port_data['lic']['claims_paid'] -= (result.total_claim_payments or Decimal('0'))
                port_data['lic']['changes_in_risk_adjustment'] += (result.total_lic_risk_adjustment or Decimal('0'))
                port_data['lic']['insurance_finance_income'] += (result.total_lic_interest_accretion or Decimal('0'))
                port_data['lic']['closing_balance'] += result.total_lic or Decimal('0')
                
                # CSM Reconciliation (for PAA, CSM is typically zero, but we track it)
                if prev_result:
                    # CSM opening would come from previous period if available
                    pass
                port_data['csm']['interest_accretion'] += (result.total_lrc_interest_accretion or Decimal('0'))
                port_data['csm']['csm_released'] += (result.total_insurance_revenue or Decimal('0'))
                
                # Revenue Reconciliation
                port_data['revenue']['csm_released'] += (result.total_insurance_revenue or Decimal('0'))
                port_data['revenue']['risk_adjustment_released'] += (result.total_lic_risk_adjustment or Decimal('0'))
                port_data['revenue']['expected_claims_recovered'] += (result.total_incurred_claims or Decimal('0'))
                
                # Loss Component
                if prev_result:
                    port_data['loss_component']['opening_balance'] += (prev_result.total_onerous_loss or Decimal('0'))
                port_data['loss_component']['onerous_contracts'] += (result.total_onerous_loss or Decimal('0'))
                port_data['loss_component']['unwinding_discount'] += (result.total_insurance_finance_expense or Decimal('0'))
                port_data['loss_component']['closing_balance'] += (result.total_onerous_loss or Decimal('0'))
            
            # Calculate totals for each portfolio
            for portfolio_id, port_data in portfolio_reconciliation.items():
                # Calculate LRC closing balance from components
                # Note: Insurance revenue reduces LRC, so it's subtracted in the calculation
                # The closing balance should match the actual total_closing_lrc from results
                # We use the actual closing balance from results, not calculated
                # But we keep this calculation for validation
                # Note: closing_balance is already set from result.total_closing_lrc above
                # The reconciliation components should reconcile to this closing balance
                # Formula: Opening + Premiums + Acquisition flows - Insurance revenue + Finance expenses = Closing
                # Since insurance_revenue is stored as negative (reduction), we add it (subtract the negative)
                pass  # Closing balance already calculated from actual results
                
                # Calculate LIC closing balance from components
                port_data['lic']['closing_balance'] = (
                    port_data['lic']['opening_balance'] +
                    port_data['lic']['incurred_claims'] +
                    port_data['lic']['claims_paid'] +
                    port_data['lic']['changes_in_risk_adjustment'] +
                    port_data['lic']['insurance_finance_income']
                )
                
                # Calculate total revenue
                port_data['revenue']['total_revenue'] = (
                    port_data['revenue']['csm_released'] +
                    port_data['revenue']['risk_adjustment_released'] +
                    port_data['revenue']['expected_claims_recovered'] +
                    port_data['revenue']['experience_adjustments']
                )
            
            # Calculate overall totals
            total_reconciliation = {
                'lrc': {
                    'opening_balance': sum(p['lrc']['opening_balance'] for p in portfolio_reconciliation.values()),
                    'premiums_received': sum(p['lrc']['premiums_received'] for p in portfolio_reconciliation.values()),
                    'acquisition_cash_flows': sum(p['lrc']['acquisition_cash_flows'] for p in portfolio_reconciliation.values()),
                    'insurance_service_expenses': sum(p['lrc']['insurance_service_expenses'] for p in portfolio_reconciliation.values()),
                    'insurance_revenue': sum(p['lrc']['insurance_revenue'] for p in portfolio_reconciliation.values()),
                    'insurance_finance_expenses': sum(p['lrc']['insurance_finance_expenses'] for p in portfolio_reconciliation.values()),
                    'closing_balance': sum(p['lrc']['closing_balance'] for p in portfolio_reconciliation.values()),
                },
                'lic': {
                    'opening_balance': sum(p['lic']['opening_balance'] for p in portfolio_reconciliation.values()),
                    'incurred_claims': sum(p['lic']['incurred_claims'] for p in portfolio_reconciliation.values()),
                    'claims_paid': sum(p['lic']['claims_paid'] for p in portfolio_reconciliation.values()),
                    'changes_in_risk_adjustment': sum(p['lic']['changes_in_risk_adjustment'] for p in portfolio_reconciliation.values()),
                    'insurance_finance_income': sum(p['lic']['insurance_finance_income'] for p in portfolio_reconciliation.values()),
                    'closing_balance': sum(p['lic']['closing_balance'] for p in portfolio_reconciliation.values()),
                },
                'csm': {
                    'opening_balance': sum(p['csm']['opening_balance'] for p in portfolio_reconciliation.values()),
                    'new_business': sum(p['csm']['new_business'] for p in portfolio_reconciliation.values()),
                    'changes_in_estimates': sum(p['csm']['changes_in_estimates'] for p in portfolio_reconciliation.values()),
                    'interest_accretion': sum(p['csm']['interest_accretion'] for p in portfolio_reconciliation.values()),
                    'csm_released': sum(p['csm']['csm_released'] for p in portfolio_reconciliation.values()),
                    'closing_balance': sum(p['csm']['closing_balance'] for p in portfolio_reconciliation.values()),
                },
                'revenue': {
                    'csm_released': sum(p['revenue']['csm_released'] for p in portfolio_reconciliation.values()),
                    'risk_adjustment_released': sum(p['revenue']['risk_adjustment_released'] for p in portfolio_reconciliation.values()),
                    'expected_claims_recovered': sum(p['revenue']['expected_claims_recovered'] for p in portfolio_reconciliation.values()),
                    'experience_adjustments': sum(p['revenue']['experience_adjustments'] for p in portfolio_reconciliation.values()),
                    'total_revenue': sum(p['revenue']['total_revenue'] for p in portfolio_reconciliation.values()),
                },
                'loss_component': {
                    'opening_balance': sum(p['loss_component']['opening_balance'] for p in portfolio_reconciliation.values()),
                    'onerous_contracts': sum(p['loss_component']['onerous_contracts'] for p in portfolio_reconciliation.values()),
                    'reversals': sum(p['loss_component']['reversals'] for p in portfolio_reconciliation.values()),
                    'unwinding_discount': sum(p['loss_component']['unwinding_discount'] for p in portfolio_reconciliation.values()),
                    'closing_balance': sum(p['loss_component']['closing_balance'] for p in portfolio_reconciliation.values()),
                },
            }
        else:
            total_reconciliation = None
            portfolio_reconciliation = {}

        # Get filter options
        business_units = BusinessUnit.objects.filter(is_active=True).order_by('name')
        currencies = Currency.objects.all().order_by('code')
        valuation_runs = ValuationRun.objects.filter(status='COMPLETED').order_by('-created_at')[:20]

        # Convert portfolio_reconciliation to a list for easier template access
        # Order by portfolio name to match the portfolios list order
        portfolio_reconciliation_list = []
        portfolio_dict = {p.id: p for p in portfolios}
        for portfolio in portfolios:
            if portfolio.id in portfolio_reconciliation:
                portfolio_reconciliation_list.append({
                    'portfolio': portfolio,
                    'data': portfolio_reconciliation[portfolio.id]
                })
            else:
                # Include portfolios with zero data
                portfolio_reconciliation_list.append({
                    'portfolio': portfolio,
                    'data': {
                        'lrc': {
                            'opening_balance': Decimal('0'),
                            'premiums_received': Decimal('0'),
                            'acquisition_cash_flows': Decimal('0'),
                            'insurance_service_expenses': Decimal('0'),
                            'insurance_revenue': Decimal('0'),
                            'insurance_finance_expenses': Decimal('0'),
                            'closing_balance': Decimal('0'),
                        },
                        'lic': {
                            'opening_balance': Decimal('0'),
                            'incurred_claims': Decimal('0'),
                            'claims_paid': Decimal('0'),
                            'changes_in_risk_adjustment': Decimal('0'),
                            'insurance_finance_income': Decimal('0'),
                            'closing_balance': Decimal('0'),
                        },
                        'csm': {
                            'opening_balance': Decimal('0'),
                            'new_business': Decimal('0'),
                            'changes_in_estimates': Decimal('0'),
                            'interest_accretion': Decimal('0'),
                            'csm_released': Decimal('0'),
                            'closing_balance': Decimal('0'),
                        },
                        'revenue': {
                            'csm_released': Decimal('0'),
                            'risk_adjustment_released': Decimal('0'),
                            'expected_claims_recovered': Decimal('0'),
                            'experience_adjustments': Decimal('0'),
                            'total_revenue': Decimal('0'),
                        },
                        'loss_component': {
                            'opening_balance': Decimal('0'),
                            'onerous_contracts': Decimal('0'),
                            'reversals': Decimal('0'),
                            'unwinding_discount': Decimal('0'),
                            'closing_balance': Decimal('0'),
                        },
                    }
                })

        context.update({
            'reconciliation': total_reconciliation,
            'portfolio_reconciliation': portfolio_reconciliation,  # Keep dict for backward compatibility
            'portfolio_reconciliation_list': portfolio_reconciliation_list,  # New list format
            'portfolios': portfolios,
            'valuation_run': valuation_run,
            'reporting_date': reporting_date_str or reporting_date.isoformat(),
            'business_unit': business_unit,
            'currency': currency,
            'business_units': business_units,
            'currencies': currencies,
            'valuation_runs': valuation_runs,
        })

        return context


class ReconciliationReinsurerView(ReportsBaseView, TemplateView):
    template_name = "pages/core/reports/reconciliation-reinsurer.html"


class TransitionReportsView(ReportsBaseView, TemplateView):
    template_name = "pages/core/reports/transition_reports.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from tenants.models import Tenant
        from datetime import date
        
        # Get transition date from tenant
        transition_date = None
        if hasattr(self.request, 'tenant') and self.request.tenant:
            tenant = self.request.tenant
            if tenant.ifrs17_transition_date:
                transition_date = tenant.ifrs17_transition_date
            else:
                transition_date = date(2023, 1, 1)  # Default
        else:
            try:
                tenant = Tenant.objects.filter(schema_name=self.request.tenant.schema_name).first()
                if tenant and tenant.ifrs17_transition_date:
                    transition_date = tenant.ifrs17_transition_date
                else:
                    transition_date = date(2023, 1, 1)
            except:
                transition_date = date(2023, 1, 1)
        
        context['transition_date'] = transition_date
        
        # Get measurement periods with completed valuation runs
        measurement_periods = MeasurementPeriod.objects.filter(
            valuation_runs__status='COMPLETED'
        ).distinct().order_by('-end_date')
        
        context['measurement_periods'] = measurement_periods
        
        # Get selected measurement period from request
        try:
            selected_period = MeasurementPeriod.objects.order_by('start_date').first()
            context['selected_period'] = selected_period

            # Get valuation runs for the selected period
            # valuation_runs = selected_period.valuation_runs.filter(status='COMPLETED')
            # context['valuation_runs'] = valuation_runs

            # Calculate transition metrics
            transition_data = self._calculate_transition_impact()
            context['transition_data'] = transition_data

        except MeasurementPeriod.DoesNotExist:
            pass

        
        return context

    def _calculate_transition_impact(self):
        """Calculate equity impact details using balance_by_date method to show IFRS 4 balances before transition date"""
        from valuations.models import ChartOfAccounts
        from datetime import date, timedelta
        from tenants.models import Tenant

        # Get transition date from tenant, default to Jan 1, 2023 if not set
        transition_date = None
        if hasattr(self.request, 'tenant') and self.request.tenant:
            tenant = self.request.tenant
            if tenant.ifrs17_transition_date:
                transition_date = tenant.ifrs17_transition_date
            else:
                # Default to Jan 1, 2023 if not set
                transition_date = date(2023, 1, 1)
        else:
            # Fallback: try to get tenant from request
            try:
                tenant = Tenant.objects.filter(schema_name=self.request.tenant.schema_name).first()
                if tenant and tenant.ifrs17_transition_date:
                    transition_date = tenant.ifrs17_transition_date
                else:
                    transition_date = date(2023, 1, 1)
            except:
                transition_date = date(2023, 1, 1)

        # Get actual IFRS 4 equity balance from chart of accounts (sum of all equity accounts)
        accounts = ChartOfAccounts.objects.filter(
            # account_type='EQUITY',
            # is_active=True
        ).exclude(account_type='SUSPENSE')

        # Calculate total equity balance for IFRS 4 with per-account breakdown
        # Use balance_by_date to get balances as of day before transition (before IFRS 17 transition)
        ifrs4_cutoff_date = transition_date - timedelta(days=1)
        ifrs17_cutoff_date = transition_date
        total_ifrs4_balance = Decimal('0.00')
        total_adjustments = Decimal('0.00')
        total_ifrs17_balance = Decimal('0.00')
        account_breakdown = []

        # Calculate balances for each equity account as of the cutoff date
        for account in accounts:
            # Use the new balance_by_date method to get balance as of Dec 31, 2022
            ifrs4_balance = account.balance_by_date(ifrs4_cutoff_date)
            total_ifrs4_balance += ifrs4_balance

            total_ifrs17_balance += ifrs4_balance
            adjustment = account.adjustments_balance_by_date(ifrs17_cutoff_date, ifrs17_cutoff_date)
            ifrs17_balance = adjustment + ifrs4_balance

            # Store account-level details
            account_breakdown.append({
                'id': account.id,
                'account_code': account.account_code,
                'account_name': account.account_name,
                'account_type': account.account_type,
                'ifrs4_balance': ifrs4_balance,
                'ifrs17_balance': ifrs17_balance,  # Initially same as IFRS 4, will be adjusted below
                'adjustment': adjustment,  # Will be calculated based on allocation
                'percent_of_total': (adjustment / ifrs4_balance * 100) if ifrs4_balance != 0 else Decimal('0.00'),
                # 'ledger_entries_count': 0  # Not tracking individual entries in this approach
            })

            total_adjustments += adjustment
            total_ifrs4_balance += ifrs4_balance
            total_ifrs17_balance += ifrs17_balance
        # Sort accounts by absolute adjustment amount (largest impacts first)
        account_breakdown.sort(key=lambda x: abs(x['adjustment']), reverse=True)

        # Calculate summary statistics
        positive_adjustments = sum(acc['adjustment'] for acc in account_breakdown if acc['adjustment'] > 0)
        negative_adjustments = sum(acc['adjustment'] for acc in account_breakdown if acc['adjustment'] < 0)

        equity_impact = []
        equity_adjustment_total = Decimal('0.00')
        equity_ifrs4_total = Decimal('0.00')
        equity_ifrs17_total = Decimal('0.00')
        for account in account_breakdown:
            if account['account_type'] in ["EQUITY","RETAINED_EARNINGS", "SHARE_CAPITAL"]:
                # if account['account_type'] == 'RETAINED_EARNINGS':
                #     account['adjustment'] = total_adjustments
                #     account['ifrs17_balance'] = total_adjustments + account['ifrs4_balance']
                equity_ifrs4_total += account['ifrs4_balance']
                equity_ifrs17_total += account['ifrs17_balance']
                equity_adjustment_total += account['adjustment']
                equity_impact.append(account)

        liability_impact = []
        liability_adjustment_total = Decimal('0.00')
        liability_ifrs4_total = Decimal('0.00')
        liability_ifrs17_total = Decimal('0.00')
        for account in account_breakdown:
            if account['account_type'] in ["OTHER_CURRENT_LIABILITY","LIABILITY", "OTHER_CURRENT_LIABILITY"]:
                if account['account_type'] == 'RETAINED_EARNINGS':
                    account['adjustment'] = total_adjustments
                    account['ifrs17_balance'] = total_adjustments + account['ifrs4_balance']
                liability_ifrs4_total += account['ifrs4_balance']
                liability_ifrs17_total += account['ifrs17_balance']
                liability_adjustment_total += account['adjustment']
                liability_impact.append(account)

        return {
            'transition_date': transition_date,
            'ifrs4_cutoff_date': ifrs4_cutoff_date,
            'ifrs17_cutoff_date': ifrs17_cutoff_date,
            'account_breakdown': account_breakdown,
            'total_ifrs17_balance': total_ifrs17_balance,
            'total_ifrs4_balance': total_ifrs4_balance,
            'total_adjustments': total_adjustments,

            'liability_impact': liability_impact,
            'liability_ifrs17_total': liability_ifrs17_total,
            'liability_ifrs4_total': liability_ifrs4_total,
            'liability_adjustment_total': liability_adjustment_total,


            'equity_impact': equity_impact,
            'equity_adjustment_total': equity_adjustment_total,
            'equity_ifrs4_total': equity_ifrs4_total,
            'equity_ifrs17_total': equity_ifrs17_total,
            'summary': {
                'total_accounts': len(account_breakdown),

                'accounts_with_positive_impact': len([acc for acc in account_breakdown if acc['adjustment'] > 0]),
                'accounts_with_negative_impact': len([acc for acc in account_breakdown if acc['adjustment'] < 0]),
                'accounts_with_no_impact': len([acc for acc in account_breakdown if acc['adjustment'] == 0]),
                'largest_positive_impact': max((acc for acc in account_breakdown if acc['adjustment'] > 0),
                                               key=lambda x: x['adjustment'], default=None),
                'largest_negative_impact': min((acc for acc in account_breakdown if acc['adjustment'] < 0),
                                               key=lambda x: x['adjustment'], default=None),
                'total_positive_adjustments': positive_adjustments,
                'total_negative_adjustments': negative_adjustments
            }
        }


class TransitionReportsReinsurerView(ReportsBaseView, TemplateView):
    template_name = "pages/core/reports/transition-reports-reinsurer.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['measurement_periods'] = MeasurementPeriod.objects.all().order_by('-end_date')
        return context


def export_transition_reports_pdf(request):
    """Generate a styled PDF of the transition report with tenant logo."""
    from io import BytesIO
    from django.http import HttpResponse
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer, Image
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.utils import ImageReader

    # Get transition data (reuse same calculation as HTML view)
    transition_view = TransitionReportsView()
    transition_view.request = request
    
    # Get transition date from tenant
    transition_date = None
    if hasattr(request, 'tenant') and request.tenant:
        tenant = request.tenant
        if tenant.ifrs17_transition_date:
            transition_date = tenant.ifrs17_transition_date
        else:
            transition_date = date(2023, 1, 1)
    else:
        try:
            tenant = Tenant.objects.filter(schema_name=request.tenant.schema_name).first()
            if tenant and tenant.ifrs17_transition_date:
                transition_date = tenant.ifrs17_transition_date
            else:
                transition_date = date(2023, 1, 1)
        except:
            transition_date = date(2023, 1, 1)
    
    transition_data = transition_view._calculate_transition_impact()

    # Buffer for PDF
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=30,
        leftMargin=30,
        topMargin=36,
        bottomMargin=36,
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='HeaderTitle', fontName='Helvetica-Bold', fontSize=16, textColor=colors.HexColor('#111827'), alignment=2))
    styles.add(ParagraphStyle(name='SectionTitle', fontName='Helvetica-Bold', fontSize=12, textColor=colors.HexColor('#111827'), spaceBefore=12, spaceAfter=6))
    styles.add(ParagraphStyle(name='Small', fontName='Helvetica', fontSize=9, textColor=colors.HexColor('#374151')))

    elements = []

    # Header with logo and title
    logo_img = None
    tenant = getattr(request, 'tenant', None)
    try:
        if tenant and tenant.logo and hasattr(tenant.logo, 'path') and tenant.logo.path:
            image_reader = ImageReader(tenant.logo.path)
            orig_w, orig_h = image_reader.getSize()
            target_h = 48  # points, to match Excel header height
            target_w = orig_w * (target_h / orig_h)
            logo_img = Image(tenant.logo.path, width=target_w, height=target_h)
    except Exception:
        logo_img = None

    transition_date_str = transition_date.strftime('%B %d, %Y') if transition_date else 'January 1, 2023'
    header_title = Paragraph(f'IFRS 4 to IFRS 17 Transition Report (Transition Date: {transition_date_str})', styles['HeaderTitle'])

    if logo_img:
        header_table = Table([[logo_img, header_title]], colWidths=[logo_img.drawWidth + 8, doc.width - (logo_img.drawWidth + 8)])
    else:
        header_table = Table([[Paragraph(' ', styles['Small']), header_title]], colWidths=[80, doc.width - 80])

    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
    ]))

    elements.append(header_table)
    elements.append(Spacer(1, 12))

    # Summary Section
    elements.append(Paragraph('Summary', styles['SectionTitle']))
    summary_rows = [
        ['Metric', 'Amount'],
        ['Total IFRS 4 Balance', _format_currency(getattr(transition_data, 'total_ifrs4_balance', 0))],
        ['Total Adjustments', _format_currency(getattr(transition_data, 'total_adjustments', 0))],
        ['Total IFRS 17 Balance', _format_currency(getattr(transition_data, 'total_ifrs17_balance', 0))],
    ]
    summary_table = Table(summary_rows, colWidths=[doc.width * 0.5, doc.width * 0.5])
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F3F4F6')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#111827')),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('ALIGN', (1, 1), (1, -1), 'RIGHT'),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#E5E7EB')),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
        ('TOPPADDING', (0, 0), (-1, 0), 6),
    ]))
    elements.append(summary_table)

    # Liability Impact Section
    elements.append(Spacer(1, 12))
    elements.append(Paragraph('Liability Transition (IFRS 4 → IFRS 17)', styles['SectionTitle']))
    liability_rows = [['Code', 'Account Name', 'IFRS 4', 'Adjustment', 'IFRS 17']]
    liability = getattr(transition_data, 'liability_impact', []) or []
    for a in liability:
        liability_rows.append([
            getattr(a, 'account_code', ''),
            str(getattr(a, 'account_name', '')).upper(),
            _format_currency(getattr(a, 'ifrs4_balance', 0)),
            _format_currency(getattr(a, 'adjustment', 0)),
            _format_currency(getattr(a, 'ifrs17_balance', 0)),
        ])
    # Totals row
    liability_rows.append([
        'Total', '',
        _format_currency(getattr(transition_data, 'liability_ifrs4_total', 0)),
        _format_currency(getattr(transition_data, 'liability_adjustment_total', 0)),
        _format_currency(getattr(transition_data, 'liability_ifrs17_total', 0)),
    ])
    li_table = Table(liability_rows, repeatRows=1, colWidths=[60, doc.width * 0.4, doc.width * 0.2, doc.width * 0.2, doc.width * 0.2])
    li_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4F46E5')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('ALIGN', (2, 1), (-1, -2), 'RIGHT'),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#E5E7EB')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E5E7EB')),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
    ]))
    elements.append(li_table)

    # Equity Impact Section
    elements.append(Spacer(1, 12))
    elements.append(Paragraph('Equity Impact (IFRS 4 → IFRS 17)', styles['SectionTitle']))
    equity_rows = [['Code', 'Account Name', 'IFRS 4', 'Adjustment', 'IFRS 17']]
    equity = getattr(transition_data, 'equity_impact', []) or []
    for a in equity:
        equity_rows.append([
            getattr(a, 'account_code', ''),
            str(getattr(a, 'account_name', '')).upper(),
            _format_currency(getattr(a, 'ifrs4_balance', 0)),
            _format_currency(getattr(a, 'adjustment', 0)),
            _format_currency(getattr(a, 'ifrs17_balance', 0)),
        ])
    equity_rows.append([
        'Total', '',
        _format_currency(getattr(transition_data, 'equity_ifrs4_total', 0)),
        _format_currency(getattr(transition_data, 'equity_adjustment_total', 0)),
        _format_currency(getattr(transition_data, 'equity_ifrs17_total', 0)),
    ])
    eq_table = Table(equity_rows, repeatRows=1, colWidths=[60, doc.width * 0.4, doc.width * 0.2, doc.width * 0.2, doc.width * 0.2])
    eq_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4F46E5')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('ALIGN', (2, 1), (-1, -2), 'RIGHT'),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#E5E7EB')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E5E7EB')),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
    ]))
    elements.append(eq_table)

    # All Accounts Section (optional, useful for audit)
    account_breakdown = getattr(transition_data, 'account_breakdown', []) or []
    if account_breakdown:
        elements.append(Spacer(1, 12))
        elements.append(Paragraph('All Accounts', styles['SectionTitle']))
        all_rows = [['Code', 'Account Name', 'Type', 'IFRS 4', 'Adjustment', 'IFRS 17']]
        for a in account_breakdown:
            all_rows.append([
                getattr(a, 'account_code', ''),
                str(getattr(a, 'account_name', '')).upper(),
                getattr(a, 'account_type', ''),
                _format_currency(getattr(a, 'ifrs4_balance', 0)),
                _format_currency(getattr(a, 'adjustment', 0)),
                _format_currency(getattr(a, 'ifrs17_balance', 0)),
            ])
        all_table = Table(all_rows, repeatRows=1, colWidths=[60, doc.width * 0.38, 60, doc.width * 0.16, doc.width * 0.16, doc.width * 0.16])
        all_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#4F46E5')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('ALIGN', (3, 1), (-1, -1), 'RIGHT'),
            ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#E5E7EB')),
        ]))
        elements.append(all_table)

    # Build and return PDF
    doc.build(elements)
    pdf = buffer.getvalue()
    buffer.close()

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'inline; filename="transition_report.pdf"'
    response.write(pdf)
    return response


def _format_currency(value):
    try:
        return f"{float(value):,.2f}"
    except Exception:
        return str(value)


def export_transition_reports_excel(request):
    """Export Transition Impact Report to Excel including tenant logo and consistent styling across sheets."""
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side, NamedStyle
    from io import BytesIO
    from tenants.models import Tenant
    from datetime import date

    # Reuse existing transition calculation with request context
    transition_view = TransitionReportsView()
    transition_view.request = request
    
    # Get transition date from tenant
    transition_date = None
    if hasattr(request, 'tenant') and request.tenant:
        tenant = request.tenant
        if tenant.ifrs17_transition_date:
            transition_date = tenant.ifrs17_transition_date
        else:
            transition_date = date(2023, 1, 1)
    else:
        try:
            tenant = Tenant.objects.filter(schema_name=request.tenant.schema_name).first()
            if tenant and tenant.ifrs17_transition_date:
                transition_date = tenant.ifrs17_transition_date
            else:
                transition_date = date(2023, 1, 1)
        except:
            transition_date = date(2023, 1, 1)
    
    transition_data = transition_view._calculate_transition_impact()

    wb = Workbook()

    # Register common styles once per workbook
    header_style = NamedStyle(name="TransitionHeader")
    header_style.font = Font(bold=True, color="FFFFFF")
    header_style.fill = PatternFill("solid", fgColor="4F46E5")  # indigo-600
    header_style.alignment = Alignment(horizontal="center", vertical="center")
    header_style.border = Border(
        left=Side(style="thin", color="4F46E5"),
        right=Side(style="thin", color="4F46E5"),
        top=Side(style="thin", color="4F46E5"),
        bottom=Side(style="thin", color="4F46E5"),
    )

    currency_style = NamedStyle(name="Currency")
    currency_style.font = Font(bold=False)
    currency_style.number_format = "#,##0.00"
    currency_style.alignment = Alignment(horizontal="right")

    total_label_style = NamedStyle(name="TotalLabel")
    total_label_style.font = Font(bold=True, color="111827")  # gray-900
    total_label_style.fill = PatternFill("solid", fgColor="E5E7EB")  # gray-200
    total_label_style.alignment = Alignment(horizontal="left")
    total_label_style.border = Border(
        left=Side(style="thin", color="D1D5DB"),
        right=Side(style="thin", color="D1D5DB"),
        top=Side(style="thin", color="D1D5DB"),
        bottom=Side(style="thin", color="D1D5DB"),
    )

    total_currency_style = NamedStyle(name="TotalCurrency")
    total_currency_style.font = Font(bold=True, color="111827")
    total_currency_style.fill = PatternFill("solid", fgColor="E5E7EB")
    total_currency_style.alignment = Alignment(horizontal="right")
    total_currency_style.number_format = "#,##0.00"
    total_currency_style.border = Border(
        left=Side(style="thin", color="D1D5DB"),
        right=Side(style="thin", color="D1D5DB"),
        top=Side(style="thin", color="D1D5DB"),
        bottom=Side(style="thin", color="D1D5DB"),
    )

    # Avoid duplicate registration if called repeatedly in same process
    try:
        wb.add_named_style(header_style)
    except ValueError:
        pass
    try:
        wb.add_named_style(currency_style)
    except ValueError:
        pass
    try:
        wb.add_named_style(total_label_style)
    except ValueError:
        pass
    try:
        wb.add_named_style(total_currency_style)
    except ValueError:
        pass

    # Helper to apply logo and title consistently to each worksheet
    def apply_logo_and_title(ws, title_text: str):
        ws.sheet_view.zoomScale = 110
        # Height of header row in points (fits logo). Excel points → pixels ≈ * 4/3
        header_row_height_pts = 48
        target_img_height_px = int(header_row_height_pts * 4 / 3)
        ws.row_dimensions[1].height = header_row_height_pts

        ws.column_dimensions['A'].width = 18
        ws.column_dimensions['B'].width = 30
        for col in ['C', 'D', 'E', 'F']:
            ws.column_dimensions[col].width = 18

        # Insert tenant logo fit to row height, preserving aspect ratio
        try:
            tenant = getattr(request, 'tenant', None)
            if tenant and getattr(tenant, 'logo', None) and tenant.logo:
                img = XLImage(tenant.logo.path)
                if img.height:  # preserve aspect ratio if height known
                    scale = target_img_height_px / float(img.height)
                    img.height = target_img_height_px
                    img.width = int(img.width * scale) if img.width else img.width
                else:
                    img.height = target_img_height_px
                ws.add_image(img, 'A1')
        except Exception:
            # Logo embedding failure should not block export
            pass

        # Title row styling
        ws.merge_cells('B1:F1')
        title_cell = ws['B1']
        title_cell.value = title_text
        title_cell.font = Font(size=14, bold=True, color="1F2937")  # gray-800
        title_cell.alignment = Alignment(horizontal="left", vertical="center")

        # Freeze after header
        ws.freeze_panes = 'A3'

    # Summary sheet
    ws_summary = wb.active
    ws_summary.title = "Summary"
    transition_date_str = transition_date.strftime('%B %d, %Y') if transition_date else 'January 1, 2023'
    apply_logo_and_title(ws_summary, f"Transition Impact Reports (IFRS 4 → IFRS 17) - Transition Date: {transition_date_str}")

    # Section headings
    ws_summary.append([""])  # row 2 spacer
    ws_summary.append(["Totals", "", "", "", ""])  # row 3
    ws_summary["A3"].style = header_style
    ws_summary.append(["Total IFRS 4 Balance", float(transition_data['total_ifrs4_balance'])])
    ws_summary.append(["Total Adjustments", float(transition_data['total_adjustments'])])
    ws_summary.append(["Total IFRS 17 Balance", float(transition_data['total_ifrs17_balance'])])

    # Style total rows (labels and values)
    for r in (4, 5, 6):
        ws_summary[f"A{r}"].style = total_label_style
        ws_summary[f"B{r}"].style = total_currency_style

    ws_summary.append([""])  # spacer
    ws_summary.append(["Liability Impact Totals", "", "", "", ""])  # header
    ws_summary["A7"].style = header_style
    ws_summary.append(["IFRS 4", float(transition_data['liability_ifrs4_total'])])
    ws_summary.append(["Adjustments", float(transition_data['liability_adjustment_total'])])
    ws_summary.append(["IFRS 17", float(transition_data['liability_ifrs17_total'])])
    for r in (8, 9, 10):
        ws_summary[f"A{r}"].style = total_label_style
        ws_summary[f"B{r}"].style = total_currency_style

    ws_summary.append([""])  # spacer
    ws_summary.append(["Equity Impact Totals", "", "", "", ""])  # header
    ws_summary["A11"].style = header_style
    ws_summary.append(["IFRS 4", float(transition_data['equity_ifrs4_total'])])
    ws_summary.append(["Adjustments", float(transition_data['equity_adjustment_total'])])
    ws_summary.append(["IFRS 17", float(transition_data['equity_ifrs17_total'])])
    for r in (12, 13, 14):
        ws_summary[f"A{r}"].style = total_label_style
        ws_summary[f"B{r}"].style = total_currency_style

    # Apply currency style to numeric cells in summary
    for row in ws_summary.iter_rows(min_row=4, max_row=15, min_col=2, max_col=2):
        for cell in row:
            cell.style = currency_style

    # Liability Impact sheet
    ws_liability = wb.create_sheet(title="Liability Impact")
    apply_logo_and_title(ws_liability, "Liability Impact")
    ws_liability.append(["Account Code", "Account Name", "IFRS 4", "Adjustment", "IFRS 17"]) 
    for cell in ws_liability[ws_liability.max_row]:
        cell.style = header_style
    for acc in transition_data['liability_impact']:
        ws_liability.append([
            acc['account_code'],
            acc['account_name'],
            float(acc['ifrs4_balance']),
            float(acc['adjustment']),
            float(acc['ifrs17_balance']),
        ])
    # Apply currency style to numeric columns
    for row in ws_liability.iter_rows(min_row=3, min_col=3, max_col=5):
        for cell in row:
            cell.style = currency_style

    # Totals row with bold font
    ws_liability.append(["Totals", "", float(transition_data['liability_ifrs4_total']),
                         float(transition_data['liability_adjustment_total']),
                         float(transition_data['liability_ifrs17_total'])])
    # Style totals row
    last_row = ws_liability.max_row
    ws_liability[f"A{last_row}"].style = total_label_style
    ws_liability[f"C{last_row}"].style = total_currency_style
    ws_liability[f"D{last_row}"].style = total_currency_style
    ws_liability[f"E{last_row}"].style = total_currency_style

    # Equity Impact sheet
    ws_equity = wb.create_sheet(title="Equity Impact")
    apply_logo_and_title(ws_equity, "Equity Impact")
    ws_equity.append(["Account Code", "Account Name", "IFRS 4", "Adjustment", "IFRS 17"]) 
    for cell in ws_equity[ws_equity.max_row]:
        cell.style = header_style
    for acc in transition_data['equity_impact']:
        ws_equity.append([
            acc['account_code'],
            acc['account_name'],
            float(acc['ifrs4_balance']),
            float(acc['adjustment']),
            float(acc['ifrs17_balance']),
        ])
    # Add and style totals row for equity
    ws_equity.append(["Totals", "", float(transition_data['equity_ifrs4_total']),
                      float(transition_data['equity_adjustment_total']),
                      float(transition_data['equity_ifrs17_total'])])
    last_row = ws_equity.max_row
    ws_equity[f"A{last_row}"].style = total_label_style
    for col in ('C', 'D', 'E'):
        ws_equity[f"{col}{last_row}"].style = total_currency_style
    for row in ws_equity.iter_rows(min_row=3, min_col=3, max_col=5):
        for cell in row:
            cell.style = currency_style

    # All Accounts sheet
    ws_all = wb.create_sheet(title="All Accounts")
    apply_logo_and_title(ws_all, "All Accounts")
    ws_all.append(["Account Code", "Account Name", "Type", "IFRS 4", "Adjustment", "IFRS 17"]) 
    for cell in ws_all[ws_all.max_row]:
        cell.style = header_style
    for acc in transition_data['account_breakdown']:
        ws_all.append([
            acc['account_code'],
            acc['account_name'],
            acc['account_type'],
            float(acc['ifrs4_balance']),
            float(acc['adjustment']),
            float(acc['ifrs17_balance']),
        ])
    for row in ws_all.iter_rows(min_row=3, min_col=4, max_col=6):
        for cell in row:
            cell.style = currency_style

    # Prepare response
    output = BytesIO()
    wb.save(output)
    output.seek(0)

    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="transition_reports.xlsx"'
    return response


def execute_ifrs17_transition(request):
    """
    Execute IFRS 17 transition using tenant's transition date
    """
    from reports.transition_service import IFRS17TransitionService
    from tenants.models import Tenant
    from datetime import date
    
    # Get transition date from tenant, default to Jan 1, 2023 if not set
    transition_date = None
    if hasattr(request, 'tenant') and request.tenant:
        tenant = request.tenant
        if tenant.ifrs17_transition_date:
            transition_date = tenant.ifrs17_transition_date
        else:
            # Default to Jan 1, 2023 if not set
            transition_date = date(2023, 1, 1)
    else:
        # Fallback: try to get tenant from request
        try:
            tenant = Tenant.objects.filter(schema_name=request.tenant.schema_name).first()
            if tenant and tenant.ifrs17_transition_date:
                transition_date = tenant.ifrs17_transition_date
            else:
                transition_date = date(2023, 1, 1)
        except:
            transition_date = date(2023, 1, 1)
    
    readiness = IFRS17TransitionService.validate_transition_readiness(transition_date)

    if readiness['is_ready']:
        paa_config = PAAConfiguration.objects.first()
        results = IFRS17TransitionService.execute_transition(
            transition_date=transition_date,
            config_instance=paa_config,
            created_by=request.user  # If in Django view context
        )

        # Generate report
        if results['success']:
            # The signals will now handle journal entry creation
             messages.success(request,"IFRS17 transition prepared successfully. Journal entries will be created by signals.")
        else:
            messages.error(request, f"Transition failed: {results['error']}")
    else:
        messages.warning(request,f"System not ready for transition: {readiness['issues']}")

    return redirect('reports:transition_reports')