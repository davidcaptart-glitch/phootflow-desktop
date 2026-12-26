"""Cómo se ven las plantillas dentro de GRAPHICS (sin enseñar ventanas): `python tools/captura_catalogo.py <png>`."""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main(path):
    import graphics
    import graphics_mytemplates as GT
    import graphics_mytemplates_ui as GTU
    import theme
    app = QApplication([])
    app.setStyleSheet(theme.QSS)

    def wait(s):
        t = time.time() + s
        while time.time() < t:
            app.processEvents()
            time.sleep(.02)

    def show(w, x, y, s=2.0):
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.resize(x, y)
        w.show()
        wait(s)
        return w.grab().toImage()
    v = graphics.GraphicsView(tempfile.mkdtemp())
    shots, ts = [], {t["id"]: t for t in GT.catalog()}
    show(v, 1500, 900, .5)
    v.open_editor()
    lib = GTU.LibraryDialog(v)
    shots.append(("Mis plantillas: tuyas y del catálogo, por oficio", show(lib, 1200, 760, 4)))
    row = next(i for i in range(lib.folders.count()) if lib.folders.item(i).text().startswith("Marca y negocio"))
    lib.folders.setCurrentRow(row)
    lib.use_box.setCurrentIndex(0)
    shots.append(("Un oficio: Marca y negocio local, con el filtro por uso arriba", show(lib, 1200, 760, 3)))
    lib.close()
    for tid, cap in (("deporte-partido-derbi", "La ficha: cada texto con su nombre y las cuatro medidas"), ("documento-factura-limpia", "La factura, con su aviso de modelo para rellenar")):
        dlg = GTU.UseDialog(v, ts[tid])
        shots.append((cap, show(dlg, 1200, 760, 1.5)))
        dlg.create()
        wait(1)
        v.canvas.fit()
        shots.append((f"En el lienzo: {ts[tid]['name']}", show(v, 1500, 900, 2)))
    W, gap = 2740, 40
    w = (W - 3 * gap) / 2
    rows = [shots[i:i + 2] for i in range(0, len(shots), 2)]
    hs = [max(g.height() * w / g.width() for _c, g in r) + 90 for r in rows]
    im = QImage(W, int(sum(hs)) + 40, QImage.Format_RGB32)
    im.fill(QColor("#15171C"))
    p = QPainter(im)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    f = QFont("Segoe UI")
    f.setPixelSize(32)
    p.setFont(f)
    p.setPen(QColor("#F2F3F7"))
    y = 30
    for r, h in zip(rows, hs):
        for n, (cap, g) in enumerate(r):
            x = gap + n * (w + gap)
            p.drawText(QRectF(x, y, w, 46), Qt.AlignVCenter, cap)
            p.drawImage(QRectF(x, y + 52, w, g.height() * w / g.width()), g)
        y += h
    p.end()
    im.save(path)
    print(path, im.width(), im.height())
    v.shutdown()


if __name__ == "__main__":
    main(sys.argv[1])
