# How the model trains, in plain words

This page explains the ML part of HealthTrack so you can answer "how did you train the model?"
without reading the code. It matches `ml/train_model.py` and `ml/model.py` line for line.

## The short answer

The model is a Random Forest: 280 decision trees. It was trained from scratch on a public
Kaggle dataset of 4,920 symptom records. Each record is 132 yes/no answers ("does the patient
have itching? skin rash? ...") plus the condition that record was labelled with. Training
teaches each tree a different way to split the symptoms so that the labelled conditions fall
out at the end. At prediction time, all 280 trees vote, and the condition with the most votes
wins. The score you see is the share of trees that voted for it.

## The training data

`ml/data/Training.csv` is the public Kaggle dataset "Disease Prediction Using Machine
Learning" (see `ml/data/DATASET.md`). Picture one giant table:

- **4,920 rows.** Each row is one example patient record.
- **133 columns.** The first 132 are symptoms (itching, skin_rash, joint_pain, ...) and each
  cell is a 1 or a 0: the symptom is present or it is not. The last column, `prognosis`, is
  the answer: which of the 41 conditions that row was labelled with.
- `ml/data/Testing.csv` is a second, much smaller file (42 rows) in the same shape, kept
  aside to check the trained model.

## What training actually does, step by step

Run `python -m ml.train_model` and this happens:

1. **Load the table.** The script reads `Training.csv` into memory with pandas.
2. **Split inputs from answers.** The 132 symptom columns become the input grid `X` (4,920
   rows x 132 columns of 1s and 0s). The `prognosis` column becomes the answer list `y`.
3. **Turn text labels into numbers.** A `LabelEncoder` gives each of the 41 condition names
   a number (0 to 40), because the maths works on numbers, not names. The encoder is saved
   with the model so names can be turned back at the end.
4. **Grow 280 decision trees.** One decision tree asks a chain of yes/no questions, like a
   flowchart: "is `skin_rash` 1? then is `itching` 1? ..." until it reaches a leaf that says
   "this looks like condition X". Building a tree means choosing, at each step, the question
   that best separates rows with different labels.
   A Random Forest builds 280 of these trees, and each one is deliberately made a bit
   different: each tree trains on a random sample of the rows (picked with replacement, so
   some rows repeat and some are skipped), and each question is chosen from a random subset
   of the symptoms (`max_features="sqrt"` means about 11 of the 132 symptoms are candidates
   at each step). That randomness is the point: 280 different-but-decent flowcharts beat one
   flowchart, because their mistakes cancel out.
   `random_state=42` fixes the randomness so you get the same forest every time you retrain.
   `class_weight="balanced_subsample"` tells each tree to weigh rarer-looking labels so no
   condition is drowned out.
5. **Measure accuracy.** The script runs the 42 kept-aside rows from `Testing.csv` through
   the finished forest and counts how often the winning vote matches the row's real label.
   Here it gets 41 of 42 right (97.6%). That number is honest about what it is: the test rows
   come from the same small, very regular dataset, so it does not prove anything about real
   patients.
6. **Save the result.** The forest, the label encoder and the ordered list of the 132 symptom
   names are written to one file, `ml/model_artifacts/random_forest.joblib`, and the facts
   above (version, row counts, accuracy, dataset source) are written to `metadata.json`.

## What happens when a doctor clicks "Run analysis"

1. The patient's symptom text is matched to the model's 132 known symptom names (exact
   phrases plus a small synonym list in `ml/safety.py`).
2. The matched names become one row of 132 1s and 0s, the same shape as a training row.
3. All 280 trees vote. The condition with the most votes is the top match; the next three
   are shown as alternatives.
4. The score next to each condition is its **vote share**: if 196 of 280 trees say "Acne",
   the score is 0.70. It is not a probability and the app never calls it one, because vote
   share is not calibrated against real-world frequency.

## The questions an interviewer is most likely to ask

- **Why a Random Forest?** The data is a grid of yes/no features, which decision trees handle
  naturally; the forest averages many trees, so it is stable and needs almost no tuning. It
  also trains in about a second, which keeps the demo fully offline.
- **Why 280 trees?** Enough for the vote to be stable; more trees barely changed the result
  and only made the file bigger.
- **What is overfitting, and are you overfit?** Overfitting is memorising the training rows
  instead of learning the pattern. The honest answer here: the dataset is small and regular,
  so the 97.6% test score partly reflects that, and the docs say so. Real-world performance
  would need real clinical data to measure.
- **Why is the score not a probability?** Because it is the fraction of trees voting one way,
  not a measured likelihood. A calibrated probability would need an extra calibration step
  (for example isotonic regression on held-out data).
- **What would you improve with more time?** More and messier data, symptom synonyms and
  spelling tolerance, confidence calibration, and age/sex/history as extra inputs.

## What the model is not

It is a teaching and demo model. It is not clinically validated, its output is labelled
decision-support, and the emergency red-flag alerts do not come from the model at all: they
are simple phrase rules in `ml/safety.py`, kept separate on purpose so a model mistake can
never hide an emergency.
