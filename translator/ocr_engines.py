from __future__ import annotations

import importlib
import importlib.util
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

ENGINES = ("winocr", "rapidocr", "easyocr", "paddleocr")

LABELS = {
    "winocr": "Windows OCR",
    "rapidocr": "RapidOCR",
    "easyocr": "EasyOCR",
    "paddleocr": "PaddleOCR",
}

# first matching import name wins
_IMPORTS = {
    "winocr": ("winocr",),
    "rapidocr": ("rapidocr_onnxruntime", "rapidocr"),
    "easyocr": ("easyocr",),
    "paddleocr": ("paddleocr",),
}

PIP_PACKAGES = {
    "winocr": ("winocr",),
    "rapidocr": ("rapidocr-onnxruntime",),
    "easyocr": ("easyocr",),
    "paddleocr": ("paddlepaddle", "paddleocr"),
}

# ponytail: floors when PyPI/HEAD has no Content-Length; upgrade: cache real sizes
SIZE_FLOOR = {
    "easyocr": 6 * 1024 * 1024,
    "paddlepaddle": 180 * 1024 * 1024,
    "paddleocr": 20 * 1024 * 1024,
    "rapidocr-onnxruntime": 15 * 1024 * 1024,
    "winocr": 1 * 1024 * 1024,
}

EASY_MODEL_FLOOR = 80 * 1024 * 1024
PADDLE_MODEL_FLOOR = 30 * 1024 * 1024
EASY_DETECTOR_FLOOR = 45 * 1024 * 1024

EASY_MODEL_DIR = Path.home() / ".EasyOCR" / "model"
PADDLE_DIRS = (Path.home() / ".paddleocr", Path.home() / ".paddlex")

_LATIN = (
    "af", "az", "bs", "cs", "cy", "da", "de", "en", "es", "et", "fr", "ga",
    "hr", "hu", "id", "is", "it", "ku", "la", "lt", "lv", "mi", "ms", "mt",
    "nl", "no", "oc", "pi", "pl", "pt", "ro", "rs_latin", "sk", "sl", "sq",
    "sv", "sw", "tl", "tr", "uz", "vi",
)
_ARABIC = ("ar", "fa", "ug", "ur")
_CYRILLIC = (
    "ru", "rs_cyrillic", "be", "bg", "uk", "mn", "abq", "ady", "kbd", "ava",
    "dar", "inh", "che", "lbe", "lez", "tab", "tjk",
)
_DEVANAGARI = ("hi", "mr", "ne", "bh", "mai", "ang", "bho", "mah", "sck", "new", "gom", "sa", "bgc")
_BENGALI = ("bn", "as", "mni")
_OTHER = ("th", "ch_sim", "ch_tra", "ja", "ko", "ta", "te", "kn")
EASY_LANGS = _LATIN + _ARABIC + _CYRILLIC + _DEVANAGARI + _BENGALI + _OTHER

PADDLE_LANGS = (
    ("en", "English"),
    ("ch", "Chinese (simplified)"),
    ("chinese_cht", "Chinese (traditional)"),
    ("el", "Greek"),
    ("latin", "Latin script"),
    ("french", "French"),
    ("german", "German"),
    ("korean", "Korean"),
    ("japan", "Japanese"),
    ("arabic", "Arabic"),
    ("cyrillic", "Cyrillic"),
    ("ru", "Russian"),
)

LANG_NAMES = {
    "en": "English", "el": "Greek", "de": "German", "fr": "French", "es": "Spanish",
    "it": "Italian", "pt": "Portuguese", "nl": "Dutch", "pl": "Polish", "ru": "Russian",
    "uk": "Ukrainian", "tr": "Turkish", "ja": "Japanese", "ko": "Korean", "ar": "Arabic",
    "hi": "Hindi", "th": "Thai", "ch_sim": "Chinese (simplified)", "ch_tra": "Chinese (traditional)",
    "latin": "Latin script", "cyrillic": "Cyrillic", "french": "French", "german": "German",
    "japan": "Japanese", "korean": "Korean", "ch": "Chinese (simplified)",
}

PADDLE_FROM_APP = {
    "en": "en", "el": "el", "de": "german", "fr": "french", "zh": "ch", "zt": "chinese_cht",
    "ja": "japan", "ko": "korean", "ru": "ru", "ar": "arabic", "uk": "cyrillic",
}


class EngineNotInstalled(RuntimeError):
    def __init__(self, engine: str) -> None:
        self.engine = engine
        super().__init__(f"{LABELS.get(engine, engine)} not installed — open OCR engines")


