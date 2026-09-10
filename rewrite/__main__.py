"""CLI: py -3.12 -m rewrite --preset fix_ocr < messy.txt"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rewrite import rewrite_text, self_check
from rewrite.gemini import list_gemini_models
from rewrite.ollama import list_ollama_models
from rewrite.presets import effective_presets, preset_instruction


def _load_config(path: Path | None) -> dict:
    if not path or not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="rewrite", description="Rewrite text via Gemini or Ollama")
    p.add_argument("text", nargs="?", help="Text to rewrite (else stdin or -i)")
    p.add_argument("--preset", default="fix_ocr")
    p.add_argument("--engine", default="gemini", choices=("gemini", "ollama"))
    p.add_argument("--key", help="Gemini API key (else GEMINI_API_KEY or config)")
    p.add_argument("--model", help="Model id")
    p.add_argument("--config", type=Path, help="translator data/config.json for presets and keys")
    p.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    p.add_argument("-i", "--input", type=Path, help="Input file")
    p.add_argument("-o", "--output", type=Path, help="Output file")
    p.add_argument("--instruction", help="Custom system prompt (overrides preset)")
    p.add_argument("--list-presets", action="store_true")
    p.add_argument("--list-models", action="store_true")
    p.add_argument("--self-check", action="store_true")
    args = p.parse_args(argv)

    cfg = _load_config(args.config)
    presets = effective_presets(cfg.get("rewrite_presets"))

    if args.list_presets:
        for name in sorted(presets):
            print(name)
        return 0
    if args.list_models:
        models = list_ollama_models() if args.engine == "ollama" else list_gemini_models()
        for name in models:
            print(name)
        return 0
    if args.self_check:
        return 0 if self_check() else 1

    if args.input:
        source = args.input.read_text(encoding="utf-8", errors="replace")
    elif args.text is not None:
        source = args.text
    elif not sys.stdin.isatty():
        source = sys.stdin.read()
    else:
        p.error("provide text, -i, or stdin")

    preset = args.preset if args.preset in presets else "fix_ocr"
    instruction = args.instruction or preset_instruction(cfg.get("rewrite_presets"), preset)
    api_key = args.key or cfg.get("gemini_api_key") or None
    engine = args.engine or cfg.get("rewrite_engine") or "gemini"
    model = args.model or cfg.get("gemini_model")

    result = rewrite_text(
        source,
        preset,
        engine=engine,
        api_key=api_key,
        model=model,
        instruction=instruction,
        ollama_url=args.ollama_url,
        ollama_model=model or "llama3.2:1b",
    )
    if result.error:
        print(result.error, file=sys.stderr)
        return 1
    if args.output:
        args.output.write_text(result.text, encoding="utf-8")
    else:
        print(result.text, end="" if result.text.endswith("\n") else "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
