"""
Enterprise Valuation Views
Real-world applicable views for IFRS 17 enterprise valuations
"""
import json
import logging
import threading
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction, models
from django.db.models import Q, Count, Sum, Avg, F
from django.db.models.functions import Extract
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse_lazy, reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.http import require_http_methods
from django.views.generic import ListView, DetailView, CreateView, UpdateView, TemplateView

from core.models import PAAConfiguration
from .forms import (
    ValuationRunFilterForm,
    BulkValuationActionForm, ValuationRunForm,
    MeasurementPeriodFilterForm, MeasurementPeriodForm,
    PAAConfigurationForm
)
from .models import (
    ContractValuationResult,
    CohortGroupValuationResult,
    ValuationError,
    ValuationConfiguration, JournalEntry,
    ProfitAndLoss, BalanceSheet, MeasurementPeriod, ValuationRun, PAAValuationResult
)
from .services import validate_ifrs17_compliance, run_valuation_background, generate_journal_entries_background

logger = logging.getLogger('ifrs17_multitenant')


class ValuationIndexView(View):
    def get(self, request, *args, **kwargs):
        return redirect('valuations:dashboard')


# Base Views
class ValuationBaseView(LoginRequiredMixin):
    """Base view for all enterprise valuation views"""
    extra_context = {'sidebar': 'valuations.html'}


# Dashboard View
class ValuationDashboardView(ValuationBaseView, TemplateView):
    template_name = 'pages/core/valuations/dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Valuations Dashboard'

        # Get recent runs
        recent_runs = ValuationRun.objects.select_related(
            'created_by', 'assumption_set', 'measurement_period', 'business_unit'
        ).order_by('-created_at')[:10]

        # Get statistics
        stats = {
            'total_runs': ValuationRun.objects.count(),
            'completed_runs': ValuationRun.objects.filter(status='COMPLETED').count(),
            'failed_runs': ValuationRun.objects.filter(status='FAILED').count(),
            'running_runs': ValuationRun.objects.filter(
                status__in=['PENDING', 'INITIALIZING', 'LOADING_DATA', 'CALCULATING_CASHFLOWS', 'CALCULATING_LRC',
                            'GENERATING_REPORTS']
            ).count(),
            'total_contracts_processed': ValuationRun.objects.filter(
                status='COMPLETED'
            ).aggregate(total=Sum('total_contracts_processed'))['total'] or 0,
            'total_measurement_periods': MeasurementPeriod.objects.count(),
            'total_paa_results': PAAValuationResult.objects.count(),
            'total_cohort_results': CohortGroupValuationResult.objects.count(),
        }

        # Get performance metrics for last 30 days
        thirty_days_ago = timezone.now() - timedelta(days=30)
        recent_completed_runs = ValuationRun.objects.filter(
            status='COMPLETED',
            end_time__gte=thirty_days_ago
        )

        avg_time = recent_completed_runs.filter(
            start_time__isnull=False, end_time__isnull=False
        ).aggregate(
            avg_time=Avg(Extract(F('end_time') - F('start_time'), 'epoch'))
        )['avg_time'] or 0

        performance_metrics = {
            'avg_execution_time': round(avg_time / 60, 2) if avg_time > 0 else 0,  # Convert to minutes
            'total_contracts_last_30_days': recent_completed_runs.aggregate(
                total=Sum('total_contracts_processed')
            )['total'] or 0,
            'runs_last_30_days': recent_completed_runs.count(),
        }

        # Get active configurations
        active_configs = ValuationConfiguration.objects.filter(is_active=True).count()
        
        # Get latest run
        latest_run = ValuationRun.objects.order_by('-created_at').first()
        last_updated = latest_run.created_at if latest_run else None

        context.update({
            'recent_runs': recent_runs,
            'stats': stats,
            'performance_metrics': performance_metrics,
            'active_configs': active_configs,
            'last_updated': last_updated,
        })

        return context


# ==============================================================================================================
#   Measurement Period Views
# ==============================================================================================================

class MeasurementPeriodTemplateView(ValuationBaseView, TemplateView):
    template_name = 'pages/core/valuations/measurement_periods.html'


class MeasurementPeriodListView(ValuationBaseView, ListView):
    """List view for measurement periods with filtering and pagination"""

    model = MeasurementPeriod
    template_name = 'pages/core/valuations/partials/measurement_periods_list.html'
    context_object_name = 'measurement_periods'
    ordering = ['-reporting_date', '-period_number']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        """Get filtered queryset based on form inputs"""
        queryset = MeasurementPeriod.objects.select_related(
            'functional_currency', 'presentation_currency', 'prior_period'
        )

        # Apply filters
        form = MeasurementPeriodFilterForm(self.request.GET)
        if form.is_valid():
            if form.cleaned_data.get('period_name'):
                queryset = queryset.filter(
                    period_name__icontains=form.cleaned_data['period_name']
                )

            if form.cleaned_data.get('period_code'):
                queryset = queryset.filter(period_code__icontains=form.cleaned_data['period_code'])

            if form.cleaned_data.get('period_type'):
                queryset = queryset.filter(period_type=form.cleaned_data['period_type'])

            if form.cleaned_data.get('status'):
                queryset = queryset.filter(status=form.cleaned_data['status'])

            if form.cleaned_data.get('financial_year'):
                queryset = queryset.filter(financial_year=form.cleaned_data['financial_year'])

            if form.cleaned_data.get('date_from'):
                queryset = queryset.filter(
                    reporting_date__gte=form.cleaned_data['date_from']
                )

            if form.cleaned_data.get('date_to'):
                queryset = queryset.filter(
                    reporting_date__lte=form.cleaned_data['date_to']
                )

        return queryset.order_by('-reporting_date', '-period_number')

    def get_context_data(self, **kwargs):
        """Add additional context data"""
        context = super().get_context_data(**kwargs)

        # Add filter form
        context['filter_form'] = MeasurementPeriodFilterForm(self.request.GET)

        # Add summary statistics
        context['stats'] = {
            'total_periods': MeasurementPeriod.objects.count(),
            'open_periods': MeasurementPeriod.objects.filter(status='OPEN').count(),
            'closed_periods': MeasurementPeriod.objects.filter(status='CLOSED').count(),
            'current_periods': MeasurementPeriod.objects.filter(is_current_period=True).count(),
        }

        return context


class MeasurementPeriodDetailView(ValuationBaseView, DetailView):
    """Detailed view for a single measurement period"""

    model = MeasurementPeriod
    template_name = 'pages/core/valuations/measurement_period_detail.html'
    context_object_name = 'measurement_period'

    def get_context_data(self, **kwargs):
        """Add comprehensive context data for the detail view"""
        context = super().get_context_data(**kwargs)
        measurement_period = self.object

        # Get related valuation runs (filtered by date range since measurement_period field was removed)
        valuation_runs = ValuationRun.objects.filter(
            valuation_date__gte=measurement_period.start_date,
            valuation_date__lte=measurement_period.end_date
        ).select_related('created_by', 'assumption_set').order_by('-created_at')

        # Get journal entries (filtered by date range since measurement_period field was removed)
        journal_entries = JournalEntry.objects.filter(
            entry_date__gte=measurement_period.start_date,
            entry_date__lte=measurement_period.end_date
        ).select_related('debit_account', 'credit_account').order_by('-created_at')[:20]

        # Get financial statements (filtered by date range since measurement_period field was removed)
        profit_loss_statements = ProfitAndLoss.objects.filter(
            statement_date__gte=measurement_period.start_date,
            statement_date__lte=measurement_period.end_date
        ).order_by('-statement_date')

        balance_sheets = BalanceSheet.objects.filter(
            statement_date__gte=measurement_period.start_date,
            statement_date__lte=measurement_period.end_date
        ).order_by('-statement_date')

        # Get latest financial statements
        latest_profit_loss = profit_loss_statements.first()
        latest_balance_sheet = balance_sheets.first()

        # Calculate period metrics
        period_metrics = {
            'duration_days': measurement_period.get_period_duration_days(),
            'is_closed': measurement_period.is_period_closed(),
            'can_be_modified': measurement_period.can_be_modified(),
            'total_valuation_runs': valuation_runs.count(),
            'completed_valuation_runs': valuation_runs.filter(status='COMPLETED').count(),
            'total_journal_entries': journal_entries.count(),
        }

        context.update({
            'valuation_runs': valuation_runs,
            'journal_entries': journal_entries,
            'profit_loss_statements': profit_loss_statements,
            'balance_sheets': balance_sheets,
            'latest_profit_loss': latest_profit_loss,
            'latest_balance_sheet': latest_balance_sheet,
            'period_metrics': period_metrics,
            'can_close_period': measurement_period.status in ['DRAFT', 'OPEN'] and valuation_runs.filter(
                status='COMPLETED').exists(),
            'can_reopen_period': measurement_period.status in ['CLOSED', 'LOCKED'],
        })

        return context


class MeasurementPeriodCreateView(ValuationBaseView, CreateView):
    """Create view for measurement periods"""

    model = MeasurementPeriod
    form_class = MeasurementPeriodForm
    template_name = 'pages/core/valuations/forms/measurement_period_form.html'
    success_url = reverse_lazy('valuations:measurement_periods')

    def form_valid(self, form):
        """Set additional fields before saving"""
        form.instance.created_by = self.request.user
        form.save()
        messages.success(self.request, 'Measurement Period created successfully')
        response = HttpResponse(status=200)
        response["HX-Redirect"] = reverse_lazy('valuations:measurement_periods')
        return response


