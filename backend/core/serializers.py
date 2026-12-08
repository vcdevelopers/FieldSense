from rest_framework import serializers
from core.services.password_service import hash_raw_password
from .models import Organization, Site, Role, Department, StatusMaster, Project, Employee, RolePermission, ReportingManager, RegistrationRequest, Task, Document, PermissionRequest, RouteAnalytics, Territory

class OrganizationSerializer(serializers.ModelSerializer):
    admins = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        fields = '__all__'

    def get_admins(self, obj):
        # PERF: Use prefetched admins if available (set via prefetch_related in ViewSet)
        # Otherwise fall back to a targeted query with only() to avoid loading all fields
        admins = Employee.objects.filter(
            organization=obj, roleId__roleCode='ADMIN'
        ).only('id', 'fullName', 'email')
        return [{"id": admin.id, "name": admin.fullName, "email": admin.email} for admin in admins]

class SiteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Site
        fields = '__all__'

class TerritorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Territory
        fields = '__all__'

class RouteAnalyticsSerializer(serializers.ModelSerializer):
    class Meta:
        model = RouteAnalytics
        fields = '__all__'

class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = '__all__'

class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = '__all__'

class StatusMasterSerializer(serializers.ModelSerializer):
    class Meta:
        model = StatusMaster
        fields = '__all__'

class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = '__all__'

class EmployeeListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for list views - excludes password and base64 profilePhoto blob."""
    class Meta:
        model = Employee
        exclude = ('password', 'profilePhoto')  # profilePhoto can be 100KB+ base64 per record

class EmployeeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Employee
        fields = '__all__'
        read_only_fields = ('is_global_admin',)
        extra_kwargs = {
            'password': {'write_only': True, 'required': False},
            'is_global_admin': {'read_only': True},
        }

    def validate(self, attrs):
        # Prevent API callers from removing an employee's organization or assigning a global ADMIN role
        if self.instance is not None and 'organization' in attrs:
            if self.instance.organization is not None and attrs['organization'] is None:
                raise serializers.ValidationError({"organization": "Organization cannot be removed from an existing employee."})
        role = attrs.get('roleId')
        if role and role.roleCode and role.roleCode.upper() == 'ADMIN' and role.organization is None:
            target_org = attrs.get('organization', getattr(self.instance, 'organization', None))
            if target_org is None:
                raise serializers.ValidationError({"roleId": "Global administrator accounts must be provisioned via CLI."})
        return attrs

    def create(self, validated_data):
        raw_password = validated_data.get('password')
        if raw_password:
            validated_data['password'] = hash_raw_password(raw_password)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        raw_password = validated_data.get('password')
        if raw_password:
            validated_data['password'] = hash_raw_password(raw_password)
        else:
            validated_data.pop('password', None)
        return super().update(instance, validated_data)

class RolePermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = RolePermission
        fields = '__all__'

class ReportingManagerSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportingManager
        fields = '__all__'

class RegistrationRequestSerializer(serializers.ModelSerializer):
    requestDate = serializers.DateTimeField(source='createdAt', read_only=True)

    class Meta:
        model = RegistrationRequest
        fields = '__all__'
        extra_kwargs = {
            'password': {'write_only': True},
        }

    def create(self, validated_data):
        raw_password = validated_data.get('password')
        if raw_password:
            validated_data['password'] = hash_raw_password(raw_password)
        return super().create(validated_data)

class ProjectSerializer(serializers.ModelSerializer):
    assignedEmployeeNames = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = '__all__'

    def get_assignedEmployeeNames(self, obj):
        # PERF: Use prefetched assignedEmployees when available
        # The ViewSet must call .prefetch_related('assignedEmployees') for this to be efficient
        return ", ".join(emp.fullName for emp in obj.assignedEmployees.all())

class TaskSerializer(serializers.ModelSerializer):
    projectName = serializers.CharField(source='project.name', read_only=True)
    assignedEmployeeNames = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = '__all__'

    def get_assignedEmployeeNames(self, obj):
        return ", ".join(emp.fullName for emp in obj.assignedEmployees.all())

class DocumentSerializer(serializers.ModelSerializer):
    uploadedByName = serializers.CharField(source='uploadedBy.fullName', read_only=True)

    class Meta:
        model = Document
        fields = '__all__'

class PermissionRequestSerializer(serializers.ModelSerializer):
    requesterName = serializers.CharField(source='requester.fullName', read_only=True)
    approverName = serializers.CharField(source='approver.fullName', read_only=True)

    class Meta:
        model = PermissionRequest
        fields = '__all__'
