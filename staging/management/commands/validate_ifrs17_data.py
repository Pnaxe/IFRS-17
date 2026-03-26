"""
File: management/commands/validate_ifrs17_data.py
"""

from django.core.management.base import BaseCommand, CommandError
from staging.models import ValuationPeriod
from staging.services import ValidationService


class Command(BaseCommand):
    help = 'Validate IFRS 4 data and IFRS 17 calculations'

    def add_arguments(self, parser):
        parser.add_argument(
            '--year',
            type=int,
            required=True,
            help='Valuation year'
        )
        parser.add_argument(
            '--quarter',
            type=int,
            required=True,
            help='Valuation quarter (1-4)'
        )
        parser.add_argument(
            '--reconcile',
            action='store_true',
            help='Show IFRS 4 to IFRS 17 reconciliation'
        )

    def handle(self, *args, **options):
        year = options['year']
        quarter = options['quarter']
        reconcile = options['reconcile']

        try:
            # Get valuation period
            period = ValuationPeriod.objects.get(year=year, quarter=quarter)

            self.stdout.write(f"Validating data for {period}...\n")

            # Validate data
            validation = ValidationService.validate_ifrs4_data(period)

            if validation['is_valid']:
                self.stdout.write(self.style.SUCCESS("✓ Data validation passed"))
            else:
                self.stdout.write(self.style.ERROR("✗ Data validation failed\n"))
                self.stdout.write(self.style.ERROR("Issues found:"))
                for issue in validation['issues']:
                    self.stdout.write(self.style.ERROR(f"  - {issue}"))

            if validation['warnings']:
                self.stdout.write(self.style.WARNING("\nWarnings:"))
                for warning in validation['warnings']:
                    self.stdout.write(self.style.WARNING(f"  - {warning}"))

            # Show reconciliation if requested
            if reconcile:
                self.stdout.write("\n" + "=" * 60)
                self.stdout.write("IFRS 4 to IFRS 17 Reconciliation")
                self.stdout.write("=" * 60 + "\n")

                recon = ValidationService.reconcile_to_ifrs4(period)

                # UPR reconciliation
                self.stdout.write("Unearned Premium Reserve:")
                self.stdout.write(f"  IFRS 4:  {recon['upr']['ifrs4']:>15,.2f}")
                self.stdout.write(f"  IFRS 17: {recon['upr']['ifrs17']:>15,.2f}")
                self.stdout.write(f"  Diff:    {recon['upr']['difference']:>15,.2f}\n")

                # Claims reserves reconciliation
                self.stdout.write("Claims Reserves:")
                self.stdout.write(f"  IFRS 4:  {recon['claims_reserves']['ifrs4']:>15,.2f}")
                self.stdout.write(f"  IFRS 17: {recon['claims_reserves']['ifrs17_best_estimate']:>15,.2f}")
                self.stdout.write(f"  Diff:    {recon['claims_reserves']['difference']:>15,.2f}\n")

                # Adjustments
                self.stdout.write("IFRS 17 Adjustments:")
                self.stdout.write(f"  DAC:              {recon['adjustments']['dac']:>15,.2f}")
                self.stdout.write(f"  Loss Component:   {recon['adjustments']['loss_component']:>15,.2f}")
                self.stdout.write(f"  Risk Adjustment:  {recon['adjustments']['risk_adjustment']:>15,.2f}")

        except ValuationPeriod.DoesNotExist:
            raise CommandError(f"Valuation period Q{quarter} {year} not found")
        except Exception as e:
            raise CommandError(f"Error: {str(e)}")
