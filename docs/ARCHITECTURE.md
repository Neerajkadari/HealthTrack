# Architecture

```
Browser (React SPA, Vite dev server :5173)
   |  /api/* proxied
   v
FastAPI (:8000)  routes -> services -> SQLAlchemy -> SQLite (database/healthtrack.db)
                        \-> ml/ (Random Forest + safety rules, no web/DB code)
```

## Decisions

- **React + FastAPI, not Streamlit.** HealthTrack needs three role-based portals, routing and multi-user sessions, so the frontend is a React SPA rather than a single-user script UI, and the API is a real REST service.
- **Trained from scratch, not borrowed.** `ml/train_model.py` trains the Random Forest on the public Kaggle symptom dataset (see `ml/data/DATASET.md`) and the safety rules in `ml/safety.py` were written for this project. The backend, schema, auth, analytics and UI are all new code.
- **Separation:** `ml/model.py` knows nothing about HTTP or the database. `ml/safety.py` holds red-flag rules and is never mixed into model output. Routes call services; services hold logic; models and schemas are separate files.
- **Auth:** bcrypt password hashes, JWT with a `jti`. Each request loads the user from its table and checks `is_active`, so deactivation is immediate. A `revoked_tokens` table supports logout.
- **Authorisation:** `deps.get_patient_for_access` is the single place that decides if a caller may touch a patient's clinical data. The ID in the URL is only a lookup key.
- **Patient IDs:** `services/ids.py` increments a counter row inside the registration transaction. The first statement is a write, so SQLite serialises concurrent registrations.
- **Idempotent saves:** the symptom form sends a `client_request_id`. A repeat returns the first record (HTTP 200), enforced by a UNIQUE (patient_id, client_request_id) constraint. The button is also disabled while saving.
- **ML never blocks logging:** after a symptom is committed, an automatic assessment runs in a try/except. Failures are logged and ignored.
- **Time:** stored as naive UTC, serialised with a `Z` suffix, shown in the browser's local time.

## Backend layout

`backend/app/`: `main.py` (app, CORS, error format), `config.py`, `database.py`, `models.py`, `schemas.py`, `security.py`, `deps.py`, `seed.py`, `routes/{auth,patients,doctor,admin}.py`, `services/{ids,audit,analytics,ml_service}.py`.

## Frontend layout

`frontend/src/`: `api.ts` (fetch wrapper, session handling), `auth.tsx` (context), `App.tsx` (routes and role guards), `layouts/` (one per portal), `pages/{patient,doctor,admin}`, `components/` (UI kit, charts, shared tables), `test/`.
