# API

Interactive docs: http://localhost:8000/docs (Swagger) and /redoc. All endpoints except register, login and health need `Authorization: Bearer <token>`. Exception: with `HEALTHTRACK_OPEN_SYMPTOM_API=1` (off by default), `POST` and `GET /api/patients/{patient_id}/symptoms` also work with no token. See the README.

Errors are JSON: `{"detail": "readable message"}`; validation errors (422) also include `"errors": [{"field", "message"}]`. Codes used: 401 not signed in or expired, 403 not allowed, 404 not found, 409 conflict, 422 invalid, 429 too many sign-ins, 503 ML unavailable.

## Authentication
| Method | Path | Notes |
|---|---|---|
| POST | /api/auth/register | Patient registration. Returns the generated `patient_id`. Any ID in the body is ignored |
| POST | /api/auth/login | Email + password for any role. Returns token and user |
| POST | /api/auth/logout | Revokes the token |
| GET | /api/auth/me | Current user |

## Patients and symptoms
| Method | Path | Who |
|---|---|---|
| GET / PATCH | /api/patients/me | Patient: own profile, update name, phone, gender, date of birth |
| POST | /api/patients/{patient_id}/symptoms | Patient, own ID only. Body: `description`, `severity` (integer 1 to 10), optional `duration`, `notes`, `client_request_id`. 201 created, 200 if the same `client_request_id` was already saved |
| GET | /api/patients/{patient_id}/symptoms?limit&offset | Patient (own) or doctor. Newest first |
| GET | /api/patients/{patient_id}/symptoms/{symptom_id} | Patient (own) or doctor |

## Analytics (patient own data, or doctor)
`GET /api/patients/{patient_id}/analytics/` + `summary`, `severity-trend`, `frequency`, `severity-distribution`, `patterns`.

## Machine learning
| Method | Path | Notes |
|---|---|---|
| GET | /api/ml/info | Model version, symptom list, bundled-test accuracy, limitations |
| POST | /api/patients/{patient_id}/assessments | Patient (own) or doctor. Body `{"symptoms": [...]}` (model symptom names) or `{}` to use the last 14 days of entries. Saves and returns the assessment |
| GET | /api/patients/{patient_id}/assessments | Previous assessments, newest first |
| GET | /api/assessments/{id} | One assessment (owner or doctor) |

## Doctor
`GET /api/doctor/dashboard`, `GET /api/doctor/patients?q&flag&sort&page&page_size`, `GET /api/doctor/patients/{patient_id}`.

## Admin
| Method | Path | Notes |
|---|---|---|
| GET | /api/admin/overview | Counts and recent activity |
| GET | /api/admin/accounts?role=patient\|doctor\|admin&q&page | List |
| POST | /api/admin/accounts | Create doctor or admin |
| PATCH | /api/admin/accounts/{role}/{id} | Rename, activate/deactivate (not yourself, not the last admin) |
| POST | /api/admin/accounts/{role}/{id}/role | Move a staff account between doctor and admin |
| GET | /api/admin/audit?actor_role&action&page | Audit log |

System: `GET /api/health`.
