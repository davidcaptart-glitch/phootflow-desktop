"""Acciones de Flow. Las funciones las pone `flow_actions.handlers(view)`; la ventana las enlaza con
`flow_actions.attach(view)` al final de `FlowView.__init__` (Ctrl+K, recetas de Academy, «Hazlo por mí»).

Las teclas son las que ya tenía `FlowView`: las instala la ventana (Ctrl+Z, Ctrl+Y, Ctrl+Mayús+Z, Ctrl+S, Ctrl+D,
Ctrl+G, Ctrl+Mayús+G, Ctrl+0, Ctrl+E, F5, Mayús+F5, Ctrl+Mayús+T) o el lienzo (Supr), así que van con `via="host"`.
"""
from actions.registry import Action, register_all


def _tr(text):
    """El registro se carga sin Qt (Academy): los nombres van tal cual, como en los demás módulos; la traducción
    llegará con `settings_link.tr` en la interfaz."""
    return text


E = "flow"


def _a(aid, name, keys=(), **kw):
    return Action("flow." + aid, E, _tr(name), keys=tuple(keys), **kw)


def _doc(aid, name, keys=(), **kw):
    """Cambia el documento y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


TEXTS = (("title", "Añadir título"), ("subtitle", "Añadir subtítulo"), ("body", "Añadir texto"))
SHAPES = (("rect", "Añadir rectángulo"), ("ellipse", "Añadir elipse"), ("line", "Añadir línea"),
          ("triangle", "Añadir triángulo"), ("star", "Añadir estrella"))
ALIGN = (("left", "Alinear a la izquierda"), ("hcenter", "Alinear al centro"), ("right", "Alinear a la derecha"),
         ("top", "Alinear arriba"), ("vcenter", "Alinear al medio"), ("bottom", "Alinear abajo"))

ACTIONS = [
    # Documento
    _a("file.new_print", "Documento de imprenta nuevo…", effect="disk", keywords="album revista libro crear"),
    _a("file.template", "Documento desde plantilla…", effect="disk", keywords="plantilla crear combinar"),
    _a("file.open", "Abrir un documento de Flow…", kind="panel", keywords="pfflow abrir"),
    _a("file.home", "Volver al inicio de Flow", kind="navigate", effect="view", keywords="documentos inicio"),
    _a("file.save", "Guardar", ("Ctrl+S",), via="host", effect="disk", keywords="guardar"),
    _a("file.versions", "Versiones del documento…", kind="panel", keywords="historial recuperar"),
    _a("file.export", "Exportar…", ("Ctrl+E",), via="host", effect="disk",
       keywords="pdf imprenta png jpg tiff svg dxf epub paquete entrega"),
    _a("file.preflight", "Comprobar para imprenta…", kind="panel", keywords="preflight errores sangrado ppp"),
    _a("file.epub", "Exportar EPUB…", effect="disk", keywords="libro electronico ebook"),
    _a("file.present", "Presentar desde el principio", ("F5",), via="host", kind="panel", effect="view",
       keywords="pantalla completa diapositivas"),
    _a("file.present_here", "Presentar desde esta página", ("Shift+F5",), via="host", kind="panel", effect="view",
       keywords="pantalla completa diapositivas"),
    # Edición
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), via="host", undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), via="host", undo="none"),
    _doc("edit.duplicate", "Duplicar lo elegido", ("Ctrl+D",), via="host", keywords="copia"),
    _doc("edit.delete", "Borrar lo elegido", ("Delete", "Backspace"), via="host", keywords="eliminar quitar"),
    _doc("edit.group", "Agrupar", ("Ctrl+G",), via="host"),
    _doc("edit.ungroup", "Desagrupar", ("Ctrl+Shift+G",), via="host"),
    # Páginas
    _doc("page.add", "Página nueva", keywords="añadir"),
    _doc("page.duplicate", "Duplicar la página", keywords="copia"),
    _doc("page.delete", "Borrar la página", keywords="quitar eliminar"),
    _doc("page.up", "Página: subir", keywords="orden mover"),
    _doc("page.down", "Página: bajar", keywords="orden mover"),
    _a("page.masters", "Editar las páginas maestras…", kind="panel", keywords="maestra plantilla numeracion"),
    _doc("page.layout", "Márgenes y columnas…", keywords="columnas reticula margenes"),
    _a("page.to_graphics", "Abrir esta página en Graphics", effect="disk", keywords="graphics diseño"),
    # Añadir
    *[_doc("add." + k, n, keywords="texto") for k, n in TEXTS],
    *[_doc("add." + k, n, keywords="forma") for k, n in SHAPES],
    _doc("add.frame", "Añadir marco de foto", keywords="imagen hueco"),
    _doc("add.page_number", "Añadir número de página", keywords="numeracion folio"),
    _doc("add.story_frame", "Añadir marco de artículo", keywords="texto largo historia"),
    _doc("add.text_file", "Colocar texto…", keywords="txt md docx articulo"),
    _doc("add.table", "Insertar tabla…", keywords="filas columnas"),
    _doc("add.toc", "Insertar índice…", keywords="contenidos sumario"),
    _doc("add.video", "Insertar vídeo…", keywords="mp4 clip"),
    _doc("add.vectorize", "Convertir la foto en vector…", ("Ctrl+Shift+T",), via="host",
         grant="ai.vectorization", keywords="svg vectorizar logo"),
    # Texto
    _doc("text.link", "Enlazar marcos de texto", keywords="articulo continuar"),
    _doc("text.unlink", "Desenlazar el marco", keywords="articulo"),
    _doc("text.autoflow", "Seguir el texto en páginas nuevas", keywords="desbordado articulo"),
    _a("text.edit_story", "Editar el artículo…", kind="panel", keywords="texto historia"),
    _a("text.styles", "Estilos de párrafo y carácter…", kind="panel", keywords="tipografia estilo"),
    _a("text.notes", "Notas al pie…", kind="panel", keywords="nota pie llamada"),
    _doc("text.update_toc", "Actualizar el índice", keywords="contenidos sumario"),
    # Objeto
    *[_doc("object.align_" + k, n, keywords="alinear") for k, n in ALIGN],
    _doc("object.distribute_h", "Repartir en horizontal", keywords="distribuir espacio"),
    _doc("object.distribute_v", "Repartir en vertical", keywords="distribuir espacio"),
    _doc("object.front", "Traer al frente", keywords="orden encima"),
    _doc("object.back", "Enviar al fondo", keywords="orden debajo"),
    _doc("object.connect", "Conectar lo elegido", keywords="diagrama flecha conector"),
    _doc("object.update_link", "Actualizar el vínculo", keywords="archivo cambiado"),
    _doc("object.embed", "Incrustar el recurso", keywords="vinculo copia"),
    # Diseño y producción
    _doc("design.auto_layout", "Maquetar con fotos…", keywords="story album capitulos"),
    _a("design.suggest", "Sugerencias para esta página…", kind="panel", keywords="composicion ideas"),
    _doc("design.timeline", "Línea temporal…", keywords="cronologia momentos"),
    _a("design.brand", "Aplicar una marca…", kind="panel", keywords="colores fuentes logo"),
    _a("design.brand_check", "Comprobar marca…", kind="panel", keywords="marca paleta coherencia identidad"),
    _a("design.merge", "Combinar datos desde una hoja…", effect="disk", keywords="csv xlsx variables"),
    _a("design.fonts", "Tipografías del documento", kind="panel", keywords="fuentes faltan"),
    # Vista
    _a("view.fit", "Ajustar a la ventana", ("Ctrl+0",), via="host", kind="toggle", effect="view",
       keywords="zoom encajar"),
]

register_all(ACTIONS)
