"""Get the pinned ReadSpeaker runtime that ships with every release, and check its checksum.

The runtime (engines/, payload/, voices_db.json) is prepared once from the .nvda-addon
files by prepare_readspeaker.py, then kept in the update bucket (Cloudflare R2) at
third-party/<name>, exactly like the verified eSpeak source. Builds that have no addon
files -- every build on GitHub's runners -- restore it from there, so the installer always
carries the ReadSpeaker voices. Without this the voices are missing on every computer but
the one that built them, and Companion hides the whole ReadSpeaker engine.

readspeaker-runtime.json names the archive and its checksum. Seed it once from a prepared
runtime with --store, then commit the file it writes.

Usage: python fetch_readspeaker.py <destination folder>
       python fetch_readspeaker.py --pack <prepared runtime folder> <output folder> [address]
       python fetch_readspeaker.py --store <prepared runtime folder>
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

MANIFEST = 'readspeaker-runtime.json'
PREFIX = 'third-party/'
LIMIT = 600 * 1024 * 1024
BLOCK = 1024 * 1024


class NotSeeded(RuntimeError):
    """The manifest has no verified archive yet."""


def manifest_path(root=Path(__file__).parent):
    return Path(root) / MANIFEST


def read_manifest(root=Path(__file__).parent):
    """{'name', 'sha256', 'bytes'} for the pinned archive."""
    path = manifest_path(root)
    if not path.is_file():
        raise NotSeeded('There is no ' + MANIFEST + '. Run --store with a prepared runtime.')
    details = json.loads(path.read_text(encoding='utf-8-sig'))
    name = str(details.get('name') or '').strip()
    digest = str(details.get('sha256') or '').strip().lower()
    if not name or not digest:
        raise NotSeeded(MANIFEST + ' does not name a verified archive yet. '
                        'Run: python fetch_readspeaker.py --store <prepared runtime folder>')
    extra = [str(a).strip() for a in (details.get('addresses') or []) if str(a).strip()]
    return {'name': name, 'sha256': digest, 'bytes': int(details.get('bytes') or 0), 'addresses': extra}


def bucket_address(name, root=Path(__file__).parent):
    from publish_release import public_base
    return public_base(root) + PREFIX + name


def annotate(level, title, message):
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        clean = str(message).replace('%', '%25').replace('\r', '').replace('\n', '%0A')
        print('::' + level + ' title=' + title + '::' + clean, flush=True)


def download(url, target, opener=urllib.request.urlopen):
    request = urllib.request.Request(url, headers={'User-Agent': 'VoiceCompanion-Build/1'})
    digest, size = hashlib.sha256(), 0
    with opener(request, timeout=120) as response, open(target, 'wb') as output:
        while True:
            block = response.read(BLOCK)
            if not block:
                break
            size += len(block)
            if size > LIMIT:
                raise ValueError('larger than any ReadSpeaker runtime')
            digest.update(block)
            output.write(block)
    return digest.hexdigest(), size


def already_prepared(destination):
    destination = Path(destination)
    return ((destination / 'engines').is_dir() and (destination / 'payload').is_dir()
            and (destination / 'voices_db.json').is_file())


def unpack(archive, destination):
    """Extract the archive into *destination*, rejecting paths that climb out of it."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(archive), 'r') as zf:
        for member in zf.namelist():
            normalized = os.path.normpath(member).replace('\\', '/')
            if normalized.startswith('../') or '/../' in normalized or normalized.startswith('/'):
                continue
            target = destination / normalized
            if member.endswith('/'):
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, open(target, 'wb') as dst:
                shutil.copyfileobj(src, dst)


def fetch(destination, root=Path(__file__).parent, opener=urllib.request.urlopen,
          store_factory=None, environ=os.environ):
    """Put the verified runtime in *destination*. Returns the address it came from, or None
    when the runtime was already prepared there (a build that had the addon files).

    The update bucket is tried first, then any addresses the manifest lists -- a GitHub
    release asset, for instance, which needs no bucket keys to publish. A runtime that came
    from one of those is copied into the bucket, so later builds stop needing it."""
    destination = Path(destination)
    if already_prepared(destination):
        verify(destination)
        print('ReadSpeaker runtime already prepared in ' + str(destination) + '.', flush=True)
        return None
    pinned = read_manifest(root)
    problems = []
    places = []
    try:
        places.append(bucket_address(pinned['name'], root))
    except Exception as exc:
        problems.append('update bucket address: ' + str(exc))
    places.extend(pinned['addresses'])
    for address in places:
        with tempfile.TemporaryDirectory(prefix='VoiceCompanion-ReadSpeaker-') as folder:
            archive = Path(folder) / pinned['name']
            try:
                digest, size = download(address, archive, opener)
            except Exception as exc:
                problems.append(address + ': ' + str(exc))
                continue
            if digest != pinned['sha256']:
                problems.append(address + ': the checksum differs from the verified runtime (it is ' + digest + ')')
                continue
            if pinned['bytes'] and size != pinned['bytes']:
                problems.append(address + ': the size differs from the verified runtime (it is ' + str(size) + ' bytes)')
                continue
            unpack(archive, destination)
            verify(destination)
            print('ReadSpeaker runtime verified from ' + address + '.', flush=True)
            if address != places[0] or problems:
                keep_in_bucket(archive, PREFIX + pinned['name'], pinned['sha256'], store_factory, environ)
            return address
    raise RuntimeError('The verified ReadSpeaker runtime could not be found. Tried:\n' + '\n'.join(problems))


