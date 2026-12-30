"""Una pieza de la persona, de principio a fin: tres mallas cada vez más finas, el cálculo con cada una y si se puede dar por bueno (D-552). Sin Qt.

`study` hace el cálculo (en el proceso aparte: `python -m engineering.strength <carpeta>`); `Job` lo lanza desde PhootFlow, va diciendo por dónde va y lo cancela. Lo que
falta por instalar lo dice `missing`. Unidades: N, mm, MPa; la fuerza en los ejes de la pieza."""
from __future__ import annotations

import importlib.util
import json
import math
import os
import subprocess
import sys
import threading

import numpy as np

import engineering.mesher as MS
import engineering.trust as TR

NEEDS = (("scipy", "SciPy"), ("skfem", "scikit-fem"), ("pyamg", "pyamg"), ("pytetwild", "pytetwild"))
FINER = 1.5                                            # cada malla, con los lados vez y media más cortos
LEVELS = {"fast": ("Rápida", 25_000), "normal": ("Media", 70_000), "fine": ("Fina", 180_000)}      # tetraedros que se buscan en la más fina
MOST = 320_000                                         # más, ni se intenta
MB = 9000
VERSION = "1"                                          # subirla si cambian las cifras
AROUND = .04                                           # lo que se aparta alrededor de una sujeción o de una fuerza, por el tamaño de la pieza


def missing() -> list[str]:
    """Las piezas que faltan. En el .exe no hay otro Python con que lanzarlo."""
    if getattr(sys, "frozen", False):
        return [n for _m, n in NEEDS]
    return [n for m, n in NEEDS if importlib.util.find_spec(m) is None]


def version() -> str:
    """La del cálculo, sin cargar sus bibliotecas: si cambia, los resultados de antes no valen."""
    return VERSION


def _faces(part, mesh, item: dict, eps: float) -> tuple:
    """Las caras de la malla de una sujeción o de una fuerza."""
    pos, tri = part
    f, c, n, a = mesh
    if "point" in item:                                # en un punto: la cara más cercana y nada más
        return f[[int(((c - np.asarray(item["point"], float)) ** 2).sum(1).argmin())]]
    chosen = np.unique(np.concatenate([MS.face(pos, tri, int(s)) for s in item.get("seeds") or [item["seed"]]]))
    got = MS.on_faces(c, n, pos, tri, chosen, 3 * eps)
    want = float(MS.normals(pos, tri)[1][chosen].sum())
    have = float(a[got].sum())
    if not len(got) or abs(have / want - 1) > .15:
        raise RuntimeError("Con esta malla no se reconoce una de las caras elegidas.")
    return f[got]


