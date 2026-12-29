"""FORMS: editar una pieza dentro de su ensamblaje, en la ventana (D-301, lámina «FormsEditar»). Las cuentas y los archivos, en `forms.inplace`.

`Inside` presta la mesa de siempre de una pieza (`FormsView`) a la que se edita: la que hubiera abierta espera a un lado y vuelve tal cual. Mientras,
`FormsView.inside` lo dice, lo guardado va al borrador y las demás piezas se ven atenuadas en su sitio (`FormsViewer.around`), sin poder tocarlas.
`AfterEdit` es lo que se enseña al terminar si algo ha dejado de cuadrar; nada se arregla ni se quita solo.
"""
from __future__ import annotations

import math
import os

import numpy as np
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QDialog, QFrame, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QRadioButton, QVBoxLayout, QWidget

import render_icons as RI
import shell_inside_old as OLD
import theme as T
from forms import assembly as A
from forms import doc as D
from forms import inplace as IP
from forms import session as SS
from forms_assembly_canvas import full
from forms_canvas import ACCENT, DRAW, ON_FACE, UP
from settings_link import tr
from textos import claro

MODES = (("dim", "Atenuadas"), ("full", "Normales"), ("off", "Ocultas"))
QSS = f"""
QFrame#fiBand {{ background: {ACCENT}; border: 0; }}
QFrame#fiBand QLabel {{ color: {T.INK}; font-size: 13px; background: transparent; }}
QFrame#fiCard {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 10px; }}
QFrame#fiCard[on="true"] {{ border: 2px solid {ACCENT}; }}
QRadioButton {{ color: {RI.STRONG}; font-weight: 700; background: transparent; }}
QRadioButton::indicator {{ width: 10px; height: 10px; border-radius: 7px; border: 2px solid {T.MUTED}; }}
QRadioButton::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
"""


class CopiesDialog(QDialog):
    """Está varias veces: ¿todas, o una distinta solo aquí? Se pregunta al entrar: así se sabe desde el principio qué se cambia."""

    def __init__(self, parent, name: str, n: int, taken):
        super().__init__(parent)
        from forms_panels import button, label
        self.n = n
        self.setWindowTitle(tr("Editar aquí"))
        self.setStyleSheet(f"QDialog {{ background: {T.SURFACE}; }}" + QSS)
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(label(tr("Hay {} iguales").format(n), "fmTitle", False))
        lay.addWidget(label(tr("«{}» está {} veces en el ensamblaje. ¿Qué quieres cambiar?").format(name, n), "fmBody"))
        self.g, self.cards = QButtonGroup(self), []
        for k, (t, say) in enumerate(((tr("Las {}").format(n), "Siguen siendo la misma pieza: lo que hagas en una sale en todas."),
                                      (tr("Solo esta"), "Se hace una pieza nueva a partir de esta. Las otras no cambian."))):
            c = QFrame()
            c.setObjectName("fiCard")
            v = QVBoxLayout(c)
            b = QRadioButton(t)
            self.g.addButton(b, k)
            v.addWidget(b)
            v.addWidget(label(say))
            self.cards.append(c)
            lay.addWidget(c)
        k = 2
        while f"{name} ({k})" in taken:
            k += 1
        self.name = QLineEdit(f"{name} ({k})")
        self.name.setAccessibleName(tr("Nombre de la pieza nueva"))
        self.cards[1].layout().addWidget(self.name)
        self.ok = button("", self.accept, primary=True)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(button("Cancelar", self.reject))
        h.addWidget(self.ok)
        lay.addLayout(h)
        self.g.idToggled.connect(lambda *_: self._look())
        self.g.button(0).setChecked(True)
        self.ok.setDefault(True)
        self.setFixedWidth(400)

    @property
    def only(self) -> bool:
        return self.g.checkedId() == 1

    def _look(self) -> None:
        self.name.setVisible(self.only)
        self.ok.setText(tr("Editar solo esta") if self.only else tr("Editar las {}").format(self.n))
        for k, c in enumerate(self.cards):
            c.setProperty("on", k == self.g.checkedId())
            c.style().unpolish(c)
            c.style().polish(c)

    def ask(self) -> tuple[bool, str] | None:
        return (self.only, self.name.text().strip()[:200] if self.only else "") if self.exec() == QDialog.Accepted else None


