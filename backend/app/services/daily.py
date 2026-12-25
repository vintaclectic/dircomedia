"""The daily review: what shipped, how posts did, what to say next and when.

One brief per New York day, made at 9pm, saved, then sent to the owner's Telegram and inbox.
Numbers and times are computed here. A model writes the copy, and only from the day's public
lines and the product facts in brand_configs; a figure it cannot have read there is thrown out.
Nothing here can post. An idea becomes a draft or a calendar slot only when the owner says so.
"""
import asyncio
import fcntl
import html
import json
import logging
import os
import re
import shutil
import sqlite3
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models.daily import DailyBrief
from app.services import calendar, catalog, llm
from app.services.content_engine.brand_voice import load_brand_voice
from app.services.draft_triage import clean_copy, internal_reason, same_post

log = logging.getLogger("dircomedia.daily")
NY = ZoneInfo("America/New_York")
HOUR = int(os.environ.get("DAILY_REVIEW_HOUR", "21"))
JOURNAL = os.environ.get("VINTINUUM_DB", "/home/vinta/vintinuum-api/vintinuum.db")
ROOT = Path(__file__).resolve().parents[3]
NODE = os.environ.get("NODE_BIN") or shutil.which("node") or "node"
URL = "https://dircomedia.com/council"
FOCUS = ("dirhaven", "dirmegle", "ctb", "vintinuum")      # always get ideas, even on a quiet day
MAX_PROJECTS = 6
MAX_SENDS = 4
CHANNELS = ("telegram", "email")
GOOD = ("success", "done", "complete", "shipped", "pass")
HYPE = re.compile(r"game.?changer|revolutioni[sz]|insane|crushing it|next.level|unleash|supercharge|🚀", re.I)


def window(day: str) -> tuple[datetime, datetime]:
    """A review day runs from 9pm to 9pm, so late work lands in tomorrow's review and is never lost."""
    end = datetime.combine(date.fromisoformat(day), time(HOUR), NY)
    start = datetime.combine(date.fromisoformat(day) - timedelta(days=1), time(HOUR), NY)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def due_day(now: datetime) -> str:
    """The latest day whose 9pm has passed. A missed run is made up as soon as the app is back."""
    local = now.astimezone(NY)
    return (local.date() if local.hour >= HOUR else local.date() - timedelta(days=1)).isoformat()


# ── what happened ───────────────────────────────────────────────────────────
def read_journal(start: datetime, end: datetime, path: str = JOURNAL) -> list[dict]:
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=15)
    try:
        lo, hi = int(start.timestamp()), int(end.timestamp())
        rows = db.execute("select ts, project, result, summary, notes from work_log where (ts >= ? and ts < ?) "
                          "or (ts >= ? and ts < ?) order by ts", (lo, hi, lo * 1000, hi * 1000)).fetchall()
    finally:
        db.close()
    return [dict(zip(("ts", "project", "result", "summary", "notes"), r)) for r in rows]


def public_line(notes: str | None) -> str | None:
    """The postable sentence an agent left in its journal row, if it is one."""
    m = re.search(r"BROADCAST:\s*(.+)", notes or "", re.S)
    if not m or re.match(r"\(?hold\b", m[1], re.I):
        return None
    line = clean_copy(m[1].split("\n\n")[0])
    if len(line) < 40 or re.match(r"(?:none|n/?a|internal|no\b|not )", line, re.I) or internal_reason(line):
        return None
    return line


def first_sentence(text: str | None, limit: int = 190) -> str:
    text = " ".join((text or "").split())
    cut = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return cut if len(cut) <= limit else cut[:limit].rsplit(" ", 1)[0] + "…"


def shipped(rows: list[dict]) -> list[dict]:
    """Journal rows by project: the public lines first, then what else was finished."""
    groups = defaultdict(lambda: {"rows": 0, "finished": 0, "public": [], "other": []})
    for r in rows:
        if (r["project"] or "").strip().lower() in ("test", "t", "unsorted", ""):
            continue
        g = groups[catalog.project_key(r["project"])]
        g["rows"] += 1
        if not (r["result"] or "").lower().startswith(GOOD):
            continue
        g["finished"] += 1
        line = public_line(r["notes"])
        if line:
            if not any(same_post(line, p) for p in g["public"]):
                g["public"].append(line)
        elif r["summary"]:
            s = first_sentence(r["summary"])
            if not any(same_post(s, o) for o in g["other"]):
                g["other"].append(s)
    order = {p: n for n, p in enumerate(FOCUS)}
    out = [{"project": k, "name": catalog.project_name(k), "rows": g["rows"], "finished": g["finished"],
            "public": g["public"][::-1], "other": g["other"][::-1]} for k, g in groups.items()]
    return sorted(out, key=lambda g: (order.get(g["project"], 9), -g["finished"]))


