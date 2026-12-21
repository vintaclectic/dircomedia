#!/usr/bin/env python3
"""
autopilot.py — posts one checked DirHaven feature to X at the hour the data favours.

Vinta 2026-12-16: "rearm the auto poster to intelligently post at times the analysis deems
most fitting and profitable", steered by a nightly analysis. Replaces drip.py + learn.py,
which approved any journal note (it tweeted "DECISION: verify-theme-conversion…" on Nov 17),
read 6 of 57 past tweets, and linked DirHaven to an old address.

  autopilot.py tick               cron, every 10 min: plan the next post, send it when due
  autopilot.py learn              nightly: X results + DirHaven visits -> strategy.json
  autopilot.py plan               show what goes next and why; changes nothing
  autopilot.py tune '{"favour":["search"],"avoid":["privacy"],"hours":[13,20],"per_day":1}'
                                  how the analysis card steers it; '{}' clears
  autopilot.py on | off

What it may send (see `eligible`): X only, configured projects, never a held draft, never adult,
torrent or emulator copy, never a repair note. Old drafts need a "checked" mark; new ones
wait a day on the approval desk first, so there is always time to veto. DirHaven
also replenishes its own drafts from checked brand facts; no nightly approval is needed.
"""
import asyncio, fcntl, json, math, random, re, sys, urllib.error, urllib.request, uuid
from collections import Counter
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from app.services.draft_triage import clean_copy, internal_reason, same_post  # noqa: E402

VAR = HERE / "var"
SITES = {
    "dirhaven_app": "https://dirhaven.com",
    "dirhaven": "https://dirhaven.com",
    "dirmegle": "https://dirmegle.com",
}
PROJECTS = set(SITES)
DIRHAVEN_PROJECTS = {"dirhaven_app", "dirhaven"}
FACT_SOURCE = "autopilot-facts"
FACT_BUFFER = 3
NEW_WAIT = timedelta(hours=24)
NEW_MAX_AGE = timedelta(days=14)
HOURS = range(12, 24)                 # UTC: 7am to 6pm New York
MAX_PER_DAY = 1
X_LIMIT = 280

# Not a judgement on the features: X limits accounts for this copy, and this is the only account.
SENSITIVE = re.compile(r"nsfw|adult|porn|18\+|\bsex|torrent|magnet|\bdht\b|swarm|debrid|seedbox|\broms?\b|emulator|\bdemu\b|nintendo|season \d|episode|\bgod[- ]?tier\b|\$\d|% off|free days|offer ends", re.I)
REPAIR = re.compile(r"\bfix(?:ed|es)?\b|\bbroken\b|\bbug|\bleak|\boutage|\bcrash|\bwas down\b|\berrors?\b|password|no longer|\bback\b(?! to)|again\b|security", re.I)
NAMES = re.compile(r"\b(?:dirhaven|dirflix|dirrm|dirmegle)\b", re.I)
OFFSITE = re.compile(r"https?://(?!(?:app\.)?dirhaven\.com|dirmegle\.com)|vintinuum\.com|github", re.I)
THEMES = [(n, re.compile(p, re.I)) for n, p in [
    ("watch", r"watch|film|movie|play|subtitle|stream|video"), ("search", r"search|find|typo|newest|discover"),
    ("collect", r"export|download|watchlist|save|playlist|archive"), ("earn", r"karma|earn|bounty|pays? you"),
    ("trust", r"privacy|private|track|robots|opt out|opt-in")]]


def load(name, default):
    try:
        return json.loads((VAR / name).read_text())
    except (OSError, ValueError):
        return default


def save(name, value):
    VAR.mkdir(exist_ok=True)
    tmp = VAR / (name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, default=str))
    tmp.replace(VAR / name)


def utc(value):
    d = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def theme_of(text):
    matches = [n for n, p in THEMES if p.search(text or "")]
    # Saving finds or watchlists is collection, not search/watch merely because
    # those words appear in the object of the action.
    return "collect" if "collect" in matches else next(iter(matches), "other")


def campaign_of(draft_id, when):
    return f"x-{when:%m%d}-{str(draft_id).replace('-', '')[:6]}"


