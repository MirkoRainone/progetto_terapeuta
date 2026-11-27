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

from app.database import engine  # noqa: E402
from app.main import (  # noqa: E402
    analizza_comportamento_sync,
    analizza_emozione_testo_sync,
    app,
    reset_rate_limiter,
    rileva_crisi_acuta,
)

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
