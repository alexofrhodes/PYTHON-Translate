"""Tiny HTML subset for tk.Text: b/i/u and line breaks. No tables/images/fonts."""
from __future__ import annotations

import html as html_lib
import re
from html.parser import HTMLParser

_TAG_RE = re.compile(r"</?(?:b|i|u|strong|em|br|p|span|font)(?:\s+[^>]*)?\s*/?>", re.I)
_PH = "\u2045{0}\u2046"  # ⁅n⁆
_PH_FIND = re.compile("\u2045(\\d+)\u2046")
_COLOR_RE = re.compile(r"(?:^|;)\s*color\s*:\s*([^;]+)", re.I)


def configure_tags(widget, size: int = 10, *, fg: str | None = None, bg: str | None = None) -> None:
    family = "Segoe UI"
    kw = {"font": (family, size)}
    if fg:
        kw["fg"] = fg
    if bg:
        kw["bg"] = bg
        kw["insertbackground"] = fg or "#111827"
    widget.configure(**kw)
    widget.tag_configure("bold", font=(family, size, "bold"))
    widget.tag_configure("italic", font=(family, size, "italic"))
    widget.tag_configure("bolditalic", font=(family, size, "bold italic"))
    widget.tag_configure("underline", underline=True)
    widget.tag_raise("bolditalic")


def ensure_color_tag(widget, color: str) -> str:
    name = "color_" + color.lstrip("#").replace(" ", "")
    widget.tag_configure(name, foreground=color)
    return name


def toggle_tag(widget, name: str) -> None:
    try:
        start, end = widget.index("sel.first"), widget.index("sel.last")
    except Exception:
        return
    names = set(widget.tag_names(start))
    has_b = "bold" in names or "bolditalic" in names
    has_i = "italic" in names or "bolditalic" in names
    widget.tag_remove("bold", start, end)
    widget.tag_remove("italic", start, end)
    widget.tag_remove("bolditalic", start, end)
    if name == "underline":
        if "underline" in names:
            widget.tag_remove("underline", start, end)
        else:
            widget.tag_add("underline", start, end)
        if has_b and has_i:
            widget.tag_add("bolditalic", start, end)
        elif has_b:
            widget.tag_add("bold", start, end)
        elif has_i:
            widget.tag_add("italic", start, end)
        return
    if name == "bold":
        has_b = not has_b
    elif name == "italic":
        has_i = not has_i
    if has_b and has_i:
        widget.tag_add("bolditalic", start, end)
    elif has_b:
        widget.tag_add("bold", start, end)
    elif has_i:
        widget.tag_add("italic", start, end)
    if "underline" in names:
        widget.tag_add("underline", start, end)


def _flags_at(widget, index: str) -> tuple[bool, bool, bool, str]:
    names = set(widget.tag_names(index))
    bold = "bold" in names or "bolditalic" in names
    italic = "italic" in names or "bolditalic" in names
    under = "underline" in names
    color = ""
    for n in names:
        if n.startswith("color_"):
            hexpart = n[6:]
            color = "#" + hexpart if hexpart and not hexpart.startswith("#") else hexpart
            break
    return bold, italic, under, color


def widget_to_html(widget) -> str:
    raw = widget.get("1.0", "end-1c")
    if not raw:
        return ""
    parts: list[str] = []
    stack: list[str] = []

    def sync(bold: bool, italic: bool, under: bool, color: str) -> None:
        want = [t for t, on in (("b", bold), ("i", italic), ("u", under)) if on]
        if color:
            want.append(f'span:{color}')
        for tag in list(reversed(stack)):
            if tag not in want:
                close_until(tag)
        for tag in want:
            if tag not in stack:
                open_tag(tag)

    def open_tag(tag: str) -> None:
        if tag.startswith("span:"):
            parts.append(f'<span style="color:{tag.split(":", 1)[1]}">')
        else:
            parts.append(f"<{tag}>")
        stack.append(tag)

    def close_until(tag: str) -> None:
        reopened: list[str] = []
        while stack:
            last = stack.pop()
            parts.append("</span>" if last.startswith("span:") else f"</{last}>")
            if last == tag:
                break
            reopened.append(last)
        for item in reversed(reopened):
            open_tag(item)

    idx = "1.0"
    end = widget.index("end-1c")
    while widget.compare(idx, "<", end):
        nxt = widget.index(f"{idx} +1c")
        ch = widget.get(idx, nxt)
        b, i, u, color = _flags_at(widget, idx)
        sync(b, i, u, color)
        parts.append("<br>" if ch == "\n" else html_lib.escape(ch, quote=False))
        idx = nxt
    sync(False, False, False, "")
    return "".join(parts)


