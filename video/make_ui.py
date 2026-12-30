"""«Hacer un vídeo»: marcas fotos y vídeos en el orden que quieras, dices cuánto dura y qué forma tiene, y sale montado."""
from __future__ import annotations

import os
import threading
from fractions import Fraction as F

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

import qt_threads as QTH
import shell_inside as IN
import theme as T
import video.gather as G
import video.media as MD
import video.model as M
from video.stage import veil

SIZES = ((15, "15 s"), (30, "30 s"), (60, "1 min"), (0, "Lo que dure"))
SHAPES = (("16:9", "Horizontal"), ("9:16", "Vertical"), ("1:1", "Cuadrado"))
TW, TH = 150, 100


class Bring(QThread):
    """Mira los archivos uno a uno sin parar la ventana. Al acabar, `recs` y `bad` (frases). Con `songs`, la carpeta del proyecto donde se guarda el
    sonido de las canciones de MUSIC que vengan."""
    step = Signal(int, int)

    def __init__(self, cfg: str, paths: list[str], parent=None, songs: str = ""):
        super().__init__(parent)
        QTH.stop_at_exit(self)
        if any(MD.kind_of(p) == "audio" or is_song(p) for p in paths):
            from video import sound_qt as SQ
            SQ.ready()
        self.cfg, self.paths, self.songs, self.recs, self.bad, self.stop = cfg, list(paths), songs, [], [], False

    def cancel(self) -> None:
        self.stop = True

    def finish(self) -> None:
        self.stop = True
        self.wait()

    def run(self) -> None:
        for i, p in enumerate(self.paths):
            if self.stop:
                return
            self.step.emit(i, len(self.paths))
            try:
                if self.songs and is_song(p):
                    from video import songs as SG
                    self.recs.append(SG.keep(self.cfg, self.songs, p, None, lambda: self.stop))
                else:
                    self.recs.append(look(p, self.cfg, lambda: self.stop))
            except Exception as e:  # noqa: BLE001 - se dice y lo demás entra
                self.bad.append(str(e) if isinstance(e, M.VideoError) else f"«{os.path.basename(p)}» no se puede leer.")


def is_song(path: str) -> bool:
    """Una canción de MUSIC, solo si está encendido."""
    import music
    return music.on() and path.lower().endswith(".pfmusic")


def look(path: str, cfg: str, stop=lambda: False) -> dict:
    """La ficha del archivo; de un sonido, también lo que dura (hay que sacarlo entero: se hace una vez)."""
    r = MD.probe(path)
    if r["kind"] == "audio":
        import video.sound as S
        from video import sound_qt as SQ
        n = os.path.getsize(SQ.decode(path, cfg, cancelled=stop)) // 4
        if not n:
            raise M.VideoError(f"«{os.path.basename(path)}» no tiene sonido que se pueda leer.")
        r["duration"] = F(n, S.RATE)
    return r


