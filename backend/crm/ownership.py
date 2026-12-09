"""Tenant and assignment scope for verified CRM rows and reports."""
from django.db.models import Exists, F, OuterRef, Q

from core.authorization import get_authorized_employee_queryset, is_admin_or_global, is_manager_or_admin

from .models import Distributor, DistributorLink, SalesTarget, Territory


def is_sales_staff(ctx):
    return is_manager_or_admin(ctx.principal) or ctx.role_code == "SALES_EXEC"


def scoped_crm(ctx, queryset):
    if ctx.principal.principal_type != "employee" or not is_sales_staff(ctx):
        return queryset.none()
    queryset = queryset.filter(organization__isnull=False, organization__is_deleted=False)
    if ctx.organization_id:
        queryset = queryset.filter(organization_id=ctx.organization_id)
    elif not ctx.is_global_admin:
        return queryset.none()

    model = queryset.model
    if model is SalesTarget:
        queryset = queryset.filter(
            employee__isnull=False, sales_territory__organization_id=F("organization_id"),
        )
    elif model is DistributorLink:
        queryset = queryset.filter(
            distributorId__organization_id=F("organization_id"),
            sales_territory__organization_id=F("organization_id"),
        )

    if is_admin_or_global(ctx.principal):
        return queryset

    employees = get_authorized_employee_queryset(ctx).values("pk")
    if model is Territory:
        return queryset.filter(sales_employee_id__in=employees)
    if model is SalesTarget:
        return queryset.filter(employee_id__in=employees)
    if model is DistributorLink:
        return queryset.filter(
            Q(sales_territory__sales_employee_id__in=employees) | Q(sales_employees__in=employees)
        ).distinct()
    if model is Distributor:
        links = scoped_crm(ctx, DistributorLink.objects.filter(distributorId_id=OuterRef("pk")))
        return queryset.filter(Exists(links))
    return queryset.none()
