"""The daily review, the calendar and the library: what goes out, when, and what never can."""
import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import models  # noqa: F401
from app.api.v1 import broadcast as broadcast_api, daily as daily_api, distribution, library
from app.database import Base, get_db
from app.models.broadcast import Broadcast, BroadcastStatus as S
from app.models.content import Content, ContentStatus, ContentType
from app.models.daily import DailyBrief, Slot
from app.models.project import Project
from app.services import calendar, catalog, daily, llm

LINE = "DirHaven now plays the subtitles it finds beside a film, even when they were saved as a text file."
GOOD = {
    "angle": "Subtitles that were already there now just work.",
    "x": ["The subtitles were sitting right next to the video the whole time. DirHaven now picks them up and plays them.",
          "Join 50,000 happy people who already search open directories with DirHaven every single day."],
    "reddit": {"community": "r/opendirectories", "title": "DirHaven finds subtitles that sit beside a video", "body": "We kept finding a folder with the video and its subtitles side by side. " * 5},
    "reel": {"hook": "Your subtitles were there all along", "seconds": 20, "shots": ["Open a folder", "Press play", "Subtitles appear"], "voiceover": "Press play. That is it.", "caption": "Subtitles, found.", "tiktok": "Start on the missing subtitles."},
}


@pytest.fixture
def world(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/t.db", poolclass=NullPool)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async def setup():
        async with engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
    asyncio.run(setup())

    journal = tmp_path / "brain.db"
    db = sqlite3.connect(journal)
    db.execute("create table work_log (ts integer, project text, result text, summary text, notes text)")
    start, end = daily.window("2026-12-16")
    at = int(start.timestamp()) + 3600
    db.executemany("insert into work_log values (?,?,?,?,?)", [
        (at, "DirHaven APP", "success", "Subtitles land. More detail.", f"UNDO: revert. BROADCAST: {LINE}"),
        (at * 1000, "DirHaven APP", "success", "Same thing again.", f"BROADCAST: {LINE} DECISION: kept it"),
        (at, "DirHaven APP", "success", "Held.", "BROADCAST: (hold) DirHaven does a thing that is not ready to be talked about yet."),
        (at, "Council Task Board", "success", "Fixed a lock.", "BROADCAST: internal verification."),
        (at, "DirMegle", "blocked", "Nope.", "BROADCAST: DirMegle has something that did not actually ship, so it must not appear."),
        (int(end.timestamp()) + 5, "DirMegle", "success", "Tomorrow.", "BROADCAST: DirMegle will have this tomorrow, after the review window closed."),
    ])
    db.commit(); db.close()
    monkeypatch.setattr(daily, "JOURNAL", str(journal))
    monkeypatch.setattr(daily.read_journal, "__defaults__", (str(journal),))
    monkeypatch.setattr(catalog, "VAR", tmp_path / "var")

    async def fresh():
        return None
    monkeypatch.setattr(daily, "refresh_metrics", fresh)
    sent = []

    async def notify(message):
        sent.append(message)
        return {c: {"ok": True} for c in message["channels"]}
    monkeypatch.setattr(daily, "notify", notify)

    async def complete(system, prompt, max_tokens=0, want_json=False):
        if "Project:" in prompt:
            return GOOD, "test:model"
        return {"headline": "Subtitles now find themselves", "recap": "One change. It reached 900 people."}, "test:model"
    monkeypatch.setattr(llm, "complete", complete)
    queued = []
    monkeypatch.setattr(broadcast_api.broadcast_fanout_task, "delay", lambda i: queued.append(i))

    def go(fn):
        async def _():
            async with Session() as s:
                return await fn(s)
        return asyncio.run(_())

    app = FastAPI()
    for r, p in ((daily_api.router, "/daily"), (distribution.router, "/distribution"), (library.router, "/library")):
        app.include_router(r, prefix=p)

    async def _db():
        async with Session() as s:
            yield s
    app.dependency_overrides[get_db] = _db
    return type("W", (), dict(go=staticmethod(go), sent=sent, queued=queued, client=TestClient(app), mp=monkeypatch))


NOW = datetime(2026, 12, 17, 2, 5, tzinfo=timezone.utc)      # 9:05pm in New York on the 16th


def test_due_day_follows_new_york_and_makes_up_a_missed_run():
    assert daily.due_day(NOW) == "2026-12-16"
    assert daily.due_day(NOW - timedelta(minutes=10)) == "2026-12-15"
    assert daily.due_day(NOW + timedelta(hours=12)) == "2026-12-16"


def test_review_is_made_once_and_sent_once_to_both_channels(world):
    first = world.go(lambda s: daily.run(s, now=NOW))
    assert first["delivery"]["telegram"]["ok"] and first["delivery"]["email"]["ok"]
    world.go(lambda s: daily.run(s, now=NOW + timedelta(minutes=10)))
    assert len(world.sent) == 1
    b = world.go(lambda s: s.get(DailyBrief, "2026-12-16")).payload
    by = {g["project"]: g for g in b["shipped"]}
    assert by["dirhaven"]["public"] == [LINE]                 # reworded twin, hold and bookkeeping are gone
    assert by["ctb"]["public"] == [] and by["ctb"]["finished"] == 1
    assert "dirmegle" in by and by["dirmegle"]["finished"] == 0
    assert "900" not in b["recap"]                            # the model made that figure up
    do = b["forecast"]["do"]                                  # only ever a checked idea, never the model's own plan
    assert do[0]["do"] == "Post to r/opendirectories: DirHaven finds subtitles that sit beside a video" and do[1]["project"] != "dirhaven"
    assert "1 piece of work" not in b["recap"] and "of work finished" in b["recap"]
    assert len(world.sent[0]["telegram"]) < 4096 and "<b>" in world.sent[0]["telegram"]


def test_only_the_channel_that_failed_is_tried_again_and_not_forever(world):
    async def half(message):
        world.sent.append(message)
        return {c: {"ok": c == "telegram", "why": "no"} for c in message["channels"]}
    world.mp.setattr(daily, "notify", half)
    for n in range(8):
        world.go(lambda s: daily.run(s, now=NOW + timedelta(minutes=10 * n)))
    assert [m["channels"] for m in world.sent] == [["telegram", "email"]] + [["email"]] * 3


def test_invented_numbers_and_hype_never_become_ideas():
    ideas = daily.check_ideas("dirhaven", GOOD, LINE, [], ["opendirectories"])
    assert [i["kind"] for i in ideas] == ["x", "reddit", "reel"]
    assert "50,000" not in str(ideas) and ideas[0]["text"].endswith("https://dirhaven.com")
    assert daily.check_ideas("dirhaven", {"x": ["DirHaven is a total game-changer for anyone who searches open directories."]}, LINE, [], []) == []
    assert daily.check_ideas("dirhaven", GOOD, LINE, [GOOD["x"][0]], ["opendirectories"])[0]["kind"] == "reddit"


def test_with_no_model_the_review_still_goes_out_and_says_so(world):
    async def none(*a, **k):
        raise llm.NoModelAvailable("all out")
    world.mp.setattr(llm, "complete", none)
    world.go(lambda s: daily.run(s, now=NOW))
    b = world.go(lambda s: s.get(DailyBrief, "2026-12-16")).payload
    assert b["ideas"][0]["text"].startswith(LINE) and b["model"] is None
    assert any("no text model" in n for n in b["notes"]) and len(world.sent) == 1


def test_an_idea_becomes_one_draft_or_one_slot_and_never_a_post(world):
    world.go(lambda s: daily.run(s, now=NOW))
    at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    url = "/daily/2026-12-16/ideas/dirhaven-x1"
    r = world.client.post(url, json={"at": at, "text": "My own words about DirHaven."})
    assert r.status_code == 200 and r.json()["used"]["at"]
    assert world.client.post(url, json={}).status_code == 409
    assert world.client.post("/daily/2026-12-16/ideas/dirhaven-reddit", json={"at": at}).status_code == 422
    assert world.client.post("/daily/2026-12-16/ideas/dirhaven-reddit", json={}).status_code == 200
    rows = world.go(lambda s: _all(s))
    assert sorted(r.status.value for r in rows) == ["pending_approval", "scheduled"] and world.queued == []
    world.go(lambda s: daily.run(s, remake=True, now=NOW))    # rewriting keeps what was already used
    kept = {i["id"]: i for i in world.go(lambda s: s.get(DailyBrief, "2026-12-16")).payload["ideas"]}
    assert kept["dirhaven-x1"]["text"] == "My own words about DirHaven." and len(world.sent) == 1
    cal = world.client.get("/distribution/schedule").json()
    assert len(cal["scheduled"]) == 1


async def _all(s):
    return (await s.execute(select(Broadcast))).scalars().all()


def _due(world, minutes):
    async def add(s):
        row = Broadcast(project_slug="dirhaven_app", body="Hello there", platforms=["twitter"], status=S.scheduled)
        s.add(row); await s.flush()
        s.add(Slot(broadcast_id=row.id, at=datetime.now(timezone.utc) - timedelta(minutes=minutes)))
        await s.commit()
        return row.id
    return world.go(add)


def test_a_due_post_is_sent_exactly_once(world):
    row = _due(world, 1)
    for _ in range(3):
        world.go(lambda s: calendar.run_due(s, broadcast_api._dispatch))
    assert world.queued == [str(row)]
    assert world.client.get("/distribution/schedule").json()["running"] is True


def test_a_post_three_hours_late_waits_for_the_owner(world):
    row = _due(world, 180)
    out = world.go(lambda s: calendar.run_due(s, broadcast_api._dispatch))
    assert out["missed"] == [str(row)] and world.queued == []
    assert "Missed" in world.client.get("/distribution/schedule").json()["missed"][0]["note"]


def test_the_kill_switch_holds_a_due_post(world):
    row = _due(world, 1)
    world.mp.setattr(broadcast_api.settings, "broadcast_kill_switch", True)
    assert world.go(lambda s: calendar.run_due(s, broadcast_api._dispatch))["held"] == [str(row)] and world.queued == []
    world.mp.setattr(broadcast_api.settings, "broadcast_kill_switch", False)
    world.go(lambda s: calendar.run_due(s, broadcast_api._dispatch))
    assert world.queued == [str(row)]


def test_what_cannot_be_scheduled(world):
    async def add(s):
        row = Broadcast(project_slug="x", body="y" * 300, platforms=["twitter"])
        s.add(row); await s.commit()
        return row.id
    row = world.go(add)
    soon = datetime.now(timezone.utc) + timedelta(hours=2)
    put = lambda **k: world.client.put(f"/distribution/schedule/{row}", json={"at": soon.isoformat(), **k}).status_code
    assert put() == 422 and put(platforms=["reddit"]) == 422 and put(platforms=["tiktok"]) == 422 and put(platforms=["myspace"]) == 422
    assert put(platforms=["discord"]) == 200
    assert world.client.delete(f"/distribution/schedule/{row}").status_code == 200
    assert world.go(_all)[0].status == S.pending_approval


def test_library_shows_everything_and_sorts_by_results(world):
    async def add(s):
        for n in range(40):
            s.add(Broadcast(project_slug="dirhaven_app" if n % 2 else "DirMegle", body=f"post {n}", platforms=["twitter"], status=S.posted,
                            results={"twitter": {"data": {"id": str(n)}}}))
        await s.commit()
    world.go(add)
    catalog.VAR.mkdir(exist_ok=True)
    (catalog.VAR / "tweets.json").write_text('{"7": {"impression_count": 90, "clicks": 2}, "8": {"impression_count": 5, "clicks": 9}}')
    r = world.client.get("/library/?sort=views&limit=10").json()
    assert r["total"] == 40 and len(r["items"]) == 10 and r["items"][0]["body"] == "post 7" and r["stats"]["views"] == 95
    assert r["counts"]["channel"] == {"twitter": 40}
    assert world.client.get("/library/?sort=clicks").json()["items"][0]["body"] == "post 8"
    r = world.client.get("/library/?project=dirmegle&q=post").json()
    assert r["total"] == 20 and r["counts"]["project"] == {"dirhaven": 20, "dirmegle": 20}
    assert world.client.get("/library/stats").json()["totals"]["measured"] == 2
    pages = [world.client.get(f"/library/?offset={offset}&limit=10").json()["items"] for offset in range(0, 50, 10)]
    assert len({row["id"] for page in pages for row in page}) == 40
    assert list(map(len, pages)) == [10, 10, 10, 10, 0]


def test_day_times_keep_three_hours_apart_and_clear_of_what_is_planned():
    hours = {str(h): s for h, s in {12: 1, 13: 5, 14: 9, 15: 8, 18: 3, 22: 2}.items()}
    day, now = datetime(2026, 12, 18).date(), datetime(2026, 12, 17, tzinfo=timezone.utc)
    got = [catalog.utc(t["at"]).hour for t in calendar.day_times({"hours": hours}, [datetime(2026, 12, 18, 18, 30, tzinfo=timezone.utc)], day, now)]
    assert got == [14, 22]


def _content(world, status):
    async def add(s):
        p = Project(slug="dirhaven-app", name="DirHaven"); s.add(p); await s.flush()
        c = Content(project_id=p.id, content_type=ContentType.text, title="t", body="already on X", status=status, platforms=["twitter"], platform_post_ids={"twitter": "123"})
        s.add(c); await s.commit(); return str(c.id)
    return world.go(add)


def test_composer_receipts_and_measurements_are_in_library(world):
    cid = _content(world, ContentStatus.posted)
    catalog.VAR.mkdir(exist_ok=True)
    (catalog.VAR / "tweets.json").write_text('{"123":{"impression_count":41,"clicks":3}}')
    page = world.client.get("/library/?channel=twitter&sort=clicks").json()
    assert page["total"] == 1 and page["stats"]["views"] == 41
    item = page["items"][0]
    assert item["id"] == cid and item["metrics"]["clicks"] == 3
    assert item["live"]["twitter"] == "https://x.com/i/status/123"


def test_old_posted_content_is_not_posted_again(world):
    cid = _content(world, ContentStatus.posted)
    r = world.client.post("/distribution/post-now", json={"content_id": cid})
    assert (r.status_code, world.queued) == (409, [])


def test_schedule_racing_approve_does_not_requeue(world):
    async def add(s):
        row = Broadcast(project_slug="x", body="hi there", platforms=["twitter"], status=S.pending_approval)
        s.add(row); await s.commit(); return row.id
    rid = world.go(add)
    async def race(s):
        row = await s.get(Broadcast, rid)                  # scheduler request has read the draft
        async with async_sessionmaker(s.bind, expire_on_commit=False)() as s2:                    # approve click lands, worker posts it
            r2 = await s2.get(Broadcast, rid)
            await broadcast_api._dispatch(r2, s2)
            r2.status = S.posted; await s2.commit()
        try: await calendar.set_slot(s, row, datetime.now(timezone.utc) + timedelta(hours=1))
        except HTTPException: pass
    world.go(race)
    assert world.go(_all)[0].status == S.posted


def test_notification_adapter_reads_separate_channel_receipts(tmp_path, monkeypatch):
    # Exercise the real Node bridge with local stand-ins. Neither sender has a network path.
    (tmp_path / ".env").write_text("OWNER_EMAIL=editor@example.invalid\n")
    (tmp_path / "trading-council-report.js").write_text(
        "exports.sendTelegram = async ({text}) => ({ok: text === 'brief'});"
    )
    (tmp_path / "mailer.js").write_text(
        "exports.sendMail = async ({to}) => ({sent: to === 'editor@example.invalid'});"
    )
    # An older Node runtime uses the brain's dotenv module to load its owner settings.
    dotenv = tmp_path / "node_modules" / "dotenv"
    dotenv.mkdir(parents=True)
    (dotenv / "index.js").write_text(
        "exports.config = ({path}) => { const [k,v] = require('fs').readFileSync(path,'utf8').trim().split('=');"
        "process.env[k] = v; return {}; };"
    )
    monkeypatch.setenv("VINTINUUM_API_DIR", str(tmp_path))
    msg = {"channels": ["telegram", "email"], "telegram": "brief", "subject": "Review", "text": "Today"}
    assert asyncio.run(daily.notify(msg)) == {"telegram": {"ok": True}, "email": {"ok": True}}
    monkeypatch.setattr(daily, "NODE", str(tmp_path / "missing-node"))
    receipt = asyncio.run(daily.notify(msg))
    assert all(receipt[channel]["ok"] is False for channel in msg["channels"])


@pytest.mark.parametrize("edit", ["move", "cancel"])
def test_due_sweep_respects_owner_edits_after_candidate_read(world, edit):
    rid = _due(world, 1)
    async def sweep(s):
        execute = s.execute
        edited = False

        async def edit_after_select(statement, *args, **kwargs):
            nonlocal edited
            result = await execute(statement, *args, **kwargs)
            if not edited and statement.is_select:
                edited = True
                async with async_sessionmaker(s.bind, expire_on_commit=False)() as owner:
                    row = await owner.get(Broadcast, rid)
                    if edit == "move":
                        await calendar.set_slot(owner, row, datetime.now(timezone.utc) + timedelta(hours=1))
                    else:
                        await calendar.clear_slot(owner, row)
            return result

        s.execute = edit_after_select
        return await calendar.run_due(s, broadcast_api._dispatch)

    assert world.go(sweep)["sent"] == []
    assert world.queued == []
    assert world.go(_all)[0].status == (S.scheduled if edit == "move" else S.pending_approval)


def test_broker_outage_keeps_due_slot_until_delivery_can_be_queued(world):
    from kombu.exceptions import OperationalError

    rid = _due(world, 1)
    def unavailable(*args):
        raise OperationalError("offline")

    with world.mp.context() as patch:
        patch.setattr(broadcast_api.broadcast_fanout_task, "delay", unavailable)
        assert world.go(lambda s: calendar.run_due(s, broadcast_api._dispatch))["held"] == [str(rid)]
    assert world.go(_all)[0].status == S.scheduled
    assert world.go(lambda s: calendar.run_due(s, broadcast_api._dispatch))["sent"] == [str(rid)]
    assert world.queued == [str(rid)]


@pytest.mark.parametrize("partial", [False, True])
def test_editorial_fallback_fills_each_missing_format(monkeypatch, partial):
    async def generate(*args, **kwargs):
        if partial:
            return {"x": GOOD["x"][:1]}, "fixture:model"
        raise llm.NoModelAvailable("offline")
    monkeypatch.setattr(llm, "complete", generate)
    for key in daily.FOCUS:
        ideas, _, model = asyncio.run(daily.ideas_for(key, [LINE] if key == "dirhaven" else [], []))
        assert {i["kind"] for i in ideas} == {"x", "reddit", "reel"}
        assert len({i["id"] for i in ideas}) == len(ideas)
        if key == "dirhaven":
            assert next(i for i in ideas if i["kind"] == "reel")["voiceover"] == LINE
            assert (model == "fixture:model") == partial


def test_every_board_fact_gets_its_turn_when_no_model_answers(monkeypatch):
    async def none(*args, **kwargs):
        raise llm.NoModelAvailable("down")
    monkeypatch.setattr(llm, "complete", none)
    facts = daily.load_brand_voice("ctb").facts
    seen = []
    for turn in range(740000, 740000 + (len(facts) + 1) // 2):
        ideas, _, _ = asyncio.run(daily.ideas_for("ctb", [], [], turn))
        assert {i["kind"] for i in ideas} == {"x", "reddit", "reel"}
        seen += [i["text"].rstrip(".") for i in ideas if i["kind"] == "x"]
    assert set(seen) == {f.rstrip(".") for f in facts}


def test_board_price_is_never_separated_from_what_it_covers():
    voice = daily.load_brand_voice("ctb")
    priced = [f for f in voice.facts if "$" in f]
    assert len(priced) == 1 and "web address" in priced[0] and "separately" in priced[0]
    assert "vintaclectic" not in " ".join(voice.facts)
    assert daily.turned([], 5) == []
