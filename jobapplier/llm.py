"""All LLM calls. The model may only use facts from the user's profile."""
from __future__ import annotations

import json
import os

from openai import OpenAI

from .config import Profile, RolePreferences, openai_model

_client: OpenAI | None = None

GROUNDING = (
    "You help a real job seeker apply for jobs. Use ONLY facts from the candidate profile provided. "
    "Never invent employers, titles, degrees, skills, numbers or dates. If the profile does not "
    "contain the answer, say so (or return null) instead of guessing."
)


def client() -> OpenAI:
    global _client
    if _client is None:
        if not os.getenv("OPENAI_API_KEY"):
            raise SystemExit(
                "OPENAI_API_KEY is not set. Copy .env.example to .env and put your key in it."
            )
        _client = OpenAI()
    return _client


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


def _chat_json(system: str, user: str) -> dict:
    # Reasoning models such as GPT-6.2 Sol reject custom sampling settings.
    r = client().chat.completions.create(
        model=openai_model(),
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    return json.loads(r.choices[0].message.content or "{}")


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
