# ECE 576 Leakage Assesment, Profiling, and Key Recovery.

Explore how simulated power measurements can reveal information about a chip's computations.

## Run the game

From the project folder, create a Python virtual environment.

```bash
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS or Linux, or
`.venv\Scripts\activate.bat` in Windows Command Prompt. Then install the
dependencies and start the game.

```bash
python -m pip install -r requirements.txt
python main.py
```

When the game starts, you can paste an API key for the optional AI helper
(OpenAI, Anthropic, Google Gemini, Groq, OpenRouter, or xAI) with Ctrl+V and
press Enter, or press Enter to skip. Then enter your WPI username when prompted.

## AI helper

Click the **HELP** button in the top-right corner to open the helper. If you
skipped the key at startup, you can paste one there. The helper can see your
current progress and results, so you can ask it about a concept or a control
when you're stuck. It gives hints, not answers. Your key stays in memory only
while the game is open. Using the helper may cost money on your API account.

## Play

1. **Leak assessment.** Investigate the four chips and decide where the evidence points.
2. **Profiling.** Use the controlled copy to build a model from your measurements.
3. **Key recovery.** Evaluate your model against new observations and submit a key-byte guess.

Stage 1 uses the capture bench and a separate t-test screen. Select a chip,
adjust capture settings, and use **Take trace**. Use **Saved measurements** to revisit named captures and the dropdowns in
**Compare distributions** to select each group. The **Help & concepts** tab
explains the controls.

Stage 2 uses a profiling workspace. Apply your capture settings, collect
measurements, and review the graph and table before submitting your profile.
Use **How labels form** to inspect a captured example. Its **Help & concepts**
tab explains the controls.

Stage 3 uses a recovery workspace. Apply target plaintexts, collect measurements,
and use the dropdowns to inspect traces and secret-key candidate fits. The
**Candidate ranking** tab includes result export; **Help & concepts** explains the
controls. Use the plots, your own experiments, and outside research to
decide what the results mean.

Click an unlocked stage at the top of the screen to revisit it. Stages 2 and 3
unlock as you progress. Finish or cancel a running capture before switching stages.

Click a text field to edit it; Ctrl+A clears the field. Dropdowns support the
mouse wheel and arrow keys, Enter selects an option, and Escape closes the list.
Use **Export results** to save your evidence. Close the window to quit.
