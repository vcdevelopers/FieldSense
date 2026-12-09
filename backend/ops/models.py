from django.db import models
from django.utils import timezone
from core.models import generate_uuid, Employee, Organization

class Meeting(models.Model):
    internal_attendees = models.ManyToManyField(Employee, blank=True, related_name="+")
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    organizer_employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    title = models.CharField(max_length=200)
    TYPE_CHOICES = (('internal', 'internal'), ('client', 'client'), ('sales', 'sales'), ('follow-up', 'follow-up'), ('demo', 'demo'), ('audit', 'audit'))
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    date = models.DateField(db_index=True)
    startTime = models.TimeField()
    endTime = models.TimeField()
    organizer = models.CharField(max_length=200)
    organizerId = models.CharField(max_length=50, db_index=True) # Link to Employee ID
    attendees = models.JSONField(default=list) # Array of {id, name, type}
    externalGuests = models.JSONField(default=list) # Array of strings
    location = models.CharField(max_length=200)
    MODE_CHOICES = (('in-person', 'in-person'), ('online', 'online'), ('hybrid', 'hybrid'))
    mode = models.CharField(max_length=50, choices=MODE_CHOICES)
    meetingLink = models.URLField(blank=True, null=True)
    agenda = models.TextField()
    notes = models.TextField(blank=True, null=True)
    attachments = models.JSONField(default=list)
    REMINDER_CHOICES = (('15min', '15min'), ('30min', '30min'), ('1hour', '1hour'), ('none', 'none'))
    reminder = models.CharField(max_length=50, choices=REMINDER_CHOICES)
    
    vehicleType = models.CharField(max_length=100, blank=True, null=True)
    vehicleRate = models.FloatField(default=0.0)
    RECURRING_CHOICES = (('none', 'none'), ('daily', 'daily'), ('weekly', 'weekly'), ('monthly', 'monthly'))
    recurring = models.CharField(max_length=50, choices=RECURRING_CHOICES)
    PRIORITY_CHOICES = (('low', 'low'), ('medium', 'medium'), ('high', 'high'))
    priority = models.CharField(max_length=50, choices=PRIORITY_CHOICES)
    approvalRequired = models.BooleanField(default=False)
    STATUS_CHOICES = (('scheduled', 'scheduled'), ('in-progress', 'in-progress'), ('completed', 'completed'), ('cancelled', 'cancelled'), ('rescheduled', 'rescheduled'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='scheduled', db_index=True)
    isActive = models.BooleanField(default=True)
    
    actualStartTime = models.DateTimeField(blank=True, null=True)
    actualEndTime = models.DateTimeField(blank=True, null=True)
    startLocationLat = models.FloatField(blank=True, null=True)
    startLocationLng = models.FloatField(blank=True, null=True)
    endLocationLat = models.FloatField(blank=True, null=True)
    endLocationLng = models.FloatField(blank=True, null=True)
    startPhoto = models.TextField(blank=True, null=True)
    endPhoto = models.TextField(blank=True, null=True)
    startLocationName = models.CharField(max_length=500, blank=True, null=True)
    endLocationName = models.CharField(max_length=500, blank=True, null=True)
    startMeterPhoto = models.TextField(blank=True, null=True)
    endMeterPhoto = models.TextField(blank=True, null=True)
    startMeterLocationLat = models.FloatField(blank=True, null=True)
    startMeterLocationLng = models.FloatField(blank=True, null=True)
    startMeterLocationName = models.CharField(max_length=500, blank=True, null=True)
    endMeterLocationLat = models.FloatField(blank=True, null=True)
    endMeterLocationLng = models.FloatField(blank=True, null=True)
    endMeterLocationName = models.CharField(max_length=500, blank=True, null=True)
    startMeterTime = models.DateTimeField(blank=True, null=True)
    endMeterTime = models.DateTimeField(blank=True, null=True)
    calculatedDistanceKms = models.FloatField(default=0.0)
    momData = models.JSONField(blank=True, null=True)
    createdAt = models.DateTimeField(auto_now_add=True, null=True, blank=True)

    def __str__(self):
        return self.title

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, organizer_employee__isnull=True)
                    | models.Q(organization__isnull=False, organizer_employee__isnull=False)
                ),
                name='meeting_ownership_pair',
            ),
        ]


