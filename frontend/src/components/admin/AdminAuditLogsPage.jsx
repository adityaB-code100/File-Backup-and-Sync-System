import React, { useEffect, useState, useCallback } from 'react';
import { Search, ChevronLeft, ChevronRight, Lock } from 'lucide-react';
import adminApi from '../../services/adminApi';
import { formatDateTime } from '../../utils/dateUtils';

const RESULT_FILTERS = ['ALL', 'SUCCESS', 'FAILURE', 'DENIED'];

const AdminAuditLogsPage = ({ refreshKey }) => {
  const [logs, setLogs] = useState([]);
  const [availableActions, setAvailableActions] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [actionFilter, setActionFilter] = useState('ALL');
  const [resultFilter, setResultFilter] = useState('ALL');
  const [searchInput, setSearchInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const fetchLogs = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await adminApi.get('/audit-logs/', {
        params: {
          q: searchQuery,
          action: actionFilter,
          result: resultFilter,
          page,
          page_size: 20,
        },
      });
      setLogs(res.data.results || []);
      setAvailableActions(res.data.available_actions || []);
      setCount(res.data.count || 0);
      setTotalPages(res.data.total_pages || 1);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to load audit logs.');
    } finally {
      setLoading(false);
    }
  }, [searchQuery, actionFilter, resultFilter, page, refreshKey]);

  useEffect(() => {
    fetchLogs();
  }, [fetchLogs]);

  const handleSearch = (e) => {
    e.preventDefault();
    setPage(1);
    setSearchQuery(searchInput.trim());
  };

  return (
    <div className="admin-card">
      <div className="admin-toolbar" style={{ marginBottom: 14 }}>
        <div>
          <h3 style={{ fontSize: '0.98rem', fontWeight: 700 }}>Immutable Administrator Audit Trail</h3>
          <p style={{ fontSize: '0.78rem', color: 'var(--text-dim)', marginTop: 2, display: 'flex', alignItems: 'center', gap: 6 }}>
            <Lock size={12} /> Read-only security ledger. Secrets, tokens, OTPs, and encryption keys are never logged.
          </p>
        </div>
      </div>

      <div className="admin-toolbar" style={{ marginBottom: 16 }}>
        <form onSubmit={handleSearch} style={{ display: 'flex', gap: 8, flex: '1 1 260px', maxWidth: 400 }}>
          <div style={{ position: 'relative', flex: 1 }}>
            <Search
              size={15}
              style={{
                position: 'absolute',
                left: 12,
                top: '50%',
                transform: 'translateY(-50%)',
                color: 'var(--text-dim)',
              }}
            />
            <input
              type="text"
              className="input-field has-icon-left"
              placeholder="Search actor, target, or details..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary" style={{ padding: '8px 14px', fontSize: '0.82rem' }}>
            Filter
          </button>
        </form>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <select
            className="input-field"
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value);
              setPage(1);
            }}
            style={{ width: 'auto', minWidth: 180, padding: '8px 10px', fontSize: '0.82rem' }}
          >
            <option value="ALL">All Actions</option>
            {availableActions.map((act) => (
              <option key={act} value={act}>
                {act}
              </option>
            ))}
          </select>

          <div style={{ display: 'flex', gap: 5 }}>
            {RESULT_FILTERS.map((rf) => (
              <button
                key={rf}
                type="button"
                className={`btn ${resultFilter === rf ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => {
                  setResultFilter(rf);
                  setPage(1);
                }}
                style={{ padding: '7px 10px', fontSize: '0.76rem' }}
              >
                {rf}
              </button>
            ))}
          </div>
        </div>
      </div>

      {error && (
        <div style={{ color: 'var(--accent-rose)', fontSize: '0.84rem', marginBottom: 12 }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="admin-chart-empty" style={{ height: 140 }}>
          Loading audit records...
        </div>
      ) : logs.length === 0 ? (
        <div className="admin-chart-empty" style={{ height: 140 }}>
          No audit log entries match the selected filters.
        </div>
      ) : (
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Actor</th>
                <th>Action</th>
                <th>Target Account</th>
                <th>Result</th>
                <th>Source IP</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((item) => (
                <tr key={item.id}>
                  <td style={{ whiteSpace: 'nowrap', color: 'var(--text-muted)' }}>
                    {formatDateTime(item.timestamp)}
                  </td>
                  <td style={{ fontWeight: 600 }}>{item.actor}</td>
                  <td>
                    <code style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: '0.76rem' }}>
                      {item.action}
                    </code>
                  </td>
                  <td>{item.target_account || '—'}</td>
                  <td>
                    <span
                      className={`admin-pill ${
                        item.result === 'SUCCESS'
                          ? 'admin-pill-green'
                          : item.result === 'DENIED'
                          ? 'admin-pill-amber'
                          : 'admin-pill-red'
                      }`}
                    >
                      {item.result}
                    </span>
                  </td>
                  <td style={{ color: 'var(--text-dim)', fontFamily: 'JetBrains Mono, monospace', fontSize: '0.76rem' }}>
                    {item.ip_address || '—'}
                  </td>
                  <td style={{ color: 'var(--text-muted)', maxWidth: 340 }}>{item.details || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="admin-pagination">
        <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
          Showing {logs.length} of {count} audit events (Page {page} of {totalPages})
        </span>
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            className="btn btn-secondary"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            style={{ padding: '6px 11px', fontSize: '0.8rem' }}
          >
            <ChevronLeft size={14} /> Previous
          </button>
          <button
            className="btn btn-secondary"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
            style={{ padding: '6px 11px', fontSize: '0.8rem' }}
          >
            Next <ChevronRight size={14} />
          </button>
        </div>
      </div>
    </div>
  );
};

export default AdminAuditLogsPage;
