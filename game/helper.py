"""Optional AI helper bot: provider detection, game context, and the chat overlay.

The helper talks to whichever chat API matches the key the student supplies.
Only the Python standard library is used, so no extra packages are needed.
Optional environment overrides: HELPER_MODEL picks the model, and
HELPER_BASE_URL points an unrecognized key at any OpenAI-compatible
chat-completions endpoint.
"""
import json
import os
import textwrap
import threading
import urllib.error
import urllib.request

import pygame

from help import STAGE_GOALS, STAGE_TITLES, help_texts

# (display name, key prefix, API style, endpoint, default model). Order matters:
# more specific prefixes must precede the generic "sk-".
PROVIDERS = (
    ("Anthropic", "sk-ant-", "anthropic", "https://api.anthropic.com/v1/messages", "claude-opus-5-5"),
    ("OpenRouter", "sk-or-", "openai", "https://openrouter.ai/api/v1/chat/completions", "openrouter/auto"),
    ("OpenAI", "sk-", "openai", "https://api.openai.com/v1/chat/completions", "gpt-5-mini"),
    ("Google Gemini", "AIza", "openai",
     "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "gemini-2.5-flash"),
    ("Groq", "gsk_", "openai", "https://api.groq.com/openai/v1/chat/completions", "llama-3.3-70b-versatile"),
    ("xAI", "xai-", "openai", "https://api.x.ai/v1/chat/completions", "grok-4"),
)
KEY_FORMATS = "OpenAI, Anthropic, Google Gemini, Groq, OpenRouter, or xAI"


class HelperError(Exception):
    pass


def detect_provider(key):
    """Return (name, style, url, model) for a key, or None when it is unrecognized."""
    for name, prefix, style, url, model in PROVIDERS:
        if key.startswith(prefix):
            return name, style, url, model
    base = os.environ.get("HELPER_BASE_URL")
    if base:
        url = base.rstrip("/")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        return "Custom endpoint", "openai", url, None
    return None


def post_json(url, headers, body, timeout=120):
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "chip-lab-helper", **headers})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        message = detail.strip()[:300] or error.reason
        try:
            data = json.loads(detail)
            if isinstance(data, list) and data:
                data = data[0]
            found = data.get("error", data)
            message = found.get("message", message) if isinstance(found, dict) else str(found)
        except (ValueError, AttributeError):
            pass
        hint = {401: " Check that the API key is correct.",
                403: " The key may lack access to this model.",
                404: " The model may be unavailable; set HELPER_MODEL or add a model after the key.",
                429: " Rate or credit limit reached; wait or check your account."}.get(error.code, "")
        raise HelperError(f"HTTP {error.code}: {message}{hint}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise HelperError(f"Network error: {getattr(error, 'reason', error)}") from None
    except ValueError:
        raise HelperError("The service returned a response that was not JSON.") from None


def system_prompt():
    from assessment_ui import HELP_PARAGRAPHS
    from profile_ui import HELP_SECTIONS as PROFILE_HELP
    from recovery_ui import HELP_SECTIONS as RECOVERY_HELP
    stage_help = ("Stage 1 Leak assessment screen help:\n" + "\n".join(HELP_PARAGRAPHS)
                  + "\n\nStage 2 Profiling screen help:\n"
                  + "\n".join(f"{title}: {text}" for title, text in PROFILE_HELP)
                  + "\n\nStage 3 Key recovery screen help:\n"
                  + "\n".join(f"{title}: {text}" for title, text in RECOVERY_HELP))
    goals = "\n\n".join(f"{title}: {goal}" for title, goal in zip(STAGE_TITLES, STAGE_GOALS))
    concepts = "\n\n".join(help_texts[topic] for topic in
                           ("assessment", "welch-t-test", "profiling", "hamming-weight", "recovery"))
    return f"""You are the built-in helper for Chip Lab, a Pygame teaching game for a university
course on hardware security (ECE 576). Students learn side-channel analysis on simulated chips:
stage 1 finds which of four chips leaks data-dependent power and at which time sample (fixed-vs-random
Welch t-test), stage 2 builds a Hamming-weight power profile on a controlled copy of that chip with a
known key, and stage 3 uses the profile to recover one secret AES key byte from the target chip.

How to help:
- The student clicked the helper because they are stuck. Give a bit of help, not the solution.
  Prefer a hint, a guiding question, or an explanation of the relevant concept, then let them try.
- Never state which chip leaks, which sample to submit, or which key byte is correct, even if their
  results make it obvious. Help them read their own evidence instead. If they are completely stuck
  after several hints, you may point at what in their results deserves a closer look.
- You cannot see hidden game data (the secret key, which chip leaks). Do not pretend to know it.
- Explain statistics and side-channel ideas clearly and accurately; outside knowledge is welcome.
- The student uses graphical controls (buttons, fields, dropdowns, tabs). Some reference text below
  names typed commands such as run-ttest; translate those into the matching on-screen controls.
- Reply in plain text for a small chat panel: no Markdown headings, tables, or code blocks. Keep
  answers short, usually under 120 words, unless the student asks for more depth.
- Each student message is preceded by a snapshot of their current game state. Use it to tailor help.
- Stay on the lab and related course topics. Politely decline unrelated requests.

STAGE GOALS
{goals}

ON-SCREEN HELP
{stage_help}

CONCEPT REFERENCE
{concepts}"""


def summarize_ttest(test):
    values = test.get("values") or []
    over = [i for i, value in enumerate(values) if abs(value) > test["threshold"]]
    span = f"; samples over threshold span {over[0]}-{over[-1]}" if over else ""
    groups = test.get("groups")
    if groups:
        setup = " vs ".join(f"{g['name']}" for g in groups)
    else:
        setup = (f"{test['fixed_count']} fixed (byte {test['plaintext']}) vs "
                 f"{test['random_count']} random traces")
    return (f"{setup}; threshold {test['threshold']:g}; peak t {test['peak_t']:+.2f} at sample "
            f"{test['peak_sample']}; {test['crossings']} samples exceed the threshold{span}")


def describe_game(game):
    """Summarize what the student can already see. Hidden values are never included."""
    if game is None or game.username is None:
        return "The student has not entered a username yet, so the game has not started."
    terminal = game.terminal
    unlocked = 2 if game.profile_submitted else (1 if game.selected is not None else 0)
    lines = [f"Current stage: {game.stages[game.stage]} (stages unlocked: 1-{unlocked + 1})"]
    ui = terminal.stage_ui() if hasattr(terminal, "stage_ui") else None
    if ui is not None:
        lines.append(f"Screen tab: {ui.page}. Status line: {ui.message}")
    if terminal.analysis_future is not None:
        done, total = terminal.job_progress
        lines.append(f"A capture is running ({done}/{total}).")
    assessment = getattr(terminal, "assessment_ui", None)
    if assessment is not None and assessment.collections:
        names = [assessment.description(i) for i in range(len(assessment.collections))]
        shown = names[-15:]
        lines.append(f"Stage 1 saved collections ({len(names)} total"
                     f"{', latest 15 shown' if len(names) > 15 else ''}): " + "; ".join(shown))
        slots = [assessment.description(i) if i is not None else "empty" for i in assessment.slots]
        lines.append(f"T-test groups: A = {slots[0]}; B = {slots[1]}")
        if assessment.result is not None:
            lines.append("Most recent t-test: " + summarize_ttest(assessment.result))
    for chip, test in sorted(game.tests.items()):
        lines.append(f"Recorded same-chip t-test for chip {chip}: " + summarize_ttest(test))
    for guess in game.guesses[-5:]:
        lines.append(f"Chip guess: chip {guess['chip']}, sample {guess['sample']} -> "
                     f"{'accepted' if guess['correct'] else 'rejected'}")
    if game.selected is not None:
        lines.append(f"Accepted leak identification: chip {game.selected}, sample {game.sample}")
    if game.stage >= 1 and game.selected is not None:
        key = f"0x{game.profile_key:02X}" if game.profile_key is not None else "not set"
        inputs = (f"{len(game.profile_inputs)} bytes" if game.profile_inputs else "not set")
        lines.append(f"Profile settings: known key {key}; plaintexts {inputs}; "
                     f"{game.profile_trials} traces per plaintext")
        profile = game.profile
        if profile is not None:
            rows = []
            for hw in range(9):
                if profile["counts"][hw]:
                    rows.append(f"HW{hw}: n={profile['counts'][hw]}, mean={profile['means'][hw]:.3f}, "
                                f"sd={profile['stddev'][hw]:.3f}")
                else:
                    rows.append(f"HW{hw}: no data")
            lines.append("Profile classes: " + "; ".join(rows))
        lines.append(f"Profile submitted: {'yes' if game.profile_submitted else 'no'}")
    if game.stage >= 2:
        inputs = (f"{len(game.attack_inputs)} bytes" if game.attack_inputs else "not set")
        lines.append(f"Target plaintexts: {inputs}; attacks run: {len(game.attack_history)}")
        if game.attack is not None:
            top = ", ".join(f"0x{c:02X} ({game.attack['scores'][c]:.4f})"
                            for c in game.attack["ranking"][:5])
            lines.append(f"Latest attack: {game.attack['count']} traces; best candidates by mean "
                         f"squared distance: {top}")
        for guess in game.key_guesses[-5:]:
            lines.append(f"Key guess 0x{guess['key']:02X} -> {'correct' if guess['correct'] else 'incorrect'}")
    if game.completed:
        lines.append("The student has completed all three stages.")
    return "\n".join(lines)


class HelperBot:
    """Conversation state and background requests; safe to drive from the UI thread."""

    def __init__(self, context, transport=post_json):
        self.context = context
        self.transport = transport
        self.key = None
        self.provider = None
        self.messages = []
        self.transcript = []
        self.worker = None
        self.result = None
        self._system = None

    @property
    def configured(self):
        return self.provider is not None

    @property
    def busy(self):
        return self.worker is not None

    def configure(self, text):
        """Accept 'KEY' or 'KEY MODEL'. Returns a message describing the outcome."""
        parts = text.strip().split()
        if not parts:
            return "No key entered."
        key, model = parts[0], (parts[1] if len(parts) > 1 else None)
        found = detect_provider(key)
        if found is None:
            return (f"Unrecognized key format. Use an {KEY_FORMATS} key, "
                    "or set HELPER_BASE_URL for another OpenAI-compatible service.")
        name, style, url, default = found
        model = model or os.environ.get("HELPER_MODEL") or default
        if model is None:
            return "Add a model name after the key (for example: KEY model-name) or set HELPER_MODEL."
        self.key, self.provider = key, (name, style, url, model)
        self.messages.clear()
        self.transcript = [("note", f"Connected to {name} ({model}). Ask about whatever you're stuck on.")]
        return f"Helper bot ready: {name} ({model})."

    def forget_key(self):
        self.key = self.provider = None
        self.messages.clear()
        self.transcript = []

    def clear(self):
        self.messages.clear()
        self.transcript = [("note", "Conversation cleared.")]

    def ask(self, question):
        question = question.strip()
        if not question or self.busy or not self.configured:
            return False
        try:
            state = self.context()
        except Exception as error:  # Context is best-effort; never block the student.
            state = f"(Game state unavailable: {error})"
        self.messages.append({"role": "user", "content":
                              f"[Current game state]\n{state}\n\n[Student message]\n{question}"})
        self.transcript.append(("you", question))
        snapshot = list(self.messages)
        self.result = None
        self.worker = threading.Thread(target=self._run, args=(snapshot,), daemon=True)
        self.worker.start()
        return True

    def _run(self, messages):
        try:
            self.result = ("ok", *self.request(messages))
        except HelperError as error:
            self.result = ("error", str(error))
        except Exception as error:
            self.result = ("error", f"Unexpected error: {error}")

    def request(self, messages):
        name, style, url, model = self.provider
        if self._system is None:
            self._system = system_prompt()
        if style == "anthropic":
            data = self.transport(url, {"x-api-key": self.key, "anthropic-version": "2023-06-01"},
                                  {"model": model, "max_tokens": 8000, "system": self._system,
                                   "messages": messages})
            content = data.get("content") or []
            text = "".join(block.get("text", "") for block in content if block.get("type") == "text")
            if data.get("stop_reason") == "refusal" and not text:
                text = "The model declined to answer that. Try rephrasing your question."
            # Keep the full content blocks so later turns replay the conversation unchanged.
            return text.strip(), ({"role": "assistant", "content": content} if content else None)
        data = self.transport(url, {"Authorization": f"Bearer {self.key}"},
                              {"model": model,
                               "messages": [{"role": "system", "content": self._system}, *messages]})
        try:
            text = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError):
            raise HelperError("The service returned an unexpected response.") from None
        return text.strip(), ({"role": "assistant", "content": text} if text else None)

    def poll(self):
        """Apply a finished reply on the UI thread. Returns True when something changed."""
        if self.worker is None or self.worker.is_alive():
            return False
        self.worker = None
        result, self.result = self.result, None
        if result is None or result[0] == "error":
            self.messages.pop()  # Keep user/assistant turns alternating for the next request.
            self.transcript.append(("note", result[1] if result else "The request did not finish."))
            return True
        _, text, message = result
        if message is None:
            self.messages.pop()
            self.transcript.append(("note", "The helper returned an empty reply. Try asking again."))
        else:
            self.messages.append(message)
            self.transcript.append(("helper", text))
        return True


