"""Abrir PDF y AI en la ventana (D-431): contraseña, qué páginas, qué hacer con las fuentes que faltan, el hilo con
su progreso y Cancelar, y el informe común. Lo usan VECTOR (abrir o soltar), GRAPHICS y FLOW (colocar una página).

- `load(parent, ruta, res_dir, single)` → (documento de VECTOR, informe, páginas) o None (cancelado o no se puede, ya dicho).
- `open_in_vector(view, ruta)`, `place_in_vector(view, ruta, x, y)`, `as_drawing(parent, ruta, cfg_dir)` = una página
  guardada como dibujo de VECTOR, para colocarla enlazada en otro módulo.

Diálogos por `_ask_password`, `_ask_pages`, `_ask_missing`, `_warn` y `_report` (sustituibles en las pruebas); `SYNC` lee
sin hilo. Ventana sencilla con los estilos comunes: la definitiva la dibuja la sesión de diseño."""
from __future__ import annotations

import os

from PySide6.QtCore import QEventLoop, QSize, Qt, QThread, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QProgressDialog, QPushButton, QRadioButton, QVBoxLayout)

import theme as T
import vector_model as VM
import vector_pdf_open as VO
from interchange import pdf as IP
from textos import claro

SYNC = False
EXT = IP.EXT
FILTER = "PDF e Illustrator (*.pdf *.ai)"
THUMB = 150
CHECK_PAGES = 6                        # páginas que se comparan al abrir
TEXTS = (("auto", "Editables. Los que usan una fuente que no tengo, como contornos"),
         ("edit", "Todos editables, con otra fuente si falta la suya"),
         ("outline", "Todos como contornos: se ven igual, pero no se pueden escribir"))


def is_pdf(path: str) -> bool:
    return VO.is_pdf(path)


# ---------------------------------------------------------------- preguntas
def _warn(parent, text: str) -> None:
    QMessageBox.warning(parent, "Abrir PDF", text)


def _report(parent, rep) -> None:
    import interchange_ui
    interchange_ui.show_report(rep, parent)


def _ask_password(parent, name: str, wrong: bool) -> str | None:
    text = f"«{name}» está protegido con contraseña." + (" La que has escrito no es correcta." if wrong else "")
    pw, ok = QInputDialog.getText(parent, "Abrir PDF", text + "\nContraseña:", QLineEdit.Password)
    return pw if ok and pw else None


def _ask_missing(parent, fonts: list[str]) -> str:
    """Una sola página con fuentes que faltan: «auto» (contornos) o «edit»."""
    box = QMessageBox(parent)
    box.setWindowTitle("Abrir PDF")
    names = ", ".join(f"«{f}»" for f in fonts[:6]) + ("…" if len(fonts) > 6 else "")
    box.setText(f"No tienes {'la fuente' if len(fonts) == 1 else 'estas fuentes'}: {names}.")
    box.setInformativeText("Puedes traer esos textos como contornos, que se ven igual pero no se pueden escribir, o editables con "
                           "otra fuente parecida.")
    a = box.addButton("Como contornos", QMessageBox.AcceptRole)
    b = box.addButton("Editables", QMessageBox.ActionRole)
    box.setDefaultButton(a)
    box.exec()
    return "edit" if box.clickedButton() is b else "auto"


def parse_pages(text: str, count: int) -> list[int]:
    """«1-3, 5» → [0, 1, 2, 4]. Lo que no se entiende o no existe se deja fuera."""
    out = []
    for part in text.replace(";", ",").split(","):
        a, _, b = part.strip().partition("-")
        try:
            lo = int(a)
            hi = int(b) if b.strip() else (count if "-" in part else lo)
        except ValueError:
            continue
        out += [i - 1 for i in range(max(1, lo), min(count, hi) + 1) if i - 1 not in out]
    return out


