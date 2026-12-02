"""Servizio RAG leggero (TF-IDF + Cosine Similarity) per protocolli CBT e memoria episodica multi-tenant."""

import json
from pathlib import Path
from typing import Dict, List, Optional

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from app import models

KNOWLEDGE_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "protocolli_clinici.json"

_protocolli_cache: Optional[List[Dict]] = None
_vectorizer_protocolli: Optional[TfidfVectorizer] = None
_matrix_protocolli = None


def _carica_indice_protocolli() -> None:
    """Carica e indicizza una sola volta i protocolli clinici in memoria (~<5 MB RAM)."""
    global _protocolli_cache, _vectorizer_protocolli, _matrix_protocolli
    if _protocolli_cache is not None:
        return

    if not KNOWLEDGE_PATH.exists():
        _protocolli_cache = []
        return

    with open(KNOWLEDGE_PATH, "r", encoding="utf-8") as f:
        _protocolli_cache = json.load(f)

    corpus = []
    for p in _protocolli_cache:
        testo = " ".join([
            p.get("titolo", ""),
            p.get("categoria_emotiva", ""),
            " ".join(p.get("tags", [])),
            p.get("quando_usarlo", ""),
            " ".join(p.get("passi_pratici", [])),
        ])
        corpus.append(testo)

    if corpus:
        _vectorizer_protocolli = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        _matrix_protocolli = _vectorizer_protocolli.fit_transform(corpus)


def cerca_protocolli_clinici(query: str, emozione: str = "", top_k: int = 2) -> List[Dict]:
    """Recupera i protocolli clinici/CBT piu' pertinenti alla richiesta ed emozione dell'utente."""
    _carica_indice_protocolli()
    if not _protocolli_cache:
        return []

    query_combinata = f"{query or ''} {emozione or ''}".strip()
    if not query_combinata or _vectorizer_protocolli is None or _matrix_protocolli is None:
        return _protocolli_cache[:top_k]

    try:
        q_vec = _vectorizer_protocolli.transform([query_combinata])
        scores = cosine_similarity(q_vec, _matrix_protocolli).flatten()
    except ValueError:
        scores = [0.0] * len(_protocolli_cache)

    ranked_indices = sorted(range(len(_protocolli_cache)), key=lambda i: float(scores[i]), reverse=True)
    max_score = float(scores[ranked_indices[0]]) if ranked_indices else 0.0

    # Fallback sulla categoria emotiva se il match lessicale diretto e' debole
    if max_score < 0.05 and emozione:
        emo_lower = emozione.lower()
        per_emozione = [
            p for p in _protocolli_cache
            if p.get("categoria_emotiva", "").lower() == emo_lower
        ]
        if per_emozione:
            return per_emozione[:top_k]

    return [_protocolli_cache[i] for i in ranked_indices[:top_k]]


def cerca_sedute_precedenti(
    db: Session,
    utente_id: int,
    sessione_corrente_id: int,
    query: str,
    top_k: int = 3,
) -> List[Dict]:
    """RAG episodica multi-tenant: cerca solo nei messaggi di sedute passate dell'utente autenticato."""
    righe = (
        db.query(models.Messaggio, models.Sessione.titolo)
        .join(models.Sessione, models.Messaggio.sessione_id == models.Sessione.id)
        .filter(
            models.Messaggio.utente_id == utente_id,
            models.Messaggio.sessione_id != sessione_corrente_id,
        )
        .order_by(models.Messaggio.id.desc())
        .limit(200)
        .all()
    )

    if not righe:
        return []

    def formatta_riga(msg: models.Messaggio, titolo_seduta: str, score: Optional[float] = None) -> Dict:
        data_str = msg.created_at.strftime("%d/%m/%Y %H:%M") if msg.created_at else ""
        risposta_sintesi = (msg.risposta_ai or "").strip()
        if len(risposta_sintesi) > 280:
            risposta_sintesi = risposta_sintesi[:277] + "..."
        item = {
            "seduta": titolo_seduta,
            "data": data_str,
            "emozione_rilevata": msg.emozione_rilevata,
            "messaggio_utente": msg.testo_utente,
            "sintesi_risposta": risposta_sintesi,
        }
        if score is not None:
            item["rilevanza"] = round(float(score), 3)
        return item

    query_clean = (query or "").strip()
    if not query_clean:
        return [formatta_riga(msg, titolo) for msg, titolo in righe[:top_k]]

    corpus = [f"{msg.testo_utente or ''} {msg.risposta_ai or ''} {titolo or ''}" for msg, titolo in righe]

    try:
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        tfidf_mat = vec.fit_transform(corpus)
        q_vec = vec.transform([query_clean])
        scores = cosine_similarity(q_vec, tfidf_mat).flatten()
        ranked_indices = sorted(range(len(righe)), key=lambda i: float(scores[i]), reverse=True)
        max_score = float(scores[ranked_indices[0]]) if ranked_indices else 0.0
    except ValueError:
        max_score = 0.0
        ranked_indices = []

    # Se la query e' generica (es. "di cosa abbiamo parlato l'ultima volta?"), restituisce gli ultimi scambi cronologici
    if max_score < 0.05 or not ranked_indices:
        return [formatta_riga(msg, titolo) for msg, titolo in righe[:top_k]]

    risultati = []
    for idx in ranked_indices[:top_k]:
        msg, titolo = righe[idx]
        risultati.append(formatta_riga(msg, titolo, score=float(scores[idx])))
    return risultati
