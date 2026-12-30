"""DXF de la capa técnica de VECTOR (pieza 6 de D-216; maqueta aprobada VTec4), sin ventanas.

El motor es `sketch2d.dxf` (leer y escribir, unidades, límites); aquí solo lo que hace falta para VECTOR:

- **Abrir**: `units_options(hint)` = lo que se pregunta cuando el DXF no dice sus unidades (con el tamaño que saldría con
  cada una; **ninguna marcada**), `remembered`/`remember` = «Recordar para los archivos de esta carpeta»,
  `build_document(sk, rep, nombre)` = un documento nuevo con una **capa técnica por capa del DXF** (las coordenadas del
  DXF se conservan: el cero de la capa es el del archivo) y `report_blocks(sk, rep)` = el informe en tres bloques
  (traído exacto, aproximado, no se ha podido traer).
- **Guardar**: `drawing_sketch(doc)` junta las capas técnicas en un croquis (cada una en su capa del DXF),
  `save_preview` = lo que pasará antes de guardar y `save(doc, ruta)` = `sketch2d.dxf.write`.

DWG (D-531): se abre igual que el DXF, con `sketch2d.dwg` (`reader`); escribirlo, todavía no. Nada de aquí toca el archivo de partida."""
from __future__ import annotations

import json
import os

from settings_link import tr
from sketch2d import dxf as DX
from sketch2d import geom as GE
from sketch2d import model as SM
from sketch2d import vector_bridge as VB

import vector_model as VM
import vector_technical as VTE

UNITS_ASKED = ("mm", "cm", "m", "in")          # las de la maqueta aprobada
UNIT_NAMES = {"mm": "Milímetros", "cm": "Centímetros", "m": "Metros", "in": "Pulgadas", "ft": "Pies"}
UNIT_WORDS = {"mm": "mm", "cm": "cm", "m": "m", "in": "pulgadas", "ft": "pies"}
MARGIN_MM = 10.0                                # aire alrededor del dibujo en la mesa nueva
CHORD_MM = 0.01
REMEMBER_FILE = "dxf_unidades.json"
SKIP_NAMES = {"MTEXT": "Textos (MTEXT)", "TEXT": "Textos (TEXT)", "HATCH": "Sombreado (HATCH)", "3D": "Objeto en 3D",
              "3DFACE": "Objeto en 3D", "3DSOLID": "Objeto en 3D", "SOLID": "Relleno (SOLID)", "IMAGE": "Imagen",
              "LEADER": "Flecha de cota (LEADER)", "MLEADER": "Flecha de cota (MLEADER)", "REGION": "Región",
              "INSERT": "Bloque", "Números no válidos": "Números que no valen (vacíos, «nan» o texto)",
              "SPLINE (solo puntos de paso)": "Curvas libres solo con puntos de paso",
              "ATTRIB": "Textos de bloque (ATTRIB)", "ATTDEF": "Textos de bloque (ATTDEF)",
              "MULTILEADER": "Flecha de cota (MULTILEADER)", "ACAD_TABLE": "Tabla", "WIPEOUT": "Tapado (WIPEOUT)",
              "TOLERANCE": "Tolerancia geométrica", "XLINE": "Línea sin fin (XLINE)", "RAY": "Línea sin fin (RAY)",
              "MLINE": "Línea múltiple (MLINE)", "BODY": "Objeto en 3D", "MESH": "Objeto en 3D",
              "SURFACE": "Objeto en 3D", "POLYLINE 3D o malla": "Objeto en 3D", "OLE2FRAME": "Objeto de otro programa"}
DWG_SOON = "Guardar en DWG · Próximamente"


def is_dwg(path: str) -> bool:
    return str(path).lower().endswith(".dwg")


def reader(path: str):
    """Quien lee ese archivo: los dos devuelven lo mismo (croquis e informe) y avisan con `DxfError`."""
    if is_dwg(path):
        from sketch2d import dwg
        return dwg
    return DX


def fmt(v: float, dec: int = 1) -> str:
    s = f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")
    if "," in s:
        s = s.rstrip("0").rstrip(",")
    return s


# ------------------------------------------------------------------ abrir: unidades

def compare(mm: float) -> str:
    """Con qué se compara un tamaño (lado mayor en mm), para que se vea cuál tiene sentido."""
    for top, words in ((20, "como una arandela"), (400, "como un soporte de estantería"), (4000, "como una mesa"),
                       (40000, "como una casa"), (float("inf"), "como un edificio")):
        if mm <= top:
            return tr(words)
    return ""


