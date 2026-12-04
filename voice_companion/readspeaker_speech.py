"""ReadSpeaker voices from the bundled NVDA addon engine DLLs.

The engine files (vt_eng.dll and voice data) live in the 'readspeaker' folder of
Companion's data folder or the app folder. No license is needed: the DLLs and
voice data are extracted from the .nvda-addon package.

Speech comes back as 22050 Hz 16-bit mono PCM, then is resampled to 24 kHz.
The interface (available_voices, synthesize with pieces=True, voice codes starting
with 'readspeaker:') matches what companion.py expects.
"""
import ctypes
import json
import os
import threading
from ctypes import c_char_p, c_void_p, c_short, c_int, c_uint, c_longlong, POINTER, byref, create_string_buffer
from pathlib import Path

from audio_resample import PCM16Resampler

PREFIX = 'readspeaker:'
FOLDER_NAME = 'readspeaker'
OUTPUT_RATE = 24000
ENGINE_RATE = 22050
QUIET = 150            # samples quieter than this count as silence
KEEP_END_MS = 30
PIECE_SAMPLES = 1200   # pieces of at least this many samples go to the speaker
SHORT_PHRASE = 40
REMEMBERED = 400


# Pronunciation fixes: words that the engine says wrong get phoneme markup.
PRONUNCIATIONS = {
    'list': 'l ih 1 s t', 'lists': 'l ih 1 s t s', 'listed': 'l ih 1 s t ih d', 'listing': 'l ih 1 s t ih ng',
    'shut': 'sh ah 1 t', 'shuts': 'sh ah 1 t s',
    'for': 'f ao 1 r',
}
_WORD = None


def prepare(text, markup):
    """Apply pronunciation fixes when the engine reads markup."""
    global _WORD
    text = str(text)
    if not markup or not markup.get('tags'):
        return text
    import re
    if _WORD is None:
        _WORD = re.compile(r"\b(" + '|'.join(sorted(PRONUNCIATIONS, key=len, reverse=True)) + r")\b(?!')", re.I)
    if not _WORD.search(text):
        return text
    if markup.get('entities'):
        text = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    elif any(mark in text for mark in '&<>'):
        return text
    return _WORD.sub(lambda m: '<vtml_phoneme alphabet="x-sapi" ph="%s">%s</vtml_phoneme>' % (PRONUNCIATIONS[m.group(1).lower()], m.group(1)), text)


class ReadSpeakerError(Exception):
    """A ReadSpeaker failure."""


def data_folder():
    return Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / 'VoiceCompanion' / FOLDER_NAME


def _app_folder():
    import sys
    base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent
    return base / FOLDER_NAME


def sdk_folder(folder=None):
    """The folder with engines/ and payload/, or None."""
    for place in (os.getenv('VC_READSPEAKER'), folder, data_folder(), _app_folder()):
        if not place:
            continue
        place = Path(place)
        if (place / 'engines').is_dir() and (place / 'payload').is_dir():
            return place
    return None


def speed_percent(rate):
    """Companion's rate (-10 to 10) as engine speed (50 to 400 percent)."""
    rate = max(-10, min(10, int(rate or 0)))
    if rate >= 0:
        return max(50, min(400, round(100 * 3 ** (rate / 10))))
    return max(50, round(100 * 2 ** (rate / 10)))


def pitch_percent(pitch):
    """Companion's pitch steps as engine pitch (50 to 200 percent)."""
    return max(50, min(200, 100 + int(pitch or 0) * 5))


def voice_code(speaker, kind='g22'):
    return PREFIX + speaker.lower() + ':' + kind


def split_code(code):
    if not str(code).startswith(PREFIX):
        raise ValueError('Not a ReadSpeaker voice')
    speaker, _, kind = str(code)[len(PREFIX):].partition(':')
    return speaker, kind


