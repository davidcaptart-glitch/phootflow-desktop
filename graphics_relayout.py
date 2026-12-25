"""Recolocar de verdad un diseño de GRAPHICS en otro formato (D-433, pieza 2). Sin ventanas.

«Cambiar tamaño mágico» (`G.reflow`) deja cada cosa pegada a su borde; esto, además, sabe qué es cada cosa y la
pone donde toca en el formato nuevo: el fondo llena, la persona va grande y en el suelo (a la derecha en apaisado),
el título arriba de lado a lado, el escudo o logo en su esquina, la fecha y el lugar abajo y el patrocinador en la
esquina de abajo. En vertical usa las medidas aprobadas para las historias (`team_series.TALL`, 1080 × 1920).

Solo cambia sitio y tamaño (D-426): `relayout` devuelve la geometría de cada elemento (`graphics_versions.GEO_KEYS`)
y `check` comprueba con `graphics_versions.only_geometry` que nada más ha cambiado.

Papel de cada elemento (`roles`): el que tenga escrito (`el["role"]` o el de la serie de carteles), si no se deduce
por su tipo, tamaño y sitio. Nada se guarda en el diseño: la deducción solo vale para colocar.
"""
from __future__ import annotations

import copy

ROLES = ("bg", "person", "title", "info", "logo", "badge", "sponsor", "free")
SERIES_ROLES = {"bg": "bg", "team": "person", "word": "title", "sub": "info", "crest": "logo", "tag": "badge",
                "year": "badge"}
LAYOUTS = ("auto", "center", "right")          # «Probar otra colocación»: persona centrada o a la derecha

# vertical, en px de 1080 × 1920 (lo aprobado para las historias)
T_LOGO = (55, 95, 245)
T_BADGE = (40, 150, 300)                       # margen derecho, arriba, ancho
T_TITLE_TOP, T_TITLE_W, T_TITLE_CAP = 415, 1005, 500
T_PERSON_W, T_PERSON_H, T_FEET = 988, 1050, 205
T_MARGIN = 55
T_TITLE_SHARE = 0.22                           # el título no pasa de esto del alto: deja sitio a la persona


def _area(e):
    return max(0.0, e.get("w", 0)) * max(0.0, e.get("h", 0))


def roles(d: dict) -> dict:
    """{id: papel} de los elementos de la página activa."""
    W, H = d["w"], d["h"]
    els = [e for e in d.get("elements") or [] if e.get("id")]
    out = {}
    for e in els:
        r = e.get("role") or SERIES_ROLES.get((e.get("champ") or {}).get("role"))
        if r in ROLES:
            out[e["id"]] = r
    for e in els:
        if e["id"] in out:
            continue
        full = e["x"] <= W * 0.02 and e["y"] <= H * 0.02 and e["x"] + e["w"] >= W * 0.98 and \
            e["y"] + e["h"] >= H * 0.98
        if full and e.get("type") in ("image", "shape", "vector"):
            out[e["id"]] = "bg"
    texts = [e for e in els if e["id"] not in out and e.get("type") == "text" and (e.get("text") or "").strip()]
    if texts and "title" not in out.values():
        t = max(texts, key=lambda e: float(e.get("size") or 0))
        out[t["id"]] = "title"
    named = [e for e in els if e["id"] not in out and "persona" in (e.get("name") or "").lower()]
    pics = named or [e for e in els if e["id"] not in out and e.get("type") in ("image", "shape", "vector")
                     and _area(e) > W * H * 0.08]
    if pics and "person" not in out.values():
        out[max(pics, key=_area)["id"]] = "person"
    for e in els:
        if e["id"] in out:
            continue
        cx, cy = e["x"] + e["w"] / 2, e["y"] + e["h"] / 2
        small = _area(e) < W * H * 0.06
        if e.get("type") == "text":
            out[e["id"]] = "info" if cy > H * 0.5 else ("badge" if small and cx > W / 2 else "info")
        elif small and cy < H * 0.3:
            out[e["id"]] = "logo" if cx < W / 2 else "badge"
        elif small and cy > H * 0.7:
            out[e["id"]] = "sponsor"
        else:
            out[e["id"]] = "free"
    return out


ROLE_WORDS = {"bg": "el fondo", "person": "la persona", "title": "el título", "info": "un texto de abajo",
              "logo": "un logo", "badge": "una etiqueta", "sponsor": "un patrocinador", "free": "algo suelto"}


