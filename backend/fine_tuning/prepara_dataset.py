import os
import pandas as pd
from datasets import load_dataset
import deepl
import time

# 1. Recupero chiave DeepL dalle variabili d'ambiente
DEEPL_API_KEY = os.getenv("DEEPL_API_KEY")
if not DEEPL_API_KEY:
    raise ValueError("DEEPL_API_KEY non trovata nelle variabili d'ambiente. Impostala prima di eseguire lo script.")

translator = deepl.Translator(DEEPL_API_KEY)

# 2. Mappatura completa nelle 6 macro-categorie cliniche
mappa_emozioni = {
    "anxious": "Ansia/Paura", "apprehensive": "Ansia/Paura", "terrified": "Ansia/Paura", "jittery": "Ansia/Paura",
    "sad": "Tristezza/Sconforto", "devastated": "Tristezza/Sconforto", "lonely": "Tristezza/Sconforto", "disappointed": "Tristezza/Sconforto", "nostalgic": "Tristezza/Sconforto",
    "angry": "Rabbia/Frustrazione", "furious": "Rabbia/Frustrazione", "disgusted": "Rabbia/Frustrazione", "jealous": "Rabbia/Frustrazione", "annoyed": "Rabbia/Frustrazione",
    "ashamed": "Vergogna/Senso di Colpa", "embarrassed": "Vergogna/Senso di Colpa", "guilty": "Vergogna/Senso di Colpa",
    "joyful": "Serenità/Fiducia", "hopeful": "Serenità/Fiducia", "confident": "Serenità/Fiducia", "prepared": "Serenità/Fiducia", "content": "Serenità/Fiducia",
    "caring": "Affetto/Connessione", "trusting": "Affetto/Connessione", "faithful": "Affetto/Connessione", "grateful": "Affetto/Connessione"
}

print("Scaricamento del dataset da Hugging Face...")
dataset = load_dataset("facebook/empathetic_dialogues")
df_train = dataset['train'].to_pandas()

# Teniamo solo la prima riga di ogni conversazione (l'utente che parla)
df_utenti = df_train.drop_duplicates(subset=['conv_id'], keep='first').copy()

# 3. Pulizia e limitazione intelligente per salvare i caratteri gratuiti
print("Filtraggio e mappatura etichette...")
df_utenti['macro_categoria'] = df_utenti['context'].map(mappa_emozioni)
df_filtrato = df_utenti.dropna(subset=['macro_categoria']).copy()

# LIMITIAMO A 8000 RIGHE (~400.000 caratteri) per stare tranquilli nel tetto mensile
df_filtrato = df_filtrato.head(8000)

# Correggiamo la virgola speciale usata da Facebook nel dataset
testi_da_tradurre = df_filtrato['prompt'].str.replace("_comma_", ",").tolist()
etichette = df_filtrato['macro_categoria'].tolist()

print(f"Inizio traduzione di {len(testi_da_tradurre)} frasi con DeepL. Ci vorranno pochissimi minuti...")

# 4. Traduzione a blocchi (più veloce ed efficiente)
testi_tradotti = []
dimensione_blocco = 100 # Invia 100 frasi per volta all'API

for i in range(0, len(testi_da_tradurre), dimensione_blocco):
    blocco = testi_da_tradurre[i:i+dimensione_blocco]
    try:
        # target_lang "IT" sta per Italiano
        risultati = translator.translate_text(blocco, target_lang="IT")
        # Estraiamo solo la stringa di testo dall'oggetto risultato di DeepL
        testi_tradotti.extend([r.text for r in risultati])
        print(f"Tradotte {len(testi_tradotti)} / {len(testi_da_tradurre)} frasi...")
        time.sleep(0.5) # Piccola pausa di sicurezza
    except Exception as e:
        print(f"Errore durante la traduzione: {e}")
        break

# 5. Salvataggio finale
df_finale = pd.DataFrame({
    "testo": testi_tradotti,
    "etichetta": etichette[:len(testi_tradotti)]
})

df_finale.to_csv("dataset_bert_italiano.csv", index=False)
print("\nFinito! Il file 'dataset_bert_italiano.csv' è pronto per il Fine-Tuning.")