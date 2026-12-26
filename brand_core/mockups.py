"""Mockups de marca (D-326; lámina «BrandMockups»): la marca puesta sobre cosas de verdad, para enseñar.

Sin ventanas. Las piezas son propias y se generan aquí (tarjeta, taza, bolsa de tela, cartel A3, portátil) y la
camiseta sale de FASHION; todo se pinta con el motor de RENDER (`render3d.still`), sin descargar nada. La geometría
parte de `brand_real.py` de las notas compartidas.

- Cada maqueta guarda lo que se pone (`logo` auto/principal/negativo, `color` del objeto, `width` en mm, `place`,
  `bg`) y la huella de la marca con la que se hizo (`fp`). En `<marcas>/mockups/<marca>/mockups.json`, con sus
  imágenes al lado. Nunca dentro de la marca.
- `issues(b, m)` = lo que no va bien (el logotipo no se ve sobre el fondo, muy pequeño, falta el negativo, color de
  fuera de la paleta) con cómo arreglarlo; `fit` dice el contraste. Se avisa, nunca se impide.
- `state(b, m)` = al día o «la marca ha cambiado». **Nada se actualiza solo**: `update(...)` solo al pedirlo, y una
  aprobada no se toca: se hace una copia nueva en borrador (`replaces`).
- `render(off, cfg, b, m)` = la imagen; `label(img)` le pone «Simulación, no válida para producción» (el programa lo
  enseña siempre; al guardar es una casilla). `sheet(...)` = lámina de presentación y `sheet_design(...)` = la misma
  lámina como diseño normal de GRAPHICS. `scene(...)` = la escena para llevarla a RENDER.
"""
from __future__ import annotations

import copy
import json
import math
import os
import tempfile
import time
import uuid

import numpy as np

from brand_core import color as C
from brand_core import model as BM
from textos import coma

LABEL = "Simulación, no válida para producción"
KINDS = {   # id: (nombre, categoría, de dónde sale)
    "card": ("Tarjeta de visita", "Papelería", "Tu diseño de Aplicaciones"),
    "mug": ("Taza", "Producto", "Pieza generada"),
    "bag": ("Bolsa de tela", "Producto", "Pieza generada"),
    "tshirt": ("Camiseta", "Ropa", "Prenda de FASHION"),
    "poster": ("Cartel A3", "Papelería", "Tu diseño de Aplicaciones"),
    "laptop": ("Portátil", "Pantalla", "Un diseño de GRAPHICS"),
}
CATEGORIES = ("Papelería", "Producto", "Ropa", "Pantalla")
TINTED = ("mug", "bag", "tshirt")       # piezas cuyo color se elige y donde va el logotipo suelto
PLACES = {"center": "Centro", "high": "Arriba", "low": "Abajo"}
BACKGROUNDS = {"neutral": ("Neutro", "#DDD6CA"), "warm": ("Cálido", "#E6D2BA"), "dark": ("Oscuro", "#2B2A2E")}
DEFAULT_WIDTH = {"mug": 60, "bag": 150, "tshirt": 90}
MAX_WIDTH = {"mug": 80, "bag": 300, "tshirt": 280}
MIN_CONTRAST = 3.0          # WCAG para gráficos
LAYOUTS = ("a", "b", "c", "d")  # reparto de la lámina: 1 grande + 3, 2×2, franja, columnas


# ------------------------------------------------------------------ almacén
def folder(cfg: str, bid: str) -> str:
    from brand_core import store as BS
    return os.path.join(BS.root(cfg), "mockups", bid)


def _path(cfg: str, bid: str) -> str:
    return os.path.join(folder(cfg, bid), "mockups.json")


def load(cfg: str, bid: str) -> list[dict]:
    try:
        with open(_path(cfg, bid), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return [m for m in data.get("mockups", []) if isinstance(m, dict) and m.get("kind") in KINDS]


def save(cfg: str, bid: str, items: list[dict]) -> None:
    os.makedirs(folder(cfg, bid), exist_ok=True)
    tmp = _path(cfg, bid) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "mockups": items}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _path(cfg, bid))


def new(kind: str, b: dict) -> dict:
    """Una maqueta con lo que su marca propone: el color principal en bolsa, crema o blanco en taza y camiseta."""
    pal = BM.palette(b)
    color = ""
    if kind == "bag":
        color = pal[0] if pal else "#1F4D3A"
    elif kind in ("mug", "tshirt"):
        color = next((c for c in pal if C.luminance(c[:7]) > 0.7), "#FFFFFF") if kind == "mug" else "#FFFFFF"
    return {"id": uuid.uuid4().hex[:10], "kind": kind, "logo": "auto", "color": color,
            "width": DEFAULT_WIDTH.get(kind, 0), "place": "center", "bg": "neutral", "fp": {}, "image": "",
            "status": "draft", "replaces": "", "made": 0}


