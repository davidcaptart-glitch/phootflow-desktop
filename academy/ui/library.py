"""ACADEMY: ventana de la biblioteca (Qt). Entrega B2 de `docs/academy_arquitectura.md`.

Ventana aparte y no modal: el proyecto abierto sigue detrás, intacto. Tres secciones (Descubrir, Tutoriales y
Mi aprendizaje) a la izquierda, la lista en el centro y la ficha del tutorial a la derecha.

Los vídeos se abren en el navegador (no hay reproductor dentro, §7). De los textos que vienen de fuera, solo se
siguen enlaces http(s) y siempre con un clic de la persona.
"""
from __future__ import annotations

import html
import os

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea,
                               QSplitter, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

import actions as A
import actions.bind as AB
import icons as I
import theme as T
import ui as UI
from academy import model as M
from academy import sources as SRC
from academy import store as S
from academy.ui.bg import Background

PAGES = (("discover", "Descubrir", "star"), ("tutorials", "Tutoriales", "academy"),
         ("learning", "Mi aprendizaje", "check"))
LEVEL_NAMES = {"inicial": "Inicial", "intermedio": "Intermedio", "avanzado": "Avanzado"}
PLATFORM_NAMES = {"youtube": "YouTube", "instagram": "Instagram", "vimeo": "Vimeo", "tiktok": "TikTok",
                  "phootflow": "PhootFlow", "web": "Web"}


GUIDE_QSS = (f"QTextBrowser {{ background: {T.SURFACE}; color: {T.TEXT}; border: 1px solid {T.LINE}; "
             f"border-radius: 6px; padding: 8px; }}")


def env_name(env: str) -> str:
    if env.startswith("ws:"):
        import workspaces as W
        w = W.get(env)
        return w.name if w else env
    return AB.ENV_NAMES.get(env, env)


def workspace_names() -> dict[str, str]:
    import workspaces as W
    return {w.id: w.name for w in W.all_workspaces()}


def meta_line(t: dict, cats: dict | None = None) -> str:
    """«Intermedio · 15 min · Studio, Edits · Retrato»"""
    bits = [LEVEL_NAMES.get(t["level"], t["level"])]
    if t["minutes"]:
        bits.append(f"{t['minutes']} min")
    if t["envs"]:
        bits.append(", ".join(env_name(e) for e in t["envs"]))
    if cats and t["categories"]:
        bits.append(", ".join(cats[c]["name"] for c in t["categories"] if c in cats))
    if t["premium"]:
        bits.append("Premium")
    return " · ".join(bits)


def safe_url(url) -> bool:
    return isinstance(url, str) and M.valid_url(url)


def open_external(url: str) -> bool:
    """Abre un enlace en el navegador; solo http(s)."""
    if not safe_url(url):
        return False
    QDesktopServices.openUrl(QUrl(url))
    return True


