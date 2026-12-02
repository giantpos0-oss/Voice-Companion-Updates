"""Local ReadSpeaker speech synthesis via the bundled engine DLLs.

The ReadSpeaker addon ships native Windows DLLs (vt_eng.dll for English, etc.)
that synthesize text to 22050 Hz signed 16-bit mono PCM. Each voice is a data
folder under the payload directory, selected by a speaker ID inside the DLL.

This module exposes the same (text, rate) → PCM bytes interface that eSpeak and
the AI voice use, so companion.py can wrap it in AISpeech unchanged.
"""
import ctypes
import os
import json
import sys
import threading
from ctypes import c_char_p, c_void_p, c_short, c_int, c_uint, c_longlong, POINTER, byref, create_string_buffer
from pathlib import Path
from audio_resample import PCM16Resampler


# ---------------------------------------------------------------------------
# Directory layout: the ReadSpeaker runtime lives in a 'readspeaker' folder
# beside the application executable (or beside this .py file in development).
# ---------------------------------------------------------------------------

def _app_dir():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent


def runtime_dir():
    """The folder that holds engines/ and payload/ for ReadSpeaker."""
    candidates = [
        _app_dir() / 'readspeaker',
        Path(os.getenv('LOCALAPPDATA', '')) / 'Programs' / 'Voice Companion' / 'readspeaker',
    ]
    for p in candidates:
        if (p / 'engines').is_dir() and (p / 'payload').is_dir():
            return p
    return None


# ---------------------------------------------------------------------------
# Voice catalog: the voices_db.json lists every known voice with its metadata.
# Only voices whose data folder exists on disk are usable.
# ---------------------------------------------------------------------------

_voices_db = None
_runtime = None


def _load_db():
    global _voices_db, _runtime
    _runtime = runtime_dir()
    if _runtime is None:
        _voices_db = {}
        return
    db_path = _runtime / 'voices_db.json'
    if db_path.is_file():
        try:
            _voices_db = json.loads(db_path.read_text(encoding='utf-8'))
            return
        except Exception:
            pass
    _voices_db = {}


def _ensure_db():
    if _voices_db is None:
        _load_db()


def available():
    """True when the ReadSpeaker runtime is installed and at least one voice is usable."""
    _ensure_db()
    return _runtime is not None and bool(installed_voices())


def installed_voices():
    """Return a list of (display_name, voice_key) for voices whose data is on disk."""
    _ensure_db()
    if not _runtime:
        return []
    payload = _runtime / 'payload'
    result = []
    for key, meta in sorted(_voices_db.items(), key=lambda kv: kv[0]):
        folder = payload / meta.get('folderName', f'data-{key}') / 'G22'
        if folder.is_dir() and (folder / 'w.bin').is_file():
            result.append((meta.get('displayName', key), key))
    return result


def voice_meta(voice_key):
    """Return the metadata dict for a voice key, or None."""
    _ensure_db()
    return _voices_db.get(voice_key)


# Public list for the voice picker — same shape as espeak_speech.VOICES.
# Populated lazily; call refresh_voices() after installing or removing voices.
VOICES = []        # [(display_name, voice_key), ...]
ALL_VOICES = []    # same — ReadSpeaker has no "all variants" distinction


def refresh_voices():
    global VOICES, ALL_VOICES
    _load_db()
    VOICES[:] = installed_voices()
    ALL_VOICES[:] = VOICES[:]


# ---------------------------------------------------------------------------
# Engine wrapper: load a DLL, initialize a speaker, synthesize to PCM buffer.
# ---------------------------------------------------------------------------

