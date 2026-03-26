from django.urls import path, include
from . import views

app_name = 'configurations'
urlpatterns = [
    path('', views.DashboardView.as_view(), name='dashboard'),  # Include the valuations app URLs
]