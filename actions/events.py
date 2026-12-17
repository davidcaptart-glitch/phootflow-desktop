"""Acciones de Events. Las funciones las pone `events_actions.handlers(main)`; la ventana las enlaza e instala sus
teclas con `events_actions.attach(main)` (Ctrl+K del Shell, recetas de Academy, «Hazlo por mí»).

Las teclas son las que tenía `Main` escritas a mano con QShortcut (`via="shortcut"`: las instala
`AB.install_shortcuts`). Las de solo Ctrl+K no tienen teclas. Lo que también vale fuera de Events (abrir carpeta,
licencia, Academy, «Recortar en Studio») sigue en el Ctrl+K del Shell.
"""
from actions.registry import Action, register_all

E = "events"


def _a(aid, name, keys=(), **kw):
    return Action("events." + aid, E, name, keys=tuple(keys), **kw)


ACTIONS = [
    # Sesión
    _a("session.analyze", "Analizar la sesión", effect="disk", icon="scan", keywords="analisis empezar"),
    _a("session.review", "Revisar una a una", icon="review", keywords="revision aprobar rechazar seguir"),
    _a("session.export", "Exportar", effect="disk", icon="export", keywords="guardar jpg editar entrega"),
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
    _a("look.import_lut", "Importar LUT…", effect="disk", icon="lut", keywords="cube color"),
    _a("look.learn_style", "Aprender mi estilo…", effect="disk", icon="wand", keywords="preset aprender"),
    # Vista previa
    _a("view.split", "Antes / después", ("Y",), kind="toggle", keywords="comparar dividir"),
    _a("view.zoom_toggle", "Acercar al 100 % / encajar", ("Z",), keywords="zoom"),
    # Programa
    _a("app.check_update", "Buscar actualizaciones", effect="none", icon="refresh", keywords="actualizar version"),
]

register_all(ACTIONS)
