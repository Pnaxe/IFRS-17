"""
Enterprise Valuation Forms
Real-world applicable forms for IFRS 17 valuations
"""
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from core.models import BusinessUnit, PAAConfiguration
from insurance_contracts.models import CohortGroup
from .models import ValuationRun, ValuationConfiguration, AssumptionSet, MeasurementPeriod, ChartOfAccounts, \
    JournalEntry, IFRS17_COMPONENT_CHOICES
from core.models import Currency, BusinessUnit



class ValuationRunForm(forms.ModelForm):
    """Form for creating and editing enterprise valuation runs"""

    # Additional fields for better UX
    cohort_groups = forms.ModelMultipleChoiceField(
        queryset=CohortGroup.objects.all(),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        help_text="Select specific cohort groups to include. Leave empty to include all active contracts."
    )

    class Meta:
        model = ValuationRun
        fields = [
            'run_name',
            'description',
            'valuation_date',
            'business_unit',
            'assumption_set',
            'calculation_method',
            'monte_carlo_simulations',
            'confidence_level',
            'include_all_active_contracts',
            'cohort_groups',
            'measurement_period'
        ]

        widgets = {
            'run_name': forms.TextInput(attrs={
                'placeholder': 'Enter a descriptive name for this valuation run'
            }),
            'description': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Optional description of the valuation purpose and scope'
            }),
            'valuation_date': forms.DateInput(attrs={
                'type': 'date'
            }),
            'business_unit': forms.Select(attrs={
            }),
            'assumption_set': forms.Select(attrs={
            }),
            'calculation_method': forms.Select(attrs={
            }),
            'monte_carlo_simulations': forms.NumberInput(attrs={
                'min': 1000,
                'max': 100000,
                'step': 1000
            }),
            'confidence_level': forms.NumberInput(attrs={
                'min': 0.5,
                'max': 0.99,
                'step': 0.01
            }),
            'include_all_active_contracts': forms.CheckboxInput(attrs={
            })
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        # Set default valuation date to today
        if not self.instance.pk:
            self.fields['valuation_date'].initial = timezone.now().date()

        # Filter assumption sets to active ones only
        self.fields['assumption_set'].queryset = AssumptionSet.objects.filter(
            is_active=True
        ).order_by('-assumption_date')

        # Filter business units to active ones only
        self.fields['business_unit'].queryset = BusinessUnit.objects.filter(
            is_active=True
        ).order_by('name')

        # Filter cohort groups to active ones only
        self.fields['cohort_groups'].queryset = CohortGroup.objects.filter(
            is_active=True
        ).order_by('portfolio__name', 'name')

        # Set dynamic help texts
        self.fields['monte_carlo_simulations'].help_text = (
            "Number of Monte Carlo simulations (only used for stochastic calculations)"
        )
        self.fields['confidence_level'].help_text = (
            "Confidence level for risk adjustment calculations (e.g., 0.75 for 75%)"
        )

    def clean_valuation_date(self):
        """Validate valuation date"""
        valuation_date = self.cleaned_data.get('valuation_date')

        if valuation_date:
            # Cannot be in the future
            if valuation_date > timezone.now().date():
                raise ValidationError("Valuation date cannot be in the future.")

            # Cannot be too far in the past (more than 10 years)
            min_date = timezone.now().date().replace(year=timezone.now().year - 10)
            if valuation_date < min_date:
                raise ValidationError("Valuation date cannot be more than 10 years in the past.")

        return valuation_date

    def clean_monte_carlo_simulations(self):
        """Validate Monte Carlo simulations"""
        simulations = self.cleaned_data.get('monte_carlo_simulations')
        calculation_method = self.cleaned_data.get('calculation_method')

        if calculation_method == 'STOCHASTIC' and simulations < 1000:
            raise ValidationError("Minimum 1,000 simulations required for stochastic calculations.")

        return simulations

    def clean_confidence_level(self):
        """Validate confidence level"""
        confidence_level = self.cleaned_data.get('confidence_level')

        if confidence_level and (confidence_level < Decimal('0.5') or confidence_level > Decimal('0.99')):
            raise ValidationError("Confidence level must be between 0.5 and 0.99.")

        return confidence_level

    def clean(self):
        """Cross-field validation"""
        cleaned_data = super().clean()

        include_all = cleaned_data.get('include_all_active_contracts')
        cohort_groups = cleaned_data.get('cohort_groups')

        # If not including all contracts, must select at least one cohort group
        if not include_all and not cohort_groups:
            raise ValidationError(
                "Either select 'Include all active contracts' or choose specific cohort groups."
            )

        # Validate assumption set is effective for valuation date (optional)
        assumption_set = cleaned_data.get('assumption_set')
        valuation_date = cleaned_data.get('valuation_date')

        # Only validate if assumption set is provided (it's now optional)
        if assumption_set and valuation_date:
            if assumption_set.assumption_date > valuation_date:
                raise ValidationError(
                    f"Assumption set '{assumption_set.name}' is not effective until "
                    f"{assumption_set.assumption_date}. Please select an earlier assumption set "
                    f"or change the valuation date."
                )

        return cleaned_data


