"""
Draft triage — what reaches the approval desk, and what never should.

Vinta 2026-12-15: 331 drafts were waiting, many of them internal status notes or the same
post reworded. Agents write one `BROADCAST:` line per journal row, so this is the one place
every journal draft passes through. Pure functions, no I/O.
"""
import re
from typing import Iterable, Optional

# Everything from one of these markers on is agent bookkeeping, not post copy.
_TRAILER = re.compile(
    r"\s*(?:\|\|.*|\s\|\s.*|\b(?:DECISION|ALT|UNDO|REVERSIBLE VIA|DEPTH-RECHECK|Commits?|Skills?|Lesson|Pending|LIVE PROOF)\s*:.*"
    r"|\bProvider/model observed\b.*|\b(?:Live proof|Deploy) pending\b.*)$", re.S)

# Each pattern is a thing only a developer would say. Product names, features and plain
# numbers are deliberately absent: a false block hides a real post from the owner.
_INTERNAL = [(why, re.compile(p, f)) for why, p, f in [
    ("commit or card id", r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b|\b(?=[A-Z]*\d)(?=[0-9]*[A-Z])[A-Z0-9]{7}\b", 0),
    ("git or deploy status", r"\borigin/main\b|\b(?:landed|live|merged?) on (?:the )?(?:GitHub |remote |DirHaven )?main\b|\bmerge (?:is|landed)\b|\bcommit/push\b|\bworktree\b|\bpushed to\b|\bauto-deploy|\bdeploy(?:ment)?[- ](?:ready|manifest|gates?|runner|safeguards)|\bVPS\b|\bbrain-srv\b|\bhost (?:installation|cron)|--no-verify|/mo\) for 4K", re.I),
    ("test or verifier talk", r"\bverif(?:y-gate|ier)s?\b|\bhermetic|\bfixture\b|\bre-?measured\b|\bverifier tests\b|\d+/\d+ (?:pass|components|deterministic)|\blive proof\b|\bevidence (?:recorded|shows|traced)", re.I),
    ("council internals", r"\bcross-seat\b|\bred-seat\b|\bcouncil[- ](?:throughput|claim)|\bcouncil-loop\b|\bclaim (?:heartbeat|integrity|guard)|\boverlap scanner|\bboard integrity\b|\bqueue sweep\b|\bheartbeat (?:loop|rail)|\bcard returned\b|\brunaway-burn|\bshared blocker|\bbug-to-card\b|\bblocked card\b|\bagent alias\b|\bCodex\b|\bwalled\b|\bsandbox\b|\bagent model selection\b|\bboard roster\b", re.I),
    ("work still pending", r"\b(?:remains?|is|are) (?:pending|blocked|resumable)\b|\bnot (?:live-deployed|yet live)\b|\bready (?:for|to) (?:Vinta|build|apply|approval|review|VPS|48h|Phase|manual|the approved|pilot)|\bready for (?:approval|parent)|\bcode-complete\b|\bprerequisites\b|\bPhase \d\b|\bprepared for\b|\bone DNS fix\b|\bprompts? queued\b|\breminder queued\b|\b(?:from|pending|needs?|awaiting) Vinta\b|\bparent integration\b|\broadmap\b|\breview packet\b|\bCopy-ready\b|\blaunch copy\b|\bbriefing\b", re.I),
    ("infrastructure detail", r"\bRSS\b|\bOOM\b|\bPM2\b|\bmemory (?:leak|guard|spike|ceilings)|\bSQLITE|\bCOLLATE\b|\bWAL\b|\bPRAGMA\b|\bevent[- ]loop\b|\bconcurrency slots\b|\bautoindex\b|\bstderr\b|\bindexes\b.*\bscans?\b|\bdisk crisis\b|\bFTS rebuild\b|\bsnapshot retention\b|\bbackup\b|\bCORS proxy\b|\btreadmill\b|\bSMTP\b|\baudit (?:complete|trail)|\brate[- ]limiter\b|\bHMAC\b|\bTLS and SSRF\b|\b(?:shadow|paper) trades?\b|\bmillion rows\b|\bMCPs?\b|\bcredential", re.I),
]]

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset("""the and for with that this from your you are now its into has have was were will just not
every any all one can our out more when what who how instead than then they them their only also get got been
dirhaven vintinuum dirflix dirrm live new real""".split())


def clean_copy(text: Optional[str]) -> str:
    """The postable part of a note, with agent bookkeeping cut off the end."""
    copy = _TRAILER.sub("", (text or "").strip())
    copy = re.sub(r"\s*[(\[](?:task |card )?(?=[A-Z0-9]*\d)[A-Z0-9]{7}[)\]]\s*\.?\s*$", "", copy)  # trailing "(99F96PM)"
    return copy.rstrip(" \t\r\n—–-|;,").strip()


def internal_reason(text: Optional[str]) -> Optional[str]:
    """Why this must not reach the desk, or None when it reads as a post."""
    for why, pattern in _INTERNAL:
        if pattern.search(text or ""):
            return why
    return None


def _tokens(text: Optional[str]) -> set:
    return {w[:6] for w in _WORD.findall((text or "").lower()) if len(w) > 2 and w not in _STOP}


def same_post(a: Optional[str], b: Optional[str]) -> bool:
    """True when two drafts say the same thing in slightly different words."""
    x, y = _tokens(a), _tokens(b)
    if min(len(x), len(y)) < 5:
        return bool(x) and x == y
    shared = len(x & y)
    return shared / len(x | y) >= 0.4 or shared / min(len(x), len(y)) >= 0.62


def find_twin(text: str, rows: Iterable, get=lambda r: r.body):
    """First row that already says what `text` says."""
    return next((r for r in rows if same_post(text, get(r))), None)
