#!/usr/bin/env python3
"""
Robot Siri Live - Unified Trilingual AI Server (Customer Head + Kitchen KDS + Admin Suite)
Designed for Raspberry Pi (aarch64) + ESP32 + Android Phone Head (Mic, Camera, Display, Speaker).
Supports Sinhala (si-LK-SameeraNeural), Tamil (ta-LK-KumarNeural), and English (en-US-GuyNeural).
"""

import asyncio
import base64
import hashlib
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request, send_from_directory

try:
    import edge_tts
except ImportError:
    edge_tts = None

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:
    genai = None
    genai_types = None

BASE_DIR = Path(__file__).resolve().parent
HOME_DIR = Path.home()
STATIC_DIR = BASE_DIR / "static"
FOODS_DIR = STATIC_DIR / "foods"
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
ROBOT_STATE = {
    "mode": "IDLE",  # IDLE, LISTENING, THINKING, SPEAKING, MOVING
    "emotion": "happy",
    "active_table": "Table 1",
    "last_transcript": "",
    "last_reply": "ආයුබෝවන්! මම සිරිදේවි හෝටලයේ රොබෝ සිරි.",
    "last_lang": "si",
    "esp32_bridge": "detecting",
    "esp32_base_url": None,
    "phone_connected": False,
    "phone_last_seen": 0.0,
    "battery_level": 100,
    "moving_target": None,
    "outbound_queue": [],  # messages/actions pushed from Admin or Kitchen to Robot Phone Head
    "chat_history": [],
}

LATEST_CAMERA_FRAME = {
    "jpeg": None,
    "ts": 0.0,
}

# Male Robot Voices (Sri Lankan Sinhala, Sri Lankan Tamil, English)
MALE_VOICES = {
    "si": "si-LK-SameeraNeural",
    "ta": "ta-LK-KumarNeural",
    "en": "en-US-GuyNeural",
}

DEFAULT_SETTINGS = {
    "motor_speed": 180,
    "speech_rate": "+5%",
    "speech_pitch": "-3Hz",
    "volume": 1.0,
    "camera_stream": True,
    "hands_free_live": True,
    "voice_si": "si-LK-SameeraNeural",
    "voice_ta": "ta-LK-KumarNeural",
    "voice_en": "en-US-GuyNeural",
    "hotel_name": "SIRIDEVI HOTEL",
    "robot_name": "Robot Siri",
}

DEFAULT_STATIONS = {
    "Table 1": [{"cmd": "forward", "duration": 2.5}, {"cmd": "stop", "duration": 0.2}],
    "Table 2": [{"cmd": "forward", "duration": 3.5}, {"cmd": "left", "duration": 0.8}, {"cmd": "stop", "duration": 0.2}],
    "Table 3": [{"cmd": "forward", "duration": 3.5}, {"cmd": "right", "duration": 0.8}, {"cmd": "stop", "duration": 0.2}],
    "Table 4": [{"cmd": "forward", "duration": 5.0}, {"cmd": "stop", "duration": 0.2}],
    "Kitchen": [{"cmd": "backward", "duration": 3.0}, {"cmd": "stop", "duration": 0.2}],
    "Bar": [{"cmd": "left", "duration": 1.0}, {"cmd": "forward", "duration": 2.0}, {"cmd": "stop", "duration": 0.2}],
}


def load_gemini_api_key() -> str:
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    for candidate in (HOME_DIR / ".gemini_key", HOME_DIR / "gemini_key.txt", BASE_DIR / ".gemini_key"):
        if candidate.is_file():
            raw = candidate.read_text(encoding="utf-8", errors="ignore").strip()
            if "=" in raw and raw.startswith("GEMINI"):
                raw = raw.split("=", 1)[1].strip().strip('"').strip("'")
            if raw:
                return raw
    return ""


def load_settings() -> dict:
    if SETTINGS_FILE.is_file():
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            merged = {**DEFAULT_SETTINGS, **data}
            return merged
        except Exception:
            pass
    SETTINGS_FILE.write_text(json.dumps(DEFAULT_SETTINGS, indent=2), encoding="utf-8")
    return dict(DEFAULT_SETTINGS)


