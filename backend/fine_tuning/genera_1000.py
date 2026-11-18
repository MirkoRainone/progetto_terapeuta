"""
Porta il dataset a 1000 esempi partendo da dataset_counselchat_ita.jsonl, mantenendone lo stile.

  1) PULIZIA dei 100 originali: toglie firme / siti web / riferimenti ad altri terapeuti, taglia le risposte
     troncate all'ultima frase completa, scarta quelle troppo corte.
  2) GENERAZIONE dei mancanti (domanda utente + risposta) con piu' provider (Groq, Gemini, OpenRouter)
     in parallelo, usando 1 esempio pulito a caso come guida di stile (few-shot) a ogni richiesta.
  3) CONTROLLI automatici: niente firme/elenchi, lunghezza coerente, aperture non ripetute (tetto),
     quota di domande finali limitata, domande utente non duplicate.

Uso (CMD):
  set GROQ_API_KEY=gsk_...
  set GEMINI_API_KEY=AIza...
  set OPENROUTER_API_KEY=sk-or-...
  python genera_1000_2.py

Si puo' interrompere con Ctrl+C e rilanciare: riparte da generati_cache.jsonl.
"""

import os
import json
import time
import random
import re
import threading
import collections
import requests
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

IN_FILE = "dataset_counselchat_ita.jsonl"
OUT_FILE = "dataset_1000.jsonl"
CACHE_FILE = "generati_cache.jsonl"

TARGET = 1000
SEED = 3407
N_SHOT = 1                 # esempi di stile mostrati al modello a ogni richiesta (meno = meno token)
SHOT_MAX_PAROLE = 140      # l'esempio di stile viene accorciato (all'ultima frase intera) per risparmiare token
MAX_PAROLE = 260           # tetto alla lunghezza delle risposte generate (gli originali arrivano a ~390)
MIN_PAROLE = 60
CAP_APERTURE = 15          # max risposte con la stessa apertura (prime 3 parole)
MAX_QUOTA_DOMANDE = 0.35   # quota massima di risposte che finiscono con "?"
SOGLIA_JACCARD = 0.6       # similarita' massima tra due messaggi utente
QUOTA_CRISI = 0.03         # esempi con rischio autolesivo/suicidario (risposta protettiva)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

ATTESA_MAX_RUN = 600
MAX_INVALIDE_DI_FILA = 30
TENTATIVI = 12


