"""FLOW · texto de maquetación: historias en marcos enlazados y estilos de párrafo y de carácter (sin interfaz).

Historias (`doc["stories"][id]`): el texto completo de un artículo, capítulo o pie largo, con sus tramos de formato
(`runs`, como los de Graphics, pudiendo llevar `cs` = estilo de carácter) y su formato de párrafo (`fmt`, resuelto
desde `pstyle` + `over`). Lo muestran uno o varios marcos de texto, en orden (`frames`, ids de elementos de
cualquier página). Cada marco es un texto normal de Graphics con `story` = id: `reflow` le pone el trozo que le
cabe (medido con el mismo QTextLayout que lo pinta, `G._text_layout`), así lienzo, PDF, SVG y Graphics lo pintan
sin saber nada de historias. Lo que no cabe en el último marco queda «desbordado» (`overflow`): se ve con un + rojo
en el lienzo, sale en el preflight y `autoflow` lo continúa en páginas nuevas, un marco por columna.

Límite que viene del motor de texto de Graphics: un marco tiene una sola fuente y un solo tamaño. El estilo de
párrafo se aplica al marco (o a toda la historia); dentro, los estilos de carácter (negrita, cursiva, color,
tamaño relativo) sí van por tramos. Títulos y destacados: en marcos propios con su estilo.

Estilos (`doc["styles"]["para"]` y `["char"]`): con nombre, `based_on` (hereda lo que no define), y las
modificaciones locales de un texto en `over` (se pueden borrar para volver al estilo). Cambiar un estilo cambia
todos los textos que lo usan (`apply_styles`).
"""
from __future__ import annotations

import copy
import os
import re
import uuid
import zipfile

import flow_model as FM
import graphics_engine as G

PARA_KEYS = ("font", "size", "bold", "italic", "color", "align", "line", "spacing", "upper", "list")
CHAR_KEYS = ("b", "i", "u", "s", "color", "k")
TEXT_EXT = (".txt", ".md", ".markdown", ".docx")


def _sid() -> str:
    return "t" + uuid.uuid4().hex[:10]


# ------------------------------------------------------------------ estilos
def styles(doc: dict) -> dict:
    st = doc.setdefault("styles", {})
    if not isinstance(st, dict):
        st = doc["styles"] = {}
    st.setdefault("para", [])
    st.setdefault("char", [])
    return st


def _pt(doc: dict, pt: float) -> float:
    return round(pt * doc.get("dpi", G.SCREEN_DPI) / 72.0, 1)


def ensure_styles(doc: dict) -> dict:
    """Estilos básicos si el documento no tiene: en documentos de imprenta (mm) en puntos tipográficos; en los de
    pantalla, relativos al tamaño de la página (como los textos de Graphics)."""
    st = styles(doc)
    if st["para"]:
        return st
    if doc.get("unit") == "mm":
        size = {"title": _pt(doc, 28), "subtitle": _pt(doc, 16), "body": _pt(doc, 10), "caption": _pt(doc, 8),
                "quote": _pt(doc, 14)}
        body_align = "justify"
    else:
        m = min(doc["w"], doc["h"])
        size = {"title": round(0.10 * m, 1), "subtitle": round(0.055 * m, 1), "body": round(0.035 * m, 1),
                "caption": round(0.025 * m, 1), "quote": round(0.045 * m, 1)}
        body_align = "left"
    base = {"font": "Segoe UI", "bold": False, "italic": False, "color": "#05070F", "line": 1.3, "spacing": 0.0,
            "upper": False, "list": ""}
    st["para"] = [
        dict(base, id="cuerpo", name="Cuerpo", size=size["body"], align=body_align, based_on=""),
        dict(id="titulo", name="Título", size=size["title"], bold=True, align="left", line=1.1, based_on="cuerpo"),
        dict(id="subtitulo", name="Subtítulo", size=size["subtitle"], align="left", line=1.15, based_on="cuerpo"),
        dict(id="pie", name="Pie de foto", size=size["caption"], italic=True, align="left", based_on="cuerpo"),
        dict(id="cita", name="Cita", size=size["quote"], italic=True, align="center", based_on="cuerpo"),
    ]
    st["char"] = [{"id": "negrita", "name": "Negrita", "b": True},
                  {"id": "cursiva", "name": "Cursiva", "i": True},
                  {"id": "destacado", "name": "Destacado", "b": True, "color": "#F50D8A"}]
    return st


