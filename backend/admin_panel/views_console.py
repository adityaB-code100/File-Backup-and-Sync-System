import logging
import os
import shutil
import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import mongoengine as me
import requests
from bson import ObjectId
from django.conf import settings
from django.db.models import Q as DjangoQ
from mongoengine.queryset.visitor import Q as MongoQ
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from admin_panel.audit import log_admin_event
from admin_panel.auth import AdminJWTAuthentication
from admin_panel.models import AdminAuditLog
from admin_panel.permissions import IsMasterAdmin
from admin_panel.telemetry import SyncOperationEvent
from cloud_storage.timezone_utils import to_iso_utc
from files.models import File, FileVersion, Folder
from storage.backup_service import check_backup_destination

logger = logging.getLogger('cloud_storage.admin_console')


def _safe_int(val, default: int, minimum: int = 1, maximum: int = 100) -> int:
    try:
        parsed = int(val)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(parsed, maximum))


def _file_counts_by_owner(user_ids: list) -> dict[str, int]:
    """Efficiently counts active non-deleted files per owner ObjectId in one query."""
    if not user_ids:
        return {}
    try:
        pipeline = [
            {'$match': {'owner': {'$in': user_ids}, 'deleted': False}},
            {'$group': {'_id': '$owner', 'count': {'$sum': 1}}},
        ]
        counts = {}
        for row in File.objects._get_collection().aggregate(pipeline):
            counts[str(row['_id'])] = int(row.get('count', 0))
        return counts
    except Exception:
        # Clean fallback if aggregate is unavailable on a mock collection
        counts = {}
        for uid in user_ids:
            counts[str(uid)] = File.objects(owner=uid, deleted=False).count()
        return counts


def _serialize_admin_user_row(user: User, file_count: int = 0) -> dict:
    used = int(getattr(user, 'storage_used_bytes', 0) or 0)
    quota = int(getattr(user, 'storage_quota_bytes', 0) or 0)
    is_suspended = bool(getattr(user, 'is_suspended', False))
    is_verified = bool(getattr(user, 'is_email_verified', False))

    if is_suspended:
        acct_status = 'Suspended'
    elif is_verified:
        acct_status = 'Active'
    else:
        acct_status = 'Pending Verification'

    return {
        'id': str(user.id),
        'email': user.email,
        'full_name': getattr(user, 'full_name', '') or '',
        'is_email_verified': is_verified,
        'is_mobile_verified': bool(getattr(user, 'is_mobile_verified', False)),
        'is_suspended': is_suspended,
        'account_status': acct_status,
        'suspended_at': to_iso_utc(getattr(user, 'suspended_at', None)),
        'suspended_reason': getattr(user, 'suspended_reason', '') or '',
        'created_at': to_iso_utc(getattr(user, 'created_at', None)),
        'updated_at': to_iso_utc(getattr(user, 'updated_at', None)),
        'last_login_at': to_iso_utc(getattr(user, 'last_login_at', None)),
        'file_count': file_count,
        'storage_used_bytes': used,
        'storage_quota_bytes': quota,
        'usage_percentage': round((used / quota) * 100, 2) if quota > 0 else 0.0,
    }


def _aggregate_user_storage_totals() -> tuple[int, int]:
    """Returns (total_used_bytes, total_quota_bytes) via MongoDB $group."""
    try:
        pipeline = [
            {
                '$group': {
                    '_id': None,
                    'total_used': {'$sum': '$storage_used_bytes'},
                    'total_quota': {'$sum': '$storage_quota_bytes'},
                }
            }
        ]
        res = list(User.objects._get_collection().aggregate(pipeline))
        if res:
            return int(res[0].get('total_used', 0) or 0), int(res[0].get('total_quota', 0) or 0)
        return 0, 0
    except Exception:
        used = sum(int(getattr(u, 'storage_used_bytes', 0) or 0) for u in User.objects.only('storage_used_bytes'))
        quota = sum(int(getattr(u, 'storage_quota_bytes', 0) or 0) for u in User.objects.only('storage_quota_bytes'))
        return used, quota


def _aggregate_version_total_bytes() -> int:
    try:
        pipeline = [{'$group': {'_id': None, 'total': {'$sum': '$size_bytes'}}}]
        res = list(FileVersion.objects._get_collection().aggregate(pipeline))
        return int(res[0].get('total', 0) or 0) if res else 0
    except Exception:
        return sum(int(getattr(v, 'size_bytes', 0) or 0) for v in FileVersion.objects.only('size_bytes'))