def units_options(hint: dict) -> list[dict]:
    """Las opciones de la pregunta: {units, title, size, note}. `note` = con qué se compara (mm, cm, m) o la medida en
    cm (pulgadas). En el orden de la maqueta; ninguna marcada."""
    w, h = hint.get("size") or (0.0, 0.0)
    out = []
    for u in UNITS_ASKED:
        k = DX.UNIT_MM[u]
        wm, hm = w * k, h * k
        size = f"{fmt(w, 3)} × {fmt(h, 3)} {UNIT_WORDS[u]}"
        note = compare(max(wm, hm)) if u in ("mm", "cm", "m") else f"{fmt(wm / 10)} × {fmt(hm / 10)} cm"
        out.append({"units": u, "title": tr(UNIT_NAMES[u]), "size": size, "note": note})
    return out


def _remember_path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, REMEMBER_FILE)


def remembered(cfg_dir: str, dxf_path: str) -> str | None:
    """Las unidades guardadas para la carpeta del DXF, o None."""
    try:
        with open(_remember_path(cfg_dir), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    u = data.get(os.path.normcase(os.path.dirname(os.path.abspath(dxf_path)))) if isinstance(data, dict) else None
    return u if u in DX.UNIT_MM else None


def remember(cfg_dir: str, dxf_path: str, units: str) -> None:
    p = _remember_path(cfg_dir)
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data[os.path.normcase(os.path.dirname(os.path.abspath(dxf_path)))] = units
    os.makedirs(cfg_dir, exist_ok=True)
    tmp = p + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


# ------------------------------------------------------------------ abrir: documento

def layer_names(sk: dict, rep: dict | None = None) -> list[str]:
    """Las capas del DXF que traen algo, en el orden en que aparecen. Una con solo cotas no: su dibujo va en «Cotas»."""
    seen = []
    used = SM.used_points(sk)
    for e in sk["entities"]:
        L = e.get("layer") or "0"
        if e["type"] == "point" and e["id"] in used:
            continue
        if L not in seen:
            seen.append(L)
    for t in (rep or {}).get("texts") or ():
        if t["layer"] not in seen:
            seen.append(t["layer"] or "0")
    for d in sk.get("dims", []) if not (rep or {}).get("dim_draw") or not seen else ():
        L = d.get("layer") or "0"
        if L not in seen:
            seen.append(L)
    return seen or ["0"]


def build_document(sk: dict, rep: dict, name: str, tx=None, progress=None) -> dict:
    """Documento nuevo con una capa técnica por capa del DXF, en el orden del archivo. La mesa rodea el dibujo con
    `MARGIN_MM` de aire; el cero de cada capa es el del DXF (guardar devuelve las mismas cifras).
    `progress(hechos, total)` → False para (`DxfCancelled`). Sin Qt: vale en un hilo."""
    import vector_technical_draw as TD
    import vector_technical_text as VTX
    box = GE.bbox(sk, True)
    ps = VTX.points(rep) + ([box[:2], box[2:]] if box else [])
    box = (min(p[0] for p in ps), min(p[1] for p in ps), max(p[0] for p in ps), max(p[1] for p in ps)) if ps else (0.0, 0.0, 0.0, 0.0)
    px = VTE.PX_PER_MM
    w = max(box[2] - box[0], 1.0) + 2 * MARGIN_MM
    h = max(box[3] - box[1], 1.0) + 2 * MARGIN_MM
    doc = VM.new_document(w * px, h * px, name)
    doc["root"]["children"] = []
    ab = doc["artboards"][0]
    origin = [ab["x"] + (MARGIN_MM - box[0]) * px, ab["y"] + ab["h"] - (MARGIN_MM - box[1]) * px]
    tx = tx or _NoHistory()
    pts_used = SM.used_points(sk)
    names = list(reversed(layer_names(sk, rep)))     # la primera del DXF, arriba en Capas
    by = {L: [] for L in names}
    for e in sk["entities"]:
        if not (e["type"] == "point" and e["id"] in pts_used):
            by[e.get("layer") or "0"].append(e)
    lays = {}
    for L in names:                                  # primero todas las capas: el índice del dibujo se hace una sola vez
        lid = VTE.new_layer(tx, doc, name=_layer_label(L, _what(rep)), origin=origin)
        lays[L] = next(x for x in VM.layers(doc) if x["id"] == lid)
        lays[L]["dxf_layer"] = L
    done, total = 0, sum(len(x) for x in by.values())
    for L, lay in lays.items():
        for k in range(0, len(by[L]), CHUNK):
            part = by[L][k:k + CHUNK]
            TD.add_entities(tx, doc, lay, [VB.inline(sk, e) for e in part])
            done += len(part)
            if progress is not None and progress(done, total) is False:
                raise DX.DxfCancelled()
    plan, styles = rep.get("fonts") or {}, rep.get("styles") or {}
    words = {}
    for t in rep.get("texts") or ():
        words.setdefault(t["layer"] or "0", []).append(t)
    for L, ts in words.items():
        for n in VTX.text_nodes(ts, TD.to_node_matrix(doc, lays[L]), plan, styles):
            tx.append(lays[L]["children"], n)
    first = lays[names[-1]]
    for d in sk.get("dims", []):
        lays.get(d.get("layer") or "0", first)["sketch_meta"].setdefault("dims", []).append(dict(d))
    if rep.get("dim_draw"):                          # encima de todo y en una capa normal: no son la pieza
        taken = [x["name"] for x in VM.layers(doc)]
        lay = VM.group(name=VM.unique_name(taken, VTX.DIM_LAYER) if VTX.DIM_LAYER in taken else VTX.DIM_LAYER, layer=True)
        lay["cad_dims"] = True
        lay["children"] = VTX.dimension_groups(rep["dim_draw"], TD.to_node_matrix(doc, first), plan, styles)
        tx.append(doc["root"]["children"], lay)
    VTE.normalize(doc)
    return doc


def _what(rep: dict) -> str:
    return "DWG" if is_dwg(rep.get("file", "")) else "DXF"


def _layer_label(L: str, what: str = "DXF") -> str:
    return L if L and L != "0" else tr(f"Capa 0 del {what}")


CHUNK = 2000                       # elementos entre dos avisos de progreso


class _NoHistory:
    """Para montar un documento que aún no tiene historial (cada cambio va directo)."""

    def insert(self, lst, i, item):
        lst.insert(i, item)

    def append(self, lst, item):
        lst.append(item)

    def set(self, obj, key, value):
        obj[key] = value


# ------------------------------------------------------------------ abrir: informe

def is_cut(path: str) -> bool:
    """True si el DXF no termina en «EOF» (se cortó al copiarlo o descargarlo). Un DWG cortado lo dice su lector."""
    if is_dwg(path):
        return False
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 64))
            tail = f.read().decode("latin-1", "replace").split()
    except OSError:
        return False
    return not tail or tail[-1].upper() != "EOF"


