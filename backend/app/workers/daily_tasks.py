from app.workers.celery_app import celery_app
from app.workers.distribution_tasks import _run_async


@celery_app.task(name="app.workers.daily_tasks.daily_review", acks_late=False)
def daily_review(remake: bool = False):
    async def _run():
        from app.database import AsyncSessionLocal
        from app.services import daily
        async with AsyncSessionLocal() as db:
            return await daily.run(db, remake)

    return _run_async(_run())
