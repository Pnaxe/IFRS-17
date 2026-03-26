#!/usr/bin/env python
"""
Test script for IFRS 17 validation system.
This script tests the validation methods and service class with sample data.
"""

import os
import sys
import django
from decimal import Decimal
from datetime import date, datetime, timedelta

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ifrs17_multitenant.settings')
django.setup()

from django.contrib.auth import get_user_model
from insurance_contracts.models import (
    Portfolio, ProductType, CohortGroup, Claim, PremiumPayment,
    IFRS17ValidationService, IFRS17ValidationSession
)
from core.models import BusinessUnit, Currency, Country

User = get_user_model()

def create_test_data():
    """Create sample test data for validation testing."""
    print("Creating test data...")
    
    # Create or get test user
    user, created = User.objects.get_or_create(
        username='test_validator',
        defaults={'email': 'test@example.com', 'first_name': 'Test', 'last_name': 'Validator'}
    )
    
    # Create or get business unit
    business_unit, created = BusinessUnit.objects.get_or_create(
        code='TEST_BU',
        defaults={'name': 'Test Business Unit', 'description': 'Test business unit for validation'}
    )
    
    # Create or get currency
    currency, created = Currency.objects.get_or_create(
        code='USD',
        defaults={'name': 'US Dollar', 'symbol': '$'}
    )
    
    # Create test portfolio
    portfolio, created = Portfolio.objects.get_or_create(
        code='TEST_PORTFOLIO',
        defaults={
            'name': 'Test Portfolio',
            'description': 'Test portfolio for validation',
            'business_unit': business_unit,
            'currency': currency,
            'portfolio_type': 'INSURANCE'
        }
    )
    
    # Create test product type with potential validation issues
    product_type, created = ProductType.objects.get_or_create(
        code='TEST_PRODUCT',
        defaults={
            'name': 'Test Product Type',
            'description': 'Test product type for validation',
            'portfolio': portfolio,
            'currency': currency,
            'measurement_model': 'PAA',
            'premium_pattern': 'ANNUAL',
            'coverage_period_months': 12,
            'has_discretionary_participation': False,
            'risk_adjustment_rate': Decimal('0.05'),
            'expected_loss_ratio': Decimal('0.70'),
            'expense_ratio': Decimal('0.25'),
            'minimum_sum_assured': Decimal('1000.00'),
            'maximum_sum_assured': Decimal('1000000.00'),
            'minimum_age': 18,
            'maximum_age': 65
        }
    )
    
    # Create test cohort group
    cohort_group, created = CohortGroup.objects.get_or_create(
        code='TEST_COHORT_2024',
        defaults={
            'name': 'Test Cohort 2024',
            'portfolio': portfolio,
            'cohort_type': 'INSURANCE',
            'issue_year': 2024,
            'issue_quarter': 1,
            'profitability_group': 'REMAINING',
            'measurement_model': 'PAA',
            'valuation_status': 'ACTIVE'
        }
    )
    
    print(f"Test data created successfully!")
    return {
        'user': user,
        'business_unit': business_unit,
        'currency': currency,
        'portfolio': portfolio,
        'product_type': product_type,
        'cohort_group': cohort_group
    }

def test_portfolio_validation(portfolio):
    """Test portfolio validation methods."""
    print("\n=== Testing Portfolio Validation ===")
    
    try:
        # Test portfolio structure validation
        structure_result = portfolio.validate_portfolio_structure()
        print(f"Portfolio Structure Validation: {'PASSED' if structure_result['is_valid'] else 'FAILED'}")
        if not structure_result['is_valid']:
            for error in structure_result['errors']:
                print(f"  - {error['severity']}: {error['message']}")
        
        # Test IFRS 17 compliance validation
        compliance_result = portfolio.validate_ifrs17_compliance()
        print(f"Portfolio IFRS 17 Compliance: {'PASSED' if compliance_result['is_valid'] else 'FAILED'}")
        if not compliance_result['is_valid']:
            for error in compliance_result['errors']:
                print(f"  - {error['severity']}: {error['message']}")
                
    except Exception as e:
        print(f"Portfolio validation error: {str(e)}")

