"""La figura en pantalla mientras se trabaja: solo se rehace la parte que cambia y, al esculpir, solo sus triángulos (sin Qt).

    live = Live()
    sc = live.scene(model)                       # escena de render3d; lo que no ha cambiado son los mismos objetos
    for prim, faces, data in live.moved(pid, sculptor, ids): …      # lo que hay que volver a escribir en la tarjeta

`data` va como lo guarda `render3d.gl.upload`: un vértice por esquina, 12 números (sitio, normal, uv, tangente).
"""
from __future__ import annotations

import cv2
import numpy as np

from render3d import scene as SC
from render3d import uv as UV

from . import mesh as M
from .scene import ROUGHNESS, cut, dressed


HEAVY = 20_000                 # triángulos desde los que merece la pena dejarlo hecho en el otro hilo


class Page(dict):
    """La textura de una parte que se está pintando: el archivo solo se hace si alguien lo pide (al subirla entera a la tarjeta)."""

    def __init__(self, skin, name: str):
        super().__init__(name=name, mime="image/bmp", wrap="clamp")
        self.skin = skin

    def __getitem__(self, k):
        return cv2.imencode(".bmp", self.skin.page[..., ::-1])[1].tobytes() if k == "data" else super().__getitem__(k)


class _Piece:
    """Una parte ya preparada: sus primitivas y de qué puntos y triángulos de la malla sale cada una."""

    def __init__(self, model, p: dict, m: dict):
        self.m, self.rev, self.skin = m, m["rev"], m.get("skin")
        nrm = m["shape"].nrm if m.get("shape") is not None else M.normals(m["pos"], m["tri"])
        whole, self.of = M.parted(m)
        self.vt, self.n = (whole["tri"] if whole is not m else None), len(m["pos"])
        if self.vt is not None:
            nrm = np.concatenate([nrm, self.rims(m["pos"], np.arange(len(m["tri"])))[1]])
        uv, plain, drawn = model.uv(p["id"])[self.of], p["id"] + "-color", p["id"] + "-dibujo"
        self.mats, self.tex = {}, {}
        if self.skin is not None:
            self.skin.dress(model, p["id"])
            m, sides, tid = {**m, "uvc": self.skin.uvc}, [(None, True)], f"{p['id']}-piel"
            self.tex[tid] = Page(self.skin, p["name"])
        else:
            m, sides, png = dressed(model, p)
            tid = model.paint(p["id"])[0]
            if png is not None:
                self.tex[tid] = {"name": p["name"], "mime": "image/png", "data": png, "wrap": "clamp"}
        if self.tex:
            self.mats[drawn] = SC.material(name=p["name"] + " · dibujo", color="#FFFFFF", roughness=ROUGHNESS, maps={"base": tid})
        if not all(on for _side, on in sides):
            self.mats[plain] = SC.material(name=p["name"], color=p["color"], roughness=ROUGHNESS)
        if self.vt is not None:
            m = {**m, "tri": self.vt, "pos": whole["pos"]}
        sides = [(side, drawn if on else plain) for side, on in sides]
        self.prims, self.ids, self.faces, self.at_point, self.at_face, self.many = [], [], [], [], [], m.get("uvc") is not None or self.vt is not None
        for side, mat in sides:
            f, ids, t, uv_ = cut(m, uv, side)
            at = np.full(len(m["pos"]), -1, np.int64)
            at[ids] = np.arange(len(ids))
            af = np.full(len(m["tri"]), -1, np.int64)
            af[f] = np.arange(len(f))
            self.prims.append(SC.prim(m["pos"][ids], t, nrm[ids], uv_, mat))
            self.ids.append(ids)
            self.faces.append(f)
            self.at_point.append(at)
            self.at_face.append(af)


    def rims(self, pos: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """La normal de los puntos de las aristas partidas que tocan esos triángulos (hacen falta todos los de alrededor). (cuáles, normales)."""
        t = self.vt[f]
        t = t[(t >= self.n).any(axis=1)]
        k = len(self.of) - self.n
        nf = M.face_normals(pos, self.of[t])
        row, face = (t - self.n).reshape(-1), np.repeat(np.arange(len(t)), 3)
        ok = row >= 0
        s = np.stack([np.bincount(row[ok], nf[face[ok], j], k) for j in range(3)], axis=1)
        return np.unique(row[ok]), s / np.maximum(np.linalg.norm(s, axis=1, keepdims=True), 1e-30)

    def pack(self) -> dict:
        """{primitiva: lo que se sube a la tarjeta}: tres esquinas por triángulo y 12 números cada una."""
        self.raw = {}
        for q in self.prims:
            if len(q["tri"]) > HEAVY:
                t = q["tri"].reshape(-1)
                self.raw[id(q)] = np.concatenate([q["pos"][t], q["nrm"][t], q["uv"][t], UV.tangents(q)[t]], axis=1, dtype=np.float32).reshape(-1, 3, 12)
        return self.raw


def _key(p: dict) -> tuple:
    return p["color"], p["paint"], p["back_paint"], p["tex"], str(p["mirror"]), p["name"]


class Live:
    def __init__(self):
        self.kept: dict[str, tuple] = {}
        self._ahead: dict[str, tuple] = {}
        self._tex: dict[str, dict] = {}

    @staticmethod
    def _good(kept: dict, p: dict, m: dict) -> tuple | None:
        old = kept.get(p["id"])
        return old if old and old[0] == _key(p) and old[1].m is m and old[1].rev == m["rev"] and old[1].skin is m.get("skin") else None

    def ahead(self, model) -> None:
        """En el hilo del cálculo: deja hechas las partes que han cambiado, para que `scene` y la tarjeta no paren la ventana."""
        got = {}
        for p in model.doc["parts"]:
            m = model.mesh(p["id"])
            if self._good(self.kept, p, m) is None:
                q = _Piece(model, p, m)
                q.pack()
                got[p["id"]] = _key(p), q
        self._ahead = got

    def packed(self) -> dict:
        """Lo que `ahead` dejó listo y aún no se ha recogido; se entrega una vez."""
        out = {}
        for _k, q in self.kept.values():
            out.update(q.__dict__.pop("raw", {}))
        return out

    def scene(self, model) -> dict:
        sc, now = SC.new_scene(), {}
        for p in model.doc["parts"]:
            m = model.mesh(p["id"])
            old = self._good(self.kept, p, m) or self._good(self._ahead, p, m) or (_key(p), _Piece(model, p, m))
            now[p["id"]] = old
            if not p["visible"]:
                continue
            sc["materials"].update(old[1].mats)
            for t, d in old[1].tex.items():
                sc["textures"].setdefault(t, self._same(t, d))
            SC.add_object(sc, old[1].prims, p["name"], oid=p["id"])
        self.kept, self._ahead = now, {}
        used = {t for _k, q in now.values() for t in q.tex}
        self._tex = {t: d for t, d in self._tex.items() if t in used}
        return sc

    def _same(self, sha: str, d: dict) -> dict:
        """La misma textura es el mismo objeto: no se vuelve a subir."""
        old = self._tex.get(sha)
        if old is None or getattr(old, "skin", None) is not getattr(d, "skin", None):
            self._tex[sha] = d
        return self._tex[sha]

    def touched(self, pid: str) -> None:
        """Lo esculpido ya está puesto en las primitivas (`moved`): no hay que rehacer la parte."""
        if pid in self.kept:
            q = self.kept[pid][1]
            q.rev = q.m["rev"]

    def moved(self, pid: str, s, ids: np.ndarray) -> list[tuple]:
        """Pone al día las primitivas donde se han movido `ids`. [(primitiva, sus triángulos cambiados, datos)]."""
        got = self.kept.get(pid)
        if got is None or got[1].m is not s.m or not len(ids):
            return []
        q, out = got[1], []
        hit = np.zeros(len(s.m["tri"]), bool)
        hit[s.s.rings.tris(ids)[0]] = True
        f = np.nonzero(hit)[0]
        rim = np.zeros((0, 3))
        if q.vt is not None and len(near := np.nonzero((q.vt[f] >= q.n).any(axis=1))[0]):      # la luz partida del corte, con todas sus caras
            own = np.zeros(len(s.pos), bool)
            own[s.m["tri"][f[near]].reshape(-1)] = True
            rim = q.rims(s.pos, np.unique(s.s.rings.tris(np.nonzero(own)[0])[0]))[1]
        if q.many:                                        # un punto, varios vértices
            on = np.zeros(len(s.pos), bool)
            on[ids] = True
        for k, prim in enumerate(q.prims):
            if q.many:
                i = q.of[q.ids[k]]
                v = np.nonzero(on[i])[0]
                i = i[v]
            else:
                v = q.at_point[k][ids]
                v, i = v[v >= 0], ids[v >= 0]
            prim["pos"][v], prim["nrm"][v] = s.pos[i], s.nrm[i]
            if len(rim) and len(w := v[q.ids[k][v] >= q.n]):
                prim["nrm"][w] = rim[q.ids[k][w] - q.n]
            af = q.at_face[k][f]
            ok = af >= 0
            if ok.any():
                t = s.s.tri[f[ok]]
                nrm = s.nrm[t]
                if len(rim):
                    c = q.vt[f[ok]]
                    nrm[c >= q.n] = rim[c[c >= q.n] - q.n]
                out.append((prim, af[ok], np.concatenate([s.pos[t], nrm], axis=2).astype(np.float32)))
        return out

    def masked(self, model) -> list[tuple]:
        """[(parte, primitiva, triángulos tapados)] para teñirlos."""
        out = []
        for pid, (_k, q) in self.kept.items():
            if q.m["mask"].any():
                t = q.m["mask"][q.m["tri"]].mean(axis=1) > 0.5
                out += [(pid, k, t[f]) for k, f in enumerate(q.faces) if t[f].any()]
        return out


def runs(faces: np.ndarray, gap: int = 24) -> list[tuple[int, int]]:
    """Trozos seguidos (desde, hasta) que cubren `faces`, ya ordenados; los huecos pequeños se saltan: menos envíos."""
    cut = np.nonzero(np.diff(faces) > gap)[0]
    a = np.concatenate([faces[:1], faces[cut + 1]])
    b = np.concatenate([faces[cut], faces[-1:]]) + 1
    return list(zip(a.tolist(), b.tolist()))