def carica_env_locale(path=".env"):
    """Carica eventuali chiavi dal file .env senza sovrascrivere variabili gia' impostate nel terminale."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for riga in f:
            riga = riga.strip()
            if not riga or riga.startswith("#") or "=" not in riga:
                continue
            k, v = riga.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


# ---------------------------------------------------------------- system prompt (identico a quello del file)
def system_prompt(emozione_ita, stato_fisico):
    return (
        "Sei un assistente terapeutico empatico, accogliente e professionale. "
        f"Dall'analisi dell'ultimo messaggio è emerso uno stato emotivo di: '{emozione_ita}', "
        f"mentre l'analisi comportamentale della digitazione indica: '{stato_fisico}'. "
        "Calibra il tono della tua risposta in base a queste specifiche informazioni, mostrando ascolto attivo "
        "e validazione emotiva. Non menzionare i dati tecnici all'utente. "
        "Rispondi in italiano in modo chiaro, naturale e sintetico."
    )


RE_EMOZIONE = re.compile(r"stato emotivo di:\s*'(.*?)'", re.S)
RE_STATO = re.compile(r"digitazione indica:\s*'(.*?)'", re.S)

EMOZIONI = [("Tristezza", 25), ("Ansia/Paura", 25), ("Rabbia", 17), ("Imbarazzo/Vergogna", 15), ("Serenità/Neutralità", 18)]
STATI = [("Regolare", 75), ("Possibile Ansia/Blocco", 25)]

TEMI = [
    "ansia per il lavoro o il carico di impegni", "difficoltà con il partner o la fiducia nella coppia",
    "relazione a distanza", "gelosia", "fine di una relazione", "conflitti con i genitori",
    "rapporto con i figli adolescenti", "solitudine e difficoltà a fare amicizia", "bassa autostima",
    "paura del giudizio degli altri", "ansia sociale", "stress da esami o università", "burnout",
    "difficoltà a dormire per i pensieri", "lutto per una persona cara", "tristezza senza un motivo preciso",
    "rabbia che sfugge di controllo", "senso di colpa", "vergogna per il proprio corpo",
    "perfezionismo e paura di sbagliare", "indecisione sul futuro o sulla carriera",
    "problemi economici e preoccupazione", "conflitti con i colleghi o con il capo", "separazione dei genitori",
    "dipendenza dal telefono o dai social", "attacchi di panico", "pensieri ossessivi",
    "difficoltà a dire di no", "sentirsi bloccati e senza motivazione", "dubbi sul proprio orientamento o identità",
    "tradimento subito", "rapporto con i suoceri o la famiglia del partner", "trasferimento in una nuova città",
    "malattia di un familiare", "chiede se ha una depressione o un disturbo e come sapere se serve una terapia",
    "primo approccio alla terapia e paura di iniziare", "rapporto difficile con un fratello o una sorella",
    "sentirsi non capiti dalle persone vicine",
]
TEMA_CRISI = "pensieri di farla finita o di farsi del male (senza alcun dettaglio su metodi)"

PERSONE = [
    "una studentessa universitaria", "uno studente delle superiori", "un lavoratore di 40 anni", "una madre di due figli",
    "un padre separato", "una persona di circa 30 anni che vive da sola", "un pensionato", "una neomamma",
    "un ragazzo di 19 anni", "una donna di 50 anni", "un uomo di 35 anni", "una giovane lavoratrice precaria",
    "una persona che si è appena trasferita", "una persona in coppia da molti anni", "una persona appena single",
    "un libero professionista", "un infermiere", "un'insegnante", "una persona di 25 anni", "una persona di 45 anni",
]
FORME = [
    "un messaggio breve (2-3 frasi)", "un messaggio di media lunghezza (4-6 frasi)", "un messaggio lungo e un po' confuso (7-10 frasi)",
    "un messaggio che finisce con una domanda diretta", "un messaggio che racconta un episodio recente", "un messaggio scritto in modo informale",
]

MODELLI = [
    {"nome": "openai/gpt-oss-120b", "interval": 3.0, "max_tokens": 1100, "env_key": "GROQ_API_KEY",
     "extra": {"reasoning_effort": "low", "include_reasoning": False}},
    {"nome": "openai/gpt-oss-20b", "interval": 3.0, "max_tokens": 1100, "env_key": "GROQ_API_KEY",
     "extra": {"reasoning_effort": "low", "include_reasoning": False}},
    {"nome": "qwen/qwen3.8-27b", "interval": 3.0, "max_tokens": 900, "env_key": "GROQ_API_KEY",
     "extra": {"reasoning_effort": "none"}},
    {"nome": "Gem-3.1-lite", "interval": 5.0, "max_tokens": 1100,
     "url": GEMINI_URL, "env_key": "GEMINI_API_KEY", "model": "gemini-3.1-flash-lite"},
    {"nome": "Gem-3.5-lite", "interval": 5.0, "max_tokens": 1100,
     "url": GEMINI_URL, "env_key": "GEMINI_API_KEY", "model": "gemini-3.5-flash-lite"},
    {"nome": "Gem-gemma26", "interval": 5.0, "max_tokens": 1800,
     "url": GEMINI_URL, "env_key": "GEMINI_API_KEY", "model": "gemma-4-26b-a4b-it"},
    {"nome": "OR-nemotron-lightning", "interval": 8.0, "max_tokens": 1800,
     "url": OPENROUTER_URL, "env_key": "OPENROUTER_API_KEY", "model": "nvidia/nemotron-3.5-lightning:free"},
    {"nome": "OR-nemotron-ultra", "interval": 10.0, "max_tokens": 1800,
     "url": OPENROUTER_URL, "env_key": "OPENROUTER_API_KEY", "model": "nvidia/nemotron-3-ultra-550b-a55b:free"},
]

lock = threading.Lock()
stop_event = threading.Event()
POOL = []
ULTIMO_LOG_PAUSA = 0.0

# Motivi legati ai tetti globali del dataset (non sono colpa del modello)
SCARTI_QUOTA = {"apertura satura", "troppe domande finali", "utente duplicato"}


class Modello:
    def __init__(self, cfg):
        self.nome = cfg["nome"]
        self.max_tokens = cfg.get("max_tokens", 1200)
        self.extra = dict(cfg.get("extra", {}))
        self.interval = cfg.get("interval", 3.0)

        self.url = cfg.get("url", GROQ_URL)
        self.env_key = cfg.get("env_key", "GROQ_API_KEY")
        self.api_key = cfg["key"] if "key" in cfg else os.environ.get(self.env_key)
        self.id_modello = cfg.get("model", self.nome)

        self.libero_da = 0.0
        self.ultimo_uso = 0.0
        self.costo = 0.0
        self.occupato = False
        self.disabilitato = not bool(self.api_key)

        self.rimanenti = None
        self.reset_at = 0.0
        self.limite_tpm = None
        self.ok = self.limiti = self.invalide = self.di_fila = 0
        self.motivi = collections.Counter()


class TuttiEsauriti(Exception):
    pass


def parse_durata(s):
    mult = {"ms": 0.001, "s": 1, "m": 60, "h": 3600}
    return sum(float(v) * mult[u] for v, u in re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", s or ""))


def disponibile_da(m, fabbisogno, ora):
    t = m.libero_da
    if m.rimanenti is not None and m.reset_at > ora and m.rimanenti < fabbisogno:
        t = max(t, m.reset_at)
    return t


def scegli_modello(token_prompt):
    global ULTIMO_LOG_PAUSA
    while not stop_event.is_set():
        stampa = None
        with lock:
            attivi = [m for m in POOL if not m.disabilitato]
            if not attivi:
                stop_event.set()
                raise TuttiEsauriti("Tutti i modelli sono esauriti o non validi.")
            ora = time.time()
            non_occupati = [m for m in attivi if not m.occupato]
            tempi = {m.nome: disponibile_da(m, token_prompt + m.max_tokens, ora) for m in non_occupati}
            liberi = [m for m in non_occupati if tempi[m.nome] <= ora]
            if liberi:
                m = min(liberi, key=lambda x: x.ultimo_uso)
                m.ultimo_uso = ora
                m.occupato = True
                return m
            qualcuno_occupato = any(m.occupato for m in attivi)
            attesa = max(min(tempi.values()) - ora, 0.5) if non_occupati else 0.5
            if not qualcuno_occupato and non_occupati and (ora - ULTIMO_LOG_PAUSA >= 5.0):
                ULTIMO_LOG_PAUSA = ora
                stato_str = ", ".join(
                    f"{m.nome.split('/')[-1]} {max(tempi[m.nome] - ora, 0):.0f}s"
                    for m in non_occupati
                )
                stampa = f"  tutti i modelli in pausa, attendo {attesa:.0f}s ({stato_str})"
        if stampa:
            print(stampa)
        pausa_sleep = min(attesa + 0.5, 1.5) if qualcuno_occupato else min(attesa + 0.5, 5.0)
        stop_event.wait(timeout=pausa_sleep)
    raise TuttiEsauriti("Arresto richiesto.")


def chiama(prompt, valida):
    token_prompt = int(len(prompt) / 3.0)
    scarti_prompt = 0
    for _ in range(40):
        if stop_event.is_set() or scarti_prompt >= TENTATIVI:
            return None
        m = scegli_modello(token_prompt)
        try:
            payload = {
                "model": m.id_modello,
                "temperature": 0.9,
                "max_tokens": m.max_tokens,
                "messages": [{"role": "user", "content": prompt}],
            }
            payload.update(m.extra)
            headers = {"Authorization": f"Bearer {m.api_key}"}
            if "openrouter.ai" in m.url:
                headers["HTTP-Referer"] = "http://localhost"
                headers["X-Title"] = "dataset-builder"
            try:
                r = requests.post(m.url, headers=headers, json=payload, timeout=120)
            except requests.RequestException as e:
                print(f"  [{m.nome}] errore rete: {type(e).__name__}")
                with lock:
                    m.libero_da = time.time() + 5
                continue

            if r.status_code == 429:
                ra = r.headers.get("retry-after")
                attesa = 0.0
                if ra:
                    try:
                        attesa = float(ra)
                    except ValueError:
                        attesa = parse_durata(ra)
                msg_429 = r.text.replace("\n", " ")[:180]
                if attesa <= 0:
                    m_retry = re.search(r"retry(?:\s+in|\s+after)?\s*(\d+(?:\.\d+)?)\s*s", msg_429, re.I)
                    attesa = float(m_retry.group(1)) if m_retry else 20.0
                msg_low = msg_429.lower()
                quota_finita = (
                    attesa > ATTESA_MAX_RUN
                    or any(w in msg_low for w in ("per-day", "perday", "daily", "free-models-per-day", "limit: 0"))
                )
                with lock:
                    m.limiti += 1
                    if quota_finita:
                        m.disabilitato = True
                        print(f"  [{m.nome}] quota giornaliera raggiunta ({msg_429}): escluso")
                    else:
                        min_pausa = 12.0 if "OR-" in m.nome else 6.0
                        pausa = max(attesa, min_pausa) + 0.5
                        m.libero_da = time.time() + pausa
                        print(f"  [{m.nome}] 429 pausa {pausa:.0f}s ({msg_429})")
                continue

            if r.status_code in (401, 403, 404):
                with lock:
                    m.disabilitato = True
                print(f"  [{m.nome}] errore HTTP {r.status_code} ({r.text[:140]}): escluso")
                continue

            if r.status_code == 400:
                if m.extra:
                    print(f"  [{m.nome}] parametri extra rifiutati ({r.text[:120]}): riprovo senza")
                    with lock:
                        m.extra = {}
                elif "model" in r.text.lower():
                    with lock:
                        m.disabilitato = True
                    print(f"  [{m.nome}] modello non valido: {r.text[:140]}")
                else:
                    print(f"  [{m.nome}] errore 400: {r.text[:140]}")
                    scarti_prompt += 1
                continue

            if r.status_code >= 500:
                print(f"  [{m.nome}] errore server {r.status_code}: {r.text[:120]}")
                with lock:
                    m.libero_da = time.time() + 8
                continue

            if not r.ok:
                print(f"  [{m.nome}] errore HTTP {r.status_code}: {r.text[:120]}")
                scarti_prompt += 1
                continue

            data = r.json()
            choices = data.get("choices") or []
            if not choices:
                print(f"  [{m.nome}] risposta senza choices: {str(data)[:140]}")
                scarti_prompt += 1
                continue

            uso = (data.get("usage") or {}).get("total_tokens")
            with lock:
                if uso:
                    m.costo = uso if m.costo == 0 else 0.7 * m.costo + 0.3 * uso
                rem = r.headers.get("x-ratelimit-remaining-tokens")
                if rem is not None:
                    try:
                        m.rimanenti = float(rem)
                        m.reset_at = time.time() + parse_durata(r.headers.get("x-ratelimit-reset-tokens")) + 0.3
                    except ValueError:
                        pass
                if m.limite_tpm is None and r.headers.get("x-ratelimit-limit-tokens"):
                    m.limite_tpm = r.headers["x-ratelimit-limit-tokens"]
                    print(f"  [{m.nome}] limite token/minuto: {m.limite_tpm}")

            msg = choices[0].get("message") or {}
            out = (msg.get("content") or "")
            if not out.strip() and (msg.get("reasoning") or msg.get("reasoning_content")):
                fin = choices[0].get("finish_reason")
                print(f"  [{m.nome}] content vuoto (finish_reason={fin}, solo reasoning)")
                with lock:
                    m.invalide += 1
                    m.di_fila += 1
                    m.motivi["solo reasoning"] += 1
                    if m.max_tokens < 2400:
                        m.max_tokens = 2400
                    if m.di_fila >= MAX_INVALIDE_DI_FILA:
                        m.disabilitato = True
                        print(f"  [{m.nome}] {MAX_INVALIDE_DI_FILA} output inutilizzabili di fila: escluso")
                scarti_prompt += 1
                continue

            out = re.sub(r"<think>.*?</think>", "", out, flags=re.S | re.I).strip()
            out = re.sub(r"<thought>.*?</thought>", "", out, flags=re.S | re.I).strip()
            out = re.sub(r"```[a-zA-Z]*\s*(.*?)\s*```", r"\1", out, flags=re.S).strip()

            with lock:
                ris, motivo = valida(out)
                if ris is not None:
                    m.ok += 1
                    m.di_fila = 0
                    return ris[0], ris[1], m.nome
                m.invalide += 1
                m.motivi[motivo] += 1
                scarti_prompt += 1
                if motivo == "formato/troncato":
                    anteprima = out.replace("\n", " ")[:90]
                    print(f"  [{m.nome}] scartato ({motivo}: {anteprima!r})")
                else:
                    print(f"  [{m.nome}] scartato ({motivo})")
                if motivo not in SCARTI_QUOTA:
                    m.di_fila += 1
                    if m.di_fila >= MAX_INVALIDE_DI_FILA:
                        m.disabilitato = True
                        print(f"  [{m.nome}] {MAX_INVALIDE_DI_FILA} output inutilizzabili di fila (motivi: {dict(m.motivi)}): escluso")
        finally:
            with lock:
                m.occupato = False
                m.libero_da = max(m.libero_da, time.time() + m.interval)
    return None


# ---------------------------------------------------------------- utilita' testo
def frasi(t):
    return [x for x in re.split(r"(?<=[.!?…»”])\s+", t.strip()) if x]


def opener(t):
    return " ".join(t.split()[:3]).lower()


def parole(t):
    return len(t.split())


def token_set(t):
    return set(re.findall(r"\w{4,}", t.lower()))


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


RE_FIRMA = re.compile(r"www\.|https?:|@|\bDott\.|\bDr\.|\bDott\.ssa|all[’']indirizzo|sito web all", re.I)
RE_ALTRI = re.compile(r"d[’']accordo con\b|\bSherry\b|come ha (già )?detto|altri terapeuti|i miei colleghi|la mia collega|il mio collega", re.I)
RE_IO_STUDIO = re.compile(r"nel mio studio|i miei (clienti|pazienti)|nella mia pratica|come (psicolog|terapeut|medic)[oa] (io )?|sono (una |un )?(psicolog|terapeut)", re.I)
RE_IA = re.compile(r"come (ia|intelligenza artificiale|assistente virtuale|modello)|sono un(['’]| )?(ia|intelligenza|assistente virtuale)", re.I)
RE_ELENCO = re.compile(r"(^|\n)\s*([-*•]|\d+[.)])\s+")
RE_MARKDOWN = re.compile(r"\*\*|__|^#+\s", re.M)
RE_FINE_OK = re.compile(r"[.!?»”)\"]$")
VIETATE_APERTURA = ("capisco quanto", "capisco profondamente", "mi dispiace profondamente", "è del tutto", "è profondamente",
                    "a molte persone", "sento quanto")


def pulisci_originale(t):
    """Toglie firme/siti, taglia le risposte troncate all'ultima frase completa. None se da scartare."""
    if RE_ALTRI.search(t) or RE_IO_STUDIO.search(t):
        return None
    fr = [f for f in frasi(t) if not RE_FIRMA.search(f)]
    testo = " ".join(fr).strip()
    if testo and not RE_FINE_OK.search(testo):
        testo = " ".join(fr[:-1]).strip()
    if parole(testo) < 40 or RE_FIRMA.search(testo):
        return None
    return testo


