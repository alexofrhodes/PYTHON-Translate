from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_P = f"{{{W_NS}}}p"
W_T = f"{{{W_NS}}}t"


def pdf_units(path: str | Path) -> list[tuple[str, object]]:
    """Yield ('text', str) or ('image', PIL.Image) per page."""
    import pymupdf
    from PIL import Image

    doc = pymupdf.open(path)
    out: list[tuple[str, object]] = []
    try:
        for page in doc:
            text = (page.get_text("text") or "").strip()
            if text:
                out.append(("text", text))
                continue
            pix = page.get_pixmap(dpi=140)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            out.append(("image", img))
    finally:
        doc.close()
    return out


def load_docx(path: str | Path) -> tuple[ET.Element, list[ET.Element], dict[str, bytes]]:
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml")
        others = {n: zf.read(n) for n in zf.namelist() if n != "word/document.xml"}
    root = ET.fromstring(xml)
    paras = [p for p in root.iter(W_P)]
    return root, paras, others


def paragraph_text(p: ET.Element) -> str:
    return "".join((t.text or "") for t in p.iter(W_T))


def set_paragraph_text(p: ET.Element, text: str) -> None:
    nodes = list(p.iter(W_T))
    if not nodes:
        return
    nodes[0].text = text
    for extra in nodes[1:]:
        extra.text = ""


def write_docx(src: str | Path, dest: str | Path, root: ET.Element, others: dict[str, bytes]) -> None:
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zout:
        for name in zin.namelist():
            if name == "word/document.xml":
                zout.writestr(name, xml)
            else:
                zout.writestr(name, others.get(name) or zin.read(name))


def write_text(path: str | Path, pages: list[str]) -> None:
    Path(path).write_text("\n\n".join(pages), encoding="utf-8")


def translate_path(
    src: Path | str,
    from_code: str,
    to_code: str,
    cfg: dict,
    *,
    progress=None,
    dest: Path | str | None = None,
) -> Path:
    from translator import ocr
    from translator.translate import translate_text

    src = Path(src)
    suffix = src.suffix.lower()
    gloss = list(cfg.get("glossary") or [])
    kwargs = {
        "online_fallback": bool(cfg.get("online_fallback")),
        "fallback_url": cfg.get("fallback_url", ""),
        "fallback_api_key": cfg.get("fallback_api_key", ""),
        "glossary": gloss,
    }
    ocr_lang = from_code if from_code != "auto" else "auto"

    if suffix == ".pdf":
        units = pdf_units(src)
        total = max(1, len(units))
        out_pages: list[str] = []
        for i, (kind, payload) in enumerate(units, start=1):
            if progress:
                progress(i, total, f"Page {i}/{total}")
            if kind == "image":
                try:
                    text, _eng = ocr.recognize(payload, ocr_lang, engine=cfg.get("ocr_engine", "winocr"))
                except Exception:
                    text = ""
            else:
                text = str(payload)
            if text.strip():
                result = translate_text(text, from_code, to_code, **kwargs)
                out_pages.append(result.text if result.engine != "error" else text)
            else:
                out_pages.append("")
        out = Path(dest) if dest else src.with_suffix(f".{to_code}.txt")
        write_text(out, out_pages)
        return out

    if suffix == ".docx":
        root, paras, others = load_docx(src)
        total = max(1, len(paras))
        for i, p in enumerate(paras, start=1):
            if progress:
                progress(i, total, f"Paragraph {i}/{total}")
            text = paragraph_text(p)
            if not text.strip():
                continue
            result = translate_text(text, from_code, to_code, **kwargs)
            if result.engine != "error":
                set_paragraph_text(p, result.text)
        out = Path(dest) if dest else src.with_name(src.stem + f".{to_code}.docx")
        write_docx(src, out, root, others)
        return out

    raise RuntimeError(f"unsupported file: {suffix}")


def self_check() -> bool:
    import io

    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "hello")
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    tmp = Path(__file__).resolve().parent.parent / "data" / "_pdf_check.pdf"
    tmp.write_bytes(buf.getvalue())
    try:
        units = pdf_units(tmp)
        assert units and units[0][0] == "text" and "hello" in str(units[0][1]).lower(), units
    finally:
        tmp.unlink(missing_ok=True)

    p = ET.Element(W_P)
    t = ET.SubElement(p, W_T)
    t.text = "alpha"
    set_paragraph_text(p, "beta")
    assert paragraph_text(p) == "beta", paragraph_text(p)
    print("documents self-check ok")
    return True
