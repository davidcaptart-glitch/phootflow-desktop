"""Acciones de Edits. Las funciones las pone `edits_actions.handlers(view)`; la ventana las enlaza e instala sus teclas
con `edits_actions.attach(view)` (Ctrl+K, recetas de Academy, «Hazlo por mí», ayuda «?» de atajos).

Las teclas son las que tenía `EditsView` escritas a mano. `via="shortcut"`: las instala `AB.install_shortcuts`.
Las de solo menú (sin teclas) salen en Ctrl+K. «Mostrar u ocultar las fotos» (Ctrl+Alt+1) la instala la distribución
de la sesión de diseño (`edits_layout`): `via="host"`.
"""
from actions.registry import Action, register_all

E = "edits"


def _a(aid, name, keys=(), **kw):
    return Action("edits." + aid, E, name, keys=tuple(keys), **kw)


def _doc(aid, name, keys=(), **kw):
    """Cambia el retoque de la foto y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


def _gesture(aid, text, name):
    return _a("gesture." + aid, name, (text,), kind="gesture", effect="none", palette=False)


# herramientas: (clave de edits.TOOLS, nombre, teclas, palabras). Mismo orden y teclas que edits.TOOLS (lo comprueba
# tests/test_edits_actions.py)
TOOLS = (
    ("move", "Mover", ("V",), "desplazar arrastrar"),
    ("marquee", "Marco rectangular o elíptico", ("M",), "seleccion rectangulo elipse"),
    ("lasso", "Lazo", ("L",), "seleccion mano alzada"),
    ("subject", "Selección de sujeto", ("W",), "seleccion persona ia"),
    ("wand", "Varita mágica", ("Shift+W",), "seleccion color"),
    ("eyedrop", "Cuentagotas", ("I",), "color tomar"),
    ("patch", "Parche", ("Shift+J",), "tapar retoque"),
    ("bucket", "Bote de pintura", ("Shift+G",), "rellenar color"),
    ("heal", "Pincel corrector puntual", ("J",), "granos manchas brillos retoque"),
    ("skin", "Pincel de máscara", ("Shift+B",), "mascara pintar piel"),
    ("clone", "Tampón de clonar", ("S",), "copiar clonar"),
    ("fill", "Relleno según contenido con IA", ("G",), "borrar quitar objetos personas cables"),
    ("brush", "Pincel", ("B",), "pintar tableta"),
    ("eraser", "Borrador", ("E",), "borrar pintura"),
    ("light", "Sobreexponer / subexponer", ("O",), "dodge burn aclarar oscurecer ojeras dientes"),
    ("liquify", "Licuar", ("Shift+Ctrl+X",), "empujar inflar encoger"),
    ("type", "Texto horizontal", ("T",), "escribir letra"),
    ("hand", "Mano", ("H",), "desplazar vista"),
    ("zoom", "Zoom", (), "acercar alejar"),
)

# capas nuevas sin diálogo: (tipo de EE.KINDS, nombre)
NEW_LAYERS = (
    ("retouch", "Capa de retoque (corrector, tampón, relleno)"), ("skin", "Suavizar piel"),
    ("light", "Luces y sombras (sobreexponer / subexponer)"), ("portrait", "Retrato automático (ojos, dientes, labios)"),
    ("liquify", "Licuar"), ("background", "Fondo: desenfocar o cambiar"), ("text", "Capa de texto"),
    ("logo", "Logo"), ("rays", "Rayos de luz"), ("particles", "Partículas (nieve, confeti, bokeh…)"),
    ("artistic", "Filtro artístico (acuarela, óleo, cómic…)"), ("speed", "Velocidad (barrido)"),
)

ACTIONS = [
    # Archivo
    _a("file.new_canvas", "Nuevo lienzo en blanco…", ("Ctrl+N",), effect="none", keywords="crear documento"),
    _a("file.export", "Exportar esta foto", ("Ctrl+E",), effect="disk", keywords="guardar jpg png"),
    _a("file.export_selected", "Exportar las seleccionadas", effect="disk"),
    _doc("file.place_image", "Colocar imagen…", keywords="fotomontaje importar capa imagen"),
    _a("file.reset_photo", "Descartar el retoque de esta foto…", effect="destructive", keywords="borrar empezar"),
    # Edición
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _doc("edit.transform", "Transformación libre", ("Ctrl+T",), keywords="escalar girar deformar"),
    _doc("edit.reset_transform", "Quitar la transformación"),
    _doc("edit.fill", "Rellenar la selección según contenido", ("Shift+Delete", "Shift+Backspace"),
         keywords="borrar quitar ia"),
    _doc("edit.delete", "Borrar la selección o la capa", ("Delete",), palette=False),
    _doc("edit.remove_click", "Quitar con un clic…", keywords="borrar eliminar objeto persona ia lama limpiar"),
    _doc("edit.remove_background", "Quitar fondo (recortar a PNG)", keywords="recortar transparente"),
    # Capas
    _doc("layer.duplicate", "Duplicar capa", ("Ctrl+J",)),
    _doc("layer.group", "Agrupar capas", ("Ctrl+G",)),
    _doc("layer.ungroup", "Desagrupar", ("Ctrl+Shift+G",)),
    _doc("layer.delete", "Eliminar capa", keywords="borrar quitar"),
    _doc("layer.place_vector", "Colocar un dibujo de VECTOR o SVG…", keywords="pfvector svg logo ilustracion enlazado"),
    _a("layer.edit_in_vector", "Editar el dibujo en VECTOR", effect="none", keywords="pfvector enlazado"),
    _doc("layer.smart_update", "Actualizar objetos inteligentes", keywords="enlace original imagen cambiada"),
    _a("layer.save_preset", "Guardar ajustes de capa…", effect="disk", keywords="reutilizar preset conjunto"),
    _doc("layer.apply_preset", "Aplicar ajustes guardados…", keywords="reutilizar preset conjunto"),
    _a("layer.apply_preset_photos", "Aplicar ajustes guardados a las fotos elegidas…", effect="disk",
       keywords="reutilizar preset otras fotos lote"),
    _doc("layer.up", "Traer adelante", ("Ctrl+]",), keywords="orden subir"),
    _doc("layer.down", "Enviar atrás", ("Ctrl+[",), keywords="orden bajar"),
    _doc("layer.clip", "Crear o soltar máscara de recorte", ("Ctrl+Alt+G",), keywords="recortar a la de debajo"),
    _doc("layer.mask_from_selection", "Máscara de capa: de la selección"),
    _doc("layer.mask_invert", "Máscara de capa: invertir"),
    _doc("layer.mask_delete", "Máscara de capa: eliminar"),
    _doc("layer.paint", "Nueva capa de pintura (pincel)"),
    _doc("layer.enhance", "Nueva capa: Mejorar con IA (enfocar, ruido, caras)", keywords="ia enfocar"),
    _doc("layer.double_exposure", "Doble exposición…"),
    _doc("layer.vectorize", "Convertir en vector (ilustración)…", grant="ai.vectorization"),
    *[_doc("layer.new." + k, "Nueva capa: " + n) for k, n in NEW_LAYERS],
    # Selección
    _a("select.all", "Seleccionar todo", ("Ctrl+A",)),
    _a("select.none", "Deseleccionar", ("Ctrl+D", "Escape")),
    _a("select.invert", "Invertir la selección", ("Ctrl+Shift+I",)),
    _a("select.feather", "Calar la selección…", ("Shift+F6",), keywords="suavizar borde"),
    _a("select.subject", "Seleccionar el sujeto", keywords="persona ia"),
    # Filtros de retrato
    _doc("filter.portrait_one_click", "Retoque de retrato en un clic", keywords="piel ojos dientes automatico"),
    _doc("filter.auto_blemishes", "Quitar imperfecciones (automático)", keywords="granos manchas"),
    # Color
    _a("color.swap", "Intercambiar colores frontal y de fondo", ("X",)),
    _a("color.reset", "Restablecer colores (negro y blanco)", ("D",)),
    # Pincel
    _a("brush.smaller", "Pincel más pequeño", ("[",), repeat=True, palette=False),
    _a("brush.larger", "Pincel más grande", ("]",), repeat=True, palette=False),
    # Vista
    _a("view.before", "Ver el antes", ("\\",), kind="toggle"),
    _a("view.split", "Antes / después", ("Y",), kind="toggle", keywords="comparar dividir"),
    _a("view.fit", "Encajar en pantalla", ("Ctrl+0",)),
    _a("view.actual", "Zoom al 100 %", ("Ctrl+1",)),
    _a("view.zoom_in", "Acercar", ("Ctrl++", "Ctrl+=")),
    _a("view.zoom_out", "Alejar", ("Ctrl+-",)),
    _a("view.zoom_toggle", "Acercar donde está el ratón / encajar", ("Z",), palette=False),
    _a("view.toggle_left", "Mostrar u ocultar las fotos de la sesión", ("Ctrl+Alt+1",), via="host"),
    _a("help.shortcuts", "Atajos de teclado de Edits", effect="none"),
    # herramientas
    *[_a("tool." + k, n, keys, kind="tool", keywords="herramienta " + kw) for k, n, keys, kw in TOOLS],
    # gestos (solo ayuda)
    _gesture("pan", "Espacio + arrastrar", "Mano mientras se mantiene"),
    _gesture("wheel", "Rueda", "Zoom"),
    _gesture("pick_color", "Alt+clic (pincel)", "Tomar el color de la foto"),
    _gesture("clone_source", "Alt+clic (tampón)", "Elegir el origen del tampón"),
    _gesture("multi_layers", "Ctrl+clic en Capas", "Elegir varias capas"),
]

register_all(ACTIONS)