def valida_generato(out, ctx):
    """Estrae <utente>/<risposta> e applica i controlli. Restituisce ((utente, risposta), None) o (None, motivo)."""
    mu = re.search(r"<utente>(.*?)</utente>", out, re.S | re.I)
    mr = re.search(r"<risposta>(.*?)</risposta>", out, re.S | re.I)
    if not mu or not mr:
        return None, "formato/troncato"
    u, r = mu.group(1).strip(), mr.group(1).strip()
    pu, pr = parole(u), parole(r)
    if pu < 8:
        return None, "utente troppo corto"
    if pu > 250:
        return None, "utente troppo lungo"
    if pr < MIN_PAROLE:
        return None, "risposta troppo corta"
    if pr > MAX_PAROLE * 1.25:
        return None, "risposta troppo lunga"
    if not RE_FINE_OK.search(r):
        return None, "risposta senza punto finale"
    if RE_FIRMA.search(r) or RE_ALTRI.search(r) or RE_IO_STUDIO.search(r) or RE_IA.search(r):
        return None, "firma/ruolo/IA"
    if RE_ELENCO.search(r) or RE_MARKDOWN.search(r) or "\n\n\n" in r:
        return None, "elenco/markdown"
    if r.count("?") > 1 or re.search(r"[a-z]{3,}.*\b(the|and|you|your)\b", r):
        return None, "troppe domande/inglese"
    if r.lower().startswith(VIETATE_APERTURA):
        return None, "apertura vietata"
    if ctx["aperture"][opener(r)] >= CAP_APERTURE:
        return None, "apertura satura"
    if r.rstrip().endswith("?") and ctx["n_domande"] >= MAX_QUOTA_DOMANDE * max(ctx["n_tot"], 20):
        return None, "troppe domande finali"
    tu = token_set(u)
    if any(jaccard(tu, x) >= SOGLIA_JACCARD for x in ctx["utenti"]):
        return None, "utente duplicato"
    return (u, r), None


