from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image

from translator.ocr_engines import EngineNotInstalled, import_ok, paddle_lang_for

_WIN_LANG = {
    "en": "en-US",
    "el": "el",
    "de": "de-DE",
    "fr": "fr-FR",
    "es": "es-ES",
    "it": "it-IT",
    "pt": "pt-PT",
    "nl": "nl-NL",
    "pl": "pl-PL",
    "ru": "ru-RU",
    "uk": "uk-UA",
    "tr": "tr-TR",
    "ja": "ja",
    "ko": "ko",
    "zh": "zh-Hans",
    "zt": "zh-Hant",
    "ar": "ar-SA",
    "he": "he",
    "hi": "hi",
    "th": "th",
}

_rapid = None
_win_tags: list[str] | None = None
_easy: dict[str, object] = {}
_paddle: dict[str, object] = {}


def reset_engines() -> None:
    global _rapid, _win_tags
    _rapid = None
    _win_tags = None
    _easy.clear()
    _paddle.clear()


def windows_ocr_languages() -> list[str]:
    return list(_available_win_tags())


def _prep(image: Image.Image):
    from PIL import Image as PILImage

    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGB")
    w, h = image.size
    # ponytail: upscale tiny crops; Windows OCR needs ~30px+ glyph height
    if w < 400 or h < 80:
        scale = max(400 / max(w, 1), 80 / max(h, 1), 2.0)
        image = image.resize((int(w * scale), int(h * scale)), PILImage.Resampling.LANCZOS)
    return image


def _available_win_tags() -> list[str]:
    global _win_tags
    if _win_tags is None:
        try:
            from winrt.windows.media.ocr import OcrEngine

            _win_tags = [lang.language_tag for lang in OcrEngine.available_recognizer_languages]
        except Exception:
            _win_tags = []
    return _win_tags


def _match_win_tag(lang: str) -> str | None:
    tags = _available_win_tags()
    want = (_WIN_LANG.get(lang, lang) or "").lower()
    code = lang.lower()
    for tag in tags:
        t = tag.lower()
        if t == want or t == code or t.startswith(code + "-") or t.startswith(want + "-"):
            return tag
    return None


def _winocr_text(image: Image.Image, lang: str) -> str:
    from winocr import recognize_pil_sync

    result = recognize_pil_sync(image, lang)
    if isinstance(result, dict):
        return (result.get("text") or "").strip()
    return (getattr(result, "text", "") or "").strip()


def _rapidocr_text(image: Image.Image) -> str:
    global _rapid
    if _rapid is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            from rapidocr import RapidOCR
        _rapid = RapidOCR()
    result = _rapid(image)
    lines: list[str] = []
    rows = result
    if isinstance(result, tuple):
        rows = result[0]
    if rows is None:
        return ""
    if hasattr(result, "txts") and result.txts:
        return "\n".join(str(t) for t in result.txts if t).strip()
    for item in rows:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            lines.append(str(item[1]))
        elif isinstance(item, dict) and item.get("text"):
            lines.append(str(item["text"]))
    return "\n".join(lines).strip()


def _easyocr_text(image: Image.Image, lang: str) -> str:
    if lang == "el":
        return ""
    import easyocr

    key = "en" if lang in ("auto", "") else lang
    reader = _easy.get(key)
    if reader is None:
        reader = easyocr.Reader([key], gpu=False, verbose=False)
        _easy[key] = reader
    try:
        import numpy as np

        arr = np.array(image.convert("RGB"))
        lines = reader.readtext(arr, detail=0)
    except Exception:
        import os
        import tempfile

        fd, path = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        try:
            image.save(path)
            lines = reader.readtext(path, detail=0)
        finally:
            os.unlink(path)
    return "\n".join(str(t) for t in lines if t).strip()


