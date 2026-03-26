from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django_tenants.utils import schema_context

from tenants.models import Tenant
from core.models import Country, Currency
from insurance_contracts.models import ProductType
from assumptions.models import (
    MortalityTable, MortalityRate,
    DiscountCurve, DiscountRate,
    ExchangeRate, ExchangeRateData,
    LapseAssumption, LapseRate,
    ExpenseAssumption, ExpenseRate,
    RiskAdjustment, RiskAdjustmentRate,
    AssumptionSet
)

User = get_user_model()


class Command(BaseCommand):
    help = "Create assumptions for Ruvimbo tenant including mortality tables, discount curves, exchange rates, lapse assumptions, expense assumptions, and risk adjustments."

    def add_arguments(self, parser):
        parser.add_argument("--schema_name", type=str, default="ruvimbo", help="Tenant schema name")
        parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility")

    def handle(self, *args, **options):
        schema_name: str = options["schema_name"]
        random_seed: int = int(options["seed"])

        random.seed(random_seed)

        with transaction.atomic():
            system_user = self._get_or_create_system_user()

            try:
                tenant = Tenant.objects.get(schema_name=schema_name)
            except Tenant.DoesNotExist:
                self.stdout.write(
                    self.style.ERROR(f"Tenant '{schema_name}' not found. Please create the tenant first.")
                )
                return

            with schema_context(tenant.schema_name):
                self.stdout.write(f"Creating assumptions for tenant '{tenant.name}' ({schema_name})...")

                # Get currencies and country
                zimbabwe = Country.objects.filter(code="ZWE").first()
                usd = Currency.objects.filter(code="USD").first()
                zwg = Currency.objects.filter(code="ZWG").first()

                if not zimbabwe or not usd:
                    self.stdout.write(
                        self.style.ERROR("Required currencies or country not found. Please run create_ruvimbo_tenant first.")
                    )
                    return

                # Get product types
                product_types = ProductType.objects.all()
                if not product_types.exists():
                    self.stdout.write(
                        self.style.WARNING("No product types found. Creating assumptions without product type links.")
                    )

                effective_date = date(2025, 1, 1)

                # 1) Create Mortality Tables
                self.stdout.write("Creating mortality tables...")
                mortality_tables = self._create_mortality_tables(zimbabwe, system_user, effective_date)

                # 2) Create Discount Curves
                self.stdout.write("Creating discount curves...")
                discount_curves = self._create_discount_curves(usd, zwg, system_user, effective_date)

                # 3) Create Exchange Rates
                self.stdout.write("Creating exchange rates...")
                exchange_rates = self._create_exchange_rates(usd, zwg, system_user)

                # 4) Create Lapse Assumptions
                self.stdout.write("Creating lapse assumptions...")
                lapse_assumptions = self._create_lapse_assumptions(product_types, system_user, effective_date)

                # 5) Create Expense Assumptions
                self.stdout.write("Creating expense assumptions...")
                expense_assumptions = self._create_expense_assumptions(product_types, system_user, effective_date)

                # 6) Create Risk Adjustments
                self.stdout.write("Creating risk adjustments...")
                risk_adjustments = self._create_risk_adjustments(product_types, system_user, effective_date)

                # 7) Create Assumption Set
                self.stdout.write("Creating assumption set...")
                assumption_set = self._create_assumption_set(
                    mortality_tables=mortality_tables,
                    discount_curves=discount_curves,
                    lapse_assumptions=lapse_assumptions,
                    expense_assumptions=expense_assumptions,
                    risk_adjustments=risk_adjustments,
                    system_user=system_user,
                    effective_date=effective_date
                )

                self.stdout.write(
                    self.style.SUCCESS(
                        f"Successfully created assumptions for Ruvimbo:\n"
                        f"  - Mortality Tables: {len(mortality_tables)}\n"
                        f"  - Discount Curves: {len(discount_curves)}\n"
                        f"  - Exchange Rates: {len(exchange_rates)}\n"
                        f"  - Lapse Assumptions: {len(lapse_assumptions)}\n"
                        f"  - Expense Assumptions: {len(expense_assumptions)}\n"
                        f"  - Risk Adjustments: {len(risk_adjustments)}\n"
                        f"  - Assumption Set: {assumption_set.code}"
                    )
                )

    def _get_or_create_system_user(self):
        system_user, _ = User.objects.get_or_create(
            username="system",
            defaults={
                "email": "system@ruvimbo.local",
                "first_name": "System",
                "last_name": "User",
                "is_active": True,
                "is_staff": False,
                "is_superuser": False,
            },
        )
        return system_user

    def _create_mortality_tables(self, country: Country, system_user, effective_date: date):
        """Create mortality tables with rates."""
        tables = []
        
        # Create multiple mortality tables for different scenarios
        table_configs = [
            {
                "code": "RV_MORT_STANDARD_2025",
                "name": "Ruvimbo Standard Mortality 2025",
                "table_type": "LIFE",
                "gender": "UNISEX",
                "smoking_status": "AGGREGATE",
                "base_year": 2025,
            },
            {
                "code": "RV_MORT_MALE_2025",
                "name": "Ruvimbo Male Mortality 2025",
                "table_type": "LIFE",
                "gender": "MALE",
                "smoking_status": "AGGREGATE",
                "base_year": 2025,
            },
            {
                "code": "RV_MORT_FEMALE_2025",
                "name": "Ruvimbo Female Mortality 2025",
                "table_type": "LIFE",
                "gender": "FEMALE",
                "smoking_status": "AGGREGATE",
                "base_year": 2025,
            },
        ]

        for config in table_configs:
            table, created = MortalityTable.objects.get_or_create(
                code=config["code"],
                defaults={
                    "name": config["name"],
                    "description": f"Standard mortality table for Ruvimbo Funeral Assurance - {config['gender']}",
                    "table_type": config["table_type"],
                    "gender": config["gender"],
                    "smoking_status": config["smoking_status"],
                    "effective_date": effective_date,
                    "country": country,
                    "source_organization": "Ruvimbo Actuarial Department",
                    "publication_year": 2025,
                    "minimum_age": 18,
                    "maximum_age": 100,
                    "base_year": config["base_year"],
                    "improvement_scale": "Scale AA",
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            tables.append(table)

            # Create mortality rates by age
            if created:
                self._create_mortality_rates(table, config["gender"], system_user)

        return tables

    def _create_mortality_rates(self, table: MortalityTable, gender: str, system_user):
        """Create mortality rates for ages 18-100."""
        # Base mortality rates (per 1000 lives)
        # Higher rates for males, lower for females
        base_qx = {
            "MALE": {
                18: 0.5, 25: 0.6, 30: 0.7, 35: 0.9, 40: 1.2,
                45: 1.8, 50: 2.8, 55: 4.5, 60: 7.5, 65: 12.0,
                70: 20.0, 75: 35.0, 80: 60.0, 85: 100.0, 90: 150.0, 95: 220.0, 100: 300.0
            },
            "FEMALE": {
                18: 0.3, 25: 0.4, 30: 0.5, 35: 0.6, 40: 0.8,
                45: 1.1, 50: 1.6, 55: 2.5, 60: 4.0, 65: 7.0,
                70: 12.0, 75: 22.0, 80: 40.0, 85: 70.0, 90: 110.0, 95: 160.0, 100: 220.0
            },
            "UNISEX": {
                18: 0.4, 25: 0.5, 30: 0.6, 35: 0.75, 40: 1.0,
                45: 1.45, 50: 2.2, 55: 3.5, 60: 5.75, 65: 9.5,
                70: 16.0, 75: 28.5, 80: 50.0, 85: 85.0, 90: 130.0, 95: 190.0, 100: 260.0
            }
        }

        rates_dict = base_qx.get(gender, base_qx["UNISEX"])

        for age in range(18, 101):
            # Interpolate between key ages
            qx_value = self._interpolate_mortality_rate(age, rates_dict)
            # Convert from per 1000 to decimal
            mortality_rate = Decimal(str(qx_value / 1000.0)).quantize(Decimal("0.0000000001"))
            
            # Improvement rate (decreasing mortality over time)
            improvement_rate = Decimal(str(random.uniform(0.01, 0.02))).quantize(Decimal("0.000001"))

            MortalityRate.objects.get_or_create(
                mortality_table=table,
                age=age,
                defaults={
                    "mortality_rate": mortality_rate,
                    "improvement_rate": improvement_rate,
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )

    def _interpolate_mortality_rate(self, age: int, rates_dict: dict) -> float:
        """Interpolate mortality rate for given age."""
        if age in rates_dict:
            return rates_dict[age]
        
        # Find surrounding ages
        ages = sorted(rates_dict.keys())
        if age < ages[0]:
            return rates_dict[ages[0]]
        if age > ages[-1]:
            return rates_dict[ages[-1]]
        
        # Linear interpolation
        for i in range(len(ages) - 1):
            if ages[i] <= age < ages[i + 1]:
                age1, qx1 = ages[i], rates_dict[ages[i]]
                age2, qx2 = ages[i + 1], rates_dict[ages[i + 1]]
                # Use exponential interpolation for mortality rates
                log_qx1 = qx1 if qx1 > 0 else 0.1
                log_qx2 = qx2 if qx2 > 0 else 0.1
                factor = (age - age1) / (age2 - age1)
                return qx1 * ((qx2 / qx1) ** factor)
        
        return rates_dict[ages[-1]]

    def _create_discount_curves(self, usd: Currency, zwg: Currency, system_user, effective_date: date):
        """Create discount curves for USD and ZWG."""
        curves = []
        
        curve_configs = [
            {
                "code": "RV_USD_RF_2025",
                "name": "Ruvimbo USD Risk-Free Curve 2025",
                "currency": usd,
                "base_rate": Decimal("0.04"),
                "long_rate": Decimal("0.055"),
            },
            {
                "code": "RV_ZWG_RF_2025",
                "name": "Ruvimbo ZWG Risk-Free Curve 2025",
                "currency": zwg,
                "base_rate": Decimal("0.20"),
                "long_rate": Decimal("0.35"),
            },
        ]

        for config in curve_configs:
            curve, created = DiscountCurve.objects.get_or_create(
                code=config["code"],
                defaults={
                    "name": config["name"],
                    "description": f"Risk-free discount curve for {config['currency'].code}",
                    "curve_date": effective_date,
                    "currency": config["currency"],
                    "curve_type": "RISK_FREE",
                    "interpolation_method": "LINEAR",
                    "extrapolation_method": "FLAT",
                    "data_source": "Ruvimbo Treasury",
                    "validation_status": "APPROVED",
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            curves.append(curve)

            if created:
                # Create discount rates for 1-30 years
                for year in range(1, 31):
                    t = Decimal(str((year - 1) / (30 - 1)))  # 0..1
                    spot_rate = (config["base_rate"] + (config["long_rate"] - config["base_rate"]) * t).quantize(
                        Decimal("0.000001")
                    )
                    discount_factor = (Decimal("1") / ((Decimal("1") + spot_rate) ** Decimal(str(year)))).quantize(
                        Decimal("0.000000000001")
                    )

                    DiscountRate.objects.get_or_create(
                        discount_curve=curve,
                        maturity_years=Decimal(str(year)),
                        defaults={
                            "spot_rate": spot_rate,
                            "forward_rate": None,
                            "discount_factor": discount_factor,
                            "created_by": system_user,
                            "updated_by": system_user,
                        },
                    )

        return curves

    def _create_exchange_rates(self, usd: Currency, zwg: Currency, system_user):
        """Create exchange rates between USD and ZWG."""
        exchange_rates = []
        
        # USD/ZWG exchange rate
        usd_zwg_rate, created = ExchangeRate.objects.get_or_create(
            base_currency=usd,
            quote_currency=zwg,
            rate_type="SPOT",
            defaults={
                "code": "RV_USD_ZWG_SPOT",
                "name": "USD/ZWG Spot Rate",
                "description": "Spot exchange rate for USD to ZWG",
                "data_source": "Ruvimbo Treasury",
                "data_provider": "Central Bank of Zimbabwe",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        exchange_rates.append(usd_zwg_rate)

        if created:
            # Create exchange rate data for 2025 (daily rates)
            # Base rate: 1 USD = 30 ZWG (example rate)
            base_rate = Decimal("30.0000")
            start_date = date(2025, 1, 1)
            end_date = date(2025, 12, 31)
            current_date = start_date

            while current_date <= end_date:
                # Add some realistic variation (±2%)
                variation = Decimal(str(random.uniform(-0.02, 0.02)))
                rate = (base_rate * (Decimal("1") + variation)).quantize(Decimal("0.0001"))
                
                ExchangeRateData.objects.get_or_create(
                    exchange_rate=usd_zwg_rate,
                    observation_date=current_date,
                    defaults={
                        "rate": rate,
                        "bid_rate": rate * Decimal("0.9995"),  # Slightly lower bid
                        "ask_rate": rate * Decimal("1.0005"),  # Slightly higher ask
                        "daily_change": variation,
                        "created_by": system_user,
                        "updated_by": system_user,
                    },
                )
                current_date += timedelta(days=1)

        # ZWG/USD exchange rate (inverse)
        zwg_usd_rate, created = ExchangeRate.objects.get_or_create(
            base_currency=zwg,
            quote_currency=usd,
            rate_type="SPOT",
            defaults={
                "code": "RV_ZWG_USD_SPOT",
                "name": "ZWG/USD Spot Rate",
                "description": "Spot exchange rate for ZWG to USD",
                "data_source": "Ruvimbo Treasury",
                "data_provider": "Central Bank of Zimbabwe",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        exchange_rates.append(zwg_usd_rate)

        if created:
            # Create inverse exchange rate data
            start_date = date(2025, 1, 1)
            end_date = date(2025, 12, 31)
            current_date = start_date

            while current_date <= end_date:
                # Get corresponding USD/ZWG rate and invert
                usd_zwg_data = ExchangeRateData.objects.filter(
                    exchange_rate=usd_zwg_rate,
                    observation_date=current_date
                ).first()
                
                if usd_zwg_data:
                    inverse_rate = (Decimal("1") / usd_zwg_data.rate).quantize(Decimal("0.00000001"))
                    ExchangeRateData.objects.get_or_create(
                        exchange_rate=zwg_usd_rate,
                        observation_date=current_date,
                        defaults={
                            "rate": inverse_rate,
                            "bid_rate": inverse_rate * Decimal("0.9995"),
                            "ask_rate": inverse_rate * Decimal("1.0005"),
                            "created_by": system_user,
                            "updated_by": system_user,
                        },
                    )
                current_date += timedelta(days=1)

        return exchange_rates

    def _create_lapse_assumptions(self, product_types, system_user, effective_date: date):
        """Create lapse assumptions for product types."""
        lapse_assumptions = []
        
        if not product_types.exists():
            self.stdout.write(
                self.style.WARNING("No product types found. Skipping lapse assumptions (product_type is required).")
            )
        else:
            # Create lapse assumptions for each product type
            for idx, product_type in enumerate(product_types[:5], 1):  # Limit to first 5 product types
                # Shorten code to fit max_length=30
                pt_code_short = product_type.code[:10] if len(product_type.code) > 10 else product_type.code
                code = f"RV_LAPSE_{pt_code_short}_{idx}"
                if len(code) > 30:
                    code = f"RV_LAPSE_{idx:02d}_{pt_code_short[:8]}"
                
                lapse_assumption, created = LapseAssumption.objects.get_or_create(
                    code=code,
                    defaults={
                        "name": f"Ruvimbo Lapse - {product_type.name[:50]}",
                        "description": f"Lapse assumption for {product_type.name}",
                        "product_type": product_type,
                        "effective_date": effective_date,
                        "lapse_type": "VOLUNTARY",
                        "base_economic_scenario": "BASE",
                        "interest_rate_sensitivity": Decimal(str(random.uniform(0.03, 0.08))),
                        "created_by": system_user,
                        "updated_by": system_user,
                    },
                )
                if created:
                    self._create_lapse_rates(lapse_assumption, system_user)
                lapse_assumptions.append(lapse_assumption)

        return lapse_assumptions

    def _create_lapse_rates(self, lapse_assumption: LapseAssumption, system_user):
        """Create lapse rates by duration (years 1-30)."""
        # Typical lapse pattern: high in early years, decreasing over time
        base_lapse_rate = Decimal("0.15")  # 15% in year 1
        
        for duration in range(1, 31):
            # Exponential decay: lapse rate decreases over time
            lapse_rate = base_lapse_rate * (Decimal("0.85") ** Decimal(str(duration - 1)))
            # Add some randomness
            lapse_rate = lapse_rate * Decimal(str(random.uniform(0.9, 1.1)))
            lapse_rate = min(lapse_rate, Decimal("1.0"))  # Cap at 100%
            lapse_rate = lapse_rate.quantize(Decimal("0.000001"))

            LapseRate.objects.get_or_create(
                lapse_assumption=lapse_assumption,
                duration=duration,
                defaults={
                    "lapse_rate": lapse_rate,
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )

    def _create_expense_assumptions(self, product_types, system_user, effective_date: date):
        """Create expense assumptions for product types."""
        expense_assumptions = []
        
        expense_types = [
            ("ACQUISITION", "PERCENT_PREMIUM", Decimal("0.12")),  # 12% of premium
            ("MAINTENANCE", "PER_POLICY", Decimal("50.00")),  # $50 per policy
            ("CLAIM", "PERCENT_PREMIUM", Decimal("0.02")),  # 2% of premium
            ("INVESTMENT", "PERCENT_RESERVE", Decimal("0.005")),  # 0.5% of reserve
        ]

        if not product_types.exists():
            self.stdout.write(
                self.style.WARNING("No product types found. Skipping expense assumptions (product_type is required).")
            )
        else:
            # Create expense assumptions for each product type
            for idx, product_type in enumerate(product_types[:5], 1):  # Limit to first 5
                for expense_type, calc_basis, base_rate in expense_types:
                    # Shorten code to fit max_length=30
                    pt_code_short = product_type.code[:8] if len(product_type.code) > 8 else product_type.code
                    exp_type_short = expense_type[:4]  # ACQU -> ACQU, MAINT -> MAINT
                    code = f"RV_EXP_{exp_type_short}_{pt_code_short}_{idx}"
                    if len(code) > 30:
                        code = f"RV_EXP_{exp_type_short[:3]}_{idx:02d}_{pt_code_short[:6]}"
                    
                    expense_assumption, created = ExpenseAssumption.objects.get_or_create(
                        code=code,
                        defaults={
                            "name": f"Ruvimbo {expense_type[:15]} - {product_type.name[:30]}",
                            "description": f"{expense_type} expense assumption for {product_type.name}",
                            "product_type": product_type,
                            "expense_type": expense_type,
                            "calculation_basis": calc_basis,
                            "inflation_rate": Decimal("0.05"),
                            "escalation_rate": Decimal("0.03"),
                            "effective_date": effective_date,
                            "created_by": system_user,
                            "updated_by": system_user,
                        },
                    )
                    if created:
                        self._create_expense_rates(expense_assumption, base_rate, calc_basis, system_user)
                    expense_assumptions.append(expense_assumption)

        return expense_assumptions

    def _create_expense_rates(self, expense_assumption: ExpenseAssumption, base_rate: Decimal, calc_basis: str, system_user):
        """Create expense rates by year (years 1-30)."""
        for year in range(1, 31):
            # Apply inflation escalation
            escalation_factor = (Decimal("1") + expense_assumption.escalation_rate) ** Decimal(str(year - 1))
            expense_rate = base_rate * escalation_factor
            
            if calc_basis == "PER_POLICY":
                expense_rate = expense_rate.quantize(Decimal("0.01"))
            else:
                expense_rate = expense_rate.quantize(Decimal("0.0001"))

            ExpenseRate.objects.get_or_create(
                expense_assumption=expense_assumption,
                year=year,
                defaults={
                    "expense_rate": expense_rate,
                    "base_amount": base_rate if calc_basis == "PER_POLICY" else None,
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )

    def _create_risk_adjustments(self, product_types, system_user, effective_date: date):
        """Create risk adjustments for product types."""
        risk_adjustments = []
        
        risk_types = [
            ("MORTALITY", Decimal("0.05")),  # 5% risk adjustment
            ("LAPSE", Decimal("0.03")),  # 3% risk adjustment
            ("EXPENSE", Decimal("0.02")),  # 2% risk adjustment
        ]

        if not product_types.exists():
            self.stdout.write(
                self.style.WARNING("No product types found. Skipping risk adjustments (product_type is required).")
            )
        else:
            # Create risk adjustments for each product type
            for idx, product_type in enumerate(product_types[:5], 1):  # Limit to first 5
                for risk_type, base_rate in risk_types:
                    # Shorten code to fit max_length=30
                    pt_code_short = product_type.code[:8] if len(product_type.code) > 8 else product_type.code
                    risk_type_short = risk_type[:4]  # MORTALITY -> MORT, LAPSE -> LAPS
                    code = f"RV_RA_{risk_type_short}_{pt_code_short}_{idx}"
                    if len(code) > 30:
                        code = f"RV_RA_{risk_type_short[:3]}_{idx:02d}_{pt_code_short[:6]}"
                    
                    risk_adjustment, created = RiskAdjustment.objects.get_or_create(
                        code=code,
                        defaults={
                            "name": f"Ruvimbo {risk_type[:15]} RA - {product_type.name[:30]}",
                            "description": f"{risk_type} risk adjustment for {product_type.name}",
                            "product_type": product_type,
                            "risk_type": risk_type,
                            "calculation_method": "COC",
                            "confidence_level": Decimal("75.00"),
                            "cost_of_capital_rate": Decimal("0.06"),
                            "effective_date": effective_date,
                            "created_by": system_user,
                            "updated_by": system_user,
                        },
                    )
                    if created:
                        self._create_risk_adjustment_rates(risk_adjustment, base_rate, system_user)
                    risk_adjustments.append(risk_adjustment)

        return risk_adjustments

    def _create_risk_adjustment_rates(self, risk_adjustment: RiskAdjustment, base_rate: Decimal, system_user):
        """Create risk adjustment rates by duration (years 1-30)."""
        for duration in range(1, 31):
            # Risk adjustment typically decreases slightly over time
            adjustment_rate = base_rate * (Decimal("0.98") ** Decimal(str(duration - 1)))
            adjustment_rate = adjustment_rate.quantize(Decimal("0.000001"))
            
            # Diversification factor (typically 0.7-0.9)
            diversification_factor = Decimal(str(random.uniform(0.7, 0.9))).quantize(Decimal("0.0001"))

            RiskAdjustmentRate.objects.get_or_create(
                risk_adjustment=risk_adjustment,
                duration=duration,
                defaults={
                    "adjustment_rate": adjustment_rate,
                    "diversification_factor": diversification_factor,
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )

    def _create_assumption_set(
        self,
        mortality_tables: list,
        discount_curves: list,
        lapse_assumptions: list,
        expense_assumptions: list,
        risk_adjustments: list,
        system_user,
        effective_date: date,
    ) -> AssumptionSet:
        """Create an assumption set linking all assumptions."""
        assumption_set, created = AssumptionSet.objects.get_or_create(
            code="RV_ASSUMPTION_SET_2025",
            defaults={
                "name": "Ruvimbo Assumption Set 2025",
                "description": "Comprehensive assumption set for Ruvimbo Funeral Assurance 2025",
                "effective_date": effective_date,
                "assumption_date": effective_date,
                "status": "APPROVED",
                "set_type": "BEST_ESTIMATE",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )

        if created:
            # Link all assumptions to the set
            if mortality_tables:
                assumption_set.mortality_tables.set(mortality_tables)
            if discount_curves:
                assumption_set.discount_curves.set(discount_curves)
            if lapse_assumptions:
                assumption_set.lapse_assumptions.set(lapse_assumptions)
            if expense_assumptions:
                assumption_set.expense_assumptions.set(expense_assumptions)
            if risk_adjustments:
                assumption_set.risk_adjustments.set(risk_adjustments)

        return assumption_set
