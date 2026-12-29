"""Plantillas de GRAPHICS desde la biblioteca de datos (template_kit).

    python tools/plantillas.py revisar [lote]     # las recetas, medida por medida («deporte1»: solo las de ese lote)
    python tools/plantillas.py hoja <lote> <png>  # las del lote en sus cuatro medidas, con el pintor de GRAPHICS
    python tools/plantillas.py cuenta             # cuántas plantillas y cuántos usos distintos
    python tools/plantillas.py crear [lote]       # escribe los archivos de assets/graphics/plantillas (`FILES`) y las miniaturas (las de ese lote)
"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import template_check as TC  # noqa: E402
import template_kit as K  # noqa: E402

MINI = 360                                                                                  # el doble de lo que ocupa en «Mis plantillas»
FILES = {"deporte_celebraciones": ("sports", "celebration"), "retrato_noche_comida_producto": ("portrait", "nightlife", "food", "product"),
         "casas_marca_moda_rotulos_dtf": ("real-estate", "brand", "fashion", "signage", "dtf-production")}      # uno por tanda


def review(lot: str = "") -> int:
    recipes, comps, styles = K.load("recetas"), K.load("composiciones"), K.load("estilos")
    bad = 0
    for r in recipes.values():
        if not r["file"].endswith(lot):
            continue
        found = TC.review(r, comps, styles)
        bad += sum(f["level"] == "error" for f in found)
        print(f"{r['name']}: " + ("bien" if not found else f"{len(found)} avisos"))
        for f in found:
            print(f"   [{f['level']}] {f['size'] or 'todas'} · {f['name']}: {f['text']}")
    same = TC.twins({r["id"]: K.build(r, comps, styles) for r in recipes.values()})
    for a, b, q in same:
        print(f"   [error] {a} y {b} son la misma plantilla ({q:.0%})")
    return bad + len(same)


def catalog(name: str) -> dict:
    comps, styles = K.load("composiciones"), K.load("estilos")
    return {"format": "phootflow-graphics-template-catalog", "version": 1, "trade": "",
            "templates": [K.entry(r, comps, styles) for r in K.load("recetas").values() if r["space"] in FILES[name]]}


def create(lot: str = "") -> None:
    """Los archivos de datos y las miniaturas, estas con la foto de ejemplo puesta."""
    import graphics_engine as G
    cache, comps, styles = G.ImageCache(), K.load("composiciones"), K.load("estilos")
    os.makedirs(os.path.join(K.OUT, "miniaturas"), exist_ok=True)
    for r in K.load("recetas").values():
        if r["file"].endswith(lot):
            d = K.with_examples(K.build(r, comps, styles), r)
            G.render_image(d, cache, MINI / d["w"], True).save(os.path.join(K.OUT, "miniaturas", r["id"] + ".jpg"), "JPG", 86)
    for name in FILES:
        path = os.path.join(K.OUT, name + ".json")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(catalog(name), f, ensure_ascii=False, separators=(",", ":"))
        print(path, f"{os.path.getsize(path) // 1024} KB")


def sheet(lot: str, path: str) -> None:
    """La hoja de capturas de un lote: una fila por plantilla, con su foto de ejemplo."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    import graphics_engine as G
    K.register_fonts()
    rs, cache = [r for r in K.load("recetas").values() if r["file"].endswith(lot)], G.ImageCache()
    H, top, gap, W = 860, 96, 28, 2620
    im = QImage(W, len(rs) * (H + top + gap) + gap, QImage.Format_RGB32)
    im.fill(QColor("#14161F"))
    p = QPainter(im)
    p.setRenderHint(QPainter.Antialiasing)
    for i, r in enumerate(rs):
        y, x = gap + i * (H + top + gap), 40
        f = QFont("Work Sans")
        f.setPixelSize(40)
        p.setFont(f)
        p.setPen(QColor("#F2F3F7"))
        p.drawText(QRectF(x, y, W - 80, top), Qt.AlignVCenter | Qt.AlignLeft, f"{r['name']}   ·   {r['use']}   ·   {r['style']}")
        d = K.with_examples(K.build(r), r)
        for z in K.SIZES:
            v = TC.version(d, z)
            q = (H if z != "square" else 688) / v["h"]
            m = G.render_image(v, cache, q, True)
            p.drawImage(x, y + top, m)
            x += m.width() + gap
    p.end()
    im.save(path)
    print(path, im.width(), im.height())


def count() -> None:
    rs = list(K.load("recetas").values())
    print(f"{len(rs)} plantillas · {len({r['use'] for r in rs})} usos distintos · {len({(r['space'], r['use']) for r in rs})} parejas espacio y uso · "
          f"{len({r['composition'] for r in rs})} composiciones · {len({r['style'] for r in rs})} estilos")


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    what = sys.argv[1] if len(sys.argv) > 1 else "revisar"
    if what == "crear":
        create(*sys.argv[2:3])
    elif what == "hoja":
        sheet(*sys.argv[2:4])
    elif what == "cuenta":
        count()
    else:
        sys.exit(1 if review(*sys.argv[2:3]) else 0)
