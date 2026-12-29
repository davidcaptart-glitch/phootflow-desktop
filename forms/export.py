"""Mallas de una pieza: leerlas del motor, comprobarlas, y escribir y leer STL y 3MF (sin Qt). Lo que decide qué se guarda, en qué formato
y lo comprueba es `forms.out`; `export(engine, pieza, ruta)` es su entrada para una pieza suelta.
"""
from __future__ import annotations

import os
import struct
import zipfile
from xml.etree import ElementTree as ET

import numpy as np

from . import doc as D

WELD = 1e-6                                  # mm: dos caras comparten los puntos de su arista
NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"


class ExportError(RuntimeError):
    pass


# ---------------------------------------------------------------------------------------------- mallas
def join(meshes: list) -> tuple[np.ndarray, np.ndarray]:
    """Varias mallas en una, sin soldar unas con otras: dos cuerpos que se tocan siguen siendo dos."""
    at = np.cumsum([0, *(len(p) for p, _ in meshes[:-1])])
    return np.vstack([p for p, _ in meshes]), np.vstack([t + k for (_, t), k in zip(meshes, at)])


def read_bodies(path: str, head: dict, faces: list[int]) -> list:
    """Una malla por cuerpo; `faces` = cuántas caras tiene cada uno."""
    at = np.cumsum([0, *faces])
    return [read_mesh(path, {**head, "faces": head["faces"][a:b]}) for a, b in zip(at, at[1:])]


def read_mesh(path: str, head: dict) -> tuple[np.ndarray, np.ndarray]:
    """Lo que escribe `occt_ops.mesh` en doble precisión → (puntos soldados, triángulos)."""
    with open(path, "rb") as f:
        raw = f.read()
    pos, tri, n = [], [], 0
    for h in head["faces"]:
        if h is None:
            raise ExportError("Una cara de esta pieza no se ha podido convertir en triángulos. En STEP o IGES sí puede salir")
        k, t, w = h["nodes"], h["tris"], 8 if head.get("f64") else 4
        pos.append(np.frombuffer(raw, f"<f{w}", k * 3, h["at"]).reshape(-1, 3).astype(float))
        tri.append(np.frombuffer(raw, "<u4", t * 3, h["at"] + k * 6 * w).reshape(-1, 3).astype(np.int64) + n)
        n += k
    return weld(np.vstack(pos), np.vstack(tri))


def weld(pos: np.ndarray, tri: np.ndarray, tol: float = WELD) -> tuple[np.ndarray, np.ndarray]:
    """Une los puntos que están en el mismo sitio y quita los triángulos que se quedan sin superficie."""
    if not len(pos):
        return pos, tri
    _, first, inv = np.unique(np.round(pos / tol).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    t = inv.reshape(-1)[tri]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])]
    return pos[first], t


def check(pos: np.ndarray, tri: np.ndarray) -> dict:
    """¿Es una malla cerrada? Cada lado, una vez en cada sentido. Volumen por el teorema de la divergencia."""
    if not len(tri):
        return {"closed": False, "open_edges": 0, "volume": 0.0, "tris": 0}
    e = np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    n = int(tri.max()) + 1
    go, back = np.sort(e[:, 0] * n + e[:, 1]), np.sort(e[:, 1] * n + e[:, 0])
    bad = int((go != back).sum()) + int((np.diff(go) == 0).sum())
    a, b, c = (pos[tri[:, k]] - pos.mean(axis=0) for k in range(3))
    return {"closed": bad == 0, "open_edges": bad, "volume": float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6),
            "tris": len(tri), "bbox": [pos.min(axis=0).tolist(), pos.max(axis=0).tolist()]}


