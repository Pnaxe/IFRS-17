from insurance_contracts.models import ProductType

def measurement_models(request):
    """
    Global context processor to check if there are product types with specific measurement models.
    Returns boolean flags for GMM, PAA, and VFA to conditionally show/hide template fields.
    """
    try:
        # Check if any ProductType exists with each measurement model
        has_gmm = ProductType.objects.filter(measurement_model='GMM').exists()
        has_paa = ProductType.objects.filter(measurement_model='PAA').exists()
        has_vfa = ProductType.objects.filter(measurement_model='VFA').exists()
        
        return {
            'has_gmm_products': has_gmm,
            'has_paa_products': has_paa,
            'has_vfa_products': has_vfa,
            'has_any_measurement_model': has_gmm or has_paa or has_vfa,
        }
    except Exception:
        # Return False values if there's any error (e.g., during migrations)
        return {
            'has_gmm_products': False,
            'has_paa_products': False,
            'has_vfa_products': False,
            'has_any_measurement_model': False,
        }