import tablib
import threading
import logging
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin

from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import TemplateView, ListView, DetailView, CreateView, UpdateView

from accounts.models import User
from assumptions.resources import (
    MortalityTableResource, LapseAssumptionResource, ExpenseAssumptionResource,
    DiscountCurveResource, RiskAdjustmentResource
)
from core.admin import CountryResource, CurrencyResource, BusinessUnitResource
from .admin import ClaimResource, ClaimPaymentResource, PremiumPaymentResource
from .forms import ProductLineForm, ProductTypeForm, PortfolioForm, CohortGroupForm, InsuranceContractForm, ClaimForm, \
    ClaimPaymentForm, PremiumPaymentForm, CommissionForm, ValidationSessionForm
from .temp_mixins import DataImportMixin
from .models import ProductLine, ProductType, Portfolio, CohortGroup, InsuranceContract, ImportHistory, Claim, ClaimPayment, \
    PremiumPayment, ReinsuranceCoverage, Commission, IFRS17ValidationSession, IFRS17ValidationError
from .services import IFRS17ValidationService
from django_tenants.utils import schema_context, tenant_context
from tenants.models import Tenant
from .resources import ProductLineResource, ProductTypeResource, CohortGroupResource, InsuranceContractResource, \
    PortfolioResource


# Base Views
class DataManagementBaseView(LoginRequiredMixin):
    """Base view for all data management views"""
    extra_context = {'sidebar': 'datamanagement.html'}




class DataManagementIndexView(View):
    def get(self, request, *args, **kwargs):
        return redirect('data_management:dashboard')

# Dashboard View
class DataManagementView(DataManagementBaseView, TemplateView):
    """Main view for the Data Management section"""
    template_name = "pages/core/data-management/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        try:
            # Add summary statistics for the dashboard
            context['product_line_count'] = ProductLine.objects.count()
            context['product_type_count'] = ProductType.objects.count()
            context['cohort_group_count'] = CohortGroup.objects.count()
            context['contract_count'] = InsuranceContract.objects.count()
            context['portfolio_count'] = Portfolio.objects.count()
            context['claim_count'] = Claim.objects.count()
            context['premium_payment_count'] = PremiumPayment.objects.count()

            # Get recent contracts
            context['recent_contracts'] = InsuranceContract.objects.select_related(
                'product_type', 'product_type__portfolio',
            ).order_by('-created_at')[:5]

            # Get active product lines
            context['active_product_lines'] = ProductLine.objects.filter(is_active=True)
            
            # Get active portfolios
            context['active_portfolios'] = Portfolio.objects.select_related('business_unit')[:6]
            
            # Get recent claims
            context['recent_claims'] = Claim.objects.select_related(
                'contract', 'contract__cohort_group'
            ).order_by('-reported_date')[:5]
            
            # Get recent premium payments
            context['recent_premium_payments'] = PremiumPayment.objects.select_related(
                'contract', 'contract__cohort_group'
            ).order_by('-due_date')[:5]
        except Exception as e:
            context['error_message'] = str(e)
            context['product_line_count'] = 0
            context['product_type_count'] = 0
            context['cohort_group_count'] = 0
            context['contract_count'] = 0
            context['portfolio_count'] = 0
            context['claim_count'] = 0
            context['premium_payment_count'] = 0
            context['recent_contracts'] = []
            context['active_product_lines'] = []
            context['active_portfolios'] = []
            context['recent_claims'] = []
            context['recent_premium_payments'] = []

        return context


# ==============================================================================================================
#   Product Lines
# ==============================================================================================================
class ProductLineTemplateView(DataManagementBaseView, TemplateView):
    template_name = 'pages/core/data-management/product_lines.html'


class ProductLineListView(DataManagementBaseView, ListView):
    """View for listing product lines"""
    model = ProductLine
    template_name = "pages/core/data-management/partials/product_lines_list.html"
    context_object_name = "product_lines"
    # ordering = ['-created_at']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = ProductLine.objects.select_related('business_unit')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = (queryset.filter(name__icontains=search_query) |
                        queryset.filter(code__icontains=search_query)
                        )

        # Apply status filter if provided
        status_filter = self.request.GET.get('status') or self.request.POST.get('status')
        if status_filter:
            is_active = status_filter == 'active'
            queryset = queryset.filter(is_active=is_active)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Product Lines'
        return context


class ProductLineDetailView(DataManagementBaseView, DetailView):
    model = ProductLine
    template_name = 'pages/core/data-management/product_line_detail.html'
    context_object_name = 'product_line'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['product_types'] = self.object.product_types.all()
        context['cohort_groups'] = CohortGroup.objects.filter(
            portfolio__product_types__product_line=self.object).all()
        return context


