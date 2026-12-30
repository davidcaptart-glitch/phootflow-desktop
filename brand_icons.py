"""Logos de los módulos de PhootFlow (familia C aprobada: degradado propio + pictograma blanco + la muesca de la
P de arriba a la izquierda). Sin Qt para los SVG; `qicon`/`pixmap` los pintan con QtSvg.

El logo de PhootFlow es siempre el real (`assets/mark.png`): aquí no se redibuja."""
from __future__ import annotations

import theme as T

def _day() -> bool:
    """Sobre claro, la muesca es un corte de verdad: pintada en negro se vería el triángulo."""
    return T.THEME["id"] != T.NIGHT

MODULES = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "render", "forms", "sculpt")
# módulos 3D decididos que aún no se pueden usar: en el carril, gris y «Próximamente» (nunca disponibles ni de inicio).
# Colores aprobados con las maquetas «Entornos 3D» (variante A: lima, orquídea, amarillo sol); se cambian solo aquí.
COMING: tuple[str, ...] = ()

# degradado de cada módulo: (oscuro, claro). El oscuro es el color «principal» del módulo.
GRADIENT = {
    "events": ("#F50D8A", "#FF6BB0"),
    "studio": ("#F5A524", "#FFD86E"),
    "edits": ("#2F6BFF", "#62B4FF"),
    "graphics": ("#7B2FF7", "#B886FF"),
    "vector": ("#12A36B", "#5FE3A6"),
    "flow": ("#0AA5C0", "#66E6F2"),
    "fashion": ("#FF4D3D", "#FFA06B"),
    "forms": ("#4F8A06", "#C8EC4E"),
    "sculpt": ("#8E1CB0", "#F08CFF"),
    "render": ("#7A4A24", "#D9A679"),
    "video": ("#0B62B8", "#7CC8FF"),          # apagados de fábrica (`video_shell`): solo entran en MODULES encendidos
    "motion": ("#0B62B8", "#7CC8FF"),
    "music": ("#158F88", "#7FEFE0"),
}

THEME_FIXED = ("GRADIENT", "ACCENT", "BY_ENV", "SPACE_GRADIENT")       # colores de marca: los mismos de noche y de día

# acento de la interfaz (bordes, selección): los tonos que ya usaban las pantallas, legibles sobre el fondo oscuro
ACCENT = {
    "events": "#F50D8A", "studio": "#E8B04A", "edits": "#4C8DF6", "graphics": "#9B6BFF",
    "vector": "#4CC38A", "flow": "#2EC4D6", "fashion": "#FF7A59",
    "forms": "#A8D84A", "sculpt": "#D77BEB", "render": "#D9A070", "video": "#4FB0FF", "motion": "#4FB0FF", "music": "#3ADBC8", "cinematics": "#8FF0C4", "engineering": "#FFC27A",
}

# el color por entorno (D-503): (acento, degradado oscuro, claro). Un tono por módulo dentro de la familia de su entorno; los comunes
# cambian con él. Solo lo usa el marco nuevo (`env=`): sin entorno, los de arriba.
BY_ENV = {
    "PF-PHO": {"events": ("#FE853E", "#B54000", "#FE852A"),
               "studio": ("#FFB42D", "#B57208", "#FCB613"),
               "edits": ("#F6DC42", "#B79401", "#F0DF33"),
               "flow": ("#EAB07D", "#BC6107", "#ECB073")},
    "PF-CRV": {"graphics": ("#AD7BFE", "#6D33D7", "#B576FE"),
               "vector": ("#8E9AFF", "#4058CB", "#9598FE"),
               "edits": ("#D5BDFD", "#9271DE", "#DABAFE"),
               "flow": ("#DF82FB", "#9736CA", "#E77CF8")},
    "PF-FSH": {"fashion": ("#FE7972", "#C30839", "#FE7A69"),
               "graphics": ("#FEA8B7", "#CC527D", "#FEA9B3"),
               "vector": ("#FDBCA6", "#DC6048", "#FDBDA1")},
    "PF-3D": {"forms": ("#B3E635", "#889A06", "#A5EA37"),
              "sculpt": ("#5DD972", "#2C9302", "#3FDB78"),
              "render": ("#E3EA89", "#ADA203", "#DDEC84")},
    "PF-VID": {"video": ("#4FB0FF", "#0B62B8", "#7CC8FF"),
               "motion": ("#4FB0FF", "#0B62B8", "#7CC8FF")},
    "PF-MUS": {"music": ("#3ADBC8", "#158F88", "#7FEFE0")},
}
for _d in (GRADIENT, ACCENT, BY_ENV["PF-VID"]):          # PODCAST y BROADCAST, el tono de su familia: el de Motion
    _d["podcast"] = _d["broadcast"] = _d["motion"]


