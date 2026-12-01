<<<<<<< HEAD
import logo from './logo.svg';
import './App.css';
import HealthStatus from './Health';

function App() {
  return (
    <div>
      <HealthStatus/>
=======
import { useCallback, useEffect, useState } from 'react';
import './App.css';
import HealthStatus from './Health';
import Auth from './Auth';
import HomePage from './HomePage';
import { api, clearSession, loadSession, saveSession } from './api';

const MAX_TIMEOUT = 2 ** 31 - 1;

function App() {
  const [session, setSession] = useState(loadSession);
  const [notice, setNotice] = useState('');

  const expire = useCallback((msg) => {
    clearSession();
    setSession(null);
    setNotice(msg);
  }, []);

  // Any 401 from the API means the token is gone: back to login.
  useEffect(() => {
    const onUnauthorized = () => expire('Your session expired. Please log in again.');
    window.addEventListener('rino:unauthorized', onUnauthorized);
    return () => window.removeEventListener('rino:unauthorized', onUnauthorized);
  }, [expire]);

  // Log out on the client the moment the token's expiry passes.
  useEffect(() => {
    if (!session) return undefined;
    const ms = new Date(session.expires_at) - Date.now();
    const t = setTimeout(
      () => expire('Your session expired. Please log in again.'),
      Math.min(Math.max(ms, 0), MAX_TIMEOUT)
    );
    return () => clearTimeout(t);
  }, [session, expire]);

  const handleLogin = (tokenResponse) => {
    setNotice('');
    setSession(saveSession(tokenResponse));
  };

  const handleLogout = async () => {
    try {
      await api('/auth/logout', { method: 'POST' }); // revoke server-side
    } catch {
      /* already expired or server down: still clear locally */
    }
    clearSession();
    setSession(null);
    setNotice('');
  };

  const handleRefresh = async () => {
    const t = await api('/auth/refresh', { method: 'POST' });
    setSession(saveSession(t));
  };

  return (
    <div className="app">
      <HealthStatus />
      <hr />
      {session ? (
        <HomePage session={session} onLogout={handleLogout} onRefresh={handleRefresh} />
      ) : (
        <Auth onLogin={handleLogin} notice={notice} />
      )}
>>>>>>> eb22de7 (Add token auth, GitHub connect, repo CRUD, readiness checks, homepage UI)
    </div>
  );
}

export default App;
