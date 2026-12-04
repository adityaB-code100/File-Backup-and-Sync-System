import React, { useEffect, useState, useCallback } from 'react';
import { HardDrive, Layers, Files, ShieldCheck, ChevronLeft, ChevronRight, AlertCircle } from 'lucide-react';
import adminApi from '../../services/adminApi';
import { SeriesBarChart, formatBytes } from './AdminCharts';

const AdminStoragePage = ({ refreshKey }) => {
  const [data, setData] = useState(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadStorage = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await adminApi.get('/storage/', { params: { page, page_size: 12 } });
      setData(res.data);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to load storage analytics.');
    } finally {
      setLoading(false);
    }
  }, [page, refreshKey]);

  useEffect(() => {
    loadStorage();
  }, [loadStorage]);

  if (loading && !data) {
    return <div className="admin-card" style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>Aggregating storage metadata...</div>;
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
  const largest = data?.largest_accounts || [];
  const paged = data?.storage_by_user || {};
  const rows = paged.results || [];
  const maxConsumed = largest.length > 0 ? Math.max(...largest.map((u) => u.storage_used_bytes || 0), 1) : 1;

  return (
    <>
      <div className="admin-kpi-grid">
        <div className="admin-kpi-card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-muted)' }}>Total Consumed</span>
            <HardDrive size={18} color="#4f46e5" />
          </div>
          <div style={{ fontSize: '1.55rem', fontWeight: 800 }}>{formatBytes(summary.total_consumed_bytes || 0)}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>
            {summary.overall_quota_utilization_pct || 0}% of {formatBytes(summary.total_quota_bytes || 0)} quota
          </div>
        </div>

        <div className="admin-kpi-card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-muted)' }}>Stored Files</span>
            <Files size={18} color="#0ea5e9" />
          </div>
          <div style={{ fontSize: '1.55rem', fontWeight: 800 }}>{summary.total_files ?? 0}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>
            {summary.total_folders ?? 0} folders · {summary.trashed_files ?? 0} trashed
          </div>
        </div>

        <div className="admin-kpi-card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-muted)' }}>Logical Version Volume</span>
            <Layers size={18} color="#8b5cf6" />
          </div>
          <div style={{ fontSize: '1.55rem', fontWeight: 800 }}>{formatBytes(summary.logical_version_bytes || 0)}</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>
            Across {summary.total_versions ?? 0} file version records
          </div>
        </div>

        <div className="admin-kpi-card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-muted)' }}>Zero-Knowledge Boundary</span>
            <ShieldCheck size={18} color="#10b981" />
          </div>
          <div style={{ fontSize: '1.1rem', fontWeight: 800, color: '#10b981' }}>Metadata Only</div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>No blob decryption or DEK/KEK exposure</div>
        </div>
      </div>

      <div className="admin-charts-grid">
        <div className="admin-card">
          <h3 style={{ fontSize: '0.96rem', fontWeight: 700, marginBottom: 4 }}>Storage Growth Over Time (14 Days)</h3>
          <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginBottom: 14 }}>
            Daily committed version bytes aggregated from MongoDB metadata
          </p>
          <SeriesBarChart
            data={data?.storage_growth_series || []}
            valueKey="bytes_added"
            color="#8b5cf6"
            formatValue={(v) => formatBytes(v)}
            emptyText="No new file versions recorded in the last 14 days."
          />
        </div>

        <div className="admin-card">
          <h3 style={{ fontSize: '0.96rem', fontWeight: 700, marginBottom: 4 }}>Largest Storage-Consuming Accounts</h3>
          <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginBottom: 14 }}>
            Top accounts ranked by quota consumption
          </p>
          {largest.length === 0 ? (
            <div className="admin-chart-empty" style={{ height: 150 }}>
              No user accounts found.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 11 }}>
              {largest.slice(0, 6).map((u) => {
                const widthPct = Math.max(u.storage_used_bytes > 0 ? 4 : 0, Math.round((u.storage_used_bytes / maxConsumed) * 100));
                return (
                  <div key={u.id}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', marginBottom: 4 }}>
                      <span style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: '62%' }}>
                        {u.email}
                      </span>
                      <span style={{ color: 'var(--text-muted)' }}>
                        {formatBytes(u.storage_used_bytes)} ({u.file_count} files)
                      </span>
                    </div>
                    <div style={{ height: 7, borderRadius: 99, background: 'var(--bg-input)', overflow: 'hidden' }}>
                      <div style={{ height: '100%', width: `${widthPct}%`, background: 'linear-gradient(90deg, #4f46e5, #0ea5e9)', borderRadius: 99 }} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      <div className="admin-card">
        <div style={{ marginBottom: 14 }}>
          <h3 style={{ fontSize: '0.98rem', fontWeight: 700 }}>Storage Consumption per User</h3>
          <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginTop: 2 }}>{data?.accounting_note}</p>
        </div>

        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead>
              <tr>
                <th>Account</th>
                <th>Status</th>
                <th>Active Files</th>
                <th>Consumed</th>
                <th>Quota</th>
                <th>Utilization</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => (
                <tr key={u.id}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{u.email}</div>
                    <div style={{ fontSize: '0.74rem', color: 'var(--text-dim)' }}>{u.full_name || '—'}</div>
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
                  <td style={{ fontWeight: 600 }}>{formatBytes(u.storage_used_bytes)}</td>
                  <td style={{ color: 'var(--text-muted)' }}>{formatBytes(u.storage_quota_bytes)}</td>
                  <td style={{ minWidth: 140 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <div style={{ flex: 1, height: 6, borderRadius: 99, background: 'var(--bg-input)', overflow: 'hidden' }}>
                        <div
                          style={{
                            height: '100%',
                            width: `${Math.min(100, u.usage_percentage || 0)}%`,
                            background: u.usage_percentage > 85 ? '#f43f5e' : '#4f46e5',
                          }}
                        />
                      </div>
                      <span style={{ fontSize: '0.76rem', color: 'var(--text-muted)', minWidth: 38 }}>
                        {u.usage_percentage}%
                      </span>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="admin-pagination">
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
            Page {paged.page || 1} of {paged.total_pages || 1} ({paged.count || 0} accounts)
          </span>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              className="btn btn-secondary"
              disabled={(paged.page || 1) <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              style={{ padding: '6px 11px', fontSize: '0.8rem' }}
            >
              <ChevronLeft size={14} /> Previous
            </button>
            <button
              className="btn btn-secondary"
              disabled={(paged.page || 1) >= (paged.total_pages || 1)}
              onClick={() => setPage((p) => p + 1)}
              style={{ padding: '6px 11px', fontSize: '0.8rem' }}
            >
              Next <ChevronRight size={14} />
            </button>
          </div>
        </div>
      </div>
    </>
  );
};

export default AdminStoragePage;