def test_product_type_validation(product_type):
    """Test product type validation methods."""
    print("\n=== Testing Product Type Validation ===")
    
    try:
        # Test measurement model eligibility
        eligibility_result = product_type.validate_measurement_model_eligibility()
        print(f"Measurement Model Eligibility: {'PASSED' if eligibility_result['is_valid'] else 'FAILED'}")
        if not eligibility_result['is_valid']:
            for error in eligibility_result['errors']:
                print(f"  - {error['severity']}: {error['message']}")
        
        # Test product configuration
        config_result = product_type.validate_product_configuration()
        print(f"Product Configuration: {'PASSED' if config_result['is_valid'] else 'FAILED'}")
        if not config_result['is_valid']:
            for error in config_result['errors']:
                print(f"  - {error['severity']}: {error['message']}")
        
        # Test IFRS 17 compliance
        compliance_result = product_type.validate_ifrs17_compliance()
        print(f"Product Type IFRS 17 Compliance: {'PASSED' if compliance_result['is_valid'] else 'FAILED'}")
        if not compliance_result['is_valid']:
            for error in compliance_result['errors']:
                print(f"  - {error['severity']}: {error['message']}")
                
    except Exception as e:
        print(f"Product type validation error: {str(e)}")

def test_cohort_group_validation(cohort_group):
    """Test cohort group validation methods."""
    print("\n=== Testing Cohort Group Validation ===")
    
    try:
        # Test annual cohort validation
        annual_result = cohort_group.validate_ifrs17_annual_cohort()
        print(f"Annual Cohort Validation: {'PASSED' if annual_result['is_valid'] else 'FAILED'}")
        if not annual_result['is_valid']:
            for error in annual_result['errors']:
                print(f"  - {error['severity']}: {error['message']}")
                
    except Exception as e:
        print(f"Cohort group validation error: {str(e)}")

def test_validation_service(test_data):
    """Test the IFRS17ValidationService class."""
    print("\n=== Testing IFRS17ValidationService ===")
    
    try:
        # Initialize validation service
        service = IFRS17ValidationService(user=test_data['user'])
        
        # Create a validation session
        session = service.create_validation_session(
            session_name="Test Validation Session",
            validation_type='FULL_COMPLIANCE',
            validation_scope='PORTFOLIO',
            target_portfolio=test_data['portfolio']
        )
        
        print(f"Created validation session: {session.session_id}")
        
        # Run portfolio-specific validation
        results = service.run_full_validation(session)
        
        print(f"Validation Results:")
        print(f"  - Session ID: {results['session_id']}")
        print(f"  - Compliant: {results['is_compliant']}")
        print(f"  - Compliance Percentage: {results['compliance_percentage']:.2f}%")
        print(f"  - Total Items: {results['total_items']}")
        print(f"  - Total Errors: {results['total_errors']}")
        print(f"  - Total Warnings: {results['total_warnings']}")
        
        # Get validation summary
        summary = service.get_validation_summary(session)
        print(f"\nValidation Summary:")
        print(f"  - Duration: {summary['session_info']['duration']}")
        print(f"  - Status: {summary['session_info']['status']}")
        
        if summary['errors_by_type']:
            print(f"  - Errors by Type: {summary['errors_by_type']}")
        if summary['errors_by_entity']:
            print(f"  - Errors by Entity: {summary['errors_by_entity']}")
        if summary['errors_by_severity']:
            print(f"  - Errors by Severity: {summary['errors_by_severity']}")
            
    except Exception as e:
        print(f"Validation service error: {str(e)}")
        import traceback
        traceback.print_exc()

def test_measurement_model_specific_validation(test_data):
    """Test measurement model specific validations."""
    print("\n=== Testing Measurement Model Specific Validation ===")
    
    try:
        service = IFRS17ValidationService(user=test_data['user'])
        
        # Test PAA-specific validation
        session = service.create_validation_session(
            session_name="PAA Validation Test",
            validation_type='PAA_ELIGIBILITY',
            validation_scope='ALL_DATA'
        )
        
        results = service.run_measurement_model_validation(session, 'PAA')
        print(f"PAA Validation Results:")
        print(f"  - Total Checked: {results['total_checked']}")
        print(f"  - Errors: {results['errors']}")
        print(f"  - Warnings: {results['warnings']}")
        print(f"  - Passed: {results['passed']}")
        
    except Exception as e:
        print(f"Measurement model validation error: {str(e)}")

def main():
    """Main test function."""
    print("Starting IFRS 17 Validation System Test")
    print("=" * 50)
    
    try:
        # Create test data
        test_data = create_test_data()
        
        # Test individual validation methods
        test_portfolio_validation(test_data['portfolio'])
        test_product_type_validation(test_data['product_type'])
        test_cohort_group_validation(test_data['cohort_group'])
        
        # Test validation service
        test_validation_service(test_data)
        
        # Test measurement model specific validation
        test_measurement_model_specific_validation(test_data)
        
        print("\n" + "=" * 50)
        print("IFRS 17 Validation System Test Completed Successfully!")
        
    except Exception as e:
        print(f"\nTest failed with error: {str(e)}")
        import traceback
        traceback.print_exc()
        return 1
    
    return 0

if __name__ == '__main__':
    sys.exit(main())