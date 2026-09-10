# PYTHON-Translate

**v1.1.0** — Local-first desktop translator for Windows. Offline translation with [Argos Translate](https://github.com/argosopentech/argos-translate), optional screen OCR, AI text rewrite (Gemini or Ollama), and a two-pane editor with history.

**Python 3.12.x required** (not 3.13+ for the full Argos stack).

## Quick start

```bash
py -3.12 -m pip install -r requirements.txt
py -3.12 translate_app.py
```

**Windows:** double-click **`Translate.vbs`** for the GUI (no console). Or **`Translate.cmd`** for a guided menu (GUI / translate / OCR) and CLI passthrough (`Translate.cmd translate …`).

Verify everything loads:

```bash
py -3.12 translate_app.py --self-check
```

On first run, open **Languages** and install the pairs you need (e.g. Greek ↔ English).

## Features

- **Translate** — Argos offline; optional LibreTranslate fallback when a pair is missing
- **OCR** — Snip a screen region (Windows OCR by default; RapidOCR and others in Options)
- **Rewrite** — Polish or fix text via Gemini or local Ollama (per-pane presets)
- **Files** — Translate PDF/DOCX from the toolbar **File** button; **Save** on each pane (also File menu)
- **Rich text** — Bold, italic, underline, and color preserved where possible
- **Tray & hotkeys** — Work from other apps without focusing the window
- **History** — Recent translations with pin/filter

Settings and API keys are stored in `data/config.json` (gitignored).

## Desktop app

```bash
py -3.12 translate_app.py
# same as:
py -3.12 -m translator gui
```

**Toolbar (row 1):** language pair, **Translate**, **OCR**, **File**  
**Toolbar (row 2):** Paste, pane swap/clear/copy/undo, **OCR+Trans**, **On top**

- **OCR+Trans** (unchecked) → snip fills **Original** only; click **Translate** when ready  
- **Tab** in a text pane switches focus to the other pane  
- **Ctrl+Enter** translates from either pane  

Close the window (**X**): minimizes to tray if enabled in Options → General (requires tray icon); otherwise quits.

**Start minimized:** Options → General → *Start minimized* (tray if enabled, else taskbar).

## Command line

All tools can run without the GUI:

```bash
py -3.12 -m translator help
```

| Command | Example |
| --- | --- |
| `translate` | `py -3.12 -m translator translate "hello" --from en --to el` |
| `translate` file | `py -3.12 -m translator translate -i in.txt --from el --to en` → `in.en.txt` |
| `translate` PDF/DOCX | `py -3.12 -m translator translate -i report.pdf --from el --to en` |
| `translate` folder | `py -3.12 -m translator translate -i scans/ --from el --to en [--watch]` |
| `translate` snip | `py -3.12 -m translator translate --snip --from el --to en` |
| `ocr` | `py -3.12 -m translator ocr scan.png` → `scan.txt` |
| `ocr` folder / snip | `py -3.12 -m translator ocr scans/ [--watch]` · `ocr --snip -o snip.txt` |
| `rewrite` | `py -3.12 -m translator rewrite -i text.txt --preset fix_ocr` |
| `pipeline` | `py -3.12 -m translator pipeline scan.png --from el --to en` |
| `presets` | `py -3.12 -m translator presets --show` |

`-i` without `-o` writes an auto-named file **and** prints. `-o path` writes only. `--json` / `--bilingual` change the payload. Glossary terms from Options apply unless `--no-glossary`.

Windows launcher in this folder:

```bat
Translate.vbs
Translate.cmd
Translate.cmd translate -i in.txt --from el --to en
Translate.cmd ocr scan.png
```

Compose a chain manually:

```bash
py -3.12 -m translator ocr scan.png -o text.txt
py -3.12 -m rewrite --preset fix_ocr -i text.txt -o fixed.txt
py -3.12 -m translator translate -i fixed.txt --from el --to en
```

The **`rewrite/`** package is standalone (copy it to other projects; only needs `httpx`):

```bash
py -3.12 -m rewrite --list-presets
py -3.12 -m rewrite --preset fix_ocr -i messy.txt
```

## Global hotkeys (defaults)

Configure under **Options → Hotkeys**. Press a combo to set; **×**, Backspace/Delete, or **Clear all hotkeys** to disable. Save to apply. Selection hotkeys need text highlighted in another app first.

| Combo | Action |
| --- | --- |
| Ctrl+Shift+O | OCR capture → Original |
| Ctrl+Shift+Alt+O | OCR capture, then translate |
| Ctrl+Shift+R | Translate selection in place |
| Ctrl+Shift+Alt+R | Rewrite selection in place |
| Ctrl+Shift+W | Rewrite focused pane |
| Ctrl+Shift+A | Show window |

## Rewrite (optional)

1. Get a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)  
2. **Options → Rewrite** — paste key, pick model, edit prompts  
3. Use **Rewrite** on Original or Translation, or enable **Rewrite before/after Translate**

Or use **Ollama** locally: set engine to `ollama` in Options.

## Project layout

```
Translate.vbs         # GUI (no console) — double-click this
Translate.cmd         # Guided menu, or CLI: Translate.cmd translate …
translate_app.py      # GUI entry (py -3.12 translate_app.py)
translator/           # Argos, OCR, UI, CLI
rewrite/              # Standalone Gemini/Ollama rewrite package
data/                 # config.json, history.json (local, not committed)
DEV.md                # Developer notes, engine details, pitfalls
```

## Requirements

- Windows (OCR snip, tray, global hotkeys are Win32-oriented)
- Python 3.12.x
- See `requirements.txt` for Python packages

## License / author

**Alex of Rhodes** — [alexofrhodes@gmail.com](mailto:alexofrhodes@gmail.com) · [GitHub](https://github.com/alexofrhodes)
