#!/usr/bin/env python
"""
Test script to validate the enhanced DataImportMixin field validation
This script creates sample data with missing required fields to test the validation logic
"""

import os
import sys
import django
import tablib
from datetime import date

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ifrs17_multitenant.settings')
django.setup()

from insurance_contracts.views import DataImportMixin
from insurance_contracts.resources import InsuranceContractResource


class TestDataImportMixin(DataImportMixin):
    """Test class to validate the DataImportMixin functionality"""
    resource_class = InsuranceContractResource


def create_test_dataset_with_missing_fields():
    """Create a test dataset with missing required fields"""
    # Create dataset with missing maturity_date (null constraint violation)
    data = [
        ['contract_number', 'contract_type', 'inception_date', 'issue_date', 'maturity_date', 'sum_assured', 'modal_premium'],
        ['TEST001', 'DIRECT', '2023-01-01', '2023-01-01', '', '100000', '1000'],  # Missing maturity_date
        ['TEST002', 'DIRECT', '2023-01-01', '2023-01-01', None, '200000', '2000'],  # Null maturity_date
        ['TEST003', 'DIRECT', '2023-01-01', '2023-01-01', '2033-01-01', '300000', '3000'],  # Valid row
        ['', 'DIRECT', '2023-01-01', '2023-01-01', '2033-01-01', '400000', '4000'],  # Missing contract_number
    ]
    
    dataset = tablib.Dataset()
    dataset.headers = data[0]
    for row in data[1:]:
        dataset.append(row)
    
    return dataset


def create_test_dataset_missing_columns():
    """Create a test dataset with missing required columns"""
    # Create dataset missing required columns
    data = [
        ['contract_number', 'contract_type', 'sum_assured'],  # Missing inception_date, maturity_date
        ['TEST001', 'DIRECT', '100000'],
        ['TEST002', 'DIRECT', '200000'],
    ]
    
    dataset = tablib.Dataset()
    dataset.headers = data[0]
    for row in data[1:]:
        dataset.append(row)
    
    return dataset


def test_validation():
    """Test the validation functionality"""
    print("Testing DataImportMixin field validation...")
    print("=" * 50)
    
    # Initialize test mixin
    test_mixin = TestDataImportMixin()
    resource = InsuranceContractResource()
    
    # Test 1: Dataset with missing field values
    print("\nTest 1: Dataset with missing field values")
    print("-" * 40)
    dataset1 = create_test_dataset_with_missing_fields()
    errors1 = test_mixin.validate_required_fields(dataset1, resource)
    
    print(f"Found {len(errors1)} validation errors:")
    for error in errors1:
        print(f"  Row {error['row']}: {error['error']} (Field: {error['field']}, Severity: {error.get('severity', 'N/A')})")
    
    # Test 2: Dataset with missing required columns
    print("\nTest 2: Dataset with missing required columns")
    print("-" * 40)
    dataset2 = create_test_dataset_missing_columns()
    errors2 = test_mixin.validate_required_fields(dataset2, resource)
    
    print(f"Found {len(errors2)} validation errors:")
    for error in errors2:
        print(f"  Row {error['row']}: {error['error']} (Field: {error['field']}, Severity: {error.get('severity', 'N/A')})")
    
    # Test 3: Valid dataset
    print("\nTest 3: Valid dataset")
    print("-" * 40)
    valid_data = [
        ['contract_number', 'contract_type', 'inception_date', 'issue_date', 'maturity_date', 'sum_assured', 'modal_premium'],
        ['TEST001', 'DIRECT', '2023-01-01', '2023-01-01', '2033-01-01', '100000', '1000'],
        ['TEST002', 'DIRECT', '2023-01-01', '2023-01-01', '2033-01-01', '200000', '2000'],
    ]
    
    dataset3 = tablib.Dataset()
    dataset3.headers = valid_data[0]
    for row in valid_data[1:]:
        dataset3.append(row)
    
    errors3 = test_mixin.validate_required_fields(dataset3, resource)
    print(f"Found {len(errors3)} validation errors:")
    if errors3:
        for error in errors3:
            print(f"  Row {error['row']}: {error['error']} (Field: {error['field']}, Severity: {error.get('severity', 'N/A')})")
    else:
        print("  No validation errors found - dataset is valid!")
    
    print("\n" + "=" * 50)
    print("Validation testing completed!")
    
    # Summary
    total_errors = len(errors1) + len(errors2) + len(errors3)
    print(f"\nSummary:")
    print(f"  Test 1 (Missing values): {len(errors1)} errors")
    print(f"  Test 2 (Missing columns): {len(errors2)} errors")
    print(f"  Test 3 (Valid data): {len(errors3)} errors")
    print(f"  Total errors detected: {total_errors}")
    
    if total_errors > 0:
        print("\n✅ Validation is working correctly - errors were detected as expected!")
    else:
        print("\n❌ Validation may not be working - no errors detected!")


if __name__ == "__main__":
    test_validation()