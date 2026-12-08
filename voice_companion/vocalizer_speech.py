"""Vocalizer Expressive 2 voices from the bundled NVDA addon engine DLLs.

The engine files (ve.dll, vplatform.dll, msvcr110.dll), the shared data
(common/*.dat) and the per-voice data (voices/<voice>/...) live in the
'vocalizer' folder of Companion's data folder or the app folder. They are
extracted from the Vocalizer Expressive 2 .nvda-addon packages by
prepare_vocalizer.py. No license is needed beyond the voices the user owns.

Speech comes back as 22050 Hz 16-bit mono PCM, then is resampled to 24 kHz.
The interface (available_voices, synthesize with pieces=True, voice codes
starting with 'vocalizer:') matches what companion.py expects, so Vocalizer
behaves exactly like ReadSpeaker: same voice picker, same synthesizer
switching, same shared speech player, same short-phrase caching.
"""
import os
import platform
import threading
from collections import OrderedDict
from ctypes import (CDLL, CFUNCTYPE, POINTER, Structure, Union, byref, cast,
                    c_byte, c_char, c_char_p, c_int, c_size_t, c_uint, c_ushort,
                    c_void_p, c_wchar_p, create_string_buffer, pointer, sizeof,
                    string_at)
from pathlib import Path

from audio_resample import PCM16Resampler

PREFIX = 'vocalizer:'
FOLDER_NAME = 'vocalizer'
OUTPUT_RATE = 24000
ENGINE_RATE = 22050
QUIET = 150            # samples quieter than this count as silence
KEEP_END_MS = 30
SHORT_PHRASE = 40
REMEMBERED = 400
PCM_BUF_LEN = 8192     # bytes the engine fills per output callback
MARK_BUF_SIZE = 100

# --- Vocalizer (Nuance) SDK constants, from the NVDA driver's veTypes.py ---
VE_CURRENT_VERSION = 0x0520
VPLATFORM_CURRENT_VERSION = 0x0200
VE_MAX_STRING_LENGTH = 128

NUAN_OK = 0
NUAN_E_TTS_USERSTOP = 0x80000807

# Parameter ids
VE_PARAM_VOICE = 2
VE_PARAM_VOICE_OPERATING_POINT = 3
VE_PARAM_FREQUENCY = 4
VE_PARAM_TYPE_OF_CHAR = 7
VE_PARAM_VOLUME = 8
VE_PARAM_SPEECHRATE = 9
VE_PARAM_PITCH = 10
VE_PARAM_READMODE = 12
VE_PARAM_TEXTMODE = 13
VE_PARAM_MARKER_MODE = 19
VE_PARAM_INITMODE = 20

VE_INITMODE_LOAD_ONCE_OPEN_ALL = 0xC
VE_TEXTMODE_STANDARD = 1
VE_TYPE_OF_CHAR_UTF8 = 2
VE_READMODE_SENT = 1
VE_MRK_OFF = 0
VE_NORM_TEXT = 0

# Engine value ranges (Vocalizer), same shape as ReadSpeaker so the mapping matches.
PITCH_MIN, PITCH_MAX = 50, 200
RATE_MIN, RATE_MAX = 50, 400

# Callback message types
VE_MSG_ENDPROCESS = 0x00000002
VE_MSG_OUTBUFREQ = 0x00000008
VE_MSG_OUTBUFDONE = 0x00000010


class VocalizerError(Exception):
    """A Vocalizer failure."""


# --- ctypes structures (subset of the NVDA driver's veTypes.py) ---
class VE_HSAFE(Structure):
    _fields_ = (('pHandleData', c_void_p), ('u32Check', c_uint))


class VE_INSTALL(Structure):
    _fields_ = (('fmtVersion', c_ushort), ('pBinBrokerInfo', c_char_p),
                ('pIHeap', c_void_p), ('hHeap', c_void_p), ('pICritSec', c_void_p),
                ('hCSClass', c_void_p), ('pIDataStream', c_void_p),
                ('pIDataMapping', c_void_p), ('hDataClass', c_void_p),
                ('pILog', c_void_p), ('hLog', c_void_p))


class VPLATFORM_MEMBLOCK(Structure):
    _fields_ = [('start', c_void_p), ('cByte', c_uint), ('cFlags', c_uint)]


