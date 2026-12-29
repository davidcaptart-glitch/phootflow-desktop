"""Prendas de FASHION, vehículos de SIGNAGE, piezas de FORMS y figuras de SCULPT dentro de una escena, enlazados a su proyecto.

    garments(cfg), vehicles(cfg), pieces(cfg), figures(cfg)     # lo que se puede traer: [{"kind", "path", "project", "item", "name", …}]
    mockup_at(cfg, ruta)                            # la maqueta de BRAND STUDIO de la que salió ese GLB, o None
    got = read(cfg, src)                            # la lee y la prepara: puede tardar (la caída), mejor en un hilo
    mid, notes = add(doc, blobs, got)               # y esto es inmediato
    state(cfg, doc, mid)                            # ok | modified | missing | copied, también de los archivos importados
    update(doc, blobs, mid, read(cfg, source(doc, mid)))

La prenda entra ya caída, con su color, su arte y el punto de su tela; el vehículo, con las láminas de su variante; la
pieza o el ensamblaje, con un objeto por cuerpo o por copia, su material puesto y las roscas con su hélice (hace falta el motor de FORMS); la figura, con uno por parte. Aquí
no se cambia nada de ellos: se corrigen en su módulo y la escena avisa. Lo movido, oculto o con otro material se respeta.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os

import numpy as np

from render3d import model_import as MI
from render3d import scene as SC
from render3d import textures as TX
from textos import claro

KINDS = {"garment": "Prenda", "vehicle": "Vehículo", "part": "Pieza", "figure": "Figura", "mockup": "Marca"}
ART_PPM = 6.0                                # px por mm del estampado (≈150 ppp)
VEHICLE_PPM = 0.6
MAX_TEX = 4096
PAINTS = {"paint": {"roughness": 0.4, "clearcoat": 1.0}, "glass": {"color": "#0C1117", "roughness": 0.05, "clearcoat": 1.0},
          "rubber": {"color": "#17181A", "roughness": 0.85}, "plastic": {"color": "#1B1C1F", "roughness": 0.6},
          "chrome": {"color": "#C9CBCE", "metallic": 1.0, "roughness": 0.22}}
FINISH = {"gloss": (0.4, 1.0), "satin": (0.45, 0.25), "matte": (0.85, 0.0)}       # vinilo: rugosidad y capa brillante
FACE_NAMES = {"left": "Lateral izquierdo", "right": "Lateral derecho", "front": "Frontal", "rear": "Trasera", "top": "Techo"}


def _sig(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def _files(paths) -> list:
    """[ruta, tamaño, fecha] de los archivos que se pintan dentro: si cambia uno, cambia lo que se ve."""
    out = []
    for p in sorted({p for p in paths if isinstance(p, str) and p}):
        try:
            st = os.stat(p)
            out.append([p, st.st_size, round(st.st_mtime, 3)])
        except OSError:
            out.append([p, None, None])
    return out


def _png(img) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    ba = QByteArray()
    b = QBuffer(ba)
    b.open(QIODevice.WriteOnly)
    img.save(b, "PNG")
    b.close()
    return bytes(ba.data())


# ------------------------------------------------------------------ prendas
def garments(cfg: str) -> list[dict]:
    """Las prendas de todos los proyectos de FASHION, con sus combinaciones de color."""
    import fashion_doc as FD
    out = []
    for row in FD.list_projects(cfg):
        try:
            doc = FD.read(FD.path_of(cfg, row["id"]))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        for g in doc["garments"]:
            out.append({"kind": "garment", "path": FD.path_of(cfg, row["id"]), "project": row["id"], "item": g["id"], "name": g["name"],
                        "project_name": doc.get("name", ""), "colorways": [{"id": c["id"], "name": c["name"]} for c in g.get("colorways") or []]})
    return out


def _garment(cfg: str, src: dict) -> tuple[dict, dict, dict]:
    """(prenda con su combinación puesta, su definición, proyecto)."""
    import fashion_doc as FD
    import fashion_garments as FG
    doc = FD.read(FD.path_of(cfg, src["project"]))
    g = next((copy.deepcopy(x) for x in doc["garments"] if x["id"] == src["item"]), None)
    if g is None:
        raise LookupError("La prenda ya no está en su proyecto")
    if src.get("colorway") and not FD.apply_colorway(g, src["colorway"]):
        raise LookupError("Esa combinación de color ya no está en la prenda")
    defn = FG.catalog(cfg).get(g["garment"])
    if defn is None:
        raise LookupError("El modelo de esta prenda ya no está en el catálogo")
    return g, defn, doc


def _garment_sig(g: dict, defn: dict) -> str:
    view = {k: (g.get("view") or {}).get(k) for k in ("pose", "wrinkles")}
    seen = {k: v for k, v in g.items() if k not in ("view", "colorways", "created", "name", "variant_of", "modified")}
    return _sig(seen, view, defn, _files(L.get("src") for L in g.get("layers") or []))


def garment_scene(g: dict, defn: dict, mesh: dict, ppm: float = ART_PPM) -> tuple[dict, list[str]]:
    """La escena de una prenda ya caída: un objeto por pieza."""
    import fashion_design as DZ
    import fashion_doc as FD
    from fashion_export3d import piece_texture
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPolygonF
    sc, notes = SC.new_scene(), []
    looks, pieces = FD.looks(g, defn, mesh), {p["id"]: p for p in FD.garment_pieces(g, defn)}
    art, knits = DZ.art_textures(g, list(pieces.values()), ppm), {}
    for pid, pc in mesh["pieces"].items():
        if not len(pc["tri"]):
            continue
        lk, uv = looks[pid], np.asarray(pc["uv"], float)
        v, kw = lk["visual"], {}
        piece = pieces.get(pid) or pc.get("piece")
        rect = DZ.piece_rect(piece) if piece else (*(uv.min(axis=0) - 1), *(uv.max(axis=0) + 1))
        if lk.get("cut"):                                      # la forma de la etiqueta: lo de fuera, transparente
            rect = lk["cut"][1] or rect
        x0, y0, x1, y1 = rect
        st = np.column_stack([(uv[:, 0] - x0) / (x1 - x0), (y1 - uv[:, 1]) / (y1 - y0)])
        maps = {}
        if art.get(pid) or lk.get("cut"):
            img = piece_texture(lk["color"], art.get(pid), rect, ppm)
            if lk.get("cut"):
                clip, k = QPainterPath(), img.width() / (x1 - x0)
                clip.addPolygon(QPolygonF([QPointF((a - x0) * k, (y1 - b) * k) for a, b in FD.label_poly(FD.label_shape(g), rect)]))
                cut = QImage(img.size(), QImage.Format_RGBA8888_Premultiplied)
                cut.fill(Qt.transparent)
                p = QPainter(cut)
                p.setRenderHint(QPainter.Antialiasing)
                p.setClipPath(clip)
                p.drawImage(0, 0, img)
                p.end()
                img, kw["alpha"] = cut, "mask"
            maps["base"] = SC.add_texture(sc, _png(img), name=pc["name"], wrap="clamp")
        kind, mm = v.get("knit"), max(float(v.get("knit_mm") or 1.1), 0.05)
        if kind in TX.KNITS and v.get("relief", 0) > 0:
            if kind not in knits:
                knits[kind] = {k: SC.add_texture(sc, b, name=f"Punto {kind}") for k, b in TX.knit(kind).items()}
            maps.update(knits[kind])
            w, h = TX.KNITS[kind]
            kw.update(detail={"scale": [(x1 - x0) / (w * mm), (y1 - y0) / (h * mm)]}, normal_scale=float(v["relief"]))
        mat = SC.add_material(sc, SC.material(
            "fabric", name=pc["name"], color="#FFFFFF" if "base" in maps else lk["color"], roughness=float(v["roughness"]),
            maps=maps, inside=QColor(lk.get("inside") or lk["color"]).name(), **kw))
        SC.add_object(sc, SC.prim(pc["pos"], pc["tri"], pc.get("nrm"), st, mat), pc["name"])
    if (g.get("wash") or {}).get("id", "none") != "none":
        notes.append("El lavado de la prenda no se ve en la escena: va con su color de tela.")
    return sc, notes


def _read_garment(cfg: str, src: dict, progress=None) -> dict:
    import fashion_doc as FD
    import fashion_sim as FS
    g, defn, _doc = _garment(cfg, src)
    vw = g.get("view") or {}
    mesh = FS.drape(defn, g["size"], cache_dir=os.path.join(FD.root(cfg), "cache", "caida"), progress=progress,
                    pose=vw.get("pose", FS.POSE_DEFAULT), wrinkles_level=vw.get("wrinkles", FS.WRINKLE_DEFAULT))
    sc, notes = garment_scene(g, defn, mesh)
    return {"scene": sc, "notes": notes, "sig": _garment_sig(g, defn), "name": g["name"]}


# ------------------------------------------------------------------ vehículos
def vehicles(cfg: str) -> list[dict]:
    """Las variantes de los proyectos de SIGNAGE que ya tienen vehículo."""
    from signage.store import STORE
    out = []
    for row in STORE.list_projects(cfg):
        try:
            doc = STORE.load(cfg, row["id"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        for x in doc["variants"] if doc["vehicle"] else []:
            out.append({"kind": "vehicle", "path": STORE.path_of(cfg, doc["id"]), "project": doc["id"], "item": x["id"],
                        "name": f"{doc['name']} · {x['name']}", "project_name": doc["name"], "vehicle": doc["vehicle"]["name"]})
    return out


def _vehicle(cfg: str, src: dict) -> tuple[dict, dict, dict, str, str]:
    """(variante, ficha, {cara: lámina}, carpeta de la ficha, nombre)."""
    from signage import catalog as C
    from signage import sheet as SH
    from signage.store import STORE
    doc = STORE.load(cfg, src["project"])
    var = next((x for x in doc["variants"] if x["id"] == src["item"]), None)
    if var is None or not doc["vehicle"]:
        raise LookupError("Esa variante ya no está en su proyecto")
    cat = C.Catalog(cfg)
    v = cat.get(doc["vehicle"]["id"])
    if v is None:
        raise LookupError("El vehículo de este proyecto ya no está en el catálogo")
    return var, v, {f: SH.load_face(cfg, doc["id"], var["id"], f) for f in SH.faces_of(v)}, cat.folder(v["id"]), f"{doc['name']} · {var['name']}"


def _images(d) -> list[str]:
    """Las imágenes que coloca una lámina, estén donde estén."""
    out, todo = [], [d]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            out += [x["path"]] if isinstance(x.get("path"), str) else []
            todo += list(x.values())
        elif isinstance(x, list):
            todo += x
    return out


def _vehicle_sig(var: dict, v: dict, sheets: dict) -> str:
    from signage import sheet as SH
    seen = {f: [d.get("w"), d.get("h"), d.get("bg"), SH.art_elements(d)] for f, d in sheets.items() if d}
    fin = [] if var.get("finish", "gloss") == "gloss" else [var["finish"]]         # con el de siempre, la huella de siempre
    return _sig(v["sha256"], var.get("base_color"), seen, _files(p for d in seen.values() for p in _images(d[3])), *fin)


def _face_maps(v: dict, face: str, d: dict | None, color: str, cache) -> tuple[bytes, bytes, tuple]:
    """(color, rugosidad, rectángulo en mm) de una cara: pintura, arte de la lámina, cristales, faros y plásticos."""
    import cv2
    import export_formats as EF
    from signage import mesh3d as M3
    from signage import sheet as SH
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    u0, v0, u1, v1 = (float(x) for x in v["faces"][face]["rect_mm"])
    k = min(VEHICLE_PPM, MAX_TEX / max(u1 - u0, v1 - v0, 1.0))
    W, H = max(4, round((u1 - u0) * k)), max(4, round((v1 - v0) * k))
    img = QImage(W, H, QImage.Format_RGB888)
    img.fill(QColor(color))
    if d is not None and SH.art_elements(d):
        ou, ov1 = (d.get("signage") or {}).get("origin") or (u0, v1)
        a = SH.render_face(dict(d, bg="#00000000"), v, face, k, guides=False, cache=cache)
        p = QPainter(img)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF((ou - u0) * k, (v1 - ov1) * k, d["w"] * k, d["h"] * k), a)
        p.end()
    rgb = EF.qimage_to_array(img)[..., :3].astype(np.float32)
    mask, _r = M3.material_mask(v, face, k)
    mask = cv2.resize(mask, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    rough = np.full((H, W), PAINTS["paint"]["roughness"], np.float32)
    lamp = "#B3161C" if face == "rear" else "#E4E8EC"
    for ch, c, r in ((0, PAINTS["glass"]["color"], 0.05), (1, lamp, 0.12), (2, PAINTS["plastic"]["color"], 0.6), (3, "#EDEDE8", 0.5)):
        at = mask[..., ch] > 0                                    # casi todo es chapa: solo se tocan esas zonas
        m = mask[..., ch][at]
        q = QColor(c)
        rgb[at] += (np.array([q.red(), q.green(), q.blue()], np.float32) - rgb[at]) * m[:, None]
        rough[at] += (r - rough[at]) * m
    orm = np.dstack([np.zeros_like(rough), rough, np.ones_like(rough)])[..., :3]      # BGR: metal 0, rugosidad, oclusión 1
    enc = lambda a: cv2.imencode(".png", np.clip(a, 0, 255).round().astype(np.uint8))[1].tobytes()  # noqa: E731
    return enc(rgb[..., ::-1]), enc(orm * 255), (u0, v0, u1, v1)


def set_finish(sc: dict, finish: str) -> None:
    """El acabado del vinilo (`FINISH`) en la escena de un vehículo, sin volver a pintar el rótulo."""
    import cv2
    rough, coat = FINISH.get(finish, FINISH["gloss"])
    lut = np.arange(256, dtype=np.uint8)
    lut[[round(r * 255) for r, _c in FINISH.values()]] = round(rough * 255)          # la chapa; cristales y faros tienen otros valores
    for m in sc["materials"].values():
        if m["name"] == "Pintura":
            m["roughness"], m["clearcoat"] = rough, coat
        elif m["name"] in FACE_NAMES.values() and (t := sc["textures"].get(m["maps"].get("orm"))):
            orm = cv2.imdecode(np.frombuffer(t["data"], np.uint8), cv2.IMREAD_COLOR)
            orm[..., 1] = lut[orm[..., 1]]
            sc["textures"].pop(m["maps"]["orm"])
            m["maps"]["orm"] = SC.add_texture(sc, cv2.imencode(".png", orm)[1].tobytes(), name=m["name"], wrap="clamp")
            m["clearcoat"] = coat


def vehicle_scene(var: dict, v: dict, sheets: dict, folder: str | None) -> tuple[dict, list[str]]:
    """La escena de una variante: un objeto por cara y por pieza suelta (ruedas, retrovisores…)."""
    import graphics_engine as G
    from signage import mesh3d as M3
    mesh, sc = M3.vehicle_mesh(v, folder), SC.new_scene()
    color, cache, mats, parts = M3.body_color(sheets, var), G.ImageCache(), {}, {}
    for pid, pc in mesh["pieces"].items():
        face, sh = pc["face"], pc["shading"]
        painted = sh == "paint" and face in v["faces"]
        key = (FACE_NAMES.get(face, face), sh, face) if face else (pc["name"], sh, pid)
        if painted and ("face", face) not in mats:
            base, orm, rect = _face_maps(v, face, sheets.get(face), color, cache)
            maps = {k: SC.add_texture(sc, b, name=FACE_NAMES.get(face, face), wrap="clamp") for k, b in (("base", base), ("orm", orm))}
            mats[("face", face)] = (SC.add_material(sc, SC.material(name=FACE_NAMES.get(face, face), color="#FFFFFF", roughness=1.0,
                                                                    metallic=1.0, clearcoat=1.0, maps=maps)), rect)
        elif not painted and sh not in mats:
            mats[sh] = (SC.add_material(sc, SC.material(**{"name": {"paint": "Pintura", "glass": "Cristal", "rubber": "Goma", "chrome": "Llanta",
                                                                    "plastic": "Plástico"}.get(sh, sh), "color": color, **PAINTS.get(sh, {})})), None)
        parts.setdefault(key, []).append((pc, mats[("face", face)] if painted else mats[sh]))
    for (name, sh, _k), got in parts.items():
        prims, mat, rect = [], *got[0][1]
        n = np.cumsum([0] + [len(pc["pos"]) for pc, _m in got])
        uv = np.concatenate([pc["uv"] for pc, _m in got])
        if rect:
            uv = np.column_stack([(uv[:, 0] - rect[0]) / (rect[2] - rect[0]), (rect[3] - uv[:, 1]) / (rect[3] - rect[1])])
        prims = SC.prim(np.concatenate([pc["pos"] for pc, _m in got]), np.concatenate([pc["tri"] + a for (pc, _m), a in zip(got, n)]),
                        np.concatenate([pc["nrm"] for pc, _m in got]), uv, mat)
        SC.add_object(sc, prims, f"{name} (cristal)" if sh == "glass" and _k in v["faces"] else name)
    if var.get("finish", "gloss") != "gloss":
        set_finish(sc, var["finish"])
    return sc, list(mesh["warnings"])


def _read_vehicle(cfg: str, src: dict, progress=None) -> dict:
    var, v, sheets, folder, name = _vehicle(cfg, src)
    from signage import catalog as C
    from signage import vehicle3d as V3
    from signage.store import STORE
    sc, notes = vehicle_scene(var, v, sheets, folder)
    ref = STORE.load(cfg, src["project"])["vehicle"]
    about = V3.rough(v)                                       # no es un fallo: se queda escrito en su ficha, sin interrumpir
    warn = [n for n in V3.notes(ref, C.Catalog(cfg), v, sheets) if n != about]
    return {"scene": sc, "notes": warn + notes, "about": about, "sig": _vehicle_sig(var, v, sheets), "name": name,
            "faces": V3.face_sigs(var, v, sheets)}


def changed_faces(cfg: str, doc: dict, mid: str) -> list[str]:
    """Qué ha cambiado en un vehículo enlazado: los nombres de sus caras, o «Vehículo» si es su ficha. Vacío si no se sabe (de una escena de antes)."""
    from signage import vehicle3d as V3
    s = doc["models"][mid].get("source") or {}
    if s.get("kind") != "vehicle" or not s.get("linked") or not s.get("faces"):
        return []
    try:
        now = V3.face_sigs(*_vehicle(cfg, s)[:3])
    except (LookupError, OSError, ValueError, TypeError):
        return []
    return [KINDS["vehicle"] if not f else FACE_NAMES[f] for f in now if now[f] != s["faces"].get(f)]


# ------------------------------------------------------------------ lo común
# ------------------------------------------------------------------ piezas de FORMS y figuras de SCULPT
FORM_SECONDS = 600.0                                                          # la pieza entera desde el principio: en FORMS se ha ido haciendo paso a paso
FORM_MESH = {"deflection": 0.03, "angle": 6.0}                                 # más fina que la de trabajo: las curvas se ven de cerca


def _rows(store, cfg: str, kind: str, module: str) -> list[dict]:
    return [{"kind": kind, "path": store.path_of(cfg, r["id"]), "project": r["id"], "item": r["id"], "name": r["name"], "project_name": module}
            for r in store.list_projects(cfg) if r.get("parts")]


def _forms(path: str = ""):
    """El almacén de una pieza o el de un ensamblaje, por la extensión."""
    from forms import assembly as A
    from forms.store import STORE
    return A.STORE if path.lower().endswith(".pfasm") else STORE


def pieces(cfg: str) -> list[dict]:
    """Las piezas y los ensamblajes."""
    return [r for s in (_forms(), _forms(".pfasm")) for r in _rows(s, cfg, "part", "FORMS")]


def figures(cfg: str) -> list[dict]:
    from sculpt.store import STORE
    return _rows(STORE, cfg, "figure", "SCULPT")


def _saved(store, cfg: str, src: dict, what: str) -> dict:
    """Lo guardado, leído sin tocarlo. `LookupError` si ya no está."""
    if not os.path.isfile(store.path_of(cfg, src["project"])):
        raise LookupError(f"{what} ya no está")
    return store.load(cfg, src["project"])


def _piece_sig(d: dict) -> str:
    """La receta, los colores y los sitios: lo que se ve. Los nombres no, ni lo que se oculta solo para trabajar."""
    def seen(p):
        q = {k: v for k, v in p.items() if k not in ("name", "groups", "laser")}
        gs = [{k: g[k] for k in ("ops", "color")} for g in p.get("groups") or () if g.get("color")]
        return {**q, "groups": gs} if gs else q
    if d.get("kind") == "assembly":
        return _sig("assembly", d["params"], [seen(p) for p in d["parts"]], [(c["id"], c["part"], c["m"]) for c in d["copies"]])
    p = d["parts"][0]                                                          # `look`: desde que llega con su material; las de antes, sin él, avisan
    return _sig("part", d["params"], [seen(p)], *(["look"] if p.get("material") or p.get("materials") or p.get("weld") or p.get("paint") or p.get("groups") else []))


def _read_piece(cfg: str, src: dict, progress=None) -> dict:
    """Una pieza o un ensamblaje, con sus materiales puestos (`forms.look`)."""
    from forms import engine as EN
    from forms import look as LK
    store = _forms(src.get("path") or "")
    d = _saved(store, cfg, src, "La pieza")
    eng = EN.Engine(seconds=FORM_SECONDS)
    try:
        sc, notes = LK.scene(cfg, d, eng, store.project_dir(cfg, d["id"]), FORM_MESH, progress=progress)
    except EN.EngineError as e:
        raise ValueError(f"No se puede traer «{d['name']}» de FORMS: {claro(e)}") from e
    finally:
        eng.close()
    paths = MI._paths(sc["nodes"])
    return {"scene": sc, "notes": notes, "sig": _piece_sig(d), "name": d["name"], "bodies": {p: i for i, p in paths.items()}}


def _figure_sig(d: dict) -> str:
    return _sig("figure", [{k: v for k, v in p.items() if k != "name"} for p in d["parts"] if p.get("visible", True)])


def _read_figure(cfg: str, src: dict, progress=None) -> dict:
    from sculpt import scene as SS
    from sculpt import store as ST
    d = _saved(ST.STORE, cfg, src, "La figura")
    model, note = ST.from_state(cfg, d)
    return {"scene": SS.scene(model), "notes": [note] if note else [], "sig": _figure_sig(d), "name": d["name"]}


# ------------------------------------------------------------------ maquetas de BRAND STUDIO (D-326)
ROOM = ("suelo", "pared")                                                      # el sitio de la foto de BRAND: aquí lo pone RENDER


def mockup_at(cfg: str, path: str) -> dict | None:
    from brand_core import mockups as MK
    from brand_core import store as BS
    base, name = os.path.split(os.path.abspath(path))
    bid, mid = os.path.basename(base), os.path.splitext(name)[0]
    if os.path.normcase(base) != os.path.normcase(os.path.abspath(MK.folder(cfg, bid))):
        return None
    b, m = BS.load(cfg, bid), next((m for m in MK.load(cfg, bid) if m["id"] == mid), None)
    return b and m and {"kind": "mockup", "path": BS.STORE.path_of(cfg, bid), "project": bid, "item": mid, "name": f"{MK.KINDS[m['kind']][0]} · {b['name']}",
                        "project_name": b["name"]}


def _mockup(cfg: str, src: dict) -> tuple[dict, dict]:
    """(la marca de ahora, la maqueta con ella): un color que era de la paleta de entonces pasa al de ahora."""
    from brand_core import mockups as MK
    from brand_core import store as BS
    b = BS.load(cfg, src["project"])
    m = next((m for m in MK.load(cfg, src["project"]) if m["id"] == src["item"]), None)
    if b is None or m is None:
        raise LookupError("La maqueta ya no está en BRAND STUDIO")
    if not m.get("palette"):                                                   # aún sin imagen en BRAND: vale la que había al traerla
        m = {**m, "palette": src.get("palette") if src.get("color") == (m.get("color") or "") else None}
    return b, {**MK.remap(b, m), "was": m.get("color") or ""}


def _mockup_sig(b: dict, m: dict) -> str:
    from brand_core import mockups as MK
    from brand_core import model as BM
    lg = MK.logo_of(b, m)
    return _sig(BM.fingerprint(b), [m.get(k) for k in ("kind", "logo", "color", "width", "place")], _files([lg["asset"]["path"]] if lg else []))


def _read_mockup(cfg: str, src: dict, progress=None) -> dict:
    from brand_core import mockups as MK
    from brand_core import model as BM
    b, m = _mockup(cfg, src)
    sc, _view = MK.scene(cfg, b, m)
    sc["nodes"] = [n for n in sc["nodes"] if n["name"] not in ROOM]
    return {"scene": sc, "notes": [], "sig": _mockup_sig(b, m), "name": f"{MK.KINDS[m['kind']][0]} · {b['name']}", "palette": m.get("palette") or BM.palette(b),
            "color": m["was"], "brand": b["name"], "fp": BM.fingerprint(b)}


def brand_changed(cfg: str, doc: dict, mid: str) -> bool:
    """Lo que ha cambiado es la marca, no solo cómo está puesta en la maqueta."""
    from brand_core import model as BM
    from brand_core import store as BS
    s = source(doc, mid)
    b = BS.load(cfg, s["project"]) if s.get("kind") == "mockup" else None
    return b is not None and BM.fingerprint(b) != s.get("fp")


def has_mockup(doc: dict) -> bool:
    """¿Hay una marca puesta sobre algo que no existe? Entonces la imagen es una simulación, también si ya no está enlazada."""
    return any((m.get("source") or {}).get("kind") == "mockup" for m in doc["models"].values())


def _now(cfg: str, s: dict) -> str:
    """La huella de lo que se vería ahora."""
    if s["kind"] == "mockup":
        return _mockup_sig(*_mockup(cfg, s))
    if s["kind"] == "garment":
        return _garment_sig(*_garment(cfg, s)[:2])
    if s["kind"] == "vehicle":
        return _vehicle_sig(*_vehicle(cfg, s)[:3])
    if s["kind"] == "part":
        return _piece_sig(_saved(_forms(s.get("path") or ""), cfg, s, "La pieza"))
    from sculpt.store import STORE
    return _figure_sig(_saved(STORE, cfg, s, "La figura"))


def read(cfg: str, src: dict, progress=None) -> dict:
    """Lee lo enlazado tal como está ahora. Lanza `LookupError` si ya no existe."""
    got = {"garment": _read_garment, "vehicle": _read_vehicle, "part": _read_piece, "figure": _read_figure, "mockup": _read_mockup}[src["kind"]](cfg, src, progress)
    keep = {k: src[k] for k in ("kind", "path", "project", "item", "colorway") if src.get(k)}
    return {**got, "source": {**keep, "linked": True, "sig": got["sig"], **{k: got[k] for k in ("faces", "about", "palette", "color", "brand", "fp", "bodies") if got.get(k)}}}


def add(doc: dict, blobs, got: dict) -> tuple[str, list[str]]:
    return MI.add_scene_model(doc, blobs, got["scene"], got["name"], got["source"]), got["notes"]


def source(doc: dict, mid: str) -> dict:
    return doc["models"][mid]["source"]


def state(cfg: str, doc: dict, mid: str) -> str:
    """ok | modified | missing | copied. No simula ni pinta nada: compara lo que se vería."""
    s = doc["models"][mid].get("source") or {}
    if s.get("kind") not in KINDS:
        return MI.state(doc, mid)
    if not s.get("linked"):
        return "copied"
    try:
        sig = _now(cfg, s)
    except (LookupError, OSError, ValueError, TypeError):
        return "missing"
    return "ok" if sig == s.get("sig") else "modified"


def _same_bodies(doc: dict, mid: str, new: dict) -> None:
    """Una pieza de FORMS: cada cuerpo sigue siendo el suyo aunque se llame de otra forma («Pieza» pasa a «Cuerpo 1» al hacer otro).
    `new` = {sitio en la escena: el id del cuerpo en FORMS}. Sin esto, lo puesto aquí se perdía, o pasaba al de al lado al borrar uno."""
    nodes = [n for n in doc["nodes"] if n.get("model") == mid and n["id"] != doc["models"][mid]["root"]]
    old = source(doc, mid).get("bodies")
    if not old:                                                                # de antes de guardarlo: solo se sabe si había uno
        if [n.get("src") for n in nodes] != ["Pieza#1"]:
            return
        old = {"Pieza#1": next(iter(new.values()))}
    at = {i: p for p, i in new.items()}
    for n in nodes:
        i = old.get(n.get("src"))
        if i:
            n["src"] = at.get(i) or f"ya no está/{n['src']}"


def update(doc: dict, blobs, mid: str, got: dict | None = None) -> list[str]:
    """Trae lo de ahora. `got` = lo de `read`; en un archivo importado no hace falta."""
    if got is None:
        return MI.update(doc, blobs, mid)
    if source(doc, mid).get("kind") == "mockup":            # las de antes se llamaban todas «pieza»: lo cambiado en ellas las sigue, por su orden
        old = [n for n in doc["nodes"] if n.get("model") == mid and n["id"] != doc["models"][mid]["root"]]
        new = list(MI._paths(got["scene"]["nodes"]).values())
        if len(old) == len(new) and all(str(n.get("src")).startswith("pieza") for n in old):
            for n, s in zip(old, new):
                n["src"] = s
    if got["source"].get("bodies"):
        _same_bodies(doc, mid, got["source"]["bodies"])
    gone = MI.replace(doc, blobs, mid, got["scene"])
    doc["models"][mid]["source"] = got["source"]
    return got["notes"] + [f"Ya no está «{g}»." for g in gone]


def unlink(doc: dict, mid: str) -> None:
    """Se queda como está y deja de avisar."""
    source(doc, mid)["linked"] = False
