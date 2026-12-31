#!/usr/bin/env python3
"""
siri_voice_engine.py — 100% Guaranteed MALE ROBOT VOICE Engine for Robot Siri Live
Siridevi Hotel Autonomous AI Waiter Robot

3-Tier Male Voice Synthesis Architecture (NEVER falls back to a female voice!):
  1) Tier 1 (Primary Fast Neural Male): Microsoft Edge Neural Male Voices (`edge-tts >= 7.0.0`)
       - Sinhala (si): si-LK-SameeraNeural (Deep Male Pitch -10Hz)
       - Tamil   (ta): ta-LK-KumarNeural   (Deep Male Pitch -10Hz)
       - English (en): en-US-ChristopherNeural / en-US-GuyNeural (Deep Male Pitch -10Hz)
  2) Tier 2 (Cloud Male Backup): Google Gemini 2.5 Native Audio Male TTS (`Charon` / `Orus` deep male voice)
  3) Tier 3 (Offline Local Hardware Male Robot): `espeak-ng` Baritone Male Robot (`+m3 -p 26 -s 150`)
"""

import asyncio
import base64
import hashlib
import io
import re
import shutil
import subprocess
import wave
from pathlib import Path

try:
    import edge_tts
except ImportError:
    edge_tts = None

try:
    from google.genai import types as genai_types
except ImportError:
    genai_types = None

STRICT_MALE_VOICES = {
    "si": "si-LK-SameeraNeural",
    "ta": "ta-LK-KumarNeural",
    "en": "en-US-ChristopherNeural",
}

ALLOWED_MALE_NEURAL_IDS = {
    "si": {"si-LK-SameeraNeural"},
    "ta": {"ta-LK-KumarNeural", "ta-IN-ValluvarNeural"},
    "en": {"en-US-ChristopherNeural", "en-US-GuyNeural", "en-US-EricNeural", "en-GB-RyanNeural"},
}

BANNED_FEMALE_TOKENS = (
    "thilini",
    "saranya",
    "pallavi",
    "kalyani",
    "jenny",
    "aria",
    "sonia",
    "libby",
    "neerja",
    "kore",
    "aoede",
    "leda",
    "zephyr",
    "female",
    "+f",
)


def enforce_male_voice_id(lang: str, configured_voice: str | None) -> str:
    """Guarantee that only an approved MALE voice ID is ever selected (blocks any female voice setting)."""
    lg = lang if lang in STRICT_MALE_VOICES else "si"
    cand = (configured_voice or "").strip()
    if not cand:
        return STRICT_MALE_VOICES[lg]
    low = cand.lower()
    if any(tok in low for tok in BANNED_FEMALE_TOKENS):
        return STRICT_MALE_VOICES[lg]
    if cand in ALLOWED_MALE_NEURAL_IDS.get(lg, set()):
        return cand
    return STRICT_MALE_VOICES[lg]


def normalize_male_pitch(pitch_str: str | None) -> str:
    """Ensure pitch stays in a pure, crystal-clear masculine register (<= 0Hz, default +0Hz pure studio Sameera/Kumar/Christopher)."""
    raw = (pitch_str or "+0Hz").strip()
    m = re.match(r"^([+-]?\d+)\s*Hz$", raw, re.IGNORECASE)
    if not m:
        return "+0Hz"
    hz = int(m.group(1))
    # Clamp between -12Hz and 0Hz: never feminine (+Hz) and default +0Hz avoids WSOLA pitch-shift artifacts
    hz = max(-12, min(0, hz))
    return f"{hz:+d}Hz" if hz != 0 else "+0Hz"


def normalize_speech_rate(rate_str: str | None) -> str:
    """Default to -14% calm, slower, crystal-clear pronunciation so every Sinhala syllable is distinct."""
    raw = (rate_str or "-14%").strip()
    if re.match(r"^[+-]\d+%$", raw):
        return raw
    return "-14%"


def _pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 24000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _detect_audio_mime(audio_bytes: bytes) -> str:
    if not audio_bytes:
        return "audio/mpeg"
    if audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        return "audio/wav"
    if audio_bytes[:4] == b"OggS":
        return "audio/ogg"
    return "audio/mpeg"


def _tier1_edge_male_tts(clean_text: str, voice: str, rate: str, pitch: str, out_mp3: Path) -> bytes:
    """Tier 1: Microsoft Edge Neural Male Voice (`SameeraNeural` / `KumarNeural` / `ChristopherNeural`)."""
    if edge_tts is None:
        return b""

    async def _gen_pitched():
        comm = edge_tts.Communicate(clean_text, voice=voice, rate=rate, pitch=pitch)
        await comm.save(str(out_mp3))

    async def _gen_default():
        comm = edge_tts.Communicate(clean_text, voice=voice)
        await comm.save(str(out_mp3))

    for coro_fn in (_gen_pitched, _gen_default):
        try:
            asyncio.run(coro_fn())
            if out_mp3.is_file() and out_mp3.stat().st_size > 200:
                return out_mp3.read_bytes()
        except Exception:
            try:
                out_mp3.unlink(missing_ok=True)
            except Exception:
                pass
    return b""


