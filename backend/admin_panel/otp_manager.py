import hashlib
import hmac
import logging
import secrets
import threading
from datetime import timedelta

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone as dj_timezone

from admin_panel.audit import log_admin_event
from admin_panel.auth import get_admin_jwt_signing_key
from admin_panel.models import AdminLoginOTP

logger = logging.getLogger('cloud_storage.admin_otp')

ADMIN_OTP_PURPOSE = 'ADMIN_LOGIN'
ADMIN_OTP_EXPIRY_SECONDS = 300       # 5 minutes
ADMIN_OTP_COOLDOWN_SECONDS = 60      # 60 seconds
ADMIN_OTP_MAX_ATTEMPTS = 5           # 5 wrong attempts per OTP

# Process-wide mutexes guarantee atomic single-active-OTP issuance and attempt counting
_otp_issue_lock = threading.Lock()
_otp_verify_lock = threading.Lock()


class AdminOTPCooldownError(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = max(1, int(retry_after))
        super().__init__(f"Please wait {self.retry_after} seconds before requesting another OTP.")


class AdminOTPDeliveryError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class AdminOTPVerificationError(Exception):
    def __init__(self, message: str, *, code: str, status_code: int = 401, remaining_attempts: int | None = None):
        self.message = message
        self.code = code
        self.status_code = status_code
        self.remaining_attempts = remaining_attempts
        super().__init__(message)


def _hash_admin_otp(raw_otp: str, email: str, salt: str) -> str:
    key = get_admin_jwt_signing_key().encode('utf-8')
    msg = f"{ADMIN_OTP_PURPOSE}:{email.strip().lower()}:{salt}:{raw_otp.strip()}".encode('utf-8')
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def generate_secure_six_digit_otp() -> str:
    """Generates a cryptographically secure 6-digit numeric OTP using OS CSPRNG."""
    return str(secrets.randbelow(900000) + 100000)


def deliver_admin_otp_via_microservice(email: str, raw_otp: str) -> None:
    """
    Delivers the Master Admin login OTP through the existing internal mail_otp_server
    SMTP pipeline using dedicated purpose='ADMIN_LOGIN'.
    NEVER logs OTPs and NEVER uses a predictable '123456' fallback.
    """
    otp_url = getattr(settings, 'OTP_SERVER_URL', 'http://127.0.0.1:8001').rstrip('/')
    service_secret = getattr(settings, 'OTP_SERVICE_SECRET', 'vaultcloud-internal-otp-secret-key-32b')
    url = f"{otp_url}/api/otp/email/deliver-admin"
    headers = {
        'Content-Type': 'application/json',
        'X-Service-Secret': service_secret,
    }
    payload = {
        'email': email.strip().lower(),
        'otp': raw_otp.strip(),
        'purpose': ADMIN_OTP_PURPOSE,
    }
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=8.0)
    except (requests.RequestException, OSError) as exc:
        logger.error(f"Internal OTP microservice unreachable during admin OTP dispatch: {exc}")
        raise AdminOTPDeliveryError(
            "Verification email service is unavailable. Verify the OTP microservice is running or use local shell recovery."
        ) from exc

    if resp.status_code != 200:
        detail = "Unable to deliver verification email."
        try:
            body = resp.json()
            if isinstance(body, dict) and isinstance(body.get('detail'), str):
                detail = body['detail']
        except Exception:
            pass
        logger.error(f"Admin OTP delivery rejected by OTP service (HTTP {resp.status_code}).")
        raise AdminOTPDeliveryError(detail)


