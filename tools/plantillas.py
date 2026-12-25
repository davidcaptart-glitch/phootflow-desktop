"""Plantillas de GRAPHICS desde la biblioteca de datos (template_kit).

    python tools/plantillas.py revisar            # las recetas, medida por medida
    python tools/plantillas.py crear              # escribe assets/graphics/plantillas_muestra/muestra.json
"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import template_check as TC  # noqa: E402
import template_kit as K  # noqa: E402

OUT = os.path.join(K.OUT, "muestra.json")


def review() -> int:
    recipes, comps, styles = K.load("recetas"), K.load("composiciones"), K.load("estilos")
    bad = 0
    for r in recipes.values():
        found = TC.review(r, comps, styles)
        bad += sum(f["level"] == "error" for f in found)
        print(f"{r['name']}: " + ("bien" if not found else f"{len(found)} avisos"))
        for f in found:
            print(f"   [{f['level']}] {f['size'] or 'todas'} · {f['name']}: {f['text']}")
    same = TC.twins({r["id"]: K.build(r, comps, styles) for r in recipes.values()})
    for a, b, q in same:
        print(f"   [error] {a} y {b} son la misma plantilla ({q:.0%})")
    return bad + len(same)


def catalog() -> dict:
    comps, styles = K.load("composiciones"), K.load("estilos")
    return {"format": "phootflow-graphics-template-catalog", "version": 1, "trade": "", "templates": [K.entry(r, comps, styles) for r in K.load("recetas").values()]}


def create() -> None:
    """El archivo de datos y las miniaturas, estas con la foto de ejemplo puesta."""
    import graphics_engine as G
    cache = G.ImageCache()
    os.makedirs(os.path.join(K.OUT, "miniaturas"), exist_ok=True)
    for r in K.load("recetas").values():
        d = K.with_examples(K.build(r), r)
        G.render_image(d, cache, 540 / d["w"], True).save(os.path.join(K.OUT, "miniaturas", r["id"] + ".jpg"), "JPG", 86)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(catalog(), f, ensure_ascii=False, separators=(",", ":"))
    print(OUT, f"{os.path.getsize(OUT) // 1024} KB")


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    what = sys.argv[1] if len(sys.argv) > 1 else "revisar"
    if what == "crear":
        create()
    else:
        sys.exit(1 if review() else 0)
