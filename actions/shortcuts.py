"""Los atajos de la persona (env «shell»): guardar la pantalla y ver la lista. Las funciones las pone `shell_shortcuts_ui.install`; cada atajo
sale además en Ctrl+K con su nombre."""
from actions.registry import SHELL, Action, register_all

register_all([
    Action("shell.shortcuts.save", SHELL, "Guardar esta pantalla como atajo…", kind="command", effect="disk", via="menu", icon="star",
           keywords="atajo inicio boton propio acceso directo preparar pantalla nuevo"),
    Action("shell.shortcuts.show", SHELL, "Ver mis atajos", kind="navigate", effect="view", via="menu", icon="star",
           keywords="atajos lista ordenar cambiar quitar inicio"),
])
