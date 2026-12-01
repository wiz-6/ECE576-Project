"""Graphical target acquisition, candidate inspection, and game completion."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import pygame

import chip
from analysis import CaptureCancelled, checkpoint
import test_profile_ui as profile_tests


class RecoveryUITests(unittest.TestCase):
    finish = profile_tests.ProfileUITests.finish
    settings = profile_tests.ProfileUITests.settings
    tearDown = profile_tests.ProfileUITests.tearDown

    def setUp(self):
        profile_tests.ProfileUITests.setUp(self)
        inputs = [next(p for p in range(256) if chip.SBOX[p ^ 0x2b].bit_count() == hw) for hw in range(9)]
        self.settings(','.join(map(str, inputs)), '300')
        self.ui.action(self.ui.build)
        self.finish()
        self.ui.action(self.ui.submit)
        self.ui = self.terminal.recovery_ui

    def capture(self):
        self.ui.fields.update(plaintexts='0-255', count='1024')
        self.ui.action(self.ui.apply_inputs)
        self.ui.action(self.ui.capture)
        self.finish()

    def test_capture_inspection_export_win_and_review(self):
        self.assertEqual(self.game.stage, 2)
        self.assertIs(self.terminal.stage_ui(), self.ui)
        self.assertIsNone(self.game.attack)
        self.ui.action(self.ui.capture)
        self.assertIsNone(self.terminal.analysis_future)
        self.ui.fields.update(plaintexts='0-255', count='4')
        self.ui.action(self.ui.apply_inputs)
        self.ui.action(self.ui.capture)
        self.assertIn('every selected plaintext', self.ui.message)
        self.capture()
        attack = self.game.attack
        self.assertEqual(attack['selected_inputs'], list(range(256)))
        self.assertEqual(attack['count'], 1024)
        self.assertEqual(self.ui.chart()['candidate'], attack['ranking'][0])
        self.ui.open_dropdown('trace', (312, 238, 616, 36))
        self.ui.select_distribution(7)
        self.assertEqual(self.ui.chart()['index'], 7)
        self.ui.open_dropdown('candidate', (312, 190, 616, 36))
        self.assertEqual(len(self.ui.dropdown_options()), 256)
        self.ui.select_distribution(attack['ranking'][8])
        self.assertEqual(self.ui.chart()['candidate'], attack['ranking'][8])
        self.assertEqual(self.ui.chart()['index'], 7)
        self.ui.dropdown = 'trace'
        self.assertIn('PT 0x07', self.ui.description(7))
        self.ui.dropdown = None
        self.ui.fields['guess'] = str((self.game.secret_key + 1) & 255)
        self.ui.action(self.ui.submit_key)
        self.assertFalse(self.game.completed)
        self.assertIn('not the secret', self.ui.message)
        self.ui.fields['guess'] = str(self.game.secret_key & 255)
        self.ui.action(self.ui.submit_key)
        self.assertTrue(self.game.completed)
        self.assertEqual(self.game.stage, 3)
        self.assertIs(self.terminal.stage_ui(), self.ui)
        self.ui.open_dropdown('candidate', (312, 190, 616, 36))
        self.ui.select_distribution(attack['ranking'][1])
        self.assertEqual(self.ui.chart()['candidate'], attack['ranking'][1])
        self.ui.open_dropdown('trace', (312, 238, 616, 36))
        self.ui.select_distribution(3)
        self.assertEqual(self.ui.chart()['index'], 3)
        self.ui.inspect_candidate(attack['ranking'][2])
        self.assertEqual(self.ui.chart()['candidate'], attack['ranking'][2])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'student evidence.json'
            self.ui.fields['export'] = str(path)
            self.ui.action(self.ui.export)
            report = json.loads(path.read_text())
            self.assertTrue(report['completed'])
            self.assertNotIn('secret_key', report)
            self.ui.action(self.ui.export)
            self.assertIn('already exists', self.ui.message)
        self.ui.action(self.ui.capture)
        self.assertIs(self.game.attack, attack)
        self.assertIsNone(self.terminal.analysis_future)
        self.ui.action(lambda: self.ui.command('restart-game'))
        self.assertEqual(self.game.stage, 0)
        self.assertEqual(self.terminal.unlocked_stage, 0)
        self.assertIsNone(self.game.attack)

    def test_cancel_preserves_attack_and_feedback(self):
        self.capture()
        previous = self.game.attack
        entered = threading.Event()
        def blocked(chip, key, profile, count, cancel, progress, inputs):
            entered.set()
            cancel.wait(timeout=3)
            checkpoint(cancel, None, 0, 1)
        with patch('session.recover_key', side_effect=blocked):
            self.ui.action(self.ui.capture)
            self.assertTrue(entered.wait(timeout=1))
            self.game.navigate_stage(1)
            self.assertEqual(self.game.stage, 2)
            self.ui.action(self.terminal.cancel_job)
            with self.assertRaises(CaptureCancelled):
                self.terminal.analysis_future.result(timeout=5)
            self.terminal.poll_analysis()
        self.assertIs(self.game.attack, previous)
        self.assertIn('cancelled', self.ui.message)
        self.terminal.draw()
        self.assertIn('cancelled', self.ui.message)

    def test_empty_populated_and_dropdown_views_at_multiple_sizes(self):
        for populated in (False, True):
            if populated:
                self.capture()
            for size in ((960, 640), (640, 480), (1280, 900)):
                self.terminal.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
                for page in ('recovery', 'ranking', 'help'):
                    self.ui.switch_page(page)
                    self.terminal.draw()
                if populated:
                    self.ui.switch_page('recovery')
                    self.ui.open_dropdown('candidate', (312, 190, 616, 36))
                    self.ui.event(pygame.event.Event(pygame.MOUSEWHEEL, y=-250))
                    self.terminal.draw()
                    self.assertLessEqual(self.ui.dropdown_bounds.bottom, 680)
                    self.ui.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))

    def test_ranking_and_top_candidate_available_immediately_after_capture(self):
        for _ in range(2):
            self.capture()
            self.terminal.draw()
            attack = self.game.attack
            self.assertEqual(self.ui.chart()['candidate'], attack['ranking'][0])
            self.ui.dropdown = 'candidate'
            self.assertEqual(self.ui.dropdown_options(), attack['ranking'])
            self.assertIn('Rank 1', self.ui.description(attack['ranking'][0]))
            self.ui.dropdown = None
            self.ui.switch_page('ranking')
            self.terminal.draw()
            self.assertEqual(self.ui.page, 'ranking')
            self.assertNotIn('prediction_reviews', attack)
