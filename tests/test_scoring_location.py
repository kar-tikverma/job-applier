import pytest

from jobapplier import cli, db, llm
from jobapplier.config import Config, Filters, Profile
from typer.testing import CliRunner


@pytest.mark.parametrize("india_only", [True, False])
def test_score_uses_configured_location_filter(monkeypatch, tmp_path, india_only):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "jobs.db")
    monkeypatch.setattr(cli, "load_config", lambda: Config(filters=Filters(india_only=india_only)))
    monkeypatch.setattr(cli, "load_profile", lambda: Profile(first_name="A", last_name="B", email="a@b.c"))
    prompts = []

    def fake_chat(system, user):
        prompts.append(user)
        return {"score": 95, "reason": "Backend fit"}

    monkeypatch.setattr(llm, "_chat_json", fake_chat)
    db.insert_new([
        db.Job(id="1", ats="greenhouse", company="acme", title="Backend Engineer",
               location="Pune, India", url="https://example.org/1", description="Backend role"),
        db.Job(id="2", ats="greenhouse", company="acme", title="Backend Engineer",
               location="London, UK", url="https://example.org/2", description="Backend role"),
    ])

    result = CliRunner().invoke(cli.app, ["score"])

    assert result.exit_code == 0, result.output
    queued_locations = {row["location"] for row in db.fetch("queued")}
    if india_only:
        assert queued_locations == {"Pune, India"}
        assert len(prompts) == 1
        assert "Location: India only" in prompts[0]
    else:
        assert queued_locations == {"Pune, India", "London, UK"}
        assert len(prompts) == 2
        assert all("Location: India only" not in prompt for prompt in prompts)
