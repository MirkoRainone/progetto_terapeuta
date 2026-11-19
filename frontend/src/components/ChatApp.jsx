import { useState, useEffect, useCallback } from 'react';
import MessageList from './MessageList';
import ChatInput from './ChatInput';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function ChatApp({ token, onLogout }) {
  const [sessioni, setSessioni] = useState([]);
  const [sessioneAttiva, setSessioneAttiva] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [showAnalytics, setShowAnalytics] = useState(false);
  const [analyticsData, setAnalyticsData] = useState(null);
  const [loadingAnalytics, setLoadingAnalytics] = useState(false);

  // Gestione selettore modello & crediti gratuiti
  const [modelloSelezionato, setModelloSelezionato] = useState('modal');
  const [crediti, setCrediti] = useState({
    crediti_modal_totali: 3,
    crediti_modal_usati: 0,
    crediti_modal_rimasti: 3,
    groq_configurato: true,
    modal_configurato: true,
    groq_model_name: 'Qwen 27B'
  });

  // 1. Carica lo stato dei crediti per l'utente
  const caricaCrediti = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/crediti`, {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (res.status === 401) {
        if (onLogout) onLogout();
        return;
      }
      if (res.ok) {
        const data = await res.json();
        setCrediti(data);
        if (data.crediti_modal_rimasti <= 0) {
          setModelloSelezionato('groq');
        }
      }
    } catch (err) {
      console.error('Errore caricamento crediti:', err);
    }
  }, [token, onLogout]);

  useEffect(() => {
    if (token) caricaCrediti();
  }, [token, caricaCrediti]);

  // 2. Carica l'elenco delle sessioni dell'utente
  const caricaSessioni = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/sessioni`, {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (res.status === 401) {
        if (onLogout) onLogout();
        return;
      }
      if (!res.ok) throw new Error('Errore caricamento sessioni');
      const data = await res.json();
      setSessioni(data);

      if (data.length > 0 && !sessioneAttiva) {
        setSessioneAttiva(data[0].id);
      } else if (data.length === 0) {
        creaNuovaSessione();
      }
    } catch (err) {
      console.error('Errore sessioni:', err);
    }
  }, [token, sessioneAttiva, onLogout]);

  useEffect(() => {
    if (token) caricaSessioni();
  }, [token, caricaSessioni]);

  // 3. Carica la cronologia messaggi quando cambia la sessione attiva
  useEffect(() => {
    if (!sessioneAttiva || !token) return;

    const caricaMessaggiSessione = async () => {
      try {
        const res = await fetch(`${API_URL}/sessioni/${sessioneAttiva}/messaggi`, {
          headers: { 'Authorization': `Bearer ${token}` }
        });
        if (res.status === 401) {
          if (onLogout) onLogout();
          return;
        }
        if (!res.ok) throw new Error('Errore caricamento messaggi');
        const data = await res.json();

        const formattati = [];
        data.forEach((m) => {
          formattati.push({
            id: `u-${m.id}`,
            sender: 'User',
            text: m.testo_utente
          });
          formattati.push({
            id: `ai-${m.id}`,
            sender: 'AI',
            text: m.risposta_ai,
            emozione: m.emozione_rilevata,
            statoFisico: m.stato_fisico
          });
        });
        setMessages(formattati);
      } catch (err) {
        console.error('Errore messaggi sessione:', err);
        setMessages([]);
      }
    };

    caricaMessaggiSessione();
  }, [sessioneAttiva, token]);

  // 4. Creazione di una nuova sessione
  const creaNuovaSessione = async () => {
    try {
      const titolo = `Seduta del ${new Date().toLocaleDateString('it-IT', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}`;
      const res = await fetch(`${API_URL}/sessioni`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify({ titolo })
      });
      if (res.status === 401) {
        if (onLogout) onLogout();
        return;
      }
      const nuova = await res.json();
      setSessioni(prev => [nuova, ...prev]);
      setSessioneAttiva(nuova.id);
      setMessages([]);
      setSidebarOpen(false);
    } catch (err) {
      console.error('Errore creazione sessione:', err);
    }
  };

  // 5. Eliminazione sessione
  const eliminaSessione = async (e, id) => {
    e.stopPropagation();
    if (!window.confirm('Sei sicuro di voler eliminare questa sessione?')) return;

    try {
      const res = await fetch(`${API_URL}/sessioni/${id}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (res.status === 401) {
        if (onLogout) onLogout();
        return;
      }
      if (res.ok) {
        const rimanenti = sessioni.filter(s => s.id !== id);
        setSessioni(rimanenti);
        if (sessioneAttiva === id) {
          if (rimanenti.length > 0) {
            setSessioneAttiva(rimanenti[0].id);
          } else {
            creaNuovaSessione();
          }
        }
      }
    } catch (err) {
      console.error('Errore eliminazione sessione:', err);
    }
  };

  // 6. Recupero statistiche analitiche cliniche
  const apriAnalytics = async () => {
    setShowAnalytics(true);
    setLoadingAnalytics(true);
    try {
      const res = await fetch(`${API_URL}/analytics`, {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (res.status === 401) {
        if (onLogout) onLogout();
        return;
      }
      if (res.ok) {
        const data = await res.json();
        setAnalyticsData(data);
      }
    } catch (err) {
      console.error('Errore caricamento analytics:', err);
    } finally {
      setLoadingAnalytics(false);
    }
  };

  // 7. Invio messaggio e gestione streaming SSE
  const handleSendMessage = async (text, metadata) => {
    if (!sessioneAttiva || isLoading) return;

    const aiId = Date.now() + 1;
    const userMessage = { id: metadata.timestamp, sender: 'User', text };
    setMessages(prev => [...prev, userMessage, { id: aiId, sender: 'AI', text: '' }]);
    setIsLoading(true);

    try {
      const response = await fetch(`${API_URL}/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify({
          testo_messaggio: text,
          secondi_digitazione: metadata.typingDuration,
          numero_correzioni: metadata.numeroCorrezioni,
          caratteri_al_secondo: metadata.caratteriAlSecondo,
          sessione_id: sessioneAttiva,
          modello_richiesto: modelloSelezionato
        })
      });

      if (response.status === 401) {
        if (onLogout) onLogout();
        return;
      }
      if (!response.ok) throw new Error(`Errore Server: ${response.status}`);

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let finished = false;

      while (!finished) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop();

        for (const part of parts) {
          const data = part.replace(/^data: /, '').trim();
          if (!data) continue;
          if (data === '[DONE]') {
            finished = true;
            break;
          }
          try {
            const parsed = JSON.parse(data);
            if (parsed.meta) {
              setMessages(prev =>
                prev.map(m =>
                  m.id === aiId
                    ? {
                        ...m,
                        emozione: parsed.meta.emozione,
                        statoFisico: parsed.meta.stato_fisico
                      }
                    : m
                )
              );
            }
            if (parsed.token) {
              setMessages(prev =>
                prev.map(m => (m.id === aiId ? { ...m, text: m.text + parsed.token } : m))
              );
            }
          } catch (e) {
            console.error('Errore parsing chunk SSE:', e, data);
          }
        }
      }
    } catch (error) {
      console.error('Errore chat:', error);
      setMessages(prev =>
        prev.map(m => (m.id === aiId ? { ...m, text: "Si è verificato un errore durante la risposta del terapeuta. Riprova." } : m))
      );
    } finally {
      setIsLoading(false);
      // Aggiorna lo stato dei crediti dopo ogni invio
      caricaCrediti();
    }
  };

  return (
    <div className="chat-container">
      {sidebarOpen && (
        <div
          className="chat-sidebar-backdrop chat-sidebar-backdrop--open"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Barra laterale sessioni */}
      <div className={`chat-sidebar ${sidebarOpen ? 'chat-sidebar--open' : ''}`}>
        <div style={{ padding: '16px', borderBottom: '1px solid #27272a', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <button
            onClick={creaNuovaSessione}
            style={{
              flex: 1,
              padding: '10px',
              backgroundColor: '#2563eb',
              color: '#fff',
              border: 'none',
              borderRadius: '6px',
              cursor: 'pointer',
              fontWeight: '600',
              fontSize: '13px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px'
            }}
          >
            <span>+</span> Nuova Seduta
          </button>
          <button
            type="button"
            className="mobile-only-close"
            onClick={() => setSidebarOpen(false)}
            aria-label="Chiudi menu sedute"
            style={{
              padding: '8px 10px',
              backgroundColor: '#27272a',
              color: '#d4d4d8',
              border: '1px solid #3f3f46',
              borderRadius: '6px',
              cursor: 'pointer',
              fontSize: '14px'
            }}
          >
            ✕
          </button>
        </div>

        <div className="scroll-container" style={{ flex: 1, overflowY: 'auto', padding: '10px 8px' }}>
          <div style={{ fontSize: '11px', textTransform: 'uppercase', color: '#71717a', padding: '6px 8px', fontWeight: 'bold' }}>
            Storico Sedute
          </div>
          {sessioni.map(s => {
            const isActive = s.id === sessioneAttiva;
            return (
              <div
                key={s.id}
                onClick={() => {
                  setSessioneAttiva(s.id);
                  setSidebarOpen(false);
                }}
                style={{
                  padding: '10px 12px',
                  borderRadius: '6px',
                  backgroundColor: isActive ? '#27272a' : 'transparent',
                  color: isActive ? '#f4f4f5' : '#a1a1aa',
                  cursor: 'pointer',
                  fontSize: '13px',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  marginBottom: '4px',
                  transition: 'background-color 0.15s'
                }}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {s.titolo}
                </span>
                <button
                  onClick={(e) => eliminaSessione(e, s.id)}
                  title="Elimina seduta"
                  style={{
                    background: 'none',
                    border: 'none',
                    color: '#71717a',
                    cursor: 'pointer',
                    fontSize: '14px',
                    padding: '2px 4px'
                  }}
                >
                  ✕
                </button>
              </div>
            );
          })}
        </div>

        {/* Pulsante Analisi Clinica */}
        <div style={{ padding: '12px', borderTop: '1px solid #27272a' }}>
          <button
            onClick={() => {
              setSidebarOpen(false);
              apriAnalytics();
            }}
            style={{
              width: '100%',
              padding: '8px 12px',
              backgroundColor: '#27272a',
              color: '#d4d4d8',
              border: '1px solid #3f3f46',
              borderRadius: '6px',
              cursor: 'pointer',
              fontSize: '12px',
              fontWeight: '500',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px'
            }}
          >
            <span>📊</span> Trend Emotivo
          </button>
        </div>
      </div>

      {/* Area Chat Principale */}
      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', backgroundColor: '#18181b' }}>
        
        {/* Barra di Selezione Modello & Crediti */}
        <div style={{
          padding: '10px 16px',
          backgroundColor: '#1f1f23',
          borderBottom: '1px solid #27272a',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '8px'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', color: '#a1a1aa', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="mobile-sidebar-toggle"
              onClick={() => setSidebarOpen(true)}
              aria-label="Apri storico sedute"
              style={{
                padding: '5px 10px',
                backgroundColor: '#27272a',
                color: '#e4e4e7',
                border: '1px solid #3f3f46',
                borderRadius: '6px',
                fontSize: '12px',
                cursor: 'pointer',
                gap: '4px'
              }}
            >
              ☰ Sedute
            </button>
            <span style={{ fontWeight: '500' }}>Motore AI:</span>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              <button
                type="button"
                onClick={() => setModelloSelezionato('modal')}
                disabled={crediti.crediti_modal_rimasti <= 0}
                style={{
                  padding: '5px 10px',
                  borderRadius: '6px',
                  border: '1px solid',
                  borderColor: modelloSelezionato === 'modal' ? '#3b82f6' : '#3f3f46',
                  backgroundColor: modelloSelezionato === 'modal' ? 'rgba(59, 130, 246, 0.2)' : '#27272a',
                  color: modelloSelezionato === 'modal' ? '#60a5fa' : '#a1a1aa',
                  fontSize: '12px',
                  fontWeight: '500',
                  cursor: crediti.crediti_modal_rimasti <= 0 ? 'not-allowed' : 'pointer',
                  opacity: crediti.crediti_modal_rimasti <= 0 ? 0.5 : 1,
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px'
                }}
              >
                <span>🧠 LoRA Fine-Tuned (Modal GPU)</span>
                <span style={{
                  padding: '1px 6px',
                  borderRadius: '10px',
                  backgroundColor: crediti.crediti_modal_rimasti > 0 ? '#1e3a8a' : '#7f1d1d',
                  color: crediti.crediti_modal_rimasti > 0 ? '#93c5fd' : '#fca5a5',
                  fontSize: '10px',
                  fontWeight: 'bold'
                }}>
                  {crediti.crediti_modal_rimasti}/3 prova
                </span>
              </button>

              <button
                type="button"
                onClick={() => setModelloSelezionato('groq')}
                style={{
                  padding: '5px 10px',
                  borderRadius: '6px',
                  border: '1px solid',
                  borderColor: modelloSelezionato === 'groq' ? '#10b981' : '#3f3f46',
                  backgroundColor: modelloSelezionato === 'groq' ? 'rgba(16, 185, 129, 0.2)' : '#27272a',
                  color: modelloSelezionato === 'groq' ? '#34d399' : '#a1a1aa',
                  fontSize: '12px',
                  fontWeight: '500',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px'
                }}
              >
                <span>⚡ Qwen 27B (Groq LPU)</span>
                <span style={{
                  padding: '1px 6px',
                  borderRadius: '10px',
                  backgroundColor: '#064e3b',
                  color: '#6ee7b7',
                  fontSize: '10px',
                  fontWeight: 'bold'
                }}>
                  Illimitato
                </span>
              </button>
            </div>
          </div>
        </div>

        <MessageList messages={messages} isLoading={isLoading} />
        <ChatInput onSendMessage={handleSendMessage} disabled={isLoading} />
        
        {/* Banner Disclaimer Clinico & Deontologico */}
        <div style={{
          padding: '6px 16px',
          backgroundColor: '#121214',
          borderTop: '1px solid #27272a',
          fontSize: '11px',
          color: '#71717a',
          textAlign: 'center',
          lineHeight: '1.4'
        }}>
          ⚠️ <strong>Disclaimer Etico/Clinico</strong>: Terapeuta AI è un prototipo di ricerca per portfolio. Non è un dispositivo medico e non sostituisce un professionista della salute mentale. In caso di emergenza chiama il <strong>112</strong> o il Telefono Amico (<strong>02 2327 2327</strong>).
        </div>
      </div>

      {/* Modal Analisi Clinica */}
      {showAnalytics && (
        <div style={{
          position: 'fixed',
          top: 0,
          left: 0,
          right: 0,
          bottom: 0,
          backgroundColor: 'rgba(0,0,0,0.7)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          zIndex: 9999
        }}>
          <div style={{
            backgroundColor: '#27272a',
            padding: '28px',
            borderRadius: '12px',
            width: '90%',
            maxWidth: '440px',
            color: '#f4f4f5',
            boxShadow: '0 8px 32px rgba(0,0,0,0.5)',
            fontFamily: 'inherit'
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
              <h2 style={{ fontSize: '18px', margin: 0, fontWeight: '600', color: '#60a5fa' }}>
                📊 Analisi Clinica e Trend Emotivo
              </h2>
              <button
                onClick={() => setShowAnalytics(false)}
                style={{ background: 'none', border: 'none', color: '#a1a1aa', fontSize: '18px', cursor: 'pointer' }}
              >
                ✕
              </button>
            </div>

            {loadingAnalytics ? (
              <p style={{ color: '#a1a1aa', textAlign: 'center', margin: '30px 0' }}>Elaborazione dei trend...</p>
            ) : analyticsData ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                <div style={{ backgroundColor: '#18181b', padding: '14px', borderRadius: '8px' }}>
                  <div style={{ fontSize: '12px', color: '#9ca3af' }}>Messaggi Totali Scambiati</div>
                  <div style={{ fontSize: '24px', fontWeight: 'bold', color: '#f4f4f5', marginTop: '4px' }}>
                    {analyticsData.totale_messaggi}
                  </div>
                </div>

                <div style={{ backgroundColor: '#18181b', padding: '14px', borderRadius: '8px' }}>
                  <div style={{ fontSize: '12px', color: '#9ca3af' }}>Percentuale di Esitazione / Possibile Ansia</div>
                  <div style={{ fontSize: '24px', fontWeight: 'bold', color: analyticsData.percentuale_ansia > 50 ? '#f87171' : '#34d399', marginTop: '4px' }}>
                    {analyticsData.percentuale_ansia}%
                  </div>
                  <div style={{ height: '6px', backgroundColor: '#3f3f46', borderRadius: '3px', marginTop: '8px', overflow: 'hidden' }}>
                    <div style={{
                      width: `${Math.min(analyticsData.percentuale_ansia, 100)}%`,
                      height: '100%',
                      backgroundColor: analyticsData.percentuale_ansia > 50 ? '#ef4444' : '#10b981'
                    }} />
                  </div>
                </div>

                <div style={{ backgroundColor: '#18181b', padding: '14px', borderRadius: '8px' }}>
                  <div style={{ fontSize: '12px', color: '#9ca3af' }}>Stato Emotivo Prevalente (Analisi BERT)</div>
                  <div style={{ fontSize: '18px', fontWeight: '600', color: '#fbbf24', marginTop: '4px' }}>
                    {analyticsData.emozione_prevalente}
                  </div>
                </div>

                <p style={{ fontSize: '12px', color: '#71717a', lineHeight: '1.4', margin: '4px 0 0 0' }}>
                  Questi indicatori sono calcolati combinando i modelli di classificazione della digitazione (Random Forest) e di comprensione del linguaggio (BERT). Vengono utilizzati dall&apos;assistente per calibrare tono ed empatia.
                </p>
              </div>
            ) : (
              <p style={{ color: '#ef4444' }}>Impossibile caricare i dati analitici.</p>
            )}

            <button
              onClick={() => setShowAnalytics(false)}
              style={{
                width: '100%',
                marginTop: '20px',
                padding: '10px',
                backgroundColor: '#3f3f46',
                color: '#fff',
                border: 'none',
                borderRadius: '6px',
                cursor: 'pointer',
                fontWeight: '500'
              }}
            >
              Chiudi
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
