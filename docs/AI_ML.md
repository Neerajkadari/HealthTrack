# AI/ML

## What the model is
`ml/model.py` is HealthTrack's own Random Forest: `RandomForestClassifier(n_estimators=280, max_features="sqrt", class_weight="balanced_subsample", random_state=42)`, trained from scratch by `python -m ml.train_model` on `ml/data/Training.csv` (4,920 rows, 132 binary symptom columns, 41 condition labels), the public Kaggle dataset cited in `ml/data/DATASET.md`. The trained model is saved as a file, `ml/model_artifacts/random_forest.joblib` (with `metadata.json` recording version, rows and measured accuracy). The app loads that file at startup; if it is missing, the model retrains from the same CSVs in about a second and the file is rewritten. Model version string: `healthtrack-rf-280-v2`. See `ml/README.md` for the file-by-file tour and `docs/HOW_THE_MODEL_WORKS.md` for a plain-words explanation of the training.

## How HealthTrack uses it
1. Patient text is matched to the model's 132 symptom names (exact phrase, plus a small synonym list in `ml/safety.py`). Entries that match nothing are not analysed, and the API says so.
2. The matched names become the model's binary feature vector. `predict_proba` gives the vote share per condition. The top condition and the next three are returned.
3. The result is stored in `ml_assessments` and shown as "closest symptom pattern in model data" with the matched inputs, a visible disclaimer, and a note when agreement is low (score under 50%).
4. An automatic assessment runs after a symptom is saved, if a recognised symptom is present. It is skipped when it would repeat the latest result. Failures never affect saving.

## Honest limits
- The score is the share of trees voting for a class. It is **not** a calibrated probability and is never described as one.
- Accuracy on the bundled `Testing.csv` (42 rows) measured here: **97.6%** (41 of 42). That file comes from the same public dataset with very regular rows, so it says little about real patients. The model is **not clinically validated** and its output is **not a diagnosis**.
- Real symptom entries are usually one or two words, far fewer than the dataset's rows, so scores are often low (10% to 30%). The UI flags that.
- The model has no age, sex, history or timing inputs.

## Safety rules (separate from the model)
`ml/safety.py` holds fixed phrase rules written for this project from standard public-health warning-sign lists (chest pain, breathing difficulty, one-sided weakness, slurred speech, confusion, coughing blood, internal bleeding, fast heart rate). A rule fires only on the patient's own words and skips simple negation ("no chest pain"). Severity scores alone never raise a rule alert. Rule hits are stored on the symptom, shown with a red "rule" badge, and listed separately from the high-severity review queue and from model output.

## Pattern insights
Repeated symptoms, first-versus-latest severity change, recent high-severity counts and recent average change are plain calculations on the patient's entries (`services/analytics.py`). They are not ML.

## Optional services
No external AI, Ollama or paid API is used. The app does not depend on any.
