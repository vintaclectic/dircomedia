"""Review public campaign evidence offline and export the Council dashboard summary.

snapshot reads the bundled seed, stored review ledger and existing Dirco X records.
review FILE imports an operator-reviewed evidence packet (same format as the seed).
report prints the last snapshot without changing it. No command contacts a platform.
"""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
WEIGHTS = {"positive_comments": 35, "positive_comment_upvotes": 30,
           "positive_followup_conversations": 25, "organic_recommendations": 10, "raw_traffic": 0}
X_METRICS = ("reply_count", "like_count", "retweet_count", "quote_count", "impression_count")
SLUG = re.compile(r"[a-z][a-z0-9_]{0,47}")


def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def timestamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def public_link(value, *, comment=False):
    url = urlsplit(value)
    if url.scheme != "https" or url.query or url.fragment:
        raise ValueError("Use an untracked public Reddit or X permalink.")
    if url.netloc in ("reddit.com", "www.reddit.com"):
        match = re.fullmatch(r"/r/(\w+)/comments/([a-z0-9]+)(?:/(?:comment|[a-z0-9_]+)/([a-z0-9]+)|/[a-z0-9_]+)?/?", url.path)
        if not match or (comment and not match[3]):
            raise ValueError("A public Reddit comment permalink is required for an observation.")
        base = f"https://www.reddit.com/r/{match[1].lower()}/comments/{match[2]}/"
        return base + (f"comment/{match[3]}/" if match[3] else "")
    if url.netloc in ("x.com", "twitter.com", "www.x.com", "www.twitter.com"):
        match = re.fullmatch(r"/(?:i/web|[A-Za-z0-9_]+)/status/([0-9]{1,24})/?", url.path)
        if match:
            return "https://x.com/i/web/status/" + match[1]
    raise ValueError("Unsupported public evidence link.")


def check_keys(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() or not value.keys() <= set(required) | set(optional):
        raise ValueError("Unexpected or missing review fields. Follow the bundled seed format.")


def observation(raw):
    check_keys(raw, ("source", "campaign", "author_role", "stance", "angle", "note"),
               ("public_net_score", "exact_upvotes", "upvotes_basis", "followup_thread", "in_reply_to", "recommends_to_others"))
    row = dict(raw)
    row["source"] = public_link(row["source"], comment=True)
    row["campaign"] = public_link(row["campaign"])
    reddit = row["source"].startswith("https://www.reddit.com/")
    if (reddit and row["source"].split("comment/")[0] != row["campaign"]) or (not reddit and not row["campaign"].startswith("https://x.com/")) or row["source"] == row["campaign"]:
        raise ValueError("The comment and campaign must belong to the same platform and Reddit thread.")
    if row["author_role"] not in ("reader", "publisher", "unknown") or row["stance"] not in ("positive", "critical", "mixed", "neutral", "unknown"):
        raise ValueError("Unsupported author role or stance.")
    if not SLUG.fullmatch(row["angle"]) or not 1 <= len(row["note"].strip()) <= 360:
        raise ValueError("Provide a short paraphrase and a valid angle slug.")
    if "public_net_score" in row and (not reddit or type(row["public_net_score"]) is not int):
        raise ValueError("Only an observed Reddit net score belongs in public_net_score.")
    if "exact_upvotes" in row or "upvotes_basis" in row:
        if not reddit or type(row.get("exact_upvotes")) is not int or row["exact_upvotes"] < 0 or row.get("upvotes_basis") != "platform_owner_export":
            raise ValueError("Exact upvotes require an explicit platform-owner export; a public net score cannot supply them.")
    if "followup_thread" in row or "in_reply_to" in row:
        for key in ("followup_thread", "in_reply_to"):
            row[key] = public_link(row[key], comment=True)
            if row[key] in (row["source"], row["campaign"]) or (reddit and not row[key].startswith(row["campaign"])) or (not reddit and not row[key].startswith("https://x.com/")):
                raise ValueError("A follow-up needs a distinct earlier reader conversation and a documented parent reply.")
    if "recommends_to_others" in row and type(row["recommends_to_others"]) is not bool:
        raise ValueError("Recommendation classification must be boolean.")
    return row


def capture_review(db, packet):
    check_keys(packet, ("reviewed_at", "observations"), ("next_test",))
    date = dt.datetime.fromisoformat(packet["reviewed_at"].replace("Z", "+00:00"))
    if date.tzinfo is None or date > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5):
        raise ValueError("Provide the real review time including its timezone.")
    stamp = date.astimezone(dt.timezone.utc).isoformat()
    if not isinstance(packet["observations"], list):
        raise ValueError("observations must be a list.")
    for raw in packet["observations"]:
        row = observation(raw)
        payload = packed(row)
        existing = db.execute("SELECT payload FROM observations WHERE source=? AND reviewed_at=?", (row["source"], stamp)).fetchone()
        if existing and existing[0] != payload:
            raise ValueError("Conflicting reviews of one comment at the same instant. File a new dated review.")
        db.execute("INSERT OR IGNORE INTO observations VALUES(?,?,?)", (row["source"], stamp, payload))
    if "next_test" in packet:
        test = packet["next_test"]
        if test is not None:
            check_keys(test, ("angle", "evidence", "reason"))
            if not SLUG.fullmatch(test["angle"]) or not 1 <= len(test["reason"].strip()) <= 360 or not isinstance(test["evidence"], list):
                raise ValueError("A proposed test needs a valid angle, rationale and source links.")
            test = dict(test, evidence=sorted({public_link(link, comment=True) for link in test["evidence"]}))
            if not test["evidence"] or any(not db.execute("SELECT 1 FROM observations WHERE source=?", (link,)).fetchone() for link in test["evidence"]):
                raise ValueError("A proposed angle needs previously reviewed evidence.")
        previous = db.execute("SELECT proposal FROM proposals WHERE reviewed_at=?", (stamp,)).fetchone()
        payload = packed(test)
        if previous and previous[0] != payload:
            raise ValueError("Conflicting next tests at the same review time.")
        db.execute("INSERT OR IGNORE INTO proposals VALUES (?,?)", (stamp, payload))


