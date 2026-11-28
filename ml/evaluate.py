"""Evaluate the Random Forest honestly and print the results in plain language.

Run from the project root:

    python -m ml.evaluate        (Windows: .venv\\Scripts\\python.exe -m ml.evaluate)

Prints three things:
    1. Train vs test accuracy  (the overfit / underfit check)
    2. Cross-validation scores (a more trustworthy estimate than one test file)
    3. A confidence-threshold experiment (what happens if the model only answers
       when at least X% of its trees agree)

This script retrains a fresh forest in memory; it does not touch the saved model
artifact in ml/model_artifacts/.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.preprocessing import LabelEncoder

from .model import DATA_DIR

CONFIG = dict(
    n_estimators=280, max_features="sqrt", min_samples_leaf=1,
    random_state=42, n_jobs=-1, class_weight="balanced_subsample",
)
THRESHOLDS = [0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80]


def _load() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[str]]:
    training = pd.read_csv(DATA_DIR / "Training.csv").dropna(axis=1, how="all")
    testing = pd.read_csv(DATA_DIR / "Testing.csv").dropna(axis=1, how="all")
    features = [c for c in training.columns if c != "prognosis"]
    encoder = LabelEncoder()
    y_train = encoder.fit_transform(training["prognosis"].astype(str).str.strip())
    y_test = encoder.transform(testing["prognosis"].astype(str).str.strip())
    x_train = training[features].astype(int).to_numpy()
    x_test = testing.reindex(columns=features, fill_value=0).astype(int).to_numpy()
    return x_train, y_train, x_test, y_test, list(encoder.classes_)


def main() -> None:
    x_train, y_train, x_test, y_test, conditions = _load()
    print("=" * 72)
    print("HealthTrack model evaluation")
    print(f"Data: {len(x_train)} training rows, {len(x_test)} test rows, "
          f"{x_train.shape[1]} symptom features, {len(conditions)} conditions.")
    print("=" * 72)

    # --- 1. Train vs test accuracy -------------------------------------------
    model = RandomForestClassifier(**CONFIG)
    model.fit(x_train, y_train)
    train_acc = accuracy_score(y_train, model.predict(x_train))
    test_acc = accuracy_score(y_test, model.predict(x_test))
    print("\n1) TRAIN vs TEST ACCURACY (the overfit / underfit check)\n")
    print(f"   Accuracy on the training rows it learned from : {train_acc:.1%}")
    print(f"   Accuracy on the separate test file            : {test_acc:.1%}")
    gap = train_acc - test_acc
    print()
    if gap > 0.10:
        print(f"   The gap is {gap:.1%}. A big gap means the model memorised the training")
        print("   rows instead of learning the pattern: that is OVERFITTING.")
    elif train_acc < 0.80:
        print("   Both numbers are low. The model is too simple for the data: that is")
        print("   UNDERFITTING.")
    else:
        print(f"   The gap is only {gap:.1%}, so on this data the model is not badly")
        print("   overfit. Be honest about the caveat below, though.")
    print()
    print("   Caveat to say out loud: the test file comes from the same small, very")
    print("   regular public dataset as the training rows, so these scores overstate")
    print("   how well the model would do on real patients' free-text symptoms.")

    # --- 2. Cross-validation --------------------------------------------------
    print("\n2) CROSS-VALIDATION (5-fold)\n")
    print("   Instead of trusting one split, the training data is divided into 5")
    print("   parts; the model trains on 4 and is tested on the 5th, rotating until")
    print("   every part has been the test once. That gives 5 scores.\n")
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(RandomForestClassifier(**CONFIG), x_train, y_train, cv=cv, n_jobs=-1)
    print("   Fold scores: " + ", ".join(f"{s:.1%}" for s in scores))
    print(f"   Mean: {scores.mean():.1%}  (+/- {scores.std() * 2:.1%})\n")
    print("   How to read it: the mean is the more trustworthy estimate of real")
    print("   accuracy, and a small +/- means the score is stable, not luck.")

    # --- 3. Confidence-threshold experiment ------------------------------------
    print("\n3) CONFIDENCE-THRESHOLD EXPERIMENT\n")
    print("   The score the app shows is the share of trees voting for the top")
    print("   condition. A cutoff means: only give an answer when at least that")
    print("   share of trees agree; otherwise say 'not confident enough'.\n")
    proba = model.predict_proba(x_test)
    top_score = proba.max(axis=1)
    top_pred = proba.argmax(axis=1)
    correct = top_pred == y_test
    print(f"   {'Cutoff':>8} {'Answers':>10} {'Right when it answers':>22}")
    for t in THRESHOLDS:
        answered = top_score >= t
        coverage = answered.mean()
        acc_when_answered = correct[answered].mean() if answered.any() else float("nan")
        acc_text = f"{acc_when_answered:.1%}" if answered.any() else "n/a"
        print(f"   {t:>8.0%} {coverage:>10.0%} {acc_text:>22}")
    print()
    print("   How to read it: a higher cutoff means the model answers less often but")
    print("   is right more of the time when it does answer. The trade-off is")
    print("   coverage (helping most users) against precision (being careful).")
    print(f"   Note: only {len(x_test)} test rows, so treat the percentages as a demo,")
    print("   not a clinical measurement.")
    print("\nDone. To put these numbers in the README 'My approach' section, copy them")
    print("from above into the blanks.")


if __name__ == "__main__":
    main()
