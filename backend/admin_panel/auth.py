import hashlib
import hmac
import os
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone

import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework import authentication
from rest_framework.exceptions import AuthenticationFailed

from admin_panel.bootstrap import get_or_create_security_profile
from admin_panel.models import RevokedAdminToken


ADMIN_TOKEN_SCOPE = 'master_admin'


def get_admin_jwt_signing_key() -> str:
    """
    Returns a dedicated signing key for Master Admin JWTs, strictly cryptographically
    domain-separated from normal user JWTs so normal user tokens can never verify
    as admin tokens (and vice versa).
    """
    explicit = (os.getenv('ADMIN_JWT_SIGNING_KEY') or '').strip()
    if explicit:
        return explicit
    base_secret = str(getattr(settings, 'SECRET_KEY', 'fallback-dev-secret'))
    return hmac.new(
        base_secret.encode('utf-8'),
        b'VaultCloud::MasterAdminJWT::SigningKey::v1',
        hashlib.sha256,
    ).hexdigest()


def issue_admin_tokens(
    admin_user,
    session_timeout_minutes: int | None = None,
    auth_method: str = 'email_otp',
) -> dict:
    """
    Issues short-lived access + refresh JWTs bound strictly to:
      - scope = 'master_admin'
      - auth_method = 'email_otp'
      - admin_id = Django auth_user.pk
      - token_version = AdminSecurityProfile.token_version
      - unique jti for immediate revocation on logout
    """
    profile = get_or_create_security_profile(admin_user, default_must_change=False)
    timeout_mins = int(session_timeout_minutes or profile.session_timeout_minutes or 60)
    timeout_mins = max(5, min(timeout_mins, 480))

    now = datetime.now(dt_timezone.utc)
    signing_key = get_admin_jwt_signing_key()

    access_jti = uuid.uuid4().hex
    refresh_jti = uuid.uuid4().hex

    access_payload = {
        'scope': ADMIN_TOKEN_SCOPE,
        'token_type': 'admin_access',
        'auth_method': auth_method,
        'admin_id': admin_user.pk,
        'username': admin_user.username,
        'token_version': profile.token_version,
        'jti': access_jti,
        'iat': int(now.timestamp()),
        'exp': int((now + timedelta(minutes=timeout_mins)).timestamp()),
    }

    refresh_payload = {
        'scope': ADMIN_TOKEN_SCOPE,
        'token_type': 'admin_refresh',
        'auth_method': auth_method,
        'admin_id': admin_user.pk,
        'token_version': profile.token_version,
        'jti': refresh_jti,
        'iat': int(now.timestamp()),
        'exp': int((now + timedelta(hours=12)).timestamp()),
    }

    return {
        'access': jwt.encode(access_payload, signing_key, algorithm='HS256'),
        'refresh': jwt.encode(refresh_payload, signing_key, algorithm='HS256'),
        'expires_in_seconds': timeout_mins * 60,
    }


def decode_and_validate_admin_token(raw_token: str, expected_type: str = 'admin_access'):
    """Decodes, verifies signature/expiry/scope/revocation/role, and returns (user, payload)."""
    signing_key = get_admin_jwt_signing_key()
    try:
        payload = jwt.decode(raw_token, signing_key, algorithms=['HS256'])
    except jwt.ExpiredSignatureError:
        raise AuthenticationFailed('Admin session has expired. Please sign in again.', code='admin_token_expired')
    except jwt.PyJWTError:
        raise AuthenticationFailed('Invalid administrator token.', code='admin_token_invalid')

    if payload.get('scope') != ADMIN_TOKEN_SCOPE or payload.get('token_type') != expected_type:
        raise AuthenticationFailed('Token is not authorized for administrator access.', code='invalid_admin_scope')

    if payload.get('auth_method') != 'email_otp':
        raise AuthenticationFailed('Administrator session must be authenticated via email OTP.', code='otp_auth_required')

    jti = payload.get('jti')
    if not jti or RevokedAdminToken.objects.filter(jti=jti).exists():
        raise AuthenticationFailed('Administrator session has been revoked.', code='admin_token_revoked')

    admin_id = payload.get('admin_id')
    if not admin_id:
        raise AuthenticationFailed('Malformed administrator token.', code='admin_token_invalid')

    AuthUser = get_user_model()
    try:
        admin_user = AuthUser.objects.get(pk=admin_id)
    except AuthUser.DoesNotExist:
        raise AuthenticationFailed('Administrator account not found.', code='admin_not_found')

    # Never rely on username alone: enforce Django active, staff, and superuser flags
    if not (admin_user.is_active and admin_user.is_staff and admin_user.is_superuser):
        raise AuthenticationFailed('Administrator privileges are disabled or missing.', code='admin_forbidden')

    profile = get_or_create_security_profile(admin_user, default_must_change=False)
    if int(payload.get('token_version', -1)) != int(profile.token_version):
        raise AuthenticationFailed('Administrator session was invalidated. Please sign in again.', code='admin_token_stale')

    # Mark explicitly on user instance so permission checks distinguish Django admin vs Mongo User
    setattr(admin_user, 'is_django_master_admin', True)
    setattr(admin_user, '_admin_jwt_payload', payload)
    return admin_user, payload


class AdminJWTAuthentication(authentication.BaseAuthentication):
    """
    DRF Authentication class dedicated exclusively to Master Admin endpoints.
    Uses `Bearer <admin_access_jwt>` signed with `ADMIN_JWT_SIGNING_KEY`.
    """

    keyword = 'Bearer'

    def authenticate(self, request):
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth_header:
            return None

        parts = auth_header.split()
        if len(parts) != 2 or parts[0] != self.keyword:
            raise AuthenticationFailed('Invalid Authorization header format.', code='invalid_auth_header')

        raw_token = parts[1]
        admin_user, _payload = decode_and_validate_admin_token(raw_token, expected_type='admin_access')
        return (admin_user, raw_token)

    def authenticate_header(self, request):
        return self.keyword
