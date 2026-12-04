import React, { useEffect, useState } from 'react';
import { ShieldCheck, LogOut, Clock, CheckCircle2, AlertCircle, Terminal } from 'lucide-react';
import adminApi from '../../services/adminApi';
import { useAdmin } from '../../context/AdminContext';
import { formatDateTime } from '../../utils/dateUtils';

const AdminSettingsPage = () => {
  const { adminUser, adminLogout } = useAdmin();
  const [settingsData, setSettingsData] = useState(null);
  const [loading, setLoading] = useState(true);

  const [timeoutMins, setTimeoutMins] = useState(60);
  const [settingsMsg, setSettingsMsg] = useState('');
  const [settingsErr, setSettingsErr] = useState('');
  const [savingSettings, setSavingSettings] = useState(false);

  useEffect(() => {
    let active = true;
    const loadSettings = async () => {
      try {
        const res = await adminApi.get('/settings/');
        if (active) {
          setSettingsData(res.data);
          setTimeoutMins(res.data?.admin?.session_timeout_minutes || 60);
        }
      } catch (err) {
        if (active) setSettingsErr(err.response?.data?.error || 'Failed to load settings.');
      } finally {
        if (active) setLoading(false);
      }
    };
    loadSettings();
    return () => {
      active = false;
    };
  }, []);

  const handleSaveSettings = async (e) => {
    e.preventDefault();
    setSettingsMsg('');
    setSettingsErr('');
    setSavingSettings(true);
    try {
      const res = await adminApi.patch('/settings/', {
        session_timeout_minutes: Number(timeoutMins),
      });
      setSettingsData(res.data);
      setSettingsMsg('Administrator session timeout updated.');
    } catch (err) {
      setSettingsErr(err.response?.data?.error || 'Could not update settings.');
    } finally {
      setSavingSettings(false);
    }
  };

  const adminInfo = settingsData?.admin || adminUser || {};
  const secInfo = settingsData?.security || {};

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: 18 }}>
      {/* Account & Session Configuration */}
      <div className="admin-card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <ShieldCheck size={20} color="#4f46e5" />
          <h3 style={{ fontSize: '1rem', fontWeight: 800 }}>Master Admin Identity & Session Policy</h3>
        </div>

        {loading ? (
          <p style={{ color: 'var(--text-muted)', fontSize: '0.84rem' }}>Loading configuration...</p>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, fontSize: '0.84rem' }}>
            <div>
              <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Admin Account</div>
              <div style={{ fontWeight: 700 }}>{adminInfo.username}</div>
            </div>
            <div>
              <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Registered Email</div>
              <div style={{ fontWeight: 600 }}>{adminInfo.email}</div>
            </div>
            <div>
              <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Role Scope</div>
              <div><span className="admin-pill admin-pill-indigo">Superuser · Staff</span></div>
            </div>
            <div>
              <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Authentication Mode</div>
              <div>{secInfo.auth_mode || 'Passwordless Email OTP'}</div>
            </div>
            <div>
              <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Last Admin Sign-In</div>
              <div>{formatDateTime(adminInfo.last_login)}</div>
            </div>
            <div>
              <div style={{ color: 'var(--text-dim)', fontSize: '0.74rem' }}>Last Client IP</div>
              <div style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: '0.8rem' }}>{secInfo.last_login_ip || '—'}</div>
            </div>
          </div>
        )}

        <form onSubmit={handleSaveSettings} style={{ display: 'flex', flexDirection: 'column', gap: 12, paddingTop: 12, borderTop: '1px solid var(--border-color)' }}>
          <div>
            <label style={{ display: 'block', fontSize: '0.78rem', fontWeight: 600, marginBottom: 5, color: 'var(--text-muted)' }}>
              <Clock size={12} style={{ verticalAlign: 'middle', marginRight: 4 }} />
              Admin Session Expiration (15 – 480 minutes)
            </label>
            <input
              type="number"
              min={15}
              max={480}
              className="input-field"
              value={timeoutMins}
              onChange={(e) => setTimeoutMins(e.target.value)}
            />
          </div>

          {settingsMsg && (
            <div style={{ color: '#10b981', fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: 6 }}>
              <CheckCircle2 size={15} /> {settingsMsg}
            </div>
          )}
          {settingsErr && (
            <div style={{ color: '#f43f5e', fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: 6 }}>
              <AlertCircle size={15} /> {settingsErr}
            </div>
          )}

          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button type="submit" className="btn btn-primary" disabled={savingSettings} style={{ fontSize: '0.83rem' }}>
              {savingSettings ? 'Saving...' : 'Save Session Timeout'}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => adminLogout(true)}
              style={{ fontSize: '0.83rem', color: '#f43f5e' }}
            >
              <LogOut size={14} /> Revoke All Admin Sessions & Logout
            </button>
          </div>
        </form>
      </div>

      {/* Passwordless Security Architecture & Shell Recovery Info */}
      <div className="admin-card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <Terminal size={20} color="#0ea5e9" />
          <h3 style={{ fontSize: '1rem', fontWeight: 800 }}>Passwordless OTP Controls & Recovery</h3>
        </div>
        <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', lineHeight: 1.55 }}>
          Permanent password authentication is disabled for `/Admin`. Every session requires a fresh single-use 6-digit email OTP dispatched exclusively through the internal mail microservice (`purpose: ADMIN_LOGIN`).
        </p>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: '0.82rem' }}>
          <div style={{ padding: '10px 12px', borderRadius: 10, background: 'var(--bg-input)', border: '1px solid var(--border-color)' }}>
            <strong>OTP Security Rules:</strong> 5-minute validity · 60-second resend cooldown · Max 5 wrong attempts · HMAC-SHA256 hashed · Never logged or returned in API responses.
          </div>
          <div style={{ padding: '10px 12px', borderRadius: 10, background: 'var(--bg-input)', border: '1px solid var(--border-color)' }}>
            <strong>Authorized Email Configuration:</strong> Configured via `ADMIN_EMAIL` environment variable on the backend server (never hardcoded in client code).
          </div>
          <div style={{ padding: '10px 12px', borderRadius: 10, background: 'var(--bg-input)', border: '1px solid var(--border-color)' }}>
            <strong>Emergency Host Recovery:</strong> If email delivery is unavailable, an operator with host shell access runs `python backend/manage.py recover_admin --issue-recovery-otp`. No HTTP recovery endpoint exists.
          </div>
        </div>
      </div>
    </div>
  );
};

export default AdminSettingsPage;
