"""Shared verification for booking transitions and read-only reconciliation."""
from functools import wraps

from django.db import OperationalError, connection, transaction
from django.db.models import Sum
from rest_framework.exceptions import APIException

from .models import InventoryTransaction, Location, Product, ProductOrder, StockLevel, Vendor


class BookingBusy(APIException):
    status_code = 409
    default_code = "booking_busy"
    default_detail = "Stock is being updated. Refresh the inventory before retrying."


def atomic_booking(method):
    @wraps(method)
    def run(*args, **kwargs):
        try:
            with transaction.atomic():
                return method(*args, **kwargs)
        except OperationalError as exc:
            if connection.vendor == "sqlite" and "locked" in str(exc).lower():
                raise BookingBusy() from exc
            raise
    return run


def verify_reservations(order, *, lock=False):
    """Return a classification and verified stock allocations for a pending booking."""
    organization_id = order.organization_id
    if not organization_id or order.organization.is_deleted:
        return "organization_inconsistency", []
    references = [(Product, order.productId, True), (Location, order.locationId, False), (Vendor, order.vendorId, False)]

    def check_refs(refs):
        for model, pk, required in refs:
            if not pk and not required:
                continue
            owners = list(model.objects.filter(pk=pk).values_list("organization_id", flat=True))
            if not owners:
                return "invalid_related_records"
            if owners[0] != organization_id:
                return "organization_inconsistency"
        return None

    issue = check_refs(references)
    if issue:
        return issue, []

    reservations = list(InventoryTransaction.objects.filter(
        referenceNumber=order.pk, transactionType="ORDER_RESERVATION",
    ).order_by("remarks"))
    if not reservations:
        return "missing_reservations", []
    if any(row.organization_id != organization_id for row in reservations):
        return "organization_inconsistency", []
    if (
        order.quantity <= 0 or sum(row.quantityOut for row in reservations) != order.quantity
        or len({row.remarks for row in reservations}) != len(reservations)
    ):
        return "conflicting_reservations", []
    stock_rows = StockLevel.objects.all()
    if lock:
        stock_rows = stock_rows.select_for_update()
    verified = []
    pending = ProductOrder.objects.filter(organization_id=organization_id, status="pending")
    for reservation in reservations:
        stock = stock_rows.filter(pk=reservation.remarks).first()
        if stock is None:
            return "invalid_related_records", []
        if stock.organization_id != organization_id:
            return "organization_inconsistency", []
        if (
            stock.productId != order.productId or stock.productId != reservation.productId
            or stock.locationId != reservation.locationId or stock.batchNumber != reservation.batchNumber
            or (order.locationId and stock.locationId != order.locationId)
            or (order.vendorId and stock.vendorId != order.vendorId)
        ):
            return "conflicting_reservations", []
        issue = check_refs([(Location, stock.locationId, True), (Vendor, stock.vendorId, False)])
        if issue:
            return issue, []
        quantity = reservation.quantityOut
        outstanding = InventoryTransaction.objects.filter(
            organization_id=organization_id, remarks=stock.pk, productId=stock.productId,
            locationId=stock.locationId, transactionType="ORDER_RESERVATION",
            referenceNumber__in=pending.values("pk"),
        ).aggregate(total=Sum("quantityOut"))["total"] or 0
        if quantity <= 0 or outstanding < quantity or outstanding > min(stock.quantityAvailable, stock.quantityReserved):
            return "conflicting_reservations", []
        verified.append((stock, quantity))
    return "verified_reservations", verified