def read_x(backend):
    result = {"receipts": None, "measured": None, "reported": {}, "by_post": {}, "coverage": "publisher records unavailable"}
    database = backend / "dircomedia.db"
    if not database.is_file():
        return result
    try:
        with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=4) as db:
            receipts = set()
            for (payload,) in db.execute("SELECT results FROM broadcasts WHERE project_slug='dirhaven_app' AND results IS NOT NULL"):
                record = json.loads(payload) or {}
                tweet_id = ((record.get("twitter") or {}).get("data") or {}).get("id")
                if tweet_id and re.fullmatch(r"[0-9]{1,24}", str(tweet_id)):
                    receipts.add(str(tweet_id))
        result.update(receipts=len(receipts), coverage="metrics file unavailable")
        stats = json.loads((backend / "learn_stats.json").read_text())["tweets"]
        measured = {key: stats[key] for key in sorted(receipts & stats.keys()) if isinstance(stats[key], dict)
                    and any(type(stats[key].get(field)) is int for field in X_METRICS)}
        result.update(measured=len(measured), coverage="cached platform metrics; individual capture times unavailable")
        result["by_post"] = {
            "https://x.com/i/web/status/" + key: {field: value for field in X_METRICS
                                                  if type(value := measured.get(key, {}).get(field)) is int and value >= 0}
            for key in sorted(receipts)
        }
        for field in X_METRICS:
            values = [row[field] for row in measured.values() if type(row.get(field)) is int and row[field] >= 0]
            result["reported"][field] = {"sum": sum(values) if values else None, "covered_receipts": len(values)}
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, AttributeError):
        return result
    return result


