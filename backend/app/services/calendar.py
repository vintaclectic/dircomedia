"""The publishing calendar. A slot is a time on a broadcast, and nothing else can post it.

Replaces the old `schedules` sweep, which never marked a post as sent: it would have posted
the same copy again every minute, beside a second timer for the same post. It had no cap and
no kill switch either. No row ever reached it.
"""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select, update

from app.models.broadcast import Broadcast, BroadcastStatus
from app.models.content import Content, ContentStatus
from app.models.daily import Slot
from app.services import catalog

LATE = timedelta(hours=2)          # later than this and it waits for the owner: no surprise posts
MIN_LEAD = timedelta(minutes=2)
MAX_AHEAD = timedelta(days=180)
OPEN = (BroadcastStatus.pending_approval, BroadcastStatus.scheduled)


async def set_slot(db, row: Broadcast, at: datetime, platforms: list[str] | None = None) -> Slot:
    """Give a waiting draft a time, or move it. Choosing the time is the owner's approval."""
    at, now = catalog.utc(at).astimezone(timezone.utc), datetime.now(timezone.utc)
    if row.status not in OPEN:
        raise HTTPException(409, f"This post is already {row.status.value.replace('_', ' ')}.")
    if at < now + MIN_LEAD:
        raise HTTPException(422, "Pick a time at least two minutes from now.")
    if at > now + MAX_AHEAD:
        raise HTTPException(422, "Pick a time within the next six months.")
    platforms = platforms or row.platforms
    if "reddit" in (platforms or []):
        raise HTTPException(422, "Reddit posts are sent by hand. Copy the thread from the draft instead.")
    if not platforms:
        raise HTTPException(422, "Choose at least one channel.")
    if not row.media_url and set(platforms) & {"instagram", "tiktok", "youtube"}:
        raise HTTPException(422, "Instagram, TikTok and YouTube need a video or image. Add one, or choose a text channel.")
    text = "\n\n".join(p for p in (row.title, row.body) if p)
    if "twitter" in platforms and len(text) > 280:
        raise HTTPException(422, f"Too long for X: {len(text)} characters, the limit is 280.")
    slot = await db.get(Slot, row.id)
    if slot is None:
        slot = Slot(broadcast_id=row.id, at=at)
        db.add(slot)
    slot.at, slot.note = at, None
    row.platforms = list(platforms)
    # In one statement: an approval that landed since `row` was read must not be put back on the clock.
    await _move(db, row, OPEN, BroadcastStatus.scheduled)
    return slot


async def _move(db, row: Broadcast, was: tuple, to: BroadcastStatus) -> None:
    moved = await db.execute(update(Broadcast).where(Broadcast.id == row.id, Broadcast.status.in_(was))
                             .values(status=to).execution_options(synchronize_session=False))
    if moved.rowcount != 1:
        await db.rollback()
        raise HTTPException(409, "This post is already on its way.")
    await db.commit()
    await db.refresh(row)


async def clear_slot(db, row: Broadcast) -> None:
    if row.status != BroadcastStatus.scheduled:
        raise HTTPException(409, f"This post is {row.status.value.replace('_', ' ')}, not scheduled.")
    slot = await db.get(Slot, row.id)
    if slot:
        await db.delete(slot)
    await _move(db, row, (BroadcastStatus.scheduled,), BroadcastStatus.pending_approval)


async def adopt(db, content: Content, slug: str, platforms: list[str] | None) -> Broadcast:
    """A composer draft as a broadcast, so it gets the same caps, kill switch and receipts. One each, ever."""
    key = f"content:{content.id}"
    row = (await db.execute(select(Broadcast).where(Broadcast.idempotency_key == key))).scalar_one_or_none()
    if row is None:
        if content.status == ContentStatus.posted:      # sent before broadcasts carried these; no row to stop a repeat
            raise HTTPException(409, "This post is already posted.")
        row = Broadcast(idempotency_key=key, project_slug=slug, kind="content", source="composer", title=None,
                        body=content.body or content.title, media_url=content.media_url, content_type=content.content_type.value,
                        platforms=platforms or content.platforms, mode="approve-first")
        db.add(row)
        await db.flush()
    elif row.status == BroadcastStatus.failed:     # nothing went out, so trying again is safe
        row.status = BroadcastStatus.pending_approval
    if platforms and row.status in OPEN:
        row.platforms = platforms
    return row


async def run_due(db, dispatch) -> dict:
    """Every minute. `dispatch` is the one guarded door in broadcast.py."""
    now, sent, held, missed = datetime.now(timezone.utc), [], [], []
    due = (await db.execute(
        select(Broadcast, Slot).join(Slot, Slot.broadcast_id == Broadcast.id)
        .where(Broadcast.status == BroadcastStatus.scheduled, Slot.at <= now).order_by(Slot.at)
    )).all()
    for row, slot in due:
        row_id = str(row.id)
        # A move, cancellation or approval can land after the sweep loads its
        # candidates. Lock the broadcast only if this exact appointment survives.
        unchanged = await db.execute(
            update(Broadcast).where(
                Broadcast.id == row.id,
                Broadcast.status == BroadcastStatus.scheduled,
                select(Slot.broadcast_id).where(
                    Slot.broadcast_id == row.id, Slot.at == slot.at,
                ).exists(),
            ).values(status=BroadcastStatus.scheduled).execution_options(synchronize_session=False)
        )
        if unchanged.rowcount != 1:
            await db.commit()
            continue
        if catalog.utc(slot.at) < now - LATE:
            row.status = BroadcastStatus.pending_approval
            slot.note = f"Missed its time. {slot.note or 'The scheduler was not running.'}"
            await db.commit()
            missed.append(row_id)
            continue
        try:
            await dispatch(row, db)
            sent.append(row_id)
        except HTTPException as e:                  # cap or kill switch: keep trying until it is too late
            slot.note = str(e.detail)
            await db.commit()
            held.append(row_id)
    catalog.VAR.mkdir(exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=catalog.VAR, delete=False) as tmp:
        json.dump({"checked_at": now.isoformat()}, tmp)
    Path(tmp.name).replace(catalog.VAR / "scheduler.json")
    return {"sent": sent, "held": held, "missed": missed}


def day_times(strategy: dict, taken: list[datetime], day, now: datetime, want: int = 4) -> list[dict]:
    """The best free hours on one day, three hours apart, best first."""
    out = []
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    for h, score in sorted(((int(h), v) for h, v in (strategy.get("hours") or {}).items()), key=lambda x: -x[1]):
        at = start + timedelta(hours=h, minutes=10)
        if at > now + timedelta(minutes=30) and all(abs(at - t) >= timedelta(hours=3) for t in [*taken, *(catalog.utc(o["at"]) for o in out)]):
            out.append({"at": at.isoformat(), "score": score})
    return out[:want]


def open_times(strategy: dict, taken: list[datetime], now: datetime, days: int = 7) -> list[dict]:
    """The best free hour on each of the next days, three hours clear of anything already planned."""
    hours = {int(h): v for h, v in (strategy.get("hours") or {}).items()}
    out = []
    for d in range(days + 1):
        day = (now + timedelta(days=d)).replace(hour=0, minute=0, second=0, microsecond=0)
        free = [(score, at) for h, score in hours.items()
                if (at := day + timedelta(hours=h, minutes=10)) > now + timedelta(minutes=30)
                and all(abs(at - t) >= timedelta(hours=3) for t in taken)]
        if free:
            score, at = max(free)
            out.append({"at": at.isoformat(), "score": score})
    return out[:days]
