"""
Broadcast Spine API — council decree 2026-07-04, Phase 1.

The brain (vintinuum-api) submits broadcast candidates here; the dashboard /
Android / extension approve or veto them; the fan-out worker posts to every
connected platform.

Circuit breakers (THE ACCOUNTS ARE THE ASSET):
  - kill switch: BROADCAST_KILL_SWITCH=true → nothing fans out, period
  - daily cap: at most BROADCAST_DAILY_CAP fan-outs per UTC day
  - dedupe: identical content (project+title+body) refused within
    BROADCAST_DEDUPE_HOURS
  - idempotency: same idempotency_key returns the existing row, never a double
"""
import asyncio
import hashlib
import re
import uuid
from datetime import datetime, timedelta, timezone, time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from kombu.exceptions import OperationalError
from pydantic import BaseModel, Field
from sqlalchemy import select, func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.broadcast import Broadcast, BroadcastStatus
from app.services.draft_triage import clean_copy, find_twin, internal_reason
from app.workers.broadcast_tasks import broadcast_fanout_task

router = APIRouter()

TEXT_CAPABLE = ["twitter", "reddit", "discord", "telegram", "bluesky"]
MEDIA_CAPABLE = ["twitter", "reddit", "discord", "telegram", "bluesky", "instagram", "tiktok", "youtube"]
# Written by agents into journal rows, unseen by anyone: these get triaged on the way in.
JOURNAL_SOURCES = {"worklog-tap", "worklog-hold"}
TWIN_WINDOW_DAYS = 30
FANNED_OUT = [BroadcastStatus.posting, BroadcastStatus.posted, BroadcastStatus.partial]

# Keep the destination in the approved copy itself.  The approval desk and every
# platform worker then operate on one canonical post instead of having to infer
# a link later in the delivery pipeline.
PROJECT_URLS = {
    "dirco": "https://dircomedia.com",
    "dirhaven": "https://dirhaven.com",
    "dirhaven_app": "https://dirhaven.com",
    "dirhaven-app": "https://dirhaven.com",
    "dirhaven_rp": "https://dirhaven.com",
    "dirhaven-rp": "https://dirhaven.com",
    "dirmegle": "https://dirmegle.com",
    "medaled": "https://medaled.com",
    "agentis": "https://agentis.com",
    "vintinuum": "https://vintinuum.com",
}


def append_project_url(project: str, body: Optional[str]) -> Optional[str]:
    """Ensure queued approval copy carries its project's canonical URL."""
    url = PROJECT_URLS.get((project or "").strip().lower())
    if not url:
        return body
    copy = (body or "").strip()
    if re.search(rf"(?<!\w){re.escape(url)}(?:/)?(?!\w)", copy, re.IGNORECASE):
        return copy
    return f"{copy}\n\n{url}" if copy else url


class BroadcastIn(BaseModel):
    project: str = Field(default="dirco", max_length=64)
    kind: str = Field(default="update")                 # update|milestone|content
    title: Optional[str] = Field(default=None, max_length=256)
    body: Optional[str] = None
    media_url: Optional[str] = None
    content_type: str = Field(default="text")           # text|image|video|reel
    platforms: Optional[list[str]] = None               # None/["all"] → sensible default
    mode: str = Field(default="approve-first")          # approve-first|auto
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    source: str = Field(default="brain", max_length=64)


class BroadcastOut(BaseModel):
    id: uuid.UUID
    project_slug: str
    kind: str
    source: str
    title: Optional[str]
    body: Optional[str]
    media_url: Optional[str]
    content_type: str
    platforms: list
    mode: str
    status: BroadcastStatus
    results: Optional[dict]
    error: Optional[str]
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


def _resolve_platforms(req: BroadcastIn) -> list[str]:
    if not req.platforms or req.platforms == ["all"]:
        if req.media_url and req.content_type in ("video", "reel"):
            return MEDIA_CAPABLE
        if req.media_url:
            # image: everything except the video-only platforms
            return [p for p in MEDIA_CAPABLE if p not in ("tiktok", "youtube")]
        return TEXT_CAPABLE
    return [p for p in req.platforms if p in MEDIA_CAPABLE]


def _content_hash(project: str, title: Optional[str], body: Optional[str]) -> str:
    raw = f"{project}|{title or ''}|{body or ''}"
    return hashlib.sha256(raw.encode()).hexdigest()


async def _fanout_guard(db: AsyncSession) -> None:
    """Circuit breakers — raise before anything is allowed to fan out."""
    if settings.broadcast_kill_switch:
        raise HTTPException(status_code=423, detail="Broadcast kill switch is engaged.")
    day_start = datetime.combine(datetime.now(timezone.utc).date(), time.min, tzinfo=timezone.utc)
    result = await db.execute(
        select(func.count()).select_from(Broadcast).where(
            # By when it went out. Counting by draft date let any number of older drafts past the cap.
            Broadcast.status.in_(FANNED_OUT + [BroadcastStatus.approved]),
            Broadcast.updated_at >= day_start,
        )
    )
    if (result.scalar() or 0) >= settings.broadcast_daily_cap:
        raise HTTPException(
            status_code=429,
            detail=f"Daily broadcast cap ({settings.broadcast_daily_cap}) reached. The accounts are the asset.",
        )


