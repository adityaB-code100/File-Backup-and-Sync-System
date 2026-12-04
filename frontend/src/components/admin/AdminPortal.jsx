import React from 'react';
import { AdminProvider, useAdmin } from '../../context/AdminContext';
import AdminLoginPage from './AdminLoginPage';
import AdminLayout from './AdminLayout';

const AdminRouterView = () => {
  const { adminUser, loading } = useAdmin();

  if (loading) {
    return (
      <div className="admin-auth-shell">
        <div className="admin-auth-card" style={{ textAlign: 'center', padding: 40 }}>
          <p style={{ fontWeight: 700, fontSize: '1.05rem' }}>VaultCloud Master Admin Console</p>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem', marginTop: 6 }}>
            Verifying administrator session...
          </p>
        </div>
      </div>
    );
  }

  if (!adminUser) {
    return <AdminLoginPage />;
  }

  return <AdminLayout />;
};

const AdminPortal = () => (
  <AdminProvider>
    <AdminRouterView />
  </AdminProvider>
);

export default AdminPortal;
