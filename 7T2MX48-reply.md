# DirHaven automatic posting

Task: 7T2MX48. Owner: helios-fusion. Execution lane recorded by the council: openai/gpt-6-astra; specialist inherited the host model. Delegation cost savings were not measured.

## Observed cause

The specialist's live inspection found the autopilot enabled and scheduled every ten minutes. Its analysis report measured 101 historical posts, but the latest run reported no eligible drafts. Of 221 pending DirHaven drafts, 151 were shelved and 70 were held or reserved for daily review. The publisher consumed existing drafts; it did not independently replenish them. The current scheduled plan targeted DirMegle.

Those excluded drafts are owner decisions to preserve. The corrective approach is an independent DirHaven draft supply that uses the existing performance analysis and protected publishing path.

## Change

Commit `f9d2efb` adds a DirHaven-only buffer of three automatic X drafts from checked brand facts. New drafts have a 24-hour veto window, then become eligible without a nightly approval. Historical theme and hour scores guide selection and scheduling; plans record their strategy timestamp and scores. DirHaven theme learning excludes DirMegle observations. The existing shared posting pace is preserved.

Held, shelved and vetoed copy remains excluded. Previously attempted draft IDs cannot be submitted again automatically. Shelved, expired and attempted drafts do not occupy replenishment slots. Similar published facts have a 120-day cooldown. No paid generation or fabricated product claims were introduced.

DECISION: use checked facts with a veto window to supply independent automatic drafts. ALT: release held drafts or remove approval gates for all projects. UNDO: revert the task commit or run `autopilot.py off` on the live host.

## Verification record

- Specialist ran the autopilot and daily-review tests: **62 passed**. Coverage includes independent replenishment, ORM draft creation, off/read-only behavior, preserved holds and vetoes, duplicate and retry prevention, exhausted buffers, and learned scores changing draft selection.
- Parent reviewed the diff and requested fixes for buffer starvation and stale waiting-state diagnostics; both have regression coverage. `git diff --check` returned no errors.
- Application commit `f9d2efb` was pushed and deployed on `brain-srv` as merge `328507c`. The specialist compared tracked application files with `origin/main`: identical, with the existing DirMegle change preserved.
- Authenticated `GET http://127.0.0.1:8000/api/v1/broadcast/?limit=1` returned **200**. Celery inspection returned `celery@brain-srv: pong`, active `content/video/distribution` queues, and registered `broadcast_fanout`.
- A live tick with publication trapped created **3 actual pending automatic drafts**. A repeat tick created **0**, proving duplicate-free replenishment. Existing exclusions remained **151 shelved + 70 held/review**. The new drafts are in their 24-hour veto window.
- Live learning measured **101 posts**, including **2 historical automatic posts**, with best hours **14/15/13 UTC**, preferred theme **collect**, and target pace **1/day**.
- A read-only clock advanced by 25 hours found **3 eligible drafts** and selected the DirHaven library fact (`fe83bc0d-d049-4dab-88f7-e3d83be68875`) for `2026-12-22T14:46:00+00:00`, using learned hour score **0.719** and theme score **0.162**. Strategy timestamp: `2026-12-21T00:13:33.696104+00:00`.

The future-clock result is a simulation, **not a committed schedule or publishing receipt**. Actual state remains enabled with no scheduled draft until the veto window expires. No synthetic post was published. The regular ten-minute tick will select and submit eligible content after that window; a new public delivery has not yet been observed.

## Limits

The fact bank is finite. The live audit found three usable facts and three excluded by existing holds or vetoes. When unused facts run out, the system asks for new verified facts instead of silently recycling held copy. Automatic posting here is the existing X path; this change does not enable new platforms or other projects.
