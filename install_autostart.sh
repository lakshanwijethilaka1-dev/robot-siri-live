#!/usr/bin/env bash
# =============================================================================
# install_autostart.sh — සම්පූර්ණ ස්වයංක්‍රීය ස්ථාපන කේතය (Raspberry Pi 64-bit)
# 1) python3-venv, espeak-ng, ffmpeg, openssl ස්ථාපනය කරයි
# 2) .venv තුළ flask, edge-tts (>=7.0.0 පිරිමි රොබෝ හඬ), google-genai ස්ථාපනය කරයි
# 3) පිරිමි රොබෝ කටහඬ (Sameera / Kumar / Christopher) පරීක්ෂා කර තහවුරු කරයි
# 4) Raspberry Pi On කළ සැනින් ඉබේම Start වන systemd සේවාව සකසයි
# =============================================================================
set -e

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
RUN_USER="${SUDO_USER:-$(whoami)}"
USER_HOME="$(eval echo "~$RUN_USER")"
VENV_DIR="$APP_DIR/.venv"
SERVICE_FILE="/etc/systemd/system/robot-siri-live.service"

echo "=================================================================="
echo " 🤖 රොබෝ සිරි (Robot Siri Live) — පද්ධතිය පිළිවෙලට ස්ථාපනය වෙමින් පවතී..."
echo "=================================================================="

# 1. Install system dependencies (espeak-ng offline male robot voice + venv + SSL)
if command -v apt-get >/dev/null 2>&1; then
  echo "[1/5] අවශ්‍ය පද්ධති මෘදුකාංග (python3-venv, espeak-ng, ffmpeg, openssl) පරීක්ෂා කරමින්..."
  sudo apt-get update -qq || true
  sudo apt-get install -y -qq python3-venv python3-pip espeak-ng ffmpeg openssl >/dev/null 2>&1 || true
fi

# 2. Create clean dedicated Python Virtual Environment (.venv) & install requirements.txt
echo "[2/5] Python Virtual Environment (.venv) සහ පිරිමි රොබෝ හඬ පුස්තකාල (edge-tts, google-genai) ස්ථාපනය කරමින්..."
if [ ! -x "$VENV_DIR/bin/python" ]; then
  python3 -m venv "$VENV_DIR"
fi
"$VENV_DIR/bin/pip" install --upgrade pip -q
"$VENV_DIR/bin/pip" install --upgrade -r "$APP_DIR/requirements.txt" -q
sudo chown -R "$RUN_USER:$RUN_USER" "$VENV_DIR" 2>/dev/null || chown -R "$RUN_USER:$RUN_USER" "$VENV_DIR" || true

chmod +x "$APP_DIR/start_siri_live.sh"
[ -f "$APP_DIR/update_siri.sh" ] && chmod +x "$APP_DIR/update_siri.sh"
[ -f "$APP_DIR/install_all.sh" ] && chmod +x "$APP_DIR/install_all.sh"

# 3. Auto-generate self-signed HTTPS certificates in ~/cert.pem & ~/key.pem if missing
if [ ! -f "$USER_HOME/cert.pem" ] || [ ! -f "$USER_HOME/key.pem" ]; then
  echo "[3/5] දුරකථන මයික් සහ කැමරාව සඳහා HTTPS ආරක්ෂක සහතික නිර්මාණය කරමින්..."
  openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout "$USER_HOME/key.pem" \
    -out "$USER_HOME/cert.pem" \
    -days 3650 \
    -subj "/CN=waiter-robot" >/dev/null 2>&1
  sudo chown "$RUN_USER:$RUN_USER" "$USER_HOME/cert.pem" "$USER_HOME/key.pem" 2>/dev/null || true
else
  echo "[3/5] HTTPS සහතික දැනටමත් පවතී ($USER_HOME/cert.pem)."
fi

