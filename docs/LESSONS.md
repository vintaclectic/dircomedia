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
