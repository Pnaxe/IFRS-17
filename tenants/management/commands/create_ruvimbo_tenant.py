from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django_tenants.utils import schema_context

from tenants.models import Tenant, Domain
from core.models import Country, Currency, BusinessUnit, PAAConfiguration
from insurance_contracts.models import (
    ProductLine, Portfolio, ProductType, CohortGroup, InsuranceContract,
    Claim, ClaimPayment, Commission
)
from assumptions.models import AssumptionSet, DiscountCurve, DiscountRate
from valuations.models import (
    ChartOfAccounts, MeasurementPeriod, ValuationRun, JournalEntry, GeneralLedger,
    PAAValuationResult, CohortGroupValuationResult
)
from reports.services import IFRS17TransitionService

User = get_user_model()


@dataclass(frozen=True)
class ProductSeed:
    code: str
    name: str
    line_code: str
    portfolio_code: str
    currency_code: str
    expected_loss_ratio: Decimal
    expense_ratio: Decimal
    risk_adjustment_rate: Decimal


class Command(BaseCommand):
    help = "Create Ruvimbo Funeral Assurance tenant with 10,000 contracts, claims, commissions, Q4 2025 valuation run, and balanced chart of accounts."

    def add_arguments(self, parser):
        parser.add_argument("--schema_name", type=str, default="ruvimbo", help="Tenant schema name")
        parser.add_argument("--name", type=str, default="Ruvimbo Funeral Assurance", help="Tenant display name")
        parser.add_argument("--domain", type=str, default="ruvimbo.localhost", help="Tenant domain")
        parser.add_argument("--contracts", type=int, default=100, help="Number of contracts to create")
        parser.add_argument("--claims", type=int, default=72, help="Number of claims to create")
        parser.add_argument("--commissions", type=int, default=100, help="Number of commissions to create")
        parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility")
        parser.add_argument("--skip-contracts", action="store_true", help="Skip contract data creation and go straight to chart of accounts")

    def handle(self, *args, **options):
        schema_name: str = options["schema_name"]
        tenant_name: str = options["name"]
        domain_name: str = options["domain"]
        contracts_total: int = int(options["contracts"])
        claims_total: int = int(options["claims"])
        commissions_total: int = int(options["commissions"])
        random_seed: int = int(options["seed"])
        skip_contracts: bool = options.get("skip_contracts", False)

        random.seed(random_seed)

        with transaction.atomic():
            system_user = self._get_or_create_system_user()

            # Define dates
            curve_date = date(2024, 12, 31)
            opening_balance_date = date(2024, 12, 31)  # Balances before Jan 1, 2025
            opening_date = date(2025, 1, 1)  # Transition date
            q4_end_date = date(2025, 12, 31)

            # Create tenant with transition date set to opening_date (Jan 1, 2025)
            tenant = self._get_or_create_tenant(
                schema_name=schema_name,
                name=tenant_name,
                domain=domain_name,
                transition_date=opening_date  # Set transition date to Jan 1, 2025
            )

            with schema_context(tenant.schema_name):
                # 1) Country (Zimbabwe) + 2) currencies (USD, ZWG)
                zimbabwe = self._get_or_create_zimbabwe(system_user)
                usd = self._get_or_create_currency(code="USD", name="US Dollar", symbol="$", system_user=system_user)
                zwg = self._get_or_create_currency(code="ZWG", name="Zimbabwe Gold", symbol="ZWG", system_user=system_user)

                # 3) Business unit
                bu_usd = self._get_or_create_business_unit(
                    code="RV_FUN_USD",
                    name="Ruvimbo Funeral Assurance (USD)",
                    legal_name="Ruvimbo Funeral Assurance (Private) Limited",
                    country=zimbabwe,
                    functional_currency=usd,
                    presentation_currency=usd,
                    jurisdiction="Zimbabwe (USD reporting)",
                    license_number="ZIM-INS-RV-FUN-2025",
                    system_user=system_user,
                )

                if not skip_contracts:
                    # 4) Discount curves for USD + assumption set
                    usd_curve = self._create_discount_curve_with_rates(
                        code="RV_USD_RF_2024_12_31",
                        name="Ruvimbo USD Risk-Free Curve (2024-12-31)",
                        currency=usd,
                        curve_date=curve_date,
                        system_user=system_user,
                        base_rate=Decimal("0.04"),
                        long_rate=Decimal("0.055"),
                    )

                    assumption_set = self._get_or_create_assumption_set(system_user, curve_date, [usd_curve])

                    # 5) PAA configuration
                    self._get_or_create_paa_configuration(system_user)

                    # 6) Product lines (4 classes), portfolios, product types
                    self.stdout.write("Creating product structure (4 product classes)...")
                    product_lines = self._create_product_lines(bu_usd, system_user)
                    portfolios = self._create_portfolios(bu_usd, usd, system_user)
                    product_types = self._create_product_types(product_lines, portfolios, system_user)

                    # 7) Cohort groups
                    self._create_cohort_groups(portfolios, system_user)

                    # 8) 10,000 contracts evenly distributed across product types
                    self.stdout.write(f"Creating {contracts_total} contracts...")
                    contracts = self._create_contracts_evenly(
                        total_contracts=contracts_total,
                        product_types=product_types,
                        system_user=system_user,
                    )

                    # 9) 10,000 claims
                    self.stdout.write(f"Creating {claims_total} claims...")
                    claims = self._create_claims_for_contracts(contracts, claims_total, system_user)
                    claim_payments = self._create_claim_payments_for_claims(claims, system_user)

                    # 10) 10,000 commissions
                    self.stdout.write(f"Creating {commissions_total} commissions...")
                    commissions = self._create_commissions_for_contracts(contracts, commissions_total, system_user)

                    # 11) Q4 2025 measurement period
                    mp_q4 = self._get_or_create_measurement_period_q4_2025(
                        functional_currency=usd, presentation_currency=usd, system_user=system_user
                    )

                    # 12) Q4 2025 valuation run
                    self.stdout.write("Creating Q4 2025 valuation run...")
                    valuation_run = self._create_q4_valuation_run(
                        business_unit=bu_usd,
                        measurement_period=mp_q4,
                        assumption_set=assumption_set,
                        system_user=system_user,
                    )

                    # 13) Create realistic PAA valuation results
                    self.stdout.write("Creating realistic PAA valuation results...")
                    self._create_paa_valuation_results(
                        valuation_run=valuation_run,
                        contracts=contracts,
                        product_types=product_types,
                        system_user=system_user,
                    )
                else:
                    self.stdout.write(self.style.WARNING("Skipping contract data creation (curves, products, contracts, claims, commissions, valuation runs)..."))
                    contracts = []
                    claims = []
                    claim_payments = []
                    commissions = []
                    valuation_run = None

                # 14) Chart of accounts with opening balances as of Dec 31, 2024 (before Jan 1, 2025)
                self.stdout.write("Creating chart of accounts with opening balances as of Dec 31, 2024 (before Jan 1, 2025)...")
                self._seed_opening_balances(system_user, bu_usd, usd, opening_balance_date)

                # 15) Transition IFRS4 -> IFRS17 on 2025-01-01
                self.stdout.write("Running IFRS4 to IFRS17 transition...")
                try:
                    transition_result = IFRS17TransitionService.transition_to_ifrs17_paa(
                        transition_date=opening_date,
                        created_by=system_user,
                        currency=usd,  # Pass USD currency explicitly
                    )
                    if transition_result.get('success'):
                        self.stdout.write(
                            self.style.SUCCESS(
                                f"Transition completed. Created {len(transition_result.get('created_accounts', []))} IFRS17 accounts."
                            )
                        )
                    else:
                        # Transition failed, create IFRS17 accounts manually
                        self.stdout.write(
                            self.style.WARNING(f"Transition service failed: {transition_result.get('error', 'Unknown error')}. Creating IFRS17 accounts manually...")
                        )
                        self._create_ifrs17_accounts_manually(system_user, bu_usd, usd)
                except Exception as e:
                    # Transition failed, create IFRS17 accounts manually
                    self.stdout.write(
                        self.style.WARNING(f"Transition failed: {str(e)}. Creating IFRS17 accounts manually...")
                    )
                    self._create_ifrs17_accounts_manually(system_user, bu_usd, usd)

                # 16) Generate journal entries from valuation run at end of 2025 (if valuation run exists)
                if valuation_run:
                    self.stdout.write("Generating journal entries from Q4 2025 valuation run...")
                    self._generate_journal_entries_from_valuation_run(
                        valuation_run=valuation_run,
                        entry_date=q4_end_date,
                        system_user=system_user,
                    )

                # 17) Ensure balance sheet balances at end of 2025
                self.stdout.write("Balancing balance sheet at end of 2025...")
                self._balance_opening_balances(system_user, bu_usd, usd, q4_end_date)
                self._verify_balance_sheet_balances(system_user, usd, q4_end_date)

                # Final summary
                if skip_contracts:
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Created tenant '{tenant_name}' ({schema_name}) with chart of accounts and IFRS17 transition."
                        )
                    )
                else:
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Created tenant '{tenant_name}' ({schema_name}). "
                            f"Contracts: {len(contracts)}. Claims: {len(claims)}. "
                            f"Claim Payments: {len(claim_payments)}. Commissions: {len(commissions)}. "
                            f"Valuation run: {valuation_run.run_name if valuation_run else 'N/A'}."
                        )
                    )

    # ----------------------------
    # Helper methods (similar to existing command but adapted)
    # ----------------------------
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

    def _get_or_create_tenant(self, schema_name: str, name: str, domain: str, transition_date: date = None) -> Tenant:
        tenant, created = Tenant.objects.get_or_create(
            schema_name=schema_name,
            defaults={
                "name": name,
                "description": "Ruvimbo Funeral Assurance seeded for IFRS 17 PAA with 10,000 contracts.",
                "ifrs17_transition_date": transition_date,
            },
        )
        # Update transition_date if tenant already exists and transition_date is not set
        if not created and transition_date and not tenant.ifrs17_transition_date:
            tenant.ifrs17_transition_date = transition_date
            tenant.save()
        elif created and transition_date:
            # Ensure transition_date is set even if it wasn't in defaults
            tenant.ifrs17_transition_date = transition_date
            tenant.save()
        if created:
            Domain.objects.create(domain=domain, tenant=tenant, is_primary=True)
        else:
            Domain.objects.get_or_create(domain=domain, tenant=tenant, defaults={"is_primary": True})
        return tenant

    def _get_or_create_zimbabwe(self, system_user):
        country, _ = Country.objects.get_or_create(
            code="ZWE",
            defaults={
                "name": "Zimbabwe",
                "alpha_2_code": "ZW",
                "numeric_code": "716",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return country

    def _get_or_create_currency(self, code: str, name: str, symbol: str, system_user):
        currency, _ = Currency.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "symbol": symbol,
                "decimal_places": 2,
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return currency

    def _get_or_create_business_unit(
        self,
        code: str,
        name: str,
        legal_name: str,
        country: Country,
        functional_currency: Currency,
        presentation_currency: Currency,
        jurisdiction: str,
        license_number: str,
        system_user,
    ):
        bu, _ = BusinessUnit.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "legal_name": legal_name,
                "country": country,
                "functional_currency": functional_currency,
                "presentation_currency": presentation_currency,
                "regulatory_jurisdiction": jurisdiction,
                "license_number": license_number,
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return bu

    def _create_discount_curve_with_rates(
        self,
        code: str,
        name: str,
        currency: Currency,
        curve_date: date,
        system_user,
        base_rate: Decimal,
        long_rate: Decimal,
    ) -> DiscountCurve:
        curve, _ = DiscountCurve.objects.get_or_create(
            code=code,
            defaults={
                "name": name,
                "description": "Seeded curve for Ruvimbo valuation discounting.",
                "curve_date": curve_date,
                "currency": currency,
                "curve_type": "RISK_FREE",
                "interpolation_method": "LINEAR",
                "extrapolation_method": "FLAT",
                "data_source": "Seeded",
                "validation_status": "RISK_FREE",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )

        # Create 1..30Y term structure
        for y in range(1, 31):
            t = Decimal(str((y - 1) / (30 - 1)))
            spot = (base_rate + (long_rate - base_rate) * t).quantize(Decimal("0.000001"))
            DiscountRate.objects.get_or_create(
                discount_curve=curve,
                maturity_years=Decimal(str(y)),
                defaults={
                    "spot_rate": spot,
                    "forward_rate": None,
                    "discount_factor": (Decimal("1") / ((Decimal("1") + spot) ** Decimal(str(y)))).quantize(
                        Decimal("0.000000000001")
                    ),
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )

        return curve

    def _get_or_create_assumption_set(self, system_user, effective_date: date, discount_curves: list[DiscountCurve]):
        aset, _ = AssumptionSet.objects.get_or_create(
            code="RV_FUN_PAA_2024_BASE",
            defaults={
                "name": "Ruvimbo Funeral PAA Base Assumptions (2024-12-31)",
                "description": "Base assumption set seeded for Ruvimbo funeral PAA tenant.",
                "effective_date": effective_date,
                "assumption_date": effective_date,
                "status": "APPROVED",
                "set_type": "BEST_ESTIMATE",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        if discount_curves:
            aset.discount_curves.set(discount_curves)
        return aset

    def _get_or_create_paa_configuration(self, system_user):
        paa_config, created = PAAConfiguration.objects.get_or_create(
            defaults={
                "default_coverage_period_months": 12,
                "auto_detect_from_contract_data": True,
                "maximum_paa_period_months": 24,
                "materiality_threshold": Decimal("1000000.00"),
                "lrc_amortization_pattern": "TIME_PROPORTION",
                "acquisition_cost_treatment": "DEFER_AMORTIZE",
                "onerous_test_frequency": "QUARTERLY",
                "onerous_threshold_ratio": Decimal("1.0"),
                "lic_calculation_method": "EXPECTED_LOSS_RATIO",
                "risk_adjustment_method": "PERCENTAGE_OF_CLAIMS",
                "risk_adjustment_percentage": Decimal("5.00"),
                "risk_adjustment_level": Decimal("5.00"),
                "apply_discounting": True,
                "discount_rate_curve": "TREASURY",
                "auto_evaluate_paa_eligibility": True,
                "auto_run_onerous_test": True,
                "created_by": system_user,
                "updated_by": system_user,
            }
        )
        if hasattr(paa_config, "is_active"):
            if not paa_config.is_active:
                paa_config.is_active = True
                paa_config.updated_by = system_user
                paa_config.save()
        return paa_config

    def _create_product_lines(self, business_unit: BusinessUnit, system_user):
        # 4 product classes for funeral company
        seeds = [
            ("FUNERAL", "Funeral Cover", "Short-term funeral policies (PAA)."),
            ("ACCIDENT", "Personal Accident", "Accident top-up benefits (PAA)."),
            ("CREDIT", "Credit Life", "Credit life and loan protection (PAA)."),
            ("HEALTH", "Health Insurance", "Health and medical cover (PAA)."),
        ]
        lines: dict[str, ProductLine] = {}
        for code, name, desc in seeds:
            pl, _ = ProductLine.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "description": desc,
                    "business_unit": business_unit,
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            lines[code] = pl
        return lines

    def _create_portfolios(self, business_unit: BusinessUnit, usd: Currency, system_user):
        seeds = [
            ("RV_FUN_RETAIL_USD", "Ruvimbo Retail Funeral (USD)", usd, "Retail funeral risks (USD)."),
            ("RV_FUN_GROUP_USD", "Ruvimbo Group Funeral (USD)", usd, "Group funeral risks (USD)."),
            ("RV_ACC_RETAIL_USD", "Ruvimbo Retail Accident (USD)", usd, "Retail accident risks (USD)."),
            ("RV_CREDIT_USD", "Ruvimbo Credit Life (USD)", usd, "Credit life risks (USD)."),
        ]
        portfolios: dict[str, Portfolio] = {}
        for code, name, ccy, risk_profile in seeds:
            p, _ = Portfolio.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "description": "Portfolio of similar risks managed together (IFRS 17.14).",
                    "business_unit": business_unit,
                    "currency": ccy,
                    "risk_profile": risk_profile,
                    "portfolio_type": "INSURANCE",
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            portfolios[code] = p
        return portfolios

    def _create_product_types(
        self,
        product_lines: dict[str, ProductLine],
        portfolios: dict[str, Portfolio],
        system_user,
    ) -> list[ProductType]:
        # Create product types across 4 product classes
        seeds: list[ProductSeed] = [
            # Funeral products
            ProductSeed("RV_FUN_RET_STD", "Ruvimbo Retail Funeral Standard", "FUNERAL", "RV_FUN_RETAIL_USD", "USD", Decimal("0.45"), Decimal("0.10"), Decimal("0.05")),
            ProductSeed("RV_FUN_RET_FAM", "Ruvimbo Retail Funeral Family", "FUNERAL", "RV_FUN_RETAIL_USD", "USD", Decimal("0.50"), Decimal("0.11"), Decimal("0.05")),
            ProductSeed("RV_FUN_RET_PREM", "Ruvimbo Retail Funeral Premium", "FUNERAL", "RV_FUN_RETAIL_USD", "USD", Decimal("0.55"), Decimal("0.12"), Decimal("0.06")),
            ProductSeed("RV_FUN_GRP_BASIC", "Ruvimbo Group Funeral Basic", "FUNERAL", "RV_FUN_GROUP_USD", "USD", Decimal("0.60"), Decimal("0.10"), Decimal("0.07")),
            # Accident products
            ProductSeed("RV_ACC_RET_STD", "Ruvimbo Retail Accident Standard", "ACCIDENT", "RV_ACC_RETAIL_USD", "USD", Decimal("0.55"), Decimal("0.08"), Decimal("0.05")),
            ProductSeed("RV_ACC_RET_PREM", "Ruvimbo Retail Accident Premium", "ACCIDENT", "RV_ACC_RETAIL_USD", "USD", Decimal("0.60"), Decimal("0.09"), Decimal("0.06")),
            # Credit Life products
            ProductSeed("RV_CRD_LIFE_STD", "Ruvimbo Credit Life Standard", "CREDIT", "RV_CREDIT_USD", "USD", Decimal("0.65"), Decimal("0.09"), Decimal("0.06")),
            ProductSeed("RV_CRD_LIFE_PREM", "Ruvimbo Credit Life Premium", "CREDIT", "RV_CREDIT_USD", "USD", Decimal("0.70"), Decimal("0.10"), Decimal("0.07")),
            # Health products
            ProductSeed("RV_HLT_BASIC", "Ruvimbo Health Basic", "HEALTH", "RV_FUN_GROUP_USD", "USD", Decimal("0.75"), Decimal("0.12"), Decimal("0.08")),
        ]

        currency_by_code = {c.code: c for c in Currency.objects.filter(code__in=["USD", "ZWG"])}
        created: list[ProductType] = []
        for s in seeds:
            pt, _ = ProductType.objects.get_or_create(
                code=s.code,
                defaults={
                    "name": s.name,
                    "description": "Seeded PAA product type for Ruvimbo funeral company.",
                    "product_line": product_lines[s.line_code],
                    "portfolio": portfolios[s.portfolio_code],
                    "currency": currency_by_code[s.currency_code],
                    "measurement_model": "PAA",
                    "premium_pattern": "MONTHLY",
                    "coverage_period_months": 12,
                    "has_discretionary_participation": False,
                    "risk_adjustment_rate": s.risk_adjustment_rate,
                    "expected_loss_ratio": s.expected_loss_ratio,
                    "expense_ratio": s.expense_ratio,
                    "development_factor": Decimal("0.15"),
                    "minimum_sum_assured": Decimal("0.00"),
                    "maximum_sum_assured": Decimal("0.00"),
                    "minimum_age": 18,
                    "maximum_age": 70,
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            created.append(pt)
        return created

    def _create_cohort_groups(self, portfolios: dict[str, Portfolio], system_user):
        cohort_specs = [
            ("RV_FUN_COH_2025_PROFIT", "2025 Profitable Cohort", "RV_FUN_RETAIL_USD", "NO_GAIN"),
            ("RV_FUN_COH_2025_REMAIN", "2025 Remaining Cohort", "RV_FUN_GROUP_USD", "REMAINING"),
            ("RV_ACC_COH_2025_PROFIT", "2025 Accident Profitable", "RV_ACC_RETAIL_USD", "NO_GAIN"),
            ("RV_CREDIT_COH_2025", "2025 Credit Life Cohort", "RV_CREDIT_USD", "REMAINING"),
        ]
        for code, name, portfolio_code, prof in cohort_specs:
            CohortGroup.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "portfolio": portfolios[portfolio_code],
                    "issue_year": 2025,
                    "issue_quarter": None,
                    "profitability_group": prof,
                    "measurement_model": "PAA",
                    "valuation_status": "ACTIVE",
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )

    def _create_contracts_evenly(self, total_contracts: int, product_types: list[ProductType], system_user):
        if total_contracts <= 0:
            return []

        if not product_types:
            raise ValueError("No product types found/created to seed contracts.")

        per_type = total_contracts // len(product_types)
        remainder = total_contracts % len(product_types)

        contracts: list[InsuranceContract] = []
        
        # Find the highest existing contract number
        existing_contracts = InsuranceContract.objects.filter(
            contract_number__startswith="RV-FUN-"
        ).order_by('-contract_number').first()
        
        if existing_contracts:
            try:
                existing_num = int(existing_contracts.contract_number.split('-')[-1])
                base_number = existing_num + 1
            except (ValueError, IndexError):
                base_number = 2_025_000_000
        else:
            base_number = 2_025_000_000

        for idx, pt in enumerate(product_types):
            count = per_type + (1 if idx < remainder else 0)

            for i in range(count):
                contract_number = f"RV-FUN-{base_number}"
                
                while InsuranceContract.objects.filter(contract_number=contract_number).exists():
                    base_number += 1
                    contract_number = f"RV-FUN-{base_number}"
                
                issue_dt = self._random_date_in_2025()
                inception_dt = issue_dt
                maturity_dt = inception_dt + timedelta(days=365)

                # Realistic premium for funeral policies
                modal_premium = Decimal(str(random.uniform(10, 50))).quantize(Decimal("0.01"))

                contract = InsuranceContract.objects.create(
                    contract_number=contract_number,
                    contract_type="DIRECT",
                    cohort_group=None,
                    product_type=pt,
                    issue_date=issue_dt,
                    inception_date=inception_dt,
                    maturity_date=maturity_dt,
                    sum_assured=Decimal("0.00"),
                    modal_premium=modal_premium,
                    gross_premium=Decimal("0.00"),
                    premium_frequency="MONTHLY",
                    date_of_birth=None,
                    insured_gender=random.choice(["MALE", "FEMALE", "OTHER"]),
                    insured_smoking_status="UNKNOWN",
                    contract_status="ACTIVE",
                    contract_currency=pt.currency,
                    riders=[],
                    bonus_options={},
                    surrender_charge_schedule=[],
                    created_by=system_user,
                    updated_by=system_user,
                )
                contracts.append(contract)
                base_number += 1

        return contracts

    def _random_date_in_2025(self) -> date:
        start = date(2025, 1, 1)
        end = date(2025, 12, 31)
        delta_days = (end - start).days
        return start + timedelta(days=random.randint(0, delta_days))
    
    def _random_date_in_range(self, start_date: date, end_date: date) -> date:
        delta_days = (end_date - start_date).days
        if delta_days <= 0:
            return start_date
        return start_date + timedelta(days=random.randint(0, delta_days))

    def _create_claims_for_contracts(self, contracts: list[InsuranceContract], total_claims: int, system_user) -> list[Claim]:
        """Create approximately total_claims claims distributed across contracts."""
        if not contracts or total_claims <= 0:
            return []
        
        # Distribute claims across contracts (some contracts may have multiple claims)
        claims: list[Claim] = []
        
        existing_claims = Claim.objects.filter(
            claim_id__startswith="RV-FUN-CLM-2025-"
        ).order_by('-claim_id').first()
        
        claim_counter = 1
        if existing_claims:
            try:
                existing_num = int(existing_claims.claim_id.split('-')[-1])
                claim_counter = existing_num + 1
            except (ValueError, IndexError):
                claim_counter = 1
        
        # Select contracts to have claims (some contracts may have multiple claims)
        contracts_with_claims = random.choices(contracts, k=min(total_claims, len(contracts) * 2))
        
        for contract in contracts_with_claims[:total_claims]:
            claim_id = f"RV-FUN-CLM-2025-{claim_counter:05d}"
            
            while Claim.objects.filter(claim_id=claim_id).exists():
                claim_counter += 1
                claim_id = f"RV-FUN-CLM-2025-{claim_counter:05d}"
            
            claim_date = self._random_date_in_range(contract.inception_date, contract.maturity_date)
            reported_date = claim_date + timedelta(days=random.randint(0, 30))
            
            annual_premium = contract.modal_premium * Decimal("12") if contract.modal_premium else Decimal("1000")
            claim_amount = (annual_premium * Decimal(str(random.uniform(0.5, 1.5)))).quantize(Decimal("0.01"))
            
            status_roll = random.random()
            settled_date = None
            settled_amount = None
            
            if status_roll < 0.5:  # 50% settled
                settled_date = reported_date + timedelta(days=random.randint(15, 90))
                settled_amount = (claim_amount * Decimal(str(random.uniform(0.8, 1.0)))).quantize(Decimal("0.01"))
            elif status_roll < 0.8:  # 30% approved but not settled
                settled_amount = (claim_amount * Decimal(str(random.uniform(0.7, 0.95)))).quantize(Decimal("0.01"))
            
            claim = Claim.objects.create(
                claim_id=claim_id,
                contract=contract,
                claim_date=claim_date,
                reported_date=reported_date,
                settled_date=settled_date,
                claim_amount=claim_amount,
                settled_amount=settled_amount,
                reinsurer_recovery_amount=None,
                reinsurer_recovery_date=None,
                assessor_notes=f"Funeral claim for contract {contract.contract_number}.",
                created_by=system_user,
                updated_by=system_user,
            )
            claims.append(claim)
            claim_counter += 1
        
        return claims
    
    def _create_claim_payments_for_claims(self, claims: list[Claim], system_user) -> list[ClaimPayment]:
        if not claims:
            return []
        
        payments: list[ClaimPayment] = []
        
        existing_payments = ClaimPayment.objects.filter(
            reference_number__startswith="RV-FUN-PMT-"
        ).order_by('-reference_number').first()
        
        payment_counter = 1
        if existing_payments:
            try:
                ref_parts = existing_payments.reference_number.split('-')
                if len(ref_parts) >= 4:
                    existing_num = int(ref_parts[-1])
                    payment_counter = existing_num + 1
            except (ValueError, IndexError):
                payment_counter = 1
        
        for claim in claims:
            if not claim.settled_amount:
                continue
            
            if random.random() > 0.8:
                continue
            
            payment_base_date = claim.settled_date if claim.settled_date else claim.reported_date
            payment_date = payment_base_date + timedelta(days=random.randint(0, 30))
            
            if random.random() < 0.9:
                payment_amount = claim.settled_amount
            else:
                payment_amount = (claim.settled_amount * Decimal(str(random.uniform(0.5, 0.9)))).quantize(Decimal("0.01"))
            
            payee_name = f"Beneficiary - {claim.contract.contract_number}"
            
            reference_number = f"RV-FUN-PMT-{payment_date.strftime('%Y%m%d')}-{payment_counter:04d}"
            
            while ClaimPayment.objects.filter(reference_number=reference_number).exists():
                payment_counter += 1
                reference_number = f"RV-FUN-PMT-{payment_date.strftime('%Y%m%d')}-{payment_counter:04d}"
            
            payment = ClaimPayment.objects.create(
                claim=claim,
                payment_date=payment_date,
                payment_amount=payment_amount,
                payment_method=random.choice(["BANK_TRANSFER", "ELECTRONIC", "CHEQUE"]),
                reference_number=reference_number,
                payee_name=payee_name,
                bank_details="Bank transfer details for claim payment",
                payment_notes=f"Payment for claim {claim.claim_id}.",
                created_by=system_user,
                updated_by=system_user,
            )
            payments.append(payment)
            payment_counter += 1
        
        return payments
    
    def _create_commissions_for_contracts(self, contracts: list[InsuranceContract], total_commissions: int, system_user) -> list[Commission]:
        if not contracts or total_commissions <= 0:
            return []
        
        commissions: list[Commission] = []
        agent_names = [
            "Ruvimbo Insurance Agency Ltd",
            "Harare Brokers Group",
            "Bulawayo Agents Co",
            "Premium Sales Partners",
            "Funeral Cover Specialists",
        ]
        agent_codes = ["RV-AGT-001", "RV-BRK-002", "RV-AGT-003", "RV-BRK-004", "RV-AGT-005"]
        
        # Select contracts for commissions (some contracts may have multiple commission records)
        contracts_with_commissions = random.choices(contracts, k=min(total_commissions, len(contracts) * 2))
        
        for contract in contracts_with_commissions[:total_commissions]:
            annual_premium = contract.modal_premium * Decimal("12") if contract.modal_premium else Decimal("1000")
            commission_rate = Decimal(str(random.uniform(0.10, 0.20)))
            commission_amount = (annual_premium * commission_rate).quantize(Decimal("0.01"))
            
            due_date = contract.inception_date + timedelta(days=random.randint(30, 60))
            
            payment_status = "PAID" if random.random() < 0.6 else "PENDING"
            payment_date = None
            paid_amount = None
            
            if payment_status == "PAID":
                payment_date = due_date + timedelta(days=random.randint(0, 15))
                if random.random() < 0.9:
                    paid_amount = commission_amount
                else:
                    paid_amount = (commission_amount * Decimal(str(random.uniform(0.5, 0.9)))).quantize(Decimal("0.01"))
                    payment_status = "PARTIAL"
            
            agent_idx = random.randint(0, len(agent_names) - 1)
            
            commission = Commission.objects.create(
                contract=contract,
                commission_type=random.choice(["AGENT_PAID", "BROKER_PAID"]),
                base_amount=annual_premium,
                commission_rate=commission_rate,
                commission_amount=commission_amount,
                paid_amount=paid_amount,
                due_date=due_date,
                payment_date=payment_date,
                payment_status=payment_status,
                payee_name=agent_names[agent_idx],
                payee_code=agent_codes[agent_idx],
                reference_number=f"RV-FUN-COMM-{contract.contract_number}-{due_date.strftime('%Y%m%d')}",
                notes=f"Commission for contract {contract.contract_number}.",
                created_by=system_user,
                updated_by=system_user,
            )
            commissions.append(commission)
        
        return commissions

    def _get_or_create_measurement_period_q4_2025(self, functional_currency: Currency, presentation_currency: Currency, system_user):
        mp, _ = MeasurementPeriod.objects.get_or_create(
            period_code="Q4_2025",
            financial_year=2025,
            period_number=4,
            defaults={
                "period_name": "Q4 2025",
                "period_type": "QUARTERLY",
                "start_date": date(2025, 10, 1),
                "end_date": date(2025, 12, 31),
                "reporting_date": date(2025, 12, 31),
                "status": "OPEN",
                "is_current_period": True,
                "functional_currency": functional_currency,
                "presentation_currency": presentation_currency,
                "exchange_rate": Decimal("1.000000"),
                "notes": "Seeded measurement period for Q4 2025.",
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return mp

    def _create_q4_valuation_run(
        self,
        business_unit: BusinessUnit,
        measurement_period: MeasurementPeriod,
        assumption_set: AssumptionSet,
        system_user,
    ) -> ValuationRun:
        vr, _ = ValuationRun.objects.get_or_create(
            run_name="Ruvimbo Q4 2025 PAA Valuation",
            valuation_date=date(2025, 12, 31),
            business_unit=business_unit,
            measurement_period=measurement_period,
            defaults={
                "description": "Q4 2025 PAA valuation run for Ruvimbo Funeral Assurance.",
                "calculation_method": "DETERMINISTIC",
                "monte_carlo_simulations": 1000,
                "confidence_level": Decimal("0.99"),
                "assumption_set": assumption_set,
                "include_all_active_contracts": True,
                "status": "COMPLETED",  # Mark as completed since we'll create results
                "progress_percentage": Decimal("100.00"),
                "total_contracts_processed": 0,
                "contracts_with_errors": 0,
                "total_lrc": Decimal("0.00"),
                "total_csm": Decimal("0.00"),
                "total_risk_adjustment": Decimal("0.00"),
                "total_lic": Decimal("0.00"),
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return vr

    def _create_paa_valuation_results(
        self,
        valuation_run: ValuationRun,
        contracts: list[InsuranceContract],
        product_types: list[ProductType],
        system_user,
    ):
        """Create realistic PAA valuation results for contracts."""
        from django.db.models import Sum
        
        # Group contracts by product type and cohort group
        contracts_by_product_type = {}
        for contract in contracts:
            pt_code = contract.product_type.code
            if pt_code not in contracts_by_product_type:
                contracts_by_product_type[pt_code] = []
            contracts_by_product_type[pt_code].append(contract)
        
        total_lrc = Decimal("0.00")
        total_lic = Decimal("0.00")
        total_csm = Decimal("0.00")
        total_ra = Decimal("0.00")
        
        # Create PAA results for each contract
        for pt_code, contract_list in contracts_by_product_type.items():
            # Find the product type
            product_type = None
            for pt in product_types:
                if pt.code == pt_code:
                    product_type = pt
                    break
            
            if not product_type:
                # Try to get from first contract
                if contract_list:
                    product_type = contract_list[0].product_type
                if not product_type:
                    continue
            
            for contract in contract_list:
                # Calculate realistic PAA values based on premium and product characteristics
                annual_premium = contract.modal_premium * Decimal("12") if contract.modal_premium else Decimal("100")
                
                # LRC: Typically 30-50% of annual premium for PAA
                lrc_factor = Decimal(str(random.uniform(0.30, 0.50)))
                initial_lrc = (annual_premium * lrc_factor).quantize(Decimal("0.01"))
                
                # Amortization: Assume 25% of LRC amortized in Q4
                lrc_amortization = (initial_lrc * Decimal("0.25")).quantize(Decimal("0.01"))
                closing_lrc = initial_lrc - lrc_amortization
                
                # Interest accretion: Small amount
                lrc_interest = (initial_lrc * Decimal("0.01")).quantize(Decimal("0.01"))
                
                # Claims: Based on expected loss ratio
                reported_claims = Decimal("0.00")
                ibnr_claims = Decimal("0.00")
                
                # Get claims for this contract
                contract_claims = Claim.objects.filter(contract=contract)
                if contract_claims.exists():
                    reported_claims = contract_claims.aggregate(
                        total=Sum('claim_amount')
                    )['total'] or Decimal("0.00")
                    ibnr_claims = (reported_claims * Decimal("0.15")).quantize(Decimal("0.01"))
                
                # Risk adjustment: Based on product type risk adjustment rate
                risk_adjustment = (reported_claims * product_type.risk_adjustment_rate).quantize(Decimal("0.01"))
                
                # LIC: Reported + IBNR + Risk Adjustment
                total_lic = reported_claims + ibnr_claims + risk_adjustment
                lic_interest = (total_lic * Decimal("0.01")).quantize(Decimal("0.01"))
                
                # Premiums received in Q4
                premiums_received = (contract.modal_premium * Decimal("3")).quantize(Decimal("0.01"))
                
                # Commission paid
                contract_commissions = Commission.objects.filter(contract=contract)
                commission_paid = Decimal("0.00")
                if contract_commissions.exists():
                    commission_paid = contract_commissions.aggregate(
                        total=Sum('commission_amount')
                    )['total'] or Decimal("0.00")
                
                # Insurance revenue: Premiums - LRC amortization
                insurance_revenue = premiums_received - lrc_amortization
                
                # Incurred claims
                incurred_claims = reported_claims + ibnr_claims
                
                # Claim payments
                claim_payments = Decimal("0.00")
                for claim in contract_claims:
                    if claim.settled_amount:
                        claim_payments += claim.settled_amount
                
                # Finance expense
                insurance_finance_expense = lrc_interest + lic_interest
                
                # Coverage period calculations
                coverage_days = 365
                elapsed_days = min(92, (date(2025, 12, 31) - contract.inception_date).days)  # Q4 days
                current_coverage_units = Decimal(str(elapsed_days / coverage_days)).quantize(Decimal("0.000001"))
                remaining_coverage_units = Decimal("1.000000") - current_coverage_units
                
                # Onerous test
                is_onerous = False
                onerous_loss = Decimal("0.00")
                if total_lic > closing_lrc:
                    is_onerous = True
                    onerous_loss = total_lic - closing_lrc
                
                # Create PAA result
                paa_result = PAAValuationResult.objects.create(
                    valuation_run=valuation_run,
                    contract=contract,
                    initial_lrc=initial_lrc,
                    lrc_amortization=lrc_amortization,
                    lrc_interest_accretion=lrc_interest,
                    closing_lrc=closing_lrc,
                    reported_claims=reported_claims,
                    ibnr_claims=ibnr_claims,
                    lic_risk_adjustment=risk_adjustment,
                    lic_interest_accretion=lic_interest,
                    total_lic=total_lic,
                    reinsurance_recoverables=Decimal("0.00"),
                    net_lic=total_lic,
                    is_onerous=is_onerous,
                    onerous_loss=onerous_loss,
                    coverage_period_days=coverage_days,
                    elapsed_period_days=elapsed_days,
                    current_coverage_units=current_coverage_units,
                    remaining_coverage_units=remaining_coverage_units,
                    calculation_parameters={},
                    premiums_received=premiums_received,
                    commission_paid=commission_paid,
                    reinsurance_premiums_ceded=Decimal("0.00"),
                    ceding_commission_received=Decimal("0.00"),
                    insurance_revenue=insurance_revenue,
                    incurred_claims=incurred_claims,
                    reinsurance_recovery_on_claims=Decimal("0.00"),
                    claim_payments=claim_payments,
                    insurance_finance_expense=insurance_finance_expense,
                    created_by=system_user,
                    updated_by=system_user,
                )
                
                total_lrc += closing_lrc
                total_lic += total_lic
                total_ra += risk_adjustment
        
        # Update valuation run totals
        valuation_run.total_lrc = total_lrc
        valuation_run.total_lic = total_lic
        valuation_run.total_risk_adjustment = total_ra
        valuation_run.total_contracts_processed = len(contracts)
        valuation_run.save()
        
        # Create cohort group results
        self._create_cohort_group_results(valuation_run, contracts, system_user)

    def _create_cohort_group_results(
        self,
        valuation_run: ValuationRun,
        contracts: list[InsuranceContract],
        system_user,
    ):
        """Create cohort group valuation results."""
        from django.db.models import Sum, Count
        
        # Group contracts by portfolio
        contracts_by_portfolio = {}
        for contract in contracts:
            portfolio_code = contract.product_type.portfolio.code
            if portfolio_code not in contracts_by_portfolio:
                contracts_by_portfolio[portfolio_code] = []
            contracts_by_portfolio[portfolio_code].append(contract)
        
        # Get cohort groups for portfolios
        for portfolio_code, contract_list in contracts_by_portfolio.items():
            portfolio = contract_list[0].product_type.portfolio if contract_list else None
            if not portfolio:
                continue
            
            cohort_groups = CohortGroup.objects.filter(portfolio=portfolio)
            if not cohort_groups.exists():
                continue
            
            cohort_group = cohort_groups.first()
            
            # Aggregate PAA results for contracts in this cohort
            paa_results = PAAValuationResult.objects.filter(
                valuation_run=valuation_run,
                contract__in=contract_list
            )
            
            if not paa_results.exists():
                continue
            
            total_contracts = len(contract_list)
            contracts_with_errors = 0
            
            # Aggregate values using correct field names
            total_closing_lrc = paa_results.aggregate(total=Sum('closing_lrc'))['total'] or Decimal("0.00")
            total_initial_lrc = paa_results.aggregate(total=Sum('initial_lrc'))['total'] or Decimal("0.00")
            total_lrc_amortization = paa_results.aggregate(total=Sum('lrc_amortization'))['total'] or Decimal("0.00")
            total_lrc_interest = paa_results.aggregate(total=Sum('lrc_interest_accretion'))['total'] or Decimal("0.00")
            total_lic = paa_results.aggregate(total=Sum('total_lic'))['total'] or Decimal("0.00")
            total_reported_claims = paa_results.aggregate(total=Sum('reported_claims'))['total'] or Decimal("0.00")
            total_ibnr_claims = paa_results.aggregate(total=Sum('ibnr_claims'))['total'] or Decimal("0.00")
            total_lic_ra = paa_results.aggregate(total=Sum('lic_risk_adjustment'))['total'] or Decimal("0.00")
            total_lic_interest = paa_results.aggregate(total=Sum('lic_interest_accretion'))['total'] or Decimal("0.00")
            total_insurance_revenue = paa_results.aggregate(total=Sum('insurance_revenue'))['total'] or Decimal("0.00")
            total_incurred_claims = paa_results.aggregate(total=Sum('incurred_claims'))['total'] or Decimal("0.00")
            total_premiums_received = paa_results.aggregate(total=Sum('premiums_received'))['total'] or Decimal("0.00")
            total_commission_paid = paa_results.aggregate(total=Sum('commission_paid'))['total'] or Decimal("0.00")
            total_claim_payments = paa_results.aggregate(total=Sum('claim_payments'))['total'] or Decimal("0.00")
            total_finance_expense = paa_results.aggregate(total=Sum('insurance_finance_expense'))['total'] or Decimal("0.00")
            total_onerous_loss = paa_results.aggregate(total=Sum('onerous_loss'))['total'] or Decimal("0.00")
            onerous_count = paa_results.filter(is_onerous=True).count()
            
            # Calculate coverage units - ensure we have Decimal values, not None
            total_current_coverage_units = paa_results.aggregate(total=Sum('current_coverage_units'))['total']
            if total_current_coverage_units is None:
                total_current_coverage_units = Decimal("0.000000")
            else:
                total_current_coverage_units = Decimal(str(total_current_coverage_units)).quantize(Decimal("0.000001"))
            
            total_remaining_coverage_units = paa_results.aggregate(total=Sum('remaining_coverage_units'))['total']
            if total_remaining_coverage_units is None:
                total_remaining_coverage_units = Decimal("0.000000")
            else:
                total_remaining_coverage_units = Decimal(str(total_remaining_coverage_units)).quantize(Decimal("0.000001"))
            
            # Also calculate coverage period days
            total_coverage_period_days = paa_results.aggregate(total=Sum('coverage_period_days'))['total'] or 0
            total_elapsed_period_days = paa_results.aggregate(total=Sum('elapsed_period_days'))['total'] or 0
            
            # Weighted average discount rate (simplified - use a default)
            weighted_avg_discount_rate = Decimal("0.045000")  # 4.5% default
            
            CohortGroupValuationResult.objects.get_or_create(
                valuation_run=valuation_run,
                cohort_group=cohort_group,
                defaults={
                    "total_contracts": total_contracts,
                    "active_contracts": total_contracts,
                    "contracts_with_errors": contracts_with_errors,
                    "onerous_contracts": onerous_count,
                    "total_initial_lrc": total_initial_lrc,
                    "total_lrc_amortization": total_lrc_amortization,
                    "total_lrc_interest_accretion": total_lrc_interest,
                    "total_closing_lrc": total_closing_lrc,
                    "total_reported_claims": total_reported_claims,
                    "total_ibnr_claims": total_ibnr_claims,
                    "total_lic_risk_adjustment": total_lic_ra,
                    "total_lic_interest_accretion": total_lic_interest,
                    "total_lic": total_lic,
                    "total_premiums_received": total_premiums_received,
                    "total_commission_paid": total_commission_paid,
                    "total_insurance_revenue": total_insurance_revenue,
                    "total_incurred_claims": total_incurred_claims,
                    "total_claim_payments": total_claim_payments,
                    "total_insurance_finance_expense": total_finance_expense,
                    "total_onerous_loss": total_onerous_loss,
                    "total_current_coverage_units": total_current_coverage_units,
                    "total_remaining_coverage_units": total_remaining_coverage_units,
                    "total_coverage_units_current": total_current_coverage_units,  # Required field
                    "total_coverage_units_remaining": total_remaining_coverage_units,  # Required field
                    "total_coverage_period_days": total_coverage_period_days,
                    "total_elapsed_period_days": total_elapsed_period_days,
                    "weighted_avg_discount_rate": weighted_avg_discount_rate,
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )

    def _seed_opening_balances(
        self,
        system_user,
        business_unit: BusinessUnit,
        usd: Currency,
        opening_date: date,
    ):
        """Create chart of accounts with opening balances as of the specified date (before Jan 1, 2025)."""
        seeds_usd = [
            # ASSETS (Debit normal balance)
            ("1000", "Cash and Cash Equivalents", "CASH_AND_CASH_EQUIVALENTS", "NONE", Decimal("5000000.00")),
            ("1010", "Short-term Investments", "INVESTMENTS", "NONE", Decimal("3000000.00")),
            ("1020", "Premium Receivables", "TRADE_RECEIVABLES", "NONE", Decimal("2000000.00")),
            ("1030", "Reinsurance Recoverables", "OTHER_CURRENT_ASSET", "NONE", Decimal("500000.00")),
            ("1200", "Deferred Acquisition Costs (DAC)", "OTHER_CURRENT_ASSET", "DAC", Decimal("800000.00")),
            ("1400", "Property, Plant and Equipment", "FIXED_ASSET", "NONE", Decimal("2000000.00")),
            
            # LIABILITIES (Credit normal balance)
            ("2000", "Trade Payables", "TRADE_PAYABLES", "NONE", Decimal("600000.00")),
            ("2010", "Accrued Expenses", "OTHER_CURRENT_LIABILITY", "NONE", Decimal("400000.00")),
            ("2020", "Tax Payable", "TAXATION_LIABILITY", "NONE", Decimal("300000.00")),
            ("2100", "Unearned Premium Reserve (UPR)", "OTHER_CURRENT_LIABILITY", "UNEARNED_PREMIUM", Decimal("5000000.00")),
            ("2110", "Outstanding Claims Reserve", "OTHER_CURRENT_LIABILITY", "CLAIM_RESERVES", Decimal("2000000.00")),
            ("2120", "IBNR Reserve", "OTHER_CURRENT_LIABILITY", "IBNR_RESERVES", Decimal("1000000.00")),
            
            # EQUITY (Credit normal balance)
            ("3000", "Share Capital", "SHARE_CAPITAL", "NONE", Decimal("5000000.00")),
            ("3100", "Retained Earnings", "RETAINED_EARNINGS", "NONE", Decimal("2000000.00")),
            
            # REVENUE (Credit normal balance) - zero opening balance
            ("4000", "Premium Revenue", "REVENUE", "NONE", Decimal("0.00")),
            ("4010", "Investment Income", "OTHER_INCOME", "NONE", Decimal("0.00")),
            
            # EXPENSES (Debit normal balance) - zero opening balance
            ("5000", "Claims Incurred", "EXPENSE", "NONE", Decimal("0.00")),
            ("5010", "Acquisition Costs", "EXPENSE", "NONE", Decimal("0.00")),
            ("5020", "Administrative Expenses", "EXPENSE", "NONE", Decimal("0.00")),
            ("5030", "Operating Expenses", "EXPENSE", "NONE", Decimal("0.00")),
        ]

        for code, name, acc_type, ifrs4_component, amount in seeds_usd:
            account, created = ChartOfAccounts.objects.get_or_create(
                account_code=code,
                defaults={
                    "account_name": f"{name} ({usd.code})",
                    "description": f"Seeded opening balance account for {usd.code} reporting.",
                    "account_type": acc_type,
                    "ifrs17_component": "NONE",
                    "ifrs4_component": ifrs4_component,
                    "parent_account": None,
                    "is_group_header": False,
                    "appears_in_cash_flow": acc_type in ["CASH_AND_CASH_EQUIVALENTS", "INVESTMENTS", "TRADE_RECEIVABLES"],
                    "insurance_contract_type": "INSURANCE" if ifrs4_component != "NONE" else "NONE",
                    "measurement_model": "PAA" if ifrs4_component != "NONE" else "NONE",
                    "is_active": True,
                    "allow_posting": True,
                    "is_system_account": False,
                    "initial_balance_amount": amount.quantize(Decimal("0.01")),
                    "initial_balance_date": opening_date,
                    "currency": usd,
                    "product_line": "FUNERAL" if ifrs4_component != "NONE" else "",
                    "business_unit": business_unit,
                    "is_tax_affected": acc_type in ["REVENUE", "EXPENSE", "OTHER_INCOME"],
                    "tax_classification": "TAXABLE" if acc_type in ["REVENUE", "OTHER_INCOME"] else ("NON_TAXABLE" if acc_type == "EXPENSE" else ""),
                    "balance_validation_percentage": Decimal("10.00"),
                    "created_by": system_user,
                    "updated_by": system_user,
                },
            )
            
            if not created:
                if account.initial_balance_amount != amount or account.initial_balance_date != opening_date:
                    account.initial_balance_amount = amount.quantize(Decimal("0.01"))
                    account.initial_balance_date = opening_date
                    account.updated_by = system_user
                    account.save()
        
        # Ensure opening balance journal entries
        self._ensure_opening_balance_journals(system_user, opening_date)
        self._ensure_gl_entries_for_journals(system_user)

    def _ensure_opening_balance_journals(self, system_user, opening_date: date):
        """Ensure all accounts with initial balances have corresponding journal entries."""
        from valuations.services import get_or_create_suspense_account
        
        accounts_with_balances = ChartOfAccounts.objects.filter(
            initial_balance_amount__gt=0,
            initial_balance_date=opening_date,
            is_active=True
        )
        
        for account in accounts_with_balances:
            if account.initial_balance_journal_entry:
                continue
            
            suspense_account = get_or_create_suspense_account(system_user, account.currency)
            
            if account.normal_balance == 'DEBIT':
                if account.initial_balance_amount > 0:
                    debit_account = account
                    credit_account = suspense_account
                else:
                    credit_account = account
                    debit_account = suspense_account
            else:
                if account.initial_balance_amount > 0:
                    debit_account = suspense_account
                    credit_account = account
                else:
                    credit_account = suspense_account
                    debit_account = account
            
            temp_entry = JournalEntry(
                entry_date=opening_date,
                debit_account=debit_account,
                credit_account=credit_account,
                amount=abs(account.initial_balance_amount),
                currency=account.currency,
                entry_type='ADJUSTING',
                status='POSTED',
                description=f"Opening balance for {account.account_code}",
            )
            entry_number = temp_entry.generate_entry_number()
            
            counter = 1
            original_entry_number = entry_number
            while JournalEntry.objects.filter(entry_number=entry_number).exists():
                entry_number = f"{original_entry_number}-{counter:03d}"
                counter += 1
            
            journal_entry = JournalEntry.objects.create(
                entry_number=entry_number,
                entry_date=opening_date,
                posting_date=opening_date,
                debit_account=debit_account,
                credit_account=credit_account,
                amount=abs(account.initial_balance_amount),
                currency=account.currency,
                exchange_rate=Decimal('1.0000'),
                functional_currency_amount=abs(account.initial_balance_amount),
                entry_type='ADJUSTING',
                status='POSTED',
                ifrs17_component='NONE',
                reference=f"Opening balance for {account.account_code}",
                description=f"Opening balance entry for account {account.account_code}",
                notes=f"Automatically generated opening balance entry",
                source_system='SYSTEM',
                batch_id=f"OPENING-BALANCE-{opening_date.strftime('%Y%m%d')}",
                prepared_by=system_user,
                approved_by=system_user,
                posted_by=system_user,
                created_by=system_user,
            )
            
            account.initial_balance_journal_entry = journal_entry
            account.save(update_fields=['initial_balance_journal_entry'])
            
            gl_count = GeneralLedger.objects.filter(journal_entry=journal_entry).count()
            if gl_count == 0:
                GeneralLedger.objects.create(
                    journal_entry=journal_entry,
                    account=debit_account,
                    entry_number=journal_entry.entry_number,
                    entry_date=journal_entry.entry_date,
                    posting_date=journal_entry.posting_date,
                    entry_source='SYSTEM',
                    entry_status='POSTED',
                    debit_amount=abs(account.initial_balance_amount),
                    credit_amount=Decimal('0.00'),
                    debit_amount_functional=abs(account.initial_balance_amount),
                    credit_amount_functional=Decimal('0.00'),
                    transaction_currency=account.currency,
                    exchange_rate=Decimal('1.0000'),
                    ifrs17_component='NONE',
                    reference=journal_entry.reference,
                    description=f"Debit entry for {journal_entry.entry_number}",
                    narrative=f"Opening balance: {account.account_code}",
                    batch_id=journal_entry.batch_id,
                    created_by=system_user,
                    posted_by=system_user,
                )
                GeneralLedger.objects.create(
                    journal_entry=journal_entry,
                    account=credit_account,
                    entry_number=journal_entry.entry_number,
                    entry_date=journal_entry.entry_date,
                    posting_date=journal_entry.posting_date,
                    entry_source='SYSTEM',
                    entry_status='POSTED',
                    debit_amount=Decimal('0.00'),
                    credit_amount=abs(account.initial_balance_amount),
                    debit_amount_functional=Decimal('0.00'),
                    credit_amount_functional=abs(account.initial_balance_amount),
                    transaction_currency=account.currency,
                    exchange_rate=Decimal('1.0000'),
                    ifrs17_component='NONE',
                    reference=journal_entry.reference,
                    description=f"Credit entry for {journal_entry.entry_number}",
                    narrative=f"Opening balance: {account.account_code}",
                    batch_id=journal_entry.batch_id,
                    created_by=system_user,
                    posted_by=system_user,
                )

    def _ensure_gl_entries_for_journals(self, system_user):
        """Ensure all POSTED journal entries have corresponding GeneralLedger entries."""
        posted_journals = JournalEntry.objects.filter(status='POSTED')
        
        for journal in posted_journals:
            gl_count = GeneralLedger.objects.filter(journal_entry=journal).count()
            if gl_count == 0:
                GeneralLedger.objects.create(
                    journal_entry=journal,
                    account=journal.debit_account,
                    entry_number=journal.entry_number,
                    entry_date=journal.entry_date,
                    posting_date=journal.posting_date or journal.entry_date,
                    entry_source='SYSTEM',
                    entry_status='POSTED',
                    debit_amount=journal.amount,
                    credit_amount=Decimal('0.00'),
                    debit_amount_functional=journal.functional_currency_amount,
                    credit_amount_functional=Decimal('0.00'),
                    transaction_currency=journal.currency,
                    exchange_rate=journal.exchange_rate,
                    ifrs17_component=journal.ifrs17_component,
                    reference=journal.reference,
                    description=f"Debit entry for {journal.entry_number}",
                    narrative=journal.description or "",
                    batch_id=journal.batch_id,
                    created_by=system_user,
                    posted_by=journal.posted_by or system_user,
                )
                GeneralLedger.objects.create(
                    journal_entry=journal,
                    account=journal.credit_account,
                    entry_number=journal.entry_number,
                    entry_date=journal.entry_date,
                    posting_date=journal.posting_date or journal.entry_date,
                    entry_source='SYSTEM',
                    entry_status='POSTED',
                    debit_amount=Decimal('0.00'),
                    credit_amount=journal.amount,
                    debit_amount_functional=Decimal('0.00'),
                    credit_amount_functional=journal.functional_currency_amount,
                    transaction_currency=journal.currency,
                    exchange_rate=journal.exchange_rate,
                    ifrs17_component=journal.ifrs17_component,
                    reference=journal.reference,
                    description=f"Credit entry for {journal.entry_number}",
                    narrative=journal.description or "",
                    batch_id=journal.batch_id,
                    created_by=system_user,
                    posted_by=journal.posted_by or system_user,
                )

    def _generate_journal_entries_from_valuation_run(
        self,
        valuation_run: ValuationRun,
        entry_date: date,
        system_user,
    ):
        """Generate journal entries from Q4 2025 valuation run results."""
        from valuations.services import get_or_create_suspense_account
        from django.db.models import Sum
        
        # Get all PAA results for this valuation run
        paa_results = PAAValuationResult.objects.filter(valuation_run=valuation_run)
        
        if not paa_results.exists():
            self.stdout.write(self.style.WARNING("No PAA results found for valuation run. Skipping journal entry generation."))
            return
        
        # Aggregate by currency and IFRS17 component
        currency = valuation_run.business_unit.functional_currency
        
        # Aggregate totals
        total_premiums = paa_results.aggregate(total=Sum('premiums_received'))['total'] or Decimal("0.00")
        total_commission = paa_results.aggregate(total=Sum('commission_paid'))['total'] or Decimal("0.00")
        total_revenue = paa_results.aggregate(total=Sum('insurance_revenue'))['total'] or Decimal("0.00")
        total_claims = paa_results.aggregate(total=Sum('incurred_claims'))['total'] or Decimal("0.00")
        total_claim_payments = paa_results.aggregate(total=Sum('claim_payments'))['total'] or Decimal("0.00")
        total_lrc_amort = paa_results.aggregate(total=Sum('lrc_amortization'))['total'] or Decimal("0.00")
        total_finance_expense = paa_results.aggregate(total=Sum('insurance_finance_expense'))['total'] or Decimal("0.00")
        total_closing_lrc = paa_results.aggregate(total=Sum('closing_lrc'))['total'] or Decimal("0.00")
        total_lic = paa_results.aggregate(total=Sum('total_lic'))['total'] or Decimal("0.00")
        
        # Get or create IFRS17 accounts
        lrc_account = self._get_or_create_ifrs17_account(
            "LRC", currency, system_user, valuation_run.business_unit
        )
        lic_account = self._get_or_create_ifrs17_account(
            "LIC", currency, system_user, valuation_run.business_unit
        )
        revenue_account = self._get_or_create_ifrs17_account(
            "INS_REV", currency, system_user, valuation_run.business_unit
        )
        expense_account = self._get_or_create_ifrs17_account(
            "INS_EXP", currency, system_user, valuation_run.business_unit
        )
        
        # Get ordinary accounts
        cash_account = ChartOfAccounts.objects.filter(
            account_code="1000", currency=currency
        ).first()
        premium_revenue_account = ChartOfAccounts.objects.filter(
            account_code="4000", currency=currency
        ).first()
        claims_expense_account = ChartOfAccounts.objects.filter(
            account_code="5000", currency=currency
        ).first()
        commission_expense_account = ChartOfAccounts.objects.filter(
            account_code="5010", currency=currency
        ).first()
        finance_expense_account = ChartOfAccounts.objects.filter(
            account_code="5030", currency=currency
        ).first()
        
        if not cash_account:
            suspense_account = get_or_create_suspense_account(system_user, currency)
            cash_account = suspense_account
        
        # Shorten batch_id to fit max_length=50 (UUID is 36 chars, so use shorter format)
        # Shorten batch_id to fit max_length=50
        batch_id = f"VR-{str(valuation_run.id)[:8]}-{entry_date.strftime('%Y%m%d')}"
        if len(batch_id) > 50:
            batch_id = batch_id[:50]
        
        # Shorten run name for descriptions (max 100 chars for reference field)
        run_name_short = valuation_run.run_name[:50] if len(valuation_run.run_name) > 50 else valuation_run.run_name
        
        # Journal Entry 1: Premiums received
        if total_premiums > 0:
            self._create_journal_entry(
                entry_date=entry_date,
                debit_account=cash_account,
                credit_account=premium_revenue_account or revenue_account,
                amount=total_premiums,
                currency=currency,
                description=f"Q4 2025 Premiums Received - {run_name_short}",
                batch_id=batch_id,
                ifrs17_component="INS_REV",
                system_user=system_user,
            )
        
        # Journal Entry 2: Commission paid
        if total_commission > 0:
            self._create_journal_entry(
                entry_date=entry_date,
                debit_account=commission_expense_account or expense_account,
                credit_account=cash_account,
                amount=total_commission,
                currency=currency,
                description=f"Q4 2025 Commission Paid - {run_name_short}",
                batch_id=batch_id,
                ifrs17_component="NONE",
                system_user=system_user,
            )
        
        # Journal Entry 3: Insurance revenue recognition
        if total_revenue > 0:
            self._create_journal_entry(
                entry_date=entry_date,
                debit_account=premium_revenue_account or revenue_account,
                credit_account=revenue_account,
                amount=total_revenue,
                currency=currency,
                description=f"Q4 2025 Insurance Revenue - {run_name_short}",
                batch_id=batch_id,
                ifrs17_component="INS_REV",
                system_user=system_user,
            )
        
        # Journal Entry 4: Claims incurred
        if total_claims > 0:
            self._create_journal_entry(
                entry_date=entry_date,
                debit_account=claims_expense_account or expense_account,
                credit_account=lic_account,
                amount=total_claims,
                currency=currency,
                description=f"Q4 2025 Claims Incurred - {run_name_short}",
                batch_id=batch_id,
                ifrs17_component="LIC",
                system_user=system_user,
            )
        
        # Journal Entry 5: Claim payments
        if total_claim_payments > 0:
            self._create_journal_entry(
                entry_date=entry_date,
                debit_account=lic_account,
                credit_account=cash_account,
                amount=total_claim_payments,
                currency=currency,
                description=f"Q4 2025 Claim Payments - {run_name_short}",
                batch_id=batch_id,
                ifrs17_component="LIC",
                system_user=system_user,
            )
        
        # Journal Entry 6: LRC amortization
        if total_lrc_amort > 0:
            self._create_journal_entry(
                entry_date=entry_date,
                debit_account=revenue_account,
                credit_account=lrc_account,
                amount=total_lrc_amort,
                currency=currency,
                description=f"Q4 2025 LRC Amortization - {run_name_short}",
                batch_id=batch_id,
                ifrs17_component="LRC",
                system_user=system_user,
            )
        
        # Journal Entry 7: Finance expense
        if total_finance_expense > 0:
            self._create_journal_entry(
                entry_date=entry_date,
                debit_account=finance_expense_account or expense_account,
                credit_account=lrc_account,  # Part goes to LRC, part to LIC
                amount=total_finance_expense,
                currency=currency,
                description=f"Q4 2025 Finance Expense - {run_name_short}",
                batch_id=batch_id,
                ifrs17_component="NONE",
                system_user=system_user,
            )
        
        # Journal Entry 8: Closing LRC balance
        if total_closing_lrc > 0:
            # This is a balance sheet entry - debit LRC asset, credit suspense (or equity adjustment)
            suspense_account = get_or_create_suspense_account(system_user, currency)
            self._create_journal_entry(
                entry_date=entry_date,
                debit_account=lrc_account,
                credit_account=suspense_account,
                amount=total_closing_lrc,
                currency=currency,
                description=f"Q4 2025 Closing LRC - {run_name_short}",
                batch_id=batch_id,
                ifrs17_component="LRC",
                system_user=system_user,
            )
        
        # Journal Entry 9: Closing LIC balance
        if total_lic > 0:
            suspense_account = get_or_create_suspense_account(system_user, currency)
            self._create_journal_entry(
                entry_date=entry_date,
                debit_account=suspense_account,
                credit_account=lic_account,
                amount=total_lic,
                currency=currency,
                description=f"Q4 2025 Closing LIC - {run_name_short}",
                batch_id=batch_id,
                ifrs17_component="LIC",
                system_user=system_user,
            )

    def _get_or_create_ifrs17_account(
        self,
        component: str,
        currency: Currency,
        system_user,
        business_unit: BusinessUnit,
    ) -> ChartOfAccounts:
        """Get or create IFRS17 component account."""
        account_code_map = {
            "LRC": "6000",
            "LIC": "6100",
            "CSM": "6200",
            "INS_REV": "6300",
            "INS_EXP": "6400",
            "RA": "6500",
        }
        
        account_name_map = {
            "LRC": "Liability for Remaining Coverage",
            "LIC": "Liability for Incurred Claims",
            "CSM": "Contractual Service Margin",
            "INS_REV": "Insurance Revenue",
            "INS_EXP": "Insurance Expense",
            "RA": "Risk Adjustment",
        }
        
        account_code = account_code_map.get(component, "6999")
        # Ensure account_code is a 4-digit string
        account_code = str(account_code).zfill(4)
        account_name = account_name_map.get(component, f"IFRS17 {component}")
        
        account, _ = ChartOfAccounts.objects.get_or_create(
            account_code=account_code,
            currency=currency,
            defaults={
                "account_name": f"{account_name} ({currency.code})",
                "description": f"IFRS17 {component} account for {currency.code}",
                "account_type": "INSURANCE_CONTRACT" if component in ["LRC", "LIC", "CSM", "RA"] else ("REVENUE" if component == "INS_REV" else "EXPENSE"),
                "ifrs17_component": component,
                "ifrs4_component": "NONE",
                "is_active": True,
                "allow_posting": True,
                "currency": currency,
                "business_unit": business_unit,
                "created_by": system_user,
                "updated_by": system_user,
            },
        )
        return account

    def _create_journal_entry(
        self,
        entry_date: date,
        debit_account: ChartOfAccounts,
        credit_account: ChartOfAccounts,
        amount: Decimal,
        currency: Currency,
        description: str,
        batch_id: str,
        ifrs17_component: str,
        system_user,
    ):
        """Create a journal entry."""
        temp_entry = JournalEntry(
            entry_date=entry_date,
            debit_account=debit_account,
            credit_account=credit_account,
            amount=amount,
            currency=currency,
            entry_type='ADJUSTING',
            status='POSTED',
            description=description,
        )
        entry_number = temp_entry.generate_entry_number()
        
        counter = 1
        original_entry_number = entry_number
        while JournalEntry.objects.filter(entry_number=entry_number).exists():
            entry_number = f"{original_entry_number}-{counter:03d}"
            counter += 1
        
        journal_entry = JournalEntry.objects.create(
            entry_number=entry_number,
            entry_date=entry_date,
            posting_date=entry_date,
            debit_account=debit_account,
            credit_account=credit_account,
            amount=amount,
            currency=currency,
            exchange_rate=Decimal('1.0000'),
            functional_currency_amount=amount,
            entry_type='ADJUSTING',
            status='POSTED',
            ifrs17_component=ifrs17_component,
            reference=description[:100] if len(description) > 100 else description,  # Reference has max_length=100
            description=description,
            notes=f"Generated from valuation run",
            source_system='SYSTEM',
            batch_id=batch_id,
            prepared_by=system_user,
            approved_by=system_user,
            posted_by=system_user,
            created_by=system_user,
        )
        
        # Ensure GL entries
        self._ensure_gl_entries_for_journals(system_user)

    def _balance_opening_balances(self, system_user, business_unit: BusinessUnit, usd: Currency, as_of_date: date):
        """Calculate and adjust retained earnings to ensure balance sheet balances."""
        accounts = ChartOfAccounts.objects.filter(currency=usd, is_active=True).exclude(account_type='SUSPENSE')
        
        total_assets = Decimal("0.00")
        total_liabilities = Decimal("0.00")
        total_equity_before_re = Decimal("0.00")
        
        asset_types = [
            "CASH_AND_CASH_EQUIVALENTS", "INVESTMENTS", "TRADE_RECEIVABLES",
            "OTHER_CURRENT_ASSET", "FIXED_ASSET", "OTHER_NON_CURRENT_ASSET", "INVENTORIES", "INSURANCE_CONTRACT"
        ]
        liability_types = [
            "TRADE_PAYABLES", "OTHER_CURRENT_LIABILITY", "TAXATION_LIABILITY",
            "NON_CURRENT_LIABILITY", "DEFERRED_TAX", "INSURANCE_CONTRACT"
        ]
        equity_types_no_re = ["SHARE_CAPITAL", "EQUITY"]
        
        retained_earnings_account = None
        
        for account in accounts:
            balance = account.balance_by_date(as_of_date)
            
            if account.account_type in asset_types:
                if account.normal_balance == 'DEBIT':
                    total_assets += balance
                else:
                    total_assets -= balance
            elif account.account_type in liability_types:
                if account.normal_balance == 'CREDIT':
                    total_liabilities += balance
                else:
                    total_liabilities -= balance
            elif account.account_type == 'RETAINED_EARNINGS':
                retained_earnings_account = account
            elif account.account_type in equity_types_no_re:
                if account.normal_balance == 'CREDIT':
                    total_equity_before_re += balance
                else:
                    total_equity_before_re -= balance
        
        required_retained_earnings = total_assets - total_liabilities - total_equity_before_re
        
        if retained_earnings_account:
            current_re_balance = retained_earnings_account.balance_by_date(as_of_date)
            adjustment_needed = required_retained_earnings - current_re_balance
            
            if abs(adjustment_needed) > Decimal("1.00"):
                self.stdout.write(
                    f"Adjusting Retained Earnings: "
                    f"Current={current_re_balance:,.2f}, Required={required_retained_earnings:,.2f}, "
                    f"Adjustment={adjustment_needed:,.2f}"
                )
                
                # Create adjustment journal entry
                from valuations.services import get_or_create_suspense_account
                suspense_account = get_or_create_suspense_account(system_user, usd)
                
                if adjustment_needed > 0:
                    debit_account = suspense_account
                    credit_account = retained_earnings_account
                else:
                    debit_account = retained_earnings_account
                    credit_account = suspense_account
                
                self._create_journal_entry(
                    entry_date=as_of_date,
                    debit_account=debit_account,
                    credit_account=credit_account,
                    amount=abs(adjustment_needed),
                    currency=usd,
                    description=f"Balance sheet adjustment for {as_of_date}",
                    batch_id=f"BALANCE-ADJ-{as_of_date.strftime('%Y%m%d')}",
                    ifrs17_component="NONE",
                    system_user=system_user,
                )

    def _verify_balance_sheet_balances(self, system_user, usd: Currency, as_of_date: date):
        """Verify that balance sheet accounts balance."""
        accounts = ChartOfAccounts.objects.filter(currency=usd, is_active=True)
        
        total_assets = Decimal("0.00")
        total_liabilities = Decimal("0.00")
        total_equity = Decimal("0.00")
        
        asset_types = [
            "CASH_AND_CASH_EQUIVALENTS", "INVESTMENTS", "TRADE_RECEIVABLES",
            "OTHER_CURRENT_ASSET", "FIXED_ASSET", "OTHER_NON_CURRENT_ASSET", "INSURANCE_CONTRACT"
        ]
        liability_types = [
            "TRADE_PAYABLES", "OTHER_CURRENT_LIABILITY", "TAXATION_LIABILITY",
            "NON_CURRENT_LIABILITY", "INSURANCE_CONTRACT"
        ]
        equity_types = ["SHARE_CAPITAL", "RETAINED_EARNINGS", "EQUITY"]
        
        retained_earnings_account = None
        
        for account in accounts:
            balance = account.balance_by_date(as_of_date)
            
            if account.account_type in asset_types:
                if account.normal_balance == 'DEBIT':
                    total_assets += balance
                else:
                    total_assets -= balance
            elif account.account_type in liability_types:
                if account.normal_balance == 'CREDIT':
                    total_liabilities += balance
                else:
                    total_liabilities -= balance
            elif account.account_type in equity_types:
                if account.normal_balance == 'CREDIT':
                    total_equity += balance
                else:
                    total_equity -= balance
                
                # Find retained earnings account for adjustment
                if account.account_type == 'RETAINED_EARNINGS':
                    retained_earnings_account = account
        
        total_liab_equity = total_liabilities + total_equity
        difference = total_assets - total_liab_equity  # Positive means assets > liabilities+equity, negative means assets < liabilities+equity
        
        if abs(difference) > Decimal("1.00"):
            self.stdout.write(
                self.style.WARNING(
                    f"Balance sheet imbalance for {usd.code}: "
                    f"Assets={total_assets:,.2f}, Liabilities={total_liabilities:,.2f}, "
                    f"Equity={total_equity:,.2f}, Difference={difference:,.2f}"
                )
            )
            
            # Create balancing journal entry
            if not retained_earnings_account:
                # Try to find or create retained earnings account
                retained_earnings_account = ChartOfAccounts.objects.filter(
                    currency=usd,
                    account_type='RETAINED_EARNINGS',
                    is_active=True
                ).first()
                
                if not retained_earnings_account:
                    # Create retained earnings account if it doesn't exist
                    retained_earnings_account = ChartOfAccounts.objects.create(
                        account_code="3100",
                        account_name=f"Retained Earnings ({usd.code})",
                        account_type="RETAINED_EARNINGS",
                        currency=usd,
                        normal_balance="CREDIT",
                        is_active=True,
                        allow_posting=True,
                        created_by=system_user,
                        updated_by=system_user,
                    )
                    self.stdout.write(f"Created Retained Earnings account: {retained_earnings_account.account_code}")
            
            # Get accounts for balancing entry
            # Use Suspense account as it's designed for temporary imbalances
            from valuations.services import get_or_create_suspense_account
            suspense_account = get_or_create_suspense_account(system_user, usd)
            
            # Determine which account to debit/credit based on the difference
            # Balance sheet equation: Assets = Liabilities + Equity
            # 
            # When Assets < Liabilities + Equity (difference is negative, e.g., -$500k):
            #   This means: Assets = Liabilities + Equity - $500k
            #   To balance, we need to either:
            #     a) Increase Assets by $500k without increasing Equity (impossible with one entry)
            #     b) Decrease Equity by $500k without decreasing Assets (impossible with one entry)
            #
            #   Standard accounting practice: Recognize as prior period error
            #   Entry: Debit Suspense Account (asset), Credit Retained Earnings (equity)
            #   This increases both Assets and Equity by $500k
            #   After entry: Assets + $500k = Liabilities + (Equity + $500k)
            #   The Suspense account balance ($500k) indicates an amount requiring investigation
            #
            # When Assets > Liabilities + Equity (difference is positive):
            #   Entry: Debit Retained Earnings (equity), Credit Suspense (asset)
            #   This decreases both Assets and Equity equally
            
            if difference < Decimal("0"):
                # Assets < Liabilities + Equity: Debit Suspense, Credit Retained Earnings
                # This recognizes the imbalance as a prior period adjustment
                debit_account = suspense_account
                credit_account = retained_earnings_account
                adjustment_amount = abs(difference)
                self.stdout.write(
                    f"Creating balancing entry: Debit Suspense Account ${adjustment_amount:,.2f}, "
                    f"Credit Retained Earnings ${adjustment_amount:,.2f} "
                    f"(balance sheet reconciliation - recognizes ${adjustment_amount:,.2f} imbalance as prior period adjustment)"
                )
            else:
                # Assets > Liabilities + Equity: Debit Retained Earnings, Credit Suspense
                debit_account = retained_earnings_account
                credit_account = suspense_account
                adjustment_amount = abs(difference)
                self.stdout.write(
                    f"Creating balancing entry: Debit Retained Earnings ${adjustment_amount:,.2f}, "
                    f"Credit Suspense Account ${adjustment_amount:,.2f} "
                    f"(balance sheet reconciliation - recognizes ${adjustment_amount:,.2f} imbalance as prior period adjustment)"
                )
            
            # Create the balancing journal entry
            self._create_journal_entry(
                entry_date=as_of_date,
                debit_account=debit_account,
                credit_account=credit_account,
                amount=adjustment_amount,
                currency=usd,
                description=f"Balance sheet balancing adjustment for {as_of_date.strftime('%Y-%m-%d')} - Difference: ${difference:,.2f}",
                batch_id=f"BALANCE-FIX-{as_of_date.strftime('%Y%m%d')}",
                ifrs17_component="NONE",
                system_user=system_user,
            )
            
            # Ensure GL entries are created for the journal entry
            self._ensure_gl_entries_for_journals(system_user)
            
            # Recalculate after adjustment
            total_assets_after = Decimal("0.00")
            total_liabilities_after = Decimal("0.00")
            total_equity_after = Decimal("0.00")
            
            for account in ChartOfAccounts.objects.filter(currency=usd, is_active=True):
                balance = account.balance_by_date(as_of_date)
                
                if account.account_type in asset_types:
                    if account.normal_balance == 'DEBIT':
                        total_assets_after += balance
                    else:
                        total_assets_after -= balance
                elif account.account_type in liability_types:
                    if account.normal_balance == 'CREDIT':
                        total_liabilities_after += balance
                    else:
                        total_liabilities_after -= balance
                elif account.account_type in equity_types:
                    if account.normal_balance == 'CREDIT':
                        total_equity_after += balance
                    else:
                        total_equity_after -= balance
            
            total_liab_equity_after = total_liabilities_after + total_equity_after
            difference_after = total_assets_after - total_liab_equity_after
            
            if abs(difference_after) <= Decimal("1.00"):
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Balance sheet balanced after adjustment for {usd.code}: "
                        f"Assets={total_assets_after:,.2f} = Liabilities+Equity={total_liab_equity_after:,.2f}"
                    )
                )
            else:
                self.stdout.write(
                    self.style.WARNING(
                        f"Balance sheet still imbalanced after adjustment for {usd.code}: "
                        f"Assets={total_assets_after:,.2f}, Liabilities+Equity={total_liab_equity_after:,.2f}, "
                        f"Difference={difference_after:,.2f}"
                    )
                )
                self.stdout.write(
                    self.style.NOTICE(
                        f"Note: The Suspense Account balance (${suspense_account.balance_by_date(as_of_date):,.2f}) "
                        f"indicates an amount that requires investigation and proper classification."
                    )
                )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Balance sheet balanced for {usd.code}: "
                    f"Assets={total_assets:,.2f} = Liabilities+Equity={total_liab_equity:,.2f}"
                )
            )

    def _create_ifrs17_accounts_manually(self, system_user, business_unit: BusinessUnit, currency: Currency):
        """Create IFRS17 accounts manually for the given currency."""
        from valuations.models import ChartOfAccounts
        
        # IFRS17 PAA account definitions
        ifrs17_accounts = [
            {
                "account_code": "6300",
                "account_name": "Insurance Revenue",
                "account_type": "REVENUE",
                "ifrs17_component": "INS_REV",
                "description": "IFRS17 PAA - Insurance revenue recognized from LRC",
            },
            {
                "account_code": "6400",
                "account_name": "Insurance Service Expenses",
                "account_type": "EXPENSE",
                "ifrs17_component": "INS_EXP",
                "description": "IFRS17 PAA - Total insurance service expenses",
            },
            {
                "account_code": "6000",
                "account_name": "Liability for Remaining Coverage",
                "account_type": "INSURANCE_CONTRACT",
                "ifrs17_component": "LRC",
                "description": "IFRS17 PAA - Liability for Remaining Coverage",
            },
            {
                "account_code": "6100",
                "account_name": "Liability for Incurred Claims",
                "account_type": "INSURANCE_CONTRACT",
                "ifrs17_component": "LIC",
                "description": "IFRS17 PAA - Liability for Incurred Claims",
            },
            {
                "account_code": "6500",
                "account_name": "Risk Adjustment",
                "account_type": "INSURANCE_CONTRACT",
                "ifrs17_component": "RA",
                "description": "IFRS17 PAA - Risk Adjustment",
            },
        ]
        
        created_count = 0
        for account_config in ifrs17_accounts:
            # Ensure account_code is a 4-digit string
            account_code = str(account_config["account_code"]).zfill(4)
            
            try:
                account, created = ChartOfAccounts.objects.get_or_create(
                    account_code=account_code,
                    currency=currency,
                    defaults={
                        "account_name": f"{account_config['account_name']} ({currency.code})",
                        "description": account_config["description"],
                        "account_type": account_config["account_type"],
                        "ifrs17_component": account_config["ifrs17_component"],
                        "ifrs4_component": "NONE",
                        "is_active": True,
                        "allow_posting": True,
                        "is_system_account": True,
                        "business_unit": business_unit,
                        "created_by": system_user,
                        "updated_by": system_user,
                    },
                )
                if created:
                    created_count += 1
                    self.stdout.write(f"Created IFRS17 account: {account.account_code} - {account.account_name}")
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f"Error creating account {account_code}: {str(e)}")
                )
                # Try to get existing account
                try:
                    account = ChartOfAccounts.objects.get(
                        account_code=account_code,
                        currency=currency
                    )
                    self.stdout.write(f"Account {account_code} already exists: {account.account_name}")
                except ChartOfAccounts.DoesNotExist:
                    raise
        
        self.stdout.write(
            self.style.SUCCESS(f"Created {created_count} IFRS17 accounts for {currency.code}")
        )
