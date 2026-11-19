import { useState, useEffect } from 'react';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function Auth({ onLoginSuccess }) {
  const [isLogin, setIsLogin] = useState(true);
  const [nome, setNome] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [caricamento, setCaricamento] = useState(false);
  const [showWakeupNotice, setShowWakeupNotice] = useState(false);
  const [errore, setErrore] = useState('');

  // Pre-risveglio silenzioso del backend su Render (cold start free tier)
  useEffect(() => {
    fetch(`${API_URL}/health`).catch(() => {});
  }, []);

  // Avviso visivo se il server impiega piu' di 3 secondi (wake-up)
  useEffect(() => {
    if (!caricamento) return undefined;
    const timer = setTimeout(() => setShowWakeupNotice(true), 3000);
    return () => {
      clearTimeout(timer);
      setShowWakeupNotice(false);
    };
  }, [caricamento]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setErrore('');
    setCaricamento(true);
    
    const endpoint = isLogin ? '/login' : '/registrazione';
    const payload = isLogin 
      ? { email, password } 
      : { nome, email, password };

    try {
      const response = await fetch(`${API_URL}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || 'Si è verificato un errore');
      }

      if (isLogin) {
        localStorage.setItem('token', data.access_token);
        onLoginSuccess(data.access_token);
      } else {
        alert('Registrazione completata con successo! Ora puoi effettuare l\'accesso.');
        setIsLogin(true);
      }
    } catch (err) {
      setErrore(err.message || 'Errore di connessione al server');
    } finally {
      setCaricamento(false);
    }
  };

  return (
    <div style={{
      width: '100%',
      maxWidth: '400px',
      margin: 'auto',
      padding: '32px',
      backgroundColor: '#252528',
      color: '#f0f0f0',
      borderRadius: '12px',
      boxShadow: '0 8px 30px rgba(0, 0, 0, 0.4)',
      fontFamily: 'system-ui, -apple-system, sans-serif'
    }}>
      <div style={{ textAlign: 'center', marginBottom: '24px' }}>
        <h1 style={{ fontSize: '24px', fontWeight: '600', margin: '0 0 8px 0', color: '#60a5fa' }}>
          Terapeuta AI
        </h1>
        <p style={{ fontSize: '14px', color: '#9ca3af', margin: 0 }}>
          {isLogin ? 'Accedi al tuo spazio sicuro di ascolto' : 'Crea un nuovo account protetto'}
        </p>
      </div>

      {errore && (
        <div style={{
          backgroundColor: 'rgba(239, 68, 68, 0.15)',
          border: '1px solid #ef4444',
          color: '#fca5a5',
          padding: '12px',
          borderRadius: '8px',
          marginBottom: '20px',
          fontSize: '13px'
        }}>
          {errore}
        </div>
      )}

      <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        {/* Pulsante rapido Demo per recruiter */}
        {isLogin && (
          <button
            type="button"
            onClick={() => {
              setEmail('demo@terapeuta.it');
              setPassword('Password123!');
            }}
            style={{
              padding: '10px',
              backgroundColor: '#1e3a8a',
              color: '#bfdbfe',
              border: '1px solid #3b82f6',
              borderRadius: '6px',
              fontSize: '12px',
              fontWeight: '600',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px'
            }}
          >
            <span>✨</span> Compila con Account Demo Recruiter
          </button>
        )}
        {!isLogin && (
          <div>
            <label style={{ display: 'block', fontSize: '13px', color: '#d1d5db', marginBottom: '6px' }}>
              Nome o pseudonimo
            </label>
            <input
              type="text"
              placeholder="Come preferisci essere chiamato"
              value={nome}
              onChange={(e) => setNome(e.target.value)}
              required
              style={{
                width: '100%',
                padding: '12px',
                borderRadius: '6px',
                border: '1px solid #3f3f46',
                backgroundColor: '#18181b',
                color: '#fff',
                fontSize: '14px',
                boxSizing: 'border-box'
              }}
            />
          </div>
        )}

        <div>
          <label style={{ display: 'block', fontSize: '13px', color: '#d1d5db', marginBottom: '6px' }}>
            Email
          </label>
          <input
            type="email"
            placeholder="nome@esempio.it"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            style={{
              width: '100%',
              padding: '12px',
              borderRadius: '6px',
              border: '1px solid #3f3f46',
              backgroundColor: '#18181b',
              color: '#fff',
              fontSize: '14px',
              boxSizing: 'border-box'
            }}
          />
        </div>

        <div>
          <label style={{ display: 'block', fontSize: '13px', color: '#d1d5db', marginBottom: '6px' }}>
            Password
          </label>
          <input
            type="password"
            placeholder="••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            style={{
              width: '100%',
              padding: '12px',
              borderRadius: '6px',
              border: '1px solid #3f3f46',
              backgroundColor: '#18181b',
              color: '#fff',
              fontSize: '14px',
              boxSizing: 'border-box'
            }}
          />
        </div>

        <button 
          type="submit" 
          disabled={caricamento}
          style={{
            marginTop: '8px',
            padding: '12px',
            backgroundColor: caricamento ? '#3b82f6aa' : '#2563eb',
            color: '#fff',
            border: 'none',
            borderRadius: '6px',
            fontWeight: '600',
            fontSize: '14px',
            cursor: caricamento ? 'not-allowed' : 'pointer',
            transition: 'background-color 0.2s'
          }}
        >
          {caricamento ? 'Elaborazione in corso...' : (isLogin ? 'Accedi' : 'Registrati')}
        </button>

        {caricamento && showWakeupNotice && (
          <p style={{
            fontSize: '12px',
            color: '#93c5fd',
            textAlign: 'center',
            margin: '4px 0 0 0',
            lineHeight: '1.4'
          }}>
            ⏳ Risveglio del server cloud Render in corso (può richiedere ~30 secondi al primo accesso)...
          </p>
        )}
      </form>

      <button 
        type="button"
        onClick={() => { setIsLogin(!isLogin); setErrore(''); }} 
        style={{
          marginTop: '20px',
          background: 'none',
          border: 'none',
          color: '#60a5fa',
          cursor: 'pointer',
          textAlign: 'center',
          width: '100%',
          fontSize: '13px'
        }}
      >
        {isLogin ? 'Non hai ancora un account? Registrati' : 'Hai già un account? Effettua il login'}
      </button>
    </div>
  );
}
