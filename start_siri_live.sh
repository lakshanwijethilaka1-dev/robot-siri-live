#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

# Generate self-signed HTTPS cert automatically if ~/cert.pem isn't present
if [ ! -f "$HOME/cert.pem" ] && [ ! -f "$DIR/cert.pem" ]; then
  echo "Generating self-signed HTTPS certificate for Phone Mic & Camera..."
  openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout "$DIR/key.pem" -out "$DIR/cert.pem" -days 3650 \
    -subj "/CN=waiter-robot" >/dev/null 2>&1
fi

# Stop any previous instance of siri_live_server.py cleanly
pkill -f "siri_live_server.py" 2>/dev/null || true
sleep 0.5

nohup /usr/bin/python3 "$DIR/siri_live_server.py" > "$DIR/siri_live.log" 2>&1 &
PID=$!
sleep 1.2

IP=$(hostname -I 2>/dev/null | awk '{print $1}')
[ -z "$IP" ] && IP="10.101.40.210"

echo "=========================================================="
echo " ✅ ROBOT SIRI LIVE SYSTEM STARTED (PID: $PID)"
echo "----------------------------------------------------------"
echo " 📱 1. Customer / Robot Head (Phone): https://${IP}:5443/"
echo " 🍳 2. Kitchen Display (KDS):         http://${IP}:5480/kitchen"
echo " ⚙️  3. Admin & Menu Manager:          https://${IP}:5443/admin"
echo "=========================================================="
