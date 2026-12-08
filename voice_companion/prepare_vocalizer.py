"""Prepare the Vocalizer Expressive 2 runtime from .nvda-addon files.

Vocalizer ships as NVDA add-ons from the Nuance/Vocalizer Expressive engine,
the same way ReadSpeaker does (prepare_readspeaker.py). There are two kinds of
add-on:

  - The driver add-on, which carries the engine and shared data:
      synthDrivers/vocalizer_expressive2/ve2/lib/<arch>/*.dll   (ve.dll etc.)
      synthDrivers/vocalizer_expressive2/ve2/common/*.dat       (shared data)
  - One add-on per voice, each with that voice's data at its root:
      <lang>/speech/components/*.dat
      <lang>/speech/ve/*.hdr
      manifest.ini   (name = vocalizer-expressive2-voice-<lang>-<Name>-<Model>)

This script extracts them into a 'vocalizer' folder beside the app:
  vocalizer/
    lib/AMD64/ve.dll vplatform.dll msvcr110.dll
    lib/x86/...
    common/clm.dat lid.dat ...
    voices/<lang>-<Name>-<Model>/<lang>/speech/...

readspeaker_speech-style code in vocalizer_speech.py reads this folder.

A single run may be handed every *.nvda-addon file in the folder (the Windows
build globs them all and passes the same list to both prepare_readspeaker.py and
prepare_vocalizer.py). Each script ignores add-ons that are not its own, so
passing ReadSpeaker add-ons here, or Vocalizer add-ons to ReadSpeaker, is safe.
"""
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

# Members of the Vocalizer driver add-on we care about.
_DRIVER_ROOT = 'synthDrivers/vocalizer_expressive2/ve2/'
_LIB_PREFIX = _DRIVER_ROOT + 'lib/'
_COMMON_PREFIX = _DRIVER_ROOT + 'common/'
# A voice add-on is recognised by its manifest name.
_VOICE_NAME = re.compile(r'vocalizer-expressive2-voice-(.+)', re.I)


def _safe_members(zf):
    """Yield (member, normalized) pairs, skipping path traversal."""
    for member in zf.namelist():
        normalized = os.path.normpath(member).replace('\\', '/')
        if normalized.startswith('../') or '/../' in normalized:
            continue
        yield member, normalized


def _extract_to(zf, member, dest):
    if member.endswith('/'):
        dest.mkdir(parents=True, exist_ok=True)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zf.open(member) as src, open(dest, 'wb') as dst:
        shutil.copyfileobj(src, dst)


def _addon_kind(zf):
    """Return 'driver', 'voice:<slug>' or None for a .nvda-addon archive."""
    names = zf.namelist()
    if any(n.startswith(_DRIVER_ROOT) for n in names):
        return 'driver'
    # Voice add-on: read its manifest name.
    for member in names:
        if os.path.basename(member) == 'manifest.ini':
            try:
                text = zf.read(member).decode('utf-8', errors='replace')
            except Exception:
                text = ''
            match = re.search(r'^\s*name\s*=\s*"?([^"\r\n]+)"?', text, re.I | re.M)
            if match:
                voice_match = _VOICE_NAME.match(match.group(1).strip())
                if voice_match:
                    return 'voice:' + _slug(voice_match.group(1))
            break
    return None


def _slug(name):
    """A safe folder name for a voice (keep letters, digits, dash, dot, underscore)."""
    return re.sub(r'[^A-Za-z0-9._-]+', '-', name).strip('-')


