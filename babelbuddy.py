"""
BabelBuddy - a free, offline voice translator for PC games and voice chat.

  They talk (almost any language)
        -> you read subtitles in YOUR language (pop-out window, Live tab or overlay),
           or hear them read out loud
  You talk (in your language)
        -> they hear you in English or 17 other major languages,
           in a fast voice, a built-in AI voice, or a clone of YOUR voice

Everything runs on your own PC. No accounts, no credits, no internet needed
after the first run (the first run downloads the AI models once).

Pieces used:
  - faster-whisper   speech recognition + "anything -> English" translation
  - Argos Translate  offline text translation (through English when needed)
  - Piper            fast text-to-speech
  - Coqui XTTS-v2    optional AI voices / your own voice (fastest with an NVIDIA GPU)
  - soundcard        listens to your speakers and mic, plays into VB-Cable
  - pycaw            mutes your voice-effects app while you're translating
"""

import io
import json
import logging
import os
import queue
import sys
import threading
import time
import urllib.request
import warnings
import wave

import numpy as np

sys.coinit_flags = 0  # COM multithreaded mode for pycaw/comtypes, matching soundcard

# Play nice with games: cap how many CPU cores the AI libraries grab at once.
# (Unlimited, they spike every core for a moment each sentence, which shows up as FPS drops.)
AI_THREADS = 4
for _var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_var, str(AI_THREADS))
os.environ.setdefault("ARGOS_INTER_THREADS", "1")   # offline translation
os.environ.setdefault("ARGOS_INTRA_THREADS", "2")

# Hide harmless model-download warnings (symlinks on Windows, no Hugging Face login).
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
warnings.filterwarnings("ignore", module="huggingface_hub")
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)

try:
    import tkinter as tk
    from tkinter import ttk, messagebox
except ImportError:  # lets the audio logic be imported/tested without a GUI
    tk = ttk = messagebox = None

APP_NAME = "BabelBuddy"
APP_VERSION = "1.0.5"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_PATH = os.path.join(APP_DIR, "babelbuddy.ico")

# Your personal files (settings, voice sample, log, downloaded voices) live in
# %APPDATA%\BabelBuddy, separate from the program, so updates and uninstalls
# never touch them and they never end up in a shared folder by accident.
if sys.platform == "win32" and os.environ.get("APPDATA"):
    DATA_DIR = os.path.join(os.environ["APPDATA"], "BabelBuddy")
else:
    DATA_DIR = os.path.join(os.path.expanduser("~"), ".babelbuddy")
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except Exception:
    DATA_DIR = APP_DIR
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
MY_VOICE_WAV = os.path.join(DATA_DIR, "my_voice.wav")
LOG_PATH = os.path.join(DATA_DIR, "babelbuddy.log")

# Every downloaded AI model goes in ONE folder (%LOCALAPPDATA%\BabelBuddy\models), instead of
# being scattered over hidden caches - so "Free up space" and uninstalling leave nothing behind.
if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
    MODELS_DIR = os.path.join(os.environ["LOCALAPPDATA"], "BabelBuddy", "models")
else:
    MODELS_DIR = os.path.join(DATA_DIR, "models")
VOICES_DIR = os.path.join(MODELS_DIR, "voices")
os.environ["HF_HOME"] = os.path.join(MODELS_DIR, "huggingface")       # speech recognition + AI voices
os.environ["TTS_HOME"] = os.path.join(MODELS_DIR, "tts")              # AI voices (older add-on versions)
os.environ["XDG_DATA_HOME"] = os.path.join(MODELS_DIR, "data")        # translation packs
os.environ["XDG_CACHE_HOME"] = os.path.join(MODELS_DIR, "cache")


def _migrate_old_files():
    """Bring files from earlier versions into today's folders (once; moving is instant on the same drive)."""
    import glob
    import shutil

    def move(old, new):
        try:
            if os.path.exists(old) and not os.path.exists(new):
                os.makedirs(os.path.dirname(new), exist_ok=True)
                shutil.move(old, new)
        except Exception:
            pass
    if DATA_DIR != APP_DIR:                       # personal files used to sit next to the program
        for name in ("settings.json", "my_voice.wav"):
            old, new = os.path.join(APP_DIR, name), os.path.join(DATA_DIR, name)
            try:
                if os.path.exists(old) and not os.path.exists(new):
                    shutil.copy2(old, new)
            except Exception:
                pass
    for old_voices in (os.path.join(APP_DIR, "voices"), os.path.join(DATA_DIR, "voices")):
        move(old_voices, VOICES_DIR)
    home = os.path.expanduser("~")
    old_hub = os.path.join(home, ".cache", "huggingface", "hub")   # models other versions downloaded
    for pattern in ("models--Systran--faster-whisper-*", "models--*XTTS*", "models--*xtts*"):
        for old in glob.glob(os.path.join(old_hub, pattern)):
            move(old, os.path.join(MODELS_DIR, "huggingface", "hub", os.path.basename(old)))
    move(os.path.join(home, ".local", "share", "argos-translate"), os.path.join(MODELS_DIR, "data", "argos-translate"))
    if os.environ.get("LOCALAPPDATA"):
        old_tts = os.path.join(os.environ["LOCALAPPDATA"], "tts")
        for old in glob.glob(os.path.join(old_tts, "tts_models--multilingual--multi-dataset--xtts*")):
            move(old, os.path.join(MODELS_DIR, "tts", "tts", os.path.basename(old)))


try:
    os.makedirs(MODELS_DIR, exist_ok=True)
except Exception:
    pass
_migrate_old_files()


def folder_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def program_dir():
    """The folder holding BabelBuddy's private Python (installer: {app}\\python, source: .venv)."""
    for cand in (os.path.join(os.path.dirname(APP_DIR), "python"), os.path.join(APP_DIR, ".venv")):
        if os.path.isdir(cand):
            return cand
    return None


def uninstaller_path():
    path = os.path.join(os.path.dirname(APP_DIR), "unins000.exe")
    return path if os.path.exists(path) else None

# Started from the desktop shortcut (pythonw = no black window)? Then there is no
# console to print to, so send all output to babelbuddy.log instead. Download
# progress bars also need somewhere to write, or they crash.
if sys.stdout is None or sys.stderr is None:
    try:
        _log_file = open(LOG_PATH, "w", encoding="utf-8", buffering=1, errors="replace")
        sys.stdout = sys.stdout or _log_file
        sys.stderr = sys.stderr or _log_file
    except Exception:
        _log_file = open(os.devnull, "w")
        sys.stdout = sys.stdout or _log_file
        sys.stderr = sys.stderr or _log_file

SR = 16000               # Whisper wants 16 kHz mono
CHUNK = SR // 10         # 100 ms blocks
DEFAULT_DEVICE = "(Windows default)"

SUB_MODES = ["Separate window (2nd monitor) - safest", "Over the game (overlay)", "Only in this log",
             "Live tab in the main window"]

# The major languages BabelBuddy can speak back in (Whisper subtitles ~99 languages either way).
LANGS = [
    ("es", "Spanish"), ("pt", "Portuguese"), ("fr", "French"), ("de", "German"), ("it", "Italian"),
    ("ru", "Russian"), ("uk", "Ukrainian"), ("pl", "Polish"), ("tr", "Turkish"), ("nl", "Dutch"),
    ("ar", "Arabic"), ("hi", "Hindi"), ("zh", "Mandarin (Simplified Chinese)"), ("ja", "Japanese"),
    ("ko", "Korean"), ("id", "Indonesian"), ("vi", "Vietnamese"),
]
AUTO_TARGET = "Auto (match who I last heard)"
ALL_LANGS = [("en", "English")] + LANGS          # what you can pick under "I speak"
TARGETS = {AUTO_TARGET: "auto", **{name: code for code, name in ALL_LANGS}}
FLAGS = {code: code.upper() for code, _ in ALL_LANGS}
LANG_NAMES = {code: name for code, name in ALL_LANGS}
DEFAULT_HUE = 15            # the original terracotta
LANG_NAMES["zh"] = "Mandarin"
SHORT_NAMES = {**LANG_NAMES, "zh": "Chinese"}
SPEAKABLE = set(FLAGS)                  # languages we can talk back in
XTTS_CODES = {"zh": "zh-cn"}           # XTTS spells Chinese differently
XTTS_LANGS = {"es", "pt", "fr", "de", "it", "ru", "pl", "tr", "nl", "ar", "hi", "zh", "ja", "ko", "en"}
NO_FAST_VOICE = set()                   # every language above has a Piper voice

# Look-alike languages Whisper mixes up, folded into the big language they're usually mistaken for
LOOKALIKES = {"gl": ("es", "pt"), "ca": ("es",), "yue": ("zh",), "be": ("ru",), "ur": ("hi",),
              "ms": ("id",), "jw": ("id",), "af": ("nl",)}

PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
PIPER_VOICES = {
    "es": "es/es_MX/claude/high/es_MX-claude-high",
    "fr": "fr/fr_FR/siwis/medium/fr_FR-siwis-medium",
    "de": "de/de_DE/thorsten/medium/de_DE-thorsten-medium",
    "it": "it/it_IT/paola/medium/it_IT-paola-medium",
    "uk": "uk/uk_UA/ukrainian_tts/medium/uk_UA-ukrainian_tts-medium",
    "pl": "pl/pl_PL/gosia/medium/pl_PL-gosia-medium",
    "tr": "tr/tr_TR/dfki/medium/tr_TR-dfki-medium",
    "nl": "nl/nl_NL/mls/medium/nl_NL-mls-medium",
    "ar": "ar/ar_JO/kareem/medium/ar_JO-kareem-medium",
    "hi": "hi/hi_IN/pratham/medium/hi_IN-pratham-medium",
    "ja": "ja/ja_JP/hi_fi_captain/medium/ja_JP-hi_fi_captain-medium",
    "ko": "ko/ko_KR/kss/medium/ko_KR-kss-medium",
    "id": "id/id_ID/news_tts/medium/id_ID-news_tts-medium",
    "vi": "vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium",
    "pt": "pt/pt_BR/faber/medium/pt_BR-faber-medium",
    "en": "en/en_US/lessac/medium/en_US-lessac-medium",
    "ru": "ru/ru_RU/irina/medium/ru_RU-irina-medium",
    "zh": "zh/zh_CN/huayan/medium/zh_CN-huayan-medium",
}

# Things Whisper likes to "hear" in pure noise / music. Dropped on sight.
HALLUCINATIONS = (
    "thanks for watching", "thank you for watching", "subscribe", "amara.org",
    "subtítulos", "subtitulos", "legendas", "please like", "see you next time",
    "thank you.", "you", "bye.", "music", "♪",
)

VOICE_SCRIPT = (
    "Hey! I'm recording my voice so the translator can sound like me. "
    "We're going to rob the bank tonight, so stay close and watch for the police. "
    "If anyone sees a cop car, yell right away. Meet me at the hideout, then we split the money. "
    "Okay, let's go, follow me, and don't crash the getaway car this time!"
)

DEFAULTS = {
    "game_output": DEFAULT_DEVICE,
    "subtitle_mode": "Separate window (2nd monitor) - safest",
    "subs_geometry": "",
    "subs_font": 20,
    "read_aloud": False,
    "read_aloud_device": DEFAULT_DEVICE,
    "mic": DEFAULT_DEVICE,
    "send_to": "",
    "target": "Auto (match who I last heard)",
    "voice_mode": "Fast voice (Piper)",
    "xtts_tos_agreed": False,
    "ai_voice": "Ana Florence",
    "accent_hue": DEFAULT_HUE,
    "my_lang": "en",
    "show_own": False,
    "expect_langs": [],
    "monitor_me": False,
    "toggle_hotkey": "ctrl+alt+t",
    "voice_volume": 60,
    "mute_app": "",
    "ptt_key": "",
    "whisper_size": "small",
    "whisper_device": "auto",
    "incoming_on": True,
    "outgoing_on": True,
}


# --------------------------------------------------------------------------- helpers

