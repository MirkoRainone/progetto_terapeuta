from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Set, Tuple
import asyncio
import hashlib
import os
import uuid

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import func, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import models, schemas
from app.core.security import (
    calcola_hash_password,
    crea_token_accesso,
    get_client_ip,
    get_utente_corrente,
    reset_rate_limiter,
    security_logger,
    verifica_password,
    verifica_rate_limit,
)
from app.database import SessionLocal, engine, get_db
from app.middleware.security import SecurityHeadersMiddleware
from app.services.agent_service import esegui_agente_stream_sse
from app.services.llm_service import costruisci_system_prompt, genera_stream_sse
from app.services import ml_service
from app.services.ml_service import (
    analizza_comportamento_sync,
    analizza_emozione_testo_sync,
    rileva_crisi_acuta,
)

# ---------------------------------------------------------
# 1. CONFIGURAZIONE AMBIENTE E APPLICAZIONE
# ---------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

MODAL_ENDPOINT_URL = os.getenv("MODAL_ENDPOINT_URL", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
_raw_gemini_model = (os.getenv("GEMINI_MODEL") or "gemini-3.8-flash").strip()
if _raw_gemini_model in ("", "gemini-2.5-flash"):
    _raw_gemini_model = "gemini-3.8-flash"
GEMINI_MODEL = _raw_gemini_model
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")

try:
    models.Base.metadata.create_all(bind=engine)
except Exception as db_init_err:
    security_logger.error(
        f"AVVIO SENZA DB (database in pausa o non raggiungibile): {db_init_err}"
    )

app = FastAPI(
    title="Backend Terapeuta AI - API Clinica",
    description="API FastAPI con modelli ML integrati (Random Forest comportamentale, classificatore emotivo, dual-model LLM)",
    version="1.1.0",
)

# Configurazione CORS restrittiva per produzione + ambiente locale
cors_env = os.getenv("CORS_ORIGINS", "")
raw_origins = [o.strip() for o in cors_env.split(",") if o.strip()]

default_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://localhost:8000",
    "https://progetto-terapeuta.vercel.app",
]

ALLOWED_ORIGINS = list(set([o for o in raw_origins if o != "*"] + default_origins))

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=r"^https://progetto-terapeuta(?:-[a-z0-9-]+)?\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# Middleware per header HTTP di sicurezza (CSP, HSTS, X-Frame-Options, etc.)
app.add_middleware(SecurityHeadersMiddleware)


# ---------------------------------------------------------
# 2. ENDPOINT DI HEALTH E DIAGNOSTICA (COMPATIBILE UPTIMEROBOT GET/HEAD + KEEP-ALIVE DB)
# ---------------------------------------------------------
@app.api_route("/health", methods=["GET", "HEAD"])
def health_check():
    db_status = "connected"
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception as db_err:
        db_status = "disconnected"
        security_logger.warning(f"HEALTH CHECK DB NON RAGGIUNGIBILE: {db_err}")

    return {
        "status": "online",
        "database": db_status,
        "random_forest_attivo": ml_service.modello_rf is not None,
        "bert_attivo": ml_service.bert_o_nlp_attivo,
        "modelli_in_caricamento": not ml_service.modelli_pronti(),
        "classificatore_emotivo_tipo": (
            "bert"
            if ml_service.modello_bert is not None
            else ("nlp_tfidf" if ml_service.modello_nlp_fallback is not None else "none")
        ),
        "modal_endpoint_configurato": bool(MODAL_ENDPOINT_URL),
        "gemini_configurato": bool(GEMINI_API_KEY),
        "gemini_model": GEMINI_MODEL,
    }


@app.exception_handler(OperationalError)
async def db_operational_error_handler(request: Request, exc: OperationalError):
    from fastapi.responses import JSONResponse

    security_logger.error(f"ERRORE CONNESSIONE DATABASE: {exc}")
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Database cloud non raggiungibile (verifica che il progetto Supabase non sia in pausa)."
        },
    )


# ---------------------------------------------------------
# 3. ENDPOINT AUTENTICAZIONE & UTENTI
# ---------------------------------------------------------
@app.post("/registrazione", response_model=schemas.UtenteResponse, status_code=status.HTTP_201_CREATED)
def registrazione(
    utente_in: schemas.UtenteRegistrazione,
    request: Request,
    db: Session = Depends(get_db),
):
    verifica_rate_limit(request, max_richieste=10, finestra_secondi=60, scope="registrazione")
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
        note_cliniche=utente_in.note_cliniche,
    )
    db.add(nuovo_utente)
    db.commit()
    db.refresh(nuovo_utente)
    security_logger.info(
        f"REGISTRAZIONE OK | IP: {get_client_ip(request)} | Utente ID: {nuovo_utente.id}"
    )
    return nuovo_utente


