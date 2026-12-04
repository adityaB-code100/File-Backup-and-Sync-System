import React, { useEffect, useState } from 'react';
import {
  Users,
  UserCheck,
  UserX,
  Files,
  HardDrive,
  CheckCircle2,
  AlertTriangle,
  UserPlus,
  Lock,
  ArrowRight,
  AlertCircle,
} from 'lucide-react';
import adminApi from '../../services/adminApi';
import { formatDateTime } from '../../utils/dateUtils';
import { SeriesBarChart, MultiBarChart, formatBytes } from './AdminCharts';

const AdminOverviewPage = ({ refreshKey, onNavigateTab }) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const loadOverview = async () => {
      setLoading(true);
      setError('');
      try {
        const res = await adminApi.get('/overview/');
        if (active) setData(res.data);
      } catch (err) {
        if (active) {
          setError(err.response?.data?.error || 'Failed to load platform overview.');
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    loadOverview();
    return () => {
      active = false;
    };
  }, [refreshKey]);

  if (loading && !data) {
    return (
      <div className="admin-card" style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>
        Loading platform analytics...
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="admin-card" style={{ color: 'var(--accent-rose)', display: 'flex', alignItems: 'center', gap: 10 }}>
        <AlertCircle size={18} />
        <span>{error}</span>
      </div>
    );
  }

  const cards = data?.cards || {};
  const charts = data?.charts || {};
  const recentUsers = data?.recent_registrations || [];
  const syncOutcome = charts?.sync_outcome_summary || {};
  const hasTelemetry = Number(data?.meta?.telemetry_events_total || 0) > 0;

  const kpiCards = [
    {
      label: 'Total Registered Users',
      value: cards.total_users ?? 0,
      sub: `${cards.unverified_users ?? 0} pending verification`,
      icon: Users,
      color: '#4f46e5',
    },
    {
      label: 'Active Users',
      value: cards.active_users ?? 0,
      sub: 'Verified & active accounts',
      icon: UserCheck,
      color: '#10b981',
    },
    {
      label: 'Suspended Users',
      value: cards.suspended_users ?? 0,
      sub: 'Blocked from login & API',
      icon: UserX,
      color: '#f43f5e',
    },
    {
      label: 'Total Files Stored',
      value: cards.total_files ?? 0,
      sub: `${cards.total_versions ?? 0} versions (${cards.trashed_files ?? 0} trashed)`,
      icon: Files,
      color: '#0ea5e9',
    },
    {
      label: 'Total Storage Consumed',
      value: formatBytes(cards.total_storage_consumed_bytes || 0),
      sub: `of ${formatBytes(cards.total_storage_quota_bytes || 0)} allocated`,
      icon: HardDrive,
      color: '#8b5cf6',
    },
    {
      label: 'Successful Sync Operations',
      value: cards.successful_sync_operations ?? 0,
      sub: hasTelemetry ? 'Recorded backend uploads & downloads' : 'No telemetry recorded yet',
      icon: CheckCircle2,
      color: '#10b981',
    },
    {
      label: 'Failed / Conflict Syncs',
      value: cards.failed_sync_operations ?? 0,
      sub: `${cards.conflict_count ?? 0} version conflicts detected`,
      icon: AlertTriangle,
      color: '#f59e0b',
    },
    {
      label: 'Recent Registrations (7d)',
      value: cards.recent_registrations_count ?? 0,
      sub: `${cards.active_locks_count ?? 0} active file lock(s) now`,
      icon: UserPlus,
      color: '#06b6d4',
    },
  ];

  const totalOutcomes =
    (syncOutcome.successful_uploads || 0) +
    (syncOutcome.successful_downloads || 0) +
    (syncOutcome.failed_operations || 0) +
    (syncOutcome.conflicts || 0);

  return (
    <>
      {error && (
        <div className="admin-card" style={{ borderColor: 'rgba(244,63,94,0.4)', color: '#f43f5e' }}>
          {error}
        </div>
      )}

      {/* 8 KPI Cards */}
      <div className="admin-kpi-grid">
        {kpiCards.map((item) => {
          const Icon = item.icon;
          return (
            <div key={item.label} className="admin-kpi-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '0.79rem', fontWeight: 600, color: 'var(--text-muted)' }}>
                  {item.label}
                </span>
                <span
                  style={{
                    width: 32,
                    height: 32,
                    borderRadius: 9,
                    background: `${item.color}20`,
                    color: item.color,
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <Icon size={17} />
                </span>
              </div>
              <div style={{ fontSize: '1.6rem', fontWeight: 800, letterSpacing: '-0.02em' }}>
                {item.value}
              </div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>{item.sub}</div>
            </div>
          );
        })}
      </div>

      {/* Historical Time-Series Charts */}
      <div className="admin-charts-grid">
        <div className="admin-card">
          <div style={{ marginBottom: 14 }}>
            <h3 style={{ fontSize: '0.96rem', fontWeight: 700 }}>User Registrations (Last 14 Days)</h3>
            <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginTop: 2 }}>
              Actual account creations bucketed by UTC date
            </p>
          </div>
          <SeriesBarChart
            data={charts.registrations_over_time || []}
            valueKey="count"
            color="#4f46e5"
            formatValue={(v) => `${v} user${v === 1 ? '' : 's'}`}
            emptyText="No user registrations recorded over the last 14 days."
          />
        </div>

        <div className="admin-card">
          <div style={{ marginBottom: 14 }}>
            <h3 style={{ fontSize: '0.96rem', fontWeight: 700 }}>Storage Growth (Last 14 Days)</h3>
            <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginTop: 2 }}>
              Encrypted version bytes committed per day (metadata aggregation)
            </p>
          </div>
          <SeriesBarChart
            data={charts.storage_growth_over_time || []}
            valueKey="bytes_added"
            color="#0ea5e9"
            formatValue={(v) => formatBytes(v)}
            emptyText="No new file versions uploaded over the last 14 days."
          />
        </div>

        <div className="admin-card">
          <div style={{ marginBottom: 14 }}>
            <h3 style={{ fontSize: '0.96rem', fontWeight: 700 }}>Upload / Download Activity (14 Days)</h3>
            <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginTop: 2 }}>
              Backend API file transfers and failures over time
            </p>
          </div>
          <MultiBarChart
            data={charts.upload_download_activity || []}
            emptyText="No upload/download telemetry events recorded over the last 14 days."
          />
        </div>

        <div className="admin-card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
              <div>
                <h3 style={{ fontSize: '0.96rem', fontWeight: 700 }}>Sync Success vs Failure</h3>
                <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginTop: 2 }}>
                  Cumulative tracked sync & transfer outcomes
                </p>
              </div>
              <button
                className="btn btn-ghost"
                onClick={() => onNavigateTab && onNavigateTab('sync')}
                style={{ fontSize: '0.78rem', padding: '5px 10px' }}
              >
                Monitor <ArrowRight size={13} />
              </button>
            </div>

            {totalOutcomes === 0 ? (
              <div className="admin-chart-empty" style={{ height: 145 }}>
                <span>No backend upload/download events logged yet. Historical FileVersion baseline: {cards.total_versions ?? 0} stored file versions.</span>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 12 }}>
                {[
                  { label: 'Successful Uploads', val: syncOutcome.successful_uploads || 0, color: '#3b82f6' },
                  { label: 'Successful Downloads', val: syncOutcome.successful_downloads || 0, color: '#10b981' },
                  { label: 'Failed Transfers', val: syncOutcome.failed_operations || 0, color: '#f43f5e' },
                  { label: 'Version Conflicts', val: syncOutcome.conflicts || 0, color: '#f59e0b' },
                ].map((row) => {
                  const pct = totalOutcomes > 0 ? Math.round((row.val / totalOutcomes) * 100) : 0;
                  return (
                    <div key={row.label}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', marginBottom: 4 }}>
                        <span style={{ fontWeight: 600 }}>{row.label}</span>
                        <span style={{ color: 'var(--text-muted)' }}>
                          {row.val} ({pct}%)
                        </span>
                      </div>
                      <div style={{ height: 8, borderRadius: 99, background: 'var(--bg-input)', overflow: 'hidden' }}>
                        <div style={{ height: '100%', width: `${pct}%`, background: row.color, borderRadius: 99 }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <div style={{ marginTop: 14, paddingTop: 12, borderTop: '1px solid var(--border-color)', fontSize: '0.75rem', color: 'var(--text-dim)', display: 'flex', alignItems: 'center', gap: 6 }}>
            <Lock size={13} />
            <span>Tenant encryption isolation preserved — admin analytics read metadata only.</span>
          </div>
        </div>
      </div>

      {/* Recent Registrations Table */}
      <div className="admin-card">
        <div className="admin-toolbar" style={{ marginBottom: 14 }}>
          <div>
            <h3 style={{ fontSize: '0.98rem', fontWeight: 700 }}>Recent User Registrations</h3>
            <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginTop: 2 }}>
              Latest accounts created on VaultCloud
            </p>
          </div>
          <button
            className="btn btn-secondary"
            onClick={() => onNavigateTab && onNavigateTab('users')}
            style={{ fontSize: '0.8rem', padding: '7px 12px' }}
          >
            Manage All Users <ArrowRight size={14} />
          </button>
        </div>

        {recentUsers.length === 0 ? (
          <div className="admin-chart-empty" style={{ height: 90 }}>
            No registered user accounts found.
          </div>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Email / Name</th>
                  <th>Status</th>
                  <th>Files</th>
                  <th>Storage Consumed</th>
                  <th>Registered</th>
                </tr>
              </thead>
              <tbody>
                {recentUsers.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{u.email}</div>
                      <div style={{ fontSize: '0.76rem', color: 'var(--text-dim)' }}>{u.full_name || '—'}</div>
                    </td>
                    <td>
                      <span
                        className={`admin-pill ${
                          u.account_status === 'Active'
                            ? 'admin-pill-green'
                            : u.account_status === 'Suspended'
                            ? 'admin-pill-red'
                            : 'admin-pill-amber'
                        }`}
                      >
                        {u.account_status}
                      </span>
                    </td>
                    <td>{u.file_count}</td>
                    <td>{formatBytes(u.storage_used_bytes)}</td>
                    <td style={{ color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>{formatDateTime(u.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
};

export default AdminOverviewPage;