class PAAConfigurationForm(forms.ModelForm):
    """Form for PAA Configuration settings"""

    class Meta:
        model = PAAConfiguration
        fields = [
            'default_coverage_period_months',
            'auto_detect_from_contract_data',
            'maximum_paa_period_months',
            'materiality_threshold',
            'lrc_amortization_pattern',
            'acquisition_cost_treatment',
            'onerous_test_frequency',
            'onerous_threshold_ratio',
            'lic_calculation_method',
            'risk_adjustment_method',
            'risk_adjustment_percentage',
            'risk_adjustment_level',
            'apply_discounting',
            'discount_rate_curve',
            'cost_of_capital_rate',
            'auto_evaluate_paa_eligibility',
            'auto_run_onerous_test'
        ]
        
        widgets = {
            'default_coverage_period_months': forms.NumberInput(attrs={
                #
                'min': 1,
                'max': 1200
            }),
            'auto_detect_from_contract_data': forms.CheckboxInput(attrs={
                # 
            }),
            'maximum_paa_period_months': forms.NumberInput(attrs={
                #
                'min': 1,
                'max': 120
            }),
            'materiality_threshold': forms.NumberInput(attrs={
                'step': '0.01',
                'min': '0.01',
                'placeholder': '1000000.00'
            }),
            'lrc_amortization_pattern': forms.Select(attrs={
                # 
            }),
            'acquisition_cost_treatment': forms.Select(attrs={
                # 
            }),
            'onerous_test_frequency': forms.Select(attrs={
                # 
            }),
            'onerous_threshold_ratio': forms.NumberInput(attrs={
                #
                'step': '0.01',
                'min': '0.5',
                'max': '2.0'
            }),
            'lic_calculation_method': forms.Select(attrs={
                # 
            }),
            'risk_adjustment_method': forms.Select(attrs={
                # 
            }),
            'risk_adjustment_percentage': forms.NumberInput(attrs={
                #
                'step': '0.01',
                'min': '0.01',
                'max': '50.00'
            }),
            'apply_discounting': forms.CheckboxInput(attrs={
                # 
            }),
            'discount_rate_curve': forms.Select(attrs={
                # 
            }),
            'cost_of_capital_rate': forms.NumberInput(attrs={
                'step': '0.001',
                'min': '0.001',
                'max': '0.500'
            }),
            'auto_evaluate_paa_eligibility': forms.CheckboxInput(attrs={
                # 
            }),
            'auto_run_onerous_test': forms.CheckboxInput(attrs={
                # 
            })
        }
    
    def clean_onerous_threshold_ratio(self):
        """Validate onerous threshold ratio is between 0 and 1"""
        value = self.cleaned_data.get('onerous_threshold_ratio')
        if value is not None and (value < 0 or value > 1):
            raise ValidationError("Onerous threshold ratio must be between 0 and 1.")
        return value


class MeasurementPeriodFilterForm(forms.Form):
    """Form for filtering measurement periods"""
    
    period_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Search by period name',
            
        })
    )
    
    period_code = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Search by period code',
            
        })
    )
    
    period_type = forms.ChoiceField(
        required=False,
        choices=[('', 'All Period Types')] + MeasurementPeriod.PERIOD_TYPE_CHOICES,
        widget=forms.Select(attrs={
            
        })
    )
    
    status = forms.ChoiceField(
        required=False,
        choices=[('', 'All Statuses')] + MeasurementPeriod.STATUS_CHOICES,
        widget=forms.Select(attrs={
            
        })
    )
    
    financial_year = forms.IntegerField(
        required=False,
        widget=forms.NumberInput(attrs={
            'placeholder': 'Financial year',
            
        })
    )
    
    date_from = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date',
            
        })
    )
    
    date_to = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date',
            
        })
    )


