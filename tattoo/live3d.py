"""El hilo que prepara lo que se ve en «Probar en 3D». Solo cuenta el último encargo: si llega otro, el de antes se deja.

    e = Engine(parent); e.ready.connect(fn); e.ask(encargo)

Cada encargo sale dos veces: un borrador rápido y, si mientras tanto no ha cambiado nada, el bueno. Lo ya hecho (el sitio de cada tatuaje,
su dibujo, su tinta) se guarda, así que mover uno no rehace los demás.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time

from PySide6.QtCore import QObject, Signal

import vector_live as VL
from tattoo import placement as PL
from tattoo import stage as S
from tattoo import tape as TA

KEEP = 48
FAR = 0.05                                   # parte del dibujo sin piel debajo con la que ya no hace falta afinar


class Engine(QObject):
    ready = Signal(object)                   # lo que hay que enseñar
    failed = Signal(str, str)                # (id del modelo, por qué no se abre)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cv, self._job, self._stop, self._busy = threading.Condition(), None, False, False
        self._stage, self._key, self._memo, self._thread = None, None, {}, None

    def ask(self, job: dict) -> None:
        with self._cv:
            self._job = job
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="tattoo-3d", daemon=True)
                self._thread.start()
            self._cv.notify_all()

    def idle(self) -> bool:
        with self._cv:
            return self._job is None and not self._busy

    def forget(self) -> None:
        """Nada de lo preparado se queda en memoria (lo de una persona que se ha borrado)."""
        with self._cv:
            self._job = None
        end = time.monotonic() + 20
        while not self.idle() and time.monotonic() < end:
            time.sleep(0.01)
        self._stage, self._key, self._memo = None, None, {}

    def stop(self) -> None:
        with self._cv:
            self._stop, self._job = True, None
            self._cv.notify_all()
        if self._thread is not None:
            self._thread.join(20)

    def _newer(self) -> bool:
        with self._cv:
            return self._job is not None or self._stop

    def _run(self) -> None:
        while True:
            with self._cv:
                self._busy = False
                while self._job is None and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                job, self._job, self._busy = self._job, None, True
            try:
                for quick in ((True, False) if not job.get("only_quick") else (True,)):
                    out = self.work(job, quick)
                    if out is None:
                        break
                    self.ready.emit(out)
                    if self._newer():
                        break
            except Exception as e:  # noqa: BLE001 — un modelo o un dibujo raro no puede tumbar el hilo
                if self._stop:
                    return
                self.failed.emit(job["map"]["id"], str(e) if isinstance(e, (PL.SurfaceError, ValueError, RuntimeError, OSError)) else "No se ha podido preparar el modelo.")

    # ------------------------------------------------------------------ el trabajo
    def _once(self, key, make):
        got = self._memo.pop(key, None)
        if got is None:
            got = make()
        self._memo[key] = got
        while len(self._memo) > KEEP:
            del self._memo[next(iter(self._memo))]
        return got

    def stage(self, m: dict):
        key = json.dumps([m["id"], m["path"], m.get("body"), m.get("underwear"), m.get("garments"), m.get("units"), m["adult"], m["kind"]], sort_keys=True)
        if key != self._key:                                                                 # otro cuerpo u otro modelo: los dibujos valen, su sitio no
            self._stage, self._memo = None, {k: v for k, v in self._memo.items() if k[0] in ("live", "art", "small", "look")}
            self._stage, self._key = S.open_stage(m), key
        return self._stage

    def work(self, job: dict, quick: bool) -> dict | None:
        """`job`: {"map", "assets", "folder", "pose", "tone", "pick", "colors", "live": {ruta: foto}, "gen"}."""
        st = self.stage(job["map"])
        pose, doc = job.get("pose") or None, {"assets": job["assets"]}
        posed, layers, shown, notes, rep, bent = st.posed(pose), [], [], {}, None, None
        for p in job["map"]["placements"]:
            if not p["visible"]:
                continue
            if self._newer() and not quick:
                return None
            try:
                got = self._one(st, doc, p, job, quick, posed)
            except (PL.SurfaceError, OSError, ValueError, KeyError) as e:
                notes[p["id"]] = str(e) if isinstance(e, PL.SurfaceError) else "Ese dibujo no se puede leer."
                continue
            layers.append((got["patch"], got["look"]))
            shown.append({"id": p["id"], "patch": got["patch"], "locked": p["locked"], "size_mm": got["size"], "rot": p["rot"]})
            if p["id"] == job.get("pick"):
                rep, bent = got["report"], got["bent"]
        sc = st.scene(layers, pose, job["tone"])
        return {"gen": job["gen"], "map": job["map"]["id"], "stage": st, "surface": posed, "scene": sc, "layers": shown, "notes": notes, "report": rep,
                "bent": bent, "quick": quick, "pose": pose,
                "tape": self._once(("tape", self._key), lambda: TA.of(st.body)) if job.get("tape") and st.moves and not quick else None}

    def _one(self, st, doc, p, job, quick, posed) -> dict:
        path = (doc["assets"].get(p["asset"]) or {}).get("path", "")
        photo = None if p["locked"] else next((v for k, v in job["live"].items() if VL.same(k, path)), None)
        ink = hashlib.sha1(photo).hexdigest() if photo else p["sig"]
        live = self._once(("live", ink), lambda: VL.load(photo)) if photo else None
        size = p["size_mm"]
        if live is not None:                                                                 # si cambian las proporciones, el alto sigue al ancho
            if "crop" in p:                                                                  # lo dibujado, no la mesa (D-353)
                box, nat = self._once(("ink", ink, p["board"]), lambda: PL.drawn_mm(path, p["board"], live))
                p = {**p, "crop": box}
            else:
                nat = PL.natural_mm(path, p["board"], live)
            size = [size[0], size[0] * nat[1] / nat[0]]
            p = {**p, "size_mm": size}
        spot = json.dumps([p["anchor"], size, p["rot"], p.get("band")], sort_keys=True)
        far = ("far", spot, ink)                                                             # el borrador ya ha visto que no cabe ni de lejos: afinarlo no lo cambia
        fine = (("lay", spot, False) in self._memo or not quick) and far not in self._memo
        patch = self._once(("lay", spot, not fine), lambda: st.lay(p, not fine))
        shape = round(size[1] / size[0], 4)

        def draw(side):                                                                      # el dibujo no depende de los mm, solo de los px
            return self._once(("art", path, ink, p["board"], p["locked"], shape, side), lambda: PL.picture(doc, p, S.ppmm(size, side), job["folder"], live)[0])
        big = ("art", path, ink, p["board"], p["locked"], shape, S.SIDE) in self._memo or not quick
        art = draw(S.SIDE if big else S.DRAFT)
        pick, rep, bent, wrong = p["id"] == job.get("pick"), None, None, False
        if pick:
            small = self._once(("small", path, ink, shape, big), lambda: art[::max(1, max(art.shape) // 700), ::max(1, max(art.shape) // 700)].copy())
            rep = self._once(("report", spot, ink, not fine, json.dumps(job.get("pose") or {}, sort_keys=True) if not quick else "rest"),
                             lambda: st.report(patch, small, None if quick else job.get("pose")))
            wrong = not rep["can"]
            if quick and rep["missing_mm2"] > FAR * rep["ink_mm2"]:
                self._memo[far] = True
            if job.get("pose") and not quick:
                w, h = size
                bent = [patch.length((-w * 0.499, 0), (w * 0.499, 0), posed), patch.length((0, -h * 0.499), (0, h * 0.499), posed)]
        if pick and job.get("colors") and not wrong:
            look = S.strain(patch, small, posed if job.get("pose") else None)
        else:
            tint = st.tint(patch, job["tone"])
            key = ("look", path, ink, p["board"], p["locked"], shape, big, round(size[0], 1), tuple(tint.round(2)), p["opacity"], wrong)
            look = self._once(key, lambda: S.look(art, size, tint, p["opacity"], wrong))
        return {"patch": patch, "look": look, "size": size, "report": rep, "bent": bent}