def doubts(d: dict) -> list[dict]:
    """Los papeles que solo se adivinan (D-433: aceptar la vista previa es confirmarlos; de los dudosos se avisa y se
    pueden cambiar): la persona elegida solo por su tamaño y lo que se queda «suelto». [{id, label, role, why}]."""
    import graphics_versions as GV
    rl = roles(d)
    out = []
    for e in d.get("elements") or []:
        i = e.get("id")
        if not i or i not in rl or e.get("role") or (e.get("champ") or {}).get("role"):
            continue
        r = rl[i]
        if r == "person" and "persona" not in (e.get("name") or "").lower():
            why = "Lo trato como la persona porque es lo más grande."
        elif r == "free":
            why = "No sé qué es: lo dejo donde está, a la misma escala."
        else:
            continue
        out.append({"id": i, "label": GV.label(e), "role": r, "why": why})
    return out


def set_role(d: dict, eid: str, role: str) -> None:
    """El papel elegido por la persona se guarda en el elemento (`role`) y manda sobre lo adivinado."""
    import graphics_versions as GV
    if role not in ROLES:
        raise ValueError(role)
    for e in GV._elements(d):
        if e.get("id") == eid:
            e["role"] = role


# ------------------------------------------------------------------ medir y encajar

def _ink(e):
    """(izq, arriba, der, abajo) de lo que se ve; un texto por sus letras."""
    if e.get("type") == "text":
        import graphics_engine as G
        r = G.text_outline(e).boundingRect()
        if r.width() > 0:
            return e["x"] + r.left(), e["y"] + r.top(), e["x"] + r.right(), e["y"] + r.bottom()
    return e["x"], e["y"], e["x"] + e["w"], e["y"] + e["h"]


def _scale(e, k):
    """Escala un elemento sobre su esquina (texto: letra y caja a la vez, así no cambian sus líneas)."""
    import graphics_engine as G
    e["w"] *= k
    for key in ("size", "size_max", "fit_h", "stroke_w", "radius", "outline_w"):
        if isinstance(e.get(key), (int, float)):
            e[key] *= k
    if e.get("type") == "text":
        e["h"] = G.text_height(e)
        if e.get("fit_h"):
            e["fit_h"] = max(e["fit_h"], e["h"] + 0.5)
    else:
        e["h"] *= k


def _fit(e, w, h):
    """Lo más grande que cabe en w × h sin deformar."""
    x0, y0, x1, y1 = _ink(e)
    _scale(e, min(w / max(1e-6, x1 - x0), h / max(1e-6, y1 - y0)))


def _put(e, left=None, top=None, right=None, bottom=None, cx=None):
    """Mueve lo que se ve de `e` a ese sitio."""
    x0, y0, x1, y1 = _ink(e)
    if left is not None:
        e["x"] += left - x0
    elif right is not None:
        e["x"] += right - x1
    elif cx is not None:
        e["x"] += cx - (x0 + x1) / 2
    if top is not None:
        e["y"] += top - y0
    elif bottom is not None:
        e["y"] += bottom - y1


def _cover(e, W, H):
    """El fondo llena la página: una forma se estira; una foto, sin deformar, recortada por los lados."""
    if e.get("type") == "image":
        k = max(W / max(1e-6, e["w"]), H / max(1e-6, e["h"]))
        e["w"], e["h"] = e["w"] * k, e["h"] * k
        e["x"], e["y"] = (W - e["w"]) / 2, (H - e["h"]) / 2
    else:
        e.update(x=0.0, y=0.0, w=float(W), h=float(H))


# ------------------------------------------------------------------ colocar

def relayout(d: dict, W: float, H: float, layout: str = "auto") -> dict:
    """{id: geometría} de cada elemento de todas las páginas en W × H. `d` no cambia."""
    import graphics_engine as G
    import graphics_versions as GV
    G.sync_page(d)
    out = {}
    for n in range(len(d["pages"])):
        c = copy.deepcopy(d)
        c.pop("versions", None)
        G.set_page(c, n)
        pairs = _riders(c)
        before = {e["id"]: copy.deepcopy(e) for e in c["elements"] if e.get("id")}
        _layout_page(c, float(W), float(H), layout)
        _ride(c, pairs, before)
        out.update({e["id"]: GV.geometry(e) for e in c["elements"] if e.get("id")})
    return out


