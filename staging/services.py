"""
IFRS 17 PAA Calculation Service
Main calculation engine for running IFRS 17 valuations
"""

from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from datetime import datetime
import logging

from .models import (
    LineOfBusiness,
    ValuationPeriod,
    IFRS4Balances,
    FinancialRatios,
    Cohort,
    LiabilityForIncurredClaims,
    LiabilityForRemainingCoverage,
    IFRS17IncomeStatement,
    RawDataImport,
    RawContract,
    RawClaim,
    RawPremium,
    Currency,
    BalanceCalculationResult,
    IFRS17CalculationConfig
)

logger = logging.getLogger(__name__)


class IFRS17CalculationService:
    """
    Main service for running IFRS 17 PAA calculations
    Follows aggregate approach similar to Champions Insurance methodology
    """

    def __init__(self, valuation_period):
        self.valuation_period = valuation_period
        self.results = {
            'success': False,
            'cohorts_created': 0,
            'lic_calculated': 0,
            'lrc_calculated': 0,
            'errors': [],
            'warnings': []
        }

    def run_full_calculation(self):
        """
        Execute complete IFRS 17 calculation process
        Steps:
        1. Calculate financial ratios
        2. Create/update cohorts
        3. Calculate LIC
        4. Calculate LRC
        5. Calculate income statement
        
        Uses savepoints to allow partial rollbacks on errors per LoB
        """
        logger.info(f"Starting IFRS 17 calculation for {self.valuation_period}")

        try:
            # Step 1: Get all IFRS 4 balances for the period
            ifrs4_balances = IFRS4Balances.objects.filter(
                valuation_period=self.valuation_period
            ).select_related('line_of_business')

            if not ifrs4_balances.exists():
                raise ValueError(f"No IFRS 4 balances found for period {self.valuation_period}")

            logger.info(f"Found {ifrs4_balances.count()} LoB balances to process")

            # Use atomic transaction with savepoints for error recovery
            with transaction.atomic():
                # Step 2: Calculate financial ratios for each LoB
                self._calculate_financial_ratios(ifrs4_balances)

                # Step 3: Create or update cohorts
                cohorts = self._create_cohorts(ifrs4_balances)

                # Step 4: Calculate LIC for each cohort
                self._calculate_lic(cohorts, ifrs4_balances)

                # Step 5: Calculate LRC for each cohort
                self._calculate_lrc(cohorts, ifrs4_balances)

                # Step 6: Calculate income statement
                self._calculate_income_statement(cohorts, ifrs4_balances)

            self.results['success'] = True
            logger.info("IFRS 17 calculation completed successfully")

        except Exception as e:
            logger.error(f"Error in IFRS 17 calculation: {str(e)}", exc_info=True)
            self.results['errors'].append(str(e))
            # Don't re-raise - allow partial results to be returned

        return self.results

    def _calculate_financial_ratios(self, ifrs4_balances):
        """Calculate financial ratios for profitability assessment"""
        logger.info("Calculating financial ratios...")

        for balance in ifrs4_balances:
            # Use savepoint for each LoB to allow partial rollback
            sid = transaction.savepoint()
            try:
                # Get or create ratio object
                ratio, created = FinancialRatios.objects.get_or_create(
                    ifrs4_balance=balance,
                    defaults={
                        'created_by': balance.created_by,
                    }
                )

                # Calculate ratios
                ratio.calculate_ratios()

                logger.info(
                    f"{balance.line_of_business.code}: "
                    f"Combined Ratio={ratio.combined_ratio:.2f}%, "
                    f"Profitability={ratio.get_profitability_display()}"
                )

                # Warning for onerous contracts
                if ratio.profitability == 'L':
                    self.results['warnings'].append(
                        f"{balance.line_of_business.code} is onerous "
                        f"(Combined Ratio: {ratio.combined_ratio:.2f}%)"
                    )

            except Exception as e:
                # Rollback to savepoint for this LoB
                transaction.savepoint_rollback(sid)
                error_msg = f"Error calculating ratios for {balance.line_of_business.code}: {str(e)}"
                logger.error(error_msg, exc_info=True)
                self.results['errors'].append(error_msg)
            # Savepoint is automatically released when outer transaction commits

    def _create_cohorts(self, ifrs4_balances):
        """Create cohorts based on LoB and profitability"""
        logger.info("Creating/updating cohorts...")
        cohorts = []

        for balance in ifrs4_balances:
            # Use savepoint for each LoB to allow partial rollback
            sid = transaction.savepoint()
            try:
                # Get or create financial ratios if they don't exist
                ratio, ratio_created = FinancialRatios.objects.get_or_create(
                    ifrs4_balance=balance,
                    defaults={
                        'profitability': 'P',  # Default to Profitable
                        'created_by': balance.created_by,
                    }
                )
                
                # Calculate ratios if they were just created or need updating
                if ratio_created or not ratio.calculated_at:
                    ratio.calculate_ratios()
                    ratio.save()

                # Generate cohort code using period and currency
                currency_code = balance.currency.code if balance.currency else None
                cohort_code = Cohort.generate_code(
                    lob_code=balance.line_of_business.code,
                    period=self.valuation_period,
                    profitability=ratio.profitability,
                    currency_code=currency_code
                )

                # Create or get cohort (unique per line_of_business, currency, inception_period, profitability)
                cohort, created = Cohort.objects.get_or_create(
                    line_of_business=balance.line_of_business,
                    currency=balance.currency,
                    inception_period=self.valuation_period,
                    profitability=ratio.profitability,
                    defaults={
                        'code': cohort_code,
                        'created_by': balance.created_by,
                    }
                )

                cohorts.append((cohort, balance))

                if created:
                    self.results['cohorts_created'] += 1
                    logger.info(f"Created cohort: {cohort_code}")

            except Exception as e:
                # Rollback to savepoint for this LoB
                transaction.savepoint_rollback(sid)
                error_msg = f"Error creating cohort for {balance.line_of_business.code}: {str(e)}"
                logger.error(error_msg, exc_info=True)
                self.results['errors'].append(error_msg)
            # Savepoint is automatically released when outer transaction commits

        return cohorts

    def _calculate_lic(self, cohorts, ifrs4_balances):
        """Calculate Liability for Incurred Claims"""
        logger.info("Calculating LIC...")

        for cohort, balance in cohorts:
            # Use savepoint for each cohort to allow partial rollback
            sid = transaction.savepoint()
            try:
                # Get or create LIC record (per currency)
                lic, created = LiabilityForIncurredClaims.objects.get_or_create(
                    valuation_period=self.valuation_period,
                    cohort=cohort,
                    currency=balance.currency,
                    defaults={
                        'created_by': balance.created_by,
                    }
                )

                # Calculate LIC
                lic.calculate_lic(balance)

                self.results['lic_calculated'] += 1

                logger.info(
                    f"LIC for {cohort.code}: "
                    f"Gross={lic.gross_lic_total:,.2f}, "
                    f"Net={lic.net_lic_total:,.2f}"
                )

            except Exception as e:
                # Rollback to savepoint for this cohort
                transaction.savepoint_rollback(sid)
                error_msg = f"Error calculating LIC for {cohort.code}: {str(e)}"
                logger.error(error_msg, exc_info=True)
                self.results['errors'].append(error_msg)
            # Savepoint is automatically released when outer transaction commits

    def _calculate_lrc(self, cohorts, ifrs4_balances):
        """Calculate Liability for Remaining Coverage"""
        logger.info("Calculating LRC...")

        for cohort, balance in cohorts:
            # Use savepoint for each cohort to allow partial rollback
            sid = transaction.savepoint()
            try:
                # Get or create financial ratios if they don't exist
                ratio, ratio_created = FinancialRatios.objects.get_or_create(
                    ifrs4_balance=balance,
                    defaults={
                        'profitability': 'P',  # Default to Profitable
                        'created_by': balance.created_by,
                    }
                )
                
                # Calculate ratios if they were just created or need updating
                if ratio_created or not ratio.calculated_at:
                    ratio.calculate_ratios()
                    ratio.save()

                # Get or create LRC record (per currency)
                lrc, created = LiabilityForRemainingCoverage.objects.get_or_create(
                    valuation_period=self.valuation_period,
                    cohort=cohort,
                    currency=balance.currency,
                    defaults={
                        'created_by': balance.created_by,
                    }
                )

                # Calculate LRC
                lrc.calculate_lrc(balance, ratio)

                self.results['lrc_calculated'] += 1

                logger.info(
                    f"LRC for {cohort.code}: "
                    f"UPR={lrc.gross_upr:,.2f}, "
                    f"DAC={lrc.gross_dac:,.2f}, "
                    f"Loss Component={lrc.gross_loss_component:,.2f}, "
                    f"Net LRC={lrc.net_lrc_total:,.2f}"
                )

                # Warning for loss component
                if lrc.gross_loss_component > 0:
                    self.results['warnings'].append(
                        f"{cohort.code} has loss component of {lrc.gross_loss_component:,.2f}"
                    )

            except Exception as e:
                # Rollback to savepoint for this cohort
                transaction.savepoint_rollback(sid)
                error_msg = f"Error calculating LRC for {cohort.code}: {str(e)}"
                logger.error(error_msg, exc_info=True)
                self.results['errors'].append(error_msg)
            # Savepoint is automatically released when outer transaction commits

    def _calculate_income_statement(self, cohorts, ifrs4_balances):
        """Calculate IFRS 17 Income Statement"""
        logger.info("Calculating income statement...")

        # Get prior period for opening balances
        prior_period = self._get_prior_period()

        for cohort, balance in cohorts:
            # Use savepoint for each cohort to allow partial rollback
            sid = transaction.savepoint()
            try:
                # Get current period LRC and LIC (per currency)
                lrc_closing = LiabilityForRemainingCoverage.objects.get(
                    valuation_period=self.valuation_period,
                    cohort=cohort,
                    currency=balance.currency
                )
                lic_closing = LiabilityForIncurredClaims.objects.get(
                    valuation_period=self.valuation_period,
                    cohort=cohort,
                    currency=balance.currency
                )

                # Get opening balances (or use zero for first period) - per currency
                if prior_period:
                    try:
                        lrc_opening = LiabilityForRemainingCoverage.objects.get(
                            valuation_period=prior_period,
                            cohort=cohort,
                            currency=balance.currency
                        )
                        lic_opening = LiabilityForIncurredClaims.objects.get(
                            valuation_period=prior_period,
                            cohort=cohort,
                            currency=balance.currency
                        )
                    except:
                        # First period for this cohort - use zero opening balances
                        lrc_opening = type('obj', (object,), {
                            'gross_upr': Decimal('0'),
                            'net_lrc_total': Decimal('0')
                        })()
                        lic_opening = type('obj', (object,), {
                            'net_lic_total': Decimal('0')
                        })()
                else:
                    # No prior period - use zero opening balances
                    lrc_opening = type('obj', (object,), {
                        'gross_upr': Decimal('0'),
                        'net_lrc_total': Decimal('0')
                    })()
                    lic_opening = type('obj', (object,), {
                        'net_lic_total': Decimal('0')
                    })()

                # Get or create income statement (per currency)
                income_stmt, created = IFRS17IncomeStatement.objects.get_or_create(
                    valuation_period=self.valuation_period,
                    cohort=cohort,
                    currency=balance.currency,
                    defaults={
                        'created_by': balance.created_by,
                    }
                )

                # Calculate income statement
                income_stmt.calculate_income_statement(
                    balance, lrc_opening, lrc_closing, lic_opening, lic_closing
                )

                logger.info(
                    f"Income for {cohort.code}: "
                    f"Revenue={income_stmt.insurance_revenue:,.2f}, "
                    f"Service Result={income_stmt.insurance_service_result:,.2f}"
                )

            except Exception as e:
                # Rollback to savepoint for this cohort
                transaction.savepoint_rollback(sid)
                error_msg = f"Error calculating income statement for {cohort.code}: {str(e)}"
                logger.error(error_msg, exc_info=True)
                self.results['errors'].append(error_msg)
            # Savepoint is automatically released when outer transaction commits

    def _get_prior_period(self):
        """Get the prior valuation period based on date ranges.
        Returns the most recent period whose end_date is before the current period's start_date.
        """
        current_period_start = self.valuation_period.period_start
        
        # Find the most recent period whose end_date is before the current period's start_date
        prior_period = ValuationPeriod.objects.filter(
            period_end__lt=current_period_start
        ).order_by('-period_end').first()
        
        return prior_period

    def get_summary_results(self):
        """Get summary of calculation results"""
        try:
            # Aggregate LIC
            lic_summary = LiabilityForIncurredClaims.objects.filter(
                valuation_period=self.valuation_period
            ).aggregate(
                total_gross_lic=Sum('gross_lic_total'),
                total_net_lic=Sum('net_lic_total'),
                total_risk_adjustment=Sum('gross_risk_adjustment')
            )

            # Aggregate LRC
            lrc_summary = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=self.valuation_period
            ).aggregate(
                total_gross_upr=Sum('gross_upr'),
                total_gross_dac=Sum('gross_dac'),
                total_loss_component=Sum('gross_loss_component'),
                total_net_lrc=Sum('net_lrc_total')
            )

            # Aggregate Income Statement
            income_summary = IFRS17IncomeStatement.objects.filter(
                valuation_period=self.valuation_period
            ).aggregate(
                total_insurance_revenue=Sum('insurance_revenue'),
                total_insurance_expenses=Sum('total_insurance_service_expenses'),
                total_insurance_service_result=Sum('insurance_service_result')
            )

            return {
                'valuation_period': str(self.valuation_period),
                'lic': lic_summary,
                'lrc': lrc_summary,
                'income_statement': income_summary,
                'calculation_results': self.results
            }

        except Exception as e:
            logger.error(f"Error generating summary: {str(e)}")
            return {'error': str(e)}