def com_init():
    """Each audio thread on Windows needs COM initialised."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
        except Exception:
            pass


def quiet_soundcard():
    try:
        import soundcard
        warnings.filterwarnings("ignore", category=soundcard.SoundcardRuntimeWarning)
    except Exception:
        warnings.filterwarnings("ignore", message=".*discontinuity.*")


def is_hallucination(text):
    t = text.strip().lower()
    if len(t) < 2:
        return True
    if t in HALLUCINATIONS:
        return True
    return any(h in t for h in HALLUCINATIONS if len(h) > 8)


MY_VOICE_LABEL = "My voice (needs the 'My voice' add-on)"
FAST_VOICE = "Fast voice (Piper)"
AI_VOICE = "AI voice"
# Built-in studio voices of the XTTS-v2 model: each one speaks every supported language.
AI_VOICES = [
    ("Ana", "Ana Florence", "female"), ("Claribel", "Claribel Dervla", "female"),
    ("Daisy", "Daisy Studious", "female"), ("Gracie", "Gracie Wise", "female"),
    ("Sofia", "Sofia Hellen", "female"), ("Andrew", "Andrew Chipper", "male"),
    ("Craig", "Craig Gutsy", "male"), ("Damien", "Damien Black", "male"),
    ("Royston", "Royston Min", "male"), ("Viktor", "Viktor Eka", "male"),
]
AI_VOICE_LABELS = {f"{first} · {gender}": full for first, full, gender in AI_VOICES}


def uses_xtts(voice_mode):
    return voice_mode == AI_VOICE or str(voice_mode).startswith("My voice")


def load_settings():
    cfg = dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    def clamp_int(key, lo, hi):
        try:
            cfg[key] = max(lo, min(hi, int(cfg[key])))
        except Exception:
            cfg[key] = DEFAULTS[key]
    clamp_int("voice_volume", 5, 100)
    clamp_int("subs_font", 10, 60)
    clamp_int("accent_hue", 0, 359)
    for key, value in DEFAULTS.items():          # wrong types fall back to the default
        if isinstance(value, bool) and not isinstance(cfg.get(key), bool):
            cfg[key] = value
        elif isinstance(value, str) and not isinstance(cfg.get(key), str):
            cfg[key] = value
    if cfg.get("whisper_size") not in ("tiny", "base", "small", "medium"):
        cfg["whisper_size"] = DEFAULTS["whisper_size"]
    if cfg.get("whisper_device") not in ("auto", "cpu", "cuda"):
        cfg["whisper_device"] = DEFAULTS["whisper_device"]
    if cfg.get("my_lang") not in LANG_NAMES:
        cfg["my_lang"] = "en"
    if cfg.get("subtitle_mode") not in SUB_MODES:
        cfg["subtitle_mode"] = SUB_MODES[0]
    if cfg.get("target") not in TARGETS:
        cfg["target"] = AUTO_TARGET
    if cfg.get("ai_voice") not in AI_VOICE_LABELS.values():
        cfg["ai_voice"] = AI_VOICES[0][1]
    if not isinstance(cfg.get("expect_langs"), list):
        cfg["expect_langs"] = []
    cfg["expect_langs"] = [c for c in cfg["expect_langs"] if c in LANG_NAMES]
    if cfg.get("voice_mode") not in (FAST_VOICE, AI_VOICE) and not str(cfg.get("voice_mode")).startswith("My voice"):
        cfg["voice_mode"] = FAST_VOICE
    if str(cfg.get("voice_mode", "")).startswith("My voice"):
        cfg["voice_mode"] = MY_VOICE_LABEL     # older versions used a different label
    return cfg


def myvoice_installed():
    import importlib.util
    try:
        return importlib.util.find_spec("TTS") is not None
    except Exception:
        return False


def save_settings(cfg):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


def list_devices():
    import soundcard as sc
    speakers = [s.name for s in sc.all_speakers()]
    mics = [m.name for m in sc.all_microphones()]
    return speakers, mics


def find_speaker(name):
    import soundcard as sc
    if not name or name == DEFAULT_DEVICE:
        return sc.default_speaker()
    speakers = sc.all_speakers()
    for s in speakers:
        if s.name == name:
            return s
    for s in speakers:
        if name.lower() in s.name.lower():
            return s
    raise RuntimeError(f"Can't find output device: {name}")


def find_mic(name):
    import soundcard as sc
    if not name or name == DEFAULT_DEVICE:
        return sc.default_microphone()
    mics = sc.all_microphones()
    for m in mics:
        if m.name == name:
            return m
    for m in mics:
        if name.lower() in m.name.lower():
            return m
    raise RuntimeError(f"Can't find microphone: {name}")


def to_mono(block):
    block = np.asarray(block, dtype=np.float32)
    if block.ndim > 1:
        block = block.mean(axis=1)
    return block


def _all_audio_sessions():
    """Every app's audio session on EVERY playback device (not just the default one).

    Voice-effects apps usually play into VB-Cable rather than your headset, so we
    have to look at all devices to find them.
    """
    import comtypes
    from pycaw.pycaw import IAudioSessionManager2, IAudioSessionControl2, ISimpleAudioVolume, IMMDeviceEnumerator
    from pycaw.constants import CLSID_MMDeviceEnumerator
    import psutil
    enum = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, comtypes.CLSCTX_INPROC_SERVER)
    devices = enum.EnumAudioEndpoints(0, 1)          # eRender, DEVICE_STATE_ACTIVE
    for i in range(devices.GetCount()):
        try:
            dev = devices.Item(i)
            mgr = dev.Activate(IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None)
            mgr = mgr.QueryInterface(IAudioSessionManager2)
            sessions = mgr.GetSessionEnumerator()
        except Exception:
            continue
        for j in range(sessions.GetCount()):
            try:
                ctl = sessions.GetSession(j).QueryInterface(IAudioSessionControl2)
                pid = ctl.GetProcessId()
                if not pid:
                    continue
                name = psutil.Process(pid).name()
                yield name, ctl.QueryInterface(ISimpleAudioVolume)
            except Exception:
                continue


def set_app_muted(app_name, muted):
    """Mute/unmute another app's sound (like the Windows Volume Mixer does).

    Returns how many audio sessions were changed. Used to silence a
    voice-effects app while your translated voice is playing into VB-Cable.
    """
    if not app_name.strip() or sys.platform != "win32":
        return 0
    want = app_name.lower().replace(" ", "").replace(".exe", "")
    changed = 0
    try:
        found = list(_all_audio_sessions())
    except Exception:
        # fallback: default playback device only
        from pycaw.pycaw import AudioUtilities
        found = [(s.Process.name(), s.SimpleAudioVolume)
                 for s in AudioUtilities.GetAllSessions() if s.Process is not None]
    for name, vol in found:
        if want in name.lower().replace(" ", "").replace(".exe", ""):
            vol.SetMute(1 if muted else 0, None)
            changed += 1
    return changed


_VK_NAMES = {"space": 0x20, "tab": 0x09, "enter": 0x0D, "esc": 0x1B, "insert": 0x2D,
             "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
             "pause": 0x13, "scrolllock": 0x91, "capslock": 0x14, "`": 0xC0,
             "numpad0": 0x60, "numpad1": 0x61, "numpad2": 0x62, "numpad3": 0x63,
             "numpad4": 0x64, "numpad5": 0x65, "numpad6": 0x66, "numpad7": 0x67,
             "numpad8": 0x68, "numpad9": 0x69, "numpadplus": 0x6B, "numpadminus": 0x6D, "numpadstar": 0x6A,
             "numpadslash": 0x6F, "-": 0xBD, "=": 0xBB, ",": 0xBC, ".": 0xBE, "/": 0xBF, ";": 0xBA,
             "'": 0xDE, "[": 0xDB, "]": 0xDD, "\\": 0xDC}

# Tk key names -> our hotkey names (used by the "press your keys" recorder)
_TK_KEYS = {"space": "space", "Tab": "tab", "Insert": "insert", "Delete": "delete", "Home": "home",
            "End": "end", "Prior": "pageup", "Next": "pagedown", "Pause": "pause",
            "Scroll_Lock": "scrolllock", "grave": "`", "minus": "-", "equal": "=", "comma": ",",
            "period": ".", "slash": "/", "semicolon": ";", "apostrophe": "'", "bracketleft": "[",
            "bracketright": "]", "backslash": "\\", "KP_Add": "numpadplus", "KP_Subtract": "numpadminus",
            "KP_Multiply": "numpadstar", "KP_Divide": "numpadslash"}
_TK_MODIFIERS = {"Control_L": "ctrl", "Control_R": "ctrl", "Alt_L": "alt", "Alt_R": "alt",
                 "Shift_L": "shift", "Shift_R": "shift", "Win_L": "win", "Win_R": "win",
                 "Super_L": "win", "Super_R": "win", "Meta_L": "alt", "Meta_R": "alt"}
_MOD_ORDER = ["ctrl", "alt", "shift", "win"]
# keys that are fine on their own (they don't type anything in chat)
_SOLO_OK = {"insert", "pause", "scrolllock", "home", "end", "pageup", "pagedown", "delete"}


def tk_key_name(keysym):
    """A Tk keysym ('t', 'F9', 'KP_5', 'Prior'...) -> our hotkey key name, or None if unusable."""
    if keysym in _TK_KEYS:
        return _TK_KEYS[keysym]
    if keysym.startswith("KP_") and keysym[3:].isdigit():
        return "numpad" + keysym[3:]
    if len(keysym) == 1 and keysym.isalnum():
        return keysym.lower()
    if keysym[:1] in "Ff" and keysym[1:].isdigit() and 1 <= int(keysym[1:]) <= 24:
        return keysym.lower()
    return None


_VK_TO_NAME = {vk: name for name, vk in _VK_NAMES.items()}
_VK_MODIFIERS = {0x10: "shift", 0xA0: "shift", 0xA1: "shift", 0x11: "ctrl", 0xA2: "ctrl", 0xA3: "ctrl",
                 0x12: "alt", 0xA4: "alt", 0xA5: "alt", 0x5B: "win", 0x5C: "win"}


def vk_key_name(vk):
    """A Windows virtual-key code -> our hotkey key name (None if unusable)."""
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        return chr(vk).lower()
    if 0x70 <= vk <= 0x87:
        return f"f{vk - 0x6F}"
    return _VK_TO_NAME.get(vk)


def make_hotkey(mods, key):
    """Build a spec like 'ctrl+alt+t'. Returns (spec, problem) - problem is None when it's OK."""
    mods = [m for m in _MOD_ORDER if m in set(mods)]
    is_f_key = key[:1] == "f" and key[1:].isdigit()
    if not mods and not (is_f_key or key in _SOLO_OK or key.startswith("numpad")):
        return None, "Add Ctrl or Alt, so the key still types normally in chat."
    if mods == ["shift"] and not is_f_key:
        return None, "Shift alone just types a capital letter. Add Ctrl or Alt."
    spec = "+".join(mods + [key])
    parse_hotkey(spec)          # raises ValueError if Windows can't use it
    return spec, None


def pretty_hotkey(spec):
    """'ctrl+alt+t' -> 'Ctrl + Alt + T'."""
    if not spec:
        return "Not set"
    nice = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win", "pageup": "Page Up",
            "pagedown": "Page Down", "scrolllock": "Scroll Lock", "space": "Space"}
    parts = []
    for p in spec.lower().split("+"):
        if p in nice:
            parts.append(nice[p])
        elif p.startswith("numpad"):
            rest = p[6:]
            parts.append("Numpad " + {"plus": "+", "minus": "−", "star": "*", "slash": "/"}.get(rest, rest))
        else:
            parts.append(p.upper() if len(p) <= 3 else p.title())
    return " + ".join(parts)


def parse_hotkey(spec):
    """'ctrl+alt+t' -> (modifiers, virtual-key code). Raises ValueError if it can't."""
    mods, vk = 0, None
    for part in spec.lower().replace(" ", "").split("+"):
        if part in ("ctrl", "control"):
            mods |= 0x2
        elif part == "alt":
            mods |= 0x1
        elif part == "shift":
            mods |= 0x4
        elif part == "win":
            mods |= 0x8
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif part.startswith("f") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            vk = 0x70 + int(part[1:]) - 1
        elif part in _VK_NAMES:
            vk = _VK_NAMES[part]
        else:
            raise ValueError(f"Don't understand '{part}' in hotkey '{spec}'")
    if vk is None:
        raise ValueError(f"Hotkey '{spec}' needs a key, e.g. ctrl+alt+t or f9")
    return mods | 0x4000, vk  # 0x4000 = MOD_NOREPEAT


class GlobalHotkey:
    """One system-wide hotkey via Windows RegisterHotKey.

    This is the official 'register a shortcut' API (the kind media players use).
    It is told only when that exact combo is pressed - it never sees other keys.
    """

    def __init__(self, spec, callback, log, on_status=None):
        self.spec, self.callback, self.log = spec, callback, log
        self.on_status = on_status or (lambda ok, msg: None)
        self.thread_id = None
        self.closed = threading.Event()
        if sys.platform == "win32" and spec.strip():
            threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        try:
            mods, vk = parse_hotkey(self.spec)
        except ValueError as e:
            self.on_status(False, str(e))
            return
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)   # make sure this thread has a message queue
        self.thread_id = kernel32.GetCurrentThreadId()
        if self.closed.is_set():
            return                                              # closed before we even started
        if not user32.RegisterHotKey(None, 1, mods, vk):
            self.on_status(False, f"{pretty_hotkey(self.spec)} is already used by another app. Pick another key.")
            return
        try:
            if self.closed.is_set():
                return
            self.on_status(True, None)
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312 and not self.closed.is_set():  # WM_HOTKEY
                    self.callback()
        finally:
            user32.UnregisterHotKey(None, 1)

    def close(self):
        self.closed.set()
        if self.thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)  # WM_QUIT


# --------------------------------------------------------------------------- speech chopping

class Segmenter:
    """Cuts a stream of audio into 'someone said a sentence' pieces.

    Uses a loudness gate that adapts to background noise (game music, guns,
    engines), so it only fires when something louder than the background starts.
    Whisper's own voice detector then throws out pieces that aren't speech.
    """

    def __init__(self, sr=SR, min_speech=0.35, end_silence=0.7, max_len=12.0,
                 floor=0.004, ratio=2.5, preroll=0.3):
        self.sr = sr
        self.min_speech = min_speech
        self.end_silence = end_silence
        self.max_len = max_len
        self.floor = floor
        self.ratio = ratio
        self.preroll_blocks = max(1, int(preroll * 10))
        self.noise = floor
        self.warmup = 8          # first ~0.8 s: just learn how loud the background is
        self.reset()

    def reset(self):
        self.buf = []
        self.pre = []
        self.speaking = False
        self.silence_run = 0.0
        self.speech_len = 0.0
        self.total = 0.0

    def push(self, block):
        out = []
        block = np.asarray(block, dtype=np.float32)
        if block.size == 0:
            return out
        dur = len(block) / self.sr
        rms = float(np.sqrt(np.mean(block * block)) + 1e-12)
        if self.warmup > 0:
            self.noise = max(self.floor, rms) if self.warmup == 8 else 0.7 * self.noise + 0.3 * rms
            self.warmup -= 1
            return out
        loud = rms > max(self.floor, self.noise * self.ratio)

        if not self.speaking:
            self.noise = 0.97 * self.noise + 0.03 * rms
            self.pre.append(block)
            self.pre = self.pre[-self.preroll_blocks:]
            if loud:
                self.speaking = True
                self.buf = list(self.pre)
                self.pre = []
                self.total = sum(len(b) for b in self.buf) / self.sr
                self.speech_len = dur
                self.silence_run = 0.0
        else:
            # keep adapting slowly so constant loud noise can't lock us "on"
            self.noise = 0.995 * self.noise + 0.005 * rms
            self.buf.append(block)
            self.total += dur
            if loud:
                self.speech_len += dur
                self.silence_run = 0.0
            else:
                self.silence_run += dur
            if self.silence_run >= self.end_silence or self.total >= self.max_len:
                if self.speech_len >= self.min_speech:
                    out.append(np.concatenate(self.buf))
                noise = self.noise
                self.reset()
                self.noise = noise
        return out


# --------------------------------------------------------------------------- language detection

class LanguagePicker:
    """Decides which language a clip is in, using more than Whisper's first guess.

    - Look-alike languages are folded into the big language they're usually mistaken for.
    - If you picked the languages you expect, only those (plus English) can win.
    - Short clips ("si", "vamos") are unreliable, so they lean on who has been
      talking recently. Long clips mostly trust Whisper.
    """
    WINDOW = 240.0          # seconds of history that count
    HALF_LIFE = 75.0        # older lines count less

    def __init__(self, expected=(), own="en"):
        self.expected = set(expected)
        self.own = own      # the language you speak
        self.history = []   # (time, lang, weight)

    def recent(self, now=None):
        now = time.time() if now is None else now
        self.history = [h for h in self.history if now - h[0] < self.WINDOW]
        scores = {}
        for t, lang, w in self.history:
            scores[lang] = scores.get(lang, 0.0) + w * 0.5 ** ((now - t) / self.HALF_LIFE)
        top = max(scores.values(), default=0.0)
        return {k: v / top for k, v in scores.items()} if top > 0 else {}

    def pick(self, probs, duration, now=None):
        """probs: [(lang, p), ...] from Whisper. Returns (lang, confidence, share_of_your_language)."""
        p = {}
        for lang, v in probs:
            p[lang] = p.get(lang, 0.0) + float(v)
        for alias, homes in LOOKALIKES.items():
            if alias in p:
                v = p.pop(alias)
                home = max(homes, key=lambda h: p.get(h, 0.0))
                p[home] = p.get(home, 0.0) + v
        if self.expected:
            keep = self.expected | {self.own, "en"}          # your language and English always count
            p = {k: v for k, v in p.items() if k in keep}
        boost = 1.5 if duration < 2.0 else 0.5
        for lang, r in self.recent(now).items():
            if lang in p:
                p[lang] *= 1.0 + boost * r
        total = sum(p.values())
        if total <= 0:
            return None, 0.0, 0.0
        lang = max(p, key=p.get)
        return lang, p[lang] / total, p.get(self.own, 0.0) / total

    def remember(self, lang, confidence, duration, now=None):
        if lang and lang != self.own:
            now = time.time() if now is None else now
            self.history.append((now, lang, confidence * min(duration, 6.0)))

    def favourite(self, among, default):
        """The language you've mostly been hearing lately (for 'Auto' replies)."""
        scores = {k: v for k, v in self.recent().items() if k in among and k != self.own}
        return max(scores, key=scores.get) if scores else default


# --------------------------------------------------------------------------- AI models

