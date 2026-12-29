#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

# Ensure dedicated .venv with edge-tts>=7.0.0 & google-genai exists
if [ ! -x "$DIR/.venv/bin/python" ]; then
  echo "[Robot Siri] Creating .venv and installing Male Robot Voice & Gemini packages..."
  python3 -m venv "$DIR/.venv"
  "$DIR/.venv/bin/pip" install --upgrade pip -q
  "$DIR/.venv/bin/pip" install --upgrade -r "$DIR/requirements.txt" -q
fi

# Generate self-signed HTTPS cert automatically if ~/cert.pem isn't present
if [ ! -f "$HOME/cert.pem" ] && [ ! -f "$DIR/cert.pem" ]; then
  echo "[Robot Siri] Generating self-signed HTTPS certificate for Phone Mic & Camera..."
  openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout "$DIR/key.pem" -out "$DIR/cert.pem" -days 3650 \
    -subj "/CN=waiter-robot" >/dev/null 2>&1
fi

# Stop any previous instance cleanly
pkill -f "siri_live_server.py" 2>/dev/null || true
sleep 0.4

nohup "$DIR/.venv/bin/python" "$DIR/siri_live_server.py" > "$DIR/siri_live.log" 2>&1 &
PID=$!
sleep 1.2

IP=$(hostname -I 2>/dev/null | awk '{print $1}')
[ -z "$IP" ] && IP="10.101.40.210"

echo "=========================================================="
echo " ✅ රොබෝ සිරි පද්ධතිය ක්‍රියාත්මකයි (PID: $PID)"
echo "----------------------------------------------------------"
echo " 📱 1. රොබෝ මුහුණත (සිං/தமி/EN): https://${IP}:5443/"
echo " 🍳 2. කුස්සියේ පුවරුව (සිංහල):   https://${IP}:5443/kitchen"
echo " ⚙️  3. ඇඩ්මින් පුවරුව (සිංහල):    https://${IP}:5443/admin"
echo "=========================================================="
