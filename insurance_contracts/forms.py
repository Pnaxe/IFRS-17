from django import forms
from django.forms import ModelForm, TextInput, Select, DateInput, Textarea, CheckboxInput, NumberInput, SelectMultiple
from .models import ProductLine, ProductType, Portfolio, CohortGroup, InsuranceContract, Claim, ClaimPayment, PremiumPayment, Commission, IFRS17ValidationSession


class ProductLineForm(ModelForm):
    """Form for creating and updating Product Lines"""
    
    class Meta:
        model = ProductLine
        fields = [
            'code', 'name', 'description', 'business_unit', 'is_active'
        ]
        widgets = {
            'code': TextInput(attrs={
                'placeholder': 'Enter product line code'
            }),
            'name': TextInput(attrs={
                'placeholder': 'Enter product line name'
            }),
            'description': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter description'
            }),
            'business_unit': Select(attrs={}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make certain fields required
        self.fields['code'].required = True
        self.fields['name'].required = True
        self.fields['business_unit'].required = True


class PortfolioForm(ModelForm):
    """Form for creating and updating Portfolios"""
    
    class Meta:
        model = Portfolio
        fields = [
            'code', 'name', 'description', 'business_unit', 'risk_profile', 'currency'
        ]
        widgets = {
            'code': TextInput(attrs={
                'placeholder': 'Enter portfolio code'
            }),
            'name': TextInput(attrs={
                'placeholder': 'Enter portfolio name'
            }),
            'description': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter description'
            }),
            'business_unit': Select(attrs={}),
            'risk_profile': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Describe similar risks managed together'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make certain fields required
        self.fields['code'].required = True
        self.fields['name'].required = True
        self.fields['business_unit'].required = True


class ProductTypeForm(ModelForm):
    """Form for creating and updating Product Types"""
    
    class Meta:
        model = ProductType
        fields = [
            'code',
            'name',
            'description',
            'product_line',
            'portfolio',
            'currency',
            'measurement_model',
            'coverage_period_months',
            'risk_adjustment_rate',
            'expected_loss_ratio',
            'premium_pattern',
            'development_factor',
            'has_discretionary_participation',
            'minimum_sum_assured',
            'maximum_sum_assured',
            'minimum_age',
            'maximum_age'
        ]
        widgets = {
            'code': TextInput(attrs={
                'placeholder': 'Enter product type code'
            }),
            'name': TextInput(attrs={
                'placeholder': 'Enter product type name'
            }),
            'description': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter description'
            }),
            'product_line': Select(attrs={}),
            'currency': Select(attrs={}),
            'measurement_model': Select(attrs={}),
            'coverage_period_months': TextInput(attrs={
                'type': 'number',
                'min': '1',
                'placeholder': 'Enter coverage period in months'
            }),
            'has_discretionary_participation': CheckboxInput(attrs={}),
            'minimum_sum_assured': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter minimum sum assured'
            }),
            'maximum_sum_assured': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter maximum sum assured'
            }),
            'minimum_age': TextInput(attrs={
                'type': 'number',
                'min': '0',
                'max': '120',
                'placeholder': 'Enter minimum age'
            }),
            'maximum_age': TextInput(attrs={
                'type': 'number',
                'min': '0',
                'max': '120',
                'placeholder': 'Enter maximum age'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make certain fields required
        self.fields['code'].required = True
        self.fields['name'].required = True
        self.fields['product_line'].required = True
        self.fields['currency'].required = True
        self.fields['measurement_model'].required = True
        self.fields['coverage_period_months'].required = True


class CohortGroupForm(ModelForm):
    """Form for creating and updating Cohort Groups"""
    
    class Meta:
        model = CohortGroup
        fields = [
            'code', 'name', 'portfolio',
            'issue_year', 'issue_quarter', 'profitability_group', 'measurement_model',
            'valuation_status'
        ]
        widgets = {
            'code': TextInput(attrs={
                'placeholder': 'Enter cohort group code'
            }),
            'name': TextInput(attrs={
                'placeholder': 'Enter cohort group name'
            }),
            'portfolio': Select(attrs={}),
            'issue_year': TextInput(attrs={
                'type': 'number',
                'min': '2000',
                'max': '2050',
                'placeholder': 'Enter issue year'
            }),
            'issue_quarter': Select(attrs={}),
            'issue_month': Select(attrs={}),
            'profitability_group': Select(attrs={}),
            'valuation_status': Select(attrs={})
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make certain fields required
        self.fields['code'].required = True
        self.fields['name'].required = True
        self.fields['portfolio'].required = True
        self.fields['issue_year'].required = True


class InsuranceContractForm(ModelForm):
    """Form for creating and updating Insurance Contracts"""
    
    class Meta:
        model = InsuranceContract
        fields = [
            'contract_number',
            'cohort_group',
            'product_type', 'contract_type', 'contract_status',
            'inception_date', 'issue_date', 'maturity_date',
            'sum_assured', 'modal_premium', 'premium_frequency', 
            'date_of_birth', 'insured_gender', 'insured_smoking_status', 
            'contract_currency',
            'reinsurance_type', 'reinsurer_name', 'reinsurer_rating',
            'coverage_percentage', 'retention_amount', 'limit_amount',
            'reinsurance_premium_amount', 'commission_amount', 'reinsurance_share', 'reinsurance_commission_amount', 'profit_commission_amount',
            'cedent', 'reinsurance_contract',
            'riders', 'bonus_options', 'surrender_charge_schedule'
        ]
        widgets = {
            'contract_number': TextInput(attrs={
                'placeholder': 'Enter contract number'
            }),
            'cohort_group': Select(attrs={}),
            'product_type': Select(attrs={}),
            'contract_type': Select(attrs={}),
            'contract_status': Select(attrs={}),
            'inception_date': DateInput(attrs={
                'type': 'date'
            }),
            'issue_date': DateInput(attrs={
                'type': 'date'
            }),
            'maturity_date': DateInput(attrs={
                'type': 'date'
            }),
            'sum_assured': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter sum assured'
            }),
            'modal_premium': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter modal premium'
            }),
            'premium_frequency': Select(attrs={}),
            'date_of_birth': DateInput(attrs={
                'type': 'date'
            }),
            'insured_gender': Select(attrs={}),
            'insured_smoking_status': Select(attrs={}),
            'contract_currency': Select(attrs={}),
            'reinsurance_type': Select(attrs={}),
            'reinsurer_name': TextInput(attrs={
                'placeholder': 'Enter reinsurer name'
            }),
            'reinsurer_rating': TextInput(attrs={
                'placeholder': 'Enter reinsurer rating (e.g., AAA, AA+)'
            }),
            'coverage_percentage': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter coverage percentage (0-100%)'
            }),
            'retention_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter retention amount'
            }),
            'limit_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter limit amount'
            }),
            'reinsurance_premium_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter reinsurance premium amount'
            }),
            'commission_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter commission amount'
            }),
            'reinsurance_share': TextInput(attrs={
                'type': 'number',
                'step': '0.000001',
                'placeholder': 'Enter reinsurance share (0-100%)'
            }),
            'reinsurance_commission_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter reinsurance commission amount'
            }),
            'profit_commission_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter profit commission amount'
            }),
            'cedent': Select(attrs={}),
            'reinsurance_contract': Select(attrs={}),
            'riders': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter rider codes as JSON list'
            }),
            'bonus_options': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter bonus options as JSON object'
            }),
            'surrender_charge_schedule': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter surrender charge schedule as JSON list'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make certain fields required
        self.fields['contract_number'].required = False
        self.fields['cohort_group'].required = False
        self.fields['contract_type'].required = True
        self.fields['contract_currency'].required = True
        self.fields['contract_status'].required = True
        self.fields['inception_date'].required = True
        self.fields['issue_date'].required = True


