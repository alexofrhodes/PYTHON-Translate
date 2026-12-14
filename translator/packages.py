from __future__ import annotations

from . import boot  # noqa: F401


def installed_pairs() -> list[dict]:
    from argostranslate.package import get_installed_packages

    out = []
    for pkg in get_installed_packages():
        if getattr(pkg, "type", "translate") != "translate":
            continue
        out.append(
            {
                "from_code": pkg.from_code,
                "to_code": pkg.to_code,
                "from_name": pkg.from_name or pkg.from_code,
                "to_name": pkg.to_name or pkg.to_code,
                "version": getattr(pkg, "package_version", ""),
            }
        )
    return sorted(out, key=lambda p: (p["from_code"], p["to_code"]))


def installed_language_map() -> dict[str, str]:
    names: dict[str, str] = {}
    for pair in installed_pairs():
        names.setdefault(pair["from_code"], pair["from_name"])
        names.setdefault(pair["to_code"], pair["to_name"])
    return names


def local_route(from_code: str, to_code: str) -> str | None:
    """direct | pivot | None. Argos composites hops automatically when both exist."""
    pairs = {(p["from_code"], p["to_code"]) for p in installed_pairs()}
    if (from_code, to_code) in pairs:
        return "local"
    if from_code != "en" and to_code != "en":
        if (from_code, "en") in pairs and ("en", to_code) in pairs:
            return "pivot"
    from argostranslate.translate import get_language_from_code

    from_lang = get_language_from_code(from_code)
    to_lang = get_language_from_code(to_code)
    if from_lang is not None and to_lang is not None and from_lang.get_translation(to_lang):
        return "pivot"
    return None


def get_translation(from_code: str, to_code: str):
    """Installed Argos Translation for file tools. Raises RuntimeError if missing."""
    if from_code in ("", "auto"):
        raise RuntimeError("file translate needs a concrete --from language (not auto)")
    from argostranslate.translate import get_language_from_code

    from_lang = get_language_from_code(from_code)
    to_lang = get_language_from_code(to_code)
    if from_lang is None or to_lang is None:
        names = installed_language_map()
        have = ", ".join(f"{c} ({n})" for c, n in sorted(names.items())) or "none"
        raise RuntimeError(f"no local pair {from_code}→{to_code} (installed: {have})")
    translation = from_lang.get_translation(to_lang)
    if translation is None:
        names = installed_language_map()
        have = ", ".join(f"{c} ({n})" for c, n in sorted(names.items())) or "none"
        raise RuntimeError(f"no local pair {from_code}→{to_code} (installed: {have})")
    return translation


def available_pairs() -> list[dict]:
    from argostranslate.package import get_available_packages

    out = []
    for pkg in get_available_packages():
        if getattr(pkg, "type", "translate") != "translate":
            continue
        out.append(
            {
                "from_code": pkg.from_code,
                "to_code": pkg.to_code,
                "from_name": pkg.from_name or pkg.from_code,
                "to_name": pkg.to_name or pkg.to_code,
            }
        )
    return sorted(out, key=lambda p: (p["from_code"], p["to_code"]))


def bidirectional_pairs(pairs: list[dict]) -> list[dict]:
    """Keep only pairs that exist in both directions in the given list."""
    have = {(p["from_code"], p["to_code"]) for p in pairs}
    return [p for p in pairs if (p["to_code"], p["from_code"]) in have]


def undirected_pairs(pairs: list[dict]) -> list[dict]:
    """Collapse A→B / B→A into one row each. English is always first when present."""
    by_dir = {(p["from_code"], p["to_code"]): p for p in pairs}
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for p in pairs:
        key = tuple(sorted((p["from_code"], p["to_code"])))
        if key in seen:
            continue
        seen.add(key)
        c1, c2 = key
        # English first for display/sort; else keep code order.
        if c1 == "en" or c2 == "en":
            a, b = ("en", c2 if c1 == "en" else c1)
        else:
            a, b = c1, c2
        names: dict[str, str] = {}
        for q in (by_dir.get((a, b)), by_dir.get((b, a)), by_dir.get((c1, c2)), by_dir.get((c2, c1)), p):
            if not q:
                continue
            names.setdefault(q["from_code"], q["from_name"])
            names.setdefault(q["to_code"], q["to_name"])
        out.append(
            {
                "a_code": a,
                "b_code": b,
                "a_name": names.get(a, a),
                "b_name": names.get(b, b),
            }
        )
    return sorted(out, key=lambda r: (r["a_name"].lower(), r["b_name"].lower(), r["a_code"], r["b_code"]))


def update_index() -> None:
    from argostranslate.package import update_package_index

    update_package_index()


def install_pair(from_code: str, to_code: str) -> None:
    from argostranslate.package import install_package_for_language_pair
    from argostranslate.translate import get_installed_languages

    ok = install_package_for_language_pair(from_code, to_code)
    if not ok:
        raise RuntimeError(f"no downloadable package {from_code}→{to_code}")
    get_installed_languages.cache_clear()


def uninstall_pair(from_code: str, to_code: str) -> None:
    from argostranslate.package import get_installed_packages, uninstall
    from argostranslate.translate import get_installed_languages

    for pkg in get_installed_packages():
        if pkg.from_code == from_code and pkg.to_code == to_code:
            uninstall(pkg)
            get_installed_languages.cache_clear()
            return
    raise RuntimeError(f"not installed: {from_code}→{to_code}")


def install_both(from_code: str, to_code: str) -> list[str]:
    done: list[str] = []
    install_pair(from_code, to_code)
    done.append(f"{from_code}→{to_code}")
    if from_code != to_code:
        install_pair(to_code, from_code)
        done.append(f"{to_code}→{from_code}")
    return done


def uninstall_both(from_code: str, to_code: str) -> list[str]:
    done: list[str] = []
    for a, b in ((from_code, to_code), (to_code, from_code)):
        if a == b and done:
            break
        try:
            uninstall_pair(a, b)
            done.append(f"{a}→{b}")
        except RuntimeError:
            continue
    if not done:
        raise RuntimeError(f"not installed: {from_code}↔{to_code}")
    return done
