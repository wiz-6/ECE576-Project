"""Graphical profiling workspace, using the same controls as the capture bench."""
import contextlib
import io
import textwrap

import pygame

from assessment_ui import AssessmentUI
from analysis import profile_ready


class ProfileUI(AssessmentUI):
    def __init__(self, game):
        super().__init__(game)
        self.page = 'profile'
        self.fields = dict(key='', plaintexts='', trials='20', example='')
        self.message = 'Choose a known key and plaintexts for the controlled chip copy.'
        self.last_profile = None

    def busy(self):
        return self.terminal.analysis_future is not None

    def command(self, text):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.game.submit(text)
        lines = output.getvalue().strip().splitlines()
        if lines:
            self.message = lines[0]
            self.terminal.write(output.getvalue())

    def apply(self, setting, field):
        value = self.fields[field].strip()
        if not value:
            raise ValueError('Enter a value before applying this setting.')
        if field == 'plaintexts':
            value = ','.join(value.replace(',', ' ').split())
        self.command(f'set {setting} {value}')

    def settings_match(self):
        try:
            return (self.game.profile_key == self.game.number(self.fields['key'], 0, 255)
                    and self.game.profile_inputs == self.game.parse_inputs(self.fields['plaintexts'].replace(',', ' ').split())
                    and self.game.profile_trials == self.game.number(self.fields['trials'], 2, 5000))
        except ValueError:
            return False

    def build(self):
        if not self.settings_match():
            raise ValueError('Apply your key, plaintext selection, and trace count before collecting.')
        self.command('build-profile')

    def clear(self):
        self.command('build-profile clear')
        self.last_profile = None

    def submit(self):
        self.command('submit-profile')

    def event(self, event):
        # Shared text fields, tab navigation, and button hit testing.
        if event.type == pygame.TEXTINPUT and self.focus:
            self.fields[self.focus] = (('' if self.replace_on_input else self.fields[self.focus]) + event.text)[:1024]
            self.replace_on_input = False
            return
        super().event(event)

    def setting_field(self, title, field, setting, y, applied):
        locked = self.game.profile_submitted or self.busy()
        self.field(title, field, 32, y, 232)
        if locked:
            self.field_rects.pop()
        self.button('Apply', (32, y + 59, 80, 30), lambda: self.apply(setting, field), enabled=not locked)
        self.label(applied, 124, y + 67, (143, 166, 183))

    def draw(self):
        self.buttons, self.field_rects = [], []
        game = self.game
        profile = game.profile
        locked = game.profile_submitted or self.busy()
        if profile is not self.last_profile:
            self.last_profile = profile
            if profile is not None and not self.message.startswith('Capture cancelled'):
                self.message = 'Profile ready for submission.' if profile_ready(profile) else 'Measurements added to your profile. Review the class statistics.'
        if self.busy():
            done, total = self.terminal.job_progress
            self.message = f'Collecting profile measurements · {done:,} / {total:,} traces. Previous results are kept until completion.'
        self.label('PROFILING', 24, 52, (143, 166, 183))
        self.label(f'Chip {game.selected} controlled copy · accepted time sample {game.sample} · fixed known key, varying plaintexts', 24, 75)
        self.button('Profile workspace', (24, 104, 210, 34), lambda: self.switch_page('profile'), self.page == 'profile')
        self.button('How labels form', (244, 104, 210, 34), lambda: self.switch_page('labels'), self.page == 'labels')
        self.button('Help & concepts', (464, 104, 180, 34), lambda: self.switch_page('help'), self.page == 'help')
        if self.page == 'help':
            self.draw_help()
        elif self.page == 'labels':
            self.draw_labels()
        else:
            self.panel((16, 150, 268, 516))
            self.panel((296, 150, 648, 516))
            self.label('CAPTURE SETTINGS', 32, 164, (143, 166, 183))
            self.label('Known key fixed for every trace', 32, 190)
            key = '--' if game.profile_key is None else f'0x{game.profile_key:02X}'
            self.setting_field('Known key byte · 0–255 or hex', 'key', 'profile-key', 222, key)
            selected = '--' if game.profile_inputs is None else f'{len(game.profile_inputs)} bytes'
            self.setting_field('Plaintexts · bytes / ranges', 'plaintexts', 'profile-plaintexts', 330, selected)
            self.label('Example syntax: 3,8,12-16', 32, 426, (143, 166, 183))
            self.setting_field('Traces per plaintext · 2–5,000', 'trials', 'profile-trials', 458, f'{game.profile_trials:,} / byte')
            if self.busy():
                self.button('Cancel capture', (32, 582, 232, 38), self.terminal.cancel_job)
            else:
                self.button('Collect profile traces', (32, 582, 232, 38), self.build, active=True, enabled=not locked)
            self.label('New key clears measurements.', 32, 638, (143, 166, 183))
            state = 'SUBMITTED' if game.profile_submitted else ('READY TO SUBMIT' if profile and profile_ready(profile) else 'MEASURED PROFILE')
            self.label(state, 312, 164, (111, 231, 181))
            total = sum(profile['counts']) if profile else 0
            batches = len(profile.get('batches', [])) if profile else 0
            self.label(f'Known key {key} · {total:,} observations · {batches} capture batches', 312, 190)
            self.draw_profile_plot(profile)
            self.label('HW CLASS', 312, 430, (143, 166, 183))
            self.label('COUNT', 440, 430, (143, 166, 183))
            self.label('MEAN POWER', 574, 430, (143, 166, 183))
            self.label('STD. DEV.', 760, 430, (143, 166, 183))
            for hw in range(9):
                y = 456 + hw * 16
                count = profile['counts'][hw] if profile else 0
                color = (197, 213, 224) if count else (105, 126, 144)
                if hw % 2 == 0:
                    pygame.draw.rect(self.terminal.screen, (25, 37, 49), (308, y - 1, 620, 16))
                self.label(str(hw), 320, y, color)
                self.label(f'{count:,}', 440, y, color)
                self.label(f'{profile["means"][hw]:.3f}' if count else '--', 574, y, color)
                self.label(f'{profile["stddev"][hw]:.3f}' if count else '--', 760, y, color)
            self.button('Clear measurements', (312, 618, 208, 32), self.clear, enabled=profile is not None and not locked)
            self.button('Submit profile', (536, 618, 188, 32), self.submit, active=True,
                        enabled=profile is not None and not locked)
            if game.profile_submitted:
                self.label('Stage 3 unlocked', 736, 626, (111, 231, 181))
        self.panel((16, 680, 928, 64))
        for i, line in enumerate(textwrap.wrap(self.message, 100)[:2]):
            self.label(line, 32, 694 + i * 20, (238, 205, 151))

    def draw_profile_plot(self, profile):
        self.label('Power at accepted sample · mean ± 1 standard deviation', 312, 222)
        rect = pygame.Rect(354, 254, 554, 136)
        pygame.draw.rect(self.terminal.screen, (9, 17, 25), rect)
        means = profile['means'] if profile else [None] * 9
        stds = profile['stddev'] if profile else [None] * 9
        measured = [i for i, value in enumerate(means) if value is not None]
        low = min([0] + [means[i] - stds[i] for i in measured])
        high = max([1] + [means[i] + stds[i] for i in measured])
        span = high - low
        low, high = low - span * .1, high + span * .1
        def point(hw, value):
            return (rect.x + hw * rect.width // 8, int(rect.bottom - (value - low) / (high - low) * rect.height))
        for hw in range(9):
            x = point(hw, low)[0]
            pygame.draw.line(self.terminal.screen, (25, 38, 49), (x, rect.top), (x, rect.bottom))
            self.label(str(hw), x - 4, rect.bottom + 5)
        self.label(f'{high:.1f}', 312, rect.top)
        self.label(f'{low:.1f}', 312, rect.bottom - 14)
        self.label('Hamming weight of S-box output', 494, 408, (143, 166, 183))
        previous = None
        for hw in range(9):
            if means[hw] is None:
                previous = None
                continue
            pos = point(hw, means[hw])
            if previous is not None:
                pygame.draw.line(self.terminal.screen, (111, 231, 181), previous, pos, 2)
            top, bottom = point(hw, means[hw] + stds[hw]), point(hw, means[hw] - stds[hw])
            pygame.draw.line(self.terminal.screen, (92, 137, 155), top, bottom, 2)
            for end in (top, bottom):
                pygame.draw.line(self.terminal.screen, (92, 137, 155), (end[0] - 4, end[1]), (end[0] + 4, end[1]), 2)
            pygame.draw.circle(self.terminal.screen, (111, 231, 181), pos, 4)
            previous = pos
        if not measured:
            self.label('No profile measurements yet', rect.x + 70, rect.centery)

    def draw_labels(self):
        self.panel((16, 150, 928, 516))
        self.label('FROM KNOWN INPUT TO A MEASURED CLASS', 32, 170, (111, 231, 181))
        examples = self.game.profile.get('examples', []) if self.game.profile else []
        if not examples:
            self.label('Collect profile measurements to inspect an actual labeled observation.', 32, 220)
            self.label('Each trace contributes power at the accepted time sample to its output-HW class.', 32, 252)
            return
        if not self.fields['example']:
            self.fields['example'] = str(examples[0]['plaintext'])
        self.field('Captured plaintext byte to inspect', 'example', 32, 206, 250)
        self.label('Choose a plaintext present in your captured batches.', 310, 234)
        try:
            plaintext = self.game.number(self.fields['example'], 0, 255)
            example = next((e for e in examples if e['plaintext'] == plaintext), None)
        except ValueError:
            example = None
        if example is None:
            self.label('No captured example for this plaintext.', 32, 290)
            return
        rows = [
            ('Known plaintext', f'0x{example["plaintext"]:02X} ({example["plaintext"]})'),
            ('Known profiling key', f'0x{example["key"]:02X} · fixed during capture'),
            ('Plaintext XOR key', f'0x{example["plaintext"]:02X} XOR 0x{example["key"]:02X} = 0x{example["xor"]:02X}'),
            ('S-box output', f'SBOX[0x{example["xor"]:02X}] = 0x{example["sbox"]:02X} = {example["bits"]} (binary)'),
            ('Hamming-weight class', f'{example["hw"]} one bits → class {example["hw"]}'),
            ('Actual measured power', f'{example["power"]:.4f} a.u. at time sample {example["sample"]}')
        ]
        for i, (title, value) in enumerate(rows):
            y = 294 + i * 42
            self.label(title, 32, y, (143, 166, 183))
            self.label(value, 310, y)
        hw = example['hw']
        profile = self.game.profile
        self.label(f'Class {hw}: {profile["counts"][hw]:,} observations · mean {profile["means"][hw]:.4f} · standard deviation {profile["stddev"][hw]:.4f}', 32, 564)
        self.label('The label comes from the known computation; the power is a noisy measurement.', 32, 602)
        self.label('The profile describes power distributions at one sample, not a full time trace.', 32, 628)

    def draw_help(self):
        paragraphs = [
            ('Objective', 'Build a measured relationship between power at your accepted time sample and the Hamming weight of the modeled S-box output. The chip and time sample carry forward from your assessment.'),
            ('Controlled experiment', 'You are using a controlled copy of the identified chip. Choose a known key byte and keep it fixed while varying the plaintexts. This profiling key is yours to choose; the target chip’s secret key remains hidden.'),
            ('Capture settings', 'Apply a known key, a plaintext selection, and traces per plaintext using the separate Apply buttons. Bytes can be decimal or 0x hex. Plaintexts accept comma-separated bytes and ascending ranges, such as 3,8,12-16. The trace count repeats each selected plaintext.'),
            ('Measurements', 'Collect profile traces adds measurements to your existing profile. Power is measured only at the accepted time sample. The graph and table show observed class counts, mean power, and standard deviation. Missing classes stay blank. Changing the known key clears existing measurements; Clear measurements lets you start again with the same settings.'),
            ('Submission', 'Review your evidence and submit explicitly when ready. A valid profile needs all nine classes, at least 20 observations per class, and finite measured means and nonnegative standard deviations. Class means do not need to increase; their measured relationship is what the model learns. Building a profile does not advance the stage. After submission, the accepted profile is available for review and stage 3 unlocks.'),
            ('Navigation', 'Use the tabs to switch between the workspace and these explanations. The stage bar above returns to unlocked stages. Finish or cancel a running capture before switching stages. Cancelling preserves completed measurements.')
        ]
        y = 166
        for title, paragraph in paragraphs:
            self.label(title.upper(), 32, y, (111, 231, 181))
            y += 20
            for line in textwrap.wrap(paragraph, 100):
                self.label(line, 32, y)
                y += 17
            y += 10