DEMO_EMAIL = "demo@terapeuta.it"
EPHEMERAL_DEMO_PREFIX = "demo+"
EPHEMERAL_DEMO_DOMAIN = "@demo.terapeuta.it"


def is_ephemeral_demo_email(email: Optional[str]) -> bool:
    if not email:
        return False
    email_lower = email.lower()
    return email_lower.startswith(EPHEMERAL_DEMO_PREFIX) and email_lower.endswith(EPHEMERAL_DEMO_DOMAIN)


def elimina_utente_demo_effimero(db: Session, utente_id: int) -> None:
    db.query(models.Messaggio).filter(
        models.Messaggio.utente_id == utente_id
    ).delete(synchronize_session=False)
    db.query(models.Sessione).filter(
        models.Sessione.utente_id == utente_id
    ).delete(synchronize_session=False)
    db.query(models.Utente).filter(
        models.Utente.id == utente_id
    ).delete(synchronize_session=False)


def pulisci_demo_scaduti(db: Session) -> None:
    cutoff = models.get_utc_now() - timedelta(hours=24)
    scaduti = (
        db.query(models.Utente.id)
        .filter(
            models.Utente.email.like(f"{EPHEMERAL_DEMO_PREFIX}%{EPHEMERAL_DEMO_DOMAIN}"),
            models.Utente.created_at < cutoff,
        )
        .all()
    )
    for (uid,) in scaduti:
        elimina_utente_demo_effimero(db, uid)
    if scaduti:
        db.commit()


_verified_pwd_cache: Set[Tuple[str, str]] = set()


def verifica_password_veloce(password_in_chiaro: str, password_hash: str) -> bool:
    """Cache in-memory post-bcrypt per ridurre il carico CPU (0.1 vCPU su Render Free)."""
    pwd_sha = hashlib.sha256(password_in_chiaro.encode("utf-8")).hexdigest()
    chiave = (password_hash, pwd_sha)
    if chiave in _verified_pwd_cache:
        return True
    if verifica_password(password_in_chiaro, password_hash):
        if len(_verified_pwd_cache) > 1000:
            _verified_pwd_cache.clear()
        _verified_pwd_cache.add(chiave)
        return True
    return False


def pulisci_demo_scaduti_bg() -> None:
    try:
        with SessionLocal() as db_bg:
            pulisci_demo_scaduti(db_bg)
    except Exception as cleanup_err:
        security_logger.warning(f"PULIZIA DEMO SCADUTI FALLITA: {cleanup_err}")


