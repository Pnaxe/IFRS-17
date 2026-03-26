from django.db import models


# Create your models here.
class Dashboard(models.Model):
    """Base model for dashboard functionality"""
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True