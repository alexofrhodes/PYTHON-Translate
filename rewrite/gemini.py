"""Gemini rewrite via generateContent. No UI deps — httpx only."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

PRESETS: dict[str, str] = {
    "fix_ocr": "Fix OCR errors and typos. Keep the same language. Output only the corrected text, no commentary.",
    "clearer": "Rewrite for clarity. Keep the same language and meaning. Output only the text, no commentary.",
    "shorter": "Make shorter. Keep the same language and meaning. Output only the text, no commentary.",
}

_DEFAULT_MODEL = "gemini-2.5-flash"
GEMINI_MODELS = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
)
_DEPRECATED_MODELS = frozenset(
    {
        "gemini-2.0-flash",
        "gemini-2.0-flash-001",
        "gemini-2.0-flash-lite",
        "gemini-2.0-flash-lite-001",
    }
)
_API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_FENCE = re.compile(r"^```(?:\w*)\n?(.*?)\n?```\s*$", re.DOTALL)


@dataclass
class RewriteResult:
    text: str
    engine: str
    preset: str
    error: str = ""


def list_presets() -> list[str]:
    return list(PRESETS.keys())


def list_gemini_models() -> list[str]:
    return list(GEMINI_MODELS)


def normalize_model(model: str | None) -> str:
    name = (model or _DEFAULT_MODEL).strip() or _DEFAULT_MODEL
    if name in _DEPRECATED_MODELS:
        return _DEFAULT_MODEL
    if name in GEMINI_MODELS:
        return name
    return name


def _strip_fences(text: str) -> str:
    m = _FENCE.match(text.strip())
    return m.group(1).strip() if m else text.strip()


def parse_gemini_response(data: dict) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("no candidates in response")
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    if not parts:
        raise RuntimeError("empty content parts")
    text = parts[0].get("text") or ""
    if not str(text).strip():
        raise RuntimeError("empty text in response")
    return _strip_fences(str(text))


def _api_key(explicit: str | None) -> str:
    key = (explicit or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("missing API key (set GEMINI_API_KEY or pass api_key=)")
    return key


def estimate_rewrite_cost(text: str) -> str:
    """Rough hint for UI; not billing-accurate."""
    n = len((text or "").strip())
    if n < 1:
        return ""
    # ponytail: static flash-lite ballpark; upgrade: model-specific pricing table
    usd = n * 0.00000025
    return f"~{n} chars · est. ${usd:.4f}" if usd >= 0.0001 else f"~{n} chars · est. <$0.0001"


def _models_to_try(model: str) -> list[str]:
    model = normalize_model(model)
    return [model] + [m for m in GEMINI_MODELS if m != model]


def _call_gemini(
    *,
    api_key: str,
    model: str,
    body: dict,
    timeout: float,
) -> str:
    import httpx

    url = _API.format(model=model)
    resp = httpx.post(url, params={"key": api_key}, json=body, timeout=timeout)
    resp.raise_for_status()
    return parse_gemini_response(resp.json())


def rewrite_gemini(
    text: str,
    preset: str = "fix_ocr",
    *,
    api_key: str | None = None,
    model: str = _DEFAULT_MODEL,
    instruction: str | None = None,
    timeout: float = 30.0,
) -> RewriteResult:
    source = (text or "").strip()
    if not source:
        return RewriteResult("", "error", preset, "empty text")
    preset = preset if preset in PRESETS else "fix_ocr"
    system = (instruction or PRESETS.get(preset) or PRESETS["fix_ocr"]).strip()
    model = normalize_model(model)
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"parts": [{"text": source}]}],
    }
    try:
        import httpx

        key = _api_key(api_key)
        last_err = ""
        for attempt_model in _models_to_try(model):
            try:
                out = _call_gemini(api_key=key, model=attempt_model, body=body, timeout=timeout)
                return RewriteResult(out, "gemini", preset)
            except httpx.HTTPStatusError as exc:
                detail = ""
                try:
                    detail = str((exc.response.json().get("error") or {}).get("message") or "")
                except Exception:
                    pass
                last_err = detail or str(exc)
                if exc.response.status_code in (404, 429, 503) and attempt_model != _models_to_try(model)[-1]:
                    continue
                if exc.response.status_code == 404 and "gemini-2.0" in (attempt_model + last_err):
                    last_err = f"{last_err} — update model in Options → Rewrite"
                return RewriteResult("", "error", preset, last_err)
        return RewriteResult("", "error", preset, last_err or "gemini request failed")
    except httpx.ConnectError:
        return RewriteResult("", "error", preset, "offline — rewrite needs network (Gemini)")
    except Exception as exc:
        err = str(exc)
        if "connect" in err.lower() or "network" in err.lower() or "getaddrinfo" in err.lower():
            return RewriteResult("", "error", preset, "offline — rewrite needs network (Gemini)")
        return RewriteResult("", "error", preset, err)


def self_check() -> bool:
    fixture = {
        "candidates": [{"content": {"parts": [{"text": "```\nHello world\n```"}]}}],
    }
    assert parse_gemini_response(fixture) == "Hello world"
    assert list_presets() == ["fix_ocr", "clearer", "shorter"]
    err = rewrite_gemini("", preset="fix_ocr")
    assert err.error == "empty text"
    assert normalize_model("gemini-2.0-flash") == _DEFAULT_MODEL
    print("rewrite gemini self-check ok")
    return True
