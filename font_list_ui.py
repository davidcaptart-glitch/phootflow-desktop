"""LETRA (D-540): la lista de fuentes de VECTOR, con las tuyas primero, y el camino de ida y vuelta para hacerse una.

Desde VECTOR se hace en el mismo dibujo (parte «Letra») y, al guardarla, se vuelve al texto con ella puesta. Desde la lista de GRAPHICS se abre un dibujo nuevo
en VECTOR y, al guardarla, se vuelve allí. Una letra tuya que has cambiado después no cambia sola en los diseños que ya la llevaban: al abrirlos se pregunta."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QLineEdit, QMessageBox, QVBoxLayout, QWidget

import font_files as FX
import font_mine as FN
import font_start_ui as FS
import theme as T
from jewelry import ui_kit as K
from settings_link import tr

MOST = 40                                 # las que se enseñan al buscar


class Row(QAbstractButton):
    """Una fuente: su nombre escrito con ella y de dónde sale."""

    def __init__(self, family: str, note: str, tone: str, on: bool):
        super().__init__()
        self.family, self.note, self.tone = family, note, tone
        self.setCheckable(True)
        self.setChecked(on)
        self.setFixedHeight(61)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(f"{family}. {note}")
        self.setToolTip(family)

    def sizeHint(self) -> QSize:
        return QSize(200, 61)

    def nextCheckState(self) -> None:
        pass                                                              # lo marca la página cuando el texto ya la lleva

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        on = self.isChecked()
        p.setBrush(QColor(T.SURFACE_3 if self.underMouse() and not on else T.SURFACE_2))
        p.setPen(QPen(QColor(self.tone), 2.4) if on or self.hasFocus() else Qt.NoPen)
        p.drawRoundedRect(r, 8, 8)
        f = QFont(self.family)
        f.setPixelSize(30)
        fm = _metrics(f)
        w = max(1.0, fm.horizontalAdvance(self.family))
        room = r.width() - 24
        f.setPixelSize(max(11, round(min(30.0, 29 * room / w, 30 * 36 / max(1.0, fm.height())))))
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(r.left() + 11, r.top() + 2, room, 38), Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine, self.family)
        p.setFont(T.ui_font(T.UI_TEXT, 11))
        p.setPen(QColor(T.TEXT_SOFT))
        p.drawText(QRectF(r.left() + 12, r.bottom() - 20, room, 16), Qt.AlignLeft | Qt.AlignVCenter, self.note)

    def enterEvent(self, e) -> None:
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self.update()
        super().leaveEvent(e)


def _metrics(f: QFont):
    from PySide6.QtGui import QFontMetricsF
    return QFontMetricsF(f)


# ---------------------------------------------------------------- los textos de un dibujo
def texts(doc) -> list[dict]:
    """Los textos de un documento de VECTOR, estén en el grupo que estén."""
    out = []

    def rec(n):
        if isinstance(n, dict):
            if n.get("type") == "text" and "family" in n:
                out.append(n)
            for v in n.values():
                if isinstance(v, (dict, list)):
                    rec(v)
        elif isinstance(n, list):
            for v in n:
                rec(v)
    rec((doc or {}).get("root") or (doc or {}).get("layers") or doc)
    return out


def chosen(view) -> list[dict]:
    import vector_ops as VO
    return [n for n in VO.leaves(view.doc, view.canvas.sel) if n.get("type") == "text"]


def put_on(view, family: str, ids=None) -> int:
    """La pone en los textos elegidos (o en esos ids); el siguiente texto también la llevará. Un paso de Ctrl+Z."""
    c = view.canvas
    c.text_defaults["family"] = family
    if ids is not None:
        have = {n["id"] for n in texts(view.doc)}
        c.set_selection([i for i in ids if i in have])
    todo = chosen(view)
    if todo:
        view._do(tr("Fuente"), lambda tx: [tx.set(n, "family", family) for n in todo])
        c._place_editor()
    c.update()
    return len(todo)


class FontsPage(QWidget):
    """La página «Fuentes» del panel de VECTOR."""

    def __init__(self, deck):
        super().__init__()
        self.deck, self.view, self.store = deck, deck.view, FS.store_of(deck.view)
        self.rows: list[Row] = []
        self._seen, self.tone = None, deck.fc.color(deck.env)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        say = K.VK.Words(tr("La misma lista en Graphics, Flow, Vector y Marca"))
        say.setObjectName("muted")
        v.addWidget(say)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Buscar una fuente…"))
        self.find.setAccessibleName(tr("Buscar una fuente"))
        self.find.setClearButtonEnabled(True)
        self.wait = QTimer(self, singleShot=True, interval=160)
        self.wait.timeout.connect(self.fill)
        self.find.textChanged.connect(self.wait.start)
        v.addWidget(self.find)
        self.head = K.title(tr("Mías"))
        v.addWidget(self.head)
        self.box = QVBoxLayout()
        self.box.setSpacing(9)
        v.addLayout(self.box)
        self.empty = K.VK.Words("")
        self.empty.setObjectName("muted")
        v.addWidget(self.empty)
        v.addWidget(K.title(tr("Hacer una")))
        self.b_new = K.act("+  " + tr("Crear una fuente"), lambda: self.make("new"), "primary")
        v.addWidget(self.b_new)
        from font_ui import _pair
        self.b_like, self.b_mix = K.act(tr("Una como esta…"), lambda: self.make("like")), K.act(tr("Mezclar varias…"), lambda: self.make("mix"))
        self.b_like.setToolTip(tr("Parte de una copia de la fuente que lleva el texto elegido, si su licencia lo deja"))
        v.addWidget(_pair(self.b_like, self.b_mix))
        self.b_go = K.act("", lambda: self.make("go"))
        self.b_go.setToolTip(tr("La letra que lleva este dibujo, para seguir cambiándola"))
        v.addWidget(self.b_go)
        self.say = K.VK.Words("")
        self.say.setObjectName("muted")
        v.addWidget(self.say)
        v.addStretch(1)

    # ---- la lista
    def now(self) -> str:
        t = chosen(self.view) if self.view.doc else []
        return (t[0] if t else self.view.canvas.text_defaults).get("family") or "Segoe UI"

    def items(self) -> list[tuple[str, str]]:
        """[(familia, nota)]: las tuyas siempre; al buscar, también las demás que hay para usar."""
        import graphics_elements as GE
        import graphics_fonts as GF
        import graphics_online as O
        meta, out, seen = O.font_meta(self.store), [], set()
        q, now, sel = O._ascii(self.find.text().strip()), self.now(), bool(self.view.doc and chosen(self.view))
        for p in O.user_font_files(self.store):
            m = meta.get(os.path.basename(p), {})
            for fam in [m["family"]] if m.get("made") and GE.register_fonts(self.store, [p]) else GE.register_fonts(self.store, [p]):
                if fam in seen or q not in O._ascii(fam):
                    continue
                seen.add(fam)
                if m.get("next"):
                    more = tr("la has cambiado: {n}").format(n=m["next"])
                elif fam == now and sel:
                    more = tr("puesta en este texto")
                else:
                    more = tr("de una copia") if m.get("from") else "" if m.get("made") else {"personal": tr("solo para uso personal"), "libre": ""}.get(
                        m.get("lic"), tr("licencia sin comprobar"))
                mine = tr("Tuya") if m.get("made") else tr("Añadida por ti")
                out.append((fam, f"{mine} · {more}" if more else mine))
        out.sort(key=lambda x: (x[0] != now, x[0].lower()))
        if q:
            ours = set(GF.load()) | set(GF.FILES)
            rest = [f for f in sorted(set(QFontDatabase.families()) | ours, key=str.lower) if f not in seen and not f.startswith("@") and q in O._ascii(f)]
            out += [(f, tr("De PhootFlow") if f in ours else tr("De este equipo")) for f in rest[:MOST]]
        return out

    def look(self) -> None:
        """Ha cambiado el dibujo o lo elegido: solo se rehace si cambia algo de lo que se ve."""
        if self.isVisible():
            self.wait.start()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.fill()

    def fill(self) -> None:
        tone, now = self.deck.fc.color(self.deck.env), self.now()
        items = self.items()
        font = (self.view.doc or {}).get("font")
        key = (tone, now, items, font and font.get("name"))
        if key == self._seen:
            return
        self._seen = key
        while self.box.count():
            w = self.box.takeAt(0).widget()
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.rows = []
        for fam, note in items:
            r = Row(fam, note, tone, fam == now)
            r.clicked.connect(lambda _=False, fam=fam: self.use(fam))
            self.box.addWidget(r)
            self.rows.append(r)
        q = bool(self.find.text().strip())
        self.head.setText((tr("Lo que hay") if q else tr("Mías")).upper())
        self.empty.setText("" if items else tr("Ninguna se llama así.") if q else tr("Aún no tienes ninguna tuya. Hazla aquí debajo, o busca una de las que ya hay."))
        self.empty.setVisible(not items)
        self.b_go.setVisible(bool(font))
        self.b_go.setText(tr("Seguir con «{n}»").format(n=font.get("name", "")) if font else "")
        self.say.setText(tr("Se abre en Vector y, al guardar, vuelves aquí con ella puesta en tu texto."))
        self.deck.soon.start()

    def use(self, family: str) -> None:
        import graphics_fonts as GF
        GF.need(family)
        n = put_on(self.view, family)
        self.view.st_msg.setText(tr("«{f}» puesta").format(f=family) if n else tr("El próximo texto irá con «{f}»").format(f=family))
        self._seen = None
        self.fill()

    # ---- hacerse una
    def make(self, how: str) -> None:
        d, now = self.deck, self.now()
        ids = [n["id"] for n in chosen(self.view)]
        info = None
        if how == "like":
            path = path_of(self.store, now)
            info = FS.look(self.store, path) if path else None
            if info is None or not info["lic"]:                           # se dice aquí y no se sale
                self.say.setText(tr("De «{f}» no se puede partir: {w}").format(f=now, w=tr(info["why"]) if info else tr("es una fuente del sistema, y su licencia no deja cambiarla.")))
                self.deck.soon.start()
                return
        if self.view.doc.get("font") and how != "go":                     # este dibujo ya lleva una: la otra se hace en un dibujo aparte
            why = self._apart(how, info, ids)
            if why:
                self.say.setText(why)
            return
        d.choose("font")
        d.font.home = ids
        if how == "go":
            d.font.go("fpoints")
        else:
            begin(d, how, info)

    def _apart(self, how: str, info, ids: list[str]) -> str:
        view, path, shell = self.view, self.view.path, self.view.window()

        def back(use: bool) -> None:
            if view.open_path(path):
                mc = view.mc
                mc.choose("draw")
                if use and back.family:
                    put_on(view, back.family, ids)
                mc.open("fonts")
        return go_away(shell, view.cfg_dir, "vector", back, tr("Volver al dibujo"), how, info)


def begin(deck, how: str = "new", info=None) -> None:
    """La pantalla «Partir de», con lo que se ha pedido ya puesto."""
    desk = deck.font
    desk.go("ffrom")
    if how == "like":
        desk.mixer.start_from(info["path"], info)
    elif how == "mix":
        desk.mixer.start_from("palo")
        desk.mixer.add("cuadrada")


def path_of(store, family: str) -> str:
    """El archivo de esa familia, si es de PhootFlow o tuya. Las del sistema no se buscan: no se pueden cambiar."""
    import graphics_fonts as GF
    import graphics_online as O
    meta = O.font_meta(store)
    for p in O.installed_font_files(store):
        m = meta.get(os.path.basename(p), {})
        if (m.get("family") or FX.info(p)["family"]).lower() == family.lower():
            return p
    return os.path.join(GF.HERE, GF.FILES[family] + ".ttf") if family in GF.FILES else ""


# ---------------------------------------------------------------- desde GRAPHICS y vuelta
def from_graphics(view) -> str:
    """Abre un dibujo nuevo en VECTOR para hacerse una fuente. → por qué no, o «»."""
    shell = view.window()
    if not hasattr(shell, "open_in"):
        return tr("Las fuentes se hacen en Vector, en «Letra».")
    ids, doc_id = [e["id"] for e in view.selected() if e["type"] == "text" and not e.get("locked")], view.d.get("id")

    def back(use: bool) -> None:
        shell.switch("graphics")
        fam = back.family
        if not (use and fam):
            return
        on = [e for e in view.d.get("elements") or [] if e.get("id") in ids] if view.d.get("id") == doc_id else []
        if on:
            view.rebuild([e["id"] for e in on])                          # elegidos otra vez: así ponerla en varios es un solo Ctrl+Z
            for e in on:
                view.set_prop(e, "font", fam)
            view.rebuild([e["id"] for e in on])                          # y la barra que va junto al texto
        view.elements.info.setText(tr("«{f}» guardada y puesta en {n} texto(s).").format(f=fam, n=len(on)) if on else
                                   tr("«{f}» guardada: está en «Mías».").format(f=fam))
        view.elements.show_fonts(view.elements.search.text()) if view.elements.mode == "fonts" else None
    return go_away(shell, view.cfg_dir, "graphics", back, tr("Volver a Graphics"))


def go_away(shell, cfg_dir: str, desde: str, back, label: str, how: str = "new", info=None) -> str:
    """Un dibujo nuevo en VECTOR, por «Letra», con la vuelta puesta: `back(use)` se llama al guardarla (con `back.family`) o al volver sin ella."""
    import vector_model as VM
    if not hasattr(shell, "open_in"):
        return tr("No se ha podido abrir Vector.")
    if hasattr(shell, "_entitlements"):                                   # sin VECTOR en la licencia, se dice aquí y no se crea nada
        from workspaces import gate as WG
        acc = WG.target_access("vector", shell._entitlements())
        if not acc.ok:
            return tr("Las fuentes se hacen en Vector.") + " " + acc.message
    back.band = {"env": desde, "title": tr("Una fuente para tu texto"), "note": "Al guardarla en «Mías» vuelves con ella puesta en tu texto.", "back": label, "one": True}
    d = os.path.join(cfg_dir, "vectores")
    os.makedirs(d, exist_ok=True)
    name, n = tr("Letra nueva"), 2
    while os.path.exists(os.path.join(d, name + ".pfvector")) and not _blank(os.path.join(d, name + ".pfvector")):      # la de una vez que se canceló, sin estrenar, vale
        name, n = f"{tr('Letra nueva')} {n}", n + 1
    path = os.path.join(d, name + ".pfvector")
    try:
        VM.save(VM.new_document(1080, 1080, name), path)
    except OSError:
        return tr("No se ha podido crear el dibujo: mira si queda sitio en el disco.")
    back.family, back.path = "", path
    if not shell.open_in("vector", path, desde, back):
        return tr("No se ha podido abrir Vector.")

    def letter() -> None:
        mc = getattr(shell.made("vector"), "mc", None)
        if mc is not None and mc.ready:
            mc.choose("font")
            begin(mc, how, info)
    QTimer.singleShot(0, shell, letter)
    return ""


def _blank(path: str) -> bool:
    """Un dibujo sin nada dentro ni letra empezada."""
    import vector_model as VM
    try:
        doc = VM.load(path)
    except (OSError, ValueError):
        return False
    return not doc.get("font") and not any(x.get("children") for x in VM.layers(doc))


def go_home(view, family: str) -> bool:
    """Si se vino de otro módulo a hacer esta letra, se vuelve con ella. False = no venía de fuera."""
    import shell_open as SO
    shell = view.window()
    t = SO._trips(shell) if hasattr(shell, "open_in") else []
    if not t or not getattr(t[-1]["cb"], "path", "") or not SO._same(t[-1]["cb"].path, view.path or ""):
        return False
    t[-1]["cb"].family = family
    QTimer.singleShot(0, shell, lambda: SO.go_back(shell, True))
    return True


# ---------------------------------------------------------------- una versión nueva de una tuya
def ask(parent, change: dict[str, str]) -> bool:
    """¿Poner la nueva en este diseño? Solo cambia si se dice que sí."""
    old, new = next(iter(change.items()))
    m = QMessageBox(parent.window())
    m.setWindowTitle(tr("Una letra tuya ha cambiado"))
    m.setText(tr("Este diseño lleva «{a}» y después la has cambiado: la nueva es «{b}».").format(a=old, b=new) if len(change) == 1 else
              tr("Este diseño lleva letras tuyas que has cambiado después: {l}.").format(l=", ".join(f"«{a}» → «{b}»" for a, b in change.items())))
    m.setInformativeText(tr("Si pones la nueva, mira que los textos sigan cabiendo. Se puede deshacer."))
    yes = m.addButton(tr("Poner la nueva"), QMessageBox.AcceptRole)
    no = m.addButton(tr("Dejar la de antes"), QMessageBox.RejectRole)
    m.setDefaultButton(no)
    m.exec()
    return m.clickedButton() is yes


def offer(view, env: str) -> None:
    """Al abrir un diseño: si lleva una letra tuya que has cambiado después, se pregunta cuando ya está en pantalla."""
    QTimer.singleShot(0, view, lambda: _offer(view, env))


def _offer(view, env: str) -> None:
    doc = view.d if env == "graphics" else view.doc
    if not doc or not view.isVisible():
        return
    store = FS.store_of(view)
    made = FN.made(store)
    if not any(m.get("next") for m in made.values()):
        return
    key = str(doc.get("id") or getattr(view, "path", "") or doc.get("name", ""))
    old = FN.kept(store, key)
    change = {a: b for a, b in FN.newer(store, FN.families_in(doc)).items() if a not in old}
    if not change:
        return
    if not ask(view, change):
        FN.keep(store, key, list(change))
        return
    if env == "vector":
        todo = [n for n in texts(doc) if n["family"] in change]
        view._do(tr("La letra nueva"), lambda tx: [tx.set(n, "family", change[n["family"]]) for n in todo])
        view.canvas.update()
    elif env == "graphics":
        FN.swap(doc, change)
        view.rebuild()
        view.commit()
        view.refresh_pages()
    else:
        FN.swap(doc, change)
        view.commit(tr("La letra nueva"))
        view.refresh_pages()
        view.refresh_props()
