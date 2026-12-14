"""A stop request handled late by the key speech thread must never silence a reply that was
queued after it (Will, December 13, 2026: replies to voice commands, and the wake up and go to
sleep prompts, were cut off or never spoken with ReadSpeaker or eSpeak)."""
import queue
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ai_speech import AISpeech
from keyboard_speech import KeyboardSpeech


def shared_player():
    player = AISpeech.__new__(AISpeech)
    player.pending = queue.Queue(); player.lock = threading.RLock()
    player.generation = 0; player.paused = False; player._device = None; player.enabled = True
    return player


def worker_with(player):
    worker = KeyboardSpeech.__new__(KeyboardSpeech)
    worker.queue = queue.Queue(); worker.settings = ('', 0, 100, player, 0)
    worker.paused = False; worker.active = False; worker.quiet_until = 0
    worker.narration_interrupt = threading.Event(); worker.ai = None; worker.ctrl_down = False
    return worker


def run_worker(worker):
    worker.queue.put(None)
    with patch.dict(sys.modules, {'pythoncom': Mock(), 'win32com': Mock(),
                                  'win32com.client': SimpleNamespace(Dispatch=lambda name: Mock())}), \
            patch.object(sys, 'platform', 'linux'):
        worker.run()


def queued_text(player):
    items = []
    while not player.pending.empty():
        items.append(player.pending.get_nowait())
    return [item[1] for item in items if item and item[0] == player.generation]


class LateStopTests(unittest.TestCase):
    def test_reply_queued_after_a_stop_is_still_spoken(self):
        player = shared_player(); worker = worker_with(player)
        # companion.interrupt_speech(): the key speech thread is told to stop, the shared player
        # stops at once, and then the command's reply is queued.
        worker.interrupt(notify=False)
        player.interrupt()
        player.speak('Going to sleep. Say wake up when you need me.')
        run_worker(worker)   # the thread gets to its stop request only now
        self.assertEqual(queued_text(player), ['Going to sleep. Say wake up when you need me.'])

    def test_late_pause_never_holds_a_newer_reply(self):
        player = shared_player(); worker = worker_with(player)
        worker.control('pause')
        player.interrupt(); player.speak('Main menu.')
        run_worker(worker)
        self.assertFalse(player.paused)
        self.assertEqual(queued_text(player), ['Main menu.'])

    def test_stop_still_works_when_nothing_newer_was_said(self):
        player = shared_player(); worker = worker_with(player)
        player.speak('A long paragraph being read.')
        worker.interrupt(notify=False)
        run_worker(worker)
        self.assertEqual(queued_text(player), [])

    def test_pause_still_works_when_nothing_newer_was_said(self):
        player = shared_player(); worker = worker_with(player)
        player.speak('A long paragraph being read.')
        worker.control('pause')
        run_worker(worker)
        self.assertTrue(player.paused)


if __name__ == '__main__':
    unittest.main()
