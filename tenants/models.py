from django.db import models
from django_tenants.models import TenantMixin, DomainMixin
import datetime


# Create your models here.
class Tenant(TenantMixin):
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    created_on = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)
    is_staging = models.BooleanField(default=False, help_text="If True, redirects dashboard to staging and hides main navigation")

    logo = models.ImageField(upload_to='logos/', blank=True, null=True)
    
    # Company branding color for Excel exports and reports
    company_color = models.CharField(
        max_length=7,
        default='#4F46E5',
        help_text="Company color in hex format (e.g., #4F46E5) used for Excel exports and reports"
    )
    
    # Fiscal year configuration
    fiscal_year_start_month = models.PositiveSmallIntegerField(
        default=1,
        help_text="Month when fiscal year starts (1=January, 12=December)"
    )
    fiscal_year_start_day = models.PositiveSmallIntegerField(
        default=1,
        help_text="Day of month when fiscal year starts"
    )
    
    # IFRS 17 Transition date
    ifrs17_transition_date = models.DateField(
      default=datetime.date(2023, 1, 1),
        help_text="Date when IFRS 17 transition occurred or will occur. Used for transition reports and calculations."
    )

    auto_create_schema = True

    def __str__(self):
        return self.name
    
    def get_fiscal_year_start(self, year):
        """
        Get the fiscal year start date for a given calendar year.
        """
        from datetime import date
        return date(year, self.fiscal_year_start_month, self.fiscal_year_start_day)
    
    def get_fiscal_year_for_date(self, target_date):
        """
        Determine which fiscal year a given date belongs to.
        Returns the fiscal year start date.
        """
        from datetime import date
        fiscal_start_this_year = date(target_date.year, self.fiscal_year_start_month, self.fiscal_year_start_day)
        
        if target_date >= fiscal_start_this_year:
            return fiscal_start_this_year
        else:
            # Date is before fiscal year start, so it belongs to previous fiscal year
            return date(target_date.year - 1, self.fiscal_year_start_month, self.fiscal_year_start_day)


class Domain(DomainMixin):
    def __str__(self):
        return self.domain
