"""Scope Ops records by their verified tenant and employee references."""

from django.db.models import CharField, F, Q, Value
from django.db.models.functions import Cast, Replace
from rest_framework.exceptions import PermissionDenied

from core.authorization import get_authorized_employee_queryset, is_manager_or_admin
from core.models import Task


def scope_organization(ctx, queryset):
    if ctx.principal.principal_type != "employee":
        return queryset.none()
    if ctx.is_global_admin and not ctx.organization_id:
        return queryset.filter(organization__isnull=False)
    if not ctx.organization_id:
        return queryset.none()
    return queryset.filter(organization_id=ctx.organization_id)


def scope_employee(ctx, queryset, field="employee"):
    queryset = scope_organization(ctx, queryset)
    queryset = queryset.filter(**{f"{field}__isnull": False})
    if ctx.is_global_admin:
        return queryset
    return queryset.filter(
        **{
            f"{field}_id__in": get_authorized_employee_queryset(ctx).values("pk"),
            f"{field}__organization_id": F("organization_id"),
        }
    )


def scope_alerts(ctx, queryset):
    queryset = scope_organization(ctx, queryset).exclude(
        subject_employee__isnull=True, relatedEntityType__in=("employee", "meeting"),
    )
    if ctx.is_global_admin:
        return queryset
    general = Q(subject_employee__isnull=True, relatedEntityId__isnull=True)
    tasks = scope_organization(ctx, Task.objects.filter(is_deleted=False))
    if ctx.role_code != "ADMIN":
        tasks = tasks.filter(assignedEmployees__in=get_authorized_employee_queryset(ctx))
    task_ids = tasks.annotate(
        alert_key=Replace(Cast("pk", CharField()), Value("-"), Value("")),
    ).values("alert_key")
    queryset = queryset.alias(task_alert_key=Replace("relatedEntityId", Value("-"), Value("")))
    general |= Q(relatedEntityType="task", task_alert_key__in=task_ids)
    if is_manager_or_admin(ctx.principal):
        general |= Q(subject_employee__isnull=True, relatedEntityType__in=("order", "product"))
    return queryset.filter(
        general | Q(pk__in=scope_employee(ctx, queryset, "subject_employee").values("pk"))
    )


def employee_target(ctx, identifier=None):
    caller = ctx.principal.employee
    employees = get_authorized_employee_queryset(ctx).select_related(None).select_for_update()
    if identifier and is_manager_or_admin(ctx.principal):
        candidates = employees.filter(pk=identifier)
        target = candidates.first()
        if target is None and ctx.organization_id:
            target = employees.filter(employeeId=identifier).first()
    else:
        target = employees.filter(pk=caller.pk).first() if caller else None
    if target is None or not target.organization_id:
        raise PermissionDenied("A verified employee in the authorized organization is required.")
    return target