class VPLATFORM_RESOURCES(Structure):
    _fields_ = (('fmtVersion', c_ushort), ('u16NbrOfDataInstall', c_ushort),
                ('apDataInstall', POINTER(c_wchar_p)), ('stHeap', VPLATFORM_MEMBLOCK),
                ('pDatPtr_Table', c_void_p), ('szBinaryBrokerFile', c_wchar_p),
                ('szFileListFile', c_wchar_p), ('rfu1', c_uint), ('rfu2', c_uint))


class VE_INTEXT(Structure):
    _fields_ = (('eTextFormat', c_int), ('cntTextLength', c_size_t), ('szInText', c_void_p))


class VE_PARAM_VALUE(Union):
    _fields_ = (('usValue', c_ushort), ('szStringValue', (c_char * VE_MAX_STRING_LENGTH)))


class VE_PARAM(Structure):
    _fields_ = (('ID', c_uint), ('uValue', VE_PARAM_VALUE))


class VE_CALLBACKMSG(Structure):
    _fields_ = (('eMessage', c_uint), ('lValue', c_int), ('pParam', c_void_p))


VE_CBOUTNOTIFY = CFUNCTYPE(c_uint, VE_HSAFE, c_void_p, POINTER(VE_CALLBACKMSG))


class VE_OUTDEVINFO(Structure):
    _fields_ = (('userData', c_void_p), ('pfOutNotify', VE_CBOUTNOTIFY))


class VE_LANGUAGE(Structure):
    _fields_ = (('szLanguage', (c_char * VE_MAX_STRING_LENGTH)),
                ('szLanguageTLW', (c_char * 4)),
                ('szVersion', (c_char * VE_MAX_STRING_LENGTH)))


class VE_VOICEINFO(Structure):
    _fields_ = (('szVersion', (c_char * VE_MAX_STRING_LENGTH)),
                ('szLanguage', (c_char * VE_MAX_STRING_LENGTH)),
                ('szVoiceName', (c_char * VE_MAX_STRING_LENGTH)),
                ('szVoiceAge', (c_char * VE_MAX_STRING_LENGTH)),
                ('szVoiceType', (c_char * VE_MAX_STRING_LENGTH)))


class VE_MARKINFO(Structure):
    _fields_ = [('ulMrkInfo', c_uint), ('eMrkType', c_uint), ('cntSrcPos', c_size_t),
                ('cntSrcTextLen', c_size_t), ('cntDestPos', c_size_t),
                ('cntDestLen', c_size_t), ('usPhoneme', c_ushort), ('ulMrkId', c_uint),
                ('ulParam', c_uint), ('szPromptID', c_char_p)]


class VE_OUTDATA(Structure):
    _fields_ = (('eAudioFormat', c_uint), ('cntPcmBufLen', c_size_t),
                ('pOutPcmBuf', c_void_p), ('cntMrkListLen', c_size_t),
                ('pMrkList', POINTER(VE_MARKINFO)))


def data_folder():
    """The writable per-user folder. Downloaded voices live under its voices/."""
    return Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / 'VoiceCompanion' / FOLDER_NAME


def _app_folder():
    import sys
    base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent
    return base / FOLDER_NAME


def _candidate_folders(folder=None):
    for place in (os.getenv('VC_VOCALIZER'), folder, data_folder(), _app_folder()):
        if place:
            yield Path(place)


def engine_folder(folder=None):
    """The folder holding the engine: lib/ (ve.dll) and common/ shared data, or None.

    The engine ships bundled with the app; voices are downloaded separately, so
    the engine is 'set up' as soon as lib/ and common/ exist, even with no voice
    installed yet.
    """
    for place in _candidate_folders(folder):
        if (place / 'lib').is_dir() and (place / 'common').is_dir():
            return place
    return None


# Kept under the old name: callers use it to ask 'is Vocalizer set up?'.
sdk_folder = engine_folder


def voices_data_root():
    """Where downloaded voices are installed (writable)."""
    return data_folder() / 'voices'


def voice_dirs(folder=None):
    """Every installed voice folder, across the app's bundle and the data folder."""
    seen = {}
    roots = [p / 'voices' for p in _candidate_folders(folder)]
    for root in roots:
        if root.is_dir():
            for child in sorted(root.iterdir()):
                if child.is_dir() and child.name not in seen:
                    seen[child.name] = child
    return list(seen.values())


