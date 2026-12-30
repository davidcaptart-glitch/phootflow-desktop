"""«Guardar para otros programas» (D-288; sin Qt): una pieza, una pieza soldada o un ensamblaje a STEP AP242, IGES, STL, 3MF, OBJ o GLB, y
**volver a leer lo escrito** antes de darlo por bueno.

    save(engine, tree(doc, carpeta), "caja.step") → informe {format, path, files, bodies, volume, back, error, say, threads, warnings, bytes}

Lo que viaja es el resultado: las operaciones, las cotas y las uniones se quedan en PhootFlow (`ABOUT` lo dice de cada formato). STEP e IGES
llevan sólidos exactos; los demás, triángulos a menos de `deflection` mm. Se comprueba sólido a sólido: cuántos son, su volumen, dónde están y, donde
el formato los lleva, su nombre y su color. Si algo no cuadra, `ExportError` y el archivo que hubiera sigue como estaba.
"""
from __future__ import annotations

import errno
import os
import shutil
import tempfile

import temporales
import numpy as np

from . import colors as CO
from . import doc as D
from . import kinds as K
from . import weld as WE
from .export import HELIX_SECONDS, ExportError, check, helices, join, read_3mf, read_bodies, read_stl, threads_say, write_3mf, write_stl

FORMATS = {".step": "STEP", ".stp": "STEP", ".igs": "IGES", ".iges": "IGES", ".stl": "STL", ".3mf": "3MF", ".obj": "OBJ", ".glb": "GLB"}
# (formato, extensión, para qué sirve, qué se pierde): lo que se enseña al elegir
ABOUT = (
    ("STEP", ".step", "Para seguir en otro programa de CAD o mandarlo al taller. Sólidos exactos, con nombres, colores y las copias de un ensamblaje.",
     "Los pasos con los que la hiciste no viajan: allí llega como un sólido terminado."),
    ("IGES", ".igs", "Para programas y máquinas que no leen STEP. Sólidos exactos, con su color.",
     "No viajan los pasos, el material ni el árbol del ensamblaje: van las piezas sueltas en su sitio, con el nombre sin acentos."),
    ("STL", ".stl", "Para imprimir en 3D. Solo la forma, en triángulos.", "Se pierden los pasos, los nombres, los colores y las curvas exactas. No dice que está en milímetros."),
    ("3MF", ".3mf", "Para imprimir en 3D, mejor que STL: dice que está en milímetros y separa y nombra cada cuerpo.", "Se pierden los pasos, los colores y las curvas exactas."),
    ("OBJ", ".obj", "Para programas de dibujo y render en 3D. Triángulos con su color, en milímetros.", "Se pierden los pasos y las curvas exactas: no sirve para seguir diseñando la pieza."),
    ("GLB", ".glb", "Para enseñarla en 3D en una web, un móvil o un programa de render.", "Se pierden los pasos y las curvas exactas: no sirve para fabricar."),
)
EXACT = ("STEP", "IGES")


# ---------------------------------------------------------------------------------------------- qué se guarda
def _one(pid: str, part: dict, common: dict, files: str, name: str = "") -> dict:
    from . import materials as FM
    if D.skins(part):
        raise ExportError(f"«{name or part.get('name') or 'Pieza'}»: {D.OPEN[0].lower()}{D.OPEN[1:]}")
    m = part.get("material") or ""
    density = FM.densities(None, part).get(m)
    look = {"color": part.get("color"), "features": [{"id": f["id"]} for f in part["features"]], "paint": CO.paint(part), "groups": CO.groups(part)}
    tinted = any(look["paint"].values()) or any(g["color"] for g in look["groups"])
    return {**({"look": look, "paint": CO.ask(part)} if tinted else {}), "id": pid, "name": name or part.get("name") or "Pieza", "color": part.get("color") or D.COLOR, "material": m, "density": density,
            "bodies": {**(WE.names(part["weld"]) if part.get("weld") else {}), **{f["id"]: f["name"] for f in part["features"] if f.get("name")}}, "steps": D.plan(part, common=common, files=files)["steps"], "helices": helices(part)}


