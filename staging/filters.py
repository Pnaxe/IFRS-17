"""
Django Filter classes for staging models
Provides filtering and sorting capabilities for list views
"""

import django_filters
from django import forms
from django.db.models import Q

from .models import (
    ValuationPeriod,
    IFRS4Balances,
    LineOfBusiness,
    Currency,
    ExchangeRate,
    StagingImportSession,
    RawContract,
    RawClaim,
    RawPremium,
    RawDataImport
)


class ValuationPeriodFilter(django_filters.FilterSet):
    """Filter for ValuationPeriod list view"""
    
    # Search across multiple fields
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search',
        widget=forms.TextInput
    )
    
    # Year filter
    year = django_filters.NumberFilter(
        field_name='year',
        lookup_expr='exact',
        widget=forms.NumberInput
    )
    
    # Quarter filter
    quarter = django_filters.ChoiceFilter(
        field_name='quarter',
        choices=[('', 'All Quarters')] + [(str(i), f'Q{i}') for i in range(1, 5)],
        method='filter_quarter_month',
        widget=forms.Select
    )
    
    # Month filter
    month = django_filters.ChoiceFilter(
        field_name='month',
        choices=[('', 'All Months')] + [(str(i), f'{i:02d} - {["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][i-1]}') for i in range(1, 13)],
        method='filter_quarter_month',
        widget=forms.Select
    )
    
    def filter_quarter_month(self, queryset, name, value):
        """Convert string to integer for quarter/month filtering"""
        if value:
            try:
                int_value = int(value)
                return queryset.filter(**{name: int_value})
            except (ValueError, TypeError):
                return queryset
        return queryset
    
    # Status filter
    status = django_filters.ChoiceFilter(
        choices=ValuationPeriod._meta.get_field('status').choices,
        widget=forms.Select
    )
    
    # Active filter
    is_active = django_filters.ChoiceFilter(
        field_name='is_active',
        choices=[('', 'All'), ('True', 'Active'), ('False', 'Inactive')],
        method='filter_boolean',
        widget=forms.Select
    )
    
    # Year-end filter
    is_year_end = django_filters.ChoiceFilter(
        field_name='is_year_end',
        choices=[('', 'All'), ('True', 'Year-End'), ('False', 'Regular')],
        method='filter_boolean',
        widget=forms.Select
    )
    
    def filter_boolean(self, queryset, name, value):
        """Convert string boolean to actual boolean for filtering"""
        if value == 'True':
            return queryset.filter(**{name: True})
        elif value == 'False':
            return queryset.filter(**{name: False})
        return queryset
    
    # Date range filters
    period_start__gte = django_filters.DateFilter(
        field_name='period_start',
        lookup_expr='gte',
        label='Period Start From',
        widget=forms.DateInput(attrs={'type': 'date'})
    )
    
    period_start__lte = django_filters.DateFilter(
        field_name='period_start',
        lookup_expr='lte',
        label='Period Start To',
        widget=forms.DateInput(attrs={'type': 'date'})
    )
    
    # Ordering
    o = django_filters.OrderingFilter(
        fields=(
            ('year', 'year'),
            ('quarter', 'quarter'),
            ('month', 'month'),
            ('period_start', 'period_start'),
            ('period_end', 'period_end'),
            ('status', 'status'),
            ('created_at', 'created_at'),
        ),
        field_labels={
            'year': 'Year',
            'quarter': 'Quarter',
            'month': 'Month',
            'period_start': 'Period Start',
            'period_end': 'Period End',
            'status': 'Status',
            'created_at': 'Created Date',
        },
        widget=forms.Select
    )
    
    def filter_search(self, queryset, name, value):
        """Custom search filter across multiple fields"""
        if value:
            return queryset.filter(
                Q(year__icontains=value) |
                Q(quarter__icontains=value) |
                Q(month__icontains=value) |
                Q(status__icontains=value)
            )
        return queryset
    
    class Meta:
        model = ValuationPeriod
        fields = ['year', 'quarter', 'month', 'status', 'is_active', 'is_year_end']


