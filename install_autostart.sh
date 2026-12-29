#!/usr/bin/env bash
# =============================================================================
# install_autostart.sh — 1-Command Auto-Boot Installer for Raspberry Pi
# Starts Robot Siri Live automatically whenever Raspberry Pi powers ON!
# =============================================================================
set -e

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
RUN_USER="${SUDO_USER:-$(whoami)}"
USER_HOME="$(eval echo "~$RUN_USER")"
SERVICE_FILE="/etc/systemd/system/robot-siri-live.service"

chmod +x "$APP_DIR/start_siri_live.sh"

# Auto-generate self-signed HTTPS certificates in ~/cert.pem & ~/key.pem if missing
if [ ! -f "$USER_HOME/cert.pem" ] || [ ! -f "$USER_HOME/key.pem" ]; then
  echo "[Robot Siri] Generating HTTPS certificates for Phone Mic & Camera..."
  openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout "$USER_HOME/key.pem" \
    -out "$USER_HOME/cert.pem" \
    -days 3650 \
    -subj "/CN=waiter-robot"
  chown "$RUN_USER:$RUN_USER" "$USER_HOME/cert.pem" "$USER_HOME/key.pem"
fi

echo "[Robot Siri] Installing systemd auto-start service ($SERVICE_FILE)..."
sudo tee "$SERVICE_FILE" > /dev/null <<EOF
[Unit]
Description=Robot Siri Live — 100% Autonomous & Full Voice AI Waiter Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$RUN_USER
WorkingDirectory=$APP_DIR
Environment=HOME=$USER_HOME
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 $APP_DIR/siri_live_server.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable robot-siri-live.service
sudo systemctl restart robot-siri-live.service

IP_ADDR="$(hostname -I | awk '{print $1}')"
echo ""
echo "=================================================================="
echo " ✅ ROBOT SIRI AUTO-START INSTALLED & RUNNING!"
echo " (Raspberry Pi එක On කළ සැනින් දැන් රොබෝ සිරි ඉබේම Start වේ!)"
echo "------------------------------------------------------------------"
echo " 📱 Robot Phone Head (Live AI): https://${IP_ADDR}:5443/"
echo " 🍳 Kitchen Display (KDS):      https://${IP_ADDR}:5443/kitchen"
echo " ⚙️ Admin & Teaching Mode:      https://${IP_ADDR}:5443/admin"
echo " 📲 Print 8-Table QR Stickers:  https://${IP_ADDR}:5443/qr"
echo "=================================================================="
