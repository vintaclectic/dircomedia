from datetime import datetime
from typing import Optional

from app.services.distribution.platforms.twitter import TwitterClient
from app.services.distribution.platforms.tiktok import TikTokClient
from app.services.distribution.platforms.instagram import InstagramClient
from app.services.distribution.platforms.reddit import RedditClient
from app.services.distribution.platforms.discord import DiscordClient
from app.services.distribution.platforms.telegram import TelegramClient
from app.services.distribution.platforms.youtube import YouTubeClient
from app.services.distribution.platforms.bluesky import BlueskyClient
from app.services.content_engine.youtube_seo import YouTubeSEO
from app.core.exceptions import DistributionError


class DistributionScheduler:
    def __init__(self):
        self.twitter = TwitterClient()
        self.tiktok = TikTokClient()
        self.instagram = InstagramClient()
        self.discord = DiscordClient()
        self.telegram = TelegramClient()
        self.youtube = YouTubeClient()
        self.bluesky = BlueskyClient()

    async def post(
        self,
        platforms: list[str],
        body: str,
        media_url: Optional[str] = None,
        content_type: str = "text",
        project_slug: str = "",
        subreddits: list[str] = None,
        title: Optional[str] = None,
        thumbnail_url: Optional[str] = None,
        privacy: str = "public",
    ) -> dict[str, dict]:
        """Post content to all specified platforms. Returns results per platform."""
        results = {}

        # Re-bind X to the connection wizard's stored token, if one exists
        # (YH9AE4D, 2026-08-12). Done per-post rather than in __init__ because
        # __init__ is sync and the vault read is async — and because a token
        # refreshed or reconnected after this scheduler was constructed must
        # take effect on the very next post, not on the next process restart.
        # Falls back to the .env client on any failure.
        if "twitter" in platforms:
            self.twitter = await TwitterClient.from_vault()
        if "youtube" in platforms:
            self.youtube = await YouTubeClient.from_vault()

        for platform in platforms:
            try:
                if platform == "twitter":
                    results["twitter"] = await self._post_twitter(body, media_url, content_type)
                elif platform == "tiktok":
                    results["tiktok"] = await self._post_tiktok(body, media_url)
                elif platform == "instagram":
                    results["instagram"] = await self._post_instagram(body, media_url, content_type)
                elif platform == "reddit":
                    if subreddits:
                        RedditClient.require_publishing_approval()
                        self.reddit = await RedditClient.from_vault()
                    results["reddit"] = await self._post_reddit(
                        body, media_url, project_slug, subreddits or [], title=title
                    )
                elif platform == "discord":
                    results["discord"] = await self.discord.post_message(
                        body, media_url=media_url, project_slug=project_slug
                    )
                elif platform == "telegram":
                    results["telegram"] = await self.telegram.post_message(body, media_url=media_url)
                elif platform == "bluesky":
                    results["bluesky"] = await self.bluesky.post_message(body, media_url=media_url)
                elif platform == "youtube":
                    results["youtube"] = await self._post_youtube(
                        body, media_url, content_type, project_slug, title=title
                    )
            except Exception as e:
                results[platform] = {"error": str(e), "status": "failed"}
        return results

    async def _post_twitter(self, text: str, media_url: Optional[str], content_type: str) -> dict:
        if media_url and content_type == "video":
            media_id = await self.twitter.upload_media(media_url, "video/mp4")
            return await self.twitter.post_tweet(text, media_ids=[media_id])
        return await self.twitter.post_tweet(text)

    async def _post_youtube(
        self,
        body: str,
        media_url: Optional[str],
        content_type: str,
        project_slug: str,
        title: Optional[str] = None,
        thumbnail_url: Optional[str] = None,
        privacy: str = "public",
    ) -> dict:
        """Upload to YouTube with AI-generated SEO metadata.

        YouTube is a search engine, so a broadcast's X-shaped copy ("Karma v2
        is live") is close to worthless as a title — nobody searches that. We
        run the body through the SEO engine to get a query-led title, a
        snippet-optimised description, tags and chapters. If the SEO model is
        unavailable the engine degrades to heuristics internally and we still
        publish — discovery is an optimisation, publishing is the job.
        """
        if not media_url or content_type not in ("video", "reel"):
            raise DistributionError("YouTube requires a video", "youtube")

        seo = await YouTubeSEO().generate(
            project_slug=project_slug or "dirco",
            topic=title or body.partition("\n\n")[0][:120] or body[:120],
            body=body,
            # A reel is a Short: <=60s changes title budget and kills chapters.
            duration=60 if content_type == "reel" else None,
        )

        result = await self.youtube.upload_video(
            video_url=media_url,
            title=seo["title"],
            description=seo["description"],
            tags=seo["tags"],
            privacy=privacy,
            thumbnail_url=thumbnail_url,
        )
        result["seo"] = {
            "search_phrase": seo.get("search_phrase"),
            "generated_by": seo.get("generated_by"),
            "title_length": seo.get("title_length"),
            "tag_count": len(seo.get("tags", [])),
            "seo_error": seo.get("seo_error"),
        }
        return result

    async def _post_tiktok(self, caption: str, video_url: Optional[str]) -> dict:
        if not video_url:
            raise DistributionError("TikTok requires a video URL", "tiktok")
        return await self.tiktok.post_video(video_url, caption)

    async def _post_instagram(self, caption: str, media_url: Optional[str], content_type: str) -> dict:
        if not media_url:
            raise DistributionError("Instagram requires media", "instagram")
        if content_type in ("video", "reel"):
            return await self.instagram.post_reel(media_url, caption)
        return await self.instagram.post_image(media_url, caption)

    async def _post_reddit(
        self, text: str, media_url: Optional[str], project_slug: str, subreddits: list[str],
        title: Optional[str] = None,
    ) -> dict:
        # ── FAIL CLOSED ON AN UNNAMED DESTINATION (task MWNMNT9, 2026-11-16) ──
        # THE ACCOUNTS ARE THE ASSET (project law #3). This used to fall back to a
        # hardcoded per-project table of LARGE THIRD-PARTY SUBREDDITS Vinta does
        # not own and does not moderate:
        #       vintinuum   -> ["artificial", "singularity"]
        #       agentis     -> ["artificial", "MachineLearning"]
        #       dirhaven-rp -> ["FiveM", "GrandTheftAutoV"]
        #       (anything else) -> ["test"]
        # MEASURED 2026-11-16: `Broadcast` has NO `reddit_subreddit` column, so
        # broadcast_tasks.py's `getattr(broadcast, "reddit_subreddit", None)` was
        # ALWAYS "" and it never passed `subreddits=` here. Net effect: setting
        # REDDIT_AUTO_SUBREDDITS to an OWNED sub — the exact action that worker's
        # own error message tells you to take — did not post to that sub. It
        # opened this fallback and submitted to r/artificial + r/singularity from
        # Vinta's `vintaclectic` account. That is the unsolicited-promo pattern
        # Reddit bans accounts for, i.e. the fallback was the account risk.
        #
        # A destination is never guessed again. No explicit, owner-allowlisted
        # subreddit => Reddit does not post at all. The caller must say where.
        if not subreddits:
            return {
                "error": "no subreddit named — refusing to guess a destination. "
                "Set REDDIT_AUTO_SUBREDDITS to a subreddit you own/moderate "
                "(it is the destination, not a feature flag), or pass "
                "subreddits=[...] explicitly."
            }

        headline = (title or text.split("\n", 1)[0]).strip()[:300]
        body = text.removeprefix(title + "\n\n") if title else text
        if text == title:
            body = ""
        results = {}
        for sub in dict.fromkeys(subreddits[:2]):
            try:
                if media_url:
                    results[sub] = await self.reddit.submit_video(sub, headline, media_url)
                else:
                    results[sub] = await self.reddit.submit_post(sub, headline, text=body)
            except Exception as exc:
                # Keep receipts for any earlier successful destination. The
                # broadcast worker treats a top-level error as unsuccessful.
                results[sub] = {"error": str(exc)}
                results["error"] = f"Submission to r/{sub} failed: {exc}"
                break
        return results