def op_name(part: dict, fid: str) -> str:
    f = next((x for x in part["features"] if x["id"] == fid), None)
    if f is None:
        return tr("Una operación")
    same = [x["id"] for x in part["features"] if x["type"] == f["type"]]
    return f.get("name") or f"{tr(D.COMBINE.get(f.get('op'), '') or D.NAMES[f['type']])} {same.index(fid) + 1}"


def stopped(part: dict, failed) -> str:
    """Las operaciones que no han salido y por qué. Lo demás de la pieza sigue, y a ninguna se le busca otra cara por su cuenta."""
    return " ".join(f"«{op_name(part, x['feature'])}» {tr('se ha parado')}: {x['message'].rstrip('.')}." for x in failed) \
        + " " + tr("Lo demás sigue; no he buscado otro sitio por mi cuenta.")


def choose(parent, text: str, options) -> str:
    """Una pregunta con varias salidas: [(clave, texto)], la última es la que no hace nada."""
    b = QMessageBox(QMessageBox.Question, "FORMS", tr(text), QMessageBox.NoButton, parent)
    got = {b.addButton(tr(t), QMessageBox.RejectRole if k == "" else QMessageBox.AcceptRole): k for k, t in options}
    b.exec()
    return got.get(b.clickedButton(), "")


class Inside:
    def __init__(self, host, asm, draft: dict):
        self.host, self.asm, self.draft = host, asm, draft
        self.mode = "dim"
        self.name = draft["doc"]["name"]
        v = host.v
        self.was = {k: getattr(host, k) for k in ("s", "fresh", "_last", "sel", "started", "group", "picked", "tool")}
        self.cams = [(c.view, c.ortho, c.yaw, c.pitch, c.dist, c.radius, c.roll, c.target.copy()) for c in v.layout3d.cams]
        self.again = IP.changed(draft)                       # se sigue uno que se quedó a medias
        self.m = full(A.item(asm.doc, "copies", draft["copy"])["m"])

    # ------------------------------------------------------------------ entrar y salir
    def enter(self) -> None:
        h = self.host
        h.save_now()
        h.inside, h.asm = self, None
        self.asm.v.cancel()
        self.asm.hide()
        h.v.cancel()
        h.s = SS.Session(h.engine, self.draft["doc"], self.asm.a.mesh, IP.folder(h.cfg, self.draft["asm"]))
        h.s.simple = self.was["s"].simple
        h.fresh, h._last, h.sel, h.started, h.group, h.picked = False, self.draft["doc"], "", True, "", []
        self._chrome(True)
        self._around()
        h.ui.sheet.clear()
        h.ui.weld.reset()
        h.set_tool("select")
        self._cams()
        h.fold_tab.setEnabled(True)
        h.ui.cover_show()
        h.docChanged.emit()
        h.rebuild(False)

    def leave(self) -> None:
        """La mesa, como estaba, y el ensamblaje delante."""
        h = self.host
        h._save.stop()
        h.v.cancel()
        h.inside, h.v.around = None, []
        self._chrome(False)
        for k, val in self.was.items():
            if k != "tool":
                setattr(h, k, val)
        h.ui.sheet.clear()
        h.ui.weld.reset()
        h.set_tool("select")
        h.v.shown = None
        h._show()
        for c, (view, ortho, *rest, target) in zip(h.v.layout3d.cams, self.cams):
            c.view, c.ortho, (c.yaw, c.pitch, c.dist, c.radius, c.roll), c.target = view, ortho, rest, target
        h.asm = self.asm
        h.fold_tab.setEnabled(False)
        h.ui.cover_show()
        h.docChanged.emit()
        self.asm.v.setFocus()

    def _cams(self) -> None:
        """Se sigue mirando desde el mismo sitio, si la pieza no está tumbada; si lo está, se encuadra en sus propios ejes."""
        v, a = self.host.v, self.asm.v
        r, t = self.m[:3, :3], self.m[:3, 3]
        if r[2, 2] < 0.999999:
            return v.fit()
        turn = math.degrees(math.atan2(r[1, 0], r[0, 0]))
        c, src = v.layout3d.cams[v.layout3d.active], a.layout3d.cams[a.layout3d.active]
        c.view, c.ortho = "persp", src.ortho
        c.yaw, c.pitch, c.dist, c.radius, c.fov, c.roll = src.yaw - turn, src.pitch, src.dist, src.radius, src.fov, src.roll
        c.target = UP @ (r.T @ (UP.T @ src.target - t))
        v._fit = False
        v.cameraChanged.emit(v.layout3d.active)

    # ------------------------------------------------------------------ las demás piezas
    def _around(self) -> None:
        a, back = self.asm, np.linalg.inv(self.m)
        self.host.v.around = [] if self.mode == "off" else [
            {"id": k, "name": it["name"], "shown": it["shown"], "m": back @ it["m"], "color": it["color"], "dim": self.mode == "dim"}
            for k, it in a.v.items.items() if k != self.draft["copy"]]

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        for k, b in self.mode_btn.items():
            b.setChecked(k == mode)
        self._around()
        self.host.repaint()

    # ------------------------------------------------------------------ lo que se ve de más
    def _chrome(self, on: bool) -> None:
        from forms_assembly_panels import flow
        from forms_panels import button, label
        ui = self.host.ui
        for w in (ui.name, ui.out):
            w.setVisible(not on)
        ui.r_title.setText(self.name if on else tr("Árbol y propiedades"))
        if not on:
            for sig, c in self.links:
                sig.disconnect(c)
            for w in (self.band, self.keys, self.side):
                w.hide()
                w.deleteLater()
            return
        ui.work.setStyleSheet(QSS)
        self.keys = QWidget()
        h = QHBoxLayout(self.keys)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(button("Cancelar", self.cancel, "Deja la pieza y el ensamblaje como estaban"))
        self.ok = button("✓ Terminar", self.finish, "Pone el cambio en el ensamblaje, en un paso, y revisa uniones y choques", True)
        h.addWidget(self.ok)
        ui.name.parentWidget().layout().addWidget(self.keys)
        self.band = QFrame()
        self.band.setObjectName("fiBand")
        self.band.setFixedHeight(34)
        h = QHBoxLayout(self.band)
        h.setContentsMargins(14, 0, 10, 0)
        n = len(IP.copies(self.asm.doc, self.draft["copy"]))
        more = " · " + (tr("solo esta copia") if self.draft["only"] else f"{n} {tr('copias')}") if n > 1 else ""
        more += " · " + tr("importada") if self.draft["kind"] in ("step", "iges") else ""
        self.text = label("", "", False)
        self.text.setText(f"<b>{tr('Editando')} «{_esc(self.name)}»</b>&nbsp; {tr('dentro de')} {_esc(self.asm.doc['name'])}{more}")
        self.text.setMinimumWidth(1)
        h.addWidget(self.text, 1)
        ui.mid.insertWidget(0, self.band)
        self.side = QWidget()
        both = QVBoxLayout(self.side)
        both.setContentsMargins(0, 6, 0, 0)
        self.rest, self.lean = QWidget(), QWidget()
        both.addWidget(self.rest)
        both.addWidget(self.lean)
        v = QVBoxLayout(self.rest)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        v.addWidget(label("LAS DEMÁS PIEZAS", "fmLbl", False))
        seg = QFrame()
        seg.setObjectName("fmSeg")
        s = QHBoxLayout(seg)
        s.setContentsMargins(3, 3, 3, 3)
        self.mode_btn = {}
        for k, t in MODES:
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.setChecked(k == self.mode)
            b.clicked.connect(lambda _=0, k=k: self.set_mode(k))
            s.addWidget(b)
            self.mode_btn[k] = b
        v.addWidget(seg)
        say = tr("«Terminar» vuelve al ensamblaje y revisa uniones y choques.")
        if self.draft["kind"] == "form":
            say += " " + (tr("Se guarda como una pieza nueva de FORMS.") if self.draft["only"] else tr("El cambio queda también en la pieza «{}» de FORMS.").format(self.name))
        v.addWidget(label(say))
        self.came = label("")
        self.off = button("Quitar mis cambios", self.only_file, "Deja la pieza como vino en su archivo. Se puede deshacer")
        if self.draft["kind"] in ("step", "iges"):
            v.addWidget(self.came)
            v.addLayout(flow(self.off))
        v = QVBoxLayout(self.lean)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        v.addWidget(label("APOYARSE EN LAS DEMÁS", "fmLbl", False))
        self.magnet = QCheckBox(tr("Imán a las otras piezas"))
        self.magnet.setChecked(True)
        self.magnet.toggled.connect(lambda on: setattr(self.host.v, "lean", on))
        self.host.v.lean = True
        v.addWidget(self.magnet)
        v.addWidget(label("Se pega a sus centros, esquinas y aristas, y dice de qué pieza son."))
        v.addLayout(flow(button("Medir hasta…", lambda: self.host.set_tool("dim"), "Toca dos puntos, de esta pieza o de otra"),
                         button("Proyectar arista", lambda: self.host.set_tool("project"), "Copia en tu cara una arista de otra pieza, para dibujar apoyándote en ella")))
        self.taken = label("")
        v.addWidget(self.taken)
        ui.std.layout().addWidget(self.side)
        self.links = [(self.host.toolChanged, self.host.toolChanged.connect(lambda _t: self.sync())),
                      (self.host.changed, self.host.changed.connect(self.sync))]

    def sync(self) -> None:
        """Al dibujar, en qué apoyarse; si no, cómo se ven las demás."""
        h = self.host
        on = h.tool in (*DRAW, *ON_FACE, "dim", "project")
        self.lean.setVisible(on)
        self.rest.setVisible(not on)
        if self.draft["kind"] in ("step", "iges"):
            n = len(self.mine())
            file = os.path.basename((A.item(self.asm.doc, "parts", self.draft["part"])["link"] or {}).get("path", ""))
            self.came.setText(tr("Vino de «{}», que no se toca.").format(file) + " " + (tr("Encima llevas 1 operación tuya.") if n == 1 else tr("Encima llevas {} operaciones tuyas.").format(n) if n else
                              tr("Lo que hagas va encima y se conserva si llega un archivo nuevo.")))
            self.off.setVisible(n > 0)
        got = [f for f in h.part["features"] if f.get("taken")]
        self.taken.setVisible(bool(got))
        self.taken.setText(tr("Traído de otra pieza:") + " " + ", ".join(f"{f['name']} ({f['taken']})" for f in got[-4:]) + ". "
                           + tr("Son copias: si luego mueves la otra, no se mueven solas."))

    def mine(self) -> list[dict]:
        """Lo que has hecho encima del archivo; un croquis ya usado va con su operación y no cuenta aparte."""
        fs = [f for f in self.host.part["features"] if f["type"] != "import"]
        used = {f["sketch"] for f in fs if isinstance(f.get("sketch"), str)}
        return [f for f in fs if f["id"] not in used]

    def only_file(self) -> None:
        n = len(self.mine())
        gone = {f["id"] for f in self.host.part["features"] if f["type"] != "import"}
        if gone and self.host._ask(tr("Se quitan tus {} operaciones y queda como vino. ¿Seguir?").format(n) if n > 1 else tr("Se quita tu operación y queda como vino. ¿Seguir?")):
            self.host.change("Quitar mis cambios", lambda p: p.__setitem__("features", [f for f in p["features"] if f["id"] not in gone]))

    def tell(self) -> None:
        self.host.ui.say(tr("Estás editando «{}» dentro de «{}»: termina o cancela antes").format(self.name, self.asm.doc["name"]))

    def touched(self, cid: str) -> None:
        """Se ha tocado otra pieza."""
        self.host.ui.say(tr("Estás editando «{}». Termina antes de pasar a «{}»").format(self.name, self.asm.names[cid]))

    # ------------------------------------------------------------------ guardar, cancelar, terminar
    def save(self) -> bool:
        h = self.host
        h._save.stop()
        if h.s.doc is h._last:
            return True
        try:
            self.draft["doc"] = h.s.doc
            IP.keep(h.cfg, self.draft)
            h._last = h.s.doc
        except OSError as e:
            h._not_saved(tr("No se ha podido guardar lo que llevas: ") + claro(e))
            return False
        h._unsaved = ""
        return True

    def cancel(self) -> bool:
        h = self.host
        if h.busy:
            h.ui.say("Espera un momento: aún está calculando")
            return False
        self.draft["doc"] = h.s.doc
        if IP.changed(self.draft):
            n = len(h.s._undo)
            say = tr("Has hecho {} en «{}». ¿Los quito?").format(f"{n} {tr('cambios')}", self.name) if n > 1 and not self.again else \
                tr("Has cambiado «{}». ¿Quito lo que has hecho?").format(self.name)
            if not h._ask(say):
                return False
        self.leave()
        IP.cancel(h.cfg, self.draft["asm"])
        return True

    def finish(self, how: str = "") -> bool:
        h, a = self.host, self.asm
        if h.busy:
            h.ui.say("Espera un momento: aún está calculando")
            return False
        h.v.cancel()
        if h.s.stale or h.s.error:
            h.ui.say("Hay una operación que no sale: arréglala o quítala antes de terminar")
            return False
        self.save()
        old, draft = a.a.doc, self.draft

        def go():
            done = IP.finish(a.a, draft, how)
            if not done.changed:
                return done, None, None
            rev = None
            try:
                rev = IP.review(a.a, done, old, h.bg.progress, h.cancel)
            except (ValueError, RuntimeError) as e:          # hecho está: lo que falla es revisarlo
                rev = {"error": claro(e), "joints": [], "clashes": [], "failed": [], "good": 0}
            return done, rev, a._gather()

        def end(got, err):
            if isinstance(err, IP.Conflict):
                return self._conflict(err)
            if err is not None:
                h.ui.say(claro(err))
                return
            done, rev, seen = got
            self.leave()
            if not done.changed:
                a.ui.say("Sin cambios: todo sigue como estaba")
                return
            a.got, a._last = seen, a.a.doc
            a._changed_doc()
            a._touched(f"Editar «{self.name}»")
            a.sel = [draft["copy"]]
            a.after = {"done": done, "old": old, "rev": rev, "name": self.name}
            if a.hits is not None:
                a.stale_hits = True
            a.set_tab("unir" if rev["joints"] else "piezas")
            a._show()
            if not problems(a):
                a.after = None
                a.changed.emit()
                k = rev["good"]
                a.ui.say(f"{self.name} {tr('cambiado')}. " + (f"{k} {tr('unión bien' if k == 1 else 'uniones bien')}, " if k else "") + tr("sin choques nuevos"), 9000)
        return h.work(go, end, "Poniendo la pieza en su sitio…")

    def _conflict(self, err) -> None:
        h = self.host
        if err.state == "changed":
            say = tr("{} No la he tocado.\n\n«Como pieza nueva»: la original se queda como está y aquí se usa la tuya.\n"
                     "«Encima de la otra»: la original pasa a ser la tuya; lo que había queda en sus versiones.").format(err)
            opts = [(IP.NEW, "Como pieza nueva"), (IP.OVER, "Encima de la otra"), ("", "Seguir editando")]
        else:
            say = tr("{} Puedes guardar la tuya como una pieza nueva.").format(err)
            opts = [(IP.NEW, "Como pieza nueva"), ("", "Seguir editando")]
        how = h._three(say, opts)
        if how:
            self.finish(how)