class MeasurementPeriodUpdateView(ValuationBaseView, UpdateView):
    """Update view for measurement periods"""

    model = MeasurementPeriod
    form_class = MeasurementPeriodForm
    template_name = 'pages/core/valuations/forms/measurement_period_form.html'
    success_url = reverse_lazy('valuations:measurement_periods')

    def form_valid(self, form):
        """Set additional fields before saving"""
        form.instance.updated_by = self.request.user
        form.save()
        messages.success(self.request, 'Measurement Period updated successfully')
        response = HttpResponse(status=200)
        response["HX-Redirect"] = reverse_lazy('valuations:measurement_periods')
        return response


# ==============================================================================================================
#   Valuation Runs  Views
# ==============================================================================================================
class ValuationRunTemplateView(ValuationBaseView, TemplateView):
    template_name = 'pages/core/valuations/valuation_runs.html'


class ValuationRunListView(ValuationBaseView, ListView):
    """List view for enterprise valuation runs with filtering and pagination"""

    model = ValuationRun
    template_name = 'pages/core/valuations/partials/valuation_runs_list.html'
    context_object_name = 'valuation_runs'
    ordering = ['-created_at']
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        """Get filtered queryset based on form inputs"""
        queryset = ValuationRun.objects.select_related(
            'created_by', 'assumption_set', 'business_unit'
        ).prefetch_related('cohort_groups')

        # Apply filters
        form = ValuationRunFilterForm(self.request.GET)
        if form.is_valid():
            if form.cleaned_data.get('run_name'):
                queryset = queryset.filter(
                    run_name__icontains=form.cleaned_data['run_name']
                )

            if form.cleaned_data.get('status'):
                queryset = queryset.filter(status=form.cleaned_data['status'])

            if form.cleaned_data.get('calculation_method'):
                queryset = queryset.filter(
                    calculation_method=form.cleaned_data['calculation_method']
                )

            if form.cleaned_data.get('created_by'):
                queryset = queryset.filter(created_by=form.cleaned_data['created_by'])

            if form.cleaned_data.get('date_from'):
                queryset = queryset.filter(
                    created_at__date__gte=form.cleaned_data['date_from']
                )

            if form.cleaned_data.get('date_to'):
                queryset = queryset.filter(
                    created_at__date__lte=form.cleaned_data['date_to']
                )

        return queryset.order_by('-created_at')

    def get_context_data(self, **kwargs):
        """Add additional context data"""
        context = super().get_context_data(**kwargs)

        # Add filter form
        context['filter_form'] = ValuationRunFilterForm(self.request.GET)

        # Add bulk action form
        context['bulk_action_form'] = BulkValuationActionForm()

        # Add summary statistics
        context['stats'] = {
            'total_runs': ValuationRun.objects.count(),
            'completed_runs': ValuationRun.objects.filter(status='COMPLETED').count(),
            'failed_runs': ValuationRun.objects.filter(status='FAILED').count(),
            'running_runs': ValuationRun.objects.filter(
                status__in=['PENDING', 'INITIALIZING', 'LOADING_DATA', 'CALCULATING_CASHFLOWS', 'CALCULATING_LRC',
                            'GENERATING_REPORTS']
            ).count()
        }

        return context


class ValuationRunCreateView(ValuationBaseView, CreateView):
    form_class = ValuationRunForm
    template_name = 'pages/core/valuations/forms/valuation_run_form.html'
    success_url = reverse_lazy('valuations:valuation_runs')

    def form_valid(self, form):
        messages.success(self.request, 'Valuation Run created successfully')
        return super().form_valid(form)

    def post(self, request, *args, **kwargs):
        form = ValuationRunForm(request.POST)
        if form.is_valid():
            return self.handle_form_valid(form)
        else:
            return self.handle_form_invalid(form)

    def handle_form_valid(self, form):
        try:
            with transaction.atomic():
                # Create and save the valuation run
                valuation_run = form.save(commit=False)
                valuation_run.created_by = self.request.user
                valuation_run.status = 'DRAFT'
                valuation_run.save()
                form.save_m2m()

                # Perform IFRS 17 compliance validation using shared function
                is_valid, validation_errors = validate_ifrs17_compliance(valuation_run, self.request.user)

                # If validation fails, return error response
                if not is_valid:
                    messages.error(self.request,
                                   f"IFRS 17 compliance validation failed with {len(validation_errors)} error(s). Please check the error log.")

                    response = HttpResponse(status=204)
                    response['HX-Redirect'] = reverse_lazy('valuations:valuation_runs_detail',
                                                           args=[valuation_run.id])
                    return response
                valuation_run.save()

                # Audit logging removed - will be replaced with django-audit-library

                # Start background thread for execution
                thread = threading.Thread(
                    target=run_valuation_background,
                    args=(valuation_run, self.request.tenant),
                    daemon=True
                )
                thread.start()

                messages.success(self.request,
                                 f"Valuation run '{valuation_run.run_name}' has been created successfully and is now running.")

                response = HttpResponse(status=204)
                response['HX-Redirect'] = reverse_lazy('valuations:valuation_runs_detail',
                                                       args=[valuation_run.id])
                return response

        except Exception as e:
            logger.error(f"Error creating valuation run: {str(e)}", exc_info=True)

            # Create error record only if valuation_run exists and is saved in database
            if 'valuation_run' in locals() and valuation_run.pk:
                try:
                    ValuationError.objects.create(
                        valuation_run=valuation_run,
                        error_type='SYSTEM',
                        severity='CRITICAL',
                        error_code='CREATE_INITIATION_ERROR',
                        error_message=f"Failed to create valuation run: {str(e)}",
                        created_by=self.request.user
                    )

                    valuation_run.status = 'FAILED'
                    valuation_run.save()
                except Exception as error_creation_exception:
                    logger.error(f"Failed to create error record: {str(error_creation_exception)}", exc_info=True)

            form.add_error(None, f'Error creating valuation run: {str(e)}')
            return self.handle_form_invalid(form)

    def handle_form_invalid(self, form):
        print(form.errors)
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ValuationRunUpdateView(ValuationBaseView, UpdateView):
    """Update view for valuation runs (only allowed for pending runs)"""

    model = ValuationRun
    form_class = ValuationRunForm
    template_name = 'pages/core/valuations/valuation_run_update.html'

    def dispatch(self, request, *args, **kwargs):
        """Check if run can be updated"""
        obj = self.get_object()
        if obj.status != 'PENDING':
            messages.error(request, "Only pending valuation runs can be updated.")
            return redirect('valuations:valuation_runs_detail', pk=obj.pk)
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        """Pass user to form"""
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        """Handle valid form submission"""
        response = super().form_valid(form)

        messages.success(
            self.request,
            f"Valuation run '{self.object.run_name}' updated successfully."
        )

        return response

    def get_success_url(self):
        """Redirect to detail view after update"""
        return reverse('valuations:valuation_runs_detail', kwargs={'pk': self.object.pk})


