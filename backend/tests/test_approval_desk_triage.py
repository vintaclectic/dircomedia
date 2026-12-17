"""Vinta 2026-12-15: holds reach the desk labelled, internal notes and rewordings do not,
the owner can clear a list at once, and none of it can send a post."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.v1 import broadcast as api
from app.database import Base, get_db
from app.models.broadcast import Broadcast, BroadcastStatus
from app.services.draft_triage import clean_copy, internal_reason, same_post
from app.api.v1.broadcast import append_project_url

POST = "DirHaven's front door now answers 'what can I watch right now?' — a signed-out phone visitor taps once and a real film plays, no signup, no search."
REWORDED = "DirHaven's front door now answers 'what can I watch right now?' — a signed-out phone visitor taps once and a real film plays. No signup, no search."


@pytest.fixture
def desk(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/t.db", poolclass=NullPool)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async def setup():
        async with engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
    asyncio.run(setup())

    async def db():
        async with Session() as s:
            yield s
    sent = []
    monkeypatch.setattr(api.broadcast_fanout_task, "delay", lambda i: sent.append(i))
    app = FastAPI()
    app.include_router(api.router, prefix="/b")
    app.dependency_overrides[get_db] = db
    client = TestClient(app)
    client.sent, client.Session = sent, Session
    return client


def submit(desk, body, source="worklog-tap", key=None, **extra):
    return desk.post("/b/", json={"project": "dirhaven_app", "body": body, "source": source, "idempotency_key": key, **extra})


def test_real_post_is_queued_and_never_auto_sent(desk):
    r = submit(desk, POST, mode="auto")
    assert r.status_code == 200 and r.json()["status"] == "pending_approval"
    assert desk.sent == []


def test_approval_copy_includes_canonical_project_url(desk):
    r = submit(desk, "A new DirHaven feature is live.", source="dashboard")
    assert r.status_code == 200
    assert r.json()["body"].endswith("https://dirhaven.com")


def test_project_url_is_not_duplicated_and_title_only_posts_get_one(desk):
    with_url = submit(desk, "Already linked https://dirhaven.com", source="dashboard")
    assert with_url.json()["body"].count("https://dirhaven.com") == 1
    title_only = desk.post("/b/", json={"project": "dirhaven_app", "title": "Launch", "source": "dashboard"})
    assert title_only.status_code == 200
    assert title_only.json()["body"] == "https://dirhaven.com"


def test_internal_note_and_rewording_are_refused_with_a_reason(desk):
    submit(desk, POST)
    r = submit(desk, "FTS rebuild merge landed on origin/main")
    assert r.status_code == 409 and "internal note" in r.json()["detail"]
    r = submit(desk, REWORDED)
    assert r.status_code == 409 and "says the same" in r.json()["detail"]


def test_hold_is_labelled_then_released_into_the_same_draft(desk):
    held = submit(desk, POST, source="worklog-hold", key="tap:1").json()
    assert held["source"] == "worklog-hold"
    freed = submit(desk, REWORDED, key="tap:2").json()
    assert (freed["id"] == held["id"] and freed["source"] == "worklog-tap"
            and freed["body"] == append_project_url("dirhaven_app", REWORDED))
    assert len(desk.get("/b/pending").json()) == 1


def test_owner_written_drafts_are_not_triaged(desk):
    assert submit(desk, "We merged on main today, come and see the VPS.", source="dashboard").status_code == 200


def test_batch_veto_clears_waiting_rows_but_not_posted_ones(desk):
    ids = [submit(desk, b, source="dashboard").json()["id"] for b in ("first thing", "second thing", "third thing")]

    async def age():
        async with desk.Session() as s:
            rows = (await s.execute(select(Broadcast).order_by(Broadcast.body))).scalars().all()
            rows[0].status = BroadcastStatus.posted
            await s.execute(update(Broadcast).where(Broadcast.id == rows[1].id).values(
                status=BroadcastStatus.approved, updated_at=datetime.now(timezone.utc) - timedelta(days=30)))
            await s.commit()
    asyncio.run(age())
    assert [r["body"] for r in desk.get("/b/unsent").json()] == [append_project_url("dirhaven_app", "second thing")]
    assert desk.post("/b/veto-batch", json={"ids": ids}).json() == {"vetoed": 2, "skipped": 1}
    assert desk.get("/b/unsent").json() == [] and desk.get("/b/pending").json() == []
    assert desk.sent == []


def test_bookkeeping_is_cut_off_the_copy():
    assert clean_copy("Torrents play in DirRM now. || Releasing the earlier (hold): LIVE PROOF commit=0e03966") == "Torrents play in DirRM now."
    assert clean_copy("Profiles are yours now. DECISION: ship it. ALT: wait.") == "Profiles are yours now."


@pytest.mark.parametrize("text", [
    "DirHaven feeds now show the newest finds first. Fresh images and videos start appearing within about a minute of being indexed.",
    "DirHaven now exports any open directory as a ready-to-run wget script, aria2 input, Metalink, or M3U — one click, feed it to your own downloader.",
    "DirHaven's DEMU emulator is back: NES, SNES, Game Boy and Atari 2600 games boot straight from the discovery feed.",
    "DirHaven's crawler now reads robots.txt, caps per-host bandwidth, identifies itself honestly, and lets any directory owner opt out in one form.",
])
def test_real_posts_are_not_mistaken_for_notes(text):
    assert internal_reason(text) is None


def test_two_features_are_not_the_same_post():
    assert not same_post("DirHaven search now recovers from your typos and still finds the exact episode.",
                         "DirHaven now has hoarder watchlists — save any search and get pinged when a match drops.")
