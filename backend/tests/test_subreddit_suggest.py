"""Subreddit suggestions must always give five, even with Reddit's API dead (2026-12-18)."""
import asyncio

from app.services.distribution import subreddit_suggest as ss


def test_topic_picks_match_the_post():
    names = ss.pick_candidates("Watch open-directory video on mobile with rotation", "", "dirhaven")
    assert names[0] == "opendirectories"
    assert "Android" in names[:8]
    assert len(names) >= 5


def test_empty_post_still_gets_five():
    assert len(ss.pick_candidates(None, None, None)) >= 5


def test_no_piracy_communities_ever():
    all_names = {n.lower() for _, subs in ss.TOPICS for n in subs} | {n.lower() for n in ss.GENERAL}
    assert not {"piracy", "piratedgames"} & all_names


def test_archive_down_still_returns_five(monkeypatch):
    async def boom(client, name):
        raise RuntimeError("down")
    monkeypatch.setattr(ss, "_lookup", boom)
    out = asyncio.run(ss.suggest("Try random video chat without an account", "", "dirmegle"))
    assert len(out) == 5
    assert all(o["subscribers"] is None for o in out)


def test_filters_nsfw_and_private(monkeypatch):
    async def fake(client, name):
        if name == "opendirectories":
            return {"display_name": name, "over18": True, "subreddit_type": "public", "subscribers": 1}
        if name == "DataHoarder":
            return {"display_name": name, "over18": False, "subreddit_type": "private", "subscribers": 1}
        return {"display_name": name, "over18": False, "subreddit_type": "public", "subscribers": 1000, "public_description": "d"}
    monkeypatch.setattr(ss, "_lookup", fake)
    out = asyncio.run(ss.suggest("open directory crawler", "", "dirhaven"))
    names = [o["name"] for o in out]
    assert len(out) == 5 and "opendirectories" not in names and "DataHoarder" not in names


def test_every_project_points_at_a_real_topic():
    leads = {subs[0] for _, subs in ss.TOPICS}
    assert set(ss.PROJECT_TOPIC.values()) <= leads
    assert ss.pick_candidates("", "", "Vintinuum")[0] == "LocalLLaMA"
    assert ss.pick_candidates("", "", "dirhaven_rp")[0] == "FiveM"


def test_no_partial_word_matches():
    names = ss.pick_candidates("Report from the team: we shipped it", "", None)
    assert "emulation" not in names[:5] and "opensource" not in names[:5]