def _esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;")


# ---------------------------------------------------------------------------------------------- desde el ensamblaje
def edit(a, cid: str) -> bool:
    """«Editar aquí» la pieza de esa copia: pregunta lo que haga falta y entra."""
    h = a.host
    if a.busy or h.busy or a.why or h.inside:
        return False
    p = A.item(a.doc, "parts", A.item(a.doc, "copies", cid)["part"])
    if p["id"] in a.got["errors"] or p["id"] not in a.got["shown"]:
        a.ui.say("Esa pieza no se puede calcular: no hay qué editar")
        return False
    left = IP.pending(a.cfg, a.doc)
    if left and IP.changed(left) and not resume(a, left):
        return False
    if h.inside:                                             # ha elegido seguir con la de antes
        return True
    n, only, name = len(IP.copies(a.doc, cid)), False, ""
    st = IP.before(a.cfg, a.doc, cid)
    if st == "changed":
        how = h._three(tr("«{}» ha cambiado en FORMS desde que la pusiste aquí. ¿Cuál editas?").format(p["name"]),
                       [("now", "La de ahora: la actualizo y entro"), ("here", "La de aquí, como pieza nueva"), ("", "Ninguna")])
        if how == "now":
            return a.do("Actualizar pieza", lambda x: x.refresh(p["id"]), lambda _o: edit(a, cid), text="Leyendo el original…")
        if not how:
            return False
        only = True
    elif st != "ok":
        if not h._ask(tr("La pieza «{}» {} en FORMS. ¿Edito la de aquí como una pieza nueva?").format(p["name"], tr("ya no está" if st == "missing" else "no se puede leer"))):
            return False
        only = True
    if only:
        name = p["name"]
    elif n > 1:
        got = h._copies(p["name"], n, {x["name"] for x in a.doc["parts"]})
        if got is None:
            return False
        only, name = got
    a.save_now()
    try:
        draft = IP.start(a.cfg, a.doc, cid, only, name)
    except (OSError, ValueError) as e:
        a.ui.say(claro(e))
        return False
    Inside(h, a, draft).enter()
    return True


