"""Voluntary self-ID answers (race, gender, veteran, disability, ...).

Answers come ONLY from profile.demographics. Nothing is guessed by the LLM.
An empty value means "leave it for the human".
"""
from __future__ import annotations

import re

from .config import Profile

# Checked in order (more specific first).
CATEGORIES: list[tuple[str, re.Pattern]] = [
    ("transgender", re.compile(r"transgender", re.I)),
    ("hispanic_latino", re.compile(r"hispanic|latino|latinx", re.I)),
    ("sexual_orientation", re.compile(r"sexual|orientation", re.I)),
    ("gender", re.compile(r"gender", re.I)),
    ("pronouns", re.compile(r"pronoun", re.I)),
    ("veteran_status", re.compile(r"veteran|military", re.I)),
    ("disability_status", re.compile(r"disabilit", re.I)),
    ("race", re.compile(r"\brace\b|racial|ethnic", re.I)),
]

DECLINE = re.compile(r"decline|prefer not|do(n'?t| not) (wish|want)|not wish|choose not|rather not", re.I)

# Option-matching patterns per category and normalized value.
YES = re.compile(r"^\s*yes\b", re.I)
NO = re.compile(r"^\s*no\b|do not|not hispanic|not latino|i am not", re.I)

# Short text to type into search-style dropdowns (no option list available).
QUERY = {
    "veteran_status": {"not a veteran": "not a", "veteran": "identify", "decline": "wish"},
    "disability_status": {"no": "No", "yes": "Yes", "decline": "not want"},
    "hispanic_latino": {"no": "No", "yes": "Yes", "decline": "decline"},
    "transgender": {"no": "No", "yes": "Yes", "decline": "decline"},
}


def category(label: str) -> str | None:
    for name, rx in CATEGORIES:
        if rx.search(label):
            return name
    return None


def _pick(cat: str, value: str, options: list[str]) -> str | None:
    v = value.strip().lower()
    if v == "decline":
        return next((o for o in options if DECLINE.search(o)), None)

    if cat == "veteran_status":
        if v in ("not a veteran", "no", "never served"):
            for rx in (r"not a (protected )?veteran", r"\bnot\b.*veteran", r"^\s*no\b", r"never served"):
                hit = next((o for o in options if re.search(rx, o, re.I)), None)
                if hit:
                    return hit
            return None
        hit = next((o for o in options if re.search(r"identify|^\s*yes|i am a (protected )?veteran", o, re.I)
                    and not re.search(r"not a", o, re.I)), None)
        return hit

    if cat == "disability_status":
        rx = YES if v == "yes" else NO
        return next((o for o in options if rx.search(o) and not DECLINE.search(o)), None)

    if cat in ("hispanic_latino", "transgender"):
        rx = YES if v == "yes" else NO
        return next((o for o in options if rx.search(o) and not DECLINE.search(o)), None)

    if cat == "gender":
        synonyms = {"male": r"\b(male|man)\b", "female": r"\b(female|woman)\b",
                    "non-binary": r"non[- ]?binary"}
        rx = synonyms.get(v, re.escape(v))
        return next((o for o in options if re.search(rx, o, re.I)), None)

    # race, pronouns, sexual orientation: whole-word containment, prefer shortest match
    hits = [o for o in options if re.search(rf"\b{re.escape(v)}\b", o, re.I)]
    return min(hits, key=len) if hits else None


def answer(p: Profile, label: str, options: list[str] | None) -> str | None:
    """Return the option text (or text to type) for a self-ID question, or None to leave it to the human."""
    cat = category(label)
    if cat is None:
        return None
    value = (getattr(p.demographics, cat) or "").strip()
    if not value:
        return None
    if options:
        return _pick(cat, value, options)
    # free text / search dropdown
    return QUERY.get(cat, {}).get(value.lower(), value)