class ClaimForm(ModelForm):
    """Form for creating and updating claims"""
    
    class Meta:
        model = Claim
        fields = [
            'claim_id', 'contract', 'claim_date', 'reported_date', 
            'settled_date', 'claim_amount', 'settled_amount', 
            'reinsurer_recovery_amount', 'reinsurer_recovery_date', 
            'assessor_notes'
        ]
        exclude = ['created_by', 'updated_by', 'created_at', 'updated_at']
        widgets = {
            'claim_id': TextInput(attrs={
                'placeholder': 'Enter claim ID'
            }),
            'contract': Select(attrs={}),
            'claim_date': DateInput(attrs={
                'type': 'date'
            }),
            'reported_date': DateInput(attrs={
                'type': 'date'
            }),
            'settled_date': DateInput(attrs={
                'type': 'date'
            }),
            'claim_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter claim amount'
            }),
            'settled_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter settled amount'
            }),
            'reinsurer_recovery_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter recovery amount'
            }),
            'reinsurer_recovery_date': DateInput(attrs={
                'type': 'date'
            }),
            'assessor_notes': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter assessor notes'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set required fields
        self.fields['claim_id'].required = False
        self.fields['contract'].required = True
        self.fields['claim_date'].required = True
        self.fields['reported_date'].required = True
        self.fields['claim_amount'].required = True


