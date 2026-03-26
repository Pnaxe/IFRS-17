from django.urls import path

from reports import views


app_name = "reports"
urlpatterns = [
    path('',views.ReportsIndexView.as_view(), name='index'),
    path('dashboard/', views.ReportsDashboardView.as_view(), name='dashboard'),

    # Financial Statements
    path('balance-sheets/', views.BalanceSheetListView.as_view(), name='balance_sheets'),
    path('balance-sheet/', views.BalanceSheetView.as_view(), name='balance_sheet'),
    path('income-statements/', views.IncomeStatementListView.as_view(), name='income_statements'),
    path('income-statement/', views.IncomeStatementView.as_view(), name='income_statement'),
    path('cash-flow-statements/', views.CashFlowStatementListView.as_view(), name='cash_flow_statements'),

    # Chart of Accounts
    path('chart-of-accounts/', views.ChartOfAccountsTemplateView.as_view(), name='chart_of_accounts'),
    path('chart-of-accounts/list/', views.ChartOfAccountsListView.as_view(), name='chart_of_accounts_list'),
    path('chart-of-accounts/create/', views.ChartOfAccountsCreateView.as_view(), name='chart_of_accounts_create'),
    path('chart-of-accounts/<uuid:pk>/', views.ChartOfAccountsDetailView.as_view(), name='chart_of_accounts_detail'),
    path('chart-of-accounts/<uuid:pk>/update/', views.ChartOfAccountsUpdateView.as_view(),
         name='chart_of_accounts_update'),

    # Journal Entries
    path('journal-entries/', views.JournalEntriesTemplateView.as_view(), name='journal_entries'),
    path('journal-entries/list/', views.JournalEntriesListView.as_view(), name='journal_entries_list'),
    path('journal-entries/create/', views.JournalEntriesCreateView.as_view(), name='journal_entries_create'),
    path('journal-entries/<uuid:pk>/', views.JournalEntriesDetailView.as_view(), name='journal_entries_detail'),
    path('journal-entries/<uuid:pk>/update/', views.JournalEntriesUpdateView.as_view(), name='journal_entries_update'),
    path('journal-entries/<uuid:pk>/post/', views.post_journal_entry, name='journal_entries_post'),
    path('journal-entries/<uuid:pk>/approve/', views.approve_journal_entry, name='journal_entries_approve'),

    path('statement-of-financial-position/', views.StatementOfFinancialPositionView.as_view(),
         name='statement-of-financial-position'),
    path('statement-of-financial-position-reinsurer/', views.StatementOfFinancialPositionReinsurerView.as_view(),
         name='statement-of-financial-position-reinsurer'),
    path('statement-of-comprehensive-income/', views.StatementOfComprehensiveIncomeView.as_view(),
         name='statement-of-comprehensive-income'),
    path('statement-of-comprehensive-income-reinsurer/', views.StatementOfComprehensiveIncomeReinsurerView.as_view(),
         name='statement-of-comprehensive-income-reinsurer'),
    path('disclosure-notes/', views.DisclosureNotesView.as_view(), name='disclosure-notes'),
    path('reconciliation/', views.ReconciliationView.as_view(), name='reconciliation_reports'),
    path('reconciliation-reinsurer/', views.ReconciliationReinsurerView.as_view(), name='reconciliation-reinsurer'),
    path('transition-reports/', views.TransitionReportsView.as_view(), name='transition_reports'),
    path('transition-reports/export/', views.export_transition_reports_excel, name='transition_reports_export'),
    path('transition-reports/export/pdf/', views.export_transition_reports_pdf, name='transition_reports_export_pdf'),
    path('transition-reports/generate/', views.execute_ifrs17_transition, name='transition_reports_generate'),
    path('transition-reports-reinsurer/', views.TransitionReportsReinsurerView.as_view(),
         name='transition-reports-reinsurer'),

]