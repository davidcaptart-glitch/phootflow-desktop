"""Mide MOTION a 1080p con un rótulo dibujado (logo, título y cartel) y, con una carpeta, guarda sus imágenes.

    python tools/medir_motion.py [carpeta]"""
import os
import statistics
import sys
import time
from fractions import Fraction as F

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))


def scene():
    """«Marea Alta»: un logo de tres piezas que entra deslizando, el título letra a letra y un cartel."""
    import motion.model as M
    import motion.ops as O
    import vector_geom as VG
    import vector_model as VM
    import vector_svg as VS
    doc = M.new_project("Rótulo Marea Alta")
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300" viewBox="-80 -80 160 160"><circle r="74" fill="#0f2f55"/>'
           '<circle cy="-14" r="30" fill="#ffc36b"/><path d="M-66 8q22-20 44 0t44 0 44 0V30A74 74 0 0 1-66 30Z" fill="#3fa7e8"/>'
           '<path d="M-60 34q20-16 40 0t40 0 40 0Q40 74 0 74T-60 34Z" fill="#e9f6ff"/></svg>')
    vec, _ = VS.parse_svg(svg, untrusted=True)
    band = O.add_shape(doc, "rect", F(3, 5), F(4), w=820, h=190, x=560, y=745, fill="#0B1A30DC")
    O.set_move(doc, [band["id"]], "in", "slide", dur=0.6)
    title = O.add_text(doc, "Marea Alta", F(18, 25), F(97, 25), size=88, font="Arial")
    title["base"]["pos"] = [905, 815]
    O.set_move(doc, [title["id"]], "in", "letters", dur=1.2)
    sub = O.add_text(doc, "Tres días junto al mar", F(1), F(90, 25), size=42, bold=False, font="Arial")
    sub["base"]["pos"] = [890, 890]
    O.set_move(doc, [sub["id"]], "in", "fade", dur=0.6)
    parts = []
    for n in vec["children"]:
        n["transform"] = VG.mul(vec.get("transform") or VM.IDENTITY, n.get("transform") or VM.IDENTITY)
        c = O.add_node(doc, n, [0, 0, 300, 300], F(1, 5), F(22, 5))
        parts.append(c["id"])
    g = O.group(doc, parts, 0, "Logo")
    O.set_value(doc, g["id"], "size", 0, 270 / g["w"])
    O.set_value(doc, g["id"], "pos", 0, [420, 840])
    O.set_move(doc, [g["id"]], "in", "slide", dur=1.2, ease="bounce", dist=270)
    O.add_key(doc, g["id"], "rot", F(1, 5))
    O.set_value(doc, g["id"], "rot", F(7, 5), 360)
    for c in doc["layers"]:
        if c["kind"] == "group" or c["parent"] == "":
            O.set_move(doc, [c["id"]], "out", "fade", dur=0.4)
    return doc


def main():
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication([])  # noqa: F841
    import motion.model as M
    import motion.paint as P
    doc = scene()
    n = M.frames(doc)
    for name, w, h in (("1080p", 1920, 1080), ("vista 960", 960, 540)):
        p = P.Painter()
        runs = []
        for _ in range(2):
            ms = []
            for i in range(n):
                a = time.perf_counter()
                p.frame(doc, F(i) / M.fps_of(doc), w, h)
                ms.append((time.perf_counter() - a) * 1000)
            runs.append(sorted(ms))
        for what, ms in zip(("primera pasada", "ya preparado"), runs):
            print(f"{name:10} {what:15} mediana {statistics.median(ms):5.1f} ms · p95 {ms[int(len(ms) * .95)]:5.1f} · peor {ms[-1]:5.1f}")
    a = time.perf_counter()
    for i in range(20):
        p.rgba(doc, F(i, 25), 1920, 1080)
    print(f"exportar   con transparencia {(time.perf_counter() - a) * 50:.1f} ms por imagen")
    if len(sys.argv) > 1:
        os.makedirs(sys.argv[1], exist_ok=True)
        for t in (F(8, 25), F(12, 25), F(20, 25), F(27, 25), F(2)):
            p.frame(doc, t).save(os.path.join(sys.argv[1], f"motor_{float(t):.2f}.png"))
    return doc


if __name__ == "__main__":
    main()
