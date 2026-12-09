"""Job discovery from public ATS board APIs (Greenhouse, Lever, Ashby)."""
from __future__ import annotations

import html
import re

import httpx

from .config import Config
from .db import Job

TIMEOUT = 20


def _strip(text: str | None) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def greenhouse(client: httpx.Client, slug: str) -> list[Job]:
    r = client.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", params={"content": "true"})
    r.raise_for_status()
    return [
        Job(
            id=f"greenhouse:{slug}:{j['id']}",
            ats="greenhouse",
            company=slug,
            title=j["title"],
            location=(j.get("location") or {}).get("name", ""),
            url=j["absolute_url"],
            description=_strip(j.get("content")),
        )
        for j in r.json().get("jobs", [])
    ]


def lever(client: httpx.Client, slug: str) -> list[Job]:
    r = client.get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
    r.raise_for_status()
    return [
        Job(
            id=f"lever:{slug}:{j['id']}",
            ats="lever",
            company=slug,
            title=j["text"],
            location=(j.get("categories") or {}).get("location", "") or "",
            url=j["hostedUrl"],
            description=_strip(j.get("descriptionPlain") or j.get("description")),
        )
        for j in r.json()
    ]


def ashby(client: httpx.Client, slug: str) -> list[Job]:
    r = client.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    r.raise_for_status()
    return [
        Job(
            id=f"ashby:{slug}:{j['id']}",
            ats="ashby",
            company=slug,
            title=j["title"],
            location=j.get("location", "") or ("Remote" if j.get("isRemote") else ""),
            url=j["jobUrl"],
            description=_strip(j.get("descriptionHtml") or j.get("descriptionPlain")),
        )
        for j in r.json().get("jobs", [])
    ]


FETCHERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}


INDIA_RX = re.compile(
    r"\b(india|bharat|bangalore|bengaluru|hyderabad|pune|mumbai|navi mumbai|thane|delhi|new delhi|ncr|"
    r"gurgaon|gurugram|noida|greater noida|ghaziabad|faridabad|chennai|kolkata|ahmedabad|gandhinagar|"
    r"kochi|cochin|coimbatore|thiruvananthapuram|trivandrum|jaipur|chandigarh|mohali|indore|nagpur|"
    r"bhubaneswar|mysore|mysuru|vadodara|lucknow|visakhapatnam|vizag|surat|nashik|patna|bhopal|"
    r"mangalore|mangaluru|hubli|vijayawada|madurai|kanpur|ranchi)\b",
    re.I,
)


def is_india(location: str) -> bool:
    """True only if the location text explicitly names India or an Indian city.

    A bare 'Remote' (or empty) location is NOT accepted: it can't be verified as India.
    """
    return bool(INDIA_RX.search(location or ""))


def passes_filters(job: Job, cfg: Config) -> bool:
    title, loc = job.title.lower(), job.location.lower()
    f = cfg.filters
    if f.india_only and not is_india(job.location):
        return False
    if f.title_include and not any(k.lower() in title for k in f.title_include):
        return False
    if any(k.lower() in title for k in f.title_exclude):
        return False
    if f.location_include and not any(k.lower() in loc for k in f.location_include):
        return False
    return True


def discover(cfg: Config) -> tuple[list[Job], list[str]]:
    jobs: list[Job] = []
    errors: list[str] = []
    with httpx.Client(timeout=TIMEOUT, headers={"User-Agent": "job-applier/0.1"}) as client:
        for ats, slugs in cfg.companies.items():
            fetcher = FETCHERS.get(ats)
            if not fetcher:
                errors.append(f"unknown ATS '{ats}'")
                continue
            for slug in slugs:
                try:
                    jobs += [j for j in fetcher(client, slug) if passes_filters(j, cfg)]
                except Exception as e:  # keep going on a bad slug
                    errors.append(f"{ats}/{slug}: {e}")
    return jobs, errors
