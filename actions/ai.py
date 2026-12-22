"""Acciones del modo de trabajo con la IA (env «shell», ids «shell.ai.*»): pasar a Manual, Híbrido o IA. Las enlaza
`ai_mode_ui.install`; salen en Ctrl+K y valen para las recetas de Academy. La tecla Ctrl+Alt+H (pasar al siguiente)
la pone el selector."""
from actions.registry import SHELL, Action, register_all
from ai_mode import MODES

register_all([Action("shell.ai.mode." + k, SHELL, "Modo de trabajo: " + n, kind="navigate", effect="view", via="menu",
                     icon="spark", keywords="ia inteligencia artificial asistente modo manual hibrido " + d.lower())
              for k, n, d in MODES]
             + [Action("shell.ai.assistant.demo", SHELL, "Asistente: probar los estados", kind="navigate", effect="view",
                       via="menu", icon="paw", keywords="asistente mascota pula dixi vally estados nube prueba demo")])