def numbers(items: list[dict], start: datetime, end: datetime, before: dict | None) -> dict:
    live = [i for i in items if i["status"] == "live"]
    seen = [i for i in live if i["metrics"]]
    totals = {k: sum(i["metrics"][k] for i in seen) for k in ("views", "clicks", "likes", "replies", "reposts")}
    today = [i for i in live if i["posted_at"] and start <= catalog.utc(i["posted_at"]) < end]
    was = ((before or {}).get("numbers") or {}).get("totals")
    recent = sorted(i["metrics"]["views"] for i in sorted(seen, key=lambda i: i["posted_at"] or "")[-20:])
    return {
        "totals": totals, "measured": len(seen),
        "change": {k: totals[k] - was.get(k, 0) for k in totals} if was else None,
        "posted": [{k: i[k] for k in ("id", "project", "project_name", "body", "live", "failed", "metrics")} for i in today],
        "waiting": sum(i["status"] == "waiting" for i in items), "scheduled": sum(i["status"] == "scheduled" for i in items),
        "failed": sum(i["status"] == "failed" and start <= catalog.utc(i["created_at"]) < end for i in items),
        # The middle half of the last 20 measured X posts: what one ordinary post should expect.
        "usual_views": {"low": recent[len(recent) // 4], "mid": recent[len(recent) // 2], "high": recent[(len(recent) * 3) // 4],
                        "posts": len(recent)} if len(recent) >= 8 else None,
    }


# ── what to say ─────────────────────────────────────────────────────────────
ASK = """Project: {name}. Link: {link}

FACTS you may use (nothing else is known to be true):
{facts}

WHAT CHANGED TODAY:
{changes}

ALREADY POSTED. Do not repeat these, and take no facts from them, because they may be out of date:
{posted}

Reddit communities to choose from: {communities}

Return only JSON:
{{"angle": "one sentence: why someone outside the company would care today",
 "x": ["post under 220 characters", "a second post with a different idea, under 220 characters"],
 "reddit": {{"community": "one from the list", "title": "names the one thing people can do, under 120 characters",
   "body": "120 to 200 words, first person plural, useful even to someone who never clicks, ends with a real question"}},
 "reel": {{"hook": "words on screen in the first two seconds, under 60 characters", "seconds": 20,
   "shots": ["what the camera or screen shows, in order, 4 to 6 shots"], "voiceover": "what is said, under 60 words",
   "caption": "under 200 characters", "tiktok": "how to cut it differently for TikTok, one sentence"}}}}

Rules: plain words. Never invent a number, user count, quote, price, date or feature. No hype, no hashtags in X posts,
no links (they are added later), no emoji, no em dashes. Shots must be filmable with a phone or a screen recorder,
and must not name a button, key or menu that is not in the facts.
If nothing changed today, use a lasting fact and do not call it new. Prefer the facts nearest the top of the list."""

OVERVIEW = """Today's public changes by project:
{changes}

Return only JSON:
{{"headline": "the day in under 70 characters, specific",
 "recap": "one or two plain sentences: what people can do now that they could not yesterday"}}
Use only what is written above. No numbers that are not above, no hype, no em dashes."""

SYSTEM = "You are the marketing editor for a small independent software studio. You are exact, dry and useful. Return valid JSON only."


def figures(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")}


def invented(text: str, source: str) -> bool:
    """True when the copy carries a figure that was not in the material, or reads as an ad."""
    return bool({n for n in figures(text) if len(n) > 1 or n == "0"} - figures(source)) or bool(HYPE.search(text or ""))


def tidy(text) -> str:
    text = re.sub(r"\s*—\s*", ", ", str(text or "")).strip().strip('"')
    return re.sub(r"[ \t]+", " ", text)


def check_ideas(key: str, raw: dict, source: str, posted: list[str], communities: list[str]) -> list[dict]:
    """Keep what is usable, drop what is not. Every idea that survives can be posted as written."""
    name, _, link, _ = catalog.PROJECTS.get(key, (catalog.project_name(key), None, None, key))
    out, said = [], list(posted)
    for text in (raw.get("x") or [])[:2]:
        text = re.sub(r"https?://\S+|#\w+", "", tidy(text)).strip()
        if not 40 <= len(text) <= 240 or invented(text, source) or internal_reason(text) or any(same_post(text, p) for p in said):
            continue
        said.append(text)
        out.append({"id": f"{key}-x{len(out) + 1}", "kind": "x", "text": f"{text}\n\n{link}" if link else text})
    r = raw.get("reddit") if isinstance(raw.get("reddit"), dict) else {}
    title, body = tidy(r.get("title")), tidy(r.get("body"))
    if title and len(body) >= 200 and not invented(title + body, source) and not internal_reason(title + " " + body):
        sub = re.sub(r"^/?r/", "", str(r.get("community") or ""))
        sub = next((c for c in communities if c.lower() == sub.lower()), communities[0] if communities else None)
        out.append({"id": f"{key}-reddit", "kind": "reddit", "community": sub, "title": title[:300], "text": body})
    v = raw.get("reel") if isinstance(raw.get("reel"), dict) else {}
    shots = [tidy(s) for s in v.get("shots") or [] if isinstance(s, str) and s.strip()][:6]
    spoken = " ".join(tidy(v.get(k)) for k in ("hook", "voiceover", "caption"))
    if v.get("hook") and len(shots) >= 3 and not invented(spoken, source):
        seconds = v.get("seconds")
        out.append({"id": f"{key}-reel", "kind": "reel", "title": tidy(v["hook"])[:90], "shots": shots,
                    "voiceover": tidy(v.get("voiceover")), "text": tidy(v.get("caption")), "tiktok": tidy(v.get("tiktok")),
                    "seconds": seconds if isinstance(seconds, int) and 5 <= seconds <= 90 else 20})
    for idea in out:
        idea.update(project=key, project_name=name, used=None)
    return out


def editorial_ideas(key: str, facts: list[str], changes: list[str], posted: list[str], communities: list[str]) -> list[dict]:
    """Build shootable, source-backed suggestions when generated formats are missing."""
    name = catalog.project_name(key)
    lines = []
    for fact in [*changes, *facts]:
        line = first_sentence(clean_copy(fact), limit=210)
        if len(line) < 20 or internal_reason(line) or HYPE.search(line):
            continue
        if any(same_post(line, other) for other in [*posted, *lines]):
            continue
        lines.append(line if line.endswith((".", "!", "?")) else line + ".")
    if not lines:
        return []
    lead = lines[0]
    context = " ".join(lines[1:3])
    body = (f"{lead} {context}\n\nWe'd like feedback from people who have tried this. "
            "What did you expect to happen, and what did you actually see? "
            "If you tried something similar elsewhere, which part would you keep and which would you change?")
    raw = {
        "x": [line if len(line) >= 40 else f"A closer look at {name}: {line}" for line in lines[:2]],
        "reddit": {"title": lead.rstrip("."), "body": body},
        "reel": {
            "hook": f"A closer look at {name}", "seconds": 20,
            "shots": [f"Open with a title card: {lead}", f"Record a walkthrough in {name} that illustrates that line, using demo material.",
                      "Freeze the frame where the outcome is visible and caption what happened."],
            "voiceover": lead, "caption": lead, "tiktok": "Open on the outcome, then replay the steps that led to it.",
        },
    }
    return check_ideas(key, raw, " ".join(lines), posted, communities)


def turned(facts: list[str], turn: int) -> list[str]:
    """Start two facts further on each day, so a quiet project works through its whole list."""
    at = turn * 2 % len(facts) if facts else 0
    return [*facts[at:], *facts[:at]]


async def ideas_for(key: str, changes: list[str], posted: list[str], turn: int = 0) -> tuple[list[dict], str, str | None]:
    """(ideas, angle, model). With no model, the day's own public lines are the ideas, and the brief says so."""
    name, brand_file, link, _ = catalog.PROJECTS.get(key, (catalog.project_name(key), key, None, key))
    brand = load_brand_voice(brand_file or key)
    facts, communities = turned(brand.facts, turn) or [brand.personality], brand.communities
    source = "\n".join([*facts, *changes])
    prompt = ASK.format(name=name, link=link or "none", facts="\n".join(f"- {f}" for f in facts),
                        changes="\n".join(f"- {c}" for c in changes) or "- nothing public today",
                        posted="\n".join(f"- {p[:200]}" for p in posted[:12]) or "- nothing yet",
                        communities=", ".join("r/" + c for c in communities) or "none")
    fallback = editorial_ideas(key, turned(brand.facts, turn), changes, posted, communities)
    used = None
    for _ in range(2):              # a reply that fails every check earns one more try
        try:
            raw, used = await llm.complete(f"{SYSTEM} Voice: {brand.tone}.", prompt, 3500, want_json=True)
        except llm.NoModelAvailable as e:
            log.warning("ideas for %s: %s", key, e)
            break
        ideas = check_ideas(key, raw, source, posted, communities)
        if ideas:
            angle = tidy(raw.get("angle"))
            kinds = {i["kind"] for i in ideas}
            ideas.extend(i for i in fallback if i["kind"] not in kinds)
            return ideas, "" if invented(angle, source) else angle, used
    return fallback, "", None


def count(n: int, one: str) -> str:
    return f"{n:,} {one if n == 1 else one + 's'}"


async def overview(groups: list[dict], nums: dict) -> tuple[dict, str | None]:
    """The model may describe what shipped. Every number in the recap is written here."""
    public = [(g["name"], line) for g in groups for line in g["public"]]
    finished, busiest = sum(g["finished"] for g in groups), max(groups, key=lambda g: g["finished"], default=None)
    tail = f"{count(finished, 'piece')} of work finished" + (f", most of them on {busiest['name']}. " if finished > 1 else ". ")
    tail += f"{count(len(nums['posted']), 'post')} went out."
    if nums["change"]:
        tail += f" X added {count(nums['change']['views'], 'view')} and {count(nums['change']['clicks'], 'click')} since the last review."
    out = {"headline": f"{count(len(public), 'public change')} today" if public else "A quiet day in public", "recap": tail}
    if not public:
        return out, "none needed"
    changes = "\n".join(f"- {n}: {line}" for n, line in public[:24])
    try:
        raw, used = await llm.complete(SYSTEM, OVERVIEW.format(changes=changes), 3000, want_json=True)
    except llm.NoModelAvailable:
        return out, None
    headline, recap = tidy(raw.get("headline")), tidy(raw.get("recap"))
    if headline and len(headline) <= 90 and not invented(headline, changes):
        out["headline"] = headline
    if recap and len(recap) <= 400 and not invented(recap, changes):
        out["recap"] = f"{recap} {tail}"
    return out, used


def by_hand(ideas: list[dict], order: list[str]) -> list[dict]:
    """What only a person can do tomorrow: one thread to post and one reel to film, from the checked ideas."""
    out = []
    for kind in ("reddit", "reel"):
        i = next((i for p in order for i in ideas if i["project"] == p and i["kind"] == kind and p not in [o["project"] for o in out]), None)
        if i:
            where = f"Post to r/{i['community']}" if i.get("community") else "Post to Reddit"
            out.append({"project": i["project"], "name": i["project_name"], "idea": i["id"],
                        "do": f"{where}: {i['title']}" if kind == "reddit" else f"Film a {i['seconds']} second reel: {i['title']}"})
    return out


# ── the brief ───────────────────────────────────────────────────────────────
async def refresh_metrics() -> str | None:
    """X numbers for tonight, if they are older than most of a day. The review goes out either way."""
    f = catalog.VAR / "tweets.json"
    if f.exists() and datetime.now(timezone.utc).timestamp() - f.stat().st_mtime < 20 * 3600:
        return None
    try:
        p = await asyncio.create_subprocess_exec(sys.executable, "autopilot.py", "learn", cwd=ROOT / "backend",
                                                 stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        _, err = await asyncio.wait_for(p.communicate(), 120)
        return None if p.returncode == 0 else f"X did not return new numbers: {err.decode(errors='replace').strip().splitlines()[-1][:160]}"
    except Exception as e:
        return f"X did not return new numbers: {type(e).__name__}"


async def build(db, day: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    start, end = window(day)
    notes = []
    try:
        rows = await asyncio.to_thread(read_journal, start, end)
    except sqlite3.Error as e:
        rows = []
        notes.append(f"The Work Journal could not be read, so today's changes are missing ({e}).")
    stale = await refresh_metrics()
    if stale:
        notes.append(stale)
    items = await catalog.everything(db)
    before = (await db.execute(select(DailyBrief).where(DailyBrief.day < day).order_by(DailyBrief.day.desc()).limit(1))).scalar_one_or_none()
    groups, nums = shipped(rows), numbers(items, start, end, before.payload if before else None)
    changes = {g["project"]: g["public"] for g in groups}
    projects = [*FOCUS, *(p for p, lines in changes.items() if lines and p not in FOCUS and p in catalog.PROJECTS)][:MAX_PROJECTS]

    live = sorted((i for i in items if i["status"] in ("live", "scheduled")), key=lambda i: i["created_at"] or "", reverse=True)
    ideas, angles, models = [], {}, []
    for key in projects:            # one at a time: the free models refuse bursts
        said = [i["body"] for i in live if i["project"] == key and i["body"]][:40]
        found, angle, used = await ideas_for(key, changes.get(key, []), said, date.fromisoformat(day).toordinal())
        ideas += found
        angles[key] = angle
        models.append(used)
    summary, used = await overview(groups, nums)
    if None in [*models, used]:
        notes.append("Some copy uses public project notes and verified product facts because no text model supplied usable copy for it.")

    strategy = catalog.load_var("strategy.json", {})
    state = catalog.load_var("state.json", {})
    auto = state.get("next") if state.get("on") else None
    tomorrow = date.fromisoformat(day) + timedelta(days=1)
    planned = [i for i in items if i["due_at"] and catalog.utc(i["due_at"]).astimezone(NY).date() == tomorrow]
    taken = [catalog.utc(i["due_at"]) for i in items if i["due_at"]] + ([catalog.utc(auto["at"])] if auto else [])
    times = calendar.day_times(strategy, taken, tomorrow, now)
    firsts = [next((i for i in ideas if i["project"] == p and i["kind"] == "x"), None) for p in projects]
    plan = [{"at": t["at"], "score": t["score"], "idea": i["id"], "project": i["project"]} for t, i in zip(times, filter(None, firsts))]
    if state.get("alert"):
        notes.append(f"Auto-poster: {state['alert']}")
    return {
        "day": day, "made_at": now.isoformat(), "model": next((m for m in models if m), None),
        **{k: summary[k] for k in ("headline", "recap")},
        "shipped": groups, "numbers": nums, "ideas": ideas, "angles": angles,
        "forecast": {"day": tomorrow.isoformat(), "do": by_hand(ideas, sorted(projects, key=lambda p: not changes.get(p))), "plan": sorted(plan, key=lambda p: p["at"]),
                     "already": [{"id": i["id"], "at": i["due_at"], "project_name": i["project_name"], "body": i["body"]} for i in planned],
                     "auto": auto, "hours": {int(h): v for h, v in (strategy.get("hours") or {}).items()}},
        "notes": notes,
    }


# ── sending it ──────────────────────────────────────────────────────────────
def clock(value) -> str:
    return catalog.utc(value).astimezone(NY).strftime("%-I:%M %p")


def short(text: str, limit: int) -> str:
    text = " ".join(re.sub(r"https?://\S+", "", text).split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(",.;") + "…"


def to_telegram(b: dict) -> str:
    e, n = html.escape, b["numbers"]
    day = date.fromisoformat(b["day"])
    out = [f"<b>Daily review · {day:%A %-d %B}</b>", f"<b>{e(b['headline'])}</b>", "", e(b["recap"])]
    ship = [f"• <b>{e(g['name'])}</b>: {e(short(g['public'][0], 150))}" for g in b["shipped"] if g["public"]]
    if ship:
        out += ["", "<b>Shipped</b>", *ship[:5]]
    if n["change"]:
        out += ["", f"<b>X since last review</b>: {n['change']['views']:+,} views, {n['change']['clicks']:+,} clicks"]
    byid = {i["id"]: i for i in b["ideas"]}
    if b["forecast"]["plan"]:
        out += ["", "<b>Tomorrow, best open times (New York)</b>"]
        out += [f"• {clock(p['at'])} · {e(byid[p['idea']]['project_name'])}: {e(short(byid[p['idea']]['text'], 130))}" for p in b["forecast"]["plan"]]
    if b["forecast"]["do"]:
        out += ["", "<b>By hand</b>", *(f"• <b>{e(d['name'])}</b>: {e(short(d['do'], 160))}" for d in b["forecast"]["do"])]
    kinds = [sum(i["kind"] == k for i in b["ideas"]) for k in ("x", "reddit", "reel")]
    out += ["", f"{kinds[0]} X posts, {kinds[1]} Reddit threads and {kinds[2]} reel scripts are ready.", f'<a href="{URL}?day={b["day"]}">Open the review</a>']
    text = "\n".join(out)
    while len(text) > 3900 and len(out) > 6:        # drop whole lines; a cut tag makes Telegram refuse the message
        out.pop(-3)
        text = "\n".join(out)
    return text


def to_email(b: dict) -> tuple[str, str, str]:
    e, n, day = html.escape, b["numbers"], date.fromisoformat(b["day"])
    ink, dim, red, rule = "#26251f", "#65645c", "#a32d17", "#dedace"
    h2 = f'style="font:400 24px Georgia,serif;color:{ink};margin:32px 0 10px;border-top:1px solid {ink};padding-top:14px"'
    label = f'style="font:600 12px Arial,sans-serif;color:{red};margin:18px 0 4px"'
    p = f'style="font:15px/1.6 Arial,sans-serif;color:{ink};margin:0 0 10px;white-space:pre-wrap"'
    parts = [f'<h1 style="font:400 38px/1.1 Georgia,serif;color:{ink};margin:0 0 12px">{e(b["headline"])}</h1><p {p}>{e(b["recap"])}</p>']
    plain = [b["headline"], "", b["recap"]]
    if any(g["public"] for g in b["shipped"]):
        parts.append(f"<h2 {h2}>What shipped</h2>")
        plain += ["", "WHAT SHIPPED"]
        for g in (g for g in b["shipped"] if g["public"]):
            parts.append(f"<p {label}>{e(g['name'])}</p>" + "".join(f"<p {p}>{e(x)}</p>" for x in g["public"][:4]))
            plain += [f"{g['name']}: {x}" for x in g["public"][:4]]
    t, c = n["totals"], n["change"] or {}
    cells = "".join(f'<td style="padding:8px 20px 8px 0;font:400 28px Georgia,serif;color:{ink}">{t[k]:,}<br><span style="font:12px Arial,sans-serif;color:{dim}">{k}{f" ({c[k]:+,})" if k in c else ""}</span></td>' for k in ("views", "clicks", "likes"))
    parts.append(f"<h2 {h2}>X, all measured posts</h2><table role=\"presentation\"><tr>{cells}</tr></table>")
    plain += ["", "X, ALL MEASURED POSTS: " + ", ".join(count(t[k], k[:-1]) for k in ("views", "clicks", "likes"))]
    byid = {i["id"]: i for i in b["ideas"]}
    if b["forecast"]["plan"] or b["forecast"]["do"]:
        parts.append(f"<h2 {h2}>Tomorrow</h2>")
        plain += ["", "TOMORROW"]
        for s in b["forecast"]["plan"]:
            parts.append(f"<p {label}>{clock(s['at'])} New York · {e(byid[s['idea']]['project_name'])}</p><p {p}>{e(byid[s['idea']]['text'])}</p>")
            plain.append(f"{clock(s['at'])} {byid[s['idea']]['project_name']}: {byid[s['idea']]['text']}")
        for d in b["forecast"]["do"]:
            parts.append(f"<p {p}><b>{e(d['name'])}:</b> {e(d['do'])}</p>")
            plain.append(f"{d['name']}: {d['do']}")
    for kind, title in (("reddit", "Reddit threads"), ("reel", "Reels and TikToks")):
        some = [i for i in b["ideas"] if i["kind"] == kind]
        if some:
            parts.append(f"<h2 {h2}>{title}</h2>")
            plain += ["", title.upper()]
        for i in some:
            where = f" · r/{i['community']}" if i.get("community") else ""
            body = i["text"] if kind == "reddit" else "\n".join(f"{k}. {s}" for k, s in enumerate(i["shots"], 1))
            parts.append(f"<p {label}>{e(i['project_name'] + where)}</p><p {p}><b>{e(i['title'])}</b></p><p {p}>{e(body)}</p>")
            plain += [f"{i['project_name']}{where}: {i['title']}", body, ""]
    link = f"{URL}?day={b['day']}"
    parts.append(f'<p style="margin:32px 0 0"><a href="{link}" style="background:{ink};color:#fffdf7;padding:13px 20px;font:600 15px Arial,sans-serif;text-decoration:none;display:inline-block">Open the review</a></p>')
    if b["notes"]:
        parts.append("".join(f'<p style="font:13px/1.5 Arial,sans-serif;color:{dim};margin:16px 0 0">{e(x)}</p>' for x in b["notes"]))
    body = f'<div style="background:#f5f3ed;padding:28px 12px"><div style="max-width:620px;margin:0 auto;background:#fffdf7;border-top:4px solid {red};padding:28px 24px">{"".join(parts)}</div></div>'
    return f"Daily review, {day:%a %-d %b}: {b['headline']}", "\n".join([*plain, "", link]), body


async def notify(message: dict) -> dict:
    env = {"PATH": os.defpath, "HOME": os.environ.get("HOME", "/home/vinta")}
    if os.environ.get("VINTINUUM_API_DIR"):
        env["VINTINUUM_API_DIR"] = os.environ["VINTINUUM_API_DIR"]
    try:
        p = await asyncio.create_subprocess_exec(
            NODE, str(ROOT / "scripts" / "notify.js"), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env,
        )
    except OSError as exc:
        return {c: {"ok": False, "why": f"Could not start notification helper ({type(exc).__name__})"}
                for c in message["channels"]}
    try:
        out, _ = await asyncio.wait_for(p.communicate(json.dumps(message).encode()), 90)
        receipt = json.loads(out)
        if not isinstance(receipt, dict):
            raise ValueError("invalid notification receipt")
        return receipt
    except asyncio.TimeoutError:
        p.kill()
        await p.wait()
        reason = "Notification helper timed out"
    except ValueError:
        reason = f"Notification helper returned no receipt (exit {p.returncode})"
    return {c: {"ok": False, "why": reason} for c in message["channels"]}


def unsent(delivery: dict) -> list[str]:
    return [c for c in CHANNELS if not (delivery.get(c) or {}).get("ok")] if (delivery.get("tries") or 0) < MAX_SENDS else []


async def deliver(db, brief: DailyBrief) -> dict:
    """Only to the channels that have not had it. Four tries, then the page shows why it failed."""
    left = unsent(brief.delivery or {})
    if not left:
        return brief.delivery
    subject, text, body = to_email(brief.payload)
    got = await notify({"channels": left, "subject": subject, "text": text, "html": body, "telegram": to_telegram(brief.payload)})
    now = datetime.now(timezone.utc).isoformat()
    brief.delivery = {**(brief.delivery or {}), **{c: {**got.get(c, {"ok": False, "why": "no reply"}), "at": now} for c in left},
                      "tries": ((brief.delivery or {}).get("tries") or 0) + 1}
    await db.commit()
    return brief.delivery


def lock():
    """An open file while held, or None. One review is ever being written."""
    catalog.VAR.mkdir(exist_ok=True)
    f = open(catalog.VAR / "daily.lock", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


async def run(db, remake: bool = False, now: datetime | None = None) -> dict:
    """Every ten minutes. Makes the due review if it is missing and sends whatever is unsent."""
    held = lock()
    if held is None:
        return {"busy": True}
    with held:
        day = due_day(now or datetime.now(timezone.utc))
        brief = await db.get(DailyBrief, day)
        if brief is None or remake:
            kept = {i["id"]: i for i in (brief.payload["ideas"] if brief else []) if i.get("used")}
            payload = await build(db, day, now)
            # Ideas already turned into drafts stay, with their words.
            payload["ideas"] = [kept.pop(i["id"], i) for i in payload["ideas"]] + list(kept.values())
            if brief is None:
                brief = DailyBrief(day=day, payload=payload, delivery={})
                db.add(brief)
            else:
                brief.payload = payload
            await db.commit()
        return {"day": day, "delivery": await deliver(db, brief)}
