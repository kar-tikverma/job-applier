import pytest

from jobapplier import db


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "jobs.db")


def job(id_="greenhouse:acme:1", title="Backend Engineer", loc="Pune, India"):
    return db.Job(id=id_, ats="greenhouse", company="acme", title=title, location=loc, url="u", description="d")


def test_same_id_not_inserted_twice():
    assert db.insert_new([job()]) == 1
    assert db.insert_new([job()]) == 0


def test_applied_job_stays_applied_when_rediscovered():
    db.insert_new([job()])
    db.update("greenhouse:acme:1", status="applied")
    db.insert_new([job()])
    assert db.fetch("applied")[0]["id"] == "greenhouse:acme:1"
    assert db.fetch("new") == []


def test_same_title_different_id_is_kept_for_other_team_or_requisition():
    db.insert_new([job()])
    assert db.insert_new([job(id_="greenhouse:acme:2", title="  backend engineer ")]) == 1
    assert len(db.fetch("new")) == 2


def test_different_location_is_a_different_job():
    db.insert_new([job()])
    assert db.insert_new([job(id_="greenhouse:acme:3", loc="Bengaluru, India")]) == 1
