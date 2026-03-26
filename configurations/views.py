from django.shortcuts import render, redirect
from django.views import View


# Create your views here.
class ConfigurationsIndexView(View):
    def get(self, request):
        return redirect('configurations:dashboard')

class ConfigurationsDashboardView(View):
    def get(self, request):
        return render(request, 'pages/core/configurations/dashboard.html')
