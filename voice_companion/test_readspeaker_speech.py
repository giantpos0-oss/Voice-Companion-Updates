"""Tests for readspeaker_speech (NVDA addon engine)."""
import json
import os
import sys
import array
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).parent))

import readspeaker_speech


class TestVoiceCode(unittest.TestCase):
    def test_prefix(self):
        self.assertEqual(readspeaker_speech.PREFIX, 'readspeaker:')

    def test_voice_code(self):
        self.assertEqual(readspeaker_speech.voice_code('julie', 'g22'), 'readspeaker:julie:g22')

    def test_split_code(self):
        speaker, kind = readspeaker_speech.split_code('readspeaker:julie:g22')
        self.assertEqual(speaker, 'julie')
        self.assertEqual(kind, 'g22')

    def test_split_code_rejects_other(self):
        with self.assertRaises(ValueError):
            readspeaker_speech.split_code('espeak:en')


class TestSpeedPitch(unittest.TestCase):
    def test_speed_zero(self):
        self.assertEqual(readspeaker_speech.speed_percent(0), 100)

    def test_speed_positive(self):
        s = readspeaker_speech.speed_percent(5)
        self.assertGreater(s, 100)
        self.assertLessEqual(s, 400)

    def test_speed_negative(self):
        s = readspeaker_speech.speed_percent(-5)
        self.assertGreater(s, 49)
        self.assertLess(s, 100)

    def test_speed_clamp(self):
        self.assertGreaterEqual(readspeaker_speech.speed_percent(-20), 50)
        self.assertLessEqual(readspeaker_speech.speed_percent(20), 400)

    def test_pitch_zero(self):
        self.assertEqual(readspeaker_speech.pitch_percent(0), 100)

    def test_pitch_range(self):
        self.assertGreaterEqual(readspeaker_speech.pitch_percent(-20), 50)
        self.assertLessEqual(readspeaker_speech.pitch_percent(20), 200)


class TestSdkFolder(unittest.TestCase):
    def test_missing_returns_none(self):
        # Every place sdk_folder looks must be empty, the program's own folder
        # included. From 0.2.226 the build puts the bundled runtime there, so a
        # test that only emptied the environment passed by accident and hid the
        # bug where no installer carried the voices at all.
        with patch.dict(os.environ, {'VC_READSPEAKER': '/nonexistent'}, clear=False), \
                patch.object(readspeaker_speech, 'data_folder', return_value=Path('/nonexistent3')), \
                patch.object(readspeaker_speech, '_app_folder', return_value=Path('/nonexistent4')):
            result = readspeaker_speech.sdk_folder('/nonexistent2')
            self.assertIsNone(result)

    def test_valid_folder(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / 'engines').mkdir()
            (Path(td) / 'payload').mkdir()
            result = readspeaker_speech.sdk_folder(td)
            self.assertEqual(result, Path(td))


class TestAvailableVoices(unittest.TestCase):
    def test_no_sdk_returns_empty(self):
        # engine() keeps the engine it started, so an engine another test left
        # behind must be cleared here. On a build computer with the bundled
        # runtime this test otherwise reports the eight real voices.
        with patch.object(readspeaker_speech, 'sdk_folder', return_value=None), \
                patch.object(readspeaker_speech, '_ENGINE', None):
            self.assertEqual(readspeaker_speech.available_voices(), [])


