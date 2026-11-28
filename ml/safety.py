"""Rule-based red-flag checks. Deliberately separate from the ML model.

The rules below are HealthTrack's own list, written for this project from widely
published emergency warning signs (the stroke FAST signs, heart-attack warning
lists, and general first-aid guidance). A rule fires only when the patient's own
free text contains an explicit phrase. Severity scores alone never create a red
flag.
"""
from __future__ import annotations

import re

RED_FLAG_RULES: list[dict] = [
    {"code": "chest_pain", "label": "Chest pain", "phrases": ["chest pain", "chest tightness", "pressure in my chest", "chest pressure"],
     "message": "Chest pain can signal a heart or lung emergency."},
    {"code": "breathing", "label": "Difficulty breathing", "phrases": ["breathless", "shortness of breath", "short of breath", "difficulty breathing", "can't breathe", "cannot breathe", "trouble breathing"],
     "message": "Struggling to breathe needs urgent medical attention."},
    {"code": "one_sided_weakness", "label": "One-sided weakness", "phrases": ["weakness of one body side", "one side weak", "weakness on one side", "arm weakness", "face drooping", "facial droop"],
     "message": "Weakness or drooping on one side is a possible stroke warning."},
    {"code": "slurred_speech", "label": "Slurred speech", "phrases": ["slurred speech", "slurring", "difficulty speaking"],
     "message": "Slurred speech is a possible stroke warning."},
    {"code": "confusion", "label": "Confusion or reduced awareness", "phrases": ["confusion", "confused", "altered sensorium", "disoriented", "fainted", "passed out", "unconscious", "coma"],
     "message": "Sudden confusion or loss of consciousness can be medically urgent."},
    {"code": "coughing_blood", "label": "Coughing blood", "phrases": ["blood in sputum", "coughing blood", "coughing up blood", "cough blood"],
     "message": "Coughing up blood warrants urgent medical review."},
    {"code": "internal_bleeding", "label": "Possible internal bleeding", "phrases": ["stomach bleeding", "vomiting blood", "blood in stool", "black stool", "bloody stool"],
     "message": "Signs of internal bleeding need emergency care."},
    {"code": "fast_heart_rate", "label": "Very fast heart rate", "phrases": ["fast heart rate", "racing heart", "heart racing", "palpitations"],
     "message": "A racing heart together with other symptoms can be urgent."},
]

_NEGATION = re.compile(r"\b(no|not|without|denies|never)\s+(any\s+)?$")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip()


def check_red_flags(text: str) -> list[dict]:
    """Return rule hits for a piece of free text. Simple negation ('no chest pain') is skipped."""
    t = _norm(text)
    hits = []
    for rule in RED_FLAG_RULES:
        for phrase in rule["phrases"]:
            idx = t.find(phrase)
            if idx == -1:
                continue
            if _NEGATION.search(t[:idx]):
                continue
            hits.append({"code": rule["code"], "label": rule["label"], "message": rule["message"], "matched_phrase": phrase})
            break
    return hits


SYNONYMS = {
    "fever": "High Fever", "temperature": "High Fever", "tired": "Fatigue", "exhausted": "Fatigue",
    "short of breath": "Breathlessness", "shortness of breath": "Breathlessness", "can't breathe": "Breathlessness",
    "throwing up": "Vomiting", "sore throat": "Patches In Throat", "runny nose": "Runny Nose",
    "belly pain": "Abdominal Pain", "stomach ache": "Stomach Pain", "tummy ache": "Stomach Pain",
    "dizzy": "Dizziness", "itchy": "Itching", "rash": "Skin Rash", "chills": "Chills",
    "joint ache": "Joint Pain", "body ache": "Muscle Pain", "loose motion": "Diarrhoea", "diarrhea": "Diarrhoea",
    "pounding heart": "Fast Heart Rate", "racing heart": "Fast Heart Rate",
}


def match_vocabulary(text: str, vocabulary: list[str]) -> list[str]:
    """Map free text onto the model's own symptom names (exact phrase or small synonym list)."""
    t = _norm(text)
    found: list[str] = []
    for name in vocabulary:
        if re.search(r"\b" + re.escape(name.lower()) + r"\b", t) and name not in found:
            found.append(name)
    for phrase, name in SYNONYMS.items():
        if phrase in t and name in vocabulary and name not in found:
            found.append(name)
    return found
