"""CLI: py -3.12 -m translator <command> …"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from translator.cli_io import (
    DOC_SUFFIXES,
    IMAGE_SUFFIXES,
    emit,
    iter_inputs,
    resolve_dest,
    watch_folder,
)


def _print_help() -> None:
    print(
        """PYTHON-Translate commands:

  py -3.12 translate_app.py              GUI
  py -3.12 translate_app.py --self-check all package self-checks

  py -3.12 -m translator gui             same as translate_app.py
  py -3.12 -m translator translate TEXT --from en --to el
  py -3.12 -m translator translate -i in.txt --from el --to en
  py -3.12 -m translator translate -i report.pdf --from el --to en
  py -3.12 -m translator translate -i note.md --from el --to en
  py -3.12 -m translator translate -i deck.pptx --from el --to en
  py -3.12 -m translator translate -i scans/ --from el --to en [--watch]
  py -3.12 -m translator translate --snip --from el --to en
  py -3.12 -m translator ocr IMAGE.png [--engine winocr] [-o text.txt]
  py -3.12 -m translator ocr scans/ [--watch]
  py -3.12 -m translator ocr --snip -o snip.txt
  py -3.12 -m translator rewrite [-i FILE] [--preset fix_ocr] [--engine gemini]
  py -3.12 -m translator pipeline IMAGE.png --from el --to en [--preset fix_ocr]
  py -3.12 -m translator pipeline --snip --from el --to en
  py -3.12 -m translator presets [--show]
  py -3.12 -m translator self-check

  -i file without -o writes an auto-named file (in.en.txt / scan.txt) and still prints.
  -o path writes only (no stdout). --json / --bilingual change the payload.
  Glossary terms from data/config.json are applied unless --no-glossary.

  Windows: double-click Translate.vbs (GUI, no console)
            or Translate.cmd (guided menu / CLI passthrough)

Compose (standalone tools):
  py -3.12 -m translator ocr scan.png -o text.txt
  py -3.12 -m rewrite --preset fix_ocr -i text.txt -o fixed.txt
  py -3.12 -m translator translate -i fixed.txt --from el --to en
  py -3.12 -m translator pipeline scan.png --from el --to en

  py -3.12 -m rewrite …                  rewrite package only (see -m rewrite --help)
  py -3.12 -m translator.translate --self-check   Argos translate check