class ValuationRunRerunView(ValuationBaseView, View):
    """View to handle re-running a valuation with identical logic to create view"""
    template_name = 'pages/core/valuations/forms/valuation_run_form.html'

    def post(self, request, pk):
        valuation_run = get_object_or_404(ValuationRun, pk=pk)

        # Check if valuation is already running
        if valuation_run.status in ['PENDING', 'INITIALIZING', 'LOADING_DATA', 'CALCULATING_CASHFLOWS',
                                    'CALCULATING_LRC', 'GENERATING_REPORTS']:
            messages.error(request, 'Valuation is already running')
            return redirect('valuations:valuation_runs_detail', pk=pk)

        return self.handle_form_valid(valuation_run)

    def handle_form_valid(self, valuation_run: ValuationRun):
        try:
            with transaction.atomic():
                # Clear all previous results and related data (unique to rerun)
                valuation_run.errors.all().delete()
                valuation_run.contract_results.all().delete()
                valuation_run.paa_results.all().delete()
                valuation_run.cohort_results.all().delete()
                valuation_run.paa_results.all().delete()

                # Delete liability reconciliation if exists
                try:
                    if hasattr(valuation_run, 'liability_reconciliation'):
                        valuation_run.liability_reconciliation.delete()
                except Exception as e:
                    logger.warning(f"Could not delete liability reconciliation: {str(e)}")

                # Clear any other related data that might affect calculation process
                # Note: Commented out journal_entries, profit_loss_statement, balance_sheet 
                # as they appear to be removed or not yet implemented
                # valuation_run.journal_entries.all().delete()
                # valuation_run.profit_loss_statement.delete()
                # valuation_run.balance_sheet.delete()

                valuation_run.total_contracts_processed = 0
                valuation_run.total_lrc = Decimal('0')
                valuation_run.total_csm = Decimal('0')
                valuation_run.total_risk_adjustment = Decimal('0')
                valuation_run.contracts_with_errors = 0
                valuation_run.progress_percentage = Decimal('0')
                valuation_run.error_log = ""
                valuation_run.validation_status = 'PENDING'
                valuation_run.approved_by = None
                valuation_run.approval_date = None
                valuation_run.start_time = None
                valuation_run.end_time = None

                # Clear related results
                valuation_run.contract_results.all().delete()
                valuation_run.cohort_results.all().delete()
                # Audit trail deletion removed - will be replaced with django-audit-library

                # Reset status to DRAFT for validation
                valuation_run.status = 'DRAFT'
                valuation_run.save()

                # Perform IFRS 17 compliance validation using shared function
                is_valid, validation_errors = validate_ifrs17_compliance(valuation_run, self.request.user)

                # If validation fails, return error response
                if not is_valid:
                    messages.error(self.request,
                                   f"IFRS 17 compliance validation failed with {len(validation_errors)} error(s). Please check the error log.")

                    response = HttpResponse(status=204)
                    response['HX-Redirect'] = reverse_lazy('valuations:valuation_runs_detail',
                                                           args=[valuation_run.id])
                    return response

                # Audit logging removed - will be replaced with django-audit-library

                # Start background thread for execution
                thread = threading.Thread(
                    target=run_valuation_background,
                    args=(valuation_run, self.request.tenant),
                    daemon=True
                )
                thread.start()

                messages.success(self.request,
                                 f"Valuation run '{valuation_run.run_name}' has been created successfully and is now running.")

                response = HttpResponse(status=204)
                response['HX-Redirect'] = reverse_lazy('valuations:valuation_runs_detail',
                                                       args=[valuation_run.id])
                return response

        except Exception as e:
            logger.error(f"Error creating valuation run: {str(e)}", exc_info=True)

            # Create error record only if valuation_run exists and is saved in database
            if 'valuation_run' in locals() and valuation_run.pk:
                try:
                    ValuationError.objects.create(
                        valuation_run=valuation_run,
                        error_type='SYSTEM',
                        severity='CRITICAL',
                        error_code='CREATE_INITIATION_ERROR',
                        error_message=f"Failed to create valuation run: {str(e)}",
                        created_by=self.request.user
                    )

                    valuation_run.status = 'FAILED'
                    valuation_run.save()
                except Exception as error_creation_exception:
                    logger.error(f"Failed to create error record: {str(error_creation_exception)}", exc_info=True)

            messages.error(self.request, f'Error creating valuation run: {str(e)}')
            return redirect('valuations:valuation_runs_detail', pk=valuation_run.id)

    def handle_form_invalid(self, form):
        print(form.errors)
        context = dict(form=form)
        return render(self.request, self.template_name, context)


