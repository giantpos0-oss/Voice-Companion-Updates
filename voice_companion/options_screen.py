"""Options, as in Guide Connect (Will, December 13, 2026).

Options opens in the main window, like every other screen. It has three levels:

1. Categories: Up and Down move through them; Enter opens one.
2. Options of that category: Up and Down move; Enter opens one.
3. Values of that option: Up and Down move; Enter chooses. A check box has two values,
   Off and On. A list (combo box, radio buttons) shows its own values.

A chosen value is saved at once. There is no OK button. Escape goes back one level, and
from the categories it closes Options. A typed value (a folder, a key) is asked for in the
answer box; Favorite apps and the spoken email headers are lists of their own. Spoken
commands still work: "speech rate 5", "verbosity low", "email options", "next", "go back".

From October 2026 to December 13, 2026, Options was a separate Windows dialog
with OK and Cancel buttons.

`m` is the companion module. companion.py calls key() for keys and voice() for words.
"""
import copy
import threading

from menu_navigation import menu_label, next_match
from settings_model import CATEGORIES, fields

MODE = 'settings'
# Arrowing through these values says each one in the voice it would give (a preview).
VOICE_KEYS = ('rate', 'pitch', 'volume', 'engine', 'windows_voice', 'espeak_voice', 'readspeaker_voice', 'ai_voice')
TYPE_ANOTHER = 'Type another value'
CHECK_VALUES = ('Off', 'On')
# A text option asks in the answer box. Its answer comes back as this command.
TEXT_ANSWER = '@options_text:'
SECRET_ANSWER = '@options_secret:'

BACK_WORDS = ('go back', 'back', 'cancel', 'escape', 'previous level', 'up a level', 'never mind', 'nevermind')
CLOSE_WORDS = ('close options', 'close settings', 'cancel settings', 'exit options', 'exit settings', 'leave options',
               'leave settings', 'options closed')
ENTER_WORDS = ('enter', 'open', 'that one', 'select', 'choose', 'ok', 'okay', 'confirm', 'confirm that', 'save',
               'save settings', 'activate', 'click', 'open it')
READ_WORDS = ('read setting', 'say setting', 'read current setting', 'where am i', 'repeat', 'say that again')
CATEGORY_ALIASES = {'documents': 'word processor', 'documents options': 'word processor options', 'notes': 'notepad',
                    'notes options': 'notepad options', 'updates': 'auto-update', 'updates options': 'auto-update options',
                    'auto update': 'auto-update', 'auto update options': 'auto-update options',
                    'web browsing': 'web browser', 'web browsing options': 'web browser options',
                    'speech': 'voice', 'go to speech': 'voice', 'startup': 'startup and exit',
                    'startup options': 'startup and exit options', 'favorites': 'favorite apps'}


def short_label(field):
    """The name of an option, without the key hints some labels carry after a semicolon."""
    return field.label.split(';')[0].strip()


def plain(text):
    return ' '.join(str(text).casefold().replace(',', ' ').strip(' .!?').split())


