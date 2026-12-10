from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

load_dotenv(ROOT / ".env")

# Use the OS certificate store (needed behind corporate TLS-inspecting proxies).
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass


class Filters(BaseModel):
    india_only: bool = True  # only jobs whose location is in India (any city)
    title_include: list[str] = Field(default_factory=list)
    title_exclude: list[str] = Field(default_factory=list)
    location_include: list[str] = Field(default_factory=list)


class RolePreferences(BaseModel):
    preferred_roles: list[str] = Field(default_factory=list)
    acceptable_roles: list[str] = Field(default_factory=list)
    excluded_roles: list[str] = Field(default_factory=list)
    avoid_technologies: list[str] = Field(default_factory=list)
    learning_targets: list[str] = Field(default_factory=list)


class Scoring(BaseModel):
    min_score: int = 70
    daily_cap: int = 20


class Safety(BaseModel):
    # Extra companies to protect. The built-in top-company list always applies on top of this.
    protected_companies: list[str] = Field(default_factory=list)
    auto_submit: bool = False  # nothing auto-submits today; protected companies never will


class Config(BaseModel):
    safety: Safety = Safety()
    companies: dict[str, list[str]] = Field(default_factory=dict)
    filters: Filters = Filters()
    role_preferences: RolePreferences = RolePreferences()
    scoring: Scoring = Scoring()


class Demographics(BaseModel):
    """Voluntary self-identification answers. Empty = leave the question for the human.

    Use the word "decline" to pick the 'prefer not to say' option.
    These are only ever filled from here, never guessed by the LLM.
    """

    race: str = ""               # e.g. "Asian"
    hispanic_latino: str = ""    # "yes" | "no" | "decline"
    gender: str = ""             # "male" | "female" | "non-binary" | "decline"
    veteran_status: str = ""     # "not a veteran" | "veteran" | "decline"
    disability_status: str = ""  # "no" | "yes" | "decline"
    pronouns: str = ""
    sexual_orientation: str = ""
    transgender: str = ""        # "yes" | "no" | "decline"


class Profile(BaseModel):
    first_name: str
    last_name: str
    email: str
    phone: str = ""
    location: str = ""
    address_line1: str = ""
    address_line2: str = ""
    city: str = ""
    state: str = ""
    postal_code: str = ""
    linkedin: str = ""
    github: str = ""
    website: str = ""
    resume_path: str = "data/resume.pdf"
    work_authorization: str = ""
    notice_period: str = ""
    current_company: str = ""
    years_experience: float | int = 0
    salary_expectation: str = ""
    salary_floor_inr: int = 650000
    bengaluru_salary_floor_inr: int = 800000
    summary: str = ""
    experience: str = ""
    skills: list[str] = Field(default_factory=list)
    canned_answers: dict[str, str] = Field(default_factory=dict)
    demographics: Demographics = Demographics()
    target_roles: list[str] = Field(default_factory=list)
    avoid_roles: list[str] = Field(default_factory=list)
    learning_targets: list[str] = Field(default_factory=list)
    avoid_technologies: list[str] = Field(default_factory=list)

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def resume_abspath(self) -> Path:
        p = Path(self.resume_path)
        return p if p.is_absolute() else ROOT / p


def _load_yaml(name: str) -> dict:
    path = ROOT / name
    if not path.exists():
        raise SystemExit(f"Missing {name}. Copy {name.replace('.yaml', '.example.yaml')} to {name} and edit it.")
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_config() -> Config:
    return Config(**_load_yaml("config.yaml"))


def load_profile() -> Profile:
    return Profile(**_load_yaml("profile.yaml"))


DEFAULT_OPENAI_MODEL = "gpt-6-luna"


def openai_model() -> str:
    return os.getenv("OPENAI_MODEL", "").strip() or DEFAULT_OPENAI_MODEL