class MakeDialog(QDialog):
    _thumb = Signal(int, QImage)

    def __init__(self, items: list[dict], tone: str, mode: str = "mouse", marked: list[int] | None = None, fmt: str = "16:9", parent=None):
        super().__init__(parent)
        self.items, self.tone, self.order, self.over = items, tone, [], False
        self.seconds, self.shape = 30, fmt
        self.setWindowTitle("Hacer un vídeo")
        self.resize(900, 640)
        self.setStyleSheet(f"QDialog {{ background: {T.SURFACE}; }}" + IN.css(tone, mode) + f"""
QListWidget {{ background: {T.BG}; border: 1px solid {T.EDGE}; border-radius: 9px; font-size: 14px; }}
QListWidget::item:selected {{ background: transparent; border: 0; }}
QPushButton:checked {{ font-weight: 500; }}
QPushButton#inMain:disabled {{ background: {T.SURFACE_3}; border-color: {T.SURFACE_3}; color: {T.MUTED}; }}""")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(12)
        h = QHBoxLayout()
        title = IN.title("Marca lo que quieras, en orden")
        h.addWidget(title, 1)
        self.b_favs = self._button("Las favoritas", lambda: self.mark([i for i, x in enumerate(items) if x["fav"]]))
        self.b_favs.setVisible(any(x["fav"] for x in items))
        h.addWidget(self.b_favs)
        h.addWidget(self._button("Todo", lambda: self.mark(list(range(len(items))))))
        h.addWidget(self._button("Nada", lambda: self.mark([])))
        v.addLayout(h)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(TW, TH))
        self.grid.setGridSize(QSize(TW + 14, TH + 34))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setTextElideMode(Qt.ElideMiddle)
        self.grid.setUniformItemSizes(True)
        self.grid.setSelectionMode(QListWidget.SingleSelection)
        self.pics: dict[int, QImage] = {}
        for i, x in enumerate(items):
            li = QListWidgetItem(x["name"])
            li.setData(Qt.UserRole, i)
            li.setToolTip(x["name"] + (" · favorita" if x["fav"] else ""))
            self.grid.addItem(li)
            self._paint(i)
        self.grid.itemClicked.connect(lambda li: self.toggle(self.grid.row(li)))
        v.addWidget(self.grid, 1)
        h = QHBoxLayout()
        h.setSpacing(6)
        self.b_sec = self._chips(h, SIZES, self.seconds, lambda k: self._set(seconds=k))
        h.addSpacing(16)
        self.b_shape = self._chips(h, SHAPES, fmt, lambda k: self._set(shape=k))
        h.addStretch(1)
        v.addLayout(h)
        h = QHBoxLayout()
        self.note = IN.text("")
        h.addWidget(self.note, 1)
        h.addWidget(self._button("Cancelar", self.reject))
        self.go = self._button("Hacer el vídeo", self.accept)
        self.go.setObjectName("inMain")
        h.addWidget(self.go)
        v.addLayout(h)
        self._thumb.connect(self._got)
        self.mark(marked if marked is not None else [i for i, x in enumerate(items) if x["fav"]])
        threading.Thread(target=self._thumbs, name="video-elegir", daemon=True).start()

    def _button(self, text: str, fn) -> QPushButton:
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: fn())
        return b

    def _chips(self, lay, rows, now, fn) -> dict:
        out = {}
        for k, name in rows:
            b = out[k] = self._button(name, lambda k=k: fn(k))
            b.setCheckable(True)
            b.setChecked(k == now)
            lay.addWidget(b)
        return out

    def _set(self, **kw) -> None:
        for k, v in kw.items():
            setattr(self, k, v)
        for d, now in ((self.b_sec, self.seconds), (self.b_shape, self.shape)):
            for k, b in d.items():
                b.setChecked(k == now)
        self._count()

    # ------------------------------------------------------------- marcar
    def toggle(self, i: int) -> None:
        self.mark([x for x in self.order if x != i] if i in self.order else self.order + [i])

    def mark(self, order: list[int]) -> None:
        old, self.order = set(self.order), list(order)
        for i in old | set(self.order):
            self._paint(i)
        self._count()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and self.grid.currentRow() >= 0:
            self.toggle(self.grid.currentRow())
        else:
            super().keyPressEvent(e)

    def _count(self) -> None:
        n = len(self.order)
        self.go.setEnabled(n > 0)
        if not n:
            text = "Aquí no hay fotos ni vídeos." if not self.items else "Pulsa una foto o un vídeo para marcarlo."
        else:
            text = f"{n} elegido." if n == 1 else f"{n} elegidos."
            photos = sum(self.items[i]["kind"] == "photo" for i in self.order)
            if self.seconds and photos == n and n * G.MIN_PHOTO > self.seconds:
                text += f" No caben en {dict(SIZES)[self.seconds]}: durará unos {round(n * G.MIN_PHOTO)} s."
            elif not self.seconds:
                text += " Cada foto, 4 s; los vídeos, enteros."
        self.note.setText(text + (" Después lo cambias todo como quieras." if n else ""))

    def chosen(self) -> list[str]:
        return [self.items[i]["path"] for i in self.order]

    # ------------------------------------------------------------- miniaturas
    def _paint(self, i: int) -> None:
        pm = QPixmap(TW * 2, TH * 2)
        pm.setDevicePixelRatio(2)
        pm.fill(QColor(T.SURFACE_2))
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        im = self.pics.get(i)
        if im is not None:
            s = im.size().scaled(TW, TH, Qt.KeepAspectRatioByExpanding)
            p.drawImage((TW - s.width()) // 2, (TH - s.height()) // 2, im.scaled(s, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        if self.items[i]["kind"] == "video":
            p.setPen(Qt.NoPen)
            p.setBrush(veil(T.INK, 200))
            p.drawRoundedRect(6, TH - 26, 50, 20, 6, 6)
            p.setPen(QColor(T.WHITE))
            p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
            p.drawText(6, TH - 26, 50, 20, Qt.AlignCenter, "Vídeo")
        if i in self.order:
            from PySide6.QtGui import QPen
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(self.tone), 4))
            p.drawRect(2, 2, TW - 4, TH - 4)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self.tone))
            p.drawEllipse(TW - 32, 6, 26, 26)
            p.setPen(QColor(T.INK))
            p.setFont(T.ui_font(T.UI_TEXT, 13, 700))
            p.drawText(TW - 32, 6, 26, 26, Qt.AlignCenter, str(self.order.index(i) + 1))
        p.end()
        self.grid.item(i).setIcon(QIcon(pm))

    def _thumbs(self) -> None:
        import video.player as VP
        for i, x in enumerate(self.items):
            if self.over:
                return
            im = QImage()
            try:
                if x["kind"] == "video":
                    r = MD.Reader(x["path"])
                    try:
                        im = VP.to_qimage(r.at(0)).scaled(TW * 2, TH * 2, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                    finally:
                        r.close()
                else:
                    r = QImageReader(x.get("thumb") or x["path"])
                    r.setAutoTransform(True)
                    if r.size().isValid():
                        r.setScaledSize(r.size().scaled(TW * 2, TH * 2, Qt.KeepAspectRatioByExpanding))
                        im = r.read()
            except Exception:  # noqa: BLE001 - sin miniatura se puede elegir igual
                pass
            try:
                if not im.isNull() and not self.over:
                    self._thumb.emit(i, im)
            except RuntimeError:
                return

    def _got(self, i: int, im: QImage) -> None:
        self.pics[i] = im
        self._paint(i)

    def done(self, r: int) -> None:
        self.over = True
        super().done(r)