def resume(a, left: dict | None = None) -> bool:
    """¿Se quedó algo a medias en este ensamblaje? Se pregunta; nunca se quita solo. False si se deja para luego."""
    left = left or IP.pending(a.cfg, a.doc)
    if not left:
        return True
    if not IP.changed(left):
        IP.cancel(a.cfg, a.doc["id"])
        return True
    how = a.host._three(tr("Te quedaste editando «{}» dentro de este ensamblaje, y lo que hiciste está guardado.").format(left["doc"]["name"]),
                        [("go", "Seguir editando"), ("drop", "Quitar lo que hice"), ("", "Ahora no")])
    if how == "go":
        Inside(a.host, a, left).enter()
    elif how == "drop":
        IP.cancel(a.cfg, a.doc["id"])
    return bool(how)


# ---------------------------------------------------------------------------------------------- al terminar, ¿cuadra?
def problems(a) -> list[tuple[str, dict]]:
    """Lo que sigue sin cuadrar de la última edición: lo que ya se ha quitado, arreglado o aceptado no cuenta."""
    if not a.after:
        return []
    r, bad = a.after["rev"], a.got["report"].failed
    here, ok = {j["id"] for j in a.doc["joints"]}, {frozenset(x["of"]) for x in a.doc["accepted"]}
    have = {c["id"] for c in a.doc["copies"]}
    return [("joint", x) for x in r["joints"] if x["id"] in here and x["id"] in bad] \
        + [("clash", x) for x in r["clashes"] if {x["a"], x["b"]} <= have and frozenset((x["a"], x["b"])) not in ok] \
        + [("text", {"text": t}) for t in [*r["failed"], *([r["error"]] if r.get("error") else [])]]


