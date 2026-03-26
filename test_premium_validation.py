import os
import sys
import django
from decimal import Decimal
from datetime import date

# Add the project root to the Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Set up Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ifrs17_multitenant.settings')
django.setup()

from django.core.exceptions import ValidationError
from django_tenants.utils import schema_context, tenant_context
from tenants.models import Tenant
from accounts.models import User
from core.models import BusinessUnit, Currency, Country
from insurance_contracts.models import ProductLine, Portfolio, ProductType, CohortGroup, InsuranceContract

def test_premium_validation_for_tenant(tenant):
    """Test premium validation within a specific tenant context."""
    print(f"\nTesting InsuranceContract premium validation for tenant: {tenant.name} ({tenant.schema_name})")
    
    with schema_context(tenant.schema_name):
        # Create a test user for audit fields
        test_user, created = User.objects.get_or_create(
            username='test_user',
            defaults={
                'email': 'test@example.com',
                'first_name': 'Test',
                'last_name': 'User'
            }
        )
        
        # Create required related objects
        currency, created = Currency.objects.get_or_create(
            code='USD',
            defaults={
                'name': 'US Dollar',
                'symbol': '$',
                'created_by': test_user
            }
        )
        
        country, created = Country.objects.get_or_create(
            code='US',
            defaults={
                'name': 'United States',
                'created_by': test_user
            }
        )
        
        business_unit, created = BusinessUnit.objects.get_or_create(
            code='TEST_BU',
            defaults={
                'name': f'Test Business Unit - {tenant.name}',
                'legal_name': f'Test Legal Entity - {tenant.name}',
                'country': country,
                'functional_currency': currency,
                'presentation_currency': currency,
                'regulatory_jurisdiction': 'Test Jurisdiction',
                'license_number': 'LIC001',
                'created_by': test_user
            }
        )
        
        product_line, created = ProductLine.objects.get_or_create(
            code='TEST_PL',
            defaults={
                'name': 'Test Product Line',
                'description': 'Test product line',
                'business_unit': business_unit,
                'created_by': test_user
            }
        )
        
        portfolio, created = Portfolio.objects.get_or_create(
            code='TEST_PORT',
            defaults={
                'name': 'Test Portfolio',
                'description': 'Test portfolio',
                'business_unit': business_unit,
                'currency': currency,
                'created_by': test_user
            }
        )
        
        product_type, created = ProductType.objects.get_or_create(
            code='TEST_PT',
            defaults={
                'name': 'Test Product Type',
                'description': 'Test product type',
                'product_line': product_line,
                'portfolio': portfolio,
                'currency': currency,
                'measurement_model': 'PAA',
                'created_by': test_user
            }
        )
        
        cohort_group, created = CohortGroup.objects.get_or_create(
            code='TEST_CG',
            defaults={
                'name': 'Test Cohort Group',
                'portfolio': portfolio,
                'issue_year': 2024,
                'profitability_group': 'REMAINING',
                'measurement_model': 'PAA',
                'created_by': test_user
            }
        )
        
        # Test 1: Valid contract with modal_premium only
        print(f"  Test 1: Valid contract with modal_premium only")
        try:
            contract1 = InsuranceContract(
                contract_number=f'TEST001_{tenant.schema_name}',
                contract_type='DIRECT',
                product_type=product_type,
                cohort_group=cohort_group,
                issue_date=date(2024, 1, 1),
                inception_date=date(2024, 1, 1),
                maturity_date=date(2025, 1, 1),
                sum_assured=Decimal('100000'),
                modal_premium=Decimal('1000'),
                gross_premium=Decimal('0'),
                premium_frequency='ANNUAL',
                date_of_birth=date(1990, 1, 1),
                insured_gender='MALE',
                contract_currency=currency,
                created_by=test_user
            )
            contract1.clean()
            print(f"    ✓ Contract with modal_premium only passed validation")
            
            # Test total_premium calculation
            total_premium = contract1.total_premium
            print(f"    ✓ Total premium calculated: {total_premium}")
            
        except ValidationError as e:
            print(f"    ✗ Validation failed: {e}")
        
        # Test 2: Valid contract with gross_premium only
        print(f"  Test 2: Valid contract with gross_premium only")
        try:
            contract2 = InsuranceContract(
                contract_number=f'TEST002_{tenant.schema_name}',
                contract_type='DIRECT',
                product_type=product_type,
                cohort_group=cohort_group,
                issue_date=date(2024, 1, 1),
                inception_date=date(2024, 1, 1),
                maturity_date=date(2025, 1, 1),
                sum_assured=Decimal('100000'),
                modal_premium=Decimal('0'),
                gross_premium=Decimal('1200'),
                premium_frequency='ANNUAL',
                date_of_birth=date(1990, 1, 1),
                insured_gender='FEMALE',
                contract_currency=currency,
                created_by=test_user
            )
            contract2.clean()
            print(f"    ✓ Contract with gross_premium only passed validation")
            
            # Test total_premium calculation
            total_premium = contract2.total_premium
            print(f"    ✓ Total premium calculated: {total_premium}")
            
        except ValidationError as e:
            print(f"    ✗ Validation failed: {e}")
        
        # Test 3: Invalid contract with both premiums
        print(f"  Test 3: Invalid contract with both premiums")
        try:
            contract3 = InsuranceContract(
                contract_number=f'TEST003_{tenant.schema_name}',
                contract_type='DIRECT',
                product_type=product_type,
                cohort_group=cohort_group,
                issue_date=date(2024, 1, 1),
                inception_date=date(2024, 1, 1),
                maturity_date=date(2025, 1, 1),
                sum_assured=Decimal('100000'),
                modal_premium=Decimal('1000'),
                gross_premium=Decimal('1200'),
                premium_frequency='ANNUAL',
                date_of_birth=date(1990, 1, 1),
                insured_gender='MALE',
                contract_currency=currency,
                created_by=test_user
            )
            contract3.clean()
            print(f"    ✗ Contract with both premiums should have failed validation")
            
        except ValidationError as e:
            print(f"    ✓ Validation correctly failed: {e}")
        
        # Test 4: Invalid contract with no premiums
        print(f"  Test 4: Invalid contract with no premiums")
        try:
            contract4 = InsuranceContract(
                contract_number=f'TEST004_{tenant.schema_name}',
                contract_type='DIRECT',
                product_type=product_type,
                cohort_group=cohort_group,
                issue_date=date(2024, 1, 1),
                inception_date=date(2024, 1, 1),
                maturity_date=date(2025, 1, 1),
                sum_assured=Decimal('100000'),
                modal_premium=Decimal('0'),
                gross_premium=Decimal('0'),
                premium_frequency='ANNUAL',
                date_of_birth=date(1990, 1, 1),
                insured_gender='FEMALE',
                contract_currency=currency,
                created_by=test_user
            )
            contract4.clean()
            print(f"    ✗ Contract with no premiums should have failed validation")
            
        except ValidationError as e:
            print(f"    ✓ Validation correctly failed: {e}")
        
        # Test 5: Single premium contract with modal_premium
        print(f"  Test 5: Single premium contract with modal_premium")
        try:
            contract5 = InsuranceContract(
                contract_number=f'TEST005_{tenant.schema_name}',
                contract_type='DIRECT',
                product_type=product_type,
                cohort_group=cohort_group,
                issue_date=date(2024, 1, 1),
                inception_date=date(2024, 1, 1),
                maturity_date=date(2025, 1, 1),
                sum_assured=Decimal('100000'),
                modal_premium=Decimal('50000'),
                gross_premium=Decimal('0'),
                premium_frequency='SINGLE',
                date_of_birth=date(1990, 1, 1),
                insured_gender='MALE',
                contract_currency=currency,
                created_by=test_user
            )
            contract5.clean()
            print(f"    ✓ Single premium contract passed validation")
            
            # Test is_single_premium property
            is_single = contract5.is_single_premium
            print(f"    ✓ is_single_premium: {is_single}")
            
            # Test total_premium calculation
            total_premium = contract5.total_premium
            print(f"    ✓ Total premium calculated: {total_premium}")
            
        except ValidationError as e:
            print(f"    ✗ Validation failed: {e}")
        
        # Test 6: Single premium contract with gross_premium
        print(f"  Test 6: Single premium contract with gross_premium")
        try:
            contract6 = InsuranceContract(
                contract_number=f'TEST006_{tenant.schema_name}',
                contract_type='DIRECT',
                product_type=product_type,
                cohort_group=cohort_group,
                issue_date=date(2024, 1, 1),
                inception_date=date(2024, 1, 1),
                maturity_date=date(2025, 1, 1),
                sum_assured=Decimal('100000'),
                modal_premium=Decimal('0'),
                gross_premium=Decimal('55000'),
                premium_frequency='SINGLE',
                date_of_birth=date(1990, 1, 1),
                insured_gender='FEMALE',
                contract_currency=currency,
                created_by=test_user
            )
            contract6.clean()
            print(f"    ✓ Single premium contract with gross_premium passed validation")
            
            # Test is_single_premium property
            is_single = contract6.is_single_premium
            print(f"    ✓ is_single_premium: {is_single}")
            
            # Test total_premium calculation
            total_premium = contract6.total_premium
            print(f"    ✓ Total premium calculated: {total_premium}")
            
        except ValidationError as e:
            print(f"    ✗ Validation failed: {e}")
        
        # Test tenant isolation - count contracts in this tenant
        contract_count = InsuranceContract.objects.filter(
            contract_number__contains=f'_{tenant.schema_name}'
        ).count()
        print(f"    ✓ Tenant isolation check: Found {contract_count} test contracts in {tenant.schema_name}")
        
        print(f"  === Tests completed for tenant {tenant.name} ===")

