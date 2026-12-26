"""«Inicio» y «Últimos trabajos» (env «shell»): volver a la pantalla de inicio (D-462) y abrir el panel. La función la pone `recent_works_ui.install`; los últimos salen además en Ctrl+K."""
from actions.registry import SHELL, Action, register_all

register_all([
    Action("shell.home", SHELL, "Inicio", kind="navigate", effect="view", via="menu", icon="home",
           keywords="inicio casa principal bienvenida volver empezar pantalla diario tarjetas lista"),
    Action("shell.works.show", SHELL, "Últimos trabajos…", kind="navigate", effect="view", via="menu", icon="open",
           keywords="ultimos trabajos recientes continuar abrir buscar nombre fecha ayer semana mes"),
])