class DataImportService:
    """Service for importing IFRS 4 data from various sources"""

    @staticmethod
    def import_from_dict(valuation_period, data_list):
        """
        Import IFRS 4 balances from list of dictionaries

        Expected format:
        [
            {
                'lob_code': 'MOTOR',
                'gross_written_premium': 100000.00,
                'net_written_premium': 90000.00,
                ...
            },
            ...
        ]
        """
        imported = 0
        errors = []

        for data in data_list:
            try:
                # Get LoB
                lob = LineOfBusiness.objects.get(code=data['lob_code'])

                # Create or update IFRS4Balance
                balance, created = IFRS4Balances.objects.update_or_create(
                    valuation_period=valuation_period,
                    line_of_business=lob,
                    defaults={
                        'gross_written_premium': Decimal(str(data.get('gross_written_premium', 0))),
                        # Note: net_written_premium is now a computed property
                        'unearned_premium_reserve_opening': Decimal(str(data.get('unearned_premium_reserve_opening', 0))),
                        'unearned_premium_reserve': Decimal(str(data.get('unearned_premium_reserve', 0))),
                        'deferred_acquisition_costs_opening': Decimal(str(data.get('deferred_acquisition_costs_opening', 0))),
                        'deferred_acquisition_costs': Decimal(str(data.get('deferred_acquisition_costs', 0))),
                        'outstanding_claims_reserve_opening': Decimal(str(data.get('outstanding_claims_reserve_opening', 0))),
                        'outstanding_claims_reserve': Decimal(str(data.get('outstanding_claims_reserve', 0))),
                        'ibnr_reserve_opening': Decimal(str(data.get('ibnr_reserve_opening', 0))),
                        'ibnr_reserve': Decimal(str(data.get('ibnr_reserve', 0))),
                        'claims_paid': Decimal(str(data.get('claims_paid', 0))),
                        # Note: claims_incurred is now a computed property
                        'commission_paid': Decimal(str(data.get('commission_paid', 0))),
                        'commission_income': Decimal(str(data.get('commission_income', 0))),
                        'acquisition_expenses': Decimal(str(data.get('acquisition_expenses', 0))),
                        'attributable_expenses': Decimal(str(data.get('attributable_expenses', 0))),
                        'reinsurance_premium_ceded': Decimal(str(data.get('reinsurance_premium_ceded', 0))),
                        'reinsurance_commission_received': Decimal(str(data.get('reinsurance_commission_received', 0))),
                        'reinsurance_recoveries': Decimal(str(data.get('reinsurance_recoveries', 0))),
                        'data_source': data.get('data_source', 'Manual Import'),
                        'notes': data.get('notes', '')
                    }
                )
                imported += 1

            except Exception as e:
                errors.append(f"Error importing {data.get('lob_code')}: {str(e)}")

        return {
            'imported': imported,
            'errors': errors
        }

    @staticmethod
    def import_from_csv(valuation_period, csv_file_path):
        """Import IFRS 4 balances from CSV file"""
        import csv

        data_list = []

        with open(csv_file_path, 'r') as file:
            reader = csv.DictReader(file)
            for row in reader:
                data_list.append(row)

        return DataImportService.import_from_dict(valuation_period, data_list)


class ReportingService:
    """Service for generating IFRS 17 reports"""

    @staticmethod
    def generate_lic_report(valuation_period):
        """Generate LIC summary report"""
        lic_data = LiabilityForIncurredClaims.objects.filter(
            valuation_period=valuation_period
        ).select_related('cohort', 'cohort__line_of_business')

        report = []
        for lic in lic_data:
            report.append({
                'Cohort': lic.cohort.code,
                'Line of Business': lic.cohort.line_of_business.name,
                'Outstanding Claims': float(lic.gross_ocr),
                'IBNR': float(lic.gross_ibnr),
                'Best Estimate': float(lic.gross_best_estimate),
                'Risk Adjustment': float(lic.gross_risk_adjustment),
                'Gross LIC': float(lic.gross_lic_total),
                'Reinsurance LIC': float(lic.reinsurance_lic_total),
                'Net LIC': float(lic.net_lic_total)
            })

        return report

    @staticmethod
    def generate_lrc_report(valuation_period):
        """Generate LRC summary report"""
        lrc_data = LiabilityForRemainingCoverage.objects.filter(
            valuation_period=valuation_period
        ).select_related('cohort', 'cohort__line_of_business')

        report = []
        for lrc in lrc_data:
            report.append({
                'Cohort': lrc.cohort.code,
                'Line of Business': lrc.cohort.line_of_business.name,
                'UPR': float(lrc.gross_upr),
                'DAC': float(lrc.gross_dac),
                'Loss Component': float(lrc.gross_loss_component),
                'Gross LRC': float(lrc.gross_lrc_total),
                'Reinsurance LRC': float(lrc.reinsurance_lrc_total),
                'Net LRC': float(lrc.net_lrc_total)
            })

        return report

    @staticmethod
    def generate_income_statement_report(valuation_period):
        """Generate IFRS 17 income statement report"""
        income_data = IFRS17IncomeStatement.objects.filter(
            valuation_period=valuation_period
        ).select_related('cohort', 'cohort__line_of_business')

        report = []
        for income in income_data:
            report.append({
                'Cohort': income.cohort.code,
                'Line of Business': income.cohort.line_of_business.name,
                'Insurance Revenue': float(income.insurance_revenue),
                'Incurred Claims': float(income.incurred_claims),
                'Acquisition Costs': float(income.amortization_of_acquisition_costs),
                'Other Expenses': float(income.other_expenses),
                'Total Expenses': float(income.total_insurance_service_expenses),
                'Reinsurance Result': float(income.net_reinsurance_result),
                'Insurance Service Result': float(income.insurance_service_result)
            })

        return report

    @staticmethod
    def generate_financial_ratios_report(valuation_period):
        """Generate financial ratios report"""
        ratios_data = FinancialRatios.objects.filter(
            ifrs4_balance__valuation_period=valuation_period
        ).select_related('ifrs4_balance', 'ifrs4_balance__line_of_business')

        report = []
        for ratio in ratios_data:
            report.append({
                'Line of Business': ratio.ifrs4_balance.line_of_business.name,
                'Loss Ratio %': float(ratio.loss_ratio),
                'Commission Ratio %': float(ratio.commission_ratio),
                'Expense Ratio %': float(ratio.expense_ratio),
                'Combined Ratio %': float(ratio.combined_ratio),
                'Profitability': ratio.get_profitability_display()
            })

        return report

    @staticmethod
    def generate_full_report(valuation_period):
        """Generate complete IFRS 17 report with all components"""
        return {
            'period': str(valuation_period),
            'financial_ratios': ReportingService.generate_financial_ratios_report(valuation_period),
            'lic': ReportingService.generate_lic_report(valuation_period),
            'lrc': ReportingService.generate_lrc_report(valuation_period),
            'income_statement': ReportingService.generate_income_statement_report(valuation_period)
        }


