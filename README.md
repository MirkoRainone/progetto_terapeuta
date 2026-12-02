# Terapeuta AI - Piattaforma di Supporto Emotivo Multimodale

Applicazione full-stack per il supporto al benessere psicologico che unisce modelli di machine learning comportamentali, analisi testuale delle emozioni e modelli linguistici avanzati (LLM) con routing intelligente e guardrail clinici di sicurezza.

[![Live Demo](https://img.shields.io/badge/Demo%20Live-progetto--terapeuta.vercel.app-brightgreen?style=for-the-badge&logo=vercel)](https://progetto-terapeuta.vercel.app)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20%2B%20Docker-blue?style=for-the-badge&logo=fastapi)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/Frontend-React%20%2B%20Vite-61DAFB?style=for-the-badge&logo=react)](https://react.dev)

---

## 🌟 Prova Subito la Demo Online
👉 **[Accedi alla Web App Live](https://progetto-terapeuta.vercel.app)**
1. Clicca sul pulsante **"Compila con Account Demo Recruiter"**.
2. Clicca su **"Accedi"** per entrare direttamente nello spazio di ascolto.
3. *(Nota tecnica: Essendo ospitato su tier cloud gratuito, il backend potrebbe richiedere ~30 secondi per il risveglio iniziale al primo accesso).*

---

## 🏛️ Architettura di Sistema

Il sistema elabora ogni interazione su tre livelli coordinati:

```
[Utente] 
   │ (Digitazione: tempi, correzioni, CPS) + Testo
   ▼
[Frontend React + Vite]
   │ HTTP POST /chat (Streaming SSE)
   ▼
[Backend FastAPI]
   ├── 1. Classificatore Comportamentale (Random Forest) -> Stima tensione/esitazione
   ├── 2. Classificatore Emotivo (BERT Italiano) -> 6 macro-categorie emotive
   ├── 3. Guardrail Clinico -> Rilevamento automatico crisi acute (112 / Telefono Amico)
   └── 4. Router Tri-Modal (LLM & Agentic RAG):
          ├── Tier Prova (3 msg): Llama 3.1 8B LoRA Fine-Tuned (Modal GPU Serverless)
          ├── Tier Illimitato: Google Gemini 2.5 Flash (Google AI Studio)
          └── Agente Clinico RAG: Tool Calling su Gemini 2.5 Flash + Knowledge Base CBT + Memoria Episodica & Note Persistenti
```

---

## 🚀 Avvio Rapido con Docker

L'intero stack (Frontend + Backend) può essere avviato in locale con un singolo comando:

```bash
docker compose up --build
```

- **Frontend Web**: `http://localhost:5173`
- **Backend API & Swagger Docs**: `http://localhost:8000/docs`
- **Health Check**: `http://localhost:8000/health`

---

## 🔑 Accesso Demo per Recruiter

Il database include già un account dimostrativo con sessioni storiche e metriche pre-caricate:

- **Email**: `demo@terapeuta.it`
- **Password**: `Password123!`
- *(In alternativa, nella schermata di login è presente il pulsante rapido per la compilazione automatica in 1 clic)*

---

## 🧠 Modelli di Machine Learning Integrati

1. **Analisi Dinamica della Digitazione (Random Forest)**:
   - Features analizzate: durata digitazione, numero correzioni (backspace), caratteri al secondo (CPS).
   - Obiettivo: Rilevare esitazioni prolungate o stati di possibile blocco/ansia durante la scrittura.
2. **Classificazione Emotiva del Testo (BERT Italiano)**:
   - Modello fine-tuned per mappare il testo in 6 polarità cliniche: *Ansia/Paura, Tristezza/Sconforto, Rabbia/Frustrazione, Vergogna/Senso di Colpa, Serenità/Fiducia, Affetto/Connessione*.
3. **Router Tri-Modal & Agentic RAG**:
   - **Modal GPU**: Modello Llama 3.1 8B fine-tuned con Unsloth e LoRA, quantizzato in formato GGUF e servito in streaming.
   - **Google Gemini 2.5 Flash**: Modello principale (`gemini-2.5-flash`) tramite Google AI Studio per conversazioni in italiano naturale, bassa latenza e aderenza clinica.
   - **Agente Clinico (Agentic RAG)**: Orchestratore con native Tool Calling (max 3 step) e retrieval TF-IDF multi-tenant che consulta una Knowledge Base CBT strutturata (`protocolli_clinici.json`), ricerca sedute passate dell'utente (`search_past_sessions`), aggiorna le note cliniche persistenti (`update_clinical_notes`) e legge i trend emotivi (`get_emotional_trend`), mostrando i badge live dei tool usati in chat.
4. **Guardrail di Sicurezza e Delimitazione del Dominio**:
   - **Rilevamento Crisi Acute**: Intercettazione automatica di intenti autolesivi o di emergenza con deviazione immediata verso i contatti di soccorso (112 e Telefono Amico).
   - **Domain Boundaries**: Rifiuto empatico e professionale delle richieste off-topic (botanica, codice, nozionismo enciclopedico) per preservare l'integrità e l'autorevolezza del ruolo terapeutico.

---

## 🌐 Deploy in Cloud (Accessibile Pubblicamente)

L’applicazione è già stata distribuita e funzionante:

- **Backend** su Render: https://progetto-terapeuta.onrender.com
- **Frontend** su Vercel: https://progetto-terapeuta.vercel.app

### Come usare la Web App

1. Apri il link del frontend sopra in un browser.
2. Clicca su **“Compila con Account Demo Recruiter”** o scegli **Login**.
3. Inserisci le credenziali demo (email: `demo@terapeuta.it`, password: `Password123!`).
4. Una volta autenticato, inizia a scrivere nella chat. Il bot risponderà con focus terapeutico e rifiuterà domande off‑topic secondo il guard‑rail di dominio.

> **Nota**: il backend su Render può impiegare qualche secondo per il “wake‑up” al primo accesso; attendi il caricamento della risposta.

---

## 🔒 Sicurezza dell'Applicazione

L'applicazione implementa diversi livelli di protezione:

| Misura | Dettaglio |
|--------|-----------|
| **CORS Ristretto** | Solo i domini autorizzati (produzione Vercel + localhost di sviluppo) possono comunicare con le API. Nessun wildcard `*` in produzione. |
| **Header HTTP di Sicurezza** | Middleware dedicato che inietta in ogni risposta: `Content-Security-Policy` (CSP), `Strict-Transport-Security` (HSTS con 1 anno di cache), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`. |
| **Rate Limiting** | Limite globale di 25 richieste/minuto per IP su tutti gli endpoint pubblici, per mitigare attacchi brute-force e DDoS. |
| **Hashing Password** | Le password sono hashate con **bcrypt** (`passlib`) e mai salvate in chiaro. |
| **Autenticazione JWT** | Token firmati con chiave segreta (`HS256`), scadenza configurabile (default 24h). |
| **Logging di Sicurezza** | Ogni login riuscito, fallito e ogni superamento del rate-limit viene registrato con IP, timestamp e dettagli dell'evento. |
| **HTTPS** | Comunicazione cifrata end-to-end fornita nativamente da Render (backend) e Vercel (frontend), con header HSTS attivo. |
| **Guardrail Clinici** | Rilevamento automatico di intenti autolesivi con deviazione verso contatti di emergenza (112, Telefono Amico). |
| **Domain Boundaries** | Rifiuto empatico delle richieste off-topic per preservare l'integrità del ruolo terapeutico. |
| **Scansione Docker (CI)** | Il workflow GitHub Actions include **Trivy** per individuare vulnerabilità CRITICAL e HIGH nell'immagine Docker ad ogni push. |
| **Gestione Segreti** | Variabili sensibili (`DATABASE_URL`, `GEMINI_API_KEY`, `SECRET_KEY`) gestite esclusivamente tramite variabili d'ambiente del provider cloud, mai committate nel repository. |

---

## ⚠️ Avvertenza Deontologica e Medica

Terapeuta AI è un prototipo di ricerca accademica e sviluppo software per portfolio. **Non è un dispositivo medico** e non fornisce diagnosi né sostituisce una terapia o consulto psicologico professionale. In situazioni di emergenza sanitaria o personale, rivolgersi tempestivamente al Numero Unico di Emergenza **112** o al Telefono Amico Italia (**02 2327 2327**).
