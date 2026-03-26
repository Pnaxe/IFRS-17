# IFRS 17 Data Import Documentation

This comprehensive guide explains all data elements required to run the IFRS 17 Multi-tenant application, their role in IFRS 17 calculations, and how to format them for Excel import. Understanding these elements is crucial for accurate insurance contract liability measurement and financial reporting under IFRS 17.

## What is IFRS 17?
IFRS 17 is the International Financial Reporting Standard for Insurance Contracts, requiring insurers to measure insurance contract liabilities using sophisticated actuarial models. This application implements the three main measurement approaches: Building Block Approach (BBA), Premium Allocation Approach (PAA), and Variable Fee Approach (VFA).

## Table of Contents
1. [Countries](#countries)
2. [Currencies](#currencies)
3. [Business Units](#business-units)
4. [Product Lines](#product-lines)
5. [Product Types](#product-types)
6. [Portfolios](#portfolios)
7. [Cohort Groups](#cohort-groups)
8. [Measurement Periods](#measurement-periods)
9. [Exchange Rates](#exchange-rates)
10. [Chart of Accounts](#chart-of-accounts)
11. [Insurance Contracts](#insurance-contracts)
12. [Premium Payments](#premium-payments)
13. [Commissions](#commissions)
14. [Claim Payments](#claim-payments)
15. [PAA Configuration](#paa-configuration)

---

## Countries

Countries provide essential geographic and regulatory context for IFRS 17 calculations. Different countries have different insurance regulations affecting liability calculations, and country-specific tax rates affect after-tax cash flow projections. The economic environment and country risk affect discount rates and economic assumptions, while multi-national insurers need country-level reporting for regulatory purposes.

Countries enable jurisdiction-specific IFRS 17 calculations through regulatory segmentation for separate liability calculations for different regulatory regimes, country-specific economic assumptions including inflation and interest rates, jurisdiction-specific tax rates for after-tax liability calculations, and country-specific government bond yields for discount rate construction.

### Fields:
- **code** (Required): ISO 3-letter country code (standardized international identifier)
- **name** (Required): Country name (for display and reporting)
- **alpha_2_code** (Optional): ISO 2-letter country code (alternative identifier)
- **numeric_code** (Optional): ISO numeric country code (for system integration)

### Example Excel Format:
| code | name | alpha_2_code | numeric_code |
|------|------|--------------|--------------|
| ZWE | Zimbabwe | ZW | 716 |
| ZAF | South Africa | ZA | 710 |
| BWA | Botswana | BW | 072 |
| ZMB | Zambia | ZM | 894 |

---

## Currencies

Currencies are fundamental to IFRS 17 financial calculations and multi-currency reporting. All IFRS 17 calculations must be performed in appropriate currencies, and currency mismatches between assets and liabilities create financial risks. Multi-currency entities need currency translation for group reporting, and currency-specific risk-free rates are used for present value calculations.

Currencies enable multi-currency IFRS 17 implementations by defining the functional currency as the primary currency of each business unit for liability measurement, the presentation currency for consolidated financial statements, foreign exchange translation that affects CSM and liability values, and precision control through decimal places for appropriate rounding in financial calculations.

### Fields:
- **code** (Required): ISO 3-letter currency code (international standard)
- **name** (Required): Currency name (for display and reporting)
- **symbol** (Optional): Currency symbol (for user interface display)
- **decimal_places** (Optional): Number of decimal places for precision (affects rounding)

### Example Excel Format:
| code | name | symbol | decimal_places |
|------|------|--------|----------------|
| ZWL | Zimbabwean Dollar | Z$ | 2 |
| USD | US Dollar | $ | 2 |
| ZAR | South African Rand | R | 2 |
| BWP | Botswana Pula | P | 2 |

---

## Business Units

Business units represent the operational and legal entities within your insurance organization and are fundamental to IFRS 17 implementation. Each business unit typically has its own functional currency, regulatory jurisdiction, and operational characteristics. Business units are essential for proper liability measurement as they define the boundaries for cash flow aggregation and risk assessment.

Business units provide the organizational framework for IFRS 17 calculations by establishing functional currency boundaries for liability measurement, defining regulatory jurisdictions for compliance reporting, enabling separate portfolio management and risk assessment, and supporting multi-entity consolidation for group-level IFRS 17 reporting.

### Fields:
- **code** (Required): Unique business unit identifier (for system reference)
- **name** (Required): Business unit name (for display and reporting)
- **legal_name** (Optional): Legal entity name (for regulatory compliance)
- **country** (Required): Reference to Country code (determines regulatory jurisdiction)
- **functional_currency** (Required): Reference to Currency code (primary operating currency)
- **presentation_currency** (Required): Reference to Currency code (reporting currency)
- **regulatory_jurisdiction** (Optional): Regulatory jurisdiction (for compliance tracking)
- **license_number** (Optional): Insurance license number (for regulatory identification)

### Example Excel Format:
| code | name | legal_name | country | functional_currency | presentation_currency | regulatory_jurisdiction | license_number |
|------|------|------------|---------|--------------------|--------------------|------------------------|----------------|
| ZW001 | Zimbabwe Operations | ABC Life Assurance Company ZW | ZWE | USD | USD | Harare | IPEC-LIC001 |
| ZW002 | Regional Operations | XYZ Insurance Zimbabwe Ltd | ZWE | USD | USD | Harare | IPEC-LIC002 |
| BU003 | Canadian Operations | ABC Insurance Canada Inc | CAN | CAD | USD | Ontario | LIC345678 |
| BU004 | European Operations | ABC Insurance Europe SA | EUR | EUR | USD | Luxembourg | LIC901234 |

---

## Product Lines

Product lines represent the highest level of insurance product categorization and are fundamental to IFRS 17 compliance. Think of product lines as the main categories of insurance your company sells (like Life, Health, Property). These categories help organize your business and are required for proper financial reporting, serving as the top-level hierarchy for risk aggregation in IFRS 17 calculations.

Product lines are essential because they help aggregate similar risks for portfolio-level calculations, are required for regulatory submissions and financial statement disclosures, and enable proper business unit performance analysis under IFRS 17. They're used in portfolio construction for liability measurement, onerous contract testing at the appropriate aggregation level, CSM allocation and amortization patterns, and regulatory capital calculations and solvency reporting.

### Fields:
- **code** (Required): Unique identifier for the product line
- **name** (Required): Product line name (for display and reporting)
- **description** (Optional): Detailed description (for documentation and training)
- **line_of_business** (Optional): Line of business classification (for regulatory reporting)

### Example Excel Format:
| code | name | description | line_of_business |
|------|------|-------------|------------------|
| PL001 | Life Assurance | Individual and group life assurance products for Zimbabwean market | LIFE |
| PL002 | Medical Aid | Medical aid and health insurance coverage in Zimbabwe | HEALTH |
| PL003 | Short-term Insurance | Motor, property and casualty insurance for Zimbabwe | PROPERTY_CASUALTY |
| PL004 | Pension & Annuities | Retirement annuities and pension products for Zimbabwean workers | ANNUITIES |

---

## Product Types

Product types define specific insurance products within product lines and are crucial for IFRS 17 liability calculations. Each product type has unique characteristics that affect cash flow patterns, risk profiles, and measurement approaches. Product types determine which IFRS 17 measurement model (BBA, PAA, or VFA) should be applied and influence the calculation of insurance contract liabilities.

Product types enable precise IFRS 17 calculations by defining measurement model eligibility criteria, establishing cash flow pattern templates for liability calculations, determining risk adjustment methodologies appropriate for each product, and supporting product-specific assumption sets for actuarial modeling.

### Fields:
- **code** (Required): Unique product type identifier
- **name** (Required): Product type name (for display and reporting)
- **description** (Optional): Detailed description (for documentation)
- **product_line** (Required): Reference to Product Line code (establishes hierarchy)
- **measurement_model** (Required): IFRS 17 measurement approach
  - Choices: BBA (Building Block Approach), PAA (Premium Allocation Approach), VFA (Variable Fee Approach)
- **coverage_type** (Required): Type of insurance coverage
  - Choices: TERM_LIFE, WHOLE_LIFE, ENDOWMENT, ANNUITY, HEALTH, DISABILITY, PROPERTY, CASUALTY, REINSURANCE
- **premium_pattern** (Optional): Premium payment pattern
  - Choices: SINGLE, LEVEL, INCREASING, DECREASING, FLEXIBLE

### Example Excel Format:
| code | name | description | product_line | measurement_model | coverage_type | premium_pattern |
|------|------|-------------|--------------|-------------------|---------------|-----------------|
| PT001 | Term Assurance 15 | 15-year term life assurance for Zimbabwean families | PL001 | BBA | TERM_LIFE | LEVEL |
| PT002 | Whole Life ZW | Permanent life assurance with USD cash value | PL001 | VFA | WHOLE_LIFE | LEVEL |
| PT003 | Medical Aid Basic | Basic medical aid coverage for Zimbabwe | PL002 | PAA | HEALTH | LEVEL |
| PT004 | Motor Comprehensive | Comprehensive motor vehicle insurance for Zimbabwe | PL003 | PAA | CASUALTY | LEVEL |

---

## Portfolios

Portfolios group insurance contracts with similar risk characteristics and are fundamental to IFRS 17 liability measurement. IFRS 17 requires contracts to be grouped into portfolios of similar risks, and portfolios form the basis for onerous contract testing and CSM calculation. Each portfolio must have consistent risk characteristics and be managed together for risk management purposes.

Portfolios provide the risk aggregation framework for IFRS 17 by establishing boundaries for liability measurement and onerous contract testing, enabling consistent risk management and capital allocation, supporting portfolio-level performance analysis and reporting, and facilitating reinsurance contract matching with underlying insurance portfolios.

### Fields:
- **code** (Required): Unique portfolio identifier
- **name** (Required): Portfolio name (for display and reporting)
- **description** (Optional): Detailed description (for documentation)
- **business_unit** (Required): Reference to Business Unit code (organizational boundary)
- **currency** (Required): Reference to Currency code (portfolio currency)
- **risk_profile** (Optional): Risk profile description (for risk management)
- **portfolio_type** (Required): Type of portfolio
  - Choices: INSURANCE, REINSURANCE_HELD
- **underlying_insurance_portfolio** (Optional): Reference to underlying insurance portfolio (for reinsurance)

### Example Excel Format:
| code | name | description | business_unit | currency | risk_profile | portfolio_type | underlying_insurance_portfolio |
|------|------|-------------|---------------|----------|--------------|----------------|-------------------------------|
| PF001 | Zimbabwe Life Portfolio | Main life assurance portfolio for Zimbabwe | BU001 | USD | Individual life risks in Zimbabwe | INSURANCE | |
| PF002 | Reinsurance ZW Portfolio | Reinsurance contracts for Zimbabwe operations | BU001 | USD | Quota share reinsurance with Munich Re | REINSURANCE_HELD | PF001 |
| PF003 | Medical Aid Portfolio | Medical aid contracts for Zimbabwe | BU002 | USD | Medical and health risks in Zimbabwe | INSURANCE | |
| PF004 | Motor & Property Portfolio | Motor and property insurance for Zimbabwe | BU003 | USD | Motor and property risks in Zimbabwe | INSURANCE | |

---

## Cohort Groups

Cohort groups aggregate insurance contracts issued in the same period with similar profitability characteristics, as required by IFRS 17. Contracts must be grouped into cohorts based on issue year and profitability assessment (onerous, no significant possibility of becoming onerous, or remaining). Cohort groups are essential for CSM calculation and onerous contract identification.

Cohort groups enable IFRS 17-compliant contract aggregation by establishing temporal boundaries for contract grouping based on issue periods, facilitating profitability-based segregation for onerous contract testing, supporting CSM calculation and allocation methodologies, and enabling cohort-level performance tracking and variance analysis.

### Fields:
- **code** (Required): Unique cohort group identifier
- **name** (Required): Cohort group name (for display and reporting)
- **portfolio** (Required): Reference to Portfolio code (establishes portfolio membership)
- **cohort_type** (Required): Type of cohort
  - Choices: INSURANCE, REINSURANCE
- **underlying_insurance_cohorts** (Optional): For reinsurance cohorts, references to insurance cohorts covered
- **issue_year** (Required): Year when contracts in this cohort were issued
- **issue_quarter** (Optional): Quarter when contracts were issued (1-4)
- **profitability_group** (Required): Must be one of:
  - `ONEROUS` - Onerous contracts (loss-making at initial recognition)
  - `NO_SIGNIFICANT_POSSIBILITY` - No significant possibility of becoming onerous
  - `REMAINING` - Remaining contracts
- **measurement_model** (Required): Must be one of:
  - `GMM` - General Measurement Model
  - `PAA` - Premium Allocation Approach
  - `VFA` - Variable Fee Approach
- **valuation_status** (Required): Must be one of:
  - `ACTIVE` - Active for valuation
  - `INACTIVE` - Inactive
  - `ARCHIVED` - Archived

### Example Excel Format:
| code | name | portfolio | cohort_type | issue_year | issue_quarter | profitability_group | measurement_model | valuation_status |
|------|------|-----------|-------------|------------|---------------|-------------------|-------------------|------------------|
| CG001 | 2023 Q1 Zimbabwe Life Cohort | PF001 | INSURANCE | 2023 | 1 | NO_SIGNIFICANT_POSSIBILITY | GMM | ACTIVE |
| CG002 | 2023 Munich Re ZW Cohort | PF002 | REINSURANCE | 2023 | | REMAINING | GMM | ACTIVE |
| CG003 | 2023 Q2 Medical Aid Cohort | PF003 | INSURANCE | 2023 | 2 | NO_SIGNIFICANT_POSSIBILITY | PAA | ACTIVE |
| CG004 | 2022 Q4 Onerous Motor Cohort | PF004 | INSURANCE | 2022 | 4 | ONEROUS | GMM | ACTIVE |

---

## Measurement Periods

Measurement periods define the temporal framework for all IFRS 17 calculations and reporting. IFRS 17 requires period-end liability measurements for each reporting period, and the Contractual Service Margin must be recognized systematically over coverage periods. Risk adjustments must be updated each measurement period based on current estimates, and period-over-period changes in insurance liabilities must be analyzed and reported.

Measurement periods establish the calculation cadence for IFRS 17 by providing temporal boundaries for liability measurements, enabling systematic CSM recognition over time, facilitating risk adjustment updates based on current estimates, and supporting performance analysis through period-over-period variance reporting.

### Fields:
- **period_name** (Required): Name of the measurement period (for display and identification)
- **period_code** (Required): Unique period identifier (for system tracking)
- **period_type** (Required): Type of period (determines calculation frequency)
  - Choices: MONTHLY, QUARTERLY, SEMI_ANNUAL, ANNUAL, CUSTOM
- **status** (Required): Period status (controls calculation workflow)
  - Choices: DRAFT, OPEN, CLOSED, LOCKED, ARCHIVED
- **start_date** (Required): Period start date (YYYY-MM-DD format)
- **end_date** (Required): Period end date (YYYY-MM-DD format)
- **reporting_date** (Required): Reporting date (YYYY-MM-DD format)
- **financial_year** (Required): Financial year (integer)
- **period_number** (Required): Period number within financial year (integer)
- **functional_currency** (Required): Reference to Currency code (calculation currency)
- **presentation_currency** (Required): Reference to Currency code (reporting currency)
- **exchange_rate** (Optional): Exchange rate (decimal with up to 6 decimal places)
- **is_current_period** (Optional): Boolean (TRUE/FALSE for current period identification)

### Example Excel Format:
| period_name | period_code | period_type | status | start_date | end_date | reporting_date | financial_year | period_number | functional_currency | presentation_currency | exchange_rate | is_current_period |
|-------------|-------------|-------------|--------|------------|----------|----------------|----------------|---------------|--------------------|--------------------|---------------|-------------------|
| Q1 2024 | 2024Q1 | QUARTERLY | OPEN | 2024-01-01 | 2024-03-31 | 2024-03-31 | 2024 | 1 | USD | USD | 1.000000 | TRUE |
| Q4 2023 | 2023Q4 | QUARTERLY | CLOSED | 2023-10-01 | 2023-12-31 | 2023-12-31 | 2023 | 4 | USD | USD | 1.000000 | FALSE |
| Dec 2023 | 2023M12 | MONTHLY | CLOSED | 2023-12-01 | 2023-12-31 | 2023-12-31 | 2023 | 12 | USD | USD | 1.000000 | FALSE |
| FY 2023 | 2023A | ANNUAL | LOCKED | 2023-01-01 | 2023-12-31 | 2023-12-31 | 2023 | 1 | USD | USD | 1.000000 | FALSE |

---

## Exchange Rates

Exchange rates are fundamental for multi-currency IFRS 17 implementations and financial reporting. Insurance liabilities in foreign currencies must be translated to presentation currency, and the Contractual Service Margin requires specific translation methodologies under IFRS 17. Risk adjustments must be consistently translated across reporting periods, and multi-currency entities require exchange rates for group-level IFRS 17 reporting.

Exchange rates enable accurate multi-currency IFRS 17 reporting by providing currency translation mechanisms for liability measurements, supporting CSM translation methodologies that comply with IFRS 17 requirements, ensuring consistent risk adjustment translation across periods, and facilitating group-level consolidation for multi-currency operations.

### Fields:

#### ExchangeRate (Master Data):
- **code** (Required): Exchange rate identifier (unique system reference)
- **name** (Required): Exchange rate name (for display purposes)
- **description** (Optional): Description (additional context)
- **category** (Optional): Category (for grouping and organization)
- **base_currency** (Required): Reference to Currency code (base currency in the rate)
- **quote_currency** (Required): Reference to Currency code (quote currency in the rate)
- **rate_type** (Required): Type of exchange rate (determines usage context)
  - Choices: SPOT, FORWARD, CROSS, CENTRAL_BANK, FIXING
- **data_source** (Optional): Source of the rate (for audit trail)
- **data_provider** (Optional): Provider of the rate (for data governance)

#### ExchangeRateData (Time Series Data):
- **exchange_rate** (Required): Reference to ExchangeRate code (links to master data)
- **observation_date** (Required): Date of the rate observation (YYYY-MM-DD format)
- **rate** (Required): Exchange rate value (decimal)
- **bid_rate** (Optional): Bid rate (decimal value)
- **ask_rate** (Optional): Ask rate (decimal value)

### Example Excel Format:

#### ExchangeRate Sheet:
| code | name | description | category | base_currency | quote_currency | rate_type | data_source | data_provider |
|------|------|-------------|----------|---------------|----------------|-----------|-------------|---------------|
| USDZWL | USD to ZWL | US Dollar to Zimbabwean Dollar | FX | USD | ZWL | SPOT | RBZ | Reserve Bank of Zimbabwe |
| USDZAR | USD to ZAR | US Dollar to South African Rand | FX | USD | ZAR | SPOT | SARB | South African Reserve Bank |
| USDBWP | USD to BWP | US Dollar to Botswana Pula | FX | USD | BWP | SPOT | BOB | Bank of Botswana |
| ZWLUSD | ZWL to USD | Zimbabwean Dollar to US Dollar | FX | ZWL | USD | SPOT | RBZ | Reserve Bank of Zimbabwe |

#### ExchangeRateData Sheet:
| exchange_rate | observation_date | rate | bid_rate | ask_rate |
|---------------|------------------|------|----------|----------|
| USDZWL | 2023-12-01 | 322.50 | 322.00 | 323.00 |
| USDZAR | 2023-12-01 | 18.75 | 18.70 | 18.80 |
| USDBWP | 2023-12-01 | 13.45 | 13.40 | 13.50 |
| ZWLUSD | 2023-12-01 | 0.0031 | 0.0030 | 0.0032 |

---

## Chart of Accounts

The Chart of Accounts defines the financial account structure for IFRS 17 reporting and general ledger operations. This is the core structure for financial reporting and includes IFRS 17-specific classifications.

### Fields

- **account_code** (required): Unique account code (e.g., 1010, 2010.100)
- **account_name** (required): Descriptive account name
- **description**: Detailed account description and usage guidelines
- **account_type** (required): High-level account type classification
  - Choices: OTHER_NON_CURRENT_ASSET, OTHER_CURRENT_ASSET, FIXED_ASSET, INVENTORIES, INVESTMENTS, TRADE_RECEIVABLES, CASH_AND_CASH_EQUIVALENTS, NON_CURRENT_LIABILITY, OTHER_CURRENT_LIABILITY, TRADE_PAYABLES, TAXATION_LIABILITY, DEFERRED_TAX, EQUITY, RETAINED_EARNINGS, SHARE_CAPITAL, DIVIDENDS_PAID, REVENUE, EXPENSE, COST_OF_SALES, OTHER_INCOME, OTHER_EXPENSE, INSURANCE_CONTRACT, REINSURANCE_CONTRACT, OCI, SUSPENSE
- **ifrs17_component**: IFRS 17 component this account relates to
  - Choices: NONE, LRC, LIC, CSM, RA, ONEROUS_LOSS, ACQUISITION_COSTS, INSURANCE_REVENUE, INSURANCE_SERVICE_EXPENSES, INSURANCE_FINANCE_COSTS, REINSURANCE_ASSETS, REINSURANCE_EXPENSES
- **ifrs4_component**: IFRS 4 component for transition purposes
  - Choices: NONE, UNEARNED_PREMIUM, CLAIMS_OUTSTANDING, DEFERRED_ACQUISITION_COSTS, PREMIUM_DEFICIENCY_RESERVE, UNEXPIRED_RISK_RESERVE, CATASTROPHE_RESERVE
- **parent_account**: Parent account code in the hierarchy
- **is_group_header**: Whether this account is a group header (no postings allowed)
- **appears_in_cash_flow**: Appears on Statement of Cash Flows
- **insurance_contract_type**: Type of insurance contract
  - Choices: INSURANCE, REINSURANCE_HELD, REINSURANCE_ISSUED, NONE
- **measurement_model**: Measurement model this account relates to
  - Choices: PAA, GMM, VFA, NONE
- **is_active**: Whether this account is active for use
- **allow_posting**: Whether journal entries can be posted to this account
- **is_system_account**: Whether this is a system-generated account
- **initial_balance_amount**: Opening balance amount for this account
- **initial_balance_date**: Date when the initial balance was recorded
- **is_tax_affected**: Whether transactions affect tax calculations
- **tax_classification**: Tax classification for this account
  - Choices: TAXABLE, NON_TAXABLE, DEFERRED_TAX, (blank)
- **currency** (required): Account currency code
- **is_consolidation_account**: Whether this is a consolidation account
- **product_line**: Product line for segment reporting
- **business_unit**: Business unit this account belongs to
- **balance_validation_percentage**: Maximum percentage variance allowed from expected balance

### Example Excel Format

| account_code | account_name | description | account_type | ifrs17_component | parent_account | currency | business_unit | is_active | allow_posting |
|--------------|--------------|-------------|--------------|------------------|----------------|----------|---------------|-----------|---------------|

### Examples

| account_code | account_name | description | account_type | ifrs17_component | parent_account | currency | business_unit | is_active | allow_posting |
|--------------|--------------|-------------|--------------|------------------|----------------|----------|---------------|-----------|---------------|
| 1000 | Current Assets | Current assets group header | OTHER_CURRENT_ASSET | NONE |  | ZWL | ABC Life Assurance Company ZW | TRUE | FALSE |
| 1010 | Cash at Bank | Cash held in bank accounts | CASH_AND_CASH_EQUIVALENTS | NONE | 1000 | ZWL | ABC Life Assurance Company ZW | TRUE | TRUE |
| 1020 | Trade Receivables | Amounts owed by customers | TRADE_RECEIVABLES | NONE | 1000 | ZWL | ABC Life Assurance Company ZW | TRUE | TRUE |
| 2000 | Current Liabilities | Current liabilities group header | OTHER_CURRENT_LIABILITY | NONE |  | ZWL | ABC Life Assurance Company ZW | TRUE | FALSE |
| 2100 | Insurance Contract Liabilities | IFRS 17 insurance contract liabilities | INSURANCE_CONTRACT | LIC | 2000 | ZWL | ABC Life Assurance Company ZW | TRUE | TRUE |
| 2110 | Liability for Remaining Coverage | LRC under IFRS 17 | INSURANCE_CONTRACT | LRC | 2100 | ZWL | ABC Life Assurance Company ZW | TRUE | TRUE |
| 3000 | Equity | Equity group header | EQUITY | NONE |  | ZWL | ABC Life Assurance Company ZW | TRUE | FALSE |
| 4000 | Insurance Revenue | IFRS 17 insurance revenue | REVENUE | INSURANCE_REVENUE |  | ZWL | ABC Life Assurance Company ZW | TRUE | TRUE |
| 5000 | Insurance Service Expenses | IFRS 17 insurance service expenses | EXPENSE | INSURANCE_SERVICE_EXPENSES |  | ZWL | ABC Life Assurance Company ZW | TRUE | TRUE |

---

## Insurance Contracts

Insurance contracts are the fundamental building blocks of IFRS 17 calculations and contain all the essential data needed for liability measurement. These are the individual insurance policies sold to customers, containing all the specific details about coverage, premiums, and policyholder information. Each contract must be properly categorized and tracked to ensure accurate financial reporting under IFRS 17.

Insurance contracts drive the entire IFRS 17 calculation process as contract terms determine future cash inflows (premiums) and outflows (claims, expenses), sum assured and premiums drive the calculation of insurance liabilities, policyholder characteristics affect mortality and morbidity assumptions, and contract-level data enables calculation of CSM and identification of onerous contracts. Contract details are also required for regulatory reporting and solvency calculations.

### Fields:
- **contract_number** (Required): Unique contract identifier (primary key for tracking)
- **contract_type** (Required): Type of insurance contract
  - Choices: DIRECT, REINSURANCE_CEDED, REINSURANCE_ASSUMED
- **contract_status** (Required): Current status of the contract
  - Choices: ACTIVE, LAPSED, SURRENDERED, MATURED, CLAIMED, CANCELLED
- **product_type** (Required): Reference to Product Type code (determines product characteristics)
- **cohort_group** (Required): Reference to Cohort Group code (for IFRS 17 grouping)
- **issue_date** (Required): Date contract was issued (YYYY-MM-DD)
- **inception_date** (Required): Date coverage begins (YYYY-MM-DD)
- **maturity_date** (Optional): Date contract matures (YYYY-MM-DD)
- **sum_assured** (Required): Sum assured amount (decimal)
- **modal_premium** (Required): Modal premium amount (decimal)
- **premium_frequency** (Required): Premium payment frequency
  - Choices: MONTHLY, QUARTERLY, SEMI_ANNUAL, ANNUAL, SINGLE
- **contract_currency** (Required): Reference to Currency code (contract currency)
- **date_of_birth** (Optional): Insured's date of birth (YYYY-MM-DD)
- **insured_gender** (Optional): Insured's gender
  - Choices: MALE, FEMALE, OTHER
- **insured_smoking_status** (Optional): Insured's smoking status
  - Choices: SMOKER, NON_SMOKER, UNKNOWN
- **policy_holder_name** (Optional): Name of the policy holder
- **insured_name** (Optional): Name of the insured person
- **beneficiary_name** (Optional): Name of the beneficiary
- **agent_code** (Optional): Agent identifier
- **sales_channel** (Optional): Sales channel
  - Choices: DIRECT, AGENT, BROKER, BANCASSURANCE, ONLINE, TELEMARKETING
- **underwriting_class** (Optional): Underwriting classification
- **medical_loading** (Optional): Medical loading percentage (decimal)
- **occupation_loading** (Optional): Occupation loading percentage (decimal)
- **geographical_loading** (Optional): Geographical loading percentage (decimal)
- **policy_fee** (Optional): Policy administration fee (decimal)
- **surrender_value** (Optional): Current surrender value (decimal)
- **loan_amount** (Optional): Outstanding loan amount (decimal)
- **dividend_option** (Optional): Dividend option
  - Choices: CASH, ACCUMULATE, REDUCE_PREMIUM, PAID_UP_ADDITIONS
- **nomination_details** (Optional): Nomination details (text)
- **assignment_details** (Optional): Assignment details (text)
- **exclusions** (Optional): Policy exclusions (text)
- **special_conditions** (Optional): Special conditions (text)
- **reinsurer_name** (Optional): Name of the reinsurer (for reinsurance contracts)
- **reinsurer_code** (Optional): Reinsurer identifier
- **reinsurer_rating** (Optional): Credit rating of the reinsurer
- **coverage_percentage** (Optional): Percentage of risk ceded (0-100%)
- **retention_amount** (Optional): Retention amount for excess of loss contracts
- **limit_amount** (Optional): Coverage limit for excess of loss contracts
- **reinsurance_premium_amount** (Optional): Total reinsurance premium amount
- **commission_amount** (Optional): Total commission amount from reinsurer
- **reinsurance_commission_amount** (Optional): Total reinsurance commission amount
- **profit_commission_amount** (Optional): Total profit commission amount
- **cedent** (Optional): Reference to Business Unit code (the ceding company)
- **reinsurance_contract** (Optional): Reference to covering reinsurance contract
- **riders** (Optional): List of rider codes (JSON format)
- **bonus_options** (Optional): Bonus options (JSON format)
- **surrender_charge_schedule** (Optional): Surrender charge schedule (JSON format)

### Example Excel Format:
| contract_number | contract_type | contract_status | product_type | cohort_group | issue_date | inception_date | maturity_date | sum_assured | modal_premium | premium_frequency | contract_currency | date_of_birth | insured_gender | insured_smoking_status |
|----------------|---------------|-----------------|--------------|--------------|------------|----------------|---------------|-------------|---------------|-------------------|-------------------|---------------|----------------|------------------------|
| ZW001 | DIRECT | ACTIVE | PT001 | CG001 | 2023-01-10 | 2023-01-15 | 2038-01-15 | 100000 | 500 | MONTHLY | USD | 1988-01-15 | MALE | NON_SMOKER |
| ZW002 | DIRECT | ACTIVE | PT002 | CG001 | 2023-02-05 | 2023-02-10 | 2073-02-10 | 250000 | 2500 | ANNUAL | USD | 1975-03-20 | FEMALE | NON_SMOKER |
| ZW003 | DIRECT | LAPSED | PT003 | CG003 | 2023-03-15 | 2023-03-20 | 2024-03-20 | 50000 | 150 | MONTHLY | USD | 1990-07-10 | MALE | SMOKER |
| ZW004 | REINSURANCE_CEDED | ACTIVE | PT001 | CG002 | 2023-01-25 | 2023-02-01 | 2038-02-01 | 500000 | 1000 | QUARTERLY | USD | 1985-12-05 | FEMALE | NON_SMOKER |

---

## Premium Payments

Premium payments track the collection of insurance premiums and are essential for IFRS 17 cash flow modeling and liability measurement. Premium payment patterns affect the Liability for Remaining Coverage (LRC) calculation, while payment timing impacts present value calculations. Premium payment experience is used to validate actuarial assumptions and update future cash flow projections.

Premium payments support IFRS 17 compliance through cash flow modeling where actual premium receipts are compared with expected patterns for assumption validation, liability measurement as premium payments reduce the Liability for Remaining Coverage, experience analysis by tracking payment patterns against expected schedules for model refinement, and onerous contract testing where premium shortfalls may indicate onerous contracts.

### Fields:
- **contract** (Required): Reference to Insurance Contract code
- **due_date** (Required): Premium due date (YYYY-MM-DD)
- **payment_date** (Optional): Actual payment date (YYYY-MM-DD)
- **premium_amount** (Required): Premium amount due (decimal)
- **payment_amount** (Optional): Amount actually paid (decimal)
- **late_fees** (Optional): Late payment fees (decimal)
- **payment_status** (Required): Payment status
  - Choices: PENDING, PAID, OVERDUE, PARTIAL, WAIVED
- **payment_method** (Optional): Method of payment
  - Choices: BANK_TRANSFER, DIRECT_DEBIT, CHEQUE, CASH, CREDIT_CARD, ELECTRONIC, OTHER
- **reference_number** (Optional): Payment reference number
- **payment_notes** (Optional): Additional payment notes
- **grace_period_days** (Optional): Grace period in days (integer, minimum: 0)

### Example Excel Format:
| contract | due_date | payment_date | premium_amount | payment_amount | late_fees | payment_status | payment_method | reference_number | payment_notes | grace_period_days |
|----------|----------|--------------|----------------|----------------|-----------|----------------|----------------|------------------|---------------|-------------------|
| ZW001 | 2023-01-15 | 2023-01-15 | 500.00 | 500.00 | 0.00 | PAID | DIRECT_DEBIT | ZW-DD123456 | On-time payment via Bank A | 30 |
| ZW001 | 2023-02-15 | 2023-02-20 | 500.00 | 500.00 | 25.00 | PAID | BANK_TRANSFER | ZW-BT789012 | Late payment with fees via Bank B | 30 |
| ZW002 | 2023-01-10 | | 750.00 | | 0.00 | PENDING | | | Awaiting payment from Harare client | 15 |
| ZW003 | 2023-01-05 | 2023-01-05 | 1200.00 | 600.00 | 0.00 | PARTIAL | BANK_TRANSFER | ZW-CC345678 | Partial payment via Bank C | 45 |

---

## Commissions

Commissions track payments to agents, brokers, and reinsurance commission receipts, which are critical for IFRS 17 acquisition cost calculations and cash flow modeling. Commission expenses are part of fulfillment cash flows that affect liability measurement, while commission timing impacts the present value of cash flows. Different commission types require different accounting treatments under IFRS 17.

Commissions support IFRS 17 implementation through acquisition cost allocation where agent commissions are part of directly attributable costs included in liability measurement, cash flow modeling as commission payments affect the timing and amount of cash outflows, CSM calculation where acquisition costs impact initial CSM measurement, and reinsurance accounting where reinsurance commissions affect the measurement of reinsurance contract assets.

### Fields:
- **contract** (Required): Reference to Insurance Contract code
- **commission_type** (Required): Type of commission
  - Choices: AGENT_PAID, BROKER_PAID, REINSURANCE_RECEIVED, OVERRIDE, BONUS
- **base_amount** (Required): Base amount for commission calculation (usually premium)
- **commission_rate** (Required): Commission rate as decimal (0.0000-1.0000)
- **commission_amount** (Required): Calculated commission amount (decimal)
- **payment_date** (Optional): Date commission was paid/received (YYYY-MM-DD)
- **due_date** (Optional): Date commission is due (YYYY-MM-DD)
- **payment_status** (Required): Payment status
  - Choices: PENDING, PAID, OVERDUE, PARTIAL, WAIVED
- **agent_code** (Optional): Agent or broker identifier
- **agent_name** (Optional): Agent or broker name
- **payment_reference** (Optional): Payment reference number
- **commission_notes** (Optional): Additional commission notes

### Example Excel Format:
| contract | commission_type | base_amount | commission_rate | commission_amount | payment_date | due_date | payment_status | agent_code | agent_name | payment_reference | commission_notes |
|----------|----------------|-------------|-----------------|-------------------|--------------|----------|----------------|------------|------------|-------------------|------------------|
| ZW001 | AGENT_PAID | 6000.00 | 0.1500 | 900.00 | 2023-01-20 | 2023-01-15 | PAID | ZW-AGT001 | Agent A Harare | ZW-PAY123456 | First year commission - Harare |
| ZW001 | BROKER_PAID | 6000.00 | 0.0500 | 300.00 | 2023-01-25 | 2023-01-20 | PAID | ZW-BRK001 | ABC Brokers ZW | ZW-PAY789012 | Broker override - Bulawayo |
| ZW002 | REINSURANCE_RECEIVED | 9000.00 | 0.2000 | 1800.00 | 2023-02-01 | 2023-01-31 | PAID | ZW-REIN001 | Global Re Zimbabwe | ZW-REC345678 | Reinsurance commission |
| ZW003 | OVERRIDE | 14400.00 | 0.0250 | 360.00 | | 2023-02-15 | PENDING | ZW-MGR001 | Regional Manager B | | Management override |

---

## Claim Payments

Claim payments track the settlement of insurance claims and are fundamental to IFRS 17 liability measurement and cash flow modeling. Claim payment patterns affect the Liability for Incurred Claims (LIC) calculation, while claim settlement timing impacts present value calculations. Claim payment experience is used to validate actuarial assumptions and update future projections.

Claim payments support IFRS 17 compliance through liability measurement where actual claim payments reduce the Liability for Incurred Claims and affect cash flow projections, experience analysis by comparing actual claim patterns with expected patterns for assumption updates, onerous contract testing where higher than expected claims may indicate onerous contracts, and cash flow modeling as claim payments are a major component of fulfillment cash flows.

### Fields:
- **claim** (Required): Reference to Claim code
- **payment_date** (Required): Date of claim payment (YYYY-MM-DD)
- **payment_amount** (Required): Amount paid (decimal)
- **payment_type** (Required): Type of payment
  - Choices: BENEFIT, EXPENSE, SETTLEMENT, PARTIAL, ADVANCE
- **payment_method** (Optional): Method of payment
  - Choices: BANK_TRANSFER, CHEQUE, CASH, ELECTRONIC, OTHER
- **payee_name** (Optional): Name of payment recipient
- **payment_reference** (Optional): Payment reference number
- **currency** (Required): Reference to Currency code
- **exchange_rate** (Optional): Exchange rate if different from contract currency
- **payment_notes** (Optional): Additional payment notes
- **recovery_amount** (Optional): Amount recovered from reinsurance (decimal)
- **net_payment** (Optional): Net payment after recoveries (decimal)

### Example Excel Format:
| claim | payment_date | payment_amount | payment_type | payment_method | payee_name | payment_reference | currency | exchange_rate | payment_notes | recovery_amount | net_payment |
|-------|--------------|----------------|--------------|----------------|------------|-------------------|----------|---------------|---------------|-----------------|-------------|
| ZW-CLM001 | 2023-03-15 | 50000.00 | BENEFIT | BANK_TRANSFER | Beneficiary A | ZW-PAY123456 | USD | 1.0000 | Death benefit payment - Harare | 30000.00 | 20000.00 |
| ZW-CLM002 | 2023-03-20 | 15000.00 | SETTLEMENT | CHEQUE | Beneficiary B | ZW-CHQ789012 | USD | 1.0000 | Disability settlement - Bulawayo | 0.00 | 15000.00 |
| ZW-CLM003 | 2023-03-25 | 5000.00 | PARTIAL | ELECTRONIC | General Hospital ZW | ZW-ELE345678 | USD | 1.0000 | Partial medical payment | 3000.00 | 2000.00 |
| ZW-CLM004 | 2023-04-01 | 2500.00 | ADVANCE | BANK_TRANSFER | Emergency Fund Mutare | ZW-ADV901234 | USD | 1.0000 | Emergency advance payment | 0.00 | 2500.00 |
| ZW-CLM005 | 2023-04-05 | 25000.00 | BENEFIT | ELECTRONIC | Beneficiary C | ZW-ELE567890 | USD | 1.0000 | Medical aid claim payment | 15000.00 | 10000.00 |

---

# Configurations

## PAA Configuration

PAA (Premium Allocation Approach) Configuration defines the calculation methodologies and parameters for IFRS 17 PAA implementation. It determines which contracts can use the simplified PAA approach versus full BBA, and controls how Liability for Remaining Coverage (LRC) and Liability for Incurred Claims (LIC) are calculated. The configuration defines methodologies for calculating risk adjustments for non-financial risk and establishes frequency and thresholds for identifying loss-making contracts.

PAA Configuration provides the technical framework for simplified IFRS 17 calculations by establishing measurement model selection criteria, defining liability calculation methodologies, specifying risk adjustment approaches, and configuring onerous contract testing parameters to ensure compliance with IFRS 17 requirements.

### Fields:
- **default_coverage_period_months** (Required): Default coverage period in months for PAA eligibility (positive integer)
- **auto_detect_from_contract_data** (Required): Auto-detect coverage period from contract data (TRUE/FALSE)
- **maximum_paa_period_months** (Required): Maximum coverage period for automatic PAA eligibility (positive integer)
- **lrc_amortization_pattern** (Required): Pattern for amortizing Liability for Remaining Coverage
  - Choices: TIME_PROPORTION, PREMIUM_PATTERN, EXPECTED_CLAIMS, CUSTOM
- **acquisition_cost_treatment** (Required): Treatment of acquisition costs
  - Choices: DEFER_AMORTIZE, IMMEDIATE_EXPENSE
- **onerous_test_frequency** (Required): Frequency of onerous contract testing
  - Choices: MONTHLY, QUARTERLY, SEMI_ANNUAL, ANNUAL
- **onerous_threshold_ratio** (Required): Threshold ratio for onerous contract identification (decimal)
- **lic_calculation_method** (Required): Method for calculating Liability for Incurred Claims
  - Choices: EXPECTED_LOSS_RATIO, INCURRED_CLAIMS
- **risk_adjustment_method** (Required): Method for calculating risk adjustment
  - Choices: PERCENTAGE_OF_CLAIMS, PERCENTAGE_OF_PREMIUM, COST_OF_CAPITAL
- **risk_adjustment_percentage** (Required): Risk adjustment percentage (decimal)
- **risk_adjustment_level** (Required): Confidence level for risk adjustment (decimal)
- **apply_discounting** (Required): Apply discounting to cash flows (TRUE/FALSE)
- **discount_rate_curve** (Required): Discount rate curve to use
  - Choices: TREASURY, CORPORATE, GOVERNMENT, SWAP
- **cost_of_capital_rate** (Required): Cost of capital rate for risk adjustment (decimal)
- **auto_evaluate_paa_eligibility** (Required): Automatically evaluate PAA eligibility (TRUE/FALSE)
- **auto_run_onerous_test** (Required): Automatically run onerous contract tests (TRUE/FALSE)

### Example Excel Format:
| default_coverage_period_months | auto_detect_from_contract_data | maximum_paa_period_months | lrc_amortization_pattern | acquisition_cost_treatment | onerous_test_frequency | onerous_threshold_ratio | lic_calculation_method | risk_adjustment_method | risk_adjustment_percentage | risk_adjustment_level | apply_discounting | discount_rate_curve | cost_of_capital_rate | auto_evaluate_paa_eligibility | auto_run_onerous_test |
|-------------------------------|-------------------------------|--------------------------|-------------------------|---------------------------|----------------------|------------------------|----------------------|----------------------|---------------------------|---------------------|------------------|-------------------|-------------------|------------------------------|---------------------|
| 12 | TRUE | 24 | TIME_PROPORTION | DEFER_AMORTIZE | QUARTERLY | 1.0 | EXPECTED_LOSS_RATIO | PERCENTAGE_OF_CLAIMS | 5.00 | 5.00 | FALSE | TREASURY | 0.06 | TRUE | TRUE |
| 6 | FALSE | 12 | PREMIUM_PATTERN | IMMEDIATE_EXPENSE | MONTHLY | 0.95 | INCURRED_CLAIMS | PERCENTAGE_OF_PREMIUM | 3.50 | 4.00 | TRUE | CORPORATE | 0.08 | FALSE | TRUE |
| 18 | TRUE | 36 | EXPECTED_CLAIMS | DEFER_AMORTIZE | SEMI_ANNUAL | 1.05 | EXPECTED_LOSS_RATIO | PERCENTAGE_OF_CLAIMS | 6.00 | 6.50 | FALSE | TREASURY | 0.05 | TRUE | FALSE |
| 24 | TRUE | 48 | CUSTOM | DEFER_AMORTIZE | ANNUAL | 1.10 | INCURRED_CLAIMS | PERCENTAGE_OF_PREMIUM | 4.50 | 5.50 | TRUE | GOVERNMENT | 0.07 | TRUE | TRUE |

---

## General Import Guidelines

### Date Format
- All dates must be in **YYYY-MM-DD** format
- Example: 2023-12-31

### Boolean Values
- Use **TRUE** or **FALSE** (case-insensitive)
- Alternative: **1** for TRUE, **0** for FALSE

### Numeric Values
- Use decimal notation for monetary amounts
- Example: 1000.50 (not 1,000.50)
- Negative values: -1000.50

### Text Fields
- Remove leading/trailing spaces
- Use consistent capitalization
- Avoid special characters that might cause import issues

### Choice Fields
- Use exact values as specified in the field descriptions
- Values are case-sensitive
- Invalid choice values will cause import errors
- Missing required fields will cause import errors
- Invalid date formats will cause import errors
- Invalid foreign key references will cause import errors

---

## Import Order Recommendation

To avoid foreign key constraint errors, import in this order:

1. **Countries**
2. **Currencies**
3. **Business Units**
4. **Product Lines**
5. **Product Types**
6. **Portfolios**
7. **Cohort Groups**
8. **Measurement Periods**
9. **Exchange Rates**
10. **Chart of Accounts**
11. **Insurance Contracts**
12. **Premium Payments**
13. **Commissions**
14. **Claim Payments**
15. **PAA Configuration**

This ensures that all referenced entities exist before importing dependent records.