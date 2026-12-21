"""The auto-poster publishes with nobody watching, so what it must NOT do is pinned here."""
import asyncio, random, uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import pytest
import autopilot as a

NOW = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
GOOD = "DirHaven feeds now show the newest finds first. Fresh images and videos start appearing within about a minute of being indexed."


def row(body=GOOD, **k):
    d = dict(id=uuid.uuid4(), source="worklog-tap", status="pending_approval", project_slug="dirhaven_app", title=None,
             results={}, created_at=NOW - timedelta(days=2), updated_at=None, platforms=["twitter", "reddit"], mode="approve-first")
    return NS(**(d | {"body": body} | k))


def why(*args, **k):
    return a.eligible(row(*args, **k), NOW, [])[1]


def test_a_shipped_feature_is_allowed_after_a_day():
    assert why() == ""
    assert "day of review" in why(created_at=NOW - timedelta(hours=3))
    assert why(created_at=NOW - timedelta(days=30)) == "too old"


@pytest.mark.parametrize("k", [{"source": "worklog-hold"}, {"source": "dirhaven-organic"}, {"source": "dirhaven-council"},
                               {"status": "vetoed"}, {"status": "approved"}, {"project_slug": "vintinuum"},
                               {"results": {"desk": {"shelf": "rest"}}}, {"results": {"desk": {"shelf": "pick"}}}])
def test_never_held_owner_vetoed_or_unchecked(k):
    assert why(**k)


def test_checked_pick_is_allowed_at_any_age():
    assert why(results={"desk": {"shelf": "pick", "checked": True}}, created_at=NOW - timedelta(days=90)) == ""


@pytest.mark.parametrize("body", [
    "DirHaven free accounts now get the full NSFW section (18+), plus a fresh permanent invite for everyone.",
    "Torrents play again in DirHaven DirRM - finished downloads and MP4s with late indexes now stream in seconds.",
    "DirHaven's AI Media Hunter finds things now: ask for 'breaking bad season 1' in plain English and it pulls the file.",
    "DirHaven's DEMU emulator is back: NES, SNES, Game Boy and Atari 2600 games boot straight from the feed.",
    "Password changes in DirHaven settings work again, for everyone, on every device you own.",
    "DirHaven merge landed on origin/main and the verifier tests passed for the new search page.",
    "DirHaven has a new home for files: https://dirrm.vintinuum.com - drop any file and it plays, nothing uploads.",
    "Every media popup is reborn. Tap any card to play it now, queue it, or start a watch party with friends.",
])
def test_unsafe_or_weak_copy_is_refused(body):
    assert why(body)


def test_never_repeats_itself():
    assert a.eligible(row(), NOW, [GOOD + "\n\nhttps://dirhaven.com/?utm_source=x"])[1] == "already said"


def test_post_is_whole_tracked_and_fits():
    long = "DirHaven search now recovers from your typos. " + "It still finds the exact title when you drop a word or two. " * 6
    text = a.compose(long, "a1b2c3d4", NOW, "dirhaven_app")
    assert len(text) <= 280 and "utm_source=x&utm_campaign=x-1216-a1b2c3" in text
    assert text.split("\n\n")[0].endswith("two.")
    assert a.compose("DirHaven " + "word " * 100, "a", NOW, "dirhaven_app") is None
    assert "Live" not in a.compose(GOOD + " Live now at dirhaven.com.", "a1b2c3", NOW, "dirhaven_app")


def test_time_respects_gap_hours_and_guidance():
    last = NOW - timedelta(hours=2)
    for seed in range(40):
        t = a.choose_time(NOW, last, {"per_day": 1, "hours": {}}, {}, random.Random(seed))
        assert t - last >= timedelta(hours=20) and t.hour in a.HOURS
        assert a.choose_time(NOW, None, {}, {"hours": [13]}, random.Random(seed)).hour == 13
    hits = [a.choose_time(NOW, None, {"hours": {str(h): (2 if h == 20 else 0) for h in a.HOURS}}, {}, random.Random(s)).hour for s in range(40)]
    assert hits.count(20) >= 38


def test_one_lucky_post_does_not_rewrite_the_schedule():
    quiet = {"project": "dirhaven_app", "body": GOOD, "clicks": 0, "impression_count": 12}
    tweets = [quiet | {"created_at": f"2026-12-{d:02}T15:00:00Z"} for d in range(1, 9)]
    tweets.append(quiet | {"impression_count": 6000, "created_at": "2026-12-10T22:00:00Z"})
    site = {h: (30 if h in (19, 20, 21) else 10) for h in range(24)}
    s = a.build_strategy(tweets, site, {}, [])
    assert max(s["hours"], key=s["hours"].get) in (19, 20, 21) and s["per_day"] == 1


