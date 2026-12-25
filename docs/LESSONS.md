# Lessons

## A reasoning model can return an empty reply with a 200 — learned 2026-12-25, task B2YVFB4

Measured on brain-srv: `openrouter:nvidia/nemotron-3.5-lightning:free` returned HTTP 200 with
`content: ""` and `finish_reason: length` at max_tokens 3500 and 8000 — the model spent the whole
budget in hidden reasoning. The app logged it as a `ValueError("empty reply")` and fell through
the chain. Changing the budget alone does not help; `reasoning: {"effort": "none"}` on the same
prompt returned valid JSON in about 350 tokens.

**The rule:** when calling OpenRouter for text, send `reasoning: {"effort": "none"}` (see
`backend/app/services/llm.py`). When a reply is empty, check `finish_reason` and the `reasoning`
length before blaming the prompt or the model. Also re-check the live model list before trusting a
configured model id: the retired `nemotron-3-ultra-550b-a55b:free` still appears in
`https://openrouter.ai/api/v1/models`, so "listed" is not "working" — probe it.

## A merged fix does not reach brain-srv's DirCoMedia checkout by itself — learned 2026-12-25, task B2YVFB4
Commit f65703d (`main`) was on origin at 07:17 but `~/dircomedia` on brain-srv stayed at c4cca1d at 07:34. Only the Vintinuum brain has a 2-minute pull (`~/vintinuum-api/deploy/server/auto-deploy.sh`); the DirCoMedia checkout has no equivalent in its crontab or `scripts/`, so its autopilot and API keep running the old code.
**The rule:** DirCoMedia now deploys itself: `scripts/auto-deploy.sh` runs from brain-srv's crontab every 2 minutes. After a merge, wait for `DEPLOYED <sha>` in `~/logs/dircomedia-deploy.log` before calling the change live; never pull by hand. A project with no such line in that crontab does not deploy itself.

## A guard that heals one service must not bounce the other six — learned 2026-12-25, task R6TVPDA
Two faults in `dircomedia-guard.sh`: `pm2 start <ecosystem>` without `--only` restarts apps that are already running, and the restore loop read a process list that was only ever set inside a `$(…)` subshell, so every service looked offline. Any single failure restarted all seven, the posting worker included. On brain-srv it also had no cron line, and a shim orphaned on Nov 21 held `:4699`, so PM2's shim looped 610,696 times while the port still answered 200.
**The rule:** restore per service (`--only`), test a guard with "one service down → exactly one PM2 call" (`scripts/verify/verify-guard-restore.sh`), check PM2 status as well as the port, and after moving a stack to a new host confirm its guard's cron line exists there (`bash scripts/dircomedia-guard.sh --install`).

## `pm2 restart <name>` keeps the old definition, and a busy check is not a drain — learned 2026-12-25, task JSB5NTC
Measured with pm2 on a scratch `PM2_HOME`: after adding `kill_timeout` to the ecosystem file, `pm2 restart x` left it unset; `pm2 restart ecosystem.config.js --only x` applied it. Separately, "is the worker idle?" answered before an install says nothing about minutes later.
**The rule:** restart from the ecosystem file (`--only`) when its settings matter. Before changing code under a queue worker, `control cancel_consumer` its queues, wait for active/reserved/scheduled to empty, and re-add them on every exit path (`scripts/auto-deploy.sh`). A new model column is added by `app/schema_sync.py`; a NOT NULL one needs a default or the deploy rolls back.

## A provider-wide request switch can kill one model on that provider — learned 2026-12-25, task B2YVFB4

**The rule:** after adding a parameter to every rung of a model chain, call each rung live. OpenRouter `reasoning: {effort: none}` revived nemotron and made glm-5.3 answer 400 "Reasoning is mandatory"; `llm._ask` now retries without it.
