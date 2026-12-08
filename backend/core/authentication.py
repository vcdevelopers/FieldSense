"""Server-side session authentication and principal resolution for FieldSense."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from django.middleware.csrf import CsrfViewMiddleware
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication
import hmac

from core.services.password_service import compute_password_fingerprint

SESSION_AUTH_KEY = "_fieldsense_auth"


@dataclass
class AuthenticatedPrincipal:
    """DRF-compatible authenticated principal resolved from a server-side session."""

    principal_type: str  # "employee" | "vendor"
    principal_id: str
    email: str
    full_name: str
    role_code: str
    organization_id: Optional[str]
    is_global_admin: bool
    employee: Optional[object] = None
    vendor: Optional[object] = None

    @property
    def is_authenticated(self) -> bool:
        return True

    @property
    def is_anonymous(self) -> bool:
        return False

    @property
    def id(self) -> str:
        return self.principal_id

    @property
    def pk(self) -> str:
        return self.principal_id

    @property
    def employee_code(self) -> Optional[str]:
        if self.employee is not None:
            return getattr(self.employee, "employeeId", None)
        return self.principal_id


class _CSRFCheck(CsrfViewMiddleware):
    def _reject(self, request, reason):
        return reason


def enforce_csrf(request) -> None:
    """Enforce Django CSRF validation on unsafe HTTP methods."""
    check = _CSRFCheck(lambda req: None)
    check.process_request(request)
    reason = check.process_view(request, None, (), {})
    if reason:
        raise exceptions.PermissionDenied(f"CSRF Failed: {reason}")


def legacy_vendor_credential(vendor):
    """Block the former shared credential, including hashes already stored for it."""
    from django.core.cache import cache
    from core.services.password_service import verify_password

    key = "legacy_vendor_credential:" + compute_password_fingerprint(vendor.password)
    result = cache.get(key)
    if result is None:
        result, _ = verify_password("Vendor@123", vendor.password)
        cache.set(key, result, 300)
    return result


def resolve_principal_from_session(request) -> Optional[AuthenticatedPrincipal]:
    """Resolve and validate the current principal from request.session and the database."""
    session = getattr(request, "session", None)
    if session is None:
        return None

    auth_payload = session.get(SESSION_AUTH_KEY)
    if not isinstance(auth_payload, dict):
        return None

    principal_type = auth_payload.get("principal_type")
    principal_id = auth_payload.get("principal_id")
    session_pwd_fp = auth_payload.get("pwd_fp")
    if not principal_type or not principal_id:
        return None

    if principal_type == "employee":
        from core.models import Employee

        employee = (
            Employee.objects.select_related("roleId", "departmentId", "organization", "siteId", "vendor_profile")
            .filter(id=principal_id, is_deleted=False)
            .first()
        )
        if not employee:
            raise exceptions.AuthenticationFailed("Session is no longer valid.")
        if (employee.roleId and employee.roleId.roleCode.upper() == "VENDOR") or hasattr(employee, "vendor_profile"):
            raise exceptions.AuthenticationFailed("Vendor accounts require a vendor session.")
        if not employee.accountStatus:
            raise exceptions.AuthenticationFailed("Account is disabled.")
        if employee.organization and employee.organization.is_deleted:
            raise exceptions.AuthenticationFailed("Organization is inactive.")
        if not session_pwd_fp or not hmac.compare_digest(
            str(session_pwd_fp), compute_password_fingerprint(employee.password)
        ):
            raise exceptions.AuthenticationFailed("Session is no longer valid due to credential change.")

        role_code = employee.roleId.roleCode if employee.roleId else "NONE"
        org_id = str(employee.organization.id) if employee.organization else None
        is_global_admin = bool(
            getattr(employee, "is_global_admin", False)
            and employee.organization is None
            and role_code.upper() == "ADMIN"
        )

        return AuthenticatedPrincipal(
            principal_type="employee",
            principal_id=str(employee.id),
            email=employee.email,
            full_name=employee.fullName,
            role_code=role_code,
            organization_id=org_id,
            is_global_admin=is_global_admin,
            employee=employee,
        )

    if principal_type == "vendor":
        from inventory.models import Vendor

        vendor = (
            Vendor.objects.select_related("organization", "user")
            .filter(id=principal_id)
            .first()
        )
        if not vendor:
            raise exceptions.AuthenticationFailed("Session is no longer valid.")
        if legacy_vendor_credential(vendor):
            raise exceptions.AuthenticationFailed("The vendor password must be reset.")
        if vendor.status != "Active":
            raise exceptions.AuthenticationFailed("Vendor account is not active.")
        if vendor.organization and vendor.organization.is_deleted:
            raise exceptions.AuthenticationFailed("Organization is inactive.")
        if not session_pwd_fp or not hmac.compare_digest(
            str(session_pwd_fp), compute_password_fingerprint(vendor.password)
        ):
            raise exceptions.AuthenticationFailed("Session is no longer valid due to credential change.")

        return AuthenticatedPrincipal(
            principal_type="vendor",
            principal_id=str(vendor.id),
            email=vendor.email,
            full_name=vendor.contactPerson or vendor.name,
            role_code="VENDOR",
            organization_id=str(vendor.organization.id) if vendor.organization else None,
            is_global_admin=False,
            vendor=vendor,
        )

    return None


class EmployeeSessionAuthentication(BaseAuthentication):
    """DRF authentication class backed exclusively by verified Django server-side sessions.

    Never trusts X-User-Id, X-User-Role, or X-Organization-Id headers.
    """

    def authenticate(self, request):
        principal = resolve_principal_from_session(request)
        if principal is None:
            return None

        # Enforce CSRF on all authenticated unsafe requests
        enforce_csrf(request._request if hasattr(request, "_request") else request)
        return (principal, request.session.session_key)

    def authenticate_header(self, request):
        return "Session"
