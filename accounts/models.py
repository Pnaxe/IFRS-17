import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone


class UserType(models.Model):
    """
    User types to categorize users (e.g., Employee, Contractor, Regulator, Auditor)
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = 'User Type'
        verbose_name_plural = 'User Types'


class Department(models.Model):
    """
    Organization departments
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)
    parent = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='child_departments')
    manager = models.ForeignKey('User', on_delete=models.SET_NULL, null=True, blank=True, related_name='managed_departments')
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.CASCADE, related_name='departments')
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

    class Meta:
        unique_together = ('name', 'tenant')


class Permission(models.Model):
    """
    Custom permissions for IFRS17 system to control specific actions
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    module = models.CharField(max_length=100, help_text="System module this permission applies to")

    # Permission categories
    VIEW = 'VIEW'
    EDIT = 'EDIT'
    CREATE = 'CREATE'
    DELETE = 'DELETE'
    APPROVE = 'APPROVE'
    EXPORT = 'EXPORT'
    ADMIN = 'ADMIN'

    CATEGORY_CHOICES = [
        (VIEW, 'View'),
        (EDIT, 'Edit'),
        (CREATE, 'Create'),
        (DELETE, 'Delete'),
        (APPROVE, 'Approve'),
        (EXPORT, 'Export'),
        (ADMIN, 'Administration')
    ]

    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)

    def __str__(self):
        return f"{self.name} ({self.code})"

    class Meta:
        ordering = ['module', 'category', 'code']


class Role(models.Model):
    """
    Enhanced Role model with permissions and hierarchy
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.CASCADE, null=True, blank=True, related_name='roles')
    name = models.CharField(max_length=50)
    description = models.TextField(blank=True)
    permissions = models.ManyToManyField(Permission, blank=True, related_name='roles')
    is_system_role = models.BooleanField(default=False, help_text="System roles cannot be modified or deleted")
    parent_role = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='child_roles')

    # IFRS17-specific role types
    ROLE_TYPES = [
        ('ACTUARY', 'Actuary'),
        ('FINANCE', 'Finance'),
        ('AUDITOR', 'Auditor'),
        ('RISK', 'Risk Management'),
        ('COMPLIANCE', 'Compliance'),
        ('IT', 'IT Admin'),
        ('EXECUTIVE', 'Executive'),
        ('REGULATOR', 'Regulator'),
        ('STANDARD', 'Standard User')
    ]

    role_type = models.CharField(max_length=20, choices=ROLE_TYPES, default='STANDARD')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name.upper()

    class Meta:
        verbose_name = 'Role'
        verbose_name_plural = 'Roles'
        unique_together = ('name', 'tenant')


class User(AbstractUser):
    """
    Enhanced User model with additional fields for enterprise applications
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        'tenants.Tenant',
        on_delete=models.CASCADE,
        related_name='users',
        null=True,
        blank=True
    )
    # Enhanced user profile information
    employee_id = models.CharField(max_length=50, blank=True, null=True)
    job_title = models.CharField(max_length=100, blank=True)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name='employees')
    role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True, related_name='users')
    user_type = models.ForeignKey(UserType, on_delete=models.SET_NULL, null=True, blank=True)

    # Contact information
    phone_regex = RegexValidator(
        regex=r'^\+?1?\d{9,15}$',
        message="Phone number must be entered in the format: '+999999999'. Up to 15 digits allowed."
    )
    phone_number = models.CharField(validators=[phone_regex], max_length=17, blank=True)
    secondary_email = models.EmailField(blank=True)

    # Account status and security
    is_locked = models.BooleanField(default=False)
    must_change_password = models.BooleanField(default=True)
    password_changed_at = models.DateTimeField(null=True, blank=True)
    last_login_attempt = models.DateTimeField(null=True, blank=True)
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)

    # Account Settings
    requires_2fa = models.BooleanField(default=False, verbose_name='Requires Two-Factor Authentication')
    is_2fa_enabled = models.BooleanField(default=False, verbose_name='Two-Factor Authentication Enabled')

    # Additional profile settings
    language_preference = models.CharField(
        max_length=10,
        choices=settings.LANGUAGES,
        default=settings.LANGUAGE_CODE
    )
    date_format_preference = models.CharField(max_length=20, default='YYYY-MM-DD')

    # Access control
    allowed_ip_ranges = models.JSONField(default=list, blank=True, null=True)
    access_hours_start = models.TimeField(null=True, blank=True)
    access_hours_end = models.TimeField(null=True, blank=True)

    # Audit information
    created_by = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='created_users')
    last_password_reset = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'

    def __str__(self):
        return f"{self.get_full_name()} ({self.username})"

    def lock_account(self):
        """Lock a user account after too many failed login attempts"""
        self.is_locked = True
        self.save(update_fields=['is_locked'])

    def record_login_attempt(self, success):
        """Record login attempt and handle failed attempts"""
        self.last_login_attempt = timezone.now()

        if not success:
            self.failed_login_attempts += 1
            if self.failed_login_attempts >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
                self.lock_account()
        else:
            self.failed_login_attempts = 0

        self.save(update_fields=['last_login_attempt', 'failed_login_attempts'])

    def password_expiry_date(self):
        """Return the date when the user's password expires"""
        if not self.password_changed_at:
            return None

        return self.password_changed_at + timedelta(days=settings.PASSWORD_EXPIRY_DAYS)

    def is_password_expired(self):
        """Check if the user's password has expired"""
        expiry_date = self.password_expiry_date()
        if not expiry_date:
            return True

        return timezone.now() > expiry_date

    def has_permission(self, permission_code):
        """Check if user has a specific permission through their role"""
        if not self.role:
            return False

        return self.role.permissions.filter(code=permission_code).exists()


