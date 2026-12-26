"""FASHION: imágenes grandes de la prenda (4K y fotos de producto), sin ventanas.

Dos usos:
- «Como se ve, en 4K»: la vista del visor (su cámara, fondo y luz) a 3840 px de lado largo (`view_shot`), con el arte a
  la resolución que pide ese tamaño (`art_ppm`).
- Fotos de producto: frente, perfil y espalda sobre blanco, sin maniquí, a 4:5 y 3840 px de alto (lo que piden las
  tiendas en línea), con `OffscreenRenderer`. Para Product Studio o la web.

El arte se vuelve a pintar a `art_ppm` (el visor lo tiene a `DZ.PPM_VIEW`, que en 4K se vería blando).
"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize

import fashion_design as DZ
import fashion_doc as FD

LONG_SIDE = 3840                    # 4K
PRODUCT_ASPECT = (4, 5)             # ancho : alto de las fotos de producto
PRODUCT_VIEWS = [("front", "frente"), ("left", "perfil"), ("back", "espalda")]
PRODUCT_OPTS = {"bg": "#FFFFFF", "scene": None, "gobo": "Ninguna", "floor": True, "shadows": True,
                "light": "Estudio"}
MAX_PPM = 8.0                       # px por mm del arte, como mucho (≈200 ppp en la prenda)


def scale_for(w: int, h: int, long_side: int = LONG_SIDE) -> float:
    """Escala de la vista (w × h px) para que su lado largo mida `long_side`."""
    return long_side / max(w, h, 1)


def art_ppm(mesh: dict, px_tall: int) -> float:
    """px por mm del arte para que se vea nítido cuando la prenda ocupa unos `px_tall` px de alto."""
    lo, hi = mesh["bbox"]
    tall = max(float(hi[1] - lo[1]), 1.0)
    return max(DZ.PPM_VIEW, min(MAX_PPM, 1.3 * px_tall / tall))


def art_for(g: dict, pieces: list, ppm: float) -> dict:
    return {k: v for k, v in DZ.art_textures(g, pieces, ppm).items() if v}


def view_shot(off, g: dict, defn: dict, mesh: dict, pieces: list, cam, view_size: tuple, opts: dict,
              mannequin: dict | None = None, long_side: int = LONG_SIDE):
    """La vista del visor (su cámara, su fondo, su luz; `view_size` = ancho y alto del visor) a `long_side` px de lado
    largo, con `off` y el arte a esa resolución."""
    import copy
    k = scale_for(*view_size, long_side=long_side)
    size = QSize(int(round(view_size[0] * k)), int(round(view_size[1] * k)))
    art = art_for(g, pieces, art_ppm(mesh, max(size.width(), size.height())))
    return off.render(mesh, FD.looks(g, defn, mesh), mannequin, "front", size, dict(opts), cam=copy.deepcopy(cam),
                      samples=8, art=art)


def product_size(long_side: int = LONG_SIDE) -> QSize:
    w, h = PRODUCT_ASPECT
    return QSize(int(round(long_side * w / h)), long_side)


def product_shots(off, g: dict, defn: dict, mesh: dict, pieces: list, opts: dict | None = None,
                  long_side: int = LONG_SIDE, views=None) -> list[tuple[str, object]]:
    """[(nombre, QImage)] de frente, perfil y espalda sobre blanco con `off` (un `OffscreenRenderer` abierto)."""
    size = product_size(long_side)
    art = art_for(g, pieces, art_ppm(mesh, size.height()))
    looks = FD.looks(g, defn, mesh)
    o = dict(opts or {}, **PRODUCT_OPTS)
    return [(name, off.render(mesh, looks, None, view, size, o, samples=8, art=art))
            for view, name in (views or PRODUCT_VIEWS)]


def save_all(shots: list, folder: str, base: str) -> list[str]:
    """Guarda cada imagen como «<base> - <nombre>.png» sin pisar lo que ya haya (añade « (2)», « (3)»…)."""
    os.makedirs(folder, exist_ok=True)
    base = "".join(c if c not in '\\/:*?"<>|' else "_" for c in base).strip(" .") or "prenda"   # «Local / Visitante»
    out = []
    for name, img in shots:
        stem = f"{base} - {name}"
        path = os.path.join(folder, stem + ".png")
        n = 2
        while os.path.exists(path):
            path = os.path.join(folder, f"{stem} ({n}).png")
            n += 1
        if not img.save(path):
            raise OSError(f"No se pudo escribir {path}")
        out.append(path)
    return out