def study(pos, tri, material: dict, holds: list, forces: list, level: str = "normal", tell=lambda v, t: None) -> dict:
    """`holds` = [{seed | seeds}] caras quietas; `forces` = [{seed | seeds | point, force: [x, y, z]}]. `seed` = un triángulo de la pieza (ya cosida, `mesher.weld`)."""
    import engineering.solver as S
    if not holds or not forces:
        raise S.Loose("Falta dónde se sujeta la pieza." if not holds else "Falta qué fuerza lleva.")
    pos, tri = np.asarray(pos, float), np.asarray(tri, np.int64)
    size = float(np.ptp(pos, axis=0).max())
    eps = MS.EPS * float(np.linalg.norm(np.ptp(pos, axis=0)))
    want = LEVELS[level][1]
    edge = (abs(MS.volume(pos, tri)) / (.12 * want)) ** (1 / 3) * FINER ** 2
    peaks, calm, info, done = [], [], [], None
    for i in range(3):
        a = i / 3
        tell(a, f"Malla {i + 1} de 3")
        p, t = MS.tets(pos, tri, edge)
        if len(t) > MOST:
            if i < 2:
                raise RuntimeError("La pieza tiene demasiado detalle para calcularla entera. Quita grabados, roscas o redondeos pequeños.")
        mesh = S.make_mesh(p, t)
        out = S.outer(mesh)
        fixed = [_faces((pos, tri), out, h, eps) for h in holds]
        loads = []
        area = dict(zip(out[0].tolist(), out[3].tolist()))
        for f in forces:
            facets = _faces((pos, tri), out, f, eps)
            q = np.asarray(f["force"], float) / sum(area[k] for k in facets.tolist())
            loads.append((facets, lambda x, _n, q=q: np.multiply.outer(q, np.ones(x.shape[1:]))))
        tell(a + .1, f"Cálculo {i + 1} de 3")
        done = S.solve(mesh, material["young"], material["poisson"], [(f, (0, 1, 2), 0) for f in fixed], loads, lambda v, a=a: tell(a + .1 + .23 * v, f"Cálculo {i + 1} de 3"))
        vm = done.mises
        away = _away(mesh, [*fixed, *(g for g, _f in loads)], AROUND * size)
        peaks.append(float(vm.max()))
        calm.append(float(vm[away].max()) if away.any() else math.nan)
        info.append({"tets": int(len(t)), "unknowns": done.unknowns, "edge": float(edge)})
        if i < 2:                                      # el tamaño de la siguiente, con lo que ha salido de verdad: una pared fina pide más
            grow = min(FINER ** 3, (want / len(t)) ** (1 / (2 - i)))
            edge /= max(1.2, grow ** (1 / 3)) if len(t) * 1.2 ** 3 < MOST else 1.2
    top = float(np.linalg.norm(done.move, axis=1).max())
    limit = material.get("limit")
    base = dict(loads=tuple(done.loads), reactions=tuple(done.reactions), move=top, size=size, limit=limit, applied=done.applied)
    away = _away(mesh, [*fixed, *(g for g, _f in loads)], AROUND * size)
    where = int(vm.argmax())
    calm_at = int(np.where(away, vm, -1).argmax())
    # Que la cifra cambie poco al afinar no basta: la malla no sale igual cada vez y puede parecerlo por casualidad. Donde se sabe por la forma que no se asienta, no vale.
    sharp = MS.corners(pos, tri)
    inner = lambda k: MS.to_lines(mesh.p[:, k], sharp) < max(1.5 * info[-1]["edge"], 5 * eps)
    spots = {"top": "corner" if inner(where) else "" if away[where] else "hold", "calm": "corner" if inner(calm_at) else ""}
    names = {"corner": ("una esquina viva hacia dentro",), "hold": ("el borde de una sujeción o de una fuerza",), "": ()}
    whole = TR.judge(TR.Measured(peaks=tuple(peaks), singular=names[spots["top"]], **base))
    f = mesh.boundary_facets()
    used, faces = np.unique(mesh.facets[:, f], return_inverse=True)
    faces = faces.reshape(3, -1).T
    q = mesh.p[:, mesh.facets[:, f]]
    n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0], axis=0)
    turn = np.einsum("ij,ij->j", n, q.mean(1) - mesh.p[:, mesh.t[:, mesh.f2t[0, f]]].mean(1)) < 0
    faces[turn] = faces[turn][:, [0, 2, 1]]
    rest = TR.judge(TR.Measured(peaks=tuple(calm), singular=names[spots["calm"]], **base))
    pick, faces = _smooth(mesh.p[:, used].T, faces)
    used = used[pick]
    return {"verdict": whole, "rest": rest, "peaks": peaks, "calm": calm, "spots": spots, "move": top, "meshes": info, "volume": float(abs(MS.volume(pos, tri))),
            "top_at": mesh.p[:, where].tolist(), "calm_at": mesh.p[:, calm_at].tolist(), "loads": done.loads.tolist(), "reactions": done.reactions.tolist(),
            "pos": mesh.p[:, used].T, "tri": faces, "moves": done.move[used], "mises": vm[used], "away": away[used], "engine": VERSION}


