"""Acciones de la ventana (valen en todos los entornos). Las teclas las instala aún el Shell (`via="host"`)."""
from actions.registry import SHELL, Action, register_all

register_all([
    Action("shell.palette", SHELL, "Buscar una acción", keys=("Ctrl+K",), via="host", palette=False,
           keywords="buscar orden comando paleta"),
    Action("shell.open_folder", SHELL, "Abrir carpeta…", keys=("Ctrl+O",), via="host", palette=False,
           keywords="sesion elegir"),
    Action("shell.next_env", SHELL, "Siguiente entorno", kind="navigate", keys=("Ctrl+Tab",), via="host",
           palette=False, keywords="cambiar modulo"),
])
