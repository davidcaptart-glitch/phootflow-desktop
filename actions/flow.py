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
    _a("file.new_album", "Álbum de laboratorio nuevo…", effect="disk",
       keywords="album fotolibro laboratorio medida crear"),
    _a("file.quote", "Presupuesto del álbum…", kind="panel",
       keywords="precio coste tirada paginas laboratorio presupuestar"),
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

# Herramientas para la IA (`flow_ai_core` + `flow_ai.py`): como las de Graphics (D-249, D-250), con parámetros
# comprobados, ids de elemento estables y medidas en la unidad del documento. Leer = effect none; cambiar = un paso
# de Ctrl+Z. Fuera: exportar, guardar, compartir y borrar. Las de los elementos son las de Graphics sobre la página
# del elemento: mismo esquema (se toma del registro de Graphics), y `page` cuando no hay id.
FLOW_AI = True       # abiertas a la IA (ai=True); tests/test_ai_tools_views.py las cuenta

_PAGE = {"type": "int", "min": -1, "max": 9999, "help": "página (0 = la primera); sin ella, la activa"}
_ID = {"type": "str", "required": True, "max_len": 64, "help": "id del elemento (flow.doc.read con page)"}


def _read(aid, name, doc, params=None, result=None):
    return _a(aid, name, effect="none", palette=False, ai=FLOW_AI, ai_doc=doc, params=params or {},
              result=result or {}, keywords="ia herramienta leer")


def _edit(aid, name, doc, params=None, result=None):
    return _doc(aid, name, palette=False, ai=FLOW_AI, ai_doc=doc, params=params or {},
                result=result or {"element": "el elemento tal como queda", "page": "su página"},
                keywords="ia herramienta")


def _look(aid, name, doc, params=None, result=None):
    """Abre un documento nuevo: no cambia el que había (se guarda antes)."""
    return _a(aid, name, kind="navigate", effect="view", palette=False, ai=FLOW_AI, ai_doc=doc,
              params=params or {}, result=result or {}, keywords="ia herramienta")


def _from_graphics(tool):
    """La de Graphics `graphics.<tool>` como `flow.<tool>`: mismo nombre, explicación y esquema."""
    from actions import graphics as AGR
    g = next(x for x in AGR.DESIGN if x.id == "graphics." + tool)
    params = {k: (dict(v, help=v.get("help", "").replace("graphics.doc.read", "flow.doc.read")) if isinstance(v, dict)
                  else v) for k, v in g.params.items()}
    if "id" not in params and "ids" not in params and "page" not in params:
        params["page"] = _PAGE
    return _edit(tool, g.name, g.ai_doc.replace("graphics.", "flow.") + " En la página del elemento.", params,
                 g.result)


_ELEMENT_TOOLS = ("el.set_box", "el.set_color", "el.set_font", "el.style_text", "el.clear_text_styles",
                  "el.set_text", "el.set_align", "el.set_opacity", "el.set_rotation", "el.set_order", "el.set_crop",
                  "el.align", "el.distribute", "el.group", "el.ungroup",
                  "el.add_shape", "el.add_qr", "page.background", "brand.add_logo",
                  "photo.adjust", "photo.shade", "photo.cut", "photo.uncut")
_LEN = {"type": "number", "min": -100000, "max": 100000}
_POS = {"type": "number", "min": 0.01, "max": 100000}
_BOX = {"x": dict(_LEN, help="izquierda, en la unidad del documento (sin ella, el margen)"),
        "y": dict(_LEN, help="arriba, en la unidad del documento (sin ella, el margen)"),
        "w": dict(_POS, help="ancho (sin él, el del área de los márgenes)"),
        "h": dict(_POS, help="alto (sin él, el del área de los márgenes)")}
_PHOTOS = {"type": "str", "required": True, "max_len": 100000,
           "help": "ids de LIBRARY o «subidos:<archivo>», separados por comas"}
_PHOTO = {"type": "str", "max_len": 400, "help": "id de LIBRARY o «subidos:<archivo>»"}
_STYLE = {"type": "str", "max_len": 40, "help": "id del estilo de párrafo (flow.doc.read: styles.para)"}
_COLOR = {"type": "str", "max_len": 9, "help": "#RRGGBB o #RRGGBBAA"}
_ALIGN = {"type": "choice", "choices": ["", "left", "center", "right", "justify"]}
_ADDED = {"element": "el elemento nuevo", "id": "su id", "page": "su página"}

