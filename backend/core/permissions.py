"""Reusable DRF permission classes for server-verified FieldSense principals."""

from rest_framework.permissions import BasePermission

MANAGER_ROLES = {
    "ADMIN",
    "MANAGER",
    "SR_MGR",
    "HEAD",
    "SITE_ADMIN",
    "REGIONAL_MANAGER",
    "REGIONAL_M",
}


class IsAuthenticatedPrincipal(BasePermission):
    """Allow access only to requests authenticated via EmployeeSessionAuthentication."""

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return bool(user and getattr(user, "is_authenticated", False))


class IsEmployeePrincipal(BasePermission):
    """Allow access only to authenticated employee principals (never vendors)."""

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return bool(
            user
            and getattr(user, "is_authenticated", False)
            and getattr(user, "principal_type", None) == "employee"
        )


class IsManagerOrAdminPrincipal(BasePermission):
    """Allow access only to authenticated managers, site/regional admins, or global admins."""

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not (user and getattr(user, "is_authenticated", False)):
            return False
        if getattr(user, "is_global_admin", False):
            return True
        role_code = (getattr(user, "role_code", "") or "").upper()
        return role_code in MANAGER_ROLES


class IsAdminPrincipal(BasePermission):
    """Allow access only to authenticated organization admins or global superadmins."""

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not (user and getattr(user, "is_authenticated", False)):
            return False
        if getattr(user, "is_global_admin", False):
            return True
        return (getattr(user, "role_code", "") or "").upper() == "ADMIN"
