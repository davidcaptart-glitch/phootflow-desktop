"""VECTOR: abrir un PDF o un AI como documento nuevo (QtGui, sin ventanas). El lector es `interchange.pdf`.

Aquí va lo que necesita las fuentes de Windows (`installed`, `fit_texts`: cada texto ocupa lo que ocupaba) y la
comprobación: `compare` pinta cada mesa y la compara con la página pintada por PDFium.
"""
from __future__ import annotations

import os

import numpy as np

import vector_model as VM
from interchange import pdf as IP
from interchange.report import Report


def installed() -> dict[str, str]:
    """{clave: familia} de las fuentes del equipo. En el hilo principal."""
    from PySide6.QtGui import QFontDatabase
    out = {}
    for f in QFontDatabase.families():
        name = f.split(" [")[0]
        out.setdefault(IP._key(name), name)
    return out


def fit_texts(doc: dict, rep: Report | None = None) -> None:
    """Ajusta el espaciado para que cada línea mida lo que medía en el PDF, y quita los datos de paso."""
    from PySide6.QtGui import QFontMetricsF
    import vector_render as VR
    loose = 0
    for n, _, _ in VM.walk(doc["root"]):
        run = n.pop("_run", None)
        n.pop("_box", None)
        if not run or n.get("type") != "text":
            continue
        at, txt = run["at"], n["text"]
        if len(txt) < 2 or len(at) != len(txt):
            continue
        fm = QFontMetricsF(VR.text_font(dict(n, tracking=0.0)))
        k = n["size"] / VR._BASE_PX
        own = np.array([fm.horizontalAdvance(txt[:i]) * k for i in range(len(txt))])
        want = np.array(at)
        i = np.arange(len(txt))
        gaps = np.array([txt[:q].count(" ") for q in i], float)
        tr, ws = float(np.dot(i, want - own) / max(1, np.dot(i, i))), 0.0      # px por letra, px por espacio
        if np.abs(own + tr * i - want).max() > .04 * n["size"] and gaps.any():
            A = np.stack([i, gaps], 1).astype(float)
            tr, ws = (float(v) for v in np.linalg.lstsq(A, want - own, rcond=None)[0])
        if abs(tr) * (len(txt) - 1) > .004 * n["size"]:
            n["tracking"] = round(tr / n["size"] * 1000, 2)
            own = own + tr * i
        if abs(ws) > .004 * n["size"]:
            n["word_spacing"] = round(ws / n["size"] * 1000, 2)
            own = own + ws * gaps
        if np.abs(own - want).max() > .12 * n["size"]:
            loose += 1
    if loose and rep is not None:
        rep.changed("Textos", "las letras quedan algo más juntas o separadas en algunas palabras", loose)


def open_pdf(path: str, res_dir: str, pages=None, password=None, texts: str = "auto", progress=None,
             fonts: dict | None = None) -> tuple[dict, Report]:
    doc, rep = IP.read(path, pages, password, texts, installed() if fonts is None else fonts, res_dir, progress)
    fit_texts(doc, rep)
    return VM.normalize(doc), rep


def compare(doc: dict, path: str, pages: list[int], password=None, side: int = 900) -> list[dict]:
    """Por página: `same` = parte de la página que se ve igual (0..1, diferencia ≤ 24 de 255 tras un desenfoque de
    un píxel, que descuenta el suavizado de los bordes), `diff` = diferencia media (0..255) y `ink` = de lo que está
    dibujado en cualquiera de las dos, qué parte coincide."""
    import vector_render as VR
    from PySide6.QtGui import QImage
    out = []
    for i, pg in enumerate(pages):
        b = doc["artboards"][i]
        k = side / max(b["w"], b["h"])
        a = IP.render(path, pg, k, password).astype(float)
        im = VR.render_image(doc, i, k).convertToFormat(QImage.Format_RGB888)
        q = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3]
        q = q.reshape(im.height(), im.width(), 3).astype(float)
        h, w = min(a.shape[0], q.shape[0]), min(a.shape[1], q.shape[1])
        a, q = IP._smooth(a[:h, :w], 1), IP._smooth(q[:h, :w], 1)
        d = np.abs(a - q).max(2)
        ink = (np.abs(a - 255).max(2) > 24) | (np.abs(q - 255).max(2) > 24)
        out.append({"page": pg + 1, "same": float((d <= 24).mean()), "diff": float(np.abs(a - q).mean()),
                    "ink": float((d[ink] <= 24).mean()) if ink.any() else 1.0})
    return out


def is_pdf(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in IP.EXT
