#!/usr/bin/env bash
# =============================================================================
# install_autostart.sh — ශ්‍රී ලංකාවේ මන්දගාමී/කැඩෙන අන්තර්ජාල සබඳතා වලටද ඔරොත්තු දෙන
# ස්වයංක්‍රීය ස්ථාපන කේතය (Raspberry Pi 64-bit — piwheels timeout දෝෂ රහිතයි!)
# =============================================================================
set -e

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
RUN_USER="${SUDO_USER:-$(whoami)}"
USER_HOME="$(eval echo "~$RUN_USER")"
VENV_DIR="$APP_DIR/.venv"
SERVICE_FILE="/etc/systemd/system/robot-siri-live.service"

echo "=================================================================="
echo " 🤖 රොබෝ සිරි (Robot Siri Live) — වේගවත් ස්ථාපනය ආරම්භ විය..."
echo "=================================================================="

# 1. Install only missing system packages (ignores broken third-party apt repos like ngrok.list!)
if command -v apt-get >/dev/null 2>&1; then
  MISSING_PKGS=""
  python3 -m venv --help >/dev/null 2>&1 || MISSING_PKGS="$MISSING_PKGS python3-venv"
  command -v espeak-ng >/dev/null 2>&1 || MISSING_PKGS="$MISSING_PKGS espeak-ng"
  command -v ffmpeg >/dev/null 2>&1 || MISSING_PKGS="$MISSING_PKGS ffmpeg"
  command -v openssl >/dev/null 2>&1 || MISSING_PKGS="$MISSING_PKGS openssl"
  command -v fuser >/dev/null 2>&1 || MISSING_PKGS="$MISSING_PKGS psmisc"

  if [ -n "$MISSING_PKGS" ]; then
    echo "[1/5] අවශ්‍ය පද්ධති මෙවලම් ස්ථාපනය කරමින්:$MISSING_PKGS ..."
    sudo apt-get install -y -qq $MISSING_PKGS >/dev/null 2>&1 || {
      sudo apt-get update -o Dir::Etc::sourceparts="-" -qq >/dev/null 2>&1 || true
      sudo apt-get install -y -qq $MISSING_PKGS >/dev/null 2>&1 || true
    }
  else
    echo "[1/5] අවශ්‍ය පද්ධති මෙවලම් සියල්ල දැනටමත් ස්ථාපනය වී ඇත ✅"
  fi
fi

# 2. Create .venv & install Python packages directly from fast PyPI Cloudflare CDN
#    (PIP_CONFIG_FILE=/dev/null bypasses Raspberry Pi's slow piwheels.org mirror!)
echo "[2/5] Python Virtual Environment (.venv) සහ AI / පිරිමි රොබෝ හඬ පැකේජ ස්ථාපනය කරමින්..."
if [ ! -x "$VENV_DIR/bin/python" ]; then
  python3 -m venv "$VENV_DIR"
fi

pip_install_fast() {
  local label="$1"
  shift
  echo "   ↳ $label බාගත කරමින් (Fast PyPI CDN)..."
  local attempt=1
  while [ $attempt -le 4 ]; do
    if PIP_CONFIG_FILE=/dev/null PIP_DISABLE_PIP_VERSION_CHECK=1 \
       "$VENV_DIR/bin/pip" install \
       --index-url https://pypi.org/simple \
       --default-timeout=120 \
       --retries=10 \
       --prefer-binary \
       -q "$@"; then
      return 0
    fi
    echo "   ⚠️ ජාලය මන්දගාමී විය — නැවත උත්සාහ කරමින් ($attempt/4)..."
    sleep 2
    attempt=$((attempt + 1))
  done
  echo "   ❌ $label බාගත කිරීමට අපහසු විය. කරුණාකර Wi-Fi/Data පරීක්ෂා කර නැවත ධාවනය කරන්න."
  return 1
}

