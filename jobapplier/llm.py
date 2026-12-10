"""All LLM calls. The model may only use facts from the user's profile."""
from __future__ import annotations

import json
import os
from time import monotonic, sleep

import httpx

from .config import DEFAULT_OPENAI_MODEL, Profile, RolePreferences, openai_model

OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"
_last_request_started: float | None = None

GROUNDING = (
    "You help a real job seeker apply for jobs. Use ONLY facts from the candidate profile provided. "
    "Never invent employers, titles, degrees, skills, numbers or dates. If the profile does not "
    "contain the answer, say so (or return null) instead of guessing."
)


def _profile_text(p: Profile) -> str:
    return (
        f"Name: {p.full_name}\nLocation: {p.location}\nYears of experience: {p.years_experience}\n"
        f"Current company: {p.current_company}\nWork authorization: {p.work_authorization}\n"
        f"Notice period: {p.notice_period}\nSkills: {', '.join(p.skills)}\n\n"
        f"Summary:\n{p.summary}\n\nExperience:\n{p.experience}"
    )


def _preferences_text(p: Profile, preferences: RolePreferences | None, india_only: bool) -> str:
    preferred = p.target_roles or (preferences.preferred_roles if preferences else [])
    acceptable = preferences.acceptable_roles if preferences else []
    excluded = p.avoid_roles or (preferences.excluded_roles if preferences else [])
    avoid_tech = p.avoid_technologies or (preferences.avoid_technologies if preferences else [])
    learning = p.learning_targets or (preferences.learning_targets if preferences else [])
    return (
        "\nROLE PREFERENCES:\n"
        f"Preferred roles: {', '.join(preferred) or 'not specified'}\n"
        f"Also acceptable: {', '.join(acceptable) or 'not specified'}\n"
        f"Exclude roles: {', '.join(excluded) or 'none specified'}\n"
        f"Avoid when required: {', '.join(avoid_tech) or 'none specified'}\n"
        f"Learning targets (do not claim as current skills): {', '.join(learning) or 'none specified'}\n"
        + ("Location: India only (any Indian city). Reject jobs that are not based in India.\n"
           if india_only else "")
    )


def _pace_requests() -> None:
    global _last_request_started

    try:
        requests_per_minute = int(os.getenv("OPENAI_REQUESTS_PER_MINUTE", "10"))
    except ValueError:
        requests_per_minute = 0
    if requests_per_minute <= 0:
        raise SystemExit("OPENAI_REQUESTS_PER_MINUTE must be a positive whole number.")

    if _last_request_started is not None:
        # Keep a small margin around the provider's rolling window.
        interval = 60 / requests_per_minute + 0.1
        delay = _last_request_started + interval - monotonic()
        if delay > 0:
            sleep(delay)
    _last_request_started = monotonic()


def _chat_json(system: str, user: str) -> dict:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise SystemExit("OPENAI_API_KEY is not set. Add a key from https://platform.openai.com/api-keys to .env.")

    model = openai_model()
    payload = {
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    if model == DEFAULT_OPENAI_MODEL:
        payload["reasoning_effort"] = "none"

    _pace_requests()
    response = httpx.post(
        OPENAI_CHAT_URL, headers={"Authorization": f"Bearer {key}"}, json=payload, timeout=30
    )
    if response.status_code == 429:
        raise RuntimeError("OpenAI API rate limit or quota reached. Check API billing and project limits before retrying.")
    response.raise_for_status()
    try:
        content = response.json()["choices"][0]["message"]["content"]
        result = json.loads(content)
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("OpenAI returned an invalid completion.") from exc
    if not isinstance(result, dict):
        raise RuntimeError("OpenAI returned a JSON value instead of an object.")
    return result


def score_job(
    p: Profile,
    title: str,
    company: str,
    location: str,
    description: str,
    preferences: RolePreferences | None = None,
    *,
    india_only: bool = True,
) -> tuple[int, str]:
    out = _chat_json(
        GROUNDING + ' Return JSON: {"score": 0-100 fit, "reason": one short sentence}. '
        "Score role preference fit heavily. Exclude frontend-heavy roles, excluded roles, and jobs "
        "that require avoided technologies. Treat learning targets as a positive only when the job "
        "is still suitable for someone learning them; never claim the candidate already knows them. "
        "Also penalize seniority, location and hard-skill mismatches.",
        f"CANDIDATE:\n{_profile_text(p)}{_preferences_text(p, preferences, india_only)}\n"
        f"\nJOB: {title} at {company} ({location})\n{description[:6000]}",
    )
    return int(out.get("score", 0)), str(out.get("reason", ""))


def answer_question(
    p: Profile, question: str, job_title: str, company: str, description: str, options: list[str] | None = None
) -> str | None:
    """Answer one application-form question. Returns None if it can't be answered from the profile."""
    for key, val in p.canned_answers.items():
        if key.lower() in question.lower():
            if options:
                for o in options:
                    if val.lower() == o.lower().strip():
                        return o
            else:
                return val
    opt_txt = f"\nChoose exactly one of these options: {options}" if options else ""
    out = _chat_json(
        GROUNDING + ' Return JSON: {"answer": string or null}. Keep text answers under 120 words '
        "unless the question demands more. For yes/no or option questions return the option text exactly.",
        f"CANDIDATE:\n{_profile_text(p)}\n\nJOB: {job_title} at {company}\n{description[:2500]}\n\n"
        f"QUESTION: {question}{opt_txt}",
    )
    ans = out.get("answer")
    return None if ans in (None, "") else str(ans)
