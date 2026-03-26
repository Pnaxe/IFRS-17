# IFRS 17 PAA Staging System - Role-Based User Guide

## Table of Contents

1. [Introduction](#introduction)
2. [Getting Started](#getting-started)
3. [Data Analyst Guide](#data-analyst-guide)
4. [Finance Analyst Guide](#finance-analyst-guide)
5. [Actuary Guide](#actuary-guide)
6. [Finance Manager Guide](#finance-manager-guide)
7. [Management Guide](#management-guide)
8. [Common Tasks](#common-tasks)
9. [Troubleshooting](#troubleshooting)
10. [Best Practices](#best-practices)

---

## Introduction

This user guide provides step-by-step instructions for using the IFRS 17 PAA Staging System based on your role. Each section is tailored to the specific tasks and responsibilities of different user types.

### How to Use This Guide

1. **Identify Your Role**: Find the section that matches your role
2. **Follow Step-by-Step**: Each task includes detailed instructions
3. **Reference Common Tasks**: Use the Common Tasks section for quick reference
4. **Check Troubleshooting**: If you encounter issues, check the Troubleshooting section

### System Navigation

The system uses a sidebar menu for navigation. Key sections include:
- **Dashboard**: Overview of system status
- **Raw Data**: Import and manage raw contract and claim data
- **IFRS 17 Data Management**: Manage valuation periods and calculations
- **Import Center**: Centralized data import interface
- **Master Data**: Configure lines of business, currencies, exchange rates

---

## Getting Started

### Logging In

1. Navigate to the system URL provided by your administrator
2. Enter your username and password
3. Click "Login"
4. You will be redirected to the Dashboard

### Understanding the Dashboard

The Dashboard provides:
- **Quick Statistics**: Overview of periods, calculations, and data
- **Recent Activity**: Latest imports and calculations
- **Quick Actions**: Shortcuts to common tasks

### First Steps

1. **Verify Your Access**: Ensure you can see the menu items relevant to your role
2. **Check Master Data**: Verify lines of business and currencies are set up
3. **Review Existing Periods**: Check if there are any existing valuation periods

---

## Data Analyst Guide

### Overview

Data Analysts are responsible for importing and validating raw insurance data (contracts, claims, premiums) into the system.

### Key Responsibilities

- Import raw data from source systems
- Validate imported data
- Fix data errors
- Monitor import progress
- Download data templates

---

### Task 1: Download Data Template

**Purpose**: Get the correct template format for data import

**Steps**:

1. Navigate to **Raw Data** → **Raw Data Import** in the sidebar
2. Click on **"Download Template"** button
3. Select the data type:
   - **Contracts**: For insurance contract data
   - **Claims**: For claims data
   - **Premiums**: For premium transaction data
4. The template will download as an Excel file
5. Open the template to see the required columns and format

**Template Structure**:
- First row contains column headers
- Second row contains sample data
- Required fields are marked (if applicable)
- Date formats: YYYY-MM-DD or DD/MM/YYYY

**Tips**:
- Keep the template structure intact
- Don't delete or rename column headers
- Use the sample row as a reference for data format

---

### Task 2: Prepare Data for Import

**Purpose**: Format your data according to the template

**Steps**:

1. **Export from Source System**:
   - Export contracts, claims, or premiums from your source system
   - Ensure all required fields are included

2. **Format Data**:
   - Open the downloaded template
   - Copy your data into the template
   - Ensure column headers match exactly
   - Format dates correctly (YYYY-MM-DD recommended)
   - Format numbers correctly (no currency symbols, use decimal points)

3. **Validate Data**:
   - Check for missing required fields
   - Verify date formats
   - Ensure numeric fields contain only numbers
   - Check for duplicate records (if applicable)

4. **Save File**:
   - Save as Excel (.xlsx) or CSV (.csv) format
   - Use a descriptive filename (e.g., "Contracts_Q1_2024.xlsx")

**Common Data Issues to Fix**:
- **Date Formats**: Convert to YYYY-MM-DD format
- **Currency Symbols**: Remove $, €, etc. from amounts
- **Commas in Numbers**: Remove thousand separators
- **Missing Values**: Leave blank or use 0 (depending on field)
- **Special Characters**: Remove or replace special characters in text fields

---

### Task 3: Import Raw Data

**Purpose**: Upload and import data into the system

**Steps**:

1. Navigate to **Raw Data** → **Raw Data Import** → **Upload**

2. **Select Valuation Period**:
   - Choose the valuation period for this data
   - If period doesn't exist, contact Finance Manager to create it

3. **Select Data Type**:
   - Choose **Contracts**, **Claims**, or **Premiums**

4. **Upload File**:
   - Click **"Choose File"** or **"Browse"**
   - Select your prepared file
   - Click **"Upload"**

5. **Review Upload Summary**:
   - System displays file information
   - Shows number of rows detected
   - Verify the information is correct

6. **Preview Data** (if available):
   - Review first few rows
   - Check data mapping
   - Verify field mappings are correct

7. **Import Data**:
   - Click **"Import"** or **"Commit Import"**
   - System will process the file
   - Wait for import to complete

8. **Review Import Results**:
   - Check number of records imported
   - Review any errors or warnings
   - Note the import session ID for reference

**What to Check After Import**:
- Total records imported matches expected count
- No critical errors
- Warnings are acceptable (review if needed)
- Data appears in the system correctly

---

### Task 4: Review Import Errors

**Purpose**: Fix data errors and re-import

**Steps**:

1. **Locate Import Session**:
   - Navigate to **Import Center** → **Import Sessions**
   - Find your import session
   - Click on the session to view details

2. **Review Errors**:
   - Check error messages
   - Note which rows have errors
   - Understand what caused each error

3. **Common Error Types**:
   - **Missing Required Field**: Add missing data
   - **Invalid Date Format**: Fix date format
   - **Invalid Number**: Fix numeric format
   - **Invalid Line of Business**: Use correct LOB code
   - **Invalid Currency**: Use correct currency code

4. **Fix Data**:
   - Open your original file
   - Fix errors in the identified rows
   - Save the corrected file

5. **Re-import**:
   - Follow Task 3 steps again
   - Use the corrected file
   - Verify errors are resolved

**Error Resolution Tips**:
- Fix one error type at a time
- Keep a log of fixes for future reference
- If many errors, fix in batches
- Test with a small file first if unsure

---

### Task 5: View Imported Data

**Purpose**: Verify data was imported correctly

**Steps**:

1. **View Contracts**:
   - Navigate to **Raw Data** → **Raw Contracts**
   - Use filters to find your data:
     - Select valuation period
     - Filter by line of business
     - Filter by currency
   - Review the data table

2. **View Claims**:
   - Navigate to **Raw Data** → **Raw Claims**
   - Apply filters as needed
   - Review claims data

3. **Verify Data Quality**:
   - Check record counts match expectations
   - Spot-check a few records
   - Verify dates are correct
   - Verify amounts are reasonable

4. **Check for Duplicates**:
   - Review for duplicate contract/claim numbers
   - If found, contact Finance Manager

---

### Task 6: View Raw Data by Valuation Period

**Purpose**: See all raw data for a specific period

**Steps**:

1. Navigate to **Raw Data** → **Valuation Periods**

2. **Find Your Period**:
   - Use search or filters
   - Click on the period name

3. **Review Period Details**:
   - **Overview Tab**: Period information and status
   - **Contracts Tab**: All contracts for this period
   - **Claims Tab**: All claims for this period
   - **Balance Calculations Tab**: Calculated balances (if available)

4. **Review Data Summary**:
   - Check total contracts count
   - Check total claims count
   - Review data by line of business
   - Review data by currency

---

## Finance Analyst Guide

### Overview

Finance Analysts review and approve balance calculations, import IFRS 4 balances, and validate financial numbers.

### Key Responsibilities

- Review calculated balances from raw data
- Approve or reject balance calculations
- Import IFRS 4 balances (if not using raw data)
- Validate financial numbers
- Copy approved balances to IFRS 4 structure

---

### Task 1: Review Balance Calculations

**Purpose**: Review balances calculated from raw data

**Steps**:

1. Navigate to **Raw Data** → **Valuation Periods**

2. **Select Period**:
   - Find the valuation period you need to review
   - Click on the period name

3. **Navigate to Balance Calculations Tab**:
   - Click on **"Balance Calculations"** tab
   - View the balance calculation table

4. **Review Balance Details**:
   - Check each line of business
   - Review each currency
   - Verify the following amounts:
     - Gross Written Premium
     - Unearned Premium Reserve (Opening and Closing)
     - Deferred Acquisition Costs (Opening and Closing)
     - Outstanding Claims Reserve (Opening and Closing)
     - IBNR Reserve (Opening and Closing)
     - Claims Paid
     - Commission Paid
     - Reinsurance amounts

5. **Compare with Expectations**:
   - Compare with previous periods
   - Compare with source system totals
   - Check for reasonableness
   - Identify any anomalies

6. **Check Calculation Status**:
   - **Not Approved**: Needs review
   - **Approved**: Already approved
   - Note who calculated and when

**What to Look For**:
- Totals match source system
- No unexpected zeros or blanks
- Amounts are reasonable
- Currency totals are correct
- Line of business breakdowns make sense

---

### Task 2: Calculate Balances from Raw Data

**Purpose**: Trigger balance calculation if not already done

**Steps**:

1. Navigate to **Raw Data** → **Valuation Periods**

2. **Select Period**:
   - Click on the period that needs balance calculation

3. **Go to Balance Calculations Tab**:
   - Click on **"Balance Calculations"** tab

4. **Check if Calculation Exists**:
   - If balances already exist, review them (see Task 1)
   - If no balances, proceed to calculate

5. **Calculate Balances**:
   - Click **"Calculate Balances"** button
   - System will process the calculation
   - Wait for completion message

6. **Review Results**:
   - Check the balance calculation table
   - Verify calculations are complete
   - Review for any issues

**Note**: Balance calculation aggregates raw data by:
- Line of Business
- Currency
- Reporting Period

---

### Task 3: Approve Balance Calculation

**Purpose**: Approve calculated balances for use in IFRS 17 calculations

**Steps**:

1. **Review Balance Calculation** (see Task 1)

2. **Verify Accuracy**:
   - Check all amounts are correct
   - Verify totals match expectations
   - Ensure no errors or anomalies

3. **Approve Calculation**:
   - Find the balance calculation row
   - Click **"Approve"** button
   - Confirm approval in the dialog

4. **Verify Approval**:
   - Status should change to "Approved"
   - Approval date and approver should be recorded
   - Approved balances can now be copied to IFRS 4

**Important**:
- Only approve if you're confident the numbers are correct
- Once approved, balances can be used in IFRS 17 calculations
- Approval is tracked in the audit trail

---

### Task 4: Copy Approved Balances to IFRS 4

**Purpose**: Transfer approved balances to IFRS 4 structure for IFRS 17 calculations

**Steps**:

1. Navigate to **Raw Data** → **Valuation Periods**

2. **Select Period**:
   - Click on the period with approved balances

3. **Go to Balance Calculations Tab**:
   - Click on **"Balance Calculations"** tab

4. **Verify Approval**:
   - Ensure balances are approved (see Task 3)
   - If not approved, approve first

5. **Copy to IFRS 4**:
   - Click **"Copy to IFRS 4 Balances"** button
   - Confirm the action
   - System will copy balances

6. **Verify Copy**:
   - Navigate to **IFRS 17 Data Management** → **IFRS 4 Balances**
   - Filter by the valuation period
   - Verify balances appear correctly

**What Happens**:
- Approved balances are copied to IFRS 4 balance structure
- These become inputs for IFRS 17 calculations
- Original raw data balances remain unchanged

---

### Task 5: Import IFRS 4 Balances Directly

**Purpose**: Import IFRS 4 balances if not using raw data workflow

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **IFRS 4 Balances**

2. **Create New Balance**:
   - Click **"Create New Balance"** or **"Add Balance"** button

3. **Fill in Balance Details**:
   - **Valuation Period**: Select the period
   - **Line of Business**: Select LOB
   - **Currency**: Select currency
   - **Gross Written Premium**: Enter amount
   - **Unearned Premium Reserve Opening**: Enter amount
   - **Unearned Premium Reserve Closing**: Enter amount
   - **Deferred Acquisition Costs Opening**: Enter amount
   - **Deferred Acquisition Costs Closing**: Enter amount
   - **Outstanding Claims Reserve Opening**: Enter amount
   - **Outstanding Claims Reserve Closing**: Enter amount
   - **IBNR Reserve Opening**: Enter amount
   - **IBNR Reserve Closing**: Enter amount
   - **Claims Paid**: Enter amount
   - **Commission Paid**: Enter amount
   - **Reinsurance Premium Ceded**: Enter amount
   - **Reinsurance Commission Received**: Enter amount

4. **Save Balance**:
   - Click **"Save"** or **"Create"**
   - Balance is now available for IFRS 17 calculations

5. **Repeat for All LOBs and Currencies**:
   - Create balances for each line of business
   - Create balances for each currency
   - Ensure all required balances are entered

**Alternative: Bulk Import**:
- Prepare Excel file with all balances
- Use import functionality (if available)
- Follow import wizard steps

---

### Task 6: Validate IFRS 4 Balances

**Purpose**: Ensure IFRS 4 balances are correct before IFRS 17 calculations

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **IFRS 4 Balances**

2. **Filter by Period**:
   - Select the valuation period
   - View all balances for the period

3. **Review Balance Completeness**:
   - Check all required LOBs are present
   - Check all currencies are present
   - Verify no missing balances

4. **Review Balance Reasonableness**:
   - Check amounts are reasonable
   - Compare with previous periods
   - Verify totals make sense

5. **Check Balance Relationships**:
   - Opening + Changes = Closing (for reserves)
   - Premiums should be positive
   - Reserves should be positive
   - Claims paid should be positive

6. **Document Any Issues**:
   - Note any anomalies
   - Flag for review if needed
   - Contact Data Analyst if data issues

---

## Actuary Guide

### Overview

Actuaries configure calculation parameters, run IFRS 17 calculations, review results, and validate methodology.

### Key Responsibilities

- Configure IFRS 17 calculation parameters
- Run IFRS 17 calculations
- Review calculation results
- Validate calculation methodology
- Review cohort classifications
- Review risk adjustments

---

### Task 1: Configure Calculation Parameters

**Purpose**: Set up calculation configuration before running IFRS 17 calculations

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the valuation period

3. **Go to Calculation Configuration**:
   - Look for **"Calculation Configuration"** or **"IFRS 17 Config"** section
   - Click to view/edit configuration

4. **Set Profitability Thresholds**:
   - **Profitable Threshold**: Combined ratio < 90% (default)
   - **Marginal Threshold**: 90% ≤ Combined ratio < 95% (default)
   - **Onerous Threshold**: Combined ratio ≥ 95% (default)
   - Adjust if needed based on company policy

5. **Configure Risk Adjustment Method**:
   - Select method:
     - **Percentage of Claims**: Fixed percentage
     - **ZICARP**: By line of business
     - **Cost of Capital**: Based on cost of capital rate
     - **Confidence Level**: Statistical confidence level
   - Enter parameters for selected method

6. **Set Other Parameters**:
   - **Discount Rate**: If applicable
   - **Risk-Free Rate**: If applicable
   - **Other calculation parameters**: As required

7. **Save Configuration**:
   - Click **"Save"** or **"Update"**
   - Configuration is now ready for calculations

**Important**:
- Configuration affects all calculations for the period
- Review parameters with Finance Manager before saving
- Document any non-standard parameters

---

### Task 2: Verify IFRS 4 Balances Are Ready

**Purpose**: Ensure balances are available and correct before calculation

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **IFRS 4 Balances**

2. **Filter by Period**:
   - Select the valuation period
   - View all balances

3. **Check Completeness**:
   - All required LOBs present
   - All currencies present
   - No missing balances

4. **Review Balance Quality**:
   - Amounts are reasonable
   - No obvious errors
   - Balances are approved (if applicable)

5. **Verify Period Status**:
   - Period should be in "Draft" or "Review" status
   - Cannot calculate if period is "Finalized"

---

### Task 3: Run IFRS 17 Calculation

**Purpose**: Execute IFRS 17 calculation for the valuation period

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the valuation period

3. **Go to Overview Tab**:
   - Review period details
   - Verify configuration is set

4. **Run Calculation**:
   - Click **"Run IFRS 17 Calculation"** or **"Calculate"** button
   - Confirm the action
   - System will process the calculation

5. **Monitor Progress**:
   - Wait for calculation to complete
   - Progress indicator may be shown
   - Do not navigate away during calculation

6. **Review Calculation Status**:
   - Check for success message
   - Review any warnings
   - Note calculation timestamp

**What the Calculation Does**:
- Calculates financial ratios (loss ratio, expense ratio, combined ratio)
- Classifies contracts into cohorts (Profitable, Marginal, Onerous)
- Calculates LIC (Liability for Incurred Claims)
- Calculates LRC (Liability for Remaining Coverage)
- Generates income statement items

---

### Task 4: Review Financial Ratios

**Purpose**: Validate calculated financial ratios

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the valuation period

3. **Go to Financial Ratios Tab** (or section):
   - View calculated ratios

4. **Review Ratios by LOB and Currency**:
   - **Loss Ratio**: Claims / Net Written Premium
   - **Expense Ratio**: (Commissions + Expenses) / Gross Written Premium
   - **Combined Ratio**: Loss Ratio + Expense Ratio
   - **Commission Ratio**: Net Commission / Gross Written Premium

5. **Validate Ratios**:
   - Compare with historical ratios
   - Check for reasonableness
   - Identify any anomalies
   - Verify ratios align with expectations

6. **Check Cohort Classification**:
   - Review which LOBs/currencies are in each cohort
   - Verify classification matches thresholds
   - Note any unexpected classifications

**What to Look For**:
- Ratios are within expected ranges
- No extreme values
- Trends are consistent with business expectations
- Cohort classifications make sense

---

### Task 5: Review LIC (Liability for Incurred Claims)

**Purpose**: Validate LIC calculations

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the valuation period

3. **Go to LIC Tab** (or section):
   - View LIC calculation results

4. **Review LIC Components**:
   - **Outstanding Claims Reserve**: Amount for reported claims
   - **IBNR Reserve**: Amount for unreported claims
   - **Risk Adjustment**: Uncertainty margin
   - **Total LIC**: Sum of components

5. **Review by Cohort**:
   - LIC for Profitable contracts
   - LIC for Marginal contracts
   - LIC for Onerous contracts

6. **Review by LOB and Currency**:
   - Breakdown by line of business
   - Breakdown by currency
   - Total LIC

7. **Validate LIC**:
   - Compare with previous periods
   - Check against actuarial estimates
   - Verify reasonableness
   - Review risk adjustments

**Key Validations**:
- LIC components sum correctly
- Risk adjustments are reasonable
- Totals match expectations
- Cohort breakdowns make sense

---

### Task 6: Review LRC (Liability for Remaining Coverage)

**Purpose**: Validate LRC calculations

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the valuation period

3. **Go to LRC Tab** (or section):
   - View LRC calculation results

4. **Review LRC Components**:
   - **Unearned Premium Reserve**: Premium for future coverage
   - **Deferred Acquisition Costs**: Costs to be recovered
   - **Loss Component**: For unprofitable contracts
   - **Total LRC**: Net liability

5. **Review by Cohort**:
   - LRC for Profitable contracts
   - LRC for Marginal contracts
   - LRC for Onerous contracts (includes loss component)

6. **Review by LOB and Currency**:
   - Breakdown by line of business
   - Breakdown by currency
   - Total LRC

7. **Validate LRC**:
   - Compare with previous periods
   - Check UPR and DAC relationships
   - Verify loss components for onerous contracts
   - Review reasonableness

**Key Validations**:
- LRC components calculate correctly
- Loss components only for onerous contracts
- Totals match expectations
- Relationships between components are correct

---

### Task 7: Review Income Statement

**Purpose**: Validate IFRS 17 income statement

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the valuation period

3. **Go to Income Statement Tab** (or section):
   - View income statement results

4. **Review Income Statement Items**:
   - **Insurance Revenue**: Revenue recognized
   - **Insurance Service Expenses**: Expenses incurred
   - **Insurance Service Result**: Revenue - Expenses
   - **Investment Income**: If applicable
   - **Net Result**: Total result

5. **Review by LOB and Currency**:
   - Breakdown by line of business
   - Breakdown by currency
   - Consolidated totals

6. **Validate Income Statement**:
   - Check arithmetic (revenue - expenses = result)
   - Compare with previous periods
   - Verify reasonableness
   - Review trends

**Key Validations**:
- Numbers add up correctly
- Results are reasonable
- Trends align with business expectations
- No unexpected items

---

### Task 8: Review Cohort Classifications

**Purpose**: Validate contract cohort classifications

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the valuation period

3. **Go to Cohorts Tab** (or section):
   - View cohort classifications

4. **Review Classifications**:
   - **Profitable (P)**: Combined ratio < 90%
   - **Marginal (M)**: 90% ≤ Combined ratio < 95%
   - **Onerous (L)**: Combined ratio ≥ 95%

5. **Review by LOB and Currency**:
   - Which LOBs are in each cohort
   - Which currencies are in each cohort
   - Total amounts in each cohort

6. **Validate Classifications**:
   - Check classifications match thresholds
   - Verify classifications make business sense
   - Review any unexpected classifications
   - Compare with previous periods

**If Classifications Seem Wrong**:
- Review financial ratios
- Check calculation configuration
- Verify IFRS 4 balances
- Consult with Finance Manager

---

### Task 9: Export Calculation Results

**Purpose**: Export results for further analysis or reporting

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the valuation period

3. **Export Options**:
   - Look for **"Export"** button or menu
   - Select export type:
     - **LIC Report**: Liability for Incurred Claims
     - **LRC Report**: Liability for Remaining Coverage
     - **Income Statement**: Income statement
     - **Full Export**: All calculation results

4. **Select Format**:
   - Excel (.xlsx)
   - CSV (.csv)

5. **Download Export**:
   - Click **"Export"** or **"Download"**
   - File will download to your computer

6. **Review Exported File**:
   - Open in Excel
   - Verify data is complete
   - Check formatting

---

## Finance Manager Guide

### Overview

Finance Managers review and approve final calculations, finalize reporting periods, oversee the reporting process, and ensure compliance.

### Key Responsibilities

- Review calculation results
- Approve final calculations
- Finalize reporting periods
- Authorize report generation
- Ensure compliance
- Oversee the reporting process

---

### Task 1: Review Complete Calculation Results

**Purpose**: Comprehensive review of all IFRS 17 calculation results

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the valuation period

3. **Review All Tabs**:
   - **Overview**: Period status and summary
   - **Financial Ratios**: Review all ratios
   - **Cohorts**: Review classifications
   - **LIC**: Review liability for incurred claims
   - **LRC**: Review liability for remaining coverage
   - **Income Statement**: Review income statement

4. **High-Level Review**:
   - Check totals are reasonable
   - Compare with previous periods
   - Identify any significant changes
   - Review trends

5. **Detailed Review**:
   - Review by line of business
   - Review by currency
   - Check cohort classifications
   - Validate risk adjustments

6. **Document Review**:
   - Note any concerns
   - Flag items for discussion
   - Document approval decision

---

### Task 2: Approve Calculation Results

**Purpose**: Formally approve calculation results

**Steps**:

1. **Complete Review** (see Task 1)

2. **Resolve Any Issues**:
   - Address any concerns
   - Consult with Actuary if needed
   - Verify all issues are resolved

3. **Approve Calculation**:
   - Navigate to period detail page
   - Click **"Approve Calculation"** or similar button
   - Confirm approval

4. **Verify Approval**:
   - Status should update
   - Approval date recorded
   - Approver name recorded

**Important**:
- Approval indicates results are ready for reporting
- Approval is tracked in audit trail
- Only approve when confident in results

---

### Task 3: Update Period Status

**Purpose**: Manage valuation period workflow status

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the period

3. **View Current Status**:
   - Check current status:
     - **Draft**: Being set up, data can be modified
     - **Review**: Under review, calculations can be run
     - **Approved**: Approved, limited modifications
     - **Finalized**: Finalized, no modifications

4. **Update Status**:
   - Click **"Update Status"** or status dropdown
   - Select new status
   - Confirm change

5. **Status Workflow**:
   - **Draft** → **Review**: When ready for calculations
   - **Review** → **Approved**: When calculations are approved
   - **Approved** → **Finalized**: When ready for final reporting

**Status Guidelines**:
- **Draft**: Data import and initial setup
- **Review**: Calculations and validation
- **Approved**: Ready for management review
- **Finalized**: Final, no further changes

---

### Task 4: Finalize Reporting Period

**Purpose**: Lock period for final reporting

**Steps**:

1. **Complete All Reviews**:
   - Data is imported and validated
   - Balances are calculated and approved
   - IFRS 17 calculations are complete
   - Results are reviewed and approved

2. **Verify Completeness**:
   - All required data is present
   - All calculations are complete
   - All approvals are in place
   - Reports are generated

3. **Finalize Period**:
   - Navigate to period detail page
   - Click **"Finalize Period"** button
   - Confirm finalization
   - Enter finalization notes (if required)

4. **Verify Finalization**:
   - Status changes to "Finalized"
   - Modifications are locked
   - Period is ready for reporting

**Important**:
- Finalization cannot be undone
- Ensure all work is complete before finalizing
- Finalized periods are used for regulatory reporting

---

### Task 5: Generate Final Reports

**Purpose**: Create reports for regulatory submission and management

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on finalized period

3. **Select Report Type**:
   - **LIC Report**: Liability for Incurred Claims
   - **LRC Report**: Liability for Remaining Coverage
   - **Income Statement**: IFRS 17 Income Statement
   - **Reconciliation Report**: IFRS 4 to IFRS 17 reconciliation
   - **Summary Report**: High-level summary

4. **Configure Report** (if options available):
   - Select lines of business
   - Select currencies
   - Choose report format
   - Set date ranges

5. **Generate Report**:
   - Click **"Generate Report"** or **"Export"**
   - Select format (Excel, PDF, CSV)
   - Download report

6. **Review Report**:
   - Open downloaded report
   - Verify completeness
   - Check formatting
   - Validate numbers

7. **Distribute Report**:
   - Share with management
   - Submit to regulators (if applicable)
   - Archive for records

---

### Task 6: Review Audit Trail

**Purpose**: Review system activity for compliance

**Steps**:

1. Navigate to period detail page

2. **View Audit Information**:
   - **Created By**: Who created the period
   - **Created At**: When created
   - **Updated By**: Who last updated
   - **Updated At**: When last updated

3. **Review Calculation History**:
   - When calculations were run
   - Who ran calculations
   - Calculation results

4. **Review Approval History**:
   - Balance approvals
   - Calculation approvals
   - Who approved and when

5. **Review Import History**:
   - Data imports
   - Who imported data
   - Import timestamps

6. **Document Review**:
   - Note any concerns
   - Verify compliance
   - Document for audit

---

## Management Guide

### Overview

Management reviews high-level results, approves financial statements, makes strategic decisions, and ensures regulatory compliance.

### Key Responsibilities

- Review summary reports
- Approve financial statements
- Review trends and analysis
- Make business decisions
- Ensure regulatory compliance

---

### Task 1: Review Period Summary

**Purpose**: Get high-level overview of period results

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on the period

3. **Review Overview Tab**:
   - Period information
   - Status
   - Key statistics
   - Summary totals

4. **Review Key Metrics**:
   - Total LIC (Liability for Incurred Claims)
   - Total LRC (Liability for Remaining Coverage)
   - Net Insurance Result
   - Total Premiums
   - Total Claims

5. **Compare with Previous Periods**:
   - Review trends
   - Identify changes
   - Note significant movements

---

### Task 2: Review Summary Reports

**Purpose**: Review high-level reports for decision-making

**Steps**:

1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**

2. **Select Period**:
   - Click on finalized period

3. **Generate Summary Report**:
   - Click **"Export"** or **"Generate Report"**
   - Select **"Summary Report"** or **"Executive Summary"**

4. **Review Report Sections**:
   - **Executive Summary**: Key highlights
   - **Total Liabilities**: LIC and LRC totals
   - **Financial Results**: Income statement summary
   - **Key Ratios**: Important financial ratios
   - **Trends**: Period-over-period comparison

5. **Analyze Results**:
   - Review key numbers
   - Identify trends
   - Note concerns or opportunities
   - Compare with budget/forecast

---

### Task 3: Review by Line of Business

**Purpose**: Understand performance by business segment

**Steps**:

1. Navigate to period detail page

2. **Review LOB Breakdown**:
   - View results by line of business
   - Compare LOB performance
   - Identify best/worst performers

3. **Review Key Metrics by LOB**:
   - Premiums by LOB
   - Claims by LOB
   - Liabilities by LOB
   - Profitability by LOB

4. **Analyze Performance**:
   - Which LOBs are profitable
   - Which LOBs need attention
   - Trends by LOB

---

### Task 4: Approve Financial Statements

**Purpose**: Formally approve financial statements for reporting

**Steps**:

1. **Complete Review**:
   - Review all calculation results
   - Review summary reports
   - Verify accuracy
   - Resolve any concerns

2. **Consult with Team**:
   - Discuss with Finance Manager
   - Consult with Actuary if needed
   - Address any questions

3. **Approve Statements**:
   - Navigate to period detail page
   - Click **"Approve Financial Statements"** (if available)
   - Confirm approval

4. **Document Approval**:
   - Approval is recorded
   - Ready for regulatory submission
   - Archive for records

---

## Common Tasks

### Task: Search for a Valuation Period

**Steps**:
1. Navigate to **IFRS 17 Data Management** → **Valuation Periods**
2. Use search box to enter period name or date
3. Or use filters (status, date range)
4. Click on period to view details

### Task: Filter Data by Line of Business

**Steps**:
1. Navigate to any list view
2. Use **"Line of Business"** filter dropdown
3. Select desired LOB
4. Results filter automatically

### Task: Export Data to Excel

**Steps**:
1. Navigate to any list view
2. Click **"Export"** button
3. Select **"Excel"** format
4. File downloads automatically

### Task: View Calculation History

**Steps**:
1. Navigate to period detail page
2. Look for **"Calculation History"** or **"Audit Trail"** section
3. Review calculation timestamps and users

### Task: Download Data Template

**Steps**:
1. Navigate to **Raw Data** → **Raw Data Import**
2. Click **"Download Template"**
3. Select data type (Contracts, Claims, Premiums)
4. Template downloads as Excel file

---

## Troubleshooting

### Issue: Cannot Import Data

**Possible Causes**:
- File format incorrect
- Column headers don't match
- Missing required fields
- Date format incorrect

**Solutions**:
1. Download template and use it
2. Check column headers match exactly
3. Fill in all required fields
4. Format dates as YYYY-MM-DD
5. Review error messages for specific issues

### Issue: Balance Calculation Shows Zero

**Possible Causes**:
- No raw data imported
- Data not linked to period
- Calculation not run
- Data filtered out

**Solutions**:
1. Verify raw data is imported
2. Check data is for correct period
3. Run balance calculation
4. Check filters are not excluding data

### Issue: IFRS 17 Calculation Fails

**Possible Causes**:
- IFRS 4 balances missing
- Configuration not set
- Period status incorrect
- Data issues

**Solutions**:
1. Verify IFRS 4 balances exist
2. Check calculation configuration
3. Ensure period is in "Review" status
4. Review error messages
5. Contact Actuary for assistance

### Issue: Cannot Approve Balance

**Possible Causes**:
- Balance not calculated
- Already approved
- Insufficient permissions
- Period finalized

**Solutions**:
1. Calculate balance first
2. Check if already approved
3. Verify user permissions
4. Check period status

### Issue: Export File is Empty

**Possible Causes**:
- No data for selected filters
- Export failed
- File format issue

**Solutions**:
1. Check filters are not too restrictive
2. Verify data exists
3. Try different export format
4. Contact support if issue persists

### Issue: Numbers Don't Match Expectations

**Possible Causes**:
- Data import issues
- Calculation errors
- Filter applied
- Wrong period selected

**Solutions**:
1. Review source data
2. Check data import was successful
3. Verify filters
4. Compare with previous periods
5. Consult with Finance Analyst or Actuary

---

## Best Practices

### Data Import

1. **Always Use Templates**: Download and use the provided templates
2. **Validate Before Import**: Check data quality before uploading
3. **Import in Batches**: For large files, consider splitting into smaller batches
4. **Keep Source Files**: Retain original files for reference
5. **Document Issues**: Note any data quality issues for future reference

### Balance Calculation

1. **Review Raw Data First**: Verify data quality before calculating balances
2. **Compare with Source**: Compare calculated balances with source system
3. **Approve Promptly**: Don't leave balances unapproved unnecessarily
4. **Document Anomalies**: Note any unexpected results

### IFRS 17 Calculations

1. **Verify Configuration**: Review calculation parameters before running
2. **Check Balances**: Ensure IFRS 4 balances are complete and correct
3. **Review Results Thoroughly**: Don't skip any review steps
4. **Compare Periods**: Always compare with previous periods
5. **Document Assumptions**: Note any non-standard parameters or assumptions

### Period Management

1. **Set Status Appropriately**: Use correct status for workflow stage
2. **Don't Finalize Prematurely**: Ensure all work is complete before finalizing
3. **Maintain Audit Trail**: Don't bypass approval steps
4. **Communicate Changes**: Inform team of status changes

### Reporting

1. **Generate Reports Early**: Don't wait until deadline
2. **Review Before Distribution**: Always review reports before sharing
3. **Keep Copies**: Archive reports for records
4. **Version Control**: Use clear naming for report versions

### General

1. **Regular Backups**: System backs up automatically, but keep your own copies of important data
2. **Document Decisions**: Note important decisions and approvals
3. **Communicate Issues**: Report problems promptly
4. **Follow Workflow**: Don't skip steps in the process
5. **Ask for Help**: Consult with team members when unsure

---

## Quick Reference

### Navigation Shortcuts

- **Dashboard**: Home page with overview
- **Raw Data** → **Valuation Periods**: View raw data periods
- **Raw Data** → **Raw Contracts**: View imported contracts
- **Raw Data** → **Raw Claims**: View imported claims
- **IFRS 17 Data Management** → **Valuation Periods**: Main calculation periods
- **IFRS 17 Data Management** → **IFRS 4 Balances**: Balance data
- **Import Center**: Centralized import interface

### Status Meanings

- **Draft**: Being set up, can modify
- **Review**: Under review, can calculate
- **Approved**: Approved, limited changes
- **Finalized**: Final, no changes

### Key Buttons

- **Calculate Balances**: Aggregate raw data into balances
- **Approve**: Approve balance calculation
- **Copy to IFRS 4**: Transfer balances to IFRS 4 structure
- **Run IFRS 17 Calculation**: Execute IFRS 17 calculation
- **Export**: Download data or reports
- **Finalize**: Lock period for reporting

### Important Fields

- **Valuation Period**: Reporting period (quarter, month, year)
- **Line of Business**: Type of insurance (Motor, Property, etc.)
- **Currency**: Currency code (USD, ZWL, etc.)
- **Gross Written Premium**: Total premium written
- **Unearned Premium Reserve**: Premium for future coverage
- **Outstanding Claims Reserve**: Amount for reported claims
- **IBNR Reserve**: Amount for unreported claims

---

## Support and Contact

### Getting Help

1. **Check This Guide**: Review relevant sections
2. **Check Troubleshooting**: Look for common issues
3. **Contact Team**: Reach out to Finance Manager or Actuary
4. **System Administrator**: Contact IT support for technical issues

### Reporting Issues

When reporting issues, provide:
- Your role
- What you were trying to do
- What happened (error messages)
- Screenshots if possible
- Steps to reproduce

---

**Document Version**: 1.0  
**Last Updated**: 2024  
**For**: All System Users