ROLE_STYLE = {"title": "titulo", "subtitle": "subtitulo", "body": "cuerpo"}


def para_style(doc: dict, sid: str) -> dict | None:
    return next((s for s in styles(doc)["para"] if s["id"] == sid), None)


def char_style(doc: dict, sid: str) -> dict | None:
    return next((s for s in styles(doc)["char"] if s["id"] == sid), None)


def resolve_para(doc: dict, sid: str) -> dict:
    """Propiedades del estilo con las heredadas de `based_on` (sin bucles)."""
    chain, seen = [], set()
    s = para_style(doc, sid)
    while s and s["id"] not in seen:
        seen.add(s["id"])
        chain.append(s)
        s = para_style(doc, s.get("based_on") or "")
    out = {}
    for s in reversed(chain):
        out.update({k: s[k] for k in PARA_KEYS if k in s})
    return out


def new_para_style(doc: dict, name: str, based_on: str = "", **props) -> dict:
    s = {"id": "p" + uuid.uuid4().hex[:8], "name": name.strip() or "Estilo", "based_on": based_on}
    s.update({k: v for k, v in props.items() if k in PARA_KEYS})
    styles(doc)["para"].append(s)
    return s


def new_char_style(doc: dict, name: str, **props) -> dict:
    s = {"id": "c" + uuid.uuid4().hex[:8], "name": name.strip() or "Estilo"}
    s.update({k: v for k, v in props.items() if k in CHAR_KEYS})
    styles(doc)["char"].append(s)
    return s


def delete_style(doc: dict, kind: str, sid: str) -> None:
    """Quita un estilo; quien lo usaba se queda con su aspecto actual (sin estilo) y lo que heredaba de él pasa a
    heredar de su base."""
    st = styles(doc)
    gone = next((s for s in st[kind] if s["id"] == sid), None)
    if not gone:
        return
    st[kind] = [s for s in st[kind] if s["id"] != sid]
    if kind == "para":
        for s in st["para"]:
            if s.get("based_on") == sid:
                s["based_on"] = gone.get("based_on", "")
        for t in _text_targets(doc):
            if t.get("pstyle") == sid:
                t.pop("pstyle", None)
                t.pop("over", None)
    else:
        for runs in _all_runs(doc):
            for r in runs:
                if r.get("cs") == sid:
                    r.pop("cs", None)


def _text_targets(doc: dict) -> list[dict]:
    """Textos sueltos (no marcos de historia) e historias: lo que lleva estilo de párrafo."""
    out = [e for pg in doc["pages"] + doc["masters"] for e in pg["elements"]
           if e.get("type") == "text" and not e.get("story")]
    return out + list(doc.get("stories", {}).values())


def _all_runs(doc: dict):
    for t in _text_targets(doc):
        if t.get("runs"):
            yield t["runs"]


def _fmt_of(t: dict) -> dict:
    return t["fmt"] if "fmt" in t else t


def set_para_style(doc: dict, target: dict, sid: str | None, keep_overrides: bool = False) -> None:
    """Asigna (o quita, con None) el estilo de párrafo a un texto suelto o a una historia."""
    if sid:
        target["pstyle"] = sid
        if not keep_overrides:
            target["over"] = {}
    else:
        target.pop("pstyle", None)
        target.pop("over", None)
    apply_styles(doc)


def set_text_prop(doc: dict, target: dict, k: str, v) -> None:
    """Cambiar una propiedad a mano: si el texto tiene estilo, queda como modificación local (`over`)."""
    if target.get("pstyle") and k in PARA_KEYS:
        target.setdefault("over", {})[k] = v
    _fmt_of(target)[k] = v


def clear_overrides(doc: dict, target: dict) -> None:
    target["over"] = {}
    apply_styles(doc)


