from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, EmailStr

# ==========================================
# 1. SCHEMI AUTENTICAZIONE & UTENTE
# ==========================================

# Schema per la registrazione di un nuovo utente
class UtenteRegistrazione(BaseModel):
    nome: str
    email: EmailStr
    password: str
    eta: Optional[int] = None
    genere: Optional[str] = None
    note_cliniche: Optional[str] = None

# Schema per la richiesta di Login
class UtenteLogin(BaseModel):
    email: EmailStr
    password: str

# Schema per la risposta con il Token JWT
class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

# Schema generico per la creazione utente (retrocompatibilità)
class UtenteCreate(BaseModel):
    nome: str
    email: Optional[EmailStr] = None
    eta: Optional[int] = None
    genere: Optional[str] = None
    note_cliniche: Optional[str] = None

# Schema per la restituzione del profilo utente (senza password!)
class UtenteResponse(BaseModel):
    id: int
    nome: str
    email: Optional[EmailStr] = None
    eta: Optional[int] = None
    genere: Optional[str] = None
    note_cliniche: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ==========================================
# 2. SCHEMI SESSIONE
# ==========================================

class SessioneCreate(BaseModel):
    
    titolo: Optional[str] = "Nuova Sessione Terapeutica"

class SessioneResponse(BaseModel):
    id: int
    utente_id: int
    titolo: str
    created_at: datetime

    class Config:
        from_attributes = True


# ==========================================
# 3. SCHEMI MESSAGGIO / CHAT
# ==========================================

class PacchettoMessaggio(BaseModel):
    testo_messaggio: str
    secondi_digitazione: float
    numero_correzioni: int
    caratteri_al_secondo: float
    utente_id: Optional[int] = 1   # Reso opzionale per il recupero via Token JWT
    sessione_id: int
    modello_richiesto: Optional[str] = "modal"  # "modal" o "groq"

class MessaggioResponse(BaseModel):
    id: int
    testo_utente: str
    risposta_ai: str
    stato_fisico: str
    probabilita_ansia: float
    emozione_rilevata: str
    modello_usato: Optional[str] = "modal"
    created_at: datetime

    class Config:
        from_attributes = True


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
    groq_configurato: bool
    modal_configurato: bool
    groq_model_name: str