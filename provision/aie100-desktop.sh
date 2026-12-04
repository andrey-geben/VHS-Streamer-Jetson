#!/bin/bash
# Create a VHS-Streamer desktop shortcut and login autostart on AIE100.
# Run as root: sudo bash aie100-desktop.sh
set -e

USER_NAME="${VHS_DESKTOP_USER:-admin}"
HOME_DIR="/home/${USER_NAME}"
DESKTOP_DIR="${HOME_DIR}/Desktop"
AUTOSTART_DIR="${HOME_DIR}/.config/autostart"
ICON_DIR="${HOME_DIR}/.local/share/icons"
mkdir -p "${DESKTOP_DIR}" "${AUTOSTART_DIR}" "${ICON_DIR}"

if [ -f /tmp/vhs-streamer-icon.png ]; then
  install -m 644 -o "${USER_NAME}" -g "${USER_NAME}" \
    /tmp/vhs-streamer-icon.png "${ICON_DIR}/vhs-streamer.png"
fi
ICON="${ICON_DIR}/vhs-streamer.png"
[ -f "${ICON}" ] || ICON="chromium-browser"

cat > "${DESKTOP_DIR}/VHS-Streamer.desktop" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=VHS-Streamer
Comment=Открыть веб-интерфейс VHS-Streamer
Exec=xdg-open http://127.0.0.1:8000
Icon=${ICON}
Terminal=false
Categories=AudioVideo;Network;
StartupNotify=true
EOF

cat > "${AUTOSTART_DIR}/vhs-streamer-ui.desktop" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=VHS-Streamer UI
Comment=Открыть VHS-Streamer после входа
Exec=sh -c "sleep 15; xdg-open http://127.0.0.1:8000"
Icon=${ICON}
Terminal=false
X-GNOME-Autostart-enabled=true
EOF

chmod 755 "${DESKTOP_DIR}/VHS-Streamer.desktop"
chmod 644 "${AUTOSTART_DIR}/vhs-streamer-ui.desktop"
chown -R "${USER_NAME}:${USER_NAME}" "${DESKTOP_DIR}" "${AUTOSTART_DIR}" "${ICON_DIR}"
command -v gio >/dev/null 2>&1 && \
  sudo -u "${USER_NAME}" gio set "${DESKTOP_DIR}/VHS-Streamer.desktop" metadata::trusted true 2>/dev/null || true

cat > /etc/systemd/system/vhs-streamer.service <<'EOF'
[Unit]
Description=VHS-Streamer (AIE100 native)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=admin
Group=admin
WorkingDirectory=/opt/vhs-streamer
Environment=VHS_ANALOG_SUPPORT=0
ExecStart=/opt/vhs-streamer/.venv/bin/python app.py
Restart=always
RestartSec=5
TimeoutStopSec=15

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable vhs-streamer.service
echo "VHS-Streamer desktop shortcut and autostart installed for ${USER_NAME}"
