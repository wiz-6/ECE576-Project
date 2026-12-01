"""Exercise the real Pygame widget and asynchronous jobs on a headless display."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import threading
import unittest

from analysis import CaptureCancelled
from session import Game
from terminal import Terminal
import pygame


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.terminal = Terminal(lambda value: self.game.submit(value))
        self.game = Game(self.terminal)

    def tearDown(self):
        self.terminal.cancel_event.set()
        self.terminal.executor.shutdown(wait=True, cancel_futures=True)
        pygame.quit()

    def send(self, value):
        self.terminal.input = value
        self.terminal.execute()

    def finish(self):
        # Future.result waits without spinning; completion callbacks run on the UI thread.
        try:
            self.terminal.analysis_future.result(timeout=5)
        except CaptureCancelled:
            pass
        self.terminal.draw()

    def test_render_views_editing_and_background_completion(self):
        self.terminal.draw()
        self.send('gui-student')
        self.terminal.assessment_ui = None  # Exercise the shared terminal widget directly.
        self.assertEqual(len(self.terminal.traces), 4)
        self.send('t-threshold 3.25')
        self.send('fixed-trials 100')
        self.send('random-trials 150')
        self.send('run-ttest 1')
        self.finish()
        self.assertIn(1, self.game.tests)
        self.assertIsNotNone(self.terminal.analysis)
        self.terminal.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(384, 90)))
        self.terminal.draw()
        self.terminal.handle_event(pygame.event.Event(pygame.WINDOWLEAVE))
        self.assertIsNone(self.terminal.pointer)
        for size in ((960, 640), (1280, 900), (640, 480), (320, 240)):
            self.terminal.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            self.terminal.draw()
            for name, values in (('profile', list(range(9))), ('attack', list(range(256)))):
                chart = {'title': name, 'subtitle': 'measurement', 'values': values,
                         'xlabel': 'class', 'ylabel': 'distance', 'highlight': 0}
                self.terminal.show_chart(name, chart)
                self.terminal.draw()
            self.send('view traces')
            self.terminal.draw()
        self.terminal.handle_event(pygame.event.Event(pygame.TEXTINPUT, text='help'))
        self.assertEqual(self.terminal.input, 'help')
        self.terminal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_HOME, mod=0))
        self.terminal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DELETE, mod=0))
        self.assertEqual(self.terminal.input, 'elp')
        self.send('exit')
        self.assertFalse(self.terminal.running)

    def test_clicking_only_unlocked_stages_and_restoring_views(self):
        def click(stage):
            width = self.terminal.screen.get_width()
            self.terminal.handle_event(pygame.event.Event(
                pygame.MOUSEBUTTONDOWN, button=1, pos=((2 * stage + 1) * width // 6, 15)))

        click(1)
        self.assertIsNone(self.game.username)
        self.send('navigation-student')
        click(1)
        click(2)
        self.assertEqual(self.game.stage, 0)
        self.game.selected = 1
        self.game.sample = 10
        self.game.stage = 1
        self.game.sync_stage_header()
        for size in ((960, 640), (640, 480)):
            self.terminal.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            self.terminal.draw()
            click(0)
            self.assertEqual(self.game.stage, 0)
            self.assertIsNone(self.terminal.plot)
            click(2)
            self.assertEqual(self.game.stage, 0)
            click(1)
            self.assertEqual(self.game.stage, 1)
            self.assertEqual(self.terminal.plot['kind'], 'profile')
            self.terminal.draw()
        self.game.profile = {"means": list(range(9)), "counts": [20] * 9,
                             "stddev": [1] * 9, "monotonic": True, "sample": 10}
        self.game.profile_submitted = True
        self.game.sync_stage_header()
        click(2)
        self.assertEqual(self.game.stage, 2)
        self.assertEqual(self.terminal.plot['kind'], 'recovery')
        self.terminal.draw()
        click(1)
        self.send('set profile-key 12')
        self.assertTrue(self.game.profile_submitted)
        self.assertIn('already been submitted', '\n'.join(self.terminal.lines))
        click(2)
        self.terminal.analysis_future = object()
        click(0)
        self.assertEqual(self.game.stage, 2)
        self.terminal.analysis_future = None
        self.send('restart-game')
        click(2)
        self.assertEqual(self.game.stage, 0)

    def test_fullscreen_text_is_rasterized_at_native_resolution(self):
        self.send('fullscreen-student')
        for width, height in ((1920, 1080), (2560, 1440)):
            self.terminal.screen = pygame.display.set_mode((width, height), pygame.RESIZABLE)
            self.terminal.draw()
            size = max(8, round(14 * min(width / 960, (height - 40) / 720)))
            font = self.terminal.ui_fonts[size]
            label = font.render('LEAK ASSESSMENT', True, (143, 166, 183))
            expected = pygame.Surface(label.get_size())
            expected.fill((15, 20, 27))
            expected.blit(label, (0, 0))
            position = (round(24 * width / 960), round(40 + 12 * (height - 40) / 720))
            actual = self.terminal.screen.subsurface(pygame.Rect(position, label.get_size()))
            self.assertEqual(pygame.image.tobytes(actual, 'RGB'), pygame.image.tobytes(expected, 'RGB'))
        self.assertIsNone(self.terminal.ui_text_commands)

    def test_stage_aware_tab_completion_and_cycling(self):
        def tab(text=None, cursor=None, reverse=False):
            if text is not None:
                self.terminal.input = text
                self.terminal.cursor = len(text) if cursor is None else cursor
                self.terminal.completion = None
            self.terminal.handle_event(pygame.event.Event(
                pygame.KEYDOWN, key=pygame.K_TAB, mod=pygame.KMOD_SHIFT if reverse else 0))
            return self.terminal.input
        self.assertEqual(tab('cap'), 'cap')  # Username input is not a command.
        self.send('student')
        self.terminal.assessment_ui = None
        self.terminal.profile_ui = None
        self.terminal.recovery_ui = None  # Exercise terminal completion independently of stage UIs.
        history = self.terminal.history[:]
        self.assertEqual(tab('cap'), 'capture-power-traces')
        self.assertEqual(tab('run-t 2', cursor=5), 'run-ttest 2')
        self.assertEqual(tab('help ass'), 'help assessment')
        self.assertEqual(tab('view-chart tr'), 'view-chart traces')
        self.assertEqual(tab('build'), 'build')  # Not available in assessment.
        self.assertEqual(self.terminal.history, history)
        self.game.stage = self.terminal.stage_index = 1
        self.assertEqual(tab('set profile-'), 'set profile-')
        self.assertEqual(tab(), 'set profile-key')
        self.assertEqual(tab(), 'set profile-plaintexts')
        self.assertEqual(tab(reverse=True), 'set profile-key')
        self.terminal.handle_event(pygame.event.Event(pygame.TEXTINPUT, text='x'))
        self.assertIsNone(self.terminal.completion)
        self.assertEqual(tab('help pro'), 'help profiling')
        self.assertEqual(tab('run-t'), 'run-t')
        self.game.stage = self.terminal.stage_index = 2
        self.assertEqual(tab('run-'), 'run-attack')
        self.game.stage = self.terminal.stage_index = 3
        self.assertEqual(tab('run-'), 'run-')
        self.assertEqual(tab('export-'), 'export-results')

    def test_only_completed_leaky_chip_test_allows_progression(self):
        from chip import LeakyChip
        self.send('student')
        self.terminal.assessment_ui = None
        self.terminal.profile_ui = None
        self.terminal.recovery_ui = None  # Exercise terminal completion independently of stage UIs.
        number = next(i for i, chip in enumerate(self.game.chips, 1) if isinstance(chip, LeakyChip))
        self.send('fixed-trials 50000')
        self.send('random-trials 50000')
        self.send('t-threshold 4.5')
        self.send(f'run-ttest {number}')
        self.send(f'guess-chip {number} {self.game.chips[number - 1].leak_index}')
        self.assertEqual(self.game.stage, 0)
        self.send('cancel-capture')
        self.finish()
        self.assertNotIn(number, self.game.tests)
        self.send(f'guess-chip {number} {self.game.chips[number - 1].leak_index}')
        self.assertEqual(self.game.stage, 0)
        self.send('fixed-trials 20')
        self.send('random-trials 30')
        self.send(f'run-ttest {number}')
        self.finish()
        self.send(f'guess-chip {number} {self.game.chips[number - 1].leak_index}')
        self.assertEqual(self.game.stage, 1)
        self.assertEqual(self.game.assessment_result['chip'], number)
        self.terminal.draw()

    def test_cancel_preserves_results_and_window_close_stops_worker(self):
        started = threading.Event()
        applied = []
        def work(cancel, progress):
            started.set()
            progress(1, 2)
            cancel.wait(timeout=5)
            raise CaptureCancelled('Capture cancelled; previous results kept.')
        self.terminal.show_chart('profile', {'title': 'old', 'subtitle': 'saved',
                                                'values': list(range(9)), 'xlabel': 'HW',
                                                'ylabel': 'power'})
        self.terminal.start_job('test', work, applied.append)
        self.assertTrue(started.wait(timeout=5))
        self.terminal.cancel_job()
        self.finish()
        self.assertFalse(applied)
        self.assertEqual(self.terminal.plot['title'], 'old')
        self.assertIsNone(self.terminal.analysis_future)
        self.assertTrue(any('cancelled' in line for line in self.terminal.lines))
        self.terminal.plot = None
        self.terminal.start_job('test', work, applied.append)
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        self.terminal.run()
        self.assertTrue(self.terminal.cancel_event.is_set())
        self.assertFalse(self.terminal.running)


if __name__ == '__main__':
    unittest.main()
