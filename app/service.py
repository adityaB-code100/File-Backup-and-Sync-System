"""
Desktop Sync Service Controller for the VaultCloud Desktop Agent.

Provides a thread-safe facade over the existing synchronization, auth, SQLite,
and Watchdog modules without altering any core sync, encryption, or DB schemas.
"""

from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import requests

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

try:
    import config
    if not hasattr(config, "get_backend_url"):
        raise ImportError("Shadowed config module")
except ImportError:
    from app import config

import auth as auth_mod
import db
import drive_client
import reconciler
import sync_engine
from watcher import IgnorePathContext, IndividualFileMonitor, start_watcher

logger = logging.getLogger("vaultcloud.service")

APP_VERSION = "1.0.0"

# Canonical UI / Agent Connection States
STATE_CONNECTED = "Connected"
STATE_CONNECTING = "Connecting"
STATE_SYNCING = "Syncing"
STATE_PAUSED = "Paused"
STATE_OFFLINE = "Offline"
STATE_AUTH_REQUIRED = "Authentication Required"
STATE_ERROR = "Error"

# Activity Event Kinds
ACT_UPLOADED = "uploaded"
ACT_DOWNLOADED = "downloaded"
ACT_UPDATED = "updated"
ACT_DELETED = "deleted"
ACT_SYNC_DONE = "sync_completed"
ACT_SYNC_FAIL = "sync_failed"
ACT_CONFLICT = "conflict"
ACT_CONN_LOST = "connection_lost"
ACT_CONN_RESTORED = "connection_restored"
ACT_PAUSED = "paused"
ACT_RESUMED = "resumed"


@dataclass
class ActivityEntry:
    timestamp: str
    kind: str
    title: str
    detail: str = ""
    file_path: str = ""


@dataclass
class SyncSnapshot:
    state: str = STATE_CONNECTING
    state_detail: str = "Initializing..."
    email: str = ""
    user_id: str = ""
    sync_folder: str = ""
    is_paused: bool = False
    is_syncing: bool = False
    last_sync_time: str = ""
    uploaded_count: int = 0
    downloaded_count: int = 0
    tracked_count: int = 0
    conflict_count: int = 0
    storage_used_bytes: int | None = None
    storage_quota_bytes: int | None = None
    storage_percentage: float | None = None
    backend_url: str = field(default_factory=config.get_backend_url)


# ---------------------------------------------------------------------------
# SQLite UI preference helpers (uses existing `config` table; no schema changes)
# ---------------------------------------------------------------------------

def get_ui_pref(key: str, default: str = "") -> str:
    try:
        db.init_db()
        with db._get_connection() as conn:
            row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
            if row and row["value"] is not None:
                return str(row["value"])
    except Exception as exc:
        logger.debug(f"Could not read UI preference '{key}': {exc}")
    return default


def set_ui_pref(key: str, value: str) -> None:
    try:
        db.init_db()
        with db._get_connection() as conn:
            conn.execute("INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)", (key, str(value)))
            conn.commit()
    except Exception as exc:
        logger.warning(f"Could not persist UI preference '{key}': {exc}")


# ---------------------------------------------------------------------------
# Windows startup helper (HKCU only, non-invasive)
# ---------------------------------------------------------------------------

_STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_STARTUP_VALUE_NAME = "VaultCloudSyncAgent"


def is_startup_supported() -> bool:
    return sys.platform == "win32"


def is_startup_enabled() -> bool:
    if not is_startup_supported():
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _STARTUP_REG_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, _STARTUP_VALUE_NAME)
            return True
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_startup_enabled(enabled: bool) -> tuple[bool, str]:
    if not is_startup_supported():
        return False, "Automatic startup toggle is only supported on Windows."
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _STARTUP_REG_PATH, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ
        ) as key:
            if enabled:
                exe = sys.executable
                pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
                runner = pythonw if os.path.exists(pythonw) else exe
                gui_script = os.path.abspath(os.path.join(APP_DIR, "gui.py"))
                cmd = f'"{runner}" "{gui_script}" --minimized'
                winreg.SetValueEx(key, _STARTUP_VALUE_NAME, 0, winreg.REG_SZ, cmd)
                return True, "VaultCloud will launch automatically on Windows sign-in."
            else:
                try:
                    winreg.DeleteValue(key, _STARTUP_VALUE_NAME)
                except FileNotFoundError:
                    pass
                return True, "Removed VaultCloud from Windows startup."
    except Exception as exc:
        return False, f"Could not update startup setting: {exc}"


# ---------------------------------------------------------------------------
# Thread-safe Desktop Sync Service
# ---------------------------------------------------------------------------

