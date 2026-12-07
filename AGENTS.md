# Repository guidance

Keep game/README.md student-facing. Include setup, launch instructions, basic controls,
and a broad description of the three stages. Keep test commands, implementation
details, and strategies for solving the lab out of the README. Detailed command
syntax and conceptual guidance belong in the game's stage-specific help.

## Code map

All runtime files and the student README live in `game/`. Distribute that
folder to students. Keep contributor guidance, the proposal, and tests at
the repository root. The paths below are relative to `game/`.

- `main.py` launches the Pygame application.
- `session.py` owns game state, command dispatch, progression, and result exports.
- `help.py` defines public command names, aliases, stage permissions, and student-facing goals.
- `terminal.py` handles input, completion, rendering, and background capture jobs.
- `assessment_ui.py` provides the stage-1 capture bench and collection-based Welch
  comparison. Collections retain one example trace, means, unbiased variances,
  and acquisition settings. The hidden key stays fixed while plaintext varies.
  All three stages use graphical controls. The command
  backend remains available for automated verification.
- `profile_ui.py` provides stage-2 profile settings, collection, class statistics,
  and explicit submission. It shares the assessment widgets and calls the
  existing command backend for validation and progression. Captured profile
  examples show the known computation and actual sample power. Submission uses
  `analysis.profile_ready` (nine counts >=20, finite means and standard deviations,
  nonnegative standard deviations); `monotonic` is a diagnostic, never a gate.
- `recovery_ui.py` provides stage-3 target acquisition, named trace and candidate
  dropdowns, profile overlays, key submission, and export. Post-win candidate
  inspection remains available while new experiments are disabled. Each new
  capture immediately displays the top-scoring candidate and makes the full
  ranking available. The headless command backend retains direct scoring access.
- `helper.py` provides the optional AI helper: key-prefix provider detection
  (Anthropic, or OpenAI-compatible chat completions), a system prompt built from
  `help.py` and the stage help constants, a per-message snapshot of visible game
  state (`describe_game`), background requests via `urllib`, and the corner
  icon and chat overlay. `main.py` asks for the key, which is masked, before the username.
  Keep the hidden key, chip classifications, leak windows, and the username out of
  `describe_game`. Tests inject a fake transport, so they never use the network.
- `chip.py` models the simulated chips. `analysis.py` processes their measurements.

Keep dispatch, help, and completion aligned when changing commands. The public
stages are numbered 1–3. Profiling requires a completed t-test for the correctly
identified chip and a valid leak sample. That sample carries forward. A valid
profile remains editable until `submit-profile` succeeds. Key recovery requires
explicit target plaintext selection. Preserve completed results when a capture
is cancelled, and keep the hidden key and chip classifications out of exports.

## Verification

Use the project virtual environment with the dependencies in `game/requirements.txt`. Run from the repository root.

```bash
PYTHONPATH=game .venv/bin/python -m unittest discover -s tests -v
```

The suite covers statistics, candidate scoring, a seeded playthrough, stage
permissions, input validation, exports, cancellation, and headless Pygame
rendering. For visual changes, exercise the affected screen at the default size
and after resizing.
