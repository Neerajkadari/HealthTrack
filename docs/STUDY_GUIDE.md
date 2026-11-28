# Study guide: understand HealthTrack well enough to defend it

Read this once slowly, then run the app and the two ML scripts, then do the mock Q&A at
the end out loud. Everything here matches the code as it ships.

## Part 1: the whole app in one paragraph

A patient registers, logs symptoms (description plus severity 1-10) and sees them in a
table and a severity-over-time chart. A doctor signs in, opens a patient, sees the same
trends, and can run an AI/ML assessment: the patient's recognised symptoms go into a
Random Forest model, which returns the closest condition pattern plus alternatives.
Separately from the model, simple phrase rules catch emergency wording like "chest pain".
An admin manages accounts and sees an audit log, but never sees clinical data.

## Part 2: follow one symptom through the code

This is the single most useful thing to be able to narrate. One symptom submission:

1. **The form** (`frontend/src/pages/patient/Record.tsx`). React state holds the
   description and severity. Basic checks run in the browser (empty description, severity
   out of 1-10) so the user gets instant feedback. On submit it calls the API and disables
   the button while saving.
2. **The fetch wrapper** (`frontend/src/api.ts`). Adds the JWT token, sends the request,
   and turns failures (network down, server error, validation 422) into a typed `ApiError`
   so pages can show a readable message instead of crashing.
3. **The route** (`backend/app/routes/patients.py`, `POST /api/patients/{id}/symptoms`).
   Checks the caller is that patient, then hands the body to the schema.
4. **Validation** (`backend/app/schemas.py`). Pydantic re-checks everything the browser
   checked: description must be non-empty after trimming, severity must be a whole number
   from 1 to 10. Anything bad returns 422 with per-field messages. The golden rule: never
   trust the browser, because anyone can call the API directly.
5. **The database write** (`backend/app/models.py`, `SymptomLog`). The row stores the
   patient ID, description, severity and a server-side timestamp. A `client_request_id`
   makes the save idempotent: if the user double-clicks or retries, a UNIQUE constraint
   returns the first record instead of making a duplicate.
6. **The safety rules** (`ml/safety.py`). The description text is scanned for emergency
   phrases ("chest pain", "coughing up blood", ...). Simple negation ("no chest pain") is
   skipped. Any hit is stored on the symptom as a red-flag badge. This is deliberately not
   the ML model, so a model mistake can never hide an emergency.
7. **The automatic assessment** (`backend/app/services/ml_service.py`). If the text matched
   any of the model's 132 known symptom names, the model runs in the background and the
   result is stored in `ml_assessments`. It runs inside try/except: if the model fails for
   any reason, the symptom is still saved.
8. **Reading history** (`GET /api/patients/{id}/symptoms`). Returns the rows sorted by
   timestamp, newest first; the sorting happens in the SQL query (`ORDER BY`), not in the
   browser.
9. **The chart** (`frontend/src/components/charts.tsx`). The Insights page buckets severity
   by day and draws a line chart with Recharts.

## Part 3: the ML pieces

- `ml/train_model.py` trains the forest from scratch on the public Kaggle dataset in
  `ml/data/` and saves one file, `ml/model_artifacts/random_forest.joblib`.
- `ml/model.py` loads that file at startup (retraining automatically if it is missing),
  turns symptom names into the 132-slot yes/no vector, and returns the top condition plus
  three alternatives with vote-share scores.
- `ml/evaluate.py` is your evidence script: it prints train vs test accuracy, 5-fold
  cross-validation, and the confidence-threshold experiment, all in plain language.
- `docs/HOW_THE_MODEL_WORKS.md` explains the training itself in plain words.

## Part 4: mock Q&A (say your answers out loud)

### The model

1. **What kind of model is it?** A Random Forest classifier: 280 decision trees, each
   voting for a condition; the majority wins.
2. **What is a decision tree?** A flowchart of yes/no questions. Ours ask "is this symptom
   present?" and each branch narrows down the likely condition.
3. **Why a Random Forest and not one tree?** One tree overfits easily: it memorises quirks
   of its training rows. Many trees trained on different random samples of rows and
   symptoms cancel out each other's mistakes.
4. **Why not a neural network / logistic regression / SVM?** The data is a small grid of
   yes/no features, which trees handle naturally with no scaling or tuning. A neural net
   would need far more data and would be harder to explain; logistic regression assumes
   each symptom adds independently, which is often not true.
