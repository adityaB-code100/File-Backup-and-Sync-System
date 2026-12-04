from django.conf import settings
from django.db import models


class AdminSecurityProfile(models.Model):
    """
    Security metadata linked 1-to-1 with Django's built-in auth User.
    Enforces first-login password change, brute-force lockout, token revocation
    versioning, and session lifetime settings without storing any plaintext secrets.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='admin_security_profile',
    )
    must_change_password = models.BooleanField(default=True)
    password_changed_at = models.DateTimeField(null=True, blank=True)
    failed_login_attempts = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    token_version = models.PositiveIntegerField(default=1)
    session_timeout_minutes = models.PositiveIntegerField(default=60)
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'admin_security_profile'

    def __str__(self) -> str:
        return f"AdminSecurityProfile({self.user.username}, must_change={self.must_change_password})"


class RevokedAdminToken(models.Model):
    """Stores revoked admin JWT IDs (jti) so logout invalidates tokens immediately."""

    jti = models.CharField(max_length=64, unique=True, db_index=True)
    admin_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='revoked_admin_tokens',
    )
    revoked_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'admin_revoked_token'
        ordering = ['-revoked_at']

    def __str__(self) -> str:
        return f"RevokedAdminToken({self.jti})"


class AdminAuditLog(models.Model):
    """
    Immutable append-only audit log for Master Admin actions and security events.
    Never logs passwords, JWTs, OTPs, encryption keys, or file contents.
    """

    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.CharField(max_length=150, db_index=True)
    actor_id = models.CharField(max_length=64, blank=True, default='')
    action = models.CharField(max_length=80, db_index=True)
    target_account = models.CharField(max_length=254, blank=True, default='', db_index=True)
    result = models.CharField(max_length=32, default='SUCCESS', db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    details = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'admin_audit_log'
        ordering = ['-timestamp', '-id']

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'actor': self.actor,
            'actor_id': self.actor_id,
            'action': self.action,
            'target_account': self.target_account,
            'result': self.result,
            'ip_address': self.ip_address,
            'details': self.details,
        }


class AdminLoginOTP(models.Model):
    """
    Stores hashed, single-use, 5-minute Master Admin email OTP challenges.
    Never persists plaintext OTP codes.
    """

    admin_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='admin_login_otps',
    )
    email = models.EmailField(db_index=True)
    purpose = models.CharField(max_length=32, default='ADMIN_LOGIN', db_index=True)
    otp_salt = models.CharField(max_length=32)
    otp_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    is_used = models.BooleanField(default=False, db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)
    invalidated_reason = models.CharField(max_length=64, blank=True, default='')

    class Meta:
        db_table = 'admin_login_otp'
        ordering = ['-created_at', '-id']

    def __str__(self) -> str:
        return f"AdminLoginOTP({self.email}, purpose={self.purpose}, used={self.is_used})"
