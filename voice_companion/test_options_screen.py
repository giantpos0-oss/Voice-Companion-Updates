"""Options as in Guide Connect (Will, December 13, 2026): categories, then options, then values.
Up and Down move, Enter opens or chooses, Escape goes back one level. A chosen value is saved at
once; there is no OK button. Spoken commands still work."""
import json
import unittest
from pathlib import Path
from unittest import mock

import companion
import options_screen
from test_core_email_fixes import CompanionTestCase


class OptionsScreenCase(CompanionTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, companion, 'SETTINGS_PANEL', None)
        companion.SETTINGS_PANEL = None
        # Saving applies every option to the app; each test starts from the same values.
        for name in ('VERBOSITY', 'SPEECH_RATE', 'SPEECH_PITCH', 'SPEECH_VOLUME', 'PUNCTUATION_LEVEL', 'INPUT_MODE',
                     'AI_VOICE_NAME', 'MAIN_MENU_INDEX'):
            patcher = mock.patch.object(companion, name, getattr(companion, name));patcher.start();self.addCleanup(patcher.stop)
        patcher = mock.patch.object(companion, 'PREFERENCES', dict(companion.PREFERENCES));patcher.start();self.addCleanup(patcher.stop)
        companion.VERBOSITY = 'high';companion.PREFERENCES['speak_hints'] = True;companion.MAIN_MENU_INDEX = None

    def key(self, key, mode):
        request = companion.navigation_key(key, mode)
        return companion.handle_keyboard(request, mode) if request else mode

    def keys(self, mode, *keys):
        for key in keys:
            mode = self.key(key, mode)
        return mode

    def saved(self):
        return json.loads((companion.APP / 'preferences.json').read_text(encoding='utf-8'))

    def open(self, mode='awake'):
        mode = companion.handle('options', mode)
        self.assertEqual(mode, 'settings')
        return mode


class LevelTests(OptionsScreenCase):
    def test_options_opens_on_the_categories(self):
        self.open()
        self.assertTrue(self.said[-1].startswith('Options. Verbosity options (V), 1 of 17.'), self.said[-1])
        self.assertIsInstance(companion.SETTINGS_PANEL, options_screen.OptionsScreen)

    def test_arrows_home_end_and_letters_move_through_the_categories(self):
        mode = self.open()
        self.assertEqual(self.key('Up', mode), 'settings')
        self.assertEqual(self.said[-1], 'Start of list.')
        self.key('Down', mode)
        self.assertEqual(self.said[-1], 'Voice options (V), 2 of 17.')
        self.key('End', mode)
        self.assertEqual(self.said[-1], 'Favorite apps (F), 17 of 17.')
        self.key('Down', mode)
        self.assertEqual(self.said[-1], 'End of list.')
        self.key('Letter:s', mode)
        self.assertEqual(self.said[-1], 'Synthesizer options (S), 3 of 17.')

    def test_enter_opens_a_category_then_an_option_then_enter_saves_a_value(self):
        mode = self.open()
        mode = self.key('Enter', mode)
        self.assertTrue(self.said[-1].startswith('Verbosity options. Verbosity, high, 1 of 8.'), self.said[-1])
        mode = self.key('Enter', mode)
        self.assertTrue(self.said[-1].startswith('Verbosity. high, 1 of 3.'), self.said[-1])
        self.key('Down', mode)
        self.assertEqual(self.said[-1], 'medium, 2 of 3.')
        self.assertEqual(companion.VERBOSITY, 'high')      # arrowing alone changes nothing
        mode = self.key('Enter', mode)
        self.assertEqual(mode, 'settings')
        self.assertEqual(self.said[-1], 'Verbosity, medium. Saved.')
        self.assertEqual(companion.VERBOSITY, 'medium')
        self.assertEqual(self.saved()['verbosity'], 'medium')   # saved at once, no OK
        self.assertEqual(companion.SETTINGS_PANEL.level, 'options')

    def test_a_check_box_offers_off_and_on(self):
        mode = self.keys(self.open(), 'Enter', 'Down')
        self.assertTrue(self.said[-1].startswith('Hints and help messages, on, 2 of 8.'), self.said[-1])
        mode = self.key('Enter', mode)
        self.assertTrue(self.said[-1].startswith('Hints and help messages. On, 2 of 2.'), self.said[-1])
        self.keys(mode, 'Up', 'Enter')
        self.assertEqual(self.said[-1], 'Hints and help messages, off. Saved.')
        self.assertIs(self.saved()['speak_hints'], False)

    def test_escape_goes_back_one_level_and_changes_nothing(self):
        mode = self.keys(self.open(), 'Enter', 'Enter', 'Down')
        mode = self.key('Escape', mode)
        self.assertEqual(self.said[-1], 'Not changed. Verbosity, high, 1 of 8.')
        self.assertEqual(companion.VERBOSITY, 'high')
        mode = self.key('Escape', mode)
        self.assertEqual(self.said[-1], 'Options. Verbosity options (V), 1 of 17.')
        mode = self.key('Escape', mode)
        self.assertEqual(mode, 'awake')
        self.assertEqual(self.said[-1], 'Options closed. Main menu. File manager (F), 1 of 15.')
        self.assertTrue(companion.SETTINGS_PANEL.closed.is_set())

    def test_closing_goes_back_where_options_was_opened(self):
        mode = self.open('note')
        self.assertEqual(self.key('Escape', mode), 'note')
        self.assertEqual(self.said[-1], 'Options closed. Back to your note.')

    def test_a_problem_keeps_the_old_value_and_says_why(self):
        mode = self.keys(self.open(), 'Enter', 'Enter', 'Down')
        with mock.patch.object(companion, 'apply_settings', side_effect=ValueError('Something is wrong.')):
            mode = self.key('Enter', mode)
        self.assertEqual(self.said[-1], 'Not saved: Something is wrong.')
        self.assertEqual(companion.SETTINGS_PANEL.session.values['verbosity'], 'high')
        self.assertEqual(companion.SETTINGS_PANEL.level, 'values')   # you can choose again

    def test_f1_is_help_with_options_and_escape_comes_back(self):
        mode = self.open()
        mode = self.key('F1', mode)
        self.assertEqual(mode, 'help')
        self.assertIn('Change Your Options', self.said[-1])
        self.assertFalse(companion.SETTINGS_PANEL.closed.is_set())
        for _ in range(3):
            mode = self.key('Escape', mode)
            if mode != 'help':break
        self.assertEqual(mode, 'settings')

    def test_the_window_shows_the_list_of_the_level(self):
        mode = self.keys(self.open(), 'Down')
        context = companion.app_context(mode)
        self.assertTrue(context['text'].startswith('Options\n'), context['text'])
        self.assertIn('> Voice options (V)', context['text'])
        self.assertTrue(context['menu_letters'])

    def test_the_window_is_never_disabled_for_options(self):
        source = (Path(__file__).parent / 'app_window.py').read_text(encoding='utf-8')
        self.assertNotIn("attributes('-disabled',mode=='settings')", source)

    def test_main_menu_closes_options(self):
        mode = self.open()
        self.assertEqual(companion.handle('main menu', mode), 'awake')
        self.assertTrue(self.said[-1].startswith('Options closed. Main menu.'), self.said[-1])


