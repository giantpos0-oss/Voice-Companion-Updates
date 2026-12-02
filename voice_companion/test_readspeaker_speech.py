"""Basic tests for the readspeaker_speech module (catalog parsing and voice lookup)."""
import json
import os
import tempfile
import unittest
from pathlib import Path


class TestReadSpeakerCatalog(unittest.TestCase):
    """Voice catalog parsing and lookup without the native DLLs."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='vc-readspeaker-test-')
        engines = Path(self.tmp) / 'engines'
        engines.mkdir()
        # Create a fake DLL so runtime_dir() finds the directory.
        (engines / 'vt_eng.dll').write_bytes(b'\x00')
        payload = Path(self.tmp) / 'payload'
        (payload / 'data-Julie' / 'G22').mkdir(parents=True)
        for name in ('w.bin', 'b.bin', 'd.bin'):
            (payload / 'data-Julie' / 'G22' / name).write_bytes(b'\x00')
        (payload / 'data-Sophie' / 'G22').mkdir(parents=True)
        for name in ('w.bin', 'b.bin', 'd.bin'):
            (payload / 'data-Sophie' / 'G22' / name).write_bytes(b'\x00')
        db = {
            'Julie': {
                'displayName': 'Julie Neural',
                'voiceName': 'Julie',
                'locale': 'en-US',
                'langCode': 'eng',
                'dllName': 'vt_eng.dll',
                'speakerId': 3,
                'folderName': 'data-Julie',
                'encoding': 'cp1252',
            },
            'Sophie': {
                'displayName': 'Sophie Neural',
                'voiceName': 'Sophie',
                'locale': 'en-US',
                'langCode': 'eng',
                'dllName': 'vt_eng.dll',
                'speakerId': 7,
                'folderName': 'data-Sophie',
                'encoding': 'cp1252',
            },
            'Mark': {
                'displayName': 'Mark Neural',
                'voiceName': 'Mark',
                'locale': 'en-US',
                'langCode': 'eng',
                'dllName': 'vt_eng.dll',
                'speakerId': 8,
                'folderName': 'data-Mark',
                'encoding': 'cp1252',
            },
        }
        (Path(self.tmp) / 'voices_db.json').write_text(json.dumps(db), encoding='utf-8')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_installed_voices_found(self):
        import readspeaker_speech as rs
        # Point the module at our test directory.
        rs._voices_db = None
        rs._runtime = None
        original = rs.runtime_dir
        rs.runtime_dir = lambda: Path(self.tmp)
        try:
            rs._load_db()
            voices = rs.installed_voices()
            names = {name for _, name in voices}
            self.assertIn('Julie', names)
            self.assertIn('Sophie', names)
            # Mark has no data folder on disk.
            self.assertNotIn('Mark', names)
        finally:
            rs.runtime_dir = original
            rs._voices_db = None
            rs._runtime = None

    def test_voice_meta_lookup(self):
        import readspeaker_speech as rs
        rs._voices_db = None
        rs._runtime = None
        original = rs.runtime_dir
        rs.runtime_dir = lambda: Path(self.tmp)
        try:
            rs._load_db()
            meta = rs.voice_meta('Julie')
            self.assertIsNotNone(meta)
            self.assertEqual(meta['speakerId'], 3)
            self.assertEqual(meta['dllName'], 'vt_eng.dll')
            self.assertIsNone(rs.voice_meta('NonExistent'))
        finally:
            rs.runtime_dir = original
            rs._voices_db = None
            rs._runtime = None

    def test_refresh_voices_populates_lists(self):
        import readspeaker_speech as rs
        rs._voices_db = None
        rs._runtime = None
        original = rs.runtime_dir
        rs.runtime_dir = lambda: Path(self.tmp)
        try:
            rs.refresh_voices()
            self.assertTrue(len(rs.VOICES) >= 2)
            self.assertEqual(rs.VOICES, rs.ALL_VOICES)
        finally:
            rs.runtime_dir = original
            rs._voices_db = None
            rs._runtime = None


if __name__ == '__main__':
    unittest.main()
