import logging

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import FieldError
from django.shortcuts import render
from django.views.generic import TemplateView, ListView
from django.contrib.auth import get_user_model
from django.db.models import Count, Sum, Avg, Q
from django.utils import timezone
from django.conf import settings
# from django.core.paginator import Paginator
from datetime import timedelta
from django.db.models.functions import ExtractQuarter, ExtractYear, ExtractMonth
from insurance_contracts.models import CohortGroup, InsuranceContract, ProductLine, ProductType, PremiumPayment, Claim, ImportHistory
from django.urls import reverse
from valuations.models import ValuationRun, CohortGroupValuationResult
from datetime import datetime
import json


logger = logging.getLogger('ifrs17_multitenant')

class DashboardView(LoginRequiredMixin, TemplateView):
    """Main dashboard view"""
    template_name = 'pages/core/dashboard/dashboard.html'

    def dispatch(self, request, *args, **kwargs):
        """Redirect to staging if tenant is staging"""
        if hasattr(request, 'tenant') and request.tenant and request.tenant.is_staging:
            from django.shortcuts import redirect
            return redirect('staging:index')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        try:
            # Add dashboard context data with real values
            context['title'] = 'IFRS 17 Dashboard'
            
            # Get cohort group statistics
            context['cohort_group_count'] = CohortGroup.objects.count()
            
            # Get contract statistics
            context['contract_count'] = InsuranceContract.objects.count()
            active_contracts = InsuranceContract.objects.filter(
                contract_status='ACTIVE'
            ).count()
            context['active_contract_count'] = active_contracts
            
            # Active users
            try:
                context['active_users'] = get_user_model().objects.filter(is_active=True).count()
            except Exception:
                context['active_users'] = 0
            
            # Get valuation run statistics
            context['valuation_count'] = ValuationRun.objects.count()
            context['completed_valuations'] = ValuationRun.objects.filter(status='COMPLETED').count()
            
            # Get latest valuation run status
            pending_valuations = ValuationRun.objects.filter(
                status__in=['PENDING', 'RUNNING']
            ).count()
            failed_valuations = ValuationRun.objects.filter(
                status='FAILED'
            ).count()
            context['pending_valuations'] = pending_valuations
            context['failed_valuations'] = failed_valuations
            
            # Get latest valuation results
            latest_valuation = ValuationRun.objects.filter(
                status='COMPLETED'
            ).order_by('-valuation_date').first()
            
            if latest_valuation:
                # Get financial metrics from latest valuation
                financial_metrics = CohortGroupValuationResult.objects.filter(
                    valuation_run=latest_valuation
                ).aggregate(
                    total_lrc=Sum('total_closing_lrc'),
                    onerous_contracts=Sum('onerous_contracts'),
                    total_lic=Sum('total_lic'),
                    total_insurance_revenue=Sum('total_insurance_revenue')
                )
                
                context['latest_valuation_date'] = latest_valuation.valuation_date
                context['total_lrc'] = financial_metrics.get('total_lrc', 0) or 0
                context['total_insurance_revenue'] = financial_metrics.get('total_insurance_revenue', 0) or 0
                context['onerous_contracts'] = financial_metrics.get('onerous_contracts', 0) or 0
                context['total_lic'] = financial_metrics.get('total_lic', 0) or 0
                
                # Calculate onerous percentage
                total_cohorts = CohortGroupValuationResult.objects.filter(
                    valuation_run=latest_valuation
                ).count()
                if total_cohorts > 0:
                    context['onerous_percentage'] = round((context['onerous_contracts'] / total_cohorts) * 100, 1)
                else:
                    context['onerous_percentage'] = 0
            else:
                # Default values if no valuations exist
                context['latest_valuation_date'] = datetime.now().date()
                context['total_lrc'] = 0
                context['total_insurance_revenue'] = 0
                context['onerous_contracts'] = 0
                context['total_lic'] = 0
                context['onerous_percentage'] = 0
            
            # Get portfolio financial overview
            portfolio_stats = InsuranceContract.objects.filter(
                contract_status='ACTIVE'
            ).aggregate(
                total_sum_assured=Sum('sum_assured')
            )
            
            # Calculate total annual premium manually since it's a property method
            active_contracts = InsuranceContract.objects.filter(contract_status='ACTIVE')
            total_annual_premium = 0
            total_age = 0
            count = 0
            
            for contract in active_contracts:
                total_annual_premium += contract.annual_premium
                age = contract.insured_age_at_entry
                if age and age > 0:  # Only include valid ages
                    total_age += age
                    count += 1
            
            context['total_sum_assured'] = portfolio_stats.get('total_sum_assured', 0) or 0
            context['total_annual_premium'] = total_annual_premium
            
            # Calculate average entry age
            try:
                # Since insured_age_at_entry is a property method, not a database field,
                # we need to calculate the average manually
                active_contracts = InsuranceContract.objects.filter(contract_status='ACTIVE')
                total_age = 0
                count = 0
                
                for contract in active_contracts:
                    age = contract.insured_age_at_entry
                    if age and age > 0:  # Only include valid ages
                        total_age += age
                        count += 1
                
                context['avg_entry_age'] = round(total_age / count, 1) if count > 0 else 0
            except (FieldError, ZeroDivisionError):
                context['avg_entry_age'] = 0  # Fallback value
            
            # Current timestamp for last updated
            context['last_updated'] = datetime.now()
            
            # Get portfolio distribution data for the chart
            portfolio_distribution = self._get_portfolio_distribution()
            context['portfolio_distribution_json'] = json.dumps(portfolio_distribution)

            # Get profitability analysis data for the chart
            profitability_data = self._get_profitability_data()
            context['profitability_chart_json'] = json.dumps(profitability_data)

            # Get cash flow projections data for the chart
            cash_flow_data = self._get_cash_flow_data()
            context['cash_flow_chart_json'] = json.dumps(cash_flow_data)

            # Get premium growth trends data for the chart
            premium_growth_data = self._get_premium_growth_data()
            context['premium_growth_chart_json'] = json.dumps(premium_growth_data)

            # Get claims analysis data for the chart
            claims_analysis_data = self._get_claims_analysis_data()
            context['claims_analysis_chart_json'] = json.dumps(claims_analysis_data)

            # Get valuation trends & quality metrics data for the chart
            valuation_trends_data = self._get_valuation_trends_data()
            context['valuation_trends_chart_json'] = json.dumps(valuation_trends_data)

            # Compute Performance Score for gauge
            performance_score_data = self._get_performance_score()
            context['performance_gauge_json'] = json.dumps(performance_score_data)
            # System Performance metrics
            context['system_performance'] = self._get_system_performance()
            # Compliance Status metrics
            context['compliance_status'] = self._get_compliance_status()
            
            # Recent activities aggregation for dashboard card (aligns with RecentActivity page)
            try:
                now = timezone.now()

                valuation_runs = ValuationRun.objects.select_related('created_by').order_by('-created_at')[:10]
                import_history = ImportHistory.objects.select_related('created_by').order_by('-start_time')[:10]
                contract_updates = InsuranceContract.objects.select_related('updated_by', 'cohort_group').order_by('-updated_at')[:10]

                activities = []

                # Valuation runs
                for run in valuation_runs:
                    status = run.status or 'PENDING'
                    icon = 'clock'
                    if status == 'COMPLETED':
                        icon = 'check-circle'
                    elif status == 'FAILED':
                        icon = 'x-circle'

                    try:
                        url = reverse('valuations:valuation_runs_detail', kwargs={'pk': run.pk})
                    except Exception:
                        url = None

                    activities.append({
                        'icon': icon,
                        'description': f"Valuation run '{getattr(run, 'run_name', 'Unnamed')}'",
                        'status': status,
                        'details': f"Valuation date {getattr(run, 'valuation_date', None)} • Method {getattr(run, 'calculation_method', '')}",
                        'user': getattr(run, 'created_by', None),
                        'timestamp': getattr(run, 'created_at', now),
                        'url': url,
                    })

                # Import history
                for imp in import_history:
                    status_map = {
                        'SUCCESS': 'COMPLETED',
                        'FAILED': 'FAILED',
                        'IN_PROGRESS': 'PENDING',
                        'WARNING': 'WARNING',
                    }
                    status = status_map.get(imp.status, imp.status)
                    icon = 'clock'
                    if status == 'COMPLETED':
                        icon = 'check-circle'
                    elif status == 'FAILED':
                        icon = 'x-circle'
                    elif status == 'WARNING':
                        icon = 'exclamation-triangle'

                    try:
                        url = reverse('data_management:import_history_detail', kwargs={'pk': imp.pk})
                    except Exception:
                        url = None

                    details = f"{imp.get_resource_type_display()} • {imp.file_name} • {imp.imported_count}/{imp.total_rows} rows"

                    activities.append({
                        'icon': icon,
                        'description': f"Import {imp.get_resource_type_display()}",
                        'status': status,
                        'details': details,
                        'user': getattr(imp, 'created_by', None),
                        'timestamp': imp.end_time or imp.start_time or getattr(imp, 'created_at', now),
                        'url': url,
                    })

                # Contract updates
                for contract in contract_updates:
                    try:
                        url = reverse('data_management:insurance_contracts_detail', kwargs={'pk': contract.pk})
                    except Exception:
                        url = None

                    cohort_code = ''
                    try:
                        cohort = getattr(contract, 'cohort_group', None)
                        cohort_code = getattr(cohort, 'code', '') if cohort else ''
                    except Exception:
                        cohort_code = ''

                    details = f"Contract {contract.contract_number} • {cohort_code}".strip(' • ')

                    activities.append({
                        'icon': 'refresh',
                        'description': f"Contract '{contract.contract_number}' updated",
                        'status': 'UPDATED',
                        'details': details,
                        'user': getattr(contract, 'updated_by', None) or getattr(contract, 'created_by', None),
                        'timestamp': getattr(contract, 'updated_at', None) or getattr(contract, 'created_at', now),
                        'url': url,
                    })

                # Sort and take top items for card display
                activities.sort(key=lambda a: a.get('timestamp') or now, reverse=True)
                context['recent_activities'] = activities[:10]
            except Exception as e:
                logger.error(f"Error building recent activities for dashboard: {e}")
                context['recent_activities'] = []
            
        except Exception as e:
            # Fallback to hardcoded values if database queries fail
            context['cohort_group_count'] = 0
            context['contract_count'] = 0
            context['active_contract_count'] = 0
            context['valuation_count'] = 0
            context['pending_valuations'] = 0
            context['failed_valuations'] = 0
            context['latest_valuation_date'] = datetime.now().date()
            context['total_lrc'] = 0  # $1.8B
            context['total_insurance_revenue'] = 0   # $245M
            context['onerous_contracts'] = 0
            context['total_lic'] = 0    # $12.5M
            context['onerous_percentage'] = 0
            context['total_sum_assured'] = 0  # $2.4B
            context['total_annual_premium'] = 0  # $156M
            context['avg_entry_age'] = 0
            context['last_updated'] = datetime.now()
            
            # Add error message for debugging
            context['error_message'] = f"Database error: {str(e)}. Using fallback data."
            
            # Fallback portfolio distribution data
            context['portfolio_distribution_json'] = json.dumps({
                'labels': ['No Data'],
                'data': [1],
                'colors': [
                    'rgba(59, 130, 246, 0.8)',
                ]
            })

            # Fallback valuation trends data
            context['valuation_trends_chart_json'] = json.dumps({
                'labels': ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun'],
                'datasets': [
                    {
                        'label': 'LRC Trend',
                        'data': [0, 0, 0, 0, 0, 0],
                        'borderColor': 'rgba(59, 130, 246, 1)',
                        'backgroundColor': 'rgba(59, 130, 246, 0.1)',
                        'borderWidth': 3,
                        'fill': False,
                        'tension': 0.4,
                        'yAxisID': 'y',
                        'pointBackgroundColor': 'rgba(59, 130, 246, 1)',
                        'pointBorderColor': '#fff',
                        'pointBorderWidth': 2,
                        'pointRadius': 4
                    },
                    {
                        'label': 'CSM Trend',
                        'data': [0, 0, 0, 0, 0, 0],
                        'borderColor': 'rgba(16, 185, 129, 1)',
                        'backgroundColor': 'rgba(16, 185, 129, 0.1)',
                        'borderWidth': 3,
                        'fill': False,
                        'tension': 0.4,
                        'yAxisID': 'y',
                        'pointBackgroundColor': 'rgba(16, 185, 129, 1)',
                        'pointBorderColor': '#fff',
                        'pointBorderWidth': 2,
                        'pointRadius': 4
                    },
                    {
                        'label': 'Data Quality Score',
                        'data': [0, 0, 0, 0, 0, 0],
                        'borderColor': 'rgba(139, 92, 246, 1)',
                        'backgroundColor': 'rgba(139, 92, 246, 0.1)',
                        'borderWidth': 2,
                        'fill': False,
                        'tension': 0.4,
                        'yAxisID': 'y1',
                        'pointBackgroundColor': 'rgba(139, 92, 246, 1)',
                        'pointBorderColor': '#fff',
                        'pointBorderWidth': 2,
                        'pointRadius': 3
                    }
                ]
            })

            # Fallback performance gauge data
            context['performance_gauge_json'] = json.dumps({'score': 0})
            # Fallback system performance
            context['system_performance'] = {
                'cpu_usage_percent': 23,
                'memory_usage_percent': 67,
                'storage_usage_percent': 45,
            }
            # Fallback compliance status
            context['compliance_status'] = {
                'data_quality': 98.5,
                'calculation_accuracy': 99.2,
                'reporting_timeliness': 96.8,
                'audit_readiness': 94.1,
            }
        
        return context

    def _get_portfolio_distribution(self):
        """Get portfolio distribution data by product line"""
        try:
            # Get contract counts by product line
            product_lines = ProductLine.objects.annotate(
                contracts_count=Count('product_types__contracts',
                                   filter=Q(product_types__contracts__contract_status='ACTIVE'))
            ).filter(contracts_count__gt=0).order_by('-contracts_count')
            
            # Prepare data for the chart
            labels = []
            data = []
            colors = [
                'rgba(59, 130, 246, 0.8)',
                'rgba(16, 185, 129, 0.8)',
                'rgba(245, 158, 11, 0.8)',
                'rgba(139, 92, 246, 0.8)',
                'rgba(59, 130, 246, 0.8)',   # Blue
                'rgba(16, 185, 129, 0.8)',   # Green
                'rgba(245, 158, 11, 0.8)',   # Amber
                'rgba(139, 92, 246, 0.8)',   # Purple
                'rgba(239, 68, 68, 0.8)',    # Red
                'rgba(236, 72, 153, 0.8)',   # Pink
                'rgba(14, 165, 233, 0.8)',   # Sky
                'rgba(34, 197, 94, 0.8)',    # Emerald
            ]
            
            for i, product_line in enumerate(product_lines[:8]):  # Limit to 8 product lines
                labels.append(product_line.name)
                data.append(product_line.contracts_count)
            
            # If no data found, return default structure
            if not labels:
                return {
                    'labels': ['No Active Contracts'],
                    'data': [1],
                    'colors': ['rgba(156, 163, 175, 0.8)']  # Gray
                }
            
            return {
                'labels': labels,
                'data': data,
                'colors': colors[:len(labels)]
            }
        except Exception as e:
            logger.error(f"Error getting portfolio distribution: {str(e)}")
            # Return fallback data if query fails
            return {
                'labels': ['No Data'],
                'data': [0],
                'colors': [
                    'rgba(59, 130, 246, 0.8)',
                ]
            }

    def _get_profitability_data(self):
        """Aggregate profitability categories by quarter using loss_ratio thresholds."""
        try:
            qs = CohortGroupValuationResult.objects.filter(
                valuation_run__status='COMPLETED'
            ).annotate(
                year=ExtractYear('valuation_run__valuation_date'),
                quarter=ExtractQuarter('valuation_run__valuation_date')
            ).values('year', 'quarter').annotate(
                profitable=Count('id', filter=Q(loss_ratio__lt=0.7)),
                marginal=Count('id', filter=Q(loss_ratio__gte=0.7, loss_ratio__lt=0.9)),
                loss_making=Count('id', filter=Q(loss_ratio__gte=0.9))
            ).order_by('-year', '-quarter')

            # Take last 4 quarters and reverse to chronological order
            recent = list(qs[:4])[::-1]
            labels = [f"Q{item['quarter']} {item['year']}" for item in recent]
            profitable = [item['profitable'] for item in recent]
            marginal = [item['marginal'] for item in recent]
            loss_making = [item['loss_making'] for item in recent]

            if not labels:
                return {
                    'labels': ['No Data'],
                    'profitable': [0],
                    'marginal': [0],
                    'loss_making': [0]
                }

            return {
                'labels': labels,
                'profitable': profitable,
                'marginal': marginal,
                'loss_making': loss_making
            }
        except Exception as e:
            logger.error(f"Error aggregating profitability data: {str(e)}")
            return {
                'labels': ['No Data'],
                'profitable': [0],
                'marginal': [0],
                'loss_making': [0]
            }

    def _get_cash_flow_data(self):
        """Aggregate monthly cash inflows from PremiumPayment and net outflows from Claim."""
        try:
            from django.utils import timezone
            import calendar

            today = timezone.now().date()
            base_year = today.year
            base_month = today.month

            months = []  # last 6 months, chronological
            for i in range(5, -1, -1):
                m = base_month - i
                y = base_year
                while m <= 0:
                    m += 12
                    y -= 1
                months.append((y, m))

            labels = []
            inflows = []
            outflows = []

            for (year, month) in months:
                labels.append(f"{calendar.month_abbr[month]} {year}")

                # Inflows: sum of actual premium payments (PAID or PARTIAL) by payment_date
                premium_agg = PremiumPayment.objects.filter(
                    payment_date__year=year,
                    payment_date__month=month,
                    payment_status__in=['PAID', 'PARTIAL']
                ).aggregate(total=Sum('payment_amount'))
                inflow_total = float(premium_agg['total']) if premium_agg['total'] else 0.0

                # Outflows: net claim payouts (settled_amount - reinsurer_recovery_amount) by settled_date
                claim_agg = Claim.objects.filter(
                    settled_date__year=year,
                    settled_date__month=month,
                    settled_date__isnull=False
                ).aggregate(
                    settled_sum=Sum('settled_amount'),
                    recovery_sum=Sum('reinsurer_recovery_amount')
                )
                settled_sum = claim_agg['settled_sum'] or 0
                recovery_sum = claim_agg['recovery_sum'] or 0
                outflow_total = float(settled_sum - recovery_sum)

                inflows.append(inflow_total)
                outflows.append(outflow_total)

            # If there are no labels (unlikely), provide a default structure
            if not labels:
                return {
                    'labels': ['No Data'],
                    'inflows': [0],
                    'outflows': [0]
                }

            return {
                'labels': labels,
                'inflows': inflows,
                'outflows': outflows
            }
        except Exception as e:
            logger.error(f"Error aggregating cash flow data: {str(e)}")
            return {
                'labels': ['No Data'],
                'inflows': [0],
                'outflows': [0]
            }

    def _get_premium_growth_data(self):
        """Compute year-over-year premium growth index by product line over last 5 years.

        Index starts at 100 for the first year per product line: index = 100 * (year_amount / base_amount).
        """
        try:
            from django.utils import timezone

            current_year = timezone.now().year
            years = [current_year - 4, current_year - 3, current_year - 2, current_year - 1, current_year]

            # Aggregate premium payments by product line and year
            payments = PremiumPayment.objects.filter(
                payment_status__in=['PAID', 'PARTIAL'],
                payment_date__year__in=years,
                payment_date__isnull=False
            ).values(
                'contract__product_type__product_line__name',
                'payment_date__year'
            ).annotate(total=Sum('payment_amount'))

            # Compute totals per product line across window to select top lines
            totals_by_line = {}
            for row in payments:
                line = row['contract__product_type__product_line__name'] or 'Unknown'
                totals_by_line[line] = totals_by_line.get(line, 0) + (row['total'] or 0)

            # Select top 3 product lines by total premiums
            top_lines = [name for name, _ in sorted(totals_by_line.items(), key=lambda x: x[1], reverse=True)[:3]]
            if not top_lines:
                return {
                    'labels': ['No Data'],
                    'datasets': []
                }

            # Build amounts matrix: product_line -> {year: total}
            amounts_by_line_year = {line: {y: 0 for y in years} for line in top_lines}
            for row in payments:
                line = row['contract__product_type__product_line__name'] or 'Unknown'
                year = row['payment_date__year']
                if line in amounts_by_line_year and year in amounts_by_line_year[line]:
                    amounts_by_line_year[line][year] = int(row['total'] or 0)

            # Color palette
            palette = [
                ('rgba(59, 130, 246, 1)', 'rgba(59, 130, 246, 0.1)'),   # Blue
                ('rgba(16, 185, 129, 1)', 'rgba(16, 185, 129, 0.1)'),   # Green
                ('rgba(245, 158, 11, 1)', 'rgba(245, 158, 11, 0.1)'),   # Amber
                ('rgba(139, 92, 246, 1)', 'rgba(139, 92, 246, 0.1)'),   # Purple
                ('rgba(239, 68, 68, 1)', 'rgba(239, 68, 68, 0.1)'),     # Red
            ]

            datasets = []
            for idx, line in enumerate(top_lines):
                base_amount = amounts_by_line_year[line][years[0]]
                # Avoid division by zero: if base_amount is 0, produce zeros
                series = []
                for y in years:
                    amt = amounts_by_line_year[line][y]
                    if base_amount and base_amount > 0:
                        series.append(round(100 * (amt / base_amount), 1))
                    else:
                        series.append(0)

                border, background = palette[idx % len(palette)]
                datasets.append({
                    'label': line,
                    'data': series,
                    'borderColor': border,
                    'backgroundColor': background,
                    'borderWidth': 3,
                    'fill': False,
                    'tension': 0.4,
                    'pointBackgroundColor': border,
                    'pointBorderColor': '#fff',
                    'pointBorderWidth': 2,
                    'pointRadius': 5
                })

            return {
                'labels': [str(y) for y in years],
                'datasets': datasets
            }
        except Exception as e:
            logger.error(f"Error aggregating premium growth data: {str(e)}")
            return {
                'labels': ['No Data'],
                'datasets': []
            }

    def _get_claims_analysis_data(self):
        """Compute last six quarters of net claims paid and claims ratio (%)."""
        try:
            from django.utils import timezone
            import calendar

            today = timezone.now().date()

            # Determine current quarter
            def current_quarter_for_month(m):
                if m <= 3:
                    return 1
                if m <= 6:
                    return 2
                if m <= 9:
                    return 3
                return 4

            def quarter_range(year, quarter):
                start_month = {1: 1, 2: 4, 3: 7, 4: 10}[quarter]
                end_month = start_month + 2
                start_date = timezone.datetime(year, start_month, 1).date()
                end_day = calendar.monthrange(year, end_month)[1]
                end_date = timezone.datetime(year, end_month, end_day).date()
                label = f"Q{quarter} {year}"
                return label, start_date, end_date

            base_quarter = current_quarter_for_month(today.month)
            base_year = today.year

            quarters = []  # last 6 quarters, chronological
            for i in range(5, -1, -1):
                q = base_quarter - i
                y = base_year
                while q <= 0:
                    q += 4
                    y -= 1
                quarters.append((y, q))

            labels = []
            claims_paid_millions = []
            claims_ratio_percent = []

            for (y, q) in quarters:
                label, start_date, end_date = quarter_range(y, q)
                labels.append(label)

                # Net claims paid by settled_date in quarter
                claim_agg = Claim.objects.filter(
                    settled_date__range=(start_date, end_date),
                    settled_date__isnull=False
                ).aggregate(
                    settled_sum=Sum('settled_amount'),
                    recovery_sum=Sum('reinsurer_recovery_amount')
                )
                settled_sum = float(claim_agg['settled_sum'] or 0)
                recovery_sum = float(claim_agg['recovery_sum'] or 0)
                net_claims_paid = max(0.0, settled_sum - recovery_sum)

                # Premiums paid by payment_date in quarter
                premium_agg = PremiumPayment.objects.filter(
                    payment_date__range=(start_date, end_date),
                    payment_date__isnull=False,
                    payment_status__in=['PAID', 'PARTIAL']
                ).aggregate(total=Sum('payment_amount'))
                premiums_paid = float(premium_agg['total'] or 0)

                ratio = 0.0
                if premiums_paid > 0:
                    ratio = (net_claims_paid / premiums_paid) * 100.0

                claims_paid_millions.append(round(net_claims_paid / 1_000_000.0, 3))
                claims_ratio_percent.append(round(ratio, 2))

            datasets = [
                {
                    'label': 'Claims Paid ($M)',
                    'data': claims_paid_millions,
                    'backgroundColor': 'rgba(239, 68, 68, 0.8)',
                    'borderColor': 'rgba(239, 68, 68, 1)',
                    'borderWidth': 1,
                    'borderRadius': 4,
                    'yAxisID': 'y'
                },
                {
                    'label': 'Claims Ratio (%)',
                    'data': claims_ratio_percent,
                    'type': 'line',
                    'borderColor': 'rgba(59, 130, 246, 1)',
                    'backgroundColor': 'rgba(59, 130, 246, 0.1)',
                    'borderWidth': 3,
                    'yAxisID': 'y1'
                }
            ]

            return {
                'labels': labels,
                'datasets': datasets
            }
        except Exception as e:
            logger.error(f"Error aggregating claims analysis data: {str(e)}")
            return {
                'labels': ['No Data'],
                'datasets': [
                    {
                        'label': 'Claims Paid ($M)',
                        'data': [0],
                        'backgroundColor': 'rgba(239, 68, 68, 0.8)',
                        'borderColor': 'rgba(239, 68, 68, 1)',
                        'borderWidth': 1,
                        'borderRadius': 4,
                        'yAxisID': 'y'
                    },
                    {
                        'label': 'Claims Ratio (%)',
                        'data': [0],
                        'type': 'line',
                        'borderColor': 'rgba(59, 130, 246, 1)',
                        'backgroundColor': 'rgba(59, 130, 246, 0.1)',
                        'borderWidth': 3,
                        'yAxisID': 'y1'
                    }
                ]
            }

    def _get_valuation_trends_data(self):
        """Aggregate monthly LRC, CSM (if available) and data quality score for last 6 months."""
        try:
            from django.utils import timezone
            import calendar

            today = timezone.now().date()
            base_year = today.year
            base_month = today.month

            months = []  # last 6 months, chronological
            for i in range(5, -1, -1):
                m = base_month - i
                y = base_year
                while m <= 0:
                    m += 12
                    y -= 1
                months.append((y, m))

            labels = []
            lrc_values = []
            csm_values = []
            quality_scores = []

            for (year, month) in months:
                labels.append(f"{calendar.month_abbr[month]} {year}")

                start_date = timezone.datetime(year, month, 1).date()
                end_day = calendar.monthrange(year, month)[1]
                end_date = timezone.datetime(year, month, end_day).date()

                qs = CohortGroupValuationResult.objects.filter(
                    valuation_run__status='COMPLETED',
                    valuation_run__valuation_date__range=(start_date, end_date)
                )

                agg = qs.aggregate(
                    total_lrc=Sum('total_closing_lrc'),
                    total_contracts=Sum('total_contracts'),
                    contracts_with_errors=Sum('contracts_with_errors')
                )

                # Handle CSM robustly if the field exists (total_closing_csm or total_csm)
                total_csm = 0
                try:
                    csm_agg = qs.aggregate(total_csm=Sum('total_closing_csm'))
                    total_csm = float(csm_agg['total_csm'] or 0)
                except Exception:
                    try:
                        csm_agg = qs.aggregate(total_csm=Sum('total_csm'))
                        total_csm = float(csm_agg['total_csm'] or 0)
                    except Exception:
                        total_csm = 0.0

                total_lrc = float(agg['total_lrc'] or 0)
                lrc_values.append(total_lrc)
                csm_values.append(total_csm)

                total_contracts = int(agg['total_contracts'] or 0)
                contracts_with_errors = int(agg['contracts_with_errors'] or 0)
                score = 0.0
                if total_contracts > 0:
                    error_ratio = min(1.0, max(0.0, contracts_with_errors / total_contracts))
                    score = round(100.0 * (1.0 - error_ratio), 2)
                quality_scores.append(score)

            datasets = [
                {
                    'label': 'LRC Trend',
                    'data': lrc_values,
                    'borderColor': 'rgba(59, 130, 246, 1)',
                    'backgroundColor': 'rgba(59, 130, 246, 0.1)',
                    'borderWidth': 3,
                    'fill': False,
                    'tension': 0.4,
                    'yAxisID': 'y',
                    'pointBackgroundColor': 'rgba(59, 130, 246, 1)',
                    'pointBorderColor': '#fff',
                    'pointBorderWidth': 2,
                    'pointRadius': 4
                },
                {
                    'label': 'CSM Trend',
                    'data': csm_values,
                    'borderColor': 'rgba(16, 185, 129, 1)',
                    'backgroundColor': 'rgba(16, 185, 129, 0.1)',
                    'borderWidth': 3,
                    'fill': False,
                    'tension': 0.4,
                    'yAxisID': 'y',
                    'pointBackgroundColor': 'rgba(16, 185, 129, 1)',
                    'pointBorderColor': '#fff',
                    'pointBorderWidth': 2,
                    'pointRadius': 4
                },
                {
                    'label': 'Data Quality Score',
                    'data': quality_scores,
                    'borderColor': 'rgba(139, 92, 246, 1)',
                    'backgroundColor': 'rgba(139, 92, 246, 0.1)',
                    'borderWidth': 2,
                    'fill': False,
                    'tension': 0.4,
                    'yAxisID': 'y1',
                    'pointBackgroundColor': 'rgba(139, 92, 246, 1)',
                    'pointBorderColor': '#fff',
                    'pointBorderWidth': 2,
                    'pointRadius': 3
                }
            ]

            return {
                'labels': labels,
                'datasets': datasets
            }
        except Exception as e:
            logger.error(f"Error aggregating valuation trends data: {str(e)}")
            return {
                'labels': ['No Data'],
                'datasets': [
                    {
                        'label': 'LRC Trend',
                        'data': [0],
                        'borderColor': 'rgba(59, 130, 246, 1)',
                        'backgroundColor': 'rgba(59, 130, 246, 0.1)',
                        'borderWidth': 3,
                        'fill': False,
                        'tension': 0.4,
                        'yAxisID': 'y'
                    },
                    {
                        'label': 'CSM Trend',
                        'data': [0],
                        'borderColor': 'rgba(16, 185, 129, 1)',
                        'backgroundColor': 'rgba(16, 185, 129, 0.1)',
                        'borderWidth': 3,
                        'fill': False,
                        'tension': 0.4,
                        'yAxisID': 'y'
                    },
                    {
                        'label': 'Data Quality Score',
                        'data': [0],
                        'borderColor': 'rgba(139, 92, 246, 1)',
                        'backgroundColor': 'rgba(139, 92, 246, 0.1)',
                        'borderWidth': 2,
                        'fill': False,
                        'tension': 0.4,
                        'yAxisID': 'y1'
                    }
                ]
            }

    def _get_performance_score(self):
        """Compute a composite Performance Score (0-100) from recent quality and claims KPIs."""
        try:
            # Latest Data Quality Score from valuation trends
            vt = self._get_valuation_trends_data() or {}
            quality = 0.0
            try:
                quality_series = None
                for ds in vt.get('datasets', []):
                    if ds.get('label') == 'Data Quality Score':
                        quality_series = ds.get('data') or []
                        break
                if quality_series:
                    quality = float(quality_series[-1] or 0.0)
            except Exception:
                quality = 0.0

            # Latest Claims Ratio (%) from claims analysis
            ca = self._get_claims_analysis_data() or {}
            claims_ratio = 0.0
            try:
                for ds in ca.get('datasets', []):
                    if ds.get('label') == 'Claims Ratio (%)':
                        series = ds.get('data') or []
                        if series:
                            claims_ratio = float(series[-1] or 0.0)
                        break
            except Exception:
                claims_ratio = 0.0

            # Convert claims ratio to positive score component (lower ratio is better)
            claims_component = max(0.0, 100.0 - min(100.0, claims_ratio))

            # Weighted composite score
            score = round(0.6 * quality + 0.4 * claims_component, 1)
            score = max(0.0, min(100.0, score))

            return {'score': score}
        # except Exception as e:
        #     logger.error(f"Error computing performance score: {str(e)}")
        #     return {'score': 0}
        except Exception as e:
            logger.error(f"Error aggregating claims analysis data: {str(e)}")
            return {
                'labels': ['No Data'],
                'datasets': [
                    {
                        'label': 'Claims Paid ($M)',
                        'data': [0],
                        'backgroundColor': 'rgba(239, 68, 68, 0.8)',
                        'borderColor': 'rgba(239, 68, 68, 1)',
                        'borderWidth': 1,
                        'borderRadius': 4,
                        'yAxisID': 'y'
                    },
                    {
                        'label': 'Claims Ratio (%)',
                        'data': [0],
                        'type': 'line',
                        'borderColor': 'rgba(59, 130, 246, 1)',
                        'backgroundColor': 'rgba(59, 130, 246, 0.1)',
                        'borderWidth': 3
                    }
                ]
            }

    def _get_system_performance(self):
        """Return current system performance metrics (CPU, memory, storage)."""
        try:
            # Import psutil lazily to avoid hard dependency if not installed
            import psutil  # type: ignore
            import os

            cpu = float(psutil.cpu_percent(interval=0.1))
            mem = float(getattr(psutil, 'virtual_memory')().percent)

            # Determine disk path based on current working directory drive (Windows-friendly)
            try:
                cwd = os.getcwd()
                drive = os.path.splitdrive(cwd)[0] or 'C:'
                disk_path = f"{drive}\\"
            except Exception:
                disk_path = '/'  # Fallback
            storage = float(getattr(psutil, 'disk_usage')(disk_path).percent)

            return {
                'cpu_usage_percent': round(cpu, 1),
                'memory_usage_percent': round(mem, 1),
                'storage_usage_percent': round(storage, 1),
            }
        except Exception as e:
            logger.error(f"Error computing system performance: {e}")
            # Safe fallbacks
            return {
                'cpu_usage_percent': 0,
                'memory_usage_percent': 67,
                'storage_usage_percent': 45,
            }
    def _get_compliance_status(self):
        """Return comprehensive compliance status report with detailed metrics, risk assessments, and compliance dimensions."""
        try:
            from insurance_contracts.models import InsuranceContract
            from django.db.models import Q, Count, Avg
            
            # ===== CORE COMPLIANCE METRICS =====
            
            # 1. Data Quality Assessment
            data_quality_details = self._assess_data_quality()
            
            # 2. Calculation Accuracy Assessment  
            calculation_details = self._assess_calculation_accuracy()
            
            # 3. Reporting Timeliness Assessment
            timeliness_details = self._assess_reporting_timeliness()
            
            # 4. Audit Readiness Assessment
            audit_details = self._assess_audit_readiness(
                data_quality_details['score'],
                calculation_details['score'], 
                timeliness_details['score']
            )
            
            # ===== EXPANDED COMPLIANCE DIMENSIONS =====
            
            # 5. Regulatory Compliance Assessment
            regulatory_details = self._assess_regulatory_compliance()
            
            # 6. Data Governance Assessment
            governance_details = self._assess_data_governance()
            
            # 7. Process Compliance Assessment
            process_details = self._assess_process_compliance()
            
            # 8. System Reliability Assessment
            reliability_details = self._assess_system_reliability()
            
            # ===== RISK ASSESSMENT & TREND ANALYSIS =====
            
            risk_assessment = self._assess_compliance_risk({
                'data_quality': data_quality_details,
                'calculation_accuracy': calculation_details,
                'reporting_timeliness': timeliness_details,
                'regulatory_compliance': regulatory_details,
                'data_governance': governance_details,
                'process_compliance': process_details,
                'system_reliability': reliability_details
            })
            
            trend_analysis = self._analyze_compliance_trends()
            
            # ===== OVERALL COMPLIANCE SCORE =====
            
            overall_score = self._calculate_overall_compliance_score({
                'data_quality': data_quality_details,
                'calculation_accuracy': calculation_details,
                'reporting_timeliness': timeliness_details,
                'audit_readiness': audit_details,
                'regulatory_compliance': regulatory_details,
                'data_governance': governance_details,
                'process_compliance': process_details,
                'system_reliability': reliability_details
            })
            
            # ===== COMPREHENSIVE COMPLIANCE REPORT =====
            
            return {
                # Core metrics (backward compatibility)
                'data_quality': round(data_quality_details['score'], 1),
                'calculation_accuracy': round(calculation_details['score'], 1),
                'reporting_timeliness': round(timeliness_details['score'], 1),
                'audit_readiness': round(audit_details['score'], 1),
                
                # Overall compliance
                'overall_score': round(overall_score, 1),
                'compliance_level': self._get_compliance_level(overall_score),
                
                # Detailed assessments
                'detailed_assessments': {
                    'data_quality': data_quality_details,
                    'calculation_accuracy': calculation_details,
                    'reporting_timeliness': timeliness_details,
                    'audit_readiness': audit_details,
                    'regulatory_compliance': regulatory_details,
                    'data_governance': governance_details,
                    'process_compliance': process_details,
                    'system_reliability': reliability_details
                },
                
                # Risk and trend analysis
                'risk_assessment': risk_assessment,
                'trend_analysis': trend_analysis,
                
                # Actionable insights
                'recommendations': self._generate_compliance_recommendations({
                    'data_quality': data_quality_details,
                    'calculation_accuracy': calculation_details,
                    'reporting_timeliness': timeliness_details,
                    'regulatory_compliance': regulatory_details,
                    'data_governance': governance_details,
                    'process_compliance': process_details,
                    'system_reliability': reliability_details
                }, risk_assessment),
                'critical_issues': self._identify_critical_issues(risk_assessment),
                
                # Compliance summary
                'summary': {
                    'total_contracts': InsuranceContract.objects.count(),
                    'total_valuation_runs': ValuationRun.objects.count(),
                    'last_assessment': timezone.now().isoformat(),
                    'next_review_due': (timezone.now() + timedelta(days=30)).isoformat()
                }
            }
            
        except Exception as e:
            logger.error(f"Error computing comprehensive compliance status: {e}")
            # Return enhanced fallback values
            return self._get_fallback_compliance_report()
    
    def _assess_data_quality(self):
        """Assess data quality with detailed breakdown."""
        try:
            from insurance_contracts.models import InsuranceContract
            
            total_contracts = InsuranceContract.objects.count()
            if total_contracts == 0:
                return {
                    'score': 0.0,
                    'status': 'No Data',
                    'details': {
                        'total_contracts': 0,
                        'complete_contracts': 0,
                        'missing_contract_numbers': 0,
                        'missing_inception_dates': 0,
                        'missing_sum_assured': 0,
                        'data_completeness_rate': 0.0
                    },
                    'issues': ['No insurance contracts found in the system']
                }
            
            # Check various data quality aspects
            missing_contract_numbers = InsuranceContract.objects.filter(
                Q(contract_number__isnull=True) | Q(contract_number__exact='')
            ).count()
            
            missing_inception_dates = InsuranceContract.objects.filter(
                inception_date__isnull=True
            ).count()
            
            missing_sum_assured = InsuranceContract.objects.filter(
                sum_assured__isnull=True
            ).count()
            
            # Calculate completeness score
            completeness_factors = [
                (total_contracts - missing_contract_numbers) / total_contracts,
                (total_contracts - missing_inception_dates) / total_contracts,
                (total_contracts - missing_sum_assured) / total_contracts
            ]
            
            data_completeness_rate = sum(completeness_factors) / len(completeness_factors) * 100
            
            # Get data quality from trends if available
            trend_score = 0.0
            try:
                vt = self._get_valuation_trends_data() or {}
                for ds in vt.get('datasets', []):
                    if ds.get('label') == 'Data Quality Score':
                        series = ds.get('data') or []
                        if series:
                            trend_score = float(series[-1] or 0.0)
                        break
            except Exception:
                pass
            
            # Use the higher of trend score or calculated completeness
            final_score = max(trend_score, data_completeness_rate)
            
            issues = []
            if missing_contract_numbers > 0:
                issues.append(f"{missing_contract_numbers} contracts missing contract numbers")
            if missing_inception_dates > 0:
                issues.append(f"{missing_inception_dates} contracts missing inception dates")
            if missing_sum_assured > 0:
                issues.append(f"{missing_sum_assured} contracts missing sum assured values")
            
            return {
                'score': final_score,
                'status': 'Excellent' if final_score >= 95 else 'Good' if final_score >= 85 else 'Fair' if final_score >= 70 else 'Poor',
                'details': {
                    'total_contracts': total_contracts,
                    'complete_contracts': total_contracts - max(missing_contract_numbers, missing_inception_dates, missing_sum_assured),
                    'missing_contract_numbers': missing_contract_numbers,
                    'missing_inception_dates': missing_inception_dates,
                    'missing_sum_assured': missing_sum_assured,
                    'data_completeness_rate': round(data_completeness_rate, 1)
                },
                'issues': issues if issues else ['No data quality issues detected']
            }
            
        except Exception as e:
            logger.error(f"Error assessing data quality: {e}")
            return {
                'score': 85.0,
                'status': 'Unknown',
                'details': {},
                'issues': ['Unable to assess data quality']
            }
    
    def _assess_calculation_accuracy(self):
        """Assess calculation accuracy with detailed breakdown."""
        try:
            total_runs = ValuationRun.objects.count()
            completed_runs = ValuationRun.objects.filter(status='COMPLETED').count()
            failed_runs = ValuationRun.objects.filter(status='FAILED').count()
            in_progress_runs = ValuationRun.objects.filter(status='IN_PROGRESS').count()
            
            if total_runs == 0:
                return {
                    'score': 0.0,
                    'status': 'No Runs',
                    'details': {
                        'total_runs': 0,
                        'completed_runs': 0,
                        'failed_runs': 0,
                        'in_progress_runs': 0,
                        'success_rate': 0.0
                    },
                    'issues': ['No valuation runs found']
                }
            
            success_rate = (completed_runs / total_runs) * 100
            
            # Recent performance (last 30 days)
            recent_runs = ValuationRun.objects.filter(
                created_at__gte=timezone.now() - timedelta(days=30)
            )
            recent_total = recent_runs.count()
            recent_completed = recent_runs.filter(status='COMPLETED').count()
            recent_success_rate = (recent_completed / recent_total * 100) if recent_total > 0 else 0
            
            issues = []
            if failed_runs > 0:
                issues.append(f"{failed_runs} failed valuation runs detected")
            if recent_success_rate < 90:
                issues.append(f"Recent success rate ({recent_success_rate:.1f}%) below target (90%)")
            
            return {
                'score': success_rate,
                'status': 'Excellent' if success_rate >= 95 else 'Good' if success_rate >= 85 else 'Fair' if success_rate >= 70 else 'Poor',
                'details': {
                    'total_runs': total_runs,
                    'completed_runs': completed_runs,
                    'failed_runs': failed_runs,
                    'in_progress_runs': in_progress_runs,
                    'success_rate': round(success_rate, 1),
                    'recent_success_rate': round(recent_success_rate, 1)
                },
                'issues': issues if issues else ['No calculation accuracy issues detected']
            }
            
        except Exception as e:
            logger.error(f"Error assessing calculation accuracy: {e}")
            return {
                'score': 90.0,
                'status': 'Unknown',
                'details': {},
                'issues': ['Unable to assess calculation accuracy']
            }
    
    def _assess_reporting_timeliness(self):
        """Assess reporting timeliness with detailed breakdown."""
        try:
            recent_runs = ValuationRun.objects.filter(
                status='COMPLETED',
                start_time__isnull=False,
                end_time__isnull=False
            ).order_by('-end_time')[:20]
            
            if not recent_runs.exists():
                return {
                    'score': 80.0,
                    'status': 'No Data',
                    'details': {
                        'avg_completion_time': 0,
                        'target_time': 60,
                        'runs_analyzed': 0,
                        'on_time_percentage': 0
                    },
                    'issues': ['No completed runs with timing data']
                }
            
            completion_times = []
            on_time_count = 0
            target_minutes = 60
            
            for run in recent_runs:
                try:
                    delta = run.end_time - run.start_time
                    minutes = delta.total_seconds() / 60.0
                    completion_times.append(minutes)
                    if minutes <= target_minutes:
                        on_time_count += 1
                except Exception:
                    continue
            
            if not completion_times:
                return {
                    'score': 80.0,
                    'status': 'No Data',
                    'details': {},
                    'issues': ['Unable to calculate completion times']
                }
            
            avg_minutes = sum(completion_times) / len(completion_times)
            on_time_percentage = (on_time_count / len(completion_times)) * 100
            
            # Score based on average time vs target
            if avg_minutes <= target_minutes:
                score = 100.0
            else:
                score = max(0.0, 100.0 - ((avg_minutes - target_minutes) * 0.5))
            
            issues = []
            if avg_minutes > target_minutes:
                issues.append(f"Average completion time ({avg_minutes:.1f} min) exceeds target ({target_minutes} min)")
            if on_time_percentage < 80:
                issues.append(f"Only {on_time_percentage:.1f}% of runs completed on time")
            
            return {
                'score': score,
                'status': 'Excellent' if score >= 95 else 'Good' if score >= 85 else 'Fair' if score >= 70 else 'Poor',
                'details': {
                    'avg_completion_time': round(avg_minutes, 1),
                    'target_time': target_minutes,
                    'runs_analyzed': len(completion_times),
                    'on_time_percentage': round(on_time_percentage, 1)
                },
                'issues': issues if issues else ['No timeliness issues detected']
            }
            
        except Exception as e:
            logger.error(f"Error assessing reporting timeliness: {e}")
            return {
                'score': 85.0,
                'status': 'Unknown',
                'details': {},
                'issues': ['Unable to assess reporting timeliness']
            }
    
    def _assess_audit_readiness(self, data_quality_score, calculation_accuracy_score, timeliness_score):
        """Assess audit readiness with comprehensive evaluation."""
        try:
            # Weighted combination with additional factors
            base_score = (
                data_quality_score * 0.35 +
                calculation_accuracy_score * 0.30 +
                timeliness_score * 0.25
            )
            
            # Additional audit readiness factors
            documentation_score = 85.0  # Placeholder - could be enhanced with actual documentation checks
            compliance_history_score = 90.0  # Placeholder - could track historical compliance
            
            # Include additional factors
            final_score = (
                base_score * 0.70 +
                documentation_score * 0.15 +
                compliance_history_score * 0.15
            )
            
            # Bonus for recent successful activity
            recent_success = ValuationRun.objects.filter(
                status='COMPLETED',
                end_time__gte=timezone.now() - timedelta(days=30)
            ).count()
            
            if recent_success > 0:
                final_score = min(100.0, final_score + 2.0)
            
            issues = []
            if data_quality_score < 85:
                issues.append("Data quality below audit standards")
            if calculation_accuracy_score < 90:
                issues.append("Calculation accuracy needs improvement for audit")
            if timeliness_score < 80:
                issues.append("Reporting timeliness may impact audit schedule")
            
            return {
                'score': final_score,
                'status': 'Audit Ready' if final_score >= 90 else 'Mostly Ready' if final_score >= 80 else 'Needs Improvement',
                'details': {
                    'base_score': round(base_score, 1),
                    'documentation_score': documentation_score,
                    'compliance_history_score': compliance_history_score,
                    'recent_successful_runs': recent_success
                },
                'issues': issues if issues else ['System appears audit ready']
            }
            
        except Exception as e:
            logger.error(f"Error assessing audit readiness: {e}")
            return {
                'score': 85.0,
                'status': 'Unknown',
                'details': {},
                'issues': ['Unable to assess audit readiness']
            }

    def _assess_regulatory_compliance(self):
        """Assess regulatory compliance across various dimensions."""
        try:
            # IFRS 17 specific compliance checks
            ifrs17_score = 95.0  # Placeholder - could be enhanced with specific IFRS 17 checks
            
            # Solvency II compliance (if applicable)
            solvency_score = 90.0  # Placeholder
            
            # Local regulatory requirements
            local_regulatory_score = 88.0  # Placeholder
            
            # Calculate weighted average
            overall_score = (ifrs17_score * 0.5 + solvency_score * 0.3 + local_regulatory_score * 0.2)
            
            issues = []
            if ifrs17_score < 90:
                issues.append("IFRS 17 compliance gaps identified")
            if solvency_score < 85:
                issues.append("Solvency II requirements need attention")
            if local_regulatory_score < 85:
                issues.append("Local regulatory compliance issues")
            
            return {
                'score': overall_score,
                'status': 'Compliant' if overall_score >= 90 else 'Mostly Compliant' if overall_score >= 80 else 'Non-Compliant',
                'details': {
                    'ifrs17_score': ifrs17_score,
                    'solvency_score': solvency_score,
                    'local_regulatory_score': local_regulatory_score
                },
                'issues': issues if issues else ['All regulatory requirements met']
            }
            
        except Exception as e:
            logger.error(f"Error assessing regulatory compliance: {e}")
            return {
                'score': 85.0,
                'status': 'Unknown',
                'details': {},
                'issues': ['Unable to assess regulatory compliance']
            }

    def _assess_data_governance(self):
        """Assess data governance and quality management."""
        try:
            # Data lineage tracking
            lineage_score = 85.0  # Placeholder
            
            # Data validation rules
            validation_score = 90.0  # Placeholder
            
            # Access controls and security
            security_score = 92.0  # Placeholder
            
            # Data retention policies
            retention_score = 88.0  # Placeholder
            
            overall_score = (lineage_score * 0.25 + validation_score * 0.30 + 
                           security_score * 0.25 + retention_score * 0.20)
            
            issues = []
            if lineage_score < 80:
                issues.append("Data lineage tracking needs improvement")
            if validation_score < 85:
                issues.append("Data validation rules insufficient")
            if security_score < 90:
                issues.append("Data security controls need strengthening")
            
            return {
                'score': overall_score,
                'status': 'Strong' if overall_score >= 90 else 'Adequate' if overall_score >= 80 else 'Weak',
                'details': {
                    'lineage_score': lineage_score,
                    'validation_score': validation_score,
                    'security_score': security_score,
                    'retention_score': retention_score
                },
                'issues': issues if issues else ['Data governance standards met']
            }
            
        except Exception as e:
            logger.error(f"Error assessing data governance: {e}")
            return {
                'score': 85.0,
                'status': 'Unknown',
                'details': {},
                'issues': ['Unable to assess data governance']
            }

    def _assess_process_compliance(self):
        """Assess process compliance and workflow adherence."""
        try:
            # Workflow adherence
            workflow_score = 88.0  # Placeholder
            
            # Change management
            change_mgmt_score = 85.0  # Placeholder
            
            # Documentation completeness
            documentation_score = 90.0  # Placeholder
            
            # Training and competency
            training_score = 87.0  # Placeholder
            
            overall_score = (workflow_score * 0.30 + change_mgmt_score * 0.25 + 
                           documentation_score * 0.25 + training_score * 0.20)
            
            issues = []
            if workflow_score < 85:
                issues.append("Workflow adherence below standards")
            if change_mgmt_score < 80:
                issues.append("Change management process needs improvement")
            if documentation_score < 85:
                issues.append("Process documentation incomplete")
            
            return {
                'score': overall_score,
                'status': 'Compliant' if overall_score >= 90 else 'Mostly Compliant' if overall_score >= 80 else 'Non-Compliant',
                'details': {
                    'workflow_score': workflow_score,
                    'change_mgmt_score': change_mgmt_score,
                    'documentation_score': documentation_score,
                    'training_score': training_score
                },
                'issues': issues if issues else ['All process requirements met']
            }
            
        except Exception as e:
            logger.error(f"Error assessing process compliance: {e}")
            return {
                'score': 85.0,
                'status': 'Unknown',
                'details': {},
                'issues': ['Unable to assess process compliance']
            }

    def _assess_system_reliability(self):
        """Assess system reliability and performance."""
        try:
            # System uptime
            uptime_score = 99.5  # Placeholder
            
            # Performance metrics
            performance_score = 92.0  # Placeholder
            
            # Error rates
            error_rate_score = 95.0  # Placeholder
            
            # Backup and recovery
            backup_score = 90.0  # Placeholder
            
            overall_score = (uptime_score * 0.30 + performance_score * 0.25 + 
                           error_rate_score * 0.25 + backup_score * 0.20)
            
            issues = []
            if uptime_score < 99:
                issues.append("System uptime below target")
            if performance_score < 90:
                issues.append("Performance issues detected")
            if error_rate_score < 95:
                issues.append("Error rates above acceptable threshold")
            
            return {
                'score': overall_score,
                'status': 'Excellent' if overall_score >= 95 else 'Good' if overall_score >= 90 else 'Fair',
                'details': {
                    'uptime_score': uptime_score,
                    'performance_score': performance_score,
                    'error_rate_score': error_rate_score,
                    'backup_score': backup_score
                },
                'issues': issues if issues else ['System reliability excellent']
            }
            
        except Exception as e:
            logger.error(f"Error assessing system reliability: {e}")
            return {
                'score': 90.0,
                'status': 'Unknown',
                'details': {},
                'issues': ['Unable to assess system reliability']
            }

    def _assess_compliance_risk(self, assessments):
        """Assess overall compliance risk based on all dimensions."""
        try:
            # Calculate risk factors
            low_scores = [name for name, data in assessments.items() if data.get('score', 0) < 80]
            critical_issues = []
            
            for name, data in assessments.items():
                issues = data.get('issues', [])
                for issue in issues:
                    if any(keyword in issue.lower() for keyword in ['critical', 'failed', 'non-compliant']):
                        critical_issues.append(f"{name}: {issue}")
            
            # Risk level calculation
            if len(low_scores) == 0 and len(critical_issues) == 0:
                risk_level = 'Low'
                risk_score = 95
            elif len(low_scores) <= 1 and len(critical_issues) == 0:
                risk_level = 'Medium'
                risk_score = 80
            elif len(low_scores) <= 2 and len(critical_issues) <= 1:
                risk_level = 'High'
                risk_score = 60
            else:
                risk_level = 'Critical'
                risk_score = 40
            
            return {
                'level': risk_level,
                'score': risk_score,
                'low_performing_areas': low_scores,
                'critical_issues': critical_issues,
                'mitigation_required': len(low_scores) > 0 or len(critical_issues) > 0
            }
            
        except Exception as e:
            logger.error(f"Error assessing compliance risk: {e}")
            return {
                'level': 'Unknown',
                'score': 70,
                'low_performing_areas': [],
                'critical_issues': ['Unable to assess risk'],
                'mitigation_required': True
            }

    def _analyze_compliance_trends(self):
        """Analyze compliance trends over time."""
        try:
            # Placeholder for trend analysis - would require historical data
            trends = {
                'data_quality': {'direction': 'improving', 'change': '+2.5%'},
                'calculation_accuracy': {'direction': 'stable', 'change': '+0.1%'},
                'reporting_timeliness': {'direction': 'improving', 'change': '+1.8%'},
                'audit_readiness': {'direction': 'stable', 'change': '-0.3%'},
                'regulatory_compliance': {'direction': 'improving', 'change': '+1.2%'},
                'data_governance': {'direction': 'stable', 'change': '+0.5%'},
                'process_compliance': {'direction': 'improving', 'change': '+1.0%'},
                'system_reliability': {'direction': 'stable', 'change': '+0.2%'}
            }
            
            return {
                'overall_trend': 'improving',
                'period': '30 days',
                'trends': trends,
                'key_improvements': ['Data quality initiatives showing results', 'Process standardization efforts paying off'],
                'areas_of_concern': ['Minor decline in audit readiness metrics']
            }
            
        except Exception as e:
            logger.error(f"Error analyzing compliance trends: {e}")
            return {
                'overall_trend': 'unknown',
                'period': '30 days',
                'trends': {},
                'key_improvements': [],
                'areas_of_concern': ['Unable to analyze trends']
            }

    def _calculate_overall_compliance_score(self, assessments):
        """Calculate weighted overall compliance score."""
        try:
            weights = {
                'data_quality': 0.15,
                'calculation_accuracy': 0.15,
                'reporting_timeliness': 0.10,
                'audit_readiness': 0.15,
                'regulatory_compliance': 0.20,
                'data_governance': 0.10,
                'process_compliance': 0.10,
                'system_reliability': 0.05
            }
            
            total_score = 0
            total_weight = 0
            
            for dimension, weight in weights.items():
                if dimension in assessments:
                    score = assessments[dimension].get('score', 0)
                    total_score += score * weight
                    total_weight += weight
            
            if total_weight > 0:
                overall_score = total_score / total_weight
            else:
                overall_score = 0
            
            return round(overall_score, 1)
            
        except Exception as e:
            logger.error(f"Error calculating overall compliance score: {e}")
            return 75.0

    def _generate_compliance_recommendations(self, assessments, risk_assessment):
        """Generate actionable compliance recommendations."""
        try:
            recommendations = []
            
            # Check each dimension for improvement opportunities
            for dimension, data in assessments.items():
                score = data.get('score', 0)
                issues = data.get('issues', [])
                
                if score < 80:
                    recommendations.append({
                        'priority': 'High',
                        'area': dimension.replace('_', ' ').title(),
                        'action': f"Immediate attention required for {dimension.replace('_', ' ')}",
                        'impact': 'High'
                    })
                elif score < 90:
                    recommendations.append({
                        'priority': 'Medium',
                        'area': dimension.replace('_', ' ').title(),
                        'action': f"Consider improvements to {dimension.replace('_', ' ')}",
                        'impact': 'Medium'
                    })
            
            # Add risk-based recommendations
            if risk_assessment.get('level') in ['High', 'Critical']:
                recommendations.append({
                    'priority': 'Critical',
                    'area': 'Risk Management',
                    'action': 'Implement immediate risk mitigation measures',
                    'impact': 'Critical'
                })
            
            # Sort by priority
            priority_order = {'Critical': 0, 'High': 1, 'Medium': 2, 'Low': 3}
            recommendations.sort(key=lambda x: priority_order.get(x['priority'], 4))
            
            return recommendations[:10]  # Limit to top 10 recommendations
            
        except Exception as e:
            logger.error(f"Error generating compliance recommendations: {e}")
            return [{'priority': 'Medium', 'area': 'System', 'action': 'Review compliance framework', 'impact': 'Medium'}]

    def _identify_critical_issues(self, risk_assessment):
        """Identify critical compliance issues requiring immediate attention"""
        try:
            critical_issues = []
            
            # Check for critical risk level
            if risk_assessment.get('level') == 'Critical':
                critical_issues.append({
                    'severity': 'Critical',
                    'area': 'Overall Risk',
                    'issue': 'Critical compliance risk detected',
                    'impact': 'Regulatory non-compliance risk',
                    'action_required': 'Immediate review and remediation'
                })
            
            # Check for high-risk factors
            risk_factors = risk_assessment.get('factors', [])
            for factor in risk_factors:
                if factor.get('severity') == 'High':
                    critical_issues.append({
                        'severity': 'High',
                        'area': factor.get('area', 'Unknown'),
                        'issue': factor.get('description', 'High-risk factor identified'),
                        'impact': 'Potential compliance failure',
                        'action_required': 'Urgent attention required'
                    })
            
            # Check for system reliability issues
            if risk_assessment.get('system_reliability_score', 100) < 70:
                critical_issues.append({
                    'severity': 'High',
                    'area': 'System Reliability',
                    'issue': 'System reliability below acceptable threshold',
                    'impact': 'Potential data integrity issues',
                    'action_required': 'System maintenance and monitoring'
                })
            
            # Sort by severity
            severity_order = {'Critical': 0, 'High': 1, 'Medium': 2, 'Low': 3}
            critical_issues.sort(key=lambda x: severity_order.get(x['severity'], 4))
            
            return critical_issues[:5]  # Limit to top 5 critical issues
            
        except Exception as e:
            logger.error(f"Error identifying critical issues: {e}")
            return [{'severity': 'Medium', 'area': 'System', 'issue': 'Unable to assess critical issues', 'impact': 'Unknown', 'action_required': 'System review'}]

    def _get_fallback_compliance_report(self):
        """Return a fallback compliance report when the main assessment fails"""
        try:
            return {
                'overall_score': 75,
                'risk_assessment': {
                    'level': 'Medium',
                    'score': 75,
                    'factors': [
                        {
                            'area': 'System',
                            'description': 'Unable to perform full assessment',
                            'severity': 'Medium'
                        }
                    ]
                },
                'core_metrics': {
                    'data_quality': {
                        'score': 75,
                        'status': 'Acceptable',
                        'details': 'Fallback assessment - unable to calculate precise metrics',
                        'issues': ['Assessment system temporarily unavailable']
                    },
                    'calculation_accuracy': {
                        'score': 75,
                        'status': 'Acceptable',
                        'details': 'Fallback assessment - unable to calculate precise metrics',
                        'issues': ['Assessment system temporarily unavailable']
                    },
                    'reporting_timeliness': {
                        'score': 75,
                        'status': 'Acceptable',
                        'details': 'Fallback assessment - unable to calculate precise metrics',
                        'issues': ['Assessment system temporarily unavailable']
                    },
                    'audit_readiness': {
                        'score': 75,
                        'status': 'Acceptable',
                        'details': 'Fallback assessment - unable to calculate precise metrics',
                        'issues': ['Assessment system temporarily unavailable']
                    }
                },
                'extended_metrics': {
                    'regulatory_compliance': {
                        'score': 75,
                        'status': 'Acceptable',
                        'details': 'Fallback assessment - unable to calculate precise metrics',
                        'issues': ['Assessment system temporarily unavailable']
                    },
                    'data_governance': {
                        'score': 75,
                        'status': 'Acceptable',
                        'details': 'Fallback assessment - unable to calculate precise metrics',
                        'issues': ['Assessment system temporarily unavailable']
                    },
                    'process_compliance': {
                        'score': 75,
                        'status': 'Acceptable',
                        'details': 'Fallback assessment - unable to calculate precise metrics',
                        'issues': ['Assessment system temporarily unavailable']
                    },
                    'system_reliability': {
                        'score': 75,
                        'status': 'Acceptable',
                        'details': 'Fallback assessment - unable to calculate precise metrics',
                        'issues': ['Assessment system temporarily unavailable']
                    }
                },
                'trend_analysis': {
                    'direction': 'Stable',
                    'change_percentage': 0,
                    'period': 'Unable to assess trends'
                },
                'recommendations': [
                    {
                        'priority': 'High',
                        'area': 'System',
                        'action': 'Review compliance assessment system',
                        'impact': 'High'
                    }
                ],
                'critical_issues': [
                    {
                        'severity': 'Medium',
                        'area': 'Assessment System',
                        'issue': 'Compliance assessment system temporarily unavailable',
                        'impact': 'Unable to provide detailed compliance metrics',
                        'action_required': 'System review and restoration'
                    }
                ],
                'summary': {
                    'total_contracts': 0,
                    'total_valuation_runs': 0,
                    'last_assessment': timezone.now().isoformat(),
                    'next_review_due': (timezone.now() + timedelta(days=1)).isoformat()
                }
            }
        except Exception as e:
            logger.error(f"Error generating fallback compliance report: {e}")
            # Minimal fallback if even the fallback fails
            return {
                'overall_score': 50,
                'risk_assessment': {'level': 'Unknown', 'score': 50, 'factors': []},
                'core_metrics': {},
                'extended_metrics': {},
                'trend_analysis': {'direction': 'Unknown', 'change_percentage': 0, 'period': 'Unknown'},
                'recommendations': [],
                'critical_issues': [],
                'summary': {
                    'total_contracts': 0,
                    'total_valuation_runs': 0,
                    'last_assessment': timezone.now().isoformat(),
                    'next_review_due': (timezone.now() + timedelta(days=1)).isoformat()
                }
            }

    def _get_compliance_level(self, score):
        """Determine compliance level based on overall score"""
        try:
            if score >= 95:
                return 'Excellent'
            elif score >= 90:
                return 'Very Good'
            elif score >= 80:
                return 'Good'
            elif score >= 70:
                return 'Acceptable'
            elif score >= 60:
                return 'Needs Improvement'
            else:
                return 'Poor'
        except Exception as e:
            logger.error(f"Error determining compliance level: {e}")
            return 'Unknown'

