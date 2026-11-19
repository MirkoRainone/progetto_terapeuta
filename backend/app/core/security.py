"""Modulo centrale di sicurezza: JWT, hashing password, logging di audit e rate limiting."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Tuple
import logging
import os
import secrets
import time

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app import models
from app.database import get_db

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
security_logger = logging.getLogger("security")

_DEFAULT_DEV_SECRET = "chiave_segreta_sviluppo_predefinita_cambiala_in_produzione"
_env_secret = os.getenv("SECRET_KEY", "").strip()
if not _env_secret or _env_secret == _DEFAULT_DEV_SECRET:
    security_logger.warning(
        "SECRET_KEY non configurata o impostata al valore di default di sviluppo! "
        "Generazione di una chiave effimera sicura per questa istanza."
    )
    SECRET_KEY = secrets.token_urlsafe(32)
else:
    SECRET_KEY = _env_secret

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

# Rate Limiter in-memory separato per (IP reale, scope endpoint)
_richieste_per_ip: Dict[Tuple[str, str], List[float]] = defaultdict(list)


def get_client_ip(request: Request) -> str:
    """Estrae l'IP reale del client gestendo reverse proxy cloud (es. Render/Vercel)."""
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


def reset_rate_limiter() -> None:
    """Pulisce i contatori in-memory del rate limiter (utile per i test)."""
    _richieste_per_ip.clear()


def verifica_rate_limit(
    request: Request,
    max_richieste: int = 25,
    finestra_secondi: int = 60,
    scope: str = "global",
) -> None:
    """Applica il rate limiting per IP reale e scope dell'endpoint."""
    client_ip = get_client_ip(request)
    chiave = (client_ip, scope)
    ora = time.time()

    validi = [t for t in _richieste_per_ip.get(chiave, []) if ora - t < finestra_secondi]
    if validi:
        _richieste_per_ip[chiave] = validi
    else:
        _richieste_per_ip.pop(chiave, None)

    # Pulizia periodica delle chiavi inattive per evitare crescita indefinita in memoria
    if len(_richieste_per_ip) > 5000:
        chiavi_scadute = [
            k for k, ts_list in _richieste_per_ip.items()
            if not ts_list or (ora - max(ts_list) >= finestra_secondi)
        ]
        for k in chiavi_scadute:
            _richieste_per_ip.pop(k, None)

    correnti = _richieste_per_ip.get(chiave, [])
    if len(correnti) >= max_richieste:
        security_logger.warning(
            f"RATE LIMIT SUPERATO | Scope: {scope} | IP: {client_ip} | "
            f"Richieste: {len(correnti)}/{max_richieste}"
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Troppe richieste in breve tempo. Attendi prima di riprovare.",
        )

    _richieste_per_ip[chiave].append(ora)


def calcola_hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verifica_password(password_in_chiaro: str, password_hash: str) -> bool:
    return pwd_context.verify(password_in_chiaro, password_hash)


def crea_token_accesso(data: dict) -> str:
    payload = data.copy()
    scadenza = datetime.now(timezone.utc) + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    payload.update({"exp": scadenza})
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def get_utente_corrente(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> models.Utente:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        utente_id = payload.get("sub")
        if utente_id is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token non valido")
        utente_id = int(utente_id)
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token scaduto o non valido",
        )

    utente = db.query(models.Utente).filter(models.Utente.id == utente_id).first()
    if utente is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Utente non trovato")
    return utente
