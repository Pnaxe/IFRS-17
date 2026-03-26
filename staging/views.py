"""
Staging Views - Class-Based Views for IFRS 17 Data Management
"""

from django.shortcuts import get_object_or_404, redirect, render
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from io import BytesIO
from django.views.generic import (
    TemplateView, DetailView, CreateView, UpdateView, 
    ListView, FormView, View
)
from django.urls import reverse_lazy, reverse
from django.db.models import Sum, Q
from django.utils import timezone
from urllib.parse import urlencode
import json
import csv
import tempfile
import io
import os
import tablib
import logging
import threading
from datetime import datetime

logger = logging.getLogger(__name__)

from .models import (
    LineOfBusiness,
    ValuationPeriod,
    IFRS4Balances,
    FinancialRatios,
    Cohort,
    LiabilityForIncurredClaims,
    IFRS17CalculationConfig,
    LiabilityForRemainingCoverage,
    IFRS17IncomeStatement,
    StagingImportSession,
    Currency,
    ExchangeRate,
    RawDataImport,
    RawContract,
    RawClaim,
    RawPremium,
    BalanceCalculationResult
)
from tenants.models import Tenant
from django_tenants.utils import tenant_context
from .services import (
    IFRS17CalculationService,
    DataImportService,
    ReportingService,
    ValidationService,
    RawDataImportService,
    RawDataAggregationService
)
from .forms import LineOfBusinessForm, ValuationPeriodForm, IFRS4BalancesForm, IFRS17CalculationConfigForm, CurrencyForm, ExchangeRateForm, RawDataUploadForm
from .resources import (
    LineOfBusinessResource,
    ValuationPeriodResource,
    IFRS4BalancesResource,
    FinancialRatiosResource,
    CohortResource,
    LiabilityForIncurredClaimsResource,
    LiabilityForRemainingCoverageResource,
    IFRS17IncomeStatementResource,
    CurrencyResource,
    ExchangeRateResource
)


# ============================================================================
# DASHBOARD VIEWS
# ============================================================================

class IndexView(View):
    """Redirect to dashboard"""
    def get(self, request, *args, **kwargs):
        return redirect('staging:dashboard')


class FilterSessionMixin:
    """Mixin to handle filter state in session"""
    
    def get_session_key(self):
        """Get the session key for storing filters for this view"""
        # Use the view class name as the session key
        return f'filters_{self.__class__.__name__}'
    
    def get_filters_from_request(self):
        """Extract filter parameters from request (GET or POST)"""
        filters = {}
        # Get all filter parameters from request
        for key, value in self.request.GET.items():
            if value:  # Only include non-empty values
                filters[key] = value
        return filters
    
    def save_filters_to_session(self, filters):
        """Save filter parameters to session"""
        session_key = self.get_session_key()
        if filters:
            self.request.session[session_key] = filters
        elif session_key in self.request.session:
            # Clear if filters are empty
            del self.request.session[session_key]
        self.request.session.modified = True
    
    def get_filters_from_session(self):
        """Get filter parameters from session"""
        session_key = self.get_session_key()
        return self.request.session.get(session_key, {})
    
    def clear_filters_from_session(self):
        """Clear filter parameters from session"""
        session_key = self.get_session_key()
        if session_key in self.request.session:
            del self.request.session[session_key]
            self.request.session.modified = True
    
    def merge_request_and_session_filters(self):
        """Merge request filters with session filters, request takes precedence"""
        request_filters = self.get_filters_from_request()
        session_filters = self.get_filters_from_session()
        
        # If request has filters, use them and update session
        if request_filters:
            # Check if this is a clear action (no filters in request)
            if 'clear' in self.request.GET or not any(request_filters.values()):
                self.clear_filters_from_session()
                return {}
            else:
                # Save request filters to session
                self.save_filters_to_session(request_filters)
                return request_filters
        else:
            # No filters in request, use session filters if available
            if session_filters:
                return session_filters
            return {}
    
    def get_redirect_url_with_filters(self, base_url):
        """Get redirect URL with session filters appended"""
        # Map template URLs to list view session keys
        url_to_session_key = {
            'staging:valuation_periods': 'filters_ValuationPeriodListView',
            'staging:ifrs4_balances': 'filters_IFRS4BalanceListView',
            'staging:lines_of_business': 'filters_LineOfBusinessListView',
            'staging:currencies': 'filters_CurrencyListView',
            'staging:exchange_rates': 'filters_ExchangeRateListView',
            'staging:raw_data_import': 'filters_RawDataListView',
            'staging:raw_claims': 'filters_RawClaimsListView',
            'staging:raw_data_imports': 'filters_RawDataImportListView',
        }
        
        # Find matching session key
        session_key = None
        for url_pattern, key in url_to_session_key.items():
            if url_pattern in str(base_url):
                session_key = key
                break
        
        if session_key:
            # Get filters from session using the list view's session key
            filters = self.request.session.get(session_key, {})
            if filters:
                query_string = urlencode(filters)
                return f"{base_url}?{query_string}"
        
        return base_url


class DashboardView(LoginRequiredMixin, TemplateView):
    """Main Staging dashboard"""
    template_name = 'pages/core/staging/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Get latest valuation period
        latest_period = ValuationPeriod.objects.first()

        context.update({
            'latest_period': latest_period,
            'periods': ValuationPeriod.objects.all()[:5],
            'lob_count': LineOfBusiness.objects.filter(is_active=True).count(),
        })

        if latest_period:
            # Get summary statistics
            lic_summary = LiabilityForIncurredClaims.objects.filter(
                valuation_period=latest_period
            ).aggregate(
                total_gross=Sum('gross_lic_total'),
                total_net=Sum('net_lic_total')
            )

            lrc_summary = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=latest_period
            ).aggregate(
                total_gross=Sum('gross_lrc_total'),
                total_net=Sum('net_lrc_total')
            )

            income_summary = IFRS17IncomeStatement.objects.filter(
                valuation_period=latest_period
            ).aggregate(
                total_revenue=Sum('insurance_revenue'),
                total_result=Sum('insurance_service_result')
            )

            context.update({
                'lic_summary': lic_summary,
                'lrc_summary': lrc_summary,
                'income_summary': income_summary
            })

        return context


# ============================================================================
# VALUATION PERIOD VIEWS
# ============================================================================

class ValuationPeriodTemplateView(LoginRequiredMixin, TemplateView):
    """Main template view for Valuation Periods"""
    template_name = 'pages/core/staging/valuation_periods.html'


class ValuationPeriodListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List all valuation periods with search and filtering using django-filter"""
    model = ValuationPeriod
    template_name = 'pages/core/staging/partials/valuation_periods_list.html'
    context_object_name = 'periods'
    paginate_by = 50
    ordering = ['-year', '-quarter', '-month']

    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        from .filters import ValuationPeriodFilter
        
        queryset = ValuationPeriod.objects.all()
        
        # Get filters from request (which may include session filters)
        filter_params = dict(self.request.GET.items())
        filter_set = ValuationPeriodFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('-year', '-quarter', '-month')
        
        return filtered_queryset

    def get_context_data(self, **kwargs):
        from .filters import ValuationPeriodFilter
        
        context = super().get_context_data(**kwargs)
        context['title'] = 'Valuation Periods'
        
        # Add filter form to context with current filter values
        queryset = ValuationPeriod.objects.all()
        filter_params = dict(self.request.GET.items())
        context['filter'] = ValuationPeriodFilter(filter_params, queryset=queryset)
        
        return context


class ValuationPeriodDetailView(LoginRequiredMixin, DetailView):
    """Detail view for a specific valuation period"""
    model = ValuationPeriod
    template_name = 'pages/core/staging/valuation_period_detail.html'
    context_object_name = 'period'
    pk_url_kwarg = 'pk'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        period = self.object

        # Get all related data
        ifrs4_balances = IFRS4Balances.objects.filter(
            valuation_period=period
        ).select_related('line_of_business', 'currency')

        financial_ratios = FinancialRatios.objects.filter(
            ifrs4_balance__valuation_period=period
        ).select_related('ifrs4_balance__line_of_business', 'ifrs4_balance__currency')

        # Calculate consolidated financial ratios and ratios per currency
        consolidated_ratios = None
        ratios_per_currency = []
        from decimal import Decimal
        from staging.models import Currency, ExchangeRate, IFRS17CalculationConfig
        from collections import defaultdict
        
        # Get configuration for thresholds
        config = IFRS17CalculationConfig.get_active_config()
        
        # Group balances by currency
        balances_by_currency = defaultdict(lambda: {
            'currency': None,
            'gross_written_premium': Decimal('0'),
            'net_written_premium': Decimal('0'),
            'claims_incurred': Decimal('0'),
            'reinsurance_recoveries': Decimal('0'),
            'commission_paid': Decimal('0'),
            'commission_income': Decimal('0'),
            'attributable_expenses': Decimal('0'),
        })
        
        for balance in ifrs4_balances:
            currency = balance.currency
            if currency:
                currency_code = currency.code
            else:
                currency_code = 'UNKNOWN'
            
            balances_by_currency[currency_code]['currency'] = currency
            balances_by_currency[currency_code]['gross_written_premium'] += balance.gross_written_premium
            balances_by_currency[currency_code]['net_written_premium'] += balance.net_written_premium
            balances_by_currency[currency_code]['claims_incurred'] += balance.claims_incurred
            balances_by_currency[currency_code]['reinsurance_recoveries'] += balance.reinsurance_recoveries
            balances_by_currency[currency_code]['commission_paid'] += balance.commission_paid
            balances_by_currency[currency_code]['commission_income'] += balance.commission_income
            balances_by_currency[currency_code]['attributable_expenses'] += balance.attributable_expenses
        
        # Calculate ratios per currency
        for currency_code, amounts in balances_by_currency.items():
            nwp = amounts['net_written_premium']
            gwp = amounts['gross_written_premium']
            
            if nwp > 0:
                # Calculate ratios
                # Loss ratio includes reinsurance recoveries: (Claims Incurred - Reinsurance Recoveries) / NWP
                net_claims_incurred = amounts['claims_incurred'] - amounts.get('reinsurance_recoveries', Decimal('0'))
                loss_ratio = (net_claims_incurred / nwp * 100) if nwp > 0 else Decimal('0')
                net_comm = amounts['commission_paid'] - amounts['commission_income']
                commission_ratio = (net_comm / nwp * 100) if nwp > 0 else Decimal('0')
                expense_ratio = (amounts['attributable_expenses'] / gwp * 100) if gwp > 0 else Decimal('0')
                combined_ratio = loss_ratio + commission_ratio + expense_ratio
                
                # Determine profitability
                if config:
                    profitable_threshold = config.profitable_threshold
                    marginal_threshold = config.marginal_threshold
                    
                    if combined_ratio < profitable_threshold:
                        profitability = 'P'
                    elif profitable_threshold <= combined_ratio < marginal_threshold:
                        profitability = 'M'
                    else:
                        profitability = 'L'
                else:
                    profitability = 'M'
                
                ratios_per_currency.append({
                    'currency': amounts['currency'],
                    'currency_code': currency_code,
                    'loss_ratio': loss_ratio,
                    'commission_ratio': commission_ratio,
                    'expense_ratio': expense_ratio,
                    'combined_ratio': combined_ratio,
                    'profitability': profitability,
                    'gross_written_premium': gwp,
                    'net_written_premium': nwp,
                })
        
        # Sort by currency code
        ratios_per_currency.sort(key=lambda x: x['currency_code'])
        
        # Get consolidated summary of IFRS4 balances for overall consolidated ratios
        consolidated_summary = IFRS4Balances.get_consolidated_summary(period)
        if consolidated_summary and consolidated_summary.get('consolidated'):
            consolidated = consolidated_summary['consolidated']
            consolidation_currency = consolidated_summary.get('consolidation_currency')
            
            # Calculate ratios from consolidated amounts
            nwp = consolidated.get('net_written_premium', Decimal('0'))
            if nwp > 0:
                consolidated_claims_incurred = Decimal('0')
                consolidated_commission_paid = Decimal('0')
                consolidated_commission_income = Decimal('0')
                consolidated_attributable_expenses = Decimal('0')
                
                # Sum up all balances converted to base currency
                consolidated_reinsurance_recoveries = Decimal('0')
                for balance in ifrs4_balances:
                    if balance.currency and consolidation_currency:
                        if balance.currency == consolidation_currency:
                            rate = Decimal('1')
                        else:
                            exchange_rate_obj = ExchangeRate.get_rate(
                                period,
                                balance.currency,
                                consolidation_currency,
                                rate_type='PERIOD_END'
                            )
                            rate = exchange_rate_obj.rate if exchange_rate_obj else Decimal('1')
                    else:
                        rate = Decimal('1')
                    
                    consolidated_claims_incurred += balance.claims_incurred * rate
                    consolidated_reinsurance_recoveries += balance.reinsurance_recoveries * rate
                    consolidated_commission_paid += balance.commission_paid * rate
                    consolidated_commission_income += balance.commission_income * rate
                    consolidated_attributable_expenses += balance.attributable_expenses * rate
                
                gwp = consolidated.get('gross_written_premium', Decimal('0'))
                
                # Calculate ratios
                # Loss ratio includes reinsurance recoveries: (Claims Incurred - Reinsurance Recoveries) / NWP
                net_consolidated_claims_incurred = consolidated_claims_incurred - consolidated_reinsurance_recoveries
                loss_ratio = (net_consolidated_claims_incurred / nwp * 100) if nwp > 0 else Decimal('0')
                net_comm = consolidated_commission_paid - consolidated_commission_income
                commission_ratio = (net_comm / nwp * 100) if nwp > 0 else Decimal('0')
                expense_ratio = (consolidated_attributable_expenses / gwp * 100) if gwp > 0 else Decimal('0')
                combined_ratio = loss_ratio + commission_ratio + expense_ratio
                
                # Determine profitability
                if config:
                    profitable_threshold = config.profitable_threshold
                    marginal_threshold = config.marginal_threshold
                    
                    if combined_ratio < profitable_threshold:
                        profitability = 'P'
                    elif profitable_threshold <= combined_ratio < marginal_threshold:
                        profitability = 'M'
                    else:
                        profitability = 'L'
                else:
                    profitability = 'M'
                
                consolidated_ratios = {
                    'loss_ratio': loss_ratio,
                    'commission_ratio': commission_ratio,
                    'expense_ratio': expense_ratio,
                    'combined_ratio': combined_ratio,
                    'profitability': profitability,
                    'currency': consolidation_currency,
                }

        cohorts = Cohort.objects.filter(
            inception_period=period
        ).select_related('line_of_business', 'currency')

        # Get LIC and LRC detailed results grouped by currency
        lic_results = LiabilityForIncurredClaims.objects.filter(
            valuation_period=period
        ).select_related('cohort', 'cohort__line_of_business', 'currency').order_by('currency__code', 'cohort__line_of_business__name')

        lrc_results = LiabilityForRemainingCoverage.objects.filter(
            valuation_period=period
        ).select_related('cohort', 'cohort__line_of_business', 'currency').order_by('currency__code', 'cohort__line_of_business__name')

        # Group LIC results by currency
        from collections import OrderedDict
        from decimal import Decimal
        lic_currency_groups = OrderedDict()
        for lic in lic_results:
            currency_code = lic.currency.code if lic.currency else 'Unknown'
            if currency_code not in lic_currency_groups:
                lic_currency_groups[currency_code] = {
                    'currency': lic.currency,
                    'results': [],
                    'totals': {
                        'gross_ocr': Decimal('0'),
                        'gross_ibnr': Decimal('0'),
                        'gross_lic_total': Decimal('0'),
                        'net_lic_total': Decimal('0'),
                    }
                }
            lic_currency_groups[currency_code]['results'].append(lic)
            totals = lic_currency_groups[currency_code]['totals']
            totals['gross_ocr'] += lic.gross_ocr or Decimal('0')
            totals['gross_ibnr'] += lic.gross_ibnr or Decimal('0')
            totals['gross_lic_total'] += lic.gross_lic_total or Decimal('0')
            totals['net_lic_total'] += lic.net_lic_total or Decimal('0')

        # Group LRC results by currency
        lrc_currency_groups = OrderedDict()
        for lrc in lrc_results:
            currency_code = lrc.currency.code if lrc.currency else 'Unknown'
            if currency_code not in lrc_currency_groups:
                lrc_currency_groups[currency_code] = {
                    'currency': lrc.currency,
                    'results': [],
                    'totals': {
                        'gross_upr': Decimal('0'),
                        'gross_dac': Decimal('0'),
                        'gross_lrc_total': Decimal('0'),
                        'net_lrc_total': Decimal('0'),
                    }
                }
            lrc_currency_groups[currency_code]['results'].append(lrc)
            totals = lrc_currency_groups[currency_code]['totals']
            totals['gross_upr'] += lrc.gross_upr or Decimal('0')
            totals['gross_dac'] += lrc.gross_dac or Decimal('0')
            totals['gross_lrc_total'] += lrc.gross_lrc_total or Decimal('0')
            totals['net_lrc_total'] += lrc.net_lrc_total or Decimal('0')

        # Get base or presentation currency for conversion
        base_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
        
        # Calculate per-currency converted totals and combined totals (converted to base currency)
        lic_combined_totals = {
            'gross_ocr': Decimal('0'),
            'gross_ibnr': Decimal('0'),
            'gross_lic_total': Decimal('0'),
            'net_lic_total': Decimal('0'),
        }
        lic_per_currency_totals = []
        for currency_code, group in lic_currency_groups.items():
            exchange_rate_obj = None
            if group['currency'] and base_currency:
                if group['currency'] == base_currency:
                    # Same currency, no conversion
                    rate = Decimal('1')
                else:
                    # Get exchange rate
                    exchange_rate_obj = ExchangeRate.get_rate(
                        period,
                        group['currency'],
                        base_currency,
                        rate_type='PERIOD_END'
                    )
                    rate = exchange_rate_obj.rate if exchange_rate_obj else Decimal('1')
            else:
                rate = Decimal('1')
            
            # Calculate converted totals for this currency
            converted_totals = {
                'currency': group['currency'],
                'currency_code': currency_code,
                'exchange_rate': rate,
                'exchange_rate_obj': exchange_rate_obj,
                'gross_ocr': group['totals']['gross_ocr'] * rate,
                'gross_ibnr': group['totals']['gross_ibnr'] * rate,
                'gross_lic_total': group['totals']['gross_lic_total'] * rate,
                'net_lic_total': group['totals']['net_lic_total'] * rate,
            }
            lic_per_currency_totals.append(converted_totals)
            
            # Add to combined totals
            lic_combined_totals['gross_ocr'] += converted_totals['gross_ocr']
            lic_combined_totals['gross_ibnr'] += converted_totals['gross_ibnr']
            lic_combined_totals['gross_lic_total'] += converted_totals['gross_lic_total']
            lic_combined_totals['net_lic_total'] += converted_totals['net_lic_total']
        
        # Calculate per-currency converted totals and combined LRC totals (converted to base currency)
        lrc_combined_totals = {
            'gross_upr': Decimal('0'),
            'gross_dac': Decimal('0'),
            'gross_lrc_total': Decimal('0'),
            'net_lrc_total': Decimal('0'),
        }
        lrc_per_currency_totals = []
        for currency_code, group in lrc_currency_groups.items():
            exchange_rate_obj = None
            if group['currency'] and base_currency:
                if group['currency'] == base_currency:
                    rate = Decimal('1')
                else:
                    exchange_rate_obj = ExchangeRate.get_rate(
                        period,
                        group['currency'],
                        base_currency,
                        rate_type='PERIOD_END'
                    )
                    rate = exchange_rate_obj.rate if exchange_rate_obj else Decimal('1')
            else:
                rate = Decimal('1')
            
            # Calculate converted totals for this currency
            converted_totals = {
                'currency': group['currency'],
                'currency_code': currency_code,
                'exchange_rate': rate,
                'exchange_rate_obj': exchange_rate_obj,
                'gross_upr': group['totals']['gross_upr'] * rate,
                'gross_dac': group['totals']['gross_dac'] * rate,
                'gross_lrc_total': group['totals']['gross_lrc_total'] * rate,
                'net_lrc_total': group['totals']['net_lrc_total'] * rate,
            }
            lrc_per_currency_totals.append(converted_totals)
            
            # Add to combined totals
            lrc_combined_totals['gross_upr'] += converted_totals['gross_upr']
            lrc_combined_totals['gross_dac'] += converted_totals['gross_dac']
            lrc_combined_totals['gross_lrc_total'] += converted_totals['gross_lrc_total']
            lrc_combined_totals['net_lrc_total'] += converted_totals['net_lrc_total']
        
        # Keep original summaries for backward compatibility (raw totals without conversion)
        lic_summary = {
            'total_gross_ocr': sum(g['totals']['gross_ocr'] for g in lic_currency_groups.values()),
            'total_gross_ibnr': sum(g['totals']['gross_ibnr'] for g in lic_currency_groups.values()),
            'total_gross': sum(g['totals']['gross_lic_total'] for g in lic_currency_groups.values()),
            'total_net': sum(g['totals']['net_lic_total'] for g in lic_currency_groups.values()),
        }

        lrc_summary = {
            'total_gross_upr': sum(g['totals']['gross_upr'] for g in lrc_currency_groups.values()),
            'total_gross_dac': sum(g['totals']['gross_dac'] for g in lrc_currency_groups.values()),
            'total_gross': sum(g['totals']['gross_lrc_total'] for g in lrc_currency_groups.values()),
            'total_net': sum(g['totals']['net_lrc_total'] for g in lrc_currency_groups.values()),
        }

        # Get income statement data grouped by currency
        income_statements = IFRS17IncomeStatement.objects.filter(
            valuation_period=period
        ).select_related('cohort', 'cohort__line_of_business', 'currency').order_by('currency__code', 'cohort__line_of_business__name')

        # Group income statements by currency
        income_currency_groups = OrderedDict()
        for income in income_statements:
            currency_code = income.currency.code if income.currency else 'Unknown'
            if currency_code not in income_currency_groups:
                income_currency_groups[currency_code] = {
                    'currency': income.currency,
                    'results': [],
                    'totals': {
                        'insurance_revenue': Decimal('0'),
                        'total_insurance_service_expenses': Decimal('0'),
                        'insurance_service_result': Decimal('0'),
                    }
                }
            income_currency_groups[currency_code]['results'].append(income)
            totals = income_currency_groups[currency_code]['totals']
            totals['insurance_revenue'] += income.insurance_revenue or Decimal('0')
            totals['total_insurance_service_expenses'] += income.total_insurance_service_expenses or Decimal('0')
            totals['insurance_service_result'] += income.insurance_service_result or Decimal('0')

        # Calculate per-currency converted totals and combined income statement totals (converted to base currency)
        income_combined_totals = {
            'insurance_revenue': Decimal('0'),
            'total_insurance_service_expenses': Decimal('0'),
            'insurance_service_result': Decimal('0'),
        }
        income_per_currency_totals = []
        for currency_code, group in income_currency_groups.items():
            exchange_rate_obj = None
            if group['currency'] and base_currency:
                if group['currency'] == base_currency:
                    rate = Decimal('1')
                else:
                    exchange_rate_obj = ExchangeRate.get_rate(
                        period,
                        group['currency'],
                        base_currency,
                        rate_type='PERIOD_END'
                    )
                    rate = exchange_rate_obj.rate if exchange_rate_obj else Decimal('1')
            else:
                rate = Decimal('1')
            
            # Calculate converted totals for this currency
            converted_totals = {
                'currency': group['currency'],
                'currency_code': currency_code,
                'exchange_rate': rate,
                'exchange_rate_obj': exchange_rate_obj,
                'insurance_revenue': group['totals']['insurance_revenue'] * rate,
                'total_insurance_service_expenses': group['totals']['total_insurance_service_expenses'] * rate,
                'insurance_service_result': group['totals']['insurance_service_result'] * rate,
            }
            income_per_currency_totals.append(converted_totals)
            
            # Add to combined totals
            income_combined_totals['insurance_revenue'] += converted_totals['insurance_revenue']
            income_combined_totals['total_insurance_service_expenses'] += converted_totals['total_insurance_service_expenses']
            income_combined_totals['insurance_service_result'] += converted_totals['insurance_service_result']
        
        # Keep original summary for backward compatibility
        income_summary = {
            'total_revenue': sum(g['totals']['insurance_revenue'] for g in income_currency_groups.values()),
            'total_expenses': sum(g['totals']['total_insurance_service_expenses'] for g in income_currency_groups.values()),
            'total_result': sum(g['totals']['insurance_service_result'] for g in income_currency_groups.values()),
        }
        
        # Calculate IFRS4 Balances totals
        ifrs4_totals = ifrs4_balances.aggregate(
            total_gwp=Sum('gross_written_premium'),
            total_reinsurance_premium_ceded=Sum('reinsurance_premium_ceded'),
            total_upr_opening=Sum('unearned_premium_reserve_opening'),
            total_upr_closing=Sum('unearned_premium_reserve'),
            total_dac_opening=Sum('deferred_acquisition_costs_opening'),
            total_dac_closing=Sum('deferred_acquisition_costs'),
            total_ocr_opening=Sum('outstanding_claims_reserve_opening'),
            total_ocr_closing=Sum('outstanding_claims_reserve'),
            total_ibnr_opening=Sum('ibnr_reserve_opening'),
            total_ibnr_closing=Sum('ibnr_reserve'),
            total_claims_paid=Sum('claims_paid'),
            total_commission_paid=Sum('commission_paid'),
            total_commission_income=Sum('commission_income'),
            total_acquisition_expenses=Sum('acquisition_expenses'),
            total_attributable_expenses=Sum('attributable_expenses'),
            total_reinsurance_commission_received=Sum('reinsurance_commission_received'),
            total_reinsurance_recoveries=Sum('reinsurance_recoveries'),
        )
        # Calculate computed totals
        total_net_written_premium = sum(b.net_written_premium for b in ifrs4_balances)
        total_claims_incurred = sum(b.claims_incurred for b in ifrs4_balances)
        total_net_commission = sum(b.net_commission for b in ifrs4_balances)
        ifrs4_totals['total_net_written_premium'] = total_net_written_premium
        ifrs4_totals['total_claims_incurred'] = total_claims_incurred
        ifrs4_totals['total_net_commission'] = total_net_commission

        # Get contracts and claims for this period
        contracts = RawDataAggregationService.get_contracts_for_period(period)
        claims = RawDataAggregationService.get_claims_for_period(period)
        
        # Get balance calculation results
        balance_calculations = BalanceCalculationResult.objects.filter(
            valuation_period=period
        ).select_related('line_of_business', 'currency')

        context.update({
            'ifrs4_balances': ifrs4_balances,
            'ifrs4_totals': ifrs4_totals,
            'financial_ratios': financial_ratios,
            'consolidated_ratios': consolidated_ratios,
            'ratios_per_currency': ratios_per_currency,
            'cohorts': cohorts,
            'lic_summary': lic_summary,
            'lrc_summary': lrc_summary,
            'lic_results': lic_results,
            'lrc_results': lrc_results,
            'lic_currency_groups': lic_currency_groups,
            'lrc_currency_groups': lrc_currency_groups,
            'income_statements': income_statements,
            'income_summary': income_summary,
            'income_currency_groups': income_currency_groups,
            'lic_combined_totals': lic_combined_totals,
            'lrc_combined_totals': lrc_combined_totals,
            'income_combined_totals': income_combined_totals,
            'lic_per_currency_totals': lic_per_currency_totals,
            'lrc_per_currency_totals': lrc_per_currency_totals,
            'income_per_currency_totals': income_per_currency_totals,
            'base_currency': base_currency,
            'period_id': self.object.pk,
            'contracts': contracts,
            'claims': claims,
            'balance_calculations': balance_calculations,
        })

        return context


class ExportValuationPeriodView(LoginRequiredMixin, View):
    """Export all valuation period data to Excel with multiple worksheets"""
    
    def get(self, request, pk):
        period = get_object_or_404(ValuationPeriod, pk=pk)
        
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            from openpyxl.utils import get_column_letter
            
            wb = Workbook()
            
            # Remove default sheet
            if 'Sheet' in wb.sheetnames:
                wb.remove(wb['Sheet'])
            
            # Get tenant company color
            from tenants.models import Tenant
            from django.db import connection
            
            company_color = "#4F46E5"  # Default color
            try:
                if hasattr(request, 'tenant') and request.tenant:
                    tenant = request.tenant
                else:
                    # Try to get tenant from connection
                    schema_name = getattr(connection, 'schema_name', None)
                    if schema_name and schema_name != 'public':
                        tenant = Tenant.objects.get(schema_name=schema_name)
                    else:
                        tenant = None
                
                if tenant and tenant.company_color:
                    company_color = tenant.company_color.lstrip('#')  # Remove # if present
            except Exception:
                pass  # Use default color if tenant not found
            
            # Helper function to lighten hex color
            def lighten_color(hex_color, factor=0.3):
                """Lighten a hex color by a factor (0-1)"""
                hex_color = hex_color.lstrip('#')
                r = int(hex_color[0:2], 16)
                g = int(hex_color[2:4], 16)
                b = int(hex_color[4:6], 16)
                
                # Lighten by adding white
                r = int(r + (255 - r) * factor)
                g = int(g + (255 - g) * factor)
                b = int(b + (255 - b) * factor)
                
                return f"{r:02X}{g:02X}{b:02X}"
            
            # Generate color variations
            main_color = company_color.lstrip('#')
            light_color = lighten_color(main_color, 0.5)  # Light version for currency headers
            lighter_color = lighten_color(main_color, 0.6)  # Lighter version for subtotals
            medium_color = lighten_color(main_color, 0.2)  # Medium version for totals
            
            # Define styles using company colors
            header_fill = PatternFill(start_color=main_color, end_color=main_color, fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF")
            header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            border = Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
            
            # Get all data (same as detail view)
            ifrs4_balances = IFRS4Balances.objects.filter(
                valuation_period=period
            ).select_related('line_of_business', 'currency')
            
            financial_ratios = FinancialRatios.objects.filter(
                ifrs4_balance__valuation_period=period
            ).select_related('ifrs4_balance__line_of_business')
            
            cohorts = Cohort.objects.filter(
                inception_period=period
            ).select_related('line_of_business')
            
            lic_summary = LiabilityForIncurredClaims.objects.filter(
                valuation_period=period
            ).aggregate(
                total_gross_ocr=Sum('gross_ocr'),
                total_gross_ibnr=Sum('gross_ibnr'),
                total_gross=Sum('gross_lic_total'),
                total_net=Sum('net_lic_total')
            )
            
            lrc_summary = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=period
            ).aggregate(
                total_gross_upr=Sum('gross_upr'),
                total_gross_dac=Sum('gross_dac'),
                total_gross=Sum('gross_lrc_total'),
                total_net=Sum('net_lrc_total')
            )
            
            # Calculate IFRS4 totals
            ifrs4_totals = ifrs4_balances.aggregate(
                total_gwp=Sum('gross_written_premium'),
                total_reinsurance_premium_ceded=Sum('reinsurance_premium_ceded'),
                total_upr_opening=Sum('unearned_premium_reserve_opening'),
                total_upr_closing=Sum('unearned_premium_reserve'),
                total_dac_opening=Sum('deferred_acquisition_costs_opening'),
                total_dac_closing=Sum('deferred_acquisition_costs'),
                total_ocr_opening=Sum('outstanding_claims_reserve_opening'),
                total_ocr_closing=Sum('outstanding_claims_reserve'),
                total_ibnr_opening=Sum('ibnr_reserve_opening'),
                total_ibnr_closing=Sum('ibnr_reserve'),
                total_claims_paid=Sum('claims_paid'),
                total_commission_paid=Sum('commission_paid'),
                total_commission_income=Sum('commission_income'),
                total_acquisition_expenses=Sum('acquisition_expenses'),
                total_attributable_expenses=Sum('attributable_expenses'),
                total_reinsurance_commission_received=Sum('reinsurance_commission_received'),
                total_reinsurance_recoveries=Sum('reinsurance_recoveries'),
            )
            # Calculate computed totals
            total_net_written_premium = sum(b.net_written_premium for b in ifrs4_balances)
            total_claims_incurred = sum(b.claims_incurred for b in ifrs4_balances)
            total_net_commission = sum(b.net_commission for b in ifrs4_balances)
            ifrs4_totals['total_net_written_premium'] = total_net_written_premium
            ifrs4_totals['total_claims_incurred'] = total_claims_incurred
            ifrs4_totals['total_net_commission'] = total_net_commission
            
            lic_results = LiabilityForIncurredClaims.objects.filter(
                valuation_period=period
            ).select_related('cohort', 'cohort__line_of_business').order_by('cohort__line_of_business__name')
            
            lrc_results = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=period
            ).select_related('cohort', 'cohort__line_of_business').order_by('cohort__line_of_business__name')
            
            income_statements = IFRS17IncomeStatement.objects.filter(
                valuation_period=period
            ).select_related('cohort', 'cohort__line_of_business').order_by('cohort__line_of_business__name')
            
            income_summary = income_statements.aggregate(
                total_revenue=Sum('insurance_revenue'),
                total_expenses=Sum('total_insurance_service_expenses'),
                total_result=Sum('insurance_service_result')
            )
            
            # Helper function to apply header styling
            def style_header_row(ws, row_num):
                for cell in ws[row_num]:
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = header_alignment
                    cell.border = border
            
            # Helper function to apply borders
            def apply_borders(ws, start_row, end_row, start_col, end_col):
                for row in range(start_row, end_row + 1):
                    for col in range(start_col, end_col + 1):
                        cell = ws.cell(row=row, column=col)
                        cell.border = border
            
            # 1. Overview Sheet
            ws_overview = wb.create_sheet("Overview")
            ws_overview.append(["Valuation Period Overview"])
            ws_overview.merge_cells('A1:B1')
            ws_overview['A1'].font = Font(bold=True, size=14)
            
            overview_data = [
                ["Period Information", ""],
                ["Year", period.year],
                ["Quarter", f"Q{period.quarter}"],
                ["Month", period.month if period.month else "N/A"],
                ["Period Start", period.period_start.strftime("%Y-%m-%d")],
                ["Period End", period.period_end.strftime("%Y-%m-%d")],
                ["Year End Period", "Yes" if period.is_year_end else "No"],
                ["Status", period.get_status_display()],
                ["", ""],
                ["Summary Statistics", ""],
                ["Total IFRS4 Balances", len(ifrs4_balances)],
                ["Total Cohorts", len(cohorts)],
                ["Gross LIC Total", float(lic_summary['total_gross'] or 0)],
                ["Net LIC Total", float(lic_summary['total_net'] or 0)],
                ["Gross LRC Total", float(lrc_summary['total_gross'] or 0)],
                ["Net LRC Total", float(lrc_summary['total_net'] or 0)],
                ["Total Revenue", float(income_summary['total_revenue'] or 0)],
                ["Total Expenses", float(income_summary['total_expenses'] or 0)],
                ["Insurance Service Result", float(income_summary['total_result'] or 0)],
            ]
            
            for row_num, (label, value) in enumerate(overview_data, 2):
                ws_overview.cell(row=row_num, column=1, value=label).font = Font(bold=True)
                ws_overview.cell(row=row_num, column=2, value=value)
            
            # 2. IFRS4 Balances Sheet - Grouped by Currency with Exchange Rates
            if ifrs4_balances.exists():
                from collections import defaultdict
                from decimal import Decimal
                from .models import Currency, ExchangeRate
                
                ws_ifrs4 = wb.create_sheet("IFRS4 Balances")
                
                # Get base/presentation currency for consolidation
                base_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
                base_currency_code = base_currency.code if base_currency else "USD"
                
                # Group balances by currency
                balances_by_currency = defaultdict(list)
                for balance in ifrs4_balances.order_by('currency__code', 'line_of_business__code'):
                    currency_code = balance.currency.code if balance.currency else "UNKNOWN"
                    balances_by_currency[currency_code].append(balance)
                
                # Headers with exchange rate column
                headers = ["Line of Business", "Currency", "Exchange Rate", "Gross Written Premium", 
                          "Gross Written Premium (Base)", "Reinsurance Premium Ceded", "Reinsurance Premium Ceded (Base)",
                          "Net Written Premium", "Net Written Premium (Base)",
                          "UPR Opening", "UPR Opening (Base)", "UPR Closing", "UPR Closing (Base)",
                          "DAC Opening", "DAC Opening (Base)", "DAC Closing", "DAC Closing (Base)",
                          "OCR Opening", "OCR Opening (Base)", "OCR Closing", "OCR Closing (Base)",
                          "IBNR Opening", "IBNR Opening (Base)", "IBNR Closing", "IBNR Closing (Base)",
                          "Claims Paid", "Claims Paid (Base)", "Claims Incurred", "Claims Incurred (Base)",
                          "Commission Paid", "Commission Paid (Base)", "Commission Income", "Commission Income (Base)",
                          "Net Commission", "Net Commission (Base)",
                          "Acquisition Expenses", "Acquisition Expenses (Base)",
                          "Attributable Expenses", "Attributable Expenses (Base)",
                          "Reinsurance Commission Received", "Reinsurance Commission Received (Base)",
                          "Reinsurance Recoveries", "Reinsurance Recoveries (Base)"]
                
                ws_ifrs4.append(headers)
                style_header_row(ws_ifrs4, 1)
                
                # Track consolidated totals
                consolidated_totals = defaultdict(lambda: Decimal('0'))
                exchange_rates_used = {}
                
                # Process each currency group
                for currency_code, currency_balances in sorted(balances_by_currency.items()):
                    # Get exchange rate for this currency
                    currency_obj = currency_balances[0].currency if currency_balances else None
                    exchange_rate = Decimal('1.00000000')
                    
                    if currency_obj and base_currency and currency_obj != base_currency:
                        exchange_rate_obj = ExchangeRate.get_rate(
                            period, currency_obj, base_currency, rate_type='PERIOD_END'
                        )
                        if exchange_rate_obj:
                            exchange_rate = exchange_rate_obj.rate
                    
                    exchange_rates_used[currency_code] = float(exchange_rate)
                    
                    # Add currency header row
                    currency_header_fill = PatternFill(start_color=light_color, end_color=light_color, fill_type="solid")
                    currency_header_font = Font(bold=True, size=11)
                    currency_row = [f"Currency: {currency_code}", "", f"{exchange_rate:.8f}"] + [""] * (len(headers) - 3)
                    ws_ifrs4.append(currency_row)
                    for col in range(1, 4):
                        cell = ws_ifrs4.cell(row=ws_ifrs4.max_row, column=col)
                        cell.fill = currency_header_fill
                        cell.font = currency_header_font
                        cell.border = border
                    
                    # Currency subtotals
                    currency_totals = defaultdict(lambda: Decimal('0'))
                    
                    # Add data rows for this currency
                    for balance in currency_balances:
                        # Calculate base currency amounts
                        gwp_base = balance.gross_written_premium * exchange_rate
                        ri_ceded_base = balance.reinsurance_premium_ceded * exchange_rate
                        nwp_base = balance.net_written_premium * exchange_rate
                        upr_opening_base = balance.unearned_premium_reserve_opening * exchange_rate
                        upr_closing_base = balance.unearned_premium_reserve * exchange_rate
                        dac_opening_base = balance.deferred_acquisition_costs_opening * exchange_rate
                        dac_closing_base = balance.deferred_acquisition_costs * exchange_rate
                        ocr_opening_base = balance.outstanding_claims_reserve_opening * exchange_rate
                        ocr_closing_base = balance.outstanding_claims_reserve * exchange_rate
                        ibnr_opening_base = balance.ibnr_reserve_opening * exchange_rate
                        ibnr_closing_base = balance.ibnr_reserve * exchange_rate
                        claims_paid_base = balance.claims_paid * exchange_rate
                        claims_incurred_base = balance.claims_incurred * exchange_rate
                        comm_paid_base = balance.commission_paid * exchange_rate
                        comm_income_base = balance.commission_income * exchange_rate
                        net_comm_base = balance.net_commission * exchange_rate
                        acq_exp_base = balance.acquisition_expenses * exchange_rate
                        attr_exp_base = balance.attributable_expenses * exchange_rate
                        ri_comm_base = balance.reinsurance_commission_received * exchange_rate
                        ri_recovery_base = balance.reinsurance_recoveries * exchange_rate
                        
                        ws_ifrs4.append([
                            balance.line_of_business.name,
                            currency_code,
                            float(exchange_rate),
                            float(balance.gross_written_premium),
                            float(gwp_base),
                            float(balance.reinsurance_premium_ceded),
                            float(ri_ceded_base),
                            float(balance.net_written_premium),
                            float(nwp_base),
                            float(balance.unearned_premium_reserve_opening),
                            float(upr_opening_base),
                            float(balance.unearned_premium_reserve),
                            float(upr_closing_base),
                            float(balance.deferred_acquisition_costs_opening),
                            float(dac_opening_base),
                            float(balance.deferred_acquisition_costs),
                            float(dac_closing_base),
                            float(balance.outstanding_claims_reserve_opening),
                            float(ocr_opening_base),
                            float(balance.outstanding_claims_reserve),
                            float(ocr_closing_base),
                            float(balance.ibnr_reserve_opening),
                            float(ibnr_opening_base),
                            float(balance.ibnr_reserve),
                            float(ibnr_closing_base),
                            float(balance.claims_paid),
                            float(claims_paid_base),
                            float(balance.claims_incurred),
                            float(claims_incurred_base),
                            float(balance.commission_paid),
                            float(comm_paid_base),
                            float(balance.commission_income),
                            float(comm_income_base),
                            float(balance.net_commission),
                            float(net_comm_base),
                            float(balance.acquisition_expenses),
                            float(acq_exp_base),
                            float(balance.attributable_expenses),
                            float(attr_exp_base),
                            float(balance.reinsurance_commission_received),
                            float(ri_comm_base),
                            float(balance.reinsurance_recoveries),
                            float(ri_recovery_base)
                        ])
                        
                        # Add to currency totals
                        currency_totals['gwp'] += balance.gross_written_premium
                        currency_totals['gwp_base'] += gwp_base
                        currency_totals['ri_ceded'] += balance.reinsurance_premium_ceded
                        currency_totals['ri_ceded_base'] += ri_ceded_base
                        currency_totals['nwp'] += balance.net_written_premium
                        currency_totals['nwp_base'] += nwp_base
                        currency_totals['upr_opening'] += balance.unearned_premium_reserve_opening
                        currency_totals['upr_opening_base'] += upr_opening_base
                        currency_totals['upr_closing'] += balance.unearned_premium_reserve
                        currency_totals['upr_closing_base'] += upr_closing_base
                        currency_totals['dac_opening'] += balance.deferred_acquisition_costs_opening
                        currency_totals['dac_opening_base'] += dac_opening_base
                        currency_totals['dac_closing'] += balance.deferred_acquisition_costs
                        currency_totals['dac_closing_base'] += dac_closing_base
                        currency_totals['ocr_opening'] += balance.outstanding_claims_reserve_opening
                        currency_totals['ocr_opening_base'] += ocr_opening_base
                        currency_totals['ocr_closing'] += balance.outstanding_claims_reserve
                        currency_totals['ocr_closing_base'] += ocr_closing_base
                        currency_totals['ibnr_opening'] += balance.ibnr_reserve_opening
                        currency_totals['ibnr_opening_base'] += ibnr_opening_base
                        currency_totals['ibnr_closing'] += balance.ibnr_reserve
                        currency_totals['ibnr_closing_base'] += ibnr_closing_base
                        currency_totals['claims_paid'] += balance.claims_paid
                        currency_totals['claims_paid_base'] += claims_paid_base
                        currency_totals['claims_incurred'] += balance.claims_incurred
                        currency_totals['claims_incurred_base'] += claims_incurred_base
                        currency_totals['comm_paid'] += balance.commission_paid
                        currency_totals['comm_paid_base'] += comm_paid_base
                        currency_totals['comm_income'] += balance.commission_income
                        currency_totals['comm_income_base'] += comm_income_base
                        currency_totals['net_comm'] += balance.net_commission
                        currency_totals['net_comm_base'] += net_comm_base
                        currency_totals['acq_exp'] += balance.acquisition_expenses
                        currency_totals['acq_exp_base'] += acq_exp_base
                        currency_totals['attr_exp'] += balance.attributable_expenses
                        currency_totals['attr_exp_base'] += attr_exp_base
                        currency_totals['ri_comm'] += balance.reinsurance_commission_received
                        currency_totals['ri_comm_base'] += ri_comm_base
                        currency_totals['ri_recovery'] += balance.reinsurance_recoveries
                        currency_totals['ri_recovery_base'] += ri_recovery_base
                        
                        # Add to consolidated totals (base currency)
                        consolidated_totals['gwp'] += gwp_base
                        consolidated_totals['ri_ceded'] += ri_ceded_base
                        consolidated_totals['nwp'] += nwp_base
                        consolidated_totals['upr_opening'] += upr_opening_base
                        consolidated_totals['upr_closing'] += upr_closing_base
                        consolidated_totals['dac_opening'] += dac_opening_base
                        consolidated_totals['dac_closing'] += dac_closing_base
                        consolidated_totals['ocr_opening'] += ocr_opening_base
                        consolidated_totals['ocr_closing'] += ocr_closing_base
                        consolidated_totals['ibnr_opening'] += ibnr_opening_base
                        consolidated_totals['ibnr_closing'] += ibnr_closing_base
                        consolidated_totals['claims_paid'] += claims_paid_base
                        consolidated_totals['claims_incurred'] += claims_incurred_base
                        consolidated_totals['comm_paid'] += comm_paid_base
                        consolidated_totals['comm_income'] += comm_income_base
                        consolidated_totals['net_comm'] += net_comm_base
                        consolidated_totals['acq_exp'] += acq_exp_base
                        consolidated_totals['attr_exp'] += attr_exp_base
                        consolidated_totals['ri_comm'] += ri_comm_base
                        consolidated_totals['ri_recovery'] += ri_recovery_base
                    
                    # Add currency subtotal row
                    subtotal_fill = PatternFill(start_color=lighter_color, end_color=lighter_color, fill_type="solid")
                    subtotal_font = Font(bold=True)
                    subtotal_row = [
                        f"Subtotal ({currency_code})", currency_code, f"{exchange_rate:.8f}",
                        float(currency_totals['gwp']), float(currency_totals['gwp_base']),
                        float(currency_totals['ri_ceded']), float(currency_totals['ri_ceded_base']),
                        float(currency_totals['nwp']), float(currency_totals['nwp_base']),
                        float(currency_totals['upr_opening']), float(currency_totals['upr_opening_base']),
                        float(currency_totals['upr_closing']), float(currency_totals['upr_closing_base']),
                        float(currency_totals['dac_opening']), float(currency_totals['dac_opening_base']),
                        float(currency_totals['dac_closing']), float(currency_totals['dac_closing_base']),
                        float(currency_totals['ocr_opening']), float(currency_totals['ocr_opening_base']),
                        float(currency_totals['ocr_closing']), float(currency_totals['ocr_closing_base']),
                        float(currency_totals['ibnr_opening']), float(currency_totals['ibnr_opening_base']),
                        float(currency_totals['ibnr_closing']), float(currency_totals['ibnr_closing_base']),
                        float(currency_totals['claims_paid']), float(currency_totals['claims_paid_base']),
                        float(currency_totals['claims_incurred']), float(currency_totals['claims_incurred_base']),
                        float(currency_totals['comm_paid']), float(currency_totals['comm_paid_base']),
                        float(currency_totals['comm_income']), float(currency_totals['comm_income_base']),
                        float(currency_totals['net_comm']), float(currency_totals['net_comm_base']),
                        float(currency_totals['acq_exp']), float(currency_totals['acq_exp_base']),
                        float(currency_totals['attr_exp']), float(currency_totals['attr_exp_base']),
                        float(currency_totals['ri_comm']), float(currency_totals['ri_comm_base']),
                        float(currency_totals['ri_recovery']), float(currency_totals['ri_recovery_base'])
                    ]
                    ws_ifrs4.append(subtotal_row)
                    for col in range(1, len(headers) + 1):
                        cell = ws_ifrs4.cell(row=ws_ifrs4.max_row, column=col)
                        cell.font = subtotal_font
                        cell.fill = subtotal_fill
                        cell.border = border
                    
                    # Add blank row between currency groups
                    ws_ifrs4.append([""] * len(headers))
                
                # Add consolidated totals row (all in base currency)
                totals_font = Font(bold=True, size=11)
                totals_fill = PatternFill(start_color=medium_color, end_color=medium_color, fill_type="solid")
                totals_font_color = Font(bold=True, size=11, color="FFFFFF")
                totals_row = [
                    f"CONSOLIDATED TOTAL ({base_currency_code})", base_currency_code, "1.00000000",
                    "", float(consolidated_totals['gwp']),  # Original currency column empty, base currency has value
                    "", float(consolidated_totals['ri_ceded']),
                    "", float(consolidated_totals['nwp']),
                    "", float(consolidated_totals['upr_opening']),
                    "", float(consolidated_totals['upr_closing']),
                    "", float(consolidated_totals['dac_opening']),
                    "", float(consolidated_totals['dac_closing']),
                    "", float(consolidated_totals['ocr_opening']),
                    "", float(consolidated_totals['ocr_closing']),
                    "", float(consolidated_totals['ibnr_opening']),
                    "", float(consolidated_totals['ibnr_closing']),
                    "", float(consolidated_totals['claims_paid']),
                    "", float(consolidated_totals['claims_incurred']),
                    "", float(consolidated_totals['comm_paid']),
                    "", float(consolidated_totals['comm_income']),
                    "", float(consolidated_totals['net_comm']),
                    "", float(consolidated_totals['acq_exp']),
                    "", float(consolidated_totals['attr_exp']),
                    "", float(consolidated_totals['ri_comm']),
                    "", float(consolidated_totals['ri_recovery'])
                ]
                ws_ifrs4.append(totals_row)
                for col in range(1, len(headers) + 1):
                    cell = ws_ifrs4.cell(row=ws_ifrs4.max_row, column=col)
                    cell.font = totals_font_color
                    cell.fill = totals_fill
                    cell.border = border
                
                apply_borders(ws_ifrs4, 1, ws_ifrs4.max_row, 1, len(headers))
                # Auto-adjust column widths
                for col in range(1, len(headers) + 1):
                    ws_ifrs4.column_dimensions[get_column_letter(col)].width = 18
            
            # 3. Cohorts Sheet
            if cohorts.exists():
                ws_cohorts = wb.create_sheet("Cohorts")
                headers = ["Code", "Line of Business", "Currency", "Inception Year", "Inception Quarter", "Profitability", "Status"]
                ws_cohorts.append(headers)
                style_header_row(ws_cohorts, 1)
                
                for cohort in cohorts:
                    ws_cohorts.append([
                        cohort.code,
                        cohort.line_of_business.name,
                        cohort.currency.code if cohort.currency else "",
                        cohort.inception_year,
                        cohort.inception_quarter,
                        cohort.get_profitability_display(),
                        "Active" if cohort.is_active else "Inactive"
                    ])
                
                apply_borders(ws_cohorts, 1, ws_cohorts.max_row, 1, len(headers))
                for col in range(1, len(headers) + 1):
                    ws_cohorts.column_dimensions[get_column_letter(col)].width = 20
            
            # 4. Configuration Sheet (with Exchange Rates)
            from .models import Currency, ExchangeRate
            from decimal import Decimal
            
            ws_config = wb.create_sheet("Configuration")
            ws_config.append(["Configuration and Exchange Rates Used"])
            ws_config.merge_cells('A1:B1')
            ws_config['A1'].font = Font(bold=True, size=14)
            
            # Get base currency for exchange rates
            base_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
            base_currency_code = base_currency.code if base_currency else "Not Set"
            
            config_data = [["Key", "Value"]]
            style_header_row(ws_config, 2)
            
            # Add period configuration if available
            if period.configuration_json:
                for key, value in period.configuration_json.items():
                    config_data.append([key.replace("_", " ").title(), str(value) if value else "N/A"])
            
            # Add exchange rates section
            config_data.append(["", ""])  # Blank row
            config_data.append(["Exchange Rates Used", ""])
            config_data.append(["Base Currency", base_currency_code])
            
            # Get all unique currencies from balances
            unique_currencies = set()
            for balance in ifrs4_balances:
                if balance.currency:
                    unique_currencies.add(balance.currency)
            
            # Add exchange rates for each currency
            if base_currency:
                for currency in sorted(unique_currencies, key=lambda x: x.code):
                    if currency != base_currency:
                        exchange_rate_obj = ExchangeRate.get_rate(
                            period, currency, base_currency, rate_type='PERIOD_END'
                        )
                        if exchange_rate_obj:
                            rate = exchange_rate_obj.rate
                            config_data.append([
                                f"{currency.code} to {base_currency_code}",
                                f"{rate:.8f} (Period End Rate)"
                            ])
                        else:
                            config_data.append([
                                f"{currency.code} to {base_currency_code}",
                                "Not Found"
                            ])
            
            for row_num, (key, value) in enumerate(config_data, 2):
                ws_config.cell(row=row_num, column=1, value=key).font = Font(bold=True if row_num == 2 or key == "Exchange Rates Used" else None)
                ws_config.cell(row=row_num, column=2, value=value)
            
            apply_borders(ws_config, 2, ws_config.max_row, 1, 2)
            
            # 5. Financial Ratios Sheet
            if financial_ratios.exists():
                ws_ratios = wb.create_sheet("Financial Ratios")
                headers = ["Line of Business", "Loss Ratio (%)", "Commission Ratio (%)", 
                          "Expense Ratio (%)", "Combined Ratio (%)", "Profitability"]
                ws_ratios.append(headers)
                style_header_row(ws_ratios, 1)
                
                for ratio in financial_ratios:
                    ws_ratios.append([
                        ratio.ifrs4_balance.line_of_business.name,
                        float(ratio.loss_ratio),
                        float(ratio.commission_ratio),
                        float(ratio.expense_ratio),
                        float(ratio.combined_ratio),
                        ratio.get_profitability_display()
                    ])
                
                apply_borders(ws_ratios, 1, ws_ratios.max_row, 1, len(headers))
                for col in range(1, len(headers) + 1):
                    ws_ratios.column_dimensions[get_column_letter(col)].width = 20
            
            # 6. LIC Results Sheet - Grouped by Currency with Exchange Rates
            if lic_results.exists():
                from collections import defaultdict
                from decimal import Decimal
                from .models import Currency, ExchangeRate
                
                ws_lic = wb.create_sheet("LIC Results")
                
                # Get base currency
                base_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
                base_currency_code = base_currency.code if base_currency else "USD"
                
                # Group by currency
                lic_by_currency = defaultdict(list)
                for lic in lic_results.order_by('currency__code', 'cohort__line_of_business__code'):
                    currency_code = lic.currency.code if lic.currency else "UNKNOWN"
                    lic_by_currency[currency_code].append(lic)
                
                headers = ["Cohort", "Line of Business", "Currency", "Exchange Rate",
                          "Gross OCR", "Gross OCR (Base)", "Gross IBNR", "Gross IBNR (Base)",
                          "Best Estimate Liability (LIC)", "Best Estimate Liability (LIC) (Base)",  # Added
                          "Risk Adjustment", "Risk Adjustment (Base)",  # Added
                          "Reinsurance Contract Assets", "Reinsurance Contract Assets (Base)",  # Added
                          "Gross LIC Total", "Gross LIC Total (Base)", "Net LIC Total", "Net LIC Total (Base)"]
                ws_lic.append(headers)
                style_header_row(ws_lic, 1)
                
                consolidated_totals = defaultdict(lambda: Decimal('0'))
                
                for currency_code, currency_lics in sorted(lic_by_currency.items()):
                    # Get exchange rate
                    currency_obj = currency_lics[0].currency if currency_lics else None
                    exchange_rate = Decimal('1.00000000')
                    
                    if currency_obj and base_currency and currency_obj != base_currency:
                        exchange_rate_obj = ExchangeRate.get_rate(
                            period, currency_obj, base_currency, rate_type='PERIOD_END'
                        )
                        if exchange_rate_obj:
                            exchange_rate = exchange_rate_obj.rate
                    
                    # Currency header
                    currency_header_fill = PatternFill(start_color=light_color, end_color=light_color, fill_type="solid")
                    currency_header_font = Font(bold=True, size=11)
                    currency_row = [f"Currency: {currency_code}", "", currency_code, f"{exchange_rate:.8f}"] + [""] * (len(headers) - 4)
                    ws_lic.append(currency_row)
                    for col in range(1, 5):
                        cell = ws_lic.cell(row=ws_lic.max_row, column=col)
                        cell.fill = currency_header_fill
                        cell.font = currency_header_font
                        cell.border = border
                    
                    currency_totals = defaultdict(lambda: Decimal('0'))
                    
                    for lic in currency_lics:
                        # Calculate base currency amounts
                        gross_ocr_base = lic.gross_ocr * exchange_rate
                        gross_ibnr_base = lic.gross_ibnr * exchange_rate
                        best_estimate_base = lic.gross_best_estimate * exchange_rate
                        risk_adjustment_base = lic.gross_risk_adjustment * exchange_rate
                        reinsurance_assets_base = lic.reinsurance_lic_total * exchange_rate
                        gross_lic_base = lic.gross_lic_total * exchange_rate
                        net_lic_base = lic.net_lic_total * exchange_rate
                        
                        ws_lic.append([
                            lic.cohort.code,
                            lic.cohort.line_of_business.name,
                            currency_code,
                            float(exchange_rate),
                            float(lic.gross_ocr),
                            float(gross_ocr_base),
                            float(lic.gross_ibnr),
                            float(gross_ibnr_base),
                            float(lic.gross_best_estimate),  # Best Estimate Liability (LIC)
                            float(best_estimate_base),
                            float(lic.gross_risk_adjustment),  # Risk Adjustment
                            float(risk_adjustment_base),
                            float(lic.reinsurance_lic_total),  # Reinsurance Contract Assets
                            float(reinsurance_assets_base),
                            float(lic.gross_lic_total),
                            float(gross_lic_base),
                            float(lic.net_lic_total),
                            float(net_lic_base)
                        ])
                        
                        currency_totals['gross_ocr'] += lic.gross_ocr
                        currency_totals['gross_ocr_base'] += gross_ocr_base
                        currency_totals['gross_ibnr'] += lic.gross_ibnr
                        currency_totals['gross_ibnr_base'] += gross_ibnr_base
                        currency_totals['best_estimate'] += lic.gross_best_estimate
                        currency_totals['best_estimate_base'] += best_estimate_base
                        currency_totals['risk_adjustment'] += lic.gross_risk_adjustment
                        currency_totals['risk_adjustment_base'] += risk_adjustment_base
                        currency_totals['reinsurance_assets'] += lic.reinsurance_lic_total
                        currency_totals['reinsurance_assets_base'] += reinsurance_assets_base
                        currency_totals['gross_lic'] += lic.gross_lic_total
                        currency_totals['gross_lic_base'] += gross_lic_base
                        currency_totals['net_lic'] += lic.net_lic_total
                        currency_totals['net_lic_base'] += net_lic_base
                        
                        consolidated_totals['gross_ocr'] += gross_ocr_base
                        consolidated_totals['gross_ibnr'] += gross_ibnr_base
                        consolidated_totals['best_estimate'] += best_estimate_base
                        consolidated_totals['risk_adjustment'] += risk_adjustment_base
                        consolidated_totals['reinsurance_assets'] += reinsurance_assets_base
                        consolidated_totals['gross_lic'] += gross_lic_base
                        consolidated_totals['net_lic'] += net_lic_base
                    
                    # Currency subtotal
                    subtotal_fill = PatternFill(start_color=lighter_color, end_color=lighter_color, fill_type="solid")
                    subtotal_font = Font(bold=True)
                    subtotal_row = [
                        f"Subtotal ({currency_code})", "", currency_code, f"{exchange_rate:.8f}",
                        float(currency_totals['gross_ocr']), float(currency_totals['gross_ocr_base']),
                        float(currency_totals['gross_ibnr']), float(currency_totals['gross_ibnr_base']),
                        float(currency_totals['best_estimate']), float(currency_totals['best_estimate_base']),
                        float(currency_totals['risk_adjustment']), float(currency_totals['risk_adjustment_base']),
                        float(currency_totals['reinsurance_assets']), float(currency_totals['reinsurance_assets_base']),
                        float(currency_totals['gross_lic']), float(currency_totals['gross_lic_base']),
                        float(currency_totals['net_lic']), float(currency_totals['net_lic_base'])
                    ]
                    ws_lic.append(subtotal_row)
                    for col in range(1, len(headers) + 1):
                        cell = ws_lic.cell(row=ws_lic.max_row, column=col)
                        cell.font = subtotal_font
                        cell.fill = subtotal_fill
                        cell.border = border
                    
                    ws_lic.append([""] * len(headers))
                
                # Consolidated totals
                totals_font = Font(bold=True, size=11, color="FFFFFF")
                totals_fill = PatternFill(start_color=medium_color, end_color=medium_color, fill_type="solid")
                totals_row = [
                    f"CONSOLIDATED TOTAL ({base_currency_code})", "", base_currency_code, "1.00000000",
                    "", float(consolidated_totals['gross_ocr']),
                    "", float(consolidated_totals['gross_ibnr']),
                    "", float(consolidated_totals['best_estimate']),
                    "", float(consolidated_totals['risk_adjustment']),
                    "", float(consolidated_totals['reinsurance_assets']),
                    "", float(consolidated_totals['gross_lic']),
                    "", float(consolidated_totals['net_lic'])
                ]
                ws_lic.append(totals_row)
                for col in range(1, len(headers) + 1):
                    cell = ws_lic.cell(row=ws_lic.max_row, column=col)
                    cell.font = totals_font
                    cell.fill = totals_fill
                    cell.border = border
                
                apply_borders(ws_lic, 1, ws_lic.max_row, 1, len(headers))
                for col in range(1, len(headers) + 1):
                    ws_lic.column_dimensions[get_column_letter(col)].width = 18
            
            # 7. LRC Results Sheet - Grouped by Currency with Exchange Rates
            if lrc_results.exists():
                from collections import defaultdict
                from decimal import Decimal
                from .models import Currency, ExchangeRate
                
                ws_lrc = wb.create_sheet("LRC Results")
                
                # Get base currency
                base_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
                base_currency_code = base_currency.code if base_currency else "USD"
                
                # Group by currency
                lrc_by_currency = defaultdict(list)
                for lrc in lrc_results.order_by('currency__code', 'cohort__line_of_business__code'):
                    currency_code = lrc.currency.code if lrc.currency else "UNKNOWN"
                    lrc_by_currency[currency_code].append(lrc)
                
                headers = ["Cohort", "Line of Business", "Currency", "Exchange Rate",
                          "Gross UPR", "Gross UPR (Base)", "Gross DAC", "Gross DAC (Base)",
                          "Gross Loss Component", "Gross Loss Component (Base)",  # Added
                          "Best Estimate Liability (LRC)", "Best Estimate Liability (LRC) (Base)",  # Added
                          "Reinsurance Contract Assets", "Reinsurance Contract Assets (Base)",  # Added
                          "Gross LRC Total", "Gross LRC Total (Base)", "Net LRC Total", "Net LRC Total (Base)"]
                ws_lrc.append(headers)
                style_header_row(ws_lrc, 1)
                
                consolidated_totals = defaultdict(lambda: Decimal('0'))
                
                for currency_code, currency_lrcs in sorted(lrc_by_currency.items()):
                    # Get exchange rate
                    currency_obj = currency_lrcs[0].currency if currency_lrcs else None
                    exchange_rate = Decimal('1.00000000')
                    
                    if currency_obj and base_currency and currency_obj != base_currency:
                        exchange_rate_obj = ExchangeRate.get_rate(
                            period, currency_obj, base_currency, rate_type='PERIOD_END'
                        )
                        if exchange_rate_obj:
                            exchange_rate = exchange_rate_obj.rate
                    
                    # Currency header
                    currency_header_fill = PatternFill(start_color=light_color, end_color=light_color, fill_type="solid")
                    currency_header_font = Font(bold=True, size=11)
                    currency_row = [f"Currency: {currency_code}", "", currency_code, f"{exchange_rate:.8f}"] + [""] * (len(headers) - 4)
                    ws_lrc.append(currency_row)
                    for col in range(1, 5):
                        cell = ws_lrc.cell(row=ws_lrc.max_row, column=col)
                        cell.fill = currency_header_fill
                        cell.font = currency_header_font
                        cell.border = border
                    
                    currency_totals = defaultdict(lambda: Decimal('0'))
                    
                    for lrc in currency_lrcs:
                        # Calculate base currency amounts
                        gross_upr_base = lrc.gross_upr * exchange_rate
                        gross_dac_base = lrc.gross_dac * exchange_rate
                        gross_loss_component_base = lrc.gross_loss_component * exchange_rate
                        # Best Estimate LRC = UPR - DAC + Loss Component (which equals gross_lrc_total)
                        best_estimate_lrc = lrc.gross_upr - lrc.gross_dac + lrc.gross_loss_component
                        best_estimate_lrc_base = best_estimate_lrc * exchange_rate
                        reinsurance_assets_base = lrc.reinsurance_lrc_total * exchange_rate
                        gross_lrc_base = lrc.gross_lrc_total * exchange_rate
                        net_lrc_base = lrc.net_lrc_total * exchange_rate
                        
                        ws_lrc.append([
                            lrc.cohort.code,
                            lrc.cohort.line_of_business.name,
                            currency_code,
                            float(exchange_rate),
                            float(lrc.gross_upr),
                            float(gross_upr_base),
                            float(lrc.gross_dac),
                            float(gross_dac_base),
                            float(lrc.gross_loss_component),  # Gross Loss Component
                            float(gross_loss_component_base),
                            float(best_estimate_lrc),  # Best Estimate Liability (LRC)
                            float(best_estimate_lrc_base),
                            float(lrc.reinsurance_lrc_total),  # Reinsurance Contract Assets
                            float(reinsurance_assets_base),
                            float(lrc.gross_lrc_total),
                            float(gross_lrc_base),
                            float(lrc.net_lrc_total),
                            float(net_lrc_base)
                        ])
                        
                        currency_totals['gross_upr'] += lrc.gross_upr
                        currency_totals['gross_upr_base'] += gross_upr_base
                        currency_totals['gross_dac'] += lrc.gross_dac
                        currency_totals['gross_dac_base'] += gross_dac_base
                        currency_totals['gross_loss_component'] += lrc.gross_loss_component
                        currency_totals['gross_loss_component_base'] += gross_loss_component_base
                        currency_totals['best_estimate'] += best_estimate_lrc
                        currency_totals['best_estimate_base'] += best_estimate_lrc_base
                        currency_totals['reinsurance_assets'] += lrc.reinsurance_lrc_total
                        currency_totals['reinsurance_assets_base'] += reinsurance_assets_base
                        currency_totals['gross_lrc'] += lrc.gross_lrc_total
                        currency_totals['gross_lrc_base'] += gross_lrc_base
                        currency_totals['net_lrc'] += lrc.net_lrc_total
                        currency_totals['net_lrc_base'] += net_lrc_base
                        
                        consolidated_totals['gross_upr'] += gross_upr_base
                        consolidated_totals['gross_dac'] += gross_dac_base
                        consolidated_totals['gross_loss_component'] += gross_loss_component_base
                        consolidated_totals['best_estimate'] += best_estimate_lrc_base
                        consolidated_totals['reinsurance_assets'] += reinsurance_assets_base
                        consolidated_totals['gross_lrc'] += gross_lrc_base
                        consolidated_totals['net_lrc'] += net_lrc_base
                    
                    # Currency subtotal
                    subtotal_fill = PatternFill(start_color=lighter_color, end_color=lighter_color, fill_type="solid")
                    subtotal_font = Font(bold=True)
                    subtotal_row = [
                        f"Subtotal ({currency_code})", "", currency_code, f"{exchange_rate:.8f}",
                        float(currency_totals['gross_upr']), float(currency_totals['gross_upr_base']),
                        float(currency_totals['gross_dac']), float(currency_totals['gross_dac_base']),
                        float(currency_totals['gross_loss_component']), float(currency_totals['gross_loss_component_base']),
                        float(currency_totals['best_estimate']), float(currency_totals['best_estimate_base']),
                        float(currency_totals['reinsurance_assets']), float(currency_totals['reinsurance_assets_base']),
                        float(currency_totals['gross_lrc']), float(currency_totals['gross_lrc_base']),
                        float(currency_totals['net_lrc']), float(currency_totals['net_lrc_base'])
                    ]
                    ws_lrc.append(subtotal_row)
                    for col in range(1, len(headers) + 1):
                        cell = ws_lrc.cell(row=ws_lrc.max_row, column=col)
                        cell.font = subtotal_font
                        cell.fill = subtotal_fill
                        cell.border = border
                    
                    ws_lrc.append([""] * len(headers))
                
                # Consolidated totals
                totals_font = Font(bold=True, size=11, color="FFFFFF")
                totals_fill = PatternFill(start_color=medium_color, end_color=medium_color, fill_type="solid")
                totals_row = [
                    f"CONSOLIDATED TOTAL ({base_currency_code})", "", base_currency_code, "1.00000000",
                    "", float(consolidated_totals['gross_upr']),
                    "", float(consolidated_totals['gross_dac']),
                    "", float(consolidated_totals['gross_loss_component']),
                    "", float(consolidated_totals['best_estimate']),
                    "", float(consolidated_totals['reinsurance_assets']),
                    "", float(consolidated_totals['gross_lrc']),
                    "", float(consolidated_totals['net_lrc'])
                ]
                ws_lrc.append(totals_row)
                for col in range(1, len(headers) + 1):
                    cell = ws_lrc.cell(row=ws_lrc.max_row, column=col)
                    cell.font = totals_font
                    cell.fill = totals_fill
                    cell.border = border
                
                apply_borders(ws_lrc, 1, ws_lrc.max_row, 1, len(headers))
                for col in range(1, len(headers) + 1):
                    ws_lrc.column_dimensions[get_column_letter(col)].width = 18
            
            # 8. Income Statement Sheet - Grouped by Currency with Exchange Rates
            if income_statements.exists():
                from collections import defaultdict
                from decimal import Decimal
                from .models import Currency, ExchangeRate
                
                ws_income = wb.create_sheet("Income Statement")
                
                # Get base currency
                base_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
                base_currency_code = base_currency.code if base_currency else "USD"
                
                # Group by currency
                income_by_currency = defaultdict(list)
                for income in income_statements.order_by('currency__code', 'cohort__line_of_business__code'):
                    currency_code = income.currency.code if income.currency else "UNKNOWN"
                    income_by_currency[currency_code].append(income)
                
                headers = ["Cohort", "Line of Business", "Currency", "Exchange Rate",
                          "Insurance Revenue", "Insurance Revenue (Base)",
                          "Total Insurance Service Expenses", "Total Insurance Service Expenses (Base)",
                          "Insurance Service Result", "Insurance Service Result (Base)"]
                ws_income.append(headers)
                style_header_row(ws_income, 1)
                
                consolidated_totals = defaultdict(lambda: Decimal('0'))
                
                for currency_code, currency_incomes in sorted(income_by_currency.items()):
                    # Get exchange rate
                    currency_obj = currency_incomes[0].currency if currency_incomes else None
                    exchange_rate = Decimal('1.00000000')
                    
                    if currency_obj and base_currency and currency_obj != base_currency:
                        exchange_rate_obj = ExchangeRate.get_rate(
                            period, currency_obj, base_currency, rate_type='PERIOD_END'
                        )
                        if exchange_rate_obj:
                            exchange_rate = exchange_rate_obj.rate
                    
                    # Currency header
                    currency_header_fill = PatternFill(start_color=light_color, end_color=light_color, fill_type="solid")
                    currency_header_font = Font(bold=True, size=11)
                    currency_row = [f"Currency: {currency_code}", "", currency_code, f"{exchange_rate:.8f}"] + [""] * (len(headers) - 4)
                    ws_income.append(currency_row)
                    for col in range(1, 5):
                        cell = ws_income.cell(row=ws_income.max_row, column=col)
                        cell.fill = currency_header_fill
                        cell.font = currency_header_font
                        cell.border = border
                    
                    currency_totals = defaultdict(lambda: Decimal('0'))
                    
                    for income in currency_incomes:
                        # Calculate base currency amounts
                        revenue_base = income.insurance_revenue * exchange_rate
                        expenses_base = income.total_insurance_service_expenses * exchange_rate
                        result_base = income.insurance_service_result * exchange_rate
                        
                        ws_income.append([
                            income.cohort.code,
                            income.cohort.line_of_business.name,
                            currency_code,
                            float(exchange_rate),
                            float(income.insurance_revenue),
                            float(revenue_base),
                            float(income.total_insurance_service_expenses),
                            float(expenses_base),
                            float(income.insurance_service_result),
                            float(result_base)
                        ])
                        
                        currency_totals['revenue'] += income.insurance_revenue
                        currency_totals['revenue_base'] += revenue_base
                        currency_totals['expenses'] += income.total_insurance_service_expenses
                        currency_totals['expenses_base'] += expenses_base
                        currency_totals['result'] += income.insurance_service_result
                        currency_totals['result_base'] += result_base
                        
                        consolidated_totals['revenue'] += revenue_base
                        consolidated_totals['expenses'] += expenses_base
                        consolidated_totals['result'] += result_base
                    
                    # Currency subtotal
                    subtotal_fill = PatternFill(start_color=lighter_color, end_color=lighter_color, fill_type="solid")
                    subtotal_font = Font(bold=True)
                    subtotal_row = [
                        f"Subtotal ({currency_code})", "", currency_code, f"{exchange_rate:.8f}",
                        float(currency_totals['revenue']), float(currency_totals['revenue_base']),
                        float(currency_totals['expenses']), float(currency_totals['expenses_base']),
                        float(currency_totals['result']), float(currency_totals['result_base'])
                    ]
                    ws_income.append(subtotal_row)
                    for col in range(1, len(headers) + 1):
                        cell = ws_income.cell(row=ws_income.max_row, column=col)
                        cell.font = subtotal_font
                        cell.fill = subtotal_fill
                        cell.border = border
                    
                    ws_income.append([""] * len(headers))
                
                # Consolidated totals
                totals_font = Font(bold=True, size=11, color="FFFFFF")
                totals_fill = PatternFill(start_color=medium_color, end_color=medium_color, fill_type="solid")
                totals_row = [
                    f"CONSOLIDATED TOTAL ({base_currency_code})", "", base_currency_code, "1.00000000",
                    "", float(consolidated_totals['revenue']),
                    "", float(consolidated_totals['expenses']),
                    "", float(consolidated_totals['result'])
                ]
                ws_income.append(totals_row)
                for col in range(1, len(headers) + 1):
                    cell = ws_income.cell(row=ws_income.max_row, column=col)
                    cell.font = totals_font
                    cell.fill = totals_fill
                    cell.border = border
                
                apply_borders(ws_income, 1, ws_income.max_row, 1, len(headers))
                for col in range(1, len(headers) + 1):
                    ws_income.column_dimensions[get_column_letter(col)].width = 22
            
            # 9. Performance by Line of Business Sheet
            from collections import defaultdict
            from decimal import Decimal
            
            # Get base currency for consolidation
            base_currency = Currency.get_base_currency() or Currency.get_presentation_currency()
            base_currency_code = base_currency.code if base_currency else "USD"
            
            # Group income statements by currency
            income_by_currency = defaultdict(list)
            for income in income_statements.select_related('cohort__line_of_business', 'currency'):
                currency_code = income.currency.code if income.currency else "UNKNOWN"
                income_by_currency[currency_code].append(income)
            
            # Helper function to format value (show zero as 0, not "-")
            def format_value(value):
                if value is None:
                    return "-"
                return float(value)  # Show zero as 0.0, not "-"
            
            # Helper function to format value (allow zero)
            def format_value_allow_zero(value):
                if value is None:
                    return "-"
                return float(value)
            
            # Helper function to add category header row
            def add_category_header(ws, label, row_num, num_cols):
                cell = ws.cell(row=row_num, column=1, value=label)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="D3D3D3", end_color="D3D3D3", fill_type="solid")
                cell.alignment = Alignment(horizontal="left", vertical="center")
                # Merge cells for category header
                ws.merge_cells(f'A{row_num}:{get_column_letter(num_cols)}{row_num}')
                return row_num + 1
            
            # Helper function to add sub-item row
            def add_sub_item(ws, label, values, row_num, num_cols, indent=False):
                row_data = [label] + values
                ws.append(row_data)
                if indent:
                    cell = ws.cell(row=row_num, column=1)
                    cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
                return row_num + 1
            
            # Helper function to add subtotal row
            def add_subtotal(ws, label, values, row_num, num_cols):
                row_data = [label] + values
                ws.append(row_data)
                # Format label cell
                cell = ws.cell(row=row_num, column=1)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="D3D3D3", end_color="D3D3D3", fill_type="solid")
                cell.alignment = Alignment(horizontal="left", vertical="center")
                # Format value cells
                for col_idx, value in enumerate(values, 2):
                    cell = ws.cell(row=row_num, column=col_idx)
                    cell.font = Font(bold=True)
                    cell.fill = PatternFill(start_color="D3D3D3", end_color="D3D3D3", fill_type="solid")
                    if isinstance(value, (int, float)):
                        cell.alignment = Alignment(horizontal="right", vertical="center")
                    else:
                        cell.alignment = Alignment(horizontal="right", vertical="center")
                return row_num + 1
            
            # Function to build performance table for a currency
            def build_performance_table(ws, currency_code, currency_incomes, exchange_rate, start_row, is_consolidated=False, consolidated_lob_data=None, prior_period=None):
                # Aggregate data by line of business for this currency
                if is_consolidated and consolidated_lob_data:
                    # Use pre-calculated consolidated data (already converted to base currency)
                    lob_data = consolidated_lob_data
                else:
                    # Aggregate data by line of business for this currency (PURE VALUES - no exchange rate conversion)
                    lob_data = defaultdict(lambda: {
                        'net_written_premium': Decimal('0'),
                        'insurance_revenue': Decimal('0'),
                        'incurred_claims': Decimal('0'),
                        'attributable_expenses': Decimal('0'),  # other_expenses from income statement (excludes acquisition expenses)
                        'amortization_of_dac': Decimal('0'),    # amortization_of_acquisition_costs (acquisition cost expense recognition)
                        'adjustments_to_lic': Decimal('0'),
                        'losses_on_onerous': Decimal('0'),
                        'total_service_expenses': Decimal('0'),
                        'reinsurance_premiums_net_commission': Decimal('0'),
                        'reinsurance_recoveries': Decimal('0'),
                        'net_reinsurance_result': Decimal('0'),
                        'insurance_service_result': Decimal('0'),
                    })
                    
                    # Process income statements for this currency
                    for income in currency_incomes:
                        lob = income.cohort.line_of_business
                        lob_name = lob.name if lob else "Unknown"
                        
                        # Get IFRS4 balance for this cohort
                        ifrs4_balance = ifrs4_balances.filter(
                            line_of_business=lob,
                            currency=income.currency
                        ).first()
                        
                        if ifrs4_balance:
                            # PURE VALUES - no exchange rate conversion
                            lob_data[lob_name]['net_written_premium'] += ifrs4_balance.net_written_premium
                            lob_data[lob_name]['reinsurance_premiums_net_commission'] += (
                                ifrs4_balance.reinsurance_premium_ceded - ifrs4_balance.reinsurance_commission_received
                            )
                        
                        # Aggregate income statement items (PURE VALUES)
                        # Note: other_expenses (attributable_expenses) excludes acquisition expenses
                        #       amortization_of_acquisition_costs is the separate expense recognition for DAC
                        lob_data[lob_name]['insurance_revenue'] += income.insurance_revenue
                        lob_data[lob_name]['incurred_claims'] += income.incurred_claims
                        lob_data[lob_name]['attributable_expenses'] += income.other_expenses  # Other operating expenses (excludes acquisition)
                        lob_data[lob_name]['amortization_of_dac'] += income.amortization_of_acquisition_costs  # DAC amortization expense
                        lob_data[lob_name]['total_service_expenses'] += income.total_insurance_service_expenses
                        lob_data[lob_name]['reinsurance_recoveries'] += income.reinsurance_income
                        lob_data[lob_name]['net_reinsurance_result'] += income.net_reinsurance_result
                        lob_data[lob_name]['insurance_service_result'] += income.insurance_service_result
                        
                        # Get LIC changes for adjustments (calculate change, not balance)
                        lic_closing = lic_results.filter(
                            cohort=income.cohort,
                            currency=income.currency
                        ).first()
                        
                        if lic_closing:
                            # Calculate change in LIC (closing - opening)
                            lic_opening_total = Decimal('0')
                            if prior_period:
                                lic_opening = lic_results.filter(
                                    valuation_period=prior_period,
                                    cohort=income.cohort,
                                    currency=income.currency
                                ).first()
                                if lic_opening:
                                    lic_opening_total = lic_opening.gross_lic_total
                            
                            # Change in LIC = Closing - Opening
                            lic_change = lic_closing.gross_lic_total - lic_opening_total
                            lob_data[lob_name]['adjustments_to_lic'] += lic_change
                        
                        # Get LRC for losses on onerous contracts (from loss component)
                        lrc_result = lrc_results.filter(
                            cohort=income.cohort,
                            currency=income.currency
                        ).first()
                        
                        if lrc_result:
                            # Losses on onerous = loss component (if onerous)
                            # Calculate change in loss component
                            lrc_opening_loss_component = Decimal('0')
                            if prior_period:
                                lrc_opening = lrc_results.filter(
                                    valuation_period=prior_period,
                                    cohort=income.cohort,
                                    currency=income.currency
                                ).first()
                                if lrc_opening:
                                    lrc_opening_loss_component = lrc_opening.gross_loss_component
                            
                            # Change in loss component (new losses recognized)
                            loss_component_change = lrc_result.gross_loss_component - lrc_opening_loss_component
                            if loss_component_change > 0:
                                lob_data[lob_name]['losses_on_onerous'] += loss_component_change
                
                # Get unique lines of business
                lob_names = sorted(lob_data.keys())
                if not lob_names:
                    return start_row
                
                num_cols = len(lob_names) + 1
                
                # Currency header
                currency_header_fill = PatternFill(start_color=light_color, end_color=light_color, fill_type="solid")
                currency_header_font = Font(bold=True, size=11)
                if is_consolidated:
                    currency_label = f"CONSOLIDATED TOTAL ({base_currency_code})"
                else:
                    currency_label = f"Currency: {currency_code}"
                currency_row = [currency_label] + [""] * (num_cols - 1)
                ws.append(currency_row)
                for col in range(1, num_cols + 1):
                    cell = ws.cell(row=start_row, column=col)
                    cell.fill = currency_header_fill
                    cell.font = currency_header_font
                    cell.border = border
                start_row += 1
                
                # Column headers
                col_headers = [""] + lob_names
                ws.append(col_headers)
                style_header_row(ws, start_row)
                start_row += 1
                
                current_row = start_row
                
                # Net Written Premium
                values = [format_value(lob_data[lob]['net_written_premium']) for lob in lob_names]
                current_row = add_sub_item(ws, "Net Written Premium(Direct Insurers) / Gross Written Premium(Reinsurers):", values, current_row, num_cols)
                
                # Insurance Revenue section
                current_row = add_category_header(ws, "Insurance Revenue:", current_row, num_cols)
                
                # Revenue from contracts measured under the PAA
                current_row = add_sub_item(ws, "Revenue from contracts measured under the PAA:", 
                                          [format_value(lob_data[lob]['insurance_revenue']) for lob in lob_names], 
                                          current_row, num_cols, indent=True)
                
                # Sub-items under PAA revenue
                current_row = add_sub_item(ws, "Expected incurred claims:", 
                                          ["-"] * len(lob_names), current_row, num_cols, indent=True)
                current_row = add_sub_item(ws, "Change in risk adjustment for non financial risk:", 
                                          ["-"] * len(lob_names), current_row, num_cols, indent=True)
                current_row = add_sub_item(ws, "CSM recognised in P&L for the services provided:", 
                                          ["-"] * len(lob_names), current_row, num_cols, indent=True)
                current_row = add_sub_item(ws, "Insurance acquisition cashflows recovery:", 
                                          ["-"] * len(lob_names), current_row, num_cols, indent=True)
                
                # Revenue from contracts not measured under the PAA
                current_row = add_sub_item(ws, "Revenue from contracts not measured under the PAA:", 
                                          ["-"] * len(lob_names), current_row, num_cols, indent=True)
                
                # Insurance service expenses section
                current_row = add_category_header(ws, "Insurance service expenses from insurance contracts issued:", current_row, num_cols)
                
                # Incurred claims and other expenses directly attributable to portfolio
                values = [format_value(-(lob_data[lob]['incurred_claims'] + lob_data[lob]['attributable_expenses'])) if (lob_data[lob]['incurred_claims'] != 0 or lob_data[lob]['attributable_expenses'] != 0) else "-" for lob in lob_names]
                current_row = add_sub_item(ws, "Incurred claims and other expenses directly attributable to portfolio of insurance contracts issued:", values, current_row, num_cols, indent=True)
                
                # Sub-item: Incurred claims
                values = [format_value(-lob_data[lob]['incurred_claims']) if lob_data[lob]['incurred_claims'] != 0 else "-" for lob in lob_names]
                current_row = add_sub_item(ws, "  - Incurred claims:", values, current_row, num_cols, indent=True)
                
                # Sub-item: Other directly attributable expenses
                values = [format_value(-lob_data[lob]['attributable_expenses']) if lob_data[lob]['attributable_expenses'] != 0 else "-" for lob in lob_names]
                current_row = add_sub_item(ws, "  - Other directly attributable expenses:", values, current_row, num_cols, indent=True)
                
                # Amortization of insurance acquisition cash flows
                values = [format_value(-lob_data[lob]['amortization_of_dac']) if lob_data[lob]['amortization_of_dac'] != 0 else "-" for lob in lob_names]
                current_row = add_sub_item(ws, "Amortization of insurance acquisition cash flows:", values, current_row, num_cols, indent=True)
                
                # Adjustments to liabilities for incurred claims
                values = [format_value(lob_data[lob]['adjustments_to_lic']) for lob in lob_names]
                current_row = add_sub_item(ws, "Adjustments to liabilities for incurred claims:", values, current_row, num_cols, indent=True)
                
                # Losses on onerous contracts
                values = [format_value(-lob_data[lob]['losses_on_onerous']) for lob in lob_names]
                current_row = add_sub_item(ws, "Losses (and reversal of losses) on onerous insurance contracts:", values, current_row, num_cols, indent=True)
                
                # Insurance service result before reinsurance
                values = [format_value_allow_zero(lob_data[lob]['insurance_revenue'] - lob_data[lob]['total_service_expenses']) for lob in lob_names]
                current_row = add_subtotal(ws, "Insurance service result before reinsurance:", values, current_row, num_cols)
                
                # Reinsurance section
                values = [format_value(-lob_data[lob]['reinsurance_premiums_net_commission']) for lob in lob_names]
                current_row = add_sub_item(ws, "Allocation of reinsurance premiums (Net of reinsurance Commission):", values, current_row, num_cols)
                
                values = [format_value(lob_data[lob]['reinsurance_recoveries']) for lob in lob_names]
                current_row = add_sub_item(ws, "Amounts recoverable from reinsurers for incurred claims:", values, current_row, num_cols)
                
                values = [format_value_allow_zero(lob_data[lob]['net_reinsurance_result']) for lob in lob_names]
                current_row = add_subtotal(ws, "Net income / (expense) from reinsurance contracts held:", values, current_row, num_cols)
                
                # Insurance service result
                values = [format_value_allow_zero(lob_data[lob]['insurance_service_result']) for lob in lob_names]
                current_row = add_subtotal(ws, "Insurance service result:", values, current_row, num_cols)
                
                # Insurance finance income/expenses section
                current_row = add_sub_item(ws, "Insurance finance income (expenses) for insurance contracts issued:", 
                                          ["-"] * len(lob_names), current_row, num_cols)
                current_row = add_sub_item(ws, "Reinsurance finance income (expenses) for reinsurance contracts held:", 
                                          ["-"] * len(lob_names), current_row, num_cols)
                
                # Net insurance financial result
                current_row = add_subtotal(ws, "Net insurance financial result:", ["-"] * len(lob_names), current_row, num_cols)
                
                return current_row
            
            # Create worksheet
            ws_performance = wb.create_sheet("Performance by Line of Business")
            
            # Title row
            ws_performance.append(["Performance by Line of Business"])
            ws_performance.merge_cells('A1:Z1')
            ws_performance['A1'].font = Font(bold=True, size=14)
            current_row = 2
            
            # Get prior period for calculating changes (calculate once, use everywhere)
            prior_period = None
            if period.year and period.quarter:
                if period.quarter == 1:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year - 1,
                        quarter=4
                    ).first()
                else:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year,
                        quarter=period.quarter - 1
                    ).first()
            
            # Process each currency
            consolidated_totals = defaultdict(lambda: defaultdict(lambda: Decimal('0')))
            
            for currency_code in sorted(income_by_currency.keys()):
                currency_incomes = income_by_currency[currency_code]
                currency_obj = currency_incomes[0].currency if currency_incomes else None
                exchange_rate = Decimal('1.00000000')
                
                if currency_obj and base_currency and currency_obj != base_currency:
                    exchange_rate_obj = ExchangeRate.get_rate(
                        period, currency_obj, base_currency, rate_type='PERIOD_END'
                    )
                    if exchange_rate_obj:
                        exchange_rate = exchange_rate_obj.rate
                
                # Build table for this currency (PURE VALUES - no exchange rate conversion)
                current_row = build_performance_table(ws_performance, currency_code, currency_incomes, exchange_rate, current_row, prior_period=prior_period)
                
                # Add blank row between currency tables
                ws_performance.append([""])
                current_row += 1
                
                # Accumulate for consolidated totals (WITH exchange rate conversion)
                
                for income in currency_incomes:
                    lob = income.cohort.line_of_business
                    lob_name = lob.name if lob else "Unknown"
                    
                    # Get IFRS4 balance for net written premium
                    ifrs4_balance = ifrs4_balances.filter(
                        line_of_business=lob,
                        currency=income.currency
                    ).first()
                    
                    if ifrs4_balance:
                        consolidated_totals[lob_name]['net_written_premium'] += ifrs4_balance.net_written_premium * exchange_rate
                        consolidated_totals[lob_name]['reinsurance_premiums_net_commission'] += (
                            (ifrs4_balance.reinsurance_premium_ceded - ifrs4_balance.reinsurance_commission_received) * exchange_rate
                        )
                    
                    # Convert income statement items to base currency
                    consolidated_totals[lob_name]['insurance_revenue'] += income.insurance_revenue * exchange_rate
                    consolidated_totals[lob_name]['incurred_claims'] += income.incurred_claims * exchange_rate
                    consolidated_totals[lob_name]['attributable_expenses'] += income.other_expenses * exchange_rate
                    consolidated_totals[lob_name]['amortization_of_dac'] += income.amortization_of_acquisition_costs * exchange_rate
                    consolidated_totals[lob_name]['total_service_expenses'] += income.total_insurance_service_expenses * exchange_rate
                    consolidated_totals[lob_name]['reinsurance_recoveries'] += income.reinsurance_income * exchange_rate
                    consolidated_totals[lob_name]['net_reinsurance_result'] += income.net_reinsurance_result * exchange_rate
                    consolidated_totals[lob_name]['insurance_service_result'] += income.insurance_service_result * exchange_rate
                    
                    # Calculate LIC change (closing - opening) and convert to base currency
                    lic_closing = lic_results.filter(cohort=income.cohort, currency=income.currency).first()
                    if lic_closing:
                        lic_opening_total = Decimal('0')
                        if prior_period:
                            lic_opening = lic_results.filter(
                                valuation_period=prior_period,
                                cohort=income.cohort,
                                currency=income.currency
                            ).first()
                            if lic_opening:
                                lic_opening_total = lic_opening.gross_lic_total
                        
                        lic_change = lic_closing.gross_lic_total - lic_opening_total
                        consolidated_totals[lob_name]['adjustments_to_lic'] += lic_change * exchange_rate
                    
                    # Calculate losses on onerous (change in loss component) and convert to base currency
                    lrc_closing = lrc_results.filter(cohort=income.cohort, currency=income.currency).first()
                    if lrc_closing:
                        lrc_opening_loss_component = Decimal('0')
                        if prior_period:
                            lrc_opening = lrc_results.filter(
                                valuation_period=prior_period,
                                cohort=income.cohort,
                                currency=income.currency
                            ).first()
                            if lrc_opening:
                                lrc_opening_loss_component = lrc_opening.gross_loss_component
                        
                        loss_component_change = lrc_closing.gross_loss_component - lrc_opening_loss_component
                        if loss_component_change > 0:
                            consolidated_totals[lob_name]['losses_on_onerous'] += loss_component_change * exchange_rate
            
            # Build consolidated table
            if consolidated_totals:
                current_row = build_performance_table(ws_performance, base_currency_code, [], Decimal('1.00000000'), current_row, is_consolidated=True, consolidated_lob_data=consolidated_totals, prior_period=prior_period)
            
            # Disclosures or Notes
            ws_performance.append([""])
            current_row += 1
            ws_performance.append(["Disclosures or Notes:"])
            current_row += 1
            
            # Apply borders and formatting
            for row in range(1, current_row):
                for col in range(1, ws_performance.max_column + 1):
                    cell = ws_performance.cell(row=row, column=col)
                    if cell.value is not None and cell.value != "":
                        cell.border = border
                        if isinstance(cell.value, (int, float)) and cell.value != "-":
                            cell.alignment = Alignment(horizontal="right", vertical="center")
                        elif isinstance(cell.value, str) and cell.value != "-" and cell.value != "":
                            cell.alignment = Alignment(horizontal="left", vertical="center")
            
            # Auto-adjust column widths
            ws_performance.column_dimensions['A'].width = 60
            for col_idx in range(2, ws_performance.max_column + 1):
                col_letter = get_column_letter(col_idx)
                ws_performance.column_dimensions[col_letter].width = 20
            
            # 10. Audit Trail Sheet
            ws_audit = wb.create_sheet("Audit Trail")
            audit_data = [
                ["Audit Trail Information", ""],
                ["Created Date", period.created_at.strftime("%Y-%m-%d %H:%M:%S") if period.created_at else "N/A"],
                ["Created By", str(period.created_by.get_full_name() or period.created_by.username) if period.created_by else "System"],
                ["Last Modified", period.updated_at.strftime("%Y-%m-%d %H:%M:%S") if period.updated_at else "N/A"],
                ["Modified By", str(period.updated_by.get_full_name() or period.updated_by.username) if period.updated_by else "N/A"],
            ]
            
            ws_audit.append(["Audit Trail Information"])
            ws_audit.merge_cells('A1:B1')
            ws_audit['A1'].font = Font(bold=True, size=14)
            
            for row_num, (label, value) in enumerate(audit_data[1:], 2):
                ws_audit.cell(row=row_num, column=1, value=label).font = Font(bold=True)
                ws_audit.cell(row=row_num, column=2, value=value)
            
            # Prepare response
            output = BytesIO()
            wb.save(output)
            output.seek(0)
            
            filename = f"Valuation_Period_{str(period)}.xlsx"
            response = HttpResponse(
                output.read(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response
            
        except ImportError:
            messages.error(request, "Excel export requires openpyxl library. Please install it.")
            return redirect('staging:valuation_period_detail', pk=pk)
        except Exception as e:
            messages.error(request, f"Error exporting data: {str(e)}")
            return redirect('staging:valuation_period_detail', pk=pk)


class ValuationPeriodCreateView(FilterSessionMixin, LoginRequiredMixin, CreateView):
    """Create new valuation period"""
    model = ValuationPeriod
    form_class = ValuationPeriodForm
    template_name = 'pages/core/staging/forms/valuation_period_form.html'
    success_url = reverse_lazy('staging:valuation_periods')

    def form_valid(self, form):
        valuation_period = form.save(commit=False)
        valuation_period.created_by = self.request.user
        valuation_period.save()
        form.save_m2m()
        messages.success(self.request, 'Valuation Period created successfully')
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ValuationPeriodUpdateView(FilterSessionMixin, LoginRequiredMixin, UpdateView):
    """Update existing valuation period"""
    model = ValuationPeriod
    form_class = ValuationPeriodForm
    template_name = 'pages/core/staging/forms/valuation_period_form.html'
    success_url = reverse_lazy('staging:valuation_periods')

    def form_valid(self, form):
        valuation_period = form.save(commit=False)
        valuation_period.updated_by = self.request.user
        valuation_period.save()
        form.save_m2m()
        messages.success(self.request, 'Valuation Period updated successfully')
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ValuationPeriodUpdateStatusView(LoginRequiredMixin, View):
    """Update status of a valuation period"""
    
    def post(self, request, pk):
        period = get_object_or_404(ValuationPeriod, pk=pk)
        new_status = request.POST.get('status')
        
        # Get valid status choices from the model
        valid_statuses = [choice[0] for choice in ValuationPeriod._meta.get_field('status').choices]
        
        if new_status in valid_statuses:
            period.status = new_status
            period.updated_by = request.user
            period.save()
            messages.success(request, f'Status updated to {period.get_status_display()}')
        else:
            messages.error(request, 'Invalid status value')
        
        # Check if this is an HTMX request
        if request.headers.get('HX-Request'):
            # Return updated list view for HTMX
            list_view = ValuationPeriodListView()
            list_view.request = request
            list_view.object_list = list_view.get_queryset()
            return list_view.get(request)
        
        # Redirect back to the list view for regular requests
        return redirect('staging:valuation_period_list')


# ============================================================================
# CONFIGURATION VIEWS
# ============================================================================

class ConfigurationTemplateView(LoginRequiredMixin, TemplateView):
    """Main template view for Configurations"""
    template_name = 'pages/core/staging/configurations.html'


class ConfigurationListView(LoginRequiredMixin, ListView):
    """List all configurations with search and filtering"""
    model = IFRS17CalculationConfig
    template_name = 'pages/core/staging/partials/configurations_list.html'
    context_object_name = 'configurations'
    paginate_by = 50
    ordering = ['-effective_date', '-created_at']

    def get_queryset(self):
        queryset = IFRS17CalculationConfig.objects.all()

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = queryset.filter(
                Q(name__icontains=search_query) |
                Q(notes__icontains=search_query)
            )

        # Apply active filter if provided
        active_filter = self.request.GET.get('active') or self.request.POST.get('active')
        if active_filter:
            is_active = active_filter == 'ACTIVE'
            queryset = queryset.filter(is_active=is_active)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'IFRS 17 Calculation Configurations'
        return context


class ConfigurationDetailView(LoginRequiredMixin, DetailView):
    """Detail view for a specific configuration"""
    model = IFRS17CalculationConfig
    template_name = 'pages/core/staging/configuration_detail.html'
    context_object_name = 'config'
    pk_url_kwarg = 'pk'


class ConfigurationCreateView(LoginRequiredMixin, CreateView):
    """Create new configuration"""
    model = IFRS17CalculationConfig
    form_class = IFRS17CalculationConfigForm
    template_name = 'pages/core/staging/forms/configuration_form.html'
    success_url = reverse_lazy('staging:configurations')

    def form_valid(self, form):
        config = form.save(commit=False)
        config.created_by = self.request.user
        config.save()
        messages.success(self.request, 'Configuration created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ConfigurationUpdateView(LoginRequiredMixin, UpdateView):
    """Update existing configuration"""
    model = IFRS17CalculationConfig
    form_class = IFRS17CalculationConfigForm
    template_name = 'pages/core/staging/forms/configuration_form.html'
    success_url = reverse_lazy('staging:configurations')

    def form_valid(self, form):
        config = form.save(commit=False)
        config.updated_by = self.request.user
        config.save()
        messages.success(self.request, 'Configuration updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ============================================================================
# CURRENCY VIEWS
# ============================================================================

class CurrencyTemplateView(LoginRequiredMixin, TemplateView):
    """Main template view for Currencies"""
    template_name = 'pages/core/staging/currencies.html'


class CurrencyListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List all currencies with search and filtering using django-filter"""
    model = Currency
    template_name = 'pages/core/staging/partials/currencies_list.html'
    context_object_name = 'currencies'
    paginate_by = 50
    ordering = ['code']

    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        from .filters import CurrencyFilter
        
        queryset = Currency.objects.all()
        
        # Get filters from request (which may include session filters)
        filter_params = dict(self.request.GET.items())
        filter_set = CurrencyFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('code')
        
        return filtered_queryset

    def get_context_data(self, **kwargs):
        from .filters import CurrencyFilter
        
        context = super().get_context_data(**kwargs)
        context['title'] = 'Currencies'
        
        # Add filter form to context with current filter values
        queryset = Currency.objects.all()
        filter_params = dict(self.request.GET.items())
        context['filter'] = CurrencyFilter(filter_params, queryset=queryset)
        
        return context


