from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field

# ==========================================
# 1. SCHEMI AUTENTICAZIONE & UTENTE
# ==========================================


class UtenteRegistrazione(BaseModel):
    nome: str = Field(..., min_length=1, max_length=100)
    email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str = Field(..., min_length=1, max_length=128)
    eta: Optional[int] = Field(default=None, ge=0, le=120)
    genere: Optional[str] = Field(default=None, max_length=50)
    note_cliniche: Optional[str] = Field(default=None, max_length=2000)


class UtenteLogin(BaseModel):
    email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UtenteCreate(BaseModel):
    nome: str = Field(..., min_length=1, max_length=100)
    email: Optional[str] = None
    eta: Optional[int] = Field(default=None, ge=0, le=120)
    genere: Optional[str] = Field(default=None, max_length=50)
    note_cliniche: Optional[str] = Field(default=None, max_length=2000)


class UtenteResponse(BaseModel):
    id: int
    nome: str
    email: Optional[str] = None
    eta: Optional[int] = None
    genere: Optional[str] = None
    note_cliniche: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# 2. SCHEMI SESSIONE
# ==========================================


class SessioneCreate(BaseModel):
    titolo: Optional[str] = Field(default="Nuova Sessione Terapeutica", max_length=150)


class SessioneResponse(BaseModel):
    id: int
    utente_id: int
    titolo: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# 3. SCHEMI MESSAGGIO / CHAT
# ==========================================


class PacchettoMessaggio(BaseModel):
    testo_messaggio: str = Field(..., min_length=1, max_length=3000)
    secondi_digitazione: float = Field(..., ge=0.0)
    numero_correzioni: int = Field(..., ge=0)
    caratteri_al_secondo: float = Field(..., ge=0.0)
    utente_id: Optional[int] = 1
    sessione_id: int
    modello_richiesto: Optional[str] = "modal"


class MessaggioResponse(BaseModel):
    id: int
    testo_utente: str
    risposta_ai: str
    stato_fisico: str
    probabilita_ansia: float
    emozione_rilevata: str
    modello_usato: Optional[str] = "modal"
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# 4. SCHEMA ANALITICA / CLINICA & CREDITI
# ==========================================


class TrendEmotivoUtente(BaseModel):
    totale_messaggi: int
    percentuale_ansia: float
    emozione_prevalente: str


class StatoCreditiResponse(BaseModel):
    crediti_modal_totali: int = 3
    crediti_modal_usati: int
    crediti_modal_rimasti: int
    gemini_configurato: bool = False
    groq_configurato: bool
    modal_configurato: bool
    groq_model_name: str
