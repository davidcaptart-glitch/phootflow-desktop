"""LETRA (D-540): las fuentes que uno hace y guarda en «Mías» (sin ventanas).

Una fuente guardada vive en `online/fuentes/_mias` con las demás tuyas; lo suyo se apunta en `licencias.json`: `made` (hecha aquí), `lic_id`, `family`,
`style`, `from` (de qué fuentes sale, con su autor) y, si ya la usaban diseños cuando la cambiaste, `next` = cómo se llama la nueva. La de antes no se toca:
al abrir un diseño que la lleva se pregunta (`newer`)."""
from __future__ import annotations

import os
import re

import font_files as FX
import graphics_online as O

PLACES = (("diseños", ".json"), ("vectores", ".pfvector"), (os.path.join("flow", "documentos"), ".pfflow"), ("marcas", ".pfbrand"))
SRC = "Letra, en VECTOR"
OWN_KEYS = ("font_base", "font_saved")                     # lo de la letra que se está haciendo en un dibujo: no es un texto que la use


def folder(store) -> str:
    return os.path.join(store.fonts, O.USER_FONTS)


def made(store) -> dict[str, dict]:
    """{archivo: lo apuntado} de las hechas aquí que siguen en su sitio."""
    d = folder(store)
    return {k: v for k, v in O.font_meta(store).items() if v.get("made") and os.path.isfile(os.path.join(d, k))}


def used_by(cfg_dir: str, family: str) -> list[str]:
    """Los archivos de Graphics, Vector, Flow y marcas que llevan esa letra. Lee lo guardado, no lo que esté a medias."""
    import json
    name = json.dumps(family, ensure_ascii=False)[1:-1]
    plain = json.dumps(family)[1:-1]
    rx = re.compile(r'"(?:font|family)"\s*:\s*"(?:%s|%s)"' % (re.escape(name), re.escape(plain)))
    out = []
    for place, ext in PLACES:
        d = os.path.join(cfg_dir, place)
        try:
            files = sorted(f for f in os.listdir(d) if f.lower().endswith(ext) and not f.startswith("."))
        except OSError:
            continue
        for f in files:
            p = os.path.join(d, f)
            try:
                with open(p, encoding="utf-8") as fh:
                    text = fh.read()
                if rx.search(text) and family in families_in(json.loads(text)):
                    out.append(p)
            except (OSError, ValueError):
                continue
    return out


def taken(store, own: dict | None = None, style: str = "Normal") -> list[str]:
    """Los nombres que ya no se pueden usar: las demás familias que hay en PhootFlow. Otro estilo de una tuya sí puede llevar su nombre."""
    import graphics_fonts as GF
    meta = O.font_meta(store)
    out = list(GF.FILES)
    for p in O.installed_font_files(store):
        m = meta.get(os.path.basename(p), {}) if os.path.dirname(os.path.abspath(p)) == os.path.abspath(folder(store)) else {}
        fam = m.get("family") or ""
        if not fam:
            i = FX.info(p)
            fam = i["family"]
        if own and fam.lower() == str(own.get("family", "")).lower() or m.get("made") and m.get("style") != style:
            continue
        out.append(fam)
    return out


def next_name(name: str, names) -> str:
    """«Muelle» → «Muelle 2» → «Muelle 3»."""
    low = {x.lower() for x in names}
    base = re.sub(r"\s+\d+$", "", name)
    n = 2
    while f"{base} {n}".lower() in low:
        n += 1
    return f"{base} {n}"


def path_for(store, family: str, style: str) -> str:
    """Un archivo libre para guardarla: nunca pisa otra."""
    d, name = folder(store), FX.file_name(family, style)
    base, n = name[:-4], 2
    while os.path.exists(os.path.join(d, name)):
        name, n = f"{base}-{n}.otf", n + 1
    return os.path.join(d, name)


def note(store, path: str, f: dict, licence: str, credits: list[dict]) -> None:
    O.set_font_meta(store, path, **{"lic": "libre", "src": SRC, "made": True, "lic_id": licence, "family": f["name"], "style": f["style"],
                                    "from": [{k: c.get(k, "") for k in ("family", "style", "lic", "copyright")} for c in credits]})


def credits_of(f: dict) -> list[dict]:
    """Las fuentes ajenas de las que sale, para nombrarlas en la suya."""
    return [x for x in f["base"].get("fonts") or [] if "kind" not in x]


def licence_of(f: dict) -> str:
    return FX.combined([x["lic"] for x in credits_of(f)])[0] if f["base"]["kind"] == "fonts" else FX.OWN


def comes_from(f: dict) -> str:
    """«Mezcla de tres nuestras», «Kanit», «Mezcla de Jost y Palo seco»."""
    import font_letters as F
    if f["base"]["kind"] == "own":
        n = len(f["base"]["mix"])
        return f"{F.NAMES[f['base']['mix'][0][0]]}, nuestra" if n == 1 else f"Mezcla de {('', '', 'dos', 'tres', 'cuatro')[n] if n < 5 else n} nuestras"
    names = [x["family"] for x in f["base"]["fonts"]]
    return names[0] if len(names) == 1 else f"Mezcla de {', '.join(names[:-1])} y {names[-1]}"


# ---------------------------------------------------------------- una versión nueva de una que ya usas
def newer(store, families) -> dict[str, str]:
    """{la que lleva el diseño: la nueva} de las tuyas que has cambiado después; siempre la última."""
    step = {m["family"]: m["next"] for m in made(store).values() if m.get("next") and m.get("family")}
    have = {m.get("family") for m in made(store).values()}
    out = {}
    for fam in families:
        now, seen = fam, set()
        while now in step and now not in seen:
            seen.add(now)
            now = step[now]
        if now != fam and now in have:
            out[fam] = now
    return out


def families_in(doc) -> list[str]:
    """Las letras que nombra un documento de Graphics, Flow o Vector, sin repetir."""
    out: list[str] = []

    def rec(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("font", "family") and isinstance(v, str):
                    if v and v not in out:
                        out.append(v)
                elif isinstance(v, (dict, list)) and k not in OWN_KEYS and not (k == "font" and "base" in v):      # la letra que se está haciendo no es un uso
                    rec(v)
        elif isinstance(x, list):
            for v in x:
                rec(v)
    rec(doc)
    return out


def swap(x, change: dict[str, str]) -> int:
    """Pone unas letras por otras en el propio documento; cuántos sitios han cambiado."""
    n = 0
    for k, v in (list(x.items()) if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ()):
        if isinstance(x, dict) and k in ("font", "family") and isinstance(v, str):
            if v in change:
                x[k] = change[v]
                n += 1
        elif isinstance(v, (dict, list)) and k not in OWN_KEYS and not (k == "font" and "base" in v):
            n += swap(v, change)
    return n


def keep(store, doc_id: str, families) -> None:
    """En este diseño se quedan las de antes: no se vuelve a preguntar."""
    for k, m in made(store).items():
        if m.get("family") in families and doc_id not in (m.get("keep") or []):
            O.set_font_meta(store, k, keep=[*(m.get("keep") or [])[-199:], doc_id])


def kept(store, doc_id: str) -> set[str]:
    return {m["family"] for m in made(store).values() if doc_id in (m.get("keep") or []) and m.get("family")}
