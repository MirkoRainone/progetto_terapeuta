import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# Isola i test su un database SQLite temporaneo prima di importare app.main
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp_db.name).as_posix()}"
os.environ["SECRET_KEY"] = "test_secret_key_for_pytest_suite_32bytes"

from app import models  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.main import (  # noqa: E402
    analizza_comportamento_sync,
    analizza_emozione_testo_sync,
    app,
    reset_rate_limiter,
    rileva_crisi_acuta,
)
from app.services import ml_service  # noqa: E402
from app.services.agent_service import esegui_tool_agente  # noqa: E402
from app.services.rag_service import cerca_protocolli_clinici, cerca_sedute_precedenti  # noqa: E402

EMOZIONI_VALIDE = {
    "Affetto/Connessione",
    "Ansia/Paura",
    "Serenità/Fiducia",
    "Rabbia/Frustrazione",
    "Tristezza/Sconforto",
    "Vergogna/Senso di Colpa",
}


@pytest.fixture(scope="session", autouse=True)
def cleanup_temp_db():
    yield
    engine.dispose()
    try:
        os.unlink(_tmp_db.name)
    except OSError:
        pass


@pytest.fixture(autouse=True)
def clear_rate_limits():
    reset_rate_limiter()
    yield
    reset_rate_limiter()


client = TestClient(app)


def test_health_check_and_security_headers():
    assert ml_service.attendi_modelli(timeout=30.0) is True
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "online"
    assert body["database"] == "connected"
    assert "random_forest_attivo" in body
    assert "bert_attivo" in body
    assert body["bert_attivo"] is True

    # Verifica presenza degli HTTP security headers
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert "Content-Security-Policy" in res.headers
    assert "Strict-Transport-Security" in res.headers
    assert "Referrer-Policy" in res.headers

    # Verifica supporto HEAD /health per monitor esterni (es. UptimeRobot)
    res_head = client.head("/health")
    assert res_head.status_code == 200


def test_auth_flow():
    payload_reg = {
        "nome": "Utente Test",
        "email": "test.auth@example.com",
        "password": "PasswordSicura123!",
    }
    res_reg = client.post("/registrazione", json=payload_reg)
    assert res_reg.status_code == 201
    reg_data = res_reg.json()
    assert reg_data["email"] == payload_reg["email"]
    assert "password_hash" not in reg_data

    # Doppia registrazione rifiutata
    res_dup = client.post("/registrazione", json=payload_reg)
    assert res_dup.status_code == 400

    # Password errata rifiutata
    res_bad = client.post(
        "/login",
        json={"email": payload_reg["email"], "password": "PasswordSbagliata"},
    )
    assert res_bad.status_code == 400

    # Login valido
    res_ok = client.post(
        "/login",
        json={"email": payload_reg["email"], "password": payload_reg["password"]},
    )
    assert res_ok.status_code == 200
    token = res_ok.json()["access_token"]

    # Profilo autenticato
    res_me = client.get("/utenti/me", headers={"Authorization": f"Bearer {token}"})
    assert res_me.status_code == 200
    assert res_me.json()["email"] == payload_reg["email"]


def test_sessions_and_analytics():
    client.post(
        "/registrazione",
        json={
            "nome": "Utente Sessioni",
            "email": "test.sessioni@example.com",
            "password": "PasswordSicura123!",
        },
    )
    login_res = client.post(
        "/login",
        json={"email": "test.sessioni@example.com", "password": "PasswordSicura123!"},
    )
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Crea sessione
    res_create = client.post("/sessioni", json={"titolo": "Seduta di Test"}, headers=headers)
    assert res_create.status_code == 201
    session_id = res_create.json()["id"]

    # Lista sessioni
    res_list = client.get("/sessioni", headers=headers)
    assert res_list.status_code == 200
    assert any(s["id"] == session_id for s in res_list.json())

    # Verifica crediti e analytics iniziali
    res_crediti = client.get("/crediti", headers=headers)
    assert res_crediti.status_code == 200
    assert res_crediti.json()["crediti_modal_rimasti"] == 3

    res_analytics = client.get("/analytics", headers=headers)
    assert res_analytics.status_code == 200
    assert res_analytics.json() == {
        "totale_messaggi": 0,
        "percentuale_ansia": 0.0,
        "emozione_prevalente": "Nessun dato",
    }

    # Elimina sessione
    res_del = client.delete(f"/sessioni/{session_id}", headers=headers)
    assert res_del.status_code == 204
    res_list_after = client.get("/sessioni", headers=headers)
    assert all(s["id"] != session_id for s in res_list_after.json())


