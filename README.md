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
   └── 4. Router Dual-Model (LLM):
          ├── Tier Prova (3 msg): Llama 3.1 8B LoRA Fine-Tuned (Modal GPU Serverless)
          └── Tier Illimitato: Qwen 27B (Groq LPU ultra-rapido)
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
3. **Router Dual-Model**:
   - **Modal GPU**: Modello Llama 3.1 8B fine-tuned con Unsloth e LoRA, quantizzato in formato GGUF e servito in streaming.
   - **Groq LPU**: Modello Qwen 27B (`qwen/qwen3.8-27b`) per risposte ad altissima velocità e disponibilità continua.
4. **Guardrail di Sicurezza e Delimitazione del Dominio**:
   - **Rilevamento Crisi Acute**: Intercettazione automatica di intenti autolesivi o di emergenza con deviazione immediata verso i contatti di soccorso (112 e Telefono Amico).
   - **Domain Boundaries**: Rifiuto empatico e professionale delle richieste off-topic (botanica, codice, nozionismo enciclopedico) per preservare l'integrità e l'autorevolezza del ruolo terapeutico.

---

## 🌐 Deploy in Cloud (Accessibile Pubblicamente)

Per rendere l'applicazione accessibile tramite URL pubblico (es. per CV o portfolio), l'architettura è predisposta per:

1. **Database PostgreSQL**: [Supabase](https://supabase.com) (piano gratuito)
   - Crea un progetto e copia la connection string URI (`postgresql://postgres:...@db...supabase.co:5432/postgres`).
2. **Backend**: [Render](https://render.com) (Web Service Docker)
   - Collega il repo GitHub, seleziona Docker e inserisci le variabili d'ambiente:
     - `DATABASE_URL`: URI di Supabase
     - `MODAL_ENDPOINT_URL`: tuo endpoint GPU Modal
     - `GROQ_API_KEY`: tua chiave API Groq
     - `CORS_ORIGINS`: dominio del frontend (es. `https://terapeuta-ai.vercel.app`)
3. **Frontend**: [Vercel](https://vercel.com) (Deploy React in 1 click)
   - Collega il repository, seleziona la root folder `frontend` e imposta:
     - `VITE_API_URL`: URL del backend su Render (es. `https://terapeuta-api.onrender.com`)

---

## ⚠️ Avvertenza Deontologica e Medica

Terapeuta AI è un prototipo di ricerca accademica e sviluppo software per portfolio. **Non è un dispositivo medico** e non fornisce diagnosi né sostituisce una terapia o consulto psicologico professionale. In situazioni di emergenza sanitaria o personale, rivolgersi tempestivamente al Numero Unico di Emergenza **112** o al Telefono Amico Italia (**02 2327 2327**).
