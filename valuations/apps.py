from django.apps import AppConfig


class EnterpriseValuationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'valuations'
    verbose_name = 'Enterprise Valuations'
    
    def ready(self):
        """Import signal handlers when the app is ready."""
        try:
            import valuations.signals
        except ImportError:
            pass