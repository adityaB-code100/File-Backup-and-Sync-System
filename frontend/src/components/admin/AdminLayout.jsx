import React, { useState } from 'react';
import {
  LayoutDashboard,
  Users,
  HardDrive,
  RefreshCw,
  HeartPulse,
  ScrollText,
  Settings,
  Shield,
  LogOut,
  Menu,
  X,
  Sun,
  Moon,
  ExternalLink,
} from 'lucide-react';
import { useAdmin } from '../../context/AdminContext';
import { useTheme } from '../../context/ThemeContext';
import AdminOverviewPage from './AdminOverviewPage';
import AdminUsersPage from './AdminUsersPage';
import AdminStoragePage from './AdminStoragePage';
import AdminSyncPage from './AdminSyncPage';
import AdminHealthPage from './AdminHealthPage';
import AdminAuditLogsPage from './AdminAuditLogsPage';
import AdminSettingsPage from './AdminSettingsPage';

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'users', label: 'User Management', icon: Users },
  { id: 'storage', label: 'Storage Analytics', icon: HardDrive },
  { id: 'sync', label: 'Sync Monitoring', icon: RefreshCw },
  { id: 'health', label: 'System Health', icon: HeartPulse },
  { id: 'audit', label: 'Audit Logs', icon: ScrollText },
  { id: 'settings', label: 'Admin Settings', icon: Settings },
];

const AdminLayout = () => {
  const { adminUser, adminLogout } = useAdmin();
  const { theme, toggleTheme } = useTheme();
  const [activeTab, setActiveTab] = useState('overview');
  const [mobileOpen, setMobileOpen] = useState(false);
  const [refreshNonce, setRefreshNonce] = useState(0);

  const currentMeta = NAV_ITEMS.find((item) => item.id === activeTab) || NAV_ITEMS[0];

  const renderPage = () => {
    switch (activeTab) {
      case 'overview':
        return <AdminOverviewPage refreshKey={refreshNonce} onNavigateTab={setActiveTab} />;
      case 'users':
        return <AdminUsersPage refreshKey={refreshNonce} />;
      case 'storage':
        return <AdminStoragePage refreshKey={refreshNonce} />;
      case 'sync':
        return <AdminSyncPage refreshKey={refreshNonce} />;
      case 'health':
        return <AdminHealthPage refreshKey={refreshNonce} />;
      case 'audit':
        return <AdminAuditLogsPage refreshKey={refreshNonce} />;
      case 'settings':
        return <AdminSettingsPage />;
      default:
        return <AdminOverviewPage refreshKey={refreshNonce} onNavigateTab={setActiveTab} />;
    }
  };

  return (
    <div className="admin-shell">
      {mobileOpen && (
        <div
          onClick={() => setMobileOpen(false)}
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(2, 6, 23, 0.55)',
            zIndex: 35,
          }}
        />
      )}

      <aside className={`admin-sidebar ${mobileOpen ? 'open' : ''}`}>
        <div className="admin-sidebar-brand">
          <div className="admin-sidebar-logo">
            <Shield size={20} />
          </div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontWeight: 800, fontSize: '0.98rem', color: '#fff', letterSpacing: '-0.01em' }}>
              VaultCloud Admin
            </div>
            <div style={{ fontSize: '0.68rem', color: '#818cf8', fontWeight: 700, letterSpacing: '0.08em' }}>
              MASTER CONTROL PLANE
            </div>
          </div>
          <button
            className="admin-mobile-toggle btn-ghost btn-icon"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
            style={{ color: '#94a3b8' }}
          >
            <X size={18} />
          </button>
        </div>

        <nav className="admin-nav-list">
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={`admin-nav-btn ${activeTab === id ? 'active' : ''}`}
              onClick={() => {
                setActiveTab(id);
                setMobileOpen(false);
              }}
            >
              <Icon size={17} />
              <span>{label}</span>
            </button>
          ))}
        </nav>

        <div style={{ flex: 1 }} />

        <div
          style={{
            padding: '12px',
            borderRadius: 12,
            background: 'rgba(255, 255, 255, 0.04)',
            border: '1px solid rgba(148, 163, 184, 0.14)',
            marginBottom: 10,
          }}
        >
          <div style={{ fontSize: '0.7rem', textTransform: 'uppercase', letterSpacing: '0.06em', color: '#94a3b8' }}>
            Signed In As
          </div>
          <div style={{ fontWeight: 700, fontSize: '0.88rem', color: '#fff', marginTop: 2 }}>
            {adminUser?.username || 'Admin'}
          </div>
          <div style={{ fontSize: '0.73rem', color: '#10b981', marginTop: 4 }}>
            ● Zero-Knowledge Isolated
          </div>
        </div>

        <a
          href="/"
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 9,
            padding: '9px 12px',
            borderRadius: 9,
            color: '#94a3b8',
            fontSize: '0.82rem',
            textDecoration: 'none',
            marginBottom: 4,
          }}
        >
          <ExternalLink size={15} />
          <span>Open User Web Portal</span>
        </a>

        <button
          onClick={() => adminLogout(false)}
          className="admin-nav-btn"
          style={{ color: '#fda4af' }}
        >
          <LogOut size={16} />
          <span>Sign Out Admin</span>
        </button>
      </aside>

      <div className="admin-main">
        <header className="admin-topbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <button
              className="navbar-icon-btn admin-mobile-toggle"
              onClick={() => setMobileOpen(true)}
              aria-label="Open menu"
            >
              <Menu size={18} />
            </button>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <h2 style={{ fontSize: '1.08rem', fontWeight: 800, letterSpacing: '-0.01em' }}>
                  {currentMeta.label}
                </h2>
                <span className="admin-console-badge">ADMIN CONSOLE</span>
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <button
              className="btn btn-secondary"
              onClick={() => setRefreshNonce((n) => n + 1)}
              style={{ padding: '7px 12px', fontSize: '0.82rem' }}
              title="Refresh data"
            >
              <RefreshCw size={14} />
              <span className="hide-xs">Refresh</span>
            </button>
            <button
              className="navbar-icon-btn"
              onClick={toggleTheme}
              title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            >
              {theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
            </button>
            <button
              className="btn btn-ghost"
              onClick={() => adminLogout(false)}
              style={{ padding: '7px 12px', fontSize: '0.82rem', color: 'var(--accent-rose)' }}
            >
              <LogOut size={15} />
              <span className="hide-xs">Logout</span>
            </button>
          </div>
        </header>

        <main className="admin-content">{renderPage()}</main>
      </div>
    </div>
  );
};

export default AdminLayout;
