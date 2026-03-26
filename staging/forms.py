from django import forms
from django.forms import ModelForm, TextInput, NumberInput, CheckboxInput, DateInput, Select, Textarea, FileInput
from datetime import date
from calendar import monthrange
from .models import LineOfBusiness, ValuationPeriod, IFRS4Balances, IFRS17CalculationConfig, Currency, ExchangeRate


class LineOfBusinessForm(ModelForm):
    """Form for creating and updating Lines of Business"""
    
    class Meta:
        model = LineOfBusiness
        fields = [
            'code', 'name', 'zicarp_risk_margin', 'is_active'
        ]
        widgets = {
            'code': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter line of business code'
            }),
            'name': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter line of business name'
            }),
            'zicarp_risk_margin': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'max': '100',
                'placeholder': 'Enter ZICARP risk margin %'
            }),
            'is_active': CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make certain fields required
        self.fields['code'].required = True
        self.fields['name'].required = True


class ValuationPeriodForm(ModelForm):
    """Form for creating and updating Valuation Periods"""

    class Meta:
        model = ValuationPeriod
        fields = [
            'year', 'quarter', 'month', 'period_start', 'period_end',
            'is_year_end', 'is_active'
        ]
        widgets = {
            'year': NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter year (e.g., 2024)',
                'min': '2000',
                'max': '2099'
            }),
            'quarter': Select(attrs={
                'class': 'form-control'
            }, choices=[(1, 'Q1'), (2, 'Q2'), (3, 'Q3'), (4, 'Q4')]),
            'month': Select(attrs={
                'class': 'form-control'
            }),
            'period_start': DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
                'readonly': True,
                'style': 'background-color: #f3f4f6; cursor: not-allowed;'
            }),
            'period_end': DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
                'readonly': True,
                'style': 'background-color: #f3f4f6; cursor: not-allowed;'
            }),
            'is_year_end': CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'is_active': CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['year'].required = True
        # Make quarter optional (not required) since month can be used instead
        self.fields['quarter'].required = False
        # Make period_start and period_end readonly (computed fields)
        self.fields['period_start'].required = False
        self.fields['period_end'].required = False
        self.fields['period_start'].widget.attrs['readonly'] = True
        self.fields['period_end'].widget.attrs['readonly'] = True
        
        # Override quarter field to include empty option
        quarter_choices = [('', 'Select Quarter')] + [
            (1, 'Q1'), (2, 'Q2'), (3, 'Q3'), (4, 'Q4')
        ]
        self.fields['quarter'] = forms.ChoiceField(
            required=False,
            choices=quarter_choices,
            widget=Select(attrs={'class': 'form-control'})
        )
        
        # Override month field to be a ChoiceField with month options
        month_names = ["January", "February", "March", "April", "May", "June", 
                      "July", "August", "September", "October", "November", "December"]
        month_choices = [('', 'Select Month')] + [
            (str(i), f'{i:02d} - {month_names[i-1]}') for i in range(1, 13)
        ]
        self.fields['month'] = forms.ChoiceField(
            required=False,
            choices=month_choices,
            widget=Select(attrs={'class': 'form-control'})
        )
        
        # Add from_start_of_year field (boolean field for UI logic)
        # This field controls whether start date should be from start of year or start of month/quarter
        self.fields['from_start_of_year'] = forms.BooleanField(
            required=False,
            initial=False,
            widget=CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            label='From Start of Year',
            help_text='If checked, start date will be from the start of the year. If unchecked, start date will be from the start of the selected month/quarter.'
        )
        
        # Set initial values for existing instances
        if self.instance and self.instance.pk:
            if self.instance.quarter:
                self.fields['quarter'].initial = self.instance.quarter
            if self.instance.month:
                self.fields['month'].initial = str(self.instance.month)
            if self.instance.period_start:
                self.fields['period_start'].initial = self.instance.period_start
            if self.instance.period_end:
                self.fields['period_end'].initial = self.instance.period_end
            # Set initial value for from_start_of_year if the model has this field
            if hasattr(self.instance, 'from_start_of_year'):
                self.fields['from_start_of_year'].initial = self.instance.from_start_of_year
    
    def clean_quarter(self):
        """Convert quarter to integer or None"""
        quarter = self.cleaned_data.get('quarter')
        if quarter:
            if isinstance(quarter, str) and quarter.strip():
                try:
                    return int(quarter)
                except (ValueError, TypeError):
                    return None
            elif isinstance(quarter, int):
                return quarter
        return None
    
    def clean_month(self):
        """Convert month string to integer or None"""
        month = self.cleaned_data.get('month')
        if month and month.strip():
            try:
                return int(month)
            except (ValueError, TypeError):
                return None
        return None
    
    def _calculate_period_dates(self, year, quarter, month, is_year_end=False, from_start_of_year=False):
        """Calculate period_start and period_end based on year, quarter, month, or year-end"""
        if is_year_end:
            # Year-end period: full year
            period_start = date(year, 1, 1)
            period_end = date(year, 12, 31)
        elif month:
            # If month is provided, use the specific month
            # If from_start_of_year is True, start from year start, otherwise start from month start
            if from_start_of_year:
                period_start = date(year, 1, 1)
            else:
                period_start = date(year, month, 1)
            # Get the last day of the month
            last_day = monthrange(year, month)[1]
            period_end = date(year, month, last_day)
        elif quarter:
            # Calculate based on quarter
            quarter_months = {
                1: (1, 3),   # Q1: January to March
                2: (4, 6),   # Q2: April to June
                3: (7, 9),   # Q3: July to September
                4: (10, 12)  # Q4: October to December
            }
            start_month, end_month = quarter_months[quarter]
            # If from_start_of_year is True, start from year start, otherwise start from quarter start
            if from_start_of_year:
                period_start = date(year, 1, 1)
            else:
                period_start = date(year, start_month, 1)
            last_day = monthrange(year, end_month)[1]
            period_end = date(year, end_month, last_day)
        else:
            # Fallback: use the full year
            period_start = date(year, 1, 1)
            period_end = date(year, 12, 31)
        
        return period_start, period_end
    
    def clean(self):
        """Clean and compute period dates, validate that either quarter or month is provided (unless year-end)"""
        from django.core.exceptions import ValidationError
        
        cleaned_data = super().clean()
        year = cleaned_data.get('year')
        quarter = cleaned_data.get('quarter')
        month = cleaned_data.get('month')
        is_year_end = cleaned_data.get('is_year_end', False)
        from_start_of_year = cleaned_data.get('from_start_of_year', False)
        
        # Year-end periods don't require quarter or month
        if not is_year_end:
            # Validate that either quarter or month is provided
            if not quarter and not month:
                raise ValidationError("Either Quarter or Month must be provided. Please select one (or mark as Year-End).")
            
            # If both are provided, prefer month (more specific)
            if quarter and month:
                # Clear quarter if month is provided (month is more specific)
                cleaned_data['quarter'] = None
                quarter = None
        
        if year:
            # Convert month to integer if it's a string
            month_int = None
            if month:
                if isinstance(month, str):
                    try:
                        month_int = int(month)
                    except (ValueError, TypeError):
                        month_int = None
                else:
                    month_int = month
            
            # Calculate period dates
            period_start, period_end = self._calculate_period_dates(year, quarter, month_int, is_year_end, from_start_of_year)
            cleaned_data['period_start'] = period_start
            cleaned_data['period_end'] = period_end
        
        # Remove from_start_of_year from cleaned_data if it's not a model field
        # (This prevents errors if the field doesn't exist in the model)
        # The field is used for UI logic to calculate period_start, but may not be saved to the model
        if 'from_start_of_year' in cleaned_data:
            # Check if the model has this field - if not, remove it from cleaned_data
            # so it doesn't cause errors during save
            model_fields = [f.name for f in self.Meta.model._meta.get_fields()]
            if 'from_start_of_year' not in model_fields:
                # Field doesn't exist in model, remove from cleaned_data
                del cleaned_data['from_start_of_year']
        
        return cleaned_data