def counts(sk: dict) -> dict:
    out = {"line": 0, "arc": 0, "circle": 0, "ellipse": 0, "bspline": 0, "point": 0}
    used = SM.used_points(sk)
    for e in sk["entities"]:
        if e["type"] == "point" and e["id"] in used:
            continue
        out[e["type"]] = out.get(e["type"], 0) + 1
    return out


def report_blocks(sk: dict | None, rep: dict) -> dict:
    """El informe en tres bloques: {"exact": [(qué, cuántos)], "approx": [...], "missing": [...], "head": str,
    "notes": [...]}. Lo que no se ha traído no se pierde: el archivo original no se toca."""
    c = counts(sk) if sk else {}
    exact = []
    for key, label in (("line", "Líneas"), ("arc", "Arcos (también los de las polilíneas)"), ("circle", "Círculos"),
                       ("ellipse", "Elipses"), ("bspline", "Curvas libres (B-spline)"), ("point", "Puntos sueltos")):
        if c.get(key):
            exact.append((tr(label), fmt(c[key], 0)))
    if rep.get("inserts"):
        exact.append((tr("Bloques repetidos (veces)"), fmt(rep["inserts"], 0)))
    import vector_technical_text as VTX
    n = VTX.counts(rep)
    if n["own"]:
        exact.append((tr("Textos"), fmt(n["own"], 0)))
    if n["dims"]:
        exact.append((tr("Cotas, dibujadas con su número"), fmt(n["dims"], 0)))
    if n["leaders"]:
        exact.append((tr("Flechas con nota"), fmt(n["leaders"], 0)))
    approx = []
    for w, k in sorted(n["changed"].items(), key=lambda kv: -kv[1])[:4]:
        fam = ((rep.get("fonts") or {}).get(w) or (VTX.FALLBACK,))[0]
        approx.append((tr(f"Textos en {fam}: su letra, {w or 'sin nombre'}, no está en este equipo"), fmt(k, 0)))
    if len(n["changed"]) > 4:
        approx.append((tr("Textos con otra letra"), fmt(sum(sorted(n["changed"].values())[:-4]), 0)))
    if n["mixed"]:
        approx.append((tr("Textos con varios formatos: se quedan con el primero"), fmt(n["mixed"], 0)))
    if n["dims_loose"]:
        approx.append((tr("Cotas sin dibujo en el archivo: se guardan como dato, sin verse"), fmt(n["dims_loose"], 0)))
    if rep.get("cut"):
        approx.append((tr("El archivo está cortado (no llega a su final): puede faltar parte del dibujo"), "—"))
    if rep.get("truncated"):
        approx.append((tr("Solo una parte del dibujo: falta el resto, no sirve para fabricar"), "—"))
    missing = []
    merged: dict[str, int] = {}
    for k, n in (rep.get("skipped") or {}).items():
        lab = SKIP_NAMES.get(k, tr(f"Elementos «{k}»"))
        merged[lab] = merged.get(lab, 0) + n
    for lab, n in sorted(merged.items(), key=lambda kv: -kv[1]):
        missing.append((tr(lab), fmt(n, 0)))
    u = rep.get("units")
    how = tr("lo dice el archivo") if rep.get("unit_code") in DX.INSUNITS else (
        tr("lo recordado para esta carpeta") if rep.get("remembered") else tr("lo elegiste"))
    unit_txt = f"{tr('en')} {UNIT_WORDS.get(u, u).replace('mm', 'milímetros').replace('cm', 'centímetros')}" \
        if u else ""
    nl = len(layer_names(sk, rep)) if sk else 0
    head = " · ".join(x for x in (rep.get("file", ""), f"{unit_txt} ({how})" if u else "",
                                  tr(f"{nl} capa{'s' if nl != 1 else ''}") if sk else "") if x)
    notes = [n for n in rep.get("notes", []) if "hay que elegirlas" not in n]
    return {"exact": exact, "approx": approx, "missing": missing, "head": head, "notes": notes,
            "untouched": tr(f"Lo que no se ha traído no se pierde: el {_what(rep)} original no se toca.")}


