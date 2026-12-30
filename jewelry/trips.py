"""Los viajes de una joya a FORMS y a SCULPT, y sus versiones (Qt, sin ventanas propias salvo los avisos de `hand_page`).

`doc["away"]` = {"forms": {"id", "sig", "ring", "sink"}, "sculpt": {…}}: qué documento de allí es de esta joya, cómo estaba la última vez que se trajo y el anillo
con el que se fue. Está fuera de deshacer, como lo entregado: así, si se cierra PhootFlow a medias o se vuelve por otro camino, lo hecho allí se sigue ofreciendo.
Antes de cada cambio que pueda perder algo se guarda una versión con nombre, que no se tira nunca.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import time

import flow_history as FH
from forms import doc as D
from forms import stick_copy as SC
from forms import store as FST
from textos import claro

from . import hand as HD
from . import look as L
from . import pieces as PC
from . import project as PJ
from . import rings as R
from . import sizes as SZ

SPACE = "ws:jewelry"
NAMES = {"forms": "FORMS", "sculpt": "SCULPT"}


def clean(away) -> dict:
    out = {}
    for m, x in (away.items() if isinstance(away, dict) else ()):
        try:
            if m in NAMES and isinstance(x["id"], str) and isinstance(x["sig"], str):
                out[m] = {**copy.deepcopy(x), "ring": R.clean(x["ring"]), "sink": float(x["sink"])}
        except (KeyError, TypeError, ValueError):
            continue
    return out


def signature(part: dict) -> str:
    """Lo que cuenta de una pieza de FORMS: cambiarla de nombre o mirarla no es cambiarla."""
    p = D.clean_part(copy.deepcopy(part))
    return hashlib.sha256(json.dumps([p["params"], p["features"], *(p.get(k) for k in HD.LOOK)], sort_keys=True).encode()).hexdigest()


def shape(ring: dict) -> str:
    """Todo lo que cambia la forma, menos la talla."""
    bare = lambda s: s and {k: v for k, v in s.items() if k != "gem"}  # noqa: E731
    return json.dumps([ring["band"] if not PC.ours(ring) else PC.form({**ring, "size": 0}), ring["setting"], bare(ring["stone"]), [{**g, "stone": bare(g["stone"])} for g in ring["groups"]]], sort_keys=True)


def _size(ring: dict) -> float:
    """La talla, si cambia la forma: la cadena de un colgante no la cambia."""
    return ring["size"] if ring.get("kind", "ring") in ("ring", "bracelet") else 0.0


def name_of(ring: dict, system: str = "es") -> str:
    """Cómo se llama una versión: por lo que lleva hecho a mano, o por su talla."""
    more = [t.lower() if t[0].isalpha() else t for t, _m, k in HD.rows(ring) if k != "jewelry"]
    size = f"Talla {SZ.label(ring['size'], system)}" if not PC.ours(ring) else PC.sized(ring)
    return f"{size}, con {' y '.join([', '.join(more[:-1]), more[-1]] if len(more) > 1 else more)}" if more else size


class Trips:
    def __init__(self, view):
        self.v = view
        self.shots: dict[str, object] = {}

    # ------------------------------------------------------------------ versiones
    def keep(self, label: str = "") -> str:
        """Guarda la de ahora con nombre y su foto. No repite la última si es igual."""
        v = self.v
        label = label or name_of(v.ring, v.system)
        rows = self.versions()
        if rows and rows[0]["label"] == label:
            try:
                if PJ.STORE.restore_version(rows[0]["path"])["ring"] == v.ring:
                    return label
            except (OSError, ValueError):
                pass
        path = PJ.STORE.snapshot(v.cfg, v.doc, label)
        im = v.stage.picture(v.scene("finished"), 200, 210)
        if path and not im.isNull():
            im.save(path + ".png")
        return label

    def versions(self) -> list[dict]:
        """Las que tienen nombre: {"path", "when", "label", "pic"}, la más nueva primero."""
        out = []
        for r in PJ.STORE.versions(self.v.cfg, self.v.doc["id"]) if self.v.doc else ():
            if r["label"]:
                pic = r["path"] + ".png"
                out.append({**r, "pic": pic if os.path.isfile(pic) else ""})
        return out

    def restore(self, row: dict) -> None:
        """Vuelve a una versión; la de ahora se guarda antes."""
        v = self.v
        try:
            old = PJ.STORE.restore_version(row["path"])
        except (OSError, ValueError) as e:
            v._warn("No se ha podido abrir esa versión: " + v.says(e))
            return
        if old["ring"] != v.ring:
            self.keep()
        for k in ("log", "away"):
            old[k] = v.doc.get(k) or type(old[k])()
        v.doc = old
        v.commit("Volver a una versión")
        v.toast(f"Has vuelto a «{row['label']}». La que tenías también está guardada.")

    # ------------------------------------------------------------------ a FORMS
    def ready(self) -> bool:
        v = self.v
        if v.solid_ok():
            return True
        v.toast("Espera un momento: aún se está calculando la pieza." if v.busy() else v.trouble or "La pieza no sale entera: mira los avisos.")
        return False

    def forms_doc(self) -> dict | None:
        """La pieza de FORMS de esta joya, o None si aún no hay (o la han borrado)."""
        fid = self.v.doc["away"].get("forms", {}).get("id")
        if not fid or not os.path.isfile(FST.STORE.path_of(self.v.cfg, fid)):
            return None
        try:
            return FST.STORE.load(self.v.cfg, fid)
        except (OSError, ValueError):
            return None

    def copy_to_forms(self, tool: str = "") -> None:
        """Una copia suelta: no vuelve."""
        v = self.v
        if not self.ready():
            return
        d = R.document(v.ring, v.doc["name"] + " (copia)", v.result()["state"][3])
        if self._save(d) and self._open("forms", FST.STORE.path_of(v.cfg, d["id"]), True) and tool not in ("jadd", "jstone"):      # esas son de una joya que vuelve
            self._hold(tool)

    def _save(self, d: dict) -> bool:
        try:
            FST.STORE.save(self.v.cfg, d)
            SC.copy_bodies(D.first(d), HD.bodies(self.v.cfg), os.path.dirname(FST.STORE.path_of(self.v.cfg, d["id"])))
            return True
        except OSError as e:
            self.v._warn("No se ha podido guardar la pieza para FORMS: " + claro(e))
            return False

    def to_forms(self, tool: str = "") -> None:
        """La joya entera, a FORMS, con vuelta a esta misma. `tool` = la herramienta que se deja en la mano."""
        v = self.v
        if not self.ready():
            return
        if self.waiting("forms") and not v._yes("En FORMS hay cambios de esta joya que aún no has traído. Si sigues, se quedan allí guardados como versión. ¿Seguir?"):
            return
        self.keep("Antes de FORMS" if not HD.made(v.ring) else "")
        sink, old = v.result()["state"][3], self.forms_doc()
        d = R.document(v.ring, v.doc["name"], sink)
        if old:
            FST.STORE.snapshot(v.cfg, old, "Antes de volver a traerla de Joyería")
            d["id"] = old["id"]
        d["jewel"] = {"id": v.doc["id"], "name": v.doc["name"], "metal": v.ring["metal"]}
        if not self._save(d):
            return
        self._note("forms", id=d["id"], sig=signature(D.first(d)), ring=copy.deepcopy(v.ring), sink=sink)
        if self._open("forms", FST.STORE.path_of(v.cfg, d["id"]), self._back("forms", "manda lo que hagas aquí")):
            self._hold(tool)

    def _hold(self, tool: str) -> None:
        f = getattr(self.v.host, "__dict__", {}).get("_made_views", {}).get("forms")
        if tool and hasattr(f, "set_tool"):
            f.set_tool(tool)

    def _note(self, module: str, **kw) -> None:
        v = self.v
        v.doc["away"] = {**v.doc["away"], module: {**v.doc["away"].get(module, {}), **kw}}
        v.hist.cur = FH._dump(v.doc)                           # no es un paso que se pueda deshacer
        v.save_now()

    # ------------------------------------------------------------------ a SCULPT
    def figure(self) -> str:
        """El archivo de la figura de SCULPT de esta joya, o vacío."""
        from sculpt import store as SST
        a = self.v.doc["away"].get("sculpt")
        path = SST.STORE.path_of(self.v.cfg, a["id"]) if a else ""
        return path if os.path.isfile(path) else ""

    def _carved(self) -> str:
        """La huella de la malla del aro en esa figura: cambia al esculpir."""
        try:
            with open(self.figure(), encoding="utf-8") as f:
                d = json.load(f)
            return next(p["geo"]["sha"] for p in d["parts"] if p["id"] == d["jewel"]["part"])
        except (OSError, ValueError, KeyError, StopIteration, TypeError):
            return ""

    def to_sculpt(self) -> None:
        """La joya hecha figura, con las gemas, las garras y el hueco del dedo bloqueados. Si no ha cambiado desde la última vez, la misma figura de antes."""
        v = self.v
        if not self.ready() or not v.need_engine():
            return
        a = v.doc["away"].get("sculpt")
        same = a and self.figure() and HD.shape(HD.without(a["ring"])) == HD.shape(HD.without(v.ring)) and shape(a["ring"]) == shape(v.ring) and _size(a["ring"]) == _size(v.ring)
        self.keep("Antes de SCULPT" if not HD.made(v.ring) else "")
        if same and (self.waiting("sculpt") or HD.relief(a["ring"]) == HD.relief(v.ring)):
            self._go_sculpt()
            return
        ring, doc, shop, st, cfg = copy.deepcopy(v.ring), copy.deepcopy(v.doc), copy.deepcopy(v.shop), v.result()["state"], v.cfg

        def make(stop):
            from sculpt import store as SST

            from . import make as MK
            from . import relief as RL
            job = MK.Job(v.engine, doc, shop, soft=stop, cfg=cfg).take(st)
            m = RL.figure(ring, job.rough(), doc["name"], RL.load(cfg, HD.relief(ring)) if HD.relief(ring) else None)
            m.doc["jewel"]["id"] = doc["id"]
            SST.save(cfg, m, version=False)
            return m.doc["id"]

        def end(fid):
            if v.doc is None or v.doc["id"] != doc["id"]:
                return
            self._note("sculpt", id=fid, sig="", ring=ring, sink=st[3])
            self._note("sculpt", sig=self._carved())
            self._go_sculpt()
        v.toast("Preparándola para SCULPT…")
        v.work.go("take", make, end, "Preparándola para SCULPT", lambda e: v._warn("No se ha podido preparar para SCULPT. " + v.says(e)))

    def _go_sculpt(self) -> None:
        note = "pasó por FORMS" if HD.form(self.v.ring) else "gemas y lo que la sujeta, bloqueado" if PC.ours(self.v.ring) else "gemas, garras y talla, bloqueadas"
        self._open("sculpt", self.figure(), self._back("sculpt", note))

    def _take_sculpt(self) -> None:
        v, a, sig = self.v, self.v.doc["away"].get("sculpt"), self._carved()
        if not a or not sig:
            v._warn("No encuentro la figura de SCULPT de esta joya. La joya está como estaba.")
            return
        if sig == a["sig"]:
            v.toast("En SCULPT no ha cambiado nada: la joya está igual.")
            return
        cfg, pid = v.cfg, v.doc["id"]

        def read(_stop):
            from sculpt import store as SST

            from . import relief as RL
            r, said = RL.take(SST.open(cfg, a["id"])[0])
            return (RL.save(cfg, r) if r else ""), said, r.height if r else 0.0

        def end(got):
            if v.doc is None or v.doc["id"] != pid:
                return
            sha, said, high = got
            ring = HD.without(v.ring)
            if sha:
                ring["hand"] = {**(ring.get("hand") or {}), "relief": sha}
            v.doc["away"] = {**v.doc["away"], "sculpt": {**a, "sig": sig, "ring": copy.deepcopy(ring) if shape(ring) == shape(a["ring"]) and _size(ring) == _size(a["ring"]) else a["ring"]}}
            v.put_ring(ring, "Traer lo de SCULPT")
            text = f"El relieve ya está en la joya: sobresale {high:.2f} mm como mucho.".replace(".", ",", 1) if sha else "En la figura no queda nada esculpido: la joya va sin relieve."
            if said["blocked"] > 0.02:
                text += " Lo que se movió en las gemas o en lo que sujeta la joya no se ha traído." if PC.ours(ring) else " Lo que se movió en las gemas, las garras o el hueco del dedo no se ha traído."
            v.toast(text)
            v.design.show_tab("hand" if HD.made(ring) else "band")
        v.work.go("take", read, end, "Trayendo el relieve", lambda e: v._warn("No se ha podido traer el relieve. " + v.says(e)))

    def _back(self, module: str, note: str):
        pid = self.v.doc["id"]

        def back(use: bool) -> None:
            v = self.v
            if use and module == "forms" and self._finish_there(lambda: back(True)):
                return
            v.host.switch(SPACE)
            if (v.doc or {}).get("id") != pid and not v.open_project(pid):
                return
            if use:
                self.take(module)
            else:                                              # lo de allí se queda allí, y no se vuelve a ofrecer
                self.leave(module)
                v.toast(f"Sin cambios. Lo que has hecho en {NAMES[module]} sigue allí.")
        back.band = {"space": "jewelry", "title": self.v.doc["name"], "note": f"viene de Joyería · {note}", "back": "Volver a Joyería"}
        return back

    def _finish_there(self, again) -> bool:
        """«Diseño libre» con algo puesto a la vista y sin «Listo»: se queda puesto antes de volver. True = se vuelve en cuanto esté."""
        f = getattr(self.v.host, "__dict__", {}).get("_made_views", {}).get("forms")
        if f is None or not getattr(f, "jw", None) or not f.jw["spot"] or f.jewel_ready() and f.trial_bad():
            return False

        def then():
            f.set_tool("select")
            f.save_now()
            again()
        f.jewel_done(then)
        return True

    def _open(self, module: str, path: str, volver) -> bool:
        v = self.v
        if v.host is None or not hasattr(v.host, "open_in"):
            v.toast(f"Guardada para {NAMES[module]}.")
            return False
        return bool(v.host.open_in(module, path, SPACE, volver))

    # ------------------------------------------------------------------ la vuelta
    def waiting(self, module: str) -> bool:
        """¿Hay algo hecho allí que no se ha traído?"""
        a = self.v.doc["away"].get(module) if self.v.doc else None
        if not a:
            return False
        if module == "sculpt":
            return bool((sig := self._carved()) and sig != a["sig"])
        d = self.forms_doc()
        return bool(d and signature(D.first(d)) != a["sig"])

    def leave(self, module: str) -> None:
        d = self.forms_doc() if module == "forms" else None
        sig = self._carved() if module == "sculpt" else signature(D.first(d)) if d else ""
        if sig:
            self._note(module, sig=sig)
        self.v.refresh()

    def take(self, module: str) -> None:
        """Trae lo hecho allí a esta misma joya."""
        self._take_forms() if module == "forms" else self._take_sculpt()

    def _live(self, fid: str) -> dict | None:
        """Lo que ya tiene calculado la ventana de FORMS de esa pieza."""
        f = getattr(self.v.host, "__dict__", {}).get("_made_views", {}).get("forms")
        s = getattr(f, "s", None)
        return s.result if s is not None and s.doc["id"] == fid and s.result and not f.busy else None

    def _take_forms(self) -> None:
        v, a, d = self.v, self.v.doc["away"].get("forms"), self.forms_doc()
        if not d:
            v._warn("No encuentro la pieza de FORMS de esta joya. La joya está como estaba.")
            return
        part, sig = D.first(d), signature(D.first(d))
        if sig == a["sig"]:
            v.toast("En FORMS no ha cambiado nada: la joya está igual.")
            return
        r = self._live(d["id"])
        if r is None and any(f["type"] == "gems" and not f.get("off") for f in part["features"]):
            if not v.need_engine():
                return
            plan = D.plan(copy.deepcopy(part), files=os.path.dirname(FST.STORE.path_of(v.cfg, d["id"])))
            v.work.go("take", lambda stop: v.engine.call("rebuild", {**plan, "topology": False}, soft=stop), lambda r: self._put(part, sig, r), "Trayendo lo de FORMS")
            v.toast("Trayendo lo de FORMS…")
            return
        self._put(part, sig, r)

    def _put(self, part: dict, sig: str, r: dict | None) -> None:
        v, a = self.v, self.v.doc["away"]["forms"]
        try:
            SC.copy_bodies(part, os.path.dirname(FST.STORE.path_of(v.cfg, a["id"])), HD.bodies(v.cfg))
        except OSError as e:
            v._warn("No se han podido copiar a la joya los diseños añadidos: " + claro(e))
            return
        start = R.clean(a["ring"])
        if v.ring != start:                                    # se tocó aquí mientras estaba en FORMS: manda FORMS, pero eso tampoco se pierde
            self.keep()
        ring, said = HD.take(start, part, (r or {}).get("gems"), a["sink"])
        ring["metal"] = v.ring["metal"]
        v.doc["away"] = {**v.doc["away"], "forms": {**a, "sig": sig, "ring": copy.deepcopy(ring)}}
        v.put_ring(ring, "Traer lo de FORMS")
        got = [f"{n} gemas" if (n := len(ring.get("extra") or ())) > 1 else "una gema" if n else ""]
        got += [f"{len(said['named'])} medidas" if len(said["named"]) > 1 else "una medida" if said["named"] else ""]
        got = [t for t in got if t]
        text = "Lo hecho en FORMS ya está en la joya" + (f": {' y '.join(got)}" if got else "") + "."
        if said["changed"]:
            text += " Has cambiado pasos del engaste: al fundir, las garras no saldrán rectas."
        v.toast(text)
        v.design.show_tab("hand" if HD.made(ring) else "band")

    # ------------------------------------------------------------------ cambiar aquí algo que rehace lo hecho a mano
    def ask_before(self, ring: dict, label: str) -> bool:
        """¿Hay que preguntar antes de este cambio? Si es así, pregunta y lo hace. False = no hacía falta."""
        from .hand_page import ChangeDialog
        v, was = self.v, self.v.ring
        if not HD.made(was) or shape(ring) == shape(was) or json.dumps(ring.get("hand")) != json.dumps(was.get("hand")):
            return False
        d = ChangeDialog(v, was, ring, label)
        if not v.run_dialog(d):
            v.refresh()
            v.draw()
            return True
        if d.choice() == "apart":
            self.apart(HD.without(ring, form_too=True))
            return True
        name = self.keep()
        v.put_ring(self.fit(was, ring), label)
        v.toast(f"Versión nueva. La de antes está guardada como «{name}».")
        return True

    @staticmethod
    def fit(was: dict, ring: dict) -> dict:
        """Lo de FORMS, sobre el aro nuevo; el relieve no le sigue."""
        if (PC.ours(ring) or R.values(was)["aro_fuera"] != R.values(ring)["aro_fuera"]) and HD.form(ring) == HD.form(was) and ring.get("extra") == was.get("extra"):
            ring = HD.moved(was, ring)
        return HD.without(ring)

    def apart(self, ring: dict) -> None:
        self.copy(ring, self.v.doc["name"] + " (aparte)")

    def copy(self, ring: dict, name: str) -> None:
        """Otra joya con ese anillo; la de ahora queda como está."""
        v, old = self.v, self.v.doc["name"]
        if not v._let_go():
            return
        d = PJ.new(name, ring)
        d["shop"] = v.doc["shop"]
        try:
            PJ.STORE.save(v.cfg, d)
        except OSError as e:
            v._warn("No se ha podido crear: " + claro(e))
            return
        v.open_doc(d)
        v.toast(f"Esta es otra joya. «{old}» está como estaba.")

    def when(self, t: float) -> str:
        now, d = time.localtime(), time.localtime(t)
        return ("hoy, " if (now.tm_year, now.tm_yday) == (d.tm_year, d.tm_yday) else time.strftime("%d-%m-%Y, ", d)) + time.strftime("%H:%M", d)


def picture(view, ring: dict, w: int, h: int):
    """Una foto rápida de un anillo, con lo hecho a mano si ya está calculado."""
    return view.stage.picture(L.scene(view.parts("finished", ring)[0], ring), w, h)