def test_ml_inference_and_crisis_guardrail():
    stato, prob = analizza_comportamento_sync(12.5, 4, 3.8)
    assert stato in ("Regolare", "Possibile Ansia/Blocco")
    assert 0.0 <= prob <= 1.0

    emozione = analizza_emozione_testo_sync(
        "Mi sento molto ansioso e preoccupato per il mio futuro lavorativo."
    )
    assert emozione != "Sconosciuta"
    assert emozione in EMOZIONI_VALIDE

    assert rileva_crisi_acuta("A volte sento il desiderio di farla finita.") is True
    assert rileva_crisi_acuta("Oggi ho fatto una passeggiata rilassante al parco.") is False


def test_rate_limiting():
    headers_proxy = {"X-Forwarded-For": "203.0.113.42"}
    for _ in range(15):
        res = client.post(
            "/login",
            json={"email": "nobody@example.com", "password": "wrong"},
            headers=headers_proxy,
        )
        assert res.status_code == 400

    res_limited = client.post(
        "/login",
        json={"email": "nobody@example.com", "password": "wrong"},
        headers=headers_proxy,
    )
    assert res_limited.status_code == 429


def test_logout_deletes_only_demo_chats():
    # 1. Utente demo: al login riceve una sessione isolata, al logout il token viene invalidato
    client.post(
        "/registrazione",
        json={
            "nome": "Mario Rossi (Demo)",
            "email": "demo@terapeuta.it",
            "password": "Password123!",
        },
    )
    demo_login = client.post(
        "/login",
        json={"email": "demo@terapeuta.it", "password": "Password123!"},
    )
    demo_headers = {"Authorization": f"Bearer {demo_login.json()['access_token']}"}
    res_demo_sess = client.post("/sessioni", json={"titolo": "Seduta Demo"}, headers=demo_headers)
    assert res_demo_sess.status_code == 201

    res_demo_logout = client.post("/logout", headers=demo_headers)
    assert res_demo_logout.status_code == 200
    assert res_demo_logout.json()["demo_cleaned"] is True

    # L'account effimero e' stato eliminato quindi il vecchio token restituisce 401
    res_demo_list = client.get("/sessioni", headers=demo_headers)
    assert res_demo_list.status_code == 401

    # 2. Utente normale: le sue sessioni restano intatte al logout
    client.post(
        "/registrazione",
        json={
            "nome": "Utente Normale",
            "email": "utente.normale@example.com",
            "password": "PasswordSicura123!",
        },
    )
    norm_login = client.post(
        "/login",
        json={"email": "utente.normale@example.com", "password": "PasswordSicura123!"},
    )
    norm_headers = {"Authorization": f"Bearer {norm_login.json()['access_token']}"}
    res_norm_sess = client.post("/sessioni", json={"titolo": "Seduta Privata"}, headers=norm_headers)
    assert res_norm_sess.status_code == 201
    norm_session_id = res_norm_sess.json()["id"]

    res_norm_logout = client.post("/logout", headers=norm_headers)
    assert res_norm_logout.status_code == 200
    assert res_norm_logout.json()["demo_cleaned"] is False

    res_norm_list = client.get("/sessioni", headers=norm_headers)
    assert res_norm_list.status_code == 200
    assert any(s["id"] == norm_session_id for s in res_norm_list.json())


