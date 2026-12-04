import re
import secrets
from datetime import datetime, timezone as dt_timezone

from django.utils import timezone as dj_timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from admin_panel.audit import log_admin_event
from admin_panel.auth import (
    AdminJWTAuthentication,
    decode_and_validate_admin_token,
    issue_admin_tokens,
)
from admin_panel.bootstrap import (
    AdminBootstrapNotConfiguredError,
    ensure_master_admin_for_email,
    get_configured_admin_email,
    get_or_create_security_profile,
)
from admin_panel.models import RevokedAdminToken
from admin_panel.otp_manager import (
    ADMIN_OTP_COOLDOWN_SECONDS,
    ADMIN_OTP_EXPIRY_SECONDS,
    AdminOTPCooldownError,
    AdminOTPDeliveryError,
    AdminOTPVerificationError,
    issue_admin_login_otp,
    verify_admin_login_otp,
)
from admin_panel.permissions import IsMasterAdmin

EMAIL_REGEX = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')


class AdminOTPRequestThrottle(AnonRateThrottle):
    scope = 'admin_otp_request'


class AdminOTPVerifyThrottle(AnonRateThrottle):
    scope = 'admin_otp_verify'


def _serialize_admin(admin_user, profile) -> dict:
    return {
        'id': str(admin_user.pk),
        'username': admin_user.username,
        'email': admin_user.email,
        'role': 'master_admin',
        'auth_method': 'email_otp',
        'is_staff': bool(admin_user.is_staff),
        'is_superuser': bool(admin_user.is_superuser),
        'session_timeout_minutes': profile.session_timeout_minutes,
        'last_login': admin_user.last_login.isoformat() if admin_user.last_login else None,
        'date_joined': admin_user.date_joined.isoformat() if admin_user.date_joined else None,
    }


def _generic_otp_sent_payload() -> dict:
    return {
        'message': (
            'If the provided email is authorized for Master Admin access, '
            'a 6-digit verification code has been dispatched.'
        ),
        'expires_in_seconds': ADMIN_OTP_EXPIRY_SECONDS,
        'cooldown_seconds': ADMIN_OTP_COOLDOWN_SECONDS,
    }