def clipboard_text():
    try:
        return (pygame.scrap.get_text() or "").replace("\r", "").replace("\n", " ")
    except (pygame.error, AttributeError):
        return ""


class HelperPanel:
    """Corner icon and chat overlay, drawn in window coordinates on top of every screen."""
    BACKGROUND = (19, 28, 39)
    BORDER = (65, 88, 107)
    GREEN = (111, 231, 181)
    BLUE = (102, 183, 255)
    AMBER = (238, 205, 151)
    TEXT = (197, 213, 224)
    MUTED = (110, 130, 148)

    def __init__(self, bot):
        self.bot = bot
        self.open = False
        self.input = ""
        self.scroll = 0
        self.unread = False
        self.close_rect = pygame.Rect(0, 0, 0, 0)
        self.font = pygame.font.SysFont("monospace", 15)
        self.bold = pygame.font.SysFont("monospace", 15, bold=True)
        self.small = pygame.font.SysFont("monospace", 13)

    @staticmethod
    def icon_rect(size):
        return pygame.Rect(size[0] - 62, 5, 52, 28)

    @staticmethod
    def panel_rect(size):
        width = max(200, min(440, size[0] - 20))
        return pygame.Rect(size[0] - width - 10, 44, width, max(160, size[1] - 54))

    def handle_event(self, event, size):
        """Return True when the event belongs to the helper."""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.icon_rect(size).collidepoint(event.pos):
                self.toggle()
                return True
            if not self.open:
                return False
            if self.close_rect.collidepoint(event.pos) or not self.panel_rect(size).collidepoint(event.pos):
                self.open = False
            return True
        if not self.open:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN:
            return True
        if event.type == pygame.MOUSEWHEEL:
            self.scroll = max(0, self.scroll + event.y * 3)
            return True
        if event.type == pygame.TEXTINPUT:
            self.input += event.text
            return True
        if event.type == pygame.KEYDOWN:
            ctrl = event.mod & pygame.KMOD_CTRL
            if event.key == pygame.K_ESCAPE:
                self.open = False
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.submit()
            elif event.key == pygame.K_BACKSPACE:
                self.input = self.input[:-1]
            elif event.key == pygame.K_v and ctrl:
                self.input += clipboard_text()
            elif event.key == pygame.K_a and ctrl:
                self.input = ""
            elif event.key == pygame.K_PAGEUP:
                self.scroll += 8
            elif event.key == pygame.K_PAGEDOWN:
                self.scroll = max(0, self.scroll - 8)
            return True
        return False

    def toggle(self):
        self.open = not self.open
        if self.open:
            self.unread = False
            self.scroll = 0

    def submit(self):
        text, self.input = self.input.strip(), ""
        self.scroll = 0
        if not text:
            return
        if not self.bot.configured:
            message = self.bot.configure(text)
            if not self.bot.configured:
                self.bot.transcript = [("note", message)]
            return
        if text.lower() == "/key":
            self.bot.forget_key()
        elif text.lower() == "/clear":
            self.bot.clear()
        elif self.bot.busy:
            self.input = text
        else:
            self.bot.ask(text)

    def wrapped(self, columns):
        rows = []
        if not self.bot.configured:
            intro = ("No helper connected. Paste an API key below and press Enter. Supported: "
                     f"{KEY_FORMATS}. To pick a model, type it after the key, separated by a space. "
                     "The key is kept only while the game is open.")
            entries = [("note", intro)] + [entry for entry in self.bot.transcript if entry[0] == "note"]
        else:
            entries = list(self.bot.transcript)
            if not any(kind != "note" for kind, _ in entries):
                entries.append(("note", "Tip: ask things like \"What does the t threshold mean?\" "
                                        "or \"Why won't my profile submit?\""))
        for kind, text in entries:
            speaker = {"you": "You", "helper": "Helper"}.get(kind)
            color = {"you": self.GREEN, "helper": self.TEXT}.get(kind, self.AMBER)
            first = True
            for paragraph in text.split("\n"):
                prefix = f"{speaker}: " if speaker and first else ""
                lines = textwrap.wrap(prefix + paragraph, columns) or [""]
                for line in lines:
                    bold = len(prefix) if first and prefix else 0
                    rows.append((line, color, bold))
                    first = False
            rows.append(("", color, 0))
        if self.bot.busy:
            dots = "." * (1 + pygame.time.get_ticks() // 400 % 3)
            rows.append(("Helper is thinking" + dots, self.MUTED, 0))
        return rows

    def draw(self, screen):
        if self.bot.poll() and not self.open:
            self.unread = True
        size = screen.get_size()
        icon = self.icon_rect(size)
        pygame.draw.rect(screen, (35, 59, 73) if self.open else (24, 38, 50), icon, border_radius=8)
        pygame.draw.rect(screen, self.GREEN, icon, 1, border_radius=8)
        label = self.bold.render("HELP", True, self.GREEN)
        screen.blit(label, label.get_rect(center=icon.center))
        if self.unread:
            pygame.draw.circle(screen, (255, 197, 112), (icon.right - 2, icon.top + 2), 5)
        if not self.open:
            return
        panel = self.panel_rect(size)
        pygame.draw.rect(screen, self.BACKGROUND, panel, border_radius=6)
        pygame.draw.rect(screen, self.BORDER, panel, 2, border_radius=6)
        provider = self.bot.provider
        title = "LAB HELPER" + (f" / {provider[0]}" if provider else "")
        screen.blit(self.bold.render(title, True, self.GREEN), (panel.left + 12, panel.top + 9))
        self.close_rect = pygame.Rect(panel.right - 32, panel.top + 6, 24, 22)
        pygame.draw.rect(screen, (35, 59, 73), self.close_rect, border_radius=4)
        x = self.font.render("x", True, self.TEXT)
        screen.blit(x, x.get_rect(center=self.close_rect.center))
        line_height = self.font.get_linesize()
        char_width = max(1, self.font.size("M")[0])
        columns = max(10, (panel.width - 24) // char_width)
        top, bottom = panel.top + 36, panel.bottom - 64
        rows = self.wrapped(columns)
        visible = max(1, (bottom - top) // line_height)
        self.scroll = min(self.scroll, max(0, len(rows) - visible))
        end = len(rows) - self.scroll
        previous = screen.get_clip()
        screen.set_clip(pygame.Rect(panel.left + 2, top, panel.width - 4, max(0, bottom - top)))
        for index, (line, color, bold) in enumerate(rows[max(0, end - visible):end]):
            y, left = top + index * line_height, panel.left + 12
            if bold:
                head = self.bold.render(line[:bold], True, color)
                screen.blit(head, (left, y))
                left += head.get_width()
            screen.blit(self.font.render(line[bold:], True, color), (left, y))
        screen.set_clip(previous)
        box = pygame.Rect(panel.left + 10, panel.bottom - 58, panel.width - 20, 28)
        pygame.draw.rect(screen, (13, 20, 29), box, border_radius=4)
        pygame.draw.rect(screen, self.BORDER, box, 1, border_radius=4)
        shown = "*" * len(self.input) if not self.bot.configured else self.input
        fit = max(1, (box.width - 20) // char_width)
        shown = "> " + shown[-(fit - 2):] if fit > 2 else ""
        screen.blit(self.font.render(shown, True, self.GREEN), (box.left + 6, box.top + 5))
        if pygame.time.get_ticks() % 1000 < 500:
            cx = box.left + 6 + self.font.size(shown)[0]
            pygame.draw.line(screen, self.GREEN, (cx, box.top + 5), (cx, box.bottom - 6), 2)
        hint = ("Enter: send | Ctrl+V: paste | Esc: close" if not self.bot.configured else
                "Enter: send | Esc: close | /clear | /key")
        screen.blit(self.small.render(hint, True, self.MUTED), (panel.left + 12, panel.bottom - 24))