class ValidationService:
    """Service for validating IFRS 17 calculations and data quality"""

    @staticmethod
    def validate_ifrs4_data(valuation_period):
        """Validate IFRS 4 input data"""
        results = []
        passed_count = 0
        warning_count = 0
        failed_count = 0

        balances = IFRS4Balances.objects.filter(valuation_period=valuation_period)

        if not balances.exists():
            return {
                'results': [{
                    'rule_name': 'Data Availability',
                    'status': 'failed',
                    'message': 'No IFRS 4 balances found for this period',
                    'affected_records': 0,
                    'severity': 'high'
                }],
                'summary': {
                    'passed_count': 0,
                    'warning_count': 0,
                    'failed_count': 1,
                    'score': 0
                }
            }

        for balance in balances:
            lob_name = balance.line_of_business.code

            # Check for negative values where not expected
            if balance.gross_written_premium < 0:
                results.append({
                    'rule_name': 'Gross Written Premium Validation',
                    'status': 'failed',
                    'message': f'{lob_name}: Negative GWP (${balance.gross_written_premium:,.2f})',
                    'affected_records': 1,
                    'severity': 'high'
                })
                failed_count += 1
            else:
                results.append({
                    'rule_name': f'{lob_name} - GWP Non-Negative',
                    'status': 'passed',
                    'message': f'Gross Written Premium is valid (${balance.gross_written_premium:,.2f})',
                    'affected_records': 0,
                    'severity': 'low'
                })
                passed_count += 1

            # Validate UPR opening and closing balances
            if balance.unearned_premium_reserve_opening < 0:
                results.append({
                    'rule_name': 'UPR Opening Validation',
                    'status': 'failed',
                    'message': f'{lob_name}: Negative UPR Opening (${balance.unearned_premium_reserve_opening:,.2f})',
                    'affected_records': 1,
                    'severity': 'high'
                })
                failed_count += 1
            
            if balance.unearned_premium_reserve < 0:
                results.append({
                    'rule_name': 'UPR Closing Validation',
                    'status': 'failed',
                    'message': f'{lob_name}: Negative UPR Closing (${balance.unearned_premium_reserve:,.2f})',
                    'affected_records': 1,
                    'severity': 'high'
                })
                failed_count += 1
            else:
                results.append({
                    'rule_name': f'{lob_name} - UPR Closing Non-Negative',
                    'status': 'passed',
                    'message': f'UPR Closing is valid (${balance.unearned_premium_reserve:,.2f})',
                    'affected_records': 0,
                    'severity': 'low'
                })
                passed_count += 1

            # Validate OCR opening and closing balances
            if balance.outstanding_claims_reserve_opening < 0:
                results.append({
                    'rule_name': 'OCR Opening Validation',
                    'status': 'failed',
                    'message': f'{lob_name}: Negative OCR Opening (${balance.outstanding_claims_reserve_opening:,.2f})',
                    'affected_records': 1,
                    'severity': 'high'
                })
                failed_count += 1
                
            if balance.outstanding_claims_reserve < 0:
                results.append({
                    'rule_name': 'OCR Closing Validation',
                    'status': 'failed',
                    'message': f'{lob_name}: Negative OCR Closing (${balance.outstanding_claims_reserve:,.2f})',
                    'affected_records': 1,
                    'severity': 'high'
                })
                failed_count += 1
            
            # Validate IBNR opening and closing balances
            if balance.ibnr_reserve_opening < 0:
                results.append({
                    'rule_name': 'IBNR Opening Validation',
                    'status': 'failed',
                    'message': f'{lob_name}: Negative IBNR Opening (${balance.ibnr_reserve_opening:,.2f})',
                    'affected_records': 1,
                    'severity': 'high'
                })
                failed_count += 1
                
            if balance.ibnr_reserve < 0:
                results.append({
                    'rule_name': 'IBNR Closing Validation',
                    'status': 'failed',
                    'message': f'{lob_name}: Negative IBNR Closing (${balance.ibnr_reserve:,.2f})',
                    'affected_records': 1,
                    'severity': 'high'
                })
                failed_count += 1
            
            # Validate DAC opening and closing balances
            if balance.deferred_acquisition_costs_opening < 0:
                results.append({
                    'rule_name': 'DAC Opening Validation',
                    'status': 'warning',
                    'message': f'{lob_name}: Negative DAC Opening (${balance.deferred_acquisition_costs_opening:,.2f}) - DAC is typically positive',
                    'affected_records': 1,
                    'severity': 'medium'
                })
                warning_count += 1
                
            if balance.deferred_acquisition_costs < 0:
                results.append({
                    'rule_name': 'DAC Closing Validation',
                    'status': 'warning',
                    'message': f'{lob_name}: Negative DAC Closing (${balance.deferred_acquisition_costs:,.2f}) - DAC is typically positive',
                    'affected_records': 1,
                    'severity': 'medium'
                })
                warning_count += 1

            # Check for missing critical data
            if balance.gross_written_premium == 0:
                results.append({
                    'rule_name': 'GWP Completeness',
                    'status': 'warning',
                    'message': f'{lob_name}: Zero GWP - check if LoB is active',
                    'affected_records': 1,
                    'severity': 'medium'
                })
                warning_count += 1

            # Check reasonableness
            if balance.unearned_premium_reserve > balance.gross_written_premium:
                results.append({
                    'rule_name': 'UPR Reasonableness',
                    'status': 'warning',
                    'message': f'{lob_name}: UPR (${balance.unearned_premium_reserve:,.2f}) > GWP (${balance.gross_written_premium:,.2f})',
                    'affected_records': 1,
                    'severity': 'medium'
                })
                warning_count += 1

            # Check NWP vs GWP (using computed property)
            calculated_nwp = balance.net_written_premium
            if calculated_nwp > balance.gross_written_premium:
                results.append({
                    'rule_name': 'Net vs Gross Premium',
                    'status': 'failed',
                    'message': f'{lob_name}: NWP (${calculated_nwp:,.2f}) > GWP (${balance.gross_written_premium:,.2f}) - data inconsistency',
                    'affected_records': 1,
                    'severity': 'high'
                })
                failed_count += 1

            # Check claims ratios (using computed properties)
            if calculated_nwp > 0 and balance.gross_written_premium > 0:
                calculated_claims_incurred = balance.claims_incurred
                # Loss ratio includes reinsurance recoveries: (Claims Incurred - Reinsurance Recoveries) / NWP
                net_claims_incurred = calculated_claims_incurred - balance.reinsurance_recoveries
                loss_ratio = (net_claims_incurred / calculated_nwp) * 100
                if loss_ratio > 200:
                    results.append({
                        'rule_name': 'Loss Ratio Reasonableness',
                        'status': 'warning',
                        'message': f'{lob_name}: Loss ratio {loss_ratio:.1f}% seems unusually high',
                        'affected_records': 1,
                        'severity': 'medium'
                    })
                    warning_count += 1
                else:
                    results.append({
                        'rule_name': f'{lob_name} - Loss Ratio Check',
                        'status': 'passed',
                        'message': f'Loss ratio {loss_ratio:.1f}% is within acceptable range',
                        'affected_records': 0,
                        'severity': 'low'
                    })
                    passed_count += 1

        # Calculate overall score
        total_checks = passed_count + warning_count + failed_count
        score = (passed_count / total_checks * 100) if total_checks > 0 else 0

        return {
            'results': results,
            'summary': {
                'passed_count': passed_count,
                'warning_count': warning_count,
                'failed_count': failed_count,
                'score': score
            }
        }

    @staticmethod
    def reconcile_to_ifrs4(valuation_period):
        """Reconcile IFRS 17 results back to IFRS 4"""
        from decimal import Decimal

        # Get IFRS 4 totals (using closing balances)
        ifrs4_totals = IFRS4Balances.objects.filter(
            valuation_period=valuation_period
        ).aggregate(
            total_upr=Sum('unearned_premium_reserve'),
            total_dac=Sum('deferred_acquisition_costs'),
            total_ocr=Sum('outstanding_claims_reserve'),
            total_ibnr=Sum('ibnr_reserve')
        )

        # Get IFRS 17 totals
        lrc_totals = LiabilityForRemainingCoverage.objects.filter(
            valuation_period=valuation_period
        ).aggregate(
            total_lrc=Sum('gross_lrc_total'),
            total_upr=Sum('gross_upr'),
            total_dac=Sum('gross_dac'),
            total_loss_comp=Sum('gross_loss_component')
        )

        lic_totals = LiabilityForIncurredClaims.objects.filter(
            valuation_period=valuation_period
        ).aggregate(
            total_lic=Sum('gross_lic_total'),
            total_best_estimate=Sum('gross_best_estimate'),
            total_risk_adj=Sum('gross_risk_adjustment')
        )

        # Calculate total IFRS 4 and IFRS 17
        # IFRS 4 total = UPR + OCR + IBNR (DAC is an asset that reduces LRC, so not included in total)
        ifrs4_total = Decimal(str(ifrs4_totals.get('total_upr') or 0)) + \
                      Decimal(str(ifrs4_totals.get('total_ocr') or 0)) + \
                      Decimal(str(ifrs4_totals.get('total_ibnr') or 0))
        
        # Also track DAC separately for reconciliation
        total_dac = Decimal(str(ifrs4_totals.get('total_dac') or 0))

        ifrs17_total = Decimal(str(lrc_totals.get('total_lrc') or 0)) + \
                       Decimal(str(lic_totals.get('total_lic') or 0))

        difference = ifrs17_total - ifrs4_total
        variance_percentage = (difference / ifrs4_total * 100) if ifrs4_total > 0 else Decimal('0')

        # Build summary data
        summary = {
            'ifrs4_total': float(ifrs4_total),
            'ifrs17_total': float(ifrs17_total),
            'total_lic': float(lic_totals.get('total_lic') or 0),
            'total_lrc': float(lrc_totals.get('total_lrc') or 0),
            'difference': float(difference),
            'variance_percentage': float(variance_percentage)
        }

        # Build detailed reconciliation by LoB
        details = []
        balances = IFRS4Balances.objects.filter(
            valuation_period=valuation_period
        ).select_related('line_of_business')

        for balance in balances:
            # Get LRC for this LoB
            lrc_for_lob = LiabilityForRemainingCoverage.objects.filter(
                valuation_period=valuation_period,
                cohort__line_of_business=balance.line_of_business
            ).aggregate(total=Sum('gross_lrc_total'))

            # Get LIC for this LoB
            lic_for_lob = LiabilityForIncurredClaims.objects.filter(
                valuation_period=valuation_period,
                cohort__line_of_business=balance.line_of_business
            ).aggregate(total=Sum('gross_lic_total'))

            # Calculate IFRS 4 balance using closing balances
            ifrs4_balance = Decimal(str(balance.unearned_premium_reserve)) + \
                           Decimal(str(balance.outstanding_claims_reserve)) + \
                           Decimal(str(balance.ibnr_reserve))
            
            # DAC is tracked separately as it's an asset that reduces LRC
            dac_balance = Decimal(str(balance.deferred_acquisition_costs))

            lrc_amount = Decimal(str(lrc_for_lob.get('total') or 0))
            lic_amount = Decimal(str(lic_for_lob.get('total') or 0))
            ifrs17_total_lob = lrc_amount + lic_amount
            lob_difference = ifrs17_total_lob - ifrs4_balance
            lob_variance = (lob_difference / ifrs4_balance * 100) if ifrs4_balance > 0 else Decimal('0')

            details.append({
                'line_of_business': balance.line_of_business,
                'lob_name': balance.line_of_business.name,
                'ifrs4_balance': float(ifrs4_balance),
                'lic_amount': float(lic_amount),
                'lrc_amount': float(lrc_amount),
                'ifrs17_total': float(ifrs17_total_lob),
                'difference': float(lob_difference),
                'variance_percentage': float(lob_variance)
            })

        return {
            'summary': {
                **summary,
                'total_dac': float(total_dac)
            },
            'details': details
        }


# ============================================================================
# RAW DATA PROCESSING SERVICES
# ============================================================================

