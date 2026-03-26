from django.db import models
from decimal import Decimal
from core.models import BaseAuditModel
from insurance_contracts.models import InsuranceContract


class BaseValuationResult(BaseAuditModel):
    """
    Abstract base model for valuation results containing common fields
    shared between ContractValuationResult and PAAValuationResult.
    """
    
    valuation_run = models.ForeignKey(
        'ValuationRun',
        on_delete=models.CASCADE
    )
    
    contract = models.ForeignKey(
        InsuranceContract,
        on_delete=models.CASCADE
    )
    
    # Common validation and error tracking
    has_errors = models.BooleanField(
        default=False
    )
    
    error_messages = models.JSONField(
        default=list,
        blank=True
    )
    
    calculation_method = models.CharField(
        max_length=20,
        help_text="Calculation method used (GMM, PAA, etc.)"
    )
    
    class Meta:
        abstract = True
        
    def __str__(self):
        return f"{self.calculation_method} - {self.contract.contract_number} - {self.valuation_run.valuation_date}"