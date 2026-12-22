"""Acciones de Fashion. Las funciones las pone `fashion_actions.handlers(view)`; la ventana las enlaza con
`fashion_actions.attach(view)` (Ctrl+K, recetas de Academy, «Hazlo por mí»).

Las teclas son las que ya tenía `FashionView`: las instala la ventana (Ctrl+Z, Ctrl+Y, Ctrl+Mayús+Z, Ctrl+S) o el
lienzo del patrón (Supr), así que van con `via="host"`. Los menús son de la distribución (fashion_layout).
"""
from actions.registry import Action, register_all

E = "fashion"


def _a(aid, name, keys=(), **kw):
    return Action("fashion." + aid, E, name, keys=tuple(keys), **kw)


def _doc(aid, name, keys=(), **kw):
    """Cambia el proyecto y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


VIEWS = (("2d", "Ver: solo el patrón"), ("split", "Ver: patrón y prenda 3D"), ("3d", "Ver: solo la prenda 3D"))

ACTIONS = [
    # Proyecto
    _a("file.new", "Proyecto nuevo…", effect="disk", keywords="coleccion crear"),
    _a("file.open", "Abrir un proyecto…", kind="panel", keywords="proyectos coleccion"),
    _a("file.duplicate", "Duplicar el proyecto…", effect="disk", keywords="copia"),
    _a("file.save_version", "Guardar una versión", ("Ctrl+S",), via="host", effect="disk", keywords="guardar"),
    _a("file.versions", "Versiones del proyecto…", kind="panel", keywords="historial recuperar"),
    _a("file.save_image", "Guardar imagen…", effect="disk", keywords="foto producto 4k render"),
    _a("file.techpack", "Ficha técnica…", effect="disk", keywords="pdf taller medidas serigrafia bordado dtf"),
    _a("file.send_dtf", "Enviar a DTF…", effect="disk", keywords="imprimir transfer zonas 300 ppp"),
    _a("file.to_mobile", "Llevar al móvil…", effect="disk", keywords="pfgarment phootflow pro"),
    _a("window.collections", "Colecciones", kind="panel", effect="view",
       keywords="coleccion temporada categoria comparar combinaciones hoja lado a lado"),
    _a("file.export_glb", "Exportar en 3D (GLB)…", effect="disk", keywords="gltf ar realidad aumentada tienda 3d"),
    _a("file.turntable", "Vídeo de la prenda girando…", effect="disk", keywords="mp4 vuelta 360 render video"),
    _doc("file.from_mobile", "Traer cambios del móvil…", keywords="pfgarment phootflow pro"),
    # Edición
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), via="host", undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), via="host", undo="none"),
    # Prenda
    _doc("garment.variant", "Prenda: variante de color", keywords="duplicar colorway"),
    _doc("garment.rename", "Prenda: cambiar el nombre…", keywords="renombrar"),
    _doc("garment.remove", "Prenda: quitar del proyecto", keywords="borrar eliminar"),
    # Arte
    _doc("art.image", "Arte: añadir imagen o SVG…", keywords="logo foto estampado"),
    _doc("art.vectorize", "Arte: convertir una foto en vector…", grant="ai.vectorization",
         keywords="logo svg vectorizar"),
    _doc("art.text", "Arte: añadir texto…", keywords="letras"),
    _doc("art.jersey", "Arte: nombre y número (equipación)…", keywords="dorsal camiseta deporte"),
    _doc("art.shape", "Arte: añadir forma", keywords="rectangulo elipse franja"),
    _doc("art.stripes", "Arte: añadir rayas", keywords="franjas"),
    _doc("art.pattern", "Arte: añadir textura", keywords="estampado camuflaje motivo"),
    _doc("art.trim", "Arte: añadir ribete", keywords="borde cenefa bajo escote"),
    _doc("art.to_garments", "Arte: llevar a otras prendas del proyecto…",
         keywords="mismo diseño varios modelos sudadera polo coleccion copiar"),
    # Capa elegida
    _doc("layer.up", "Capa: subir"),
    _doc("layer.down", "Capa: bajar"),
    _doc("layer.duplicate", "Capa: duplicar", keywords="copia"),
    _doc("layer.lock", "Capa: bloquear o desbloquear", keywords="candado"),
    _doc("layer.delete", "Capa: quitar", ("Delete", "Backspace"), via="host", keywords="borrar eliminar"),
    _doc("layer.to_back", "Capa: copiar a la espalda"),
    _doc("layer.to_twin", "Capa: duplicar en la pieza simétrica", keywords="manga espejo"),
    _doc("layer.trim", "Capa: recortar los bordes vacíos"),
    _doc("layer.update", "Capa: actualizar desde el original", keywords="cambio graphics diseño enlazado"),
] + [_a("view." + k, n, kind="toggle", keywords="vista modo") for k, n in VIEWS]

register_all(ACTIONS)
