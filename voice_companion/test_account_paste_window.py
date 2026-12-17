"""Control+V pastes the Yahoo app password into the setup box, in the real window.

On the main menu and some other screens, Control+V went to the app as a key. The app
said "Yahoo setup is open" and nothing was pasted (Will, December 17, 2026).
"""
from real_window_tests import real_window
import time
import unittest

from test_mailbox_letters_window import MailboxLetterWindowTests


@real_window
class AccountPasteWindowTests(MailboxLetterWindowTests):
    def paste(self, mode, step='password'):
        self.screen(mode=mode, account_entry=step, account_private=step == 'password', menu_letters=False)
        self.call(lambda: (self.window.typed.delete(0, 'end'), self.window.root.clipboard_clear(),
                           self.window.root.clipboard_append('abcdabcdabcdabcd')))
        self.press('v', 4)
        self.assertTrue(self.wait(lambda: self.typed() == 'abcdabcdabcdabcd'), (mode, self.typed()))
        time.sleep(.1)
        self.assertNotIn('Ctrl+V', self.requests(), mode)

    def test_control_v_pastes_the_app_password_on_every_screen(self):
        for mode in ('awake', 'word_processor', 'files', 'favorites_menu', 'mailbox', 'email_draft'):
            with self.subTest(mode=mode):
                self.paste(mode)

    def test_control_v_pastes_the_address_too(self):
        self.paste('awake', step='address')

    # The letters test of the parent class is not about setup.
    test_a_letter_in_the_folder_list_moves_in_the_list = None
    test_without_a_list_the_email_keys_are_unchanged = None


if __name__ == '__main__':
    unittest.main()
