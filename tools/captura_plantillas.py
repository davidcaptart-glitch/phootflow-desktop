"""Hoja de la muestra de plantillas, con el GRAPHICS de verdad (sin abrir ventanas en la pantalla):

    python tools/captura_plantillas.py <carpeta>      # PlantillasMuestra.png
    python tools/captura_plantillas.py miniaturas     # las que vienen hechas (assets/graphics/miniaturas): al cambiar «Equipo de la temporada»
"""
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def wait(app, s):
    t = time.time() + s
    while time.time() < t:
        app.processEvents()
        time.sleep(.02)


def program(app):
    """Capturas del programa: «Mis plantillas» y el lienzo con una plantilla usada, en la principal y en la historia."""
    import graphics
    import graphics_mytemplates as GT
    import graphics_mytemplates_ui as GTU
    import graphics_versions as GV
    import template_kit as K
    import theme
    K.register_fonts()
    app.setStyleSheet(theme.QSS)
    GT.CATALOG_DIRS = [K.OUT]
    v = graphics.GraphicsView(tempfile.mkdtemp())
    v.resize(1680, 1000)
    v.show()
    wait(app, 1)
    out = []
    dlg = GTU.LibraryDialog(v)
    dlg.resize(1240, 720)
    dlg.show()
    for r in range(dlg.folders.count()):                                                     # la carpeta del catálogo, si no sale la primera
        dlg.folders.setCurrentRow(r)
        if dlg.grid.count() >= 6:
            break
    wait(app, 4)
    out.append(("«Mis plantillas», con la muestra dentro", dlg.grab().toImage()))
    dlg.close()
    ts = {t["id"]: t for t in GT.catalog()}
    for tid, pick, vid in (("deporte-partido-derbi", "Palabra grande", None), ("celebracion-cumple-ballena", "Ballena", "story"), ("celebracion-bodas-oro", "Nombres", "square")):
        t = ts[tid]
        d = GT.fill(t, {"photo": os.path.join(K.OUT, K.load("recetas")[tid].get("photo") or "")} if K.load("recetas")[tid].get("photo") else {})
        v.load_design(d)
        v.open_editor()
        if vid:
            GV.activate(v.d, vid)
            v.canvas.set_page()
            v.rebuild()
        wait(app, .5)
        e = next(x for x in v.d["elements"] if x["name"] == pick and not x.get("hidden"))
        v.canvas.scene().clearSelection()
        v.items[e["id"]].setSelected(True)
        v.canvas.fit()
        wait(app, 4)
        out.append((f"{t['name']} · {K.SIZES[vid or 'post'][0]} · elegido: {pick}", v.grab().toImage()))
    return out


def sheet(shots, path):
    import graphics_engine as G
    import template_check as TC
    import template_kit as K
    W, M, gap = 2740, 70, 34
    recipes, comps, styles = K.load("recetas"), K.load("composiciones"), K.load("estilos")
    row, head = 900, 120
    H = 296 + 6 * (row + head) + 2 * 880 + 130
    im = QImage(W, H, QImage.Format_RGB32)
    im.fill(QColor("#15171C"))
    p = QPainter(im)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)

    def write(x, y, text, size, color="#F2F3F7", bold=False, w=W - 2 * M):
        f = QFont("Segoe UI")
        f.setPixelSize(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(x, y, w, size * 2), Qt.AlignLeft | Qt.AlignTop, text)
    write(M, 60, "Plantillas de GRAPHICS · muestra de estilo", 62, bold=True)
    write(M, 150, "Seis diseños propios, cada uno en post 4:5, cuadrado, historia y A3. Todo editable, sin bloqueos. Personas, equipos y nombres, inventados.", 32, "#AEB4C2")
    write(M, 196, "En la historia se deja libre arriba y abajo a propósito: ahí Instagram pone el nombre de la cuenta y los botones.", 32, "#AEB4C2")
    y, cache = 296, G.ImageCache()
    for r in recipes.values():
        d = K.with_examples(K.build(r, comps, styles), r)
        write(M, y + 14, f"{r['name']}", 42, bold=True)
        write(M, y + 68, f"{r['trade']} · estilo «{styles[r['style']]['name']}» · {comps[r['composition']]['name'].lower()}", 28, "#AEB4C2")
        x = M
        for z in K.SIZES:
            v = TC.version(d, z)
            h = row - 30 if z != "square" else 690
            k = h / v["h"]
            g = G.render_image(v, cache, k * 2, True)
            p.drawImage(QRectF(x, y + head, v["w"] * k, h), g)
            x += v["w"] * k + gap
        y += row + head
    write(M, y + 14, "En el programa", 42, bold=True)
    y += 90
    w = (W - 2 * M - gap) / 2
    for i, (cap, g) in enumerate(shots):
        x, yy = M + (i % 2) * (w + gap), y + (i // 2) * 880
        s = min(w / g.width(), 790 / g.height())
        write(x, yy, cap, 28, "#AEB4C2", w=w)
        p.drawImage(QRectF(x, yy + 44, g.width() * s, g.height() * s), g)
    p.end()
    im.save(path)
    print(path, im.width(), im.height())


def thumbs() -> None:
    """Las miniaturas que cuestan de pintar, hechas con el programa de verdad."""
    import graphics_engine as G
    import graphics_home as GH
    for n in G.TEMPLATES:
        if n.startswith("Equipo de la temporada"):
            os.makedirs(os.path.dirname(GH._ready_thumb(n)), exist_ok=True)
            print(GH._ready_thumb(n), GH.template_thumb(n, 380, True).save(GH._ready_thumb(n), "JPG", 88))


if __name__ == "__main__":
    a = QApplication([])
    if sys.argv[1] == "miniaturas":
        thumbs()
        sys.stdout.flush()
        sys.exit(0)
    got = program(a)
    os.makedirs(sys.argv[1], exist_ok=True)
    sheet(got, os.path.join(sys.argv[1], "PlantillasMuestra.png"))
    sys.stdout.flush()
