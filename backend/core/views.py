from rest_framework import viewsets, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework.exceptions import PermissionDenied, ValidationError
from django.core.cache import cache
from django.db.models import Q
import datetime
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.core.mail import send_mail
from django.conf import settings
from django.middleware.csrf import get_token, rotate_token
from django.views.decorators.csrf import csrf_protect
from core.authentication import EmployeeSessionAuthentication, SESSION_AUTH_KEY
from core.authorization import (
    get_authorized_employee_queryset,
    is_admin_or_global,
    is_manager_or_admin,
    resolve_auth_context,
)
from core.permissions import IsAdminPrincipal, IsAuthenticatedPrincipal, IsManagerOrAdminPrincipal
from core.services.password_service import (
    compute_password_fingerprint,
    ensure_password_hashed,
    hash_raw_password,
    verify_password,
)
from .models import (
    Organization, Site, Role, Department, StatusMaster, Project, Employee, RolePermission, 
    ReportingManager, RegistrationRequest, Task, Document, PermissionRequest, RouteAnalytics, Territory
)
from .serializers import (
    OrganizationSerializer, SiteSerializer, RoleSerializer, DepartmentSerializer, 
    StatusMasterSerializer, ProjectSerializer, EmployeeSerializer, EmployeeListSerializer, RolePermissionSerializer, 
    ReportingManagerSerializer, RegistrationRequestSerializer, TaskSerializer, DocumentSerializer, PermissionRequestSerializer, RouteAnalyticsSerializer, TerritorySerializer
)

from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from django.contrib.auth.hashers import make_password