class VoiceTests(OptionsScreenCase):
    def test_a_setting_by_voice_is_saved_at_once(self):
        mode = self.open()
        self.assertEqual(companion.handle('Speech rate 5.', mode), 'settings')
        self.assertEqual(self.said[-1], 'Speech rate, 5. Saved.')
        self.assertEqual(companion.SPEECH_RATE, 5)
        self.assertEqual(companion.SETTINGS_PANEL.session.category_name(), 'Voice options')

    def test_categories_next_previous_and_go_back_by_voice(self):
        mode = self.open()
        companion.handle('Email options.', mode)
        self.assertTrue(self.said[-1].startswith('Email options. Email format, html, 1 of 8.'), self.said[-1])
        companion.handle('next', mode)
        self.assertTrue(self.said[-1].startswith('Sending account'), self.said[-1])
        companion.handle('go back', mode)
        self.assertEqual(self.said[-1], 'Options. Email options (E), 7 of 17.')
        self.assertEqual(companion.handle('close options', mode), 'awake')

    def test_on_and_off_for_the_check_box_you_are_on(self):
        mode = self.keys(self.open(), 'Enter', 'Down')
        companion.handle('off', mode)
        self.assertEqual(self.said[-1], 'Hints and help messages, off. Saved.')
        companion.handle('hints on', mode)
        self.assertEqual(self.said[-1], 'Hints and help messages, on. Saved.')

    def test_unknown_words_say_what_works(self):
        companion.handle('purple elephant', self.open())
        self.assertTrue(self.said[-1].startswith('Not an Options command.'), self.said[-1])

    def test_a_category_opens_straight_from_a_screen_menu(self):
        self.assertEqual(companion.open_settings('note', 'Notepad'), 'settings')
        self.assertTrue(self.said[-1].startswith('Notepad options. Open Notepad, 1 of 1.'), self.said[-1])


class TypedAndListTests(OptionsScreenCase):
    def test_a_typed_value_is_asked_for_in_the_answer_box(self):
        mode = companion.handle('Web browser options.', self.open())
        mode = self.key('End', mode)
        mode = self.key('Up', mode)
        self.assertTrue(self.said[-1].startswith('Download folder, blank'), self.said[-1])
        mode = self.key('Enter', mode)
        self.assertEqual(mode, 'task_input')
        self.assertIn('Type or say the new value', self.said[-1])
        mode = self.key('Escape', mode)
        self.assertEqual(mode, 'settings')
        self.assertTrue(self.said[-1].startswith('Canceled. Back to Web browser options. Download folder'), self.said[-1])

    def test_the_ai_key_is_private_and_never_taken_by_voice(self):
        mode = companion.handle('Synthesizer options.', self.open())
        mode = self.keys(mode, 'Down', 'Enter')
        self.assertEqual(mode, 'task_input')
        self.assertTrue(companion.app_context(mode).get('options_private'))
        mode = companion.handle('sk my secret key', mode)
        self.assertEqual(mode, 'task_input')
        self.assertTrue(any('never taken by voice' in said for said in self.said[-2:]), self.said[-2:])
        self.assertFalse(any('secret' in said for said in self.said))

    def test_favorite_apps_space_selects_and_saves_at_once(self):
        mode = self.keys(self.open(), 'End', 'Enter', 'Enter')
        self.assertEqual(companion.SETTINGS_PANEL.level, 'list')
        first = companion.SETTINGS_PANEL.editor.order[0]
        self.key('Space', mode)
        self.assertEqual(self.said[-1], first + ', selected.')
        self.assertTrue(companion.PREFERENCES.get(__import__('task_navigation').favorite_key(first)))
        self.key('Escape', mode)
        self.assertEqual(companion.SETTINGS_PANEL.level, 'options')

    def test_an_action_closes_options_and_runs(self):
        mode = companion.handle('Auto-update options.', self.open())
        mode = self.key('Down', mode)
        with mock.patch.object(companion, 'settings_action', return_value='awake') as run:
            self.assertEqual(self.key('Enter', mode), 'awake')
        run.assert_called_once_with('check_now', 'awake')
        self.assertTrue(companion.SETTINGS_PANEL.closed.is_set())


if __name__ == '__main__':
    unittest.main()