class RawDataMappingService:
    """
    Service to map raw data fields from admin system to standardized format
    Handles field name variations and data inconsistencies
    """
    
    # Field mapping configurations
    CONTRACT_FIELD_MAPPINGS = {
        'contract_number': ['contract_number', 'contract_id', 'policy_number', 'policy_id', 'contract_no', 'pol_number', 'policy_no', 'polno', 'policy', 'policyno'],
        'line_of_business_code': ['lob_code', 'line_of_business_code', 'lob', 'product_code', 'product_line', 'class_code', 'class', 'branch_code', 'branchcode'],
        'line_of_business_name': ['lob_name', 'line_of_business_name', 'product_name', 'product_line_name', 'class_name', 'classname', 'branch_name', 'branchname'],
        'inception_date': ['inception_date', 'start_date', 'effective_date', 'policy_start', 'from_date', 'fromdate', 'cover_from', 'cover_start', 'policy_from', 'policy_from_date', 'risk_inception', 'commencement_date', 'term_start', 'inceptiondate', 'pol_from_date', 'pol_start_date'],
        'expiry_date': ['expiry_date', 'end_date', 'expiration_date', 'policy_end', 'to_date', 'todate', 'cover_to', 'cover_end', 'policy_to', 'policy_to_date', 'risk_expiry', 'maturity_date', 'term_end', 'expirydate', 'pol_to_date', 'pol_end_date'],
        'issue_date': ['issue_date', 'issue_dt', 'issuance_date', 'policy_issue_date', 'issued_date', 'booking_date', 'entry_date', 'creation_date'],
        'premium_amount': ['premium_amount', 'premium', 'total_premium', 'annual_premium', 'written_premium', 'gwp', 'gross_written_premium', 'gross_premium', 'net_premium', 'basic_premium', 'sum_insured', 'si', 'premium_amt', 'prem_amount', 'prem_amt'],
        'commission_paid': ['commission_paid', 'commission', 'agent_commission', 'broker_commission', 'comm_paid', 'commission_amount', 'comm_amount', 'comm_amt', 'agent_comm', 'broker_comm'],
        'reinsurance_premium_ceded': ['reinsurance_premium_ceded', 'ri_premium_ceded', 'reinsurance_premium', 'ri_premium', 'ceded_premium', 'reinsurance_ceded', 'ri_ceded', 'ri_prem', 'ceded_prem'],
        'reinsurance_commission_received': ['reinsurance_commission_received', 'ri_commission_received', 'reinsurance_commission', 'ri_commission', 'ceded_commission_received', 'ri_comm', 'ri_comm_received', 'ceded_comm'],
        'currency_code': ['currency', 'currency_code', 'curr', 'ccy', 'cur', 'currency_type'],
    }
    
    CLAIM_FIELD_MAPPINGS = {
        'contract_number': ['contract_number', 'contract_id', 'policy_number', 'policy_id', 'contract_no', 'pol_number'],
        'claim_number': ['claim_number', 'claim_id', 'claim_no'],
        'line_of_business_code': ['lob_code', 'line_of_business_code', 'lob', 'product_code'],
        'line_of_business_name': ['lob_name', 'line_of_business_name', 'product_name', 'product_line_name'],
        'claim_date': ['claim_date', 'loss_date', 'occurrence_date', 'incident_date'],
        'reported_date': ['reported_date', 'report_date', 'notification_date'],
        'paid_date': ['paid_date', 'payment_date'],
        'settlement_date': ['settlement_date', 'settled_date', 'close_date'],
        'claim_amount': ['claim_amount', 'claimed_amount', 'loss_amount', 'incurred_amount', 'total_claim', 'amount_claimed'],
        'paid_amount': ['paid_amount', 'claim_paid', 'amount_paid', 'payment_amount'],
        'reserved_amount': ['reserved_amount', 'reserve', 'reserve_amount', 'outstanding', 'outstanding_amount', 'oc', 'ocr'],
        'currency_code': ['currency', 'currency_code', 'curr', 'ccy'],
    }
    
    PREMIUM_FIELD_MAPPINGS = {
        'premium_id': ['premium_id', 'premium_number', 'premium_no', 'transaction_id'],
        'contract_number': ['contract_number', 'contract_id', 'policy_number', 'policy_id', 'contract_no', 'pol_number'],
        'line_of_business_code': ['lob_code', 'line_of_business_code', 'lob', 'product_code'],
        'premium_date': ['premium_date', 'transaction_date', 'payment_date', 'receipt_date'],
        'premium_amount': ['premium_amount', 'premium', 'amount', 'transaction_amount', 'written_premium', 'gwp', 'gross_written_premium'],
        'unearned_premium': ['unearned_premium', 'upr', 'unearned_premium_reserve'],
        'currency_code': ['currency', 'currency_code', 'curr', 'ccy'],
    }
    
    @staticmethod
    def make_json_serializable(value):
        """
        Convert non-JSON-serializable values to JSON-serializable format.
        Handles datetime objects from Excel imports.
        """
        from datetime import datetime, date
        from decimal import Decimal
        
        if value is None:
            return None
        
        try:
            if isinstance(value, datetime):
                return value.isoformat()
            elif isinstance(value, date):
                return value.isoformat()
            elif isinstance(value, Decimal):
                return float(value)
            # Handle objects that might have isoformat method but aren't datetime/date
            elif hasattr(value, 'isoformat') and callable(getattr(value, 'isoformat')):
                # Only call isoformat if it's actually a datetime-like object
                if isinstance(value, (datetime, date)):
                    return value.isoformat()
                else:
                    # For other objects with isoformat, convert to string
                    return str(value)
        except (AttributeError, TypeError, ValueError) as e:
            # If anything goes wrong, just convert to string
            logger.debug(f"Error serializing value {value}: {str(e)}")
            return str(value) if value is not None else None
        
        return value
    
    @classmethod
    def serialize_raw_data(cls, raw_dict):
        """
        Convert all values in a dictionary to JSON-serializable format.
        """
        return {k: cls.make_json_serializable(v) for k, v in raw_dict.items()}
    
    @classmethod
    def map_contract_data(cls, raw_row):
        """
        Map raw contract data to standardized format
        Accepts dictionary with any field names and maps to standard fields
        """
        mapped = {}
        
        # Build list of all possible field names (lowercase) for comparison
        # Filter out None values and ensure names is iterable
        all_field_names = []
        for names in cls.CONTRACT_FIELD_MAPPINGS.values():
            if names and isinstance(names, (list, tuple)):
                all_field_names.extend([n.lower() for n in names if n])
        
        for standard_field, possible_names in cls.CONTRACT_FIELD_MAPPINGS.items():
            value = None
            # Skip if possible_names is None or not iterable
            if not possible_names or not isinstance(possible_names, (list, tuple)):
                mapped[standard_field] = None
                continue
            for name in possible_names:
                # Try exact match (case-insensitive)
                for key in raw_row.keys():
                    if key is not None and key.lower() == name.lower():
                        value = raw_row[key]
                        break
                if value is not None:
                    break
            
            mapped[standard_field] = value
        
        # Store any unmapped fields in raw_data (with JSON-safe values)
        # Skip None keys (empty column headers from Excel)
        unmapped = {k: v for k, v in raw_row.items() 
                   if k is not None and k.lower() not in all_field_names}
        mapped['raw_data'] = cls.serialize_raw_data(unmapped)
        
        return mapped
    
    @classmethod
    def map_claim_data(cls, raw_row):
        """Map raw claim data to standardized format"""
        mapped = {}
        
        # Build list of all possible field names (lowercase) for comparison
        # Filter out None values and ensure names is iterable
        all_field_names = []
        for names in cls.CLAIM_FIELD_MAPPINGS.values():
            if names and isinstance(names, (list, tuple)):
                all_field_names.extend([n.lower() for n in names if n])
        
        for standard_field, possible_names in cls.CLAIM_FIELD_MAPPINGS.items():
            value = None
            # Skip if possible_names is None or not iterable
            if not possible_names or not isinstance(possible_names, (list, tuple)):
                mapped[standard_field] = None
                continue
            for name in possible_names:
                for key in raw_row.keys():
                    if key is not None and key.lower() == name.lower():
                        value = raw_row[key]
                        break
                if value is not None:
                    break
            
            mapped[standard_field] = value
        
        # Store any unmapped fields in raw_data (with JSON-safe values)
        # Skip None keys (empty column headers from Excel)
        unmapped = {k: v for k, v in raw_row.items() 
                   if k is not None and k.lower() not in all_field_names}
        mapped['raw_data'] = cls.serialize_raw_data(unmapped)
        
        return mapped
    
    @classmethod
    def map_premium_data(cls, raw_row):
        """Map raw premium data to standardized format"""
        mapped = {}
        
        # Build list of all possible field names (lowercase) for comparison
        # Filter out None values and ensure names is iterable
        all_field_names = []
        for names in cls.PREMIUM_FIELD_MAPPINGS.values():
            if names and isinstance(names, (list, tuple)):
                all_field_names.extend([n.lower() for n in names if n])
        
        for standard_field, possible_names in cls.PREMIUM_FIELD_MAPPINGS.items():
            value = None
            # Skip if possible_names is None or not iterable
            if not possible_names or not isinstance(possible_names, (list, tuple)):
                mapped[standard_field] = None
                continue
            for name in possible_names:
                for key in raw_row.keys():
                    if key is not None and key.lower() == name.lower():
                        value = raw_row[key]
                        break
                if value is not None:
                    break
            
            mapped[standard_field] = value
        
        # Store any unmapped fields in raw_data (with JSON-safe values)
        # Skip None keys (empty column headers from Excel)
        unmapped = {k: v for k, v in raw_row.items() 
                   if k is not None and k.lower() not in all_field_names}
        mapped['raw_data'] = cls.serialize_raw_data(unmapped)
        
        return mapped