class OrganizationViewSet(viewsets.ModelViewSet):
    authentication_classes = [EmployeeSessionAuthentication]
    permission_classes = [IsAuthenticatedPrincipal]
    queryset = Organization.objects.all().prefetch_related(
        # PERF: Pre-fetch admins to avoid N+1 in OrganizationSerializer.get_admins
        'employee_set__roleId'
    )
    serializer_class = OrganizationSerializer
    
    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = super().get_queryset().filter(is_deleted=False)
        if ctx.is_global_admin:
            return queryset
        if ctx.organization_id:
            return queryset.filter(id=ctx.organization_id)
        return queryset.none()

    def perform_create(self, serializer):
        ctx = resolve_auth_context(self.request)
        if not ctx.is_global_admin:
            raise PermissionDenied("Only Global Superadmin can create organizations.")
        serializer.save()

    def perform_update(self, serializer):
        ctx = resolve_auth_context(self.request)
        if not ctx.is_global_admin:
            raise PermissionDenied("Only Global Superadmin can update organizations.")
        serializer.save()

    def perform_destroy(self, instance):
        ctx = resolve_auth_context(self.request)
        if not ctx.is_global_admin:
            raise PermissionDenied("Only Global Superadmin can delete organizations.")
        instance.is_deleted = True
        instance.save(update_fields=["is_deleted"])

    @action(detail=True, methods=['post'])
    def create_admin(self, request, pk=None):
        ctx = resolve_auth_context(request)
        org = self.get_object()
        if not (ctx.is_global_admin or (ctx.role_code == 'ADMIN' and str(org.id) == ctx.organization_id)):
            raise PermissionDenied("Not authorized to create an administrator for this organization.")
        name = request.data.get('name')
        email = request.data.get('email')
        password = request.data.get('password')
        site_ids = request.data.get('sites', [])

        if not all([name, email, password]):
            return Response({"error": "Name, email, and password are required"}, status=status.HTTP_400_BAD_REQUEST)

        if Employee.objects.filter(email=email).exists():
            return Response({"error": "Email already exists"}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Use or create an organization-scoped ADMIN role (never a global ADMIN role)
        role = Role.objects.filter(roleCode='ADMIN', organization=org, is_deleted=False).first()
        if not role:
            role = Role.objects.create(
                organization=org,
                roleCode='ADMIN',
                roleName='Organization Admin',
                roleType='Management',
                defaultDashboard='/master-setup',
                rolePriority=1,
                activeStatus=True,
            )

        # 2. Create the Employee (explicitly non-global)
        emp = Employee.objects.create(
            fullName=name,
            email=email,
            mobileNumber='0000000000',
            password=hash_raw_password(password),
            roleId=role,
            organization=org,
            is_global_admin=False,
            designation='Site Administrator' if site_ids else 'Organization Administrator',
            employmentType='Full-time',
            workMode='Office',
            joiningDate=timezone.now().date() if hasattr(timezone, 'now') else datetime.date.today(),
            accountStatus=True
        )

        if site_ids:
            try:
                emp.accessibleSites.set(site_ids)
            except Exception as e:
                print(f"Error setting accessibleSites: {e}")

        # 3. Send Email Notification
        subject = f"Welcome to {org.name} - Administrator Account"
        message = (
            f"Hello {name},\n\n"
            f"An administrator account has been created for you at {org.name}.\n\n"
            f"Here are your login credentials:\n"
            f"Role: Organization Administrator\n"
            f"Login ID (Email): {email}\n"
            f"Password: {password}\n\n"
            f"Please log in at https://fieldsense.vibecopilot.ai/login and change your password as soon as possible.\n\n"
            f"Best regards,\n"
            f"The Ops Hub Team"
        )
        try:
            send_mail(
                subject,
                message,
                settings.DEFAULT_FROM_EMAIL,
                [email],
                fail_silently=False,
            )
        except Exception as e:
            # We don't want to fail the whole request if email fails, but we can print it
            print(f"Failed to send email: {e}")

        return Response({
            "message": "Admin created successfully and email sent",
            "employeeId": emp.employeeId,
            "email": emp.email
        })

    @action(detail=True, methods=['delete'])
    def delete_admin(self, request, pk=None):
        ctx = resolve_auth_context(request)
        org = self.get_object()
        if not (ctx.is_global_admin or (ctx.role_code == 'ADMIN' and str(org.id) == ctx.organization_id)):
            raise PermissionDenied("Not authorized to delete an administrator for this organization.")
        admin_id = request.data.get('admin_id') or request.query_params.get('admin_id')
        if not admin_id:
             return Response({"error": "admin_id is required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            admin = Employee.objects.get(
                id=admin_id,
                organization=org,
                roleId__roleCode='ADMIN',
                is_global_admin=False,
            )
            admin.is_deleted = True
            admin.accountStatus = False
            admin.save(update_fields=["is_deleted", "accountStatus"])
            return Response({"message": "Admin deleted successfully"}, status=status.HTTP_200_OK)
        except Employee.DoesNotExist:
            return Response({"error": "Admin not found"}, status=status.HTTP_404_NOT_FOUND)

class BaseTenantViewSet(viewsets.ModelViewSet):
    authentication_classes = [EmployeeSessionAuthentication]
    permission_classes = [IsAuthenticatedPrincipal]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)

    def get_queryset(self):
        queryset = super().get_queryset()
        field_names = [f.name for f in queryset.model._meta.get_fields()]
        if 'is_deleted' in field_names:
            queryset = queryset.filter(is_deleted=False)

        ctx = resolve_auth_context(self.request)
        org_id = ctx.organization_id

        if ctx.principal.principal_type == 'vendor':
            vendor = ctx.principal.vendor
            if org_id and 'organization' in field_names:
                queryset = queryset.filter(organization_id=org_id)
            elif not ctx.is_global_admin and 'organization' in field_names:
                return queryset.none()

            if vendor:
                vendor_id = vendor.id
                if 'vendorId' in field_names:
                    queryset = queryset.filter(vendorId=vendor_id)
                elif 'vendor' in field_names:
                    queryset = queryset.filter(vendor_id=vendor_id)
                elif self.__class__.__name__ == 'VendorViewSet':
                    queryset = queryset.filter(id=vendor_id)
                else:
                    return queryset.none()
            else:
                return queryset.none()
            return queryset

        if not ctx.is_global_admin:
            if not org_id:
                return queryset.none()
            if 'organization' in field_names:
                queryset = queryset.filter(organization_id=org_id)
        elif org_id and 'organization' in field_names:
            queryset = queryset.filter(organization_id=org_id)

        req_emp = ctx.principal.employee
        if ctx.role_code == 'REGION_MANAGER' and req_emp and req_emp.region:
            if 'region' in field_names:
                queryset = queryset.filter(region=req_emp.region)

        return queryset

    def perform_create(self, serializer):
        ctx = resolve_auth_context(self.request)
        org_id = ctx.organization_id
        if org_id:
            try:
                org = Organization.objects.get(id=org_id, is_deleted=False)
                serializer.save(organization=org)
            except Organization.DoesNotExist:
                raise ValidationError("Invalid organization ID")
        else:
            raise ValidationError("Organization ID is required")

class SiteViewSet(BaseTenantViewSet):
    queryset = Site.objects.all()
    serializer_class = SiteSerializer

class TerritoryViewSet(BaseTenantViewSet):
    queryset = Territory.objects.all()
    serializer_class = TerritorySerializer

class RoleViewSet(BaseTenantViewSet):
    queryset = Role.objects.all()
    serializer_class = RoleSerializer

    def get_permissions(self):
        if getattr(self, 'action', None) in ('create', 'update', 'partial_update', 'destroy'):
            return [IsAuthenticatedPrincipal(), IsAdminPrincipal()]
        return super().get_permissions()

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = Role.objects.filter(is_deleted=False)
        if ctx.organization_id:
            return queryset.filter(Q(organization_id=ctx.organization_id) | Q(organization__isnull=True))
        if ctx.is_global_admin:
            return queryset
        return queryset.none()

    def perform_create(self, serializer):
        ctx = resolve_auth_context(self.request)
        if not ctx.is_global_admin and (serializer.validated_data.get('roleCode') or '').upper() == 'ADMIN':
            raise PermissionDenied("Only Global Superadmin can create ADMIN roles.")
        super().perform_create(serializer)

    def perform_update(self, serializer):
        ctx = resolve_auth_context(self.request)
        instance = self.get_object()
        if instance.organization is None and not ctx.is_global_admin:
            raise PermissionDenied("Only Global Superadmin can modify global template roles.")
        if not ctx.is_global_admin and (serializer.validated_data.get('roleCode') or instance.roleCode or '').upper() == 'ADMIN':
            raise PermissionDenied("Only Global Superadmin can modify ADMIN roles.")
        serializer.save()

    def perform_destroy(self, instance):
        ctx = resolve_auth_context(self.request)
        if instance.organization is None and not ctx.is_global_admin:
            raise PermissionDenied("Only Global Superadmin can delete global template roles.")
        instance.delete()

class DepartmentViewSet(BaseTenantViewSet):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer

class StatusMasterViewSet(BaseTenantViewSet):
    queryset = StatusMaster.objects.all()
    serializer_class = StatusMasterSerializer

class EmployeeViewSet(BaseTenantViewSet):
    queryset = Employee.objects.select_related('roleId', 'departmentId', 'siteId', 'organization').all()
    serializer_class = EmployeeSerializer

    def get_permissions(self):
        if getattr(self, 'action', None) in ('create', 'destroy'):
            return [IsAuthenticatedPrincipal(), IsManagerOrAdminPrincipal()]
        return super().get_permissions()

    def get_serializer_class(self):
        # Use lightweight serializer for list views — excludes password + base64 profilePhoto
        if self.action == 'list':
            return EmployeeListSerializer
        return EmployeeSerializer

    def _validate_role_assignment(self, ctx, role):
        if not role:
            return
        role_code = (role.roleCode or '').upper()
        if role_code == 'ADMIN' and role.organization is None:
            raise PermissionDenied("Global administrator role cannot be assigned via API.")
        if not ctx.is_global_admin and role.organization_id and str(role.organization_id) != ctx.organization_id:
            raise PermissionDenied("Cannot assign a role from another organization.")
        if not is_admin_or_global(ctx.principal):
            if role_code == 'ADMIN':
                raise PermissionDenied("Managers cannot assign administrator roles.")
            caller_emp = ctx.principal.employee
            caller_priority = getattr(getattr(caller_emp, 'roleId', None), 'rolePriority', None)
            if caller_priority is not None and role.rolePriority is not None and role.rolePriority < caller_priority:
                raise PermissionDenied("Cannot assign a role with higher privilege than your own.")

    def perform_create(self, serializer):
        ctx = resolve_auth_context(self.request)
        if not is_manager_or_admin(ctx.principal):
            raise PermissionDenied("Only managers or administrators can create employees.")
        role = serializer.validated_data.get('roleId')
        self._validate_role_assignment(ctx, role)
        super().perform_create(serializer)
        emp = serializer.instance
        from ops.models import Alert
        if emp.organization_id:
            Alert.objects.create(
                organization_id=emp.organization_id,
                subject_employee=emp,
                type='new_employee',
                message=f"New employee {emp.fullName} was created.",
                severity='low',
                relatedEntityId=emp.employeeId,
                relatedEntityType='employee',
            )
        password = self.request.data.get('password')
        if password and emp.email:
            try:
                from django.core.mail import send_mail
                from django.conf import settings
                subject = "Welcome to Field Senses - Your Account Details"
                message = (
                    f"Hello {emp.fullName},\n\n"
                    f"Your account has been created.\n\n"
                    f"Here are your login credentials:\n"
                    f"Email: {emp.email}\n"
                    f"Temporary Password: {password}\n\n"
                    f"Please log in at https://fieldsense.vibecopilot.ai/login and change your password as soon as possible.\n\n"
                    f"Best regards,\n"
                    f"The Field Senses Team"
                )
                send_mail(
                    subject,
                    message,
                    settings.DEFAULT_FROM_EMAIL,
                    [emp.email],
                    fail_silently=False,
                )
            except Exception as e:
                print(f"Failed to send email to employee: {e}")

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        return get_authorized_employee_queryset(ctx)

    def perform_update(self, serializer):
        ctx = resolve_auth_context(self.request)
        instance = self.get_object()
        if instance.is_global_admin and not ctx.is_global_admin:
            raise PermissionDenied("Cannot modify a Global Superadmin.")
        if not is_manager_or_admin(ctx.principal):
            if str(instance.id) != ctx.user_id:
                raise PermissionDenied("You can only update your own profile.")
            forbidden = {'roleId', 'organization', 'accountStatus', 'is_deleted', 'is_global_admin'}
            if any(k in self.request.data for k in forbidden):
                raise PermissionDenied("You are not authorized to modify role, organization, or account status.")
        else:
            if not is_admin_or_global(ctx.principal):
                target_role_code = (getattr(instance.roleId, 'roleCode', '') or '').upper()
                if target_role_code == 'ADMIN':
                    raise PermissionDenied("Managers cannot modify administrator accounts.")
                if str(instance.id) == ctx.user_id:
                    forbidden = {'roleId', 'organization', 'accountStatus', 'is_deleted', 'is_global_admin'}
                    if any(k in self.request.data for k in forbidden):
                        raise PermissionDenied("Managers cannot modify their own role, organization, or account status.")
            if 'roleId' in serializer.validated_data:
                self._validate_role_assignment(ctx, serializer.validated_data.get('roleId'))
            if not ctx.is_global_admin and 'organization' in serializer.validated_data:
                new_org = serializer.validated_data.get('organization')
                if new_org is None or str(new_org.id) != ctx.organization_id:
                    raise PermissionDenied("Cannot reassign employee to another organization.")
        serializer.save(is_global_admin=instance.is_global_admin)

    def perform_destroy(self, instance):
        ctx = resolve_auth_context(self.request)
        if not is_admin_or_global(ctx.principal):
            raise PermissionDenied("Only administrators can delete employees.")
        if instance.is_global_admin and not ctx.is_global_admin:
            raise PermissionDenied("Cannot delete a Global Superadmin.")
        instance.is_deleted = True
        instance.accountStatus = False
        instance.save(update_fields=["is_deleted", "accountStatus"])

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        
        if response.status_code == status.HTTP_201_CREATED:
            name = request.data.get('fullName')
            email = request.data.get('email')
            password = request.data.get('password')
            role_id = request.data.get('roleId')
            
            role_name = "Employee"
            if role_id:
                try:
                    role = Role.objects.get(id=role_id)
                    role_name = role.roleName
                except Role.DoesNotExist:
                    pass
            
            if name and email and password:
                subject = f"Welcome to Ops Hub - New Account Created"
                message = (
                    f"Dear {name},\n\n"
                    f"Welcome aboard! An account has been created for you on Ops Hub by the administrator.\n\n"
                    f"You have been assigned the role of: {role_name}\n\n"
                    f"Your login credentials are as follows:\n"
                    f"Login ID (Email): {email}\n"
                    f"Password: {password}\n\n"
                    f"Please log in at https://fieldsense.vibecopilot.ai/login at your earliest convenience and make sure to change your password for security purposes.\n\n"
                    f"We're excited to have you on the team!\n\n"
                    f"Best regards,\n"
                    f"Ops Hub Administration"
                )
                try:
                    send_mail(
                        subject,
                        message,
                        settings.DEFAULT_FROM_EMAIL,
                        [email],
                        fail_silently=False,
                    )
                except Exception as e:
                    print(f"Failed to send employee creation email: {e}")
                    
        return response

    @action(detail=True, methods=['post'])
    def change_password(self, request, pk=None):
        ctx = resolve_auth_context(request)
        emp = self.get_object()
        if emp.is_global_admin and not ctx.is_global_admin:
            raise PermissionDenied("Cannot change a Global Superadmin's password.")
        is_self = str(emp.id) == ctx.user_id
        is_org_admin = ctx.role_code == 'ADMIN' and str(emp.organization_id) == ctx.organization_id
        if not (ctx.is_global_admin or is_self or is_org_admin):
            raise PermissionDenied("Not authorized to change this user's password.")
        new_password = request.data.get('new_password')
        if not new_password:
            return Response({'error': 'New password is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        emp.password = hash_raw_password(new_password)
        emp.save(update_fields=['password'])
        return Response({'status': 'password updated'})

class RolePermissionViewSet(BaseTenantViewSet):
    queryset = RolePermission.objects.all()
    serializer_class = RolePermissionSerializer

    def get_permissions(self):
        if getattr(self, 'action', None) in ('create', 'update', 'partial_update', 'destroy', 'bulk_update'):
            return [IsAuthenticatedPrincipal(), IsAdminPrincipal()]
        return super().get_permissions()

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = RolePermission.objects.filter(is_deleted=False)
        if ctx.organization_id:
            return queryset.filter(Q(organization_id=ctx.organization_id) | Q(organization__isnull=True))
        if ctx.is_global_admin:
            return queryset
        return queryset.none()

    def perform_destroy(self, instance):
        ctx = resolve_auth_context(self.request)
        if not is_admin_or_global(ctx.principal):
            raise PermissionDenied("Only administrators can delete role permissions.")
        # The model has a boolean field named 'delete' which shadows the instance.delete() method.
        # So we must use the queryset to delete the instance.
        RolePermission.objects.filter(id=instance.id).delete()

    @action(detail=False, methods=['post'])
    def bulk_update(self, request):
        ctx = resolve_auth_context(request)
        if not is_admin_or_global(ctx.principal):
            raise PermissionDenied("Only administrators can update role permissions.")
        role_id = request.data.get('roleId')
        role_name = request.data.get('roleName')
        permissions = request.data.get('permissions', [])
        
        if not role_id or not role_name:
            return Response({"error": "roleId and roleName are required"}, status=status.HTTP_400_BAD_REQUEST)
            
        try:
            role = Role.objects.get(id=role_id, is_deleted=False)
        except Role.DoesNotExist:
            return Response({"error": "Role not found"}, status=status.HTTP_404_NOT_FOUND)

        if not ctx.is_global_admin:
            if role.organization_id and str(role.organization_id) != ctx.organization_id:
                raise PermissionDenied("Cannot modify permissions for another organization's role.")
            if (role.roleCode or '').upper() == 'ADMIN' and role.organization is None:
                raise PermissionDenied("Cannot modify Global Superadmin role permissions.")
            
        org_id = ctx.organization_id
        
        # Clear existing permissions for this role and tenant
        qs = RolePermission.objects.filter(roleId=role)
        if org_id and org_id != 'null':
            qs = qs.filter(organization_id=org_id)
        else:
            qs = qs.filter(organization__isnull=True)
            
        qs.delete()
        
        # Create new permissions
        org = None
        if org_id and org_id != 'null':
            try:
                org = Organization.objects.get(id=org_id)
            except Organization.DoesNotExist:
                pass
                
        new_perms = []
        for perm in permissions:
            new_perms.append(RolePermission(
                organization=org,
                roleId=role,
                roleName=role_name,
                module=perm.get('module'),
                view=perm.get('view', False),
                create=perm.get('create', False),
                edit=perm.get('edit', False),
                delete=perm.get('delete', False),
                approve=perm.get('approve', False),
                export=perm.get('export', False)
            ))
            
        RolePermission.objects.bulk_create(new_perms)
        
        return Response({"status": "success", "message": "Permissions updated"})

class ReportingManagerViewSet(BaseTenantViewSet):
    queryset = ReportingManager.objects.all()
    serializer_class = ReportingManagerSerializer


def get_user_permissions(employee):
    from core.models import RolePermission, UserPermission
    perms = {}
    # Base permissions from Role
    if employee.roleId:
        role_perms = RolePermission.objects.filter(roleId=employee.roleId, is_deleted=False)
        for rp in role_perms:
            perms[rp.module] = {
                'view': rp.view,
                'create': rp.create,
                'edit': rp.edit,
                'delete': rp.delete,
                'approve': rp.approve,
                'export': rp.export
            }
            
    # Overrides from UserPermission
    user_perms = UserPermission.objects.filter(employeeId=employee, is_deleted=False)
    for up in user_perms:
        perms[up.module] = {
            'view': up.view,
            'create': up.create,
            'edit': up.edit,
            'delete': up.delete,
            'approve': up.approve,
            'export': up.export
        }
    return perms

def _build_employee_profile(employee):
    roleCode = employee.roleId.roleCode if employee.roleId else "NONE"
    org_modules = employee.organization.modulesEnabled if employee.organization and employee.organization.modulesEnabled else []
    if isinstance(org_modules, str):
        import json
        try:
            org_modules = json.loads(org_modules)
        except Exception:
            org_modules = []
    modulesEnabled = list(org_modules) if isinstance(org_modules, list) else []

    if roleCode.lower() == 'admin' and employee.organization:
        sites = Site.objects.filter(organization=employee.organization)
        for site in sites:
            s_mod = site.modulesEnabled
            if s_mod:
                if isinstance(s_mod, str):
                    import json
                    try:
                        s_mod = json.loads(s_mod)
                    except Exception:
                        s_mod = []
                if isinstance(s_mod, list):
                    modulesEnabled.extend(s_mod)
        modulesEnabled = list(set(modulesEnabled))
    elif employee.siteId and employee.siteId.modulesEnabled:
        s_mod = employee.siteId.modulesEnabled
        if isinstance(s_mod, str):
            import json
            try:
                s_mod = json.loads(s_mod)
            except Exception:
                s_mod = []
        modulesEnabled = list(s_mod) if isinstance(s_mod, list) else []

    isGlobalAdmin = bool(
        getattr(employee, "is_global_admin", False)
        and employee.organization is None
        and roleCode.upper() == "ADMIN"
    )
    defaultDashboard = employee.roleId.defaultDashboard if employee.roleId else ""
    if isGlobalAdmin and not defaultDashboard:
        defaultDashboard = "organizations"

    return {
        "id": employee.id,
        "employeeId": employee.employeeId,
        "fullName": employee.fullName,
        "email": employee.email,
        "roleCode": roleCode,
        "departmentId": employee.departmentId.id if employee.departmentId else None,
        "organizationId": employee.organization.id if employee.organization else None,
        "isGlobalAdmin": isGlobalAdmin,
        "modulesEnabled": modulesEnabled,
        "defaultDashboard": defaultDashboard,
        "profilePhoto": employee.profilePhoto,
        "trackingEnabled": employee.trackingEnabled,
        "permissions": get_user_permissions(employee),
    }


def _build_vendor_profile(vendor):
    return {
        "id": vendor.id,
        "fullName": vendor.contactPerson or vendor.name,
        "email": vendor.email,
        "roleCode": "VENDOR",
        "departmentId": "vendor",
        "employeeId": vendor.id,
        "organizationId": vendor.organization.id if vendor.organization else None,
        "isGlobalAdmin": False,
        "modulesEnabled": ["VendorPortal"],
        "defaultDashboard": "vendor",
        "profilePhoto": None,
        "permissions": {
            "dashboard": {"view": True},
            "vendor_products": {"view": True, "create": True, "edit": True},
            "purchase_orders": {"view": True, "edit": True},
        },
    }


def _get_client_ip(request):
    if getattr(settings, "TRUST_PROXY_SSL_HEADER", False):
        xff = request.META.get("HTTP_X_FORWARDED_FOR")
        if xff:
            return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def _login_throttle_key(request, email: str) -> str:
    ip = _get_client_ip(request)
    normalized_email = (email or "").strip().lower()
    return f"auth_login_fail:{ip}:{normalized_email}"


class CsrfTokenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        token = get_token(request)
        return Response({"csrfToken": token})


@method_decorator(csrf_protect, name='dispatch')
class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        email = (request.data.get('email') or '').strip()
        password = request.data.get('password') or ''

        if not email or not password:
            return Response(
                {"error": "Invalid username or password", "code": "invalid_credentials"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        throttle_key = _login_throttle_key(request, email)
        ip_throttle_key = f"auth_login_ip_fail:{_get_client_ip(request)}"
        max_attempts = getattr(settings, "LOGIN_MAX_ATTEMPTS", 10)
        max_ip_attempts = getattr(settings, "LOGIN_IP_MAX_ATTEMPTS", 50)
        window_seconds = getattr(settings, "LOGIN_THROTTLE_SECONDS", 300)
        failed_attempts = cache.get(throttle_key, 0)
        ip_failed_attempts = cache.get(ip_throttle_key, 0)
        if failed_attempts >= max_attempts or ip_failed_attempts >= max_ip_attempts:
            return Response(
                {"error": "Too many login attempts. Please try again later.", "code": "rate_limited"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        employee = (
            Employee.objects.select_related("roleId", "departmentId", "organization", "siteId")
            .filter(email__iexact=email, is_deleted=False, vendor_profile__isnull=True)
            .exclude(roleId__roleCode__iexact="VENDOR")
            .first()
        )
        if employee:
            is_valid, needs_upgrade = verify_password(password, employee.password)
            if not is_valid:
                cache.set(throttle_key, failed_attempts + 1, timeout=window_seconds)
                cache.set(ip_throttle_key, ip_failed_attempts + 1, timeout=window_seconds)
                return Response(
                    {"error": "Invalid username or password", "code": "invalid_credentials"},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            if not employee.accountStatus:
                return Response(
                    {"error": "Account is disabled. Please contact administrator.", "code": "account_disabled"},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if employee.organization and employee.organization.is_deleted:
                return Response(
                    {"error": "Your organization is currently inactive. Please contact support.", "code": "organization_inactive"},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if needs_upgrade:
                employee.password = ensure_password_hashed(password)
                employee.save(update_fields=["password"])

            cache.delete(throttle_key)
            request.session.flush()
            request.session.cycle_key()
            rotate_token(request)
            request.session[SESSION_AUTH_KEY] = {
                "principal_type": "employee",
                "principal_id": str(employee.id),
                "pwd_fp": compute_password_fingerprint(employee.password),
            }
            return Response(_build_employee_profile(employee))

        from inventory.models import Vendor
        vendors = list(Vendor.objects.select_related("organization").filter(email__iexact=email)[:2])
        vendor = vendors[0] if len(vendors) == 1 else None
        if vendor:
            is_valid, needs_upgrade = verify_password(password, vendor.password)
            if not is_valid or password == "Vendor@123":
                cache.set(throttle_key, failed_attempts + 1, timeout=window_seconds)
                cache.set(ip_throttle_key, ip_failed_attempts + 1, timeout=window_seconds)
                return Response(
                    {"error": "Invalid username or password", "code": "invalid_credentials"},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            if vendor.status != 'Active':
                return Response(
                    {"error": "Vendor account is not active.", "code": "account_disabled"},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if vendor.organization and vendor.organization.is_deleted:
                return Response(
                    {"error": "Your organization is currently inactive. Please contact support.", "code": "organization_inactive"},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if needs_upgrade:
                vendor.password = ensure_password_hashed(password)
                vendor.save(update_fields=["password"])

            cache.delete(throttle_key)
            request.session.flush()
            request.session.cycle_key()
            rotate_token(request)
            request.session[SESSION_AUTH_KEY] = {
                "principal_type": "vendor",
                "principal_id": str(vendor.id),
                "pwd_fp": compute_password_fingerprint(vendor.password),
            }
            return Response(_build_vendor_profile(vendor))

        cache.set(throttle_key, failed_attempts + 1, timeout=window_seconds)
        cache.set(ip_throttle_key, ip_failed_attempts + 1, timeout=window_seconds)
        return Response(
            {"error": "Invalid username or password", "code": "invalid_credentials"},
            status=status.HTTP_401_UNAUTHORIZED,
        )


class MeView(APIView):
    authentication_classes = [EmployeeSessionAuthentication]
    permission_classes = [IsAuthenticatedPrincipal]

    def get(self, request):
        principal = request.user
        if principal.principal_type == "vendor" and principal.vendor is not None:
            return Response(_build_vendor_profile(principal.vendor))
        return Response(_build_employee_profile(principal.employee))


class LogoutView(APIView):
    authentication_classes = [EmployeeSessionAuthentication]
    permission_classes = [IsAuthenticatedPrincipal]

    def post(self, request):
        request.session.flush()
        return Response({"status": "logged_out"})


class RegistrationRequestViewSet(BaseTenantViewSet):
    queryset = RegistrationRequest.objects.all()
    serializer_class = RegistrationRequestSerializer

    def get_authenticators(self):
        if getattr(self, 'action', None) == 'create':
            return []
        return [EmployeeSessionAuthentication()]

    def get_permissions(self):
        if getattr(self, 'action', None) == 'create':
            return [AllowAny()]
        return [IsAuthenticatedPrincipal(), IsManagerOrAdminPrincipal()]

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        if not is_manager_or_admin(ctx.principal):
            return RegistrationRequest.objects.none()
        queryset = RegistrationRequest.objects.filter(is_deleted=False)
        if ctx.is_global_admin:
            if ctx.organization_id:
                return queryset.filter(Q(organization_id=ctx.organization_id) | Q(organization__isnull=True))
            return queryset
        if ctx.organization_id:
            return queryset.filter(Q(organization_id=ctx.organization_id) | Q(organization__isnull=True))
        return queryset.none()

    def create(self, request, *args, **kwargs):
        email = request.data.get('email')
        if email:
            existing = RegistrationRequest.objects.filter(email=email).first()
            if existing and existing.status == 'rejected':
                existing.delete()
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        # Public signup must never accept privileged status or arbitrary organization assignment
        instance = serializer.save(status='pending', organization=None)

class ProjectViewSet(BaseTenantViewSet):
    # PERF: prefetch_related eliminates N+1 on assignedEmployees M2M used in serializer
    queryset = Project.objects.prefetch_related('assignedEmployees').all()
    serializer_class = ProjectSerializer

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = super().get_queryset()
        if not (ctx.is_global_admin or ctx.role_code == 'ADMIN'):
            allowed_emp_ids = get_authorized_employee_queryset(ctx).values_list('id', flat=True)
            queryset = queryset.filter(assignedEmployees__id__in=allowed_emp_ids).distinct()

        employeeId = self.request.query_params.get('employeeId')
        if employeeId:
            queryset = queryset.filter(assignedEmployees__id=employeeId).distinct()
        return queryset

class TaskViewSet(BaseTenantViewSet):
    queryset = Task.objects.all()
    serializer_class = TaskSerializer

    def perform_create(self, serializer):
        super().perform_create(serializer)
        self._notify_task_change(serializer.instance, "created", "medium")

    def perform_update(self, serializer):
        instance = serializer.save(organization_id=serializer.instance.organization_id)
        self._notify_task_change(instance, "updated", "low")

    def _notify_task_change(self, instance, action, severity):
        from ops.models import Alert

        ctx = resolve_auth_context(self.request)
        if not instance.organization_id or (
            ctx.organization_id != instance.organization_id and not ctx.is_global_admin
        ):
            return
        Alert.objects.create(
            organization_id=instance.organization_id,
            type="tracking_update",
            message=f"Task '{instance.title}' {action}.",
            severity=severity,
            relatedEntityId=instance.pk,
            relatedEntityType="task",
        )

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = super().get_queryset()
        if not (ctx.is_global_admin or ctx.role_code == 'ADMIN'):
            allowed_emp_ids = get_authorized_employee_queryset(ctx).values_list('id', flat=True)
            queryset = queryset.filter(assignedEmployees__id__in=allowed_emp_ids).distinct()

        employeeId = self.request.query_params.get('employeeId')
        if employeeId:
            queryset = queryset.filter(assignedEmployees__id=employeeId).distinct()
        
        projectId = self.request.query_params.get('projectId')
        if projectId:
            queryset = queryset.filter(project__id=projectId)
        
        return queryset

class DocumentViewSet(BaseTenantViewSet):
    queryset = Document.objects.all()
    serializer_class = DocumentSerializer

    def perform_create(self, serializer):
        super().perform_create(serializer)
        instance = serializer.instance
        from ops.models import Alert
        ctx = resolve_auth_context(self.request)
        if not get_authorized_employee_queryset(ctx).filter(
            pk=instance.uploadedBy_id, organization_id=instance.organization_id,
        ).exists():
            return
        emp_name = instance.uploadedBy.fullName
        Alert.objects.create(
            organization_id=instance.organization_id,
            subject_employee_id=instance.uploadedBy_id,
            type='compliance',
            message=f"New document '{instance.documentType}' uploaded by {emp_name}.",
            severity='low',
            relatedEntityId=str(instance.id),
            relatedEntityType='document'
        )

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = super().get_queryset()
        if not (ctx.is_global_admin or ctx.role_code == 'ADMIN'):
            allowed_emp_ids = get_authorized_employee_queryset(ctx).values_list('id', flat=True)
            queryset = queryset.filter(uploadedBy__id__in=allowed_emp_ids)

        employeeId = self.request.query_params.get('employeeId')
        if employeeId:
            queryset = queryset.filter(uploadedBy__id=employeeId)
        return queryset

class PermissionRequestViewSet(BaseTenantViewSet):
    queryset = PermissionRequest.objects.all()
    serializer_class = PermissionRequestSerializer

    def perform_create(self, serializer):
        requester_id = self.request.data.get('requester')
        if requester_id:
            try:
                emp = Employee.objects.get(id=requester_id)
                if emp.reportingManager:
                    # reportingManager is string ID of the manager employee
                    try:
                        manager = Employee.objects.get(id=emp.reportingManager)
                        serializer.save(approver=manager)
                        return
                    except Employee.DoesNotExist:
                        pass
            except Employee.DoesNotExist:
                pass
        serializer.save()

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = super().get_queryset()
        if not (ctx.is_global_admin or ctx.role_code == 'ADMIN'):
            allowed_emp_ids = get_authorized_employee_queryset(ctx).values_list('id', flat=True)
            queryset = queryset.filter(Q(requester__id__in=allowed_emp_ids) | Q(approver__id=ctx.user_id))
        return queryset

from rest_framework.decorators import api_view
from rest_framework.response import Response
from .models import RouteAnalytics
from .serializers import RouteAnalyticsSerializer
from django.db.models import Avg

class RouteAnalyticsViewSet(BaseTenantViewSet):
    queryset = RouteAnalytics.objects.all().order_by('-timestamp')
    serializer_class = RouteAnalyticsSerializer

@api_view(['GET'])
@authentication_classes([EmployeeSessionAuthentication])
@permission_classes([IsAuthenticatedPrincipal])
def predict_eta(request):
    start = request.query_params.get('start_location')
    end = request.query_params.get('end_location')
    try:
        distance_km = float(request.query_params.get('distance_km', 0.0))
    except ValueError:
        distance_km = 0.0

    if not start or not end:
        # Fallback to standard math immediately if missing
        if distance_km <= 0:
            return Response({'eta_mins': 5, 'source': 'fallback'})
        time_hours = distance_km / 30.0
        return Response({'eta_mins': round(time_hours * 60, 2), 'source': 'fallback_math'})
    
    # Try to find historical averages (Historical ML Ensemble approach)
    past_trips = RouteAnalytics.objects.filter(start_location=start, end_location=end).order_by('-timestamp')[:10]
    
    if past_trips.exists():
        avg_time = past_trips.aggregate(Avg('time_taken_mins'))['time_taken_mins__avg']
        return Response({
            'eta_mins': round(avg_time, 2),
            'source': 'historical_ml'
        })
    else:
        # Fallback to standard math (assume average speed of 30 km/h)
        # Avoid division by zero
        if distance_km <= 0:
            return Response({'eta_mins': 5, 'source': 'fallback'})
            
        time_hours = distance_km / 30.0
        time_mins = time_hours * 60
        return Response({
            'eta_mins': round(time_mins, 2),
            'source': 'fallback_math'
        })
