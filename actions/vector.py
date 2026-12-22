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
    _a("file.open_dxf", "Abrir DXF en capas técnicas…", effect="disk", via="menu",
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
] + [_a("view." + k, n, keys, kind="toggle", keywords="ver") for k, n, keys in VIEW] \
  + [_a("persona." + k, n, keys, kind="navigate", keywords="modo") for k, n, keys in PERSONAS] \
  + [_tool(k, n, keys, kw) for k, n, keys, kw in TOOLS] + [
    _gesture("alt_drag", "Alt+arrastrar", "Duplicar al arrastrar"),
    _gesture("ctrl_free", "Ctrl al arrastrar", "Sin imán (o dibujo libre fuera de la perspectiva)"),
]

register_all(ACTIONS)