class Ears:
    """faster-whisper: hears speech, and can translate any language straight to English."""

    def __init__(self, size, device, log):
        self.size = size
        self.log = log
        self.model = None
        self.device = None
        self.fallback_lock = threading.Lock()
        if device in ("auto", "cuda"):
            try:
                import torch  # noqa: F401  (if installed, its CUDA DLLs help Whisper find the GPU)
            except Exception:
                pass
        tries = {"auto": [("cuda", "float16"), ("cpu", "int8")],
                 "cuda": [("cuda", "float16")],
                 "cpu": [("cpu", "int8")]}[device]
        last = None
        for dev, ctype in tries:
            try:
                self._load(dev, ctype)
                break
            except Exception as e:
                last = e
                if dev == "cuda":
                    log("No usable NVIDIA GPU for speech recognition, using CPU.")
        if self.model is None:
            raise last

    def _load(self, dev, ctype):
        from faster_whisper import WhisperModel
        self.log(f"Loading Whisper '{self.size}' on {dev.upper()} (first time downloads it)...")
        cpu_threads = max(2, min(AI_THREADS, (os.cpu_count() or 4) // 2))
        self.model = WhisperModel(self.size, device=dev, compute_type=ctype,
                                  num_workers=1, cpu_threads=cpu_threads)
        self.device = dev

    def hear(self, audio, task, language=None):
        try:
            return self._hear(audio, task, language)
        except Exception as e:
            msg = str(e).lower()
            if any(k in msg for k in ("cublas", "cudnn", "cuda", "dll")):
                with self.fallback_lock:
                    if self.device == "cuda":          # the other thread may have switched already
                        self.log("GPU speech recognition failed, switching to CPU.")
                        self._load("cpu", "int8")
                if self.device == "cpu":
                    return self._hear(audio, task, language)
            raise

    def _hear(self, audio, task, language):
        segments, info = self.model.transcribe(
            audio, task=task, language=language,
            beam_size=1,                       # greedy decoding: much lighter, nearly as accurate
            vad_filter=True, condition_on_previous_text=False,
            without_timestamps=True,
        )
        parts = []
        for s in segments:
            if s.no_speech_prob > 0.6 and s.avg_logprob < -0.8:
                continue
            if s.avg_logprob < -1.2:
                continue
            parts.append(s.text.strip())
        text = " ".join(p for p in parts if p).strip()
        if is_hallucination(text):
            text = ""
        probs = getattr(info, "all_language_probs", None) or [(info.language, info.language_probability)]
        return text, info.language, info.language_probability, probs


def allow_older_model_files():
    """Newer PyTorch refuses, by default, to open model files saved in its older format.
    Some official models BabelBuddy uses (the translator's sentence splitter, the AI voice)
    are in that format. They come from those projects' official downloads, so when PyTorch
    refuses one for that reason, open it the classic way instead."""
    try:
        import torch
    except Exception:
        return
    if getattr(torch.load, "_babelbuddy", False):
        return
    original_load = torch.load

    def load(*args, **kwargs):
        try:
            return original_load(*args, **kwargs)
        except Exception as e:
            if "weights_only" not in str(e):
                raise
            kwargs["weights_only"] = False
            return original_load(*args, **kwargs)
    load._babelbuddy = True
    torch.load = load
    try:
        import torch.serialization
        torch.serialization.load = load
    except Exception:
        pass


class Translator:
    """Argos Translate: offline English -> Spanish / Portuguese."""

    def __init__(self, log):
        allow_older_model_files()
        import argostranslate.package
        import argostranslate.translate
        self.pkg = argostranslate.package
        self.tr = argostranslate.translate
        self.log = log
        self.ready = set()
        self.lock = threading.Lock()

    def ensure(self, src, dst):
        if (src, dst) in self.ready:
            return
        with self.lock:
            if any(p.from_code == src and p.to_code == dst for p in self.pkg.get_installed_packages()):
                self.ready.add((src, dst))
                return
            self.log(f"Downloading {src}->{dst} translation pack (one time only)...")
            self.pkg.update_package_index()
            match = [p for p in self.pkg.get_available_packages()
                     if p.from_code == src and p.to_code == dst]
            if not match:
                raise RuntimeError(f"No offline translation pack for {src}->{dst}")
            self.pkg.install_from_path(match[0].download())
            self.ready.add((src, dst))

    def translate(self, text, src, dst):
        self.ensure(src, dst)
        return self.tr.translate(text, src, dst)


def ensure_piper_voice(lang, log):
    rel = PIPER_VOICES[lang]
    name = rel.split("/")[-1]
    os.makedirs(VOICES_DIR, exist_ok=True)
    onnx = os.path.join(VOICES_DIR, name + ".onnx")
    for suffix in (".onnx", ".onnx.json"):
        path = os.path.join(VOICES_DIR, name + suffix)
        if not os.path.exists(path):
            log(f"Downloading voice {name}{suffix} (one time only)...")
            tmp = path + ".part"
            try:
                with urllib.request.urlopen(PIPER_BASE + rel + suffix, timeout=30) as resp, open(tmp, "wb") as out:
                    while True:
                        chunk = resp.read(1 << 16)
                        if not chunk:
                            break
                        out.write(chunk)
                os.replace(tmp, path)
            except Exception as e:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise RuntimeError(f"Couldn't download the {LANG_NAMES.get(lang, lang)} voice "
                                   f"(check your internet): {e}")
    return onnx


class PiperMouth:
    """Fast generic voices. Works fine on any CPU."""

    def __init__(self, log):
        self.log = log
        self.voices = {}
        self.lock = threading.Lock()

    def _voice(self, lang):
        if lang in NO_FAST_VOICE:
            raise RuntimeError(f"{LANG_NAMES.get(lang, lang)} has no fast voice. Try AI voices or My voice.")
        if lang not in self.voices:
            from piper import PiperVoice
            path = ensure_piper_voice(lang, self.log)
            voice = PiperVoice.load(path)
            try:                                   # same voice, but limited to 2 CPU threads
                import onnxruntime
                opts = onnxruntime.SessionOptions()
                opts.intra_op_num_threads = 2
                opts.inter_op_num_threads = 1
                voice.session = onnxruntime.InferenceSession(path, sess_options=opts,
                                                             providers=["CPUExecutionProvider"])
            except Exception:
                pass
            self.voices[lang] = voice
        return self.voices[lang]

    def warm(self, lang):
        with self.lock:
            self._voice(lang)

    def speak(self, text, lang):
        with self.lock:
            voice = self._voice(lang)
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                if hasattr(voice, "synthesize_wav"):   # piper-tts 1.3+
                    voice.synthesize_wav(text, wf)
                else:                                  # older piper-tts
                    voice.synthesize(text, wf)
        buf.seek(0)
        with wave.open(buf, "rb") as wf:
            sr = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        return audio, sr


_XTTS_LOCK = threading.Lock()


def get_xtts(models, log):
    """Load the XTTS model once and share it (the engine and the Preview button both use it)."""
    with _XTTS_LOCK:
        if "xtts" not in models:
            models["xtts"] = XttsMouth(log)
        return models["xtts"]


class XttsVoice:
    """One XTTS voice: a built-in AI voice (speaker name) or your clone (speaker=None)."""

    def __init__(self, xtts, speaker=None):
        self.xtts, self.speaker = xtts, speaker

    def warm(self, lang):
        pass

    def speak(self, text, lang):
        return self.xtts.speak(text, lang, speaker=self.speaker)


class XttsMouth:
    """Coqui XTTS-v2: built-in AI voices, or a clone of your own voice."""

    def __init__(self, log):
        import torch
        # The speech recognizer ships its own copy of NVIDIA's cuDNN library, a different
        # version from the AI voice's. Two versions in one program crash it the moment the
        # voice speaks, so the AI voice skips cuDNN (it still runs on the GPU, nearly as fast).
        try:
            torch.backends.cudnn.enabled = False
        except Exception:
            pass
        allow_older_model_files()
        os.environ["COQUI_TOS_AGREED"] = "1"   # the person accepted the license in BabelBuddy's dialog
        from TTS.api import TTS
        self.lock = threading.Lock()
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        if dev == "cpu":
            log("No NVIDIA GPU found: AI voices / My voice will work, but slowly (several seconds per line).")
        log(f"Loading the AI voice model on {dev.upper()} (first time downloads ~2 GB)...")
        self.tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to(dev)
        try:
            self.speakers = set(self.tts.speakers or [])
        except Exception:
            self.speakers = set()

    def warm(self, lang):
        pass

    def speak(self, text, lang, speaker=None):
        code = XTTS_CODES.get(lang, lang)
        with self.lock:
            if speaker:
                if self.speakers and speaker not in self.speakers:
                    speaker = sorted(self.speakers)[0]     # that voice isn't in this model version
                wav = self.tts.tts(text=text, speaker=speaker, language=code)
            else:
                if not os.path.exists(MY_VOICE_WAV):
                    raise RuntimeError("Record your voice sample first (button in step 2).")
                wav = self.tts.tts(text=text, speaker_wav=MY_VOICE_WAV, language=code)
        return np.asarray(wav, dtype=np.float32), 24000


# --------------------------------------------------------------------------- audio out

class Player:
    """Plays clips one after another on a single output device."""

    def __init__(self, device_name, log, on_play=None, gain=None):
        self.device_name = device_name
        self.log = log
        self.on_play = on_play
        self.gain = gain or (lambda: 1.0)
        self.q = queue.Queue()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def play(self, audio, sr):
        self.q.put((audio, sr))

    def close(self):
        self.q.put(None)

    def _run(self):
        com_init()
        quiet_soundcard()
        try:
            spk = find_speaker(self.device_name)
        except Exception as e:
            self.log(f"Audio output problem: {e}")
            return
        while True:
            item = self.q.get()
            if item is None:
                return
            audio, sr = item
            if audio is None or not getattr(audio, "size", 0):
                continue
            try:
                peak = float(np.max(np.abs(audio)))
                if peak > 0:
                    audio = audio * (0.9 / peak) * max(0.0, min(1.0, self.gain()))
                if self.on_play is not None:
                    self.on_play(len(audio) / float(sr))
                spk.play(audio.astype(np.float32), samplerate=int(sr))
            except Exception as e:
                self.log(f"Couldn't play audio on {self.device_name or 'default'}: {e}")


# --------------------------------------------------------------------------- the engine

class Engine:
    """Runs both directions in background threads and reports to the UI via callbacks."""

    def __init__(self, cfg, models, ui):
        self.cfg = cfg
        self.models = models          # shared cache so Stop/Start doesn't reload everything
        self.ui = ui                  # ui(kind, payload)
        self.stop_evt = threading.Event()
        self.threads = []
        self.players = []
        self.ignore_game_until = 0.0   # don't subtitle our own translated voice
        self._recent_logs = {}
        self.own = cfg.get("my_lang") or "en"
        self.picker = LanguagePicker(cfg.get("expect_langs") or (), own=self.own)
        self.last_foreign = "es" if self.own != "es" else "en"
        self.warned = set()            # languages we've already warned about once
        self.volume = float(cfg.get("voice_volume", 60)) / 100.0
        self.mic_muted = False
        self.ptt_down = False
        self.ptt_listener = None

    def log(self, msg):
        now = time.time()                      # the same message at most once every 30 s
        if now - self._recent_logs.get(msg, 0.0) < 30:
            return
        self._recent_logs[msg] = now
        self.ui("log", msg)

    # ----- startup
    def start(self):
        t = threading.Thread(target=self._boot, daemon=True)
        t.start()

    def _boot(self):
        try:
            quiet_soundcard()
            self._load_models()
            if self.stop_evt.is_set():
                return                         # you pressed Stop while it was loading
            if self.cfg["incoming_on"]:
                self._start_incoming()
            if self.cfg["outgoing_on"] and not self.stop_evt.is_set():
                self._start_outgoing()
            if self.stop_evt.is_set():
                self.stop()                    # close anything started after Stop was pressed
                return
            self.ui("status", ("running", self))
            self.log("Ready! Go play.")
        except Exception as e:
            if self.stop_evt.is_set():
                return
            import traceback
            traceback.print_exc()          # full details in the black console window
            where = "babelbuddy.log" if sys.stdout is not None and getattr(sys.stdout, "name", "") == LOG_PATH else "the black console window"
            self.log(f"ERROR: {e}  (full details in {where})")
            self.stop()

    def _load_models(self):
        c = self.cfg
        key = ("ears", c["whisper_size"], c["whisper_device"])
        if key not in self.models:
            self.models.clear_ears()
            self.models[key] = Ears(c["whisper_size"], c["whisper_device"], self.log)
        self.ears = self.models[key]

        own = self.own
        if c["outgoing_on"] or (c["incoming_on"] and own != "en"):
            if "translator" not in self.models:
                self.models["translator"] = Translator(self.log)
            self.translator = self.models["translator"]
        if c["incoming_on"] and own != "en":
            self.translator.ensure("en", own)            # subtitles in your language
        if c["outgoing_on"]:
            if TARGETS[c["target"]] == "auto":
                targets = [t for t in (["es", "pt"] if own == "en" else ["en", "es"]) if t != own]
            else:
                targets = [TARGETS[c["target"]]]
            # (other languages' packs download the first time they're needed)
            if own != "en":
                self.translator.ensure(own, "en")
            for t in targets:
                if t not in ("en", own):
                    self.translator.ensure("en", t)

            if uses_xtts(c["voice_mode"]):
                xtts = get_xtts(self.models, self.log)
                if c["voice_mode"] == AI_VOICE:
                    self.mouth = XttsVoice(xtts, speaker=c.get("ai_voice") or AI_VOICES[0][1])
                else:
                    self.mouth = XttsVoice(xtts, speaker=None)
                    if not os.path.exists(MY_VOICE_WAV):
                        self.log("Heads up: record your voice sample, or 'My voice' can't talk yet.")
            else:
                self.models.drop_voice_model()
                self.mouth = self._piper()
                for t in targets:
                    if t not in NO_FAST_VOICE:
                        self.mouth.warm(t)

        else:
            self.models.drop_voice_model()         # not talking: no need to hold the voice model

        if c["incoming_on"] and c["read_aloud"]:
            self._piper().warm(own)

    def translate_any(self, text, src, dst):
        """Translate between any two languages, going through English when there's no direct pack."""
        if src == dst or not text:
            return text
        if src == "en" or dst == "en":
            return self.translator.translate(text, src, dst)
        return self.translator.translate(self.translator.translate(text, src, "en"), "en", dst)

    def _piper(self):
        if "piper" not in self.models:
            self.models["piper"] = PiperMouth(self.log)
        return self.models["piper"]

    def _thread(self, fn, *args):
        t = threading.Thread(target=fn, args=args, daemon=True)
        t.start()
        self.threads.append(t)

    # ----- them -> me
    def _start_incoming(self):
        jobs = queue.Queue()
        self.read_player = None
        if self.cfg["read_aloud"]:
            self.read_player = Player(self.cfg["read_aloud_device"], self.log, gain=lambda: self.volume)
            self.players.append(self.read_player)
        self._thread(self._capture_game, jobs)
        self._thread(self._process_incoming, jobs)
        self.log("Listening to game audio...")

    def _capture_game(self, jobs):
        com_init()
        quiet_soundcard()
        import soundcard as sc
        try:
            spk = find_speaker(self.cfg["game_output"])
            loop = sc.get_microphone(spk.id, include_loopback=True)
        except Exception as e:
            self.log(f"Can't listen to game audio: {e}")
            return
        seg = Segmenter()
        try:
            with loop.recorder(samplerate=SR, blocksize=CHUNK) as rec:
                while not self.stop_evt.is_set():
                    for piece in seg.push(to_mono(rec.record(numframes=CHUNK))):
                        jobs.put((time.time(), piece))
        except Exception as e:
            self.log(f"Game audio capture stopped: {e}")

    def _process_incoming(self, jobs):
        while not self.stop_evt.is_set():
            try:
                heard_at, audio = jobs.get(timeout=0.3)
            except queue.Empty:
                continue
            while jobs.qsize() > 2:          # falling behind? skip old lines, stay live
                heard_at, audio = jobs.get()
            if heard_at <= self.ignore_game_until:
                continue                      # that was our own translated voice echoing back
            duration = len(audio) / SR
            try:
                text, whisper_lang, _, probs = self.ears.hear(audio, task="translate")
                lang, conf, own_share = self.picker.pick(probs, duration)
                if lang is None:
                    continue
                is_own = lang == self.own
                if is_own and not self.cfg.get("show_own"):
                    continue                  # your own language: nothing to translate
                if not is_own and own_share >= 0.3 and conf < 0.6:
                    continue                  # probably your language with an accent
                if conf < (0.35 if self.picker.expected else 0.45):
                    continue                  # too unsure to show
                if is_own:
                    if not (lang == "en" and whisper_lang == "en"):
                        text = self.ears.hear(audio, task="transcribe", language=lang)[0]   # as they said it
                else:
                    if lang != whisper_lang:  # context overruled Whisper's first guess: redo it properly
                        text = self.ears.hear(audio, task="translate", language=lang)[0]
                    if self.own != "en" and text:
                        text = self.translator.translate(text, "en", self.own)    # English -> your language
            except Exception as e:
                self.log(f"Recognition error: {e}")
                continue
            if not text:
                continue
            self.picker.remember(lang, conf, duration)
            self.last_foreign = self.picker.favourite(SPEAKABLE, self.last_foreign)
            tag = FLAGS.get(lang, lang.upper())
            self.ui("sub", f"[{tag}] {text}")
            if self.read_player is not None:
                try:
                    a, sr = self._piper().speak(text, self.own)
                    self.read_player.play(a, sr)
                except Exception as e:
                    self.log(f"Read-aloud error: {e}")

    # ----- me -> them
    def _start_outgoing(self):
        send_to = self.cfg["send_to"]
        if not send_to:
            raise RuntimeError("Pick where to send your translated voice (CABLE Input).")
        jobs = queue.Queue()
        self.cable = Player(send_to, self.log, gain=lambda: self.volume)
        self.players.append(self.cable)
        self.monitor = None
        if self.cfg["monitor_me"]:
            self.monitor = Player(DEFAULT_DEVICE, self.log, on_play=self._monitor_playing,
                                  gain=lambda: self.volume)
            self.players.append(self.monitor)
        self._start_ptt()
        self._thread(self._capture_mic, jobs)
        self._thread(self._process_outgoing, jobs)
        how = f"hold [{self.cfg['ptt_key']}] to talk" if self.cfg["ptt_key"] else "just talk"
        self.log(f"Listening to your mic ({how})...")

    def _monitor_playing(self, seconds):
        self.ignore_game_until = max(self.ignore_game_until, time.time() + seconds + 0.9)

    def _start_ptt(self):
        key = self.cfg["ptt_key"].strip().lower()
        if not key:
            return
        try:
            from pynput import keyboard
        except Exception:
            self.log("Push-to-talk is an optional add-on (run: pip install pynput). Using voice detection instead.")
            self.cfg["ptt_key"] = ""
            return

        def name_of(k):
            return (getattr(k, "char", None) or getattr(k, "name", "") or "").lower()

        def on_press(k):
            if name_of(k) == key:
                self.ptt_down = True

        def on_release(k):
            if name_of(k) == key:
                self.ptt_down = False

        self.ptt_listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.ptt_listener.daemon = True
        self.ptt_listener.start()

    def _capture_mic(self, jobs):
        com_init()
        quiet_soundcard()
        try:
            mic = find_mic(self.cfg["mic"])
        except Exception as e:
            self.log(f"Mic problem: {e}")
            return
        use_ptt = bool(self.cfg["ptt_key"])
        seg = Segmenter(floor=0.006, ratio=3.0, end_silence=0.8, max_len=15.0)
        held = []
        try:
            with mic.recorder(samplerate=SR, blocksize=CHUNK) as rec:
                while not self.stop_evt.is_set():
                    block = to_mono(rec.record(numframes=CHUNK))
                    if self.mic_muted:
                        seg.reset()
                        held = []
                        continue
                    if use_ptt:
                        if self.ptt_down:
                            held.append(block)
                        elif held:
                            if len(held) >= 3:
                                jobs.put(np.concatenate(held))
                            held = []
                    else:
                        for piece in seg.push(block):
                            jobs.put(piece)
        except Exception as e:
            self.log(f"Mic capture stopped: {e}")

    def _process_outgoing(self, jobs):
        while not self.stop_evt.is_set():
            try:
                audio = jobs.get(timeout=0.3)
            except queue.Empty:
                continue
            try:
                text = self.ears.hear(audio, task="transcribe", language=self.own)[0]
                if not text:
                    continue
                target = TARGETS.get(self.cfg["target"], "auto")
                if target == "auto":
                    target = self.last_foreign
                said = self.translate_any(text, self.own, target)
                self.ui("me", (text, said, target))
                mouth = self.mouth
                if isinstance(mouth, XttsVoice) and target not in XTTS_LANGS:
                    mouth = self._piper()     # AI voices / My voice can't speak this one yet
                    if ("xtts", target) not in self.warned:
                        self.warned.add(("xtts", target))
                        self.log(f"AI voices can't speak {LANG_NAMES[target]} yet, so the fast voice is used for it.")
                try:
                    a, sr = mouth.speak(said, target)
                except Exception as e:
                    if ("speak", target) not in self.warned:
                        self.warned.add(("speak", target))
                        self.log(f"ERROR: couldn't speak {LANG_NAMES.get(target, target)} ({e}). "
                                 "Try the other voice in step 2.")
                    continue
                self.cable.play(a, sr)
                if self.monitor is not None:
                    self.monitor.play(a, sr)
            except Exception as e:
                self.log(f"Translate-my-voice error: {e}")

    # ----- shutdown
    def stop(self):
        self.stop_evt.set()
        players, self.players = self.players, []
        for p in players:
            p.close()
        if self.ptt_listener is not None:
            try:
                self.ptt_listener.stop()
            except Exception:
                pass
        self.ui("status", ("stopped", self))


def free_memory():
    """Hand memory from models we just let go of back to Windows and the graphics card,
    so switching settings never piles models up in VRAM (which costs games FPS)."""
    import gc
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None:
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


class ModelCache(dict):
    def clear_ears(self):
        old = [k for k in self if isinstance(k, tuple) and k[0] == "ears"]
        for k in old:
            del self[k]
        if old:
            free_memory()

    def drop_voice_model(self):
        """Unload the AI voice model (2-3 GB of graphics memory) when it isn't being used."""
        with _XTTS_LOCK:
            if self.pop("xtts", None) is not None:
                free_memory()


# --------------------------------------------------------------------------- overlay

class Overlay:
    """Always-on-top subtitle bar. Drag it anywhere. Needs the game in borderless/windowed mode."""

    LIFETIME = 9.0

    def __init__(self, root):
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-alpha", 0.82)
        except Exception:
            pass
        self.win.configure(bg="black")
        self.label = tk.Label(self.win, text="", fg="white", bg="black",
                              font=("Segoe UI", 17, "bold"), justify="left",
                              wraplength=940, anchor="w")
        self.label.pack(padx=14, pady=8, fill="both")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.win.geometry(f"+{max(0, (sw - 980) // 2)}+{max(0, sh - 260)}")
        for w in (self.win, self.label):
            w.bind("<ButtonPress-1>", self._grab)
            w.bind("<B1-Motion>", self._drag)
        self.lines = []
        self.enabled = True
        self.visible = False
        self.win.withdraw()
        self._no_focus()
        self._tick()

    def _no_focus(self):
        """Windows: a click-through-friendly tool window that never becomes the active window."""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            self.win.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = -20, 0x08000000, 0x00000080
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception:
            pass

    def _grab(self, e):
        self._dx, self._dy = e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y()

    def _drag(self, e):
        self.win.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def add(self, text):
        self.lines.append((time.time(), text))
        self.lines = self.lines[-3:]
        self._render()

    def _render(self):
        now = time.time()
        self.lines = [(t, s) for t, s in self.lines if now - t < self.LIFETIME]
        if self.lines and self.enabled:
            self.label.config(text="\n".join(s for _, s in self.lines))
            if not self.visible:               # only show it when it was hidden - never re-activate it
                self.win.deiconify()
                self.win.attributes("-topmost", True)
                self.visible = True
        elif self.visible:
            self.win.withdraw()
            self.visible = False

    def _tick(self):
        self._render()
        self.win.after(700, self._tick)


# --------------------------------------------------------------------------- look & feel

class Theme:
    """Warm dark palette."""
    BG = "#262624"          # window
    CARD = "#30302e"        # cards
    RAISED = "#3b3a37"      # buttons, selected segment
    INPUT = "#1f1e1d"       # fields, insets
    BORDER = "#4a4843"
    TEXT = "#f5f4ee"
    MUTED = "#a8a59c"
    FAINT = "#7a776f"
    ACCENT = "#d97757"      # terracotta
    ACCENT_HOVER = "#e4896b"
    ACCENT_SOFT = "#4b3329"
    ON_ACCENT = "#ffffff"
    GOOD = "#7cc47f"
    WARN = "#e8b35c"
    FONT = "Segoe UI"
    MONO = "Consolas"


def accent_colors(hue):
    """One hue -> (accent, hover, soft background, text-on-accent), same lightness as the original."""
    import colorsys

    def hx(light, sat):
        r, g, b = colorsys.hls_to_rgb((float(hue) % 360) / 360.0, light, sat)
        return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))
    accent = hx(0.596, 0.631)
    r, g, b = (int(accent[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    luminance = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    on_accent = "#1f1e1d" if luminance > 0.36 else "#ffffff"     # dark text on light colours (yellow, green)
    return accent, hx(0.657, 0.691), hx(0.227, 0.293), on_accent


def apply_accent(hue):
    Theme.ACCENT, Theme.ACCENT_HOVER, Theme.ACCENT_SOFT, Theme.ON_ACCENT = accent_colors(hue)


def style_accents(root):
    """The ttk parts that use the accent (re-run when the colour changes)."""
    T, st = Theme, ttk.Style(root)
    st.map("BB.TCombobox",
           fieldbackground=[("readonly", T.INPUT), ("disabled", T.CARD)],
           foreground=[("disabled", T.FAINT), ("readonly", T.TEXT)],
           selectbackground=[("readonly", T.INPUT)],
           selectforeground=[("readonly", T.TEXT)],
           background=[("active", T.RAISED), ("readonly", T.INPUT)],
           bordercolor=[("focus", T.ACCENT)],
           arrowcolor=[("active", T.TEXT)])
    st.map("BB.TEntry", bordercolor=[("focus", T.ACCENT)])
    root.option_add("*TCombobox*Listbox.selectBackground", T.ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", T.ON_ACCENT)


def _pick_font(root, *names):
    import tkinter.font as tkfont
    have = set(tkfont.families(root))
    for name in names:
        if name in have:
            return name
    return names[-1]


def setup_theme(root):
    T = Theme
    T.FONT = _pick_font(root, "Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica")
    T.MONO = _pick_font(root, "Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier")
    root.configure(bg=T.BG)
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except Exception:
        pass
    st.configure(".", background=T.BG, foreground=T.TEXT, font=(T.FONT, 10))
    st.configure("BB.TCombobox", fieldbackground=T.INPUT, background=T.INPUT, foreground=T.TEXT,
                 arrowcolor=T.MUTED, bordercolor=T.BORDER, lightcolor=T.INPUT, darkcolor=T.INPUT,
                 insertcolor=T.TEXT, padding=(8, 6), arrowsize=14)
    root.option_add("*TCombobox*Listbox.background", T.INPUT)
    root.option_add("*TCombobox*Listbox.foreground", T.TEXT)
    root.option_add("*TCombobox*Listbox.font", (T.FONT, 10))
    root.option_add("*TCombobox*Listbox.borderWidth", 0)
    root.option_add("*TCombobox*Listbox.relief", "flat")
    st.configure("BB.TEntry", fieldbackground=T.INPUT, foreground=T.TEXT, insertcolor=T.TEXT,
                 bordercolor=T.BORDER, lightcolor=T.INPUT, darkcolor=T.INPUT, padding=(8, 6))
    style_accents(root)
    st.layout("BB.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    st.configure("BB.Vertical.TScrollbar", background=T.RAISED, troughcolor=T.BG, bordercolor=T.BG,
                 lightcolor=T.RAISED, darkcolor=T.RAISED, gripcount=0, arrowsize=9, width=9)
    st.map("BB.Vertical.TScrollbar", background=[("active", T.BORDER)])


def dark_titlebar(win):
    """Dark Windows title bar (Windows 10 20H1+ / 11), coloured to match on Windows 11."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        on = ctypes.c_int(1)
        for attr in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE (newer / older builds)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), ctypes.sizeof(on)) == 0:
                break
        rgb = Theme.BG.lstrip("#")
        colorref = ctypes.c_int(int(rgb[4:6] + rgb[2:4] + rgb[0:2], 16))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))
    except Exception:
        pass


class FlatButton(tk.Label if tk else object):
    """A flat button with hover. kind: primary | secondary | ghost."""

    def __init__(self, parent, text, command=None, kind="secondary", size=10, bold=False,
                 padx=14, pady=7, bg=None):
        self.parent_bg = bg or parent.cget("bg")
        super().__init__(parent, text=text, padx=padx, pady=pady, cursor="hand2",
                         font=(Theme.FONT, size, "bold" if bold else "normal"))
        self.command, self.kind, self.enabled, self.hover = command, kind, True, False
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<Button-1>", self._click)
        self._paint()

    def _hover(self, on):
        self.hover = on
        self._paint()

    def _click(self, _e):
        if self.enabled and self.command:
            self.command()

    def _paint(self):
        T = Theme
        if not self.enabled:
            self.config(bg=self.parent_bg if self.kind == "ghost" else T.RAISED, fg=T.FAINT, cursor="arrow")
            return
        if self.kind == "primary":
            self.config(bg=T.ACCENT_HOVER if self.hover else T.ACCENT, fg=T.ON_ACCENT, cursor="hand2")
        elif self.kind == "ghost":
            self.config(bg=self.parent_bg, fg=T.TEXT if self.hover else T.MUTED, cursor="hand2")
        else:
            self.config(bg=T.BORDER if self.hover else T.RAISED, fg=T.TEXT, cursor="hand2")

    def set(self, text=None, enabled=None, kind=None, command=None):
        if text is not None:
            self.config(text=text)
        if enabled is not None:
            self.enabled = enabled
        if kind is not None:
            self.kind = kind
        if command is not None:
            self.command = command
        self._paint()


class Switch(tk.Canvas if tk else object):
    """An on/off pill switch bound to a BooleanVar."""
    W, H = 42, 24

    def __init__(self, parent, variable=None, command=None, on_click=None, bg=None):
        super().__init__(parent, width=self.W, height=self.H, bg=bg or parent.cget("bg"),
                         highlightthickness=0, bd=0, cursor="hand2")
        self.var = variable if variable is not None else tk.BooleanVar(value=False)
        self.command, self.on_click, self.enabled = command, on_click, True
        self.bind("<Button-1>", self._click)
        self.var.trace_add("write", lambda *_: self._draw())
        self._draw()

    def _draw(self):
        try:
            self.delete("all")
        except Exception:
            return
        T, w, h = Theme, self.W, self.H
        on = bool(self.var.get())
        track = (T.ACCENT if on else T.BORDER) if self.enabled else T.RAISED
        self.create_oval(0, 0, h, h, fill=track, outline=track)
        self.create_oval(w - h, 0, w, h, fill=track, outline=track)
        self.create_rectangle(h / 2, 0, w - h / 2, h, fill=track, outline=track)
        x = w - h + 3 if on else 3
        knob = "#ffffff" if self.enabled else T.FAINT
        self.create_oval(x, 3, x + h - 6, h - 3, fill=knob, outline=knob)

    def _click(self, _e):
        if not self.enabled:
            return
        if self.on_click:
            self.on_click()
            return
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def set_enabled(self, on):
        self.enabled = on
        self.config(cursor="hand2" if on else "arrow")
        self._draw()

    def set_bg(self, bg):
        self.config(bg=bg)


class Slider(tk.Canvas if tk else object):
    """A thin track with a round knob, bound to an IntVar."""
    PAD, H = 9, 22

    def __init__(self, parent, variable, from_=0, to=100, command=None, bg=None):
        super().__init__(parent, height=self.H, width=200, bg=bg or parent.cget("bg"),
                         highlightthickness=0, bd=0, cursor="hand2")
        self.var, self.lo, self.hi, self.command = variable, from_, to, command
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        self.var.trace_add("write", lambda *_: self._draw())

    def _x(self):
        w = max(self.winfo_width(), 2 * self.PAD + 1)
        frac = (float(self.var.get()) - self.lo) / (self.hi - self.lo)
        return self.PAD + max(0.0, min(1.0, frac)) * (w - 2 * self.PAD)

    def _draw(self):
        try:
            self.delete("all")
        except Exception:
            return
        T, y, w = Theme, self.H // 2, self.winfo_width()
        x = self._x()
        self.create_line(self.PAD, y, w - self.PAD, y, fill=T.BORDER, width=4, capstyle="round")
        self.create_line(self.PAD, y, x, y, fill=T.ACCENT, width=4, capstyle="round")
        self.create_oval(x - 8, y - 8, x + 8, y + 8, fill=T.TEXT, outline=T.ACCENT, width=2)

    def _drag(self, e):
        w = max(self.winfo_width(), 2 * self.PAD + 1)
        frac = max(0.0, min(1.0, (e.x - self.PAD) / (w - 2 * self.PAD)))
        value = int(round(self.lo + frac * (self.hi - self.lo)))
        if value != self.var.get():
            self.var.set(value)
            if self.command:
                self.command(value)


class ChipPicker(tk.Frame if tk else object):
    """Multi-select chips that wrap onto new lines as the window narrows."""

    def __init__(self, parent, options, selected, command=None, bg=None):
        super().__init__(parent, bg=bg or parent.cget("bg"), height=30)
        self.selected, self.command, self.chips = set(selected), command, []
        for label, value in options:
            chip = tk.Label(self, text=label, padx=9, pady=3, cursor="hand2", font=(Theme.FONT, 9))
            chip.bind("<Button-1>", lambda e, v=value: self._toggle(v))
            self.chips.append((chip, value))
        self.bind("<Configure>", lambda e: self._layout(e.width))
        self._paint()

    def _toggle(self, value):
        self.selected ^= {value}
        self._paint()
        if self.command:
            self.command(sorted(self.selected))

    def clear(self):
        self.selected.clear()
        self._paint()
        if self.command:
            self.command([])

    def _paint(self):
        for chip, value in self.chips:
            on = value in self.selected
            chip.config(bg=Theme.ACCENT_SOFT if on else Theme.INPUT,
                        fg=Theme.TEXT if on else Theme.MUTED,
                        font=(Theme.FONT, 9, "bold" if on else "normal"))

    def _layout(self, width):
        x = y = 0
        row_h = 0
        for chip, _ in self.chips:
            w, h = chip.winfo_reqwidth(), chip.winfo_reqheight()
            if x and x + w > width:
                x, y = 0, y + row_h + 6
            chip.place(x=x, y=y)
            x += w + 6
            row_h = max(row_h, h)
        new_h = y + row_h
        if int(self.cget("height")) != new_h:
            self.config(height=new_h)


class HueSlider(tk.Canvas if tk else object):
    """A rainbow strip: drag to pick the accent colour."""
    PAD, H = 10, 24

    def __init__(self, parent, hue, command=None, bg=None):
        super().__init__(parent, height=self.H, width=200, bg=bg or parent.cget("bg"),
                         highlightthickness=0, bd=0, cursor="hand2")
        self.hue, self.command = float(hue) % 360, command
        self._strip_w = None
        self.bind("<Configure>", lambda e: self._draw(full=True))
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)

    def _span(self):
        return max(1, self.winfo_width() - 2 * self.PAD)

    def _draw(self, full=False):
        try:
            n = self._span()
            if full or self._strip_w != n:
                self.delete("all")
                for x in range(0, n, 2):
                    self.create_line(self.PAD + x, 8, self.PAD + x, 16, width=2,
                                     fill=accent_colors(x / n * 360)[0])
                self._strip_w = n
            self.delete("knob")
            cx, cy = self.PAD + self.hue / 360 * n, self.H // 2
            self.create_oval(cx - 9, cy - 9, cx + 9, cy + 9, fill=accent_colors(self.hue)[0],
                             outline=Theme.TEXT, width=2, tags="knob")
        except Exception:
            pass

    def set(self, hue):
        self.hue = float(hue) % 360
        self._draw()

    def _drag(self, e):
        self.hue = max(0.0, min(359.0, (e.x - self.PAD) / self._span() * 360))
        self._draw()
        if self.command:
            self.command(self.hue)


class Segmented(tk.Frame if tk else object):
    """A row of mutually exclusive options, like iOS/macOS segmented controls."""

    def __init__(self, parent, variable, options, command=None):
        super().__init__(parent, bg=Theme.INPUT, padx=3, pady=3)
        self.var, self.command, self.items = variable, command, []
        for label, value in options:
            item = tk.Label(self, text=label, padx=12, pady=5, cursor="hand2", font=(Theme.FONT, 10))
            item.pack(side="left", padx=(0, 2))
            item.bind("<Button-1>", lambda e, v=value: self._pick(v))
            self.items.append((item, value))
        variable.trace_add("write", lambda *_: self._paint())
        self._paint()

    def _pick(self, value):
        self.var.set(value)
        if self.command:
            self.command()

    def _paint(self):
        try:
            current = self.var.get()
            for item, value in self.items:
                sel = value == current
                item.config(bg=Theme.RAISED if sel else Theme.INPUT,
                            fg=Theme.TEXT if sel else Theme.MUTED,
                            font=(Theme.FONT, 10, "bold" if sel else "normal"))
        except Exception:
            pass


# --------------------------------------------------------------------------- subtitles window

class SubtitleView:
    """The subtitle text area with its A− / A+ / Clear bar. Lives in the pop-out and in the Live tab."""

    COLORS = {"en": "#e8e4da", "es": "#f2c46d", "pt": "#7cc8e8", "fr": "#a5b4fc", "de": "#e6a96b",
              "it": "#8fd3b0", "ru": "#f0957a", "uk": "#f7d774", "pl": "#f49ac1", "tr": "#ff8a80",
              "nl": "#ffb36b", "ar": "#b5e48c", "hi": "#ffcf91", "zh": "#f28fb0", "ja": "#b9a3f5",
              "ko": "#80deea", "id": "#c5e1a5", "vi": "#ce93d8", "other": "#d6d3cb", "me": "#8fd18f"}

    def __init__(self, parent, cfg, on_zoom, bg=None, pad=14):
        T = Theme
        bg = bg or T.BG
        self.cfg, self.on_zoom, self.empty, self.hint = cfg, on_zoom, True, ""
        self.bar = tk.Frame(parent, bg=bg, padx=pad, pady=10)
        self.bar.pack(fill="x")
        FlatButton(self.bar, "A−", lambda: self.on_zoom(-2), padx=10, pady=4).pack(side="left")
        FlatButton(self.bar, "A+", lambda: self.on_zoom(2), padx=10, pady=4).pack(side="left", padx=(6, 0))
        FlatButton(self.bar, "Clear", self.clear, kind="ghost", bg=bg, padx=10, pady=4).pack(side="left", padx=(6, 0))
        tk.Frame(parent, bg=T.CARD, height=1).pack(fill="x")
        self.text = tk.Text(parent, bg=bg, fg=T.TEXT, wrap="word", bd=0, highlightthickness=0,
                            padx=18, pady=14, state="disabled", cursor="arrow",
                            selectbackground=T.ACCENT_SOFT)
        self.text.pack(fill="both", expand=True)
        self.text.tag_configure("time", foreground=T.FAINT)
        self.text.tag_configure("hint", foreground=T.FAINT)
        for tag, color in self.COLORS.items():
            self.text.tag_configure(tag, foreground=color)
        self.apply_font()

    def set_placeholder(self, hint):
        self.hint = hint
        if self.empty:
            self.clear(keep_empty=True)
            self.text.config(state="normal")
            self.text.insert("end", hint, "hint")
            self.text.config(state="disabled")

    def apply_font(self):
        size = int(self.cfg.get("subs_font", 20))
        self.text.configure(font=(Theme.FONT, size, "bold"))
        self.text.tag_configure("time", font=(Theme.FONT, max(8, size // 2)))
        self.text.tag_configure("hint", font=(Theme.FONT, max(10, size // 2 + 2)))

    def clear(self, keep_empty=False):
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        self.text.config(state="disabled")
        if not keep_empty:
            self.empty = True
            self.set_placeholder(self.hint)

    def add(self, line, tag="other"):
        if self.empty:
            self.clear(keep_empty=True)
            self.empty = False
        self.text.config(state="normal")
        self.text.insert("end", time.strftime("%H:%M  "), "time")
        self.text.insert("end", line + "\n", tag)
        extra = int(self.text.index("end-1c").split(".")[0]) - 200   # keep the last ~200 lines
        if extra > 0:
            self.text.delete("1.0", f"{extra + 1}.0")
        self.text.see("end")
        self.text.config(state="disabled")


class SubtitleWindow:
    """The pop-out: a plain, normal window for subtitles. Drag it to your second monitor.

    It is NOT always-on-top and never touches the game: it's just a window
    with text in it, like Notepad.
    """

    def __init__(self, root, cfg, on_zoom):
        T = Theme
        self.win = tk.Toplevel(root)
        self.win.title(f"{APP_NAME} · Subtitles")
        self.win.configure(bg=T.BG)
        self.win.minsize(380, 180)
        self.win.geometry(cfg.get("subs_geometry") or "900x420")
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self.view = SubtitleView(self.win, cfg, on_zoom)
        self.pill = FlatButton(self.view.bar, "", None, bold=True, padx=12, pady=4)
        self.pill.pack(side="right")
        self.win.withdraw()
        dark_titlebar(self.win)

    def set_toggle(self, on, command):
        self.pill.set(text="● Translating my voice" if on else "Normal voice",
                      kind="primary" if on else "secondary", command=command)

    def add(self, line, tag="other"):
        self.view.add(line, tag)

    def show(self):
        self.win.deiconify()

    def hide(self):
        self.win.withdraw()

    def geometry(self):
        try:
            return self.win.geometry()
        except Exception:
            return ""


# Runs in its own console window after BabelBuddy closes (see App._install_myvoice).
ADDON_INSTALLER = r"""
import os, subprocess, sys, time
pid, py, pyw, app = {pid}, r"{py}", r"{pyw}", r"{app}"
print("BabelBuddy voice add-on installer")
print("Waiting for BabelBuddy to close...")
for _ in range(120):
    try:
        if sys.platform == "win32":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not h:
                break
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            if code.value != 259:
                break
        else:
            os.kill(pid, 0)
    except Exception:
        break
    time.sleep(0.5)
steps = [
    [py, "-m", "pip", "install", "torch", "torchaudio", "--index-url", "https://download.pytorch.org/whl/cu124"],
    [py, "-m", "pip", "install", "coqui-tts", "transformers>=4.43,<5", "pypinyin", "cutlet", "fugashi[unidic-lite]"],
]
for cmd in steps:
    print()
    print("Installing:", " ".join(cmd[4:6]), "... (this can take a while)")
    if subprocess.call(cmd) != 0:
        print()
        print("Something failed. Copy the red text above and post it in the Issues tab on GitHub.")
        input("Press Enter to close this window and reopen BabelBuddy...")
        break
else:
    print()
    print("Done! Reopening BabelBuddy...")
    time.sleep(2)
subprocess.Popen([pyw, app], close_fds=True)
"""


# --------------------------------------------------------------------------- main window

class App:
    def __init__(self):
        self.cfg = load_settings()
        self.models = ModelCache()
        self.engine = None
        self.state = "stopped"
        self.translating = False
        self.hotkey = None
        self.uiq = queue.Queue()

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        try:
            self.root.iconbitmap(default=ICON_PATH)   # applies to every BabelBuddy window
        except Exception:
            pass
        apply_accent(self.cfg.get("accent_hue", DEFAULT_HUE))
        setup_theme(self.root)
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"600x{max(560, min(920, sh - 110))}")
        self.root.minsize(540, 520)

        try:
            quiet_soundcard()
            self.speakers, self.mics = list_devices()
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Couldn't read your audio devices:\n{e}")
            self.speakers, self.mics = [], []
        self.cable_found = any("cable" in s.lower() for s in self.speakers)

        if not self.cfg["send_to"]:
            cable = [s for s in self.speakers if "cable input" in s.lower()]
            cable += [s for s in self.speakers
                      if "vb-audio virtual cable" in s.lower() and "16" not in s and s not in cable]
            self.cfg["send_to"] = cable[0] if cable else ""

        self.vars = {}
        self._var("toggle_hotkey")          # set with the key recorder in step 3
        self._build()
        self.overlay = Overlay(self.root)
        self.subs = SubtitleWindow(self.root, self.cfg, self._zoom_subs)
        self._apply_language_texts()
        self._apply_sub_mode()
        self._set_state("stopped")
        self._register_hotkey()
        self.root.protocol("WM_DELETE_WINDOW", self._quit)
        self.root.report_callback_exception = self._tk_error
        self.root.after(100, self._pump)
        dark_titlebar(self.root)
        self._refresh_storage()
        self._log("Ready. Check steps 1 and 2, then press Start.")
        if not self.cable_found:
            self._log("VB-Cable isn't installed, so others can't hear your translated voice yet.")

    # ----- small building blocks
    def _var(self, key, kind=None):
        v = (kind or tk.StringVar)(value=self.cfg[key])
        self.vars[key] = v
        return v

    def _combo(self, parent, key, values):
        cb = ttk.Combobox(parent, textvariable=self._var(key), values=values, state="readonly",
                          style="BB.TCombobox", font=(Theme.FONT, 10), width=10)
        cb.bind("<MouseWheel>", self._wheel)        # scroll the page instead of changing the choice
        return cb

    def _entry(self, parent, key, width=18):
        return ttk.Entry(parent, textvariable=self._var(key), style="BB.TEntry",
                         font=(Theme.FONT, 10), width=width)

    def _field(self, body, label, widget, hint=None, hint_color=None, top=False):
        """One 'label | control' row (+ optional hint under it). Returns its widgets."""
        T = Theme
        r = body.grid_size()[1]
        lbl = tk.Label(body, text=label, bg=T.CARD, fg=T.MUTED, font=(T.FONT, 10), anchor="w")
        lbl.grid(row=r, column=0, sticky="nw" if top else "w", pady=(8, 5) if top else 5)
        widget.grid(row=r, column=1, sticky="ew" if not isinstance(widget, (Segmented, Switch)) else "w", pady=5)
        parts = [lbl, widget]
        if hint:
            h = tk.Label(body, text=hint, bg=T.CARD, fg=hint_color or T.FAINT, font=(T.FONT, 9),
                         anchor="w", justify="left", wraplength=360)
            h.grid(row=r + 1, column=1, sticky="w", pady=(0, 6))
            parts.append(h)
        return parts

    @staticmethod
    def _show(parts, visible):
        for w in parts:
            if visible:
                w.grid()
            else:
                w.grid_remove()

    def _card(self, parent, step, title, subtitle, switch_key=None):
        T = Theme
        card = tk.Frame(parent, bg=T.CARD, padx=18, pady=16)
        card.pack(fill="x", pady=(0, 12))
        head = tk.Frame(card, bg=T.CARD)
        head.pack(fill="x")
        tk.Label(head, text=str(step), bg=T.ACCENT_SOFT, fg=T.ACCENT, font=(T.FONT, 10, "bold"),
                 width=2).pack(side="left", anchor="n", pady=(3, 0))
        titles = tk.Frame(head, bg=T.CARD)
        titles.pack(side="left", padx=(12, 0), fill="x", expand=True)
        tk.Label(titles, text=title, bg=T.CARD, fg=T.TEXT, font=(T.FONT, 13, "bold"),
                 anchor="w").pack(fill="x")
        sub = tk.Label(titles, text=subtitle, bg=T.CARD, fg=T.MUTED, font=(T.FONT, 9), anchor="w")
        sub.pack(fill="x")
        self.card_subs[step] = sub
        body = tk.Frame(card, bg=T.CARD)
        body.columnconfigure(0, minsize=118)
        body.columnconfigure(1, weight=1)
        body.pack(fill="x", pady=(14, 0))
        if switch_key:
            var = self._var(switch_key, tk.BooleanVar)
            Switch(head, var, bg=T.CARD).pack(side="right", anchor="n", pady=(4, 0))

            def fold(*_):          # a turned-off step folds away
                if var.get():
                    body.pack(fill="x", pady=(14, 0))
                else:
                    body.pack_forget()
                self._update_translate_panel()
            var.trace_add("write", fold)
            if not var.get():
                body.pack_forget()
        return body

    def _expander(self, parent, title, build):
        T = Theme
        holder = tk.Frame(parent, bg=T.BG)
        holder.pack(fill="x")
        panel = tk.Frame(holder, bg=T.CARD, padx=18, pady=14)
        btn = FlatButton(holder, f"+  {title}", None, kind="ghost", bg=T.BG, padx=2, pady=6)

        def toggle():
            if panel.winfo_ismapped():
                panel.pack_forget()
                btn.set(text=f"+  {title}")
            else:
                panel.pack(fill="x", pady=(0, 12))
                btn.set(text=f"−  {title}")
        btn.set(command=toggle)
        btn.pack(anchor="w", pady=(0, 6))
        panel.columnconfigure(0, minsize=118)
        panel.columnconfigure(1, weight=1)
        build(panel)
        return panel

    # ----- the window
    def _build(self):
        T = Theme
        outs = [DEFAULT_DEVICE] + self.speakers
        ins = [DEFAULT_DEVICE] + self.mics

        self.card_subs = {}
        # header + tabs (always visible)
        top = tk.Frame(self.root, bg=T.BG, padx=22, pady=16)
        top.pack(fill="x")
        head = tk.Frame(top, bg=T.BG)
        head.pack(fill="x")
        tk.Label(head, text=APP_NAME, bg=T.BG, fg=T.TEXT, font=(T.FONT, 18, "bold")).pack(side="left")
        self.pill = tk.Label(head, text="", bg=T.CARD, font=(T.FONT, 9, "bold"), padx=10, pady=4)
        self.pill.pack(side="right")
        self.tab_var = tk.StringVar(value="setup")
        Segmented(top, self.tab_var, [("Setup", "setup"), ("Live", "live")],
                  command=lambda: self._show_tab(self.tab_var.get())).pack(anchor="w", pady=(12, 0))

        self.body = tk.Frame(self.root, bg=T.BG)
        self.body.pack(fill="both", expand=True)

        # Setup tab: a scrollable page (only scrolls when the window is shorter than the content)
        self.setup_tab = outer = tk.Frame(self.body, bg=T.BG)
        outer.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(outer, bg=T.BG, highlightthickness=0, bd=0, yscrollincrement=24)
        self.vbar = ttk.Scrollbar(outer, orient="vertical", command=self.canvas.yview,
                                  style="BB.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        page = tk.Frame(self.canvas, bg=T.BG, padx=22, pady=4)
        self.page = page
        page_id = self.canvas.create_window((0, 0), window=page, anchor="nw")
        page.bind("<Configure>", lambda e: self._refresh_scroll())
        self.canvas.bind("<Configure>", lambda e: (self.canvas.itemconfigure(page_id, width=e.width),
                                                   self._refresh_scroll()))
        self.root.bind_all("<MouseWheel>", self._wheel_anywhere)

        # your language (everything else is relative to it)
        mine = tk.Frame(page, bg=T.BG)
        mine.pack(fill="x", pady=(4, 0))
        tk.Label(mine, text="I speak", bg=T.BG, fg=T.TEXT, font=(T.FONT, 11, "bold")).pack(side="left")
        self.my_lang_label = tk.StringVar(value=LANG_NAMES[self.cfg["my_lang"]])
        lang_cb = ttk.Combobox(mine, textvariable=self.my_lang_label, values=[n for _, n in ALL_LANGS],
                               state="readonly", style="BB.TCombobox", font=(T.FONT, 10), width=26)
        lang_cb.bind("<MouseWheel>", self._wheel)
        lang_cb.bind("<<ComboboxSelected>>", lambda e: self._my_lang_changed())
        lang_cb.pack(side="left", padx=(12, 0))
        self.my_lang_note = tk.Label(page, text="", bg=T.BG, fg=T.FAINT, font=(T.FONT, 9), anchor="w")
        self.my_lang_note.pack(fill="x", pady=(4, 12))

        # 1 - hear them
        hear = self._card(page, 1, "Hear them", "", switch_key="incoming_on")
        self._field(hear, "Listen to", self._combo(hear, "game_output", outs),
                    "The speakers or headset you hear your game on.")
        chips = ChipPicker(hear, [(SHORT_NAMES[c], c) for c, _ in LANGS], self.cfg.get("expect_langs", []),
                           command=self._expect_changed, bg=T.CARD)
        self.expect_hint = self._field(hear, "Expect", chips, " ", top=True)[-1]
        self._expect_changed(self.cfg.get("expect_langs", []), save=False)
        self._field(hear, "Subtitles", Segmented(hear, self._var("subtitle_mode"),
                                                 [("Pop-out", SUB_MODES[0]), ("Live tab", SUB_MODES[3]),
                                                  ("Overlay", SUB_MODES[1]), ("Off", SUB_MODES[2])],
                                                 command=self._apply_sub_mode),
                    "Pop-out: its own window for a second monitor. Live tab: inside this window.")
        own_row = tk.Frame(hear, bg=T.CARD)
        own_var = self._var("show_own", tk.BooleanVar)
        Switch(own_row, own_var, bg=T.CARD).pack(side="left")
        self.show_own_label = tk.Label(own_row, text="", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 10))
        self.show_own_label.pack(side="left", padx=(10, 0))
        own_var.trace_add("write", lambda *_: self.engine and self.engine.cfg.__setitem__("show_own", own_var.get()))
        self._field(hear, "Your language", own_row)
        read_row = tk.Frame(hear, bg=T.CARD)
        Switch(read_row, self._var("read_aloud", tk.BooleanVar), bg=T.CARD).pack(side="left")
        self.read_label = tk.Label(read_row, text="", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 10))
        self.read_label.pack(side="left", padx=(10, 0))
        self._field(hear, "Read aloud", read_row)
        read_dev = self._field(hear, "Read aloud on", self._combo(hear, "read_aloud_device", outs))
        self.vars["read_aloud"].trace_add("write", lambda *_: self._show(read_dev, self.vars["read_aloud"].get()))
        self._show(read_dev, self.vars["read_aloud"].get())

        # 2 - talk to them
        talk = self._card(page, 2, "Talk to them", "", switch_key="outgoing_on")
        self._field(talk, "Your mic", self._combo(talk, "mic", ins), "Your real microphone (not CABLE Output).")
        if self.cable_found:
            self._field(talk, "Send voice to", self._combo(talk, "send_to", self.speakers),
                        "Pick VB-Cable. In your game or Discord, set the mic to CABLE Output.")
        else:
            self._field(talk, "Send voice to", self._combo(talk, "send_to", self.speakers),
                        "VB-Cable isn't installed, so nobody can hear you yet. "
                        "Install it from vb-audio.com/Cable and restart your PC.", hint_color=T.WARN)
        target = self._combo(talk, "target", list(TARGETS))
        target.bind("<<ComboboxSelected>>", lambda e: self._update_translate_panel())
        self._field(talk, "Speak in", target)
        self._field(talk, "Voice", Segmented(talk, self._var("voice_mode"),
                                             [("Fast voice", FAST_VOICE), ("AI voices", AI_VOICE),
                                              ("My voice", MY_VOICE_LABEL)],
                                             command=self._update_myvoice_row))
        # one-time add-on (needed by AI voices and My voice)
        ad = tk.Frame(talk, bg=T.CARD)
        self.addon_btn = FlatButton(ad, "", self._install_myvoice, padx=12, pady=6)
        self.addon_btn.pack(side="left")
        self.addon_parts = self._field(talk, "", ad, "AI voices and My voice need a one-time add-on "
                                                     "(about 3-4 GB, best with an NVIDIA GPU).", hint_color=T.WARN)
        # pick a built-in AI voice
        av = tk.Frame(talk, bg=T.CARD)
        self.ai_label = tk.StringVar(value=next(k for k, v in AI_VOICE_LABELS.items() if v == self.cfg["ai_voice"]))
        ai_cb = ttk.Combobox(av, textvariable=self.ai_label, values=list(AI_VOICE_LABELS), state="readonly",
                             style="BB.TCombobox", font=(T.FONT, 10), width=16)
        ai_cb.bind("<MouseWheel>", self._wheel)
        ai_cb.bind("<<ComboboxSelected>>", lambda e: self._ai_voice_changed())
        ai_cb.pack(side="left")
        self.preview_btn = FlatButton(av, "Preview", self._preview_voice, padx=12, pady=6)
        self.preview_btn.pack(side="left", padx=(8, 0))
        self.ai_parts = self._field(talk, "", av, "The same voice speaks every language. Changes apply on the next Start.")
        # record your own voice
        mv = tk.Frame(talk, bg=T.CARD)
        FlatButton(mv, "Record my voice", self._record_voice, padx=12, pady=6).pack(side="left")
        self.myvoice_parts = self._field(talk, "", mv, " ")
        self.myvoice_hint = self.myvoice_parts[-1]
        vol = tk.Frame(talk, bg=T.CARD)
        vol_var = self._var("voice_volume", tk.IntVar)
        start = vol_var.get()
        self.vol_scale = Slider(vol, vol_var, from_=5, to=100, command=self._volume_changed, bg=T.CARD)
        self.vol_scale.pack(side="left", fill="x", expand=True)
        self.vol_label = tk.Label(vol, text=f"{start}%", bg=T.CARD, fg=T.MUTED, width=5, font=(T.FONT, 10))
        self.vol_label.pack(side="left", padx=(8, 0))
        self._field(talk, "Volume", vol)
        self._refresh_addon_button()
        self._update_myvoice_row()

        # 3 - go
        go = self._card(page, 3, "Go", "Start, then flip your voice whenever you want")
        self.start_btn = FlatButton(go, "Start", self._start_or_stop, kind="primary", size=12,
                                    bold=True, pady=11)
        self.start_btns = [self.start_btn]
        self.start_btn.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.tr_panel = tk.Frame(go, bg=T.INPUT, padx=16, pady=12)
        self.tr_panel.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        self.tr_var = tk.BooleanVar(value=False)
        self.tr_switch = Switch(self.tr_panel, self.tr_var, on_click=self._toggle_translate, bg=T.INPUT)
        self.tr_switch.pack(side="right")
        self.tr_title = tk.Label(self.tr_panel, text="", bg=T.INPUT, fg=T.TEXT, font=(T.FONT, 12, "bold"),
                                 anchor="w")
        self.tr_title.pack(fill="x")
        self.tr_sub = tk.Label(self.tr_panel, text="", bg=T.INPUT, fg=T.MUTED, font=(T.FONT, 9), anchor="w")
        self.tr_sub.pack(fill="x")
        self.tr_views = [(self.tr_panel, self.tr_title, self.tr_sub, self.tr_switch)]

        keyrow = tk.Frame(go, bg=T.CARD)
        keyrow.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        tk.Label(keyrow, text="Switch key", bg=T.CARD, fg=T.MUTED, font=(T.FONT, 10)).pack(side="left")
        self.key_chip = tk.Label(keyrow, text="", bg=T.INPUT, fg=T.TEXT, font=(T.FONT, 10, "bold"),
                                 padx=12, pady=5, cursor="hand2")
        self.key_chip.pack(side="left", padx=(12, 8))
        self.key_chip.bind("<Button-1>", lambda e: self._capture_key())
        self.key_change = FlatButton(keyrow, "Change", self._capture_key, padx=12, pady=5)
        self.key_change.pack(side="left")
        FlatButton(keyrow, "Clear", self._clear_key, kind="ghost", padx=8, pady=5).pack(side="left", padx=(4, 0))
        self.key_hint = tk.Label(go, text="", bg=T.CARD, fg=T.FAINT, font=(T.FONT, 9), anchor="w",
                                 justify="left", wraplength=460)
        self.key_hint.grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.capturing = False

        # advanced + activity, folded away
        def advanced(p):
            hue_row = tk.Frame(p, bg=T.CARD)
            self.hue_slider = HueSlider(hue_row, self.cfg.get("accent_hue", DEFAULT_HUE),
                                        command=self._hue_changed, bg=T.CARD)
            self.hue_slider.pack(side="left", fill="x", expand=True)
            FlatButton(hue_row, "Reset", lambda: self._hue_changed(DEFAULT_HUE, move=True),
                       kind="ghost", padx=8, pady=3).pack(side="left", padx=(8, 0))
            self._field(p, "Accent color", hue_row, "Drag to pick your color. The whole app changes as you drag.")
            self._field(p, "Mute app", self._entry(p, "mute_app"),
                        "Your voice-effects app (name as in the Volume Mixer), muted while "
                        "translating so people don't hear your real voice too.")
            self._field(p, "Push-to-talk", self._entry(p, "ptt_key", width=12),
                        "Leave blank (recommended). Needs the optional pynput add-on.")
            mon = tk.Frame(p, bg=T.CARD)
            Switch(mon, self._var("monitor_me", tk.BooleanVar), bg=T.CARD).pack(side="left")
            tk.Label(mon, text="Hear my translated voice too", bg=T.CARD, fg=T.TEXT,
                     font=(T.FONT, 10)).pack(side="left", padx=(10, 0))
            self._field(p, "Preview", mon)
            self._field(p, "Accuracy", Segmented(p, self._var("whisper_size"),
                                                 [("Tiny", "tiny"), ("Base", "base"),
                                                  ("Small", "small"), ("Medium", "medium")]),
                        "Bigger is more accurate but slower. Small suits most PCs.")
            self._field(p, "Run on", Segmented(p, self._var("whisper_device"),
                                               [("Auto", "auto"), ("CPU", "cpu"), ("NVIDIA GPU", "cuda")]))
            store = tk.Frame(p, bg=T.CARD)
            self.storage_label = tk.Label(store, text="Checking…", bg=T.CARD, fg=T.TEXT, font=(T.FONT, 10),
                                          anchor="w", justify="left")
            self.storage_label.pack(fill="x")
            btns = tk.Frame(store, bg=T.CARD)
            btns.pack(fill="x", pady=(6, 0))
            FlatButton(btns, "Open folder", self._open_storage, padx=10, pady=4).pack(side="left")
            FlatButton(btns, "Free up space", self._free_space, padx=10, pady=4).pack(side="left", padx=(6, 0))
            FlatButton(btns, "Uninstall…", self._uninstall, kind="ghost", padx=10, pady=4).pack(side="left",
                                                                                                padx=(6, 0))
            self._field(p, "Storage", store, "Free up space deletes the downloaded AI models. They download "
                                             "again the next time you need them.", top=True)
            tk.Label(p, text="Changes apply the next time you press Start.", bg=T.CARD, fg=T.FAINT,
                     font=(T.FONT, 9)).grid(row=p.grid_size()[1], column=0, columnspan=2, sticky="w",
                                            pady=(8, 0))
        self._expander(page, "Advanced settings", advanced)

        def activity(p):
            box = tk.Frame(p, bg=T.INPUT)
            box.grid(row=0, column=0, columnspan=2, sticky="ew")
            self.logbox = tk.Text(box, height=9, wrap="word", state="disabled", bd=0,
                                  highlightthickness=0, bg=T.INPUT, fg=T.MUTED, padx=10, pady=8,
                                  font=(T.MONO, 9), selectbackground=T.ACCENT_SOFT)
            sb = ttk.Scrollbar(box, orient="vertical", command=self.logbox.yview,
                               style="BB.Vertical.TScrollbar")
            self.logbox.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            self.logbox.pack(side="left", fill="both", expand=True)
            self.logbox.tag_configure("err", foreground=Theme.WARN)
        self._expander(page, "Activity", activity)

        tk.Label(page, text=f"{APP_NAME} {APP_VERSION}  ·  runs entirely on your PC", bg=T.BG, fg=T.FAINT,
                 font=(T.FONT, 8)).pack(pady=(10, 0))

        # Live tab: subtitles + the controls you need while playing
        self.live_tab = tk.Frame(self.body, bg=T.BG, padx=22, pady=4)
        controls = tk.Frame(self.live_tab, bg=T.CARD, padx=16, pady=14)
        controls.pack(side="bottom", fill="x", pady=(12, 16))
        live_start = FlatButton(controls, "Start", self._start_or_stop, kind="primary", size=11,
                                bold=True, padx=22, pady=10)
        live_start.pack(side="left", anchor="n")
        self.start_btns.append(live_start)
        panel = tk.Frame(controls, bg=T.INPUT, padx=14, pady=8)
        panel.pack(side="left", fill="x", expand=True, padx=(12, 0))
        sw = Switch(panel, tk.BooleanVar(value=False), on_click=self._toggle_translate, bg=T.INPUT)
        sw.pack(side="right")
        title = tk.Label(panel, text="", bg=T.INPUT, fg=T.TEXT, font=(T.FONT, 11, "bold"), anchor="w")
        title.pack(fill="x")
        sub = tk.Label(panel, text="", bg=T.INPUT, fg=T.MUTED, font=(T.FONT, 9), anchor="w")
        sub.pack(fill="x")
        self.tr_views.append((panel, title, sub, sw))
        self.live_status = tk.Label(self.live_tab, text="", bg=T.BG, fg=T.FAINT, font=(T.FONT, 9), anchor="w")
        self.live_status.pack(side="bottom", fill="x")
        subs_box = tk.Frame(self.live_tab, bg=T.INPUT)
        subs_box.pack(fill="both", expand=True)
        self.live_view = SubtitleView(subs_box, self.cfg, self._zoom_subs, bg=T.INPUT)
        FlatButton(self.live_view.bar, "Pop out", self._pop_out, kind="ghost", bg=T.INPUT,
                   padx=10, pady=4).pack(side="right")

    # ----- scrolling
    def _refresh_scroll(self):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        needs = self.page.winfo_reqheight() > self.canvas.winfo_height() + 1
        if needs and not self.vbar.winfo_ismapped():
            self.vbar.pack(side="right", fill="y", before=self.canvas)
        elif not needs and self.vbar.winfo_ismapped():
            self.vbar.pack_forget()
            self.canvas.yview_moveto(0)

    def _wheel(self, e):
        if self.page.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")
        return "break"

    def _wheel_anywhere(self, e):
        try:
            w = e.widget
            if isinstance(w, tk.Text) or w.winfo_toplevel() is not self.root or self.tab_var.get() != "setup":
                return None
        except Exception:
            return None
        return self._wheel(e)

    # ----- state shown in the window
    def _set_state(self, state):
        T = Theme
        self.state = state
        for btn in self.start_btns:
            if state == "loading":
                btn.set(text="Starting…", enabled=False, kind="primary")
            elif state == "running":
                btn.set(text="Stop", enabled=True, kind="secondary")
            else:
                btn.set(text="Start", enabled=True, kind="primary")
        self._update_translate_panel()
        if self.translating:
            self.pill.config(text="●  Translating", fg=T.ACCENT)
        else:
            text, color = {"loading": ("●  Starting", T.WARN), "running": ("●  Running", T.GOOD)}.get(
                state, ("●  Stopped", T.FAINT))
            self.pill.config(text=text, fg=color)

    def _target_name(self):
        code = TARGETS.get(self.vars["target"].get(), "auto") if "target" in self.vars else "auto"
        if code == "auto":
            code = self.engine.last_foreign if self.engine else None
            return LANG_NAMES.get(code, "the language you last heard")
        return LANG_NAMES.get(code, code)

    def _update_translate_panel(self):
        if not hasattr(self, "tr_panel"):
            return
        T = Theme
        talk_on = self.vars.get("outgoing_on") is not None and self.vars["outgoing_on"].get()
        usable = self.state == "running" and talk_on
        on = self.translating
        bg = T.ACCENT_SOFT if on else T.INPUT
        title_text = f"Translating to {self._target_name()}" if on else "Normal voice"
        hk = self.vars["toggle_hotkey"].get().strip() if "toggle_hotkey" in self.vars else ""
        if not talk_on:
            sub = "Turn on step 2 to use this"
        elif self.state != "running":
            sub = "Press Start first"
        else:
            sub = (f"Press {pretty_hotkey(hk)} or flip the switch" if hk else "Flip the switch") + \
                  (" to go back to normal" if on else " to translate your voice")
        for panel, title, subl, switch in self.tr_views:
            for w in (panel, title, subl):
                w.config(bg=bg)
            switch.set_bg(bg)
            switch.var.set(on)
            switch.set_enabled(usable)
            title.config(text=title_text, fg=T.TEXT if (usable or on) else T.FAINT)
            subl.config(text=sub)

    def _expect_changed(self, langs, save=True):
        self.cfg["expect_langs"] = list(langs)
        if langs:
            names = ", ".join(SHORT_NAMES[c] for c in langs)
            self.expect_hint.config(text=f"Only {names}, plus English and your language, will be detected. "
                                         "Click again to unpick.", fg=Theme.GOOD)
        else:
            self.expect_hint.config(text="Optional: pick the languages you usually hear for much better "
                                         "detection. Nothing picked = detect any language.", fg=Theme.FAINT)
        if self.engine is not None and hasattr(self.engine, "picker"):
            self.engine.picker.expected = set(langs)     # takes effect right away
        if save:
            save_settings(self.cfg)

    # ----- storage & uninstall
    @staticmethod
    def _size_text(n):
        return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{max(n, 0) / 1e6:.0f} MB"

    def _refresh_storage(self):
        def work():
            prog = folder_size(program_dir()) if program_dir() else 0
            models = folder_size(MODELS_DIR)
            mine = folder_size(DATA_DIR)
            if os.path.abspath(MODELS_DIR).startswith(os.path.abspath(DATA_DIR) + os.sep):
                mine -= models                    # don't count the models twice
            text = (f"BabelBuddy uses {self._size_text(prog + models + mine)} on this PC\n"
                    f"Program {self._size_text(prog)}  ·  AI models {self._size_text(models)}  ·  "
                    f"Your files {self._size_text(mine)}")
            self.uiq.put(("call", lambda: self.storage_label.config(text=text)))
        threading.Thread(target=work, daemon=True).start()

    def _open_storage(self):
        folder = os.path.dirname(MODELS_DIR)
        try:
            os.makedirs(folder, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(folder)
            else:
                self._log(f"Models are stored in {folder}")
        except Exception as e:
            self._log(f"Couldn't open the folder: {e}", err=True)

    def _free_space(self):
        if self.engine:
            self._log("Press Stop first, then Free up space.", err=True)
            return
        size = folder_size(MODELS_DIR)
        if size < 1e6:
            self._log("There's nothing to free up right now.")
            return
        if not messagebox.askyesno(APP_NAME, f"Delete the downloaded AI models ({self._size_text(size)})?\n\n"
                                             "Your settings and voice sample stay.\n"
                                             "The models download again the next time you press Start."):
            return
        import gc
        import shutil
        self.models.clear()                       # let go of anything loaded from those files
        gc.collect()

        def work():
            for name in os.listdir(MODELS_DIR):
                path = os.path.join(MODELS_DIR, name)
                try:
                    shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
                except Exception:
                    shutil.rmtree(path, ignore_errors=True)
            left = folder_size(MODELS_DIR)
            freed = size - left
            msg = f"Freed {self._size_text(freed)}."
            if left > 1e6:
                msg += " Some files were in use: close and reopen BabelBuddy, then try again."
            self._ui("log", msg)
            self._refresh_storage()
        threading.Thread(target=work, daemon=True).start()

    def _uninstall(self):
        unins = uninstaller_path()
        if unins:
            if messagebox.askyesno(APP_NAME, "Open the BabelBuddy uninstaller?\n\n"
                                             "BabelBuddy will close. The uninstaller asks whether to also remove "
                                             "your settings, voice sample and downloaded AI models."):
                import subprocess
                subprocess.Popen([unins], close_fds=True)
                self._quit()
            return
        messagebox.showinfo(APP_NAME, "You're running BabelBuddy from a folder (not the installer).\n\n"
                                      "To uninstall: close BabelBuddy, run Uninstall.bat in its folder, "
                                      "then delete the folder.\n\nThe folder opens now.")
        try:
            if sys.platform == "win32":
                os.startfile(APP_DIR)
        except Exception:
            pass

    # ----- accent colour
    def _hue_changed(self, hue, move=False):
        if move:
            self.hue_slider.set(hue)
        self._pending_hue = hue
        if not getattr(self, "_hue_job", None):          # at most ~25 recolours a second while dragging
            self._hue_job = self.root.after(40, self._apply_hue)

    def _apply_hue(self):
        self._hue_job = None
        hue = int(round(self._pending_hue)) % 360
        old = (Theme.ACCENT, Theme.ACCENT_HOVER, Theme.ACCENT_SOFT)
        apply_accent(hue)
        new = (Theme.ACCENT, Theme.ACCENT_HOVER, Theme.ACCENT_SOFT)
        swap = {o.lower(): n for o, n in zip(old, new)}
        style_accents(self.root)
        stack = [self.root]
        while stack:                     # every window: main, subtitles, overlay
            w = stack.pop()
            stack.extend(w.winfo_children())
            for opt in ("bg", "fg", "highlightbackground", "selectbackground", "activebackground"):
                try:
                    v = str(w.cget(opt)).lower()
                except Exception:
                    continue
                if v in swap:
                    try:
                        w.config(**{opt: swap[v]})
                    except Exception:
                        pass
            if isinstance(w, (Switch, Slider, HueSlider)):
                w._draw()
            elif isinstance(w, (FlatButton, Segmented, ChipPicker)):
                w._paint()
        self._set_state(self.state)
        self.cfg["accent_hue"] = hue
        if getattr(self, "_save_job", None):
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(600, lambda: save_settings(self.cfg))

    def _ai_voice_changed(self):
        self.cfg["ai_voice"] = AI_VOICE_LABELS[self.ai_label.get()]
        save_settings(self.cfg)

    def _update_myvoice_row(self):
        """Show only the rows that matter for the chosen voice."""
        if not hasattr(self, "myvoice_parts"):
            return
        mode = self.vars["voice_mode"].get()
        installed = myvoice_installed()
        self._show(self.addon_parts, uses_xtts(mode) and not installed)
        self._show(self.ai_parts, mode == AI_VOICE)
        self.preview_btn.set(enabled=installed)
        is_mine = mode.startswith("My voice")
        self._show(self.myvoice_parts, is_mine)
        if not is_mine:
            return
        T = Theme
        if not installed:
            self.myvoice_hint.config(text="Install the add-on above first, then record your sample.", fg=T.FAINT)
        elif not os.path.exists(MY_VOICE_WAV):
            self.myvoice_hint.config(text="Now record a 20-second sample. Read slowly and naturally.",
                                     fg=T.WARN)
        else:
            self.myvoice_hint.config(text="✓ Voice sample saved. Record again any time to redo it.",
                                     fg=T.GOOD)

    # ----- actions
    def _collect(self):
        for k, v in self.vars.items():
            self.cfg[k] = v.get()
        save_settings(self.cfg)

    def _xtts_ready(self):
        """AI voices and My voice need the add-on and the model's license accepted."""
        if not myvoice_installed():
            self._log("AI voices and My voice need the add-on. Install it in step 2, "
                      "or switch Voice to Fast voice.", err=True)
            return False
        if not self.cfg.get("xtts_tos_agreed"):
            ok = messagebox.askyesno(
                APP_NAME,
                "AI voices and My voice use the XTTS-v2 voice model by Coqui.\n\n"
                "It is licensed under the Coqui Public Model License, which allows\n"
                "NON-COMMERCIAL use only (personal use with friends is fine).\n"
                "Full text: https://coqui.ai/cpml\n\n"
                "Do you agree to these terms?")
            if not ok:
                self._log("The voice model's license wasn't accepted. Switch Voice to Fast voice to continue.",
                          err=True)
                return False
            self.cfg["xtts_tos_agreed"] = True
            save_settings(self.cfg)
        return True

    def _preview_voice(self):
        """Play a short sample of the chosen AI voice on your own speakers/headset."""
        if not self._xtts_ready():
            return
        speaker = AI_VOICE_LABELS[self.ai_label.get()]
        first = speaker.split()[0]
        code = TARGETS.get(self.vars["target"].get(), "auto")
        if code == "auto" or code not in XTTS_LANGS:
            code = "en"
        samples = {"en": f"Hi, I'm {first}. This is how I'll sound when I talk for you.",
                   "es": f"Hola, soy {first}. Así sonaré cuando hable por ti.",
                   "pt": f"Oi, eu sou {first}. É assim que vou soar quando falar por você.",
                   "fr": f"Salut, je suis {first}. Voici comment je vais parler pour toi.",
                   "de": f"Hallo, ich bin {first}. So klinge ich, wenn ich für dich spreche.",
                   "it": f"Ciao, sono {first}. Ecco come suonerò quando parlo per te."}
        text = samples.get(code)
        if text is None:
            code, text = "en", samples["en"]
        self.preview_btn.set(text="Loading…", enabled=False)
        self._log(f"Previewing {first}… (the first time, the voice model takes a minute to load)")

        def work():
            com_init()
            quiet_soundcard()
            try:
                xtts = get_xtts(self.models, lambda m: self._ui("log", m))
                audio, sr = xtts.speak(text, code, speaker=speaker)
                peak = float(np.max(np.abs(audio))) or 1.0
                vol = int(self.cfg.get("voice_volume", 60)) / 100.0
                find_speaker(DEFAULT_DEVICE).play(audio * (0.9 / peak) * vol, samplerate=sr)
            except Exception as e:
                self._ui("log", f"ERROR: preview failed: {e}")
            self.uiq.put(("call", lambda: self.preview_btn.set(text="Preview", enabled=True)))

        threading.Thread(target=work, daemon=True).start()

    def _start_or_stop(self):
        if self.engine:
            self._stop()
        else:
            self._start()

    def _start(self):
        self._collect()
        if not (self.cfg["incoming_on"] or self.cfg["outgoing_on"]):
            self._log("Both steps are turned off. Turn on step 1 or 2.", err=True)
            return
        if self.cfg["outgoing_on"] and uses_xtts(self.cfg["voice_mode"]) and not self._xtts_ready():
            return
        self._register_hotkey()
        self.engine = Engine(dict(self.cfg), self.models, self._ui)
        self.engine.mic_muted = True      # start in Normal voice; toggle to translate
        self.translating = False
        self._set_state("loading")
        self._show_toggle()
        self._log("Starting… the first time this downloads the speech models (a few minutes).")
        self.my_lang_note.config(text="Subtitles come out in this language, and you talk in it.", fg=Theme.FAINT)
        self._show_tab("live")          # everything you need while playing is on the Live tab
        self.engine.start()

    def _stop(self):
        if self.translating:
            self._set_translating(False)
        if self.engine:
            self.engine.stop()
            self.engine = None
        self._set_state("stopped")

    # ----- optional "My voice" add-on (big download, so not part of the installer)
    def _refresh_addon_button(self):
        if myvoice_installed():
            self.addon_btn.set(text="✓ Add-on installed", enabled=False)
        else:
            self.addon_btn.set(text="Install add-on", enabled=True)
        self._update_myvoice_row()

    def _install_myvoice(self):
        """BabelBuddy closes, the add-on installs in its own window, then BabelBuddy reopens.

        (Installing while BabelBuddy runs can fail on Windows, because files that are
        in use can't be replaced.)
        """
        if myvoice_installed():
            return
        if not messagebox.askyesno(
                APP_NAME,
                "Install the voice add-on? (Needed for AI voices and My voice.)\n\n"
                "- About 3-4 GB, takes 5-20 minutes\n"
                "- Works best with an NVIDIA graphics card\n\n"
                "BabelBuddy will close, install it in a separate window,\n"
                "and open again by itself when it's done."):
            return
        import subprocess
        import tempfile
        here = os.path.dirname(sys.executable)
        py = os.path.join(here, "python.exe") if os.path.exists(os.path.join(here, "python.exe")) else sys.executable
        pyw = os.path.join(here, "pythonw.exe") if os.path.exists(os.path.join(here, "pythonw.exe")) else py
        script = os.path.join(tempfile.gettempdir(), "babelbuddy_addon_install.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(ADDON_INSTALLER.format(pid=os.getpid(), py=py, pyw=pyw, app=os.path.abspath(__file__)))
        flags = 0x00000010 if sys.platform == "win32" else 0        # CREATE_NEW_CONSOLE
        subprocess.Popen([py, script], creationflags=flags, close_fds=True)
        self._quit()

    # ----- Normal voice <-> Translated voice
    def _register_hotkey(self):
        if self.hotkey:
            self.hotkey.close()
            self.hotkey = None
        spec = self.vars["toggle_hotkey"].get().strip()
        self._show_key()
        if not spec:
            return

        def status(ok, msg):
            self.uiq.put(("call", lambda: self._show_key(error=None if ok else msg)))
        # the hotkey fires on its own thread; hop back to the Tk thread
        self.hotkey = GlobalHotkey(spec, lambda: self.uiq.put(("call", self._toggle_translate)),
                                   lambda m: self.uiq.put(("log", m)), on_status=status)

    # ----- the "press your keys" recorder
    def _show_key(self, error=None, live=None):
        if not hasattr(self, "key_chip"):
            return
        T = Theme
        spec = self.vars["toggle_hotkey"].get().strip()
        if self.capturing:
            self.key_chip.config(text=live or "Press your keys…", bg=T.ACCENT_SOFT, fg=T.TEXT)
            self.key_change.set(text="Cancel", command=self._cancel_capture)
            self.key_hint.config(text=error or "Hold Ctrl and/or Alt, then press a key. F-keys work on their own. "
                                               "Esc cancels.", fg=T.WARN if error else T.MUTED)
            return
        self.key_chip.config(text=pretty_hotkey(spec), bg=T.INPUT, fg=T.TEXT if spec else T.FAINT)
        self.key_change.set(text="Change", command=self._capture_key)
        if error:
            self.key_hint.config(text=error, fg=T.WARN)
        elif spec:
            self.key_hint.config(text="Works even while your game is focused.", fg=T.FAINT)
        else:
            self.key_hint.config(text="No key set. Use the switch above, or click Change.", fg=T.FAINT)
        self._update_translate_panel()

    def _capture_key(self):
        if self.capturing:
            return
        self.capturing, self.held = True, set()
        if self.hotkey:                       # so pressing the current combo doesn't flip your voice
            self.hotkey.close()
            self.hotkey = None
        self.root.focus_force()
        self.root.bind("<KeyPress>", self._key_down, add=False)
        self.root.bind("<KeyRelease>", self._key_up, add=False)
        self._show_key()

    def _stop_capture(self):
        self.capturing = False
        self.root.unbind("<KeyPress>")
        self.root.unbind("<KeyRelease>")

    def _cancel_capture(self):
        self._stop_capture()
        self._register_hotkey()

    def _key_down(self, e):
        if e.keysym == "Escape":
            self._cancel_capture()
            return "break"
        on_windows = sys.platform == "win32"
        mod = _TK_MODIFIERS.get(e.keysym) or (_VK_MODIFIERS.get(e.keycode) if on_windows else None)
        if mod:
            self.held.add(mod)
            live = " + ".join(pretty_hotkey(m) for m in _MOD_ORDER if m in self.held) + " + …"
            self._show_key(live=live)
            return "break"
        # on Windows, Tk's keycode IS the Windows key code, so the hotkey matches exactly what was pressed
        key = (vk_key_name(e.keycode) if on_windows else None) or tk_key_name(e.keysym)
        if key is None:
            self._show_key(error=f"That key can't be used. Try a letter, number or F-key.")
            return "break"
        try:
            spec, problem = make_hotkey(self.held, key)
        except ValueError as err:
            spec, problem = None, str(err)
        if problem:
            self._show_key(error=problem)
            return "break"
        self._stop_capture()
        self.vars["toggle_hotkey"].set(spec)
        self.cfg["toggle_hotkey"] = spec
        save_settings(self.cfg)
        self._log(f"Switch key set to {pretty_hotkey(spec)}.")
        self._register_hotkey()
        return "break"

    def _key_up(self, e):
        mod = _TK_MODIFIERS.get(e.keysym) or (_VK_MODIFIERS.get(e.keycode) if sys.platform == "win32" else None)
        if mod:
            self.held.discard(mod)
        return "break"

    def _clear_key(self):
        if self.capturing:
            self._stop_capture()
        self.vars["toggle_hotkey"].set("")
        self.cfg["toggle_hotkey"] = ""
        save_settings(self.cfg)
        self._register_hotkey()

    def _show_toggle(self):
        self.subs.set_toggle(self.translating, self._toggle_translate)
        self.root.title(f"{APP_NAME} · Translating" if self.translating else APP_NAME)
        self._set_state(self.state)

    def _set_translating(self, on, quiet=False):
        self.translating = on
        if self.engine:
            self.engine.mic_muted = not on
        self._show_toggle()
        app = self.cfg.get("mute_app", "")

        def work():
            com_init()
            try:
                n = set_app_muted(app, on)
                if app and not n and not quiet:
                    self._ui("log", f"Couldn't find '{app}' playing audio, so it wasn't muted.")
            except Exception as e:
                if not quiet:
                    self._ui("log", f"Couldn't mute {app}: {e}")

        if app:
            t = threading.Thread(target=work, daemon=True)
            t.start()
            if quiet:
                t.join(2)   # when closing, make sure the muted app gets unmuted first
        if not quiet:
            self._log("Translating your voice." if on else "Back to your normal voice.")

    def _toggle_translate(self):
        if not self.engine or self.state != "running" or not self.cfg["outgoing_on"]:
            self._log("Press Start (with step 2 on) first, then switch voices.")
            return
        self._set_translating(not self.translating)

    def _volume_changed(self, value):
        pct = int(float(value))
        self.vars["voice_volume"].set(pct)
        self.vol_label.config(text=f"{pct}%")
        if self.engine:
            self.engine.volume = pct / 100.0   # takes effect on the next sentence

    def _apply_sub_mode(self):
        mode = self.vars["subtitle_mode"].get() if "subtitle_mode" in self.vars else self.cfg["subtitle_mode"]
        if not hasattr(self, "subs"):
            return
        self.overlay.enabled = mode == SUB_MODES[1]
        if mode == SUB_MODES[0]:
            self.subs.show()
        else:
            self.subs.hide()
        self._apply_language_texts()

    # ----- tabs
    def _show_tab(self, name):
        self.tab_var.set(name)
        if name == "live":
            self.setup_tab.pack_forget()
            self.live_tab.pack(fill="both", expand=True)
        else:
            self.live_tab.pack_forget()
            self.setup_tab.pack(fill="both", expand=True)

    def _pop_out(self):
        self.vars["subtitle_mode"].set(SUB_MODES[0])
        self.cfg["subtitle_mode"] = SUB_MODES[0]
        save_settings(self.cfg)
        self._apply_sub_mode()
        self.subs.win.lift()

    def _zoom_subs(self, d):
        self.cfg["subs_font"] = max(10, min(60, int(self.cfg.get("subs_font", 20)) + d))
        for view in (self.subs.view, self.live_view):
            view.apply_font()

    # ----- your language
    def _my_lang_changed(self):
        code = next(c for c, n in ALL_LANGS if n == self.my_lang_label.get())
        self.cfg["my_lang"] = code
        save_settings(self.cfg)
        self._apply_language_texts()
        if self.engine:
            self.my_lang_note.config(text="Applies the next time you press Start.", fg=Theme.WARN)

    def _apply_language_texts(self):
        """Every label that mentions your language."""
        if not hasattr(self, "card_subs"):
            return
        own = LANG_NAMES[self.cfg.get("my_lang", "en")]
        self.card_subs[1].config(text=f"{own} subtitles when people speak any other language")
        self.card_subs[2].config(text=f"They hear your {own} in another language")
        self.show_own_label.config(text=f"Also show {own} speech (written out)")
        self.read_label.config(text=f"Also say subtitles out loud in {own}")
        self.my_lang_note.config(text="Subtitles come out in this language, and you talk in it.",
                                 fg=Theme.FAINT)
        mode = self.vars["subtitle_mode"].get() if "subtitle_mode" in self.vars else SUB_MODES[0]
        live_hint = (f"Subtitles appear here when someone speaks a language other than {own}."
                     if mode != SUB_MODES[2] else "Subtitles are off. Turn them on in Setup, step 1.")
        if hasattr(self, "live_view"):
            self.live_view.set_placeholder(live_hint)
        if hasattr(self, "subs"):
            self.subs.view.set_placeholder(f"Subtitles appear here when someone speaks a language other "
                                           f"than {own}.\nDrag this window to your second monitor.")

    def _record_voice(self):
        T = Theme
        if getattr(self, "_recording", False):
            return
        self._recording = True
        self._collect()
        win = tk.Toplevel(self.root)
        win.protocol("WM_DELETE_WINDOW", lambda: None)     # it closes by itself when done
        win.title("Record your voice")
        win.configure(bg=T.BG, padx=24, pady=20)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        tk.Label(win, text="Read this out loud", bg=T.BG, fg=T.TEXT, font=(T.FONT, 14, "bold"),
                 anchor="w").pack(fill="x")
        tk.Label(win, text="Slowly and naturally, like you're talking to friends. A quiet room helps. "
                           "You can also read it in your own language.",
                 bg=T.BG, fg=T.MUTED, font=(T.FONT, 9), anchor="w").pack(fill="x", pady=(2, 12))
        tk.Label(win, text=VOICE_SCRIPT, wraplength=520, justify="left", bg=T.CARD, fg=T.TEXT,
                 font=(T.FONT, 12), padx=16, pady=14).pack(fill="x")
        status = tk.Label(win, text="Get ready… 3", bg=T.BG, fg=T.WARN, font=(T.FONT, 13, "bold"))
        status.pack(pady=(14, 0))
        dark_titlebar(win)

        def countdown(n):
            try:
                if n > 0:
                    status.config(text=f"●  Recording… {n}s left", fg=T.ACCENT)
                    win.after(1000, countdown, n - 1)
                else:
                    status.config(text="Saving…", fg=T.MUTED)
            except Exception:
                pass

        def work():
            com_init()
            quiet_soundcard()
            try:
                for n in (3, 2, 1):
                    self.uiq.put(("call", lambda n=n: status.config(text=f"Get ready… {n}")))
                    time.sleep(1)
                self.uiq.put(("call", lambda: countdown(20)))
                mic = find_mic(self.cfg["mic"])
                audio = to_mono(mic.record(samplerate=22050, numframes=22050 * 20))
                peak = float(np.max(np.abs(audio))) or 1.0
                pcm = (np.clip(audio / peak * 0.9, -1, 1) * 32767).astype(np.int16)
                with wave.open(MY_VOICE_WAV, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(22050)
                    wf.writeframes(pcm.tobytes())
                self._ui("log", "Saved your voice sample. 'My voice' will use it.")
            except Exception as e:
                self._ui("log", f"ERROR: recording failed: {e}")
            def done():
                self._recording = False
                try:
                    win.destroy()
                except Exception:
                    pass
                self._update_myvoice_row()
            self.uiq.put(("call", done))

        threading.Thread(target=work, daemon=True).start()

    # ----- UI plumbing (worker threads -> Tk thread)
    def _ui(self, kind, payload):
        self.uiq.put((kind, payload))

    def _pump(self):
        try:
            for _ in range(200):                       # handle a batch, then let the window breathe
                try:
                    kind, payload = self.uiq.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._handle(kind, payload)
                except Exception as e:                 # one bad message must never stop the updates
                    import traceback
                    traceback.print_exc()
                    try:
                        self._log(f"ERROR (display): {e}", err=True)
                    except Exception:
                        pass
        finally:
            self.root.after(100, self._pump)

    def _handle(self, kind, payload):
        if kind == "log":
            self._log(payload, err=str(payload).startswith(("ERROR", "Couldn't")))
        elif kind == "sub":
            self._log(payload)
            if self.vars["subtitle_mode"].get() != SUB_MODES[2]:      # not "Off"
                self.overlay.add(payload)
                tag = next((c for c, f in FLAGS.items() if payload.startswith(f"[{f}]")), "other")
                self.subs.add(payload, tag)
                self.live_view.add(payload, tag)
            self._update_translate_panel()      # "Auto" follows the last language heard
        elif kind == "me":
            en, said, lang = payload
            self._log(f"You: {en}\n   → [{FLAGS[lang]}] {said}")
            if self.vars["subtitle_mode"].get() != SUB_MODES[2]:
                self.subs.add(f"You → [{FLAGS[lang]}] {said}", "me")
                self.live_view.add(f"You → [{FLAGS[lang]}] {said}", "me")
        elif kind == "status":
            what, who = payload
            if who is not self.engine:
                return                           # message from an older, already-stopped session
            if what == "running":
                self._set_state("running")
            else:
                if self.translating:
                    self._set_translating(False)
                self.engine = None
                self._set_state("stopped")
        elif kind == "call":
            payload()

    def _tk_error(self, exc, val, tb):
        import traceback
        traceback.print_exception(exc, val, tb)
        try:
            self._log(f"ERROR: {val}  (details in babelbuddy.log)", err=True)
        except Exception:
            pass

    def _log(self, msg, err=False):
        if not hasattr(self, "logbox"):
            return
        if hasattr(self, "live_status") and not msg.startswith(("[", "You:")):
            self.live_status.config(text=msg.splitlines()[0][:140], fg=Theme.WARN if err else Theme.FAINT)
        self.logbox.config(state="normal")
        self.logbox.insert("end", time.strftime("%H:%M:%S  ") + msg + "\n", "err" if err else ())
        self.logbox.see("end")
        self.logbox.config(state="disabled")
        try:
            print(msg)
        except Exception:
            pass

    def _quit(self):
        if self.translating:
            self._set_translating(False, quiet=True)   # never leave the other app muted
        if self.hotkey:
            self.hotkey.close()
        geo = self.subs.geometry()
        if geo:
            self.cfg["subs_geometry"] = geo
        self._collect()
        if self.engine:
            self.engine.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def already_running():
    """True if another BabelBuddy is open (two would fight over the mic and the hotkey)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        global _INSTANCE_MUTEX
        _INSTANCE_MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\BabelBuddySingleInstance")
        return ctypes.windll.kernel32.GetLastError() == 183          # ERROR_ALREADY_EXISTS
    except Exception:
        return False


def lower_priority():
    """Let games always go first: BabelBuddy runs at 'below normal' priority, so Windows
    hands it CPU time only when the game doesn't need it."""
    try:
        import psutil
        proc = psutil.Process()
        if sys.platform == "win32":
            proc.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
            try:
                proc.ionice(psutil.IOPRIO_LOW)
            except Exception:
                pass
        else:
            proc.nice(5)
    except Exception:
        pass


def main():
    lower_priority()
    if tk is None:
        print("Tkinter is missing - install Python from python.org (it includes it).")
        sys.exit(1)
    if already_running():
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(APP_NAME, "BabelBuddy is already open.\nLook for it on your taskbar.")
        sys.exit(0)
    try:
        App().run()
    except Exception:
        import traceback
        traceback.print_exc()
        try:
            sys.stderr.flush()
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(APP_NAME, "BabelBuddy hit an error and has to close.\n\n"
                                           f"Details were saved to:\n{LOG_PATH}\n\n"
                                           "Please attach that file when you report the problem\n"
                                           "(Issues tab on the BabelBuddy GitHub page).")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
