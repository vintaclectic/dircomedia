"""Send now, send later, and whether each account can send at all."""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.broadcast import MEDIA_CAPABLE, _dispatch
from app.core.exceptions import NotFoundError
from app.database import get_db
from app.models.broadcast import Broadcast, BroadcastStatus
from app.models.content import Content, ContentStatus
from app.models.health import PlatformHealthRecord
from app.models.project import Project
from app.services import calendar, catalog

router = APIRouter()


class SlotIn(BaseModel):
    at: datetime
    platforms: Optional[list[str]] = None


class PostNowRequest(BaseModel):
    content_id: uuid.UUID
    platforms: Optional[list[str]] = None


class ScheduleRequest(PostNowRequest):
    scheduled_at: datetime


def _channels(names: Optional[list[str]]) -> Optional[list[str]]:
    unknown = set(names or []) - set(MEDIA_CAPABLE)
    if unknown:
        raise HTTPException(422, f"Unknown channel: {', '.join(sorted(unknown))}.")
    return names


async def _adopted(req: PostNowRequest, db: AsyncSession) -> tuple[Broadcast, Content]:
    content = await db.get(Content, req.content_id)
    if not content:
        raise NotFoundError("Content", str(req.content_id))
    project = await db.get(Project, content.project_id)
    return await calendar.adopt(db, content, project.slug if project else "dirco", _channels(req.platforms)), content


async def _draft(broadcast_id: uuid.UUID, db: AsyncSession) -> Broadcast:
    row = await db.get(Broadcast, broadcast_id)
    if not row:
        raise HTTPException(404, "That draft no longer exists.")
    return row


@router.post("/post-now")
async def post_now(req: PostNowRequest, db: AsyncSession = Depends(get_db)):
    """The owner pressed Post. Same guards as every other post; a second press cannot post twice."""
    row, content = await _adopted(req, db)
    if row.status not in calendar.OPEN:
        raise HTTPException(409, f"This post is already {row.status.value.replace('_', ' ')}.")
    content.status = ContentStatus.scheduled
    await _dispatch(row, db)
    return {"job_id": str(row.id), "status": "queued", "message": f"Posting to {', '.join(row.platforms)}"}


@router.post("/schedule")
async def schedule_content(req: ScheduleRequest, db: AsyncSession = Depends(get_db)):
    row, content = await _adopted(req, db)
    slot = await calendar.set_slot(db, row, req.scheduled_at)
    content.status = ContentStatus.scheduled
    await db.commit()
    return {"broadcast_id": str(row.id), "at": catalog.iso(slot.at)}


@router.put("/schedule/{broadcast_id}")
async def put_slot(broadcast_id: uuid.UUID, req: SlotIn, db: AsyncSession = Depends(get_db)):
    """Schedule a draft, or move it."""
    slot = await calendar.set_slot(db, await _draft(broadcast_id, db), req.at, _channels(req.platforms))
    return {"broadcast_id": str(broadcast_id), "at": catalog.iso(slot.at)}


@router.delete("/schedule/{broadcast_id}")
async def delete_slot(broadcast_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Take it off the calendar. The draft goes back to the approval desk."""
    await calendar.clear_slot(db, await _draft(broadcast_id, db))
    return {"broadcast_id": str(broadcast_id), "at": None}


@router.get("/schedule")
async def get_schedule(db: AsyncSession = Depends(get_db)):
    """Two weeks back, everything ahead, the auto-poster's plan, and the best free times."""
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=14)).isoformat()
    items = await catalog.everything(db)
    slots = sorted((i for i in items if i["due_at"]), key=lambda i: i["due_at"])
    missed = [i for i in items if i["status"] == "waiting" and i["note"]]
    posted = sorted((i for i in items if i["posted_at"] and i["posted_at"] >= since), key=lambda i: i["posted_at"])
    state, strategy = catalog.load_var("state.json", {}), catalog.load_var("strategy.json", {})
    auto = state.get("next") if state.get("on") else None
    taken = [catalog.utc(i["due_at"]) for i in slots] + ([catalog.utc(auto["at"])] if auto else [])
    health = (await db.execute(select(PlatformHealthRecord))).scalars().all()
    beat = catalog.utc(catalog.load_var("scheduler.json", {}).get("checked_at"))
    return {
        "scheduled": slots, "missed": missed, "posted": posted,
        "auto": {"on": bool(state.get("on")), "next": auto, "alert": state.get("alert")},
        "hours": {int(h): v for h, v in (strategy.get("hours") or {}).items()},
        "open_times": calendar.open_times(strategy, taken, now),
        "channels": [h.platform for h in health if h.configured and h.live is not False],
        "checked_at": catalog.iso(beat), "running": bool(beat and now - beat < timedelta(minutes=5)),
    }


@router.get("/health")
async def connection_health():
    """
    Connection-health rail (Phase 2/3, council decree 2026-07-04).
    Probes live in services/distribution/health.py — shared with the guardian
    beat task. An account that silently rots is a betrayal of the Cable Guy Law.
    """
    from app.services.distribution.health import check_all
    return await check_all()