5. **What do n_estimators, max_features, random_state, class_weight mean?** 280 trees;
   each split considers a random sqrt (about 11) of the 132 symptoms; random_state=42 makes
   training reproducible; class_weight="balanced_subsample" stops common labels drowning
   out rarer ones.
6. **What does the score mean?** The share of trees voting for that condition. 0.70 means
   196 of 280 trees agreed. It is not a calibrated probability, and the UI says so.
7. **How was it trained?** `python -m ml.train_model`: load 4,920 rows x 132 symptom
   columns, encode the 41 condition labels, fit the forest, measure accuracy on the 42-row
   test file, save the artifact and a metadata.json with the details.
8. **Where does the data come from?** A public Kaggle dataset, "Disease Prediction Using
   Machine Learning" (Open Database licence), cited in `ml/data/DATASET.md`.

### Overfitting and evaluation

9. **What is overfitting? How did you check?** Overfitting is memorising training data
   instead of learning the pattern. `ml/evaluate.py` compares accuracy on the training
   rows against the separate test file: a big gap would mean overfitting. On this data the
   gap is small.
10. **What is cross-validation and why is it better?** The training data is split into 5
    parts; the model trains on 4 and tests on the 5th, rotating. Five scores instead of one
    means the result does not hinge on one lucky split.
11. **Your scores are very high. Is the model that good?** Be honest: no. The dataset is
    small and very regular (many rows are near-duplicates), so train, test and CV scores
    all overstate real-world performance. The docs and the README say this explicitly.
12. **What is underfitting?** The opposite failure: a model too simple to capture the
    pattern, with low accuracy on both training and test data.
13. **What is the confidence threshold about?** If only 30% of trees agree, the answer is a
    guess. A cutoff says "only answer when at least X% agree". The experiment in
    `evaluate.py` shows the trade-off: higher cutoff, fewer answers, but more of them right.
14. **What would you do with more time?** Messier real-world data, calibration of scores,
    spelling-tolerant symptom matching, and extra inputs like age, sex and history.

### Backend and validation

15. **Why FastAPI?** Type hints plus Pydantic give validation and automatic API docs for
    free, and it is fast and async.
16. **Why validate on both frontend and backend?** The frontend check is for user
    experience (instant feedback); the backend check is for correctness, because anyone can
    call the API without the browser.
17. **What happens with severity 0, 11, or "high"?** All rejected with 422 and a per-field
    message. 0 and 11 are out of range; "high" is not a number. Try it live in the demo.
18. **How does login work?** bcrypt-hashed passwords, a signed JWT per session, and every
    request loads the user and checks they are still active, so deactivating an account
    works immediately.
19. **Why SQLite? What would production use?** Zero setup for a reviewer-runnable demo.
    The SQLAlchemy layer means production would switch to Postgres by changing one URL.
20. **What is idempotency and where is it here?** Doing the same thing twice has the same
    effect as doing it once. The symptom form sends a `client_request_id`; a UNIQUE
    constraint turns a duplicate submit into the original record.
21. **How are roles enforced?** Per-endpoint dependency checks: patients only their own
    data, doctors read but cannot write symptoms, admins manage accounts with no access to
    clinical data.
22. **Why does the ML failure never break symptom logging?** The automatic assessment runs
    after the save, inside try/except. Health data capture must not depend on a model.

### Frontend

23. **How does the frontend talk to the backend?** One fetch wrapper (`api.ts`) adds the
    token, parses errors into a typed `ApiError`, and each page renders error and retry
    states from it.
24. **Show the error handling.** Stop the backend, submit a symptom: the form shows a
    readable failure message and stays usable. Restart and retry: it saves.
25. **How is the chart built?** The Insights page buckets the patient's severities by day
    and Recharts draws the line. It is plain data shaping, not ML.
26. **Why React + TypeScript?** Component structure for three portals, and types catch
    wrong-shape API data at build time instead of in the browser.

### The wrap-up questions

27. **What did you build yourself vs use AI for?** Answer from the README's AI usage
    section, honestly and specifically: what you ran, what you tested, what you checked,
    what you changed. Never claim you hand-wrote code you didn't.
28. **What are you proudest of / what was hardest?** Have one real answer from your own
    testing. The edge-case list in the README is a good source.
