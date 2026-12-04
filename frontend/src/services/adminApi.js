import axios from 'axios';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api').replace(/\/+$/, '');

const isNgrokTarget =
  /ngrok/i.test(API_BASE) ||
  import.meta.env.VITE_NGROK_SKIP_BROWSER_WARNING === 'true';

export const ADMIN_ACCESS_KEY = 'vc_admin_access_token';
export const ADMIN_REFRESH_KEY = 'vc_admin_refresh_token';

const defaultHeaders = {
  'Content-Type': 'application/json',
  ...(isNgrokTarget ? { 'ngrok-skip-browser-warning': 'true' } : {}),
};

const adminApi = axios.create({
  baseURL: `${API_BASE}/admin`,
  headers: defaultHeaders,
});

export const clearAdminTokens = () => {
  localStorage.removeItem(ADMIN_ACCESS_KEY);
  localStorage.removeItem(ADMIN_REFRESH_KEY);
};

adminApi.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem(ADMIN_ACCESS_KEY);
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

let isRefreshing = false;
let failedQueue = [];

const processQueue = (error, token = null) => {
  failedQueue.forEach((prom) => {
    if (error) prom.reject(error);
    else prom.resolve(token);
  });
  failedQueue = [];
};

adminApi.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    const reqUrl = originalRequest?.url || '';

    if (
      error.response &&
      error.response.status === 401 &&
      !originalRequest._retry &&
      !reqUrl.includes('/auth/request-otp') &&
      !reqUrl.includes('/auth/verify-otp') &&
      !reqUrl.includes('/auth/refresh')
    ) {
      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        })
          .then((token) => {
            originalRequest.headers.Authorization = `Bearer ${token}`;
            return adminApi(originalRequest);
          })
          .catch((err) => Promise.reject(err));
      }

      const refreshToken = localStorage.getItem(ADMIN_REFRESH_KEY);
      if (!refreshToken) {
        clearAdminTokens();
        window.dispatchEvent(new CustomEvent('vc-admin-auth-expired'));
        return Promise.reject(error);
      }

      originalRequest._retry = true;
      isRefreshing = true;

      try {
        const refreshHeaders = isNgrokTarget ? { 'ngrok-skip-browser-warning': 'true' } : {};
        const res = await axios.post(
          `${API_BASE}/admin/auth/refresh/`,
          { refresh: refreshToken },
          { headers: refreshHeaders }
        );
        const { access, refresh } = res.data;
        localStorage.setItem(ADMIN_ACCESS_KEY, access);
        if (refresh) localStorage.setItem(ADMIN_REFRESH_KEY, refresh);

        adminApi.defaults.headers.common.Authorization = `Bearer ${access}`;
        originalRequest.headers.Authorization = `Bearer ${access}`;

        processQueue(null, access);
        isRefreshing = false;
        return adminApi(originalRequest);
      } catch (refreshErr) {
        processQueue(refreshErr, null);
        isRefreshing = false;
        clearAdminTokens();
        window.dispatchEvent(new CustomEvent('vc-admin-auth-expired'));
        return Promise.reject(refreshErr);
      }
    }

    return Promise.reject(error);
  }
);

export default adminApi;
