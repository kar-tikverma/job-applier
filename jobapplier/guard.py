"""Safety guard: top companies must NEVER be submitted automatically.

Any future auto-submit code path MUST call `assert_may_auto_submit()` first.
The built-in list below always applies; `safety.protected_companies` in
config.yaml only ADDS to it, it can never remove from it.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

DEFAULT_PROTECTED = [
    # Big tech
    "google", "alphabet", "deepmind", "youtube",
    "amazon", "aws", "amazon web services",
    "microsoft", "linkedin",
    "meta", "facebook", "instagram", "whatsapp",
    "apple",
    "netflix",
    # Finance
    "blackrock",
]


class ProtectedCompanyError(Exception):
    """Raised when something tries to auto-submit to a protected company."""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def is_protected(company: str, url: str = "", extra: list[str] | None = None) -> bool:
    """Whole-word match on company name/slug and the URL host (so 'meta' != 'metabase')."""
    host = urlparse(url).hostname or ""
    haystack = f" {_norm(company)} {_norm(host)} "
    names = DEFAULT_PROTECTED + list(extra or [])
    return any(f" {_norm(n)} " in haystack for n in names if _norm(n))


def assert_may_auto_submit(company: str, url: str, extra: list[str] | None, auto_submit_enabled: bool) -> None:
    if is_protected(company, url, extra):
        raise ProtectedCompanyError(
            f"'{company}' is a protected company: it must be reviewed and submitted by you, never automatically."
        )
    if not auto_submit_enabled:
        raise ProtectedCompanyError("Auto-submit is disabled (safety.auto_submit: false).")