class TrackingEntry(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeId = models.CharField(max_length=50, db_index=True) # Link to Employee ID
    employeeName = models.CharField(max_length=200)
    role = models.CharField(max_length=100)
    currentLocation = models.CharField(max_length=200)
    checkInTime = models.DateTimeField()
    checkOutTime = models.DateTimeField(blank=True, null=True)
    TRACKING_TYPE_CHOICES = (
        ('legacy', 'legacy'),
        ('trip', 'trip'),
        ('attendance_shift', 'attendance_shift'),
    )
    trackingType = models.CharField(max_length=30, choices=TRACKING_TYPE_CHOICES, default='legacy', db_index=True)
    attendanceEntry = models.ForeignKey(
        "AttendanceEntry",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="tracking_shifts",
    )
    checkInLocationAccuracyMeters = models.FloatField(blank=True, null=True)
    checkInLocationTimestamp = models.DateTimeField(blank=True, null=True)
    checkOutLocationAccuracyMeters = models.FloatField(blank=True, null=True)
    checkOutLocationTimestamp = models.DateTimeField(blank=True, null=True)
    recordedDistanceMeters = models.FloatField(default=0)
    acceptedPointCount = models.PositiveIntegerField(default=0)
    excludedPointCount = models.PositiveIntegerField(default=0)
    lastLocationAcquiredAt = models.DateTimeField(blank=True, null=True)
    lastLocationReceivedAt = models.DateTimeField(blank=True, null=True)
    lastLocationAccuracyMeters = models.FloatField(blank=True, null=True)
    lastReliableLocationLat = models.FloatField(blank=True, null=True)
    lastReliableLocationLng = models.FloatField(blank=True, null=True)
    lastReliableLocationAcquiredAt = models.DateTimeField(blank=True, null=True)
    TRACKING_QUALITY_CHOICES = (
        ('insufficient_quality', 'insufficient_quality'),
        ('recording', 'recording'),
        ('interrupted', 'interrupted'),
        ('complete', 'complete'),
    )
    trackingQualityStatus = models.CharField(
        max_length=30,
        choices=TRACKING_QUALITY_CHOICES,
        default='insufficient_quality',
    )
    travelDistance = models.FloatField(default=0)
    idleTime = models.FloatField(default=0)
    planVsActual = models.FloatField(default=0)
    purpose = models.TextField(blank=True)
    clientVisits = models.JSONField(default=list, blank=True)
    plannedRouteSummary = models.JSONField(default=list, blank=True)
    routePath = models.JSONField(default=list, blank=True)
    vehicleType = models.CharField(max_length=50, blank=True, null=True)
    reimbursementAmount = models.FloatField(default=0)
    timeSpentOnSite = models.FloatField(default=0)
    STATUS_CHOICES = (('online', 'online'), ('offline', 'offline'), ('idle', 'idle'), ('completed', 'completed'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, db_index=True)
    date = models.DateField(db_index=True)
    
    # New Fields for Camera
    checkInPhoto = models.TextField(blank=True, null=True)
    checkOutPhoto = models.TextField(blank=True, null=True)
    def __str__(self):
        return f"{self.employeeName} - {self.date}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='trackingentry_ownership_pair',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        trackingType='attendance_shift',
                        attendanceEntry__isnull=False,
                        employee__isnull=False,
                        organization__isnull=False,
                    )
                    | models.Q(
                        trackingType__in=('legacy', 'trip'),
                        attendanceEntry__isnull=True,
                    )
                ),
                name='tracking_shift_association_valid',
            ),
            models.UniqueConstraint(
                fields=['employee'],
                condition=models.Q(
                    trackingType='attendance_shift',
                    checkOutTime__isnull=True,
                ),
                name='one_active_attendance_shift',
            ),
            models.UniqueConstraint(
                fields=['attendanceEntry'],
                condition=models.Q(attendanceEntry__isnull=False),
                name='one_shift_per_attendance_entry',
            ),
            models.CheckConstraint(
                condition=models.Q(recordedDistanceMeters__gte=0),
                name='track_recorded_dist_nonneg',
            ),
        ]
        indexes = [
            models.Index(fields=['employeeId', 'date'], name='track_emp_date_idx'),
            models.Index(fields=['organization', 'employee', 'date'], name='track_org_owner_date_idx'),
            models.Index(fields=['date', 'status'], name='track_date_status_idx'),
            models.Index(fields=['employee', 'trackingType', 'checkOutTime'], name='track_active_shift_idx'),
        ]

