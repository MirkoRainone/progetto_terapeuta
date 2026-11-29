import { useState, useEffect } from 'react';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

function estraiMessaggioErrore(data) {
  if (!data) return 'Si è verificato un errore';
  const detail = data.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const messaggi = detail.map((errItem) => {
      if (typeof errItem === 'string') return errItem;
      const campo = errItem?.loc?.[errItem.loc.length - 1];
      if (campo === 'email') return "Inserisci un indirizzo email valido (es. nome@dominio.it).";
      if (campo === 'password') return 'Inserisci una password valida.';
      if (campo === 'nome') return 'Inserisci un nome o pseudonimo valido.';
      return errItem?.msg || 'Dati non validi';
    });
    return messaggi.join(' ');
  }
  if (detail && typeof detail === 'object') {
    return detail.message || detail.msg || JSON.stringify(detail);
  }
  return 'Si è verificato un errore';
}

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

  // Avviso visivo se il server impiega piu' di 6.5 secondi (vero cold start)
  useEffect(() => {
    if (!caricamento) return undefined;
    const timer = setTimeout(() => setShowWakeupNotice(true), 6500);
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

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 45000);

    try {
      const response = await fetch(`${API_URL}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: controller.signal
      });

      const data = await response.json().catch(() => ({}));

      if (!response.ok) {
        throw new Error(estraiMessaggioErrore(data));
      }

      if (isLogin) {
        localStorage.removeItem('token');
        sessionStorage.setItem('token', data.access_token);
        onLoginSuccess(data.access_token);
      } else {
        // Accesso automatico subito dopo la registrazione
        const loginResponse = await fetch(`${API_URL}/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, password }),
          signal: controller.signal
        });
        const loginData = await loginResponse.json().catch(() => ({}));
        if (!loginResponse.ok || !loginData.access_token) {
          setIsLogin(true);
          throw new Error(estraiMessaggioErrore(loginData));
        }
        localStorage.removeItem('token');
        sessionStorage.setItem('token', loginData.access_token);
        onLoginSuccess(loginData.access_token);
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        setErrore('Il server non risponde (timeout). Verifica che il backend su Render e il database su Supabase siano attivi.');
      } else {
        setErrore(err.message || 'Errore di connessione al server');
      }
    } finally {
      clearTimeout(timeoutId);
      setCaricamento(false);
    }
  };

  return (
    <div style={{
      width: '100%',
      maxWidth: '410px',
      margin: 'auto',
      padding: '32px 28px',
      backgroundColor: '#ffffff',
      color: '#1e2d28',
      borderRadius: '20px',
      border: '1px solid #dce8e0',
      boxShadow: '0 12px 36px rgba(30, 58, 47, 0.08)',
      fontFamily: 'inherit'
    }}>
      <div style={{ textAlign: 'center', marginBottom: '24px' }}>
        <div style={{
          width: '56px',
          height: '56px',
          margin: '0 auto 14px auto',
          borderRadius: '50%',
          backgroundColor: '#e3f0eb',
          border: '1px solid #cce2d8',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontSize: '26px'
        }}>
          🌿
        </div>
        <h1 style={{ fontSize: '24px', fontWeight: '700', margin: '0 0 6px 0', color: '#1e2d28', letterSpacing: '-0.02em' }}>
          Terapeuta AI
        </h1>
        <p style={{ fontSize: '14px', color: '#5a7067', margin: 0 }}>
          {isLogin ? 'Accedi al tuo spazio sicuro di ascolto' : 'Crea un nuovo account protetto'}
        </p>
      </div>

      {errore && (
        <div style={{
          backgroundColor: '#fef2f2',
          border: '1px solid #fecaca',
          color: '#991b1b',
          padding: '12px 14px',
          borderRadius: '10px',
          marginBottom: '18px',
          fontSize: '13px',
          lineHeight: '1.4'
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
              padding: '11px 12px',
              minHeight: '42px',
              backgroundColor: '#e4f1f6',
              color: '#22556b',
              border: '1px solid #bad8e5',
              borderRadius: '10px',
              fontSize: '13px',
              fontWeight: '600',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px',
              transition: 'background-color 0.15s'
            }}
          >
            <span>✨</span> Prova Rapida Account Demo Recruiter
          </button>
        )}

        {!isLogin && (
          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: '600', color: '#3e544b', marginBottom: '6px' }}>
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
                padding: '12px 14px',
                borderRadius: '10px',
                border: '1px solid #cfe0d6',
                backgroundColor: '#f6faf7',
                color: '#1e2d28',
                fontSize: '16px',
                outline: 'none',
                boxSizing: 'border-box'
              }}
            />
          </div>
        )}

        <div>
          <label style={{ display: 'block', fontSize: '13px', fontWeight: '600', color: '#3e544b', marginBottom: '6px' }}>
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
              padding: '12px 14px',
              borderRadius: '10px',
              border: '1px solid #cfe0d6',
              backgroundColor: '#f6faf7',
              color: '#1e2d28',
              fontSize: '16px',
              outline: 'none',
              boxSizing: 'border-box'
            }}
          />
        </div>

        <div>
          <label style={{ display: 'block', fontSize: '13px', fontWeight: '600', color: '#3e544b', marginBottom: '6px' }}>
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
              padding: '12px 14px',
              borderRadius: '10px',
              border: '1px solid #cfe0d6',
              backgroundColor: '#f6faf7',
              color: '#1e2d28',
              fontSize: '16px',
              outline: 'none',
              boxSizing: 'border-box'
            }}
          />
        </div>

        <button
          type="submit"
          disabled={caricamento}
          style={{
            marginTop: '6px',
            padding: '13px',
            minHeight: '46px',
            backgroundColor: caricamento ? '#7da69b' : '#2e6f5e',
            color: '#ffffff',
            border: 'none',
            borderRadius: '10px',
            fontWeight: '600',
            fontSize: '15px',
            cursor: caricamento ? 'not-allowed' : 'pointer',
            transition: 'background-color 0.2s',
            boxShadow: '0 4px 12px rgba(46, 111, 94, 0.2)'
          }}
        >
          {caricamento ? 'Connessione in corso...' : (isLogin ? 'Accedi' : 'Registrati')}
        </button>

        {caricamento && showWakeupNotice && (
          <p style={{
            fontSize: '12.5px',
            color: '#2e6f5e',
            backgroundColor: '#eef5f1',
            padding: '10px 12px',
            borderRadius: '8px',
            textAlign: 'center',
            margin: '2px 0 0 0',
            lineHeight: '1.45'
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
          color: '#2e6f5e',
          cursor: 'pointer',
          textAlign: 'center',
          width: '100%',
          fontSize: '13.5px',
          fontWeight: '600',
          padding: '6px'
        }}
      >
        {isLogin ? 'Non hai ancora un account? Registrati' : 'Hai già un account? Effettua il login'}
      </button>
    </div>
  );
}