class IFRS4BalancesForm(ModelForm):
    """Form for creating and updating IFRS4 Balances"""

    class Meta:
        model = IFRS4Balances
        fields = [
            'valuation_period', 'line_of_business', 'currency',
            'gross_written_premium', 
            'unearned_premium_reserve_opening', 'unearned_premium_reserve',
            'deferred_acquisition_costs_opening', 'deferred_acquisition_costs',
            'outstanding_claims_reserve_opening', 'outstanding_claims_reserve',
            'ibnr_reserve_opening', 'ibnr_reserve',
            'claims_paid',
            'commission_paid', 'commission_income', 'acquisition_expenses', 'attributable_expenses',
            'reinsurance_premium_ceded', 'reinsurance_commission_received', 'reinsurance_recoveries',
            'data_source', 'notes', 'is_active'
        ]
        widgets = {
            'valuation_period': Select(attrs={
                'class': 'form-control'
            }),
            'line_of_business': Select(attrs={
                'class': 'form-control'
            }),
            'currency': Select(attrs={
                'class': 'form-control'
            }),
            'gross_written_premium': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0'
            }),
            'unearned_premium_reserve_opening': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Opening balance'
            }),
            'unearned_premium_reserve': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Closing balance'
            }),
            'deferred_acquisition_costs_opening': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Opening balance'
            }),
            'deferred_acquisition_costs': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Closing balance'
            }),
            'outstanding_claims_reserve_opening': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Opening balance'
            }),
            'outstanding_claims_reserve': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Closing balance'
            }),
            'ibnr_reserve_opening': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Opening balance'
            }),
            'ibnr_reserve': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Closing balance'
            }),
            'claims_paid': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0'
            }),
            'commission_paid': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0'
            }),
            'commission_income': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0'
            }),
            'acquisition_expenses': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0'
            }),
            'attributable_expenses': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0'
            }),
            'reinsurance_premium_ceded': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0'
            }),
            'reinsurance_commission_received': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0'
            }),
            'reinsurance_recoveries': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0'
            }),
            'data_source': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter data source'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Enter any additional notes'
            }),
            'is_active': CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['valuation_period'].required = True
        self.fields['line_of_business'].required = True
        self.fields['currency'].required = True
        # Set currency queryset
        self.fields['currency'].queryset = Currency.objects.filter(is_active=True).order_by('code')
        self.fields['gross_written_premium'].required = True
        
        # Add computed fields as readonly
        self.fields['net_written_premium'] = forms.DecimalField(
            required=False,
            widget=NumberInput(attrs={
                'class': 'form-control',
                'readonly': True,
                'style': 'background-color: #f3f4f6; cursor: not-allowed;',
                'step': '0.01'
            }),
            help_text='Calculated: Gross Written Premium - Reinsurance Premium Ceded'
        )
        
        self.fields['claims_incurred'] = forms.DecimalField(
            required=False,
            widget=NumberInput(attrs={
                'class': 'form-control',
                'readonly': True,
                'style': 'background-color: #f3f4f6; cursor: not-allowed;',
                'step': '0.01'
            }),
            help_text='Calculated: Claims Paid + Change in Reserves'
        )
        
        self.fields['net_commission'] = forms.DecimalField(
            required=False,
            widget=NumberInput(attrs={
                'class': 'form-control',
                'readonly': True,
                'style': 'background-color: #f3f4f6; cursor: not-allowed;',
                'step': '0.01'
            }),
            help_text='Calculated: Commission Paid - Commission Income'
        )
        
        # Set initial values for computed fields if instance exists
        if self.instance and self.instance.pk:
            self.fields['net_written_premium'].initial = self.instance.net_written_premium
            self.fields['claims_incurred'].initial = self.instance.claims_incurred
            self.fields['net_commission'].initial = self.instance.net_commission
    
    def save(self, commit=True):
        """Override save to exclude computed fields"""
        instance = super().save(commit=False)
        # Remove computed fields from cleaned_data if they exist
        if 'net_written_premium' in self.cleaned_data:
            del self.cleaned_data['net_written_premium']
        if 'claims_incurred' in self.cleaned_data:
            del self.cleaned_data['claims_incurred']
        if 'net_commission' in self.cleaned_data:
            del self.cleaned_data['net_commission']
        if commit:
            instance.save()
        return instance


