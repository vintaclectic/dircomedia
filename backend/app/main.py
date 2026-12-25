from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware

from app.database import engine, Base
from app.config import settings
from app.schema_sync import add_missing_columns
# Import every model module before create_all so the metadata is complete —
# a model that isn't imported is a table that never gets created.
from app.models import credential as _credential_models  # noqa: F401
from app.core.auth import require_owner
from app.api.v1 import content, video, distribution, analytics, projects, settings as settings_api, broadcast, oauth, library, daily


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(add_missing_columns)

    # ── OAuth redirect-URI sanity check (2026-09-25) ──
    # A redirect URI that names a path the app does not serve is invisible at
    # runtime and surfaces only as a provider-side HTTP 401 that reads like bad
    # credentials. It cost hours once; it now announces itself at boot.
    try:
        import logging
        from app.services.oauth.redirects import (
            route_mismatch, redirect_uri_drift, canonical_redirect_uri,
        )
        log = logging.getLogger("dircomedia.oauth")
        problem = route_mismatch(app)
        if problem:
            log.error("OAUTH CALLBACK MOUNT PROBLEM: %s", problem)
        for _platform in ("reddit",):
            drift = redirect_uri_drift(_platform, app=app)
            if drift:
                log.warning("OAUTH REDIRECT DRIFT [%s]: %s", _platform, drift)
            else:
                log.info(
                    "OAuth redirect URI [%s] = %s",
                    _platform, canonical_redirect_uri(_platform, app=app),
                )
    except Exception as exc:  # never block boot on a diagnostic
        import logging
        logging.getLogger("dircomedia.oauth").warning(
            "OAuth redirect check skipped: %s", exc.__class__.__name__
        )

    yield


app = FastAPI(title="DirCo Media OS", version="1.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── OWNER-ONLY: every route requires the owner token (Phase 0 lockdown). ──
OWNER = [Depends(require_owner)]

app.include_router(projects.router, prefix="/api/v1/projects", tags=["projects"], dependencies=OWNER)
app.include_router(content.router, prefix="/api/v1/content", tags=["content"], dependencies=OWNER)
app.include_router(video.router, prefix="/api/v1/video", tags=["video"], dependencies=OWNER)
app.include_router(distribution.router, prefix="/api/v1/distribution", tags=["distribution"], dependencies=OWNER)
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["analytics"], dependencies=OWNER)
app.include_router(library.router, prefix="/api/v1/library", tags=["library"], dependencies=OWNER)
app.include_router(daily.router, prefix="/api/v1/daily", tags=["daily"], dependencies=OWNER)
app.include_router(settings_api.router, prefix="/api/v1/settings", tags=["settings"], dependencies=OWNER)
app.include_router(broadcast.router, prefix="/api/v1/broadcast", tags=["broadcast"], dependencies=OWNER)
app.include_router(oauth.router, prefix="/api/v1/oauth", tags=["oauth"], dependencies=OWNER)

# ── OAuth callbacks: the ONE unguarded surface, and deliberately so. ──
# The provider redirects Vinta's BROWSER here; that request cannot carry the
# owner Bearer token. Authentication is the single-use, platform-bound, 10-minute
# `state` token minted by the owner-authenticated /start call and burned on
# first use — see app/api/v1/oauth.py for the full rationale.
app.include_router(oauth.public_router, prefix="/api/v1/oauth", tags=["oauth-callback"])


@app.get("/health")
async def health():
    return {"status": "ok"}