def compose(body, draft_id, when, project_slug):
    """The exact post, or None if it cannot fit whole. Copy is never cut mid-sentence."""
    site = SITES[project_slug]
    text = re.sub(r"\s*(?:Live (?:now )?(?:at|on) )?(?:https?://)?(?:app\.)?(?:dirhaven|dirmegle)\.com\S*\s*$", "", clean_copy(body)).strip()
    link = f"{site}/?utm_source=x&utm_campaign={campaign_of(draft_id, when)}"
    room = X_LIMIT - len(link) - 2
    if len(text) > room:
        kept = ""
        for part in re.split(r"(?<=[.!?])\s+", text):
            if len(kept) + len(part) + 1 > room:
                break
            kept = f"{kept} {part}".strip()
        text = kept
    return f"{text}\n\n{link}" if len(text) >= 40 else None


def eligible(row, now, posted):
    """(ok, reason). `row` needs source, status, project_slug, title, body, results, created_at."""
    desk = (row.results or {}).get("desk") or {}
    body = clean_copy(row.body)
    if row.status != "pending_approval":
        return False, "not waiting"
    if row.source != "worklog-tap" and not (row.source == FACT_SOURCE and row.project_slug in DIRHAVEN_PROJECTS):
        return False, "owner or held draft"
    if row.project_slug not in PROJECTS or row.title:
        return False, "not a DirHaven post"
    if desk.get("shelf") == "rest":
        return False, "not shortlisted"
    if desk.get("shelf") == "pick":
        if not desk.get("checked"):
            return False, "older claim nobody has re-checked"
    else:
        age = now - utc(row.created_at)
        if age < NEW_WAIT:
            return False, "still in its day of review"
        if age > NEW_MAX_AGE:
            return False, "too old"
        if REPAIR.search(body):
            return False, "repair note"
    for why, bad in (("internal note", internal_reason(body)), ("sensitive for X", SENSITIVE.search(body)),
                     ("links elsewhere", OFFSITE.search(body)), ("does not name the product", not NAMES.search(body))):
        if bad:
            return False, why
    if any(same_post(body, p) for p in posted):
        return False, "already said"
    if not compose(body, "000000", now, row.project_slug):
        return False, "too long for X"
    return True, ""


def fact_candidates(rows, facts, now, attempted=()):
    """Independent supply from the checked brand facts; never release an owner's hold.

    Pending/held/vetoed/shelved twins remain excluded, even if old. Published copy has
    a 120-day cooldown. No model invents or paraphrases claims to evade that boundary.
    """
    active = [r for r in rows if r.project_slug in DIRHAVEN_PROJECTS]
    waiting = sum(r.source == FACT_SOURCE and r.status == "pending_approval"
                  and str(r.id) not in attempted
                  and eligible(r, now, [])[1] in ("", "still in its day of review") for r in active)
    blockers = [r.body for r in active if r.status not in ("posted", "partial", "failed")
                or utc(r.updated_at or r.created_at) > now - timedelta(days=120)]
    out = []
    for fact in facts:
        if len(out) >= max(0, FACT_BUFFER - waiting):
            break
        text = fact.strip().rstrip(".") + "."
        if not re.search(r"\bDirHaven\b", text, re.I):
            text = "DirHaven: " + text
        candidate = SimpleNamespace(source=FACT_SOURCE, status="pending_approval", project_slug="dirhaven_app",
                                    title=None, body=text, results={}, created_at=now - NEW_WAIT)
        if eligible(candidate, now, blockers)[0]:
            out.append(text)
            blockers.append(text)
    return out


async def replenish(db, rows, now, attempted=()):
    from app.models.broadcast import Broadcast, BroadcastStatus
    from app.services.content_engine.brand_voice import load_brand_voice
    facts = load_brand_voice("dirhaven_app").facts
    created = []
    for text in fact_candidates(rows, facts, now, attempted):
        draft = Broadcast(id=uuid.uuid4(), project_slug="dirhaven_app", source=FACT_SOURCE,
                          kind="content", title=None, body=text, platforms=["twitter"], mode="auto",
                          content_type="text", status=BroadcastStatus.pending_approval,
                          created_at=now, updated_at=now,
                          results={"autopilot": {"basis": "brand_configs/dirhaven_app.yaml:facts",
                                                  "created_at": now.isoformat(), "review_hours": 24}})
        db.add(draft)
        created.append(draft)
    if created:
        await db.commit()
        rows.extend(created)
    return len(created)


