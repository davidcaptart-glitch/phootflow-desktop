"""Pedir un archivo y recibirlo por partes: lo que se ve antes, y luego lo completo. La ventana nunca espera."""
from __future__ import annotations

import queue
import threading

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QColorSpace, QImage, QImageReader

from visor import files as F
from visor.client import Cancelled, Client

QUICK_SIDE = 2048                              # la primera vista de una imagen grande
LEVEL_SIDE = 900                               # hasta dónde se guardan mitades para alejar sin dientes
STAY = 0.25                                    # segundos en una foto antes de revelar el RAW: pasando deprisa, no
FORMATS = {"RGB": QImage.Format_RGB888, "RGBA": QImage.Format_RGBA8888, "RGBAP": QImage.Format_RGBA8888_Premultiplied}


def to_qimage(r: dict) -> QImage:
    n = 3 if r["mode"] == "RGB" else 4
    img = QImage(r["data"], r["w"], r["h"], r["w"] * n, FORMATS[r["mode"]])
    return img.convertToFormat(QImage.Format_RGB32 if n == 3 else QImage.Format_ARGB32_Premultiplied)


def levels(img: QImage) -> list[QImage]:
    """La imagen y sus mitades: al alejar se pinta la que toca."""
    out = [img]
    while max(out[-1].width(), out[-1].height()) > 2 * LEVEL_SIDE:
        a = out[-1]
        out.append(a.scaled(QSize(max(1, a.width() // 2), max(1, a.height() // 2)), mode=Qt.SmoothTransformation))
    return out


def read_common(path: str, side: int = 0) -> tuple[QImage, tuple[int, int]] | None:
    """Una imagen corriente con el lector de Qt que le toca por dentro (nunca el de SVG). None = que la lea Pillow."""
    fmt = F.sniff(path)
    if not fmt:
        return None
    QImageReader.setAllocationLimit(1700)
    r = QImageReader(path)
    r.setDecideFormatFromContent(False)
    r.setFormat(fmt.encode())
    r.setAutoTransform(True)
    size = r.size()
    if size.isValid() and size.width() * size.height() > F.MAX_PIXELS:
        raise F.Unreadable("big", f"Mide {size.width()} × {size.height()} px.")
    if side and size.isValid() and max(size.width(), size.height()) > side:
        r.setScaledSize(size.scaled(side, side, Qt.KeepAspectRatio))
    turned = r.transformation().value & 4      # girada de lado
    img = r.read()
    if img.isNull():
        return None
    cs = img.colorSpace()
    if cs.isValid() and cs != QColorSpace(QColorSpace.SRgb):
        done = img.convertedToColorSpace(QColorSpace(QColorSpace.SRgb))
        img = img if done.isNull() else done
    img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied if img.hasAlphaChannel() else QImage.Format_RGB32)
    w, h = (size.width(), size.height()) if size.isValid() else (img.width(), img.height())
    return img, (h, w) if turned else (w, h)


class Lane:
    """Un hilo con su proceso lector: hace un encargo tras otro; lo nuevo deja lo anterior."""

    def __init__(self, client: Client | None = None):
        self.client = client or Client()
        self._q: queue.Queue = queue.Queue()
        self._t = threading.Thread(target=self._run, name="visor-lector", daemon=True)
        self._t.start()

    def _run(self):
        while (fn := self._q.get()) is not None:
            fn()

    def put(self, fn):
        self._q.put(fn)

    def clear(self):
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass
        self.client.cancel()

    def close(self):
        self.clear()
        self.client.close()
        self._q.put(None)
        self._t.join(10)


class Loader(QObject):
    image = Signal(int, object)                # {"levels", "full", "stage": quick|full, "note"}
    patch = Signal(int, object)                # el trozo de un SVG visto de cerca: {"img", "box"}
    model = Signal(int, object)
    data = Signal(int, object)                 # [(nombre, valor)…]
    failed = Signal(int, str, str)             # no hay nada que enseñar
    stays = Signal(int, str)                   # se queda la vista previa de la cámara

    def __init__(self, parent=None, client: Client | None = None):
        super().__init__(parent)
        self.token = 0
        self.quick, self.slow = Lane(client), Lane()
        self._wake = threading.Event()         # corta la espera de STAY al pasar de foto

    def open(self, path: str) -> int:
        self.token += 1
        n, kind = self.token, F.kind_of(path)
        self._wake.set()
        self._wake = wake = threading.Event()
        self.quick.clear()
        self.slow.clear()
        fn = {"raw": self._raw, "svg": self._svg, "mesh": self._space, "solid": self._space}.get(kind, self._image)
        self.quick.put(lambda: self._do(n, fn, path, wake))
        if kind in ("raw", "image"):
            self.slow.put(lambda: self._data(n, path, wake))
        return n

    def cancel(self):
        self.token += 1
        self._wake.set()
        self.quick.clear()
        self.slow.clear()

    def close(self):
        self.cancel()
        self.quick.close()
        self.slow.close()

    def _do(self, n, fn, path, wake):
        try:
            if n == self.token:
                F.check(path)
                fn(n, path, wake)
        except F.Unreadable as e:
            self.failed.emit(n, e.code, e.detail)
        except Cancelled:
            pass
        except MemoryError:
            self.failed.emit(n, "big", "")
        except Exception:                      # noqa: BLE001 — un archivo raro es un aviso, no una caída
            self.failed.emit(n, "damaged", "")

    def _show(self, n, img, full, stage, note=""):
        if n == self.token:
            self.image.emit(n, {"levels": levels(img), "full": tuple(full), "stage": stage, "note": note})

    # ------------------------------------------------------------------ cada formato
    def _image(self, n, path, wake):
        got = read_common(path, QUICK_SIDE)
        if got is None:
            r = self.quick.client.call("image", path=path)
            return self._show(n, to_qimage(r), (r["w"], r["h"]), "full", r["note"])
        note = "Al archivo le falta un trozo: se ve lo que hay" if F.cut_short(path) else ""
        img, full = got
        whole = max(img.width(), img.height()) >= max(full)
        self._show(n, img, full, "full" if whole else "quick", note)
        if not whole and n == self.token:
            got = read_common(path)
            if got is not None:
                self._show(n, *got, "full", note)

    def _raw(self, n, path, wake):
        try:
            r = self.quick.client.call("raw_quick", path=path)
        except F.Unreadable as e:
            if e.code != "damaged":
                raise
            r = {"w": 0, "done": False, "full": (0, 0)}
        if r["w"]:
            self._show(n, to_qimage(r), r["full"], "full" if r["done"] else "quick")
        if not r["done"]:
            self.slow.put(lambda: self._develop(n, path, wake, bool(r["w"])))

    def _develop(self, n, path, wake, seen):
        if (seen and wake.wait(STAY)) or n != self.token:
            return
        try:
            r = self.slow.client.call("raw_full", path=path)
            self._show(n, to_qimage(r), (r["w"], r["h"]), "full")
        except F.Unreadable as e:
            if seen:
                self.stays.emit(n, e.code)
            else:
                self.failed.emit(n, e.code, e.detail)
        except Cancelled:
            pass

    def _svg(self, n, path, wake):
        r = self.quick.client.call("svg", path=path)
        self._show(n, to_qimage(r), r["size"], "full", r["note"])

    def detail(self, path: str, box, px: int):
        """El trozo que se ve de un SVG, a los píxeles de la pantalla."""
        n = self.token

        def go():
            if n != self.token:
                return
            try:
                r = self.quick.client.call("svg", path=path, box=box, px=px)
                self.patch.emit(n, {"img": to_qimage(r), "box": box})
            except (F.Unreadable, Cancelled):
                pass                           # se sigue viendo el dibujo entero, menos nítido
        self.quick.clear()
        self.quick.put(go)

    def _space(self, n, path, wake):
        r = self.quick.client.call("solid" if F.kind_of(path) == "solid" else "mesh", path=path)
        if r.get("picture"):                   # un archivo de FORMS del que solo se ve la miniatura
            p = r["picture"]
            return self._show(n, to_qimage(p), (p["w"], p["h"]), "full", r["warn"])
        if n == self.token:
            self.model.emit(n, r)

    def _data(self, n, path, wake):
        if wake.wait(STAY) or n != self.token:
            return
        try:
            self.data.emit(n, self.slow.client.call("data", path=path)["rows"])
        except (F.Unreadable, Cancelled):
            pass
