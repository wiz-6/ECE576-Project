"""Stage-one acquisition bench and collection comparison, drawn with Pygame."""
import contextlib
import io
import math

import numpy as np
import pygame

from analysis import checkpoint, welch_t


def collect_batch(chip, key, count, mode, plaintext, cancel=None, progress=None, preview=None):
    """Retain sufficient statistics and one example, independent of batch size."""
    if not 1 <= count <= 50000 or mode not in ('fixed', 'random') or not 0 <= plaintext <= 255:
        raise ValueError('Use 1–50000 traces and a plaintext byte from 0–255.')
    rng = np.random.default_rng()
    mean, m2 = np.zeros(200), np.zeros(200)
    first = None
    for i in range(1, count + 1):
        checkpoint(cancel, progress, i - 1, count)
        p = plaintext if mode == 'fixed' else int(rng.integers(256))
        trace = chip.get_trace(p, key)
        if first is None:
            first = trace.copy()
        delta = trace - mean
        mean += delta / i
        m2 += delta * (trace - mean)
        if preview is not None and (i == 1 or i % 100 == 0):
            preview(dict(first=first, mean=mean.copy()))
    checkpoint(cancel, progress, count, count)
    return dict(count=count, mode=mode, plaintext=plaintext if mode == 'fixed' else None,
                first=first, mean=mean, variance=m2 / (count - 1) if count > 1 else None)


