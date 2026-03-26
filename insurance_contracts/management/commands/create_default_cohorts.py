"""
Management command to create default cohort groups for each portfolio.

This command ensures that each portfolio has at least one default cohort group
to handle contract imports and assignments.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from insurance_contracts.models import Portfolio, CohortGroup
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Create default cohort groups for each portfolio'

    def add_arguments(self, parser):
        parser.add_argument(
            '--portfolio-id',
            type=int,
            help='Create default cohort for specific portfolio ID only'
        )
        parser.add_argument(
            '--year',
            type=int,
            default=timezone.now().year,
            help='Year for the default cohort (default: current year)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be created without actually creating it'
        )
        parser.add_argument(
            '--create-all-profitability',
            action='store_true',
            help='Create cohorts for all profitability groups (ONEROUS, NO_GAIN, REMAINING)'
        )

    def handle(self, *args, **options):
        portfolio_id = options.get('portfolio_id')
        year = options['year']
        dry_run = options['dry_run']
        create_all = options['create_all_profitability']

        if dry_run:
            self.stdout.write(
                self.style.WARNING('DRY RUN MODE - No changes will be made')
            )

        # Get portfolios to process
        if portfolio_id:
            try:
                portfolios = [Portfolio.objects.get(id=portfolio_id)]
            except Portfolio.DoesNotExist:
                raise CommandError(f'Portfolio with ID {portfolio_id} does not exist')
        else:
            portfolios = Portfolio.objects.all()

        if not portfolios:
            self.stdout.write(
                self.style.WARNING('No portfolios found')
            )
            return

        created_count = 0
        skipped_count = 0

        # Determine profitability groups to create
        if create_all:
            profitability_groups = ['ONEROUS', 'NO_GAIN', 'REMAINING']
        else:
            profitability_groups = ['DEFAULT']

        with transaction.atomic():
            for portfolio in portfolios:
                self.stdout.write(f'Processing portfolio: {portfolio.name} ({portfolio.code})')

                # Determine cohort type based on portfolio type
                if portfolio.portfolio_type in ['REINSURANCE_HELD', 'REINSURANCE_ISSUED']:
                    cohort_type = 'REINSURANCE'
                else:
                    cohort_type = 'INSURANCE'

                for prof_group in profitability_groups:
                    # Check if cohort already exists
                    existing_cohort = CohortGroup.objects.filter(
                        portfolio=portfolio,
                        issue_year=year,
                        profitability_group=prof_group,
                        cohort_type=cohort_type
                    ).first()

                    if existing_cohort:
                        self.stdout.write(
                            self.style.WARNING(
                                f'  {prof_group} cohort already exists: {existing_cohort.name}'
                            )
                        )
                        skipped_count += 1
                        continue

                    # Create cohort
                    cohort_code = f"{portfolio.code}_{year}_{prof_group}"
                    cohort_name = f"{portfolio.name} {year} - {prof_group}"

                    if dry_run:
                        self.stdout.write(
                            self.style.SUCCESS(
                                f'  Would create: {cohort_name} ({cohort_code})'
                            )
                        )
                        created_count += 1
                    else:
                        try:
                            cohort = CohortGroup.objects.create(
                                code=cohort_code,
                                name=cohort_name,
                                portfolio=portfolio,
                                issue_year=year,
                                profitability_group=prof_group,
                                cohort_type=cohort_type,
                                measurement_model=self._get_default_measurement_model(portfolio),
                                valuation_status='ACTIVE',
                                notes=f'{prof_group} cohort created automatically for {portfolio.name}'
                            )
                            
                            self.stdout.write(
                                self.style.SUCCESS(
                                    f'  Created: {cohort.name} ({cohort.code})'
                                )
                            )
                            created_count += 1
                            
                        except Exception as e:
                            self.stdout.write(
                                self.style.ERROR(
                                    f'  Error creating {prof_group} cohort for {portfolio.name}: {str(e)}'
                                )
                            )
                            logger.error(
                                f'Error creating {prof_group} cohort for portfolio {portfolio.id}: {str(e)}'
                            )

        # Summary
        if dry_run:
            self.stdout.write(
                self.style.SUCCESS(
                    f'\nDRY RUN SUMMARY: Would create {created_count} cohorts, '
                    f'{skipped_count} already exist'
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f'\nSUMMARY: Created {created_count} cohorts, '
                    f'{skipped_count} already existed'
                )
            )

    def _get_default_measurement_model(self, portfolio):
        """
        Determine the default measurement model based on portfolio type
        """
        if portfolio.portfolio_type in ['REINSURANCE_HELD', 'REINSURANCE_ISSUED']:
            return 'GMM'  # Reinsurance typically uses GMM
        
        # For insurance portfolios, check if there are product types
        product_types = portfolio.product_types.all()
        if product_types:
            # Use the most common measurement model in the portfolio
            measurement_models = [pt.measurement_model for pt in product_types if pt.measurement_model]
            if measurement_models:
                # Return the most frequent measurement model
                return max(set(measurement_models), key=measurement_models.count)
        
        # Default fallback
        return 'PAA'