def keep_in_bucket(path, key, sha256, store_factory=None, environ=os.environ):
    """Copy the verified runtime into the update bucket, so builds stop needing the release."""
    from r2_storage import FOREVER, MissingSetup, R2Store
    try:
        keeper = (store_factory or R2Store.from_environment)(environ)
        keeper.upload(path, key, cache_control=FOREVER)
        if keeper.sha256(key) != sha256:
            raise ValueError('the stored copy did not pass verification')
    except MissingSetup as exc:
        print('The ReadSpeaker runtime was not stored in the update bucket: ' + str(exc), flush=True)
        return False
    except Exception as exc:
        print('The ReadSpeaker runtime was not stored in the update bucket: ' + str(exc), flush=True)
        annotate('warning', 'ReadSpeaker runtime not stored in the update bucket', str(exc))
        return False
    print('The ReadSpeaker runtime is now stored in the update bucket at ' + key + '.', flush=True)
    annotate('notice', 'ReadSpeaker runtime stored in the update bucket', key)
    return True


def verify(destination):
    from prepare_readspeaker import verify as check
    check(destination)


def pack(runtime, folder):
    """Zip a prepared runtime. Returns (archive path, sha256, bytes)."""
    runtime = Path(runtime)
    if not already_prepared(runtime):
        raise FileNotFoundError('That folder has no engines/, payload/ and voices_db.json: ' + str(runtime))
    verify(runtime)
    plain = Path(folder) / 'readspeaker-runtime.zip'
    with zipfile.ZipFile(str(plain), 'w', zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(p for p in runtime.rglob('*') if p.is_file()):
            zf.write(str(path), str(path.relative_to(runtime)).replace('\\', '/'))
    digest = hashlib.sha256()
    with open(plain, 'rb') as handle:
        for block in iter(lambda: handle.read(BLOCK), b''):
            digest.update(block)
    digest = digest.hexdigest()
    named = plain.with_name('readspeaker-runtime-' + digest[:12] + '.zip')
    plain.rename(named)
    return named, digest, named.stat().st_size


def write_manifest(name, digest, size, addresses=(), root=Path(__file__).parent):
    details = {'name': name, 'sha256': digest, 'bytes': size}
    if addresses:
        details['addresses'] = list(addresses)
    details['note'] = ('The pinned ReadSpeaker runtime. Builds restore it from the update bucket at '
                       'third-party/' + name + ', or from the addresses above. Reseed it with '
                       '--pack or --store after the voices change.')
    manifest_path(root).write_text(json.dumps(details, indent=2) + '\n', encoding='utf-8')
    return details


def write_pack(runtime, output, address=None, root=Path(__file__).parent):
    """Zip a prepared runtime to *output* and pin it, without needing bucket keys.
    Upload the file it writes to a GitHub release, then commit the manifest."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='VoiceCompanion-ReadSpeaker-') as folder:
        archive, digest, size = pack(runtime, folder)
        if output.is_dir():
            output = output / archive.name
        shutil.copy2(archive, output)
    addresses = []
    if address:
        addresses.append(address.rstrip('/') + '/' + output.name if address.endswith('/') else address)
    write_manifest(output.name, digest, size, addresses, root)
    print('ReadSpeaker runtime packed: ' + str(output), flush=True)
    print('sha256 ' + digest + ', ' + str(size) + ' bytes.', flush=True)
    if not addresses:
        print('Put this file where builds can reach it, add its address to the "addresses" list in '
              + MANIFEST + ', and commit that file.', flush=True)
    else:
        print('Upload that file to the release, then commit ' + MANIFEST + '.', flush=True)
    return output, digest, size


def store(runtime, root=Path(__file__).parent, store_factory=None, environ=os.environ):
    """Keep a prepared runtime in the update bucket and write the manifest. Returns its name."""
    from r2_storage import FOREVER, R2Store
    with tempfile.TemporaryDirectory(prefix='VoiceCompanion-ReadSpeaker-') as folder:
        archive, digest, size = pack(runtime, folder)
        keeper = (store_factory or R2Store.from_environment)(environ)
        key = PREFIX + archive.name
        keeper.upload(archive, key, cache_control=FOREVER)
        if keeper.sha256(key) != digest:
            raise ValueError('the stored copy did not pass verification')
    write_manifest(archive.name, digest, size, root=root)
    print('The ReadSpeaker runtime is now stored in the update bucket at ' + key + '.', flush=True)
    print('Commit ' + MANIFEST + ' so every build restores this runtime.', flush=True)
    return archive.name


def main(argv=sys.argv[1:]):
    if argv and argv[0] == '--store' and len(argv) == 2:
        try:
            store(argv[1])
        except Exception as exc:
            print(str(exc), file=sys.stderr, flush=True)
            return 1
        return 0
    if argv and argv[0] == '--pack' and len(argv) in (3, 4):
        try:
            write_pack(argv[1], argv[2], argv[3] if len(argv) == 4 else None)
        except Exception as exc:
            print(str(exc), file=sys.stderr, flush=True)
            return 1
        return 0
    if len(argv) != 1:
        print(__doc__)
        return 2
    try:
        fetch(argv[0])
    except NotSeeded as exc:
        print(str(exc), file=sys.stderr, flush=True)
        annotate('error', 'ReadSpeaker runtime not pinned yet', exc)
        return 1
    except Exception as exc:
        print(str(exc), file=sys.stderr, flush=True)
        annotate('error', 'ReadSpeaker runtime missing', exc)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
