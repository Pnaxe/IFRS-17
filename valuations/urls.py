"""
Enterprise Valuations URL Configuration
"""
from django.urls import path

from . import views

app_name = 'valuations'

urlpatterns = [
    # Dashboard
    path('', views.ValuationIndexView.as_view(), name='index'),
    path('dashboard/', views.ValuationDashboardView.as_view(), name='dashboard'),

    # Valuation Runs
    path('runs/', views.ValuationRunTemplateView.as_view(), name='valuation_runs'),
    path('runs/list/', views.ValuationRunListView.as_view(), name='valuation_runs_list'),
    path('runs/create/', views.ValuationRunCreateView.as_view(), name='valuation_runs_create'),
    path('runs/<uuid:pk>/', views.ValuationRunDetailView.as_view(), name='valuation_runs_detail'),
    path('runs/<uuid:pk>/update/', views.ValuationRunUpdateView.as_view(), name='valuation_runs_update'),
    # path('runs/<uuid:pk>/start/', views.start_valuation_run, name='start_valuation_run'),
    path('runs/<uuid:pk>/rerun/', views.ValuationRunRerunView.as_view(), name='valuation_run_rerun'),
    # path('runs/<uuid:pk>/cancel/', views.cancel_valuation_run, name='cancel_valuation_run'),
    # path('runs/<uuid:pk>/progress/', views.valuation_run_progress, name='valuation_run_progress'),
    path('runs/<uuid:pk>/cohort-results/', views.cohort_group_results, name='cohort_group_results'),
    path('runs/<uuid:pk>/export/', views.export_valuation_results, name='export_valuation_results'),
    path('runs/<uuid:pk>/export-contract-details/', views.export_contract_details_csv,
         name='export_contract_details_csv'),
    path('runs/<uuid:pk>/pdf/', views.generate_valuation_run_pdf, name='valuation-run-pdf'),
    path('runs/<uuid:pk>/generate-journal-entries/', views.GenerateJournalEntriesView.as_view(), 
         name='generate_journal_entries'),
    # path('runs/<uuid:pk>/financial-statements/', views.FinancialStatementsDashboardView.as_view(),
    #      name='financial_statements_dashboard'),

    # Measurement Periods
    path('measurement-periods/', views.MeasurementPeriodTemplateView.as_view(), name='measurement_periods'),
    path('measurement-periods/list/', views.MeasurementPeriodListView.as_view(), name='measurement_periods_list'),
    path('measurement-periods/create/', views.MeasurementPeriodCreateView.as_view(), name='measurement_periods_create'),
    path('measurement-periods/<uuid:pk>/', views.MeasurementPeriodDetailView.as_view(),
         name='measurement_periods_detail'),
    path('measurement-periods/<uuid:pk>/update/', views.MeasurementPeriodUpdateView.as_view(),
         name='measurement_periods_update'),


    # Error Management
    path('errors/<uuid:error_id>/resolve/', views.resolve_valuation_error, name='resolve_error'),
    path('errors/<uuid:error_id>/details/', views.get_error_details, name='error_details'),
    path('errors/bulk-resolve/', views.bulk_resolve_errors, name='bulk_resolve_errors'),
    # ==============================================================================================================
    #   Cash Flows
    # ==============================================================================================================

    # path('cash-flows/', views.CashflowProjectionListView.as_view(), name='cash-flows'),
    # path('cash-flows/<uuid:pk>/', views.CashflowProjectionDetailView.as_view(), name='cash-flow-detail'),
    # path('cash-flows/create/', views.CashflowProjectionCreateView.as_view(), name='cash-flow-create'),
    # path('cash-flows/<uuid:pk>/update/', views.CashflowProjectionUpdateView.as_view(), name='cash-flow-update'),

    path('model-management/paa-configuration/', views.PAAConfigurationView.as_view(), name='paa_configurations'),
    path('model-management/gmm-parameters/', views.GMMParametersView.as_view(), name='gmm_parameters'),
    path('model-management/vfa-settings/', views.VFASettingsView.as_view(), name='vfa_settings'),



]