class ValuationRunDetailView(ValuationBaseView, DetailView):
    """Detailed view for a single valuation run"""

    model = ValuationRun
    template_name = 'pages/core/valuations/valuation_run_detail.html'
    context_object_name = 'valuation_run'

    def get_context_data(self, **kwargs):
        """Add comprehensive context data for the detail view with new tab structure"""
        context = super().get_context_data(**kwargs)
        valuation_run = self.object

        # Get cohort group results for Cohort Results tab
        cohort_results = CohortGroupValuationResult.objects.filter(
            valuation_run=valuation_run
        ).select_related('cohort_group__portfolio').order_by(
            'cohort_group__portfolio__name', 'cohort_group__name'
        )

        # Get contract results for cohort drill-down
        contract_results = ContractValuationResult.objects.filter(
            valuation_run=valuation_run
        ).select_related('contract', 'cohort_group').order_by('contract__cohort_group__name',
                                                              'contract__contract_number')

        # Get contract results summary
        contract_results_summary = ContractValuationResult.objects.filter(
            valuation_run=valuation_run
        ).aggregate(
            total_contracts=Count('id'),
            contracts_with_errors=Count('id', filter=Q(has_errors=True))
        )
        
        # Get financial metrics from cohort results
        cohort_financial_summary = CohortGroupValuationResult.objects.filter(
            valuation_run=valuation_run
        ).aggregate(
            total_contracts=Sum('total_contracts'),
            total_lrc=Sum('total_closing_lrc'),
            total_lic=Sum('total_lic'),
            # total_csm=Sum('total_closing_csm'),
            total_risk_adjustment=Sum('total_lic_risk_adjustment')
        )
        
        # Merge both summaries
        contract_results_summary.update(cohort_financial_summary)

        # Get errors for Performance tab
        errors_queryset = ValuationError.objects.filter(
            valuation_run=valuation_run
        ).select_related('contract').order_by('-severity', '-first_occurred')

        # Also keep recent errors for summary display
        recent_errors = errors_queryset[:10]

        # Calculate execution metrics for Performance tab
        execution_metrics = self._calculate_execution_metrics(valuation_run)

        # Get journal entries for Journal Entries tab
        journal_entries = JournalEntry.objects.filter(
            valuation_run=valuation_run
        ).select_related('debit_account', 'credit_account').order_by('-entry_date', '-created_at')

        # Get audit trail information for Audit Trail tab
        audit_info = self._get_audit_information(valuation_run)

        # Key metrics for header cards
        key_metrics = self._get_key_metrics(valuation_run, contract_results_summary)

        # Performance statistics for Performance tab
        performance_stats = self._get_performance_statistics(valuation_run, execution_metrics)

        # Error statistics for Performance tab
        error_statistics = self._get_error_statistics(valuation_run)

        # Add tenant context information for display
        # current_tenant = getattr(self.request, 'tenant', None)
        # tenant_info = {
        #     'name': current_tenant.name if current_tenant else 'Unknown',
        #     'schema': current_tenant.schema_name if current_tenant else 'Unknown'
        # }

        # Validate tenant context for journal entries
        # self._validate_tenant_context(journal_entries, current_tenant)

        context.update({
            # Overview Tab Data
            'cohort_results': cohort_results,
            'contract_results_summary': contract_results_summary,
            'recent_errors': recent_errors,
            'key_metrics': key_metrics,

            # Cohort Results Tab Data
            'cohort_results_detailed': cohort_results,
            'contract_results': contract_results,

            # Journal Entries Tab Data
            'journal_entries': journal_entries,
            'has_journal_entries': journal_entries.exists(),
            'can_generate_journal_entries': valuation_run.status == 'COMPLETED' and not journal_entries.exists(),

            # Performance Tab Data
            'execution_metrics': execution_metrics,
            'performance_stats': performance_stats,
            'error_statistics': error_statistics,
            'errors_queryset': errors_queryset,

            # Audit Trail Tab Data
            'audit_info': audit_info,

            # Common functionality
            'can_restart': valuation_run.status in ['FAILED', 'CANCELLED'],
            'can_cancel': valuation_run.status in ['PENDING', 'INITIALIZING', 'LOADING_DATA', 'CALCULATING_CASHFLOWS',
                                                   'CALCULATING_LRC', 'GENERATING_REPORTS'],
            'can_export': valuation_run.status == 'COMPLETED',
        })

        return context

    def _calculate_execution_metrics(self, valuation_run):
        """Calculate execution performance metrics"""
        metrics = {}

        if valuation_run.start_time and valuation_run.end_time:
            duration = valuation_run.end_time - valuation_run.start_time
            metrics['total_duration'] = duration

            if valuation_run.total_contracts_processed > 0 and duration.total_seconds() > 0:
                metrics['contracts_per_second'] = valuation_run.total_contracts_processed / duration.total_seconds()
                metrics[
                    'average_time_per_contract'] = duration.total_seconds() / valuation_run.total_contracts_processed
            elif valuation_run.total_contracts_processed > 0:
                # Handle case where duration is zero (instantaneous processing)
                metrics['contracts_per_second'] = valuation_run.total_contracts_processed
                metrics['average_time_per_contract'] = 0

        if valuation_run.total_contracts_processed > 0:
            metrics['error_rate'] = (
                                            valuation_run.contracts_with_errors / valuation_run.total_contracts_processed) * 100

        return metrics

    def _get_measurement_model_distribution(self, cohort_results):
        """Get distribution of contracts by measurement model"""
        distribution = {}

        for result in cohort_results:
            model = result.cohort_group.measurement_model
            if model not in distribution:
                distribution[model] = {
                    'count': 0,
                    'total_lrc': Decimal('0'),
                    'total_lic': Decimal('0'),
                    'total_csm': Decimal('0')
                }

            distribution[model]['count'] += result.total_contracts
            distribution[model]['total_lrc'] += result.total_closing_lrc or Decimal('0')
            distribution[model]['total_lic'] += result.total_lic or Decimal('0')
            # Handle CSM - PAA contracts don't have CSM, so use 0 if attribute doesn't exist
            if hasattr(result, 'total_closing_csm'):
                distribution[model]['total_csm'] += result.total_closing_csm or Decimal('0')
            else:
                distribution[model]['total_csm'] += Decimal('0')

        return distribution

    def _get_key_metrics(self, valuation_run: ValuationRun, contract_summary):
        """Get key metrics for header cards"""
        return {
            'total_contracts': contract_summary.get('total_contracts', 0),
            'total_lrc': contract_summary.get('total_lrc', Decimal('0')),
            'total_csm': contract_summary.get('total_csm', Decimal('0')),
            'total_risk_adjustment': contract_summary.get('total_risk_adjustment', Decimal('0')),
            'execution_time': valuation_run.execution_duration_seconds,
            'memory_usage': getattr(valuation_run, 'memory_usage_mb', 0),
            'error_count': len(ValuationError.objects.filter(valuation_run=valuation_run)),
            'success_rate': self._calculate_success_rate(valuation_run),
            'critical_issues': valuation_run.has_critical_errors,
            'warnings': len(ValuationError.objects.filter(valuation_run=valuation_run, severity='WARNING'))
        }

    def _get_audit_information(self, valuation_run):
        """Get audit trail information"""
        return {
            'created_date': valuation_run.created_at,
            'created_by': valuation_run.created_by,
            'last_modified': valuation_run.updated_at,
            'modified_by': getattr(valuation_run, 'updated_by', None),
            'version': getattr(valuation_run, 'version', '1.0'),
            'approval_status': getattr(valuation_run, 'validation_status', 'Not Validated'),

        }

    def _get_performance_statistics(self, valuation_run, execution_metrics):
        """Get performance statistics"""
        return {
            'contracts_per_second': execution_metrics.get('contracts_per_second', 0),
            'average_time_per_contract': execution_metrics.get('average_time_per_contract', 0),
            'error_rate': execution_metrics.get('error_rate', 0),
            'memory_efficiency': self._calculate_memory_efficiency(valuation_run),
            'cpu_utilization': getattr(valuation_run, 'cpu_utilization_percent', 0)
        }

    def _get_ifrs17_compliance_summary(self, valuation_run):
        """Get IFRS 17 compliance summary"""
        return {
            'measurement_approach': getattr(valuation_run, 'calculation_method', 'DETERMINISTIC'),
            'discount_curve': getattr(valuation_run.assumption_set, 'discount_curve',
                                      'Standard') if valuation_run.assumption_set else 'Standard',
            'risk_adjustment_method': getattr(valuation_run.assumption_set, 'risk_adjustment_method',
                                              'CoV') if valuation_run.assumption_set else 'CoV',
            'onerous_contract_test': getattr(valuation_run, 'validation_status', 'Not Validated') == 'PASSED',
            'csm_allocation': 'Systematic' if valuation_run.status == 'COMPLETED' else 'Pending',
            'critical_issues': valuation_run.has_critical_errors,
            'warnings': len(ValuationError.objects.filter(valuation_run=valuation_run, severity='WARNING'))
        }

    def _calculate_success_rate(self, valuation_run):
        """Calculate success rate percentage"""
        if valuation_run.total_contracts_processed > 0:
            successful = valuation_run.total_contracts_processed - valuation_run.contracts_with_errors
            return (successful / valuation_run.total_contracts_processed) * 100
        return 100 if valuation_run.status == 'COMPLETED' else 0

    def _calculate_memory_efficiency(self, valuation_run):
        """Calculate memory efficiency metric"""
        memory_usage = getattr(valuation_run, 'memory_usage_mb', 0)
        if memory_usage and valuation_run.total_contracts_processed:
            return valuation_run.total_contracts_processed / memory_usage
        return 0

    def _get_error_statistics(self, valuation_run):
        """Get simplified error statistics using existing model fields"""
        # Get actual error counts from related ValuationError objects
        error_counts = valuation_run.errors.aggregate(
            total_errors=models.Count('id'),
            critical_errors=models.Count('id', filter=models.Q(severity='CRITICAL')),
            high_errors=models.Count('id', filter=models.Q(severity='HIGH')),
            medium_errors=models.Count('id', filter=models.Q(severity='MEDIUM')),
            low_errors=models.Count('id', filter=models.Q(severity='LOW'))
        )

        return {
            'by_severity': {
                'critical': error_counts.get('critical_errors', 0),
                'high': error_counts.get('high_errors', 0),
                'medium': error_counts.get('medium_errors', 0),
                'low': error_counts.get('low_errors', 0)
            },
            'summary': {
                'total_errors': error_counts.get('total_errors', 0),
                'contracts_with_errors': valuation_run.contracts_with_errors,
                'error_rate': (
                        valuation_run.contracts_with_errors / valuation_run.total_contracts_processed * 100
                ) if valuation_run.total_contracts_processed > 0 else 0,
                'has_critical_errors': valuation_run.has_critical_errors
            }
        }

    # def _get_financial_summary(self, latest_profit_loss, latest_balance_sheet):
    #     """Calculate financial summary metrics from latest statements"""
    #     summary = {
    #         'total_revenue': 0,
    #         'net_profit': 0,
    #         'total_assets': 0,
    #         'total_liabilities': 0,
    #         'total_equity': 0,
    #         'insurance_revenue': 0,
    #         'insurance_service_expenses': 0,
    #         'insurance_contract_liabilities': 0,
    #         'insurance_contract_assets': 0,
    #         'profit_margin': 0,
    #         'return_on_equity': 0,
    #         'has_statements': False
    #     }
    #
    #     if latest_profit_loss:
    #         summary.update({
    #             'total_revenue': latest_profit_loss.total_revenue,
    #             'net_profit': latest_profit_loss.net_profit,
    #             'insurance_revenue': latest_profit_loss.insurance_revenue,
    #             'insurance_service_expenses': (
    #                     latest_profit_loss.incurred_claims +
    #                     latest_profit_loss.amortization_of_acquisition_costs
    #             ),
    #             'has_statements': True
    #         })
    #
    #         # Calculate profit margin
    #         if latest_profit_loss.total_revenue and latest_profit_loss.total_revenue != 0:
    #             summary['profit_margin'] = (
    #                     latest_profit_loss.net_profit / latest_profit_loss.total_revenue * 100
    #             )
    #
    #     if latest_balance_sheet:
    #         summary.update({
    #             'total_assets': latest_balance_sheet.total_assets,
    #             'total_liabilities': latest_balance_sheet.total_liabilities,
    #             'total_equity': latest_balance_sheet.total_equity,
    #             'insurance_contract_liabilities': latest_balance_sheet.insurance_contract_liabilities_lrc,
    #             'insurance_contract_assets': latest_balance_sheet.insurance_contract_assets_lrc,
    #             'has_statements': True
    #         })
    #
    #         # Calculate return on equity
    #         if (latest_balance_sheet.total_equity and latest_balance_sheet.total_equity != 0 and
    #                 latest_profit_loss and latest_profit_loss.net_profit):
    #             summary['return_on_equity'] = (
    #                     latest_profit_loss.net_profit / latest_balance_sheet.total_equity * 100
    #             )
    #
    #     return summary
    #
    # def _get_financial_summary(self, profit_loss, balance_sheet):
    #     """Calculate financial summary metrics from latest statements"""
    #     summary = {
    #         'total_revenue': 0,
    #         'net_profit': 0,
    #         'total_assets': 0,
    #         'total_liabilities': 0,
    #         'total_equity': 0,
    #         'insurance_revenue': 0,
    #         'incurred_claims': 0,
    #         'investment_income': 0,
    #         'has_statements': False
    #     }
    #
    #     if profit_loss:
    #         summary.update({
    #             'insurance_revenue': profit_loss.insurance_revenue or 0,
    #             'incurred_claims': profit_loss.incurred_claims or 0,
    #             'investment_income': profit_loss.investment_income or 0,
    #             'net_profit': profit_loss.net_profit or 0,
    #             'total_revenue': profit_loss.insurance_revenue or 0,
    #             'has_statements': True
    #         })
    #
    #     if balance_sheet:
    #         summary.update({
    #             'total_assets': balance_sheet.total_assets or 0,
    #             'total_liabilities': balance_sheet.total_liabilities or 0,
    #             'total_equity': balance_sheet.total_equity or 0,
    #             'has_statements': True
    #         })
    #
    #     return summary

    # def _validate_tenant_context(self, journal_entries, current_tenant):
    #     """Validate that journal entries are properly filtered for the current tenant"""
    #     if current_tenant and journal_entries.exists():
    #         # Log tenant context validation for audit purposes
    #         logger.info(f"Validating tenant context for {journal_entries.count()} journal entries")
    #         logger.info(f"Current tenant: {current_tenant.name} (schema: {current_tenant.schema_name})")
    #
    #         # In django-tenants, schema isolation ensures tenant separation
    #         # This validation confirms the context is working correctly
    #         if current_tenant.schema_name == 'koil':
    #             logger.info("✓ Journal entries are being displayed for 'koil' tenant")
    #         else:
    #             logger.info(f"✓ Journal entries are being displayed for '{current_tenant.schema_name}' tenant")


