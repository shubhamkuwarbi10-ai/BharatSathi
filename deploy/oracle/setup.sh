#!/usr/bin/env bash
# Sets up BharatSathi on a fresh Ubuntu 24.04 server: Oracle Cloud's Always Free Arm VM
# (VM.Standard.A1.Flex) or any other Ubuntu 24.04 machine. README, "Deploy (Oracle Cloud, Always Free)".
#
#   bash deploy/oracle/setup.sh [host name]
#
# Run it as the normal user (ubuntu) from the code folder. It installs Python's venv and Caddy from
# Ubuntu's own packages, the app with piper-tts, the priyamvada voice and its fixed lines, a systemd
# service (uvicorn on 127.0.0.1:8000) and Caddy in front on ports 80 and 443.
# With a host name (e.g. 129-154-1-2.sslip.io, a free name that points to the server's IP) Caddy
# gets an HTTPS certificate for it; without one the app is served on plain http://<IP>.
# Running it again updates the app and keeps the database (bharatsathi.db in the code folder).
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
HOST="${1:-}"
cd "$APP_DIR"

echo "== packages"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-venv python3-pip caddy iptables-persistent

echo "== app, voice and fixed lines"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt piper-tts==1.9.3
.venv/bin/python -m piper_tts.download_voices hi_IN-priyamvada-medium --data-dir models/piper
.venv/bin/python -m backend.tts_premake

echo "== service"
sudo tee /etc/systemd/system/bharatsathi.service >/dev/null <<EOF
[Unit]
Description=BharatSathi (FastAPI + Piper voice)
After=network-online.target

[Service]
User=$USER
WorkingDirectory=$APP_DIR
# auto = Claude when ANTHROPIC_API_KEY is set in $APP_DIR/.env (never in this file), else offline rules.
Environment=LLM_PROVIDER=auto
EnvironmentFile=-$APP_DIR/.env
ExecStart=$APP_DIR/.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now bharatsathi
sudo systemctl restart bharatsathi

echo "== Caddy in front (ports 80 and 443)"
SITE="${HOST:-:80}"
sudo tee /etc/caddy/Caddyfile >/dev/null <<EOF
$SITE {
	encode gzip
	reverse_proxy 127.0.0.1:8000
}
EOF
sudo systemctl reload caddy || sudo systemctl restart caddy

echo "== firewall on the server"
# Oracle's Ubuntu images refuse every port but 22 in iptables. Open 80 and 443 before that rule.
# (Oracle's own network rules must ALSO allow them: README, "Deploy (Oracle Cloud, Always Free)", step 3.)
for port in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT 1 -p tcp --dport "$port" -m state --state NEW -j ACCEPT
done
sudo netfilter-persistent save >/dev/null

echo "== check"
for i in $(seq 1 30); do
  curl -fsS http://127.0.0.1:8000/api/health >/dev/null && break
  sleep 1
done
curl -fsS http://127.0.0.1:8000/api/tts && echo
if [ -n "$HOST" ]; then
  echo "Done. Open: https://$HOST"
else
  echo "Done. Open: http://<this server's public IP>"
fi
