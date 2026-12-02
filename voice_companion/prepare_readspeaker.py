"""Prepare the ReadSpeaker runtime from .nvda-addon files.

The addon files are ZIP archives containing:
  - synthDrivers/ReadSpeaker/engines/*.dll    (TTS engine per language)
  - synthDrivers/ReadSpeaker/payload/data-*/  (voice data folders)
  - synthDrivers/ReadSpeaker/payload/data-common/  (shared dictionaries)
  - synthDrivers/ReadSpeaker/voices_db.json   (voice catalog)

This script extracts them into a 'readspeaker' folder beside the app:
  readspeaker/
    engines/vt_eng.dll ...
    payload/data-Beth/G22/...
    payload/data-common/dict-eng/...
    voices_db.json
"""
import os
import shutil
import sys
import zipfile
from pathlib import Path


def prepare(destination, addon_paths=None):
    """Extract ReadSpeaker engine files into *destination*.

    *addon_paths* — one or more .nvda-addon file paths. If None, looks for
    bundled addon files beside this script.
    """
    destination = Path(destination).resolve()

    if addon_paths is None:
        here = Path(__file__).parent
        addon_paths = sorted(here.glob('*.nvda-addon'))
        if not addon_paths:
            # Also check for a bundled copy.
            bundled = here / 'readspeaker-addon.zip'
            if bundled.is_file():
                addon_paths = [bundled]

    if not addon_paths:
        raise FileNotFoundError('No ReadSpeaker .nvda-addon files found')

    engines_dir = destination / 'engines'
    payload_dir = destination / 'payload'
    engines_dir.mkdir(parents=True, exist_ok=True)
    payload_dir.mkdir(parents=True, exist_ok=True)

    for addon_path in addon_paths:
        addon_path = Path(addon_path)
        if not addon_path.is_file():
            continue

        with zipfile.ZipFile(str(addon_path), 'r') as zf:
            for member in zf.namelist():
                # Normalize and reject path traversal.
                normalized = os.path.normpath(member).replace('\\', '/')
                if normalized.startswith('../') or '/../' in normalized:
                    continue

                # Engine DLLs.
                if member.startswith('synthDrivers/ReadSpeaker/engines/'):
                    rel = member[len('synthDrivers/ReadSpeaker/engines/'):]
                    if not rel:
                        continue
                    dest = engines_dir / rel
                    if member.endswith('/'):
                        dest.mkdir(parents=True, exist_ok=True)
                    else:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(member) as src, open(dest, 'wb') as dst:
                            shutil.copyfileobj(src, dst)

                # Voice data and shared dictionaries.
                elif member.startswith('synthDrivers/ReadSpeaker/payload/'):
                    rel = member[len('synthDrivers/ReadSpeaker/payload/'):]
                    if not rel:
                        continue
                    dest = payload_dir / rel
                    if member.endswith('/'):
                        dest.mkdir(parents=True, exist_ok=True)
                    else:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(member) as src, open(dest, 'wb') as dst:
                            shutil.copyfileobj(src, dst)

                # Voice catalog.
                elif member == 'synthDrivers/ReadSpeaker/voices_db.json':
                    dest = destination / 'voices_db.json'
                    with zf.open(member) as src, open(dest, 'wb') as dst:
                        shutil.copyfileobj(src, dst)

    verify(destination)


def verify(destination):
    """Check that the runtime is minimally functional."""
    destination = Path(destination)
    engines = destination / 'engines'
    payload = destination / 'payload'
    db = destination / 'voices_db.json'

    if not engines.is_dir():
        raise OSError('ReadSpeaker engines directory not found')
    if not any(engines.glob('vt_*.dll')):
        raise OSError('No ReadSpeaker engine DLLs found')
    if not payload.is_dir():
        raise OSError('ReadSpeaker payload directory not found')
    if not db.is_file():
        raise OSError('ReadSpeaker voices_db.json not found')

    # Check that at least one voice data folder is present.
    voice_folders = [d for d in payload.iterdir()
                     if d.is_dir() and d.name.startswith('data-') and d.name != 'data-common']
    if not voice_folders:
        raise OSError('No ReadSpeaker voice data folders found')

    print(f'ReadSpeaker runtime ready: {len(list(engines.glob("vt_*.dll")))} engines, '
          f'{len(voice_folders)} voices in {destination}')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Prepare ReadSpeaker runtime')
    parser.add_argument('destination', help='Target directory for the runtime')
    parser.add_argument('addons', nargs='*', help='Path(s) to .nvda-addon files')
    args = parser.parse_args()
    prepare(args.destination, args.addons or None)
