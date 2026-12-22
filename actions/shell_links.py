"""Acciones de enlace entre módulos (env «shell»): abrir lo que tienes a la vista en otro módulo, llevarlo con ida y
vuelta y volver. Las funciones las pone `shell_open_actions.attach(shell)` sobre `Shell.open_in` (shell_open);
salen en Ctrl+K y valen para que las recetas de Academy encadenen módulos (docs/hoja_de_ruta/enlace_modulos.md P7).
Sin teclas: van en menús (`via="menu"`)."""
from actions.registry import SHELL, Action, register_all

# destino → nombre como lo ve el usuario (los módulos en mayúsculas, como en el carril)
ENVS = (("events", "EVENTS"), ("studio", "STUDIO"), ("edits", "EDITS"), ("graphics", "GRAPHICS"),
        ("vector", "VECTOR"), ("flow", "FLOW"), ("fashion", "FASHION"), ("render", "RENDER"), ("forms", "FORMS"),
        ("sculpt", "SCULPT"))
SEND = ENVS + (("library", "Library"),)


def _a(aid, name, kind="navigate", effect="view", **kw):
    return Action("shell." + aid, SHELL, name, kind=kind, effect=effect, via="menu", **kw)


register_all(
    [_a(f"open_in.{k}", f"Abrir lo que tienes a la vista en {n}",
        keywords=f"abrir en {k} llevar pasar enviar modulo documento foto") for k, n in ENVS]
    + [_a(f"send.{k}", f"Llevar a {n} y volver después",
          keywords=f"enviar {k} ida y vuelta retocar editar seguir volver") for k, n in SEND]
    + [_a("back", "Volver a donde estabas (ida y vuelta)", keywords="volver regresar atras terminar ida vuelta")]
    + [_a("share", "Compartir lo que tienes a la vista…", kind="command", effect="disk",
          keywords="compartir enlace drive cliente enviar revisar marca caducidad")]
)