def tones(module: str, env: str = "") -> tuple[str, str, str]:
    """(acento, oscuro, claro) de un módulo, en un entorno si se da y lo trae."""
    got = BY_ENV.get(env, {}).get(module)
    return got or (ACCENT[module], *(GRADIENT.get(module) or SPACE_GRADIENT[module]))


# pictograma en una rejilla de 48: trazo blanco; las piezas con «FILL» van rellenas
_GLYPH = {
    "broadcast": '<circle cx="24" cy="24" r="3"/><path d="M15.500 32.500a12 12 0 0 1 0-17M32.500 15.500a12 12 0 0 1 0 17M10 38a20 20 0 0 1 0-28M38 10a20 20 0 0 1 0 28"/>',
    "podcast": '<rect x="18.500" y="8" width="11" height="19" rx="5.500" fill="#fff"/><path d="M12.500 22.500a11.500 11.500 0 0 0 23 0M24 34v6M17.500 40h13"/>',
    "music": '<path d="M18 34V12l19-3.500v21"/><circle cx="13.500" cy="34" r="4.500" fill="#fff"/><circle cx="32.500" cy="29.500" r="4.500" fill="#fff"/>',
    "video": '<rect x="9" y="12" width="30" height="24" rx="4"/><path d="M21 19.5v9l7.5-4.5Z" fill="#fff"/>',
    "motion": '<path d="M12 34C16 16 28 14 36 14"/><g fill="#fff"><rect x="7.5" y="31" width="7" height="7" rx="1"/><circle cx="37" cy="14" r="3.6"/>'
              '<circle cx="20" cy="20.5" r="2.4"/></g>',
    "events": '<rect x="9" y="17" width="24" height="19" rx="3"/><circle cx="17" cy="25" r="2.6"/>'
              '<path d="M33 31l-6-5-9 8"/><path d="M15 12h21a3 3 0 0 1 3 3v15"/>',
    "studio": '<path d="M9 15h30M9 24h30M9 33h30"/><g fill="#fff"><circle cx="30" cy="15" r="4"/>'
              '<circle cx="17" cy="24" r="4"/><circle cx="26" cy="33" r="4"/></g>',
    "edits": '<path d="M9 26l15 8 15-8"/><path d="M9 33l15 8 15-8"/><path d="M24 9 39 17 24 25 9 17Z"/>',
    "graphics": '<rect x="22" y="22" width="16" height="16" rx="2.5"/><circle cx="18" cy="18" r="8.5"/>',
    "vector": '<path d="M10 35C14 15 34 15 38 35"/><path d="M13 13h22"/><g fill="#fff"><rect x="7" y="32" width="6" '
              'height="6"/><rect x="35" y="32" width="6" height="6"/><circle cx="13" cy="13" r="2.5"/>'
              '<circle cx="35" cy="13" r="2.5"/></g>',
    "flow": '<path d="M24 14c-4-3-9-4-14-3v25c5-1 10 0 14 3 4-3 9-4 14-3V11c-5-1-10 0-14 3z"/><path d="M24 14v25"/>',
    "fashion": '<path d="M18 10l-9 5 3.5 7.5 4.5-2.5v19h14V20l4.5 2.5L39 15l-9-5"/>'
               '<path d="M18 10c1 3.5 3 5 6 5s5-1.5 6-5"/>',
    # 3D: cubo con flecha de empujar, esfera con meridiano y gubia, esfera sobre el suelo con el sol
    "forms": '<path d="M24 9 37 16.5V31.5L24 39 11 31.5V16.5Z"/><path d="M11 16.5 24 24 37 16.5M24 24V39"/>'
             '<path d="M30.5 20.2v-7" stroke-width="2.4"/><path d="m27.8 15.6 2.7-3.2 2.7 3.2" stroke-width="2.4"/>',
    "sculpt": '<circle cx="24" cy="25" r="13"/><path d="M11.5 25.5c4 5 21 5 25 0"/><path d="M24 12c-6.5 4-6.5 22 0 26"/>'
              '<path d="M31 9.5c2.5 1.4 4 3.2 4.6 5.2" stroke-width="2.4"/>',
    "render": '<circle cx="20" cy="27" r="11"/><path d="M13 31a8 8 0 0 0 10.5 3.5"/><path d="M8 41h24" stroke-width="2.4"/>'
              '<path d="M36 7v4M36 19v4M28 15h4M40 15h4M30.3 9.3l2.2 2.2M39.5 18.5l2.2 2.2M30.3 20.7l2.2-2.2'
              'M39.5 11.5l2.2-2.2" stroke-width="2.2"/>',
}


