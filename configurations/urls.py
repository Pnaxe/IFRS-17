from django.urls import path

from configurations import views

app_name = "configurations"
urlpatterns = [
    path('', views.ConfigurationsIndexView.as_view(), name='index'),
    path('dashboard/', views.ConfigurationsDashboardView.as_view(), name='dashboard'),
]