def apply_styles(doc: dict) -> None:
    """Pone en cada texto e historia lo que dicen sus estilos (+ sus modificaciones locales) y en cada tramo lo de
    su estilo de carácter. Después, `reflow`."""
    if not doc.get("styles"):
        reflow(doc)
        return
    for t in _text_targets(doc):
        if t.get("pstyle") and para_style(doc, t["pstyle"]):
            props = resolve_para(doc, t["pstyle"])
            props.update(t.get("over") or {})
            _fmt_of(t).update(props)
            if "fmt" not in t and t.get("type") == "text":
                t["h"] = max(t["h"], G.text_height(t))
        for r in t.get("runs") or []:
            cs = char_style(doc, r.get("cs", "")) if r.get("cs") else None
            if cs:                      # el tramo lleva exactamente lo de su estilo de carácter
                for k in CHAR_KEYS:
                    r.pop(k, None)
                r.update({k: cs[k] for k in CHAR_KEYS if k in cs})
    reflow(doc)


def apply_char_style(target: dict, a: int, b: int, cs: dict | None) -> None:
    """Estilo de carácter (o ninguno, None) al trozo [a, b) del texto de un texto suelto o una historia."""
    text = target.get("text", "")
    a, b = max(0, min(a, len(text))), max(0, min(b, len(text)))
    if b <= a:
        return
    runs = copy.deepcopy(G.text_runs(target) if target.get("type") == "text" else _story_runs(target))
    out, pos = [], 0
    for r in runs:
        t = r.get("t", "")
        cuts = sorted({0, len(t), max(0, min(len(t), a - pos)), max(0, min(len(t), b - pos))})
        for x0, x1 in zip(cuts, cuts[1:]):
            piece = dict(r, t=t[x0:x1])
            if pos + x0 >= a and pos + x1 <= b:
                for k in CHAR_KEYS:
                    piece.pop(k, None)
                piece.pop("cs", None)
                if cs:
                    piece["cs"] = cs["id"]
                    piece.update({k: cs[k] for k in CHAR_KEYS if k in cs})
            out.append(piece)
        pos += len(t)
    target["runs"] = _merge_runs(out)
    if not any(len(r) > 1 for r in target["runs"]):
        target.pop("runs", None)


def _merge_runs(runs: list[dict]) -> list[dict]:
    out: list[dict] = []
    for r in runs:
        if not r.get("t"):
            continue
        if out and {k: v for k, v in out[-1].items() if k != "t"} == {k: v for k, v in r.items() if k != "t"}:
            out[-1]["t"] += r["t"]
        else:
            out.append(dict(r))
    return out


# ------------------------------------------------------------------ historias
def stories(doc: dict) -> dict:
    return doc.setdefault("stories", {})


def story_of(doc: dict, el: dict) -> dict | None:
    return stories(doc).get(el.get("story") or "")


def _story_runs(s: dict) -> list[dict]:
    runs = s.get("runs") or []
    if runs and "".join(r.get("t", "") for r in runs) == s.get("text", ""):
        return runs
    return [{"t": s.get("text", "")}]


def _frame_index(doc: dict) -> dict:
    return {e["id"]: (i, e) for i, pg in enumerate(doc["pages"]) for e in pg["elements"]}


def new_story(doc: dict, i: int, text: str, x: float, y: float, w: float, h: float, pstyle: str = "cuerpo",
              runs: list | None = None) -> tuple[dict, dict]:
    """Historia nueva con un primer marco en la página i. Devuelve (historia, marco)."""
    ensure_styles(doc)
    s = {"id": _sid(), "text": text, "frames": [], "overflow": False, "fmt": {}, "pstyle": pstyle, "over": {}}
    if runs and "".join(r.get("t", "") for r in runs) == text:
        s["runs"] = runs
    stories(doc)[s["id"]] = s
    fr = _new_frame(doc, i, s, x, y, w, h)
    apply_styles(doc)
    return s, fr


def _new_frame(doc: dict, i: int, s: dict, x, y, w, h) -> dict:
    el = G.base_el("text", x, y, w, h, text="", font="Segoe UI", size=24, bold=False, italic=False,
                   color="#05070F", align="left", line=1.3, spacing=0.0, upper=False)
    el["story"] = s["id"]
    doc["pages"][i]["elements"].append(el)
    s["frames"].append(el["id"])
    return el


