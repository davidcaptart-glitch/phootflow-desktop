"""Cargadores de mallas sin dependencias nuevas (`json` + `struct` + numpy). Sin Qt.

- `load_glb(ruta)`: glTF 2.0 binario. Nodos con su transformación (matriz o TRS) aplicada en cascada, mallas de
  triángulos (modo 4) con posiciones, normales e índices de 8/16/32 bits; los buffers externos y las primitivas que
  no son triángulos se cuentan en `skipped` y no se cargan. El contenedor lo lee `render3d.glb`. Sin texturas ni
  materiales (el aspecto lo pone quien carga); con ellos, `render3d.scene_glb`.
- `load_obj(ruta)`: OBJ con grupos (`g`/`o`), caras de 3 o más vértices (en abanico) e índices negativos.

Ambos devuelven `{"nodes": {nombre: {"pos": (n, 3), "nrm": (n, 3) o None, "tri": (m, 3)}}, "skipped": [...]}` en
las unidades del archivo (glTF: metros). Nunca ejecutan nada del archivo ni siguen rutas fuera de él.
"""
from __future__ import annotations

import numpy as np

from render3d import glb as GLB
from textos import claro

MAX_BYTES = GLB.MAX_BYTES
LoadError = GLB.GlbError


def _accessor(gl: dict, binchunk: bytes, i: int) -> np.ndarray:
    arr = GLB.accessor_array(gl, binchunk, i)
    return arr.astype(np.float64 if arr.dtype.kind == "f" else np.int64)


def _node_matrix(n: dict) -> np.ndarray:
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T          # glTF guarda por columnas
    m = np.eye(4)
    t = n.get("translation", [0, 0, 0])
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    s = n.get("scale", [1, 1, 1])
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m[:3, :3] = r * np.asarray(s, float)
    m[:3, 3] = t
    return m


