from rest_framework import serializers
from core.authorization import get_authorized_employee_queryset, resolve_auth_context
from .models import Distributor, Territory, SalesExecutive, SalesTarget, DistributorLink, Lead, Customer

class OwnedCRMSerializer(serializers.ModelSerializer):
    def get_fields(self):
        fields = super().get_fields()
        for key in ("organization", "sales_employee", "employee", "sales_territory", "sales_employees"):
            if key in fields:
                fields[key].read_only = True
                fields[key].required = False
        view = self.context.get("view")
        if view is not None and hasattr(view, "ctx") and "distributorId" in fields:
            field = fields["distributorId"]
            if isinstance(field, serializers.PrimaryKeyRelatedField):
                field.queryset = Distributor.objects.filter(organization_id=view.ctx.organization_id)
        return fields


class DistributorDirectorySerializer(OwnedCRMSerializer):
    class Meta:
        model = Distributor
        fields = ("id", "distributorId", "firmName", "activeStatus")


class DistributorSerializer(OwnedCRMSerializer):
    class Meta:
        model = Distributor
        fields = '__all__'

class TerritorySerializer(OwnedCRMSerializer):
    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.organization_id:
            data["assignedSalesExecutiveId"] = instance.sales_employee_id
            legacy_ids = data.get("linkedDistributorIds")
            data["linkedDistributorIds"] = list(Distributor.objects.filter(
                organization_id=instance.organization_id, pk__in=legacy_ids if isinstance(legacy_ids, list) else [],
            ).values_list("pk", flat=True))
        return data

    class Meta:
        model = Territory
        fields = '__all__'

class SalesExecutiveSerializer(serializers.ModelSerializer):
    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["assignedTerritoryIds"] = list(Territory.objects.filter(
            organization_id=instance.employeeId.organization_id, sales_employee_id=instance.employeeId_id,
        ).values_list("pk", flat=True)) if instance.employeeId.organization_id else []
        return data

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if request is not None:
            fields["employeeId"].queryset = get_authorized_employee_queryset(resolve_auth_context(request))
        return fields

    class Meta:
        model = SalesExecutive
        fields = '__all__'

class SalesTargetSerializer(OwnedCRMSerializer):
    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.organization_id:
            data.update(employeeId=instance.employee_id, territoryId=instance.sales_territory_id)
        return data

    class Meta:
        model = SalesTarget
        fields = '__all__'

class DistributorLinkSerializer(OwnedCRMSerializer):
    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.organization_id:
            data["assignedTerritoryId"] = instance.sales_territory_id
            data["assignedSalesExecutiveIds"] = list(instance.sales_employees.filter(
                organization_id=instance.organization_id,
            ).values_list("pk", flat=True))
        return data

    class Meta:
        model = DistributorLink
        fields = '__all__'

class LeadSerializer(OwnedCRMSerializer):
    class Meta:
        model = Lead
        fields = '__all__'

class CustomerSerializer(OwnedCRMSerializer):
    class Meta:
        model = Customer
        fields = '__all__'