def reward(m):
    """Clicks are worth far more than views: a view earns nothing, a click can become a member."""
    return math.log1p(m.get("impression_count") or 0) + 2 * math.log1p(m.get("clicks") or 0) \
        + 2 * math.log1p(m.get("visits") or 0) + 4 * (m.get("signups") or 0)


def build_strategy(tweets, site_hours, guidance, recent):
    """Pure. tweets: [{project, body, created_at, impression_count, clicks, visits}]."""
    by_project = {}
    for t in tweets:
        by_project.setdefault(t["project"], []).append(reward(t))
    mean = {p: sum(v) / len(v) for p, v in by_project.items()}
    # Compare each post with its own project, so one popular subject cannot pass for a good hour.
    left = [(utc(t["created_at"]).hour, reward(t) - mean[t["project"]]) for t in tweets if t.get("created_at")]
    total = sum(site_hours.values()) or 1
    hours = {}
    for h in HOURS:
        near = [r for hh, r in left if min((hh - h) % 24, (h - hh) % 24) <= 1]
        x = sum(near) / (len(near) + 8)                     # shrink: few posts, little say
        visits = sum(site_hours.get((h + d) % 24, 0) for d in (-1, 0, 1)) / 3
        hours[h] = round((visits * 24 / total - 1 if site_hours else 0) + x, 3)
    ours = [t for t in tweets if t["project"] in DIRHAVEN_PROJECTS]
    base = sum(map(reward, ours)) / len(ours) if ours else 0
    themes = {}
    for name in [n for n, _ in THEMES] + ["other"]:
        rs = [reward(t) - base for t in ours if theme_of(t["body"]) == name]
        themes[name] = round(sum(rs) / (len(rs) + 4), 3)
    per_day, why = 1, "one a day while there is little evidence"
    last = recent[-10:]
    if len(last) >= 10:
        people = sum((t.get("clicks") or 0) + (t.get("visits") or 0) for t in last)
        if people >= 40:
            per_day, why = min(2, MAX_PER_DAY), "recent posts are bringing people in"
        elif people == 0:
            per_day, why = 0.5, "last 10 posts brought nobody, so slowing down"
    if guidance.get("per_day"):
        per_day, why = min(MAX_PER_DAY, max(0.25, float(guidance["per_day"]))), "set by the analysis card"
    return {"hours": hours, "themes": themes, "per_day": per_day, "why": why}


def choose_time(now, last, strategy, guidance, rng):
    """Best hour inside the first 24h the gap allows, with some noise so it keeps learning."""
    gap = timedelta(hours=24 / (strategy.get("per_day") or 1) - 4)
    start = max(now + timedelta(minutes=20), last + gap if last else now)
    allowed = {int(h) for h in guidance.get("hours", []) if int(h) in HOURS} or set(HOURS)
    score = {int(h): v for h, v in (strategy.get("hours") or {}).items()}
    options = []
    for i in range(25):
        at = (start + timedelta(hours=i)).replace(minute=rng.randrange(4, 50), second=0, microsecond=0)
        if at >= start and at.hour in allowed:
            options.append((score.get(at.hour, 0) + rng.gauss(0, 0.25), at))
    return max(options)[1] if options else None


def choose_draft(rows, strategy, guidance, last_theme, now, rng):
    def value(r):
        t = theme_of(r.body)
        return ((strategy.get("themes") or {}).get(t, 0) + (1.5 if t in guidance.get("favour", []) else 0)
                - (3 if t in guidance.get("avoid", []) else 0) - (0.8 if t == last_theme else 0)
                + (0.5 if ((r.results or {}).get("desk") or {}).get("shelf") == "pick" else 0)
                - 0.03 * (now - utc(r.created_at)).days + rng.gauss(0, 0.2))
    return max(rows, key=value) if rows else None


# ── I/O ─────────────────────────────────────────────────────────────────────
def tweet_of(row):
    return ((((row.results or {}).get("twitter") or {}) if isinstance(row.results, dict) else {}).get("data") or {})


async def rows_of(db):
    from sqlalchemy import select
    from app.models.broadcast import Broadcast
    return (await db.execute(select(Broadcast).order_by(Broadcast.created_at))).scalars().all()


