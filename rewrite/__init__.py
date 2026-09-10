"""Standalone text rewrite — Gemini (default) or Ollama. Copy this package to other projects."""
from __future__ import annotations

from rewrite.gemini import (
    PRESETS,
    RewriteResult,
    list_presets,
    normalize_model,
    parse_gemini_response,
    rewrite_gemini,
)
from rewrite.ollama import rewrite_ollama


def rewrite_text(
    text: str,
    preset: str = "fix_ocr",
    *,
    engine: str = "gemini",
    api_key: str | None = None,
    model: str | None = None,
    instruction: str | None = None,
    timeout: float = 30.0,
    ollama_url: str = "http://127.0.0.1:11434",
    ollama_model: str = "llama3.2:1b",
) -> RewriteResult:
    eng = (engine or "gemini").lower()
    if eng == "ollama":
        return rewrite_ollama(
            text,
            preset,
            url=ollama_url,
            model=model or ollama_model,
            instruction=instruction,
            timeout=max(timeout, 60.0),
        )
    return rewrite_gemini(
        text,
        preset,
        api_key=api_key,
        model=normalize_model(model),
        instruction=instruction,
        timeout=timeout,
    )


def self_check() -> bool:
    from rewrite.gemini import self_check as gemini_check
    from rewrite.ollama import self_check as ollama_check
    from rewrite.presets import self_check as presets_check

    return gemini_check() and ollama_check() and presets_check()


__all__ = [
    "PRESETS",
    "RewriteResult",
    "list_presets",
    "parse_gemini_response",
    "rewrite_gemini",
    "rewrite_ollama",
    "rewrite_text",
    "self_check",
]
