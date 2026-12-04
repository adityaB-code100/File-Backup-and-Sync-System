import React, { useEffect, useState, useCallback } from 'react';
import {
  UploadCloud,
  DownloadCloud,
  AlertTriangle,
  Lock,
  Clock,
  Info,
  ChevronLeft,
  ChevronRight,
  AlertCircle,
} from 'lucide-react';
import adminApi from '../../services/adminApi';
import { formatDateTime } from '../../utils/dateUtils';
import { MultiBarChart, formatBytes } from './AdminCharts';

const AdminSyncPage = ({ refreshKey }) => {
  const [data, setData] = useState(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadSync = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await adminApi.get('/sync/', { params: { page, page_size: 15 } });
      setData(res.data);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to load synchronization monitoring metrics.');
    } finally {
      setLoading(false);
    }
  }, [page, refreshKey]);

  useEffect(() => {
    loadSync();
  }, [loadSync]);

  if (loading && !data) {
    return <div className="admin-card" style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>Loading synchronization metrics...</div>;
  }

  if (error && !data) {
    return (
      <div className="admin-card" style={{ color: 'var(--accent-rose)', display: 'flex', alignItems: 'center', gap: 10 }}>
        <AlertCircle size={18} />
        <span>{error}</span>
      </div>
    );
  }

  const summary = data?.summary || {};
  const activeOps = data?.active_operations || {};
  const activeLocks = activeOps.active_locks || [];
  const recentErrors = data?.recent_errors || [];
  const eventsPage = data?.recent_events || {};
  const eventRows = eventsPage.results || [];

  return (
    <>
      <div
        className="admin-card"
        style={{
          display: 'flex',
          alignItems: 'flex-start',
          gap: 12,
          borderColor: 'rgba(99, 102, 241, 0.28)',
          background: 'rgba(99, 102, 241, 0.06)',
        }}
      >
        <Info size={18} color="#818cf8" style={{ flexShrink: 0, marginTop: 2 }} />
        <div style={{ fontSize: '0.83rem', color: 'var(--text-muted)', lineHeight: 1.5 }}>
          <strong style={{ color: 'var(--text-main)' }}>Historical vs Active Scope:</strong>{' '}
          {activeOps.note}
        </div>
      </div>

      <div className="admin-kpi-grid">
        <div className="admin-kpi-card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '0.79rem', fontWeight: 600, color: 'var(--text-muted)' }}>Successful Uploads</span>
            <UploadCloud size={18} color="#3b82f6" />
          </div>
          <div style={{ fontSize: '1.55rem', fontWeight: 800 }}>{summary.successful_uploads ?? 0}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>{summary.failed_uploads ?? 0} failed uploads</div>
        </div>

        <div className="admin-kpi-card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '0.79rem', fontWeight: 600, color: 'var(--text-muted)' }}>Successful Downloads</span>
            <DownloadCloud size={18} color="#10b981" />
          </div>
          <div style={{ fontSize: '1.55rem', fontWeight: 800 }}>{summary.successful_downloads ?? 0}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>{summary.failed_downloads ?? 0} failed downloads</div>
        </div>

        <div className="admin-kpi-card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '0.79rem', fontWeight: 600, color: 'var(--text-muted)' }}>Version Conflicts</span>
            <AlertTriangle size={18} color="#f59e0b" />
          </div>
          <div style={{ fontSize: '1.55rem', fontWeight: 800 }}>{summary.conflict_count ?? 0}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>409 conflict checks logged</div>
        </div>

        <div className="admin-kpi-card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '0.79rem', fontWeight: 600, color: 'var(--text-muted)' }}>Active File Locks Now</span>
            <Lock size={18} color="#8b5cf6" />
          </div>
          <div style={{ fontSize: '1.55rem', fontWeight: 800 }}>{summary.active_locks_count ?? 0}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)', display: 'flex', alignItems: 'center', gap: 5 }}>
            <Clock size={12} /> Last sync: {formatDateTime(summary.last_sync_timestamp)}
          </div>
        </div>
      </div>

      <div className="admin-charts-grid">
        <div className="admin-card">
          <h3 style={{ fontSize: '0.96rem', fontWeight: 700, marginBottom: 4 }}>Historical Sync Telemetry (14 Days)</h3>
          <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginBottom: 14 }}>
            Uploads, downloads, and failures/conflicts recorded by backend endpoints
          </p>
          <MultiBarChart
            data={data?.activity_series || []}
            series={[
              { key: 'uploads', label: 'Uploads', color: '#3b82f6' },
              { key: 'downloads', label: 'Downloads', color: '#10b981' },
              { key: 'errors', label: 'Errors/Conflicts', color: '#f43f5e' },
            ]}
            emptyText="No backend sync events recorded over the last 14 days."
          />
        </div>

        <div className="admin-card">
          <h3 style={{ fontSize: '0.96rem', fontWeight: 700, marginBottom: 4 }}>Currently Active Sync Locks</h3>
          <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginBottom: 14 }}>
            Live non-expired upload/modification locks currently held
          </p>
          {activeLocks.length === 0 ? (
            <div className="admin-chart-empty" style={{ height: 150 }}>
              No active server file locks right now.
            </div>
          ) : (
            <div className="admin-table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>File ID</th>
                    <th>Device ID</th>
                    <th>Expires</th>
                  </tr>
                </thead>
                <tbody>
                  {activeLocks.map((lk) => (
                    <tr key={lk.file_id}>
                      <td><code style={{ fontSize: '0.76rem' }}>{lk.file_id.slice(0, 10)}...</code></td>
                      <td>{lk.device_id}</td>
                      <td>{formatDateTime(lk.expires_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Recent Sync Errors */}
      <div className="admin-card">
        <h3 style={{ fontSize: '0.98rem', fontWeight: 700, marginBottom: 4 }}>Recent Synchronization Errors & Conflicts</h3>
        <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginBottom: 14 }}>
          Sanitized failure & conflict records (private file contents omitted)
        </p>

        {recentErrors.length === 0 ? (
          <div className="admin-chart-empty" style={{ height: 90 }}>
            No synchronization errors or conflicts recorded.
          </div>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Account</th>
                  <th>Operation</th>
                  <th>Code</th>
                  <th>Message</th>
                </tr>
              </thead>
              <tbody>
                {recentErrors.map((ev) => (
                  <tr key={ev.id}>
                    <td style={{ whiteSpace: 'nowrap' }}>{formatDateTime(ev.timestamp)}</td>
                    <td>{ev.user_email || ev.user_id}</td>
                    <td>
                      <span className={`admin-pill ${ev.status === 'conflict' ? 'admin-pill-amber' : 'admin-pill-red'}`}>
                        {ev.operation} · {ev.status}
                      </span>
                    </td>
                    <td><code>{ev.error_code || '—'}</code></td>
                    <td style={{ color: 'var(--text-muted)' }}>{ev.error_message || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Historical Event Feed */}
      <div className="admin-card">
        <h3 style={{ fontSize: '0.98rem', fontWeight: 700, marginBottom: 12 }}>Historical Telemetry Log</h3>
        {eventRows.length === 0 ? (
          <div className="admin-chart-empty" style={{ height: 90 }}>
            No transfer telemetry events logged yet.
          </div>
        ) : (
          <>
            <div className="admin-table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Account</th>
                    <th>Operation</th>
                    <th>Status</th>
                    <th>Size</th>
                    <th>Device</th>
                  </tr>
                </thead>
                <tbody>
                  {eventRows.map((ev) => (
                    <tr key={ev.id}>
                      <td style={{ whiteSpace: 'nowrap' }}>{formatDateTime(ev.timestamp)}</td>
                      <td>{ev.user_email || ev.user_id}</td>
                      <td style={{ textTransform: 'capitalize', fontWeight: 600 }}>{ev.operation}</td>
                      <td>
                        <span
                          className={`admin-pill ${
                            ev.status === 'success'
                              ? 'admin-pill-green'
                              : ev.status === 'conflict'
                              ? 'admin-pill-amber'
                              : 'admin-pill-red'
                          }`}
                        >
                          {ev.status}
                        </span>
                      </td>
                      <td>{ev.size_bytes ? formatBytes(ev.size_bytes) : '—'}</td>
                      <td style={{ color: 'var(--text-dim)' }}>{ev.device_id || 'web'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="admin-pagination">
              <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                Page {eventsPage.page || 1} of {eventsPage.total_pages || 1} ({eventsPage.count || 0} events)
              </span>
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  className="btn btn-secondary"
                  disabled={(eventsPage.page || 1) <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  style={{ padding: '6px 11px', fontSize: '0.8rem' }}
                >
                  <ChevronLeft size={14} /> Previous
                </button>
                <button
                  className="btn btn-secondary"
                  disabled={(eventsPage.page || 1) >= (eventsPage.total_pages || 1)}
                  onClick={() => setPage((p) => p + 1)}
                  style={{ padding: '6px 11px', fontSize: '0.8rem' }}
                >
                  Next <ChevronRight size={14} />
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </>
  );
};

export default AdminSyncPage;
