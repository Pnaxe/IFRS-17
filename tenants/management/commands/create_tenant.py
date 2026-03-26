from django.core.management.base import BaseCommand
from tenants.models import Tenant, Domain

class Command(BaseCommand):
    help = 'Creates a new tenant with domain'

    def add_arguments(self, parser):
        parser.add_argument('--schema_name', required=True, help='Schema name for the tenant')
        parser.add_argument('--name', required=True, help='Name of the tenant')
        parser.add_argument('--domain', required=True, help='Domain for the tenant')

    def handle(self, *args, **options):
        schema_name = options['schema_name']
        name = options['name']
        domain = options['domain']
        
        # Check if tenant already exists
        if Tenant.objects.filter(schema_name=schema_name).exists():
            self.stdout.write(self.style.WARNING(f'Tenant with schema {schema_name} already exists'))
            return
            
        # Create the tenant
        tenant = Tenant(
            schema_name=schema_name,
            name=name
        )
        tenant.save()
        
        # Create the domain
        domain_obj = Domain()
        domain_obj.domain = domain
        domain_obj.tenant = tenant
        domain_obj.is_primary = True
        domain_obj.save()
        
        self.stdout.write(self.style.SUCCESS(f'Successfully created tenant {name} with schema {schema_name} and domain {domain}'))
