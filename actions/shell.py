"""Acciones de la ventana (valen en todos los entornos). Las teclas las instala aún el Shell (`via="host"`)."""
from actions.registry import SHELL, Action, register_all

register_all([
    Action("shell.palette", SHELL, "Buscar una acción", keys=("Ctrl+K",), via="host", palette=False,
           keywords="buscar orden comando paleta"),
    Action("shell.open_folder", SHELL, "Abrir carpeta…", keys=("Ctrl+O",), via="host", palette=False,
           keywords="sesion elegir"),
    Action("shell.next_env", SHELL, "Siguiente entorno", kind="navigate", keys=("Ctrl+Tab",), via="host",
           palette=False, keywords="cambiar modulo"),
    # Tira «Historial ▴» (history_ui, maqueta C): la tecla la pone el Shell
    Action("shell.history.toggle", SHELL, "Historial: ver las acciones", kind="navigate", effect="view",
           keys=("Ctrl+Alt+Z",), via="host", icon="clock",
           keywords="historial deshacer volver acciones ramas alternativa hitos pasos"),
    Action("shell.history.milestone", SHELL, "Historial: marcar hito…", kind="navigate", effect="view", via="menu",
           icon="star", keywords="historial hito marcar version punto"),
    # El usuario arriba a la derecha (usuario_ui, D-448)
    Action("shell.user.menu", SHELL, "Tu usuario: licencia, nube y copias", kind="navigate", effect="view", via="menu",
           icon="person", keywords="usuario cuenta perfil licencia nube copias entrar salir sesion"),
])