def issue_admin_login_otp(
    *,
    admin_user,
    email: str,
    request=None,
    is_resend: bool = False,
    bypass_email_delivery: bool = False,
) -> tuple[AdminLoginOTP, str | None]:
    """
    Atomically enforces 60s cooldown, invalidates all previous unused OTPs for ADMIN_LOGIN,
    creates one new 5-minute hashed challenge, and dispatches via internal OTP SMTP service.

    Returns (challenge, raw_otp_if_bypass_else_None).
    Wait: raw_otp is ONLY returned when bypass_email_delivery=True (explicitly for local shell recovery CLI);
    normal HTTP callers NEVER receive the raw OTP.
    """
    email_clean = email.strip().lower()
    now = dj_timezone.now()

    with _otp_issue_lock:
        with transaction.atomic():
            if not bypass_email_delivery:
                latest = (
                    AdminLoginOTP.objects.filter(email=email_clean, purpose=ADMIN_OTP_PURPOSE)
                    .exclude(invalidated_reason='DELIVERY_FAILED')
                    .order_by('-created_at', '-id')
                    .first()
                )
                if latest:
                    elapsed = (now - latest.created_at).total_seconds()
                    if elapsed < ADMIN_OTP_COOLDOWN_SECONDS:
                        retry_after = int(ADMIN_OTP_COOLDOWN_SECONDS - elapsed) + 1
                        log_admin_event(
                            actor=admin_user.username,
                            actor_id=str(admin_user.pk),
                            action='ADMIN_OTP_RATE_LIMITED',
                            target_account=email_clean,
                            result='DENIED',
                            request=request,
                            details=f'Resend cooldown active ({retry_after}s remaining).',
                        )
                        raise AdminOTPCooldownError(retry_after)

            # Invalidate every prior unused OTP for this admin flow so only 1 OTP can ever be valid
            AdminLoginOTP.objects.filter(
                email=email_clean,
                purpose=ADMIN_OTP_PURPOSE,
                is_used=False,
            ).update(
                is_used=True,
                used_at=now,
                invalidated_reason='SUPERSEDED_BY_NEW_OTP',
            )

            raw_otp = generate_secure_six_digit_otp()
            salt = secrets.token_hex(16)
            otp_hash = _hash_admin_otp(raw_otp, email_clean, salt)

            challenge = AdminLoginOTP.objects.create(
                admin_user=admin_user,
                email=email_clean,
                purpose=ADMIN_OTP_PURPOSE,
                otp_salt=salt,
                otp_hash=otp_hash,
                expires_at=now + timedelta(seconds=ADMIN_OTP_EXPIRY_SECONDS),
                attempts=0,
                is_used=False,
            )

        # Deliver email outside DB lock if email transport requested
        if not bypass_email_delivery:
            try:
                deliver_admin_otp_via_microservice(email_clean, raw_otp)
            except AdminOTPDeliveryError as exc:
                challenge.is_used = True
                challenge.used_at = dj_timezone.now()
                challenge.invalidated_reason = 'DELIVERY_FAILED'
                challenge.save(update_fields=['is_used', 'used_at', 'invalidated_reason'])

                log_admin_event(
                    actor=admin_user.username,
                    actor_id=str(admin_user.pk),
                    action='ADMIN_OTP_DELIVERY_FAILED',
                    target_account=email_clean,
                    result='FAILURE',
                    request=request,
                    details=exc.message[:500],
                )
                raise

        audit_action = (
            'ADMIN_SHELL_RECOVERY_OTP_ISSUED'
            if bypass_email_delivery
            else ('ADMIN_OTP_RESENT' if is_resend else 'ADMIN_OTP_REQUESTED')
        )
        log_admin_event(
            actor='cli:manage.py' if bypass_email_delivery else admin_user.username,
            actor_id=str(admin_user.pk),
            action=audit_action,
            target_account=email_clean,
            result='SUCCESS',
            request=request,
            details='Single-use 5-minute verification challenge issued (OTP value not logged).',
        )

        return challenge, (raw_otp if bypass_email_delivery else None)