class EmployeeTask(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeId = models.CharField(max_length=50, db_index=True) # Link to Employee ID
    taskTitle = models.CharField(max_length=200)
    description = models.TextField()
    assignedDate = models.DateField()
    deadline = models.DateField(db_index=True)
    STATUS_CHOICES = (('pending', 'pending'), ('in-progress', 'in-progress'), ('completed', 'completed'), ('overdue', 'overdue'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='pending', db_index=True)
    completionPercent = models.IntegerField(default=0)
    proofUploaded = models.BooleanField(default=False)
    proofUrl = models.TextField(blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    assignedBy = models.CharField(max_length=50) # Link to Employee ID
    
    # New Fields for tracking
    distance = models.FloatField(default=0)
    fuelExpense = models.FloatField(default=0)
    foodExpense = models.FloatField(default=0)
    EXPENSE_STATUS_CHOICES = (('pending', 'pending'), ('approved', 'approved'), ('rejected', 'rejected'))
    expenseStatus = models.CharField(max_length=50, choices=EXPENSE_STATUS_CHOICES, default='pending')
    location = models.CharField(max_length=200, blank=True, null=True)
    latitude = models.FloatField(blank=True, null=True)
    longitude = models.FloatField(blank=True, null=True)
    startTime = models.TimeField(blank=True, null=True)
    endTime = models.TimeField(blank=True, null=True)
    taskType = models.CharField(max_length=50, default='Visit')

    def __str__(self):
        return self.taskTitle

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='employeetask_ownership_pair',
            ),
        ]
        indexes = [
            models.Index(fields=['employeeId', 'deadline'], name='task_emp_deadline_idx'),
            models.Index(fields=['status'], name='task_status_idx'),
        ]
class Alert(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    subject_employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    TYPE_CHOICES = (
        ('low_achievement', 'low_achievement'), ('inactive_gps', 'inactive_gps'), 
        ('pending_approval', 'pending_approval'), ('compliance', 'compliance'), 
        ('license_expiry', 'license_expiry'), ('stock_low', 'stock_low'),
        ('tracking_update', 'tracking_update'),
        ('new_order', 'new_order'), ('travel_start', 'travel_start'),
        ('expense_approval', 'expense_approval'), ('new_employee', 'new_employee')
    )
    type = models.CharField(max_length=50, choices=TYPE_CHOICES)
    message = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)
    SEVERITY_CHOICES = (('high', 'high'), ('medium', 'medium'), ('low', 'low'))
    severity = models.CharField(max_length=50, choices=SEVERITY_CHOICES)
    resolved = models.BooleanField(default=False)
    relatedEntityId = models.CharField(max_length=50, blank=True, null=True)
    ENTITY_TYPES = (
        ('employee', 'employee'), ('distributor', 'distributor'), 
        ('product', 'product'), ('territory', 'territory'), ('meeting', 'meeting')
    )
    relatedEntityType = models.CharField(max_length=50, choices=ENTITY_TYPES, blank=True, null=True)

    def __str__(self):
        return f"{self.type} - {self.severity}"

    class Meta:
        indexes = [
            models.Index(fields=['resolved', 'severity'], name='alert_resolved_sev_idx'),
            models.Index(fields=['timestamp'], name='alert_timestamp_idx'),
        ]
class AttendanceEntry(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeName = models.CharField(max_length=200)
    employeeCode = models.CharField(max_length=50, db_index=True)
    designation = models.CharField(max_length=100)
    date = models.DateField(db_index=True)
    scheduledShift = models.CharField(max_length=100)
    actualCheckIn = models.CharField(max_length=50, blank=True, null=True) # string format time
    actualCheckOut = models.CharField(max_length=50, blank=True, null=True)
    lateArrival = models.IntegerField(default=0) # minutes
    earlyExit = models.IntegerField(default=0) # minutes
    totalHoursWorked = models.FloatField(default=0)
    STATUS_CHOICES = (('present', 'present'), ('absent', 'absent'), ('on-leave', 'on-leave'), ('half-day', 'half-day'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='present')
    
    # New Fields for Camera and Location
    checkInPhoto = models.TextField(blank=True, null=True)
    checkOutPhoto = models.TextField(blank=True, null=True)
    checkInLocationLat = models.FloatField(blank=True, null=True)
    checkInLocationLng = models.FloatField(blank=True, null=True)
    checkInLocationAccuracyMeters = models.FloatField(blank=True, null=True)
    checkInLocationTimestamp = models.DateTimeField(blank=True, null=True)
    checkOutLocationLat = models.FloatField(blank=True, null=True)
    checkOutLocationLng = models.FloatField(blank=True, null=True)
    checkOutLocationAccuracyMeters = models.FloatField(blank=True, null=True)
    checkOutLocationTimestamp = models.DateTimeField(blank=True, null=True)
    
    isRegularized = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.employeeName} - {self.date}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='attendanceentry_ownership_pair',
            ),
        ]
        indexes = [
            models.Index(fields=['employeeCode', 'date'], name='att_emp_date_idx'),
            models.Index(fields=['organization', 'employee', 'date'], name='att_org_owner_date_idx'),
            models.Index(fields=['date'], name='att_date_idx'),
        ]