class MeasurementPeriodForm(forms.ModelForm):
    """ModelForm for creating and updating MeasurementPeriod objects"""
    
    class Meta:
        model = MeasurementPeriod
        fields = [
            'period_name',
            'period_code', 
            'period_type',
            'start_date',
            'end_date',
            'reporting_date',
            'status',
            'financial_year',
            'period_number',
            'prior_period',
            'functional_currency',
            'presentation_currency',
            'exchange_rate',
            'is_current_period',
            'notes'
        ]
        
        widgets = {
            'period_name': forms.TextInput(attrs={
                'placeholder': 'Enter period name',
                
            }),
            'period_code': forms.TextInput(attrs={
                'placeholder': 'Enter period code',
                
            }),
            'period_type': forms.Select(attrs={
                
            }),
            'start_date': forms.DateInput(attrs={
                'type': 'date',
                
            }),
            'end_date': forms.DateInput(attrs={
                'type': 'date',
                
            }),
            'reporting_date': forms.DateInput(attrs={
                'type': 'date',
                
            }),
            'status': forms.Select(attrs={
                
            }),
            'financial_year': forms.NumberInput(attrs={
                
            }),
            'period_number': forms.NumberInput(attrs={
                
            }),
            'prior_period': forms.Select(attrs={
                
            }),
            'functional_currency': forms.Select(attrs={
                
            }),
            'presentation_currency': forms.Select(attrs={
                
            }),
            'exchange_rate': forms.NumberInput(attrs={
               
                'step': '0.000001'
            }),
            'is_current_period': forms.CheckboxInput(attrs={
                
            }),
            'notes': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Optional notes about this measurement period',
                
            })
        }


class MeasurementPeriodFilterForm(forms.Form):
    """Form for filtering measurement periods"""
    
    period_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Search by period name',
            
        })
    )
    
    period_code = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Search by period code',
            
        })
    )
    
    period_type = forms.ChoiceField(
        required=False,
        choices=[('', 'All Period Types')] + MeasurementPeriod.PERIOD_TYPE_CHOICES,
        widget=forms.Select(attrs={
            
        })
    )
    
    status = forms.ChoiceField(
        required=False,
        choices=[('', 'All Statuses')] + MeasurementPeriod.STATUS_CHOICES,
        widget=forms.Select(attrs={
            
        })
    )
    
    financial_year = forms.IntegerField(
        required=False,
        widget=forms.NumberInput(attrs={
            'placeholder': 'Financial year',
            
        })
    )
    
    date_from = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date',
            
        })
    )
    
    date_to = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date',
            
        })
    )

    def save(self, commit=True):
        """Save the valuation run"""
        instance = super().save(commit=False)

        if self.user:
            instance.created_by = self.user

        if commit:
            instance.save()

            # Save many-to-many relationships
            if not self.cleaned_data.get('include_all_active_contracts'):
                instance.cohort_groups.set(self.cleaned_data.get('cohort_groups', []))

        return instance


