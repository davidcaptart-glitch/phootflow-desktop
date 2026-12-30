"""Acciones de Graphics. Las funciones las pone `GraphicsView.action_handlers()` (graphics.py).

`via="menu"`: la tecla la lleva la acción del menú (Archivo, Edición, Ver…), que la toma de aquí.
"""
from dataclasses import replace

from actions.registry import Action, register_all
from graphics_textfx import FX as _TEXT_FX

G_SHAPES = ("rect", "ellipse", "triangle", "star", "line")    # = graphics_engine.SHAPES (lo comprueba la prueba)
_STYLE_NAMES = ("Noche magenta", "Oro y marfil", "Eucalipto", "Azul marino", "Terracota", "Rosa empolvado",
                "Deporte", "Fiesta", "Monocromo", "Lavanda", "Bosque", "Comunión")   # = graphics_magic.STYLE_NAMES

E = "graphics"


def _a(aid, name, keys=(), **kw):
    return Action("graphics." + aid, E, name, keys=tuple(keys), **kw)


def _doc(aid, name, keys=(), **kw):
    """Cambia el diseño y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


def _tool(aid, name, keys, kw=""):
    return _a("tool." + aid, name, keys, kind="tool", keywords="herramienta " + kw)


def _nudge(aid, name, keys, palette=False):
    return _doc("nudge." + aid, name, keys, kind="nudge", repeat=True, palette=palette)


def _gesture(aid, text, name):
    return _a("gesture." + aid, name, (text,), kind="gesture", effect="none", palette=False)


# lo que salía en los menús con una función suelta (22/12/2026): ahora también en Ctrl+K y en las recetas
PATHFINDER = (("union", "Unir"), ("subtract", "Restar delantero"), ("intersect", "Intersecar"),
              ("exclude", "Excluir"))                               # = graphics_engine.PATHFINDER (lo comprueba la prueba)
ALIGN = (("left", "Izquierda"), ("hcenter", "Centro horizontal"), ("right", "Derecha"), ("top", "Arriba"),
         ("vcenter", "Centro vertical"), ("bottom", "Abajo"))
LIBRARIES = ((0, "design", "diseño y plantillas"), (1, "online", "elementos de internet"), (2, "photos", "fotos"),
             (3, "tools", "herramientas y formas"), (4, "mine", "mis diseños"), (6, "text", "texto"))

ACTIONS = [
    # Archivo y Edición (teclas en el menú)
    _a("file.home", "Inicio de Graphics", kind="navigate", via="menu", keywords="diseños recientes"),
    _a("file.new", "Crear un diseño…", kind="panel", via="menu", keywords="nuevo tamaño"),
    _a("file.from_session", "Diseñar con las fotos de la sesión…", kind="panel", via="menu",
       keywords="carrusel album events"),
    _a("file.templates", "Plantillas y tamaños", kind="panel", via="menu", keywords="biblioteca"),
    _a("file.mine", "Abrir de «Míos»…", kind="panel", via="menu", keywords="mis diseños abrir"),
    _a("file.open_psd", "Abrir un PSD de Photoshop…", via="menu", effect="disk", keywords="psb photoshop importar capas"),
    _a("file.open_flat", "Convertir un cartel en diseño…", kind="panel", via="menu",
       keywords="jpg png imagen plana flyer leer textos ocr editable foto de un cartel"),
    _a("file.duplicate", "Duplicar diseño", via="menu", effect="disk", keywords="copia"),
    _doc("file.add_image", "Añadir imagen o logo…", via="menu", keywords="foto archivo colocar"),
    _a("file.save", "Guardar", ("Ctrl+S",), via="menu", effect="disk", keywords="guardar diseño"),
    _a("file.export", "Exportar…", ("Ctrl+E",), via="menu", effect="disk",
       keywords="exportar png jpg pdf svg imprenta video gif"),
    _a("file.to_garment", "Llevar a una prenda (Fashion)…", kind="navigate", via="menu", effect="disk",
       keywords="fashion camiseta prenda estampar arte enlazado"),
    _a("file.team_series", "Un cartel por equipo (Equipo de la temporada)…", kind="navigate", via="menu",
       keywords="equipos categoría temporada serie carteles campeones club"),
    _a("file.series_apply_all", "Aplicar a todos los de la serie…", kind="navigate", via="menu",
       keywords="serie equipos estilo carteles igualar letra color efecto todos"),
    _doc("file.series_back", "Volver a la serie (este cartel)", via="menu",
         keywords="serie estilo de todos deshacer retoque cartel equipos"),
    _a("file.version_new", "Otra versión de este diseño…", kind="navigate", via="menu",
       keywords="version versiones formato medida historia cuadrado a3 redimensionar mismo diseño otra"),
    _a("file.versions_export", "Exportar todas las versiones…", kind="navigate", via="menu",
       keywords="exportar versiones todas formatos carpeta png pdf"),
    _doc("file.version_main", "Volver a la versión principal", via="menu",
         keywords="version principal original diseño de siempre"),
    _doc("file.version_update", "Poner al día la versión", via="menu",
         keywords="version al dia atras falta actualizar ponerla"),
    _a("file.series_versions", "Otra versión de toda la serie…", kind="navigate", via="menu",
       keywords="serie carteles equipos versiones formatos historia cuadrado todos"),
    _a("file.series_versions_undo", "Deshacer las versiones de la serie", kind="navigate", via="menu",
       keywords="serie versiones deshacer quitar formatos"),
    _a("file.save_template", "Guardar como plantilla…", kind="navigate", via="menu",
       keywords="plantilla guardar propia mia campos bloqueos reutilizar"),
    _a("file.my_templates", "Mis plantillas…", kind="navigate", via="menu",
       keywords="plantillas mias propias carpetas usar importar exportar"),
    _a("file.template_undo", "Deshacer la puesta al día de la plantilla", kind="navigate", via="menu",
       keywords="plantilla deshacer poner al dia diseños hechos"),
    _doc("file.template_undeliver", "Quitar la marca de entregado", via="menu",
         keywords="plantilla entregado exportado prueba marca quitar poner al dia"),
    _doc("file.template_unlock", "Quitar bloqueos de la plantilla en este diseño", via="menu",
         keywords="plantilla bloqueos quitar desbloquear suelto"),
    _a("file.packs", "Packs de diseños (Jornada de partido)…", kind="navigate", via="menu",
       keywords="pack plantillas partido jornada resultado alineacion sports redes historia cartel"),
    _doc("file.place_pdf", "Colocar una página de PDF o Illustrator…", via="menu",
         keywords="pdf ai illustrator adobe importar abrir página"),
    _doc("file.place_vector", "Colocar un dibujo de VECTOR…", via="menu",
         keywords="vector pfvector ilustracion logo enlazado colocar insertar"),
    _doc("object.update_vector", "Actualizar desde VECTOR", via="menu",
         keywords="vector enlazado cambiado actualizar volver a traer"),
    _a("object.edit_in_vector", "Editar en VECTOR", kind="navigate", via="menu",
       keywords="vector enlazado abrir editar ida y vuelta"),
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), via="menu", undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), via="menu", undo="none"),
    _a("edit.copy", "Copiar (también al portapapeles de Windows, como imagen)", ("Ctrl+C",), effect="none"),
    _doc("edit.cut", "Cortar", ("Ctrl+X",)),
    _doc("edit.paste", "Pegar: elementos, imagen, archivos o texto", ("Ctrl+V",)),
    _doc("edit.duplicate", "Duplicar", ("Ctrl+D",)),
    _a("edit.copy_style", "Copiar estilo", ("Ctrl+Alt+C",), effect="none",
       keywords="estilo formato copiar brocha letra color efectos"),
    _doc("edit.paste_style", "Pegar estilo", ("Ctrl+Alt+V",), keywords="estilo formato pegar brocha aplicar"),
    _doc("edit.delete", "Eliminar", ("Delete", "Backspace"), keywords="borrar quitar suprimir"),
    _a("edit.select_all", "Seleccionar todo", ("Ctrl+A",)),
    _a("edit.escape", "Soltar la selección / volver a Selección", ("Escape",), palette=False),
    # Objeto
    _doc("object.group", "Agrupar", ("Ctrl+G",)),
    _doc("object.ungroup", "Desagrupar", ("Ctrl+Shift+G",)),
    _doc("object.lock", "Bloquear o desbloquear", ("Ctrl+Shift+L",), keywords="candado fijar"),
    _doc("arrange.forward", "Traer adelante", ("Ctrl+]", "Ctrl+Up"), keywords="orden capa subir"),
    _doc("arrange.backward", "Enviar atrás", ("Ctrl+[", "Ctrl+Down"), keywords="orden capa bajar"),
    _doc("arrange.front", "Traer al frente", ("Ctrl+Shift+]", "Ctrl+Shift+Up"), keywords="orden capa arriba"),
    _doc("arrange.back", "Enviar al fondo", ("Ctrl+Shift+[", "Ctrl+Shift+Down"), keywords="orden capa abajo"),
    *[_doc("object.pathfinder." + k, "Buscatrazos: " + n, via="menu", keywords="combinar formas")
      for k, n in PATHFINDER],
    *[_doc("object.align." + k, "Alinear: " + n, via="menu", keywords="alineacion") for k, n in ALIGN],
    _doc("object.distribute.h", "Repartir en horizontal", via="menu", keywords="distribuir"),
    _doc("object.distribute.v", "Repartir en vertical", via="menu", keywords="distribuir"),
    _doc("object.remove_bg", "Quitar fondo…", via="menu", keywords="recortar persona"),
    _doc("object.text_behind", "Texto detrás de la persona", via="menu",
         keywords="persona delante texto detras recorte profundidad titulo"),
    _doc("object.pop_out", "La persona sale del marco", via="menu",
         keywords="persona sale marco foto fuera pop out recorte cabeza"),
    _doc("object.front_remove", "Quitar la persona delante", via="menu", keywords="persona delante quitar"),
    _doc("text.photo_fill", "La foto dentro del texto", via="menu",
         keywords="palabra silueta foto dentro letras rellenar texto imagen marco"),
    _doc("text.photo_out", "Sacar la foto del texto", via="menu", keywords="palabra foto quitar sacar letras"),
    _doc("text.wave", "Texto en onda", via="menu", keywords="onda ondulado ola texto letras suben bajan"),
    _doc("text.wave_off", "Quitar la onda", via="menu", keywords="onda quitar recto texto"),
    _doc("object.remove_bg_group", "Recortar el equipo…", via="menu",
         keywords="quitar fondo grupo equipo plantilla personas"),
    _doc("object.team_retouch", "Repasar el recorte del equipo…", via="menu",
         keywords="pincel recorte equipo máscara cartel repasar jugadoras añadir quitar"),
    _a("object.team_light", "Editar la luz del equipo en STUDIO…", kind="navigate", via="menu",
       keywords="luz equipo cartel studio revelar jugadoras temporada"),
    _doc("object.champions_colors", "Colores del club (Campeones)…", via="menu",
         keywords="campeones pabellón estadio colores club"),
    _doc("object.vectorize", "Vectorizar imagen…", via="menu", grant="ai.vectorization", keywords="svg trazar"),
    _doc("object.upscale", "Ampliar con IA…", via="menu", keywords="resolucion agrandar"),
    _a("object.generator", "Texturas, partículas y efectos…", kind="panel", via="menu",
       keywords="nieve confeti textura"),
    _doc("object.fx_effect", "Efecto especial (cromo, fuego, neón…)…", via="menu", keywords="metal brillo"),
    _doc("object.qr", "Código QR…", via="menu", keywords="enlace"),
    _doc("text.add_title", "Añadir título", via="menu", keywords="texto"),
    _doc("text.add_subtitle", "Añadir subtítulo", via="menu", keywords="texto"),
    _a("text.new_font", "Crear una fuente…", kind="navigate", via="menu", effect="disk",
       keywords="letra tipografía propia nueva dibujar mezclar vector mías"),
    _doc("text.add_body", "Añadir texto", via="menu", keywords="parrafo"),
    _a("select.none", "No seleccionar nada", via="menu", keywords="deseleccionar"),
    _a("view.snap", "Imán (guías inteligentes)", kind="toggle", via="menu", keywords="ajustar alinear"),
    _a("view.advanced", "Vista avanzada (herramientas y ayuda a la vista)", kind="toggle", via="menu",
       keywords="illustrator columna"),
    _a("window.properties", "Propiedades", kind="panel", via="menu"),
    _a("window.layers", "Capas", kind="panel", via="menu"),
    *[_a("window.library." + k, "Bibliotecas: " + n, kind="panel", via="menu") for _i, k, n in LIBRARIES],
    # Texto
    _doc("text.bold", "Negrita (en el cuadro de texto: lo seleccionado)", ("Ctrl+B",), keywords="letra"),
    _doc("text.italic", "Cursiva", ("Ctrl+I",), keywords="letra"),
    _doc("text.underline", "Subrayado", ("Ctrl+U",), keywords="letra"),
    _doc("text.upper", "Mayúsculas", ("Ctrl+Shift+K",), keywords="letra"),
    _doc("text.bigger", "Letra más grande", ("Ctrl+>",), repeat=True, keywords="tamaño fuente"),
    _doc("text.smaller", "Letra más pequeña", ("Ctrl+<",), repeat=True, keywords="tamaño fuente"),
    _doc("text.outline", "Crear contornos del texto", ("Ctrl+Shift+O",), via="menu",
         keywords="convertir trazado vector"),
    # Ver y Ventana
    _a("view.zoom_in", "Acercar", ("Ctrl++", "Ctrl+="), keywords="zoom"),
    _a("view.zoom_out", "Alejar", ("Ctrl+-",), keywords="zoom"),
    _a("view.fit", "Encajar la página", ("Ctrl+0",), via="menu", keywords="zoom ajustar"),
    _a("view.actual", "Tamaño real (100 %)", ("Ctrl+1",), via="menu", keywords="zoom"),
    _a("view.grid", "Retícula y guías…", ("Ctrl+'",), via="menu", kind="panel", keywords="columnas margen"),
    _a("view.page_grid", "Páginas en cuadrícula", ("Ctrl+Shift+P",), via="menu", kind="panel",
       keywords="ordenar paginas"),
    _a("view.fullscreen", "Pantalla completa", ("F11",), via="menu", kind="toggle"),
    _a("window.layer_info", "Información de la capa", ("Ctrl+Shift+I",), via="menu", kind="panel",
       keywords="ficha"),
    _a("help.shortcuts", "Atajos de teclado", ("?",), via="menu", kind="panel", keywords="ayuda teclas"),
    # Herramientas
    _tool("select", "Selección", ("V",), "mover flecha"),
    _tool("direct", "Selección directa (nodos)", ("A",), "nodos puntos"),
    _tool("pen", "Pluma", ("P",), "bezier trazado curva"),
    _tool("text", "Texto", ("T",), "escribir"),
    _tool("rect", "Rectángulo", ("R", "M"), "forma cuadrado"),
    _tool("ellipse", "Círculo / elipse", ("C", "L"), "forma circulo"),
    _tool("hand", "Mano", ("H",), "mover vista"),
    _tool("zoom", "Zoom", ("Z",), "lupa"),
    # Mover lo elegido
    _nudge("left", "Mover 1 px (Mayús: 10)", ("Left",)),
    _nudge("right", "Mover a la derecha 1 px", ("Right",)),
    _nudge("up", "Mover arriba 1 px", ("Up",)),
    _nudge("down", "Mover abajo 1 px", ("Down",)),
    _nudge("left10", "Mover a la izquierda 10 px", ("Shift+Left",)),
    _nudge("right10", "Mover a la derecha 10 px", ("Shift+Right",)),
    _nudge("up10", "Mover arriba 10 px", ("Shift+Up",)),
    _nudge("down10", "Mover abajo 10 px", ("Shift+Down",)),
    # Marca (panel Marca; la marca es la de brand_core, la misma de Flow y BRAND STUDIO)
    _a("brand.panel", "Marca: abrir el panel", kind="panel", keywords="colores fuentes logos paletas identidad"),
    _doc("brand.apply_fonts", "Marca: aplicar sus fuentes a este diseño", keywords="tipografia titulos texto"),
    _doc("brand.apply_palette", "Marca: aplicar la paleta elegida (o la primera) a todo el diseño",
         keywords="colores estilo"),
    _a("brand.check", "Marca: comprobar este diseño", kind="panel",
       keywords="coherencia colores fuentes logotipo contraste revisar"),
    _a("brand.save_palette", "Marca: guardar los colores de este diseño como paleta", effect="disk",
       keywords="colores"),
    # Efectos de texto (a los textos elegidos; el panel Propiedades los ajusta)
    *[_doc("textfx." + k, "Efecto de texto: " + (label if k != "none" else "quitar"),
           keywords="texto efecto " + label.lower()) for k, (label, _) in _TEXT_FX.items()],
    # Ratón (solo ayuda)
    _gesture("alt_drag", "Alt+arrastrar", "Duplicar arrastrando"),
    _gesture("wheel", "Rueda", "Desplazar (Mayús: en horizontal)"),
    _gesture("ctrl_wheel", "Ctrl+rueda", "Zoom"),
    _gesture("space_drag", "Espacio+arrastrar", "Mover la vista"),
    _gesture("double_click", "Doble clic", "Escribir en un texto · recortar una foto"),
    _gesture("shift_scale", "Mayús al escalar", "Libera o fija la proporción"),
]

# Herramientas de la IA (D-164, primer lote de A1): cambios del diseño que se deshacen con Ctrl+Z y lo que se ve.
# Fuera: Archivo (ventanas, diálogos y disco), deshacer y rehacer (lo hace el motor con su punto de control), copiar,
# cortar y pegar (portapapeles), eliminar (borrar pide siempre un clic), soltar la selección (estado de la
# herramienta), actualizar o editar en VECTOR (lee otro archivo; otra ventana), quitar fondo, vectorizar, ampliar con
# IA, efectos especiales, QR y texturas (diálogos e IA), ventanas, paneles y ayuda, imán, vista avanzada, pantalla
# completa, retícula y páginas (preferencias o ventanas), herramientas del ratón, mover a flechas (necesita
# parámetros), gestos y lo de Marca que abre ventanas o guarda en el disco.
AI_TOOLS = (
    "graphics.edit.select_all", "graphics.select.none", "graphics.edit.duplicate",
    "graphics.object.group", "graphics.object.ungroup", "graphics.object.lock",
    "graphics.arrange.forward", "graphics.arrange.backward", "graphics.arrange.front", "graphics.arrange.back",
    *("graphics.object.pathfinder." + k for k, _n in PATHFINDER),
    *("graphics.object.align." + k for k, _n in ALIGN),
    "graphics.object.distribute.h", "graphics.object.distribute.v",
    "graphics.text.add_title", "graphics.text.add_subtitle", "graphics.text.add_body",
    "graphics.text.bold", "graphics.text.italic", "graphics.text.underline", "graphics.text.upper",
    "graphics.text.bigger", "graphics.text.smaller", "graphics.text.outline",
    "graphics.brand.apply_fonts", "graphics.brand.apply_palette",
    *("graphics.textfx." + k for k in _TEXT_FX),                      # «none» = quitar el efecto
    "graphics.view.zoom_in", "graphics.view.zoom_out", "graphics.view.fit", "graphics.view.actual",
)
ACTIONS = [replace(a, ai=True) if a.id in AI_TOOLS else a for a in ACTIONS]

# Herramientas para diseñar con llamadas (D-249, D-250; `graphics_ai.py`): ids de elemento estables y medidas en la
# unidad del documento (px o mm, también la letra). Leer = effect none; cambiar = un paso de Ctrl+Z; abrir un diseño
# nuevo o ir a una página = view (no cambia el diseño que había). Fuera: exportar, guardar, compartir y borrar.
_ID = {"type": "str", "required": True, "max_len": 64, "help": "id del elemento (graphics.doc.read)"}
_IDS = {"type": "str", "required": True, "max_len": 2000, "help": "ids separados por comas"}
_PAGE = {"type": "int", "min": -1, "max": 999, "help": "página (0 = la primera); sin ella, la activa"}
_LEN = {"type": "number", "min": -100000, "max": 100000}
_POS = {"type": "number", "min": 0.01, "max": 100000}


def _len(help_):
    return dict(_LEN, help=help_)


def _pos(help_):
    return dict(_POS, help=help_)


_BOX = {"x": _len("izquierda, en la unidad del documento"), "y": _len("arriba, en la unidad del documento"),
        "w": _pos("ancho"), "h": _pos("alto")}
_COLOR = {"type": "str", "max_len": 9, "help": "#RRGGBB o #RRGGBBAA"}
_ADJ = {"type": "number", "min": -100, "max": 100}
def _templates_list():
    """`graphics.templates.list`: con el interruptor de graphics_ai_templates encendido, por medida (29-12-2026)."""
    import graphics_ai_templates as AT
    if AT.on():
        return _read("templates.list", "Leer plantillas de una medida", "Las plantillas de una medida (como mucho "
                     f"{AT.LIST_MAX}), las que más se parecen a `query` primero y, a igualdad, las que no llevan "
                     "marcos de foto; cada una dice cuántos lleva (photos).",
                     {"size": {"type": "str", "max_len": 80, "required": True, "help": "la medida del encargo"},
                      "query": {"type": "str", "max_len": 80, "help": "de qué va el encargo, en dos o tres palabras"},
                      "group": {"type": "str", "max_len": 60, "help": "solo las de este grupo"}},
                     {"templates": "name, group, photos", "more": "cuántas más hay"})
    return _read("templates.list", "Leer plantillas y tamaños", "Plantillas (con su grupo y tamaño), tamaños con nombre "
                 "y estilos de color y fuente que hay.", {"group": {"type": "str", "max_len": 60,
                                                                    "help": "solo las de este grupo"}},
                 {"templates": "name, group, size", "sizes": "name, group, width, height, unit", "styles": "nombres"})


_SIZE = {"size": {"type": "str", "max_len": 80, "help": "tamaño con nombre (graphics.templates.list: sizes)"},
         "width": _pos("ancho a medida"), "height": _pos("alto a medida"),
         "unit": {"type": "choice", "choices": ["px", "mm"], "help": "unidad del tamaño a medida"}}
_EL = {"element": "el elemento tal como queda (id, tipo, caja, colores, fuente…)", "id": "su id"}


DESIGN_AI = True      # abiertas a la IA (ai=True); tests/test_ai_tools_views.py las cuenta


def _read(aid, name, doc, params=None, result=None):
    return _a(aid, name, effect="none", palette=False, ai=DESIGN_AI, ai_doc=doc, params=params or {},
              result=result or {}, keywords="ia herramienta leer")


def _edit(aid, name, doc, params=None, result=None):
    return _doc(aid, name, palette=False, ai=DESIGN_AI, ai_doc=doc, params=params or {}, result=result or _EL,
                keywords="ia herramienta")


def _look(aid, name, doc, params=None, result=None):
    return _a(aid, name, kind="navigate", effect="view", palette=False, ai=DESIGN_AI, ai_doc=doc, params=params or {},
              result=result or {}, keywords="ia herramienta")


DESIGN = [
    # leer
    _read("doc.read", "Leer el diseño", "El diseño abierto: tamaño, unidad, páginas y sus elementos con id, tipo, "
          "caja, texto, colores y fuente. Con page, solo los elementos de esa página.", {"page": _PAGE},
          {"document": "id, name, unit, width, height, page, pages[{index, background, elements}]"}),
    _read("doc.selection", "Leer lo elegido", "Los elementos elegidos ahora en el lienzo.", {},
          {"ids": "ids elegidos", "elements": "sus datos"}),
    _read("brand.read", "Leer la marca activa", "La marca activa: fuentes de títulos y texto, colores, paletas "
          "(con su índice) y logotipos.", {}, {"brand": "name, title_font, body_font, colors, palettes, logos"}),
    _templates_list(),
    _read("templates.slots", "Leer los huecos de una plantilla", "Lo que hay que rellenar en una plantilla: sus "
          "textos (con el de ejemplo, su tamaño y si es título) y sus marcos de foto (con su proporción), en orden "
          "de lectura: el orden de graphics.page.fill.",
          {"template": {"type": "str", "required": True, "max_len": 80}},
          {"texts": "[{index, id, text, size, role}]", "photos": "[{index, id, empty, aspect}]", "size": ""}),
    _read("uploads.list", "Leer las fotos de Subidos", "Las fotos de Subidos, con el id para graphics.el.add_photo.",
          {}, {"uploads": "id, name, w, h"}),
    _read("page.thumbnail", "Ver una página en miniatura", "Una página del diseño como imagen PNG (base64).",
          {"page": _PAGE, "side": {"type": "int", "min": 64, "max": 1024, "default": 512,
                                   "help": "lado mayor en píxeles"}},
          {"image": "mime, base64, w, h, page"}),
    _read("photo.text_space", "Dónde hay sitio para texto en una foto", "Zonas de una foto colocada donde un texto "
          "no tapa caras ni lo que destaca, con lo tranquila que es cada una y el color de letra que se lee encima. "
          "Lo mira PhootFlow en local: la foto no sale.", {"id": _ID},
          {"zones": "[{zone, x, y, w, h, quiet 0..1, covers_subject, text_color}]", "best": "la mejor zona"}),
    _read("doc.check", "Comprobar el diseño", "Texto que no cabe o se sale, textos que se montan, contraste "
          "medido sobre lo que hay de verdad detrás de las letras (también fotos), texto partido entre dos fondos, "
          "margen, fuentes que faltan, ppp de las fotos y la marca. No cambia nada; `fix` trae la herramienta y los "
          "parámetros que lo arreglan, cuando los hay.", {"page": _PAGE},
          {"issues": "[{rule, severity error|warn|info, page, element, text, fix?: {tool, params}}]",
           "counts": "por gravedad"}),
    # documento y páginas
    _look("doc.new", "Crear un diseño nuevo", "Abre un diseño nuevo por tamaño con nombre, a medida o desde una "
          "plantilla. El que estaba abierto se guarda y no cambia.",
          dict(_SIZE, template={"type": "str", "max_len": 80, "help": "plantilla (graphics.templates.list)"},
               name={"type": "str", "max_len": 120}, background=_COLOR,
               brand={"type": "bool", "default": True, "help": "con plantilla: fuentes y colores de la marca"}),
          {"document": "el diseño nuevo"}),
    _edit("doc.resize", "Cambiar el tamaño del diseño", "Pasa el diseño a otra medida recolocando lo que hay "
          "(como «Redimensionar»).", _SIZE, {"document": "el diseño con la nueva medida"}),
    _edit("page.add", "Añadir una página", "Añade una página detrás de la activa y va a ella.",
          {"duplicate": {"type": "bool", "default": False, "help": "copia de la activa"}},
          {"page": "índice de la nueva", "pages": "cuántas hay"}),
    _edit("page.use_template", "Usar una plantilla en la página", "Pone en la página los elementos de una "
          "plantilla adaptada al tamaño del diseño (sustituye lo que hubiera; Ctrl+Z lo devuelve). Con brand, con "
          "las fuentes y colores de la marca activa.",
          {"template": {"type": "str", "required": True, "max_len": 80}, "page": _PAGE,
           "brand": {"type": "bool", "default": True}},
          {"texts": "huecos de texto", "photos": "marcos de foto", "brand": "si tomó la marca"}),
    _edit("page.fill", "Rellenar los huecos de la página", "Rellena textos y marcos de foto en orden de lectura "
          "(graphics.templates.slots): texts separados por « | » («-» deja uno como está; \\n = salto de línea) y "
          "photos separadas por comas (id de LIBRARY o «subidos:…»; «-» salta un marco). Cada texto conserva su "
          "fuente, color y caja.",
          {"texts": {"type": "str", "max_len": 4000}, "photos": {"type": "str", "max_len": 2000}, "page": _PAGE},
          {"texts": "", "photos": "", "filled": "cuántos huecos cambiaron"}),
    _edit("page.write", "Escribir el título y los datos", "Un solo paso: el título al hueco de título y cada línea "
          "de lines (una por dato, tal cual los dio la persona) a los demás huecos de texto en orden de lectura; lo "
          "que no quepa va debajo con la misma letra y los textos de ejemplo que sobran se ocultan.",
          {"title": {"type": "str", "max_len": 300, "help": "el título, tal cual"},
           "lines": {"type": "str", "max_len": 4000, "help": "los demás datos, uno por línea"}, "page": _PAGE},
          {"placed": "[{id, text}] en huecos de la plantilla", "added": "[{id, text}] añadidos debajo",
           "hidden": "[{id, text}] textos de ejemplo ocultados"}),
    _look("page.go", "Ir a una página", "Hace activa una página.", {"page": dict(_PAGE, required=True, min=0)},
          {"page": "la activa"}),
    _edit("page.background", "Color de fondo de la página", "El color de fondo de una página.",
          {"color": dict(_COLOR, required=True), "page": _PAGE}, {"page": "", "background": ""}),
    # crear
    _edit("el.add_text", "Añadir un texto", "Un texto editable. Sin x/y va centrado; con max_h la letra baja "
          "lo justo para caber en ese alto. Las medidas, en la unidad del documento.",
          {"text": {"type": "str", "required": True, "max_len": 2000},
           "role": {"type": "choice", "choices": ["title", "subtitle", "body"], "default": "body",
                    "help": "tamaño de partida y fuente de la marca"},
           "x": _BOX["x"], "y": _BOX["y"], "w": _BOX["w"], "max_h": _pos("alto máximo (encoge la letra)"),
           "font": {"type": "str", "max_len": 80, "help": "familia instalada"}, "size": _pos("tamaño de letra"),
           "color": _COLOR, "bold": {"type": "bool"}, "italic": {"type": "bool"},
           "align": {"type": "choice", "choices": ["left", "center", "right", "justify"]}, "page": _PAGE}),
    _edit("el.add_photo", "Añadir una foto", "Una foto de LIBRARY (su id) o de Subidos («subidos:<archivo>»); "
          "nunca una ruta. Con into rellena un marco de foto vacío de una plantilla.",
          dict(_BOX, source={"type": "str", "required": True, "max_len": 300},
               into={"type": "str", "max_len": 64, "help": "id de un marco de foto"}, page=_PAGE)),
    _edit("el.add_shape", "Añadir una forma", "Rectángulo, elipse, triángulo, estrella o línea.",
          dict(_BOX, shape={"type": "choice", "choices": list(G_SHAPES), "required": True}, fill=_COLOR,
               stroke=_COLOR, stroke_w={"type": "number", "min": 0, "max": 10000},
               radius={"type": "number", "min": 0, "max": 100000, "help": "esquinas redondeadas"}, page=_PAGE)),
    _edit("el.add_qr", "Añadir un código QR", "Un código QR vectorial con un enlace o un texto.",
          {"text": {"type": "str", "required": True, "max_len": 1000}, "x": _BOX["x"], "y": _BOX["y"],
           "size": _pos("lado"), "color": _COLOR, "background": _COLOR, "page": _PAGE}),
    # cambiar por id
    _edit("el.set_text", "Cambiar un texto", "Sustituye lo escrito en un texto (vacío = lo oculta).",
          {"id": _ID, "text": {"type": "str", "required": True, "max_len": 2000}}),
    _edit("el.hide", "Ocultar un elemento", "Lo que sobra (un texto de ejemplo, uno repetido, una forma que tapa) "
          "deja de verse y de exportarse; sigue en Capas. No se borra nada: borrar lo hace la persona.",
          {"id": _ID}),
    _edit("page.hide_examples", "Ocultar los textos de ejemplo que sobran", "Oculta de una vez, en todas las "
          "páginas, los textos que siguen con el de ejemplo de la plantilla. Siguen en Capas; no se borra nada. "
          "Lo que la persona sí quiere, ponlo antes con graphics.el.set_text o graphics.page.fill.",
          {}, {"hidden": "[{id, text}] lo que se ha ocultado", "count": "cuántos"}),
    _edit("el.style_text", "Dar estilo a un trozo del texto", "Negrita, cursiva, subrayado, color o tamaño "
          "propios para un trozo de un texto, buscado por lo que dice (no por posición); lo demás no cambia. Sin "
          "occurrence, todas las veces que sale.",
          {"id": _ID, "fragment": {"type": "str", "required": True, "max_len": 500},
           "occurrence": {"type": "int", "min": 0, "max": 999, "default": 0, "help": "cuál (1 = la primera)"},
           "bold": {"type": "bool"}, "italic": {"type": "bool"}, "underline": {"type": "bool"},
           "color": _COLOR, "size": _pos("tamaño de letra del trozo")}),
    _edit("el.clear_text_styles", "Quitar los estilos de los trozos", "Todo el texto vuelve al estilo del texto.",
          {"id": _ID}),
    _edit("el.set_box", "Mover o cambiar la caja", "Posición y tamaño de un elemento (lo que se dé). En un texto, "
          "h es el alto máximo: la letra baja para caber.", dict(_BOX, id=_ID)),
    _edit("el.set_rotation", "Girar un elemento", "Giro en grados, en el sentido de las agujas del reloj.",
          {"id": _ID, "degrees": {"type": "number", "required": True, "min": -360, "max": 360}}),
    _edit("el.set_order", "Cambiar el orden", "Delante o detrás de los demás de su página.",
          {"id": _ID, "to": {"type": "choice", "required": True, "choices": ["front", "back", "forward",
                                                                              "backward"]}},
          {"id": "", "index": "su sitio (0 = el de más atrás)", "count": "cuántos hay"}),
    _edit("el.set_color", "Cambiar el color", "Color de un texto, el relleno o el borde de una forma, o un "
          "vector o QR.", {"id": _ID, "color": dict(_COLOR, required=True),
                           "part": {"type": "choice", "choices": ["auto", "text", "fill", "stroke"],
                                    "default": "auto"}}),
    _edit("el.set_font", "Cambiar la fuente", "Fuente, tamaño, negrita, cursiva, mayúsculas, interlineado y "
          "espaciado de un texto.",
          {"id": _ID, "font": {"type": "str", "max_len": 80}, "size": _pos("tamaño de letra"),
           "bold": {"type": "bool"}, "italic": {"type": "bool"}, "upper": {"type": "bool"},
           "line": {"type": "number", "min": 0.5, "max": 4, "help": "interlineado (1.15 = normal)"},
           "spacing": {"type": "number", "min": -0.2, "max": 2, "help": "espaciado entre letras (em)"}}),
    _edit("el.set_align", "Alinear el texto", "Alineación del texto dentro de su caja.",
          {"id": _ID, "align": {"type": "choice", "required": True, "choices": ["left", "center", "right",
                                                                                 "justify"]}}),
    _edit("el.set_opacity", "Cambiar la opacidad", "Opacidad de 0 (invisible) a 1.",
          {"id": _ID, "opacity": {"type": "number", "required": True, "min": 0, "max": 1}}),
    _edit("el.set_crop", "Recortar la foto", "Encuadre de la foto dentro de su marco: zoom ≥ 1 y el punto que "
          "queda en el centro (fx, fy de 0 a 1).",
          {"id": _ID, "zoom": {"type": "number", "min": 1, "max": 10},
           "fx": {"type": "number", "min": 0, "max": 1}, "fy": {"type": "number", "min": 0, "max": 1}}),
    _edit("el.set_text_fx", "Efecto de texto", "Sombra, contorno, neón… de un texto; none lo quita.",
          {"id": _ID, "effect": {"type": "choice", "required": True, "choices": list(_TEXT_FX)}}),
    _edit("el.align", "Alinear elementos", "Alinea varios entre sí, o uno (o cada uno, con to=page) a la página.",
          {"ids": _IDS, "how": {"type": "choice", "required": True, "choices": [k for k, _n in ALIGN]},
           "to": {"type": "choice", "choices": ["auto", "page"], "default": "auto"}},
          {"ids": "", "elements": "cómo quedan"}),
    _edit("el.distribute", "Repartir elementos", "Reparte tres o más con el mismo hueco.",
          {"ids": _IDS, "axis": {"type": "choice", "required": True, "choices": ["h", "v"]}},
          {"ids": "", "elements": "cómo quedan"}),
    _edit("el.group", "Agrupar elementos", "Agrupa dos o más de la misma página.", {"ids": _IDS},
          {"group": "id del grupo", "ids": ""}),
    _edit("el.ungroup", "Desagrupar", "Deshace el grupo de un elemento.", {"id": _ID}, {"ids": "los que estaban"}),
    # fotos
    _edit("photo.adjust", "Ajustar una foto", "Ajustes rápidos de una foto (brillo, contraste, saturación, calidez, "
          "viñeta), de -100 a 100 (viñeta, 0 a 100). Solo los que se den; 0 lo quita.",
          {"id": _ID, "bright": _ADJ, "contrast": _ADJ, "sat": _ADJ, "warm": _ADJ,
           "vignette": dict(_ADJ, min=0)}),
    _edit("photo.shade", "Oscurecer la zona de un texto", "Para que un texto se lea sobre una foto: una forma lisa "
          "detrás de él (box) o un degradado editable desde el borde de la página que pasa por detrás (gradient). Va "
          "justo debajo del texto; la foto no cambia. Con un color claro, aclara.",
          {"id": dict(_ID, help="id del texto"),
           "kind": {"type": "choice", "choices": ["gradient", "box"], "default": "gradient"},
           "color": _COLOR, "opacity": {"type": "number", "min": 0.05, "max": 1, "default": 0.6},
           "edge": {"type": "choice", "choices": ["auto", "top", "bottom", "left", "right"], "default": "auto"},
           "pad": {"type": "number", "min": 0, "max": 100000, "help": "aire alrededor del texto"}},
          dict(_EL, under="id del texto")),
    _edit("photo.cut", "Recortar una foto con formas", "intersect deja la foto solo dentro de las formas (o "
          "letras); subtract abre su hueco. Las formas pasan a la foto: graphics.photo.uncut las devuelve.",
          {"id": dict(_ID, help="id de la foto"), "shapes": dict(_IDS, help="ids de formas, vectores o textos"),
           "mode": {"type": "choice", "choices": ["intersect", "subtract"], "default": "intersect"}}),
    _edit("photo.uncut", "Quitar los recortes de una foto", "La foto entera otra vez y las formas encima.",
          {"id": _ID}),
    _edit("photo.remove_background", "Quitar el fondo de una foto", "Un recorte nuevo (el original no se toca); "
          "graphics.photo.restore_background lo deshace. Personas solo si el modelo ya está en el equipo: si no, se "
          "dice; nunca se descarga nada.",
          {"id": _ID, "method": {"type": "choice", "choices": ["auto", "color", "object", "person"],
                                 "default": "auto"}}, dict(_EL, method="el que se usó")),
    _edit("photo.restore_background", "Devolver el fondo a una foto", "Vuelve a la foto con su fondo.",
          {"id": _ID}),
    # logotipos de la marca
    _read("brand.logos", "Leer los logotipos de la marca", "Los logotipos de la marca activa: variante, para qué "
          "fondo sirve cada uno (light, dark, color, any), ancho mínimo en la unidad del documento y área de "
          "protección.", {}, {"logos": "[{id, name, variant, background, for, min_w, clear_space}]"}),
    _edit("brand.add_logo", "Poner el logotipo de la marca", "Coloca el logotipo que toca para el fondo de ese "
          "sitio (lo mide en la página), a su tamaño mínimo o más y con su área de protección libre del borde. Si "
          "la marca no tiene variante para ese fondo, lo dice: un logotipo nunca se recolorea.",
          {"place": {"type": "choice", "choices": ["top-left", "top-right", "bottom-left", "bottom-right",
                                                   "top-center", "bottom-center", "center"], "default": "top-left"},
           "x": _BOX["x"], "y": _BOX["y"], "w": _pos("ancho (sin él, el de partida y nunca menos del mínimo)"),
           "logo": {"type": "str", "max_len": 64, "help": "id de un logotipo (graphics.brand.logos)"},
           "page": _PAGE},
          dict(_EL, logo="el logotipo elegido", background="light o dark, el fondo medido",
               clear_space="área de protección")),
    _look("el.select", "Elegir elementos", "Elige esos elementos en el lienzo (vacío = ninguno).",
          {"ids": {"type": "str", "max_len": 2000}}, {"ids": "elegidos"}),
    # marca y estilo
    _edit("brand.use_palette", "Aplicar una paleta de la marca", "Recolorea todo el diseño con una paleta de la "
          "marca activa (por índice o nombre) y sus fuentes.",
          {"index": {"type": "int", "min": -1, "max": 99}, "name": {"type": "str", "max_len": 80}},
          {"palette": "la aplicada", "document": ""}),
    _edit("brand.use_fonts", "Aplicar las fuentes de la marca", "Pone las fuentes de la marca en los textos: "
          "títulos los grandes, texto el resto.", {}, {"changed": "textos cambiados"}),
    _edit("style.apply", "Aplicar un estilo", "Paleta y fuentes de un estilo de Graphics a todo el diseño.",
          {"name": {"type": "choice", "required": True, "choices": list(_STYLE_NAMES)}},
          {"style": "", "document": ""}),
]
ACTIONS += DESIGN

register_all(ACTIONS)


def sync_templates_list() -> None:
    """Vuelve a registrar `graphics.templates.list` según el interruptor de graphics_ai_templates (para quien lo
    cambia con el programa en marcha: `graphics_ai_templates.set_on`, pruebas y generadores de ejemplos)."""
    import actions.registry as R
    a = _templates_list()
    R._REGISTRY[a.id] = a
