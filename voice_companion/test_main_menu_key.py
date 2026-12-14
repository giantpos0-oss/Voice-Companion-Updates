"""F1 is help for the screen you are on, from every screen (Will, December 13, 2026, as in Guide
Connect). From November 6 to December 13, 2026, F1 went to the main menu. Now Escape, pressed
enough times, goes back to the main menu, and saying Main menu goes straight there.
Control+F1 opens Favorite apps. Print Screen stays with Windows for screenshots.

Main menu is the same by voice or key, so a document still asks to save first."""
import unittest
from unittest import mock

import companion
from test_core_email_fixes import CompanionTestCase


class MainMenuKeyTests(CompanionTestCase):
    def test_f1_asks_for_help_on_this_screen(self):
        expected = {'awake': 'help', 'document': 'help with documents', 'word_processor': 'help with documents',
                    'email_draft': 'help with writing email', 'note': 'help with notepad',
                    'mailbox': 'help with email', 'web': 'help with web', 'files': 'file manager help',
                    'local_media': 'help with media player', 'media_menu': 'help with media player',
                    'file_reader': 'help with document reader', 'help': 'help with using help',
                    'media': 'help with radio'}
        for mode, command in expected.items():
            with self.subTest(mode=mode):
                self.assertEqual(companion.navigation_key('F1', mode), command)
                # A second quick press is the same help, never the main menu.
                self.assertEqual(companion.navigation_key('Double:F1', mode), command)

    def test_it_reaches_the_main_menu_and_says_so_once(self):
        for mode in ('awake', 'note', 'files', 'local_media', 'media_menu', 'word_processor', 'settings', 'help'):
            with self.subTest(mode=mode):
                self.said.clear()
                self.assertEqual(companion.handle('@main_menu', mode, typed=True), 'awake')
                # Once, alone or after what just happened ("Note saved. Main menu..."), in one message.
                self.assertEqual(sum(said.count(companion.MAIN_MENU_PROMPT) for said in self.said), 1, self.said)

    def test_a_document_asks_to_save_first(self):
        document = self.open_document()
        companion.INPUT_MODE = 'dictation'
        companion.handle('Dinner is at six.', 'document')
        self.assertEqual(companion.handle('@main_menu', 'document', typed=True), 'document_save')
        self.assertIn('Dinner is at six.', companion.document_text(document))

    def test_it_works_in_an_open_alt_menu(self):
        mode = companion.handle(companion.navigation_key('Alt', 'note'), 'note')
        self.assertTrue(companion.screen_menu().is_open('note'))
        # F1 in an open menu is help for that screen, and the menu closes.
        self.assertEqual(companion.navigation_key('F1', mode), 'help with notepad')
        self.assertEqual(companion.handle(companion.navigation_key('F1', mode), mode, typed=True), 'help')
        self.assertFalse(companion.screen_menu().is_open('help'))

    def test_print_screen_is_left_for_screenshots(self):
        self.assertNotEqual(companion.navigation_key('Print', 'awake'), '@main_menu')

    def test_main_menu_keys_use_one_modifier(self):
        import input_parity
        self.assertEqual({key: input_parity.screen_command(key, 'awake') for key in ('Ctrl+V', 'Ctrl+M', 'Ctrl+G', 'Ctrl+T')},
                         {'Ctrl+V': 'what version', 'Ctrl+M': 'what mode', 'Ctrl+G': 'open user guides', 'Ctrl+T': 'start tutorial'})
        # The old keys still work, and Control+V still pastes into a typed command.
        self.assertEqual(input_parity.screen_command('Ctrl+Shift+V', 'awake'), 'what version')
        self.assertEqual(input_parity.screen_key('awake', 'v', 4, {}), 'Ctrl+V')
        self.assertIsNone(input_parity.screen_key('awake', 'v', 4, {}, typed_text='open'))

    def test_f1_is_help_during_account_setup(self):
        with mock.patch.object(companion, 'ACCOUNT_ENTRY', {'step': 'email'}):
            self.assertEqual(companion.navigation_key('F1', 'awake'), 'help')

    def test_saying_main_menu_still_goes_there(self):
        for mode in ('note', 'files', 'help', 'media_menu'):
            with self.subTest(mode=mode):
                self.said.clear()
                self.assertEqual(companion.handle('main menu', mode), 'awake')
                self.assertIn('Main menu.', ' '.join(self.said))


if __name__ == '__main__':
    unittest.main()
