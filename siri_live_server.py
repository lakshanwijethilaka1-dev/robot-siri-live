#!/usr/bin/env python3
"""
Robot Siri Live - 100% FULL VOICE CONTROL Trilingual AI Server
(Customer Live Robot Head + Hands-Free Kitchen KDS + Voice Admin Suite)
Supports Sinhala (si-LK-SameeraNeural), Tamil (ta-LK-KumarNeural), and English (en-US-GuyNeural).

Every physical & digital action is controllable 100% by Voice:
- Physical Movement: forward, backward, left, right, stop, timed moves, spin 360, turn 180, dance, PWM speed
- Autonomous Navigation: go to Table 1..N, Kitchen, Bar, return after order
- Voice Path Teaching: start learning a new table path, record moves by voice, save path by voice
- Full Zero-Touch UI: open/close menu, filter category, scroll up/down, change table, volume up/down
- Full Voice Ordering: add items, change qty, remove items, clear cart, read total bill, confirm to kitchen
- Hands-Free Kitchen & Admin Voice: mark order cooking/ready, dispatch robot to table, mark items sold-out / change price
"""

import asyncio
import base64
import hashlib
import http.client
import json
import os
import queue
import re
import shutil
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, Response, jsonify, render_template, request, stream_with_context
from siri_nav_core import AutonomousNavigator
from siri_voice_engine import (
    STRICT_MALE_VOICES,
    enforce_male_voice_id,
    get_voice_engine_diagnostics,
    normalize_male_pitch,
    normalize_speech_rate,
    synthesize_guaranteed_male_voice,
)

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:
    genai = None
    genai_types = None

BASE_DIR = Path(__file__).resolve().parent
HOME_DIR = Path.home()
STATIC_DIR = BASE_DIR / "static"
UPLOADS_DIR = STATIC_DIR / "uploads"
TTS_CACHE_DIR = BASE_DIR / "tts_cache"

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

MENU_FILE = BASE_DIR / "menu_data.json"
DEFAULT_MENU_FILE = BASE_DIR / "default_menu.json"
HOME_MENU_FILE = HOME_DIR / "menu.json"
ORDERS_FILE = HOME_DIR / "orders.json"
STATIONS_FILE = BASE_DIR / "stations.json"
SETTINGS_FILE = BASE_DIR / "settings.json"

app = Flask(
    __name__,
    static_folder=str(STATIC_DIR),
    template_folder=str(BASE_DIR / "templates"),
)

STATE_LOCK = threading.Lock()
MOTION_TOKEN = {"id": 0}  # Incremented to abort any running motion sequence instantaneously on STOP

# Persistent Server-Sent Events (SSE) Real-Time Broadcast Condition (<10ms push latency)
STREAM_COND = threading.Condition()
STREAM_SEQ = {"id": 1}

# Persistent UDP Socket (<1ms Motor Fast-Lane to ESP32 Port 4210) & Keep-Alive Thread-Local Pool
UDP_MOTOR_PORT = 4210
UDP_SOCK = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
UDP_SOCK.setblocking(False)
_BRIDGE_LOCAL = threading.local()
_MOTOR_TX_QUEUE: "queue.Queue[tuple[str, int]]" = queue.Queue(maxsize=64)
_RAM_JSON_CACHE: dict[str, tuple[int, object]] = {}
_GENAI_CLIENT_CACHE: dict[str, object] = {"key": "", "client": None}


def notify_live_stream() -> None:
    """Wake all persistent /api/stream SSE connections immediately (<10ms push)."""
    with STREAM_COND:
        STREAM_SEQ["id"] += 1
        STREAM_COND.notify_all()

ROBOT_STATE = {
    "mode": "IDLE",  # IDLE, LISTENING, THINKING, SPEAKING, MOVING
    "emotion": "happy",  # happy, curious, excited, wink, thinking, dancing, sleepy, alert
    "active_table": "Table 1",
    "last_transcript": "",
    "last_reply": "ආයුබෝවන්! මම ස්වයංක්‍රීය රොබෝ සිරි. මට ඕනෑම දෙයක් කටහඬින් කියන්න.",
    "last_lang": "si",
    "esp32_bridge": "detecting",
    "esp32_base_url": None,
    "phone_connected": False,
    "phone_last_seen": 0.0,
    "last_interaction_ts": 0.0,
    "moving_target": None,
    "teaching_station": None,
    "teaching_steps": [],
    "sleeping": False,
    "autopilot": {
        "enabled": True,
        "auto_patrol": False,
        "auto_return_kitchen": True,
        "pickup_wait_sec": 20,
        "phase": "STANDBY",  # STANDBY, PATROLLING, CUSTOMER_TALKING, DELIVERING, AWAITING_PICKUP, RETURNING_KITCHEN, OBSTACLE_PAUSED, MANUAL_HOLD
        "active_order_id": None,
        "destination": "Kitchen",
        "Saved_resume_dest": None,
        "arrive_ts": 0.0,
        "pickup_deadline": 0.0,
        "pickup_remaining_sec": 0,
        "obstacle_blocked": False,
        "last_obstacle_voice_ts": 0.0,
        "patrol_index": 0,
        "next_patrol_ts": 0.0,
    },
    "battery": {
        "phone_pct": 100,
        "phone_charging": True,
        "robot_pct": 100,
        "robot_voltage": 12.6,
        "low_alert": False,
        "last_low_return_ts": 0.0,
    },
    "outbound_queue": [],
    "chat_history": [],
}

LATEST_CAMERA_FRAME = {
    "jpeg": None,
    "ts": 0.0,
}

MALE_VOICES = dict(STRICT_MALE_VOICES)

DEFAULT_SETTINGS = {
    "motor_speed": 180,
    "esp32_ip": "",
    "gemini_api_key": "",
    "gemini_thinking_budget": 30,
    "speech_rate": "-14%",
    "speech_pitch": "+0Hz",
    "robot_voice_fx": False,
    "volume": 1.0,
    "camera_stream": True,
    "hands_free_live": True,
    "autopilot_enabled": True,
    "auto_patrol": False,
    "auto_return_kitchen": True,
    "use_taught_paths": True,
    "station_coords": {},
    "pickup_wait_sec": 20,
    "voice_si": "si-LK-SameeraNeural",
    "voice_ta": "ta-LK-KumarNeural",
    "voice_en": "en-US-ChristopherNeural",
    "hotel_name": "SIRIDEVI HOTEL",
    "robot_name": "Robot Siri",
    "whatsapp_number": "94768886814",
    "whatsapp_callmebot_apikey": "",
    "whatsapp_webhook_url": "",
    "whatsapp_auto_open_admin": True,
}

DEFAULT_STATIONS = {
    "Table 1": [{"cmd": "forward", "duration": 2.5}, {"cmd": "stop", "duration": 0.2}],
    "Table 2": [{"cmd": "forward", "duration": 3.5}, {"cmd": "left", "duration": 0.8}, {"cmd": "stop", "duration": 0.2}],
    "Table 3": [{"cmd": "forward", "duration": 3.5}, {"cmd": "right", "duration": 0.8}, {"cmd": "stop", "duration": 0.2}],
    "Table 4": [{"cmd": "forward", "duration": 5.0}, {"cmd": "stop", "duration": 0.2}],
    "Table 5": [{"cmd": "forward", "duration": 5.5}, {"cmd": "left", "duration": 0.8}, {"cmd": "stop", "duration": 0.2}],
    "Table 6": [{"cmd": "forward", "duration": 5.5}, {"cmd": "right", "duration": 0.8}, {"cmd": "stop", "duration": 0.2}],
    "Table 7": [{"cmd": "forward", "duration": 7.0}, {"cmd": "left", "duration": 0.8}, {"cmd": "stop", "duration": 0.2}],
    "Table 8": [{"cmd": "forward", "duration": 7.0}, {"cmd": "right", "duration": 0.8}, {"cmd": "stop", "duration": 0.2}],
    "Kitchen": [{"cmd": "backward", "duration": 3.0}, {"cmd": "stop", "duration": 0.2}],
    "Bar": [{"cmd": "left", "duration": 1.0}, {"cmd": "forward", "duration": 2.0}, {"cmd": "stop", "duration": 0.2}],
}


def _extract_clean_aiza_key(raw: str) -> str:
    if not raw:
        return ""
    m_aiza = re.search(r"(AIza[0-9A-Za-z_-]{33,45})", raw)
    if m_aiza:
        return m_aiza.group(1).strip()
    m_aq = re.search(r"(AQ\.[0-9A-Za-z_.-]{24,140})", raw)
    if m_aq:
        return m_aq.group(1).strip()
    if "=" in raw:
        raw = raw.split("=", 1)[1].strip().strip('"').strip("'")
    return raw.strip().strip('"').strip("'")


def load_gemini_api_key() -> str:
    # 0. Admin-saved key override in settings.json (if configured via /admin UI)
    if SETTINGS_FILE.is_file():
        try:
            s_raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            admin_k = _extract_clean_aiza_key(str(s_raw.get("gemini_api_key") or ""))
            if admin_k:
                return admin_k
        except Exception:
            pass
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        env_val = _extract_clean_aiza_key(os.environ.get(env_name, ""))
        if env_val:
            return env_val
    key_files = (
        HOME_DIR / ".gemini_key",
        HOME_DIR / "gemini_key.txt",
        BASE_DIR / ".gemini_key",
        HOME_DIR / ".bashrc",
        HOME_DIR / "ask.py",
        HOME_DIR / "gemini_chat.py",
        HOME_DIR / "live.py",
        HOME_DIR / "app.py",
    )
    found_aq = ""
    for idx, candidate in enumerate(key_files):
        if candidate.is_file():
            raw = candidate.read_text(encoding="utf-8", errors="ignore").strip()
            # Prefer a direct Google AI Studio AIza... key if present in any file
            m_aiza = re.search(r"(AIza[0-9A-Za-z_-]{33,45})", raw)
            if m_aiza:
                return m_aiza.group(1).strip()
            m_aq = re.search(r"(AQ\.[0-9A-Za-z_.-]{24,140})", raw)
            if m_aq and not found_aq:
                found_aq = m_aq.group(1).strip()
            elif idx < 3 and not found_aq:
                cleaned = _extract_clean_aiza_key(raw)
                if cleaned:
                    found_aq = cleaned
    return found_aq


def _sanitize_male_settings(cfg: dict) -> dict:
    """Strictly sanitize voice settings for calm, slower (-14%), crystal-clear pure Male Voice (+0Hz)."""
    out = {**DEFAULT_SETTINGS, **cfg}
    out["voice_si"] = enforce_male_voice_id("si", out.get("voice_si"))
    out["voice_ta"] = enforce_male_voice_id("ta", out.get("voice_ta"))
    out["voice_en"] = enforce_male_voice_id("en", out.get("voice_en"))
    # Auto-upgrade previous fast/pitched defaults to calm, slower '-14%' and pure '+0Hz' studio Male voice
    raw_pitch = str(out.get("speech_pitch") or "+0Hz").strip()
    if raw_pitch in ("-10Hz", "-4Hz", "-3Hz") and not cfg.get("_manual_pitch_v3"):
        raw_pitch = "+0Hz"
    raw_rate = str(out.get("speech_rate") or "-14%").strip()
    if raw_rate in ("+6%", "+0%") and not cfg.get("_manual_rate_v3"):
        raw_rate = "-14%"
    out["speech_pitch"] = normalize_male_pitch(raw_pitch)
    out["speech_rate"] = normalize_speech_rate(raw_rate)
    if "_manual_fx_v3" not in cfg:
        out["robot_voice_fx"] = False
    else:
        out["robot_voice_fx"] = bool(cfg.get("robot_voice_fx", False))
    return out


def load_settings() -> dict:
    if SETTINGS_FILE.is_file():
        try:
            mtime = SETTINGS_FILE.stat().st_mtime_ns
            cached = _RAM_JSON_CACHE.get("settings")
            if cached and cached[0] == mtime:
                return dict(cached[1])  # type: ignore[arg-type]
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            merged = _sanitize_male_settings(data)
            _RAM_JSON_CACHE["settings"] = (mtime, merged)
            return dict(merged)
        except Exception:
            pass
    clean_defaults = _sanitize_male_settings({})
    SETTINGS_FILE.write_text(json.dumps(clean_defaults, indent=2), encoding="utf-8")
    _RAM_JSON_CACHE["settings"] = (SETTINGS_FILE.stat().st_mtime_ns, dict(clean_defaults))
    return dict(clean_defaults)


def save_settings(new_data: dict) -> dict:
    current = load_settings()
    current.update(new_data)
    current = _sanitize_male_settings(current)
    SETTINGS_FILE.write_text(json.dumps(current, indent=2), encoding="utf-8")
    _RAM_JSON_CACHE["settings"] = (SETTINGS_FILE.stat().st_mtime_ns, dict(current))
    notify_live_stream()
    return current


def load_menu() -> list:
    default_items = json.loads(DEFAULT_MENU_FILE.read_text(encoding="utf-8")) if DEFAULT_MENU_FILE.is_file() else []
    default_photo_map = {str(it.get("id")): it.get("photo") for it in default_items if it.get("id") and it.get("photo")}

    if not MENU_FILE.is_file():
        items = list(default_items)
        if HOME_MENU_FILE.is_file():
            try:
                old_items = json.loads(HOME_MENU_FILE.read_text(encoding="utf-8"))
                price_map = {}
                if isinstance(old_items, list):
                    for entry in old_items:
                        if isinstance(entry, dict) and entry.get("name") and entry.get("price", 0) > 0:
                            price_map[entry["name"].strip().lower()] = entry["price"]
                for item in items:
                    key_en = item.get("name", "").strip().lower()
                    key_si = item.get("name_si", "").strip().lower()
                    if key_en in price_map:
                        item["price"] = price_map[key_en]
                    elif key_si in price_map:
                        item["price"] = price_map[key_si]
            except Exception:
                pass
        save_menu(items)
        return items
    try:
        mtime = MENU_FILE.stat().st_mtime_ns
        cached = _RAM_JSON_CACHE.get("menu")
        if cached and cached[0] == mtime:
            return list(cached[1])  # type: ignore[arg-type]
        parsed = json.loads(MENU_FILE.read_text(encoding="utf-8"))
        # Auto-upgrade any non-custom-uploaded /static/foods/ photo paths to latest unique 56/56 dish visuals
        changed = False
        for it in parsed:
            iid = str(it.get("id") or "")
            cur_p = str(it.get("photo") or "")
            if iid in default_photo_map and not cur_p.startswith("/static/uploads/") and cur_p != default_photo_map[iid]:
                it["photo"] = default_photo_map[iid]
                changed = True
        if changed:
            save_menu(parsed)
            return list(parsed)
        _RAM_JSON_CACHE["menu"] = (mtime, parsed)
        return list(parsed)
    except Exception:
        return list(default_items)