class IFRS17CalculationConfigForm(ModelForm):
    """Form for creating and updating IFRS 17 Calculation Configurations"""

    class Meta:
        model = IFRS17CalculationConfig
        fields = [
            'name', 'is_active', 'effective_date', 'expiry_date',
            'profitable_threshold', 'marginal_threshold',
            'ibnr_percentage', 'dac_percentage',
            'risk_adjustment_method', 'risk_adjustment_percentage',
            'risk_adjustment_confidence_level', 'cost_of_capital_rate',
            'lic_calculation_method', 'apply_discounting',
            'discount_rate_source', 'default_discount_rate', 'notes'
        ]
        widgets = {
            'name': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter configuration name'
            }),
            'is_active': CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'effective_date': DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'expiry_date': DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'profitable_threshold': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.0001',
                'min': '0',
                'max': '200'
            }),
            'marginal_threshold': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.0001',
                'min': '0',
                'max': '200'
            }),
            'ibnr_percentage': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'max': '100',
                'placeholder': 'IBNR % of Net Written Premium'
            }),
            'dac_percentage': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'max': '100',
                'placeholder': 'DAC % of UPR'
            }),
            'risk_adjustment_method': Select(attrs={
                'class': 'form-control'
            }),
            'risk_adjustment_percentage': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0.01',
                'max': '50.00'
            }),
            'risk_adjustment_confidence_level': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '50.00',
                'max': '99.99'
            }),
            'cost_of_capital_rate': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.0001',
                'min': '0.0001',
                'max': '0.2000'
            }),
            'lic_calculation_method': Select(attrs={
                'class': 'form-control'
            }),
            'apply_discounting': CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'discount_rate_source': Select(attrs={
                'class': 'form-control'
            }),
            'default_discount_rate': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.0001',
                'min': '0.0001',
                'max': '0.2000'
            }),
            'notes': Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Enter any additional notes'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['name'].required = True
        self.fields['effective_date'].required = True


