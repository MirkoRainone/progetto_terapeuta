import { useState, useRef, useEffect } from 'react';

export default function ChatInput({ onSendMessage, disabled }) {
  const [inputText, setInputText] = useState('');
  const textareaRef = useRef(null);

  // Sensori comportamentali di digitazione
  const typingStartTime = useRef(null);
  const backspaceCount = useRef(0);
  const isPasted = useRef(false);

  // Auto-resize della textarea
  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 160)}px`;
    }
  }, [inputText]);

  const handleTextChange = (e) => {
    const text = e.target.value;
    setInputText(text);

    // Avvia il cronometro alla prima pressione
    if (!typingStartTime.current && text.length > 0) {
      typingStartTime.current = Date.now();
    }
    
    // Reset se il campo torna vuoto
    if (text.length === 0) {
      typingStartTime.current = null;
      backspaceCount.current = 0;
      isPasted.current = false;
    }
  };

  const handlePaste = () => {
    isPasted.current = true;
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    } else if (e.key === 'Backspace' || e.key === 'Delete') {
      backspaceCount.current += 1;
    }
  };

  const handleSend = () => {
    const trimmed = inputText.trim();
    if (!trimmed || disabled) return;

    const sendTime = Date.now();
    let durationSeconds = typingStartTime.current 
      ? (sendTime - typingStartTime.current) / 1000 
      : 1.0;

    // Se l'utente ha incollato del testo o la durata è irrealistica (<0.3s per frasi lunghe)
    if (isPasted.current || (trimmed.length > 20 && durationSeconds < 0.5)) {
      // Normalizziamo con una velocità di digitazione media naturale (~4-5 CPS)
      durationSeconds = Math.max(durationSeconds, trimmed.length / 4.5);
    }

    const cps = durationSeconds > 0 ? trimmed.length / durationSeconds : 0;

    onSendMessage(trimmed, {
      timestamp: sendTime,
      typingDuration: parseFloat(durationSeconds.toFixed(2)),
      numeroCorrezioni: backspaceCount.current,
      caratteriAlSecondo: parseFloat(Math.min(cps, 50.0).toFixed(2))
    });

    // Reset per il prossimo messaggio
    setInputText('');
    typingStartTime.current = null;
    backspaceCount.current = 0;
    isPasted.current = false;

    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  return (
    <div style={{
      padding: '16px 20px',
      borderTop: '1px solid #333',
      backgroundColor: '#1f1f23',
      display: 'flex',
      alignItems: 'flex-end',
      gap: '12px'
    }}>
      <textarea
        ref={textareaRef}
        rows={1}
        value={inputText}
        onChange={handleTextChange}
        onKeyDown={handleKeyDown}
        onPaste={handlePaste}
        disabled={disabled}
        placeholder={disabled ? "Attendi la risposta del terapeuta..." : "Scrivi qui i tuoi pensieri... (Invio per inviare, Shift+Invio per a capo)"}
        style={{
          flex: 1,
          padding: '12px 16px',
          borderRadius: '8px',
          border: '1px solid #3f3f46',
          backgroundColor: '#27272a',
          color: '#f4f4f5',
          fontSize: '15px',
          fontFamily: 'inherit',
          resize: 'none',
          outline: 'none',
          lineHeight: '1.4',
          maxHeight: '160px',
          boxSizing: 'border-box'
        }}
      />
      <button 
        type="button"
        onClick={handleSend}
        disabled={disabled || !inputText.trim()}
        style={{
          padding: '12px 20px',
          backgroundColor: (disabled || !inputText.trim()) ? '#3f3f46' : '#2563eb',
          color: '#fff',
          border: 'none',
          borderRadius: '8px',
          cursor: (disabled || !inputText.trim()) ? 'not-allowed' : 'pointer',
          fontSize: '15px',
          fontWeight: '600',
          transition: 'background-color 0.15s ease'
        }}
      >
        Invia
      </button>
    </div>
  );
}