def test_concurrent_demo_logins_are_independent():
    # Dispositivo A e Dispositivo B effettuano entrambi il login demo contemporaneamente
    client.post(
        "/registrazione",
        json={
            "nome": "Mario Rossi (Demo)",
            "email": "demo@terapeuta.it",
            "password": "Password123!",
        },
    )
    login_a = client.post(
        "/login",
        json={"email": "demo@terapeuta.it", "password": "Password123!"},
    )
    login_b = client.post(
        "/login",
        json={"email": "demo@terapeuta.it", "password": "Password123!"},
    )
    assert login_a.status_code == 200
    assert login_b.status_code == 200

    headers_a = {"Authorization": f"Bearer {login_a.json()['access_token']}"}
    headers_b = {"Authorization": f"Bearer {login_b.json()['access_token']}"}

    me_a = client.get("/utenti/me", headers=headers_a).json()
    me_b = client.get("/utenti/me", headers=headers_b).json()
    assert me_a["id"] != me_b["id"]
    assert me_a["email"] != me_b["email"]

    # Entrambi hanno gia' 1 seduta iniziale e 3/3 crediti Modal indipendenti
    assert len(client.get("/sessioni", headers=headers_a).json()) == 1
    assert len(client.get("/sessioni", headers=headers_b).json()) == 1
    assert client.get("/crediti", headers=headers_a).json()["crediti_modal_rimasti"] == 3
    assert client.get("/crediti", headers=headers_b).json()["crediti_modal_rimasti"] == 3

    # Dispositivo A crea una nuova seduta: Dispositivo B non deve vederla
    sess_a = client.post("/sessioni", json={"titolo": "Seduta Dispositivo A"}, headers=headers_a)
    assert sess_a.status_code == 201
    titoli_b = [s["titolo"] for s in client.get("/sessioni", headers=headers_b).json()]
    assert "Seduta Dispositivo A" not in titoli_b

    # Dispositivo A si disconnette: il token di A e' invalidato (401), ma Dispositivo B continua a funzionare
    assert client.post("/logout", headers=headers_a).status_code == 200
    assert client.get("/sessioni", headers=headers_a).status_code == 401

    assert client.get("/sessioni", headers=headers_b).status_code == 200
    assert client.post("/sessioni", json={"titolo": "Seduta B dopo logout A"}, headers=headers_b).status_code == 201
    assert client.get("/crediti", headers=headers_b).status_code == 200


def test_rag_clinical_protocols_and_user_isolation():
    import json

    # 1. Recupero protocolli CBT pertinenti per ansia e respiro
    protocolli = cerca_protocolli_clinici(
        query="ho tachicardia e respiro corto prima di un colloquio",
        emozione="Ansia/Paura",
        top_k=2,
    )
    assert len(protocolli) == 2
    assert all("titolo" in p and "passi_pratici" in p for p in protocolli)

    # 2. Isolamento multi-tenant su cerca_sedute_precedenti
    client.post(
        "/registrazione",
        json={"nome": "Utente Uno", "email": "rag.uno@example.com", "password": "Password1!"},
    )
    client.post(
        "/registrazione",
        json={"nome": "Utente Due", "email": "rag.due@example.com", "password": "Password1!"},
    )
    with SessionLocal() as db:
        u1 = db.query(models.Utente).filter(models.Utente.email == "rag.uno@example.com").first()
        u2 = db.query(models.Utente).filter(models.Utente.email == "rag.due@example.com").first()
        s1_old = models.Sessione(utente_id=u1.id, titolo="Seduta Passata U1")
        s1_curr = models.Sessione(utente_id=u1.id, titolo="Seduta Corrente U1")
        s2_old = models.Sessione(utente_id=u2.id, titolo="Seduta Segreta U2")
        db.add_all([s1_old, s1_curr, s2_old])
        db.flush()

        db.add_all([
            models.Messaggio(
                sessione_id=s1_old.id,
                utente_id=u1.id,
                testo_utente="Soffro di insonnia per le scadenze in ufficio",
                risposta_ai="Proviamo il rituale di decompressione serale.",
                stato_fisico="Possibile Ansia/Blocco",
                probabilita_ansia=0.81,
                emozione_rilevata="Ansia/Paura",
                secondi_digitazione=12.0,
                numero_correzioni=3,
                caratteri_al_secondo=4.5,
                modello_usato="agent",
            ),
            models.Messaggio(
                sessione_id=s2_old.id,
                utente_id=u2.id,
                testo_utente="Segreto riservato dell'utente due sul lavoro",
                risposta_ai="Risposta riservata per utente due.",
                stato_fisico="Regolare",
                probabilita_ansia=0.2,
                emozione_rilevata="Tristezza/Sconforto",
                secondi_digitazione=8.0,
                numero_correzioni=1,
                caratteri_al_secondo=6.0,
                modello_usato="agent",
            ),
        ])
        db.commit()

        risultati_u1 = cerca_sedute_precedenti(
            db=db,
            utente_id=u1.id,
            sessione_corrente_id=s1_curr.id,
            query="insonnia ufficio scadenze",
            top_k=5,
        )
        assert len(risultati_u1) == 1
        assert "scadenze in ufficio" in risultati_u1[0]["messaggio_utente"]
        assert all("utente due" not in json.dumps(r).lower() for r in risultati_u1)