class ValuationConfigurationForm(forms.ModelForm):
    """Form for managing valuation configuration"""

    class Meta:
        model = ValuationConfiguration
        fields = [
            'name',
            'description',
            'default_calculation_method',
            'default_monte_carlo_simulations',
            'default_confidence_level',
            'max_parallel_contracts',
            'batch_size',
            'memory_limit_mb',
            'enable_data_validation',
            'enable_business_rule_validation',
            'fail_on_critical_errors',
            'generate_detailed_reports',
            'export_to_excel',
            'export_to_pdf',
            'email_on_completion',
            'email_on_failure',
            'notification_recipients',
            'is_active'
        ]

        widgets = {
            'name': forms.TextInput(attrs={
                'placeholder': 'Configuration name'
            }),
            'description': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Configuration description'
            }),
            'default_calculation_method': forms.Select(attrs={
            }),
            'default_monte_carlo_simulations': forms.NumberInput(attrs={
                'min': 1000,
                'max': 100000
            }),
            'default_confidence_level': forms.NumberInput(attrs={
                'min': 0.5,
                'max': 0.999,
                'step': 0.001
            }),
            'max_parallel_contracts': forms.NumberInput(attrs={
                'min': 1,
                'max': 1000
            }),
            'batch_size': forms.NumberInput(attrs={
                'min': 100,
                'max': 10000
            }),
            'memory_limit_mb': forms.NumberInput(attrs={
                'min': 512,
                'max': 32768
            }),
            'enable_data_validation': forms.CheckboxInput(attrs={
            }),
            'enable_business_rule_validation': forms.CheckboxInput(attrs={
            }),
            'fail_on_critical_errors': forms.CheckboxInput(attrs={
            }),
            'generate_detailed_reports': forms.CheckboxInput(attrs={
            }),
            'export_to_excel': forms.CheckboxInput(attrs={
            }),
            'export_to_pdf': forms.CheckboxInput(attrs={
            }),
            'email_on_completion': forms.CheckboxInput(attrs={
            }),
            'email_on_failure': forms.CheckboxInput(attrs={
            }),
            'notification_recipients': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter email addresses as JSON array, e.g., ["user1@example.com", "user2@example.com"]'
            }),
            'is_active': forms.CheckboxInput(attrs={
            })
        }

    def clean_notification_recipients(self):
        """Validate notification recipients JSON"""
        recipients = self.cleaned_data.get('notification_recipients', [])

        if recipients:
            # If it's a string, try to parse as JSON
            if isinstance(recipients, str):
                try:
                    import json
                    recipients = json.loads(recipients)
                except json.JSONDecodeError:
                    raise ValidationError("Invalid JSON format for notification recipients.")

            # Validate that it's a list
            if not isinstance(recipients, list):
                raise ValidationError("Notification recipients must be a list of email addresses.")

            # Validate each email
            from django.core.validators import validate_email
            for email in recipients:
                if not isinstance(email, str):
                    raise ValidationError("All notification recipients must be email addresses.")
                try:
                    validate_email(email)
                except ValidationError:
                    raise ValidationError(f"Invalid email address: {email}")

        return recipients

    def clean_memory_limit_mb(self):
        """Validate memory limit"""
        memory_limit = self.cleaned_data.get('memory_limit_mb')

        if memory_limit and memory_limit < 512:
            raise ValidationError("Minimum memory limit is 512 MB.")

        return memory_limit


class ValuationRunFilterForm(forms.Form):
    """Form for filtering valuation runs"""

    STATUS_CHOICES = [
        ('', 'All Statuses'),
        ('PENDING', 'Pending'),
        ('INITIALIZING', 'Initializing'),
        ('LOADING_DATA', 'Loading Data'),
        ('CALCULATING_CASHFLOWS', 'Calculating Cash Flows'),
        ('CALCULATING_LRC', 'Calculating LRC'),
        ('GENERATING_REPORTS', 'Generating Reports'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed'),
        ('CANCELLED', 'Cancelled')
    ]

    CALCULATION_METHOD_CHOICES = [
        ('', 'All Methods'),
        ('DETERMINISTIC', 'Deterministic'),
        ('STOCHASTIC', 'Stochastic (Monte Carlo)')
    ]

    run_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Search by run name...'
        })
    )

    status = forms.ChoiceField(
        choices=STATUS_CHOICES,
        required=False,
        widget=forms.Select(attrs={})
    )

    calculation_method = forms.ChoiceField(
        choices=CALCULATION_METHOD_CHOICES,
        required=False,
        widget=forms.Select(attrs={})
    )

    created_by = forms.ModelChoiceField(
        queryset=None,  # Will be set in __init__
        required=False,
        empty_label="All Users",
        widget=forms.Select(attrs={})
    )

    date_from = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date'
        })
    )

    date_to = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date'
        })
    )


