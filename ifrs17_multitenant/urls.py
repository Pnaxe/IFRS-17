"""
URL configuration for ifrs17_multitenant project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include

from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('accounts.urls', namespace='accounts')),

    path('core/dashboard/', include('dashboard.urls', namespace='dashboard')),  # Make dashboard the home page
    path('core/data-management/', include('insurance_contracts.urls', namespace="data_management")),
    path('core/assumptions/', include('assumptions.urls', namespace='assumptions')),  # Include the assumptions app URLs
    path('core/valuations/', include('valuations.urls', namespace="valuations")),  # Include the valuations app URLs
    path('core/configurations/', include('configurations.urls', namespace="configurations")),  # Include the configurations app URLs
    path('core/reports/', include('reports.urls', namespace="views")),  # Include the reports app URLs
    path('core/staging/', include('staging.urls', namespace="staging")),  # Include the staging app URLs


]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