class CurrencyForm(ModelForm):
    """Form for creating and updating Currencies"""

    class Meta:
        model = Currency
        fields = [
            'code', 'name', 'symbol', 'numeric_code', 'decimal_places',
            'is_base_currency', 'is_presentation_currency', 'country', 'description', 'is_active'
        ]
        widgets = {
            'code': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter ISO 4217 currency code (e.g., USD, EUR)',
                'maxlength': '3'
            }),
            'name': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter currency name'
            }),
            'symbol': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter currency symbol (e.g., $, €)'
            }),
            'numeric_code': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter ISO 4217 numeric code'
            }),
            'decimal_places': NumberInput(attrs={
                'class': 'form-control',
                'step': '1',
                'min': '0',
                'max': '8'
            }),
            'is_base_currency': CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'is_presentation_currency': CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'country': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter country or region'
            }),
            'description': Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Enter description or notes'
            }),
            'is_active': CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['code'].required = True
        self.fields['name'].required = True
        self.fields['symbol'].required = True
    
    def clean(self):
        """
        Validate currency uniqueness.
        Note: The model's save() method will automatically unset other currencies,
        so we only need to validate if the user is trying to set a currency that's
        already set as base/presentation (which is allowed - it will switch).
        """
        cleaned_data = super().clean()
        # The model's save() method handles unsetting other currencies automatically
        # Form validation is handled by the model's clean() method
        return cleaned_data


class ExchangeRateForm(ModelForm):
    """Form for creating and updating Exchange Rates"""

    class Meta:
        model = ExchangeRate
        fields = [
            'valuation_period', 'from_currency', 'to_currency', 'rate',
            'effective_date', 'rate_type', 'data_source', 'notes'
        ]
        widgets = {
            'valuation_period': Select(attrs={
                'class': 'form-control'
            }),
            'from_currency': Select(attrs={
                'class': 'form-control'
            }),
            'to_currency': Select(attrs={
                'class': 'form-control'
            }),
            'rate': NumberInput(attrs={
                'class': 'form-control',
                'step': '0.00000001',
                'min': '0.00000001'
            }),
            'effective_date': DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'rate_type': Select(attrs={
                'class': 'form-control'
            }),
            'data_source': TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter data source (e.g., Central Bank, Bloomberg)'
            }),
            'notes': Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Enter any additional notes'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['valuation_period'].required = True
        self.fields['from_currency'].required = True
        self.fields['to_currency'].required = True
        self.fields['rate'].required = True
        self.fields['effective_date'].required = True
        self.fields['rate_type'].required = True
        # Set querysets
        self.fields['from_currency'].queryset = Currency.objects.filter(is_active=True).order_by('code')
        self.fields['to_currency'].queryset = Currency.objects.filter(is_active=True).order_by('code')


class RawDataUploadForm(forms.Form):
    """Form for uploading raw data files (contracts or claims)"""
    
    file = forms.FileField(
        required=True,
        label='File',
        widget=FileInput(attrs={
            'accept': '.csv,.xlsx,.xls'
        }),
        help_text='Upload Excel file (.xlsx or .xls) (Max 10MB)'
    )
    source_system = forms.CharField(
        max_length=100,
        required=True,
        initial='ADMIN',
        widget=TextInput(attrs={
            'placeholder': 'e.g., ADMIN, CORE_SYSTEM'
        }),
        help_text='Source system name'
    )
    valuation_period = forms.ModelChoiceField(
        queryset=ValuationPeriod.objects.all().order_by('-year', '-quarter'),
        required=True,
        empty_label='-- Select Valuation Period --',
        widget=Select(),
        help_text='Valuation period associated with this import'
    )
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Update queryset to only show active periods
        self.fields['valuation_period'].queryset = ValuationPeriod.objects.filter(is_active=True).order_by('-year', '-quarter')