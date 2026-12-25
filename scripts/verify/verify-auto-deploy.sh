#!/usr/bin/env bash
# Runs scripts/auto-deploy.sh against a throwaway origin + checkout with stubbed pm2/curl/ss/crontab.
set -u
SCRIPT="$(cd "$(dirname "$0")/.." && pwd)/auto-deploy.sh"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export HOME=$T GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
PASS=0; FAIL=0
ok(){ if eval "$2"; then PASS=$((PASS+1)); echo "  ok   $1"; else FAIL=$((FAIL+1)); echo "  FAIL $1"; fi; }

mkdir -p "$T/bin"
cat > "$T/bin/pm2" <<'S'
#!/bin/sh
case "$1" in
  pid) if [ -f "$HOME/loop" ] && [ "$2" = "$(cat "$HOME/loop")" ]; then echo x >> "$HOME/n"; wc -l < "$HOME/n"; else echo 123; fi ;;
  describe) exit 0 ;;
  restart) echo "restart $2" >> "$HOME/trace"; printf '%s\n' "$*" >> "$HOME/restart-args"
           case "$2" in *ecosystem.config.js) echo "$4" ;; *) echo "$2" ;; esac >> "$HOME/restarts" ;;
esac
S
# unhealthy whenever the checkout contains backend/app/BROKEN
printf '#!/bin/sh\n[ ! -f "$HOME/srv/backend/app/BROKEN" ]\n' > "$T/bin/curl"
printf '#!/bin/sh\necho "users:((python,pid=123,fd=1))"\n' > "$T/bin/ss"
printf '#!/bin/sh\nif [ "$1" = -l ]; then cat "$HOME/cron" 2>/dev/null; else cat > "$HOME/cron"; fi\n' > "$T/bin/crontab"
chmod +x "$T/bin/"*; export PATH="$T/bin:$PATH"

git init -q --bare -b main "$T/origin.git"
git clone -q "$T/origin.git" "$T/dev" 2>/dev/null
cd "$T/dev"; git checkout -q -B main
mkdir -p backend/app scripts; echo 'x = 1' > backend/app/a.py; printf '.venv/\n' > .gitignore
git add -A; git commit -qm one; git push -q origin main
git clone -q "$T/origin.git" "$T/srv"
mkdir -p "$T/srv/backend/.venv/bin"
cat > "$T/srv/backend/.venv/bin/python" <<'S'
#!/bin/sh
case "$*" in
  "-I -c"*) echo venv >> "$HOME/syntax"; exec python3 "$@" ;;
  *app.schema_sync*) echo sync >> "$HOME/trace"; [ ! -f "$HOME/no-sync" ] ;;
  *"control cancel_consumer"*) echo "cancel $(git -C "$HOME/srv" rev-parse HEAD)" >> "$HOME/trace"
     if [ -f "$HOME/late" ]; then cp "$HOME/late" "$HOME/active"; fi ;;
  *"control add_consumer"*) echo add >> "$HOME/trace"; [ ! -f "$HOME/no-add" ] ;;
  *"inspect active"*) cat "$HOME/active" 2>/dev/null ;;
  *"inspect reserved"*) cat "$HOME/reserved" 2>/dev/null || echo '{"c": []}' ;;
  *"inspect scheduled"*) cat "$HOME/scheduled" 2>/dev/null || echo '{"c": []}' ;;
esac
S
chmod +x "$T/srv/backend/.venv/bin/python"
echo '{"celery@t": []}' > "$T/active"

push(){ (cd "$T/dev" && mkdir -p "$(dirname "$1")" && echo "$2" > "$1" && git add -A && git commit -qm "$1" && git push -q origin main); }
run(){ : > "$T/restarts"; : > "$T/log"; : > "$T/trace"; : > "$T/restart-args"; DRAIN_SECS=0 DRAIN_POLL=0 REPO="$T/srv" STATE="$T" LOGF="$T/log" WORKLOG=/nonexistent HEALTH_TRIES=1 SETTLE=0 bash "$SCRIPT" "$@" >/dev/null 2>&1; }
head_of(){ git -C "$1" rev-parse HEAD; }
synced(){ [ "$(head_of "$T/srv")" = "$(head_of "$T/dev")" ]; }

run; ok "up to date: nothing restarted" '[ ! -s "$T/restarts" ]'
push backend/app/a.py 'x = 2'; run
ok "backend change deploys" synced
ok "api, worker and beat restart" '[ "$(wc -l < "$T/restarts")" = 3 ]'
push docs/n.md hi; run
ok "docs change deploys without restarts" 'synced && [ ! -s "$T/restarts" ]'