def format_pages(pages: list[int]) -> str:
    out, run = [], []
    for p in sorted(pages) + [None]:
        if run and p != run[-1] + 1 if p is not None else run:
            out.append(str(run[0] + 1) if len(run) == 1 else f"{run[0] + 1}-{run[-1] + 1}")
            run = []
        if p is not None:
            run.append(p)
    return ", ".join(out)


class _Thumbs(QThread):
    ready = Signal(int, QImage)

    def __init__(self, path, password, count, parent=None):
        super().__init__(parent)
        self.path, self.password, self.count, self.stop = path, password, count, False

    def run(self):
        try:
            for i, px in IP.thumbnails(self.path, range(self.count), THUMB, self.password):
                if self.stop:
                    return
                h, w = px.shape[:2]
                self.ready.emit(i, QImage(px.tobytes(), w, h, w * 3, QImage.Format_RGB888).copy())
        except Exception:  # noqa: BLE001 - sin miniatura se puede elegir igual
            return


class PagesDialog(QDialog):
    """Qué páginas (una sola con `single`) y cómo entran los textos."""

    def __init__(self, parent, info: IP.Info, single: bool, password: str | None = None):
        super().__init__(parent)
        self.info, self.single = info, single
        n = len(info.pages)
        self.setWindowTitle(f"Abrir «{os.path.basename(info.path)}»" if not single else f"Colocar «{os.path.basename(info.path)}»")
        self.resize(720, 580)
        lay = QVBoxLayout(self)
        head = QLabel("¿Qué página quieres colocar?" if single else "¿Qué páginas quieres abrir?")
        head.setObjectName("h")
        lay.addWidget(head)
        sub = QLabel(f"{n} páginas. " + ("" if single else f"Cada una será una mesa de trabajo (como mucho {IP.MAX_PAGES} de una vez)."))
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setIconSize(QSize(THUMB, THUMB))
        self.list.setGridSize(QSize(THUMB + 26, THUMB + 52))
        self.list.setSelectionMode(QListWidget.SingleSelection if single else QListWidget.MultiSelection)
        self.list.setStyleSheet(f"QListWidget::item {{ border: 2px solid transparent; border-radius: 8px; padding: 4px; }}"
                                f"QListWidget::item:selected {{ border-color: {T.OK}; color: {T.TEXT_STRONG}; }}")
        blank = QPixmap(THUMB, THUMB)
        blank.fill(Qt.transparent)
        for i, (w, h) in enumerate(info.pages):
            it = QListWidgetItem(QIcon(blank), f"{i + 1}\n{w:.0f} × {h:.0f} mm")
            it.setTextAlignment(Qt.AlignHCenter)
            self.list.addItem(it)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Páginas, por ejemplo 1-3, 5")
        self.all = QPushButton("Todas")
        self.all.clicked.connect(lambda: self.set_pages(range(min(n, IP.MAX_PAGES))))
        for w in (self.edit, self.all):
            w.setVisible(not single)
            row.addWidget(w)
        lay.addLayout(row)
        lab = QLabel("Textos")
        lab.setObjectName("h")
        lay.addWidget(lab)
        self.group = QButtonGroup(self)
        self.radios = {}
        for key, text in TEXTS:
            r = QRadioButton(text)
            self.group.addButton(r)
            self.radios[key] = r
            lay.addWidget(r)
        self.radios["auto"].setChecked(True)
        row = QHBoxLayout()
        self.note = QLabel("")
        self.note.setObjectName("warn")
        row.addWidget(self.note, 1)
        no = QPushButton("Cancelar")
        no.clicked.connect(self.reject)
        self.ok = QPushButton("Colocar" if single else "Abrir")
        self.ok.setObjectName("primary")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        row.addWidget(no)
        row.addWidget(self.ok)
        lay.addLayout(row)
        self.list.itemSelectionChanged.connect(self._picked)
        self.list.itemDoubleClicked.connect(lambda _i: single and self.accept())
        self.edit.textEdited.connect(lambda t: self.set_pages(parse_pages(t, n), typed=True))
        self.set_pages(range(n) if not single and n <= 12 else [0])
        self.worker = _Thumbs(info.path, password, n, self)
        self.worker.ready.connect(self._thumb)
        if not SYNC:
            self.worker.start()

    def _thumb(self, i: int, im: QImage) -> None:
        it = self.list.item(i)
        if it:
            icon = QIcon(QPixmap.fromImage(im))
            icon.addPixmap(QPixmap.fromImage(im), QIcon.Selected)       # sin teñirla al elegirla
            it.setIcon(icon)

    def set_pages(self, pages, typed: bool = False) -> None:
        want = set(pages)
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            self.list.item(i).setSelected(i in want)
        self.list.blockSignals(False)
        self._picked(typed)

    def _picked(self, typed: bool = False) -> None:
        ps = self.pages()
        if typed is not True:
            self.edit.setText(format_pages(ps))
        many = len(ps) > IP.MAX_PAGES
        self.note.setText(f"Son {len(ps)}: el tope es de {IP.MAX_PAGES} de una vez." if many else "" if ps else "Elige alguna página.")
        self.ok.setEnabled(bool(ps) and not many)

    def pages(self) -> list[int]:
        return [i for i in range(self.list.count()) if self.list.item(i).isSelected()]

    def texts(self) -> str:
        return next((k for k, r in self.radios.items() if r.isChecked()), "auto")

    def done(self, r):
        self.worker.stop = True
        self.worker.wait()
        super().done(r)


