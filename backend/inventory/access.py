"""Inventory authorization using the existing FieldSense session principal."""
from django.db.models import Exists, OuterRef, Q
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import SAFE_METHODS

from core.authentication import EmployeeSessionAuthentication
from core.authorization import is_admin_or_global, resolve_auth_context
from core.permissions import IsAuthenticatedPrincipal

from .models import Category, Location, POSTerminal, Product, PurchaseOrder, UOM, Vendor

RELATED_MODELS = {
    "parentCategory": Category, "category": Category, "baseUnit": UOM, "uom": UOM,
    "productId": Product, "vendorId": Vendor, "locationId": Location,
    "linkedWarehouse": Location, "sourceLocationId": Location, "destinationLocationId": Location,
    "terminalId": POSTerminal, "purchaseOrder": PurchaseOrder,
}


def inventory_manager(ctx):
    return is_admin_or_global(ctx.principal) or ctx.role_code == "WH_MGR"


def require_related(model, pk, organization_id, field):
    value = model.objects.filter(pk=pk, organization_id=organization_id).first()
    if value is None:
        raise ValidationError({field: "Select a record in the same organization."})
    return value


class InventoryViewSet(viewsets.ModelViewSet):
    authentication_classes = [EmployeeSessionAuthentication]
    permission_classes = [IsAuthenticatedPrincipal]
    employee_read = False
    employee_book = False
    vendor_read = False
    vendor_actions = ()
    vendor_field = "vendorId"
    admin_only_write = False

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.ctx = ctx = resolve_auth_context(request)
        if ctx.principal.principal_type == "vendor":
            if not ctx.organization_id or (
                not (request.method in SAFE_METHODS and self.vendor_read)
                and self.action not in self.vendor_actions
            ):
                raise PermissionDenied("This operation is outside vendor access.")
            return
        if request.method in SAFE_METHODS and (self.employee_read or inventory_manager(ctx)):
            return
        if self.employee_book and self.action == "create" and request.method == "POST":
            return
        if not inventory_manager(ctx) or (self.admin_only_write and not is_admin_or_global(ctx.principal)):
            raise PermissionDenied("Inventory administration permission is required.")
        if not ctx.organization_id:
            raise PermissionDenied("Select an active organization before changing inventory.")

    def get_queryset(self):
        ctx = self.ctx
        queryset = super().get_queryset().filter(organization__isnull=False, organization__is_deleted=False)
        if ctx.organization_id:
            queryset = queryset.filter(organization_id=ctx.organization_id)
        elif not ctx.is_global_admin:
            return queryset.none()
        if ctx.principal.principal_type == "vendor":
            queryset = queryset.filter(**{self.vendor_field: ctx.user_id})

        filters = {
            key: self.request.query_params[key]
            for key in getattr(self, "filterset_fields", ())
            if self.request.query_params.get(key)
        }
        return self.verified_relationships(queryset.filter(**filters))

    def verified_relationships(self, queryset):
        for field in queryset.model._meta.concrete_fields:
            related = RELATED_MODELS.get(field.name)
            if related is None or (field.name == "productId" and queryset.model is Product):
                continue
            target = related.objects.filter(pk=OuterRef(field.attname), organization_id=OuterRef("organization_id"))
            condition = Exists(target)
            if field.null or field.blank:
                condition = Q(**{f"{field.attname}__isnull": True}) | Q(condition)
                if not field.is_relation:
                    condition |= Q(**{field.attname: ""})
            queryset = queryset.filter(condition)
        return queryset

    def organization_for_write(self, serializer):
        if serializer.instance is not None:
            return serializer.instance.organization_id
        if not self.ctx.organization_id:
            raise PermissionDenied("Select an active organization before changing inventory.")
        return self.ctx.organization_id

    def validate_related(self, serializer, organization_id):
        fields = serializer.fields
        for name, model in RELATED_MODELS.items():
            if name not in fields:
                continue
            # Product.productId is its catalog code. Category and UOM carry no product relation.
            if name == "productId" and serializer.Meta.model is Product:
                continue
            value = serializer.validated_data.get(name, getattr(serializer.instance, name, None))
            if value not in (None, ""):
                require_related(model, getattr(value, "pk", value), organization_id, name)

    def perform_create(self, serializer):
        org_id = self.organization_for_write(serializer)
        self.validate_related(serializer, org_id)
        serializer.save(organization_id=org_id)

    def perform_update(self, serializer):
        org_id = self.organization_for_write(serializer)
        self.validate_related(serializer, org_id)
        serializer.save(organization_id=org_id)

    def perform_destroy(self, instance):
        if not self.ctx.organization_id or instance.organization_id != self.ctx.organization_id:
            raise PermissionDenied("Select the record's organization before deleting it.")
        instance.delete()
