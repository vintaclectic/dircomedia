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
**The rule:** after merging a DirCoMedia change, check `git -C ~/dircomedia rev-parse --short HEAD` on brain-srv against origin/main. If it lags, the change is NOT live. Report it as `progress` with that check as the proof of the gap, and never pull by hand. Add or confirm a deploy path for this checkout first.
