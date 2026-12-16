"""VECTOR: exportar a EPS, PS y DXF (vector_export).

No hay Ghostscript en el equipo: el PostScript se comprueba con un intérprete mínimo de los operadores que
escribe vector_export (prólogo de abreviaturas, trazados, recortes, degradados con shfill, imágenes) que lo
pinta con QPainter, y se compara con lo que pinta vector_render en la misma mesa."""
import base64
import os
import re
import sys
import tempfile
import unittest
import zlib

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen,  # noqa: E402
                           QRadialGradient, QTransform)
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_export as VX  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_render as VR  # noqa: E402

_TOK = re.compile(r"<<|>>|\[|\]|\([^)]*\)|/[^\s\[\]<>/()]+|[^\s\[\]<>/()]+")


def _num(t):
    try:
        return float(t)
    except ValueError:
        return None


def _parse(tokens, i):
    """Un valor desde tokens[i] → (valor, siguiente)."""
    t = tokens[i]
    if t == "[":
        out, i = [], i + 1
        while tokens[i] != "]":
            v, i = _parse(tokens, i)
            out.append(v)
        return out, i + 1
    if t == "<<":
        d, i = {}, i + 1
        while tokens[i] != ">>":
            k = tokens[i][1:]
            v, i = _parse(tokens, i + 1)
            d[k] = v
        return d, i + 1
    n = _num(t)
    return (n if n is not None else t), i + 1


