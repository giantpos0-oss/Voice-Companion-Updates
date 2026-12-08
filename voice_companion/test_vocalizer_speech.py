"""Tests for vocalizer_speech and prepare_vocalizer (NVDA addon engine).

The engine itself (ve.dll) is Windows-only and cannot be loaded here, so these
tests cover the pure-Python contract that companion.py relies on: voice codes,
the rate/pitch mapping, runtime detection, the shared-player return types, and
the add-on extraction. Real synthesis is verified on Windows.
"""
import array
import io
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).parent))

import vocalizer_speech
import prepare_vocalizer


class TestVoiceCode(unittest.TestCase):
    def test_prefix(self):
        self.assertEqual(vocalizer_speech.PREFIX, 'vocalizer:')

    def test_voice_code(self):
        self.assertEqual(vocalizer_speech.voice_code('Allison'), 'vocalizer:Allison')

    def test_split_code(self):
        self.assertEqual(vocalizer_speech.split_code('vocalizer:Allison'), 'Allison')

    def test_split_code_roundtrip(self):
        for name in ('Allison', 'Serena', 'Daniel', 'Veena'):
            self.assertEqual(vocalizer_speech.split_code(vocalizer_speech.voice_code(name)), name)

    def test_split_code_rejects_other(self):
        with self.assertRaises(ValueError):
            vocalizer_speech.split_code('readspeaker:julie:g22')
        with self.assertRaises(ValueError):
            vocalizer_speech.split_code('espeak:en')


class TestSpeedPitch(unittest.TestCase):
    """Rate and pitch map exactly like ReadSpeaker, so switching feels the same."""

    def test_speed_zero(self):
        self.assertEqual(vocalizer_speech.speed_percent(0), 100)

    def test_speed_positive(self):
        s = vocalizer_speech.speed_percent(5)
        self.assertGreater(s, 100)
        self.assertLessEqual(s, 400)

    def test_speed_negative(self):
        s = vocalizer_speech.speed_percent(-5)
        self.assertGreater(s, 49)
        self.assertLess(s, 100)

    def test_speed_clamp(self):
        self.assertGreaterEqual(vocalizer_speech.speed_percent(-20), 50)
        self.assertLessEqual(vocalizer_speech.speed_percent(20), 400)

    def test_pitch_zero(self):
        self.assertEqual(vocalizer_speech.pitch_percent(0), 100)

    def test_pitch_range(self):
        self.assertGreaterEqual(vocalizer_speech.pitch_percent(-20), 50)
        self.assertLessEqual(vocalizer_speech.pitch_percent(20), 200)


class TestEngineFolder(unittest.TestCase):
    """The engine is 'set up' when lib/ and common/ exist; voices are separate."""

    def test_missing_returns_none(self):
        with patch.dict(os.environ, {'VC_VOCALIZER': '/nonexistent'}, clear=False):
            self.assertIsNone(vocalizer_speech.engine_folder('/nonexistent2'))

    def test_engine_present_without_voices(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / 'lib').mkdir()
            (Path(td) / 'common').mkdir()      # no voices yet — still "set up"
            self.assertEqual(vocalizer_speech.engine_folder(td), Path(td))
            self.assertEqual(vocalizer_speech.sdk_folder(td), Path(td))  # alias

    def test_lib_without_common_is_not_set_up(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / 'lib').mkdir()         # engine needs common/ too
            self.assertIsNone(vocalizer_speech.engine_folder(td))