push backend/app/a.py 'x = 3'; echo '{"celery@t": [{"id":"1"}]}' > "$T/active"; run
ok "busy worker defers" '! synced && [ ! -s "$T/restarts" ]'
: > "$T/active"; run
ok "silent worker counts as busy" '! synced'
echo '{"celery@t": []}' > "$T/active"; run
ok "idle worker lets it through" synced

push backend/app/a.py 'def ('; good=$(head_of "$T/srv"); run
ok "syntax error rolls back" '[ "$(head_of "$T/srv")" = "$good" ] && grep -q ROLLBACK "$T/log"'
run; ok "failed commit is not retried" '[ ! -s "$T/log" ]'
push backend/app/a.py 'x = 4'; run; ok "next commit deploys after a bad one" synced

push backend/app/BROKEN 1; good=$(head_of "$T/srv"); run
ok "unhealthy API rolls back" '[ "$(head_of "$T/srv")" = "$good" ] && grep -q "not healthy" "$T/log"'
(cd "$T/dev" && git rm -q backend/app/BROKEN && git commit -qm unbreak && git push -q origin main); run
ok "recovers on the fix" synced

echo 'hand edit' >> "$T/srv/backend/app/a.py"; push docs/n.md two; run
ok "hand edit is refused and kept" '! synced && grep -q "hand edit" "$T/srv/backend/app/a.py"'
git -C "$T/srv" checkout -q backend/app/a.py; run

# the old `git pull` habit: a server-only merge commit with no content of its own
push docs/n.md three; (cd "$T/srv" && git fetch -q && git merge -q --no-ff -m "pull merge" origin/main)
old=$(head_of "$T/srv"); push docs/n.md four; run
ok "content-free server merge moves to main" synced
ok "and keeps a backup ref" '[ "$(git -C "$T/srv" rev-parse "backup/pre-deploy-${old:0:7}")" = "$old" ]'

(cd "$T/srv" && echo mine > server.txt && git add server.txt && git commit -qm server-only); push docs/n.md five; old=$(head_of "$T/srv"); run
ok "server-only content is refused" '[ "$(head_of "$T/srv")" = "$old" ] && grep -q REFUSED "$T/log"'
git -C "$T/srv" reset -q --hard origin/main

touch "$T/.dircomedia-deploy-paused"; push docs/n.md six; run
ok "pause file stops it" '! synced'
rm "$T/.dircomedia-deploy-paused"

mkdir -p "$T/dev/scripts"; cp "$SCRIPT" "$T/dev/scripts/auto-deploy.sh"; push scripts/note x
echo '0 1 * * * existing-job' > "$T/cron"; run --install
ok "--install deploys and adds one cron line, keeping others" 'synced && [ "$(grep -c DIRCOMEDIA-AUTODEPLOY "$T/cron")" = 1 ] && grep -q existing-job "$T/cron"'
run --install; ok "--install twice adds nothing" '[ "$(grep -c DIRCOMEDIA-AUTODEPLOY "$T/cron")" = 1 ]'

push backend/app/a.py 'x = 7'; run --now
push gateway.js '1'; run; ok "gateway change restarts the gateway" 'grep -qx dircomedia-gateway "$T/restarts"'
push auth.js '1'; run; ok "a file the gateway loads restarts it too" 'grep -qx dircomedia-gateway "$T/restarts"'
push backend/autopilot.py 'y = 1'; run; ok "autopilot.py restarts the API that imports it" 'grep -qx dircomedia-api "$T/restarts"'

push backend/app/a.py 'x = 8'; git -C "$T/srv" pull -q origin main; run
ok "an interrupted deploy still restarts the services" 'synced && grep -qx dircomedia-api "$T/restarts"'

push backend/app/a.py 'x = 9'; good=$(head_of "$T/srv"); echo dircomedia-worker > "$T/loop"; run
ok "a crash-looping worker rolls back" '[ "$(head_of "$T/srv")" = "$good" ] && grep -q "did not stay up" "$T/log"'
rm "$T/loop"

push backend/app/a.py 'x = 10'; before=$(head_of "$T/srv"); run
ok "the worker stops taking tasks before the code moves" '[ "$(head -1 "$T/trace")" = "cancel $before" ] && synced'
ok "worker restarts from the ecosystem file only when there is one" 'grep -qx "restart dircomedia-worker --update-env" "$T/restart-args"'
push ecosystem.config.js 'x'; push backend/app/a.py 'x = 11'; run
ok "with an ecosystem file the worker restart reads it (kill_timeout)" 'grep -q "ecosystem.config.js --only dircomedia-worker --update-env" "$T/restart-args"'
ok "syntax is checked by the venv python" '[ -s "$T/syntax" ]'

