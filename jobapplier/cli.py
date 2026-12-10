from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from . import db, guard, sources
from .config import load_config, load_profile

app = typer.Typer(help="Semi-autonomous job application agent (human approves every submit).")
console = Console()


@app.command()
def discover() -> None:
    """Fetch jobs from configured company boards and store new ones."""
    cfg = load_config()
    jobs, errors = sources.discover(cfg)
    added = db.insert_new(jobs)
    console.print(f"[green]{len(jobs)} matching jobs found, {added} new.[/green]")
    for e in errors:
        console.print(f"[yellow]warn:[/yellow] {e}")


@app.command()
def score() -> None:
    """Score new jobs against your profile; queue the best, skip the rest."""
    from . import llm

    cfg, profile = load_config(), load_profile()
    new = db.fetch("new")
    console.print(f"Scoring {len(new)} new jobs...")
    scored = []
    for row in new:
        if cfg.filters.india_only and not sources.is_india(row["location"]):
            db.update(row["id"], score=0, reason="not an India location", status="skipped")
            console.print(f"    0  {row['company']} - {row['title']}  [dim]not in India[/dim]")
            continue
        if row["score"] is not None:  # already scored in an interrupted earlier run: don't pay twice
            scored.append((row["score"], row["reason"] or "", row))
            continue
        try:
            s, reason = llm.score_job(
                profile,
                row["title"],
                row["company"],
                row["location"],
                row["description"],
                cfg.role_preferences,
                india_only=cfg.filters.india_only,
            )
        except SystemExit:
            raise
        except Exception as e:  # API hiccup: keep going, the job stays 'new' for the next run
            console.print(f"[yellow]warn:[/yellow] could not score {row['company']} - {row['title']}: {e}")
            continue
        db.update(row["id"], score=s, reason=reason)  # saved immediately so a crash loses nothing
        scored.append((s, reason, row))
        console.print(f"  {s:>3}  {row['company']} - {row['title']}  [dim]{reason}[/dim]")
    scored.sort(key=lambda t: t[0], reverse=True)
    queued = deferred = skipped = 0
    for s, reason, row in scored:
        if s < cfg.scoring.min_score:
            db.update(row["id"], score=s, reason=reason, status="skipped")
            skipped += 1
        elif queued < cfg.scoring.daily_cap:
            db.update(row["id"], score=s, reason=reason, status="queued")
            queued += 1
        else:
            # good fit, but over today's cap: keep it 'new' (score saved) so a later run can queue it
            db.update(row["id"], score=s, reason=reason)
            deferred += 1
    console.print(
        f"[green]{queued} queued[/green], {skipped} skipped, {deferred} good matches held for the next run."
    )


@app.command()
def queue() -> None:
    """Show jobs waiting to be applied to."""
    extra = load_config().safety.protected_companies
    t = Table("score", "company", "title", "location", "url", "protected")
    for r in db.fetch("queued", order="score DESC"):
        flag = "[red]MANUAL ONLY[/red]" if guard.is_protected(r["company"], r["url"], extra) else ""
        t.add_row(str(r["score"]), r["company"], r["title"], r["location"], r["url"], flag)
    console.print(t)


@app.command()
def apply(limit: int = typer.Option(5, help="Max applications this session")) -> None:
    """Open queued jobs in a browser, auto-fill, and let YOU review and submit."""
    from . import applier

    cfg, profile = load_config(), load_profile()
    extra = cfg.safety.protected_companies
    rows = db.fetch("queued", limit=limit, order="score DESC")
    if not rows:
        console.print("Nothing queued. Run discover + score first.")
        return
    jobs = [dict(r) for r in rows]  # no cover letters are generated: you write those yourself

    def confirm(job: dict, result) -> None:
        console.rule(f"{job['company']} - {job['title']} (score {job['score']})")
        protected = guard.is_protected(job["company"], job["url"], extra)
        if protected:
            console.print(
                "[bold red]PROTECTED COMPANY - NEVER AUTO-SUBMITTED.[/bold red] "
                "Verify every field and answer yourself before submitting."
            )
        console.print(f"[green]Filled {len(result.filled)} fields.[/green]")
        if result.needs_input:
            console.print("[yellow]Needs your input:[/yellow]")
            for n in result.needs_input:
                console.print(f"  - {n}")
        console.print("Review the form in the browser, fix anything, and click Submit yourself.")
        ans = typer.prompt("Did you submit? [y]es / [n]o-skip / [s]top later", default="n").lower()
        if ans.startswith("y"):
            db.update(job["id"], status="applied", applied_at=_now())
        elif ans.startswith("n"):
            db.update(job["id"], status="skipped", notes="skipped at review")

    applier.run_session(jobs, profile, confirm)


@app.command()
def status() -> None:
    """Pipeline counts by status."""
    for k, v in db.stats().items():
        console.print(f"{k:>10}: {v}")


def _now() -> str:
    from datetime import datetime

    return datetime.now().isoformat(timespec="seconds")


if __name__ == "__main__":
    app()
