from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "translator"

from . import boot  # noqa: F401
from .packages import installed_language_map, local_route
from .richtext import _PH, _PH_FIND, protect_terms, restore


@dataclass
class TranslateResult:
    text: str
    from_code: str
    to_code: str
    engine: str  # local | pivot | online | identity | error
    error: str = ""


_SCRIPT_RANGES: tuple[tuple[str, tuple[tuple[int, int], ...]], ...] = (
    ("el", ((0x0370, 0x03FF), (0x1F00, 0x1FFF))),
    ("he", ((0x0590, 0x05FF),)),
    ("ar", ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF))),
    ("ru", ((0x0400, 0x04FF),)),
    ("th", ((0x0E00, 0x0E7F),)),
    ("ko", ((0xAC00, 0xD7AF), (0x1100, 0x11FF))),
    ("ja", ((0x3040, 0x30FF),)),
    ("zh", ((0x4E00, 0x9FFF), (0x3400, 0x4DBF),)),
    ("hi", ((0x0900, 0x097F),)),
)


def detect_lang(text: str) -> str:
    """Cheap script detector. Ceiling: mixed-script strings pick the first hit."""
    counts: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        for code, ranges in _SCRIPT_RANGES:
            if any(start <= cp <= end for start, end in ranges):
                counts[code] = counts.get(code, 0) + 1
                break
    if counts:
        return max(counts, key=counts.get)
    return "en"


def _online_translate(text: str, from_code: str, to_code: str, url: str, api_key: str, html: bool = False) -> str:
    import httpx

    endpoint = url.rstrip("/") + "/translate"
    payload = {"q": text, "source": from_code, "target": to_code, "format": "html" if html else "text"}
    if api_key:
        payload["api_key"] = api_key
    with httpx.Client(timeout=20.0) as client:
        resp = client.post(endpoint, json=payload)
        resp.raise_for_status()
        data = resp.json()
    out = data.get("translatedText") or data.get("translation") or ""
    if not out:
        raise RuntimeError("online fallback returned empty text")
    return out


def _argos_translate(text: str, from_code: str, to_code: str) -> str:
    from argostranslate.translate import translate as argos_translate

    return argos_translate(text, from_code, to_code)


def _protect_glossary(text: str, glossary: list[str] | None) -> tuple[str, list[str]]:
    terms = [str(t).strip() for t in (glossary or []) if str(t).strip()]
    if not terms:
        return text, []
    nums = [int(m.group(1)) for m in _PH_FIND.finditer(text)]
    seed = [_PH.format(i) for i in range(max(nums) + 1)] if nums else []
    return protect_terms(text, terms, seed)


def translate_text(
    text: str,
    from_code: str,
    to_code: str,
    *,
    online_fallback: bool = False,
    fallback_url: str = "",
    fallback_api_key: str = "",
    html: bool = False,
    glossary: list[str] | None = None,
) -> TranslateResult:
    source = (text or "").strip()
    if not source:
        return TranslateResult("", from_code, to_code, "error", "empty text")

    if from_code in ("", "auto"):
        from_code = detect_lang(source)

    if from_code == to_code:
        return TranslateResult(source, from_code, to_code, "identity")

    source, gloss_tags = _protect_glossary(source, glossary)

    def _restore(result: TranslateResult) -> TranslateResult:
        if result.engine != "error" and gloss_tags:
            back = restore(result.text, gloss_tags)
            if back is not None:
                result.text = back
        return result

    route = local_route(from_code, to_code)
    if route:
        try:
            out = _argos_translate(source, from_code, to_code)
            return _restore(TranslateResult(out, from_code, to_code, route))
        except Exception as exc:
            if not online_fallback:
                return TranslateResult("", from_code, to_code, "error", str(exc))

    if online_fallback and fallback_url:
        try:
            src = from_code if from_code != "auto" else "auto"
            out = _online_translate(source, src, to_code, fallback_url, fallback_api_key, html=html)
            return _restore(TranslateResult(out, from_code, to_code, "online"))
        except Exception as exc:
            return TranslateResult("", from_code, to_code, "error", f"online fallback failed: {exc}")

    names = installed_language_map()
    have = ", ".join(f"{c} ({n})" for c, n in sorted(names.items())) or "none"
    return TranslateResult(
        "",
        from_code,
        to_code,
        "error",
        f"no local pair {from_code}→{to_code} (installed: {have})",
    )


def self_check() -> bool:
    """Fail if el↔en Argos path is broken. Requires installed packages."""
    hello = translate_text("hello", "en", "el", online_fallback=False)
    assert hello.engine in ("local", "pivot"), hello
    assert hello.text.strip(), hello
    assert any(ord(c) > 127 for c in hello.text), hello
    back = translate_text(hello.text, "el", "en", online_fallback=False)
    assert back.engine in ("local", "pivot"), back
    assert back.text.strip(), back
    glossed = translate_text("See NATO tomorrow", "en", "el", online_fallback=False, glossary=["NATO"])
    assert glossed.engine in ("local", "pivot"), glossed
    assert "NATO" in glossed.text, glossed
    print("self-check ok:", repr(hello.text), "->", repr(back.text))
    return True


if __name__ == "__main__":
    raise SystemExit(0 if self_check() else 1)
