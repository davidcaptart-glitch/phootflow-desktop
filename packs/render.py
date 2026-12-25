"""Pintar un pack: cada pieza en cada medida pasa a ser un **diseño de GRAPHICS** (QtGui, sin ventanas).

`design(pack, pieza, medida, estilo)` → (diseño, info). El diseño es el de siempre de GRAPHICS (se abre, retoca,
exporta y guarda allí); cada elemento que sale de un hueco lleva `el["pack"] = {"piece", "slot"}` para volver a
enlazarlo. La medida que el estilo no dibuja usa las capas de «post»: van en 0..1 de la pieza, así que se estiran a lo
alto sin huecos (probado: `G.reflow` dejaba bandas vacías en la historia y descuadraba el campo). El tamaño de letra va
por el ancho, que es igual en post e historia. `info` = {"fits": {(pieza,
hueco, medida): (ancho, tamaño)} para `engine.long_names`, "notes": avisos de la pieza (foto justa para el cartel)}.

Exportar (`export_all`): PNG o JPG para redes y PDF de imprenta para el cartel (sangrado y marcas de GRAPHICS), con
nombres que dicen qué es cada uno («01_previa_post.png») y nunca pisan nada.
"""
from __future__ import annotations

import copy
import re
import os

import graphics_engine as G
from packs import engine as PE
from packs import kinds as K
from packs import photos as PP
from packs import shapes as SH
from packs import styles as ST

SIZE_WORD = {"post": "post", "story": "historia", "poster": "cartel"}
POSTER_PPI_OK = 150            # por debajo, la foto del cartel se avisa (a un metro, 150 ppp se ve bien)


def page_size(size_id: str) -> tuple[float, float, str]:
    s = PE.SIZES[size_id]
    return s["w"], s["h"], s["unit"]


def _font(st: dict, key: str) -> dict:
    f = st["fonts"].get(key) or st["fonts"]["text"]
    fam = f["family"]
    try:
        from PySide6.QtGui import QFontDatabase
        have = set(QFontDatabase.families())
        if fam not in have:
            fam = next((x for x in f.get("fallback", []) if x in have), fam)
    except Exception:
        pass
    return dict(f, family=fam)


def _measure(font: dict):
    """El ancho real de una línea con esa letra (Qt); sin Qt, la cuenta aproximada del motor."""
    try:
        from PySide6.QtGui import QFont, QFontMetricsF
    except ImportError:
        return PE.text_width

    def m(text: str, size: float) -> float:
        q = QFont(font["family"])
        q.setPixelSize(max(1, int(round(size))))
        q.setBold(bool(font.get("bold")))
        q.setItalic(bool(font.get("italic")))
        return QFontMetricsF(q).horizontalAdvance(text)
    return m


def _fmt(L: dict, value, data: dict | None = None) -> str:
    """El texto de una capa: `format` con «{value}» = lo del hueco y cualquier otro dato del partido («{value} –
    {rival}», «Lo que pasó el {weekday}»); un dato que falta sale vacío."""
    v = "" if value is None else value
    if isinstance(v, list):
        v = "\n".join(str(x) for x in v)
    if v == "":
        return ""
    fields = _Blank({k: x for k, x in (data or {}).items() if isinstance(x, (str, int))})
    fields["value"] = v
    try:
        t = L.get("format", "{value}").format_map(fields)
    except (ValueError, IndexError, KeyError):
        t = L.get("format", "{value}").replace("{value}", str(v))
    t = re.sub(r"\s+[–·-]\s*$", "", t.strip()) if L.get("format") else t
    return t.upper() if L.get("upper") else t


class _Blank(dict):
    """Un campo que la fila no tiene sale vacío (un estilo puede pedir «{minute}» a una lista sin minutos)."""
    def __missing__(self, key):
        return ""