def test_agent_tools_execution_and_clinical_notes():
    import json

    client.post(
        "/registrazione",
        json={"nome": "Utente Agente", "email": "agente.test@example.com", "password": "Password1!"},
    )
    with SessionLocal() as db:
        utente = db.query(models.Utente).filter(models.Utente.email == "agente.test@example.com").first()
        sess = models.Sessione(utente_id=utente.id, titolo="Seduta Agente")
        db.add(sess)
        db.flush()
        utente_id = utente.id
        sess_id = sess.id
        db.commit()

    res_prot = json.loads(
        esegui_tool_agente(
            "search_clinical_protocols",
            {"query": "attacco di panico grounding"},
            utente_id=utente_id,
            sessione_corrente_id=sess_id,
            emozione_corrente="Ansia/Paura",
        )
    )
    assert len(res_prot["protocolli"]) >= 1

    res_note = json.loads(
        esegui_tool_agente(
            "update_clinical_notes",
            {"nota_sintetica": "Trigger: riunioni del lunedi mattina; apprezza respirazione 4-7-8."},
            utente_id=utente_id,
            sessione_corrente_id=sess_id,
        )
    )
    assert res_note["status"] == "ok"

    with SessionLocal() as db:
        utente_aggiornato = db.query(models.Utente).filter(models.Utente.id == utente_id).first()
        assert "riunioni del lunedi mattina" in (utente_aggiornato.note_cliniche or "")

    res_past = json.loads(
        esegui_tool_agente(
            "search_past_sessions",
            {"query": "lavoro"},
            utente_id=utente_id,
            sessione_corrente_id=sess_id,
        )
    )
    assert res_past["sedute_precedenti"] == []

    res_trend = json.loads(
        esegui_tool_agente(
            "get_emotional_trend",
            {},
            utente_id=utente_id,
            sessione_corrente_id=sess_id,
        )
    )
    assert res_trend["totale_messaggi"] == 0
    assert res_trend["emozione_prevalente"] == "Nessun dato"


def test_llm_fallback_candidates_order():
    from app.services.llm_service import costruisci_candidati_llm

    candidati = costruisci_candidati_llm(
        gemini_api_key="gk",
        gemini_model="gemini-3.8-flash",
        groq_api_key="qk",
        groq_model="qwen/qwen3.8-27b",
    )
    assert [modello for _, _, modello in candidati] == [
        "gemini-3.8-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash-lite",
        "qwen/qwen3.8-27b",
    ]
    assert costruisci_candidati_llm("", "gemini-3.8-flash", "", "qwen/qwen3.8-27b") == []