class IFRS4BalancesFilter(django_filters.FilterSet):
    """Filter for IFRS4Balances list view"""
    
    # Search across multiple fields
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search',
        widget=forms.TextInput
    )
    
    # Valuation period filter
    valuation_period = django_filters.ModelChoiceFilter(
        queryset=ValuationPeriod.objects.all(),
        widget=forms.Select,
        empty_label='All Periods'
    )
    
    # Line of business filter
    line_of_business = django_filters.ModelChoiceFilter(
        queryset=LineOfBusiness.objects.filter(is_active=True),
        widget=forms.Select,
        empty_label='All Lines of Business'
    )
    
    # Currency filter
    currency = django_filters.ModelChoiceFilter(
        queryset=Currency.objects.all(),
        widget=forms.Select,
        empty_label='All Currencies'
    )
    
    # Active filter
    is_active = django_filters.ChoiceFilter(
        field_name='is_active',
        choices=[('', 'All'), ('True', 'Active'), ('False', 'Inactive')],
        method='filter_boolean',
        widget=forms.Select
    )
    
    def filter_boolean(self, queryset, name, value):
        """Convert string boolean to actual boolean for filtering"""
        if value == 'True':
            return queryset.filter(**{name: True})
        elif value == 'False':
            return queryset.filter(**{name: False})
        return queryset
    
    # Amount range filters
    gross_written_premium__gte = django_filters.NumberFilter(
        field_name='gross_written_premium',
        lookup_expr='gte',
        label='GWP Min',
        widget=forms.NumberInput
    )
    
    gross_written_premium__lte = django_filters.NumberFilter(
        field_name='gross_written_premium',
        lookup_expr='lte',
        label='GWP Max',
        widget=forms.NumberInput
    )
    
    # Ordering
    o = django_filters.OrderingFilter(
        fields=(
            ('valuation_period__year', 'period_year'),
            ('valuation_period__quarter', 'period_quarter'),
            ('line_of_business__name', 'lob'),
            ('gross_written_premium', 'gwp'),
            ('unearned_premium_reserve', 'upr'),
            ('outstanding_claims_reserve', 'ocr'),
            ('ibnr_reserve', 'ibnr'),
            ('created_at', 'created_at'),
        ),
        field_labels={
            'valuation_period__year': 'Period Year',
            'valuation_period__quarter': 'Period Quarter',
            'line_of_business__name': 'Line of Business',
            'gross_written_premium': 'Gross Written Premium',
            'unearned_premium_reserve': 'UPR',
            'outstanding_claims_reserve': 'OCR',
            'ibnr_reserve': 'IBNR',
            'created_at': 'Created Date',
        },
        widget=forms.Select
    )
    
    def filter_search(self, queryset, name, value):
        """Custom search filter across multiple fields"""
        if value:
            return queryset.filter(
                Q(line_of_business__name__icontains=value) |
                Q(line_of_business__code__icontains=value) |
                Q(valuation_period__year__icontains=value) |
                Q(currency__code__icontains=value) |
                Q(currency__name__icontains=value)
            )
        return queryset
    
    class Meta:
        model = IFRS4Balances
        fields = ['valuation_period', 'line_of_business', 'currency', 'is_active']