# ------------------------------------------------------------------ guardar

def drawing_sketch(doc: dict) -> tuple[dict, list[str]]:
    """Las capas técnicas visibles juntas en un croquis (mm), cada una en su capa del DXF (`dxf_layer` si vino de
    un DXF, si no el nombre de la capa). Devuelve (croquis, nombres de las capas)."""
    sk = SM.new_sketch("mm")
    idx = VB.PointIndex(sk)
    names = []
    for L in VTE.technical_layers(doc):
        if not L.get("visible", True):
            continue
        sub = VTE.sketch_of(doc, L)[0]
        dxl = L.get("dxf_layer") or L.get("name") or "0"
        names.append(L.get("name", dxl))
        used = SM.used_points(sub)
        # primero todo el croquis de la capa y luego al conjunto: `SM.get` recuerda una sola lista, y alternar
        # entre las dos la rehace a cada paso
        flat = [VB.inline(sub, e) for e in sub["entities"] if not (e["type"] == "point" and e["id"] in used)]
        for ie in flat:
            ie["layer"] = dxl
            ie.pop("pids", None)
            ie.pop("id", None)
            VB.add_inline(sk, ie, keep_id=False, index=idx)
        for d in sub.get("dims", []):
            sk["dims"].append(dict(d, id=SM.new_id(sk, "d"), layer=dxl, of=[]))
    return sk, names


def ready_to_save(doc: dict) -> tuple:
    """Lo que tarda en un plano grande, una sola vez para `save_preview` y `save`: (croquis, capas, textos y cotas). Vale en un hilo."""
    import vector_technical_text as VTX
    sk, names = drawing_sketch(doc)
    return sk, names, VTX.outgoing(doc), SM.problems(sk)