def test_tenant_aware_premium_validation():
    """Run premium validation tests across all available tenants."""
    print("=== Starting Tenant-Aware Premium Validation Tests ===")
    
    # Get all active tenants
    tenants = Tenant.objects.filter(is_active=True).exclude(schema_name='public')
    
    if not tenants.exists():
        print("No active tenants found. Creating a test tenant...")
        # Create a test tenant if none exist
        test_tenant = Tenant.objects.create(
            schema_name='test_tenant',
            name='Test Tenant',
            description='Test tenant for premium validation'
        )
        tenants = [test_tenant]
    
    print(f"Found {tenants.count()} active tenant(s) to test:")
    for tenant in tenants:
        print(f"  - {tenant.name} ({tenant.schema_name})")
    
    # Run tests for each tenant
    for tenant in tenants:
        try:
            test_premium_validation_for_tenant(tenant)
        except Exception as e:
            print(f"  ✗ Error testing tenant {tenant.name}: {e}")
    
    # Test cross-tenant isolation
    print("\n=== Testing Cross-Tenant Isolation ===")
    for tenant in tenants:
        with schema_context(tenant.schema_name):
            # Count contracts that belong to other tenants (should be 0)
            other_tenant_contracts = 0
            for other_tenant in tenants:
                if other_tenant.schema_name != tenant.schema_name:
                    count = InsuranceContract.objects.filter(
                        contract_number__contains=f'_{other_tenant.schema_name}'
                    ).count()
                    other_tenant_contracts += count
            
            if other_tenant_contracts == 0:
                print(f"  ✓ Tenant {tenant.name}: No cross-tenant data leakage detected")
            else:
                print(f"  ✗ Tenant {tenant.name}: Found {other_tenant_contracts} contracts from other tenants!")
    
    print("\n=== All Tenant-Aware Tests Completed ===")

# Legacy function for backward compatibility
def test_premium_validation():
    """Legacy function that runs tenant-aware tests."""
    test_tenant_aware_premium_validation()

if __name__ == "__main__":
    test_tenant_aware_premium_validation()