class LineOfBusinessFilter(django_filters.FilterSet):
    """Filter for LineOfBusiness list view"""
    
    # Search filter
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search',
        widget=forms.TextInput
    )
    
    # Active filter
    is_active = django_filters.ChoiceFilter(
        field_name='is_active',
        choices=[('', 'All'), ('True', 'Active'), ('False', 'Inactive')],
        method='filter_boolean',
        widget=forms.Select
    )
    
    def filter_boolean(self, queryset, name, value):
        """Convert string boolean to actual boolean for filtering"""
        if value == 'True':
            return queryset.filter(**{name: True})
        elif value == 'False':
            return queryset.filter(**{name: False})
        return queryset
    
    # Ordering
    o = django_filters.OrderingFilter(
        fields=(
            ('code', 'code'),
            ('name', 'name'),
            ('zicarp_risk_margin', 'risk_margin'),
            ('created_at', 'created_at'),
        ),
        field_labels={
            'code': 'Code',
            'name': 'Name',
            'zicarp_risk_margin': 'Risk Margin',
            'created_at': 'Created Date',
        },
        widget=forms.Select
    )
    
    def filter_search(self, queryset, name, value):
        """Custom search filter"""
        if value:
            return queryset.filter(
                Q(code__icontains=value) |
                Q(name__icontains=value)
            )
        return queryset
    
    class Meta:
        model = LineOfBusiness
        fields = ['is_active']


class CurrencyFilter(django_filters.FilterSet):
    """Filter for Currency list view"""
    
    # Search filter
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search',
        widget=forms.TextInput
    )
    
    # Base currency filter
    is_base_currency = django_filters.ChoiceFilter(
        field_name='is_base_currency',
        choices=[('', 'All'), ('True', 'Base Currency'), ('False', 'Not Base')],
        method='filter_boolean',
        widget=forms.Select
    )
    
    # Presentation currency filter
    is_presentation_currency = django_filters.ChoiceFilter(
        field_name='is_presentation_currency',
        choices=[('', 'All'), ('True', 'Presentation Currency'), ('False', 'Not Presentation')],
        method='filter_boolean',
        widget=forms.Select
    )
    
    # Active filter
    is_active = django_filters.ChoiceFilter(
        field_name='is_active',
        choices=[('', 'All'), ('True', 'Active'), ('False', 'Inactive')],
        method='filter_boolean',
        widget=forms.Select
    )
    
    def filter_boolean(self, queryset, name, value):
        """Convert string boolean to actual boolean for filtering"""
        if value == 'True':
            return queryset.filter(**{name: True})
        elif value == 'False':
            return queryset.filter(**{name: False})
        return queryset
    
    # Ordering
    o = django_filters.OrderingFilter(
        fields=(
            ('code', 'code'),
            ('name', 'name'),
            ('country', 'country'),
            ('is_base_currency', 'is_base'),
            ('is_presentation_currency', 'is_presentation'),
        ),
        field_labels={
            'code': 'Code',
            'name': 'Name',
            'country': 'Country',
            'is_base_currency': 'Base Currency',
            'is_presentation_currency': 'Presentation Currency',
        },
        widget=forms.Select
    )
    
    def filter_search(self, queryset, name, value):
        """Custom search filter"""
        if value:
            return queryset.filter(
                Q(code__icontains=value) |
                Q(name__icontains=value) |
                Q(country__icontains=value) |
                Q(symbol__icontains=value)
            )
        return queryset
    
    class Meta:
        model = Currency
        fields = ['is_base_currency', 'is_presentation_currency', 'is_active']