@login_required
def export_contract_details_csv(request, pk):
    """Export contract valuation results to CSV"""
    valuation_run = get_object_or_404(ValuationRun, pk=pk)

    if valuation_run.status != 'COMPLETED':
        messages.error(request, "Only completed valuation runs can be exported.")
        return redirect('valuations:valuation_runs_detail', pk=pk)

    try:
        import csv
        from django.http import HttpResponse

        # Create HTTP response with CSV content type
        response = HttpResponse(content_type='text/csv')
        response[
            'Content-Disposition'] = f'attachment; filename="contract_details_{valuation_run.run_name}_{valuation_run.valuation_date}.csv"'

        # Create CSV writer
        writer = csv.writer(response)

        # Write CSV headers
        headers = [
            'Contract Number',
            'Cohort Group',
            'Product Type',
            'Measurement Model',
            'Contract Status',
            'Annual Premium',
            'Issue Date',
            'Inception Date',
            'Maturity Date',
            'Sum Assured',
            'Premium Frequency',
            'Policy Term',
            'Insured Age at Entry',
            'Contract Currency',
            'PV Future Premiums',
            'PV Future Benefits',
            'PV Future Expenses',
            'PV Future Commissions',
            'LRC Excluding Loss Component',
            'Loss Component',
            'Total LRC',
            'Opening CSM',
            'Interest Accretion',
            'Service Released',
            'Experience Adjustments',
            'Closing CSM',
            'Risk Adjustment',
            'Coverage Units Current',
            'Coverage Units Remaining',
            'Discount Rate Liability',
            'Discount Rate CSM',
            'Calculation Method',
            'Has Errors',
            'Error Messages',
            'Calculation Date'
        ]
        writer.writerow(headers)

        # Get contract results with related data
        contract_results = ContractValuationResult.objects.filter(
            valuation_run=valuation_run
        ).select_related(
            'contract',
            'contract__cohort_group',
            'contract__product_type'
        ).order_by('contract__contract_number')

        # Write data rows
        for result in contract_results:
            # Handle error messages - convert list to string
            error_messages = ''
            if result.error_messages:
                if isinstance(result.error_messages, list):
                    error_messages = '; '.join(result.error_messages)
                else:
                    error_messages = str(result.error_messages)

            row = [
                result.contract.contract_number,
                result.contract.cohort_group.name if result.contract.cohort_group else '',
                result.contract.product_type.name if result.contract.product_type else '',
                result.contract.measurement_model or '',
                result.contract.contract_status,
                float(result.contract.annual_premium) if result.contract.annual_premium else 0,
                result.contract.issue_date.strftime('%Y-%m-%d') if result.contract.issue_date else '',
                result.contract.inception_date.strftime('%Y-%m-%d') if result.contract.inception_date else '',
                result.contract.maturity_date.strftime('%Y-%m-%d') if result.contract.maturity_date else '',
                float(result.contract.sum_assured) if result.contract.sum_assured else 0,
                result.contract.premium_frequency if result.contract.premium_frequency else '',
                result.contract.policy_term if result.contract.policy_term else '',
                result.contract.insured_age_at_entry if result.contract.insured_age_at_entry else '',
                result.contract.contract_currency.code if result.contract.contract_currency else '',
                float(result.pv_future_premiums) if result.pv_future_premiums else 0,
                float(result.pv_future_benefits) if result.pv_future_benefits else 0,
                float(result.pv_future_expenses) if result.pv_future_expenses else 0,
                float(result.pv_future_commissions) if result.pv_future_commissions else 0,
                float(result.lrc_excluding_loss_component) if result.lrc_excluding_loss_component else 0,
                float(result.loss_component) if result.loss_component else 0,
                float(result.total_lrc) if result.total_lrc else 0,
                float(result.opening_csm) if result.opening_csm else 0,
                float(result.interest_accretion) if result.interest_accretion else 0,
                float(result.service_released) if result.service_released else 0,
                float(result.experience_adjustments) if result.experience_adjustments else 0,
                float(result.closing_csm) if result.closing_csm else 0,
                float(result.risk_adjustment) if result.risk_adjustment else 0,
                float(result.coverage_units_current) if result.coverage_units_current else 0,
                float(result.coverage_units_remaining) if result.coverage_units_remaining else 0,
                float(result.discount_rate_liability) if result.discount_rate_liability else 0,
                float(result.discount_rate_csm) if result.discount_rate_csm else 0,
                result.calculation_method,
                'Yes' if result.has_errors else 'No',
                error_messages,
                result.calculation_date.strftime('%Y-%m-%d %H:%M:%S') if result.calculation_date else ''
            ]
            writer.writerow(row)

        logger.info(
            f"Contract details CSV exported for valuation run {valuation_run.run_name} by {request.user.username}")
        return response

    except Exception as e:
        logger.error(f"Error exporting contract details CSV: {str(e)}", exc_info=True)
        messages.error(request, f"Error exporting contract details: {str(e)}")
        return redirect('valuations:valuation_runs_detail', pk=pk)


# @login_required
# @require_http_methods(["POST"])
# def start_valuation_run(request, pk):
#     """Start a valuation run"""
#     valuation_run = get_object_or_404(ValuationRun, pk=pk)
#
#     if valuation_run.status != 'PENDING':
#         messages.error(request, "Only pending valuation runs can be started.")
#         return redirect('valuations:valuation_runs_detail', pk=pk)
#
#     try:
#         # Initialize calculation engine
#         engine = EnterpriseCalculationEngine(valuation_run)
#
#         # Start calculation in background (in production, use Celery)
#         # For now, we'll run synchronously
#         success = engine.execute_valuation()
#
#         if success:
#             messages.success(request, f"Valuation run '{valuation_run.run_name}' completed successfully.")
#         else:
#             messages.error(request,
#                            f"Valuation run '{valuation_run.run_name}' failed. Check the error log for details.")
#
#     except Exception as e:
#         logger.error(f"Error starting valuation run {pk}: {str(e)}", exc_info=True)
#         messages.error(request, f"Error starting valuation run: {str(e)}")
#
#     return redirect('valuations:valuation_runs_detail', pk=pk)

#
# @login_required
# @require_http_methods(["POST"])
# def cancel_valuation_run(request, pk):
#     """Cancel a running valuation"""
#     valuation_run = get_object_or_404(ValuationRun, pk=pk)
#
#     if valuation_run.status not in ['PENDING', 'INITIALIZING', 'LOADING_DATA', 'CALCULATING_CASHFLOWS',
#                                     'CALCULATING_LRC', 'GENERATING_REPORTS']:
#         messages.error(request, "Only running valuation runs can be cancelled.")
#         return redirect('valuations:valuation_runs_detail', pk=pk)
#
#     try:
#         valuation_run.status = 'CANCELLED'
#         valuation_run.end_time = timezone.now()
#         valuation_run.save()
#
#
#         logger.info(f"Valuation run {valuation_run.pk} cancelled by user {request.user.username}", extra={
#             'valuation_run_id': valuation_run.pk,
#             'action': 'CANCELLED',
#             'user_id': request.user.id,
#             'cancelled_by_user': True
#         })
#
#         messages.success(request, f"Valuation run '{valuation_run.run_name}' cancelled successfully.")
#
#     except Exception as e:
#         logger.error(f"Error cancelling valuation run {pk}: {str(e)}", exc_info=True)
#         messages.error(request, f"Error cancelling valuation run: {str(e)}")
#
#     return redirect('valuations:valuation_runs_detail', pk=pk)
#

# @login_required
# def valuation_run_progress(request, pk):
#     """Get real-time progress of a valuation run (AJAX endpoint)"""
#     valuation_run = get_object_or_404(ValuationRun, pk=pk)
#
#     data = {
#         'status': valuation_run.status,
#         'progress_percentage': float(valuation_run.progress_percentage or 0),
#         'total_contracts': valuation_run.total_contracts_processed or 0,
#         'contracts_with_errors': valuation_run.contracts_with_errors or 0,
#         'last_updated': valuation_run.updated_at.isoformat() if valuation_run.updated_at else None
#     }
#
#     # Add execution time if available
#     if valuation_run.start_time:
#         if valuation_run.end_time:
#             duration = valuation_run.end_time - valuation_run.start_time
#         else:
#             duration = timezone.now() - valuation_run.start_time
#
#         data['execution_time_seconds'] = int(duration.total_seconds())
#
#     return JsonResponse(data)
#

@login_required
def cohort_group_results(request, pk):
    """Get cohort group results for a valuation run (AJAX endpoint)"""
    valuation_run = get_object_or_404(ValuationRun, pk=pk)

    results = CohortGroupValuationResult.objects.filter(
        valuation_run=valuation_run
    ).select_related('cohort_group__portfolio').values(
        'cohort_group__name',
        'cohort_group__portfolio__name',
        'total_contracts',
        'total_lrc',
        'total_closing_csm',
        'total_risk_adjustment',
        'contracts_with_errors'
    )

    return JsonResponse({'results': list(results)})


