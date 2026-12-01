"""Exercise profiling controls against actual game progression and capture jobs."""
import contextlib
import io
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import threading
import unittest
from unittest.mock import patch

import numpy as np
import pygame

import chip
from analysis import checkpoint
from session import Game
from terminal import Terminal


class ProfileUITests(unittest.TestCase):
    def setUp(self):
        self.previous_rng = chip.rng
        chip.rng = np.random.default_rng(100)
        self.terminal = Terminal(lambda value: self.game.submit(value))
        self.game = Game(self.terminal)
        with contextlib.redirect_stdout(io.StringIO()):
            self.game.submit('profile-ui-student')
            self.number = next(i + 1 for i, c in enumerate(self.game.chips) if isinstance(c, chip.LeakyChip))
            self.game.submit('set t-threshold 4.5')
            self.game.submit('set num-fixed-traces 2')
            self.game.submit('set num-random-traces 2')
            self.game.submit(f'run-ttest {self.number}')
        self.finish()
        self.sample = self.game.chips[self.number - 1].leak_index
        with contextlib.redirect_stdout(io.StringIO()):
            self.game.submit(f'submit-chip-guess {self.number} {self.sample}')
        self.ui = self.terminal.profile_ui

    def tearDown(self):
        self.terminal.cancel_event.set()
        self.terminal.executor.shutdown(wait=True, cancel_futures=True)
        pygame.quit()
        chip.rng = self.previous_rng

    def finish(self):
        self.terminal.analysis_future.result(timeout=5)
        self.terminal.poll_analysis()

    def settings(self, inputs, trials='300'):
        self.ui.fields.update(key='0x2b', plaintexts=inputs, trials=trials)
        for setting, field in [('profile-key', 'key'), ('profile-plaintexts', 'plaintexts'), ('profile-trials', 'trials')]:
            self.ui.action(lambda setting=setting, field=field: self.ui.apply(setting, field))

    def test_graphical_profile_workflow_and_read_only_review(self):
        self.assertEqual(self.game.stage, 1)
        self.assertIs(self.terminal.stage_ui(), self.ui)
        self.assertEqual(self.game.sample, self.sample)
        self.ui.action(self.ui.build)
        self.assertIn('Apply your key', self.ui.message)
        self.ui.fields['key'] = '256'
        self.ui.action(lambda: self.ui.apply('profile-key', 'key'))
        self.assertIsNone(self.game.profile_key)
        self.settings('0', '30')
        self.ui.action(self.ui.build)
        self.finish()
        self.assertEqual(sum(self.game.profile['counts']), 30)
        self.ui.action(self.ui.submit)
        self.assertEqual(self.game.stage, 1)
        self.assertIn('rejected', self.ui.message)
        self.ui.fields['trials'] = '300'
        self.ui.action(self.ui.build)
        self.assertIsNone(self.terminal.analysis_future)  # Unsaved draft settings block capture.
        inputs = [next(p for p in range(256) if chip.SBOX[p ^ 0x2b].bit_count() == hw) for hw in range(9)]
        self.settings(', '.join(map(str, inputs)))
        self.ui.action(self.ui.build)
        self.finish()
        self.assertTrue(self.game.profile['monotonic'])
        self.assertEqual(self.game.stage, 1)
        for size in ((960, 640), (1280, 900), (640, 480)):
            self.terminal.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            for page in ('profile', 'labels', 'help'):
                self.ui.switch_page(page)
                self.terminal.draw()
        self.ui.action(self.ui.submit)
        self.assertTrue(self.game.profile_submitted)
        self.assertEqual(self.game.stage, 2)
        accepted = self.game.profile
        self.game.navigate_stage(1)
        self.ui.switch_page('profile')
        self.terminal.draw()
        self.assertEqual(self.ui.field_rects, [])
        self.ui.action(self.ui.clear)
        self.assertIs(self.game.profile, accepted)
        self.game.navigate_stage(2)
        self.assertEqual(self.game.stage, 2)

    def test_cancel_preserves_profile_and_updates_feedback(self):
        self.settings('0', '20')
        self.ui.action(self.ui.build)
        self.finish()
        previous = self.game.profile
        entered = threading.Event()
        def blocked_capture(*args):
            cancel = args[-2]
            entered.set()
            cancel.wait(timeout=3)
            checkpoint(cancel, None, 0, 1)
        with patch('session.build_profile', side_effect=blocked_capture):
            self.ui.action(self.ui.build)
            self.assertTrue(entered.wait(timeout=1))
            self.game.navigate_stage(0)
            self.assertEqual(self.game.stage, 1)
            self.ui.action(self.terminal.cancel_job)
            from analysis import CaptureCancelled
            with self.assertRaises(CaptureCancelled):
                self.terminal.analysis_future.result(timeout=5)
            self.terminal.poll_analysis()
        self.assertIs(self.game.profile, previous)
        self.assertIn('cancelled', self.ui.message)
        self.assertFalse(self.ui.busy())
        self.ui.action(self.ui.clear)
        self.assertIsNone(self.game.profile)
        self.assertEqual(self.game.profile_key, 0x2b)

    def test_scaled_inputs_do_not_reach_terminal(self):
        self.terminal.screen = pygame.display.set_mode((640, 480), pygame.RESIZABLE)
        self.terminal.draw()
        rect, _ = next((r, key) for r, key in self.ui.field_rects if key == 'plaintexts')
        self.terminal.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
            pos=(rect.centerx * 640 // 960, 40 + (rect.centery - 40) * 440 // 720)))
        self.terminal.handle_event(pygame.event.Event(pygame.TEXTINPUT, text='2,8,10-19'))
        self.assertEqual(self.ui.fields['plaintexts'], '2,8,10-19')
        self.assertEqual(self.terminal.input, '')

    def test_inspectable_profile_labels_use_real_captured_observations(self):
        self.settings('0, 17, 255', '20')
        self.ui.action(self.ui.build)
        self.finish()
        examples = self.game.profile['examples']
        self.assertEqual([e['plaintext'] for e in examples], [0, 17, 255])
        for example in examples:
            self.assertEqual(example['key'], 43)
            self.assertEqual(example['xor'], example['plaintext'] ^ 43)
            self.assertEqual(example['sbox'], chip.SBOX[example['xor']])
            self.assertEqual(example['bits'], f'{example["sbox"]:08b}')
            self.assertEqual(example['hw'], example['bits'].count('1'))
            self.assertTrue(np.isfinite(example['power']))
            self.assertEqual(example['sample'], self.sample)
        self.ui.switch_page('labels')
        for value in ('17', '0xff', 'bad', '1'):
            self.ui.fields['example'] = value
            self.terminal.draw()
        self.settings('2,17', '20')
        self.ui.action(self.ui.build)
        self.finish()
        self.assertEqual(set(e['plaintext'] for e in self.game.profile['examples']), {0, 2, 17, 255})