class ProductLineCreateView(DataManagementBaseView, CreateView):
    model = ProductLine
    form_class = ProductLineForm
    template_name = 'pages/core/data-management/forms/product_line_form.html'
    success_url = reverse_lazy('data_management:product_lines')

    def form_valid(self, form):
        product_line = form.save(commit=False)
        product_line.created_by = self.request.user
        product_line.save()
        form.save_m2m()
        messages.success(self.request, 'Product Line created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)



class ProductLineUpdateView(DataManagementBaseView, UpdateView):
    model = ProductLine
    form_class = ProductLineForm
    template_name = 'pages/core/data-management/forms/product_line_form.html'
    success_url = reverse_lazy('data_management:product_lines')

    def form_valid(self, form):
        product_line = form.save(commit=False)
        product_line.updated_by = self.request.user
        product_line.save()
        form.save_m2m()
        messages.success(self.request, 'Product Line updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ==============================================================================================================
#   Portfolios
# ==============================================================================================================
class PortfolioTemplateView(DataManagementBaseView, TemplateView):
    template_name = 'pages/core/data-management/portfolios.html'


class PortfolioListView(DataManagementBaseView, ListView):
    """View for listing portfolios"""
    model = Portfolio
    template_name = "pages/core/data-management/partials/portfolios_list.html"
    context_object_name = "portfolios"
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = Portfolio.objects.select_related('business_unit').prefetch_related('product_types')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = (queryset.filter(name__icontains=search_query) |
                        queryset.filter(code__icontains=search_query))

        # Apply filters if provided
        business_unit = self.request.GET.get('business_unit')
        if business_unit:
            queryset = queryset.filter(business_unit__code=business_unit)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Portfolios'
        return context


class PortfolioDetailView(DataManagementBaseView, DetailView):
    model = Portfolio
    template_name = 'pages/core/data-management/portfolio_detail.html'
    context_object_name = 'portfolio'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['product_types'] = self.object.product_types.all()
        context['cohort_groups'] = CohortGroup.objects.filter(portfolio=self.object).all()
        return context


class PortfolioCreateView(DataManagementBaseView, CreateView):
    model = Portfolio
    form_class = PortfolioForm
    template_name = 'pages/core/data-management/forms/portfolio_form.html'
    success_url = reverse_lazy('data_management:portfolios')

    def form_valid(self, form):
        portfolio = form.save(commit=False)
        portfolio.created_by = self.request.user
        portfolio.save()
        form.save_m2m()
        messages.success(self.request, 'Portfolio created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class PortfolioUpdateView(DataManagementBaseView, UpdateView):
    model = Portfolio
    form_class = PortfolioForm
    template_name = 'pages/core/data-management/forms/portfolio_form.html'
    success_url = reverse_lazy('data_management:portfolios')

    def form_valid(self, form):
        portfolio = form.save(commit=False)
        portfolio.updated_by = self.request.user
        portfolio.save()
        form.save_m2m()
        messages.success(self.request, 'Portfolio updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ==============================================================================================================
#   Commissions
# ==============================================================================================================
class CommissionTemplateView(DataManagementBaseView, TemplateView):
    template_name = 'pages/core/data-management/commissions.html'


class CommissionListView(DataManagementBaseView, ListView):
    """View for listing commissions"""
    model = Commission
    template_name = "pages/core/data-management/partials/commissions_list.html"
    context_object_name = "commissions"
    # ordering = ['-created_at']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = Commission.objects.select_related('contract')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = (queryset.filter(payee_name__icontains=search_query) |
                        queryset.filter(payee_code__icontains=search_query) |
                        queryset.filter(contract__contract_number__icontains=search_query)
                        )

        # Apply status filter if provided
        status_filter = self.request.GET.get('status') or self.request.POST.get('status')
        if status_filter:
            queryset = queryset.filter(payment_status=status_filter)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Commissions'
        return context


class CommissionDetailView(DataManagementBaseView, DetailView):
    model = Commission
    template_name = 'pages/core/data-management/commission_detail.html'
    context_object_name = 'commission'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Add any additional context if needed
        return context


class CommissionCreateView(DataManagementBaseView, CreateView):
    model = Commission
    form_class = CommissionForm
    template_name = 'pages/core/data-management/forms/commission_form.html'
    success_url = reverse_lazy('data_management:commissions')

    def form_valid(self, form):
        commission = form.save(commit=False)
        commission.created_by = self.request.user
        commission.save()
        form.save_m2m()
        messages.success(self.request, 'Commission created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class CommissionUpdateView(DataManagementBaseView, UpdateView):
    model = Commission
    form_class = CommissionForm
    template_name = 'pages/core/data-management/forms/commission_form.html'
    success_url = reverse_lazy('data_management:commissions')

    def form_valid(self, form):
        commission = form.save(commit=False)
        commission.updated_by = self.request.user
        commission.save()
        form.save_m2m()
        messages.success(self.request, 'Commission updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ==============================================================================================================
#   Product Types
# ==============================================================================================================
class ProductTypeTemplateView(DataManagementBaseView, TemplateView):
    template_name = 'pages/core/data-management/product_types.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'measurement_model_choices': ProductType.MEASUREMENT_MODEL_CHOICES,
            'portfolio_choices': Portfolio.objects.values_list('code', flat=True),
        })
        return context


class ProductTypeListView(DataManagementBaseView, ListView):
    """View for listing product types"""
    model = ProductType
    template_name = "pages/core/data-management/partials/product_types_list.html"
    context_object_name = "product_types"
    # ordering = ['-created_at']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = ProductType.objects.select_related('product_line')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = (queryset.filter(name__icontains=search_query) | queryset.filter(code__icontains=search_query))

        # Apply filters if provided
        product_line = self.request.GET.get('product_line')
        if product_line:
            queryset = queryset.filter(product_line__code=product_line)

        portfolio = self.request.GET.get('portfolio')
        if portfolio:
            queryset = queryset.filter(portfolio__code=portfolio)

        measurement_model = self.request.GET.get('measurement_model')
        if measurement_model:
            queryset = queryset.filter(measurement_model=measurement_model)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Product Types'
        return context


class ProductTypeCreateView(DataManagementBaseView, CreateView):
    model = ProductType
    form_class = ProductTypeForm
    template_name = 'pages/core/data-management/forms/product_type_form.html'
    success_url = reverse_lazy('data_management:product_types')

    def form_valid(self, form):
        product_type = form.save(commit=False)
        product_type.created_by = self.request.user
        product_type.save()
        messages.success(self.request, 'Product Type created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ProductTypeDetailView(DataManagementBaseView, DetailView):
    model = ProductType
    template_name = 'pages/core/data-management/product_type_detail.html'
    context_object_name = 'product_type'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # context['cohort_groups'] = self.object.cohort_groups.all()
        return context


class ProductTypeUpdateView(DataManagementBaseView, UpdateView):
    model = ProductType
    form_class = ProductTypeForm
    template_name = 'pages/core/data-management/forms/product_type_form.html'
    success_url = reverse_lazy('data_management:product_types')

    def form_valid(self, form):
        product_type = form.save(commit=False)
        product_type.updated_by = self.request.user
        product_type.save()
        form.save_m2m()
        messages.success(self.request, 'Product Type updated successfully')
        response = HttpResponse(status=204)
        if next_page := self.request.GET.get("next"):
            response['HX-Redirect'] =  next_page
        else:
            response['HX-Redirect'] =  self.success_url
        return response

    def form_invalid(self, form):
        print("form invalid", form.errors)
        context = dict(form=form, object=self.object)
        return render(self.request, self.template_name, context)


# ==============================================================================================================
#   Cohort Groups
# ==============================================================================================================
class CohortGroupTemplateView(DataManagementBaseView, TemplateView):
    template_name = 'pages/core/data-management/cohort_groups.html'


class CohortGroupListView(DataManagementBaseView, ListView):
    """View for listing cohort groups"""
    model = CohortGroup
    template_name = "pages/core/data-management/partials/cohort_groups_list.html"
    context_object_name = "cohort_groups"
    # ordering = ['-issue_year', 'code']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = CohortGroup.objects.select_related('portfolio')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = (queryset.filter(name__icontains=search_query) |
                        queryset.filter(code__icontains=search_query))

        # Apply filters if provided
        portfolio = self.request.GET.get('portfolio')
        if portfolio:
            queryset = queryset.filter(portfolio__code=portfolio)

        issue_year = self.request.GET.get('issue_year')
        if issue_year:
            queryset = queryset.filter(issue_year=issue_year)

        profitability_group = self.request.GET.get('profitability_group')
        if profitability_group:
            queryset = queryset.filter(profitability_group=profitability_group)

        valuation_status = self.request.GET.get('valuation_status')
        if valuation_status:
            queryset = queryset.filter(valuation_status=valuation_status)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Cohort Groups'
        return context


class CohortGroupDetailView(DataManagementBaseView, DetailView):
    model = CohortGroup
    template_name = 'pages/core/data-management/cohort_groups_detail.html'
    context_object_name = 'cohort_group'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['contracts'] = self.object.contracts.all()
        return context


class CohortGroupCreateView(DataManagementBaseView, CreateView):
    model = CohortGroup
    form_class = CohortGroupForm
    template_name = 'pages/core/data-management/forms/cohort_group_form.html'
    success_url = reverse_lazy('data_management:cohort_groups')

    def form_valid(self, form):
        cohort_group = form.save(commit=False)
        cohort_group.created_by = self.request.user
        cohort_group.save()
        form.save_m2m()
        messages.success(self.request, 'Cohort Group created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class CohortGroupUpdateView(DataManagementBaseView, UpdateView):
    model = CohortGroup
    form_class = CohortGroupForm
    template_name = 'pages/core/data-management/forms/cohort_group_form.html'
    success_url = reverse_lazy('data_management:cohort_groups')

    def form_valid(self, form):
        cohort_group = form.save(commit=False)
        cohort_group.updated_by = self.request.user
        cohort_group.save()
        form.save_m2m()
        messages.success(self.request, 'Cohort Group updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ==============================================================================================================
#   Insurance Contracts
# ==============================================================================================================
class InsuranceContractTemplateView(DataManagementBaseView, TemplateView):
    template_name = 'pages/core/data-management/insurance_contracts.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Insurance Contracts'

        # Add cohort groups for filter dropdown
        context['cohort_groups'] = CohortGroup.objects.filter(is_active=True).order_by('name')
        context['contract_types'] = InsuranceContract.CONTRACT_TYPE_CHOICES

        return context


class InsuranceContractListView(DataManagementBaseView, ListView):
    """View for listing insurance contracts"""
    model = InsuranceContract
    template_name = "pages/core/data-management/partials/insurance_contracts_list.html"
    context_object_name = "contracts"
    ordering = ['-created_at']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = InsuranceContract.objects.select_related(
            # 'cohort_group',
            'product_type',
            'contract_currency'
        ).order_by('-created_at')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = queryset.filter(contract_number__icontains=search_query)

        # Apply filters if provided
        cohort_group = self.request.GET.get('cohort_group')
        if cohort_group:
            queryset = queryset.filter(cohort_group__code=cohort_group)

        contract_status = self.request.GET.get('contract_status')
        if contract_status:
            queryset = queryset.filter(contract_status=contract_status)

        contract_type = self.request.GET.get('contract_type')
        if contract_type:
            queryset = queryset.filter(contract_type=contract_type)

        premium_frequency = self.request.GET.get('premium_frequency')
        if premium_frequency:
            queryset = queryset.filter(premium_frequency=premium_frequency)

        currency = self.request.GET.get('currency')
        if currency:
            queryset = queryset.filter(contract_currency__code=currency)

        # Jurisdiction filter removed as policy_jurisdiction field no longer exists

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Insurance Contracts'
        return context

    def get(self, request, *args, **kwargs):
        """Handle GET requests with HTMX support"""
        self.object_list = self.get_queryset()
        context = self.get_context_data()

        if request.headers.get('HX-Request'):
            # Return only the partial template for HTMX requests
            return render(request, self.template_name, context)
        else:
            # Return full page for non-HTMX requests
            return render(request, 'pages/core/data-management/insurance_contracts.html', context)


class InsuranceContractDetailView(DataManagementBaseView, DetailView):
    model = InsuranceContract
    template_name = 'pages/core/data-management/insurance_contract_detail.html'
    context_object_name = 'contract'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        contract = self.get_object()

        # Add IFRS 17 specific context data
        context.update({
            # Contract boundaries - OneToOne relationship
            'contract_boundary': getattr(contract, 'boundary', None),

            # Coverage units
            'coverage_units': contract.coverage_units.all().order_by('period_start_date'),

            # Liability components
            'liability_components': contract.liability_components.all().order_by('-valuation_date'),

            # Contract modifications
            'contract_modifications': contract.modifications.all().order_by('-modification_date'),

            # Investment components
            'investment_components': contract.investment_components.all().order_by('component_name'),

            # Discretionary participation features
            'dpf_component': getattr(contract, 'discretionary_participation', None),

            # Calculated properties
            'calculated_fields': {
                'policy_term_years': contract.policy_term,
                'insured_age_at_entry': contract.insured_age_at_entry,
                'current_age': contract.current_age,
                'years_in_force': contract.years_in_force,
                'remaining_term': contract.remaining_term,
                'is_active': contract.is_active,
                'is_lapsed': contract.is_lapsed,
                'is_matured': contract.is_matured,
                'is_surrendered': contract.is_surrendered,
            },

            # IFRS 17 measurement model information
            'measurement_model_info': {
                'model': contract.measurement_model,
                'is_general_model': contract.measurement_model == 'GMM',
                'is_paa': contract.measurement_model == 'PAA',
                'is_vfa': contract.measurement_model == 'VFA',
            },

            # Contract grouping information
            'grouping_info': {
                'cohort_group': contract.cohort_group,
                'product_line': contract.product_line,
                'product_type': contract.product_type,
                'profitability_group': contract.cohort_group.profitability_group if contract.cohort_group else None,
                'annual_cohort': contract.cohort_group.issue_year if contract.cohort_group else None,
            },

            # Financial summary
            'financial_summary': {
                'sum_assured': contract.sum_assured,
                'total_premium': contract.total_premium,
                'premium_frequency': contract.premium_frequency,
                'total_premiums_paid': contract.total_premiums_paid,
                'surrender_value': contract.surrender_value,
            },

            # Contract status and dates
            'status_info': {
                'contract_status': contract.contract_status,
                'inception_date': contract.inception_date,
                'maturity_date': contract.maturity_date,
                'last_premium_date': contract.last_premium_date,
                'next_premium_due_date': contract.next_premium_due_date,
            },

            # Audit information
            'audit_info': {
                'created_at': contract.created_at,
                'updated_at': contract.updated_at,
                'created_by': contract.created_by,
                'updated_by': contract.updated_by,
            }
        })

        return context


class ImportHistoryDetailView(DataManagementBaseView, DetailView):
    model = ImportHistory
    template_name = 'pages/core/data-management/import_history_detail.html'
    context_object_name = 'import_record'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        import_record = self.get_object()
        success_records = import_record.created_count + import_record.updated_count + import_record.skipped_count
        # Add import history specific context data
        context.update({
            # Import results summary
            'import_results': {
                'total_rows': import_record.total_rows,
                'imported_count': import_record.imported_count,
                'created_count': import_record.created_count,
                'updated_count': import_record.updated_count,
                'skipped_count': import_record.skipped_count,
                'error_count': import_record.error_count,
            },

            # File information
            'file_info': {
                'file_name': import_record.file_name,
                'file_size': import_record.file_size,
                'resource_type': import_record.resource_type,
                'resource_type_display': import_record.get_resource_type_display(),
            },

            # Status and timing information
            'status_info': {
                'status': import_record.status,
                'status_display': import_record.get_status_display(),
                'start_time': import_record.start_time,
                'end_time': import_record.end_time,
                # 'duration': import_record.duration_seconds,
                'duration_seconds': import_record.duration_seconds,
            },

            # Error information
            'error_info': {
                'error_message': import_record.error_message,
                'error_details': import_record.error_details,
                'has_errors': bool(import_record.error_message or import_record.error_details),
            },

            # Calculated properties
            'calculated_fields': {
                'success_rate': (success_records / import_record.total_rows * 100) if import_record.total_rows > 0 else 0,
                'error_rate': (import_record.error_count / import_record.total_rows * 100) if import_record.total_rows > 0 else 0,
                'is_completed': import_record.status in ['SUCCESS', 'WARNING', 'FAILED'],
                'is_successful': import_record.status == 'SUCCESS',
                'has_warnings': import_record.status == 'WARNING',
                'has_failed': import_record.status == 'FAILED',
                'is_in_progress': import_record.status == 'IN_PROGRESS',
            },

            # Performance metrics for direct template access
            'success_rate': (import_record.imported_count / import_record.total_rows * 100) if import_record.total_rows > 0 else 0,
            'processing_speed': (import_record.total_rows / import_record.duration_seconds) if import_record.duration_seconds and import_record.duration_seconds > 0 else 0,
            'progress_percentage': ((success_records + import_record.error_count) / import_record.total_rows * 100) if import_record.total_rows > 0 else 0,

            # Audit information
            'audit_info': {
                'created_at': import_record.created_at,
                'updated_at': import_record.updated_at,
                'created_by': import_record.created_by,
                'updated_by': import_record.updated_by,
            }
        })

        return context


class InsuranceContractCreateView(DataManagementBaseView, CreateView):
    model = InsuranceContract
    form_class = InsuranceContractForm
    template_name = 'pages/core/data-management/forms/insurance_contract_form.html'
    success_url = reverse_lazy('data_management:insurance-contracts')

    def form_valid(self, form):
        contract = form.save(commit=False)
        contract.created_by = self.request.user
        contract.save()
        form.save_m2m()
        messages.success(self.request, 'Insurance Contract created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class InsuranceContractUpdateView(DataManagementBaseView, UpdateView):
    model = InsuranceContract
    form_class = InsuranceContractForm
    template_name = 'pages/core/data-management/forms/insurance_contract_form.html'
    success_url = reverse_lazy('data_management:insurance-contracts')

    def form_valid(self, form):
        contract = form.save(commit=False)
        contract.updated_by = self.request.user
        contract.save()
        form.save_m2m()
        messages.success(self.request, 'Insurance Contract updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ==============================================================================================================
# Data Import Views
# ==============================================================================================================

class CountryImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing product lines"""
    resource_class = CountryResource
    template_name = 'pages/core/data-management/import.html'

class CurrencyImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing product lines"""
    resource_class = CurrencyResource
    template_name = 'pages/core/data-management/import.html'

class BusinessUnitImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing product lines"""
    resource_class = BusinessUnitResource
    template_name = 'pages/core/data-management/import.html'


class ProductLineImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing product lines"""
    resource_class = ProductLineResource
    template_name = 'pages/core/data-management/import.html'

class PortfolioImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing product lines"""
    resource_class = PortfolioResource
    template_name = 'pages/core/data-management/import.html'


class ProductTypeImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing product types"""
    resource_class = ProductTypeResource
    template_name = 'pages/core/data-management/import.html'


class CohortGroupImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing cohort groups"""
    resource_class = CohortGroupResource
    template_name = 'pages/core/data-management/import.html'


class InsuranceContractImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing insurance contracts"""
    resource_class = InsuranceContractResource
    template_name = 'pages/core/data-management/import.html'


class ClaimImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing claims"""
    resource_class = ClaimResource
    template_name = 'pages/core/data-management/import.html'


class PremiumImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing premiums"""
    resource_class = PremiumPaymentResource
    template_name = 'pages/core/data-management/import.html'


class MortalityTableImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing mortality tables"""
    resource_class = MortalityTableResource
    template_name = 'pages/core/data-management/import.html'


class LapseAssumptionImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing lapse assumptions"""
    resource_class = LapseAssumptionResource
    template_name = 'pages/core/data-management/import.html'


class ExpenseAssumptionImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing expense assumptions"""
    resource_class = ExpenseAssumptionResource
    template_name = 'pages/core/data-management/import.html'


class DiscountCurveImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing discount curves"""
    resource_class = DiscountCurveResource
    template_name = 'pages/core/data-management/import.html'


class RiskAdjustmentImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing risk adjustments"""
    resource_class = RiskAdjustmentResource
    template_name = 'pages/core/data-management/import.html'


class TemplateDownloadView(DataManagementBaseView, TemplateView):
    """View for downloading import templates"""

    def get(self, request, *args, **kwargs):
        """Download template for specified resource type"""
        resource_map = {
            'countries': CountryResource,
            'currencies': CurrencyResource,
            'business-units': BusinessUnitResource,
            'product-lines': ProductLineResource,
            'portfolios': PortfolioResource,
            'product-types': ProductTypeResource,
            'cohort-groups': CohortGroupResource,
            'contracts': InsuranceContractResource,
            'claims': ClaimResource,
            'premiums': PremiumPaymentResource,
            'mortality': MortalityTableResource,
            'lapse': LapseAssumptionResource,
            'expense': ExpenseAssumptionResource,
            'discount': DiscountCurveResource,
            'risk': RiskAdjustmentResource,
        }
        resource_type = kwargs['resource_type']
        if resource_type not in resource_map:
            return HttpResponse('Invalid resource type', status=400)

        resource_class = resource_map[resource_type]
        resource = resource_class()

        # Create empty dataset with headers
        dataset = resource.export()
        dataset.csv  # This ensures the headers are properly set

        # Return Excel file with timestamp in filename
        from django.utils import timezone
        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        filename = f'{resource_type}_{timestamp}.xlsx'
        
        response = HttpResponse(
            dataset.xlsx,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response


# ==============================================================================================================
# Function-based views for data operations
# ==============================================================================================================
@login_required
def data_import_view(request):
    """View for data import operations"""
    return render(request, 'pages/core/data-management/import.html', {
        'sidebar': 'datamanagement.html'
    })


class ImportTemplateView(TemplateView):
    template_name = 'pages/core/data-management/import.html'
    model = ImportHistory
    context_object_name = 'import_history'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            'import_history': ImportHistory.objects.all()[:3],
        })
        return context

class ImportHistoryTemplateView(DataManagementBaseView, TemplateView):
    template_name = 'pages/core/data-management/import_history.html'
    
class ImportHistoryListView(DataManagementBaseView, ListView):
    model = ImportHistory
    template_name = "pages/core/data-management/partials/import_history_list.html"
    context_object_name = "import_history"
    ordering = ['-start_time']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = super().get_queryset()
        
        # Filter by status
        status = self.request.GET.get('status')
        if status:
            queryset = queryset.filter(status=status)
        
        # Filter by resource type
        resource_type = self.request.GET.get('resource_type')
        if resource_type:
            queryset = queryset.filter(resource_type=resource_type)
        
        # Search by file name
        search = self.request.GET.get('search')
        if search:
            queryset = queryset.filter(file_name__icontains=search)
        
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['status_choices'] = ImportHistory.STATUS_CHOICES
        context['resource_type_choices'] = ImportHistory.RESOURCE_TYPE_CHOICES
        return context



# Note: data_validate_view function replaced by DataValidationView class-based view


# ==============================================================================================================
# Data Validation Views
# ==============================================================================================================

class DataValidationMixin:
    """Mixin for handling data validation functionality"""
    resource_class = None

    def get_resource_class(self):
        """Get the resource class for validation"""
        if self.resource_class is None:
            raise NotImplementedError("resource_class must be defined")
        return self.resource_class

    def validate_file_structure(self, uploaded_file):
        """Validate file structure and format"""
        validation_results = {
            'success': True,
            'errors': [],
            'warnings': [],
            'file_info': {}
        }

        try:
            # Get file information
            validation_results['file_info'] = {
                'name': uploaded_file.name,
                'size': uploaded_file.size,
                'size_mb': round(uploaded_file.size / 1024 / 1024, 2)
            }

            # Validate file size (50MB limit)
            if uploaded_file.size > 50 * 1024 * 1024:
                validation_results['errors'].append({
                    'type': 'FILE_SIZE',
                    'message': 'File size exceeds 50MB limit'
                })
                validation_results['success'] = False
                return validation_results

            # Validate file format
            allowed_extensions = ['.xlsx', '.xls', '.csv']
            file_extension = '.' + uploaded_file.name.split('.')[-1].lower()

            if file_extension not in allowed_extensions:
                validation_results['errors'].append({
                    'type': 'FILE_FORMAT',
                    'message': f'Unsupported file format. Allowed formats: {", ".join(allowed_extensions)}'
                })
                validation_results['success'] = False
                return validation_results

            # Read and validate file content
            if file_extension in ['.xlsx', '.xls']:
                dataset = tablib.Dataset().load(uploaded_file.read(), format='xlsx')
            else:
                dataset = tablib.Dataset().load(uploaded_file.read().decode('utf-8'), format='csv')

            # Reset file pointer for future reads
            uploaded_file.seek(0)

            # Validate dataset structure
            validation_results['file_info']['total_rows'] = len(dataset)
            validation_results['file_info']['columns'] = dataset.headers
            validation_results['file_info']['column_count'] = len(dataset.headers) if dataset.headers else 0

            # Check if file is empty
            if len(dataset) == 0:
                validation_results['errors'].append({
                    'type': 'EMPTY_FILE',
                    'message': 'File contains no data rows'
                })
                validation_results['success'] = False
                return validation_results

            # Check for required columns based on resource class
            resource = self.get_resource_class()()
            expected_fields = resource.get_fields()

            if dataset.headers:
                missing_columns = []
                for field_name in expected_fields:
                    if hasattr(expected_fields[field_name], 'column_name'):
                        column_name = expected_fields[field_name].column_name
                    else:
                        column_name = field_name

                    if column_name not in dataset.headers:
                        missing_columns.append(column_name)

                if missing_columns:
                    validation_results['warnings'].append({
                        'type': 'MISSING_COLUMNS',
                        'message': f'Missing expected columns: {", ".join(missing_columns)}'
                    })

                # Check for extra columns
                expected_columns = [
                    getattr(expected_fields[field_name], 'column_name', field_name)
                    for field_name in expected_fields
                ]
                extra_columns = [col for col in dataset.headers if col not in expected_columns]

                if extra_columns:
                    validation_results['warnings'].append({
                        'type': 'EXTRA_COLUMNS',
                        'message': f'Extra columns found: {", ".join(extra_columns)}'
                    })

            return validation_results

        except Exception as e:
            validation_results['errors'].append({
                'type': 'VALIDATION_ERROR',
                'message': f'Error validating file: {str(e)}'
            })
            validation_results['success'] = False
            return validation_results

    def validate_data_content(self, uploaded_file):
        """Validate data content using import_export dry run"""
        try:
            # Read file content
            if uploaded_file.name.endswith(('.xlsx', '.xls')):
                dataset = tablib.Dataset().load(uploaded_file.read(), format='xlsx')
            elif uploaded_file.name.endswith('.csv'):
                dataset = tablib.Dataset().load(uploaded_file.read().decode('utf-8'), format='csv')
            else:
                return {
                    'success': False,
                    'error': 'Unsupported file format'
                }

            # Reset file pointer
            uploaded_file.seek(0)

            # Get resource and perform dry run
            resource = self.get_resource_class()()
            result = resource.import_data(dataset, dry_run=True)

            validation_results = {
                'success': not result.has_errors(),
                'total_rows': len(dataset),
                'valid_rows': len(dataset) - len(result.row_errors()),
                'invalid_rows': len(result.row_errors()),
                'errors': [],
                'warnings': []
            }

            # Process row errors
            for row_number, row_errors in result.row_errors():
                for error in row_errors:
                    validation_results['errors'].append({
                        'row': row_number + 1,
                        'field': getattr(error, 'field', 'Unknown'),
                        'message': str(error.error),
                        'type': 'DATA_ERROR'
                    })

            # Process validation errors
            if result.has_validation_errors():
                for row in result.invalid_rows:
                    for error in row.errors:
                        validation_results['warnings'].append({
                            'row': row.number + 1,
                            'field': getattr(error, 'field', 'Unknown'),
                            'message': str(error.error),
                            'type': 'VALIDATION_WARNING'
                        })

            return validation_results

        except Exception as e:
            return {
                'success': False,
                'error': f'Content validation failed: {str(e)}'
            }

    def get_resource_type(self):
        """Get the resource type identifier"""
        resource_type_map = {
            'ProductLineResource': 'product_lines',
            'ProductTypeResource': 'product_types',
            'CohortGroupResource': 'cohort_groups',
            'InsuranceContractResource': 'contracts',
            'MortalityTableResource': 'mortality',
            'LapseAssumptionResource': 'lapse',
            'ExpenseAssumptionResource': 'expense',
            'DiscountCurveResource': 'discount',
            'RiskAdjustmentResource': 'risk',
        }
        resource_class_name = self.get_resource_class().__name__
        return resource_type_map.get(resource_class_name, 'unknown')

    @method_decorator(csrf_exempt)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        """Handle file upload and validation"""
        if 'file' not in request.FILES:
            return JsonResponse({
                'success': False,
                'error': 'No file uploaded'
            })

        uploaded_file = request.FILES['file']
        validation_type = request.POST.get('validation_type', 'full')

        # Perform structure validation
        structure_results = self.validate_file_structure(uploaded_file)

        if not structure_results['success']:
            return JsonResponse(structure_results)

        # Perform content validation if requested
        if validation_type in ['full', 'content']:
            content_results = self.validate_data_content(uploaded_file)

            # Merge results
            structure_results.update({
                'content_validation': content_results,
                'total_rows': content_results.get('total_rows', 0),
                'valid_rows': content_results.get('valid_rows', 0),
                'invalid_rows': content_results.get('invalid_rows', 0)
            })

            if 'errors' in content_results:
                structure_results['errors'].extend(content_results['errors'])
            if 'warnings' in content_results:
                structure_results['warnings'].extend(content_results['warnings'])

            structure_results['success'] = structure_results['success'] and content_results.get('success', False)

        return JsonResponse(structure_results)


class DataValidationView(DataManagementBaseView, TemplateView):
    """Main view for data validation operations"""
    template_name = 'pages/core/data-management/validate.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Add validation statistics
        try:
            from .models import ImportHistory
            context['recent_validations'] = ImportHistory.objects.filter(
                status__in=['SUCCESS', 'WARNING', 'FAILED']
            ).order_by('-created_at')[:10]

            # Get validation summary
            total_validations = ImportHistory.objects.count()
            successful_validations = ImportHistory.objects.filter(status='SUCCESS').count()
            failed_validations = ImportHistory.objects.filter(status='FAILED').count()

            context['validation_stats'] = {
                'total': total_validations,
                'successful': successful_validations,
                'failed': failed_validations,
                'success_rate': round(
                    (successful_validations / total_validations * 100) if total_validations > 0 else 0, 1)
            }

        except Exception as e:
            context['recent_validations'] = []
            context['validation_stats'] = {
                'total': 0,
                'successful': 0,
                'failed': 0,
                'success_rate': 0
            }

        return context


# Validation Views for each data type
class ProductLineValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating product lines"""
    resource_class = ProductLineResource
    template_name = 'pages/core/data-management/validate.html'


class ProductTypeValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating product types"""
    resource_class = ProductTypeResource
    template_name = 'pages/core/data-management/validate.html'


class CohortGroupValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating cohort groups"""
    resource_class = CohortGroupResource
    template_name = 'pages/core/data-management/validate.html'


class InsuranceContractValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating insurance contracts"""
    resource_class = InsuranceContractResource
    template_name = 'pages/core/data-management/validate.html'


class MortalityTableValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating mortality tables"""
    resource_class = MortalityTableResource
    template_name = 'pages/core/data-management/validate.html'


class LapseAssumptionValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating lapse assumptions"""
    resource_class = LapseAssumptionResource
    template_name = 'pages/core/data-management/validate.html'


class ExpenseAssumptionValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating expense assumptions"""
    resource_class = ExpenseAssumptionResource
    template_name = 'pages/core/data-management/validate.html'


class DiscountCurveValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating discount curves"""
    resource_class = DiscountCurveResource
    template_name = 'pages/core/data-management/validate.html'


class RiskAdjustmentValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating risk adjustments"""
    resource_class = RiskAdjustmentResource
    template_name = 'pages/core/data-management/validate.html'


# ==============================================================================================================
# Data Export Views
# ==============================================================================================================

class DataExportMixin:
    """Mixin for handling data export functionality"""
    resource_class = None

    def get_resource_class(self):
        """Get the resource class for export"""
        if self.resource_class is None:
            raise NotImplementedError("resource_class must be defined")
        return self.resource_class

    def get_filtered_queryset(self, filters=None):
        """Get filtered queryset based on provided filters"""
        resource = self.get_resource_class()()
        queryset = resource._meta.model.objects.all()

        if filters:
            # Apply date range filters
            if 'date_from' in filters and filters['date_from']:
                # Determine the date field to filter on
                date_field = self.get_date_field_for_filtering()
                if date_field:
                    filter_kwargs = {f"{date_field}__gte": filters['date_from']}
                    queryset = queryset.filter(**filter_kwargs)

            if 'date_to' in filters and filters['date_to']:
                date_field = self.get_date_field_for_filtering()
                if date_field:
                    filter_kwargs = {f"{date_field}__lte": filters['date_to']}
                    queryset = queryset.filter(**filter_kwargs)

            # Apply status filters
            if 'status' in filters and filters['status']:
                if hasattr(queryset.model, 'is_active'):
                    if filters['status'] == 'active':
                        queryset = queryset.filter(is_active=True)
                    elif filters['status'] == 'inactive':
                        queryset = queryset.filter(is_active=False)
                elif hasattr(queryset.model, 'contract_status'):
                    queryset = queryset.filter(contract_status=filters['status'])

            # Apply limit
            if 'limit' in filters and filters['limit']:
                try:
                    limit = int(filters['limit'])
                    if limit > 0:
                        queryset = queryset[:limit]
                except ValueError:
                    pass

        return queryset

    def get_date_field_for_filtering(self):
        """Get the primary date field for filtering"""
        model = self.get_resource_class()._meta.model

        # Common date field mappings
        date_field_map = {
            'InsuranceContract': 'inception_date',
            'ProductLine': 'created_at',
            'ProductType': 'created_at',
            'CohortGroup': 'created_at',
            'MortalityTable': 'effective_date',
            'LapseAssumption': 'effective_date',
            'ExpenseAssumption': 'effective_date',
            'DiscountCurve': 'curve_date',
            'RiskAdjustment': 'effective_date',
        }

        return date_field_map.get(model.__name__, 'created_at')

    def create_export_file(self, export_format, filters=None):
        """Create export file with filtered data"""
        try:
            resource = self.get_resource_class()()
            queryset = self.get_filtered_queryset(filters)

            # Create dataset from queryset
            dataset = resource.export(queryset)

            # Generate appropriate response based on format
            if export_format.lower() == 'csv':
                response_data = {
                    'content': dataset.csv,
                    'content_type': 'text/csv',
                    'filename': f"{self.get_export_filename()}.csv"
                }
            elif export_format.lower() in ['xlsx', 'excel']:
                response_data = {
                    'content': dataset.xlsx,
                    'content_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    'filename': f"{self.get_export_filename()}.xlsx"
                }
            else:
                return {
                    'success': False,
                    'error': f'Unsupported export format: {export_format}'
                }

            return {
                'success': True,
                'record_count': len(dataset),
                'format': export_format,
                'filename': response_data['filename'],
                'response_data': response_data
            }

        except Exception as e:
            return {
                'success': False,
                'error': f'Export failed: {str(e)}'
            }

    def get_export_filename(self):
        """Generate export filename"""
        resource_type_map = {
            'ProductLineResource': 'product_lines',
            'ProductTypeResource': 'product_types',
            'CohortGroupResource': 'cohort_groups',
            'InsuranceContractResource': 'insurance_contracts',
            'MortalityTableResource': 'mortality_tables',
            'LapseAssumptionResource': 'lapse_assumptions',
            'ExpenseAssumptionResource': 'expense_assumptions',
            'DiscountCurveResource': 'discount_curves',
            'RiskAdjustmentResource': 'risk_adjustments',
        }

        resource_class_name = self.get_resource_class().__name__
        base_name = resource_type_map.get(resource_class_name, 'export')

        from datetime import datetime
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

        return f"{base_name}_{timestamp}"

    def get_model_stats(self):
        """Get statistics about the model data"""
        try:
            model = self.get_resource_class()._meta.model
            total_records = model.objects.count()

            stats = {
                'total_records': total_records,
                'active_records': 0,
                'recent_records': 0
            }

            # Get active records count
            if hasattr(model, 'is_active'):
                stats['active_records'] = model.objects.filter(is_active=True).count()
            elif hasattr(model, 'contract_status'):
                stats['active_records'] = model.objects.filter(contract_status='ACTIVE').count()
            else:
                stats['active_records'] = total_records

            # Get recent records (last 30 days)
            from datetime import datetime, timedelta
            thirty_days_ago = datetime.now() - timedelta(days=30)

            date_field = self.get_date_field_for_filtering()
            if date_field and hasattr(model, date_field):
                filter_kwargs = {f"{date_field}__gte": thirty_days_ago}
                stats['recent_records'] = model.objects.filter(**filter_kwargs).count()

            return stats

        except Exception:
            return {
                'total_records': 0,
                'active_records': 0,
                'recent_records': 0
            }

    @method_decorator(csrf_exempt)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        """Handle export request"""
        export_format = request.POST.get('format', 'xlsx')

        # Get filters from request
        filters = {}
        if request.POST.get('date_from'):
            filters['date_from'] = request.POST.get('date_from')
        if request.POST.get('date_to'):
            filters['date_to'] = request.POST.get('date_to')
        if request.POST.get('status'):
            filters['status'] = request.POST.get('status')
        if request.POST.get('limit'):
            filters['limit'] = request.POST.get('limit')

        # Create export
        export_result = self.create_export_file(export_format, filters)

        if export_result['success']:
            # Return file download response
            response_data = export_result['response_data']
            response = HttpResponse(
                response_data['content'],
                content_type=response_data['content_type']
            )
            response['Content-Disposition'] = f'attachment; filename="{response_data["filename"]}"'
            return response
        else:
            return JsonResponse(export_result)

    def get(self, request, *args, **kwargs):
        """Handle GET request to return model statistics"""
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            stats = self.get_model_stats()
            return JsonResponse(stats)

        return super().get(request, *args, **kwargs)


class DataExportView(DataManagementBaseView, TemplateView):
    """Main view for data export operations"""
    template_name = 'pages/core/data-management/export.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Add record counts for each model type
        try:
            # Insurance contract data counts
            context['product_line_count'] = ProductLine.objects.count()
            context['product_type_count'] = ProductType.objects.count()
            context['cohort_group_count'] = CohortGroup.objects.count()
            context['contract_count'] = InsuranceContract.objects.count()

            # Add assumption counts if available
            try:
                from assumptions.models import MortalityTable, LapseAssumption, ExpenseAssumption, DiscountCurve, \
                    RiskAdjustment
                context['mortality_count'] = MortalityTable.objects.count()
                context['lapse_count'] = LapseAssumption.objects.count()
                context['expense_count'] = ExpenseAssumption.objects.count()
                context['discount_count'] = DiscountCurve.objects.count()
                context['risk_count'] = RiskAdjustment.objects.count()
            except ImportError:
                context['mortality_count'] = 0
                context['lapse_count'] = 0
                context['expense_count'] = 0
                context['discount_count'] = 0
                context['risk_count'] = 0

            # Add export statistics for the stats section
            context['export_stats'] = [
                {'label': 'Product Lines', 'count': context['product_line_count']},
                {'label': 'Product Types', 'count': context['product_type_count']},
                {'label': 'Cohort Groups', 'count': context['cohort_group_count']},
                {'label': 'Contracts', 'count': context['contract_count']},
                {'label': 'Mortality Tables', 'count': context['mortality_count']},
                {'label': 'Lapse Assumptions', 'count': context['lapse_count']},
                {'label': 'Expense Assumptions', 'count': context['expense_count']},
                {'label': 'Discount Curves', 'count': context['discount_count']},
            ]

        except Exception as e:
            # Set default values if there's an error
            context['product_line_count'] = 0
            context['product_type_count'] = 0
            context['cohort_group_count'] = 0
            context['contract_count'] = 0
            context['mortality_count'] = 0
            context['lapse_count'] = 0
            context['expense_count'] = 0
            context['discount_count'] = 0
            context['risk_count'] = 0
            context['export_stats'] = []

        return context


# Export Views for each data type
class ProductLineExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting product lines"""
    resource_class = ProductLineResource
    template_name = 'pages/core/data-management/export.html'


class ProductTypeExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting product types"""
    resource_class = ProductTypeResource
    template_name = 'pages/core/data-management/export.html'


class CohortGroupExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting cohort groups"""
    resource_class = CohortGroupResource
    template_name = 'pages/core/data-management/export.html'


class InsuranceContractExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting insurance contracts"""
    resource_class = InsuranceContractResource
    template_name = 'pages/core/data-management/export.html'


class MortalityTableExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting mortality tables"""
    resource_class = MortalityTableResource
    template_name = 'pages/core/data-management/export.html'


class LapseAssumptionExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting lapse assumptions"""
    resource_class = LapseAssumptionResource
    template_name = 'pages/core/data-management/export.html'


class ExpenseAssumptionExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting expense assumptions"""
    resource_class = ExpenseAssumptionResource
    template_name = 'pages/core/data-management/export.html'


class DiscountCurveExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting discount curves"""
    resource_class = DiscountCurveResource
    template_name = 'pages/core/data-management/export.html'


class RiskAdjustmentExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting risk adjustments"""
    resource_class = RiskAdjustmentResource
    template_name = 'pages/core/data-management/export.html'


class ClaimExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting claims"""
    resource_class = ClaimResource
    template_name = 'pages/core/data-management/export.html'


class ClaimPaymentExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting claim payments"""
    resource_class = ClaimPaymentResource
    template_name = 'pages/core/data-management/export.html'


class PremiumPaymentExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting premium payments"""
    resource_class = PremiumPaymentResource
    template_name = 'pages/core/data-management/export.html'


@login_required
def data_export_view(request):
    """Legacy function - replaced by DataExportView class"""
    return render(request, 'pages/core/data-management/export.html', {
        'sidebar': 'datamanagement.html'
    })


class DataAuditView(DataManagementBaseView, ListView):
    """ListView for data audit trail with pagination and filtering"""
    model = None  # Will be set dynamically
    template_name = 'pages/core/data-management/audit.html'
    context_object_name = 'audit_logs'
    paginate_by = 20

    def get_model(self):
        """Import and return the AuditLog model"""
        from .models import AuditLog
        return AuditLog

    def get_queryset(self):
        """Get filtered queryset with sample data if no real data exists"""
        AuditLog = self.get_model()

        # Create sample data if no audit logs exist
        if not AuditLog.objects.exists():
            self.create_sample_audit_data(AuditLog)

        queryset = AuditLog.objects.select_related('user').all()

        # Apply filters from GET parameters
        date_from = self.request.GET.get('date_from')
        date_to = self.request.GET.get('date_to')
        activity_type = self.request.GET.get('activity_type')
        user_filter = self.request.GET.get('user_filter')

        if date_from:
            queryset = queryset.filter(timestamp__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(timestamp__date__lte=date_to)
        if activity_type:
            queryset = queryset.filter(activity_type=activity_type)
        if user_filter:
            queryset = queryset.filter(user_id=user_filter)

        return queryset

    def create_sample_audit_data(self, AuditLog):
        """Create sample audit log data for demonstration"""
        from django.utils import timezone
        from datetime import timedelta
        import random

        # Get current user or create a sample user
        current_user = self.request.user

        # Sample data for the last 30 days
        base_time = timezone.now()

        sample_activities = [
            {
                'activity_type': 'import',
                'entity_type': 'Insurance Contract',
                'entity_id': 'IC001',
                'entity_name': 'Life Insurance Contract - Premium Policy',
                'details': 'Successfully imported 150 insurance contracts from Excel file',
                'status': 'success'
            },
            {
                'activity_type': 'export',
                'entity_type': 'Product Line',
                'entity_id': 'PL001',
                'entity_name': 'Life Insurance Products',
                'details': 'Exported product line data to CSV format',
                'status': 'success'
            },
            {
                'activity_type': 'validation',
                'entity_type': 'Cohort Group',
                'entity_id': 'CG001',
                'entity_name': '2024 Q1 Life Insurance Cohort',
                'details': 'Data validation completed with 2 warnings for missing optional fields',
                'status': 'warning'
            },
            {
                'activity_type': 'contract_create',
                'entity_type': 'Insurance Contract',
                'entity_id': 'IC002',
                'entity_name': 'Health Insurance Contract - Family Plan',
                'details': 'New insurance contract created with sum assured of $100,000',
                'status': 'success'
            },
            {
                'activity_type': 'contract_update',
                'entity_type': 'Insurance Contract',
                'entity_id': 'IC003',
                'entity_name': 'Term Life Insurance - Individual',
                'details': 'Updated contract premium from $1,200 to $1,350 annually',
                'status': 'success'
            },
            {
                'activity_type': 'import',
                'entity_type': 'Mortality Table',
                'entity_id': 'MT001',
                'entity_name': 'Standard Mortality Table 2024',
                'details': 'Failed to import mortality table due to invalid age ranges',
                'status': 'error'
            },
            {
                'activity_type': 'cohort_create',
                'entity_type': 'Cohort Group',
                'entity_id': 'CG002',
                'entity_name': '2024 Q2 Health Insurance Cohort',
                'details': 'Created new cohort group for Q2 2024 health insurance policies',
                'status': 'success'
            },
            {
                'activity_type': 'export',
                'entity_type': 'Insurance Contract',
                'entity_id': 'BATCH001',
                'entity_name': 'Active Contracts Export',
                'details': 'Exported 1,250 active insurance contracts for regulatory reporting',
                'status': 'success'
            },
            {
                'activity_type': 'validation',
                'entity_type': 'Product Type',
                'entity_id': 'PT001',
                'entity_name': 'Whole Life Insurance Product',
                'details': 'Product validation identified inconsistent premium calculation rules',
                'status': 'warning'
            },
            {
                'activity_type': 'contract_delete',
                'entity_type': 'Insurance Contract',
                'entity_id': 'IC004',
                'entity_name': 'Cancelled Term Life Policy',
                'details': 'Contract deleted due to policy cancellation within grace period',
                'status': 'success'
            }
        ]

        # Create audit logs for the past 30 days
        for i in range(30):
            # Create 1-3 random activities per day
            activities_per_day = random.randint(1, 3)

            for j in range(activities_per_day):
                activity = random.choice(sample_activities)

                # Create timestamp for this day with random hour
                log_time = base_time - timedelta(days=i, hours=random.randint(8, 18), minutes=random.randint(0, 59))

                AuditLog.objects.create(
                    timestamp=log_time,
                    user=current_user,
                    activity_type=activity['activity_type'],
                    entity_type=activity['entity_type'],
                    entity_id=f"{activity['entity_id']}_{i}_{j}",
                    entity_name=activity['entity_name'],
                    details=activity['details'],
                    status=activity['status'],
                    ip_address='127.0.0.1',
                    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                    execution_time_ms=random.randint(50, 2000)
                )

    def get_context_data(self, **kwargs):
        """Add additional context data for the template"""
        context = super().get_context_data(**kwargs)
        AuditLog = self.get_model()

        # Add users for the filter dropdown
        context['users'] = User.objects.filter(data_management_audit_logs__isnull=False).distinct()

        # Add statistics for the audit statistics section
        from django.db.models import Count, Q

        stats = AuditLog.objects.aggregate(
            total_imports=Count('id', filter=Q(activity_type='import')),
            total_exports=Count('id', filter=Q(activity_type='export')),
            failed_operations=Count('id', filter=Q(status='error')),
            total_validations=Count('id', filter=Q(activity_type='validation'))
        )

        context.update(stats)

        return context


@login_required
def data_audit_view(request):
    """Legacy function - replaced by DataAuditView class"""
    return render(request, 'pages/core/data-management/audit.html', {
        'sidebar': 'datamanagement.html'
    })


# ==============================================================================================================
# Reinsurance Contract Views
# ==============================================================================================================

class ReinsuranceContractTemplateView(DataManagementBaseView, TemplateView):
    """Template view for reinsurance contracts management"""
    template_name = 'pages/core/data-management/reinsurance-contracts.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Get summary statistics for reinsurance contracts
        total_contracts = InsuranceContract.objects.filter(contract_type='REINSURANCE').count()
        active_contracts = InsuranceContract.objects.filter(contract_type='REINSURANCE',
                                                            contract_status='ACTIVE').count()

        context.update({
            'total_contracts': total_contracts,
            'active_contracts': active_contracts,
            'expired_contracts': InsuranceContract.objects.filter(contract_type='REINSURANCE',
                                                                  contract_status='EXPIRED').count(),
            'cancelled_contracts': InsuranceContract.objects.filter(contract_type='REINSURANCE',
                                                                    contract_status='CANCELLED').count(),
        })

        return context


class ReinsuranceContractListView(DataManagementBaseView, ListView):
    """ListView for reinsurance contracts with filtering and HTMX support"""
    model = InsuranceContract
    template_name = 'pages/core/data-management/partials/reinsurance_contracts_list.html'
    context_object_name = 'contracts'
    paginate_by = 20

    def get_queryset(self):
        from django.db.models import Q
        queryset = InsuranceContract.objects.filter(contract_type='REINSURANCE').select_related(
            'reinsurer_country', 'currency', 'business_unit', 'cedent'
        ).all()

        # Apply filters
        contract_status = self.request.GET.get('contract_status')
        reinsurance_type = self.request.GET.get('reinsurance_type')
        reinsurer_country = self.request.GET.get('reinsurer_country')
        business_unit = self.request.GET.get('business_unit')
        search = self.request.GET.get('search')

        if contract_status:
            queryset = queryset.filter(contract_status=contract_status)
        if reinsurance_type:
            queryset = queryset.filter(reinsurance_type=reinsurance_type)
        if reinsurer_country:
            queryset = queryset.filter(reinsurer_country_id=reinsurer_country)
        if business_unit:
            queryset = queryset.filter(business_unit_id=business_unit)
        if search:
            queryset = queryset.filter(
                Q(contract_number__icontains=search) |
                Q(contract_name__icontains=search) |
                Q(reinsurer_name__icontains=search)
            )

        return queryset.order_by('-inception_date')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Add filter options
        from core.models import Country, BusinessUnit
        context.update({
            'countries': Country.objects.all(),
            'business_units': BusinessUnit.objects.all(),
        })

        return context


class ReinsuranceContractDetailView(DataManagementBaseView, DetailView):
    """DetailView for individual reinsurance contracts"""
    model = InsuranceContract
    template_name = 'pages/core/data-management/reinsurance_contract_detail.html'
    context_object_name = 'contract'

    def get_queryset(self):
        return InsuranceContract.objects.filter(contract_type='REINSURANCE')

    def get_context_data(self, **kwargs):
        from django.utils import timezone
        context = super().get_context_data(**kwargs)
        contract = self.get_object()

        # Calculate contract metrics
        context.update({
            'contract_duration_days': (contract.expiry_date - contract.inception_date).days,
            'is_active': contract.contract_status == 'ACTIVE',
            'is_expired': contract.expiry_date < timezone.now().date() if contract.expiry_date else False,
        })

        return context


class ReinsuranceContractCreateView(DataManagementBaseView, CreateView):
    """CreateView for new reinsurance contracts"""
    model = InsuranceContract
    template_name = 'pages/core/data-management/reinsurance_contract_form.html'
    fields = [
        'contract_number', 'contract_name', 'reinsurer_name', 'reinsurer_rating',
        'reinsurer_country', 'reinsurance_type', 'inception_date', 'expiry_date',
        'contract_status', 'coverage_percentage', 'retention_amount', 'limit_amount',
        'reinsurance_premium_amount', 'commission_amount', 'profit_commission_amount',
        'currency', 'business_unit', 'cedent'
    ]

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        form.instance.contract_type = 'REINSURANCE'
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy('data_management:reinsurance_contracts_detail', kwargs={'pk': self.object.pk})


class ReinsuranceContractUpdateView(DataManagementBaseView, UpdateView):
    """UpdateView for existing reinsurance contracts"""
    model = InsuranceContract
    template_name = 'pages/core/data-management/reinsurance_contract_form.html'
    fields = [
        'contract_number', 'contract_name', 'reinsurer_name', 'reinsurer_rating',
        'reinsurer_country', 'reinsurance_type', 'inception_date', 'expiry_date',
        'contract_status', 'coverage_percentage', 'retention_amount', 'limit_amount',
        'reinsurance_premium_amount', 'commission_amount', 'profit_commission_amount',
        'currency', 'business_unit', 'cedent'
    ]

    def get_queryset(self):
        return InsuranceContract.objects.filter(contract_type='REINSURANCE')

    def form_valid(self, form):
        form.instance.updated_by = self.request.user
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy('data_management:reinsurance_contracts_detail', kwargs={'pk': self.object.pk})


# ==============================================================================================================
# Reinsurance Coverage Views
# ==============================================================================================================

# class ReinsuranceCoverageTemplateView(DataManagementBaseView, TemplateView):
#     """Template view for reinsurance coverage management"""
#     template_name = 'pages/core/data-management/reinsurance-coverage.html'
#
#     def get_context_data(self, **kwargs):
#         context = super().get_context_data(**kwargs)
#
#         # Get summary statistics
#         total_coverages = ReinsuranceCoverage.objects.count()
#         active_coverages = ReinsuranceCoverage.objects.filter(
#             termination_date__isnull=True
#         ).count()
#
#         context.update({
#             'total_coverages': total_coverages,
#             'active_coverages': active_coverages,
#             'terminated_coverages': total_coverages - active_coverages,
#             'reinsurance_contracts': InsuranceContract.objects.filter(contract_type='REINSURANCE', contract_status='ACTIVE'),
#             'cohort_groups': CohortGroup.objects.filter(is_active=True),
#         })
#
#         return context
#
#
# class ReinsuranceCoverageListView(DataManagementBaseView, ListView):
#     """ListView for reinsurance coverage relationships"""
#     model = ReinsuranceCoverage
#     template_name = 'pages/core/data-management/partials/reinsurance_coverage_list.html'
#     context_object_name = 'coverages'
#     paginate_by = 20
#
#     def get_queryset(self):
#         from django.db.models import Q
#         queryset = ReinsuranceCoverage.objects.select_related(
#             'reinsurance_contract', 'cohort_group'
#         ).all()
#
#         # Apply filters
#         reinsurance_contract = self.request.GET.get('reinsurance_contract')
#         cohort_group = self.request.GET.get('cohort_group')
#         search = self.request.GET.get('search')
#
#         if reinsurance_contract:
#             queryset = queryset.filter(reinsurance_contract_id=reinsurance_contract)
#         if cohort_group:
#             queryset = queryset.filter(cohort_group_id=cohort_group)
#         if search:
#             queryset = queryset.filter(
#                 Q(reinsurance_contract__contract_number__icontains=search) |
#                 Q(cohort_group__name__icontains=search) |
#                 Q(cohort_group__code__icontains=search)
#             )
#
#         return queryset.order_by('-effective_date')
#
#     def get_context_data(self, **kwargs):
#         context = super().get_context_data(**kwargs)
#
#         # Add filter options
#         context.update({
#             'reinsurance_contracts': InsuranceContract.objects.filter(contract_type='REINSURANCE'),
#             'cohort_groups': CohortGroup.objects.all(),
#         })
#
#         return context
#
#
# class ReinsuranceCoverageDetailView(DataManagementBaseView, DetailView):
#     """DetailView for individual reinsurance coverage relationships"""
#     model = ReinsuranceCoverage
#     template_name = 'pages/core/data-management/reinsurance_coverage_detail.html'
#     context_object_name = 'coverage'
#
#     def get_context_data(self, **kwargs):
#         from django.utils import timezone
#         context = super().get_context_data(**kwargs)
#         coverage = self.get_object()
#
#         # Calculate coverage metrics
#         context.update({
#             'effective_coverage_percentage': coverage.effective_coverage_percentage,
#             'is_active': not coverage.termination_date or coverage.termination_date > timezone.now().date(),
#             'coverage_duration_days': (
#                 (coverage.termination_date or timezone.now().date()) - coverage.effective_date
#             ).days,
#         })
#
#         return context
#
#
# class ReinsuranceCoverageCreateView(DataManagementBaseView, CreateView):
#     """CreateView for new reinsurance coverage relationships"""
#     model = ReinsuranceCoverage
#     template_name = 'pages/core/data-management/reinsurance_coverage_form.html'
#     fields = [
#         'reinsurance_contract', 'cohort_group', 'effective_date',
#         'termination_date', 'coverage_percentage_override'
#     ]
#
#     def form_valid(self, form):
#         form.instance.created_by = self.request.user
#         return super().form_valid(form)
#
#     def get_success_url(self):
#         return reverse_lazy('data_management:reinsurance_coverage_detail', kwargs={'pk': self.object.pk})
#
#
# class ReinsuranceCoverageUpdateView(DataManagementBaseView, UpdateView):
#     """UpdateView for existing reinsurance coverage relationships"""
#     model = ReinsuranceCoverage
#     template_name = 'pages/core/data-management/reinsurance_coverage_form.html'
#     fields = [
#         'reinsurance_contract', 'cohort_group', 'effective_date',
#         'termination_date', 'coverage_percentage_override'
#     ]
#
#     def form_valid(self, form):
#         form.instance.updated_by = self.request.user
#         return super().form_valid(form)
#
#     def get_success_url(self):
#         return reverse_lazy('data_management:reinsurance_coverage_detail', kwargs={'pk': self.object.pk})
#

# ==============================================================================================================
# Reinsurance Data Import Views
# ==============================================================================================================

class ReinsuranceContractDataImportView(DataManagementBaseView, DataImportMixin, TemplateView):
    """View for importing reinsurance contract data"""
    resource_class = InsuranceContractResource
    template_name = 'pages/core/data-management/import.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['import_type'] = 'reinsurance_contracts'
        context['import_title'] = 'Reinsurance Contracts'
        return context


class ReinsuranceContractValidationView(DataManagementBaseView, DataValidationMixin, TemplateView):
    """View for validating reinsurance contracts"""
    resource_class = InsuranceContractResource
    template_name = 'pages/core/data-management/validate.html'


class ReinsuranceContractExportView(DataManagementBaseView, DataExportMixin, TemplateView):
    """View for exporting reinsurance contracts"""
    resource_class = InsuranceContractResource
    template_name = 'pages/core/data-management/export.html'


#
# class ReinsuranceCoverageExportView(DataManagementBaseView, DataExportMixin, TemplateView):
#     """View for exporting reinsurance coverage"""
#     resource_class = ReinsuranceCoverageResource
#     template_name = 'pages/core/data-management/export.html'


# ==============================================================================================================
# Claims Management Views
# ==============================================================================================================

class ClaimTemplateView(DataManagementBaseView, TemplateView):
    """Template view for claims management"""
    template_name = 'pages/core/data-management/claims.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Claims Management'

        # Add filter options
        context['cohort_groups'] = CohortGroup.objects.filter(is_active=True).order_by('name')

        return context


class ClaimListView(DataManagementBaseView, ListView):
    """View for listing claims"""
    model = Claim
    template_name = "pages/core/data-management/partials/claims_list.html"
    context_object_name = "claims"
    ordering = ['-claim_date']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        from django.db import models
        queryset = Claim.objects.select_related(
            'contract',
            'contract__cohort_group',
            'contract__cohort_group__portfolio'
        ).order_by('-claim_date')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = queryset.filter(
                models.Q(claim_id__icontains=search_query) |
                models.Q(contract__contract_number__icontains=search_query)
            )

        # Apply filters if provided
        cohort_group = self.request.GET.get('cohort_group')
        if cohort_group:
            queryset = queryset.filter(contract__cohort_group__code=cohort_group)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['search_query'] = self.request.GET.get('search', '')
        context['selected_cohort_group'] = self.request.GET.get('cohort_group', '')
        return context


class ClaimDetailView(DataManagementBaseView, DetailView):
    """View for claim details"""
    model = Claim
    template_name = 'pages/core/data-management/claim_detail.html'
    context_object_name = 'claim'
    slug_field = 'claim_id'
    slug_url_kwarg = 'claim_id'

    def get_context_data(self, **kwargs):
        from django.db import models
        context = super().get_context_data(**kwargs)
        claim = self.get_object()

        # Add related data
        context.update({
            'claim_payments': claim.payments.all().order_by('-payment_date'),
            'total_payments': claim.payments.aggregate(
                total=models.Sum('payment_amount')
            )['total'] or 0,
            'outstanding_amount': (claim.claim_amount or 0) - (claim.settled_amount or 0),
        })

        return context


class ClaimCreateView(DataManagementBaseView, CreateView):
    """View for creating new claims"""
    model = Claim
    form_class = ClaimForm
    template_name = 'pages/core/data-management/forms/claim_form.html'
    success_url = reverse_lazy('data_management:claims')

    def form_valid(self, form):
        claim = form.save(commit=False)
        claim.created_by = self.request.user
        claim.save()
        messages.success(self.request, 'Claim created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ClaimUpdateView(DataManagementBaseView, UpdateView):
    """View for updating existing claims"""
    model = Claim
    form_class = ClaimForm
    template_name = 'pages/core/data-management/forms/claim_form.html'
    slug_field = 'claim_id'
    slug_url_kwarg = 'claim_id'
    success_url = reverse_lazy('data_management:claims')

    def form_valid(self, form):
        claim = form.save(commit=False)
        claim.updated_by = self.request.user
        claim.save()
        messages.success(self.request, 'Claim updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ==============================================================================================================
# Claim Payments Views
# ==============================================================================================================

class ClaimPaymentTemplateView(DataManagementBaseView, TemplateView):
    """Template view for claim payments management"""
    template_name = 'pages/core/data-management/claim-payments.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Claim Payments'

        # Add filter options
        context['payment_methods'] = ClaimPayment.PAYMENT_METHOD_CHOICES

        return context


class ClaimPaymentListView(DataManagementBaseView, ListView):
    """View for listing claim payments"""
    model = ClaimPayment
    template_name = "pages/core/data-management/partials/claim_payments_list.html"
    context_object_name = "payments"
    ordering = ['-payment_date']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        from django.db import models
        queryset = ClaimPayment.objects.select_related(
            'claim',
            'claim__contract'
        ).order_by('-payment_date')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = queryset.filter(
                models.Q(reference_number__icontains=search_query) |
                models.Q(claim__claim_id__icontains=search_query) |
                models.Q(payee_name__icontains=search_query)
            )

        # Apply filters if provided
        payment_method = self.request.GET.get('payment_method')
        if payment_method:
            queryset = queryset.filter(payment_method=payment_method)

        claim_id = self.request.GET.get('claim_id')
        if claim_id:
            queryset = queryset.filter(claim__claim_id=claim_id)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['search_query'] = self.request.GET.get('search', '')
        context['selected_payment_method'] = self.request.GET.get('payment_method', '')
        context['selected_claim_id'] = self.request.GET.get('claim_id', '')
        return context


class ClaimPaymentDetailView(DataManagementBaseView, DetailView):
    """View for claim payment details"""
    model = ClaimPayment
    template_name = 'pages/core/data-management/claim_payment_detail.html'
    context_object_name = 'payment'


class ClaimPaymentCreateView(DataManagementBaseView, CreateView):
    """View for creating new claim payments"""
    model = ClaimPayment
    form_class = ClaimPaymentForm
    template_name = 'pages/core/data-management/forms/claim_payment_form.html'
    success_url = reverse_lazy('data_management:claim-payments')

    def form_valid(self, form):
        payment = form.save(commit=False)
        payment.created_by = self.request.user
        payment.save()
        messages.success(self.request, 'Claim payment created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ClaimPaymentUpdateView(DataManagementBaseView, UpdateView):
    """View for updating existing claim payments"""
    model = ClaimPayment
    form_class = ClaimPaymentForm
    template_name = 'pages/core/data-management/forms/claim_payment_form.html'
    success_url = reverse_lazy('data_management:claim-payments')

    def form_valid(self, form):
        payment = form.save(commit=False)
        payment.updated_by = self.request.user
        payment.save()
        messages.success(self.request, 'Claim payment updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ==============================================================================================================
# Premium Payments Views
# ==============================================================================================================

class PremiumPaymentTemplateView(DataManagementBaseView, TemplateView):
    """Template view for premium payments management"""
    template_name = 'pages/core/data-management/premium-payments.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Premium Payments'

        # Add filter options
        context['payment_methods'] = PremiumPayment.PAYMENT_METHOD_CHOICES
        context['payment_statuses'] = PremiumPayment.PAYMENT_STATUS_CHOICES
        context['cohort_groups'] = CohortGroup.objects.filter(is_active=True).order_by('name')

        return context


class PremiumPaymentListView(DataManagementBaseView, ListView):
    """View for listing premium payments"""
    model = PremiumPayment
    template_name = "pages/core/data-management/partials/premium_payments_list.html"
    context_object_name = "premium_payments"
    ordering = ['-due_date']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        from django.db import models
        queryset = PremiumPayment.objects.select_related(
            'contract',
            'contract__cohort_group'
        ).order_by('-due_date')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = queryset.filter(
                models.Q(reference_number__icontains=search_query) |
                models.Q(contract__contract_number__icontains=search_query)
            )

        # Apply filters if provided
        payment_status = self.request.GET.get('payment_status')
        if payment_status:
            queryset = queryset.filter(payment_status=payment_status)

        payment_method = self.request.GET.get('payment_method')
        if payment_method:
            queryset = queryset.filter(payment_method=payment_method)

        cohort_group = self.request.GET.get('cohort_group')
        if cohort_group:
            queryset = queryset.filter(contract__cohort_group__code=cohort_group)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['search_query'] = self.request.GET.get('search', '')
        context['selected_payment_status'] = self.request.GET.get('payment_status', '')
        context['selected_payment_method'] = self.request.GET.get('payment_method', '')
        context['selected_cohort_group'] = self.request.GET.get('cohort_group', '')
        return context


class PremiumPaymentDetailView(DataManagementBaseView, DetailView):
    """View for premium payment details"""
    model = PremiumPayment
    template_name = 'pages/core/data-management/premium_payment_detail.html'
    context_object_name = 'payment'


class PremiumPaymentCreateView(DataManagementBaseView, CreateView):
    """View for creating new premium payments"""
    model = PremiumPayment
    form_class = PremiumPaymentForm
    template_name = 'pages/core/data-management/forms/premium_payment_form.html'
    success_url = reverse_lazy('data_management:premium-payments')

    def form_valid(self, form):
        payment = form.save(commit=False)
        payment.created_by = self.request.user
        payment.save()
        messages.success(self.request, 'Premium payment created successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class PremiumPaymentUpdateView(DataManagementBaseView, UpdateView):
    """View for updating existing premium payments"""
    model = PremiumPayment
    form_class = PremiumPaymentForm
    template_name = 'pages/core/data-management/forms/premium_payment_form.html'
    success_url = reverse_lazy('data_management:premium-payments')

    def form_valid(self, form):
        payment = form.save(commit=False)
        payment.updated_by = self.request.user
        payment.save()
        messages.success(self.request, 'Premium payment updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


# ==============================================================================================================
#   Validation Sessions
# ==============================================================================================================
class ValidationSessionTemplateView(DataManagementBaseView, TemplateView):
    template_name = 'pages/core/data-management/validation_sessions.html'


class ValidationSessionListView(DataManagementBaseView, ListView):
    """View for listing validation sessions"""
    model = IFRS17ValidationSession
    template_name = "pages/core/data-management/partials/validation_sessions_list.html"
    context_object_name = "validation_sessions"
    # ordering = ['-created_at']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        queryset = IFRS17ValidationSession.objects.select_related('target_business_unit', 'target_portfolio', 'target_product_type', 'target_cohort_group')

        # Apply search filter if provided
        search_query = self.request.GET.get('search') or self.request.POST.get('search')
        if search_query:
            queryset = (queryset.filter(session_name__icontains=search_query) |
                        queryset.filter(session_id__icontains=search_query)
                        )

        # Apply status filter if provided
        status_filter = self.request.GET.get('status') or self.request.POST.get('status')
        if status_filter:
            queryset = queryset.filter(validation_status=status_filter)

        # Apply validation type filter if provided
        type_filter = self.request.GET.get('validation_type') or self.request.POST.get('validation_type')
        if type_filter:
            queryset = queryset.filter(validation_type=type_filter)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Validation Sessions'
        return context


class ValidationSessionDetailView(DataManagementBaseView, DetailView):
    model = IFRS17ValidationSession
    template_name = 'pages/core/data-management/validation_sessions_detail.html'
    context_object_name = 'validation_session'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['validation_errors'] = IFRS17ValidationError.objects.filter(validation_session=self.object).order_by('-created_at')
        context['error_summary'] = {
            'total_errors': context['validation_errors'].filter(severity='ERROR').count(),
            'total_warnings': context['validation_errors'].filter(severity='WARNING').count(),
            'total_critical': context['validation_errors'].filter(severity='CRITICAL').count(),
        }
        return context


class ValidationSessionCreateView(DataManagementBaseView, CreateView):
    model = IFRS17ValidationSession
    form_class = ValidationSessionForm
    template_name = 'pages/core/data-management/forms/validation_session_form.html'
    success_url = reverse_lazy('data_management:validation_sessions')

    def _run_validation_in_background(self, validation_session, tenant):
        """
        Run validation in background thread with tenant context.
        
        Args:
            validation_session: The validation session to run
            validation_type: Type of validation to execute
            user_id: ID of the user who initiated the validation
            tenant: The tenant object for schema context
        """
        logger = logging.getLogger(__name__)
        
        try:
            # Activate the tenant schema context for this thread
            with schema_context(tenant.schema_name):
                # Get user object for the background thread within tenant context
                user = validation_session.created_by
                
                # Initialize the IFRS17ValidationService in the background thread
                validation_service = IFRS17ValidationService(user=user)
                validation_type = validation_session.validation_type
                logger.info(f"Starting background validation for session {validation_session.session_id} in tenant {tenant.schema_name}")
                
                # Execute validation based on validation type
                if validation_type == 'FULL_COMPLIANCE':
                    # Run full validation across all entities
                    validation_results = validation_service.run_full_validation(validation_session)
                    
                elif validation_type in ['PAA_SPECIFIC', 'GMM_SPECIFIC', 'VFA_SPECIFIC']:
                    # Run measurement model specific validation
                    measurement_model = validation_type.replace('_SPECIFIC', '')
                    validation_results = validation_service.run_measurement_model_validation(
                        validation_session, measurement_model
                    )
                    
                else:
                    # For other validation types, run full validation as default
                    validation_results = validation_service.run_full_validation(validation_session)
                
                logger.info(f"Background validation completed for session {validation_session.session_id} in tenant {tenant.schema_name}. "
                           f"Compliance: {validation_results.get('compliance_percentage', 0):.2f}%")
                
        except Exception as e:
            logger.error(f"Background validation failed for session {validation_session.session_id} in tenant {tenant.schema_name}: {str(e)}")
            
            # Update session status to indicate failure within tenant context
            try:
                with schema_context(tenant.schema_name):
                    validation_session.refresh_from_db()
                    validation_session.fail_validation(str(e))
            except Exception as update_error:
                logger.error(f"Failed to update session status: {str(update_error)}")

    def form_valid(self, form):
        # Initialize the IFRS17ValidationService
        validation_session = form.save(commit=False)
        validation_session.created_by = self.request.user
        
        validation_session.save()
        
        # Capture current tenant for background thread
        current_tenant = self.request.tenant
        
        # Start validation in background thread
        validation_thread = threading.Thread(
            target=self._run_validation_in_background,
            args=(validation_session, current_tenant),
            name=f"ValidationThread-{validation_session.session_id}"
        )
        validation_thread.daemon = True  # Thread will die when main program exits
        validation_thread.start()
        
        # Provide immediate feedback to user
        messages.success(
            self.request,
            f'Validation Session "{validation_session.session_name}" has been created and validation is running in the background. '
            f'You can monitor the progress in the validation session list. Session ID: {validation_session.session_id}'
        )
        
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ValidationSessionUpdateView(DataManagementBaseView, UpdateView):
    model = IFRS17ValidationSession
    form_class = ValidationSessionForm
    template_name = 'pages/core/data-management/forms/validation_session_form.html'
    success_url = reverse_lazy('data_management:validation_sessions')

    def form_valid(self, form):
        validation_session = form.save(commit=False)
        validation_session.updated_by = self.request.user
        validation_session.save()
        form.save_m2m()
        messages.success(self.request, 'Validation Session updated successfully')
        response = HttpResponse(status=204)
        response['HX-Redirect'] = self.success_url
        return response

    def form_invalid(self, form):
        context = dict(form=form)
        return render(self.request, self.template_name, context)
