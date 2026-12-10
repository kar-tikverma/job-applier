"""Fill a REAL application form headlessly (never submits) and report what happened.

Usage: python scripts/dry_run_real_form.py <greenhouse|lever|ashby> <company-slug> [job-index]
The LLM is stubbed, so no OpenAI API key is needed and free-text questions are left blank.
A screenshot is saved to data/dry_run_<ats>.png.
"""
from __future__ import annotations

import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from jobapplier import applier, llm, sources  # noqa: E402
from jobapplier.config import DATA_DIR, load_profile  # noqa: E402


def main() -> None:
    ats, slug = sys.argv[1], sys.argv[2]
    idx = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    with httpx.Client(timeout=20) as c:
        jobs = sources.FETCHERS[ats](c, slug)
    jobs = [j for j in jobs if sources.is_india(j.location)] or jobs
    job = asdict(jobs[idx])
    print(f"JOB: {job['title']} | {job['location']} | {job['url']}")

    # Stub: canned answers still work, everything else is "unknown" -> left for the human.
    profile = load_profile()
    orig = llm.answer_question

    def stub(p, question, title, company, desc, options=None):
        for k, v in p.canned_answers.items():
            if k.lower() in question.lower():
                return v
        return None

    llm.answer_question = stub
    job["cover_letter"] = "(dry run cover letter)"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1100, "height": 900})
        res = applier.fill_application(page, ats, job, profile)
        shot = DATA_DIR / f"dry_run_{ats}.png"
        page.screenshot(path=str(shot), full_page=True)
        print("URL after load:", page.url)
        browser.close()
    llm.answer_question = orig

    print(f"\nFILLED ({len(res.filled)}):")
    for f in res.filled:
        print("  +", f)
    print(f"\nNEEDS YOU ({len(res.needs_input)}):")
    for n in res.needs_input:
        print("  -", n)
    print("\nscreenshot:", shot)


if __name__ == "__main__":
    main()
