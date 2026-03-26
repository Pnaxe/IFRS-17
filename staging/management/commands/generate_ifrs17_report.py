"""
File: management/commands/generate_ifrs17_report.py
"""

from django.core.management.base import BaseCommand, CommandError
from staging.models import ValuationPeriod
from staging.services import ReportingService
import json
import csv
import os


class Command(BaseCommand):
    help = 'Generate IFRS 17 reports'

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
            '--report-type',
            type=str,
            choices=['lic', 'lrc', 'income', 'ratios', 'full'],
            default='full',
            help='Type of report to generate'
        )
        parser.add_argument(
            '--format',
            type=str,
            choices=['json', 'csv'],
            default='json',
            help='Output format'
        )
        parser.add_argument(
            '--output',
            type=str,
            help='Output file path (optional)'
        )

    def handle(self, *args, **options):
        year = options['year']
        quarter = options['quarter']
        report_type = options['report_type']
        output_format = options['format']
        output_path = options['output']

        try:
            # Get valuation period
            period = ValuationPeriod.objects.get(year=year, quarter=quarter)

            self.stdout.write(f"Generating {report_type} report for {period}...\n")

            # Generate report
            if report_type == 'lic':
                report_data = ReportingService.generate_lic_report(period)
            elif report_type == 'lrc':
                report_data = ReportingService.generate_lrc_report(period)
            elif report_type == 'income':
                report_data = ReportingService.generate_income_statement_report(period)
            elif report_type == 'ratios':
                report_data = ReportingService.generate_financial_ratios_report(period)
            else:  # full
                report_data = ReportingService.generate_full_report(period)

            # Output report
            if output_path:
                # Write to file
                with open(output_path, 'w') as f:
                    if output_format == 'json':
                        json.dump(report_data, f, indent=2, default=str)
                    else:  # csv
                        if isinstance(report_data, list) and report_data:
                            writer = csv.DictWriter(f, fieldnames=report_data[0].keys())
                            writer.writeheader()
                            writer.writerows(report_data)

                self.stdout.write(self.style.SUCCESS(f"Report saved to: {output_path}"))
            else:
                # Print to console
                if output_format == 'json':
                    self.stdout.write(json.dumps(report_data, indent=2, default=str))
                else:
                    # Print as table
                    if isinstance(report_data, list) and report_data:
                        # Print headers
                        headers = list(report_data[0].keys())
                        self.stdout.write(" | ".join(headers))
                        self.stdout.write("-" * 80)

                        # Print rows
                        for row in report_data:
                            self.stdout.write(" | ".join(str(row[h]) for h in headers))

        except ValuationPeriod.DoesNotExist:
            raise CommandError(f"Valuation period Q{quarter} {year} not found")
        except Exception as e:
            raise CommandError(f"Error: {str(e)}")

