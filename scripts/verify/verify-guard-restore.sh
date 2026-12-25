#!/usr/bin/env bash
# R6TVPDA: dircomedia-guard.sh restores only what is broken. Hermetic: pm2, curl, ps, pgrep
# and crontab are stubs; all paths point into a temp dir. GUARD=<file> tests another copy.
set -uo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
GUARD="${GUARD:-$HERE/dircomedia-guard.sh}"
T=$(mktemp -d) || exit 1
trap 'kill "${ORPHAN:-}" 2>/dev/null; rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/api/scripts"
echo 'exit 0' > "$T/api/scripts/pm2-safe-save.sh"
sed -e "s#/home/vinta/.dircomedia-guard#$T/guard#g" -e "s#/home/vinta/vintinuum-api#$T/api#g" \
    -e 's#^export NVM_DIR=.*#export NVM_DIR=/nonexistent#' -e "s#^export PATH=.*#export PATH=$T/bin:\$PATH#" \
    -e 's#sleep 4#sleep 0#' "$GUARD" > "$T/guard.sh"
ALL="api frontend gateway shim beat worker tunnel"
cat > "$T/bin/pm2" <<EOS
#!/usr/bin/env bash
case "\$1" in
  jlist) printf '['; sep=; for s in $ALL; do st=online; [ -e "$T/down-\$s" ] && st=stopped
         printf '%s{"name":"dircomedia-%s","pm2_env":{"status":"%s"}}' "\$sep" "\$s" "\$st"; sep=,; done; echo ']' ;;
  ping) echo pong ;;
  start) echo "\$*" >> "$T/calls"; n="\${4:-}"; rm -f "$T/down-\${n#dircomedia-}" ;;
  restart) echo "\$*" >> "$T/calls"; rm -f "$T/port-down" ;;
esac
EOS
cat > "$T/bin/curl" <<EOS
#!/usr/bin/env bash
url="\${@: -1}"
for p in \$(cat "$T/port-down" 2>/dev/null); do [[ "\$url" == *:\$p/* ]] && { printf 000; exit; }; done; printf 200
EOS
echo 'exit 0' > "$T/bin/pgrep"
printf 'cat "%s/ps.txt" 2>/dev/null\n' "$T" > "$T/bin/ps"
cat > "$T/bin/crontab" <<EOS
#!/usr/bin/env bash
if [ "\$1" = -l ]; then cat "$T/cron"; else cat > "$T/cron"; fi
EOS
sed -i '1{/^#!/!s/^/#!\/usr\/bin\/env bash\n/}' "$T/bin/pgrep" "$T/bin/ps"
chmod +x "$T"/bin/*
PASS=0; FAIL=0
check(){ if eval "$2"; then PASS=$((PASS+1)); echo "  ok   $1"; else FAIL=$((FAIL+1)); echo "  FAIL $1"; fi; }
run(){ : > "$T/calls"; PATH="$T/bin:$PATH" bash "$T/guard.sh" "$@" >/dev/null 2>&1; }

run; check "healthy stack: nothing started or restarted" '[ ! -s "$T/calls" ]'

setsid sleep 60 & ORPHAN=$!; sleep 0.3
echo "$ORPHAN 1 bash /home/vinta/dircomedia/scripts/open-dashboard.sh" > "$T/ps.txt"
touch "$T/down-shim"; run
check "stopped shim: exactly one pm2 call, for the shim" '[ "$(wc -l < "$T/calls")" = 1 ] && grep -q -- "--only dircomedia-shim" "$T/calls"'
check "stopped shim: orphan holding the port is reaped" '! kill -0 "$ORPHAN" 2>/dev/null'
check "stopped shim: recovered" 'grep -q "^recovered" "$T/guard.state"'
rm -f "$T/ps.txt"

echo 4601 > "$T/port-down"; run
check "dead port with service online: only the frontend restarted" '[ "$(cat "$T/calls")" = "restart dircomedia-frontend" ]'

touch "$T/down-worker" "$T/down-beat"; run
check "two down: those two started, nothing else" '[ "$(wc -l < "$T/calls")" = 2 ] && grep -q "only dircomedia-worker" "$T/calls" && grep -q "only dircomedia-beat" "$T/calls"'

echo "4601 4600 4699" > "$T/port-down"; run
check "hung frontend reddens gateway and shim too: only the frontend restarted" '[ "$(cat "$T/calls")" = "restart dircomedia-frontend" ]'

touch "$T/down-frontend"; echo "4601 4600 4699" > "$T/port-down"; run
check "stopped frontend with dependents red: one start, no restarts" '[ "$(wc -l < "$T/calls")" = 1 ] && grep -q "only dircomedia-frontend" "$T/calls"'
rm -f "$T/port-down"

echo "0 0 * * * true" > "$T/cron"; run --install; run --install
check "install: two guard lines once, existing line kept" '[ "$(grep -c "#DIRCOMEDIA-GUARD#" "$T/cron")" = 2 ] && grep -q "^0 0 \* \* \* true" "$T/cron"'

echo "$PASS passed, $FAIL failed"; [ $FAIL = 0 ]