class RawDataAggregationService:
    """
    Service to aggregate raw data and calculate totals for UPR, claims paid, etc.
    Handles inconsistencies by aggregating totals only
    """
    
    @classmethod
    def aggregate_contracts_by_lob(cls, valuation_period=None, currency_code=None):
        """
        Aggregate raw contracts by Line of Business
        Returns totals for written premium, unearned premium, etc.
        """
        from django.db.models import Sum, Q, Count
        from decimal import Decimal
        
        # Start with unprocessed contracts
        queryset = RawContract.objects.filter(is_processed=False)
        
        # Only include contracts from successful imports (COMPLETED status)
        # or contracts without an import link (raw_import is null)
        queryset = queryset.filter(
            Q(raw_import__isnull=True) | 
            Q(raw_import__status='COMPLETED')
        )
        
        if valuation_period:
            # Filter by contracts linked to the valuation period
            queryset = queryset.filter(raw_import__valuation_period=valuation_period)
        
        if currency_code:
            queryset = queryset.filter(currency_code=currency_code)
        
        # Aggregate by LOB
        aggregation = queryset.values('line_of_business_code', 'currency_code').annotate(
            total_contracts=Count('id'),
            total_premium_amount=Sum('premium_amount'),
        )
        
        results = []
        for item in aggregation:
            results.append({
                'line_of_business_code': item['line_of_business_code'] or 'UNKNOWN',
                'currency_code': item['currency_code'] or 'UNKNOWN',
                'total_contracts': item['total_contracts'],
                'total_premium_amount': item['total_premium_amount'] or Decimal('0'),
            })
        
        return results
    
    @classmethod
    def aggregate_claims_by_lob(cls, valuation_period=None, currency_code=None):
        """
        Aggregate raw claims by Line of Business
        Returns totals for claims paid, outstanding, etc.
        """
        from django.db.models import Sum, Q, Count
        from decimal import Decimal
        
        # Start with unprocessed claims
        queryset = RawClaim.objects.filter(is_processed=False)
        
        # Only include claims from successful imports (COMPLETED status)
        # or claims without an import link (raw_import is null)
        queryset = queryset.filter(
            Q(raw_import__isnull=True) | 
            Q(raw_import__status='COMPLETED')
        )
        
        if valuation_period:
            # Filter by claims linked to the valuation period
            queryset = queryset.filter(raw_import__valuation_period=valuation_period)
        
        if currency_code:
            queryset = queryset.filter(currency_code=currency_code)
        
        # Aggregate by LOB
        aggregation = queryset.values('line_of_business_code', 'currency_code').annotate(
            total_claims=Count('id'),
            total_claim_amount=Sum('claim_amount'),
            total_paid_amount=Sum('paid_amount'),
            total_outstanding_amount=Sum('outstanding_amount'),
            total_reserved_amount=Sum('reserved_amount'),
        )
        
        results = []
        for item in aggregation:
            results.append({
                'line_of_business_code': item['line_of_business_code'] or 'UNKNOWN',
                'currency_code': item['currency_code'] or 'UNKNOWN',
                'total_claims': item['total_claims'],
                'total_claim_amount': item['total_claim_amount'] or Decimal('0'),
                'total_paid_amount': item['total_paid_amount'] or Decimal('0'),
                'total_outstanding_amount': item['total_outstanding_amount'] or Decimal('0'),
                'total_reserved_amount': item['total_reserved_amount'] or Decimal('0'),
            })
        
        return results
    
    @classmethod
    def aggregate_premiums_by_lob(cls, valuation_period=None, currency_code=None):
        """
        Aggregate raw premiums by Line of Business
        Returns totals for written premium, unearned premium, etc.
        """
        from django.db.models import Sum, Q, Count
        from decimal import Decimal
        
        # Start with unprocessed premiums
        queryset = RawPremium.objects.filter(is_processed=False)
        
        # Only include premiums from successful imports (COMPLETED status)
        # or premiums without an import link (raw_import is null)
        queryset = queryset.filter(
            Q(raw_import__isnull=True) | 
            Q(raw_import__status='COMPLETED')
        )
        
        if valuation_period:
            # Filter by premiums linked to the valuation period
            queryset = queryset.filter(raw_import__valuation_period=valuation_period)
        
        if currency_code:
            queryset = queryset.filter(currency_code=currency_code)
        
        # Aggregate by LOB
        aggregation = queryset.values('line_of_business_code', 'currency_code').annotate(
            total_premiums=Count('id'),
            total_premium_amount=Sum('premium_amount'),
            total_written_premium=Sum('written_premium'),
            total_unearned_premium=Sum('unearned_premium'),
            total_earned_premium=Sum('earned_premium'),
        )
        
        results = []
        for item in aggregation:
            results.append({
                'line_of_business_code': item['line_of_business_code'] or 'UNKNOWN',
                'currency_code': item['currency_code'] or 'UNKNOWN',
                'total_premiums': item['total_premiums'],
                'total_premium_amount': item['total_premium_amount'] or Decimal('0'),
                'total_written_premium': item['total_written_premium'] or Decimal('0'),
                'total_unearned_premium': item['total_unearned_premium'] or Decimal('0'),
                'total_earned_premium': item['total_earned_premium'] or Decimal('0'),
            })
        
        return results
    
    @classmethod
    def calculate_totals_for_period(cls, valuation_period):
        """
        Calculate aggregated totals (UPR, claims paid) for a valuation period
        Combines data from contracts, claims, and premiums
        """
        from decimal import Decimal
        
        # Get aggregations
        contract_totals = cls.aggregate_contracts_by_lob(valuation_period)
        claim_totals = cls.aggregate_claims_by_lob(valuation_period)
        premium_totals = cls.aggregate_premiums_by_lob(valuation_period)
        
        # Combine by LOB and currency
        combined = {}
        
        # Process contracts
        for item in contract_totals:
            key = (item['line_of_business_code'], item['currency_code'])
            if key not in combined:
                combined[key] = {
                    'line_of_business_code': item['line_of_business_code'],
                    'currency_code': item['currency_code'],
                    'gross_written_premium': Decimal('0'),
                    'unearned_premium_reserve': Decimal('0'),
                    'claims_paid': Decimal('0'),
                    'outstanding_claims_reserve': Decimal('0'),
                }
            combined[key]['gross_written_premium'] += item['total_premium_amount'] or Decimal('0')
        
        # Process premiums
        for item in premium_totals:
            key = (item['line_of_business_code'], item['currency_code'])
            if key not in combined:
                combined[key] = {
                    'line_of_business_code': item['line_of_business_code'],
                    'currency_code': item['currency_code'],
                    'gross_written_premium': Decimal('0'),
                    'unearned_premium_reserve': Decimal('0'),
                    'claims_paid': Decimal('0'),
                    'outstanding_claims_reserve': Decimal('0'),
                }
            combined[key]['gross_written_premium'] += item['total_premium_amount'] or Decimal('0')
            combined[key]['unearned_premium_reserve'] += item['total_unearned_premium'] or Decimal('0')
        
        # Process claims
        for item in claim_totals:
            key = (item['line_of_business_code'], item['currency_code'])
            if key not in combined:
                combined[key] = {
                    'line_of_business_code': item['line_of_business_code'],
                    'currency_code': item['currency_code'],
                    'gross_written_premium': Decimal('0'),
                    'unearned_premium_reserve': Decimal('0'),
                    'claims_paid': Decimal('0'),
                    'outstanding_claims_reserve': Decimal('0'),
                }
            combined[key]['claims_paid'] += item['total_paid_amount'] or Decimal('0')
            combined[key]['outstanding_claims_reserve'] += item['total_outstanding_amount'] or item['total_reserved_amount'] or Decimal('0')
        
        return list(combined.values())
    
    @classmethod
    def create_ifrs4_balances_from_totals(cls, valuation_period, totals, user=None):
        """
        Create IFRS4Balances records from aggregated totals
        """
        created_count = 0
        updated_count = 0
        errors = []
        
        for total in totals:
            try:
                # Get or create Line of Business
                lob_code = total['line_of_business_code']
                if lob_code == 'UNKNOWN':
                    errors.append(f"Skipping record with unknown LOB code")
                    continue
                
                lob, _ = LineOfBusiness.objects.get_or_create(
                    code=lob_code,
                    defaults={
                        'name': lob_code,
                        'zicarp_risk_margin': Decimal('5.00'),
                        'created_by': user,
                    }
                )
                
                # Get or create Currency
                currency_code = total['currency_code']
                currency = None
                if currency_code and currency_code != 'UNKNOWN':
                    try:
                        currency = Currency.objects.get(code=currency_code)
                    except Currency.DoesNotExist:
                        # Create currency if it doesn't exist
                        currency = Currency.objects.create(
                            code=currency_code,
                            name=currency_code,
                            symbol=currency_code,
                            created_by=user,
                        )
                
                # Create or update IFRS4Balance
                balance, created = IFRS4Balances.objects.update_or_create(
                    valuation_period=valuation_period,
                    line_of_business=lob,
                    currency=currency,
                    defaults={
                        'gross_written_premium': total.get('gross_written_premium', Decimal('0')),
                        'unearned_premium_reserve': total.get('unearned_premium_reserve', Decimal('0')),
                        'claims_paid': total.get('claims_paid', Decimal('0')),
                        'outstanding_claims_reserve': total.get('outstanding_claims_reserve', Decimal('0')),
                        'data_source': 'Raw Data Import',
                        'created_by': user,
                        'updated_by': user,
                    }
                )
                
                if created:
                    created_count += 1
                else:
                    updated_count += 1
                    
            except Exception as e:
                errors.append(f"Error creating balance for {total.get('line_of_business_code')}: {str(e)}")
        
        return {
            'created': created_count,
            'updated': updated_count,
            'errors': errors
        }
    
    @classmethod
    def get_contracts_for_period(cls, valuation_period):
        """
        Get contracts that belong to a valuation period via their import session,
        plus contracts from other periods whose dates fall within the period's date range.
        Only includes contracts from successful (COMPLETED) imports.
        
        Includes:
        1. Contracts directly related to the valuation period
        2. Contracts from other periods where inception_date or expiry_date 
           falls within the period's date range (dates must not be null)
        """
        from django.db.models import Q
        
        period_start = valuation_period.period_start
        period_end = valuation_period.period_end
        
        # Base filter: only COMPLETED imports
        base_filter = Q(raw_import__status='COMPLETED')
        
        # Contracts directly related to this period
        direct_relation = Q(
            raw_import__valuation_period=valuation_period
        )
        
        # Contracts from other periods (excluding current period) where dates fall within the period range
        # Check if inception_date or expiry_date falls within the period
        date_within_period = Q(
            raw_import__status='COMPLETED',
            raw_import__valuation_period__isnull=False
        ) & ~Q(
            raw_import__valuation_period=valuation_period
        ) & (
            Q(inception_date__isnull=False, inception_date__gte=period_start, inception_date__lte=period_end) |
            Q(expiry_date__isnull=False, expiry_date__gte=period_start, expiry_date__lte=period_end)
        )
        
        return RawContract.objects.filter(
            base_filter & (direct_relation | date_within_period)
        )
    
    @classmethod
    def get_claims_for_period(cls, valuation_period):
        """
        Get claims that belong to a valuation period via their import session,
        plus claims from other periods whose dates fall within the period's date range.
        Only includes claims from successful (COMPLETED) imports.
        
        Includes:
        1. Claims directly related to the valuation period
        2. Claims from other periods where claim_date falls within 
           the period's date range (claim_date must not be null)
        """
        from django.db.models import Q
        
        period_start = valuation_period.period_start
        period_end = valuation_period.period_end
        
        # Base filter: only COMPLETED imports
        base_filter = Q(raw_import__status='COMPLETED')
        
        # Claims directly related to this period
        direct_relation = Q(
            raw_import__valuation_period=valuation_period
        )
        
        # Claims from other periods (excluding current period) where claim_date falls within the period range
        date_within_period = Q(
            raw_import__status='COMPLETED',
            raw_import__valuation_period__isnull=False
        ) & ~Q(
            raw_import__valuation_period=valuation_period
        ) & Q(
            claim_date__isnull=False,
            claim_date__gte=period_start,
            claim_date__lte=period_end
        )
        
        return RawClaim.objects.filter(
            base_filter & (direct_relation | date_within_period)
        )
    
    @classmethod
    def calculate_balances_for_period(cls, valuation_period, user=None):
        """
        Calculate balance results from raw contracts and claims for a valuation period.
        Creates or updates BalanceCalculationResult records.
        
        UPR = (period_end - inception_date) / coverage_period * total_premium
        OCR = claim_amount - paid_amount
        IBNR = ibnr_percentage * Net Written Premium (GWP - Reinsurance Ceded)
        DAC = dac_percentage * UPR
        
        Args:
            valuation_period: ValuationPeriod instance
            user: User instance for audit fields (created_by, updated_by)
        """
        from django.db.models import Sum, Count, Q
        from decimal import Decimal
        from datetime import date, timedelta
        
        # Get active IFRS17 calculation configuration
        config = IFRS17CalculationConfig.get_active_config()
        ibnr_pct = config.ibnr_percentage / Decimal('100')
        dac_pct = config.dac_percentage / Decimal('100')
        
        # Get contracts and claims for the period
        contracts = cls.get_contracts_for_period(valuation_period)
        claims = cls.get_claims_for_period(valuation_period)
        
        period_end = valuation_period.period_end
        
        # Initialize results dictionary
        results = {}
        
        # Process contracts individually to calculate UPR properly
        for contract in contracts:
            lob_code = contract.line_of_business_code or 'UNKNOWN'
            currency_code = contract.currency_code or 'UNKNOWN'
            key = (lob_code, currency_code)
            
            if key not in results:
                results[key] = {
                    'line_of_business_code': lob_code,
                    'currency_code': currency_code,
                    'gross_written_premium': Decimal('0'),
                    'unearned_premium_reserve': Decimal('0'),
                    'commission_paid': Decimal('0'),
                    'reinsurance_premium_ceded': Decimal('0'),
                    'reinsurance_commission_received': Decimal('0'),
                    'claims_paid': Decimal('0'),
                    'outstanding_claims_reserve': Decimal('0'),
                    'ibnr_reserve': Decimal('0'),
                    'deferred_acquisition_costs': Decimal('0'),
                }
            
            # Add premium to GWP
            premium = contract.premium_amount or Decimal('0')
            results[key]['gross_written_premium'] += premium
            
            # Calculate UPR: (period_end - inception_date) / coverage_period * premium
            if contract.inception_date and contract.expiry_date and premium > 0:
                inception = contract.inception_date
                expiry = contract.expiry_date
                coverage_period = (expiry - inception).days
                
                if coverage_period > 0:
                    # Calculate days from inception to period_end (or expiry if period_end is after expiry)
                    end_date = min(period_end, expiry)
                    days_elapsed = (end_date - inception).days
                    
                    if days_elapsed >= 0:
                        # UPR = remaining days / total days * premium
                        remaining_days = coverage_period - days_elapsed
                        if remaining_days > 0:
                            upr_ratio = Decimal(str(remaining_days)) / Decimal(str(coverage_period))
                            contract_upr = premium * upr_ratio
                            results[key]['unearned_premium_reserve'] += contract_upr.quantize(Decimal('0.01'))
                        # If period_end is after expiry, UPR is 0 (fully earned)
                    # If period_end is before inception, use full premium as UPR
                    elif period_end < inception:
                        results[key]['unearned_premium_reserve'] += premium
                else:
                    # Invalid date range, use full premium as UPR
                    results[key]['unearned_premium_reserve'] += premium
            else:
                # Missing dates, use full premium as UPR (conservative approach)
                results[key]['unearned_premium_reserve'] += premium
            
            # Add other contract fields
            results[key]['commission_paid'] += contract.commission_paid or Decimal('0')
            results[key]['reinsurance_premium_ceded'] += contract.reinsurance_premium_ceded or Decimal('0')
            results[key]['reinsurance_commission_received'] += contract.reinsurance_commission_received or Decimal('0')
        
        # Process claims to calculate OCR properly
        for claim in claims:
            lob_code = claim.line_of_business_code or 'UNKNOWN'
            currency_code = claim.currency_code or 'UNKNOWN'
            key = (lob_code, currency_code)
            
            if key not in results:
                results[key] = {
                    'line_of_business_code': lob_code,
                    'currency_code': currency_code,
                    'gross_written_premium': Decimal('0'),
                    'unearned_premium_reserve': Decimal('0'),
                    'commission_paid': Decimal('0'),
                    'reinsurance_premium_ceded': Decimal('0'),
                    'reinsurance_commission_received': Decimal('0'),
                    'claims_paid': Decimal('0'),
                    'outstanding_claims_reserve': Decimal('0'),
                    'ibnr_reserve': Decimal('0'),
                    'deferred_acquisition_costs': Decimal('0'),
                }
            
            # Calculate outstanding claims: claim_amount - paid_amount
            claim_amount = claim.claim_amount or Decimal('0')
            paid_amount = claim.paid_amount or Decimal('0')
            
            results[key]['claims_paid'] += paid_amount
            # OCR = claim_amount - paid_amount
            outstanding = claim_amount - paid_amount
            if outstanding > 0:
                results[key]['outstanding_claims_reserve'] += outstanding
        
        # Calculate IBNR and DAC based on config percentages
        for key, data in results.items():
            gwp = data['gross_written_premium']
            reinsurance_ceded = data['reinsurance_premium_ceded']
            upr = data['unearned_premium_reserve']
            
            # Net Written Premium = GWP - Reinsurance Premium Ceded
            net_written_premium = gwp - reinsurance_ceded
            
            # IBNR = ibnr_percentage * Net Written Premium
            data['ibnr_reserve'] = (net_written_premium * ibnr_pct).quantize(Decimal('0.01'))
            
            # DAC = dac_percentage * UPR
            data['deferred_acquisition_costs'] = (upr * dac_pct).quantize(Decimal('0.01'))
        
        # Create or update BalanceCalculationResult records
        created_count = 0
        updated_count = 0
        errors = []
        
        for key, data in results.items():
            try:
                # Get or create Line of Business
                lob_code = data['line_of_business_code']
                if lob_code == 'UNKNOWN':
                    continue
                
                lob_defaults = {'name': lob_code, 'zicarp_risk_margin': Decimal('5.00')}
                if user:
                    lob_defaults['created_by'] = user
                lob, _ = LineOfBusiness.objects.get_or_create(
                    code=lob_code,
                    defaults=lob_defaults
                )
                
                # Get or create Currency
                currency_code = data['currency_code']
                currency = None
                if currency_code and currency_code != 'UNKNOWN':
                    currency_defaults = {'name': currency_code, 'symbol': currency_code}
                    if user:
                        currency_defaults['created_by'] = user
                    currency, _ = Currency.objects.get_or_create(
                        code=currency_code,
                        defaults=currency_defaults
                    )
                
                # Get opening balances from closing balances of the previous period
                # Opening balances = Closing balances of the immediately preceding period
                previous_period = ValuationPeriod.objects.filter(
                    period_end__lt=valuation_period.period_start
                ).order_by('-period_end').first()
                
                # Initialize opening balances to zero (for first period or if no previous period)
                opening_upr = Decimal('0')
                opening_dac = Decimal('0')
                opening_ocr = Decimal('0')
                opening_ibnr = Decimal('0')


                print('previous period', previous_period)
                
                # If previous period exists, get its closing balances as opening balances
                if previous_period:
                    # Check what balances exist in previous period
                    prev_balances = IFRS4Balances.objects.filter(
                        valuation_period=previous_period
                    )
                    print(f"Previous period: {previous_period}")
                    print(f"Previous period balances count: {prev_balances.count()}")
                    for pb in prev_balances:
                        print(f"  - LOB: {pb.line_of_business.code}, Currency: {pb.currency.code if pb.currency else 'None'}")
                    
                    print(f"Looking for - LOB: {lob.code}, Currency: {currency.code if currency else 'None'}")
                    
                    # Try to find matching balance by code instead of object
                    # Build query based on whether currency exists
                    query = {
                        'valuation_period': previous_period,
                        'line_of_business__code': lob.code,
                    }
                    if currency:
                        query['currency__code'] = currency.code
                    else:
                        query['currency__isnull'] = True
                    
                    try:
                        prev_balance = IFRS4Balances.objects.get(**query)
                        print(f"Found previous balance! UPR: {prev_balance.unearned_premium_reserve}")
                        # Opening balances = Previous period's closing balances
                        opening_upr = prev_balance.unearned_premium_reserve or Decimal('0')
                        opening_dac = prev_balance.deferred_acquisition_costs or Decimal('0')
                        opening_ocr = prev_balance.outstanding_claims_reserve or Decimal('0')
                        opening_ibnr = prev_balance.ibnr_reserve or Decimal('0')
                    except IFRS4Balances.DoesNotExist:
                        print(f"No matching balance found for LOB {lob.code} and Currency {currency.code if currency else 'None'}")
                        # Previous period exists but no balance calculation for this LOB/Currency
                        # Opening balances remain zero
                        pass
                    except IFRS4Balances.MultipleObjectsReturned:
                        # If multiple found, take the first one
                        prev_balance = IFRS4Balances.objects.filter(**query).first()
                        if prev_balance:
                            print(f"Multiple found, using first. UPR: {prev_balance.unearned_premium_reserve}")
                            opening_upr = prev_balance.unearned_premium_reserve or Decimal('0')
                            opening_dac = prev_balance.deferred_acquisition_costs or Decimal('0')
                            opening_ocr = prev_balance.outstanding_claims_reserve or Decimal('0')
                            opening_ibnr = prev_balance.ibnr_reserve or Decimal('0')
                print(f"opening_upr: {opening_upr}")
                print(f"opening_dac: {opening_dac}")
                print(f"opening_ocr: {opening_ocr}")
                print(f"opening_ibnr: {opening_ibnr}")
                # Create or update BalanceCalculationResult (opening balances now come from IFRS4Balances)
                defaults = {
                    'gross_written_premium': data['gross_written_premium'],
                    'unearned_premium_reserve_opening': opening_upr,
                    'unearned_premium_reserve': data['unearned_premium_reserve'],
                    'deferred_acquisition_costs_opening': opening_dac,
                    'deferred_acquisition_costs': data['deferred_acquisition_costs'],
                    'outstanding_claims_reserve_opening': opening_ocr,
                    'outstanding_claims_reserve': data['outstanding_claims_reserve'],
                    'ibnr_reserve_opening': opening_ibnr,
                    'ibnr_reserve': data['ibnr_reserve'],
                    'commission_paid': data['commission_paid'],
                    'reinsurance_premium_ceded': data['reinsurance_premium_ceded'],
                    'reinsurance_commission_received': data['reinsurance_commission_received'],
                    'claims_paid': data['claims_paid'],
                }
                
                # Add user to defaults if provided
                if user:
                    defaults['created_by'] = user
                    defaults['updated_by'] = user
                
                result, created = BalanceCalculationResult.objects.update_or_create(
                    valuation_period=valuation_period,
                    line_of_business=lob,
                    currency=currency,
                    defaults=defaults
                )
                
                # If updating, also update the updated_by field
                if not created and user:
                    result.updated_by = user
                    result.save(update_fields=['updated_by'])
                
                if created:
                    created_count += 1
                else:
                    updated_count += 1
                    
            except Exception as e:
                errors.append(f"Error creating balance calculation for {key}: {str(e)}")
                logger.error(f"Error creating balance calculation: {str(e)}")
        
        return {
            'created': created_count,
            'updated': updated_count,
            'errors': errors,
            'contract_count': contracts.count(),
            'claim_count': claims.count()
        }


