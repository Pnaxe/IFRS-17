"""
File: management/commands/import_ifrs4_data.py
"""

from django.core.management.base import BaseCommand, CommandError
from staging.models import ValuationPeriod
from staging.services import DataImportService
import os


class Command(BaseCommand):
    help = 'Import IFRS 4 data from CSV file'

    def add_arguments(self, parser):
        parser.add_argument(
            '--file',
            type=str,
            required=True,
            help='Path to CSV file'
        )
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

    def handle(self, *args, **options):
        file_path = options['file']
        year = options['year']
        quarter = options['quarter']

        if not os.path.exists(file_path):
            raise CommandError(f"File not found: {file_path}")

        try:
            # Get valuation period
            period = ValuationPeriod.objects.get(year=year, quarter=quarter)

            self.stdout.write(f"Importing data for {period}...")

            # Import data
            results = DataImportService.import_from_csv(period, file_path)

            self.stdout.write(
                self.style.SUCCESS(f"\nImported {results['imported']} records")
            )

            if results['errors']:
                self.stdout.write(self.style.WARNING("\nErrors encountered:"))
                for error in results['errors']:
                    self.stdout.write()
        except Exception:
            self.stdout.write()