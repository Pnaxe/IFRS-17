from decimal import Decimal
from datetime import date, datetime, timedelta
import random
from django.core.management.base import BaseCommand
from django.db import transaction
from django.contrib.auth import get_user_model
from django_tenants.utils import schema_context

from tenants.models import Tenant, Domain
from core.models import Country, Currency, BusinessUnit
from insurance_contracts.models import ProductLine, ProductType, CohortGroup, InsuranceContract
from enterprise_valuations.models import (
    AssumptionSet, EnterpriseValuationRun, MeasurementPeriod,
    ProfitAndLoss, BalanceSheet
)
from assumptions.models import MortalityTable, LapseAssumption, LapseRate, ExpenseAssumption, DiscountCurve, RiskAdjustment

User = get_user_model()

class Command(BaseCommand):
    help = 'Create Champions tenant with motor vehicle insurance data using PAA'

    def add_arguments(self, parser):
        parser.add_argument(
            '--domain',
            type=str,
            default='champions.localhost',
            help='Domain for the Champions tenant'
        )

    def handle(self, *args, **options):
        domain_name = options['domain']
        
        with transaction.atomic():
            self.stdout.write('Creating Champions tenant...')
            
            # Create or get system user for audit fields
            system_user = self.get_system_user()
            
            # Create tenant
            tenant = self.create_tenant(domain_name)
            
            # Switch to tenant schema
            with schema_context(tenant.schema_name):
                self.stdout.write('Setting up tenant data...')
                
                # Create core reference data
                country, currency = self.create_core_data(system_user)
                business_unit = self.create_business_unit(country, currency, system_user)
                
                # Create product structure first
                product_line, product_type = self.create_product_structure(business_unit, system_user)
                
                # Create assumptions
                assumption_set = self.create_assumptions(system_user, product_type)
                
                # Create cohort groups
                cohort_groups = self.create_cohort_groups(product_type, system_user)
                
                # Create insurance contracts
                contracts = self.create_insurance_contracts(cohort_groups, currency, country, system_user)
                
                # Create valuation runs
                valuation_runs = self.create_valuation_runs(business_unit, currency, assumption_set, cohort_groups, system_user)
                
                # Create financial statements
                self.create_financial_statements(valuation_runs, system_user)
                
            self.stdout.write(
                self.style.SUCCESS(
                    f'Successfully created Champions tenant with {len(contracts)} contracts '
                    f'and {len(valuation_runs)} valuation runs'
                )
            )

    def create_tenant(self, domain_name):
        """Create the Champions tenant"""
        tenant, created = Tenant.objects.get_or_create(
            schema_name='champions',
            defaults={
                'name': 'Champions Motor Insurance',
                'description': 'Motor vehicle insurance company focused on PAA measurement approach'
            }
        )
        
        if created:
            # Create domain
            Domain.objects.create(
                domain=domain_name,
                tenant=tenant,
                is_primary=True
            )
            self.stdout.write(f'Created tenant: {tenant.name}')
        else:
            self.stdout.write(f'Tenant already exists: {tenant.name}')
            
        return tenant
    
    def get_system_user(self):
        """Get or create system user for audit fields"""
        system_user, created = User.objects.get_or_create(
            username='system',
            defaults={
                'email': 'system@champions.com',
                'first_name': 'System',
                'last_name': 'User',
                'is_active': True,
                'is_staff': False,
                'is_superuser': False
            }
        )
        if created:
            self.stdout.write(f'Created system user: {system_user.username}')
        return system_user

    def create_core_data(self, system_user):
        """Create core reference data"""
        # Create country
        country, _ = Country.objects.get_or_create(
            code='USA',
            defaults={
                'name': 'United States of America',
                'alpha_2_code': 'US',
                'numeric_code': '840',
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        # Create currency
        currency, _ = Currency.objects.get_or_create(
            code='USD',
            defaults={
                'name': 'US Dollar',
                'symbol': '$',
                'decimal_places': 2,
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        return country, currency

    def create_business_unit(self, country, currency, system_user):
        """Create business unit"""
        business_unit, _ = BusinessUnit.objects.get_or_create(
            code='CHAMP_US',
            defaults={
                'name': 'Champions Motor Insurance USA',
                'legal_name': 'Champions Motor Insurance Company LLC',
                'country': country,
                'functional_currency': currency,
                'presentation_currency': currency,
                'regulatory_jurisdiction': 'State of California',
                'license_number': 'CA-INS-2024-001',
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        return business_unit

    def create_assumptions(self, system_user, product_type):
        """Create assumption set for motor insurance"""
        # Create basic assumptions
        # Get country for mortality table
        country, _ = Country.objects.get_or_create(
            code='US',
            defaults={
                'name': 'United States of America',
                'alpha_2_code': 'US',
                'numeric_code': '840',
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        

        
        mortality_table, _ = MortalityTable.objects.get_or_create(
            code='US_MOTOR_2024',
            defaults={
                'name': 'US Motor Vehicle Mortality 2024',
                'description': 'Mortality rates for motor vehicle insurance',
                'effective_date': date(2024, 1, 1),
                'table_type': 'LIFE',
                'gender': 'UNISEX',
                'smoking_status': 'AGGREGATE',
                'country': country,
                'source_organization': 'Champions Insurance',
                'publication_year': 2024,
                'base_year': 2024,
                'minimum_age': 16,
                'maximum_age': 80,
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        # Create mortality rates for the table
        self.create_mortality_rates(mortality_table, system_user)
        
        lapse_assumption, _ = LapseAssumption.objects.get_or_create(
            code='MOTOR_LAPSE_2024',
            defaults={
                'name': 'Motor Vehicle Lapse Rates 2024',
                'description': 'Lapse rate assumptions for motor vehicle insurance',
                'product_type': product_type,
                'effective_date': date(2024, 1, 1),
                'lapse_type': 'VOLUNTARY',
                'base_economic_scenario': 'Standard Economic Conditions',
                'interest_rate_sensitivity': Decimal('0.02'),
                'created_by': system_user,
                'updated_by': system_user
            }
        )

        # Create lapse rates by duration
        from assumptions.models import LapseRate
        lapse_rates_data = [
            (1, Decimal('0.15')),
            (2, Decimal('0.10')),
            (3, Decimal('0.08')),
            (4, Decimal('0.06')),
            (5, Decimal('0.05'))
        ]
        
        for duration, rate in lapse_rates_data:
            LapseRate.objects.get_or_create(
                lapse_assumption=lapse_assumption,
                duration=duration,
                defaults={
                    'lapse_rate': rate,
                    'created_by': system_user,
                    'updated_by': system_user
                }
            )
        
        expense_assumption, _ = ExpenseAssumption.objects.get_or_create(
            code='MOTOR_EXP_2024',
            defaults={
                'name': 'Motor Vehicle Expenses 2024',
                'description': 'Expense assumptions for motor vehicle insurance',
                'product_type': product_type,
                'expense_type': 'ACQUISITION',
                'calculation_basis': 'PERCENT_PREMIUM',
                'inflation_rate': Decimal('0.03'),
                'escalation_rate': Decimal('0.025'),
                'effective_date': date(2024, 1, 1),
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        # Get USD currency
        usd_currency = Currency.objects.get(code='USD')
        
        discount_curve, _ = DiscountCurve.objects.get_or_create(
            code='USD_GOVT_2024',
            defaults={
                'name': 'USD Government Bond Curve 2024',
                'description': 'US Treasury yield curve for discounting',
                'curve_date': date(2024, 1, 1),
                'currency': usd_currency,
                'curve_type': 'GOVERNMENT',
                'interpolation_method': 'LINEAR',
                'extrapolation_method': 'FLAT',
                'data_source': 'US Treasury',
                'validation_status': 'VALIDATED',
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        risk_adjustment, _ = RiskAdjustment.objects.get_or_create(
            code='MOTOR_RA_2024',
            defaults={
                'name': 'Motor Vehicle Risk Adjustment 2024',
                'description': 'Risk adjustment for motor vehicle insurance',
                'product_type': product_type,
                'risk_type': 'CALAMITY',
                'calculation_method': 'COC',
                'confidence_level': Decimal('75.0'),
                'cost_of_capital_rate': Decimal('6.0'),
                'effective_date': date(2024, 1, 1),
                'expiry_date': date(2024, 12, 31),
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        # Create assumption set
        assumption_set, _ = AssumptionSet.objects.get_or_create(
            code='MOTOR_2024_BASE',
            defaults={
                'name': 'Motor Vehicle Base Assumptions 2024',
                'description': 'Base assumption set for motor vehicle insurance PAA calculations',
                'effective_date': date(2024, 1, 1),
                'assumption_date': date(2024, 1, 1),
                'status': 'APPROVED',
                'set_type': 'BEST_ESTIMATE',
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        # Link assumptions to set
        assumption_set.mortality_tables.add(mortality_table)
        assumption_set.lapse_assumptions.add(lapse_assumption)
        assumption_set.expense_assumptions.add(expense_assumption)
        assumption_set.discount_curves.add(discount_curve)
        assumption_set.risk_adjustments.add(risk_adjustment)
        
        return assumption_set

    def create_mortality_rates(self, mortality_table, system_user):
        """Create mortality rates for the mortality table"""
        from assumptions.models import MortalityRate
        
        for age in range(16, 81):
            # Higher rates for younger and older drivers
            if age < 25:
                base_rate = 0.0008 + (25 - age) * 0.0001
            elif age > 65:
                base_rate = 0.0005 + (age - 65) * 0.00005
            else:
                base_rate = 0.0003
            
            MortalityRate.objects.get_or_create(
                 mortality_table=mortality_table,
                 age=age,
                 defaults={
                     'mortality_rate': Decimal(str(base_rate)),
                     'improvement_rate': Decimal('0.01'),  # 1% annual improvement
                     'created_by': system_user,
                     'updated_by': system_user
                 }
             )

    def create_product_structure(self, business_unit, system_user):
        """Create product line and type for motor insurance"""
        product_line, _ = ProductLine.objects.get_or_create(
            code='MOTOR',
            defaults={
                'name': 'Motor Vehicle Insurance',
                'description': 'Comprehensive motor vehicle insurance products',
                'business_unit': business_unit,
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        product_type, _ = ProductType.objects.get_or_create(
            code='MOTOR_COMP',
            defaults={
                'name': 'Motor Comprehensive',
                'description': 'Comprehensive motor vehicle insurance with collision and liability coverage',
                'product_line': product_line,
                'measurement_model': 'PAA',
                'coverage_type': 'PROPERTY',
                'coverage_period_months': 12,
                'has_significant_financing': False,
                'has_discretionary_participation': False,
                'minimum_sum_assured': Decimal('10000'),
                'maximum_sum_assured': Decimal('500000'),
                'minimum_age': 16,
                'maximum_age': 80,
                'created_by': system_user,
                'updated_by': system_user
            }
        )
        
        return product_line, product_type

    def create_cohort_groups(self, product_type, system_user):
        """Create cohort groups for different issue years"""
        cohort_groups = []
        
        for year in [2022, 2023, 2024]:
            for quarter in [1, 2, 3, 4]:
                for prof_group in ['NO_GAIN', 'REMAINING']:
                    cohort_group, _ = CohortGroup.objects.get_or_create(
                        code=f'MOTOR_{year}_Q{quarter}_{prof_group}',
                        defaults={
                            'name': f'Motor {year} Q{quarter} {prof_group.replace("_", " ").title()}',
                            'product_type': product_type,
                            'issue_year': year,
                            'issue_quarter': quarter,
                            'profitability_group': prof_group,
                            'valuation_status': 'ACTIVE',
                            'created_by': system_user,
                            'updated_by': system_user
                        }
                    )
                    cohort_groups.append(cohort_group)
        
        return cohort_groups

    def create_insurance_contracts(self, cohort_groups, currency, country, system_user):
        """Create realistic motor insurance contracts"""
        contracts = []
        contract_number = 1000000
        
        for cohort_group in cohort_groups:
            # Number of contracts per cohort (varies by year and quarter)
            if cohort_group.issue_year == 2024:
                num_contracts = random.randint(800, 1200)
            elif cohort_group.issue_year == 2023:
                num_contracts = random.randint(1000, 1500)
            else:  # 2022
                num_contracts = random.randint(600, 1000)
            
            for i in range(num_contracts):
                contract_number += 1
                
                # Generate realistic contract data
                issue_date = self.generate_issue_date(cohort_group.issue_year, cohort_group.issue_quarter)
                inception_date = issue_date
                maturity_date = inception_date + timedelta(days=365)
                
                # Age distribution for drivers
                age = self.generate_driver_age()
                birth_date = issue_date - timedelta(days=age * 365.25)
                
                # Premium based on age and coverage
                annual_premium = self.calculate_motor_premium(age)
                sum_assured = self.calculate_sum_assured(annual_premium)
                
                contract = InsuranceContract.objects.create(
                    contract_number=f'CHAMP-{contract_number}',
                    cohort_group=cohort_group,
                    inception_date=inception_date,
                    issue_date=issue_date,
                    maturity_date=maturity_date,
                    sum_assured=sum_assured,
                    annual_premium=annual_premium,
                    single_premium=Decimal('0'),
                    deductible_amount=Decimal('500'),
                    co_insurance_rate=Decimal('0.2000'),
                    premium_frequency='ANNUAL',
                    premium_paying_term=1,
                    date_of_birth=birth_date,
                    insured_gender=random.choice(['MALE', 'FEMALE']),
                    insured_smoking_status='UNKNOWN',
                    contract_status='ACTIVE',
                    contract_currency=currency,
                    policy_jurisdiction=country,
                    riders=[],
                    bonus_options={},
                    surrender_charge_schedule=[],
                    created_by=system_user,
                    updated_by=system_user
                )
                
                contracts.append(contract)
        
        return contracts

    def generate_issue_date(self, year, quarter):
        """Generate realistic issue date within quarter"""
        quarter_start_month = (quarter - 1) * 3 + 1
        month = random.randint(quarter_start_month, quarter_start_month + 2)
        day = random.randint(1, 28)
        return date(year, month, day)

    def generate_driver_age(self):
        """Generate realistic driver age distribution"""
        # Weighted distribution favoring middle-aged drivers
        age_ranges = [
            (16, 25, 0.15),  # Young drivers
            (26, 35, 0.25),  # Young adults
            (36, 50, 0.35),  # Middle-aged
            (51, 65, 0.20),  # Older adults
            (66, 80, 0.05)   # Senior drivers
        ]
        
        rand = random.random()
        cumulative = 0
        for min_age, max_age, weight in age_ranges:
            cumulative += weight
            if rand <= cumulative:
                return random.randint(min_age, max_age)
        
        return random.randint(35, 50)  # Default

    def calculate_motor_premium(self, age):
        """Calculate realistic motor insurance premium based on age"""
        base_premium = Decimal('1200')
        
        # Age-based adjustments
        if age < 25:
            multiplier = Decimal('1.8')  # Higher for young drivers
        elif age < 35:
            multiplier = Decimal('1.2')
        elif age < 55:
            multiplier = Decimal('1.0')  # Base rate
        elif age < 70:
            multiplier = Decimal('1.1')
        else:
            multiplier = Decimal('1.4')  # Higher for senior drivers
        
        # Add some randomness
        variation = Decimal(str(random.uniform(0.8, 1.3)))
        
        return (base_premium * multiplier * variation).quantize(Decimal('0.01'))

    def calculate_sum_assured(self, annual_premium):
        """Calculate sum assured based on premium"""
        # Typical ratio for motor insurance
        ratio = random.uniform(15, 25)
        return (annual_premium * Decimal(str(ratio))).quantize(Decimal('0.01'))

    def create_valuation_runs(self, business_unit, currency, assumption_set, cohort_groups, system_user):
        """Create valuation runs with consistent financial data"""
        valuation_runs = []
        
        # Create quarterly valuation runs for 2024
        for quarter in [1, 2, 3, 4]:
            valuation_date = date(2024, quarter * 3, 1)
            
            valuation_run = EnterpriseValuationRun.objects.create(
                run_name=f'Champions Motor Q{quarter} 2024 Valuation',
                description=f'Quarterly valuation run for Q{quarter} 2024 using PAA approach',
                valuation_date=valuation_date,
                reporting_currency=currency,
                business_unit=business_unit,
                calculation_method='DETERMINISTIC',
                monte_carlo_simulations=1000,
                confidence_level=Decimal('0.9950'),
                assumption_set=assumption_set,
                status='COMPLETED',
                progress_percentage=Decimal('100.00'),
                start_time=datetime.combine(valuation_date, datetime.min.time()),
                end_time=datetime.combine(valuation_date, datetime.min.time()) + timedelta(hours=2),
                total_contracts_processed=self.calculate_contracts_processed(quarter),
                contracts_with_errors=random.randint(0, 5),
                total_lrc=self.calculate_total_lrc(quarter),
                total_csm=self.calculate_total_csm(quarter),
                total_risk_adjustment=self.calculate_total_risk_adjustment(quarter),
                is_compliant=True,
                compliance_score=Decimal('95.5'),
                critical_issues=0,
                warnings=random.randint(1, 3),
                recommendations=['Review claim reserves for Q4 cohorts', 'Update lapse assumptions'],
                standards_checked=['IFRS 17', 'GAAP', 'Solvency II'],
                created_by=system_user,
                updated_by=system_user
            )
            
            # Add cohort groups to valuation run
            relevant_cohorts = [cg for cg in cohort_groups if cg.issue_year <= 2024]
            valuation_run.cohort_groups.set(relevant_cohorts)
            
            # Create valuation results for each cohort
            self.create_valuation_results(valuation_run, relevant_cohorts, system_user)
            
            valuation_runs.append(valuation_run)
        
        return valuation_runs

    def calculate_contracts_processed(self, quarter):
        """Calculate number of contracts processed by quarter"""
        base_contracts = {
            1: 8500,
            2: 12000,
            3: 15500,
            4: 18000
        }
        return base_contracts[quarter]

    def calculate_total_lrc(self, quarter):
        """Calculate total LRC by quarter"""
        base_lrc = {
            1: Decimal('45000000'),
            2: Decimal('62000000'),
            3: Decimal('78000000'),
            4: Decimal('85000000')
        }
        return base_lrc[quarter]

    def calculate_total_csm(self, quarter):
        """Calculate total CSM by quarter"""
        base_csm = {
            1: Decimal('3200000'),
            2: Decimal('4800000'),
            3: Decimal('6100000'),
            4: Decimal('7200000')
        }
        return base_csm[quarter]

    def calculate_total_risk_adjustment(self, quarter):
        """Calculate total risk adjustment by quarter"""
        base_ra = {
            1: Decimal('2700000'),
            2: Decimal('3720000'),
            3: Decimal('4680000'),
            4: Decimal('5100000')
        }
        return base_ra[quarter]

    def create_valuation_results(self, valuation_run, cohort_groups, system_user):
        """Create detailed valuation results for each cohort"""
        # Note: ValuationResult model doesn't exist in current schema
        # This method is kept for future implementation when the model is available
        pass

    def create_financial_statements(self, valuation_runs, system_user):
        """Create financial statements for each valuation run"""
        for valuation_run in valuation_runs:
            quarter = valuation_run.valuation_date.month // 3
            
            # Create Balance Sheet
            BalanceSheet.objects.create(
                valuation_run=valuation_run,
                reporting_date=valuation_run.valuation_date,
                currency=valuation_run.reporting_currency,
                # Assets
                cash_and_cash_equivalents=self.calculate_cash(quarter),
                short_term_investments=self.calculate_investments(quarter) * Decimal('0.3'),
                long_term_investments=self.calculate_investments(quarter) * Decimal('0.7'),
                insurance_receivables=self.calculate_receivables(quarter),
                property_plant_equipment=Decimal('5000000'),
                insurance_contract_assets_lrc=Decimal('2000000'),
                insurance_contract_assets_lic=Decimal('1500000'),
                total_current_assets=self.calculate_cash(quarter) + self.calculate_investments(quarter) * Decimal('0.3') + self.calculate_receivables(quarter),
                total_non_current_assets=self.calculate_investments(quarter) * Decimal('0.7') + Decimal('8500000'),
                total_assets=self.calculate_total_assets(quarter),
                # Liabilities
                trade_payables=Decimal('2000000'),
                insurance_payables=Decimal('1500000'),
                accrued_expenses=Decimal('1500000'),
                insurance_contract_liabilities_lrc=valuation_run.total_lrc or Decimal('0'),
                insurance_contract_liabilities_lic=Decimal('500000'),
                csm_balance=valuation_run.total_csm or Decimal('0'),
                risk_adjustment_balance=valuation_run.total_risk_adjustment or Decimal('0'),
                total_current_liabilities=Decimal('5000000'),
                total_non_current_liabilities=self.calculate_total_liabilities(quarter) - Decimal('5000000'),
                total_liabilities=self.calculate_total_liabilities(quarter),
                # Equity
                share_capital=Decimal('50000000'),
                retained_earnings=self.calculate_retained_earnings(quarter),
                other_comprehensive_income=Decimal('500000'),
                total_equity=self.calculate_total_equity(quarter),
                total_liabilities_and_equity=self.calculate_total_liab_equity(quarter),
                # Validation
                is_balanced=True,
                balance_variance=Decimal('0.00'),
                created_by=system_user,
                updated_by=system_user
            )
            
            # Create Profit and Loss Statement
            ProfitAndLoss.objects.create(
                valuation_run=valuation_run,
                period_start=date(2024, (quarter-1)*3+1, 1) if quarter > 1 else date(2024, 1, 1),
                period_end=valuation_run.valuation_date,
                currency=valuation_run.reporting_currency,
                # IFRS 17 Insurance Revenue and Expenses
                ifrs17_insurance_revenue=self.calculate_insurance_revenue(quarter),
                insurance_service_expenses=self.calculate_service_expenses(quarter),
                incurred_claims=self.calculate_incurred_claims(quarter),
                acquisition_costs=self.calculate_acquisition_costs(quarter),
                administrative_expenses=Decimal('2000000'),
                # Insurance service result
                insurance_service_result=self.calculate_net_insurance_result(quarter),
                # Investment and finance
                investment_income=self.calculate_investment_income(quarter),
                investment_expenses=Decimal('200000'),
                insurance_finance_income=Decimal('500000'),
                insurance_finance_expenses=Decimal('300000'),
                # Other income and expenses
                other_income=Decimal('100000'),
                other_expenses=Decimal('300000'),
                operating_expenses=Decimal('1500000'),
                finance_costs=Decimal('150000'),
                # Profit calculation
                profit_before_tax=self.calculate_profit_before_tax(quarter),
                income_tax_expense=self.calculate_tax_expense(quarter),
                net_profit=self.calculate_net_profit(quarter),
                # IFRS 17 components
                csm_release=self.calculate_insurance_revenue(quarter) * Decimal('0.15'),
                risk_adjustment_release=self.calculate_insurance_revenue(quarter) * Decimal('0.03'),
                loss_component_changes=Decimal('0.00'),
                created_by=system_user,
                updated_by=system_user
            )

    # Financial calculation methods
    def calculate_cash(self, quarter):
        base_cash = {1: 15000000, 2: 18000000, 3: 22000000, 4: 25000000}
        return Decimal(str(base_cash[quarter]))

    def calculate_investments(self, quarter):
        base_investments = {1: 85000000, 2: 92000000, 3: 98000000, 4: 105000000}
        return Decimal(str(base_investments[quarter]))

    def calculate_receivables(self, quarter):
        base_receivables = {1: 8000000, 2: 12000000, 3: 15000000, 4: 18000000}
        return Decimal(str(base_receivables[quarter]))

    def calculate_reinsurance_assets(self, quarter):
        base_reinsurance = {1: 5000000, 2: 6500000, 3: 8000000, 4: 9500000}
        return Decimal(str(base_reinsurance[quarter]))

    def calculate_total_assets(self, quarter):
        return (self.calculate_cash(quarter) + self.calculate_investments(quarter) + 
                self.calculate_receivables(quarter) + self.calculate_reinsurance_assets(quarter) +
                Decimal('8500000'))  # Fixed assets

    def calculate_total_liabilities(self, quarter):
        base_liabilities = {1: 50000000, 2: 68000000, 3: 85000000, 4: 95000000}
        return Decimal(str(base_liabilities[quarter]))

    def calculate_retained_earnings(self, quarter):
        base_earnings = {1: 15000000, 2: 18000000, 3: 22000000, 4: 26000000}
        return Decimal(str(base_earnings[quarter]))

    def calculate_total_equity(self, quarter):
        return Decimal('50000000') + self.calculate_retained_earnings(quarter) + Decimal('500000')

    def calculate_total_liab_equity(self, quarter):
        return self.calculate_total_liabilities(quarter) + self.calculate_total_equity(quarter)

    def calculate_insurance_revenue(self, quarter):
        base_revenue = {1: 12000000, 2: 25000000, 3: 38000000, 4: 52000000}
        return Decimal(str(base_revenue[quarter]))

    def calculate_service_expenses(self, quarter):
        return self.calculate_insurance_revenue(quarter) * Decimal('0.75')

    def calculate_incurred_claims(self, quarter):
        return self.calculate_insurance_revenue(quarter) * Decimal('0.65')

    def calculate_acquisition_costs(self, quarter):
        return self.calculate_insurance_revenue(quarter) * Decimal('0.10')

    def calculate_net_insurance_result(self, quarter):
        return (self.calculate_insurance_revenue(quarter) - 
                self.calculate_service_expenses(quarter))

    def calculate_investment_income(self, quarter):
        return self.calculate_investments(quarter) * Decimal('0.04') * quarter / 4

    def calculate_net_investment_result(self, quarter):
        return self.calculate_investment_income(quarter) - Decimal('200000')

    def calculate_profit_before_tax(self, quarter):
        return (self.calculate_net_insurance_result(quarter) + 
                self.calculate_net_investment_result(quarter) - Decimal('200000'))

    def calculate_tax_expense(self, quarter):
        return self.calculate_profit_before_tax(quarter) * Decimal('0.25')

    def calculate_net_profit(self, quarter):
        return self.calculate_profit_before_tax(quarter) - self.calculate_tax_expense(quarter)

    def calculate_premiums_received(self, quarter):
        return self.calculate_insurance_revenue(quarter) * Decimal('0.95')

    def calculate_claims_paid(self, quarter):
        return self.calculate_incurred_claims(quarter) * Decimal('0.90')

    def calculate_acquisition_costs_paid(self, quarter):
        return self.calculate_acquisition_costs(quarter)

    def calculate_operating_expenses_paid(self, quarter):
        return Decimal('2000000') * quarter

    def calculate_investment_income_received(self, quarter):
        return self.calculate_investment_income(quarter)

    def calculate_taxes_paid(self, quarter):
        return self.calculate_tax_expense(quarter) * Decimal('0.80')

    def calculate_operating_cash_flow(self, quarter):
        return (self.calculate_premiums_received(quarter) - 
                self.calculate_claims_paid(quarter) - 
                self.calculate_acquisition_costs_paid(quarter) - 
                self.calculate_operating_expenses_paid(quarter) + 
                self.calculate_investment_income_received(quarter) - 
                self.calculate_taxes_paid(quarter))

    def calculate_investment_purchases(self, quarter):
        return Decimal('5000000') * quarter

    def calculate_investment_sales(self, quarter):
        return Decimal('3000000') * quarter

    def calculate_investing_cash_flow(self, quarter):
        return (self.calculate_investment_sales(quarter) - 
                self.calculate_investment_purchases(quarter) - 
                Decimal('500000'))

    def calculate_dividends_paid(self, quarter):
        if quarter == 4:
            return Decimal('2000000')
        return Decimal('0')

    def calculate_financing_cash_flow(self, quarter):
        return -self.calculate_dividends_paid(quarter)

    def calculate_net_cash_change(self, quarter):
        return (self.calculate_operating_cash_flow(quarter) + 
                self.calculate_investing_cash_flow(quarter) + 
                self.calculate_financing_cash_flow(quarter))

    def calculate_beginning_cash(self, quarter):
        if quarter == 1:
            return Decimal('12000000')
        return self.calculate_cash(quarter - 1)

    def calculate_ending_cash(self, quarter):
        return self.calculate_beginning_cash(quarter) + self.calculate_net_cash_change(quarter)