def _ask_pages(parent, info: IP.Info, single: bool, password: str | None) -> tuple[list[int], str] | None:
    d = PagesDialog(parent, info, single, password)
    return (d.pages(), d.texts()) if d.exec() == QDialog.Accepted else None


# ---------------------------------------------------------------- leer sin parar la ventana
class _Worker(QThread):
    step = Signal(int, str)

    def __init__(self, fn):
        super().__init__()
        self.fn, self.cancelled, self.result, self.error = fn, False, None, None

    def _tick(self, f, text) -> bool:
        self.step.emit(int(1000 * max(0.0, min(1.0, f))), text)
        return self.cancelled

    def run(self):
        try:
            self.result = self.fn(self._tick)
        except BaseException as e:  # noqa: BLE001 - llega a la ventana y se dice
            self.error = e


def _run(parent, title: str, fn):
    w = _Worker(fn)
    if SYNC:
        w.run()
    else:
        dlg = QProgressDialog(title, "Cancelar", 0, 1000, parent)
        dlg.setWindowTitle("Abrir PDF")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.setMinimumDuration(400)
        w.step.connect(lambda v, t: (dlg.setValue(v), dlg.setLabelText(f"{title}\n{t}" if t else title)))
        dlg.canceled.connect(lambda: setattr(w, "cancelled", True))
        loop = QEventLoop()
        w.finished.connect(loop.quit)
        w.start()
        if not w.isFinished():
            loop.exec()
        w.wait()
        dlg.canceled.disconnect()
        dlg.close()
        dlg.deleteLater()
    if w.error is not None:
        raise w.error
    return w.result


def _why(e) -> str:
    if isinstance(e, MemoryError):
        return "No hay memoria suficiente para un archivo tan grande."
    return str(e) if isinstance(e, IP.PdfError) else claro(e)


def load(parent, path: str, res_dir: str, single: bool = False):
    """(documento, informe, páginas) o None. Pregunta lo que haga falta y dice por qué si no se puede."""
    name = os.path.basename(path)
    password = None
    try:
        while True:
            try:
                info = _run(parent, f"Mirando «{name}»…", lambda _t: IP.info(path, password))
                break
            except IP.NeedsPassword as e:
                password = _ask_password(parent, name, e.wrong)
                if password is None:
                    return None
        if len(info.pages) > 1:
            pick = _ask_pages(parent, info, single, password)
            if not pick or not pick[0]:
                return None
            pages, texts = pick
        else:
            pages, texts = [0], "auto"
        fonts = VO.installed()

        def read(how):
            return _run(parent, f"Abriendo «{name}»…", lambda t: IP.read(path, pages, password, how, fonts, res_dir, t))
        doc, rep = read(texts)
        if len(info.pages) == 1 and rep.missing and _ask_missing(parent, rep.missing) == "edit":
            doc, rep = read("edit")
    except IP.Cancelled:
        return None
    except Exception as e:  # noqa: BLE001 - un archivo de fuera roto no tumba nada
        _warn(parent, f"No se ha podido abrir «{name}».\n{_why(e)}")
        return None
    QGuiApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        VO.fit_texts(doc, rep)
        doc = VM.normalize(doc)
        _checked(doc, path, pages, password, rep)
    finally:
        QGuiApplication.restoreOverrideCursor()
    return doc, rep, pages