def link_frames(doc: dict, ids: list[str]) -> dict:
    """Enlaza marcos de texto en ese orden. Si el primero ya es de una historia, los demás se añaden detrás de su
    último marco; si es un texto suelto, se convierte en historia con su texto. El texto que tuvieran los demás
    (sueltos) se añade al final de la historia, en párrafos aparte: no se pierde nada."""
    idx = _frame_index(doc)
    els = [idx[i][1] for i in ids if i in idx and idx[i][1].get("type") == "text"]
    if len(els) < 2:
        raise ValueError("Elige dos o más marcos de texto")
    first = els[0]
    s = story_of(doc, first)
    if not s:
        s = {"id": _sid(), "text": first.get("text", ""), "frames": [first["id"]], "overflow": False,
             "fmt": {k: first[k] for k in PARA_KEYS if k in first}, "over": dict(first.get("over") or {})}
        if first.get("pstyle"):
            s["pstyle"] = first["pstyle"]
        if first.get("runs"):
            s["runs"] = copy.deepcopy(first["runs"])
        stories(doc)[s["id"]] = s
        for k in ("pstyle", "over", "runs"):
            first.pop(k, None)
        first["story"] = s["id"]
    for e in els[1:]:
        if e["id"] in s["frames"]:
            continue
        other = story_of(doc, e)
        if other:                       # viene de otra historia: deja de mostrarla
            other["frames"].remove(e["id"])
        elif e.get("text", "").strip():
            _append_text(s, e.get("text", ""), G.text_runs(e) if e.get("runs") else None)
        for k in ("pstyle", "over", "runs"):
            e.pop(k, None)
        e["story"] = s["id"]
        s["frames"].append(e["id"])
    _prune(doc)
    apply_styles(doc)
    return s


def link_after(doc: dict, src: str, dst: str) -> dict:
    """Enlaza `dst` justo detrás de `src` (aunque `src` esté en medio de la cadena: se intercala)."""
    s = link_frames(doc, [src, dst])
    if dst in s["frames"] and src in s["frames"]:
        s["frames"].remove(dst)
        s["frames"].insert(s["frames"].index(src) + 1, dst)
    reflow(doc)
    return s


def _append_text(s: dict, text: str, runs: list | None) -> None:
    base = _story_runs(s)
    sep = "\n" if s.get("text") else ""
    s["text"] = s.get("text", "") + sep + text
    if s.get("runs") or runs:
        s["runs"] = _merge_runs(copy.deepcopy(base) + ([{"t": sep}] if sep else []) + (runs or [{"t": text}]))


def unlink_frame(doc: dict, fid: str) -> None:
    """Saca un marco de su historia: queda vacío y suelto; el texto sigue en los demás marcos (o desbordado).
    Si era el único, se queda con todo el texto como texto suelto."""
    idx = _frame_index(doc)
    if fid not in idx:
        return
    el = idx[fid][1]
    s = story_of(doc, el)
    if not s:
        return
    s["frames"].remove(fid)
    el.pop("story", None)
    if not s["frames"]:
        el["text"] = s.get("text", "")
        if s.get("runs"):
            el["runs"] = copy.deepcopy(s["runs"])
        for k in ("pstyle", "over"):
            if s.get(k):
                el[k] = copy.deepcopy(s[k])
        del stories(doc)[s["id"]]
    else:
        el["text"] = ""
        el.pop("runs", None)
    apply_styles(doc)


def set_story_text(doc: dict, s: dict, text: str, runs: list | None = None) -> None:
    s["text"] = text
    if runs and "".join(r.get("t", "") for r in runs) == text:
        s["runs"] = runs
    else:
        s.pop("runs", None)
    reflow(doc)


def _prune(doc: dict) -> None:
    """Marcos borrados fuera de sus historias; una historia sin marcos se borra."""
    idx = _frame_index(doc)
    for sid in list(stories(doc)):
        s = stories(doc)[sid]
        s["frames"] = [f for f in s["frames"] if f in idx and idx[f][1].get("story") == sid]
        if not s["frames"]:
            del stories(doc)[sid]


