"""
File: management/commands/setup_ifrs17.py
"""

from django.core.management.base import BaseCommand
from staging.models import LineOfBusiness, ValuationPeriod
from datetime import date


class Command(BaseCommand):
    help = 'Setup initial IFRS 17 data (Lines of Business and Valuation Periods)'

    def handle(self, *args, **options):
        self.stdout.write("Setting up IFRS 17 initial data...")

        # Create Lines of Business with ZICARP risk margins
        lobs_data = [
            {'code': 'MOTOR', 'name': 'Motor Insurance', 'margin': 13},
            {'code': 'FIRE', 'name': 'Fire Insurance', 'margin': 14},
            {'code': 'ENGINEERING', 'name': 'Engineering Insurance', 'margin': 14},
            {'code': 'MARINE', 'name': 'Marine Insurance', 'margin': 18},
            {'code': 'ACCIDENT', 'name': 'Accident Insurance', 'margin': 20},
            {'code': 'AVIATION', 'name': 'Aviation Insurance', 'margin': 18},
        ]

        created_lobs = 0
        for lob_data in lobs_data:
            lob, created = LineOfBusiness.objects.get_or_create(
                code=lob_data['code'],
                defaults={
                    'name': lob_data['name'],
                    'zicarp_risk_margin': lob_data['margin'],
                    'is_active': True
                }
            )
            if created:
                created_lobs += 1
                self.stdout.write(self.style.SUCCESS(f"  Created LoB: {lob.name}"))

        self.stdout.write(f"\nCreated {created_lobs} Lines of Business")

        # Create valuation period for 2024
        periods_data = [
            {'year': 2024, 'quarter': 1, 'start': date(2024, 1, 1), 'end': date(2024, 3, 31)},
            {'year': 2024, 'quarter': 2, 'start': date(2024, 4, 1), 'end': date(2024, 6, 30)},
            {'year': 2024, 'quarter': 3, 'start': date(2024, 7, 1), 'end': date(2024, 9, 30)},
            {'year': 2024, 'quarter': 4, 'start': date(2024, 10, 1), 'end': date(2024, 12, 31), 'year_end': True},
        ]

        created_periods = 0
        for period_data in periods_data:
            period, created = ValuationPeriod.objects.get_or_create(
                year=period_data['year'],
                quarter=period_data['quarter'],
                defaults={
                    'period_start': period_data['start'],
                    'period_end': period_data['end'],
                    'is_year_end': period_data.get('year_end', False),
                    'status': 'DRAFT'
                }
            )
            if created:
                created_periods += 1
                self.stdout.write(self.style.SUCCESS(f"  Created period: {period}"))

        self.stdout.write(f"\nCreated {created_periods} Valuation Periods")
        self.stdout.write(self.style.SUCCESS("\nSetup completed successfully!"))