class BulkValuationActionForm(forms.Form):
    """Form for bulk actions on valuation runs"""

    ACTION_CHOICES = [
        ('delete', 'Delete Selected'),
        ('cancel', 'Cancel Selected'),
        ('export', 'Export Results'),
        ('archive', 'Archive Selected')
    ]

    action = forms.ChoiceField(
        choices=ACTION_CHOICES,
        widget=forms.Select(attrs={})
    )

    selected_runs = forms.CharField(
        widget=forms.HiddenInput()
    )

    confirm = forms.BooleanField(
        required=True,
        widget=forms.CheckboxInput(attrs={})
    )

    def clean_selected_runs(self):
        """Validate selected runs"""
        selected_runs = self.cleaned_data.get('selected_runs', '')

        if not selected_runs:
            raise ValidationError("No runs selected.")

        try:
            run_ids = [int(id.strip()) for id in selected_runs.split(',') if id.strip()]
        except ValueError:
            raise ValidationError("Invalid run IDs.")

        if not run_ids:
            raise ValidationError("No valid runs selected.")

        return run_ids


class ValuationComparisonForm(forms.Form):
    """Form for comparing valuation runs"""

    base_run = forms.ModelChoiceField(
        queryset=None,  # Will be set in __init__
        widget=forms.Select(attrs={}),
        help_text="Select the base valuation run for comparison"
    )

    comparison_runs = forms.ModelMultipleChoiceField(
        queryset=None,  # Will be set in __init__
        widget=forms.CheckboxSelectMultiple,
        help_text="Select one or more runs to compare against the base run"
    )

    comparison_metrics = forms.MultipleChoiceField(
        choices=[
            ('total_lrc', 'Total LRC'),
            ('total_csm', 'Total CSM'),
            ('total_risk_adjustment', 'Total Risk Adjustment'),
            ('pv_premiums', 'PV of Premiums'),
            ('pv_benefits', 'PV of Benefits'),
            ('pv_expenses', 'PV of Expenses'),
            ('contract_counts', 'Contract Counts'),
            ('execution_time', 'Execution Time')
        ],
        widget=forms.CheckboxSelectMultiple,
        initial=['total_lrc', 'total_csm', 'total_risk_adjustment'],
        help_text="Select metrics to include in the comparison"
    )

    include_cohort_breakdown = forms.BooleanField(
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={}),
        help_text="Include breakdown by cohort groups"
    )

    export_format = forms.ChoiceField(
        choices=[
            ('html', 'HTML Report'),
            ('excel', 'Excel Spreadsheet'),
            ('pdf', 'PDF Report'),
            ('csv', 'CSV Data')
        ],
        initial='html',
        widget=forms.Select(attrs={}),
        help_text="Choose export format for the comparison report"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Only show completed runs
        completed_runs = ValuationRun.objects.filter(
            status='COMPLETED'
        ).order_by('-created_at')

        self.fields['base_run'].queryset = completed_runs
        self.fields['comparison_runs'].queryset = completed_runs

    def clean(self):
        """Cross-field validation"""
        cleaned_data = super().clean()

        base_run = cleaned_data.get('base_run')
        comparison_runs = cleaned_data.get('comparison_runs')

        if base_run and comparison_runs:
            # Base run cannot be in comparison runs
            if base_run in comparison_runs:
                raise ValidationError("Base run cannot be included in comparison runs.")

            # Limit number of comparison runs
            if len(comparison_runs) > 5:
                raise ValidationError("Maximum 5 comparison runs allowed.")

        return cleaned_data


class ChartOfAccountsForm(forms.ModelForm):
    """Form for creating and editing Chart of Accounts"""
    
    class Meta:
        model = ChartOfAccounts
        fields = [
            'account_code',
            'account_name', 
            'description',
            'account_type',
            # 'financial_statement_category',
            'ifrs17_component',
            'ifrs4_component',
            'parent_account',
            'is_group_header',
            'appears_in_cash_flow',
            'insurance_contract_type',
            'measurement_model',
            'is_active',
            'allow_posting',
            'is_tax_affected',
            'tax_classification',
            'currency',
            'is_consolidation_account',
            'product_line',
            'business_unit',
            'balance_validation_percentage'
        ]
        
        widgets = {
            'account_code': forms.TextInput(attrs={
                'placeholder': 'e.g., 1010 or 1010.100',
                'pattern': r'^\d{4}(\.\d{3})?$',
                'title': 'Format: 1010 or 1010.100'
            }),
            'account_name': forms.TextInput(attrs={
                'placeholder': 'Enter descriptive account name',
               
                'maxlength': '200'
            }),
            'description': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Optional detailed description and usage guidelines',
                
            }),
            'account_type': forms.Select(attrs={
                
            }),

            'ifrs17_component': forms.Select(attrs={
                
            }),
            'parent_account': forms.Select(attrs={
                
            }),
            'is_group_header': forms.CheckboxInput(attrs={
                
            }),
            'appears_in_cash_flow': forms.CheckboxInput(attrs={
                
            }),
            'insurance_contract_type': forms.Select(attrs={
                
            }),
            'measurement_model': forms.Select(attrs={
                
            }),
            'is_active': forms.CheckboxInput(attrs={
                
            }),
            'allow_posting': forms.CheckboxInput(attrs={
                
            }),
            'is_tax_affected': forms.CheckboxInput(attrs={
                
            }),
            'tax_classification': forms.Select(attrs={
                
            }),
            'currency': forms.Select(attrs={
                
            }),
            'is_consolidation_account': forms.CheckboxInput(attrs={
                
            }),
            'product_line': forms.TextInput(attrs={
                'placeholder': 'Product line for segment reporting',
               
                'maxlength': '100'
            }),
            'business_unit': forms.Select(attrs={
                
            }),
            'balance_validation_percentage': forms.NumberInput(attrs={
               
                'min': '0.00',
                'max': '100.00',
                'step': '0.01'
            })
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # Filter parent accounts to only show group headers or accounts of same type
        if 'parent_account' in self.fields:
            self.fields['parent_account'].queryset = ChartOfAccounts.objects.filter(
                is_active=True
            ).order_by('account_code')
            self.fields['parent_account'].empty_label = "No Parent (Top Level)"
        
        # Set currency queryset
        if 'currency' in self.fields:
            self.fields['currency'].queryset = Currency.objects.filter(
                is_active=True
            ).order_by('code')
        
        # Set business unit queryset
        if 'business_unit' in self.fields:
            self.fields['business_unit'].queryset = BusinessUnit.objects.filter(
                is_active=True
            ).order_by('name')
            self.fields['business_unit'].empty_label = "No Business Unit"
        
        # Set default values
        if not self.instance.pk:  # New instance
            self.fields['is_active'].initial = True
            self.fields['allow_posting'].initial = True
            self.fields['ifrs17_component'].initial = 'NONE'
            self.fields['insurance_contract_type'].initial = 'NONE'
            self.fields['measurement_model'].initial = 'NONE'
            self.fields['balance_validation_percentage'].initial = Decimal('10.00')
    
    def clean_account_code(self):
        """Validate account code format"""
        account_code = self.cleaned_data.get('account_code')
        if account_code:
            import re
            if not re.match(r'^\d{4}(\.\d{3})?$', account_code):
                raise ValidationError('Account code must be in format 1010 or 1010.100')
        return account_code
    
    def clean_parent_account(self):
        """Validate parent account relationship"""
        parent_account = self.cleaned_data.get('parent_account')
        account_code = self.cleaned_data.get('account_code')
        
        if parent_account and account_code:
            # Check hierarchy depth
            if parent_account.level >= 4:
                raise ValidationError('Maximum hierarchy depth (4 levels) would be exceeded')
            
            # Check account code ordering
            if parent_account.account_code >= account_code:
                raise ValidationError('Child account code must be greater than parent account code')
            
            # Prevent circular references
            if self.instance.pk and parent_account.pk == self.instance.pk:
                raise ValidationError('Account cannot be its own parent')
        
        return parent_account
    
    def clean(self):
        """Cross-field validation"""
        cleaned_data = super().clean()
        is_group_header = cleaned_data.get('is_group_header')
        allow_posting = cleaned_data.get('allow_posting')
        account_type = cleaned_data.get('account_type')
        financial_statement_category = cleaned_data.get('financial_statement_category')
        ifrs17_component = cleaned_data.get('ifrs17_component')
        insurance_contract_type = cleaned_data.get('insurance_contract_type')
        
        # Group headers cannot allow posting
        if is_group_header and allow_posting:
            raise ValidationError({
                'allow_posting': 'Group header accounts cannot allow posting'
            })
        
        # Validate financial statement category matches account type
        if account_type and financial_statement_category:
            valid_combinations = {
                'ASSET': ['BALANCE_SHEET'],
                'LIABILITY': ['BALANCE_SHEET'],
                'EQUITY': ['BALANCE_SHEET'],
                'REVENUE': ['INCOME_STATEMENT'],
                'EXPENSE': ['INCOME_STATEMENT'],
                'INSURANCE_CONTRACT': ['BALANCE_SHEET', 'INCOME_STATEMENT'],
                'REINSURANCE_CONTRACT': ['BALANCE_SHEET', 'INCOME_STATEMENT'],
                'OCI': ['OCI']
            }
            
            if financial_statement_category not in valid_combinations.get(account_type, []):
                raise ValidationError({
                    'financial_statement_category': f'Invalid combination with account type {account_type}'
                })
        
        # Validate IFRS 17 component consistency
        if ifrs17_component != 'NONE' and insurance_contract_type == 'NONE':
            cleaned_data['insurance_contract_type'] = 'INSURANCE'  # Auto-set default
        
        return cleaned_data
    
    def save(self, commit=True):
        """Custom save logic"""
        instance = super().save(commit=False)
        
        # Additional business logic can be added here
        
        if commit:
            instance.save()
        
        return instance


