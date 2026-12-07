"""Exercise the optional helper bot without network access."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import unittest
from unittest import mock

import pygame

from helper import HelperBot, HelperError, HelperPanel, describe_game, detect_provider, system_prompt
from session import Game
from terminal import Terminal


class FakeTransport:
    def __init__(self, reply=None, error=None):
        self.calls = []
        self.reply, self.error = reply, error

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body))
        if self.error:
            raise HelperError(self.error)
        return self.reply


def wait(bot):
    bot.worker.join(timeout=5)
    return bot.poll()


class ProviderTests(unittest.TestCase):
    def test_detects_providers_by_prefix(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('HELPER_BASE_URL', None)
            self.assertEqual(detect_provider('sk-ant-abc')[0], 'Anthropic')
            self.assertEqual(detect_provider('sk-or-v1-abc')[0], 'OpenRouter')
            self.assertEqual(detect_provider('sk-proj-abc')[0], 'OpenAI')
            self.assertEqual(detect_provider('AIzaSyabc')[0], 'Google Gemini')
            self.assertEqual(detect_provider('gsk_abc')[0], 'Groq')
            self.assertEqual(detect_provider('xai-abc')[0], 'xAI')
            self.assertIsNone(detect_provider('mystery'))

    def test_custom_endpoint_and_model_override(self):
        with mock.patch.dict(os.environ, {'HELPER_BASE_URL': 'http://localhost:11434/v1'}):
            name, style, url, model = detect_provider('anything')
            self.assertEqual((name, style), ('Custom endpoint', 'openai'))
            self.assertEqual(url, 'http://localhost:11434/v1/chat/completions')
            bot = HelperBot(lambda: '')
            self.assertIn('model', bot.configure('anything'))
            self.assertFalse(bot.configured)
            bot.configure('anything llama3')
            self.assertEqual(bot.provider[3], 'llama3')
        bot = HelperBot(lambda: '')
        bot.configure('sk-proj-abc some-model')
        self.assertEqual(bot.provider[3], 'some-model')

    def test_system_prompt_includes_stage_help(self):
        text = system_prompt()
        for phrase in ('Welch', 'Hamming weight', 'Candidate ranking', 'Never state which chip'):
            self.assertIn(phrase, text)


class ConversationTests(unittest.TestCase):
    def test_openai_style_round_trip_keeps_history(self):
        transport = FakeTransport({'choices': [{'message': {'content': 'Try a larger collection.'}}]})
        bot = HelperBot(lambda: 'Current stage: 1', transport)
        bot.configure('sk-test')
        self.assertTrue(bot.ask('Why is my t small?'))
        self.assertFalse(bot.ask('second question while busy'))
        self.assertTrue(wait(bot))
        url, headers, body = transport.calls[0]
        self.assertEqual(headers['Authorization'], 'Bearer sk-test')
        self.assertEqual(body['messages'][0]['role'], 'system')
        self.assertIn('Current stage: 1', body['messages'][1]['content'])
        self.assertEqual([m['role'] for m in bot.messages], ['user', 'assistant'])
        self.assertEqual(bot.transcript[-1], ('helper', 'Try a larger collection.'))

    def test_anthropic_style_replays_content_blocks(self):
        content = [{'type': 'thinking', 'thinking': '', 'signature': 'x'},
                   {'type': 'text', 'text': 'Look at the class means.'}]
        transport = FakeTransport({'content': content, 'stop_reason': 'end_turn'})
        bot = HelperBot(lambda: 'state', transport)
        bot.configure('sk-ant-test')
        bot.ask('Help?')
        wait(bot)
        _, headers, body = transport.calls[0]
        self.assertEqual(headers['x-api-key'], 'sk-ant-test')
        self.assertIn('system', body)
        self.assertEqual(bot.messages[-1], {'role': 'assistant', 'content': content})
        self.assertEqual(bot.transcript[-1], ('helper', 'Look at the class means.'))

    def test_errors_drop_the_unanswered_turn(self):
        bot = HelperBot(lambda: 'state', FakeTransport(error='HTTP 401: bad key'))
        bot.configure('sk-test')
        bot.ask('Hello')
        wait(bot)
        self.assertEqual(bot.messages, [])
        self.assertEqual(bot.transcript[-1], ('note', 'HTTP 401: bad key'))
        self.assertFalse(bot.busy)


class GameIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.terminal = Terminal(lambda value: self.game.submit(value))
        self.game = Game(self.terminal)
        self.transport = FakeTransport({'choices': [{'message': {'content': 'A hint.\nSecond line.'}}]})
        self.bot = HelperBot(lambda: describe_game(self.game), self.transport)
        self.panel = HelperPanel(self.bot)
        self.terminal.helper = self.panel

    def tearDown(self):
        self.terminal.cancel_event.set()
        self.terminal.executor.shutdown(wait=True, cancel_futures=True)
        pygame.quit()

    def click(self, pos):
        self.terminal.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))

    def type(self, text):
        self.terminal.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=text))

    def enter(self):
        self.terminal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))

    def test_context_hides_secret_data(self):
        self.assertIn('not started', describe_game(self.game))
        self.game.submit('helper-student')
        text = describe_game(self.game)
        self.assertIn('LEAK ASSESSMENT', text)
        self.assertNotIn(str(self.game.secret_key), text)
        for chip in self.game.chips:
            self.assertNotIn(type(chip).__name__, text)
        self.assertNotIn('helper-student', text)

    def test_icon_opens_panel_and_captures_input(self):
        self.game.submit('helper-student')
        size = self.terminal.screen.get_size()
        self.click(HelperPanel.icon_rect(size).center)
        self.assertTrue(self.panel.open)
        self.type('sk-test')
        self.enter()
        self.assertTrue(self.bot.configured)
        self.assertEqual(self.terminal.stage_ui().fields['plaintext'], '0')
        self.type('What is a t-test?')
        self.enter()
        self.bot.worker.join(timeout=5)
        for size in ((960, 640), (1280, 900), (640, 480), (320, 240)):
            self.terminal.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            self.terminal.draw()
        self.assertEqual(self.bot.transcript[-1][0], 'helper')
        self.assertIn('LEAK ASSESSMENT', self.transport.calls[0][2]['messages'][1]['content'])
        # Clicking outside closes the panel without reaching the stage controls.
        self.click((5, 300))
        self.assertFalse(self.panel.open)
        self.terminal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))

    def test_unread_badge_when_reply_arrives_closed(self):
        self.bot.configure('sk-test')
        self.bot.ask('hint please')
        self.bot.worker.join(timeout=5)
        self.terminal.draw()
        self.assertTrue(self.panel.unread)
        self.panel.toggle()
        self.assertFalse(self.panel.unread)

    def test_masked_startup_input_is_not_echoed(self):
        self.terminal.mask_input = True
        self.terminal.input = 'sk-secret'
        self.terminal.submit = lambda value: None
        self.terminal.execute()
        self.assertNotIn('sk-secret', '\n'.join(self.terminal.lines))
        self.assertEqual(self.terminal.history, [])


if __name__ == '__main__':
    unittest.main()
