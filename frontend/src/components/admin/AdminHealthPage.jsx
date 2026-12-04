import React, { useEffect, useState, useCallback } from 'react';
import {
  Server,
  Database,
  HardDrive,
  Shield,
  Mail,
  Activity,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  HelpCircle,
} from 'lucide-react';
import adminApi from '../../services/adminApi';
import { formatDateTime } from '../../utils/dateUtils';
import { formatBytes } from './AdminCharts';

const STATUS_STYLE = {
  Online: { pill: 'admin-pill-green', Icon: CheckCircle2, color: '#10b981' },
  Degraded: { pill: 'admin-pill-amber', Icon: AlertTriangle, color: '#f59e0b' },
  Offline: { pill: 'admin-pill-red', Icon: XCircle, color: '#f43f5e' },
  Unknown: { pill: 'admin-pill-slate', Icon: HelpCircle, color: '#94a3b8' },
};

const ICON_MAP = {
  django_backend: Server,
  mongodb_atlas: Database,
  file_storage: HardDrive,
  secondary_backup: Shield,
  otp_service: Mail,
  api_health: Activity,
};

const AdminHealthPage = ({ refreshKey }) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const runProbes = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await adminApi.get('/health/');
      setData(res.data);
    } catch (err) {
      setError(err.response?.data?.error || 'Could not retrieve system health diagnostics.');
    } finally {
      setLoading(false);
    }
  }, [refreshKey]);

  useEffect(() => {
    runProbes();
  }, [runProbes]);

  const overall = data?.overall_status || 'Unknown';
  const overallCfg = STATUS_STYLE[overall] || STATUS_STYLE.Unknown;
  const OverallIcon = overallCfg.Icon;
  const components = data?.components || {};
  const orderedKeys = [
    'api_health',
    'django_backend',
    'mongodb_atlas',
    'file_storage',
    'otp_service',
    'secondary_backup',
  ];

  return (
    <>
      <div className="admin-card">
        <div className="admin-toolbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
            <div
              style={{
                width: 44,
                height: 44,
                borderRadius: 12,
                background: `${overallCfg.color}1e`,
                color: overallCfg.color,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <OverallIcon size={22} />
            </div>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <h3 style={{ fontSize: '1.05rem', fontWeight: 800 }}>Platform Infrastructure Status</h3>
                <span className={`admin-pill ${overallCfg.pill}`}>{overall}</span>
              </div>
              <p style={{ fontSize: '0.8rem', color: 'var(--text-dim)', marginTop: 3 }}>
                Last verified: {formatDateTime(data?.checked_at)} · Internal probes redact infrastructure secrets and credentials
              </p>
            </div>
          </div>

          <button
            className="btn btn-primary"
            onClick={runProbes}
            disabled={loading}
            style={{ padding: '8px 14px', fontSize: '0.84rem' }}
          >
            <RefreshCw size={14} />
            {loading ? 'Running Probes...' : 'Run Health Check'}
          </button>
        </div>

        {error && (
          <div style={{ marginTop: 14, color: 'var(--accent-rose)', fontSize: '0.84rem' }}>
            {error}
          </div>
        )}
      </div>

      {loading && !data ? (
        <div className="admin-card" style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>
          Running live infrastructure health probes...
        </div>
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))',
            gap: 16,
          }}
        >
          {orderedKeys.map((key) => {
            const comp = components[key];
            if (!comp) return null;
            const cfg = STATUS_STYLE[comp.status] || STATUS_STYLE.Unknown;
            const CompIcon = ICON_MAP[key] || Server;

            return (
              <div key={key} className="admin-card" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <span
                      style={{
                        width: 36,
                        height: 36,
                        borderRadius: 10,
                        background: `${cfg.color}1a`,
                        color: cfg.color,
                        display: 'inline-flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                      }}
                    >
                      <CompIcon size={18} />
                    </span>
                    <div>
                      <div style={{ fontWeight: 700, fontSize: '0.94rem' }}>{comp.name}</div>
                      {comp.latency_ms !== undefined && (
                        <div style={{ fontSize: '0.73rem', color: 'var(--text-dim)' }}>
                          Latency: {comp.latency_ms} ms
                        </div>
                      )}
                    </div>
                  </div>
                  <span className={`admin-pill ${cfg.pill}`}>{comp.status}</span>
                </div>

                <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', lineHeight: 1.45 }}>
                  {comp.detail}
                </p>

                {key === 'file_storage' && (
                  <div
                    style={{
                      padding: '10px 12px',
                      borderRadius: 10,
                      background: 'var(--bg-input)',
                      border: '1px solid var(--border-color)',
                      fontSize: '0.78rem',
                      display: 'grid',
                      gridTemplateColumns: '1fr 1fr',
                      gap: 8,
                    }}
                  >
                    <div>
                      <div style={{ color: 'var(--text-dim)' }}>Write Permission</div>
                      <div style={{ fontWeight: 700, color: comp.write_permission ? '#10b981' : '#f43f5e' }}>
                        {comp.write_permission ? 'Verified (RW)' : 'Denied / Read-Only'}
                      </div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--text-dim)' }}>Available Disk Space</div>
                      <div style={{ fontWeight: 700 }}>
                        {formatBytes(comp.free_bytes || 0)} ({comp.free_percentage ?? 0}%)
                      </div>
                    </div>
                  </div>
                )}

                {key === 'secondary_backup' && comp.free_bytes > 0 && (
                  <div style={{ fontSize: '0.77rem', color: 'var(--text-dim)' }}>
                    Free space on backup target: {formatBytes(comp.free_bytes)}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </>
  );
};

export default AdminHealthPage;
