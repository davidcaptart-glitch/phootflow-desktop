"""Acciones de LIBRARY (en todos los entornos: env «shell», ids «library.*»). Las funciones las pone
`library_actions.attach(shell)`; salen en Ctrl+K del Shell y valen para las recetas de Academy."""
from actions.registry import SHELL, Action, register_all


def _a(aid, name, kind="command", effect="view", **kw):
    return Action("library." + aid, SHELL, name, kind=kind, effect=effect, via="menu", icon="library", **kw)


register_all([
    _a("open", "Library: abrir", kind="navigate", keywords="biblioteca catalogo archivos clientes marcas clubes"),
    _a("explore", "Library: buscar en todos los archivos", kind="navigate",
       keywords="biblioteca explorar filtrar encontrar"),
    _a("pending", "Library: lo que está por decidir", kind="navigate",
       keywords="biblioteca sugerencias relaciones revisar confirmar"),
    _a("add_folder", "Library: añadir una carpeta…", effect="disk",
       keywords="biblioteca importar indexar sesion fotos"),
    _a("add_files", "Library: añadir archivos…", effect="disk", keywords="biblioteca importar sueltos"),
    _a("scan", "Escanear un objeto con el móvil…", effect="disk", keywords="biblioteca escaneo 3d fotos modelo taza qr telefono"),
    _a("new_entity", "Library: nueva entidad…", effect="disk",
       keywords="biblioteca cliente empresa persona campaña proveedor crear"),
    _a("duplicates", "Library: buscar archivos repetidos", keywords="biblioteca duplicados copias iguales"),
    _a("refresh", "Library: volver a leer los módulos", keywords="biblioteca actualizar poner al dia sesiones"),
    _a("suggest", "Library: proponer por carpeta, fecha y escena", effect="disk",
       keywords="biblioteca sugerencias relaciones agrupar cliente club misma carpeta mismo dia"),
])
