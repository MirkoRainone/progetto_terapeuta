import { useState, useEffect, useCallback } from 'react';
import Auth from './components/Auth';
import ChatApp from './components/ChatApp';
import './App.css';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function App() {
  const [token, setToken] = useState(() => {
    localStorage.removeItem('token');
    return sessionStorage.getItem('token');
  });
  const [checkingAuth, setCheckingAuth] = useState(() => Boolean(sessionStorage.getItem('token')));

  const handleLogout = useCallback(() => {
    const currentToken = sessionStorage.getItem('token') || token;
    sessionStorage.removeItem('token');
    localStorage.removeItem('token');
    setToken(null);
    setCheckingAuth(false);

    if (currentToken) {
      fetch(`${API_URL}/logout`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${currentToken}` },
        keepalive: true
      }).catch(() => {});
    }
  }, [token]);

  // Heartbeat keep-alive ogni 4 minuti finche' l'app e' aperta nel browser
  useEffect(() => {
    const pingBackend = () => {
      fetch(`${API_URL}/health?t=${Date.now()}`).catch(() => {});
    };
    pingBackend();
    const intervalId = setInterval(pingBackend, 240000);
    return () => clearInterval(intervalId);
  }, []);

  useEffect(() => {
    if (!checkingAuth) return undefined;
    const savedToken = sessionStorage.getItem('token');
    if (!savedToken) {
      setCheckingAuth(false);
      return undefined;
    }

    let cancelled = false;
    fetch(`${API_URL}/utenti/me`, {
      headers: { 'Authorization': `Bearer ${savedToken}` }
    })
      .then((res) => {
        if (!cancelled && res.status === 401) {
          sessionStorage.removeItem('token');
          setToken(null);
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setCheckingAuth(false);
      });

    return () => {
      cancelled = true;
    };
  }, [checkingAuth]);

  return (
    <div className="app-shell">
      {checkingAuth ? (
        <div className="auth-wrapper">
          <div style={{
            padding: '24px 28px',
            backgroundColor: '#ffffff',
            borderRadius: '18px',
            border: '1px solid #dce8e0',
            color: '#2e6f5e',
            fontWeight: '600',
            fontSize: '14.5px',
            boxShadow: '0 10px 30px rgba(30, 58, 47, 0.08)'
          }}>
            🌿 Verifica sessione in corso...
          </div>
        </div>
      ) : !token ? (
        <div className="auth-wrapper">
          <Auth onLoginSuccess={(t) => setToken(t)} />
        </div>
      ) : (
        <div style={{
          width: '100%',
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          minHeight: 0
        }}>
          {/* Header superiore */}
          <header className="app-header">
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <span style={{
                width: '34px',
                height: '34px',
                borderRadius: '50%',
                backgroundColor: '#e3f0eb',
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontSize: '17px'
              }}>
                🌿
              </span>
              <span style={{ fontSize: '16px', fontWeight: '700', color: '#1e2d28', letterSpacing: '-0.01em' }}>
                Terapeuta AI
              </span>
              <span
                className="header-badge"
                style={{
                  fontSize: '11px',
                  padding: '3px 10px',
                  borderRadius: '999px',
                  backgroundColor: '#e3f0eb',
                  color: '#2e6f5e',
                  fontWeight: '600',
                  border: '1px solid #cce2d8'
                }}
              >
                Spazio Riservato
              </span>
            </div>

            <button
              onClick={handleLogout}
              style={{
                padding: '7px 14px',
                minHeight: '36px',
                backgroundColor: '#f6faf7',
                color: '#8c3b3b',
                border: '1px solid #dce8e0',
                borderRadius: '999px',
                cursor: 'pointer',
                fontSize: '13px',
                fontWeight: '600',
                transition: 'all 0.15s'
              }}
            >
              Esci
            </button>
          </header>

          {/* Area centrale dell'applicazione */}
          <main className="app-main">
            <ChatApp token={token} onLogout={handleLogout} />
          </main>
        </div>
      )}
    </div>
  );
}
