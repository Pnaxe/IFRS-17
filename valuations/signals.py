"""
Django signals for the valuations app.
"""
import logging
from decimal import Decimal
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from .models import JournalEntry, GeneralLedger, ChartOfAccounts
from .services import get_or_create_suspense_account

logger = logging.getLogger('ifrs17_multitenant')

@receiver(post_save, sender=JournalEntry)
def create_general_ledger_entries(sender, instance, created, **kwargs):
    """
    Signal handler to automatically create GeneralLedger entries 
    when a new JournalEntry is created.
    
    Args:
        sender: The model class (JournalEntry)
        instance: The actual instance being saved
        created: Boolean indicating if this is a new instance
        **kwargs: Additional keyword arguments
    """
    # Only create GL entries for new JournalEntry instances
    if not created:
        return
    
    # Create corresponding General Ledger entries
    with transaction.atomic():
        # Create debit entry in General Ledger
        GeneralLedger.objects.create(
            journal_entry=instance,  # Link to the journal entry
            account=instance.debit_account,
            entry_number=instance.entry_number,
            entry_date=instance.entry_date,
            posting_date=instance.posting_date,
            entry_source='IFRS17_ENGINE',
            entry_status='POSTED' if instance.status == 'POSTED' else 'DRAFT',
            debit_amount=instance.amount,
            credit_amount=Decimal('0.00'),
            debit_amount_functional=instance.functional_currency_amount,
            credit_amount_functional=Decimal('0.00'),
            transaction_currency=instance.currency,
            exchange_rate=instance.exchange_rate,
            ifrs17_component=instance.ifrs17_component,
            measurement_model=_get_measurement_model(instance.ifrs17_component),
            is_insurance_contract_entry=True,
            reference=instance.reference,
            description=f"Debit entry for JE {instance.entry_number}: {instance.description}",
            narrative=f"Journal Entry: {instance.description}",
            batch_id=instance.batch_id,
            contract=instance.contract,
            cohort_group=instance.cohort_group,
            prepared_by=instance.prepared_by,
            approved_by=instance.approved_by,
            posted_by=instance.posted_by,
            created_by=instance.created_by,
            prepared_date=instance.created_at,
            approved_date=instance.approved_date,
            posted_date=instance.posted_date
        )
        
        # Create credit entry in General Ledger
        GeneralLedger.objects.create(
            journal_entry=instance,  # Link to the journal entry
            account=instance.credit_account,
            entry_number=instance.entry_number,
            entry_date=instance.entry_date,
            posting_date=instance.posting_date,
            entry_source='IFRS17_ENGINE',
            entry_status='POSTED' if instance.status == 'POSTED' else 'DRAFT',
            debit_amount=Decimal('0.00'),
            credit_amount=instance.amount,
            debit_amount_functional=Decimal('0.00'),
            credit_amount_functional=instance.functional_currency_amount,
            transaction_currency=instance.currency,
            exchange_rate=instance.exchange_rate,
            ifrs17_component=instance.ifrs17_component,
            measurement_model=_get_measurement_model(instance.ifrs17_component),
            is_insurance_contract_entry=True,
            reference=instance.reference,
            description=f"Credit entry for JE {instance.entry_number}: {instance.description}",
            narrative=f"Journal Entry: {instance.description}",
            batch_id=instance.batch_id,
            contract=instance.contract,
            cohort_group=instance.cohort_group,
            prepared_by=instance.prepared_by,
            approved_by=instance.approved_by,
            created_by=instance.created_by,
            posted_by=instance.posted_by,
            prepared_date=instance.created_at,
            approved_date=instance.approved_date,
            posted_date=instance.posted_date
        )


@receiver(post_save, sender=JournalEntry)
def update_general_ledger_status(sender, instance, created, **kwargs):
    """
    Signal handler to update GeneralLedger entry status when JournalEntry status changes.
    
    Args:
        sender: The model class (JournalEntry)
        instance: The actual instance being saved
        created: Boolean indicating if this is a new instance
        **kwargs: Additional keyword arguments
    """
    # Skip if this is a new instance (handled by create_general_ledger_entries)
    if created:
        return
    
    # Map JournalEntry status to GeneralLedger status
    status_mapping = {
        'DRAFT': 'DRAFT',
        'PENDING': 'DRAFT',
        'APPROVED': 'DRAFT',
        'POSTED': 'POSTED',
        'REVERSED': 'REVERSED',
        'CANCELLED': 'DRAFT',  # Keep as draft for cancelled entries
    }
    
    # Get the corresponding GeneralLedger status
    gl_status = status_mapping.get(instance.status, 'DRAFT')
    
    # Update all related GeneralLedger entries
    with transaction.atomic():
        GeneralLedger.objects.filter(
            journal_entry=instance
        ).update(
            entry_status=gl_status,
            posting_date=instance.posting_date if instance.status == 'POSTED' else None
        )