class AssessmentUI:
    def __init__(self, game):
        self.game = game
        self.terminal = game.terminal
        self.chip = 1
        self.page = 'capture'
        self.mode = 'fixed'
        self.fields = dict(plaintext='0', count='1', threshold='4.5', sample='0')
        self.focus = None
        self.replace_on_input = False
        self.collections = []
        self.selected = None
        self.pending = None
        self.previous_selection = None
        self.slots = [None, None]
        self.next_slot = 0
        self.result = None
        self.started = None
        self.message = 'Choose a chip and acquisition settings, then take a trace.'
        self.buttons = []
        self.field_rects = []
        self.dropdown = None
        self.dropdown_offset = 0
        self.dropdown_cursor = 0
        self.dropdown_rows = []
        self.dropdown_bounds = pygame.Rect(0, 0, 0, 0)

    def busy(self):
        return self.terminal.analysis_future is not None or (self.started is not None and self.fraction() < 1)

    def fraction(self):
        return 1 if self.started is None else min(1, (pygame.time.get_ticks() - self.started) / 2000)

    def action(self, callback):
        output = io.StringIO()
        try:
            with contextlib.redirect_stdout(output):
                callback()
        except (ValueError, OSError) as error:
            output.write(str(error))
        if output.getvalue().strip():
            self.message = output.getvalue().strip().splitlines()[0]
            self.terminal.write(output.getvalue())
        self.game.sync_stage_header()

    def take(self):
        if self.busy():
            return
        count = self.game.number(self.fields['count'], 1, 50000)
        plaintext = self.game.number(self.fields['plaintext'], 0, 255) if self.mode == 'fixed' else 0
        chip, mode = self.chip, self.mode
        self.started = pygame.time.get_ticks()
        self.previous_selection = self.selected
        self.pending = None
        self.selected = None
        self.message = f'Acquiring {count} {mode}-plaintext trace(s) from chip {chip}…'
        def complete(batch):
            batch['chip'] = chip
            batch['name'] = self.collection_name(batch, len(self.collections) + 1)
            self.collections.append(batch)
            self.selected = len(self.collections) - 1
            self.message = f'{batch["name"]} ready.'
        self.terminal.start_job('Taking traces',
            lambda cancel, progress: collect_batch(self.game.chips[chip - 1], self.game.secret_key,
                                                   count, mode, plaintext, cancel, progress,
                                                   lambda snapshot: setattr(self, "pending", snapshot)), complete)

    def send(self):
        if self.selected is not None and not self.busy():
            slot = self.next_slot
            self.slots[slot] = self.selected
            self.next_slot = 1 - slot
            self.result = None
            self.message = f'{self.description(self.selected)} → Group {"AB"[slot]}. Open Compare distributions.'

    def switch_page(self, page):
        self.page = page
        self.dropdown = None
        self.focus = None

    def dropdown_options(self):
        return [i for i, c in enumerate(self.collections)
                if self.dropdown != 'capture' or c['chip'] == self.chip]

    def open_dropdown(self, owner, rect):
        if self.dropdown == owner:
            self.dropdown = None
            return
        self.dropdown = owner
        self.dropdown_anchor = pygame.Rect(rect)
        options = self.dropdown_options()
        selected = self.selected if owner == 'capture' else self.slots[owner]
        self.dropdown_cursor = options.index(selected) if selected in options else 0
        self.dropdown_offset = max(0, self.dropdown_cursor - 3)

    def select_distribution(self, index):
        if self.dropdown == 'capture':
            self.selected = index
            self.pending = None
            self.started = None
        else:
            self.slots[self.dropdown] = index
            self.result = None
        self.dropdown = None

    def dropdown_control(self, owner, rect):
        selected = self.selected if owner == 'capture' else self.slots[owner]
        self.button(self.description(selected), rect,
                    lambda: self.open_dropdown(owner, rect), active=self.dropdown == owner,
                    enabled=any(owner != 'capture' or c['chip'] == self.chip for c in self.collections) and not self.busy())
        self.label('v', rect[0] + rect[2] - 24, rect[1] + 10)

    def draw_dropdown(self):
        self.dropdown_rows = []
        if self.dropdown is None:
            return
        commands = getattr(self.terminal, "ui_text_commands", None)
        if commands is not None:
            self.terminal.ui_overlay_start = len(commands)
        options = self.dropdown_options()
        visible = min(7, len(options))
        self.dropdown_offset = max(0, min(self.dropdown_offset, len(options) - visible))
        anchor = self.dropdown_anchor
        height = max(1, visible) * 36 + 30
        top = anchor.bottom + 5
        if top + height > 680:
            top = anchor.top - height - 5
        box = pygame.Rect(anchor.x, top, anchor.width, height)
        self.dropdown_bounds = box
        pygame.draw.rect(self.terminal.screen, (7, 12, 19), box.move(4, 5), border_radius=7)
        pygame.draw.rect(self.terminal.screen, (28, 42, 56), box, border_radius=7)
        pygame.draw.rect(self.terminal.screen, (88, 132, 153), box, 1, border_radius=7)
        for row, position in enumerate(range(self.dropdown_offset, self.dropdown_offset + visible)):
            index = options[position]
            rect = pygame.Rect(box.x + 4, box.y + 4 + row * 36, box.width - 8, 34)
            if position == self.dropdown_cursor:
                pygame.draw.rect(self.terminal.screen, (41, 74, 85), rect, border_radius=4)
            self.label(self.description(index), rect.x + 8, rect.y + 9)
            self.dropdown_rows.append((rect, index))
        self.label(self.dropdown_footer(len(options)), box.x + 12, box.bottom - 23, (143, 166, 183))

    def dropdown_footer(self, count):
        return f'{count} saved collections · scroll or use arrow keys'

    def run_test(self):
        if None in self.slots:
            raise ValueError('Select a collection for both groups.')
        if self.slots[0] == self.slots[1]:
            raise ValueError('Choose two different collections for independent groups.')
        a, b = [self.collections[i] for i in self.slots]
        if min(a['count'], b['count']) < 2:
            raise ValueError('Each group needs at least 2 traces to estimate its variance.')
        threshold = float(self.fields['threshold'])
        if not math.isfinite(threshold) or threshold <= 0:
            raise ValueError('Choose a positive, finite t threshold.')
        values = welch_t(a['mean'], a['variance'], b['mean'], b['variance'], a['count'], b['count'])
        peak = int(np.argmax(np.abs(values)))
        self.result = dict(chip=a['chip'], fixed_count=a['count'], random_count=b['count'],
                           plaintext=a['plaintext'], threshold=threshold, values=values.tolist(),
                           peak_sample=peak, peak_t=float(values[peak]),
                           crossings=int(np.sum(np.abs(values) > threshold)),
                           groups=[dict(collection=i + 1, chip=c['chip'], count=c['count'],
                                        mode=c['mode'], plaintext=c['plaintext'], name=self.description(i))
                                   for i, c in zip(self.slots, (a, b))])
        # Cross-chip comparisons are drawable experiments, but do not establish
        # fixed-versus-random evidence for a particular chip's assessment.
        if a['chip'] == b['chip']:
            self.game.tests[a['chip']] = self.result.copy()
            self.game.last_test = a['chip']
        self.game.threshold = threshold
        self.message = f'Peak |t| = {abs(values[peak]):.2f} at sample {peak}; {self.result["crossings"]} samples cross threshold.'
        if not self.result['crossings']:
            self.message += ' Inconclusive; consider your inputs and collection sizes.'

    def event(self, event):
        if self.dropdown is not None:
            options = self.dropdown_options()
            if event.type == pygame.MOUSEWHEEL:
                self.dropdown_offset -= event.y
                return
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.dropdown = None
                elif event.key in (pygame.K_UP, pygame.K_DOWN) and options:
                    self.dropdown_cursor = (self.dropdown_cursor + (1 if event.key == pygame.K_DOWN else -1)) % len(options)
                    self.dropdown_offset = max(0, self.dropdown_cursor - 3)
                elif event.key == pygame.K_RETURN and options:
                    self.select_distribution(options[self.dropdown_cursor])
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for rect, index in self.dropdown_rows:
                    if rect.collidepoint(event.pos):
                        self.select_distribution(index)
                        return
                self.dropdown = None
                return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.focus = None
            for rect, key in self.field_rects:
                if rect.collidepoint(event.pos):
                    self.focus = key
                    self.replace_on_input = True
                    return
            for rect, callback in self.buttons:
                if rect.collidepoint(event.pos):
                    self.action(callback)
                    return
            if self.page == 'ttest' and self.result and self.graph_rect.collidepoint(event.pos):
                self.fields['sample'] = str(round((event.pos[0] - self.graph_rect.left) * 199 / self.graph_rect.width))
        elif event.type == pygame.TEXTINPUT and self.focus:
            self.fields[self.focus] = (('' if self.replace_on_input else self.fields[self.focus]) + event.text)[:12]
            self.replace_on_input = False
        elif event.type == pygame.KEYDOWN and self.focus:
            if event.key == pygame.K_BACKSPACE:
                self.fields[self.focus] = '' if self.replace_on_input else self.fields[self.focus][:-1]
                self.replace_on_input = False
            elif event.key == pygame.K_a and event.mod & pygame.KMOD_CTRL:
                self.fields[self.focus] = ''
            elif event.key in (pygame.K_RETURN, pygame.K_ESCAPE, pygame.K_TAB):
                self.focus = None

    def label(self, text, x, y, color=(197, 213, 224)):
        commands = getattr(self.terminal, "ui_text_commands", None)
        if commands is not None:
            commands.append((str(text), x, y, color))
        else:
            self.terminal.screen.blit(self.terminal.small_font.render(text, True, color), (x, y))

    def panel(self, rect):
        pygame.draw.rect(self.terminal.screen, (20, 30, 41), rect, border_radius=9)

    def button(self, text, rect, callback, active=False, enabled=True):
        rect = pygame.Rect(rect)
        pygame.draw.rect(self.terminal.screen, (35, 69, 77) if active else (29, 42, 55), rect, border_radius=5)
        self.label(text, rect.x + 8, rect.y + 8, (111, 231, 181) if enabled else (100, 115, 130))
        if enabled:
            self.buttons.append((rect, callback))

    def field(self, title, key, x, y, width=180):
        self.label(title, x, y)
        rect = pygame.Rect(x, y + 21, width, 30)
        pygame.draw.rect(self.terminal.screen, (22, 35, 46), rect)
        pygame.draw.rect(self.terminal.screen, (111, 231, 181) if self.focus == key else (65, 88, 107), rect, 1)
        text = self.fields[key] + ('|' if self.focus == key else '')
        columns = max(1, (width - 16) // self.terminal.small_font.size('M')[0])
        self.label(text[-columns:], x + 7, y + 28)
        self.field_rects.append((rect, key))

    def graph(self, rect, values, title, fraction=1, threshold=None):
        rect = pygame.Rect(rect)
        self.label(title, rect.x, rect.y)
        plot = pygame.Rect(rect.x + 36, rect.y + 28, max(10, rect.width - 48), max(10, rect.height - 54))
        pygame.draw.rect(self.terminal.screen, (9, 17, 25), plot)
        self.label('0', plot.x, plot.bottom + 3)
        self.label('199', plot.right - 24, plot.bottom + 3)
        for sample in (25, 50, 75, 100, 125, 150, 175):
            x = plot.x + sample * plot.width // 199
            pygame.draw.line(self.terminal.screen, (25, 38, 49), (x, plot.top), (x, plot.bottom))
            self.label(str(sample), x - 8, plot.bottom + 3)
        if values is None:
            self.label('No measurement yet', plot.x + 10, plot.y + 12)
            return plot
        values = np.asarray(values)
        finite = values[np.isfinite(values)]
        bound = max(1, float(np.max(np.abs(finite))) if len(finite) else 1, threshold or 0) * 1.15
        self.label(f'{bound:.1f}', rect.x, plot.y)
        self.label(f'{-bound:.1f}', rect.x, plot.bottom - 16)
        def py(v):
            return int(plot.centery - np.clip(v / bound, -1, 1) * plot.height / 2)
        pygame.draw.line(self.terminal.screen, (44, 60, 74), (plot.x, py(0)), (plot.right, py(0)))
        if threshold:
            for v in (-threshold, threshold):
                pygame.draw.line(self.terminal.screen, (238, 178, 96), (plot.x, py(v)), (plot.right, py(v)))
        n = min(len(values), int(len(values) * fraction))
        points = [(plot.x + i * plot.width // 199, py(float(values[i]))) for i in range(n)]
        if len(points) > 1:
            pygame.draw.lines(self.terminal.screen, (111, 231, 181), False, points, 2)
        return plot

    def draw(self):
        w, h = self.terminal.screen.get_size()
        self.buttons, self.field_rects = [], []
        self.label('LEAK ASSESSMENT', 24, 52, (143, 166, 183))
        self.label('Capture measurements. Compare distributions. Record your conclusion.', 24, 75)
        self.button('Capture bench', (24, 104, 180, 34), lambda: self.switch_page('capture'), self.page == 'capture')
        self.button('Compare distributions', (214, 104, 230, 34), lambda: self.switch_page('ttest'), self.page == 'ttest')
        self.button('Help & concepts', (454, 104, 180, 34), self.show_help, self.page == 'help')
        if self.page == 'capture':
            self.panel((16, 150, 268, 516))
            self.panel((296, 150, 648, 516))
            self.label('ACQUISITION', 32, 164, (143, 166, 183))
            for i in range(1, 5):
                self.button(f'Chip {i}', (28 + (i - 1) * 62, 190, 58, 32), lambda i=i: self.choose_chip(i), self.chip == i, not self.busy())
            self.draw_instrument()
            self.label('PLAINTEXT', 32, 368, (143, 166, 183))
            self.button('Fixed', (32, 392, 112, 32), lambda: setattr(self, 'mode', 'fixed'), self.mode == 'fixed', not self.busy())
            self.button('Random', (152, 392, 112, 32), lambda: setattr(self, 'mode', 'random'), self.mode == 'random', not self.busy())
            if self.mode == 'fixed':
                self.field('Plaintext byte · 0–255 or hex', 'plaintext', 32, 440, 232)
            else:
                self.label('New byte for each trace', 32, 452)
                self.label('Range 0–255', 32, 476, (143, 166, 183))
            self.field('Number of traces · 1–50,000', 'count', 32, 510, 232)
            self.button('Take trace' if not self.busy() else 'Acquiring…', (32, 582, 232, 38), self.take, active=True, enabled=not self.busy())
            self.label('Fixed, hidden secret key', 32, 638, (143, 166, 183))
            self.label('SAVED MEASUREMENTS', 312, 164, (143, 166, 183))
            self.dropdown_control('capture', (312, 190, 616, 36))
            batch = self.collections[self.selected] if self.selected is not None else self.pending
            fraction = self.fraction()
            self.graph((312, 246, 616, 170), batch['first'] if batch else None, 'Example trace · power (a.u.) vs time sample', fraction)
            self.graph((312, 432, 616, 170), batch['mean'] if batch else None, 'Collection mean · power (a.u.) vs time sample', fraction)
            if self.selected is not None and not self.busy():
                self.button(f'Send to group {"AB"[self.next_slot]}', (312, 618, 196, 32), self.send, active=True)
                self.label('Available in Compare distributions', 524, 626, (143, 166, 183))
            if self.busy():
                self.button('Cancel capture', (312, 618, 196, 32), self.terminal.cancel_job,
                            enabled=self.terminal.analysis_future is not None)
        elif self.page == 'ttest':
            self.panel((16, 150, 928, 158))
            self.label('DISTRIBUTIONS', 32, 164, (143, 166, 183))
            for slot in range(2):
                self.label(f'Group {"AB"[slot]}', 32, 202 + slot * 48)
                self.dropdown_control(slot, (116, 190 + slot * 48, 812, 36))
            self.panel((16, 320, 928, 346))
            self.field('Absolute t threshold', 'threshold', 32, 334, 180)
            self.button('Run t-test', (230, 355, 152, 32), self.run_test, active=True, enabled=not self.busy())
            self.graph_rect = self.graph((32, 404, 896, 174), self.result['values'] if self.result else None,
                       'Welch t-statistic · time sample (click to select)', threshold=self.result['threshold'] if self.result else None)
            if self.result:
                try:
                    sample = self.game.number(self.fields['sample'], 0, 199)
                    x = self.graph_rect.x + sample * self.graph_rect.width // 199
                    pygame.draw.line(self.terminal.screen, (238, 178, 96), (x, self.graph_rect.top), (x, self.graph_rect.bottom))
                    self.label(f'Sample {sample} · t = {self.result["values"][sample]:.3f}', 406, 362)
                except ValueError:
                    pass
            self.field('Leak sample · 0–199', 'sample', 32, 592, 180)
            self.button('Submit chip + sample', (230, 613, 224, 32), self.submit_guess, enabled=self.result is not None)
            self.label('Uses chip from group A', 480, 622, (143, 166, 183))
        else:
            import textwrap
            paragraphs = [
                'Investigate which chip has input-dependent power consumption and identify a time sample where the effect occurs.',
                'On the capture bench, select a chip. A simulated multimeter measures relative power over 200 time samples during one modeled AES S-box computation. The secret key stays fixed and hidden throughout stage 1.',
                'Fixed plaintext uses your chosen byte for every trace. Random plaintext chooses a fresh byte from 0–255 for each trace. Number of traces controls how many independent measurements are collected. The upper graph shows one example; the lower graph averages only the current collection. Both plots fill over two seconds, regardless of collection size.',
                'Send saved collections to T-test. Open either group dropdown to select a named collection; scroll to browse longer lists. Welch’s t-test compares their sample means using their variances and sizes. Each group needs at least two traces and must be a different collection. The chip and capture settings for each group remain visible; decide whether your comparison supports your conclusion.',
                'Choose a positive t threshold and run the test. The orange lines mark the cutoff. Click the graph or type a sample index, then submit the chip and sample you identified. A large absolute t statistic provides evidence of different means; a result below the cutoff is inconclusive. Think about your input choices, measurement noise, and collection sizes.',
                'Stages 2 and 3 unlock through play. Click an unlocked stage above to revisit it. Stages 2 and 3 have their own workspaces and Help & concepts tabs.'
            ]
            y = 164
            for paragraph in paragraphs:
                for line in textwrap.wrap(paragraph, 96):
                    self.label(line, 24, y)
                    y += 20
                y += 10
        import textwrap
        self.panel((16, 680, 928, 64))
        for i, line in enumerate(textwrap.wrap(self.message, 100)[:2]):
            self.label(line, 32, 694 + i * 20, (238, 205, 151))
        self.draw_dropdown()

    def choose_chip(self, chip):
        self.chip = chip
        self.pending = None
        self.selected = next((i for i in range(len(self.collections) - 1, -1, -1)
                              if self.collections[i]['chip'] == chip), None)
        self.started = None

    @staticmethod
    def collection_name(collection, number):
        inputs = f'Fixed PT 0x{collection["plaintext"]:02X}' if collection['mode'] == 'fixed' else 'Random PT 0–255'
        count = collection['count']
        return f'C{number:03d} · Chip {collection["chip"]} · {inputs} · {count:,} {"trace" if count == 1 else "traces"}'

    def description(self, index):
        if index is None:
            return 'Choose a saved collection'
        c = self.collections[index]
        return c.get('name') or self.collection_name(c, index + 1)

    def submit_guess(self):
        self.game.guess([str(self.result['chip']), self.fields['sample']])

    def show_help(self):
        self.switch_page('help')

    def draw_instrument(self):
        screen = self.terminal.screen
        offset = 88
        screen = screen.subsurface((0, offset, screen.get_width(), screen.get_height() - offset))
        # Native vector illustration keeps the distributable independent of image assets.
        pygame.draw.rect(screen, (218, 171, 65), (24, 150, 96, 116), border_radius=9)
        pygame.draw.rect(screen, (28, 53, 48), (35, 160, 74, 33), border_radius=3)
        self.label('POWER', 40, 169 + offset, (154, 231, 172))
        pygame.draw.circle(screen, (36, 43, 47), (72, 226), 21)
        pygame.draw.line(screen, (190, 203, 215), (72, 226), (85, 214), 3)
        pygame.draw.rect(screen, (45, 57, 68), (188, 184, 70, 62), border_radius=4)
        for y in range(191, 245, 10):
            pygame.draw.line(screen, (171, 183, 190), (180, y), (188, y), 3)
            pygame.draw.line(screen, (171, 183, 190), (258, y), (266, y), 3)
        self.label(f'CHIP {self.chip}', 194, 207 + offset)
        pygame.draw.lines(screen, (231, 105, 110), False, [(52, 258), (52, 275), (163, 275), (180, 221)], 3)
        pygame.draw.lines(screen, (140, 162, 182), False, [(92, 258), (143, 258), (180, 201)], 3)