@dataclass
class SizeEstimate:
    packages: list[tuple[str, int]] = field(default_factory=list)
    models: int = 0
    note: str = ""

    @property
    def total(self) -> int:
        return sum(size for _, size in self.packages) + self.models


@dataclass
class LangPack:
    code: str
    name: str
    installed: bool
    size_bytes: int = 0
    shared: bool = False
    removable: bool = True
    note: str = ""


def format_size(n: int) -> str:
    if n <= 0:
        return "unknown size"
    mb = n / (1024 * 1024)
    if mb >= 1000:
        return f"~{mb / 1024:.1f} GB"
    if mb >= 10:
        return f"~{mb:.0f} MB"
    if mb >= 1:
        return f"~{mb:.1f} MB"
    return f"~{max(n / 1024, 1):.0f} KB"


def import_ok(engine: str) -> bool:
    for name in _IMPORTS.get(engine, ()):
        if importlib.util.find_spec(name) is not None:
            return True
    return False


def probe(engine: str) -> dict:
    label = LABELS[engine]
    ok = import_ok(engine)
    if engine == "winocr":
        tags = windows_ocr_languages() if ok else []
        if not ok:
            status, detail = "not installed", "pip package missing"
        elif not tags:
            status, detail = "models missing", "no Windows OCR languages (open Settings)"
        else:
            status, detail = "installed", ", ".join(tags)
        return {"id": engine, "label": label, "installed": ok and bool(tags), "status": status, "detail": detail}
    if engine == "rapidocr":
        if ok:
            return {"id": engine, "label": label, "installed": True, "status": "installed", "detail": "one multilingual ONNX model"}
        return {"id": engine, "label": label, "installed": False, "status": "not installed", "detail": "pip package missing"}
    if engine == "easyocr":
        if not ok:
            return {"id": engine, "label": label, "installed": False, "status": "not installed", "detail": "no official Greek model"}
        models = _easy_files()
        if not models:
            return {"id": engine, "label": label, "installed": True, "status": "models missing", "detail": "package ok, no language packs yet"}
        return {"id": engine, "label": label, "installed": True, "status": "installed", "detail": f"{len(models)} model files"}
    if engine == "paddleocr":
        if not ok:
            return {"id": engine, "label": label, "installed": False, "status": "not installed", "detail": "CJK-strong; Greek is secondary"}
        if not any(p.exists() for p in PADDLE_DIRS):
            return {"id": engine, "label": label, "installed": True, "status": "models missing", "detail": "package ok, no language packs yet"}
        return {"id": engine, "label": label, "installed": True, "status": "installed", "detail": "CJK-strong; Greek is secondary"}
    return {"id": engine, "label": label, "installed": False, "status": "not installed", "detail": ""}


def probe_all() -> list[dict]:
    return [probe(e) for e in ENGINES]


def windows_ocr_languages() -> list[str]:
    try:
        from winrt.windows.media.ocr import OcrEngine

        return [lang.language_tag for lang in OcrEngine.available_recognizer_languages]
    except Exception:
        return []


def wheel_size_from_pypi_json(data: dict, py_tag: str = "cp312", plat: str = "win_amd64") -> int:
    urls = list(data.get("urls") or [])
    wheels = [u for u in urls if u.get("packagetype") == "bdist_wheel"] or urls
    if not wheels:
        return 0

    def score(u: dict) -> int:
        fn = (u.get("filename") or "").lower()
        n = 0
        if plat in fn:
            n += 8
        if py_tag in fn:
            n += 4
        if "win" in fn:
            n += 2
        if "none-any" in fn:
            n += 1
        return n

    best = max(wheels, key=score)
    return int(best.get("size") or 0)


