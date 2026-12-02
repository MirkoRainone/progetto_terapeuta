FROM python:3.11-slim

WORKDIR /app

# Installa prima le dipendenze ML
COPY backend/requirements-ml.txt .
RUN pip install --no-cache-dir -r requirements-ml.txt

# Installa le dipendenze web/API
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copia il codice del backend
COPY backend/ .

# Pre-addestra la cache NLP leggera durante il build per avvii istantanei su Render
RUN python -c "from app.services.ml_service import prepara_nlp_fallback_cache; prepara_nlp_fallback_cache()"

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
