"""Cartel plano: la letra más parecida y su medida (D-510). Con QtGui y **siempre en el hilo principal** (dar letras a Qt desde otro las estropea).

`rank` compara el dibujo de una línea con las letras que se pueden usar: las 28 de PhootFlow, las que la persona ha bajado con licencia libre y unas pocas de
siempre que estén en el equipo. No dice «es esta»: dice las tres más parecidas. Cualquier otra se elige —y se baja— luego, en el diseño, por el camino de siempre.
`element` hace el texto de GRAPHICS para que su tinta caiga justo donde estaba la del cartel."""
from __future__ import annotations

import os

import cv2
import numpy as np

import flat_poster as FP

SYSTEM = ("Arial", "Georgia", "Times New Roman", "Verdana", "Trebuchet MS", "Impact", "Helvetica", "Helvetica Neue", "Futura", "Avenir Next", "Comic Sans MS")
SIDE = 64
_BOLD: dict = {}


def families(cfg_dir: str = "") -> list[str]:
    from PySide6.QtGui import QFontDatabase

    import graphics_fonts as GF
    out = list(GF.load())
    if cfg_dir:
        try:
            out += _own(cfg_dir)
        except Exception:  # noqa: BLE001 - sin las bajadas se sigue con las de casa
            pass
    out += [f for f in SYSTEM if QFontDatabase.hasFamily(f)]
    return [f for f in dict.fromkeys(out) if QFontDatabase.hasFamily(f)]


def _own(cfg_dir: str) -> list[str]:
    """Las que la persona ha bajado, y las suyas si consta que son libres: una «solo de uso personal» no se propone para un cartel."""
    from PySide6.QtGui import QRawFont

    import graphics_online as GO
    s = GO.Store(cfg_dir)
    meta, mine = GO.font_meta(s), set(GO.user_font_files(s))
    files = [f for f in GO.installed_font_files(s) if f not in mine]
    files += [f for f in mine if (meta.get(os.path.basename(f)) or meta.get(f) or {}).get("lic") == "libre"]
    return sorted({QRawFont(f, 20.0).familyName() for f in files} - {""})


def has_bold(family: str) -> bool:
    if family not in _BOLD:
        from PySide6.QtGui import QFontDatabase
        _BOLD[family] = any(QFontDatabase.bold(family, s) for s in QFontDatabase.styles(family))
    return _BOLD[family]


def _path(family: str, bold: bool, text: str):
    from PySide6.QtGui import QFont, QPainterPath
    f = QFont(family)
    f.setPixelSize(100)
    f.setBold(bold)
    f.setHintingPreference(QFont.PreferNoHinting)
    p = QPainterPath()
    p.addText(0, 0, f, text)
    return p


def _drawn(family: str, bold: bool, text: str) -> np.ndarray | None:
    from PySide6.QtGui import QColor, QImage, QPainter
    p = _path(family, bold, text)
    b = p.boundingRect()
    if b.width() < 2 or b.height() < 2:
        return None
    k = SIDE / b.height()
    q = QImage(max(2, int(b.width() * k) + 1), SIDE + 1, QImage.Format_Grayscale8)
    q.fill(0)
    g = QPainter(q)
    g.setRenderHint(QPainter.Antialiasing)
    g.scale(k, k)
    g.translate(-b.x(), -b.y())
    g.fillPath(p, QColor("white"))
    g.end()
    return np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width()].astype(np.float32) / 255


def sample(bgr: np.ndarray, p: FP.Piece) -> tuple[np.ndarray, str] | None:
    """La línea que mejor sirve para comparar: su tinta a 64 px de alto y lo que pone."""
    lines = p.text.split("\n")
    if len(lines) != len(p.rows) or not p.text.strip():
        return None
    i = max(range(len(lines)), key=lambda n: min(len(lines[n]), 16) - abs(len(lines[n]) - 12) * .01)
    pad = FP.pad_of(p)
    im = FP.crop(bgr, p, pad)
    x0, y0, x1, y1 = (int(round(v + pad)) for v in p.rows[i])
    m, _h, _c = FP.ink(im, (pad * .5, pad * .5, im.shape[1] - pad * .5, im.shape[0] - pad * .5))
    m = m[max(0, y0):max(y0 + 2, y1), max(0, x0):max(x0 + 2, x1)].astype(np.float32)
    if not m.any():
        return None
    k = SIDE / m.shape[0]
    return cv2.resize(m, (max(2, int(m.shape[1] * k)), SIDE + 1), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR), lines[i].strip()


