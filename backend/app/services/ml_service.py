"""Servizio di inferenza Machine Learning locale e guardrail clinici di sicurezza."""

from pathlib import Path
from typing import Tuple
import traceback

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

# ---------------------------------------------------------
# 1. RANDOM FOREST COMPORTAMENTALE
# ---------------------------------------------------------
RF_PATH = BASE_DIR / "modello_rf" / "modello_metadati.pkl"
modello_rf = None
try:
    if RF_PATH.exists() and joblib is not None:
        modello_rf = joblib.load(str(RF_PATH))
        print(">>> RANDOM FOREST CARICATO CON SUCCESSO <<<")
    else:
        print(f"File Random Forest non trovato o joblib assente: {RF_PATH}")
except Exception as e:
    modello_rf = None
    print(f"Errore nel caricamento del Random Forest: {e}")


# ---------------------------------------------------------
# 2. CLASSIFICATORE EMOTIVO (BERT LOCALE + FALLBACK NLP CLOUD)
# ---------------------------------------------------------
BERT_DIR = BASE_DIR / "modello_bert_classifier"
modello_bert = None
tokenizer = None
modello_nlp_fallback = None

_has_bert_weights = (
    (BERT_DIR / "model.safetensors").exists()
    or (BERT_DIR / "pytorch_model.bin").exists()
)

if (
    _has_bert_weights
    and torch is not None
    and AutoTokenizer is not None
    and AutoModelForSequenceClassification is not None
):
    try:
        tokenizer = AutoTokenizer.from_pretrained(str(BERT_DIR), use_fast=True, local_files_only=True)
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
    csv_path = BERT_DIR / "dataset_bert_italiano.csv"
    if csv_path.exists():
        try:
            import pandas as pd
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import Pipeline

            df_emo = pd.read_csv(csv_path).dropna(subset=["testo", "etichetta"])
            modello_nlp_fallback = Pipeline([
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=15000, sublinear_tf=True)),
                ("clf", LogisticRegression(class_weight="balanced", max_iter=500, C=1.5)),
            ])
            modello_nlp_fallback.fit(df_emo["testo"].astype(str), df_emo["etichetta"].astype(str))
            print(
                f">>> CLASSIFICATORE EMOTIVO NLP FALLBACK ADDESTRATO SU {len(df_emo)} ESEMPI CLINICI <<<"
            )
        except Exception as e:
            modello_nlp_fallback = None
            print(f"Errore nell'inizializzazione del classificatore NLP fallback: {e}")
    else:
        print(f"Dataset classificatore emotivo non trovato: {csv_path}")

bert_o_nlp_attivo: bool = (modello_bert is not None) or (modello_nlp_fallback is not None)


def analizza_comportamento_sync(secondi: float, correzioni: int, cps: float) -> Tuple[str, float]:
    """Inferenza CPU-bound con il modello Random Forest sui parametri di digitazione."""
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