def ensure_defaults(cfg: str, b: dict) -> list[dict]:
    """Las seis piezas la primera vez (todas con la marca puesta)."""
    items = load(cfg, b["id"])
    if not items:
        items = [new(k, b) for k in KINDS]
        save(cfg, b["id"], items)
    return items


# ------------------------------------------------------------------ qué se pone y si se ve
def color_name(b: dict, hex_: str) -> str:
    for c in b.get("colors") or []:
        if c["hex"].lower() == (hex_ or "").lower()[:7]:
            return (c.get("name") or "").lower() or hex_
    return {"#ffffff": "blanco"}.get((hex_ or "").lower(), hex_)


def object_color(b: dict, m: dict) -> str:
    if m["kind"] in TINTED:
        return m.get("color") or "#FFFFFF"
    return "#FFFFFF"


def logo_of(b: dict, m: dict) -> dict | None:
    """El logotipo que va: el elegido, o el que toca para el color del objeto (con el negativo si lo hay)."""
    logos = [lg for lg in b.get("logos") or [] if os.path.exists(lg["asset"].get("path", ""))]
    if not logos:
        return None
    if m.get("logo") in ("principal", "negativo"):
        want = "dark" if m["logo"] == "negativo" else "light"
        return next((lg for lg in logos if lg["background"] == want or lg["variant"] == m["logo"]), logos[0])
    return BM.logo_for(b, object_color(b, m), ("principal", "secundario", "horizontal", "negativo")) or logos[0]


_INK: dict[str, str] = {}


def logo_ink(path: str) -> str:
    """El color que más pesa en el logotipo (media de lo opaco), para medir el contraste con el fondo."""
    key = f"{path}|{os.path.getmtime(path) if os.path.exists(path) else 0}"
    if key in _INK:
        return _INK[key]
    from PySide6.QtGui import QImage
    im = QImage(path)
    out = "#000000"
    if not im.isNull():
        im = im.convertToFormat(QImage.Format_RGBA8888).scaled(64, 64)
        a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 4]
        a = a.reshape(im.height(), im.width(), 4).astype(float)
        w = a[..., 3] / 255.0
        if w.sum() > 0:
            rgb = (a[..., :3] * w[..., None]).sum((0, 1)) / w.sum()
            out = "#" + "".join(f"{int(round(v)):02x}" for v in rgb)
    _INK[key] = out
    return out


def fit(b: dict, m: dict) -> dict:
    """Contraste del logotipo sobre el objeto: {"ok", "ratio", "text"}."""
    lg = logo_of(b, m)
    if lg is None:
        return {"ok": True, "ratio": 0.0, "text": "La marca no tiene logotipo todavía."}
    bg = object_color(b, m)
    ratio = C.contrast(logo_ink(lg["asset"]["path"]), bg[:7])
    r = f"{ratio:.1f}".replace(".", ",").replace(",0", "")
    if ratio >= MIN_CONTRAST:
        return {"ok": True, "ratio": ratio, "text": f"Se lee bien · Contraste {r} a 1 sobre el {color_name(b, bg)}."}
    which = "la versión para fondos claros" if lg["background"] in ("light", "any") else \
        "la versión para fondos oscuros"
    return {"ok": False, "ratio": ratio,
            "text": f"El logotipo no se ve sobre este fondo: contraste {r} a 1. Es {which}."}


def issues(b: dict, m: dict) -> list[dict]:
    """Lo que no va bien, con cómo arreglarlo. [{"kind", "text", "fixes": [{"text", "set": {...}}]}]."""
    out = []
    f = fit(b, m)
    if not f["ok"]:
        fixes = []
        neg = next((lg for lg in b.get("logos") or [] if lg["background"] == "dark" or lg["variant"] == "negativo"),
                   None)
        if neg is not None and m.get("logo") != "negativo":
            trial = dict(m, logo="negativo")
            if fit(b, trial)["ratio"] > f["ratio"]:
                fixes.append({"text": "Usar el negativo", "set": {"logo": "negativo"}})
        best = max((c for c in BM.palette(b) + ["#FFFFFF"]),
                   key=lambda c: fit(b, dict(m, color=c))["ratio"], default="")
        if best and m["kind"] in TINTED and best.lower() != (m.get("color") or "").lower():
            fixes.append({"text": f"{KINDS[m['kind']][0]} en {color_name(b, best)}", "set": {"color": best}})
        out.append({"kind": "contrast", "text": f["text"], "fixes": fixes})
    lg = logo_of(b, m)
    mn = float((lg or {}).get("min", {}).get("mm", 0) or 0)
    if m["kind"] in TINTED and mn and m.get("width", 0) < mn:
        out.append({"kind": "small", "text": f"Muy pequeño · {coma(m['width']):g} mm; el mínimo de tu marca es {coma(mn):g}",
                    "fixes": [{"text": f"Ponerlo a {coma(mn):g} mm", "set": {"width": mn}}]})
    if not any(x["background"] == "dark" or x["variant"] == "negativo" for x in b.get("logos") or []):
        out.append({"kind": "no_negative", "text": "Falta el negativo · se hace en Logotipos", "fixes": []})
    col = m.get("color") or ""
    if BM.palette(b) and m["kind"] in TINTED and col and col.upper() != "#FFFFFF" and \
            col.lower()[:7] not in [c.lower()[:7] for c in BM.palette(b)]:
        out.append({"kind": "off_palette", "text": "Color de fuera de la paleta", "fixes": []})
    return out


