"""Prepare one DirHaven draft per channel for owner review."""
import argparse
import datetime as dt
import difflib
import json
import re
import sqlite3
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parents[1] / "backend"
API = "http://127.0.0.1:8000/api/v1/broadcast/"
START = dt.date(2026, 12, 1)
ANGLES = [
    ("playlists", "Passing a collection to a friend one link at a time?", "Gather your finds in a DirHaven playlist. Premium adds playlist sharing, so you can send the whole collection."),
    ("archived_copy", "Found the right link a few years too late?", "Look for Archived Copy in DirHaven. When the Wayback Machine has a snapshot, you can open the saved version."),
    ("cosmos", "What would you explore if a directory index looked like a star map?", "Open Cosmic Universe in DirHaven to browse the index visually. You can explore the map on the free plan."),
    ("watch_parties", "Whose turn is it to count down and press play?", "DirHaven Premium includes Watch Parties. Pick a video you can share and make an evening of it."),
    ("favorites", "Which public archive do you rediscover every six months?", "Save it to Favorites the first time you find it in DirHaven. Start free and keep the directories you want to revisit together."),
    ("visualizer", "What does a field recording look like while it plays?", "Open an audio file in the DirHaven player and try the visualizer. Switch effects while the same track plays."),
    ("search", "Ever spent an afternoon tracing one subject through public archives?", "Search open directories in DirHaven. Start free, and choose Premium if your research calls for unlimited searches."),
]

def request(url, *, data=None, headers=None, timeout=25):
    headers = dict(headers or {})
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=None if data is None else json.dumps(data).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.load(res)

def new_question(fact, history):
    prompt = (
        "Write one short conversational question about a concrete everyday situation for this app feature. "
        "The question goes before the supplied fact. Plain English, 4 to 14 words. No names, brands, claims, prices, "
        "links or hashtags. Return only the question. Pick a different situation from earlier questions.\n"
        f"Feature: {fact}\nEarlier questions: {json.dumps(history[-25:])}"
    )
    try:
        answer = request("http://127.0.0.1:11434/api/generate", timeout=45, data={
            "model": "qwen2.5:0.5b", "stream": False, "prompt": prompt,
            "options": {"num_ctx": 1024, "num_predict": 48, "temperature": 0.8},
        })["response"].strip().strip('"')
    except (TimeoutError, OSError, KeyError, ValueError):
        return None
    if not re.fullmatch(r"[A-Za-z][A-Za-z ’',-]{9,98}\?", answer) or not 4 <= len(answer.split()) <= 14:
        return None
    if any(difflib.SequenceMatcher(None, answer.lower(), old.lower()).ratio() > .72 for old in history):
        return None
    return answer

def archive_example(history):
    # A real public mirror example when the local writing model is unavailable.
    releases = request("https://www.kernel.org/releases.json")["releases"]
    stable = next(item["version"] for item in releases if item.get("moniker") == "stable")
    if not re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", stable):
        return None
    series = ".".join(stable.split(".")[:2])
    question = f"Following the Linux {series} series across public mirrors?"
    if question in history:
        return None
    fact = f"Kernel.org lists {stable} as stable. Try the version as a search term in DirHaven, save useful mirrors to Favorites, and verify downloads with kernel.org."
    return "public_mirrors", question, fact

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--platform", choices=["twitter", "reddit"], default="twitter")
    args = parser.parse_args()
    today = dt.date.today()
    if today < START and not args.preview:
        return
    week = max((today - START).days // 7, 0)
    topic, default_question, fact = ANGLES[week % len(ANGLES)]
    feedback_path = Path(__file__).with_name("dirhaven_feedback.json")
    try:
        reviewed_angle = json.loads(feedback_path.read_text()).get("recommended_angle")
    except (OSError, ValueError):
        reviewed_angle = None
    config = dotenv_values(BACKEND / ".env")
    headers = {"X-Owner-Token": config["OWNER_API_TOKEN"]}
    channel = "reddit" if args.platform == "reddit" else "x"
    key = f"dirhaven-organic-{channel}-{week}"
    with sqlite3.connect(f"file:{BACKEND / 'dircomedia.db'}?mode=ro", uri=True) as db:
        existing = db.execute("select id, status from broadcasts where idempotency_key=?", (key,)).fetchone()
        campaign_rows = db.execute(
            "select platforms, status, body from broadcasts where project_slug=? and source in (?, ?) order by created_at desc",
            ("dirhaven_app", "dirhaven-organic", "dirhaven-council"),
        ).fetchall()
        history = [row[0].split("?")[0] + "?" for row in db.execute(
            "select body from broadcasts where source in (?, ?) and body is not null order by created_at",
            ("dirhaven-organic", "dirhaven-council"))]
    if existing:
        print(f"This week's broadcast already exists ({existing[1]}).")
        return
    channel_rows = [(status, body or "") for platforms, status, body in campaign_rows
                    if args.platform in json.loads(platforms or "[]")]
    if not args.preview and any(status in {"pending_approval", "approved", "posting"} for status, _ in channel_rows):
        print("An existing campaign draft is awaiting a decision or delivery on this channel.")
        return
    if reviewed_angle == "browser_playback" and not any("public test file" in body.lower() for _, body in channel_rows):
        topic = "browser_playback"
        default_question = "What happens when the same public test file plays in one browser and fails in another?"
        fact = "The file format and browser are enough for a useful playback report. Please keep private server links private."
    question = default_question if default_question not in history else new_question(fact, history)
    if not question:
        alternative = archive_example(history)
        if not alternative:
            print("Held this slot until fresh copy or a new public mirror example is available.")
            return
        topic, question, fact = alternative
    landing = urllib.request.Request("https://app.dirhaven.com/", headers={"User-Agent": "DirHaven-Campaign/1.0 (+https://dirhaven.com)"})
    with urllib.request.urlopen(landing, timeout=15) as r:
        if r.status != 200 or "DirHaven" not in r.read(20000).decode(errors="replace"):
            raise RuntimeError("DirHaven landing page unavailable")
    copy = f"{question} {fact}"
    if topic == "browser_playback":
        copy = f"We build DirHaven. {copy}"
    if len(copy) + 24 > 280:
        raise ValueError("Copy exceeds the X limit.")
    body = f"{copy} https://app.dirhaven.com/"
    title = None
    if channel == "reddit":
        title = question
        body = f"We build DirHaven. {fact} What has worked for you?"
    if args.preview:
        if title:
            print(title)
        print(body)
        return
    row = request(API, data=dict(project="dirhaven_app", kind="content", platforms=[args.platform], title=title, body=body,
                                 mode="approve-first", source="dirhaven-council", idempotency_key=key), headers=headers)
    print(f"Dirco Media broadcast {row['id']} ({row['status']}).")

if __name__ == "__main__":
    main()