def _name_from_slug(slug):
    """'enu-Allison-PremiumHigh' -> ('Allison', 'US English'). The folder name is
    the Vocalizer voice name, which ve_ttsOpen needs, plus its language and model."""
    parts = slug.split('-')
    name = parts[1] if len(parts) > 1 else slug
    tlw = parts[0] if parts else ''
    return name, _accent(tlw)


_ACCENTS = {'enu': 'US English', 'eng': 'British English', 'ena': 'Australian English',
            'ene': 'Irish English', 'ens': 'Scottish English', 'eni': 'Indian English',
            'enz': 'New Zealand English', 'enw': 'Welsh English'}


def _accent(tlw):
    return _ACCENTS.get(str(tlw).lower(), 'English')


def installed_voices(folder=None):
    """Installed voices as [(display name, code)], read from folder names.

    This needs no engine, so the voice picker is fast and works before the engine
    is ever loaded. The engine is started only when speech is actually made.
    """
    out = []
    seen = set()
    for directory in voice_dirs(folder):
        name, accent = _name_from_slug(directory.name)
        code = voice_code(name)
        if code in seen:
            continue
        seen.add(code)
        out.append(('Vocalizer ' + name + ' (' + accent + ')', code))
    out.sort(key=lambda row: row[0].lower())
    return out


def speed_percent(rate):
    """Companion's rate (-10 to 10) as engine speed (50 to 400 percent)."""
    rate = max(-10, min(10, int(rate or 0)))
    if rate >= 0:
        return max(50, min(400, round(100 * 3 ** (rate / 10))))
    return max(50, round(100 * 2 ** (rate / 10)))


def pitch_percent(pitch):
    """Companion's pitch steps as engine pitch (50 to 200 percent)."""
    return max(50, min(200, 100 + int(pitch or 0) * 5))


def voice_code(name):
    return PREFIX + str(name)


def split_code(code):
    if not str(code).startswith(PREFIX):
        raise ValueError('Not a Vocalizer voice')
    return str(code)[len(PREFIX):]


def _is_english(tlw):
    """Vocalizer language three-letter-word (ENU, ENG, ENA ...) is English."""
    return tlw[:2].upper() == 'EN'


def _lib_dir(folder):
    """The lib/<arch> folder holding ve.dll for this machine."""
    lib = Path(folder) / 'lib'
    arch = os.environ.get('PROCESSOR_ARCHITECTURE', '')
    order = []
    if arch:
        order.append(arch)
    # 64-bit Python wants the AMD64 DLLs; keep x86 as a fallback.
    order += (['AMD64', 'x86'] if platform.architecture()[0] == '64bit' else ['x86', 'AMD64'])
    for name in order:
        candidate = lib / name
        if (candidate / 've.dll').is_file():
            return candidate
    # Last resort: the first subfolder that has ve.dll.
    for candidate in lib.iterdir() if lib.is_dir() else []:
        if (candidate / 've.dll').is_file():
            return candidate
    raise VocalizerError('Vocalizer engine (ve.dll) not found.')


