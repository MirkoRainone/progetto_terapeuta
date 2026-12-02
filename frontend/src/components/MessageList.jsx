import { useEffect, useRef } from 'react';

const QUICK_PROMPTS = [
  '🌿 Mi sento sopraffatto dagli impegni e vorrei fare chiarezza',
  '💭 Ho bisogno di uno spazio tranquillo per sfogarmi',
  "🌬️ Guidami in un breve esercizio per calmare l'ansia"
];

export default function MessageList({ messages, isLoading, onQuickPrompt }) {
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isLoading]);

  if (messages.length === 0 && !isLoading) {
    return (
      <div
        className="scroll-container"
        style={{
          flex: 1,
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '28px 20px',
          color: '#5a7067',
          textAlign: 'center',
          background: 'linear-gradient(180deg, #ffffff 0%, #f8fbf9 100%)'
        }}
      >
        <div style={{
          width: '64px',
          height: '64px',
          borderRadius: '50%',
          backgroundColor: '#e3f0eb',
          border: '1px solid #cce2d8',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          marginBottom: '16px',
          fontSize: '28px',
          boxShadow: '0 6px 18px rgba(46, 111, 94, 0.12)'
        }}>
          🌿
        </div>
        <h3 style={{ margin: '0 0 8px 0', color: '#1e2d28', fontSize: '20px', fontWeight: '700', letterSpacing: '-0.01em' }}>
          Benvenuto nel tuo spazio di ascolto
        </h3>
        <p style={{ margin: 0, maxWidth: '420px', fontSize: '14.5px', lineHeight: '1.6', color: '#5a7067' }}>
          Questo è un ambiente sereno e confidenziale. Prenditi il tuo tempo e racconta cosa hai per la mente.
        </p>

        {onQuickPrompt && (
          <div className="welcome-chips">
            {QUICK_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                className="welcome-chip-btn"
                disabled={isLoading}
                onClick={() => onQuickPrompt(prompt)}
              >
                {prompt}
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <div
      className="scroll-container"
      style={{
        flex: 1,
        padding: '22px 18px',
        overflowY: 'auto',
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
        background: 'linear-gradient(180deg, #ffffff 0%, #f8fbf9 100%)'
      }}
    >
      {messages.map((msg) => {
        const isUser = msg.sender === 'User';
        const isTyping = !isUser && !msg.text && isLoading;

        return (
          <div
            key={msg.id}
            className="message-row"
            style={{
              alignSelf: isUser ? 'flex-end' : 'flex-start'
            }}
          >
            <div style={{
              fontSize: '11.5px',
              fontWeight: '600',
              color: '#7f948b',
              marginBottom: '5px',
              alignSelf: isUser ? 'flex-end' : 'flex-start',
              padding: '0 6px',
              display: 'flex',
              alignItems: 'center',
              gap: '5px'
            }}>
              {isUser ? 'Tu' : '🌿 Terapeuta AI'}
            </div>

            <div className={`message-bubble ${isUser ? 'message-bubble--user' : 'message-bubble--ai'}`}>
              {isTyping ? (
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <span className="typing-indicator" aria-label="Elaborazione risposta in corso">
                    <span className="typing-dot" />
                    <span className="typing-dot" />
                    <span className="typing-dot" />
                  </span>
                  {msg.toolsUsati && msg.toolsUsati.length > 0 && (
                    <span style={{ fontSize: '12px', color: '#4c3d7a', fontWeight: '600' }}>
                      🧭 {msg.toolsUsati[msg.toolsUsati.length - 1]}...
                    </span>
                  )}
                </span>
              ) : (
                msg.text
              )}
            </div>

            {!isUser && (msg.emozione || msg.statoFisico || (msg.toolsUsati && msg.toolsUsati.length > 0)) && (
              <div style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: '6px',
                marginTop: '7px',
                padding: '0 4px'
              }}>
                {msg.emozione && (
                  <span style={{
                    fontSize: '11.5px',
                    padding: '3px 10px',
                    borderRadius: '999px',
                    backgroundColor: '#e4f1f6',
                    border: '1px solid #cbe2ec',
                    color: '#22556b',
                    fontWeight: '600'
                  }}>
                    🧠 {msg.emozione}
                  </span>
                )}
                {msg.statoFisico && (
                  <span style={{
                    fontSize: '11.5px',
                    padding: '3px 10px',
                    borderRadius: '999px',
                    backgroundColor: msg.statoFisico === 'Possibile Ansia/Blocco' ? '#fef3c7' : '#e3f0eb',
                    border: msg.statoFisico === 'Possibile Ansia/Blocco' ? '1px solid #fde68a' : '1px solid #cce2d8',
                    color: msg.statoFisico === 'Possibile Ansia/Blocco' ? '#92400e' : '#24584a',
                    fontWeight: '600'
                  }}>
                    ⌨️ {msg.statoFisico}
                  </span>
                )}
                {msg.toolsUsati && msg.toolsUsati.map((toolLabel) => (
                  <span
                    key={toolLabel}
                    style={{
                      fontSize: '11.5px',
                      padding: '3px 10px',
                      borderRadius: '999px',
                      backgroundColor: '#f3f0ff',
                      border: '1px solid #dcd5f7',
                      color: '#4c3d7a',
                      fontWeight: '600'
                    }}
                  >
                    {toolLabel}
                  </span>
                ))}
              </div>
            )}
          </div>
        );
      })}
      <div ref={endRef} />
    </div>
  );
}
