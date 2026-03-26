from django.apps import AppConfig


class InsuranceContractsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'insurance_contracts'
    
    def ready(self):
        """Import signals when the app is ready"""
        import insurance_contracts.signals