def _tile(gid: str) -> str:
    if _day():
        return f'<path d="M13 1 H36 Q47 1 47 12 V36 Q47 47 36 47 H12 Q1 47 1 36 V13 Z" fill="url(#{gid})"/>'
    return (f'<path d="M12 1 H36 Q47 1 47 12 V36 Q47 47 36 47 H12 Q1 47 1 36 V12 Z" fill="url(#{gid})"/>'
            '<path d="M1 13 L13 1 H1 Z" fill="#07090F"/>')


def svg(module: str, size: int = 48, muted: bool = False, env: str = "") -> str:
    """SVG del logo de un módulo. `muted` = apagado (módulo no elegido o sin licencia): gris con el pictograma."""
    if module in SPACE_GRADIENT:
        return _space_svg(module, size, muted)
    if module not in _GLYPH:
        raise KeyError(module)
    dark, light = ("#3A4258", "#5A6278") if muted else tones(module, env)[1:]
    gid = "g_" + module
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 48 48">'
            f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{light}"/>'
            f'<stop offset="1" stop-color="{dark}"/></linearGradient></defs>'
            f'{_tile(gid)}'
            '<g fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round" stroke-width="3">'
            f'{_GLYPH[module]}</g></svg>')


# ---------------------------------------------------------------- logos de los espacios (aprobada la «C · Insignia con
# su módulo»): círculo con el degradado del espacio y pictograma blanco; abajo a la derecha, el logo del módulo sobre
# el que trabaja. Se piden con el id del workspace sin «ws:» (`svg("tattoo")`, `pixmap("tattoo", 24)`).
SPACE_GRADIENT = {
    "tattoo": ("#C2183F", "#FF6F8E"),
    "dtf": ("#E0431F", "#FFA06B"),
    "brand": ("#6A2BD9", "#C39BFF"),
    "signage": ("#0A8FA6", "#6DE6F2"),
    "engraving": ("#9C7440", "#E6C38F"),
    "illustration": ("#2F7BE0", "#8CCBFF"),
    "portrait": ("#D99A1E", "#FFD86E"),
    "product": ("#2F6BFF", "#7FB8FF"),
    "real-estate": ("#12A36B", "#6EE6AE"),
    "food": ("#E08A10", "#FFD06B"),
    "celebration": ("#D60D78", "#FF79BC"),
    "nightlife": ("#7A2BE0", "#D08BFF"),
    "sports": ("#0E8A5A", "#5FE3A6"),
    "accessory": ("#B8336A", "#FF8FB8"),
    "footwear": ("#C2571F", "#FFA66B"),
    "jewelry": ("#1F8FA6", "#8FEFFF"),
    "interior-design": ("#5B6B2F", "#C6D96B"),
    "automotive": ("#3A4C8F", "#8FA6FF"),
    "live": ("#D81B2A", "#FF6E5E"),          # PhootFlow en directo (D-243): rojo de grabación
    "print3d": ("#4F8A06", "#C8EC4E"),       # Impresión 3D (D-359): verde lima
    "cinematics": ("#16855C", "#86E8BC"),    # D-515, D-542 (apagados de fábrica: `cinematics_shell`)
    "engineering": ("#A35A12", "#FFC27A"),
}
SPACE_ACCENT = {"print3d": "#B7EE6A", "jewelry": "#8FEFFF", "cinematics": ACCENT["cinematics"], "engineering": ACCENT["engineering"]}     # lo activo dentro del espacio, si no es el tono oscuro de su degradado
SPACE_BASE = {
    "tattoo": "vector",
    "dtf": "graphics",
    "brand": "graphics",
    "signage": "graphics",
    "engraving": "vector",
    "illustration": "vector",
    "portrait": "studio",
    "product": "studio",
    "real-estate": "studio",
    "food": "studio",
    "celebration": "events",
    "nightlife": "events",
    "sports": "events",
    "accessory": "graphics",
    "footwear": "graphics",
    "jewelry": "forms",
    "interior-design": "graphics",
    "automotive": "studio",
    "live": "events",
    "print3d": "forms",
    "cinematics": "render",
    "engineering": "forms",
}
_SPACE_GLYPH = {
    "tattoo": '<path d="M14 34 L30 18"/><path d="M27 15 l6 6"/><path d="M31 13 l4 4"/><path d="M14 34 l-3 3"/><path d="M20 28 l-4 -4"/>',
    "dtf": '<path d="M17 13 l-6 4 3 6 3-2 v14 h14 V21 l3 2 3-6 -6-4 q-4 4 -14 0z"/><path d="M20 26 h8"/><path d="M20 30 h5"/>',
    "brand": '<path d="M24 11 l4 9 9 1 -7 6 2 9 -8-5 -8 5 2-9 -7-6 9-1z"/>',
    "signage": '<path d="M9 30 V18 h20 l6 6 4 2 v4 z"/><circle cx="16" cy="32" r="3"/><circle cx="32" cy="32" r="3"/><path d="M29 18 v7 h9"/>',
    "engraving": '<path d="M18 11 h12 v8 l-6 6 -6-6z"/><path d="M24 25 v6"/><path d="M14 36 h20"/><path d="M20 31 l4 5 4-5"/>',
    "illustration": '<path d="M33 11 l4 4 -14 14 -5 1 1-5z"/><path d="M18 30 q-6 2 -6 7 q5 0 7-5"/>',
    "portrait": '<circle cx="24" cy="19" r="6"/><path d="M13 36 q2-9 11-9 q9 0 11 9"/>',
    "product": '<path d="M24 11 l12 6 v14 l-12 6 -12-6 V17z"/><path d="M12 17 l12 6 12-6"/><path d="M24 23 v14"/>',
    "real-estate": '<path d="M11 23 L24 12 37 23"/><path d="M15 20 v16 h18 V20"/><path d="M21 36 v-8 h6 v8"/>',
    "food": '<circle cx="26" cy="25" r="9"/><path d="M12 12 v8 q0 3 3 3 v13"/><path d="M15 12 v6"/>',
    "celebration": '<circle cx="19" cy="27" r="7"/><circle cx="29" cy="27" r="7"/><path d="M22 12 l2 3 2-3"/>',
    "nightlife": '<circle cx="24" cy="27" r="9"/><path d="M15 27 h18"/><path d="M24 18 q-5 9 0 18 q5-9 0-18"/><path d="M24 18 v-7"/>',
    "sports": '<circle cx="24" cy="24" r="12"/><path d="M24 17 l6 4 -2 7 h-8 l-2-7z"/><path d="M24 17 v-5"/><path d="M30 21 l6-2"/><path d="M18 21 l-6-2"/>',
    "accessory": '<path d="M13 19 h22 l-2 17 H15z"/><path d="M19 19 v-2 a5 5 0 0 1 10 0 v2"/>',
    "footwear": '<path d="M10 32 V18 h7 l3 6 q8 1 13 4 q4 2 4 4 z"/><path d="M10 32 h27"/>',
    "jewelry": '<path d="M16 13 h16 l5 7 -13 16 -13-16z"/><path d="M11 20 h26"/><path d="M20 13 l4 7 4-7"/>',
    "interior-design": '<path d="M12 26 v-6 a3 3 0 0 1 6 0 v4 h12 v-4 a3 3 0 0 1 6 0 v6 v6 H12z"/><path d="M14 32 v4"/><path d="M34 32 v4"/>',
    "automotive": '<path d="M10 30 v-5 l4-7 h18 l5 7 v5z"/><circle cx="17" cy="31" r="3"/><circle cx="31" cy="31" r="3"/><path d="M14 23 h21"/>',
    "cinematics": '<path d="M10 22H38V37H10Z"/><path d="M10 21.5 36.5 13.5"/><path d="M17 13.9 21 17.6M25 11.4 29 15.2" stroke-width="2.6"/>'
                  '<path d="M20.5 26v7.2l6.4-3.6Z" fill="#fff" stroke-width="2"/>',
    # una rueda dentada con su medida
    "engineering": '<circle cx="24" cy="21" r="8"/><circle cx="24" cy="21" r="2.4"/><path d="M24 13v-4M24 33v-4M16 21h-4M36 21h-4M18.3 15.3l-2.8-2.8M32.5 29.5l-2.8-2.8M29.7 15.3l2.8-2.8M15.5 29.5l2.8-2.8"/>'
                   '<path d="M12 38h24M12 36v4M36 36v4" stroke-width="2.4"/>',
    # la boquilla sobre dos capas (D-359)
    "print3d": '<path d="M17 11 h14 v7 l-5 6 h-4 l-5-6z"/><path d="M13 30 h22"/><path d="M11 36 h26"/>',
    # «REC y ondas» (D-243): el punto lleno de grabar con dos ondas a cada lado
    "live": '<circle cx="24" cy="24" r="5" fill="#fff" stroke="none"/><path d="M16 17 a10 10 0 0 0 0 14"/>'
            '<path d="M32 17 a10 10 0 0 1 0 14"/><path d="M11 12 a17 17 0 0 0 0 24"/><path d="M37 12 a17 17 0 0 1 0 24"/>',
}
SPACES = tuple(SPACE_GRADIENT)


