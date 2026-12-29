"""El lector de textos de una imagen, detrás de una sola puerta (D-510). Sin ventanas.

`reader()` da el del sistema y siempre contesta: `why()` = "" si puede leer, o por qué no (`MAC`, `MISSING`, `NO_SPANISH`), y `read(bgr)` = las líneas
que ve, con el sitio de cada palabra. Hoy solo está el de Windows (Windows.Media.Ocr, por los paquetes `winrt`, opcionales): nada sale del equipo.
En Mac aún no hay: `why()` lo dice, los textos se marcan a mano y nada falla al importar. Las pruebas ponen el suyo con `use(...)`."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field

import cv2
import numpy as np

MAC, MISSING, NO_SPANISH = "mac", "missing", "no_spanish"
WHY = {MAC: "En Mac, PhootFlow todavía no sabe leer los textos de una imagen.",
       MISSING: "Falta el lector de textos de Windows en esta instalación de PhootFlow.",
       NO_SPANISH: "Windows no tiene instalado el español para leer textos. Se añade en Configuración › Hora e idioma › Idioma y región › Español."}
BY_HAND = "Puedes marcar los textos a mano y escribir lo que pone."
MAX_SIDE = 2500                       # de más, el lector no gana y tarda


@dataclass
class Word:
    text: str
    box: tuple                        # x, y, ancho, alto en píxeles de la imagen leída


@dataclass
class Read:
    lines: list = field(default_factory=list)          # [[Word…]…]
    angle: float = 0.0                                 # lo que está girado el texto, en grados; positivo = como las agujas del reloj

    def words(self) -> int:
        return sum(len(x) for x in self.lines)


class NoReader:
    def __init__(self, why: str):
        self._why = why

    def why(self) -> str:
        return self._why

    def read(self, bgr: np.ndarray) -> Read:
        return Read()


class WindowsReader:
    """El de Windows, en español. Se puede llamar desde cualquier hilo."""

    def __init__(self):
        self._engine, self._bad = None, None

    def _make(self):
        if self._engine is None and self._bad is None:
            try:
                from winrt.windows.globalization import Language
                from winrt.windows.media.ocr import OcrEngine
                tags = [x.language_tag for x in OcrEngine.available_recognizer_languages]
                tag = next((t for t in ("es-ES", *tags) if t in tags and t.lower().split("-")[0] == "es"), "")
                self._engine = OcrEngine.try_create_from_language(Language(tag)) if tag else None
                self._bad = "" if self._engine is not None else NO_SPANISH
            except Exception:  # noqa: BLE001 - sin los paquetes o sin el lector: no está
                self._bad = MISSING
        return self._engine

    def why(self) -> str:
        self._make()
        return self._bad or ""

    def read(self, bgr: np.ndarray) -> Read:
        eng = self._make()
        if eng is None:
            return Read()
        import asyncio

        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter
        h, w = bgr.shape[:2]
        k = min(1.0, MAX_SIDE / max(h, w))
        im = cv2.resize(bgr, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA) if k < 1 else bgr
        if min(im.shape[:2]) < 50:                                    # el lector no admite menos de 40
            im = cv2.copyMakeBorder(im, 0, max(0, 50 - im.shape[0]), 0, max(0, 50 - im.shape[1]), cv2.BORDER_REPLICATE)
        dw = DataWriter()
        dw.write_bytes(cv2.cvtColor(im, cv2.COLOR_BGR2BGRA).tobytes())
        bmp = SoftwareBitmap.create_copy_from_buffer(dw.detach_buffer(), BitmapPixelFormat.BGRA8, im.shape[1], im.shape[0])

        async def go():
            return await eng.recognize_async(bmp)
        r = asyncio.run(go())
        lines = []
        for ln in r.lines:
            ws = [(x.text, x.bounding_rect) for x in ln.words]
            lines.append([Word(t, (b.x / k, b.y / k, b.width / k, b.height / k)) for t, b in ws])
        return Read([x for x in lines if x], float(r.text_angle or 0.0))


_NOW = None


def reader():
    global _NOW
    if _NOW is None:
        _NOW = WindowsReader() if sys.platform == "win32" else NoReader(MAC if sys.platform == "darwin" else MISSING)
    return _NOW


def use(r) -> None:
    """Pone otro lector (pruebas); None = el del sistema."""
    global _NOW
    _NOW = r


def why_text() -> str:
    """Por qué no se puede leer y qué hacer, o "" si se puede."""
    w = reader().why()
    return f"{WHY[w]} {BY_HAND}" if w else ""
