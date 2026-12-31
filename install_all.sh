#!/usr/bin/env bash
# =============================================================================
# install_all.sh — තනි විධානයකින් මුළු රොබෝ සිරි පද්ධතියම Raspberry Pi වෙත දමන කේතය
# භාවිතය (lakshansiri@waiter-robot:~ $ හිදී):
#   curl -fsSL https://raw.githubusercontent.com/lakshanwijethilaka1-dev/robot-siri-live/main/install_all.sh | bash
# =============================================================================
set -e

REPO_URL="https://github.com/lakshanwijethilaka1-dev/robot-siri-live.git"
RUN_USER="${SUDO_USER:-$(whoami)}"
USER_HOME="$(eval echo "~$RUN_USER")"
TARGET_DIR="$USER_HOME/robot-siri-live"
BACKUP_DIR="/tmp/siri_preserve_$$"

echo "=================================================================="
echo " 🚀 රොබෝ සිරි (Robot Siri Live) — සියලුම අංග එකවර ස්ථාපනය ආරම්භ විය!"
echo "=================================================================="

# Only invoke apt-get if git or curl is actually missing (avoids noisy broken ngrok.list warnings!)
if command -v apt-get >/dev/null 2>&1; then
  NEED_BASE=""
  command -v git >/dev/null 2>&1 || NEED_BASE="$NEED_BASE git"
  command -v curl >/dev/null 2>&1 || NEED_BASE="$NEED_BASE curl"
  if [ -n "$NEED_BASE" ]; then
    sudo apt-get install -y -qq $NEED_BASE >/dev/null 2>&1 || true
  fi
fi

mkdir -p "$BACKUP_DIR"
for f in settings.json stations.json menu_data.json .gemini_key; do
  if [ -f "$TARGET_DIR/$f" ]; then
    cp -f "$TARGET_DIR/$f" "$BACKUP_DIR/$f"
  fi
done

if [ -d "$TARGET_DIR/.git" ]; then
  echo "📦 දැනට පවතින ~/robot-siri-live ෆෝල්ඩරය අලුත්ම අනුවාදයට යාවත්කාලීන කරමින්..."
  git -C "$TARGET_DIR" fetch origin main
  git -C "$TARGET_DIR" reset --hard origin/main
else
  if [ -d "$TARGET_DIR" ]; then
    mv "$TARGET_DIR" "${TARGET_DIR}.old_$(date +%s)"
  fi
  echo "📥 GitHub වෙතින් සම්පූර්ණ රොබෝ සිරි පද්ධතිය ලබාගනිමින්..."
  git clone "$REPO_URL" "$TARGET_DIR"
fi

for f in settings.json stations.json menu_data.json .gemini_key; do
  if [ -f "$BACKUP_DIR/$f" ]; then
    cp -f "$BACKUP_DIR/$f" "$TARGET_DIR/$f"
  fi
done
rm -rf "$BACKUP_DIR"

chmod +x "$TARGET_DIR/install_autostart.sh" "$TARGET_DIR/start_siri_live.sh" "$TARGET_DIR/update_siri.sh" "$TARGET_DIR/install_all.sh" 2>/dev/null || true
cd "$TARGET_DIR"
exec bash "$TARGET_DIR/install_autostart.sh"
