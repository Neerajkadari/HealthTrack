# Test report

Run on Linux (Python 3.10.12, Node 22, Chrome) against the final code. Nothing here was run on Windows.

## Summary

| Suite | Tool | Result |
|---|---|---|
| Backend, API, ML, persistence | pytest | **69 passed (64 original + 5 for open symptom API mode), 0 failed** (about 48 s) |
| Frontend | Vitest + Testing Library | **16 passed, 0 failed** |
| Browser end-to-end | Playwright driving Chrome at 1440x900 and 390x844 | **46 checks passed, 0 failed** |
| TypeScript | `tsc --noEmit` | no errors |
| Production build | `vite build` | succeeds (one chunk-size warning) |

## Backend (pytest) by file

| File | Tests | Covers |
|---|---|---|
| test_registration.py | 12 | ID generation, client-supplied ID ignored, same-name patients get different IDs, 24 concurrent registrations all unique, bcrypt hash stored, duplicate email, invalid input rejected, login/logout/token revocation, lockout, expired/invalid token, profile update |
| test_symptoms.py | 21 | One and many entries persist, empty/whitespace/missing/too-long description, severity 1 and 10 accepted, 0, 11, -3, 5.5, "5", "high", null, true rejected, server timestamp, newest first, idempotent double submit, single record, pagination, red-flag rule separate from severity, negation, ML failure does not break logging |
| test_access_control.py | 8 | Patient A/B isolation both ways across every endpoint, unauthenticated 401 on 12 endpoints, doctor search/open/history, doctor cannot write, patient and doctor blocked from admin, admin blocked from clinical data, other patient's assessment hidden |
| test_analytics.py | 4 | Patient analytics match the data, empty state, doctor dashboard metrics equal database counts, list filters and pagination |
| test_admin.py | 6 | Admin overview and lists (no password fields), create doctor, deactivate/reactivate (old tokens stop working), role change and last-admin protection, audit records key events, failed login audited |
| test_ml.py | 12 | Model loads (132 features, 41 conditions), inference, expected input vector, unknown symptom rejected, assessment saved and retrievable, auto assessment and no duplicates, no-match error, rules separate from model, model-unavailable returns 503 while logging still works, no unsupported diagnostic wording in API text, rule unit tests |
| test_persistence.py | 1 | Starts the real server, registers and logs symptoms, stops it, starts it again, data and ID counter still there |


## Browser E2E (46 checks)

Real UI, real backend, fresh seeded database: login validation, registration with validation and the generated ID on the success screen, patient sign-in, empty state, symptom form validation (empty, 0, 11, 5.5, text), four entries saved, double-click makes one entry, history newest first, dashboard chart has 4 points and total 4, insights and ML analysis with disclaimer, profile update, patient blocked from /doctor and /admin, signed-out redirect, doctor overview count equals the API, search by name and by ID, empty search, patient page (ID, 4 history rows, 4-point chart, pattern, assessment), rule flag for a demo patient, doctor blocked from /admin, admin lists (no hashes), create and deactivate a doctor, cannot deactivate self, audit log and filter, deactivated account cannot sign in, no horizontal overflow on a phone-size screen (patient and doctor), no unexpected failed API calls, no console errors. The two 4xx responses seen were the deliberate wrong-password and blocked-access checks.

Full list: `docs/e2e_results.json`. Screenshots: `screenshots/` (21 images, all taken from the running app).

## Problems found and fixed during testing

- Audit-log action filter removed underscores from the search text, so "admin.create_doctor" returned nothing (found by pytest, fixed).
- Doctor overview overflowed horizontally on a phone-size screen (found by the browser check, fixed by changing the entry layout).
- Rule badges were cut off in the doctor overview lists; severity-distribution axis label was clipped; trend chart labels repeated the same date. All fixed after viewing screenshots.
- Repeated identical automatic assessments cluttered the patient page; auto assessments now skip a repeat of the latest result.

## Not verified / limits of these results

- **Windows:** `setup.bat`, `start.bat`, `stop.bat`, `run_tests.bat` were never run on Windows. The commands inside them were run by hand on Linux.
- Only Chrome was used. No Firefox, Safari or real phone test.
- Vitest runs in jsdom, where charts have zero size. Charts were checked in the real browser (E2E data-point counts and screenshots), and the unit tests check chart data counts only.
- No load testing, no penetration test, no accessibility audit tool run.
- Concurrency was tested with 24 simultaneous registrations on SQLite, not on other databases.
- ML accuracy is the bundled-file number only (see docs/AI_ML.md).
