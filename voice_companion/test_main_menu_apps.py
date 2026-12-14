"""Every app is its own main menu item (Will, December 13, 2026).

Office tools, Organizer, Web tools and Shut down or restart are gone. Enter on an item opens
its app; Escape out of the app comes back to the same item. Saying an app's name still opens
it from anywhere, and the old group names land on their first app."""
import unittest
from unittest import mock

import companion
from test_core_email_fixes import CompanionTestCase


class MainMenuAppTests(CompanionTestCase):
    def setUp(self):
        super().setUp()
        for name, value in dict(TASK_NAV=None, NAMED_LIST=None, OPEN_NOTE=None, OFFICE_RETURN=False,
                                MAIN_MENU_INDEX=None, MAIN_MENU_LEAD='').items():
            p = mock.patch.object(companion, name, value); p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(companion, 'note_buffer', []); p.start(); self.addCleanup(p.stop)

    def key(self, key, mode):
        request = companion.navigation_key(key, mode)
        return mode if request is None else companion.handle(request, mode)

    def on(self, command):
        mode = companion.handle('@main_menu', 'awake', typed=True)
        companion.MAIN_MENU_INDEX = companion.main_menu_index(command)
        return mode

    def test_enter_opens_each_app_and_escape_comes_back_to_it(self):
        for command, opened in (('word processor', 'word_processor'), ('notepad', 'notepad_menu'),
                                ('document reader', 'reader_menu'), ('media menu', 'media_menu')):
            with self.subTest(command=command):
                mode = self.key('Enter', self.on(command))
                self.assertEqual(mode, opened)
                for _ in range(5):
                    mode = self.key('Escape', mode)
                    if mode == 'awake':
                        break
                self.assertEqual(mode, 'awake')
                self.assertEqual(companion.MAIN_MENU_INDEX, companion.main_menu_index(command))
                name = companion.MAIN_MENU_CHOICES[companion.MAIN_MENU_INDEX][0]
                self.assertTrue(self.said[-1].startswith('Main menu. ' + name), self.said[-1])

    def test_main_menu_from_an_app_goes_to_the_first_item(self):
        mode = self.key('Enter', self.on('notepad'))
        self.assertEqual(companion.handle('Main menu.', mode), 'awake')
        self.assertEqual(companion.MAIN_MENU_INDEX, 0)

    def test_email_with_no_account_cancel_stays_on_email(self):
        mode = self.key('Enter', self.on('email'))
        self.assertTrue(companion.account_setup)
        mode = self.key('Escape', mode)
        self.assertEqual(mode, 'awake')
        self.assertTrue(self.said[-1].startswith('Account setup canceled. Main menu. Email (E), 4 of'), self.said[-1])

    def test_an_app_that_cannot_open_keeps_you_on_its_item(self):
        mode = self.on('calendar')
        cannot_open = lambda m, text, mode, typed: (m.speak('Thunderbird is not set up yet.'), 'awake')[1] \
            if m.normalized_command(text) == 'calendar' else None
        with mock.patch('calendar_screen.handle', side_effect=cannot_open):
            mode = self.key('Enter', mode)
        self.assertEqual(mode, 'awake')
        self.assertEqual(self.said[-1], 'Thunderbird is not set up yet.')
        self.assertEqual(companion.MAIN_MENU_INDEX, companion.main_menu_index('calendar'))

    def test_shut_down_and_restart_still_ask_first(self):
        for command, question in (('shut down computer', 'Shut down the computer?'),
                                  ('restart computer', 'Restart the computer?')):
            self.assertEqual(self.key('Enter', self.on(command)), 'power_confirm')
            self.assertIn(question, self.said[-1])
            self.assertEqual(companion.handle('no', 'power_confirm'), 'awake')

    def test_direct_commands_still_work_from_the_main_menu(self):
        self.assertEqual(companion.handle('notepad', 'awake'), 'notepad_menu')
        self.assertEqual(companion.handle('file manager', 'awake'), 'files')
        self.assertEqual(companion.handle('restart computer', 'awake'), 'power_confirm')


if __name__ == '__main__':
    unittest.main()
