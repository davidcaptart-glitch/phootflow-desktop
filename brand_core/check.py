"""Coherencia de marca (BRAND STUDIO fase 5, sin Qt): reglas configurables que revisan un diseño de Graphics o un
documento de Flow contra una marca. **Nunca corrige solo**: `check` solo lee; `fix` corrige una incidencia cuando se
pide (y quien llama guarda copia o deshace).

Reglas (`RULES`; en la marca, `b["rules"]` = [{id, kind, params, severity, enabled}] solo con lo que cambia):
- colors_only_palette: colores de textos, formas y fondos a más de `tolerance_de` (ΔE76) de la paleta; los neutros
  (blanco, negro, grises) se admiten si `allow_neutrals`.
- fonts_only_brand: textos con una familia que no es de la marca.
- font_license: familias de la marca con la licencia sin comprobar o «personal» que se usan en el documento.
- logo_background: logotipo de una variante para fondo claro sobre fondo oscuro (o al revés).
- logo_min_size: logotipo más pequeño que su tamaño mínimo (mm en documentos de imprenta, px en pantalla).
- logo_clear_space: textos, imágenes u otros logos dentro del área de protección del logotipo.
- text_contrast: contraste WCAG del texto con lo que tiene debajo por debajo de `min` (`min_large` en texto grande).
- margins: textos y logotipos a menos de `mm` del borde (solo documentos en mm).
- stale_brand: el documento tomó una versión anterior de la marca.

Lo que hay debajo de un elemento = la forma opaca más alta que cubre su centro o, si no, el fondo de la página. Con
una foto debajo no se sabe: esas comprobaciones se saltan (no se inventa).
"""
from __future__ import annotations

import copy
import os
import time

import graphics_engine as G
from brand_core import color as C
from brand_core import model as BM
from textos import coma

LEVELS = {"error": "Error", "warning": "Aviso", "info": "Nota"}
# kind: (nombre, parámetros por defecto, severidad por defecto, qué comprueba)
RULES = {
    "colors_only_palette": ("Solo colores de la paleta", {"tolerance_de": 3.0, "allow_neutrals": True}, "warning",
                            "Colores de textos, formas y fondos que no son de la paleta de la marca."),
    "fonts_only_brand": ("Solo fuentes de la marca", {}, "warning", "Textos con una fuente que no es de la marca."),
    "font_license": ("Licencia de las fuentes", {}, "warning",
                     "Fuentes de la marca usadas con la licencia sin comprobar o solo para uso personal."),
    "logo_background": ("Logotipo adecuado al fondo", {}, "warning",
                        "Variante para fondo claro sobre fondo oscuro, o al revés."),
    "logo_min_size": ("Tamaño mínimo del logotipo", {}, "error", "Logotipos más pequeños que su tamaño mínimo."),
    "logo_clear_space": ("Área de protección del logotipo", {}, "warning",
                         "Textos, imágenes u otros logos dentro del área de protección."),
    "text_contrast": ("Contraste del texto (WCAG)", {"min": 4.5, "min_large": 3.0}, "warning",
                      "Texto poco legible sobre lo que tiene debajo."),
    "margins": ("Margen de seguridad", {"mm": 3.0}, "info",
                "Textos y logotipos demasiado cerca del borde (documentos de imprenta)."),
    "stale_brand": ("Marca al día", {}, "info", "El documento tomó una versión anterior de la marca."),
}
FIXABLE = {"colors_only_palette", "fonts_only_brand"}


# ------------------------------------------------------------------ reglas de la marca
def rules(b: dict) -> list[dict]:
    """Todas las reglas con lo que la marca cambia encima de lo de serie."""
    saved = {r.get("kind"): r for r in b.get("rules") or [] if isinstance(r, dict)}
    out = []
    for kind, (name, params, sev, _desc) in RULES.items():
        r = saved.get(kind) or {}
        p = dict(params)
        p.update({k: v for k, v in (r.get("params") or {}).items() if k in params})
        out.append({"id": r.get("id") or kind, "kind": kind, "name": name, "params": p,
                    "severity": r.get("severity") if r.get("severity") in LEVELS else sev,
                    "enabled": bool(r.get("enabled", True))})
    return out