@app.post("/login", response_model=schemas.TokenResponse)
def login(
    credenziali: schemas.UtenteLogin,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    verifica_rate_limit(request, max_richieste=15, finestra_secondi=60, scope="login")
    client_ip = get_client_ip(request)
    utente = db.query(models.Utente).filter(models.Utente.email == credenziali.email).first()
    if not utente or not verifica_password_veloce(credenziali.password, utente.password_hash):
        security_logger.warning(f"LOGIN FALLITO | IP: {client_ip} | Email: {credenziali.email}")
        raise HTTPException(status_code=400, detail="Email o password errati")

    if utente.email and utente.email.lower() == DEMO_EMAIL:
        email_effimera = f"{EPHEMERAL_DEMO_PREFIX}{uuid.uuid4().hex[:12]}{EPHEMERAL_DEMO_DOMAIN}"
        utente_effimero = models.Utente(
            nome=utente.nome,
            email=email_effimera,
            password_hash=utente.password_hash,
            eta=utente.eta,
            genere=utente.genere,
            note_cliniche=utente.note_cliniche,
        )
        db.add(utente_effimero)
        db.flush()
        effimero_id = utente_effimero.id

        sessione_iniziale = models.Sessione(
            utente_id=effimero_id,
            titolo=f"Seduta del {datetime.now().strftime('%d/%m %H:%M')}",
        )
        db.add(sessione_iniziale)
        db.commit()

        background_tasks.add_task(pulisci_demo_scaduti_bg)

        security_logger.info(
            f"LOGIN DEMO ISOLATO | IP: {client_ip} | Utente ID: {effimero_id} | Email: {email_effimera}"
        )
        access_token = crea_token_accesso(data={"sub": str(effimero_id)})
        return {"access_token": access_token, "token_type": "bearer"}

    security_logger.info(
        f"LOGIN OK | IP: {client_ip} | Utente ID: {utente.id} | Email: {credenziali.email}"
    )
    access_token = crea_token_accesso(data={"sub": str(utente.id)})
    return {"access_token": access_token, "token_type": "bearer"}


@app.get("/utenti/me", response_model=schemas.UtenteResponse)
def leggi_profilo_corrente(utente_corrente: models.Utente = Depends(get_utente_corrente)):
    return utente_corrente


@app.post("/logout")
def logout(
    utente_corrente: models.Utente = Depends(get_utente_corrente),
    db: Session = Depends(get_db),
):
    if is_ephemeral_demo_email(utente_corrente.email):
        utente_id = utente_corrente.id
        elimina_utente_demo_effimero(db, utente_id)
        db.commit()
        security_logger.info(
            f"LOGOUT DEMO ISOLATO | Utente effimero ID {utente_id} eliminato"
        )
        return {"detail": "Logout effettuato e sessione demo isolata eliminata", "demo_cleaned": True}

    if utente_corrente.email and utente_corrente.email.lower() == DEMO_EMAIL:
        db.query(models.Messaggio).filter(
            models.Messaggio.utente_id == utente_corrente.id
        ).delete(synchronize_session=False)
        db.query(models.Sessione).filter(
            models.Sessione.utente_id == utente_corrente.id
        ).delete(synchronize_session=False)
        db.commit()
        security_logger.info(f"LOGOUT DEMO | Sessioni e messaggi ripuliti per {DEMO_EMAIL}")
        return {"detail": "Logout effettuato e chat demo eliminate", "demo_cleaned": True}

    return {"detail": "Logout effettuato", "demo_cleaned": False}


# ---------------------------------------------------------
# 4. ENDPOINT GESTIONE SESSIONI CHAT
# ---------------------------------------------------------
@app.post("/sessioni", response_model=schemas.SessioneResponse, status_code=status.HTTP_201_CREATED)
def crea_sessione(
    sessione: schemas.SessioneCreate,
    utente_corrente: models.Utente = Depends(get_utente_corrente),
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
):
    sessione = db.query(models.Sessione).filter(
        models.Sessione.id == sessione_id,
        models.Sessione.utente_id == utente_corrente.id,
    ).first()
    if not sessione:
        raise HTTPException(status_code=404, detail="Sessione non trovata")

    db.delete(sessione)
    db.commit()
    return None


# ---------------------------------------------------------
# 5. ENDPOINT CREDITI & MODELLI
# ---------------------------------------------------------
@app.get("/crediti", response_model=schemas.StatoCreditiResponse)
def leggi_stato_crediti(
    utente_corrente: models.Utente = Depends(get_utente_corrente),
    db: Session = Depends(get_db),
):
    crediti_usati = db.query(models.Messaggio).filter(
        models.Messaggio.utente_id == utente_corrente.id,
        models.Messaggio.modello_usato == "modal",
    ).count()
    crediti_rimasti = max(0, 3 - crediti_usati)
    return {
        "crediti_modal_totali": 3,
        "crediti_modal_usati": crediti_usati,
        "crediti_modal_rimasti": crediti_rimasti,
        "gemini_configurato": bool(GEMINI_API_KEY),
        "groq_configurato": bool(GEMINI_API_KEY or GROQ_API_KEY),
        "modal_configurato": bool(MODAL_ENDPOINT_URL),
        "groq_model_name": GEMINI_MODEL if GEMINI_API_KEY else GROQ_MODEL,
    }


# ---------------------------------------------------------
# 6. ENDPOINT PRINCIPALE CHAT (ROUTING DUAL-MODEL + STREAMING)
# ---------------------------------------------------------
@app.post("/chat")
async def chat_endpoint(
    dati: schemas.PacchettoMessaggio,
    request: Request,
    utente_corrente: models.Utente = Depends(get_utente_corrente),
    db: Session = Depends(get_db),
):
    verifica_rate_limit(request, max_richieste=20, finestra_secondi=60, scope="chat")

    sessione = db.query(models.Sessione).filter(
        models.Sessione.id == dati.sessione_id,
        models.Sessione.utente_id == utente_corrente.id,
    ).first()
    if not sessione:
        raise HTTPException(status_code=404, detail="Sessione non trovata o non valida per l'utente")

    crediti_usati = db.query(models.Messaggio).filter(
        models.Messaggio.utente_id == utente_corrente.id,
        models.Messaggio.modello_usato == "modal",
    ).count()
    crediti_rimasti = max(0, 3 - crediti_usati)

    richiesto = (dati.modello_richiesto or "modal").lower()
    if richiesto == "groq":
        richiesto = "gemini"
    provider_effettivo = richiesto
    avviso_sistema = ""

    if richiesto == "modal":
        if crediti_rimasti <= 0:
            provider_effettivo = "gemini"
            avviso_sistema = "[Nota: Hai utilizzato i 3 messaggi gratuiti del modello Fine-Tuned. Risposta generata con Gemini 3.8 Flash]\n\n"
        elif not MODAL_ENDPOINT_URL and (GEMINI_API_KEY or GROQ_API_KEY):
            provider_effettivo = "gemini"
            avviso_sistema = "[Nota: Endpoint GPU Modal non configurato. Risposta generata con Gemini 3.8 Flash]\n\n"

    # Esecuzione modelli ML locali su thread separati
    stato_fisico, probabilita_ansia = await asyncio.to_thread(
        analizza_comportamento_sync,
        dati.secondi_digitazione,
        dati.numero_correzioni,
        dati.caratteri_al_secondo,
    )

    emozione_ita = await asyncio.to_thread(
        analizza_emozione_testo_sync,
        dati.testo_messaggio,
    )

    in_crisi = rileva_crisi_acuta(dati.testo_messaggio)

    messaggi_storico = (
        db.query(models.Messaggio)
        .filter(models.Messaggio.sessione_id == dati.sessione_id)
        .order_by(models.Messaggio.id.desc())
        .limit(6)
        .all()
    )
    messaggi_storico.reverse()

    system_prompt = costruisci_system_prompt(
        emozione_ita,
        stato_fisico,
        in_crisi,
        note_cliniche=utente_corrente.note_cliniche or "",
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
        modello_usato=provider_effettivo,
    )

    if provider_effettivo == "agent":
        return StreamingResponse(
            esegui_agente_stream_sse(
                avviso_sistema=avviso_sistema,
                system_prompt=system_prompt,
                history_payload=history_payload,
                testo_messaggio=dati.testo_messaggio,
                meta=meta,
                groq_api_key=GROQ_API_KEY,
                groq_model=GROQ_MODEL,
                gemini_api_key=GEMINI_API_KEY,
                gemini_model=GEMINI_MODEL,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return StreamingResponse(
        genera_stream_sse(
            provider_effettivo=provider_effettivo,
            avviso_sistema=avviso_sistema,
            system_prompt=system_prompt,
            history_payload=history_payload,
            testo_messaggio=dati.testo_messaggio,
            meta=meta,
            groq_api_key=GROQ_API_KEY,
            groq_model=GROQ_MODEL,
            modal_endpoint_url=MODAL_ENDPOINT_URL,
            gemini_api_key=GEMINI_API_KEY,
            gemini_model=GEMINI_MODEL,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------
# 7. CRONOLOGIA E ANALITICA CLINICA (QUERY AGGREGATE SQL)
# ---------------------------------------------------------
@app.get("/sessioni/{sessione_id}/messaggi", response_model=List[schemas.MessaggioResponse])
def leggi_cronologia_sessione(
    sessione_id: int,
    utente_corrente: models.Utente = Depends(get_utente_corrente),
    db: Session = Depends(get_db),
):
    sessione = db.query(models.Sessione).filter(
        models.Sessione.id == sessione_id,
        models.Sessione.utente_id == utente_corrente.id,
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
    db: Session = Depends(get_db),
):
    totale = (
        db.query(func.count(models.Messaggio.id))
        .filter(models.Messaggio.utente_id == utente_corrente.id)
        .scalar()
    ) or 0

    if totale == 0:
        return {
            "totale_messaggi": 0,
            "percentuale_ansia": 0.0,
            "emozione_prevalente": "Nessun dato",
        }

    messaggi_ansia = (
        db.query(func.count(models.Messaggio.id))
        .filter(
            models.Messaggio.utente_id == utente_corrente.id,
            models.Messaggio.stato_fisico == "Possibile Ansia/Blocco",
        )
        .scalar()
    ) or 0

    emozione_row = (
        db.query(
            models.Messaggio.emozione_rilevata,
            func.count(models.Messaggio.id).label("conteggio"),
        )
        .filter(
            models.Messaggio.utente_id == utente_corrente.id,
            models.Messaggio.emozione_rilevata.isnot(None),
            models.Messaggio.emozione_rilevata != "",
            models.Messaggio.emozione_rilevata != "Sconosciuta",
        )
        .group_by(models.Messaggio.emozione_rilevata)
        .order_by(func.count(models.Messaggio.id).desc())
        .first()
    )

    emozione_prevalente = emozione_row[0] if emozione_row else "In definizione"

    return {
        "totale_messaggi": totale,
        "percentuale_ansia": round((messaggi_ansia / totale) * 100, 2),
        "emozione_prevalente": emozione_prevalente,
    }
