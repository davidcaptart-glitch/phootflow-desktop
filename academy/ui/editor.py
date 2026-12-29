"""ACADEMY: editor de una ficha de tutorial (Qt).

Lo que impide guardar: sin título, una URL que no es http(s) o una fuente externa sin autor ni título (la
atribución es obligatoria). Lo demás (categoría, acción o workspace desconocidos) se avisa y se puede guardar.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
                               QScrollArea, QTabWidget,
                               QTextBrowser, QVBoxLayout, QWidget)

import actions as A
import actions.bind as AB
import icons as I
import ui as UI
from academy import model as M
from academy import sources as SRC
from academy import store as S
import video_shell as VS
from academy.ui.bg import Background
from academy.ui.library import GUIDE_QSS, LEVEL_NAMES, env_name, workspace_names

ENVS = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "render", "forms", "sculpt", *(r[0] for r in VS.rail()))
BLOCKING = ("sin título", "URL no válida", "fuente sin autor")


def _csv(text: str) -> list[str]:
    return [x.strip() for x in text.split(",") if x.strip()]


class TutorialEditor(QDialog):
    def __init__(self, store: S.Store, tutorial: dict | None = None, parent=None):
        super().__init__(parent)
        self.store, self.saved = store, None
        self._fetched = None            # lo que trajo «Rellenar desde el enlace» (miniatura, duración…)
        self.bg = Background(self)
        self.bg.done.connect(self._fetch_done)
        self.t = dict(tutorial) if tutorial else M.new_tutorial("")
        builtin = tutorial is not None and store.is_builtin(self.t["id"]) and not store.is_user(self.t["id"])
        self.setWindowTitle("Editar el tutorial" if tutorial else "Nuevo tutorial")
        self.resize(820, 720)
        v = QVBoxLayout(self)
        if builtin:
            note = QLabel("Es un tutorial incluido: se guardará una copia tuya que lo sustituye "
                          "(desde la ficha se puede volver a la incluida).")
            note.setObjectName("muted")
            note.setWordWrap(True)
            v.addWidget(note)
        tabs = QTabWidget()
        v.addWidget(tabs, 1)
        page = QScrollArea()                       # si no cabe (portátil, letra mayor), se desplaza en vez de pisarse
        page.setWidgetResizable(True)
        page.setFrameShape(QScrollArea.NoFrame)
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        page.setWidget(self._build_main())
        tabs.addTab(page, "Ficha")
        tabs.addTab(self._build_source(), "Fuente")
        tabs.addTab(self._build_tools(), "Herramientas")
        tabs.addTab(self._build_guide(), "Guía")
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    # -------------------------------------------------------------- pestañas
    def _build_main(self) -> QWidget:
        w = QWidget()
        f = QFormLayout(w)
        t = self.t
        self.e_title = QLineEdit(t["title"])
        self.e_summary = QPlainTextEdit(t["summary"])
        self.e_summary.setFixedHeight(70)
        self.e_level = QComboBox()
        for k, n in LEVEL_NAMES.items():
            self.e_level.addItem(n, k)
        self.e_level.setCurrentIndex(max(0, self.e_level.findData(t["level"])))
        self.e_min = QSpinBox()
        self.e_min.setRange(0, 600)
        self.e_min.setSuffix(" min")
        self.e_min.setSpecialValueText("sin indicar")
        self.e_min.setValue(t["minutes"] or 0)
        self.e_result = QLineEdit(t["result"])
        self.e_result.setPlaceholderText("Qué tendrás al terminar")
        self.env_chips = {}
        for e in ENVS:
            c = UI.chip(AB.ENV_NAMES[e], e)
            c.setChecked(e in t["envs"])
            self.env_chips[e] = c
        self.ws_chips = {}
        for wid, name in workspace_names().items():
            c = UI.chip(name, "star")
            c.setChecked(wid in t["workspaces"])
            self.ws_chips[wid] = c
        self.e_cats = QListWidget()
        self.e_cats.setFixedHeight(150)
        cats = self.store.categories()

        def add(c, depth):
            it = QListWidgetItem("    " * depth + c["name"])
            it.setData(Qt.UserRole, c["id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if c["id"] in t["categories"] else Qt.Unchecked)
            self.e_cats.addItem(it)
            for ch in M.children(cats, c["id"]):
                add(ch, depth + 1)
        for r in M.roots(cats):
            add(r, 0)
        self.e_tech = QLineEdit(", ".join(t["techniques"]))
        self.e_tech.setPlaceholderText("gradación de color, máscara, separación de frecuencias…")
        self.e_prog = QLineEdit(", ".join(t["programs"]))
        self.e_prog.setPlaceholderText("Programas de referencia: Lightroom, Photoshop…")
        self.e_tags = QLineEdit(", ".join(t["tags"]))
        self.e_author = QLineEdit(t["author"])
        self.e_premium = UI.chip("Premium")
        self.e_premium.setChecked(t["premium"])
        f.addRow("Título", self.e_title)
        f.addRow("Resumen", self.e_summary)
        f.addRow("Nivel", self.e_level)
        f.addRow("Tiempo", self.e_min)
        f.addRow("Resultado", self.e_result)
        f.addRow("Entornos", UI.flow(list(self.env_chips.values())))
        if self.ws_chips:
            f.addRow("Espacios", UI.flow(list(self.ws_chips.values())))
        f.addRow("Disciplinas", self.e_cats)
        f.addRow("Técnicas", self.e_tech)
        f.addRow("Programas", self.e_prog)
        f.addRow("Etiquetas", self.e_tags)
        f.addRow("Autor de la ficha", self.e_author)
        f.addRow("", self.e_premium)
        return w

    def _build_source(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        note = QLabel("El vídeo o la página original: se guarda el enlace y quién lo hizo, nunca una copia. "
                      "Se abre en el navegador.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        v.addWidget(note)
        f = QFormLayout()
        src = (self.t["sources"] or [{}])[0]
        self.s_url = QLineEdit(src.get("url", ""))
        self.s_url.setPlaceholderText("https://www.youtube.com/watch?v=…  ·  https://www.instagram.com/reel/…")
        self.s_plat = QLabel("")
        self.s_plat.setObjectName("meta")
        self.s_url.textChanged.connect(self._platform_hint)
        self.s_creator = QLineEdit(src.get("creator", ""))
        self.s_creator.setPlaceholderText("Autor o canal (obligatorio con una fuente externa)")
        self.s_title = QLineEdit(src.get("title", ""))
        self.s_license = QLineEdit(src.get("license_note", ""))
        self.s_license.setPlaceholderText("Condiciones, si las conoces")
        f.addRow("Enlace", self.s_url)
        self.b_fetch = QPushButton("  Rellenar desde el enlace")
        self.b_fetch.setObjectName("ghost")
        self.b_fetch.setIcon(I.icon("refresh", 16))
        self.b_fetch.setToolTip("Pide a la plataforma el título y el autor (solo se envía el enlace)")
        self.b_fetch.clicked.connect(self.fetch)
        f.addRow("", self.s_plat)
        f.addRow("", self.b_fetch)
        f.addRow("Autor", self.s_creator)
        f.addRow("Título", self.s_title)
        f.addRow("Licencia", self.s_license)
        v.addLayout(f)
        if len(self.t["sources"]) > 1:
            more = QLabel(f"Tiene {len(self.t['sources']) - 1} fuente(s) más, que se conservan.")
            more.setObjectName("faint")
            v.addWidget(more)
        v.addStretch(1)
        self._platform_hint(self.s_url.text())
        return w

    def _platform_hint(self, url: str):
        if not url.strip():
            self.s_plat.setText("Sin fuente externa (tutorial propio).")
            return
        if not M.valid_url(url.strip()):
            self.s_plat.setText("Tiene que empezar por https://")
            return
        s = M.new_source(url.strip())
        can = s["platform"] in SRC.OEMBED
        how = "se abre en el navegador" + (" · sus datos se pueden traer del enlace" if can else
                                           " · la plataforma no da sus datos: escríbelos a mano")
        self.s_plat.setText(f"{s['platform'].capitalize()} · {how}")
        if hasattr(self, "b_fetch"):
            self.b_fetch.setEnabled(can)

    def fetch(self):
        """Título, autor, duración y miniatura desde el oEmbed público, en segundo plano. Rellena lo vacío."""
        url = SRC.canonical(self.s_url.text().strip())
        if not M.valid_url(url):
            return
        src = M.new_source(url, creator=self.s_creator.text().strip(), title=self.s_title.text().strip())
        self.b_fetch.setEnabled(False)
        self.s_plat.setText("Pidiendo los datos…")
        self.bg.run(("fetch", url), lambda: SRC.fetch_metadata(src))

    def _fetch_done(self, tag, res):
        if tag[0] != "fetch":
            return
        self.b_fetch.setEnabled(True)
        if isinstance(res, Exception):
            self.s_plat.setText(SRC.STATUS_TEXT[SRC.ERROR])
            return
        new, status = res
        self.s_plat.setText(SRC.STATUS_TEXT[status])
        if SRC.canonical(self.s_url.text().strip()) != tag[1]:
            return                      # se cambió el enlace mientras tanto
        if status in (SRC.OK, SRC.MISSING):
            self._fetched = new
            if not self.s_creator.text().strip():
                self.s_creator.setText(new["creator"])
            if not self.s_title.text().strip():
                self.s_title.setText(new["title"])

    def _build_tools(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        note = QLabel("Las herramientas reales de PhootFlow que usa la técnica (las del registro de acciones).")
        note.setObjectName("muted")
        note.setWordWrap(True)
        v.addWidget(note)
        self.a_find = QLineEdit()
        self.a_find.setPlaceholderText("Buscar: pluma, agrupar, exportar…")
        self.a_find.setClearButtonEnabled(True)
        v.addWidget(self.a_find)
        self.e_actions = QListWidget()
        chosen = set(self.t["actions"])
        for a in A.actions():
            if a.kind == "gesture":
                continue
            it = QListWidgetItem(f"{env_name(a.env)} › {a.name}")
            it.setData(Qt.UserRole, a.id)
            it.setToolTip(a.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if a.id in chosen else Qt.Unchecked)
            self.e_actions.addItem(it)
        self.unknown_actions = [a for a in self.t["actions"] if A.get(a) is None]
        v.addWidget(self.e_actions, 1)
        if self.unknown_actions:
            lab = QLabel("Se conservan, aunque esta versión no las tiene: " + ", ".join(self.unknown_actions))
            lab.setObjectName("faint")
            lab.setWordWrap(True)
            v.addWidget(lab)
        self.a_find.textChanged.connect(self._filter_actions)
        return w

    def _filter_actions(self, text: str):
        words = M.fold(text).split()
        for i in range(self.e_actions.count()):
            it = self.e_actions.item(i)
            a = A.get(it.data(Qt.UserRole))
            hay = M.fold(f"{it.text()} {a.keywords} {a.id}")
            it.setHidden(bool(words) and not all(x in hay for x in words))

    def _build_guide(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        self.e_body = QPlainTextEdit(self.t["body_md"])
        self.e_body.setPlaceholderText("## Pasos\n\n1. Abre la foto en Studio…\n2. …\n\nMarkdown: **negrita**, "
                                       "listas, [enlaces](https://…)")
        prev = QTextBrowser()
        prev.setOpenLinks(False)
        prev.setStyleSheet(GUIDE_QSS)
        self.e_body.textChanged.connect(lambda: prev.setMarkdown(self.e_body.toPlainText()))
        prev.setMarkdown(self.t["body_md"])
        h.addWidget(self.e_body, 1)
        h.addWidget(prev, 1)
        return w

    # -------------------------------------------------------------- guardar
    def collect(self) -> dict:
        """La ficha con lo que hay en el formulario."""
        t = dict(self.t)
        t.update(title=self.e_title.text(), summary=self.e_summary.toPlainText(), level=self.e_level.currentData(),
                 minutes=self.e_min.value() or None, result=self.e_result.text(), author=self.e_author.text(),
                 premium=self.e_premium.isChecked(), techniques=_csv(self.e_tech.text()),
                 programs=_csv(self.e_prog.text()), tags=_csv(self.e_tags.text()),
                 body_md=self.e_body.toPlainText())
        t["envs"] = [e for e, c in self.env_chips.items() if c.isChecked()]
        known_ws = set(self.ws_chips)
        t["workspaces"] = [w for w, c in self.ws_chips.items() if c.isChecked()] + \
            [w for w in self.t["workspaces"] if w not in known_ws]
        listed = {self.e_cats.item(i).data(Qt.UserRole) for i in range(self.e_cats.count())}
        t["categories"] = [self.e_cats.item(i).data(Qt.UserRole) for i in range(self.e_cats.count())
                           if self.e_cats.item(i).checkState() == Qt.Checked] + \
            [c for c in self.t["categories"] if c not in listed]
        t["actions"] = [self.e_actions.item(i).data(Qt.UserRole) for i in range(self.e_actions.count())
                        if self.e_actions.item(i).checkState() == Qt.Checked] + self.unknown_actions
        url = SRC.canonical(self.s_url.text().strip())
        rest = self.t["sources"][1:]
        if url:
            first = M.new_source(url, creator=self.s_creator.text().strip(), title=self.s_title.text().strip(),
                                 license_note=self.s_license.text().strip())
            old = (self.t["sources"] or [{}])[0]
            for prev in (old, self._fetched or {}):   # conserva lo que no se edita aquí (duración, miniatura…)
                if prev.get("url") and SRC.canonical(prev["url"]) == url:
                    first = {**first, **{k: prev[k] for k in ("thumbnail", "duration", "availability", "fetched")
                                         if prev.get(k) not in (None, "", "unknown")}}
            t["sources"] = [first] + rest
        else:
            t["sources"] = rest
        return M.clean_tutorial(t)

    def problems(self) -> tuple[list[str], list[str]]:
        """(lo que impide guardar, avisos)."""
        p = self.store.problems(self.collect())
        block = [x for x in p if x.startswith(BLOCKING)]
        return block, [x for x in p if x not in block]

    def save(self, confirm: bool = True) -> bool:
        block, warn = self.problems()
        if block:
            if confirm:
                QMessageBox.warning(self, "Academy", "No se puede guardar todavía:\n• " + "\n• ".join(block))
            return False
        if warn and confirm and QMessageBox.question(
                self, "Academy", "Hay avisos:\n• " + "\n• ".join(warn) + "\n\n¿Guardar igualmente?") != \
                QMessageBox.Yes:
            return False
        self.saved = self.store.save(self.collect())
        self.accept()
        return True
