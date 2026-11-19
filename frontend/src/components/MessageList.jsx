import { useEffect, useRef } from 'react';

export default function MessageList({ messages, isLoading }) {
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isLoading]);

  if (messages.length === 0 && !isLoading) {
    return (
      <div style={{
        flex: 1,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '30px',
        color: '#9ca3af',
        textAlign: 'center'
      }}>
        <div style={{
          width: '56px',
          height: '56px',
          borderRadius: '50%',
          backgroundColor: '#27272a',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          marginBottom: '16px',
          fontSize: '24px'
        }}>
          🌿
        </div>
        <h3 style={{ margin: '0 0 8px 0', color: '#f3f4f6', fontSize: '18px', fontWeight: '500' }}>
          Benvenuto nel tuo spazio di ascolto
        </h3>
        <p style={{ margin: 0, maxWidth: '400px', fontSize: '14px', lineHeight: '1.5' }}>
          Questo è un ambiente sicuro e confidenziale. Come ti senti in questo momento? Raccontami cosa hai per la mente.
        </p>
      </div>
    );
  }

  return (
    <div style={{
      flex: 1,
      padding: '24px 20px',
      overflowY: 'auto',
      display: 'flex',
      flexDirection: 'column',
      gap: '16px'
    }}>
      {messages.map((msg) => {
        const isUser = msg.sender === 'User';
        return (
          <div 
            key={msg.id} 
            style={{ 
              display: 'flex',
              flexDirection: 'column',
              alignSelf: isUser ? 'flex-end' : 'flex-start',
              maxWidth: '75%'
            }}
          >
            <div style={{
              fontSize: '11px',
              color: '#9ca3af',
              marginBottom: '4px',
              alignSelf: isUser ? 'flex-end' : 'flex-start',
              padding: '0 4px'
            }}>
              {isUser ? 'Tu' : 'Terapeuta AI'}
            </div>
            <div 
              style={{ 
                padding: '12px 16px', 
                borderRadius: isUser ? '16px 16px 4px 16px' : '16px 16px 16px 4px',
                backgroundColor: isUser ? '#2563eb' : '#27272a',
                color: isUser ? '#ffffff' : '#f4f4f5',
                fontSize: '15px',
                lineHeight: '1.5',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
                boxShadow: '0 2px 8px rgba(0,0,0,0.15)'
              }}
            >
              {msg.text || (isLoading && !isUser ? '...' : '')}
            </div>
            {!isUser && (msg.emozione || msg.statoFisico) && (
              <div style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: '6px',
                marginTop: '6px',
                padding: '0 4px'
              }}>
                {msg.emozione && (
                  <span style={{
                    fontSize: '11px',
                    padding: '2px 8px',
                    borderRadius: '10px',
                    backgroundColor: 'rgba(59, 130, 246, 0.14)',
                    border: '1px solid rgba(59, 130, 246, 0.3)',
                    color: '#93c5fd',
                    fontWeight: '500'
                  }}>
                    🧠 {msg.emozione}
                  </span>
                )}
                {msg.statoFisico && (
                  <span style={{
                    fontSize: '11px',
                    padding: '2px 8px',
                    borderRadius: '10px',
                    backgroundColor: msg.statoFisico === 'Possibile Ansia/Blocco'
                      ? 'rgba(245, 158, 11, 0.14)'
                      : 'rgba(16, 185, 129, 0.12)',
                    border: msg.statoFisico === 'Possibile Ansia/Blocco'
                      ? '1px solid rgba(245, 158, 11, 0.35)'
                      : '1px solid rgba(16, 185, 129, 0.3)',
                    color: msg.statoFisico === 'Possibile Ansia/Blocco' ? '#fbbf24' : '#6ee7b7',
                    fontWeight: '500'
                  }}>
                    ⌨️ {msg.statoFisico}
                  </span>
                )}
              </div>
            )}
          </div>
        );
      })}
      <div ref={endRef} />
    </div>
  );
}
