import contextlib
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import fetch_readspeaker
from fetch_readspeaker import NotSeeded, fetch, store, write_pack
from r2_storage import MemoryStore

FEED = 'https://updates.example.org/voice-companion-update.json'


class Body:
    def __init__(self, data): self.data = data
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self, size=-1):
        part, self.data = (self.data, b'') if size < 0 else (self.data[:size], self.data[size:])
        return part


def runtime_archive():
    """A zip shaped like a prepared runtime: one engine, one voice, the shared dictionaries."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as zf:
        zf.writestr('engines/vt_eng.dll', 'engine')
        zf.writestr('payload/data-Beth/G22/voice', 'voice')
        zf.writestr('payload/data-common/dict-eng/words', 'words')
        zf.writestr('voices_db.json', '{"Beth": {}}')
    return data.getvalue()


class FetchReadSpeakerTests(unittest.TestCase):
    """Every installer must carry the ReadSpeaker voices. Builds with no .nvda-addon files
    restore the pinned runtime from the update bucket, and the checksum is always checked."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'update-settings.json').write_text(json.dumps({'manifest_url': FEED}))
        self.destination = self.root / 'readspeaker'
        self.archive = runtime_archive()
        self.digest = hashlib.sha256(self.archive).hexdigest()
        self.name = 'readspeaker-runtime-' + self.digest[:12] + '.zip'
        self.address = 'https://updates.example.org/third-party/' + self.name
        self.sites = {}
        self.requests = []

    def pin(self, sha256=None, size=None, name=None, addresses=()):
        (self.root / 'readspeaker-runtime.json').write_text(json.dumps({
            'name': self.name if name is None else name,
            'sha256': self.digest if sha256 is None else sha256,
            'bytes': len(self.archive) if size is None else size,
            'addresses': list(addresses)}))

    def opener(self, request, timeout=None):
        self.requests.append(request.full_url)
        if request.full_url not in self.sites:
            raise OSError('HTTP Error 404: Not Found')
        return Body(self.sites[request.full_url])

    def run_fetch(self, keeper=None):
        factory = None if keeper is None else (lambda environ: keeper)
        with contextlib.redirect_stdout(io.StringIO()):
            return fetch(self.destination, self.root, self.opener, factory, {})

    def test_the_pinned_runtime_is_restored_from_the_bucket(self):
        self.pin(); self.sites[self.address] = self.archive
        self.assertEqual(self.run_fetch(), self.address)
        self.assertEqual(self.requests, [self.address])
        self.assertTrue((self.destination / 'engines' / 'vt_eng.dll').is_file())
        self.assertTrue((self.destination / 'payload' / 'data-Beth' / 'G22' / 'voice').is_file())
        self.assertTrue((self.destination / 'payload' / 'data-common' / 'dict-eng' / 'words').is_file())
        self.assertTrue((self.destination / 'voices_db.json').is_file())

    def test_a_runtime_already_prepared_from_addons_is_kept_and_nothing_is_downloaded(self):
        self.pin()
        (self.destination / 'engines').mkdir(parents=True)
        (self.destination / 'engines' / 'vt_eng.dll').write_text('engine')
        (self.destination / 'payload' / 'data-Beth').mkdir(parents=True)
        (self.destination / 'voices_db.json').write_text('{}')
        self.assertIsNone(self.run_fetch())
        self.assertEqual(self.requests, [])

    def test_a_different_checksum_is_refused_and_nothing_is_unpacked(self):
        self.pin(sha256=hashlib.sha256(b'something else').hexdigest())
        self.sites[self.address] = self.archive
        with self.assertRaises(RuntimeError) as caught:
            self.run_fetch()
        self.assertIn('checksum differs', str(caught.exception))
        self.assertFalse(self.destination.exists())

    def test_a_different_size_is_refused(self):
        self.pin(size=len(self.archive) + 1)
        self.sites[self.address] = self.archive
        with self.assertRaises(RuntimeError) as caught:
            self.run_fetch()
        self.assertIn('size differs', str(caught.exception))

    def test_an_incomplete_runtime_is_refused(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as zf:
            zf.writestr('engines/vt_eng.dll', 'engine')
            zf.writestr('voices_db.json', '{}')
        self.archive = data.getvalue()
        self.digest = hashlib.sha256(self.archive).hexdigest()
        self.name = 'readspeaker-runtime-' + self.digest[:12] + '.zip'
        self.address = 'https://updates.example.org/third-party/' + self.name
        self.pin(); self.sites[self.address] = self.archive
        with self.assertRaises(OSError):
            self.run_fetch()

    def test_a_build_stops_clearly_when_the_runtime_was_never_pinned(self):
        (self.root / 'readspeaker-runtime.json').write_text(json.dumps({'name': '', 'sha256': ''}))
        with self.assertRaises(NotSeeded) as caught:
            self.run_fetch()
        self.assertIn('--store', str(caught.exception))
        self.assertEqual(self.requests, [])

    def test_a_missing_manifest_stops_the_build(self):
        with self.assertRaises(NotSeeded):
            self.run_fetch()

    def test_paths_that_climb_out_of_the_folder_are_left_out(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as zf:
            zf.writestr('engines/vt_eng.dll', 'engine')
            zf.writestr('payload/data-Beth/G22/voice', 'voice')
            zf.writestr('payload/data-common/dict-eng/words', 'words')
            zf.writestr('voices_db.json', '{}')
            zf.writestr('../escaped.txt', 'no')
        self.archive = data.getvalue()
        self.digest = hashlib.sha256(self.archive).hexdigest()
        self.name = 'readspeaker-runtime-' + self.digest[:12] + '.zip'
        self.address = 'https://updates.example.org/third-party/' + self.name
        self.pin(); self.sites[self.address] = self.archive
        self.assertEqual(self.run_fetch(), self.address)
        self.assertFalse((self.root / 'escaped.txt').exists())

    def test_storing_a_prepared_runtime_pins_it_for_every_later_build(self):
        (self.destination / 'engines').mkdir(parents=True)
        (self.destination / 'engines' / 'vt_eng.dll').write_text('engine')
        (self.destination / 'payload' / 'data-Beth').mkdir(parents=True)
        (self.destination / 'payload' / 'data-Beth' / 'voice').write_text('voice')
        (self.destination / 'payload' / 'data-common').mkdir(parents=True)
        (self.destination / 'voices_db.json').write_text('{}')
        keeper = MemoryStore()
        with contextlib.redirect_stdout(io.StringIO()):
            name = store(self.destination, self.root, lambda environ: keeper, {})
        pinned = json.loads((self.root / 'readspeaker-runtime.json').read_text())
        self.assertEqual(pinned['name'], name)
        self.assertTrue(name.startswith('readspeaker-runtime-') and name.endswith('.zip'))
        self.assertEqual(len(pinned['sha256']), 64)
        self.assertGreater(pinned['bytes'], 0)
        self.assertIn(('upload', 'third-party/' + name), keeper.log)
        self.assertEqual(keeper.objects['third-party/' + name][:2], b'PK')


    def test_a_release_asset_is_used_when_the_bucket_has_nothing_and_is_then_copied_there(self):
        release = 'https://github.com/example/releases/download/v1/' + self.name
        self.pin(addresses=[release])
        self.sites[release] = self.archive
        keeper = MemoryStore()
        self.assertEqual(self.run_fetch(keeper), release)
        self.assertEqual(self.requests, [self.address, release])
        self.assertTrue((self.destination / 'engines' / 'vt_eng.dll').is_file())
        self.assertIn(('upload', 'third-party/' + self.name), keeper.log)
        self.assertEqual(keeper.objects['third-party/' + self.name], self.archive)

    def test_the_bucket_copy_is_not_uploaded_again(self):
        self.pin(addresses=['https://github.com/example/releases/download/v1/' + self.name])
        self.sites[self.address] = self.archive
        keeper = MemoryStore()
        self.assertEqual(self.run_fetch(keeper), self.address)
        self.assertEqual(keeper.log, [])

    def test_a_runtime_that_fails_everywhere_names_every_address_it_tried(self):
        release = 'https://github.com/example/releases/download/v1/' + self.name
        self.pin(addresses=[release])
        with self.assertRaises(RuntimeError) as caught:
            self.run_fetch()
        self.assertIn(self.address, str(caught.exception))
        self.assertIn(release, str(caught.exception))

    def test_packing_pins_the_runtime_without_needing_bucket_keys(self):
        (self.destination / 'engines').mkdir(parents=True)
        (self.destination / 'engines' / 'vt_eng.dll').write_text('engine')
        (self.destination / 'payload' / 'data-Beth').mkdir(parents=True)
        (self.destination / 'payload' / 'data-Beth' / 'voice').write_text('voice')
        (self.destination / 'payload' / 'data-common').mkdir(parents=True)
        (self.destination / 'voices_db.json').write_text('{}')
        out = self.root / 'packed'
        release = 'https://github.com/example/releases/download/v1/'
        with contextlib.redirect_stdout(io.StringIO()):
            written, digest, size = write_pack(self.destination, out, release, self.root)
        self.assertTrue(written.is_file())
        self.assertEqual(written.read_bytes()[:2], b'PK')
        pinned = json.loads((self.root / 'readspeaker-runtime.json').read_text())
        self.assertEqual(pinned['name'], written.name)
        self.assertEqual(pinned['sha256'], digest)
        self.assertEqual(pinned['bytes'], size)
        self.assertEqual(pinned['addresses'], [release + written.name])


if __name__ == '__main__':
    unittest.main()
