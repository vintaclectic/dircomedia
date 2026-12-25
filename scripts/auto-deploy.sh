#!/usr/bin/env bash
# auto-deploy.sh — runs ON brain-srv every 2 minutes (cron). `main` on GitHub is the only way
# code reaches the live DirCoMedia: push to main → this pulls it, checks it, restarts what
# changed, checks health, and rolls back by itself if the app is unwell.
#
# Install (once; runs the copy that is on main, then adds the cron line):
#   cd ~/dircomedia && git fetch origin main && git show origin/main:scripts/auto-deploy.sh | bash -s -- --install
#
#   pause:  touch ~/.dircomedia-deploy-paused     resume: rm ~/.dircomedia-deploy-paused
#   log:    ~/logs/dircomedia-deploy.log          every deploy also writes a Work Journal row
#   now:    bash ~/dircomedia/scripts/auto-deploy.sh --now   (ignores a busy worker / a bad mark)
#   drain:  the worker takes no new task from before the code changes until its restart
#   undo:   crontab -e, delete the #DIRCOMEDIA-AUTODEPLOY# line
#
# Everything sits in functions so that replacing this file mid-run cannot change what runs.

set -uo pipefail
export PATH="$PATH:/usr/local/bin:/usr/bin:/bin"

# The nvm bin directory that has pm2: the default alias first, else the newest. No version is written here.
use_node(){
  local want d
  want=$(cat "$HOME/.nvm/alias/default" 2>/dev/null); want=${want#v}
  for d in "$HOME/.nvm/versions/node/v${want:-none}" "$HOME/.nvm/versions/node/v${want:-none}".* \
           $(ls -d "$HOME"/.nvm/versions/node/v* 2>/dev/null | sort -rV); do
    [ -x "$d/bin/pm2" ] && { export PATH="$d/bin:$PATH"; return 0; }
  done
  return 0
}

log(){ echo "$(date -Iseconds) $*" >> "$LOGF"; echo "$*"; }

journal(){ # result, summary
  [ -f "$WORKLOG" ] || return 0
  node "$WORKLOG" --project DirCoMedia --agent auto-deploy --phase "deploy ${NEW:0:7}" \
    --summary "$2" --result "$1" >/dev/null 2>&1 || true
}

changed(){ echo "$CHANGED" | grep -qE "$1"; }

# A worker task interrupted by a restart is redelivered (task_acks_late), and a redelivered
# post is a risk to the account. So the worker stops taking tasks BEFORE any code changes, and
# stays that way until it is restarted or the deploy gives up. Queued tasks wait in Redis.
celery_ctl(){ (cd "$REPO/backend" && timeout 40 .venv/bin/python -m celery -A app.workers.celery_app "$@" 8>&- 9>&-); }

# Nothing running, reserved, or waiting on a retry timer. No answer counts as busy.
worker_idle(){
  local what
  for what in active reserved scheduled; do
    celery_ctl inspect "$what" --json -t 5 2>/dev/null | tail -1 \
      | python3 -I -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d and not any(d.values()) else 1)' 2>/dev/null \
      || return 1
  done
}

resume_worker(){
  [ -f "$QUIET" ] || return 0
  local q ok=1
  for q in $QUEUES; do celery_ctl control add_consumer "$q" -t 5 >/dev/null 2>&1 || ok=0; done
  # the mark stays until the worker has answered, so a later run tries again
  [ $ok = 1 ] && { rm -f "$QUIET"; log "worker takes tasks again"; return 0; }
  log "WARNING: could not resume the worker's queues; retrying on the next run"; return 1
}

