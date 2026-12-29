"""Flow: pantalla de inicio, al nivel del Inicio nuevo de Graphics (sus piezas: `graphics_home.Hero`, `CardGrid`, `quick_icon`).

Cabecera con el degradado de PhootFlow, buscador (los documentos por nombre y tipo), accesos rápidos por tipo de documento,
«Seguir maquetando» (los documentos guardados con su portada: la primera página que tiene algo) y «Empezar con una plantilla»
(las de `flow_templates`, con su miniatura dibujada en segundo plano). No hace nada por sí misma: llama a la `FlowView` dueña
(`new_document`, `new_print_document`, `open_path`, `load_doc`…). Conserva los nombres que usan la vista y las pruebas:
`recent` (la rejilla de documentos), `recover_bar`, `recover_lbl` y `home_hint`."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea, QToolButton,
                               QVBoxLayout, QWidget)

import flow_model as FM
import flow_render as FR
import flow_store as FS
import flow_templates as TP
import graphics_home as GH
import icons as I

# (texto, icono, color del grupo de Graphics, qué hace)
QUICK = [
    ("Álbum", "wedding", "Copias de foto", ("album", None)),
    ("Revista o libro", "review", "Impresión", ("kind", FM.MULTIPAGE)),
    ("Lienzo libre", "graphics", "Redes sociales", ("kind", FM.CANVAS)),
    ("Presentación", "studio", "Presentaciones", ("kind", FM.PRESENTATION)),
    ("Diagrama", "sliders", "Documentos", ("kind", FM.DIAGRAM)),
    ("Pantalla", "eye", "Documentos", ("kind", FM.EXPERIENCE)),
    ("Imprenta", "export", "Marketing", ("print", "")),
    ("Cartelería", "artboard", "Marketing", ("print", "Cartelería")),
    ("Gran formato", "vehicle", "Marketing", ("print", "Rotulación y gran formato")),
    ("Plantillas", "lut", "Impresión", ("templates", None)),
    ("Abrir", "folder", "Personalizado", ("open", None)),
]


def cover_page(doc: dict) -> int:
    """La portada de un documento: su primera página con algo (un álbum empieza con la 1 en blanco)."""
    for i, pg in enumerate(doc.get("pages") or []):
        if pg.get("elements"):
            return i
    return 0


def sample_page(doc: dict) -> int:
    """La página que mejor enseña una plantilla: la portada si lleva fotos; si no, la primera con huecos de foto."""
    c = cover_page(doc)
    pages = doc.get("pages") or []
    has = [any(e.get("type") == "image" for e in pg.get("elements", [])) for pg in pages]
    return c if not pages or has[c] else next((i for i, h in enumerate(has) if h), c)


def fold(s: str) -> str:
    return GH.fold(s)


class FlowHome(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setObjectName("gHome")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(GH.HOME_QSS)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("gHomeBody")
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 24)
        v.setSpacing(0)
        v.addWidget(self._hero())
        content = QWidget()
        cv = self.cv = QVBoxLayout(content)
        cv.setContentsMargins(40, 0, 40, 0)
        cv.setSpacing(4)
        self.recover_bar = QFrame()
        self.recover_bar.setObjectName("banner")
        rb = QHBoxLayout(self.recover_bar)
        self.recover_lbl = QLabel("")
        rb.addWidget(self.recover_lbl, 1)
        b = QPushButton("Recuperar")
        b.setObjectName("small")
        b.clicked.connect(owner.recover_all)
        rb.addWidget(b)
        cv.addWidget(self.recover_bar)
        self.home_hint = QLabel("")
        self.home_hint.setObjectName("warn")
        self.home_hint.setWordWrap(True)
        self.home_hint.hide()
        cv.addWidget(self.home_hint)
        self.recent_title = GH._section("Seguir maquetando")
        cv.addLayout(self.recent_title)
        self.recent = GH.CardGrid(214, 156, 2)
        self.recent.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self._recent_menu)
        self.recent.activated_payload.connect(owner.open_path)
        cv.addWidget(self.recent)
        self.empty = QLabel("Aún no hay documentos. Elige arriba qué quieres hacer o parte de una plantilla; se "
                            "guardan solos.")
        self.empty.setObjectName("gEmpty")
        self.empty.setWordWrap(True)
        cv.addWidget(self.empty)
        self.more = QPushButton("Mostrar más")
        self.more.setObjectName("gMore")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.clicked.connect(self._show_more)
        self.recent.more_btn = self.more
        self.more.hide()
        cv.addWidget(self.more, 0, Qt.AlignHCenter)
        cv.addLayout(GH._section("Empezar con una plantilla"))
        self.templates = GH.CardGrid(214, 156)
        self.templates.activated_payload.connect(self._from_template)
        cv.addWidget(self.templates)
        v.addWidget(content)
        v.addStretch(1)
        self.scroll.setWidget(body)
        h.addWidget(self.scroll, 1)
        self._todo: list = []            # portadas de los documentos (se rehacen en cada refresh)
        self._tpl_todo: list = []        # miniaturas de las plantillas (una vez)
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._draw_one)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(220)
        self.search_timer.timeout.connect(self.refresh)
        self._tpl_icons: dict[str, QIcon] = {}

    # ---------------------------------------------------------- cabecera
    def _hero(self) -> QWidget:
        hero = GH.Hero()
        hero.setMinimumHeight(290)
        v = QVBoxLayout(hero)
        v.setContentsMargins(40, 34, 40, 10)
        v.setSpacing(14)
        t = QLabel("¿Qué maquetamos hoy?")
        t.setAlignment(Qt.AlignCenter)
        t.setStyleSheet("font-size: 27pt; font-weight: 700; color: white; background: transparent;")
        v.addWidget(t)
        row = QHBoxLayout()
        row.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("gSearch")
        self.search.setPlaceholderText("Busca tus documentos (álbum, revista, cartel…)")
        self.search.addAction(I.icon("search", 18), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(760)
        self.search.setMinimumWidth(320)
        self.search.textChanged.connect(lambda _: self.search_timer.start())
        row.addWidget(self.search, 4)
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(6)
        quick = QWidget()
        q = QHBoxLayout(quick)
        q.setContentsMargins(0, 0, 0, 0)
        q.setSpacing(4)
        q.addStretch(1)
        self.quick = {}
        for text, ic, group, act in QUICK:
            b = QToolButton()
            b.setObjectName("gQuick")
            b.setIcon(GH.quick_icon(ic, group))
            b.setIconSize(QSize(46, 46))
            b.setText(text)
            b.setToolTip(self._tip(act))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setFixedSize(92, 82)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, a=act: self._quick(a))
            q.addWidget(b)
            self.quick[text] = b
        q.addStretch(1)
        quick.setFixedHeight(92)
        v.addWidget(quick)
        return hero

    @staticmethod
    def _tip(act) -> str:
        kind, arg = act
        if kind == "kind":
            return f"{FM.KINDS[arg]}: {FM.KIND_HINT[arg]}"
        return {"album": "Álbum de laboratorio: con la medida, las páginas y los precios de tu laboratorio",
                "print": {"": "Imprenta y fabricación: tarjetas, lonas, packaging, textil, stands… a medida real",
                          "Cartelería": "Cartelería: pósters A4 a A0, 50×70, 70×100 y mupis",
                          "Rotulación y gran formato": "Rotulación y gran formato: lonas, vallas, roll-ups, vinilos, "
                                                       "rótulos y photocalls"}.get(arg, ""),
                "templates": "Nuevo desde plantilla: revista o álbum de boda, propuesta, tríptico, moodboard…",
                "open": "Abrir un archivo .pfflow"}.get(kind, "")

    def _quick(self, act) -> None:
        kind, arg = act
        o = self.owner
        if kind == "kind":
            o.new_document(arg)
        elif kind == "album":
            import flow_albums_ui as FAU
            FAU.new_album(o)
        elif kind == "print":
            o.new_print_document(arg)
        elif kind == "templates":
            import flow_story_ui
            flow_story_ui.new_from_template(o)
        else:
            o.open_file_dialog()

    # ---------------------------------------------------------- contenido
    def refresh(self) -> None:
        o = self.owner
        q = fold(self.search.text().strip())
        self.recent.clear()
        self._todo = []
        docs = FS.list_documents(o.cfg_dir)[:60]
        for path, doc in docs:
            kind = FM.KINDS.get(doc.get("kind"), "")
            if q and q not in fold(f"{doc.get('name', '')} {kind}"):
                continue
            st = FM.stats(doc)
            it = self.recent.add(doc.get("name") or "Documento sin título", f"{kind} · {st['pages']} pág.", path,
                                 design=True)
            self._todo.append((it, doc))
        self.recent.max_rows = 0 if q else max(self.recent.max_rows, 2)
        self.recent._fit()
        self.empty.setVisible(self.recent.count() == 0)
        self.empty.setText("Nada con ese nombre." if q and docs else
                           "Aún no hay documentos. Elige arriba qué quieres hacer o parte de una plantilla; se "
                           "guardan solos.")
        if not self.templates.count():
            for tid, name, group, hint, _fn in TP.TEMPLATES:
                it = self.templates.add(name, group, tid, design=True)
                it.setToolTip(f"{name}\n{hint}")
                self._tpl_todo.append((it, tid))
        self.templates.setVisible(not q)
        pend = FS.pending_recoveries(o.cfg_dir)
        self.recover_bar.setVisible(bool(pend))
        self.recover_lbl.setText(f"{len(pend)} documento(s) con cambios sin guardar de una sesión que se cerró de golpe.")
        self._timer.start()

    def _draw_one(self) -> None:
        """Una portada por vuelta: la ventana nunca se para dibujándolas todas. Solo con el inicio a la vista."""
        if not self.isVisible():
            self._timer.stop()                 # sigue al volver a verse (showEvent)
            return
        while self._todo or self._tpl_todo:
            it, what = (self._todo or self._tpl_todo).pop(0)
            try:
                if isinstance(what, str):
                    icon = self._tpl_icons.get(what)
                    if icon is None:
                        d = TP.create(what)
                        FM.normalize(d)
                        icon = self._tpl_icons[what] = QIcon(QPixmap.fromImage(
                            FR.thumbnail(d, sample_page(d), self.owner.cache, 180, sample=True)))
                else:
                    icon = QIcon(QPixmap.fromImage(FR.thumbnail(what, cover_page(what), self.owner.cache, 180)))
                it.setIcon(icon)
            except RuntimeError:          # la rejilla se rehízo mientras tanto
                continue
            except Exception:
                continue
            return
        self._timer.stop()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self._todo or self._tpl_todo:
            self._timer.start()

    def _show_more(self) -> None:
        self.recent.max_rows += 2
        self.recent._fit()
        if self.recent.visible_count() >= self.recent.count():
            self.more.hide()

    def _from_template(self, tid: str) -> None:
        o = self.owner
        d = TP.create(tid)
        FM.normalize(d)
        o.load_doc(d, FS.doc_path(o.cfg_dir, d["id"]))
        o.save_now()

    def _recent_menu(self, pos) -> None:
        it = self.recent.itemAt(pos)
        if not it:
            return
        o, path = self.owner, it.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction("Abrir", lambda: o.open_path(path))
        m.addAction("Duplicar", lambda: (FS.duplicate(o.cfg_dir, FS.read(path)), o.refresh_home()))
        m.addAction("Quitar (queda en el historial de versiones)", lambda: o._delete_doc(path))
        m.exec(self.recent.viewport().mapToGlobal(pos))