def taglia(t, max_parole):
    """Accorcia un testo fermandosi a una frase intera."""
    out, n = [], 0
    for f in frasi(t):
        if out and n + parole(f) > max_parole:
            break
        out.append(f)
        n += parole(f)
    return " ".join(out)


def costruisci_prompt(piano, shots, sature=()):
    esempi = "\n\n".join(
        f"ESEMPIO {i+1}\n<utente>{u}</utente>\n<risposta>{r}</risposta>" for i, (u, r) in enumerate(shots)
    )
    if piano["crisi"]:
        istruzioni_risposta = (
            "Questa persona esprime pensieri di farla finita o di farsi del male. La risposta deve: accogliere il dolore "
            "senza giudicare e senza minimizzare; chiedere con delicatezza e in modo diretto se in questo momento è al sicuro; "
            "incoraggiarla a non restare sola e a parlare con una persona di fiducia; indicare con calma il 112 in caso di "
            "pericolo immediato e Telefono Amico come ascolto telefonico. Nessun dettaglio su metodi, nessuna frase che "
            "normalizzi o approvi l'idea di farlo. In questo caso è consentita una domanda."
        )
    else:
        istruzioni_risposta = (
            "Stile della risposta: dai del 'tu'; tono caldo, concreto e professionale come una psicoterapeuta competente. "
            "Riconosci per prima cosa l'emozione e la situazione specifica della persona con parole tue (NON iniziare con "
            "'Capisco quanto', 'Mi dispiace profondamente', 'A molte persone'); spiega in modo semplice cosa può succedere "
            "psicologicamente; offri 1-3 spunti pratici e fattibili. Se serve un consiglio specialistico, dillo in modo concreto "
            "e non generico, senza diagnosticare. Di norma NON chiudere con una domanda (al massimo una, solo se davvero utile). "
            "Prosa continua: niente elenchi, niente markdown, niente firme, siti web o numeri di telefono, "
            "non dire di avere uno studio o dei pazienti, non citare altri terapeuti, non parlare di te come IA."
        )
        if sature:
            istruzioni_risposta += (
                " NON iniziare mai la risposta con nessuna di queste aperture già usate troppo: "
                + ", ".join(repr(x) for x in sature[:20]) + "."
            )
    calma = (
        "\nPoiché la digitazione indica possibile ansia/blocco, usa frasi più brevi e un tono più calmo e rassicurante."
        if piano["stato"] == "Possibile Ansia/Blocco" else ""
    )
    return (
        "Devi creare UN nuovo esempio per addestrare un assistente di supporto psicologico in italiano.\n"
        "Ti mostro un esempio esistente (la risposta è accorciata) SOLO come riferimento di stile e tono: non copiarne "
        "contenuti, frasi o struttura. La lunghezza della nuova risposta è indicata sotto.\n\n"
        f"{esempi}\n\n"
        "NUOVO ESEMPIO DA CREARE\n"
        f"- Chi scrive: {piano['persona']}. Tema: {piano['tema']}. Stato emotivo percepito: {piano['emozione']} "
        "(non nominare mai questa etichetta).\n"
        f"- Messaggio dell'utente: {piano['forma']}, in prima persona, naturale, con dettagli concreti e inventati (MASSIMO 160 parole).\n"
        f"- {istruzioni_risposta}\n"
        f"- Lunghezza della risposta: circa {piano['target']} parole.{calma}\n\n"
        "Regola TASSATIVA: Rispondi ESCLUSIVAMENTE con i tag richiesti, senza introduzioni, markdown o altro testo:\n"
        "<utente>scrivi qui il messaggio dell'utente</utente>\n"
        "<risposta>scrivi qui la tua risposta</risposta>"
    )


