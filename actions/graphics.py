"""Acciones de Graphics. Las funciones las pone `GraphicsView.action_handlers()` (graphics.py).

`via="menu"`: la tecla la lleva la acción del menú (Archivo, Edición, Ver…), que la toma de aquí.
"""
from dataclasses import replace

from actions.registry import Action, register_all
from graphics_textfx import FX as _TEXT_FX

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
    _a("file.duplicate", "Duplicar diseño", via="menu", effect="disk", keywords="copia"),
    _doc("file.add_image", "Añadir imagen o logo…", via="menu", keywords="foto archivo colocar"),
    _a("file.save", "Guardar", ("Ctrl+S",), via="menu", effect="disk", keywords="guardar diseño"),
    _a("file.export", "Exportar…", ("Ctrl+E",), via="menu", effect="disk",
       keywords="exportar png jpg pdf svg imprenta video gif"),
    _a("file.to_garment", "Llevar a una prenda (Fashion)…", kind="navigate", via="menu", effect="disk",
       keywords="fashion camiseta prenda estampar arte enlazado"),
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
    _doc("object.vectorize", "Vectorizar imagen…", via="menu", grant="ai.vectorization", keywords="svg trazar"),
    _doc("object.upscale", "Ampliar con IA…", via="menu", keywords="resolucion agrandar"),
    _a("object.generator", "Texturas, partículas y efectos…", kind="panel", via="menu",
       keywords="nieve confeti textura"),
    _doc("object.fx_effect", "Efecto especial (cromo, fuego, neón…)…", via="menu", keywords="metal brillo"),
    _doc("object.qr", "Código QR…", via="menu", keywords="enlace"),
    _doc("text.add_title", "Añadir título", via="menu", keywords="texto"),
    _doc("text.add_subtitle", "Añadir subtítulo", via="menu", keywords="texto"),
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

register_all(ACTIONS)
