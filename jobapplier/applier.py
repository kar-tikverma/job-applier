"""Playwright form filler for Greenhouse / Lever / Ashby application pages.

It fills the form in a visible browser and then STOPS. You review and press
Submit yourself. Self-ID/EEO questions are answered only from the values you set
in profile.demographics (never by the LLM); unset ones are left for you.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from playwright.sync_api import Page, sync_playwright

from . import demographics, llm
from .config import Profile

logger = logging.getLogger(__name__)

SENSITIVE = re.compile(
    r"gender|race|ethnic|veteran|disabilit|pronoun|hispanic|latino|sexual|orientation|transgender|"
    r"religio|date of birth|\bage\b|self[- ]identif|military",
    re.I,
)

OPEN_ENDED = re.compile(
    r"cover letter|additional information|anything else|\bwhy\b|describe|tell us|tell me|explain|elaborate|"
    r"what (interests|excites|motivates|draws)|how (would|do) you|share (a|an|your|any) |motivation|passion|"
    r"proud|challeng|strengths?|weakness|\bgoals?\b|about yourself",
    re.I,
)


def is_open_ended(label: str, tag: str) -> bool:
    """Essay-style question (or any multi-line box): the user wants these written by themselves."""
    return tag == "textarea" or len(label) > 160 or bool(OPEN_ENDED.search(label))


# label regex -> profile attribute (checked in order)
STANDARD = [
    (re.compile(r"first\s*name|given name", re.I), lambda p: p.first_name),
    (re.compile(r"last\s*name|family name|surname", re.I), lambda p: p.last_name),
    (re.compile(r"^\s*(full\s*|legal\s*|preferred\s*)?name[^a-z]*$|^\s*your (full )?name[^a-z]*$", re.I),
     lambda p: p.full_name),
    (re.compile(r"notice\s*period|how soon can you (join|start)|available to (join|start)", re.I),
     lambda p: p.notice_period),
    (re.compile(r"^\s*(what is |what's )?(your )?(total|overall)\b[^?]*\bexperience", re.I),
     lambda p: str(p.years_experience) if p.years_experience else ""),
    (re.compile(r"e-?mail", re.I), lambda p: p.email),
    (re.compile(r"phone|mobile", re.I), lambda p: p.phone),
    (re.compile(r"address\s*(line\s*1|1)\b|street address|address line one", re.I), lambda p: p.address_line1),
    (re.compile(r"address\s*(line\s*2|2)\b|address line two|\b(apartment|suite|unit)\b[^a-z]*(number|no)?[^a-z]*$",
                re.I), lambda p: p.address_line2),
    (re.compile(r"\b(postal|zip)\b|pin\s*code|pincode", re.I), lambda p: p.postal_code),
    # City/state only when the label IS that field, not a sentence containing the word.
    (re.compile(r"^\s*(current\s+|your\s+)?(city|town)(\s*/\s*(town|city))?[^a-z]*$", re.I), lambda p: p.city),
    (re.compile(r"^\s*(current\s+|your\s+)?(state|province)(\s*(/|or)\s*(province|state))?[^a-z]*$", re.I),
     lambda p: p.state),
    (re.compile(r"linkedin", re.I), lambda p: p.linkedin),
    (re.compile(r"github", re.I), lambda p: p.github),
    (re.compile(r"website|portfolio|personal (site|url)", re.I), lambda p: p.website),
    (re.compile(r"current (company|employer)", re.I), lambda p: p.current_company),
    (re.compile(r"location|where are you (based|located)", re.I), lambda p: p.location),
]

COLLECT_JS = r"""
() => {
  const vis = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const txt = el => (el && el.innerText || '').replace(/\s+/g,' ').trim();
  const labelFor = el => {
    let t = '';
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) t = txt(l); }
    if (!t && el.getAttribute('aria-labelledby')) {
      t = el.getAttribute('aria-labelledby').split(' ').map(i => txt(document.getElementById(i))).join(' ').trim();
    }
    if (!t) t = el.getAttribute('aria-label') || '';
    if (!t) { const l = el.closest('label'); if (l) t = txt(l); }
    if (!t) {  // walk up looking for a label/legend in a small container
      let n = el.parentElement;
      for (let i = 0; i < 4 && n && !t; i++, n = n.parentElement) {
        const l = n.querySelector('label, legend, [class*="label"]');
        if (l && !l.contains(el)) t = txt(l);
      }
    }
    return (t || el.placeholder || el.name || '').slice(0, 400);
  };
  const out = []; let i = 0;
  // Some boards (Ashby) have no <form> tag: fall back to the whole page. Otherwise use the biggest form.
  const forms = [...document.querySelectorAll('form')]
    .sort((a, b) => b.querySelectorAll('input, textarea, select').length - a.querySelectorAll('input, textarea, select').length);
  const form = document.querySelector('form#application-form') ||
    (forms.length && forms[0].querySelectorAll('input, textarea, select').length >= 3 ? forms[0] : document.body);
  // Question text for a radio/checkbox group: nearest ancestor that holds ONLY this group and has a question label.
  const questionFor = el => {
    let n = el.parentElement;
    for (let k = 0; k < 8 && n; k++, n = n.parentElement) {
      const others = [...n.querySelectorAll('input, select, textarea')].some(x => x.name !== el.name);
      if (others) break;
      const q = n.querySelector('legend, [class*="application-label"], [class*="question-title"], [class*="heading"]');
      if (q && !q.contains(el)) return txt(q);
    }
    return '';
  };
  form.querySelectorAll('input, textarea, select').forEach(el => {
    const type = (el.type || el.tagName).toLowerCase();
    if (['hidden','submit','button','image','reset'].includes(type)) return;
    if (type !== 'file' && !vis(el)) return;
    // react-select style helper inputs: invisible duplicates of a real field
    if (type !== 'file' && type !== 'radio' && type !== 'checkbox' && getComputedStyle(el).opacity === '0') return;
    if (el.closest('[class*="_yesno_"]')) return;  // handled as yes/no buttons below
    const id = 'ja' + (i++); el.setAttribute('data-ja', id);
    const d = { id, tag: el.tagName.toLowerCase(), type, name: el.name || '', label: labelFor(el),
                hint: ((el.id || '') + ' ' + (el.name || '')).trim(),
                required: el.required || el.getAttribute('aria-required') === 'true',  // + '*' in label, below
                combobox: el.getAttribute('role') === 'combobox', options: [] };
    if (/[*\u2731]/.test(d.label)) d.required = true;
    if (el.tagName === 'SELECT') d.options = [...el.options].map(o => o.text.trim()).filter(Boolean);
    if (type === 'radio' || type === 'checkbox') {
      const l = el.closest('label') || (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`));
      d.optionLabel = txt(l) || el.value;
      const g = el.closest('fieldset, [role="group"], [role="radiogroup"]');
      if (g) { const q = g.querySelector('legend, label, [class*="label"]'); d.label = txt(q) || d.label; }
      else { const q = questionFor(el); if (q) d.label = q; }
      if (/[*\u2731]/.test(d.label)) d.required = true;
    }
    out.push(d);
  });
  // Ashby-style Yes/No button pairs
  form.querySelectorAll('[class*="_yesno_"]').forEach(box => {
    const entry = box.closest('[class*="field-entry"], [class*="fieldEntry"]') || box.parentElement;
    const lab = entry && entry.querySelector('label');
    if (!lab) return;
    const id = 'ja' + (i++); box.setAttribute('data-ja', id);
    out.push({ id, tag: 'yesno', type: 'yesno', name: id, label: txt(lab), hint: '',
               required: /required/i.test(lab.className) || /[*\u2731]/.test(txt(lab)),
               combobox: false, options: [...box.querySelectorAll('button')].map(b => txt(b)) });
  });
  return out;
}
"""


@dataclass
class Result:
    filled: list[str] = field(default_factory=list)
    needs_input: list[str] = field(default_factory=list)


def _apply_url(ats: str, url: str) -> str:
    url = url.split("#")[0]
    if ats == "lever" and not url.rstrip("/").endswith("/apply"):
        return url.rstrip("/") + "/apply"
    if ats == "ashby" and not url.rstrip("/").endswith("/application"):
        return url.rstrip("/") + "/application"
    return url


def _greenhouse_form_url(job: dict) -> str | None:
    """Greenhouse absolute_url often points at the company's own site with an iframe.
    Open the hosted form directly instead. Job id format: 'greenhouse:<slug>:<id>'."""
    parts = (job.get("id") or "").split(":")
    if len(parts) == 3 and parts[0] == "greenhouse":
        return f"https://job-boards.greenhouse.io/embed/job_app?for={parts[1]}&token={parts[2]}"
    return None


def _standard_value(p: Profile, label: str) -> str | None:
    """None = not a standard field. "" = standard field the profile leaves blank (never ask the LLM)."""
    for rx, getter in STANDARD:
        if rx.search(label):
            return getter(p) or ""
    return None


def _salary_floor(p: Profile, job_location: str) -> str:
    if re.search(r"bengaluru|bangalore", job_location or "", re.I):
        return str(p.bengaluru_salary_floor_inr)
    return str(p.salary_floor_inr)


def _set_combobox(page: Page, sel: str, value: str) -> None:
    loc = page.locator(sel)
    loc.click()
    loc.fill(value)
    page.wait_for_timeout(400)
    page.keyboard.press("Enter")


def _fill_field(page: Page, f: dict, value: str) -> bool:
    sel = f'[data-ja="{f["id"]}"]'
    try:
        if f["tag"] == "select":
            page.locator(sel).select_option(label=value)
        elif f["combobox"]:
            _set_combobox(page, sel, value)
        else:
            page.locator(sel).fill(value)
        return True
    except Exception:
        return False


def fill_application(page: Page, ats: str, job: dict, p: Profile) -> Result:
    res = Result()
    target = _greenhouse_form_url(job) if ats == "greenhouse" else None
    page.goto(target or _apply_url(ats, job["url"]), wait_until="domcontentloaded")
    try:
        page.wait_for_selector("input:not([type=hidden]), textarea", timeout=20000)
    except Exception:
        res.needs_input.append("Could not find an application form - open it manually.")
        return res
    page.wait_for_timeout(1000)

    fields: list[dict] = page.evaluate(COLLECT_JS)
    radios: dict[str, list[dict]] = {}

    for f in fields:
        label = f["label"]
        short = label[:80]
        sel = f'[data-ja="{f["id"]}"]'

        if f["type"] == "yesno":
            # Yes/No button pair (Ashby). Self-ID only from profile; everything else via canned answers/LLM.
            if SENSITIVE.search(label):
                ans = demographics.answer(p, label, f["options"])
            else:
                ans = llm.answer_question(p, label, job["title"], job["company"], job["description"] or "",
                                          f["options"])
            if ans:
                try:
                    page.locator(f'[data-ja="{f["id"]}"] button').filter(
                        has_text=re.compile(rf"^\s*{re.escape(ans)}\s*$", re.I)).first.click()
                    res.filled.append(f"{short} -> {ans}")
                    continue
                except Exception:
                    pass
            res.needs_input.append(f"{short} (choose Yes/No)")
            continue

        ident = f"{label} {f.get('hint', '')}"  # id/name help when the visible label is just 'Attach'
        if f["type"] == "file":
            if re.search(r"resume|\bcv\b|curriculum", ident, re.I) and p.resume_abspath.exists():
                try:
                    page.locator(sel).set_input_files(str(p.resume_abspath))
                    res.filled.append(f"{short} (resume uploaded)")
                except Exception:
                    res.needs_input.append(f"{short} (resume upload failed)")
            elif f["required"]:
                # Cover letters and any other documents are never generated: left for the human.
                res.needs_input.append(f"{short} (file upload - left for you)")
            continue

        if f["type"] in ("radio", "checkbox"):
            radios.setdefault(f["name"] or f["id"], []).append(f)  # sensitive groups handled below
            continue

        if SENSITIVE.search(label):
            # Self-ID: answered only from profile.demographics, never by the LLM.
            val = demographics.answer(p, label, f["options"] or None)
            if val is not None and _fill_field(page, f, val):
                res.filled.append(f"{short} -> {val[:40]} [self-ID, verify]")
            else:
                res.needs_input.append(f"{short} (self-ID not set - left for you)")
            continue

        value = _standard_value(p, label)
        if value == "":
            if f["required"]:
                res.needs_input.append(f"{short} (not in your profile - left blank)")
            continue
        if value is None and re.search(r"current\s+(ctc|salary|compensation|package|pay|annual)|"
                                       r"(ctc|salary|compensation|package).{0,20}\bcurrent", label, re.I):
            # Your CURRENT pay is never the minimum ask, and must not be invented: left for you.
            res.needs_input.append(f"{short} (current salary - left for you)")
            continue
        if value is None and f["required"] and re.search(r"salary|compensation|ctc|pay range", label, re.I):
            # Salary is provided only when the form requires it. Optional salary
            # fields are left blank so the candidate can decide case by case.
            value = p.salary_expectation or _salary_floor(p, job.get("location", ""))
        elif value is None and re.search(r"salary|compensation|ctc|pay range", label, re.I):
            continue  # never let the LLM answer an optional salary question
        if value is None and not f["options"] and is_open_ended(label, f["tag"]):
            # Essays / cover letters / "why us" / "additional information": never AI-written, left for you.
            if f["required"]:
                res.needs_input.append(f"{short} (open-ended - left for you)")
            continue
        if value is None:
            value = llm.answer_question(
                p, label, job["title"], job["company"], job["description"] or "", f["options"] or None
            )
        if value is None:
            if f["required"]:
                res.needs_input.append(short)
            continue
        if _fill_field(page, f, value):
            res.filled.append(f"{short} -> {value[:40]}")
        elif f["required"]:
            res.needs_input.append(short)

    # radio / checkbox groups: ask the LLM to pick one option
    for group in radios.values():
        question = group[0]["label"]
        opts = [g.get("optionLabel", "") for g in group]
        if len(group) == 1 and group[0]["type"] == "checkbox":
            continue  # lone checkboxes (consents etc.) are left for you
        if SENSITIVE.search(question):
            ans = demographics.answer(p, question, opts)  # never the LLM for self-ID
        else:
            ans = llm.answer_question(p, question, job["title"], job["company"], job["description"] or "", opts)
        match = next((g for g in group if ans and g.get("optionLabel", "").lower() == ans.lower()), None)
        if match:
            try:
                page.locator(f'[data-ja="{match["id"]}"]').check()
                res.filled.append(f"{question[:80]} -> {ans}")
                continue
            except Exception:
                pass
        res.needs_input.append(f"{question[:80]} (choose option)")

    return res


def run_session(jobs: list[dict], p: Profile, confirm) -> None:
    """Open each job in a visible browser, fill it, then let `confirm(job, result)` handle review."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        ctx = browser.new_context()
        try:
            for job in jobs:
                page = ctx.new_page()
                try:
                    try:
                        result = fill_application(page, job["ats"], job, p)
                    except Exception as exc:
                        logger.warning(
                            "Could not prepare %s - %s (%s). Left queued for retry.",
                            job["company"], job["title"], exc,
                        )
                        continue
                    confirm(job, result)
                finally:
                    page.close()
        finally:
            browser.close()
