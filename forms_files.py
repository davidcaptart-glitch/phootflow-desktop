"""Los archivos de FORMS en la ventana (D-287, D-288): guardar en una carpeta el archivo de PhootFlow y sacar la pieza a otros programas.

`Files` es de la ventana de la pieza y de la del ensamblaje: dicen cuál es su documento (`file_doc`) y su almacén (`STORE`). El trabajo pesado
(`forms.out`) va en el hilo de siempre. Los diálogos, por `_save_path`, `_info`, `_warn` y `_format` (las pruebas los sustituyen).
"""
from __future__ import annotations

import os

from PySide6.QtCore import QBuffer, QSize, QStandardPaths, Qt, QTimer
from PySide6.QtWidgets import QButtonGroup, QDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

import qt_gc
import render_icons as RI
import shell_inside_old as OLD
import theme as T
from forms import kinds as K
from forms import out as O
from forms_canvas import ACCENT
from settings_link import tr
from textos import claro

PNG_SIDE = 512
BAD = '<>:"/\\|?*'


def file_name(name: str) -> str:
    """El nombre del documento, si Windows lo admite."""
    return "".join("-" if c in BAD or ord(c) < 32 else c for c in name).strip(" .")[:120] or "Pieza"


class _Row(QPushButton):
    """Un formato: mide lo que midan sus textos."""

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return self.layout().sizeHint() if self.layout() is not None else super().sizeHint()

    minimumSizeHint = sizeHint


class FormatDialog(QDialog):
    """A qué formato, para qué sirve cada uno y qué se pierde."""

    def __init__(self, parent, name: str, sheet: bool = False):
        super().__init__(parent)
        from forms_panels import label
        self.setWindowTitle(tr("Guardar para otros programas"))
        self.setStyleSheet(f"""QDialog {{ background: {T.SURFACE}; }}
QPushButton#ffRow {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 10px; }}
QPushButton#ffRow:hover, QPushButton#ffRow:focus {{ border-color: {T.MUTED}; }}
QPushButton#ffRow:checked {{ border: 2px solid {ACCENT}; }}
QLabel#ffName {{ color: {RI.STRONG}; font-weight: 700; font-size: 14px; }}
QLabel#ffLost {{ color: {T.MUTED}; }}""")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)
        lay.addWidget(label(tr("«{}» para otros programas").format(name), "fmTitle", False))
        lay.addWidget(label("Para volver a cambiarla en PhootFlow no hace falta nada de esto: usa «Guardar en una carpeta…»."))
        self.rows, g = {}, QButtonGroup(self)
        rows = list(O.ABOUT)
        if sheet:
            rows.append(("DXF", ".dxf", "El desplegado de la chapa, para cortarla: el corte y los pliegues en capas y en milímetros.", "No lleva la pieza doblada: para eso, STEP."))
        for kind, ext, good, lost in rows:
            b = _Row()
            b.setObjectName("ffRow")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setAutoDefault(False)
            b.setAccessibleName(kind)
            b.setAccessibleDescription(tr(good) + " " + tr(lost))
            h = QHBoxLayout(b)
            h.setContentsMargins(12, 8, 12, 8)
            n = label(f"<b>{kind}</b>", "ffName", False)
            n.setFixedWidth(52)
            h.addWidget(n)
            v = QVBoxLayout()
            v.setSpacing(1)
            v.addWidget(label(good))
            v.addWidget(label(lost, "ffLost"))
            h.addLayout(v, 1)
            for w in (*qt_gc.widgets(h), *qt_gc.widgets(v)):
                if w:
                    w.setAttribute(Qt.WA_TransparentForMouseEvents)
            g.addButton(b)
            lay.addWidget(b)
            self.rows[ext] = b
        self.rows[".step"].setChecked(True)
        foot = QHBoxLayout()
        foot.addStretch(1)
        no, self.ok = QPushButton(tr("Cancelar")), QPushButton(tr("Elegir dónde…"))
        self.ok.setObjectName("primary")
        no.setAutoDefault(False)
        no.clicked.connect(self.reject)
        self.ok.clicked.connect(self.accept)
        self.ok.setDefault(True)
        foot.addWidget(no)
        foot.addWidget(self.ok)
        lay.addSpacing(4)
        lay.addLayout(foot)
        self._heights()
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS

    def _heights(self) -> None:
        """Cada texto, con su alto real: ni huecos ni líneas cortadas."""
        wide = OLD.wide(self, 680, 760)
        self.setFixedWidth(wide)
        self.ensurePolished()
        for x in self.findChildren(QLabel):
            x.ensurePolished()
            if x.wordWrap():
                x.setFixedHeight(x.heightForWidth(wide - 36 - (24 + 52 + 8 if isinstance(x.parent(), QPushButton) else 0)))
        for b in self.rows.values():
            b.updateGeometry()
        self.setFixedHeight(self.layout().sizeHint().height())

    def retone(self, _tone: str) -> None:
        QTimer.singleShot(0, self, self._heights)          # la letra ya es la otra

    def ext(self) -> str:
        return next(e for e, b in self.rows.items() if b.isChecked())


