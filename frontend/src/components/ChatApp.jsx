import { useState, useEffect, useCallback, useRef } from 'react';
import MessageList from './MessageList';
import ChatInput from './ChatInput';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export default function ChatApp({ token, onLogout }) {
  const [sessioni, setSessioni] = useState([]);
  const [sessioneAttiva, setSessioneAttiva] = useState(null);
  const skipHistoryFetchForSessionRef = useRef(null);
  const creatingSessionPromiseRef = useRef(null);
  const skipNextCreationClearRef = useRef(false);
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
    gemini_configurato: true,
    groq_configurato: true,
    modal_configurato: true,
    groq_model_name: 'gemini-2.5-flash'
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
          setModelloSelezionato(prev => (prev === 'agent' ? 'agent' : 'gemini'));
        }
      }
    } catch (err) {
      console.error('Errore caricamento crediti:', err);
    }
  }, [token, onLogout]);

  useEffect(() => {
    if (token) caricaCrediti();
  }, [token, caricaCrediti]);

  // 2. Creazione di una nuova sessione (con protezione race condition)
  const creaNuovaSessione = useCallback(async ({ skipHistoryFetch = false } = {}) => {
    if (skipHistoryFetch) {
      skipNextCreationClearRef.current = true;
    }
    if (creatingSessionPromiseRef.current) {
      return creatingSessionPromiseRef.current;
    }

    const promise = (async () => {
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
          return null;
        }
        if (!res.ok) return null;
        const nuova = await res.json();
        const shouldSkip = skipHistoryFetch || skipNextCreationClearRef.current;
        skipNextCreationClearRef.current = false;
        if (shouldSkip) {
          skipHistoryFetchForSessionRef.current = nuova.id;
        } else {
          setMessages([]);
        }
        setSessioni(prev => [nuova, ...prev]);
        setSessioneAttiva(nuova.id);
        setSidebarOpen(false);
        return nuova.id;
      } catch (err) {
        console.error('Errore creazione sessione:', err);
        return null;
      } finally {
        skipNextCreationClearRef.current = false;
        creatingSessionPromiseRef.current = null;
      }
    })();

    creatingSessionPromiseRef.current = promise;
    return promise;
  }, [token, onLogout]);

  // 3. Carica l'elenco delle sessioni dell'utente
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

      if (data.length > 0) {
        setSessioneAttiva(prev => prev ?? data[0].id);
      } else {
        await creaNuovaSessione();
      }
    } catch (err) {
      console.error('Errore sessioni:', err);
    }
  }, [token, onLogout, creaNuovaSessione]);

  useEffect(() => {
    if (token) caricaSessioni();
  }, [token, caricaSessioni]);

  // 4. Carica la cronologia messaggi quando cambia la sessione attiva
  useEffect(() => {
    if (!sessioneAttiva || !token) return;
    if (skipHistoryFetchForSessionRef.current === sessioneAttiva) {
      skipHistoryFetchForSessionRef.current = null;
      return;
    }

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
          const toolsUsati =
            typeof m.modello_usato === 'string' && m.modello_usato.startsWith('agent|')
              ? m.modello_usato.split('|').slice(1).filter(Boolean)
              : [];
          formattati.push({
            id: `ai-${m.id}`,
            sender: 'AI',
            text: m.risposta_ai,
            emozione: m.emozione_rilevata,
            statoFisico: m.stato_fisico,
            toolsUsati
          });
        });
        setMessages(formattati);
      } catch (err) {
        console.error('Errore messaggi sessione:', err);
        setMessages([]);
      }
    };

    caricaMessaggiSessione();
  }, [sessioneAttiva, token, onLogout]);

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
    if (isLoading) return;

    const aiId = Date.now() + 1;
    const userMessage = { id: metadata.timestamp, sender: 'User', text };
    setMessages(prev => [...prev, userMessage, { id: aiId, sender: 'AI', text: '' }]);
    setIsLoading(true);

    try {
      let targetSessionId = sessioneAttiva;
      if (!targetSessionId) {
        targetSessionId = await creaNuovaSessione({ skipHistoryFetch: true });
      }
      if (!targetSessionId) {
        setMessages(prev =>
          prev.map(m =>
            m.id === aiId
              ? { ...m, text: 'Impossibile avviare la seduta con il server. Attendi qualche secondo e riprova.' }
              : m
          )
        );
        return;
      }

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
          sessione_id: targetSessionId,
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
            if (parsed.tool?.label) {
              setMessages(prev =>
                prev.map(m => {
                  if (m.id !== aiId) return m;
                  const esistenti = m.toolsUsati || [];
                  if (esistenti.includes(parsed.tool.label)) return m;
                  return { ...m, toolsUsati: [...esistenti, parsed.tool.label] };
                })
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
        prev.map(m => (m.id === aiId ? { ...m, text: 'Si è verificato un errore durante la risposta del terapeuta. Riprova.' } : m))
      );
    } finally {
      setIsLoading(false);
      caricaCrediti();
    }
  };

  const handleQuickPrompt = (promptText) => {
    handleSendMessage(promptText, {
      timestamp: Date.now(),
      typingDuration: 2.2,
      numeroCorrezioni: 0,
      caratteriAlSecondo: 9.5
    });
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
      <aside className={`chat-sidebar ${sidebarOpen ? 'chat-sidebar--open' : ''}`}>
        <div style={{ padding: '14px', borderBottom: '1px solid #dce8e0', display: 'flex', gap: '8px', alignItems: 'center' }}>
          <button
            onClick={() => creaNuovaSessione()}
            style={{
              flex: 1,
              minHeight: '40px',
              padding: '10px 12px',
              backgroundColor: '#2e6f5e',
              color: '#ffffff',
              border: 'none',
              borderRadius: '10px',
              cursor: 'pointer',
              fontWeight: '600',
              fontSize: '13.5px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px',
              boxShadow: '0 2px 8px rgba(46, 111, 94, 0.18)'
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
              padding: '8px 11px',
              backgroundColor: '#ffffff',
              color: '#5a7067',
              border: '1px solid #dce8e0',
              borderRadius: '10px',
              cursor: 'pointer',
              fontSize: '14px'
            }}
          >
            ✕
          </button>
        </div>

        <div className="scroll-container" style={{ flex: 1, overflowY: 'auto', padding: '10px 10px' }}>
          <div style={{ fontSize: '11px', textTransform: 'uppercase', letterSpacing: '0.04em', color: '#7f948b', padding: '6px 8px', fontWeight: '700' }}>
            Storico Sedute
          </div>
          {sessioni.map(s => {
            const isActive = s.id === sessioneAttiva;
            return (
              <div
                key={s.id}
                className="session-item"
                onClick={() => {
                  setSessioneAttiva(s.id);
                  setSidebarOpen(false);
                }}
                style={{
                  backgroundColor: isActive ? '#e3f0eb' : 'transparent',
                  color: isActive ? '#24584a' : '#5a7067',
                  fontWeight: isActive ? '600' : '500',
                  border: isActive ? '1px solid #cce2d8' : '1px solid transparent'
                }}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {s.titolo}
                </span>
                <button
                  onClick={(e) => eliminaSessione(e, s.id)}
                  title="Elimina seduta"
                  aria-label="Elimina seduta"
                  style={{
                    background: 'none',
                    border: 'none',
                    color: '#7f948b',
                    cursor: 'pointer',
                    fontSize: '13px',
                    padding: '4px 6px',
                    borderRadius: '6px'
                  }}
                >
                  ✕
                </button>
              </div>
            );
          })}
        </div>

        {/* Pulsante Analisi Clinica */}
        <div style={{ padding: '12px', borderTop: '1px solid #dce8e0' }}>
          <button
            onClick={() => {
              setSidebarOpen(false);
              apriAnalytics();
            }}
            style={{
              width: '100%',
              minHeight: '40px',
              padding: '9px 12px',
              backgroundColor: '#ffffff',
              color: '#2e6f5e',
              border: '1px solid #cce2d8',
              borderRadius: '10px',
              cursor: 'pointer',
              fontSize: '13px',
              fontWeight: '600',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '6px'
            }}
          >
            <span>📊</span> Trend Emotivo
          </button>
        </div>
      </aside>

      {/* Area Chat Principale */}
      <div className="chat-main">
        {/* Barra di Selezione Modello & Crediti */}
        <div className="chat-toolbar">
          <div className="chat-toolbar-group" style={{ fontSize: '13px', color: '#5a7067' }}>
            <button
              type="button"
              className="mobile-sidebar-toggle"
              onClick={() => setSidebarOpen(true)}
              aria-label="Apri storico sedute"
              style={{
                padding: '6px 12px',
                backgroundColor: '#ffffff',
                color: '#1e2d28',
                border: '1px solid #dce8e0',
                borderRadius: '10px',
                fontSize: '12.5px',
                fontWeight: '600',
                cursor: 'pointer',
                gap: '5px'
              }}
            >
              ☰ Sedute
            </button>
            <span className="toolbar-label" style={{ fontWeight: '600', color: '#5a7067' }}>
              Motore AI:
            </span>
            <div className="model-selector-pills">
              <button
                type="button"
                onClick={() => setModelloSelezionato('modal')}
                disabled={crediti.crediti_modal_rimasti <= 0}
                style={{
                  padding: '6px 10px',
                  minHeight: '34px',
                  borderRadius: '10px',
                  border: '1px solid',
                  borderColor: modelloSelezionato === 'modal' ? '#2e6f5e' : '#dce8e0',
                  backgroundColor: modelloSelezionato === 'modal' ? '#e3f0eb' : '#ffffff',
                  color: modelloSelezionato === 'modal' ? '#24584a' : '#5a7067',
                  fontSize: '12px',
                  fontWeight: '600',
                  cursor: crediti.crediti_modal_rimasti <= 0 ? 'not-allowed' : 'pointer',
                  opacity: crediti.crediti_modal_rimasti <= 0 ? 0.55 : 1,
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px'
                }}
              >
                <span>🧠 LoRA (Modal)</span>
                <span style={{
                  padding: '1px 7px',
                  borderRadius: '999px',
                  backgroundColor: crediti.crediti_modal_rimasti > 0 ? '#2e6f5e' : '#f3d8d8',
                  color: crediti.crediti_modal_rimasti > 0 ? '#ffffff' : '#8c3b3b',
                  fontSize: '10px',
                  fontWeight: '700'
                }}>
                  {crediti.crediti_modal_rimasti}/3
                </span>
              </button>

              <button
                type="button"
                onClick={() => setModelloSelezionato('gemini')}
                style={{
                  padding: '6px 10px',
                  minHeight: '34px',
                  borderRadius: '10px',
                  border: '1px solid',
                  borderColor: modelloSelezionato === 'gemini' ? '#2c6b74' : '#dce8e0',
                  backgroundColor: modelloSelezionato === 'gemini' ? '#e4f1f6' : '#ffffff',
                  color: modelloSelezionato === 'gemini' ? '#1e4e56' : '#5a7067',
                  fontSize: '12px',
                  fontWeight: '600',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px'
                }}
              >
                <span>✨ Gemini 2.5 Flash</span>
                <span style={{
                  padding: '1px 7px',
                  borderRadius: '999px',
                  backgroundColor: '#2c6b74',
                  color: '#ffffff',
                  fontSize: '10px',
                  fontWeight: '700'
                }}>
                  Illimitato
                </span>
              </button>

              <button
                type="button"
                onClick={() => setModelloSelezionato('agent')}
                style={{
                  padding: '6px 10px',
                  minHeight: '34px',
                  borderRadius: '10px',
                  border: '1px solid',
                  borderColor: modelloSelezionato === 'agent' ? '#5b4d8a' : '#dce8e0',
                  backgroundColor: modelloSelezionato === 'agent' ? '#f3f0ff' : '#ffffff',
                  color: modelloSelezionato === 'agent' ? '#3f3368' : '#5a7067',
                  fontSize: '12px',
                  fontWeight: '600',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px'
                }}
              >
                <span>🧭 Agente RAG</span>
                <span style={{
                  padding: '1px 7px',
                  borderRadius: '999px',
                  backgroundColor: '#5b4d8a',
                  color: '#ffffff',
                  fontSize: '10px',
                  fontWeight: '700'
                }}>
                  RAG + Memoria
                </span>
              </button>
            </div>
          </div>
        </div>

        <MessageList messages={messages} isLoading={isLoading} onQuickPrompt={handleQuickPrompt} />
        <ChatInput onSendMessage={handleSendMessage} disabled={isLoading} />

        {/* Banner Disclaimer Clinico & Deontologico */}
        <div style={{
          padding: '7px 14px',
          backgroundColor: '#f6faf7',
          borderTop: '1px solid #dce8e0',
          fontSize: '11px',
          color: '#5a7067',
          textAlign: 'center',
          lineHeight: '1.4'
        }}>
          🌿 <strong>Spazio di Supporto AI</strong>: non sostituisce un professionista della salute mentale. In caso di emergenza contatta il <strong>112</strong> o il Telefono Amico (<strong>02 2327 2327</strong>).
        </div>
      </div>

      {/* Modal Analisi Clinica */}
      {showAnalytics && (
        <div
          onClick={() => setShowAnalytics(false)}
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(30, 45, 40, 0.35)',
            backdropFilter: 'blur(4px)',
            WebkitBackdropFilter: 'blur(4px)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '16px',
            zIndex: 9999
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              backgroundColor: '#ffffff',
              padding: '26px',
              borderRadius: '18px',
              border: '1px solid #dce8e0',
              width: '100%',
              maxWidth: '440px',
              color: '#1e2d28',
              boxShadow: '0 20px 50px rgba(30, 58, 47, 0.16)',
              fontFamily: 'inherit'
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
              <h2 style={{ fontSize: '18px', margin: 0, fontWeight: '700', color: '#1e2d28' }}>
                📊 Analisi Clinica e Trend Emotivo
              </h2>
              <button
                onClick={() => setShowAnalytics(false)}
                aria-label="Chiudi finestra"
                style={{
                  background: '#f6faf7',
                  border: '1px solid #dce8e0',
                  borderRadius: '8px',
                  color: '#5a7067',
                  fontSize: '15px',
                  padding: '4px 9px',
                  cursor: 'pointer'
                }}
              >
                ✕
              </button>
            </div>

            {loadingAnalytics ? (
              <p style={{ color: '#5a7067', textAlign: 'center', margin: '30px 0' }}>Elaborazione dei trend...</p>
            ) : analyticsData ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                <div style={{ backgroundColor: '#f6faf7', border: '1px solid #dce8e0', padding: '14px 16px', borderRadius: '12px' }}>
                  <div style={{ fontSize: '12px', color: '#5a7067', fontWeight: '500' }}>Messaggi Totali Scambiati</div>
                  <div style={{ fontSize: '24px', fontWeight: '700', color: '#1e2d28', marginTop: '4px' }}>
                    {analyticsData.totale_messaggi}
                  </div>
                </div>

                <div style={{ backgroundColor: '#f6faf7', border: '1px solid #dce8e0', padding: '14px 16px', borderRadius: '12px' }}>
                  <div style={{ fontSize: '12px', color: '#5a7067', fontWeight: '500' }}>Percentuale di Esitazione / Possibile Ansia</div>
                  <div style={{ fontSize: '24px', fontWeight: '700', color: analyticsData.percentuale_ansia > 50 ? '#b45309' : '#2e6f5e', marginTop: '4px' }}>
                    {analyticsData.percentuale_ansia}%
                  </div>
                  <div style={{ height: '7px', backgroundColor: '#dce8e0', borderRadius: '999px', marginTop: '8px', overflow: 'hidden' }}>
                    <div style={{
                      width: `${Math.min(analyticsData.percentuale_ansia, 100)}%`,
                      height: '100%',
                      backgroundColor: analyticsData.percentuale_ansia > 50 ? '#d97706' : '#2e6f5e',
                      borderRadius: '999px'
                    }} />
                  </div>
                </div>

                <div style={{ backgroundColor: '#f6faf7', border: '1px solid #dce8e0', padding: '14px 16px', borderRadius: '12px' }}>
                  <div style={{ fontSize: '12px', color: '#5a7067', fontWeight: '500' }}>Stato Emotivo Prevalente (Analisi NLP)</div>
                  <div style={{ fontSize: '18px', fontWeight: '700', color: '#22556b', marginTop: '4px' }}>
                    {analyticsData.emozione_prevalente}
                  </div>
                </div>

                <p style={{ fontSize: '12px', color: '#7f948b', lineHeight: '1.5', margin: '2px 0 0 0' }}>
                  Questi indicatori combinano l&apos;analisi dinamica della digitazione (Random Forest) e la classificazione emotiva del linguaggio per calibrare tono ed empatia.
                </p>
              </div>
            ) : (
              <p style={{ color: '#991b1b' }}>Impossibile caricare i dati analitici.</p>
            )}

            <button
              onClick={() => setShowAnalytics(false)}
              style={{
                width: '100%',
                minHeight: '42px',
                marginTop: '18px',
                padding: '10px',
                backgroundColor: '#2e6f5e',
                color: '#ffffff',
                border: 'none',
                borderRadius: '10px',
                cursor: 'pointer',
                fontWeight: '600',
                fontSize: '14px'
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