class AdminRequestOTPView(APIView):
    """
    Step 1 of passwordless Master Admin login:
      - Validates email format.
      - Checks against configured ADMIN_EMAIL in constant time.
      - Uses generic response on unrecognized emails so registered admin email is not enumerated.
      - Generates a 6-digit CSPRNG OTP hashed via HMAC-SHA256, invalidates prior OTPs,
        enforces 60s cooldown + DRF rate limit, and dispatches via internal mail_otp_server.
      - Never returns OTP in API responses or logs.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AdminOTPRequestThrottle]

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        is_resend = bool(request.data.get('is_resend', False))

        if not email or not EMAIL_REGEX.match(email):
            return Response(
                {'error': 'Please enter a valid administrator email address.', 'code': 'VALIDATION_ERROR'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            configured_email = get_configured_admin_email()
        except AdminBootstrapNotConfiguredError as exc:
            log_admin_event(
                actor=email,
                action='ADMIN_OTP_REQUEST_REJECTED',
                target_account=email,
                result='FAILURE',
                request=request,
                details='ADMIN_EMAIL is not configured on backend.',
            )
            return Response(
                {'error': str(exc), 'code': 'ADMIN_NOT_CONFIGURED'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # Constant-time check against configured ADMIN_EMAIL
        if not secrets.compare_digest(email, configured_email):
            log_admin_event(
                actor='unrecognized',
                action='ADMIN_OTP_REQUEST_REJECTED',
                target_account=email,
                result='DENIED',
                request=request,
                details='OTP requested for email not matching configured Master Admin.',
            )
            # Generic anti-enumeration response: do not reveal whether email is registered
            return Response(_generic_otp_sent_payload(), status=status.HTTP_200_OK)

        try:
            admin_user = ensure_master_admin_for_email(configured_email)
        except AdminBootstrapNotConfiguredError as exc:
            return Response(
                {'error': str(exc), 'code': 'ADMIN_NOT_CONFIGURED'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        try:
            issue_admin_login_otp(
                admin_user=admin_user,
                email=configured_email,
                request=request,
                is_resend=is_resend,
                bypass_email_delivery=False,
            )
        except AdminOTPCooldownError as exc:
            return Response(
                {
                    'error': str(exc),
                    'code': 'COOLDOWN_ACTIVE',
                    'retry_after': exc.retry_after,
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        except AdminOTPDeliveryError as exc:
            return Response(
                {
                    'error': exc.message,
                    'code': 'OTP_DELIVERY_FAILED',
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(_generic_otp_sent_payload(), status=status.HTTP_200_OK)


class AdminVerifyOTPView(APIView):
    """
    Step 2 of passwordless Master Admin login:
      - Rate-limited 6-digit OTP verification bound to configured ADMIN_EMAIL + purpose='ADMIN_LOGIN'.
      - Enforces 5-min expiry, max 5 failed attempts, single-use consumption, and prior OTP invalidation.
      - Issues Master Admin JWT (`auth_method='email_otp'`) strictly separate from normal user JWTs.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AdminOTPVerifyThrottle]

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        otp = str(request.data.get('otp') or '').strip()

        if not email or not EMAIL_REGEX.match(email):
            return Response(
                {'error': 'Valid administrator email is required.', 'code': 'VALIDATION_ERROR'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not otp or len(otp) != 6 or not otp.isdigit():
            return Response(
                {'error': 'Enter the 6-digit numeric verification code.', 'code': 'VALIDATION_ERROR'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            configured_email = get_configured_admin_email()
        except AdminBootstrapNotConfiguredError as exc:
            return Response(
                {'error': str(exc), 'code': 'ADMIN_NOT_CONFIGURED'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if not secrets.compare_digest(email, configured_email):
            log_admin_event(
                actor='unrecognized',
                action='ADMIN_OTP_VERIFY_FAILED',
                target_account=email,
                result='DENIED',
                request=request,
                details='OTP verification attempted with unrecognized email.',
            )
            return Response(
                {'error': 'Invalid or expired verification code.', 'code': 'INVALID_OTP'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            admin_user = verify_admin_login_otp(
                email=configured_email,
                candidate_otp=otp,
                request=request,
            )
        except AdminOTPVerificationError as exc:
            payload = {'error': exc.message, 'code': exc.code}
            if exc.remaining_attempts is not None:
                payload['remaining_attempts'] = exc.remaining_attempts
            return Response(payload, status=exc.status_code)

        profile = get_or_create_security_profile(admin_user, default_must_change=False)
        profile.failed_login_attempts = 0
        profile.locked_until = None
        profile.must_change_password = False
        client_ip = (
            request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()
            or request.META.get('REMOTE_ADDR')
        )
        if client_ip:
            profile.last_login_ip = client_ip[:45]
        profile.save(
            update_fields=[
                'failed_login_attempts',
                'locked_until',
                'must_change_password',
                'last_login_ip',
                'updated_at',
            ]
        )

        admin_user.last_login = dj_timezone.now()
        admin_user.save(update_fields=['last_login'])

        tokens = issue_admin_tokens(
            admin_user,
            session_timeout_minutes=profile.session_timeout_minutes,
            auth_method='email_otp',
        )

        return Response(
            {
                'access': tokens['access'],
                'refresh': tokens['refresh'],
                'expires_in_seconds': tokens['expires_in_seconds'],
                'admin': _serialize_admin(admin_user, profile),
            },
            status=status.HTTP_200_OK,
        )


class AdminTokenRefreshView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        raw_refresh = request.data.get('refresh') or ''
        if not raw_refresh:
            return Response(
                {'error': 'Refresh token is required.', 'code': 'VALIDATION_ERROR'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            admin_user, payload = decode_and_validate_admin_token(raw_refresh, expected_type='admin_refresh')
        except Exception as exc:
            return Response(
                {'error': getattr(exc, 'detail', 'Invalid or expired refresh token.'), 'code': 'UNAUTHORIZED'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        old_jti = payload.get('jti')
        exp_ts = payload.get('exp')
        if old_jti:
            RevokedAdminToken.objects.get_or_create(
                jti=old_jti,
                defaults={
                    'admin_user': admin_user,
                    'expires_at': datetime.fromtimestamp(exp_ts, tz=dt_timezone.utc) if exp_ts else None,
                },
            )

        profile = get_or_create_security_profile(admin_user, default_must_change=False)
        tokens = issue_admin_tokens(
            admin_user,
            session_timeout_minutes=profile.session_timeout_minutes,
            auth_method='email_otp',
        )
        return Response(
            {
                'access': tokens['access'],
                'refresh': tokens['refresh'],
                'expires_in_seconds': tokens['expires_in_seconds'],
            },
            status=status.HTTP_200_OK,
        )


class AdminLogoutView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def post(self, request):
        payload = getattr(request.user, '_admin_jwt_payload', {}) or {}
        access_jti = payload.get('jti')
        exp_ts = payload.get('exp')
        if access_jti:
            RevokedAdminToken.objects.get_or_create(
                jti=access_jti,
                defaults={
                    'admin_user': request.user,
                    'expires_at': datetime.fromtimestamp(exp_ts, tz=dt_timezone.utc) if exp_ts else None,
                },
            )

        raw_refresh = request.data.get('refresh') or ''
        if raw_refresh:
            try:
                _u, r_payload = decode_and_validate_admin_token(raw_refresh, expected_type='admin_refresh')
                r_jti = r_payload.get('jti')
                r_exp = r_payload.get('exp')
                if r_jti:
                    RevokedAdminToken.objects.get_or_create(
                        jti=r_jti,
                        defaults={
                            'admin_user': request.user,
                            'expires_at': datetime.fromtimestamp(r_exp, tz=dt_timezone.utc) if r_exp else None,
                        },
                    )
            except Exception:
                pass

        if bool(request.data.get('revoke_all_sessions')):
            profile = get_or_create_security_profile(request.user, default_must_change=False)
            profile.token_version += 1
            profile.save(update_fields=['token_version', 'updated_at'])

        log_admin_event(
            actor=request.user.username,
            actor_id=str(request.user.pk),
            action='ADMIN_LOGOUT',
            target_account=request.user.email or request.user.username,
            result='SUCCESS',
            request=request,
            details='Administrator signed out cleanly.',
        )

        return Response({'detail': 'Administrator logged out successfully.'}, status=status.HTTP_200_OK)


class AdminMeView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def get(self, request):
        profile = get_or_create_security_profile(request.user, default_must_change=False)
        return Response(_serialize_admin(request.user, profile), status=status.HTTP_200_OK)


class AdminSettingsView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def get(self, request):
        profile = get_or_create_security_profile(request.user, default_must_change=False)
        return Response(
            {
                'admin': _serialize_admin(request.user, profile),
                'security': {
                    'auth_mode': 'Passwordless Email OTP (HMAC-SHA256)',
                    'otp_expiry_seconds': ADMIN_OTP_EXPIRY_SECONDS,
                    'otp_cooldown_seconds': ADMIN_OTP_COOLDOWN_SECONDS,
                    'otp_max_attempts': 5,
                    'otp_purpose': 'ADMIN_LOGIN',
                    'request_rate_limit': '5/minute',
                    'verify_rate_limit': '10/minute',
                    'session_timeout_minutes': profile.session_timeout_minutes,
                    'last_login_ip': profile.last_login_ip,
                    'separate_token_scope': True,
                    'tenant_encryption_isolation': 'Zero-access enforced (DEKs/KEKs never exposed)',
                },
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request):
        profile = get_or_create_security_profile(request.user, default_must_change=False)
        changed = []

        if 'session_timeout_minutes' in request.data:
            try:
                mins = int(request.data.get('session_timeout_minutes'))
            except (TypeError, ValueError):
                return Response(
                    {'error': 'session_timeout_minutes must be an integer.', 'code': 'VALIDATION_ERROR'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if mins < 15 or mins > 480:
                return Response(
                    {'error': 'Session timeout must be between 15 and 480 minutes.', 'code': 'VALIDATION_ERROR'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            profile.session_timeout_minutes = mins
            changed.append(f'session_timeout_minutes={mins}')

        if changed:
            profile.save(update_fields=['session_timeout_minutes', 'updated_at'])
            log_admin_event(
                actor=request.user.username,
                actor_id=str(request.user.pk),
                action='ADMIN_SETTINGS_UPDATED',
                target_account=request.user.email or request.user.username,
                result='SUCCESS',
                request=request,
                details='Updated settings: ' + ', '.join(changed),
            )

        return self.get(request)