class DesktopSyncService:
    """
    Coordinates authentication, folder watching, periodic bidirectional sync,
    conflict resolution, storage usage querying, and UI notifications.
    """

    def __init__(self):
        db.init_db()
        self.device_id = db.get_device_id()

        default_folder = os.path.abspath(os.path.join(str(config.PROJECT_ROOT), "synced_folder"))
        saved_folder = get_ui_pref("ui_sync_folder", default_folder)
        self._sync_folder = os.path.abspath(saved_folder or default_folder)
        os.makedirs(self._sync_folder, exist_ok=True)

        self._auto_sync = get_ui_pref("ui_auto_sync", "true").lower() == "true"
        self._remember_login = get_ui_pref("ui_remember_login", "true").lower() == "true"
        self._theme = get_ui_pref("ui_theme", "light")

        self._lock = threading.RLock()
        self._sync_run_lock = threading.Lock()
        self._shutdown_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._is_shutting_down = False

        self._auth: auth_mod.VaultCloudAuth | None = None
        self._current_user: dict | None = None

        self._state: str = STATE_CONNECTING
        self._state_detail: str = "Checking saved session..."
        self._is_paused: bool = not self._auto_sync
        self._is_syncing: bool = False
        self._was_offline: bool = False

        self._last_sync_time: str = ""
        self._uploaded_count: int = 0
        self._downloaded_count: int = 0
        self._storage_used: int | None = None
        self._storage_quota: int | None = None
        self._storage_pct: float | None = None

        self._activities: list[ActivityEntry] = []
        self._listeners: list[Callable[[], None]] = []

        # Watchdog & worker threads (strictly single instances)
        self._event_queue: queue.Queue = queue.Queue()
        self._folder_observer = None
        self._individual_monitor: IndividualFileMonitor | None = None
        self._consumer_thread: threading.Thread | None = None
        self._poller_thread: threading.Thread | None = None
        self._manual_sync_thread: threading.Thread | None = None
        self._started_workers = False

        self._seed_last_sync_from_db()

    # ── Observer Pattern (UI subscribes; service stays UI-framework agnostic) ──

    def subscribe(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def _notify(self) -> None:
        with self._lock:
            callbacks = list(self._listeners)
        for cb in callbacks:
            try:
                cb()
            except Exception as exc:
                logger.debug(f"Listener notification error: {exc}")

    # ── State & Activity Helpers ──

    def _set_state(self, state: str, detail: str = "") -> None:
        with self._lock:
            prev_state = self._state
            self._state = state
            self._state_detail = detail
            if state == STATE_OFFLINE and not self._was_offline:
                self._was_offline = True
                self._add_activity_locked(
                    ACT_CONN_LOST,
                    "Connection lost",
                    detail or "Unable to reach VaultCloud backend.",
                )
            elif state in (STATE_CONNECTED, STATE_SYNCING) and self._was_offline:
                self._was_offline = False
                self._add_activity_locked(
                    ACT_CONN_RESTORED,
                    "Connection restored",
                    f"Connected to {config.get_backend_url()}",
                )
        if prev_state != state or detail:
            self._notify()

    def _add_activity(self, kind: str, title: str, detail: str = "", file_path: str = "") -> None:
        with self._lock:
            self._add_activity_locked(kind, title, detail, file_path)
        self._notify()

    def _add_activity_locked(self, kind: str, title: str, detail: str = "", file_path: str = "") -> None:
        entry = ActivityEntry(
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            kind=kind,
            title=title,
            detail=detail,
            file_path=file_path,
        )
        self._activities.insert(0, entry)
        if len(self._activities) > 250:
            self._activities = self._activities[:250]

    def _seed_last_sync_from_db(self) -> None:
        records = db.all_records()
        times = [r.get("last_sync_time") for r in records if r.get("last_sync_time")]
        if times:
            self._last_sync_time = max(times)

    def get_snapshot(self) -> SyncSnapshot:
        with self._lock:
            records = db.all_records()
            conflicts = self._collect_conflicts_locked(records)
            email = self._current_user.get("email", "") if self._current_user else ""
            uid = str(self._current_user.get("id", "")) if self._current_user else ""
            active_records = [r for r in records if not r.get("is_tombstone")]
            return SyncSnapshot(
                state=self._state,
                state_detail=self._state_detail,
                email=email,
                user_id=uid,
                sync_folder=self._sync_folder,
                is_paused=self._is_paused,
                is_syncing=self._is_syncing,
                last_sync_time=self._last_sync_time,
                uploaded_count=self._uploaded_count,
                downloaded_count=self._downloaded_count,
                tracked_count=len(active_records),
                conflict_count=len(conflicts),
                storage_used_bytes=self._storage_used,
                storage_quota_bytes=self._storage_quota,
                storage_percentage=self._storage_pct,
                backend_url=config.get_backend_url(),
            )

    def get_activities(self) -> list[ActivityEntry]:
        with self._lock:
            return list(self._activities)

    def get_sync_folder(self) -> str:
        with self._lock:
            return self._sync_folder

    def get_theme(self) -> str:
        with self._lock:
            return self._theme

    def set_theme(self, theme: str) -> None:
        normalized = "dark" if theme == "dark" else "light"
        with self._lock:
            self._theme = normalized
        set_ui_pref("ui_theme", normalized)
        self._notify()

    def get_auto_sync(self) -> bool:
        with self._lock:
            return self._auto_sync

    def set_auto_sync(self, enabled: bool) -> None:
        with self._lock:
            self._auto_sync = bool(enabled)
        set_ui_pref("ui_auto_sync", "true" if enabled else "false")
        self._notify()

    def get_remember_login(self) -> bool:
        with self._lock:
            return self._remember_login

    def get_saved_email(self) -> str:
        try:
            temp_auth = auth_mod.VaultCloudAuth()
            email, _ = temp_auth._load_credentials_from_disk()
            return email or ""
        except Exception:
            return ""

    # ── Authentication (Non-blocking, never invokes stdin input()) ──

    def check_saved_session_async(self) -> None:
        self._set_state(STATE_CONNECTING, "Checking saved credentials...")
        threading.Thread(target=self._check_saved_session_worker, daemon=True, name="VaultCloudAuthCheck").start()

    def _check_saved_session_worker(self) -> None:
        try:
            auth_obj = auth_mod.VaultCloudAuth()
            if not auth_obj.access_token and not auth_obj.refresh_token:
                self._set_state(STATE_AUTH_REQUIRED, "Sign in to connect your VaultCloud account.")
                return

            user, err_kind, err_msg = self._fetch_user_safe(auth_obj)
            if user:
                self._on_authenticated(auth_obj, user)
            elif err_kind == "offline":
                # Keep saved auth object so background probe can reconnect once online
                with self._lock:
                    self._auth = auth_obj
                self._set_state(STATE_OFFLINE, err_msg)
                self._ensure_background_poller()
            else:
                self._set_state(STATE_AUTH_REQUIRED, err_msg or "Session expired. Please sign in again.")
        except Exception as exc:
            logger.error(f"Startup session check error: {exc}", exc_info=True)
            self._set_state(STATE_AUTH_REQUIRED, "Please sign in to continue.")

    def _fetch_user_safe(self, auth_obj: auth_mod.VaultCloudAuth) -> tuple[dict | None, str, str]:
        """
        Verifies JWT against /auth/me/ without falling back to CLI `input()`.
        Returns (user_dict, error_kind, message) where error_kind is '', 'auth', 'offline', or 'error'.
        """
        base = config.resolve_auth_backend_url(auth_obj)
        me_url = f"{base}/auth/me/"

        def _call_me() -> requests.Response:
            headers = config.build_request_headers(
                {"Authorization": f"Bearer {auth_obj.access_token}"},
                backend_url=base,
            )
            return requests.get(me_url, headers=headers, timeout=config.REQUEST_TIMEOUT)

        try:
            if not auth_obj.access_token:
                if not auth_obj.refresh_token:
                    return None, "auth", "No saved session token."
                if not self._refresh_token_non_interactive(auth_obj):
                    return None, "auth", "Session expired. Please sign in again."

            resp = _call_me()
            if resp.status_code == 401:
                if not self._refresh_token_non_interactive(auth_obj):
                    return None, "auth", "Session expired. Please sign in again."
                resp = _call_me()

            resp.raise_for_status()
            user_data = resp.json()
            auth_obj.current_user = user_data
            return user_data, "", ""
        except (requests.Timeout, requests.ConnectionError) as exc:
            return None, "offline", config.format_connection_error(exc, me_url)
        except requests.HTTPError as exc:
            status_code = exc.response.status_code if exc.response is not None else 0
            if status_code in (401, 403):
                return None, "auth", "Authentication required. Please sign in again."
            return None, "error", f"Backend returned HTTP {status_code}."
        except Exception as exc:
            return None, "error", str(exc)

    def _refresh_token_non_interactive(self, auth_obj: auth_mod.VaultCloudAuth) -> bool:
        if not auth_obj.refresh_token:
            return False
        base = config.resolve_auth_backend_url(auth_obj)
        refresh_url = f"{base}/auth/refresh/"
        headers = config.build_request_headers(backend_url=base)
        try:
            resp = requests.post(
                refresh_url,
                json={"refresh": auth_obj.refresh_token},
                headers=headers,
                timeout=config.REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json()
            auth_obj.access_token = data["access"]
            if "refresh" in data:
                auth_obj.refresh_token = data["refresh"]
            auth_obj.save_tokens()
            auth_obj.current_user = None
            return True
        except Exception:
            return False

    def login(self, email: str, password: str, remember: bool = True) -> tuple[bool, str]:
        """
        Authenticates synchronously (must be called from a background thread).
        Returns (success, error_message).
        """
        self._set_state(STATE_CONNECTING, f"Signing in as {email}...")
        with self._lock:
            self._remember_login = remember
        set_ui_pref("ui_remember_login", "true" if remember else "false")

        base = config.get_backend_url()
        login_url = f"{base}/auth/login/"
        req_headers = config.build_request_headers(backend_url=base)

        try:
            resp = requests.post(
                login_url,
                json={"email": email.strip(), "password": password},
                headers=req_headers,
                timeout=config.REQUEST_TIMEOUT,
            )
            if resp.status_code in (400, 401, 403):
                try:
                    err_body = resp.json()
                    msg = err_body.get("error") or err_body.get("detail") or "Invalid email or password."
                except Exception:
                    msg = "Invalid email or password."
                self._set_state(STATE_AUTH_REQUIRED, msg)
                return False, msg
            resp.raise_for_status()
            tokens = resp.json()

            auth_obj = auth_mod.VaultCloudAuth(backend_url=base)
            auth_obj.access_token = tokens["access"]
            auth_obj.refresh_token = tokens["refresh"]
            if remember:
                auth_obj.save_tokens()
                auth_obj._save_email_config(email.strip())
                auth_obj._save_password_to_keyring(email.strip(), password)
            else:
                # Session-only tokens: clear persisted keyring/tokens on disk
                auth_obj._save_email_config(email.strip())
                auth_obj._delete_password_from_keyring(email.strip())
                if os.path.exists(auth_obj.token_path):
                    try:
                        os.remove(auth_obj.token_path)
                    except OSError:
                        pass

            user, _, err_msg = self._fetch_user_safe(auth_obj)
            if not user:
                self._set_state(STATE_AUTH_REQUIRED, err_msg or "Failed to load user profile.")
                return False, err_msg or "Failed to load user profile."

            ok, iso_msg = self._on_authenticated(auth_obj, user)
            if not ok:
                return False, iso_msg
            return True, ""
        except (requests.Timeout, requests.ConnectionError) as exc:
            msg = config.format_connection_error(exc, login_url)
            self._set_state(STATE_OFFLINE, msg)
            return False, msg
        except Exception as exc:
            msg = f"Login failed: {exc}"
            self._set_state(STATE_ERROR, msg)
            return False, msg

    def _on_authenticated(self, auth_obj: auth_mod.VaultCloudAuth, user: dict) -> tuple[bool, str]:
        """Verifies account isolation and initializes watchers/workers safely."""
        auth_uid = str(user.get("id", ""))
        auth_email = user.get("email", "")

        existing_sync_user = db.get_sync_user()
        if existing_sync_user and existing_sync_user.get("user_id"):
            bound_id = str(existing_sync_user["user_id"])
            bound_email = existing_sync_user.get("email", "unknown")
            if bound_id != auth_uid:
                msg = (
                    f"Account mismatch: local sync database is bound to '{bound_email}'. "
                    "Use a separate sync state or log in with the matching account."
                )
                self._set_state(STATE_ERROR, msg)
                return False, msg

        db.set_sync_user(auth_uid, auth_email)

        with self._lock:
            self._auth = auth_obj
            self._current_user = user
            self._was_offline = False

        self.refresh_storage_usage_sync()

        if self._is_paused:
            self._set_state(STATE_PAUSED, "Synchronization is paused.")
        else:
            self._set_state(STATE_CONNECTED, f"Connected as {auth_email}")

        self._start_workers()
        if not self._is_paused and self._auto_sync:
            self.trigger_sync_now(is_startup=True)
        return True, ""

    def logout(self) -> None:
        self._stop_workers()
        with self._lock:
            auth_obj = self._auth
            self._auth = None
            self._current_user = None
            self._storage_used = None
            self._storage_quota = None
            self._storage_pct = None
            self._was_offline = False

        if auth_obj is not None:
            auth_obj.logout()
        elif os.path.exists(auth_mod.CANONICAL_TOKEN_PATH):
            try:
                os.remove(auth_mod.CANONICAL_TOKEN_PATH)
            except OSError:
                pass

        self._set_state(STATE_AUTH_REQUIRED, "Signed out. Sign in to resume synchronization.")

    def open_forgot_password(self, on_error: Callable[[str], None] | None = None) -> bool:
        return auth_mod.open_forgot_password(on_error=on_error)

    def open_web_drive(self) -> tuple[bool, str]:
        import webbrowser
        try:
            url = config.validate_http_url(config.get_web_url(), "VAULTCLOUD_WEB_URL")
        except ValueError as exc:
            return False, str(exc)

        def _open():
            webbrowser.open(url, new=2)

        threading.Thread(target=_open, daemon=True, name="OpenWebDrive").start()
        return True, ""

    # ── Storage Usage Query ──

    def refresh_storage_usage_sync(self) -> None:
        with self._lock:
            auth_obj = self._auth
        if not auth_obj:
            return
        try:
            resp = drive_client._api_request(auth_obj, "GET", "/storage/usage/")
            data = resp.json()
            with self._lock:
                self._storage_used = data.get("storage_used_bytes")
                self._storage_quota = data.get("storage_quota_bytes")
                self._storage_pct = data.get("usage_percentage")
            self._notify()
        except Exception as exc:
            logger.debug(f"Could not refresh storage usage: {exc}")

    # ── Background Workers & Watchdog Lifecycle (Zero duplicate observers) ──

    def _start_workers(self) -> None:
        with self._lock:
            self._stop_event.clear()

            if self._individual_monitor is None:
                self._individual_monitor = IndividualFileMonitor(
                    self._event_queue,
                    debounce_seconds=1.0,
                    on_start_editing=self._on_start_editing,
                )

            if not self._is_paused:
                self._start_watchers_locked()

            if not self._started_workers:
                self._consumer_thread = threading.Thread(
                    target=self._event_consumer_loop, daemon=True, name="VaultCloudEventConsumer"
                )
                self._consumer_thread.start()
                self._ensure_background_poller()
                self._started_workers = True

    def _ensure_background_poller(self) -> None:
        with self._lock:
            if self._poller_thread is None or not self._poller_thread.is_alive():
                self._poller_thread = threading.Thread(
                    target=self._remote_poller_loop, daemon=True, name="VaultCloudRemotePoller"
                )
                self._poller_thread.start()

    def _start_watchers_locked(self) -> None:
        # Guard strictly against duplicate observers on the same folder
        if self._folder_observer is None or not self._folder_observer.is_alive():
            os.makedirs(self._sync_folder, exist_ok=True)
            self._folder_observer = start_watcher(
                self._sync_folder,
                self._event_queue,
                on_start_editing=self._on_start_editing_folder,
            )

        if self._individual_monitor is not None:
            self._individual_monitor.start()
            uid = str(self._current_user.get("id")) if self._current_user else None
            if uid:
                for rec in db.get_tracked_individual_files(user_id=uid):
                    abs_p = rec.get("abs_path") or rec.get("path")
                    if abs_p and rec.get("is_active", 1) and os.path.exists(abs_p):
                        self._individual_monitor.track_file(abs_p)

    def _stop_watchers_locked(self) -> None:
        if self._folder_observer is not None:
            try:
                self._folder_observer.stop()
                self._folder_observer.join(timeout=2.0)
            except Exception:
                pass
            self._folder_observer = None

        if self._individual_monitor is not None:
            try:
                self._individual_monitor.stop()
            except Exception:
                pass

    def _stop_workers(self) -> None:
        self._stop_event.set()
        with self._lock:
            self._stop_watchers_locked()
            while not self._event_queue.empty():
                try:
                    self._event_queue.get_nowait()
                except queue.Empty:
                    break
            self._started_workers = False

    def shutdown(self) -> None:
        """Gracefully halts watchers and waits briefly for active sync to finish."""
        with self._shutdown_lock:
            if self._is_shutting_down:
                return
            self._is_shutting_down = True

        logger.info("Shutting down VaultCloud Desktop Sync Service...")
        self._stop_event.set()
        with self._lock:
            self._stop_watchers_locked()
        # Wait up to 10s if a sync cycle is actively writing to avoid state corruption
        if self._sync_run_lock.acquire(timeout=10.0):
            self._sync_run_lock.release()
        if self._consumer_thread and self._consumer_thread.is_alive():
            self._consumer_thread.join(timeout=2.0)
        if self._poller_thread and self._poller_thread.is_alive():
            self._poller_thread.join(timeout=1.5)
        if self._manual_sync_thread and self._manual_sync_thread.is_alive():
            self._manual_sync_thread.join(timeout=1.5)
        logger.info("VaultCloud Desktop Sync Service shutdown complete.")

    def _on_start_editing_folder(self, path: str) -> None:
        with self._lock:
            if self._is_paused or not self._auth:
                return
            auth_obj = self._auth
            folder = self._sync_folder
        try:
            sync_engine.acquire_lock_for_path(auth_obj, path, folder, self.device_id)
        except Exception as exc:
            logger.debug(f"Lock pre-acquisition skipped for '{path}': {exc}")

    def _on_start_editing(self, path: str) -> None:
        with self._lock:
            if self._is_paused or not self._auth:
                return
            auth_obj = self._auth
        try:
            rec = db.get_record(path)
            if rec and rec.get("cloud_id"):
                drive_client.acquire_lock(auth_obj, rec["cloud_id"], self.device_id)
        except Exception as exc:
            logger.debug(f"Lock pre-acquisition skipped for '{path}': {exc}")

    def _event_consumer_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                event = self._event_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            with self._lock:
                paused = self._is_paused
                auth_obj = self._auth
                folder = self._sync_folder
                uid = str(self._current_user.get("id")) if self._current_user else None

            if paused or not auth_obj:
                continue

            event_path = event.get("path")
            event_type = event.get("type", "changed")
            dest_path = event.get("dest_path")
            if not event_path:
                continue

            abs_p = os.path.abspath(event_path)
            rec = db.get_record(abs_p)

            with self._sync_run_lock:
                try:
                    if rec and rec.get("sync_mode") == "individual":
                        # Verify account ownership before syncing individual file
                        rec_uid = rec.get("user_id")
                        if rec_uid and uid and str(rec_uid) != str(uid):
                            continue
                        if not drive_client.is_file_stable(abs_p, wait_seconds=0.3, retries=3):
                            continue
                        resp = sync_engine.sync_individual_file(auth_obj, abs_p, self.device_id)
                        status_val = resp.get("status")
                        if status_val == "conflict":
                            self._add_activity(ACT_CONFLICT, "Conflict detected", os.path.basename(abs_p), abs_p)
                        elif status_val not in ("noop", "missing", "unstable", "locked"):
                            with self._lock:
                                self._uploaded_count += 1
                            self._last_sync_time = datetime.now(timezone.utc).isoformat()
                            self._add_activity(ACT_UPDATED, "File updated", os.path.basename(abs_p), abs_p)
                    else:
                        # Synced folder event
                        try:
                            in_folder = os.path.commonpath([abs_p, folder]) == os.path.abspath(folder)
                        except ValueError:
                            in_folder = False
                        if not in_folder:
                            continue
                        before_rec = db.get_record(sync_engine.get_rel_path(abs_p, folder))
                        sync_engine.handle_local_change(
                            auth_obj, abs_p, folder, self.device_id, event_type=event_type, dest_path=dest_path
                        )
                        after_rec = db.get_record(sync_engine.get_rel_path(dest_path or abs_p, folder))
                        fname = os.path.basename(dest_path or abs_p)
                        if event_type == "deleted":
                            self._add_activity(ACT_DELETED, "Local file deleted", fname, abs_p)
                        elif before_rec is None and after_rec is not None:
                            with self._lock:
                                self._uploaded_count += 1
                            self._last_sync_time = datetime.now(timezone.utc).isoformat()
                            self._add_activity(ACT_UPLOADED, "File uploaded", fname, abs_p)
                        elif after_rec and before_rec and after_rec.get("cloud_version") != before_rec.get("cloud_version"):
                            with self._lock:
                                self._uploaded_count += 1
                            self._last_sync_time = datetime.now(timezone.utc).isoformat()
                            self._add_activity(ACT_UPDATED, "File updated", fname, abs_p)
                        self.refresh_storage_usage_sync()
                except (requests.Timeout, requests.ConnectionError) as exc:
                    msg = config.format_connection_error(exc, config.resolve_auth_backend_url(auth_obj))
                    self._set_state(STATE_OFFLINE, msg)
                    self._add_activity(ACT_SYNC_FAIL, "Sync failed (offline)", f"{os.path.basename(abs_p)}: {msg}", abs_p)
                except Exception as exc:
                    self._add_activity(ACT_SYNC_FAIL, "Sync error", f"{os.path.basename(abs_p)}: {exc}", abs_p)
                    logger.error(f"Error processing watcher event for '{event_path}': {exc}", exc_info=True)
            self._notify()

    def _remote_poller_loop(self) -> None:
        while not self._stop_event.wait(30.0):
            with self._lock:
                auth_obj = self._auth
                paused = self._is_paused
                cur_state = self._state

            if not auth_obj:
                continue

            # If offline, check backend reachability first
            if cur_state == STATE_OFFLINE:
                user, err_kind, err_msg = self._fetch_user_safe(auth_obj)
                if user:
                    with self._lock:
                        self._current_user = user
                    self.refresh_storage_usage_sync()
                    if paused:
                        self._set_state(STATE_PAUSED, "Synchronization is paused.")
                    else:
                        self._set_state(STATE_CONNECTED, f"Connected as {user.get('email', '')}")
                        self.trigger_sync_now(is_startup=False)
                elif err_kind == "auth":
                    self._set_state(STATE_AUTH_REQUIRED, err_msg)
                continue

            if not paused:
                self._run_sync_cycle(is_startup=False)

    # ── Public Sync Actions ──

    def trigger_sync_now(self, is_startup: bool = False) -> None:
        with self._lock:
            if self._is_shutting_down or self._stop_event.is_set():
                return
            if not self._auth:
                self._set_state(STATE_AUTH_REQUIRED, "Sign in before synchronizing.")
                return
            if self._is_paused and not is_startup:
                # Manual "Sync Now" while paused temporarily runs a one-off sync or resumes
                self._is_paused = False
                self._start_watchers_locked()
            if self._manual_sync_thread is not None and self._manual_sync_thread.is_alive():
                logger.debug("Manual sync already in progress; skipping duplicate thread.")
                return
            t = threading.Thread(
                target=self._run_sync_cycle, args=(is_startup,), daemon=True, name="VaultCloudManualSync"
            )
            self._manual_sync_thread = t
        t.start()

    def _run_sync_cycle(self, is_startup: bool = False) -> None:
        with self._lock:
            auth_obj = self._auth
            folder = self._sync_folder
            if not auth_obj or self._is_paused:
                return

        if not self._sync_run_lock.acquire(blocking=False):
            return

        try:
            with self._lock:
                self._is_syncing = True
            self._set_state(STATE_SYNCING, "Synchronizing files with VaultCloud...")

            # Verify connectivity before running reconciliation
            user, err_kind, err_msg = self._fetch_user_safe(auth_obj)
            if not user:
                if err_kind == "offline":
                    self._set_state(STATE_OFFLINE, err_msg)
                elif err_kind == "auth":
                    self._set_state(STATE_AUTH_REQUIRED, err_msg)
                else:
                    self._set_state(STATE_ERROR, err_msg)
                return

            sync_engine.verify_account_isolation(auth_obj)
            os.makedirs(folder, exist_ok=True)

            result = reconciler.run_reconciliation_cycle(
                auth=auth_obj,
                watched_dir=folder,
                device_id=self.device_id,
                db_module=db,
                drive_client_module=drive_client,
                watcher_ignore=IgnorePathContext,
                is_startup=is_startup,
            )

            if result.get("error"):
                err_text = str(result["error"])
                if "timeout" in err_text.lower() or "connection" in err_text.lower() or "network" in err_text.lower():
                    self._set_state(STATE_OFFLINE, err_text)
                else:
                    self._set_state(STATE_ERROR, err_text)
                self._add_activity(ACT_SYNC_FAIL, "Synchronization failed", err_text)
                return

            sync_engine.clean_orphaned_records(folder)

            up = int(result.get("uploaded", 0))
            dl = int(result.get("downloaded", 0))
            conf = int(result.get("conflicts", 0))
            deleted_local = int(result.get("deleted_local", 0))
            up_err = int(result.get("upload_errors", 0))
            dl_err = int(result.get("download_errors", 0))

            now_iso = datetime.now(timezone.utc).isoformat()
            with self._lock:
                self._uploaded_count += up
                self._downloaded_count += dl
                self._last_sync_time = now_iso

            if up > 0:
                self._add_activity(ACT_UPLOADED, f"Uploaded {up} file(s)", f"Folder: {folder}")
            if dl > 0:
                self._add_activity(ACT_DOWNLOADED, f"Downloaded {dl} file(s)", f"Folder: {folder}")
            if deleted_local > 0:
                self._add_activity(ACT_DELETED, f"Tombstoned {deleted_local} cloud-deleted file(s)", f"Folder: {folder}")
            if conf > 0:
                self._add_activity(ACT_CONFLICT, f"Detected {conf} conflict(s)", "Review in Conflicts tab.")

            if up_err + dl_err > 0:
                self._add_activity(
                    ACT_SYNC_FAIL,
                    "Synchronization completed with errors",
                    f"{up_err} upload error(s), {dl_err} download error(s).",
                )
                self._set_state(STATE_ERROR, f"{up_err + dl_err} file error(s) during sync.")
            else:
                self._add_activity(
                    ACT_SYNC_DONE,
                    "Synchronization completed",
                    f"Uploaded {up}, downloaded {dl}, conflicts {conf} ({result.get('elapsed_seconds', 0)}s).",
                )
                self._set_state(
                    STATE_PAUSED if self._is_paused else STATE_CONNECTED,
                    f"Connected as {user.get('email', '')}",
                )

            self.refresh_storage_usage_sync()
        except Exception as exc:
            msg = str(exc)
            logger.error(f"Sync cycle exception: {msg}", exc_info=True)
            self._set_state(STATE_ERROR, msg)
            self._add_activity(ACT_SYNC_FAIL, "Synchronization failed", msg)
        finally:
            with self._lock:
                self._is_syncing = False
            self._sync_run_lock.release()
            self._notify()

    def pause_sync(self) -> None:
        with self._lock:
            if self._is_paused or self._is_shutting_down:
                return
            self._is_paused = True
            self._stop_watchers_locked()
            logger.info("Synchronization paused (watchers stopped cleanly).")
        self._add_activity(ACT_PAUSED, "Synchronization paused", "Local watcher and background sync paused.")
        self._set_state(STATE_PAUSED, "Synchronization paused by user.")

    def resume_sync(self) -> None:
        with self._lock:
            if not self._is_paused or self._is_shutting_down or self._stop_event.is_set():
                return
            self._is_paused = False
            if self._auth:
                self._start_watchers_locked()
            logger.info("Synchronization resumed (single watcher instance ensured).")
        self._add_activity(ACT_RESUMED, "Synchronization resumed", "Monitoring resumed; running sync check.")
        if self._auth:
            self._set_state(STATE_CONNECTED, f"Connected as {self._current_user.get('email', '') if self._current_user else ''}")
            self.trigger_sync_now(is_startup=False)
        else:
            self._set_state(STATE_AUTH_REQUIRED, "Sign in to resume synchronization.")

    def toggle_pause(self) -> None:
        with self._lock:
            if self._is_shutting_down:
                return
            if self._is_paused:
                self.resume_sync()
            else:
                self.pause_sync()

    def change_sync_folder(self, new_folder: str) -> tuple[bool, str]:
        abs_new = os.path.abspath(new_folder)
        if not abs_new:
            return False, "Invalid folder path."
        try:
            os.makedirs(abs_new, exist_ok=True)
        except Exception as exc:
            return False, f"Cannot access folder '{abs_new}': {exc}"

        with self._lock:
            if abs_new == self._sync_folder:
                return True, "Sync folder unchanged."
            self._stop_watchers_locked()
            self._sync_folder = abs_new
            while not self._event_queue.empty():
                try:
                    self._event_queue.get_nowait()
                except queue.Empty:
                    break
            set_ui_pref("ui_sync_folder", abs_new)
            if self._auth and not self._is_paused:
                self._start_watchers_locked()

        self._add_activity(ACT_RESUMED, "Sync folder updated", abs_new)
        if self._auth and not self._is_paused:
            self.trigger_sync_now(is_startup=True)
        self._notify()
        return True, f"Sync folder changed to {abs_new}"

    def open_sync_folder(self) -> tuple[bool, str]:
        folder = self.get_sync_folder()
        os.makedirs(folder, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
            return True, ""
        except Exception as exc:
            return False, f"Could not open folder: {exc}"

    def open_local_file(self, path: str) -> tuple[bool, str]:
        if not path or not os.path.exists(path):
            return False, "File no longer exists on disk."
        try:
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
            return True, ""
        except Exception as exc:
            return False, f"Could not open file: {exc}"

    def reveal_in_explorer(self, path: str) -> tuple[bool, str]:
        if not path or not os.path.exists(path):
            return False, "Path does not exist on disk."
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", os.path.abspath(path)])
            else:
                return self.open_sync_folder()
            return True, ""
        except Exception as exc:
            return False, f"Could not open Explorer: {exc}"

    # ── File List & Conflict Queries ──

    def list_local_files(self) -> list[dict[str, Any]]:
        """
        Lists all files inside the active sync folder combined with their real SQLite sync status.
        """
        folder = self.get_sync_folder()
        records = db.all_records()
        rec_by_rel = {db.normalize_path(r["path"]): r for r in records if r.get("path")}

        items: list[dict[str, Any]] = []
        if os.path.exists(folder):
            for dirpath, dirnames, filenames in os.walk(folder):
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                for fname in filenames:
                    if fname.startswith(".") or ".tmp." in fname:
                        continue
                    full_p = os.path.join(dirpath, fname)
                    rel_p = sync_engine.get_rel_path(full_p, folder)
                    norm_rel = db.normalize_path(rel_p)
                    rec = rec_by_rel.get(norm_rel)

                    try:
                        st = os.stat(full_p)
                        size_bytes = st.st_size
                        mtime_str = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
                    except OSError:
                        size_bytes = 0
                        mtime_str = "-"

                    ext = os.path.splitext(fname)[1].lstrip(".").upper() or "File"
                    if rec:
                        status = rec.get("status") or "Synced"
                        if rec.get("is_tombstone"):
                            status = "CloudDeleted"
                        version = rec.get("cloud_version") or 1
                    else:
                        status = "Pending Sync"
                        version = "-"

                    items.append({
                        "name": fname,
                        "rel_path": rel_p,
                        "abs_path": os.path.abspath(full_p),
                        "file_type": ext,
                        "size_bytes": size_bytes,
                        "modified": mtime_str,
                        "status": status,
                        "version": version,
                    })

        items.sort(key=lambda x: x["rel_path"].lower())
        return items

    def _collect_conflicts_locked(self, records: list[dict]) -> list[dict[str, Any]]:
        conflicts: list[dict[str, Any]] = []
        folder = self._sync_folder
        for rec in records:
            if rec.get("status") == "Conflict":
                rel_p = rec.get("path", "")
                abs_p = rec.get("abs_path") or os.path.abspath(os.path.join(folder, rel_p))
                if not os.path.exists(abs_p) and not rec.get("conflict_original_path"):
                    continue
                conflicts.append({
                    "path": rel_p,
                    "abs_path": abs_p,
                    "name": os.path.basename(abs_p or rel_p),
                    "original_path": rec.get("conflict_original_path") or rel_p,
                    "detected_at": rec.get("last_sync_time") or rec.get("updated_at") or "",
                    "cloud_version": rec.get("cloud_version") or 0,
                    "cloud_id": rec.get("cloud_id"),
                    "error_message": rec.get("error_message") or "Concurrent modification conflict",
                })
        return conflicts

    def list_conflicts(self) -> list[dict[str, Any]]:
        with self._lock:
            records = db.all_records()
            return self._collect_conflicts_locked(records)

    def resolve_conflict_keep_both(self, conflict_item: dict[str, Any]) -> tuple[bool, str]:
        """
        Marks a conflict copy as reviewed/resolved locally (never deletes user files).
        Clears Conflict status so the conflict copy stays safely on disk.
        """
        path_key = conflict_item.get("abs_path") if conflict_item.get("abs_path") == conflict_item.get("path") else conflict_item.get("path")
        try:
            db.set_file_status(path_key, "Synced", "")
            self._add_activity(ACT_SYNC_DONE, "Conflict marked resolved (kept both)", conflict_item.get("name", ""), conflict_item.get("abs_path", ""))
            self._notify()
            return True, "Conflict marked resolved. Both local and cloud copies are preserved."
        except Exception as exc:
            return False, f"Failed to mark conflict resolved: {exc}"

    def resolve_conflict_upload_as_new_version(self, conflict_item: dict[str, Any]) -> tuple[bool, str]:
        """
        Explicitly uploads a conflict file to VaultCloud as a new file/version,
        only when triggered directly by the user. Never overwrites silently.
        """
        with self._lock:
            auth_obj = self._auth
            folder = self._sync_folder
        if not auth_obj:
            return False, "Authentication required."

        abs_p = conflict_item.get("abs_path", "")
        if not abs_p or not os.path.exists(abs_p):
            return False, "Local conflict file does not exist on disk."

        try:
            rel_dir = os.path.dirname(sync_engine.get_rel_path(abs_p, folder))
            parent_id = drive_client.get_or_create_drive_folder(auth_obj, rel_dir) if rel_dir and not rel_dir.startswith("..") else "root"
            resp = drive_client.upload_file(auth_obj, abs_p, parent_id=parent_id, device_id=self.device_id)
            new_id = resp.get("id")
            new_ver = resp.get("version_number", 1)
            new_hash = resp.get("content_hash") or drive_client.hash_file(abs_p)
            rel_p = conflict_item.get("path", abs_p)
            db.upsert_record(
                rel_p,
                local_hash=new_hash,
                cloud_id=new_id,
                last_synced_hash=new_hash,
                last_synced_cloud_md5=new_hash,
                cloud_version=new_ver,
                status="Synced",
                error_message="",
                is_tombstone=0,
            )
            with self._lock:
                self._uploaded_count += 1
            self._add_activity(ACT_UPLOADED, "Conflict copy uploaded to cloud", os.path.basename(abs_p), abs_p)
            self._notify()
            return True, f"Uploaded '{os.path.basename(abs_p)}' to VaultCloud (Version {new_ver})."
        except Exception as exc:
            return False, f"Upload failed: {exc}"
