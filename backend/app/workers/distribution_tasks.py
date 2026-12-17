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


@celery_app.task(name="app.workers.distribution_tasks.process_due_schedules")
def process_due_schedules():
    """Every minute: hand each due calendar slot to the guarded publisher."""
    async def _run():
        from app.api.v1.broadcast import _dispatch
        from app.database import AsyncSessionLocal
        from app.services.calendar import run_due
        async with AsyncSessionLocal() as db:
            return await run_due(db, _dispatch)

    return _run_async(_run())
