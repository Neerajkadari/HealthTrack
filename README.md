# HealthTrack: Patient Symptom Tracker

**Author:** Kadari Neeraj Kumar (kadari.neerajkumar@gmail.com) | GitHub: [Neerajkadari](https://github.com/Neerajkadari)

A full-stack web application that lets patients log and track their symptoms over time, and gives healthcare providers visualizations, trend insights and AI-assisted assessments. Built for the AidenAI AI/ML Intern build round.

- **Backend:** Python, FastAPI, SQLAlchemy, SQLite
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Recharts
- **ML:** scikit-learn Random Forest (280 trees), trained from scratch on a public Kaggle symptom dataset
- **Tests:** 69 backend (pytest), 16 frontend (Vitest), 46 browser end-to-end checks (Playwright)

---

## What the brief asked for, and where it is

| Requirement | Where it is delivered |
|---|---|
| **Must:** Data model for symptom logs (patient ID, description, severity 1-10, timestamp) | `backend/app/models.py` (`SymptomLog`), `docs/DATABASE.md` |
| **Must:** API endpoint to submit entries, rejecting empty descriptions and severity outside 1-10 | `POST /api/patients/{id}/symptoms` in `backend/app/routes/patients.py`, validation in `backend/app/schemas.py`, covered by `tests/test_symptoms.py` |
| **Must:** Retrieve all logs for a patient, sorted by timestamp | `GET /api/patients/{id}/symptoms`, newest first |
| **Should:** Front end to input symptoms and view them in a table | `frontend/src/pages/patient/Record.tsx` and `History.tsx` |
| **Should:** Front-end error handling with user feedback | `frontend/src/api.ts` (typed `ApiError`) plus inline error and retry states in the pages |
| **Could:** Severity trend line chart | `frontend/src/components/charts.tsx` on the patient Insights page |

Beyond the brief: JWT authentication with roles (patient, doctor, admin), doctor and admin portals, per-patient analytics, an audit log, and an offline ML assessment feature.

## Features

- Patient registration with server-generated IDs (`HT-P-<year>-<5 digits>`), unique under concurrency.
- Symptom logging with severity (1-10), duration and notes; validation rejects empty or whitespace-only descriptions and out-of-range or non-integer severity with field-level messages.
- Patient dashboard, full history table, and an Insights page with a severity-over-time line chart, repeated-symptom and rising-severity signals, and recent high-severity counts.
- Doctor portal: patient list, patient detail with trend charts and AI/ML assessments.
- Admin portal: account management (activate, deactivate, reset passwords) and a full audit log. Admins cannot read clinical data.
- Security: bcrypt password hashing, signed JWT sessions checked against the database on every request, per-endpoint role checks, sign-in lockout after repeated failures, input length limits, parameterised queries, CORS restricted to the dev origins.

## Repository layout

```
HealthTrack/
  backend/app/        FastAPI app: routes/, services/, models.py, schemas.py, security.py, deps.py, seed.py
  frontend/           React + TypeScript app (src/pages, src/components, src/layouts, src/test)
  ml/                 model.py, train_model.py, evaluate.py, safety.py, model_artifacts/ (trained model file), data/, README.md
  database/           SQLite file is created here (git-ignored)
  tests/              pytest suite and tests/e2e/e2e_ui.py (browser test)
  docs/               ARCHITECTURE, DATABASE, API, AI_ML, TEST_REPORT, TROUBLESHOOTING, HOW_THE_MODEL_WORKS, STUDY_GUIDE
  screenshots/        Real screenshots from the browser test
  scripts/            setup.bat, start.bat, stop.bat, run_tests.bat, run_e2e.sh
```

## Install and run (Windows)

Requirements: Python 3.10+ (ticked "Add to PATH" during install), Node.js 18+ LTS, internet for the first install.

1. Unzip (or clone) into a new, empty folder. Upgrading from an earlier copy? Use a fresh folder rather than unpacking over the old one; the old database is not carried over.
2. Run `scripts\setup.bat`. It checks the tools, creates `.venv`, installs backend and frontend dependencies, creates the database with synthetic demo accounts, and trains the ML model artifact.
3. Run `scripts\start.bat`. It opens two windows (API and web), verifies each port actually belongs to HealthTrack (moving the API to a free port in 8001-8005 if another program holds 8000), waits until the whole chain answers, and opens the browser.

| Service | URL |
|---|---|
| Web app | http://127.0.0.1:5173 (http://localhost:5173 works too) |
| API docs (Swagger) | http://127.0.0.1:8000/docs |
| API docs (ReDoc) | http://127.0.0.1:8000/redoc |

Stop with `scripts\stop.bat`. It only stops listeners that identify themselves as HealthTrack, so it never closes unrelated programs that happen to use the same ports. If anything fails, run `scripts\start.bat` from Command Prompt so the error stays on screen, and see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

### Demo accounts (synthetic data)

| Role | Email | Password |
|---|---|---|
| Patient | `patient@healthtrack.demo` | `Patient-Demo-2026` |
| Doctor | `doctor@healthtrack.demo` | `Doctor-Demo-2026` |
| Admin | `admin@healthtrack.demo` | `Admin-Demo-2026` |

Five more synthetic patients exist (`ben.sample@`, `chloe.example@`, `dev.placeholder@`, `esha.test@`, `farid.fictional@` at `healthtrack.demo`, same patient password). There is no hidden or universal password.

### Trying the symptom API directly (for reviewers)

The symptom endpoints need a login by default, so a bare `curl` gets a 401. Two options:

**Option A: sign in with a demo account (default settings)**

```
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login -H "Content-Type: application/json" \
  -d '{"email":"patient@healthtrack.demo","password":"Patient-Demo-2026"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -s -X POST http://localhost:8000/api/patients/HT-P-2026-00001/symptoms -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"description":"Headache","severity":6}'
curl -s http://localhost:8000/api/patients/HT-P-2026-00001/symptoms -H "Authorization: Bearer $TOKEN"
```

**Option B: open symptom API mode (no token, opt-in)**

Set `HEALTHTRACK_OPEN_SYMPTOM_API=1` in `.env` and restart the API. Then only the two symptom endpoints work without a token:

```
curl -s -X POST http://localhost:8000/api/patients/demo1/symptoms -H "Content-Type: application/json" -d '{"description":"Headache","severity":6}'
curl -s http://localhost:8000/api/patients/demo1/symptoms
```

Validation and newest-first sorting are identical in this mode, and every other endpoint still requires a login. The mode is **off by default**: anyone who can reach the API could then read and write logs by ID, so use it only for local review.

## Key design decisions and trade-offs

- **FastAPI + SQLite instead of a client-server database.** For a local, reviewer-runnable demo, zero external services beats horizontal scalability. The SQLAlchemy layer keeps the schema portable to Postgres by changing one URL.
- **Server-generated patient IDs.** IDs come from a per-year counter inside the same transaction as the insert, with a UNIQUE constraint as a safety net. The browser never sends or chooses an ID, which removes a whole class of collisions and tampering.
- **JWT sessions checked against the database on every request.** Slightly more work per request than pure stateless tokens, but deactivating an account or revoking a token takes effect immediately, which matters in a healthcare-shaped app.
- **Strict validation at the schema layer (Pydantic) and again in the forms.** Empty descriptions, whitespace-only input, severity 0 or 11, and non-integer severity all return 422 with per-field messages, and the UI shows those same messages.
- **Role separation with least privilege.** Patients see only their own data, doctors read all patients but cannot write symptoms, and admins manage accounts without any access to clinical data. Documented as a demo policy in `docs/API.md`.
- **The ML model is a file, not a cloud call.** `ml/train_model.py` trains a Random Forest offline and saves `ml/model_artifacts/random_forest.joblib`; the app loads it at startup and retrains automatically if the file is missing. No API keys, no network dependency, fully reproducible.
- **AI output is decision-support, never a diagnosis.** Every assessment is stored with its model version, its matched inputs and a visible disclaimer, and ML failures can never break symptom logging.

## The ML model

The trained model is a real file in this repository: **`ml/model_artifacts/random_forest.joblib`** (with `metadata.json` recording the details). See [ml/README.md](ml/README.md) for the full tour.

- **Algorithm:** `RandomForestClassifier(n_estimators=280, max_features="sqrt", class_weight="balanced_subsample", random_state=42)`, configured and trained for this project.
- **Training:** `python -m ml.train_model` trains from scratch on `ml/data/Training.csv`: 4,920 rows, 132 binary symptom features, 41 condition labels, from the public Kaggle dataset "Disease Prediction Using Machine Learning" (see `ml/data/DATASET.md`). The script writes the artifact and `metadata.json` (model version `healthtrack-rf-280-v2`).
- **Evaluation:** `python -m ml.evaluate` prints train vs test accuracy, 5-fold cross-validation scores and a confidence-threshold experiment, all in plain language.
- **Measured accuracy:** 97.6% on the bundled 42-row test file. This is a small, very regular public demo dataset, so that number does **not** represent real-world or clinical performance.
- **How it is used:** a patient's recognised symptoms become the model's 132 yes/no inputs; each of the 280 trees votes; the top condition plus three alternatives are returned with vote-share scores. A vote share is the fraction of trees agreeing, not a calibrated probability.
- **Safety:** emergency red-flag wording (for example chest pain) is a separate rule-based check in `ml/safety.py`, independent of the model.

## Testing

```
scripts\run_tests.bat                 # backend pytest + frontend Vitest
.venv\Scripts\python -m pytest        # backend only
cd frontend && npm test               # frontend only
bash scripts/run_e2e.sh               # browser E2E (needs Playwright + Chrome)
```

Results from the final run (Linux, Python 3.10, Node 22):

- Backend: **69 passed, 0 failed** (pytest)
- Frontend: **16 passed, 0 failed** (Vitest)
- Browser E2E: **46 checks passed, 0 failed** (Playwright driving Chrome against the running app)

The suite covers validation and edge cases (empty, whitespace, boundary and non-integer severity), access control, concurrent registration ID uniqueness, persistence across restarts, the open API mode, and the real UI flows in a browser. Details in [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

## Screenshots

Captured from the running app by the E2E test (`screenshots/`):

| Screen | Preview |
|---|---|
| Login | ![](screenshots/01-login.png) |
| Registration success | ![](screenshots/03-registration-success.png) |
| Patient dashboard | ![](screenshots/08-patient-dashboard.png) |
| Patient insights | ![](screenshots/09-patient-insights.png) |
| Doctor overview | ![](screenshots/11-doctor-overview.png) |
| Doctor patient detail | ![](screenshots/13-doctor-patient-detail.png) |
| Admin audit log | ![](screenshots/19-admin-audit.png) |

## Known limitations

- Local demo: SQLite, a single server process, in-memory login lockout, no email verification or password reset, no HTTPS.
- Any doctor can see all patients (no care-team assignment).
- The ML model is trained on a small public demo dataset; see the ML section for what the 97.6% figure does and does not mean.
- Free-text symptoms are matched to the model's 132 names with simple phrase and synonym matching, so many entries match nothing and cannot be analysed.
- Daily trend buckets use UTC days; times in tables use the browser's local time zone.
- Session tokens live in browser `localStorage`; a production system would use HttpOnly cookies.

## My approach (the ML part, in my words)

Every number below is from an actual run of `python -m ml.train_model` and
`python -m ml.evaluate` on this code.

1. **Problem statement.** Patients log symptoms over time, and doctors need a quick,
   educational read on which known condition pattern a patient's symptoms most resemble.
   The output I needed: for a set of symptoms, the closest matching condition plus a few
   alternatives, each with a score, labelled as decision-support and never a diagnosis.
2. **Core idea.** Treat it as a classification problem: 132 symptoms are the inputs
   (each yes/no), 41 conditions are the possible answers, and the model learns the mapping
   from example records.
3. **Model research.** I looked at what fits a grid of yes/no features: logistic regression,
   support vector machines, decision trees and Random Forests. I picked a Random Forest
   (280 decision trees voting) because trees handle yes/no inputs naturally, the voting
   makes the result stable, it needs almost no tuning, and it trains offline in about a
   second, so the demo has no paid API and no network dependency.
4. **Training.** I ran `python -m ml.train_model`, which trains on the public Kaggle
   dataset in `ml/data/` (4,920 training rows, 132 symptom features, 41 conditions) and
   saves the trained model to `ml/model_artifacts/random_forest.joblib` (model version
   `healthtrack-rf-280-v2`).
5. **Overfit / underfit check.** From `python -m ml.evaluate`: accuracy 100.0% on the
   training rows, 97.6% on the separate test file. The gap is only 2.4%, so the model is
   not badly overfit on this data. The honest caveat: the dataset is small and very
   regular (rows repeat), so these scores overstate real-world performance. (A large
   train-vs-test gap would mean overfitting; both numbers low would mean underfitting.)
6. **Evaluation.** The 5-fold cross-validation scores were 100.0% on every fold
   (mean 100.0%, +/- 0.0%), so the result is stable across different splits of the data,
   not one lucky split. The dataset caveat above applies here too.
7. **Threshold tuning.** The app's score is the share of trees agreeing, so I tested
   confidence cutoffs on the test rows: at a 10-20% cutoff the model answers 100% of
   cases and is right 97.6% of the time; from a 30% cutoff upward it answers 98% of
   cases and is right 100% of the time when it answers. A higher cutoff means answering
   less often but being right more. From this experiment, 30% is where the wrong answers
   drop out on the test rows, and the app separately flags any result under 50%
   agreement as low-confidence in the UI.

## What was tested and verified

Every entry below is from an actual run of this code (Linux, Python 3.10, Node 22):
the training and evaluation scripts, the test suites, and a live session against the
running API server. Nothing here is hypothetical.

### Setup and runs

- `python -m backend.app.seed` then `uvicorn backend.app.main:app`: database created with demo accounts, server answers on `/api/health`.
- `python -m ml.train_model`: trained on 4,920 rows (132 symptoms, 41 conditions); 97.6% on the 42-row test file; wrote `ml/model_artifacts/random_forest.joblib` and `metadata.json`.
- Backend suite: **69 pytest tests passed, 0 failed**. Frontend suite: **16 Vitest tests passed, 0 failed**, including "shows a network error message when the server is unreachable". Browser E2E: **46 Playwright checks passed** (see `docs/TEST_REPORT.md`).

### Edge cases, exercised against the running API

- Empty description: rejected with 422, "Symptom description is required."
- Whitespace-only description: rejected with 422, same message.
- Severity 0, 11 and -3: each rejected with 422, "Severity must be a whole number from 1 to 10."
- Severity 5.5 and severity "high": each rejected with 422, "Input should be a valid integer."
- Severity 1 and severity 10: both accepted (201), so the boundaries are inclusive.
- "No chest pain, just a cough" at severity 3: saved with **no** red-flag alert; the negation is handled.
- "Chest pain since morning" at severity 2: saved **with** a chest-pain rule alert even at low severity ("Chest pain can signal a heart or lung emergency."), because the rules react to words, not scores.
- Unrecognised symptom text ("Zqxwv blorping"): the entry still saves (201), and asking for an analysis returns 422 "Unknown symptom name(s): Zqxwv" instead of a made-up answer.
- Recognised symptoms ("Itching and skin rash"): an assessment ran automatically after the save (model version `healthtrack-rf-280-v2`) and returned a condition with a vote-share score and three alternatives.
- Submitting twice with the same `client_request_id`: the second response is 200 with the **same** record ID and no duplicate row is created.
- History ordering: three entries logged in sequence came back newest first, with descending timestamps.
- Two patients registered with the same name received different IDs (HT-P-2026-00007 and HT-P-2026-00008).
- Registering with an email already in use: 409, "An account with this email already exists."
- Calling the API with no token: 401. Reading another patient's records: 403.
- Server unreachable: the frontend shows a readable network-error message (a passing Vitest test covers this) instead of hanging or crashing.

### Bugs found during this testing

None. Every check above behaved correctly; there was nothing to fix in the final code.

### How it works, in plain words

- **Validation:** descriptions are trimmed and rejected when empty; severity must be a whole number from 1 to 10. The browser checks first for instant feedback, and `backend/app/schemas.py` checks again because anyone can call the API directly.
- **Sorted history:** the database query orders by timestamp, newest first (`backend/app/routes/patients.py`), so the table never has to re-sort.
- **The model:** 280 decision trees trained on 4,920 public symptom records; the score is the share of trees agreeing, not a probability. Plain-words detail in `docs/HOW_THE_MODEL_WORKS.md`, a code walkthrough and mock Q&A in `docs/STUDY_GUIDE.md`.
- **One trade-off:** SQLite and a single server process keep the demo runnable anywhere with zero setup; production would switch to Postgres by changing one URL and add care-team assignment.

## AI usage disclosure

This project was built with an AI assistant (Instinct), working from the project specification. The assistant generated the source code, tests, scripts and documentation, and ran the test suites and browser checks listed above in its own Linux environment, fixing the failures it found. The ML model is trained from scratch on the public Kaggle dataset cited in `ml/data/DATASET.md`, and the emergency red-flag wording in `ml/safety.py` was written for this project from standard public-health warning-sign lists (stroke FAST, heart-attack symptoms).

What I, Kadari Neeraj Kumar, personally did before submitting. Tick each box only after you have actually done it on your own machine; leave the rest unticked. These boxes are an honesty check, and a reviewer may ask about any of them:

- [ ] Ran `scripts\setup.bat` and `scripts\start.bat` on my machine and used the app end to end
- [ ] Read the main code paths: `backend/app/routes/patients.py`, `backend/app/schemas.py`, `frontend/src/pages/patient/Record.tsx`, `ml/model.py` (`docs/STUDY_GUIDE.md` walks through them)
- [ ] Re-ran the edge cases in "What was tested and verified" above on my own machine and saw the same results
- [ ] Can explain each item under "Key design decisions and trade-offs" and "My approach" above

## Licence and attribution

This project's own code is released under the MIT Licence, copyright 2026 Kadari Neeraj Kumar (see [LICENSE](LICENSE)).

The training data in `ml/data/` (`Training.csv`, `Testing.csv`) is the public Kaggle dataset [Disease Prediction Using Machine Learning](https://www.kaggle.com/datasets/kaushil268/disease-prediction-using-machine-learning) by kaushil268 (Open Database licence, see `ml/data/DATASET.md`). All code, including the model training code and the safety rules, was written for this project.
