"""«Añadir los que ya tiene» (D-533, tercera pantalla de la lámina): de una foto a su sitio en el cuerpo.

La foto se abre y no se copia: de ella solo queda lo que se rodea, cifrado en la ficha del cliente. El escáner del móvil irá aquí cuando se
haya probado con una persona; hasta entonces se dice que no está.
"""
from __future__ import annotations

import hashlib

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import theme as T
import workspaces.view_kit as VK
from tattoo import client_ui as CU
from tattoo import clients as CL
from tattoo import placement as PL
from textos import claro

MAX_PHOTO, MAX_CUT = 2600, 1400              # px del lado largo: de sobra para verla y para lo rodeado
PHOTOS = "Fotos (*.jpg *.jpeg *.png *.webp *.tif *.tiff *.bmp *.heic *.heif)"


def read_photo(path: str) -> np.ndarray:
    """La foto derecha, en RGB. Una rota o que no es una foto da ValueError."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        if path.lower().endswith((".heic", ".heif")):
            import pillow_heif
            pillow_heif.register_heif_opener()
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((MAX_PHOTO, MAX_PHOTO))
            return np.asarray(im.convert("RGB")).copy()
    except ImportError:
        raise ValueError("Este equipo no puede leer fotos HEIC. Pásala a JPG.") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise ValueError(f"No se puede leer esa foto. {claro(e) if isinstance(e, PermissionError) else 'Puede que esté dañada.'}") from None


def cut(photo: np.ndarray, loop: np.ndarray) -> np.ndarray:
    """Lo de dentro del lazo (px de la foto), con el borde suave, en RGBA y sin aire alrededor."""
    m = np.zeros(photo.shape[:2], np.uint8)
    cv2.fillPoly(m, [np.round(loop).astype(np.int32)], 255)
    y, x = np.nonzero(m)
    if len(x) < 400:
        raise ValueError("Rodea el tatuaje entero: eso es demasiado pequeño.")
    box = slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1)
    m = cv2.GaussianBlur(m, (0, 0), max(1.0, max(np.ptp(x), np.ptp(y)) / 200))
    out = np.dstack([photo[box], m[box]])
    k = MAX_CUT / max(out.shape[:2])
    return out if k >= 1 else cv2.resize(out, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)


class Lasso(QWidget):
    """La foto, para rodear el tatuaje de una pasada."""
    closed = Signal(object)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(240, 240)
        self.setAccessibleName("La foto: rodea el tatuaje")
        self.photo, self.im, self.loop, self.on = None, None, [], False
        self.color = QColor(VK.space_color(VK._ws("tattoo")))

    def put(self, photo: np.ndarray | None) -> None:
        self.photo, self.loop, self.on = photo, [], False
        self.im = None if photo is None else QImage(photo.data, photo.shape[1], photo.shape[0], photo.shape[1] * 3, QImage.Format_RGB888).copy()
        self.setCursor(Qt.ArrowCursor if photo is None else Qt.CrossCursor)
        self.update()

    def _fit(self) -> tuple[float, float, float]:
        w, h = self.im.width(), self.im.height()
        k = min(self.width() / w, self.height() / h)
        return k, (self.width() - w * k) / 2, (self.height() - h * k) / 2

    def _at(self, e) -> tuple[float, float]:
        k, x, y = self._fit()
        p = e.position()
        return min(max((p.x() - x) / k, 0), self.im.width() - 1), min(max((p.y() - y) / k, 0), self.im.height() - 1)

    def mousePressEvent(self, e) -> None:
        if self.im is not None and e.button() == Qt.LeftButton:
            self.loop, self.on = [self._at(e)], True
            self.update()

    def mouseMoveEvent(self, e) -> None:
        if self.on:
            self.loop.append(self._at(e))
            self.update()

    def mouseReleaseEvent(self, _e) -> None:
        if self.on:
            self.on = False
            if len(self.loop) > 8:
                self.closed.emit(np.array(self.loop))
            else:
                self.loop = []
            self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(T.SURFACE_2))
        if self.im is None:
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect().adjusted(16, 0, -16, 0), Qt.AlignCenter | Qt.TextWordWrap, "Elige una foto donde el tatuaje se vea de frente y con buena luz.")
            return
        k, x, y = self._fit()
        p.drawImage(QRectF(x, y, self.im.width() * k, self.im.height() * k), self.im)
        if self.loop:
            q = QPolygonF([QPointF(x + a * k, y + b * k) for a, b in self.loop])
            for c, w in ((QColor(T.CHROME), 5), (self.color, 2.5)):
                p.setPen(QPen(c, w, Qt.SolidLine if self.on else Qt.DashLine))
                p.drawPolyline(q) if self.on else p.drawPolygon(q)


class HadPage(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.cid = page, ""
        self.art, self.p, self.others, self.body = None, None, [], {}
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 10, 18, 12)
        v.setSpacing(12)
        h = QHBoxLayout()
        h.setSpacing(8)
        self.title = QLabel("")
        self.title.setObjectName("h1")
        h.addWidget(self.title)
        h.addSpacing(8)
        self.steps = []
        for t in ("Foto", "Rodear el tatuaje", "Ponerlo en su sitio"):
            s = VK.note(t, "muted")
            s.setWordWrap(False)
            self.steps.append(s)
            h.addWidget(s)
        h.addStretch(1)
        self.b_no = VK.button("Cancelar", "ghost")
        self.b_no.clicked.connect(self.cancel)
        self.b_add = VK.button("Añadir a su ficha", "primary")
        self.b_add.clicked.connect(self.add)
        h.addWidget(self.b_no)
        h.addWidget(self.b_add)
        v.addLayout(h)
        row = QHBoxLayout()
        row.setSpacing(12)
        c = VK.Card("La foto")
        self.lasso = Lasso()
        self.lasso.closed.connect(self._cut)
        c.add(self.lasso, 1)
        self.l_photo = VK.note("", "muted")
        c.add(self.l_photo)
        self.b_photo = VK.button("Elegir foto…", "ghost", "image")
        self.b_photo.clicked.connect(self.open_photo)
        c.add(self.b_photo)
        c.add(VK.note("La foto no se copia: solo se guarda lo que rodees. Bórrala tú si no la quieres en el equipo.", "faint"))
        c.add(VK.note("Con el escáner del móvil: próximamente. Aún no se ha probado en una persona.", "faint"))
        row.addWidget(c, 4)
        self.skin = CU.SkinView()
        self.skin.canvas.moved.connect(self._moved)
        self.skin.canvas.dropped.connect(self._dropped)
        self.skin.canvas.cancelled.connect(self._lift)
        self.skin.settled.connect(self._seen)
        row.addWidget(self.skin, 5)
        f = VK.Card("El tatuaje")
        f.setFixedWidth(CU.SIDE_W)
        f.setProperty("assistantAvoid", True)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Olas")
        self.wide = QLineEdit()
        self.wide.setPlaceholderText("80")
        self.wide.editingFinished.connect(self._resize)
        self.zone = CU.zones_box("", "")
        self.date = QLineEdit()
        self.date.setPlaceholderText("2018, o vacío si no lo sabe")
        self.note = QLineEdit()
        for t, w in (("Nombre", self.name), ("Ancho en mm, medido en la piel", self.wide), ("Zona", self.zone), ("Desde (si lo sabe)", self.date), ("Nota", self.note)):
            f.add(VK.note(t, "muted"))
            f.add(w)
            w.setAccessibleName(t)
        self.say = VK.note("", "warn")
        f.add(self.say)
        f.add(VK.note("Se guarda la imagen como se ve en la piel. No es un dibujo limpio para volver a tatuar.", "muted"))
        self.ok = VK.note("", "faint")
        f.add(self.ok)
        f.lay.addStretch(1)
        row.addWidget(f)
        v.addLayout(row, 1)

    # ------------------------------------------------------------------
    def begin(self, cid: str, name: str, sheet: dict, tattoos: list[dict]) -> None:
        self.clear()
        self.cid, self.who = cid, name
        self.body, self.others = (sheet["body"] or {}).get("spec") or {}, [t for t in tattoos if t["state"] != "proposed"]
        self.title.setText(f"Añadir los que ya tiene · {name}")
        self.ok.setText(f"Solo en este equipo, cifrado. Permiso del {CU.said(sheet['consent']['at'][:10])}.")
        self.skin._refit = True
        self._paint()
        self._sync()

    def clear(self) -> None:
        self.cid, self.art, self.p, self.others, self.body = "", None, None, [], {}
        self.skin.map, self.skin.art = None, {}
        self.skin.canvas.carry = False
        self.lasso.put(None)
        for w in (self.name, self.wide, self.date, self.note):
            w.clear()
        self.zone.setCurrentIndex(0)
        self.b_photo.setText("Elegir foto…")

    def cancel(self) -> None:
        self.clear()
        self.page.had_done()

    def _tell(self, text: str) -> None:
        self.say.setText(text)
        self.say.setVisible(bool(text))

    def _sync(self) -> None:
        at = 0 if self.lasso.photo is None else 1 if self.art is None else 2
        for i, s in enumerate(self.steps):
            s.setText(("✓ " if i < at or i == 2 and self.p else f"{i + 1} · ") + ("Foto", "Rodear el tatuaje", "Ponerlo en su sitio")[i])
            s.setStyleSheet(f"color: {T.TEXT_STRONG if i == at else T.OK if i < at else T.MUTED};")
        self.l_photo.setText(("", "Rodea el tatuaje de una pasada, con el ratón, el lápiz o el dedo.", "Si no ha quedado bien, vuelve a rodearlo.")[at])
        self.l_photo.setVisible(at > 0)
        self._tell("" if at < 2 or self.p else "Toca en el cuerpo dónde lo lleva. Luego puedes moverlo, girarlo y cambiar su tamaño.")
        self.b_add.setEnabled(self.art is not None)

    # ------------------------------------------------------------------ la foto
    def open_photo(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Elegir foto", "", PHOTOS)
        if f:
            self.load_photo(f)

    def load_photo(self, path: str) -> None:
        try:
            a = read_photo(path)
        except ValueError as e:
            self._tell(str(e))
            return
        self.art, self.p = None, None
        self.lasso.put(a)
        self.b_photo.setText("Elegir otra foto…")
        self._paint()
        self._sync()

    def _cut(self, loop) -> None:
        try:
            a = cut(self.lasso.photo, loop)
        except ValueError as e:
            self.lasso.loop = []
            self._tell(str(e))
            return
        self.art = a
        self.shown = hashlib.sha1(a.tobytes()).hexdigest(), CU.ink_of(a)
        if self.p:                                                                           # rodeado otra vez: sigue donde estaba, con su ancho
            self.p["size_mm"] = [self.p["size_mm"][0], round(self.p["size_mm"][0] * a.shape[0] / a.shape[1], 1)]
        self.skin.canvas.carry = self.p is None
        self._paint()
        self._sync()

    # ------------------------------------------------------------------ su sitio
    def _size(self) -> list[float]:
        shape = self.art.shape[1], self.art.shape[0]
        return CU.wide_to_size(self.wide.text() or "80", shape)

    def _paint(self) -> None:
        items = list(self.others)
        if self.p and self.art is not None:
            items.append({"id": "nuevo", "name": self.name.text().strip() or "Nuevo", "state": "had", "place": self.p, "art": self.shown})
        self.skin.show_skin(self.body, items, "nuevo" if self.p else "", "nuevo")

    def _moved(self, ch: dict, _done: bool) -> None:
        if self.art is None or not ch:
            return
        if self.p is None:
            try:
                s = self._size()
            except CL.ClientError:
                s = [80.0, round(80 * self.art.shape[0] / self.art.shape[1], 1)]
            self.p = {"anchor": ch["anchor"], "size_mm": s, "rot": 0.0, "opacity": 1.0}
        if "anchor" in ch:
            self.p["anchor"] = ch["anchor"]
        if "rot" in ch:
            self.p["rot"] = ch["rot"]
        if "w_mm" in ch:
            self.p["size_mm"] = [ch["w_mm"], round(ch["w_mm"] * self.art.shape[0] / self.art.shape[1], 1)]
            self.wide.setText(f"{ch['w_mm']:g}".replace(".", ","))
        self._paint()

    def _dropped(self) -> None:
        self.skin.canvas.carry = False
        self._sync()
        self._paint()

    def _lift(self) -> None:
        """Esc mientras se lleva: se suelta y se puede volver a colocar."""
        if self.skin.canvas.carry:
            self.p = None
            self._paint()

    def _resize(self) -> None:
        if self.p is None or self.art is None:
            return
        try:
            self.p["size_mm"] = self._size()
        except CL.ClientError as e:
            self._tell(str(e))
            return
        self._tell("")
        self._paint()

    def _seen(self, r: dict) -> None:
        """Recién puesto, el lado se sabe solo: la zona la dice quien lo tatúa."""
        rep = r["report"]
        if self.p and not self.skin.canvas.carry and not r["quick"]:
            why = r["notes"].get("nuevo", "")
            self._tell(why or ("" if rep is None or rep["can"] else "Ahí no cabe: muévelo o revisa su medida."))

    def add(self) -> None:
        z, side = self.zone.currentData()
        try:
            if self.p is None:
                raise CL.ClientError("Toca en el cuerpo dónde lo lleva.")
            if not self.wide.text().strip():
                raise CL.ClientError("Escribe cuánto mide de ancho, medido en la piel.")
            if not z:
                raise CL.ClientError("Elige en qué zona está.")
            tid = CL.had(self.page.cfg, self.cid, CL._png(self.art), self.name.text(), "photo", size_mm=self._size(), zone=z, side=side,
                         date=CU.day(self.date.text(), False), note=self.note.text(), place={k: self.p[k] for k in ("anchor", "size_mm", "rot", "opacity")})
        except (CL.ClientError, PL.SurfaceError, OSError) as e:
            self._tell(claro(e))
            return
        self.clear()
        self.page.had_done(tid)