def fetch_pypi_json(package: str) -> dict:
    url = f"https://pypi.org/pypi/{package}/json"
    req = urllib.request.Request(url, headers={"User-Agent": "PYTHON-Translate"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode())


def estimate_wheel_size(package: str, pypi_json: dict | None = None) -> int:
    data = pypi_json if pypi_json is not None else fetch_pypi_json(package)
    return wheel_size_from_pypi_json(data) or SIZE_FLOOR.get(package, 0)


def http_size(url: str) -> int:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "PYTHON-Translate"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            n = resp.headers.get("Content-Length")
            if n and int(n) > 0:
                return int(n)
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        pass
    return 0


def estimate_install(engine: str) -> SizeEstimate:
    pkgs = []
    for name in PIP_PACKAGES.get(engine, ()):
        try:
            size = estimate_wheel_size(name)
        except Exception:
            size = SIZE_FLOOR.get(name, 0)
        if size <= 0:
            size = SIZE_FLOOR.get(name, 0)
        pkgs.append((name, size))
    models = 0
    note = ""
    if engine == "easyocr":
        models = EASY_DETECTOR_FLOOR + EASY_MODEL_FLOOR
        note = "torch is already installed; language packs are extra (~50–150 MB each). EasyOCR has no official Greek model."
    elif engine == "paddleocr":
        models = PADDLE_MODEL_FLOOR
        note = "CPU wheels. CJK-strong; Greek is secondary. First language pack downloads det/rec models."
    elif engine == "rapidocr":
        note = "Already in requirements; reinstall only if import failed."
    elif engine == "winocr":
        note = "Windows OCR languages are OS packs, not pip. Use Windows Settings."
    return SizeEstimate(packages=pkgs, models=models, note=note)


def pip_install(packages: tuple[str, ...] | list[str], on_log=None) -> None:
    cmd = [sys.executable, "-m", "pip", "install", *packages]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        if on_log:
            on_log(line.rstrip())
    if proc.wait() != 0:
        raise RuntimeError(f"pip install failed: {' '.join(packages)}")
    importlib.invalidate_caches()


def open_windows_language_settings() -> None:
    try:
        os.startfile("ms-settings:regionlanguage")  # type: ignore[attr-defined]
    except OSError:
        subprocess.Popen(["control", "/name", "Microsoft.Language"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def list_languages(engine: str) -> list[LangPack]:
    if engine == "winocr":
        tags = windows_ocr_languages()
        rows = [
            LangPack(code=t, name=t, installed=True, removable=False, note="OS language pack")
            for t in tags
        ]
        if not rows:
            rows.append(LangPack("—", "None installed", False, removable=False, note="Add via Windows Settings"))
        return rows
    if engine == "rapidocr":
        return [
            LangPack("multi", "Multilingual", import_ok("rapidocr"), removable=False, note="single ONNX model, no packs"),
        ]
    if engine == "easyocr":
        files = _easy_files()
        detector = "craft_mlt_25k.pth" in files
        rows = []
        for code in EASY_LANGS:
            fname = _easy_filename(code)
            on = fname in files and detector
            rows.append(
                LangPack(
                    code=code,
                    name=LANG_NAMES.get(code, code),
                    installed=on,
                    size_bytes=0 if on else EASY_MODEL_FLOOR + (0 if detector else EASY_DETECTOR_FLOOR),
                    shared=fname in ("latin_g2.pth", "cyrillic_g2.pth", "arabic.pth", "devanagari.pth", "bengali.pth"),
                    removable=on,
                )
            )
        rows.append(
            LangPack(
                "el",
                "Greek",
                False,
                removable=False,
                note="not supported by EasyOCR — use Windows OCR",
            )
        )
        return rows
    if engine == "paddleocr":
        present = _paddle_present()
        rows = []
        for code, name in PADDLE_LANGS:
            on = any(code.lower() in p.lower() for p in present)
            rows.append(
                LangPack(
                    code=code,
                    name=name,
                    installed=on,
                    size_bytes=0 if on else PADDLE_MODEL_FLOOR,
                    removable=on,
                    note="CJK-strong" if code in ("ch", "chinese_cht", "japan", "korean") else "",
                )
            )
        return rows
    return []


def estimate_lang_download(engine: str, code: str) -> SizeEstimate:
    if engine == "easyocr":
        models = EASY_MODEL_FLOOR
        if "craft_mlt_25k.pth" not in _easy_files():
            models += EASY_DETECTOR_FLOOR
        url = _easy_url(code)
        if url:
            n = http_size(url)
            if n:
                models = n + (EASY_DETECTOR_FLOOR if "craft_mlt_25k.pth" not in _easy_files() else 0)
        return SizeEstimate(models=models, note=f"EasyOCR model for {code} (shared within the same script)")
    if engine == "paddleocr":
        return SizeEstimate(models=PADDLE_MODEL_FLOOR, note=f"PaddleOCR det/rec for {code}")
    return SizeEstimate(note="no downloadable pack")


def download_language(engine: str, code: str) -> None:
    if engine == "easyocr":
        if not import_ok("easyocr"):
            raise RuntimeError("Install EasyOCR first")
        if code == "el":
            raise RuntimeError("EasyOCR has no official Greek model — use Windows OCR")
        _download_easyocr(code)
        return
    if engine == "paddleocr":
        if not import_ok("paddleocr"):
            raise RuntimeError("Install PaddleOCR first")
        _download_paddle(code)
        return
    raise RuntimeError("This engine has no downloadable language packs")


def remove_language(engine: str, code: str) -> None:
    if engine == "easyocr":
        fname = _easy_filename(code)
        path = EASY_MODEL_DIR / fname
        if path.exists():
            path.unlink()
        return
    if engine == "paddleocr":
        needle = code.lower()
        for root in PADDLE_DIRS:
            if not root.exists():
                continue
            for p in root.rglob("*"):
                if p.is_dir() and needle in p.name.lower():
                    for child in sorted(p.rglob("*"), reverse=True):
                        if child.is_file():
                            child.unlink()
                        elif child.is_dir():
                            try:
                                child.rmdir()
                            except OSError:
                                pass
                    try:
                        p.rmdir()
                    except OSError:
                        pass
        return
    raise RuntimeError("This engine cannot remove language packs from the app")


def paddle_lang_for(app_lang: str) -> str:
    return PADDLE_FROM_APP.get((app_lang or "en").lower(), app_lang or "en")


def _easy_files() -> set[str]:
    if not EASY_MODEL_DIR.is_dir():
        return set()
    return {p.name for p in EASY_MODEL_DIR.iterdir() if p.is_file()}


def _easy_filename(code: str) -> str:
    if code == "en":
        return "english_g2.pth"
    if code in _LATIN:
        return "latin_g2.pth"
    if code in _ARABIC:
        return "arabic.pth"
    if code in _CYRILLIC:
        return "cyrillic_g2.pth"
    if code in _DEVANAGARI:
        return "devanagari.pth"
    if code in _BENGALI:
        return "bengali.pth"
    return {
        "th": "thai.pth",
        "ch_sim": "zh_sim_g2.pth",
        "ch_tra": "chinese.pth",
        "ja": "japanese_g2.pth",
        "ko": "korean_g2.pth",
        "ta": "tamil.pth",
        "te": "telugu.pth",
        "kn": "kannada.pth",
    }.get(code, f"{code}.pth")


def _easy_rec_meta(code: str) -> dict:
    try:
        import easyocr.config as cfg
    except ImportError:
        return {}
    want = _easy_filename(code)
    for gen in cfg.recognition_models.values():
        for meta in gen.values():
            if meta.get("filename") == want:
                return meta
    return {}


def _easy_url(code: str) -> str:
    return str(_easy_rec_meta(code).get("url") or "")


def _download_zip(url: str, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dest_dir / "_dl.zip"
    try:
        urllib.request.urlretrieve(url, zip_path)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(dest_dir)
    finally:
        if zip_path.exists():
            zip_path.unlink()


def _download_easyocr(code: str) -> None:
    import easyocr.config as cfg

    dest = Path(cfg.MODULE_PATH) / "model"
    dest.mkdir(parents=True, exist_ok=True)
    det = cfg.detection_models["craft"]
    if not (dest / det["filename"]).exists():
        _extract_easyocr(det["url"], det["filename"], dest)
    rec = _easy_rec_meta(code)
    if not rec:
        raise RuntimeError(f"EasyOCR has no model for {code}")
    if not (dest / rec["filename"]).exists():
        _extract_easyocr(rec["url"], rec["filename"], dest)


def _extract_easyocr(url: str, filename: str, dest: Path) -> None:
    try:
        from easyocr.easyocr import download_and_unzip

        download_and_unzip(url, filename, str(dest), verbose=False)
    except Exception:
        _download_zip(url, dest)


def _paddle_present() -> list[str]:
    names: list[str] = []
    for root in PADDLE_DIRS:
        if not root.exists():
            continue
        names.extend(p.name for p in root.rglob("*") if p.is_dir())
    return names


def _download_paddle(code: str) -> None:
    # ponytail: constructing PaddleOCR loads models into RAM to trigger download; upgrade: URL fetch only
    from paddleocr import PaddleOCR

    try:
        PaddleOCR(lang=code)
    except TypeError:
        PaddleOCR(use_angle_cls=True, lang=code, show_log=False)


def self_check() -> bool:
    fixture = {
        "urls": [
            {
                "packagetype": "bdist_wheel",
                "filename": "rapidocr_onnxruntime-1.4.4-py3-none-win_amd64.whl",
                "size": 424242,
            },
            {
                "packagetype": "bdist_wheel",
                "filename": "rapidocr_onnxruntime-1.4.4-py3-none-any.whl",
                "size": 10,
            },
        ]
    }
    n = estimate_wheel_size("rapidocr-onnxruntime", pypi_json=fixture)
    assert n == 424242, n
    rows = probe_all()
    ids = {r["id"] for r in rows}
    assert ids == set(ENGINES), ids
    missing = EngineNotInstalled("easyocr")
    assert "OCR engines" in str(missing)
    print("ocr-engines self-check ok", n, {r["id"]: r["status"] for r in rows})
    return True
