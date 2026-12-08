"""Tests for vocalizer_store (on-demand voice catalog + downloader) and
build_vocalizer_catalog (the tool that builds and uploads the catalog).

Real HTTPS and the Vocalizer engine are not used here. The downloader's network
call is mocked; everything else (validation, checksum, safe extraction, install,
the catalog tool's zip/catalog output) runs for real.
"""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))

import vocalizer_speech
import vocalizer_store
import prepare_vocalizer
import build_vocalizer_catalog


def _voice_zip_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('enu/speech/ve/pipeline.hdr', b'hdr')
        z.writestr('enu/speech/components/voice.dat', b'\x11' * 64)
    return buf.getvalue()


class _FakeResponse(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


HOST = 'https://updates.voicecompanionapp.com/voices/vocalizer/'


def _catalog(blob):
    sha = hashlib.sha256(blob).hexdigest()
    return {'base_url': HOST,
            'voices': [{'name': 'Allison', 'slug': 'enu-Allison-PremiumHigh',
                        'file': 'enu-Allison-PremiumHigh.zip', 'size': len(blob),
                        'sha256': sha, 'accent': 'US English'}]}


class TestCatalogValidation(unittest.TestCase):
    def test_valid(self):
        clean = vocalizer_store._validate_catalog(_catalog(_voice_zip_bytes()),
                                                  vocalizer_store.DEFAULT_CATALOG_URL)
        self.assertEqual(clean['voices'][0]['code'], 'vocalizer:Allison')
        self.assertTrue(clean['voices'][0]['url'].startswith(HOST))

    def test_off_host_base_rejected(self):
        bad = _catalog(_voice_zip_bytes())
        bad['base_url'] = 'https://evil.example.com/x/'
        with self.assertRaises(vocalizer_store.VoiceStoreError):
            vocalizer_store._validate_catalog(bad, vocalizer_store.DEFAULT_CATALOG_URL)

    def test_bad_checksum_entry_dropped(self):
        bad = _catalog(_voice_zip_bytes())
        bad['voices'][0]['sha256'] = 'xyz'
        clean = vocalizer_store._validate_catalog(bad, vocalizer_store.DEFAULT_CATALOG_URL)
        self.assertEqual(clean['voices'], [])

    def test_file_with_path_dropped(self):
        bad = _catalog(_voice_zip_bytes())
        bad['voices'][0]['file'] = '../escape.zip'
        clean = vocalizer_store._validate_catalog(bad, vocalizer_store.DEFAULT_CATALOG_URL)
        self.assertEqual(clean['voices'], [])


class TestDownload(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.data = Path(self.tmp) / 'data'
        self.data.mkdir()
        self._orig_data = vocalizer_speech.data_folder
        vocalizer_speech.data_folder = lambda: self.data
        self._resets = []
        self._orig_reset = vocalizer_speech.reset_engine
        vocalizer_speech.reset_engine = lambda: self._resets.append(1)

    def tearDown(self):
        vocalizer_speech.data_folder = self._orig_data
        vocalizer_speech.reset_engine = self._orig_reset

    def _entry(self, blob):
        return vocalizer_store._validate_catalog(_catalog(blob),
                                                 vocalizer_store.DEFAULT_CATALOG_URL)['voices'][0]

    def test_download_installs_and_resets_engine(self):
        blob = _voice_zip_bytes()
        entry = self._entry(blob)
        with patch('urllib.request.urlopen', return_value=_FakeResponse(blob, entry['url'])):
            slug = vocalizer_store.download_voice(entry)
        self.assertEqual(slug, 'enu-Allison-PremiumHigh')
        self.assertTrue((self.data / 'voices' / slug / 'enu' / 'speech' / 've' / 'pipeline.hdr').is_file())
        self.assertEqual(vocalizer_speech.installed_voices(),
                         [('Vocalizer Allison (US English)', 'vocalizer:Allison')])
        self.assertEqual(self._resets, [1])

    def test_checksum_mismatch_rejected_and_nothing_left(self):
        blob = _voice_zip_bytes()
        entry = self._entry(blob)
        entry['sha256'] = '0' * 64
        with patch('urllib.request.urlopen', return_value=_FakeResponse(blob, entry['url'])):
            with self.assertRaises(vocalizer_store.VoiceStoreError):
                vocalizer_store.download_voice(entry)
        self.assertFalse((self.data / 'voices' / entry['slug']).exists())
        # No leftover temp files in the voices root.
        leftovers = [p for p in (self.data / 'voices').iterdir()] if (self.data / 'voices').is_dir() else []
        self.assertEqual(leftovers, [])

    def test_oversize_rejected(self):
        blob = _voice_zip_bytes()
        entry = self._entry(blob)
        entry['size'] = 1  # server sends more than promised
        with patch('urllib.request.urlopen', return_value=_FakeResponse(blob, entry['url'])):
            with self.assertRaises(vocalizer_store.VoiceStoreError):
                vocalizer_store.download_voice(entry)
        self.assertFalse((self.data / 'voices' / entry['slug']).exists())

    def test_canceled(self):
        blob = _voice_zip_bytes()
        entry = self._entry(blob)
        with patch('urllib.request.urlopen', return_value=_FakeResponse(blob, entry['url'])):
            with self.assertRaises(vocalizer_store.VoiceStoreError):
                vocalizer_store.download_voice(entry, canceled=lambda: True)

    def test_remove_voice(self):
        blob = _voice_zip_bytes()
        entry = self._entry(blob)
        with patch('urllib.request.urlopen', return_value=_FakeResponse(blob, entry['url'])):
            vocalizer_store.download_voice(entry)
        self.assertTrue(vocalizer_store.remove_voice('vocalizer:Allison'))
        self.assertEqual(vocalizer_speech.installed_voices(), [])

    def test_catalog_falls_back_to_cache(self):
        # Write a cached catalog, then make the network fail; catalog() should use the cache.
        cache = vocalizer_store._cache_path()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(_catalog(_voice_zip_bytes())), encoding='utf-8')
        with patch('urllib.request.urlopen', side_effect=OSError('offline')):
            data = vocalizer_store.catalog()
        self.assertEqual([v['code'] for v in data['voices']], ['vocalizer:Allison'])


class TestCatalogTool(unittest.TestCase):
    def _voice_addon(self, path, manifest_name, lang='enu'):
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('manifest.ini', 'name = %s\n' % manifest_name)
            z.writestr('%s/speech/ve/pipeline.hdr' % lang, b'hdr')
            z.writestr('%s/speech/components/voice.dat' % lang, b'\x22' * 50)
            z.writestr('doc/readme.html', b'<html>skip</html>')

    def test_build_produces_catalog_and_zips_the_store_accepts(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            self._voice_addon(td / 'a.nvda-addon', 'vocalizer-expressive2-voice-enu-Allison-PremiumHigh', 'enu')
            self._voice_addon(td / 'k.nvda-addon', 'vocalizer-expressive2-voice-eng-Kate-PremiumHigh', 'eng')
            out = td / 'out'
            catalog = build_vocalizer_catalog.build([td / 'a.nvda-addon', td / 'k.nvda-addon'], out, base_url=HOST)
            # catalog.json written, two voices, each zip present with matching checksum
            written = json.loads((out / 'catalog.json').read_text())
            self.assertEqual(len(written['voices']), 2)
            for entry in written['voices']:
                blob = (out / entry['file']).read_bytes()
                self.assertEqual(len(blob), entry['size'])
                self.assertEqual(hashlib.sha256(blob).hexdigest(), entry['sha256'])
            # The store validates the tool's own catalog, and the manifest/doc are not inside the zip.
            clean = vocalizer_store._validate_catalog(written, vocalizer_store.DEFAULT_CATALOG_URL)
            self.assertEqual(sorted(v['code'] for v in clean['voices']),
                             ['vocalizer:Allison', 'vocalizer:Kate'])
            allison = next(v for v in written['voices'] if v['name'] == 'Allison')
            with zipfile.ZipFile(out / allison['file']) as zf:
                names = zf.namelist()
            self.assertNotIn('manifest.ini', names)
            self.assertFalse(any(n.startswith('doc/') for n in names))
            self.assertTrue(any(n.endswith('pipeline.hdr') for n in names))


if __name__ == '__main__':
    unittest.main()
