"""Build (and optionally upload) the on-demand Vocalizer voice catalog.

Run this once whenever the set of voices changes. It turns the Vocalizer voice
.nvda-addon files into one small download per voice, writes a catalog the app
reads, and (with --upload) puts them on the Cloudflare R2 update bucket next to
the update feed.

What it makes, in the output folder:
  <slug>.zip            the voice's data tree (what the app extracts locally)
  catalog.json          the list the app reads: name, accent, file, size, sha256

Steps to publish new voices:
  1. Put the Vocalizer voice .nvda-addon files in one folder.
  2. Run:
       python build_vocalizer_catalog.py --addons <folder> --out <folder> --upload
     with the R2 settings in the environment (same ones the build uses):
       R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET
  3. The catalog is uploaded last, so the app never sees a voice before its file
     is in place.

This does not need the Vocalizer driver add-on; only the voice add-ons.
The engine ships with the app (prepare_vocalizer.py --engine-only).
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import prepare_vocalizer

# Public path on the update host. Keep in step with vocalizer_store.catalog_url().
BUCKET_PREFIX = 'voices/vocalizer/'
CATALOG_NAME = 'catalog.json'
DEFAULT_BASE_URL = 'https://updates.voicecompanionapp.com/' + BUCKET_PREFIX


def _voice_entries(addon_paths, work_dir):
    """Extract each voice add-on and zip its data tree. Returns catalog entries."""
    extracted = work_dir / 'extracted'
    prepare_vocalizer.prepare(str(extracted), [str(p) for p in addon_paths], voices_only=True)
    entries = []
    voices_dir = extracted / 'voices'
    for voice_folder in sorted(d for d in voices_dir.iterdir() if d.is_dir()):
        slug = voice_folder.name
        name, accent = prepare_vocalizer_name(slug)
        zip_path = work_dir / (slug + '.zip')
        _zip_folder(voice_folder, zip_path)
        data = zip_path.read_bytes()
        entries.append({'name': name, 'voice_name': name, 'accent': accent, 'slug': slug,
                        'file': slug + '.zip', 'size': len(data),
                        'sha256': hashlib.sha256(data).hexdigest()})
    return entries


def prepare_vocalizer_name(slug):
    parts = slug.split('-')
    name = parts[1] if len(parts) > 1 else slug
    accents = {'enu': 'US English', 'eng': 'British English', 'ena': 'Australian English',
               'ene': 'Irish English', 'ens': 'Scottish English', 'eni': 'Indian English',
               'enz': 'New Zealand English', 'enw': 'Welsh English'}
    accent = accents.get(parts[0].lower() if parts else '', 'English')
    return name, accent


def _zip_folder(folder, zip_path):
    folder = Path(folder)
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_STORED) as zf:
        # Voice data is already compressed; ZIP_STORED keeps it fast and faithful.
        for path in sorted(folder.rglob('*')):
            if path.is_file():
                zf.write(path, str(path.relative_to(folder)).replace('\\', '/'))


def build(addon_paths, out_dir, base_url=DEFAULT_BASE_URL):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        entries = _voice_entries(addon_paths, work)
        # Move the built zips into the output folder.
        for entry in entries:
            shutil.move(str(work / entry['file']), str(out_dir / entry['file']))
    catalog = {'base_url': base_url, 'voices': entries}
    (out_dir / CATALOG_NAME).write_text(json.dumps(catalog, indent=2), encoding='utf-8')
    total = sum(e['size'] for e in entries)
    print('Built %d voices (%.2f GB) and %s in %s'
          % (len(entries), total / 1e9, CATALOG_NAME, out_dir))
    for e in entries:
        print('  %-28s %7.1f MB  %s' % (e['name'] + ' (' + e['accent'] + ')', e['size'] / 1e6, e['file']))
    return catalog


def upload(out_dir, catalog):
    """Upload the voice zips then the catalog to R2. The catalog goes last."""
    import boto3
    account = os.environ['R2_ACCOUNT_ID']
    bucket = os.environ.get('R2_BUCKET', 'voice-companion-updates')
    client = boto3.client('s3', endpoint_url='https://%s.r2.cloudflarestorage.com' % account,
                          aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'],
                          aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'], region_name='auto')
    out_dir = Path(out_dir)
    for entry in catalog['voices']:
        key = BUCKET_PREFIX + entry['file']
        client.upload_file(str(out_dir / entry['file']), bucket, key,
                           ExtraArgs={'ContentType': 'application/zip'})
        # Confirm size before the catalog points at it.
        head = client.head_object(Bucket=bucket, Key=key)
        if head['ContentLength'] != entry['size']:
            raise SystemExit('Upload size mismatch for ' + key)
        print('Uploaded ' + key)
    client.upload_file(str(out_dir / CATALOG_NAME), bucket, BUCKET_PREFIX + CATALOG_NAME,
                       ExtraArgs={'ContentType': 'application/json', 'CacheControl': 'no-cache'})
    print('Uploaded ' + BUCKET_PREFIX + CATALOG_NAME + ' (last). Catalog is live.')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build the Vocalizer voice catalog')
    parser.add_argument('--addons', required=True,
                        help='Folder of voice .nvda-addon files, or a single file')
    parser.add_argument('--out', required=True, help='Output folder for zips and catalog.json')
    parser.add_argument('--base-url', default=DEFAULT_BASE_URL, help='Public URL the files live at')
    parser.add_argument('--upload', action='store_true', help='Upload to R2 after building')
    args = parser.parse_args(argv)

    source = Path(args.addons)
    if source.is_dir():
        addon_paths = sorted(source.glob('*.nvda-addon')) + sorted(source.glob('*.NVDA-Addon'))
    else:
        addon_paths = [source]
    if not addon_paths:
        raise SystemExit('No .nvda-addon files found in ' + str(source))

    catalog = build(addon_paths, args.out, args.base_url)
    if not catalog['voices']:
        raise SystemExit('No voices were built; check that the folder has voice add-ons.')
    if args.upload:
        upload(args.out, catalog)


if __name__ == '__main__':
    main()