def set_rule(b: dict, kind: str, enabled: bool | None = None, severity: str | None = None, **params) -> bool:
    """Cambia una regla en la marca. True si cambió algo."""
    if kind not in RULES:
        raise KeyError(kind)
    cur = next(r for r in rules(b) if r["kind"] == kind)
    new = copy.deepcopy(cur)
    if enabled is not None:
        new["enabled"] = bool(enabled)
    if severity is not None:
        if severity not in LEVELS:
            raise ValueError(severity)
        new["severity"] = severity
    for k, v in params.items():
        if k not in RULES[kind][1]:
            raise KeyError(k)
        new["params"][k] = type(RULES[kind][1][k])(v)
    if new == cur:
        return False
    keep = [r for r in b.get("rules") or [] if isinstance(r, dict) and r.get("kind") != kind]
    keep.append({"id": kind, "kind": kind, "params": new["params"], "severity": new["severity"],
                 "enabled": new["enabled"]})
    b["rules"] = keep
    return True


# ------------------------------------------------------------------ documentos
def is_flow(doc: dict) -> bool:
    import flow_model as FM
    return doc.get("format") == FM.FORMAT


def load(path: str) -> dict:
    """Un diseño de Graphics (.json) o un documento de Flow (.pfflow)."""
    if path.lower().endswith(".pfflow"):
        import flow_store as FS
        return FS.read(path)
    return G.load(path)


def _pages(doc: dict):
    """(índice, elementos visibles, fondo, ancho, alto) de cada página."""
    if is_flow(doc):
        import flow_model as FM
        for i, pg in enumerate(doc["pages"]):
            m = FM.master(doc, pg.get("master"))
            bg = pg.get("bg") or (m or {}).get("bg") or "#FFFFFF"
            w, h = FM.page_size(doc, pg)
            yield i, FM.flat_elements(doc, i), bg, w, h
    else:
        G.sync_page(doc)
        for i, pg in enumerate(doc["pages"]):
            yield i, pg["elements"], pg.get("bg") or "#FFFFFF", doc["w"], doc["h"]


def _generated(doc: dict) -> set:
    """Lo que puso el manual de marca y nadie ha cambiado: PhootFlow no se avisa de sí mismo. Se mira en los elementos de
    verdad: los de las páginas, con los campos ya escritos, no conservan la huella."""
    if not is_flow(doc) or not doc.get("brand_manual"):
        return set()
    from brand_core.guidelines import edited
    return {e.get("id") for pg in [*doc["pages"], *(doc.get("masters") or [])] for e in pg.get("elements") or []
            if e.get("bg_key") and not edited(e)}


def _real(doc: dict, page: int, eid: str) -> dict | None:
    """El elemento de verdad (los de las maestras y los textos con campos se ven como copias)."""
    pools = [doc["pages"][page]["elements"]]
    if is_flow(doc):
        pools += [m["elements"] for m in doc.get("masters") or []]
    for pool in pools:
        for e in pool:
            if e.get("id") == eid:
                return e
    return None


def _px_per_mm(doc: dict) -> float | None:
    return G.mm_to_px(1.0) if doc.get("unit") == "mm" else None


def _hex(v) -> str | None:
    if not isinstance(v, str):
        return None
    h = C.norm_hex(v)
    if not h or (len(h) == 9 and h[7:9].upper() == "00"):
        return None              # transparente
    return h[:7].upper()


def _neutral(h: str) -> bool:
    r, g, b = C.hex_to_rgb(h)
    return max(r, g, b) - min(r, g, b) <= 8


def _logos(b: dict, doc: dict) -> dict:
    """{ruta normalizada: logo} de los logotipos de la marca (también los PNG que hacen las aplicaciones)."""
    out = {}
    for lg in b.get("logos") or []:
        p = (lg.get("asset") or {}).get("path", "")
        if p:
            out[os.path.normcase(os.path.abspath(p))] = lg
    return out