def test_pace_follows_people_not_views():
    t = {"project": "dirhaven_app", "body": GOOD, "impression_count": 5000, "clicks": 0, "visits": 0, "created_at": "2026-12-10T15:00:00Z"}
    assert a.build_strategy([t] * 10, {}, {}, [t] * 10)["per_day"] == 0.5
    assert a.build_strategy([t] * 10, {}, {}, [t | {"clicks": 5}] * 10)["per_day"] == a.MAX_PER_DAY
    assert a.build_strategy([], {}, {"per_day": 50}, [])["per_day"] == a.MAX_PER_DAY


@pytest.fixture
def rig(tmp_path, monkeypatch):
    import app.database as dbm
    rows, sent = [], []

    class S:
        async def __aenter__(self): return self
        async def __aexit__(self, *x): return False
        async def commit(self): pass
        def add(self, value): pass

    async def rows_of(_): return rows
    async def no_replenish(*args): return 0
    monkeypatch.setattr(a, "replenish", no_replenish)
    monkeypatch.setattr(a, "VAR", tmp_path); monkeypatch.setattr(dbm, "AsyncSessionLocal", S)
    monkeypatch.setattr(a, "rows_of", rows_of); monkeypatch.setattr(a, "site_up", lambda project: True)
    monkeypatch.setattr(a, "approve", lambda i: sent.append(i) or {"status": "approved"})
    return rows, sent


def live_row(): return row(created_at=datetime.now(timezone.utc) - timedelta(days=2))