class Engine:
    """Wraps the Vocalizer engine DLLs (ve.dll etc.) and the bundled voice data."""

    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else engine_folder()
        if self.folder is None:
            raise VocalizerError('Vocalizer is not set up on this computer.')
        self._base_folder = folder
        self.lock = threading.Lock()
        self._voice_list = []
        self._instances = {}        # voice name -> VE_HSAFE
        self._collected = bytearray()
        self.recent = OrderedDict()
        self.markup = None
        self._ve = None
        self._platform = None
        self._msvcr = None
        self._hSpeechClass = None
        self._install = None
        self._callback = None       # keep the CFUNCTYPE alive
        self._pcm_buf = (c_byte * PCM_BUF_LEN)()
        self._mark_buf = (VE_MARKINFO * MARK_BUF_SIZE)()
        self._start()

    # --- engine lifetime ---
    def _start(self):
        lib_dir = _lib_dir(self.folder)
        if hasattr(os, 'add_dll_directory'):
            try:
                os.add_dll_directory(str(lib_dir))
            except OSError:
                pass
        # msvcr110 must be in the process before ve.dll, which imports it.
        self._msvcr = CDLL(str(lib_dir / 'msvcr110.dll'))
        self._ve = self._load_ve(lib_dir / 've.dll')
        self._platform = self._load_platform(lib_dir / 'vplatform.dll')

        # The engine's shared data, then every installed voice folder (bundled or
        # downloaded into the data folder).
        resource_paths = [str(self.folder / 'common')]
        for child in voice_dirs(self._base_folder):
            resource_paths.append(str(child))

        self._install = VE_INSTALL()
        self._install.fmtVersion = VE_CURRENT_VERSION
        self._install.pBinBrokerInfo = None
        resources = VPLATFORM_RESOURCES()
        resources.fmtVersion = VPLATFORM_CURRENT_VERSION
        resources.u16NbrOfDataInstall = c_ushort(len(resource_paths))
        resources.apDataInstall = (c_wchar_p * len(resource_paths))()
        for i, path in enumerate(resource_paths):
            resources.apDataInstall[i] = c_wchar_p(path)
        resources.pDatPtr_Table = None
        self._check(self._platform.vplatform_GetInterfaces(byref(self._install), byref(resources)),
                    'vplatform_GetInterfaces')

        self._hSpeechClass = VE_HSAFE()
        self._check(self._ve.ve_ttsInitialize(byref(self._install), byref(self._hSpeechClass)),
                    've_ttsInitialize')
        self._callback = VE_CBOUTNOTIFY(self._on_output)

    def _load_ve(self, path):
        ve = CDLL(str(path))
        ve.ve_ttsInitialize.restype = c_uint
        ve.ve_ttsOpen.restype = c_uint
        ve.ve_ttsOpen.argtypes = (VE_HSAFE, c_void_p, c_void_p, POINTER(VE_HSAFE))
        ve.ve_ttsProcessText2Speech.restype = c_uint
        ve.ve_ttsStop.restype = c_uint
        ve.ve_ttsSetParamList.restype = c_uint
        ve.ve_ttsGetLanguageList.restype = c_uint
        ve.ve_ttsGetVoiceList.restype = c_uint
        ve.ve_ttsClose.restype = c_uint
        ve.ve_ttsUnInitialize.restype = c_uint
        ve.ve_ttsSetOutDevice.restype = c_uint
        return ve

    def _load_platform(self, path):
        plat = CDLL(str(path))
        plat.vplatform_GetInterfaces.restype = c_uint
        plat.vplatform_GetInterfaces.argtypes = (POINTER(VE_INSTALL), POINTER(VPLATFORM_RESOURCES))
        plat.vplatform_ReleaseInterfaces.restype = c_uint
        plat.vplatform_ReleaseInterfaces.argtypes = (POINTER(VE_INSTALL),)
        return plat

    @staticmethod
    def _check(result, where):
        if result not in (NUAN_OK, NUAN_E_TTS_USERSTOP):
            raise VocalizerError('Vocalizer error in %s: 0x%x' % (where, result & 0xffffffff))

    # --- output callback: collect PCM synchronously ---
    def _on_output(self, instance, user_data, message):
        try:
            out = cast(message.contents.pParam, POINTER(VE_OUTDATA))
            kind = message.contents.eMessage
            if kind == VE_MSG_OUTBUFREQ:
                out.contents.pOutPcmBuf = cast(self._pcm_buf, c_void_p)
                out.contents.cntPcmBufLen = c_size_t(PCM_BUF_LEN)
                out.contents.pMrkList = cast(self._mark_buf, POINTER(VE_MARKINFO))
                out.contents.cntMrkListLen = c_size_t(MARK_BUF_SIZE * sizeof(VE_MARKINFO))
            elif kind == VE_MSG_OUTBUFDONE:
                length = int(out.contents.cntPcmBufLen)
                if length > 0:
                    self._collected.extend(string_at(out.contents.pOutPcmBuf, length))
        except Exception:
            pass
        return NUAN_OK

    # --- parameters ---
    def _set_params(self, instance, *id_values):
        size = len(id_values)
        params = (VE_PARAM * size)()
        for i, (pid, value) in enumerate(id_values):
            params[i].ID = pid
            if isinstance(value, int):
                params[i].uValue.usValue = c_ushort(value)
            else:
                params[i].uValue.szStringValue = value.encode('utf-8')
        self._check(self._ve.ve_ttsSetParamList(instance, params, c_ushort(size)),
                    've_ttsSetParamList')

    # --- voice discovery ---
    def _languages(self):
        count = c_ushort()
        self._check(self._ve.ve_ttsGetLanguageList(self._hSpeechClass, None, byref(count)),
                    've_ttsGetLanguageList')
        langs = (VE_LANGUAGE * count.value)()
        self._check(self._ve.ve_ttsGetLanguageList(self._hSpeechClass, langs, byref(count)),
                    've_ttsGetLanguageList')
        return [_copy_struct(langs[i]) for i in range(count.value)]

    def _voices_for(self, language_name):
        count = c_ushort()
        self._check(self._ve.ve_ttsGetVoiceList(self._hSpeechClass, c_char_p(language_name),
                    None, byref(count)), 've_ttsGetVoiceList')
        infos = (VE_VOICEINFO * count.value)()
        self._check(self._ve.ve_ttsGetVoiceList(self._hSpeechClass, c_char_p(language_name),
                    byref(infos), byref(count)), 've_ttsGetVoiceList')
        return [_copy_struct(infos[i]) for i in range(count.value)]

    def voices(self):
        """Installed English voices: [(display name, code, sampling rate)]."""
        if self._voice_list:
            return self._voice_list
        found = []
        seen = set()
        for lang in self._languages():
            if not _is_english(lang.szLanguageTLW.decode('utf-8', 'replace')):
                continue
            for info in self._voices_for(lang.szLanguage):
                name = info.szVoiceName.decode('utf-8', 'replace')
                if not name or name in seen:
                    continue
                seen.add(name)
                found.append(('Vocalizer ' + name, voice_code(name), ENGINE_RATE))
        found.sort(key=lambda row: row[0].lower())
        self._voice_list = found
        return self._voice_list

    def _instance_for(self, name):
        instance = self._instances.get(name)
        if instance is not None:
            return instance
        instance = VE_HSAFE()
        self._check(self._ve.ve_ttsOpen(self._hSpeechClass, self._install.hHeap,
                    self._install.hLog, byref(instance)), 've_ttsOpen')
        self._set_params(instance,
                         (VE_PARAM_VOICE, name),
                         (VE_PARAM_MARKER_MODE, VE_MRK_OFF),
                         (VE_PARAM_INITMODE, VE_INITMODE_LOAD_ONCE_OPEN_ALL),
                         (VE_PARAM_TEXTMODE, VE_TEXTMODE_STANDARD),
                         (VE_PARAM_TYPE_OF_CHAR, VE_TYPE_OF_CHAR_UTF8),
                         (VE_PARAM_READMODE, VE_READMODE_SENT),
                         (VE_PARAM_FREQUENCY, 22))
        out_dev = VE_OUTDEVINFO()
        out_dev.pfOutNotify = self._callback
        self._check(self._ve.ve_ttsSetOutDevice(instance, byref(out_dev)), 've_ttsSetOutDevice')
        self._instances[name] = instance
        return instance

    def _synth_raw(self, instance, text_bytes):
        """Synthesize and return all PCM as one bytes object (22050 Hz mono 16-bit)."""
        self._collected = bytearray()
        in_text = VE_INTEXT()
        in_text.eTextFormat = VE_NORM_TEXT
        in_text.cntTextLength = c_size_t(len(text_bytes))
        in_text.szInText = cast(c_char_p(text_bytes), c_void_p)
        self._check(self._ve.ve_ttsProcessText2Speech(instance, byref(in_text)),
                    've_ttsProcessText2Speech')
        return bytes(self._collected)

    def synthesize(self, text, rate=0, voice='', pitch=0):
        """Speech as 24 kHz mono 16-bit PCM."""
        return b''.join(self.pieces(text, rate, voice, pitch))

    def pieces(self, text, rate=0, voice='', pitch=0):
        """Speech as 24 kHz PCM pieces, handed out while they are made."""
        if not str(text).strip():
            raise ValueError('Nothing to say')
        name = split_code(voice)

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

        # Vocalizer uses the escape character for inline markup; keep it out of plain text.
        clean = str(text).replace('\x1b', '')
        text_bytes = clean.encode('utf-8', errors='replace')

        with self.lock:
            instance = self._instance_for(name)
            self._set_params(instance,
                             (VE_PARAM_SPEECHRATE, speed_percent(rate)),
                             (VE_PARAM_PITCH, pitch_percent(pitch)),
                             (VE_PARAM_VOLUME, 100))
            raw = self._synth_raw(instance, text_bytes)

        if not raw:
            raise VocalizerError('Vocalizer made no sound.')

        resampler = PCM16Resampler(ENGINE_RATE, OUTPUT_RATE)
        pcm = resampler.convert(raw)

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
        """Vocalizer here reads plain text; no VTML-style markup."""
        self.markup = {'tags': False, 'entities': False}
        return self.markup

    def close(self):
        with self.lock:
            if self._ve is None:
                return
            for instance in self._instances.values():
                try:
                    self._ve.ve_ttsClose(instance)
                except Exception:
                    pass
            self._instances.clear()
            try:
                self._ve.ve_ttsUnInitialize(self._hSpeechClass)
            except Exception:
                pass
            try:
                self._platform.vplatform_ReleaseInterfaces(byref(self._install))
            except Exception:
                pass
            self._hSpeechClass = None
            self._install = None
            self._callback = None
            self._ve = None
            self._platform = None
            self._msvcr = None