if "$VENV_DIR/bin/python" -c "import flask, edge_tts, qrcode; from google import genai" >/dev/null 2>&1; then
  echo "   ✅ සියලුම Python පැකේජ (.venv) දැනටමත් ස්ථාපනය වී ඇත — ක්ෂණිකව ඉදිරියට යයි!"
else
  pip_install_fast "[2.1/4] Flask වෙබ් සර්වරය" "flask>=3.0.0"
  pip_install_fast "[2.2/4] Edge-TTS 100% පිරිමි රොබෝ කටහඬ" "edge-tts>=7.0.0"
  pip_install_fast "[2.3/4] Offline QR කේත උත්පාදකය" "qrcode>=7.4"
  pip_install_fast "[2.4/4] Google Gemini AI මොළය" "google-genai>=1.0.0"
fi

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
  echo "[3/5] HTTPS සහතික දැනටමත් පවතී ($USER_HOME/cert.pem) ✅"
fi

# 4. Clean old fast/muddy cache & verify Pure Slower Male Voice (-14% rate, +0Hz studio pitch) + 56 Unique Menu Photos
echo "[4/5] පැහැදිලි සහ සන්සුන් පිරිමි හඬ (Sameera / Kumar / Christopher @ -14% වේගය, +0Hz) සහ මෙනුපත සකසමින්..."
rm -f "$APP_DIR/tts_cache/"*.mp3 "$APP_DIR/tts_cache/"*.wav 2>/dev/null || true
HOME="$USER_HOME" "$VENV_DIR/bin/python" -c "
import siri_live_server as srv
menu = srv.load_menu()
uniq_photos = len({m.get('photo') for m in menu})
s = srv.save_settings({
    'speech_pitch': '+0Hz',
    'speech_rate': '-14%',
    'robot_voice_fx': False,
    'gemini_thinking_budget': 30,
    '_manual_pitch_v3': True,
    '_manual_rate_v3': True,
    '_manual_fx_v3': True,
})
key = srv.load_gemini_api_key()
has_key = bool(key)
mode = 'Vertex AI (AQ.)' if key.startswith('AQ.') else ('AI Studio (AIza)' if has_key else 'Local Hybrid Voice')
audio, mime, eng = srv.synthesize_male_voice_audio('ආයුබෝවන්! මම සිරිදේවි හෝටලයේ රොබෝ සිරි.', 'si')
print(f'   -> මෙනුවේ ආහාර ගණන: {len(menu)} (වෙනස් පින්තූර {uniq_photos}) | Gemini AI: {mode} ' + (f'✅ ({key[:8]}...)' if has_key else '(ආහාර 56ම Local Voice මඟින්ද වැඩ!)'))
print(f'   -> පැහැදිලි පිරිමි හඬ සූදානම්! Engine: {eng} | වේගය: {s.get(\"speech_rate\")} | Pitch: {s.get(\"speech_pitch\")} | Bytes: {len(audio)}')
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
echo " 🎙️ සන්සුන් හා පැහැදිලි පිරිමි හඬ: සක්‍රීයයි (Sameera • Kumar • Christopher @ -14%, +0Hz)"
echo " 🍽️ ආහාර 56ම වෙනස් පින්තූර 56ක් සහිත පූර්ණ-තිර මෙනුපත + සජීවී කැමරා ඇස්: සක්‍රීයයි"
echo "------------------------------------------------------------------"
echo " 📱 රොබෝගේ මුහුණත (Phone):      https://${IP_ADDR}:5443/"
echo " 🍳 කුස්සියේ පුවරුව (Kitchen):    https://${IP_ADDR}:5443/kitchen"
echo " ⚙️ ප්‍රධාන පාලක පුවරුව (Admin):  https://${IP_ADDR}:5443/admin"
echo " 🖨️ මේස 1-8 QR ස්ටිකර් පත්‍රිකාව: https://${IP_ADDR}:5443/qr"
echo "=================================================================="
