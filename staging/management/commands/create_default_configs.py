"""
Management command to create default IFRS 17 calculation configurations
"""

from decimal import Decimal
from datetime import date
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.contrib.auth import get_user_model
from django_tenants.utils import tenant_context, schema_context
from tenants.models import Tenant
from staging.models import IFRS17CalculationConfig

User = get_user_model()


class Command(BaseCommand):
    help = 'Create default IFRS 17 calculation configurations for tenant(s)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--tenant',
            type=str,
            help='Tenant schema name or name to create configs for (required if not in tenant context)'
        )
        parser.add_argument(
            '--all-tenants',
            action='store_true',
            help='Create configs for all active tenants'
        )
        parser.add_argument(
            '--overwrite',
            action='store_true',
            help='Overwrite existing default configuration if it exists'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be created without actually creating it'
        )

    def get_system_user(self):
        """Get or create system user for audit fields"""
        system_user, created = User.objects.get_or_create(
            username='system',
            defaults={
                'email': 'system@company.com',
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

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        overwrite = options['overwrite']
        tenant_name = options.get('tenant')
        all_tenants = options.get('all_tenants', False)

        if dry_run:
            self.stdout.write(self.style.WARNING('DRY RUN MODE - No changes will be made'))

        system_user = self.get_system_user()

        # Determine which tenants to process
        if all_tenants:
            tenants = Tenant.objects.filter(is_active=True)
            if not tenants.exists():
                raise CommandError('No active tenants found')
            self.stdout.write(f'Processing {tenants.count()} tenant(s)...\n')
        elif tenant_name:
            try:
                # Try to find by schema_name first, then by name
                try:
                    tenant = Tenant.objects.get(schema_name=tenant_name)
                except Tenant.DoesNotExist:
                    tenant = Tenant.objects.get(name=tenant_name)
                tenants = [tenant]
            except Tenant.DoesNotExist:
                raise CommandError(f'Tenant "{tenant_name}" not found')
        else:
            # Check if we're already in a tenant context
            from django_tenants.utils import get_tenant
            try:
                tenant = get_tenant()
                tenants = [tenant]
                self.stdout.write(f'Using current tenant context: {tenant.name} ({tenant.schema_name})\n')
            except Exception:
                raise CommandError(
                    'No tenant specified and not in tenant context. '
                    'Use --tenant <schema_name> or --all-tenants'
                )

        # Process each tenant
        total_created = 0
        total_updated = 0

        for tenant in tenants:
            self.stdout.write(
                self.style.SUCCESS(f'\n{"="*60}')
            )
            self.stdout.write(
                self.style.SUCCESS(f'Processing tenant: {tenant.name} (Schema: {tenant.schema_name})')
            )
            self.stdout.write(
                self.style.SUCCESS(f'{"="*60}\n')
            )

            with tenant_context(tenant):
                created, updated = self.create_configs_for_tenant(
                    tenant, system_user, dry_run, overwrite
                )
                total_created += created
                total_updated += updated

        # Summary
        if not dry_run:
            self.stdout.write(
                self.style.SUCCESS(
                    f'\n{"="*60}'
                )
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f'Successfully created {total_created} and updated {total_updated} configuration(s) across {len(tenants)} tenant(s)'
                )
            )
        else:
            self.stdout.write(
                self.style.WARNING(
                    f'\nWould create {total_created} and update {total_updated} configuration(s) across {len(tenants)} tenant(s)'
                )
            )

    def create_configs_for_tenant(self, tenant, system_user, dry_run, overwrite):
        """Create configurations for a specific tenant"""

        # Default configuration
        default_config = {
            'name': 'Default Configuration',
            'is_active': True,
            'effective_date': date.today(),
            'expiry_date': None,
            'profitable_threshold': Decimal('90.0000'),
            'marginal_threshold': Decimal('95.0000'),
            'risk_adjustment_method': 'PERCENTAGE_OF_CLAIMS',
            'risk_adjustment_percentage': Decimal('5.00'),
            'risk_adjustment_confidence_level': Decimal('75.00'),
            'cost_of_capital_rate': Decimal('0.0600'),
            'lic_calculation_method': 'EXPECTED_LOSS_RATIO',
            'apply_discounting': False,
            'discount_rate_source': 'TREASURY',
            'default_discount_rate': Decimal('0.0500'),
            'notes': 'Default configuration with standard thresholds and risk adjustment settings'
        }

        # Conservative configuration
        conservative_config = {
            'name': 'Conservative Configuration',
            'is_active': False,
            'effective_date': date.today(),
            'expiry_date': None,
            'profitable_threshold': Decimal('85.0000'),
            'marginal_threshold': Decimal('92.0000'),
            'risk_adjustment_method': 'PERCENTAGE_OF_CLAIMS',
            'risk_adjustment_percentage': Decimal('7.50'),
            'risk_adjustment_confidence_level': Decimal('80.00'),
            'cost_of_capital_rate': Decimal('0.0700'),
            'lic_calculation_method': 'EXPECTED_LOSS_RATIO',
            'apply_discounting': False,
            'discount_rate_source': 'TREASURY',
            'default_discount_rate': Decimal('0.0500'),
            'notes': 'Conservative configuration with lower profitability thresholds and higher risk adjustment'
        }

        # Aggressive configuration
        aggressive_config = {
            'name': 'Aggressive Configuration',
            'is_active': False,
            'effective_date': date.today(),
            'expiry_date': None,
            'profitable_threshold': Decimal('95.0000'),
            'marginal_threshold': Decimal('100.0000'),
            'risk_adjustment_method': 'PERCENTAGE_OF_CLAIMS',
            'risk_adjustment_percentage': Decimal('3.00'),
            'risk_adjustment_confidence_level': Decimal('70.00'),
            'cost_of_capital_rate': Decimal('0.0500'),
            'lic_calculation_method': 'EXPECTED_LOSS_RATIO',
            'apply_discounting': False,
            'discount_rate_source': 'TREASURY',
            'default_discount_rate': Decimal('0.0500'),
            'notes': 'Aggressive configuration with higher profitability thresholds and lower risk adjustment'
        }

        # ZICARP-based configuration
        zicarp_config = {
            'name': 'ZICARP-Based Configuration',
            'is_active': False,
            'effective_date': date.today(),
            'expiry_date': None,
            'profitable_threshold': Decimal('90.0000'),
            'marginal_threshold': Decimal('95.0000'),
            'risk_adjustment_method': 'ZICARP',
            'risk_adjustment_percentage': Decimal('5.00'),
            'risk_adjustment_confidence_level': Decimal('75.00'),
            'cost_of_capital_rate': Decimal('0.0600'),
            'lic_calculation_method': 'EXPECTED_LOSS_RATIO',
            'apply_discounting': False,
            'discount_rate_source': 'TREASURY',
            'default_discount_rate': Decimal('0.0500'),
            'notes': 'Configuration using ZICARP risk margins from Line of Business settings'
        }

        configs_to_create = [
            default_config,
            conservative_config,
            aggressive_config,
            zicarp_config
        ]

        created_count = 0
        updated_count = 0

        with transaction.atomic():
            for config_data in configs_to_create:
                name = config_data['name']
                is_active = config_data['is_active']

                # Check if config already exists
                existing_config = IFRS17CalculationConfig.objects.filter(name=name).first()

                if existing_config:
                    if overwrite:
                        if not dry_run:
                            # Update existing config
                            for key, value in config_data.items():
                                if key not in ['name']:  # Don't update name
                                    setattr(existing_config, key, value)
                            existing_config.updated_by = system_user
                            existing_config.save()
                            updated_count += 1
                            self.stdout.write(
                                self.style.SUCCESS(f'  Updated: {name}')
                            )
                        else:
                            self.stdout.write(
                                self.style.WARNING(f'  Would update: {name}')
                            )
                    else:
                        self.stdout.write(
                            self.style.WARNING(f'  Skipped (already exists): {name}')
                        )
                else:
                    if not dry_run:
                        # Create new config
                        config_data['created_by'] = system_user
                        config_data['updated_by'] = system_user
                        config = IFRS17CalculationConfig.objects.create(**config_data)
                        created_count += 1
                        self.stdout.write(
                            self.style.SUCCESS(f'  Created: {name} (Active: {is_active})')
                        )
                    else:
                        self.stdout.write(
                            self.style.WARNING(f'  Would create: {name} (Active: {is_active})')
                        )

        # Show active configuration for this tenant
        try:
            active_config = IFRS17CalculationConfig.objects.filter(is_active=True).latest('effective_date', 'created_at')
            self.stdout.write(
                self.style.SUCCESS(f'\nActive configuration for {tenant.name}: {active_config.name}')
            )
        except IFRS17CalculationConfig.DoesNotExist:
            self.stdout.write(
                self.style.WARNING(f'\nNo active configuration found for {tenant.name}')
            )

        return created_count, updated_count

