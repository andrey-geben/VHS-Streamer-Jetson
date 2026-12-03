#!/bin/bash
# Non-interactive installation of VHS-Streamer on a Jetson node.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
IMAGE="vhs-streamer-jetson:latest"
NAME="vhs-streamer"
CONFIG_DIR="$ROOT/VHS-Streamer"

if ! command -v docker >/dev/null 2>&1; then
  echo "[!] Docker is required"
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "[!] Docker daemon is not running"
  exit 1
fi

cd "$ROOT"
if [ ! -f "$CONFIG_DIR/config.yaml" ]; then
  cp "$CONFIG_DIR/config.example.yaml" "$CONFIG_DIR/config.yaml"
fi
mkdir -p "$CONFIG_DIR/logs" "$CONFIG_DIR/archive"

docker build -t "$IMAGE" .

docker rm -f "$NAME" >/dev/null 2>&1 || true

RUNTIME_ARGS=(--privileged)
if docker info 2>/dev/null | grep -qi nvidia; then
  RUNTIME_ARGS=(--runtime nvidia --privileged)
fi

docker run -d \
  --name "$NAME" \
  --restart unless-stopped \
  --network host \
  -e VHS_ANALOG_SUPPORT=0 \
  "${RUNTIME_ARGS[@]}" \
  -v "$CONFIG_DIR/config.yaml:/app/config.yaml" \
  -v "$CONFIG_DIR/mediamtx.yml:/app/mediamtx.yml" \
  -v "$CONFIG_DIR/archive:/app/archive" \
  -v "$CONFIG_DIR/logs:/app/logs" \
  "$IMAGE"

cat > /etc/systemd/system/vhs-streamer.service <<EOF
[Unit]
Description=VHS-Streamer (Jetson)
After=network-online.target docker.service
Requires=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/docker start $NAME
ExecStop=/usr/bin/docker stop $NAME
TimeoutStartSec=60

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable vhs-streamer.service
systemctl restart vhs-streamer.service
sleep 3
curl -fsS --max-time 5 http://127.0.0.1:8000/health >/dev/null
echo "[OK] VHS-Streamer installed and started on port 8000"