class ExchangeRateFilter(django_filters.FilterSet):
    """Filter for ExchangeRate list view"""
    
    # Search filter
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search',
        widget=forms.TextInput
    )
    
    # Valuation period filter
    valuation_period = django_filters.ModelChoiceFilter(
        queryset=ValuationPeriod.objects.all(),
        widget=forms.Select,
        empty_label='All Periods'
    )
    
    # From currency filter
    from_currency = django_filters.ModelChoiceFilter(
        queryset=Currency.objects.all(),
        widget=forms.Select,
        empty_label='All From Currencies'
    )
    
    # To currency filter
    to_currency = django_filters.ModelChoiceFilter(
        queryset=Currency.objects.all(),
        widget=forms.Select,
        empty_label='All To Currencies'
    )
    
    # Rate type filter
    rate_type = django_filters.ChoiceFilter(
        choices=ExchangeRate._meta.get_field('rate_type').choices,
        widget=forms.Select
    )
    
    # Active filter
    is_active = django_filters.ChoiceFilter(
        field_name='is_active',
        choices=[('', 'All'), ('True', 'Active'), ('False', 'Inactive')],
        method='filter_boolean',
        widget=forms.Select
    )
    
    def filter_boolean(self, queryset, name, value):
        """Convert string boolean to actual boolean for filtering"""
        if value == 'True':
            return queryset.filter(**{name: True})
        elif value == 'False':
            return queryset.filter(**{name: False})
        return queryset
    
    # Rate range filters
    rate__gte = django_filters.NumberFilter(
        field_name='rate',
        lookup_expr='gte',
        label='Rate Min',
        widget=forms.NumberInput
    )
    
    rate__lte = django_filters.NumberFilter(
        field_name='rate',
        lookup_expr='lte',
        label='Rate Max',
        widget=forms.NumberInput
    )
    
    # Effective date range
    effective_date__gte = django_filters.DateFilter(
        field_name='effective_date',
        lookup_expr='gte',
        label='Effective Date From',
        widget=forms.DateInput
    )
    
    effective_date__lte = django_filters.DateFilter(
        field_name='effective_date',
        lookup_expr='lte',
        label='Effective Date To',
        widget=forms.DateInput
    )
    
    # Ordering
    o = django_filters.OrderingFilter(
        fields=(
            ('valuation_period__year', 'period_year'),
            ('from_currency__code', 'from_currency'),
            ('to_currency__code', 'to_currency'),
            ('rate', 'rate'),
            ('effective_date', 'effective_date'),
            ('created_at', 'created_at'),
        ),
        field_labels={
            'valuation_period__year': 'Period Year',
            'from_currency__code': 'From Currency',
            'to_currency__code': 'To Currency',
            'rate': 'Rate',
            'effective_date': 'Effective Date',
            'created_at': 'Created Date',
        },
        widget=forms.Select
    )
    
    def filter_search(self, queryset, name, value):
        """Custom search filter"""
        if value:
            return queryset.filter(
                Q(from_currency__code__icontains=value) |
                Q(to_currency__code__icontains=value) |
                Q(valuation_period__year__icontains=value) |
                Q(rate_type__icontains=value)
            )
        return queryset
    
    class Meta:
        model = ExchangeRate
        fields = ['valuation_period', 'from_currency', 'to_currency', 'rate_type', 'is_active']


class ImportSessionFilter(django_filters.FilterSet):
    """Filter for StagingImportSession list view"""
    
    # Search filter
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search',
        widget=forms.TextInput
    )
    
    # Resource type filter
    resource_type = django_filters.ChoiceFilter(
        choices=[
            ('line_of_business', 'Line of Business'),
            ('valuation_period', 'Valuation Period'),
            ('ifrs4_balances', 'IFRS4 Balances'),
            ('financial_ratios', 'Financial Ratios'),
            ('cohort', 'Cohort'),
            ('lic', 'Liability for Incurred Claims'),
            ('lrc', 'Liability for Remaining Coverage'),
            ('income_statement', 'IFRS17 Income Statement'),
            ('currency', 'Currency'),
            ('exchange_rate', 'Exchange Rate'),
        ],
        widget=forms.Select
    )
    
    # Status filter
    status = django_filters.ChoiceFilter(
        choices=StagingImportSession._meta.get_field('status').choices,
        widget=forms.Select
    )
    
    # Created by filter
    created_by = django_filters.ModelChoiceFilter(
        queryset=None,  # Will be set in __init__
        widget=forms.Select,
        empty_label='All Users'
    )
    
    # Date range filters
    start_time__gte = django_filters.DateTimeFilter(
        field_name='start_time',
        lookup_expr='gte',
        label='Start Time From',
        widget=forms.DateTimeInput
    )
    
    start_time__lte = django_filters.DateTimeFilter(
        field_name='start_time',
        lookup_expr='lte',
        label='Start Time To',
        widget=forms.DateTimeInput
    )
    
    # Ordering
    o = django_filters.OrderingFilter(
        fields=(
            ('start_time', 'start_time'),
            ('resource_type', 'resource_type'),
            ('status', 'status'),
            ('created_by__username', 'created_by'),
            ('new_count', 'new_count'),
            ('updated_count', 'updated_count'),
        ),
        field_labels={
            'start_time': 'Start Time',
            'resource_type': 'Resource Type',
            'status': 'Status',
            'created_by__username': 'Created By',
            'new_count': 'New Records',
            'updated_count': 'Updated Records',
        },
        widget=forms.Select
    )
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set created_by queryset dynamically
        from accounts.models import User
        self.filters['created_by'].queryset = User.objects.all()
    
    def filter_search(self, queryset, name, value):
        """Custom search filter"""
        if value:
            return queryset.filter(
                Q(resource_type__icontains=value) |
                Q(status__icontains=value) |
                Q(created_by__username__icontains=value) |
                Q(file_name__icontains=value)
            )
        return queryset
    
    class Meta:
        model = StagingImportSession
        fields = ['resource_type', 'status', 'created_by']