async def _dispatch(broadcast: Broadcast, db: AsyncSession) -> None:
    if set(broadcast.platforms or []) == {"reddit"} and not settings.reddit_commercial_api_approved:
        raise HTTPException(423, "Written commercial approval from Reddit is pending. Draft preserved.")
    if not broadcast.media_url and broadcast.platforms and set(broadcast.platforms) <= {"instagram", "tiktok", "youtube"}:
        raise HTTPException(422, "This one needs its video or image before it can be posted.")
    await _fanout_guard(db)
    # Claim it in one statement, so two clicks or a click and the clock cannot both send it.
    previous_status = broadcast.status
    claimed = await db.execute(
        update(Broadcast).where(Broadcast.id == broadcast.id, Broadcast.status.in_(
            [BroadcastStatus.pending_approval, BroadcastStatus.scheduled])).values(status=BroadcastStatus.approved))
    if claimed.rowcount != 1:
        raise HTTPException(409, "This post is already on its way.")
    await db.commit()
    await db.refresh(broadcast)
    try:
        broadcast_fanout_task.delay(str(broadcast.id))
    except OperationalError as exc:
        # A broker outage must not consume the appointment. A worker that
        # already acquired the broadcast owns its outcome, even on a lost ack.
        restored = await db.execute(update(Broadcast).where(
            Broadcast.id == broadcast.id, Broadcast.status == BroadcastStatus.approved,
        ).values(status=previous_status))
        await db.commit()
        if restored.rowcount:
            raise HTTPException(503, "Publisher queue unavailable. The post is still waiting.") from exc


@router.post("/", response_model=BroadcastOut)
async def submit_broadcast(req: BroadcastIn, db: AsyncSession = Depends(get_db)):
    if not (req.title or req.body):
        raise HTTPException(status_code=422, detail="A broadcast needs a title or a body.")

    req.body = append_project_url(req.project, req.body)

    # Idempotency: replaying the same spool line returns the existing row.
    if req.idempotency_key:
        existing = await db.execute(
            select(Broadcast).where(Broadcast.idempotency_key == req.idempotency_key)
        )
        row = existing.scalar_one_or_none()
        if row:
            return row

    if req.source in JOURNAL_SOURCES:
        # 409 = terminal for the brain's spool: it records the reason and never retries.
        req.mode = "approve-first"
        req.body = clean_copy(req.body)
        reason = internal_reason(req.body) if req.body else "nothing postable"
        if reason:
            raise HTTPException(status_code=409, detail=f"Not queued, reads as an internal note: {reason}.")
        since = datetime.now(timezone.utc) - timedelta(days=TWIN_WINDOW_DAYS)
        recent = await db.execute(
            select(Broadcast).where(
                Broadcast.project_slug == req.project,
                Broadcast.status.notin_([BroadcastStatus.vetoed, BroadcastStatus.failed]),
                Broadcast.created_at >= since,
            ).order_by(Broadcast.created_at.desc())
        )
        twin = find_twin(req.body, recent.scalars().all(), lambda r: f"{r.title or ''} {r.body or ''}")
        if twin is not None:
            if (twin.source == "worklog-hold" and req.source == "worklog-tap"
                    and twin.status == BroadcastStatus.pending_approval):
                # The agent released its own hold: same draft, now free to approve.
                twin.source, twin.body = "worklog-tap", req.body
                twin.content_hash = _content_hash(twin.project_slug, twin.title, twin.body)
                await db.commit()
                await db.refresh(twin)
                return twin
            raise HTTPException(status_code=409, detail=f"Not queued, says the same as draft {twin.id}.")

    # Dedupe: identical content within the window is refused (unless vetoed/failed).
    chash = _content_hash(req.project, req.title, req.body)
    window_start = datetime.now(timezone.utc).timestamp() - settings.broadcast_dedupe_hours * 3600
    dup = await db.execute(
        select(Broadcast).where(
            Broadcast.content_hash == chash,
            Broadcast.status.notin_([BroadcastStatus.vetoed, BroadcastStatus.failed]),
            Broadcast.created_at >= datetime.fromtimestamp(window_start, tz=timezone.utc),
        )
    )
    if dup.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Identical content already broadcast within the dedupe window.")

    broadcast = Broadcast(
        idempotency_key=req.idempotency_key,
        content_hash=chash,
        project_slug=req.project,
        kind=req.kind,
        source=req.source,
        title=req.title,
        body=req.body,
        media_url=req.media_url,
        content_type=req.content_type,
        platforms=_resolve_platforms(req),
        mode=req.mode,
        status=BroadcastStatus.pending_approval,
    )
    db.add(broadcast)
    await db.commit()
    await db.refresh(broadcast)

    if req.mode == "auto":
        await _dispatch(broadcast, db)
        await db.refresh(broadcast)

    return broadcast