def fill(ui) -> None:
    """Las tarjetas del panel del ensamblaje."""
    from forms_assembly_panels import dot, flow, line
    from forms_panels import button, label
    a = ui.v
    ps = problems(a)
    if not ps:
        a.after = None
        return
    f, name = a.after, a.after["name"]
    good = f["rev"]["good"]
    n = len(ps)
    ui._text(f"«{name}» {tr('ha cambiado')}. " + (f"{good} {tr('unión sigue bien' if good == 1 else 'uniones siguen bien')}. " if good else "")
             + (tr("Hay 1 cosa que mirar.") if n == 1 else tr("Hay {} cosas que mirar.").format(n)), "warn")
    ui._head("YA NO CUADRA", str(n))
    names, js = a.names, A.joint_names(a.doc)
    for kind, x in ps:
        if kind == "joint":
            say, right = x["text"], ""
            title = js[x["id"]]
            bs = [button("Ir al sitio", lambda j=x["id"]: go_joint(a, j)), button("Quitar la unión", lambda j=x["id"]: a.remove_joint(j))]
        elif kind == "clash":
            title, right = tr("Choque nuevo"), A._volume(x["volume"])
            say = f"«{names[x['a']]}» {tr('y')} «{names[x['b']]}» {tr('se meten una en otra.')}"
            bs = [button("Ir al sitio", lambda x=x: go_clash(a, x)),
                  button("Es a propósito", lambda x=x: a.do("Aceptar el choque", lambda s: s.accept(x)))]
        else:
            title, right, say, bs = tr("No se ha podido revisar"), "", x["text"], []
        from forms_assembly_panels import card
        c, lay = card("bad")
        lay.addLayout(line(dot(T.DANGER), label(title, "fmBody", False), None, label(right, "fmHint", False)))
        lay.addWidget(label(say))
        if bs:
            lay.addLayout(flow(*bs))
        ui.p_lay.addWidget(c)
    again = button(tr("Volver a editar «{}»").format(name), lambda: edit(a, f["done"].copies[0] if a.sel[:1] == [] or a.sel[0] not in f["done"].copies else a.sel[0]), primary=True)
    ui.p_lay.addWidget(again)
    w = QWidget()
    w.setLayout(flow(button("Deshacer el cambio", lambda: take_back(a)), button("Dejarlo así", lambda: (setattr(a, "after", None), a.changed.emit()))))
    ui.p_lay.addWidget(w)
    ui.p_lay.addWidget(label("Solo se ha revisado lo que toca a esa pieza. Nada se arregla ni se quita solo."))