def save_settings(new_data: dict) -> dict:
    current = load_settings()
    current.update(new_data)
    SETTINGS_FILE.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return current


def load_menu() -> list:
    if not MENU_FILE.is_file():
        if DEFAULT_MENU_FILE.is_file():
            items = json.loads(DEFAULT_MENU_FILE.read_text(encoding="utf-8"))
        else:
            items = []
        # Preserve any non-zero custom prices the user already set in ~/menu.json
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
        return json.loads(MENU_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_menu(items: list) -> None:
    # Deduplicate by normalized name / id so duplicates never creep back in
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
        item.setdefault("category", "Main Course")
        item.setdefault("price", 0)
        item.setdefault("photo", "/static/foods/chicken_kottu.jpg")
        item.setdefault("available", True)
        deduped.append(item)

    MENU_FILE.write_text(json.dumps(deduped, ensure_ascii=False, indent=2), encoding="utf-8")
    # Also sync ~/menu.json safely (making a one-time backup first)
    try:
        bak = HOME_DIR / "menu.json.siri_bak"
        if HOME_MENU_FILE.is_file() and not bak.is_file():
            bak.write_text(HOME_MENU_FILE.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
        HOME_MENU_FILE.write_text(json.dumps(deduped, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_orders() -> list:
    if ORDERS_FILE.is_file():
        try:
            raw = json.loads(ORDERS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                normalized = []
                for idx, o in enumerate(raw):
                    if not isinstance(o, dict):
                        continue
                    normalized.append({
                        "id": o.get("id", f"ORD-{1000 + idx}"),
                        "table": o.get("table", "Table 1"),
                        "items": o.get("items", []),
                        "total": o.get("total", 0),
                        "status": o.get("status", "pending"),
                        "notes": o.get("notes", ""),
                        "lang": o.get("lang", "si"),
                        "created_at": o.get("created_at") or o.get("timestamp") or o.get("time") or datetime.now().strftime("%H:%M:%S"),
                    })
                return normalized
        except Exception:
            pass
    return []


def save_orders(orders: list) -> None:
    ORDERS_FILE.write_text(json.dumps(orders, ensure_ascii=False, indent=2), encoding="utf-8")


def detect_esp32_bridge() -> str | None:
    """Auto-detect local app.py bridge on port 5000 (HTTPS or HTTP)."""
    if ROBOT_STATE["esp32_base_url"]:
        return ROBOT_STATE["esp32_base_url"]
    ctx = ssl._create_unverified_context()
    for base in ("https://127.0.0.1:5000", "http://127.0.0.1:5000"):
        try:
            req = urllib.request.Request(f"{base}/api/v1/status", method="GET")
            with urllib.request.urlopen(req, timeout=0.8, context=ctx if base.startswith("https") else None) as resp:
                if resp.status < 500:
                    ROBOT_STATE["esp32_base_url"] = base
                    ROBOT_STATE["esp32_bridge"] = "connected"
                    return base
        except Exception:
            continue
    ROBOT_STATE["esp32_bridge"] = "standalone"
    return None


def bridge_request(path: str, method: str = "GET", payload: dict | bytes | None = None, content_type: str = "application/json"):
    base = detect_esp32_bridge()
    if not base:
        return None
    ctx = ssl._create_unverified_context() if base.startswith("https") else None
    data = None
    headers = {}
    if isinstance(payload, dict):
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif isinstance(payload, (bytes, bytearray)):
        data = bytes(payload)
        headers["Content-Type"] = content_type
    try:
        req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=2.0, context=ctx) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            try:
                return json.loads(body)
            except Exception:
                return {"ok": True, "raw": body}
    except Exception:
        return None


def load_stations() -> dict:
    # Try reading from existing app.py /api/v1/commands or ~/routes.json first
    remote = bridge_request("/api/v1/commands", "GET")
    if isinstance(remote, dict) and remote:
        # Merge with local stations if present
        stations = dict(DEFAULT_STATIONS)
        if STATIONS_FILE.is_file():
            try:
                stations.update(json.loads(STATIONS_FILE.read_text(encoding="utf-8")))
            except Exception:
                pass
        for k, v in remote.items():
            if isinstance(v, list):
                stations[k] = v
        return stations

    if STATIONS_FILE.is_file():
        try:
            return json.loads(STATIONS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    STATIONS_FILE.write_text(json.dumps(DEFAULT_STATIONS, indent=2), encoding="utf-8")
    return dict(DEFAULT_STATIONS)


def save_stations(stations: dict) -> None:
    STATIONS_FILE.write_text(json.dumps(stations, ensure_ascii=False, indent=2), encoding="utf-8")
    bridge_request("/api/v1/commands", "POST", stations)


def execute_motor_command(cmd_name: str, speed: int | None = None) -> dict:
    settings = load_settings()
    spd = speed if speed is not None else int(settings.get("motor_speed", 180))
    with STATE_LOCK:
        ROBOT_STATE["mode"] = "IDLE" if cmd_name == "stop" else "MOVING"
        if cmd_name == "stop":
            ROBOT_STATE["moving_target"] = None

    res = bridge_request(f"/cmd/{cmd_name}", "GET")
    if res is None:
        res = bridge_request("/api/v1/move", "POST", {"cmd": cmd_name, "speed": spd})
    return {"ok": True, "cmd": cmd_name, "speed": spd, "bridge": res is not None}


def run_station_route(station_name: str) -> dict:
    stations = load_stations()
    steps = stations.get(station_name, [])
    with STATE_LOCK:
        ROBOT_STATE["mode"] = "MOVING"
        ROBOT_STATE["moving_target"] = station_name
        ROBOT_STATE["active_table"] = station_name if station_name.lower().startswith("table") else ROBOT_STATE["active_table"]

    # Try native bridge /api/v1/run first; otherwise replay steps directly
    bridged = bridge_request("/api/v1/run", "POST", {"name": station_name})
    if bridged is None and steps:
        def _worker():
            for step in steps:
                if ROBOT_STATE.get("moving_target") != station_name:
                    break
                c = step.get("cmd", "stop")
                dur = float(step.get("duration", 1.0))
                execute_motor_command(c)
                time.sleep(max(0.1, min(dur, 15.0)))
            execute_motor_command("stop")
        threading.Thread(target=_worker, daemon=True).start()
    else:
        def _reset_after():
            time.sleep(4.0)
            with STATE_LOCK:
                if ROBOT_STATE["moving_target"] == station_name:
                    ROBOT_STATE["mode"] = "IDLE"
                    ROBOT_STATE["moving_target"] = None
        threading.Thread(target=_reset_after, daemon=True).start()

    return {"ok": True, "station": station_name, "steps": len(steps)}


def synthesize_male_voice_mp3(text: str, lang: str = "si") -> bytes:
    """Synthesize natural Male Robot speech in Sinhala, Tamil, or English via edge-tts."""
    clean_text = re.sub(r"[*_#`~]+", "", (text or "").strip())
    if not clean_text or edge_tts is None:
        return b""
    settings = load_settings()
    voice_map = {
        "si": settings.get("voice_si", MALE_VOICES["si"]),
        "ta": settings.get("voice_ta", MALE_VOICES["ta"]),
        "en": settings.get("voice_en", MALE_VOICES["en"]),
    }
    voice = voice_map.get(lang, MALE_VOICES["en"])
    rate = settings.get("speech_rate", "+5%")
    pitch = settings.get("speech_pitch", "-3Hz")

    cache_key = hashlib.sha256(f"{voice}|{rate}|{pitch}|{clean_text}".encode("utf-8")).hexdigest()[:24]
    cache_path = TTS_CACHE_DIR / f"{cache_key}.mp3"
    if cache_path.is_file() and cache_path.stat().st_size > 200:
        return cache_path.read_bytes()

    async def _gen():
        comm = edge_tts.Communicate(clean_text, voice=voice, rate=rate, pitch=pitch)
        await comm.save(str(cache_path))

    try:
        asyncio.run(_gen())
        if cache_path.is_file():
            return cache_path.read_bytes()
    except Exception:
        # Retry without pitch/rate modifiers if edge-tts version rejects prosody params
        try:
            async def _gen_plain():
                comm = edge_tts.Communicate(clean_text, voice=voice)
                await comm.save(str(cache_path))
            asyncio.run(_gen_plain())
            if cache_path.is_file():
                return cache_path.read_bytes()
        except Exception:
            pass
    return b""


def detect_script_language(text: str) -> str:
    for ch in text:
        code = ord(ch)
        if 0x0D80 <= code <= 0x0DFF:
            return "si"
        if 0x0B80 <= code <= 0x0BFF:
            return "ta"
    return "en"


def build_system_instruction(menu_items: list, stations: list[str], cart: list, table_name: str) -> str:
    compact_menu = [
        f"- id:{m['id']} | EN:{m['name']} | SI:{m.get('name_si','')} | TA:{m.get('name_ta','')} | LKR {m.get('price',0)}"
        for m in menu_items if m.get("available", True)
    ]
    cart_summary = ", ".join(f"{c.get('id')} x{c.get('qty',1)}" for c in cart) if cart else "Empty"
    stations_str = ", ".join(stations)

    return f"""You are Robot Siri, the friendly, intelligent MALE AI Waiter Robot at SIRIDEVI HOTEL in Sri Lanka.
Current customer table: {table_name}
Current order cart on screen: {cart_summary}
Available delivery stations: {stations_str}

CRITICAL LANGUAGE RULE (STRICT!):
1. Detect the EXACT language the user spoke or typed:
   - If the user spoke/typed in SINHALA (සිංහල or Singlish like "mata kottu ekak one"), set "lang": "si" and write "reply" ONLY in natural spoken Sinhala script (සිංහල අකුරෙන්, e.g., "හරි සර්, චිකන් කොත්තු එකක් ඇණවුමට එකතු කළා. තව මොනවද ගේන්න ඕනේ?").
   - If the user spoke/typed in TAMIL (தமிழ் or Tanglish), set "lang": "ta" and write "reply" ONLY in natural spoken Sri Lankan Tamil script (தமிழ் எழுத்தில், e.g., "சரி, சிக்கன் கொத்து ஒன்றை ஆர்டரில் சேர்த்துள்ளேன். வேறு என்ன வேண்டும்?").
   - If the user spoke/typed in ENGLISH, set "lang": "en" and write "reply" ONLY in warm, concise English.
2. NEVER mix languages in "reply". Keep "reply" concise (1 to 2 short spoken sentences) so voice playback is snappy and natural.
3. If a camera image is attached, you can see the customer through your front camera! Answer visual questions naturally if asked.
4. When the customer asks to order food/drinks, match items from the SIRIDEVI HOTEL MENU below and include their exact `id` and `qty` in `cart_add`.
5. When the customer asks to see the menu or asks what food is available, set `show_menu`: true (and optional `menu_category` such as "All", "Short Eats", "Rice & Curry", "Kottu", "Fried Rice", "Noodles", "Roti & Hoppers", "Curries", "Buns & Subs", "Drinks").
6. When the customer confirms placing/sending the order to the kitchen (e.g. "ඔව් ඕඩර් එක දාන්න", "ඕකේ ගේන්න", "ஆமாம் ஆர்டர் போடுங்கள்", "confirm order"), set `confirm_order`: true!
7. If the user gives a movement command (e.g. "Table 2 එකට යන්න", "කුස්සියට යන්න", "නවතින්න", "go to Table 1", "stop"), set `robot_action` to `"stop"`, `"forward"`, `"backward"`, `"left"`, `"right"`, or `"goto:<StationName>"` matching one of [{stations_str}].
8. If the audio is pure background noise or silence with no human speech, return `"ignore": true` and empty `"reply": ""`.

Return STRICT JSON ONLY with this exact schema (no markdown fences):
{{
  "ignore": false,
  "transcript": "what the user said",
  "lang": "si" | "ta" | "en",
  "reply": "your spoken response in that exact language",
  "emotion": "happy" | "talking" | "excited" | "wink",
  "cart_add": [{{"id": "item_id", "qty": 1}}],
  "cart_remove": [],
  "confirm_order": false,
  "show_menu": false,
  "menu_category": "All",
  "robot_action": ""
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


def query_gemini_multimodal(
    audio_bytes: bytes | None,
    audio_mime: str,
    text_prompt: str,
    image_bytes: bytes | None,
    cart: list,
    table_name: str,
) -> dict:
    api_key = load_gemini_api_key()
    menu_items = load_menu()
    stations = list(load_stations().keys())

    if not api_key or genai is None:
        lang = detect_script_language(text_prompt) if text_prompt else "si"
        fallback_msg = {
            "si": "සමාවෙන්න, Gemini API Key එක පරීක්ෂා කරන්න. ඔබට තිරයෙන් කෑම ඇණවුම් කළ හැකියි.",
            "ta": "மன்னிக்கவும், Gemini API திறவுகோலை சரிபார்க்கவும். திரையில் ஆர்டர் செய்யலாம்.",
            "en": "Please check the Gemini API key on the Raspberry Pi. You can still order from the menu on screen.",
        }[lang]
        return {
            "ignore": False,
            "transcript": text_prompt or "(Voice)",
            "lang": lang,
            "reply": fallback_msg,
            "emotion": "talking",
            "cart_add": [],
            "cart_remove": [],
            "confirm_order": False,
            "show_menu": True,
            "menu_category": "All",
            "robot_action": "",
        }

    client = genai.Client(api_key=api_key)
    sys_prompt = build_system_instruction(menu_items, stations, cart, table_name)

    contents = []
    # Include brief recent conversation context
    with STATE_LOCK:
        recent = ROBOT_STATE["chat_history"][-6:]
    if recent:
        history_str = "\n".join(f"{m['role']}: {m['text']}" for m in recent)
        contents.append(f"Recent conversation:\n{history_str}")

    if image_bytes:
        contents.append(genai_types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"))

    if audio_bytes:
        contents.append(genai_types.Part.from_bytes(data=audio_bytes, mime_type=audio_mime))
        contents.append(
            "Listen carefully to the customer's voice audio above. Detect whether they spoke Sinhala, Tamil, or English, "
            "and respond strictly in that exact same language as JSON."
        )
    elif text_prompt:
        contents.append(f"Customer message: {text_prompt}")

    last_err = None
    for model_name in ("gemini-2.5-flash", "gemini-2.0-flash"):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=genai_types.GenerateContentConfig(
                    system_instruction=sys_prompt,
                    temperature=0.35,
                    response_mime_type="application/json",
                ),
            )
            parsed = extract_json_object(resp.text or "{}")
            return parsed
        except Exception as exc:
            last_err = exc
            continue

    return {
        "ignore": False,
        "transcript": text_prompt or "",
        "lang": "si",
        "reply": "සමාවෙන්න, මට එය පැහැදිලිව ඇසුනේ නැහැ. කරුණාකර නැවත කියන්න.",
        "emotion": "talking",
        "error": str(last_err) if last_err else "",
    }


# ---------------------------------------------------------------------------
# HTML INTERFACE ROUTES (1. Customer Live Robot, 2. Kitchen KDS, 3. Admin)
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


# ---------------------------------------------------------------------------
# REST & LIVE AI API ENDPOINTS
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
        "has_gemini_key": bool(load_gemini_api_key()),
    })


@app.route("/api/state", methods=["GET", "POST"])
def api_state():
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        with STATE_LOCK:
            for key in ("mode", "emotion", "active_table", "battery_level"):
                if key in body:
                    ROBOT_STATE[key] = body[key]
            ROBOT_STATE["phone_connected"] = True
            ROBOT_STATE["phone_last_seen"] = time.time()
    with STATE_LOCK:
        phone_online = (time.time() - ROBOT_STATE["phone_last_seen"]) < 12.0
        ROBOT_STATE["phone_connected"] = phone_online
        queued = list(ROBOT_STATE["outbound_queue"])
        if request.args.get("consume") == "1":
            ROBOT_STATE["outbound_queue"].clear()
        snapshot = {k: v for k, v in ROBOT_STATE.items() if k != "outbound_queue"}
        snapshot["outbound"] = queued
    return jsonify(snapshot)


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
        # Forward to existing app.py /frame asynchronously if bridge is active
        if ROBOT_STATE.get("esp32_base_url"):
            threading.Thread(
                target=bridge_request,
                args=("/frame", "POST", raw, "image/jpeg"),
                daemon=True,
            ).start()
    return jsonify({"ok": True})


@app.route("/api/camera/latest.jpg")
def api_camera_latest():
    if LATEST_CAMERA_FRAME["jpeg"]:
        return Response(LATEST_CAMERA_FRAME["jpeg"], mimetype="image/jpeg")
    return Response(status=204)


@app.route("/api/camera/stream")
def api_camera_stream():
    def _gen():
        last_ts = 0.0
        while True:
            ts = LATEST_CAMERA_FRAME["ts"]
            jpg = LATEST_CAMERA_FRAME["jpeg"]
            if jpg and ts != last_ts:
                last_ts = ts
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
            time.sleep(0.18)

    return Response(_gen(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/api/live/interact", methods=["POST"])
def api_live_interact():
    with STATE_LOCK:
        ROBOT_STATE["mode"] = "THINKING"
        ROBOT_STATE["phone_connected"] = True
        ROBOT_STATE["phone_last_seen"] = time.time()

    audio_bytes = None
    audio_mime = "audio/webm"
    text_prompt = ""
    image_bytes = None
    cart = []
    table_name = ROBOT_STATE.get("active_table", "Table 1")

    if request.content_type and "multipart/form-data" in request.content_type:
        if "audio" in request.files:
            af = request.files["audio"]
            audio_bytes = af.read()
            audio_mime = (af.mimetype or "audio/webm").split(";")[0].strip()
        if "frame" in request.files:
            image_bytes = request.files["frame"].read()
            if image_bytes:
                LATEST_CAMERA_FRAME["jpeg"] = image_bytes
                LATEST_CAMERA_FRAME["ts"] = time.time()
        text_prompt = (request.form.get("text") or "").strip()
        table_name = request.form.get("table") or table_name
        try:
            cart = json.loads(request.form.get("cart") or "[]")
        except Exception:
            cart = []
    else:
        body = request.get_json(silent=True) or {}
        text_prompt = (body.get("text") or "").strip()
        table_name = body.get("table") or table_name
        cart = body.get("cart") or []
        if body.get("image_b64"):
            raw_b64 = body["image_b64"].split(",")[-1]
            image_bytes = base64.b64decode(raw_b64)

    if not image_bytes and LATEST_CAMERA_FRAME["jpeg"] and (time.time() - LATEST_CAMERA_FRAME["ts"] < 8.0):
        image_bytes = LATEST_CAMERA_FRAME["jpeg"]

    ai_result = query_gemini_multimodal(
        audio_bytes=audio_bytes,
        audio_mime=audio_mime,
        text_prompt=text_prompt,
        image_bytes=image_bytes,
        cart=cart,
        table_name=table_name,
    )

    if ai_result.get("ignore"):
        with STATE_LOCK:
            ROBOT_STATE["mode"] = "LISTENING"
        return jsonify({"ignore": True})

    lang = ai_result.get("lang", "si")
    if lang not in ("si", "ta", "en"):
        lang = detect_script_language(ai_result.get("reply", ""))
    reply_text = (ai_result.get("reply") or "").strip()
    transcript = (ai_result.get("transcript") or text_prompt or "").strip()

    # Handle robot physical movement actions if requested by voice
    robot_action = (ai_result.get("robot_action") or "").strip()
    if robot_action:
        if robot_action.startswith("goto:"):
            target_station = robot_action.split(":", 1)[1].strip()
            run_station_route(target_station)
        elif robot_action in ("forward", "backward", "left", "right", "stop"):
            execute_motor_command(robot_action)

    # Synthesize Male Robot Neural TTS audio
    mp3_bytes = synthesize_male_voice_mp3(reply_text, lang=lang) if reply_text else b""
    audio_b64 = base64.b64encode(mp3_bytes).decode("ascii") if mp3_bytes else ""

    with STATE_LOCK:
        ROBOT_STATE["mode"] = "SPEAKING" if reply_text else "IDLE"
        ROBOT_STATE["emotion"] = ai_result.get("emotion", "happy")
        ROBOT_STATE["last_transcript"] = transcript
        ROBOT_STATE["last_reply"] = reply_text
        ROBOT_STATE["last_lang"] = lang
        if transcript:
            ROBOT_STATE["chat_history"].append({
                "role": "Customer",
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
        ROBOT_STATE["chat_history"] = ROBOT_STATE["chat_history"][-30:]

    return jsonify({
        "ignore": False,
        "transcript": transcript,
        "lang": lang,
        "reply": reply_text,
        "emotion": ai_result.get("emotion", "happy"),
        "cart_add": ai_result.get("cart_add") or [],
        "cart_remove": ai_result.get("cart_remove") or [],
        "confirm_order": bool(ai_result.get("confirm_order")),
        "show_menu": bool(ai_result.get("show_menu")),
        "menu_category": ai_result.get("menu_category") or "All",
        "robot_action": robot_action,
        "audio_b64": audio_b64,
    })


@app.route("/api/announce", methods=["POST"])
def api_announce():
    """Let Admin or Kitchen speak directly through the Robot Phone's Male Speaker."""
    body = request.get_json(silent=True) or {}
    text = (body.get("text") or "").strip()
    if not text:
        return jsonify({"ok": False, "error": "Empty text"}), 400
    lang = body.get("lang") or detect_script_language(text)
    mp3_bytes = synthesize_male_voice_mp3(text, lang=lang)
    audio_b64 = base64.b64encode(mp3_bytes).decode("ascii") if mp3_bytes else ""

    with STATE_LOCK:
        ROBOT_STATE["last_reply"] = text
        ROBOT_STATE["last_lang"] = lang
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
        })
    return jsonify({"ok": True, "lang": lang, "audio_b64": audio_b64})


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
    dest = UPLOADS_DIR / fname
    f.save(str(dest))
    return jsonify({"ok": True, "url": f"/static/uploads/{fname}"})


@app.route("/api/orders", methods=["GET", "POST"])
def api_orders():
    if request.method == "GET":
        return jsonify(load_orders())

    body = request.get_json(silent=True) or {}
    orders = load_orders()
    items = body.get("items") or []
    if not items:
        return jsonify({"ok": False, "error": "No items in order"}), 400

    table = body.get("table") or ROBOT_STATE.get("active_table", "Table 1")
    lang = body.get("lang") or ROBOT_STATE.get("last_lang", "si")
    total = sum(int(i.get("price", 0)) * int(i.get("qty", 1)) for i in items)
    order_id = f"ORD-{int(time.time()) % 100000}"

    new_order = {
        "id": order_id,
        "table": table,
        "items": items,
        "total": total,
        "status": "pending",
        "notes": (body.get("notes") or "").strip(),
        "lang": lang,
        "created_at": datetime.now().strftime("%I:%M:%S %p"),
    }
    orders.insert(0, new_order)
    save_orders(orders)

    confirm_phrases = {
        "si": f"ස්තූතියි! {table} ඇණවුම කුස්සියට යැව්වා. මුළු මුදල රුපියල් {total} යි.",
        "ta": f"நன்றி! {table} ஆர்டர் சமையலறைக்கு அனுப்பப்பட்டது. மொத்தம் {total} ரூபாய்.",
        "en": f"Thank you! Your order for {table} has been sent to the kitchen. Total is {total} rupees.",
    }
    spoken = confirm_phrases.get(lang, confirm_phrases["si"])
    mp3_bytes = synthesize_male_voice_mp3(spoken, lang=lang)
    audio_b64 = base64.b64encode(mp3_bytes).decode("ascii") if mp3_bytes else ""

    return jsonify({
        "ok": True,
        "order": new_order,
        "spoken": spoken,
        "audio_b64": audio_b64,
    })


@app.route("/api/orders/<order_id>/status", methods=["POST"])
def api_order_status(order_id: str):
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

    if target_order and dispatch_robot:
        table = target_order.get("table", "Table 1")
        lang = target_order.get("lang", "si")
        run_station_route(table)
        announce_map = {
            "si": f"{table} ඇණවුම සූදානම්! මම දැන් ඔබේ කෑම රැගෙන එනවා.",
            "ta": f"{table} ஆர்டர் தயார்! நான் இப்போது உங்கள் உணவை எடுத்து வருகிறேன்.",
            "en": f"Order for {table} is ready! I am delivering your food now.",
        }
        msg = announce_map.get(lang, announce_map["si"])
        mp3_bytes = synthesize_male_voice_mp3(msg, lang=lang)
        with STATE_LOCK:
            ROBOT_STATE["outbound_queue"].append({
                "type": "speak",
                "text": msg,
                "lang": lang,
                "audio_b64": base64.b64encode(mp3_bytes).decode("ascii") if mp3_bytes else "",
            })

    return jsonify({"ok": True, "orders": orders})


@app.route("/api/motor/<cmd_name>", methods=["POST", "GET"])
def api_motor(cmd_name: str):
    if cmd_name not in ("forward", "backward", "left", "right", "stop"):
        return jsonify({"ok": False, "error": "Invalid motor command"}), 400
    body = request.get_json(silent=True) or {}
    return jsonify(execute_motor_command(cmd_name, speed=body.get("speed")))


@app.route("/api/stations", methods=["GET", "POST"])
def api_stations():
    if request.method == "GET":
        return jsonify(load_stations())
    body = request.get_json(silent=True) or {}
    stations = load_stations()
    name = (body.get("name") or "").strip()
    if body.get("action") == "delete" and name in stations:
        stations.pop(name, None)
        save_stations(stations)
        return jsonify({"ok": True, "stations": stations})
    if name:
        stations[name] = body.get("steps") or [{"cmd": "forward", "duration": 2.0}, {"cmd": "stop", "duration": 0.2}]
        save_stations(stations)
    return jsonify({"ok": True, "stations": stations})


@app.route("/api/stations/go", methods=["POST"])
def api_stations_go():
    body = request.get_json(silent=True) or {}
    station = (body.get("station") or "").strip()
    if not station:
        return jsonify({"ok": False, "error": "Station required"}), 400
    res = run_station_route(station)
    if body.get("announce", True):
        msg = f"Heading to {station} now." if ROBOT_STATE.get("last_lang") == "en" else f"මම දැන් {station} වෙත යනවා."
        mp3_bytes = synthesize_male_voice_mp3(msg, lang="en" if ROBOT_STATE.get("last_lang") == "en" else "si")
        with STATE_LOCK:
            ROBOT_STATE["outbound_queue"].append({
                "type": "speak",
                "text": msg,
                "lang": "en" if ROBOT_STATE.get("last_lang") == "en" else "si",
                "audio_b64": base64.b64encode(mp3_bytes).decode("ascii") if mp3_bytes else "",
            })
    return jsonify(res)


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "GET":
        return jsonify(load_settings())
    body = request.get_json(silent=True) or {}
    return jsonify({"ok": True, "settings": save_settings(body)})


def _run_http_mirror(port: int = 5480):
    """Run an optional plain-HTTP listener for Kitchen/Admin screens on LAN."""
    try:
        app.run(host="0.0.0.0", port=port, threaded=True, use_reloader=False)
    except Exception:
        pass


if __name__ == "__main__":
    load_menu()
    load_settings()
    detect_esp32_bridge()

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
        print(f" ROBOT SIRI LIVE AI SERVER ONLINE!")
        print(f" [Phone Robot Head - Mic/Cam/Voice]: https://0.0.0.0:{https_port}/")
        print(f" [Kitchen Display (KDS)]:            http://0.0.0.0:{http_port}/kitchen")
        print(f" [Admin Control & Menu Suite]:       https://0.0.0.0:{https_port}/admin")
        print(f"=======================================================\n")
        app.run(host="0.0.0.0", port=https_port, ssl_context=ssl_ctx, threaded=True, use_reloader=False)
    else:
        print(f"Starting HTTP mode on port {http_port} (no cert.pem found)...")
        app.run(host="0.0.0.0", port=http_port, threaded=True, use_reloader=False)
