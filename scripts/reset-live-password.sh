#!/usr/bin/env bash
# Set a new DirCoMedia password on the LIVE server (brain-srv). Run in a terminal:
#   bash ~/dircomedia/scripts/reset-live-password.sh
# The PC's backend/.env is a dev copy: changing it does nothing to dircomedia.com.
# The password is typed on the server, never echoed, logged or passed as an argument.
set -euo pipefail
if [ "${1:-}" != "--on-server" ]; then
  exec ssh -t vinta@2.29.194.240 'bash ~/dircomedia/scripts/reset-live-password.sh --on-server'
fi
export PATH="$HOME/.nvm/versions/node/v22.22.0/bin:$PATH"
cd "$HOME/dircomedia"
read -rsp "New DirCoMedia password (12+ characters, nothing shows as you type): " a; echo
read -rsp "Type it again: " b; echo
[ "$a" = "$b" ] || { echo "They did not match. Nothing was changed."; exit 1; }
[ "${#a}" -ge 12 ] || { echo "Too short (${#a} characters). Nothing was changed."; exit 1; }
printf '%s' "$a" | node scripts/set-master-password.js --write >/dev/null
pm2 restart dircomedia-gateway >/dev/null
sleep 3
code=$(printf '%s' "$a" | curl -s -m 20 -o /dev/null -w '%{http_code}' --data-urlencode password@- http://127.0.0.1:4600/__auth/login || true)
[ "$code" = 302 ] && echo "Done. The new password works. Sign in at https://dircomedia.com" \
  || { echo "Saved, but the sign-in test returned $code. Tell Claude this number."; exit 1; }
