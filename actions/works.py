"""«Últimos trabajos» (env «shell»): abrir el panel. La función la pone `recent_works_ui.install`; los últimos salen además en Ctrl+K."""
from actions.registry import SHELL, Action, register_all

register_all([
    Action("shell.works.show", SHELL, "Últimos trabajos…", kind="navigate", effect="view", via="menu", icon="open",
           keywords="ultimos trabajos recientes continuar abrir buscar nombre fecha ayer semana mes"),
])