def _items(L: dict, value) -> str:
    """Una lista (alineación, goleadores, puntos, clasificación) como texto de varias líneas."""
    rows = value or []
    out = []
    start = int(L.get("start", 0))                    # una lista en dos columnas: la segunda empieza aquí
    for i, r in enumerate(rows[start: start + int(L.get("max", 30))], start):
        fields = _Blank(r if isinstance(r, dict) else {"value": r})
        if isinstance(r, str):                      # «Vega 12' 58'» → {name} Vega, {minutes} 12' 58'
            m = re.match(r"(.*?)\s+(\d[\d+' ]*'.*)$", r)
            fields.update(name=m.group(1) if m else r, minutes=m.group(2) if m else "")
        if isinstance(r, dict) and "line" in r:      # la primera de cada línea lleva su nombre («Defensa»)
            prev = rows[i - 1].get("line") if i and isinstance(rows[i - 1], dict) else None
            fields["head"] = LINE_NAMES.get(r["line"], str(r["line"]).title()) if r["line"] != prev else ""
        fields["rank"] = i + 1
        item = L.get("item") or ("{label}" if isinstance(r, dict) and "label" in r else
                                 "{team}  {points}" if isinstance(r, dict) else "{value}")
        try:
            out.append(item.format_map(fields).strip())
        except (ValueError, IndexError):
            out.append(str(fields.get("label") or fields.get("value") or ""))
    t = "\n".join(out)
    return t.upper() if L.get("upper") else t


# Reglas del pintor para cualquier estilo:
# - lo más pequeño que se lee en cada medida (fracción del ancho): en el móvil, ≈ 9 pt en un post o una historia;
#   en el cartel A3, 9 pt a 300 ppp;
# - en la historia, lo que tapa Instagram arriba (nombre y barra) y abajo (responder): sin capas propias, el diseño
#   va en la franja que se ve; solo lo que va de arriba abajo (fondo, foto a sangre) ocupa la pieza entera;
# - una capa puede tener otra caja en una medida (`"at": {"story": [x, y, w, h]}`) o ir solo en algunas
#   (`"only": ["story"]`).
MIN_READ = {"post": 0.032, "story": 0.032, "poster": 0.013}
SAFE = {"story": (0.13, 0.82)}
HEADS = 0.12         # sin datos de la foto: el encuadre mira a la parte de arriba


def _alpha(hexc: str, a) -> str:
    return hexc[:7] + f"{int(max(0.0, min(1.0, float(a))) * 255):02X}"


LINE_NAMES = {"porteria": "Portería", "defensa": "Defensa", "medio": "Medio", "ataque": "Ataque", "": ""}


def _text(d, x, y, w, h, text, st, pal, L, size):
    size = max(size, float(L.get("_min", 0)))          # nunca por debajo de lo que se lee en esa medida
    f = _font(st, L.get("font", "text"))
    el = G.base_el("text", x, y, w, h, text=text, font=f["family"], size=round(size, 1), bold=bool(f.get("bold")),
                   italic=bool(f.get("italic")), color=ST.color(pal, L.get("color"), pal["ink"]),
                   align=L.get("align", "left"), line=float(L.get("line", 1.0)), spacing=float(L.get("spacing", 0)),
                   upper=False)
    el["h"] = max(h, G.text_height(el)) if L.get("grow") else h
    return el


AVOID = ("text", "list", "score", "grid", "figure", "crest", "photo")   # el confeti no los pisa


def _on(pack, st, L) -> bool:
    """La capa va con lo encendido: `when` (todos encendidos) y `unless` (ninguno), nombre o lista."""
    when, unless = L.get("when") or [], L.get("unless") or []
    when, unless = [when] if isinstance(when, str) else when, [unless] if isinstance(unless, str) else unless
    return all(PE.shown(pack, st, g) for g in when) and not any(PE.shown(pack, st, g) for g in unless)


def _band(box, top: float, bottom: float) -> list[float]:
    """Una caja del post en la franja que se ve de la historia; lo que va de arriba abajo, entero."""
    x, y, w, h = box
    if y <= 0.001 and y + h >= 0.999:
        return list(box)
    return [x, top + y * (bottom - top), w, h * (bottom - top)]