"""
    )


def _gloss(cfg: dict, args: argparse.Namespace) -> list[str]:
    if getattr(args, "no_glossary", False):
        return []
    return [str(t) for t in (cfg.get("glossary") or []) if str(t).strip()]


def _emit_flags(args: argparse.Namespace) -> dict:
    return {
        "bilingual_mode": bool(getattr(args, "bilingual", False)),
        "as_json": bool(getattr(args, "json", False)),
        "from_lang": getattr(args, "from_lang", "") or "",
        "to_lang": getattr(args, "to_lang", None),
    }


def _translate_text(text: str, args: argparse.Namespace, cfg: dict, gloss: list[str], *, auto_from: Path | None, dest: Path | None):
    from translator.translate import translate_text

    result = translate_text(
        text,
        args.from_lang,
        args.to_lang,
        online_fallback=bool(cfg.get("online_fallback")),
        fallback_url=cfg.get("fallback_url", ""),
        fallback_api_key=cfg.get("fallback_api_key", ""),
        glossary=gloss,
    )
    if result.engine == "error":
        raise RuntimeError(result.error or "translate failed")
    emit(
        result.text,
        output=dest,
        auto_from=auto_from,
        engine=result.engine,
        original=text,
        **_emit_flags(args),
    )
    return result


def _ocr_image(image, lang: str, engine: str) -> tuple[str, str]:
    from translator.ocr import recognize

    text, used = recognize(image, lang, engine=engine)
    return text or "", used


def _snip_image():
    from translator.ui.overlay import snip

    img = snip()
    if img is None:
        raise RuntimeError("snip cancelled")
    return img


def _translate_path_cli(src: Path, args: argparse.Namespace, cfg: dict, dest: Path | None) -> Path:
    from translator.documents import translate_path

    out = translate_path(src, args.from_lang, args.to_lang, cfg, dest=dest)
    if dest is None and out.suffix.lower() == ".txt":
        body = out.read_text(encoding="utf-8")
        print(body, end="" if body.endswith("\n") else "\n")
    elif dest is None:
        print(str(out), file=sys.stderr)
    return out


def _translate_one(src: Path, args: argparse.Namespace, cfg: dict, gloss: list[str], *, folder: bool) -> None:
    from PIL import Image

    dest = resolve_dest(src, args.output, args.to_lang, folder=folder)
    suf = src.suffix.lower()
    if suf in DOC_SUFFIXES:
        _translate_path_cli(src, args, {**cfg, "glossary": gloss}, dest)
        return
    if suf in IMAGE_SUFFIXES:
        engine = cfg.get("ocr_engine", "winocr")
        text, used = _ocr_image(Image.open(src), args.from_lang, engine)
        if getattr(args, "verbose", False):
            print(f"engine: {used}", file=sys.stderr)
        if not text.strip():
            raise RuntimeError("no text from OCR")
        _translate_text(text, args, cfg, gloss, auto_from=src, dest=dest)
        return
    text = src.read_text(encoding="utf-8-sig", errors="replace")
    _translate_text(text, args, cfg, gloss, auto_from=src, dest=dest)


def _ocr_one(src: Path, args: argparse.Namespace, cfg: dict, *, folder: bool) -> None:
    from PIL import Image

    dest = resolve_dest(src, args.output, None, folder=folder)
    engine = args.engine or cfg.get("ocr_engine", "winocr")
    text, used = _ocr_image(Image.open(src), args.lang, engine)
    if args.verbose:
        print(f"engine: {used}", file=sys.stderr)
    emit(
        text,
        output=dest,
        auto_from=src,
        engine=used,
        as_json=bool(getattr(args, "json", False)),
        from_lang=args.lang,
    )


def _run_folder(folder: Path, kind: str, args: argparse.Namespace, process) -> int:
    to_lang = getattr(args, "to_lang", None) if kind != "ocr" else None
    failed = 0

    def one(path: Path) -> None:
        nonlocal failed
        try:
            process(path)
        except Exception as exc:
            print(f"{path}: {exc}", file=sys.stderr)
            failed += 1

    if getattr(args, "watch", False):
        return watch_folder(folder, kind, to_lang, one)
    for path in iter_inputs(folder, kind, to_lang):
        one(path)
    return 1 if failed else 0


def _cmd_translate(args: argparse.Namespace) -> int:
    from translator.config import load_config

    cfg = load_config()
    gloss = _gloss(cfg, args)

    if getattr(args, "snip", False):
        try:
            img = _snip_image()
            engine = cfg.get("ocr_engine", "winocr")
            text, used = _ocr_image(img, args.from_lang, engine)
            if not text.strip():
                print("no text from OCR", file=sys.stderr)
                return 1
            _translate_text(text, args, cfg, gloss, auto_from=None, dest=args.output)
        except (RuntimeError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0

    src = args.input
    if src and src.is_dir():
        return _run_folder(src, "translate", args, lambda p: _translate_one(p, args, cfg, gloss, folder=True))
    if src and src.is_file():
        try:
            _translate_one(src, args, cfg, gloss, folder=False)
        except (OSError, ValueError, RuntimeError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0

    text = args.text
    if text is None and not sys.stdin.isatty():
        text = sys.stdin.read()
    if not (text or "").strip():
        print("no text to translate", file=sys.stderr)
        return 1
    try:
        _translate_text(text, args, cfg, gloss, auto_from=None, dest=args.output)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


def _cmd_ocr(args: argparse.Namespace) -> int:
    from translator.config import load_config

    cfg = load_config()
    if getattr(args, "snip", False):
        try:
            img = _snip_image()
            engine = args.engine or cfg.get("ocr_engine", "winocr")
            text, used = _ocr_image(img, args.lang, engine)
            if args.verbose:
                print(f"engine: {used}", file=sys.stderr)
            emit(text, output=args.output, engine=used, as_json=bool(getattr(args, "json", False)), from_lang=args.lang)
        except (RuntimeError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0

    src = args.image
    if src is None:
        print("provide an image, a folder, or --snip", file=sys.stderr)
        return 1
    if src.is_dir():
        return _run_folder(src, "ocr", args, lambda p: _ocr_one(p, args, cfg, folder=True))
    try:
        _ocr_one(src, args, cfg, folder=False)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


def _cmd_rewrite(args: argparse.Namespace) -> int:
    from rewrite.__main__ import main as rewrite_main
    from translator.config import CONFIG_PATH

    argv = []
    config = args.config or (CONFIG_PATH if CONFIG_PATH.exists() else None)
    if args.preset:
        argv += ["--preset", args.preset]
    if args.engine:
        argv += ["--engine", args.engine]
    if args.model:
        argv += ["--model", args.model]
    if args.key:
        argv += ["--key", args.key]
    if args.input:
        argv += ["-i", str(args.input)]
    if args.output:
        argv += ["-o", str(args.output)]
    if args.instruction:
        argv += ["--instruction", args.instruction]
    if config:
        argv += ["--config", str(config)]
    if args.text:
        argv.append(args.text)
    return rewrite_main(argv)


def _cmd_pipeline(args: argparse.Namespace) -> int:
    from translator.config import load_config
    from translator.pipeline import run_pipeline

    cfg = load_config()
    gloss = _gloss(cfg, args)
    to_lang = None if args.skip_translate else args.to_lang
    text = args.text
    if args.input:
        text = args.input.read_text(encoding="utf-8-sig", errors="replace")
    pil = None
    image = args.image
    if getattr(args, "snip", False):
        try:
            pil = _snip_image()
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        image = None
    elif image and image.is_dir():
        def proc(path: Path) -> None:
            dest = resolve_dest(path, args.output, to_lang, folder=True)
            out, original, engine = run_pipeline(
                image=path,
                from_lang=args.from_lang,
                to_lang=args.to_lang,
                preset=args.preset,
                skip_rewrite=args.skip_rewrite,
                skip_translate=args.skip_translate,
                glossary=gloss,
            )
            emit(
                out,
                output=dest,
                auto_from=path,
                engine=engine,
                original=original,
                **_emit_flags(args) | {"to_lang": to_lang},
            )

        return _run_folder(image, "ocr", args, proc)

    try:
        out, original, engine = run_pipeline(
            image=image,
            pil_image=pil,
            text=text,
            from_lang=args.from_lang,
            to_lang=args.to_lang,
            preset=args.preset,
            skip_rewrite=args.skip_rewrite,
            skip_translate=args.skip_translate,
            glossary=gloss,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    auto = image if image and image.is_file() else (args.input if args.input else None)
    dest = args.output
    emit(
        out,
        output=dest,
        auto_from=auto,
        engine=engine,
        original=original,
        **_emit_flags(args) | {"to_lang": to_lang},
    )
    return 0


def _cmd_presets(args: argparse.Namespace) -> int:
    from translator.config import load_config
    from rewrite.presets import effective_presets

    presets = effective_presets(load_config().get("rewrite_presets"))
    if args.show:
        for name, text in sorted(presets.items()):
            print(f"[{name}]\n{text}\n")
    else:
        for name in sorted(presets):
            print(name)
    return 0


def _cmd_self_check() -> int:
    from translator.cli_io import self_check as cli_io_check
    from translator.config import self_check as config_check
    from translator.documents import self_check as docs_check
    from translator.hotkeys import self_check as hotkey_check
    from translator.ocr import self_check as ocr_check
    from translator.ocr_engines import self_check as ocr_engines_check
    from translator.richtext import self_check as rich_check
    from rewrite import self_check as rewrite_check
    from translator.speak import self_check as speak_check
    from translator.translate import self_check as translate_check
    from translator.ui.main import self_check as ui_check

    ok = (
        rewrite_check()
        and translate_check()
        and ocr_engines_check()
        and ocr_check()
        and rich_check()
        and hotkey_check()
        and docs_check()
        and speak_check()
        and ui_check()
        and cli_io_check()
        and config_check()
    )
    return 0 if ok else 1


def _cmd_gui() -> int:
    from translate_app import main

    main()
    return 0


def _add_out_flags(p: argparse.ArgumentParser, *, bilingual: bool = True, glossary: bool = False) -> None:
    p.add_argument("-o", "--output", type=Path)
    p.add_argument("--json", action="store_true", help="Machine-readable JSON (folder jobs: JSONL)")
    if bilingual:
        p.add_argument("--bilingual", action="store_true", help="Stacked original + translation")
    if glossary:
        p.add_argument("--no-glossary", action="store_true", help="Do not apply config glossary")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="translator", description="PYTHON-Translate CLI")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("gui", help="Launch desktop GUI").set_defaults(func=lambda _a: _cmd_gui())
    sub.add_parser("help", help="List all commands").set_defaults(func=lambda _a: (_print_help(), 0)[1])

    p_tr = sub.add_parser("translate", help="Translate text, file, folder, or snip")
    p_tr.add_argument("text", nargs="?", help="Text (else stdin or -i)")
    p_tr.add_argument("-i", "--input", type=Path, help="File or folder")
    p_tr.add_argument("--from", dest="from_lang", default="auto")
    p_tr.add_argument("--to", dest="to_lang", default="en")
    p_tr.add_argument("--snip", action="store_true", help="Screen region OCR, then translate")
    p_tr.add_argument("--watch", action="store_true", help="Poll -i folder for new/changed files")
    p_tr.add_argument("-v", "--verbose", action="store_true")
    _add_out_flags(p_tr, glossary=True)
    p_tr.set_defaults(func=_cmd_translate)

    p_ocr = sub.add_parser("ocr", help="OCR an image, folder, or snip")
    p_ocr.add_argument("image", nargs="?", type=Path)
    p_ocr.add_argument("--engine", default="")
    p_ocr.add_argument("--lang", default="auto")
    p_ocr.add_argument("--snip", action="store_true")
    p_ocr.add_argument("--watch", action="store_true", help="Poll image folder")
    p_ocr.add_argument("-v", "--verbose", action="store_true")
    _add_out_flags(p_ocr, bilingual=False)
    p_ocr.set_defaults(func=_cmd_ocr)

    p_rw = sub.add_parser("rewrite", help="Rewrite text (Gemini / Ollama)")
    p_rw.add_argument("text", nargs="?")
    p_rw.add_argument("-i", "--input", type=Path)
    p_rw.add_argument("-o", "--output", type=Path)
    p_rw.add_argument("--preset", default="fix_ocr")
    p_rw.add_argument("--engine", choices=("gemini", "ollama"))
    p_rw.add_argument("--model")
    p_rw.add_argument("--key")
    p_rw.add_argument("--instruction")
    p_rw.add_argument("--config", type=Path, help="App config.json for presets and keys")
    p_rw.set_defaults(func=_cmd_rewrite)

    p_pl = sub.add_parser("pipeline", help="OCR → rewrite → translate in one step")
    p_pl.add_argument("image", nargs="?", type=Path, help="Image or folder (else --text, -i, or --snip)")
    p_pl.add_argument("--text", help="Text input (skip OCR)")
    p_pl.add_argument("-i", "--input", type=Path, help="Text file input")
    p_pl.add_argument("--from", dest="from_lang", default="auto")
    p_pl.add_argument("--to", dest="to_lang", default="en")
    p_pl.add_argument("--preset", default="fix_ocr")
    p_pl.add_argument("--skip-rewrite", action="store_true")
    p_pl.add_argument("--skip-translate", action="store_true")
    p_pl.add_argument("--snip", action="store_true")
    p_pl.add_argument("--watch", action="store_true")
    _add_out_flags(p_pl, glossary=True)
    p_pl.set_defaults(func=_cmd_pipeline)

    p_pr = sub.add_parser("presets", help="List rewrite presets from app config")
    p_pr.add_argument("--show", action="store_true", help="Show full instructions")
    p_pr.set_defaults(func=_cmd_presets)

    sub.add_parser("self-check", help="Run all package self-checks").set_defaults(
        func=lambda _a: _cmd_self_check()
    )

    args = parser.parse_args(argv)
    if not args.command:
        return int(_cmd_gui())
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
