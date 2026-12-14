"""CLI output: auto-name, emit, folder walk. No argparse."""
from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from translator.documents import ATF_SUFFIXES, DOC_SUFFIXES, TEXT_LIKE, default_file_out

TEXT_SUFFIXES = TEXT_LIKE
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}


def default_out_path(src: Path, *, to_lang: str | None = None) -> Path:
    src = Path(src)
    if to_lang and src.suffix.lower() in DOC_SUFFIXES:
        return default_file_out(src, to_lang)
    if to_lang:
        return src.with_name(f"{src.stem}.{to_lang}.txt")
    return src.with_suffix(".txt")


def is_our_output(path: Path, to_lang: str | None = None) -> bool:
    if not to_lang:
        return False
    p = Path(path)
    if not p.stem.endswith(f".{to_lang}"):
        return False
    return p.suffix.lower() in ({".txt"} | ATF_SUFFIXES)


def bilingual(original: str, text: str, to_lang: str) -> str:
    return (
        f"=== original ===\n{original.rstrip()}\n\n"
        f"=== {to_lang} ===\n{text.rstrip()}\n"
    )


def emit(
    text: str,
    *,
    output: Path | None = None,
    auto_from: Path | None = None,
    to_lang: str | None = None,
    from_lang: str = "",
    engine: str = "",
    original: str | None = None,
    bilingual_mode: bool = False,
    as_json: bool = False,
) -> Path | None:
    write_only = output is not None
    dest = output
    if dest is None and auto_from is not None:
        dest = default_out_path(auto_from, to_lang=to_lang)

    if as_json:
        payload: dict = {
            "text": text,
            "from": from_lang,
            "to": to_lang or "",
            "engine": engine,
            "source": str(auto_from) if auto_from else "",
        }
        if original is not None or bilingual_mode:
            payload["original"] = original if original is not None else ""
        body = json.dumps(payload, ensure_ascii=False) + "\n"
    elif bilingual_mode and original is not None:
        body = bilingual(original, text, to_lang or "translation")
    else:
        body = text if text.endswith("\n") else text + "\n"

    if dest:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(body, encoding="utf-8")
    if not write_only:
        print(body, end="" if body.endswith("\n") else "\n")
    return dest


def resolve_dest(src: Path, output: Path | None, to_lang: str | None, *, folder: bool) -> Path | None:
    if output is None:
        return None
    if folder:
        Path(output).mkdir(parents=True, exist_ok=True)
        return Path(output) / default_out_path(src, to_lang=to_lang).name
    return Path(output)


def iter_inputs(folder: Path, kind: str, to_lang: str | None) -> Iterator[Path]:
    for p in sorted(Path(folder).iterdir()):
        if not p.is_file() or is_our_output(p, to_lang):
            continue
        suf = p.suffix.lower()
        if kind == "ocr":
            if suf in IMAGE_SUFFIXES:
                yield p
        elif suf in TEXT_SUFFIXES | IMAGE_SUFFIXES | DOC_SUFFIXES:
            yield p


def watch_folder(folder: Path, kind: str, to_lang: str | None, process: Callable[[Path], None]) -> int:
    # ponytail: mtime poll (1.5s); upgrade path is watchdog / ReadDirectoryChanges
    seen: dict[Path, float] = {}
    print(f"watching {folder} (Ctrl+C to stop)", file=sys.stderr)
    try:
        while True:
            for path in iter_inputs(folder, kind, to_lang):
                try:
                    mt = path.stat().st_mtime
                except OSError:
                    continue
                if seen.get(path) == mt:
                    continue
                try:
                    process(path)
                    seen[path] = path.stat().st_mtime
                except Exception as exc:
                    print(f"{path}: {exc}", file=sys.stderr)
                    seen[path] = mt
            time.sleep(1.5)
    except KeyboardInterrupt:
        return 0


def self_check() -> bool:
    assert default_out_path(Path("in.txt"), to_lang="en").name == "in.en.txt"
    assert default_out_path(Path("note.md"), to_lang="el").name == "note.el.txt"
    assert default_out_path(Path("scan.png")).name == "scan.txt"
    assert default_out_path(Path("report.pdf"), to_lang="en").name == "report.en.txt"
    assert default_out_path(Path("report.docx"), to_lang="en").name == "report.en.docx"
    assert default_out_path(Path("subs.srt"), to_lang="en").name == "subs.en.srt"
    assert is_our_output(Path("foo.en.txt"), "en")
    assert is_our_output(Path("foo.en.docx"), "en")
    assert is_our_output(Path("foo.en.srt"), "en")
    assert not is_our_output(Path("foo.txt"), "en")
    body = bilingual("hi", "γεια", "el")
    assert "=== original ===" in body and "γεια" in body
    print("cli_io self-check ok")
    return True
