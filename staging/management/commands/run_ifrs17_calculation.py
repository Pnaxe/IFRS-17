"""
Django Management Commands for IFRS 17
File: management/commands/run_ifrs17_calculation.py
"""

from django.core.management.base import BaseCommand, CommandError
from staging.models import ValuationPeriod
from staging.services import IFRS17CalculationService
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Run IFRS 17 PAA calculations for a valuation period'

    def add_arguments(self, parser):
        parser.add_argument(
            '--year',
            type=int,
            required=True,
            help='Valuation year (e.g., 2024)'
        )
        parser.add_argument(
            '--quarter',
            type=int,
            required=True,
            help='Valuation quarter (1-4)'
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Force recalculation even if results exist'
        )

    def handle(self, *args, **options):
        year = options['year']
        quarter = options['quarter']
        force = options['force']

        self.stdout.write(f"Running IFRS 17 calculation for Q{quarter} {year}...")

        try:
            # Get valuation period
            period = ValuationPeriod.objects.get(year=year, quarter=quarter)

            # Initialize calculation service
            calc_service = IFRS17CalculationService(period)

            # Run calculation
            results = calc_service.run_full_calculation()

            if results['success']:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"\nCalculation completed successfully!\n"
                        f"Cohorts created: {results['cohorts_created']}\n"
                        f"LIC calculated: {results['lic_calculated']}\n"
                        f"LRC calculated: {results['lrc_calculated']}\n"
                    )
                )

                # Show warnings
                if results.get('warnings'):
                    self.stdout.write(self.style.WARNING("\nWarnings:"))
                    for warning in results['warnings']:
                        self.stdout.write(self.style.WARNING(f"  - {warning}"))

                # Get summary
                summary = calc_service.get_summary_results()
                self.stdout.write("\n" + self.style.SUCCESS("Summary:"))
                self.stdout.write(f"  Total Gross LIC: {summary['lic']['total_gross_lic']:,.2f}")
                self.stdout.write(f"  Total Net LIC: {summary['lic']['total_net_lic']:,.2f}")
                self.stdout.write(f"  Total Net LRC: {summary['lrc']['total_net_lrc']:,.2f}")
                self.stdout.write(
                    f"  Insurance Service Result: {summary['income_statement']['total_insurance_service_result']:,.2f}")

            else:
                self.stdout.write(self.style.ERROR("\nCalculation completed with errors:"))
                for error in results['errors']:
                    self.stdout.write(self.style.ERROR(f"  - {error}"))

        except ValuationPeriod.DoesNotExist:
            raise CommandError(f"Valuation period Q{quarter} {year} not found")
        except Exception as e:
            raise CommandError(f"Error: {str(e)}")





