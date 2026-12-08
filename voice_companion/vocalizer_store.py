"""On-demand Vocalizer voices: the catalog of voices to download, and the
downloader that installs one into the writable data folder.

The engine (ve.dll and the shared data) ships with the app. Each voice is large,
so voices are not bundled. They are hosted on the update host next to the update
feed, listed in a catalog, and downloaded when a user first picks one. A
downloaded voice is verified by size and SHA-256, then extracted into
vocalizer_speech.voices_data_root(); vocalizer_speech then finds it like any
installed voice.

Security:
- Only https, and only the update host (the catalog's own host). A catalog is
  data, so a download host that differs from the catalog host is refused.
- Size and SHA-256 are checked before a voice is installed.
- Zip entries are extracted safely (no path escaping the voice folder).
"""
import hashlib
import json
import os
import shutil
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import vocalizer_speech
from app_updates import https_url

# The catalog lives next to the update feed on the same host.
DEFAULT_CATALOG_URL = 'https://updates.voicecompanionapp.com/voices/vocalizer/catalog.json'
CATALOG_NAME = 'vocalizer-voices.json'
MAX_CATALOG_BYTES = 1 << 20       # a catalog is small text
MAX_VOICE_BYTES = 2 << 30         # a single voice, generous upper bound (2 GiB)


class VoiceStoreError(Exception):
    """A problem fetching the catalog or a voice."""


def catalog_url():
    """The catalog address: an override, the update host from settings, or the default."""
    override = os.getenv('VC_VOCALIZER_CATALOG')
    if override:
        return https_url(override)
    # Follow the update feed's host so the catalog always matches the updater.
    for base in (vocalizer_speech._app_folder().parent, Path(__file__).parent):
        settings = base / 'update-settings.json'
        if settings.is_file():
            try:
                feed = json.loads(settings.read_text(encoding='utf-8')).get('manifest_url')
                if feed:
                    parts = urllib.parse.urlsplit(https_url(feed))
                    return urllib.parse.urlunsplit((parts.scheme, parts.netloc,
                                                    '/voices/vocalizer/catalog.json', '', ''))
            except Exception:
                pass
    return DEFAULT_CATALOG_URL


def _validate_catalog(data, source_url):
    """Return a clean catalog dict, rejecting anything malformed or off-host."""
    if not isinstance(data, dict):
        raise VoiceStoreError('Catalog is not an object.')
    host = urllib.parse.urlsplit(source_url).hostname
    base = data.get('base_url') or source_url.rsplit('/', 1)[0] + '/'
    https_url(base)
    if urllib.parse.urlsplit(base).hostname != host:
        raise VoiceStoreError('Catalog base host does not match the catalog host.')
    voices = []
    for item in data.get('voices', []):
        try:
            name = str(item['name']).strip()
            slug = str(item['slug']).strip()
            file_name = str(item['file']).strip()
            size = int(item['size'])
            sha = str(item['sha256']).strip().lower()
        except (KeyError, TypeError, ValueError):
            continue
        if not name or not slug or not file_name:
            continue
        if '/' in file_name or '\\' in file_name or '..' in file_name:
            continue  # the file name must be a plain name under base_url
        if len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha):
            continue
        if size <= 0 or size > MAX_VOICE_BYTES:
            continue
        url = urllib.parse.urljoin(base, file_name)
        if urllib.parse.urlsplit(https_url(url)).hostname != host:
            continue
        voices.append({'name': name, 'slug': slug,
                       'accent': str(item.get('accent') or vocalizer_speech._accent(slug.split('-')[0])),
                       'code': vocalizer_speech.voice_code(item.get('voice_name') or name),
                       'file': file_name, 'url': url, 'size': size, 'sha256': sha})
    return {'base_url': base, 'voices': voices}


def _cache_path():
    return vocalizer_speech.data_folder() / CATALOG_NAME


def fetch_catalog(url=None, timeout=8):
    """Download and validate the catalog; cache it. Raise on failure."""
    url = https_url(url or catalog_url())
    request = urllib.request.Request(url, headers={'User-Agent': 'VoiceCompanion-Voices/1',
                                                   'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        https_url(response.geturl())
        raw = response.read(MAX_CATALOG_BYTES + 1)
    if len(raw) > MAX_CATALOG_BYTES:
        raise VoiceStoreError('Catalog is too large.')
    data = _validate_catalog(json.loads(raw.decode('utf-8')), url)
    try:
        cache = _cache_path()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data), encoding='utf-8')
    except OSError:
        pass
    return data