class TestEngine(unittest.TestCase):
    def test_raises_without_folder(self):
        with patch.object(readspeaker_speech, 'sdk_folder', return_value=None):
            with self.assertRaises(readspeaker_speech.ReadSpeakerError):
                readspeaker_speech.Engine()

    def test_voices_from_db(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / 'engines').mkdir()
            (td / 'payload').mkdir()
            (td / 'payload' / 'data-Julie' / 'G22').mkdir(parents=True)
            (td / 'payload' / 'data-Julie' / 'G22' / 'w.bin').write_bytes(b'x')
            db = {
                'Julie': {
                    'locale': 'en-US', 'langCode': 'eng', 'dllName': 'vt_eng.dll',
                    'speakerId': 3, 'folderName': 'data-Julie', 'encoding': 'cp1252',
                },
            }
            (td / 'voices_db.json').write_text(json.dumps(db))
            engine = readspeaker_speech.Engine(td)
            voices = engine.voices()
            self.assertEqual(len(voices), 1)
            name, code, rate = voices[0]
            self.assertEqual(name, 'ReadSpeaker Julie')
            self.assertEqual(code, 'readspeaker:julie:g22')
            self.assertEqual(rate, 22050)

    def test_non_english_voices_excluded(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / 'engines').mkdir()
            (td / 'payload').mkdir()
            (td / 'payload' / 'data-Akira' / 'G22').mkdir(parents=True)
            (td / 'payload' / 'data-Akira' / 'G22' / 'w.bin').write_bytes(b'x')
            db = {
                'Akira': {
                    'locale': 'ja-JP', 'langCode': 'jpn', 'dllName': 'vt_jpn.dll',
                    'speakerId': 0, 'folderName': 'data-Akira', 'encoding': 'cp932',
                },
            }
            (td / 'voices_db.json').write_text(json.dumps(db))
            engine = readspeaker_speech.Engine(td)
            self.assertEqual(engine.voices(), [])


class TestSynthesizeReturnType(unittest.TestCase):
    """The shared player does array.array('h', audio); ReadSpeaker must hand it bytes."""

    def test_pieces_false_returns_player_ready_bytes(self):
        fake = Mock()
        fake.synthesize.return_value = b'\x01\x00\x02\x00\x03\x00'
        with patch.object(readspeaker_speech, 'engine', return_value=fake), \
             patch('capital_feedback.pitch_for', return_value=0):
            out = readspeaker_speech.synthesize('hi', 0, 'readspeaker:julie:g22', 0, pieces=False)
        self.assertIsInstance(out, (bytes, bytearray))
        array.array('h', out)  # this is what the player does; must not raise

    def test_pieces_true_returns_generator(self):
        fake = Mock()
        fake.pieces.return_value = iter([b'\x01\x00'])
        with patch.object(readspeaker_speech, 'engine', return_value=fake), \
             patch('capital_feedback.pitch_for', return_value=0):
            out = readspeaker_speech.synthesize('hi', 0, 'readspeaker:julie:g22', 0, pieces=True)
        self.assertTrue(hasattr(out, '__next__'))


class TestVoicesNoDuplicates(unittest.TestCase):
    def _engine_with_voices(self, td, names):
        td = Path(td)
        (td / 'engines').mkdir()
        (td / 'payload').mkdir()
        db = {}
        for n in names:
            (td / 'payload' / ('data-' + n) / 'G22').mkdir(parents=True)
            (td / 'payload' / ('data-' + n) / 'G22' / 'w.bin').write_bytes(b'x')
            db[n] = {'locale': 'en-US', 'langCode': 'eng', 'dllName': 'vt_eng.dll',
                     'speakerId': len(db), 'folderName': 'data-' + n, 'encoding': 'cp1252'}
        (td / 'voices_db.json').write_text(json.dumps(db))
        return readspeaker_speech.Engine(td)

    def test_no_duplicates_under_concurrent_calls(self):
        names = ['Beth', 'Erin', 'Julie', 'Kate', 'Mark', 'Paul', 'Samuel', 'Sophie']
        with tempfile.TemporaryDirectory() as td:
            engine = self._engine_with_voices(td, names)
            counts = []
            def call(): counts.append(len(engine.voices()))
            threads = [threading.Thread(target=call) for _ in range(8)]
            for t in threads: t.start()
            for t in threads: t.join()
            self.assertTrue(all(c == 8 for c in counts), counts)
            self.assertEqual(len(engine.voices()), 8)  # stable, no growth on re-call


class TestPrepare(unittest.TestCase):
    def test_pronunciations(self):
        result = readspeaker_speech.prepare('List the items', {'tags': True})
        self.assertIn('vtml_phoneme', result)

    def test_no_markup(self):
        result = readspeaker_speech.prepare('List the items', {'tags': False})
        self.assertEqual(result, 'List the items')


if __name__ == '__main__':
    unittest.main()
