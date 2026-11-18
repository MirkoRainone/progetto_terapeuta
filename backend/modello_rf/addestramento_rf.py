import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GridSearchCV, KFold, cross_val_predict, cross_val_score
import joblib
from sklearn.metrics import (
    confusion_matrix,
    log_loss,
)  # Importa le metriche per valutare gli errori del modello
file_dati = "dati_metadati.csv"
try:
    df = pd.read_csv(file_dati)
except FileNotFoundError:
    print(f"Errore: File '{file_dati}' non trovato.")
    exit()

# 1. PREPARAZIONE DELLE VARIABILI OGGETTIVE
# Il modello ora si ciba della trinità clinica: tempo, correzioni e velocità
X = df[["secondi_digitazione", "numero_correzioni", "caratteri_al_secondo"]] 
y = df["target"]  # 0 = Normale, 1 = Esitazione/Ansia

# 2. CONFIGURAZIONE DEL TORNEO
k = 5
kf = KFold(n_splits=k, shuffle=True, random_state=42)

modello_base = RandomForestClassifier(class_weight="balanced", random_state=42)
griglia_prove = {
    "n_estimators": [50, 100, 200],
    "max_depth": [3, 5, 8, None],
}

print("Inizio il torneo per trovare la configurazione perfetta sulle nuove metriche...")
grid = GridSearchCV(
    estimator=modello_base,
    param_grid=griglia_prove,
    cv=kf,
    scoring="accuracy",
    n_jobs=-1
)

# 3. VIA ALLA GARA
grid.fit(X, y)
modello_vincente = grid.best_estimator_
risultati_torneo = {}



   
   


# Stampiamo a video i dettagli della vittoria:
print(
    f"Miglior combinazione trovata: {grid.best_params_}"
)  # Stampa la ricetta esatta (es. C=0.5 e unigrammi)
print(
    f"Accuracy Media Ottimizzata:   {grid.best_score_:.2f}"
)  # Stampa il voto di accuratezza più alto raggiunto dal campione

# B) Calcolo Log Loss (Usando il best_model appena incoronato campione!)
# Chiede al modello campione di fare l'esame di convalida incrociata e restituire le probabilità decimali
y_pred_proba = cross_val_predict(
    grid.best_estimator_, X, y, cv=kf, method="predict_proba"
)
loss = log_loss(
    y, y_pred_proba
)  # Confronta le probabilità calcolate con la realtà (y) per valutare l'arroganza
print(
    f"Log Loss Ottimizzata:         {loss:.4f}"
)  # Stampa il punteggio Log Loss con 4 decimali

# C) Matrice di Confusione (Usando le previsioni secche 0 e 1 del best_model)
# Chiede al modello campione di fare l'esame e restituire le diagnosi nette (0 o 1) per ogni paziente
y_pred = cross_val_predict(grid.best_estimator_, X, y, cv=kf)
print(
    "\nMatrice di Confusione Finale:"
)  # Stampa il titolo della matrice andando a capo
print(
    confusion_matrix(y, y_pred)
)  # Stampa la griglia con i Veri/Falsi Positivi e Negativi

print("\n==========================================")
print(f" TORNEO CONCLUSO! VINCITORE TROVATO:")
print(f" Parametri perfetti: {grid.best_params_}")
print(f" Accuratezza media:  {grid.best_score_:.2f}")
print("==========================================\n")

# 4. SALVATAGGIO
nome_file_export = "modello_metadati.pkl"
joblib.dump(modello_vincente, nome_file_export)
print(f"Cervello clinico salvato con successo come '{nome_file_export}'.")