def site_up(project_slug):
    site = SITES[project_slug]
    paths = ("/",) if project_slug == "dirmegle" else ("/", "/api/health")
    for path in paths:
        try:
            with urllib.request.urlopen(urllib.request.Request(site + path, headers={"User-Agent": "autopilot"}), timeout=20) as r:
                if r.status != 200:
                    return False
        except (urllib.error.URLError, OSError):
            return False
    return True


def approve(draft_id):
    """Through the owner API, so the kill switch and daily cap still apply."""
    from app.config import settings
    req = urllib.request.Request(f"http://127.0.0.1:8000/api/v1/broadcast/{draft_id}/approve", method="POST",
                                 headers={"X-Owner-Token": settings.owner_api_token})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


async def tick(dry=False):
    from app.database import AsyncSessionLocal
    state, strategy, guidance = load("state.json", {}), load("strategy.json", {}), load("guidance.json", {})
    if not state.get("on") and not dry:
        return "off"
    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        rows = await rows_of(db)
        attempted = {h["id"] for h in state.get("history", [])}
        replenished = await replenish(db, rows, now, attempted) if not dry else 0
        by_id = {str(r.id): r for r in rows}
        sent = [by_id[h["id"]] for h in state.get("history", []) if h["id"] in by_id]
        if len(sent) >= 2 and all(r.status == "failed" for r in sent[-2:]) and not dry:
            state.update(on=False, next=None, alert="Turned itself off: the last two posts failed.")
            save("state.json", state)
            return state["alert"]
        live = [r for r in rows if tweet_of(r).get("id")]
        last = max((utc(r.updated_at or r.created_at) for r in live), default=None)
        if state.get("history"):                              # counts a post X has not confirmed yet
            last = max(filter(None, (last, utc(state["history"][-1]["at"]))))
        posted = [r.body for r in live if utc(r.created_at) > now - timedelta(days=120)]
        ready = [r for r in rows if str(r.id) not in attempted and eligible(r, now, posted)[0]]
        excluded = dict(Counter(eligible(r, now, posted)[1] for r in rows
                                if r.project_slug in DIRHAVEN_PROJECTS and r.status == "pending_approval"
                                and not eligible(r, now, posted)[0]))
        if not dry:
            state.update(ready=len(ready), excluded=excluded, replenished=replenished)
        plan = state.get("next") or {}
        row = next((r for r in ready if str(r.id) == plan.get("id")), None)
        late = plan.get("at") and now > utc(plan["at"]) + timedelta(hours=2)
        if row is None or late or (plan.get("tuned") != guidance.get("at")):
            rng = random.Random(f"{now:%Y%m%d%H}{len(rows)}")
            last_theme = theme_of(live and max(live, key=lambda r: utc(r.updated_at or r.created_at)).body)
            row, at = choose_draft(ready, strategy, guidance, last_theme, now, rng), choose_time(now, last, strategy, guidance, rng)
            plan = {"id": str(row.id), "at": at.isoformat(), "theme": theme_of(row.body), "project": row.project_slug,
                    "text": compose(row.body, row.id, at, row.project_slug),
                    "tuned": guidance.get("at"), "basis": {"strategy_updated": strategy.get("updated"),
                    "hour_score": (strategy.get("hours") or {}).get(str(at.hour), (strategy.get("hours") or {}).get(at.hour, 0)),
                    "theme_score": (strategy.get("themes") or {}).get(theme_of(row.body), 0),
                    "source": row.source}} if row and at else None
            if not dry:
                state.update(next=plan, ready=len(ready), alert=None if plan else ("Automatic drafts are in their 24-hour veto window; no approval needed."
                             if excluded.get("still in its day of review") else
                             "No eligible unused facts or drafts. Add verified brand facts; held and vetoed copy stays held."))
                save("state.json", state)
            return {"planned": plan, "ready": len(ready), "replenished": replenished, "excluded": excluded}
        if now < utc(plan["at"]):
            if not dry:
                save("state.json", state)
            return {"waiting": plan, "ready": len(ready)}
        if dry:
            return {"due": plan}
        if not site_up(row.project_slug):
            state["alert"] = f"Post held: {row.project_slug} did not answer."
            save("state.json", state)
            return state["alert"]
        # Record first. If anything below dies, the worst case is a skipped post, never a double.
        state.setdefault("history", []).append({k: plan[k] for k in ("id", "at", "theme")} | {"at": now.isoformat(), "campaign": campaign_of(row.id, utc(plan["at"]))})
        state["history"], state["next"], state["alert"] = state["history"][-200:], None, None
        save("state.json", state)
        row.body, row.platforms, row.mode = plan["text"], ["twitter"], "auto"
        await db.commit()
    try:
        return {"sent": approve(plan["id"])["status"], "text": plan["text"]}
    except (urllib.error.URLError, OSError) as e:
        state["alert"] = f"Post not sent: DirCoMedia refused it ({getattr(e, 'code', e)})."
        save("state.json", state)
        return state["alert"]