def save_preview(doc: dict, include_construction: bool = False, ready: tuple | None = None) -> dict:
    """Lo que pasará al guardar, antes de guardar: {exact, approx, dims, texts, construction, layers, lines (texto)}."""
    sk, names, out, wrong = ready or ready_to_save(doc)

    def some(n, one, many):
        return tr(one if n == 1 else many.format(fmt(n, 0)))
    ex = ap = cons = 0
    used = SM.used_points(sk)
    for e in sk["entities"]:
        if e["type"] == "point" and e["id"] in used:
            continue
        if e.get("construction"):
            cons += 1
            if not include_construction:
                continue
        if e["type"] in ("ellipse", "bspline"):
            ap += 1
        else:
            ex += 1
    loose = sum(not d.get("drawn") for d in sk["dims"])
    texts, draws = len(out["texts"]), out["drawings"]
    ok, approx, no = [], [], []
    if not names:
        no.append(tr("No hay ninguna capa técnica a la vista: haz técnica una capa para guardarla en DXF."))
    elif ap == 0:
        if ex or not (texts or draws):
            ok.append(tr("Este dibujo sale exacto: solo tiene líneas, arcos y círculos.") if ex else
                      tr("No hay nada dibujado en las capas técnicas."))
    else:
        ok.append(tr(f"{fmt(ex, 0)} líneas, arcos, círculos y puntos van exactos."))
        approx.append(tr(f"{fmt(ap, 0)} elipse{'s' if ap != 1 else ''} o curva{'s' if ap != 1 else ''} libre"
                         f"{'s' if ap != 1 else ''} irá{'n' if ap != 1 else ''} como polilínea fina a menos de "
                         f"{fmt(CHORD_MM, 2)} mm (el DXF R12 no tiene elipses ni curvas libres)."))
    if not approx:
        approx.append(tr(f"Si hubiera elipses o curvas libres, irían como polilínea fina a menos de "
                         f"{fmt(CHORD_MM, 2)} mm, y se diría aquí."))
    real = sum(bool(g["dim"]) for g in draws)
    arrows = sum(g["kind"] == "leader" for g in draws)
    if texts:
        ok.append(some(texts, "Un texto va como texto.", "{} textos van como texto."))
    if real:
        ok.append(some(real, "Una cota va como cota, con su número.", "{} cotas van como cotas, con su número."))
    if arrows:
        ok.append(some(arrows, "Una flecha con nota va dibujada.", "{} flechas con nota van dibujadas."))
    if len(draws) - real - arrows:
        approx.append(some(len(draws) - real - arrows, "Una cota retocada va como dibujo: se ve igual, pero ya no mide.",
                           "{} cotas retocadas van como dibujo: se ven igual, pero ya no miden."))
    if out["many"]:
        approx.append(some(out["many"], "Un texto de varias líneas va línea a línea.", "{} textos de varias líneas van línea a línea."))
    if loose:
        no.append(some(loose, "La cota no se guarda: el archivo no traía su dibujo.", "{} cotas no se guardan: el archivo no traía su dibujo."))
    for what, n in out["lost"].items():
        no.append(tr(f"{what}: {fmt(n, 0)} sin guardar, el DXF no lo admite."))
    if cons and not include_construction:
        no.append(tr(f"{fmt(cons, 0)} línea{'s' if cons != 1 else ''} de construcción no sale"
                     f"{'n' if cons != 1 else ''} (marca la casilla para incluirlas)."))
    for p in wrong:
        no.append(tr(f"Antes de guardar: {p}"))
    return {"exact": ex, "approx": ap, "dims": loose + len(draws), "texts": texts, "construction": cons, "layers": names,
            "ok": ok, "approx_lines": approx, "no": no, "can_save": bool(names) and (ex + ap + texts + len(draws)) > 0}


def save(doc: dict, path: str, include_construction: bool = False, ready: tuple | None = None, progress=None) -> dict:
    """Guarda las capas técnicas en DXF R12 (mm). Devuelve el informe de `sketch2d.dxf.write`."""
    if path.lower().endswith(".dwg"):
        raise DX.DxfError(tr("Guardar en DWG, todavía no: guarda en DXF."))
    sk, _names, out, _ = ready or ready_to_save(doc)
    return DX.write(sk, path, chord_mm=CHORD_MM, include_construction=include_construction, texts=out["texts"], drawings=out["drawings"],
                    progress=progress)