# ------------------------------------------------------------------ marca cambiada
def state(b: dict, m: dict) -> str:
    """«none» (aún sin imagen), «current» o «stale» (la marca cambió desde que se hizo)."""
    if not m.get("fp") or not m.get("image") or not os.path.exists(m["image"]):
        return "none"
    return "current" if m["fp"] == BM.fingerprint(b) else "stale"


def changes(b: dict, items: list[dict]) -> dict:
    """Para el aviso: qué cambió (colores antes › después) y cuántas maquetas se quedaron atrás."""
    old = [m for m in items if state(b, m) == "stale" and not m.get("superseded")]
    pairs, logos = [], False
    for m in old:
        before = m.get("palette") or []
        pairs = [(a, z) for a, z in zip(before, BM.palette(b)) if a.lower() != z.lower()] or pairs
        logos = logos or (m["fp"].get("logos") != BM.fingerprint(b).get("logos"))
    return {"stale": [m["id"] for m in old], "colors": pairs, "logos": logos}


def remap(b: dict, m: dict) -> dict:
    """La maqueta con la marca de ahora: un color de objeto que era el n.º i de la paleta de entonces pasa a ser el
    n.º i de la de ahora (otro dict; un color propio no cambia)."""
    old, new = [c.lower() for c in m.get("palette") or []], BM.palette(b)
    col = (m.get("color") or "").lower()
    if col in old and old.index(col) < len(new):
        return dict(m, color=new[old.index(col)])
    return dict(m)


def update(cfg: str, b: dict, items: list[dict], ids: list[str], off=None) -> list[dict]:
    """Rehace las maquetas `ids` con la marca de ahora. Una aprobada no se toca: sale una copia nueva en borrador."""
    out = []
    for m in items:
        if m["id"] not in ids:
            out.append(m)
            continue
        if m.get("status") == "approved":
            out.append(m)
            m = dict(copy.deepcopy(m), id=uuid.uuid4().hex[:10], status="draft", replaces=m["id"], image="")
        m = remap(b, m)
        out.append(make(off, cfg, b, m) if off is not None else m)
    save(cfg, b["id"], out)
    return out


# ------------------------------------------------------------------ texturas
def _qimage_logo(path: str):
    from PySide6.QtGui import QImage
    return QImage(path)


def _canvas(w: int, h: int, bg: str, paint):
    from PySide6.QtGui import QColor, QImage, QPainter
    im = QImage(w, h, QImage.Format_RGB32)
    im.fill(QColor(bg))
    p = QPainter(im)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    paint(p)
    p.end()
    return im


def _place_logo(p, path: str, cx: float, cy: float, w: float):
    from PySide6.QtCore import QRectF
    im = _qimage_logo(path)
    if im.isNull():
        return
    h = w * im.height() / max(1, im.width())
    p.drawImage(QRectF(cx - w / 2, cy - h / 2, w, h), im)


def _png(im) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    im.save(buf, "PNG")
    return bytes(data)


def _page_image(cfg: str, b: dict, kind: str, page: int, scale: float):
    import graphics_engine as G
    from brand_core import applications as AP
    d = AP.build(cfg, b, kind)
    page = min(page, len(d["pages"]) - 1)
    d["page"] = page
    for k in ("elements", "bg", "background"):
        if k in d["pages"][page]:
            d[k] = d["pages"][page][k]
    return G.render_image(d, G.ImageCache(), scale, True)


