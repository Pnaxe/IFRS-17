import uuid

from django.db import models

from accounts.models import User


class BaseAuditModel(models.Model):
    """Base model with audit fields for all entities"""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='%(class)s_created')
    updated_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='%(class)s_updated', null=True,
                                   blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    version = models.PositiveIntegerField(default=1)
    notes = models.TextField(blank=True, null=True)

    class Meta:
        abstract = True