def save_menu(items: list) -> None:
    seen_ids = set()
    seen_names = set()
    deduped = []
    for item in items:
        item_id = str(item.get("id") or re.sub(r"[^a-z0-9]+", "_", item.get("name", "").lower()).strip("_"))
        norm_name = str(item.get("name", "")).strip().lower()
        if not norm_name or item_id in seen_ids or norm_name in seen_names:
            continue
        seen_ids.add(item_id)
        seen_names.add(norm_name)
        item["id"] = item_id
        item.setdefault("name_si", item["name"])
        item.setdefault("name_ta", item["name"])
        item.setdefault("category", "Short Eats")
        item.setdefault("price", 0)
        item.setdefault("photo", "/static/foods/chicken_kottu.jpg")
        item.setdefault("available", True)
        deduped.append(item)

    MENU_FILE.write_text(json.dumps(deduped, ensure_ascii=False, indent=2), encoding="utf-8")
    _RAM_JSON_CACHE["menu"] = (MENU_FILE.stat().st_mtime_ns, deduped)
    try:
        bak = HOME_DIR / "menu.json.siri_bak"
        if HOME_MENU_FILE.is_file() and not bak.is_file():
            bak.write_text(HOME_MENU_FILE.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
        HOME_MENU_FILE.write_text(json.dumps(deduped, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    notify_live_stream()


def normalize_sl_whatsapp_phone(phone: str) -> str:
    digits = re.sub(r"\D+", "", (phone or "94768886814"))
    if digits.startswith("0") and len(digits) == 10:
        digits = "94" + digits[1:]
    elif len(digits) == 9:
        digits = "94" + digits
    return digits or "94768886814"


def format_whatsapp_order_text(order: dict) -> str:
    lines = [
        "🤖 *SIRIDEVI HOTEL — NEW ORDER*",
        f"📋 Order: *{order.get('id', '')}*",
        f"🪑 Table: *{order.get('table', 'Table 1')}*",
        f"🕒 Time: {order.get('created_at', '')}",
        "━━━━━━━━━━━━━━",
    ]
    for it in order.get("items") or []:
        qty = int(it.get("qty", 1))
        price = int(it.get("price", 0)) * qty
        si_name = it.get("name_si") or it.get("name", "")
        en_name = it.get("name", "")
        label = f"{si_name} ({en_name})" if si_name != en_name else en_name
        lines.append(f"• {qty} × {label} — Rs. {price}")
    if order.get("notes"):
        lines.append(f"📝 Note: {order['notes']}")
    lines.append("━━━━━━━━━━━━━━")
    lines.append(f"💰 *Total: LKR {order.get('total', 0)}*")
    return "\n".join(lines)


def build_whatsapp_url(order: dict) -> str:
    from urllib.parse import quote
    settings = load_settings()
    phone = normalize_sl_whatsapp_phone(settings.get("whatsapp_number", "94768886814"))
    msg = format_whatsapp_order_text(order)
    return f"https://wa.me/{phone}?text={quote(msg)}"


def send_whatsapp_background(order: dict) -> bool:
    """Send automatic background WhatsApp message to 0768886814 if CallMeBot API key or Webhook is configured."""
    from urllib.parse import quote
    settings = load_settings()
    phone = normalize_sl_whatsapp_phone(settings.get("whatsapp_number", "94768886814"))
    msg = format_whatsapp_order_text(order)
    apikey = (settings.get("whatsapp_callmebot_apikey") or os.environ.get("WHATSAPP_CALLMEBOT_KEY") or "").strip()
    webhook = (settings.get("whatsapp_webhook_url") or os.environ.get("WHATSAPP_WEBHOOK_URL") or "").strip()

    sent = False
    if apikey:
        try:
            url = f"https://api.callmebot.com/whatsapp.php?phone={phone}&text={quote(msg)}&apikey={quote(apikey)}"
            req = urllib.request.Request(url, headers={"User-Agent": "RobotSiri/2.0"})
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                if resp.status < 400:
                    sent = True
        except Exception:
            pass
    if webhook and not sent:
        try:
            payload = json.dumps({"phone": phone, "text": msg, "order": order}).encode("utf-8")
            req = urllib.request.Request(webhook, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                if resp.status < 400:
                    sent = True
        except Exception:
            pass
    return sent


def load_orders() -> list:
    if ORDERS_FILE.is_file():
        try:
            mtime = ORDERS_FILE.stat().st_mtime_ns
            cached = _RAM_JSON_CACHE.get("orders")
            if cached and cached[0] == mtime:
                return [dict(o) for o in cached[1]]  # type: ignore[union-attr]
            raw = json.loads(ORDERS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                normalized = []
                for idx, o in enumerate(raw):
                    if not isinstance(o, dict):
                        continue
                    entry = {
                        "id": o.get("id", f"ORD-{1000 + idx}"),
                        "table": o.get("table", "Table 1"),
                        "items": o.get("items", []),
                        "total": o.get("total", 0),
                        "status": o.get("status", "pending"),
                        "notes": o.get("notes", ""),
                        "lang": o.get("lang", "si"),
                        "whatsapp_sent": bool(o.get("whatsapp_sent", False)),
                        "created_at": o.get("created_at") or o.get("timestamp") or o.get("time") or datetime.now().strftime("%I:%M:%S %p"),
                    }
                    entry["whatsapp_url"] = o.get("whatsapp_url") or build_whatsapp_url(entry)
                    normalized.append(entry)
                _RAM_JSON_CACHE["orders"] = (mtime, normalized)
                return [dict(o) for o in normalized]
        except Exception:
            pass
    return []


def save_orders(orders: list) -> None:
    ORDERS_FILE.write_text(json.dumps(orders, ensure_ascii=False, indent=2), encoding="utf-8")
    _RAM_JSON_CACHE["orders"] = (ORDERS_FILE.stat().st_mtime_ns, list(orders))
    notify_live_stream()


_LAST_BRIDGE_PROBE = {"ts": 0.0}


def detect_esp32_bridge() -> str | None:
    if ROBOT_STATE["esp32_base_url"]:
        return ROBOT_STATE["esp32_base_url"]
    esp_ip = (os.environ.get("ESP32_IP") or load_settings().get("esp32_ip") or ROBOT_STATE.get("esp32_lan_ip") or "").strip()
    if esp_ip:
        base = esp_ip if esp_ip.startswith("http") else f"http://{esp_ip}"
        ROBOT_STATE["esp32_base_url"] = base.rstrip("/")
        ROBOT_STATE["esp32_bridge"] = "connected (LAN Keep-Alive + UDP)"
        return ROBOT_STATE["esp32_base_url"]
    # Rate-limit localhost port 5000 probe to once every 15 seconds when standalone
    if (time.time() - _LAST_BRIDGE_PROBE["ts"]) < 15.0 and ROBOT_STATE["esp32_bridge"] == "standalone":
        return None
    _LAST_BRIDGE_PROBE["ts"] = time.time()
    ctx = ssl._create_unverified_context()
    for base in ("http://127.0.0.1:5000", "https://127.0.0.1:5000"):
        try:
            req = urllib.request.Request(f"{base}/api/v1/status", method="GET")
            with urllib.request.urlopen(req, timeout=0.35, context=ctx if base.startswith("https") else None) as resp:
                if resp.status < 500:
                    ROBOT_STATE["esp32_base_url"] = base
                    ROBOT_STATE["esp32_bridge"] = "connected (Keep-Alive)"
                    return base
        except Exception:
            continue
    ROBOT_STATE["esp32_bridge"] = "standalone"
    return None


def _get_persistent_bridge_conn(base: str):
    """Return a persistent HTTP/1.1 Keep-Alive connection to the ESP32 or local port-5000 bridge."""
    parsed = urlparse(base)
    scheme = parsed.scheme or "http"
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if scheme == "https" else 80)
    key = f"{scheme}://{host}:{port}"
    conn = getattr(_BRIDGE_LOCAL, "conn", None)
    if conn is not None and getattr(_BRIDGE_LOCAL, "key", None) == key:
        return conn
    if scheme == "https":
        conn = http.client.HTTPSConnection(host, port, timeout=1.2, context=ssl._create_unverified_context())
    else:
        conn = http.client.HTTPConnection(host, port, timeout=1.2)
    _BRIDGE_LOCAL.conn = conn
    _BRIDGE_LOCAL.key = key
    return conn


def bridge_request(path: str, method: str = "GET", payload: dict | bytes | None = None, content_type: str = "application/json"):
    base = detect_esp32_bridge()
    if not base:
        return None
    data = None
    headers = {"Connection": "keep-alive"}
    if isinstance(payload, dict):
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif isinstance(payload, (bytes, bytearray)):
        data = bytes(payload)
        headers["Content-Type"] = content_type
    if data is not None:
        headers["Content-Length"] = str(len(data))

    for attempt in range(2):
        try:
            conn = _get_persistent_bridge_conn(base)
            conn.request(method, path, body=data, headers=headers)
            resp = conn.getresponse()
            body = resp.read().decode("utf-8", errors="ignore")
            if resp.status >= 500:
                return None
            try:
                return json.loads(body)
            except Exception:
                return {"ok": True, "raw": body}
        except Exception:
            try:
                if getattr(_BRIDGE_LOCAL, "conn", None):
                    _BRIDGE_LOCAL.conn.close()
            except Exception:
                pass
            _BRIDGE_LOCAL.conn = None
            if attempt == 1:
                return None
    return None


def _send_udp_fast_motor(cmd_name: str, spd: int) -> bool:
    """Blast <1ms zero-handshake UDP motor packet directly to ESP32 port 4210 when LAN IP is known."""
    target_ip = (
        os.environ.get("ESP32_IP")
        or load_settings().get("esp32_ip")
        or ROBOT_STATE.get("esp32_lan_ip")
        or ""
    ).strip()
    if not target_ip and ROBOT_STATE.get("esp32_base_url"):
        h = urlparse(ROBOT_STATE["esp32_base_url"]).hostname or ""
        if h and h not in ("127.0.0.1", "localhost"):
            target_ip = h
    if not target_ip:
        return False
    if target_ip.startswith("http"):
        target_ip = urlparse(target_ip).hostname or ""
    if not target_ip:
        return False
    try:
        UDP_SOCK.sendto(f"{cmd_name}:{spd}".encode("ascii"), (target_ip, UDP_MOTOR_PORT))
        return True
    except Exception:
        return False


def _motor_tx_worker() -> None:
    """Persistent Keep-Alive motor transmitter thread: coalesces rapid commands and never blocks UI/Voice."""
    while True:
        cmd_name, spd = _MOTOR_TX_QUEUE.get()
        # If multiple moves piled up, jump straight to the freshest command (never skip an intermediate 'stop'!)
        while not _MOTOR_TX_QUEUE.empty() and cmd_name != "stop":
            try:
                cmd_name, spd = _MOTOR_TX_QUEUE.get_nowait()
            except queue.Empty:
                break
        res = bridge_request(f"/cmd/{cmd_name}?speed={spd}", "GET")
        if res is None:
            bridge_request("/api/v1/move", "POST", {"cmd": cmd_name, "speed": spd})


threading.Thread(target=_motor_tx_worker, daemon=True).start()


_LAST_REMOTE_STATIONS_SYNC = {"ts": 0.0}


def load_stations() -> dict:
    if STATIONS_FILE.is_file():
        try:
            mtime = STATIONS_FILE.stat().st_mtime_ns
            cached = _RAM_JSON_CACHE.get("stations")
            if cached and cached[0] == mtime and (time.time() - _LAST_REMOTE_STATIONS_SYNC["ts"] < 45.0):
                return dict(cached[1])  # type: ignore[arg-type]
        except Exception:
            pass

    stations = dict(DEFAULT_STATIONS)
    if STATIONS_FILE.is_file():
        try:
            stations.update(json.loads(STATIONS_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    else:
        STATIONS_FILE.write_text(json.dumps(DEFAULT_STATIONS, indent=2), encoding="utf-8")

    if ROBOT_STATE.get("esp32_base_url") and (time.time() - _LAST_REMOTE_STATIONS_SYNC["ts"] >= 45.0):
        _LAST_REMOTE_STATIONS_SYNC["ts"] = time.time()
        remote = bridge_request("/api/v1/commands", "GET")
        if isinstance(remote, dict):
            for k, v in remote.items():
                if isinstance(v, list):
                    stations[k] = v

    if STATIONS_FILE.is_file():
        _RAM_JSON_CACHE["stations"] = (STATIONS_FILE.stat().st_mtime_ns, dict(stations))
    return stations


def save_stations(stations: dict) -> None:
    STATIONS_FILE.write_text(json.dumps(stations, ensure_ascii=False, indent=2), encoding="utf-8")
    _RAM_JSON_CACHE["stations"] = (STATIONS_FILE.stat().st_mtime_ns, dict(stations))
    threading.Thread(target=bridge_request, args=("/api/v1/commands", "POST", stations), daemon=True).start()
    notify_live_stream()


LIVE_TEACH_WATCH = {"cmd": None, "start_ts": 0.0}


def compute_reverse_return_steps(steps: list[dict]) -> list[dict]:
    """
    Generate an automatic forward-facing return-to-Kitchen path from a taught Kitchen -> Table path:
    Turns 180 deg, replays moves in reverse order with left/right turns inverted (keeping Front Camera facing forward!),
    then turns 180 deg at Kitchen so the robot faces the dining hall ready for the next order.
    """
    core = [s for s in (steps or []) if isinstance(s, dict) and s.get("cmd") in ("forward", "backward", "left", "right")]
    if not core:
        return [{"cmd": "backward", "duration": 2.5}, {"cmd": "stop", "duration": 0.2}]
    rev: list[dict] = [{"cmd": "left", "duration": 1.7}]
    for s in reversed(core):
        c = s["cmd"]
        dur = round(float(s.get("duration", 1.0)), 2)
        if c == "left":
            rev.append({"cmd": "right", "duration": dur})
        elif c == "right":
            rev.append({"cmd": "left", "duration": dur})
        else:
            rev.append({"cmd": c, "duration": dur})
    rev.append({"cmd": "left", "duration": 1.7})
    rev.append({"cmd": "stop", "duration": 0.2})
    return rev


def _flush_live_teach_watch() -> None:
    """Flush active hold-to-drive stopwatch move into ROBOT_STATE['teaching_steps'] when recording live."""
    prev_cmd = LIVE_TEACH_WATCH.get("cmd")
    t0 = float(LIVE_TEACH_WATCH.get("start_ts") or 0.0)
    if prev_cmd and t0 > 0:
        dur = round(time.time() - t0, 2)
        if 0.08 <= dur <= 30.0 and ROBOT_STATE.get("teaching_station"):
            ROBOT_STATE["teaching_steps"].append({"cmd": prev_cmd, "duration": dur})
    LIVE_TEACH_WATCH["cmd"] = None
    LIVE_TEACH_WATCH["start_ts"] = 0.0


def execute_motor_command(cmd_name: str, speed: int | None = None, record_teach: bool = False) -> dict:
    settings = load_settings()
    spd = speed if speed is not None else int(settings.get("motor_speed", 180))
    with STATE_LOCK:
        if record_teach and ROBOT_STATE.get("teaching_station"):
            if cmd_name == "stop":
                _flush_live_teach_watch()
            elif LIVE_TEACH_WATCH.get("cmd") != cmd_name:
                _flush_live_teach_watch()
                LIVE_TEACH_WATCH["cmd"] = cmd_name
                LIVE_TEACH_WATCH["start_ts"] = time.time()

        if cmd_name == "stop":
            MOTION_TOKEN["id"] += 1
            ROBOT_STATE["mode"] = "IDLE"
            ROBOT_STATE["moving_target"] = None
        else:
            ROBOT_STATE["mode"] = "MOVING"

    # 1) <1ms zero-handshake UDP Fast-Lane directly to ESP32 (when LAN IP is known)
    udp_sent = _send_udp_fast_motor(cmd_name, spd)

    # 2) Non-blocking enqueue to persistent Keep-Alive HTTP bridge worker
    if cmd_name == "stop":
        while not _MOTOR_TX_QUEUE.empty():
            try:
                _MOTOR_TX_QUEUE.get_nowait()
            except queue.Empty:
                break
    try:
        _MOTOR_TX_QUEUE.put_nowait((cmd_name, spd))
    except queue.Full:
        pass

    notify_live_stream()
    return {"ok": True, "cmd": cmd_name, "speed": spd, "udp_fast": udp_sent, "bridge": bool(ROBOT_STATE.get("esp32_base_url"))}


def run_motor_sequence(steps: list[dict], target_label: str = "Voice Move") -> None:
    """Execute a timed sequence of motor commands asynchronously, abortable at any millisecond by STOP."""
    if not steps:
        return
    with STATE_LOCK:
        MOTION_TOKEN["id"] += 1
        my_token = MOTION_TOKEN["id"]
        ROBOT_STATE["mode"] = "MOVING"
        ROBOT_STATE["moving_target"] = target_label
    notify_live_stream()

    def _runner():
        settings = load_settings()
        default_spd = int(settings.get("motor_speed", 180))
        for step in steps:
            if MOTION_TOKEN["id"] != my_token:
                return
            cmd = str(step.get("cmd", "stop")).lower()
            if cmd not in ("forward", "backward", "left", "right", "stop"):
                continue
            dur = max(0.1, min(float(step.get("duration", 1.5)), 20.0))
            spd = int(step.get("speed") or default_spd)
            _send_udp_fast_motor(cmd, spd)
            try:
                _MOTOR_TX_QUEUE.put_nowait((cmd, spd))
            except queue.Full:
                pass

            # Record into active Voice Path Teaching buffer if teaching is active!
            with STATE_LOCK:
                if ROBOT_STATE["teaching_station"] and cmd != "stop":
                    ROBOT_STATE["teaching_steps"].append({"cmd": cmd, "duration": dur})
            notify_live_stream()

            end_t = time.time() + dur
            while time.time() < end_t:
                if MOTION_TOKEN["id"] != my_token:
                    return
                time.sleep(0.04)

        if MOTION_TOKEN["id"] == my_token:
            execute_motor_command("stop")

    threading.Thread(target=_runner, daemon=True).start()


NAV_ENGINE = AutonomousNavigator(execute_motor_command)
CALL_QUEUE: list[str] = []


def synthesize_male_voice_audio(text: str, lang: str = "si") -> tuple[bytes, str, str]:
    """Synthesize guaranteed Male Robot Voice (Tier 1 Edge Male -> Tier 2 Gemini Charon Male -> Tier 3 espeak-ng +m3)."""
    settings = load_settings()
    client = _get_persistent_genai_client(load_gemini_api_key())
    return synthesize_guaranteed_male_voice(
        text=text,
        lang=lang,
        settings=settings,
        cache_dir=TTS_CACHE_DIR,
        genai_client=client,
    )


def synthesize_male_voice_mp3(text: str, lang: str = "si") -> bytes:
    audio_bytes, _mime, _engine = synthesize_male_voice_audio(text, lang=lang)
    return audio_bytes


def push_robot_speech(text: str, lang: str = "si", emotion: str = "excited") -> str:
    audio_bytes, audio_mime, engine_used = synthesize_male_voice_audio(text, lang=lang)
    b64 = base64.b64encode(audio_bytes).decode("ascii") if audio_bytes else ""
    with STATE_LOCK:
        ROBOT_STATE["last_reply"] = text
        ROBOT_STATE["last_lang"] = lang
        ROBOT_STATE["emotion"] = emotion
        ROBOT_STATE["last_voice_engine"] = engine_used
        ROBOT_STATE["outbound_queue"].append({
            "type": "speak",
            "text": text,
            "lang": lang,
            "emotion": emotion,
            "audio_b64": b64,
            "audio_mime": audio_mime,
            "voice_engine": engine_used,
        })
    notify_live_stream()
    return b64


def run_station_route(station_name: str, on_arrived=None) -> dict:
    settings = load_settings()
    NAV_ENGINE.load_station_coords(settings.get("station_coords") or {})
    stations = load_stations()
    matched_name = station_name
    for k in stations:
        if k.lower() == station_name.lower():
            matched_name = k
            break

    with STATE_LOCK:
        prev_table = ROBOT_STATE.get("active_table")
        MOTION_TOKEN["id"] += 1
        ROBOT_STATE["mode"] = "MOVING"
        ROBOT_STATE["moving_target"] = matched_name
        if matched_name.lower().startswith("table"):
            ROBOT_STATE["active_table"] = matched_name

    def _on_nav_arrived(dest: str):
        with STATE_LOCK:
            if ROBOT_STATE.get("moving_target") == dest:
                ROBOT_STATE["mode"] = "IDLE"
                ROBOT_STATE["moving_target"] = None
            ROBOT_STATE["autopilot"]["destination"] = dest
        notify_live_stream()
        if on_arrived:
            on_arrived(dest)

    def _on_nav_blocked(dest: str):
        push_robot_speech(
            f"සමාවෙන්න, මට {dest} වෙත යාමට කරුණාකර පොඩ්ඩක් පාර ඉඩ දෙන්න.",
            lang="si",
            emotion="alert",
        )

    taught_steps = None
    if settings.get("use_taught_paths", True):
        if matched_name == "Kitchen" and prev_table and f"Return:{prev_table}" in stations:
            taught_steps = stations[f"Return:{prev_table}"]
        elif matched_name in stations:
            taught_steps = stations[matched_name]

    # Also notify ESP32 taught-route runner if connected
    bridge_request("/api/v1/run", "POST", {"name": matched_name})
    nav_res = NAV_ENGINE.navigate_to_station(
        matched_name,
        on_arrived=_on_nav_arrived,
        on_blocked_voice=_on_nav_blocked,
        taught_steps=taught_steps,
    )
    notify_live_stream()
    return {
        "ok": True,
        "station": matched_name,
        "mode": nav_res.get("mode", "ASTAR_GRID"),
        "waypoints": nav_res.get("waypoints", 0),
        "taught_steps": nav_res.get("taught_steps", 0),
        "path": nav_res.get("path", []),
    }


def detect_script_language(text: str) -> str:
    for ch in text:
        code = ord(ch)
        if 0x0D80 <= code <= 0x0DFF:
            return "si"
        if 0x0B80 <= code <= 0x0BFF:
            return "ta"
    return "en"


def create_order_record(table: str, items: list, lang: str, notes: str = "") -> dict:
    orders = load_orders()
    total = sum(int(i.get("price", 0)) * int(i.get("qty", 1)) for i in items)
    order_id = f"ORD-{int(time.time()) % 100000}"
    new_order = {
        "id": order_id,
        "table": table,
        "items": items,
        "total": total,
        "status": "pending",
        "notes": notes.strip(),
        "lang": lang,
        "whatsapp_sent": False,
        "created_at": datetime.now().strftime("%I:%M:%S %p"),
    }
    new_order["whatsapp_url"] = build_whatsapp_url(new_order)
    orders.insert(0, new_order)
    save_orders(orders)

    def _wa_worker(oid: str, order_copy: dict):
        if send_whatsapp_background(order_copy):
            curr = load_orders()
            for o in curr:
                if o.get("id") == oid:
                    o["whatsapp_sent"] = True
                    break
            save_orders(curr)

    threading.Thread(target=_wa_worker, args=(order_id, dict(new_order)), daemon=True).start()
    return new_order


def build_full_voice_system_instruction(
    menu_items: list,
    stations: list[str],
    cart: list,
    table_name: str,
    surface: str,
    active_orders: list,
    teaching_station: str | None,
) -> str:
    compact_menu = [
        f"- id:{m['id']} | EN:{m['name']} | SI:{m.get('name_si','')} | TA:{m.get('name_ta','')} | LKR {m.get('price',0)} | cat:{m.get('category','')}"
        for m in menu_items if m.get("available", True)
    ]
    cart_summary = ", ".join(f"{c.get('id')}({c.get('name')}) x{c.get('qty',1)} = Rs.{int(c.get('price',0))*int(c.get('qty',1))}" for c in cart) if cart else "Empty (0 items)"
    cart_total = sum(int(c.get("price", 0)) * int(c.get("qty", 1)) for c in cart)
    stations_str = ", ".join(stations)
    orders_summary = "; ".join(
        f"{o['id']} ({o['table']}, {o['status']}, Rs.{o['total']})" for o in active_orders[:8]
    ) or "None"

    return f"""You are Robot Siri, a LIVE, warm, intelligent, 100% FULL VOICE-CONTROLLED autonomous MALE AI Waiter & Companion Robot powered by Google Gemini at SIRIDEVI HOTEL in Sri Lanka.
Caller surface: {surface} (customer_head, kitchen, or admin)
Current table: {table_name}
Current cart: {cart_summary} (Total: LKR {cart_total})
Saved navigation stations: [{stations_str}]
Active kitchen orders: [{orders_summary}]
Voice Path Teaching currently active for: {teaching_station or "None"}

1. LIVE CONVERSATION & STRICT TRILINGUAL RULE (සිංහල • தமிழ் • English):
   - Talk naturally, warmly, and intelligently—just like Gemini Live! Customers can chat with you about food recommendations (e.g. spicy vs mild, budget meals, drinks), ask questions about what you see through your live front camera, joke with you, OR command your body and ordering system.
   - Detect the EXACT language spoken by the person and reply 100% in that SAME language:
     * SINHALA (සිංහල or Singlish) -> "lang": "si", write "reply" ONLY in natural spoken Sri Lankan Sinhala script (සිංහල අකුරෙන්).
     * TAMIL (தமிழ் or Tanglish) -> "lang": "ta", write "reply" ONLY in natural spoken Sri Lankan Tamil script (தமிழ் எழுத்தில்).
     * ENGLISH -> "lang": "en", write "reply" ONLY in natural, friendly English.
   - Keep "reply" conversational and concise (1 to 2 natural spoken sentences) so voice response is fast and lifelike.
   - If `Customer message` is `"[PROACTIVE_CUSTOMER_ARRIVED]"` and a camera frame is attached, greet the newly arrived customer warmly in Sinhala (noticing politely if multiple people or a smile is visible) and ask how you can help!
   - If the audio is pure background noise/cough/silence with no human speech directed at you, return `"ignore": true` and `"reply": ""`.

2. LIFELIKE FACIAL EXPRESSIONS (`emotion` — pick the most fitting expression for every reply!):
   - `"happy"`: warm friendly smile (default welcoming mood)
   - `"curious"`: attentive raised eyebrow (when asking a follow-up question or listening closely)
   - `"excited"`: wide sparkling eyes & big grin (greetings, big orders, compliments, good news!)
   - `"wink"`: playful friendly wink (jokes, "good choice!", "my pleasure!")
   - `"dancing"`: joyful rhythmic party eyes (when asked to dance, sing, or celebrate)
   - `"thinking"`: thoughtful expression (recommendations, calculating bill)
   - `"sleepy"`: drowsy half-closed eyes (when asked to rest/sleep)
   - `"alert"`: sharp focused eyes (emergency stop or urgent warning)

3. 100% FULL VOICE CONTROL CAPABILITIES — CONTROL EVERYTHING BY VOICE:
   A) PHYSICAL ROBOT MOVEMENT (`motor_sequence`, `goto_station`, `speed_pwm`, `emergency_stop`):
      - Immediate STOP ("නවතින්න", "ඔහොම ඉන්න", "நில்", "stop"): set `"emergency_stop": true` and `"emotion": "alert"`.
      - Timed directional moves ("ඉස්සරහට යන්න", "තත්පර 3ක් ඉස්සරහට", "පස්සට යන්න", "වමට හැරෙන්න", "දකුණට හැරෙන්න", "ලඟට එන්න", "forward", "back", "turn left", "turn right"):
        populate `"motor_sequence": [{{"cmd": "forward"|"backward"|"left"|"right"|"stop", "duration": 2.0}}]`.
      - Spin / Turn around ("වටයක් කැරකෙන්න", "ආපහු හැරෙන්න", "spin around"):
        `"motor_sequence": [{{"cmd": "left", "duration": 1.6}}, {{"cmd": "stop", "duration": 0.1}}]`.
      - Dance ("නටන්න", "ඩාන්ස් එකක් දාන්න", "dance"):
        set `"emotion": "dancing"` and `"motor_sequence": [{{"cmd": "left", "duration": 0.45}}, {{"cmd": "right", "duration": 0.9}}, {{"cmd": "left", "duration": 0.45}}, {{"cmd": "stop", "duration": 0.1}}]`.
      - Go to a Table or Room ("Table 2 එකට යන්න", "මේස අංක 3ට යන්න", "කුස්සියට යන්න", "බාර් එකට යන්න", "மேசை 1 க்கு போ", "go to Kitchen"):
        set `"goto_station": "<ExactStationName>"` matching [{stations_str}].
      - Speed control ("හෙමින් යන්න" -> 125, "සාමාන්‍ය වේගයෙන්" -> 180, "හයියෙන්/වේගයෙන් යන්න" -> 240):
        set `"speed_pwm": 125..255`.

   B) VOICE PATH TEACHING (`teach_action`):
      - Start learning path ("Table 5 පාර ඉගෙන ගන්න"): `"teach_action": "start:Table 5"`.
      - Save learned path ("මේ පාර save කරන්න"): `"teach_action": "save"`.
      - Cancel path teaching ("පාර ඉගෙන ගන්න එක නවත්තන්න"): `"teach_action": "cancel"`.

   C) ZERO-TOUCH SCREEN & UI VOICE CONTROL (`ui_actions` array):
      - Open menu ("මෙනු එක පෙන්නන්න", "මොනවද කන්න තියෙන්නේ?", "show menu"): add `"open_menu"`.
      - Filter menu category ("කොත්තු පෙන්නන්න", "බීම වර්ග පෙන්නන්න"): set `"menu_category"` to `"All"`, `"Short Eats"`, `"Rice & Curry"`, `"Kottu"`, `"Fried Rice"`, `"Noodles"`, `"Roti & Hoppers"`, `"Curries"`, `"Buns & Subs"`, or `"Drinks"` AND add `"open_menu"`.
      - Close menu / show face ("මෙනු එක වහන්න", "මූණ පෙන්නන්න", "close menu"): add `"close_menu"`.
      - Scroll screen ("පහළට කරන්න", "scroll down"): add `"scroll_down"`. ("උඩට ගන්න", "scroll up"): add `"scroll_up"`.
      - Set table ("මේක මේස අංක 3", "set table to Table 4"): set `"set_table": "Table 3"`.
      - Volume ("සද්දේ වැඩි කරන්න"): add `"volume_up"`. ("සද්දේ අඩු කරන්න"): add `"volume_down"`.
      - Sleep / Wake ("නිදාගන්න"): add `"sleep_mode"` and `"emotion": "sleepy"`. ("හෙලෝ සිරි", "නැගිටින්න"): add `"wake_mode"`.

   D) ZERO-TOUCH VOICE FOOD ORDERING (`cart_add`, `cart_remove`, `confirm_order`):
      - Add/adjust items ("චිකන් කොත්තු දෙකයි කිරි තේ එකයි දාන්න"): `"cart_add": [{{"id": "chicken_kottu", "qty": 2}}, {{"id": "kiri_tea", "qty": 1}}]` (use negative qty like `-1` to reduce quantity).
      - Remove item ("කිරි තේ අයින් කරන්න"): `"cart_remove": ["kiri_tea"]`.
      - Clear cart ("ඕඩර් එකම අයින් කරන්න"): add `"clear_cart"` to `ui_actions`.
      - Confirm & send to Kitchen ("හරි ඕඩර් එක දාන්න", "කුස්සියට යවන්න", "ஆர்டர் போடுங்கள்", "confirm order"): set `"confirm_order": true`.

   E) HANDS-FREE KITCHEN & ADMIN VOICE COMMANDS (`kitchen_update`, `menu_update`):
      - Update order & dispatch ("Table 2 කෑම හරි රොබෝව යවන්න"): `"kitchen_update": {{"target": "Table 2", "status": "delivering", "dispatch_robot": true}}`.
      - Update menu price/stock ("ආප්ප ඉවරයි කියලා දාන්න", "චිකන් කොත්තු මිල 950 කරන්න"): `"menu_update": {{"id": "appa", "available": false}}` or `{{"id": "chicken_kottu", "price": 950}}`.

Return STRICT JSON ONLY matching this exact schema:
{{
  "ignore": false,
  "transcript": "exact words heard",
  "lang": "si" | "ta" | "en",
  "reply": "natural spoken response in that exact language",
  "emotion": "happy" | "curious" | "excited" | "wink" | "dancing" | "thinking" | "sleepy" | "alert",
  "emergency_stop": false,
  "motor_sequence": [],
  "goto_station": "",
  "speed_pwm": null,
  "teach_action": "",
  "ui_actions": [],
  "menu_category": "",
  "set_table": "",
  "cart_add": [],
  "cart_remove": [],
  "confirm_order": false,
  "kitchen_update": null,
  "menu_update": null
}}

SIRIDEVI HOTEL MENU:
""" + "\n".join(compact_menu)


def extract_json_object(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


FAST_STOP_PATTERNS = re.compile(
    r"^(stop|halt|freeze|නවතින්න|නතර\s*වෙන්න|නවත්තන්න|ඔහොම\s*නවතින්න|ඔහොම\s*ඉන්න|நில்|நிறுத்து)[!.?]*$",
    re.IGNORECASE,
)

VISUAL_QUERY_RE = re.compile(
    r"(PROACTIVE_CUSTOMER_ARRIVED|පේනවද|බලන්න|කවුද|කීදෙනෙක්|ඇඳුම|කැමරා|මං\s*දිහා|see|look|camera|who|wearing|how\s*many|பார்|கேமரா|யார்)",
    re.IGNORECASE,
)


def _get_persistent_genai_client(api_key: str):
    """Reuse a single persistent Gemini client; auto-selects vertexai=True for AQ.* Vertex Express keys."""
    if genai is None or not api_key:
        return None
    is_vertex_aq = api_key.startswith("AQ.")
    cache_id = f"{'vertex' if is_vertex_aq else 'aistudio'}:{api_key}"
    if _GENAI_CLIENT_CACHE.get("client") is not None and _GENAI_CLIENT_CACHE.get("key") == cache_id:
        return _GENAI_CLIENT_CACHE["client"]
    client = genai.Client(vertexai=True, api_key=api_key) if is_vertex_aq else genai.Client(api_key=api_key)
    _GENAI_CLIENT_CACHE["key"] = cache_id
    _GENAI_CLIENT_CACHE["client"] = client
    return client


_QTY_WORDS = {
    "එකක්": 1, "එකයි": 1, "එක": 1, "one": 1, "ഒന്ന്": 1, "ஒன்று": 1, "ஒரு": 1,
    "දෙකක්": 2, "දෙකයි": 2, "දෙක": 2, "two": 2, "இரண்டு": 2, "ரெண்டு": 2,
    "තුනක්": 3, "තුනයි": 3, "තුන": 3, "three": 3, "மூன்று": 3,
    "හතරක්": 4, "හතරයි": 4, "හතර": 4, "four": 4, "நான்கு": 4,
    "පහක්": 5, "පහයි": 5, "පහ": 5, "five": 5, "ஐந்து": 5,
    "හයක්": 6, "six": 6, "හතක්": 7, "seven": 7, "අටක්": 8, "eight": 8,
}


def _parse_spoken_qty(low_text: str) -> int:
    best_pos = 10**9
    best_len = 0
    best_val = 1
    for m_num in re.finditer(r"(?:^|\s)([1-9]|1[0-9])(?:\s|ක්|යි|$)", low_text):
        pos = m_num.start(1)
        ln = len(m_num.group(1))
        if pos < best_pos or (pos == best_pos and ln > best_len):
            best_pos, best_len, best_val = pos, ln, int(m_num.group(1))
    for word, val in _QTY_WORDS.items():
        idx = low_text.find(word)
        if idx != -1:
            ln = len(word)
            if idx < best_pos or (idx == best_pos and ln > best_len):
                best_pos, best_len, best_val = idx, ln, val
    return best_val


def try_instant_local_command(text_prompt: str, cart: list) -> dict | None:
    """
    Zero-latency (<2ms) local fast-path router for movement, menu, categories, greetings, and 56-item voice ordering
    in Sinhala, Tamil, and English — executes immediately even without cloud round-trip!
    """
    raw = (text_prompt or "").strip()
    if not raw or len(raw) > 110:
        return None
    if raw == "[PROACTIVE_CUSTOMER_ARRIVED]":
        return {
            "ignore": False,
            "transcript": "",
            "lang": "si",
            "reply": "ආයුබෝවන්! සිරිදේවි හෝටලයට සාදරයෙන් පිළිගන්නවා. මෙනුපත බලන්න මෙනු එක කියන්න.",
            "emotion": "excited",
        }
    low = raw.lower().strip("!.?, ")
    lang = detect_script_language(raw)

    # 1. Emergency Stop (<1ms)
    if FAST_STOP_PATTERNS.match(raw):
        execute_motor_command("stop")
        reply = {"si": "හරි, මම එතනම නැවතුනා.", "ta": "சரி, நின்றுவிட்டேன்.", "en": "Stopped immediately."}[lang]
        return {"ignore": False, "transcript": raw, "lang": lang, "reply": reply, "emotion": "alert", "emergency_stop": True}

    # 2. Close Menu / Back to Face
    if re.search(r"(මෙනු\s*එක\s*වහ|මෙනුපත\s*වහ|මූණ\s*පෙන්න|මුහුණට\s*යන්න|close\s*menu|hide\s*menu|back\s*to\s*face|மெனுவை\s*மூடு|மெனு\s*மூடு)", low):
        reply = {"si": "හරි, මෙනුපත වැහුවා.", "ta": "சரி, மெனுவை மூடிவிட்டேன்.", "en": "Closed the menu."}[lang]
        return {"ignore": False, "transcript": raw, "lang": lang, "reply": reply, "emotion": "happy", "ui_actions": ["close_menu"]}

    # 3. Category Filter + Open Fullscreen Menu
    cat_triggers = [
        ("Kottu", r"(කොත්තු\s*පෙන්න|කොත්තු\s*වර්ග|show\s*kottu|கொத்து\s*காட்டு)", "කොත්තු වර්ග"),
        ("Fried Rice", r"(ෆ්‍රයිඩ්\s*රයිස්\s*පෙන්න|ෆ්‍රයිඩ්\s*රයිස්\s*වර්ග|show\s*fried\s*rice)", "ෆ්‍රයිඩ් රයිස්"),
        ("Rice & Curry", r"(බත්\s*වර්ග|බත්\s*පෙන්න|rice\s*and\s*curry|show\s*rice)", "බත් සහ කරි"),
        ("Short Eats", r"(කෙටි\s*කෑම|ෂෝට්\s*ඊට්ස්|short\s*eats)", "කෙටි කෑම"),
        ("Drinks", r"(බීම\s*වර්ග|බීම\s*පෙන්න|බොන්න\s*මොනවද|drinks|beverages|பானங்கள்)", "බීම වර්ග"),
        ("Noodles", r"(නූඩ්ල්ස්\s*පෙන්න|නූඩ්ල්ස්\s*වර්ග|show\s*noodles)", "නූඩ්ල්ස්"),
        ("Roti & Hoppers", r"(රොටි\s*වර්ග|ආප්ප\s*වර්ග|තෝසේ\s*වර්ග|hoppers)", "රොටි සහ ආප්ප"),
        ("Curries", r"(ව්‍යංජන|කරි\s*වර්ග|හොදි\s*වර්ග|curries)", "ව්‍යංජන"),
        ("Buns & Subs", r"(බන්\s*වර්ග|සබ්මැරීන්\s*වර්ග|buns|burgers)", "බන් සහ සබ්මැරීන්"),
    ]
    for cat_key, c_pat, si_lbl in cat_triggers:
        if re.search(c_pat, low):
            reply = {
                "si": f"හරි, {si_lbl} මෙනුපත තිරයේ දැම්මා.",
                "ta": f"இதோ {cat_key} உணவுகள்.",
                "en": f"Showing {cat_key} on the menu.",
            }[lang]
            return {"ignore": False, "transcript": raw, "lang": lang, "reply": reply, "emotion": "excited", "menu_category": cat_key, "ui_actions": ["open_menu"]}

    # 4. Open Fullscreen Menu (natural phrasings)
    if re.search(r"^(මෙනු|මෙනූ|මෙනු\s*එක.*|මෙනුපත.*|කෑම\s*මෙනු.*|කෑම\s*ලැයිස්තුව.*|මොනවද\s*කන්න\s*තියෙන්නේ|කන්න\s*මොනවද\s*තියෙන්නේ|menu|show.*menu|open.*menu|what.*on.*menu|மெனு|மெனு\s*காட்டு.*)$", low):
        reply = {
            "si": "හරි! සිරිදේවි හෝටලයේ ආහාර මෙනුපත දැම්මා. කැමති කෑමක් කියන්න.",
            "ta": "இதோ முழுத் திரை மெனு! விரும்பிய உணவைச் சொல்லுங்கள்.",
            "en": "Here is the fullscreen menu! Tell me what you would like.",
        }[lang]
        return {"ignore": False, "transcript": raw, "lang": lang, "reply": reply, "emotion": "excited", "menu_category": "All", "ui_actions": ["open_menu"]}

    # 5. Direct Table / Kitchen / Bar Dispatch
    m_tbl = re.search(
        r"(?:go\s*to\s*table\s*([1-8])|table\s*([1-8])\s*(?:එකට\s*යන්න|ට\s*යන්න|යන්න)|මේස\s*(?:අංක\s*)?([1-8])\s*(?:ට\s*යන්න|වෙත\s*යන්න|යන්න)|மேசை\s*([1-8])\s*(?:க்கு\s*போ|போ))",
        low,
    )
    if m_tbl:
        tnum = next(g for g in m_tbl.groups() if g)
        st = f"Table {tnum}"
        reply = {
            "si": f"හරි, මම දැන් මේස අංක {tnum} වෙත යනවා.",
            "ta": f"சரி, மேசை {tnum} நோக்கிச் செல்கிறேன்.",
            "en": f"Heading to Table {tnum} now.",
        }[lang]
        return {"ignore": False, "transcript": raw, "lang": lang, "reply": reply, "emotion": "curious", "goto_station": st}

    if re.search(r"(කුස්සියට\s*යන්න|ආපහු\s*කුස්සියට|go\s*to\s*kitchen|return\s*to\s*kitchen|சமையலறைக்கு\s*போ)", low):
        reply = {"si": "හරි, මම දැන් කුස්සිය වෙත යනවා.", "ta": "சரி, சமையலறைக்குச் செல்கிறேன்.", "en": "Returning to the kitchen now."}[lang]
        return {"ignore": False, "transcript": raw, "lang": lang, "reply": reply, "emotion": "curious", "goto_station": "Kitchen"}

    if re.search(r"(බාර්\s*එකට\s*යන්න|go\s*to\s*bar)", low):
        return {"ignore": False, "transcript": raw, "lang": "si", "reply": "හරි, මම දැන් බාර් එක වෙත යනවා.", "emotion": "curious", "goto_station": "Bar"}

    # 6. Instant Directional Moves & Dance
    dir_map = [
        (r"^(ඉස්සරහට|ඉස්සරහට\s*යන්න|ඉදිරියට|ඉදිරියට\s*යන්න|ලඟට\s*එන්න|ළඟට\s*එන්න|go\s*forward|move\s*forward|forward|முன்னால்\s*போ)$", "forward", 1.8, "ඉදිරියට යනවා.", "முன்னால் செல்கிறேன்.", "Moving forward."),
        (r"^(පස්සට|පස්සට\s*යන්න|පසුපසට|පසුපසට\s*යන්න|go\s*back|move\s*back|backward|பின்னால்\s*போ)$", "backward", 1.8, "පසුපසට යනවා.", "பின்னால் செல்கிறேன்.", "Moving backward."),
        (r"^(වමට|වමට\s*හැරෙන්න|turn\s*left|left|இடது\s*பக்கம்\s*திரும்பு)$", "left", 0.85, "වමට හැරෙනවා.", "இடது பக்கம் திரும்புகிறேன்.", "Turning left."),
        (r"^(දකුණට|දකුණට\s*හැරෙන්න|turn\s*right|right|வலது\s*பக்கம்\s*திரும்பு)$", "right", 0.85, "දකුණට හැරෙනවා.", "வலது பக்கம் திரும்புகிறேன்.", "Turning right."),
    ]
    for pat, cmd, dur, r_si, r_ta, r_en in dir_map:
        if re.match(pat, low):
            reply = {"si": r_si, "ta": r_ta, "en": r_en}[lang]
            return {
                "ignore": False,
                "transcript": raw,
                "lang": lang,
                "reply": reply,
                "emotion": "curious",
                "motor_sequence": [{"cmd": cmd, "duration": dur}, {"cmd": "stop", "duration": 0.1}],
            }

    if re.search(r"^(නටන්න|ඩාන්ස්.*|dance|நடனமாடு)$", low):
        reply = {"si": "ඔන්න එහෙනම් රොබෝ සිරිගේ ඩාන්ස් එක!", "ta": "இதோ ரோபோ சிரியின் நடனம்!", "en": "Here comes Robot Siri's dance!"}[lang]
        return {
            "ignore": False,
            "transcript": raw,
            "lang": lang,
            "reply": reply,
            "emotion": "dancing",
            "motor_sequence": [
                {"cmd": "left", "duration": 0.45},
                {"cmd": "right", "duration": 0.9},
                {"cmd": "left", "duration": 0.45},
                {"cmd": "stop", "duration": 0.1},
            ],
        }

    # 7. Instant Confirm / Clear / Bill Check
    if re.search(r"(ඕඩර්\s*එක\s*දාන්න|ඇණවුම\s*දාන්න|කුස්සියට\s*යවන්න|ඇණවුම\s*තහවුරු|confirm\s*order|place\s*order|ஆர்டர்\s*போடு)", low):
        if not cart:
            return {"ignore": False, "transcript": raw, "lang": "si", "reply": "ඔබ තවම කෑම තෝරාගෙන නැහැ. කැමති කෑම නම කියන්න.", "emotion": "curious", "ui_actions": ["open_menu"]}
        reply = {"si": "හරි, ඔබේ ඇණවුම දැන්ම කුස්සියට යවනවා!", "ta": "சரி, உங்கள் ஆர்டரை சமையலறைக்கு அனுப்புகிறேன்!", "en": "Sending your order to the kitchen right now!"}[lang]
        return {"ignore": False, "transcript": raw, "lang": lang, "reply": reply, "emotion": "excited", "confirm_order": True}

    if re.search(r"(බිල\s*කීයද|මුළු\s*ගාණ|ගාන\s*කීයද|total\s*bill|how\s*much\s*is\s*the\s*bill)", low):
        tot = sum(int(c.get("price", 0)) * int(c.get("qty", 1)) for c in (cart or []))
        return {"ignore": False, "transcript": raw, "lang": "si", "reply": f"ඔබේ දැනට මුළු බිල්පත රුපියල් {tot} යි.", "emotion": "happy"}

    # 8. Local 56-Item Menu Matching (multi-dish orders, per-dish quantities, removals & price checks!)
    menu_items = load_menu()
    variant_pairs = []
    for item in menu_items:
        if not item.get("available", True):
            continue
        for key_field in ("name_si", "name", "name_ta"):
            nm = (item.get(key_field) or "").strip().lower()
            if nm and len(nm) >= 2:
                variant_pairs.append((nm, item))
    # Sort strictly by actual phrase length descending so "කිරි තේ" ALWAYS matches before "තේ"!
    variant_pairs.sort(key=lambda pair: len(pair[0]), reverse=True)

    # 8a. Instant Dish Price Check ("චිකන් කොත්තු කීයද?", "how much is chicken fried rice?")
    if re.search(r"(කීයද|මිල|ගාන|ගාණ|price|how\s*much|விலை)", low):
        for nm, item in variant_pairs:
            pat = rf"(?<![a-zA-Z\u0D80-\u0DFF\u0B80-\u0BFF]){re.escape(nm)}(?![a-zA-Z])"
            if re.search(pat, low):
                p = item.get("price", 0)
                reply = {
                    "si": f"{item.get('name_si')} එකක මිල රුපියල් {p} යි. ඇණවුමට එක් කරන්නද?",
                    "ta": f"{item.get('name_ta') or item.get('name')} விலை ரூ. {p}.",
                    "en": f"{item.get('name')} is Rs. {p}. Would you like to order one?",
                }[lang]
                return {"ignore": False, "transcript": raw, "lang": lang, "reply": reply, "emotion": "happy"}
        return None

    # 8b. Multi-dish local ordering & item removal
    working = low
    matched_entries = []
    seen_item_ids = set()
    is_remove = bool(re.search(r"(එපා|අයින්|ඉවත්|remove|cancel|நீக்கு)", low))

    for nm, item in variant_pairs:
        if item["id"] in seen_item_ids:
            continue
        pat = rf"(?<![a-zA-Z\u0D80-\u0DFF\u0B80-\u0BFF]){re.escape(nm)}(?![a-zA-Z])"
        m_hit = re.search(pat, working)
        if m_hit:
            s_idx, e_idx = m_hit.span()
            after_ctx = working[e_idx : min(len(working), e_idx + 18)]
            before_ctx = working[max(0, s_idx - 16) : s_idx]
            qty = _parse_spoken_qty(after_ctx)
            if qty == 1 and not re.search(r"(\b1\b|එක|එකක්|එකයි|\bone\b|ஒன்று|ஒரு)", after_ctx):
                q_before = _parse_spoken_qty(before_ctx)
                if q_before > 1:
                    qty = q_before
            matched_entries.append((item, qty, s_idx))
            seen_item_ids.add(item["id"])
            working = working[:s_idx] + (" " * (e_idx - s_idx)) + working[e_idx:]

    if matched_entries:
        matched_entries.sort(key=lambda t: t[2])
        if is_remove:
            rem_ids = [it["id"] for it, _, _ in matched_entries]
            rem_names = ", ".join((it.get("name_si") or it.get("name")) for it, _, _ in matched_entries)
            return {
                "ignore": False,
                "transcript": raw,
                "lang": lang,
                "reply": f"හරි, {rem_names} ඇණවුමෙන් ඉවත් කළා.",
                "emotion": "happy",
                "cart_remove": rem_ids,
            }

        cart_add = [{"id": it["id"], "qty": q} for it, q, _ in matched_entries]
        if lang == "si":
            summary = " සහ ".join(f"{it.get('name_si')} {q}ක්" for it, q, _ in matched_entries)
            reply = f"හරි, {summary} ඔබේ ඇණවුමට එක් කළා. තව මොනවාද අවශ්‍ය?"
        elif lang == "ta":
            summary = ", ".join(f"{it.get('name_ta') or it.get('name')} ({q})" for it, q, _ in matched_entries)
            reply = f"சரி, {summary} சேர்க்கப்பட்டது."
        else:
            summary = " and ".join(f"{q} {it.get('name')}" for it, q, _ in matched_entries)
            reply = f"Added {summary} to your order. Anything else?"
        return {
            "ignore": False,
            "transcript": raw,
            "lang": lang,
            "reply": reply,
            "emotion": "excited",
            "cart_add": cart_add,
        }

    # 9. Friendly Instant Greetings
    if re.match(r"^(ආයුබෝවන්|හෙලෝ|හෙලෝ\s*සිරි|රොබෝ\s*සිරි|කොහොමද|hello|hi|hi\s*siri|hello\s*siri|வணக்கம்)$", low):
        reply = {
            "si": "ආයුබෝවන්! මම සිරිදේවි හෝටලයේ රොබෝ සිරි. ඔබට කන්න හෝ බොන්න මොනවාද ගෙනත් දෙන්න ඕනේ?",
            "ta": "வணக்கம்! நான் சிறிதேவி ஹோட்டலின் ரோபோ சிரி. உங்களுக்கு என்ன உணவு வேண்டும்?",
            "en": "Hello! I am Robot Siri at Siridevi Hotel. What would you like to eat or drink today?",
        }[lang]
        return {"ignore": False, "transcript": raw, "lang": lang, "reply": reply, "emotion": "excited"}

    return None


def normalize_mic_audio_for_gemini(audio_bytes: bytes, audio_mime: str) -> tuple[bytes, str]:
    """
    Convert raw phone MediaRecorder audio (webm/mp4/ogg) into crystal-clear, dynamically amplified
    16kHz mono PCM WAV using ffmpeg so far-field customer voices (1-2.5m from phone mic) are loud & clear.
    Stages input in RAM (/dev/shm) so seekable WebM/MP4 containers decode 100% reliably with zero SD wear.
    """
    if not audio_bytes or len(audio_bytes) < 250:
        return audio_bytes, audio_mime
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return audio_bytes, audio_mime
    ram_dir = Path("/dev/shm") if Path("/dev/shm").is_dir() else Path("/tmp")
    tmp_in = ram_dir / f"siri_mic_{threading.get_ident()}.bin"
    try:
        import io
        import wave

        tmp_in.write_bytes(audio_bytes)
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(tmp_in),
                "-af",
                "highpass=f=85,lowpass=f=7600,dynaudnorm=f=150:g=11:m=6.0",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "s16le",
                "pipe:1",
            ],
            capture_output=True,
            timeout=3.5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout and len(proc.stdout) > 800:
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(proc.stdout)
            return buf.getvalue(), "audio/wav"
    except Exception:
        pass
    finally:
        try:
            tmp_in.unlink(missing_ok=True)
        except Exception:
            pass
    return audio_bytes, audio_mime


def query_gemini_full_voice(
    audio_bytes: bytes | None,
    audio_mime: str,
    text_prompt: str,
    image_bytes: bytes | None,
    cart: list,
    table_name: str,
    surface: str = "customer_head",
) -> dict:
    # 1. Instant <2ms Local Fast-Path for common movement, menu, and order commands!
    if text_prompt and not audio_bytes:
        fast_hit = try_instant_local_command(text_prompt, cart)
        if fast_hit is not None:
            return fast_hit

    api_key = load_gemini_api_key()
    menu_items = load_menu()
    stations = list(load_stations().keys())
    active_orders = [o for o in load_orders() if o.get("status") != "completed"]

    if not api_key or genai is None:
        lang = detect_script_language(text_prompt) if text_prompt else "si"
        if text_prompt:
            msg = {
                "si": "මෙනුපත බලන්න 'මෙනු එක' කියන්න, නැත්නම් කැමති කෑම නම කෙලින්ම කියන්න.",
                "ta": "மெனுவைப் பார்க்க 'மெனு' என்று சொல்லுங்கள் அல்லது உணவு பெயரைச் சொல்லுங்கள்.",
                "en": "Say 'menu' to open the menu, or say any dish name to order.",
            }[lang]
        else:
            msg = {
                "si": "හඬ හඳුනාගැනීම සක්‍රීය කළා. දැන් කෙලින්ම කතා කරන්න.",
                "ta": "குரல் அறிதல் இயக்கப்பட்டது. இப்போது பேசுங்கள்.",
                "en": "Voice recognition ready. Please speak your command.",
            }[lang]
        return {
            "ignore": False,
            "transcript": text_prompt or "",
            "lang": lang,
            "reply": msg,
            "emotion": "happy",
            "use_browser_stt": True,
        }

    if audio_bytes:
        if len(audio_bytes) < 400:
            return {"ignore": True, "transcript": "", "reply": ""}
        audio_bytes, audio_mime = normalize_mic_audio_for_gemini(audio_bytes, audio_mime)

    client = _get_persistent_genai_client(api_key)
    sys_prompt = build_full_voice_system_instruction(
        menu_items=menu_items,
        stations=stations,
        cart=cart,
        table_name=table_name,
        surface=surface,
        active_orders=active_orders,
        teaching_station=ROBOT_STATE.get("teaching_station"),
    )

    contents = []
    with STATE_LOCK:
        recent = ROBOT_STATE["chat_history"][-4:]
    if recent:
        contents.append("Recent conversation:\n" + "\n".join(f"{m['role']}: {m['text']}" for m in recent))

    # Smart Camera Frame Gating: only attach JPEG frame when visual context is needed
    need_vision = bool(image_bytes) and (
        (text_prompt and VISUAL_QUERY_RE.search(text_prompt))
        or (audio_bytes is not None and len(image_bytes) <= 28000)
    )
    if need_vision and image_bytes:
        contents.append(genai_types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"))

    if audio_bytes:
        contents.append(genai_types.Part.from_bytes(data=audio_bytes, mime_type=audio_mime))
        contents.append(
            "Listen carefully to the customer's spoken audio above (Sinhala, Tamil, or English — even if soft or accented) and output the full voice-control JSON."
        )
    elif text_prompt:
        contents.append(f"Spoken command: {text_prompt}")

    settings_now = load_settings()
    thinking_budget = max(0, min(8192, int(settings_now.get("gemini_thinking_budget", 30))))

    last_err = None
    for model_name in ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"):
        try:
            cfg_kwargs = {
                "system_instruction": sys_prompt,
                "temperature": 0.25,
                "response_mime_type": "application/json",
            }
            if model_name.startswith("gemini-2.5") and hasattr(genai_types, "ThinkingConfig"):
                cfg_kwargs["thinking_config"] = genai_types.ThinkingConfig(thinking_budget=thinking_budget)
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=genai_types.GenerateContentConfig(**cfg_kwargs),
                )
            except Exception:
                # Unconditional fallback without thinking_config if endpoint enforces a higher minimum budget (e.g. >=128 or 0)
                if "thinking_config" in cfg_kwargs:
                    cfg_kwargs.pop("thinking_config", None)
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=genai_types.GenerateContentConfig(**cfg_kwargs),
                    )
                else:
                    raise
            parsed = extract_json_object(resp.text or "{}")
            ROBOT_STATE["last_ai_error"] = ""
            return parsed
        except Exception as exc:
            last_err = exc
            err_up = str(exc).upper()
            print(f"[Robot Siri Gemini Warning] {model_name}: {exc}", flush=True)
            # Fail fast without 3x model retry delay if the API key itself is rejected
            if any(k in err_up for k in ("API_KEY_INVALID", "API KEY NOT VALID", "UNAUTHENTICATED")):
                break
            continue

    err_txt = str(last_err or "")
    ROBOT_STATE["last_ai_error"] = err_txt[:240]
    lang = detect_script_language(text_prompt) if text_prompt else "si"
    if text_prompt:
        msg = {
            "si": "මෙනුපත බලන්න 'මෙනු එක' කියන්න, නැත්නම් කැමති කෑම නම කියන්න.",
            "ta": "மெனுவைப் பார்க்க 'மெனு' என்று சொல்லுங்கள் அல்லது உணவு பெயரைச் சொல்லுங்கள்.",
            "en": "Say 'menu' to open the menu, or name any dish to order.",
        }[lang]
        return {
            "ignore": False,
            "transcript": text_prompt,
            "lang": lang,
            "reply": msg,
            "emotion": "curious",
            "use_browser_stt": True,
            "error": err_txt,
        }

    return {
        "ignore": False,
        "transcript": "",
        "lang": "si",
        "reply": "ස්වයංක්‍රීය කටහඬ හඳුනාගැනීම සක්‍රීය කළා. දැන් නැවත කියන්න.",
        "emotion": "curious",
        "use_browser_stt": True,
        "error": err_txt,
    }


def apply_server_side_voice_actions(ai_result: dict) -> dict:
    """Execute physical motor moves, station routes, path teaching, speed, kitchen & menu updates."""
    effects = {}

    if ai_result.get("emergency_stop"):
        execute_motor_command("stop")
        effects["stopped"] = True

    if ai_result.get("speed_pwm") is not None:
        try:
            pwm = max(80, min(255, int(ai_result["speed_pwm"])))
            save_settings({"motor_speed": pwm})
            effects["speed_pwm"] = pwm
        except Exception:
            pass

    teach_act = (ai_result.get("teach_action") or "").strip()
    if teach_act:
        if teach_act.lower().startswith("start:"):
            st_name = teach_act.split(":", 1)[1].strip()
            if st_name:
                with STATE_LOCK:
                    ROBOT_STATE["teaching_station"] = st_name
                    ROBOT_STATE["teaching_steps"] = []
                effects["teaching"] = f"started:{st_name}"
        elif teach_act.lower() == "save":
            with STATE_LOCK:
                _flush_live_teach_watch()
                st_name = ROBOT_STATE.get("teaching_station")
                steps = list(ROBOT_STATE.get("teaching_steps") or [])
                ROBOT_STATE["teaching_station"] = None
                ROBOT_STATE["teaching_steps"] = []
            if st_name and steps:
                if steps[-1].get("cmd") != "stop":
                    steps.append({"cmd": "stop", "duration": 0.2})
                stations = load_stations()
                stations[st_name] = steps
                if st_name.lower() != "kitchen" and not st_name.startswith("Return:"):
                    stations[f"Return:{st_name}"] = compute_reverse_return_steps(steps)
                save_stations(stations)
                effects["teaching"] = f"saved:{st_name}"
        elif teach_act.lower() == "cancel":
            with STATE_LOCK:
                LIVE_TEACH_WATCH["cmd"] = None
                LIVE_TEACH_WATCH["start_ts"] = 0.0
                ROBOT_STATE["teaching_station"] = None
                ROBOT_STATE["teaching_steps"] = []
            execute_motor_command("stop")
            effects["teaching"] = "cancelled"

    set_table = (ai_result.get("set_table") or "").strip()
    if set_table:
        with STATE_LOCK:
            ROBOT_STATE["active_table"] = set_table
        effects["active_table"] = set_table

    motor_seq = ai_result.get("motor_sequence")
    if isinstance(motor_seq, list) and motor_seq and not ai_result.get("emergency_stop"):
        run_motor_sequence(motor_seq, target_label="Voice Control")
        effects["motor_sequence"] = len(motor_seq)

    goto_st = (ai_result.get("goto_station") or "").strip()
    if goto_st and not ai_result.get("emergency_stop"):
        run_station_route(goto_st)
        effects["goto_station"] = goto_st

    # Kitchen voice status & full autonomous delivery dispatch
    k_upd = ai_result.get("kitchen_update")
    if isinstance(k_upd, dict) and k_upd.get("target"):
        target = str(k_upd["target"]).strip().lower()
        new_st = k_upd.get("status", "ready")
        disp = bool(k_upd.get("dispatch_robot", False))
        orders = load_orders()
        matched_order = None
        for o in orders:
            if str(o.get("id", "")).lower() == target or str(o.get("table", "")).lower() == target:
                if o.get("status") != "completed":
                    o["status"] = new_st
                    matched_order = o
                    break
        if matched_order:
            save_orders(orders)
            effects["kitchen_order"] = matched_order["id"]
            if disp or (new_st == "ready" and ROBOT_STATE["autopilot"].get("enabled", True)):
                if ROBOT_STATE["autopilot"]["phase"] in ("STANDBY", "PATROLLING"):
                    start_autonomous_delivery(matched_order)

    # Menu voice price / availability update
    m_upd = ai_result.get("menu_update")
    if isinstance(m_upd, dict) and m_upd.get("id"):
        items = load_menu()
        for it in items:
            if it.get("id") == m_upd["id"]:
                if "available" in m_upd and m_upd["available"] is not None:
                    it["available"] = bool(m_upd["available"])
                if "price" in m_upd and m_upd["price"] is not None:
                    it["price"] = int(float(m_upd["price"]))
                save_menu(items)
                effects["menu_updated"] = it["id"]
                break

    return effects


# ---------------------------------------------------------------------------
# HTML INTERFACE ROUTES
# ---------------------------------------------------------------------------

@app.route("/")
@app.route("/customer")
def customer_live_ui():
    return render_template("customer.html")


@app.route("/kitchen")
def kitchen_kds_ui():
    return render_template("kitchen.html")


@app.route("/admin")
def admin_suite_ui():
    return render_template("admin.html")


@app.route("/qr")
def qr_sheet_ui():
    return render_template("qr_sheet.html")


@app.route("/api/qr.svg")
def api_local_qr_svg():
    """100% Offline Local LAN QR Vector SVG Generator so /qr works even without internet."""
    data_str = (request.args.get("data") or "https://10.101.40.210:5443/table/1").strip()
    try:
        import io
        import qrcode
        import qrcode.image.svg

        qr = qrcode.QRCode(version=None, box_size=10, border=2)
        qr.add_data(data_str)
        qr.make(fit=True)
        img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        return Response(buf.getvalue(), mimetype="image/svg+xml", headers={"Cache-Control": "public, max-age=3600"})
    except Exception:
        from urllib.parse import quote
        from flask import redirect
        return redirect(f"https://api.qrserver.com/v1/create-qr-code/?size=240x240&margin=8&data={quote(data_str)}")


@app.route("/table/<int:table_num>")
def table_qr_order_ui(table_num: int):
    t_num = max(1, min(8, int(table_num)))
    return render_template("table_order.html", table_name=f"Table {t_num}")


@app.route("/api/sales/summary", methods=["GET"])
def api_sales_summary():
    """Daily Sales Summary & Table Revenue Report for Siridevi Hotel Admin."""
    orders = load_orders()
    total_rev = sum(int(o.get("total", 0)) for o in orders)
    completed = [o for o in orders if o.get("status") == "completed"]
    completed_rev = sum(int(o.get("total", 0)) for o in completed)
    active = [o for o in orders if o.get("status") != "completed"]

    item_counts: dict[str, int] = {}
    by_table: dict[str, int] = {}
    for o in orders:
        tbl = o.get("table", "Table 1")
        by_table[tbl] = by_table.get(tbl, 0) + int(o.get("total", 0))
        for it in o.get("items") or []:
            nm = it.get("name_si") or it.get("name", "Item")
            item_counts[nm] = item_counts.get(nm, 0) + int(it.get("qty", 1))

    top_items = sorted(item_counts.items(), key=lambda kv: kv[1], reverse=True)[:5]
    return jsonify({
        "ok": True,
        "total_orders": len(orders),
        "completed_orders": len(completed),
        "active_orders": len(active),
        "total_revenue": total_rev,
        "completed_revenue": completed_rev,
        "top_items": [{"name": k, "qty": v} for k, v in top_items],
        "by_table": by_table,
    })


@app.route("/api/battery", methods=["GET", "POST"])
def api_battery():
    """Monitor Phone Head & Robot Chassis Battery % and auto-return to Kitchen Charger below 20%."""
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        trigger_return = False
        with STATE_LOCK:
            bat = ROBOT_STATE["battery"]
            if "phone_pct" in body:
                bat["phone_pct"] = max(0, min(100, int(body["phone_pct"])))
            if "phone_charging" in body:
                bat["phone_charging"] = bool(body["phone_charging"])
            if "robot_voltage" in body:
                v = float(body["robot_voltage"])
                bat["robot_voltage"] = round(v, 2)
                # 3S Li-ion / 12V SLA mapping (10.5V = 0%, 12.6V = 100%)
                bat["robot_pct"] = int(max(0, min(100, round((v - 10.5) / 2.1 * 100))))
            if "robot_pct" in body:
                bat["robot_pct"] = max(0, min(100, int(body["robot_pct"])))

            phone_low = bat["phone_pct"] <= 20 and not bat["phone_charging"]
            robot_low = bat["robot_pct"] <= 20
            bat["low_alert"] = phone_low or robot_low

            if bat["low_alert"] and (time.time() - bat.get("last_low_return_ts", 0.0)) > 180.0:
                if ROBOT_STATE["autopilot"]["phase"] in ("STANDBY", "PATROLLING"):
                    bat["last_low_return_ts"] = time.time()
                    ROBOT_STATE["autopilot"]["phase"] = "RETURNING_KITCHEN"
                    ROBOT_STATE["autopilot"]["destination"] = "Kitchen"
                    trigger_return = True

        if trigger_return:
            push_robot_speech(
                "මගේ බැටරිය සියයට විස්සට අඩුයි. මම ආරෝපණය සඳහා ස්වයංක්‍රීයව කුස්සිය වෙත යනවා.",
                lang="si",
                emotion="alert",
            )
            run_station_route("Kitchen", on_arrived=lambda _d: ROBOT_STATE["autopilot"].update({"phase": "STANDBY"}))

    return jsonify({"ok": True, "battery": ROBOT_STATE["battery"]})


# ---------------------------------------------------------------------------
# API ENDPOINTS
# ---------------------------------------------------------------------------

@app.route("/api/bootstrap")
def api_bootstrap():
    detect_esp32_bridge()
    return jsonify({
        "menu": load_menu(),
        "orders": load_orders(),
        "stations": load_stations(),
        "settings": load_settings(),
        "state": {k: v for k, v in ROBOT_STATE.items() if k != "outbound_queue"},
        "nav": NAV_ENGINE.snapshot(),
        "has_gemini_key": bool(load_gemini_api_key()),
    })


def _build_live_snapshot(consume_outbound: bool = False, include_orders: bool = False) -> dict:
    with STATE_LOCK:
        ROBOT_STATE["phone_connected"] = (time.time() - ROBOT_STATE["phone_last_seen"]) < 15.0
        ap = ROBOT_STATE["autopilot"]
        if ap["phase"] == "AWAITING_PICKUP" and ap["pickup_deadline"] > 0:
            ap["pickup_remaining_sec"] = max(0, int(round(ap["pickup_deadline"] - time.time())))
        else:
            ap["pickup_remaining_sec"] = 0
        queued = list(ROBOT_STATE["outbound_queue"])
        if consume_outbound and queued:
            ROBOT_STATE["outbound_queue"].clear()
        snapshot = {k: v for k, v in ROBOT_STATE.items() if k != "outbound_queue"}
        snapshot["outbound"] = queued
    snapshot["nav"] = NAV_ENGINE.snapshot()
    if include_orders:
        snapshot["orders"] = load_orders()
    return snapshot


@app.route("/api/state", methods=["GET", "POST"])
def api_state():
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        with STATE_LOCK:
            for key in ("mode", "emotion", "active_table", "sleeping"):
                if key in body:
                    ROBOT_STATE[key] = body[key]
            ROBOT_STATE["phone_connected"] = True
            ROBOT_STATE["phone_last_seen"] = time.time()
        notify_live_stream()
    return jsonify(_build_live_snapshot(consume_outbound=(request.args.get("consume") == "1")))


@app.route("/api/stream")
def api_stream():
    """
    Persistent Real-Time Server-Sent Events (SSE) Push Channel (<10ms latency).
    Keeps a single HTTP connection open continuously to Customer Head, Admin, and Kitchen screens!
    Query params:
      - role=customer : marks phone_connected=True and atomically consumes outbound speech/UI events
      - role=admin|kitchen : pushes live state + nav radar + active orders instantaneously
      - once=1 : emit initial frame and close (used for unit testing)
    """
    role = (request.args.get("role") or "admin").strip().lower()
    once = request.args.get("once") == "1"
    is_customer = role == "customer"
    include_orders = role in ("admin", "kitchen")

    def _event_gen():
        last_seq = -1
        while True:
            if is_customer:
                with STATE_LOCK:
                    ROBOT_STATE["phone_connected"] = True
                    ROBOT_STATE["phone_last_seen"] = time.time()

            with STREAM_COND:
                if last_seq != -1 and STREAM_SEQ["id"] == last_seq:
                    # Faster 0.55s tick while robot is moving or counting down pickup; 10s keep-alive heartbeat when idle
                    wait_timeout = (
                        0.55
                        if (ROBOT_STATE.get("mode") == "MOVING" or ROBOT_STATE["autopilot"]["phase"] == "AWAITING_PICKUP")
                        else 10.0
                    )
                    STREAM_COND.wait(timeout=wait_timeout)
                cur_seq = STREAM_SEQ["id"]

            payload = _build_live_snapshot(consume_outbound=is_customer, include_orders=include_orders)
            payload["seq"] = cur_seq
            last_seq = cur_seq
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            if once:
                break

    headers = {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return Response(stream_with_context(_event_gen()), mimetype="text/event-stream", headers=headers)


@app.route("/api/camera/frame", methods=["POST"])
def api_camera_frame():
    raw = request.get_data()
    if not raw and "frame" in request.files:
        raw = request.files["frame"].read()
    if raw:
        LATEST_CAMERA_FRAME["jpeg"] = raw
        LATEST_CAMERA_FRAME["ts"] = time.time()
        with STATE_LOCK:
            ROBOT_STATE["phone_connected"] = True
            ROBOT_STATE["phone_last_seen"] = time.time()
        if ROBOT_STATE.get("esp32_base_url"):
            threading.Thread(target=bridge_request, args=("/frame", "POST", raw, "image/jpeg"), daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/camera/latest.jpg")
def api_camera_latest():
    if LATEST_CAMERA_FRAME["jpeg"]:
        return Response(LATEST_CAMERA_FRAME["jpeg"], mimetype="image/jpeg")
    return Response(status=204)


@app.route("/api/live/interact", methods=["POST"])
def api_live_interact():
    with STATE_LOCK:
        ROBOT_STATE["mode"] = "THINKING"
        ROBOT_STATE["phone_connected"] = True
        ROBOT_STATE["phone_last_seen"] = time.time()
    notify_live_stream()

    audio_bytes = None
    audio_mime = "audio/webm"
    text_prompt = ""
    image_bytes = None
    cart = []
    table_name = ROBOT_STATE.get("active_table", "Table 1")
    surface = "customer_head"

    if (request.content_type and ("multipart/form-data" in request.content_type or "application/x-www-form-urlencoded" in request.content_type)) or request.form or request.files:
        if "audio" in request.files:
            af = request.files["audio"]
            audio_bytes = af.read()
            raw_mime = (af.mimetype or "").split(";")[0].strip().lower()
            if audio_bytes[:4] == b"\x1a\x45\xdf\xa3":
                audio_mime = "audio/webm"
            elif b"ftyp" in audio_bytes[:16]:
                audio_mime = "audio/mp4"
            elif audio_bytes[:4] == b"OggS":
                audio_mime = "audio/ogg"
            elif audio_bytes[:4] == b"RIFF":
                audio_mime = "audio/wav"
            elif raw_mime.startswith("audio/"):
                audio_mime = raw_mime
            else:
                audio_mime = "audio/webm"
        if "frame" in request.files:
            image_bytes = request.files["frame"].read()
            if image_bytes:
                LATEST_CAMERA_FRAME["jpeg"] = image_bytes
                LATEST_CAMERA_FRAME["ts"] = time.time()
        text_prompt = (request.form.get("text") or request.form.get("transcript") or "").strip()
        table_name = request.form.get("table") or table_name
        surface = request.form.get("surface") or "customer_head"
        try:
            cart = json.loads(request.form.get("cart") or "[]")
        except Exception:
            cart = []
    else:
        body = request.get_json(silent=True) or {}
        text_prompt = (body.get("text") or body.get("transcript") or "").strip()
        table_name = body.get("table") or table_name
        surface = body.get("surface") or "customer_head"
        cart = body.get("cart") or []

    if not image_bytes and LATEST_CAMERA_FRAME["jpeg"] and (time.time() - LATEST_CAMERA_FRAME["ts"] < 8.0):
        image_bytes = LATEST_CAMERA_FRAME["jpeg"]

    ai_result = query_gemini_full_voice(
        audio_bytes=audio_bytes,
        audio_mime=audio_mime,
        text_prompt=text_prompt,
        image_bytes=image_bytes,
        cart=cart,
        table_name=table_name,
        surface=surface,
    )

    if ai_result.get("ignore"):
        with STATE_LOCK:
            ROBOT_STATE["mode"] = "LISTENING"
        notify_live_stream()
        return jsonify({"ignore": True})

    lang = ai_result.get("lang", "si")
    if lang not in ("si", "ta", "en"):
        lang = detect_script_language(ai_result.get("reply", ""))
    reply_text = (ai_result.get("reply") or "").strip()
    transcript = (ai_result.get("transcript") or text_prompt or "").strip()

    # Sleep / Wake check
    ui_actions = ai_result.get("ui_actions") or []
    if isinstance(ui_actions, str):
        ui_actions = [ui_actions]
    if "wake_mode" in ui_actions:
        with STATE_LOCK:
            ROBOT_STATE["sleeping"] = False
    elif ROBOT_STATE.get("sleeping") and surface == "customer_head":
        # Check if user uttered wake word ("siri" / "සිරි" / "சிரி" / "wake" / "හෙලෝ")
        if not re.search(r"(siri|සිරි|சிரி|හෙලෝ|hello|නැගිටින්න|wake)", transcript, re.IGNORECASE):
            with STATE_LOCK:
                ROBOT_STATE["mode"] = "IDLE"
            notify_live_stream()
            return jsonify({"ignore": True, "sleeping": True})
        with STATE_LOCK:
            ROBOT_STATE["sleeping"] = False
    if "sleep_mode" in ui_actions:
        with STATE_LOCK:
            ROBOT_STATE["sleeping"] = True

    effects = apply_server_side_voice_actions(ai_result)

    # If waiting at a table for customer food pickup and customer says Thank You / Got it, complete delivery!
    if (
        ROBOT_STATE["autopilot"]["phase"] == "AWAITING_PICKUP"
        and re.search(r"(ස්තූති|ස්තුති|ගත්තා|හරි|thank|got it|நன்றி|எடுத்த)", transcript, re.IGNORECASE)
    ):
        threading.Thread(target=complete_autonomous_pickup, args=(False,), daemon=True).start()
        effects["pickup_completed"] = True

    audio_bytes, audio_mime, engine_used = synthesize_male_voice_audio(reply_text, lang=lang) if reply_text else (b"", "audio/mpeg", "empty")
    audio_b64 = base64.b64encode(audio_bytes).decode("ascii") if audio_bytes else ""
    cur_settings = load_settings()

    with STATE_LOCK:
        ROBOT_STATE["last_interaction_ts"] = time.time()
        if ROBOT_STATE["mode"] != "MOVING":
            ROBOT_STATE["mode"] = "SPEAKING" if reply_text else "LISTENING"
        ROBOT_STATE["emotion"] = ai_result.get("emotion", "happy")
        ROBOT_STATE["last_transcript"] = transcript
        ROBOT_STATE["last_reply"] = reply_text
        ROBOT_STATE["last_lang"] = lang
        ROBOT_STATE["last_voice_engine"] = engine_used
        if transcript:
            ROBOT_STATE["chat_history"].append({
                "role": "Voice (" + surface.split("_")[0].title() + ")",
                "text": transcript,
                "lang": lang,
                "time": datetime.now().strftime("%I:%M %p"),
            })
        if reply_text:
            ROBOT_STATE["chat_history"].append({
                "role": "Robot Siri",
                "text": reply_text,
                "lang": lang,
                "time": datetime.now().strftime("%I:%M %p"),
            })
        ROBOT_STATE["chat_history"] = ROBOT_STATE["chat_history"][-35:]
    notify_live_stream()

    return jsonify({
        "ignore": False,
        "transcript": transcript,
        "lang": lang,
        "reply": reply_text,
        "emotion": ai_result.get("emotion", "happy"),
        "emergency_stop": bool(ai_result.get("emergency_stop")),
        "ui_actions": ui_actions,
        "menu_category": ai_result.get("menu_category") or "",
        "set_table": ai_result.get("set_table") or "",
        "cart_add": ai_result.get("cart_add") or [],
        "cart_remove": ai_result.get("cart_remove") or [],
        "confirm_order": bool(ai_result.get("confirm_order")),
        "effects": effects,
        "teaching_station": ROBOT_STATE.get("teaching_station"),
        "audio_b64": audio_b64,
        "audio_mime": audio_mime,
        "voice_engine": engine_used,
        "robot_voice_fx": bool(cur_settings.get("robot_voice_fx", False)),
        "use_browser_stt": bool(ai_result.get("use_browser_stt")),
    })


@app.route("/api/announce", methods=["POST"])
def api_announce():
    body = request.get_json(silent=True) or {}
    text = (body.get("text") or "").strip()
    if not text:
        return jsonify({"ok": False, "error": "Empty text"}), 400
    lang = body.get("lang") or detect_script_language(text)
    audio_bytes, audio_mime, engine_used = synthesize_male_voice_audio(text, lang=lang)
    audio_b64 = base64.b64encode(audio_bytes).decode("ascii") if audio_bytes else ""

    with STATE_LOCK:
        ROBOT_STATE["last_reply"] = text
        ROBOT_STATE["last_lang"] = lang
        ROBOT_STATE["last_voice_engine"] = engine_used
        ROBOT_STATE["chat_history"].append({
            "role": "Robot Siri",
            "text": text,
            "lang": lang,
            "time": datetime.now().strftime("%I:%M %p"),
        })
        ROBOT_STATE["outbound_queue"].append({
            "type": "speak",
            "text": text,
            "lang": lang,
            "audio_b64": audio_b64,
            "audio_mime": audio_mime,
            "voice_engine": engine_used,
        })
    notify_live_stream()
    return jsonify({"ok": True, "lang": lang, "audio_b64": audio_b64, "audio_mime": audio_mime, "voice_engine": engine_used})


@app.route("/api/voice/status", methods=["GET"])
def api_voice_status():
    """Return live Male Robot Voice Engine & Gemini AI key diagnostics."""
    key = load_gemini_api_key()
    diag = get_voice_engine_diagnostics(load_settings(), has_gemini_key=bool(key))
    diag["last_voice_engine"] = ROBOT_STATE.get("last_voice_engine", "ready")
    diag["gemini_key_prefix"] = (key[:8] + "...") if key else ""
    diag["gemini_mode"] = (
        "Vertex AI Express (AQ.)"
        if key.startswith("AQ.")
        else ("Google AI Studio (AIza)" if key else "Not Configured")
    )
    diag["last_ai_error"] = ROBOT_STATE.get("last_ai_error", "")
    return jsonify({"ok": True, "voice": diag})


@app.route("/api/ai/test", methods=["POST"])
def api_ai_test():
    """Live test of Gemini AI key (supports both AIza... Google AI Studio and AQ.... Vertex AI keys)."""
    body = request.get_json(silent=True) or {}
    candidate_key = (body.get("api_key") or "").strip()
    if candidate_key:
        save_settings({"gemini_api_key": candidate_key})
    key = load_gemini_api_key()
    if not key or genai is None:
        return jsonify({
            "ok": False,
            "key_mode": "Not Configured",
            "error": "Gemini API යතුරක් හමු නොවීය (AIza... හෝ AQ.... යතුරක් ඇතුළත් කරන්න).",
        })
    key_mode = "Vertex AI Express (AQ.)" if key.startswith("AQ.") else "Google AI Studio (AIza)"
    try:
        client = _get_persistent_genai_client(key)
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents="සිංහලෙන් එක් කෙටි වාක්‍යයකින් 'ආයුබෝවන්, මම රොබෝ සිරි!' කියන්න.",
        )
        reply_txt = (resp.text or "").strip()
        ROBOT_STATE["last_ai_error"] = ""
        return jsonify({
            "ok": True,
            "key_mode": key_mode,
            "key_prefix": key[:8] + "...",
            "reply": reply_txt,
        })
    except Exception as exc:
        err_str = str(exc)[:260]
        ROBOT_STATE["last_ai_error"] = err_str
        return jsonify({
            "ok": False,
            "key_mode": key_mode,
            "key_prefix": key[:8] + "...",
            "error": err_str,
        })


@app.route("/api/voice/test", methods=["POST"])
def api_voice_test():
    """Synthesize and test Male Robot Voice in Sinhala, Tamil, or English (plays on Admin & optionally Robot Head)."""
    body = request.get_json(silent=True) or {}
    lang = (body.get("lang") or "si").strip().lower()
    if lang not in ("si", "ta", "en"):
        lang = "si"
    samples = {
        "si": "ආයුබෝවන්! මම සිරිදේවි හෝටලයේ රොබෝ සිරි. මගේ පැහැදිලි පිරිමි හඬ දැන් සෙමින් සහ ඉතා පැහැදිලිව ඇසෙනවා.",
        "ta": "வணக்கம்! நான் சிறிதேவி ஹோட்டலின் ரோபோ சிரி. எனது தெளிவான ஆண் குரல் இப்போது தயாராக உள்ளது.",
        "en": "Hello! I am Robot Siri at Siridevi Hotel. My clear male voice is active and ready to serve you.",
    }
    text = (body.get("text") or samples[lang]).strip()
    audio_bytes, audio_mime, engine_used = synthesize_male_voice_audio(text, lang=lang)
    audio_b64 = base64.b64encode(audio_bytes).decode("ascii") if audio_bytes else ""

    if body.get("broadcast_head", True) and audio_b64:
        with STATE_LOCK:
            ROBOT_STATE["outbound_queue"].append({
                "type": "speak",
                "text": text,
                "lang": lang,
                "emotion": "excited",
                "audio_b64": audio_b64,
                "audio_mime": audio_mime,
                "voice_engine": engine_used,
            })
        notify_live_stream()

    return jsonify({
        "ok": bool(audio_b64),
        "lang": lang,
        "text": text,
        "audio_b64": audio_b64,
        "audio_mime": audio_mime,
        "voice_engine": engine_used,
        "robot_voice_fx": bool(load_settings().get("robot_voice_fx", False)),
    })


@app.route("/api/menu", methods=["GET", "POST"])
def api_menu():
    if request.method == "GET":
        return jsonify(load_menu())
    body = request.get_json(silent=True) or {}
    items = load_menu()
    action = body.get("action", "upsert")
    if action == "delete":
        target_id = body.get("id")
        items = [m for m in items if m.get("id") != target_id]
        save_menu(items)
        return jsonify({"ok": True, "menu": items})

    item = body.get("item") or {}
    name = (item.get("name") or "").strip()
    if not name:
        return jsonify({"ok": False, "error": "Item name required"}), 400

    item_id = item.get("id") or re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    updated = False
    for existing in items:
        if existing.get("id") == item_id or existing.get("name", "").strip().lower() == name.lower():
            existing.update({
                "name": name,
                "name_si": (item.get("name_si") or existing.get("name_si") or name).strip(),
                "name_ta": (item.get("name_ta") or existing.get("name_ta") or name).strip(),
                "price": int(float(item.get("price", existing.get("price", 0)))),
                "category": (item.get("category") or existing.get("category") or "Short Eats").strip(),
                "photo": item.get("photo") or existing.get("photo") or "/static/foods/chicken_kottu.jpg",
                "available": bool(item.get("available", existing.get("available", True))),
            })
            updated = True
            break

    if not updated:
        items.append({
            "id": item_id,
            "name": name,
            "name_si": (item.get("name_si") or name).strip(),
            "name_ta": (item.get("name_ta") or name).strip(),
            "price": int(float(item.get("price", 0))),
            "category": (item.get("category") or "Short Eats").strip(),
            "photo": item.get("photo") or "/static/foods/chicken_kottu.jpg",
            "available": bool(item.get("available", True)),
        })

    save_menu(items)
    return jsonify({"ok": True, "menu": load_menu()})


@app.route("/api/menu/upload", methods=["POST"])
def api_menu_upload():
    if "image" not in request.files:
        return jsonify({"ok": False, "error": "No image uploaded"}), 400
    f = request.files["image"]
    ext = Path(f.filename or "food.jpg").suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".svg"):
        ext = ".jpg"
    fname = f"item_{int(time.time()*1000)}{ext}"
    f.save(str(UPLOADS_DIR / fname))
    return jsonify({"ok": True, "url": f"/static/uploads/{fname}"})


def complete_autonomous_pickup(timed_out: bool = False) -> None:
    """Complete food pickup at table, mark order completed, thank customer, and autonomously return to Kitchen."""
    with STATE_LOCK:
        ap = ROBOT_STATE["autopilot"]
        oid = ap.get("active_order_id")
        ap["active_order_id"] = None
        ap["pickup_deadline"] = 0.0
        ap["pickup_remaining_sec"] = 0
        lang = ROBOT_STATE.get("last_lang", "si")

    if oid:
        orders = load_orders()
        for o in orders:
            if str(o.get("id")) == str(oid):
                o["status"] = "completed"
                lang = o.get("lang", lang)
                break
        save_orders(orders)

    farewell = {
        "si": "බොහොම ස්තූතියි! රසවත් ආහාර වේලක් වේවා! මම දැන් නැවත කුස්සිය වෙත යනවා.",
        "ta": "மிக்க நன்றி! இனிய உணவாக அமையட்டும்! நான் இப்போது சமையலறைக்கு திரும்புகிறேன்.",
        "en": "Thank you very much! Enjoy your meal! I am returning to the kitchen now.",
    }.get(lang, "බොහොම ස්තූතියි! මම දැන් නැවත කුස්සිය වෙත යනවා.")
    push_robot_speech(farewell, lang=lang, emotion="happy")

    if ROBOT_STATE["autopilot"].get("auto_return_kitchen", True):
        with STATE_LOCK:
            ROBOT_STATE["autopilot"]["phase"] = "RETURNING_KITCHEN"
            ROBOT_STATE["autopilot"]["destination"] = "Kitchen"

        def _back_at_kitchen(_dest: str):
            with STATE_LOCK:
                if ROBOT_STATE["autopilot"]["phase"] == "RETURNING_KITCHEN":
                    ROBOT_STATE["autopilot"]["phase"] = "STANDBY"

        run_station_route("Kitchen", on_arrived=_back_at_kitchen)
    else:
        with STATE_LOCK:
            ROBOT_STATE["autopilot"]["phase"] = "STANDBY"


def start_autonomous_delivery(order: dict) -> None:
    """Autonomously plan A* path to order's table, dodge obstacles, announce arrival, and start pickup countdown."""
    oid = order.get("id")
    table = order.get("table", "Table 1")
    lang = order.get("lang", "si")
    wait_sec = int(ROBOT_STATE["autopilot"].get("pickup_wait_sec", 20))

    orders = load_orders()
    for o in orders:
        if str(o.get("id")) == str(oid):
            o["status"] = "delivering"
            break
    save_orders(orders)

    with STATE_LOCK:
        ap = ROBOT_STATE["autopilot"]
        ap["phase"] = "DELIVERING"
        ap["active_order_id"] = oid
        ap["destination"] = table
        ap["pickup_deadline"] = 0.0

    depart_msg = {
        "si": f"{table} ඇණවුම සූදානම්! මම දැන් ස්වයංක්‍රීයව {table} වෙත කෑම රැගෙන යනවා.",
        "ta": f"{table} ஆர்டர் தயார்! நான் இப்போது தானாகவே {table} நோக்கி உணவை எடுத்துச் செல்கிறேன்.",
        "en": f"Order for {table} is ready! Autonomously navigating to {table} now.",
    }.get(lang, f"මම දැන් {table} වෙත කෑම රැගෙන යනවා.")
    push_robot_speech(depart_msg, lang=lang, emotion="excited")

    def _arrived_at_table(_dest: str):
        with STATE_LOCK:
            ap2 = ROBOT_STATE["autopilot"]
            ap2["phase"] = "AWAITING_PICKUP"
            ap2["pickup_deadline"] = time.time() + wait_sec
            ap2["pickup_remaining_sec"] = wait_sec
        arrive_msg = {
            "si": f"{table}, ඔබේ කෑම ඇණවුම මම රැගෙන ආවා! කරුණාකර ආහාර ලබාගෙන 'ස්තූතියි' කියන්න.",
            "ta": f"{table}, உங்கள் உணவை எடுத்து வந்துள்ளேன்! உணவை எடுத்துக்கொண்டு நன்றி சொல்லுங்கள்.",
            "en": f"{table}, your food has arrived! Please pick up your plates and say thank you.",
        }.get(lang, f"{table}, ඔබේ කෑම ඇණවුම ලබාගන්න.")
        push_robot_speech(arrive_msg, lang=lang, emotion="excited")

    run_station_route(table, on_arrived=_arrived_at_table)


def autopilot_daemon_loop() -> None:
    """1Hz Central Self-Controlling Autonomous Mission Scheduler (Order Queue + Table Calls + Auto-Patrol)."""
    while True:
        time.sleep(1.0)
        try:
            with STATE_LOCK:
                ap = ROBOT_STATE["autopilot"]
                enabled = bool(ap.get("enabled", True))
                phase = ap.get("phase", "STANDBY")
                deadline = float(ap.get("pickup_deadline", 0.0))
                auto_patrol = bool(ap.get("auto_patrol", False))
                last_talk = float(ROBOT_STATE.get("last_interaction_ts", 0.0))

            if not enabled:
                continue

            # 1. Check if food pickup wait timer finished at table
            if phase == "AWAITING_PICKUP" and deadline > 0 and time.time() >= deadline:
                complete_autonomous_pickup(timed_out=True)
                continue

            # 2. When STANDBY (or PATROLLING without customer talking), check pending autonomous missions!
            talking_recently = (time.time() - last_talk) < 12.0
            if phase == "PATROLLING" and talking_recently:
                NAV_ENGINE.stop_navigation()
                with STATE_LOCK:
                    ROBOT_STATE["autopilot"]["phase"] = "STANDBY"
                continue

            if phase in ("STANDBY", "PATROLLING") and not talking_recently:
                # Priority A: Any order marked 'ready' in Kitchen or via Webhook -> Auto-deliver immediately!
                orders = load_orders()
                ready_orders = [o for o in reversed(orders) if o.get("status") == "ready"]
                if ready_orders:
                    start_autonomous_delivery(ready_orders[0])
                    continue

                # Priority B: Any customer table call queued via /api/webhook/call_robot
                if CALL_QUEUE:
                    target_tbl = CALL_QUEUE.pop(0)
                    with STATE_LOCK:
                        ROBOT_STATE["autopilot"]["phase"] = "DELIVERING"
                        ROBOT_STATE["autopilot"]["destination"] = target_tbl

                    def _greet_called_table(dest: str):
                        with STATE_LOCK:
                            ROBOT_STATE["autopilot"]["phase"] = "STANDBY"
                            ROBOT_STATE["last_interaction_ts"] = time.time()
                        push_robot_speech(
                            f"ආයුබෝවන් {dest}! මම රොබෝ සිරි. ඔබේ ඇණවුම මට කටහඬින් කියන්න.",
                            lang="si",
                            emotion="excited",
                        )

                    run_station_route(target_tbl, on_arrived=_greet_called_table)
                    continue

                # Priority C: Autonomous Table 1..8 Patrol when idle
                if auto_patrol and phase == "STANDBY" and time.time() >= ap.get("next_patrol_ts", 0.0):
                    idx = int(ap.get("patrol_index", 0)) % 8
                    patrol_tbl = f"Table {idx + 1}"
                    with STATE_LOCK:
                        ROBOT_STATE["autopilot"]["patrol_index"] = (idx + 1) % 8
                        ROBOT_STATE["autopilot"]["phase"] = "PATROLLING"
                        ROBOT_STATE["autopilot"]["destination"] = patrol_tbl

                    def _patrol_dwell(_dest: str):
                        with STATE_LOCK:
                            ROBOT_STATE["autopilot"]["phase"] = "STANDBY"
                            ROBOT_STATE["autopilot"]["next_patrol_ts"] = time.time() + 10.0

                    run_station_route(patrol_tbl, on_arrived=_patrol_dwell)
        except Exception:
            pass


_AUTOPILOT_STARTED = False


def ensure_autopilot_started() -> None:
    global _AUTOPILOT_STARTED
    if not _AUTOPILOT_STARTED:
        _AUTOPILOT_STARTED = True
        threading.Thread(target=autopilot_daemon_loop, daemon=True).start()


@app.route("/api/orders", methods=["GET", "POST"])
def api_orders():
    ensure_autopilot_started()
    if request.method == "GET":
        return jsonify(load_orders())

    body = request.get_json(silent=True) or {}
    items = body.get("items") or []
    if not items:
        return jsonify({"ok": False, "error": "No items in order"}), 400

    table = body.get("table") or ROBOT_STATE.get("active_table", "Table 1")
    lang = body.get("lang") or ROBOT_STATE.get("last_lang", "si")
    new_order = create_order_record(table=table, items=items, lang=lang, notes=body.get("notes") or "")
    total = new_order["total"]

    confirm_phrases = {
        "si": f"ස්තූතියි! {table} ඇණවුම කුස්සියට යැව්වා. මුළු මුදල රුපියල් {total} යි. කෑම සූදානම් වූ සැනින් මම රැගෙන එන්නම්!",
        "ta": f"நன்றி! {table} ஆர்டர் சமையலறைக்கு அனுப்பப்பட்டது. மொத்தம் {total} ரூபாய். உணவு தயாரானதும் நான் கொண்டு வருகிறேன்!",
        "en": f"Thank you! Your order for {table} has been sent to the kitchen. Total is {total} rupees. I will bring it automatically once ready!",
    }
    spoken = confirm_phrases.get(lang, confirm_phrases["si"])
    audio_bytes, audio_mime, engine_used = synthesize_male_voice_audio(spoken, lang=lang)
    audio_b64 = base64.b64encode(audio_bytes).decode("ascii") if audio_bytes else ""

    # Autonomous Return-to-Kitchen after taking order directly on Robot Siri at a table
    is_qr_order = "qr order" in str(body.get("notes") or "").lower()
    if (
        not is_qr_order
        and ROBOT_STATE["autopilot"].get("enabled", True)
        and ROBOT_STATE["autopilot"].get("auto_return_kitchen", True)
    ):
        def _delayed_return():
            time.sleep(4.2)
            should_return = False
            with STATE_LOCK:
                if (
                    ROBOT_STATE["autopilot"]["phase"] == "STANDBY"
                    and str(ROBOT_STATE["autopilot"].get("destination") or "Kitchen").lower() != "kitchen"
                ):
                    ROBOT_STATE["autopilot"]["phase"] = "RETURNING_KITCHEN"
                    ROBOT_STATE["autopilot"]["destination"] = "Kitchen"
                    should_return = True
            if should_return:
                run_station_route("Kitchen", on_arrived=lambda _d: ROBOT_STATE["autopilot"].update({"phase": "STANDBY", "destination": "Kitchen"}))

        threading.Thread(target=_delayed_return, daemon=True).start()

    return jsonify({"ok": True, "order": new_order, "spoken": spoken, "audio_b64": audio_b64, "audio_mime": audio_mime, "voice_engine": engine_used})


@app.route("/api/orders/<order_id>/status", methods=["POST"])
def api_order_status(order_id: str):
    ensure_autopilot_started()
    body = request.get_json(silent=True) or {}
    new_status = body.get("status", "preparing")
    dispatch_robot = bool(body.get("dispatch_robot", False))
    orders = load_orders()
    target_order = None
    for o in orders:
        if str(o.get("id")) == str(order_id):
            o["status"] = new_status
            target_order = o
            break
    save_orders(orders)

    # When Autopilot is ON and order becomes 'ready', or dispatch_robot=True, launch full autonomous delivery!
    if target_order and (dispatch_robot or (new_status == "ready" and ROBOT_STATE["autopilot"].get("enabled", True))):
        if ROBOT_STATE["autopilot"]["phase"] in ("STANDBY", "PATROLLING"):
            start_autonomous_delivery(target_order)

    return jsonify({"ok": True, "orders": load_orders()})


# ---------------------------------------------------------------------------
# AUTONOMOUS WEBHOOKS & ROS-COMPATIBLE NAVIGATION / OBSTACLE APIS
# ---------------------------------------------------------------------------

@app.route("/api/webhook/order", methods=["POST"])
def api_webhook_order():
    """
    Universal Order Webhook connecting any External Ordering System / POS / QR App
    directly to Robot Siri's Autonomous Routing Controller.
    Payload: {"table": "Table 3", "items": [{"name": "Chicken Kottu", "price": 900, "qty": 1}], "status": "pending"|"ready"}
    """
    ensure_autopilot_started()
    body = request.get_json(silent=True) or {}
    table = (body.get("table") or "Table 1").strip()
    if table.isdigit():
        table = f"Table {table}"
    items = body.get("items") or []
    if not items:
        return jsonify({"ok": False, "error": "items array required"}), 400
    lang = body.get("lang") or "si"
    new_order = create_order_record(table=table, items=items, lang=lang, notes=body.get("notes") or "")

    initial_status = (body.get("status") or "pending").lower()
    if initial_status == "ready" or body.get("auto_deliver"):
        orders = load_orders()
        for o in orders:
            if o["id"] == new_order["id"]:
                o["status"] = "ready"
                new_order = o
                break
        save_orders(orders)
        if ROBOT_STATE["autopilot"].get("enabled", True) and ROBOT_STATE["autopilot"]["phase"] in ("STANDBY", "PATROLLING"):
            start_autonomous_delivery(new_order)

    return jsonify({"ok": True, "order": new_order, "autopilot_phase": ROBOT_STATE["autopilot"]["phase"]})


@app.route("/api/webhook/call_robot", methods=["POST"])
def api_webhook_call_robot():
    """Webhook to summon Robot Siri autonomously to any table (Table 1 .. Table 8)."""
    ensure_autopilot_started()
    body = request.get_json(silent=True) or {}
    table = (body.get("table") or "Table 1").strip()
    if table.isdigit():
        table = f"Table {table}"
    if table not in CALL_QUEUE:
        CALL_QUEUE.append(table)
    return jsonify({"ok": True, "queued_table": table, "queue_length": len(CALL_QUEUE)})


@app.route("/api/nav/map", methods=["GET"])
def api_nav_map():
    return jsonify(NAV_ENGINE.snapshot())


@app.route("/api/nav/sensor", methods=["POST"])
def api_nav_sensor():
    """Receive 3-zone (Left/Center/Right) obstacle clearances from Phone Camera Vision or ESP32 Ultrasonic/LiDAR."""
    body = request.get_json(silent=True) or {}
    # Auto-lock onto ESP32 LAN IP for <1ms UDP Fast-Lane + Keep-Alive whenever ESP32 posts ultrasonic data!
    remote_ip = (request.remote_addr or "").strip()
    if body.get("esp32") and remote_ip and remote_ip not in ("127.0.0.1", "::1"):
        with STATE_LOCK:
            ROBOT_STATE["esp32_lan_ip"] = remote_ip
            if not ROBOT_STATE.get("esp32_base_url"):
                ROBOT_STATE["esp32_base_url"] = f"http://{remote_ip}"
                ROBOT_STATE["esp32_bridge"] = f"ESP32 ({remote_ip} • UDP+KeepAlive)"
    sens = NAV_ENGINE.update_sensor_zones(
        left_clear=body.get("left_clear", 1.0),
        center_clear=body.get("center_clear", 1.0),
        right_clear=body.get("right_clear", 1.0),
        center_cm=body.get("center_cm", 200),
    )
    with STATE_LOCK:
        was_blocked = ROBOT_STATE["autopilot"]["obstacle_blocked"]
        now_blocked = sens["center_clear"] < 0.42 or sens["center_cm"] < 45
        ROBOT_STATE["autopilot"]["obstacle_blocked"] = now_blocked
    if was_blocked != now_blocked:
        notify_live_stream()
    return jsonify({"ok": True, "sensors": sens, "nav_status": NAV_ENGINE.nav_status})


@app.route("/api/nav/obstacle", methods=["POST"])
def api_nav_obstacle():
    """Place or clear dynamic obstacles on the 24x16 map to test/trigger real-time A* obstacle avoidance."""
    body = request.get_json(silent=True) or {}
    if body.get("clear"):
        NAV_ENGINE.clear_obstacles()
    elif "x" in body and "y" in body:
        NAV_ENGINE.add_dynamic_obstacle(int(body["x"]), int(body["y"]), ttl_sec=float(body.get("ttl", 30.0)))
    notify_live_stream()
    return jsonify({"ok": True, "nav": NAV_ENGINE.snapshot()})


@app.route("/api/autopilot/config", methods=["GET", "POST"])
def api_autopilot_config():
    ensure_autopilot_started()
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        with STATE_LOCK:
            ap = ROBOT_STATE["autopilot"]
            for k in ("enabled", "auto_patrol", "auto_return_kitchen", "pickup_wait_sec"):
                if k in body:
                    ap[k] = body[k]
            if not ap["enabled"]:
                NAV_ENGINE.stop_navigation()
                ap["phase"] = "MANUAL_HOLD"
            elif ap["phase"] == "MANUAL_HOLD":
                ap["phase"] = "STANDBY"
        save_settings({
            "autopilot_enabled": ROBOT_STATE["autopilot"]["enabled"],
            "auto_patrol": ROBOT_STATE["autopilot"]["auto_patrol"],
            "auto_return_kitchen": ROBOT_STATE["autopilot"]["auto_return_kitchen"],
            "pickup_wait_sec": ROBOT_STATE["autopilot"]["pickup_wait_sec"],
        })
    return jsonify({"ok": True, "autopilot": ROBOT_STATE["autopilot"]})


@app.route("/api/autopilot/pickup_done", methods=["POST"])
def api_autopilot_pickup_done():
    threading.Thread(target=complete_autonomous_pickup, args=(False,), daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/motor/<cmd_name>", methods=["POST", "GET"])
def api_motor(cmd_name: str):
    if cmd_name not in ("forward", "backward", "left", "right", "stop"):
        return jsonify({"ok": False, "error": "Invalid motor command"}), 400
    if cmd_name == "stop":
        NAV_ENGINE.stop_navigation()
    body = request.get_json(silent=True) or {}
    return jsonify(execute_motor_command(cmd_name, speed=body.get("speed"), record_teach=True))


@app.route("/api/motor/maneuver", methods=["POST"])
def api_motor_maneuver():
    body = request.get_json(silent=True) or {}
    kind = (body.get("kind") or "").strip().lower()
    spd = body.get("speed")
    sequences = {
        "step_forward": [{"cmd": "forward", "duration": 1.2, "speed": spd}, {"cmd": "stop", "duration": 0.1}],
        "step_backward": [{"cmd": "backward", "duration": 1.2, "speed": spd}, {"cmd": "stop", "duration": 0.1}],
        "turn_left_90": [{"cmd": "left", "duration": 0.85, "speed": spd}, {"cmd": "stop", "duration": 0.1}],
        "turn_right_90": [{"cmd": "right", "duration": 0.85, "speed": spd}, {"cmd": "stop", "duration": 0.1}],
        "turn_180": [{"cmd": "left", "duration": 1.7, "speed": spd}, {"cmd": "stop", "duration": 0.1}],
        "spin_360": [{"cmd": "left", "duration": 3.3, "speed": spd}, {"cmd": "stop", "duration": 0.1}],
        "dance": [
            {"cmd": "left", "duration": 0.45, "speed": spd},
            {"cmd": "right", "duration": 0.9, "speed": spd},
            {"cmd": "left", "duration": 0.45, "speed": spd},
            {"cmd": "stop", "duration": 0.1},
        ],
    }
    if kind == "stop":
        NAV_ENGINE.stop_navigation()
        return jsonify(execute_motor_command("stop"))
    seq = sequences.get(kind)
    if not seq:
        return jsonify({"ok": False, "error": "Unknown maneuver"}), 400
    run_motor_sequence(seq, target_label=kind)
    return jsonify({"ok": True, "maneuver": kind})


@app.route("/api/admin/remote_ui", methods=["POST"])
def api_admin_remote_ui():
    body = request.get_json(silent=True) or {}
    action = (body.get("action") or "").strip()
    value = (body.get("value") or "").strip()
    with STATE_LOCK:
        if action == "set_table" and value:
            ROBOT_STATE["active_table"] = value
        ROBOT_STATE["outbound_queue"].append({"type": "ui", "action": action, "value": value})
    notify_live_stream()
    return jsonify({"ok": True, "action": action, "value": value})


@app.route("/api/teach/live", methods=["GET", "POST"])
def api_teach_live():
    """
    Full Multi-Modal Teaching Mode API:
    - action='start': Begin live Hold-to-Drive / Voice stopwatch recording for a station (e.g., 'Table 3')
    - action='save': Save taught steps + optional Auto-Reverse Return-to-Kitchen path ('Return:Table 3')
    - action='cancel': Stop and discard active teaching buffer
    - action='pin_map': Pin exact (x, y) coordinates of any Table/Station on the 24x16 2D Hotel Map
    - action='mode': Toggle use_taught_paths (Taught Path + Obstacle Guard vs Pure 2D Grid A*)
    """
    if request.method == "GET":
        settings = load_settings()
        return jsonify({
            "ok": True,
            "teaching_station": ROBOT_STATE.get("teaching_station"),
            "teaching_steps": ROBOT_STATE.get("teaching_steps", []),
            "use_taught_paths": bool(settings.get("use_taught_paths", True)),
            "stations": load_stations(),
            "nav": NAV_ENGINE.snapshot(),
        })

    body = request.get_json(silent=True) or {}
    action = (body.get("action") or "").strip().lower()
    station = (body.get("station") or "").strip()

    if action == "start":
        if not station:
            return jsonify({"ok": False, "error": "Station name required"}), 400
        NAV_ENGINE.stop_navigation()
        with STATE_LOCK:
            LIVE_TEACH_WATCH["cmd"] = None
            LIVE_TEACH_WATCH["start_ts"] = 0.0
            ROBOT_STATE["teaching_station"] = station
            ROBOT_STATE["teaching_steps"] = []
        notify_live_stream()
        return jsonify({"ok": True, "teaching_station": station, "teaching_steps": []})

    if action == "cancel":
        with STATE_LOCK:
            LIVE_TEACH_WATCH["cmd"] = None
            LIVE_TEACH_WATCH["start_ts"] = 0.0
            ROBOT_STATE["teaching_station"] = None
            ROBOT_STATE["teaching_steps"] = []
        execute_motor_command("stop")
        return jsonify({"ok": True, "teaching_station": None})

    if action == "save":
        with STATE_LOCK:
            _flush_live_teach_watch()
            target_st = station or ROBOT_STATE.get("teaching_station") or ""
            recorded = list(body.get("steps") or ROBOT_STATE.get("teaching_steps") or [])
            ROBOT_STATE["teaching_station"] = None
            ROBOT_STATE["teaching_steps"] = []
        if not target_st:
            return jsonify({"ok": False, "error": "No station selected to save"}), 400
        if not recorded:
            return jsonify({"ok": False, "error": "No steps recorded yet"}), 400
        if recorded[-1].get("cmd") != "stop":
            recorded.append({"cmd": "stop", "duration": 0.2})

        stations = load_stations()
        stations[target_st] = recorded
        auto_rev = bool(body.get("auto_reverse", True))
        rev_steps = []
        if auto_rev and target_st.lower() != "kitchen" and not target_st.startswith("Return:"):
            rev_steps = compute_reverse_return_steps(recorded)
            stations[f"Return:{target_st}"] = rev_steps
        save_stations(stations)
        return jsonify({
            "ok": True,
            "saved_station": target_st,
            "steps_count": len(recorded),
            "auto_reverse_saved": bool(rev_steps),
            "reverse_station": f"Return:{target_st}" if rev_steps else "",
            "stations": stations,
        })

    if action == "pin_map":
        if not station or "x" not in body or "y" not in body:
            return jsonify({"ok": False, "error": "station, x, y required"}), 400
        gx, gy = int(body["x"]), int(body["y"])
        updated_coords = NAV_ENGINE.set_station_coord(station, gx, gy)
        settings = load_settings()
        sc = dict(settings.get("station_coords") or {})
        sc[station] = [max(0, min(23, gx)), max(0, min(15, gy))]
        save_settings({"station_coords": sc})
        return jsonify({"ok": True, "station": station, "coord": sc[station], "nav": NAV_ENGINE.snapshot()})

    if action == "mode":
        use_taught = bool(body.get("use_taught_paths", True))
        save_settings({"use_taught_paths": use_taught})
        return jsonify({"ok": True, "use_taught_paths": use_taught})

    return jsonify({"ok": False, "error": "Unknown teach action"}), 400


@app.route("/api/stations", methods=["GET", "POST"])
def api_stations():
    if request.method == "GET":
        return jsonify(load_stations())
    body = request.get_json(silent=True) or {}
    stations = load_stations()
    name = (body.get("name") or "").strip()
    if body.get("action") == "delete" and name in stations:
        stations.pop(name, None)
        stations.pop(f"Return:{name}", None)
        save_stations(stations)
        return jsonify({"ok": True, "stations": stations})
    if name:
        steps = body.get("steps") or [{"cmd": "forward", "duration": 2.0}, {"cmd": "stop", "duration": 0.2}]
        if steps[-1].get("cmd") != "stop":
            steps.append({"cmd": "stop", "duration": 0.2})
        stations[name] = steps
        if body.get("auto_reverse", True) and name.lower() != "kitchen" and not name.startswith("Return:"):
            stations[f"Return:{name}"] = compute_reverse_return_steps(steps)
        save_stations(stations)
    return jsonify({"ok": True, "stations": stations})


@app.route("/api/stations/go", methods=["POST"])
def api_stations_go():
    ensure_autopilot_started()
    body = request.get_json(silent=True) or {}
    station = (body.get("station") or "").strip()
    if not station:
        return jsonify({"ok": False, "error": "Station required"}), 400
    res = run_station_route(station)
    if body.get("announce", True):
        msg = f"Heading to {station} now." if ROBOT_STATE.get("last_lang") == "en" else f"මම දැන් ස්වයංක්‍රීයව {station} වෙත යනවා."
        push_robot_speech(msg, lang="en" if ROBOT_STATE.get("last_lang") == "en" else "si", emotion="curious")
    return jsonify(res)


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "GET":
        return jsonify(load_settings())
    body = request.get_json(silent=True) or {}
    return jsonify({"ok": True, "settings": save_settings(body)})


def prewarm_common_tts_cache() -> None:
    """Pre-synthesize high-frequency Male Robot Voice phrases in background so instant commands speak in 0ms."""
    common = [
        ("හරි, මම එතනම නැවතුනා.", "si"),
        ("හරි! මෙනුපත පූර්ණ තිරයේ දැම්මා. කැමති කෑමක් කියන්න.", "si"),
        ("හරි, මෙනුපත වැහුවා.", "si"),
        ("ඉදිරියට යනවා.", "si"),
        ("පසුපසට යනවා.", "si"),
        ("වමට හැරෙනවා.", "si"),
        ("දකුණට හැරෙනවා.", "si"),
        ("හරි, මම දැන් කුස්සිය වෙත යනවා.", "si"),
        ("හරි, ඔබේ ඇණවුම දැන්ම කුස්සියට යවනවා!", "si"),
        ("இதோ முழுத் திரை மெனு! விரும்பிய உணவைச் சொல்லுங்கள்.", "ta"),
        ("சரி, நின்றுவிட்டேன்.", "ta"),
        ("Here is the fullscreen menu! Tell me what you would like.", "en"),
        ("Stopped immediately.", "en"),
    ]
    for txt, lg in common:
        try:
            synthesize_male_voice_mp3(txt, lang=lg)
        except Exception:
            pass


def _run_http_mirror(port: int = 5480):
    try:
        app.run(host="0.0.0.0", port=port, threaded=True, use_reloader=False)
    except Exception:
        pass


if __name__ == "__main__":
    load_menu()
    load_settings()
    detect_esp32_bridge()
    ensure_autopilot_started()
    threading.Thread(target=prewarm_common_tts_cache, daemon=True).start()
    _get_persistent_genai_client(load_gemini_api_key())

    https_port = int(os.environ.get("SIRI_HTTPS_PORT", "5443"))
    http_port = int(os.environ.get("SIRI_HTTP_PORT", "5480"))

    cert_candidates = [
        (HOME_DIR / "cert.pem", HOME_DIR / "key.pem"),
        (BASE_DIR / "cert.pem", BASE_DIR / "key.pem"),
    ]
    ssl_ctx = None
    for c_path, k_path in cert_candidates:
        if c_path.is_file() and k_path.is_file():
            ssl_ctx = (str(c_path), str(k_path))
            break

    if ssl_ctx:
        threading.Thread(target=_run_http_mirror, args=(http_port,), daemon=True).start()
        print(f"\n=======================================================")
        print(f" ROBOT SIRI 100% AUTONOMOUS + TURBO LIVE STREAM ONLINE!")
        print(f" [Phone Robot Head - Live AI]: https://0.0.0.0:{https_port}/")
        print(f" [Kitchen Display (KDS)]:      https://0.0.0.0:{https_port}/kitchen")
        print(f" [Admin & 2D Nav Radar Suite]: https://0.0.0.0:{https_port}/admin")
        print(f" [Persistent SSE Stream]:      https://0.0.0.0:{https_port}/api/stream")
        print(f"=======================================================\n")
        app.run(host="0.0.0.0", port=https_port, ssl_context=ssl_ctx, threaded=True, use_reloader=False)
    else:
        app.run(host="0.0.0.0", port=http_port, threaded=True, use_reloader=False)
