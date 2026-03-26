import json
import logging
from datetime import timedelta, datetime
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q, Count, Sum, Avg
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse_lazy, reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.http import require_http_methods
from django.views.generic import ListView, DetailView, CreateView, UpdateView, TemplateView

from .forms import MortalityTableForm, ExpenseAssumptionForm, ExpenseRateForm
from .models import (
    MortalityTable, ExpenseAssumption, ExpenseRate, DiscountCurve, LapseAssumption, RiskAdjustment,
    RiskFreeYieldCurve, RiskFreeYieldPoint, CreditSpread, CreditSpreadTerm,
    EquityMarketIndex, EquityMarketData, VolatilitySurface, VolatilityPoint,
    RealEstateIndex, RealEstateData, ExchangeRate, ExchangeRateData,
    MarketDataCategory
)
from assumptions.models import AssumptionSet
from assumptions.forms import AssumptionSetForm

logger = logging.getLogger(__name__)

# Base Views
class AssumptionBaseView(LoginRequiredMixin):
    """Base view for all assumption views"""
    extra_context = {'sidebar': 'assumptions.html'}



class AssumptionIndexView(View,):
    def get(self, request):
        return redirect('assumptions:dashboard')

# Dashboard View
class AssumptionDashboardView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Assumptions Dashboard'

        # Get recent assumptions
        recent_mortality_tables = MortalityTable.objects.select_related(
            'created_by', 'country'
        ).order_by('-created_at')[:5]
        
        recent_discount_curves = DiscountCurve.objects.select_related(
            'created_by', 'currency'
        ).order_by('-created_at')[:5]
        
        recent_lapse_assumptions = LapseAssumption.objects.select_related(
            'created_by', 'product_type'
        ).order_by('-created_at')[:5]
        
        recent_expense_assumptions = ExpenseAssumption.objects.select_related(
            'created_by', 'product_type'
        ).order_by('-created_at')[:5]
        
        recent_risk_adjustments = RiskAdjustment.objects.select_related(
            'created_by', 'product_type'
        ).order_by('-created_at')[:5]
        
        recent_assumption_sets = AssumptionSet.objects.select_related(
            'created_by'
        ).order_by('-created_at')[:5]

        # Get statistics
        stats = {
            'total_mortality_tables': MortalityTable.objects.count(),
            'total_discount_curves': DiscountCurve.objects.count(),
            'total_expense_assumptions': ExpenseAssumption.objects.count(),
            'total_lapse_assumptions': LapseAssumption.objects.count(),
            'total_risk_adjustments': RiskAdjustment.objects.count(),
            'total_assumption_sets': AssumptionSet.objects.count(),
            'total_yield_curves': RiskFreeYieldCurve.objects.count(),
            'total_credit_spreads': CreditSpread.objects.count(),
            'total_equity_indices': EquityMarketIndex.objects.count(),
            'total_volatility_surfaces': VolatilitySurface.objects.count(),
            'total_exchange_rates': ExchangeRate.objects.count(),
        }

        # Get approved assumption sets
        approved_assumption_sets = AssumptionSet.objects.filter(status='APPROVED').count()
        
        # Get performance metrics for last 30 days
        thirty_days_ago = timezone.now() - timedelta(days=30)
        
        recent_assumptions_count = {
            'mortality_tables': MortalityTable.objects.filter(
                created_at__gte=thirty_days_ago
            ).count(),
            'discount_curves': DiscountCurve.objects.filter(
                created_at__gte=thirty_days_ago
            ).count(),
            'lapse_assumptions': LapseAssumption.objects.filter(
                created_at__gte=thirty_days_ago
            ).count(),
            'expense_assumptions': ExpenseAssumption.objects.filter(
                created_at__gte=thirty_days_ago
            ).count(),
            'risk_adjustments': RiskAdjustment.objects.filter(
                created_at__gte=thirty_days_ago
            ).count(),
            'assumption_sets': AssumptionSet.objects.filter(
                created_at__gte=thirty_days_ago
            ).count(),
        }

        total_recent = sum(recent_assumptions_count.values())
        performance_metrics = {
            'total_assumptions_last_30_days': total_recent,
            'avg_assumptions_per_day': round(total_recent / 30, 2) if total_recent > 0 else 0,
            'most_active_category': max(recent_assumptions_count, key=recent_assumptions_count.get) if recent_assumptions_count and total_recent > 0 else 'None'
        }

        # Get latest exchange rate data
        latest_exchange_data = ExchangeRateData.objects.select_related(
            'exchange_rate', 'exchange_rate__base_currency', 'exchange_rate__quote_currency'
        ).order_by('-observation_date')[:10]
        
        # Get latest assumption set update
        latest_assumption_set = AssumptionSet.objects.order_by('-updated_at').first()
        last_updated = latest_assumption_set.updated_at if latest_assumption_set else None

        # Calculate totals
        total_assumptions = sum([
            stats['total_mortality_tables'],
            stats['total_discount_curves'],
            stats['total_expense_assumptions'],
            stats['total_lapse_assumptions'],
            stats['total_risk_adjustments'],
        ])
        
        total_market_data = sum([
            stats['total_yield_curves'],
            stats['total_credit_spreads'],
            stats['total_equity_indices'],
            stats['total_volatility_surfaces'],
            stats['total_exchange_rates']
        ])

        context.update({
            'recent_mortality_tables': recent_mortality_tables,
            'recent_discount_curves': recent_discount_curves,
            'recent_lapse_assumptions': recent_lapse_assumptions,
            'recent_expense_assumptions': recent_expense_assumptions,
            'recent_risk_adjustments': recent_risk_adjustments,
            'recent_assumption_sets': recent_assumption_sets,
            'stats': stats,
            'performance_metrics': performance_metrics,
            'latest_exchange_data': latest_exchange_data,
            'total_assumptions': total_assumptions,
            'total_market_data': total_market_data,
            'approved_assumption_sets': approved_assumption_sets,
            'last_updated': last_updated,
        })

        return context