class RawDataFilter(django_filters.FilterSet):
    """Filter for Raw Data list view"""
    
    # Data type filter (not used for single-type views, but kept for compatibility)
    data_type = django_filters.ChoiceFilter(
        method='filter_data_type',
        choices=[('all', 'All Types'), ('contracts', 'Contracts'), ('claims', 'Claims')],
        widget=forms.Select,
        required=False
    )
    
    # Processed status filter
    is_processed = django_filters.ChoiceFilter(
        method='filter_processed',
        choices=[('', 'All'), ('true', 'Processed'), ('false', 'Not Processed')],
        widget=forms.Select
    )
    
    # Search filter
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search',
        widget=forms.TextInput
    )
    
    def filter_data_type(self, queryset, name, value):
        """Filter by data type - this is handled in the view"""
        return queryset
    
    def filter_processed(self, queryset, name, value):
        """Filter by processed status"""
        if value == 'true':
            return queryset.filter(is_processed=True)
        elif value == 'false':
            return queryset.filter(is_processed=False)
        return queryset
    
    def filter_search(self, queryset, name, value):
        """Custom search filter"""
        if value:
            # Search in common fields based on model type
            if hasattr(queryset.model, 'contract_number'):
                return queryset.filter(
                    Q(contract_number__icontains=value) |
                    Q(line_of_business_code__icontains=value)
                )
            elif hasattr(queryset.model, 'claim_number'):
                return queryset.filter(
                    Q(claim_number__icontains=value) |
                    Q(contract_number__icontains=value) |
                    Q(line_of_business_code__icontains=value)
                )
        return queryset
    
    class Meta:
        model = RawContract  # Default model, but will be overridden
        fields = ['data_type', 'is_processed', 'search']


class RawDataImportFilter(django_filters.FilterSet):
    """Filter for Raw Data Import list view"""
    
    # Status filter
    status = django_filters.ChoiceFilter(
        field_name='status',
        choices=RawDataImport.STATUS_CHOICES,
        widget=forms.Select
    )
    
    # Source system filter
    source_system = django_filters.CharFilter(
        field_name='source_system',
        lookup_expr='icontains',
        widget=forms.TextInput(attrs={'placeholder': 'Search source system...'})
    )
    
    # Search filter
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search',
        widget=forms.TextInput(attrs={'placeholder': 'Search file name, source...'})
    )
    
    def filter_search(self, queryset, name, value):
        """Custom search filter"""
        if value:
            return queryset.filter(
                Q(file_name__icontains=value) |
                Q(source_system__icontains=value) |
                Q(error_message__icontains=value)
            )
        return queryset
    
    class Meta:
        model = RawDataImport
        fields = ['status', 'source_system', 'search']

