"""The content library and the measurements behind it."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services import catalog

router = APIRouter()
NY = ZoneInfo("America/New_York")
SORTS = {
    "newest": lambda i: i["created_at"] or "", "oldest": lambda i: i["created_at"] or "",
    "posted": lambda i: i["posted_at"] or "",
    "views": lambda i: (i["metrics"] or {}).get("views", -1), "clicks": lambda i: (i["metrics"] or {}).get("clicks", -1),
    "likes": lambda i: (i["metrics"] or {}).get("likes", -1),
}


def _measured_at():
    f = catalog.VAR / "tweets.json"
    return datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat() if f.exists() else None


@router.get("/")
async def library(
    project: str = "", status: str = "", channel: str = "", q: str = Query("", max_length=200),
    sort: str = Query("newest", pattern="^(newest|oldest|posted|views|clicks|likes)$"),
    offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100), db: AsyncSession = Depends(get_db),
):
    items = await catalog.everything(db)
    words = q.lower().split()
    tests = {
        "project": lambda i: not project or i["project"] == project,
        "status": lambda i: not status or i["status"] == status,
        "channel": lambda i: not channel or channel in (i["live"] if i["status"] == "live" else i["platforms"]),
        "q": lambda i: all(w in f"{i['title'] or ''} {i['body'] or ''}".lower() for w in words),
    }

    def counted(skip, key):  # each filter's counts honour the other filters, never itself
        rows = [i for i in items if all(t(i) for n, t in tests.items() if n != skip)]
        c = Counter()
        for i in rows:
            v = key(i)
            c.update(list(v) if isinstance(v, (list, dict)) else [v])     # a dict would add its values
        return dict(c.most_common())

    found = [i for i in items if all(t(i) for t in tests.values())]
    found.sort(key=lambda i: (SORTS["newest"](i), i["kind"], i["id"]), reverse=True)
    found.sort(key=SORTS[sort], reverse=sort != "oldest")
    measured = [i["metrics"] for i in found if i["metrics"]]
    return {
        "total": len(found), "offset": offset, "items": found[offset:offset + limit],
        "counts": {"project": counted("project", lambda i: i["project"]), "status": counted("status", lambda i: i["status"]),
                   "channel": counted("channel", lambda i: i["live"] if i["status"] == "live" else i["platforms"])},
        "names": {k: catalog.project_name(k) for k in {i["project"] for i in items}},
        "stats": {"live": sum(i["status"] == "live" for i in found), "measured": len(measured),
                  **{k: sum(m[k] for m in measured) for k in ("views", "clicks", "likes", "replies", "reposts")}},
        "measured_at": _measured_at(),
    }


@router.get("/stats")
async def stats(project: str = "", db: AsyncSession = Depends(get_db)):
    """What the live posts did. Only X reports numbers today, and the page says so."""
    live = [i for i in await catalog.everything(db) if i["status"] == "live" and (not project or i["project"] == project)]
    seen = [i for i in live if i["metrics"]]
    now = datetime.now(NY)
    monday = (now - timedelta(days=now.weekday())).date()
    weeks = {(monday - timedelta(weeks=n)).isoformat(): {"posts": 0, "views": 0, "clicks": 0} for n in range(15, -1, -1)}
    hours, projects = defaultdict(list), defaultdict(list)
    for i in seen:
        at, m = catalog.utc(i["posted_at"]).astimezone(NY), i["metrics"]
        week = weeks.get((at - timedelta(days=at.weekday())).date().isoformat())
        if week:
            week["posts"] += 1; week["views"] += m["views"]; week["clicks"] += m["clicks"]
        hours[at.hour].append(m["views"])
        projects[i["project"]].append(m)
    strategy, site = catalog.load_var("strategy.json", {}), catalog.load_var("site_signal.json", {})
    return {
        "totals": {"live": len(live), "measured": len(seen), **{k: sum(i["metrics"][k] for i in seen) for k in ("views", "clicks", "likes", "replies", "reposts")},
                   "median_views": median([i["metrics"]["views"] for i in seen]) if seen else None},
        "weeks": [{"week": k, **v} for k, v in weeks.items()],
        "hours": [{"hour": h, "posts": len(hours[h]), "median_views": median(hours[h]) if hours[h] else None} for h in range(24)],
        "projects": sorted(({"project": p, "name": catalog.project_name(p), "posts": len(v), "views": sum(m["views"] for m in v),
                             "clicks": sum(m["clicks"] for m in v), "likes": sum(m["likes"] for m in v),
                             "median_views": median([m["views"] for m in v])} for p, v in projects.items()), key=lambda r: -r["views"]),
        "top": sorted(seen, key=lambda i: (i["metrics"]["clicks"], i["metrics"]["views"]), reverse=True)[:6],
        "site": {"updated": site.get("updated"), "channels": site.get("channels"), "hours": site.get("hours"), "signups_x": site.get("signups_x")},
        "themes": strategy.get("themes"), "measured_at": _measured_at(),
    }
