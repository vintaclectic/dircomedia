"""
Broadcast fan-out worker — council decree 2026-07-04, Phase 1.

Takes an approved Broadcast row, posts to every platform on it via the
DistributionScheduler (per-project brand slug preserved), records per-platform
results, and — if configured — reports status back to the brain
(BRAIN_WEBHOOK_URL) so Vintinuum knows what landed.
"""
import asyncio

from app.workers.celery_app import celery_app


def _run_async(coro):
    """Run a coroutine from a sync Celery task.

    asyncio.get_event_loop() RAISES on Python 3.12 in a thread with no current
    loop, which is where Celery's prefork pool runs tasks: every approved
    broadcast failed with "There is no current event loop in thread
    'MainThread'" and sat at status=approved (68 rows, 2026-11-14). asyncio.run()
    gives each task its own loop; the pooled async engine is disposed at the end
    so no connection outlives the loop it was opened on.
    """
    async def _wrapped():
        from app.database import engine
        try:
            return await coro
        finally:
            await engine.dispose()
    return asyncio.run(_wrapped())


@celery_app.task(bind=True, name="app.workers.broadcast_tasks.broadcast_fanout", max_retries=2)
def broadcast_fanout_task(self, broadcast_id: str):
    async def _run():
        import uuid
        from sqlalchemy import select, update

        from app.config import settings
        from app.database import AsyncSessionLocal
        from app.models.broadcast import Broadcast, BroadcastStatus
        from app.services.distribution.scheduler import DistributionScheduler

        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Broadcast).where(Broadcast.id == uuid.UUID(broadcast_id))
            )
            broadcast = result.scalar_one_or_none()
            if not broadcast:
                return {"error": "Broadcast not found"}

            # Idempotent fan-out: only an APPROVED row posts. A redelivered or
            # duplicate task (celery retry ETA held across a worker restart, a
            # manual re-dispatch) must never post the same copy twice.
            if broadcast.status != BroadcastStatus.approved:
                return {"skipped": broadcast.status.value}

            # Reserve delivery before network I/O. Two workers may both have
            # loaded an approved row if the broker redelivered a message.
            claimed = await db.execute(update(Broadcast).where(
                Broadcast.id == broadcast.id, Broadcast.status == BroadcastStatus.approved,
            ).values(status=BroadcastStatus.posting))
            if claimed.rowcount != 1:
                return {"skipped": "already claimed"}

            # Hard gate even at the worker: the kill switch stops in-flight work.
            if settings.broadcast_kill_switch:
                broadcast.status = BroadcastStatus.failed
                broadcast.error = "Kill switch engaged at fan-out time."
                await db.commit()
                return {"error": "kill_switch"}

            await db.commit()

            text = "\n\n".join(p for p in [broadcast.title, broadcast.body] if p).strip()

            # ── REDDIT ACCOUNT-SAFETY GUARD (Vinta 2026-07-18, "approval-only") ──
            # Reddit bans accounts that auto-blast promos to subs they don't own.
            # Only let Reddit fan out when the target sub is on the owned allowlist
            # (REDDIT_AUTO_SUBREDDITS). Empty allowlist = Reddit is held out of the
            # auto path entirely; it posts only via an explicit owner approval flow.
            platforms = list(broadcast.platforms or [])
            reddit_skipped = False
            reddit_targets: list[str] = []
            if "reddit" in platforms:
                allow = [s.strip().lower() for s in (settings.reddit_auto_subreddits or "").split(",") if s.strip()]
                # `Broadcast` carries no reddit_subreddit column today, so this is
                # "" on every real row. It stays as the hook for a per-broadcast
                # target, and such a target must still be ON the owned allowlist —
                # approval can choose AMONG owned subs, never outside them.
                target = (getattr(broadcast, "reddit_subreddit", None) or "").strip().lower()
                if not allow or (target and target not in allow):
                    platforms = [p for p in platforms if p != "reddit"]
                    reddit_skipped = True
                else:
                    # ── THE DESTINATION IS THE ALLOWLIST (task MWNMNT9) ───────
                    # REDDIT_AUTO_SUBREDDITS is documented in config.py as
                    # "owned subs only" — it is a LIST OF PLACES TO POST, not a
                    # boolean. Before this, it was read only for emptiness and
                    # `subreddits=` was never passed, so the scheduler reached its
                    # (now removed) hardcoded fallback and submitted to
                    # r/artificial + r/singularity — subs Vinta does not own.
                    # Forwarding it is what makes "set an owned sub to enable
                    # auto-post" actually mean what it says.
                    reddit_targets = [target] if target else allow

            scheduler = DistributionScheduler()
            results = await scheduler.post(
                platforms=platforms,
                body=text,
                media_url=broadcast.media_url,
                content_type=broadcast.content_type,
                project_slug=broadcast.project_slug,
                # Explicit, owner-allowlisted destination. Never omitted: the
                # scheduler now refuses Reddit outright rather than guess a sub.
                subreddits=reddit_targets,
                # YouTube needs the title UNFLATTENED — `text` merges title and
                # body for feed platforms, but the SEO engine wants the topic
                # on its own to optimise the search phrase against.
                title=broadcast.title,
            )
            if reddit_skipped:
                results["reddit"] = {
                    "error": "held: approval-only (no owned subreddit allowlisted). "
                    "Set REDDIT_AUTO_SUBREDDITS to an owned sub to enable auto-post."
                }

            succeeded = [p for p, r in results.items() if "error" not in r]
            failed = [p for p, r in results.items() if "error" in r]

            broadcast.results = results
            if succeeded and not failed:
                broadcast.status = BroadcastStatus.posted
            elif succeeded:
                broadcast.status = BroadcastStatus.partial
            else:
                broadcast.status = BroadcastStatus.failed
                broadcast.error = "; ".join(f"{p}: {results[p].get('error')}" for p in failed)[:2000]
            if (broadcast.idempotency_key or "").startswith("content:"):
                from app.models.content import Content, ContentStatus
                source = await db.get(Content, uuid.UUID(broadcast.idempotency_key.split(":", 1)[1]))
                if source:
                    source.status = ContentStatus.posted if succeeded else ContentStatus.failed
            await db.commit()

            # Status callback to the brain (best-effort, never blocks the result).
            if settings.brain_webhook_url:
                try:
                    import httpx
                    headers = {}
                    if settings.brain_webhook_token:
                        headers["Authorization"] = f"Bearer {settings.brain_webhook_token}"
                    async with httpx.AsyncClient(timeout=10) as client:
                        await client.post(
                            settings.brain_webhook_url,
                            json={
                                "event": "broadcast.status",
                                "broadcast_id": str(broadcast.id),
                                "project": broadcast.project_slug,
                                "status": broadcast.status.value,
                                "results": results,
                            },
                            headers=headers,
                        )
                except Exception:
                    pass  # webhook failure must never fail the broadcast

            return {"status": broadcast.status.value, "results": results}

    try:
        return _run_async(_run())
    except Exception as exc:
        raise self.retry(exc=exc, countdown=120)
