import logging

from django.conf import settings
from django.contrib.auth.views import LoginView
from django.urls import reverse_lazy
from django.views.generic import TemplateView, FormView

from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.contrib.auth.forms import UserCreationForm
from django.contrib import messages

# loggger
logger = logging.getLogger(__name__)

# Create your views here.
class IndexView(TemplateView):
    template_name = 'pages/index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context


class CustomLoginView(LoginView):
    """
    Custom login view that extends Django's built-in AuthLoginView
    with custom template and redirect options.
    """
    template_name = 'pages/accounts/login.html'
    redirect_authenticated_user = True

    def get_success_url(self):
        """
        Override to return the URL to redirect to after successful login.
        Prioritizes:
        1. 'next' parameter in the request
        2. LOGIN_REDIRECT_URL from settings
        3. Fall back to the dashboard URL
        """
        next_url = self.request.GET.get('next')
        if next_url:
            return next_url

        # Use hardcoded URL path instead of reverse_lazy to avoid the DisallowedRedirect issue
        return '/core/dashboard/'

    def form_invalid(self, form):
        """Handle invalid form submission."""
        # log forms errors
        logger.error(form.errors)
        return render(self.request, 'partials/accounts/login/form.html', {'form': form})


    def form_valid(self, form):
        """Handle successful form submission."""
        # Perform the login
        super().form_valid(form)

        # Check if this is an HTMX request
        if self.request.headers.get('HX-Request'):
            # For HTMX requests, redirect using HX-Redirect header
            response = HttpResponse()
            response['HX-Redirect'] = self.get_success_url()
            return response

        # For regular requests, use the standard redirect
        return redirect(self.get_success_url())


class RegisterView(FormView):
    """
    View for user registration. In this application, registration is disabled
    and users are directed to contact an administrator instead.
    """
    template_name = 'pages/accounts/register.html'
    form_class = UserCreationForm
    success_url = reverse_lazy('accounts:login')
    
    def get(self, request, *args, **kwargs):
        # For now, just display a message that registration is admin-controlled
        messages.info(request, "User registration is controlled by administrators. Please contact your administrator to request an account.")
        return redirect('accounts:login')
