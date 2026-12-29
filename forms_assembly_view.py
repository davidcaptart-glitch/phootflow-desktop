"""FORMS: la mesa de un ensamblaje (lámina «FormsEnsamblaje», D-264): traer piezas, unirlas, ver qué queda libre, buscar choques y la lista de
materiales. Aquí, lo que hace; los paneles, en `forms_assembly_panels`; el lienzo, en `forms_assembly_canvas`; las cuentas, en `forms.assembly`.

La abre `FormsView` en lugar de la mesa de una pieza (`FormsView.show_assembly`). Todo cambio pasa por `do(nombre, fn)`: un paso que se deshace,
calculado en otro hilo y guardado solo; con él llega ya medido todo lo que se enseña (`_gather`), así que pintar nunca espera al motor. Crear y abrir un
ensamblaje, en `forms_open` y en el menú del nombre (D-265).
"""
from __future__ import annotations

import copy
import os

import numpy as np
from PySide6.QtCore import QTimer

import forms_files as FF
import forms_gear_asm as GQ
import forms_grip_card as GK
import forms_mass_ui as MSU
import forms_section_ui as SCU
from forms import section as SEC
import forms_pictures as FP3
import forms_send as SEND
import forms_stops_ui as STP
import history.live as HL
from render3d import nav as NV
from forms import assembly as A
from forms import draft as DR
from forms import gear_asm as GM
from forms import gestures as G
from forms import importer as IM
from forms import kinds as K
from forms import params as PA
from forms import session as SS
from forms import store as ST
from forms_assembly_canvas import JOIN, TYPED
from forms_move_card import TOOLS as PLACE
from forms_view import MESH, Desk, _Bg, num, tr
from textos import claro

TABS = {"add": "piezas", "gears": "piezas", "copy": "piezas", **dict.fromkeys(JOIN, "unir"), "clash": "choques", "list": "materiales", "mass": "materiales", SCU.TOOL: "piezas", SCU.SEE: "piezas", "laser": "materiales"}      # herramienta → pestaña


def size_text(size) -> str:
    return " × ".join(num(v, 1) for v in size) + " mm"


