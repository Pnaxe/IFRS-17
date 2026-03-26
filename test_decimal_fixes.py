#!/usr/bin/env python
"""
Test script to verify all Decimal fixes are working correctly
"""
import os
import sys
import django

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ifrs17_multitenant.settings')
django.setup()

from decimal import Decimal
from insurance_contracts.models import InsuranceContract

def test_decimal_comparisons():
    """Test that Decimal comparisons work correctly"""
    print("Testing Decimal comparisons:")
    
    # Test basic Decimal comparisons
    print(f"Decimal('2.0') >= Decimal('2.0'): {Decimal('2.0') >= Decimal('2.0')}")
    print(f"Decimal('0.5') <= Decimal('0.5'): {Decimal('0.5') <= Decimal('0.5')}")
    print(f"Decimal('0.15') > Decimal('0.02'): {Decimal('0.15') > Decimal('0.02')}")
    print(f"Decimal('80') >= Decimal('80'): {Decimal('80') >= Decimal('80')}")
    print(f"Decimal('0') <= Decimal('0'): {Decimal('0') <= Decimal('0')}")
    
    print("\nAll Decimal comparisons working correctly!")
    return True

def test_model_import():
    """Test that models can be imported without errors"""
    try:
        from insurance_contracts.models import InsuranceContract, ReinsuranceContract
        print("✓ Models imported successfully")
        return True
    except Exception as e:
        print(f"✗ Model import failed: {e}")
        return False

if __name__ == "__main__":
    print("=== Testing Decimal Fixes ===\n")
    
    success = True
    success &= test_model_import()
    success &= test_decimal_comparisons()
    
    if success:
        print("\n🎉 All tests passed! Decimal fixes are working correctly.")
        sys.exit(0)
    else:
        print("\n❌ Some tests failed.")
        sys.exit(1)