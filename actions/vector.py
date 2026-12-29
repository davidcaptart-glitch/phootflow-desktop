"""Acciones de Vector. Las funciones las pone `vector_actions.handlers(view)`; la ventana las enlaza con
`vector_actions.attach(view)` (Ctrl+K, recetas de Academy, «Hazlo por mí»).

Las teclas de hoy las instala aún la propia ventana (`VectorView._shortcuts`, las herramientas el lienzo): por eso
van con `via="host"`. Las que solo están en un menú (sin teclas) van con `via="menu"`: los menús de la ventana
(`vector_hooks`) las sacan de aquí. Cuando la sesión de diseño pase los atajos al registro, cambian a `via="shortcut"` o «menu»
sin cambiar ningún id.
"""
from actions.registry import Action, register_all

E = "vector"


def _a(aid, name, keys=(), **kw):
    return Action("vector." + aid, E, name, keys=tuple(keys), **{"via": "host", **kw})


def _doc(aid, name, keys=(), **kw):
    """Cambia el documento y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


def _tool(aid, name, keys, kw=""):
    return _a("tool." + aid, name, keys, kind="tool", keywords="herramienta " + kw)


def _gesture(aid, text, name):
    return _a("gesture." + aid, name, (text,), kind="gesture", effect="none", palette=False)


# herramientas: (clave del lienzo, nombre, teclas, palabras) — la clave es la de vector_canvas.TOOLS
TOOLS = (
    ("select", "Selección", ("V",), "mover flecha"),
    ("direct", "Selección directa (nodos)", ("A",), "nodos puntos"),
    ("pen", "Pluma", ("P",), "bezier trazado curva"),
    ("pencil", "Lápiz (mano alzada)", ("N",), "dibujar libre"),
    ("brush", "Pincel", ("B",), "tableta presion"),
    ("paint", "Pintar (píxeles)", ("Shift+B",), "raster pintura"),
    ("erase", "Borrador vectorial", ("E",), "borrar lineas"),
    ("width", "Corregir grosor", ("W",), "ancho pincel"),
    ("fill", "Relleno", ("K",), "bote pintura colorear"),
    ("builder", "Generador de formas", ("Shift+M",), "unir regiones"),
    ("perspective", "Reglas de perspectiva", ("Shift+P",), "punto de fuga"),
    ("rect", "Rectángulo", ("M",), "forma cuadrado"),
    ("ellipse", "Elipse", ("L",), "forma circulo"),
    ("polygon", "Polígono y estrella", ("Y",), "forma estrella"),
    ("line", "Línea", ("\\",), "recta"),
    ("text", "Texto", ("T",), "escribir letra"),
    ("eyedropper", "Cuentagotas", ("I",), "color"),
    ("gradient", "Degradado", ("G",), "color"),
    ("artboard", "Mesa de trabajo", ("Shift+O",), "pagina lienzo"),
    ("hand", "Mano", ("H",), "desplazar"),
    ("zoom", "Zoom", ("Z",), "acercar"),
    ("tec_line", "Línea técnica", ("Shift+L",), "tecnico mm recta cad"),
    ("tec_circle", "Círculo", ("Shift+C",), "tecnico mm radio cad"),
    ("tec_arc", "Arco", ("Shift+A",), "tecnico mm radio cad"),
    ("tec_ellipse", "Elipse técnica", ("Shift+E",), "tecnico mm cad"),
    ("tec_spline", "Curva libre", ("Shift+S",), "tecnico mm spline cad"),
    ("tec_point", "Punto", ("Shift+D",), "tecnico mm cad"),
    ("tec_trim", "Recortar", ("Shift+T",), "tecnico cortar trozo sobra"),
    ("tec_extend", "Alargar", ("Shift+G",), "tecnico prolongar extender"),
    ("tec_fillet", "Redondear esquina", ("Shift+R",), "tecnico empalmar empalme radio chaflan"),
    ("tec_split", "Partir", ("Shift+K",), "tecnico dividir cortar en dos"),
)

ALIGN = (("left", "Alinear a la izquierda"), ("hcenter", "Centrar en horizontal"), ("right", "Alinear a la derecha"),
         ("top", "Alinear arriba"), ("vcenter", "Centrar en vertical"), ("bottom", "Alinear abajo"))
BOOL = (("unite", "Unir"), ("minus_front", "Menos frente"), ("intersect", "Intersecar"), ("exclude", "Excluir"))
VIEW = (("rulers", "Reglas", ("Ctrl+R",)), ("guides", "Ver las guías", ("Ctrl+Alt+R",)),
        ("lock_guides", "Bloquear las guías", ()), ("grid", "Cuadrícula", ("Ctrl+'",)),
        ("snap", "Imán", ("Ctrl+U",)), ("snap_points", "Imán a nodos y objetos", ()),
        ("snap_grid", "Imán a la cuadrícula", ("Ctrl+Shift+'",)))
BLEND = (("normal", "Normal"), ("multiply", "Multiplicar"), ("screen", "Trama"), ("overlay", "Superponer"),
         ("darken", "Oscurecer"), ("lighten", "Aclarar"), ("color_dodge", "Sobreexponer color"),
         ("color_burn", "Subexponer color"), ("hard_light", "Luz fuerte"), ("soft_light", "Luz suave"),
         ("difference", "Diferencia"), ("exclusion", "Exclusión"), ("hue", "Tono"), ("saturation", "Saturación"),
         ("color", "Color"), ("luminosity", "Luminosidad"))
WIDTH = (("uniform", "Uniforme"), ("taper", "Afilado en los extremos"), ("taper_start", "Afilado al principio"),
         ("taper_end", "Afilado al final"), ("bulge", "Engrosado en el centro"),
         ("pinch", "Estrechado en el centro"), ("brush", "Pincelada"))
PERSONAS = (("vector", "Modo Vector", ("Ctrl+Alt+1",)), ("brush", "Modo Pincel", ("Ctrl+Alt+2",)),
            ("export", "Modo Exportar", ("Ctrl+Alt+3",)))

ACTIONS = [
    # Archivo
    _a("file.new", "Documento nuevo", ("Ctrl+N",), effect="none", keywords="crear ilustracion"),
    _a("file.save", "Guardar", ("Ctrl+S",), effect="disk", keywords="guardar documento"),
    _a("file.save_as", "Guardar como…", ("Ctrl+Shift+S",), effect="disk"),
    _doc("file.import", "Importar SVG o imagen…", ("Ctrl+Shift+I",), keywords="abrir colocar svg png"),
    _a("file.export", "Exportar…", ("Ctrl+E",), effect="disk", keywords="exportar png svg"),
    _a("file.export_pdf", "Exportar PDF…", effect="disk", via="menu", keywords="pdf imprenta sangrado marcas corte"),
    _a("file.export_eps", "Exportar EPS / PS / DXF…", effect="disk", via="menu",
       keywords="eps postscript dxf corte cad plotter imprenta"),
    _a("file.open_pdf", "Abrir PDF o Illustrator (AI)…", effect="disk", via="menu",
       keywords="pdf ai illustrator adobe abrir importar colocar página indesign affinity corel"),
    _a("file.open_dxf", "Abrir DXF o DWG en capas técnicas…", effect="disk", via="menu",
       keywords="dxf cad autocad abrir importar plano taller capa técnica medidas mm dwg"),
    _a("file.save_dxf", "Guardar DXF de las capas técnicas…", effect="disk", via="menu",
       keywords="dxf cad autocad guardar exportar plano taller r12 mm dwg"),
    _a("file.place_graphics", "Colocar en GRAPHICS", kind="navigate", effect="disk", via="menu",
       keywords="graphics diseño enlazado colocar llevar cartel redes"),
    _a("file.place_flow", "Colocar en FLOW", kind="navigate", effect="disk", via="menu",
       keywords="flow maqueta documento libro album colocar llevar"),
    _doc("tech.new_layer", "Capa técnica nueva", via="menu", keywords="plano cad mm medidas croquis tecnico"),
    _doc("tech.make", "Hacer técnica la capa", via="menu", keywords="plano cad mm exacto croquis tecnico"),
    _doc("tech.make_normal", "Volver a capa normal", via="menu", keywords="quitar tecnica croquis"),
    _a("tech.contours", "Contornos de la capa técnica (abiertos, cruces, listos para FORMS)", (), kind="panel",
       effect="view", via="menu", keywords="contorno cerrado abierto cruce forms extruir comprobar tecnico"),
    _a("tech.to_forms", "Llevar el contorno a FORMS", kind="navigate", effect="disk", via="menu",
       keywords="forms croquis extruir empujar pieza 3d solido tecnico llevar"),
    _a("tech.construction", "Construcción: activar o quitar (líneas de apoyo)", ("Q",), kind="gesture",
       effect="none", keywords="tecnico apoyo discontinua"),
    _a("file.brand_check", "Comprobar marca…", kind="panel", via="menu",
       keywords="marca paleta colores fuentes coherencia identidad"),
    _doc("file.vectorize", "Convertir una imagen en vector…", ("Ctrl+Shift+T",), grant="ai.vectorization",
         keywords="vectorizar calcar trazar imagen"),
    # Edición
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _a("edit.copy", "Copiar", ("Ctrl+C",), effect="none"),
    _doc("edit.cut", "Cortar", ("Ctrl+X",)),
    _doc("edit.paste", "Pegar", ("Ctrl+V",)),
    _doc("edit.paste_in_place", "Pegar en el mismo sitio", ("Ctrl+Shift+V",)),
    _doc("edit.duplicate", "Duplicar", ("Ctrl+D",)),
    _doc("edit.delete", "Eliminar", ("Delete", "Backspace"), keywords="borrar quitar suprimir"),
    _a("edit.select_all", "Seleccionar todo", ("Ctrl+A",)),
    # Objeto
    _doc("object.group", "Agrupar", ("Ctrl+G",)),
    _doc("object.ungroup", "Desagrupar", ("Ctrl+Shift+G",)),
    _doc("arrange.forward", "Traer adelante", ("Ctrl+]",), keywords="orden subir"),
    _doc("arrange.backward", "Enviar atrás", ("Ctrl+[",), keywords="orden bajar"),
    _doc("arrange.front", "Traer al frente", ("Ctrl+Shift+]",), keywords="orden arriba"),
    _doc("arrange.back", "Enviar al fondo", ("Ctrl+Shift+[",), keywords="orden abajo"),
    _doc("object.to_path", "Convertir en trazado (y textos a contornos)", ("Ctrl+Shift+O",),
         keywords="contornos curvas"),
    _doc("object.compound", "Crear trazado compuesto", ("Ctrl+8",), keywords="agujero"),
    _doc("object.release_compound", "Liberar trazado compuesto", ("Ctrl+Alt+Shift+8",)),
    _doc("object.simplify", "Simplificar", ("Ctrl+Alt+L",), keywords="menos nodos suavizar"),
    _doc("object.expand_stroke", "Expandir trazo", keywords="contorno trazo a forma", via="menu"),
    _doc("object.offset_path", "Desplazar trazado…", keywords="contorno paralelo margen", via="menu"),
    _doc("object.symbol_create", "Crear símbolo", keywords="copias enlazadas componente", via="menu"),
    _doc("warp.arc", "Deformar: arco", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.arc_lower", "Deformar: arco por abajo", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.arc_upper", "Deformar: arco por arriba", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.arch", "Deformar: puente", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.bulge", "Deformar: abombar", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.flag", "Deformar: bandera", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.wave", "Deformar: ola", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.fish", "Deformar: pez", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.rise", "Deformar: subida", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.inflate", "Deformar: inflar", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.squeeze", "Deformar: apretar", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.twist", "Deformar: torcer", keywords="sobre envolvente curvar texto letras warp", via="menu"),
    _doc("warp.mesh", "Deformar con una malla", keywords="malla puntos sobre letras", via="menu"),
    _doc("warp.shape", "Deformar con la forma de encima", keywords="sobre molde envolvente", via="menu"),
    _doc("warp.options", "Opciones de deformar…", keywords="curvar perspectiva malla sobre", via="menu"),
    _doc("warp.edit", "Editar lo deformado", keywords="texto original sobre contenido", via="menu"),
    _doc("warp.expand", "Convertir lo deformado en trazados", keywords="expandir sobre", via="menu"),
    _doc("warp.release", "Quitar la deformación", keywords="soltar sobre malla", via="menu"),
    _doc("weave.create", "Entrelazar", keywords="nudo celta anillos trenza cruzar por encima debajo weave", via="menu"),
    _doc("weave.options", "Opciones de entrelazar…", keywords="separación nudo cruces", via="menu"),
    _doc("weave.invert", "Invertir los cruces", keywords="entrelazar por encima debajo", via="menu"),
    _doc("weave.alternate", "Volver a alternar los cruces", keywords="entrelazar por encima debajo", via="menu"),
    _doc("weave.expand", "Convertir el entrelazado en trazados", keywords="expandir nudo", via="menu"),
    _doc("weave.release", "Quitar el entrelazado", keywords="soltar nudo", via="menu"),
    _doc("pattern.create", "Crear patrón con lo elegido", keywords="motivo repetir sin costura baldosa estampado", via="menu"),
    _doc("pattern.fill", "Rellenar con el patrón", keywords="motivo estampado relleno", via="menu"),
    _doc("pattern.edit", "Editar el patrón", keywords="motivo baldosa", via="menu"),
    _doc("pattern.options", "Opciones del patrón…", keywords="ladrillo medio salto escala giro baldosa", via="menu"),
    _doc("object.symbol_detach", "Desvincular del símbolo", keywords="soltar copia", via="menu"),
    _doc("text.on_path", "Texto en trazado", keywords="curva circulo arco", via="menu"),
    _doc("text.on_path_options", "Opciones de texto en trazado…", keywords="curva circulo", via="menu"),
    _doc("text.release_path", "Soltar texto del trazado", keywords="curva", via="menu"),
    _doc("fx.shadow", "Añadir sombra", keywords="efecto sombra paralela", via="menu"),
    _doc("fx.inner_shadow", "Añadir sombra interior", keywords="efecto", via="menu"),
    _doc("fx.glow", "Añadir resplandor exterior", keywords="efecto brillo neon", via="menu"),
    _doc("fx.inner_glow", "Añadir resplandor interior", keywords="efecto brillo", via="menu"),
    _doc("fx.blur", "Añadir desenfoque", keywords="efecto difuminar", via="menu"),
    _doc("fx.clear", "Quitar los efectos", keywords="efecto sombra", via="menu"),
] + [_doc("stroke.width_" + k, "Ancho del trazo: " + n.lower(), keywords="perfil anchura grosor variable afilar",
          via="menu") for k, n in WIDTH] + [
    _doc("style.swap", "Intercambiar relleno y trazo", ("Shift+X",), keywords="color"),
    _doc("style.default", "Colores por defecto", ("D",), keywords="negro blanco"),
] + [_doc("align." + k, n, keywords="alinear") for k, n in ALIGN] \
  + [_doc("bool." + k, n, keywords="buscatrazos booleana", via="menu") for k, n in BOOL] \
  + [_doc("layer.blend_" + k, "Fusión: " + n, kind="toggle", keywords="modo fusion capa", via="menu")
     for k, n in BLEND] + [
    _doc("layer.clip", "Recortar a la de abajo", kind="toggle", keywords="mascara recorte capa", via="menu"),
    _doc("layer.lock_alpha", "Bloquear la transparencia", kind="toggle", keywords="pintura alfa capa", via="menu"),
    _doc("layer.mask_paint", "Añadir máscara de pintura", keywords="mascara capa ocultar", via="menu"),
    _doc("layer.mask_from_shape", "Máscara con la forma de encima", keywords="mascara recorte forma", via="menu"),
    _doc("layer.mask_invert", "Invertir la máscara", keywords="mascara", via="menu"),
    _doc("layer.mask_toggle", "Ver u ocultar la máscara", kind="toggle", keywords="mascara", via="menu"),
    _doc("layer.mask_remove", "Quitar la máscara", keywords="mascara", via="menu"),
    _a("layer.mask_mode", "Pintar en la máscara", kind="toggle", keywords="mascara pintura pincel", via="menu"),
] + [
    # Ver
    _a("view.zoom_in", "Acercar", ("Ctrl+=", "Ctrl++"), keywords="zoom"),
    _a("view.zoom_out", "Alejar", ("Ctrl+-",), keywords="zoom"),
    _a("view.fit", "Ver todo", ("Ctrl+0",), keywords="zoom encajar"),
    _a("view.fit_artboard", "Encajar la mesa", ("Ctrl+Shift+0",), keywords="zoom"),
    _a("view.actual", "Tamaño real (100 %)", ("Ctrl+1",), keywords="zoom"),
    _a("view.rotate_left", "Girar la vista a la izquierda", ("Ctrl+Alt+Left",), keywords="rotar lienzo"),
    _a("view.rotate_right", "Girar la vista a la derecha", ("Ctrl+Alt+Right",), keywords="rotar lienzo"),
    _a("view.rotate_reset", "Vista sin girar", ("Ctrl+Alt+0",), keywords="rotar lienzo"),
    _doc("view.grid_iso", "Cuadrícula isométrica", via="menu", keywords="rejilla isometrica perspectiva cubo pixel"),
    _doc("view.grid_options", "Opciones de la cuadrícula…", via="menu", keywords="rejilla celda tamaño isometrica"),
] + [_a("view." + k, n, keys, kind="toggle", keywords="ver") for k, n, keys in VIEW] \
  + [_a("persona." + k, n, keys, kind="navigate", keywords="modo") for k, n, keys in PERSONAS] \
  + [_tool(k, n, keys, kw) for k, n, keys, kw in TOOLS] + [
    _gesture("alt_drag", "Alt+arrastrar", "Duplicar al arrastrar"),
    _gesture("ctrl_free", "Ctrl al arrastrar", "Sin imán (o dibujo libre fuera de la perspectiva)"),
]

register_all(ACTIONS)


# Herramientas para la IA (E1 de D-380/D-381): `vector_ai_core` + `ai_system/vector_host.py`. Como las de Graphics y
# Flow: parámetros comprobados, ids de objeto estables, medidas en la unidad del dibujo (px o mm). Leer = effect none;
# cambiar = un paso que se deshace. Fuera: borrar, exportar, guardar y compartir (siempre un clic de la persona).
VECTOR_AI = True     # abiertas a la IA (ai=True); tests/test_ai_tools_views.py las cuenta

_N = {"type": "number", "min": -100000, "max": 100000}
_POS = {"type": "number", "min": 0.01, "max": 100000}
_IDS = {"type": "str", "required": True, "max_len": 4000, "help": "ids separados por comas (vector.doc.read)"}
_ID = {"type": "str", "required": True, "max_len": 64, "help": "id del objeto (vector.doc.read)"}
_COL = {"type": "str", "max_len": 9, "help": "#RRGGBB, #RRGGBBAA o none"}
_LAYER = {"type": "str", "max_len": 64, "help": "id de la capa (sin ella, la de arriba)"}
_NAME = {"type": "str", "max_len": 60}
_W = dict(_POS, help="grosor del trazo en la unidad del dibujo")
_PAINT = {"fill": dict(_COL, help="relleno: #RRGGBB o none"), "stroke": dict(_COL, help="trazo: #RRGGBB o none"),
          "stroke_w": _W}
_ADDED = {"id": "id del objeto nuevo", "element": "cómo queda (caja, colores)"}


def _vread(aid, name, doc, params=None, result=None):
    return _a(aid, name, effect="none", palette=False, ai=VECTOR_AI, ai_doc=doc, params=params or {},
              result=result or {}, keywords="ia herramienta leer")


def _vedit(aid, name, doc, params=None, result=None):
    return _doc(aid, name, palette=False, ai=VECTOR_AI, ai_doc=doc, params=params or {},
                result=result or _ADDED, keywords="ia herramienta")


AI_ACTIONS = [
    _vread("doc.read", "Leer el dibujo", "El dibujo: medida y unidad de la mesa, fondo, capas y sus objetos (id, "
           "tipo, nombre, caja x y ancho alto, relleno, trazo y grosor, texto, simetría, piezas de un grupo) y la marca "
           "si la hay.", {}, {"document": "name, unit, width, height, background, layers[{id, elements}]"}),
    _vread("doc.check", "Comprobar el dibujo", "Lo que fallaría: vacío, objetos fuera de la mesa o cortados por un "
           "borde, sin relleno ni trazo, líneas más finas de 0,3 mm (en mm), poco contraste con el fondo, textos "
           "vacíos. Cada aviso puede traer fix = {tool, params}. No cambia nada.", {},
           {"issues": "[{rule, severity error|warn|info, element, text, fix?}]", "counts": "por gravedad"}),
    _vread("pieces.list", "Piezas para componer", "Motivos hechos con números (corazón, hoja, estrella, sol, luna, "
           "nube, rayo, flecha, cinta, corona, montañas, ola, espiral, rosa de línea, huella, laurel, diamante, aro, "
           "flor, gato): se ponen con vector.add.piece y quedan como trazados editables.", {},
           {"pieces": "[{id, name, line}]"}),
    _a("doc.new", "Dibujo nuevo (IA)", kind="navigate", effect="view", palette=False, ai=VECTOR_AI,
       ai_doc="Crea el dibujo del encargo: una mesa de width × height en unit (px para pantalla, mm para imprimir, "
              "estampar o tatuar) o una medida con nombre (preset: A4 vertical, Post cuadrado, Icono 512…). "
              "background = color del fondo o none (transparente, para estampar o recortar).",
       params={"width": dict(_POS, default=1080), "height": dict(_POS, default=1080),
               "unit": {"type": "choice", "choices": ["px", "mm"], "default": "px"},
               "preset": {"type": "str", "max_len": 40}, "name": {"type": "str", "max_len": 120},
               "background": dict(_COL, default="#FFFFFF")},
       result={"document": "el dibujo nuevo (como vector.doc.read)"}, keywords="ia herramienta"),
    _vedit("add.rect", "Añadir rectángulo", "Rectángulo con su esquina de arriba a la izquierda en x, y.",
           {"x": dict(_N, required=True), "y": dict(_N, required=True), "w": dict(_POS, required=True),
            "h": dict(_POS, required=True), "radius": dict(_POS, help="redondeo de las esquinas"), **_PAINT,
            "dash": {"type": "str", "max_len": 40, "help": "raya,hueco"}, "name": _NAME, "layer": _LAYER}),
    _vedit("add.ellipse", "Añadir círculo o elipse", "Círculo (rx) o elipse (rx, ry) con centro en cx, cy.",
           {"cx": dict(_N, required=True), "cy": dict(_N, required=True), "rx": dict(_POS, required=True),
            "ry": _POS, **_PAINT, "dash": {"type": "str", "max_len": 40}, "name": _NAME, "layer": _LAYER}),
    _vedit("add.polygon", "Añadir polígono o estrella", "Polígono regular de `sides` lados y radio r; con star "
           "(0..1, radio interior) es una estrella. angle gira la forma.",
           {"cx": dict(_N, required=True), "cy": dict(_N, required=True), "r": dict(_POS, required=True),
            "sides": {"type": "int", "min": 3, "max": 60, "default": 6},
            "star": {"type": "number", "min": 0, "max": 1, "default": 0}, "angle": {"type": "number", "min": -360,
                                                                                   "max": 360}, **_PAINT,
            "name": _NAME, "layer": _LAYER}),
    _vedit("add.line", "Añadir línea", "Línea recta de (x1, y1) a (x2, y2).",
           {"x1": dict(_N, required=True), "y1": dict(_N, required=True), "x2": dict(_N, required=True),
            "y2": dict(_N, required=True), "stroke": _COL, "stroke_w": _W,
            "cap": {"type": "choice", "choices": ["butt", "round", "square"], "default": "round"},
            "dash": {"type": "str", "max_len": 40}, "name": _NAME, "layer": _LAYER}),
    _vedit("add.path", "Añadir trazado por puntos", "Trazado por puntos «x,y x,y …» (hasta 400). smooth = curva "
           "suave que pasa por ellos; closed = cerrado (se puede rellenar).",
           {"points": {"type": "str", "required": True, "max_len": 8000}, "closed": {"type": "bool", "default": False},
            "smooth": {"type": "bool", "default": False}, **_PAINT,
            "cap": {"type": "choice", "choices": ["butt", "round", "square"], "default": "round"},
            "join": {"type": "choice", "choices": ["miter", "round", "bevel"], "default": "round"},
            "name": _NAME, "layer": _LAYER}),
    _vedit("add.text", "Añadir texto", "Texto con su línea base en y; x es el inicio (o el centro con align "
           "center). Sin size, el 8 % del alto de la mesa; sin family, la letra de la marca.",
           {"text": {"type": "str", "required": True, "max_len": 2000}, "x": dict(_N, required=True),
            "y": dict(_N, required=True), "size": _POS, "family": {"type": "str", "max_len": 80},
            "weight": {"type": "int", "min": 100, "max": 900, "default": 400}, "italic": {"type": "bool"},
            "align": {"type": "choice", "choices": ["left", "center", "right"], "default": "left"},
            "fill": _COL, "stroke": _COL, "stroke_w": _W, "name": _NAME, "layer": _LAYER}),
    _vedit("add.piece", "Añadir una pieza", "Una pieza de vector.pieces.list con centro en cx, cy y alto size, "
           "girada rotation. Para línea fina (tatuaje), fill none y stroke. count = rayos del sol, hojas del laurel "
           "o pétalos de la flor.",
           {"piece": {"type": "str", "required": True, "max_len": 20}, "cx": dict(_N, required=True),
            "cy": dict(_N, required=True), "size": dict(_POS, required=True),
            "rotation": {"type": "number", "min": -360, "max": 360}, **_PAINT,
            "count": {"type": "int", "min": 3, "max": 36}, "name": _NAME, "layer": _LAYER}),
    _vedit("add.text_circle", "Texto en círculo", "Texto que sigue un círculo de radio r con centro en cx, cy "
           "(sellos y logos redondos). bottom = por abajo, leyéndose derecho.",
           {"text": {"type": "str", "required": True, "max_len": 200}, "cx": dict(_N, required=True),
            "cy": dict(_N, required=True), "r": dict(_POS, required=True), "size": _POS,
            "family": {"type": "str", "max_len": 80}, "weight": {"type": "int", "min": 100, "max": 900, "default": 600},
            "fill": _COL, "bottom": {"type": "bool", "default": False}, "name": _NAME}),
    _vedit("el.set_style", "Cambiar colores y trazo", "Relleno, trazo, grosor, opacidad (0..1), puntas y raya de "
           "los objetos (en un grupo, de todo lo que lleva dentro).",
           {"ids": _IDS, **_PAINT, "opacity": {"type": "number", "min": 0, "max": 1},
            "cap": {"type": "choice", "choices": ["", "butt", "round", "square"]},
            "join": {"type": "choice", "choices": ["", "miter", "round", "bevel"]},
            "dash": {"type": "str", "max_len": 40, "help": "raya,hueco; vacío = continuo"}},
           {"ids": "los cambiados", "elements": "cómo quedan"}),
    _vedit("el.gradient", "Degradado", "Degradado lineal (angle en grados: 0 = de izquierda a derecha, 90 = de "
           "arriba abajo) o radial con los colores dados, en el relleno o en el trazo.",
           {"ids": _IDS, "colors": {"type": "str", "required": True, "max_len": 200, "help": "#RRGGBB,#RRGGBB…"},
            "kind": {"type": "choice", "choices": ["linear", "radial"], "default": "linear"},
            "angle": {"type": "number", "min": -360, "max": 360, "default": 90},
            "target": {"type": "choice", "choices": ["fill", "stroke"], "default": "fill"}}, {"ids": "los cambiados"}),
    _vedit("el.set_box", "Colocar y medir", "Pone la caja de los objetos en x, y (arriba a la izquierda) con ancho "
           "w y alto h; keep_ratio = sin deformar.",
           {"ids": _IDS, "x": _N, "y": _N, "w": _POS, "h": _POS, "keep_ratio": {"type": "bool", "default": True}},
           {"ids": "los cambiados", "box": "sus cajas"}),
    _vedit("el.move", "Mover", "Mueve los objetos dx, dy.", {"ids": _IDS, "dx": _N, "dy": _N},
           {"ids": "los movidos", "box": "sus cajas"}),
    _vedit("el.rotate", "Girar", "Gira los objetos alrededor de su centro.",
           {"ids": _IDS, "degrees": {"type": "number", "required": True, "min": -360, "max": 360}}, {"ids": "girados"}),
    _vedit("el.flip", "Voltear", "Espejo horizontal (h) o vertical (v).",
           {"ids": _IDS, "axis": {"type": "choice", "choices": ["h", "v"], "default": "h"}}, {"ids": "volteados"}),
    _vedit("el.set_text", "Cambiar un texto", "Texto, tamaño, letra, grosor, cursiva o alineación de un texto.",
           {"id": _ID, "text": {"type": "str", "max_len": 2000}, "size": _POS, "family": {"type": "str", "max_len": 80},
            "weight": {"type": "int", "min": 100, "max": 900}, "italic": {"type": "bool"},
            "align": {"type": "choice", "choices": ["", "left", "center", "right"]}}),
    _vedit("el.align", "Alinear", "Alinea a la mesa (to artboard) o entre ellos (selection): left, hcenter, right, "
           "top, vcenter, bottom o center (las dos a la vez).",
           {"ids": _IDS, "mode": {"type": "choice", "required": True,
                                  "choices": ["left", "hcenter", "right", "top", "vcenter", "bottom", "center"]},
            "to": {"type": "choice", "choices": ["artboard", "selection"], "default": "artboard"}},
           {"ids": "los alineados", "box": "sus cajas"}),
    _vedit("el.distribute", "Repartir", "Reparte tres o más objetos con el mismo hueco, en horizontal (h) o "
           "vertical (v).", {"ids": _IDS, "axis": {"type": "choice", "choices": ["h", "v"], "default": "h"}},
           {"ids": "los repartidos"}),
    _vedit("el.order", "Traer delante o llevar detrás", "front, back, forward o backward dentro de su capa.",
           {"ids": _IDS, "how": {"type": "choice", "choices": ["front", "back", "forward", "backward"],
                                 "default": "front"}}, {"ids": "los movidos"}),
    _vedit("el.duplicate", "Duplicar", "count copias seguidas, cada una dx, dy de la anterior (filas, patrones).",
           {"ids": _IDS, "dx": _N, "dy": _N, "count": {"type": "int", "min": 1, "max": 200, "default": 1}},
           {"ids": "las copias"}),
    _vedit("el.radial_repeat", "Repetir en círculo", "count copias de verdad girando alrededor de cx, cy (sin "
           "centro, el de la mesa): mandalas, coronas, rayos.",
           {"ids": _IDS, "count": {"type": "int", "required": True, "min": 2, "max": 72}, "cx": _N, "cy": _N},
           {"ids": "las copias", "center": "el centro"}),
    _vedit("el.group", "Agrupar", "Junta los objetos en un grupo (para moverlos, simetría, alinear).",
           {"ids": _IDS, "name": _NAME}),
    _vedit("el.ungroup", "Desagrupar", "Saca lo de dentro de los grupos.", {"ids": _IDS}, {"ids": "los sueltos"}),
    _vedit("el.combine", "Combinar formas", "Unir (unite), restar la de delante (minus_front), quedarse con lo común "
           "(intersect) o con lo que no se solapa (exclude): un solo trazado.",
           {"ids": _IDS, "op": {"type": "choice", "choices": ["unite", "minus_front", "intersect", "exclude"],
                                "default": "unite"}}),
    _vedit("el.symmetry", "Simetría", "Simetría en vivo de un grupo o capa: v (espejo de izquierda a derecha), h, vh, "
           "radial o kaleido con n copias alrededor de cx, cy (sin centro, el de la mesa); none la quita.",
           {"id": _ID, "mode": {"type": "choice", "required": True, "choices": ["v", "h", "vh", "radial", "kaleido",
                                                                               "none"]},
            "n": {"type": "int", "min": 2, "max": 36, "default": 6}, "cx": _N, "cy": _N,
            "angle": {"type": "number", "min": -360, "max": 360}}),
    _vedit("el.hide", "Ocultar", "Oculta objetos (no los borra: borrar lo hace la persona).", {"ids": _IDS},
           {"ids": "los ocultos"}),
    _vedit("el.to_outlines", "Pasar a trazados", "Textos y formas a trazados editables, para imprimir o cortar sin "
           "depender de la letra.", {"ids": _IDS}, {"ids": "los convertidos"}),
    _vedit("layer.add", "Capa nueva", "Una capa encima de las demás.", {"name": _NAME},
           {"id": "id de la capa", "layer": "su nombre"}),
    _vedit("board.background", "Fondo de la mesa", "Color del fondo, o none = transparente (para estampar o "
           "recortar).", {"color": dict(_COL, required=True)}, {"background": "el fondo"}),
    _vedit("board.resize", "Medida de la mesa", "Cambia la medida de la mesa; con scale_content el dibujo se escala "
           "y se centra.", {"width": dict(_POS, required=True), "height": dict(_POS, required=True),
                            "scale_content": {"type": "bool", "default": True}},
           {"width": "ancho", "height": "alto", "unit": "unidad"}),
]
register_all(AI_ACTIONS)
