"""Acciones de RENDER (hojas «Botones 3D» del lienzo). Las funciones las pone `render_actions.attach(view)`; las comunes de
los módulos 3D salen de `actions.nav3d`. Falta a propósito la calidad «Final»: no está en esta versión."""
from actions import nav3d
from actions.registry import Action, register_all

E = "render"


def _a(aid, name, keys=(), **kw):
    return Action(f"{E}.{aid}", E, name, keys=tuple(keys), **kw)


def _doc(aid, name, keys=(), **kw):
    """Cambia la escena y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


TABS = (("scene", "Panel: escena"), ("light", "Panel: luz"), ("materials", "Panel: materiales"), ("camera", "Panel: cámara"), ("result", "Panel: resultado"))

ACTIONS = [
    # Archivo
    _a("file.new", "Escena nueva", effect="disk", keywords="crear proyecto"),
    _a("file.open", "Abrir una escena…", kind="panel", keywords="proyectos"),
    _a("file.rename", "Cambiar el nombre de la escena…", kind="panel", keywords="renombrar"),
    _a("file.duplicate", "Duplicar la escena", effect="disk", keywords="copia"),
    _a("file.save_version", "Guardar una versión de la escena", ("Ctrl+S",), effect="disk", keywords="guardar"),
    _doc("file.import", "Importar un modelo 3D…", ("Ctrl+I",), keywords="glb obj archivo traer"),
    _doc("file.garment", "Traer una prenda de FASHION…", keywords="camiseta sudadera enlazar"),
    _doc("file.vehicle", "Traer un vehículo de SIGNAGE…", keywords="furgoneta rotulacion enlazar"),
    _doc("file.piece", "Traer una pieza de FORMS…", keywords="solido cad exacta enlazar"),
    _doc("file.figure", "Traer una figura de SCULPT…", keywords="escultura personaje enlazar"),
    # Edición
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _doc("edit.duplicate", "Duplicar la luz o la cámara", ("Ctrl+J",), keywords="copiar"),
    _doc("edit.delete", "Quitar lo elegido", ("Delete",), keywords="borrar eliminar"),
    _doc("edit.floor", "Apoyar en el suelo", keywords="bajar base posar"),
    # Escena y luz
    _doc("scene.camera", "Añadir una cámara", ("Shift+C",), keywords="toma encuadre"),
    _doc("scene.sun", "Añadir un sol", ("Shift+L",), keywords="luz sombras duras"),
    _doc("scene.spot", "Añadir un foco", ("Shift+F",), keywords="luz cono"),
    _doc("scene.area", "Añadir una luz de área", ("Shift+A",), keywords="ventana softbox panel"),
    _doc("scene.point", "Añadir una bombilla", keywords="luz punto"),
    _doc("scene.gobo", "Sombra con tu imagen…", keywords="logo logotipo ventana proyectar gobo foco"),
    _doc("scene.hdri", "Entorno: foto de 360°…", ("Shift+E",), keywords="hdr hdri reflejos cielo"),
    _doc("scene.plate", "Tu foto detrás del producto…", keywords="fondo foto mesa sitio componer montaje sombra"),
    _doc("scene.backdrop", "Fondo infinito", ("Shift+B",), keywords="suelo pared ciclorama"),
    _doc("scene.gradient", "Fondo degradado", keywords="color detrás estudio transición"),
    # Materiales
    _a("material.library", "Biblioteca de materiales", ("Shift+M",), kind="panel", keywords="metal plastico tela madera"),
    _doc("material.photos", "Material con tus fotos…", keywords="textura imagen tela madera relieve rugosidad normal pbr"),
    _a("material.apply", "Pintar material con un clic", ("B",), kind="tool", keywords="aplicar pieza"),
    _a("material.dropper", "Copiar el material de otra pieza", ("I",), kind="tool", keywords="cuentagotas"),
    # Vista
    _a("view.live", "Vista en vivo", ("Shift+V",), kind="toggle", keywords="previsualizar resultado"),
    _a("view.camera", "Ver por la cámara", ("Shift+0",), kind="toggle", keywords="encuadre"),
    _a("view.focus", "Tocar dónde enfocar", kind="tool", keywords="diafragma profundidad campo nitido"),
    _a("view.shine", "Poner el brillo donde toques", kind="tool", keywords="luz reflejo destello colocar"),
    _a("view.compare", "Antes / después del render", ("\\",), kind="toggle", keywords="comparar anterior"),
    # Salida
    _a("camera.explode", "Separar las piezas, o volver a juntarlas", effect="document", undo="history", keywords="despiece explosion vista explotada separar abrir montaje"),
    _a("camera.cut", "Cortar para ver el interior, o quitar el corte", effect="document", undo="history", keywords="corte seccion plano interior dentro abrir mitad"),
    _a("materials.finish", "Guardar este acabado", effect="document", undo="history", keywords="variante color version configurador materiales"),
    _a("output.region", "Renderizar solo una zona", ("R",), kind="tool", keywords="region recuadro trozo parte recorte"),
    _a("output.region_off", "Renderizar todo el encuadre", effect="document", undo="history", keywords="quitar zona region"),
    _a("output.image", "Renderizar la imagen", ("F12",), effect="disk", keywords="foto exportar png"),
    _a("output.layers", "Renderizar por capas para EDITS", effect="disk", keywords="psd photoshop recortar objetos luces pases profundidad mascara retocar"),
    _a("output.all", "Renderizar todas las cámaras", effect="disk", keywords="lote cola"),
    _a("output.finishes", "Renderizar todos los acabados", effect="disk", keywords="variantes colores versiones configurador lote"),
    _a("output.web", "Renderizar el giro para la web", effect="disk", keywords="html pagina dedo girar visor 360 tienda producto"),
    _a("output.turntable", "Renderizar un giro de 360°", ("Shift+F12",), effect="disk", keywords="vuelta video mp4"),
    _a("output.video", "Renderizar el vídeo entre cámaras", ("Ctrl+F12",), effect="disk", keywords="recorrido mp4 animacion"),
    _a("output.quality", "Calidad: borrador o normal", kind="toggle", keywords="rapido final muestras"),
    _a("window.help", "Atajos de RENDER", ("?",), kind="panel", keywords="ayuda teclas"),
] + [_a("window." + k, n, kind="panel") for k, n in TABS]

register_all(ACTIONS + nav3d.actions(E))
