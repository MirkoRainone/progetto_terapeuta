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
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 140)}px`;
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

  const canSend = !disabled && Boolean(inputText.trim());

  return (
    <div className="chat-input-bar">
      <div style={{
        display: 'flex',
        alignItems: 'flex-end',
        gap: '10px',
        padding: '6px 6px 6px 14px',
        borderRadius: '22px',
        border: '1px solid #cfe0d6',
        backgroundColor: '#f6faf7',
        boxShadow: 'inset 0 1px 2px rgba(30, 58, 47, 0.03)'
      }}>
        <textarea
          ref={textareaRef}
          rows={1}
          value={inputText}
          onChange={handleTextChange}
          onKeyDown={handleKeyDown}
          onPaste={handlePaste}
          disabled={disabled}
          placeholder={disabled ? 'Terapeuta AI sta rispondendo...' : 'Scrivi qui come ti senti...'}
          style={{
            flex: 1,
            padding: '8px 2px',
            border: 'none',
            backgroundColor: 'transparent',
            color: '#1e2d28',
            fontSize: '16px',
            fontFamily: 'inherit',
            resize: 'none',
            outline: 'none',
            lineHeight: '1.45',
            maxHeight: '140px',
            boxSizing: 'border-box'
          }}
        />
        <button
          type="button"
          onClick={handleSend}
          disabled={!canSend}
          aria-label="Invia messaggio"
          title="Invia messaggio"
          style={{
            minWidth: '44px',
            height: '44px',
            padding: '0 14px',
            backgroundColor: canSend ? '#2e6f5e' : '#cbd8d1',
            color: '#ffffff',
            border: 'none',
            borderRadius: '18px',
            cursor: canSend ? 'pointer' : 'not-allowed',
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '6px',
            fontSize: '14px',
            fontWeight: '600',
            transition: 'background-color 0.15s ease, transform 0.1s ease',
            flexShrink: 0
          }}
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
            <line x1="12" y1="19" x2="12" y2="5" />
            <polyline points="5 12 12 5 19 12" />
          </svg>
        </button>
      </div>
    </div>
  );
}
