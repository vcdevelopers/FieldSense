"""Server-derived RBAC, organization isolation, and object-scope helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from django.db.models import Q, QuerySet
from rest_framework import exceptions

from core.authentication import AuthenticatedPrincipal
from core.models import Employee, Organization

MANAGER_ROLES = {
    "ADMIN",
    "MANAGER",
    "SR_MGR",
    "HEAD",
    "SITE_ADMIN",
    "REGIONAL_MANAGER",
    "REGIONAL_M",
    "REGION_MANAGER",
}


@dataclass(frozen=True)
class AuthScopeContext:
    principal: AuthenticatedPrincipal
    user_id: str
    role_code: str
    organization_id: Optional[str]
    is_global_admin: bool


def is_manager_or_admin(principal: AuthenticatedPrincipal | None) -> bool:
    if not principal or not getattr(principal, "is_authenticated", False):
        return False
    if principal.is_global_admin:
        return True
    return (principal.role_code or "").upper() in MANAGER_ROLES


def is_admin_or_global(principal: AuthenticatedPrincipal | None) -> bool:
    if not principal or not getattr(principal, "is_authenticated", False):
        return False
    if principal.is_global_admin:
        return True
    return (principal.role_code or "").upper() == "ADMIN"


def resolve_auth_context(request) -> AuthScopeContext:
    """Resolve verified identity, role, and validated organization scope from request.user.

    - Never trusts X-User-Id or X-User-Role.
    - Only Global Superadmins may select an active organization context via X-Organization-Id
      or ?organizationId=..., and the target Organization must exist and be active.
    - All other principals are strictly locked to their DB organization_id.
    """
    principal = getattr(request, "user", None)
    if not principal or not isinstance(principal, AuthenticatedPrincipal) or not principal.is_authenticated:
        raise exceptions.NotAuthenticated("Authentication credentials were not provided.")

    selected_org_id = principal.organization_id
    if principal.is_global_admin:
        requested_org = (
            request.headers.get("X-Organization-Id")
            or request.query_params.get("organizationId")
            or ""
        ).strip()
        if requested_org and requested_org.lower() not in ("null", "none", "undefined"):
            org = Organization.objects.filter(id=requested_org, is_deleted=False).first()
            if not org:
                raise exceptions.PermissionDenied("Invalid or inactive organization scope.")
            selected_org_id = str(org.id)
        else:
            selected_org_id = None

    return AuthScopeContext(
        principal=principal,
        user_id=principal.principal_id,
        role_code=(principal.role_code or "").upper(),
        organization_id=selected_org_id,
        is_global_admin=principal.is_global_admin,
    )


def get_authorized_employee_queryset(ctx: AuthScopeContext) -> QuerySet[Employee]:
    """Return the Employee queryset authorized for the given AuthScopeContext."""
    qs = Employee.objects.select_related("roleId", "departmentId", "siteId", "organization").filter(
        is_deleted=False
    )

    if ctx.principal.principal_type == "vendor":
        return qs.none()

    if ctx.is_global_admin:
        if ctx.organization_id:
            return qs.filter(organization_id=ctx.organization_id)
        return qs

    if not ctx.organization_id:
        # Organization-less non-global-admin employees may only see themselves
        return qs.filter(id=ctx.user_id)

    qs = qs.filter(organization_id=ctx.organization_id)
    req_emp: Employee | None = ctx.principal.employee
    admin_site_ids = list(req_emp.accessibleSites.values_list("id", flat=True)) if req_emp else []
    if ctx.role_code == "SITE_ADMIN" and req_emp and req_emp.siteId_id:
        admin_site_ids.append(req_emp.siteId_id)

    if ctx.role_code == "ADMIN":
        if admin_site_ids:
            return qs.filter(Q(siteId_id__in=admin_site_ids) | Q(id=ctx.user_id))
        return qs

    if ctx.role_code in ("SR_MGR", "HEAD"):
        if admin_site_ids:
            return qs.filter(Q(siteId_id__in=admin_site_ids) | Q(id=ctx.user_id))
        return qs

    if ctx.role_code == "MANAGER":
        team_q = Q(id=ctx.user_id) | Q(reportingManager=ctx.user_id)
        if admin_site_ids:
            team_q = Q(id=ctx.user_id) | (Q(reportingManager=ctx.user_id) & Q(siteId_id__in=admin_site_ids))
        return qs.filter(team_q)

    if ctx.role_code in ("REGIONAL_MANAGER", "REGIONAL_M", "REGION_MANAGER"):
        if req_emp and req_emp.region:
            return qs.filter(
                Q(id=ctx.user_id) | Q(region=req_emp.region) | Q(siteId__region=req_emp.region)
            )
        return qs.filter(id=ctx.user_id)

    if ctx.role_code == "SITE_ADMIN" or admin_site_ids:
        if admin_site_ids:
            return qs.filter(Q(id=ctx.user_id) | Q(siteId_id__in=admin_site_ids))
        return qs.filter(id=ctx.user_id)

    # Regular Employee (or any unrecognized role): self only
    return qs.filter(id=ctx.user_id)


def get_authorized_employee_scope(ctx: AuthScopeContext) -> tuple[set[str], set[str], set[str]]:
    """Return (employee_codes, employee_uuids, employee_names) for ops filtering."""
    rows = get_authorized_employee_queryset(ctx).values_list("employeeId", "id", "fullName")
    codes: set[str] = set()
    uuids: set[str] = set()
    names: set[str] = set()
    for code, uid, name in rows:
        if code:
            codes.add(code)
        if uid:
            uuids.add(str(uid))
        if name:
            names.add(name)
    return codes, uuids, names
