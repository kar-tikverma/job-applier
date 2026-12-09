# job-applier

Semi-autonomous job application agent. It finds jobs on public ATS boards
(Greenhouse, Lever, Ashby), scores them against your profile with an LLM,
auto-fills the factual parts of the application form in a visible browser,
and **you review and press Submit**. The agent never submits anything.

## One-time setup (new machine)

Requires Python 3.10+.

```powershell
cd <project folder>
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium

copy .env.example .env          # then put your OPENAI_API_KEY in .env
```

You also need these files (they are not in git; copy them from the first laptop if missing):
`profile.yaml`, `config.yaml`, `data\resume.pdf` and optionally `data\jobs.db` (history).

Check everything works (no API key or network needed):

```powershell
pip install -r requirements-dev.txt
python -m pytest tests -q
```

## Daily workflow

```powershell
python -m jobapplier discover          # pull jobs matching your filters (India only)
python -m jobapplier score             # LLM fit score; queues the best (daily_cap per run)
python -m jobapplier queue             # see what's queued
python -m jobapplier apply --limit 5   # opens browser, fills form, YOU review + click Submit
python -m jobapplier status            # counts per status
```

During `apply`, for each job the terminal tells you what was filled and what needs you.
Fix the form in the browser, click **Submit** yourself, then answer the prompt:
`y` = I submitted (recorded as applied), `n` = skip this job for good, `s` = leave it queued for later.

## What it will and will not do

- Uses only facts from `profile.yaml`; never invents experience.
- Never writes cover letters, essays, "why us" or "additional information" answers, and never
  uploads a cover letter. Every multi-line box and open-ended question is left for you
  (flagged if required). It only fills factual fields and picks among given options.
- Self-ID answers (gender, race, veteran, disability, Hispanic/Latino) come only from
  `profile.yaml -> demographics`. Blank ones are left for you. Never answered by the LLM.
- India-only: the job location must name India or an Indian city; plain "Remote" is excluded.
- Salary: left blank unless the field is mandatory; then 650000 (800000 for Bengaluru).
  "Current CTC / current salary" is never filled.
- LinkedIn / GitHub / website: left blank.
- Address line 1/2, city, state, PIN are filled into their own fields, never mixed.
- Protected companies (Google, Amazon/AWS, Microsoft/LinkedIn, Meta, Apple, Netflix,
  BlackRock + anything in `safety.protected_companies`) are hard-blocked from any auto-submit
  (`jobapplier/guard.py`) and flagged in red.
- The same ATS job id is never queued twice. Different ids with the same title are both kept.
- Consent checkboxes and questions it cannot answer from your profile are left for you.
- Skips LinkedIn/Indeed/Workday automation on purpose (bans, CAPTCHAs, ToS).

## Choosing roles and companies

Edit `config.yaml`:

- `companies`: board slugs per ATS (jobs.lever.co/**slug**, boards.greenhouse.io/**slug**,
  jobs.ashbyhq.com/**slug**). Find more with `python scripts/probe_companies.py`
  (edit its `CANDIDATES` list first).
- `filters.title_include / title_exclude`: cheap title filter run at discovery.
- `role_preferences`: what the LLM scores highly (SDE/backend/Core Java/automation/DevOps),
  roles to avoid (frontend, full-stack, mobile) and technologies to avoid (Spring Boot).
  `learning_targets` (cloud, Docker, Kubernetes) find growth roles but are never claimed as skills.
- `scoring.min_score` / `daily_cap`: good matches over the cap are held for the next run.

When you learn cloud/Docker/Kubernetes, add them to `skills:` in `profile.yaml` so the agent may
claim them.

## Troubleshooting

- `OPENAI_API_KEY is not set`: create `.env` from `.env.example`.
- Model errors: change `OPENAI_MODEL` in `.env` to a model your key can use.
- SSL certificate errors on a corporate network: handled via the Windows certificate store
  (`truststore`); nothing to do on a normal home network.
- A form field filled wrongly: fix it in the browser before submitting, and tell the developer
  which site/label so the filler can be improved.
- Some sites (e.g. OpenAI on Ashby) limit applications per 180 days: the agent does not track this.
