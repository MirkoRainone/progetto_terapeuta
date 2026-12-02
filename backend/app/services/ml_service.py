"""Servizio di inferenza Machine Learning locale e guardrail clinici di sicurezza."""

import os
from pathlib import Path
import threading
import traceback
from typing import Tuple

try:
    import torch
except ImportError:
    torch = None

try:
    import joblib
except ImportError:
    joblib = None

try:
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
except Exception:
    AutoTokenizer = None
    AutoModelForSequenceClassification = None

BASE_DIR = Path(__file__).resolve().parent.parent.parent
RF_PATH = BASE_DIR / "modello_rf" / "modello_metadati.pkl"
BERT_DIR = BASE_DIR / "modello_bert_classifier"
NLP_FALLBACK_CACHE_PATH = BERT_DIR / "modello_nlp_fallback.pkl"

modello_rf = None
modello_bert = None
tokenizer = None
modello_nlp_fallback = None
bert_o_nlp_attivo: bool = False

_modelli_pronti_event = threading.Event()

_has_bert_weights = (
    (BERT_DIR / "model.safetensors").exists()
    or (BERT_DIR / "pytorch_model.bin").exists()
)


def _addestra_nlp_fallback():
    """Addestra la pipeline leggera TF-IDF + LogisticRegression sul dataset italiano."""
    csv_path = BERT_DIR / "dataset_bert_italiano.csv"
    if not csv_path.exists():
        print(f"Dataset classificatore emotivo non trovato: {csv_path}")
        return None

    import pandas as pd
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline

    df_emo = pd.read_csv(csv_path).dropna(subset=["testo", "etichetta"])
    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=15000, sublinear_tf=True)),
        ("clf", LogisticRegression(class_weight="balanced", max_iter=500, C=1.5)),
    ])
    pipeline.fit(df_emo["testo"].astype(str), df_emo["etichetta"].astype(str))
    print(
        f">>> CLASSIFICATORE EMOTIVO NLP FALLBACK ADDESTRATO SU {len(df_emo)} ESEMPI CLINICI <<<"
    )
    return pipeline


def _carica_modelli_sync() -> None:
    """Carica i modelli ML (Random Forest + BERT o cache NLP) senza bloccare Uvicorn in produzione."""
    global modello_rf, modello_bert, tokenizer, modello_nlp_fallback, bert_o_nlp_attivo

    try:
        try:
            if RF_PATH.exists() and joblib is not None:
                modello_rf = joblib.load(str(RF_PATH))
                print(">>> RANDOM FOREST CARICATO CON SUCCESSO <<<")
            else:
                print(f"File Random Forest non trovato o joblib assente: {RF_PATH}")
        except Exception as e:
            modello_rf = None
            print(f"Errore nel caricamento del Random Forest: {e}")

        if (
            _has_bert_weights
            and torch is not None
            and AutoTokenizer is not None
            and AutoModelForSequenceClassification is not None
        ):
            try:
                tokenizer = AutoTokenizer.from_pretrained(
                    str(BERT_DIR), use_fast=True, local_files_only=True
                )
                modello_bert = AutoModelForSequenceClassification.from_pretrained(
                    str(BERT_DIR), local_files_only=True
                )
                print(">>> MODELLO CLINICO BERT CARICATO CON SUCCESSO! <<<")
            except Exception as e:
                modello_bert = None
                tokenizer = None
                print(f"Errore nel caricamento del modello BERT: {e}")
                traceback.print_exc()

        if modello_bert is None:
            if NLP_FALLBACK_CACHE_PATH.exists() and joblib is not None:
                try:
                    modello_nlp_fallback = joblib.load(str(NLP_FALLBACK_CACHE_PATH))
                    print(">>> CLASSIFICATORE EMOTIVO NLP CARICATO DA CACHE PRE-BUILD <<<")
                except Exception as e:
                    modello_nlp_fallback = None
                    print(f"Errore caricamento cache NLP ({e}), riaddestramento in corso...")

            if modello_nlp_fallback is None:
                try:
                    modello_nlp_fallback = _addestra_nlp_fallback()
                except Exception as e:
                    modello_nlp_fallback = None
                    print(f"Errore nell'inizializzazione del classificatore NLP fallback: {e}")

        bert_o_nlp_attivo = (modello_bert is not None) or (modello_nlp_fallback is not None)
    finally:
        _modelli_pronti_event.set()


