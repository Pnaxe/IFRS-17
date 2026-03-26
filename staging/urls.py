"""
IFRS 17 URL Configuration
File: urls.py
"""

from django.urls import path
from . import views

app_name = 'staging'

urlpatterns = [
    path('', views.IndexView.as_view(), name='index'),
    path('dashboard', views.DashboardView.as_view(), name='dashboard'),

    # Valuation Period URLs
    path('valuation-periods/', views.ValuationPeriodTemplateView.as_view(), name='valuation_periods'),
    path('valuation-periods/list/', views.ValuationPeriodListView.as_view(), name='valuation_period_list'),
    path('valuation-periods/export/', views.ExportValuationPeriodListView.as_view(), name='valuation_period_list_export'),
    path('valuation-periods/create/', views.ValuationPeriodCreateView.as_view(), name='valuation_period_create'),
    path('valuation-periods/<uuid:pk>/update/', views.ValuationPeriodUpdateView.as_view(), name='valuation_period_update'),
    path('valuation-periods/<uuid:pk>/update-status/', views.ValuationPeriodUpdateStatusView.as_view(), name='valuation_period_update_status'),
    path('valuation-periods/<uuid:pk>/', views.ValuationPeriodDetailView.as_view(), name='valuation_period_detail'),
    path('valuation-periods/<uuid:pk>/export/', views.ExportValuationPeriodView.as_view(), name='valuation_period_export'),
    path('valuation-periods/<uuid:pk>/calculate-balances/', views.CalculateBalancesView.as_view(), name='calculate_balances'),
    path('valuation-periods/<uuid:pk>/copy-balances/', views.CopyBalancesToIFRS4View.as_view(), name='copy_balances_to_ifrs4'),
    path('valuation-periods/<uuid:pk>/approve-balance/<uuid:calc_id>/', views.ApproveBalanceCalculationView.as_view(), name='approve_balance_calculation'),
    path('valuation-periods/<uuid:pk>/approve-all-balances/', views.ApproveAllBalancesView.as_view(), name='approve_all_balances'),
    
    # Raw Data Valuation Period URLs
    path('raw-data-valuation-periods/', views.RawDataValuationPeriodTemplateView.as_view(), name='raw_data_valuation_periods'),
    path('raw-data-valuation-periods/list/', views.RawDataValuationPeriodListView.as_view(), name='raw_data_valuation_period_list'),
    path('raw-data-valuation-periods/<uuid:pk>/', views.RawDataValuationPeriodDetailView.as_view(), name='raw_data_valuation_period_detail'),
    path('raw-data-valuation-periods/<uuid:pk>/export/', views.ExportRawDataValuationPeriodDetailView.as_view(), name='raw_data_valuation_period_export'),
    path('raw-data-valuation-periods/<uuid:pk>/contracts/', views.RawDataContractsTabView.as_view(), name='raw_data_contracts_tab'),
    path('raw-data-valuation-periods/<uuid:pk>/claims/', views.RawDataClaimsTabView.as_view(), name='raw_data_claims_tab'),
    path('raw-data-valuation-periods/<uuid:pk>/approve-all-balances/', views.ApproveAllBalancesView.as_view(), name='raw_data_approve_all_balances'),
    path('valuation-period/<uuid:period_id>/run-calculation/', views.RunCalculationView.as_view(), name='run_calculation'),
    path('valuation-period/<uuid:period_id>/validate-data/', views.ValidateDataView.as_view(), name='validate_data'),

    # Configuration URLs
    path('configurations/', views.ConfigurationTemplateView.as_view(), name='configurations'),
    path('configurations/list/', views.ConfigurationListView.as_view(), name='configuration_list'),
    path('configurations/create/', views.ConfigurationCreateView.as_view(), name='configuration_create'),
    path('configurations/<uuid:pk>/update/', views.ConfigurationUpdateView.as_view(), name='configuration_update'),
    path('configurations/<uuid:pk>/', views.ConfigurationDetailView.as_view(), name='configuration_detail'),

    # Currency URLs
    path('currencies/', views.CurrencyTemplateView.as_view(), name='currencies'),
    path('currencies/list/', views.CurrencyListView.as_view(), name='currency_list'),
    path('currencies/export/', views.ExportCurrencyListView.as_view(), name='currency_list_export'),
    path('currencies/create/', views.CurrencyCreateView.as_view(), name='currency_create'),
    path('currencies/<uuid:pk>/update/', views.CurrencyUpdateView.as_view(), name='currency_update'),
    path('currencies/<uuid:pk>/', views.CurrencyDetailView.as_view(), name='currency_detail'),

    # Exchange Rate URLs
    path('exchange-rates/', views.ExchangeRateTemplateView.as_view(), name='exchange_rates'),
    path('exchange-rates/list/', views.ExchangeRateListView.as_view(), name='exchange_rate_list'),
    path('exchange-rates/export/', views.ExportExchangeRateListView.as_view(), name='exchange_rate_list_export'),
    path('exchange-rates/create/', views.ExchangeRateCreateView.as_view(), name='exchange_rate_create'),
    path('exchange-rates/<uuid:pk>/update/', views.ExchangeRateUpdateView.as_view(), name='exchange_rate_update'),
    path('exchange-rates/<uuid:pk>/', views.ExchangeRateDetailView.as_view(), name='exchange_rate_detail'),

    # Data Import
    path('import-data/', views.ImportDataView.as_view(), name='import_data'),
    path('download-csv-template/', views.DownloadCSVTemplateView.as_view(), name='download_csv_template'),
    path('download-template/<str:resource_type>/', views.DownloadResourceTemplateView.as_view(), name='download_resource_template'),
    
    # Import Center
    path('import-center/', views.ImportCenterView.as_view(), name='import_center'),
    path('import-center/sessions/', views.ImportSessionListView.as_view(), name='import_session_list'),
    path('import-center/sessions/export/', views.ExportImportSessionListView.as_view(), name='import_session_list_export'),
    path('import-center/sessions/<uuid:pk>/', views.ImportSessionDetailView.as_view(), name='import_session_detail'),
    path('import-center/new/', views.NewImportSessionView.as_view(), name='new_import_session'),
    path('import-center/preview/', views.ImportPreviewView.as_view(), name='import_preview'),
    path('import-center/commit/', views.ImportCommitView.as_view(), name='import_commit'),

    # IFRS4 Balance URLs
    path('ifrs4-balances/', views.IFRS4BalanceTemplateView.as_view(), name='ifrs4_balances'),
    path('ifrs4-balances/list/', views.IFRS4BalanceListView.as_view(), name='ifrs4_balance_list'),
    path('ifrs4-balances/export/', views.ExportIFRS4BalanceListView.as_view(), name='ifrs4_balance_list_export'),
    path('ifrs4-balances/create/', views.IFRS4BalanceCreateView.as_view(), name='ifrs4_balance_create'),
    path('ifrs4-balances/<uuid:pk>/update/', views.IFRS4BalanceUpdateView.as_view(), name='ifrs4_balance_update'),
    path('ifrs4-balances/<uuid:pk>/', views.IFRS4BalanceDetailView.as_view(), name='ifrs4_balance_detail'),

    # Lines of Business URLs
    path('lines-of-business/', views.LineOfBusinessTemplateView.as_view(), name='lines_of_business'),
    path('lines-of-business/list/', views.LineOfBusinessListView.as_view(), name='line_of_business_list'),
    path('lines-of-business/export/', views.ExportLineOfBusinessListView.as_view(), name='line_of_business_list_export'),
    path('lines-of-business/create/', views.LineOfBusinessCreateView.as_view(), name='lines_of_business_create'),
    path('lines-of-business/<uuid:pk>/update/', views.LineOfBusinessUpdateView.as_view(), name='lines_of_business_update'),
    path('lines-of-business/<uuid:pk>/', views.LineOfBusinessDetailView.as_view(), name='lines_of_business_detail'),
    path('valuation-period/<uuid:period_id>/reports/', views.ReportsView.as_view(), name='reports'),
    path('valuation-period/<uuid:period_id>/export/lic-report/', views.ExportLICReportView.as_view(), name='export_lic_report'),
    path('valuation-period/<uuid:period_id>/export/lrc-report/', views.ExportLRCReportView.as_view(), name='export_lrc_report'),
    path('valuation-period/<uuid:period_id>/export/income-statement/', views.ExportIncomeStatementView.as_view(), name='export_income_statement'),

    # Reconciliation URLs
    path('reconciliation/', views.ReconciliationTemplateView.as_view(), name='reconciliation'),
    path('valuation-period/<uuid:period_id>/reconciliation-report/', views.ReconciliationReportView.as_view(), name='reconciliation_report'),
    
    # API endpoints
    path('valuation-period/<uuid:period_id>/api/calculation-summary/', views.APICalculationSummaryView.as_view(), name='api_calculation_summary'),
    path('valuation-period/<uuid:period_id>/api/financial-ratios/', views.APIFinancialRatiosView.as_view(), name='api_financial_ratios'),
    path('api/cohorts/', views.APICohortsView.as_view(), name='api_cohorts'),
    
    # Raw Data Import URLs
    path('raw-data-contracts/', views.RawDataTemplateView.as_view(), name='raw_data_import'),
    path('raw-data-contracts/list/', views.RawDataListView.as_view(), name='raw_data_list'),
    path('raw-claims/', views.RawClaimsTemplateView.as_view(), name='raw_claims'),
    path('raw-claims/list/', views.RawClaimsListView.as_view(), name='raw_claims_list'),
    path('raw-data-imports/', views.RawDataImportTemplateView.as_view(), name='raw_data_imports'),
    path('raw-data-imports/list/', views.RawDataImportListView.as_view(), name='raw_data_imports_list'),
    path('raw-data-imports/<uuid:pk>/', views.RawDataImportDetailView.as_view(), name='raw_data_import_detail'),
    path('raw-data-import/upload/', views.RawDataImportView.as_view(), name='raw_data_upload'),
    path('raw-data-import/upload/contracts/', views.RawContractUploadView.as_view(), name='raw_contract_upload'),
    path('raw-data-import/upload/claims/', views.RawClaimUploadView.as_view(), name='raw_claim_upload'),
    path('raw-data-import/import/', views.ImportRawDataView.as_view(), name='import_raw_data'),
    path('raw-data-import/process/', views.ProcessRawDataView.as_view(), name='process_raw_data'),
    path('raw-data-import/template/<str:data_type>/', views.DownloadRawDataTemplateView.as_view(), name='download_raw_data_template'),
    path('valuation-periods/<uuid:pk>/raw-data-summary/', views.RawDataSummaryView.as_view(), name='raw_data_summary'),
]