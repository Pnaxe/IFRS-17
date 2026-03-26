# IFRS 17 PAA Staging System - Business Overview

## Executive Summary

The IFRS 17 PAA (Premium Allocation Approach) Staging System is a comprehensive software solution designed to help insurance companies manage and calculate their insurance contract liabilities in compliance with IFRS 17 accounting standards. The system streamlines the entire process from collecting raw insurance data through calculating financial liabilities and generating regulatory reports.

This document provides a business-focused overview of the system's capabilities, workflows, and benefits for insurance professionals, finance teams, and management.

---

## 1. What is the System?

### 1.1 Purpose

The staging system is a centralized platform that enables insurance companies to:

- **Collect and Organize Data**: Import insurance contract and claim data from various sources
- **Calculate Balances**: Automatically aggregate raw data into financial balances
- **Perform IFRS 17 Calculations**: Calculate insurance liabilities according to IFRS 17 standards
- **Generate Reports**: Create regulatory reports and financial statements
- **Ensure Compliance**: Maintain audit trails and approval workflows

### 1.2 Who Uses It?

- **Finance Teams**: Calculate and report insurance liabilities
- **Actuaries**: Perform IFRS 17 valuations and analysis
- **Data Analysts**: Import and validate insurance data
- **Management**: Review calculations and approve results
- **Auditors**: Review audit trails and compliance

### 1.3 Key Benefits

- **Time Savings**: Automates complex calculations that would take days manually
- **Accuracy**: Reduces human error through automated calculations
- **Compliance**: Ensures calculations follow IFRS 17 standards
- **Transparency**: Complete audit trail of all calculations and approvals
- **Flexibility**: Supports multiple currencies, lines of business, and reporting periods
- **Efficiency**: Streamlines data import and calculation processes

---

## 2. How Does It Work?

### 2.1 The Big Picture

The system follows a logical workflow:

```
1. Set Up Periods → 2. Import Data → 3. Calculate Balances → 4. Run IFRS 17 Calculations → 5. Generate Reports
```

### 2.2 Step-by-Step Process

#### Step 1: Set Up Reporting Periods
- Create quarterly, monthly, or year-end reporting periods
- Define the start and end dates for each period
- Set the period status (Draft, Review, Approved, Finalized)

#### Step 2: Import Data
- Import insurance contracts (policy details, premiums, commissions)
- Import claims data (claim amounts, payments, reserves)
- Import premium transactions
- System validates data and reports any errors

#### Step 3: Calculate Balances
- System automatically aggregates raw data by:
  - Line of Business (e.g., Motor, Property, Liability)
  - Currency (e.g., USD, ZWL)
  - Reporting Period
- Calculates totals for:
  - Premiums written
  - Unearned premium reserves
  - Claims paid and outstanding
  - Commissions and expenses
  - Reinsurance amounts

#### Step 4: Review and Approve
- Finance team reviews calculated balances
- Approves calculations that are correct
- System tracks who approved and when

#### Step 5: Run IFRS 17 Calculations
- System calculates insurance liabilities:
  - **LIC (Liability for Incurred Claims)**: Amount owed for claims that have occurred
  - **LRC (Liability for Remaining Coverage)**: Amount for future coverage obligations
- Classifies contracts into groups (Profitable, Marginal, Onerous)
- Applies risk adjustments based on company policies

#### Step 6: Generate Reports
- Create regulatory reports
- Export to Excel or PDF
- Share with management and auditors

---

## 3. Key Features

### 3.1 Data Management

**Import Capabilities**
- Import data from Excel or CSV files
- Supports multiple file formats
- Automatic field mapping (recognizes different column names)
- Data validation before import
- Error reporting with specific row and field details

**Data Organization**
- Organizes data by reporting period
- Groups by line of business and currency
- Tracks data sources and import history
- Maintains data relationships (contracts to claims)

### 3.2 Balance Calculation

**Automatic Aggregation**
- Automatically sums up contract premiums
- Calculates total claims paid
- Aggregates commission expenses
- Tracks reinsurance amounts
- Handles multiple currencies

**Approval Workflow**
- Calculated balances require approval before use
- Tracks who calculated and who approved
- Maintains complete audit trail
- Prevents unauthorized changes

### 3.3 IFRS 17 Calculations

**Liability Calculations**
- **LIC (Liability for Incurred Claims)**: Calculates how much the company owes for claims that have occurred, including:
  - Outstanding claims reserves
  - IBNR (Incurred But Not Reported) reserves
  - Risk adjustments for uncertainty

