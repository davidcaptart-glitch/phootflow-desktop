"""Cartel sintético para el encargo simulado (pruebas y capturas): nada de fotos reales."""
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen

GOLD, CREAM = "#E8BE6A", "#FFF4DC"


def paint(piece: str, step: int, side: int) -> bytes:
    h = max(64, side)
    w = round(h * 5 / 7)
    img = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    p.scale(w / 500, h / 700)
    kind = piece if piece.startswith("idea-") else "idea-a"
    n = 9 if piece.startswith("idea-") else step
    r = QRectF(0, 0, 500, 700)

    def text(y, hh, size, t, color=CREAM, family="Georgia"):
        f = QFont(family)
        f.setPixelSize(size)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(0, y, 500, hh), Qt.AlignCenter, t)

    if kind == "idea-b":
        p.fillRect(r, QColor("#F2EADB"))
        for i, t in enumerate("321"):
            text(20 + i * 185, 200, 230 - i * 12, t, "#1C1C22" if i < 2 else "#B8860B")
        text(600, 60, 44, "Nochevieja", "#1C1C22")
    elif kind == "idea-c":
        p.fillRect(r, QColor("#0E3B2E"))
        p.setPen(QPen(QColor(GOLD), 3))
        for a in range(0, 181, 12):
            from math import cos, radians, sin
            p.drawLine(QPointF(250, 430), QPointF(250 + 210 * cos(radians(a)), 430 - 210 * sin(radians(a))))
        text(470, 90, 62, "Nochevieja")
        text(570, 40, 26, "31 · 12 · 23:00 h", GOLD)
    else:
        g = QLinearGradient(0, 0, 0, 700)
        g.setColorAt(0, QColor("#4B3A60" if n >= 1 else "#12162A"))
        g.setColorAt(.6, QColor("#1B2342" if n >= 1 else "#12162A"))
        g.setColorAt(1, QColor("#0F1430" if n >= 1 else "#12162A"))
        p.fillRect(r, g)
        if n >= 1:
            p.setPen(Qt.NoPen)
            for x, y, s in ((52, 66, 22), (120, 34, 13), (405, 58, 28), (452, 140, 16), (38, 190, 14), (468, 250, 20)):
                p.setBrush(QColor(255, 255, 255, 34))
                p.drawEllipse(QPointF(x, y), s, s)
        if n >= 2:
            p.save()
            p.translate(250, 236)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(GOLD), 2))
            p.drawEllipse(QPointF(0, 0), 165, 165)
            for i in range(60):
                p.setPen(QPen(QColor(GOLD), 4 if i % 5 == 0 else 1.4))
                p.drawLine(QPointF(0, -152), QPointF(0, -115 if i % 5 == 0 else -134))
                p.rotate(6)
            p.setPen(QPen(QColor(GOLD), 6, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(0, 0), QPointF(0, -108))
            p.drawLine(QPointF(0, 0), QPointF(-30, -70))
            p.restore()
        if n >= 3:
            text(410, 90, 78, "Nochevieja")
        if n >= 4:
            text(512, 40, 27, "31 de diciembre · 23:00 h")
            text(552, 40, 27, "Sala Aurora")
        if n >= 5:
            text(606, 40, 24, "25 € con copa", GOLD)
    p.end()
    ba = QByteArray()
    b = QBuffer(ba)
    b.open(QIODevice.WriteOnly)
    img.save(b, "PNG")
    return bytes(ba)