def prepare(destination, addon_paths=None, engine_only=False, voices_only=False):
    """Extract the Vocalizer runtime into *destination*.

    *addon_paths* — one or more .nvda-addon file paths (driver and voices). If
    None, looks for bundled addon files beside this script.
    *engine_only* — extract just the engine (lib/ and common/) and skip the large
    voice data. The app bundles the engine this way; voices are downloaded on
    demand (vocalizer_store.py).
    """
    destination = Path(destination).resolve()

    if addon_paths is None:
        here = Path(__file__).parent
        addon_paths = sorted(here.glob('*.nvda-addon')) + sorted(here.glob('*.NVDA-Addon'))

    if not addon_paths:
        raise FileNotFoundError('No .nvda-addon files found')

    lib_dir = destination / 'lib'
    common_dir = destination / 'common'
    voices_dir = destination / 'voices'

    found_driver = False
    found_voices = []

    for addon_path in addon_paths:
        addon_path = Path(addon_path)
        if not addon_path.is_file():
            continue
        try:
            zf = zipfile.ZipFile(str(addon_path), 'r')
        except zipfile.BadZipFile:
            continue
        with zf:
            kind = _addon_kind(zf)
            if kind == 'driver':
                for member, normalized in _safe_members(zf):
                    if normalized.startswith(_LIB_PREFIX):
                        rel = normalized[len(_LIB_PREFIX):]
                        if rel:
                            _extract_to(zf, member, lib_dir / rel)
                        found_driver = True
                    elif normalized.startswith(_COMMON_PREFIX):
                        rel = normalized[len(_COMMON_PREFIX):]
                        if rel:
                            _extract_to(zf, member, common_dir / rel)
                        found_driver = True
            elif kind and kind.startswith('voice:') and not engine_only:
                slug = kind[len('voice:'):]
                target = voices_dir / slug
                for member, normalized in _safe_members(zf):
                    # Skip the add-on's NVDA bookkeeping; keep the voice data tree.
                    if normalized in ('manifest.ini',) or normalized.startswith('doc/'):
                        continue
                    if os.path.basename(normalized) in ('manifest.ini',):
                        continue
                    _extract_to(zf, member, target / normalized)
                found_voices.append(slug)

    verify(destination, found_driver, found_voices, engine_only=engine_only, voices_only=voices_only)


def verify(destination, found_driver=None, found_voices=None, engine_only=False, voices_only=False):
    """Check that the runtime is minimally functional."""
    destination = Path(destination)
    lib = destination / 'lib'
    common = destination / 'common'
    voices = destination / 'voices'

    if voices_only:
        # Building the download catalog: only the voice data matters here.
        if not voices.is_dir() or not [d for d in voices.iterdir() if d.is_dir()]:
            raise OSError('No Vocalizer voice data folders found; include at least one voice add-on')
        print('Vocalizer voices extracted: %d in %s'
              % (len([d for d in voices.iterdir() if d.is_dir()]), destination))
        return

    if not lib.is_dir() or not any(lib.rglob('ve.dll')):
        raise OSError('Vocalizer engine (ve.dll) not found; include the Vocalizer driver add-on')
    if not common.is_dir() or not any(common.glob('*.dat')):
        raise OSError('Vocalizer shared data (common/*.dat) not found')
    dll_count = len(list(lib.rglob('ve.dll')))
    if engine_only:
        print('Vocalizer engine ready: %d engine arch(es) in %s (voices download on demand)'
              % (dll_count, destination))
        return
    if not voices.is_dir() or not [d for d in voices.iterdir() if d.is_dir()]:
        raise OSError('No Vocalizer voice data folders found; include at least one voice add-on')
    voice_count = len([d for d in voices.iterdir() if d.is_dir()])
    print('Vocalizer runtime ready: %d engine arch(es), %d voices in %s'
          % (dll_count, voice_count, destination))


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Prepare Vocalizer Expressive 2 runtime')
    parser.add_argument('destination', help='Target directory for the runtime')
    parser.add_argument('addons', nargs='*', help='Path(s) to .nvda-addon files')
    parser.add_argument('--engine-only', action='store_true',
                        help='Extract only the engine (lib/ and common/); skip voice data')
    args = parser.parse_args()
    prepare(args.destination, args.addons or None, engine_only=args.engine_only)
