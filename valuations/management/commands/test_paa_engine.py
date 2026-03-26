#!/usr/bin/env python
"""
Django management command to test the PAA engine fix.

This command creates a minimal test to verify that the discount_rate_curve
AttributeError has been resolved.
"""

from django.core.management.base import BaseCommand
from django.db import transaction
from decimal import Decimal
import logging

from core.models import PAAConfiguration
from tenants.models import Tenant
from valuations.models import ValuationRun
from valuations.calculation_engine.paa_engine import PAAEngine

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Test PAA engine to verify discount_rate_curve fix'

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant-id',
            type=int,
            help='Tenant ID to use for testing (optional)'
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS('Testing PAA Engine Fix...'))
        
        try:
            # Get or create a tenant
            if options.get('tenant_id'):
                tenant = Tenant.objects.get(id=options['tenant_id'])
            else:
                tenant = Tenant.objects.first()
                
            if not tenant:
                self.stdout.write(self.style.ERROR('No tenant found. Please create a tenant first.'))
                return
                
            self.stdout.write(f'Using tenant: {tenant.name}')
            
            # Get or create PAA configuration
            paa_config, created = PAAConfiguration.objects.get_or_create(
                defaults={
                    'discount_rate_curve': 'TREASURY',
                    'cost_of_capital_rate': Decimal('0.06'),
                    'default_coverage_period_months': 12,
                    'maximum_paa_period_months': 24,
                }
            )
            
            if created:
                self.stdout.write('Created new PAA configuration')
            else:
                self.stdout.write(f'Using existing PAA configuration: {paa_config.discount_rate_curve}')
            
            # Create a test valuation run
            with transaction.atomic():
                valuation_run = ValuationRun.objects.create(
                    run_name='PAA Engine Test Run',
                    description='Test run to verify PAA engine discount_rate_curve fix',
                    status='DRAFT',
                    calculation_method='PAA'
                )
                
                self.stdout.write(f'Created test valuation run: {valuation_run.run_name}')
                
                # Initialize PAA engine
                paa_engine = PAAEngine(valuation_run, tenant)
                
                # Test the discount rate method directly
                try:
                    discount_rate = paa_engine._get_discount_rate_for_liability()
                    self.stdout.write(
                        self.style.SUCCESS(
                            f'✓ Discount rate method works! Rate: {discount_rate} '
                            f'(curve: {paa_config.discount_rate_curve})'
                        )
                    )
                    
                    # Test different curve types
                    test_curves = ['TREASURY', 'ISSUER', 'PORTFOLIO', 'INVALID']
                    for curve in test_curves:
                        paa_config.discount_rate_curve = curve
                        rate = paa_engine._get_discount_rate_for_liability()
                        self.stdout.write(f'  {curve}: {rate}')
                    
                    self.stdout.write(
                        self.style.SUCCESS(
                            '✓ PAA Engine fix verified successfully! '
                            'The AttributeError has been resolved.'
                        )
                    )
                    
                except Exception as e:
                    self.stdout.write(
                        self.style.ERROR(
                            f'✗ PAA Engine test failed: {str(e)}'
                        )
                    )
                    raise
                
                # Clean up test data
                valuation_run.delete()
                self.stdout.write('Cleaned up test valuation run')
                
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(
                    f'Test failed with error: {str(e)}'
                )
            )
            logger.error(f'PAA engine test failed: {str(e)}', exc_info=True)
            raise