def design(pack: dict, piece: str, size_id: str, st: dict, cutouts: dict | None = None) -> tuple[dict, dict]:
    """La pieza en esa medida como diseño de GRAPHICS."""
    pal = ST.palette(st, pack.get("data", {}).get("colors") or [], pack.get("club_colors", True))
    own_layers, own = ST.layers(st, piece, size_id)
    safe = SAFE.get(size_id) if not own else None
    own = True                       # las capas van en 0..1: valen tal cual en cualquier medida
    W, H, unit = page_size(size_id)
    if unit == "mm":
        W, H = G.mm_to_px(W), G.mm_to_px(H)
    d = G.new_design(W, H, "px", name=f"{K.piece(pack['kind'], piece)['name']} · {PE.SIZES[size_id]['name']}",
                     bg=pal.get("bg", "#FFFFFF"))
    info = {"fits": {}, "notes": []}
    els = d["elements"]
    slots = pack["pieces"][piece]["slots"]
    def box_of(L):
        at = (L.get("at") or {}).get(size_id)
        b = at or L["box"]
        return _band(b, *safe) if safe and not at else b
    avoid = []                                        # lo que el confeti no pisa
    for L in own_layers:
        if L["type"] in AVOID and not (L.get("slot") and L["slot"] not in slots) and _on(pack, st, L) and \
                not (L.get("only") and size_id not in L["only"]):
            b = box_of(L)
            avoid.append((b[0] * W, b[1] * H, b[2] * W, b[3] * H))
    public = [p for p in (pack.get("data", {}).get("lineup") or []) if isinstance(p, dict) and p.get("public")]
    for i, L in enumerate(own_layers):
        sid = L.get("slot")
        if sid and (sid not in slots or not PE.shown(pack, st, sid)):
            continue
        if not _on(pack, st, L):
            continue                                  # capas que van con un hueco o una opción del estilo
        val = PE.value(pack, piece, sid) if sid else None
        st_slot = slots.get(sid) if sid else None
        if st_slot and st_slot.get("left"):
            continue                                  # «Dejarla así»: hueco limpio
        if L.get("only") and size_id not in L["only"]:
            continue
        at = (L.get("at") or {}).get(size_id)
        box = st_slot["box"] if st_slot and st_slot.get("box") and own else (at or L["box"])
        if safe and not at:
            box = _band(box, *safe)
        L = dict(L, _min=MIN_READ.get(size_id, 0) * W)
        x, y, w, h = box[0] * W, box[1] * H, box[2] * W, box[3] * H
        size = float(L.get("size", 0.05)) * W
        tag = {"pack": {"piece": piece, "slot": sid, "layer": i}} if sid else {"pack": {"piece": piece, "layer": i}}
        t = L["type"]
        new = []
        if t in ("rect", "ellipse", "triangle", "line"):
            new.append(G.base_el("shape", x, y, w, h, shape=t, fill=ST.color(pal, L.get("fill") or L.get("color"),
                                                                             pal["ink"]),
                                 stroke=ST.color(pal, L.get("stroke"), "#00000000"),
                                 stroke_w=float(L.get("stroke_w", 0)) * W, radius=float(L.get("radius", 0)) * W))
            if isinstance(L.get("grad"), dict):         # degradado: {"c1", "a1", "c2", "a2", "angle"}
                g = L["grad"]
                new[-1]["grad"] = {"c1": _alpha(ST.color(pal, g.get("c1"), "#000000"), g.get("a1", 1)),
                                   "c2": _alpha(ST.color(pal, g.get("c2"), "#000000"), g.get("a2", 1)),
                                   "angle": float(g.get("angle", 90))}
        elif t == "rays":
            new += SH.rays(x, y, w, h, L, pal)
        elif t == "dots":
            new += SH.dots(x, y, w, h, L, pal)
        elif t == "confetti":
            new += SH.confetti(x, y, w, h, dict(L, _avoid=avoid), pal)
        elif t == "grid":
            crest = None
            if L.get("crest_cell") and "crest_club" in slots:
                cv = PE.value(pack, piece, "crest_club")

                def crest(cx, cy, cw, ch, out, cv=cv, L=L):
                    out += _crest(cx, cy, cw, ch, cv if isinstance(cv, dict) else {}, st, pal,
                                  dict(L, fill=L.get("crest_fill", "accent"), color=L.get("crest_color", "ink")))
            new += SH.grid(x, y, w, h, val or [], L, pal, st, crest)
        elif t == "figure":
            num = val if sid else L.get("number", "")
            if "pick" in L:              # el dorsal de un jugador del partido que se puede publicar; si no, sin dorsal
                k = int(L["pick"])
                num = public[k]["number"] if -len(public) <= k < len(public) else ""
            new += SH.figure(x, y, w, h, "" if num is None else num, L, pal, st)
        elif t == "text":
            if sid and L.get("text") and not PE.is_hand(pack, piece, sid):
                L = dict(L, format=L.get("format", "{value}").replace("{value}", L["text"]))         # un texto fijo que el estilo dice a su manera («el {weekday}»)
                val = L["text"]
            text = _fmt(L, val if sid else L.get("text", ""), pack.get("data"))
            if not text:
                continue
            if L.get("fit") and "\n" not in text:
                f = _font(st, L.get("font", "text"))
                r = PE.fit(text, w, size, measure=_measure(f))
                info["fits"][(piece, sid, size_id)] = (w, size)
                size = r["size"]
            el = _text(d, x, y, w, h, text, st, pal, L, size)
            if isinstance(L.get("tfx"), dict):          # efecto de texto de GRAPHICS (contorno, sombra…)
                fx = dict(L["tfx"])
                if "color" in fx:
                    fx["color"] = ST.color(pal, fx["color"], fx["color"])
                el["tfx"] = fx
            if L.get("line_colors") and "\n" in text:   # un color por línea («DÍA DE» blanco, «PARTIDO» amarillo)
                lines = text.split("\n")
                cols = [ST.color(pal, c, el["color"]) for c in L["line_colors"]]
                G.set_runs(el, [{"t": ln + ("\n" if k < len(lines) - 1 else ""), "color": cols[min(k, len(cols) - 1)],
                                 "b": el["bold"]} for k, ln in enumerate(lines)])
            new.append(el)
        elif t == "score":
            parts = (val or "").split("-") if isinstance(val, str) and "-" in (val or "") else []
            part = L.get("part", "all")
            text = {"us": parts[0] if parts else "", "them": parts[1] if len(parts) > 1 else "",
                    "sep": "-" if parts else ""}.get(part, val or "")
            if not text:
                continue
            new.append(_text(d, x, y, w, h, text, st, pal, L, size))
        elif t == "list":
            text = _items(L, val)
            if not text:
                continue
            el = _text(d, x, y, w, h, text, st, pal, dict(L, grow=False), size)
            if L.get("us_color") and isinstance(val, list):       # la fila del club propio, destacada
                start = int(L.get("start", 0))
                rows = val[start: start + int(L.get("max", 30))]
                lines = text.split("\n")
                if len(lines) == len(rows) and any(isinstance(r, dict) and r.get("us") for r in rows):
                    us = ST.color(pal, L["us_color"], el["color"])
                    runs = []
                    for k, (ln, r) in enumerate(zip(lines, rows)):
                        tx = ln + ("\n" if k < len(lines) - 1 else "")
                        mine = isinstance(r, dict) and r.get("us")
                        runs.append({"t": tx, "color": us if mine else el["color"], "b": bool(mine) or el["bold"]})
                    G.set_runs(el, runs)
            new.append(el)
            if L.get("rules") and isinstance(val, list):    # raya fina entre una línea del equipo y la siguiente
                start = int(L.get("start", 0))
                rows = val[start: start + int(L.get("max", 30))]
                one = dict(el, text="X")
                two = dict(el, text="X\nX")
                h1 = G.text_height(one)
                step = G.text_height(two) - h1
                rc = ST.color(pal, L["rules"], pal["ink"])
                for k in range(len(rows) - 1):
                    a_, b_ = rows[k], rows[k + 1]
                    if isinstance(a_, dict) and isinstance(b_, dict) and a_.get("line") != b_.get("line"):
                        ry = y + h1 + k * step + step * 0.12
                        new.append(G.base_el("shape", x, ry, w, max(1.0, W * 0.0012), shape="rect", fill=rc,
                                             stroke="#00000000", stroke_w=0, radius=0))
        elif t == "pitch":
            new += _pitch(d, x, y, w, h, val or [], st, pal, L, size)
        elif t == "crest":
            new += _crest(x, y, w, h, val if isinstance(val, dict) else {}, st, pal, L)
        elif t == "photo":
            paths = val if isinstance(val, list) else []
            idx = int(L.get("index", 0))
            path = paths[idx] if idx < len(paths) else ""
            if path and path in pack.get("soft", []):
                info["notes"].append(f"«{os.path.basename(path)}» está algo blanda (nitidez de EVENTS): en "
                                     f"{st.get('name', 'este estilo')} se nota; mejor otra.")
            if L.get("cutout") and path and cutouts and cutouts.get(path):
                cx, cy, cw, ch, cut = _contain(cutouts[path], x, y, w, h, L.get("anchor", "bottom"))
                new.append(G.image_el(d, cut, x=cx, y=cy, w=cw, h=ch))
            else:
                # el encuadre: el recorte inteligente de EVENTS (no parte a nadie); sin datos, la parte de arriba,
                # donde suelen estar las cabezas
                f = PP.focus(pack.get("frames", {}).get(path), w / max(h, 1e-6)) if path else None
                fx, fy = f if f else (float(L.get("fx", 0.5)), float(L.get("fy", HEADS)))
                new.append(G.image_el(d, path, x=x, y=y, w=w, h=h, fx=fx, fy=fy))
            if isinstance(L.get("adj"), dict):           # retoque de la foto del estilo (sepia, contraste…)
                new[-1]["adj"] = {k: float(v) for k, v in L["adj"].items()}
        for el in new:
            el["rot"] = float(L.get("rot", 0))
            el["opacity"] = float(L.get("opacity", 1.0))
            el.update(copy.deepcopy(tag))
            els.append(el)
    G.sync_page(d)
    if size_id == "poster":
        d["unit"], d["dpi"] = "mm", G.PRINT_DPI
        info["notes"] += _poster_photos(d)
    d["pack"] = {"id": pack["id"], "piece": piece, "size": size_id, "style": st["id"]}
    from packs import roundtrip as RT
    r = RT.apply(pack, piece, size_id, d)       # retocada en GRAPHICS: manda lo retocado, con los datos de ahora
    if r is not None:
        info["retouched"] = True
        return r, info
    return d, info