def _copy_struct(src):
    dst = type(src)()
    pointer(dst)[0] = src
    return dst


_ENGINE = None
_ENGINE_LOCK = threading.Lock()


def engine():
    """The shared engine, started once, or None when Vocalizer is not set up."""
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None and engine_folder():
            _ENGINE = Engine()
        return _ENGINE


def reset_engine():
    """Drop the running engine so the next synthesis picks up newly installed voices."""
    global _ENGINE
    with _ENGINE_LOCK:
        old, _ENGINE = _ENGINE, None
    if old is not None:
        try:
            old.close()
        except Exception:
            pass


def available_voices():
    """[(display name, code)] of installed voices, for the picker.

    Read from the voice folders, so it is fast and needs no engine. The engine is
    loaded only when speech is made. Empty when no voice is installed yet.
    """
    try:
        return installed_voices()
    except Exception:
        return []


def synthesize(text, rate=0, voice='', pitch=0, pieces=False):
    """Speech as 24 kHz PCM; with pieces=True, as a generator."""
    current = engine()
    if current is None:
        raise VocalizerError('Vocalizer is not set up on this computer.')
    from capital_feedback import pitch_for
    if pieces:
        return current.pieces(text, rate, voice, pitch_for(text, pitch))
    return current.synthesize(text, rate, voice, pitch_for(text, pitch))


