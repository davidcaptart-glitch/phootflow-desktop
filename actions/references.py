"""Acciones de las referencias de apoyo (env «shell», ids «references.*»): el panel de Referencias del módulo que
está a la vista. Las funciones las pone `references_actions.attach()` (la llama el primer `ReferencesPanel`); salen
en Ctrl+K y valen para las recetas de Academy. Las teclas (Ctrl+Mayús+R, Ctrl+V) las pone el propio panel."""
from actions.registry import SHELL, Action, register_all


def _a(aid, name, kind="command", effect="view", **kw):
    return Action("references." + aid, SHELL, name, kind=kind, effect=effect, via="menu", icon="image", **kw)


register_all([
    _a("open", "Referencias: ver el panel", kind="navigate", keywords="referencias moodboard inspiracion apoyo"),
    _a("add_file", "Referencias: añadir un archivo… (Ctrl+Mayús+R)", effect="disk",
       keywords="referencias imagen enlazar inspiracion"),
    _a("paste", "Referencias: pegar una imagen", effect="disk", keywords="referencias portapapeles captura"),
    _a("from_url", "Referencias: desde una URL…", effect="disk", keywords="referencias web descargar internet"),
    _a("from_others", "Referencias: de otros proyectos…", effect="disk",
       keywords="referencias library mis referencias buscar reutilizar"),
    _a("note", "Referencias: nueva nota", effect="disk", keywords="referencias texto apunte"),
    _a("color", "Referencias: nuevo color", effect="disk", keywords="referencias muestra paleta"),
    _a("view_list", "Referencias: ver en lista", keywords="referencias lista"),
    _a("view_board", "Referencias: ver como tablero", keywords="referencias tablero moodboard libre"),
    _a("float", "Referencias: ventana flotante", keywords="referencias siempre encima flotante"),
    _a("calco", "Referencias: poner la elegida como calco", keywords="referencias calco debajo dibujar encima"),
    _a("similar", "Referencias: parecidas a la elegida", keywords="referencias parecidas similares ia"),
])
