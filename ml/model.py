"""Random Forest symptom-pattern model, written and trained for HealthTrack.

The model is trained from scratch on a public Kaggle dataset (see ml/data/DATASET.md).
The trained model is a real file on disk: ml/model_artifacts/random_forest.joblib,
produced by `python -m ml.train_model` from the CSVs in ml/data/. At startup the
app loads that artifact. If it is missing (for example after a fresh checkout) the
model is retrained from the same CSVs and the artifact is written again, so the
app always works.

This module knows nothing about FastAPI or the database. It maps symptom names
to the model's binary feature vector and returns the model's own output.
"""
from __future__ import annotations

import re
import warnings
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score
from sklearn.preprocessing import LabelEncoder

DATA_DIR = Path(__file__).resolve().parent / "data"
ARTIFACT_DIR = Path(__file__).resolve().parent / "model_artifacts"
ARTIFACT_PATH = ARTIFACT_DIR / "random_forest.joblib"
warnings.filterwarnings("ignore", message="The number of unique classes")
MODEL_VERSION = "healthtrack-rf-280-v2"


def display_name(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.replace("_", " ")).strip().title()


@dataclass(frozen=True)
class Prediction:
    condition: str
    score: float  # fraction of Random Forest trees voting for the class. NOT a calibrated probability.
    alternatives: list[dict[str, Any]] = field(default_factory=list)


def _read_data(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    training = pd.read_csv(data_dir / "Training.csv").dropna(axis=1, how="all")
    testing = pd.read_csv(data_dir / "Testing.csv").dropna(axis=1, how="all")
    return training, testing


class SymptomModel:
    def __init__(self, data_dir: Path = DATA_DIR, artifact_dir: Path = ARTIFACT_DIR, force_retrain: bool = False) -> None:
        training, testing = _read_data(data_dir)
        self.feature_names = [c for c in training.columns if c != "prognosis"]
        self.display_to_raw = {display_name(r): r for r in self.feature_names}
        self._index = {r: i for i, r in enumerate(self.feature_names)}
        self.n_training_rows = int(len(training))
        self.n_test_rows = int(len(testing))
        artifact = Path(artifact_dir) / "random_forest.joblib"
        self.loaded_from_artifact = False
        if not force_retrain and artifact.exists():
            try:
                self._load_artifact(artifact)
            except Exception:  # noqa: BLE001 - a broken artifact falls back to retraining
                self.loaded_from_artifact = False
        if not self.loaded_from_artifact:
            self._train(training)
            self._save_artifact(Path(artifact_dir))
        self.bundled_test_accuracy = self._evaluate(testing)

    def _train(self, training: pd.DataFrame) -> None:
        self.encoder = LabelEncoder()
        y = self.encoder.fit_transform(training["prognosis"].astype(str).str.strip())
        self.model = RandomForestClassifier(
            n_estimators=280, max_features="sqrt", min_samples_leaf=1,
            random_state=42, n_jobs=-1, class_weight="balanced_subsample",
        )
        self.model.fit(training[self.feature_names].astype(int), y)
        self.loaded_from_artifact = False

    def _load_artifact(self, path: Path) -> None:
        blob = joblib.load(path)
        if list(blob["feature_names"]) != list(self.feature_names):
            raise ValueError("model artifact does not match the bundled CSV columns; retrain with python -m ml.train_model")
        self.model = blob["model"]
        self.encoder = blob["encoder"]
        self.loaded_from_artifact = True

    def _save_artifact(self, artifact_dir: Path) -> None:
        try:
            artifact_dir.mkdir(parents=True, exist_ok=True)
            joblib.dump(
                {"model": self.model, "encoder": self.encoder,
                 "feature_names": list(self.feature_names), "model_version": MODEL_VERSION},
                artifact_dir / "random_forest.joblib", compress=3,
            )
        except Exception:  # noqa: BLE001 - the artifact is a cache; the app works without it
            pass

    def _evaluate(self, testing: pd.DataFrame) -> float | None:
        if testing.empty:
            return None
        x = testing.reindex(columns=self.feature_names, fill_value=0).astype(int)
        y_true = self.encoder.transform(testing["prognosis"].astype(str).str.strip())
        return float(accuracy_score(y_true, self.model.predict(x)))

    @property
    def vocabulary(self) -> list[str]:
        return sorted(self.display_to_raw)

    @property
    def conditions(self) -> list[str]:
        return [str(c).strip() for c in self.encoder.classes_]

    def vector(self, symptoms: list[str]) -> np.ndarray:
        v = np.zeros(len(self.feature_names), dtype=int)
        for s in symptoms:
            raw = self.display_to_raw.get(s)
            if raw is None:
                raise ValueError(f"Unknown symptom for model: {s!r}")
            v[self._index[raw]] = 1
        return v

    def predict(self, symptoms: list[str]) -> Prediction:
        if not symptoms:
            raise ValueError("At least one recognised symptom is required.")
        frame = pd.DataFrame([self.vector(symptoms)], columns=self.feature_names)
        proba = self.model.predict_proba(frame)[0]
        ranked = np.argsort(proba)[::-1][:4]
        name = lambda i: str(self.encoder.inverse_transform([i])[0]).strip()  # noqa: E731
        return Prediction(
            condition=name(int(ranked[0])),
            score=round(float(proba[ranked[0]]), 4),
            alternatives=[{"condition": name(int(i)), "score": round(float(proba[i]), 4)} for i in ranked[1:]],
        )


_model: SymptomModel | None = None
_lock = threading.Lock()


def get_model() -> SymptomModel:
    global _model
    with _lock:
        if _model is None:
            _model = SymptomModel()
        return _model
