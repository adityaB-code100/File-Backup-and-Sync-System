import React, { useEffect, useState, useCallback } from 'react';
import {
  Search,
  Eye,
  UserX,
  UserCheck,
  ChevronLeft,
  ChevronRight,
  ShieldCheck,
  X,
  AlertTriangle,
} from 'lucide-react';
import adminApi from '../../services/adminApi';
import { formatDateTime } from '../../utils/dateUtils';
import { formatBytes } from './AdminCharts';

const STATUS_FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'active', label: 'Active' },
  { id: 'suspended', label: 'Suspended' },
  { id: 'unverified', label: 'Pending Verification' },
];

const AdminUsersPage = ({ refreshKey }) => {
  const [users, setUsers] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [statusFilter, setStatusFilter] = useState('all');
  const [searchInput, setSearchInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Detail modal
  const [selectedUser, setSelectedUser] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Confirm Suspend/Activate modal
  const [confirmTarget, setConfirmTarget] = useState(null); // { user, action }
  const [reason, setReason] = useState('');
  const [actionBusy, setActionBusy] = useState(false);
  const [bannerMsg, setBannerMsg] = useState('');

  const fetchUsers = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await adminApi.get('/users/', {
        params: {
          q: searchQuery,
          status: statusFilter,
          page,
          page_size: 15,
        },
      });
      setUsers(res.data.results || []);
      setCount(res.data.count || 0);
      setTotalPages(res.data.total_pages || 1);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to load user accounts.');
    } finally {
      setLoading(false);
    }
  }, [searchQuery, statusFilter, page, refreshKey]);

  useEffect(() => {
    fetchUsers();
  }, [fetchUsers]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    setPage(1);
    setSearchQuery(searchInput.trim());
  };

  const openUserDetail = async (userId) => {
    setDetailLoading(true);
    setSelectedUser({ loading: true });
    try {
      const res = await adminApi.get(`/users/${userId}/`);
      setSelectedUser(res.data);
    } catch (err) {
      setSelectedUser({ error: err.response?.data?.error || 'Could not load user details.' });
    } finally {
      setDetailLoading(false);
    }
  };

  const handleConfirmStatusChange = async () => {
    if (!confirmTarget) return;
    setActionBusy(true);
    setBannerMsg('');
    try {
      const res = await adminApi.post(`/users/${confirmTarget.user.id}/status/`, {
        action: confirmTarget.action,
        reason: reason.trim(),
      });
      setBannerMsg(res.data.message || 'Account status updated.');
      setConfirmTarget(null);
      setReason('');
      await fetchUsers();
      if (selectedUser && selectedUser.id === confirmTarget.user.id) {
        openUserDetail(confirmTarget.user.id);
      }
    } catch (err) {
      setError(err.response?.data?.error || 'Could not update user status.');
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <>
      <div className="admin-card">
        <div className="admin-toolbar" style={{ marginBottom: 16 }}>
          <form onSubmit={handleSearchSubmit} style={{ display: 'flex', gap: 8, flexWrap: 'wrap', flex: 1 }}>
            <div style={{ position: 'relative', minWidth: 240, flex: '1 1 280px', maxWidth: 420 }}>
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
                placeholder="Search by email, full name, or User ID..."
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary" style={{ padding: '9px 15px', fontSize: '0.84rem' }}>
              Search
            </button>
            {searchQuery && (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => {
                  setSearchInput('');
                  setSearchQuery('');
                  setPage(1);
                }}
                style={{ fontSize: '0.82rem' }}
              >
                Clear
              </button>
            )}
          </form>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {STATUS_FILTERS.map((f) => (
              <button
                key={f.id}
                type="button"
                className={`btn ${statusFilter === f.id ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => {
                  setStatusFilter(f.id);
                  setPage(1);
                }}
                style={{ padding: '7px 12px', fontSize: '0.78rem' }}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        {bannerMsg && (
          <div
            style={{
              padding: '10px 14px',
              borderRadius: 10,
              background: 'rgba(16, 185, 129, 0.12)',
              border: '1px solid rgba(16, 185, 129, 0.35)',
              color: '#10b981',
              fontSize: '0.84rem',
              marginBottom: 14,
            }}
          >
            {bannerMsg}
          </div>
        )}

        {error && (
          <div
            style={{
              padding: '10px 14px',
              borderRadius: 10,
              background: 'rgba(244, 63, 94, 0.12)',
              border: '1px solid rgba(244, 63, 94, 0.35)',
              color: '#f43f5e',
              fontSize: '0.84rem',
              marginBottom: 14,
            }}
          >
            {error}
          </div>
        )}

        {loading ? (
          <div className="admin-chart-empty" style={{ height: 150 }}>
            Loading user accounts...
          </div>
        ) : users.length === 0 ? (
          <div className="admin-chart-empty" style={{ height: 150 }}>
            No users matched your current filter or search query.
          </div>
        ) : (
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr>
                  <th>User ID</th>
                  <th>Account</th>
                  <th>Status</th>
                  <th>Files</th>
                  <th>Storage Consumed</th>
                  <th>Registered</th>
                  <th>Last Login</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <code style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: '0.75rem', color: 'var(--text-dim)' }}>
                        {u.id.slice(0, 10)}...
                      </code>
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{u.email}</div>
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>{u.full_name || '—'}</div>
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
                    <td>
                      <div>{formatBytes(u.storage_used_bytes)}</div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-dim)' }}>
                        {u.usage_percentage}% of {formatBytes(u.storage_quota_bytes)}
                      </div>
                    </td>
                    <td style={{ whiteSpace: 'nowrap', color: 'var(--text-muted)' }}>{formatDateTime(u.created_at)}</td>
                    <td style={{ whiteSpace: 'nowrap', color: 'var(--text-muted)' }}>{formatDateTime(u.last_login_at)}</td>
                    <td>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button
                          className="btn btn-secondary"
                          onClick={() => openUserDetail(u.id)}
                          style={{ padding: '5px 10px', fontSize: '0.76rem' }}
                          title="View Account Metadata"
                        >
                          <Eye size={13} /> Details
                        </button>
                        {u.is_suspended ? (
                          <button
                            className="btn btn-secondary"
                            onClick={() => {
                              setConfirmTarget({ user: u, action: 'activate' });
                              setReason('');
                            }}
                            style={{ padding: '5px 10px', fontSize: '0.76rem', color: '#10b981' }}
                          >
                            <UserCheck size={13} /> Activate
                          </button>
                        ) : (
                          <button
                            className="btn btn-secondary"
                            onClick={() => {
                              setConfirmTarget({ user: u, action: 'suspend' });
                              setReason('');
                            }}
                            style={{ padding: '5px 10px', fontSize: '0.76rem', color: '#f43f5e' }}
                          >
                            <UserX size={13} /> Suspend
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="admin-pagination">
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
            Showing {users.length} of {count} user accounts (Page {page} of {totalPages})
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

      {/* User Account Detail Modal */}
      {selectedUser && (
        <div className="admin-modal-backdrop" onClick={() => setSelectedUser(null)}>
          <div className="admin-modal" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <h3 style={{ fontSize: '1.08rem', fontWeight: 800 }}>User Account Metadata</h3>
              <button className="btn btn-ghost btn-icon" onClick={() => setSelectedUser(null)}>
                <X size={18} />
              </button>
            </div>

            {detailLoading || selectedUser.loading ? (
              <p style={{ color: 'var(--text-muted)' }}>Loading account summary...</p>
            ) : selectedUser.error ? (
              <p style={{ color: 'var(--accent-rose)' }}>{selectedUser.error}</p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, fontSize: '0.84rem' }}>
                  <div>
                    <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Email</div>
                    <div style={{ fontWeight: 700 }}>{selectedUser.email}</div>
                  </div>
                  <div>
                    <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Status</div>
                    <div style={{ fontWeight: 700 }}>{selectedUser.account_status}</div>
                  </div>
                  <div>
                    <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>User ID</div>
                    <code style={{ fontSize: '0.75rem', fontFamily: 'JetBrains Mono, monospace' }}>{selectedUser.id}</code>
                  </div>
                  <div>
                    <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Full Name</div>
                    <div>{selectedUser.full_name || '—'}</div>
                  </div>
                  <div>
                    <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Registered</div>
                    <div>{formatDateTime(selectedUser.created_at)}</div>
                  </div>
                  <div>
                    <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Last Login</div>
                    <div>{formatDateTime(selectedUser.last_login_at)}</div>
                  </div>
                  <div>
                    <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Active / Trashed Files</div>
                    <div>
                      {selectedUser.file_count} active · {selectedUser.trashed_files_count ?? 0} trashed ({selectedUser.version_count ?? 0} versions)
                    </div>
                  </div>
                  <div>
                    <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Storage Consumed</div>
                    <div>
                      {formatBytes(selectedUser.storage_used_bytes)} / {formatBytes(selectedUser.storage_quota_bytes)}
                    </div>
                  </div>
                </div>

                {selectedUser.is_suspended && selectedUser.suspended_reason && (
                  <div
                    style={{
                      padding: '10px 12px',
                      borderRadius: 10,
                      background: 'rgba(244, 63, 94, 0.1)',
                      border: '1px solid rgba(244, 63, 94, 0.3)',
                      fontSize: '0.8rem',
                      color: '#f43f5e',
                    }}
                  >
                    Suspension reason: {selectedUser.suspended_reason}
                  </div>
                )}

                <div
                  style={{
                    padding: '10px 12px',
                    borderRadius: 10,
                    background: 'rgba(16, 185, 129, 0.09)',
                    border: '1px solid rgba(16, 185, 129, 0.25)',
                    fontSize: '0.77rem',
                    color: '#10b981',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                  }}
                >
                  <ShieldCheck size={16} style={{ flexShrink: 0 }} />
                  <span>{selectedUser.privacy_notice}</span>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Confirmation Dialog for Suspend / Activate */}
      {confirmTarget && (
        <div className="admin-modal-backdrop" onClick={() => !actionBusy && setConfirmTarget(null)}>
          <div className="admin-modal" style={{ maxWidth: 460 }} onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
              <AlertTriangle size={20} color={confirmTarget.action === 'suspend' ? '#f43f5e' : '#10b981'} />
              <h3 style={{ fontSize: '1.04rem', fontWeight: 800 }}>
                Confirm Account {confirmTarget.action === 'suspend' ? 'Suspension' : 'Activation'}
              </h3>
            </div>

            <p style={{ fontSize: '0.86rem', color: 'var(--text-muted)', lineHeight: 1.5, marginBottom: 14 }}>
              {confirmTarget.action === 'suspend'
                ? `Suspending ${confirmTarget.user.email} immediately blocks login and revokes API access via JWT validation. Encrypted files remain preserved.`
                : `Reactivating ${confirmTarget.user.email} restores normal login and synchronization access.`}
            </p>

            <div style={{ marginBottom: 16 }}>
              <label style={{ display: 'block', fontSize: '0.78rem', fontWeight: 600, marginBottom: 6, color: 'var(--text-muted)' }}>
                Audit Reason (recorded in admin audit log)
              </label>
              <input
                type="text"
                className="input-field"
                placeholder={confirmTarget.action === 'suspend' ? 'e.g. Policy review or user request' : 'e.g. Verification complete'}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                disabled={actionBusy}
              />
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setConfirmTarget(null)}
                disabled={actionBusy}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleConfirmStatusChange}
                disabled={actionBusy}
                style={{
                  background: confirmTarget.action === 'suspend' ? '#e11d48' : '#059669',
                  border: 'none',
                }}
              >
                {actionBusy
                  ? 'Applying...'
                  : confirmTarget.action === 'suspend'
                  ? 'Confirm Suspend'
                  : 'Confirm Activate'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};

export default AdminUsersPage;