def _logo_of(el: dict, doc: dict, b: dict, paths: dict) -> dict | None:
    if el.get("brand") == "logo" and el.get("brand_logo"):
        lg = next((x for x in b.get("logos") or [] if x["id"] == el["brand_logo"]), None)
        if lg:
            return lg
    p = el.get("path") or ""
    if not p and el.get("asset"):
        p = ((doc.get("assets") or {}).get(el["asset"]) or {}).get("path", "")
    return paths.get(os.path.normcase(os.path.abspath(p))) if p else None


def _rect(el: dict) -> tuple[float, float, float, float]:
    return float(el.get("x", 0)), float(el.get("y", 0)), float(el.get("w", 0)), float(el.get("h", 0))


def _under(els: list[dict], idx: int, bg: str) -> str | None:
    """Color de lo que hay debajo del centro del elemento `idx`; None si es una foto (no se sabe)."""
    x, y, w, h = _rect(els[idx])
    cx, cy = x + w / 2, y + h / 2
    for e in reversed(els[:idx]):
        if e.get("hidden"):
            continue
        ex, ey, ew, eh = _rect(e)
        if not (ex <= cx <= ex + ew and ey <= cy <= ey + eh):
            continue
        if e.get("type") == "image" or e.get("asset"):
            return None
        if e.get("type") == "shape" and float(e.get("opacity", 1.0)) >= 0.9:
            f = _hex(e.get("fill"))
            if f:
                return f
    return _hex(bg) or "#FFFFFF"


def _issue(rule: dict, msg: str, page: int, el: dict | None = None, **data) -> dict:
    return {"level": rule["severity"], "code": rule["kind"], "rule": rule["name"], "message": msg, "page": page,
            "element": (el or {}).get("id", ""), "name": (el or {}).get("name") or (el or {}).get("type", ""),
            "fix": rule["kind"] in FIXABLE and el is not None or (rule["kind"] == "colors_only_palette"
                                                                    and data.get("key") == "bg"),
            "data": data}


def _large(doc: dict, el: dict) -> bool:
    size = float(el.get("size", 0))
    pt = size * 72 / G.PRINT_DPI if doc.get("unit") == "mm" else size * 0.75
    return pt >= 18 or (el.get("bold") and pt >= 14)