def load_glb(path: str) -> dict:
    with open(path, "rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise LoadError("archivo demasiado grande")
    return parse_glb(data)


def parse_glb(data: bytes) -> dict:
    gl, binchunk = GLB.read(data, strict=False)
    try:
        return _nodes_of(gl, binchunk)
    except (KeyError, IndexError, TypeError, RecursionError) as e:
        raise LoadError(f"glTF mal formado ({type(e).__name__})") from None


def _nodes_of(gl: dict, binchunk: bytes) -> dict:
    nodes, skipped = {}, []
    scene = gl.get("scenes", [{}])[gl.get("scene", 0)] if gl.get("scenes") else {"nodes": list(range(len(gl.get("nodes", []))))}
    seen = set()

    def walk(i, parent):
        if i in seen:                       # un ciclo en el árbol: el archivo está mal
            raise LoadError("árbol de nodos con ciclos")
        seen.add(i)
        n = gl["nodes"][i]
        m = parent @ _node_matrix(n)
        if "mesh" in n:
            name = n.get("name") or gl["meshes"][n["mesh"]].get("name") or f"node{i}"
            pos_all, nrm_all, tri_all, base = [], [], [], 0
            for pr in gl["meshes"][n["mesh"]].get("primitives", []):
                if pr.get("mode", 4) != 4 or "POSITION" not in pr.get("attributes", {}):
                    skipped.append(f"{name}: primitiva no triangular")
                    continue
                try:
                    p = _accessor(gl, binchunk, pr["attributes"]["POSITION"])[:, :3]
                    nr = (_accessor(gl, binchunk, pr["attributes"]["NORMAL"])[:, :3]
                          if "NORMAL" in pr["attributes"] else None)
                    idx = (_accessor(gl, binchunk, pr["indices"]).reshape(-1) if "indices" in pr
                           else np.arange(len(p)))
                except (LoadError, KeyError, IndexError) as ex:
                    skipped.append(f"{name}: {claro(ex)}")
                    continue
                if len(idx) % 3 or (len(idx) and (idx.min() < 0 or idx.max() >= len(p))):
                    skipped.append(f"{name}: índices no válidos")
                    continue
                pw = (np.c_[p, np.ones(len(p))] @ m.T)[:, :3]
                pos_all.append(pw)
                if nr is not None:
                    nm = np.linalg.inv(m[:3, :3]).T
                    nw = nr @ nm.T
                    nw /= np.maximum(np.linalg.norm(nw, axis=1, keepdims=True), 1e-12)
                    nrm_all.append(nw)
                else:
                    nrm_all.append(None)
                tri_all.append(idx.reshape(-1, 3) + base)
                base += len(p)
            if pos_all:
                key, k = name, 2
                while key in nodes:
                    key, k = f"{name}.{k}", k + 1
                nodes[key] = {"pos": np.vstack(pos_all),
                              "nrm": None if any(x is None for x in nrm_all) else np.vstack(nrm_all),
                              "tri": np.vstack(tri_all).astype(np.int64)}
        for c in n.get("children", []):
            walk(c, m)

    for i in scene.get("nodes", []):
        walk(i, np.eye(4))
    return {"nodes": nodes, "skipped": skipped}


def load_obj(path: str) -> dict:
    vs, groups, order, cur = [], {}, [], "default"
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            p = line.split()
            if not p:
                continue
            if p[0] == "v" and len(p) >= 4:
                vs.append([float(p[1]), float(p[2]), float(p[3])])
            elif p[0] in ("g", "o"):
                cur = " ".join(p[1:]) or "default"
            elif p[0] == "f" and len(p) >= 4:
                ids = []
                for tok in p[1:]:
                    k = int(tok.split("/")[0])
                    ids.append(k - 1 if k > 0 else len(vs) + k)
                if cur not in groups:
                    groups[cur] = []
                    order.append(cur)
                for j in range(1, len(ids) - 1):
                    groups[cur].append((ids[0], ids[j], ids[j + 1]))
    V = np.array(vs, float).reshape(-1, 3)
    nodes = {}
    for g in order:
        t = np.array(groups[g], np.int64).reshape(-1, 3)
        if len(t) == 0 or t.min() < 0 or t.max() >= len(V):
            continue
        used, inv = np.unique(t.reshape(-1), return_inverse=True)
        nodes[g] = {"pos": V[used], "nrm": None, "tri": inv.reshape(-1, 3)}
    return {"nodes": nodes, "skipped": []}


def load(path: str) -> dict:
    ext = path.lower().rsplit(".", 1)[-1]
    if ext == "glb":
        return load_glb(path)
    if ext == "obj":
        return load_obj(path)
    raise LoadError(f"formato .{ext} no admitido (glb u obj)")


def vertex_normals(pos: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Normales por vértice (suma de las de sus triángulos, ponderadas por área)."""
    n = np.zeros_like(pos, dtype=float)
    if len(tri):
        fn = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
        for k in range(3):
            np.add.at(n, tri[:, k], fn)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    return np.where(ln > 1e-12, n / np.maximum(ln, 1e-12), np.array([0.0, 1.0, 0.0]))


def write_glb(path: str, nodes: dict) -> None:
    """glTF binario mínimo (posiciones e índices, un nodo por malla): para pruebas e intercambio."""
    w = GLB.Writer(scene=0, scenes=[{"nodes": []}], nodes=[], meshes=[])
    for name, nd in nodes.items():
        pos = np.asarray(nd["pos"], np.float32)
        att = {"POSITION": w.accessor(pos, "VEC3", GLB.ARRAY_BUFFER, minmax=True)}
        mesh = w.add("meshes", {"name": name, "primitives": [{"attributes": att,
                                                              "indices": w.indices(nd["tri"], len(pos))}]})
        w.gl["scenes"][0]["nodes"].append(w.add("nodes", {"name": name, "mesh": mesh}))
    GLB.write(path, w.bytes())