def _riders(d: dict) -> dict:
    """Textos encima de una forma (la etiqueta «26/27» = rectángulo + texto, un botón…): {id del texto: id de la
    forma}. Van juntos: el texto sigue a su forma, a su escala."""
    els = [e for e in d.get("elements") or [] if e.get("id")]
    out = {}
    for t in els:
        if t.get("type") != "text":
            continue
        cx, cy = t["x"] + t["w"] / 2, t["y"] + t["h"] / 2
        under = [e for e in els[:els.index(t)] if e.get("type") in ("shape", "vector")
                 and e["x"] <= cx <= e["x"] + e["w"] and e["y"] <= cy <= e["y"] + e["h"]
                 and e["w"] * e["h"] <= t["w"] * t["h"] * 4 and e["w"] * e["h"] < d["w"] * d["h"] * 0.25]
        if under:
            out[t["id"]] = min(under, key=lambda e: e["w"] * e["h"])["id"]
    # el texto detrás de la persona (graphics_subject): foto, texto y persona son un conjunto; el texto sigue a la
    # foto, a su escala, para que en cada versión siga cruzando por detrás de la persona y no quede suelto
    by = {e["id"]: e for e in els}
    for f in els:
        ph = by.get(f.get("front_of") or "")
        if not ph:
            continue
        lo, hi = els.index(ph), els.index(f)
        for t in els[lo + 1:hi]:
            if t.get("type") == "text" and t["x"] < ph["x"] + ph["w"] and ph["x"] < t["x"] + t["w"] \
                    and t["y"] < ph["y"] + ph["h"] and ph["y"] < t["y"] + t["h"]:
                out[t["id"]] = ph["id"]
    return out


def _ride(d: dict, pairs: dict, before: dict) -> None:
    by = {e["id"]: e for e in d["elements"] if e.get("id")}
    for tid, sid in pairs.items():
        t, sh, t0, s0 = by.get(tid), by.get(sid), before.get(tid), before.get(sid)
        if not (t and sh and t0 and s0) or not s0["w"]:
            continue
        k = sh["w"] / s0["w"]
        t.update(x=sh["x"] + (t0["x"] - s0["x"]) * k, y=sh["y"] + (t0["y"] - s0["y"]) * k,
                 w=t0["w"] * k, h=t0["h"] * k, rot=sh.get("rot", 0.0) if sh.get("type") != "image" else t0.get("rot", 0.0))
        for key in ("size", "size_max", "fit_h", "stroke_w", "outline_w"):
            if isinstance(t0.get(key), (int, float)):
                t[key] = t0[key] * k
        if sh.get("type") == "image":           # el de detrás de la persona: dentro de la página
            t["x"] = min(max(t["x"], 0.0), max(0.0, d["w"] - t["w"]))
            t["y"] = min(max(t["y"], 0.0), max(0.0, d["h"] - t["h"]))


def placer(layout: str = "auto"):
    """Para `graphics_versions.add`/`update`."""
    return lambda d, w, h: relayout(d, w, h, layout)


def _layout_page(c: dict, W: float, H: float, layout: str) -> None:
    import graphics_engine as G
    w0, h0 = c["w"], c["h"]
    rl = roles(c)
    els = {e["id"]: e for e in c["elements"] if e.get("id")}
    free = copy.deepcopy(c)                     # lo que no tiene papel, como el «tamaño mágico»
    G.reflow(free, W, H)
    fr = {e["id"]: e for e in free["elements"] if e.get("id")}
    for i, r in rl.items():
        if r == "free" and i in fr:
            els[i].update({k: fr[i][k] for k in ("x", "y", "w", "h", "size", "size_max", "fit_h") if k in fr[i]})
    c["w"], c["h"] = W, H
    def of(r):
        return [els[i] for i, x in rl.items() if x == r]
    for e in of("bg"):
        _cover(e, W, H)
    k = min(W / w0, H / h0)                    # lo que no tiene sitio propio crece como la página
    # solo en la serie de carteles la palabra va detrás del equipo (la tapa a medias); en un diseño cualquiera la
    # persona no tapa el título
    of.behind = any((e.get("champ") or {}).get("role") == "word" for e in c["elements"])
    if W / H >= 1.2:
        _wide(W, H, of, layout, k)
    else:
        _tall(W, H, of, layout, k)


