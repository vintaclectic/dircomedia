#!/usr/bin/env bash
# Nightly: DirHaven visits (dirhaven-vps) + X results -> the auto-poster's strategy (brain-srv)
# -> one progress line on its board card. Runs on the PC, the only box that reaches both.
# No model is called. Vinta 2026-12-16: "tell auto poster when to adjust its positioning, posting times".
set -uo pipefail
CARD="${AUTOPOST_CARD:-$(cat "$HOME/dircomedia/backend/var/card" 2>/dev/null)}"
BRAIN=vinta@2.29.194.240; DIR='cd ~/dircomedia/backend && mkdir -p var'
SIG=$(ssh -o ConnectTimeout=15 -o BatchMode=yes dirhaven-vps 'cd /home/vinta/dirhaven/server && node --input-type=module -' < "$HOME/dircomedia/scripts/site-signal.mjs")
if python3 -I -c 'import json,sys; assert json.loads(sys.argv[1])["hours"]' "$SIG" 2>/dev/null; then
  printf '%s' "$SIG" | ssh -o BatchMode=yes $BRAIN "$DIR && cat > var/site_signal.tmp && mv var/site_signal.tmp var/site_signal.json"
else echo "no site numbers tonight; using the last good ones" >&2; fi
OUT=$(ssh -o ConnectTimeout=15 -o BatchMode=yes $BRAIN "$DIR && .venv/bin/python autopilot.py learn" | tail -1)
echo "$OUT"
MSG=$(python3 -I - "$OUT" <<'P'
import json, sys
try: r = json.loads(sys.argv[1].split(" ", 2)[2])
except Exception: print("ALERT: nightly analysis failed. Output: " + sys.argv[1][:200]); raise SystemExit
et = lambda hs: ", ".join(f"{h}:00" for h in hs) + " UTC"
moved = "" if r["best_hours_utc"] == r["was"] or not r["was"] else f" (was {et(r['was'])})"
print((f"ALERT: {r['alert']} " if r["alert"] else "") + f"Auto-poster {'on' if r['on'] else 'OFF'}. Best hours {et(r['best_hours_utc'])}{moved}. Best theme: {r['best_theme']}. "
      f"Pace: {r['per_day']} a day, {r['why']}. So far: {r['auto_posts']} auto posts, {r['views']} views, {r['clicks']} clicks, {r['visits']} visits, {r['signups_from_x']} signups from X. {r['ready']} ready.")
P
)
echo "$MSG"
[ -n "$CARD" ] && node "$HOME/.claude/council-loop/bin/vintask.js" update "$CARD" --progress "$MSG" >/dev/null
