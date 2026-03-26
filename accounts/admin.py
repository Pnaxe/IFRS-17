from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _

from .models import (
    User, UserType, Department, Permission, Role,
    LoginSession, UserSecurityQuestion, TwoFactorMethod,
    UserAgreement, UserDelegate
)

# Register your models here.

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        (_("Personal info"), {"fields": ("first_name", "last_name", "email", "phone_number", "secondary_email")}),
        (_("Employment info"), {"fields": ("employee_id", "job_title", "department", "role", "user_type")}),
        (_("Tenant info"), {"fields": ("tenant",)}),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "is_locked",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
        (_("Security settings"), {"fields": ("requires_2fa", "is_2fa_enabled", "must_change_password", "allowed_ip_ranges")}),
        (_("Access hours"), {"fields": ("access_hours_start", "access_hours_end")}),
        (_("Preferences"), {"fields": ("language_preference", "date_format_preference")}),
        (_("Important dates"), {"fields": ("last_login", "date_joined", "password_changed_at", "last_password_reset")}),
    )
    list_display = ("username", "email", "first_name", "last_name", "is_staff", "is_locked", "tenant")
    list_filter = ("is_staff", "is_superuser", "is_active", "is_locked", "tenant", "role", "user_type")
    search_fields = ("username", "first_name", "last_name", "email", "employee_id")
    ordering = ("first_name",'last_name', 'email')
    add_fieldsets = (
        (None,{"classes": ("wide",),"fields": ("username", "password1", "password2"),}),
         (_("Personal info"), {"fields": ("first_name", "last_name", "email", "phone_number", "secondary_email")}),
         (_("Employment info"), {"fields": ("employee_id", "job_title", "department", "role", "user_type")}),
         (_("Tenant info"), {"fields": ("tenant",)}),

    )



@admin.register(UserType)
class UserTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'description')
    search_fields = ('name', 'description')


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'parent', 'manager', 'tenant', 'is_active')
    list_filter = ('is_active', 'tenant')
    search_fields = ('name', 'code')


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'module', 'category')
    list_filter = ('module', 'category')
    search_fields = ('code', 'name', 'description')


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ('name', 'role_type', 'tenant', 'is_system_role', 'is_active')
    list_filter = ('role_type', 'is_system_role', 'is_active', 'tenant')
    search_fields = ('name', 'description')
    filter_horizontal = ('permissions',)


@admin.register(LoginSession)
class LoginSessionAdmin(admin.ModelAdmin):
    list_display = ('user', 'login_time', 'logout_time', 'ip_address', 'is_active')
    list_filter = ('is_active', 'login_time')
    search_fields = ('user__username', 'ip_address', 'device_type')
    readonly_fields = ('user', 'session_key', 'login_time', 'ip_address', 'user_agent', 'device_type', 'location_data')


@admin.register(UserSecurityQuestion)
class UserSecurityQuestionAdmin(admin.ModelAdmin):
    list_display = ('user', 'question')
    search_fields = ('user__username', 'question')
    readonly_fields = ('answer_hash',)


@admin.register(TwoFactorMethod)
class TwoFactorMethodAdmin(admin.ModelAdmin):
    list_display = ('user', 'method_type', 'is_primary', 'is_active', 'last_used')
    list_filter = ('method_type', 'is_primary', 'is_active')
    search_fields = ('user__username', 'phone_number', 'email', 'app_device_name')
    readonly_fields = ('secret_key', 'backup_codes')


@admin.register(UserAgreement)
class UserAgreementAdmin(admin.ModelAdmin):
    list_display = ('user', 'agreement_type', 'version', 'accepted_at', 'ip_address')
    list_filter = ('agreement_type', 'version', 'accepted_at')
    search_fields = ('user__username', 'ip_address')

    readonly_fields = ('user', 'agreement_type', 'version', 'accepted_at', 'ip_address', 'acceptance_method')


@admin.register(UserDelegate)
class UserDelegateAdmin(admin.ModelAdmin):
    list_display = ('user', 'delegate', 'start_date', 'end_date', 'is_active')
    list_filter = ('is_active', 'start_date', 'end_date', 'include_approvals', 'include_reporting', 'include_data_access')
    search_fields = ('user__username', 'delegate__username', 'reason')
    readonly_fields = ('created_at', 'created_by')