def catalog(url=None, timeout=8):
    """The catalog, from the host if reachable, else the last cached copy, else empty."""
    try:
        return fetch_catalog(url, timeout)
    except Exception:
        try:
            cache = _cache_path()
            if cache.is_file():
                return _validate_catalog(json.loads(cache.read_text(encoding='utf-8')),
                                         https_url(url or catalog_url()))
        except Exception:
            pass
        return {'base_url': '', 'voices': []}


def catalog_choices(url=None):
    """[(display name, code)] for every voice in the catalog (installed or not)."""
    out = []
    for voice in catalog(url).get('voices', []):
        out.append(('Vocalizer ' + voice['name'] + ' (' + voice['accent'] + ')', voice['code']))
    out.sort(key=lambda row: row[0].lower())
    return out


def all_choices(url=None):
    """Installed voices and catalog voices together, deduped by code."""
    seen = {}
    for display, code in vocalizer_speech.installed_voices() + catalog_choices(url):
        seen.setdefault(code, display)
    rows = [(display, code) for code, display in ((c, d) for d, c in
            sorted(((d, c) for c, d in seen.items())))]
    rows.sort(key=lambda row: row[0].lower())
    return rows


def entry_for_code(code, url=None):
    """The catalog entry for a voice code, or None."""
    for voice in catalog(url).get('voices', []):
        if voice['code'] == code:
            return voice
    return None


def is_installed(code):
    return code in {c for _, c in vocalizer_speech.installed_voices()}


def _safe_extract(zip_path, target):
    """Extract a voice zip into *target*, refusing any path that escapes it."""
    target = Path(target)
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            normalized = os.path.normpath(member).replace('\\', '/')
            if normalized.startswith('../') or '/../' in normalized or os.path.isabs(normalized):
                raise VoiceStoreError('Unsafe path in voice download.')
        zf.extractall(target)


def download_voice(entry, canceled=None, progress=None):
    """Download, verify and install one catalog voice. Returns its slug.

    *entry* is a catalog voice dict. *canceled* is an optional callable that
    returns True to stop. *progress* is an optional callable taking 0-100.
    """
    url = https_url(entry['url'])
    slug = entry['slug']
    if '/' in slug or '\\' in slug or '..' in slug or not slug:
        raise VoiceStoreError('Bad voice name.')

    data_root = vocalizer_speech.voices_data_root()
    data_root.mkdir(parents=True, exist_ok=True)
    tmp_zip = Path(tempfile.mkstemp(prefix='vc-voice-', suffix='.zip', dir=str(data_root))[1])
    staging = Path(tempfile.mkdtemp(prefix='vc-voice-stage-', dir=str(data_root)))
    final = data_root / slug
    try:
        digest = hashlib.sha256()
        got = 0
        request = urllib.request.Request(url, headers={'User-Agent': 'VoiceCompanion-Voices/1'})
        with urllib.request.urlopen(request, timeout=15) as response, tmp_zip.open('wb') as out:
            https_url(response.geturl())
            while True:
                if canceled and canceled():
                    raise VoiceStoreError('Canceled.')
                chunk = response.read(262144)
                if not chunk:
                    break
                got += len(chunk)
                if got > entry['size']:
                    raise VoiceStoreError('Voice download is larger than expected.')
                digest.update(chunk)
                out.write(chunk)
                if progress and entry['size']:
                    progress(min(99, got * 100 // entry['size']))
        if got != entry['size'] or digest.hexdigest() != entry['sha256'].lower():
            raise VoiceStoreError('Voice download did not match its checksum.')

        _safe_extract(tmp_zip, staging)
        # Atomic swap: replace any old copy only once the new one is ready.
        if final.exists():
            victim = final.with_name(slug + '.old')
            shutil.rmtree(victim, ignore_errors=True)
            final.rename(victim)
            shutil.rmtree(victim, ignore_errors=True)
        staging.rename(final)
        staging = None
        if progress:
            progress(100)
    finally:
        tmp_zip.unlink(missing_ok=True)
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)

    # The running engine was started without this voice; drop it so it reloads.
    vocalizer_speech.reset_engine()
    return slug


def remove_voice(code):
    """Delete a downloaded voice (not a bundled one). Returns True if removed."""
    name_codes = {vocalizer_speech.voice_code(vocalizer_speech._name_from_slug(d.name)[0]): d
                  for d in vocalizer_speech.voice_dirs()}
    directory = name_codes.get(code)
    data_root = vocalizer_speech.voices_data_root().resolve()
    if directory is None:
        return False
    try:
        if data_root not in directory.resolve().parents:
            return False  # only remove voices under the writable data folder
    except OSError:
        return False
    shutil.rmtree(directory, ignore_errors=True)
    vocalizer_speech.reset_engine()
    return True
