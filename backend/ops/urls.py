from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    MeetingViewSet, TrackingEntryViewSet, EmployeeTaskViewSet, AlertViewSet,
    AttendanceEntryViewSet, GeoFenceAlertViewSet, LeaveBalanceViewSet, PerformanceMetricViewSet,
    EmployeeWalletViewSet, WithdrawalRequestViewSet, LeaveRequestViewSet, MessageViewSet, TravelExpenseViewSet,
    RegularizationRequestViewSet, VehicleConfigViewSet, DashboardStatsView
)
from .report_views import ReportAPIView

router = DefaultRouter()
router.register(r'meetings', MeetingViewSet)
router.register(r'expenses', TravelExpenseViewSet)
router.register(r'tracking-entries', TrackingEntryViewSet)
router.register(r'employee-tasks', EmployeeTaskViewSet)
router.register(r'alerts', AlertViewSet)
router.register(r'attendance', AttendanceEntryViewSet)
router.register(r'geofence-alerts', GeoFenceAlertViewSet)
router.register(r'leave-balances', LeaveBalanceViewSet)
router.register(r'performance-metrics', PerformanceMetricViewSet)
router.register(r'wallets', EmployeeWalletViewSet)
router.register(r'withdrawals', WithdrawalRequestViewSet)
router.register(r'leave-requests', LeaveRequestViewSet)
router.register(r'messages', MessageViewSet)
router.register(r'regularization-requests', RegularizationRequestViewSet)
router.register(r'vehicles', VehicleConfigViewSet)

urlpatterns = [
    path('reports/', ReportAPIView.as_view(), name='reports'),
    path('dashboard-stats/', DashboardStatsView.as_view(), name='dashboard-stats'),
    path('', include(router.urls)),
]