@login_required
def export_valuation_results(request, pk):
    """Export valuation results to Excel"""
    valuation_run = get_object_or_404(ValuationRun, pk=pk)

    if valuation_run.status != 'COMPLETED':
        messages.error(request, "Only completed valuation runs can be exported.")
        return redirect('valuations:valuation_runs_detail', pk=pk)

    try:
        # Import here to avoid dependency issues if openpyxl not installed
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils.dataframe import dataframe_to_rows
        import pandas as pd

        # Create workbook
        wb = Workbook()

        # Summary sheet
        ws_summary = wb.active
        ws_summary.title = "Summary"

        # Add summary data
        summary_data = [
            ['Valuation Run Summary', ''],
            ['Run Name', valuation_run.run_name],
            ['Valuation Date', valuation_run.valuation_date.strftime('%Y-%m-%d')],
            ['Calculation Method', valuation_run.get_calculation_method_display()],
            ['Total Contracts', valuation_run.total_contracts_processed],
            ['Contracts with Errors', valuation_run.contracts_with_errors],
            ['Total LRC', float(valuation_run.total_lrc or 0)],
            ['Total CSM', float(valuation_run.total_csm or 0)],
            ['Total Risk Adjustment', float(valuation_run.total_risk_adjustment or 0)],
            ['Execution Time (seconds)', valuation_run.execution_duration_seconds],
            ['Created By', str(valuation_run.created_by)],
            ['Created At', valuation_run.created_at.strftime('%Y-%m-%d %H:%M:%S')]
        ]

        for row_num, (label, value) in enumerate(summary_data, 1):
            ws_summary.cell(row=row_num, column=1, value=label).font = Font(bold=True)
            ws_summary.cell(row=row_num, column=2, value=value)

        # Cohort results sheet
        cohort_results = CohortGroupValuationResult.objects.filter(
            valuation_run=valuation_run
        ).select_related('cohort_group__portfolio')

        if cohort_results.exists():
            ws_cohorts = wb.create_sheet("Cohort Results")

            # Headers
            headers = [
                'Cohort Group', 'Portfolio', 'Measurement Model', 'Total Contracts',
                'Active Contracts', 'Contracts with Errors', 'Onerous Contracts', 'Total Closing LRC',
                'Total LIC', 'Total LIC Risk Adjustment', 'Total Insurance Revenue', 'Total Incurred Claims'
            ]

            for col_num, header in enumerate(headers, 1):
                cell = ws_cohorts.cell(row=1, column=col_num, value=header)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="CCCCCC", end_color="CCCCCC", fill_type="solid")

            # Data rows
            for row_num, result in enumerate(cohort_results, 2):
                data = [
                    result.cohort_group.name,
                    result.cohort_group.portfolio.name,
                    result.cohort_group.measurement_model or '',
                    result.total_contracts,
                    result.active_contracts,
                    result.contracts_with_errors,
                    result.onerous_contracts,
                    float(result.total_closing_lrc or 0),
                    float(result.total_lic or 0),
                    float(result.total_lic_risk_adjustment or 0),
                    float(result.total_insurance_revenue or 0),
                    float(result.total_incurred_claims or 0)
                ]

                for col_num, value in enumerate(data, 1):
                    ws_cohorts.cell(row=row_num, column=col_num, value=value)

        # Contract results sheet
        contract_results = ContractValuationResult.objects.filter(
            valuation_run=valuation_run
        ).select_related(
            'contract__cohort_group__portfolio',
            'contract__product_type',
            'contract__contract_currency'
        ).order_by('contract__cohort_group__name', 'contract__contract_number')

        if contract_results.exists():
            ws_contracts = wb.create_sheet("Contract Results")

            # Contract headers
            contract_headers = [
                'Contract Number', 'Cohort Group', 'Portfolio', 'Product Type',
                'Measurement Model', 'Contract Status', 'Premium Frequency', 'Modal Premium', 'Issue Date',
                'Inception Date', 'Maturity Date', 'Sum Assured', 'Premium Frequency',
                'Policy Term', 'Insured Age at Entry', 'Contract Currency',
                'Risk Adjustment', 'Has Errors', 'Error Messages', 'Calculation Method'
            ]

            for col_num, header in enumerate(contract_headers, 1):
                cell = ws_contracts.cell(row=1, column=col_num, value=header)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="CCCCCC", end_color="CCCCCC", fill_type="solid")

            # Contract data rows
            for row_num, result in enumerate(contract_results, 2):
                contract_data = [
                    result.contract.contract_number,
                    result.contract.cohort_group.name if result.contract.cohort_group else '',
                    result.contract.cohort_group.portfolio.name if result.contract.cohort_group and result.contract.cohort_group.portfolio else '',
                    result.contract.product_type.name if result.contract.product_type else '',
                    result.contract.cohort_group.measurement_model if result.contract.cohort_group else '',
                    result.contract.contract_status,
                    result.contract.premium_frequency if result.contract.premium_frequency else '',
                    float(result.contract.modal_premium) if result.contract.modal_premium else 0,
                    result.contract.issue_date.strftime('%Y-%m-%d') if result.contract.issue_date else '',
                    result.contract.inception_date.strftime('%Y-%m-%d') if result.contract.inception_date else '',
                    result.contract.maturity_date.strftime('%Y-%m-%d') if result.contract.maturity_date else '',
                    float(result.contract.sum_assured) if result.contract.sum_assured else 0,
                    result.contract.premium_frequency if result.contract.premium_frequency else '',
                    result.contract.policy_term if result.contract.policy_term else '',
                    result.contract.insured_age_at_entry if result.contract.insured_age_at_entry else '',
                    result.contract.contract_currency.code if result.contract.contract_currency else '',
                    float(result.risk_adjustment) if hasattr(result, 'risk_adjustment') and result.risk_adjustment else 0,
                    result.has_errors,
                    ', '.join(result.error_messages) if result.error_messages else '',
                    result.calculation_method
                ]

                for col_num, value in enumerate(contract_data, 1):
                    ws_contracts.cell(row=row_num, column=col_num, value=value)

        # Journal entries sheet
        journal_entries = JournalEntry.objects.filter(
            valuation_run=valuation_run
        ).select_related(
            'debit_account', 'credit_account', 'currency',
            'contract', 'cohort_group', 'original_entry',
            'prepared_by', 'approved_by', 'posted_by'
        ).order_by('entry_date', 'entry_number')

        if journal_entries.exists():
            ws_journal = wb.create_sheet("Journal Entries")

            # Journal headers
            journal_headers = [
                'Entry Number', 'Entry Date', 'Posting Date', 'Entry Type',
                'Description', 'Reference', 'Status', 'Debit Account Code',
                'Debit Account Name', 'Credit Account Code', 'Credit Account Name',
                'Amount', 'Functional Currency Amount', 'Currency', 'Exchange Rate',
                'IFRS17 Component', 'Contract Number', 'Cohort Group', 'Product Line',
                'Is Reversal', 'Original Entry Number', 'Reversal Reason',
                'Prepared By', 'Approved By', 'Posted By', 'Approved Date',
                'Posted Date', 'Source System', 'Batch ID'
            ]

            for col_num, header in enumerate(journal_headers, 1):
                cell = ws_journal.cell(row=1, column=col_num, value=header)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="CCCCCC", end_color="CCCCCC", fill_type="solid")

            # Journal data rows
            for row_num, entry in enumerate(journal_entries, 2):
                journal_data = [
                    entry.entry_number,
                    entry.entry_date.strftime('%Y-%m-%d') if entry.entry_date else '',
                    entry.posting_date.strftime('%Y-%m-%d') if entry.posting_date else '',
                    entry.get_entry_type_display(),
                    entry.description,
                    entry.reference,
                    entry.get_status_display(),
                    entry.debit_account.account_code if entry.debit_account else '',
                    entry.debit_account.account_name if entry.debit_account else '',
                    entry.credit_account.account_code if entry.credit_account else '',
                    entry.credit_account.account_name if entry.credit_account else '',
                    float(entry.amount) if entry.amount else 0,
                    float(entry.functional_currency_amount) if entry.functional_currency_amount else 0,
                    entry.currency.code if entry.currency else '',
                    float(entry.exchange_rate) if entry.exchange_rate else 1,
                    entry.get_ifrs17_component_display() if hasattr(entry, 'get_ifrs17_component_display') else entry.ifrs17_component,
                    entry.contract.contract_number if entry.contract else '',
                    entry.cohort_group.name if entry.cohort_group else '',
                    entry.product_line,
                    entry.is_reversal,
                    entry.original_entry.entry_number if entry.original_entry else '',
                    entry.reversal_reason,
                    entry.prepared_by.username if entry.prepared_by else '',
                    entry.approved_by.username if entry.approved_by else '',
                    entry.posted_by.username if entry.posted_by else '',
                    entry.approved_date.strftime('%Y-%m-%d %H:%M:%S') if entry.approved_date else '',
                    entry.posted_date.strftime('%Y-%m-%d %H:%M:%S') if entry.posted_date else '',
                    entry.source_system,
                    entry.batch_id
                ]

                for col_num, value in enumerate(journal_data, 1):
                    ws_journal.cell(row=row_num, column=col_num, value=value)

        # PAA Results sheet
        paa_results = PAAValuationResult.objects.filter(
            valuation_run=valuation_run
        ).select_related('contract', 'contract__cohort_group', 'contract__product_type')

        if paa_results.exists():
            ws_paa = wb.create_sheet("PAA Results")

            # PAA headers - Added Best Estimate Liability, Reinsurance Contract Assets, and Risk Adjustment Method
            paa_headers = [
                'Contract Number', 'Cohort Group', 'Product Type', 'Inception Date', 'Maturity Date', 'Modal Premium', 'Premium Frequency', 
                'Initial LRC', 'LRC Amortization', 'LRC Interest Accretion', 'Closing LRC',
                'Best Estimate Liability (LRC)',  # Added
                'Reported Claims', 'IBNR Claims', 
                'Best Estimate Liability (LIC)',  # Added: reported_claims + ibnr_claims
                'LIC Risk Adjustment', 'Risk Adjustment Method',  # Added method
                'LIC Interest Accretion', 'Total LIC', 'Reinsurance Recoverables',
                'Reinsurance Contract Assets (Closing)',  # Added
                'Net LIC', 'Is Onerous', 'Onerous Loss', 'Current Coverage Units',
                'Remaining Coverage Units', 'Coverage Period Days', 'Elapsed Period Days',
                'Premiums Received', 'Commission Paid', 'Insurance Revenue',
                'Incurred Claims', 'Claim Payments', 'Has Errors', 'Error Messages'
            ]

            for col_num, header in enumerate(paa_headers, 1):
                cell = ws_paa.cell(row=1, column=col_num, value=header)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="CCCCCC", end_color="CCCCCC", fill_type="solid")

            # Pre-fetch reinsurance contract assets for better performance
            from valuations.models import ReinsuranceContractHeldResult
            reinsurance_assets_map = {}
            reinsurance_results = ReinsuranceContractHeldResult.objects.filter(
                valuation_run=valuation_run
            ).select_related('contract')
            for ri_result in reinsurance_results:
                reinsurance_assets_map[ri_result.contract_id] = ri_result

            # PAA data rows
            for row_num, result in enumerate(paa_results, 2):
                # Helper function to safely convert values for Excel
                def safe_excel_value(value):
                    if value is None:
                        return ''
                    elif isinstance(value, (list, dict)):
                        return str(value) if value else ''
                    elif isinstance(value, bool):
                        return value
                    else:
                        return value

                # Calculate Best Estimate Liability (LIC) = reported_claims + ibnr_claims
                best_estimate_lic = (result.reported_claims or Decimal('0')) + (result.ibnr_claims or Decimal('0'))
                
                # Best Estimate Liability (LRC) = initial_lrc (for PAA)
                best_estimate_lrc = result.initial_lrc or Decimal('0')
                
                # Get Risk Adjustment Method from calculation_parameters
                risk_adjustment_method = ''
                if result.calculation_parameters:
                    risk_adjustment_method = result.calculation_parameters.get('risk_adjustment_method', '')
                
                # Get Reinsurance Contract Assets (Closing) if available
                reinsurance_contract_asset = Decimal('0')
                if result.contract_id in reinsurance_assets_map:
                    ri_result = reinsurance_assets_map[result.contract_id]
                    reinsurance_contract_asset = ri_result.closing_reinsurance_asset or Decimal('0')

                paa_data = [
                    result.contract.contract_number,
                    result.contract.cohort_group.name if result.contract.cohort_group else '',
                    result.contract.product_type.name if result.contract.product_type else '',
                    result.contract.inception_date,
                    result.contract.maturity_date,
                    float(result.contract.modal_premium or 0),
                    result.contract.premium_frequency,
                    float(result.initial_lrc or 0),
                    float(result.lrc_amortization or 0),
                    float(result.lrc_interest_accretion or 0),
                    float(result.closing_lrc or 0),
                    float(best_estimate_lrc),  # Best Estimate Liability (LRC)
                    float(result.reported_claims or 0),
                    float(result.ibnr_claims or 0),
                    float(best_estimate_lic),  # Best Estimate Liability (LIC)
                    float(result.lic_risk_adjustment or 0),
                    risk_adjustment_method,  # Risk Adjustment Method
                    float(result.lic_interest_accretion or 0),
                    float(result.total_lic or 0),
                    float(result.reinsurance_recoverables or 0),
                    float(reinsurance_contract_asset),  # Reinsurance Contract Assets (Closing)
                    float(result.net_lic or 0),
                    result.is_onerous,
                    float(result.onerous_loss or 0),
                    float(result.current_coverage_units or 0),
                    float(result.remaining_coverage_units or 0),
                    result.coverage_period_days or 0,
                    result.elapsed_period_days or 0,
                    float(result.premiums_received or 0),
                    float(result.commission_paid or 0),
                    float(result.insurance_revenue or 0),
                    float(result.incurred_claims or 0),
                    float(result.claim_payments or 0),
                    result.has_errors,
                    safe_excel_value(result.error_messages)
                ]

                for col_num, value in enumerate(paa_data, 1):
                    ws_paa.cell(row=row_num, column=col_num, value=value)

        # GMM Results sheet (ContractValuationResult)
        gmm_results = ContractValuationResult.objects.filter(
            valuation_run=valuation_run
        ).select_related('contract', 'contract__cohort_group', 'contract__product_type')

        if gmm_results.exists():
            ws_gmm = wb.create_sheet("GMM Results")

            # GMM headers (based on available fields)
            gmm_headers = [
                'Contract Number', 'Cohort Group', 'Product Type', 'Inception Date', 'Maturity Date',
                'Risk Adjustment', 'Has Errors', 'Error Messages',
                'Created At', 'Updated At'
            ]

            for col_num, header in enumerate(gmm_headers, 1):
                cell = ws_gmm.cell(row=1, column=col_num, value=header)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="CCCCCC", end_color="CCCCCC", fill_type="solid")

            # GMM data rows
            for row_num, result in enumerate(gmm_results, 2):
                # Helper function to safely convert values for Excel
                def safe_excel_value(value):
                    if value is None:
                        return ''
                    elif isinstance(value, (list, dict)):
                        return str(value) if value else ''
                    elif isinstance(value, bool):
                        return value
                    else:
                        return value

                gmm_data = [
                    result.contract.contract_number,
                    result.contract.cohort_group.name if result.contract.cohort_group else '',
                    result.contract.product_type.name if result.contract.product_type else '',
                    result.contract.inception_date,
                    result.contract.maturity_date,
                    float(result.risk_adjustment or 0),
                    result.has_errors,
                    safe_excel_value(result.error_messages),
                    result.created_at.strftime('%Y-%m-%d %H:%M:%S') if result.created_at else '',
                    result.updated_at.strftime('%Y-%m-%d %H:%M:%S') if result.updated_at else ''
                ]

                for col_num, value in enumerate(gmm_data, 1):
                    ws_gmm.cell(row=row_num, column=col_num, value=value)

        # Errors sheet
        valuation_errors = ValuationError.objects.filter(
            valuation_run=valuation_run
        ).select_related(
            'contract', 'resolved_by'
        ).order_by('-severity', '-first_occurred')

        if valuation_errors.exists():
            ws_errors = wb.create_sheet("Errors")

            # Error headers
            error_headers = [
                'Error ID', 'Error Code', 'Error Type', 'Severity', 'Title',
                'Error Message', 'Description', 'Contract Number', 'Calculation Stage',
                'Module Name', 'Function Name', 'Line Number', 'Affected Standards',
                'Compliance Impact', 'Affects Compliance', 'Resolution Status',
                'Resolution Notes', 'Resolved By', 'Resolved At', 'First Occurred',
                'Last Occurred', 'Occurrence Count'
            ]

            for col_num, header in enumerate(error_headers, 1):
                cell = ws_errors.cell(row=1, column=col_num, value=header)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="FFCCCC", end_color="FFCCCC", fill_type="solid")

            # Error data rows
            for row_num, error in enumerate(valuation_errors, 2):
                # Helper function to safely convert values for Excel
                def safe_excel_value(value):
                    if value is None:
                        return ''
                    elif isinstance(value, (list, dict)):
                        return str(value) if value else ''
                    elif isinstance(value, bool):
                        return value
                    else:
                        return value

                error_data = [
                    error.error_id,
                    error.error_code,
                    error.get_error_type_display(),
                    error.get_severity_display(),
                    error.title,
                    error.error_message,
                    error.description,
                    error.contract.contract_number if error.contract else '',
                    error.calculation_stage,
                    error.module_name,
                    error.function_name,
                    error.line_number,
                    safe_excel_value(error.affected_standards),
                    error.compliance_impact,
                    error.affects_compliance,
                    error.get_resolution_status_display(),
                    error.resolution_notes,
                    error.resolved_by.username if error.resolved_by else '',
                    error.resolved_at.strftime('%Y-%m-%d %H:%M:%S') if error.resolved_at else '',
                    error.first_occurred.strftime('%Y-%m-%d %H:%M:%S') if error.first_occurred else '',
                    error.last_occurred.strftime('%Y-%m-%d %H:%M:%S') if error.last_occurred else '',
                    error.occurrence_count
                ]

                for col_num, value in enumerate(error_data, 1):
                    ws_errors.cell(row=row_num, column=col_num, value=value)

        # Create HTTP response
        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response[
            'Content-Disposition'] = f'attachment; filename="valuation_results_{valuation_run.run_name}_{valuation_run.valuation_date}.xlsx"'

        wb.save(response)
        return response

    except ImportError:
        messages.error(request, "Excel export requires openpyxl package to be installed.")
        return redirect('valuations:valuation_runs_detail', pk=pk)
    except Exception as e:
        logger.error(f"Error exporting valuation results: {str(e)}", exc_info=True)
        messages.error(request, f"Error exporting results: {str(e)}")
        return redirect('valuations:valuation_runs_detail', pk=pk)


