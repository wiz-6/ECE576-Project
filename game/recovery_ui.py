"""Target acquisition, candidate comparison, and key submission workspace."""
import textwrap

import pygame

from chip import SBOX
from profile_ui import ProfileUI


class RecoveryUI(ProfileUI):
    def __init__(self, game):
        super().__init__(game)
        self.page = 'recovery'
        self.fields = dict(plaintexts='', count='200', guess='', export='chip-lab-results.json')
        self.message = 'Select target plaintexts, then collect traces to compare against your submitted profile.'
        self.last_attack = None

    def chart(self):
        return self.terminal.charts.get('attack', {})

    def apply_inputs(self):
        value = ','.join(self.fields['plaintexts'].replace(',', ' ').split())
        if not value:
            raise ValueError('Enter plaintext bytes or ranges before applying.')
        self.command(f'set attack-plaintexts {value}')

    def capture(self):
        inputs = self.game.parse_inputs(self.fields['plaintexts'].replace(',', ' ').split())
        if inputs != self.game.attack_inputs:
            raise ValueError('Apply your target plaintext selection before collecting.')
        count = self.game.number(self.fields['count'], 1, 50000)
        self.command(f'run-attack {count}')

    def submit_key(self):
        key = self.game.number(self.fields['guess'], 0, 255)
        self.command(f'submit-key-guess {key}')

    def dropdown_options(self):
        attack = self.game.attack
        if attack is None:
            return []
        return (list(range(len(attack['display_traces']))) if self.dropdown == 'trace'
                else attack['ranking'])

    def description(self, index):
        if index is None or self.game.attack is None:
            return 'No target measurements yet'
        if self.dropdown == 'trace':
            item = self.game.attack['display_traces'][index]
            return f'A{len(self.game.attack_history):03d} · Chip {self.game.selected} · PT 0x{item["plaintext"]:02X} · Trace {item["index"] + 1:,}'
        attack = self.game.attack
        rank = attack['ranking'].index(index) + 1
        return f'Rank {rank} · Secret-key candidate 0x{index:02X} · Distance {attack["scores"][index]:.4f}'

    def open_dropdown(self, owner, rect):
        if self.dropdown == owner:
            self.dropdown = None
            return
        self.dropdown = owner
        self.dropdown_anchor = pygame.Rect(rect)
        selected = self.chart().get('index' if owner == 'trace' else 'candidate')
        options = self.dropdown_options()
        self.dropdown_cursor = options.index(selected) if selected in options else 0
        self.dropdown_offset = max(0, self.dropdown_cursor - 3)

    def dropdown_control(self, owner, rect):
        selected = self.chart().get('index' if owner == 'trace' else 'candidate')
        previous = self.dropdown
        self.dropdown = owner
        title = self.description(selected)
        self.dropdown = previous
        self.button(title, rect, lambda: self.open_dropdown(owner, rect), active=previous == owner,
                    enabled=self.game.attack is not None and not self.busy())
        self.label('v', rect[0] + rect[2] - 24, rect[1] + 10)

    def select_distribution(self, index):
        if self.game.completed:
            chart = self.chart()
            self.game.show_attack(index=index if self.dropdown == 'trace' else chart['index'],
                                  candidate=index if self.dropdown == 'candidate' else chart['candidate'])
        elif self.dropdown == 'trace':
            self.command(f'inspect-target-trace {index + 1}')
        else:
            self.command(f'compare-key-candidate {index}')
        self.dropdown = None

    def dropdown_footer(self, count):
        return f'{count} options · scroll or use arrow keys'

    def editable_field(self, title, key, x, y, width=232):
        self.field(title, key, x, y, width)
        if self.busy() or self.game.completed:
            self.field_rects.pop()

    def draw(self):
        self.buttons, self.field_rects = [], []
        game, attack = self.game, self.game.attack
        locked = self.busy() or game.completed
        if attack is not self.last_attack:
            self.last_attack = attack
            if attack is not None and not self.message.startswith('Capture cancelled'):
                self.message = f'A{len(game.attack_history):03d} · {attack["count"]:,} target traces captured. Review the secret-key candidate fits.'
        if self.busy():
            done, total = self.terminal.job_progress
            self.message = f'Capturing target traces · {done:,} / {total:,}. Completed results are preserved until capture finishes.'
        if game.completed:
            self.message = 'You win! Secret key byte recovered. All three stages complete.'
        self.label('KEY RECOVERY' if not game.completed else 'KEY RECOVERY · COMPLETE', 24, 52, (143, 166, 183))
        self.label(f'Chip {game.selected} · accepted time sample {game.sample} · target key stays fixed and hidden', 24, 75)
        self.button('Recovery workspace', (24, 104, 220, 34), lambda: self.switch_page('recovery'), self.page == 'recovery')
        self.button('Candidate ranking', (254, 104, 210, 34), lambda: self.switch_page('ranking'), self.page == 'ranking')
        self.button('Help & concepts', (474, 104, 180, 34), lambda: self.switch_page('help'), self.page == 'help')
        if self.page == 'help':
            self.draw_help()
        elif self.page == 'ranking':
            self.draw_ranking()
        else:
            self.panel((16, 150, 268, 516))
            self.panel((296, 150, 648, 516))
            self.label('TARGET CAPTURE', 32, 164, (143, 166, 183))
            self.label('Choose inputs for the target chip', 32, 190)
            self.editable_field('Plaintexts · bytes / ranges', 'plaintexts', 32, 222)
            self.button('Apply', (32, 281, 80, 30), self.apply_inputs, enabled=not locked)
            selected = '--' if game.attack_inputs is None else f'{len(game.attack_inputs)} bytes'
            self.label(selected, 124, 289, (143, 166, 183))
            self.editable_field('Total traces · 1–50,000', 'count', 32, 330)
            if self.busy():
                self.button('Cancel capture', (32, 404, 232, 38), self.terminal.cancel_job)
            else:
                self.button('Collect target traces', (32, 404, 232, 38), self.capture, active=True, enabled=not locked)
            self.label('SECRET-KEY GUESS', 32, 474, (143, 166, 183))
            self.editable_field('Key byte · 0–255 or hex', 'guess', 32, 506)
            self.button('Submit key guess', (32, 582, 232, 38), self.submit_key, active=True,
                        enabled=attack is not None and not locked)
            self.label('Compare before submitting.', 32, 638, (143, 166, 183))
            self.label('SECRET-KEY CANDIDATE', 312, 164, (143, 166, 183))
            self.dropdown_control('candidate', (312, 190, 616, 36))
            self.dropdown_control('trace', (312, 238, 616, 36))
            chart = self.chart()
            item = attack['display_traces'][chart['index']] if attack else None
            plot = self.graph((312, 294, 616, 164), item['values'] if item else None,
                              'Target power trace · accepted sample marked in amber')
            x = plot.x + game.sample * plot.width // 199
            pygame.draw.line(self.terminal.screen, (238, 178, 96), (x, plot.top), (x, plot.bottom))
            if item:
                hw = SBOX[item['plaintext'] ^ chart['candidate']].bit_count()
                predicted = game.profile['means'][hw]
                self.label(f'HW {hw} · observed {item["observation"]:.3f} · profile {predicted:.3f} · error {item["observation"] - predicted:+.3f}', 312, 460)
            self.draw_fit((312, 484, 616, 142), chart)
            self.label('Green: profile · Blue: candidate fit · Amber: selected trace', 312, 642, (143, 166, 183))
        self.panel((16, 680, 928, 64))
        for i, line in enumerate(textwrap.wrap(self.message, 100)[:2]):
            self.label(line, 32, 694 + i * 20, (238, 205, 151))
        self.draw_dropdown()

    def draw_fit(self, bounds, chart):
        x, y, width, height = bounds
        self.label('Submitted profile + secret-key candidate fit · power (a.u.)', x, y)
        plot = pygame.Rect(x + 42, y + 28, width - 62, height - 54)
        pygame.draw.rect(self.terminal.screen, (9, 17, 25), plot)
        profile = self.game.profile
        if profile is None:
            return
        means = profile['means']
        fit = chart.get('fit')
        item = None
        if self.game.attack:
            item = self.game.attack['display_traces'][chart['index']]
        values = list(means) + ([v for v in fit['means'] if v is not None] if fit else [])
        if item:
            values.append(item['observation'])
        low, high = min(values), max(values)
        padding = max(.5, (high - low) * .15)
        low, high = low - padding, high + padding
        def point(i, value):
            return (plot.x + i * plot.width // 8, int(plot.bottom - (value - low) / (high - low) * plot.height))
        self.label(f'{high:.1f}', x, plot.top)
        self.label(f'{low:.1f}', x, plot.bottom - 14)
        pygame.draw.lines(self.terminal.screen, (111, 231, 181), False, [point(i, v) for i, v in enumerate(means)], 2)
        for hw in range(9):
            self.label(str(hw), point(hw, low)[0] - 4, plot.bottom + 4)
            pygame.draw.circle(self.terminal.screen, (111, 231, 181), point(hw, means[hw]), 3)
            if fit and fit['means'][hw] is not None:
                if hw and fit['means'][hw - 1] is not None:
                    pygame.draw.line(self.terminal.screen, (102, 183, 255), point(hw - 1, fit['means'][hw - 1]), point(hw, fit['means'][hw]), 2)
                pygame.draw.circle(self.terminal.screen, (102, 183, 255), point(hw, fit['means'][hw]), 4)
        if item:
            hw = SBOX[item['plaintext'] ^ chart['candidate']].bit_count()
            observed = point(hw, item['observation'])
            pygame.draw.line(self.terminal.screen, (238, 178, 96), point(hw, means[hw]), observed, 2)
            pygame.draw.circle(self.terminal.screen, (238, 178, 96), observed, 4)
        self.label('Hamming weight of S-box output', x + 170, plot.bottom + 21, (143, 166, 183))

    def draw_ranking(self):
        self.panel((16, 150, 928, 516))
        self.label('SECRET-KEY CANDIDATES · lower mean squared distance fits better', 32, 170, (143, 166, 183))
        attack = self.game.attack
        if attack is None:
            self.label('No target capture yet. Use Recovery workspace to choose inputs and collect traces.', 32, 216)
        else:
            self.label(f'A{len(self.game.attack_history):03d} · {attack["count"]:,} traces · {len(attack["selected_inputs"])} selected plaintexts', 32, 202)
            for rank, key in enumerate(attack['ranking'][:8], 1):
                title = f'{rank:2}.  Secret-key candidate 0x{key:02X} ({key:3})     Distance {attack["scores"][key]:.5f}'
                self.button(title, (32, 236 + (rank - 1) * 38, 896, 32), lambda key=key: self.inspect_candidate(key),
                            active=self.chart().get('candidate') == key, enabled=not self.busy())
        self.field('Export results · filename (does not overwrite)', 'export', 32, 562, 640)
        self.button('Export results', (690, 583, 210, 32), self.export, enabled=not self.busy())
        self.label('All 256 candidates in workspace dropdown.', 32, 638, (143, 166, 183))
        self.button('New game', (690, 625, 210, 30), lambda: self.command('restart-game'), enabled=not self.busy())

    def inspect_candidate(self, key):
        if self.game.completed:
            self.game.show_attack(index=self.chart()['index'], candidate=key)
        else:
            self.command(f'compare-key-candidate {key}')
        self.switch_page('recovery')

    def export(self):
        import shlex
        if not self.fields['export'].strip():
            raise ValueError('Choose an export filename.')
        self.command('export-results ' + shlex.quote(self.fields['export'].strip()))

    def draw_help(self):
        paragraphs = [
            ('Objective', 'Use your submitted profile to evaluate secret-key candidates for the target chip. The accepted chip and time sample carry forward. The target key stays fixed and hidden.'),
            ('Target inputs', 'Apply the plaintext bytes you want to measure. Use decimal or 0x hex bytes, comma-separated lists, or ascending ranges. Total traces is a capture budget, shared across the selected inputs. It must cover every selected byte at least once. Collect target traces creates a fresh capture; it does not pool previous attacks.'),
            ('Compare measurements', 'The upper graph shows one representative time trace per selected plaintext. The amber line marks the accepted sample. The lower graph overlays the submitted profile in green and measured class means assigned under the selected secret-key candidate in blue. The amber point is the chosen trace’s observation, with its distance from that class’s profile mean.'),
            ('Secret-key candidates', 'The candidate dropdown contains all 256 possible key bytes, ordered by mean squared distance. Candidate ranking shows the leading eight. Lower distance means a closer fit to your profile, not a guarantee of the correct key. Use the target-trace dropdown to inspect named measurements and consider whether your selected inputs provide useful evidence.'),
            ('Submit and review', 'Type your own key-byte guess and submit it explicitly. A correct guess completes the game. Completed results remain available for review. Export results on Candidate ranking saves your recorded evidence without overwriting an existing file.'),
            ('Navigation', 'Use the tabs for measurements, candidate rankings, and these explanations. Click unlocked stages above to revisit them. Cancelling a running capture preserves previous completed results.')
        ]
        y = 166
        for title, paragraph in paragraphs:
            self.label(title.upper(), 32, y, (111, 231, 181))
            y += 20
            for line in textwrap.wrap(paragraph, 100):
                self.label(line, 32, y)
                y += 17
            y += 10
