"""Report pending booking reservation integrity. This command has no write mode."""
from collections import Counter

from django.core.management.base import BaseCommand

from inventory.models import ProductOrder
from inventory.reservations import verify_reservations


class Command(BaseCommand):
    help = "Classify pending booking reservations without changing orders or stock."

    def handle(self, *args, **options):
        counts = Counter()
        orders = ProductOrder.objects.filter(status="pending").select_related("organization").order_by("pk")
        for order in orders.iterator(chunk_size=250):
            result, _ = verify_reservations(order)
            counts[result] += 1
            if result != "verified_reservations" and options["verbosity"] >= 2:
                self.stdout.write(f"{order.pk} {result}")
        for result in (
            "verified_reservations", "missing_reservations", "conflicting_reservations",
            "invalid_related_records", "organization_inconsistency",
        ):
            self.stdout.write(f"{result}={counts[result]}")
        self.stdout.write(f"manual_review={counts.total() - counts['verified_reservations']}")
        self.stdout.write(f"total_pending={counts.total()}")