def _tier2_gemini_male_tts(clean_text: str, lang: str, genai_client, out_wav: Path) -> bytes:
    """Tier 2: Google Gemini 2.5 Native Male TTS (`Charon` deep baritone male voice) via existing GEMINI_API_KEY."""
    if genai_client is None or genai_types is None:
        return b""
    if not hasattr(genai_types, "SpeechConfig") or not hasattr(genai_types, "VoiceConfig"):
        return b""
    try:
        lang_hint = {"si": "Sinhala", "ta": "Tamil", "en": "English"}.get(lang, "Sinhala")
        resp = genai_client.models.generate_content(
            model="gemini-2.5-flash-preview-tts",
            contents=f"Speak in a clear, warm, confident MALE robot voice ({lang_hint}): {clean_text}",
            config=genai_types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=genai_types.SpeechConfig(
                    voice_config=genai_types.VoiceConfig(
                        prebuilt_voice_config=genai_types.PrebuiltVoiceConfig(voice_name="Charon")
                    )
                ),
            ),
        )
        candidates = getattr(resp, "candidates", None) or []
        for cand in candidates:
            parts = getattr(getattr(cand, "content", None), "parts", None) or []
            for part in parts:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    raw_audio = inline.data
                    if isinstance(raw_audio, str):
                        raw_audio = base64.b64decode(raw_audio)
                    mime = (getattr(inline, "mime_type", "") or "").lower()
                    if raw_audio[:4] == b"RIFF" or "wav" in mime:
                        wav_bytes = raw_audio
                    else:
                        wav_bytes = _pcm16_to_wav_bytes(raw_audio, sample_rate=24000)
                    if len(wav_bytes) > 200:
                        out_wav.write_bytes(wav_bytes)
                        return wav_bytes
    except Exception:
        pass
    return b""


def _tier3_espeak_male_robot_tts(clean_text: str, lang: str, out_wav: Path) -> bytes:
    """Tier 3: Local Offline Hardware Male Robot Synth (`espeak-ng +m3` deep male baritone)."""
    espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak_bin:
        return b""
    voice_code = {"si": "si+m3", "ta": "ta+m3", "en": "en-us+m3"}.get(lang, "en+m3")
    for v_try in (voice_code, "en+m3"):
        try:
            proc = subprocess.run(
                [espeak_bin, "-v", v_try, "-p", "26", "-s", "150", "-a", "190", "--stdout", clean_text],
                capture_output=True,
                timeout=4.0,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout and len(proc.stdout) > 200:
                out_wav.write_bytes(proc.stdout)
                return proc.stdout
        except Exception:
            continue
    return b""


def synthesize_guaranteed_male_voice(
    text: str,
    lang: str,
    settings: dict,
    cache_dir: Path,
    genai_client=None,
) -> tuple[bytes, str, str]:
    """
    Synthesize guaranteed MALE Robot Voice audio.
    Returns: (audio_bytes, mime_type, engine_used)
    """
    clean_text = re.sub(r"[*_#`~]+", "", (text or "").strip())
    if not clean_text:
        return b"", "audio/mpeg", "empty"

    lg = lang if lang in ("si", "ta", "en") else "si"
    voice = enforce_male_voice_id(lg, settings.get(f"voice_{lg}"))
    rate = normalize_speech_rate(settings.get("speech_rate"))
    pitch = normalize_male_pitch(settings.get("speech_pitch"))

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_key = hashlib.sha256(f"MALE_V2|{lg}|{voice}|{rate}|{pitch}|{clean_text}".encode("utf-8")).hexdigest()[:24]
    mp3_path = cache_dir / f"{cache_key}.mp3"
    wav_path = cache_dir / f"{cache_key}.wav"
    offline_wav_path = cache_dir / f"{cache_key}_offline.wav"

    if mp3_path.is_file() and mp3_path.stat().st_size > 200:
        data = mp3_path.read_bytes()
        return data, _detect_audio_mime(data), f"cache:{voice}"
    if wav_path.is_file() and wav_path.stat().st_size > 200:
        data = wav_path.read_bytes()
        return data, _detect_audio_mime(data), "cache:gemini_male_wav"

    # Tier 1: Fast Neural Male Voice (Sameera / Kumar / Christopher)
    audio = _tier1_edge_male_tts(clean_text, voice=voice, rate=rate, pitch=pitch, out_mp3=mp3_path)
    if audio:
        return audio, "audio/mpeg", f"edge_tts:{voice}"

    # Tier 2: Google Gemini 2.5 Native Male Voice (Charon)
    audio = _tier2_gemini_male_tts(clean_text, lang=lg, genai_client=genai_client, out_wav=wav_path)
    if audio:
        return audio, _detect_audio_mime(audio), "gemini_tts:Charon(Male)"

    # Tier 3: Offline Raspberry Pi espeak-ng Deep Male Robot (+m3)
    if offline_wav_path.is_file() and offline_wav_path.stat().st_size > 200:
        data = offline_wav_path.read_bytes()
        return data, "audio/wav", "cache:espeak_male_robot(+m3)"
    audio = _tier3_espeak_male_robot_tts(clean_text, lang=lg, out_wav=offline_wav_path)
    if audio:
        return audio, "audio/wav", "espeak_ng:male_robot(+m3)"

    return b"", "audio/mpeg", "unavailable"


def get_voice_engine_diagnostics(settings: dict, has_gemini_key: bool) -> dict:
    espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    return {
        "strict_male_enforced": True,
        "edge_tts_installed": edge_tts is not None,
        "edge_tts_version": getattr(edge_tts, "__version__", None) if edge_tts else None,
        "gemini_male_tts_ready": bool(has_gemini_key and genai_types is not None),
        "espeak_male_robot_ready": bool(espeak_bin),
        "voices": {
            "si": enforce_male_voice_id("si", settings.get("voice_si")),
            "ta": enforce_male_voice_id("ta", settings.get("voice_ta")),
            "en": enforce_male_voice_id("en", settings.get("voice_en")),
        },
        "speech_pitch": normalize_male_pitch(settings.get("speech_pitch")),
        "speech_rate": normalize_speech_rate(settings.get("speech_rate")),
        "robot_voice_fx": settings.get("robot_voice_fx", True) is not False,
    }