# ------------------------------------------------------------------ medir y repartir
def _slice_runs(runs: list[dict], a: int, b: int) -> list[dict] | None:
    out, pos = [], 0
    for r in runs:
        t = r.get("t", "")
        x0, x1 = max(a, pos), min(b, pos + len(t))
        if x1 > x0:
            out.append(dict(r, t=t[x0 - pos:x1 - pos]))
        pos += len(t)
    return out if any(len(r) > 1 for r in out) else None


def fit_chars(frame: dict, text: str, runs: list | None = None) -> int:
    """Cuántos caracteres de `text` caben en el marco (líneas enteras, con su formato), medido con el mismo
    maquetado que pinta Graphics. Sin aplicación Qt, una estimación."""
    if not text:
        return 0
    el = dict(frame, text=text)
    el.pop("runs", None)
    if runs:
        el["runs"] = runs
    try:
        from PySide6.QtGui import QGuiApplication
        if QGuiApplication.instance() is None:
            raise RuntimeError
        lays, _ = G._text_layout(el)
    except Exception:
        return _estimate(el, text)
    h = float(frame["h"]) + 0.5
    paras = text.split("\n")
    end, start = 0, 0
    for p, lay in enumerate(lays):
        if p >= len(paras):
            break
        pre = max(0, len(lay.text()) - len(paras[p]))
        for li in range(lay.lineCount()):
            ln = lay.lineAt(li)
            if ln.y() + ln.height() > h:
                return end
            end = start + max(0, min(len(paras[p]), ln.textStart() + ln.textLength() - pre))
        start += len(paras[p]) + 1
        end = min(start, len(text))
    return len(text)