def _space_svg(space: str, size: int, muted: bool) -> str:
    dark, light = ("#3A4258", "#5A6278") if muted else SPACE_GRADIENT[space]
    gid = "s_" + space.replace("-", "_")
    mod = svg(SPACE_BASE[space], 48, muted)
    inner = mod[mod.index(">") + 1:mod.rindex("</svg>")].replace('id="g_', 'id="sm_').replace("url(#g_", "url(#sm_")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 48 48">'
            f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{light}"/>'
            f'<stop offset="1" stop-color="{dark}"/></linearGradient></defs>'
            f'<circle cx="23" cy="23" r="22" fill="url(#{gid})"/>'
            '<g fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round" stroke-width="3" '
            f'transform="translate(23 23) scale(.86) translate(-24 -24)">{_SPACE_GLYPH[space]}</g>'
            '<g transform="translate(30 30) scale(.375)"><rect x="-3" y="-3" width="54" height="54" rx="15" '
            f'fill="{T.SURFACE if _day() else "#07090F"}"/>{inner}</g></svg>')


SCHEME = None        # el marco nuevo, encendido: dice en qué entorno se pinta cada logo (`shade`) y cada trabajo (`work_env`); None = los de siempre


def env_now(module: str) -> str:
    try:
        return SCHEME.shade(module) if SCHEME is not None and module in GRADIENT else ""
    except RuntimeError:                       # la ventana ya se ha cerrado
        return ""