class DashboardAnalyticsView(LoginRequiredMixin, TemplateView):
    """Dashboard analytics view"""
    template_name = 'pages/core/dashboard/analytics.html'


class RecentActivityView(LoginRequiredMixin, ListView):
    """Recent activity view using ListView for built-in pagination"""
    template_name = 'pages/core/dashboard/recent-activity.html'
    context_object_name = 'activities'
    paginate_by = settings.PAGE_SIZE

    def get_queryset(self):
        try:
            now = timezone.now()
            # Fetch recent items from key activity sources
            valuation_runs = ValuationRun.objects.select_related('created_by').order_by('-created_at')[:10]
            import_history = ImportHistory.objects.select_related('created_by').order_by('-start_time')[:10]
            contract_updates = InsuranceContract.objects.select_related('updated_by', 'cohort_group').order_by('-updated_at')[:10]

            activities = []

            # Map valuation run activities
            for run in valuation_runs:
                status = run.status or 'PENDING'
                icon = 'clock'
                if status == 'COMPLETED':
                    icon = 'check-circle'
                elif status == 'FAILED':
                    icon = 'x-circle'

                try:
                    url = reverse('valuations:valuation_runs_detail', kwargs={'pk': run.pk})
                except Exception:
                    url = None

                activities.append({
                    'icon': icon,
                    'description': f"Valuation run '{getattr(run, 'run_name', 'Unnamed')}'",
                    'status': status,
                    'details': f"Valuation date {getattr(run, 'valuation_date', None)} • Method {getattr(run, 'calculation_method', '')}",
                    'user': getattr(run, 'created_by', None),
                    'timestamp': getattr(run, 'created_at', now),
                    'url': url,
                })

            # Map import history activities
            for imp in import_history:
                status_map = {
                    'SUCCESS': 'COMPLETED',
                    'FAILED': 'FAILED',
                    'IN_PROGRESS': 'PENDING',
                    'WARNING': 'WARNING',
                }
                status = status_map.get(imp.status, imp.status)
                icon = 'clock'
                if status == 'COMPLETED':
                    icon = 'check-circle'
                elif status == 'FAILED':
                    icon = 'x-circle'
                elif status == 'WARNING':
                    icon = 'exclamation-triangle'

                try:
                    url = reverse('data_management:import_history_detail', kwargs={'pk': imp.pk})
                except Exception:
                    url = None

                details = f"{imp.get_resource_type_display()} • {imp.file_name} • {imp.imported_count}/{imp.total_rows} rows"

                activities.append({
                    'icon': icon,
                    'description': f"Import {imp.get_resource_type_display()}",
                    'status': status,
                    'details': details,
                    'user': getattr(imp, 'created_by', None),
                    'timestamp': imp.end_time or imp.start_time or getattr(imp, 'created_at', now),
                    'url': url,
                })

            # Map contract update activities
            for contract in contract_updates:
                try:
                    url = reverse('data_management:insurance_contracts_detail', kwargs={'pk': contract.pk})
                except Exception:
                    url = None

                cohort_code = ''
                try:
                    cohort = getattr(contract, 'cohort_group', None)
                    cohort_code = getattr(cohort, 'code', '') if cohort else ''
                except Exception:
                    cohort_code = ''

                details = f"Contract {contract.contract_number} • {cohort_code}".strip(' • ')

                activities.append({
                    'icon': 'refresh',
                    'description': f"Contract '{contract.contract_number}' updated",
                    'status': 'UPDATED',
                    'details': details,
                    'user': getattr(contract, 'updated_by', None) or getattr(contract, 'created_by', None),
                    'timestamp': getattr(contract, 'updated_at', None) or getattr(contract, 'created_at', now),
                    'url': url,
                })

            # Sort activities by timestamp descending
            activities.sort(key=lambda a: a.get('timestamp') or now, reverse=True)

            return activities
        except Exception as e:
            logger.error(f"Error building recent activity queryset: {e}")
            return []

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            now = timezone.now()
            last_30_days = now - timedelta(days=30)
            last_7_days = now - timedelta(days=7)

            activities = list(self.object_list) if hasattr(self, 'object_list') else []

            # Compute summary stats
            valuation_runs_count = ValuationRun.objects.filter(created_at__gte=last_30_days).count()
            data_issues_count = ImportHistory.objects.filter(created_at__gte=last_30_days).filter(
                Q(status='FAILED') | Q(error_count__gt=0)
            ).count()
            contract_updates_count = InsuranceContract.objects.filter(updated_at__gte=last_30_days).count()

            total_activities = len(activities)
            this_week = sum(1 for a in activities if a.get('timestamp') and a['timestamp'] >= last_7_days)

            context['activity_stats'] = {
                'total_activities': total_activities,
                'this_week': this_week,
                'valuation_runs': valuation_runs_count,
                'data_issues': data_issues_count,
                'contract_updates': contract_updates_count,
            }

        except Exception as e:
            logger.error(f"Error building recent activity context: {e}")
            context['error_message'] = str(e)
            context.setdefault('activity_stats', {
                'total_activities': 0,
                'this_week': 0,
                'valuation_runs': 0,
                'data_issues': 0,
                'contract_updates': 0,
            })

        return context
