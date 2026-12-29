"""Acciones de Events. Las funciones las pone `events_actions.handlers(main)`; la ventana las enlaza e instala sus
teclas con `events_actions.attach(main)` (Ctrl+K del Shell, recetas de Academy, «Hazlo por mí»).

Las teclas son las que tenía `Main` escritas a mano con QShortcut (`via="shortcut"`: las instala
`AB.install_shortcuts`). Las de solo Ctrl+K no tienen teclas. Lo que también vale fuera de Events (abrir carpeta,
licencia, Academy, «Recortar en Studio») sigue en el Ctrl+K del Shell.
"""
from dataclasses import replace

from actions.registry import Action, register_all

E = "events"


def _a(aid, name, keys=(), **kw):
    return Action("events." + aid, E, name, keys=tuple(keys), **kw)


ACTIONS = [
    # Sesión
    _a("session.analyze", "Analizar la sesión", effect="disk", icon="scan", keywords="analisis empezar"),
    _a("session.review", "Revisar una a una", icon="review", keywords="revision aprobar rechazar seguir"),
    _a("session.export", "Exportar", effect="disk", icon="export", keywords="guardar jpg editar entrega"),
    _a("session.pick_exact", "Entrégame 120…", effect="document", icon="check",
       keywords="entregar numero exacto elegir seleccion cuantas fotos por persona equipo momento justas"),
    _a("session.adelanto", "Adelanto: unas pocas fotos hoy…", effect="document", icon="send",
       keywords="adelanto avance sneak peek preview redes hoy mismo 24 fotos enlace cliente"),
    _a("session.process_all", "Procesar todo", effect="disk", icon="zap", keywords="automatico desatendido"),
    _a("session.setup", "¿Cómo editar esta sesión?", ("Ctrl+Shift+E",), kind="panel", icon="wand",
       keywords="panel tipo recorte retrato ojeras mejorar ia desenfoque bokeh lut color camara blanco negro "
                "descartes exportar perfil preconfiguracion"),
    # Ctrl+, pasó a Ajustes de PhootFlow (pantalla del Shell aprobada, propuesta B): este sigue en su botón,
    # en el menú Sesión y en Ctrl+K
    _a("session.settings", "Ajustes de la sesión", kind="panel", icon="sliders",
       keywords="configuracion grano exposicion calidad lightroom xmp zip nube"),
    _a("session.save", "Guardar el trabajo", ("Ctrl+S",), effect="disk", icon="save", keywords="guardar revision"),
    _a("session.open_output", "Abrir la carpeta de salida", effect="none", icon="open", keywords="editadas resultado"),
    _a("session.restore_zip", "Recuperar sesión desde el ZIP", effect="disk", icon="archive",
       keywords="originales raw descomprimir restaurar volver editar"),
    # La foto elegida
    _a("photo.keep", "Conservar la foto", ("P",), effect="document", keywords="aprobar elegida"),
    _a("photo.reject", "Descartar la foto", ("X",), effect="document", keywords="rechazar"),
    _a("photo.toggle_keep", "Conservar o descartar la foto", ("Space",), kind="toggle", effect="document",
       palette=False),
    _a("photo.fav", "Favorita (★)", ("F",), kind="toggle", effect="document", keywords="estrella destacada"),
    _a("photo.vectorize", "Convertir la foto en vector…", effect="disk", grant="ai.vectorization", icon="vector",
       keywords="vectorizar ilustracion svg silueta album recuerdo grafico dibujo"),
    # Look
    _a("look.bw", "Versión en blanco y negro (activar / desactivar)", kind="toggle", icon="bw", keywords="b/n byn bn"),
    _a("look.presets", "Presets para eventos…", kind="panel", icon="wand",
       keywords="estilo boda comunion fiesta discoteca deporte retrato color lightroom xmp cube favoritos"),
    _a("look.import_lut", "Importar LUT…", effect="disk", icon="lut", keywords="cube color"),
    _a("look.learn_style", "Aprender mi estilo…", effect="disk", icon="wand", keywords="preset aprender"),
    # Vista previa
    _a("view.split", "Antes / después", ("Y",), kind="toggle", keywords="comparar dividir"),
    _a("view.zoom_toggle", "Acercar al 100 % / encajar", ("Z",), keywords="zoom"),
    # Programa
    _a("app.check_update", "Buscar actualizaciones", effect="none", icon="refresh", keywords="actualizar version"),
]

# Herramientas de la IA (D-164, primer lote de A1): solo marcas de la foto y lo que se ve. Events no tiene Ctrl+Z:
# sus marcas se deshacen con la receta (events_actions.RecipeHistory) y por eso se preguntan (CONFIRM por el riesgo).
# Fuera: la sesión (analizar, exportar, guardar, ZIP: disco), sus ventanas, «Abrir la carpeta de salida» (otra
# aplicación), vectorizar (disco e IA), LUT y estilo (diálogos y disco), buscar actualizaciones (red) y «Conservar o
# descartar» (alterna: la IA dice cuál quiere).
AI_TOOLS = {
    "events.photo.keep": "Marca la foto elegida como conservada (se entrega).",
    "events.photo.reject": "Marca la foto elegida como descartada. No la borra ni la mueve.",
    "events.photo.fav": "Pone o quita la estrella de favorita a la foto elegida.",
    "events.look.bw": "Enciende o apaga la versión en blanco y negro de la sesión.",
    "events.view.split": "Muestra el antes y el después de la foto.",
    "events.view.zoom_toggle": "Acerca la foto al 100 % o la encaja en la ventana.",
}
ACTIONS = [replace(a, ai=True, ai_doc=AI_TOOLS[a.id]) if a.id in AI_TOOLS else a for a in ACTIONS]

register_all(ACTIONS)