def _estimate(el: dict, text: str) -> int:
    size = float(el.get("size", 24))
    per_line = max(1, int(el["w"] / (size * 0.55)))
    lines = max(0, int(el["h"] // (size * float(el.get("line", 1.15)))))
    n, used = 0, 0
    for para in text.split("\n"):
        need = max(1, -(-len(para) // per_line))
        if used + need > lines:
            return n + max(0, (lines - used)) * per_line
        used += need
        n += len(para) + 1
    return len(text)


# ------------------------------------------------------------------ texto que rodea objetos
WRAP_MODES = {"": "No", "box": "Rodear la caja", "shape": "Rodear la forma"}


def wrap_gap(doc: dict, el: dict) -> float:
    """Separación entre el objeto y el texto (px del documento): la suya o 3 mm / 16 px."""
    if el.get("wrap_gap") is not None:
        return float(el["wrap_gap"])
    return G.mm_to_px(3.0, doc.get("dpi", G.PRINT_DPI)) if doc.get("unit") == "mm" else 16.0


def update_wraps(doc: dict) -> bool:
    """Pone en cada texto de una página (`wrap_ex`) los objetos de esa página que el texto debe rodear: fotos,
    formas y lo que tenga `wrap` (de su maestra también). Elipses y marcos redondos por su forma con «shape».
    Devuelve si algo cambió."""
    changed = False
    for i, pg in enumerate(doc["pages"]):
        m = FM.master(doc, pg.get("master"))
        wrappers = [e for e in (m["elements"] if m else []) + pg["elements"]
                    if e.get("wrap") and not e.get("hidden") and e.get("type") != "text"]
        for t in pg["elements"]:
            if t.get("type") != "text":
                continue
            ex = []
            if wrappers and abs(t.get("rot", 0.0)) < 0.01:
                for w in wrappers:
                    g = wrap_gap(doc, w)
                    b = G.bbox(w)
                    x0, y0, x1, y1 = b[0] - g - t["x"], b[1] - g - t["y"], b[2] + g - t["x"], b[3] + g - t["y"]
                    if x1 <= 0 or y1 <= 0 or x0 >= t["w"] or y0 >= t["h"]:
                        continue
                    round_ = w.get("wrap") == "shape" and abs(w.get("rot", 0.0)) < 0.01 and (
                        w.get("shape") == "ellipse" or float(w.get("radius", 0)) >= min(w["w"], w["h"]) / 2 - 0.5)
                    ex.append([round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2), 1 if round_ else 0])
            if ex != (t.get("wrap_ex") or []):
                changed = True
                if ex:
                    t["wrap_ex"] = ex
                else:
                    t.pop("wrap_ex", None)
                if not t.get("story"):     # un texto suelto crece para que quepa lo que el objeto empuja
                    t["h"] = max(t["h"], G.text_height(t))
    return changed


def has_wraps(doc: dict) -> bool:
    return any(e.get("wrap") or e.get("wrap_ex") for pg in doc["pages"] + doc["masters"] for e in pg["elements"])


def reflow(doc: dict) -> None:
    """Reparte el texto de cada historia por sus marcos, en orden. Marca `overflow` si sobra."""
    if has_wraps(doc):
        update_wraps(doc)
    if not doc.get("stories"):
        return
    _prune(doc)
    idx = _frame_index(doc)
    import flow_notes as FN
    placed: dict[str, list[str]] = {}       # notas al pie de cada marco (solo si alguna historia tiene)
    for s in stories(doc).values():
        text = s.get("text", "")
        runs = _story_runs(s)
        rich = any(len(r) > 1 for r in runs)
        pos = 0
        for fid in s["frames"]:
            fr = idx[fid][1]
            fr.update({k: v for k, v in s.get("fmt", {}).items() if k in PARA_KEYS})
            rest = text[pos:]
            if pos and rest.startswith("\n"):          # el salto de párrafo entre marcos no deja hueco arriba
                pos += 1
                rest = rest[1:]
            # se maqueta solo un trozo algo mayor que lo que cabe (estimado), no todo lo que queda: con textos
            # largos medir el resto entero en cada marco hacía el reparto cuadrático
            limit = max(1500, 3 * _estimate(dict(fr, text=rest), rest))
            while True:
                chunk = rest[:limit]
                sub = _slice_runs(runs, pos, pos + len(chunk)) if rich else None
                n = fit_chars(fr, chunk, sub)
                if len(chunk) >= len(rest) or n < len(chunk) - 400:
                    break
                limit *= 3
            if s.get("notes"):
                def _fit(frame, k_max, rest=rest, pos=pos):
                    return fit_chars(frame, rest[:k_max], _slice_runs(runs, pos, pos + k_max) if rich else None)
                n, placed[fid] = FN.fit(s, fr, rest, runs, pos, n, _fit)
            fr["text"] = rest[:n]
            part = _slice_runs(runs, pos, pos + n) if rich else None
            if part:
                fr["runs"] = part
            else:
                fr.pop("runs", None)
            pos += n
        s["overflow"] = bool(text[pos:].strip())
        s["shown"] = pos
    if placed or any(e.get("fn_of") for pg in doc["pages"] for e in pg["elements"]):
        FN.place(doc, placed)


def overflowing(doc: dict) -> list[dict]:
    return [s for s in stories(doc).values() if s.get("overflow")]


def _column_boxes(doc: dict, i: int) -> list[tuple[float, float, float, float]]:
    w, h = FM.page_size(doc, doc["pages"][i])
    mt, mr, mb, ml = FM.margins(doc, i)
    cols = FM.column_guides(doc, i)
    if not cols:
        return [(ml, mt, w - ml - mr, h - mt - mb)]
    return [(x0, mt, x1 - x0, h - mt - mb) for x0, x1 in cols]


def autoflow(doc: dict, sid: str, max_pages: int = 400) -> int:
    """Continúa la historia desbordada en páginas nuevas detrás de la de su último marco (misma maestra), con un
    marco por columna dentro de los márgenes, hasta que quepa todo. Devuelve cuántas páginas añadió."""
    s = stories(doc).get(sid)
    if not s:
        return 0
    reflow(doc)
    added, per_page = 0, 0
    while s.get("overflow") and added < max_pages:
        idx = _frame_index(doc)
        last_page = idx[s["frames"][-1]][0]
        before = s.get("shown", 0)
        left = len(s.get("text", "")) - before
        # tras la primera página nueva se sabe cuánto cabe en una: se añaden de golpe casi todas las que faltan
        k = max(1, min(max_pages - added, int(0.92 * left / per_page))) if per_page else 1
        for n in range(k):
            j = FM.add_page(doc, last_page + 1 + n, doc["pages"][last_page].get("master"))
            for x, y, w, h in _column_boxes(doc, j):
                _new_frame(doc, j, s, x, y, w, h)
        added += k
        reflow(doc)
        if s.get("shown", 0) <= before:            # no entra ni una línea: no seguir añadiendo páginas
            break
        per_page = (s["shown"] - before) / k
    return added


def place_story(doc: dict, i: int, text: str, runs: list | None = None, pstyle: str = "cuerpo",
                flow: bool = True) -> dict:
    """Coloca un texto largo en la página i (un marco por columna, enlazados) y, si `flow`, sigue en páginas
    nuevas hasta que quepa."""
    boxes = _column_boxes(doc, i)
    s, _ = new_story(doc, i, text, *boxes[0], pstyle=pstyle, runs=runs)
    for b in boxes[1:]:
        _new_frame(doc, i, s, *b)
    apply_styles(doc)
    if flow:
        autoflow(doc, s["id"])
    return s


# ------------------------------------------------------------------ importar texto
def read_text_file(path: str) -> tuple[str, list | None]:
    """Texto de .txt, .md o .docx (Word: párrafos, negrita y cursiva; sin tablas ni imágenes). Markdown: quita
    las marcas de título y convierte **negrita** y *cursiva* en tramos."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return _read_docx(path)
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if ext in (".md", ".markdown"):
        return _markdown(text)
    return text.strip("\n"), None


def _markdown(text: str) -> tuple[str, list | None]:
    lines = [re.sub(r"^\s{0,3}(#{1,6}\s+|>\s?|[-*+]\s+(?=\S))", "", ln) for ln in text.split("\n")]
    text = "\n".join(lines).strip("\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    runs, pos = [], 0
    for m in re.finditer(r"\*\*(.+?)\*\*|__(.+?)__|\*(?!\s)(.+?)\*|_(?!\s)(.+?)_", text):
        if m.start() > pos:
            runs.append({"t": text[pos:m.start()]})
        if m.group(1) or m.group(2):
            runs.append({"t": m.group(1) or m.group(2), "b": True})
        else:
            runs.append({"t": m.group(3) or m.group(4), "i": True})
        pos = m.end()
    runs.append({"t": text[pos:]})
    runs = _merge_runs(runs)
    plain = "".join(r["t"] for r in runs)
    return plain, (runs if any(len(r) > 1 for r in runs) else None)


def _read_docx(path: str) -> tuple[str, list | None]:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    runs = []
    paras = re.findall(r"<w:p[ >].*?</w:p>|<w:p/>", xml, re.S)
    for n, p in enumerate(paras):
        if n:
            runs.append({"t": "\n"})
        for r in re.findall(r"<w:r[ >].*?</w:r>", p, re.S):
            props = re.search(r"<w:rPr>(.*?)</w:rPr>", r, re.S)
            pr = props.group(1) if props else ""
            t = "".join(re.findall(r"<w:t(?: [^>]*)?>(.*?)</w:t>", r, re.S))
            t += "\t" * len(re.findall(r"<w:tab/>", r)) + "\n" * len(re.findall(r"<w:br/>", r))
            if not t:
                continue
            t = (t.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'")
                 .replace("&amp;", "&"))
            run = {"t": t}
            if re.search(r"<w:b(?: w:val=\"(?:1|true|on)\")?/>", pr):
                run["b"] = True
            if re.search(r"<w:i(?: w:val=\"(?:1|true|on)\")?/>", pr):
                run["i"] = True
            runs.append(run)
    runs = _merge_runs(runs)
    text = "".join(r["t"] for r in runs).strip("\n")
    if not text:
        return "", None
    lead = len("".join(r["t"] for r in runs)) - len("".join(r["t"] for r in runs).lstrip("\n"))
    runs = _slice_runs(runs, lead, lead + len(text)) or None
    return text, runs