class OptionsScreen:
    def __init__(self, m, session):
        self.m = m
        self.session = session
        self.level = 'categories'
        self.field_index = 0
        self.value_index = 0
        self.values = ()
        self.editor = None          # the headers or Favorite apps list, while it is open
        self.closed = threading.Event()

    # What is on the screen and what is said -------------------------------------------------

    def fields(self):
        return fields(self.session.category_name(), self.session.context)

    def field(self):
        found = self.fields()
        self.field_index = max(0, min(len(found) - 1, self.field_index))
        return found[self.field_index]

    def category_words(self, index=None):
        index = self.session.category if index is None else index
        return menu_label(CATEGORIES[index]) + ', ' + str(index + 1) + ' of ' + str(len(CATEGORIES)) + '.'

    def value_words(self, field):
        """The value of an option as it is said and shown: "on", "3", "blank", "hidden"."""
        value = self.session.values.get(field.key, False if field.kind == 'check' else '')
        if field.kind == 'check':
            return 'on' if value else 'off'
        if field.kind == 'password':
            return 'hidden'
        if field.kind == 'action':
            return ''
        if field.kind == 'apps':
            chosen = [name for name in self.apps_order() if self.session.values.get(__import__('task_navigation').favorite_key(name))]
            return ', '.join(chosen) if chosen else 'none chosen'
        text = str(value).strip()
        return text if text else ('none' if field.kind == 'choice' else 'blank')

    def apps_order(self):
        from task_navigation import favorite_order
        return favorite_order(self.session.values)

    def field_words(self, index=None):
        found = self.fields()
        index = self.field_index if index is None else index
        field = found[index]
        value = self.value_words(field)
        return short_label(field) + (', ' + value if value else '') + ', ' + str(index + 1) + ' of ' + str(len(found)) + '.'

    def choice_words(self, index=None):
        index = self.value_index if index is None else index
        return str(self.values[index]) + ', ' + str(index + 1) + ' of ' + str(len(self.values)) + '.'

    def hint(self, text):
        return self.m.hint(' ' + text) if hasattr(self.m, 'hint') else ' ' + text

    def lines(self):
        """The list shown in the window for the level you are on."""
        if self.level == 'categories':
            return [menu_label(name) for name in CATEGORIES], self.session.category
        if self.level == 'values':
            return [str(v) for v in self.values], self.value_index
        if self.level == 'list' and self.editor is not None:
            if hasattr(self.editor, 'line'):
                return [self.editor.line(i) for i in range(len(self.editor))], self.editor.index
            return [self.editor.label(i) for i in range(len(self.editor.order))], self.editor.index
        found = self.fields()
        return [short_label(f) + (': ' + self.value_words(f) if self.value_words(f) else '') for f in found], self.field_index

    def context(self, value):
        """The window shows the list of the level you are on."""
        items, index = self.lines()
        title = 'Options' if self.level == 'categories' else self.session.category_name()
        value['text'] = title + '\n' + '\n'.join(('> ' if i == index else '  ') + item for i, item in enumerate(items))
        value['menu_letters'] = self.level in ('categories', 'options', 'values') or (self.level == 'list' and hasattr(self.editor, 'letter'))
        value['options_level'] = self.level
        return value

    def say(self, text):
        self.m.speak(text)
        try:self.m.sync_app_context(MODE, True)
        except Exception:pass

    def where(self):
        """Where you are, said again."""
        if self.level == 'categories':
            return 'Options. ' + self.category_words()
        if self.level == 'values':
            return short_label(self.field()) + '. ' + self.choice_words()
        if self.level == 'list' and self.editor is not None:
            return short_label(self.field()) + '. ' + self.editor.label() + ('' if self.editor.label().endswith('.') else '.')
        return self.session.category_name() + '. ' + self.field_words()

    def opening(self, category=None):
        """What Options says when it opens."""
        if category:
            return self.open_category_named(category)
        self.say('Options. ' + self.category_words() + self.hint('Arrows move. Enter opens. Escape closes Options.'))
        return MODE

    # Moving ------------------------------------------------------------------------------------

    def move(self, step=None, edge=None, letter=None):
        """Up, Down, Home, End or a first letter, on whatever level is open."""
        if self.level == 'list' and self.editor is not None:
            return self.list_key({1: 'Down', -1: 'Up'}.get(step) or {'first': 'Home', 'last': 'End'}.get(edge) or letter or '')
        if self.level == 'categories':
            names, current = CATEGORIES, self.session.category
        elif self.level == 'values':
            names, current = tuple(str(v) for v in self.values), self.value_index
        else:
            names, current = tuple(short_label(f) for f in self.fields()), self.field_index
        if letter:
            target = next_match(names, current, letter)
            if target is None:
                self.say('Nothing starts with ' + letter.upper() + '.');return MODE
        elif edge:
            target = 0 if edge == 'first' else len(names) - 1
        else:
            target = current + step
        if target == current and not letter or not 0 <= target < len(names):
            self.say('Start of list.' if (step or 0) < 0 or edge == 'first' else 'End of list.');return MODE
        if self.level == 'categories':
            self.session.category = target;self.say(self.category_words())
        elif self.level == 'values':
            self.value_index = target;self.say_value()
        else:
            self.field_index = target;self.say(self.field_words())
        return MODE

    def say_value(self):
        """A value as you arrow to it. Voice settings are said in the voice they would give."""
        field = self.field()
        text = self.choice_words()
        if field.key in VOICE_KEYS and not getattr(self.m, 'TEXT_MODE', True):
            staged = dict(self.session.values)
            staged[field.key] = self.values[self.value_index]
            try:
                __import__('app_settings').preview_settings(self.m, staged, text)
                self.m.sync_app_context(MODE, True)
                return
            except Exception:
                pass
        self.say(text)

    # Enter and Escape -----------------------------------------------------------------------

    def enter(self):
        if self.level == 'categories':
            return self.open_category()
        if self.level == 'options':
            return self.open_field()
        if self.level == 'values':
            return self.choose()
        if self.level == 'list':
            return self.close_list()
        return MODE

    def back(self):
        """Escape: back one level; from the categories, Options closes."""
        __import__('app_settings').stop_preview(self.m)
        if self.level == 'values':
            self.level = 'options';self.say('Not changed. ' + self.field_words());return MODE
        if self.level == 'list':
            return self.close_list()
        if self.level == 'options':
            self.level = 'categories';self.say('Options. ' + self.category_words());return MODE
        return self.close()

    def close(self):
        """Close Options. Every change is already saved."""
        self.closed.set()
        return self.m.options_closed(MODE)

    def open_category(self, index=None):
        if index is not None:
            self.session.category = index
        self.level = 'options';self.field_index = 0
        self.say(self.session.category_name() + '. ' + self.field_words() + self.hint('Arrows move. Enter changes. Escape goes back.'))
        return MODE

    def open_category_named(self, name):
        wanted = plain(name).removeprefix('go to ').removeprefix('settings ').removeprefix('select ').removeprefix('open ')
        wanted = CATEGORY_ALIASES.get(wanted, wanted)
        index = next((i for i, n in enumerate(CATEGORIES) if wanted in (n.casefold(), n.removesuffix(' options').casefold())), None)
        if index is None:
            return None
        return self.open_category(index)

    def open_field(self):
        field = self.field()
        label = short_label(field)
        if field.kind == 'action':
            return self.run_action(field.key)
        if field.kind in ('check', 'choice', 'combo'):
            if field.kind == 'check':
                self.values = CHECK_VALUES
                current = CHECK_VALUES[1] if self.session.values.get(field.key) else CHECK_VALUES[0]
            else:
                self.values = tuple(field.choices) + ((TYPE_ANOTHER,) if field.kind == 'combo' else ())
                current = str(self.session.values.get(field.key, ''))
            if not self.values:
                self.say(label + '. There is nothing to choose yet.');return MODE
            self.value_index = next((i for i, v in enumerate(self.values) if str(v).casefold() == current.casefold()), 0)
            self.level = 'values'
            self.say(label + '. ' + self.choice_words() + self.hint('Arrows choose. Enter saves. Escape goes back.'))
            return MODE
        if field.kind in ('headers', 'apps'):
            if field.kind == 'headers':
                from email_headers import HeaderEditor
                self.editor = HeaderEditor(self.session)
                keys = 'Space turns a header on or off. Alt+Up or Alt+Down moves it.'
            else:
                from favorite_list import FavoriteList, HINT
                self.editor = FavoriteList(self.session)
                keys = HINT
            self.level = 'list'
            first = self.editor.label()
            self.say(label + '. ' + first + ('' if first.endswith('.') else '.') + self.hint(keys + ' Escape goes back.'))
            return MODE
        return self.ask_text(field)

    def ask_text(self, field):
        """A typed value: the answer box asks for it, as a name or a search does."""
        nav = self.m.task_navigation()
        secret = field.kind == 'password'
        nav.prompt = ((SECRET_ANSWER if secret else TEXT_ANSWER) + field.key + ' {value}', MODE, True)
        if secret:
            words = short_label(field) + '. Type it, then press Enter. It is private and never said. Enter with nothing typed keeps the saved one. Escape cancels.'
        else:
            now = self.value_words(field)
            words = short_label(field) + ', now ' + now + '. Type or say the new value, then press Enter. Escape cancels.'
        self.m.speak(words)
        return 'task_input'

    def text_answer(self, text):
        """The answer from the box: '@options_text:<key> <value>'."""
        key, _, value = text[len(TEXT_ANSWER):].partition(' ')
        self.level = 'options'
        field = next((f for f in self.fields() if f.key == key), None)
        if field is None:
            self.say('That option is not here any more.');return MODE
        if field.kind == 'combo' and not value.strip():
            self.say('Not changed. ' + self.field_words());return MODE
        self.save(field, value.strip())
        return MODE

    def secret(self, value):
        """A private value (the AI key): saved, never said or shown."""
        self.level = 'options'
        field = next((f for f in self.fields() if f.kind == 'password'), None)
        if field is None or not str(value).strip():
            self.say('Not changed. The saved key is kept.');return MODE
        self.save(field, str(value).strip(), private=True)
        return MODE

    def secret_spoken(self):
        """The AI key was said, not typed. It is never taken by voice; the box asks again."""
        self.level = 'options'
        field = next((f for f in self.fields() if f.kind == 'password'), None)
        self.m.speak('For privacy, the key is never taken by voice. Type it instead.')
        return self.ask_text(field) if field is not None else MODE

    def choose(self):
        field = self.field()
        value = self.values[self.value_index]
        if field.kind == 'combo' and value == TYPE_ANOTHER:
            self.level = 'options'
            return self.ask_text(field)
        if field.kind == 'check':
            value = value == 'On'
        if self.save(field, value):
            self.level = 'options'
        return MODE

    # Saving ---------------------------------------------------------------------------------

    def save(self, field, value, private=False):
        """Change one option and save every option at once, as OK did. On a problem the
        option goes back to what it was, and Options says why."""
        before = copy.deepcopy(self.session.values)
        __import__('app_settings').stop_preview(self.m)
        try:
            self.session.set(field.key, value)
            self.m.apply_settings(self.session.values)
        except Exception as exc:
            self.session.values = before
            self.session.context['engine'] = before.get('engine') or 'SAPI'
            self.say(self.m.options_save_failure(exc).replace('Settings were not saved', 'Not saved'))
            return False
        self.after_save()
        words = 'saved' if private else self.value_words(field)
        notice = self.m.take_window_option_notice() if hasattr(self.m, 'take_window_option_notice') else ''
        self.say(short_label(field) + ', ' + words + '. Saved.' + (' ' + notice.strip() if notice and notice.strip() else ''))
        return True

    def after_save(self):
        values = self.session.values
        # Blank keeps the saved key; "remove" is done once.
        values['api_key'] = '';values['remove_ai'] = False
        self.session.original = copy.deepcopy(values)
        keeper = getattr(self.m, 'MICROPHONE_KEEPER', None)
        if keeper is not None:
            keeper.wake.set()   # a new microphone level is used at once

    def list_key(self, key, control=False, alt=False):
        """A key in the spoken headers or Favorite apps list. Each change is saved at once."""
        editor = self.editor
        field = self.field()
        if hasattr(editor, 'keyboard'):
            words = editor.keyboard(key, control)
            changed = key == 'Space' or control
        else:
            changed = key == 'Space' or alt
            try:
                if key == 'Space':words = editor.toggle()
                elif alt and key in ('Up', 'Down'):words = editor.move(-1 if key == 'Up' else 1)
                elif key in ('Up', 'Down'):words = editor.select(-1 if key == 'Up' else 1)
                elif key in ('Home', 'End'):
                    editor.index = 0 if key == 'Home' else len(editor.order) - 1;words = editor.label()
                else:words = None
            except ValueError as exc:
                self.say(str(exc));return MODE
        if not words:
            return None
        if changed:
            try:
                self.m.apply_settings(self.session.values)
                self.after_save()
            except Exception as exc:
                self.say(self.m.options_save_failure(exc).replace('Settings were not saved', 'Not saved'));return MODE
        self.say(words + ('' if words.endswith('.') else '.'))
        return MODE

    def close_list(self):
        self.level = 'options';self.editor = None
        self.say(self.field_words())
        return MODE

    def run_action(self, key):
        """A button (Check for updates now, Add an email account...): Options closes and it runs."""
        self.closed.set()
        __import__('app_settings').stop_preview(self.m)
        return self.m.settings_action(key, self.m.SETTINGS_RETURN_MODE)

    # Keys and words -------------------------------------------------------------------------

    def key(self, key):
        """A key on the Options screen. Returns a mode, a command for the app, or None."""
        if key == 'F1':
            return 'help with options'
        if key == 'Escape':
            return self.back()
        if key == 'Enter':
            return self.enter()
        if self.level == 'list' and self.editor is not None:
            control = key.startswith('Ctrl+');alt = key.startswith('Alt+')
            plain_key = key.split('+')[-1]
            if plain_key.startswith('Letter:'):plain_key = plain_key[len('Letter:'):].upper()
            done = self.list_key(plain_key, control, alt)
            if done is not None:
                return done
        if key in ('Up', 'Left', 'ShiftTab'):
            return self.move(-1)
        if key in ('Down', 'Right', 'Tab'):
            return self.move(1)
        if key in ('Home', 'End'):
            return self.move(edge='first' if key == 'Home' else 'last')
        if key.startswith('Letter:') and len(key) == len('Letter:') + 1:
            return self.move(letter=key[-1])
        if key == 'Space' and self.level in ('categories', 'options', 'values'):
            return self.enter()
        if key in ('PageUp', 'Prior', 'PageDown', 'Next'):
            return self.move(edge='first' if key in ('PageUp', 'Prior') else 'last')
        # Every other key says what works here, so no key is silent.
        self.say('Not used in Options. Use the arrows and Enter. Escape goes back.' if self.level != 'categories' else
                 'Not used in Options. Use the arrows and Enter. Escape closes Options.')
        return MODE

    def voice(self, text):
        """Spoken words on the Options screen. None: not an Options command."""
        words = plain(text)
        if not words:
            return MODE
        if self.level == 'list' and self.editor is not None:
            done = self.list_voice(text, words)
            if done is not None:
                return done
        if words in CLOSE_WORDS:
            return self.close()
        if words in BACK_WORDS or words in ('settings menu', 'back to settings', 'back to options', 'options menu'):
            return self.back()
        if words in READ_WORDS:
            self.say(self.where());return MODE
        if words in ENTER_WORDS:
            return self.enter()
        if words in ('next', 'next item', 'next setting', 'next option', 'next category', 'down'):
            if words == 'next category' and self.level != 'categories':
                return self.step_category(1)
            return self.move(1)
        if words in ('previous', 'previous item', 'previous setting', 'previous option', 'previous category', 'up'):
            if words == 'previous category' and self.level != 'categories':
                return self.step_category(-1)
            return self.move(-1)
        if words in ('first item', 'start of list', 'top', 'first'):
            return self.move(edge='first')
        if words in ('last item', 'end of list', 'bottom', 'last'):
            return self.move(edge='last')
        if words in ('on', 'off', 'toggle', 'turn on', 'turn off', 'check', 'uncheck'):
            return self.switch(words)
        # An action by its words ("check for updates", "add account"): Options closes and it runs.
        action = next((key for key, said in self.session.context.get('actions', {}).items() if words == said), None)
        if action:
            return self.run_action(action)
        opened = self.open_category_named(words)
        if opened is not None:
            return opened
        short = {'hints on': ('speak_hints', True), 'hints off': ('speak_hints', False),
                 'turn hints on': ('speak_hints', True), 'turn hints off': ('speak_hints', False),
                 'turn on hints': ('speak_hints', True), 'turn off hints': ('speak_hints', False)}.get(words)
        if short:
            return self.voice_setting(*short)
        setting = self.session.voice_setting(text)
        if setting:
            return self.voice_setting(*setting)
        return None

    def list_voice(self, text, words):
        editor = self.editor
        if hasattr(editor, 'voice'):
            message = editor.voice(text)
            if message:
                return self.list_message(message, changed=words not in ('next', 'previous', 'first', 'last', 'next app', 'previous app', 'first app', 'last app'))
            return None
        try:
            if words in ('toggle header', 'enable or disable header', 'toggle', 'turn on', 'turn off', 'on', 'off'):
                return self.list_message(editor.toggle(), True)
            if words in ('move header up', 'move up', 'move header down', 'move down'):
                return self.list_message(editor.move(-1 if words.endswith('up') else 1), True)
            if words in ('next header', 'next', 'previous header', 'previous'):
                return self.list_message(editor.select(-1 if words.startswith('previous') else 1), False)
        except ValueError as exc:
            self.say(str(exc));return MODE
        return None

    def list_message(self, message, changed):
        if changed:
            try:
                self.m.apply_settings(self.session.values)
                self.after_save()
            except Exception as exc:
                self.say(self.m.options_save_failure(exc).replace('Settings were not saved', 'Not saved'));return MODE
        self.say(message + ('' if message.endswith('.') else '.'))
        return MODE

    def step_category(self, step):
        target = self.session.category + step
        if not 0 <= target < len(CATEGORIES):
            self.say('Start of list.' if step < 0 else 'End of list.');return MODE
        return self.open_category(target)

    def switch(self, words):
        """"On", "off" or "toggle" for the check box you are on."""
        if self.level not in ('options', 'values'):
            return None
        field = self.field()
        if field.kind != 'check':
            self.say(short_label(field) + ' is not a check box. Press Enter to change it.');return MODE
        now = bool(self.session.values.get(field.key))
        value = (not now) if words in ('toggle',) else words in ('on', 'turn on', 'check')
        if self.save(field, value):
            self.level = 'options'
        return MODE

    def voice_setting(self, key, value):
        """"Speech rate 5", "verbosity low": the option is changed and saved, and Options moves to it."""
        from settings_model import all_fields
        field = next((f for f in all_fields(self.session.context) if f.key == key), None)
        if field is None:
            return None
        for index, name in enumerate(CATEGORIES):
            found = fields(name, self.session.context)
            spot = next((i for i, f in enumerate(found) if f.key == key), None)
            if spot is not None:
                self.session.category, self.field_index = index, spot
                break
        self.level = 'options'
        self.save(field, value)
        return MODE

    def cancel(self):
        """Close without a word (another screen takes over). Changes are already saved."""
        self.closed.set()

    def command(self, text):
        """Older callers ("@options:Email") send a category name or spoken words here."""
        return self.voice(text)
