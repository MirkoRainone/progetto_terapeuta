"""
Script di popolamento iniziale (Seeding) per il database di Terapeuta AI.
Crea un account dimostrativo (demo@terapeuta.it) con 3 sessioni cliniche complete,
metriche comportamentali di digitazione (Random Forest) e classificazioni emotive (BERT).
Ideale per dimostrazioni a recruiter o per test locali immediati.

Uso:
    python backend/seed_db.py
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone

# Assicura che la cartella backend sia nel path di Python
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from app.database import SessionLocal, engine
from app import models
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def calcola_hash_password(password: str) -> str:
    return pwd_context.hash(password)

def seed_database():
    models.Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    try:
        # 1. Verifica se l'utente demo esiste già
        email_demo = "demo@terapeuta.it"
        utente_demo = db.query(models.Utente).filter(models.Utente.email == email_demo).first()

        if utente_demo:
            print(f">>> Utente demo '{email_demo}' già presente nel database (ID: {utente_demo.id}).")
        else:
            print(">>> Creazione utente demo...")
            utente_demo = models.Utente(
                nome="Mario Rossi (Demo)",
                email=email_demo,
                password_hash=calcola_hash_password("Password123!"),
                eta=32,
                genere="M",
                note_cliniche="Paziente presenta saltuari episodi di ansia da prestazione lavorativa e sovraccarico emotivo."
            )
            db.add(utente_demo)
            db.commit()
            db.refresh(utente_demo)
            print(f">>> Utente demo creato con successo (ID: {utente_demo.id}).")

        # 2. Verifica se ha già delle sessioni
        sessioni_esistenti = db.query(models.Sessione).filter(models.Sessione.utente_id == utente_demo.id).count()
        if sessioni_esistenti > 0:
            print(f">>> L'utente demo ha già {sessioni_esistenti} sessioni. Seeding saltato per non duplicare i dati.")
            return

        print(">>> Inserimento sessioni storiche e messaggi clinici...")
        now = datetime.now(timezone.utc)

        # -------------------------------------------------------------
        # Sessione 1: Ansia da lavoro e burnout
        # -------------------------------------------------------------
        s1 = models.Sessione(
            utente_id=utente_demo.id,
            titolo="Gestione ansia da lavoro e burnout",
            created_at=now - timedelta(days=5)
        )
        db.add(s1)
        db.commit()
        db.refresh(s1)

        m1_1 = models.Messaggio(
            sessione_id=s1.id,
            utente_id=utente_demo.id,
            testo_utente="Ultimamente mi sento sempre stanco e sopraffatto dalle scadenze. Non riesco a staccare la testa neanche la sera.",
            risposta_ai="Ti ascolto con grande attenzione. È assolutamente comprensibile sentirsi esausti quando i confini tra lavoro e riposo si assottigliano. Questo stato di allerta continua ti sta segnalando un forte bisogno di pause reali. Da quanto tempo avverti questo peso?",
            stato_fisico="Possibile Ansia/Blocco",
            probabilita_ansia=0.82,
            emozione_rilevata="Ansia/Paura",
            secondi_digitazione=18.4,
            numero_correzioni=6,
            caratteri_al_secondo=6.8,
            modello_usato="demo_seed",
            created_at=now - timedelta(days=5, minutes=15)
        )

        m1_2 = models.Messaggio(
            sessione_id=s1.id,
            utente_id=utente_demo.id,
            testo_utente="Ormai da circa un mese. Ho sempre paura di non fare abbastanza e di deludere il mio team.",
            risposta_ai="La paura del giudizio e la pressione delle aspettative sono tra le cause più frequenti di logorio emotivo. Riconoscere questa vulnerabilità è già un primo passo prezioso. Proviamo a isolare una cosa alla volta: cosa succederebbe se oggi ti concedessi di fare semplicemente 'il necessario' anziché 'la perfezione'?",
            stato_fisico="Possibile Ansia/Blocco",
            probabilita_ansia=0.79,
            emozione_rilevata="Ansia/Paura",
            secondi_digitazione=14.1,
            numero_correzioni=4,
            caratteri_al_secondo=6.2,
            modello_usato="demo_seed",
            created_at=now - timedelta(days=5, minutes=5)
        )
        db.add_all([m1_1, m1_2])

        # -------------------------------------------------------------
        # Sessione 2: Difficoltà comunicative e relazioni
        # -------------------------------------------------------------
        s2 = models.Sessione(
            utente_id=utente_demo.id,
            titolo="Comunicazione e relazioni personali",
            created_at=now - timedelta(days=2)
        )
        db.add(s2)
        db.commit()
        db.refresh(s2)

        m2_1 = models.Messaggio(
            sessione_id=s2.id,
            utente_id=utente_demo.id,
            testo_utente="Ho avuto una discussione con il mio partner. Mi sembra spesso di non essere compreso a fondo.",
            risposta_ai="Sentirsi inascoltati nelle relazioni più significative crea un profondo senso di solitudine e frustrazione. È doloroso quando sentiamo che le nostre intenzioni non arrivano. Che cosa avresti voluto che l'altra persona cogliesse davvero del tuo stato d'animo?",
            stato_fisico="Regolare",
            probabilita_ansia=0.35,
            emozione_rilevata="Tristezza/Sconforto",
            secondi_digitazione=11.2,
            numero_correzioni=1,
            caratteri_al_secondo=8.4,
            modello_usato="groq",
            created_at=now - timedelta(days=2, minutes=20)
        )
        db.add(m2_1)

        # -------------------------------------------------------------
        # Sessione 3: Riconquista della calma e consapevolezza
        # -------------------------------------------------------------
        s3 = models.Sessione(
            utente_id=utente_demo.id,
            titolo="Pratiche di respiro e consapevolezza",
            created_at=now - timedelta(hours=6)
        )
        db.add(s3)
        db.commit()
        db.refresh(s3)

        m3_1 = models.Messaggio(
            sessione_id=s3.id,
            utente_id=utente_demo.id,
            testo_utente="Ieri ho provato l'esercizio di respirazione diaframmatica che mi hai suggerito, e sono riuscito a dormire molto meglio.",
            risposta_ai="Che bella notizia! Celebra questo momento: dedicarsi uno spazio di cura, anche di pochi minuti, ha un impatto concreto sul tuo sistema nervoso. Ti sei regalato un attimo di tregua, ed è un risultato tangibile. Come ti sei svegliato stamattina?",
            stato_fisico="Regolare",
            probabilita_ansia=0.12,
            emozione_rilevata="Serenità/Fiducia",
            secondi_digitazione=16.0,
            numero_correzioni=2,
            caratteri_al_secondo=8.9,
            modello_usato="demo_seed",
            created_at=now - timedelta(hours=6, minutes=10)
        )
        db.add(m3_1)

        db.commit()
        print(">>> Seeding completato con successo! Il database ora contiene l'account demo con 3 sessioni e messaggi clinici.")

    except Exception as e:
        db.rollback()
        print(f"Errore durante il seeding: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    seed_database()
