from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied, ValidationError

from core.authentication import EmployeeSessionAuthentication
from core.authorization import get_authorized_employee_queryset, is_admin_or_global, resolve_auth_context
from core.permissions import IsAuthenticatedPrincipal, IsEmployeePrincipal

from .models import Customer, Distributor, DistributorLink, Lead, SalesExecutive, SalesTarget, Territory
from .ownership import is_sales_staff, scoped_crm
from .serializers import (
    CustomerSerializer, DistributorDirectorySerializer, DistributorLinkSerializer, DistributorSerializer,
    LeadSerializer, SalesExecutiveSerializer, SalesTargetSerializer, TerritorySerializer,
)


class CRMViewSet(viewsets.ModelViewSet):
    authentication_classes = [EmployeeSessionAuthentication]
    permission_classes = [IsAuthenticatedPrincipal, IsEmployeePrincipal]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.ctx = resolve_auth_context(request)

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.ctx.is_global_admin and not self.ctx.organization_id:
            # Global View is the restricted historical review surface. Reports use scoped_crm directly.
            return queryset.filter(Q(organization__isnull=True) | Q(pk__in=scoped_crm(self.ctx, queryset).values("pk")))
        return scoped_crm(self.ctx, queryset)

    def require_administrator(self):
        if not is_admin_or_global(self.ctx.principal) or not self.ctx.organization_id:
            raise PermissionDenied("An administrator in an active organization is required.")

    @transaction.atomic
    def perform_create(self, serializer):
        self.require_administrator()
        self.save_owned(serializer)

    @transaction.atomic
    def perform_update(self, serializer):
        self.require_administrator()
        self.save_owned(serializer)

    def save_owned(self, serializer):
        serializer.save(organization_id=self.ctx.organization_id)

    def perform_destroy(self, instance):
        self.require_administrator()
        try:
            instance.delete()
        except ProtectedError as exc:
            raise ValidationError("This record is referenced by other CRM records.") from exc

    def employee_assignment(self, identifier, field):
        employees = get_authorized_employee_queryset(self.ctx).select_related(None).select_for_update()
        # Compatibility: some existing selectors send a SalesExecutive profile ID.
        profile = SalesExecutive.objects.filter(pk=identifier).values("employeeId_id")
        employee = employees.filter(Q(pk=identifier) | Q(pk__in=profile)).first()
        if employee is None:
            raise ValidationError({field: "Select an employee in your authorized organization."})
        return employee

    def territory_assignment(self, identifier, field):
        territory = Territory.objects.filter(pk=identifier, organization_id=self.ctx.organization_id).first()
        if territory is None:
            raise ValidationError({field: "Select a territory in your organization."})
        return territory


class DistributorViewSet(CRMViewSet):
    queryset = Distributor.objects.all()
    serializer_class = DistributorSerializer

    def get_serializer_class(self):
        return DistributorSerializer if is_admin_or_global(self.ctx.principal) else DistributorDirectorySerializer


class TerritoryViewSet(CRMViewSet):
    queryset = Territory.objects.all()
    serializer_class = TerritorySerializer

    def save_owned(self, serializer):
        data = serializer.validated_data
        fields = {"organization_id": self.ctx.organization_id}
        if "linkedDistributorIds" in data:
            ids = data["linkedDistributorIds"]
            if not isinstance(ids, list) or any(not isinstance(value, str) for value in ids):
                raise ValidationError({"linkedDistributorIds": "Select distributors in your organization."})
            if set(ids) != set(Distributor.objects.filter(
                pk__in=ids, organization_id=self.ctx.organization_id,
            ).values_list("pk", flat=True)):
                raise ValidationError({"linkedDistributorIds": "Select distributors in your organization."})
        if "assignedSalesExecutiveId" in data:
            identifier = data["assignedSalesExecutiveId"]
            employee = self.employee_assignment(identifier, "assignedSalesExecutiveId") if identifier else None
            fields["sales_employee"] = employee
            fields["assignedSalesExecutiveId"] = employee.pk if employee else None
        serializer.save(**fields)