def check(doc: dict, b: dict, only: list[str] | None = None) -> list[dict]:
    """Incidencias del documento contra la marca: [{level, code, rule, message, page, element, name, fix, data}]."""
    active = {r["kind"]: r for r in rules(b) if r["enabled"] and (only is None or r["kind"] in only)}
    pal = BM.palette(b)
    fams = {f["family"].lower() for f in (b.get("typography") or {}).get("families") or []}
    fams |= {f.lower() for f in BM.fonts_for(b).values() if f}
    lic = {f["family"].lower(): f["license"] for f in (b.get("typography") or {}).get("families") or []}
    paths = _logos(b, doc)
    ppmm = _px_per_mm(doc)
    out: list[dict] = []
    used_fonts: dict[str, int] = {}
    shown: dict[str, str] = {}
    own = _generated(doc)

    r = active.get("stale_brand")
    ref = doc.get("brand") if isinstance(doc.get("brand"), dict) else None
    if r and ref and ref.get("id") == b["id"]:
        parts = BM.stale(ref, b)
        if parts:
            out.append(_issue(r, "Tomó una versión anterior de la marca: han cambiado "
                              + ", ".join(BM.AREAS[p] for p in parts) + ".", -1))

    def color_ok(h: str, tol: float, neutrals: bool) -> bool:
        if neutrals and _neutral(h):
            return True
        return any(C.delta_e(h, p[:7]) <= tol for p in pal)

    for i, els, bg, W, H in _pages(doc):
        r = active.get("colors_only_palette")
        if r and pal:
            tol, neu = float(r["params"]["tolerance_de"]), bool(r["params"]["allow_neutrals"])
            h = _hex(bg)
            if h and not color_ok(h, tol, neu):
                out.append(_issue(r, f"Fondo de la página {i + 1}: {h} no es de la paleta.", i, None, key="bg",
                                  color=h))
        for k, el in enumerate(els):
            if el.get("hidden"):
                continue
            t = el.get("type")
            auto = el.get("id") in own          # solo cuenta lo que el usuario le ponga encima o alrededor
            if r and pal and not auto and t in ("text", "shape"):
                keys = ["color"] if t == "text" else ["fill"] + (["stroke"] if float(el.get("stroke_w", 0)) > 0
                                                                 else [])
                for key in keys:
                    h = _hex(el.get(key))
                    if h and not color_ok(h, tol, neu):
                        out.append(_issue(r, f"{h} no es de la paleta.", i, el, key=key, color=h))
                for n, run in enumerate(el.get("runs") or []):
                    h = _hex(run.get("color"))
                    if h and not color_ok(h, tol, neu):
                        out.append(_issue(r, f"{h} (en parte del texto) no es de la paleta.", i, el,
                                          key=f"runs.{n}", color=h))
            if t == "text" and not auto:
                f = (el.get("font") or "").strip()
                if f:
                    used_fonts[f.lower()] = used_fonts.get(f.lower(), 0) + 1
                    shown.setdefault(f.lower(), f)
                rf = active.get("fonts_only_brand")
                if rf and fams and f and f.lower() not in fams:
                    out.append(_issue(rf, f"La fuente «{f}» no es de la marca.", i, el, font=f))
                rc = active.get("text_contrast")
                under = _under(els, k, bg) if rc else None
                fg = _hex(el.get("color"))
                if rc and under and fg:
                    ratio = C.contrast(fg, under)
                    need = rc["params"]["min_large"] if _large(doc, el) else rc["params"]["min"]
                    if ratio < need:
                        out.append(_issue(rc, f"Contraste {coma(ratio):.1f}:1 sobre {under} (mínimo {coma(need):g}:1).", i, el,
                                          ratio=round(ratio, 2)))
            lg = _logo_of(el, doc, b, paths) if t == "image" or el.get("asset") else None
            if lg:
                name = (lg.get("asset") or {}).get("name") or "el logotipo"
                rb = active.get("logo_background") if not auto else None
                under = _under(els, k, bg) if rb else None
                if rb and under and lg["background"] in ("light", "dark"):
                    dark = C.luminance(under) < 0.35
                    if dark != (lg["background"] == "dark"):
                        out.append(_issue(rb, f"«{name}» es para fondos {BM.BACKGROUNDS[lg['background']].lower()[7:]}"
                                          f" y está sobre {under}.", i, el, background=under))
                rm = active.get("logo_min_size") if not auto else None
                mn = lg.get("min") or {}
                if rm:
                    if ppmm and mn.get("mm") and el["w"] / ppmm < mn["mm"] - 0.05:
                        out.append(_issue(rm, f"«{name}» mide {coma(el['w'] / ppmm):.1f} mm de ancho; el mínimo es "
                                          f"{coma(mn['mm']):g} mm.", i, el))
                    elif not ppmm and mn.get("px") and el["w"] < mn["px"] - 0.5:
                        out.append(_issue(rm, f"«{name}» mide {el['w']:.0f} px de ancho; el mínimo es "
                                          f"{mn['px']} px.", i, el))
                rs = active.get("logo_clear_space")
                cs = lg.get("clear_space") or {}
                if rs and cs.get("value"):
                    x, y, w, h = _rect(el)
                    pad = {"pct": min(w, h) * cs["value"] / 100.0,
                           "mm": cs["value"] * (ppmm or G.SCREEN_DPI / 25.4),
                           "x": h * 0.25 * cs["value"]}.get(cs.get("unit"), 0.0)
                    zx, zy, zw, zh = x - pad, y - pad, w + 2 * pad, h + 2 * pad
                    for e in els:
                        if e is el or e.get("hidden") or auto and e.get("id") in own or e.get("type") not in ("text", "image", "vector") \
                                and not e.get("asset"):
                            continue
                        ex, ey, ew, eh = _rect(e)
                        if ex <= x and ey <= y and ex + ew >= x + w and ey + eh >= y + h:
                            continue          # lo que lo contiene entero es su fondo
                        if ex < zx + zw and zx < ex + ew and ey < zy + zh and zy < ey + eh:
                            out.append(_issue(rs, f"«{e.get('name') or e.get('type')}» invade el área de "
                                              f"protección de «{name}».", i, el, other=e.get("id", "")))
            rg = active.get("margins")
            if rg and ppmm and not auto and (t == "text" or lg):
                m = rg["params"]["mm"] * ppmm
                x, y, w, h = _rect(el)
                if x < m or y < m or x + w > W - m or y + h > H - m:
                    out.append(_issue(rg, f"A menos de {coma(rg['params']['mm']):g} mm del borde.", i, el))
    rl = active.get("font_license")
    if rl:
        for f, n in used_fonts.items():
            if lic.get(f) in ("?", "personal"):
                out.append(_issue(rl, f"«{shown[f]}» ({n} texto{'s' if n != 1 else ''}): licencia "
                                  f"{BM.FONT_LICENSES[lic[f]].lower()}.", -1))
    order = list(LEVELS)
    return sorted(out, key=lambda x: (order.index(x["level"]), x["page"]))