AI_ACTIONS = [
    _read("doc.read", "Leer el documento", "El documento de Flow abierto: tipo, tamaño y unidad, márgenes, columnas "
          "y sangrado, maestras, páginas (número, sección, maestra, textos, fotos y marcos vacíos), artículos con "
          "su estilo y si desbordan, estilos de párrafo y carácter, tablas, índice, marca e imprenta. Con page, "
          "también los elementos de esa página con id, caja, texto, estilo y foto.", {"page": _PAGE},
          {"document": "id, name, kind, unit, width, height, layout, masters, pages[…], stories, styles, tables"}),
    _read("doc.check", "Comprobar el documento", "Lo que fallaría al imprimir o al leerlo, con el perfil de la "
          "imprenta del documento (sangrado, zona segura, ppp, texto desbordado, fuentes, distancia de lectura en "
          "cartelería) y lo medido detrás de cada texto (contraste, fondo partido) y textos que se montan. Cada "
          "aviso lleva fix = {tool, params} cuando se arregla con una herramienta tal cual. No cambia nada.",
          {"page": _PAGE}, {"issues": "[{rule, severity error|warn|info, page, element, text, fix?}]",
                            "counts": "cuántos de cada gravedad", "profile": "perfil de imprenta usado"}),
    _read("templates.list", "Plantillas y tamaños de Flow", "Plantillas de documento (id, nombre, grupo, qué trae), "
          "tamaños predefinidos y tipos de documento.", {},
          {"templates": "[{id, name, group, hint}]", "presets": "[{name, kind, size}]", "kinds": "tipos"}),
    _edit("el.to_bleed", "Llevar al sangrado", "La foto o la forma que llega a un borde de corte se alarga hasta el "
          "sangrado por los bordes que toca (sin filo blanco al cortar).", {"id": _ID}),
    _edit("text.continue", "Seguir el artículo en páginas nuevas", "El artículo desbordado sigue en páginas nuevas "
          "detrás de su último marco, un marco por columna, hasta que quepa.",
          {"story": {"type": "str", "required": True, "max_len": 64, "help": "id del artículo (flow.doc.read)"}},
          {"added_pages": "páginas añadidas", "pages": "páginas del artículo", "overflow": "si aún desborda"}),
    # crear (punto 2)
    _edit("page.insert", "Añadir páginas", "Páginas nuevas detrás de `after` (por defecto la activa; con before, "
          "delante) con su maestra o la de esa página; con duplicate, copias de esa página.",
          {"after": _PAGE, "count": {"type": "int", "min": 1, "max": 200, "default": 1},
           "master": {"type": "str", "max_len": 80, "help": "id o nombre de la maestra"},
           "duplicate": {"type": "bool", "default": False},
           "before": {"type": "bool", "default": False, "help": "delante de esa página (una portada)"}},
          {"pages": "índices nuevos", "count": "páginas del documento"}),
    _edit("page.section", "Nombre de sección", "La sección de la página: sale en el índice y en {seccion}.",
          {"section": {"type": "str", "required": True, "max_len": 120}, "page": _PAGE}, {"section": "la sección"}),
    _edit("el.add_frame", "Marco de foto", "Marco de foto (sin caja, el área de los márgenes), vacío o con photo. "
          "field = columna de la hoja que lo rellena al combinar datos.",
          {**_BOX, "page": _PAGE, "photo": _PHOTO, "field": {"type": "str", "max_len": 80}}, _ADDED),
    _edit("el.put_photo", "Poner una foto en un marco", "La foto en un marco que ya existe (centrada, sin zoom).",
          {"id": _ID, "photo": dict(_PHOTO, required=True)}),
    _edit("photos.place", "Maquetar fotos (STORY)", "Rellena los marcos vacíos desde la página `after` y maqueta el "
          "resto en páginas nuevas detrás: capítulos por pausas en la hora de la toma (con su página de título, "
          "names = sus nombres separados por «|»), la composición que menos recorta cada foto y algunas solas.",
          {"photos": _PHOTOS, "after": _PAGE,
           "density": {"type": "choice", "choices": ["airy", "normal", "dense", "fit"], "default": "normal",
                       "help": "fit = repartir las fotos en las páginas en blanco que siguen (álbum ya creado)"},
           "heroes": {"type": "number", "min": 0, "max": 1, "default": 0.1, "help": "parte de fotos que van solas"},
           "order": {"type": "choice", "choices": ["time", "name", "score"], "default": "time"},
           "chapters": {"type": "bool", "default": True}, "names": {"type": "str", "max_len": 2000},
           "fill": {"type": "bool", "default": True, "help": "rellenar antes los marcos vacíos"}},
          {"pages": "páginas nuevas", "chapters": "capítulos", "photos": "fotos puestas",
           "filled": "en marcos que ya había", "crop_loss": "recorte medio (0..1)"}),
    _edit("text.add", "Añadir texto con estilo", "Texto corto con un estilo de párrafo del documento (titulo, "
          "subtitulo, cuerpo, pie, cita o los propios); align, color y size, cambios sobre el estilo. Sin caja, arriba "
          "del área de los márgenes y a su ancho. Para textos largos, flow.text.article.",
          {"text": {"type": "str", "required": True, "max_len": 5000}, "style": dict(_STYLE, default="cuerpo"),
           "x": _BOX["x"], "y": _BOX["y"], "w": _BOX["w"], "page": _PAGE, "align": _ALIGN, "color": _COLOR,
           "size": dict(_POS, help="tamaño de letra en la unidad del documento")}, _ADDED),
    _edit("text.article", "Añadir un artículo", "Texto largo: sin caja, un marco por columna dentro de los márgenes "
          "(con caja, un marco ahí); si no cabe y continue_, sigue en páginas nuevas. Párrafos con línea en blanco.",
          {"text": {"type": "str", "required": True, "max_len": 400000}, "page": _PAGE,
           "style": dict(_STYLE, default="cuerpo"), **_BOX, "continue_": {"type": "bool", "default": True}},
          {"story": "id del artículo", "frames": "marcos", "added_pages": "páginas añadidas",
           "overflow": "si aún desborda"}),
    _edit("text.style", "Poner un estilo de párrafo", "El estilo a un texto o a todo su artículo; sin keep_changes "
          "quita lo cambiado a mano.", {"id": _ID, "style": dict(_STYLE, required=True),
                                        "keep_changes": {"type": "bool", "default": False}}),
    _edit("text.style_set", "Crear o cambiar un estilo", "Cambia un estilo de párrafo (todo lo que lo usa cambia a "
          "la vez) o crea uno nuevo con ese id, basado en otro.",
          {"style": dict(_STYLE, required=True), "name": {"type": "str", "max_len": 60}, "based_on": _STYLE,
           "font": {"type": "str", "max_len": 80}, "size": dict(_POS, help="en la unidad del documento"),
           "bold": {"type": "bool"}, "italic": {"type": "bool"}, "upper": {"type": "bool"}, "color": _COLOR,
           "align": _ALIGN, "line": {"type": "number", "min": 0.7, "max": 3},
           "spacing": {"type": "number", "min": -200, "max": 2000}},
          {"style": "su id", "created": "si es nuevo", "used_by": "textos y artículos que lo usan"}),
    _edit("toc.add", "Añadir el índice", "Índice en la página (sustituye al que hubiera) con las secciones y los "
          "títulos y su número de página.",
          {"page": _PAGE, "levels": {"type": "str", "max_len": 60, "default": "section,titulo",
                                     "help": "section, titulo, subtitulo separados por comas"},
           "title": {"type": "str", "max_len": 80, "default": "Índice"}}, {"entries": "entradas"}),
    _edit("toc.update", "Actualizar el índice", "Rehace el índice donde estaba (tras mover páginas o cambiar "
          "títulos).", {}, {"entries": "entradas"}),
    _edit("table.add", "Añadir una tabla", "Tabla con estas filas (una por línea, celdas con «;»), la primera de "
          "cabecera; sin caja, dentro de los márgenes.",
          {"rows": {"type": "str", "required": True, "max_len": 200000}, "page": _PAGE,
           "x": _BOX["x"], "y": _BOX["y"], "w": _BOX["w"], "header": {"type": "bool", "default": True}},
          {"table": "id", "rows": "filas", "cols": "columnas", "box": "caja"}),
    _edit("brand.apply", "Aplicar la marca", "La marca activa en el documento (o en esas páginas): fuentes y, con "
          "recolor, sus colores. Queda apuntada para avisar si cambia.",
          {"pages": {"type": "str", "max_len": 2000, "help": "«0,2,5»; vacío = todo"},
           "recolor": {"type": "bool", "default": True}, "fonts": {"type": "bool", "default": True}},
          {"brand": "nombre", "changed": "elementos cambiados"}),
    _look("doc.new", "Documento de Flow nuevo", "Documento nuevo y abierto (el de antes se guarda y no cambia): "
          "desde una plantilla, un tamaño, un tipo, un producto de imprenta o cartelería (con medida propia si es "
          "orientativa) o a medida en mm. Con brand, la marca activa.",
          {"template": {"type": "str", "max_len": 60, "help": "id (flow.templates.list)"},
           "preset": {"type": "str", "max_len": 60}, "kind": {"type": "str", "max_len": 20},
           "product": {"type": "str", "max_len": 80, "help": "flow.signage.products"},
           "width": dict(_POS, help="mm"), "height": dict(_POS, help="mm"),
           "pages": {"type": "int", "min": 1, "max": 400, "default": 1}, "name": {"type": "str", "max_len": 120},
           "view_m": {"type": "number", "min": 0.2, "max": 500, "help": "distancia de lectura en metros"},
           "brand": {"type": "bool", "default": True}}, {"document": "el documento nuevo (como flow.doc.read)"}),
    _look("data.merge", "Combinar datos en un documento nuevo", "Documento nuevo y abierto con las páginas de "
          "plantilla repetidas para cada registro de la hoja (cabecera + una fila por registro, celdas con «;»): "
          "{{Campo}} en los textos y los marcos con field (valores = ids de fotos). cols × rows = registros por "
          "página. El de partida se guarda y no cambia.",
          {"data": {"type": "str", "required": True, "max_len": 200000}, "pages": {"type": "str", "max_len": 200},
           "cols": {"type": "int", "min": 1, "max": 10, "default": 1},
           "rows": {"type": "int", "min": 1, "max": 20, "default": 1}, "name": {"type": "str", "max_len": 120}},
          {"document": "el documento nuevo", "records": "registros", "warnings": "avisos"}),
    # cartelería y gran formato (punto 3)
    _read("signage.products", "Productos de cartelería", "Carteles, lonas, roll-ups, vinilos y demás: medida, "
          "sangrado, zona segura, si la medida es orientativa y la escala de diseño. Se crean con flow.doc.new "
          "product (y width/height en mm si es orientativa).", {},
          {"groups": "{grupo: [{name, width_mm, height_mm, bleed_mm, safe_mm, orientative, scale}]}"}),
    _read("signage.reading", "Qué pide la distancia de lectura", "Para la distancia del documento (o view_m): ppp "
          "de las fotos a tamaño real, alto de las mayúsculas y tamaño de letra mínimo en la unidad del documento.",
          {"view_m": {"type": "number", "min": 0.2, "max": 500}},
          {"photo_ppi": "ppp", "cap_height_mm": "mm", "min_text_size": "en la unidad del documento"}),
    _edit("signage.view", "Distancia de lectura", "A qué distancia se mira la pieza: flow.doc.check avisa desde "
          "ahí de fotos y letras que no se ven bien.",
          {"view_m": {"type": "number", "required": True, "min": 0.2, "max": 500, "help": "metros"}},
          {"photo_ppi": "ppp", "min_text_size": "en la unidad del documento"}),
    _edit("signage.campaign", "Campaña en varias medidas", "La misma pieza en otros productos («Póster A3 | Lona "
          "PVC 300×100@400×100»: medida propia solo en las orientativas): un documento nuevo por medida, el diseño "
          "recolocado. El original apunta sus medidas; si cambia, se avisa en cada medida (nunca se rehace sola).",
          {"sizes": {"type": "str", "required": True, "max_len": 2000}},
          {"documents": "[{id, name, product, size_mm, scale}]"}),
    *[_from_graphics(t) for t in _ELEMENT_TOOLS],
]

register_all(ACTIONS)
register_all(AI_ACTIONS)