class SalesExecutiveViewSet(CRMViewSet):
    queryset = SalesExecutive.objects.select_related("employeeId")
    serializer_class = SalesExecutiveSerializer

    def get_queryset(self):
        if not is_sales_staff(self.ctx):
            return self.queryset.none()
        if not (self.ctx.organization_id or self.ctx.is_global_admin):
            return self.queryset.none()
        return self.queryset.filter(employeeId__in=get_authorized_employee_queryset(self.ctx))

    def save_owned(self, serializer):
        existing = serializer.instance
        employee = serializer.validated_data.get("employeeId") or (existing.employeeId if existing else None)
        if employee is None or not get_authorized_employee_queryset(self.ctx).filter(pk=employee.pk).exists():
            raise ValidationError({"employeeId": "Select an employee in your authorized organization."})
        if existing and employee.pk != existing.employeeId_id:
            raise ValidationError({"employeeId": "A sales profile cannot be reassigned."})
        requested = serializer.validated_data.pop("assignedTerritoryIds", None)
        if requested is not None:
            if not isinstance(requested, list) or any(not isinstance(value, str) for value in requested):
                raise ValidationError({"assignedTerritoryIds": "Select territories in your organization."})
            territories = Territory.objects.select_for_update().filter(organization_id=self.ctx.organization_id)
            selected = list(territories.filter(pk__in=requested))
            if len(selected) != len(set(requested)) or any(
                territory.sales_employee_id not in (None, employee.pk) for territory in selected
            ):
                raise ValidationError({"assignedTerritoryIds": "Select unassigned territories in your organization."})
            territories.filter(sales_employee=employee).exclude(pk__in=requested).update(
                sales_employee=None, assignedSalesExecutiveId=None,
            )
            territories.filter(pk__in=requested).update(sales_employee=employee, assignedSalesExecutiveId=employee.pk)
        serializer.save(
            employeeId=employee, fullName=employee.fullName, email=employee.email,
            phone=employee.mobileNumber, reportingManagerId=employee.reportingManager,
        )


class SalesTargetViewSet(CRMViewSet):
    queryset = SalesTarget.objects.all()
    serializer_class = SalesTargetSerializer

    def save_owned(self, serializer):
        existing = serializer.instance
        data = serializer.validated_data
        identifier = data.get("employeeId", existing.employee_id if existing else None)
        territory_id = data.get("territoryId", existing.sales_territory_id if existing else None)
        employee = self.employee_assignment(identifier, "employeeId")
        territory = self.territory_assignment(territory_id, "territoryId")
        serializer.save(
            organization_id=self.ctx.organization_id, employee=employee, sales_territory=territory,
            employeeId=employee.pk, territoryId=territory.pk,
        )


class DistributorLinkViewSet(CRMViewSet):
    queryset = DistributorLink.objects.all()
    serializer_class = DistributorLinkSerializer

    def save_owned(self, serializer):
        data = serializer.validated_data
        existing = serializer.instance
        distributor = data.get("distributorId") or (existing.distributorId if existing else None)
        if distributor is None or distributor.organization_id != self.ctx.organization_id:
            raise ValidationError({"distributorId": "Select a distributor in your organization."})
        territory = self.territory_assignment(
            data.get("assignedTerritoryId", existing.sales_territory_id if existing else None),
            "assignedTerritoryId",
        )
        requested = data.get("assignedSalesExecutiveIds")
        fields = {}
        if requested is not None:
            if not isinstance(requested, list) or any(not isinstance(value, str) for value in requested):
                raise ValidationError({"assignedSalesExecutiveIds": "Select employees in your organization."})
            employees = {self.employee_assignment(value, "assignedSalesExecutiveIds").pk for value in requested}
            fields["assignedSalesExecutiveIds"] = sorted(employees)
        link = serializer.save(
            organization_id=self.ctx.organization_id, distributorId=distributor,
            firmName=distributor.firmName, sales_territory=territory, assignedTerritoryId=territory.pk,
            **fields,
        )
        if requested is not None:
            link.sales_employees.set(employees)


class LeadViewSet(CRMViewSet):
    queryset = Lead.objects.all()
    serializer_class = LeadSerializer


class CustomerViewSet(CRMViewSet):
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
