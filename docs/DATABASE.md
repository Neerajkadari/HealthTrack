# Database

SQLite by default (`database/healthtrack.db`), created by `python -m backend.app.seed` or on first API start. Foreign keys are enforced (`PRAGMA foreign_keys=ON`), WAL mode is on. Timestamps are UTC.

| Table | Purpose | Key columns / constraints |
|---|---|---|
| `patients` | Patient accounts | `id` UUID PK; `public_id` UNIQUE + index (HT-P-YYYY-NNNNN); `email` UNIQUE; `full_name`; `date_of_birth`; `gender`; `phone`; `password_hash`; `created_at` (indexed); `is_active`; `is_demo` |
| `doctors` | Doctor accounts | `id` UUID PK; `email` UNIQUE; `full_name`; `password_hash`; `role`='doctor'; `is_active`; `created_at` |
| `admins` | Admin accounts | same shape, `role`='admin' |
| `symptom_logs` | One row per submitted symptom | `id` UUID PK; `patient_id` FK -> patients; `description` (max 500); `severity` int; `duration`; `notes` (max 2000); `created_at` (server time); `client_request_id`; `safety_flags` (JSON of rule hits). UNIQUE (patient_id, client_request_id). Index (patient_id, created_at) |
| `ml_assessments` | Saved model outputs | `id` UUID PK; `patient_id` FK; `symptom_log_ids` (JSON); `input_symptoms` (JSON); `predicted_condition`; `model_score`; `alternatives` (JSON); `safety_flags` (JSON); `model_version`; `source` (manual/auto); `created_at` |
| `audit_logs` | Who did what | `id` UUID PK; `actor_id`; `actor_role`; `action` (indexed); `target_type`; `target_id`; `detail`; `created_at` (indexed) |
| `id_counters` | Patient ID sequence | `year` PK; `value` |
| `revoked_tokens` | Signed-out sessions | `jti` PK; `expires_at` |

Email uniqueness across the three account tables is checked in the application, and each table has its own UNIQUE constraint. Writes use transactions: an action and its audit row commit together. All queries go through SQLAlchemy with bound parameters. Search wildcards typed by users are escaped.

Severity range 1 to 10 is enforced by the API validators. A database CHECK constraint is not added, which is a small gap if someone writes to the database directly.