async def learn():
    from app.database import AsyncSessionLocal
    from app.services.distribution.platforms.twitter import TwitterClient
    state, guidance, site = load("state.json", {}), load("guidance.json", {}), load("site_signal.json", {})
    old, cache = load("strategy.json", {}), load("tweets.json", {})
    async with AsyncSessionLocal() as db:
        rows = [r for r in await rows_of(db) if tweet_of(r).get("id")]
    cut = datetime.now(timezone.utc) - timedelta(days=30)
    # X reports clicks for 30 days only; older posts have settled, so they are read once.
    want = [str(tweet_of(r)["id"]) for r in rows if utc(r.created_at) > cut or str(tweet_of(r)["id"]) not in cache]
    if want:
        for k, v in (await (await TwitterClient.from_vault()).tweet_metrics(want)).items():
            v["clicks"] = max(v.get("clicks") or 0, (cache.get(k) or {}).get("clicks") or 0)
            cache[k] = v
        save("tweets.json", cache)
    visits, campaign = site.get("campaigns", {}), {h["id"]: h["campaign"] for h in state.get("history", [])}
    tweets = [dict(cache[tid], project=(r.project_slug or "").lower(), body=r.body, id=str(r.id), visits=visits.get(campaign.get(str(r.id)), 0))
              for r in rows if (tid := str(tweet_of(r)["id"])) in cache]
    auto = [t for t in tweets if t["id"] in campaign]
    s = build_strategy(tweets, {int(k): v for k, v in site.get("hours", {}).items()}, guidance, auto)
    s["updated"] = datetime.now(timezone.utc).isoformat()
    save("strategy.json", s)
    best = sorted(s["hours"], key=s["hours"].get, reverse=True)[:3]
    was = sorted(old.get("hours", {}), key=(old.get("hours") or {}).get, reverse=True)[:3]
    report = {"posts_measured": len(tweets), "auto_posts": len(auto), "views": sum(t["impression_count"] or 0 for t in auto),
              "clicks": sum(t.get("clicks") or 0 for t in auto), "visits": sum(t["visits"] for t in auto), "signups_from_x": site.get("signups_x", 0),
              "best_hours_utc": best, "was": [int(h) for h in was], "best_theme": max(s["themes"], key=s["themes"].get),
              "per_day": s["per_day"], "why": s["why"], "ready": state.get("ready"), "on": bool(state.get("on")),
              "alert": state.get("alert") or ("Fewer than 3 posts ready." if state.get("ready") is not None and state["ready"] < 3 else None),
              "site_data": site.get("updated"), "excluded": state.get("excluded", {}),
              "next": state.get("next")}
    save("report.json", report)
    return report


def main(argv):
    cmd = argv[0] if argv else "plan"
    VAR.mkdir(exist_ok=True)
    with open(VAR / "lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return "busy"
        if cmd in ("on", "off"):
            return save("state.json", load("state.json", {}) | {"on": cmd == "on", "next": None}) or cmd
        if cmd == "tune":
            new = json.loads(argv[1])
            unknown = set(new) - {"favour", "avoid", "hours", "per_day", "note"}
            if unknown:
                raise SystemExit(f"unknown: {sorted(unknown)}")
            save("guidance.json", new | {"at": datetime.now(timezone.utc).isoformat()})
            return "tuned; next plan uses it"
        if cmd == "learn":
            return asyncio.run(learn())
        if cmd in ("tick", "plan"):
            return asyncio.run(tick(dry=cmd == "plan"))
    raise SystemExit(__doc__)


if __name__ == "__main__":
    print(datetime.now(timezone.utc).strftime("%F %T"), json.dumps(main(sys.argv[1:]), default=str, ensure_ascii=False))