class TestInstalledVoices(unittest.TestCase):
    def test_lists_from_folder_names_without_engine(self):
        with tempfile.TemporaryDirectory() as td:
            data = Path(td) / 'data'
            for slug in ('enu-Allison-PremiumHigh', 'eng-Kate-PremiumHigh', 'eni-Veena-PremiumHigh'):
                (data / 'voices' / slug).mkdir(parents=True)
            with patch.object(vocalizer_speech, 'data_folder', return_value=data), \
                 patch.dict(os.environ, {}, clear=True):
                voices = vocalizer_speech.installed_voices()
        names = [n for n, _ in voices]
        codes = [c for _, c in voices]
        self.assertIn('Vocalizer Allison (US English)', names)
        self.assertIn('Vocalizer Kate (British English)', names)
        self.assertIn('Vocalizer Veena (Indian English)', names)
        self.assertIn('vocalizer:Allison', codes)

    def test_empty_when_no_voices(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.object(vocalizer_speech, 'data_folder', return_value=Path(td)), \
                 patch.dict(os.environ, {}, clear=True):
                self.assertEqual(vocalizer_speech.installed_voices(), [])

    def test_name_and_accent_from_slug(self):
        self.assertEqual(vocalizer_speech._name_from_slug('enu-Allison-PremiumHigh'), ('Allison', 'US English'))
        self.assertEqual(vocalizer_speech._name_from_slug('ens-Fiona-PremiumHigh'), ('Fiona', 'Scottish English'))


class TestAvailableVoices(unittest.TestCase):
    def test_no_voices_returns_empty(self):
        with patch.object(vocalizer_speech, 'installed_voices', return_value=[]):
            self.assertEqual(vocalizer_speech.available_voices(), [])

    def test_lists_installed(self):
        rows = [('Vocalizer Allison (US English)', 'vocalizer:Allison')]
        with patch.object(vocalizer_speech, 'installed_voices', return_value=rows):
            self.assertEqual(vocalizer_speech.available_voices(), rows)

    def test_error_returns_empty(self):
        with patch.object(vocalizer_speech, 'installed_voices', side_effect=OSError('x')):
            self.assertEqual(vocalizer_speech.available_voices(), [])


class TestEngineConstruction(unittest.TestCase):
    def test_raises_without_folder(self):
        with patch.object(vocalizer_speech, 'sdk_folder', return_value=None):
            with self.assertRaises(vocalizer_speech.VocalizerError):
                vocalizer_speech.Engine()


class TestSynthesizeReturnType(unittest.TestCase):
    """The shared player does array.array('h', audio); Vocalizer must hand it bytes."""

    def test_pieces_false_returns_player_ready_bytes(self):
        fake = Mock()
        fake.synthesize.return_value = b'\x01\x00\x02\x00\x03\x00'
        with patch.object(vocalizer_speech, 'engine', return_value=fake), \
             patch('capital_feedback.pitch_for', return_value=0):
            out = vocalizer_speech.synthesize('hi', 0, 'vocalizer:Allison', 0, pieces=False)
        self.assertIsInstance(out, (bytes, bytearray))
        array.array('h', out)  # what the player does; must not raise

    def test_pieces_true_returns_generator(self):
        fake = Mock()
        fake.pieces.return_value = iter([b'\x01\x00'])
        with patch.object(vocalizer_speech, 'engine', return_value=fake), \
             patch('capital_feedback.pitch_for', return_value=0):
            out = vocalizer_speech.synthesize('hi', 0, 'vocalizer:Allison', 0, pieces=True)
        self.assertTrue(hasattr(out, '__next__'))

    def test_synthesize_without_engine_raises(self):
        with patch.object(vocalizer_speech, 'engine', return_value=None):
            with self.assertRaises(vocalizer_speech.VocalizerError):
                vocalizer_speech.synthesize('hi', 0, 'vocalizer:Allison', 0)


class TestIsEnglish(unittest.TestCase):
    def test_english_variants(self):
        for tlw in ('ENU', 'ENG', 'ENA', 'ENE', 'ENS', 'ENZ', 'ENI'):
            self.assertTrue(vocalizer_speech._is_english(tlw))

    def test_non_english(self):
        for tlw in ('FRF', 'GED', 'JPJ', 'SPE'):
            self.assertFalse(vocalizer_speech._is_english(tlw))


# --- prepare_vocalizer -------------------------------------------------------

def _driver_addon(path):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('manifest.ini', 'name = "Vocalizer Expressive 2 Driver"\nversion = 2026.05.14\n')
        z.writestr('synthDrivers/vocalizer_expressive2/ve2/lib/AMD64/ve.dll', b'MZ-ve')
        z.writestr('synthDrivers/vocalizer_expressive2/ve2/lib/AMD64/vplatform.dll', b'MZ-vp')
        z.writestr('synthDrivers/vocalizer_expressive2/ve2/lib/AMD64/msvcr110.dll', b'MZ-cr')
        z.writestr('synthDrivers/vocalizer_expressive2/ve2/lib/x86/ve.dll', b'MZ-ve32')
        z.writestr('synthDrivers/vocalizer_expressive2/ve2/common/clm.dat', b'\x00' * 8)
        z.writestr('synthDrivers/vocalizer_expressive2/ve2/common/lid.dat', b'\x00' * 8)
        z.writestr('synthDrivers/vocalizer_expressive2/ve2/__init__.py', b'# ignored')


def _voice_addon(path, manifest_name, lang='enu'):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('manifest.ini', 'name = %s\nversion = 2.2.121\n' % manifest_name)
        z.writestr('%s/speech/components/%s_voice.dat' % (lang, lang), b'\x11' * 16)
        z.writestr('%s/speech/ve/pipeline.hdr' % lang, b'hdr')
        z.writestr('doc/readme.html', b'<html>ignored</html>')


class TestPrepareVocalizer(unittest.TestCase):
    def test_driver_and_voices_extracted(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            _driver_addon(td / 'driver.NVDA-Addon')
            _voice_addon(td / 'allison.nvda-addon', 'vocalizer-expressive2-voice-enu-Allison-PremiumHigh')
            out = td / 'vocalizer'
            prepare_vocalizer.prepare(str(out), [str(td / 'driver.NVDA-Addon'), str(td / 'allison.nvda-addon')])
            self.assertTrue((out / 'lib' / 'AMD64' / 've.dll').is_file())
            self.assertTrue((out / 'lib' / 'x86' / 've.dll').is_file())
            self.assertTrue((out / 'common' / 'clm.dat').is_file())
            voice_dirs = [d.name for d in (out / 'voices').iterdir() if d.is_dir()]
            self.assertEqual(voice_dirs, ['enu-Allison-PremiumHigh'])
            self.assertTrue((out / 'voices' / 'enu-Allison-PremiumHigh' / 'enu' / 'speech' / 've' / 'pipeline.hdr').is_file())
            # The engine .py and the voice manifest/doc are not copied.
            self.assertFalse((out / 'lib' / 'AMD64' / '__init__.py').exists())
            self.assertFalse((out / 'voices' / 'enu-Allison-PremiumHigh' / 'manifest.ini').exists())
            self.assertFalse((out / 'voices' / 'enu-Allison-PremiumHigh' / 'doc').exists())

    def test_readspeaker_addon_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            _driver_addon(td / 'driver.NVDA-Addon')
            _voice_addon(td / 'allison.nvda-addon', 'vocalizer-expressive2-voice-enu-Allison-PremiumHigh')
            rs = td / 'readspeaker.nvda-addon'
            with zipfile.ZipFile(rs, 'w') as z:
                z.writestr('synthDrivers/ReadSpeaker/engines/vt_eng.dll', b'rs')
                z.writestr('synthDrivers/ReadSpeaker/voices_db.json', b'{}')
            out = td / 'vocalizer'
            prepare_vocalizer.prepare(str(out), [str(td / 'driver.NVDA-Addon'),
                                                 str(td / 'allison.nvda-addon'), str(rs)])
            voice_dirs = sorted(d.name for d in (out / 'voices').iterdir() if d.is_dir())
            self.assertEqual(voice_dirs, ['enu-Allison-PremiumHigh'])  # ReadSpeaker not treated as a voice

    def test_multiple_voices(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            _driver_addon(td / 'driver.NVDA-Addon')
            _voice_addon(td / 'a.nvda-addon', 'vocalizer-expressive2-voice-enu-Allison-PremiumHigh', 'enu')
            _voice_addon(td / 'k.nvda-addon', 'vocalizer-expressive2-voice-eng-Kate-PremiumHigh', 'eng')
            out = td / 'vocalizer'
            prepare_vocalizer.prepare(str(out), [str(p) for p in td.glob('*.NVDA-Addon')] +
                                                [str(p) for p in td.glob('*.nvda-addon')])
            voice_dirs = sorted(d.name for d in (out / 'voices').iterdir() if d.is_dir())
            self.assertEqual(voice_dirs, ['eng-Kate-PremiumHigh', 'enu-Allison-PremiumHigh'])

    def test_no_addons_raises(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                prepare_vocalizer.prepare(str(Path(td) / 'out'), [])

    def test_driver_without_voices_fails_verify(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            _driver_addon(td / 'driver.NVDA-Addon')
            with self.assertRaises(OSError):
                prepare_vocalizer.prepare(str(td / 'vocalizer'), [str(td / 'driver.NVDA-Addon')])

    def test_voices_without_driver_fails_verify(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            _voice_addon(td / 'allison.nvda-addon', 'vocalizer-expressive2-voice-enu-Allison-PremiumHigh')
            with self.assertRaises(OSError):
                prepare_vocalizer.prepare(str(td / 'vocalizer'), [str(td / 'allison.nvda-addon')])

    def test_path_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            _driver_addon(td / 'driver.NVDA-Addon')
            evil = td / 'evil.nvda-addon'
            with zipfile.ZipFile(evil, 'w') as z:
                z.writestr('manifest.ini', 'name = vocalizer-expressive2-voice-enu-Evil-PremiumHigh\n')
                z.writestr('enu/speech/ve/ok.hdr', b'ok')
                # A traversal attempt must not escape the voice folder.
                z.writestr('../../../escaped.dat', b'nope')
            out = td / 'vocalizer'
            prepare_vocalizer.prepare(str(out), [str(td / 'driver.NVDA-Addon'), str(evil)])
            self.assertFalse((td.parent / 'escaped.dat').exists())
            self.assertFalse((td / 'escaped.dat').exists())


if __name__ == '__main__':
    unittest.main()
