"""End-to-end check of the form filler on a realistic local form (LLM stubbed, no network)."""
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from jobapplier import applier, llm
from jobapplier.config import Demographics, Profile

FORM = Path(__file__).parent / "fixtures" / "form.html"


@pytest.fixture
def profile(tmp_path):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fake")
    return Profile(
        first_name="Kartik", last_name="Verma", email="k@example.com", phone="8968630425",
        address_line1="H-103, Umang Winter Hills", address_line2="Sector 77",
        city="Gurugram", state="Haryana", postal_code="122004",
        notice_period="0 days", resume_path=str(resume),
        salary_floor_inr=650000, bengaluru_salary_floor_inr=800000,
        demographics=Demographics(race="Asian", hispanic_latino="no", gender="male",
                                  veteran_status="not a veteran", disability_status="no"),
        canned_answers={"legally authorized": "Yes", "require sponsorship": "No"},
    )


@pytest.fixture
def llm_calls(monkeypatch):
    calls = []

    def fake(p, question, job_title, company, description, options=None):
        calls.append(question)
        # mimic the real canned-answer shortcut first
        for k, v in p.canned_answers.items():
            if k.lower() in question.lower():
                return v
        if "notice" in question.lower():
            return "0 days"
        if "opportunity" in question.lower():
            return "LLM ANSWER"
        return None

    monkeypatch.setattr(llm, "answer_question", fake)
    return calls


def run(profile, location="Pune, India"):
    job = {"id": "other:acme:1", "url": FORM.as_uri(), "title": "Backend Engineer", "company": "acme",
           "description": "d", "location": location, "cover_letter": "My cover letter."}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        res = applier.fill_application(page, "other", job, profile)
        vals = page.evaluate(
            """() => Object.fromEntries([...document.querySelectorAll('input,textarea,select')]
                 .filter(e => e.type !== 'radio' && e.type !== 'checkbox' && e.type !== 'file')
                 .map(e => [e.name, e.value]))"""
        )
        radios = page.evaluate(
            """() => Object.fromEntries([...document.querySelectorAll('input[type=radio]:checked')]
                 .map(e => [e.name, e.value]))"""
        )
        consent = page.evaluate("() => document.querySelector('[name=consent]').checked")
        files = page.evaluate("() => document.querySelector('#rs').files.length")
        title = page.title()
        browser.close()
    return res, vals, radios, consent, files, title


def test_form_fill(profile, llm_calls):
    res, v, radios, consent, files, title = run(profile)

    # standard fields
    assert (v["fn"], v["ln"], v["em"], v["ph"]) == ("Kartik", "Verma", "k@example.com", "8968630425")
    # address lines never contain city/state/pin
    assert v["a1"] == "H-103, Umang Winter Hills"
    assert v["a2"] == "Sector 77"
    assert (v["ci"], v["st"], v["pc"]) == ("Gurugram", "Haryana", "122004")
    # blank linkedin/github stay blank and are never sent to the LLM
    assert v["li"] == "" and v["gh"] == ""
    assert not any("linkedin" in q.lower() or "github" in q.lower() for q in llm_calls)
    # regression: words containing 'unit'/'state' inside sentences are NOT address fields
    assert v["np"] == "0 days"
    # open-ended / essay / cover-letter boxes are NEVER written by the agent and never sent to the LLM
    assert v["op"] == "" and v["cl"] == "" and v["why1"] == ""
    assert not any("opportunity" in q.lower() or "why" in q.lower() or "cover" in q.lower() for q in llm_calls)
    # resume uploaded; a cover-letter file input is left alone (flagged because it is required)
    assert files == 1
    # self-ID from profile only, never the LLM
    assert v["gd"] == "Male"
    assert v["rc"] == "Asian (Not Hispanic or Latino)"
    assert v["vt"] == "I am not a protected veteran"
    assert v["ds"].startswith("No, I do not have a disability")
    assert v["pn"] == ""  # pronouns unset -> left for the human
    assert radios["hl"] == "n"
    assert not any(q for q in llm_calls if q.lower().startswith(("gender", "race", "veteran", "disab", "are you hispanic")))
    # authorization / sponsorship
    assert radios["wa"] == "y" and radios["sp"] == "n"
    # consent checkbox untouched; form NOT submitted
    assert consent is False
    assert title != "SUBMITTED"


def test_lever_style_radio_question_text_and_self_id(profile, llm_calls):
    res, _, radios, *_ = run(profile)
    assert radios["lg"] == "Male"  # question text was read from .application-label -> gender self-ID
    assert not any("male" == n.strip().lower() for n in res.needs_input)


def test_ashby_style_yes_no_buttons(profile, llm_calls):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        job = {"id": "other:acme:1", "url": FORM.as_uri(), "title": "t", "company": "c", "description": "d",
               "location": "Pune, India", "cover_letter": "x"}
        res = applier.fill_application(page, "other", job, profile)
        chosen = page.evaluate("() => document.querySelector('[class*=_yesno_]').dataset.v")
        browser.close()
    assert chosen == "No"  # 'require sponsorship' canned answer
    assert any("sponsorship" in f.lower() and "No" in f for f in res.filled)


def test_greenhouse_style_attach_label_uses_id_and_helper_inputs_ignored(profile, llm_calls):
    res, *_ = run(profile)
    # the helper input is invisible (opacity 0) and required: it must not be reported as needing the user
    assert not any(n.lower().startswith("helper") for n in res.needs_input)


def test_salary_only_when_required(profile, llm_calls):
    _, v, *_ = run(profile, "Gurugram, India")
    assert v["sal"] == ""          # optional -> blank
    assert v["sal2"] == "650000"   # required expected pay -> floor


def test_current_ctc_never_filled_with_floor(profile, llm_calls):
    res, v, *_ = run(profile)
    assert v["cc"] == ""
    assert any("current salary" in n for n in res.needs_input)


def test_total_experience_filled_but_tech_specific_goes_to_llm(profile, llm_calls):
    profile.years_experience = 1.3
    _, v, *_ = run(profile)
    assert v["ye"] == "1.3"
    assert v["jv"] == ""  # "years with Java" is NOT the total; left to the LLM/human
    assert any("java" in q.lower() for q in llm_calls)


def test_salary_bengaluru_floor(profile, llm_calls):
    _, v, *_ = run(profile, "Bengaluru, Karnataka, India")
    assert v["sal2"] == "800000"


def test_reports_what_needs_user(profile, llm_calls):
    res, *_ = run(profile)
    joined = " | ".join(res.needs_input)
    assert "LinkedIn" in joined          # required + blank -> flagged
    assert "Pronouns" in joined          # unset self-ID -> flagged
    assert "file upload - left for you" in joined  # required cover-letter file -> flagged, not generated