class Files:
    STORE = None                                              # el almacén de su documento

    def file_doc(self) -> dict:
        raise NotImplementedError

    def file_ready(self, solid: bool) -> str:
        """Por qué no se puede guardar todavía (`solid` = sacar a otros programas: hace falta volumen); «» si se puede."""
        raise NotImplementedError

    def _format(self) -> str:
        """La extensión elegida, o «»."""
        d = FormatDialog(self, self.file_doc()["name"], self.file_sheet())
        return d.ext() if d.exec() else ""

    def file_sheet(self) -> bool:
        return False

    def _png(self) -> bytes | None:
        """La miniatura: cómo se ve la pieza ahora, aunque el 3D esté tapado por otra página. None si el equipo no puede pintarla."""
        try:
            w = self.v
            if w.width() < 8:
                return None
            im = w.grab_image(PNG_SIDE / max(w.width(), w.height()))
            b = QBuffer()
            b.open(QBuffer.WriteOnly)
            return bytes(b.data()) if im.save(b, "PNG") else None
        except Exception:                                      # noqa: BLE001 — sin miniatura, el archivo se guarda igual
            return None

    @staticmethod
    def _last_png(path: str, doc_id: str) -> bytes | None:
        """La miniatura que ya tenía el archivo, si es de este mismo documento: guardar encima no se la quita."""
        from forms import package as PK
        try:
            got = PK.read(path, ("png",))
            return got["png"] if got["doc"].get("id") == doc_id else None
        except (OSError, ValueError):                          # no existe todavía, o no es de FORMS
            return None

    # ------------------------------------------------------------------ el archivo de PhootFlow
    def _start_dir(self) -> str:
        o = self.STORE.outside(self.cfg, self.file_doc()["id"])
        if o and os.path.isdir(os.path.dirname(o["path"])):
            return os.path.dirname(o["path"])
        return QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)

    def save_as(self) -> str:
        """«Guardar en una carpeta…»: con su nombre, donde quiera el usuario, y con todo dentro."""
        why = self.file_ready(False)
        if why:
            self.ui.say(tr(why))
            return ""
        doc = self.file_doc()
        k = K.KINDS[K.of(doc)]
        p = self._save_path(tr("Guardar en una carpeta"), os.path.join(self._start_dir(), file_name(doc["name"]) + k.ext), f"{tr(k.name)} de PhootFlow (*{k.ext})")
        if not p:
            return ""
        if os.path.splitext(p)[1].lower() != k.ext:
            p += k.ext
            if os.path.exists(p) and not self._ask(tr("Ya hay un «{}» ahí. ¿Lo sustituyo?").format(os.path.basename(p))):
                return ""
        root = os.path.normcase(os.path.abspath(os.path.join(self.cfg, "forms")))
        if os.path.normcase(os.path.abspath(p)).startswith(root + os.sep):
            self._warn(tr("Esa es la carpeta donde PhootFlow guarda sus copias: elige otra tuya."))
            return ""
        return p if self.publish(p) else ""

    def publish(self, path: str) -> bool:
        import free_export as FE
        if self.busy:
            self.ui.say(tr("Espera un momento: aún está calculando"))
            return False
        self.save_now()                                       # aquí, no en el hilo; si aquí no cabe, el archivo de fuera se guarda igual
        doc, step, png = self.file_doc(), not FE.blocked("forms", FE.PRINT), self._png() or self._last_png(path, self.file_doc()["id"])

        def end(r, err):
            if err is not None:
                self._warn(tr("No se ha guardado el archivo; el que hubiera sigue como estaba.") + "\n" + claro(err))
                return
            self.docChanged.emit()
            say = tr("Guardado en «{}»").format(os.path.basename(path))
            if not step:
                say += ". " + tr("En la versión gratuita va sin el sólido en STEP; en PhootFlow se abre igual")
            self.ui.say(say)
            if r["notes"]:
                self._info(say + ".\n\n" + "\n".join(r["notes"]))
        return self.work(lambda: O.package(self.engine, self.STORE, self.cfg, doc, path, png, step, None, self.cancel), end, "Guardando el archivo…")

    def _after_save(self) -> None:
        """Tras Ctrl+S: si tiene un archivo en una carpeta, también él."""
        doc = self.file_doc()
        o = self.STORE.outside(self.cfg, doc["id"])
        if o is None:
            self.ui.say(tr("Guardada, con una versión. Para tenerla en una carpeta tuya: «Guardar en una carpeta…»"))
        elif not os.path.isdir(os.path.dirname(o["path"])):
            self._warn(tr("La carpeta de «{}» no está (¿un disco sin conectar?). Lo tienes guardado en PhootFlow; para tener el archivo, usa «Guardar en una carpeta…».")
                       .format(os.path.basename(o["path"])))
        elif self._theirs(o) and not self._ask(tr("«{}» ha cambiado fuera desde la última vez. ¿Lo sustituyo por lo que tienes aquí? Si dices que no, "
                                                  "ábrelo: entrará como otro documento y no se pierde nada.").format(os.path.basename(o["path"]))):
            self.ui.say(tr("Guardada en PhootFlow; el archivo de la carpeta no se ha tocado"))
        else:
            self.publish(o["path"])

    @staticmethod
    def _theirs(o: dict) -> bool:
        """¿Alguien ha cambiado el archivo desde que se escribió o se abrió aquí?"""
        from forms import package as PK
        try:
            return PK.recipe_sig(PK.load_json(o["path"])) != o["recipe"]
        except (OSError, ValueError, AttributeError):
            return False                                      # no está o está dañado: se vuelve a poner

    def file_say(self) -> str:
        """Dónde está su archivo y si lleva lo último, para la ayuda del nombre."""
        doc = self.file_doc()
        o = None if self.fresh else self.STORE.outside(self.cfg, doc["id"])
        if o is None:
            return tr("Solo en PhootFlow. Para tenerlo en una carpeta: «Guardar en una carpeta…»")
        return o["path"] + "\n" + tr({"": "El archivo está al día", "old": "Al archivo le faltan los últimos cambios: Ctrl+S",
                                      "missing": "El archivo ya no está ahí: Ctrl+S lo vuelve a poner"}[self.STORE.behind(self.cfg, doc)])

    # ------------------------------------------------------------------ otros programas
    def export_dialog(self) -> None:
        why = self.file_ready(True)
        if why:
            (self._info if self.why else self.ui.say)(tr(why))
            return
        import free_export as FE
        import free_export_ui as FEU
        if FEU.deny(self, "forms", FE.PRINT, tr("Guardar para otros programas (STEP, IGES, STL, 3MF, OBJ, GLB)")):
            return                                             # versión gratuita (D-281); guardar lo propio sigue igual
        ext = self._format()
        if ext == ".dxf":
            self.ui.sheet.save_dxf()
        elif ext:
            kind = O.FORMATS[ext]
            also = " ".join("*" + e for e, k in O.FORMATS.items() if k == kind)
            p = self._save_path(tr("Guardar para otros programas"), os.path.join(self._start_dir(), file_name(self.file_doc()["name"]) + ext), f"{kind} ({also})")
            if p:
                self.export(p if os.path.splitext(p)[1].lower() in O.FORMATS else p + ext)

    def export(self, path: str) -> None:
        doc, folder = self.file_doc(), self.STORE.project_dir(self.cfg, self.file_doc()["id"])

        def end(r, err):
            if err is not None:
                if getattr(err, "code", "") != "cancelled":
                    self._warn(tr("No se ha exportado: ") + claro(err))
                return
            from export_visible import note_exports
            note_exports([path], self.path() if not self.fresh else "", "forms")
            n = f"{r['volume'] / 1000:.2f}".rstrip("0").rstrip(".").replace(".", ",")
            text = tr("Guardado y vuelto a leer: el volumen coincide") + f" ({n} cm³)."
            if r["bodies"] > 1:
                text += " " + tr("Van {} piezas o cuerpos.").format(r["bodies"])
            lost = next(x[3] for x in O.ABOUT if x[0] == r["format"])
            for t in [tr(lost), *r["say"], *r["threads"]]:
                text += "\n\n" + t
            if r["warnings"]:
                text += "\n\n" + tr("Se ha exportado sin esto, que tiene un fallo:") + "\n" + "\n".join(r["warnings"])
            self._info(text)

        def go():
            t = O.tree(doc, folder)
            return O.save(self.engine, t, path, progress=self.bg.step.emit, cancel=self.cancel)
        from forms import doc as D
        slow = K.of(doc) != "assembly" and O.helices(D.first(doc))
        self.work(go, end, "Exportando… Calcula la hélice de las roscas: puede tardar" if slow else "Exportando…")
