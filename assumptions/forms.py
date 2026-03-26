from django import forms

from assumptions.models import MortalityTable, LapseAssumption, ExpenseAssumption, ExpenseRate, AssumptionSet


class MortalityTableForm(forms.ModelForm):
    class Meta:
        model = MortalityTable
        fields = ['name', 'code',  'description', 'table_type', 'gender', 'smoking_status', 'effective_date',
              'expiry_date', 'country', 'publication_year', 'minimum_age', 'maximum_age', 'base_year',
              'improvement_scale']
        widgets = {
            'effective_date': forms.DateInput(attrs={'type': 'date'}),
            'expiry_date': forms.DateInput(attrs={'type': 'date'}),
        }


class LapseAssumptionForm(forms.ModelForm):
    class Meta:
        model = LapseAssumption
        fields = ['code', 'name', 'description', 'product_type', 'effective_date', 'expiry_date', 'lapse_type', 'base_economic_scenario', 'interest_rate_sensitivity']
        widgets = {
            'effective_date': forms.DateInput(attrs={'type': 'date'}),
            'expiry_date': forms.DateInput(attrs={'type': 'date'}),
        }


class ExpenseAssumptionForm(forms.ModelForm):
    class Meta:
        model = ExpenseAssumption
        fields = ['code', 'name', 'description', 'product_type', 'expense_type', 'calculation_basis', 'inflation_rate', 'escalation_rate', 'effective_date', 'expiry_date']
        widgets = {
            'effective_date': forms.DateInput(attrs={'type': 'date'}),
            'expiry_date': forms.DateInput(attrs={'type': 'date'}),
        }


class ExpenseRateForm(forms.ModelForm):
    class Meta:
        model = ExpenseRate
        fields = ['year', 'expense_rate', 'base_amount']
        widgets = {
            'year': forms.NumberInput(attrs={'min': 1, 'max': 100}),
            'expense_rate': forms.NumberInput(attrs={'step': '0.0001'}),
            'base_amount': forms.NumberInput(attrs={'step': '0.01'}),
        }

class AssumptionSetForm(forms.ModelForm):
    class Meta:
        model = AssumptionSet
        fields = [
            'code',
            'name',
            'description',
            'assumption_date',
            'set_type',
            'mortality_tables',
            'lapse_assumptions',
            'expense_assumptions',
            'discount_curves',
            'risk_adjustments',
        ]

        widgets = {
            'set_type': forms.Select(attrs={}),
            'mortality_tables': forms.CheckboxSelectMultiple(),
            'lapse_assumptions': forms.CheckboxSelectMultiple(),
            'expense_assumptions': forms.CheckboxSelectMultiple(),
            'discount_curves': forms.CheckboxSelectMultiple(),
            'risk_adjustments': forms.CheckboxSelectMultiple(),
            'description': forms.Textarea(attrs={'rows': 3}),
            'assumption_date': forms.DateInput(attrs={'type': 'date'}),
        }
