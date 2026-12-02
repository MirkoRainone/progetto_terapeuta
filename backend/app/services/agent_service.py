"""Mini Agent Harness clinico (Agentic RAG) su Gemini 3.8 Flash (con fallback Groq) e tool calling nativo."""

import asyncio
from datetime import datetime
import json
import re
from typing import AsyncGenerator, Dict, List

import httpx
from sqlalchemy import func

from app import models
from app.database import SessionLocal
from app.services.llm_service import RETRYABLE_STATUS_CODES, costruisci_candidati_llm
from app.services.rag_service import cerca_protocolli_clinici, cerca_sedute_precedenti

MAX_AGENT_STEPS = 3

TOOL_BADGE_LABELS: Dict[str, str] = {
    "search_clinical_protocols": "📚 Protocollo CBT",
    "search_past_sessions": "🔎 Memoria Sedute",
    "update_clinical_notes": "📝 Memoria Aggiornata",
    "get_emotional_trend": "📊 Trend Analizzato",
}

AGENT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_clinical_protocols",
            "description": (
                "Cerca protocolli clinici strutturati (respirazione, grounding 5-4-3-2-1, CBT, ACT, "
                "autocompassione, igiene del sonno, comunicazione assertiva) quando l'utente chiede un "
                "esercizio pratico o manifesta ansia, panico, rimuginio, rabbia, tristezza o colpa."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Descrizione sintetica del sintomo, emozione o tecnica cercata.",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_past_sessions",
            "description": (
                "Cerca nei messaggi delle sedute precedenti di questo utente quando fa riferimento al passato "
                "(es. 'come l'altra volta', 'di nuovo quel problema') o per collegare temi ricorrenti."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Tema o parola chiave da cercare nello storico delle sedute passate.",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_clinical_notes",
            "description": (
                "Salva nella memoria clinica persistente dell'utente un aggiornamento breve e oggettivo "
                "(trigger importanti, obiettivi personali, progressi o tecniche gradite)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "nota_sintetica": {
                        "type": "string",
                        "description": "Nota clinica concisa (max 200 caratteri) da ricordare tra le sedute.",
                    }
                },
                "required": ["nota_sintetica"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_emotional_trend",
            "description": (
                "Recupera le statistiche aggregate del trend emotivo e della tensione da digitazione "
                "dell'utente quando chiede come sta andando nel tempo o quali emozioni prevalgono."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
]


def _pulisci_output_ragionamento(testo: str) -> str:
    """Rimuove eventuali blocchi <think>...</think> emessi dal modello."""
    if not testo:
        return ""
    return re.sub(r"<think>.*?</think>", "", testo, flags=re.DOTALL).strip()


def esegui_tool_agente(
    nome_tool: str,
    argomenti: Dict,
    utente_id: int,
    sessione_corrente_id: int,
    emozione_corrente: str = "",
) -> str:
    """Esegue un tool clinico in modo isolato sullo specifico utente_id."""
    if nome_tool == "search_clinical_protocols":
        query = str(argomenti.get("query", "") or "")
        protocolli = cerca_protocolli_clinici(query=query, emozione=emozione_corrente, top_k=2)
        return json.dumps({"protocolli": protocolli}, ensure_ascii=False)

    with SessionLocal() as db:
        if nome_tool == "search_past_sessions":
            query = str(argomenti.get("query", "") or "")
            sedute = cerca_sedute_precedenti(
                db=db,
                utente_id=utente_id,
                sessione_corrente_id=sessione_corrente_id,
                query=query,
                top_k=3,
            )
            return json.dumps(
                {
                    "sedute_precedenti": sedute,
                    "nota": "Nessuna seduta precedente disponibile" if not sedute else "",
                },
                ensure_ascii=False,
            )

        if nome_tool == "update_clinical_notes":
            nota = str(argomenti.get("nota_sintetica", "") or "").strip()
            if not nota:
                return json.dumps({"status": "skipped", "motivo": "Nota vuota"}, ensure_ascii=False)
            utente = db.query(models.Utente).filter(models.Utente.id == utente_id).first()
            if not utente:
                return json.dumps({"status": "error", "motivo": "Utente non trovato"}, ensure_ascii=False)

            timbro = datetime.now().strftime("%d/%m %H:%M")
            voce = f"[{timbro}] {nota[:240]}"
            esistente = (utente.note_cliniche or "").strip()
            combinata = f"{esistente}\n{voce}".strip() if esistente else voce
            if len(combinata) > 1500:
                combinata = combinata[-1500:]
            utente.note_cliniche = combinata
            db.commit()
            return json.dumps(
                {"status": "ok", "note_cliniche": utente.note_cliniche},
                ensure_ascii=False,
            )

        if nome_tool == "get_emotional_trend":
            totale = (
                db.query(func.count(models.Messaggio.id))
                .filter(models.Messaggio.utente_id == utente_id)
                .scalar()
            ) or 0
            if totale == 0:
                return json.dumps(
                    {
                        "totale_messaggi": 0,
                        "percentuale_ansia": 0.0,
                        "emozione_prevalente": "Nessun dato",
                    },
                    ensure_ascii=False,
                )

            messaggi_ansia = (
                db.query(func.count(models.Messaggio.id))
                .filter(
                    models.Messaggio.utente_id == utente_id,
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
                    models.Messaggio.utente_id == utente_id,
                    models.Messaggio.emozione_rilevata.isnot(None),
                    models.Messaggio.emozione_rilevata != "",
                    models.Messaggio.emozione_rilevata != "Sconosciuta",
                )
                .group_by(models.Messaggio.emozione_rilevata)
                .order_by(func.count(models.Messaggio.id).desc())
                .first()
            )
            return json.dumps(
                {
                    "totale_messaggi": totale,
                    "percentuale_ansia": round((messaggi_ansia / totale) * 100, 2),
                    "emozione_prevalente": emozione_row[0] if emozione_row else "In definizione",
                },
                ensure_ascii=False,
            )

    return json.dumps({"error": f"Tool sconosciuto: {nome_tool}"}, ensure_ascii=False)


async def esegui_agente_stream_sse(
    avviso_sistema: str,
    system_prompt: str,
    history_payload: List[Dict[str, str]],
    testo_messaggio: str,
    meta: Dict,
    groq_api_key: str,
    groq_model: str,
    gemini_api_key: str = "",
    gemini_model: str = "gemini-3.8-flash",
) -> AsyncGenerator[str, None]:
    """Orchestra il loop dell'Agente Clinico (RAG + Memoria + Tool Calling) e invia SSE al frontend."""
    tokens: List[str] = []
    tool_labels_usati: List[str] = []
    chiamata_riuscita = False

    meta_event = {
        "meta": {
            "emozione": meta["emozione_rilevata"],
            "stato_fisico": meta["stato_fisico"],
            "probabilita_ansia": round(float(meta["probabilita_ansia"]), 2),
            "modello_usato": "agent",
        }
    }
    yield f"data: {json.dumps(meta_event)}\n\n"

    if avviso_sistema:
        tokens.append(avviso_sistema)
        yield f"data: {json.dumps({'token': avviso_sistema})}\n\n"

    candidati = costruisci_candidati_llm(
        gemini_api_key=gemini_api_key,
        gemini_model=gemini_model,
        groq_api_key=groq_api_key,
        groq_model=groq_model,
    )

    if not candidati:
        fallback = "Nota: GEMINI_API_KEY non è configurata per eseguire la modalità Agente Clinico."
        tokens.append(fallback)
        yield f"data: {json.dumps({'token': fallback})}\n\n"
        yield "data: [DONE]\n\n"
        return

    agent_system_prompt = (
        f"{system_prompt}\n\n"
        "STRUMENTI CLINICI DISPONIBILI (MODALITÀ AGENTE RAG):\n"
        "- Hai accesso a strumenti dedicati (`search_clinical_protocols`, `search_past_sessions`, "
        "`update_clinical_notes`, `get_emotional_trend`).\n"
        "- Usa gli strumenti SOLO quando apportano valore clinico concreto:\n"
        "  1. `search_clinical_protocols`: quando l'utente chiede esercizi pratici o esprime ansia/panico/rabbia/rimuginio/insonnia/tristezza.\n"
        "  2. `search_past_sessions`: quando cita sedute o episodi precedenti, oppure temi ricorrenti.\n"
        "  3. `update_clinical_notes`: quando emerge un nuovo trigger, obiettivo personale o progresso rilevante da ricordare.\n"
        "  4. `get_emotional_trend`: quando chiede un bilancio del proprio andamento nel tempo.\n"
        "- Per semplici saluti o domande off-topic (da rifiutare secondo la regola di delimitazione del ruolo), NON chiamare strumenti.\n"
        "- Non menzionare i nomi tecnici dei tool all'utente nella risposta finale."
    )

    agent_messages: List[Dict] = [{"role": "system", "content": agent_system_prompt}]
    agent_messages.extend(history_payload)
    agent_messages.append({"role": "user", "content": testo_messaggio})

    utente_id = int(meta["utente_id"])
    sessione_id = int(meta["sessione_id"])
    emozione_corrente = str(meta.get("emozione_rilevata", "") or "")

    needs_final_stream = True
    fallback_rag_note = ""
    cand_idx = 0

    try:
        timeout = httpx.Timeout(60.0, connect=15.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            step = 0
            while step < MAX_AGENT_STEPS:
                target_url, target_key, target_model = candidati[cand_idx]
                headers = {
                    "Authorization": f"Bearer {target_key}",
                    "Content-Type": "application/json",
                }
                payload = {
                    "model": target_model,
                    "messages": agent_messages,
                    "tools": AGENT_TOOLS,
                    "tool_choice": "auto",
                    "temperature": 0.4,
                    "max_tokens": 2048,
                    "stream": False,
                }
                try:
                    resp = await client.post(
                        target_url,
                        headers=headers,
                        json=payload,
                    )
                    resp.raise_for_status()
                except httpx.HTTPStatusError as http_err:
                    err_body = (http_err.response.text or "")[:500]
                    print(
                        f"Errore HTTP Agente step (model={target_model}, status={http_err.response.status_code}): {err_body}"
                    )
                    if http_err.response.status_code in RETRYABLE_STATUS_CODES and cand_idx + 1 < len(candidati):
                        print(
                            f"Fallback automatico Agente step: {target_model} -> {candidati[cand_idx + 1][2]} (HTTP {http_err.response.status_code})"
                        )
                        cand_idx += 1
                        continue
                    # Fallback RAG deterministico se il provider restituisce 400 sul tool calling
                    if http_err.response.status_code == 400:
                        protocolli_fb = cerca_protocolli_clinici(
                            query=testo_messaggio, emozione=emozione_corrente, top_k=1
                        )
                        if protocolli_fb:
                            label = TOOL_BADGE_LABELS["search_clinical_protocols"]
                            if label not in tool_labels_usati:
                                tool_labels_usati.append(label)
                                yield f"data: {json.dumps({'tool': {'name': 'search_clinical_protocols', 'label': label}})}\n\n"
                            fallback_rag_note = (
                                "\n\nCONTESTO CLINICO DI RIFERIMENTO:\n"
                                f"{json.dumps(protocolli_fb[0], ensure_ascii=False)}"
                            )
                        needs_final_stream = True
                        break
                    raise

                data_json = resp.json()
                message = data_json.get("choices", [{}])[0].get("message", {})
                tool_calls = message.get("tool_calls") or []

                if tool_calls:
                    # Preserva integralmente extra_content / thought_signature richiesti da Gemini 3.8
                    assistant_msg = dict(message)
                    assistant_msg["role"] = "assistant"
                    if assistant_msg.get("content") is None:
                        assistant_msg["content"] = ""

                    for tc in tool_calls:
                        fn = tc.get("function", {})
                        nome_tool = fn.get("name", "")
                        if not tc.get("id"):
                            tc["id"] = f"call_{nome_tool}"

                    agent_messages.append(assistant_msg)

                    for tc in tool_calls:
                        fn = tc.get("function", {})
                        nome_tool = fn.get("name", "")
                        raw_args = fn.get("arguments") or "{}"
                        try:
                            args_dict = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                            if not isinstance(args_dict, dict):
                                args_dict = {}
                        except json.JSONDecodeError:
                            args_dict = {}

                        label = TOOL_BADGE_LABELS.get(nome_tool)
                        if label and label not in tool_labels_usati:
                            tool_labels_usati.append(label)
                            yield f"data: {json.dumps({'tool': {'name': nome_tool, 'label': label}})}\n\n"

                        tool_result = await asyncio.to_thread(
                            esegui_tool_agente,
                            nome_tool,
                            args_dict,
                            utente_id,
                            sessione_id,
                            emozione_corrente,
                        )
                        agent_messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.get("id", f"call_{nome_tool}"),
                                "name": nome_tool,
                                "content": tool_result,
                            }
                        )
                    step += 1
                    continue

                contenuto_diretto = _pulisci_output_ragionamento(message.get("content") or "")
                if contenuto_diretto:
                    tokens.append(contenuto_diretto)
                    yield f"data: {json.dumps({'token': contenuto_diretto})}\n\n"
                    chiamata_riuscita = True
                    needs_final_stream = False
                break

            if needs_final_stream:
                final_messages = [
                    {
                        "role": "system",
                        "content": agent_system_prompt + fallback_rag_note,
                    }
                ]
                final_messages.extend(agent_messages[1:])

                stream_payload = {
                    "model": "",
                    "messages": final_messages,
                    "temperature": 0.7,
                    "max_tokens": 4096,
                    "stream": True,
                }
                for idx in range(cand_idx, len(candidati)):
                    target_url, target_key, target_model = candidati[idx]
                    headers = {
                        "Authorization": f"Bearer {target_key}",
                        "Content-Type": "application/json",
                    }
                    stream_payload["model"] = target_model
                    async with client.stream(
                        "POST",
                        target_url,
                        headers=headers,
                        json=stream_payload,
                    ) as r:
                        if r.status_code >= 400:
                            err_body = (await r.aread()).decode("utf-8", errors="ignore")[:500]
                            print(
                                f"Errore HTTP Agente stream (model={target_model}, status={r.status_code}): {err_body}"
                            )
                            if r.status_code in RETRYABLE_STATUS_CODES and idx + 1 < len(candidati):
                                print(
                                    f"Fallback automatico Agente stream: {target_model} -> {candidati[idx + 1][2]} (HTTP {r.status_code})"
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

    except Exception as e:
        print(f"Errore Agente Clinico RAG: {e}")
        if not tokens or (len(tokens) == 1 and avviso_sistema):
            fallback = (
                "Mi dispiace, si è verificata una difficoltà di connessione con l'Agente Clinico. Riprova tra poco."
            )
            tokens.append(fallback)
            yield f"data: {json.dumps({'token': fallback})}\n\n"
    finally:
        risposta_ai = "".join(tokens)
        if risposta_ai and chiamata_riuscita:
            meta_to_save = dict(meta)
            meta_to_save["modello_usato"] = (
                "agent|" + "|".join(tool_labels_usati) if tool_labels_usati else "agent"
            )
            try:
                with SessionLocal() as db_save:
                    db_save.add(models.Messaggio(risposta_ai=risposta_ai, **meta_to_save))
                    db_save.commit()
            except Exception as db_err:
                print(f"Errore salvataggio messaggio agente su DB: {db_err}")

    yield "data: [DONE]\n\n"