@require_http_methods(["POST"])
@login_required
def resolve_valuation_error(request, error_id):
    """Mark a valuation error as resolved"""
    try:
        error = get_object_or_404(ValuationError, id=error_id)

        # Parse request data
        data = json.loads(request.body)
        resolution_notes = data.get('resolution_notes', '')

        # Update error status
        # error. = True
        error.resolution_status = "RESOLVED"
        error.resolved_at = timezone.now()
        error.resolved_by = request.user
        error.resolution_notes = resolution_notes
        error.save()

        # Log the resolution
        logger.info(f"Error {error_id} resolved by {request.user.username}")

        return JsonResponse({
            'success': True,
            'message': 'Error marked as resolved successfully'
        })

    except ValuationError.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': 'Error not found'
        }, status=404)
    except json.JSONDecodeError:
        return JsonResponse({
            'success': False,
            'error': 'Invalid JSON data'
        }, status=400)
    except Exception as e:
        logger.error(f"Error resolving valuation error {error_id}: {str(e)}", exc_info=True)
        return JsonResponse({
            'success': False,
            'error': 'Internal server error'
        }, status=500)


@require_http_methods(["GET"])
@login_required
def get_error_details(request, error_id):
    """Get detailed information about a valuation error"""
    try:
        error = get_object_or_404(ValuationError, id=error_id)

        # Serialize error data
        error_data = {
            'id': str(error.id),
            'error_type': error.error_type,
            'severity': error.severity,
            'error_message': error.error_message,
            'contract_number': error.contract.contract_number if error.contract else '',
            'calculation_stage': error.calculation_stage,
            'error_details': error.error_details,
            'stack_trace': error.stack_trace,
            'affects_compliance': error.affects_compliance,
            'compliance_impact': error.compliance_impact,
            'compliance_standards_impacted': error.compliance_standards_impacted,
            'is_resolved': error.is_resolved,
            'resolved_at': error.resolved_at.isoformat() if error.resolved_at else None,
            'resolved_by': str(error.resolved_by) if error.resolved_by else None,
            'resolution_notes': error.resolution_notes,
            'first_occurred': error.first_occurred.isoformat() if error.first_occurred else None,
            'last_occurred': error.last_occurred.isoformat() if error.last_occurred else None,
            'occurrence_count': error.occurrence_count,
            'created_at': error.created_at.isoformat(),
            'module_name': error.module_name,
            'function_name': error.function_name,
            'line_number': error.line_number
        }

        return JsonResponse({
            'success': True,
            'error': error_data
        })

    except ValuationError.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': 'Error not found'
        }, status=404)
    except Exception as e:
        logger.error(f"Error getting error details for {error_id}: {str(e)}", exc_info=True)
        return JsonResponse({
            'success': False,
            'error': 'Internal server error'
        }, status=500)


