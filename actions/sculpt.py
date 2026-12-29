"""Acciones de SCULPT (hoja «Botones3DSculpt» del lienzo). Las funciones las pone `sculpt_actions.attach(view)`; las comunes de
los módulos 3D salen de `actions.nav3d` (las que SCULPT ya hace)."""
from actions import nav3d
from actions.registry import Action, register_all

E = "sculpt"
COMMON = (*nav3d.SOLID_IDS, "nav.orbit", "nav.pan", "nav.zoom", "nav.fit", "views.persp", "views.top", "views.front", "views.side", "views.grid4",
          "edit.select", "edit.move", "edit.rotate", "edit.scale", "view.magnet", "view.grid", "view.isolate")


def _a(aid, name, keys=(), **kw):
    return Action(f"{E}.{aid}", E, name, keys=tuple(keys), **kw)


def _doc(aid, name, keys=(), **kw):
    """Cambia la figura y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


# pincel de la ventana → (acción, nombre, teclas, palabras)
BRUSHES = {
    "clay": ("brush.clay", "Pincel: arcilla", ("C",), "capa añadir material barro"),
    "draw": ("brush.draw", "Pincel: dibujar", ("D",), "cordon surco linea relieve"),
    "flatten": ("brush.flatten", "Pincel: aplanar", ("Shift+F",), "llano liso cara"),
    "plane_cut": ("brush.plane_cut", "Pincel: recortar plano", ("Shift+X",), "cortar cara plana faceta rebajar"),
    "smooth": ("brush.smooth", "Pincel: suavizar", (), "alisar quitar bultos"),
    "grab": ("brush.grab", "Pincel: estirar", ("G",), "arrastrar mover coger tirar"),
    "inflate": ("brush.inflate", "Pincel: inflar", ("I",), "volumen hinchar hundir"),
    "pinch": ("brush.pinch", "Pincel: pellizcar", ("P",), "arista marcar juntar"),
    "texture": ("brush.texture", "Pincel: textura (escamas, poros, tu foto)", ("T",), "escamas poros piel cuero corteza piedra tejido relieve foto estampar sello alpha"),
    "mask": ("brush.mask", "Pincel: máscara", ("Ctrl+M",), "tapar proteger"),
}
COLOURS = {
    "paint": ("color.paint", "Pintar color", ("B",), "pincel de color pintura colorear"),
    "pick": ("color.pick", "Cuentagotas: coger un color de la figura", (), "color muestra"),
    "fill": ("color.fill", "Rellenar de color", (), "bote cubo zona pintar"),
    "erase": ("color.erase", "Borrar lo pintado", ("E",), "goma quitar color"),
}
SHAPES = (("sphere", "esfera", "bola"), ("cube", "cubo", "caja dado"), ("cylinder", "cilindro", "tubo"), ("capsule", "cápsula", "pastilla brazo pierna"), ("cone", "cono", "pico"),
          ("ring", "aro", "toro rosquilla anillo"), ("slab", "losa", "base suelo placa"))
LINES = {
    "tube": ("line.tube", "Tubo por una línea", (), "cable manguera cordon ribete cilindro curva"),
    "lock": ("line.lock", "Mechón de pelo por una línea", (), "pelo macizo cabello flequillo barba punta pestaña"),
    "rope": ("line.rope", "Cuerda por una línea", (), "soga cabo retorcida cordon"),
    "braid": ("line.braid", "Trenza por una línea", (), "pelo trenzado tres cabos"),
    "beads": ("line.beads", "Cuentas por una línea", (), "collar perlas bolas remaches repetir"),
}
WARPS = {
    "bend": ("place.bend", "Doblar por donde se toca", (), "codo rodilla curva arco pose doblez"),
    "twist": ("place.twist", "Retorcer", (), "torsion girar espiral trenzar"),
}
STYLES = (("matte", "mate"), ("clay", "arcilla"), ("wire", "alambre"), ("xray", "rayos X"), ("shape", "silueta"))

ACTIONS = [
    # Archivo
    _a("file.new", "Figura nueva", ("Ctrl+N",), effect="disk", keywords="crear proyecto"),
    _a("file.open", "Abrir una figura…", kind="panel", keywords="proyectos"),
    _a("file.rename", "Cambiar el nombre de la figura…", kind="panel", keywords="renombrar"),
    _a("file.save_version", "Guardar una versión de la figura", ("Ctrl+S",), effect="disk", keywords="guardar"),
    _a("file.duplicate", "Duplicar la figura", effect="disk", keywords="copia"),
    _a("file.vector", "Traer un dibujo de VECTOR o un SVG…", ("Ctrl+I",), effect="disk", keywords="inflar capas personaje importar"),
    _a("file.ai", "Crear en 3D con IA desde una imagen…", kind="panel", keywords="foto dibujo personaje figura inteligencia artificial"),
    _doc("file.model", "Traer un modelo 3D: STL, OBJ, GLB, 3MF o PLY…", keywords="importar malla escaneo impresion"),
    _doc("file.lathe", "Tornear un perfil…", keywords="revolucion girar eje jarron vector svg"),
    _doc("file.ribbon", "Extruir un trazo…", keywords="grosor linea plano vector svg"),
    _doc("file.refresh", "Poner la figura al día con su dibujo", keywords="actualizar vector enlazado"),
    _a("file.export", "Exportar la figura: GLB, OBJ, 3MF o STL…", ("Ctrl+E",), effect="disk", keywords="imprimir 3d"),
    _a("file.to_render", "Enviar la figura a RENDER", effect="disk", keywords="imagen realista luz"),
    _a("file.to_print", "Llevar la figura a IMPRESIÓN 3D", effect="disk", keywords="imprimir impresora resina filamento laminar"),
    # Edición
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _doc("part.duplicate", "Duplicar la parte", ("Ctrl+J",), keywords="copiar repetir"),
    _doc("part.mirror", "Copiar la parte al otro lado", keywords="espejo reflejar simetria duplicar"),
    _a("part.depth", "Profundidad de cada parte", kind="panel", keywords="grosor relieve adelanto"),
    _doc("part.propose", "Volver a la profundidad propuesta de la parte", keywords="grosor relieve adelanto"),
    _a("line.apart", "La próxima línea, en otra parte", effect="view", keywords="mechon tubo cuerda separar color"),
    _doc("part.unsculpt", "Quitar lo esculpido de la parte", keywords="restablecer"),
    _doc("mask.clear", "Quitar la máscara", keywords="tapar"),
    _doc("mask.invert", "Invertir la máscara", keywords="tapar"),
    _doc("mask.split", "Separar lo tapado en otra parte", keywords="mascara zona cortar trozo dividir"),
    _doc("mask.peel", "Sacar lo tapado con grosor…", keywords="mascara zona ropa prenda placa extraer"),
    _a("part.join", "Unir o restar partes", kind="panel", keywords="booleana fusionar soldar agujero hueco cortar interseccion comun"),
    _a("color.edges", "Aclarar aristas y oscurecer huecos", kind="panel", keywords="pintura seca desgaste sombra relieve pintar color"),
    _doc("color.clear", "Quitar todo lo pintado de la parte", keywords="color borrar pintura"),
    _doc("mesh.subdivide", "Subdividir la parte", ("Shift+D",), keywords="malla mas detalle triangulos poligonos"),
    _doc("mesh.reduce", "Reducir los triángulos de la parte…", keywords="malla menos poligonos decimar simplificar ligera"),
    _doc("mesh.remesh", "Remallar la parte…", ("Ctrl+R",), keywords="malla triangulos parejos rehacer retopologia"),
    _a("brush.symmetry", "Simetría X", ("X",), effect="view", keywords="espejo lados iguales"),
    _a("brush.texture_photo", "Textura con una foto tuya…", (), effect="view", keywords="relieve imagen alpha sello estampar"),
    _a("brush.bigger", "Pincel más grande", ("]",), effect="view", repeat=True, keywords="tamaño"),
    _a("brush.smaller", "Pincel más pequeño", ("[",), effect="view", repeat=True, keywords="tamaño"),
    _a("window.help", "Atajos de SCULPT", ("?",), kind="panel", keywords="ayuda teclas"),
] + [_a(aid, name, keys, kind="tool", keywords=words) for aid, name, keys, words in (*BRUSHES.values(), *COLOURS.values(), *LINES.values(), *WARPS.values())] \
  + [_doc("shape." + k, f"Añadir una forma: {n}", keywords="basica primitiva empezar " + words) for k, n, words in SHAPES] \
  + [_a("view.style_" + k, f"Vista: {n}", effect="view", keywords="aspecto estilo") for k, n in STYLES]

register_all(ACTIONS + [a for a in nav3d.actions(E) if a.id.removeprefix(E + ".") in COMMON])