@router.get("/pending", response_model=list[BroadcastOut])
async def list_pending(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Broadcast)
        .where(Broadcast.status == BroadcastStatus.pending_approval)
        .order_by(Broadcast.created_at.desc())
    )
    return result.scalars().all()


class AutopilotIn(BaseModel):
    on: bool


@router.get("/autopilot")
async def autopilot_status():
    """What the auto-poster will do next, and what the last nightly analysis found."""
    import autopilot
    state = autopilot.load("state.json", {})
    return {"on": bool(state.get("on")), "next": state.get("next"), "ready": state.get("ready"),
            "alert": state.get("alert"), "report": autopilot.load("report.json", None)}


@router.post("/autopilot")
async def autopilot_switch(req: AutopilotIn):
    """Owner switch. Off takes effect at once: the poster checks it before every step."""
    import autopilot
    if await asyncio.to_thread(autopilot.main, ["on" if req.on else "off"]) == "busy":
        raise HTTPException(status_code=409, detail="The auto-poster is mid-step. Try again in a few seconds.")
    return await autopilot_status()


@router.get("/unsent", response_model=list[BroadcastOut])
async def list_unsent(db: AsyncSession = Depends(get_db)):
    """Approved over an hour ago and never picked up by the publisher."""
    result = await db.execute(
        select(Broadcast)
        .where(Broadcast.status == BroadcastStatus.approved,
               Broadcast.updated_at < datetime.now(timezone.utc) - timedelta(hours=1))
        .order_by(Broadcast.created_at.desc())
    )
    return result.scalars().all()


class VetoBatchIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


@router.post("/veto-batch")
async def veto_batch(req: VetoBatchIn, db: AsyncSession = Depends(get_db)):
    """Owner clears a list in one go. Rows already sent or sending are left alone."""
    result = await db.execute(
        select(Broadcast).where(
            Broadcast.id.in_(req.ids),
            Broadcast.status.in_([BroadcastStatus.pending_approval, BroadcastStatus.approved]),
        )
    )
    rows = result.scalars().all()
    for row in rows:
        row.status = BroadcastStatus.vetoed
    await db.commit()
    return {"vetoed": len(rows), "skipped": len(req.ids) - len(rows)}


@router.get("/", response_model=list[BroadcastOut])
async def list_broadcasts(limit: int = 50, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Broadcast).order_by(Broadcast.created_at.desc()).limit(min(limit, 200))
    )
    return result.scalars().all()


@router.get("/{broadcast_id}", response_model=BroadcastOut)
async def get_broadcast(broadcast_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Broadcast).where(Broadcast.id == broadcast_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Broadcast not found.")
    return row


@router.get("/{broadcast_id}/suggested_subreddits")
async def get_suggested_subreddits(broadcast_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Get up to 5 suggested subreddits for a broadcast based on its title/body."""
    from app.services.distribution.platforms.reddit import RedditClient

    result = await db.execute(select(Broadcast).where(Broadcast.id == broadcast_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Broadcast not found.")

    if "reddit" not in (row.platforms or []):
        raise HTTPException(status_code=400, detail="This broadcast is not being posted to Reddit.")

    # An empty title/body still gets suggestions from the project + general picks.
    from app.services.distribution import subreddit_suggest

    # 1) Reddit's own search, when the Data API lets us in. Measured 2026-12-18:
    #    it does not (OAuth 401, public endpoints 403), so this is best-effort.
    subreddits: list[dict] = []
    reddit_error = None
    try:
        client = await RedditClient.from_vault()
        if client.configured:
            query_text = " ".join((row.title or row.body or "").split()[:10])
            subreddits = [dict(s, source="reddit") for s in await client.search_subreddits(query_text, limit=5)]
    except Exception as e:  # never let a dead API blank the desk
        reddit_error = str(e)[:200]

    # 2) Topic picks confirmed through Arctic Shift fill whatever Reddit did not give.
    if len(subreddits) < 5:
        seen = {s["name"].lower() for s in subreddits}
        for s in await subreddit_suggest.suggest(row.title, row.body, row.project_slug, limit=5 + len(seen)):
            if s["name"].lower() not in seen:
                subreddits.append(s)
                seen.add(s["name"].lower())
            if len(subreddits) == 5:
                break

    return {"suggested_subreddits": subreddits[:5], "reddit_search_error": reddit_error}


@router.post("/{broadcast_id}/approve", response_model=BroadcastOut)
async def approve_broadcast(broadcast_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Broadcast).where(Broadcast.id == broadcast_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Broadcast not found.")
    if row.status != BroadcastStatus.pending_approval:
        raise HTTPException(status_code=409, detail=f"Broadcast is {row.status.value}, not pending approval.")
    await _dispatch(row, db)
    await db.refresh(row)
    return row


@router.post("/{broadcast_id}/veto", response_model=BroadcastOut)
async def veto_broadcast(broadcast_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Broadcast).where(Broadcast.id == broadcast_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Broadcast not found.")
    if row.status in FANNED_OUT:
        raise HTTPException(status_code=409, detail="Too late — broadcast already fanned out.")
    row.status = BroadcastStatus.vetoed
    await db.commit()
    await db.refresh(row)
    return row