def counts(issues: list[dict]) -> dict:
    out = {k: 0 for k in LEVELS}
    for i in issues:
        out[i["level"]] += 1
    return out


# ------------------------------------------------------------------ corregir (solo cuando se pide)
def fix(doc: dict, issue: dict, b: dict) -> bool:
    """Corrige una incidencia en el documento (en memoria): color → el más parecido de la paleta; fuente → la de
    títulos o la de texto de la marca. True si cambió algo."""
    from brand_core.apply import nearest_color, text_role
    pal = BM.palette(b)
    code, data, page = issue.get("code"), issue.get("data") or {}, issue.get("page", -1)
    if code == "colors_only_palette" and pal:
        if data.get("key") == "bg":
            pg = doc["pages"][page]
            new = nearest_color(pg.get("bg") or "#FFFFFF", pal)
            if new == pg.get("bg"):
                return False
            pg["bg"] = new
            if not is_flow(doc) and doc.get("page", 0) == page:
                doc["bg"] = new
            return True
        el = _real(doc, page, issue.get("element", ""))
        if el is None:
            return False
        key = data.get("key", "")
        if key.startswith("runs."):
            n = int(key.split(".")[1])
            runs = el.get("runs") or []
            if n >= len(runs):
                return False
            runs[n]["color"] = nearest_color(runs[n]["color"], pal)
            return True
        if not el.get(key):
            return False
        new = nearest_color(el[key], pal)
        changed = new != el[key]
        el[key] = new
        return changed
    if code == "fonts_only_brand":
        el = _real(doc, page, issue.get("element", ""))
        f = BM.fonts_for(b)
        if el is None:
            return False
        new = f["title"] if text_role(el) == "title" else f["body"] or f["title"]
        if not new or new == el.get("font"):
            return False
        el["font"] = new
        G.fit_text(el)
        return True
    return False


def save(cfg: str, doc: dict, path: str, b: dict) -> str:
    """Guarda un documento corregido dejando antes su copia: versión con nombre en Flow; en Graphics, copia en
    `marcas\\aplicaciones\\<marca>\\copias`."""
    if is_flow(doc):
        import flow_store as FS
        old = FS.read(path)
        FS.snapshot(cfg, old, label="Antes de corregir la marca")
        return FS.save(cfg, doc, path, version=False)
    import shutil

    from brand_core import applications as BA
    bak = os.path.join(BA.cache_dir(cfg, b), "copias")
    os.makedirs(bak, exist_ok=True)
    shutil.copyfile(path, os.path.join(bak, f"{doc['id']}-{time.strftime('%Y%m%d-%H%M%S')}.json"))
    return G.save(doc, os.path.dirname(path))
