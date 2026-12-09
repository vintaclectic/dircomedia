"""Reddit credential selection, approval checks and platform receipts, using mocks."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.distribution.platforms import reddit as reddit_mod


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise AssertionError(
                f"raise_for_status() reached with {self.status_code}; the 401 "
                "branch should have raised a descriptive error first."
            )


class _FakeClient:
    """Stands in for httpx.AsyncClient as an async context manager."""

    def __init__(self, response: _FakeResponse):
        self._response = response

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, *args, **kwargs):
        return self._response


@pytest.fixture
def client(monkeypatch):
    c = reddit_mod.RedditClient()
    # A refresh token keeps _auth_data() on the happy path so the test
    # exercises the 401 handling, not the "not configured" guard.
    c.refresh_token = "fake-refresh-token"
    c.client_id = "fake-id"
    c.client_secret = "fake-secret"
    c._access_token = ""
    c._token_expiry = 0.0
    return c


def _patch_response(monkeypatch, response: _FakeResponse):
    monkeypatch.setattr(
        reddit_mod.httpx, "AsyncClient", lambda *a, **k: _FakeClient(response)
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("use_refresh,grant", [(True, "refresh_token"), (False, "password")])
async def test_401_reports_only_the_grant_actually_attempted(monkeypatch, client, use_refresh, grant):
    client.refresh_token = "sample-refresh" if use_refresh else ""
    client.username = "sample-user"
    client.password = "placeholder-password"  # literal must match git-guard's BENIGN list
    _patch_response(monkeypatch, _FakeResponse(401))
    with pytest.raises(RuntimeError) as exc:
        await client._get_access_token()
    message = str(exc.value)
    assert "HTTP 401" in message and grant in message
    assert "client_credentials" not in message and "sample-" not in message


@pytest.mark.asyncio
async def test_successful_auth_still_caches_token(monkeypatch, client):
    """Guard the happy path: the 401 branch must not shadow real success."""
    _patch_response(
        monkeypatch,
        _FakeResponse(200, {"access_token": "tok-123", "expires_in": 3600}),
    )

    token = await client._get_access_token()

    assert token == "tok-123"
    assert client._access_token == "tok-123"
    assert client._token_expiry > 0


@pytest.mark.asyncio
async def test_cached_token_is_reused_without_network(monkeypatch, client):
    """A still-valid cached token must not trigger another auth round trip."""
    import time

    client._access_token = "cached-tok"
    client._token_expiry = time.time() + 3600

    def _boom(*a, **k):
        raise AssertionError("network hit despite a valid cached token")

    monkeypatch.setattr(reddit_mod.httpx, "AsyncClient", _boom)

    assert await client._get_access_token() == "cached-tok"


@pytest.mark.asyncio
@pytest.mark.parametrize("row,access,refresh,source", [
    (None, None, None, "env"),
    (SimpleNamespace(needs_reconnect=True, expires_at=None), "old", "old-r", "env"),
    (SimpleNamespace(needs_reconnect=False, expires_at=None), "active", None, "oauth_wizard"),
    (SimpleNamespace(needs_reconnect=False, expires_at=1), None, "fresh-r", "oauth_wizard"),
])
async def test_wizard_credentials_and_env_fallback(monkeypatch, row, access, refresh, source):
    from app import database
    from app.services.oauth import store

    @asynccontextmanager
    async def db():
        yield None

    monkeypatch.setattr(database, "AsyncSessionLocal", db)
    monkeypatch.setattr(store, "get_credential", AsyncMock(return_value=row))
    monkeypatch.setattr(store, "get_access_token", AsyncMock(return_value=access))
    monkeypatch.setattr(store, "get_refresh_token", AsyncMock(return_value=refresh))
    monkeypatch.setattr(reddit_mod.settings, "reddit_refresh_token", "env-r")
    resolved = await reddit_mod.RedditClient.from_vault()
    assert resolved.credential_source == source
    if source == "env":
        assert resolved._auth_data()["refresh_token"] == "env-r"
    elif access:
        assert await resolved._get_access_token() == access
    else:
        assert resolved._auth_data() == {"grant_type": "refresh_token", "refresh_token": refresh}


@pytest.mark.asyncio
async def test_both_submission_methods_require_approval_before_auth(monkeypatch, client):
    monkeypatch.setattr(reddit_mod, "settings", SimpleNamespace(reddit_commercial_api_approved=False))
    headers = AsyncMock(side_effect=AssertionError("auth attempted"))
    monkeypatch.setattr(client, "_headers", headers)
    with pytest.raises(RuntimeError, match="approval"):
        await client.submit_post("example", "Question", text="Example.")
    with pytest.raises(RuntimeError, match="approval"):
        await client.submit_video("example", "Question", "https://example.org/video")
    headers.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("envelope,expected", [
    ({"json": {"errors": [["RATELIMIT", "private submission text", "title"]]}}, "RATELIMIT"),
    ({"json": {"errors": [], "data": {}}}, "missing post ID"),
    ({"json": {"errors": [], "data": {"id": "wrong format!"}}}, "missing post ID"),
    ({}, "missing JSON receipt"),
])
async def test_http_200_requires_reddit_receipt(monkeypatch, client, envelope, expected):
    monkeypatch.setattr(reddit_mod, "settings", SimpleNamespace(reddit_commercial_api_approved=True))
    monkeypatch.setattr(client, "_headers", AsyncMock(return_value={}))
    _patch_response(monkeypatch, _FakeResponse(200, envelope))
    with pytest.raises(RuntimeError, match=expected) as exc:
        await client.submit_post("example", "A question", text="Example.")
    assert "private submission text" not in str(exc.value)


@pytest.mark.asyncio
async def test_submit_requests_json_and_returns_provider_id(monkeypatch, client):
    monkeypatch.setattr(reddit_mod, "settings", SimpleNamespace(reddit_commercial_api_approved=True))
    monkeypatch.setattr(client, "_headers", AsyncMock(return_value={}))
    request = _FakeClient(_FakeResponse(200, {"json": {"errors": [], "data": {"id": "abc123"}}}))
    request.post = AsyncMock(wraps=request.post)
    monkeypatch.setattr(reddit_mod.httpx, "AsyncClient", lambda **kwargs: request)
    assert await client.submit_post("example", "A title", text="Body") == {
        "post_id": "abc123", "url": "https://redd.it/abc123"}
    assert request.post.await_args.kwargs["data"]["api_type"] == "json"


@pytest.mark.asyncio
async def test_normal_dispatch_uses_wizard_and_preserves_title_body_and_partial_receipt(monkeypatch):
    from app.services.distribution.scheduler import DistributionScheduler

    monkeypatch.setattr(reddit_mod, "settings", SimpleNamespace(reddit_commercial_api_approved=True))
    submit = AsyncMock(side_effect=[{"post_id": "abc123"}, RuntimeError("RATELIMIT")])
    factory = AsyncMock(return_value=SimpleNamespace(submit_post=submit))
    monkeypatch.setattr(reddit_mod.RedditClient, "from_vault", factory)
    scheduler = DistributionScheduler.__new__(DistributionScheduler)
    results = await scheduler.post(["reddit"], "Title\n\nBody", title="Title", subreddits=["one", "two"])
    factory.assert_awaited_once()
    assert submit.await_args_list[0].args == ("one", "Title")
    assert submit.await_args_list[0].kwargs == {"text": "Body"}
    assert results["reddit"]["one"] == {"post_id": "abc123"}
    assert "RATELIMIT" in results["reddit"]["error"]
