"""Every post in one shape: who it is for, where it went, how it did.

Two tables hold posts (broadcasts and the older composer `content`), under a dozen spellings
of the same project. The library, the daily review and analytics all read them through here.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

VAR = Path(__file__).resolve().parents[2] / "var"

# slug -> (name, brand file, link, slug written on new drafts)
PROJECTS = {
    "dirhaven": ("DirHaven", "dirhaven_app", "https://dirhaven.com", "dirhaven_app"),
    "dirmegle": ("DirMegle", "dirmegle", "https://dirmegle.com", "dirmegle"),
    "ctb": ("Council Task Board", "ctb", None, "council_task_board"),
    "vintinuum": ("Vintinuum", "vintinuum", "https://vintinuum.com", "vintinuum"),
    "dirhaven_rp": ("DirHaven RP", "dirhaven_rp", None, "dirhaven_rp"),
    "dirco": ("DirCo Media", "dirco", None, "dirco"),
    "medaled": ("Medaled", "medaled", None, "medaled"),
    "agentis": ("Agentis", "agentis", None, "agentis"),
}
ALIASES = {
    "dirhaven_app": "dirhaven", "dirrm": "dirhaven", "dirrm_player": "dirhaven", "dirflix": "dirhaven",
    "council_task_board": "ctb", "council": "ctb", "council_loop": "ctb", "council_board": "ctb",
    "vintinuum_extension": "vintinuum", "vintinuum_api": "vintinuum", "dircomedia": "dirco", "dirco_media": "dirco",
}
STATUS = {"pending_approval": "waiting", "approved": "queued", "posting": "queued", "posted": "live",
          "partial": "live", "scheduled": "scheduled", "failed": "failed", "vetoed": "vetoed", "draft": "draft"}


def project_key(raw) -> str:
    slug = "_".join(str(raw or "").lower().replace("-", " ").split())
    return ALIASES.get(slug, slug) or "dirco"


def project_name(key: str) -> str:
    return PROJECTS[key][0] if key in PROJECTS else key.replace("_", " ").title()


def utc(value) -> datetime | None:
    if not value:
        return None
    d = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)


def iso(value) -> str | None:
    d = utc(value)
    return d.isoformat() if d else None


def load_var(name: str, default):
    try:
        return json.loads((VAR / name).read_text())
    except (OSError, ValueError):
        return default


def _receipts(results: dict, platforms: list) -> tuple[dict, dict]:
    """({platform: link or ""} that went out, {platform: reason} that did not)."""
    live, failed = {}, {}
    for p in platforms or []:
        r = (results or {}).get(p)
        if not isinstance(r, dict):
            continue
        if r.get("error"):
            failed[p] = str(r["error"])[:200]
        elif p == "twitter":
            tid = (r.get("data") or {}).get("id") or r.get("id")
            live[p] = f"https://x.com/i/status/{tid}" if tid else ""
        elif p == "reddit":
            pid = next((v.get("post_id") for v in r.values() if isinstance(v, dict) and v.get("post_id")), None)
            live[p] = f"https://redd.it/{pid}" if pid else ""
        else:
            live[p] = str(r.get("url") or "")
    return live, failed


def metrics_of(link: str, tweets: dict) -> dict | None:
    m = tweets.get(link.rsplit("/", 1)[-1]) if link else None
    if not m:
        return None
    return {"views": m.get("impression_count") or 0, "clicks": m.get("clicks") or 0, "likes": m.get("like_count") or 0,
            "replies": m.get("reply_count") or 0, "reposts": (m.get("retweet_count") or 0) + (m.get("quote_count") or 0)}


def from_broadcast(row, tweets: dict, slots: dict | None = None) -> dict:
    live, failed = _receipts(row.results if isinstance(row.results, dict) else {}, row.platforms)
    state = STATUS.get(getattr(row.status, "value", row.status), "waiting")
    if state == "waiting" and row.source == "worklog-hold":
        state = "held"
    link = live.get("twitter", "")
    tweet = tweets.get(link.rsplit("/", 1)[-1], {}) if link else {}
    slot = (slots or {}).get(row.id)
    key = project_key(row.project_slug)
    return {
        "id": str(row.id), "kind": "broadcast", "project": key, "project_name": project_name(key),
        "title": row.title, "body": row.body, "media_url": row.media_url, "format": row.content_type,
        "status": state, "source": row.source, "platforms": row.platforms or [], "live": live, "failed": failed,
        "created_at": iso(row.created_at),
        "posted_at": iso(tweet.get("created_at") or row.updated_at) if state == "live" else None,
        "due_at": iso(slot.at) if slot and state == "scheduled" else None, "note": slot.note if slot else None,
        "metrics": metrics_of(link, tweets),
    }


def from_content(row, slug: str, tweets: dict) -> dict:
    key, ids = project_key(slug), row.platform_post_ids or {}
    state = STATUS.get(getattr(row.status, "value", row.status), "draft")
    # The legacy publisher saved a platform key after successful delivery, even
    # when its adapter returned no post ID. Keep that channel in library filters.
    live = {p: "" for p in ids}
    tweet_id = str(ids.get("twitter") or "")
    if tweet_id.isdecimal():
        live["twitter"] = f"https://x.com/i/status/{tweet_id}"
    tweet = tweets.get(tweet_id) or {}
    return {
        "id": str(row.id), "kind": "content", "project": key, "project_name": project_name(key),
        "title": row.title, "body": row.body, "media_url": row.media_url, "format": getattr(row.content_type, "value", row.content_type),
        "status": "ready" if state == "queued" else state, "source": (row.generation_metadata or {}).get("source", "composer"),
        "platforms": row.platforms or [], "live": live, "failed": {},
        "created_at": iso(row.created_at), "posted_at": iso(tweet.get("created_at") or row.updated_at) if state == "live" else None,
        "due_at": None, "note": None, "metrics": metrics_of(live.get("twitter", ""), tweets),
    }


async def everything(db) -> list[dict]:
    """About a thousand short rows: read whole, shaped once, filtered in memory."""
    from sqlalchemy import select
    from app.models.broadcast import Broadcast
    from app.models.content import Content
    from app.models.daily import Slot
    from app.models.project import Project

    tweets = load_var("tweets.json", {})
    slots = {s.broadcast_id: s for s in (await db.execute(select(Slot))).scalars()}
    rows = (await db.execute(select(Broadcast))).scalars().all()
    items = [from_broadcast(r, tweets, slots) for r in rows]
    adopted = {r.idempotency_key for r in rows if (r.idempotency_key or "").startswith("content:")}
    slugs = dict((await db.execute(select(Project.id, Project.slug))).all())
    # A composer item that became a broadcast is shown once, as the broadcast.
    items += [from_content(c, slugs.get(c.project_id, "dirco"), tweets) for c in (await db.execute(select(Content))).scalars()
              if f"content:{c.id}" not in adopted]
    return items
