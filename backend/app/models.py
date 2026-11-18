from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.database import Base

def get_utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Utente(Base):
    __tablename__ = "utenti"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    eta = Column(Integer, nullable=True)
    genere = Column(String, nullable=True)
    note_cliniche = Column(Text, nullable=True)
    created_at = Column(DateTime, default=get_utc_now)

    sessioni = relationship("Sessione", back_populates="utente", cascade="all, delete-orphan")
    messaggi = relationship("Messaggio", back_populates="utente", cascade="all, delete-orphan")


class Sessione(Base):
    __tablename__ = "sessioni"

    id = Column(Integer, primary_key=True, index=True)
    utente_id = Column(Integer, ForeignKey("utenti.id"), nullable=False)
    titolo = Column(String, default="Nuova Sessione")
    created_at = Column(DateTime, default=get_utc_now)

    utente = relationship("Utente", back_populates="sessioni")
    messaggi = relationship("Messaggio", back_populates="sessione", cascade="all, delete-orphan")


class Messaggio(Base):
    __tablename__ = "messaggi"

    id = Column(Integer, primary_key=True, index=True)
    sessione_id = Column(Integer, ForeignKey("sessioni.id"), nullable=False)
    utente_id = Column(Integer, ForeignKey("utenti.id"), nullable=False)
    
    # Contenuto Testuale
    testo_utente = Column(Text, nullable=False)
    risposta_ai = Column(Text, nullable=False)
    created_at = Column(DateTime, default=get_utc_now)
    
    # Metadati Machine Learning
    stato_fisico = Column(String, nullable=False)         # "Regolare" / "Possibile Ansia/Blocco"
    probabilita_ansia = Column(Float, nullable=False)     # Punteggio continuo del RF
    emozione_rilevata = Column(String, nullable=False)    # Emozione dal Transformer
    
    # Metadati Comportamentali d'Input
    secondi_digitazione = Column(Float, nullable=False)
    numero_correzioni = Column(Integer, nullable=False)
    caratteri_al_secondo = Column(Float, nullable=False)
    modello_usato = Column(String, default="modal", nullable=True)

    utente = relationship("Utente", back_populates="messaggi")
    sessione = relationship("Sessione", back_populates="messaggi")
