"""VECTOR · barra «Dibujo» (maqueta aprobada «VectorMezcla · B + precisión de C»): qué hay en cada grupo y cómo se ve.

Sin ventanas: lo usa `vector_layout` (la distribución, de la sesión de diseño) para la barra de arriba y la paleta
flotante. Reparto aprobado (Selección, Mano y Zoom están siempre, encima de lo del grupo):

- Dibujar: pluma, lápiz, pincel, pintar, borrador.
- Formas: rectángulo, elipse, polígono, línea, generador de formas, mesa de trabajo, reglas de perspectiva
  (decisión de David, «A»).
- Nodos: selección directa, simplificar, corregir grosor.
- Texto: texto, texto en trazado.
- Color: cuentagotas, degradado, relleno (K).
- Combinar: Buscatrazos (menú con unir, menos frente, intersecar, excluir), trazado compuesto, símbolos.

Cada elemento de un grupo es una herramienta del lienzo (`("tool", clave)`), una acción del registro común
(`("action", id, icono)`, se lanza con `actions.bind.run`) o un menú de acciones (`("menu", nombre, icono, [ids])`).
Todas las herramientas del lienzo tienen sitio: en un grupo o siempre a mano (`ALWAYS`, `group_of` = None: elegirlas
no cambia de grupo).

Colores: lo activo en Vector es el verde de la maqueta (`theme.OK`, #4CC38A); el magenta queda para lo común del
Shell. `qss()` = el estilo de la barra y de la paleta con los tokens de `theme.py`.
"""
from __future__ import annotations

import theme as T

GREEN = T.OK                 # lo activo en Vector (#4CC38A)
TOOL_ON = getattr(T, "SURFACE_4", "#242b3d")   # herramienta activa: el «checked» de theme.QSS (aún sin token)
ALWAYS = ("select", "hand", "zoom")  # siempre a mano, encima de lo del grupo

GROUPS = [
    ("draw", "Dibujar", [("tool", "pen"), ("tool", "pencil"), ("tool", "brush"), ("tool", "paint"),
                         ("tool", "erase")]),
    ("shapes", "Formas", [("tool", "rect"), ("tool", "ellipse"), ("tool", "polygon"), ("tool", "line"),
                          ("tool", "builder"), ("tool", "artboard"), ("tool", "perspective")]),
    ("nodes", "Nodos", [("tool", "direct"), ("action", "vector.object.simplify", "simplify"), ("tool", "width")]),
    ("text", "Texto", [("tool", "text"), ("action", "vector.text.on_path", "text_path")]),
    ("color", "Color", [("tool", "eyedropper"), ("tool", "gradient"), ("tool", "fill")]),
    ("combine", "Combinar", [("menu", "Buscatrazos", "pf_unite", ["vector.bool.unite", "vector.bool.minus_front",
                                                                  "vector.bool.intersect", "vector.bool.exclude"]),
                             ("menu", "Trazado compuesto", "compound", ["vector.object.compound",
                                                                         "vector.object.release_compound"]),
                             ("menu", "Símbolos", "symbol", ["vector.object.symbol_create",
                                                             "vector.object.symbol_detach"])]),
]
KEYS = [g for g, _n, _items in GROUPS]
NAMES = {g: n for g, n, _items in GROUPS}

# Grupo «Técnico» (D-216, aprobado «A», en azul): solo existe con una capa técnica activa (lo pone y lo quita
# `vector_technical_ui`); no es uno de los seis de arriba, que no cambian.
TECH = ("tech", "Técnico", [("tool", "tec_line"), ("tool", "tec_circle"), ("tool", "tec_arc"),
                            ("tool", "tec_ellipse"), ("tool", "tec_spline"), ("tool", "tec_point"),
                            ("tool", "tec_trim"), ("tool", "tec_extend"), ("tool", "tec_fillet"),
                            ("tool", "tec_split"),
                            ("action", "vector.tech.construction", "tec_constr"),
                            ("menu", "Capa técnica", "tec_layer", ["vector.tech.new_layer", "vector.tech.make",
                                                                    "vector.tech.make_normal",
                                                                    "vector.tech.contours", "vector.tech.to_forms", "vector.file.open_dxf",
                                                                    "vector.file.save_dxf"])])
TECH_ICONS = {t: t for t in ("tec_line", "tec_circle", "tec_arc", "tec_ellipse", "tec_spline", "tec_point",
                             "tec_trim", "tec_extend", "tec_fillet", "tec_split")}
