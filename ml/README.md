# The ML model: what is here and where it lives

HealthTrack's AI/ML piece is a **Random Forest classifier** that maps a set of symptoms to the
closest matching condition pattern. It is trained from scratch by this project's own training
script on a public Kaggle dataset (see `data/DATASET.md`). It runs fully offline on your own
machine, with no paid API and no external service.

## Where the model file is

```
ml/model_artifacts/random_forest.joblib   <- the trained model (this is the model file)
ml/model_artifacts/metadata.json          <- version, data shape, measured accuracy, provenance
```

`random_forest.joblib` contains the fitted scikit-learn `RandomForestClassifier` (280 trees), the
label encoder for the 41 condition names, and the ordered list of the 132 symptom features.
It is a binary file in joblib/pickle format, so it does not open in a text editor; load it with
`joblib.load(...)` or just run the app, which does that for you.

## How it was made

`python -m ml.train_model` trains the forest from scratch on `data/Training.csv` (4,920 rows,
132 binary symptom columns, 41 condition labels) and measures accuracy on `data/Testing.csv`
(42 rows, 97.6%). Both numbers and the exact configuration are recorded in `metadata.json`.
Model version string: `healthtrack-rf-280-v2`.

To retrain (only needed if you change the CSVs):

```
.venv\Scripts\python.exe -m ml.train_model     (Windows)
```

## All the files

| File | What it is |
|---|---|
| `model_artifacts/random_forest.joblib` | The trained model file the app loads |
| `model_artifacts/metadata.json` | Training record: version, rows, accuracy, source |
| `train_model.py` | The training script that produces the artifact |
| `evaluate.py` | Prints train vs test accuracy, cross-validation and a confidence-threshold experiment |
| `model.py` | Loads the artifact, maps symptom names to the model's input vector, returns predictions |
| `safety.py` | Emergency red-flag wording rules (separate from the model) |
| `data/Training.csv`, `data/Testing.csv` | The public Kaggle training dataset |
| `data/DATASET.md` | Where the dataset comes from and its licence |

If the artifact file is ever deleted, the app retraining kicks in automatically at startup from
the same CSVs, so nothing breaks; the file simply reappears.

## How the app uses it

A doctor opens a patient, sees "AI/ML assessments" and clicks "Run analysis". The backend loads
the model (`get_model()` in `model.py`), feeds the patient's recognised symptoms, and stores the
top match plus three alternatives with vote-share scores. Results are labelled decision-support,
not a diagnosis.

## Honest limits

The dataset is small and very regular, so 97.6% on the bundled test file does not show real-world
performance. Scores are tree vote shares, not calibrated probabilities. The model is not
clinically validated and must not be presented as a medical device. See `../docs/AI_ML.md` and
`../docs/HOW_THE_MODEL_WORKS.md` for a plain-words explanation.