def _checked(doc, path, pages, password, rep) -> None:
    """Pinta lo traído, lo compara con el PDF y lo dice en el informe."""
    try:
        cs = VO.compare(doc, path, pages[:CHECK_PAGES], password, side=700)
    except Exception:  # noqa: BLE001 - la comprobación nunca impide abrir
        return
    worst = min(cs, key=lambda c: c["same"])
    pc = int(100 * worst["same"])
    where = "" if len(cs) == 1 else f" (la que más cambia, la {worst['page']})"
    rep.note(f"Comparado con el PDF pintado: la página se ve igual en un {pc} %{where}." +
             (" Repásala antes de usarla." if pc < 95 else ""))
    rep.check = cs


# ---------------------------------------------------------------- VECTOR
def open_in_vector(view, path: str) -> bool:
    """Un PDF o AI → documento nuevo de VECTOR. El archivo no se toca."""
    r = load(view, path, os.path.join(view.dir, "recursos"))
    if not r:
        return False
    doc, rep, _ = r
    view.set_document(doc, view._unique_path(doc["name"]))
    view.history.dirty = True
    view.save_now()
    view.st_msg.setText(f"«{os.path.basename(path)}» abierto como dibujo nuevo. El archivo original no se ha tocado.")
    _report(view, rep)
    return True


def place_in_vector(view, path: str, wx=None, wy=None) -> str | None:
    """Una página como grupo en el dibujo abierto, centrada en (wx, wy), en un paso de Ctrl+Z."""
    import vector_hooks as VHK
    r = load(view, path, os.path.join(view.dir, "recursos"), single=True)
    if not r:
        return None
    doc, rep, _ = r
    nid = VHK.place_document(view, doc, os.path.splitext(os.path.basename(path))[0], wx, wy)
    if nid:
        view.st_msg.setText(f"«{os.path.basename(path)}» colocado. {rep.summary()}")
        if not rep.clean:
            _report(view, rep)
    return nid


# ---------------------------------------------------------------- GRAPHICS y FLOW
def as_drawing(parent, path: str, cfg_dir: str) -> str | None:
    """Una página del PDF guardada como dibujo de VECTOR nuevo (con el informe): la ruta, o None."""
    d = VM.docs_dir(cfg_dir)
    r = load(parent, path, os.path.join(d, "recursos"), single=True)
    if not r:
        return None
    doc, rep, pages = r
    base = "".join(ch for ch in doc["name"] if ch not in '<>:"/\\|?*').strip() or "PDF"
    base += f" · página {pages[0] + 1}" if pages[0] else ""
    p, k = os.path.join(d, base + VM.EXT), 2
    while os.path.exists(p):
        p, k = os.path.join(d, f"{base} {k}{VM.EXT}"), k + 1
    VM.save(doc, p)
    if not rep.clean:
        _report(parent, rep)
    return p


def with_drawings(parent, paths: list[str], cfg_dir: str) -> list[str]:
    """Las mismas rutas con cada PDF o AI cambiado por el dibujo de la página elegida (sin los cancelados)."""
    out = [as_drawing(parent, p, cfg_dir) if p.lower().endswith((*EXT, ".eps")) else p for p in paths]
    return [p for p in out if p]
