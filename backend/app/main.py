from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Tuple
import asyncio
import json
import os
import traceback
import numpy as np
try:
    import torch
except ImportError:
    torch = None

try:
    import joblib
except ImportError:
    joblib = None

import jwt

try:
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
except Exception:
    AutoTokenizer = None
    AutoModelForSequenceClassification = None
from fastapi import FastAPI, Depends, HTTPException, status, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.security import OAuth2PasswordBearer
from passlib.context import CryptContext
from sqlalchemy.orm import Session
import httpx
from dotenv import load_dotenv
import time
from collections import defaultdict

from app import models, schemas
from app.database import SessionLocal, engine, get_db
from app.middleware.security import SecurityHeadersMiddleware
import logging

# ---------------------------------------------------------
# LOGGING DI SICUREZZA
# ---------------------------------------------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
security_logger = logging.getLogger("security")

# ---------------------------------------------------------
# 1. CONFIGURAZIONE AMBIENTE E PATH ASSOLUTI
# ---------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

MODAL_ENDPOINT_URL = os.getenv("MODAL_ENDPOINT_URL", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
SECRET_KEY = os.getenv("SECRET_KEY", "chiave_segreta_sviluppo_predefinita_cambiala_in_produzione")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24

# Inizializzazione tabelle database
models.Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Backend Terapeuta AI - API Clinica",
    description="API FastAPI con modelli ML integrati (Random Forest comportamentale, BERT emozioni, Llama 3.1 su Modal)",
    version="1.0.0"
)

# Configurazione CORS universale e compatibile con Vercel
cors_env = os.getenv("CORS_ORIGINS", "")
raw_origins = [o.strip() for o in cors_env.split(",") if o.strip()]

default_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://localhost:8000",
    "https://progetto-terapeuta.vercel.app"
]

ALLOWED_ORIGINS = list(set([o for o in raw_origins if o != "*"] + default_origins))

# CORS configurato per consentire solo i domini di produzione e sviluppo
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,  # lista costruita sopra
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# Middleware per header di sicurezza HTTP (CSP, HSTS, X-Frame-Options, etc.)
app.add_middleware(SecurityHeadersMiddleware)

# Rate Limiter in-memory per prevenire abusi sulle API pubbliche
_richieste_per_ip = defaultdict(list)

def verifica_rate_limit(request: Request, max_richieste: int = 25, finestra_secondi: int = 60):
    client_ip = request.client.host if request.client else "127.0.0.1"
    ora = time.time()
    # Rimuove le richieste fuori dalla finestra temporale
    _richieste_per_ip[client_ip] = [t for t in _richieste_per_ip[client_ip] if ora - t < finestra_secondi]
    if len(_richieste_per_ip[client_ip]) >= max_richieste:
        security_logger.warning(f"RATE LIMIT SUPERATO | IP: {client_ip} | Richieste: {len(_richieste_per_ip[client_ip])}/{max_richieste}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Troppe richieste in breve tempo. Attendi prima di inviare un nuovo messaggio."
        )
    _richieste_per_ip[client_ip].append(ora)

# ---------------------------------------------------------
# 2. CONFIGURAZIONE SICUREZZA & JWT
# ---------------------------------------------------------
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

def calcola_hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verifica_password(password_in_chiaro: str, password_hash: str) -> bool:
    return pwd_context.verify(password_in_chiaro, password_hash)