def trimmed(path: str) -> str:
    """El recorte sin el transparente de alrededor (al lado del recorte, `<nombre>.ajustado.png`), para que la figura
    llene su hueco. Si no se puede, el de siempre."""
    out = os.path.splitext(path)[0] + ".ajustado.png"
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(path):
        return out
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGBA")
            box = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
            if not box:
                return path
            im.crop(box).save(out)
        return out
    except OSError:
        return path


def _contain(path: str, x, y, w, h, anchor: str = "bottom"):
    """Una figura recortada entera dentro de su hueco (sin cortarle la cabeza), apoyada abajo o centrada."""
    p = trimmed(path)
    try:
        from PIL import Image
        with Image.open(p) as im:
            iw, ih = im.size
    except OSError:
        return x, y, w, h, path
    s = min(w / iw, h / ih)
    cw, ch = iw * s, ih * s
    cy = y + h - ch if anchor == "bottom" else y + (h - ch) / 2
    return x + (w - cw) / 2, cy, cw, ch, p


def _pitch(d, x, y, w, h, rows, st, pal, L, size) -> list[dict]:
    """El campo con los jugadores: un círculo con el dorsal y el nombre debajo, en su sitio de `formation`."""
    out = []
    if L.get("lines", True):
        lc = ST.color(pal, L.get("line_color"), pal["ink"])
        lw = max(1.0, w * 0.004)
        out.append(G.base_el("shape", x, y, w, h, shape="rect", fill="#00000000", stroke=lc, stroke_w=lw, radius=0))
        out.append(G.base_el("shape", x, y + h / 2 - lw / 2, w, lw, shape="rect", fill=lc, stroke="#00000000",
                             stroke_w=0, radius=0))
        r = w * 0.14
        out.append(G.base_el("shape", x + w / 2 - r, y + h / 2 - r, 2 * r, 2 * r, shape="ellipse", fill="#00000000",
                             stroke=lc, stroke_w=lw, radius=0))
    dot = w * float(L.get("dot", 0.11))
    for p in rows:
        cx, cy = x + p.get("x", 0.5) * w, y + p.get("y", 0.5) * h
        out.append(G.base_el("shape", cx - dot / 2, cy - dot / 2, dot, dot, shape="ellipse",
                             fill=ST.color(pal, L.get("fill"), pal.get("accent", "#F5C518")), stroke="#00000000",
                             stroke_w=0, radius=0))
        num = _text(d, cx - dot / 2, cy - dot * 0.42, dot, dot * 0.84, str(p.get("number", "")), st, pal,
                    dict(L, align="center", color=L.get("number_color", "bg")), dot * 0.55)
        out.append(num)
        lab = str(p.get("label", ""))
        out.append(_text(d, cx - dot * 1.4, cy + dot * 0.55, dot * 2.8, size * 1.3, lab.upper() if L.get("upper")
                         else lab, st, pal, dict(L, align="center"), size))
    return out