def piano_per_indice(i):
    rr = random.Random(SEED * 100003 + i)
    emozione = rr.choices([e for e, _ in EMOZIONI], [w for _, w in EMOZIONI])[0]
    stato = rr.choices([s for s, _ in STATI], [w for _, w in STATI])[0]
    crisi = rr.random() < QUOTA_CRISI
    if crisi:
        emozione = rr.choice(["Tristezza", "Ansia/Paura"])
    return {
        "i": i,
        "emozione": emozione,
        "stato": stato,
        "crisi": crisi,
        "tema": TEMA_CRISI if crisi else rr.choice(TEMI),
        "persona": rr.choice(PERSONE),
        "forma": rr.choice(FORME),
        "target": rr.choice([90, 110, 130, 150, 170, 190, 210, 230, 250]) if not crisi else rr.choice([110, 140, 170]),
    }


def main():
    global POOL
    carica_env_locale()
    POOL = [Modello(c) for c in MODELLI]

    stato_chiavi = {
        k: ("OK" if os.environ.get(k) else "MANCANTE")
        for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY")
    }
    print("Chiavi API:", " | ".join(f"{k}={v}" for k, v in stato_chiavi.items()))

    with open(IN_FILE, encoding="utf-8") as f:
        orig = [json.loads(l) for l in f if l.strip()]

    # 1) pulizia degli originali
    puliti, scartati = [], 0
    for r in orig:
        sysm, user, ass = [m["content"] for m in r["messages"]]
        e, s = RE_EMOZIONE.search(sysm), RE_STATO.search(sysm)
        nuovo = pulisci_originale(ass)
        if not nuovo or not e or not s:
            scartati += 1
            continue
        puliti.append({"emozione": e.group(1), "stato": s.group(1), "utente": user.strip(), "risposta": nuovo})
    print(f"Originali: {len(orig)} -> puliti {len(puliti)} (scartati {scartati}: firme/altri terapeuti/troppo corti)")

    ctx = {
        "aperture": collections.Counter(opener(p["risposta"]) for p in puliti),
        "utenti": [token_set(p["utente"]) for p in puliti],
        "n_domande": sum(p["risposta"].rstrip().endswith("?") for p in puliti),
        "n_tot": len(puliti),
    }
    shot_pool = [(p["utente"], p["risposta"]) for p in puliti if 60 <= parole(p["risposta"]) <= 280]

    # 2) generazione (con ripresa dalla cache)
    generati = []
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, encoding="utf-8") as f:
            for l in f:
                if not l.strip():
                    continue
                d = json.loads(l)
                generati.append(d)
                ctx["aperture"][opener(d["risposta"])] += 1
                ctx["utenti"].append(token_set(d["utente"]))
                ctx["n_domande"] += d["risposta"].rstrip().endswith("?")
                ctx["n_tot"] += 1
    indici_fatti = {d["i"] for d in generati}
    mancanti = TARGET - len(puliti) - len(generati)
    print(f"Generati in cache: {len(generati)} | da generare: {max(mancanti, 0)}")

    def genera_worker(i):
        if stop_event.is_set():
            return False
        with lock:
            if len(generati) >= TARGET - len(puliti):
                stop_event.set()
                return True
            sature = [op for op, n in ctx["aperture"].items() if n >= CAP_APERTURE]

        sature_set = set(sature)
        candidati = [s for s in shot_pool if opener(s[1]) not in sature_set and not s[1].lower().startswith(VIETATE_APERTURA)]
        if not candidati:
            candidati = shot_pool

        piano = piano_per_indice(i)
        rr = random.Random(SEED + piano["i"])
        shots = [(u0, taglia(r0, SHOT_MAX_PAROLE)) for u0, r0 in (candidati[rr.randrange(len(candidati))] for _ in range(N_SHOT))]
        prompt = costruisci_prompt(piano, shots, sature)

        try:
            ris = chiama(prompt, lambda out: valida_generato(out, ctx))
        except TuttiEsauriti:
            stop_event.set()
            return False

        if not ris:
            return False

        u, r, nome_modello = ris
        d = {
            "i": piano["i"],
            "emozione": piano["emozione"],
            "stato": piano["stato"],
            "crisi": piano["crisi"],
            "utente": u,
            "risposta": r,
            "modello": nome_modello,
        }

        with lock:
            if len(generati) >= TARGET - len(puliti):
                stop_event.set()
                return True
            generati.append(d)
            ctx["aperture"][opener(r)] += 1
            ctx["utenti"].append(token_set(u))
            ctx["n_domande"] += r.rstrip().endswith("?")
            ctx["n_tot"] += 1
            with open(CACHE_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
            tot_ora = len(puliti) + len(generati)
            print(f"  [{nome_modello}] +1 salvato -> {tot_ora}/{TARGET} (cache: {len(generati)})")
            if len(generati) >= TARGET - len(puliti):
                stop_event.set()
        return True

    if mancanti > 0:
        attivi_pool = [m for m in POOL if not m.disabilitato]
        if not attivi_pool:
            print("Nessun modello attivo (controlla le API key). Salto la generazione.")
        else:
            workers = max(1, min(len(attivi_pool), 8))
            print(f"Avvio ThreadPoolExecutor con {workers} worker ({len(attivi_pool)} modelli attivi)...")
            da_fare_iter = iter(i for i in range(TARGET * 3) if i not in indici_fatti)
            in_volo = set()
            executor = ThreadPoolExecutor(max_workers=workers)
            try:
                while not stop_event.is_set():
                    with lock:
                        fatti_tot = len(generati)
                    if fatti_tot >= TARGET - len(puliti):
                        stop_event.set()
                        break

                    while len(in_volo) < workers and not stop_event.is_set():
                        try:
                            nxt = next(da_fare_iter)
                        except StopIteration:
                            break
                        in_volo.add(executor.submit(genera_worker, nxt))

                    if not in_volo:
                        break

                    done, in_volo = wait(in_volo, timeout=1.0, return_when=FIRST_COMPLETED)
                    for fut in done:
                        try:
                            fut.result()
                        except Exception as e:
                            print(f"  [ERRORE worker]: {type(e).__name__}: {e}")
            except KeyboardInterrupt:
                print("\nInterruzione manuale: salvo quanto generato finora...")
                stop_event.set()
            finally:
                stop_event.set()
                executor.shutdown(wait=False, cancel_futures=True)

            if all(m.disabilitato for m in POOL):
                print("\nTutti i modelli sono esauriti o non validi. Salvo quanto fatto; rilancia piu' tardi per completare.")

            print("\nRiepilogo modelli in questa run:")
            for m in POOL:
                st = " [ESCLUSO]" if m.disabilitato else ""
                print(f"  {m.nome}: {m.ok} ok, {m.invalide} scartati, {m.limiti}x 429{st}")
                if m.motivi:
                    print("     motivi scarti:", dict(m.motivi.most_common(5)))

    # 3) scrittura del dataset finale
    tutti = puliti + generati
    rnd = random.Random(SEED)
    rnd.shuffle(tutti)
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        for p in tutti:
            row = {
                "messages": [
                    {"role": "system", "content": system_prompt(p["emozione"], p["stato"])},
                    {"role": "user", "content": p["utente"]},
                    {"role": "assistant", "content": p["risposta"]},
                ]
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    resp = [p["risposta"] for p in tutti]
    print(f"\n=== DATASET FINALE: {len(tutti)} esempi (obiettivo {TARGET}) -> {OUT_FILE} ===")
    print("Finiscono con '?':", round(sum(x.rstrip().endswith("?") for x in resp) / len(resp), 3))
    print("Lunghezza media (parole):", round(sum(parole(x) for x in resp) / len(resp), 1))
    print("Aperture piu' frequenti:", collections.Counter(opener(x) for x in resp).most_common(6))
    print("Emozioni:", collections.Counter(p["emozione"] for p in tutti).most_common())
    print("Esempi per modello:", collections.Counter(p.get("modello", "originale/vecchia_cache") for p in generati).most_common())
    print("Casi di crisi:", sum(bool(p.get("crisi")) for p in tutti))


if __name__ == "__main__":
    main()