"""Miniaturas de las acciones del historial (Qt, solo en el hilo de la ventana): `png(imagen)` → PNG de como mucho
`SIDE` px de lado, para `HistoryStore.set_thumb` (las pide `history.live.Tracker` a `hist.thumbnail()`)."""
from __future__ import annotations

SIDE = 240


def png(img, side: int = SIDE) -> bytes | None:
    """QImage o QPixmap → PNG reducido (bytes), o None si está vacía."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage
    if img is None:
        return None
    if not isinstance(img, QImage):
        img = img.toImage()
    if img.isNull():
        return None
    if max(img.width(), img.height()) > side:
        img = img.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)
