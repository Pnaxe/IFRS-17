from django.contrib.auth.mixins import UserPassesTestMixin
from django.shortcuts import redirect
from django.contrib import messages


class NonAdminUserRequiredMixin(UserPassesTestMixin):
    """
    Mixin that restricts access to views for superusers and staff members.
    Redirects them to the admin panel instead.

    Usage:
        class SomeView(NonAdminUserRequiredMixin, TemplateView):
            template_name = "some_template.html"
    """

    def test_func(self):
        """
        Test if the user is neither a superuser nor staff member.
        Returns True if the user can access the view, False otherwise.
        """
        user = self.request.user
        return user.is_authenticated and not (user.is_superuser or user.is_staff)

    def handle_no_permission(self):
        """
        Redirect superusers and staff to the admin panel when they try to access
        a view protected by this mixin.
        """
        messages.warning(self.request, "You do not have permission to access this page.")
        return redirect('admin:index')
