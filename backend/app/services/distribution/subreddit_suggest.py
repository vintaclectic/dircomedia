"""Subreddit suggestions that work without Reddit's Data API.

Why this exists (measured 2026-12-18 on brain-srv): Reddit's OAuth password
grant returns 401 for our app, and the public search endpoints
(www/old/api.reddit.com) answer 403 "Blocked" from both brain-srv and the PC.
Reddit stopped issuing new Data API keys on 2026-10-31
(see ~/dirhaven/docs/REDDIT_API_ACCESS.md). So `RedditClient.search_subreddits`
can never return results, and the approval desk always said "Could not fetch".

This module picks communities by topic from the post's own words and project,
then confirms each one is real, public and SFW through Arctic Shift
(https://arctic-shift.photon-reddit.com, a Reddit archive that answers from
brain-srv), which also supplies the live member count and description. If
Arctic Shift is unreachable the topic picks are still returned (every name in
TOPICS was confirmed to exist on 2026-12-18) with `subscribers: None`, so the
desk always shows five suggestions.
"""
from __future__ import annotations

import asyncio
import re
import time

import httpx

ARCTIC_SHIFT = "https://arctic-shift.photon-reddit.com/api/subreddits/search"
USER_AGENT = "DirCoMedia/1.0 (approval-desk subreddit suggestions)"
CACHE_TTL = 24 * 3600

# (pattern over title + body + project slug, communities in priority order).
# Every name here was confirmed public + SFW via Arctic Shift on 2026-12-18.
# Piracy-themed communities are deliberately left out (brand risk).
TOPICS: list[tuple[str, list[str]]] = [
    (r"open[\s-]?dir|opendir|directory|directories|index of|crawler|dirhaven", ["opendirectories", "DataHoarder", "InternetIsBeautiful"]),
    (r"self[\s-]?host|home ?lab|\bservers?\b|\bnas\b|\bvps\b", ["selfhosted", "homelab", "DataHoarder"]),
    (r"privacy|private|no account|without an account|ip hidden|tracking|no record|anonymous|degoogle", ["privacy", "degoogle"]),
    (r"video chat|random chat|stranger|dirmegle|omegle|meet people", ["Omegle", "MakeNewFriendsHere"]),
    (r"stream(?:ing)? (?:movies|tv|shows)|movie|\btv\b|plex|jellyfin|kodi|cord[\s-]?cut|media server", ["cordcutters", "Plex", "jellyfin", "kodi"]),
    (r"mobile|android|phone|rotation|cutout|pwa", ["Android"]),
    (r"\bvideo\b|player|watch", ["InternetIsBeautiful"]),
    (r"e-?book|epub|calibre|reader|novel", ["ebooks", "Calibre"]),
    (r"music|album|playlist|mp3|flac|song", ["musicsuggestions", "WeAreTheMusicMakers", "vinyl"]),
    (r"emulat|retro ?gam|\broms?\b|arcade|\bsnes\b|\bnes\b|\bn64\b", ["emulation", "retrogaming"]),
    (r"\bgames?\b|gaming|\bindie\b", ["IndieGaming", "gamedev"]),
    (r"fivem|gta ?rp|roleplay|\brp\b", ["FiveM", "GTARP", "Roleplay"]),
    (r"\bai\b|\bllms?\b|language model|ai agents?|vintinuum|agentis|\bgpt|claude", ["LocalLLaMA", "artificial", "singularity"]),
    (r"witch|ritual|\bspells?\b|grimoire|moon ?phase|full moon", ["witchcraft"]),
    (r"youtube|creator|tiktok|channel", ["NewTubers"]),
    (r"social media|marketing|broadcast|dircomedia|post to", ["socialmedia", "marketing"]),
    (r"web ?design|ui design|\bui\b|\bux\b|layout|\btheme", ["web_design", "UI_Design"]),
    (r"open[\s-]?source|github|\brepo\b", ["opensource", "coolgithubprojects"]),
    (r"startup|launch|founder|bootstrap|saas|revenue", ["startups", "indiehackers", "Entrepreneur"]),
]

