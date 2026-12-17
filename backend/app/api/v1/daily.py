"""The daily review, and turning its ideas into drafts."""
import copy
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.broadcast import Broadcast, BroadcastStatus
from app.models.content import Content, ContentStatus, ContentType
from app.models.daily import DailyBrief
from app.models.project import Project
from app.services import calendar, catalog, daily

router = APIRouter()


def _writing() -> bool:
    held = daily.lock()
    if held:
        held.close()
    return held is None


@router.get("/")
async def read(day: str = "", db: AsyncSession = Depends(get_db)):
    """One review (the newest by default), the list of days, and whether one is being written."""
    days = (await db.execute(select(DailyBrief).order_by(DailyBrief.day.desc()).limit(60))).scalars().all()
    brief = await db.get(DailyBrief, day) if day else (days[0] if days else None)
    if day and not brief:
        raise HTTPException(404, "There is no review for that day.")
    return {
        "brief": brief.payload if brief else None, "delivery": brief.delivery if brief else None, "writing": _writing(),
        "hour": daily.HOUR, "days": [{"day": b.day, "headline": b.payload.get("headline")} for b in days],
    }


@router.post("/run")
async def run():
    """Write the latest review again. It is not sent a second time."""
    if _writing():
        raise HTTPException(409, "A review is already being written.")
    from app.workers.daily_tasks import daily_review
    daily_review.delay(True)
    return {"started": True}


class UseIn(BaseModel):
    at: Optional[datetime] = None                                  # X posts only: put it on the calendar
    text: Optional[str] = Field(default=None, max_length=4000)     # the owner's edit


@router.post("/{day}/ideas/{idea_id}")
async def use_idea(day: str, idea_id: str, req: UseIn, db: AsyncSession = Depends(get_db)):
    """Keep an idea. X goes to approvals or the calendar, Reddit is saved to copy, a reel becomes a draft script."""
    held = daily.lock()
    if held is None:
        raise HTTPException(409, "The review is being updated. Try again in a moment.")
    with held:
        return await _save_idea(day, idea_id, req, db)


async def _save_idea(day: str, idea_id: str, req: UseIn, db: AsyncSession):
    brief = await db.get(DailyBrief, day)
    payload = copy.deepcopy(brief.payload) if brief else {}
    idea = next((i for i in payload.get("ideas", []) if i["id"] == idea_id), None)
    if not idea:
        raise HTTPException(404, "That idea is no longer in the review.")
    if idea.get("used"):
        raise HTTPException(409, "You already kept this idea.")
    text = (req.text or idea["text"]).strip()
    if not text:
        raise HTTPException(422, "The post is empty.")
    if req.at and idea["kind"] != "x":
        raise HTTPException(422, "Only X posts can be scheduled from here.")
    if idea["kind"] == "x" and len(text) > 280:
        raise HTTPException(422, f"Too long for X: {len(text)} characters, the limit is 280.")
    slug = catalog.PROJECTS[idea["project"]][3] if idea["project"] in catalog.PROJECTS else idea["project"]
    if idea["kind"] == "reel":
        project = (await db.execute(select(Project).where(Project.slug.in_([slug, slug.replace("_", "-"), idea["project"]])))).scalars().first()
        if not project:
            raise HTTPException(409, f"{idea['project_name']} is not set up as a project yet.")
        script = "\n".join([*(f"{n}. {s}" for n, s in enumerate(idea["shots"], 1)), "", f"Voiceover: {idea['voiceover']}", "", f"Caption: {text}"])
        row = Content(project_id=project.id, content_type=ContentType.reel, title=idea["title"], body=script, status=ContentStatus.draft,
                      platforms=["instagram", "tiktok"], generation_metadata={"source": "daily-review", "day": day, "idea": idea_id})
        db.add(row)
        await db.flush()
    else:
        row = Broadcast(idempotency_key=f"daily:{day}:{idea_id}", project_slug=slug, kind="content", source="daily-review",
                        title=idea["title"] if idea["kind"] == "reddit" else None, body=text, content_type="text",
                        platforms=["reddit" if idea["kind"] == "reddit" else "twitter"], mode="approve-first",
                        status=BroadcastStatus.pending_approval)
        db.add(row)
        await db.flush()
    idea.update(text=text, used={"id": str(row.id), "at": catalog.iso(req.at) if req.at else None})
    brief.payload = payload
    if req.at:
        # set_slot commits the slot and the saved-idea receipt in one transaction.
        await calendar.set_slot(db, row, req.at)
    else:
        await db.commit()
    return idea