def env_of_work(module: str, path: str = "") -> str:
    """El entorno en que se trabajó (o el de la casa del módulo), para su logo."""
    try:
        return SCHEME.work_env(module, path) if SCHEME is not None and module in GRADIENT else ""
    except RuntimeError:
        return ""


def pixmap(module: str, size: int, muted: bool = False, dpr: float = 2.0, opacity: float = 1.0, env: str = ""):
    """QPixmap nítido (pintado a `size`·`dpr`); `opacity` < 1 = atenuado (módulo no elegido en el carril)."""
    return _pixmap(module, size, muted, dpr, opacity, env or env_now(module))


@T.picture
def _pixmap(module: str, size: int, muted: bool, dpr: float, opacity: float, env: str):
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    px = int(round(size * dpr))
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(opacity)
    QSvgRenderer(QByteArray(svg(module, size, muted, env).encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def qicon(module: str, size: int = 24, dim_off: bool = False, env: str = ""):
    """QIcon con el logo: a color marcado; sin marcar, a color o atenuado (`dim_off`, como en el carril);
    apagado en gris si el botón está desactivado."""
    return _qicon(module, size, dim_off, env or env_now(module))


@T.picture
def _qicon(module: str, size: int, dim_off: bool, env: str):
    from PySide6.QtGui import QIcon
    ic = QIcon()
    off = pixmap(module, size, opacity=.5 if dim_off else 1.0, env=env)
    for mode in (QIcon.Normal, QIcon.Active, QIcon.Selected):
        ic.addPixmap(pixmap(module, size, env=env), mode, QIcon.On)
        ic.addPixmap(off if mode == QIcon.Normal else pixmap(module, size, env=env), mode, QIcon.Off)
    ic.addPixmap(pixmap(module, size, muted=True), QIcon.Disabled, QIcon.Off)
    ic.addPixmap(pixmap(module, size, muted=True), QIcon.Disabled, QIcon.On)
    return ic