quiesce_worker(){ # "drain": pause it even if it is busy now, and wait for it
  [ "$(pm2 pid dircomedia-worker 2>/dev/null | head -1)" -gt 0 ] 2>/dev/null || return 0
  local q end=$((SECONDS + DRAIN_SECS))
  # A worker already busy is left alone: pausing it would hold up other posts for nothing.
  [ "${1:-}" = drain ] || worker_idle || return 1
  touch "$QUIET"
  for q in $QUEUES; do celery_ctl control cancel_consumer "$q" -t 5 >/dev/null 2>&1 || return 1; done
  while :; do
    sleep "$DRAIN_POLL"   # a message already on its way shows up before we look
    worker_idle && return 0
    [ $SECONDS -lt $end ] || return 1
  done
}

# The API is healthy only when /health answers AND pm2's own process holds the port
# (an orphan holding the port would answer with the old code).
healthy(){
  local i pid
  for i in $(seq 1 "$HEALTH_TRIES"); do
    pid=$(pm2 pid dircomedia-api 2>/dev/null | head -1)
    if [ "${pid:-0}" -gt 0 ] 2>/dev/null \
       && curl -fs -m 3 -o /dev/null "$API_HEALTH" \
       && ss -ltnp 2>/dev/null | grep -q "pid=$pid,"; then return 0; fi
    sleep 3
  done
  return 1
}

restart(){
  local args=("$1")
  [ "$1" = dircomedia-worker ] && [ -f "$REPO/ecosystem.config.js" ] && args=("$REPO/ecosystem.config.js" --only "$1")
  pm2 restart "${args[@]}" --update-env >/dev/null 2>&1 8>&- 9>&- || return 1
  # a restarted worker listens on all its queues again
  [ "$1" = dircomedia-worker ] && rm -f "$QUIET"
  log "restarted $1"; RESTARTED="$RESTARTED $1"
}

install_deps(){
  if changed '^backend/requirements.*\.txt$'; then
    (cd "$REPO/backend" && .venv/bin/pip install -q -r requirements.txt) >>"$LOGF" 2>&1 || return 1
  fi
  if changed '^frontend/package(-lock)?\.json$'; then
    (cd "$REPO/frontend" && npm ci --no-audit --no-fund --loglevel=error) >>"$LOGF" 2>&1 || return 1
  fi
  if changed '^frontend/'; then
    (cd "$REPO/frontend" && npm run build) >>"$LOGF" 2>&1 || return 1
  fi
}

# Columns a model has and the database lacks (create_all never adds them).
sync_schema(){
  changed '^backend/(app/|requirements)' && [ -f "$REPO/backend/app/schema_sync.py" ] || return 0
  (cd "$REPO/backend" && timeout 120 .venv/bin/python -m app.schema_sync) >>"$LOGF" 2>&1
}

restart_changed(){
  if changed "$BACKEND_RE"; then
    local app
    for app in dircomedia-api dircomedia-worker dircomedia-beat; do
      pm2 describe "$app" >/dev/null 2>&1 && { restart "$app" || return 1; }
    done
  fi
  changed '^frontend/' && { restart dircomedia-frontend || return 1; }
  changed "$GATEWAY_RE" && { restart dircomedia-gateway || return 1; }
  return 0
}

