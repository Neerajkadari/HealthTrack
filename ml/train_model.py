"""Train the Random Forest from scratch on the public dataset in ml/data/ and write the model artifact.

Run from the project root:

    python -m ml.train_model        (Windows: .venv\\Scripts\\python.exe -m ml.train_model)

Writes:
    ml/model_artifacts/random_forest.joblib   the trained model (forest + label encoder + feature order)
    ml/model_artifacts/metadata.json          version, data shape, measured accuracy, provenance

The app loads the artifact at startup; retraining is only needed if the CSVs change.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import sklearn

from .model import ARTIFACT_DIR, ARTIFACT_PATH, MODEL_VERSION, SymptomModel


def main() -> None:
    model = SymptomModel(force_retrain=True)
    meta = {
        "model_version": MODEL_VERSION,
        "algorithm": "RandomForestClassifier(n_estimators=280, max_features='sqrt', min_samples_leaf=1, "
                     "random_state=42, n_jobs=-1, class_weight='balanced_subsample')",
        "framework": f"scikit-learn {sklearn.__version__}",
        "trained_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "training_rows": model.n_training_rows,
        "test_rows": model.n_test_rows,
        "features": len(model.feature_names),
        "conditions": len(model.conditions),
        "bundled_test_accuracy": model.bundled_test_accuracy,
        "source": "Training.csv / Testing.csv from the public Kaggle dataset 'Disease Prediction Using Machine Learning' (kaushil268) - see ml/data/DATASET.md",
        "artifact": "ml/model_artifacts/random_forest.joblib",
        "disclaimer": "Educational decision support, not a diagnosis. Not clinically validated.",
    }
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    (ARTIFACT_DIR / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"Trained Random Forest on {model.n_training_rows} rows "
          f"({len(model.feature_names)} symptoms, {len(model.conditions)} conditions).")
    print(f"Accuracy on the bundled {model.n_test_rows}-row test file: {model.bundled_test_accuracy:.4f} "
          f"(small demo dataset; not real-world performance).")
    print(f"Saved model to {ARTIFACT_PATH}")
    print(f"Wrote metadata to {ARTIFACT_DIR / 'metadata.json'}")


if __name__ == "__main__":
    main()