def build_report(db, backend):
    latest = {}
    for (payload,) in db.execute("SELECT payload FROM observations ORDER BY reviewed_at,source"):
        row = json.loads(payload)
        latest[row["source"]] = row
    readers = [r for r in latest.values() if r["author_role"] == "reader"]
    positives = [r for r in readers if r["stance"] == "positive"]
    public_scores = [r["public_net_score"] for r in positives if "public_net_score" in r]
    exact = [r["exact_upvotes"] for r in positives if "exact_upvotes" in r]
    conversations = {r["followup_thread"] for r in positives if r.get("followup_thread")}
    recommendations = [r for r in readers if r.get("recommends_to_others")]
    proposal = db.execute("SELECT proposal FROM proposals ORDER BY reviewed_at DESC LIMIT 1").fetchone()
    test = json.loads(proposal[0]) if proposal else None
    if test and not all(any(row["source"] == link and row["angle"] == test["angle"] for row in positives) for link in test["evidence"]):
        test = None
    x = read_x(backend)
    notes = [f"Reviewed sample: {len(readers)} reader comments, including {len(positives)} favorable and {sum(r['stance'] == 'critical' for r in readers)} critical."]
    if public_scores:
        notes.append(f"{len(public_scores)} favorable comments had a combined public Reddit net score of {sum(public_scores)}.")
    notes.append(f"Exact upvotes documented on {len(exact)} favorable comments." if exact else "Exact positive-comment upvotes unknown.")
    notes.append(f"{len(conversations)} positive follow-up conversations documented." if conversations else "Positive follow-up conversations unverified.")
    notes.append(f"{len(recommendations)} organic recommendations documented." if recommendations else "Organic recommendations unverified.")
    if x["receipts"] is not None:
        coverage = f"cached metrics on {x['measured']}" if x["measured"] is not None else "measurement coverage unknown"
        notes.append(f"X has {x['receipts']} DirHaven post receipts, {coverage}.")
    if test:
        notes.append("Next test: " + test["reason"])
    return {
        "weights_percent": WEIGHTS, "coverage": "reviewed sample only", "weighted_score": None,
        "positive_comments_observed": len(positives), "reader_comments_reviewed": len(readers),
        "positive_comment_net_score": {"sum": sum(public_scores) if public_scores else None, "comments": len(public_scores)},
        "exact_positive_comment_upvotes": {"sum": sum(exact) if exact else None, "comments": len(exact)},
        "documented_followup_threads": len(conversations) if conversations else None,
        "documented_recommendations": len(recommendations) if recommendations else None,
        "recommended_angle": test["angle"] if test else None, "next_test": test, "x": x,
        "feedback_summary": " ".join(notes),
    }


def export_dashboard(path, report):
    data = packed({key: report[key] for key in ("feedback_summary", "recommended_angle")}) + "\n"
    if path.exists() and path.read_text() == data:
        return
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        dest = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.chmod(dest, 0o644)
            os.replace(dest, path)
        finally:
            dest.unlink(missing_ok=True)


def refresh(campaigns, backend, review_file=None):
    state = campaigns / ".dirhaven-feedback"
    state.mkdir(mode=0o700, exist_ok=True)
    with (state / "snapshot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with sqlite3.connect(state / "ledger.sqlite3", timeout=15) as db:
            report = snapshot_transaction(db, campaigns, backend, review_file)
        # Commit the private evidence ledger before replacing its public projection.
        # A retry also repairs a missing export without duplicating the snapshot.
        export_dashboard(campaigns / "dirhaven_feedback.json", report)
        return report


def snapshot_transaction(db, campaigns, backend, review_file):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS observations(source TEXT, reviewed_at TEXT, payload TEXT, PRIMARY KEY(source,reviewed_at));
        CREATE TABLE IF NOT EXISTS proposals(reviewed_at TEXT PRIMARY KEY, proposal TEXT);
        CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY, digest TEXT, captured_at TEXT, payload TEXT);
    """)
    db.execute("BEGIN IMMEDIATE")
    capture_review(db, json.loads((campaigns / "dirhaven_feedback_seed.json").read_text()))
    if review_file is not None:
        capture_review(db, json.loads(review_file.read_text()))
    report = build_report(db, backend)
    payload = packed(report)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    prior = db.execute("SELECT digest FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
    if not prior or prior[0] != digest:
        db.execute("INSERT INTO snapshots(digest,captured_at,payload) VALUES(?,?,?)", (digest, timestamp(), payload))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--campaigns", type=Path, default=HERE)
    parser.add_argument("--backend", type=Path, default=HERE.parent / "backend")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("snapshot")
    review = sub.add_parser("review")
    review.add_argument("file", type=Path, help="Local reviewed JSON, public permalinks and short paraphrases only.")
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "report":
        state = args.campaigns / ".dirhaven-feedback" / "ledger.sqlite3"
        if not state.is_file():
            parser.exit(1, "No feedback snapshot exists yet.\n")
        with sqlite3.connect(state.resolve().as_uri() + "?mode=ro", uri=True) as db:
            row = db.execute("SELECT payload FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            parser.exit(1, "No feedback snapshot exists yet.\n")
        print(json.dumps(json.loads(row[0]), indent=2))
    else:
        try:
            report = refresh(args.campaigns, args.backend, getattr(args, "file", None))
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as err:
            parser.exit(1, f"Review failed ({type(err).__name__}): {err}\n")
        print(report["feedback_summary"])


if __name__ == "__main__":
    main()