def _get_measurement_model(ifrs17_component):
    """
    Determine measurement model based on IFRS 17 component.
    
    Args:
        ifrs17_component: The IFRS 17 component string
        
    Returns:
        str: The corresponding measurement model
    """
    component_to_model = {
        'LRC': 'PAA',
        'LIC': 'PAA', 
        'CSM': 'GMM',
        'RA': 'GMM',
        'LC': 'GMM',
        'PAA': 'PAA',
        'VFA': 'VFA',
        'GMM': 'GMM',
    }
    return component_to_model.get(ifrs17_component, 'NONE')


@receiver(post_save, sender=ChartOfAccounts)
def create_initial_balance_journal_entry(sender, instance: ChartOfAccounts, created, **kwargs):
    """
    Signal handler to create journal entries when initial balance is set on ChartOfAccounts.
    
    Args:
        sender: The model class (ChartOfAccounts)
        instance: The actual instance being saved
        created: Boolean indicating if this is a new instance
        **kwargs: Additional keyword arguments
    """
    # Only process if this is a new instance AND initial balance fields are set
    if not created:
        logger.debug('Already created initial balance journal entry')
        return
    if instance.account_type == 'SUSPENSE':
        logger.debug('SUSPENSE Account noted')
        return

    # Skip if initial balance fields are not set
    if not instance.initial_balance_amount or not instance.initial_balance_date:
        logger.debug(f'No initial balance amount and initial balance date : {instance.account_code}')
        return
    
    # Check if we already created a journal entry for this initial balance
    if hasattr(instance, '_initial_balance_journal_created'):
        logger.debug('Already has a journal entry')
        return
    
    # Prevent infinite recursion
    instance._initial_balance_journal_created = True
    
    try:
        with transaction.atomic():

            suspense_account =get_or_create_suspense_account(user=instance.created_by, currency=instance.currency)
            # Determine the debit/credit accounts based on normal balance
            if instance.normal_balance == 'DEBIT':
                if instance.initial_balance_amount > 0:
                    debit_account = instance
                    credit_account = suspense_account
                else:
                    credit_account = instance
                    debit_account= suspense_account
            else:  # CREDIT
                if instance.initial_balance_amount > 0:
                    debit_account = suspense_account
                    credit_account = instance
                else:
                    credit_account  = suspense_account
                    debit_account = instance
            
            # Create the journal entry
            journal_entry = JournalEntry.objects.create(
                # entry_number=f"OB-{instance.account_code}-{instance.initial_balance_date.strftime('%Y%m%d')}",
                entry_date=instance.initial_balance_date,
                posting_date=instance.initial_balance_date,
                debit_account=debit_account,
                credit_account=credit_account,
                amount=abs(instance.initial_balance_amount),
                currency=instance.currency,
                exchange_rate=Decimal('1.0000'),
                functional_currency_amount=abs(instance.initial_balance_amount),
                entry_type='ADJUSTING',  # Use ADJUSTING instead of CLOSING for opening balances
                status='POSTED',
                ifrs17_component='NONE',
                reference=f"Opening balance for {instance.account_code}",
                description=f"Opening balance entry for account {instance.account_code} - {instance.account_name}",
                notes=f"Automatically generated opening balance entry for account {instance.account_code}",
                source_system='SYSTEM',
                batch_id=f"OPENING-BALANCE-{instance.initial_balance_date.strftime('%Y%m%d')}",
                prepared_by=instance.created_by,
                approved_by=instance.created_by,
                posted_by=instance.created_by,
                created_by=instance.created_by,
            )
            
            # Update the instance to mark that we've created the journal entry
            instance.initial_balance_journal_entry=journal_entry
            instance.save()
            
    except ChartOfAccounts.DoesNotExist:
        logger.debug('CHart of account does not exist')
        # Log error - Equity/Opening Balance account (999999) doesn't exist
        # In a real implementation, you might want to create this account or handle this differently
        pass
    except Exception as e:
        # Log any other errors
        logger.debug(f'error creating initial balance journal entry: {e}')
    finally:
        # Clean up the flag
        if hasattr(instance, '_initial_balance_journal_created'):
            delattr(instance, '_initial_balance_journal_created')