def crea_token_accesso(data: dict) -> str:
    payload = data.copy()
    scadenza = datetime.now(timezone.utc) + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    payload.update({"exp": scadenza})
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def get_utente_corrente(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> models.Utente:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        utente_id = payload.get("sub")
        if utente_id is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token non valido")
        utente_id = int(utente_id)
    except jwt.PyJWTError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token scaduto o non valido")

    utente = db.query(models.Utente).filter(models.Utente.id == utente_id).first()
    if utente is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Utente non trovato")
    return utente

# ---------------------------------------------------------
# 3. CARICAMENTO MODELLI MACHINE LEARNING (CON PATH ASSOLUTI)
# ---------------------------------------------------------
RF_PATH = BASE_DIR / "modello_rf" / "modello_metadati.pkl"
try:
    if RF_PATH.exists() and joblib is not None:
        modello_rf = joblib.load(str(RF_PATH))
        print(">>> RANDOM FOREST CARICATO CON SUCCESSO <<<")
    else:
        modello_rf = None
        print(f"File Random Forest non trovato o joblib assente: {RF_PATH}")
except Exception as e:
    modello_rf = None
    print(f"Errore nel caricamento del Random Forest: {e}")

BERT_DIR = BASE_DIR / "modello_bert_classifier"
try:
    if BERT_DIR.exists() and AutoTokenizer is not None and AutoModelForSequenceClassification is not None:
        tokenizer = AutoTokenizer.from_pretrained(str(BERT_DIR), use_fast=True, local_files_only=True)
        modello_bert = AutoModelForSequenceClassification.from_pretrained(str(BERT_DIR), local_files_only=True)
        print(">>> MODELLO CLINICO BERT CARICATO CON SUCCESSO! <<<")
    else:
        modello_bert = None
        tokenizer = None
        print(f"Cartella modello BERT non trovata o transformers non disponibile: {BERT_DIR}")
except Exception as e:
    modello_bert = None
    tokenizer = None
    print(f"Errore nel caricamento del modello BERT: {e}")
    traceback.print_exc()

# ---------------------------------------------------------
# 4. FUNZIONI DI INFERENZA ML THREAD-SAFE (NON BLOCCANTI)
# ---------------------------------------------------------
def analizza_comportamento_sync(secondi: float, correzioni: int, cps: float) -> Tuple[str, float]:
    """Inferenzia CPU-bound con il modello Random Forest sui parametri di digitazione."""
    if modello_rf is None:
        return "Regolare", 0.0
    try:
        import pandas as pd
        # Limita valori anomali causati da copia-incolla
        durata_effettiva = max(secondi, 0.1)
        cps_effettivo = min(cps, 100.0) if cps > 0 else (1.0 / durata_effettiva)
        
        features = pd.DataFrame([{
            "secondi_digitazione": durata_effettiva,
            "numero_correzioni": max(correzioni, 0),
            "caratteri_al_secondo": cps_effettivo
        }])
        probabilita_ansia = float(modello_rf.predict_proba(features)[0][1])
        stato_fisico = "Possibile Ansia/Blocco" if probabilita_ansia > 0.75 else "Regolare"
        return stato_fisico, probabilita_ansia
    except Exception as e:
        print(f"Errore inferenza Random Forest: {e}")
        return "Regolare", 0.0

def analizza_emozione_testo_sync(testo: str) -> str:
    """Inferenzia CPU/GPU con BERT per la classificazione emotiva del testo in italiano.
    Se Torch non è disponibile, restituisce "Sconosciuta".
    """
    if modello_bert is None or tokenizer is None or not testo.strip() or torch is None:
        return "Sconosciuta"
    try:
        inputs = tokenizer(testo, return_tensors="pt", truncation=True, max_length=512)
        with torch.no_grad():
            outputs = modello_bert(**inputs)
        predicted_id = outputs.logits.argmax().item()
        return modello_bert.config.id2label.get(predicted_id, "Sconosciuta")
    except Exception as e:
        print(f"Errore inferenza BERT: {e}")
        return "Sconosciuta"
    """Inferenzia CPU/GPU con BERT per la classificazione emotiva del testo in italiano."""
    if modello_bert is None or tokenizer is None or not testo.strip():
        return "Sconosciuta"
    try:
        inputs = tokenizer(testo, return_tensors="pt", truncation=True, max_length=512)
        with torch.no_grad():
            outputs = modello_bert(**inputs)
        predicted_id = outputs.logits.argmax().item()
        return modello_bert.config.id2label.get(predicted_id, "Sconosciuta")
    except Exception as e:
        print(f"Errore inferenza BERT: {e}")
        return "Sconosciuta"

# Parole chiave per rilevamento crisi acute
CRISI_KEYWORDS = [
    "suicid", "uccidermi", "farla finita", "ammazzarmi", "togliermi la vita",
    "non voglio più vivere", "tagliarmi", "autolesion"
]

def rileva_crisi_acuta(testo: str) -> bool:
    testo_lower = testo.lower()
    return any(k in testo_lower for k in CRISI_KEYWORDS)

# ---------------------------------------------------------
# 5. ENDPOINT DI HEALTH E DIAGNOSTICA
# ---------------------------------------------------------
@app.get("/health")
def health_check():
    return {
        "status": "online",
        "database": "connected",
        "random_forest_attivo": modello_rf is not None,
        "bert_attivo": modello_bert is not None,
        "modal_endpoint_configurato": bool(MODAL_ENDPOINT_URL)
    }

# ---------------------------------------------------------
# 6. ENDPOINT AUTENTICAZIONE & UTENTI
# ---------------------------------------------------------
@app.post("/registrazione", response_model=schemas.UtenteResponse, status_code=status.HTTP_201_CREATED)
def registrazione(utente_in: schemas.UtenteRegistrazione, db: Session = Depends(get_db)):
    utente_esistente = db.query(models.Utente).filter(models.Utente.email == utente_in.email).first()
    if utente_esistente:
        raise HTTPException(status_code=400, detail="Email già registrata")

    hash_pwd = calcola_hash_password(utente_in.password)
    nuovo_utente = models.Utente(
        nome=utente_in.nome,
        email=utente_in.email,
        password_hash=hash_pwd,
        eta=utente_in.eta,
        genere=utente_in.genere,
        note_cliniche=utente_in.note_cliniche
    )
    db.add(nuovo_utente)
    db.commit()
    db.refresh(nuovo_utente)
    return nuovo_utente

@app.post("/login", response_model=schemas.TokenResponse)
def login(credenziali: schemas.UtenteLogin, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    utente = db.query(models.Utente).filter(models.Utente.email == credenziali.email).first()
    if not utente or not verifica_password(credenziali.password, utente.password_hash):
        security_logger.warning(f"LOGIN FALLITO | IP: {client_ip} | Email: {credenziali.email}")
        raise HTTPException(status_code=400, detail="Email o password errati")

    security_logger.info(f"LOGIN OK | IP: {client_ip} | Utente ID: {utente.id} | Email: {credenziali.email}")
    access_token = crea_token_accesso(data={"sub": str(utente.id)})
    return {"access_token": access_token, "token_type": "bearer"}

@app.get("/utenti/me", response_model=schemas.UtenteResponse)
def leggi_profilo_corrente(utente_corrente: models.Utente = Depends(get_utente_corrente)):
    return utente_corrente

# ---------------------------------------------------------
# 7. ENDPOINT GESTIONE SESSIONI CHAT
# ---------------------------------------------------------
@app.post("/sessioni", response_model=schemas.SessioneResponse, status_code=status.HTTP_201_CREATED)
def crea_sessione(
    sessione: schemas.SessioneCreate, 
    utente_corrente: models.Utente = Depends(get_utente_corrente), 
    db: Session = Depends(get_db)
):
    titolo = sessione.titolo or f"Sessione {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    nuova_sessione = models.Sessione(utente_id=utente_corrente.id, titolo=titolo)
    db.add(nuova_sessione)
    db.commit()
    db.refresh(nuova_sessione)
    return nuova_sessione

@app.get("/sessioni", response_model=List[schemas.SessioneResponse])
def lista_sessioni_utente(
    utente_corrente: models.Utente = Depends(get_utente_corrente), 
    db: Session = Depends(get_db)
):
    return (
        db.query(models.Sessione)
        .filter(models.Sessione.utente_id == utente_corrente.id)
        .order_by(models.Sessione.id.desc())
        .all()
    )

@app.delete("/sessioni/{sessione_id}", status_code=status.HTTP_204_NO_CONTENT)
def elimina_sessione(
    sessione_id: int,
    utente_corrente: models.Utente = Depends(get_utente_corrente),
    db: Session = Depends(get_db)
):
    sessione = db.query(models.Sessione).filter(
        models.Sessione.id == sessione_id,
        models.Sessione.utente_id == utente_corrente.id
    ).first()
    if not sessione:
        raise HTTPException(status_code=404, detail="Sessione non trovata")
    
    db.delete(sessione)
    db.commit()
    return None

# ---------------------------------------------------------
# 8. ENDPOINT CREDITI & MODELLI
# ---------------------------------------------------------
@app.get("/crediti", response_model=schemas.StatoCreditiResponse)
def leggi_stato_crediti(
    utente_corrente: models.Utente = Depends(get_utente_corrente), 
    db: Session = Depends(get_db)
):
    crediti_usati = db.query(models.Messaggio).filter(
        models.Messaggio.utente_id == utente_corrente.id,
        models.Messaggio.modello_usato == "modal"
    ).count()
    crediti_rimasti = max(0, 3 - crediti_usati)
    return {
        "crediti_modal_totali": 3,
        "crediti_modal_usati": crediti_usati,
        "crediti_modal_rimasti": crediti_rimasti,
        "groq_configurato": bool(GROQ_API_KEY),
        "modal_configurato": bool(MODAL_ENDPOINT_URL),
        "groq_model_name": GROQ_MODEL
    }

# ---------------------------------------------------------
# 9. ENDPOINT PRINCIPALE CHAT (ROUTING DUAL-MODEL + STREAMING)
# ---------------------------------------------------------
@app.post("/chat")
async def chat_endpoint(
    dati: schemas.PacchettoMessaggio, 
    request: Request,
    utente_corrente: models.Utente = Depends(get_utente_corrente),
    db: Session = Depends(get_db)
):
    verifica_rate_limit(request, max_richieste=20, finestra_secondi=60)
    # 1. Verifica appartenenza sessione
    sessione = db.query(models.Sessione).filter(
        models.Sessione.id == dati.sessione_id, 
        models.Sessione.utente_id == utente_corrente.id
    ).first()
    
    if not sessione:
        raise HTTPException(status_code=404, detail="Sessione non trovata o non valida per l'utente")

    # 2. Controllo crediti e scelta del provider (Modal vs Groq)
    crediti_usati = db.query(models.Messaggio).filter(
        models.Messaggio.utente_id == utente_corrente.id,
        models.Messaggio.modello_usato == "modal"
    ).count()
    crediti_rimasti = max(0, 3 - crediti_usati)

    richiesto = (dati.modello_richiesto or "modal").lower()
    provider_effettivo = richiesto
    avviso_sistema = ""

    if richiesto == "modal":
        if crediti_rimasti <= 0:
            provider_effettivo = "groq"
            avviso_sistema = "[Nota: Hai utilizzato i 3 messaggi gratuiti del modello Fine-Tuned. Risposta generata con Qwen 27B tramite Groq]\n\n"
        elif not MODAL_ENDPOINT_URL and GROQ_API_KEY:
            provider_effettivo = "groq"
            avviso_sistema = "[Nota: Endpoint GPU Modal non configurato. Risposta generata con Qwen 27B tramite Groq]\n\n"

    # 3. Esecuzione modelli ML locali su thread separati
    stato_fisico, probabilita_ansia = await asyncio.to_thread(
        analizza_comportamento_sync,
        dati.secondi_digitazione,
        dati.numero_correzioni,
        dati.caratteri_al_secondo
    )
    
    emozione_ita = await asyncio.to_thread(
        analizza_emozione_testo_sync,
        dati.testo_messaggio
    )

    # 4. Controllo sicurezza clinica per crisi acute
    in_crisi = rileva_crisi_acuta(dati.testo_messaggio)

    # 5. Recupero Memoria Conversazionale (Ultimi 6 messaggi)
    messaggi_storico = (
        db.query(models.Messaggio)
        .filter(models.Messaggio.sessione_id == dati.sessione_id)
        .order_by(models.Messaggio.id.desc())
        .limit(6)
        .all()
    )
    messaggi_storico.reverse()

    # 6. Costruzione del System Prompt clinico con Guardrails di Dominio
    system_prompt = (
        "Sei Terapeuta AI, un assistente empatico dedicato ESCLUSIVAMENTE al supporto psicologico, emotivo e al benessere personale.\n\n"
        "REGOLA FONDAMENTALE DI DELIMITAZIONE DEL RUOLO:\n"
        "- Sei uno spazio di ascolto terapeutico: NON sei un assistente generalista, né un'enciclopedia, né un motore di ricerca.\n"
        "- Se l'utente ti fa domande estranee al benessere emotivo o psicologico (es. botanica, giardinaggio, ricette, curiosità storiche, codice, calcoli, meteo, compiti generali come 'come piantare un albero'), NON rispondere alla domanda pratica. "
        "Spiega con gentilezza, calore e fermezza che come Terapeuta AI ti occupi solo di ascolto emotivo e benessere psicologico, non di argomenti pratici o enciclopedici, e chiedigli con delicatezza se desidera invece condividere come si sente o cosa sta vivendo oggi.\n\n"
        f"Dall'analisi dell'ultimo messaggio è emerso uno stato emotivo di: '{emozione_ita}', "
        f"mentre l'analisi comportamentale della digitazione indica: '{stato_fisico}'. "
        "Calibra il tono mostrando accoglienza e validazione emotiva. Non menzionare i dati tecnici o metriche all'utente. "
        "Rispondi in italiano in modo chiaro, naturale e sintetico, assicurandoti di completare sempre tutte le frasi e i pensieri prima di terminare."
    )

    if in_crisi:
        system_prompt += (
            " IMPORTANTE: L'utente manifesta pensieri di sofferenza acuta o crisi personale. "
            "Rispondi con calore e accoglienza, ma ricorda espressamente che non sostituisci un pronto soccorso o un professionista umano, "
            "e invita a contattare immediatamente il Telefono Amico Italia (02 2327 2327) o il Numero Unico di Emergenza (112)."
        )

    history_payload = []
    for msg in messaggi_storico:
        history_payload.append({"role": "user", "content": msg.testo_utente})
        history_payload.append({"role": "assistant", "content": msg.risposta_ai})

    meta = dict(
        sessione_id=dati.sessione_id,
        utente_id=utente_corrente.id,
        testo_utente=dati.testo_messaggio,
        stato_fisico=stato_fisico,
        probabilita_ansia=probabilita_ansia,
        emozione_rilevata=emozione_ita,
        secondi_digitazione=dati.secondi_digitazione,
        numero_correzioni=dati.numero_correzioni,
        caratteri_al_secondo=dati.caratteri_al_secondo,
        modello_usato=provider_effettivo
    )

    # 7. Generazione Streaming SSE unificata
    async def stream():
        tokens = []
        chiamata_riuscita = False

        if avviso_sistema:
            tokens.append(avviso_sistema)
            yield f"data: {json.dumps({'token': avviso_sistema})}\n\n"

        try:
            if provider_effettivo == "groq":
                if not GROQ_API_KEY:
                    fallback = "Nota: GROQ_API_KEY non è configurata nel file .env per usare Qwen 27B."
                    tokens.append(fallback)
                    yield f"data: {json.dumps({'token': fallback})}\n\n"
                else:
                    groq_messages = [{"role": "system", "content": system_prompt}]
                    groq_messages.extend(history_payload)
                    groq_messages.append({"role": "user", "content": dati.testo_messaggio})

                    groq_payload = {
                        "model": GROQ_MODEL,
                        "messages": groq_messages,
                        "temperature": 0.7,
                        "max_tokens": 1500,
                        "stream": True
                    }

                    timeout = httpx.Timeout(60.0, connect=15.0)
                    async with httpx.AsyncClient(timeout=timeout) as client:
                        async with client.stream(
                            "POST",
                            "https://api.groq.com/openai/v1/chat/completions",
                            headers={
                                "Authorization": f"Bearer {GROQ_API_KEY}",
                                "Content-Type": "application/json"
                            },
                            json=groq_payload
                        ) as r:
                            r.raise_for_status()
                            async for line in r.aiter_lines():
                                if not line.startswith("data: "):
                                    continue
                                line_data = line[6:].strip()
                                if line_data == "[DONE]":
                                    break
                                chunk = json.loads(line_data)
                                delta = chunk.get("choices", [{}])[0].get("delta", {}).get("content")
                                if delta:
                                    tokens.append(delta)
                                    yield f"data: {json.dumps({'token': delta})}\n\n"
                            chiamata_riuscita = True

            else:
                # Chiamata all'endpoint GPU di Modal
                if not MODAL_ENDPOINT_URL:
                    fallback = "Nota: L'endpoint remoto Modal LLM non è configurato nel file .env (MODAL_ENDPOINT_URL)."
                    tokens.append(fallback)
                    yield f"data: {json.dumps({'token': fallback})}\n\n"
                else:
                    modal_payload = {
                        "system_prompt": system_prompt,
                        "messages_history": history_payload,
                        "user_message": dati.testo_messaggio
                    }
                    timeout = httpx.Timeout(180.0, connect=30.0)
                    async with httpx.AsyncClient(timeout=timeout) as client:
                        async with client.stream("POST", MODAL_ENDPOINT_URL, json=modal_payload) as r:
                            r.raise_for_status()
                            async for line in r.aiter_lines():
                                if not line.startswith("data: "):
                                    continue
                                data = line[6:]
                                if data == "[DONE]":
                                    break
                                token = json.loads(data).get("token", "")
                                if token:
                                    tokens.append(token)
                                    yield f"data: {json.dumps({'token': token})}\n\n"
                            chiamata_riuscita = True

        except Exception as e:
            print(f"Errore chiamata LLM ({provider_effettivo}): {e}")
            if not tokens or (len(tokens) == 1 and avviso_sistema):
                fallback = f"Mi dispiace, si è verificata una difficoltà di connessione con il servizio {provider_effettivo.upper()}. Riprova tra poco."
                tokens.append(fallback)
                yield f"data: {json.dumps({'token': fallback})}\n\n"
        finally:
            risposta_ai = "".join(tokens)
            if risposta_ai and chiamata_riuscita:
                try:
                    with SessionLocal() as db_save:
                        db_save.add(models.Messaggio(risposta_ai=risposta_ai, **meta))
                        db_save.commit()
                except Exception as db_err:
                    print(f"Errore salvataggio messaggio su DB: {db_err}")
        
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

# ---------------------------------------------------------
# 9. CRONOLOGIA E ANALITICA CLINICA
# ---------------------------------------------------------
@app.get("/sessioni/{sessione_id}/messaggi", response_model=List[schemas.MessaggioResponse])
def leggi_cronologia_sessione(
    sessione_id: int, 
    utente_corrente: models.Utente = Depends(get_utente_corrente), 
    db: Session = Depends(get_db)
):
    sessione = db.query(models.Sessione).filter(
        models.Sessione.id == sessione_id, 
        models.Sessione.utente_id == utente_corrente.id
    ).first()
    if not sessione:
        raise HTTPException(status_code=404, detail="Sessione non trovata")

    return (
        db.query(models.Messaggio)
        .filter(models.Messaggio.sessione_id == sessione_id)
        .order_by(models.Messaggio.id.asc())
        .all()
    )

@app.get("/analytics", response_model=schemas.TrendEmotivoUtente)
def calcola_analytics_utente(
    utente_corrente: models.Utente = Depends(get_utente_corrente), 
    db: Session = Depends(get_db)
):
    messaggi = db.query(models.Messaggio).filter(models.Messaggio.utente_id == utente_corrente.id).all()
    if not messaggi:
        return {"totale_messaggi": 0, "percentuale_ansia": 0.0, "emozione_prevalente": "Nessun dato"}

    totale = len(messaggi)
    messaggi_ansia = sum(1 for m in messaggi if m.stato_fisico == "Possibile Ansia/Blocco")
    emozioni = [m.emozione_rilevata for m in messaggi if m.emozione_rilevata and m.emozione_rilevata != "Sconosciuta"]
    
    if emozioni:
        emozione_prevalente = max(set(emozioni), key=emozioni.count)
    else:
        emozione_prevalente = "In definizione"

    return {
        "totale_messaggi": totale,
        "percentuale_ansia": round((messaggi_ansia / totale) * 100, 2),
        "emozione_prevalente": emozione_prevalente
    }