def _box(a, cid: str) -> np.ndarray:
    b = np.array(a.v.items[cid]["shown"].result["body"]["bbox"], float)
    m = a.v.items[cid]["m"]
    q = np.array([[x, y, z] for x in b[:, 0] for y in b[:, 1] for z in b[:, 2]]) @ m[:3, :3].T + m[:3, 3]
    return np.array([q.min(axis=0), q.max(axis=0)])


def go_joint(a, jid: str) -> None:
    j = A.item(a.doc, "joints", jid)
    a.tab = "unir"
    a.select([], jid)
    boxes = [_box(a, j[k]["copy"]) for k in "ab" if j[k]["copy"] in a.v.items]
    if boxes:
        a.v.go_to(min(boxes, key=lambda b: float(np.linalg.norm(b[1] - b[0]))))      # la más pequeña dice dónde


def go_clash(a, x: dict) -> None:
    a.select([x["a"], x["b"]])
    a.v.go_to(x["bbox"])
    a.v.crash = {"bbox": x["bbox"], "text": f"{a.names[x['a']]} {tr('y')} {a.names[x['b']]} · {A._volume(x['volume'])} {tr('en común')}"}
    a.v.update()


def take_back(a) -> None:
    """«Deshacer el cambio»: el ensamblaje vuelve a antes de editar, y la pieza de FORMS también si nadie la ha tocado después."""
    f = a.after

    def go(s):
        if not any(d is f["old"] for _n, d in s._undo):
            raise ValueError("Ya no se puede deshacer desde aquí")
        while s.doc is not f["old"]:
            s.undo()
        return IP.give_back(a.cfg, f["done"])

    def then(ok):
        a.after = None
        a._touched(f"Deshacer: editar «{f['name']}»")
        a.changed.emit()
        a.ui.say("Como estaba antes de editarla" if ok else "El ensamblaje está como antes. La pieza de FORMS se ha cambiado después: esa no la he tocado", 9000)
    a.do("", go, then, quiet=True)