def _build_date_buckets(days: int = 14) -> list[str]:
    today = datetime.utcnow().date()
    return [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]


def _mongo_error_response(exc: Exception) -> Response:
    logger.error(f"Admin MongoDB query failure: {exc}")
    return Response(
        {'error': 'Database service temporarily unavailable.', 'code': 'DATABASE_UNAVAILABLE'},
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


class AdminOverviewView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def get(self, request):
        try:
            total_users = User.objects.count()
            suspended_users = User.objects(is_suspended=True).count()
            active_users = User.objects(is_email_verified=True, is_suspended__ne=True).count()
            unverified_users = max(0, total_users - active_users - suspended_users)

            total_files = File.objects(deleted=False).count()
            trashed_files = File.objects(deleted=True).count()
            total_versions = FileVersion.objects.count()
            total_storage_used, total_storage_quota = _aggregate_user_storage_totals()

            now = datetime.utcnow()
            active_locks_count = File.objects(
                deleted=False,
                is_locked=True,
                lock_expires_at__gt=now,
            ).count()

            # Real synchronization telemetry counts (from SyncOperationEvent collection)
            succ_uploads = SyncOperationEvent.objects(operation='upload', status='success').count()
            fail_uploads = SyncOperationEvent.objects(operation='upload', status='failed').count()
            succ_downloads = SyncOperationEvent.objects(operation='download', status='success').count()
            fail_downloads = SyncOperationEvent.objects(operation='download', status='failed').count()
            conflict_events = SyncOperationEvent.objects(status='conflict').count()

            successful_syncs = succ_uploads + succ_downloads
            failed_syncs = fail_uploads + fail_downloads + conflict_events

            # Recent 8 registrations
            recent_users = list(User.objects.order_by('-created_at').limit(8))
            recent_ids = [u.id for u in recent_users]
            recent_file_counts = _file_counts_by_owner(recent_ids)
            recent_registrations = [
                _serialize_admin_user_row(u, recent_file_counts.get(str(u.id), 0))
                for u in recent_users
            ]

            # Real 14-day time series (no fabricated numbers)
            buckets = _build_date_buckets(14)
            cutoff_dt = datetime.utcnow() - timedelta(days=13)
            cutoff_start = datetime(cutoff_dt.year, cutoff_dt.month, cutoff_dt.day)

            reg_map = defaultdict(int)
            for u in User.objects(created_at__gte=cutoff_start).only('created_at'):
                if u.created_at:
                    reg_map[u.created_at.date().isoformat()] += 1

            storage_daily_map = defaultdict(int)
            for v in FileVersion.objects(created_at__gte=cutoff_start).only('created_at', 'size_bytes'):
                if v.created_at:
                    storage_daily_map[v.created_at.date().isoformat()] += int(v.size_bytes or 0)

            upload_day_map = defaultdict(int)
            download_day_map = defaultdict(int)
            fail_day_map = defaultdict(int)
            for ev in SyncOperationEvent.objects(timestamp__gte=cutoff_start).only('timestamp', 'operation', 'status'):
                if ev.timestamp:
                    d_key = ev.timestamp.date().isoformat()
                    if ev.status == 'success' and ev.operation == 'upload':
                        upload_day_map[d_key] += 1
                    elif ev.status == 'success' and ev.operation == 'download':
                        download_day_map[d_key] += 1
                    elif ev.status in ('failed', 'conflict'):
                        fail_day_map[d_key] += 1

            registrations_series = [{'date': d, 'count': reg_map[d]} for d in buckets]
            storage_series = [{'date': d, 'bytes_added': storage_daily_map[d]} for d in buckets]
            activity_series = [
                {
                    'date': d,
                    'uploads': upload_day_map[d],
                    'downloads': download_day_map[d],
                    'failures': fail_day_map[d],
                }
                for d in buckets
            ]

            return Response(
                {
                    'cards': {
                        'total_users': total_users,
                        'active_users': active_users,
                        'suspended_users': suspended_users,
                        'unverified_users': unverified_users,
                        'total_files': total_files,
                        'trashed_files': trashed_files,
                        'total_versions': total_versions,
                        'total_storage_consumed_bytes': total_storage_used,
                        'total_storage_quota_bytes': total_storage_quota,
                        'successful_sync_operations': successful_syncs,
                        'failed_sync_operations': failed_syncs,
                        'conflict_count': conflict_events,
                        'active_locks_count': active_locks_count,
                        'recent_registrations_count': User.objects(
                            created_at__gte=datetime.utcnow() - timedelta(days=7)
                        ).count(),
                    },
                    'recent_registrations': recent_registrations,
                    'charts': {
                        'registrations_over_time': registrations_series,
                        'storage_growth_over_time': storage_series,
                        'upload_download_activity': activity_series,
                        'sync_outcome_summary': {
                            'successful_uploads': succ_uploads,
                            'successful_downloads': succ_downloads,
                            'failed_operations': fail_uploads + fail_downloads,
                            'conflicts': conflict_events,
                        },
                    },
                    'meta': {
                        'telemetry_events_total': SyncOperationEvent.objects.count(),
                        'generated_at': to_iso_utc(datetime.utcnow()),
                    },
                },
                status=status.HTTP_200_OK,
            )
        except Exception as exc:
            return _mongo_error_response(exc)


class AdminUsersListView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def get(self, request):
        try:
            q = (request.query_params.get('q') or '').strip()
            status_filter = (request.query_params.get('status') or 'all').strip().lower()
            page = _safe_int(request.query_params.get('page'), 1, minimum=1, maximum=10000)
            page_size = _safe_int(request.query_params.get('page_size'), 20, minimum=1, maximum=100)

            qs = User.objects
            if status_filter == 'active':
                qs = qs.filter(is_email_verified=True, is_suspended__ne=True)
            elif status_filter == 'suspended':
                qs = qs.filter(is_suspended=True)
            elif status_filter in ('unverified', 'pending'):
                qs = qs.filter(is_email_verified__ne=True, is_suspended__ne=True)

            if q:
                query_filter = MongoQ(email__icontains=q) | MongoQ(full_name__icontains=q)
                if ObjectId.is_valid(q):
                    query_filter = query_filter | MongoQ(id=ObjectId(q))
                qs = qs.filter(query_filter)

            total = qs.count()
            offset = (page - 1) * page_size
            users = list(qs.order_by('-created_at').skip(offset).limit(page_size))
            user_ids = [u.id for u in users]
            file_counts = _file_counts_by_owner(user_ids)

            results = [
                _serialize_admin_user_row(u, file_counts.get(str(u.id), 0))
                for u in users
            ]

            return Response(
                {
                    'count': total,
                    'page': page,
                    'page_size': page_size,
                    'total_pages': max(1, (total + page_size - 1) // page_size),
                    'results': results,
                },
                status=status.HTTP_200_OK,
            )
        except Exception as exc:
            return _mongo_error_response(exc)


class AdminUserDetailView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def get(self, request, user_id):
        if not ObjectId.is_valid(user_id):
            return Response(
                {'error': 'Invalid user identifier.', 'code': 'VALIDATION_ERROR'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            user = User.objects.get(id=ObjectId(user_id))
        except User.DoesNotExist:
            return Response({'error': 'User not found.', 'code': 'NOT_FOUND'}, status=status.HTTP_404_NOT_FOUND)
        except Exception as exc:
            return _mongo_error_response(exc)

        try:
            now = datetime.utcnow()
            active_files = File.objects(owner=user, deleted=False).count()
            trashed_files = File.objects(owner=user, deleted=True).count()
            folder_count = Folder.objects(owner=user, deleted=False).count()
            version_count = FileVersion.objects(uploaded_by=user).count()
            active_locks = File.objects(
                owner=user,
                deleted=False,
                is_locked=True,
                lock_expires_at__gt=now,
            ).count()

            uid_str = str(user.id)
            sync_summary = {
                'successful_uploads': SyncOperationEvent.objects(user_id=uid_str, operation='upload', status='success').count(),
                'successful_downloads': SyncOperationEvent.objects(user_id=uid_str, operation='download', status='success').count(),
                'failed_operations': SyncOperationEvent.objects(user_id=uid_str, status='failed').count(),
                'conflicts': SyncOperationEvent.objects(user_id=uid_str, status='conflict').count(),
            }

            row = _serialize_admin_user_row(user, active_files)
            row.update({
                'country': getattr(user, 'country', '') or '',
                'state': getattr(user, 'state', '') or '',
                'city': getattr(user, 'city', '') or '',
                'trashed_files_count': trashed_files,
                'folder_count': folder_count,
                'version_count': version_count,
                'active_locks_count': active_locks,
                'sync_summary': sync_summary,
                # Explicit privacy confirmation: no password hash, JWT, DEK, or file contents returned
                'privacy_notice': 'Zero-knowledge isolation active: encryption keys and private file contents are omitted.',
            })
            return Response(row, status=status.HTTP_200_OK)
        except Exception as exc:
            return _mongo_error_response(exc)


class AdminUserStatusView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def post(self, request, user_id):
        if not ObjectId.is_valid(user_id):
            return Response(
                {'error': 'Invalid user identifier.', 'code': 'VALIDATION_ERROR'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        action = str(request.data.get('action') or '').strip().lower()
        reason = str(request.data.get('reason') or '').strip()[:300]

        if action not in ('suspend', 'activate'):
            return Response(
                {'error': "action must be 'suspend' or 'activate'.", 'code': 'VALIDATION_ERROR'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = User.objects.get(id=ObjectId(user_id))
        except User.DoesNotExist:
            return Response({'error': 'User not found.', 'code': 'NOT_FOUND'}, status=status.HTTP_404_NOT_FOUND)
        except Exception as exc:
            return _mongo_error_response(exc)

        if action == 'suspend':
            user.is_suspended = True
            user.suspended_at = datetime.utcnow()
            user.suspended_reason = reason or 'Suspended by administrator.'
            audit_action = 'USER_SUSPENDED'
            detail_msg = f"Account suspended. Reason: {user.suspended_reason}"
        else:
            user.is_suspended = False
            user.suspended_at = None
            user.suspended_reason = ''
            audit_action = 'USER_ACTIVATED'
            detail_msg = f"Account reactivated.{(' Note: ' + reason) if reason else ''}"

        user.updated_at = datetime.utcnow()
        user.save()

        log_admin_event(
            actor=request.user.username,
            actor_id=str(request.user.pk),
            action=audit_action,
            target_account=user.email,
            result='SUCCESS',
            request=request,
            details=detail_msg,
        )

        file_count = File.objects(owner=user, deleted=False).count()
        return Response(
            {
                'message': f"User {user.email} has been {'suspended' if user.is_suspended else 'activated'}.",
                'user': _serialize_admin_user_row(user, file_count),
            },
            status=status.HTTP_200_OK,
        )


class AdminStorageAnalyticsView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def get(self, request):
        try:
            page = _safe_int(request.query_params.get('page'), 1, minimum=1, maximum=10000)
            page_size = _safe_int(request.query_params.get('page_size'), 15, minimum=1, maximum=100)

            total_consumed, total_quota = _aggregate_user_storage_totals()
            logical_version_bytes = _aggregate_version_total_bytes()
            total_files = File.objects(deleted=False).count()
            trashed_files = File.objects(deleted=True).count()
            total_versions = FileVersion.objects.count()
            total_folders = Folder.objects(deleted=False).count()

            # Top 10 largest accounts
            top_users = list(User.objects.order_by('-storage_used_bytes').limit(10))
            top_ids = [u.id for u in top_users]
            top_counts = _file_counts_by_owner(top_ids)
            largest_accounts = [
                _serialize_admin_user_row(u, top_counts.get(str(u.id), 0))
                for u in top_users
            ]

            # Paginated per-user storage breakdown
            total_users = User.objects.count()
            offset = (page - 1) * page_size
            paged_users = list(User.objects.order_by('-storage_used_bytes').skip(offset).limit(page_size))
            paged_counts = _file_counts_by_owner([u.id for u in paged_users])
            storage_by_user = [
                _serialize_admin_user_row(u, paged_counts.get(str(u.id), 0))
                for u in paged_users
            ]

            # Daily growth over last 14 days from FileVersion.created_at
            buckets = _build_date_buckets(14)
            cutoff_dt = datetime.utcnow() - timedelta(days=13)
            cutoff_start = datetime(cutoff_dt.year, cutoff_dt.month, cutoff_dt.day)
            daily_bytes = defaultdict(int)
            daily_versions = defaultdict(int)
            for v in FileVersion.objects(created_at__gte=cutoff_start).only('created_at', 'size_bytes'):
                if v.created_at:
                    d_key = v.created_at.date().isoformat()
                    daily_bytes[d_key] += int(v.size_bytes or 0)
                    daily_versions[d_key] += 1

            growth_series = [
                {
                    'date': d,
                    'bytes_added': daily_bytes[d],
                    'versions_created': daily_versions[d],
                }
                for d in buckets
            ]

            return Response(
                {
                    'summary': {
                        'total_consumed_bytes': total_consumed,
                        'total_quota_bytes': total_quota,
                        'logical_version_bytes': logical_version_bytes,
                        'deduplication_saved_bytes': max(0, logical_version_bytes - total_consumed),
                        'overall_quota_utilization_pct': (
                            round((total_consumed / total_quota) * 100, 2) if total_quota > 0 else 0.0
                        ),
                        'total_files': total_files,
                        'trashed_files': trashed_files,
                        'total_versions': total_versions,
                        'total_folders': total_folders,
                    },
                    'largest_accounts': largest_accounts,
                    'storage_by_user': {
                        'count': total_users,
                        'page': page,
                        'page_size': page_size,
                        'total_pages': max(1, (total_users + page_size - 1) // page_size),
                        'results': storage_by_user,
                    },
                    'storage_growth_series': growth_series,
                    'accounting_note': (
                        'Metrics are aggregated directly from database metadata (users, files, file_versions). '
                        'Encrypted blobs are never decrypted or scanned for statistics.'
                    ),
                },
                status=status.HTTP_200_OK,
            )
        except Exception as exc:
            return _mongo_error_response(exc)


class AdminSyncMonitoringView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def get(self, request):
        try:
            page = _safe_int(request.query_params.get('page'), 1, minimum=1, maximum=10000)
            page_size = _safe_int(request.query_params.get('page_size'), 20, minimum=1, maximum=100)

            succ_uploads = SyncOperationEvent.objects(operation='upload', status='success').count()
            fail_uploads = SyncOperationEvent.objects(operation='upload', status='failed').count()
            succ_downloads = SyncOperationEvent.objects(operation='download', status='success').count()
            fail_downloads = SyncOperationEvent.objects(operation='download', status='failed').count()
            conflict_count = SyncOperationEvent.objects(status='conflict').count()

            latest_event = SyncOperationEvent.objects.order_by('-timestamp').first()
            latest_file = File.objects.order_by('-updated_at').first()
            last_sync_ts = None
            if latest_event and latest_event.timestamp:
                last_sync_ts = to_iso_utc(latest_event.timestamp)
            elif latest_file and latest_file.updated_at:
                last_sync_ts = to_iso_utc(latest_file.updated_at)

            now = datetime.utcnow()
            active_locked_files = list(
                File.objects(deleted=False, is_locked=True, lock_expires_at__gt=now).only(
                    'id', 'lock_owner', 'lock_device_id', 'lock_expires_at'
                ).limit(20)
            )
            active_locks = [
                {
                    'file_id': str(f.id),
                    'owner_id': str(f.lock_owner.id) if f.lock_owner else None,
                    'device_id': f.lock_device_id or 'web/unspecified',
                    'expires_at': to_iso_utc(f.lock_expires_at),
                }
                for f in active_locked_files
            ]

            recent_errors = [
                ev.to_dict()
                for ev in SyncOperationEvent.objects(status__in=['failed', 'conflict']).order_by('-timestamp').limit(25)
            ]

            total_events = SyncOperationEvent.objects.count()
            offset = (page - 1) * page_size
            recent_events = [
                ev.to_dict()
                for ev in SyncOperationEvent.objects.order_by('-timestamp').skip(offset).limit(page_size)
            ]

            buckets = _build_date_buckets(14)
            cutoff_dt = datetime.utcnow() - timedelta(days=13)
            cutoff_start = datetime(cutoff_dt.year, cutoff_dt.month, cutoff_dt.day)
            up_map = defaultdict(int)
            down_map = defaultdict(int)
            err_map = defaultdict(int)
            for ev in SyncOperationEvent.objects(timestamp__gte=cutoff_start).only('timestamp', 'operation', 'status'):
                if ev.timestamp:
                    d_key = ev.timestamp.date().isoformat()
                    if ev.status == 'success' and ev.operation == 'upload':
                        up_map[d_key] += 1
                    elif ev.status == 'success' and ev.operation == 'download':
                        down_map[d_key] += 1
                    elif ev.status in ('failed', 'conflict'):
                        err_map[d_key] += 1

            activity_series = [
                {
                    'date': d,
                    'uploads': up_map[d],
                    'downloads': down_map[d],
                    'errors': err_map[d],
                }
                for d in buckets
            ]

            return Response(
                {
                    'summary': {
                        'successful_uploads': succ_uploads,
                        'failed_uploads': fail_uploads,
                        'successful_downloads': succ_downloads,
                        'failed_downloads': fail_downloads,
                        'conflict_count': conflict_count,
                        'last_sync_timestamp': last_sync_ts,
                        'active_locks_count': File.objects(
                            deleted=False, is_locked=True, lock_expires_at__gt=now
                        ).count(),
                        'total_tracked_operations': total_events,
                    },
                    'active_operations': {
                        'active_locks': active_locks,
                        'note': (
                            'Currently active items reflect real non-expired server file locks held during sync. '
                            'Desktop agents do not maintain continuous server-side WebSocket/heartbeat streams.'
                        ),
                    },
                    'recent_errors': recent_errors,
                    'recent_events': {
                        'count': total_events,
                        'page': page,
                        'page_size': page_size,
                        'total_pages': max(1, (total_events + page_size - 1) // page_size),
                        'results': recent_events,
                    },
                    'activity_series': activity_series,
                },
                status=status.HTTP_200_OK,
            )
        except Exception as exc:
            return _mongo_error_response(exc)


class AdminSystemHealthView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def get(self, request):
        components = {}

        # 1. Django Backend
        components['django_backend'] = {
            'name': 'Django REST Backend',
            'status': 'Online',
            'detail': 'API runtime responding normally.',
            'latency_ms': 1,
        }

        # 2. MongoDB Atlas Connectivity
        t0 = time.perf_counter()
        try:
            db_handle = me.get_db()
            db_handle.command('ping')
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            mongo_status = 'Degraded' if latency_ms > 1500 else 'Online'
            components['mongodb_atlas'] = {
                'name': 'MongoDB Database',
                'status': mongo_status,
                'detail': f'Ping succeeded ({latency_ms} ms).',
                'latency_ms': latency_ms,
            }
        except Exception:
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            components['mongodb_atlas'] = {
                'name': 'MongoDB Database',
                'status': 'Offline',
                'detail': 'Could not reach configured MongoDB database.',
                'latency_ms': latency_ms,
            }

        # 3. Primary File Storage Availability, Disk Space & Write Permission
        storage_root = Path(getattr(settings, 'STORAGE_ROOT', Path(settings.BASE_DIR) / 'file_storage')).resolve()
        write_ok = False
        free_bytes = 0
        total_bytes = 0
        free_pct = 0.0
        storage_status = 'Offline'
        storage_detail = 'Storage directory unavailable.'

        try:
            storage_root.mkdir(parents=True, exist_ok=True)
            probe = storage_root / f'.health_probe_{uuid.uuid4().hex}.tmp'
            with open(probe, 'w', encoding='utf-8') as fh:
                fh.write('ok')
            probe.unlink(missing_ok=True)
            write_ok = True

            usage = shutil.disk_usage(storage_root)
            free_bytes = int(usage.free)
            total_bytes = int(usage.total)
            free_pct = round((free_bytes / total_bytes) * 100, 2) if total_bytes > 0 else 0.0

            if free_pct < 5.0:
                storage_status = 'Degraded'
                storage_detail = f'Storage writable, low free disk space ({free_pct}% free).'
            else:
                storage_status = 'Online'
                storage_detail = f'Writable with {free_pct}% free disk capacity.'
        except PermissionError:
            storage_status = 'Degraded'
            storage_detail = 'Storage directory exists but lacks write permission.'
        except Exception:
            storage_status = 'Offline'
            storage_detail = 'Primary file storage check failed.'

        components['file_storage'] = {
            'name': 'Encrypted File Storage',
            'status': storage_status,
            'detail': storage_detail,
            'write_permission': write_ok,
            'free_bytes': free_bytes,
            'total_bytes': total_bytes,
            'free_percentage': free_pct,
        }

        # 4. Secondary Backup Storage
        try:
            sec_check = check_backup_destination()
            sec_ok = bool(sec_check.get('ok'))
            sec_status_code = sec_check.get('status', 'UNAVAILABLE')
            components['secondary_backup'] = {
                'name': 'Secondary Encrypted Backup',
                'status': 'Online' if sec_ok else 'Offline',
                'detail': (
                    f"Backup target available ({sec_check.get('free_mb', 0)} MB free)."
                    if sec_ok
                    else f"Backup destination {sec_status_code.lower().replace('_', ' ')}."
                ),
                'free_bytes': int(sec_check.get('free_bytes', 0) or 0),
            }
        except Exception:
            components['secondary_backup'] = {
                'name': 'Secondary Encrypted Backup',
                'status': 'Unknown',
                'detail': 'Unable to evaluate secondary backup target.',
                'free_bytes': 0,
            }

        # 5. Internal OTP Microservice Connectivity (never expose internal URL or secret)
        otp_url = getattr(settings, 'OTP_SERVER_URL', 'http://127.0.0.1:8001').rstrip('/')
        t_otp = time.perf_counter()
        try:
            resp = requests.get(f"{otp_url}/health", timeout=2.5)
            otp_latency = round((time.perf_counter() - t_otp) * 1000, 1)
            if resp.status_code == 200:
                components['otp_service'] = {
                    'name': 'OTP Microservice (Internal)',
                    'status': 'Online',
                    'detail': f'Internal health check passed ({otp_latency} ms).',
                    'latency_ms': otp_latency,
                }
            else:
                components['otp_service'] = {
                    'name': 'OTP Microservice (Internal)',
                    'status': 'Degraded',
                    'detail': f'Internal service returned HTTP {resp.status_code}.',
                    'latency_ms': otp_latency,
                }
        except requests.RequestException:
            otp_latency = round((time.perf_counter() - t_otp) * 1000, 1)
            components['otp_service'] = {
                'name': 'OTP Microservice (Internal)',
                'status': 'Offline',
                'detail': 'Internal OTP microservice unreachable.',
                'latency_ms': otp_latency,
            }

        # 6. Overall API Health
        core_statuses = [
            components['django_backend']['status'],
            components['mongodb_atlas']['status'],
            components['file_storage']['status'],
        ]
        if 'Offline' in core_statuses:
            api_status = 'Offline'
            api_detail = 'One or more critical core dependencies (database or primary storage) are offline.'
        elif 'Degraded' in core_statuses or components['otp_service']['status'] != 'Online':
            api_status = 'Degraded'
            api_detail = 'Core API operational; auxiliary or storage capacity warning detected.'
        else:
            api_status = 'Online'
            api_detail = 'All critical platform services are healthy.'

        components['api_health'] = {
            'name': 'Overall API Health',
            'status': api_status,
            'detail': api_detail,
        }

        return Response(
            {
                'overall_status': api_status,
                'checked_at': to_iso_utc(datetime.utcnow()),
                'components': components,
            },
            status=status.HTTP_200_OK,
        )


class AdminAuditLogListView(APIView):
    authentication_classes = [AdminJWTAuthentication]
    permission_classes = [IsMasterAdmin]

    def get(self, request):
        q = (request.query_params.get('q') or '').strip()
        action = (request.query_params.get('action') or '').strip().upper()
        result_filter = (request.query_params.get('result') or '').strip().upper()
        page = _safe_int(request.query_params.get('page'), 1, minimum=1, maximum=10000)
        page_size = _safe_int(request.query_params.get('page_size'), 25, minimum=1, maximum=100)

        qs = AdminAuditLog.objects.all()
        if action and action != 'ALL':
            qs = qs.filter(action=action)
        if result_filter and result_filter != 'ALL':
            qs = qs.filter(result=result_filter)
        if q:
            qs = qs.filter(
                DjangoQ(actor__icontains=q)
                | DjangoQ(target_account__icontains=q)
                | DjangoQ(action__icontains=q)
                | DjangoQ(details__icontains=q)
            )

        total = qs.count()
        offset = (page - 1) * page_size
        items = [log.to_dict() for log in qs[offset:offset + page_size]]

        available_actions = list(
            AdminAuditLog.objects.values_list('action', flat=True).distinct().order_by('action')
        )

        return Response(
            {
                'count': total,
                'page': page,
                'page_size': page_size,
                'total_pages': max(1, (total + page_size - 1) // page_size),
                'available_actions': available_actions,
                'results': items,
            },
            status=status.HTTP_200_OK,
        )
