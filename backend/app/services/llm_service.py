"""Servizio di orchestrazione LLM multi-provider (Gemini 3.8 Flash / Modal GPU / Groq fallback) e streaming SSE."""

import json
from typing import AsyncGenerator, Dict, List, Tuple

import httpx

from app import models
from app.database import SessionLocal

GEMINI_CHAT_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_FALLBACK_MODELS = ("gemini-3.6-flash", "gemini-3.5-flash-lite")
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def costruisci_candidati_llm(
    gemini_api_key: str,
    gemini_model: str,
    groq_api_key: str,
    groq_model: str,
) -> List[Tuple[str, str, str]]:
    """Costruisce la catena ordinata (url, api_key, model) per il fallback automatico tra modelli."""
    candidati: List[Tuple[str, str, str]] = []
    if gemini_api_key:
        modelli_gemini: List[str] = []
        for m in (gemini_model, *GEMINI_FALLBACK_MODELS):
            m_clean = (m or "").strip()
            if m_clean and m_clean not in modelli_gemini:
                modelli_gemini.append(m_clean)
        for m in modelli_gemini:
            candidati.append((GEMINI_CHAT_URL, gemini_api_key, m))
    if groq_api_key and groq_model:
        candidati.append((GROQ_CHAT_URL, groq_api_key, groq_model))
    return candidati


def costruisci_system_prompt(
    emozione_ita: str,
    stato_fisico: str,
    in_crisi: bool,
    note_cliniche: str = "",
) -> str:
    """Costruisce il system prompt clinico includendo domain boundaries, memoria clinica e guardrail di crisi."""
    prompt = (
        "Sei Terapeuta AI, un assistente empatico dedicato ESCLUSIVAMENTE al supporto psicologico, emotivo e al benessere personale.\n\n"
        "REGOLA FONDAMENTALE DI DELIMITAZIONE DEL RUOLO:\n"
        "- Sei uno spazio di ascolto terapeutico: NON sei un assistente generalista, né un'enciclopedia, né un motore di ricerca.\n"
        "- Se l'utente ti fa domande estranee al benessere emotivo o psicologico (es. botanica, giardinaggio, ricette, curiosità storiche, codice, calcoli, meteo, compiti generali come 'come piantare un albero'), NON rispondere alla domanda pratica. "
        "Spiega con gentilezza, calore e fermezza che come Terapeuta AI ti occupi solo di ascolto emotivo e benessere psicologico, non di argomenti pratici o enciclopedici, e chiedigli con delicatezza se desidera invece condividere come si sente o cosa sta vivendo oggi.\n\n"
        f"Dall'analisi dell'ultimo messaggio è emerso uno stato emotivo di: '{emozione_ita}', "
        f"mentre l'analisi comportamentale della digitazione indica: '{stato_fisico}'. "
        "Calibra il tono mostrando accoglienza e validazione emotiva. Non menzionare i dati tecnici o metriche all'utente. "
        "Rispondi in italiano in modo chiaro, naturale e sintetico (massimo 2-3 brevi paragrafi), chiudendo sempre l'ultima frase con punteggiatura completa."
    )

    if note_cliniche and note_cliniche.strip():
        prompt += (
            "\n\nMEMORIA CLINICA PERSISTENTE DELL'UTENTE (usa con naturalezza senza leggere appunti ad alta voce):\n"
            f"{note_cliniche.strip()}"
        )

    if in_crisi:
        prompt += (
            " IMPORTANTE: L'utente manifesta pensieri di sofferenza acuta o crisi personale. "
            "Rispondi con calore e accoglienza, ma ricorda espressamente che non sostituisci un pronto soccorso o un professionista umano, "
            "e invita a contattare immediatamente il Telefono Amico Italia (02 2327 2327) o il Numero Unico di Emergenza (112)."
        )

    return prompt