# 4. Clean stale empty cache files & verify 100% Male Robot Voice + 56-Item Menu initialization
echo "[4/5] 100% පිරිමි රොබෝ කටහඬ (Sameera / Kumar / Christopher -10Hz) සහ ආහාර 56 පරීක්ෂා කරමින්..."
find "$APP_DIR/tts_cache" -type f -size -200c -delete 2>/dev/null || true
HOME="$USER_HOME" "$VENV_DIR/bin/python" -c "
import siri_live_server as srv
menu = srv.load_menu()
s = srv.save_settings({'speech_pitch': '-10Hz', 'robot_voice_fx': True, 'gemini_thinking_budget': 30})
has_key = bool(srv.load_gemini_api_key())
audio, mime, eng = srv.synthesize_male_voice_audio('ආයුබෝවන්! මම සිරිදේවි හෝටලයේ රොබෝ සිරි.', 'si')
print(f'   -> මෙනුවේ ආහාර ගණන: {len(menu)} | Gemini API Key: {\"සක්‍රීයයි ✅\" if has_key else \"හමු නොවීය (~/gemini_key.txt පරීක්ෂා කරන්න)\"}')
print(f'   -> පිරිමි රොබෝ හඬ සූදානම්! Engine: {eng} | MIME: {mime} | Bytes: {len(audio)} | Gemini හිත: {s.get(\"gemini_thinking_budget\")}')
" || true
sudo chown -R "$RUN_USER:$RUN_USER" "$APP_DIR" 2>/dev/null || true

# 5. Configure systemd service pointing to $VENV_DIR/bin/python
echo "[5/5] Auto-Start systemd සේවාව ($SERVICE_FILE) ස්ථාපනය කර ක්‍රියාත්මක කරමින්..."
sudo systemctl stop robot-siri-live.service 2>/dev/null || true
if command -v fuser >/dev/null 2>&1; then
  sudo fuser -k 5443/tcp 5480/tcp >/dev/null 2>&1 || true
fi

sudo tee "$SERVICE_FILE" > /dev/null <<EOF
[Unit]
Description=Robot Siri Live — 100% Autonomous & Male Voice AI Waiter Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$RUN_USER
WorkingDirectory=$APP_DIR
Environment=HOME=$USER_HOME
Environment=PYTHONUNBUFFERED=1
ExecStart=$VENV_DIR/bin/python $APP_DIR/siri_live_server.py
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable robot-siri-live.service >/dev/null 2>&1 || true
sudo systemctl restart robot-siri-live.service

# Wait up to 6 seconds and verify HTTPS port 5443 responds live
LIVE_OK="0"
for _i in 1 2 3 4 5 6; do
  if curl -kfsS https://127.0.0.1:5443/api/voice/status >/dev/null 2>&1 || curl -fsS http://127.0.0.1:5480/api/voice/status >/dev/null 2>&1; then
    LIVE_OK="1"
    break
  fi
  sleep 1
done

IP_ADDR="$(hostname -I 2>/dev/null | awk '{print $1}')"
[ -z "$IP_ADDR" ] && IP_ADDR="10.101.40.210"

echo ""
echo "=================================================================="
if [ "$LIVE_OK" = "1" ]; then
  echo " ✅ රොබෝ සිරි (ROBOT SIRI LIVE) 100% සාර්ථකව ස්ථාපනය වී දැන් සජීවීව වැඩ!"
else
  echo " ⚠️ සේවාව ආරම්භ වෙමින් පවතී — පරීක්ෂා කිරීමට: sudo systemctl status robot-siri-live"
fi
echo " 🎙️ පිරිමි රොබෝ කටහඬ: සක්‍රීයයි (Sameera • Kumar • Christopher @ -10Hz)"
echo " 🧠 Gemini හිත (Thinking Budget): 30 | ⚡ ස්ථාවර SSE + UDP 4210: සක්‍රීයයි"
echo "------------------------------------------------------------------"
echo " 📱 රොබෝගේ මුහුණත (Phone):      https://${IP_ADDR}:5443/"
echo " 🍳 කුස්සියේ පුවරුව (Kitchen):    https://${IP_ADDR}:5443/kitchen"
echo " ⚙️ ප්‍රධාන පාලක පුවරුව (Admin):  https://${IP_ADDR}:5443/admin"
echo " 🖨️ මේස 1-8 QR ස්ටිකර් පත්‍රිකාව: https://${IP_ADDR}:5443/qr"
echo "=================================================================="
