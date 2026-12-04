from rest_framework import permissions


class IsMasterAdmin(permissions.BasePermission):
    """
    Strictly verifies that request.user was authenticated via AdminJWTAuthentication
    (never a MongoDB normal user), used an active email_otp admin JWT, and has Django
    active + staff + superuser flags.
    """

    message = 'Master administrator authentication is required.'

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if not user or not getattr(user, 'is_authenticated', False):
            return False
        if not getattr(user, 'is_django_master_admin', False):
            return False
        payload = getattr(user, '_admin_jwt_payload', {}) or {}
        if payload.get('auth_method') != 'email_otp':
            return False
        return bool(
            getattr(user, 'is_active', False)
            and getattr(user, 'is_staff', False)
            and getattr(user, 'is_superuser', False)
        )