class AttendanceLifecycleOperation(models.Model):
    OPERATION_CHOICES = (
        ('check_in', 'check_in'),
        ('check_out', 'check_out'),
    )

    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    idempotencyKey = models.UUIDField(unique=True)
    operation = models.CharField(max_length=10, choices=OPERATION_CHOICES)
    requestHash = models.CharField(max_length=64)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='+')
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name='+')
    attendanceEntry = models.ForeignKey(AttendanceEntry, on_delete=models.PROTECT, related_name='+')
    trackingEntry = models.ForeignKey(TrackingEntry, on_delete=models.PROTECT, related_name='+')
    createdAt = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['employee', 'createdAt'], name='att_op_emp_created_idx'),
        ]


class TrackingPoint(models.Model):
    OBSERVATION_TYPE_CHOICES = (
        ('initial', 'initial'),
        ('movement', 'movement'),
        ('heartbeat', 'heartbeat'),
        ('final', 'final'),
    )
    QUALITY_STATUS_CHOICES = (
        ('accepted', 'accepted'),
        ('coarse', 'coarse'),
        ('excluded', 'excluded'),
    )

    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    trackingEntry = models.ForeignKey(
        TrackingEntry,
        on_delete=models.PROTECT,
        related_name='points',
    )
    clientPointId = models.UUIDField()
    latitude = models.FloatField()
    longitude = models.FloatField()
    accuracyMeters = models.FloatField()
    acquiredAt = models.DateTimeField()
    receivedAt = models.DateTimeField(default=timezone.now)
    speedMetersPerSecond = models.FloatField(blank=True, null=True)
    observationType = models.CharField(max_length=20, choices=OBSERVATION_TYPE_CHOICES)
    qualityStatus = models.CharField(
        max_length=20,
        choices=QUALITY_STATUS_CHOICES,
        default='accepted',
    )
    distanceIncluded = models.BooleanField(default=False)
    exclusionReason = models.CharField(max_length=40, blank=True, default='')

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['trackingEntry', 'clientPointId'],
                name='tracking_point_client_id_unique',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(latitude__gte=-90)
                    & models.Q(latitude__lte=90)
                    & models.Q(longitude__gte=-180)
                    & models.Q(longitude__lte=180)
                    & models.Q(accuracyMeters__gt=0)
                ),
                name='track_point_coords_valid',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(speedMetersPerSecond__isnull=True)
                    | models.Q(speedMetersPerSecond__gte=0)
                ),
                name='track_point_speed_nonneg',
            ),
        ]
        indexes = [
            models.Index(fields=['trackingEntry', 'acquiredAt'], name='track_point_acquired_idx'),
            models.Index(fields=['trackingEntry', 'receivedAt'], name='track_point_received_idx'),
        ]


class GeoFenceAlert(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeName = models.CharField(max_length=200)
    employeeCode = models.CharField(max_length=50)
    designation = models.CharField(max_length=100)
    currentLocation = models.CharField(max_length=200)
    assignedZone = models.CharField(max_length=200)
    TYPE_CHOICES = (
        ('zone-exit', 'zone-exit'), ('idle-breach', 'idle-breach'), 
        ('restricted-entry', 'restricted-entry'), ('boundary-violation', 'boundary-violation')
    )
    alertType = models.CharField(max_length=50, choices=TYPE_CHOICES)
    alertTime = models.CharField(max_length=50, blank=True, null=True)
    idleDuration = models.IntegerField(default=0)
    planVsActual = models.FloatField(default=0)
    STATUS_CHOICES = (('online', 'online'), ('idle', 'idle'), ('offline', 'offline'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES)
    PRIORITY_CHOICES = (('low', 'low'), ('medium', 'medium'), ('high', 'high'))
    priority = models.CharField(max_length=50, choices=PRIORITY_CHOICES)
    resolved = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.employeeName} - {self.alertType}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='geofencealert_ownership_pair',
            ),
        ]


