import { useState } from 'react';
import Auth from './components/Auth';
import ChatApp from './components/ChatApp';
import './App.css';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem('token'));

  const handleLogout = async () => {
    const currentToken = token || localStorage.getItem('token');
    try {
      if (currentToken) {
        await fetch(`${API_URL}/logout`, {
          method: 'POST',
          headers: { 'Authorization': `Bearer ${currentToken}` }
        });
      }
    } catch (err) {
      console.error('Errore durante il logout:', err);
    } finally {
      localStorage.removeItem('token');
      setToken(null);
    }
  };

  return (
    <div className="app-shell">
      {!token ? (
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