# Fill-ins when the post's words match fewer than five: places that accept
# "I built this" posts.
GENERAL = ["SideProject", "alphaandbetausers", "InternetIsBeautiful", "indiehackers", "coolgithubprojects", "webdev", "software"]

_cache: dict[str, tuple[float, dict | None]] = {}


# The project a post belongs to says more than any single word in it.
PROJECT_TOPIC = {  # project slug -> the lead community of its topic in TOPICS
    "dirhaven": "opendirectories", "dirhaven_app": "opendirectories", "dirrm player": "opendirectories",
    "dirmegle": "Omegle", "vintinuum": "LocalLLaMA", "agentis": "LocalLLaMA",
    "ctb": "LocalLLaMA", "council_task_board": "LocalLLaMA",
    "witchventure": "witchcraft", "dirhaven_rp": "FiveM", "dircomedia": "socialmedia", "dirco": "socialmedia",
}


def pick_candidates(title: str | None, body: str | None, project: str | None, limit: int = 5) -> list[str]:
    """Rank topics by how strongly the post matches them, then take each matched
    topic's best community before any topic gets a second (so five suggestions
    cover the post's different angles instead of five copies of one)."""
    text = " ".join(x for x in (title, body) if x).lower()
    scored = []
    for i, (pattern, subs) in enumerate(TOPICS):
        score = len(re.findall(pattern, text))
        if PROJECT_TOPIC.get((project or "").lower()) == subs[0]:
            score += 3
        if score:
            scored.append((score, i, subs))
    scored.sort(key=lambda t: (-t[0], t[1]))
    ranked: list[str] = []
    depth = max((len(t[2]) for t in scored), default=0)
    for level in range(depth):
        for _, _, subs in scored:
            if level < len(subs) and subs[level] not in ranked:
                ranked.append(subs[level])
    for name in GENERAL:
        if name not in ranked:
            ranked.append(name)
    # keep spares so a community that fails the check can be replaced
    return ranked[: limit + 4]


async def _lookup(client: httpx.AsyncClient, name: str) -> dict | None:
    hit = _cache.get(name.lower())
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]
    resp = await client.get(ARCTIC_SHIFT, params={"subreddit_prefix": name, "limit": 5})
    resp.raise_for_status()
    info = None
    for s in resp.json().get("data") or []:
        if (s.get("display_name") or "").lower() == name.lower():
            info = s
            break
    _cache[name.lower()] = (time.time(), info)
    return info


def _shape(name: str, info: dict | None) -> dict:
    return {
        "name": (info or {}).get("display_name") or name,
        "url": f"https://www.reddit.com/r/{(info or {}).get('display_name') or name}",
        "subscribers": (info or {}).get("subscribers"),
        "public_description": ((info or {}).get("public_description") or "").strip(),
        "source": "topic",
    }


async def suggest(title: str | None, body: str | None, project: str | None, limit: int = 5) -> list[dict]:
    names = pick_candidates(title, body, project, limit)
    try:
        async with httpx.AsyncClient(timeout=12, headers={"User-Agent": USER_AGENT}) as client:
            infos = await asyncio.gather(*(_lookup(client, n) for n in names), return_exceptions=True)
    except Exception:
        infos = [RuntimeError("arctic shift unreachable")] * len(names)
    if all(isinstance(i, Exception) for i in infos):
        # Archive down: still give five real (pre-confirmed) names, counts unknown.
        return [_shape(n, None) for n in names[:limit]]
    out = []
    for name, info in zip(names, infos):
        if isinstance(info, Exception) or not info:
            continue
        if info.get("over18") or (info.get("subreddit_type") not in (None, "public")):
            continue
        out.append(_shape(name, info))
        if len(out) == limit:
            break
    return out