def _crest(x, y, w, h, val, st, pal, L) -> list[dict]:
    """El escudo; sin escudo, un círculo con las iniciales («Si no tienes un escudo, salen sus iniciales»).
    El escudo entra entero y con su proporción en cualquier caja y medida: nunca se estira ni se recorta."""
    if val.get("path"):
        try:
            from PIL import Image
            with Image.open(val["path"]) as im:
                a = im.width / max(im.height, 1)
        except Exception:
            a = 1.0
        cw, ch = (w, w / a) if w / max(h, 1e-6) < a else (h * a, h)
        return [G.image_el({"w": w, "h": h}, val["path"], x=x + (w - cw) / 2, y=y + (h - ch) / 2, w=cw, h=ch)]
    s = min(w, h)
    out = [G.base_el("shape", x + (w - s) / 2, y + (h - s) / 2, s, s, shape="ellipse",
                     fill=ST.color(pal, L.get("fill"), pal.get("accent", "#F5C518")), stroke="#00000000", stroke_w=0,
                     radius=0)]
    if val.get("initials"):
        f = _font(st, L.get("font", "display"))
        el = G.base_el("text", x, y, w, s, text=val["initials"], font=f["family"],
                       size=round(s * (0.42 if len(val["initials"]) < 2 else 0.34), 1), bold=bool(f.get("bold")),
                       italic=False, color=ST.color(pal, L.get("color"), pal["ink"]), align="center", line=1.0,
                       spacing=0.0, upper=False)
        el["h"] = G.text_height(el)
        el["y"] = y + (h - el["h"]) / 2
        out.append(el)
    return out