class AssemblyView(SCU.LookMixin, STP.StopsMixin, GQ.GearMixin, GK.JoinMixin, FF.Files, Desk):
    def __init__(self, host, doc: dict, fresh: bool):
        super().__init__(host)
        import threading

        import forms_assembly_panels as FAP
        self.host, self.cfg, self.engine, self.shell = host, host.cfg, host.engine, host.shell
        self.setObjectName("formsAssembly")
        self.bg = _Bg(self)
        self.busy, self.cancel = False, threading.Event()
        self.a = A.Assembly(self.engine, self.cfg, doc, MESH)
        self.fresh, self._last = fresh, None if fresh else doc
        self._save = QTimer(self, interval=1500, singleShot=True, timeout=self.save_now)
        self.tool, self.tab = "select", "piezas"
        self.sel: list[str] = []                             # copias elegidas
        self.joint = ""                                      # unión elegida
        self.j = self._no_join()                             # lo que se está uniendo
        self.got = {"report": A.Report({}), "shown": {}, "errors": {}, "states": {}, "rows": [], "trouble": "", "recipes": {}, "bodies": {}, "stopped": {}}
        self.hits: dict | None = None                        # los últimos choques buscados
        self.stale_hits, self.hit = False, -1
        self.after: dict | None = None                       # lo que ha dejado de cuadrar al editar una pieza aquí (`forms_inplace_view`)
        self.part = {"features": []}                         # la barra común pregunta por la pieza: aquí no hay una
        self.ui = FAP.build(self)
        self.v = self.ui.viewer
        self.v.did.connect(self._did)
        self.v.said.connect(self.ui.say)
        self.v.toolWanted.connect(self.set_tool)
        self.v.glFailed.connect(lambda e: self._warn(tr("Este equipo no puede enseñar las piezas en 3D: ") + e))
        NV.install(self.v, "forms")
        self.mass = MSU.fresh()
        self.set_tool("select")

    # --- sus archivos (`forms_files`)
    STORE = A.STORE

    def file_doc(self) -> dict:
        return self.doc

    def file_ready(self, solid: bool) -> str:
        return "" if self.doc["copies"] else "El ensamblaje está vacío: añade antes una pieza"

    # --- lo que pregunta la ventana común de FORMS
    why, shown = "", {}

    @property
    def installing(self) -> bool:
        return self.host.installing

    @property
    def stop_install(self):
        return self.host.stop_install

    def install_engine(self) -> None:
        """El motor es de la ventana: su pantalla sale encima, también con un ensamblaje abierto."""
        self.host.install_engine()

    @property
    def s(self):
        return self

    @property
    def doc(self) -> dict:
        return self.a.doc

    @property
    def _undo(self) -> list:
        return self.a._undo

    @property
    def names(self) -> dict[str, str]:
        return A.copy_names(self.doc)

    # ------------------------------------------------------------------ cambiar
    def do(self, name: str, fn, then=None, refit: bool = False, text: str = "Calculando…", quiet: bool = False) -> bool:
        """`fn(ensamblaje)` en otro hilo. Si ha cambiado algo, es un paso con ese nombre."""
        before = self.doc

        def go():
            return fn(self.a), self._gather()

        def end(got, err):
            if err is not None:
                if getattr(err, "code", "") != "cancelled":
                    self.ui.say(claro(err))
                if self.doc is not before:                    # el cambio está hecho; lo que ha fallado es medirlo
                    self._touched(name)
                self.changed.emit()
                return
            out, self.got = got
            if self.doc is not before:
                stale = self.stale_hits
                self._changed_doc()
                if SEC.same_solid(before, self.doc):           # solo cambia cómo se ve: lo buscado sigue valiendo
                    self.stale_hits = stale
                if not quiet:
                    self._touched(name)
            self._show(refit)
            if then:
                then(out)
        return self.work(go, end, text)

    def _gather(self) -> dict:
        """Todo lo que se enseña de lo que hay ahora, ya medido (en el hilo de trabajo)."""
        a, d = self.a, self.a.doc
        out = {"report": A.Report({}), "shown": {}, "errors": {}, "states": a.states(), "rows": [], "trouble": "", "recipes": {}, "bodies": {}, "stopped": {}}
        for p in d["parts"]:
            try:
                r = a.info(p["id"])
                if "drawn" not in r:                          # la malla se lee ya: el motor solo guarda la de sus últimas llamadas
                    r["drawn"] = G.Shown(r)
                out["shown"][p["id"]], out["bodies"][p["id"]] = r["drawn"], r["bodies"]
                out["recipes"][p["id"]] = A.recipe(d, a.folder, p["id"])["part"]
                if bad := SS.hard(out["recipes"][p["id"]], r["failed"]):      # p. ej. ha llegado un STEP nuevo y un agujero ya no encuentra su cara
                    out["stopped"][p["id"]] = bad
            except (ValueError, OSError, RuntimeError) as e:
                out["errors"][p["id"]] = str(e)
        try:
            out["report"] = a.report
        except RuntimeError as e:
            out["trouble"] = str(e)
        out["rows"] = a.materials(out["errors"])
        return out

    def _changed_doc(self) -> None:
        d = self.doc
        have = {c["id"] for c in d["copies"]}
        self.sel = [k for k in self.sel if k in have]
        if self.joint not in {j["id"] for j in d["joints"]}:
            self.joint = ""
        if any(e and e["copy"] not in have for e in self.j["ends"]):
            self.j = self._no_join()
        self.stale_hits = self.hits is not None

    def _touched(self, name: str, hint: str = "") -> None:
        self.fresh = False
        self._save.start(1500)
        HL.note("forms", tr(name), hint=hint)

    materials_on = False

    def show_materials(self, on: bool) -> None:
        """Cada cosa con su material; lo que no lo lleva, de su color."""
        self.materials_on = on
        self.ui.show_skins(on)
        self._show()

    def _skins(self) -> dict:
        """{pieza: {cuerpo: (material, texturas)}}"""
        from forms import mass as MA
        from forms import materials as FMT
        lib, looks, out = self.host.materials(), {}, {}
        for p in self.doc["parts"]:
            s, own = self.got["shown"].get(p["id"]), self.got["recipes"].get(p["id"]) or p
            mix = p if p.get("own_material") and not own.get("weld") else own
            by = {f["body"]: MA.body_material(mix, f["body"]) for f in s.faces} if s else {}
            for n in dict.fromkeys(by.values()):
                if n and n not in looks:
                    looks[n] = FMT.skin(lib, mix, n)
            out[p["id"]] = {k: looks[n] for k, n in by.items() if looks.get(n)}
        return out

    def _show(self, refit: bool = False) -> None:
        d, got = self.doc, self.got
        of = {p["id"]: p for p in d["parts"]}
        names, skins = self.names, self._skins() if self.materials_on else {}
        self.v.show_items([{"id": c["id"], "part": c["part"], "shown": got["shown"][c["part"]], "m": c["m"], "name": names[c["id"]],
                            "color": of[c["part"]]["color"], "skins": skins.get(c["part"]), "recipe": got["recipes"].get(c["part"]), "fixed": bool(c.get("fixed"))}
                           for c in d["copies"] if c["part"] in got["shown"]], refit)
        self.marks()
        self.docChanged.emit()
        self.changed.emit()

    def marks(self) -> None:
        """Lo elegido y lo que se avisa, en el lienzo."""
        import theme as T
        v, d, names = self.v, self.doc, self.names
        self.show_look()
        joining = self.tool in JOIN
        v.ends = self.j["ends"] if joining else [None, None]
        t = self.j["trial"] if joining else None
        v.ghost = {"poses": t["poses"], "text": t["text"]} if t and not t["bad"] else {}
        v.tones, v.free, v.crash, v.lit = {}, {}, {}, []
        if joining:
            v.mark_ends()
        else:
            v.pick_copies(self.sel)
        if self.tab == "piezas" and not joining:
            word = {"changed": ("ha cambiado", T.WARN), "missing": ("falta el original", T.WARN), "damaged": ("no se puede leer", T.DANGER)}
            for pid, st in self.got["states"].items():
                cs = [c["id"] for c in d["copies"] if c["part"] == pid]
                if st in word and cs:
                    t_, col = word[st]
                    v.tones.update({c: (col, "") for c in cs})
                    v.tones[cs[0]] = (col, f"{A.item(d, 'parts', pid)['name']} · {t_}")
        f = self.free_of()
        if f and f["n"] and self.tab == "unir" and self.tool == "select":
            v.free = {"copy": self.sel[0], "slide": f["slide"] if f["n"] < 6 else [], "turn": f["turn"] if f["n"] < 6 else [],
                      "text": f"«{names[self.sel[0]]}»: {f['text'][0].lower()}{f['text'][1:]}"}
        if self.joint and self.tab == "unir" and not joining:
            j = A.item(d, "joints", self.joint)
            col = T.DANGER if self.joint in self.got["report"].failed else T.OK
            for e in (j["a"], j["b"]):
                k = self._face_of(e)
                if k is not None:
                    v.lit.append((e["copy"], k, col))
        pairs = (self.hits or {}).get("pairs") or []
        if self.tab == "choques" and 0 <= self.hit < len(pairs) and not self.stale_hits:
            x = pairs[self.hit]
            v.crash = {"bbox": x["bbox"], "text": f"{names[x['a']]} {tr('y')} {names[x['b']]} · {A._volume(x['volume'])} {tr('en común')}"}
        v.value_text = self._value_text() if joining else ("", "")
        self.gear_marks()
        self.show_grips()
        v._tell()
        v.update()

    def _face_of(self, e: dict) -> int | None:
        """El número que tiene hoy la cara de una unión, para pintarla. Una arista, por la primera de sus caras."""
        it = self.v.items.get(e["copy"])
        if it is None:
            return None
        for k, f in enumerate(it["shown"].faces):
            if "face" in e and f.get("ref") == e["face"]:
                return k
        for x in it["shown"].edges:
            if "edge" in e and x.get("ref") == e["edge"]:
                return x["faces"][0]
        return None

    def reload(self, refit: bool = False, then=None) -> None:
        """Mide y enseña lo que hay, sin cambiar nada."""
        self.do("", lambda _a: None, then, refit=refit, quiet=True)

    def free_of(self) -> dict | None:
        return self.got["report"].free.get(self.sel[0]) if len(self.sel) == 1 else None

    # ------------------------------------------------------------------ herramientas
    def set_tool(self, tool: str) -> None:
        if not self.doc["copies"] and (tool in (*PLACE, "copy", "clash", "laser", SCU.TOOL, SCU.SEE) or tool in JOIN):
            self.ui.say("Todavía no hay piezas: añade antes la primera")
            self.toolChanged.emit(self.tool)
            return
        if tool == "copy":
            return self.another()
        was, self.tool = self.tool, tool
        self.tab = TABS.get(tool, "piezas" if tool in PLACE and self.tab in ("choques", "materiales") else self.tab)
        if tool in JOIN or was in JOIN:
            self.j = self._no_join(tool)
        if tool == GQ.TOOL and was != tool:
            self.begin_gears()
            QTimer.singleShot(0, self, lambda: self.tool == GQ.TOOL and self.v.fit())      # lo que se va a hacer queda al lado: que se vea
        if tool in PLACE:
            if len(self.sel) != 1:
                self.ui.say("Toca la pieza que quieres mover" if tool == "move" else "Toca la pieza que quieres girar")
            else:
                self._still(self.sel[0])
        self.mass["write"] = False
        self.v.set_work("select" if tool in ("mass", "laser", SCU.TOOL, SCU.SEE) else tool)
        if tool == SCU.TOOL:
            self.section_on()
        self.toolChanged.emit(tool)
        self.marks()
        self.changed.emit()
        if tool == "add":
            self.ui.adder.open()
        elif tool == "clash" and self.hits is None:
            self.search()
        if tool != "add":
            self.v.setFocus()

    def set_tab(self, tab: str) -> None:
        """Una pestaña de arriba. «Unir» empieza por «Cara con cara» mientras no haya ninguna unión."""
        self.tab = tab
        first = tab == "unir" and not self.doc["joints"] and len(self.doc["copies"]) > 1
        self.set_tool("faces" if first else "select")

    def select(self, ids, joint: str = "") -> None:
        self.sel, self.joint = list(ids), joint
        self.marks()
        self.changed.emit()

    def _did(self, kind: str, d) -> None:
        try:
            self._gesture(kind, d or {})
        except ValueError as e:
            self.ui.say(claro(e))

    def _gesture(self, kind: str, d: dict) -> None:
        if kind == "piece":
            k = d["copy"]
            self.face_at = (k, d["face"]) if k and d.get("face", -1) >= 0 else None
            self.select([x for x in self.sel if x != k] + [k] * (k not in self.sel) if d["add"] and k else [k] if k else [])
            if self.tool == GQ.TOOL and k:
                self.tap_wheel(k)
            elif self.tool in PLACE and k:
                self._still(k)
        elif kind == "turned":
            self.turned(d)
        elif kind == "gears":
            self.make_gears()
        elif kind == "edit":
            self.edit_here(d["copy"])
        elif kind == "end":
            self._end(d)
        elif kind == "typing":
            self.set_value(d if isinstance(d, str) else "")
        elif kind == "join":
            self.join()
        elif kind == "back":
            if any(self.j["ends"]):
                self.j = self._no_join(self.tool)
                self.marks()
                self.changed.emit()
            else:
                self.set_tool("select")
        elif kind == "moved":
            self._moved(d)

    def _still(self, cid: str) -> None:
        """Avisa si la pieza elegida no se puede mover: una rueda quieta sí gira en su eje."""
        t = self.a.train(self.doc)
        if not A.item(self.doc, "copies", cid).get("fixed") or cid in t.copies and t.is_rack(cid) == (self.tool == "move"):
            return
        self.ui.say("Está quieta: suéltala para moverla" if cid not in t.copies or t.is_rack(cid) else "Su eje está quieto: con «Girar» da vueltas, y suelta se puede mover")

    def _moved(self, d: dict) -> None:
        cid, m = d["copy"], d["m"]

        def go(a):
            if d["again"] and a._undo and a._undo[-1][0] == "Mover":      # la medida escrita corrige el arrastre de antes: es el mismo paso
                a.undo()
            a.move(cid, m)
        self.do("Mover", go, then=lambda _o: self._stuck(cid, m))

    def _stuck(self, cid: str, m) -> None:
        if not np.allclose(A.item(self.doc, "copies", cid)["m"], m, atol=1e-6):
            self.ui.say("Sus uniones no la dejan llegar ahí: se queda en el sitio más cercano")

    # ------------------------------------------------------------------ unir
    @staticmethod
    def _no_join(kind: str = "") -> dict:
        return {"kind": kind, "ends": [None, None], "value": "0" if kind == "faces" else "", "flip": None, "trial": None, "note": ""}

    def _end(self, e: dict) -> None:
        """Se ha señalado una cara o una arista: es la primera, la segunda, o cambia la que ya había en esa pieza."""
        j, faces = self.j, self.got["shown"][A.item(self.doc, "copies", e["copy"])["part"]]
        what = faces.edges[e["edge"]] if "edge" in e else faces.faces[e["face"]]
        j["note"] = ""
        if j["kind"] == "faces" and what.get("kind") != "plane":
            j["note"] = "«Cara con cara» necesita dos caras planas. Toca otra."
        elif j["kind"] == "axes" and "edge" not in e and what["kind"] not in ("cylinder", "cone"):
            j["note"] = "«Eje con eje» necesita algo redondo: un agujero, un cilindro o su borde, o una arista recta. Toca otra."
        elif j["kind"] == "angle" and "edge" not in e and what["kind"] not in ("plane", "cylinder", "cone"):
            j["note"] = "«Ángulo» necesita dos caras planas o dos aristas rectas. Toca otra."
        elif j["kind"] == "gear" and not self.is_wheel(e["copy"]):
            j["note"] = "Esa pieza no es un engranaje hecho en FORMS. Toca otra."
        elif j["kind"] not in ("fixed", "gear") and not what.get("ref"):
            j["note"] = "Esa cara no se puede seguir si la pieza cambia. Toca otra."
        if j["note"]:
            self.ui.say(j["note"])
            self.changed.emit()
            return
        a, b = j["ends"]
        k = 0 if a is None and (b is None or b["copy"] != e["copy"]) or a and a["copy"] == e["copy"] else 1
        j["ends"] = [e, b] if k == 0 else [a, e]
        e["what"], j["trial"] = what, None
        if k == 0 and not b or k == 1 and not a:
            self.sel = [e["copy"]]
        self.marks()
        self.changed.emit()
        self.preview()

    def change_end(self, k: int) -> None:
        """«Cambiar»: vuelve a pedir esa cara."""
        self.j["ends"][k], self.j["trial"] = None, None
        self.marks()
        self.changed.emit()
        self.v.setFocus()

    def read(self, text: str):
        """Una medida: un número, o una cuenta con los parámetros del ensamblaje. `ValueError` si no vale."""
        text = str(text).strip()
        for unit in ("mm", "°"):
            text = text.removesuffix(unit).strip()
        v = DR.number(text)
        if v is not None:
            return v
        expr = text.replace(",", ".")
        try:
            PA.number(expr, PA.resolve(self.doc["params"]))
        except PA.ParamError as e:
            raise ValueError(f"«{text}» no vale: {claro(e)}") from None
        return expr

    def set_value(self, text: str) -> None:
        self.j["value"] = text or ("0" if self.j["kind"] == "faces" else "")
        self.ui.join_value(self.j["value"])
        self.preview()

    def set_flip(self, on: bool) -> None:
        self.j["flip"] = bool(on)
        self.preview()

    def _join_args(self) -> tuple:
        j = self.j
        return j["value"].strip() and self.read(j["value"]) if j["kind"] in TYPED else None, j["flip"]

    def _picked(self, a) -> list[dict]:
        """Los dos extremos como los guarda una unión."""
        out = []
        for e in self.j["ends"]:
            if self.j["kind"] == "fixed":
                out.append({"copy": e["copy"]})
                continue
            if "end" not in e:
                e["end"] = a.pick(e["copy"], e["what"])
            out.append(e["end"])
        return out

    def _joined(self, a, value, flip, j=None) -> str:
        j = j or self.j
        if j["kind"] == "gear":
            two = GQ.wheel_ends(a, *(e["copy"] for e in j["ends"]))
            return a.change("Unir: engrane", lambda d: GM.link(d, a.folder, *two))
        return a.join(j["kind"], *self._picked(a), value, flip)

    _again = False

    def preview(self) -> None:
        """Cómo quedaría, probado en una copia: ni el documento, ni su deshacer, ni el disco cambian."""
        j = self.j
        if not all(j["ends"]):
            return
        if self.busy:
            self._again = True
            return
        self._again = False
        try:
            value, flip = self._join_args()
        except ValueError as e:
            j["trial"] = None
            self.marks()
            if self.v._typed not in ("-", ""):
                self.ui.say(claro(e))
            return

        def go():
            t = self.a.trial()
            jid = self._joined(t, None if value in (None, "") else value, flip)
            return t.doc, jid, t.report

        def end(got, err):
            if self.j is j and not self._again:
                if err is not None:
                    j["trial"] = None
                    self.ui.say(claro(err))
                else:
                    self._tried(*got)
                self.marks()
                self.changed.emit()
            if self._again:
                self.preview()
        self.work(go, end)

    def _tried(self, doc: dict, jid: str, rep) -> None:
        at = {c["id"]: c["m"] for c in self.doc["copies"]}
        poses = {k: m for k, m in rep.poses.items() if not np.allclose(m, at[k], atol=1e-6)}
        jt = A.item(doc, "joints", jid)
        who = next((e["copy"] for e in reversed(self.j["ends"]) if e["copy"] in poses), "")
        self.j["trial"] = {"poses": poses, "bad": rep.failed.get(jid, ""), "flip": bool(jt.get("flip")),
                           "value": jt.get(A.VALUE.get(jt["type"], "")), "text": tr("Así quedaría «{}»").format(self.names[who]) if who else ""}

    def _value_text(self) -> tuple[str, str]:
        j, t = self.j, self.j["trial"]
        if j["kind"] not in TYPED or not all(j["ends"]):
            return "", ""
        unit = "mm" if j["kind"] == "faces" else "°"
        v = j["value"] or (t and isinstance(t["value"], (int, float)) and num(t["value"])) or "0"
        return "Distancia" if j["kind"] == "faces" else "Ángulo", f"{v} {unit}" if unit == "mm" else f"{v}{unit}"

    def join(self) -> None:
        """«Unir», o Intro."""
        j = self.j
        if not all(j["ends"]):
            raise ValueError("Falta señalar " + ("una cara de cada pieza" if j["kind"] in ("faces", "angle") else "las dos piezas"))
        value, flip = self._join_args()

        def then(jid):
            self.sel, self.joint = [j["ends"][1]["copy"]], jid
            self.set_tool("select")
            bad = self.got["report"].failed.get(jid)
            if bad:
                self.ui.say(bad)
        self.do("Unir: " + A.JOINTS[j["kind"]].lower(), lambda a: self._joined(a, None if value in (None, "") else value, flip, j), then)

    def set_joint_value(self, jid: str, text: str) -> bool:
        kind = A.item(self.doc, "joints", jid)["type"]
        try:
            v = self.read(text)
        except ValueError as e:
            self.ui.say(claro(e))
            return False
        return self.do("Cambiar la unión", lambda a: a.set_joint(jid, **{A.VALUE[kind]: v}))

    def remove_joint(self, jid: str) -> None:
        self.do("Quitar la unión", lambda a: a.remove_joint(jid))

    # ------------------------------------------------------------------ piezas
    def add_hardware(self, kind: str, size: str, length: float | None = None) -> None:
        """Un tornillo, una tuerca o un rodamiento: queda entre tus piezas y se enlaza como las demás."""
        from forms import hardware as HW
        self._add(lambda a: a.add_form(HW.keep(a.cfg, kind, size, length)))

    def add_form(self, fid: str) -> None:
        self._add(lambda a: a.add_form(fid))

    def _add(self, fn, text: str = "Trayendo la pieza…") -> None:
        first = not self.doc["copies"]

        def put(a):
            """La nueva, al lado de lo que hay: encima no se vería."""
            old = a.doc["copies"]
            cid = fn(a)
            if old:
                a.doc = self._beside(a, cid)
                a._report = None
            return cid

        def then(cid):
            self.set_tool("select")
            self.select([cid])
            if not first:
                self.ui.fit()
        self.do("Añadir pieza", put, then, refit=first, text=text)

    def _beside(self, a, cid: str) -> dict:
        d = copy.deepcopy(a.doc)

        def box(c):
            lo, hi = np.array(a.info(c["part"])["body"]["bbox"], float)
            m = np.array(c["m"], float).reshape(3, 4)
            v = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) @ m[:, :3].T + m[:, 3]
            return v.min(axis=0), v.max(axis=0)
        try:
            far = max(box(c)[1][0] for c in d["copies"] if c["id"] != cid)
            c = A.item(d, "copies", cid)
            lo, hi = box(c)
        except ValueError:
            return a.doc
        c["m"][3] += float(far - lo[0] + max(10.0, 0.25 * (hi[0] - lo[0])))
        return d

    def add_file(self, path: str) -> None:
        """Un STEP o un IGES: si trae varios cuerpos se pregunta cuál entra."""
        def end(r, err):
            if err is not None:
                if getattr(err, "code", "") != "cancelled":
                    self._warn(tr("No se ha podido leer «{}».").format(os.path.basename(path)) + "\n" + claro(err))
            elif not r["bodies"]:
                self._warn(tr("El archivo no trae ningún sólido ni ninguna cara."))
            elif len(r["bodies"]) == 1:
                self.add_body(path, r, 0)
            else:
                self.set_tool("add")
                self.ui.adder.choose(path, r)
        self.work(lambda: IM.look(self.engine, path, self.bg.progress, self.cancel), end, "Leyendo el archivo…")

    def add_body(self, path: str, look: dict, body: int) -> None:
        self._add(lambda a: a.add_file(path, body, look=look))

    def pieces(self) -> list[dict]:
        """Lo que se puede traer de FORMS: {id, name, copies que ya hay}. Las que no tienen volumen no entran."""
        have = {(p.get("link") or {}).get("id"): sum(c["part"] == p["id"] for c in self.doc["copies"]) for p in self.doc["parts"]}
        return [{**r, "here": have.get(r["id"], 0)} for r in FP3.listing(self.cfg) if r["kind"] != "assembly" and r.get("features") and r["state"] != "damaged"]

    def another(self, cid: str = "") -> None:
        cid = cid or (self.sel[0] if len(self.sel) == 1 else "")
        if not cid:
            self.ui.say("Elige antes la pieza que quieres repetir")
            self.toolChanged.emit(self.tool)
            return
        c = A.item(self.doc, "copies", cid)
        self._add(lambda a: a.add_copy(c["part"], list(c["m"])), "Calculando…")

    def hold(self, cid: str) -> None:
        on = not A.item(self.doc, "copies", cid).get("fixed")
        self.do("Dejar quieta" if on else "Soltar", lambda a: a.hold(cid, on))

    def remove(self) -> None:
        """Supr: la unión elegida, o las piezas elegidas."""
        if self.joint:
            return self.remove_joint(self.joint)
        if not self.sel:
            self.ui.say("Elige antes una pieza o una unión")
            return
        ids = list(self.sel)
        n = sum(bool({j["a"]["copy"], j["b"]["copy"]} & set(ids)) for j in self.doc["joints"])
        if n and not self._ask(tr("Se quitarán también sus uniones ({}). ¿Seguir?").format(n)):
            return

        def go(a):
            def out(d):
                for k in ids:
                    A.remove_copy(d, k)
            a.change("Quitar", out)
        self.do("Quitar", go)

    def refresh(self, pid: str, path: str = "") -> None:
        k = {"path": path} if path else {}
        self.do("Actualizar pieza", lambda a: a.refresh(pid, **k), lambda _o: self.ui.say(self._after()), text="Leyendo el original…")

    def _after(self) -> str:
        n = len(self.got["report"].failed)
        if self.got["stopped"]:
            return "Actualizada, pero hay operaciones que se han parado: míralas en «Avisos»"
        return "Actualizada" if not n else "Actualizada, pero " + ("una unión no se cumple" if n == 1 else f"{n} uniones no se cumplen")

    def find_part(self, pid: str) -> None:
        """«Buscar…»: dónde está ahora el archivo de esa pieza."""
        p = self._open_path(tr("¿Dónde está ahora «{}»?").format(A.item(self.doc, "parts", pid)["name"]), f"{IM.programs()} ({IM.masks()})")
        if p:
            self.refresh(pid, p)

    def edit_here(self, cid: str = "") -> bool:
        """«Editar aquí»: la pieza en su sitio, viendo las demás (D-301)."""
        import forms_inplace_view as FIV
        cid = cid or (self.sel[0] if len(self.sel) == 1 else "")
        if not cid:
            self.ui.say("Toca antes la pieza que quieres editar")
            return False
        self.select([cid])
        return FIV.edit(self, cid)

    def open_part(self, pid: str) -> None:
        ln = A.item(self.doc, "parts", pid).get("link") or {}
        if ln.get("kind") == "form" and not self.busy:
            self.host.open_id(ln["id"])

    # ------------------------------------------------------------------ choques
    def search(self) -> None:
        if len(self.doc["copies"]) < 2:
            self.ui.say("Hacen falta al menos dos piezas")
            return
        self.hits, self.hit = None, -1
        self.marks()

        def end(got, err):
            if err is not None:
                if getattr(err, "code", "") != "cancelled":
                    self.ui.say(claro(err))
            else:
                self.hits, self.stale_hits = got, False
                self.hit = next((k for k, x in enumerate(got["pairs"]) if not x["accepted"]), -1)
            self.marks()
            self.changed.emit()
        if self.work(lambda: self.a.clashes(progress=self.bg.progress, cancel=self.cancel), end, "Comparando piezas…"):
            self.changed.emit()

    def go_hit(self, k: int) -> None:
        self.hit = k
        self.v.go_to(self.hits["pairs"][k]["bbox"])
        self.marks()

    def accept(self, ks: list[int], on: bool) -> None:
        """«Es a propósito», o «Volver a avisar»."""
        pairs = [self.hits["pairs"][k] for k in ks]

        def go(a):
            for x in pairs:
                a.accept(x, on)

        def then(_o):
            for x in pairs:
                x["accepted"] = on
            self.stale_hits = False                           # aceptar no mueve nada: lo buscado sigue valiendo
            self.hit = next((k for k, x in enumerate(self.hits["pairs"]) if not x["accepted"]), -1)
            self.marks()
            self.changed.emit()
        stale = self.stale_hits
        self.do("Aceptar el choque" if on else "Volver a avisar", go, lambda o: (then(o), setattr(self, "stale_hits", stale)))

    # ------------------------------------------------------------------ cómo se mira (`forms.section`)
    @property
    def look_doc(self) -> dict:
        return self.doc

    def look(self, name: str, doc: dict) -> None:
        if self.busy:
            self.show_look()
            return self.ui.say("Espera a que acabe el cálculo")
        if self.a.look(name, doc):
            self._touched(name)
        self.show_look()
        self.docChanged.emit()
        self.changed.emit()

    def solid_box(self):
        from render3d import scene as SC
        b = SC.bbox(self.v.sc) if self.v.items and self.v.sc else None
        if b is None:
            return None
        from forms_canvas import UP
        q = np.array([[b[i][0], b[j][1], b[k][2]] for i in (0, 1) for j in (0, 1) for k in (0, 1)]) @ UP
        return np.array([q.min(axis=0), q.max(axis=0)])

    face_at = None                                            # la última cara plana tocada: (copia, nº)

    def section_face(self):
        got = self.face_at if self.face_at and self.face_at[0] in self.v.items else None
        f = self.v.items[got[0]]["shown"].faces[got[1]] if got else None
        if f is None or f["kind"] != "plane":
            return None
        m = self.v.items[got[0]]["m"]
        return m[:3, :3] @ np.array(f["frame"]["o"], float) + m[:3, 3], m[:3, :3] @ np.array(f["frame"]["n"], float)

    # ------------------------------------------------------------------ documento
    def undo(self) -> None:
        self._step("undo")

    def redo(self) -> None:
        self._step("redo")

    def _step(self, way: str) -> None:
        if self.v.cancel():
            return
        if self.tool in JOIN and any(self.j["ends"]):
            return self._gesture("back", {})
        if not (self.a._undo if way == "undo" else self.a._redo):
            if not (HL.module_undo if way == "undo" else HL.module_redo)("forms", False) and not self.busy:
                self.ui.say("No hay nada que deshacer" if way == "undo" else "No hay nada que rehacer")
            return

        def then(name):
            self._touched(name, way)
            self.ui.say(tr("Deshecho: " if way == "undo" else "Rehecho: ") + tr(name))
        self.do("", lambda a: getattr(a, way)(), then, quiet=True)

    def put_doc(self, doc: dict, name: str) -> bool:
        """Otro estado de este mismo ensamblaje (historial, recetas). Con `name`, un paso más; sin él, la pila empieza de nuevo."""
        if self.busy:
            return False
        try:
            doc = A.clean(doc)
        except (ValueError, TypeError, KeyError):
            return False
        a = self.a
        if name:
            a._undo.append((name, a.doc))
        else:
            a._undo.clear()
        a._redo.clear()
        a.doc = doc
        self._changed_doc()
        self._touched(name)
        self.reload()
        return True

    def to_render(self) -> bool:
        """Todo el ensamblaje, a RENDER: cada copia un objeto, con sus materiales."""
        return self._send(SEND.to_render, self.path())

    def to_sculpt(self) -> bool:
        return self._send(SEND.to_sculpt)

    def to_print(self) -> bool:
        """Cada pieza por su lado, a un trabajo nuevo de IMPRESIÓN 3D."""
        return self._send(SEND.to_print, self.path())

    def _send(self, how, *a) -> bool:
        if not self.save_now():                              # se lleva lo guardado: sería lo de antes
            return False
        if self.why or not self.doc["copies"] or not os.path.isfile(self.path()):
            self.ui.say(tr(self.why or "Añade antes una pieza: el ensamblaje está vacío"))
            return False
        return how(self, *a)

    def path(self) -> str:
        return A.STORE.path_of(self.cfg, self.doc["id"])

    def save_now(self, version: bool = False) -> bool:
        self._save.stop()
        if self.fresh or self.doc is self._last and not version or self._last is None and not self.doc["copies"]:
            return True                                       # uno que nunca ha tenido piezas no se guarda
        try:
            self.a.save(tr("Guardada a mano") if version else None)
            self._last = self.doc
            if version:
                self._after_save()
        except OSError as e:
            self._not_saved(tr("No se ha podido guardar el ensamblaje: ") + claro(e))
            return False
        self._unsaved = ""
        return True

    def rename(self) -> None:
        import shell_rename as SRN
        if SRN.here(self, self.doc["name"], self.set_name):
            return
        n = self._name(tr("Nombre del ensamblaje:"), self.doc["name"])
        if n:
            self.set_name(n)

    def set_name(self, n: str) -> None:
        def go(a):
            a.change("Cambiar el nombre", lambda d: d.update(name=n[:200]))
        self.do("Cambiar el nombre", go)

    def versions(self) -> list[dict]:
        return A.STORE.versions(self.cfg, self.doc["id"])

    def restore(self, path: str) -> None:
        try:
            old = A.STORE.restore_version(path)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
            return

        def go(a):
            a.change("Volver a una versión", lambda d: d.update({k: copy.deepcopy(old[k]) for k in ("params", "parts", "copies", "joints", "accepted")},
                                                                next=max(old["next"], d["next"])))
        self.do("Volver a una versión", go, refit=True)

    def open_path(self, path: str) -> bool:
        """Soltar un archivo, o abrirlo con el ensamblaje delante: un STEP o un IGES es una pieza más."""
        if IM.takes(path):
            self.add_file(path)
            return True
        return False

    def drop(self, path: str) -> bool:
        """Soltar en el lienzo: un STEP, un IGES o una pieza de FORMS entran en el ensamblaje."""
        if not K.is_forms(path) or A.is_assembly(path):
            return self.open_path(path)
        try:
            doc, note = ST.STORE.bring(self.cfg, path)
            self.add_form(doc["id"])
            if note:
                self._info(note)
        except (OSError, ValueError) as e:
            self._warn(claro(e))
        return True

    def shutdown(self, saved: bool = False) -> None:
        """`saved`: ya se ha guardado, o se ha dicho que se pierda."""
        self.cancel.set()
        if not saved:
            self._last_save()
        self._save.stop()
        self.v.release_gl()


