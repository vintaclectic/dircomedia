import re
import time

import httpx
from app.config import settings


class RedditClient:
    """Reddit publisher using a connected wizard grant or configured environment credentials."""

    BASE_URL = "https://oauth.reddit.com"
    AUTH_URL = "https://www.reddit.com/api/v1/access_token"

    def __init__(self):
        self.client_id = settings.reddit_client_id
        self.client_secret = settings.reddit_client_secret
        self.username = settings.reddit_username
        self.password = settings.reddit_password
        self.refresh_token = settings.reddit_refresh_token
        self.user_agent = settings.reddit_user_agent
        self.reddit_redirect_uri_hint = settings.reddit_redirect_uri
        self.credential_source = "env"
        self._access_token: str = ""
        self._token_expiry: float = 0.0  # epoch seconds; 0 = none

    @property
    def configured(self) -> bool:
        has_grant = self.refresh_token or (self.username and self.password)
        return bool(self._access_token or (self.client_id and self.client_secret and has_grant))

    @staticmethod
    def require_publishing_approval() -> None:
        if not settings.reddit_commercial_api_approved:
            raise RuntimeError("Reddit commercial API publishing is awaiting documented approval.")

    @classmethod
    async def from_vault(cls) -> "RedditClient":
        """Use the connected Reddit account when it has a usable grant."""
        from app.database import AsyncSessionLocal
        from app.services.oauth import store

        client = cls()
        async with AsyncSessionLocal() as db:
            row = await store.get_credential(db, "reddit")
            if row is None or row.needs_reconnect:
                return client
            access = await store.get_access_token(db, "reddit")
            refresh = await store.get_refresh_token(db, "reddit")
            if access or refresh:
                client.credential_source = "oauth_wizard"
                # Never renew the wizard's identity with a different account's
                # .env grant. Rebuild from the vault for each dispatch.
                client.username = client.password = ""
                client.refresh_token = refresh or ""
                client._access_token = access or ""
                client._token_expiry = row.expires_at if row.expires_at is not None else float("inf")
        return client

    def _auth_data(self) -> dict:
        """Choose the OAuth grant based on what's configured. Refresh-token
        first (no password), password only as a legacy fallback."""
        if self.refresh_token:
            return {"grant_type": "refresh_token", "refresh_token": self.refresh_token}
        if self.username and self.password:
            return {
                "grant_type": "password",
                "username": self.username,
                "password": self.password,
            }
        raise RuntimeError(
            "Reddit not configured: set REDDIT_REFRESH_TOKEN (preferred — run "
            "scripts/reddit_oauth.py) or REDDIT_USERNAME+REDDIT_PASSWORD (legacy)."
        )

    async def _get_access_token(self) -> str:
        # Reuse the cached token until ~60s before it expires.
        margin = 60 if self.refresh_token else 0
        if self._access_token and time.time() < (self._token_expiry - margin):
            return self._access_token
        grant = self._auth_data()
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                self.AUTH_URL,
                auth=(self.client_id, self.client_secret),
                data=grant,
                headers={"User-Agent": self.user_agent},
            )
            if response.status_code == 401:
                raise RuntimeError(
                    f"Reddit OAuth returned HTTP 401 for the {grant['grant_type']} grant "
                    f"using {self.credential_source} credentials. Verify the connected app and "
                    "authorization before retrying."
                )
            response.raise_for_status()
            body = response.json()
            self._access_token = body["access_token"]
            self._token_expiry = time.time() + int(body.get("expires_in", 3600))
        return self._access_token

    async def _headers(self) -> dict:
        token = await self._get_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "User-Agent": self.user_agent,
            "Content-Type": "application/x-www-form-urlencoded",
        }

    async def submit_post(
        self,
        subreddit: str,
        title: str,
        text: str = None,
        url: str = None,
        flair_id: str = None,
    ) -> dict:
        """Submit a text or link post to a subreddit."""
        self.require_publishing_approval()
        headers = await self._headers()
        payload = {
            "api_type": "json",
            "sr": subreddit,
            "title": title,
            "kind": "link" if url else "self",
            "resubmit": True,
            "nsfw": False,
            "spoiler": False,
        }
        if url:
            payload["url"] = url
        elif text:
            payload["text"] = text
        if flair_id:
            payload["flair_id"] = flair_id

        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{self.BASE_URL}/api/submit",
                headers=headers,
                data=payload,
            )
            response.raise_for_status()
            result = response.json()
            envelope = result.get("json") if isinstance(result, dict) else None
            if not isinstance(envelope, dict):
                raise RuntimeError("Reddit submission unconfirmed: missing JSON receipt. Reconcile before retrying.")
            if envelope.get("errors"):
                # Provider messages may echo submitted text. Report only the
                # error identifiers, e.g. RATELIMIT or SUBREDDIT_NOEXIST.
                codes = [
                    item[0] for item in envelope["errors"]
                    if isinstance(item, list) and item and isinstance(item[0], str)
                    and re.fullmatch(r"[A-Z0-9_]{1,80}", item[0])
                ]
                raise RuntimeError("Reddit rejected the submission: " + (", ".join(codes) or "API error"))
            receipt = envelope.get("data")
            post_id = receipt.get("id") if isinstance(receipt, dict) else None
            if not isinstance(post_id, str) or not re.fullmatch(r"[a-z0-9]+", post_id):
                raise RuntimeError("Reddit submission unconfirmed: missing post ID. Reconcile before retrying.")
            return {"post_id": post_id, "url": receipt.get("url") or f"https://redd.it/{post_id}"}

    async def submit_video(self, subreddit: str, title: str, video_url: str) -> dict:
        return await self.submit_post(subreddit=subreddit, title=title, url=video_url)

    async def search_subreddits(self, query: str, limit: int = 5) -> list[dict]:
        """Search for subreddits matching a query. Returns top matching subreddits."""
        headers = await self._headers()
        params = {
            "q": query,
            "type": "sr",
            "limit": min(limit, 100),
        }
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(
                f"{self.BASE_URL}/subreddits/search",
                headers=headers,
                params=params,
            )
            response.raise_for_status()
            result = response.json()
            data = result.get("data", {})
            children = data.get("children", [])
            subreddits = []
            for item in children:
                sub_data = item.get("data", {})
                subreddits.append({
                    "name": sub_data.get("display_name", ""),
                    "url": f"https://reddit.com/r/{sub_data.get('display_name', '')}",
                    "subscribers": sub_data.get("subscribers", 0),
                    "public_description": sub_data.get("public_description", ""),
                })
            return subreddits[:limit]