# Every restarted service must keep the same process for a while: a crash loop changes it.
stayed_up(){
  local app before=()
  for app in $RESTARTED; do before+=("$app:$(pm2 pid "$app" 2>/dev/null | head -1)"); done
  [ ${#before[@]} = 0 ] && return 0
  sleep "$SETTLE"
  for app in "${before[@]}"; do
    [ "${app#*:}" -gt 0 ] 2>/dev/null && [ "$(pm2 pid "${app%:*}" 2>/dev/null | head -1)" = "${app#*:}" ] || { log "${app%:*} did not stay up"; return 1; }
  done
}

mark(){ echo "$1" > "$DONE_FILE"; }

rollback(){
  log "ROLLBACK to ${OLD:0:7}: $1"
  echo "$NEW" > "$BAD"
  git reset -q --keep "$OLD" || { log "ROLLBACK FAILED: could not reset to ${OLD:0:7}"; journal failed "rollback of ${NEW:0:7} failed: $1"; exit 1; }
  install_deps || log "WARNING: rebuilding the previous version failed"
  # nothing restarted yet means the services still run the previous code: leave them be
  if [ -n "$RESTARTED" ]; then
    changed "$BACKEND_RE" && { quiesce_worker drain || log "WARNING: the worker did not drain before the rollback restart"; }
    restart_changed
    healthy && log "previous version restored and healthy" || log "WARNING: still unhealthy after rollback"
  fi
  mark "$OLD"
  journal failed "rolled back ${NEW:0:7} to ${OLD:0:7}: $1"
  exit 1
}

deploy(){
  git fetch -q origin main 2>>"$LOGF" || { log "fetch failed"; exit 1; }
  local head
  head=$(git rev-parse HEAD); NEW=$(git rev-parse origin/main)
  # OLD is the last version that finished deploying. It differs from HEAD only when a run
  # was interrupted (reboot, kill, busy worker), and then the work is done again.
  OLD=$(cat "$DONE_FILE" 2>/dev/null); git cat-file -e "${OLD:-none}^{commit}" 2>/dev/null || OLD=$head
  [ "$head" = "$NEW" ] && [ "$OLD" = "$NEW" ] && exit 0
  # main is already inside HEAD: nothing to bring over
  [ "$head" != "$NEW" ] && git merge-base --is-ancestor "$NEW" "$head" && exit 0
  # a commit that already failed is not retried every 2 minutes; it waits for main to move on
  [ $NOW = 0 ] && [ "$(cat "$BAD" 2>/dev/null)" = "$NEW" ] && exit 0

  local dirty
  dirty=$(git status --porcelain --untracked-files=no)
  if [ -n "$dirty" ]; then
    [ -f "$STATE/dircomedia-deploy-dirty" ] || { log "REFUSED: hand edits on the server checkout: $(echo "$dirty" | head -5 | tr '\n' ' ')"; touch "$STATE/dircomedia-deploy-dirty"; }
    exit 0
  fi
  rm -f "$STATE/dircomedia-deploy-dirty"

  # Server-only commits are dropped only when they carry no content of their own (the old
  # `git pull` merge commits): HEAD's files are exactly those of a commit main already has.
  if ! git merge-base --is-ancestor "$head" "$NEW"; then
    local base
    base=$(git merge-base "$head" "$NEW") || { log "REFUSED: no history in common with main"; exit 0; }
    if [ "$(git rev-parse "$head^{tree}")" != "$(git rev-parse "$base^{tree}")" ]; then
      log "REFUSED: server HEAD ${head:0:7} has changes main does not have — push them to GitHub first"; exit 0
    fi
    git branch -f "backup/pre-deploy-${head:0:7}" "$head" || exit 1
    log "server-only merge commits carry no content; kept as backup/pre-deploy-${head:0:7}"
  fi

  CHANGED=$(git diff --name-only "$OLD" "$NEW")
  # --now, or an earlier run that died after moving the code: old services already see new files,
  # so a busy worker is waited for, not left running
  local how=""
  { [ $NOW = 1 ] || [ "$head" != "$OLD" ]; } && how=drain
  if changed "$BACKEND_RE" && ! quiesce_worker $how; then
    if [ $NOW = 0 ]; then
      log "waiting: the worker is busy (or did not answer); ${NEW:0:7} deploys on a later run"; exit 0
    fi
    log "WARNING: --now restarts a worker that did not drain"
  fi

  mark "$OLD"
  log "deploying ${OLD:0:7} → ${NEW:0:7}: $(git log -1 --format=%s "$NEW" | cut -c1-120)"
  git reset -q --keep "$NEW" || { log "could not move to ${NEW:0:7}"; exit 1; }

  local f PY="$REPO/backend/.venv/bin/python"   # the interpreter that will run the code
  for f in $(echo "$CHANGED" | grep -E '^backend/.*\.py$'); do
    [ -f "$f" ] && { "$PY" -I -c 'import ast,sys; ast.parse(open(sys.argv[1],"rb").read())' "$f" 2>>"$LOGF" || rollback "syntax error in $f"; }
  done
  for f in $(echo "$CHANGED" | grep -E "$GATEWAY_RE"); do
    [ -f "$f" ] && { node --check "$f" 2>>"$LOGF" || rollback "syntax error in $f"; }
  done

  install_deps || rollback "dependency install or frontend build failed"
  sync_schema || rollback "the database cannot take the new model columns"
  restart_changed || rollback "a service did not restart"
  healthy || rollback "API not healthy after deploy"
  stayed_up || rollback "a restarted service did not stay up"
  changed '^ecosystem\.config\.js$' && log "NOTE: ecosystem.config.js changed; only the worker's pm2 definition is re-applied, when it restarts"

  rm -f "$BAD"; mark "$NEW"
  log "DEPLOYED ${NEW:0:7}"
  journal success "auto-deployed ${OLD:0:7} to ${NEW:0:7}, API healthy"
}

install_cron(){
  local line="*/2 * * * * /bin/bash $REPO/scripts/auto-deploy.sh >/dev/null 2>&1 #DIRCOMEDIA-AUTODEPLOY#"
  [ -f "$REPO/scripts/auto-deploy.sh" ] || { log "not installing cron: the deploy did not bring the script"; exit 1; }
  crontab -l 2>/dev/null | grep -q '#DIRCOMEDIA-AUTODEPLOY#' && { log "cron line already present"; return 0; }
  local current
  current=$(crontab -l) || { log "not installing cron: could not read the crontab"; exit 1; }
  printf '%s\n%s\n' "$current" "$line" | crontab - && log "cron line installed"
}

main(){
  REPO="${REPO:-$HOME/dircomedia}"
  STATE="${STATE:-$HOME}"
  LOGF="${LOGF:-$HOME/logs/dircomedia-deploy.log}"
  WORKLOG="${WORKLOG:-$HOME/vintinuum-api/worklog.js}"
  API_HEALTH="${API_HEALTH:-http://127.0.0.1:8000/health}"
  HEALTH_TRIES="${HEALTH_TRIES:-30}"
  SETTLE="${SETTLE:-20}"
  BACKEND_RE='^(backend/(app/|brand_configs/|autopilot\.py|requirements[^/]*\.txt)|scripts/start-(api|worker|beat)\.sh)'
  GATEWAY_RE='^(gateway|auth|login-page)\.js$'
  DONE_FILE="$STATE/.dircomedia-deployed"; RESTARTED=""
  BAD="$STATE/.dircomedia-deploy-bad"
  NOW=0; local install=0
  case "${1:-}" in --now) NOW=1 ;; --install) install=1 ;; esac
  mkdir -p "$(dirname "$LOGF")"
  exec 9>"$STATE/.dircomedia-deploy.lock"; flock -n 9 || exit 0
  # same lock as dircomedia-guard.sh, so it does not "heal" services in the middle of a deploy
  exec 8>"$STATE/.dircomedia-guard.lock"; flock -n 8 || exit 0
  QUIET="$STATE/.dircomedia-worker-quiet"; QUEUES="content video distribution"
  DRAIN_SECS="${DRAIN_SECS:-180}"; DRAIN_POLL="${DRAIN_POLL:-2}"
  use_node
  command -v pm2 >/dev/null || { log "REFUSED: pm2 not found"; exit 1; }
  cd "$REPO" || exit 1
  # however this run ends, the worker is not left deaf; the call here covers a run that was killed
  trap resume_worker EXIT
  resume_worker
  [ -f "$STATE/.dircomedia-deploy-paused" ] && exit 0
  if [ $install = 1 ]; then
    ( trap resume_worker EXIT; deploy ) || exit 1
    install_cron
  else
    deploy
  fi
  exit 0
}

main "$@"
