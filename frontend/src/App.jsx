import { useState, useEffect } from 'react';
import Auth from './components/Auth';
import ChatApp from './components/ChatApp';
import './App.css';

export default function App() {
  const [token, setToken] = useState(null);

  useEffect(() => {
    const savedToken = localStorage.getItem('token');
    if (savedToken) {
      setToken(savedToken);
    }
  }, []);

  const handleLogout = () => {
    localStorage.removeItem('token');
    setToken(null);
  };

  return (
    <div style={{
      height: '100vh',
      width: '100vw',
      display: 'flex',
      flexDirection: 'column',
      backgroundColor: '#121214',
      overflow: 'hidden'
    }}>
      {!token ? (
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '20px' }}>
          <Auth onLoginSuccess={(t) => setToken(t)} />
        </div>
      ) : (
        <div style={{
          width: '100%',
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center'
        }}>
          {/* Header superiore */}
          <header style={{
            width: '100%',
            height: '56px',
            padding: '0 24px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            backgroundColor: '#18181b',
            borderBottom: '1px solid #27272a',
            boxSizing: 'border-box'
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <span style={{ fontSize: '18px' }}>🌿</span>
              <span style={{ fontSize: '16px', fontWeight: '600', color: '#f4f4f5' }}>
                Terapeuta AI
              </span>
              <span style={{
                fontSize: '11px',
                padding: '2px 8px',
                borderRadius: '12px',
                backgroundColor: 'rgba(37, 99, 235, 0.2)',
                color: '#60a5fa',
                fontWeight: '500'
              }}>
                Spazio Riservato
              </span>
            </div>

            <button 
              onClick={handleLogout} 
              style={{
                padding: '7px 14px',
                backgroundColor: '#27272a',
                color: '#f87171',
                border: '1px solid #3f3f46',
                borderRadius: '6px',
                cursor: 'pointer',
                fontSize: '13px',
                fontWeight: '500',
                transition: 'all 0.15s'
              }}
            >
              Disconnetti
            </button>
          </header>

          {/* Area centrale dell'applicazione */}
          <main className="app-main" style={{
            flex: 1,
            width: '100%',
            display: 'flex',
            justifyContent: 'center',
            padding: '16px',
            overflow: 'hidden',
            boxSizing: 'border-box'
          }}>
            <ChatApp token={token} onLogout={handleLogout} />
          </main>
        </div>
      )}
    </div>
  );
}