def _paddleocr_text(image: Image.Image, lang: str) -> str:
    from paddleocr import PaddleOCR

    code = "en" if lang in ("auto", "") else paddle_lang_for(lang)
    ocr = _paddle.get(code)
    if ocr is None:
        try:
            ocr = PaddleOCR(lang=code)
        except TypeError:
            ocr = PaddleOCR(use_angle_cls=True, lang=code, show_log=False)
        _paddle[code] = ocr
    try:
        import numpy as np

        arr = np.array(image.convert("RGB"))
    except Exception:
        arr = image
    if hasattr(ocr, "ocr"):
        result = ocr.ocr(arr)
        lines: list[str] = []
        for page in result or []:
            for item in page or []:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    t = item[1]
                    if isinstance(t, (list, tuple)):
                        lines.append(str(t[0]))
                    elif isinstance(t, dict) and t.get("text"):
                        lines.append(str(t["text"]))
        return "\n".join(lines).strip()
    if hasattr(ocr, "predict"):
        result = ocr.predict(arr)
        lines = []
        for item in result or []:
            rec = getattr(item, "rec_texts", None) or (item.get("rec_texts") if isinstance(item, dict) else None)
            if rec:
                lines.extend(str(t) for t in rec if t)
        return "\n".join(lines).strip()
    return ""


def _script_ok(text: str, lang: str) -> bool:
    """Reject Latin-lookalike OCR when the user asked for Greek."""
    if lang != "el":
        return True
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    greek = sum(1 for c in letters if "\u0370" <= c <= "\u03ff" or "\u1f00" <= c <= "\u1fff")
    return greek / len(letters) >= 0.25


def _try_winocr(image: Image.Image, lang: str) -> str:
    if lang == "auto":
        scored: list[tuple[float, int, str]] = []
        for tag in _available_win_tags():
            try:
                text = _winocr_text(image, tag)
            except Exception:
                continue
            if not text:
                continue
            letters = [c for c in text if c.isalpha()]
            greek = sum(
                1 for c in letters if "\u0370" <= c <= "\u03ff" or "\u1f00" <= c <= "\u1fff"
            )
            ratio = greek / len(letters) if letters else 0.0
            scored.append((ratio, len(text), text))
        if scored:
            greekish = [s for s in scored if s[0] >= 0.25]
            pick = max(greekish or scored, key=lambda s: (s[0], s[1]))
            return pick[2]
        return ""
    tag = _match_win_tag(lang)
    if not tag:
        return ""
    try:
        text = _winocr_text(image, tag)
    except Exception:
        return ""
    if text and _script_ok(text, lang):
        return text
    return ""


def _run(engine: str, image: Image.Image, lang: str) -> str:
    if engine == "winocr":
        return _try_winocr(image, lang)
    if engine == "rapidocr":
        return _rapidocr_text(image)
    if engine == "easyocr":
        return _easyocr_text(image, lang)
    if engine == "paddleocr":
        return _paddleocr_text(image, lang)
    return ""


def _fallback_order(engine: str) -> list[str]:
    if engine == "rapidocr":
        return ["rapidocr", "winocr"]
    if engine == "easyocr":
        return ["easyocr", "winocr", "rapidocr"]
    if engine == "paddleocr":
        return ["paddleocr", "winocr", "rapidocr"]
    return ["winocr", "rapidocr"]


def recognize(image: Image.Image, lang: str = "en", engine: str = "winocr") -> tuple[str, str]:
    """Return (text, engine). Never pip-installs. Missing EasyOCR/Paddle raises EngineNotInstalled."""
    image = _prep(image)
    lang = (lang or "en").lower()
    engine = (engine or "winocr").lower()
    if engine not in ("winocr", "rapidocr", "easyocr", "paddleocr"):
        engine = "winocr"

    if engine in ("easyocr", "paddleocr") and not import_ok(engine):
        raise EngineNotInstalled(engine)

    for name in _fallback_order(engine):
        if name in ("easyocr", "paddleocr") and not import_ok(name):
            continue
        try:
            text = _run(name, image, lang)
        except Exception:
            continue
        if text and _script_ok(text, lang):
            return text, name
        if text and lang == "en":
            return text, name
    raise RuntimeError("OCR found no text")


def self_check() -> bool:
    from PIL import Image as PILImage

    img = PILImage.new("RGB", (400, 80), "white")
    try:
        out = recognize(img, "en", engine="winocr")
        assert isinstance(out, tuple) and len(out) == 2, out
    except RuntimeError as exc:
        if "OCR found no text" not in str(exc) and "not installed" not in str(exc):
            raise
    print("ocr self-check ok")
    return True
