import logging
from datetime import datetime
import mongoengine as me

logger = logging.getLogger('cloud_storage.admin_telemetry')


class SyncOperationEvent(me.Document):
    """
    Lightweight operational telemetry event recorded on backend file/sync endpoints.
    Never stores file contents, plaintext keys, passwords, or JWTs.
    """

    user_id = me.StringField(required=True, max_length=64)
    user_email = me.StringField(default='', max_length=254)
    operation = me.StringField(required=True, max_length=32)  # upload | download | conflict
    status = me.StringField(required=True, max_length=24)     # success | failed | conflict
    file_id = me.StringField(default='', max_length=64)
    size_bytes = me.IntField(default=0)
    device_id = me.StringField(default='', max_length=64)
    error_code = me.StringField(default='', max_length=64)
    error_message = me.StringField(default='', max_length=300)
    timestamp = me.DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'sync_events',
        'indexes': [
            '-timestamp',
            'operation',
            'status',
            'user_id',
        ],
    }

    def to_dict(self) -> dict:
        from cloud_storage.timezone_utils import to_iso_utc
        return {
            'id': str(self.id),
            'user_id': self.user_id,
            'user_email': self.user_email,
            'operation': self.operation,
            'status': self.status,
            'file_id': self.file_id,
            'size_bytes': self.size_bytes,
            'device_id': self.device_id,
            'error_code': self.error_code,
            'error_message': self.error_message,
            'timestamp': to_iso_utc(self.timestamp),
        }


def record_sync_event(
    *,
    user=None,
    operation: str,
    status: str,
    file_id: str = '',
    size_bytes: int = 0,
    device_id: str = '',
    error_code: str = '',
    error_message: str = '',
) -> None:
    """
    Best-effort fail-safe telemetry recorder. Must NEVER raise or interfere
    with upload/download/sync API execution.
    """
    try:
        uid = str(getattr(user, 'id', '') or '') if user is not None else ''
        if not uid:
            return
        email = str(getattr(user, 'email', '') or '')[:254]
        SyncOperationEvent(
            user_id=uid[:64],
            user_email=email,
            operation=str(operation)[:32],
            status=str(status)[:24],
            file_id=str(file_id or '')[:64],
            size_bytes=max(0, int(size_bytes or 0)),
            device_id=str(device_id or '')[:64],
            error_code=str(error_code or '')[:64],
            error_message=str(error_message or '')[:300],
            timestamp=datetime.utcnow(),
        ).save()
    except Exception as exc:
        logger.debug(f"[telemetry] Failed to record sync event ({operation}/{status}): {exc}")
