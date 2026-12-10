"""Pipeline test: discover -> score -> queue -> apply, with the network/LLM/browser stubbed."""
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from jobapplier import applier, cli, db, llm, sources
from jobapplier.config import Config, Filters, Profile, Scoring

runner = CliRunner()


def mk(id_, company, title, loc="Pune, India"):
    return db.Job(id=id_, ats="greenhouse", company=company, title=title, location=loc,
                  url=f"https://x/{id_}", description="Java backend role")


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "jobs.db")
    cfg = Config(filters=Filters(india_only=True), scoring=Scoring(min_score=70, daily_cap=2))
    monkeypatch.setattr(cli, "load_config", lambda: cfg)
    monkeypatch.setattr(cli, "load_profile", lambda: Profile(first_name="A", last_name="B", email="a@b.c"))
    scores = {"good1": 90, "good2": 85, "good3": 80, "weak": 40}
    monkeypatch.setattr(llm, "score_job", lambda p, title, c, loc, d, prefs=None, *, india_only=True: (scores[title], "r"))
    assert not hasattr(llm, "cover_letter")  # cover letters are never generated


def test_full_flow(monkeypatch):
    jobs = [mk("1", "acme", "good1"), mk("2", "acme", "good2"), mk("3", "acme", "good3"),
            mk("4", "acme", "weak"), mk("5", "acme", "good1", loc="San Francisco, CA")]
    monkeypatch.setattr(sources, "discover", lambda cfg: (jobs, []))
    assert runner.invoke(cli.app, ["discover"]).exit_code == 0
    assert len(db.fetch("new")) == 5

    # re-discovery doesn't duplicate
    runner.invoke(cli.app, ["discover"])
    assert len(db.fetch("new")) == 5

    r = runner.invoke(cli.app, ["score"])
    assert r.exit_code == 0, r.output
    queued = {row["title"] for row in db.fetch("queued")}
    assert queued == {"good1", "good2"}              # daily_cap=2, best first
    statuses = {row["id"]: row["status"] for row in db.fetch("skipped")}
    assert statuses["5"] == "skipped"                # non-India never scored/queued
    assert statuses["4"] == "skipped"                # weak score
    assert "3" not in statuses                       # good fit but over the cap: NOT skipped...
    assert [x["title"] for x in db.fetch("new")] == ["good3"]  # ...held for the next run

    # next run: the held job is queued without being re-scored (no extra API cost)
    monkeypatch.setattr(llm, "score_job", lambda *a, **k: pytest.fail("must not re-score"))
    runner.invoke(cli.app, ["score"])
    assert "good3" in {row["title"] for row in db.fetch("queued")}


def test_apply_records_only_what_user_confirms(monkeypatch):
    monkeypatch.setattr(sources, "discover", lambda cfg: ([mk("1", "acme", "good1"), mk("2", "beta", "good2"),
                                                           mk("3", "gamma", "good3")], []))
    runner.invoke(cli.app, ["discover"])
    monkeypatch.setattr(cli, "load_config", lambda: Config(scoring=Scoring(min_score=70, daily_cap=10)))
    runner.invoke(cli.app, ["score"])
    assert len(db.fetch("queued")) == 3

    def fake_session(jobs, p, confirm):
        for j in jobs:
            confirm(j, applier.Result(filled=["x"], needs_input=["y"]))

    monkeypatch.setattr(applier, "run_session", fake_session)
    # answers in score order: good1 -> yes, good2 -> no(skip), good3 -> stop later
    r = runner.invoke(cli.app, ["apply", "--limit", "3"], input="y\nn\ns\n")
    assert r.exit_code == 0, r.output
    assert [x["title"] for x in db.fetch("applied")] == ["good1"]
    assert [x["title"] for x in db.fetch("skipped")] == ["good2"]
    assert [x["title"] for x in db.fetch("queued")] == ["good3"]   # left for later


def test_applied_jobs_never_reopened(monkeypatch):
    monkeypatch.setattr(sources, "discover", lambda cfg: ([mk("1", "acme", "good1")], []))
    runner.invoke(cli.app, ["discover"])
    runner.invoke(cli.app, ["score"])
    seen = []
    monkeypatch.setattr(applier, "run_session", lambda jobs, p, confirm: [seen.append(j["id"]) or confirm(j, applier.Result()) for j in jobs])
    runner.invoke(cli.app, ["apply"], input="y\n")
    runner.invoke(cli.app, ["discover"])          # same job rediscovered
    runner.invoke(cli.app, ["score"])
    runner.invoke(cli.app, ["apply"], input="y\n")
    assert seen == ["greenhouse:x:1"] or len(seen) == 1


def test_protected_company_banner(monkeypatch):
    monkeypatch.setattr(sources, "discover", lambda cfg: ([mk("1", "google", "good1")], []))
    runner.invoke(cli.app, ["discover"])
    runner.invoke(cli.app, ["score"])
    monkeypatch.setattr(applier, "run_session", lambda jobs, p, confirm: [confirm(j, applier.Result()) for j in jobs])
    r = runner.invoke(cli.app, ["apply"], input="s\n")
    assert "PROTECTED COMPANY" in r.output
    q = runner.invoke(cli.app, ["queue"])
    assert "MANUAL" in q.output


def test_scoring_api_error_keeps_job_for_retry(monkeypatch):
    monkeypatch.setattr(sources, "discover", lambda cfg: ([mk("1", "acme", "good1"), mk("2", "acme", "good2")], []))
    runner.invoke(cli.app, ["discover"])

    def flaky(p, title, c, loc, d, prefs=None, *, india_only=True):
        if title == "good1":
            raise RuntimeError("rate limited")
        return 90, "ok"

    monkeypatch.setattr(llm, "score_job", flaky)
    r = runner.invoke(cli.app, ["score"])
    assert r.exit_code == 0
    assert [x["title"] for x in db.fetch("queued")] == ["good2"]
    assert [x["title"] for x in db.fetch("new")] == ["good1"]   # retried next run


def test_apply_continues_after_failed_form(monkeypatch, caplog):
    jobs = [mk("1", "acme", "good1"), mk("2", "beta", "good2")]
    db.insert_new(jobs)
    assert runner.invoke(cli.app, ["score"]).exit_code == 0

    playwright = MagicMock()
    browser = playwright.__enter__.return_value.chromium.launch.return_value
    first_page, second_page = MagicMock(), MagicMock()
    browser.new_context.return_value.new_page.side_effect = [first_page, second_page]
    monkeypatch.setattr(applier, "sync_playwright", lambda: playwright)
    fill = MagicMock(side_effect=[RuntimeError("navigation failed"), applier.Result()])
    monkeypatch.setattr(applier, "fill_application", fill)

    result = runner.invoke(cli.app, ["apply"], input="y\n")

    assert result.exit_code == 0, result.output
    assert "Could not prepare acme - good1 (navigation failed)" in caplog.text
    assert [row["title"] for row in db.fetch("queued")] == ["good1"]
    assert [row["title"] for row in db.fetch("applied")] == ["good2"]
    first_page.close.assert_called_once()
    second_page.close.assert_called_once()
    browser.close.assert_called_once()