class LeaveBalance(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeId = models.CharField(max_length=50)
    type = models.CharField(max_length=100) # "Annual Leave", "Sick Leave"
    total = models.IntegerField(default=0)
    used = models.IntegerField(default=0)
    available = models.IntegerField(default=0)

    def __str__(self):
        return f"{self.type} - {self.employeeId}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='leavebalance_ownership_pair',
            ),
        ]


class PerformanceMetric(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeId = models.CharField(max_length=50)
    metricName = models.CharField(max_length=100)
    value = models.FloatField(default=0)
    target = models.FloatField(default=0)
    period = models.CharField(max_length=50)

    def __str__(self):
        return f"{self.metricName} - {self.employeeId}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='performancemetric_ownership_pair',
            ),
        ]


class EmployeeWallet(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeId = models.CharField(max_length=50)
    balance = models.FloatField(default=0)
    totalEarned = models.FloatField(default=0)
    totalWithdrawn = models.FloatField(default=0)

    def __str__(self):
        return f"Wallet for {self.employeeId} - Balance: {self.balance}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='employeewallet_ownership_pair',
            ),
        ]


class WithdrawalRequest(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeId = models.CharField(max_length=50)
    amount = models.FloatField(default=0)
    STATUS_CHOICES = (('pending', 'pending'), ('approved', 'approved'), ('rejected', 'rejected'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='pending')
    requestDate = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"Withdrawal {self.amount} for {self.employeeId} - {self.status}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='withdrawalrequest_ownership_pair',
            ),
        ]


class LeaveRequest(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeId = models.CharField(max_length=50)
    leaveType = models.CharField(max_length=100) # 'Sick Leave', 'Paid Leave', 'Unpaid Leave'
    startDate = models.DateField()
    endDate = models.DateField()
    reason = models.TextField()
    STATUS_CHOICES = (('pending', 'pending'), ('approved', 'approved'), ('rejected', 'rejected'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='pending')
    requestDate = models.DateTimeField(auto_now_add=True)
    managerId = models.CharField(max_length=50, blank=True, null=True)

    def __str__(self):
        return f"{self.leaveType} for {self.employeeId} - {self.status}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='leaverequest_ownership_pair',
            ),
        ]


class Message(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    sender_employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    recipient_employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    senderId = models.CharField(max_length=50)
    receiverId = models.CharField(max_length=50, blank=True, null=True) # null if group message
    groupName = models.CharField(max_length=100, blank=True, null=True) # e.g., 'all', 'managers'
    content = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)
    readBy = models.JSONField(default=list, blank=True) # List of objects: [{userId: "...", readAt: "..."}]
    
    def __str__(self):
        return f"From {self.senderId} at {self.timestamp}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, sender_employee__isnull=True)
                    | models.Q(organization__isnull=False, sender_employee__isnull=False)
                ),
                name='message_ownership_pair',
            ),
        ]


class TravelExpense(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeId = models.CharField(max_length=50)
    employeeName = models.CharField(max_length=200)
    type = models.CharField(max_length=100)
    amount = models.FloatField(default=0)
    photo = models.TextField(blank=True, null=True) # Will hold base64 string
    STATUS_CHOICES = (('pending', 'pending'), ('approved', 'approved'), ('rejected', 'rejected'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='pending')
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Expense: {self.employeeName} - {self.amount}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='travelexpense_ownership_pair',
            ),
        ]


class RegularizationRequest(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    employeeName = models.CharField(max_length=200)
    employeeId = models.CharField(max_length=50)
    date = models.DateField()
    type = models.CharField(max_length=100)
    requestedTime = models.CharField(max_length=100)
    reason = models.TextField()
    STATUS_CHOICES = (('Pending', 'Pending'), ('Approved', 'Approved'), ('Denied', 'Denied'))
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='Pending')
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.type} for {self.employeeName} on {self.date}"

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(organization__isnull=True, employee__isnull=True)
                    | models.Q(organization__isnull=False, employee__isnull=False)
                ),
                name='regularizationrequest_ownership_pair',
            ),
        ]


class VehicleConfig(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    id = models.CharField(max_length=50, primary_key=True, default=generate_uuid, editable=False)
    name = models.CharField(max_length=100)
    type = models.CharField(max_length=50) # e.g. '2W', '4W'
    ratePerKm = models.FloatField(default=0.0)
    
    def __str__(self):
        return f"{self.name} ({self.type}) - {self.ratePerKm}/km"