class RawDataImportService:
    """
    Service to import raw data from CSV/Excel files
    """
    
    @staticmethod
    def calculate_unearned_premium(premium_amount, inception_date, expiry_date, valuation_date=None):
        """
        Calculate unearned premium based on dates and premium amount
        
        Formula: UPR = Premium Amount * (Days Remaining / Total Days)
        
        Args:
            premium_amount: Total premium amount
            inception_date: Policy inception date
            expiry_date: Policy expiry date
            valuation_date: Valuation date (defaults to today)
        
        Returns:
            Decimal: Calculated unearned premium
        """
        from decimal import Decimal
        from datetime import date
        
        if not premium_amount or premium_amount <= 0:
            return Decimal('0')
        
        if not inception_date or not expiry_date:
            return Decimal('0')
        
        if valuation_date is None:
            valuation_date = date.today()
        
        # If policy hasn't started yet, all premium is unearned
        if valuation_date < inception_date:
            return Decimal(str(premium_amount))
        
        # If policy has expired, no unearned premium
        if valuation_date >= expiry_date:
            return Decimal('0')
        
        # Calculate total days in policy period
        total_days = (expiry_date - inception_date).days
        if total_days <= 0:
            return Decimal('0')
        
        # Calculate days remaining
        days_remaining = (expiry_date - valuation_date).days
        if days_remaining <= 0:
            return Decimal('0')
        
        # Calculate unearned premium proportion
        unearned_ratio = Decimal(str(days_remaining)) / Decimal(str(total_days))
        unearned_premium = Decimal(str(premium_amount)) * unearned_ratio
        
        return unearned_premium.quantize(Decimal('0.01'))
    
    @classmethod
    def import_raw_contracts(cls, file_path, user, raw_import=None, progress_callback=None):
        """
        Import raw contracts from CSV/Excel file.
        Uses database transaction - if import fails, all data is rolled back.
        
        Args:
            file_path: Path to the file to import
            user: User performing the import
            raw_import: RawDataImport instance (optional)
            progress_callback: Callback function(imported_count, errors_list) called periodically
        """
        import csv
        import tablib
        from decimal import Decimal, InvalidOperation
        from datetime import datetime, date, timedelta
        
        errors = []
        imported = 0
        PROGRESS_UPDATE_INTERVAL = 10  # Update progress every 10 records
        
        # Determine file type and read rows
        try:
            if file_path.endswith('.csv'):
                with open(file_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    rows = list(reader)
            else:
                # Excel file
                with open(file_path, 'rb') as f:
                    dataset = tablib.Dataset().load(f.read(), format='xlsx')
                    if not dataset.headers:
                        return {'imported': 0, 'errors': ['File has no headers']}
                    # Convert rows to dictionaries, handling various data types from Excel
                    rows = []
                    for row in dataset:
                        row_dict = {}
                        for i, header in enumerate(dataset.headers):
                            if header is None:
                                continue
                            value = row[i] if i < len(row) else None
                            # Convert Excel date numbers or other types to proper format
                            if value is not None:
                                # Handle Excel date serial numbers (if any)
                                if isinstance(value, (int, float)) and value > 25569:  # Excel epoch starts at 1900-01-01
                                    try:
                                        # This might be an Excel date serial number
                                        excel_epoch = datetime(1899, 12, 30)
                                        value = excel_epoch + timedelta(days=int(value))
                                        value = value.date() if isinstance(value, datetime) else value
                                    except (ValueError, OverflowError, OSError):
                                        pass
                            row_dict[header] = value
                        rows.append(row_dict)
        except Exception as e:
            return {'imported': 0, 'errors': [f'Failed to read file: {str(e)}']}
        
        # Use transaction to ensure atomicity - rollback on failure
        # Use bulk_create to avoid triggering signals that cause database connection issues
        from django.utils import timezone
        
        try:
            with transaction.atomic():
                contracts_to_create = []
                now = timezone.now()
                
                for row_num, row in enumerate(rows, start=2):  # Start at 2 (header is row 1)
                    try:
                        # Map raw data to standard format
                        mapped = RawDataMappingService.map_contract_data(row)
                        
                        # Create RawContract instance (not saved yet)
                        # Map policy_number to contract_number if contract_number not found
                        contract_number = mapped.get('contract_number') or mapped.get('policy_number') or ''
                        # Create instance without raw_import to avoid database routing issues
                        raw_contract = RawContract(
                            contract_number=contract_number,
                            line_of_business_code=mapped.get('line_of_business_code', ''),
                            line_of_business_name=mapped.get('line_of_business_name', ''),
                            currency_code=mapped.get('currency_code', ''),
                            raw_data=mapped.get('raw_data', {}),
                            created_by=user,
                            updated_by=user,
                            created_at=now,  # Set manually for bulk_create
                            updated_at=now,  # Set manually for bulk_create
                            import_date=now,  # Set manually for bulk_create
                        )
                        # Set raw_import_id directly using __dict__ to bypass Django's foreign key validation
                        if raw_import and raw_import.pk:
                            raw_contract.__dict__['raw_import_id'] = raw_import.pk
                        
                        # Parse dates
                        for date_field in ['inception_date', 'expiry_date', 'issue_date']:
                            date_str = mapped.get(date_field)
                            if date_str:
                                try:
                                    if isinstance(date_str, str):
                                        # Try different date formats
                                        for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%Y/%m/%d']:
                                            try:
                                                setattr(raw_contract, date_field, datetime.strptime(date_str, fmt).date())
                                                break
                                            except ValueError:
                                                continue
                                    elif isinstance(date_str, (datetime, date)):
                                        # Handle datetime/date objects from Excel
                                        if isinstance(date_str, datetime):
                                            setattr(raw_contract, date_field, date_str.date())
                                        else:
                                            setattr(raw_contract, date_field, date_str)
                                    elif hasattr(date_str, 'date'):
                                        # Handle objects with date() method
                                        setattr(raw_contract, date_field, date_str.date())
                                    else:
                                        # Try to convert to string and parse
                                        try:
                                            date_str_converted = str(date_str)
                                            for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%Y/%m/%d']:
                                                try:
                                                    setattr(raw_contract, date_field, datetime.strptime(date_str_converted, fmt).date())
                                                    break
                                                except ValueError:
                                                    continue
                                        except Exception:
                                            pass
                                except Exception as e:
                                    # Log the error but continue processing
                                    logger.debug(f"Error parsing {date_field}: {str(e)}")
                                    pass
                        
                        # Parse amounts
                        for amount_field in ['premium_amount', 'commission_paid', 'reinsurance_premium_ceded', 'reinsurance_commission_received']:
                            amount_str = mapped.get(amount_field)
                            if amount_str:
                                try:
                                    if isinstance(amount_str, (int, float)):
                                        setattr(raw_contract, amount_field, Decimal(str(amount_str)))
                                    elif isinstance(amount_str, str):
                                        # Remove currency symbols and commas
                                        cleaned = amount_str.replace(',', '').replace('$', '').replace('€', '').replace('£', '').strip()
                                        if cleaned:
                                            setattr(raw_contract, amount_field, Decimal(cleaned))
                                except (InvalidOperation, ValueError):
                                    pass
                        
                        contracts_to_create.append(raw_contract)
                        imported += 1
                        
                        # Update progress periodically
                        if progress_callback and imported % PROGRESS_UPDATE_INTERVAL == 0:
                            try:
                                progress_callback(imported, errors)
                            except Exception as e:
                                logger.warning(f"Progress callback failed: {str(e)}")
                    
                    except Exception as e:
                        errors.append(f"Row {row_num}: {str(e)}")
                        # Update progress on errors too
                        if progress_callback and len(errors) % PROGRESS_UPDATE_INTERVAL == 0:
                            try:
                                progress_callback(imported, errors)
                            except Exception as e:
                                logger.warning(f"Progress callback failed: {str(e)}")
                
                # Bulk create all contracts at once (bypasses signals)
                if contracts_to_create:
                    RawContract.objects.bulk_create(contracts_to_create, ignore_conflicts=False)
                
                # Final progress update before returning
                if progress_callback:
                    try:
                        progress_callback(imported, errors)
                    except Exception as e:
                        logger.warning(f"Final progress callback failed: {str(e)}")
                
        except Exception as e:
            # Unexpected error - transaction rolled back
            return {'imported': 0, 'errors': [f'Import failed: {str(e)}']}
        
        # Return results - partial import allowed (valid rows imported, invalid rows skipped)
        return {'imported': imported, 'errors': errors}
    
    @classmethod
    def import_raw_claims(cls, file_path, user, raw_import=None, progress_callback=None):
        """
        Import raw claims from CSV/Excel file.
        Uses database transaction - if import fails, all data is rolled back.
        
        Args:
            file_path: Path to the file to import
            user: User performing the import
            raw_import: RawDataImport instance (optional)
            progress_callback: Callback function(imported_count, errors_list) called periodically
        """
        import csv
        import tablib
        from decimal import Decimal, InvalidOperation
        from datetime import datetime, date
        
        errors = []
        imported = 0
        PROGRESS_UPDATE_INTERVAL = 10  # Update progress every 10 records
        
        # Determine file type and read rows
        try:
            if file_path.endswith('.csv'):
                with open(file_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    rows = list(reader)
            else:
                # Excel file
                with open(file_path, 'rb') as f:
                    dataset = tablib.Dataset().load(f.read(), format='xlsx')
                    if not dataset.headers:
                        return {'imported': 0, 'errors': ['File has no headers']}
                    # Convert rows to dictionaries, handling various data types from Excel
                    rows = []
                    for row in dataset:
                        row_dict = {}
                        for i, header in enumerate(dataset.headers):
                            if header is None:
                                continue
                            value = row[i] if i < len(row) else None
                            # Convert Excel date numbers or other types to proper format
                            if value is not None:
                                # Handle Excel date serial numbers (if any)
                                if isinstance(value, (int, float)) and value > 25569:  # Excel epoch starts at 1900-01-01
                                    try:
                                        # This might be an Excel date serial number
                                        from datetime import timedelta
                                        excel_epoch = datetime(1899, 12, 30)
                                        value = excel_epoch + timedelta(days=int(value))
                                        value = value.date() if isinstance(value, datetime) else value
                                    except (ValueError, OverflowError, OSError):
                                        pass
                            row_dict[header] = value
                        rows.append(row_dict)
        except Exception as e:
            return {'imported': 0, 'errors': [f'Failed to read file: {str(e)}']}
        
        # Use transaction to ensure atomicity - rollback on failure
        # Use bulk_create to avoid triggering signals that cause database connection issues
        from django.utils import timezone
        
        try:
            with transaction.atomic():
                claims_to_create = []
                now = timezone.now()
                
                for row_num, row in enumerate(rows, start=2):
                    try:
                        # Map raw data to standard format
                        mapped = RawDataMappingService.map_claim_data(row)
                        
                        # Create RawClaim instance (not saved yet)
                        # Map policy_number to contract_number if contract_number not found
                        contract_number = mapped.get('contract_number') or mapped.get('policy_number') or ''
                        # Create instance without raw_import to avoid database routing issues
                        raw_claim = RawClaim(
                            claim_number=mapped.get('claim_number') or f"UNKNOWN_{row_num}",
                            contract_number=contract_number,
                            line_of_business_code=mapped.get('line_of_business_code', ''),
                            line_of_business_name=mapped.get('line_of_business_name', ''),
                            currency_code=mapped.get('currency_code', ''),
                            raw_data=mapped.get('raw_data', {}),
                            created_by=user,
                            updated_by=user,
                            created_at=now,  # Set manually for bulk_create
                            updated_at=now,  # Set manually for bulk_create
                            import_date=now,  # Set manually for bulk_create
                        )
                        # Set raw_import_id directly using __dict__ to bypass Django's foreign key validation
                        if raw_import and raw_import.pk:
                            raw_claim.__dict__['raw_import_id'] = raw_import.pk
                        
                        # Parse dates
                        for date_field in ['claim_date', 'reported_date', 'paid_date', 'settlement_date']:
                            date_str = mapped.get(date_field)
                            if date_str:
                                try:
                                    if isinstance(date_str, str):
                                        for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%Y/%m/%d']:
                                            try:
                                                setattr(raw_claim, date_field, datetime.strptime(date_str, fmt).date())
                                                break
                                            except ValueError:
                                                continue
                                    elif isinstance(date_str, (datetime, date)):
                                        # Handle datetime/date objects from Excel
                                        if isinstance(date_str, datetime):
                                            setattr(raw_claim, date_field, date_str.date())
                                        else:
                                            setattr(raw_claim, date_field, date_str)
                                    elif hasattr(date_str, 'date'):
                                        # Handle objects with date() method
                                        setattr(raw_claim, date_field, date_str.date())
                                    else:
                                        # Try to convert to string and parse
                                        try:
                                            date_str_converted = str(date_str)
                                            for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%Y/%m/%d']:
                                                try:
                                                    setattr(raw_claim, date_field, datetime.strptime(date_str_converted, fmt).date())
                                                    break
                                                except ValueError:
                                                    continue
                                        except Exception:
                                            pass
                                except Exception as e:
                                    # Log the error but continue processing
                                    logger.debug(f"Error parsing {date_field}: {str(e)}")
                                    pass
                        
                        # Parse amounts (excluding outstanding_amount - will be calculated)
                        for amount_field in ['claim_amount', 'paid_amount', 'reserved_amount']:
                            amount_str = mapped.get(amount_field)
                            if amount_str:
                                try:
                                    if isinstance(amount_str, (int, float)):
                                        setattr(raw_claim, amount_field, Decimal(str(amount_str)))
                                    elif isinstance(amount_str, str):
                                        cleaned = amount_str.replace(',', '').replace('$', '').replace('€', '').replace('£', '').strip()
                                        if cleaned:
                                            setattr(raw_claim, amount_field, Decimal(cleaned))
                                except (InvalidOperation, ValueError):
                                    pass
                        
                        claims_to_create.append(raw_claim)
                        imported += 1
                        
                        # Update progress periodically
                        if progress_callback and imported % PROGRESS_UPDATE_INTERVAL == 0:
                            try:
                                progress_callback(imported, errors)
                            except Exception as e:
                                logger.warning(f"Progress callback failed: {str(e)}")
                    
                    except Exception as e:
                        errors.append(f"Row {row_num}: {str(e)}")
                        # Update progress on errors too
                        if progress_callback and len(errors) % PROGRESS_UPDATE_INTERVAL == 0:
                            try:
                                progress_callback(imported, errors)
                            except Exception as e:
                                logger.warning(f"Progress callback failed: {str(e)}")
                
                # Bulk create all claims at once (bypasses signals)
                if claims_to_create:
                    RawClaim.objects.bulk_create(claims_to_create, ignore_conflicts=False)
                
                # Final progress update before returning
                if progress_callback:
                    try:
                        progress_callback(imported, errors)
                    except Exception as e:
                        logger.warning(f"Final progress callback failed: {str(e)}")
                
        except Exception as e:
            # Unexpected error - transaction rolled back
            return {'imported': 0, 'errors': [f'Import failed: {str(e)}']}
        
        # Return results - partial import allowed (valid rows imported, invalid rows skipped)
        return {'imported': imported, 'errors': errors}
    
    @classmethod
    def import_raw_premiums(cls, file_path, user, raw_import=None):
        """
        Import raw premiums from CSV/Excel file.
        Uses database transaction - if import fails, all data is rolled back.
        """
        import csv
        import tablib
        from decimal import Decimal, InvalidOperation
        from datetime import datetime, date, timedelta
        
        errors = []
        imported = 0
        
        # Determine file type and read rows
        try:
            if file_path.endswith('.csv'):
                with open(file_path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    rows = list(reader)
            else:
                # Excel file
                with open(file_path, 'rb') as f:
                    dataset = tablib.Dataset().load(f.read(), format='xlsx')
                    if not dataset.headers:
                        return {'imported': 0, 'errors': ['File has no headers']}
                    # Convert rows to dictionaries, handling various data types from Excel
                    rows = []
                    for row in dataset:
                        row_dict = {}
                        for i, header in enumerate(dataset.headers):
                            if header is None:
                                continue
                            value = row[i] if i < len(row) else None
                            # Convert Excel date numbers or other types to proper format
                            if value is not None:
                                # Handle Excel date serial numbers (if any)
                                if isinstance(value, (int, float)) and value > 25569:  # Excel epoch starts at 1900-01-01
                                    try:
                                        # This might be an Excel date serial number
                                        excel_epoch = datetime(1899, 12, 30)
                                        value = excel_epoch + timedelta(days=int(value))
                                        value = value.date() if isinstance(value, datetime) else value
                                    except (ValueError, OverflowError, OSError):
                                        pass
                            row_dict[header] = value
                        rows.append(row_dict)
        except Exception as e:
            return {'imported': 0, 'errors': [f'Failed to read file: {str(e)}']}
        
        # Use transaction to ensure atomicity - rollback on failure
        try:
            with transaction.atomic():
                for row_num, row in enumerate(rows, start=2):
                    # Use savepoint for each row so one failure doesn't break the entire transaction
                    try:
                        with transaction.atomic():
                            # Map raw data to standard format
                            mapped = RawDataMappingService.map_premium_data(row)
                            
                            # Create RawPremium
                            # Map policy_number to contract_number if contract_number not found
                            contract_number = mapped.get('contract_number') or mapped.get('policy_number') or ''
                            # Create instance without raw_import to avoid database routing issues
                            raw_premium = RawPremium(
                                premium_id=mapped.get('premium_id') or f"UNKNOWN_{row_num}",
                                contract_number=contract_number,
                                line_of_business_code=mapped.get('line_of_business_code', ''),
                                line_of_business_name=mapped.get('line_of_business_name', ''),
                                currency_code=mapped.get('currency_code', ''),
                                raw_data=mapped.get('raw_data', {}),
                                created_by=user,
                            )
                            # Set raw_import_id directly using __dict__ to bypass Django's foreign key validation
                            if raw_import and raw_import.pk:
                                raw_premium.__dict__['raw_import_id'] = raw_import.pk
                            
                            # Parse dates
                            for date_field in ['premium_date', 'due_date', 'received_date']:
                                date_str = mapped.get(date_field)
                                if date_str:
                                    try:
                                        if isinstance(date_str, str):
                                            # Try different date formats
                                            for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%Y/%m/%d']:
                                                try:
                                                    setattr(raw_premium, date_field, datetime.strptime(date_str, fmt).date())
                                                    break
                                                except ValueError:
                                                    continue
                                        elif isinstance(date_str, (datetime, date)):
                                            # Handle datetime/date objects from Excel
                                            if isinstance(date_str, datetime):
                                                setattr(raw_premium, date_field, date_str.date())
                                            else:
                                                setattr(raw_premium, date_field, date_str)
                                        elif hasattr(date_str, 'date'):
                                            # Handle objects with date() method
                                            setattr(raw_premium, date_field, date_str.date())
                                        else:
                                            # Try to convert to string and parse
                                            try:
                                                date_str_converted = str(date_str)
                                                for fmt in ['%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%Y/%m/%d']:
                                                    try:
                                                        setattr(raw_premium, date_field, datetime.strptime(date_str_converted, fmt).date())
                                                        break
                                                    except ValueError:
                                                        continue
                                            except Exception:
                                                pass
                                    except Exception as e:
                                        # Log the error but continue processing
                                        logger.debug(f"Error parsing {date_field}: {str(e)}")
                                        pass
                            
                            # Parse amounts (excluding unearned_premium and earned_premium - will be calculated)
                            for amount_field in ['premium_amount']:
                                amount_str = mapped.get(amount_field)
                                if amount_str:
                                    try:
                                        if isinstance(amount_str, (int, float)):
                                            setattr(raw_premium, amount_field, Decimal(str(amount_str)))
                                        elif isinstance(amount_str, str):
                                            cleaned = amount_str.replace(',', '').replace('$', '').replace('€', '').replace('£', '').strip()
                                            if cleaned:
                                                setattr(raw_premium, amount_field, Decimal(cleaned))
                                    except (InvalidOperation, ValueError):
                                        pass
                            
                            # Calculate unearned premium
                            # For premiums, try to get contract dates if available, otherwise use premium_date
                            premium_amount = raw_premium.premium_amount
                            
                            if premium_amount and raw_premium.premium_date:
                                # Try to find related contract for dates
                                from staging.models import RawContract
                                contract = None
                                if raw_premium.contract_number:
                                    contract = RawContract.objects.filter(
                                        contract_number=raw_premium.contract_number
                                    ).first()
                                
                                if contract and contract.inception_date and contract.expiry_date:
                                    # Use contract dates
                                    calculated_upr = cls.calculate_unearned_premium(
                                        premium_amount,
                                        contract.inception_date,
                                        contract.expiry_date,
                                        raw_premium.premium_date
                                    )
                                    raw_premium.unearned_premium = calculated_upr
                                elif mapped.get('unearned_premium'):
                                    # Fallback: use provided value
                                    try:
                                        upr_str = mapped.get('unearned_premium')
                                        if isinstance(upr_str, (int, float)):
                                            raw_premium.unearned_premium = Decimal(str(upr_str))
                                        elif isinstance(upr_str, str):
                                            cleaned = upr_str.replace(',', '').replace('$', '').replace('€', '').replace('£', '').strip()
                                            if cleaned:
                                                raw_premium.unearned_premium = Decimal(cleaned)
                                    except (InvalidOperation, ValueError):
                                        pass
                            elif mapped.get('unearned_premium'):
                                # Fallback: use provided value if calculation not possible
                                try:
                                    upr_str = mapped.get('unearned_premium')
                                    if isinstance(upr_str, (int, float)):
                                        raw_premium.unearned_premium = Decimal(str(upr_str))
                                    elif isinstance(upr_str, str):
                                        cleaned = upr_str.replace(',', '').replace('$', '').replace('€', '').replace('£', '').strip()
                                        if cleaned:
                                            raw_premium.unearned_premium = Decimal(cleaned)
                                except (InvalidOperation, ValueError):
                                    pass
                            
                            raw_premium.save()
                            imported += 1
                        
                    except Exception as e:
                        errors.append(f"Row {row_num}: {str(e)}")
                    
        except Exception as e:
            # Unexpected error - transaction rolled back
            return {'imported': 0, 'errors': [f'Import failed: {str(e)}']}
        
        # Return results - partial import allowed (valid rows imported, invalid rows skipped)
        return {'imported': imported, 'errors': errors}