def rank(bgr: np.ndarray, p: FP.Piece, fams: list[str], n: int = 3) -> list[tuple]:
    """Las `n` familias más parecidas: [(familia, negrita, cursiva)…]."""
    got = sample(bgr, p)
    if got is None:
        return [(f, False, False) for f in ("Poppins", "Oswald", "Pacifico") if f in fams][:n] or [(f, False, False) for f in fams[:n]]
    ref, text = got
    ref = cv2.GaussianBlur(ref, (0, 0), 1.2)
    out = []
    for f in fams:
        best = None
        for bold in ((False, True) if has_bold(f) else (False,)):
            c = _drawn(f, bold, text)
            if c is None:
                continue
            far = abs(float(np.log(c.shape[1] / ref.shape[1])))
            c = cv2.GaussianBlur(cv2.resize(c, (ref.shape[1], ref.shape[0]), interpolation=cv2.INTER_AREA), (0, 0), 1.2)
            s = float(np.abs(c - ref).mean()) + .5 * far
            if best is None or s < best[0]:
                best = s, (f, bold, False)
        if best is not None:
            out.append(best)
    return [x for _s, x in sorted(out, key=lambda o: o[0])[:n]]


def element(d: dict, p: FP.Piece) -> dict:
    """El texto de GRAPHICS de una pieza: con su letra, del tamaño que tenía y con la tinta en su sitio, también girada."""
    import graphics_engine as G
    fam, bold, italic = p.font or (p.fonts[0] if p.fonts else ("Poppins", False, False))
    lines = p.text.split("\n")
    rows = p.rows or [(0.0, 0.0, p.w, p.h)]
    sizes = []
    for i, (x0, y0, x1, y1) in enumerate(rows[:len(lines)]):
        b = _path(fam, bold, lines[i].strip()).boundingRect()
        if b.height() < 1 or b.width() < 1:
            continue
        sh, sw = 100 * (y1 - y0) / b.height(), 100 * (x1 - x0) / b.width()
        sizes.append(sw ** .8 * sh ** .2 if len(lines) == len(rows) and .82 < sw / sh < 1.22 else sh)      # el ancho, más de fiar: el alto lo cambia una tilde
    if len(lines) != len(rows) and max(len(lines), len(rows)) > 1:      # marcado a mano, con otras líneas de las que se vieron: manda el ancho
        wide = max(_path(fam, bold, t.strip()).boundingRect().width() for t in lines)
        sizes = [100 * p.w / wide] if wide > 1 else sizes
    size = float(np.median(sizes)) if sizes else (rows[0][3] - rows[0][1]) * 1.3
    el = G.text_el(d, p.text, font=fam, size=round(size, 1), bold=bool(bold), italic=bool(italic), color=p.color, align=p.align, line=1.0, spacing=0.0,
                   x=0.0, y=0.0, w=1e5, h=10.0)
    wide = max(1.0, max(_path(fam, bold, t).boundingRect().right() for t in lines) * size / 100)
    el["w"] = round(wide * 1.06 + size * .4, 1)
    if len(lines) > 1:            # el interlineado: que lo de arriba y lo de abajo caigan en su sitio
        h1 = G.text_outline(el).boundingRect().height()
        el["line"] = 1.2
        h2 = G.text_outline(el).boundingRect().height()
        if abs(h2 - h1) > .01:
            el["line"] = round(min(3.0, max(.6, 1.0 + .2 * (p.h - h1) / (h2 - h1))), 3)
    else:
        el["line"] = 1.15
    el["h"] = round(G.text_height(el), 1)
    b = G.text_outline(el).boundingRect()
    # el punto de la tinta que no se mueve: su borde izquierdo, su centro o el derecho, según la alineación
    at = {"left": (b.left(), -p.w / 2), "right": (b.right(), p.w / 2)}.get(p.align, (b.center().x(), 0.0))
    dx, dy = at[0] - el["w"] / 2, b.center().y() - el["h"] / 2
    ox, oy = at[1] - dx, 0.0 - dy                                 # del centro de la pieza al centro del texto, sin girar
    r = np.deg2rad(p.rot)
    c, s = np.cos(r), np.sin(r)
    el["x"] = round(p.cx + ox * c - oy * s - el["w"] / 2, 2)
    el["y"] = round(p.cy + ox * s + oy * c - el["h"] / 2, 2)
    el["rot"] = round(p.rot, 2)
    el["name"] = " ".join(p.text.split())[:40]
    return el