def tree(doc: dict, files: str) -> dict:
    """El documento como lo entiende el motor: cada pieza una vez y, en un ensamblaje, sus copias. `files` = su carpeta."""
    if K.of(doc) != "assembly":
        return {"name": doc["name"], "parts": [_one("p", D.first(doc), doc["params"], files, doc["name"])], "copies": None}
    from . import assembly as A
    if not doc["copies"]:
        raise ExportError("El ensamblaje está vacío")
    names, parts = A.copy_names(doc), []
    for p in doc["parts"]:
        try:
            r = A.recipe(doc, files, p["id"])
        except ValueError as e:
            raise ExportError(str(e)) from None
        parts.append(_one(p["id"], {**r["part"], "color": p["color"], **({"material": p["material"], "mats": {**(r["part"].get("mats") or {}), **(p.get("mats") or {})}} if p.get("own_material") or "material" not in r["part"] else {})}, r["params"], files, p["name"]))
    return {"name": doc["name"], "parts": parts, "copies": [{"part": c["part"], "name": names[c["id"]], "m": c["m"]} for c in doc["copies"]]}


# ---------------------------------------------------------------------------------------------- exactos
def _exact(engine, t: dict, kind: str, path: str, secs, progress, cancel) -> dict:
    fmt = kind.lower()
    r = engine.call("write", {"format": fmt, "name": t["name"], "parts": t["parts"], "copies": t["copies"]}, secs, progress, cancel)
    shutil.copyfile(os.path.join(r["dir"], r["file"]), path)
    back = engine.call("back", {"format": fmt, "path": os.path.abspath(path)}, secs, None, cancel)
    back, kinds = back["solids"], back["kinds"]
    drift = _same(r["solids"], back, kind == "STEP")
    return {"volume": sum(s["volume"] for s in r["solids"]), "back": sum(s["volume"] for s in back), "bodies": r["bodies"], "solids": len(r["solids"]), "back_solids": len(back), "kinds": kinds, "failed": r["failed"], "marks": r["threads"], "drift": drift}


def _same(want: list[dict], got: list[dict], names: bool, tol: float = 2e-3) -> list[str]:
    """Sólido a sólido, en el orden que sea. Una pieza traída cuyas caras no casan del todo cambia un poco de volumen al volver a leerla (0,02 % en
    una real): hasta `tol` sale y se dice; más, no se entrega."""
    drift = []
    if len(want) != len(got):
        raise ExportError(f"Al leer el archivo salen {len(got)} sólidos y son {len(want)}")
    left = list(got)
    for w in want:
        size = max(abs(w["volume"]), 1e-9) ** (1 / 3)
        near = [(abs(g["volume"] - w["volume"]), i) for i, g in enumerate(left) if abs(g["volume"] - w["volume"]) <= tol * abs(w["volume"]) + 1e-9
                  and max(abs(a - b) for a, b in zip(g["center"], w["center"])) <= 1e-3 * size + 1e-4
                  and (not names or g["name"] == w["name"] and g["color"] == w["color"])]
        k = min(near)[1] if near else None
        if k is None:
            raise ExportError(f"«{w['name']}» no se lee igual que se escribió")
        if not left[k].get("valid", True):
            raise ExportError(f"«{w['name']}» no se lee como un sólido válido")
        a, b = w.get("tints") or {}, left[k].get("tints") or {}
        if names and (set(a) != set(b) or any(abs(a[c] - b[c]) > 1e-2 * a[c] + 1e-6 for c in a)):
            raise ExportError(f"Los colores de «{w['name']}» no se leen igual que se escribieron")
        off = abs(left.pop(k)["volume"] / w["volume"] - 1) if w["volume"] else 0
        if off > 1e-4:
            drift.append((off, w["name"]))
    if not drift:
        return []
    many, most = f"«{drift[0][1]}»" if len(drift) == 1 else f"{len(drift)} piezas traídas de fuera", f"{max(drift)[0] * 100:.2f}".replace(".", ",")
    return [f"{many}: el volumen cambia hasta un {most} % al volver a leer el archivo, porque sus caras no casan del todo. Compruébalo en el otro programa"]