def _smooth(pos, tri) -> tuple[np.ndarray, np.ndarray]:
    """(de qué punto sale cada uno, triángulos): en una arista viva cada lado lleva sus puntos, para que se vea recta."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    n, _a = MS.normals(pos, tri)
    e = np.sort(np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    who = np.tile(np.arange(len(tri)), 3)
    o = np.lexsort((e[:, 1], e[:, 0]))
    e, who = e[o], who[o]
    k = np.flatnonzero((e[:-1] == e[1:]).all(1))
    a, b = who[k], who[k + 1]
    ok = np.einsum("ij,ij->i", n[a], n[b]) > MS.SMOOTH
    side = connected_components(coo_matrix((np.ones(ok.sum()), (a[ok], b[ok])), (len(tri), len(tri))), directed=False)[1]
    both, new = np.unique(np.stack([tri.ravel(), np.repeat(side, 3)], 1), axis=0, return_inverse=True)
    return both[:, 0], new.reshape(-1, 3)


def _away(mesh, groups, far: float) -> np.ndarray:
    """Los puntos a más de `far` de cualquier sujeción o fuerza."""
    from scipy.spatial import cKDTree
    k = np.unique(np.concatenate([mesh.facets[:, g].ravel() for g in groups]))
    return cKDTree(mesh.p[:, k].T).query(mesh.p.T)[0] > far


# ------------------------------------------------------------------ el proceso aparte
BIG = ("pos", "tri", "moves", "mises", "away")


def work(folder: str) -> int:
    """Lo que hace el proceso: lee el encargo, calcula y deja el resultado en la misma carpeta."""
    say = lambda **k: print(json.dumps(k), flush=True)
    with open(os.path.join(folder, "encargo.json"), encoding="utf-8") as f:
        job = json.load(f)
    with np.load(os.path.join(folder, "pieza.npz")) as z:
        pos, tri = z["pos"], z["tri"]
    try:
        r = study(pos, tri, job["material"], job["holds"], job["forces"], job["level"], lambda v, t: say(at=round(v, 3), text=t))
    except (ValueError, RuntimeError) as e:            # lo que se puede explicar
        say(error=str(e))
        return 1
    except MemoryError:
        say(error="No hay memoria para una malla tan fina. Prueba con «Rápida».")
        return 1
    np.savez(os.path.join(folder, "resultado.npz"), **{k: r[k] for k in BIG})
    small = {k: v for k, v in r.items() if k not in BIG}
    for k in ("verdict", "rest"):
        v = small[k]
        small[k] = {"ok": v.ok, "why": list(v.why), "change": v.change, "margin": v.margin}
    say(done=small)
    return 0


class Job:
    """Un cálculo en marcha. `tell(hecho, texto)` desde otro hilo; `run` espera y devuelve el resultado, o lanza `RuntimeError` con el motivo («Cancelado.» si se ha cancelado)."""

    def __init__(self, pos, tri, material: dict, holds: list, forces: list, level: str = "normal", tell=lambda v, t: None):
        import temporales
        self.folder, self.tell = temporales.carpeta("pf_calculo_"), tell
        self._p, self._job, self._off, self._lock = None, None, False, threading.Lock()
        with open(os.path.join(self.folder, "encargo.json"), "w", encoding="utf-8") as f:
            json.dump({"material": material, "holds": holds, "forces": forces, "level": level}, f)
        np.savez(os.path.join(self.folder, "pieza.npz"), pos=np.asarray(pos, float), tri=np.asarray(tri, np.int64))

    def cancel(self) -> None:
        with self._lock:
            self._off = True
            self._stop()

    def _stop(self) -> None:
        if self._p is not None and self._p.poll() is None:
            self._p.kill()

    def run(self) -> dict:
        import shutil
        gone = missing()
        try:
            if gone:
                raise RuntimeError("Falta instalar " + ", ".join(gone) + ".")
            return self._run()
        finally:
            shutil.rmtree(self.folder, ignore_errors=True)

    def _run(self) -> dict:
        from forms.engine import job_object                # lo mata al cerrarse PhootFlow y le pone techo de memoria (solo Windows)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = {**os.environ, "OMP_NUM_THREADS": str(MS.THREADS), "OPENBLAS_NUM_THREADS": str(MS.THREADS), "PYTHONIOENCODING": "utf-8"}
        with self._lock:
            if self._off:
                raise RuntimeError("Cancelado.")
            self._p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "engineering.strength", self.folder], cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self._job = job_object(int(self._p._handle), MB) if os.name == "nt" else None
        got, bad = None, ""
        try:
            with self._p.stdout as lines:
                for line in lines:
                    try:
                        d = json.loads(line)
                    except ValueError:                 # lo que escriban las bibliotecas
                        continue
                    if "at" in d:
                        self.tell(d["at"], d["text"])
                    got, bad = d.get("done", got), d.get("error", bad)
            self._p.wait()
        finally:
            self._stop()
            if self._job:
                self._job[0].CloseHandle(self._job[1])
        if self._off:
            raise RuntimeError("Cancelado.")
        if got is None:
            raise RuntimeError(bad or "El cálculo se ha parado solo, quizá por falta de memoria. Tu proyecto está intacto. Prueba con «Rápida».")
        with np.load(os.path.join(self.folder, "resultado.npz")) as z:
            return {**got, **{k: z[k] for k in BIG}}


if __name__ == "__main__":
    sys.exit(work(sys.argv[1]))