def due():
    s = a.load("state.json", {}); s["next"]["at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(); a.save("state.json", s)


def test_off_means_off_and_one_send_per_plan(rig):
    rows, sent = rig
    rows.append(live_row())
    assert a.main(["tick"]) == "off" and not sent
    a.main(["on"])
    assert a.main(["tick"])["planned"]["id"] == str(rows[0].id) and not sent
    due(); a.main(["tick"])
    assert sent == [str(rows[0].id)] and rows[0].platforms == ["twitter"]
    rows[0].status = "posted"
    rows.append(live_row() if False else row("DirHaven search now recovers from your typos and still finds the exact title you meant.", created_at=datetime.now(timezone.utc) - timedelta(days=2)))
    nxt = a.main(["tick"])["planned"]
    assert a.utc(nxt["at"]) - datetime.now(timezone.utc) > timedelta(hours=19) and len(sent) == 1


def test_vetoed_plan_is_replaced_and_site_down_holds(rig, monkeypatch):
    rows, sent = rig
    rows.append(live_row()); a.main(["on"]); a.main(["tick"])
    monkeypatch.setattr(a, "site_up", lambda project: False); due()
    assert "held" in a.main(["tick"]) and not sent
    rows[0].status = "vetoed"; due(); a.main(["tick"])
    assert not sent and a.load("state.json", {})["next"] is None


def test_two_failures_turn_it_off(rig):
    rows, sent = rig
    rows += [live_row(), live_row()]
    for r in rows: r.status = "failed"
    a.save("state.json", {"on": True, "history": [{"id": str(r.id), "at": NOW.isoformat(), "campaign": "x"} for r in rows]})
    assert "Turned itself off" in a.main(["tick"]) and a.main(["tick"]) == "off" and not sent


FACTS = ["DirHaven searches open directories, the public file listings people leave on the web",
         "You can save finds into your own library", "Directory owners can opt out of the crawler"]


def test_independent_fact_supply_and_no_duplicate_creation():
    texts = a.fact_candidates([], FACTS, NOW)
    assert len(texts) == 3
    drafts = [row(text, source=a.FACT_SOURCE, created_at=NOW) for text in texts]
    assert a.fact_candidates(drafts, FACTS, NOW) == []
    for draft in drafts:
        assert a.eligible(draft, NOW, [])[1] == "still in its day of review"
        assert a.eligible(draft, NOW + timedelta(hours=24), [])[0]


@pytest.mark.parametrize("fields", [{"source": "worklog-hold"}, {"status": "vetoed"},
                                    {"results": {"desk": {"shelf": "rest"}}}])
def test_fact_supply_never_routes_around_a_hold_veto_or_rest(fields):
    existing = row(FACTS[0], created_at=NOW - timedelta(days=200), **fields)
    assert all(not a.same_post(text, existing.body) for text in a.fact_candidates([existing], FACTS, NOW))
    assert existing.source == fields.get("source", "worklog-tap")


def test_fact_cooldown_and_unsafe_claims():
    existing = row(FACTS[0], status="posted", updated_at=NOW - timedelta(days=2))
    assert not a.fact_candidates([existing], [FACTS[0]], NOW)
    existing.updated_at = NOW - timedelta(days=121)
    assert a.fact_candidates([existing], [FACTS[0]], NOW)
    assert not a.fact_candidates([], ["DirHaven now has free adult torrents for everyone.",
                                      "DirHaven tests passed on origin/main and deployment is complete."], NOW)
    assert why(source=a.FACT_SOURCE, project_slug="dirmegle")


def test_dirmegle_results_cannot_change_dirhaven_theme_preferences():
    ours = {"project": "dirhaven_app", "body": FACTS[0], "impression_count": 10}
    other = {"project": "dirmegle", "body": "Search DirMegle", "impression_count": 999999}
    assert a.build_strategy([ours], {}, {}, [])["themes"] == a.build_strategy([ours, other], {}, {}, [])["themes"]


def test_off_and_dry_plan_do_not_replenish(rig, monkeypatch):
    calls = []
    async def replenish(*args): calls.append(True); return 0
    monkeypatch.setattr(a, "replenish", replenish)
    assert a.main(["tick"]) == "off"
    a.main(["plan"])
    assert calls == []


def test_replenishment_is_independent_of_nightly_approval(rig, monkeypatch):
    rows, sent = rig
    async def replenish(db, drafts, now, attempted=()):
        for text in a.fact_candidates(drafts, FACTS, now):
            drafts.append(row(text, source=a.FACT_SOURCE, created_at=now))
        return len(drafts)
    monkeypatch.setattr(a, "replenish", replenish)
    a.main(["on"])
    result = a.main(["tick"])
    assert result["ready"] == 0 and len(rows) == 3 and not sent
    assert "no approval needed" in a.load("state.json", {})["alert"]
    for r in rows: r.created_at -= timedelta(hours=25)
    result = a.main(["tick"])
    assert result["ready"] == 3 and len(rows) == 3
    assert result["planned"]["basis"]["source"] == a.FACT_SOURCE
    due(); a.main(["tick"])
    assert len(sent) == 1


def test_attempted_draft_is_not_submitted_again_even_if_status_is_pending(rig):
    rows, sent = rig
    r = live_row(); rows.append(r)
    a.save("state.json", {"on": True, "history": [{"id": str(r.id), "at": NOW.isoformat(), "campaign": "x"}]})
    assert a.main(["tick"])["planned"] is None
    assert not sent


@pytest.mark.parametrize("fields", [{"results": {"desk": {"shelf": "rest"}}},
                                    {"created_at": NOW - timedelta(days=20)}])
def test_unusable_fact_drafts_do_not_fill_buffer(fields):
    existing = [row("Old unique feature " + str(n), source=a.FACT_SOURCE, **fields) for n in range(3)]
    assert len(a.fact_candidates(existing, FACTS, NOW)) == 3


def test_attempted_fact_drafts_do_not_fill_buffer():
    existing = [row("Old unique feature " + str(n), source=a.FACT_SOURCE) for n in range(3)]
    assert len(a.fact_candidates(existing, FACTS, NOW, {str(r.id) for r in existing})) == 3


def test_actual_replenish_creates_bounded_persistable_drafts(monkeypatch):
    import app.services.content_engine.brand_voice as brand
    monkeypatch.setattr(brand, "load_brand_voice", lambda _: NS(facts=FACTS))
    added, commits = [], []
    class DB:
        def add(self, draft): added.append(draft)
        async def commit(self): commits.append(True)
    drafts = []
    assert asyncio.run(a.replenish(DB(), drafts, NOW)) == 3
    assert asyncio.run(a.replenish(DB(), drafts, NOW)) == 0
    assert len(added) == 3 and len(commits) == 1
    assert all(r.project_slug == "dirhaven_app" and r.platforms == ["twitter"]
               and r.source == a.FACT_SOURCE and r.results["autopilot"]["review_hours"] == 24 for r in added)


def test_waiting_plan_saves_updated_supply_counts(rig):
    rows, sent = rig
    rows.append(live_row()); a.main(["on"]); a.main(["tick"])
    rows.append(row("DirHaven: You can save finds into your own library.", created_at=datetime.now(timezone.utc)))
    assert "waiting" in a.main(["tick"])
    assert a.load("state.json", {})["excluded"]["still in its day of review"] == 1



def test_learned_theme_scores_change_the_chosen_fact():
    drafts = [row(text, source=a.FACT_SOURCE) for text in FACTS]
    search = a.choose_draft(drafts, {"themes": {"search": 8}}, {}, None, NOW, random.Random(1))
    collect = a.choose_draft(drafts, {"themes": {"collect": 8}}, {}, None, NOW, random.Random(1))
    assert a.theme_of(search.body) == "search"
    assert a.theme_of(collect.body) == "collect"
    assert search.id != collect.id