class CurrencyDetailView(LoginRequiredMixin, DetailView):
    """Detail view for a specific currency"""
    model = Currency
    template_name = 'pages/core/staging/currency_detail.html'
    context_object_name = 'currency'
    pk_url_kwarg = 'pk'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        currency = self.object
        context['exchange_rates_from'] = ExchangeRate.objects.filter(from_currency=currency).select_related('valuation_period', 'to_currency')[:10]
        context['exchange_rates_to'] = ExchangeRate.objects.filter(to_currency=currency).select_related('valuation_period', 'from_currency')[:10]
        return context


class CurrencyCreateView(FilterSessionMixin, LoginRequiredMixin, CreateView):
    """Create new currency"""
    model = Currency
    form_class = CurrencyForm
    template_name = 'pages/core/staging/forms/currency_form.html'
    success_url = reverse_lazy('staging:currencies')

    def form_valid(self, form):
        currency = form.save(commit=False)
        currency.created_by = self.request.user
        currency.save()
        messages.success(self.request, 'Currency created successfully')
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class CurrencyUpdateView(FilterSessionMixin, LoginRequiredMixin, UpdateView):
    """Update existing currency"""
    model = Currency
    form_class = CurrencyForm
    template_name = 'pages/core/staging/forms/currency_form.html'
    success_url = reverse_lazy('staging:currencies')

    def form_valid(self, form):
        currency = form.save(commit=False)
        currency.updated_by = self.request.user
        currency.save()
        messages.success(self.request, 'Currency updated successfully')
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ============================================================================
# EXCHANGE RATE VIEWS
# ============================================================================

class ExchangeRateTemplateView(LoginRequiredMixin, TemplateView):
    """Main template view for Exchange Rates"""
    template_name = 'pages/core/staging/exchange_rates.html'


class ExchangeRateListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List all exchange rates with search and filtering using django-filter"""
    model = ExchangeRate
    template_name = 'pages/core/staging/partials/exchange_rates_list.html'
    context_object_name = 'exchange_rates'
    paginate_by = 50
    ordering = ['-effective_date', 'from_currency', 'to_currency']

    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        from .filters import ExchangeRateFilter
        
        queryset = ExchangeRate.objects.select_related(
            'valuation_period', 'from_currency', 'to_currency'
        ).all()
        
        # Get filters from request (which may include session filters)
        filter_params = dict(self.request.GET.items())
        filter_set = ExchangeRateFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('-effective_date', 'from_currency', 'to_currency')
        
        return filtered_queryset

    def get_context_data(self, **kwargs):
        from .filters import ExchangeRateFilter
        
        context = super().get_context_data(**kwargs)
        context['title'] = 'Exchange Rates'
        
        # Add filter form to context with current filter values
        queryset = ExchangeRate.objects.select_related(
            'valuation_period', 'from_currency', 'to_currency'
        ).all()
        filter_params = dict(self.request.GET.items())
        context['filter'] = ExchangeRateFilter(filter_params, queryset=queryset)
        
        # Keep for backward compatibility
        context['valuation_periods'] = ValuationPeriod.objects.filter(is_active=True).order_by('-year', '-quarter', '-month')
        
        return context


class ExchangeRateDetailView(LoginRequiredMixin, DetailView):
    """Detail view for a specific exchange rate"""
    model = ExchangeRate
    template_name = 'pages/core/staging/exchange_rate_detail.html'
    context_object_name = 'exchange_rate'
    pk_url_kwarg = 'pk'


class ExchangeRateCreateView(FilterSessionMixin, LoginRequiredMixin, CreateView):
    """Create new exchange rate"""
    model = ExchangeRate
    form_class = ExchangeRateForm
    template_name = 'pages/core/staging/forms/exchange_rate_form.html'
    success_url = reverse_lazy('staging:exchange_rates')

    def form_valid(self, form):
        exchange_rate = form.save(commit=False)
        exchange_rate.created_by = self.request.user
        exchange_rate.save()
        messages.success(self.request, 'Exchange rate created successfully')
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ExchangeRateUpdateView(FilterSessionMixin, LoginRequiredMixin, UpdateView):
    """Update existing exchange rate"""
    model = ExchangeRate
    form_class = ExchangeRateForm
    template_name = 'pages/core/staging/forms/exchange_rate_form.html'
    success_url = reverse_lazy('staging:exchange_rates')

    def form_valid(self, form):
        exchange_rate = form.save(commit=False)
        exchange_rate.updated_by = self.request.user
        exchange_rate.save()
        messages.success(self.request, 'Exchange rate updated successfully')
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ============================================================================
# LINE OF BUSINESS VIEWS
# ============================================================================

class LineOfBusinessTemplateView(LoginRequiredMixin, TemplateView):
    """Main template view for Lines of Business"""
    template_name = 'pages/core/staging/lines_of_business.html'


class LineOfBusinessListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List all lines of business with search and filtering using django-filter"""
    model = LineOfBusiness
    template_name = "pages/core/staging/partials/lines_of_business_list.html"
    context_object_name = "lines_of_business"
    paginate_by = 50

    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        from .filters import LineOfBusinessFilter
        
        queryset = LineOfBusiness.objects.all()
        
        # Get filters from request (which may include session filters)
        filter_params = dict(self.request.GET.items())
        filter_set = LineOfBusinessFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('code')
        
        return filtered_queryset

    def get_context_data(self, **kwargs):
        from .filters import LineOfBusinessFilter
        
        context = super().get_context_data(**kwargs)
        context['title'] = 'Lines of Business'
        
        # Add filter form to context with current filter values
        queryset = LineOfBusiness.objects.all()
        filter_params = dict(self.request.GET.items())
        context['filter'] = LineOfBusinessFilter(filter_params, queryset=queryset)
        
        return context


class LineOfBusinessDetailView(LoginRequiredMixin, DetailView):
    """Detail view for a specific line of business"""
    model = LineOfBusiness
    template_name = 'pages/core/staging/line_of_business_detail.html'
    context_object_name = 'line_of_business'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['ifrs4_balances'] = self.object.ifrs4balances_set.all()
        return context


class LineOfBusinessCreateView(FilterSessionMixin, LoginRequiredMixin, CreateView):
    """Create new line of business"""
    model = LineOfBusiness
    form_class = LineOfBusinessForm
    template_name = 'pages/core/staging/forms/line_of_business_form.html'
    success_url = reverse_lazy('staging:lines_of_business')

    def form_valid(self, form):
        line_of_business = form.save(commit=False)
        line_of_business.created_by = self.request.user
        line_of_business.save()
        form.save_m2m()
        messages.success(self.request, 'Line of Business created successfully')
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class LineOfBusinessUpdateView(FilterSessionMixin, LoginRequiredMixin, UpdateView):
    """Update existing line of business"""
    model = LineOfBusiness
    form_class = LineOfBusinessForm
    template_name = 'pages/core/staging/forms/line_of_business_form.html'
    success_url = reverse_lazy('staging:lines_of_business')

    def form_valid(self, form):
        line_of_business = form.save(commit=False)
        line_of_business.updated_by = self.request.user
        line_of_business.save()
        form.save_m2m()
        messages.success(self.request, 'Line of Business updated successfully')
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ============================================================================
# IFRS4 BALANCE VIEWS
# ============================================================================

class IFRS4BalanceTemplateView(LoginRequiredMixin, TemplateView):
    """Main template view for IFRS4 Balances"""
    template_name = 'pages/core/staging/ifrs4_balances.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['periods'] = ValuationPeriod.objects.all()
        context['lines_of_business'] = LineOfBusiness.objects.filter(is_active=True)
        return context


class IFRS4BalanceListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List all IFRS4 balances with search and filtering using django-filter"""
    model = IFRS4Balances
    template_name = 'pages/core/staging/partials/ifrs4_balances_list.html'
    context_object_name = 'balances'
    paginate_by = 50
    ordering = ['-created_at']

    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        from .filters import IFRS4BalancesFilter
        
        queryset = IFRS4Balances.objects.select_related(
            'valuation_period', 'line_of_business', 'currency'
        )
        
        # Get filters from request (which may include session filters)
        filter_params = dict(self.request.GET.items())
        filter_set = IFRS4BalancesFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('-created_at')
        
        return filtered_queryset

    def get_context_data(self, **kwargs):
        from .filters import IFRS4BalancesFilter
        
        context = super().get_context_data(**kwargs)
        context['title'] = 'IFRS4 Balances'
        
        # Add filter form to context with current filter values
        queryset = IFRS4Balances.objects.select_related(
            'valuation_period', 'line_of_business', 'currency'
        )
        filter_params = dict(self.request.GET.items())
        context['filter'] = IFRS4BalancesFilter(filter_params, queryset=queryset)
        
        # Keep these for backward compatibility if needed
        context['periods'] = ValuationPeriod.objects.all()
        context['lines_of_business'] = LineOfBusiness.objects.filter(is_active=True)
        
        return context


class IFRS4BalanceDetailView(LoginRequiredMixin, DetailView):
    """Detail view for a specific IFRS4 balance"""
    model = IFRS4Balances
    template_name = 'pages/core/staging/ifrs4_balance_detail.html'
    context_object_name = 'balance'
    pk_url_kwarg = 'pk'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        balance = self.object

        # Get related financial ratios
        financial_ratios = FinancialRatios.objects.filter(
            ifrs4_balance=balance
        ).first()

        context.update({
            'financial_ratios': financial_ratios,
        })

        return context


class IFRS4BalanceCreateView(FilterSessionMixin, LoginRequiredMixin, CreateView):
    """Create new IFRS4 balance"""
    model = IFRS4Balances
    form_class = IFRS4BalancesForm
    template_name = 'pages/core/staging/forms/ifrs4_balance_form.html'
    success_url = reverse_lazy('staging:ifrs4_balances')

    def form_valid(self, form):
        ifrs4_balance = form.save(commit=False)
        ifrs4_balance.created_by = self.request.user
        ifrs4_balance.save()
        form.save_m2m()
        messages.success(
            self.request,
            f'IFRS4 Balance created successfully for {ifrs4_balance.line_of_business.name}'
        )
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class IFRS4BalanceUpdateView(FilterSessionMixin, LoginRequiredMixin, UpdateView):
    """Update existing IFRS4 balance"""
    model = IFRS4Balances
    form_class = IFRS4BalancesForm
    template_name = 'pages/core/staging/forms/ifrs4_balance_form.html'
    success_url = reverse_lazy('staging:ifrs4_balances')

    def form_valid(self, form):
        ifrs4_balance = form.save(commit=False)
        ifrs4_balance.updated_by = self.request.user
        ifrs4_balance.save()
        form.save_m2m()
        messages.success(
            self.request,
            f'IFRS4 Balance updated successfully for {ifrs4_balance.line_of_business.name}'
        )
        response = HttpResponse(status=204)
        # Preserve filters in redirect
        redirect_url = self.get_redirect_url_with_filters(str(self.success_url))
        response['HX-Redirect'] = redirect_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ============================================================================
# EXPORT VIEWS
# ============================================================================

class ExportListView(FilterSessionMixin, LoginRequiredMixin, View):
    """Base export view for list views that respects filters"""
    resource_class = None
    filter_class = None
    queryset = None
    filename_prefix = None
    
    def get(self, request, *args, **kwargs):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment
            from openpyxl.utils import get_column_letter
        except ImportError:
            messages.error(request, "Excel export requires openpyxl library. Please install it.")
            return HttpResponse("Excel export requires openpyxl library.", status=500)
        
        # Merge request and session filters (same as list view)
        merged_filters = self.merge_request_and_session_filters()
        
        # Get filtered queryset using the same filter logic as list view
        if self.queryset is None:
            queryset = self.get_queryset()
        else:
            queryset = self.queryset
        
        # Apply filters if filter_class is provided
        if self.filter_class:
            # Use merged filters directly, fallback to request.GET if no merged filters
            if merged_filters:
                filter_params = dict(merged_filters)
            else:
                filter_params = dict(request.GET.items())
            # Remove pagination and ordering params
            filter_params.pop('page', None)
            filter_params.pop('o', None)
            filter_params.pop('clear', None)
            filter_set = self.filter_class(filter_params, queryset=queryset)
            queryset = filter_set.qs
        
        # Get resource class
        if self.resource_class is None:
            messages.error(request, "Export resource class not defined")
            return HttpResponse("Export resource class not defined", status=500)
        
        resource = self.resource_class()
        
        # Export to dataset
        dataset = resource.export(queryset)
        
        # Create Excel workbook
        wb = Workbook()
        ws = wb.active
        
        # Get export fields from resource Meta
        meta = resource._meta
        if hasattr(meta, 'export_order') and meta.export_order:
            headers = list(meta.export_order)
        elif hasattr(meta, 'fields') and meta.fields:
            headers = list(meta.fields)
        else:
            headers = dataset.headers if hasattr(dataset, 'headers') and dataset.headers else []
        
        # Write headers with styling
        header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF")
        header_alignment = Alignment(horizontal="center", vertical="center")
        
        for col_num, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_num, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_alignment
        
        # Write data rows
        for row_num, row_data in enumerate(dataset, 2):
            for col_num, value in enumerate(row_data, 1):
                if col_num <= len(headers):
                    ws.cell(row=row_num, column=col_num, value=value)
        
        # Auto-adjust column widths
        for col_num in range(1, len(headers) + 1):
            col_letter = get_column_letter(col_num)
            ws.column_dimensions[col_letter].width = 20
        
        # Save to BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        # Generate filename
        filename_prefix = self.filename_prefix or 'export'
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"{filename_prefix}_{timestamp}.xlsx"
        
        # Create response
        response = HttpResponse(
            output.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        return response
    
    def get_queryset(self):
        """Override in subclasses to provide queryset"""
        return self.queryset


class ExportValuationPeriodListView(ExportListView):
    """Export filtered valuation periods"""
    resource_class = ValuationPeriodResource
    filter_class = None  # Will be set in get
    filename_prefix = 'valuation_periods'
    
    def get_session_key(self):
        """Use the same session key as ValuationPeriodListView"""
        return 'filters_ValuationPeriodListView'
    
    def get_queryset(self):
        from .filters import ValuationPeriodFilter
        self.filter_class = ValuationPeriodFilter
        return ValuationPeriod.objects.all()


class ExportCurrencyListView(ExportListView):
    """Export filtered currencies"""
    resource_class = CurrencyResource
    filter_class = None
    filename_prefix = 'currencies'
    
    def get_session_key(self):
        """Use the same session key as CurrencyListView"""
        return 'filters_CurrencyListView'
    
    def get_queryset(self):
        from .filters import CurrencyFilter
        self.filter_class = CurrencyFilter
        return Currency.objects.all()


class ExportExchangeRateListView(ExportListView):
    """Export filtered exchange rates"""
    resource_class = ExchangeRateResource
    filter_class = None
    filename_prefix = 'exchange_rates'
    
    def get_session_key(self):
        """Use the same session key as ExchangeRateListView"""
        return 'filters_ExchangeRateListView'
    
    def get_queryset(self):
        from .filters import ExchangeRateFilter
        self.filter_class = ExchangeRateFilter
        return ExchangeRate.objects.select_related('valuation_period', 'from_currency', 'to_currency')


class ExportLineOfBusinessListView(ExportListView):
    """Export filtered lines of business"""
    resource_class = LineOfBusinessResource
    filter_class = None
    filename_prefix = 'lines_of_business'
    
    def get_session_key(self):
        """Use the same session key as LineOfBusinessListView"""
        return 'filters_LineOfBusinessListView'
    
    def get_queryset(self):
        from .filters import LineOfBusinessFilter
        self.filter_class = LineOfBusinessFilter
        return LineOfBusiness.objects.all()


class ExportIFRS4BalanceListView(ExportListView):
    """Export filtered IFRS4 balances"""
    resource_class = IFRS4BalancesResource
    filter_class = None
    filename_prefix = 'ifrs4_balances'
    
    def get_session_key(self):
        """Use the same session key as IFRS4BalanceListView"""
        return 'filters_IFRS4BalanceListView'
    
    def get_queryset(self):
        from .filters import IFRS4BalancesFilter
        self.filter_class = IFRS4BalancesFilter
        return IFRS4Balances.objects.select_related(
            'valuation_period', 'line_of_business', 'currency'
        )


class ExportImportSessionListView(ExportListView):
    """Export filtered import sessions"""
    resource_class = None  # Import sessions don't have a resource, we'll create a simple export
    filter_class = None
    filename_prefix = 'import_sessions'
    
    def get_session_key(self):
        """Use the same session key as ImportSessionListView"""
        return 'filters_ImportSessionListView'
    
    def get(self, request, *args, **kwargs):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment
            from openpyxl.utils import get_column_letter
        except ImportError:
            messages.error(request, "Excel export requires openpyxl library. Please install it.")
            return HttpResponse("Excel export requires openpyxl library.", status=500)
        
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Get filtered queryset
        from .filters import ImportSessionFilter
        queryset = StagingImportSession.objects.select_related('created_by')
        # Use merged filters directly, fallback to request.GET if no merged filters
        if merged_filters:
            filter_params = dict(merged_filters)
        else:
            filter_params = dict(request.GET.items())
        filter_params.pop('page', None)
        filter_params.pop('o', None)
        filter_params.pop('clear', None)
        filter_set = ImportSessionFilter(filter_params, queryset=queryset)
        queryset = filter_set.qs
        
        # Create Excel workbook
        wb = Workbook()
        ws = wb.active
        
        # Headers
        headers = [
            'File Name', 'Resource Type', 'Session Type', 'Status',
            'Total Rows', 'Created', 'Updated', 'Skipped', 'Error Count',
            'Start Time', 'End Time', 'Created By', 'Error Message'
        ]
        
        # Write headers with styling
        header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF")
        header_alignment = Alignment(horizontal="center", vertical="center")
        
        for col_num, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_num, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_alignment
        
        # Write data rows
        for row_num, session in enumerate(queryset, 2):
            ws.cell(row=row_num, column=1, value=session.file_name or '')
            ws.cell(row=row_num, column=2, value=session.get_resource_type_display() if hasattr(session, 'get_resource_type_display') else str(session.resource_type))
            ws.cell(row=row_num, column=3, value=session.get_session_type_display() if hasattr(session, 'get_session_type_display') else str(session.session_type))
            ws.cell(row=row_num, column=4, value=session.get_status_display() if hasattr(session, 'get_status_display') else str(session.status))
            ws.cell(row=row_num, column=5, value=session.total_rows or 0)
            ws.cell(row=row_num, column=6, value=session.created_count or 0)
            ws.cell(row=row_num, column=7, value=session.updated_count or 0)
            ws.cell(row=row_num, column=8, value=session.skipped_count or 0)
            ws.cell(row=row_num, column=9, value=session.error_count or 0)
            ws.cell(row=row_num, column=10, value=session.start_time.strftime('%Y-%m-%d %H:%M:%S') if session.start_time else '')
            ws.cell(row=row_num, column=11, value=session.end_time.strftime('%Y-%m-%d %H:%M:%S') if session.end_time else '')
            ws.cell(row=row_num, column=12, value=str(session.created_by) if session.created_by else '')
            ws.cell(row=row_num, column=13, value=session.error_message or '')
        
        # Auto-adjust column widths
        for col_num in range(1, len(headers) + 1):
            col_letter = get_column_letter(col_num)
            ws.column_dimensions[col_letter].width = 20
        
        # Save to BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        # Generate filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"import_sessions_{timestamp}.xlsx"
        
        # Create response
        response = HttpResponse(
            output.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        return response


# ============================================================================
# CALCULATION VIEWS
# ============================================================================

class RunCalculationView(LoginRequiredMixin, View):
    """Run IFRS 17 calculation for a period"""
    
    def post(self, request, period_id):
        period = get_object_or_404(ValuationPeriod, id=period_id)
        
        try:
            # Get month from request if provided
            month = request.POST.get('month')
            if month:
                try:
                    month = int(month)
                    if 1 <= month <= 12:
                        period.month = month
                    else:
                        messages.warning(request, f"Invalid month value: {month}. Must be between 1 and 12.")
                except ValueError:
                    messages.warning(request, f"Invalid month value: {month}. Must be a number.")
            
            # Get active configuration and store as JSON
            config = IFRS17CalculationConfig.get_active_config()
            if config:
                # Serialize configuration to JSON
                config_data = {
                    'id': str(config.id),
                    'name': config.name,
                    'is_active': config.is_active,
                    'effective_date': config.effective_date.isoformat() if config.effective_date else None,
                    'expiry_date': config.expiry_date.isoformat() if config.expiry_date else None,
                    'profitable_threshold': str(config.profitable_threshold),
                    'marginal_threshold': str(config.marginal_threshold),
                    'risk_adjustment_method': config.risk_adjustment_method,
                    'risk_adjustment_percentage': str(config.risk_adjustment_percentage),
                    'risk_adjustment_confidence_level': str(config.risk_adjustment_confidence_level),
                    'cost_of_capital_rate': str(config.cost_of_capital_rate),
                    'lic_calculation_method': config.lic_calculation_method,
                    'apply_discounting': config.apply_discounting,
                    'discount_rate_source': config.discount_rate_source,
                    'default_discount_rate': str(config.default_discount_rate),
                    'notes': config.notes,
                    'created_at': config.created_at.isoformat() if config.created_at else None,
                    'updated_at': config.updated_at.isoformat() if config.updated_at else None,
                }
                period.configuration_json = config_data
            
            # Save period with month and configuration
            period.save()
            
            # Delete existing cohorts for this valuation period before running calculation
            deleted_count = Cohort.objects.filter(
                inception_year=period.year,
                inception_quarter=period.quarter
            ).delete()[0]
            
            if deleted_count > 0:
                messages.info(
                    request,
                    f"Deleted {deleted_count} existing cohort(s) for this period before running calculation."
                )
            
            # Initialize calculation service
            calc_service = IFRS17CalculationService(period)

            # Run calculation
            results = calc_service.run_full_calculation()

            if results['success']:
                messages.success(
                    request,
                    f"Calculation completed successfully. "
                    f"Created {results['cohorts_created']} cohorts, "
                    f"calculated {results['lic_calculated']} LIC and "
                    f"{results['lrc_calculated']} LRC records."
                )
            else:
                messages.error(
                    request,
                    f"Calculation completed with errors: {', '.join(results['errors'])}"
                )

            # Show warnings if any
            for warning in results.get('warnings', []):
                messages.warning(request, warning)

        except Exception as e:
            messages.error(request, f"Error running calculation: {str(e)}")

        return redirect('staging:valuation_period_detail', pk=period_id)


class ValidateDataView(LoginRequiredMixin, DetailView):
    """Validate IFRS 4 data for a period"""
    model = ValuationPeriod
    template_name = 'pages/core/staging/validation_results.html'
    context_object_name = 'period'
    pk_url_kwarg = 'period_id'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        period = self.object

        # Get validation results
        validation_results = ValidationService.validate_ifrs4_data(period)

        # Parse validation results structure
        if isinstance(validation_results, dict):
            results_list = validation_results.get('results', [])
            summary = validation_results.get('summary', {})
        elif isinstance(validation_results, list):
            results_list = validation_results
            # Calculate summary from results
            passed = sum(1 for r in results_list if r.get('status') == 'passed')
            warnings = sum(1 for r in results_list if r.get('status') == 'warning')
            failed = sum(1 for r in results_list if r.get('status') == 'failed')
            total = len(results_list)
            summary = {
                'passed_count': passed,
                'warning_count': warnings,
                'failed_count': failed,
                'score': (passed / total * 100) if total > 0 else 0
            }
        else:
            results_list = []
            summary = {'passed_count': 0, 'warning_count': 0, 'failed_count': 0, 'score': 0}

        context.update({
            'validation_results': results_list,
            'validation_summary': summary,
            'period_id': period.id,
        })

        return context


# ============================================================================
# DATA IMPORT VIEWS
# ============================================================================

class ImportDataView(LoginRequiredMixin, TemplateView):
    """Import IFRS 4 data"""
    template_name = 'pages/core/staging/import_data.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['periods'] = ValuationPeriod.objects.all()
        return context
    
    def post(self, request, *args, **kwargs):
        period_id = request.POST.get('period_id')
        period = get_object_or_404(ValuationPeriod, id=period_id)

        if 'csv_file' in request.FILES:
            # Import from CSV
            csv_file = request.FILES['csv_file']

            # Save temporarily
            with tempfile.NamedTemporaryFile(delete=False, suffix='.csv') as tmp_file:
                for chunk in csv_file.chunks():
                    tmp_file.write(chunk)
                tmp_path = tmp_file.name

            # Import data
            results = DataImportService.import_from_csv(period, tmp_path)

            messages.success(
                request,
                f"Imported {results['imported']} records"
            )

            if results['errors']:
                for error in results['errors']:
                    messages.error(request, error)

        return redirect('staging:valuation_period_detail', pk=period_id)


# ============================================================================
# IMPORT CENTER VIEWS
# ============================================================================

# Resource mapping for import center
RESOURCE_MAP = {
    'line_of_business': {
        'resource': LineOfBusinessResource,
        'name': 'Line of Business',
        'description': 'Import lines of business data'
    },
    'valuation_period': {
        'resource': ValuationPeriodResource,
        'name': 'Valuation Period',
        'description': 'Import valuation periods'
    },
    'ifrs4_balances': {
        'resource': IFRS4BalancesResource,
        'name': 'IFRS4 Balances',
        'description': 'Import IFRS4 balance data'
    },
    'financial_ratios': {
        'resource': FinancialRatiosResource,
        'name': 'Financial Ratios',
        'description': 'Import financial ratios'
    },
    'cohort': {
        'resource': CohortResource,
        'name': 'Cohort',
        'description': 'Import cohort data'
    },
    'lic': {
        'resource': LiabilityForIncurredClaimsResource,
        'name': 'Liability for Incurred Claims (LIC)',
        'description': 'Import LIC data'
    },
    'lrc': {
        'resource': LiabilityForRemainingCoverageResource,
        'name': 'Liability for Remaining Coverage (LRC)',
        'description': 'Import LRC data'
    },
    'income_statement': {
        'resource': IFRS17IncomeStatementResource,
        'name': 'IFRS17 Income Statement',
        'description': 'Import income statement data'
    },
    'currency': {
        'resource': CurrencyResource,
        'name': 'Currency',
        'description': 'Import currency master data'
    },
    'exchange_rate': {
        'resource': ExchangeRateResource,
        'name': 'Exchange Rate',
        'description': 'Import exchange rate data'
    },
}


class ImportCenterView(LoginRequiredMixin, TemplateView):
    """Import Center - Main template view for import sessions"""
    template_name = 'pages/core/staging/import_center.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['resources'] = RESOURCE_MAP
        context['status_choices'] = StagingImportSession.STATUS_CHOICES
        context['resource_type_choices'] = StagingImportSession.RESOURCE_TYPE_CHOICES
        return context


class ImportSessionListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List view for import sessions with HTMX support using django-filter"""
    model = StagingImportSession
    template_name = 'pages/core/staging/partials/import_session_list.html'
    context_object_name = 'import_sessions'
    paginate_by = 50
    ordering = ['-start_time']
    
    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)
    
    def get_queryset(self):
        from .filters import ImportSessionFilter
        
        queryset = super().get_queryset().select_related('created_by')
        
        # Get filters from request (which may include session filters)
        filter_params = dict(self.request.GET.items())
        filter_set = ImportSessionFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('-start_time')
        
        return filtered_queryset
    
    def get_context_data(self, **kwargs):
        from .filters import ImportSessionFilter
        
        context = super().get_context_data(**kwargs)
        
        # Add filter form to context with current filter values
        queryset = StagingImportSession.objects.select_related('created_by')
        filter_params = dict(self.request.GET.items())
        context['filter'] = ImportSessionFilter(filter_params, queryset=queryset)
        
        # Add choices for backward compatibility
        context['status_choices'] = StagingImportSession.STATUS_CHOICES
        context['resource_type_choices'] = StagingImportSession.RESOURCE_TYPE_CHOICES
        
        return context


class ImportSessionDetailView(LoginRequiredMixin, DetailView):
    """Detail view for an import session"""
    model = StagingImportSession
    template_name = 'pages/core/staging/import_session_detail.html'
    context_object_name = 'import_session'
    pk_url_kwarg = 'pk'


class NewImportSessionView(LoginRequiredMixin, TemplateView):
    """View for creating a new import session"""
    template_name = 'pages/core/staging/new_import_session.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['resources'] = RESOURCE_MAP
        return context


class ImportPreviewView(LoginRequiredMixin, View):
    """Preview import (dry run) to show what will be imported"""
    
    def post(self, request, *args, **kwargs):
        import_session = None
        try:
            # Get resource type
            resource_type = request.POST.get('resource_type')
            if not resource_type or resource_type not in RESOURCE_MAP:
                return JsonResponse({
                    'success': False,
                    'error': 'Invalid resource type'
                }, status=400)
            
            # Get uploaded file
            if 'file' not in request.FILES:
                return JsonResponse({
                    'success': False,
                    'error': 'No file uploaded'
                }, status=400)
            
            uploaded_file = request.FILES['file']
            
            # Validate file extension
            allowed_extensions = ['.xlsx', '.xls', '.csv']
            ext = os.path.splitext(uploaded_file.name)[1].lower()
            if ext not in allowed_extensions:
                return JsonResponse({
                    'success': False,
                    'error': f'Invalid file format. Allowed: {", ".join(allowed_extensions)}'
                }, status=400)
            
            # Create import session record
            import_session = StagingImportSession.objects.create(
                session_type='PREVIEW',
                resource_type=resource_type,
                file_name=uploaded_file.name,
                file_size=uploaded_file.size,
                status='IN_PROGRESS',
                created_by=request.user,
                start_time=timezone.now()
            )
            
            # Read file data
            try:
                # Reset file pointer to beginning
                uploaded_file.seek(0)
                file_content = uploaded_file.read()
                
                if ext in ['.xlsx', '.xls']:
                    dataset = tablib.Dataset().load(file_content, format='xlsx')
                else:  # CSV
                    dataset = tablib.Dataset().load(file_content.decode('utf-8'), format='csv')
                
                # Ensure dataset has headers
                if not dataset.headers:
                    import_session.status = 'FAILED'
                    import_session.error_message = 'File has no headers. Please ensure the first row contains column names.'
                    import_session.end_time = timezone.now()
                    import_session.save()
                    return JsonResponse({
                        'success': False,
                        'error': 'File has no headers. Please ensure the first row contains column names.'
                    }, status=400)
                
            except Exception as e:
                import_session.status = 'FAILED'
                import_session.error_message = f'Error reading file: {str(e)}'
                import_session.end_time = timezone.now()
                import_session.save()
                return JsonResponse({
                    'success': False,
                    'error': f'Error reading file: {str(e)}'
                }, status=400)
            
            import_session.total_rows = len(dataset)
            import_session.save()
            
            # Get resource class
            resource_class = RESOURCE_MAP[resource_type]['resource']
            resource = resource_class()
            
            # Perform dry run
            result = resource.import_data(dataset, dry_run=True, user=request.user, raise_errors=False)
            
            # Format errors - collect all types of errors
            errors = []
            error_count = 0
            
            # Collect row errors (import errors)
            if result.has_errors():
                for row_number, row_errors in result.row_errors():
                    for error in row_errors:
                        errors.append({
                            'row': row_number + 1,
                            'error': str(error.error),
                            'field': getattr(error, 'field', None)
                        })
                        error_count += 1
            
            # Collect validation errors
            if hasattr(result, 'has_validation_errors') and result.has_validation_errors():
                if hasattr(result, 'invalid_rows'):
                    for row in result.invalid_rows:
                        row_num = getattr(row, 'number', None) or getattr(row, 'row', None)
                        if row_num is not None:
                            error_msg = getattr(row, 'error', None) or 'Validation error'
                            errors.append({
                                'row': row_num + 1,
                                'error': str(error_msg),
                                'field': getattr(row, 'field', None)
                            })
                            error_count += 1
            
            # Also check for invalid rows in the result
            if hasattr(result, 'invalid_rows') and result.invalid_rows:
                for invalid_row in result.invalid_rows:
                    row_num = getattr(invalid_row, 'number', None) or getattr(invalid_row, 'row', None)
                    if row_num is not None:
                        # Check if we already added this row's errors
                        existing_errors = [e for e in errors if e['row'] == row_num + 1]
                        if not existing_errors:
                            error_msg = getattr(invalid_row, 'error', None) or 'Validation error'
                            errors.append({
                                'row': row_num + 1,
                                'error': str(error_msg),
                                'field': getattr(invalid_row, 'field', None)
                            })
                            error_count += 1
            
            # Get totals - check both result.totals and result.diff
            totals = {}
            if hasattr(result, 'totals'):
                totals = result.totals
            elif hasattr(result, 'diff'):
                # Count new and update from diff
                diff = result.diff
                totals['new'] = len([d for d in diff if d[0] == 'new'])
                totals['update'] = len([d for d in diff if d[0] == 'update'])
                totals['skip'] = len([d for d in diff if d[0] == 'skip'])
                totals['delete'] = len([d for d in diff if d[0] == 'delete'])
            
            # Log for debugging
            import logging
            logger = logging.getLogger(__name__)
            logger.info(f"Import preview for {resource_type}: totals={totals}, errors={len(errors)}, error_count={error_count}, dataset_rows={len(dataset)}, headers={dataset.headers if hasattr(dataset, 'headers') else 'None'}")
            
            # Format preview data
            preview_data = self._format_preview_data(dataset, result, max_rows=10)
            
            # Update import session - use error_count if available, otherwise len(errors)
            final_error_count = error_count if error_count > 0 else len(errors)
            import_session.status = 'PREVIEW' if final_error_count == 0 else 'FAILED'
            import_session.error_count = final_error_count
            import_session.error_details = errors
            import_session.created_count = totals.get('new', 0)
            import_session.updated_count = totals.get('update', 0)
            import_session.skipped_count = totals.get('skip', 0)
            import_session.preview_data = preview_data
            import_session.end_time = timezone.now()
            import_session.save()
            
            return JsonResponse({
                'success': True,
                'session_id': str(import_session.id),
                'total_rows': len(dataset),
                'errors': errors,
                'error_count': final_error_count,
                'totals': {
                    'new': totals.get('new', 0),
                    'update': totals.get('update', 0),
                    'skip': totals.get('skip', 0),
                    'delete': totals.get('delete', 0),
                },
                'preview_data': preview_data
            })
            
        except Exception as e:
            if import_session:
                import_session.status = 'FAILED'
                import_session.error_message = f'Error during preview: {str(e)}'
                import_session.end_time = timezone.now()
                import_session.save()
            return JsonResponse({
                'success': False,
                'error': f'Error during preview: {str(e)}'
            }, status=500)
    
    def _format_preview_data(self, dataset, result, max_rows=10):
        """Format preview data for display"""
        preview_rows = []
        headers = dataset.headers if hasattr(dataset, 'headers') else []
        
        # Get first few rows
        for i, row in enumerate(dataset[:max_rows]):
            row_data = {}
            if isinstance(row, (list, tuple)):
                for j, header in enumerate(headers):
                    if j < len(row):
                        row_data[header] = row[j]
            elif isinstance(row, dict):
                row_data = row
            
            # Check if row has errors - check both row_errors and invalid_rows
            has_error = False
            error_msg = None
            
            # Check row errors
            if result.has_errors():
                for row_num, row_errors in result.row_errors():
                    if row_num == i:
                        has_error = True
                        error_msg = '; '.join([str(e.error) for e in row_errors])
                        break
            
            # Check invalid rows (validation errors)
            if not has_error and hasattr(result, 'invalid_rows') and result.invalid_rows:
                for invalid_row in result.invalid_rows:
                    row_num = getattr(invalid_row, 'number', None) or getattr(invalid_row, 'row', None)
                    if row_num is not None and row_num == i:
                        has_error = True
                        error_msg = str(getattr(invalid_row, 'error', 'Validation error'))
                        break
            
            preview_rows.append({
                'row_number': i + 1,
                'data': row_data,
                'has_error': has_error,
                'error': error_msg
            })
        
        return {
            'headers': headers,
            'rows': preview_rows,
            'total_rows': len(dataset),
            'showing': min(max_rows, len(dataset))
        }


