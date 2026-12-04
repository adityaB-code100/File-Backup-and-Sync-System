from django.urls import path
from admin_panel.views_auth import (
    AdminLogoutView,
    AdminMeView,
    AdminRequestOTPView,
    AdminSettingsView,
    AdminTokenRefreshView,
    AdminVerifyOTPView,
)
from admin_panel.views_console import (
    AdminAuditLogListView,
    AdminOverviewView,
    AdminStorageAnalyticsView,
    AdminSyncMonitoringView,
    AdminSystemHealthView,
    AdminUserDetailView,
    AdminUsersListView,
    AdminUserStatusView,
)

urlpatterns = [
    # Passwordless Master Admin OTP Authentication & Security Settings
    path('auth/request-otp/', AdminRequestOTPView.as_view(), name='admin-auth-request-otp'),
    path('auth/verify-otp/', AdminVerifyOTPView.as_view(), name='admin-auth-verify-otp'),
    path('auth/refresh/', AdminTokenRefreshView.as_view(), name='admin-auth-refresh'),
    path('auth/logout/', AdminLogoutView.as_view(), name='admin-auth-logout'),
    path('auth/me/', AdminMeView.as_view(), name='admin-auth-me'),
    path('settings/', AdminSettingsView.as_view(), name='admin-settings'),

    # Console Analytics, Management & Operations
    path('overview/', AdminOverviewView.as_view(), name='admin-overview'),
    path('users/', AdminUsersListView.as_view(), name='admin-users-list'),
    path('users/<str:user_id>/', AdminUserDetailView.as_view(), name='admin-user-detail'),
    path('users/<str:user_id>/status/', AdminUserStatusView.as_view(), name='admin-user-status'),
    path('storage/', AdminStorageAnalyticsView.as_view(), name='admin-storage'),
    path('sync/', AdminSyncMonitoringView.as_view(), name='admin-sync'),
    path('health/', AdminSystemHealthView.as_view(), name='admin-health'),
    path('audit-logs/', AdminAuditLogListView.as_view(), name='admin-audit-logs'),
]
