from django.urls import path
from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.DashboardView.as_view(), name='index'),
    path('analytics/', views.DashboardAnalyticsView.as_view(), name='analytics'),
    # path('configurations/analytics/', views.ConfigurationsAnalyticsView.as_view(), name='configurations_analytics'),
    path('recent-activity/', views.RecentActivityView.as_view(), name='recent-activity'),
]