ALL_GROUPS = GROUPS + [TECH]
NAMES[TECH[0]] = TECH[1]
BLUE = T.TECH   # tinta y grupo de la capa técnica

# iconos que faltaban (se registran en el juego común sin tocar icons.py, como hace vector.py)
ICONS = {
    "text_path": '<path d="M3 18c4-9 14-9 18 0" opacity=".45"/><path d="M8 7V5h8v2M12 5v8"/>',
    "symbol": '<rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/>'
              '<path d="M11 7h4a2 2 0 0 1 2 2v4" opacity=".6"/>',
}


def register_icons() -> None:
    import icons as I
    for k, v in ICONS.items():
        I._P.setdefault(k, v)


def items(group: str) -> list:
    """Lo que la paleta flotante enseña con ese grupo: Selección y Mano y luego lo del grupo."""
    own = next((its for g, _n, its in ALL_GROUPS if g == group), GROUPS[0][2])
    return [("tool", t) for t in ALWAYS] + list(own)


def tools(group: str) -> list[str]:
    """Las herramientas del grupo (sin Selección ni Mano)."""
    own = next((its for g, _n, its in ALL_GROUPS if g == group), [])
    return [it[1] for it in own if it[0] == "tool"]


def group_of(tool: str) -> str | None:
    """El grupo de una herramienta; None si está siempre (Selección, Mano) o en ninguno (mesa, perspectiva, zoom):
    elegirla no cambia de grupo."""
    if tool in ALWAYS:
        return None
    return next((g for g, _n, its in ALL_GROUPS if ("tool", tool) in its), None)


def action_ids() -> list[str]:
    out = []
    for _g, _n, its in ALL_GROUPS:
        for it in its:
            if it[0] == "action":
                out.append(it[1])
            elif it[0] == "menu":
                out += it[3]
    return out


def qss() -> str:
    """Estilo de la barra «Dibujo» y de la paleta flotante con los tokens de theme.py."""
    return f"""
QFrame#vxCtx {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QFrame#vxCtx QFrame#vecCtx {{ background: transparent; border: 0; }}
QLabel#vxLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QFrame#vxSeg {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QPushButton#vxGroup {{ height: 34px; min-height: 34px; padding: 0 16px; border: 0; border-radius: 7px;
    background: transparent; color: {T.ICON}; font-size: 13px; font-weight: 500; }}
QPushButton#vxGroup:hover {{ color: {T.WHITE}; }}
QPushButton#vxGroup:checked {{ background: {GREEN}; color: {T.BORDER}; font-weight: 700; }}
QPushButton#vxGroupTech {{ height: 34px; min-height: 34px; padding: 0 16px; border: 1px solid {BLUE};
    border-radius: 7px; background: transparent; color: {BLUE}; font-size: 13px; font-weight: 600; }}
QPushButton#vxGroupTech:checked {{ background: {BLUE}; color: {T.BORDER}; font-weight: 700; }}
QPushButton#vxChip, QToolButton#vxChip {{ height: 28px; min-height: 28px; padding: 0 11px; border-radius: 7px;
    border: 1px solid {T.EDGE}; background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#vxChip:hover, QToolButton#vxChip:hover {{ color: {T.WHITE}; border-color: {T.EDGE_HOVER}; }}
QPushButton#vxChip:disabled {{ color: {T.FAINT}; }}
QToolButton#vxChipOn, QPushButton#vxChipOn {{ height: 28px; min-height: 28px; padding: 0 11px; border-radius: 7px;
    border: 1px solid {GREEN}; background: {T.SURFACE_2}; color: {T.WHITE}; font-size: 12px; }}
QToolButton#vxChip::menu-indicator, QToolButton#vxChipOn::menu-indicator {{ image: none; }}
QFrame#vxPalette {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QFrame#vxPalSep {{ background: {T.LINE}; min-height: 1px; max-height: 1px; margin: 2px 6px; }}
QPushButton#vxTool, QToolButton#vxTool {{ padding: 0; margin: 0; border: 1px solid transparent; border-radius: 9px;
    background: transparent; }}
QPushButton#vxTool:hover, QToolButton#vxTool:hover {{ background: {T.SURFACE_3}; }}
QPushButton#vxTool:checked {{ background: {TOOL_ON}; border: 1px solid {GREEN}; }}
QToolButton#vxTool::menu-indicator {{ image: none; }}
"""
