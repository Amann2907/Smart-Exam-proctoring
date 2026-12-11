import React, { createContext, useState, useEffect, useContext } from 'react';
import axios from 'axios';

const AppContext = createContext();

export const STAFF_ROLES = ['super_admin', 'college_admin', 'exam_controller', 'faculty'];

export const AppProvider = ({ children }) => {
  const [darkMode, setDarkMode] = useState(true);
  const [user, setUser] = useState(null);
  const [role, setRole] = useState(null); // super_admin | college_admin | exam_controller | faculty | student
  const [token, setToken] = useState(null);
  const [apiOffline, setApiOffline] = useState(false);
  const [toasts, setToasts] = useState([]);

  const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:5001/api').replace(/\/+$/, '');
  const API_V2_URL = API_URL.endsWith('/api') ? `${API_URL}/v2` : `${API_URL}/api/v2`;

  const api = axios.create({ baseURL: API_URL });
  const apiV2 = axios.create({ baseURL: API_V2_URL });

  const attachToken = (config) => {
    const t = localStorage.getItem('proctor_token');
    if (t) {
      config.headers.Authorization = `Bearer ${t}`;
    }
    return config;
  };

  api.interceptors.request.use(attachToken, (err) => Promise.reject(err));
  apiV2.interceptors.request.use(attachToken, (err) => Promise.reject(err));

  const showToast = (message, type = 'info') => {
    const id = Date.now() + Math.random().toString(36).substring(2, 7);
    setToasts((prev) => [...prev, { id, message, type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((toast) => toast.id !== id));
    }, 4000);
  };

  useEffect(() => {
    const root = window.document.documentElement;
    if (darkMode) {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
  }, [darkMode]);

  const persistSession = (data) => {
    const normalizedRole = data.role === 'admin' ? 'college_admin' : data.role;
    setUser(data.user);
    setRole(normalizedRole);
    setToken(data.token);
    localStorage.setItem('proctor_token', data.token);
    localStorage.setItem('proctor_user', JSON.stringify(data.user));
    localStorage.setItem('proctor_role', normalizedRole);
    return normalizedRole;
  };

  useEffect(() => {
    const storedToken = localStorage.getItem('proctor_token');
    const storedUser = localStorage.getItem('proctor_user');
    const storedRole = localStorage.getItem('proctor_role');

    if (storedToken && storedUser && storedRole) {
      try {
        setToken(storedToken);
        setUser(JSON.parse(storedUser));
        setRole(storedRole);
      } catch {
        localStorage.removeItem('proctor_token');
        localStorage.removeItem('proctor_user');
        localStorage.removeItem('proctor_role');
      }
    }

    axios.get(`${API_V2_URL}/health`, { timeout: 4000 })
      .then((res) => {
        if (res.status !== 200) throw new Error();
        setApiOffline(false);
      })
      .catch(() => {
        console.warn('AegisProctor Backend unreachable. Switching to demo fallback mode.');
        setApiOffline(true);
        showToast('Backend unreachable — running in local demo mode', 'warning');
      });
  }, []);

  const login = async (identifier, password, collegeCode = '') => {
    if (apiOffline) {
      const isAdmin = identifier.includes('admin') || identifier.includes('faculty');
      const simulatedRole = identifier.includes('super') ? 'super_admin' : (isAdmin ? 'faculty' : 'student');
      const simulatedUser = {
        id: isAdmin ? 201 : 101,
        name: isAdmin ? 'Dr. Sarah Jenkins (Demo)' : 'Alex Rivera (Demo)',
        email: identifier,
        roll_number: '2026CS8012',
        college_name: collegeCode || 'Default Institution',
        role: simulatedRole,
      };
      persistSession({ token: 'demo-jwt-token', role: simulatedRole, user: simulatedUser });
      showToast(`Welcome back, ${simulatedUser.name}`, 'success');
      return { success: true, role: simulatedRole };
    }

    try {
      const response = await axios.post(`${API_URL}/auth/login`, {
        identifier,
        email: identifier,
        password,
        college_code: collegeCode || undefined,
      });
      const normRole = persistSession(response.data);
      showToast(`Welcome back, ${response.data.user.name}`, 'success');
      return { success: true, role: normRole };
    } catch (err) {
      const errMsg = err.response?.data?.msg || 'Invalid credentials';
      showToast(errMsg, 'error');
      return { success: false, message: errMsg };
    }
  };

  const exchangeSsoTicket = async (ticket) => {
    try {
      const res = await axios.post(`${API_URL}/auth/sso/exchange`, { ticket });
      const normRole = persistSession(res.data);
      showToast(`SSO Login successful: ${res.data.user.name}`, 'success');
      return { success: true, role: normRole };
    } catch (err) {
      const errMsg = err.response?.data?.msg || 'SSO authentication failed';
      showToast(errMsg, 'error');
      return { success: false, message: errMsg };
    }
  };

  const exchangeSebTicket = async (ticket) => {
    try {
      const res = await axios.post(`${API_V2_URL}/seb/exchange-ticket`, { ticket });
      const normRole = persistSession(res.data);
      return { success: true, role: normRole, examId: res.data.exam_id };
    } catch (err) {
      return { success: false, message: err.response?.data?.msg || 'Invalid SEB launch ticket' };
    }
  };

  const register = async (name, email, password, collegeCode = 'DEFAULT', rollNumber = '') => {
    if (apiOffline) {
      showToast('Account simulated successfully', 'success');
      return { success: true };
    }
    try {
      await axios.post(`${API_URL}/auth/register`, {
        name,
        email,
        password,
        role: 'student',
        college_code: collegeCode,
        roll_number: rollNumber || undefined,
      });
      showToast('Student account registered! Please sign in.', 'success');
      return { success: true };
    } catch (err) {
      const errMsg = err.response?.data?.msg || 'Registration failed';
      showToast(errMsg, 'error');
      return { success: false, message: errMsg };
    }
  };

  const verifyFace = async (photoBase64) => {
    if (apiOffline) {
      showToast('Facial biometric profile matched (Demo)', 'success');
      return { success: true, confidence: 98.5 };
    }
    try {
      const res = await apiV2.post('/proctor/verify-face', { photo: photoBase64 });
      showToast(res.data.msg || 'Biometric verification complete', 'success');
      return { success: true, confidence: res.data.confidence };
    } catch (err) {
      const msg = err.response?.data?.msg || 'Biometric scan failed. Ensure good lighting and single centered face.';
      showToast(msg, 'error');
      return { success: false, message: msg };
    }
  };

  const changePassword = async (oldPassword, newPassword) => {
    if (apiOffline) {
      showToast('Password updated (Demo)', 'success');
      return { success: true };
    }
    try {
      await api.post('/auth/change-password', { old_password: oldPassword, new_password: newPassword });
      showToast('Password updated successfully', 'success');
      return { success: true };
    } catch (err) {
      const msg = err.response?.data?.msg || 'Failed to update password';
      showToast(msg, 'error');
      return { success: false, message: msg };
    }
  };

  const logout = () => {
    setUser(null);
    setRole(null);
    setToken(null);
    localStorage.removeItem('proctor_token');
    localStorage.removeItem('proctor_user');
    localStorage.removeItem('proctor_role');
    showToast('Signed out securely', 'info');
  };

  return (
    <AppContext.Provider value={{
      darkMode,
      setDarkMode,
      user,
      setUser,
      role,
      token,
      apiOffline,
      API_URL,
      API_V2_URL,
      api,
      apiV2,
      toasts,
      showToast,
      login,
      exchangeSsoTicket,
      exchangeSebTicket,
      register,
      verifyFace,
      changePassword,
      logout,
    }}>
      {children}
    </AppContext.Provider>
  );
};

export const useApp = () => useContext(AppContext);
