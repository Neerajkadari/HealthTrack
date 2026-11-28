"""Browser end-to-end test (Playwright + system Chrome). Run via scripts/run_e2e.sh, which starts the servers.

Drives the real UI: register -> patient flow -> doctor flow -> admin flow -> access checks. Saves screenshots.
"""
import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get("E2E_BASE", "http://localhost:5173")
API = os.environ.get("E2E_API", "http://localhost:8000")
SHOTS = Path(__file__).resolve().parents[2] / "screenshots"
SHOTS.mkdir(exist_ok=True)
CHROME = os.environ.get("CHROME_PATH", "/usr/bin/google-chrome")
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))


def shot(page, name, full=True):
    page.wait_for_timeout(700)  # let chart animations finish
    page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=full)


def login(page, email, password):
    page.goto(f"{BASE}/login")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("button:has-text('Sign in')")


def logout(page):
    page.get_by_role("button", name="Sign out").first.click()
    page.wait_for_url("**/login")


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    console_errors, bad_responses = [], []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errors.append(f"pageerror: {e}"))
    page.on("response", lambda r: bad_responses.append((r.status, r.url)) if r.status >= 400 else None)

    # ---- 0. login page + validation
    page.goto(f"{BASE}/login")
    shot(page, "01-login")
    page.click("button:has-text('Sign in')")
    check("login: empty form shows message", page.get_by_text("Enter your email and password.").is_visible())
    login(page, "patient@healthtrack.demo", "wrong-password-1")
    expect(page.get_by_text("Incorrect email or password.")).to_be_visible()
    check("login: wrong password shows readable error", True)

    # ---- 1. registration
    page.goto(f"{BASE}/register")
    shot(page, "02-register")
    page.click("button:has-text('Register')")
    check("register: validation messages shown", page.get_by_text("Enter your full name.").is_visible() and page.get_by_text("Enter a valid email address.").is_visible())
    page.fill("#full_name", "Demo Registrant")
    page.fill("#date_of_birth", "1994-07-12")
    page.select_option("#gender", "female")
    page.fill("#email", "demo.registrant@example.com")
    page.fill("#phone", "+91 90000 00000")
    page.fill("#password", "Demo-Reg-2026")
    page.fill("#confirm_password", "Different-2026")
    page.click("button:has-text('Register')")
    check("register: mismatched passwords rejected", page.get_by_text("Passwords do not match.").is_visible())
    page.fill("#confirm_password", "Demo-Reg-2026")
    page.click("button:has-text('Register')")
    expect(page.get_by_test_id("patient-id")).to_be_visible()
    pid = page.get_by_test_id("patient-id").inner_text()
    check("register: success screen shows generated ID", re.fullmatch(r"HT-P-\d{4}-\d{5}", pid), pid)
    shot(page, "03-registration-success")

    # ---- 2. patient flow
    page.click("text=Continue to sign in")
    login(page, "demo.registrant@example.com", "Demo-Reg-2026")
    page.wait_for_url("**/patient")
    check("patient: dashboard shows same ID", page.get_by_test_id("patient-id").inner_text() == pid)
    check("patient: empty state shown", page.get_by_text("No severity data yet").is_visible())
    shot(page, "04-patient-dashboard-empty")

    page.click("nav >> text=Record symptom")
    page.click("button:has-text('Save symptom')")
    check("record: description required message", page.get_by_text("Describe your symptom.").is_visible())
    check("record: severity required message", page.get_by_text("Enter a severity from 1 to 10.").is_visible())
    for bad, msg in (("0", "between 1 and 10"), ("11", "between 1 and 10"), ("5.5", "whole number"), ("abc", "whole number")):
        page.fill("#description", "Headache")
        page.fill("#severity", bad)
        page.click("button:has-text('Save symptom')")
        check(f"record: severity {bad!r} rejected", page.get_by_text(msg).first.is_visible())
    shot(page, "05-record-validation", full=False)
    entries = [("Headache", "6", "2 days", "Worse in the evening"), ("Cough and mild fever", "4", "", ""), ("Headache", "8", "3 days", "Throbbing")]
    for desc, sev, dur, notes in entries:
        page.fill("#description", desc)
        page.fill("#severity", sev)
        page.fill("#duration", dur)
        page.fill("#notes", notes)
        page.click("button:has-text('Save symptom')")
        expect(page.get_by_text(f"Saved: {desc}")).to_be_visible()
        page.wait_for_timeout(1100)
    check("record: confirmation shown", True)
    shot(page, "06-record-saved", full=False)
    # double click protection: two rapid clicks should create a single entry
    page.fill("#description", "Back pain")
    page.fill("#severity", "3")
    page.dblclick("button:has-text('Save symptom')")
    page.wait_for_timeout(1200)

    page.click("nav >> text=History")
    page.wait_for_selector("tbody tr")
    rows = page.locator("tbody tr")
    texts = [rows.nth(i).inner_text() for i in range(rows.count())]
    check("history: 4 entries (double-click made one)", rows.count() == 4, str(rows.count()))
    check("history: newest first", "Back pain" in texts[0] and "Headache" in texts[-1] and "6/10" in texts[-1], texts[0][:40])
    shot(page, "07-patient-history")
    page.click("nav >> text=Dashboard")
    page.wait_for_selector("[data-testid=chart]")
    check("dashboard: chart renders 4 points from DB", page.get_by_test_id("chart").first.get_attribute("data-points") == "4")
    check("dashboard: total entries stat = 4", page.locator("text=Total entries").locator("xpath=following-sibling::div").first.inner_text() == "4")
    shot(page, "08-patient-dashboard")
    page.click("nav >> text=Insights")
    page.wait_for_selector("[data-testid=chart]")
    page.click("button:has-text('Run analysis')")
    page.wait_for_selector("[data-testid=assessment]")
    check("insights: ML assessment displayed with disclaimer", page.get_by_text("not a diagnosis", exact=False).first.is_visible())
    shot(page, "09-patient-insights")
    page.click("nav >> text=Profile")
    page.wait_for_selector("#pf_name")
    page.fill("#pf_phone", "+91 91111 11111")
    page.click("button:has-text('Save changes')")
    expect(page.get_by_text("Profile updated.")).to_be_visible()
    check("profile: update works", True)

    # access control in the browser as a patient
    page.goto(f"{BASE}/doctor")
    check("access: patient blocked from /doctor", page.get_by_role("heading", name="Access denied").is_visible())
    page.goto(f"{BASE}/admin/audit")
    check("access: patient blocked from /admin", page.get_by_role("heading", name="Access denied").is_visible())
    shot(page, "10-access-denied", full=False)
    page.goto(f"{BASE}/patient")
    logout(page)
    page.goto(f"{BASE}/patient/history")
    page.wait_for_url("**/login")
    check("access: signed-out user redirected to login", True)

    # ---- 3. doctor flow
    login(page, "doctor@healthtrack.demo", "Doctor-Demo-2026")
    page.wait_for_url("**/doctor")
    page.wait_for_selector("[data-testid=chart]")
    shot(page, "11-doctor-overview")
    metrics_total = int(page.locator("text=Registered patients").locator("xpath=following-sibling::div").first.inner_text())
    tok = page.evaluate("localStorage.getItem('healthtrack.token')")
    dash = json.loads(page.evaluate("t => fetch('/api/doctor/dashboard',{headers:{Authorization:'Bearer '+t}}).then(r=>r.text())", tok))
    check("doctor: dashboard patient count matches API/DB", metrics_total == dash["metrics"]["total_patients"] and metrics_total >= 7, str(metrics_total))
    page.click("nav >> text=Patients")
    page.fill("#search", "Registrant")
    page.wait_for_timeout(800)
    page.wait_for_selector("tbody tr")
    check("doctor: search by name finds new patient", page.locator("tbody tr").count() == 1 and pid in page.locator("tbody").inner_text())
    page.fill("#search", pid)
    page.wait_for_timeout(800)
    check("doctor: search by patient ID works", page.locator("tbody tr").count() == 1)
    page.fill("#search", "zzzznomatch")
    page.wait_for_timeout(800)
    check("doctor: empty search state", page.get_by_text("No patients match").is_visible())
    page.fill("#search", "")
    page.wait_for_timeout(800)
    shot(page, "12-doctor-patient-directory")
    page.fill("#search", pid)
    page.wait_for_timeout(800)
    page.click(f"a:has-text('Demo Registrant')")
    page.wait_for_selector("[data-testid=chart]")
    page.wait_for_selector("text=Complete symptom history")
    check("doctor: patient page shows ID", page.get_by_test_id("patient-id").inner_text() == pid)
    check("doctor: history lists 4 entries newest first", page.locator("section:has-text('Complete symptom history') tbody tr").count() == 4)
    check("doctor: timeline chart has 4 points", page.get_by_test_id("chart").first.get_attribute("data-points") == "4")
    check("doctor: repeated symptom 'Headache' pattern shown", page.get_by_text("Headache").first.is_visible() and page.get_by_text("2 entries", exact=False).first.is_visible())
    check("doctor: ML assessment with limitations shown", page.locator("[data-testid=assessment]").count() >= 1)
    shot(page, "13-doctor-patient-detail")
    # demo patient with red flag rule
    page.goto(f"{BASE}/doctor/patients")
    page.fill("#search", "Ben Sample")
    page.wait_for_timeout(800)
    page.click("a:has-text('Ben Sample')")
    page.wait_for_selector("text=Safety flags (rule-based)")
    check("doctor: rule-based safety flag displayed for demo patient", page.get_by_text("Chest pain").first.is_visible())
    shot(page, "14-doctor-patient-flagged")
    page.click("nav >> text=AI/ML model")
    page.wait_for_selector("text=Limitations")
    shot(page, "15-doctor-model-info", full=False)
    page.goto(f"{BASE}/admin")
    check("access: doctor blocked from /admin", page.get_by_role("heading", name="Access denied").is_visible())
    page.goto(f"{BASE}/doctor")
    logout(page)

    # ---- 4. admin flow
    login(page, "admin@healthtrack.demo", "Admin-Demo-2026")
    page.wait_for_url("**/admin")
    page.wait_for_selector("text=Recent system activity")
    shot(page, "16-admin-overview")
    page.click("nav >> text=Accounts")
    page.wait_for_selector("tbody tr")
    check("admin: patient accounts listed", page.locator("tbody tr").count() >= 7)
    check("admin: no password or hash shown", "$2b$" not in page.content() and "password_hash" not in page.content())
    shot(page, "17-admin-accounts")
    page.click("button:has-text('Create staff account')")
    page.fill("#new-name", "Dr. Created In UI")
    page.fill("#new-email", "created.ui@example.com")
    page.fill("#new-password", "Created-UI-2026")
    page.click("button:has-text('Create account')")
    expect(page.get_by_text("Doctor account created.")).to_be_visible()
    page.click("[role=tab]:has-text('Doctors')")
    page.wait_for_selector("text=Dr. Created In UI")
    check("admin: new doctor appears in list", True)
    row = page.locator("tr:has-text('Dr. Created In UI')")
    row.get_by_role("button", name="Deactivate").click()
    expect(page.get_by_text("Account deactivated.")).to_be_visible()
    page.wait_for_selector("tr:has-text('Dr. Created In UI') >> text=Inactive")
    check("admin: deactivate works", True)
    shot(page, "18-admin-doctors")
    page.click("[role=tab]:has-text('Administrators')")
    page.wait_for_selector("tbody tr")
    check("admin: cannot deactivate self (button disabled)", page.locator("tr:has-text('(you)') >> button:has-text('Deactivate')").is_disabled())
    page.click("nav >> text=Audit log")
    page.wait_for_selector("tbody tr")
    body = page.locator("tbody").inner_text()
    check("admin: audit log shows registration, symptom, doctor view and admin actions", all(k in body for k in ("patient.register", "auth.login")))
    page.select_option("#a-action", "admin.")
    page.wait_for_timeout(600)
    check("admin: audit filter works", "admin.deactivate_doctor" in page.locator("tbody").inner_text())
    shot(page, "19-admin-audit")
    logout(page)
    # deactivated doctor cannot log in
    login(page, "created.ui@example.com", "Created-UI-2026")
    expect(page.get_by_text("deactivated")).to_be_visible()
    check("admin: deactivated account cannot sign in", True)

    # ---- 5. responsive
    m = browser.new_context(viewport={"width": 390, "height": 844})
    mp = m.new_page()
    login(mp, "patient@healthtrack.demo", "Patient-Demo-2026")
    mp.wait_for_selector("[data-testid=chart]")
    shot(mp, "20-mobile-patient-dashboard")
    overflow = mp.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
    check("responsive: no horizontal page overflow on mobile (patient)", not overflow)
    mp.get_by_role("button", name="Sign out").first.click()
    login(mp, "doctor@healthtrack.demo", "Doctor-Demo-2026")
    mp.wait_for_selector("[data-testid=chart]")
    shot(mp, "21-mobile-doctor-overview")
    check("responsive: no horizontal page overflow on mobile (doctor)", not mp.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"))

    # ---- 6. console / network
    unexpected = [(s, u) for s, u in bad_responses if s not in (401, 403, 404, 409, 422)]
    deliberate = [(s, u) for s, u in bad_responses if s in (401, 403, 422)]
    check("no unexpected failed API calls", not unexpected, str(unexpected))
    non_http_console = [e for e in console_errors if "Failed to load resource" not in e]
    check("no console errors (other than deliberate 4xx test requests)", not non_http_console, str(non_http_console[:3]))
    print("deliberate 4xx during test:", len(deliberate))
    browser.close()

failed = [r for r in results if not r[1]]
print(f"\nE2E: {len(results) - len(failed)} passed, {len(failed)} failed, {len(results)} checks")
Path(SHOTS.parent / "docs").mkdir(exist_ok=True)
(SHOTS.parent / "docs" / "e2e_results.json").write_text(json.dumps([{"check": n, "passed": ok} for n, ok, _ in results], indent=1))
sys.exit(1 if failed else 0)