class _HtmlLoader(HTMLParser):
    def __init__(self, widget) -> None:
        super().__init__(convert_charrefs=True)
        self.widget = widget
        self.b = 0
        self.i = 0
        self.u = 0
        self.colors: list[str] = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("b", "strong"):
            self.b += 1
        elif tag in ("i", "em"):
            self.i += 1
        elif tag == "u":
            self.u += 1
        elif tag in ("span", "font"):
            color = _color_from_attrs(attrs)
            self.colors.append(color or (self.colors[-1] if self.colors else ""))
        elif tag in ("br", "p", "div"):
            self.widget.insert("end", "\n")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("b", "strong"):
            self.b = max(0, self.b - 1)
        elif tag in ("i", "em"):
            self.i = max(0, self.i - 1)
        elif tag == "u":
            self.u = max(0, self.u - 1)
        elif tag in ("span", "font"):
            if self.colors:
                self.colors.pop()
        elif tag in ("p", "div"):
            self.widget.insert("end", "\n")

    def handle_data(self, data):
        if not data:
            return
        tags: list[str] = []
        if self.b and self.i:
            tags.append("bolditalic")
        elif self.b:
            tags.append("bold")
        elif self.i:
            tags.append("italic")
        if self.u:
            tags.append("underline")
        color = self.colors[-1] if self.colors else ""
        if color:
            tags.append(ensure_color_tag(self.widget, color))
        self.widget.insert("end", data, tuple(tags))


def _color_from_attrs(attrs) -> str:
    d = {str(k).lower(): str(v) for k, v in attrs}
    if d.get("color"):
        return d["color"].strip()
    m = _COLOR_RE.search(d.get("style") or "")
    return m.group(1).strip() if m else ""


def html_to_widget(widget, markup: str) -> None:
    widget.delete("1.0", "end")
    if not markup:
        return
    if "<" not in markup:
        widget.insert("1.0", markup)
        return
    _HtmlLoader(widget).feed(markup)


def strip_html(markup: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", markup, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return html_lib.unescape(text)


def protect(markup: str) -> tuple[str, list[str]]:
    tags: list[str] = []

    def repl(match: re.Match) -> str:
        tags.append(match.group(0))
        return _PH.format(len(tags) - 1)

    return _TAG_RE.sub(repl, markup), tags


def protect_terms(text: str, terms: list[str], tags: list[str] | None = None) -> tuple[str, list[str]]:
    tags = list(tags or [])
    out = text
    for term in sorted({t for t in terms if t and t.strip()}, key=len, reverse=True):
        needle = term.strip()
        if needle not in out:
            continue
        tags.append(needle)
        out = out.replace(needle, _PH.format(len(tags) - 1))
    return out, tags


def restore(text: str, tags: list[str]) -> str | None:
    if not tags:
        return text
    if not all(_PH.format(i) in text for i in range(len(tags))):
        return None

    def repl(match: re.Match) -> str:
        i = int(match.group(1))
        return tags[i] if 0 <= i < len(tags) else ""

    return _PH_FIND.sub(repl, text)


def extract_cf_html_fragment(payload: str) -> str:
    start = payload.find("<!--StartFragment-->")
    end = payload.find("<!--EndFragment-->")
    if start >= 0 and end > start:
        return payload[start + len("<!--StartFragment-->") : end]
    m = re.search(r"<body[^>]*>(.*)</body>", payload, re.I | re.S)
    if m:
        return m.group(1)
    return payload


def wrap_cf_html(fragment: str) -> bytes:
    body = (
        "<html><body><!--StartFragment-->"
        f"{fragment}"
        "<!--EndFragment--></body></html>"
    )
    header = (
        "Version:0.9\r\n"
        "StartHTML:{start_html:09d}\r\n"
        "EndHTML:{end_html:09d}\r\n"
        "StartFragment:{start_frag:09d}\r\n"
        "EndFragment:{end_frag:09d}\r\n"
    )
    dummy = header.format(start_html=0, end_html=0, start_frag=0, end_frag=0)
    start_html = len(dummy)
    start_frag = start_html + body.find("<!--StartFragment-->") + len("<!--StartFragment-->")
    end_frag = start_html + body.find("<!--EndFragment-->")
    end_html = start_html + len(body)
    prefix = header.format(
        start_html=start_html, end_html=end_html, start_frag=start_frag, end_frag=end_frag
    )
    return (prefix + body).encode("utf-8")


def self_check() -> bool:
    marked, tags = protect("Hello <b>world</b>")
    assert tags == ["<b>", "</b>"], tags
    back = restore(marked, tags)
    assert back == "Hello <b>world</b>", back
    assert restore("Hello world", tags) is None
    assert strip_html("a<br>b") == "a\nb"
    g, gtags = protect_terms("See NATO tomorrow", ["NATO"])
    assert "NATO" not in g.replace(_PH.format(0), "")
    assert restore(g, gtags) == "See NATO tomorrow"
    print("richtext self-check ok")
    return True


if __name__ == "__main__":
    raise SystemExit(0 if self_check() else 1)