class JournalEntryForm(forms.ModelForm):
    """Form for creating and editing Journal Entries"""
    
    # Custom fields for contract number and cohort group name
    contract_number = forms.CharField(
        required=False,
        max_length=50,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter contract number (optional)',
            'maxlength': '50'
        }),
        help_text="Enter the contract number to link this entry to a specific contract"
    )
    
    cohort_group_name = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter cohort group name (optional)',
            'maxlength': '100'
        }),
        help_text="Enter the cohort group name to link this entry to a specific cohort group"
    )
    
    class Meta:
        model = JournalEntry
        fields = [
            'entry_date',
            'entry_type',
            'description',
            'reference',
            'debit_account',
            'credit_account',
            'amount',
            'currency',
            'exchange_rate',
            'ifrs17_component',
            'product_line',
            'is_active',
            'notes'
        ]
        
        widgets = {
            'entry_date': forms.DateInput(attrs={
                'type': 'date',
                'placeholder': 'Select entry date'
            }),
            'entry_type': forms.Select(attrs={}),
            'description': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter detailed description of the journal entry',
                'maxlength': '500'
            }),
            'reference': forms.TextInput(attrs={
                'placeholder': 'External reference number (optional)',
                'maxlength': '100'
            }),
            'debit_account': forms.Select(attrs={}),
            'credit_account': forms.Select(attrs={}),
            'amount': forms.NumberInput(attrs={
                'min': '0.01',
                'step': '0.01',
                'placeholder': '0.00'
            }),
            'currency': forms.Select(attrs={}),
            'exchange_rate': forms.NumberInput(attrs={
                'min': '0.000001',
                'step': '0.000001',
                'placeholder': '1.000000'
            }),
            'ifrs17_component': forms.Select(attrs={}),
            'product_line': forms.TextInput(attrs={
                'placeholder': 'Product line for segment reporting',
                'maxlength': '100'
            }),
            'is_active': forms.CheckboxInput(attrs={}),
            'notes': forms.Textarea(attrs={
                'rows': 2,
                'placeholder': 'Additional notes (optional)'
            })
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # Filter accounts to only show those that allow posting
        if 'debit_account' in self.fields:
            self.fields['debit_account'].queryset = ChartOfAccounts.objects.filter(
                is_active=True,
                allow_posting=True
            ).order_by('account_code')
            self.fields['debit_account'].empty_label = "Select Debit Account"
        
        if 'credit_account' in self.fields:
            self.fields['credit_account'].queryset = ChartOfAccounts.objects.filter(
                is_active=True,
                allow_posting=True
            ).order_by('account_code')
            self.fields['credit_account'].empty_label = "Select Credit Account"
        
        # Set currency queryset
        if 'currency' in self.fields:
            self.fields['currency'].queryset = Currency.objects.filter(
                is_active=True
            ).order_by('code')
        
        # Populate custom fields if editing existing instance
        if self.instance.pk:
            if self.instance.contract:
                self.fields['contract_number'].initial = self.instance.contract.contract_number
            if self.instance.cohort_group:
                self.fields['cohort_group_name'].initial = self.instance.cohort_group.name
        
        # Make required fields explicit
        self.fields['entry_date'].required = True
        self.fields['entry_type'].required = True
        self.fields['description'].required = True
        self.fields['debit_account'].required = True
        self.fields['credit_account'].required = True
        self.fields['amount'].required = True
        self.fields['currency'].required = True
        
        # Set default exchange rate
        if not self.instance.pk:
            self.fields['exchange_rate'].initial = 1.000000
    
    def clean(self):
        cleaned_data = super().clean()
        debit_account = cleaned_data.get('debit_account')
        credit_account = cleaned_data.get('credit_account')
        amount = cleaned_data.get('amount')
        contract_number = cleaned_data.get('contract_number')
        cohort_group_name = cleaned_data.get('cohort_group_name')
        
        # Validate that debit and credit accounts are different
        if debit_account and credit_account and debit_account == credit_account:
            raise forms.ValidationError("Debit and credit accounts must be different")
        
        # Validate amount is positive
        if amount and amount <= 0:
            raise forms.ValidationError("Entry amount must be positive")
        
        # Lookup and validate contract if contract_number is provided
        if contract_number:
            from insurance_contracts.models import InsuranceContract
            try:
                contract = InsuranceContract.objects.get(
                    contract_number=contract_number.strip(),
                    contract_status='ACTIVE'
                )
                cleaned_data['contract'] = contract
            except InsuranceContract.DoesNotExist:
                raise forms.ValidationError(f"No active contract found with number '{contract_number}'")
            except InsuranceContract.MultipleObjectsReturned:
                raise forms.ValidationError(f"Multiple contracts found with number '{contract_number}'. Please contact administrator.")
        
        # Lookup and validate cohort group if cohort_group_name is provided
        if cohort_group_name:
            from insurance_contracts.models import CohortGroup
            try:
                cohort_group = CohortGroup.objects.get(
                    name=cohort_group_name.strip(),
                    is_active=True
                )
                cleaned_data['cohort_group'] = cohort_group
            except CohortGroup.DoesNotExist:
                raise forms.ValidationError(f"No active cohort group found with name '{cohort_group_name}'")
            except CohortGroup.MultipleObjectsReturned:
                raise forms.ValidationError(f"Multiple cohort groups found with name '{cohort_group_name}'. Please contact administrator.")
        
        return cleaned_data
    
    def save(self, commit=True):
        instance = super().save(commit=False)
        
        # Set contract and cohort_group from cleaned data if they were looked up
        if hasattr(self, 'cleaned_data'):
            if 'contract' in self.cleaned_data:
                instance.contract = self.cleaned_data['contract']
            if 'cohort_group' in self.cleaned_data:
                instance.cohort_group = self.cleaned_data['cohort_group']
        
        if commit:
            instance.save()
        return instance