- **LRC (Liability for Remaining Coverage)**: Calculates liability for future coverage, including:
  - Unearned premium reserves
  - Deferred acquisition costs
  - Loss components for unprofitable contracts

**Contract Classification**
- Automatically classifies contracts into three groups:
  - **Profitable**: Contracts expected to be profitable
  - **Marginal**: Contracts with marginal profitability
  - **Onerous**: Contracts expected to be unprofitable
- Classification based on loss and expense ratios

**Risk Adjustments**
- Applies risk adjustments to account for uncertainty
- Multiple methods available:
  - Percentage of claims
  - ZICARP risk margin (by line of business)
  - Cost of capital approach
  - Confidence level approach

### 3.4 Multi-Currency Support

**Currency Management**
- Supports multiple currencies
- Tracks base currency and presentation currency
- Manages exchange rates by period
- Automatic currency conversion
- Consolidated reporting in base currency

### 3.5 Reporting

**Available Reports**
- **LIC Report**: Detailed breakdown of liability for incurred claims
- **LRC Report**: Detailed breakdown of liability for remaining coverage
- **Income Statement**: IFRS 17 income statement
- **Reconciliation Report**: Reconciliation between IFRS 4 and IFRS 17

**Export Options**
- Export to Excel
- Export to CSV
- Filtered exports (by period, line of business, currency)
- Formatted reports ready for presentation

### 3.6 Audit and Compliance

**Complete Audit Trail**
- Tracks who created each record
- Tracks who last updated each record
- Records when calculations were performed
- Tracks approval history
- Maintains timestamps for all actions

**Data Security**
- Multi-tenant architecture (separate data for each company/division)
- User authentication required
- Role-based access control (can be configured)
- Secure data storage

---

## 4. Data Types and Information

### 4.1 Insurance Contracts

The system stores information about each insurance contract:
- Contract number and identification
- Line of business (type of insurance)
- Policy dates (inception, expiry, issue)
- Premium amounts
- Commission paid to agents/brokers
- Reinsurance information (premium ceded, commission received)
- Currency

**PAA Eligibility**: The system ensures contracts meet PAA criteria (coverage period of 1 year or less: 1 quarter, 2 quarters, or 1 year).

### 4.2 Claims Data

Information about insurance claims:
- Claim number and contract reference
- Claim dates (occurrence, reporting, payment, settlement)
- Claim amounts (total, paid, reserved, outstanding)
- Claim status (Open, Settled, Closed, Partially Paid)
- Currency

### 4.3 Premium Transactions

Premium payment and allocation information:
- Premium dates
- Premium amounts
- Written premium
- Unearned premium (for future coverage)
- Earned premium (for past coverage)

### 4.4 Financial Balances

Aggregated financial information:
- Gross written premium
- Unearned premium reserves (opening and closing)
- Deferred acquisition costs (opening and closing)
- Outstanding claims reserves (opening and closing)
- IBNR reserves (opening and closing)
- Claims paid during period
- Commission expenses
- Reinsurance amounts

### 4.5 Calculation Results

Results from IFRS 17 calculations:
- Financial ratios (loss ratio, expense ratio, combined ratio)
- Cohort classifications (Profitable, Marginal, Onerous)
- LIC calculations (gross, reinsurance, net)
- LRC calculations (gross, reinsurance, net)
- Income statement items

---

## 5. Workflows and Processes

### 5.1 Raw Data to Final Report Workflow

**Scenario**: Company needs to calculate IFRS 17 liabilities for Q1 2024

1. **Create Valuation Period**
   - Finance team creates "Q1 2024" period
   - Sets period dates (January 1 - March 31, 2024)
   - Status: Draft

2. **Import Raw Data**
   - Data team imports contracts from policy system
   - Imports claims from claims system
   - System validates data and reports any issues
   - Data team fixes errors and re-imports

3. **Calculate Balances**
   - System automatically aggregates data by line of business and currency
   - Creates balance calculation results
   - Finance team reviews calculations

4. **Approve Balances**
   - Finance manager reviews balance calculations
   - Approves calculations that are correct
   - System records approval

5. **Copy to IFRS 4 Balances**
   - Approved balances are copied to IFRS 4 balance structure
   - This becomes the input for IFRS 17 calculations

6. **Run IFRS 17 Calculation**
   - Actuary runs IFRS 17 calculation
   - System calculates financial ratios
   - System classifies contracts into cohorts
   - System calculates LIC and LRC
   - System generates income statement