class Engine:
    """Wraps the per-language engine DLLs (vt_eng.dll etc.) and voice data."""

    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else sdk_folder()
        if self.folder is None:
            raise ReadSpeakerError('ReadSpeaker is not set up on this computer.')
        self.engines_path = self.folder / 'engines'
        self.payload_path = str(self.folder / 'payload').replace('\\', '/') + '/'
        self.db_path = self.folder / 'voices_db.json'
        self.lock = threading.Lock()
        self._dlls = {}           # lang_code -> loaded DLL + functions
        self._loaded_speakers = {}  # (lang_code, speaker_id) -> True
        self._voice_db = {}
        self._voice_list = []
        self.markup = None
        from collections import OrderedDict
        self.recent = OrderedDict()
        self._load_db()

    def _load_db(self):
        if self.db_path.is_file():
            try:
                self._voice_db = json.loads(self.db_path.read_text(encoding='utf-8'))
            except Exception:
                pass

    def _get_dll(self, dll_name, lang_code):
        """Load a DLL and bind its functions."""
        key = lang_code.upper()
        if key in self._dlls:
            return self._dlls[key]
        dll_path = self.engines_path / dll_name
        if not dll_path.is_file():
            raise ReadSpeakerError('Engine ' + dll_name + ' not found.')
        vt = ctypes.CDLL(str(dll_path))

        def bind(prefix, argtypes, restype):
            name = prefix + '_' + key
            fn = getattr(vt, name, None)
            if fn is not None:
                fn.argtypes = argtypes
                fn.restype = restype
            return fn

        fns = {
            'free': bind('VT_SetVerificationFree', [c_uint], None),
            'load': bind('VT_LOADTTS', [c_void_p, c_uint, c_char_p, c_void_p], c_short),
            'ttb': bind('VT_TextToBuffer', [c_int, c_char_p, c_void_p, POINTER(c_uint),
                        c_uint, c_uint, c_uint, c_int, c_int, c_int, c_int, c_uint, c_uint], c_longlong),
            'psv': bind('VT_SetPitchSpeedVolumePause', [c_int, c_int, c_int, c_int, c_uint], c_short),
            'flp': bind('VT_SetFirstLastPause', [c_int, c_int], c_int),
            'stress': bind('VT_SetStressPrediction', [c_short], None),
            'break_': bind('VT_SetStatusOfVoiceSpecificBreak', [c_uint, c_uint], c_longlong),
            'noeng': bind('VT_SetNoEngPrediction', [c_int], None),
            'unload': bind('VT_UNLOADTTS', [c_uint], None),
        }
        self._dlls[key] = fns
        return fns

    def _ensure_speaker(self, dll_name, lang_code, speaker_id):
        key = (lang_code.upper(), speaker_id)
        if key in self._loaded_speakers:
            return
        fns = self._get_dll(dll_name, lang_code)
        path_bytes = self.payload_path.encode('utf-8')
        if fns['free']:
            fns['free'](speaker_id)
        if fns['load']:
            fns['load'](None, speaker_id, path_bytes, None)
        if fns['free']:
            fns['free'](speaker_id)
        for fn_name in ('stress', 'break_', 'noeng', 'flp'):
            fn = fns.get(fn_name)
            if fn:
                try:
                    if fn_name == 'stress':
                        fn(1)
                    elif fn_name == 'break_':
                        fn(0, 1)
                    elif fn_name == 'noeng':
                        fn(0)
                    elif fn_name == 'flp':
                        fn(0, 0)
                except Exception:
                    pass
        self._loaded_speakers[key] = True

    def voices(self):
        """Installed voices: [(display name, code, sampling rate)]."""
        if self._voice_list:
            return self._voice_list
        payload = self.folder / 'payload'
        # Build into a local list and assign once, so two threads calling this
        # at the same time cannot half-fill the shared list or double it up.
        found = []
        for name, meta in sorted(self._voice_db.items()):
            if not meta.get('locale', '').startswith('en'):
                continue  # English voices only for now
            voice_folder = payload / meta.get('folderName', 'data-' + name) / 'G22'
            if voice_folder.is_dir() and (voice_folder / 'w.bin').is_file():
                code = voice_code(name.lower(), 'g22')
                found.append(('ReadSpeaker ' + name, code, ENGINE_RATE))
        self._voice_list = found
        return self._voice_list

    def _meta(self, code):
        speaker, _ = split_code(code)
        for name, meta in self._voice_db.items():
            if name.lower() == speaker.lower():
                return meta
        raise ReadSpeakerError('Voice ' + speaker + ' not found.')

    def _synth_raw(self, text_bytes, dll_name, lang_code, speaker_id):
        """Synthesize and return all PCM as one bytes object."""
        fns = self._get_dll(dll_name, lang_code)
        if not fns['ttb']:
            return b''
        buf = create_string_buffer(65536)
        out_len = c_uint(0)
        chunks = bytearray()

        if fns['free']:
            try:
                fns['free'](speaker_id)
            except Exception:
                pass

        res = fns['ttb'](0, text_bytes, buf, byref(out_len), 0, 0, speaker_id, -1, -1, -1, -1, 0, 0)
        if out_len.value > 0:
            chunks.extend(buf.raw[:out_len.value])

        while res == 0 and out_len.value > 0:
            res = fns['ttb'](0, None, buf, byref(out_len), 1, 0, speaker_id, -1, -1, -1, -1, 0, 0)
            if out_len.value > 0:
                chunks.extend(buf.raw[:out_len.value])

        return bytes(chunks)

    def synthesize(self, text, rate=0, voice='', pitch=0):
        """Speech as 24 kHz mono 16-bit PCM."""
        return b''.join(self.pieces(text, rate, voice, pitch))

    def pieces(self, text, rate=0, voice='', pitch=0):
        """Speech as 24 kHz PCM pieces, handed out while they are made."""
        if not str(text).strip():
            raise ValueError('Nothing to say')
        meta = self._meta(voice)
        dll_name = meta['dllName']
        lang_code = meta['langCode']
        speaker_id = meta['speakerId']
        encoding = meta.get('encoding', 'cp1252')

        remember = len(str(text)) <= SHORT_PHRASE
        key = (str(text), speed_percent(rate), voice, pitch_percent(pitch))
        if remember:
            with self.lock:
                cached = self.recent.get(key)
                if cached is not None:
                    self.recent.move_to_end(key)
            if cached is not None:
                yield cached
                return

        with self.lock:
            self._ensure_speaker(dll_name, lang_code, speaker_id)
            fns = self._get_dll(dll_name, lang_code)
            if fns['free']:
                fns['free'](speaker_id)
            if fns['psv']:
                fns['psv'](pitch_percent(pitch), speed_percent(rate), 100, 0, speaker_id)
            if fns['flp']:
                fns['flp'](0, 0)

            try:
                text_bytes = text.encode(encoding, errors='replace')
            except LookupError:
                text_bytes = text.encode('cp1252', errors='replace')

            raw = self._synth_raw(text_bytes, dll_name, lang_code, speaker_id)

        if not raw:
            raise ReadSpeakerError('ReadSpeaker made no sound.')

        # Resample from engine rate to output rate.
        resampler = PCM16Resampler(ENGINE_RATE, OUTPUT_RATE)
        pcm = resampler.convert(raw)

        # Trim leading and trailing silence.
        from array import array
        samples = array('h')
        samples.frombytes(pcm)
        first = next((i for i, v in enumerate(samples) if abs(v) > QUIET), None)
        if first is None:
            yield pcm
            return
        keep = OUTPUT_RATE * KEEP_END_MS // 1000
        last = len(samples) - 1
        for i in range(len(samples) - 1, -1, -1):
            if abs(samples[i]) > QUIET:
                last = i
                break
        end = min(len(samples), last + 1 + keep)
        trimmed = samples[first:end].tobytes()

        if remember:
            with self.lock:
                self.recent[key] = trimmed
                while len(self.recent) > REMEMBERED:
                    self.recent.popitem(last=False)

        yield trimmed

    def check_markup(self, voice):
        """Check if the engine reads VTML tags (not supported by the NVDA addon engine)."""
        self.markup = {'tags': False, 'entities': False}
        return self.markup

    def close(self):
        with self.lock:
            for key, fns in self._dlls.items():
                unload = fns.get('unload')
                if unload:
                    for (lc, sid) in list(self._loaded_speakers):
                        if lc == key:
                            try:
                                unload(sid)
                            except Exception:
                                pass
            self._loaded_speakers.clear()
            self._dlls.clear()