def verify_admin_login_otp(*, email: str, candidate_otp: str, request=None):
    """
    Verifies a 6-digit Master Admin email OTP in constant time.
    Enforces single-use, 5-minute expiration, max 5 failed attempts, and invalidates
    all remaining challenges on success.
    Returns the authenticated Django admin_user.
    """
    email_clean = email.strip().lower()
    otp_clean = candidate_otp.strip()
    now = dj_timezone.now()

    pending_error: AdminOTPVerificationError | None = None
    authenticated_user = None

    with _otp_verify_lock:
        with transaction.atomic():
            challenge = (
                AdminLoginOTP.objects.filter(
                    email=email_clean,
                    purpose=ADMIN_OTP_PURPOSE,
                    is_used=False,
                )
                .order_by('-created_at', '-id')
                .first()
            )
            if not challenge:
                log_admin_event(
                    actor=email_clean,
                    action='ADMIN_OTP_VERIFY_FAILED',
                    target_account=email_clean,
                    result='FAILURE',
                    request=request,
                    details='No active unused OTP challenge found.',
                )
                pending_error = AdminOTPVerificationError(
                    'Invalid or already used verification code.',
                    code='INVALID_OTP',
                    status_code=401,
                )
            elif now > challenge.expires_at:
                challenge.is_used = True
                challenge.used_at = now
                challenge.invalidated_reason = 'EXPIRED'
                challenge.save(update_fields=['is_used', 'used_at', 'invalidated_reason'])
                log_admin_event(
                    actor=challenge.admin_user.username,
                    actor_id=str(challenge.admin_user.pk),
                    action='ADMIN_OTP_EXPIRED',
                    target_account=email_clean,
                    result='FAILURE',
                    request=request,
                    details='Verification attempted after 5-minute OTP expiration.',
                )
                pending_error = AdminOTPVerificationError(
                    'Verification code has expired. Please request a new OTP.',
                    code='OTP_EXPIRED',
                    status_code=401,
                )
            else:
                challenge.attempts += 1
                if challenge.attempts > ADMIN_OTP_MAX_ATTEMPTS:
                    challenge.is_used = True
                    challenge.used_at = now
                    challenge.invalidated_reason = 'MAX_ATTEMPTS_EXCEEDED'
                    challenge.save(update_fields=['attempts', 'is_used', 'used_at', 'invalidated_reason'])
                    log_admin_event(
                        actor=challenge.admin_user.username,
                        actor_id=str(challenge.admin_user.pk),
                        action='ADMIN_OTP_RATE_LIMITED',
                        target_account=email_clean,
                        result='DENIED',
                        request=request,
                        details='Maximum OTP verification attempts exceeded.',
                    )
                    pending_error = AdminOTPVerificationError(
                        'Maximum verification attempts exceeded. Please request a new OTP.',
                        code='MAX_ATTEMPTS_EXCEEDED',
                        status_code=429,
                        remaining_attempts=0,
                    )
                else:
                    expected_hash = challenge.otp_hash
                    candidate_hash = _hash_admin_otp(otp_clean, email_clean, challenge.otp_salt)
                    is_valid = secrets.compare_digest(expected_hash, candidate_hash)

                    if not is_valid:
                        remaining = max(0, ADMIN_OTP_MAX_ATTEMPTS - challenge.attempts)
                        if remaining == 0:
                            challenge.is_used = True
                            challenge.used_at = now
                            challenge.invalidated_reason = 'MAX_ATTEMPTS_EXCEEDED'
                            challenge.save(update_fields=['attempts', 'is_used', 'used_at', 'invalidated_reason'])
                            log_admin_event(
                                actor=challenge.admin_user.username,
                                actor_id=str(challenge.admin_user.pk),
                                action='ADMIN_OTP_VERIFY_FAILED',
                                target_account=email_clean,
                                result='DENIED',
                                request=request,
                                details='Incorrect OTP provided (5/5 attempts reached; OTP invalidated).',
                            )
                            pending_error = AdminOTPVerificationError(
                                'Incorrect verification code. Maximum attempts exceeded — please request a new OTP.',
                                code='MAX_ATTEMPTS_EXCEEDED',
                                status_code=429,
                                remaining_attempts=0,
                            )
                        else:
                            challenge.save(update_fields=['attempts'])
                            log_admin_event(
                                actor=challenge.admin_user.username,
                                actor_id=str(challenge.admin_user.pk),
                                action='ADMIN_OTP_VERIFY_FAILED',
                                target_account=email_clean,
                                result='FAILURE',
                                request=request,
                                details=f'Incorrect verification code ({remaining} attempt(s) remaining).',
                            )
                            pending_error = AdminOTPVerificationError(
                                f'Invalid verification code. {remaining} attempt(s) remaining.',
                                code='INVALID_OTP',
                                status_code=401,
                                remaining_attempts=remaining,
                            )
                    else:
                        admin_user = challenge.admin_user
                        if not (admin_user.is_active and admin_user.is_staff and admin_user.is_superuser):
                            pending_error = AdminOTPVerificationError(
                                'Administrator privileges are missing or disabled.',
                                code='ADMIN_FORBIDDEN',
                                status_code=403,
                            )
                        else:
                            # Consume this OTP and invalidate any remaining unused challenges
                            challenge.is_used = True
                            challenge.used_at = now
                            challenge.invalidated_reason = 'VERIFIED'
                            challenge.save(update_fields=['attempts', 'is_used', 'used_at', 'invalidated_reason'])

                            AdminLoginOTP.objects.filter(
                                email=email_clean,
                                purpose=ADMIN_OTP_PURPOSE,
                                is_used=False,
                            ).update(
                                is_used=True,
                                used_at=now,
                                invalidated_reason='CONSUMED_ON_LOGIN',
                            )

                            log_admin_event(
                                actor=admin_user.username,
                                actor_id=str(admin_user.pk),
                                action='ADMIN_OTP_VERIFY_SUCCESS',
                                target_account=email_clean,
                                result='SUCCESS',
                                request=request,
                                details='Master Admin authenticated cleanly via single-use email OTP.',
                            )
                            authenticated_user = admin_user

    if pending_error is not None:
        raise pending_error
    return authenticated_user