class ImportCommitView(LoginRequiredMixin, View):
    """Commit the import (actual import)"""
    
    def post(self, request, *args, **kwargs):
        import_session = None
        try:
            # Get resource type
            resource_type = request.POST.get('resource_type')
            if not resource_type or resource_type not in RESOURCE_MAP:
                return JsonResponse({
                    'success': False,
                    'error': 'Invalid resource type'
                }, status=400)
            
            # Get uploaded file
            if 'file' not in request.FILES:
                return JsonResponse({
                    'success': False,
                    'error': 'No file uploaded'
                }, status=400)
            
            uploaded_file = request.FILES['file']
            
            # Validate file extension
            allowed_extensions = ['.xlsx', '.xls', '.csv']
            ext = os.path.splitext(uploaded_file.name)[1].lower()
            if ext not in allowed_extensions:
                return JsonResponse({
                    'success': False,
                    'error': f'Invalid file format. Allowed: {", ".join(allowed_extensions)}'
                }, status=400)
            
            # Create import session record
            import_session = StagingImportSession.objects.create(
                session_type='COMMIT',
                resource_type=resource_type,
                file_name=uploaded_file.name,
                file_size=uploaded_file.size,
                status='IN_PROGRESS',
                created_by=request.user,
                start_time=timezone.now()
            )
            
            # Read file data
            try:
                # Reset file pointer to beginning
                uploaded_file.seek(0)
                file_content = uploaded_file.read()
                
                if ext in ['.xlsx', '.xls']:
                    dataset = tablib.Dataset().load(file_content, format='xlsx')
                else:  # CSV
                    dataset = tablib.Dataset().load(file_content.decode('utf-8'), format='csv')
                
                # Ensure dataset has headers
                if not dataset.headers:
                    import_session.status = 'FAILED'
                    import_session.error_message = 'File has no headers. Please ensure the first row contains column names.'
                    import_session.end_time = timezone.now()
                    import_session.save()
                    return JsonResponse({
                        'success': False,
                        'error': 'File has no headers. Please ensure the first row contains column names.'
                    }, status=400)
                
            except Exception as e:
                import_session.status = 'FAILED'
                import_session.error_message = f'Error reading file: {str(e)}'
                import_session.end_time = timezone.now()
                import_session.save()
                return JsonResponse({
                    'success': False,
                    'error': f'Error reading file: {str(e)}'
                }, status=400)
            
            import_session.total_rows = len(dataset)
            import_session.save()
            
            # Get resource class
            resource_class = RESOURCE_MAP[resource_type]['resource']
            resource = resource_class()
            
            # Perform actual import
            result = resource.import_data(dataset, dry_run=False, user=request.user, raise_errors=False)
            
            # Format errors
            errors = []
            if result.has_errors():
                for row_number, row_errors in result.row_errors():
                    for error in row_errors:
                        errors.append({
                            'row': row_number + 1,
                            'error': str(error.error),
                            'field': getattr(error, 'field', None)
                        })
            
            # Get totals - check both result.totals and result.diff
            totals = {}
            if hasattr(result, 'totals'):
                totals = result.totals
            elif hasattr(result, 'diff'):
                # Count new and update from diff
                diff = result.diff
                totals['new'] = len([d for d in diff if d[0] == 'new'])
                totals['update'] = len([d for d in diff if d[0] == 'update'])
                totals['skip'] = len([d for d in diff if d[0] == 'skip'])
                totals['delete'] = len([d for d in diff if d[0] == 'delete'])
            
            imported_count = totals.get('new', 0) + totals.get('update', 0)
            
            # Log for debugging
            import logging
            logger = logging.getLogger(__name__)
            logger.info(f"Import commit for {resource_type}: totals={totals}, imported={imported_count}, errors={len(errors)}, dataset_rows={len(dataset)}")
            
            # Update import session
            import_session.imported_count = imported_count
            import_session.created_count = totals.get('new', 0)
            import_session.updated_count = totals.get('update', 0)
            import_session.skipped_count = totals.get('skip', 0)
            import_session.error_count = len(errors)
            import_session.error_details = errors
            
            # Set status based on results
            if len(errors) == 0:
                import_session.status = 'SUCCESS'
            elif imported_count > 0:
                import_session.status = 'WARNING'
                import_session.error_message = f'Import completed with {len(errors)} error(s)'
            else:
                import_session.status = 'FAILED'
                import_session.error_message = 'Import failed - no records imported'
            
            import_session.end_time = timezone.now()
            import_session.save()
            
            return JsonResponse({
                'success': True,
                'session_id': str(import_session.id),
                'total_rows': len(dataset),
                'errors': errors,
                'error_count': len(errors),
                'totals': {
                    'new': totals.get('new', 0),
                    'update': totals.get('update', 0),
                    'skip': totals.get('skip', 0),
                    'delete': totals.get('delete', 0),
                },
                'imported_count': imported_count
            })
            
        except Exception as e:
            if import_session:
                import_session.status = 'FAILED'
                import_session.error_message = f'Error during import: {str(e)}'
                import_session.end_time = timezone.now()
                import_session.save()
            return JsonResponse({
                'success': False,
                'error': f'Error during import: {str(e)}'
            }, status=500)


# ============================================================================
# REPORTING VIEWS
# ============================================================================

class ReportsView(LoginRequiredMixin, DetailView):
    """Reports page"""
    model = ValuationPeriod
    template_name = 'pages/core/staging/reports.html'
    context_object_name = 'period'
    pk_url_kwarg = 'period_id'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['period_id'] = self.object.id  # Add period_id for sidebar
        return context


class ExportLICReportView(LoginRequiredMixin, View):
    """Export LIC report to CSV"""
    
    def get(self, request, period_id):
        period = get_object_or_404(ValuationPeriod, id=period_id)
        report_data = ReportingService.generate_lic_report(period)

        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="LIC_Report_{period}.csv"'

        if report_data:
            writer = csv.DictWriter(response, fieldnames=report_data[0].keys())
            writer.writeheader()
            writer.writerows(report_data)

        return response


class ExportLRCReportView(LoginRequiredMixin, View):
    """Export LRC report to CSV"""
    
    def get(self, request, period_id):
        period = get_object_or_404(ValuationPeriod, id=period_id)
        report_data = ReportingService.generate_lrc_report(period)

        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="LRC_Report_{period}.csv"'

        if report_data:
            writer = csv.DictWriter(response, fieldnames=report_data[0].keys())
            writer.writeheader()
            writer.writerows(report_data)

        return response


class ExportIncomeStatementView(LoginRequiredMixin, View):
    """Export income statement to CSV"""
    
    def get(self, request, period_id):
        period = get_object_or_404(ValuationPeriod, id=period_id)
        report_data = ReportingService.generate_income_statement_report(period)

        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="Income_Statement_{period}.csv"'

        if report_data:
            writer = csv.DictWriter(response, fieldnames=report_data[0].keys())
            writer.writeheader()
            writer.writerows(report_data)

        return response


class ReconciliationTemplateView(LoginRequiredMixin, TemplateView):
    """Unified Reconciliation View with tabs for IFRS4, Liability, and Other reconciliations"""
    template_name = 'pages/core/staging/reconciliation.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # Get all valuation periods
        all_periods = ValuationPeriod.objects.all().order_by('-year', '-quarter', '-month')
        context['valuation_periods'] = all_periods
        
        # Auto-select latest period if none is selected
        period_id = self.request.GET.get('period_id') or self.request.session.get('selected_valuation_period_id')
        
        if not period_id and all_periods.exists():
            # Auto-select the latest period
            latest_period = all_periods.first()
            period_id = str(latest_period.id)
            self.request.session['selected_valuation_period_id'] = period_id
        
        if period_id:
            try:
                period = ValuationPeriod.objects.get(id=period_id)
                context['selected_period'] = period
                context['period_id'] = period.id
                
                # Get IFRS4 Input Balances Reconciliation data
                self._get_ifrs4_reconciliation_data(context, period)
                
                # Get Liability Reconciliation data
                self._get_liability_reconciliation_data(context, period)
                
                # Get comprehensive component roll-forward reconciliation
                self._get_component_rollforward_data(context, period)
                
                # Get detailed Analysis of Change (AoC) data
                self._get_analysis_of_change_data(context, period)
                
                # Get Insurance Revenue Reconciliation data
                self._get_insurance_revenue_reconciliation_data(context, period)
                
                # Get comprehensive component roll-forward reconciliation
                self._get_component_rollforward_data(context, period)
                
                # Get detailed Analysis of Change (AoC) data
                self._get_analysis_of_change_data(context, period)
                
                # Get Insurance Revenue Reconciliation data
                self._get_insurance_revenue_reconciliation_data(context, period)
                
            except ValuationPeriod.DoesNotExist:
                pass
        
        return context

    def _get_ifrs4_reconciliation_data(self, context, period):
        """Get IFRS4 Input Balances Reconciliation data"""
        from staging.models import IFRS4Balances
        from django.db.models import Sum
        
        # Get reconciliation data
        reconciliation = ValidationService.reconcile_to_ifrs4(period)

        # Get detailed IFRS 4 balances for breakdown
        ifrs4_breakdown = IFRS4Balances.objects.filter(
            valuation_period=period
        ).aggregate(
            total_upr_opening=Sum('unearned_premium_reserve_opening'),
            total_upr_closing=Sum('unearned_premium_reserve'),
            total_dac_opening=Sum('deferred_acquisition_costs_opening'),
            total_dac_closing=Sum('deferred_acquisition_costs'),
            total_ocr_opening=Sum('outstanding_claims_reserve_opening'),
            total_ocr_closing=Sum('outstanding_claims_reserve'),
            total_ibnr_opening=Sum('ibnr_reserve_opening'),
            total_ibnr_closing=Sum('ibnr_reserve'),
            total_gwp=Sum('gross_written_premium'),
            total_claims_paid=Sum('claims_paid'),
        )
        
        # Calculate computed totals
        total_net_written_premium = sum(
            balance.net_written_premium 
            for balance in IFRS4Balances.objects.filter(valuation_period=period)
        )
        total_claims_incurred = sum(
            balance.claims_incurred 
            for balance in IFRS4Balances.objects.filter(valuation_period=period)
        )
        total_net_commission = sum(
            balance.net_commission 
            for balance in IFRS4Balances.objects.filter(valuation_period=period)
        )

        # Parse reconciliation data structure
        if isinstance(reconciliation, dict):
            summary = reconciliation.get('summary', {})
            # Add breakdown data to summary
            summary.update({
                'upr_opening': float(ifrs4_breakdown.get('total_upr_opening') or 0),
                'upr_closing': float(ifrs4_breakdown.get('total_upr_closing') or 0),
                'dac_opening': float(ifrs4_breakdown.get('total_dac_opening') or 0),
                'dac_closing': float(ifrs4_breakdown.get('total_dac_closing') or 0),
                'ocr_opening': float(ifrs4_breakdown.get('total_ocr_opening') or 0),
                'ocr_closing': float(ifrs4_breakdown.get('total_ocr_closing') or 0),
                'ibnr_opening': float(ifrs4_breakdown.get('total_ibnr_opening') or 0),
                'ibnr_closing': float(ifrs4_breakdown.get('total_ibnr_closing') or 0),
                'gwp': float(ifrs4_breakdown.get('total_gwp') or 0),
                'net_written_premium': float(total_net_written_premium),
                'claims_paid': float(ifrs4_breakdown.get('total_claims_paid') or 0),
                'claims_incurred': float(total_claims_incurred),
                'net_commission': float(total_net_commission),
            })
            
            # Enhance details with balance breakdown
            details = reconciliation.get('details', [])
            balances_by_lob = {}
            for balance in IFRS4Balances.objects.filter(
                valuation_period=period
            ).select_related('line_of_business'):
                balances_by_lob[balance.line_of_business_id] = balance
            
            for detail in details:
                line_of_business = detail.get('line_of_business')
                if line_of_business:
                    lob_id = line_of_business.id if hasattr(line_of_business, 'id') else None
                    balance = balances_by_lob.get(lob_id) if lob_id else None
                    if balance:
                        detail.update({
                            'upr_opening': float(balance.unearned_premium_reserve_opening),
                            'upr_closing': float(balance.unearned_premium_reserve),
                            'dac_opening': float(balance.deferred_acquisition_costs_opening),
                            'dac_closing': float(balance.deferred_acquisition_costs),
                            'ocr_opening': float(balance.outstanding_claims_reserve_opening),
                            'ocr_closing': float(balance.outstanding_claims_reserve),
                            'ibnr_opening': float(balance.ibnr_reserve_opening),
                            'ibnr_closing': float(balance.ibnr_reserve),
                            'gwp': float(balance.gross_written_premium),
                            'net_written_premium': float(balance.net_written_premium),
                            'claims_paid': float(balance.claims_paid),
                            'claims_incurred': float(balance.claims_incurred),
                            'net_commission': float(balance.net_commission),
                        })
            
            context.update({
                'reconciliation_data': summary,
                'reconciliation_details': details,
            })
        else:
            context.update({
                'reconciliation_data': {},
                'reconciliation_details': [],
            })

    def _get_liability_reconciliation_data(self, context, period):
        """Get Liability Reconciliation data with opening/closing balances and movements"""
        from staging.models import IFRS4Balances
        from django.db.models import Sum
        from decimal import Decimal
        
        # Get prior period (for opening balances)
        prior_period = ValuationPeriod.get_prior_period(period) if hasattr(ValuationPeriod, 'get_prior_period') else None
        if not prior_period:
            # Try to find prior period manually
            prior_period = ValuationPeriod.objects.filter(
                year__lt=period.year
            ).order_by('-year', '-quarter', '-month').first()
            if not prior_period:
                # Try same year, previous quarter/month
                if period.quarter:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year,
                        quarter__lt=period.quarter
                    ).order_by('-quarter').first()
                elif period.month:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year,
                        month__lt=period.month
                    ).order_by('-month').first()
        
        # Get current period LRC totals (closing balances)
        lrc_totals = LiabilityForRemainingCoverage.objects.filter(
            valuation_period=period
        ).aggregate(
            total_lrc=Sum('gross_lrc_total'),
            total_upr=Sum('gross_upr'),
            total_dac=Sum('gross_dac'),
            total_loss_comp=Sum('gross_loss_component'),
            total_net_lrc=Sum('net_lrc_total'),
        )
        
        # Get prior period LRC totals (opening balances)
        lrc_opening = {}
        if prior_period:
            lrc_opening = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=prior_period
            ).aggregate(
                total_lrc=Sum('gross_lrc_total'),
                total_upr=Sum('gross_upr'),
                total_dac=Sum('gross_dac'),
                total_loss_comp=Sum('gross_loss_component'),
                total_net_lrc=Sum('net_lrc_total'),
            )
        
        # Get current period LIC totals (closing balances)
        lic_totals = LiabilityForIncurredClaims.objects.filter(
            valuation_period=period
        ).aggregate(
            total_lic=Sum('gross_lic_total'),
            total_ocr=Sum('gross_ocr'),
            total_ibnr=Sum('gross_ibnr'),
            total_best_estimate=Sum('gross_best_estimate'),
            total_risk_adj=Sum('gross_risk_adjustment'),
            total_net_lic=Sum('net_lic_total'),
        )
        
        # Get prior period LIC totals (opening balances)
        lic_opening = {}
        if prior_period:
            lic_opening = LiabilityForIncurredClaims.objects.filter(
                valuation_period=prior_period
            ).aggregate(
                total_lic=Sum('gross_lic_total'),
                total_ocr=Sum('gross_ocr'),
                total_ibnr=Sum('gross_ibnr'),
                total_best_estimate=Sum('gross_best_estimate'),
                total_risk_adj=Sum('gross_risk_adjustment'),
                total_net_lic=Sum('net_lic_total'),
            )
        
        # Get IFRS4 balances for current period
        ifrs4_totals = IFRS4Balances.objects.filter(
            valuation_period=period
        ).aggregate(
            total_upr_opening=Sum('unearned_premium_reserve_opening'),
            total_upr_closing=Sum('unearned_premium_reserve'),
            total_dac_opening=Sum('deferred_acquisition_costs_opening'),
            total_dac_closing=Sum('deferred_acquisition_costs'),
            total_ocr_opening=Sum('outstanding_claims_reserve_opening'),
            total_ocr_closing=Sum('outstanding_claims_reserve'),
            total_ibnr_opening=Sum('ibnr_reserve_opening'),
            total_ibnr_closing=Sum('ibnr_reserve'),
            total_gwp=Sum('gross_written_premium'),
            total_claims_paid=Sum('claims_paid'),
        )
        
        # Get claims incurred (calculated property)
        total_claims_incurred = sum(
            balance.claims_incurred 
            for balance in IFRS4Balances.objects.filter(valuation_period=period)
        )
        
        # Calculate movements
        lrc_opening_total = float(lrc_opening.get('total_lrc') or 0)
        lrc_closing_total = float(lrc_totals.get('total_lrc') or 0)
        lrc_movement = lrc_closing_total - lrc_opening_total
        
        lic_opening_total = float(lic_opening.get('total_lic') or 0)
        lic_closing_total = float(lic_totals.get('total_lic') or 0)
        lic_movement = lic_closing_total - lic_opening_total
        
        # Calculate totals
        total_ifrs17_liabilities = lrc_closing_total + lic_closing_total
        total_ifrs4_liabilities = (
            float(ifrs4_totals.get('total_upr_closing') or 0) +
            float(ifrs4_totals.get('total_ocr_closing') or 0) +
            float(ifrs4_totals.get('total_ibnr_closing') or 0) -
            float(ifrs4_totals.get('total_dac_closing') or 0)
        )
        
        difference = total_ifrs17_liabilities - total_ifrs4_liabilities
        variance_pct = (difference / total_ifrs4_liabilities * 100) if total_ifrs4_liabilities else 0
        
        # Get detailed breakdown by LOB/Cohort with movements
        lrc_details = []
        for lrc in LiabilityForRemainingCoverage.objects.filter(
            valuation_period=period
        ).select_related('cohort', 'cohort__line_of_business', 'currency'):
            # Get opening balance for this cohort from prior period
            opening_lrc = None
            if prior_period:
                try:
                    prior_lrc = LiabilityForRemainingCoverage.objects.get(
                        valuation_period=prior_period,
                        cohort=lrc.cohort,
                        currency=lrc.currency
                    )
                    opening_lrc = float(prior_lrc.gross_lrc_total)
                except LiabilityForRemainingCoverage.DoesNotExist:
                    opening_lrc = 0.0
            else:
                opening_lrc = 0.0
            
            closing_lrc = float(lrc.gross_lrc_total)
            movement_lrc = closing_lrc - opening_lrc
            
            lrc_details.append({
                'cohort': lrc.cohort,
                'lob': lrc.cohort.line_of_business,
                'opening_lrc': opening_lrc,
                'closing_lrc': closing_lrc,
                'movement_lrc': movement_lrc,
                'gross_upr': float(lrc.gross_upr),
                'gross_dac': float(lrc.gross_dac),
                'loss_component': float(lrc.gross_loss_component),
                'net_lrc': float(lrc.net_lrc_total),
                'currency': lrc.currency,
            })
        
        lic_details = []
        for lic in LiabilityForIncurredClaims.objects.filter(
            valuation_period=period
        ).select_related('cohort', 'cohort__line_of_business', 'currency'):
            # Get opening balance for this cohort from prior period
            opening_lic = None
            if prior_period:
                try:
                    prior_lic = LiabilityForIncurredClaims.objects.get(
                        valuation_period=prior_period,
                        cohort=lic.cohort,
                        currency=lic.currency
                    )
                    opening_lic = float(prior_lic.gross_lic_total)
                except LiabilityForIncurredClaims.DoesNotExist:
                    opening_lic = 0.0
            else:
                opening_lic = 0.0
            
            closing_lic = float(lic.gross_lic_total)
            movement_lic = closing_lic - opening_lic
            
            lic_details.append({
                'cohort': lic.cohort,
                'lob': lic.cohort.line_of_business,
                'opening_lic': opening_lic,
                'closing_lic': closing_lic,
                'movement_lic': movement_lic,
                'gross_ocr': float(lic.gross_ocr),
                'gross_ibnr': float(lic.gross_ibnr),
                'best_estimate': float(lic.gross_best_estimate),
                'risk_adjustment': float(lic.gross_risk_adjustment),
                'net_lic': float(lic.net_lic_total),
                'currency': lic.currency,
            })
        
        # Aggregate data by Line of Business for comprehensive reconciliation tables
        from collections import defaultdict
        
        # Get all unique LOBs from both LRC and LIC
        lobs = set()
        for detail in lrc_details:
            lobs.add(detail['lob'])
        for detail in lic_details:
            lobs.add(detail['lob'])
        
        # Build LRC reconciliation by LOB
        lrc_by_lob = defaultdict(lambda: {
            'opening_total': 0.0,
            'opening_upr': 0.0,
            'opening_dac': 0.0,
            'opening_loss_comp': 0.0,
            'closing_total': 0.0,
            'closing_upr': 0.0,
            'closing_dac': 0.0,
            'closing_loss_comp': 0.0,
            'premiums_received': 0.0,
            'upr_released': 0.0,
            'dac_amortized': 0.0,
            'loss_comp_change': 0.0,
        })
        
        # Get IFRS4 data by LOB
        ifrs4_by_lob = defaultdict(lambda: {
            'gwp': 0.0,
            'upr_opening': 0.0,
            'upr_closing': 0.0,
            'dac_opening': 0.0,
            'dac_closing': 0.0,
            'claims_paid': 0.0,
            'acquisition_expenses': 0.0,
        })
        
        for balance in IFRS4Balances.objects.filter(valuation_period=period).select_related('line_of_business'):
            lob = balance.line_of_business
            ifrs4_by_lob[lob]['gwp'] += float(balance.gross_written_premium)
            ifrs4_by_lob[lob]['upr_opening'] += float(balance.unearned_premium_reserve_opening)
            ifrs4_by_lob[lob]['upr_closing'] += float(balance.unearned_premium_reserve)
            ifrs4_by_lob[lob]['dac_opening'] += float(balance.deferred_acquisition_costs_opening)
            ifrs4_by_lob[lob]['dac_closing'] += float(balance.deferred_acquisition_costs)
            ifrs4_by_lob[lob]['claims_paid'] += float(balance.claims_paid)
            ifrs4_by_lob[lob]['acquisition_expenses'] += float(balance.acquisition_expenses)
        
        # Aggregate LRC data by LOB
        for detail in lrc_details:
            lob = detail['lob']
            lrc_by_lob[lob]['opening_total'] += detail['opening_lrc']
            lrc_by_lob[lob]['closing_total'] += detail['closing_lrc']
            lrc_by_lob[lob]['closing_upr'] += detail['gross_upr']
            lrc_by_lob[lob]['closing_dac'] += detail['gross_dac']
            lrc_by_lob[lob]['closing_loss_comp'] += detail['loss_component']
            lrc_by_lob[lob]['premiums_received'] += ifrs4_by_lob.get(lob, {}).get('gwp', 0.0)
            
            # Calculate movements
            upr_opening = ifrs4_by_lob.get(lob, {}).get('upr_opening', 0.0)
            upr_closing = detail['gross_upr']
            lrc_by_lob[lob]['upr_released'] += (upr_opening - upr_closing)
            
            dac_opening = ifrs4_by_lob.get(lob, {}).get('dac_opening', 0.0)
            dac_closing = detail['gross_dac']
            lrc_by_lob[lob]['dac_amortized'] += (dac_opening - dac_closing)
        
        # Get opening LRC data by LOB from prior period
        if prior_period:
            for lrc in LiabilityForRemainingCoverage.objects.filter(
                valuation_period=prior_period
            ).select_related('cohort', 'cohort__line_of_business'):
                lob = lrc.cohort.line_of_business
                if lob in lrc_by_lob:
                    lrc_by_lob[lob]['opening_total'] += float(lrc.gross_lrc_total)
                    lrc_by_lob[lob]['opening_upr'] += float(lrc.gross_upr)
                    lrc_by_lob[lob]['opening_dac'] += float(lrc.gross_dac)
                    lrc_by_lob[lob]['opening_loss_comp'] += float(lrc.gross_loss_component)
        
        # Calculate loss component change by LOB
        for lob in lrc_by_lob:
            lrc_by_lob[lob]['loss_comp_change'] = (
                lrc_by_lob[lob]['closing_loss_comp'] - lrc_by_lob[lob]['opening_loss_comp']
            )
        
        # Build LIC reconciliation by LOB
        lic_by_lob = defaultdict(lambda: {
            'opening_total': 0.0,
            'opening_ocr': 0.0,
            'opening_ibnr': 0.0,
            'opening_best_estimate': 0.0,
            'opening_risk_adj': 0.0,
            'closing_total': 0.0,
            'closing_ocr': 0.0,
            'closing_ibnr': 0.0,
            'closing_best_estimate': 0.0,
            'closing_risk_adj': 0.0,
            'claims_incurred': 0.0,
            'claims_paid': 0.0,
            'ocr_movement': 0.0,
            'ibnr_movement': 0.0,
            'risk_adj_movement': 0.0,
        })
        
        # Aggregate LIC data by LOB
        for detail in lic_details:
            lob = detail['lob']
            lic_by_lob[lob]['opening_total'] += detail['opening_lic']
            lic_by_lob[lob]['closing_total'] += detail['closing_lic']
            lic_by_lob[lob]['closing_ocr'] += detail['gross_ocr']
            lic_by_lob[lob]['closing_ibnr'] += detail['gross_ibnr']
            lic_by_lob[lob]['closing_best_estimate'] += detail['best_estimate']
            lic_by_lob[lob]['closing_risk_adj'] += detail['risk_adjustment']
            lic_by_lob[lob]['claims_paid'] += ifrs4_by_lob.get(lob, {}).get('claims_paid', 0.0)
        
        # Get opening LIC data by LOB from prior period
        if prior_period:
            for lic in LiabilityForIncurredClaims.objects.filter(
                valuation_period=prior_period
            ).select_related('cohort', 'cohort__line_of_business'):
                lob = lic.cohort.line_of_business
                if lob in lic_by_lob:
                    lic_by_lob[lob]['opening_total'] += float(lic.gross_lic_total)
                    lic_by_lob[lob]['opening_ocr'] += float(lic.gross_ocr)
                    lic_by_lob[lob]['opening_ibnr'] += float(lic.gross_ibnr)
                    lic_by_lob[lob]['opening_best_estimate'] += float(lic.gross_best_estimate)
                    lic_by_lob[lob]['opening_risk_adj'] += float(lic.gross_risk_adjustment)
        
        # Calculate movements and claims incurred by LOB
        for balance in IFRS4Balances.objects.filter(valuation_period=period).select_related('line_of_business'):
            lob = balance.line_of_business
            if lob in lic_by_lob:
                # Claims incurred = Claims paid + (OCR closing - OCR opening) + (IBNR closing - IBNR opening)
                ocr_movement = float(balance.outstanding_claims_reserve) - float(balance.outstanding_claims_reserve_opening)
                ibnr_movement = float(balance.ibnr_reserve) - float(balance.ibnr_reserve_opening)
                claims_incurred = float(balance.claims_paid) + ocr_movement + ibnr_movement
                lic_by_lob[lob]['claims_incurred'] += claims_incurred
                lic_by_lob[lob]['ocr_movement'] += ocr_movement
                lic_by_lob[lob]['ibnr_movement'] += ibnr_movement
        
        # Calculate risk adjustment movement
        for lob in lic_by_lob:
            lic_by_lob[lob]['risk_adj_movement'] = (
                lic_by_lob[lob]['closing_risk_adj'] - lic_by_lob[lob]['opening_risk_adj']
            )
        
        # Convert to sorted list format for template
        lrc_reconciliation_by_lob = []
        for lob in sorted(lobs, key=lambda x: x.code):
            lrc_data = lrc_by_lob[lob]
            ifr4_data = ifrs4_by_lob.get(lob, {})
            lrc_reconciliation_by_lob.append({
                'lob': lob,
                'data': lrc_data,
                'ifrs4': ifr4_data,
            })
        
        lic_reconciliation_by_lob = []
        for lob in sorted(lobs, key=lambda x: x.code):
            lic_data = lic_by_lob[lob]
            ifr4_data = ifrs4_by_lob.get(lob, {})
            lic_reconciliation_by_lob.append({
                'lob': lob,
                'data': lic_data,
                'ifrs4': ifr4_data,
            })
        
        context.update({
            'prior_period': prior_period,
            'lrc_totals': {k: float(v or 0) for k, v in lrc_totals.items()},
            'lrc_opening': {k: float(v or 0) for k, v in lrc_opening.items()},
            'lrc_movement': lrc_movement,
            'lic_totals': {k: float(v or 0) for k, v in lic_totals.items()},
            'lic_opening': {k: float(v or 0) for k, v in lic_opening.items()},
            'lic_movement': lic_movement,
            'ifrs4_totals': {k: float(v or 0) for k, v in ifrs4_totals.items()},
            'total_claims_incurred': float(total_claims_incurred),
            'total_ifrs17_liabilities': float(total_ifrs17_liabilities),
            'total_ifrs4_liabilities': float(total_ifrs4_liabilities),
            'difference': float(difference),
            'variance_pct': float(variance_pct),
            'lrc_details': lrc_details,
            'lic_details': lic_details,
            'lrc_reconciliation_by_lob': lrc_reconciliation_by_lob,
            'lic_reconciliation_by_lob': lic_reconciliation_by_lob,
        })

    def _get_other_reconciliation_data(self, context, period):
        """Get Other Reconciliation data"""
        from django.db.models import Sum, Q
        
        # Get Income Statement data
        income_statement_totals = IFRS17IncomeStatement.objects.filter(
            valuation_period=period
        ).aggregate(
            total_revenue=Sum('insurance_revenue'),
            total_expenses=Sum('total_insurance_service_expenses'),
            total_service_result=Sum('insurance_service_result'),
            total_reinsurance_result=Sum('net_reinsurance_result'),
        )
        
        # Get cohorts associated with this valuation period through LIC or LRC
        # Cohorts don't have direct valuation_period, but they're linked through LIC/LRC
        cohorts = Cohort.objects.filter(
            Q(liabilityforincurredclaims__valuation_period=period) |
            Q(liabilityforremainingcoverage__valuation_period=period)
        ).distinct().select_related('line_of_business', 'inception_period').order_by('line_of_business__code', 'inception_period')
        
        context.update({
            'income_statement_totals': {k: float(v or 0) for k, v in income_statement_totals.items()},
            'cohorts': cohorts,
        })

    def _get_component_rollforward_data(self, context, period):
        """Get comprehensive component roll-forward reconciliation data"""
        from django.db.models import Sum
        
        # Get prior period
        prior_period = None
        try:
            prior_period = ValuationPeriod.objects.filter(
                year__lt=period.year
            ).order_by('-year', '-quarter', '-month').first()
            if not prior_period:
                if period.quarter:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year,
                        quarter__lt=period.quarter
                    ).order_by('-quarter').first()
                elif period.month:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year,
                        month__lt=period.month
                    ).order_by('-month').first()
        except:
            pass
        
        # LRC Components - Current Period (Closing)
        lrc_components_closing = LiabilityForRemainingCoverage.objects.filter(
            valuation_period=period
        ).aggregate(
            total_upr=Sum('gross_upr'),
            total_dac=Sum('gross_dac'),
            total_loss_component=Sum('gross_loss_component'),
            total_lrc=Sum('gross_lrc_total'),
        )
        
        # LRC Components - Prior Period (Opening)
        lrc_components_opening = {}
        if prior_period:
            lrc_components_opening = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=prior_period
            ).aggregate(
                total_upr=Sum('gross_upr'),
                total_dac=Sum('gross_dac'),
                total_loss_component=Sum('gross_loss_component'),
                total_lrc=Sum('gross_lrc_total'),
            )
        
        # LIC Components - Current Period (Closing)
        lic_components_closing = LiabilityForIncurredClaims.objects.filter(
            valuation_period=period
        ).aggregate(
            total_ocr=Sum('gross_ocr'),
            total_ibnr=Sum('gross_ibnr'),
            total_best_estimate=Sum('gross_best_estimate'),
            total_risk_adjustment=Sum('gross_risk_adjustment'),
            total_lic=Sum('gross_lic_total'),
        )
        
        # LIC Components - Prior Period (Opening)
        lic_components_opening = {}
        if prior_period:
            lic_components_opening = LiabilityForIncurredClaims.objects.filter(
                valuation_period=prior_period
            ).aggregate(
                total_ocr=Sum('gross_ocr'),
                total_ibnr=Sum('gross_ibnr'),
                total_best_estimate=Sum('gross_best_estimate'),
                total_risk_adjustment=Sum('gross_risk_adjustment'),
                total_lic=Sum('gross_lic_total'),
            )
        
        # Calculate movements for each component
        def calc_movement(closing, opening, key):
            closing_val = float(closing.get(key) or 0)
            opening_val = float(opening.get(key) or 0) if opening else 0.0
            return closing_val - opening_val
        
        lrc_component_movements = {
            'upr': calc_movement(lrc_components_closing, lrc_components_opening, 'total_upr'),
            'dac': calc_movement(lrc_components_closing, lrc_components_opening, 'total_dac'),
            'loss_component': calc_movement(lrc_components_closing, lrc_components_opening, 'total_loss_component'),
            'lrc': calc_movement(lrc_components_closing, lrc_components_opening, 'total_lrc'),
        }
        
        lic_component_movements = {
            'ocr': calc_movement(lic_components_closing, lic_components_opening, 'total_ocr'),
            'ibnr': calc_movement(lic_components_closing, lic_components_opening, 'total_ibnr'),
            'best_estimate': calc_movement(lic_components_closing, lic_components_opening, 'total_best_estimate'),
            'risk_adjustment': calc_movement(lic_components_closing, lic_components_opening, 'total_risk_adjustment'),
            'lic': calc_movement(lic_components_closing, lic_components_opening, 'total_lic'),
        }
        
        context.update({
            'prior_period_for_components': prior_period,
            'lrc_components_closing': {k: float(v or 0) for k, v in lrc_components_closing.items()},
            'lrc_components_opening': {k: float(v or 0) for k, v in lrc_components_opening.items()},
            'lrc_component_movements': lrc_component_movements,
            'lic_components_closing': {k: float(v or 0) for k, v in lic_components_closing.items()},
            'lic_components_opening': {k: float(v or 0) for k, v in lic_components_opening.items()},
            'lic_component_movements': lic_component_movements,
        })

    def _get_analysis_of_change_data(self, context, period):
        """Get detailed Analysis of Change (AoC) reconciliation showing specific movements"""
        from staging.models import IFRS4Balances
        from django.db.models import Sum
        
        # Get prior period
        prior_period = None
        try:
            prior_period = ValuationPeriod.objects.filter(
                year__lt=period.year
            ).order_by('-year', '-quarter', '-month').first()
            if not prior_period:
                if period.quarter:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year,
                        quarter__lt=period.quarter
                    ).order_by('-quarter').first()
                elif period.month:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year,
                        month__lt=period.month
                    ).order_by('-month').first()
        except:
            pass
        
        # Get IFRS4 balances for current and prior periods
        ifrs4_current = IFRS4Balances.objects.filter(valuation_period=period).aggregate(
            total_gwp=Sum('gross_written_premium'),
            total_claims_paid=Sum('claims_paid'),
            total_acquisition_expenses=Sum('acquisition_expenses'),
            total_attributable_expenses=Sum('attributable_expenses'),
            total_upr_opening=Sum('unearned_premium_reserve_opening'),
            total_upr_closing=Sum('unearned_premium_reserve'),
            total_dac_opening=Sum('deferred_acquisition_costs_opening'),
            total_dac_closing=Sum('deferred_acquisition_costs'),
            total_ocr_opening=Sum('outstanding_claims_reserve_opening'),
            total_ocr_closing=Sum('outstanding_claims_reserve'),
            total_ibnr_opening=Sum('ibnr_reserve_opening'),
            total_ibnr_closing=Sum('ibnr_reserve'),
        )
        
        # Calculate claims_incurred from components
        # claims_incurred = claims_paid + (ocr_closing - ocr_opening) + (ibnr_closing - ibnr_opening)
        total_claims_incurred = (
            float(ifrs4_current.get('total_claims_paid') or 0) +
            (float(ifrs4_current.get('total_ocr_closing') or 0) - float(ifrs4_current.get('total_ocr_opening') or 0)) +
            (float(ifrs4_current.get('total_ibnr_closing') or 0) - float(ifrs4_current.get('total_ibnr_opening') or 0))
        )
        ifrs4_current['total_claims_incurred'] = total_claims_incurred
        
        ifrs4_prior = {}
        if prior_period:
            ifrs4_prior = IFRS4Balances.objects.filter(valuation_period=prior_period).aggregate(
                total_upr_opening=Sum('unearned_premium_reserve_opening'),
                total_upr_closing=Sum('unearned_premium_reserve'),
                total_dac_opening=Sum('deferred_acquisition_costs_opening'),
                total_dac_closing=Sum('deferred_acquisition_costs'),
                total_ocr_opening=Sum('outstanding_claims_reserve_opening'),
                total_ocr_closing=Sum('outstanding_claims_reserve'),
                total_ibnr_opening=Sum('ibnr_reserve_opening'),
                total_ibnr_closing=Sum('ibnr_reserve'),
            )
        
        # Get LRC and LIC totals
        lrc_current = LiabilityForRemainingCoverage.objects.filter(
            valuation_period=period
        ).aggregate(total=Sum('gross_lrc_total'))
        
        lrc_prior = {}
        if prior_period:
            lrc_prior = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=prior_period
            ).aggregate(total=Sum('gross_lrc_total'))
        
        lic_current = LiabilityForIncurredClaims.objects.filter(
            valuation_period=period
        ).aggregate(total=Sum('gross_lic_total'))
        
        lic_prior = {}
        if prior_period:
            lic_prior = LiabilityForIncurredClaims.objects.filter(
                valuation_period=prior_period
            ).aggregate(total=Sum('gross_lic_total'))
        
        # Calculate AoC for LRC
        lrc_opening_total = float(lrc_prior.get('total') or 0) if prior_period else 0.0
        lrc_closing_total = float(lrc_current.get('total') or 0)
        
        upr_released = float(ifrs4_current.get('total_upr_opening') or 0) - float(ifrs4_current.get('total_upr_closing') or 0)
        dac_amortized = float(ifrs4_current.get('total_dac_opening') or 0) - float(ifrs4_current.get('total_dac_closing') or 0)
        premium_received = float(ifrs4_current.get('total_gwp') or 0)
        
        # Get loss component change
        lrc_loss_comp_current = LiabilityForRemainingCoverage.objects.filter(
            valuation_period=period
        ).aggregate(total=Sum('gross_loss_component'))
        lrc_loss_comp_prior = {}
        if prior_period:
            lrc_loss_comp_prior = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=prior_period
            ).aggregate(total=Sum('gross_loss_component'))
        loss_component_change = float(lrc_loss_comp_current.get('total') or 0) - float(lrc_loss_comp_prior.get('total') or 0)
        
        # Calculate AoC for LIC
        lic_opening_total = float(lic_prior.get('total') or 0) if prior_period else 0.0
        lic_closing_total = float(lic_current.get('total') or 0)
        
        claims_incurred = float(ifrs4_current.get('total_claims_incurred') or 0)
        claims_paid = float(ifrs4_current.get('total_claims_paid') or 0)
        ocr_movement = float(ifrs4_current.get('total_ocr_closing') or 0) - float(ifrs4_current.get('total_ocr_opening') or 0)
        ibnr_movement = float(ifrs4_current.get('total_ibnr_closing') or 0) - float(ifrs4_current.get('total_ibnr_opening') or 0)
        
        # Risk adjustment change
        lic_ra_current = LiabilityForIncurredClaims.objects.filter(
            valuation_period=period
        ).aggregate(total=Sum('gross_risk_adjustment'))
        lic_ra_prior = {}
        if prior_period:
            lic_ra_prior = LiabilityForIncurredClaims.objects.filter(
                valuation_period=prior_period
            ).aggregate(total=Sum('gross_risk_adjustment'))
        risk_adjustment_change = float(lic_ra_current.get('total') or 0) - float(lic_ra_prior.get('total') or 0)
        
        context.update({
            'prior_period_for_aoc': prior_period,
            'lrc_aoc': {
                'opening_balance': lrc_opening_total,
                'premium_received': premium_received,
                'upr_released': -upr_released,
                'dac_amortized': -dac_amortized,
                'loss_component_change': loss_component_change,
                'closing_balance': lrc_closing_total,
                'calculated_movement': lrc_closing_total - lrc_opening_total,
            },
            'lic_aoc': {
                'opening_balance': lic_opening_total,
                'claims_incurred': claims_incurred,
                'claims_paid': -claims_paid,
                'ocr_movement': ocr_movement,
                'ibnr_movement': ibnr_movement,
                'risk_adjustment_change': risk_adjustment_change,
                'closing_balance': lic_closing_total,
                'calculated_movement': lic_closing_total - lic_opening_total,
            },
        })

    def _get_insurance_revenue_reconciliation_data(self, context, period):
        """Get Insurance Revenue Reconciliation showing breakdown of revenue components"""
        from staging.models import IFRS4Balances, IFRS17IncomeStatement
        from django.db.models import Sum
        
        # Get prior period
        prior_period = None
        try:
            prior_period = ValuationPeriod.objects.filter(
                year__lt=period.year
            ).order_by('-year', '-quarter', '-month').first()
            if not prior_period:
                if period.quarter:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year,
                        quarter__lt=period.quarter
                    ).order_by('-quarter').first()
                elif period.month:
                    prior_period = ValuationPeriod.objects.filter(
                        year=period.year,
                        month__lt=period.month
                    ).order_by('-month').first()
        except:
            pass
        
        # Get Income Statement totals
        income_totals = IFRS17IncomeStatement.objects.filter(
            valuation_period=period
        ).aggregate(
            total_revenue=Sum('insurance_revenue'),
            total_claims=Sum('incurred_claims'),
            total_dac_amortization=Sum('amortization_of_acquisition_costs'),
            total_other_expenses=Sum('other_expenses'),
            total_service_expenses=Sum('total_insurance_service_expenses'),
            total_service_result=Sum('insurance_service_result'),
        )
        
        # Get IFRS4 balances for premium earned calculation
        ifrs4_totals = IFRS4Balances.objects.filter(valuation_period=period).aggregate(
            total_gwp=Sum('gross_written_premium'),
            total_upr_opening=Sum('unearned_premium_reserve_opening'),
            total_upr_closing=Sum('unearned_premium_reserve'),
        )
        
        # Calculate premium earned
        upr_movement = float(ifrs4_totals.get('total_upr_closing') or 0) - float(ifrs4_totals.get('total_upr_opening') or 0)
        premium_earned = float(ifrs4_totals.get('total_gwp') or 0) - upr_movement
        
        # Get LRC data for UPR release calculation
        lrc_current = LiabilityForRemainingCoverage.objects.filter(
            valuation_period=period
        ).aggregate(total_upr=Sum('gross_upr'))
        lrc_prior = {}
        if prior_period:
            lrc_prior = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=prior_period
            ).aggregate(total_upr=Sum('gross_upr'))
        
        upr_released = float(lrc_prior.get('total_upr') or 0) - float(lrc_current.get('total_upr') or 0) if prior_period else 0.0
        
        # Get risk adjustment release (if applicable)
        lic_ra_current = LiabilityForIncurredClaims.objects.filter(
            valuation_period=period
        ).aggregate(total_ra=Sum('gross_risk_adjustment'))
        lic_ra_prior = {}
        if prior_period:
            lic_ra_prior = LiabilityForIncurredClaims.objects.filter(
                valuation_period=prior_period
            ).aggregate(total_ra=Sum('gross_risk_adjustment'))
        
        risk_adj_release = float(lic_ra_prior.get('total_ra') or 0) - float(lic_ra_current.get('total_ra') or 0) if prior_period else 0.0
        if risk_adj_release < 0:
            risk_adj_release = 0.0
        
        dac_amortization = float(income_totals.get('total_dac_amortization') or 0)
        
        context.update({
            'insurance_revenue_reconciliation': {
                'total_insurance_revenue': float(income_totals.get('total_revenue') or 0),
                'premium_earned': premium_earned,
                'upr_released': upr_released,
                'premium_received': float(ifrs4_totals.get('total_gwp') or 0),
                'risk_adjustment_release': risk_adj_release,
                'dac_amortization': dac_amortization,
                'incurred_claims': float(income_totals.get('total_claims') or 0),
                'acquisition_cost_amortization': dac_amortization,
                'other_expenses': float(income_totals.get('total_other_expenses') or 0),
                'total_service_expenses': float(income_totals.get('total_service_expenses') or 0),
                'insurance_service_result': float(income_totals.get('total_service_result') or 0),
            },
        })

    def post(self, request, *args, **kwargs):
        """Handle period selection"""
        period_id = request.POST.get('period_id')
        if period_id:
            request.session['selected_valuation_period_id'] = period_id
            return redirect(f"{request.path}?period_id={period_id}")
        return redirect(request.path)