# ---------------------------------------------------------------------------------------------- triángulos
def _meshes(engine, t: dict, deflection: float, angle: float, secs, progress, cancel) -> dict:
    """{pieza: {res del motor, bodies: [(nombre, puntos, triángulos)]}}"""
    out = {}
    for n, p in enumerate(t["parts"]):
        r = engine.call("rebuild", {"steps": p["steps"], "paint": p.get("paint"), "topology": True, "mesh": {"deflection": deflection, "angle": angle, "f64": True}}, secs,
                        (lambda v, s="", n=n: progress((n + v) / len(t["parts"]), s)) if progress else None, cancel)
        lost = [f["message"] for f in r["failed"] if f["code"] == "helix"]
        if lost:                                               # nunca se entrega sin rosca lo que se pidió modelado
            raise ExportError(lost[0])
        if not r["body"]:
            raise ExportError(f"«{p['name']}» no tiene volumen")
        if not r["body"]["valid"]:
            raise ExportError(f"El sólido de «{p['name']}» no es válido: no se exporta")
        ms = read_bodies(os.path.join(r["dir"], r["mesh"]["file"]), r["mesh"], [b["faces"] for b in r["bodies"]])
        names = [p["bodies"].get(b["id"]) or (p["name"] if len(ms) == 1 else f"{p['name']} {k}") for k, b in enumerate(r["bodies"], 1)]
        for name, (pos, tri) in zip(names, ms):
            if not check(pos, tri)["closed"]:
                raise ExportError(f"La malla de «{name}» no queda cerrada: no se exporta")
        out[p["id"]] = {"r": r, "bodies": [(name, *m) for name, m in zip(names, ms)]}
    return out


def _placed(t: dict, got: dict) -> list[tuple]:
    """Cada cuerpo en su sitio: [(nombre, puntos, triángulos, color)]"""
    colors, out = {p["id"]: p["color"] for p in t["parts"]}, []
    for c in t["copies"] or [{"part": t["parts"][0]["id"], "name": "", "m": None}]:
        bodies = got[c["part"]]["bodies"]
        m = np.array(c["m"] or D.HERE, float).reshape(3, 4)
        for name, pos, tri in bodies:
            who = name if not c["name"] else c["name"] if len(bodies) == 1 else f"{c['name']} · {name}"
            out.append((who, pos @ m[:, :3].T + m[:, 3], tri, colors[c["part"]]))
    return out


def _scene(t: dict, got: dict) -> dict:
    """Una escena de RENDER: cada pieza una malla y cada copia un objeto."""
    from render3d import scene as SC

    from . import gestures as G
    sc, made = SC.new_scene(), {}
    for p in t["parts"]:
        r = got[p["id"]]["r"]
        s = G.Shown(r).scene(p["color"], apart=True)[0]
        cols = [c for c, _ in G.Shown(r).colors(p["look"], p["color"])] if p.get("look") else []
        plain, mats = next(iter(s["materials"].values())), {}

        def mat(c):
            if c not in mats:
                mats[c] = SC.add_material(sc, {**plain, "color": c, "name": (p["material"] or p["name"]) if c == p["color"].upper() else f"{p['name']} · {CO.name(c)}"})
            return mats[c]
        made[p["id"]] = []
        for n, (name, _, _) in zip(s["nodes"], got[p["id"]]["bodies"]):
            mesh = s["meshes"][n["mesh"]]
            q = mesh["prims"][0]
            q.pop("lines", None)
            mesh["prims"] = [{**x, "mat": mat(c)} for c, x in (G.by_color(q, cols) if cols else [(p["color"].upper(), q)])]
            mid = f"{p['id']}-{n['id']}"
            sc["meshes"][mid] = mesh
            made[p["id"]].append((mid, name, np.array(n["matrix"], float).reshape(4, 4)))
    for c in t["copies"] or [{"part": t["parts"][0]["id"], "name": "", "m": None}]:
        m = np.vstack([np.array(c["m"] or D.HERE, float).reshape(3, 4), [0, 0, 0, 1]])
        for mid, name, up in made[c["part"]]:
            SC.add_node(sc, mid, name if not c["name"] else c["name"] if len(made[c["part"]]) == 1 else f"{c['name']} · {name}", up @ m)
    return sc


