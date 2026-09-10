"""Ollama rewrite via /api/chat. Optional local engine."""
from __future__ import annotations

from rewrite.gemini import PRESETS, RewriteResult, _strip_fences

_DEFAULT_URL = "http://127.0.0.1:11434"
_DEFAULT_MODEL = "llama3.2:1b"
OLLAMA_MODELS = (
    "llama3.2:1b",
    "llama3.2",
    "llama3.1",
    "mistral",
    "gemma2:2b",
)


def list_ollama_models() -> list[str]:
    return list(OLLAMA_MODELS)


def rewrite_ollama(
    text: str,
    preset: str = "fix_ocr",
    *,
    url: str = _DEFAULT_URL,
    model: str = _DEFAULT_MODEL,
    instruction: str | None = None,
    timeout: float = 120.0,
) -> RewriteResult:
    source = (text or "").strip()
    if not source:
        return RewriteResult("", "error", preset, "empty text")
    preset = preset if preset in PRESETS else "fix_ocr"
    system = (instruction or PRESETS.get(preset) or PRESETS["fix_ocr"]).strip()
    base = url.rstrip("/")
    try:
        import httpx

        resp = httpx.post(
            f"{base}/api/chat",
            json={
                "model": model.strip() or _DEFAULT_MODEL,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": source},
                ],
                "stream": False,
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        out = _strip_fences(str((data.get("message") or {}).get("content") or ""))
        if not out:
            raise RuntimeError("empty ollama response")
        return RewriteResult(out, "ollama", preset)
    except Exception as exc:
        return RewriteResult("", "error", preset, str(exc))


def self_check() -> bool:
    assert rewrite_ollama("").error == "empty text"
    print("rewrite ollama self-check ok")
    return True