@require_http_methods(["POST"])
@login_required
def bulk_resolve_errors(request):
    """Bulk resolve multiple valuation errors"""
    try:
        data = json.loads(request.body)
        error_ids = data.get('error_ids', [])
        resolution_notes = data.get('resolution_notes', 'Bulk resolved')

        if not error_ids:
            return JsonResponse({
                'success': False,
                'error': 'No error IDs provided'
            }, status=400)

        # Update errors in bulk
        updated_count = ValuationError.objects.filter(
            id__in=error_ids,
            is_resolved=False
        ).update(
            is_resolved=True,
            resolved_at=timezone.now(),
            resolved_by=request.user,
            resolution_notes=resolution_notes
        )

        # Log the bulk resolution
        logger.info(f"Bulk resolved {updated_count} errors by {request.user.username}")

        return JsonResponse({
            'success': True,
            'message': f'Successfully resolved {updated_count} errors',
            'resolved_count': updated_count
        })

    except json.JSONDecodeError:
        return JsonResponse({
            'success': False,
            'error': 'Invalid JSON data'
        }, status=400)
    except Exception as e:
        logger.error(f"Error in bulk resolve: {str(e)}", exc_info=True)
        return JsonResponse({
            'success': False,
            'error': 'Internal server error'
        }, status=500)


@require_http_methods(["GET"])
@login_required
def generate_valuation_run_pdf(request, pk):
    """Generate PDF report for a valuation run"""
    try:
        valuation_run = get_object_or_404(ValuationRun, pk=pk)

        # Check if user has permission to view this valuation run
        # Add any additional permission checks here if needed

        # For now, return a simple response indicating PDF generation
        # In a real implementation, you would use a library like ReportLab or WeasyPrint
        # to generate the actual PDF

        # Placeholder implementation - you can enhance this with actual PDF generation
        from django.template.loader import render_to_string
        from django.http import HttpResponse

        # Generate HTML content for PDF (you can create a dedicated PDF template)
        html_content = render_to_string('pages/core/valuations/valuation_run_pdf.html', {
            'valuation_run': valuation_run,
            'cohort_results': valuation_run.cohort_results.all(),
            'contract_results': valuation_run.contract_results.all()[:100],  # Limit for performance
            'errors': valuation_run.errors.all()[:50],  # Limit errors shown
            'generated_at': timezone.now(),
            'generated_by': request.user,
        })

        # For now, return HTML (you can replace this with actual PDF generation)
        response = HttpResponse(html_content, content_type='text/html')
        response[
            'Content-Disposition'] = f'inline; filename="valuation_run_{valuation_run.run_name}_{timezone.now().strftime("%Y%m%d_%H%M%S")}.html"'

        # Log the PDF generation
        logger.info(f"PDF report generated for valuation run {pk} by {request.user.username}")

        return response

    except ValuationRun.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': 'Valuation run not found'
        }, status=404)
    except Exception as e:
        logger.error(f"Error generating PDF for valuation run {pk}: {str(e)}", exc_info=True)
        return JsonResponse({
            'success': False,
            'error': 'Error generating PDF report'
        }, status=500)


class PAAConfigurationView(ValuationBaseView, TemplateView):
    template_name = "pages/core/valuations/paa-configuration.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from insurance_contracts.models import ProductType

        # Get or create PAA configuration
        paa_config, created = PAAConfiguration.objects.get_or_create(
            defaults={
                'default_coverage_period_months': 12,
                'auto_detect_from_contract_data': True,
                'maximum_paa_period_months': 24,
                'materiality_threshold': Decimal('1000000.00'),
                'lrc_amortization_pattern': 'TIME_PROPORTION',
                'acquisition_cost_treatment': 'DEFER_AMORTIZE',
                'onerous_test_frequency': 'QUARTERLY',
                'onerous_threshold_ratio': Decimal('1.0'),
                'lic_calculation_method': 'EXPECTED_LOSS_RATIO',
                'risk_adjustment_method': 'PERCENTAGE_OF_CLAIMS',
                'risk_adjustment_percentage': Decimal('5.00'),
                'apply_discounting': False,
                'discount_rate_curve': 'TREASURY',
                'auto_evaluate_paa_eligibility': True,
                'auto_run_onerous_test': True,
                'created_by': self.request.user,
                'updated_by': self.request.user
            }
        )

        # Initialize form with existing configuration
        form = PAAConfigurationForm(instance=paa_config)

        # Get all product types for dropdown
        product_types = ProductType.objects.filter(measurement_model='PAA')
        context.update({
            'paa_config': paa_config,
            'form': form,
            'product_types': product_types,
            'title': 'PAA Configuration'
        })

        return context

    def post(self, request, *args, **kwargs):
        """Handle form submission for PAA configuration updates"""

        # Get existing configuration
        paa_config, created = PAAConfiguration.objects.get_or_create(
            defaults={'created_by': request.user, 'updated_by': request.user}
        )

        # Initialize form with POST data
        form = PAAConfigurationForm(request.POST, instance=paa_config)

        if form.is_valid():
            # Save the form
            paa_config = form.save(commit=False)
            paa_config.updated_by = request.user
            paa_config.save()
            messages.success(request, 'PAA configuration updated successfully.')
            response = HttpResponse(status=204)
            response["HX-Redirect"] = reverse('valuations:paa_configurations')
            return response
        else:
            logger.debug(f"forms errors: {form.errors}", )
            context = {
                'paa_config': paa_config,
                'form': form,
            }
            return render(request, "pages/core/valuations/forms/paa-configuration-form.html", context)


class GMMParametersView(ValuationBaseView, TemplateView):
    template_name = "pages/core/valuation-engine/model-management/gmm-parameters.html"


class VFASettingsView(ValuationBaseView, TemplateView):
    template_name = "pages/core/valuation-engine/model-management/vfa-settings.html"


class GenerateJournalEntriesView(ValuationBaseView, View):
    """Class-based view to trigger journal entry generation from valuation results"""

    def post(self, request, pk):
        """Handle POST request to generate journal entries for a valuation run"""
        try:
            # Get the valuation run
            valuation_run = get_object_or_404(ValuationRun, pk=pk)

            # Check if valuation run is completed
            if valuation_run.status != 'COMPLETED':
                messages.error(request, "Journal entries can only be generated for completed valuation runs.")
                return redirect('valuations:valuation_runs_detail', pk=pk)

            # Check if journal entries already exist for this valuation run
            existing_entries = JournalEntry.objects.filter(
                description__icontains=f'Valuation Run {valuation_run.run_name}'
            ).exists()

            if existing_entries:
                messages.warning(request,
                                 f"Journal entries for valuation run '{valuation_run.run_name}' already exist.")
                return redirect('valuations:valuation_runs_detail', pk=pk)

            # Start background thread for journal entry generation
            thread = threading.Thread(
                target=generate_journal_entries_background,
                args=(valuation_run, request.tenant, request.user),
                daemon=True
            )
            thread.start()

            messages.success(request,
                             f"Journal entry generation for valuation run '{valuation_run.run_name}' has been started in the background.")

            # Redirect back to the valuation run detail page
            return redirect('valuations:valuation_runs_detail', pk=pk)

        except Exception as e:
            logger.error(f"Error starting journal entry generation for valuation run {pk}: {str(e)}", exc_info=True)
            messages.error(request, f"Error starting journal entry generation: {str(e)}")
            return redirect('valuations:valuation_runs_detail', pk=pk)

    def get(self, request, pk):
        """Handle GET request - redirect to valuation run detail"""
        return redirect('valuations:valuation_runs_detail', pk=pk)