class ChartOfAccountsFilterForm(forms.Form):
    """Filter form for Chart of Accounts list view"""
    
    account_code = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Search by account code',
            
        })
    )
    
    account_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Search by account name',
            
        })
    )
    
    account_type = forms.ChoiceField(
        required=False,
        choices=[('', 'All Account Types')] + ChartOfAccounts.ACCOUNT_TYPE_CHOICES,
        widget=forms.Select(attrs={
            
        })
    )
    
    ifrs17_component = forms.ChoiceField(
        required=False,
        choices=[('', 'All Components')] + IFRS17_COMPONENT_CHOICES,
        widget=forms.Select(attrs={
            
        })
    )
    
    is_active = forms.ChoiceField(
        required=False,
        choices=[
            ('', 'All'),
            ('true', 'Active Only'),
            ('false', 'Inactive Only')
        ],
        widget=forms.Select(attrs={
            
        })
    )
    
    parent_account = forms.ModelChoiceField(
        queryset=ChartOfAccounts.objects.filter(is_active=True).order_by('account_code'),
        required=False,
        empty_label="All Parent Accounts",
        widget=forms.Select(attrs={
            
        })
    )
    
    business_unit = forms.ModelChoiceField(
        queryset=BusinessUnit.objects.filter(is_active=True).order_by('name'),
        required=False,
        empty_label="All Business Units",
        widget=forms.Select(attrs={
            
        })
    )
