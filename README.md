# 🤖 Robot Siri Live — 100% Autonomous & Full Voice AI Waiter Robot (Siridevi Hotel)

Complete trilingual (**සිංහල • தமிழ் • English**) AI Waiter Robot Suite built for **Raspberry Pi (`lakshansiri@waiter-robot`) + ESP32 + Android Smartphone Robot Head**.

## ✨ Features Included
- **🎙️ 100% Full Voice Control (Gemini Live + Male Robot Voices):** Auto-detects Sinhala (`si-LK-SameeraNeural`), Tamil (`ta-LK-KumarNeural`), and English (`en-US-GuyNeural`).
- **👀 Live Front-Camera Eye-Tracking & 8 Expressions:** Tracks customers in real time, tilts/shifts eyes toward customer movement, greets arriving guests proactively, and lip-syncs speech.
- **🍽️ 100% Full-Screen Voice Menu (56 Deduplicated Dishes & Real Photos):** Opens edge-to-edge when customer says *"මෙනු එක"* / *"Menu"* / *"மெனு"*.
- **🎓 Multi-Modal Teaching Mode (`Teach & Replay` + `Auto-Reverse Return` + `2D Map Pinning`):**
  1. **Hold-to-Drive Live Stopwatch** (`0.01s` precision) + automatic reverse `Return-to-Kitchen` path generation.
  2. **2D Map Pinning** for `Table 1`–`Table 8`, `Kitchen`, and `Bar`.
  3. **Voice Path Teaching** (*"Table 4 පාර ඉගෙන ගන්න"* ... *"මේ පාර save කරන්න"*).
- **🛰️ Free Open-Source ROS-Compatible 2D A\* Navigation & 3-Zone Obstacle Avoidance:** Uses both Phone Front Camera + ESP32 3-Zone Ultrasonic (`HC-SR04`) sensors (plus optional `rclpy` ROS2 `/cmd_vel` bridge).
- **📲 8-Table QR Stickers (`/qr` & `/table/1..8`):** Customers scan table QR to summon Robot Siri or place orders from their phone.
- **🔔 Triple Order Sync + Daily Sales Report + Low-Battery Auto-Return:** Simultaneous `/admin` + `/kitchen` + WhatsApp (`0768886814`) alerts, live revenue dashboard, and `<20%` battery auto-return to Kitchen charger.
- **⚡ ESP32 Firmware Included:** `esp32_firmware/robot_siri_esp32/robot_siri_esp32.ino` (L298N PWM motor control + 3× `HC-SR04` ultrasonic obstacle sensors + 12V battery voltage telemetry).

---

## 🚀 Quick Install on Raspberry Pi (`waiter-robot`)

Run these commands in your Raspberry Pi Terminal:

```bash
cd ~
git clone https://github.com/lakshanwijethilaka1-dev/robot-siri-live.git
cd ~/robot-siri-live
chmod +x start_siri_live.sh install_autostart.sh
./install_autostart.sh
```

> **Gemini API Key:** Automatically loaded from `~/.gemini_key`, `~/gemini_key.txt`, or `GEMINI_API_KEY`.

### 🌐 Live Interfaces (Replace `<PI_IP>` with your Pi IP, e.g. `10.101.40.210`)
| Interface | URL |
|---|---|
| 📱 **Robot Head (Phone Front Cam + Voice)** | `https://<PI_IP>:5443/` |
| 🍳 **Kitchen Display System (KDS)** | `https://<PI_IP>:5443/kitchen` |
| ⚙️ **Admin, Teaching Mode, Radar & Sales** | `https://<PI_IP>:5443/admin` |
| 📲 **Printable 8-Table QR Stickers** | `https://<PI_IP>:5443/qr` |
| 🪑 **Customer Table 1..8 Mobile QR Page** | `https://<PI_IP>:5443/table/1` .. `/table/8` |
| 🔗 **External Order Webhook (`POST`)** | `https://<PI_IP>:5443/api/webhook/order` |
