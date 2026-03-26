from django.urls import path
from . import views

app_name = 'assumptions'

urlpatterns = [
    # Dashboard
    path('', views.AssumptionIndexView.as_view(), name='index'),
    path('dashboard/', views.AssumptionDashboardView.as_view(), name='dashboard'),

    # Assumption Sets
    path('assumption-sets/', views.AssumptionSetTemplateView.as_view(), name='assumption-sets'),
    path('assumption-sets/list/', views.AssumptionSetListView.as_view(), name='assumption-sets-list'),
    path('assumption-sets/<uuid:pk>/', views.AssumptionSetDetailView.as_view(), name='assumption-set-detail'),
    path('assumption-sets/create/', views.AssumptionSetCreateView.as_view(), name='assumption-set-create'),
    path('assumption-sets/<uuid:pk>/update/', views.AssumptionSetUpdateView.as_view(), name='assumption-set-update'),
    
    # Mortality Tables
    path('mortality-tables/', views.MortalityTableTemplateView.as_view(), name='mortality-tables'),
    path('mortality-tables/list/', views.MortalityTableListView.as_view(), name='mortality-table-list'),
    path('mortality-tables/<uuid:pk>/', views.MortalityTableDetailView.as_view(), name='mortality-table-detail'),
    path('mortality-tables/create/', views.MortalityTableCreateView.as_view(), name='mortality-table-create'),
    path('mortality-tables/<uuid:pk>/update/', views.MortalityTableUpdateView.as_view(), name='mortality-table-update'),
    
    # Lapse Tables
    path('lapse-tables/', views.LapseAssumptionTemplateView.as_view(), name='lapse-tables'),
    path('lapse-tables/list/', views.LapseAssumptionListView.as_view(), name='lapse-table-list'),
    path('lapse-tables/<uuid:pk>/', views.LapseAssumptionDetailView.as_view(), name='lapse-table-detail'),
    path('lapse-tables/create/', views.LapseAssumptionCreateView.as_view(), name='lapse-table-create'),
    path('lapse-tables/<uuid:pk>/update/', views.LapseAssumptionUpdateView.as_view(), name='lapse-table-update'),
    
    # Discount Curves
    path('discount-curves/', views.DiscountCurveTemplateView.as_view(), name='discount-curves'),
    path('discount-curves/list/', views.DiscountCurveListView.as_view(), name='discount-rate-curve-list'),
    path('discount-curves/<uuid:pk>/', views.DiscountCurveDetailView.as_view(), name='discount-curve-detail'),
    path('discount-curves/create/', views.DiscountCurveCreateView.as_view(), name='discount-curve-create'),
    path('discount-curves/<uuid:pk>/update/', views.DiscountCurveUpdateView.as_view(), name='discount-curve-update'),
    
    # Risk Adjustment Methods
    path('risk-adjustments/', views.RiskAdjustmentMethodTemplateView.as_view(), name='risk-adjustments'),
    path('risk-adjustments/list/', views.RiskAdjustmentMethodListView.as_view(), name='risk-adjustment-method-list'),
    path('risk-adjustments/<uuid:pk>/', views.RiskAdjustmentMethodDetailView.as_view(), name='risk-adjustment-detail'),
    path('risk-adjustments/create/', views.RiskAdjustmentMethodCreateView.as_view(), name='risk-adjustment-create'),
    path('risk-adjustments/<uuid:pk>/update/', views.RiskAdjustmentMethodUpdateView.as_view(), name='risk-adjustment-update'),
    
    # Expense Assumptions
    path('expense-assumptions/', views.ExpenseAssumptionTemplateView.as_view(), name='expense-assumptions'),
    path('expense-assumptions/list/', views.ExpenseAssumptionListView.as_view(), name='expense-assumption-list'),
    path('expense-assumptions/<uuid:pk>/', views.ExpenseAssumptionDetailView.as_view(), name='expense-assumption-detail'),
    path('expense-assumptions/create/', views.ExpenseAssumptionCreateView.as_view(), name='expense-assumption-create'),
    path('expense-assumptions/<uuid:pk>/update/', views.ExpenseAssumptionUpdateView.as_view(), name='expense-assumption-update'),
    
    # Expense Rates
    path('expense-assumptions/<uuid:expense_assumption_pk>/rates/create/', views.ExpenseRateCreateView.as_view(), name='expense-rate-create'),
    path('expense-rates/<uuid:pk>/update/', views.ExpenseRateUpdateView.as_view(), name='expense-rate-update'),
    path('expense-rates/<uuid:pk>/delete/', views.ExpenseRateDeleteView.as_view(), name='expense-rate-delete'),
    
    # Risk Free Yield Curves
    path('yield-curves/', views.RiskFreeYieldCurveTemplateView.as_view(), name='yield-curves'),
    path('yield-curves/list/', views.RiskFreeYieldCurveListView.as_view(), name='risk-free-yield-curve-list'),
    path('yield-curves/<uuid:pk>/', views.RiskFreeYieldCurveDetailView.as_view(), name='yield-curve-detail'),
    path('yield-curves/create/', views.RiskFreeYieldCurveCreateView.as_view(), name='yield-curve-create'),
    path('yield-curves/<uuid:pk>/update/', views.RiskFreeYieldCurveUpdateView.as_view(), name='yield-curve-update'),
    
    # Credit Spreads
    path('credit-spreads/', views.CreditSpreadTemplateView.as_view(), name='credit-spreads'),
    path('credit-spreads/list/', views.CreditSpreadListView.as_view(), name='credit-spread-list'),
    path('credit-spreads/<uuid:pk>/', views.CreditSpreadDetailView.as_view(), name='credit-spread-detail'),
    path('credit-spreads/create/', views.CreditSpreadCreateView.as_view(), name='credit-spread-create'),
    path('credit-spreads/<uuid:pk>/update/', views.CreditSpreadUpdateView.as_view(), name='credit-spread-update'),
    
    # Equity Market Indices
    path('equity-indices/', views.EquityMarketIndexTemplateView.as_view(), name='equity-indices'),
    path('equity-indices/list/', views.EquityMarketIndexListView.as_view(), name='equity-market-index-list'),
    path('equity-indices/<uuid:pk>/', views.EquityMarketIndexDetailView.as_view(), name='equity-index-detail'),
    path('equity-indices/create/', views.EquityMarketIndexCreateView.as_view(), name='equity-index-create'),
    path('equity-indices/<uuid:pk>/update/', views.EquityMarketIndexUpdateView.as_view(), name='equity-index-update'),
    
    # Volatility Surfaces
    path('volatility-surfaces/', views.VolatilitySurfaceTemplateView.as_view(), name='volatility-surfaces'),
    path('volatility-surfaces/list/', views.VolatilitySurfaceListView.as_view(), name='volatility-surface-list'),
    path('volatility-surfaces/<uuid:pk>/', views.VolatilitySurfaceDetailView.as_view(), name='volatility-surface-detail'),
    path('volatility-surfaces/create/', views.VolatilitySurfaceCreateView.as_view(), name='volatility-surface-create'),
    path('volatility-surfaces/<uuid:pk>/update/', views.VolatilitySurfaceUpdateView.as_view(), name='volatility-surface-update'),
    
    # Exchange Rates
    path('exchange-rates/', views.ExchangeRateTemplateView.as_view(), name='exchange-rates'),
    path('exchange-rates/list/', views.ExchangeRateListView.as_view(), name='exchange-rate-list'),
    path('exchange-rates/<uuid:pk>/', views.ExchangeRateDetailView.as_view(), name='exchange-rate-detail'),
    path('exchange-rates/create/', views.ExchangeRateCreateView.as_view(), name='exchange-rate-create'),
    path('exchange-rates/<uuid:pk>/update/', views.ExchangeRateUpdateView.as_view(), name='exchange-rate-update'),
]