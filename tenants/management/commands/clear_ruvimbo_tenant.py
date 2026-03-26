from django.core.management.base import BaseCommand
from django.db import transaction
from django_tenants.utils import schema_context

from tenants.models import Tenant, Domain
from core.models import Country, Currency, BusinessUnit, PAAConfiguration
from insurance_contracts.models import (
    ProductLine, Portfolio, ProductType, CohortGroup, InsuranceContract,
    Claim, ClaimPayment, Commission, IFRS17ValidationSession
)
from assumptions.models import (
    AssumptionSet, DiscountCurve, DiscountRate, MortalityTable, MortalityRate,
    LapseAssumption, LapseRate, ExpenseAssumption, ExpenseRate,
    RiskAdjustment, RiskAdjustmentRate, ExchangeRate, ExchangeRateData
)
from valuations.models import (
    ChartOfAccounts, MeasurementPeriod, ValuationRun, JournalEntry, GeneralLedger,
    PAAValuationResult, CohortGroupValuationResult, ContractValuationResult,
    BalanceSheet, ProfitAndLoss, ProductLineReconciliation
)


class Command(BaseCommand):
    help = "Clear all data for Ruvimbo tenant to start fresh"

    def add_arguments(self, parser):
        parser.add_argument(
            "--schema_name",
            type=str,
            default="ruvimbo",
            help="Tenant schema name to clear (default: ruvimbo)"
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Confirm deletion (required to actually delete data)"
        )
        parser.add_argument(
            "--keep-structure",
            action="store_true",
            help="Keep basic structure (currencies, countries, business units)"
        )

    def handle(self, *args, **options):
        schema_name = options["schema_name"]
        confirm = options.get("confirm", False)
        keep_structure = options.get("keep_structure", False)

        try:
            tenant = Tenant.objects.get(schema_name=schema_name)
        except Tenant.DoesNotExist:
            self.stdout.write(
                self.style.ERROR(f"Tenant with schema '{schema_name}' not found.")
            )
            return

        if not confirm:
            self.stdout.write(
                self.style.WARNING(
                    f"\n⚠️  WARNING: This will delete ALL data for tenant '{tenant.name}' ({schema_name})\n"
                    f"Run with --confirm to proceed with deletion.\n"
                )
            )
            return

        self.stdout.write(
            self.style.WARNING(
                f"\n{'='*60}\n"
                f"Clearing all data for tenant: {tenant.name} ({schema_name})\n"
                f"{'='*60}\n"
            )
        )

        with schema_context(tenant.schema_name):
            with transaction.atomic():
                # Count records before deletion
                counts = self._count_records()

                self.stdout.write("\n📊 Current Data Counts:")
                for model_name, count in counts.items():
                    self.stdout.write(f"  {model_name}: {count:,}")

                self.stdout.write("\n🗑️  Starting deletion...\n")

                # Delete in reverse dependency order

                # 1. Delete valuation results and related data
                self.stdout.write("Deleting valuation results...")
                ContractValuationResult.objects.all().delete()
                CohortGroupValuationResult.objects.all().delete()
                PAAValuationResult.objects.all().delete()
                ProductLineReconciliation.objects.all().delete()
                BalanceSheet.objects.all().delete()
                ProfitAndLoss.objects.all().delete()

                # 2. Delete valuation runs
                self.stdout.write("Deleting valuation runs...")
                ValuationRun.objects.all().delete()

                # 3. Delete measurement periods
                self.stdout.write("Deleting measurement periods...")
                MeasurementPeriod.objects.all().delete()

                # 4. Delete journal entries and general ledger
                self.stdout.write("Deleting journal entries and general ledger...")
                GeneralLedger.objects.all().delete()
                JournalEntry.objects.all().delete()

                # 5. Delete chart of accounts (may reference product_type/product_line)
                self.stdout.write("Deleting chart of accounts...")
                ChartOfAccounts.objects.all().delete()

                # 6. Delete transactions (claims, commissions, payments)
                self.stdout.write("Deleting claims and payments...")
                ClaimPayment.objects.all().delete()
                Claim.objects.all().delete()
                Commission.objects.all().delete()

                # 7. Delete validation sessions (may reference ProductType)
                self.stdout.write("Deleting validation sessions...")
                IFRS17ValidationSession.objects.all().delete()
                
                # 8. Delete insurance contracts (references ProductType with PROTECT)
                self.stdout.write("Deleting insurance contracts...")
                InsuranceContract.objects.all().delete()

                # 9. Delete cohort groups
                self.stdout.write("Deleting cohort groups...")
                CohortGroup.objects.all().delete()

                # 10. Delete product structure (ProductType references ProductLine and Portfolio with PROTECT)
                # Must handle PROTECT relationships carefully
                self.stdout.write("Deleting product structure...")
                
                # Delete Portfolio self-references first (underlying_insurance_portfolio)
                Portfolio.objects.filter(underlying_insurance_portfolio__isnull=False).update(
                    underlying_insurance_portfolio=None
                )
                
                # Delete ProductType - should work now that InsuranceContract is deleted
                # But handle any remaining PROTECT relationships gracefully
                from django.db.models.deletion import ProtectedError
                try:
                    ProductType.objects.all().delete()
                except ProtectedError as e:
                    # If there are still PROTECT references, try to identify them
                    self.stdout.write(
                        self.style.WARNING(
                            f"⚠️  ProtectedError deleting ProductType: {str(e)}"
                        )
                    )
                    # Try to continue - might be a validation session or other reference
                    # We'll log it but continue with other deletions
                
                # Delete Portfolio
                try:
                    Portfolio.objects.all().delete()
                except ProtectedError as e:
                    self.stdout.write(
                        self.style.WARNING(
                            f"⚠️  ProtectedError deleting Portfolio: {str(e)}"
                        )
                    )
                
                # Finally delete ProductLine
                try:
                    ProductLine.objects.all().delete()
                except ProtectedError as e:
                    self.stdout.write(
                        self.style.WARNING(
                            f"⚠️  ProtectedError deleting ProductLine: {str(e)}"
                        )
                    )

                # 11. Delete assumptions
                self.stdout.write("Deleting assumptions...")
                ExchangeRateData.objects.all().delete()
                ExchangeRate.objects.all().delete()
                RiskAdjustmentRate.objects.all().delete()
                RiskAdjustment.objects.all().delete()
                ExpenseRate.objects.all().delete()
                ExpenseAssumption.objects.all().delete()
                LapseRate.objects.all().delete()
                LapseAssumption.objects.all().delete()
                MortalityRate.objects.all().delete()
                MortalityTable.objects.all().delete()
                DiscountRate.objects.all().delete()
                DiscountCurve.objects.all().delete()
                AssumptionSet.objects.all().delete()

                # 12. Delete PAA configuration
                self.stdout.write("Deleting PAA configuration...")
                PAAConfiguration.objects.all().delete()

                # 13. Optionally delete basic structure
                if not keep_structure:
                    self.stdout.write("Deleting business units...")
                    BusinessUnit.objects.all().delete()
                    self.stdout.write("Deleting currencies...")
                    Currency.objects.all().delete()
                    self.stdout.write("Deleting countries...")
                    Country.objects.all().delete()
                else:
                    self.stdout.write("Keeping basic structure (currencies, countries, business units)...")

                # Count records after deletion
                final_counts = self._count_records()

                self.stdout.write("\n✅ Deletion Complete!\n")
                self.stdout.write("📊 Final Data Counts:")
                for model_name, count in final_counts.items():
                    if count > 0:
                        self.stdout.write(
                            self.style.WARNING(f"  {model_name}: {count:,} (not deleted)")
                        )
                    else:
                        self.stdout.write(f"  {model_name}: {count:,}")

                self.stdout.write(
                    self.style.SUCCESS(
                        f"\n✨ Tenant '{tenant.name}' has been cleared and is ready for fresh data!\n"
                    )
                )

    def _count_records(self):
        """Count records for all major models"""
        return {
            "Insurance Contracts": InsuranceContract.objects.count(),
            "Claims": Claim.objects.count(),
            "Commissions": Commission.objects.count(),
            "Cohort Groups": CohortGroup.objects.count(),
            "Product Types": ProductType.objects.count(),
            "Portfolios": Portfolio.objects.count(),
            "Product Lines": ProductLine.objects.count(),
            "Valuation Runs": ValuationRun.objects.count(),
            "Measurement Periods": MeasurementPeriod.objects.count(),
            "Chart of Accounts": ChartOfAccounts.objects.count(),
            "Journal Entries": JournalEntry.objects.count(),
            "General Ledger Entries": GeneralLedger.objects.count(),
            "PAA Valuation Results": PAAValuationResult.objects.count(),
            "Cohort Group Results": CohortGroupValuationResult.objects.count(),
            "Assumption Sets": AssumptionSet.objects.count(),
            "Discount Curves": DiscountCurve.objects.count(),
            "Mortality Tables": MortalityTable.objects.count(),
            "Lapse Assumptions": LapseAssumption.objects.count(),
            "Expense Assumptions": ExpenseAssumption.objects.count(),
            "Risk Adjustments": RiskAdjustment.objects.count(),
            "Exchange Rates": ExchangeRate.objects.count(),
            "Business Units": BusinessUnit.objects.count(),
            "Currencies": Currency.objects.count(),
            "Countries": Country.objects.count(),
        }
