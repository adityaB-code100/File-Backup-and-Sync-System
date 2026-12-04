import React, { useState, useEffect } from 'react';
import {
  ShieldAlert,
  Mail,
  KeyRound,
  ArrowRight,
  AlertCircle,
  CheckCircle2,
  Sun,
  Moon,
  ChevronLeft,
  Clock,
  RefreshCw,
} from 'lucide-react';
import { useAdmin } from '../../context/AdminContext';
import { useAuth } from '../../context/AuthContext';
import { useTheme } from '../../context/ThemeContext';

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const formatMMSS = (secs) => {
  const safe = Math.max(0, Number(secs) || 0);
  const mins = Math.floor(safe / 60);
  const rem = safe % 60;
  return `${String(mins).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
};

const AdminLoginPage = () => {
  const { requestAdminOTP, verifyAdminOTP } = useAdmin();
  const { user: normalUser } = useAuth();
  const { theme, toggleTheme } = useTheme();

  // 'email' -> Step 1 (request OTP), 'verify' -> Step 2 (verify 6-digit OTP)
  const [step, setStep] = useState('email');
  const [email, setEmail] = useState('');
  const [otp, setOtp] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState('');
  const [errorCode, setErrorCode] = useState('');
  const [infoMessage, setInfoMessage] = useState('');

  const [expirySeconds, setExpirySeconds] = useState(0);
  const [cooldownSeconds, setCooldownSeconds] = useState(0);

  // Live 1-second timers for 5-min OTP validity and 60s resend cooldown
  useEffect(() => {
    if (step !== 'verify') return undefined;
    const timer = setInterval(() => {
      setExpirySeconds((prev) => (prev > 0 ? prev - 1 : 0));
      setCooldownSeconds((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [step]);

  const handleRequestOTP = async (e) => {
    e.preventDefault();
    setError('');
    setErrorCode('');
    setInfoMessage('');

    const normalizedEmail = email.trim().toLowerCase();
    if (!normalizedEmail || !EMAIL_REGEX.test(normalizedEmail)) {
      setError('Enter a valid administrator email address.');
      return;
    }

    setSubmitting(true);
    try {
      const data = await requestAdminOTP(normalizedEmail, false);
      setEmail(normalizedEmail);
      setOtp('');
      setExpirySeconds(Number(data?.expires_in_seconds || 300));
      setCooldownSeconds(Number(data?.cooldown_seconds || 60));
      setInfoMessage(data?.message || 'A 6-digit verification code has been dispatched.');
      setStep('verify');
    } catch (err) {
      const code = err.response?.data?.code || '';
      const msg =
        err.response?.data?.error ||
        'Unable to dispatch verification code. Please check mail delivery configuration.';
      setErrorCode(code);
      setError(msg);
      if (code === 'COOLDOWN_ACTIVE' && err.response?.data?.retry_after) {
        setCooldownSeconds(Number(err.response.data.retry_after));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleResendOTP = async () => {
    if (cooldownSeconds > 0 || resending) return;
    setError('');
    setErrorCode('');
    setInfoMessage('');
    setResending(true);

    try {
      const data = await requestAdminOTP(email, true);
      setOtp('');
      setExpirySeconds(Number(data?.expires_in_seconds || 300));
      setCooldownSeconds(Number(data?.cooldown_seconds || 60));
      setInfoMessage('A fresh 6-digit verification code has been sent. Previous codes are invalidated.');
    } catch (err) {
      const code = err.response?.data?.code || '';
      setErrorCode(code);
      setError(err.response?.data?.error || 'Could not resend verification code.');
      if (code === 'COOLDOWN_ACTIVE' && err.response?.data?.retry_after) {
        setCooldownSeconds(Number(err.response.data.retry_after));
      }
    } finally {
      setResending(false);
    }
  };

  const handleVerifyOTP = async (e) => {
    e.preventDefault();
    setError('');
    setErrorCode('');
    setInfoMessage('');

    if (expirySeconds <= 0) {
      setErrorCode('OTP_EXPIRED');
      setError('Verification code has expired. Request a fresh OTP below.');
      return;
    }

    const sanitized = otp.replace(/\D/g, '').slice(0, 6);
    if (sanitized.length !== 6) {
      setError('Enter the complete 6-digit numeric verification code.');
      return;
    }

    setSubmitting(true);
    try {
      await verifyAdminOTP(email, sanitized);
      // AuthContext updates adminUser -> AdminPortal transitions to AdminLayout
    } catch (err) {
      const code = err.response?.data?.code || '';
      setErrorCode(code);
      setError(err.response?.data?.error || 'Verification failed. Check your code and try again.');
      if (code === 'OTP_EXPIRED') {
        setExpirySeconds(0);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const isExpired = step === 'verify' && expirySeconds <= 0;

  return (
    <div className="admin-auth-shell">
      <button
        onClick={toggleTheme}
        className="navbar-icon-btn"
        style={{ position: 'fixed', top: 20, right: 20 }}
        title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
      >
        {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
      </button>

      <div className="admin-auth-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 22 }}>
          <span className="admin-console-badge">
            <ShieldAlert size={13} />
            Master Admin Console
          </span>
          <a
            href="/"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              fontSize: '0.8rem',
              color: 'var(--text-muted)',
              textDecoration: 'none',
            }}
          >
            <ChevronLeft size={14} />
            User Portal
          </a>
        </div>

        <div style={{ marginBottom: 20 }}>
          <h1 style={{ fontSize: '1.46rem', fontWeight: 800, letterSpacing: '-0.02em', marginBottom: 6 }}>
            {step === 'email' ? 'Passwordless Admin Sign In' : 'Verify Security OTP'}
          </h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem', lineHeight: 1.5 }}>
            {step === 'email'
              ? 'Enter the authorized Master Admin email address to receive a single-use 6-digit verification code.'
              : `Enter the 6-digit single-use verification code dispatched for ${email}.`}
          </p>
        </div>

        {normalUser && (
          <div
            style={{
              padding: '10px 12px',
              borderRadius: 10,
              background: 'rgba(245, 158, 11, 0.12)',
              border: '1px solid rgba(245, 158, 11, 0.3)',
              color: '#f59e0b',
              fontSize: '0.8rem',
              marginBottom: 16,
              lineHeight: 1.45,
            }}
          >
            Standard user session active (<strong>{normalUser.email}</strong>). Regular accounts cannot access `/Admin`. Master Admin OTP authentication is strictly isolated.
          </div>
        )}

        {infoMessage && !error && (
          <div
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              gap: 10,
              padding: '11px 13px',
              borderRadius: 10,
              background: 'rgba(16, 185, 129, 0.12)',
              border: '1px solid rgba(16, 185, 129, 0.32)',
              color: '#10b981',
              fontSize: '0.83rem',
              marginBottom: 16,
              lineHeight: 1.45,
            }}
          >
            <CheckCircle2 size={17} style={{ flexShrink: 0, marginTop: 1 }} />
            <span>{infoMessage}</span>
          </div>
        )}

        {error && (
          <div
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              gap: 10,
              padding: '11px 13px',
              borderRadius: 10,
              background: 'rgba(244, 63, 94, 0.12)',
              border: '1px solid rgba(244, 63, 94, 0.35)',
              color: '#f43f5e',
              fontSize: '0.83rem',
              marginBottom: 16,
              lineHeight: 1.45,
            }}
          >
            <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 1 }} />
            <div>
              <div>{error}</div>
              {errorCode === 'OTP_DELIVERY_FAILED' && (
                <div style={{ fontSize: '0.76rem', opacity: 0.9, marginTop: 4 }}>
                  If email delivery is down on the host, an operator can run `python backend/manage.py recover_admin --issue-recovery-otp` over SSH/console.
                </div>
              )}
            </div>
          </div>
        )}

        {step === 'email' ? (
          <form onSubmit={handleRequestOTP} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div>
              <label
                htmlFor="admin-email-input"
                style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: 6, color: 'var(--text-muted)' }}
              >
                Administrator Email
              </label>
              <div style={{ position: 'relative' }}>
                <Mail
                  size={16}
                  style={{
                    position: 'absolute',
                    left: 13,
                    top: '50%',
                    transform: 'translateY(-50%)',
                    color: 'var(--text-dim)',
                  }}
                />
                <input
                  id="admin-email-input"
                  type="email"
                  autoComplete="email"
                  className="input-field has-icon-left"
                  placeholder="Enter configured administrator email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  disabled={submitting}
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="btn btn-primary"
              style={{
                width: '100%',
                justifyContent: 'center',
                padding: '11px 16px',
                background: 'linear-gradient(135deg, #4f46e5, #0284c7)',
                border: 'none',
              }}
            >
              {submitting ? 'Sending Verification OTP...' : 'Send OTP'}
              {!submitting && <ArrowRight size={16} />}
            </button>
          </form>
        ) : (
          <form onSubmit={handleVerifyOTP} style={{ display: 'flex', flexDirection: 'column', gap: 15 }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '9px 12px',
                borderRadius: 10,
                background: isExpired ? 'rgba(244, 63, 94, 0.10)' : 'rgba(99, 102, 241, 0.10)',
                border: `1px solid ${isExpired ? 'rgba(244, 63, 94, 0.3)' : 'rgba(99, 102, 241, 0.25)'}`,
                fontSize: '0.8rem',
              }}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: isExpired ? '#f43f5e' : 'var(--text-muted)' }}>
                <Clock size={14} />
                {isExpired ? 'OTP Expired — Request a new code' : 'Code expires in'}
              </span>
              <strong style={{ fontFamily: 'JetBrains Mono, monospace', color: isExpired ? '#f43f5e' : '#818cf8' }}>
                {formatMMSS(expirySeconds)}
              </strong>
            </div>

            <div>
              <label
                htmlFor="admin-otp-input"
                style={{ display: 'block', fontSize: '0.8rem', fontWeight: 600, marginBottom: 6, color: 'var(--text-muted)' }}
              >
                6-Digit Verification OTP
              </label>
              <div style={{ position: 'relative' }}>
                <KeyRound
                  size={16}
                  style={{
                    position: 'absolute',
                    left: 13,
                    top: '50%',
                    transform: 'translateY(-50%)',
                    color: 'var(--text-dim)',
                  }}
                />
                <input
                  id="admin-otp-input"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  className="input-field has-icon-left"
                  placeholder="000000"
                  style={{
                    letterSpacing: '0.35em',
                    fontFamily: 'JetBrains Mono, monospace',
                    fontWeight: 700,
                    fontSize: '1.05rem',
                  }}
                  value={otp}
                  onChange={(e) => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))}
                  disabled={submitting}
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting || isExpired}
              className="btn btn-primary"
              style={{
                width: '100%',
                justifyContent: 'center',
                padding: '11px 16px',
                background: 'linear-gradient(135deg, #4f46e5, #0284c7)',
                border: 'none',
                opacity: isExpired ? 0.55 : 1,
              }}
            >
              {submitting ? 'Verifying OTP...' : 'Verify & Open Console'}
              {!submitting && <ArrowRight size={16} />}
            </button>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, paddingTop: 4 }}>
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => {
                  setStep('email');
                  setOtp('');
                  setError('');
                  setErrorCode('');
                  setInfoMessage('');
                }}
                style={{ padding: '6px 10px', fontSize: '0.8rem' }}
              >
                <ChevronLeft size={14} /> Change Email
              </button>

              <button
                type="button"
                className="btn btn-secondary"
                disabled={cooldownSeconds > 0 || resending}
                onClick={handleResendOTP}
                style={{ padding: '7px 12px', fontSize: '0.8rem' }}
              >
                <RefreshCw size={13} />
                {resending
                  ? 'Sending...'
                  : cooldownSeconds > 0
                  ? `Resend OTP (${cooldownSeconds}s)`
                  : 'Resend OTP'}
              </button>
            </div>
          </form>
        )}

        <div
          style={{
            marginTop: 20,
            paddingTop: 16,
            borderTop: '1px solid var(--border-color)',
            fontSize: '0.76rem',
            color: 'var(--text-dim)',
            lineHeight: 1.5,
          }}
        >
          Passwordless zero-trust sign-in: Every Master Admin login requires a fresh single-use 6-digit email OTP (5-minute validity, max 5 attempts, 60s resend cooldown). All attempts are audit logged.
        </div>
      </div>
    </div>
  );
};

export default AdminLoginPage;
