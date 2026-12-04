import logging
from admin_panel.models import AdminAuditLog

logger = logging.getLogger('cloud_storage.admin_audit')


def get_client_ip(request) -> str | None:
    """Extracts client IP cleanly without crashing on malformed headers."""
    if request is None:
        return None
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        ip = xff.split(',')[0].strip()
        if ip:
            return ip[:45]
    remote = request.META.get('REMOTE_ADDR')
    return str(remote)[:45] if remote else None


def log_admin_event(
    *,
    actor: str,
    action: str,
    result: str = 'SUCCESS',
    target_account: str = '',
    actor_id: str = '',
    request=None,
    ip_address: str | None = None,
    details: str = '',
) -> AdminAuditLog | None:
    """
    Records an immutable AdminAuditLog entry. Never logs credentials or tokens.
    """
    try:
        resolved_ip = ip_address if ip_address is not None else get_client_ip(request)
        entry = AdminAuditLog.objects.create(
            actor=str(actor or 'anonymous')[:150],
            actor_id=str(actor_id or '')[:64],
            action=str(action)[:80],
            target_account=str(target_account or '')[:254],
            result=str(result or 'SUCCESS')[:32],
            ip_address=resolved_ip,
            details=str(details or '')[:1000],
        )
        return entry
    except Exception as exc:
        logger.error(f"Failed to persist AdminAuditLog ({action}): {exc}")
        return None
