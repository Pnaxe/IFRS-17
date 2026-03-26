# Calculation Methods for Export Results

This document explains how **Best Estimate Liability**, **Reinsurance Contract Assets**, and **Risk Adjustments** are calculated in the IFRS 17 system.

---

## 1. Best Estimate Liability

Best Estimate Liability represents the expected present value of future cash flows without risk adjustments. It is calculated differently for **Liability for Incurred Claims (LIC)** and **Liability for Remaining Coverage (LRC)**.

### 1.1 Best Estimate for LIC (Liability for Incurred Claims)

**Location**: `staging/models.py` - `LiabilityForIncurredClaims.calculate_lic()`

**Calculation**:
```python
gross_best_estimate = gross_ocr + gross_ibnr
```

Where:
- **OCR (Outstanding Claims Reserve)**: Closing balance of reported claims that have been incurred but not yet paid
- **IBNR (Incurred But Not Reported)**: Estimated claims that have been incurred but not yet reported to the insurer

**For PAA (Premium Allocation Approach)**:
- **Reported Claims**: Sum of all claim amounts where `claim_date <= valuation_date`
- **IBNR Claims**: Calculated using one of these methods:
  - **Expected Loss Ratio Method**: `IBNR = max(0, (total_premium × expected_loss_ratio) - reported_claims)`
  - **Chain Ladder Method**: `IBNR = reported_claims × (development_factor - 1)`
  - **Default**: `IBNR = reported_claims × 0.10` (10% of reported claims)

**Code Reference**: `valuations/calculation_engine/paa_engine.py` lines 646-687

### 1.2 Best Estimate for LRC (Liability for Remaining Coverage)

**Location**: `staging/models.py` - `LiabilityForRemainingCoverage.calculate_lrc()`

**Calculation**:
```python
gross_best_estimate = gross_upr - gross_dac + gross_loss_component
```

Where:
- **UPR (Unearned Premium Reserve)**: Closing balance of premiums received but not yet earned
- **DAC (Deferred Acquisition Costs)**: Closing balance of acquisition costs deferred to future periods
- **Loss Component**: Only included if contract is onerous (profitability = 'L')

**Loss Component Calculation** (for onerous contracts):
```python
expected_claims = gross_upr × (loss_ratio / 100)
expected_expenses = gross_upr × (expense_ratio / 100)
expected_commission = gross_upr × (commission_ratio / 100)
total_expected_outflows = expected_claims + expected_expenses + expected_commission
loss_component = max(0, total_expected_outflows - gross_upr)
```

**Code Reference**: `staging/models.py` lines 1342-1374

---

## 2. Reinsurance Contract Assets

Reinsurance Contract Assets represent the company's rights under reinsurance contracts, including recoverables from reinsurers and any contractual service margin.

### 2.1 Reinsurance Recoverables (for Claims)

**Location**: `valuations/calculation_engine/paa_engine.py` - `_calculate_reinsurance_recoverables()`

**Calculation**:
```python
reinsurance_recoverables = gross_claims × (reinsurance_share / 100)
```

Where:
- **gross_claims**: Total claims (reported + IBNR) before reinsurance
- **reinsurance_share**: Percentage of claims covered by reinsurance (from contract)

**For Net LIC**:
```python
net_lic = total_lic - reinsurance_recoverables
```

**Code Reference**: `valuations/calculation_engine/paa_engine.py` lines 695-699

### 2.2 Reinsurance Contract Assets (Balance Sheet)

**Location**: `valuations/models.py` - `BalanceSheet` model

**Components**:
1. **Initial Reinsurance Asset**: Premium paid to reinsurer at contract inception
2. **Reinsurance Asset Amortization**: Amount amortized to P&L during the period
3. **Closing Reinsurance Asset**: `initial_reinsurance_asset - reinsurance_asset_amortization`
4. **Expected Recoveries**: Expected recoveries from reinsurer for incurred claims
5. **Credit Risk Adjustments**: Expected credit loss on reinsurance recoverables

**Model**: `ReinsuranceContractHeldResult` (`valuations/models.py` lines 7442-7508)

**Balance Sheet Calculation**:
```python
total_non_current_assets = (
    long_term_investments +
    property_plant_equipment +
    intangible_assets +
    deferred_tax_assets +
    other_non_current_assets +
    insurance_contract_assets_lrc +
    insurance_contract_assets_lic +
    reinsurance_contract_assets  # ← Included here
)
```

**Code Reference**: `valuations/models.py` lines 6292-6302

### 2.3 Reinsurance Calculations from IFRS 4 Balances

**Location**: `staging/models.py` - `LiabilityForIncurredClaims.calculate_lic()`

**Proportional Recovery Method**:
```python
if gross_written_premium > 0:
    ri_ratio = reinsurance_premium_ceded / gross_written_premium
    reinsurance_best_estimate = gross_best_estimate × ri_ratio
    reinsurance_risk_adjustment = gross_risk_adjustment × ri_ratio
    reinsurance_lic_total = reinsurance_best_estimate + reinsurance_risk_adjustment
```

