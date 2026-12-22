"""Iconos «Dos tonos» de los módulos 3D (aprobados, D-200; de las hojas de botones del lienzo): línea blanca y una pieza
rellena con el color del módulo. Los usa RENDER; FORMS y SCULPT, cuando lleguen, con su color."""
from __future__ import annotations

from functools import lru_cache

# nombre → (línea, relleno)
P = {
    "select": ('<path d="M5 3l13 7.5-6 1.6L9.4 18Z"/>',) * 2,
    "move": ('<path d="M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3"/>',
             '<circle cx="12" cy="12" r="3"/>'),
    "rotate": ('<path d="M20 12a8 8 0 1 1-3-6.2"/><path d="M17.5 2.5v4h4"/>', '<circle cx="12" cy="12" r="3"/>'),
    "scale": ('<rect x="3" y="11" width="10" height="10" rx="1"/><path d="M13 11 21 3M15 3h6v6"/>', '<rect x="3" y="11" width="10" height="10" rx="1"/>'),
    "measure": ('<rect x="3" y="7" width="13" height="10" rx="2"/><path d="M16 12h5M7 7v3M10.5 7v3"/>', '<rect x="3" y="7" width="13" height="10" rx="2"/>'),
    "camera": ('<rect x="3" y="7" width="13" height="10" rx="2"/><path d="m16 11 5-3v8l-5-3"/>', '<rect x="3" y="7" width="13" height="10" rx="2"/>'),
    "sun": ('<circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>', '<circle cx="12" cy="12" r="4"/>'),
    "spot": ('<path d="M9 3h6l-1 5h-4Z"/><path d="M10 8 4 21h16L14 8"/>', '<path d="M10 8 4 21h16L14 8Z"/>'),
    "point": ('<circle cx="12" cy="10" r="6"/><path d="M10 16v3h4v-3M10.5 21h3"/>', '<circle cx="12" cy="10" r="6"/>'),
    "area": ('<rect x="5" y="3" width="14" height="6" rx="1"/><path d="M7 12l-2 9M12 12v9M17 12l2 9"/>', '<rect x="5" y="3" width="14" height="6" rx="1"/>'),
    "env": ('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>', '<path d="M3 12a9 9 0 0 1 18 0Z"/>'),
    "backdrop": ('<path d="M3 4h18v8c0 5-4 8-9 8H3"/>', '<path d="M3 4h18v8c0 5-4 8-9 8H3Z"/>'),
    "paint": ('<circle cx="9" cy="15" r="6"/><path d="M14 10 20 4"/><path d="M6 13a3 3 0 0 1 3-3"/>', '<circle cx="9" cy="15" r="6"/>'),
    "dropper": ('<path d="m3 21 3-3m0 0 9-9 3 3-9 9zM14 6l4 4M15 5l2-2 4 4-2 2"/>', '<path d="M6 18 15 9l3 3-9 9Z"/>'),
    "focus": ('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3"/>', '<circle cx="12" cy="12" r="3"/>'),
    "live": ('<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M10 10l4 2-4 2Z"/>', '<rect x="3" y="4" width="18" height="13" rx="2"/>'),
    "image": ('<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>',
              '<path d="M3 18 16 11l5 5v2a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>'),
    "turntable": ('<ellipse cx="12" cy="17" rx="9" ry="3"/><path d="M12 14V5"/><path d="M8 7a5 2 0 0 1 8 0M16 7l-1-2M16 7l-2 .5"/>', '<ellipse cx="12" cy="17" rx="9" ry="3"/>'),
    "path": ('<rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/><path d="M7 10l4 2-4 2Z"/>', '<path d="M7 10l4 2-4 2Z"/>'),
    "cube": ('<path d="M12 3 20 7.5v9L12 21 4 16.5v-9Z"/><path d="M4 7.5 12 12l8-4.5M12 12v9"/>', '<path d="M4 7.5 12 12v9L4 16.5Z"/>'),
    "grid4": ('<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="3" width="8" height="8" rx="1"/><rect x="3" y="13" width="8" height="8" rx="1"/>'
              '<rect x="13" y="13" width="8" height="8" rx="1"/>', '<rect x="13" y="3" width="8" height="8" rx="1"/>'),
}


def svg(name: str, fill: str, line: str = "#FFFFFF", width: float = 1.9) -> bytes:
    a, b = P[name]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="{fill}" fill-opacity="0.85" stroke="none">{b}</g>'
            f'<g fill="none" stroke="{line}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{a}</g></svg>').encode()


@lru_cache(maxsize=256)
def pixmap(name: str, size: int, fill: str, line: str = "#FFFFFF"):
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg(name, fill, line))).render(p)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


def icon(name: str, fill: str, size: int = 20):
    import theme as T
    from PySide6.QtGui import QIcon
    ic = QIcon(pixmap(name, size, fill))
    ic.addPixmap(pixmap(name, size, T.FAINT, T.FAINT), QIcon.Disabled)
    return ic
