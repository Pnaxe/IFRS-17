from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from dateutil.relativedelta import relativedelta
from decimal import Decimal
from .models import InsuranceContract, PremiumPayment


@receiver(post_save, sender=InsuranceContract)
def create_premium_payments(sender, instance, created, **kwargs):
    """
    Signal to automatically create premium payment records when an insurance contract is created.
    For upfront/single premium contracts, the payment is marked as settled.
    For recurring premium contracts, creates payment schedule based on frequency.
    """

    # Only create payments for newly created insurance contracts (not reinsurance)
    if not created:
        return
    
    # Skip if premium payments already exist for this contract
    if instance.premium_payments.exists():
        return
    try:
        # Handle single/upfront premium contracts
        if instance.premium_frequency in ['SINGLE', 'UPFRONT']:
            create_single_premium_payment(instance)
        else:
            create_recurring_premium_payments(instance)
    except Exception as e:
        print("Error creating premium payment for :", instance, e)


def create_single_premium_payment(contract):
    """
    Create a single premium payment record for upfront/single premium contracts.
    The payment is marked as settled since it's typically paid at inception.
    """
    payment = PremiumPayment.objects.create(
        contract=contract,
        due_date=contract.inception_date,
        payment_date=contract.inception_date,  # Assume paid at inception
        premium_amount=contract.modal_premium,
        payment_amount=contract.modal_premium,
        payment_status='PAID',
        payment_method='ELECTRONIC',  # Default method
        reference_number=f"SINGLE_{contract.contract_number}",
        payment_notes="Single premium payment - automatically settled at contract inception",
        created_by=contract.created_by,
        updated_by=contract.updated_by,
    )
    
    print(f"Created settled single premium payment for contract {contract.contract_number}")
    return payment


def create_recurring_premium_payments(contract):
    """
    Create premium payment schedule for recurring premium contracts.
    Creates payments for the first year or policy term (whichever is shorter).
    """

    print("RUNNING create_recurring_premium_payments")
    
    # Validate that this is not a single/upfront premium contract
    if contract.premium_frequency in ['SINGLE', 'UPFRONT']:
        print(f"Warning: create_recurring_premium_payments called for {contract.premium_frequency} contract {contract.contract_number}")
        return
    
    if not contract.modal_premium or contract.modal_premium <= Decimal('0'):
        print(f"Warning: Invalid modal premium for contract {contract.contract_number}: {contract.modal_premium}")
        return
    
    # Determine how many payments to create initially (first year or full term)
    policy_term_years = contract.policy_term
    payments_to_create_years = min(1, policy_term_years) if policy_term_years > 0 else 1
    
    # Get frequency details
    frequency_info = get_frequency_info(contract.premium_frequency)
    if not frequency_info:
        print(f"Error: Unsupported premium frequency '{contract.premium_frequency}' for contract {contract.contract_number}")
        return
    
    payments_per_year = frequency_info['payments_per_year']
    delta = frequency_info['delta']
    
    # Validate frequency data
    if payments_per_year <= 0:
        print(f"Error: Invalid payments_per_year ({payments_per_year}) for frequency {contract.premium_frequency}")
        return
    
    # Calculate number of payments to create
    total_payments = int(payments_to_create_years * payments_per_year)
    
    if total_payments <= 0:
        print(f"Error: No payments to create for contract {contract.contract_number}")
        return
    
    print(f"Creating {total_payments} payments for {contract.premium_frequency} frequency over {payments_to_create_years} year(s)")
    
    # Create payment records
    current_due_date = contract.inception_date
    payments_created = []
    
    # Check if contract is active to determine payment status
    is_active_contract = contract.is_active
    
    for i in range(total_payments):
        # Check if we're still within the policy term
        if contract.maturity_date and current_due_date > contract.maturity_date:
            print(f"Stopping payment creation at payment #{i+1} - due date {current_due_date} exceeds maturity date {contract.maturity_date}")
            break
        
        # Validate current due date
        if current_due_date < contract.inception_date:
            print(f"Error: Due date {current_due_date} is before inception date {contract.inception_date}")
            break
        
        # For active contracts, mark payments as paid
        if is_active_contract:
            payment_status = 'PAID'
            payment_amount = contract.modal_premium
            payment_date = current_due_date
        else:
            payment_status = 'PENDING'
            payment_amount = None
            payment_date = None
            
        try:
            payment = PremiumPayment.objects.create(
                contract=contract,
                due_date=current_due_date,
                premium_amount=contract.modal_premium,
                payment_amount=payment_amount,
                payment_date=payment_date,
                payment_status=payment_status,
                reference_number=f"REC_{contract.contract_number}_{i+1:03d}",
                payment_notes=f"Recurring premium payment #{i+1} ({contract.premium_frequency})",
                grace_period_days=30,  # Default grace period
                created_by=contract.created_by,
                updated_by=contract.updated_by,
            )
            
            payments_created.append(payment)
            print(f"Created payment #{i+1} due on {current_due_date}")
            
        except Exception as e:
            print(f"Error creating payment #{i+1} for contract {contract.contract_number}: {e}")
            break
        
        # Calculate next due date
        current_due_date += delta
    
    print(f"Created {len(payments_created)} recurring premium payments for contract {contract.contract_number}")
    return payments_created


def get_frequency_info(premium_frequency):
    """
    Get payment frequency information including payments per year and date delta.
    Note: UPFRONT and SINGLE frequencies should not be used for recurring payments.
    """
    frequency_mapping = {
        'ANNUAL': {
            'payments_per_year': 1,
            'delta': relativedelta(years=1)
        },
        'SEMI_ANNUAL': {
            'payments_per_year': 2,
            'delta': relativedelta(months=6)
        },
        'QUARTERLY': {
            'payments_per_year': 4,
            'delta': relativedelta(months=3)
        },
        'MONTHLY': {
            'payments_per_year': 12,
            'delta': relativedelta(months=1)
        }
    }
    
    return frequency_mapping.get(premium_frequency)