push backend/app/a.py 'x = 12'; echo '{"c": [{"id":"r"}]}' > "$T/reserved"; run
ok "a busy worker is not even paused" '! synced && [ ! -s "$T/restarts" ] && ! grep -q cancel "$T/trace"'
rm "$T/reserved"; echo '{"c": [{"id":"late"}]}' > "$T/late"; run
ok "a task that slips in during the pause defers, nothing changed, queues resumed" '! synced && [ ! -s "$T/restarts" ] && grep -qx add "$T/trace" && [ ! -f "$T/.dircomedia-worker-quiet" ]'
rm "$T/late"; echo '{"celery@t": []}' > "$T/active"; echo '{"c": [{"eta":"soon"}]}' > "$T/scheduled"; run
ok "a pending retry timer defers" '! synced && [ ! -s "$T/restarts" ]'
rm "$T/scheduled"; : > "$T/active"; run --now
ok "--now restarts even if the worker did not drain" 'synced && grep -qx dircomedia-worker "$T/restarts" && grep -q "did not drain\|--now" "$T/log"'
echo '{"celery@t": []}' > "$T/active"

touch "$T/.dircomedia-worker-quiet"; run
ok "a mark left by a killed run resumes the queues" 'grep -qx add "$T/trace" && [ ! -f "$T/.dircomedia-worker-quiet" ]'
touch "$T/.dircomedia-worker-quiet" "$T/.dircomedia-deploy-paused"; run
ok "also while paused" 'grep -qx add "$T/trace" && [ ! -f "$T/.dircomedia-worker-quiet" ]'
rm "$T/.dircomedia-deploy-paused"; touch "$T/.dircomedia-worker-quiet" "$T/no-add"; run
ok "the mark stays until the worker answers" '[ -f "$T/.dircomedia-worker-quiet" ]'
rm "$T/no-add"; run

push backend/app/schema_sync.py '# x'; run; ok "schema is synced before the restart" '[ "$(grep -n -m1 sync "$T/trace" | cut -d: -f1)" -lt "$(grep -n -m1 "^restart" "$T/trace" | cut -d: -f1)" ]'
push backend/app/a.py 'x = 13'; touch "$T/no-sync"; good=$(head_of "$T/srv"); run
ok "a column the database cannot take rolls back with services untouched" '[ "$(head_of "$T/srv")" = "$good" ] && [ ! -s "$T/restarts" ] && grep -q "new model columns" "$T/log" && [ ! -f "$T/.dircomedia-worker-quiet" ]'
rm "$T/no-sync"

push backend/app/a.py 'x = 16'; git -C "$T/srv" pull -q origin main; echo '{"c": [1]}' > "$T/active"; run
ok "a run that died mid-deploy drains a busy worker instead of walking away" 'grep -q cancel "$T/trace" && [ ! -s "$T/restarts" ]'
echo '{"celery@t": []}' > "$T/active"; run
# the new worker is busy by the time the health check fails
push backend/app/BROKEN 1
printf '#!/bin/sh\n[ ! -f "$HOME/srv/backend/app/BROKEN" ] || { echo "{\\"c\\": [1]}" > "$HOME/active"; exit 1; }\n' > "$T/bin/curl"; run
ok "rollback pauses even a busy worker before restarting it" '[ "$(grep -c "^cancel" "$T/trace")" = 6 ] && grep -q "did not drain before the rollback" "$T/log"'
(cd "$T/dev" && git rm -q backend/app/BROKEN && git commit -qm unbreak2 && git push -q origin main); echo '{"celery@t": []}' > "$T/active"; run

# node version: taken from what is installed, not written in the script
for v in 20.1.0 24.0.0; do mkdir -p "$T/.nvm/versions/node/v$v/bin" "$T/.nvm/alias"; cp "$T/bin/pm2" "$T/.nvm/versions/node/v$v/bin/pm2"; printf 'echo %s >> "$HOME/which"\n' $v | sed -i '1r /dev/stdin' "$T/.nvm/versions/node/v$v/bin/pm2"; done
: > "$T/which"; push backend/app/a.py 'x = 14'; run; ok "newest installed node with pm2 is used" '[ "$(sort -u "$T/which")" = 24.0.0 ]'
echo 20 > "$T/.nvm/alias/default"; : > "$T/which"; push backend/app/a.py 'x = 15'; run; ok "the nvm default alias wins" '[ "$(sort -u "$T/which")" = 20.1.0 ]'

echo "$PASS passed, $FAIL failed"; [ $FAIL = 0 ]