def _web(b: dict, w: int = 1600, h: int = 1000):
    """Una portada web sencilla con la marca (para el portátil)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont
    pal = BM.palette(b) + ["#1F4D3A", "#D9623B", "#F3E9DA", "#1B1F1C"]
    main, second, back, ink = pal[0], pal[1], pal[2], pal[3]
    f = BM.fonts_for(b)
    lo = BM.logo_for(b, "#FFFFFF")
    lo_dark = BM.logo_for(b, main, ("negativo", "principal"))

    def paint(p):
        p.fillRect(0, 0, w, 96, QColor("#FFFFFF"))
        if lo and os.path.exists(lo["asset"]["path"]):
            _place_logo(p, lo["asset"]["path"], 110, 48, 130)
        ft = QFont(f["body"] or "Segoe UI")
        ft.setPixelSize(26)
        p.setFont(ft)
        p.setPen(QColor(ink[:7]))
        for i, t in enumerate(("Inicio", "Quiénes somos", "Contacto")):
            p.drawText(QPointF(960 + i * 190, 58), t)
        p.fillRect(0, 96, w, 560, QColor(main[:7]))
        fh = QFont(f["title"] or "Georgia")
        fh.setPixelSize(98)
        fh.setBold(True)
        p.setFont(fh)
        p.setPen(QColor(back[:7]))
        p.drawText(QRectF(90, 200, 800, 260), Qt.AlignLeft | Qt.TextWordWrap, b.get("name") or "")
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(second[:7]))
        p.drawRoundedRect(QRectF(92, 500, 260, 76), 38, 38)
        if lo_dark and os.path.exists(lo_dark["asset"]["path"]):
            _place_logo(p, lo_dark["asset"]["path"], 1260, 380, 520)
        for i in range(3):
            p.setBrush(QColor("#FFFFFF"))
            p.drawRoundedRect(QRectF(90 + i * 490, 710, 440, 240), 18, 18)
            p.setBrush(QColor(pal[i][:7]))
            p.drawRoundedRect(QRectF(90 + i * 490, 710, 440, 140), 18, 18)
    return _canvas(w, h, back[:7], paint)


# ------------------------------------------------------------------ geometría (propia)
def _box(w, h, d):
    """Caja con la cara de delante (+z) con UV 0–1; y = 0 abajo. → (delante, resto)."""
    P, T, U = [], [], []

    def q(a, b_, c, e, uv=((0, 0),) * 4):
        i = len(P)
        P.extend((a, b_, c, e))
        U.extend(uv)
        T.extend(((i, i + 1, i + 2), (i, i + 2, i + 3)))
    x, z = w / 2, d / 2
    q((-x, 0, z), (x, 0, z), (x, h, z), (-x, h, z), ((0, 1), (1, 1), (1, 0), (0, 0)))
    q((x, 0, -z), (-x, 0, -z), (-x, h, -z), (x, h, -z))
    q((x, 0, z), (x, 0, -z), (x, h, -z), (x, h, z))
    q((-x, 0, -z), (-x, 0, z), (-x, h, z), (-x, h, -z))
    q((-x, h, z), (x, h, z), (x, h, -z), (-x, h, -z))
    q((-x, 0, -z), (x, 0, -z), (x, 0, z), (-x, 0, z))
    P, T, U = np.array(P, float), np.array(T), np.array(U, float)
    return (P[:4], T[:2], U[:4]), (P[4:], T[2:] - 4, U[4:])


def _lathe(profile, n=96, uvh=None, a0=0.0):
    prof = np.array(profile, float)
    m = len(prof)
    a = np.linspace(0, 2 * np.pi, n + 1) + a0
    P = np.stack([np.stack([r * np.sin(a), np.full(n + 1, y), r * np.cos(a)], 1) for r, y in prof]).reshape(-1, 3)
    uv = np.stack([np.stack([np.linspace(0, 1, n + 1), np.full(n + 1, 1 - y / (uvh or 1))], 1)
                   for _r, y in prof]).reshape(-1, 2)
    i = (np.arange(m - 1)[:, None] * (n + 1) + np.arange(n)[None]).reshape(-1)
    return P, np.concatenate([np.stack([i, i + 1, i + n + 2], 1), np.stack([i, i + n + 2, i + n + 1], 1)]), uv


def _tube(path, r, n=20):
    path = np.array(path, float)
    t = np.gradient(path, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    u = np.cross(t, np.array([0, 0, 1.0]))
    u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-9)
    v = np.cross(u, t)
    a = np.linspace(0, 2 * np.pi, n + 1)
    R = r if np.ndim(r) else (r, r)
    P = (path[:, None] + R[0] * np.cos(a)[None, :, None] * u[:, None]
         + R[1] * np.sin(a)[None, :, None] * v[:, None]).reshape(-1, 3)
    m = len(path)
    i = (np.arange(m - 1)[:, None] * (n + 1) + np.arange(n)[None]).reshape(-1)
    return P, np.concatenate([np.stack([i, i + 1, i + n + 2], 1), np.stack([i, i + n + 2, i + n + 1], 1)]), None


def _rot(ax, deg, t=(0, 0, 0)):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    M = np.eye(4)
    i, j = {"x": (1, 2), "y": (2, 0), "z": (0, 1)}[ax]
    M[i, i] = M[j, j] = c
    M[i, j], M[j, i] = -s, s
    M[:3, 3] = t
    return M


class _Builder:
    def __init__(self, bg: str):
        from render3d import scene as SC
        self.SC = SC
        self.sc = SC.new_scene()
        self.bg = bg

    def mat(self, color="#FFFFFF", im=None, **kw):
        SC = self.SC
        maps = {"base": SC.add_texture(self.sc, _png(im), wrap="clamp")} if im is not None else {}
        return SC.add_material(self.sc, SC.material(color=color, maps=maps, double_sided=True, **kw))

    def obj(self, g, m, M=None, name="pieza"):
        SC = self.SC
        return SC.add_object(self.sc, SC.prim(g[0], g[1], None, g[2], m), name, M)

    def floor(self, y=0, wall=None):
        s = 6000
        m = self.mat(self.bg, roughness=.95)
        self.obj((np.array([(-s, y, -s), (s, y, -s), (s, y, s), (-s, y, s)], float), np.array([(0, 2, 1), (0, 3, 2)]),
                  None), m, name="suelo")
        if wall is not None:
            self.obj((np.array([(-s, -s, wall), (s, -s, wall), (s, s, wall), (-s, s, wall)], float),
                      np.array([(0, 1, 2), (0, 2, 3)]), None), m, name="pared")


VIEWS = {   # (lo, hi, yaw, pitch, zoom) por pieza
    "card": ((-78, 0, -52), (76, 8, 56), -8, 52, 1.45),
    "mug": ((-46, 0, -44), (74, 96, 44), 12, 14, 1.42),
    "bag": ((-190, 0, -40), (190, 560, 40), 16, 4, 1.5),
    "poster": ((-215, -40, 0), (215, 460, 20), -20, 2, 1.55),
    "laptop": ((-165, 0, -150), (165, 205, 110), -22, 16, 1.3),
}
ANGLES = {"turn": 0, "front": 0, "side": 60, "close": 0}


def scene(cfg: str, b: dict, m: dict) -> tuple[dict, tuple]:
    """La escena 3D de una maqueta y su encuadre (lo, hi, yaw, pitch, zoom)."""
    bg = BACKGROUNDS.get(m.get("bg"), BACKGROUNDS["neutral"])[1]
    k = m["kind"]
    B = _Builder(bg)
    lg = logo_of(b, m)
    lpath = lg["asset"]["path"] if lg else ""
    color = object_color(b, m)
    if k == "card":
        B.floor()
        front = _page_image(cfg, b, "business_card", 0, 1.0)
        back = _page_image(cfg, b, "business_card", 1, 1.0)
        for im, x, zz, a, k2 in ((back, -34, -16, 14, 0), (front, 26, 22, -9, 1)):
            for j in range(6 if k2 == 0 else 1):
                f, r = _box(85, 55, .5)
                M = _rot("y", a + j * .7, (x, .5 + j * .55 + (0 if k2 == 0 else 4), zz)) @ _rot("x", -90, (0, 0, 27.5))
                B.obj(f, B.mat(im=im, roughness=.7), M, "Tarjeta (delante)" if k2 else f"Tarjeta (detrás) {j + 1}")
                B.obj(r, B.mat("#FFFFFF", roughness=.8), M, "Canto de la tarjeta" if k2 else f"Canto de la tarjeta {j + 1}")
        view = VIEWS["card"]
    elif k == "mug":
        B.floor()
        R_, H = 41, 94
        w = 2400
        h = round(w * H / (2 * math.pi * R_))
        lw = w * min(m.get("width", 60), MAX_WIDTH["mug"]) / (2 * math.pi * R_)
        cy = {"high": h * .38, "low": h * .62}.get(m.get("place"), h / 2)
        im = _canvas(w, h, color[:7], lambda p: lpath and _place_logo(p, lpath, w / 2, cy, lw))
        B.obj(_lathe([(R_, 3), (R_, H - 2)], 128, H, math.pi), B.mat(im=im, roughness=.18, clearcoat=.8), name="Taza")
        li = B.mat(color[:7], roughness=.18, clearcoat=.8)
        B.obj((*_lathe([(0, 0), (R_ - 4, 0), (R_ - 1, 1), (R_, 3)], 128)[:2], None), li, name="Base de la taza")
        B.obj((*_lathe([(R_, H - 2), (R_ - .6, H - .5), (R_ - 1.8, H), (R_ - 3, H - .6), (R_ - 3.6, H - 2),
                        (R_ - 3.6, 6), (0, 5)], 128)[:2], None), li, name="Interior de la taza")
        B.obj((*_lathe([(R_ - 3.7, H - 14), (0, H - 14)], 128)[:2], None), B.mat("#3A2115", roughness=.08), name="Café")
        t = np.linspace(-.5, .5, 40) * math.pi * 1.12
        B.obj(_tube(np.stack([R_ - 3 + 30 * np.cos(t), H / 2 + 29 * np.sin(t), 0 * t], 1), (4.6, 7.2)), li, name="Asa")
        view = VIEWS["mug"]
    elif k == "bag":
        B.floor(0, -120)
        W, H, n = 360, 400, 60
        u, v = np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, n))
        x = (u - .5) * W * (1 - .03 * (1 - v))
        y = v * H
        bulge = np.sin(np.pi * u) ** .6 * np.sin(np.pi * np.clip(v * .93 + .05, 0, 1)) ** .6
        wr = 2.2 * np.sin(9 * u + 5 * v) * np.sin(7 * v - 3 * u) + 1.6 * np.sin(23 * u - 11 * v) * (1 - v)
        tw, th = 1800, 2000
        lw = tw * min(m.get("width", 95), MAX_WIDTH["bag"]) / W
        cy = {"high": th * .36, "low": th * .66}.get(m.get("place"), th * .52)
        im = _canvas(tw, th, color[:7], lambda p: lpath and _place_logo(p, lpath, tw / 2, cy, lw))
        mf, mr = B.mat(im=im, roughness=.95), B.mat(color[:7], roughness=.95)
        i = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)[None]).reshape(-1)
        T = np.concatenate([np.stack([i, i + 1, i + n + 1], 1), np.stack([i, i + n + 1, i + n], 1)])
        for s, mm in ((1, mf), (-1, mr)):
            z = s * (32 * bulge + wr * bulge + .5)
            B.obj((np.stack([x, y, z], -1).reshape(-1, 3), T if s > 0 else T[:, ::-1],
                   np.stack([u, 1 - v], -1).reshape(-1, 2)), mm, name="Bolsa (delante)" if s > 0 else "Bolsa (detrás)")
        for s in (1, -1):
            t = np.linspace(0, math.pi, 60)
            B.obj(_tube(np.stack([66 * np.cos(t), H - 40 + 40 * np.minimum(1, np.sin(t) * 4) + 150 * np.sin(t) ** .8,
                                  s * (17 - 12 * np.sin(t))], 1), (13, 1.4)), mr, name="Asa delantera" if s > 0 else "Asa trasera")
        view = VIEWS["bag"]
    elif k == "poster":
        FW, FH = 297, 420
        B.floor(-260, -9)
        f, _r = _box(FW, FH, 1)
        page = _page_image(cfg, b, "poster", 0, 1.0)
        B.obj(f, B.mat(im=page, roughness=.6), name="Cartel")
        frame = B.mat("#2A221C", roughness=.5)
        for side, w, h, x, y in (("abajo", FW + 24, 12, 0, -12), ("arriba", FW + 24, 12, 0, FH), ("izquierda", 12, FH, -FW / 2 - 6, 0), ("derecha", 12, FH, FW / 2 + 6, 0)):
            for g, what in zip(_box(w, h, 18), ("Marco", "Canto del marco")):
                B.obj(g, frame, _rot("x", 0, (x, y, 0)), f"{what}, {side}")
        view = VIEWS["poster"]
    elif k == "laptop":
        B.floor()
        SC = B.SC
        im = _web(b)
        al = B.mat("#B9BCC2", roughness=.35, metallic=.9)
        ne = B.mat("#0B0C0F", roughness=.3)
        for g, what in zip(_box(316, 7, 218), ("Base del portátil", "Canto de la base")):
            B.obj(g, al, _rot("x", 0, (0, 2, 0)), what)
        for i in range(5):
            for j in range(13):
                for g, what in zip(_box(17.5, .8, 15.5), ("Tecla", "Canto de la tecla")):
                    B.obj(g, ne, _rot("x", 0, (-126 + j * 21, 9, -72 + i * 19)), f"{what} {i * 13 + j + 1}")
        for g, what in zip(_box(104, .3, 62), ("Panel táctil", "Canto del panel táctil")):
            B.obj(g, B.mat("#A6A9B0", roughness=.4, metallic=.8), _rot("x", 0, (0, 9, 66)), what)
        M = _rot("x", -16, (0, 8, -106))
        for g, what in zip(_box(316, 206, 4), ("Tapa", "Canto de la tapa")):
            B.obj(g, al, M, what)
        for g, what in zip(_box(312, 202, .4), ("Borde de la pantalla", "Canto de la pantalla")):
            B.obj(g, ne, M @ _rot("x", 0, (0, 2, 2.3)), what)
        f, _r = _box(300, 187.5, .2)
        scr = SC.add_material(B.sc, SC.material(color="#000000", roughness=.35, emissive="#FFFFFF",
                                                emissive_strength=.92,
                                                maps={"emissive": SC.add_texture(B.sc, _png(im), wrap="clamp")}))
        B.obj(f, scr, M @ _rot("x", 0, (0, 9, 2.8)), "Pantalla")
        view = VIEWS["laptop"]
    elif k == "tshirt":
        import fashion_design as DZ
        import fashion_doc as FD
        import fashion_garments as FG
        import fashion_sim as FS
        from render3d import link as RL
        cat = FG.catalog(cfg)
        defn = next((d for kk, d in cat.items() if kk in ("tshirt", "camiseta")), next(iter(cat.values())))
        g = FD.new_garment(defn, color=color[:7])
        if lpath:
            L = DZ.new_layer("image", "front", **DZ.import_asset(cfg, lpath))
            DZ.add_layer(g, L)
            DZ.place(L, "chest", FD.garment_pieces(g, defn))
            if m.get("width"):
                DZ.set_width(L, float(min(m["width"], MAX_WIDTH["tshirt"])))
        mesh = FS.drape(defn, g["size"], cache_dir=os.path.join(tempfile.gettempdir(), "pf_brand_caida"))
        sc, _notes = RL.garment_scene(g, defn, mesh)
        lo, hi = B.SC.bbox(sc)
        B.sc = sc
        B.floor(lo[1] - 400, lo[2] - 60)
        view = (tuple(lo), tuple(hi), 14, 4, 1.38)
    else:
        raise KeyError(k)
    return B.sc, view


def render(off, cfg: str, b: dict, m: dict, size=(1200, 900), samples: int = 48, angle: str = "turn"):
    """La imagen de la maqueta (QImage), sin rótulo. `off` = `render3d.pbr.SceneOffscreen` (OpenGL 3.3)."""
    from render3d import scene as SC
    from render3d import shots as SH
    from render3d import still
    from render3d.views import ViewCamera
    sc, (lo, hi, yaw, pitch, zoom) = scene(cfg, b, m)
    sc["lights"] = [SC.light("directional", dir=[0.35, -0.8, -0.8], intensity=1.6, angle=6)]
    sc["env"] = SC.environment({"kind": "studio", "strength": 0.72,
                                "bg": BACKGROUNDS.get(m.get("bg"), BACKGROUNDS["neutral"])[1]})
    lo, hi = np.array(lo, float), np.array(hi, float)
    mid, half = (lo + hi) / 2, (hi - lo) / 2 * (zoom * (0.7 if angle == "close" else 1.0))
    cam = ViewCamera()
    cam.fit((mid - half, mid + half), size[0] / size[1])
    cam.yaw, cam.pitch = yaw + ANGLES.get(angle, 0), pitch
    shot = SH.new(sc, size=list(size), view=cam.state())
    return still.render(off, sc, shot, samples)


def label(img, text: str = LABEL):
    """El rótulo «Simulación, no válida para producción» abajo a la izquierda (otra imagen; la de entrada no cambia)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
    out = img.copy()
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    f = QFont("Segoe UI")
    f.setPixelSize(max(11, out.height() // 42))
    f.setBold(True)
    p.setFont(f)
    fm = QFontMetrics(f)
    pad = f.pixelSize() * 0.6
    w, h = fm.horizontalAdvance(text) + pad * 2, fm.height() + pad
    r = QRectF(pad * 1.5, out.height() - h - pad * 1.5, w, h)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(10, 12, 16, 215))
    p.drawRoundedRect(r, h / 2.6, h / 2.6)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(r, Qt.AlignCenter, text)
    p.end()
    return out


def make(off, cfg: str, b: dict, m: dict, size=(1200, 900), samples: int = 48) -> dict:
    """Pinta la maqueta, guarda su imagen (sin rótulo: el rótulo lo pone quien la enseña o la guarda) y apunta con
    qué marca se hizo. Devuelve la maqueta (otro dict)."""
    img = render(off, cfg, b, m, size, samples)
    os.makedirs(folder(cfg, b["id"]), exist_ok=True)
    path = os.path.join(folder(cfg, b["id"]), f"{m['id']}.png")
    img.save(path)
    return dict(m, image=path, fp=BM.fingerprint(b), palette=BM.palette(b), made=time.time())


def save_image(img, path: str, with_label: bool = True) -> str:
    """Guardar imagen…: con el rótulo salvo que se quite la casilla. Nunca pisa: «-2», «-3»…"""
    base, ext = os.path.splitext(path)
    out, n = path, 2
    while os.path.exists(out):
        out = f"{base}-{n}{ext}"
        n += 1
    (label(img) if with_label else img).save(out)
    return out


# ------------------------------------------------------------------ lámina
def sheet(b: dict, images: list, layout: str = "a", size=(2480, 1754), with_text: bool = True,
          with_label: bool = True):
    """Lámina de presentación: las maquetas repartidas, y abajo nombre, frase y colores (si `with_text`)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    W, H = size
    out = QImage(W, H, QImage.Format_RGB32)
    out.fill(QColor("#F7F4EF"))
    p = QPainter(out)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    band = H * 0.24 if with_text else 0
    area = QRectF(0, 0, W, H - band)
    rects = _layout(area, len(images), layout)
    for im, r in zip(images, rects):
        if im is None or im.isNull():
            continue
        src = QRectF(0, 0, im.width(), im.height())
        k = max(r.width() / src.width(), r.height() / src.height())
        cw, ch = r.width() / k, r.height() / k
        p.drawImage(r, im, QRectF((src.width() - cw) / 2, (src.height() - ch) / 2, cw, ch))
    if with_text:
        pal = BM.palette(b) or ["#1F4D3A"]
        bandr = QRectF(0, H - band, W, band)
        p.fillRect(bandr, QColor(pal[0][:7]))
        f = BM.fonts_for(b)
        lg = BM.logo_for(b, pal[0], ("negativo", "principal"))
        x0 = W * 0.04
        if lg and os.path.exists(lg["asset"]["path"]):
            _place_logo(p, lg["asset"]["path"], x0 + band * 0.55, H - band / 2, band * 0.95)
            x0 += band * 1.2
        ink = QColor("#FFFFFF") if C.luminance(pal[0][:7]) < 0.45 else QColor("#111111")
        ft = QFont(f["title"] or "Georgia")
        ft.setPixelSize(int(band * 0.2))
        ft.setBold(True)
        p.setFont(ft)
        p.setPen(ink)
        p.drawText(QRectF(x0, H - band * 0.78, W * 0.5, band * 0.3), Qt.AlignLeft | Qt.AlignVCenter, b["name"])
        fb = QFont(f["body"] or "Segoe UI")
        fb.setPixelSize(int(band * 0.1))
        p.setFont(fb)
        line = (b.get("identity") or {}).get("tagline") or "Propuesta de identidad"
        p.drawText(QRectF(x0, H - band * 0.45, W * 0.5, band * 0.2), Qt.AlignLeft | Qt.AlignVCenter, line)
        sw = band * 0.42
        for i, c in enumerate(pal[1:5]):
            rr = QRectF(W - W * 0.04 - (4 - i) * (sw * 0.75 + 14), H - band / 2 - sw / 2, sw * 0.75, sw)
            p.setPen(QColor(255, 255, 255, 80))
            p.setBrush(QColor(c[:7]))
            p.drawRoundedRect(rr, 8, 8)
    p.end()
    return label(out) if with_label else out


def _layout(area, n: int, layout: str):
    from PySide6.QtCore import QRectF
    x, y, w, h = area.x(), area.y(), area.width(), area.height()
    g = 8
    if n <= 0:
        return []
    if layout == "b":       # rejilla 2×2 (o lo que quepa)
        cols = 2 if n > 1 else 1
        rows = math.ceil(n / cols)
        return [QRectF(x + (i % cols) * w / cols + g / 2, y + (i // cols) * h / rows + g / 2, w / cols - g,
                       h / rows - g) for i in range(n)]
    if layout == "c":       # franja: una fila
        return [QRectF(x + i * w / n + g / 2, y + g / 2, w / n - g, h - g) for i in range(n)]
    if layout == "d":       # columnas altas
        return [QRectF(x + i * w / n + g / 2, y + g / 2, w / n - g, h - g) for i in range(n)]
    big = QRectF(x + g / 2, y + g / 2, w * 0.5 - g, h - g)      # «a»: una grande y las demás a la derecha
    rest = n - 1
    if rest <= 0:
        return [QRectF(x, y, w, h)]
    out = [big]
    top = QRectF(x + w * 0.5 + g / 2, y + g / 2, w * 0.5 - g, h * 0.5 - g)
    out.append(top)
    k = rest - 1
    for i in range(k):
        out.append(QRectF(x + w * 0.5 + i * (w * 0.5 / k) + g / 2, y + h * 0.5 + g / 2, w * 0.5 / k - g, h * 0.5 - g))
    return out


def sheet_design(cfg: str, b: dict, image_paths: list[str], layout: str = "a", with_text: bool = True) -> dict:
    """La lámina como diseño normal de GRAPHICS (A4 apaisado): cada maqueta es una foto que se cambia de sitio,
    el nombre y la frase son textos y los colores, formas. Con el rótulo «Simulación» como texto (se puede quitar)."""
    import graphics_engine as G
    from PySide6.QtCore import QRectF
    d = G.new_design(3508, 2480, name=f"Lámina · {b['name']}")
    G.sync_page(d)
    W, H = d["w"], d["h"]
    band = H * 0.24 if with_text else 0
    els = d["pages"][0]["elements"]
    for path, r in zip(image_paths, _layout(QRectF(0, 0, W, H - band), len(image_paths), layout)):
        els.append(G.image_el(d, path, x=r.x(), y=r.y(), w=r.width(), h=r.height(), name="Maqueta"))
    if with_text:
        pal = BM.palette(b) or ["#1F4D3A"]
        els.append(G.shape_el(d, "rect", x=0, y=H - band, w=W, h=band, fill=pal[0][:7], name="Franja"))
        f = BM.fonts_for(b)
        ink = "#FFFFFF" if C.luminance(pal[0][:7]) < 0.45 else "#111111"
        els.append(G.text_el(d, b["name"], "title", x=W * 0.06, y=H - band * 0.8, w=W * 0.5,
                             size=band * 0.2, color=ink, font=f["title"] or "Georgia", align="left"))
        els.append(G.text_el(d, (b.get("identity") or {}).get("tagline") or "Propuesta de identidad", "body",
                             x=W * 0.06, y=H - band * 0.42, w=W * 0.5, size=band * 0.1, color=ink,
                             font=f["body"] or "Segoe UI", align="left"))
        for i, c in enumerate(pal[1:5]):
            els.append(G.shape_el(d, "rect", x=W * 0.62 + i * band * 0.45, y=H - band * 0.7, w=band * 0.36,
                                  h=band * 0.4, fill=c[:7], name=f"Color {i + 2}"))
    els.append(G.text_el(d, LABEL, "body", x=W * 0.02, y=(H - band) - H * 0.05, w=W * 0.4, size=H * 0.018,
                         color="#FFFFFF", font="Segoe UI", name="Simulación", align="left"))
    d["brand"] = BM.ref(b)
    return d