7. **Review Results**
   - Actuary reviews calculation results
   - Finance team validates numbers
   - Management reviews for reasonableness

8. **Generate Reports**
   - Generate LIC report for regulators
   - Generate LRC report for management
   - Generate income statement for financial reporting
   - Export reports to Excel

9. **Finalize Period**
   - Once all reviews are complete, period is finalized
   - No further changes allowed
   - Reports are ready for submission

### 5.2 Direct Balance Import Workflow

**Scenario**: Company already has IFRS 4 balances from another system

1. **Create Valuation Period**
   - Create reporting period

2. **Import IFRS 4 Balances**
   - Import balances directly from Excel/CSV
   - System validates data
   - Balances are ready for IFRS 17 calculation

3. **Run IFRS 17 Calculation**
   - Proceed directly to IFRS 17 calculation
   - Generate reports

### 5.3 Approval Workflow

**Balance Calculation Approval**
1. System calculates balances from raw data
2. Balance appears with status "Not Approved"
3. Finance analyst reviews calculation
4. If correct, analyst clicks "Approve"
5. System records:
   - Who approved
   - When approved
   - Status changes to "Approved"
6. Approved balances can be copied to IFRS 4

**Period Status Workflow**
- **Draft**: Period is being set up, data can be imported and modified
- **Review**: Period is under review, calculations can be run
- **Approved**: Period is approved, limited modifications allowed
- **Finalized**: Period is finalized, no modifications allowed

---

## 6. Key Concepts Explained

### 6.1 IFRS 17 and PAA

**IFRS 17** is an international accounting standard for insurance contracts. It requires insurance companies to:
- Measure insurance liabilities at current value
- Recognize profit over the coverage period
- Provide more transparent financial reporting

**PAA (Premium Allocation Approach)** is a simplified method for measuring insurance contracts that:
- Applies to contracts with coverage of 1 year or less
- Uses a simplified liability measurement
- Is less complex than the full IFRS 17 model

### 6.2 Liabilities Explained

