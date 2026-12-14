# PYTHON-Translate

Local-first desktop translator for Windows. Offline translation with [Argos Translate](https://github.com/argosopentech/argos-translate), optional screen OCR, AI text rewrite (Gemini or Ollama), and a two-pane editor with history.

![PYTHON-Translate app](docs/app.png)

**Python 3.12.x required** (not 3.13+ for the full Argos stack).

## Install

```bash
py -3.12 -m pip install -r requirements.txt
py -3.12 translate_app.py --self-check
```

On first GUI run, open **Languages**, refresh the catalog, and **Install** the pairs you need (e.g. English ↔ Greek). Install always downloads **both directions**.

Settings and API keys live in `data/config.json` (gitignored). History is `data/history.json`.

## How to start (Windows)

| File | What it does |
| --- | --- |
| **`Translate.vbs`** | Double-click → GUI, **no console** (preferred shortcut) |
| **`Translate.cmd`** | No args → guided menu; with args → CLI passthrough |
| `py -3.12 translate_app.py` | GUI from a terminal |
| `py -3.12 -m translator gui` | Same as above |

**Do not double-click `translate_app.py`** — Windows often uses the wrong Python and the window closes silently. Use **`Translate.vbs`** instead.

### Translate.cmd menu

1. Open GUI (closes the console, starts via VBS)  
2. Translate (guided — path/text, from/to; blank path = screen snip)  
3. OCR (guided — image path or snip)  
4. Help  
5. Self-check  

With arguments it forwards to the CLI:

```bat
Translate.cmd translate -i in.txt --from el --to en -o out.txt
Translate.cmd ocr scan.png -o scan.txt
Translate.cmd help
```

## Desktop app

```bash
py -3.12 translate_app.py
# or: py -3.12 -m translator gui
```

### Toolbar

**Row 1:** From / To languages · **Translate** · **OCR** · **File**  
**Row 2:** Paste · Swap / Clear / Copy / Undo · **OCR+Trans** · **On top**

| Control | Behavior |
| --- | --- |
| **Translate** | Original → Translation (Ctrl+Enter in either pane) |
| **OCR** | Snip a screen region; preview, then confirm |
| **OCR+Trans** (on) | After OCR confirm, also run Translate |
| **OCR+Trans** (off) | OCR fills **Original** only (also saved to History) |
| **File** | Translate on disk (PDF OCR path; DOCX/ODT/PPTX/EPUB/HTML/SRT via argos-translate-files; txt/md/…) |
| **On top** | Keep window above other apps |
| **Tab** | Move focus between panes |

Each pane has **Rewrite** (preset), formatting (Original), Copy / Save / Clear / Speak.

### Menus & Options

- **File** — Save Original / Translation · Quit  
- **Edit / Tools** — Languages, OCR engines, Rewrite prompts, Options  
- **Options → General** — tray, minimize-to-tray on **X**, start minimized, OCR+Trans default, copy OCR to clipboard, glossary  
- **Options → Rewrite** — Gemini key / Ollama, model, rewrite before/after Translate  
- **Options → Hotkeys** — global shortcuts (blank = disabled)  
- **Options → Appearance** — dark theme, font size  

Close (**X**): hides to tray if *Minimize to tray* + tray icon are on; otherwise quits.

### Languages

**Languages** dialog lists **bidirectional pairs** as one row (`English ↔ Greek`). English is listed first when the pair includes it (sorts under E).

1. **Refresh catalog** — download the Argos index (does not install)  
2. Select a pair → **Install** (both ways) or **Remove** (both ways)  
3. Filter / **Installed only** / sort by Pair or Status  

Argos needs packages per direction; the app installs both. Pivot via English works when both hops exist (e.g. `el↔en` and `en↔de` ⇒ `el→de`).

### History

Sidebar lists recent work (persisted in `data/history.json`):

- Successful **Translate** entries  
- **OCR-only** entries (when OCR+Trans is off)  
- **Pin** keeps an item at the top  
- **Clear** with a selection → deletes those rows; with no selection → clear all (asks about pinned)  
- Click a row to restore panes  

### OCR engines

**Options → OCR engines…** (or Tools): pick WinOCR / RapidOCR / EasyOCR / PaddleOCR, install packages, download language packs where applicable. WinOCR uses Windows language packs.

## Command line

```bash
py -3.12 -m translator help
```

### Output to a file

| Mode | Behavior |
| --- | --- |
| `-o path` | Write **only** to that file (no stdout) |
| `-i file` without `-o` | Write an **auto-named** file **and** print (e.g. `in.en.txt`, `scan.txt`) |
| Text / stdin only | Print to stdout (no file) |

```bash
# Translate → explicit file
py -3.12 -m translator translate -i in.txt --from el --to en -o out.txt
Translate.cmd translate -i in.txt --from el --to en -o out.txt

# Translate → auto name in.en.txt (+ print)
py -3.12 -m translator translate -i in.txt --from el --to en

# OCR → explicit file
py -3.12 -m translator ocr scan.png -o scan.txt
Translate.cmd ocr scan.png -o scan.txt

# OCR snip → file
py -3.12 -m translator ocr --snip -o snip.txt
```

### Commands

| Command | Example |
| --- | --- |
| `gui` | `py -3.12 -m translator gui` |
| `translate` text | `… translate "hello" --from en --to el` |
| `translate` file | `… translate -i in.txt --from el --to en` → `in.en.txt` |
| `translate` docs | `… translate -i report.pdf` · `note.md` · `deck.pptx` · `subs.srt` |
| `translate` folder | `… translate -i scans/ --from el --to en [--watch]` |
| `translate` snip | `… translate --snip --from el --to en` |
| `ocr` | `… ocr scan.png` → `scan.txt` |
| `ocr` folder / snip | `… ocr scans/ [--watch]` · `… ocr --snip -o snip.txt` |
| `rewrite` | `… rewrite -i text.txt --preset fix_ocr` |
| `pipeline` | `… pipeline scan.png --from el --to en` (OCR → rewrite → translate) |
| `presets` | `… presets --show` |
| `self-check` | `… self-check` |

Useful flags: `--from` / `--to`, `--engine` (OCR), `--json`, `--bilingual`, `--no-glossary`, `--watch` (folder poll).

**Files:** PDF uses our OCR-aware path → `stem.{to}.txt` (glossary OK). Text/Markdown/JSON/… same. DOCX/ODT/ODP/PPTX/EPUB/HTML/SRT use [argos-translate-files](https://github.com/LibreTranslate/argos-translate-files) → `stem.{to}.ext` (structure kept; **no** glossary / online fallback; needs a concrete `--from`, not `auto`).

Compose a chain:

```bash
py -3.12 -m translator ocr scan.png -o text.txt
py -3.12 -m rewrite --preset fix_ocr -i text.txt -o fixed.txt
py -3.12 -m translator translate -i fixed.txt --from el --to en -o out.txt
```

## Global hotkeys (defaults)

**Options → Hotkeys** — press a combo to set; **×** / Backspace / **Clear all** to disable. Save Options to apply. Selection hotkeys need text highlighted in another app first. Combos that conflict with Cursor/VS Code will fail to register — pick another in Options.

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
2. **Options → Rewrite** — paste key, pick model, **Manage prompts…**  
3. Use **Rewrite** on Original or Translation, or enable rewrite before/after Translate  

Or **Ollama** locally: engine `ollama` in Options (default model tag `llama3.2:1b`).

Standalone package (only needs `httpx`):

```bash
py -3.12 -m rewrite --list-presets
py -3.12 -m rewrite --preset fix_ocr -i messy.txt -o fixed.txt
```

## Online fallback (optional)

**Options → General** — enable when a local Argos pair is missing. Default LibreTranslate-style URL `http://127.0.0.1:5000`.

## Project layout

```
Translate.vbs         # GUI (no console)
Translate.cmd         # Guided menu + CLI
translate_app.py      # GUI / --self-check entry
translator/           # Argos, OCR, UI, CLI
rewrite/              # Standalone Gemini/Ollama rewrite
data/                 # config.json, history.json (local)
requirements.txt
DEV.md                # Developer notes, engines, pitfalls
```

## Requirements

- Windows (snip OCR, tray, global hotkeys are Win32-oriented)
- Python **3.12.x** and packages in `requirements.txt`

## License / author

**Alex of Rhodes** — [alexofrhodes@gmail.com](mailto:alexofrhodes@gmail.com) · [GitHub](https://github.com/alexofrhodes)