class _Engine:
    """Wraps one language DLL (e.g. vt_eng.dll) and its loaded speakers."""

    def __init__(self, dll_path, lang_code):
        self.lang = lang_code.upper()
        self.vt = ctypes.CDLL(str(dll_path))
        self.lock = threading.Lock()
        self.loaded = set()

        # Bind the per-language C functions.
        def _bind(prefix, argtypes, restype):
            name = f'{prefix}_{self.lang}'
            fn = getattr(self.vt, name, None)
            if fn is not None:
                fn.argtypes = argtypes
                fn.restype = restype
            return fn

        self.fn_free = _bind('VT_SetVerificationFree', [c_uint], None)
        self.fn_load = _bind('VT_LOADTTS', [c_void_p, c_uint, c_char_p, c_void_p], c_short)
        self.fn_ttb = _bind('VT_TextToBuffer',
                            [c_int, c_char_p, c_void_p, POINTER(c_uint),
                             c_uint, c_uint, c_uint, c_int, c_int,
                             c_int, c_int, c_uint, c_uint], c_longlong)
        self.fn_psv = _bind('VT_SetPitchSpeedVolumePause', [c_int, c_int, c_int, c_int, c_uint], c_short)
        self.fn_flp = _bind('VT_SetFirstLastPause', [c_int, c_int], c_int)
        self.fn_stress = _bind('VT_SetStressPrediction', [c_short], None)
        self.fn_break = _bind('VT_SetStatusOfVoiceSpecificBreak', [c_uint, c_uint], c_longlong)
        self.fn_noeng = _bind('VT_SetNoEngPrediction', [c_int], None)
        self.fn_unload = _bind('VT_UNLOADTTS', [c_uint], None)

    def load_speaker(self, speaker_id, payload_path):
        with self.lock:
            if speaker_id in self.loaded:
                return
            path_bytes = payload_path.encode('utf-8')
            if self.fn_free:
                self.fn_free(speaker_id)
            if self.fn_load:
                self.fn_load(None, speaker_id, path_bytes, None)
            if self.fn_free:
                self.fn_free(speaker_id)
            # Post-load configuration that the NVDA driver applies.
            if self.fn_stress:
                try:
                    self.fn_stress(1)
                except Exception:
                    pass
            if self.fn_break:
                try:
                    self.fn_break(0, 1)
                except Exception:
                    pass
            if self.fn_noeng:
                try:
                    self.fn_noeng(0)
                except Exception:
                    pass
            if self.fn_flp:
                try:
                    self.fn_flp(0, 0)
                except Exception:
                    pass
            self.loaded.add(speaker_id)

    def set_params(self, pitch, speed, volume, speaker_id):
        with self.lock:
            if self.fn_free:
                self.fn_free(speaker_id)
            if self.fn_psv:
                self.fn_psv(pitch, speed, volume, 0, speaker_id)
            if self.fn_flp:
                self.fn_flp(0, 0)

    def synthesize(self, text_bytes, speaker_id):
        """Synthesize text_bytes and return all PCM audio as a single bytes object."""
        if not self.fn_ttb or not text_bytes:
            return b''
        buf = create_string_buffer(65536)
        out_len = c_uint(0)
        chunks = bytearray()

        with self.lock:
            if self.fn_free:
                try:
                    self.fn_free(speaker_id)
                except Exception:
                    pass

            # First call: provide text.
            res = self.fn_ttb(0, text_bytes, buf, byref(out_len),
                              0, 0, speaker_id, -1, -1, -1, -1, 0, 0)
            if out_len.value > 0:
                chunks.extend(buf.raw[:out_len.value])

            # Continuation calls: drain remaining audio.
            while res == 0 and out_len.value > 0:
                res = self.fn_ttb(0, None, buf, byref(out_len),
                                  1, 0, speaker_id, -1, -1, -1, -1, 0, 0)
                if out_len.value > 0:
                    chunks.extend(buf.raw[:out_len.value])

        return bytes(chunks)

    def unload(self):
        with self.lock:
            if self.fn_unload:
                for s in list(self.loaded):
                    try:
                        self.fn_unload(s)
                    except Exception:
                        pass
            self.loaded.clear()


# Global engine cache: one DLL instance per language code.
_engines = {}
_engines_lock = threading.Lock()


def _get_engine(dll_name, lang_code, speaker_id, payload_path):
    """Return an _Engine with the given speaker loaded and ready."""
    key = lang_code.upper()
    with _engines_lock:
        if key not in _engines:
            dll_path = _runtime / 'engines' / dll_name
            if not dll_path.is_file():
                raise FileNotFoundError(f'ReadSpeaker engine {dll_name} not found')
            _engines[key] = _Engine(str(dll_path), key)
    engine = _engines[key]
    engine.load_speaker(speaker_id, payload_path)
    return engine


def _unload_all():
    with _engines_lock:
        for eng in _engines.values():
            eng.unload()
        _engines.clear()


# ---------------------------------------------------------------------------
# Public synthesize() function — same contract as espeak_speech.synthesize().
# Returns raw signed 16-bit mono PCM at 24000 Hz (the app's standard rate).
# ---------------------------------------------------------------------------

# ReadSpeaker engine output rate.
_ENGINE_RATE = 22050
_resampler = PCM16Resampler(_ENGINE_RATE, 24000)


def synthesize(text, rate=0, voice='Julie', pitch=0):
    """Synthesize *text* and return 24 kHz signed 16-bit mono PCM bytes.

    *rate*  — integer -10..10, the app's speech-rate setting.
    *voice* — a voice key from VOICES (e.g. 'Julie', 'Sophie', 'Paul').
    *pitch* — integer -10..10, the app's pitch setting.
    """
    _ensure_db()
    if _runtime is None:
        raise OSError('ReadSpeaker runtime is not installed')

    meta = _voices_db.get(voice)
    if meta is None:
        raise ValueError(f'ReadSpeaker voice {voice!r} not found')

    dll_name = meta['dllName']
    lang_code = meta['langCode']
    speaker_id = meta['speakerId']
    encoding = meta.get('encoding', 'cp1252')

    payload_path = str(_runtime / 'payload').replace('\\', '/') + '/'

    engine = _get_engine(dll_name, lang_code, speaker_id, payload_path)

    # Map the app's -10..10 rate to the engine's speed (50..400).
    if rate <= 0:
        speed = int(100 + rate * 5)       # -10→50, 0→100
    else:
        speed = int(100 + rate * 30)       # 0→100, 10→400
    speed = max(50, min(400, speed))

    # Map the app's -10..10 pitch to the engine's pitch (50..200).
    engine_pitch = max(50, min(200, 100 + int(pitch * 10)))

    engine.set_params(engine_pitch, speed, 100, speaker_id)

    # Encode text to the voice's native codepage.
    try:
        text_bytes = text.encode(encoding, errors='replace')
    except LookupError:
        text_bytes = text.encode('cp1252', errors='replace')

    pcm = engine.synthesize(text_bytes, speaker_id)
    if not pcm:
        raise ValueError('ReadSpeaker returned no audio')

    # Resample from 22050 Hz to 24000 Hz to match the app's player.
    _resampler.reset()
    return _resampler.convert(pcm)


def executable():
    """Return the runtime directory Path if the engine is usable, else None.

    Named 'executable' to match espeak_speech.executable() — companion.py uses
    the truthiness of this return value to decide whether the engine is available.
    """
    _ensure_db()
    if _runtime and installed_voices():
        return _runtime
    return None
