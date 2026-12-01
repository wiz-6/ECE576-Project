"""Collection statistics and the interactive stage-one workflow."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import threading
import unittest
from unittest.mock import patch

import numpy as np
import pygame

from analysis import CaptureCancelled, welch_t
from assessment_ui import collect_batch
from chip import LeakyChip, SBOX
from session import Game
from terminal import Terminal


class BatchTests(unittest.TestCase):
    def test_batch_statistics_and_single_trace(self):
        class Recorder:
            def __init__(self):
                self.traces, self.inputs = [], []
            def get_trace(self, plaintext, key):
                self.inputs.append((plaintext, key))
                trace = np.arange(200, dtype=float) + len(self.inputs)
                self.traces.append(trace)
                return trace
        chip = Recorder()
        batch = collect_batch(chip, 42, 5, 'fixed', 7)
        np.testing.assert_allclose(batch['first'], chip.traces[0])
        np.testing.assert_allclose(batch['mean'], np.mean(chip.traces, axis=0))
        np.testing.assert_allclose(batch['variance'], np.var(chip.traces, axis=0, ddof=1))
        self.assertEqual(chip.inputs, [(7, 42)] * 5)
        batch = collect_batch(chip, 42, 1, 'fixed', 255)
        self.assertIsNone(batch['variance'])
        np.testing.assert_equal(batch['first'], batch['mean'])
        collect_batch(chip, 42, 100, 'random', 7)
        self.assertGreater(len(set(p for p, _ in chip.inputs[-100:])), 1)
        self.assertTrue(all(0 <= p <= 255 and k == 42 for p, k in chip.inputs))
        cancelled = threading.Event()
        cancelled.set()
        with self.assertRaises(CaptureCancelled):
            collect_batch(chip, 42, 5, 'fixed', 7, cancelled)


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        self.terminal = Terminal(lambda value: self.game.submit(value))
        self.game = Game(self.terminal)
        self.game.submit('bench-student')
        self.ui = self.terminal.assessment_ui

    def tearDown(self):
        self.terminal.cancel_event.set()
        self.terminal.executor.shutdown(wait=True, cancel_futures=True)
        pygame.quit()

    def capture(self):
        self.ui.take()
        self.terminal.analysis_future.result(timeout=10)
        self.terminal.poll_analysis()
        self.ui.started -= 2001

    def test_default_capture_animation_validation_and_progression(self):
        self.assertEqual(self.ui.mode, 'fixed')
        self.assertEqual(self.ui.fields['count'], '1')
        self.capture()
        self.ui.send()
        self.capture()
        self.ui.send()
        with self.assertRaisesRegex(ValueError, 'at least 2'):
            self.ui.run_test()
        self.ui.slots = [0, 0]
        with self.assertRaisesRegex(ValueError, 'different collections'):
            self.ui.run_test()
        chip = next(i + 1 for i, c in enumerate(self.game.chips) if isinstance(c, LeakyChip))
        self.ui.choose_chip(chip)
        self.ui.fields['count'] = '1000'
        key = self.game.secret_key & 255
        self.ui.fields['plaintext'] = str(next(p for p in range(256) if SBOX[p ^ key].bit_count() == 0))
        self.capture()
        with patch('pygame.time.get_ticks', return_value=self.ui.started + 1000):
            self.assertEqual(self.ui.fraction(), .5)
            self.assertTrue(self.ui.busy())
            self.ui.send()  # Cannot send a partially displayed acquisition.
            self.assertNotIn(self.ui.selected, self.ui.slots)
        self.ui.send()
        self.ui.mode = 'random'
        self.capture()
        self.ui.send()
        self.ui.fields['threshold'] = 'nan'
        with self.assertRaises(ValueError):
            self.ui.run_test()
        self.ui.fields['threshold'] = '4.5'
        self.ui.run_test()
        a, b = [self.ui.collections[i] for i in self.ui.slots]
        np.testing.assert_allclose(self.ui.result['values'], welch_t(a['mean'], a['variance'], b['mean'], b['variance'], 1000, 1000))
        self.assertGreater(self.ui.result['crossings'], 0)
        self.ui.page = 'ttest'
        for size in ((960, 640), (1280, 900), (640, 480)):
            self.terminal.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            for page in ('capture', 'ttest', 'help'):
                self.ui.page = page
                self.terminal.draw()
        self.ui.fields['sample'] = str(self.game.chips[chip - 1].leak_index)
        self.ui.action(self.ui.submit_guess)
        self.assertEqual(self.game.stage, 1)
        self.assertEqual(self.game.selected, chip)
        self.assertEqual(self.game.sample, int(self.ui.fields['sample']))

    def test_input_fields_and_scaled_clicks(self):
        self.terminal.draw()
        rect, key = next((r, k) for r, k in self.ui.field_rects if k == 'count')
        width, height = self.terminal.screen.get_size()
        self.terminal.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
            pos=(rect.centerx * width // 960, 40 + (rect.centery - 40) * (height - 40) // 720)))
        self.terminal.handle_event(pygame.event.Event(pygame.TEXTINPUT, text='50'))
        self.assertEqual(self.ui.fields['count'], '50')
        self.assertEqual(self.terminal.input, '')
        self.ui.collections = [
            dict(chip=1, count=2, mode='fixed', plaintext=0,
                 mean=np.ones(200), variance=np.ones(200)),
            dict(chip=2, count=2, mode='random', plaintext=None,
                 mean=np.zeros(200), variance=np.ones(200))]
        self.ui.slots = [0, 1]
        self.ui.run_test()
        np.testing.assert_allclose(self.ui.result['values'], np.ones(200))
        self.assertEqual([g['chip'] for g in self.ui.result['groups']], [1, 2])
        self.assertEqual(self.game.tests, {})
        self.ui.page = 'ttest'
        self.terminal.draw()

    def test_named_distribution_dropdown_selection_scroll_and_dismissal(self):
        for i in range(12):
            c = dict(chip=i % 2 + 1, count=1000, mode='fixed', plaintext=i)
            c['name'] = self.ui.collection_name(c, i + 1)
            self.ui.collections.append(c)
        self.assertEqual(self.ui.description(0), 'C001 · Chip 1 · Fixed PT 0x00 · 1,000 traces')
        random = dict(chip=4, count=1, mode='random', plaintext=None)
        self.assertEqual(self.ui.collection_name(random, 13), 'C013 · Chip 4 · Random PT 0–255 · 1 trace')
        self.ui.switch_page('ttest')
        self.terminal.draw()
        self.ui.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(150, 205)))
        self.assertEqual(self.ui.dropdown, 0)
        self.terminal.draw()
        rect, index = self.ui.dropdown_rows[3]
        self.ui.result = {'old': True}
        self.ui.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))
        self.assertEqual(self.ui.slots[0], index)
        self.assertIsNone(self.ui.result)
        self.assertIsNone(self.ui.dropdown)
        self.ui.open_dropdown(1, (116, 238, 812, 36))
        self.ui.event(pygame.event.Event(pygame.MOUSEWHEEL, y=-20))
        self.terminal.draw()
        self.assertEqual(self.ui.dropdown_offset, 5)
        rect, index = self.ui.dropdown_rows[-1]
        self.ui.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))
        self.assertEqual(self.ui.slots[1], 11)
        self.ui.open_dropdown(1, (116, 238, 812, 36))
        self.ui.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_UP))
        self.ui.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        self.assertEqual(self.ui.slots[1], 10)
        self.ui.open_dropdown(0, (116, 190, 812, 36))
        self.ui.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertIsNone(self.ui.dropdown)
        self.ui.open_dropdown(0, (116, 190, 812, 36))
        self.ui.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(5, 650)))
        self.assertIsNone(self.ui.dropdown)
        self.ui.switch_page('capture')
        self.ui.open_dropdown('capture', (312, 190, 616, 36))
        self.assertTrue(all(self.ui.collections[i]['chip'] == 1 for i in self.ui.dropdown_options()))
        for size in ((960, 640), (640, 480), (1280, 900)):
            self.terminal.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            self.terminal.draw()
            self.assertGreater(self.ui.dropdown_bounds.top, 40)
            self.assertLessEqual(self.ui.dropdown_bounds.bottom, 680)