class ClaimPaymentForm(ModelForm):
    """Form for creating and updating claim payments"""
    
    class Meta:
        model = ClaimPayment
        fields = '__all__'
        exclude = ['created_by', 'updated_by', 'created_at', 'updated_at']
        widgets = {
            'claim': Select(attrs={}),
            'payment_date': DateInput(attrs={
                'type': 'date'
            }),
            'payment_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter payment amount'
            }),
            'payment_method': Select(attrs={}),
            'reference_number': TextInput(attrs={
                'placeholder': 'Enter reference number'
            }),
            'payee_name': TextInput(attrs={
                'placeholder': 'Enter payee name'
            }),
            'bank_details': Textarea(attrs={
                'rows': 2,
                'placeholder': 'Enter bank details'
            }),
            'payment_notes': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter payment notes'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set required fields
        self.fields['claim'].required = True
        self.fields['payment_date'].required = True
        self.fields['payment_amount'].required = True
        self.fields['payment_method'].required = True
        self.fields['payee_name'].required = True


class PremiumPaymentForm(ModelForm):
    """Form for creating and updating premium payments"""
    
    class Meta:
        model = PremiumPayment
        fields = '__all__'
        exclude = ['created_by', 'updated_by', 'created_at', 'updated_at']
        widgets = {
            'contract': Select(attrs={}),
            'due_date': DateInput(attrs={
                'type': 'date'
            }),
            'payment_date': DateInput(attrs={
                'type': 'date'
            }),
            'premium_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter premium amount'
            }),
            'payment_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter payment amount'
            }),
            'late_fees': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter late fees'
            }),
            'payment_method': Select(attrs={}),
            'payment_status': Select(attrs={}),
            'reference_number': TextInput(attrs={
                'placeholder': 'Enter reference number'
            }),
            'payment_notes': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter payment notes'
            }),
            'grace_period_days': TextInput(attrs={
                'type': 'number',
                'min': '0',
                'placeholder': 'Enter grace period days'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set required fields
        self.fields['contract'].required = True
        self.fields['due_date'].required = True
        self.fields['premium_amount'].required = True
        self.fields['payment_status'].required = True


class CommissionForm(ModelForm):
    """Form for creating and updating Commissions"""
    
    class Meta:
        model = Commission
        fields = [
            'contract', 'commission_type', 'base_amount', 'commission_rate', 
            'commission_amount', 'paid_amount', 'due_date', 'payment_date',
            'payment_status', 'payee_name', 'payee_code', 'reference_number', 'notes'
        ]
        widgets = {
            'contract': Select(attrs={}),
            'commission_type': Select(attrs={}),
            'base_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter base amount'
            }),
            'commission_rate': TextInput(attrs={
                'type': 'number',
                'step': '0.000001',
                'min': '0',
                'max': '1',
                'placeholder': 'Enter commission rate (0-1)'
            }),
            'commission_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter commission amount'
            }),
            'paid_amount': TextInput(attrs={
                'type': 'number',
                'step': '0.01',
                'placeholder': 'Enter paid amount'
            }),
            'due_date': DateInput(attrs={
                'type': 'date'
            }),
            'payment_date': DateInput(attrs={
                'type': 'date'
            }),
            'payment_status': Select(attrs={}),
            'payee_name': TextInput(attrs={
                'placeholder': 'Enter payee name'
            }),
            'payee_code': TextInput(attrs={
                'placeholder': 'Enter payee code'
            }),
            'reference_number': TextInput(attrs={
                'placeholder': 'Enter reference number'
            }),
            'notes': Textarea(attrs={
                'rows': 3,
                'placeholder': 'Enter notes'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make certain fields required
        self.fields['contract'].required = True
        self.fields['commission_type'].required = True
        self.fields['base_amount'].required = True
        self.fields['commission_rate'].required = True
        self.fields['commission_amount'].required = True
        self.fields['due_date'].required = True
        self.fields['payee_name'].required = True


class ValidationSessionForm(ModelForm):
    """Form for creating and updating Validation Sessions"""
    
    class Meta:
        model = IFRS17ValidationSession
        fields = [
            'session_name', 'validation_type', 'validation_scope', 
            'target_portfolio', 'target_product_type', 'target_cohort_group', 
            'target_business_unit', 'contract_number_from', 'contract_number_to',
            'inception_date_from', 'inception_date_to'
        ]
        widgets = {
            'session_name': TextInput(attrs={
                'placeholder': 'Enter validation session name'
            }),
            'validation_type': Select(attrs={}),
            'validation_scope': Select(attrs={}),
            'target_portfolio': Select(attrs={}),
            'target_product_type': Select(attrs={}),
            'target_cohort_group': Select(attrs={}),
            'target_business_unit': Select(attrs={}),
            'contract_number_from': TextInput(attrs={
                'placeholder': 'Enter starting contract number'
            }),
            'contract_number_to': TextInput(attrs={
                'placeholder': 'Enter ending contract number'
            }),
            'inception_date_from': DateInput(attrs={
                'type': 'date'
            }),
            'inception_date_to': DateInput(attrs={
                'type': 'date'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make certain fields required
        self.fields['session_name'].required = True
        self.fields['validation_type'].required = True
        self.fields['validation_scope'].required = True