class ReconciliationReportView(LoginRequiredMixin, DetailView):
    """IFRS 4 to IFRS 17 reconciliation (legacy view - kept for backward compatibility)"""
    model = ValuationPeriod
    template_name = 'pages/core/staging/reconciliation.html'
    context_object_name = 'period'
    pk_url_kwarg = 'period_id'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        period = self.object

        # Get reconciliation data
        reconciliation = ValidationService.reconcile_to_ifrs4(period)

        # Get detailed IFRS 4 balances for breakdown
        from staging.models import IFRS4Balances
        from django.db.models import Sum
        from decimal import Decimal
        
        ifrs4_breakdown = IFRS4Balances.objects.filter(
            valuation_period=period
        ).aggregate(
            total_upr_opening=Sum('unearned_premium_reserve_opening'),
            total_upr_closing=Sum('unearned_premium_reserve'),
            total_dac_opening=Sum('deferred_acquisition_costs_opening'),
            total_dac_closing=Sum('deferred_acquisition_costs'),
            total_ocr_opening=Sum('outstanding_claims_reserve_opening'),
            total_ocr_closing=Sum('outstanding_claims_reserve'),
            total_ibnr_opening=Sum('ibnr_reserve_opening'),
            total_ibnr_closing=Sum('ibnr_reserve'),
            total_gwp=Sum('gross_written_premium'),
            total_claims_paid=Sum('claims_paid'),
        )
        
        # Calculate computed totals
        total_net_written_premium = sum(
            balance.net_written_premium 
            for balance in IFRS4Balances.objects.filter(valuation_period=period)
        )
        total_claims_incurred = sum(
            balance.claims_incurred 
            for balance in IFRS4Balances.objects.filter(valuation_period=period)
        )
        total_net_commission = sum(
            balance.net_commission 
            for balance in IFRS4Balances.objects.filter(valuation_period=period)
        )

        # Parse reconciliation data structure
        if isinstance(reconciliation, dict):
            summary = reconciliation.get('summary', {})
            # Add breakdown data to summary
            summary.update({
                'upr_opening': float(ifrs4_breakdown.get('total_upr_opening') or 0),
                'upr_closing': float(ifrs4_breakdown.get('total_upr_closing') or 0),
                'dac_opening': float(ifrs4_breakdown.get('total_dac_opening') or 0),
                'dac_closing': float(ifrs4_breakdown.get('total_dac_closing') or 0),
                'ocr_opening': float(ifrs4_breakdown.get('total_ocr_opening') or 0),
                'ocr_closing': float(ifrs4_breakdown.get('total_ocr_closing') or 0),
                'ibnr_opening': float(ifrs4_breakdown.get('total_ibnr_opening') or 0),
                'ibnr_closing': float(ifrs4_breakdown.get('total_ibnr_closing') or 0),
                'gwp': float(ifrs4_breakdown.get('total_gwp') or 0),
                'net_written_premium': float(total_net_written_premium),
                'claims_paid': float(ifrs4_breakdown.get('total_claims_paid') or 0),
                'claims_incurred': float(total_claims_incurred),
                'net_commission': float(total_net_commission),
            })
            
            # Enhance details with balance breakdown
            details = reconciliation.get('details', [])
            balances_by_lob = {}
            for balance in IFRS4Balances.objects.filter(
                valuation_period=period
            ).select_related('line_of_business'):
                balances_by_lob[balance.line_of_business_id] = balance
            
            for detail in details:
                line_of_business = detail.get('line_of_business')
                if line_of_business:
                    lob_id = line_of_business.id if hasattr(line_of_business, 'id') else None
                    balance = balances_by_lob.get(lob_id) if lob_id else None
                    if balance:
                        detail.update({
                            'upr_opening': float(balance.unearned_premium_reserve_opening),
                            'upr_closing': float(balance.unearned_premium_reserve),
                            'dac_opening': float(balance.deferred_acquisition_costs_opening),
                            'dac_closing': float(balance.deferred_acquisition_costs),
                            'ocr_opening': float(balance.outstanding_claims_reserve_opening),
                            'ocr_closing': float(balance.outstanding_claims_reserve),
                            'ibnr_opening': float(balance.ibnr_reserve_opening),
                            'ibnr_closing': float(balance.ibnr_reserve),
                            'gwp': float(balance.gross_written_premium),
                            'net_written_premium': float(balance.net_written_premium),
                            'claims_paid': float(balance.claims_paid),
                            'claims_incurred': float(balance.claims_incurred),
                            'net_commission': float(balance.net_commission),
                        })
            
            context.update({
                'reconciliation_data': summary,
                'reconciliation_details': details,
                'period_id': period.id,
                'valuation_periods': ValuationPeriod.objects.all().order_by('-year', '-quarter', '-month'),
                'selected_period': period,
            })
        else:
            # Fallback if reconciliation service returns different structure
            context.update({
                'reconciliation_data': {},
                'reconciliation_details': [],
                'period_id': period.id,
                'valuation_periods': ValuationPeriod.objects.all().order_by('-year', '-quarter', '-month'),
                'selected_period': period,
            })

        return context


class LiabilityReconciliationView(LoginRequiredMixin, TemplateView):
    """Liability Reconciliation - Focus on LRC and LIC"""
    template_name = 'pages/core/staging/liability_reconciliation.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        period_id = self.request.GET.get('period_id') or self.request.session.get('selected_valuation_period_id')
        
        context['valuation_periods'] = ValuationPeriod.objects.all().order_by('-year', '-quarter', '-month')
        
        if period_id:
            try:
                period = ValuationPeriod.objects.get(id=period_id)
                context['selected_period'] = period
                context['period_id'] = period.id
                
                # Get LRC totals
                lrc_totals = LiabilityForRemainingCoverage.objects.filter(
                    valuation_period=period
                ).aggregate(
                    total_lrc=Sum('gross_lrc_total'),
                    total_upr=Sum('gross_upr'),
                    total_dac=Sum('gross_dac'),
                    total_loss_comp=Sum('gross_loss_component'),
                    total_net_lrc=Sum('net_lrc_total'),
                )
                
                # Get LIC totals
                lic_totals = LiabilityForIncurredClaims.objects.filter(
                    valuation_period=period
                ).aggregate(
                    total_lic=Sum('gross_lic_total'),
                    total_ocr=Sum('gross_ocr'),
                    total_ibnr=Sum('gross_ibnr'),
                    total_best_estimate=Sum('gross_best_estimate'),
                    total_risk_adj=Sum('gross_risk_adjustment'),
                    total_net_lic=Sum('net_lic_total'),
                )
                
                # Get IFRS4 balances for comparison
                ifrs4_totals = IFRS4Balances.objects.filter(
                    valuation_period=period
                ).aggregate(
                    total_upr=Sum('unearned_premium_reserve'),
                    total_dac=Sum('deferred_acquisition_costs'),
                    total_ocr=Sum('outstanding_claims_reserve'),
                    total_ibnr=Sum('ibnr_reserve'),
                )
                
                # Calculate totals
                total_ifrs17_liabilities = (lrc_totals.get('total_lrc') or 0) + (lic_totals.get('total_lic') or 0)
                total_ifrs4_liabilities = (
                    (ifrs4_totals.get('total_upr') or 0) +
                    (ifrs4_totals.get('total_ocr') or 0) +
                    (ifrs4_totals.get('total_ibnr') or 0) -
                    (ifrs4_totals.get('total_dac') or 0)  # DAC is an asset
                )
                
                difference = total_ifrs17_liabilities - total_ifrs4_liabilities
                variance_pct = (difference / total_ifrs4_liabilities * 100) if total_ifrs4_liabilities else 0
                
                # Get detailed breakdown by LOB/Cohort
                lrc_details = []
                for lrc in LiabilityForRemainingCoverage.objects.filter(
                    valuation_period=period
                ).select_related('cohort', 'cohort__line_of_business', 'currency'):
                    lrc_details.append({
                        'cohort': lrc.cohort,
                        'lob': lrc.cohort.line_of_business,
                        'gross_lrc': float(lrc.gross_lrc_total),
                        'gross_upr': float(lrc.gross_upr),
                        'gross_dac': float(lrc.gross_dac),
                        'loss_component': float(lrc.gross_loss_component),
                        'net_lrc': float(lrc.net_lrc_total),
                        'currency': lrc.currency,
                    })
                
                lic_details = []
                for lic in LiabilityForIncurredClaims.objects.filter(
                    valuation_period=period
                ).select_related('cohort', 'cohort__line_of_business', 'currency'):
                    lic_details.append({
                        'cohort': lic.cohort,
                        'lob': lic.cohort.line_of_business,
                        'gross_lic': float(lic.gross_lic_total),
                        'gross_ocr': float(lic.gross_ocr),
                        'gross_ibnr': float(lic.gross_ibnr),
                        'best_estimate': float(lic.gross_best_estimate),
                        'risk_adjustment': float(lic.gross_risk_adjustment),
                        'net_lic': float(lic.net_lic_total),
                        'currency': lic.currency,
                    })
                
                context.update({
                    'lrc_totals': {k: float(v or 0) for k, v in lrc_totals.items()},
                    'lic_totals': {k: float(v or 0) for k, v in lic_totals.items()},
                    'ifrs4_totals': {k: float(v or 0) for k, v in ifrs4_totals.items()},
                    'total_ifrs17_liabilities': float(total_ifrs17_liabilities),
                    'total_ifrs4_liabilities': float(total_ifrs4_liabilities),
                    'difference': float(difference),
                    'variance_pct': float(variance_pct),
                    'lrc_details': lrc_details,
                    'lic_details': lic_details,
                })
            except ValuationPeriod.DoesNotExist:
                pass
        
        return context

    def post(self, request, *args, **kwargs):
        """Handle period selection"""
        period_id = request.POST.get('period_id')
        if period_id:
            request.session['selected_valuation_period_id'] = period_id
            return redirect(f"{request.path}?period_id={period_id}")
        return redirect(request.path)


class OtherReconciliationView(LoginRequiredMixin, TemplateView):
    """Other Reconciliation - Additional reconciliation views"""
    template_name = 'pages/core/staging/other_reconciliation.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        period_id = self.request.GET.get('period_id') or self.request.session.get('selected_valuation_period_id')
        
        context['valuation_periods'] = ValuationPeriod.objects.all().order_by('-year', '-quarter', '-month')
        
        if period_id:
            try:
                period = ValuationPeriod.objects.get(id=period_id)
                context['selected_period'] = period
                context['period_id'] = period.id
                
                # Get Income Statement data
                income_statement_totals = IFRS17IncomeStatement.objects.filter(
                    valuation_period=period
                ).aggregate(
                    total_revenue=Sum('insurance_revenue'),
                    total_expenses=Sum('total_insurance_service_expenses'),
                    total_service_result=Sum('insurance_service_result'),
                    total_reinsurance_result=Sum('net_reinsurance_result'),
                )
                
                # Get cohorts data
                cohorts = Cohort.objects.filter(
                    inception_period=period
                ).select_related('line_of_business', 'inception_period').order_by('line_of_business__code', 'inception_period')
                
                # Prepare reconciliation summary
                context.update({
                    'income_statement_totals': {k: float(v or 0) for k, v in income_statement_totals.items()},
                    'cohorts': cohorts,
                    'period': period,
                })
            except ValuationPeriod.DoesNotExist:
                pass
        
        return context

    def post(self, request, *args, **kwargs):
        """Handle period selection"""
        period_id = request.POST.get('period_id')
        if period_id:
            request.session['selected_valuation_period_id'] = period_id
            return redirect(f"{request.path}?period_id={period_id}")
        return redirect(request.path)


# ============================================================================
# API VIEWS
# ============================================================================

class APICalculationSummaryView(LoginRequiredMixin, View):
    """API endpoint for calculation summary"""

    def get(self, request, period_id):
        period = get_object_or_404(ValuationPeriod, id=period_id)
        calc_service = IFRS17CalculationService(period)
        summary = calc_service.get_summary_results()
        return JsonResponse(summary, safe=False)


class APIFinancialRatiosView(LoginRequiredMixin, View):
    """API endpoint for financial ratios"""

    def get(self, request, period_id):
        period = get_object_or_404(ValuationPeriod, id=period_id)
        ratios = ReportingService.generate_financial_ratios_report(period)
        return JsonResponse(ratios, safe=False)


class APICohortsView(LoginRequiredMixin, View):
    """API endpoint for cohorts"""

    def get(self, request):
        cohorts = Cohort.objects.filter(is_active=True).select_related('line_of_business', 'currency')

        data = []
        for cohort in cohorts:
            data.append({
                'code': cohort.code,
                'lob': cohort.line_of_business.name,
                'year': cohort.inception_year,
                'quarter': cohort.inception_quarter,
                'profitability': cohort.get_profitability_display()
            })

        return JsonResponse(data, safe=False)


# ============================================================================
# UTILITY VIEWS
# ============================================================================

class DownloadCSVTemplateView(LoginRequiredMixin, View):
    """Download Excel template for IFRS4 Balances data import"""
    
    def get(self, request, *args, **kwargs):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment
            
            # Create Excel workbook
            wb = Workbook()
            ws = wb.active
            ws.title = "IFRS4 Balances Template"
            
            # Headers
            headers = [
                'valuation_period_id',
                'line_of_business_code',
                'gross_written_premium',
                'reinsurance_premium_ceded',
                'unearned_premium_reserve_opening',
                'unearned_premium_reserve',
                'deferred_acquisition_costs_opening',
                'deferred_acquisition_costs',
                'outstanding_claims_reserve_opening',
                'outstanding_claims_reserve',
                'ibnr_reserve_opening',
                'ibnr_reserve',
                'claims_paid',
                'commission_paid',
                'commission_income',
                'acquisition_expenses',
                'attributable_expenses',
                'reinsurance_commission_received',
                'reinsurance_recoveries',
                'data_source',
                'notes'
            ]
            
            # Write headers with styling
            for col_num, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_num, value=header)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            
            # Sample data rows
            sample_data_rows = [
                ['1', 'MOTOR', '1000000.00', '150000.00', '450000.00', '500000.00', '25000.00', '30000.00', '280000.00', '300000.00', '90000.00', '100000.00', '200000.00', '50000.00', '40000.00', '30000.00', '20000.00', '10000.00', '25000.00', 'Core System Export', 'Sample data for Q1 2024'],
                ['1', 'FIRE', '500000.00', '50000.00', '250000.00', '275000.00', '15000.00', '18000.00', '120000.00', '140000.00', '30000.00', '35000.00', '80000.00', '25000.00', '15000.00', '15000.00', '10000.00', '5000.00', '12000.00', 'Core System Export', 'Sample data for Q1 2024'],
                ['1', 'ENGINEERING', '300000.00', '20000.00', '150000.00', '165000.00', '8000.00', '9500.00', '80000.00', '90000.00', '20000.00', '22000.00', '50000.00', '15000.00', '8000.00', '8000.00', '6000.00', '3000.00', '7000.00', 'Core System Export', 'Sample data for Q1 2024'],
                ['1', 'MARINE', '200000.00', '10000.00', '100000.00', '110000.00', '5000.00', '6000.00', '50000.00', '55000.00', '15000.00', '16000.00', '30000.00', '10000.00', '5000.00', '5000.00', '4000.00', '2000.00', '5000.00', 'Core System Export', 'Sample data for Q1 2024'],
                ['1', 'ACCIDENT', '150000.00', '5000.00', '75000.00', '80000.00', '3000.00', '3500.00', '30000.00', '32000.00', '10000.00', '11000.00', '20000.00', '5000.00', '2000.00', '3000.00', '2000.00', '1000.00', '3000.00', 'Core System Export', 'Sample data for Q1 2024'],
            ]
            
            # Write sample data
            for row_num, row_data in enumerate(sample_data_rows, 2):
                for col_num, value in enumerate(row_data, 1):
                    ws.cell(row=row_num, column=col_num, value=value)
            
            # Auto-adjust column widths
            from openpyxl.utils import get_column_letter
            for col_num in range(1, len(headers) + 1):
                col_letter = get_column_letter(col_num)
                ws.column_dimensions[col_letter].width = 20
            
            # Save to BytesIO
            output = BytesIO()
            wb.save(output)
            output.seek(0)
            
            # Create response
            response = HttpResponse(
                output.read(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = 'attachment; filename="ifrs4_balances_template.xlsx"'
            
            return response
            
        except ImportError:
            messages.error(request, "Excel export requires openpyxl library. Please install it.")
            return HttpResponse("Excel export requires openpyxl library.", status=500)


class DownloadResourceTemplateView(LoginRequiredMixin, View):
    """Generic view to download Excel templates for any resource type"""
    
    def get(self, request, *args, **kwargs):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment
            from openpyxl.utils import get_column_letter
        except ImportError:
            messages.error(request, "Excel export requires openpyxl library. Please install it.")
            return HttpResponse("Excel export requires openpyxl library.", status=500)
        
        resource_type = kwargs.get('resource_type')
        
        if resource_type not in RESOURCE_MAP:
            return HttpResponse('Invalid resource type', status=400)
        
        resource_info = RESOURCE_MAP[resource_type]
        resource_class = resource_info['resource']
        
        # Instantiate resource to access field definitions
        resource = resource_class()
        
        # Get export fields from resource Meta
        meta = resource_class.Meta
        if hasattr(meta, 'export_order') and meta.export_order:
            field_order = list(meta.export_order)
        elif hasattr(meta, 'fields') and meta.fields:
            field_order = list(meta.fields)
        else:
            # Fallback: get fields from model
            model = meta.model
            field_order = [f.name for f in model._meta.fields if not f.primary_key and not f.name.endswith('_id')]
        
        # Build headers using column_name from resource fields, excluding readonly fields
        headers = []
        field_to_column = {}
        
        # Get all fields from the resource (includes both declared and auto-generated fields)
        resource_fields = getattr(resource, 'fields', {})
        
        for field_name in field_order:
            field = None
            
            # First, try to get declared field from resource class (for explicitly declared fields)
            if hasattr(resource, field_name):
                attr = getattr(resource, field_name)
                # Check if it's a Field instance (not a method or property)
                from import_export import fields as import_fields
                if isinstance(attr, import_fields.Field):
                    field = attr
            
            # If not found, try resource's fields dictionary
            if not field:
                field = resource_fields.get(field_name)
            
            if field:
                # Skip readonly fields (computed fields that shouldn't be imported)
                if hasattr(field, 'readonly') and field.readonly:
                    continue
                # Use column_name if available, otherwise use field name
                column_name = getattr(field, 'column_name', field_name)
                headers.append(column_name)
                field_to_column[field_name] = column_name
            else:
                # Final fallback: use field name directly
                headers.append(field_name)
                field_to_column[field_name] = field_name
        
        # Create Excel workbook
        wb = Workbook()
        ws = wb.active
        ws.title = resource_info['name']
        
        # Write headers with styling
        for col_num, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_num, value=header)
            cell.font = Font(bold=True)
            cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
            cell.font = Font(bold=True, color="FFFFFF")
            cell.alignment = Alignment(horizontal="center", vertical="center")
        
        # Generate at least 5 sample rows based on resource type
        sample_rows = self._generate_sample_rows(resource_type, headers, field_to_column)
        
        # Write sample data
        for row_num, row_data in enumerate(sample_rows, 2):
            for col_num, value in enumerate(row_data, 1):
                ws.cell(row=row_num, column=col_num, value=value)
        
        # Auto-adjust column widths
        for col_num in range(1, len(headers) + 1):
            col_letter = get_column_letter(col_num)
            ws.column_dimensions[col_letter].width = 20
        
        # Save to BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        # Create response
        filename = f"{resource_type}_template.xlsx"
        response = HttpResponse(
            output.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        
        return response
    
    def _generate_sample_rows(self, resource_type, headers, field_to_column=None):
        """Generate sample data rows for different resource types"""
        # Map headers to indices for easier data construction
        header_map = {h: i for i, h in enumerate(headers)}
        
        def create_row(data_dict):
            """Create a row from a dictionary mapping column names to values"""
            row = [''] * len(headers)
            for key, value in data_dict.items():
                # Check if key is already a column name (header)
                if key in header_map:
                    row[header_map[key]] = value
                # Check if key is a field name that maps to a column
                elif field_to_column and key in field_to_column:
                    column_name = field_to_column[key]
                    if column_name in header_map:
                        row[header_map[column_name]] = value
            return row
        
        def create_row_from_list(values):
            """Create a row from a list of values in header order"""
            # Ensure we have the right number of values
            row = list(values)
            if len(row) < len(headers):
                row.extend([''] * (len(headers) - len(row)))
            elif len(row) > len(headers):
                row = row[:len(headers)]
            return row
        
        samples = {
            'line_of_business': [
                create_row({'code': 'MOTOR', 'name': 'Motor Insurance', 'zicarp_risk_margin': '5.00', 'is_active': 'True'}),
                create_row({'code': 'FIRE', 'name': 'Fire Insurance', 'zicarp_risk_margin': '4.50', 'is_active': 'True'}),
                create_row({'code': 'ENGINEERING', 'name': 'Engineering Insurance', 'zicarp_risk_margin': '6.00', 'is_active': 'True'}),
                create_row({'code': 'MARINE', 'name': 'Marine Insurance', 'zicarp_risk_margin': '5.50', 'is_active': 'True'}),
                create_row({'code': 'ACCIDENT', 'name': 'Accident Insurance', 'zicarp_risk_margin': '4.00', 'is_active': 'True'}),
            ],
            'valuation_period': [
                create_row({'year': '2024', 'quarter': '1', 'period_identifier': 'Q1 2024', 'period_start': '2024-01-01', 'period_end': '2024-03-31', 'is_year_end': 'False', 'status': 'DRAFT'}),
                create_row({'year': '2024', 'quarter': '2', 'period_identifier': 'Q2 2024', 'period_start': '2024-04-01', 'period_end': '2024-06-30', 'is_year_end': 'False', 'status': 'DRAFT'}),
                create_row({'year': '2024', 'quarter': '3', 'period_identifier': 'Q3 2024', 'period_start': '2024-07-01', 'period_end': '2024-09-30', 'is_year_end': 'False', 'status': 'DRAFT'}),
                create_row({'year': '2024', 'quarter': '4', 'period_identifier': 'Q4 2024', 'period_start': '2024-10-01', 'period_end': '2024-12-31', 'is_year_end': 'True', 'status': 'DRAFT'}),
                create_row({'year': '2025', 'quarter': '1', 'period_identifier': 'Q1 2025', 'period_start': '2025-01-01', 'period_end': '2025-03-31', 'is_year_end': 'False', 'status': 'DRAFT'}),
            ],
            'ifrs4_balances': [
                # Sample data in exact header order (matching export_order, excluding readonly fields)
                # Headers: period, lob_code, currency_code, gross_written_premium, reinsurance_premium_ceded,
                #          unearned_premium_reserve_opening, unearned_premium_reserve, deferred_acquisition_costs_opening,
                #          deferred_acquisition_costs, outstanding_claims_reserve_opening, outstanding_claims_reserve,
                #          ibnr_reserve_opening, ibnr_reserve, claims_paid, commission_paid, commission_income,
                #          acquisition_expenses, attributable_expenses, reinsurance_commission_received, reinsurance_recoveries,
                #          data_source, notes, is_active
                create_row_from_list([
                    'Q1 2024', 'MOTOR', 'USD', '1000000.00', '150000.00',
                    '450000.00', '500000.00', '25000.00', '30000.00',
                    '280000.00', '300000.00', '90000.00', '100000.00',
                    '200000.00', '50000.00', '40000.00',
                    '30000.00', '20000.00', '10000.00', '25000.00',
                    'Core System Export', 'Sample data for Q1 2024', 'True'
                ]),
                create_row_from_list([
                    'Q1 2024', 'FIRE', 'USD', '500000.00', '50000.00',
                    '250000.00', '275000.00', '15000.00', '18000.00',
                    '120000.00', '140000.00', '30000.00', '35000.00',
                    '80000.00', '25000.00', '15000.00',
                    '15000.00', '10000.00', '5000.00', '12000.00',
                    'Core System Export', 'Sample data for Q1 2024', 'True'
                ]),
                create_row_from_list([
                    'Q1 2024', 'ENGINEERING', 'USD', '300000.00', '20000.00',
                    '150000.00', '165000.00', '8000.00', '9500.00',
                    '80000.00', '90000.00', '20000.00', '22000.00',
                    '50000.00', '15000.00', '8000.00',
                    '8000.00', '6000.00', '3000.00', '7000.00',
                    'Core System Export', 'Sample data for Q1 2024', 'True'
                ]),
                create_row_from_list([
                    'Q1 2024', 'MARINE', 'USD', '200000.00', '10000.00',
                    '100000.00', '110000.00', '5000.00', '6000.00',
                    '50000.00', '55000.00', '15000.00', '16000.00',
                    '30000.00', '10000.00', '5000.00',
                    '5000.00', '4000.00', '2000.00', '5000.00',
                    'Core System Export', 'Sample data for Q1 2024', 'True'
                ]),
                create_row_from_list([
                    'Q1 2024', 'ACCIDENT', 'USD', '150000.00', '5000.00',
                    '75000.00', '80000.00', '3000.00', '3500.00',
                    '30000.00', '32000.00', '10000.00', '11000.00',
                    '20000.00', '5000.00', '2000.00',
                    '3000.00', '2000.00', '1000.00', '3000.00',
                    'Core System Export', 'Sample data for Q1 2024', 'True'
                ]),
            ],
            'financial_ratios': [
                create_row({'valuation_period': 'Q1 2024', 'line_of_business': 'MOTOR', 'loss_ratio': '65.50', 'commission_ratio': '5.00', 'expense_ratio': '2.00', 'combined_ratio': '72.50', 'profitability': 'P', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'line_of_business': 'FIRE', 'loss_ratio': '70.00', 'commission_ratio': '4.50', 'expense_ratio': '2.50', 'combined_ratio': '77.00', 'profitability': 'P', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'line_of_business': 'ENGINEERING', 'loss_ratio': '75.00', 'commission_ratio': '5.50', 'expense_ratio': '3.00', 'combined_ratio': '83.50', 'profitability': 'M', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'line_of_business': 'MARINE', 'loss_ratio': '68.00', 'commission_ratio': '4.00', 'expense_ratio': '2.20', 'combined_ratio': '74.20', 'profitability': 'P', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'line_of_business': 'ACCIDENT', 'loss_ratio': '72.00', 'commission_ratio': '3.50', 'expense_ratio': '2.00', 'combined_ratio': '77.50', 'profitability': 'P', 'calculated_at': '2024-01-15 10:00:00'}),
            ],
            'cohort': [
                create_row({'code': 'MOTOR-Q1-2024-P', 'line_of_business': 'MOTOR', 'inception_year': '2024', 'inception_quarter': '1', 'profitability': 'P', 'is_active': 'True'}),
                create_row({'code': 'FIRE-Q1-2024-P', 'line_of_business': 'FIRE', 'inception_year': '2024', 'inception_quarter': '1', 'profitability': 'P', 'is_active': 'True'}),
                create_row({'code': 'ENGINEERING-Q1-2024-M', 'line_of_business': 'ENGINEERING', 'inception_year': '2024', 'inception_quarter': '1', 'profitability': 'M', 'is_active': 'True'}),
                create_row({'code': 'MARINE-Q1-2024-P', 'line_of_business': 'MARINE', 'inception_year': '2024', 'inception_quarter': '1', 'profitability': 'P', 'is_active': 'True'}),
                create_row({'code': 'ACCIDENT-Q1-2024-P', 'line_of_business': 'ACCIDENT', 'inception_year': '2024', 'inception_quarter': '1', 'profitability': 'P', 'is_active': 'True'}),
            ],
            'lic': [
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'MOTOR-Q1-2024-P', 'currency': 'USD', 'gross_ocr': '300000.00', 'gross_ibnr': '100000.00', 'gross_best_estimate': '400000.00', 'gross_risk_adjustment': '20000.00', 'gross_lic_total': '420000.00', 'reinsurance_ocr': '30000.00', 'reinsurance_ibnr': '10000.00', 'reinsurance_best_estimate': '40000.00', 'reinsurance_risk_adjustment': '2000.00', 'reinsurance_lic_total': '42000.00', 'net_lic_total': '378000.00', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'FIRE-Q1-2024-P', 'currency': 'USD', 'gross_ocr': '140000.00', 'gross_ibnr': '35000.00', 'gross_best_estimate': '175000.00', 'gross_risk_adjustment': '7875.00', 'gross_lic_total': '182875.00', 'reinsurance_ocr': '14000.00', 'reinsurance_ibnr': '3500.00', 'reinsurance_best_estimate': '17500.00', 'reinsurance_risk_adjustment': '787.50', 'reinsurance_lic_total': '18287.50', 'net_lic_total': '164587.50', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'ENGINEERING-Q1-2024-M', 'currency': 'USD', 'gross_ocr': '90000.00', 'gross_ibnr': '22000.00', 'gross_best_estimate': '112000.00', 'gross_risk_adjustment': '6720.00', 'gross_lic_total': '118720.00', 'reinsurance_ocr': '9000.00', 'reinsurance_ibnr': '2200.00', 'reinsurance_best_estimate': '11200.00', 'reinsurance_risk_adjustment': '672.00', 'reinsurance_lic_total': '11872.00', 'net_lic_total': '106848.00', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'MARINE-Q1-2024-P', 'currency': 'USD', 'gross_ocr': '55000.00', 'gross_ibnr': '16000.00', 'gross_best_estimate': '71000.00', 'gross_risk_adjustment': '3905.00', 'gross_lic_total': '74905.00', 'reinsurance_ocr': '5500.00', 'reinsurance_ibnr': '1600.00', 'reinsurance_best_estimate': '7100.00', 'reinsurance_risk_adjustment': '390.50', 'reinsurance_lic_total': '7490.50', 'net_lic_total': '67414.50', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'ACCIDENT-Q1-2024-P', 'currency': 'USD', 'gross_ocr': '32000.00', 'gross_ibnr': '11000.00', 'gross_best_estimate': '43000.00', 'gross_risk_adjustment': '1720.00', 'gross_lic_total': '44720.00', 'reinsurance_ocr': '3200.00', 'reinsurance_ibnr': '1100.00', 'reinsurance_best_estimate': '4300.00', 'reinsurance_risk_adjustment': '172.00', 'reinsurance_lic_total': '4472.00', 'net_lic_total': '40248.00', 'calculated_at': '2024-01-15 10:00:00'}),
            ],
            'lrc': [
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'MOTOR-Q1-2024-P', 'currency': 'USD', 'gross_upr': '500000.00', 'gross_dac': '30000.00', 'gross_loss_component': '0.00', 'gross_lrc_total': '470000.00', 'reinsurance_upr': '50000.00', 'reinsurance_lrc_total': '47000.00', 'net_lrc_total': '423000.00', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'FIRE-Q1-2024-P', 'currency': 'USD', 'gross_upr': '275000.00', 'gross_dac': '18000.00', 'gross_loss_component': '0.00', 'gross_lrc_total': '257000.00', 'reinsurance_upr': '27500.00', 'reinsurance_lrc_total': '25700.00', 'net_lrc_total': '231300.00', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'ENGINEERING-Q1-2024-M', 'currency': 'USD', 'gross_upr': '165000.00', 'gross_dac': '9500.00', 'gross_loss_component': '5000.00', 'gross_lrc_total': '160500.00', 'reinsurance_upr': '16500.00', 'reinsurance_lrc_total': '16050.00', 'net_lrc_total': '144450.00', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'MARINE-Q1-2024-P', 'currency': 'USD', 'gross_upr': '110000.00', 'gross_dac': '6000.00', 'gross_loss_component': '0.00', 'gross_lrc_total': '104000.00', 'reinsurance_upr': '11000.00', 'reinsurance_lrc_total': '10400.00', 'net_lrc_total': '93600.00', 'calculated_at': '2024-01-15 10:00:00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'ACCIDENT-Q1-2024-P', 'currency': 'USD', 'gross_upr': '80000.00', 'gross_dac': '3500.00', 'gross_loss_component': '0.00', 'gross_lrc_total': '76500.00', 'reinsurance_upr': '8000.00', 'reinsurance_lrc_total': '7650.00', 'net_lrc_total': '68850.00', 'calculated_at': '2024-01-15 10:00:00'}),
            ],
            'income_statement': [
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'MOTOR-Q1-2024-P', 'currency': 'USD', 'insurance_revenue': '1000000.00', 'insurance_service_expenses': '200000.00', 'insurance_service_result': '800000.00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'FIRE-Q1-2024-P', 'currency': 'USD', 'insurance_revenue': '500000.00', 'insurance_service_expenses': '80000.00', 'insurance_service_result': '420000.00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'ENGINEERING-Q1-2024-M', 'currency': 'USD', 'insurance_revenue': '300000.00', 'insurance_service_expenses': '50000.00', 'insurance_service_result': '250000.00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'MARINE-Q1-2024-P', 'currency': 'USD', 'insurance_revenue': '200000.00', 'insurance_service_expenses': '30000.00', 'insurance_service_result': '170000.00'}),
                create_row({'valuation_period': 'Q1 2024', 'cohort': 'ACCIDENT-Q1-2024-P', 'currency': 'USD', 'insurance_revenue': '150000.00', 'insurance_service_expenses': '20000.00', 'insurance_service_result': '130000.00'}),
            ],
            'currency': [
                create_row({'code': 'USD', 'name': 'US Dollar', 'symbol': '$', 'numeric_code': '840', 'decimal_places': '2', 'is_base_currency': 'True', 'is_presentation_currency': 'True', 'country': 'United States', 'description': 'United States Dollar'}),
                create_row({'code': 'EUR', 'name': 'Euro', 'symbol': '€', 'numeric_code': '978', 'decimal_places': '2', 'is_base_currency': 'False', 'is_presentation_currency': 'False', 'country': 'Eurozone', 'description': 'European Euro'}),
                create_row({'code': 'GBP', 'name': 'British Pound', 'symbol': '£', 'numeric_code': '826', 'decimal_places': '2', 'is_base_currency': 'False', 'is_presentation_currency': 'False', 'country': 'United Kingdom', 'description': 'British Pound Sterling'}),
                create_row({'code': 'JPY', 'name': 'Japanese Yen', 'symbol': '¥', 'numeric_code': '392', 'decimal_places': '0', 'is_base_currency': 'False', 'is_presentation_currency': 'False', 'country': 'Japan', 'description': 'Japanese Yen'}),
                create_row({'code': 'ZAR', 'name': 'South African Rand', 'symbol': 'R', 'numeric_code': '710', 'decimal_places': '2', 'is_base_currency': 'False', 'is_presentation_currency': 'False', 'country': 'South Africa', 'description': 'South African Rand'}),
            ],
            'exchange_rate': [
                create_row({'valuation_period': 'Q1 2024', 'from_currency': 'EUR', 'to_currency': 'USD', 'rate': '1.08500000', 'effective_date': '2024-03-31', 'rate_type': 'PERIOD_END', 'is_active': 'True'}),
                create_row({'valuation_period': 'Q1 2024', 'from_currency': 'GBP', 'to_currency': 'USD', 'rate': '1.26500000', 'effective_date': '2024-03-31', 'rate_type': 'PERIOD_END', 'is_active': 'True'}),
                create_row({'valuation_period': 'Q1 2024', 'from_currency': 'JPY', 'to_currency': 'USD', 'rate': '0.00670000', 'effective_date': '2024-03-31', 'rate_type': 'PERIOD_END', 'is_active': 'True'}),
                create_row({'valuation_period': 'Q1 2024', 'from_currency': 'ZAR', 'to_currency': 'USD', 'rate': '0.05300000', 'effective_date': '2024-03-31', 'rate_type': 'PERIOD_END', 'is_active': 'True'}),
                create_row({'valuation_period': 'Q2 2024', 'from_currency': 'EUR', 'to_currency': 'USD', 'rate': '1.09000000', 'effective_date': '2024-06-30', 'rate_type': 'PERIOD_END', 'is_active': 'True'}),
            ],
        }
        
        # Return samples for the resource type, or generate generic samples
        if resource_type in samples:
            return samples[resource_type]
        else:
            # Generate generic samples with empty values
            return [[''] * len(headers) for _ in range(5)]