def modelli_pronti() -> bool:
    return _modelli_pronti_event.is_set()


def attendi_modelli(timeout: float = 15.0) -> bool:
    return _modelli_pronti_event.wait(timeout=timeout)


def prepara_nlp_fallback_cache() -> bool:
    """Pre-addestra e salva la pipeline NLP in .pkl durante il docker build per cold-start istantanei."""
    if joblib is None:
        return False
    attendi_modelli(timeout=120.0)
    pipeline = modello_nlp_fallback
    if pipeline is None:
        pipeline = _addestra_nlp_fallback()
    if pipeline is None:
        return False
    joblib.dump(pipeline, str(NLP_FALLBACK_CACHE_PATH), compress=3)
    print(f">>> CACHE NLP SALVATA IN {NLP_FALLBACK_CACHE_PATH} <<<")
    return True


if _has_bert_weights and not os.getenv("RENDER"):
    _carica_modelli_sync()
else:
    threading.Thread(target=_carica_modelli_sync, daemon=True).start()


def analizza_comportamento_sync(secondi: float, correzioni: int, cps: float) -> Tuple[str, float]:
    """Inferenza CPU-bound con il modello Random Forest sui parametri di digitazione."""
    attendi_modelli(timeout=15.0)
    if modello_rf is None:
        return "Regolare", 0.0
    try:
        import pandas as pd

        durata_effettiva = max(secondi, 0.1)
        cps_effettivo = min(cps, 100.0) if cps > 0 else (1.0 / durata_effettiva)

        features = pd.DataFrame([{
            "secondi_digitazione": durata_effettiva,
            "numero_correzioni": max(correzioni, 0),
            "caratteri_al_secondo": cps_effettivo,
        }])
        probabilita_ansia = float(modello_rf.predict_proba(features)[0][1])
        stato_fisico = "Possibile Ansia/Blocco" if probabilita_ansia > 0.75 else "Regolare"
        return stato_fisico, probabilita_ansia
    except Exception as e:
        print(f"Errore inferenza Random Forest: {e}")
        return "Regolare", 0.0


def analizza_emozione_testo_sync(testo: str) -> str:
    """Classifica l'emozione del testo italiano tramite BERT locale o fallback TF-IDF."""
    if not testo or not testo.strip():
        return "Sconosciuta"

    attendi_modelli(timeout=15.0)

    if modello_bert is not None and tokenizer is not None and torch is not None:
        try:
            inputs = tokenizer(testo, return_tensors="pt", truncation=True, max_length=512)
            with torch.no_grad():
                outputs = modello_bert(**inputs)
            predicted_id = outputs.logits.argmax().item()
            return modello_bert.config.id2label.get(predicted_id, "Sconosciuta")
        except Exception as e:
            print(f"Errore inferenza BERT: {e}")

    if modello_nlp_fallback is not None:
        try:
            predizione = modello_nlp_fallback.predict([testo])[0]
            return str(predizione)
        except Exception as e:
            print(f"Errore inferenza NLP fallback: {e}")

    return "Sconosciuta"


# ---------------------------------------------------------
# 3. GUARDRAIL CLINICO PER CRISI ACUTE
# ---------------------------------------------------------
CRISI_KEYWORDS = [
    "suicid", "uccidermi", "farla finita", "ammazzarmi", "togliermi la vita",
    "non voglio più vivere", "tagliarmi", "autolesion",
]


def rileva_crisi_acuta(testo: str) -> bool:
    """Rileva parole chiave associate a rischio autolesivo o crisi emotiva acuta."""
    testo_lower = testo.lower()
    return any(k in testo_lower for k in CRISI_KEYWORDS)