_ENGINE = None
_ENGINE_LOCK = threading.Lock()


def engine():
    """The shared engine, started once, or None when ReadSpeaker is not set up."""
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None and sdk_folder():
            _ENGINE = Engine()
        return _ENGINE


def available_voices():
    """[(display name, code)] for the voice picker; empty when not set up."""
    try:
        current = engine()
        return [(name, code) for name, code, _ in current.voices()] if current else []
    except Exception:
        return []


def synthesize(text, rate=0, voice='', pitch=0, pieces=False):
    """Speech as 24 kHz PCM; with pieces=True, as a generator."""
    current = engine()
    if current is None:
        raise ReadSpeakerError('ReadSpeaker is not set up on this computer.')
    from capital_feedback import pitch_for
    if pieces:
        return current.pieces(text, rate, voice, pitch_for(text, pitch))
    return current.synthesize(text, rate, voice, pitch_for(text, pitch))


SAMPLE_PHRASE = 'List. Shut down. Ready for you.'


def write_wave(path, pcm, rate=OUTPUT_RATE):
    import wave
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(rate); out.writeframes(pcm)


def self_check(output, rate=0):
    """Writes readspeaker-check.txt: what was found and how fast speech starts."""
    import time
    lines = ['ReadSpeaker check', 'SDK folder: ' + str(sdk_folder())]
    try:
        current = engine()
        voices = current.voices() if current else []
        lines.append('Voices: ' + (', '.join(name + ' (' + code + ', ' + str(rate_hz) + ' Hz)' for name, code, rate_hz in voices) or 'none found'))
        if voices:
            found = current.check_markup(voices[0][1])
            lines.append('Pronunciation fixes: ' + ('on' if found['tags'] else 'off'))
        samples = Path(output).parent / FOLDER_NAME / 'samples'
        for name, code, _ in voices:
            for phrase in ('Hello.', 'Voice Companion is ready. Press F1 for help.'):
                started = time.perf_counter()
                piece_gen = current.pieces(phrase + ' ', 0, code, 0)
                first = next(piece_gen)
                first_ms = (time.perf_counter() - started) * 1000
                pcm = first + b''.join(piece_gen)
                took = time.perf_counter() - started
                lines.append('%s: %d words, first sound in %.0f ms, made in %.0f ms, %.2f seconds of speech'
                             % (name, len(phrase.split()), first_ms, took * 1000, len(pcm) / 2 / OUTPUT_RATE))
            try:
                samples.mkdir(parents=True, exist_ok=True)
                speaker = split_code(code)[0]
                for speed in sorted({0, int(rate or 0)}):
                    meta = current._meta(code)
                    with current.lock:
                        current._ensure_speaker(meta['dllName'], meta['langCode'], meta['speakerId'])
                        fns = current._get_dll(meta['dllName'], meta['langCode'])
                        if fns['psv']:
                            fns['psv'](100, speed_percent(speed), 100, 0, meta['speakerId'])
                        text_bytes = SAMPLE_PHRASE.encode(meta.get('encoding', 'cp1252'), errors='replace')
                        raw = current._synth_raw(text_bytes, meta['dllName'], meta['langCode'], meta['speakerId'])
                    resampler = PCM16Resampler(ENGINE_RATE, OUTPUT_RATE)
                    pcm = resampler.convert(raw) if raw else b''
                    write_wave(samples / ('%s-rate%d.wav' % (speaker, speed)), pcm)
                lines.append('%s: samples saved at rate %s' % (name, ', '.join(str(v) for v in sorted({0, int(rate or 0)}))))
            except Exception as exc:
                lines.append('%s: samples not saved: %s' % (name, type(exc).__name__))
    except Exception as exc:
        lines.append('Problem: ' + type(exc).__name__ + ': ' + str(exc)[:500])
    Path(output).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return lines