class TutorialCard(QWidget):
    """Ficha de un tutorial: datos, fuente con su autor, herramientas, guía y relacionados."""
    changed = Signal()             # favoritos, para luego, editado, borrado…
    open_tutorial = Signal(str)    # un relacionado
    edit_requested = Signal(str)

    def __init__(self, store: S.Store, host=None):
        super().__init__()
        self.store, self.host, self.t = store, host, None
        self.bg = Background(self)
        self.bg.done.connect(self._bg_done)
        self._thumbs: dict[str, QLabel] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        outer.addWidget(sc)
        body = QWidget()
        sc.setWidget(body)
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(20, 16, 20, 16)
        self.v.setSpacing(10)
        self.empty = QLabel("Elige un tutorial para ver su ficha.")
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignCenter)
        self.v.addWidget(self.empty)
        self.content = QWidget()
        self.c = QVBoxLayout(self.content)
        self.c.setContentsMargins(0, 0, 0, 0)
        self.c.setSpacing(10)
        self.v.addWidget(self.content)
        self.v.addStretch(1)
        self.content.hide()

    # -------------------------------------------------------------- pintar
    def _clear(self):
        while self.c.count():
            it = self.c.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()          # deleteLater llega después: que no se vea debajo de la ficha nueva
                w.deleteLater()

    def _label(self, text: str, name: str = "", wrap: bool = True, rich: bool = False) -> QLabel:
        lab = QLabel(text)
        if name:
            lab.setObjectName(name)
        lab.setWordWrap(wrap)
        lab.setTextFormat(Qt.RichText if rich else Qt.PlainText)
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.c.addWidget(lab)
        return lab

    def show_tutorial(self, tid: str | None, data: dict | None = None):
        """`data`: la ficha ya en memoria (p. ej. una incluida con los datos de su fuente recién pedidos)."""
        self._clear()
        self._thumbs = {}
        self.t = data if data is not None else (self.store.get(tid) if tid else None)
        self.empty.setVisible(self.t is None)
        self.content.setVisible(self.t is not None)
        if self.t is None:
            return
        t = self.t
        self.store.mark_opened(t["id"])
        cats = self.store.categories()
        self._label(t["title"], "h1")
        self._label(meta_line(t, cats), "meta")
        if t["summary"]:
            self._label(t["summary"])
        if t["result"]:
            self._label("Resultado: " + t["result"], "muted")
        self._actions_row()
        for src in t["sources"]:
            self._source(src)
        tools = [A.get(a) for a in t["actions"]]
        missing = [a for a, x in zip(t["actions"], tools) if x is None]
        tools = [x for x in tools if x is not None]
        if tools:
            self._section("HERRAMIENTAS DE PHOOTFLOW")
            row = []
            for a in tools:
                keys = AB.display_keys(a.keys[:1]) if a.keys else ""
                b = UI.chip(f"{env_name(a.env)} › {a.name}" + (f"   {keys}" if keys else ""), checkable=False)
                b.setToolTip("Abre el entorno y la usa" if AB.handler(a.id) else "Aún no se puede lanzar desde aquí")
                b.setEnabled(AB.handler(a.id) is not None)
                b.clicked.connect(lambda _=False, a=a: self.run_action(a.id))
                row.append(b)
            self.c.addWidget(UI.flow(row))
        if missing:
            self._label("Esta versión de PhootFlow aún no tiene: " + ", ".join(missing), "faint")
        if t["programs"]:
            self._label("Programas de referencia: " + ", ".join(t["programs"]), "muted")
        if t["techniques"]:
            self._label("Técnicas: " + ", ".join(t["techniques"]), "muted")
        if t["body_md"]:
            self._section("GUÍA")
            tb = QTextBrowser()
            tb.setOpenLinks(False)
            tb.setOpenExternalLinks(False)
            tb.anchorClicked.connect(lambda u: open_external(u.toString()))
            tb.setStyleSheet(GUIDE_QSS)
            tb.setMarkdown(t["body_md"])
            tb.document().setDocumentMargin(4)
            # la guía es lo principal: entera, y la ficha se desplaza (sin una barra dentro de otra)
            tb.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            tb.document().documentLayout().documentSizeChanged.connect(
                lambda s, tb=tb: tb.setFixedHeight(max(120, int(s.height()) + 2 * tb.frameWidth() + 4)))
            self.c.addWidget(tb)
        rel = M.related(t, self.store.tutorials(), 5)
        if rel:
            self._section("RELACIONADOS")
            lst = QListWidget()
            lst.setObjectName("list")
            for r in rel:
                it = QListWidgetItem(r["title"])
                it.setData(Qt.UserRole, r["id"])
                it.setToolTip(meta_line(r))
                lst.addItem(it)
            lst.setMaximumHeight(28 * len(rel) + 8)
            lst.itemActivated.connect(lambda it: self.open_tutorial.emit(it.data(Qt.UserRole)))
            lst.itemClicked.connect(lambda it: self.open_tutorial.emit(it.data(Qt.UserRole)))
            self.c.addWidget(lst)
        origin = {"incluida": "Incluido con PhootFlow", "propia": "Creado por ti", "importada": "Importado",
                  "comunidad": "De la comunidad"}.get(t["origin"], "")
        self._label(f"{origin} · versión {t['version']}" + (f" · {t['author']}" if t["author"] else ""), "faint")

    def _section(self, title: str):
        self._label(title, "cardTitle", wrap=False)

    def _actions_row(self):
        t, b = self.t, self.store.learning().get(self.t["id"], {})
        fav = UI.chip("Favorito", "star", "Guardar en favoritos")
        fav.setChecked(bool(b.get("favorite")))
        fav.toggled.connect(lambda on: (self.store.set_favorite(t["id"], on), self.changed.emit()))
        later = UI.chip("Para luego", "down", "Guardar para verlo más tarde")
        later.setChecked(bool(b.get("later")))
        later.toggled.connect(lambda on: (self.store.set_later(t["id"], on), self.changed.emit()))
        done = UI.chip("Hecho", "check", "Marcar como aprendido")
        done.setChecked(bool(b.get("seen")))
        done.setEnabled(not b.get("seen"))
        done.toggled.connect(lambda on: on and (self.store.mark_opened(t["id"], 1.0), done.setEnabled(False),
                                               self.changed.emit()))
        row = [fav, later, done]
        for env in t["envs"]:
            if self.host is not None and hasattr(self.host, "switch"):
                go = UI.chip(f"Ir a {env_name(env)}", env if not env.startswith("ws:") else "star", checkable=False)
                go.clicked.connect(lambda _=False, e=env: self.host.switch(e))
                row.append(go)
        ed = UI.chip("Editar…", "pen", "Editar la ficha (las incluidas se guardan como copia tuya)",
                     checkable=False)
        ed.clicked.connect(lambda: self.edit_requested.emit(t["id"]))
        dup = UI.chip("Duplicar", "swap", checkable=False)
        dup.clicked.connect(self.duplicate)
        ex = UI.chip("Exportar…", "export", checkable=False)
        ex.clicked.connect(self.export)
        row += [ed, dup, ex]
        if self.store.is_user(t["id"]):
            rm = UI.chip("Restaurar la incluida" if self.store.is_builtin(t["id"]) else "Borrar", "trash", checkable=False)
            rm.clicked.connect(self.delete)
            row.append(rm)
        self.c.addWidget(UI.flow(row))

    def _source(self, src: dict):
        f = QFrame()
        f.setObjectName("card")
        h = QHBoxLayout(f)
        h.setContentsMargins(0, 4, 0, 8)
        if SRC.thumb_ok(src.get("thumbnail")):
            th = QLabel()
            th.setFixedSize(128, 72)
            th.setScaledContents(False)
            th.hide()                                  # aparece cuando llega (no se guarda en disco)
            h.addWidget(th, 0, Qt.AlignTop)
            self._thumbs[src["thumbnail"]] = th
            self.bg.run(("thumb", self.t["id"], src["thumbnail"]), lambda u=src["thumbnail"]: SRC.fetch_thumbnail(u))
        who = src["creator"] or "autor sin indicar"
        title = src["title"] or src["url"]
        plat = PLATFORM_NAMES.get(src["platform"], src["platform"])
        lab = QLabel(f"<b>{html.escape(title)}</b><br><span>{html.escape(who)} · {html.escape(plat)}"
                     + (f" · {int(src['duration'] // 60)} min" if src.get("duration") else "")
                     + (f"<br>{html.escape(src['license_note'])}" if src["license_note"] else "")
                     + ("<br>No disponible: borrado o privado." if src["availability"] == "missing" else "")
                     + "</span>")
        lab.setTextFormat(Qt.RichText)
        lab.setWordWrap(True)
        h.addWidget(lab, 1)
        b = QPushButton("  Abrir el original")
        b.setObjectName("ghost")
        b.setIcon(I.icon("open", 16))
        b.setToolTip(src["url"] + "\nSe abre en el navegador: el contenido es de su autor.")
        b.setEnabled(safe_url(src["url"]))
        b.clicked.connect(lambda: open_external(src["url"]))
        col = QVBoxLayout()
        col.addWidget(b)
        if src["platform"] in SRC.OEMBED:
            up = QPushButton("  Actualizar datos")
            up.setObjectName("ghost")
            up.setIcon(I.icon("refresh", 16))
            up.setToolTip("Pide a la plataforma título, autor y si sigue disponible (solo se envía el enlace)")
            up.clicked.connect(lambda: self.refresh_sources(up))
            col.addWidget(up)
        col.addStretch(1)
        h.addLayout(col)
        self.c.addWidget(f)

    def refresh_sources(self, button=None):
        if self.t is None:
            return
        if button is not None:
            button.setEnabled(False)
            button.setText("  Pidiendo…")
        tid = self.t["id"]
        self.bg.run(("refresh", tid), lambda: SRC.refresh_tutorial(self.store, tid))

    def _bg_done(self, tag, res):
        if self.t is None or tag[1] != self.t["id"]:
            return                                   # la ficha ya es otra
        if tag[0] == "thumb":
            lab = self._thumbs.get(tag[2])
            pm = QPixmap()
            if lab is not None and isinstance(res, bytes) and pm.loadFromData(res):
                lab.setPixmap(pm.scaled(lab.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
                lab.show()
        elif tag[0] == "refresh":
            if isinstance(res, Exception):
                QMessageBox.warning(self, "Academy", f"No se pudieron actualizar los datos: {res}")
                return
            t, states = res
            self.show_tutorial(tag[1], t)
            self.changed.emit()
            bad = [SRC.STATUS_TEXT[st] for st in states if st != SRC.OK]
            if bad:
                QMessageBox.information(self, "Academy", "\n".join(dict.fromkeys(bad)))

    # -------------------------------------------------------------- acciones
    def run_action(self, aid: str):
        a = A.get(aid)
        if a is None:
            return
        if self.host is not None and hasattr(self.host, "switch") and a.env != A.SHELL:
            self.host.switch(a.env)
        AB.run(aid)

    def duplicate(self):
        d = self.store.duplicate(self.t["id"])
        self.changed.emit()
        self.open_tutorial.emit(d["id"])

    def export(self):
        name = M.slug(self.t["title"]) + S.FILE_EXT
        path, _ = QFileDialog.getSaveFileName(self, "Exportar el tutorial", name, f"Tutorial (*{S.FILE_EXT})")
        if path:
            self.store.export(self.t["id"], path)

    def delete(self):
        builtin = self.store.is_builtin(self.t["id"])
        q = ("¿Quitar tus cambios y volver a la versión incluida?" if builtin
             else f"¿Borrar «{self.t['title']}»? No se puede deshacer.")
        if QMessageBox.question(self, "Academy", q) != QMessageBox.Yes:
            return
        tid = self.t["id"]
        self.store.delete(tid)
        self.changed.emit()
        self.show_tutorial(tid if builtin else None)


class AcademyWindow(QDialog):
    """La biblioteca. `host`: el Shell (para «Ir a…» y lanzar acciones); sin él, solo se consulta."""

    def __init__(self, cfg_dir: str, host=None, store: S.Store | None = None, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("Academy · PhootFlow")
        self.setModal(False)
        self.resize(1180, 760)
        self.store = store or S.Store(cfg_dir)
        self.host = host
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_nav())
        split = QSplitter(Qt.Horizontal)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_discover())
        self.pages.addWidget(self._build_tutorials())
        self.pages.addWidget(self._build_learning())
        split.addWidget(self.pages)
        self.card = TutorialCard(self.store, host)
        self.card.changed.connect(self.refresh)
        self.card.open_tutorial.connect(self.open_tutorial)
        self.card.edit_requested.connect(self.edit_tutorial)
        split.addWidget(self.card)
        split.setSizes([560, 620])
        root.addWidget(split, 1)
        self.go("discover")

    # -------------------------------------------------------------- navegación
    def _build_nav(self) -> QWidget:
        nav = QFrame()
        nav.setObjectName("sidebar")
        nav.setFixedWidth(200)
        v = QVBoxLayout(nav)
        v.setContentsMargins(12, 16, 12, 12)
        v.setSpacing(4)
        t = QLabel("Academy")
        t.setObjectName("h1")
        v.addWidget(t)
        sub = QLabel("Aprende una técnica y hazla en PhootFlow.")
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        v.addSpacing(10)
        self.nav_btn: dict[str, QPushButton] = {}
        grp = QButtonGroup(self)
        for key, name, ic in PAGES:
            b = UI.chip("  " + name, ic)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            grp.addButton(b)
            v.addWidget(b)
            self.nav_btn[key] = b
        v.addStretch(1)
        new = QPushButton("  Nuevo tutorial")
        new.setObjectName("primary")
        new.clicked.connect(lambda: self.edit_tutorial(None))
        v.addWidget(new)
        imp = QPushButton("  Importar…")
        imp.setObjectName("ghost")
        imp.clicked.connect(self.import_tutorial)
        v.addWidget(imp)
        return nav

    def go(self, page: str):
        keys = [k for k, _, _ in PAGES]
        self.pages.setCurrentIndex(keys.index(page))
        self.nav_btn[page].setChecked(True)
        self.refresh()

    def refresh(self):
        self._fill_discover()
        self._fill_tutorials()
        self._fill_learning()

    # -------------------------------------------------------------- listas
    @staticmethod
    def _list() -> QListWidget:
        lst = QListWidget()
        lst.setObjectName("list")
        lst.setIconSize(QSize(16, 16))
        lst.setWordWrap(True)
        return lst

    def _fill(self, lst: QListWidget, tutorials, empty: str):
        cats = self.store.categories()
        learning = self.store.learning()
        lst.clear()
        for t in tutorials:
            b = learning.get(t["id"], {})
            mark = "★ " if b.get("favorite") else ("✓ " if b.get("seen") else "")
            it = QListWidgetItem(f"{mark}{t['title']}\n{meta_line(t, cats)}")
            it.setData(Qt.UserRole, t["id"])
            it.setToolTip(t["summary"])
            lst.addItem(it)
        if not tutorials:
            it = QListWidgetItem(empty)
            it.setFlags(Qt.NoItemFlags)
            lst.addItem(it)

    def _connect(self, lst: QListWidget):
        lst.currentItemChanged.connect(lambda it, _: it is not None and it.data(Qt.UserRole) and
                                       self.card.show_tutorial(it.data(Qt.UserRole)))

    # -------------------------------------------------------------- Descubrir
    def _build_discover(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(10)
        h = QLabel("Descubrir")
        h.setObjectName("h1")
        v.addWidget(h)
        t = QLabel("DISCIPLINAS")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.disc_box = QWidget()
        self.disc_lay = UI.FlowLayout(self.disc_box, 6)
        v.addWidget(self.disc_box)
        t = QLabel("SIGUE DONDE LO DEJASTE")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.disc_continue = self._list()
        self.disc_continue.setMaximumHeight(170)
        self._connect(self.disc_continue)
        v.addWidget(self.disc_continue)
        t = QLabel("NOVEDADES")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.disc_new = self._list()
        self._connect(self.disc_new)
        v.addWidget(self.disc_new, 1)
        return w

    def _fill_discover(self):
        while self.disc_lay.count():
            it = self.disc_lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        cats = self.store.categories()
        tuts = self.store.tutorials()
        for c in M.roots(cats):
            n = len(M.search(tuts, category=c["id"], categories=cats))
            b = UI.chip(f"{c['name']}  {n}", c["icon"] or None, checkable=False)
            b.clicked.connect(lambda _=False, cid=c["id"]: self.show_category(cid))
            self.disc_lay.addWidget(b)
        self._fill(self.disc_continue, self.store.history(5), "Aún no has abierto ningún tutorial.")
        newest = sorted(tuts, key=lambda t: t["modified"], reverse=True)[:12]
        self._fill(self.disc_new, newest, "Todavía no hay tutoriales. Crea el primero con «Nuevo tutorial».")

    def show_category(self, cid: str):
        self.go("tutorials")
        i = self.f_cat.findData(cid)
        self.f_cat.setCurrentIndex(max(0, i))

    # -------------------------------------------------------------- Tutoriales
    def _combo(self, items) -> QComboBox:
        cb = QComboBox()
        for text, data in items:
            cb.addItem(text, data)
        cb.currentIndexChanged.connect(self._fill_tutorials)
        return cb

    def _build_tutorials(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(8)
        h = QLabel("Tutoriales")
        h.setObjectName("h1")
        v.addWidget(h)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Buscar: máscara, retrato, logo, Lightroom…")
        self.q.setClearButtonEnabled(True)
        self.q.textChanged.connect(self._fill_tutorials)
        v.addWidget(self.q)
        envs = [("Todos los entornos", None)] + [(AB.ENV_NAMES[e], e) for e in
                                                  ("events", "studio", "edits", "graphics", "vector", "flow",
                                                   "fashion")]
        self.f_env = self._combo(envs)
        self.f_ws = self._combo([("Todos los espacios", None)] + [(n, i) for i, n in workspace_names().items()])
        self.f_cat = self._combo([("Todas las disciplinas", None)])
        self.f_level = self._combo([("Cualquier nivel", None)] + [(n, k) for k, n in LEVEL_NAMES.items()])
        self.f_free = UI.chip("Solo gratuitos")
        self.f_free.toggled.connect(self._fill_tutorials)
        v.addWidget(UI.flow([self.f_env, self.f_ws, self.f_cat, self.f_level, self.f_free]))
        self.count = QLabel("")
        self.count.setObjectName("meta")
        v.addWidget(self.count)
        self.lst = self._list()
        self._connect(self.lst)
        v.addWidget(self.lst, 1)
        return w

    def _sync_categories(self):
        cats = self.store.categories()
        cur = self.f_cat.currentData()
        self.f_cat.blockSignals(True)
        self.f_cat.clear()
        self.f_cat.addItem("Todas las disciplinas", None)

        def add(c, depth):
            self.f_cat.addItem("    " * depth + c["name"], c["id"])
            for ch in M.children(cats, c["id"]):
                add(ch, depth + 1)
        for r in M.roots(cats):
            add(r, 0)
        self.f_cat.setCurrentIndex(max(0, self.f_cat.findData(cur)))
        self.f_cat.blockSignals(False)

    def filters(self) -> dict:
        return {"text": self.q.text(), "env": self.f_env.currentData(), "workspace": self.f_ws.currentData(),
                "category": self.f_cat.currentData(), "level": self.f_level.currentData(),
                "free_only": self.f_free.isChecked(), "categories": self.store.categories()}

    def _fill_tutorials(self, *_):
        if not hasattr(self, "lst"):
            return
        self._sync_categories()
        found = M.search(self.store.tutorials(), **self.filters())
        self.count.setText(f"{len(found)} tutorial{'es' if len(found) != 1 else ''}")
        self._fill(self.lst, found, "Nada con estos filtros.")

    # -------------------------------------------------------------- Mi aprendizaje
    def _build_learning(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(8)
        h = QLabel("Mi aprendizaje")
        h.setObjectName("h1")
        v.addWidget(h)
        self.ml_lists = {}
        for key, title in (("favorites", "FAVORITOS"), ("later", "PARA LUEGO"), ("history", "HISTORIAL")):
            t = QLabel(title)
            t.setObjectName("cardTitle")
            v.addWidget(t)
            lst = self._list()
            self._connect(lst)
            v.addWidget(lst, 1)
            self.ml_lists[key] = lst
        return w

    def _fill_learning(self):
        self._fill(self.ml_lists["favorites"], self.store.favorites(), "Marca un tutorial con «Favorito».")
        self._fill(self.ml_lists["later"], self.store.later(), "Nada guardado para luego.")
        self._fill(self.ml_lists["history"], self.store.history(), "Aún no has abierto ningún tutorial.")

    # -------------------------------------------------------------- fichas
    def open_tutorial(self, tid: str):
        self.card.show_tutorial(tid)
        self.refresh()

    def edit_tutorial(self, tid: str | None):
        from academy.ui.editor import TutorialEditor
        t = self.store.get(tid) if tid else None
        dlg = TutorialEditor(self.store, t, self)
        if dlg.exec() == QDialog.Accepted and dlg.saved is not None:
            self.refresh()
            self.card.show_tutorial(dlg.saved["id"])

    def import_tutorial(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar un tutorial", os.path.expanduser("~"),
                                              f"Tutorial (*{S.FILE_EXT} *.json)")
        if not path:
            return
        try:
            t = self.store.import_file(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Academy", f"No se pudo importar: {e}")
            return
        warn = self.store.problems(t)
        self.refresh()
        self.card.show_tutorial(t["id"])
        if warn:
            QMessageBox.information(self, "Academy", "Importado, con avisos:\n• " + "\n• ".join(warn))