def _poster_photos(d: dict) -> list[str]:
    """Fotos del cartel con menos de `POSTER_PPI_OK` puntos por pulgada a su tamaño (A3)."""
    notes = []
    try:
        from PIL import Image
    except ImportError:
        return notes
    for el in d["elements"]:
        if el["type"] != "image" or not el.get("path") or not os.path.exists(el["path"]):
            continue
        try:
            with Image.open(el["path"]) as im:
                iw, ih = im.size
        except OSError:
            continue
        inches = max(el["w"], el["h"]) / d.get("dpi", G.PRINT_DPI)
        ppi = max(iw, ih) / inches if inches else 999
        if ppi < POSTER_PPI_OK:
            notes.append(f"Una foto justa para A3: llega a {ppi:.0f} puntos por pulgada. A un metro se ve bien; "
                         "de cerca se verá blanda.")
    return notes


# ------------------------------------------------------------------ exportar
def file_name(n: int, piece: str, size_id: str, ext: str) -> str:
    return f"{n:02d}_{piece}_{SIZE_WORD[size_id]}.{ext}"


def _free(path: str) -> str:
    base, ext = os.path.splitext(path)
    i = 2
    while os.path.exists(path):
        path, i = f"{base}-{i}{ext}", i + 1
    return path


def export_all(pack: dict, st: dict, folder: str, sizes: list[str] | None = None, fmt: str = "png",
               bleed_mm: float = 3.0, marks: bool = True, cutouts: dict | None = None, progress=None,
               cancelled=None) -> dict:
    """Todas las piezas encendidas en las medidas pedidas: {"files": [...], "notes": [...]}. Redes en `fmt` (png o
    jpg) a su tamaño; el cartel, PDF de imprenta. Nunca pisa un archivo."""
    os.makedirs(folder, exist_ok=True)
    cache = G.ImageCache()
    sizes = [s for s in (sizes or pack["sizes"]) if s in PE.SIZES]
    pieces = [p["id"] for p in K.kind(pack["kind"])["pieces"] if pack["pieces"][p["id"]]["on"]]
    total, done, out = len(pieces) * len(sizes), 0, {"files": [], "notes": []}
    for n, pid in enumerate(pieces, 1):
        for sz in sizes:
            if cancelled and cancelled():
                return out
            d, info = design(pack, pid, sz, st, cutouts)
            out["notes"] += info["notes"]
            if sz == "poster":
                path = _free(os.path.join(folder, file_name(n, pid, sz, "pdf")))
                G.export_pdf(d, path, cache, bleed_mm=bleed_mm if marks else 0.0, marks=marks)
            else:
                path = _free(os.path.join(folder, file_name(n, pid, sz, "jpg" if fmt == "jpg" else "png")))
                G.export_raster(d, path, cache)
            out["files"].append(path)
            done += 1
            if progress:
                progress(done, total)
    return out