async def genera_stream_sse(
    provider_effettivo: str,
    avviso_sistema: str,
    system_prompt: str,
    history_payload: List[Dict[str, str]],
    testo_messaggio: str,
    meta: Dict,
    groq_api_key: str,
    groq_model: str,
    modal_endpoint_url: str,
    gemini_api_key: str = "",
    gemini_model: str = "gemini-3.8-flash",
) -> AsyncGenerator[str, None]:
    """Genera lo streaming SSE inviando prima i metadati ML e poi i token del modello LLM."""
    tokens: List[str] = []
    chiamata_riuscita = False

    meta_event = {
        "meta": {
            "emozione": meta["emozione_rilevata"],
            "stato_fisico": meta["stato_fisico"],
            "probabilita_ansia": round(float(meta["probabilita_ansia"]), 2),
            "modello_usato": provider_effettivo,
        }
    }
    yield f"data: {json.dumps(meta_event)}\n\n"

    if avviso_sistema:
        tokens.append(avviso_sistema)
        yield f"data: {json.dumps({'token': avviso_sistema})}\n\n"

    try:
        if provider_effettivo in ("gemini", "groq"):
            candidati = costruisci_candidati_llm(
                gemini_api_key=gemini_api_key,
                gemini_model=gemini_model,
                groq_api_key=groq_api_key,
                groq_model=groq_model,
            )

            if not candidati:
                fallback = (
                    "Nota: GEMINI_API_KEY non è configurata nelle variabili d'ambiente per usare Gemini 3.8 Flash."
                )
                tokens.append(fallback)
                yield f"data: {json.dumps({'token': fallback})}\n\n"
            else:
                chat_messages = [{"role": "system", "content": system_prompt}]
                chat_messages.extend(history_payload)
                chat_messages.append({"role": "user", "content": testo_messaggio})

                llm_payload = {
                    "model": "",
                    "messages": chat_messages,
                    "temperature": 0.7,
                    "max_tokens": 4096,
                    "stream": True,
                }

                timeout = httpx.Timeout(60.0, connect=15.0)
                async with httpx.AsyncClient(timeout=timeout) as client:
                    for idx, (target_url, target_key, target_model) in enumerate(candidati):
                        llm_payload["model"] = target_model
                        async with client.stream(
                            "POST",
                            target_url,
                            headers={
                                "Authorization": f"Bearer {target_key}",
                                "Content-Type": "application/json",
                            },
                            json=llm_payload,
                        ) as r:
                            if r.status_code >= 400:
                                err_body = (await r.aread()).decode("utf-8", errors="ignore")[:500]
                                print(
                                    f"Errore HTTP LLM ({provider_effettivo}, model={target_model}, status={r.status_code}): {err_body}"
                                )
                                if r.status_code in RETRYABLE_STATUS_CODES and idx + 1 < len(candidati):
                                    print(
                                        f"Fallback automatico LLM: {target_model} -> {candidati[idx + 1][2]} (HTTP {r.status_code})"
                                    )
                                    continue
                            r.raise_for_status()
                            async for line in r.aiter_lines():
                                if not line.startswith("data:"):
                                    continue
                                line_data = line[5:].strip()
                                if not line_data:
                                    continue
                                if line_data == "[DONE]":
                                    break
                                chunk = json.loads(line_data)
                                choices = chunk.get("choices") or []
                                delta = choices[0].get("delta", {}).get("content") if choices else None
                                if delta:
                                    tokens.append(delta)
                                    yield f"data: {json.dumps({'token': delta})}\n\n"
                            chiamata_riuscita = True
                            break

        else:
            if not modal_endpoint_url:
                fallback = "Nota: L'endpoint remoto Modal LLM non è configurato nel file .env (MODAL_ENDPOINT_URL)."
                tokens.append(fallback)
                yield f"data: {json.dumps({'token': fallback})}\n\n"
            else:
                modal_payload = {
                    "system_prompt": system_prompt,
                    "messages_history": history_payload,
                    "user_message": testo_messaggio,
                }
                timeout = httpx.Timeout(180.0, connect=30.0)
                async with httpx.AsyncClient(timeout=timeout) as client:
                    async with client.stream("POST", modal_endpoint_url, json=modal_payload) as r:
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
            fallback = (
                f"Mi dispiace, si è verificata una difficoltà di connessione con il servizio "
                f"{provider_effettivo.upper()}. Riprova tra poco."
            )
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