**LIC (Liability for Incurred Claims)**
- Represents the amount the company owes for claims that have occurred
- Includes:
  - Outstanding claims (reported but not yet paid)
  - IBNR (claims that occurred but haven't been reported yet)
  - Risk adjustment (for uncertainty)

**LRC (Liability for Remaining Coverage)**
- Represents the liability for future coverage obligations
- Calculated as:
  - Unearned Premium Reserve (premium received but not yet earned)
  - Minus Deferred Acquisition Costs (costs that will be recovered)
  - Plus Loss Component (for unprofitable contracts)

### 6.3 Cohorts

Contracts are grouped into **cohorts** based on profitability:
- **Profitable (P)**: Contracts expected to be profitable
- **Marginal (M)**: Contracts with marginal profitability
- **Onerous (L)**: Contracts expected to be unprofitable

Classification is based on the **combined ratio**:
- Combined Ratio = Loss Ratio + Expense Ratio
- If combined ratio < 90%: Profitable
- If 90% ≤ combined ratio < 95%: Marginal
- If combined ratio ≥ 95%: Onerous

### 6.4 Risk Adjustment

**Risk Adjustment** is an amount added to liabilities to account for uncertainty. It represents the compensation the company would require to take on the uncertainty of the insurance contracts.

The system supports multiple methods:
- **Percentage Method**: Fixed percentage of claims
- **ZICARP**: Risk margin specific to each line of business
- **Cost of Capital**: Based on cost of capital rate
- **Confidence Level**: Based on statistical confidence level

### 6.5 Financial Ratios

The system calculates key financial ratios:
- **Loss Ratio**: Claims incurred / Net written premium
- **Expense Ratio**: (Commissions + Expenses) / Gross written premium
- **Combined Ratio**: Loss ratio + Expense ratio
- **Commission Ratio**: Net commission / Gross written premium

These ratios help assess profitability and are used for cohort classification.

---

## 7. System Capabilities

### 7.1 Data Import

**Supported Formats**
- Microsoft Excel (.xlsx, .xls)
- CSV files (.csv)

**Import Features**
- Automatic field recognition (handles different column names)
- Data validation before import
- Error reporting with specific details
- Preview before committing
- Batch import (multiple files)
- Progress tracking

**Data Sources**
- Policy administration systems
- Claims management systems
- Accounting systems
- Manual entry
- Excel exports from other systems

### 7.2 Calculations

**Automatic Calculations**
- Balance aggregation from raw data
- Financial ratio calculations
- Cohort classification
- LIC calculations
- LRC calculations
- Income statement generation
- Currency conversion

**Calculation Configuration**
- Configurable profitability thresholds
- Configurable risk adjustment methods
- Configurable calculation parameters
- Multiple calculation methods available

### 7.3 Reporting

**Report Types**
- LIC (Liability for Incurred Claims) Report
- LRC (Liability for Remaining Coverage) Report
- Income Statement
- Reconciliation Report
- Summary reports by period, line of business, currency

**Export Formats**
- Excel (formatted, ready for presentation)
- CSV (for further analysis)
- Filtered exports (by period, line of business, currency)

### 7.4 Multi-Currency

**Currency Support**
- Multiple currencies supported
- Base currency (company's functional currency)
- Presentation currency (for reporting)
- Period-specific exchange rates
- Automatic conversion to base currency
- Consolidated reporting

**Exchange Rate Management**
- Import exchange rates by period
- Support for different rate types (spot, average, period-end)
- Historical rate tracking
- Automatic consolidation

### 7.5 Data Management

**Organization**
- Data organized by reporting period
- Grouped by line of business
- Separated by currency
- Tracks data relationships

**Data Quality**
- Data validation on import
- Error detection and reporting
- Data completeness checks
- Duplicate detection

**Data History**
- Complete audit trail
- Import history
- Calculation history
- Approval history

---

## 8. User Roles and Responsibilities

### 8.1 Data Analyst

**Responsibilities**
- Import raw data (contracts, claims, premiums)
- Validate imported data
- Fix data errors
- Monitor import progress

**Key Activities**
- Upload data files
- Review import errors
- Correct and re-import data
- Download data templates

### 8.2 Finance Analyst

**Responsibilities**
- Review calculated balances
- Approve balance calculations
- Import IFRS 4 balances (if needed)
- Validate calculation results

**Key Activities**
- Review balance calculations
- Approve/reject calculations
- Copy approved balances to IFRS 4
- Validate financial numbers

### 8.3 Actuary

**Responsibilities**
- Configure calculation parameters
- Run IFRS 17 calculations
- Review calculation results
- Validate methodology

**Key Activities**
- Set up calculation configuration
- Run calculations
- Review LIC and LRC results
- Validate cohort classifications
- Review risk adjustments

### 8.4 Finance Manager

**Responsibilities**
- Review and approve calculations
- Finalize reporting periods
- Oversee reporting process
- Ensure compliance

**Key Activities**
- Review calculation results
- Approve final calculations
- Finalize periods
- Authorize report generation

### 8.5 Management

**Responsibilities**
- Review high-level results
- Approve financial statements
- Make strategic decisions
- Ensure regulatory compliance

**Key Activities**
- Review summary reports
- Approve financial statements
- Review trends and analysis
- Make business decisions

---

## 9. Benefits and Value

### 9.1 Time Savings

- **Automated Calculations**: Calculations that would take days manually are completed in minutes
- **Streamlined Processes**: Reduces manual data entry and reconciliation
- **Efficient Workflows**: Organized processes reduce time spent searching for information

### 9.2 Accuracy

- **Reduced Errors**: Automated calculations reduce human error
- **Data Validation**: System validates data before use
- **Consistent Methodology**: Ensures calculations follow consistent rules

### 9.3 Compliance

- **IFRS 17 Standards**: Ensures calculations comply with IFRS 17 requirements
- **Audit Trail**: Complete record of all actions and approvals
- **Regulatory Reporting**: Generates reports in required formats

### 9.4 Transparency

- **Complete Visibility**: All calculations and approvals are tracked
- **Audit Trail**: Full history of who did what and when
- **Data Lineage**: Track data from source to final report

### 9.5 Flexibility

- **Multiple Periods**: Support for quarterly, monthly, and year-end reporting
- **Multiple Currencies**: Handle operations in multiple currencies
- **Multiple Lines of Business**: Support for all insurance product lines
- **Configurable**: Adjust calculation parameters as needed

### 9.6 Scalability

- **Multi-Tenant**: Supports multiple companies or divisions
- **Large Data Volumes**: Handles large amounts of data efficiently
- **Growth Ready**: Can scale as business grows

---

## 10. Common Use Cases

### 10.1 Quarterly Reporting

**Scenario**: Company needs to prepare Q1 2024 IFRS 17 report

1. Create Q1 2024 valuation period
2. Import contracts and claims for Q1
3. System calculates balances
4. Finance team approves balances
5. Run IFRS 17 calculation
6. Generate reports
7. Review and finalize

**Time Saved**: Reduces reporting time from weeks to days

### 10.2 Year-End Reporting

**Scenario**: Annual IFRS 17 financial statements

1. Create year-end 2024 period
2. Import full year data
3. Calculate balances for the year
4. Run IFRS 17 calculations
5. Generate comprehensive reports
6. Management review and approval
7. Finalize and submit

**Benefit**: Ensures accuracy and compliance for annual reporting

### 10.3 Data Migration

**Scenario**: Migrating from legacy system

1. Export data from legacy system
2. Format data according to templates
3. Import into staging system
4. Validate imported data
5. Run calculations
6. Compare results with legacy system
7. Reconcile differences

**Benefit**: Smooth transition to new system

### 10.4 What-If Analysis

**Scenario**: Analyzing impact of different assumptions

1. Create test valuation period
2. Import data
3. Adjust calculation configuration
4. Run calculations with different parameters
5. Compare results
6. Make informed decisions

**Benefit**: Enables scenario analysis and planning

---

## 11. Getting Started

### 11.1 Initial Setup

1. **Configure Master Data**
   - Set up lines of business
   - Configure currencies
   - Set up exchange rates

2. **Configure Calculation Parameters**
   - Set profitability thresholds
   - Configure risk adjustment method
   - Set calculation parameters

3. **Create First Period**
   - Create valuation period
   - Set period dates
   - Set status to Draft

### 11.2 First Import

1. **Download Template**
   - Download data template
   - Review template structure
   - Understand required fields

2. **Prepare Data**
   - Export data from source system
   - Format according to template
   - Validate data manually

3. **Import Data**
   - Upload file
   - Review import preview
   - Fix any errors
   - Commit import

### 11.3 First Calculation

1. **Calculate Balances**
   - Trigger balance calculation
   - Review results
   - Approve if correct

2. **Run IFRS 17 Calculation**
   - Run calculation
   - Review results
   - Validate numbers

3. **Generate Reports**
   - Generate reports
   - Review format
   - Export to Excel

---

## 12. Support and Maintenance

### 12.1 System Maintenance

- **Regular Updates**: System is updated regularly with improvements
- **Bug Fixes**: Issues are addressed promptly
- **Feature Enhancements**: New features added based on user feedback

### 12.2 Data Backup

- **Automatic Backups**: Data is backed up regularly
- **Recovery**: Data can be restored if needed
- **Retention**: Historical data is retained for audit purposes

### 12.3 User Support

- **Documentation**: Comprehensive user guides available
- **Training**: Training materials and sessions provided
- **Help Desk**: Support available for questions and issues

---

## 13. Conclusion

The IFRS 17 PAA Staging System is a powerful tool that streamlines the complex process of calculating and reporting insurance liabilities under IFRS 17. By automating calculations, ensuring accuracy, and maintaining complete audit trails, the system helps insurance companies:

- **Save Time**: Reduce reporting time from weeks to days
- **Ensure Accuracy**: Minimize errors through automation
- **Maintain Compliance**: Meet IFRS 17 regulatory requirements
- **Improve Transparency**: Complete visibility into calculations and approvals
- **Enable Better Decisions**: Timely and accurate financial information

The system's flexibility, scalability, and comprehensive features make it an essential tool for insurance companies navigating the complexities of IFRS 17 compliance.

---

## Appendix: Glossary

**Balance Calculation**: The process of aggregating raw data (contracts, claims) into financial balances (premiums, reserves, expenses).

**Cohort**: A group of insurance contracts classified by profitability (Profitable, Marginal, Onerous).

**Combined Ratio**: A measure of profitability calculated as Loss Ratio + Expense Ratio. Values below 100% indicate profitability.

**IBNR**: Incurred But Not Reported - claims that have occurred but haven't been reported to the insurance company yet.

**IFRS 17**: International Financial Reporting Standard 17 - accounting standard for insurance contracts.

**LIC**: Liability for Incurred Claims - the amount owed for claims that have occurred.

**LRC**: Liability for Remaining Coverage - the liability for future coverage obligations.

**PAA**: Premium Allocation Approach - simplified method for measuring insurance contracts with coverage of 1 year or less.

**Risk Adjustment**: An amount added to liabilities to account for uncertainty.

**UPR**: Unearned Premium Reserve - premium received but not yet earned (for future coverage).

**Valuation Period**: A reporting period (quarterly, monthly, or year-end) for which calculations are performed.

---

**Document Version**: 1.0  
**Last Updated**: 2024  
**Target Audience**: Business Users, Finance Teams, Management

