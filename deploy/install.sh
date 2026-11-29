#!/usr/bin/env bash
# Install or update Faultline on a fresh Debian 13 / Ubuntu 24.04 VM or LXC container (needs Python >= 3.12).
# Run as root:   REPO_URL=... BRANCH=main bash deploy/install.sh
# Re-running it updates the checkout, the dependencies and restarts the service.
set -euo pipefail

REPO_URL="${REPO_URL:-git@github.com:yannickbohrer/hackatum-2026.git}"   # private: a deploy key for the faultline user
BRANCH="${BRANCH:-main}"
APP=/opt/faultline
DATA=/var/lib/faultline

[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }

apt-get update -qq
apt-get install -y -qq python3 python3-venv git openssh-client ca-certificates curl >/dev/null
python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || { echo "Python >= 3.12 required (use Debian 13 or Ubuntu 24.04)" >&2; exit 1; }

id faultline >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --create-home --shell /usr/sbin/nologin faultline
install -d -o faultline -g faultline "$DATA" "$DATA/cache"

if [ -d "$APP/.git" ]; then
  runuser -u faultline -- git -C "$APP" fetch --quiet origin "$BRANCH"
  runuser -u faultline -- git -C "$APP" checkout --quiet "$BRANCH"
  runuser -u faultline -- git -C "$APP" pull --quiet --ff-only origin "$BRANCH"
else
  install -d -o faultline -g faultline "$APP"
  runuser -u faultline -- git clone --quiet --branch "$BRANCH" "$REPO_URL" "$APP"
fi

runuser -u faultline -- python3 -m venv "$APP/.venv"
runuser -u faultline -- "$APP/.venv/bin/pip" install --quiet -r "$APP/requirements.txt"
runuser -u faultline -- "$APP/.venv/bin/pip" install --quiet --no-deps -e "$APP"
runuser -u faultline -- install -d "$APP/out"

install -d -m 750 -o root -g faultline /etc/faultline
if [ ! -f /etc/faultline/env ]; then
  install -m 640 -o root -g faultline /dev/null /etc/faultline/env
  cat > /etc/faultline/env <<'ENV'
# One of these; the CHECK24 gateway key wins when both are set.
#LLM_API_KEY=
#GEMINI_API_KEY=
# Timeline points analysed in parallel (default: half the cores, at most 4; each needs a few GB of RAM)
#FAULTLINE_TIMELINE_JOBS=3
ENV
  echo "put the LLM key into /etc/faultline/env, then: systemctl restart faultline"
fi

install -m 644 "$APP/deploy/faultline.service" /etc/systemd/system/faultline.service
systemctl daemon-reload
systemctl enable --now faultline >/dev/null
systemctl restart faultline
sleep 2
systemctl --no-pager --lines=5 status faultline || true
curl -fsS -o /dev/null -w "local check: HTTP %{http_code}\n" http://127.0.0.1:8724/ || echo "local check failed: journalctl -u faultline"