def _color(comps):
    if len(comps) == 4:
        c, m, y, k = comps
        return QColor.fromRgbF((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return QColor.fromRgbF(*comps)


def render_ps(text: str, page: int, scale: float) -> QImage:
    """Pinta la página `page` (desde 1) del PostScript de vector_export."""
    pages = re.split(r"^%%Page: .*$", text, flags=re.M)
    bb = re.search(r"%%HiResBoundingBox: 0 0 ([\d.]+) ([\d.]+)", text)
    body = pages[page]
    ps = re.search(r"/PageSize \[([\d.]+) ([\d.]+)\]", body)
    W, H = (float(ps.group(1)), float(ps.group(2))) if ps else (float(bb.group(1)), float(bb.group(2)))
    img = QImage(int(round(W * scale)), int(round(H * scale)), QImage.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setTransform(QTransform(scale, 0, 0, -scale, 0, H * scale))
    lines = body.split("\n")
    stack, path, color = [], QPainterPath(), QColor("black")
    pen = {"w": 1.0, "J": 0, "j": 0, "d": []}
    k = 0
    while k < len(lines):
        line = lines[k]
        k += 1
        if not line.strip() or line.startswith("%"):
            continue
        if line.endswith(" image"):
            data = []
            while not lines[k].endswith("~>"):
                data.append(lines[k])
                k += 1
            data.append(lines[k][:-2])
            k += 1
            d, _ = _parse(_TOK.findall(line), 0)
            raw = zlib.decompress(base64.a85decode("".join(data)))
            w, h = int(d["Width"]), int(d["Height"])
            n = len(raw) // (w * h)
            arr = np.frombuffer(raw, np.uint8).reshape(h, w, n)
            if n == 4:
                c, m, y, kk = [arr[..., i].astype(float) / 255 for i in range(4)]
                arr = (np.stack([(1 - c) * (1 - kk), (1 - m) * (1 - kk), (1 - y) * (1 - kk)], -1) * 255).astype(np.uint8)
            arr = np.ascontiguousarray(arr)
            q = QImage(arr.data, w, h, w * 3, QImage.Format_RGB888).copy()
            p.drawImage(QRectF(0, 0, 1, 1), q)
            continue
        toks = _TOK.findall(line)
        args = []
        i = 0
        while i < len(toks):
            t = toks[i]
            if t in ("[", "<<"):
                v, i = _parse(toks, i)
                args.append(v)
                continue
            n = _num(t)
            if n is not None or t.startswith("/") or t.startswith("("):
                args.append(n if n is not None else t)
                i += 1
                continue
            i += 1
            if t == "q":
                p.save()
                stack.append((QColor(color), dict(pen)))
            elif t == "Q":
                p.restore()
                color, pen = stack.pop()
            elif t == "cm":
                a, b, c, d, e, f = args.pop()
                p.setTransform(QTransform(a, b, c, d, e, f) * p.transform())
            elif t == "translate":
                ty, tx = args.pop(), args.pop()
                p.setTransform(QTransform(1, 0, 0, 1, tx, ty) * p.transform())
            elif t == "scale":
                sy, sx = args.pop(), args.pop()
                p.setTransform(QTransform(sx, 0, 0, sy, 0, 0) * p.transform())
            elif t == "m":
                y, x = args.pop(), args.pop()
                path.moveTo(x, y)
            elif t == "l":
                y, x = args.pop(), args.pop()
                path.lineTo(x, y)
            elif t == "c":
                v = args[-6:]
                del args[-6:]
                path.cubicTo(QPointF(v[0], v[1]), QPointF(v[2], v[3]), QPointF(v[4], v[5]))
            elif t == "h":
                path.closeSubpath()
            elif t == "re":
                v = args[-4:]
                del args[-4:]
                path.addRect(QRectF(*v))
            elif t in ("f", "f*"):
                path.setFillRule(Qt.OddEvenFill if t == "f*" else Qt.WindingFill)
                p.fillPath(path, color)
                path = QPainterPath()
            elif t in ("W", "W*"):
                path.setFillRule(Qt.OddEvenFill if t == "W*" else Qt.WindingFill)
                p.setClipPath(path, Qt.IntersectClip)
            elif t == "n":
                path = QPainterPath()
            elif t in ("S", "strokepath"):
                qp = QPen(color, pen["w"])
                qp.setCapStyle([Qt.FlatCap, Qt.RoundCap, Qt.SquareCap][int(pen["J"])])
                qp.setJoinStyle([Qt.MiterJoin, Qt.RoundJoin, Qt.BevelJoin][int(pen["j"])])
                if pen["d"]:
                    qp.setDashPattern([v / max(pen["w"], 1e-3) for v in pen["d"]])
                if t == "S":
                    p.strokePath(path, qp)
                    path = QPainterPath()
                else:
                    from PySide6.QtGui import QPainterPathStroker
                    st = QPainterPathStroker(qp)
                    path = st.createStroke(path)
            elif t == "w":
                pen["w"] = args.pop()
            elif t in ("J", "j", "M"):
                v = args.pop()
                if t != "M":
                    pen[t] = v
            elif t == "d":
                args.pop()
                pen["d"] = args.pop()
            elif t in ("rg", "k"):
                n = 3 if t == "rg" else 4
                color = _color(args[-n:])
                del args[-n:]
            elif t == "shfill":
                sh = args.pop()
                fn = sh["Function"]
                parts = fn["Functions"] if fn["FunctionType"] == 3 else [fn]
                bounds = [0.0] + list(fn.get("Bounds", [])) + [1.0]
                stops = []
                for j, part in enumerate(parts):
                    stops.append((bounds[j], _color(part["C0"])))
                    stops.append((bounds[j + 1], _color(part["C1"])))
                co = sh["Coords"]
                if sh["ShadingType"] == 2:
                    g = QLinearGradient(co[0], co[1], co[2], co[3])
                else:
                    g = QRadialGradient(QPointF(co[3], co[4]), co[5], QPointF(co[0], co[1]))
                g.setStops(stops)
                p.fillRect(QRectF(-1e4, -1e4, 2e4, 2e4), QBrush(g))
            elif t in ("setcolorspace", "begin", "end", "showpage", "setpagedevice", "setmiterlimit"):
                args.clear()
    p.end()
    return img


def _arr(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_RGB888)
    a = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(img.height(), img.bytesPerLine())
    return a[:, :img.width() * 3].reshape(img.height(), img.width(), 3).astype(np.int16)


def _png_data(rgba: np.ndarray) -> str:
    import cv2
    ok, buf = cv2.imencode(".png", cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()


def scene() -> dict:
    d = VM.new_document(400, 300, "Prueba")
    d["artboards"][0]["bg"] = "#F4F1EA"
    lay = VM.layers(d)[0]["children"]
    lay.append(VM.rect(20, 20, 160, 100, rx=12, st=VM.style(fill="#1E6FD9", stroke="#05070F", stroke_w=4)))
    grad = {"type": "linear", "x1": 0, "y1": 0, "x2": 1, "y2": 0,
            "stops": [{"o": 0, "c": "#FF0066"}, {"o": 0.5, "c": "#FFD400"}, {"o": 1, "c": "#00B3A4"}]}
    lay.append(VM.rect(200, 20, 180, 100, st=VM.style(fill=grad)))
    rad = {"type": "radial", "cx": 0.5, "cy": 0.5, "r": 0.5, "fx": 0.4, "fy": 0.4,
           "stops": [{"o": 0, "c": "#FFFFFF"}, {"o": 1, "c": "#5B2A86"}]}
    e = VM.ellipse(90, 200, 60, 50, st=VM.style(fill=rad))
    e["transform"] = [1, 0, 0.3, 1, -50, 0]        # sesgada: la matriz pasa al EPS
    lay.append(e)
    dash = VM.line(170, 160, 380, 160, st=VM.style(stroke="#D62828", stroke_w=6, dash=[18, 10]))
    dash["style"]["cap"] = "round"
    lay.append(dash)
    lay.append(VM.text("Hola", 200, 270, st=VM.style(fill="#222222"), size=56, family="Arial"))
    base = VM.ellipse(320, 230, 60, 50, st=VM.style(fill="#7FB800"))
    cl = VM.rect(260, 180, 60, 120, st=VM.style(fill="#0D3B66"))
    cl["clip"] = True                                # recortado a la base
    lay += [base, cl]
    return d


class EpsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def compare(self, doc, path, board=0, page=1, tol=3.0):
        with open(path, encoding="ascii") as f:
            text = f.read()
        got = _arr(render_ps(text, page, 1 / VX.PT_PER_PX))
        ref = _arr(VR.render_image(doc, board))
        h, w = min(got.shape[0], ref.shape[0]), min(got.shape[1], ref.shape[1])
        diff = np.abs(got[:h, :w] - ref[:h, :w])
        self.assertLess(diff.mean(), tol, f"diferencia media {diff.mean():.2f}")
        self.assertLess((diff.max(axis=2) > 60).mean(), 0.02)
        return text

    def test_same_drawing_as_vector_render(self):
        doc = scene()
        outs, rep = VX.export(doc, os.path.join(self.dir, "a.eps"))
        self.assertEqual(outs, [os.path.join(self.dir, "a.eps")])
        text = self.compare(doc, outs[0])
        self.assertTrue(text.startswith("%!PS-Adobe-3.0 EPSF-3.0"))
        self.assertIn("%%BoundingBox: 0 0 300 225", text)              # 400 × 300 px a 72/96
        self.assertEqual(text.count("shfill"), 2)                      # degradados nativos
        self.assertEqual(rep.gradients, 2)
        self.assertNotIn("show", text.replace("showpage", ""))        # el texto va en contornos
        self.assertEqual(text.count(" q") + text.count("\nq"), text.count(" Q") + text.count("\nQ"))

    def test_symmetry_mask_and_image(self):
        doc = VM.new_document(300, 200, "Más")
        lay = VM.layers(doc)[0]["children"]
        g = VM.group([VM.rect(160, 20, 40, 60, st=VM.style(fill="#E07A5F"))], name="sim")
        g["symmetry"] = {"mode": "v", "cx": 150, "cy": 100}
        lay.append(g)
        r = VM.rect(20, 100, 120, 80, st=VM.style(fill="#3D405B"))
        mk = VM.ellipse(80, 140, 40, 30, st=VM.style(fill="#000000"))
        mk["invert"] = True
        r["mask"] = mk                                                  # máscara de forma invertida: un agujero
        lay.append(r)
        rgba = np.zeros((40, 60, 4), np.uint8)
        rgba[..., 0], rgba[..., 3] = 200, 0
        rgba[5:35, 10:50, 3] = 255                                      # con transparencia alrededor
        lay.append(VM.image(_png_data(rgba), 180, 110, 90, 60))
        outs, rep = VX.export(doc, os.path.join(self.dir, "b.eps"))
        self.compare(doc, outs[0])
        self.assertEqual(rep.images, 1)

    def test_boards_files_pages_and_cmyk(self):
        doc = scene()
        doc["artboards"].append(VM.artboard(500, 0, 200, 100, "Reverso / 2", "#000000"))
        VM.layers(doc)[0]["children"].append(VM.rect(520, 20, 50, 50, st=VM.style(fill="#FFCC00")))
        outs, _ = VX.export(doc, os.path.join(self.dir, "c.eps"))
        self.assertEqual([os.path.basename(o) for o in outs], ["c-Mesa de trabajo 1.eps", "c-Reverso _ 2.eps"])
        self.compare(doc, outs[1], board=1)
        outs, _ = VX.export(doc, os.path.join(self.dir, "c.ps"))
        with open(outs[0], encoding="ascii") as f:
            text = f.read()
        self.assertEqual(text.count("%%Page:"), 2)
        self.assertNotIn("EPSF", text)
        self.compare(doc, outs[0], board=1, page=2)
        outs, _ = VX.export(doc, os.path.join(self.dir, "k.eps"), boards=[0], cmyk=True)
        with open(outs[0], encoding="ascii") as f:
            text = f.read()
        body = text.split("%%EndProlog")[1]
        self.assertNotIn(" rg\n", body)
        self.assertIn(" k\n", body)
        self.assertIn("/DeviceCMYK", body)
        self.compare(doc, outs[0], tol=6.0)                             # la fórmula simple, sin perfil

    def test_variable_width_and_effects(self):
        doc = VM.new_document(300, 160, "Ancho")
        ln = VM.path([{"nodes": [VM.corner(30, 80), VM.corner(270, 80)], "closed": False}],
                     st=VM.style(stroke="#1D3557", stroke_w=40))
        ln["style"]["width"] = [[0, 0.1], [0.5, 1.0], [1, 0.1]]      # huso: fino, grueso, fino
        ln["style"]["fill"] = None
        doc_l = VM.layers(doc)[0]["children"]
        doc_l.append(ln)
        sq = VM.rect(20, 10, 40, 40, st=VM.style(fill="#E63946"))
        sq["fx"] = [{"type": "shadow", "on": True}]
        doc_l.append(sq)
        outs, rep = VX.export(doc, os.path.join(self.dir, "w.eps"))
        with open(outs[0], encoding="ascii") as f:
            text = f.read()
        body = text.split("%%EndProlog")[1]
        self.assertNotIn(" S\n", body)                                  # el huso no es un trazo uniforme
        self.assertTrue(any("efectos de apariencia" in k for k in rep.ignored))
        got = _arr(render_ps(text, 1, 1 / VX.PT_PER_PX))
        self.assertLess(got[80, 40].sum(), got[80, 150].sum() + 400)    # existe en los extremos…
        self.assertEqual(tuple(got[62, 150]), (29, 53, 87))             # …y es gruesa en el centro
        self.assertEqual(tuple(got[62, 40]), (255, 255, 255))           # pero no en el extremo
        outs, _ = VX.export(doc, os.path.join(self.dir, "w.dxf"))
        (closed, _pts), = read_dxf(outs[0])["C_1D3557"]                 # en DXF, su contorno cerrado
        self.assertTrue(closed)

    def test_report_and_errors(self):
        doc = scene()
        VM.layers(doc)[0]["children"][0]["opacity"] = 0.5
        _, rep = VX.export(doc, os.path.join(self.dir, "r.eps"))
        self.assertIn("opacidad (PostScript no tiene transparencias)", rep.ignored)
        self.assertIn("trazados", rep.summary())
        with self.assertRaises(ValueError):
            VX.export(doc, os.path.join(self.dir, "r.ai"))
        empty = VM.new_document()
        empty["artboards"] = []
        with self.assertRaises(ValueError):
            VX.export(empty, os.path.join(self.dir, "r.eps"))


def read_dxf(path):
    """→ {capa: [(cerrada, [(x, y)…])]} de las polilíneas."""
    with open(path, encoding="ascii") as f:
        v = f.read().split("\n")
    pairs = list(zip(v[0::2], v[1::2]))
    out, cur, layer, closed = {}, None, None, False
    i = 0
    while i < len(pairs):
        code, val = pairs[i][0].strip(), pairs[i][1].strip()
        if code == "0" and val == "POLYLINE":
            cur = []
            j = i + 1
            while pairs[j][0].strip() != "0":
                if pairs[j][0].strip() == "8":
                    layer = pairs[j][1].strip()
                if pairs[j][0].strip() == "70":
                    closed = pairs[j][1].strip() == "1"
                j += 1
            out.setdefault(layer, []).append((closed, cur))
            i = j
            continue
        if code == "0" and val == "VERTEX" and cur is not None:
            x = y = None
            j = i + 1
            while pairs[j][0].strip() != "0":
                if pairs[j][0].strip() == "10":
                    x = float(pairs[j][1])
                if pairs[j][0].strip() == "20":
                    y = float(pairs[j][1])
                j += 1
            cur.append((x, y))
            i = j
            continue
        i += 1
    return out


class DxfTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_mm_layers_and_clip(self):
        doc = scene()
        outs, rep = VX.export(doc, os.path.join(self.dir, "a.dxf"))
        self.assertEqual(len(outs), 1)
        ents = read_dxf(outs[0])
        (closed, pts), = ents["C_1E6FD9"]                               # el rectángulo azul, en mm y con y arriba
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.assertTrue(closed)
        self.assertAlmostEqual(min(xs), 20 * VX.MM_PER_PX, places=2)
        self.assertAlmostEqual(max(xs), 180 * VX.MM_PER_PX, places=2)
        self.assertAlmostEqual(max(ys), (300 - 20) * VX.MM_PER_PX, places=2)
        self.assertIn("C_D62828", ents)                                 # la línea, por su trazo
        self.assertFalse(ents["C_D62828"][0][0])
        self.assertGreaterEqual(len(ents["C_222222"]), 4)               # el texto, en contornos
        self.assertIn("degradado (en DXF, su color medio)", rep.ignored)
        (_, clip_pts), = ents["C_0D3B66"]                               # recortado a la elipse de la base
        self.assertGreater(min(p[1] for p in clip_pts), (300 - 280.5) * VX.MM_PER_PX)

    def test_boards_separate_or_together(self):
        doc = scene()
        doc["artboards"].append(VM.artboard(500, 0, 200, 100, "Reverso", "#FFFFFF"))
        rgba = np.full((10, 10, 4), 255, np.uint8)
        VM.layers(doc)[0]["children"].append(VM.image(_png_data(rgba), 520, 10, 50, 50))
        outs, rep = VX.export(doc, os.path.join(self.dir, "b.dxf"))
        self.assertEqual(len(outs), 2)
        self.assertIn("imagen o pintura (no va en DXF)", rep.ignored)
        outs, _ = VX.export(doc, os.path.join(self.dir, "t.dxf"), separate=False)
        self.assertEqual(len(outs), 1)
        self.assertEqual(len(read_dxf(outs[0])["MESAS"]), 2)


if __name__ == "__main__":
    unittest.main()
