from django.urls import path
from . import views

app_name = 'data_management'

urlpatterns = [
    # Dashboard
    path('', views.DataManagementIndexView.as_view(), name='index'),
    path('dashboard/', views.DataManagementView.as_view(), name='dashboard'),

    # Portfolios
    path('portfolios/', views.PortfolioTemplateView.as_view(), name='portfolios'),
    path('portfolios/list/', views.PortfolioListView.as_view(), name='portfolios_list'),
    path('portfolios/create/', views.PortfolioCreateView.as_view(), name='portfolios_create'),
    path('portfolios/<uuid:pk>/', views.PortfolioDetailView.as_view(), name='portfolios_detail'),
    path('portfolios/<uuid:pk>/update/', views.PortfolioUpdateView.as_view(), name='portfolios_update'),

    # Product Lines
    path('product-lines/', views.ProductLineTemplateView.as_view(), name='product_lines'),
    path('product-lines/list/', views.ProductLineListView.as_view(), name='product_lines_list'),
    path('product-lines/new/', views.ProductLineCreateView.as_view(), name='product_lines_create'),
    path('product-lines/<uuid:pk>/', views.ProductLineDetailView.as_view(), name='product_lines_detail'),
    path('product-lines/<uuid:pk>/update/', views.ProductLineUpdateView.as_view(), name='product_lines_update'),

    # Product Types
    path('product-types/', views.ProductTypeTemplateView.as_view(), name='product_types'),
    path('product-types/list/', views.ProductTypeListView.as_view(), name='product_types_list'),
    path('product-types/create/', views.ProductTypeCreateView.as_view(), name='product_types_create'),
    path('product-types/<uuid:pk>/', views.ProductTypeDetailView.as_view(), name='product_types_detail'),
    path('product-types/<uuid:pk>/update/', views.ProductTypeUpdateView.as_view(), name='product_types_update'),

    # Cohort Groups
    path('cohort-groups/', views.CohortGroupTemplateView.as_view(), name='cohort_groups'),
    path('cohort-groups/list/', views.CohortGroupListView.as_view(), name='cohort_groups_list'),
    path('cohort-groups/create/', views.CohortGroupCreateView.as_view(), name='cohort_groups_create'),
    path('cohort-groups/<uuid:pk>/', views.CohortGroupDetailView.as_view(), name='cohort_groups_detail'),
    path('cohort-groups/<uuid:pk>/update/', views.CohortGroupUpdateView.as_view(), name='cohort_groups_update'),

    # Insurance Contracts
    path('insurance-contracts/', views.InsuranceContractTemplateView.as_view(), name='insurance-contracts'),
    path('insurance-contracts/list/', views.InsuranceContractListView.as_view(), name='insurance_contracts_list'),
    path('insurance-contracts/create/', views.InsuranceContractCreateView.as_view(), name='insurance_contracts_create'),
    path('insurance-contracts/<uuid:pk>/', views.InsuranceContractDetailView.as_view(), name='insurance_contracts_detail'),
    path('insurance-contracts/<uuid:pk>/update/', views.InsuranceContractUpdateView.as_view(), name='insurance_contracts_update'),

    # Reinsurance Contracts
    path('reinsurance-contracts/', views.ReinsuranceContractTemplateView.as_view(), name='reinsurance-contracts'),
    path('reinsurance-contracts/list/', views.ReinsuranceContractListView.as_view(), name='reinsurance_contracts_list'),
    path('reinsurance-contracts/create/', views.ReinsuranceContractCreateView.as_view(), name='reinsurance_contracts_create'),
    path('reinsurance-contracts/<uuid:pk>/', views.ReinsuranceContractDetailView.as_view(), name='reinsurance_contracts_detail'),
    path('reinsurance-contracts/<uuid:pk>/update/', views.ReinsuranceContractUpdateView.as_view(), name='reinsurance_contracts_update'),
    # Claims
    path('claims/', views.ClaimTemplateView.as_view(), name='claims'),
    path('claims/list/', views.ClaimListView.as_view(), name='claims_list'),
    path('claims/create/', views.ClaimCreateView.as_view(), name='claims_create'),
    path('claims/<uuid:pk>/', views.ClaimDetailView.as_view(), name='claims_detail'),
    path('claims/<uuid:pk>/update/', views.ClaimUpdateView.as_view(), name='claims_update'),

    # Claim Payments
    path('claim-payments/', views.ClaimPaymentTemplateView.as_view(), name='claim_payments'),
    path('claim-payments/list/', views.ClaimPaymentListView.as_view(), name='claim_payments_list'),
    path('claim-payments/create/', views.ClaimPaymentCreateView.as_view(), name='claim_payments_create'),
    path('claim-payments/<uuid:pk>/', views.ClaimPaymentDetailView.as_view(), name='claim_payments_detail'),
    path('claim-payments/<uuid:pk>/update/', views.ClaimPaymentUpdateView.as_view(), name='claim_payments_update'),

    # Premium Payments
    path('premium-payments/', views.PremiumPaymentTemplateView.as_view(), name='premium_payments'),
    path('premium-payments/list/', views.PremiumPaymentListView.as_view(), name='premium_payments_list'),
    path('premium-payments/create/', views.PremiumPaymentCreateView.as_view(), name='premium_payments_create'),
    path('premium-payments/<uuid:pk>/', views.PremiumPaymentDetailView.as_view(), name='premium_payments_detail'),
    path('premium-payments/<uuid:pk>/update/', views.PremiumPaymentUpdateView.as_view(), name='premium_payments_update'),

    # Commissions
    path('commissions/', views.CommissionTemplateView.as_view(), name='commissions'),
    path('commissions/list/', views.CommissionListView.as_view(), name='commissions_list'),
    path('commissions/create/', views.CommissionCreateView.as_view(), name='commission_create'),
    path('commissions/<uuid:pk>/', views.CommissionDetailView.as_view(), name='commission_detail'),
    path('commissions/<uuid:pk>/update/', views.CommissionUpdateView.as_view(), name='commission_update'),

    # Validation Sessions
    path('validation-sessions/', views.ValidationSessionTemplateView.as_view(), name='validation_sessions'),
    path('validation-sessions/list/', views.ValidationSessionListView.as_view(), name='validation_sessions_list'),
    path('validation-sessions/create/', views.ValidationSessionCreateView.as_view(), name='validation_sessions_create'),
    path('validation-sessions/<uuid:pk>/', views.ValidationSessionDetailView.as_view(), name='validation_sessions_detail'),
    path('validation-sessions/<uuid:pk>/update/', views.ValidationSessionUpdateView.as_view(), name='validation_sessions_update'),

    # Import/Export
    path('import/', views.ImportTemplateView.as_view(), name='import'),
    path('import/history/', views.ImportHistoryTemplateView.as_view(), name='import_history'),
    path('import/history/list/', views.ImportHistoryListView.as_view(), name='import_history_list'),
    path('import/history/<uuid:pk>/', views.ImportHistoryDetailView.as_view(), name='import_history_detail'),
    path('export/', views.DataExportView.as_view(), name='export'),
    path('audit/', views.DataAuditView.as_view(), name='audit'),
    
    # Import Views
    path('import/countries/', views.CountryImportView.as_view(), name='country_import'),
    path('import/currencies/', views.CurrencyImportView.as_view(), name='currency_import'),
    path('import/business-unit/', views.BusinessUnitImportView.as_view(), name='business-unit_import'),
    path('import/product-lines/', views.ProductLineImportView.as_view(), name='product_line_import'),
    path('import/portfolios/', views.PortfolioImportView.as_view(), name='portfolio_import'),
    path('import/product-types/', views.ProductTypeImportView.as_view(), name='product_type_import'),
    path('import/cohort-groups/', views.CohortGroupImportView.as_view(), name='cohort_group_import'),
    path('import/contracts/', views.InsuranceContractImportView.as_view(), name='contract_import'),
    path('import/claims/', views.ClaimImportView.as_view(), name='claims_import'),
    path('import/premiums/', views.PremiumImportView.as_view(), name='premiums_import'),
    path('import/mortality/', views.MortalityTableImportView.as_view(), name='mortality_import'),
    path('import/lapse/', views.LapseAssumptionImportView.as_view(), name='lapse_import'),
    path('import/expense/', views.ExpenseAssumptionImportView.as_view(), name='expense_import'),
    path('import/discount/', views.DiscountCurveImportView.as_view(), name='discount_import'),
    path('import/risk/', views.RiskAdjustmentImportView.as_view(), name='risk_import'),
    path('import/reinsurance-contracts/', views.ReinsuranceContractDataImportView.as_view(), name='reinsurance_contract_data_import'),
    
    # Export Views
    path('export/product-lines/', views.ProductLineExportView.as_view(), name='export_product_lines'),
    path('export/product-types/', views.ProductTypeExportView.as_view(), name='export_product_types'),
    path('export/cohort-groups/', views.CohortGroupExportView.as_view(), name='export_cohort_groups'),
    path('export/contracts/', views.InsuranceContractExportView.as_view(), name='export_contracts'),
    path('export/claims/', views.ClaimExportView.as_view(), name='export_claims'),
    path('export/claim-payments/', views.ClaimPaymentExportView.as_view(), name='export_claim_payments'),
    path('export/premium-payments/', views.PremiumPaymentExportView.as_view(), name='export_premium_payments'),
    path('export/mortality/', views.MortalityTableExportView.as_view(), name='mortality_export'),
    path('export/lapse/', views.LapseAssumptionExportView.as_view(), name='lapse_export'),
    path('export/expense/', views.ExpenseAssumptionExportView.as_view(), name='expense_export'),
    path('export/discount/', views.DiscountCurveExportView.as_view(), name='discount_export'),
    path('export/risk/', views.RiskAdjustmentExportView.as_view(), name='risk_export'),
    
    # Template Downloads
    path('template/<str:resource_type>/', views.TemplateDownloadView.as_view(), name='template_download'),
    
    # Validation Views
    path('validate/', views.DataValidationView.as_view(), name='validate'),
    path('validate/product-lines/', views.ProductLineValidationView.as_view(), name='product_line_validation'),
    path('validate/product-types/', views.ProductTypeValidationView.as_view(), name='product_type_validation'),
    path('validate/cohort-groups/', views.CohortGroupValidationView.as_view(), name='cohort_group_validation'),
    path('validate/contracts/', views.InsuranceContractValidationView.as_view(), name='contract_validation'),
    path('validate/mortality/', views.MortalityTableValidationView.as_view(), name='mortality_table_validation'),
    path('validate/lapse/', views.LapseAssumptionValidationView.as_view(), name='lapse_assumption_validation'),
    path('validate/expense/', views.ExpenseAssumptionValidationView.as_view(), name='expense_assumption_validation'),
    path('validate/discount/', views.DiscountCurveValidationView.as_view(), name='discount_curve_validation'),
    path('validate/risk/', views.RiskAdjustmentValidationView.as_view(), name='risk_adjustment_validation'),
]
