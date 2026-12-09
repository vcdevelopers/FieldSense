from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import Exists, OuterRef, Prefetch, Q, Sum
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.fields import IntegerField
from rest_framework.response import Response

from core.authorization import get_authorized_employee_queryset, is_admin_or_global
from core.models import Employee
from core.services.password_service import hash_raw_password
from ops.models import Alert

from .access import InventoryViewSet, inventory_manager, require_related
from .reservations import atomic_booking, verify_reservations
from .models import (
    Category, UOM, Product, Location, Vendor, POSTerminal, POSAlert, ProductOrder,
    StockLevel, VendorProduct, PurchaseOrder, GoodsReceipt, StockTransfer, InventoryTransaction,
)
from .serializers import (
    BookingLocationSerializer, BookingVendorSerializer, CategorySerializer, UOMSerializer, ProductSerializer,
    LocationSerializer, VendorSerializer, POSTerminalSerializer, POSAlertSerializer,
    ProductOrderSerializer, StockLevelSerializer, VendorProductSerializer, PurchaseOrderSerializer,
    PurchaseOrderItemSerializer, GoodsReceiptSerializer, GoodsReceiptItemSerializer,
    StockTransferSerializer, StockTransferItemSerializer, InventoryTransactionSerializer,
)


class CategoryViewSet(InventoryViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    employee_read = True


class UOMViewSet(InventoryViewSet):
    queryset = UOM.objects.all()
    serializer_class = UOMSerializer
    employee_read = True


class ProductViewSet(InventoryViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    employee_read = True
    vendor_read = True

    def get_queryset(self):
        if self.ctx.principal.principal_type == "vendor":
            return self.verified_relationships(self.queryset.filter(
                organization_id=self.ctx.organization_id,
                pk__in=VendorProduct.objects.filter(
                    organization_id=self.ctx.organization_id, vendorId=self.ctx.user_id,
                ).values("productId"),
            ))
        queryset = super().get_queryset()
        return queryset if inventory_manager(self.ctx) else queryset.filter(status="Active")


class LocationViewSet(InventoryViewSet):
    queryset = Location.objects.all()
    serializer_class = LocationSerializer
    employee_read = True

    def get_serializer_class(self):
        return self.serializer_class if inventory_manager(self.ctx) else BookingLocationSerializer


class VendorViewSet(InventoryViewSet):
    queryset = Vendor.objects.all()
    serializer_class = VendorSerializer
    employee_read = True
    vendor_read = True
    vendor_field = "pk"
    admin_only_write = True

    def get_serializer_class(self):
        if self.ctx.principal.principal_type == "employee" and not inventory_manager(self.ctx):
            return BookingVendorSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.ctx.principal.principal_type == "employee" and self.request.query_params.get("user"):
            queryset = queryset.filter(user_id=self.request.query_params["user"])
        if self.get_serializer_class() is BookingVendorSerializer:
            queryset = queryset.filter(status="Active")
        return queryset

    def save_vendor(self, serializer):
        org_id = self.organization_for_write(serializer)
        self.validate_related(serializer, org_id)
        vendor = serializer.instance
        email = serializer.validated_data.get("email", vendor.email if vendor else "").strip().lower()
        if (
            not email
            or Vendor.objects.filter(email__iexact=email).exclude(pk=vendor.pk if vendor else None).exists()
            or Employee.objects.filter(email__iexact=email, is_deleted=False).exclude(
                pk=vendor.user_id if vendor else None,
            ).exists()
        ):
            raise ValidationError({"email": "Use a unique vendor email address."})
        password = serializer.validated_data.pop("password", None)
        desired_status = serializer.validated_data.get("status", vendor.status if vendor else "Active")
        if desired_status == "Active" and not password and (
            vendor is None or vendor.status != "Active" or not vendor.password or vendor.password.startswith("!")
        ):
            raise ValidationError({"password": "Set a password before activating a vendor."})
        fields = {"organization_id": org_id, "email": email, "updatedBy_id": self.ctx.user_id}
        if password:
            fields["password"] = hash_raw_password(password)
        elif vendor is None:
            fields["password"] = make_password(None)
        if vendor is None:
            fields["createdBy_id"] = self.ctx.user_id
        serializer.save(**fields)

    @transaction.atomic
    def perform_create(self, serializer):
        self.save_vendor(serializer)

    @transaction.atomic
    def perform_update(self, serializer):
        self.save_vendor(serializer)

    def perform_destroy(self, instance):
        if not self.ctx.organization_id:
            raise PermissionDenied("Select an organization before deactivation.")
        # Deactivation preserves the vendor's transactional history and revokes its session.
        instance.status = "Inactive"
        instance.save(update_fields=["status", "updatedAt"])


class POSTerminalViewSet(InventoryViewSet):
    queryset = POSTerminal.objects.all()
    serializer_class = POSTerminalSerializer


class POSAlertViewSet(InventoryViewSet):
    queryset = POSAlert.objects.all()
    serializer_class = POSAlertSerializer


def record_transaction(stock, kind, reference, quantity, before, actor, *, receipt=False, remarks=""):
    InventoryTransaction.objects.create(
        organization_id=stock.organization_id, locationId=stock.locationId,
        productId=stock.productId, batchNumber=stock.batchNumber,
        transactionType=kind, referenceNumber=reference,
        quantityIn=quantity if receipt else 0, quantityOut=0 if receipt else quantity,
        stockBefore=before, stockAfter=stock.quantityAvailable, user=actor, remarks=remarks,
    )


class DocumentViewSet(InventoryViewSet):
    item_serializer = None
    parent_field = None
    actor_field = None

    def get_queryset(self):
        item_model = self.item_serializer.Meta.model
        product = Product.objects.filter(
            pk=OuterRef("productId"), organization_id=OuterRef(f"{self.parent_field}__organization_id"),
        )
        return super().get_queryset().prefetch_related(
            Prefetch("items", queryset=item_model.objects.filter(Exists(product))),
        )

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org_id = self.organization_for_write(serializer)
        self.validate_related(serializer, org_id)
        items = self.item_serializer(data=request.data.get("items", []), many=True, allow_empty=False)
        items.is_valid(raise_exception=True)
        for item in items.validated_data:
            require_related(Product, item["productId"], org_id, "productId")
            self.validate_item(item)
        self.validate_document(serializer, items.validated_data)
        document = serializer.save(organization_id=org_id, **{self.actor_field: self.ctx.user_id})
        for item in items.validated_data:
            created = self.item_serializer.Meta.model.objects.create(**{self.parent_field: document}, **item)
            self.on_item_created(document, created)
        return Response(self.get_serializer(document).data, status=status.HTTP_201_CREATED)

    def validate_item(self, item):
        if item["quantity"] <= 0:
            raise ValidationError({"items": "Item quantities must be positive."})

    def validate_document(self, serializer, items):
        pass

    def on_item_created(self, document, item):
        pass


class PurchaseOrderViewSet(DocumentViewSet):
    queryset = PurchaseOrder.objects.all()
    serializer_class = PurchaseOrderSerializer
    item_serializer = PurchaseOrderItemSerializer
    parent_field = "purchaseOrder"
    actor_field = "createdBy"
    filterset_fields = ("vendorId", "poNumber", "locationId", "status")
    vendor_read = True
    vendor_actions = ("partial_update",)

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.ctx.principal.principal_type == "vendor":
            queryset = queryset.exclude(status__in=["DRAFT", "PENDING_APPROVAL"])
        return queryset

    def perform_update(self, serializer):
        if self.ctx.principal.principal_type == "vendor":
            if (
                set(self.request.data) != {"status"} or serializer.instance.status != "SENT_TO_VENDOR"
                or serializer.validated_data.get("status") not in ("CONFIRMED", "CANCELLED")
            ):
                raise PermissionDenied("Vendors can only respond to an order sent to them.")
            serializer.save()
            return
        if any(field in serializer.validated_data for field in ("vendorId", "locationId")):
            for field in ("vendorId", "locationId"):
                if serializer.validated_data.get(field, getattr(serializer.instance, field)) != getattr(serializer.instance, field):
                    raise ValidationError({field: "The order's vendor and warehouse are fixed."})
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        if instance.status != "DRAFT":
            raise ValidationError("Only draft purchase orders can be deleted.")
        super().perform_destroy(instance)


class StockTransferViewSet(DocumentViewSet):
    queryset = StockTransfer.objects.all()
    serializer_class = StockTransferSerializer
    item_serializer = StockTransferItemSerializer
    parent_field = "stockTransfer"
    actor_field = "requestedBy"
    filterset_fields = ("transferNumber", "sourceLocationId", "destinationLocationId", "status")

    def validate_document(self, serializer, items):
        data = serializer.validated_data
        if data.get("status", "DRAFT") not in ("DRAFT", "REQUESTED"):
            raise ValidationError({"status": "Create transfers as draft or requested."})
        if data["sourceLocationId"] == data["destinationLocationId"]:
            raise ValidationError({"destinationLocationId": "Select a different warehouse."})

    @transaction.atomic
    def perform_update(self, serializer):
        original = StockTransfer.objects.select_for_update().get(pk=serializer.instance.pk)
        changes = serializer.validated_data
        new_status = changes.get("status", original.status)
        transitions = {
            "DRAFT": {"REQUESTED", "CANCELLED"}, "REQUESTED": {"APPROVED", "CANCELLED"},
            "APPROVED": {"IN_TRANSIT", "RECEIVED"}, "IN_TRANSIT": {"RECEIVED"},
        }
        if new_status != original.status and new_status not in transitions.get(original.status, ()):
            raise ValidationError({"status": "Invalid stock transfer transition."})
        for field in ("sourceLocationId", "destinationLocationId"):
            if changes.get(field, getattr(original, field)) != getattr(original, field):
                raise ValidationError({field: "The transfer's warehouses are fixed."})
        self.validate_related(serializer, original.organization_id)
        if new_status != original.status and new_status in ("APPROVED", "RECEIVED"):
            receipt = new_status == "RECEIVED"
            for item in original.items.all():
                require_related(Product, item.productId, original.organization_id, "productId")
                if item.quantity <= 0:
                    raise ValidationError({"items": "Invalid transfer quantity."})
                location = original.destinationLocationId if receipt else original.sourceLocationId
                if receipt:
                    moved = InventoryTransaction.objects.filter(
                        organization_id=original.organization_id, referenceNumber=original.transferNumber,
                        locationId=original.sourceLocationId, productId=item.productId,
                        batchNumber=item.batchNumber, transactionType="TRANSFER_OUT",
                    ).aggregate(total=Sum("quantityOut"))["total"] or 0
                    expected = original.items.filter(
                        productId=item.productId, batchNumber=item.batchNumber,
                    ).aggregate(total=Sum("quantity"))["total"]
                    if moved != expected:
                        raise ValidationError("The transfer's source movement requires reconciliation.")
                stock = get_stock(original.organization_id, item.productId, location, batch=item.batchNumber)
                before = stock.quantityAvailable
                if not receipt and before - stock.quantityReserved < item.quantity:
                    raise ValidationError({"items": "Insufficient unreserved stock for transfer."})
                stock.quantityAvailable += item.quantity if receipt else -item.quantity
                stock.save(update_fields=["quantityAvailable", "lastUpdated"])
                record_transaction(
                    stock, "TRANSFER_IN" if receipt else "TRANSFER_OUT", original.transferNumber,
                    item.quantity, before, self.ctx.user_id, receipt=receipt,
                )
        serializer.instance = original
        serializer.save()

    def perform_destroy(self, instance):
        if instance.status not in ("DRAFT", "REQUESTED", "CANCELLED"):
            raise ValidationError("Transfers with stock movements must be retained.")
        super().perform_destroy(instance)


class GoodsReceiptViewSet(DocumentViewSet):
    queryset = GoodsReceipt.objects.all()
    serializer_class = GoodsReceiptSerializer
    item_serializer = GoodsReceiptItemSerializer
    parent_field = "goodsReceipt"
    actor_field = "receivedBy"
    filterset_fields = ("grnNumber", "purchaseOrder")
    http_method_names = ["get", "post", "head", "options"]

    def validate_item(self, item):
        received = item.get("receivedQuantity", 0)
        accepted = item.get("acceptedQuantity", 0)
        rejected = item.get("rejectedQuantity", 0)
        if min(received, accepted, rejected) < 0 or accepted + rejected > received:
            raise ValidationError({"items": "Receipt quantities are inconsistent."})

    def validate_document(self, serializer, items):
        po = PurchaseOrder.objects.select_for_update().get(pk=serializer.validated_data["purchaseOrder"].pk)
        require_related(Location, po.locationId, po.organization_id, "locationId")
        require_related(Vendor, po.vendorId, po.organization_id, "vendorId")
        if po.status in ("CANCELLED", "RECEIVED", "DRAFT"):
            raise ValidationError({"purchaseOrder": "The order cannot receive goods in its current state."})
        requested = {}
        for item in items:
            product_id = item["productId"]
            requested[product_id] = requested.get(product_id, 0) + item.get("acceptedQuantity", 0)
        for product_id, quantity in requested.items():
            ordered = po.items.filter(productId=product_id).aggregate(total=Sum("quantity"))["total"]
            if ordered is None:
                raise ValidationError({"items": "The product is outside the purchase order."})
            accepted = GoodsReceiptItemSerializer.Meta.model.objects.filter(
                goodsReceipt__purchaseOrder=po, goodsReceipt__organization_id=po.organization_id,
                productId=product_id,
            ).aggregate(total=Sum("acceptedQuantity"))["total"] or 0
            if accepted + quantity > ordered:
                raise ValidationError({"items": "Accepted quantity exceeds the purchase order."})
        po.status = "PARTIALLY_RECEIVED"
        po.save(update_fields=["status", "updatedAt"])

    def on_item_created(self, document, item):
        if item.acceptedQuantity <= 0:
            return
        stock = get_stock(
            document.organization_id, item.productId, document.purchaseOrder.locationId, batch=item.batchNumber,
        )
        before = stock.quantityAvailable
        stock.quantityAvailable += item.acceptedQuantity
        stock.manufacturingDate = item.manufacturingDate or stock.manufacturingDate
        stock.expiryDate = item.expiryDate or stock.expiryDate
        stock.save(update_fields=["quantityAvailable", "manufacturingDate", "expiryDate", "lastUpdated"])
        record_transaction(
            stock, "PURCHASE_RECEIPT", document.grnNumber, item.acceptedQuantity, before,
            self.ctx.user_id, receipt=True,
        )


def get_stock(org_id, product, location, *, vendor=None, batch=None):
    matches = StockLevel.objects.select_for_update().filter(
        organization_id=org_id, productId=product, locationId=location, vendorId=vendor, batchNumber=batch,
    )
    rows = list(matches[:2])
    if len(rows) > 1:
        raise ValidationError("Duplicate stock records require reconciliation.")
    if rows:
        return rows[0]
    return StockLevel.objects.create(
        organization_id=org_id, productId=product, locationId=location, vendorId=vendor, batchNumber=batch,
    )


class StockLevelViewSet(InventoryViewSet):
    queryset = StockLevel.objects.all()
    serializer_class = StockLevelSerializer
    employee_read = True
    filterset_fields = ("productId", "vendorId", "locationId")

    def perform_update(self, serializer):
        instance = serializer.instance
        if instance.quantityReserved and any(
            serializer.validated_data.get(field, getattr(instance, field)) != getattr(instance, field)
            for field in ("productId", "locationId", "vendorId", "batchNumber")
        ):
            raise ValidationError("Stock with active reservations cannot be reassigned.")
        if serializer.validated_data.get("quantityAvailable", instance.quantityAvailable) < instance.quantityReserved:
            raise ValidationError("Available stock cannot be below the reserved quantity.")
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        if instance.quantityAvailable or instance.quantityReserved:
            raise ValidationError("Only empty stock records can be deleted.")
        super().perform_destroy(instance)

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def add_stock(self, request):
        org_id = self.ctx.organization_id
        product = require_related(Product, request.data.get("productId"), org_id, "productId")
        location = require_related(Location, request.data.get("locationId"), org_id, "locationId")
        vendor_id = request.data.get("vendorId")
        if vendor_id == "none":
            vendor_id = None
        if vendor_id:
            require_related(Vendor, vendor_id, org_id, "vendorId")
        quantity = IntegerField(min_value=1).run_validation(request.data.get("quantityToAdd"))
        row = get_stock(org_id, product.pk, location.pk, vendor=vendor_id)
        before = row.quantityAvailable
        row.quantityAvailable += quantity
        row.save(update_fields=["quantityAvailable", "lastUpdated"])
        record_transaction(row, "ADJUSTMENT_IN", None, quantity, before, self.ctx.user_id, receipt=True)
        return Response(self.get_serializer(row).data)


class ProductOrderViewSet(InventoryViewSet):
    queryset = ProductOrder.objects.all()
    serializer_class = ProductOrderSerializer
    employee_read = True
    employee_book = True
    filterset_fields = ("employeeId", "status")
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        queryset = super().get_queryset()
        if not is_admin_or_global(self.ctx.principal):
            employees = get_authorized_employee_queryset(self.ctx)
            queryset = queryset.filter(employeeId__in=employees.values("pk"))
        return queryset

    @atomic_booking
    def perform_create(self, serializer):
        org_id = self.organization_for_write(serializer)
        if self.ctx.principal.organization_id != org_id:
            raise PermissionDenied("Only an employee of the organization can book stock.")
        self.validate_related(serializer, org_id)
        data = serializer.validated_data
        product = require_related(Product, data["productId"], org_id, "productId")
        if product.status != "Active":
            raise ValidationError({"productId": "The product is inactive."})
        stocks = StockLevel.objects.select_for_update().filter(
            organization_id=org_id, productId=product.pk,
            locationId__in=Location.objects.filter(organization_id=org_id).values("pk"),
        ).filter(Q(vendorId__isnull=True) | Q(vendorId="") | Q(vendorId__in=Vendor.objects.filter(
            organization_id=org_id, status="Active",
        ).values("pk"))).order_by("pk")
        for field in ("vendorId", "locationId"):
            if data.get(field):
                stocks = stocks.filter(**{field: data[field]})
        order = serializer.save(
            organization_id=org_id, status="pending", employeeId=self.ctx.user_id,
            totalPrice=product.sellingPrice * data["quantity"],
        )
        remaining = order.quantity
        for stock in stocks:
            quantity = min(remaining, max(0, stock.quantityAvailable - stock.quantityReserved))
            if not quantity:
                continue
            stock.quantityReserved += quantity
            stock.save(update_fields=["quantityReserved", "lastUpdated"])
            record_transaction(
                stock, "ORDER_RESERVATION", order.pk, quantity, stock.quantityAvailable,
                self.ctx.user_id, remarks=stock.pk,
            )
            remaining -= quantity
            if remaining == 0:
                break
        if remaining:
            raise ValidationError("Insufficient stock available for this product.")
        Alert.objects.create(
            organization_id=org_id, type="new_order", message="New product order placed.",
            severity="medium", relatedEntityId=order.pk, relatedEntityType="order",
        )

    @atomic_booking
    def perform_update(self, serializer):
        if not is_admin_or_global(self.ctx.principal) or set(self.request.data) != {"status"}:
            raise PermissionDenied("Only an administrator can approve or reject a scoped order.")
        order = ProductOrder.objects.select_for_update().get(pk=serializer.instance.pk)
        destination = serializer.validated_data.get("status")
        if order.status == destination:
            return
        if order.status != "pending" or destination not in ("approved", "rejected"):
            raise ValidationError({"status": "Only pending orders can be approved or rejected."})
        self.validate_related(serializer, order.organization_id)
        result, allocations = verify_reservations(order, lock=True)
        if result != "verified_reservations":
            raise ValidationError("This order requires reservation reconciliation before it can be changed.")
        for stock, quantity in allocations:
            before = stock.quantityAvailable
            stock.quantityReserved -= quantity
            if destination == "approved":
                stock.quantityAvailable -= quantity
            stock.save(update_fields=["quantityAvailable", "quantityReserved", "lastUpdated"])
            record_transaction(
                stock, "SALES" if destination == "approved" else "ORDER_RELEASE",
                order.pk, quantity, before, self.ctx.user_id,
            )
        serializer.instance = order
        serializer.save()


class VendorProductViewSet(InventoryViewSet):
    queryset = VendorProduct.objects.all()
    serializer_class = VendorProductSerializer
    filterset_fields = ("vendorId", "productId", "status")
    vendor_read = True
    vendor_actions = ("create", "partial_update")

    def perform_create(self, serializer):
        if self.ctx.principal.principal_type == "vendor":
            data = serializer.validated_data
            if data.get("vendorId") not in (None, self.ctx.user_id):
                raise PermissionDenied("Use your own vendor account.")
            require_related(Product, data["productId"], self.ctx.organization_id, "productId")
            serializer.save(
                vendorId=self.ctx.user_id, organization_id=self.ctx.organization_id,
                status="DRAFT", rejectionReason=None,
            )
            return
        if not serializer.validated_data.get("vendorId"):
            raise ValidationError({"vendorId": "Select a vendor in your organization."})
        super().perform_create(serializer)

    def perform_update(self, serializer):
        instance = serializer.instance
        data = serializer.validated_data
        for field in ("vendorId", "productId"):
            if data.get(field, getattr(instance, field)) != getattr(instance, field):
                raise ValidationError({field: "The proposed vendor and product are fixed."})
        if self.ctx.principal.principal_type == "vendor":
            allowed = {"purchasePrice", "vendorSku", "minimumOrderQuantity", "leadTimeDays", "status"}
            if (
                set(self.request.data) - allowed or instance.status not in ("DRAFT", "REQUESTED", "REJECTED")
                or data.get("status") != "SUBMITTED"
            ):
                raise PermissionDenied("Vendors can submit a draft or requested quote for review.")
        super().perform_update(serializer)


class InventoryTransactionViewSet(InventoryViewSet):
    queryset = InventoryTransaction.objects.all()
    serializer_class = InventoryTransactionSerializer
    http_method_names = ["get", "head", "options"]
    filterset_fields = ("locationId", "productId", "batchNumber", "transactionType", "date")