def _flat(sc: dict) -> list[dict]:
    """[{name, volume, center}] de una escena, con todo en su sitio, sin fiarse de los nombres."""
    from render3d import scene as SC
    wm, out = SC.world_matrices(sc), []
    for n in sc["nodes"]:
        if not n["mesh"]:
            continue
        ps = sc["meshes"][n["mesh"]]["prims"]
        at = np.cumsum([0, *(len(p["pos"]) for p in ps[:-1])])
        pos, tri = np.vstack([p["pos"] for p in ps]), np.vstack([p["tri"] + k for p, k in zip(ps, at)])
        m = wm[n["id"]]
        col = " ".join(sorted({sc["materials"][p["mat"]]["color"].upper() for p in ps if p.get("mat") in sc["materials"]}))
        out.append({"name": n["name"], "color": col, **_mass(pos @ m[:3, :3].T + m[:3, 3], tri)})
    return out


def _mass(pos, tri) -> dict:
    o = pos.mean(axis=0)
    a, b, c = (pos[tri[:, k]] - o for k in range(3))
    v = np.einsum("ij,ij->i", a, np.cross(b, c)) / 6
    s = float(v.sum())
    return {"volume": s, "center": ((v[:, None] * (a + b + c) / 4).sum(axis=0) / (s or 1) + o).tolist()}


def _triangles(engine, t: dict, kind: str, folder: str, name: str, deflection, angle, secs, progress, cancel) -> tuple[dict, list[str]]:
    got = _meshes(engine, t, deflection, angle, secs, progress, cancel)
    uses = [c["part"] for c in t["copies"]] if t["copies"] else [t["parts"][0]["id"]]
    want = sum(got[k]["r"]["body"]["volume"] for k in uses)
    area = sum(got[k]["r"]["body"]["area"] for k in uses)
    put, path, files = _placed(t, got), os.path.join(folder, name), [name]
    tris = [len(x[2]) for x in put]
    if kind in ("STL", "3MF"):
        ms = [(x[1], x[2]) for x in put]
        if kind == "STL":
            write_stl(path, *join(ms))
            c = check(*read_stl(path, tris))
        else:
            write_3mf(path, ms, t["name"], [x[0] for x in put])
            c = check(*read_3mf(path))
        if not c["closed"] or c["tris"] != sum(tris):
            raise ExportError("Lo escrito no se lee entero")
        back, box = c["volume"], c["bbox"]
        mine = np.vstack([p for p, _ in ms])
        if max(np.abs(mine.min(axis=0) - box[0]).max(), np.abs(mine.max(axis=0) - box[1]).max()) > 1e-4 * max(1.0, float(np.abs(mine).max())):
            raise ExportError("Lo escrito no tiene las mismas medidas")
    else:
        from render3d import glb as GLB
        from render3d import model_import as MI
        from render3d import scene_glb as SG
        sc = _scene(t, got)
        if kind == "GLB":
            GLB.write(path, SG.glb_bytes(sc, t["name"], "PhootFlow FORMS"))
            back_sc, notes = SG.load(path)
        else:
            from sculpt import export as SE                    # el mismo OBJ que saca SCULPT: con su .mtl
            from render3d import scene as SC
            flat, wm = SC.new_scene(), SC.world_matrices(sc)
            flat["materials"] = sc["materials"]
            for n in sc["nodes"]:
                m = wm[n["id"]]
                SC.add_object(flat, [SC.prim(p["pos"] @ m[:3, :3].T + m[:3, 3], p["tri"], p["nrm"] @ m[:3, :3].T, mat=p["mat"]) for p in sc["meshes"][n["mesh"]]["prims"]], n["name"])
            SE._unique(flat)
            sc = flat
            files = SE._write_obj(folder, os.path.splitext(name)[0], SE._safe(folder, os.path.splitext(name)[0]), sc)
            back_sc, notes = MI.load_obj(path)
        if notes:
            raise ExportError("Lo escrito no se lee entero: " + "; ".join(notes))
        a, b = _flat(sc), _flat(back_sc)
        _same(a, b, True, 1e-3)
        back = sum(x["volume"] for x in b)
    limit = max(1e-4, 2 * deflection * area / want)            # los triángulos cortan las curvas
    if abs(back - want) / want > limit:
        raise ExportError(f"Lo escrito no cuadra con la pieza (volumen {f'{back:.3f}'.replace('.', ',')} de {f'{want:.3f}'.replace('.', ',')} mm³)")
    return {"volume": want, "back": back, "bodies": len(put), "solids": sum(got[k]["r"]["body"]["solids"] for k in uses), "tris": sum(tris), "marks": [m for x in got.values() for m in x["r"].get("threads") or []],
            "failed": [{"part": p["name"], **f} for p in t["parts"] for f in got[p["id"]]["r"]["failed"]]}, files