# ============================================================================
# RAW DATA IMPORT VIEWS
# ============================================================================

class RawDataImportView(LoginRequiredMixin, TemplateView):
    """View for importing raw data from admin system"""
    template_name = 'pages/core/staging/raw_data_import.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['periods'] = ValuationPeriod.objects.filter(is_active=True).order_by('-year', '-quarter')
        context['imports'] = RawDataImport.objects.all()[:10]  # Recent imports
        return context


def _process_import_in_background(tmp_path, raw_import_id, data_type, user_id, tenant_id):
    """
    Background thread function to process raw data import with progress tracking.
    
    Args:
        tmp_path: Path to temporary file
        raw_import_id: ID of RawDataImport record
        data_type: 'contracts' or 'claims'
        user_id: ID of user who initiated the import
        tenant_id: ID of tenant for multi-tenant context
    """
    try:
        from django.contrib.auth import get_user_model
        from django.db import transaction
        User = get_user_model()
        
        # Get tenant and set tenant context
        tenant = Tenant.objects.get(pk=tenant_id)
        
        # All operations must be within tenant context
        with tenant_context(tenant):
            user = User.objects.get(pk=user_id)
            raw_import = RawDataImport.objects.get(pk=raw_import_id)
            
            # First, count total records to set progress baseline
            import csv
            import tablib
            try:
                if tmp_path.endswith('.csv'):
                    with open(tmp_path, 'r', encoding='utf-8') as f:
                        reader = csv.DictReader(f)
                        total_rows = sum(1 for _ in reader)
                else:
                    with open(tmp_path, 'rb') as f:
                        dataset = tablib.Dataset().load(f.read(), format='xlsx')
                        total_rows = len(dataset) if dataset.headers else 0
            except Exception as e:
                logger.error(f"Failed to count rows: {str(e)}")
                total_rows = 0
            
            # Update total records and status
            raw_import.total_records = total_rows
            raw_import.status = 'IMPORTING'
            raw_import.imported_records = 0
            raw_import.error_count = 0
            raw_import.save()
            
            # Process import based on data type with progress callback
            def update_progress(imported, errors):
                """Callback to update progress during import"""
                try:
                    raw_import.refresh_from_db()
                    raw_import.imported_records = imported
                    raw_import.error_count = len(errors)
                    raw_import.error_message = '\n'.join(errors[:10]) if errors else ''
                    raw_import.save(update_fields=['imported_records', 'error_count', 'error_message'])
                except Exception as e:
                    logger.warning(f"Failed to update progress: {str(e)}")
            
            if data_type == 'contracts':
                result = RawDataImportService.import_raw_contracts(
                    tmp_path, user, raw_import, progress_callback=update_progress
                )
            elif data_type == 'claims':
                result = RawDataImportService.import_raw_claims(
                    tmp_path, user, raw_import, progress_callback=update_progress
                )
            else:
                raise ValueError(f"Unknown data type: {data_type}")
            
            # Final update
            raw_import.refresh_from_db()
            raw_import.status = 'COMPLETED' if result['imported'] > 0 else 'FAILED'
            raw_import.imported_records = result['imported']
            raw_import.error_count = len(result['errors'])
            raw_import.error_message = '\n'.join(result['errors'][:10]) if result['errors'] else ''
            raw_import.save()
            
            logger.info(f"Background import completed for tenant {tenant.name}: {result['imported']} {data_type} records imported, {len(result['errors'])} errors")
        
    except Exception as e:
        logger.error(f"Background import failed for tenant {tenant_id}: {str(e)}", exc_info=True)
        try:
            # Get tenant for error handling context
            tenant = Tenant.objects.get(pk=tenant_id)
            with tenant_context(tenant):
                raw_import = RawDataImport.objects.get(pk=raw_import_id)
                raw_import.status = 'FAILED'
                raw_import.error_message = str(e)
                raw_import.save()
        except Exception as save_error:
            logger.error(f"Failed to update import record for tenant {tenant_id}: {str(save_error)}", exc_info=True)
    finally:
        # Clean up temp file
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except Exception as cleanup_error:
            logger.warning(f"Failed to cleanup temp file {tmp_path}: {str(cleanup_error)}")


class RawContractUploadView(LoginRequiredMixin, FormView):
    """View for uploading raw contracts using HTMX"""
    form_class = RawDataUploadForm
    template_name = 'pages/core/staging/forms/raw_contract_upload_form.html'
    
    def get(self, request, *args, **kwargs):
        """Handle GET request to load form in modal"""
        form = self.get_form()
        return render(request, self.template_name, {'form': form})
    
    def form_valid(self, form):
        data_type = 'contracts'
        source_system = form.cleaned_data['source_system']
        valuation_period = form.cleaned_data.get('valuation_period')
        uploaded_file = form.cleaned_data['file']
        
        # Validate file extension
        allowed_extensions = ['.xlsx', '.xls', '.csv']
        import os
        ext = os.path.splitext(uploaded_file.name)[1].lower()
        if ext not in allowed_extensions:
            form.add_error('file', f'Invalid file format. Allowed: {", ".join(allowed_extensions)}')
            return self.form_invalid(form)
        
        # Create import record
        raw_import = RawDataImport.objects.create(
            source_system=source_system,
            file_name=uploaded_file.name,
            status='IMPORTING',
            valuation_period=valuation_period,
            created_by=self.request.user,
        )
        
        # Save file temporarily
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp_file:
            for chunk in uploaded_file.chunks():
                tmp_file.write(chunk)
            tmp_path = tmp_file.name
        
        # Get tenant from request (set by TenantMainMiddleware)
        tenant = getattr(self.request, 'tenant', None)
        if not tenant:
            form.add_error(None, 'Tenant context not available')
            return self.form_invalid(form)
        
        # Start background thread to process import
        thread = threading.Thread(
            target=_process_import_in_background,
            args=(tmp_path, raw_import.id, data_type, self.request.user.id, tenant.id),
            daemon=True
        )
        thread.start()
        
        # Return immediately - processing happens in background
        messages.info(self.request, f"Import started. Processing {uploaded_file.name} in the background. Check import status for progress.")
        
        # Redirect to import session details view
        response = HttpResponse(status=204)
        response['HX-Redirect'] = reverse('staging:raw_data_import_detail', kwargs={'pk': raw_import.id})
        return response
    
    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class RawClaimUploadView(LoginRequiredMixin, FormView):
    """View for uploading raw claims using HTMX"""
    form_class = RawDataUploadForm
    template_name = 'pages/core/staging/forms/raw_claim_upload_form.html'
    
    def get(self, request, *args, **kwargs):
        """Handle GET request to load form in modal"""
        form = self.get_form()
        return render(request, self.template_name, {'form': form})
    
    def form_valid(self, form):
        data_type = 'claims'
        source_system = form.cleaned_data['source_system']
        valuation_period = form.cleaned_data.get('valuation_period')
        uploaded_file = form.cleaned_data['file']
        
        # Validate file extension
        allowed_extensions = ['.xlsx', '.xls', '.csv']
        import os
        ext = os.path.splitext(uploaded_file.name)[1].lower()
        if ext not in allowed_extensions:
            form.add_error('file', f'Invalid file format. Allowed: {", ".join(allowed_extensions)}')
            return self.form_invalid(form)
        
        # Create import record
        raw_import = RawDataImport.objects.create(
            source_system=source_system,
            file_name=uploaded_file.name,
            status='IMPORTING',
            valuation_period=valuation_period,
            created_by=self.request.user,
        )
        
        # Save file temporarily
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp_file:
            for chunk in uploaded_file.chunks():
                tmp_file.write(chunk)
            tmp_path = tmp_file.name
        
        # Get tenant from request (set by TenantMainMiddleware)
        tenant = getattr(self.request, 'tenant', None)
        if not tenant:
            form.add_error(None, 'Tenant context not available')
            return self.form_invalid(form)
        
        # Start background thread to process import
        thread = threading.Thread(
            target=_process_import_in_background,
            args=(tmp_path, raw_import.id, data_type, self.request.user.id, tenant.id),
            daemon=True
        )
        thread.start()
        
        # Return immediately - processing happens in background
        messages.info(self.request, f"Import started. Processing {uploaded_file.name} in the background. Check import status for progress.")
        
        # Redirect to import session details view
        response = HttpResponse(status=204)
        response['HX-Redirect'] = reverse('staging:raw_data_import_detail', kwargs={'pk': raw_import.id})
        return response
    
    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ImportRawDataView(LoginRequiredMixin, View):
    """Handle raw data file upload and import"""
    
    def post(self, request, *args, **kwargs):
        data_type = request.POST.get('data_type')  # 'contracts', 'claims', or 'premiums'
        source_system = request.POST.get('source_system', 'ADMIN')
        
        if 'file' not in request.FILES:
            messages.error(request, 'No file uploaded')
            return redirect('staging:raw_data_import')
        
        uploaded_file = request.FILES['file']
        
        # Validate file extension
        allowed_extensions = ['.xlsx', '.xls', '.csv']
        ext = os.path.splitext(uploaded_file.name)[1].lower()
        if ext not in allowed_extensions:
            messages.error(request, f'Invalid file format. Allowed: {", ".join(allowed_extensions)}')
            return redirect('staging:raw_data_import')
        
        # Create import record
        raw_import = RawDataImport.objects.create(
            source_system=source_system,
            file_name=uploaded_file.name,
            status='IMPORTING',
            created_by=request.user,
        )
        
        # Save file temporarily
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp_file:
            for chunk in uploaded_file.chunks():
                tmp_file.write(chunk)
            tmp_path = tmp_file.name
        
        try:
            # Import based on data type
            if data_type == 'contracts':
                result = RawDataImportService.import_raw_contracts(tmp_path, request.user, raw_import)
            elif data_type == 'claims':
                result = RawDataImportService.import_raw_claims(tmp_path, request.user, raw_import)
            elif data_type == 'premiums':
                result = RawDataImportService.import_raw_premiums(tmp_path, request.user, raw_import)
            else:
                messages.error(request, 'Invalid data type')
                raw_import.status = 'FAILED'
                raw_import.error_message = 'Invalid data type'
                raw_import.save()
                return redirect('staging:raw_data_upload')
            
            # Update import record
            total_records = result['imported'] + len(result['errors'])
            raw_import.status = 'COMPLETED' if result['imported'] > 0 else 'FAILED'
            raw_import.imported_records = result['imported']
            raw_import.total_records = total_records
            raw_import.error_count = len(result['errors'])
            raw_import.error_message = '\n'.join(result['errors'][:10])  # First 10 errors
            raw_import.save()
            
            messages.success(request, f"Imported {result['imported']} {data_type} records")
            if result['errors']:
                messages.warning(request, f"{len(result['errors'])} errors occurred during import")
            
            # Redirect to import session details view
            return redirect('staging:raw_data_import_detail', pk=raw_import.id)
        
        except Exception as e:
            raw_import.status = 'FAILED'
            raw_import.error_message = str(e)
            raw_import.save()
            messages.error(request, f"Import failed: {str(e)}")
            # Redirect to import session details view even on failure
            return redirect('staging:raw_data_import_detail', pk=raw_import.id)
        finally:
            # Clean up temp file
            try:
                os.unlink(tmp_path)
            except:
                pass


class ProcessRawDataView(LoginRequiredMixin, View):
    """Process raw data and create IFRS4 balances from totals"""
    
    def post(self, request, *args, **kwargs):
        period_id = request.POST.get('period_id')
        period = get_object_or_404(ValuationPeriod, id=period_id)
        
        try:
            # Calculate totals from raw data
            totals = RawDataAggregationService.calculate_totals_for_period(period)
            
            # Create IFRS4 balances
            result = RawDataAggregationService.create_ifrs4_balances_from_totals(
                period, totals, user=request.user
            )
            
            messages.success(
                request,
                f"Created {result['created']} new balances and updated {result['updated']} existing balances"
            )
            
            if result['errors']:
                for error in result['errors'][:5]:  # Show first 5 errors
                    messages.warning(request, error)
        
        except Exception as e:
            messages.error(request, f"Processing failed: {str(e)}")
        
        return redirect('staging:valuation_period_detail', pk=period_id)


class RawDataSummaryView(LoginRequiredMixin, DetailView):
    """View summary of raw data for a valuation period"""
    model = ValuationPeriod
    template_name = 'pages/core/staging/raw_data_summary.html'
    context_object_name = 'period'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        period = self.get_object()
        
        # Get aggregated totals
        context['contract_totals'] = RawDataAggregationService.aggregate_contracts_by_lob(period)
        context['claim_totals'] = RawDataAggregationService.aggregate_claims_by_lob(period)
        context['premium_totals'] = RawDataAggregationService.aggregate_premiums_by_lob(period)
        context['combined_totals'] = RawDataAggregationService.calculate_totals_for_period(period)
        
        return context


# ============================================================================
# RAW DATA VALUATION PERIOD VIEWS
# ============================================================================

class RawDataValuationPeriodTemplateView(LoginRequiredMixin, TemplateView):
    """Main template view for Raw Data Valuation Periods"""
    template_name = 'pages/core/staging/raw_data_valuation_periods.html'


class RawDataValuationPeriodListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List valuation periods that have raw data imports"""
    model = ValuationPeriod
    template_name = 'pages/core/staging/partials/raw_data_valuation_periods_list.html'
    context_object_name = 'periods'
    paginate_by = 50
    ordering = ['-year', '-quarter', '-month']

    def get_session_key(self):
        """Use a different session key for raw data valuation periods"""
        return 'filters_RawDataValuationPeriodListView'

    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        from .filters import ValuationPeriodFilter
        
        # Only show periods that have raw data imports
        queryset = ValuationPeriod.objects.filter(
            raw_data_imports__isnull=False
        ).distinct()
        
        # Get filters from request (which may include session filters)
        filter_params = dict(self.request.GET.items())
        filter_set = ValuationPeriodFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('-year', '-quarter', '-month')
        
        return filtered_queryset

    def get_context_data(self, **kwargs):
        from .filters import ValuationPeriodFilter
        
        context = super().get_context_data(**kwargs)
        context['title'] = 'Raw Data Valuation Periods'
        
        # Add filter form to context with current filter values
        queryset = ValuationPeriod.objects.filter(
            raw_data_imports__isnull=False
        ).distinct()
        filter_params = dict(self.request.GET.items())
        context['filter'] = ValuationPeriodFilter(filter_params, queryset=queryset)
        
        # Add statistics for each period
        periods_with_stats = []
        for period in context['periods']:
            contracts_count = RawDataAggregationService.get_contracts_for_period(period).count()
            claims_count = RawDataAggregationService.get_claims_for_period(period).count()
            balance_calc_count = BalanceCalculationResult.objects.filter(valuation_period=period).count()
            approved_count = BalanceCalculationResult.objects.filter(valuation_period=period, is_approved=True).count()
            
            print(f"period  {period}", contracts_count, claims_count, balance_calc_count, approved_count)

            periods_with_stats.append({
                'period': period,
                'contracts_count': contracts_count,
                'claims_count': claims_count,
                'balance_calc_count': balance_calc_count,
                'approved_count': approved_count,
            })
        
        context['periods_with_stats'] = periods_with_stats
        
        return context


class RawDataValuationPeriodDetailView(LoginRequiredMixin, DetailView):
    """Detail view for raw data valuation period - focused on contracts, claims, and balance calculations"""
    model = ValuationPeriod
    template_name = 'pages/core/staging/raw_data_valuation_period_detail.html'
    context_object_name = 'period'
    pk_url_kwarg = 'pk'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        period = self.object

        # Get counts for this period (don't load all data, use HTMX for tabs)
        contracts_count = RawDataAggregationService.get_contracts_for_period(period).count()
        claims_count = RawDataAggregationService.get_claims_for_period(period).count()
        
        # Get balance calculation results ordered by currency
        balance_calculations = BalanceCalculationResult.objects.filter(
            valuation_period=period
        ).select_related('line_of_business', 'currency').order_by('currency__code', 'line_of_business__code')
        
        # Get import sessions for this period
        import_sessions = RawDataImport.objects.filter(
            valuation_period=period
        ).order_by('-import_date')
        
        # Calculate statistics
        balance_calc_count = balance_calculations.count()
        approved_count = balance_calculations.filter(is_approved=True).count()
        all_approved = balance_calc_count > 0 and approved_count == balance_calc_count
        
        # Calculate totals for balance calculations
        from django.db.models import Sum
        from decimal import Decimal
        from collections import OrderedDict
        
        # Group by currency and calculate subtotals
        currency_groups = OrderedDict()
        for calc in balance_calculations:
            currency_code = calc.currency.code if calc.currency else 'Unknown'
            if currency_code not in currency_groups:
                currency_groups[currency_code] = {
                    'currency': calc.currency,
                    'calculations': [],
                    'totals': {
                        'gross_written_premium': Decimal('0'),
                        'unearned_premium_reserve_opening': Decimal('0'),
                        'unearned_premium_reserve': Decimal('0'),
                        'deferred_acquisition_costs_opening': Decimal('0'),
                        'deferred_acquisition_costs': Decimal('0'),
                        'outstanding_claims_reserve_opening': Decimal('0'),
                        'outstanding_claims_reserve': Decimal('0'),
                        'ibnr_reserve_opening': Decimal('0'),
                        'ibnr_reserve': Decimal('0'),
                        'claims_paid': Decimal('0'),
                        'commission_paid': Decimal('0'),
                        'reinsurance_premium_ceded': Decimal('0'),
                        'reinsurance_commission_received': Decimal('0'),
                    }
                }
            
            currency_groups[currency_code]['calculations'].append(calc)
            
            # Add to currency totals
            totals = currency_groups[currency_code]['totals']
            totals['gross_written_premium'] += calc.gross_written_premium or Decimal('0')
            totals['unearned_premium_reserve_opening'] += calc.unearned_premium_reserve_opening or Decimal('0')
            totals['unearned_premium_reserve'] += calc.unearned_premium_reserve or Decimal('0')
            totals['deferred_acquisition_costs_opening'] += calc.deferred_acquisition_costs_opening or Decimal('0')
            totals['deferred_acquisition_costs'] += calc.deferred_acquisition_costs or Decimal('0')
            totals['outstanding_claims_reserve_opening'] += calc.outstanding_claims_reserve_opening or Decimal('0')
            totals['outstanding_claims_reserve'] += calc.outstanding_claims_reserve or Decimal('0')
            totals['ibnr_reserve_opening'] += calc.ibnr_reserve_opening or Decimal('0')
            totals['ibnr_reserve'] += calc.ibnr_reserve or Decimal('0')
            totals['claims_paid'] += calc.claims_paid or Decimal('0')
            totals['commission_paid'] += calc.commission_paid or Decimal('0')
            totals['reinsurance_premium_ceded'] += calc.reinsurance_premium_ceded or Decimal('0')
            totals['reinsurance_commission_received'] += calc.reinsurance_commission_received or Decimal('0')
        
        # Calculate grand totals
        balance_totals = {
            'gross_written_premium': Decimal('0'),
            'unearned_premium_reserve_opening': Decimal('0'),
            'unearned_premium_reserve': Decimal('0'),
            'deferred_acquisition_costs_opening': Decimal('0'),
            'deferred_acquisition_costs': Decimal('0'),
            'outstanding_claims_reserve_opening': Decimal('0'),
            'outstanding_claims_reserve': Decimal('0'),
            'ibnr_reserve_opening': Decimal('0'),
            'ibnr_reserve': Decimal('0'),
            'claims_paid': Decimal('0'),
            'commission_paid': Decimal('0'),
            'reinsurance_premium_ceded': Decimal('0'),
            'reinsurance_commission_received': Decimal('0'),
        }
        
        for currency_code, group in currency_groups.items():
            for key in balance_totals:
                balance_totals[key] += group['totals'][key]

        # Get reconciliation data - validate calculated balances for reasonableness
        reconciliation_data = None
        if balance_calculations.exists():
            from .models import IFRS17CalculationConfig
            
            # Get active configuration for validation thresholds
            config = IFRS17CalculationConfig.get_active_config()
            ibnr_pct = config.ibnr_percentage / Decimal('100')
            dac_pct = config.dac_percentage / Decimal('100')
            
            # Group validation details by currency
            from collections import OrderedDict
            currency_groups_recon = OrderedDict()
            total_issues = 0
            total_warnings = 0
            
            for calc in balance_calculations:
                currency_code = calc.currency.code if calc.currency else 'Unknown'
                if currency_code not in currency_groups_recon:
                    currency_groups_recon[currency_code] = {
                        'currency': calc.currency,
                        'details': [],
                        'totals': {
                            'gwp': Decimal('0'),
                            'upr': Decimal('0'),
                            'dac': Decimal('0'),
                            'ocr': Decimal('0'),
                            'ibnr': Decimal('0'),
                            'claims_paid': Decimal('0'),
                        },
                        'issues_count': 0,
                        'warnings_count': 0,
                    }
                gwp = calc.gross_written_premium or Decimal('0')
                upr = calc.unearned_premium_reserve or Decimal('0')
                upr_opening = calc.unearned_premium_reserve_opening or Decimal('0')
                dac = calc.deferred_acquisition_costs or Decimal('0')
                dac_opening = calc.deferred_acquisition_costs_opening or Decimal('0')
                ocr = calc.outstanding_claims_reserve or Decimal('0')
                ocr_opening = calc.outstanding_claims_reserve_opening or Decimal('0')
                ibnr = calc.ibnr_reserve or Decimal('0')
                ibnr_opening = calc.ibnr_reserve_opening or Decimal('0')
                claims_paid = calc.claims_paid or Decimal('0')
                ri_ceded = calc.reinsurance_premium_ceded or Decimal('0')
                net_wp = gwp - ri_ceded
                
                issues = []
                warnings = []
                
                # Validation 1: UPR should not exceed GWP
                if upr > gwp:
                    issues.append(f"UPR (${upr:,.2f}) exceeds GWP (${gwp:,.2f})")
                elif upr > gwp * Decimal('0.95'):  # Warning if UPR > 95% of GWP
                    warnings.append(f"UPR is {((upr/gwp)*100):.1f}% of GWP - very high")
                
                # Validation 2: DAC should be approximately dac_percentage of UPR
                expected_dac = upr * dac_pct
                if upr > 0:
                    dac_variance = abs(dac - expected_dac)
                    dac_variance_pct = (dac_variance / expected_dac * 100) if expected_dac > 0 else 0
                    if dac_variance_pct > 10:  # More than 10% variance
                        warnings.append(f"DAC variance: Expected ${expected_dac:,.2f} ({config.dac_percentage}% of UPR), got ${dac:,.2f} ({dac_variance_pct:.1f}% variance)")
                
                # Validation 3: IBNR should be approximately ibnr_percentage of Net Written Premium
                expected_ibnr = net_wp * ibnr_pct if net_wp > 0 else Decimal('0')
                if net_wp > 0:
                    ibnr_variance = abs(ibnr - expected_ibnr)
                    ibnr_variance_pct = (ibnr_variance / expected_ibnr * 100) if expected_ibnr > 0 else 0
                    if ibnr_variance_pct > 10:  # More than 10% variance
                        warnings.append(f"IBNR variance: Expected ${expected_ibnr:,.2f} ({config.ibnr_percentage}% of Net WP), got ${ibnr:,.2f} ({ibnr_variance_pct:.1f}% variance)")
                
                # Validation 4: Negative values check
                if gwp < 0:
                    issues.append("GWP is negative")
                if upr < 0:
                    issues.append("UPR is negative")
                if dac < 0:
                    issues.append("DAC is negative")
                if ocr < 0:
                    issues.append("OCR is negative")
                if ibnr < 0:
                    issues.append("IBNR is negative")
                if claims_paid < 0:
                    issues.append("Claims paid is negative")
                
                # Validation 5: Reserve movements should be reasonable
                # UPR movement: closing - opening (should generally decrease as premium is earned)
                upr_movement = upr - upr_opening
                if upr_movement > gwp:
                    warnings.append(f"UPR increased by ${upr_movement:,.2f}, which exceeds GWP - unusual")
                
                # OCR movement: closing - opening
                ocr_movement = ocr - ocr_opening
                # OCR should generally increase with new claims or decrease with payments
                if ocr_movement > claims_paid * Decimal('2'):  # OCR increase > 2x claims paid is unusual
                    warnings.append(f"OCR increased by ${ocr_movement:,.2f}, which is more than 2x claims paid - review needed")
                
                # Validation: OCR should equal Claims Incurred - Claims Paid
                # Calculate claims incurred using the model property
                claims_incurred = calc.claims_incurred
                # OCR = Claims Incurred - Claims Paid
                expected_ocr = claims_incurred - claims_paid
                ocr_variance = abs(ocr - expected_ocr)
                if ocr_variance > Decimal('0.01'):  # Allow for rounding differences
                    issues.append(f"OCR validation failed: OCR closing (${ocr:,.2f}) should equal Claims Incurred (${claims_incurred:,.2f}) minus Claims Paid (${claims_paid:,.2f}). Expected: ${expected_ocr:,.2f}, Difference: ${ocr_variance:,.2f}")
                
                # Validation 6: Claims reserves should be reasonable relative to claims paid
                total_claims_reserve = ocr + ibnr
                if claims_paid > 0 and total_claims_reserve > claims_paid * Decimal('5'):  # Reserves > 5x paid is high
                    warnings.append(f"Total claims reserves (${total_claims_reserve:,.2f}) are more than 5x claims paid - review needed")
                elif claims_paid > 0 and total_claims_reserve < claims_paid * Decimal('0.1'):  # Reserves < 10% of paid is low
                    warnings.append(f"Total claims reserves (${total_claims_reserve:,.2f}) are less than 10% of claims paid - may be too low")
                
                # Validation 7: Net Written Premium should be positive if there's business
                if net_wp < 0 and gwp > 0:
                    warnings.append(f"Net Written Premium is negative (${net_wp:,.2f}) - Reinsurance ceded exceeds GWP")
                
                # Calculate ratios for display
                loss_ratio = (claims_paid / gwp * 100) if gwp > 0 else Decimal('0')
                expense_ratio = ((dac + calc.commission_paid or Decimal('0')) / gwp * 100) if gwp > 0 else Decimal('0')
                combined_ratio = loss_ratio + expense_ratio
                
                detail = {
                    'line_of_business': calc.line_of_business,
                    'currency': calc.currency,
                    'calc': calc,
                    'issues': issues,
                    'warnings': warnings,
                    'gwp': gwp,
                    'upr': upr,
                    'dac': dac,
                    'ocr': ocr,
                    'ibnr': ibnr,
                    'claims_paid': claims_paid,
                    'net_wp': net_wp,
                    'loss_ratio': loss_ratio,
                    'expense_ratio': expense_ratio,
                    'combined_ratio': combined_ratio,
                    'expected_dac': expected_dac,
                    'expected_ibnr': expected_ibnr,
                    'status': 'error' if issues else ('warning' if warnings else 'ok'),
                }
                
                if issues:
                    total_issues += len(issues)
                    currency_groups_recon[currency_code]['issues_count'] += len(issues)
                if warnings:
                    total_warnings += len(warnings)
                    currency_groups_recon[currency_code]['warnings_count'] += len(warnings)
                
                currency_groups_recon[currency_code]['details'].append(detail)
                
                # Add to currency totals
                totals = currency_groups_recon[currency_code]['totals']
                totals['gwp'] += gwp
                totals['upr'] += upr
                totals['dac'] += dac
                totals['ocr'] += ocr
                totals['ibnr'] += ibnr
                totals['claims_paid'] += claims_paid
            
            reconciliation_data = {
                'currency_groups': currency_groups_recon,
                'total_issues': total_issues,
                'total_warnings': total_warnings,
                'config': config,
            }

        context.update({
            'balance_calculations': balance_calculations,
            'currency_groups': currency_groups,
            'import_sessions': import_sessions,
            'contracts_count': contracts_count,
            'claims_count': claims_count,
            'balance_calc_count': balance_calc_count,
            'approved_count': approved_count,
            'all_approved': all_approved,
            'balance_totals': balance_totals,
            'reconciliation_data': reconciliation_data,
        })

        return context


class RawDataContractsTabView(LoginRequiredMixin, ListView):
    """HTMX view for contracts tab with pagination"""
    model = RawContract
    template_name = 'pages/core/staging/partials/raw_data_contracts_tab.html'
    context_object_name = 'contracts'
    paginate_by = 50
    
    def get_queryset(self):
        period_pk = self.kwargs.get('pk')
        period = get_object_or_404(ValuationPeriod, pk=period_pk)
        queryset = RawDataAggregationService.get_contracts_for_period(period)
        
        # Apply search filter
        search = self.request.GET.get('search')
        if search:
            queryset = queryset.filter(
                Q(contract_number__icontains=search) |
                Q(line_of_business_code__icontains=search) |
                Q(line_of_business_name__icontains=search)
            )
        
        return queryset.order_by('-created_at')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['period_pk'] = self.kwargs.get('pk')
        context['search'] = self.request.GET.get('search', '')
        return context


class RawDataClaimsTabView(LoginRequiredMixin, ListView):
    """HTMX view for claims tab with pagination"""
    model = RawClaim
    template_name = 'pages/core/staging/partials/raw_data_claims_tab.html'
    context_object_name = 'claims'
    paginate_by = 50
    
    def get_queryset(self):
        period_pk = self.kwargs.get('pk')
        period = get_object_or_404(ValuationPeriod, pk=period_pk)
        queryset = RawDataAggregationService.get_claims_for_period(period)
        
        # Apply search filter
        search = self.request.GET.get('search')
        if search:
            queryset = queryset.filter(
                Q(claim_number__icontains=search) |
                Q(contract_number__icontains=search) |
                Q(line_of_business_code__icontains=search) |
                Q(line_of_business_name__icontains=search)
            )
        
        return queryset.order_by('-created_at')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['period_pk'] = self.kwargs.get('pk')
        context['search'] = self.request.GET.get('search', '')
        return context


class ExportRawDataValuationPeriodDetailView(LoginRequiredMixin, View):
    """Export raw data valuation period detail to Excel"""
    
    def get(self, request, pk):
        period = get_object_or_404(ValuationPeriod, pk=pk)
        
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            from openpyxl.utils import get_column_letter
            from decimal import Decimal
            from collections import OrderedDict
            
            wb = Workbook()
            
            # Remove default sheet
            if 'Sheet' in wb.sheetnames:
                wb.remove(wb['Sheet'])
            
            # Get tenant company color first
            from tenants.models import Tenant
            from django.db import connection
            
            company_color = "#4F46E5"  # Default color
            try:
                if hasattr(request, 'tenant') and request.tenant:
                    tenant = request.tenant
                else:
                    # Try to get tenant from connection
                    schema_name = getattr(connection, 'schema_name', None)
                    if schema_name and schema_name != 'public':
                        tenant = Tenant.objects.get(schema_name=schema_name)
                    else:
                        tenant = None
                
                if tenant and tenant.company_color:
                    company_color = tenant.company_color.lstrip('#')  # Remove # if present
            except Exception:
                pass  # Use default color if tenant not found
            
            # Helper function to lighten hex color
            def lighten_color(hex_color, factor=0.3):
                """Lighten a hex color by a factor (0-1)"""
                hex_color = hex_color.lstrip('#')
                r = int(hex_color[0:2], 16)
                g = int(hex_color[2:4], 16)
                b = int(hex_color[4:6], 16)
                
                # Lighten by adding white
                r = int(r + (255 - r) * factor)
                g = int(g + (255 - g) * factor)
                b = int(b + (255 - b) * factor)
                
                return f"{r:02X}{g:02X}{b:02X}"
            
            # Generate color variations
            main_color = company_color.lstrip('#')
            light_color = lighten_color(main_color, 0.5)  # Light version for currency headers
            lighter_color = lighten_color(main_color, 0.6)  # Lighter version for subtotals
            medium_color = lighten_color(main_color, 0.2)  # Medium version for totals
            
            # Define styles using company colors
            header_fill = PatternFill(start_color=main_color, end_color=main_color, fill_type="solid")
            header_font = Font(bold=True, color="FFFFFF")
            header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            border = Border(
                left=Side(style='thin'),
                right=Side(style='thin'),
                top=Side(style='thin'),
                bottom=Side(style='thin')
            )
            currency_header_fill = PatternFill(start_color=light_color, end_color=light_color, fill_type="solid")
            subtotal_fill = PatternFill(start_color=lighter_color, end_color=lighter_color, fill_type="solid")
            subtotal_font = Font(bold=True)
            total_fill = PatternFill(start_color=medium_color, end_color=medium_color, fill_type="solid")
            total_font = Font(bold=True, color="FFFFFF")
            
            # Get balance calculation results (same logic as detail view)
            balance_calculations = BalanceCalculationResult.objects.filter(
                valuation_period=period
            ).select_related('line_of_business', 'currency').order_by('currency__code', 'line_of_business__code')
            
            # Group by currency
            currency_groups = OrderedDict()
            for calc in balance_calculations:
                currency_code = calc.currency.code if calc.currency else 'Unknown'
                if currency_code not in currency_groups:
                    currency_groups[currency_code] = {
                        'currency': calc.currency,
                        'calculations': [],
                        'totals': {
                            'gross_written_premium': Decimal('0'),
                            'unearned_premium_reserve_opening': Decimal('0'),
                            'unearned_premium_reserve': Decimal('0'),
                            'deferred_acquisition_costs_opening': Decimal('0'),
                            'deferred_acquisition_costs': Decimal('0'),
                            'outstanding_claims_reserve_opening': Decimal('0'),
                            'outstanding_claims_reserve': Decimal('0'),
                            'ibnr_reserve_opening': Decimal('0'),
                            'ibnr_reserve': Decimal('0'),
                            'claims_paid': Decimal('0'),
                            'commission_paid': Decimal('0'),
                            'reinsurance_premium_ceded': Decimal('0'),
                            'reinsurance_commission_received': Decimal('0'),
                        }
                    }
                
                currency_groups[currency_code]['calculations'].append(calc)
                
                # Add to currency totals
                totals = currency_groups[currency_code]['totals']
                totals['gross_written_premium'] += calc.gross_written_premium or Decimal('0')
                totals['unearned_premium_reserve_opening'] += calc.unearned_premium_reserve_opening or Decimal('0')
                totals['unearned_premium_reserve'] += calc.unearned_premium_reserve or Decimal('0')
                totals['deferred_acquisition_costs_opening'] += calc.deferred_acquisition_costs_opening or Decimal('0')
                totals['deferred_acquisition_costs'] += calc.deferred_acquisition_costs or Decimal('0')
                totals['outstanding_claims_reserve_opening'] += calc.outstanding_claims_reserve_opening or Decimal('0')
                totals['outstanding_claims_reserve'] += calc.outstanding_claims_reserve or Decimal('0')
                totals['ibnr_reserve_opening'] += calc.ibnr_reserve_opening or Decimal('0')
                totals['ibnr_reserve'] += calc.ibnr_reserve or Decimal('0')
                totals['claims_paid'] += calc.claims_paid or Decimal('0')
                totals['commission_paid'] += calc.commission_paid or Decimal('0')
                totals['reinsurance_premium_ceded'] += calc.reinsurance_premium_ceded or Decimal('0')
                totals['reinsurance_commission_received'] += calc.reinsurance_commission_received or Decimal('0')
            
            # Calculate grand totals
            balance_totals = {
                'gross_written_premium': Decimal('0'),
                'unearned_premium_reserve_opening': Decimal('0'),
                'unearned_premium_reserve': Decimal('0'),
                'deferred_acquisition_costs_opening': Decimal('0'),
                'deferred_acquisition_costs': Decimal('0'),
                'outstanding_claims_reserve_opening': Decimal('0'),
                'outstanding_claims_reserve': Decimal('0'),
                'ibnr_reserve_opening': Decimal('0'),
                'ibnr_reserve': Decimal('0'),
                'claims_paid': Decimal('0'),
                'commission_paid': Decimal('0'),
                'reinsurance_premium_ceded': Decimal('0'),
                'reinsurance_commission_received': Decimal('0'),
            }
            
            for currency_code, group in currency_groups.items():
                for key in balance_totals:
                    balance_totals[key] += group['totals'][key]
            
            # Create Balance Calculations sheet
            ws = wb.create_sheet("Balance Calculations")
            
            # Header row
            headers = [
                'Line of Business',
                'Currency',
                'GWP',
                'UPR Opening',
                'UPR Closing',
                'DAC Opening',
                'DAC Closing',
                'OCR Opening',
                'OCR Closing',
                'IBNR Opening',
                'IBNR Closing',
                'Claims Paid',
                'Commission Paid',
                'RI Premium Ceded',
                'RI Commission Received',
                'Approved'
            ]
            
            for col_num, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_num, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = header_alignment
                cell.border = border
            
            row_num = 2
            
            # Write data grouped by currency
            for currency_code, group in currency_groups.items():
                # Currency header row
                currency_row = row_num
                ws.merge_cells(f'A{currency_row}:P{currency_row}')
                cell = ws.cell(row=currency_row, column=1, value=f"Currency: {currency_code}")
                cell.fill = currency_header_fill
                cell.font = Font(bold=True, size=12)
                cell.border = border
                row_num += 1
                
                # Data rows for this currency
                for calc in group['calculations']:
                    values = [
                        calc.line_of_business.name if calc.line_of_business else '',
                        currency_code,
                        float(calc.gross_written_premium or 0),
                        float(calc.unearned_premium_reserve_opening or 0),
                        float(calc.unearned_premium_reserve or 0),
                        float(calc.deferred_acquisition_costs_opening or 0),
                        float(calc.deferred_acquisition_costs or 0),
                        float(calc.outstanding_claims_reserve_opening or 0),
                        float(calc.outstanding_claims_reserve or 0),
                        float(calc.ibnr_reserve_opening or 0),
                        float(calc.ibnr_reserve or 0),
                        float(calc.claims_paid or 0),
                        float(calc.commission_paid or 0),
                        float(calc.reinsurance_premium_ceded or 0),
                        float(calc.reinsurance_commission_received or 0),
                        'Yes' if calc.is_approved else 'No'
                    ]
                    
                    for col_num, value in enumerate(values, 1):
                        cell = ws.cell(row=row_num, column=col_num, value=value)
                        if col_num > 2:  # Format numeric columns
                            cell.number_format = '#,##0.00'
                        cell.border = border
                    row_num += 1
                
                # Subtotal row for this currency
                subtotal_values = [
                    f"Subtotal ({currency_code})",
                    '',
                    float(group['totals']['gross_written_premium']),
                    float(group['totals']['unearned_premium_reserve_opening']),
                    float(group['totals']['unearned_premium_reserve']),
                    float(group['totals']['deferred_acquisition_costs_opening']),
                    float(group['totals']['deferred_acquisition_costs']),
                    float(group['totals']['outstanding_claims_reserve_opening']),
                    float(group['totals']['outstanding_claims_reserve']),
                    float(group['totals']['ibnr_reserve_opening']),
                    float(group['totals']['ibnr_reserve']),
                    float(group['totals']['claims_paid']),
                    float(group['totals']['commission_paid']),
                    float(group['totals']['reinsurance_premium_ceded']),
                    float(group['totals']['reinsurance_commission_received']),
                    ''
                ]
                
                for col_num, value in enumerate(subtotal_values, 1):
                    cell = ws.cell(row=row_num, column=col_num, value=value)
                    cell.fill = subtotal_fill
                    cell.font = subtotal_font
                    if col_num > 2:  # Format numeric columns
                        cell.number_format = '#,##0.00'
                    cell.border = border
                row_num += 2
            
            # Grand total row
            grand_total_values = [
                'GRAND TOTAL',
                '',
                float(balance_totals['gross_written_premium']),
                float(balance_totals['unearned_premium_reserve_opening']),
                float(balance_totals['unearned_premium_reserve']),
                float(balance_totals['deferred_acquisition_costs_opening']),
                float(balance_totals['deferred_acquisition_costs']),
                float(balance_totals['outstanding_claims_reserve_opening']),
                float(balance_totals['outstanding_claims_reserve']),
                float(balance_totals['ibnr_reserve_opening']),
                float(balance_totals['ibnr_reserve']),
                float(balance_totals['claims_paid']),
                float(balance_totals['commission_paid']),
                float(balance_totals['reinsurance_premium_ceded']),
                float(balance_totals['reinsurance_commission_received']),
                ''
            ]
            
            for col_num, value in enumerate(grand_total_values, 1):
                cell = ws.cell(row=row_num, column=col_num, value=value)
                cell.fill = total_fill
                cell.font = total_font
                if col_num > 2:  # Format numeric columns
                    cell.number_format = '#,##0.00'
                cell.border = border
            
            # Auto-adjust column widths
            for col_num in range(1, len(headers) + 1):
                col_letter = get_column_letter(col_num)
                if col_num == 1:  # Line of Business
                    ws.column_dimensions[col_letter].width = 25
                elif col_num == 2:  # Currency
                    ws.column_dimensions[col_letter].width = 10
                elif col_num == 16:  # Approved
                    ws.column_dimensions[col_letter].width = 10
                else:
                    ws.column_dimensions[col_letter].width = 15
            
            # Create Summary by Currency sheet
            ws_summary = wb.create_sheet("Summary by Currency")
            
            summary_headers = [
                'Currency',
                'GWP',
                'UPR Closing',
                'DAC Closing',
                'OCR Closing',
                'IBNR Closing',
                'Claims Paid',
                'Commission Paid',
                'RI Premium Ceded',
                'RI Comm Received'
            ]
            
            for col_num, header in enumerate(summary_headers, 1):
                cell = ws_summary.cell(row=1, column=col_num, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = header_alignment
                cell.border = border
            
            row_num = 2
            for currency_code, group in currency_groups.items():
                values = [
                    currency_code,
                    float(group['totals']['gross_written_premium']),
                    float(group['totals']['unearned_premium_reserve']),
                    float(group['totals']['deferred_acquisition_costs']),
                    float(group['totals']['outstanding_claims_reserve']),
                    float(group['totals']['ibnr_reserve']),
                    float(group['totals']['claims_paid']),
                    float(group['totals']['commission_paid']),
                    float(group['totals']['reinsurance_premium_ceded']),
                    float(group['totals']['reinsurance_commission_received'])
                ]
                
                for col_num, value in enumerate(values, 1):
                    cell = ws_summary.cell(row=row_num, column=col_num, value=value)
                    if col_num > 1:  # Format numeric columns
                        cell.number_format = '#,##0.00'
                    cell.border = border
                row_num += 1
            
            # Grand total row for summary
            grand_total_values = [
                'GRAND TOTAL',
                float(balance_totals['gross_written_premium']),
                float(balance_totals['unearned_premium_reserve']),
                float(balance_totals['deferred_acquisition_costs']),
                float(balance_totals['outstanding_claims_reserve']),
                float(balance_totals['ibnr_reserve']),
                float(balance_totals['claims_paid']),
                float(balance_totals['commission_paid']),
                float(balance_totals['reinsurance_premium_ceded']),
                float(balance_totals['reinsurance_commission_received'])
            ]
            
            for col_num, value in enumerate(grand_total_values, 1):
                cell = ws_summary.cell(row=row_num, column=col_num, value=value)
                cell.fill = total_fill
                cell.font = total_font
                if col_num > 1:  # Format numeric columns
                    cell.number_format = '#,##0.00'
                cell.border = border
            
            # Auto-adjust column widths for summary
            for col_num in range(1, len(summary_headers) + 1):
                col_letter = get_column_letter(col_num)
                if col_num == 1:
                    ws_summary.column_dimensions[col_letter].width = 15
                else:
                    ws_summary.column_dimensions[col_letter].width = 18
            
            # Prepare response
            output = BytesIO()
            wb.save(output)
            output.seek(0)
            
            # Generate filename based on period attributes
            if period.is_year_end:
                period_label = f"YearEnd_{period.year}"
            elif period.month:
                month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", 
                              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
                period_label = f"{month_names[period.month - 1]}_{period.year}"
            elif period.quarter:
                period_label = f"Q{period.quarter}_{period.year}"
            else:
                period_label = f"{period.year}"
            
            filename = f"Raw_Data_Valuation_Period_{period_label}_{period.id}.xlsx"
            response = HttpResponse(
                output.read(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response
            
        except ImportError:
            messages.error(request, "Excel export requires openpyxl library. Please install it.")
            return redirect('staging:raw_data_valuation_period_detail', pk=pk)
        except Exception as e:
            messages.error(request, f"Error exporting data: {str(e)}")
            logger.error(f"Error exporting raw data valuation period: {str(e)}")
            return redirect('staging:raw_data_valuation_period_detail', pk=pk)


class CalculateBalancesView(LoginRequiredMixin, View):
    """Calculate balances from raw data for a valuation period"""
    
    def post(self, request, pk):
        from django.utils import timezone
        
        period = get_object_or_404(ValuationPeriod, pk=pk)
        
        # Check if balances already exist - if so, clear them first
        existing_balances = BalanceCalculationResult.objects.filter(valuation_period=period)
        if existing_balances.exists():
            deleted_count = existing_balances.count()
            existing_balances.delete()
            messages.info(request, f"Cleared {deleted_count} existing balance calculation(s).")
        
        try:
            result = RawDataAggregationService.calculate_balances_for_period(period, user=request.user)
            messages.success(
                request,
                f"Calculated balances: {result['created']} created, {result['updated']} updated. "
                f"Processed {result['contract_count']} contracts and {result['claim_count']} claims."
            )
            if result['errors']:
                messages.warning(request, f"Some errors occurred: {', '.join(result['errors'])}")
        except Exception as e:
            messages.error(request, f"Error calculating balances: {str(e)}")
            logger.error(f"Error calculating balances: {str(e)}")
        
        # Redirect to raw data detail view if coming from raw data view, otherwise regular detail view
        referer = request.META.get('HTTP_REFERER', '')
        if 'raw-data-valuation-periods' in referer:
            return redirect('staging:raw_data_valuation_period_detail', pk=pk)
        return redirect('staging:valuation_period_detail', pk=pk)


class CopyBalancesToIFRS4View(LoginRequiredMixin, View):
    """Copy approved balance calculations to IFRS4Balances"""
    
    def post(self, request, pk):
        from django.utils import timezone
        
        period = get_object_or_404(ValuationPeriod, pk=pk)
        
        # Get approved balance calculations
        approved_calculations = BalanceCalculationResult.objects.filter(
            valuation_period=period,
            is_approved=True
        )
        
        if not approved_calculations.exists():
            messages.warning(request, "No approved balance calculations found. Please approve calculations first.")
            # Redirect to raw data detail view if coming from raw data view, otherwise regular detail view
            referer = request.META.get('HTTP_REFERER', '')
            if 'raw-data-valuation-periods' in referer:
                return redirect('staging:raw_data_valuation_period_detail', pk=pk)
            return redirect('staging:valuation_period_detail', pk=pk)
        
        created_count = 0
        updated_count = 0
        errors = []
        
        for calc in approved_calculations:
            try:
                balance, created = IFRS4Balances.objects.update_or_create(
                    valuation_period=period,
                    line_of_business=calc.line_of_business,
                    currency=calc.currency,
                    defaults={
                        'gross_written_premium': calc.gross_written_premium,
                        'unearned_premium_reserve_opening': calc.unearned_premium_reserve_opening,
                        'unearned_premium_reserve': calc.unearned_premium_reserve,
                        'deferred_acquisition_costs_opening': calc.deferred_acquisition_costs_opening,
                        'deferred_acquisition_costs': calc.deferred_acquisition_costs,
                        'outstanding_claims_reserve_opening': calc.outstanding_claims_reserve_opening,
                        'outstanding_claims_reserve': calc.outstanding_claims_reserve,
                        'ibnr_reserve_opening': calc.ibnr_reserve_opening,
                        'ibnr_reserve': calc.ibnr_reserve,
                        'claims_paid': calc.claims_paid,
                        'commission_paid': calc.commission_paid,
                        'commission_income': calc.commission_income,
                        'acquisition_expenses': calc.acquisition_expenses,
                        'attributable_expenses': calc.attributable_expenses,
                        'reinsurance_premium_ceded': calc.reinsurance_premium_ceded,
                        'reinsurance_commission_received': calc.reinsurance_commission_received,
                        'reinsurance_recoveries': calc.reinsurance_recoveries,
                        'data_source': 'Raw Data Calculation',
                        'created_by': request.user,
                        'updated_by': request.user,
                    }
                )
                
                if created:
                    created_count += 1
                else:
                    updated_count += 1
                    
            except Exception as e:
                errors.append(f"Error copying balance for {calc.line_of_business.code}: {str(e)}")
                logger.error(f"Error copying balance: {str(e)}")
        
        if created_count > 0 or updated_count > 0:
            messages.success(
                request,
                f"Copied balances to IFRS4: {created_count} created, {updated_count} updated."
            )
        if errors:
            messages.warning(request, f"Some errors occurred: {', '.join(errors)}")
        
        # Redirect to raw data detail view if coming from raw data view, otherwise regular detail view
        referer = request.META.get('HTTP_REFERER', '')
        if 'raw-data-valuation-periods' in referer:
            return redirect('staging:raw_data_valuation_period_detail', pk=pk)
        return redirect('staging:valuation_period_detail', pk=pk)


class ApproveBalanceCalculationView(LoginRequiredMixin, View):
    """Approve a balance calculation result"""
    
    def post(self, request, pk, calc_id):
        from django.utils import timezone
        
        period = get_object_or_404(ValuationPeriod, pk=pk)
        calc = get_object_or_404(BalanceCalculationResult, pk=calc_id, valuation_period=period)
        
        calc.is_approved = True
        calc.approved_by = request.user
        calc.approved_at = timezone.now()
        calc.save()
        
        messages.success(request, f"Balance calculation for {calc.line_of_business.code} has been approved.")
        # Redirect to raw data detail view if coming from raw data view, otherwise regular detail view
        referer = request.META.get('HTTP_REFERER', '')
        if 'raw-data-valuation-periods' in referer:
            return redirect('staging:raw_data_valuation_period_detail', pk=pk)
        return redirect('staging:valuation_period_detail', pk=pk)


class ApproveAllBalancesView(LoginRequiredMixin, View):
    """Approve all balance calculations for a period"""
    
    def post(self, request, pk):
        from django.utils import timezone
        
        period = get_object_or_404(ValuationPeriod, pk=pk)
        
        # Get all unapproved balance calculations
        unapproved_calculations = BalanceCalculationResult.objects.filter(
            valuation_period=period,
            is_approved=False
        )
        
        if not unapproved_calculations.exists():
            messages.info(request, "All balance calculations are already approved.")
        else:
            count = unapproved_calculations.update(
                is_approved=True,
                approved_by=request.user,
                approved_at=timezone.now()
            )
            messages.success(request, f"Approved {count} balance calculation(s).")
        
        # Redirect to raw data detail view if coming from raw data view, otherwise regular detail view
        referer = request.META.get('HTTP_REFERER', '')
        if 'raw-data-valuation-periods' in referer:
            return redirect('staging:raw_data_valuation_period_detail', pk=pk)
        return redirect('staging:valuation_period_detail', pk=pk)


class RawDataTemplateView(LoginRequiredMixin, TemplateView):
    """Template view for raw data list page"""
    template_name = 'pages/core/staging/raw_data.html'


class RawClaimsTemplateView(LoginRequiredMixin, TemplateView):
    """Template view for raw claims list page"""
    template_name = 'pages/core/staging/raw_claims.html'


class RawDataListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List view for raw contracts with filtering"""
    model = RawContract
    template_name = 'pages/core/staging/partials/raw_data_list.html'
    context_object_name = 'raw_data'
    paginate_by = 50
    ordering = ['-import_date']
    
    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)
    
    def get_queryset(self):
        from .filters import RawDataFilter
        
        queryset = RawContract.objects.all()
        
        # Get filters from request
        filter_params = dict(self.request.GET.items())
        filter_set = RawDataFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('-import_date')
        
        return filtered_queryset
    
    def get_context_data(self, **kwargs):
        from .filters import RawDataFilter
        
        context = super().get_context_data(**kwargs)
        context['title'] = 'Raw Data'
        context['data_type'] = 'contracts'
        
        # Get counts
        context['contracts_count'] = RawContract.objects.count()
        
        # Add filter form to context
        queryset = RawContract.objects.all()
        filter_params = dict(self.request.GET.items())
        context['filter'] = RawDataFilter(filter_params, queryset=queryset)
        
        # Get import sessions
        context['imports'] = RawDataImport.objects.all().order_by('-import_date')[:20]
        
        return context


class RawClaimsListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List view for raw claims with filtering"""
    model = RawClaim
    template_name = 'pages/core/staging/partials/raw_claims_list.html'
    context_object_name = 'raw_data'
    paginate_by = 50
    ordering = ['-import_date']
    
    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)
    
    def get_queryset(self):
        from .filters import RawDataFilter
        
        queryset = RawClaim.objects.all()
        
        # Get filters from request
        filter_params = dict(self.request.GET.items())
        filter_set = RawDataFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('-import_date')
        
        return filtered_queryset
    
    def get_context_data(self, **kwargs):
        from .filters import RawDataFilter
        
        context = super().get_context_data(**kwargs)
        context['title'] = 'Raw Claims'
        context['data_type'] = 'claims'
        
        # Get counts
        context['claims_count'] = RawClaim.objects.count()
        
        # Add filter form to context
        queryset = RawClaim.objects.all()
        filter_params = dict(self.request.GET.items())
        context['filter'] = RawDataFilter(filter_params, queryset=queryset)
        
        # Get import sessions
        context['imports'] = RawDataImport.objects.all().order_by('-import_date')[:20]
        
        return context


class DownloadRawDataTemplateView(LoginRequiredMixin, View):
    """Download template file for raw data import"""
    
    def get(self, request, *args, **kwargs):
        data_type = kwargs.get('data_type', 'contracts')
        
        from django.http import HttpResponse
        
        # Define headers and sample data based on data type
        # Note: status, earned_premium, and outstanding_amount are computed properties (export only)
        if data_type == 'contracts':
            headers = [
                'contract_number', 'line_of_business_code', 'line_of_business_name',
                'inception_date', 'expiry_date', 'issue_date',
                'premium_amount', 'commission_paid',
                'reinsurance_premium_ceded', 'reinsurance_commission_received',
                'currency_code'
            ]
            # Note: contract_number accepts both contract_number and policy_number from source
            # Note: status is calculated automatically
            # Add sample row
            sample_row = [
                'CNT001', 'MOTOR', 'Motor Insurance',
                '2024-01-01', '2024-12-31', '2024-01-01',
                '10000.00', '1500.00',
                '3000.00', '300.00',
                'USD'
            ]
        elif data_type == 'claims':
            headers = [
                'claim_number', 'contract_number', 'line_of_business_code', 'line_of_business_name',
                'claim_date', 'reported_date', 'paid_date', 'settlement_date',
                'claim_amount', 'paid_amount', 'reserved_amount',
                'currency_code'
            ]
            # Note: contract_number accepts both contract_number and policy_number from source
            # Note: Some claims may not link to a contract (contract_number can be blank)
            # Note: outstanding_amount and status are calculated automatically
            sample_row = [
                'CLM001', 'CNT001', 'MOTOR', 'Motor Insurance',
                '2024-03-15', '2024-03-16', '2024-03-20', '2024-03-20',
                '5000.00', '5000.00', '0.00',
                'USD'
            ]
        elif data_type == 'premiums':
            headers = [
                'premium_id', 'contract_number', 'line_of_business_code', 'line_of_business_name',
                'premium_date', 'due_date', 'received_date',
                'premium_amount', 'written_premium',
                'currency_code'
            ]
            # Note: contract_number accepts both contract_number and policy_number from source
            # Note: unearned_premium, earned_premium, and status are calculated automatically
            sample_row = [
                'PREM001', 'CNT001', 'MOTOR', 'Motor Insurance',
                '2024-01-01', '2024-01-01', '2024-01-01',
                '10000.00', '10000.00',
                'USD'
            ]
        else:
            return HttpResponse('Invalid data type', status=400)
        
        # Create dataset using tablib
        dataset = tablib.Dataset()
        dataset.headers = headers
        dataset.append(sample_row)
        
        # Add empty rows for user to fill
        for _ in range(5):
            dataset.append([''] * len(headers))
        
        # Export to Excel format
        excel_data = dataset.export('xlsx')
        
        # Create response
        response = HttpResponse(
            excel_data,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="raw_data_template_{data_type}.xlsx"'
        
        return response


class RawDataImportTemplateView(LoginRequiredMixin, TemplateView):
    """Template view for raw data imports list page"""
    template_name = 'pages/core/staging/raw_data_imports.html'


class RawDataImportListView(FilterSessionMixin, LoginRequiredMixin, ListView):
    """List view for raw data imports with filtering"""
    model = RawDataImport
    template_name = 'pages/core/staging/partials/raw_data_imports_list.html'
    context_object_name = 'imports'
    paginate_by = 50
    ordering = ['-import_date']
    
    def get(self, request, *args, **kwargs):
        # Merge request and session filters
        merged_filters = self.merge_request_and_session_filters()
        
        # Update request.GET with merged filters for processing
        if merged_filters:
            request.GET = request.GET.copy()
            for key, value in merged_filters.items():
                if key not in request.GET:
                    request.GET[key] = value
        
        return super().get(request, *args, **kwargs)
    
    def get_queryset(self):
        from .filters import RawDataImportFilter
        
        queryset = RawDataImport.objects.all()
        
        # Get filters from request
        filter_params = dict(self.request.GET.items())
        filter_set = RawDataImportFilter(filter_params, queryset=queryset)
        
        # Get the filtered queryset
        filtered_queryset = filter_set.qs
        
        # Apply default ordering if no ordering is specified
        if not self.request.GET.get('o'):
            filtered_queryset = filtered_queryset.order_by('-import_date')
        
        return filtered_queryset
    
    def get_context_data(self, **kwargs):
        from .filters import RawDataImportFilter
        
        context = super().get_context_data(**kwargs)
        context['title'] = 'Raw Data Imports'
        
        # Add filter form to context
        queryset = RawDataImport.objects.all()
        filter_params = dict(self.request.GET.items())
        context['filter'] = RawDataImportFilter(filter_params, queryset=queryset)
        
        return context


class RawDataImportDetailView(LoginRequiredMixin, DetailView):
    """Detail view for a specific raw data import"""
    model = RawDataImport
    template_name = 'pages/core/staging/raw_data_import_detail.html'
    context_object_name = 'import_session'
    pk_url_kwarg = 'pk'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        import_session = self.object
        
        # Get related raw data counts
        context['contracts_count'] = import_session.raw_contracts.count()
        context['claims_count'] = import_session.raw_claims.count()
        context['premiums_count'] = import_session.raw_premiums.count()
        
        # Get recent raw data (first 10 of each type)
        context['recent_contracts'] = import_session.raw_contracts.all()[:10]
        context['recent_claims'] = import_session.raw_claims.all()[:10]
        context['recent_premiums'] = import_session.raw_premiums.all()[:10]
        
        # Calculate success rate
        if import_session.total_records > 0:
            context['success_rate'] = round((import_session.imported_records / import_session.total_records) * 100, 2)
        else:
            context['success_rate'] = 0
        
        return context