class LoginSession(models.Model):
    """
    Track user login sessions for security and compliance
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='login_sessions')
    session_key = models.CharField(max_length=40, blank=True, null=True)
    login_time = models.DateTimeField(auto_now_add=True)
    logout_time = models.DateTimeField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    device_type = models.CharField(max_length=50, blank=True)
    is_active = models.BooleanField(default=True)
    location_data = models.JSONField(null=True, blank=True)

    def __str__(self):
        return f"{self.user.username} - {self.login_time}"

    class Meta:
        ordering = ['-login_time']


class UserSecurityQuestion(models.Model):
    """
    Security questions for password recovery
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='security_questions')
    question = models.CharField(max_length=255)
    answer_hash = models.CharField(max_length=255)  # Store hashed answer only

    def __str__(self):
        return f"Security Question for {self.user.username}"

    class Meta:
        verbose_name = 'Security Question'
        verbose_name_plural = 'Security Questions'


class TwoFactorMethod(models.Model):
    """
    Two-factor authentication methods for a user
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='two_factor_methods')

    METHOD_CHOICES = [
        ('SMS', 'SMS Text Message'),
        ('EMAIL', 'Email'),
        ('APP', 'Authenticator App'),
        ('HARDWARE', 'Hardware Token')
    ]

    method_type = models.CharField(max_length=20, choices=METHOD_CHOICES)
    phone_number = models.CharField(max_length=17, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    app_device_name = models.CharField(max_length=100, blank=True, null=True)
    secret_key = models.CharField(max_length=255, blank=True, null=True)  # For TOTP apps
    backup_codes = models.JSONField(default=list, blank=True, null=True)
    is_primary = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    last_used = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.get_method_type_display()} for {self.user.username}"

    class Meta:
        verbose_name = '2FA Method'
        verbose_name_plural = '2FA Methods'


class UserAgreement(models.Model):
    """
    Track user acceptance of terms, privacy policies, etc.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='agreements')

    AGREEMENT_TYPES = [
        ('TERMS', 'Terms of Service'),
        ('PRIVACY', 'Privacy Policy'),
        ('DATA_PROCESSING', 'Data Processing Agreement'),
        ('CONFIDENTIALITY', 'Confidentiality Agreement'),
        ('ACCEPTABLE_USE', 'Acceptable Use Policy')
    ]

    agreement_type = models.CharField(max_length=20, choices=AGREEMENT_TYPES)
    version = models.CharField(max_length=20)
    accepted_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    acceptance_method = models.CharField(max_length=50, default='web_form')

    def __str__(self):
        return f"{self.get_agreement_type_display()} v{self.version} - {self.user.username}"

    class Meta:
        unique_together = ('user', 'agreement_type', 'version')


class UserDelegate(models.Model):
    """
    User delegation for approvals and access during absence
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='delegated_to')
    delegate = models.ForeignKey(User, on_delete=models.CASCADE, related_name='delegated_from')
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)
    reason = models.TextField()

    # Options for delegation
    include_approvals = models.BooleanField(default=True)
    include_reporting = models.BooleanField(default=True)
    include_data_access = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='created_delegations')

    def __str__(self):
        return f"Delegation from {self.user.username} to {self.delegate.username}"

    class Meta:
        verbose_name = 'User Delegation'
        verbose_name_plural = 'User Delegations'