# =================================================================================================================
# Assumption Set Views
# =================================================================================================================

class AssumptionSetTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/assumption_sets.html'


class AssumptionSetListView(AssumptionBaseView, ListView):
    model = AssumptionSet
    template_name = 'pages/core/assumptions/partials/assumption_sets_list.html'
    context_object_name = 'assumption_sets'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Assumption Sets'
        return context


class AssumptionSetDetailView(AssumptionBaseView, DetailView):
    model = AssumptionSet
    template_name = 'pages/core/assumptions/assumption_set_detail.html'
    context_object_name = 'assumption_set'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Get all available assumptions for the edit form
        context.update({
            'mortality_tables': MortalityTable.objects.all(),
            'lapse_assumptions': LapseAssumption.objects.all(),
            'expense_assumptions': ExpenseAssumption.objects.all(),
            'discount_curves': DiscountCurve.objects.all(),
            'risk_adjustments': RiskAdjustment.objects.all(),
        })

        return context


class AssumptionSetCreateView(AssumptionBaseView, CreateView):
    model = AssumptionSet
    form_class = AssumptionSetForm
    template_name = 'pages/core/assumptions/forms/assumption_set_form.html'
    success_url = reverse_lazy('assumptions:assumption-sets')

    def form_valid(self, form):
        assumption_set = form.save(commit=False)
        assumption_set.created_by = self.request.user
        assumption_set.save()
        form.save_m2m()
        messages.success(self.request, 'Assumption Set created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response


class AssumptionSetUpdateView(AssumptionBaseView, UpdateView):
    model = AssumptionSet
    form_class = AssumptionSetForm
    template_name = 'pages/core/assumptions/forms/assumption_set_form.html'
    success_url = reverse_lazy('assumptions:assumption-sets')

    def form_valid(self, form):
        assumption_set = form.save(commit=False)
        assumption_set.updated_by = self.request.user
        assumption_set.save()
        form.save_m2m()

        messages.success(self.request, 'Assumption Set updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response


# =================================================================================================================
# Mortality Table Views
# =================================================================================================================



class MortalityTableTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/mortality_tables.html'


class MortalityTableListView(AssumptionBaseView, ListView):
    model = MortalityTable
    template_name = 'pages/core/assumptions/partials/mortality_tables_list.html'
    context_object_name = 'mortality_tables'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Mortality Tables'
        return context


class MortalityTableDetailView(AssumptionBaseView, DetailView):
    model = MortalityTable
    template_name = 'pages/core/assumptions/mortality_table_detail.html'
    context_object_name = 'mortality_table'


class MortalityTableCreateView(AssumptionBaseView, CreateView):
    model = MortalityTable
    template_name = 'pages/core/assumptions/forms/mortality_table_form.html'
    form_class = MortalityTableForm

    success_url = reverse_lazy('assumptions:mortality-tables')

    def form_valid(self, form):
        table = form.save(commit=False)
        table.created_by = self.request.user
        table.table_type = 'mortality'
        table.save()
        messages.success(self.request, 'Mortality Table created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response


class MortalityTableUpdateView(AssumptionBaseView, UpdateView):
    model = MortalityTable
    template_name = 'pages/core/assumptions/forms/mortality_table_form.html'
    form_class = MortalityTableForm
    success_url = reverse_lazy('assumptions:mortality-tables')

    def form_valid(self, form):
        table = form.save(commit=False)
        table.updated_by = self.request.user
        table.save()
        messages.success(self.request, 'Mortality Table updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response


# =================================================================================================================
# Lapse Assumption Views
# =================================================================================================================

class LapseAssumptionTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/lapse_tables.html'


class LapseAssumptionListView(AssumptionBaseView, ListView):
    model = LapseAssumption
    template_name = 'pages/core/assumptions/partials/lapse_tables_list.html'
    context_object_name = 'lapse_assumptions'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Lapse Assumptions'
        return context


class LapseAssumptionDetailView(AssumptionBaseView, DetailView):
    model = LapseAssumption
    template_name = 'pages/core/assumptions/lapse_table_detail.html'
    context_object_name = 'lapse_assumption'


class LapseAssumptionCreateView(AssumptionBaseView, CreateView):
    model = LapseAssumption
    template_name = 'pages/core/assumptions/forms/lapse_assumption_form.html'
    fields = ['code', 'name', 'description', 'product_type', 'effective_date', 'expiry_date', 'lapse_type', 'base_economic_scenario', 'interest_rate_sensitivity']
    success_url = reverse_lazy('assumptions:lapse-tables')

    def form_valid(self, form):
        messages.success(self.request, 'Lapse Assumption created successfully')
        return super().form_valid(form)


class LapseAssumptionUpdateView(AssumptionBaseView, UpdateView):
    model = LapseAssumption
    template_name = 'pages/core/assumptions/forms/lapse_assumption_form.html'
    fields = ['code', 'name', 'description', 'product_type', 'effective_date', 'expiry_date', 'lapse_type', 'base_economic_scenario', 'interest_rate_sensitivity']
    success_url = reverse_lazy('assumptions:lapse-tables')

    def form_valid(self, form):
        messages.success(self.request, 'Lapse Assumption updated successfully')
        return super().form_valid(form)


# =================================================================================================================
# Discount Rate Curve Views
# =================================================================================================================

class DiscountCurveTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/discount_curves.html'


class DiscountCurveListView(AssumptionBaseView, ListView):
    model = DiscountCurve
    template_name = 'pages/core/assumptions/partials/discount_curves_list.html'
    context_object_name = 'discount_curves'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Discount Rate Curves'
        return context


class DiscountCurveDetailView(AssumptionBaseView, DetailView):
    model = DiscountCurve
    template_name = 'pages/core/assumptions/discount_curve_detail.html'
    context_object_name = 'discount_curve'


class DiscountCurveCreateView(AssumptionBaseView, CreateView):
    model = DiscountCurve
    template_name = 'pages/core/assumptions/forms/discount_curve_form.html'
    fields = ['code', 'name', 'description', 'curve_date', 'currency', 'curve_type', 'interpolation_method', 'extrapolation_method', 'data_source', 'validation_status']
    success_url = reverse_lazy('assumptions:discount-rate-curve-list')

    def form_valid(self, form):
        messages.success(self.request, 'Discount Rate Curve created successfully')
        return super().form_valid(form)


class DiscountCurveUpdateView(AssumptionBaseView, UpdateView):
    model = DiscountCurve
    template_name = 'pages/core/assumptions/forms/discount_curve_form.html'
    fields = ['code', 'name', 'description', 'curve_date', 'currency', 'curve_type', 'interpolation_method', 'extrapolation_method', 'data_source', 'validation_status']
    success_url = reverse_lazy('assumptions:discount-rate-curve-list')

    def form_valid(self, form):
        messages.success(self.request, 'Discount Rate Curve updated successfully')
        return super().form_valid(form)


# =================================================================================================================
# Risk Adjustment Method Views
# =================================================================================================================

class RiskAdjustmentMethodTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/risk_adjustment_methods.html'


class RiskAdjustmentMethodListView(AssumptionBaseView, ListView):
    model = RiskAdjustment
    template_name = 'pages/core/assumptions/partials/risk_adjustment_methods_list.html'
    context_object_name = 'risk_adjustment_methods'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Risk Adjustment Methods'
        return context


class RiskAdjustmentMethodDetailView(AssumptionBaseView, DetailView):
    model = RiskAdjustment
    template_name = 'pages/core/assumptions/risk_adjustment_method_detail.html'
    context_object_name = 'risk_adjustment_method'


class RiskAdjustmentMethodCreateView(AssumptionBaseView, CreateView):
    model = RiskAdjustment
    template_name = 'pages/core/assumptions/forms/risk_adjustment_method_form.html'
    fields = ['name', 'description', 'risk_adjustment']
    success_url = reverse_lazy('assumptions:risk-adjustment-method-list')

    def form_valid(self, form):
        messages.success(self.request, 'Risk Adjustment Method created successfully')
        return super().form_valid(form)


class RiskAdjustmentMethodUpdateView(AssumptionBaseView, UpdateView):
    model = RiskAdjustment
    template_name = 'pages/core/assumptions/forms/risk_adjustment_method_form.html'
    fields = ['name', 'description', 'risk_adjustment']
    success_url = reverse_lazy('assumptions:risk-adjustment-method-list')

    def form_valid(self, form):
        messages.success(self.request, 'Risk Adjustment Method updated successfully')
        return super().form_valid(form)


# =================================================================================================================
# Expense Assumption Views
# =================================================================================================================

class ExpenseAssumptionTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/expense_assumptions.html'


class ExpenseAssumptionListView(AssumptionBaseView, ListView):
    model = ExpenseAssumption
    template_name = 'pages/core/assumptions/partials/expense_assumptions_list.html'
    context_object_name = 'expense_assumptions'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Expense Assumptions'
        return context


class ExpenseAssumptionDetailView(AssumptionBaseView, DetailView):
    model = ExpenseAssumption
    template_name = 'pages/core/assumptions/expense_assumption_detail.html'
    context_object_name = 'expense_assumption'


class ExpenseAssumptionCreateView(AssumptionBaseView, CreateView):
    model = ExpenseAssumption
    template_name = 'pages/core/assumptions/forms/expense_assumption_form.html'
    form_class = ExpenseAssumptionForm
    success_url = reverse_lazy('assumptions:expense-assumption-list')

    def form_valid(self, form):
        messages.success(self.request, 'Expense Assumption created successfully')
        return super().form_valid(form)


class ExpenseAssumptionUpdateView(AssumptionBaseView, UpdateView):
    model = ExpenseAssumption
    template_name = 'pages/core/assumptions/forms/expense_assumption_form.html'
    form_class = ExpenseAssumptionForm
    success_url = reverse_lazy('assumptions:expense-assumption-list')

    def form_valid(self, form):
        messages.success(self.request, 'Expense Assumption updated successfully')
        return super().form_valid(form)


# =================================================================================================================
# Expense Rate Views
# =================================================================================================================

class ExpenseRateCreateView(AssumptionBaseView, CreateView):
    model = ExpenseRate
    template_name = 'pages/core/assumptions/forms/expense_rate_form.html'
    form_class = ExpenseRateForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        expense_assumption_pk = self.kwargs.get('expense_assumption_pk')
        context['expense_assumption'] = get_object_or_404(ExpenseAssumption, pk=expense_assumption_pk)
        return context

    def form_valid(self, form):
        expense_assumption_pk = self.kwargs.get('expense_assumption_pk')
        expense_assumption = get_object_or_404(ExpenseAssumption, pk=expense_assumption_pk)
        form.instance.expense_assumption = expense_assumption
        form.instance.created_by = self.request.user
        messages.success(self.request, 'Expense Rate created successfully')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('assumptions:expense-assumption-detail', kwargs={'pk': self.object.expense_assumption.pk})


class ExpenseRateUpdateView(AssumptionBaseView, UpdateView):
    model = ExpenseRate
    template_name = 'pages/core/assumptions/forms/expense_rate_form.html'
    form_class = ExpenseRateForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['expense_assumption'] = self.object.expense_assumption
        return context

    def form_valid(self, form):
        form.instance.updated_by = self.request.user
        messages.success(self.request, 'Expense Rate updated successfully')
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('assumptions:expense-assumption-detail', kwargs={'pk': self.object.expense_assumption.pk})


class ExpenseRateDeleteView(AssumptionBaseView, View):
    def post(self, request, pk):
        expense_rate = get_object_or_404(ExpenseRate, pk=pk)
        expense_assumption_pk = expense_rate.expense_assumption.pk
        expense_rate.delete()
        messages.success(request, 'Expense Rate deleted successfully')
        return redirect('assumptions:expense-assumption-detail', pk=expense_assumption_pk)


# =================================================================================================================
# Risk Free Yield Curve Views
# =================================================================================================================

class RiskFreeYieldCurveTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/risk_free_yield_curves.html'


class RiskFreeYieldCurveListView(AssumptionBaseView, ListView):
    model = RiskFreeYieldCurve
    template_name = 'pages/core/assumptions/partials/risk_free_yield_curves_list.html'
    context_object_name = 'risk_free_yield_curves'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Risk Free Yield Curves'
        return context


class RiskFreeYieldCurveDetailView(AssumptionBaseView, DetailView):
    model = RiskFreeYieldCurve
    template_name = 'pages/core/assumptions/risk_free_yield_curve_detail.html'
    context_object_name = 'risk_free_yield_curve'


class RiskFreeYieldCurveCreateView(AssumptionBaseView, CreateView):
    model = RiskFreeYieldCurve
    template_name = 'pages/core/assumptions/forms/risk_free_yield_curve_form.html'
    fields = ['code', 'name', 'description', 'curve_date', 'currency', 'country', 'curve_type', 'interpolation_method']
    success_url = reverse_lazy('assumptions:risk-free-yield-curve-list')

    def form_valid(self, form):
        messages.success(self.request, 'Risk Free Yield Curve created successfully')
        return super().form_valid(form)


class RiskFreeYieldCurveUpdateView(AssumptionBaseView, UpdateView):
    model = RiskFreeYieldCurve
    template_name = 'pages/core/assumptions/forms/risk_free_yield_curve_form.html'
    fields = ['code', 'name', 'description', 'curve_date', 'currency', 'country', 'curve_type', 'interpolation_method']
    success_url = reverse_lazy('assumptions:risk-free-yield-curve-list')

    def form_valid(self, form):
        messages.success(self.request, 'Risk Free Yield Curve updated successfully')
        return super().form_valid(form)


# =================================================================================================================
# Credit Spread Views
# =================================================================================================================

class CreditSpreadTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/credit_spreads.html'


class CreditSpreadListView(AssumptionBaseView, ListView):
    model = CreditSpread
    template_name = 'pages/core/assumptions/partials/credit_spreads_list.html'
    context_object_name = 'credit_spreads'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Credit Spreads'
        return context


class CreditSpreadDetailView(AssumptionBaseView, DetailView):
    model = CreditSpread
    template_name = 'pages/core/assumptions/credit_spread_detail.html'
    context_object_name = 'credit_spread'


class CreditSpreadCreateView(AssumptionBaseView, CreateView):
    model = CreditSpread
    template_name = 'pages/core/assumptions/forms/credit_spread_form.html'
    fields = ['name', 'description', 'credit_spread']
    success_url = reverse_lazy('assumptions:credit-spread-list')

    def form_valid(self, form):
        messages.success(self.request, 'Credit Spread created successfully')
        return super().form_valid(form)


class CreditSpreadUpdateView(AssumptionBaseView, UpdateView):
    model = CreditSpread
    template_name = 'pages/core/assumptions/forms/credit_spread_form.html'
    fields = ['name', 'description', 'credit_spread']
    success_url = reverse_lazy('assumptions:credit-spread-list')

    def form_valid(self, form):
        messages.success(self.request, 'Credit Spread updated successfully')
        return super().form_valid(form)


# =================================================================================================================
# Equity Market Index Views
# =================================================================================================================

class EquityMarketIndexTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/equity_market_indices.html'


class EquityMarketIndexListView(AssumptionBaseView, ListView):
    model = EquityMarketIndex
    template_name = 'pages/core/assumptions/partials/equity_market_indices_list.html'
    context_object_name = 'equity_market_indices'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Equity Market Indices'
        return context


class EquityMarketIndexDetailView(AssumptionBaseView, DetailView):
    model = EquityMarketIndex
    template_name = 'pages/core/assumptions/equity_market_index_detail.html'
    context_object_name = 'equity_market_index'


class EquityMarketIndexCreateView(AssumptionBaseView, CreateView):
    model = EquityMarketIndex
    template_name = 'pages/core/assumptions/forms/equity_market_index_form.html'
    fields = ['code', 'name', 'description', 'index_type', 'currency', 'country', 'index_provider', 'bloomberg_ticker', 'reuters_ric', 'number_of_constituents', 'market_cap_billions']
    success_url = reverse_lazy('assumptions:equity-market-index-list')

    def form_valid(self, form):
        messages.success(self.request, 'Equity Market Index created successfully')
        return super().form_valid(form)


class EquityMarketIndexUpdateView(AssumptionBaseView, UpdateView):
    model = EquityMarketIndex
    template_name = 'pages/core/assumptions/forms/equity_market_index_form.html'
    fields = ['code', 'name', 'description', 'index_type', 'currency', 'country', 'index_provider', 'bloomberg_ticker', 'reuters_ric', 'number_of_constituents', 'market_cap_billions']
    success_url = reverse_lazy('assumptions:equity-market-index-list')

    def form_valid(self, form):
        messages.success(self.request, 'Equity Market Index updated successfully')
        return super().form_valid(form)


# =================================================================================================================
# Volatility Surface Views
# =================================================================================================================

class VolatilitySurfaceTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/volatility_surfaces.html'


class VolatilitySurfaceListView(AssumptionBaseView, ListView):
    model = VolatilitySurface
    template_name = 'pages/core/assumptions/partials/volatility_surfaces_list.html'
    context_object_name = 'volatility_surfaces'
    ordering = ['-created_at']

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Volatility Surfaces'
        return context


class VolatilitySurfaceDetailView(AssumptionBaseView, DetailView):
    model = VolatilitySurface
    template_name = 'pages/core/assumptions/volatility_surface_detail.html'
    context_object_name = 'volatility_surface'


class VolatilitySurfaceCreateView(AssumptionBaseView, CreateView):
    model = VolatilitySurface
    template_name = 'pages/core/assumptions/forms/volatility_surface_form.html'
    fields = ['name', 'description', 'volatility_surface']
    success_url = reverse_lazy('assumptions:volatility-surface-list')

    def form_valid(self, form):
        messages.success(self.request, 'Volatility Surface created successfully')
        return super().form_valid(form)


class VolatilitySurfaceUpdateView(AssumptionBaseView, UpdateView):
    model = VolatilitySurface
    template_name = 'pages/core/assumptions/forms/volatility_surface_form.html'
    fields = ['name', 'description', 'volatility_surface']
    success_url = reverse_lazy('assumptions:volatility-surface-list')

    def form_valid(self, form):
        messages.success(self.request, 'Volatility Surface updated successfully')
        return super().form_valid(form)


# =================================================================================================================
# Exchange Rate Views
# =================================================================================================================

class ExchangeRateTemplateView(AssumptionBaseView, TemplateView):
    template_name = 'pages/core/assumptions/exchange_rates.html'


class ExchangeRateListView(AssumptionBaseView, ListView):
    """View for listing exchange rates"""
    model = ExchangeRate
    template_name = "pages/core/assumptions/partials/exchange_rates_list.html"
    context_object_name = "exchange_rates"
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = ExchangeRate.objects.select_related('base_currency', 'quote_currency', 'category')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = (queryset.filter(name__icontains=search_query) |
                        queryset.filter(code__icontains=search_query))

        # Apply filters if provided
        rate_type = self.request.GET.get('rate_type')
        if rate_type:
            queryset = queryset.filter(rate_type=rate_type)

        base_currency = self.request.GET.get('base_currency')
        if base_currency:
            queryset = queryset.filter(base_currency__code=base_currency)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Exchange Rates'
        return context


class ExchangeRateDetailView(AssumptionBaseView, DetailView):
    model = ExchangeRate
    template_name = 'pages/core/assumptions/exchange_rate_detail.html'
    context_object_name = 'exchange_rate'


class ExchangeRateCreateView(AssumptionBaseView, CreateView):
    model = ExchangeRate
    template_name = 'pages/core/assumptions/forms/exchange_rate_form.html'
    fields = ['code', 'name', 'description', 'base_currency', 'quote_currency', 'rate_type', 'data_source', 'data_provider']
    success_url = reverse_lazy('assumptions:exchange-rate-list')

    def form_valid(self, form):
        messages.success(self.request, 'Exchange Rate created successfully')
        return super().form_valid(form)


class ExchangeRateUpdateView(AssumptionBaseView, UpdateView):
    model = ExchangeRate
    template_name = 'pages/core/assumptions/forms/exchange_rate_form.html'
    fields = ['code', 'name', 'description', 'base_currency', 'quote_currency', 'rate_type', 'data_source', 'data_provider']
    success_url = reverse_lazy('assumptions:exchange-rate-list')

    def form_valid(self, form):
        messages.success(self.request, 'Exchange Rate updated successfully')
        return super().form_valid(form)