def _tall(W, H, of, layout, k):
    u = W / 1080.0
    f = min(1.0, (H / u / 1920.0) ** 0.5)
    v = u * f                                   # lo de arriba, como en las historias
    hv = H / 1920.0
    for e in of("logo")[:1]:
        _fit(e, T_LOGO[2] * v, T_LOGO[2] * v)
        _put(e, left=T_LOGO[0] * u, top=T_LOGO[1] * v)
    for j, e in enumerate(of("badge")):
        _fit(e, T_BADGE[2] * v, T_BADGE[2] * v * 0.45)
        _put(e, right=W - T_BADGE[0] * u, top=T_BADGE[1] * v + j * T_BADGE[2] * v * 0.5)
    top = T_TITLE_TOP * v
    tb = top
    for e in of("title")[:1]:
        _fit(e, T_TITLE_W * u, min(T_TITLE_CAP * v, T_TITLE_SHARE * H))
        _put(e, cx=W / 2, top=top)
        tb = _ink(e)[3]
    bottom = H - T_MARGIN * hv
    infos = sorted(of("info"), key=lambda e: e["y"], reverse=True)
    for e in infos:                             # la fecha y el lugar, abajo a la izquierda, de abajo arriba
        _scale(e, k)
        x0, y0, x1, y1 = _ink(e)
        if x1 - x0 > W - 2 * T_MARGIN * u:
            _fit(e, W - 2 * T_MARGIN * u, y1 - y0)
        _put(e, left=T_MARGIN * u, bottom=bottom)
        bottom = _ink(e)[1] - 12 * hv
    for e in of("sponsor"):
        _fit(e, 200 * u, 110 * hv)
        _put(e, right=W - T_MARGIN * u, bottom=H - T_MARGIN * hv)
    for e in of("person")[:1]:
        feet = H - T_FEET * hv
        room = feet - ((top + (tb - top) * 0.5) if getattr(of, "behind", False) else tb + 20 * hv)
        side = layout == "right"
        _fit(e, (T_PERSON_W * u) * (0.7 if side else 1.0), min(T_PERSON_H * v, room))
        if side:
            _put(e, right=W - T_MARGIN * u, bottom=feet)
        else:
            _put(e, cx=W / 2, bottom=feet)


def _wide(W, H, of, layout, k):
    m = min(W, H) * 0.05
    center = layout == "center"
    for e in of("logo")[:1]:
        _fit(e, H * 0.16, H * 0.16)
        _put(e, left=m, top=m)
    for e in of("badge"):
        _fit(e, H * 0.22, H * 0.1)
        _put(e, right=W - m, top=m)
    tb = H * 0.22
    for e in of("title")[:1]:
        if center:
            _fit(e, W * 0.9, H * 0.3)
            _put(e, cx=W / 2, top=H * 0.18)
        else:
            _fit(e, W * 0.56, H * 0.42)
            _put(e, left=m * 1.5, top=H * 0.24)
        tb = _ink(e)[3]
    y = tb + H * 0.04
    for e in sorted(of("info"), key=lambda e: e["y"]):
        _scale(e, k)
        x0, y0, x1, y1 = _ink(e)
        if x1 - x0 > W * 0.5:
            _fit(e, W * 0.5, y1 - y0)
        if center:                              # abajo a la izquierda, sin quedar bajo los pies
            pass
        else:
            _put(e, left=m * 1.5, top=y)
            y = _ink(e)[3] + H * 0.02
    if center:
        bottom = H - m
        for e in sorted(of("info"), key=lambda e: e["y"], reverse=True):
            _put(e, left=m * 1.5, bottom=bottom)
            bottom = _ink(e)[1] - H * 0.015
    for e in of("sponsor"):
        _fit(e, W * 0.12, H * 0.1)
        _put(e, left=m, bottom=H - m) if not center else _put(e, right=W - m, bottom=H - m)
    for e in of("person")[:1]:
        if center:
            _fit(e, W * 0.4, H * 0.985 - tb - H * 0.03)
            _put(e, cx=W / 2, bottom=H * 0.985)
        else:
            _fit(e, W * 0.42, H * 0.9)
            _put(e, right=W - m * 1.5, bottom=H * 0.985)


def check(d: dict, W: float, H: float, layout: str = "auto") -> list[dict]:
    """D-426: lo que cambiaría que no es sitio ni tamaño (vacío = bien)."""
    import graphics_versions as GV
    before = GV.view(d, GV.MAIN)
    after = copy.deepcopy(before)
    places = relayout(d, W, H, layout)
    for pg in after["pages"]:
        for e in pg["elements"]:
            if e.get("id") in places:
                e.update(places[e["id"]])
    return GV.only_geometry(before, after)


def describe(d: dict, W: float, H: float, layout: str = "auto") -> list[tuple[str, str]]:
    """«Lo que he cambiado para que quepa» (lámina, hoja 2): [(qué, cómo)]."""
    rl = roles(d)
    wide = W / H >= 1.2
    side = layout == "right" or (wide and layout != "center")
    words = {"person": ("La persona", "a la derecha y más grande" if side else "en el centro, grande y en el suelo"),
             "title": ("El título", "ocupa algo más de la mitad del ancho" if wide and side else
                       "arriba, de lado a lado"),
             "info": ("Fecha y lugar", "debajo del título" if wide and side else "abajo"),
             "logo": ("El escudo", "arriba a la izquierda"),
             "badge": ("La etiqueta", "arriba a la derecha"),
             "sponsor": ("El patrocinador", "en la esquina de abajo"),
             "bg": ("El fondo", "llena la página")}
    seen, out = set(), []
    for r in ("person", "title", "info", "logo", "badge", "sponsor", "bg"):
        if r in rl.values() and r not in seen:
            seen.add(r)
            out.append(words[r])
    return out