def write_stl(path: str, pos: np.ndarray, tri: np.ndarray) -> None:
    v = pos[tri].astype("<f4")
    n = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
    rec = np.zeros(len(tri), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, v
    with open(path, "wb") as f:
        f.write(b"PhootFlow (mm)".ljust(80, b" ") + struct.pack("<I", len(tri)) + rec.tobytes())


def read_stl(path: str, tris: list[int] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """`tris` = los triángulos de cada cuerpo, si hay varios: se sueldan por separado."""
    with open(path, "rb") as f:
        raw = f.read()
    n = struct.unpack_from("<I", raw, 80)[0]
    if len(raw) != 84 + 50 * n:
        raise ExportError("El STL no está entero")
    rec = np.frombuffer(raw, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")], offset=84)
    # float32: puntos idénticos en el archivo, no solo cercanos
    at, out = np.cumsum([0, *(tris or [n])]), []
    for a, b in zip(at, at[1:]):
        pos, inv = np.unique(rec["v"][a:b].reshape(-1, 3), axis=0, return_inverse=True)
        out.append((pos.astype(float), inv.reshape(-1, 3).astype(np.int64)))
    return join(out)


def write_3mf(path: str, meshes: list, name: str, names: list[str] | None = None) -> None:
    """Un objeto por cuerpo."""
    model = ET.Element("model", {"unit": "millimeter", "xml:lang": "es-ES", "xmlns": NS})
    ET.SubElement(model, "metadata", {"name": "Title"}).text = name
    ET.SubElement(model, "metadata", {"name": "Application"}).text = "PhootFlow"
    res, build = ET.SubElement(model, "resources"), ET.SubElement(model, "build")
    for i in range(1, len(meshes) + 1):
        obj = ET.SubElement(res, "object", {"id": str(i), "type": "model", "name": names[i - 1] if names else name if len(meshes) == 1 else f"{name} {i}"})
        ET.SubElement(obj, "mesh")
        ET.SubElement(build, "item", {"objectid": str(i)})
    body = ET.tostring(model, encoding="unicode")
    for pos, tri in meshes:
        vs = "".join(f'<vertex x="{x:.9g}" y="{y:.9g}" z="{z:.9g}"/>' for x, y, z in pos.tolist())
        ts = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tri.tolist())
        body = body.replace("<mesh />", f"<mesh><vertices>{vs}</vertices><triangles>{ts}</triangles></mesh>", 1)
    pack_3mf(path, '<?xml version="1.0" encoding="UTF-8"?>\n' + body)


def pack_3mf(path: str, body: str, textures: dict | None = None) -> None:
    """El paquete de un 3MF con su documento ya escrito y sus texturas PNG ({ruta: bytes})."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.'
                   'openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/'
                   'vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/'
                   'vnd.ms-package.3dmanufacturing-3dmodel+xml"/>' + ('<Default Extension="png" ContentType="image/png"/>' if textures else "") + '</Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.'
                   'openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" '
                   'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", body)
        if textures:
            z.writestr("3D/_rels/3dmodel.model.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                       'relationships">' + "".join(f'<Relationship Target="{at}" Id="tex{i}" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dtexture"/>'
                                                   for i, at in enumerate(textures)) + '</Relationships>')
            for at, data in textures.items():
                z.writestr(at.lstrip("/"), data, zipfile.ZIP_STORED)


def read_3mf(path: str) -> tuple[np.ndarray, np.ndarray]:
    """Solo para comprobar lo que escribimos (en mm)."""
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("3D/3dmodel.model"))
    if root.get("unit") != "millimeter":
        raise ExportError("El 3MF no está en milímetros")
    q = "{" + NS + "}"
    return join([(np.array([[float(v.get(k)) for k in "xyz"] for v in m.iter(q + "vertex")]),
                  np.array([[int(t.get(k)) for k in ("v1", "v2", "v3")] for t in m.iter(q + "triangle")], np.int64)) for m in root.iter(q + "mesh")])


# ---------------------------------------------------------------------------------------------- roscas
HELIX_SECONDS = 300.0                                          # lo que se deja al motor si hay hélices: 50 tardan unos 20 s


def helices(part: dict) -> int:
    """Cuántos agujeros de la receta llevan la rosca modelada (sin contar sus copias)."""
    return sum(not f.get("off") and (f["type"] == "cap" or
                                    f["type"] in ("hole", "thread") and (f.get("thread") or {}).get("make") == "model") for f in part["features"])


def threads_say(marks: list[dict], kind: str = "") -> list[str]:
    """Qué roscas viajan en el archivo y cuáles no, para decirlo siempre que haya alguna."""
    def names(ms):
        n = {}
        for m in ms:
            n[m["label"]] = n.get(m["label"], 0) + 1
        return ", ".join(f"{k} de {lb}" if k > 1 else lb for lb, k in n.items())
    out = []
    tap, model = ([m for m in marks if m["make"] == k] for k in ("tap", "model"))
    if tap:
        some = {bool(m.get("out")) for m in tap}
        what = "el cilindro a su medida" if some == {True} else "el agujero de su broca" if some == {False} else "el agujero de su broca o el cilindro a su medida"
        out.append(f"Roscas para el taller ({names(tap)}): NO van en la geometría, solo {what}. Dile al taller qué rosca lleva cada uno."
                   + (" Si es para imprimir en 3D, cámbialas a «Modelada»." if kind in ("STL", "3MF") else ""))
    if model:
        out.append(f"Roscas modeladas ({names(model)}): la hélice va en la geometría.")
    return out + turned_say(marks)


def turned_say(marks: list[dict]) -> list[str]:
    """Las roscas modeladas que un reflejo de la pieza entera ha dado la vuelta: se dice siempre, no solo al exportar."""
    wrong = [m for m in marks if m["left"] != m["want"]]
    if not wrong:
        return []
    names = ", ".join(sorted({m["label"] for m in wrong}))
    return [f"¡Ojo! Al reflejar la pieza entera, {len(wrong)} {'rosca modelada ha' if len(wrong) == 1 else 'roscas modeladas han'} quedado al revés ({names}): "
            "su tornillo no entra. Refleja solo la operación del agujero y saldrá con su mano."]


# ---------------------------------------------------------------------------------------------- exportar
def export(engine, doc: dict, path: str, deflection: float = 0.02, angle: float = 8.0, progress=None,
           common: dict | None = None, files: str | None = None, cancel=None) -> dict:
    """Una pieza suelta (`doc` = la pieza, no el documento) a cualquiera de los formatos de `forms.out`."""
    from . import out
    return out.save(engine, {"name": doc.get("name") or "Pieza", "copies": None, "parts": [out._one("p", doc, common, files)]}, path, deflection, angle, progress, cancel)
