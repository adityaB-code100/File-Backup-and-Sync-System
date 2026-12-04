import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import adminApi, {
  ADMIN_ACCESS_KEY,
  ADMIN_REFRESH_KEY,
  clearAdminTokens,
} from '../services/adminApi';

const AdminContext = createContext(null);

export const AdminProvider = ({ children }) => {
  const [adminUser, setAdminUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const checkAdminSession = useCallback(async () => {
    const token = localStorage.getItem(ADMIN_ACCESS_KEY);
    if (!token) {
      setAdminUser(null);
      setLoading(false);
      return;
    }
    try {
      const res = await adminApi.get('/auth/me/');
      setAdminUser(res.data);
    } catch {
      clearAdminTokens();
      setAdminUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    checkAdminSession();
    const onExpired = () => {
      clearAdminTokens();
      setAdminUser(null);
    };
    window.addEventListener('vc-admin-auth-expired', onExpired);
    return () => window.removeEventListener('vc-admin-auth-expired', onExpired);
  }, [checkAdminSession]);

  const requestAdminOTP = async (email, isResend = false) => {
    const res = await adminApi.post('/auth/request-otp/', {
      email: email.trim().toLowerCase(),
      is_resend: Boolean(isResend),
    });
    return res.data;
  };

  const verifyAdminOTP = async (email, otp) => {
    const res = await adminApi.post('/auth/verify-otp/', {
      email: email.trim().toLowerCase(),
      otp: String(otp).trim(),
    });
    const { access, refresh, admin } = res.data;
    localStorage.setItem(ADMIN_ACCESS_KEY, access);
    localStorage.setItem(ADMIN_REFRESH_KEY, refresh);
    setAdminUser(admin);
    return admin;
  };

  const adminLogout = async (revokeAll = false) => {
    try {
      const refresh = localStorage.getItem(ADMIN_REFRESH_KEY);
      await adminApi.post('/auth/logout/', {
        ...(refresh ? { refresh } : {}),
        revoke_all_sessions: revokeAll,
      });
    } catch {
      // Clear local admin session even if network call fails
    } finally {
      clearAdminTokens();
      setAdminUser(null);
    }
  };

  const refreshAdmin = async () => {
    const res = await adminApi.get('/auth/me/');
    setAdminUser(res.data);
    return res.data;
  };

  return (
    <AdminContext.Provider
      value={{
        adminUser,
        loading,
        requestAdminOTP,
        verifyAdminOTP,
        adminLogout,
        refreshAdmin,
      }}
    >
      {children}
    </AdminContext.Provider>
  );
};

export const useAdmin = () => {
  const ctx = useContext(AdminContext);
  if (!ctx) throw new Error('useAdmin must be used within AdminProvider');
  return ctx;
};