# ---------------------------------------------------------------------------------------------- guardar
def save(engine, t: dict, path: str, deflection: float = 0.02, angle: float = 8.0, progress=None, cancel=None) -> dict:
    ext = os.path.splitext(path)[1].lower()
    if ext not in FORMATS:
        raise ExportError(f"No sé guardar «{ext}». Vale: " + ", ".join(dict.fromkeys(FORMATS.values())))
    kind, n = FORMATS[ext], sum(p["helices"] for p in t["parts"])
    secs = HELIX_SECONDS if n or len(t["parts"]) > 10 else None
    path = os.path.abspath(path)
    if not os.path.isdir(os.path.dirname(path)):
        raise FileNotFoundError(errno.ENOENT, "", os.path.dirname(path))
    tmp = tempfile.mkdtemp(prefix=".phootflow-", dir=os.path.dirname(path))      # al lado: el cambio final es de golpe
    try:
        name, files = os.path.basename(path), [os.path.basename(path)]
        if kind in EXACT:
            got = _exact(engine, t, kind, os.path.join(tmp, name), secs, progress, cancel)
        else:
            if kind == "OBJ":                                  # el .mtl de este mismo OBJ se reconoce por lo que dice dentro
                for f in (name,):
                    if os.path.isfile(path):
                        shutil.copyfile(path, os.path.join(tmp, f))
                for f in os.listdir(os.path.dirname(path)):
                    if f.lower().endswith(".mtl"):
                        open(os.path.join(tmp, f), "wb").close()
            got, files = _triangles(engine, t, kind, tmp, name, deflection, angle, secs, progress, cancel)
        for f in reversed(files):                              # el principal, el último
            os.replace(os.path.join(tmp, f), os.path.join(os.path.dirname(path), f))
    except OSError as e:
        if e.filename and tmp in str(e.filename):              # se dice el archivo del usuario, no el de paso
            e.filename = os.path.join(os.path.dirname(path), os.path.basename(str(e.filename)))
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    marks, failed = got.pop("marks"), got.pop("failed")
    say = got.pop("drift", [])
    if t["copies"] is None and got["bodies"] > 1 and not t.get("weld"):
        say.append(f"Van {got['bodies']} cuerpos sueltos. Si tienen que ser una sola pieza, únelos antes de exportar.")
    return {"format": kind, "path": path, "files": [os.path.join(os.path.dirname(path), f) for f in files], "say": say, "threads": threads_say(marks, kind),
            "warnings": [f"{f['part']} · {f['feature']}: {f['message']}" for f in failed], **got, "closed": True, "error": abs(got["back"] - got["volume"]) / got["volume"],
            "bytes": os.path.getsize(path)}


def package(engine, store, cfg: str, doc: dict, path: str, png: bytes | None = None, step: bool = True, progress=None, cancel=None) -> dict:
    """El archivo de FORMS en una carpeta (`forms.package`), con su sólido en STEP si sale. Si no sale, se guarda igual y se dice en `notes`: la
    receta es lo que manda. `step=False` = sin sólido (versión gratuita)."""
    folder, raw, notes = store.project_dir(cfg, doc["id"]), None, []
    if step:
        tmp = temporales.carpeta("phootflow-step-")
        try:
            r = save(engine, tree(doc, folder), os.path.join(tmp, "solido.step"), progress=progress, cancel=cancel)
            with open(r["path"], "rb") as f:
                raw = f.read()
            notes += [f"El sólido va sin esto, que tiene un fallo: {w}" for w in r["warnings"]]
        except Exception as e:                                 # noqa: BLE001 — cancelar sí para; lo demás no impide guardar
            if getattr(e, "code", "") == "cancelled":
                raise
            notes.append(f"Sin el sólido en STEP: {e}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    man = store.publish(cfg, doc, path, raw, png, notes)
    return {"path": path, "step": raw is not None, "notes": notes, "manifest": man, "bytes": os.path.getsize(path)}