SAMPLE_PHRASE = 'Voice Companion is ready. Press F1 for help.'


def write_wave(path, pcm, rate=OUTPUT_RATE):
    import wave
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)


def self_check(output, rate=0):
    """Writes vocalizer-check.txt: what was found and how fast speech starts."""
    import time
    lines = ['Vocalizer check', 'Runtime folder: ' + str(sdk_folder())]
    try:
        current = engine()
        voices = current.voices() if current else []
        lines.append('Voices: ' + (', '.join(name + ' (' + code + ', ' + str(rate_hz) + ' Hz)'
                     for name, code, rate_hz in voices) or 'none found'))
        samples = Path(output).parent / FOLDER_NAME / 'samples'
        for name, code, _ in voices:
            for phrase in ('Hello.', SAMPLE_PHRASE):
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
                speaker = split_code(code)
                for speed in sorted({0, int(rate or 0)}):
                    pcm = b''.join(current.pieces(SAMPLE_PHRASE, speed, code, 0))
                    write_wave(samples / ('%s-rate%d.wav' % (speaker, speed)), pcm)
                lines.append('%s: samples saved at rate %s' % (name, ', '.join(str(v) for v in sorted({0, int(rate or 0)}))))
            except Exception as exc:
                lines.append('%s: samples not saved: %s' % (name, type(exc).__name__))
    except Exception as exc:
        lines.append('Problem: ' + type(exc).__name__ + ': ' + str(exc)[:500])
    Path(output).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return lines