**Code Reference**: `staging/models.py` lines 1148-1157

---

## 3. Risk Adjustments

Risk Adjustments represent compensation for non-financial risk and are calculated using various methods configured in the system.

### 3.1 Risk Adjustment Methods

**Location**: `staging/models.py` - `LiabilityForIncurredClaims._calculate_risk_adjustment()`

The system supports multiple calculation methods:

#### Method 1: Percentage of Claims (`PERCENTAGE_OF_CLAIMS`)
```python
risk_adjustment = base_amount × (percentage / 100)
```
- **Default percentage**: 5%
- **Configuration**: `risk_adjustment_percentage` in `IFRS17CalculationConfig`

#### Method 2: Cost of Capital (`COST_OF_CAPITAL`)
```python
risk_adjustment = base_amount × cost_of_capital_rate
```
- **Default rate**: 6% (0.06)
- **Configuration**: `cost_of_capital_rate` in `IFRS17CalculationConfig`

#### Method 3: Confidence Level (`CONFIDENCE_LEVEL`)
```python
confidence = confidence_level / 100
risk_adjustment = base_amount × (1 - confidence)
```
- **Default confidence**: 75%
- **Configuration**: `risk_adjustment_confidence_level` in `IFRS17CalculationConfig`

#### Method 4: ZICARP (`ZICARP`)
```python
risk_margin_pct = line_of_business.zicarp_risk_margin / 100
risk_adjustment = base_amount × risk_margin_pct
```
- Uses risk margin from Line of Business configuration

#### Method 5: Explicit Amount (`EXPLICIT_AMOUNT`)
- Falls back to percentage method if explicit amount not configured

**Code Reference**: `staging/models.py` lines 1233-1274

### 3.2 Risk Adjustment in PAA Engine

**Location**: `valuations/calculation_engine/paa_engine.py` - `_calculate_risk_adjustment()`

**For LIC**:
```python
risk_adjustment = _calculate_risk_adjustment(reported_claims + ibnr_claims)
total_lic = reported_claims + ibnr_claims + risk_adjustment + lic_interest
```

**Code Reference**: `valuations/calculation_engine/paa_engine.py` lines 621-644

### 3.3 Risk Adjustment Configuration

**Model**: `assumptions/models.py` - `RiskAdjustment`

**Fields**:
- `calculation_method`: COC, PERCENTILE, MARGIN, STOCHASTIC
- `confidence_level`: Decimal (50-99.9)
- `cost_of_capital_rate`: Decimal (default 0.06)

**Code Reference**: `assumptions/models.py` lines 1421-1479

---

## 4. Export Results Integration

### 4.1 Current Export Fields

**Location**: `valuations/views.py` - `export_valuation_results()`

**PAA Results Sheet** includes:
- Reported Claims
- IBNR Claims
- LIC Risk Adjustment
- Total LIC
- Reinsurance Recoverables
- Net LIC

**Code Reference**: `valuations/views.py` lines 1424-1489

### 4.2 Recommended Additional Fields for Export

To include **Best Estimate Liability**, **Reinsurance Contract Assets**, and **Risk Adjustments** in export results, consider adding:

1. **Best Estimate Liability**:
   - `best_estimate_lic` = `reported_claims + ibnr_claims`
   - `best_estimate_lrc` = `initial_lrc` (for PAA)

2. **Reinsurance Contract Assets**:
   - `reinsurance_contract_asset_opening`
   - `reinsurance_contract_asset_closing`
   - `reinsurance_recoverables` (already included)

3. **Risk Adjustments**:
   - `risk_adjustment_lic` (already included as `lic_risk_adjustment`)
   - `risk_adjustment_lrc` (if applicable)
   - `risk_adjustment_method` (calculation method used)

---

## 5. Summary Formulas

### Best Estimate Liability
- **LIC**: `OCR + IBNR`
- **LRC**: `UPR - DAC + Loss Component` (if onerous)

### Reinsurance Contract Assets
- **Recoverables**: `gross_claims × reinsurance_share%`
- **Net Position**: `gross_liability - reinsurance_recoverables`

### Risk Adjustments
- **Percentage Method**: `base_amount × percentage%`
- **Cost of Capital**: `base_amount × cost_of_capital_rate`
- **Confidence Level**: `base_amount × (1 - confidence_level)`

---

## 6. Related Code Files

- **LIC Calculation**: `staging/models.py` lines 1051-1275
- **LRC Calculation**: `staging/models.py` lines 1277-1374
- **PAA Engine**: `valuations/calculation_engine/paa_engine.py`
- **Risk Adjustment**: `staging/models.py` lines 1233-1274
- **Reinsurance Assets**: `valuations/models.py` lines 7442-7508
- **Export Function**: `valuations/views.py` lines 1214-1514
