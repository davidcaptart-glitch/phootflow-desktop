"""Acciones de Ajustes de PhootFlow (env «shell», ids «shell.settings.*»): abrir la pantalla o una sección. Las enlaza
`shell_wiring._install_settings`; salen en Ctrl+K y valen para las recetas de Academy (`settings_link.open_settings`)."""
from actions.registry import SHELL, Action, register_all

SECTIONS = (("general", "General", "inicio bienvenida nombre autoguardado idioma apariencia version"),
            ("input", "Entrada y tableta", "raton lapiz tactil presion wacom"),
            ("storage", "Almacenamiento y nube", "drive onedrive dropbox carpeta sincronizada historial espacio"),
            ("share", "Compartir y protección", "enlaces caducidad marca de agua galeria revision"),
            ("privacy", "Privacidad", "caras personas biometria errores"),
            ("ai", "IA y modelos", "descargar modelos onnx modo manual hibrido"),
            ("assistant", "Asistente", "mascota pula dixi vally sugerencias proactivo tono animacion sonido"),
            ("perf", "Rendimiento", "hilos fotos a la vez calidad jpg memoria gráfica tarjeta"),
            ("forms", "Forms", "roscas rosca helice simplificada detallada halo 3d pieza"),
            ("account", "Cuenta y licencia", "licencia clave equipo"),
            ("modules", "Módulos y espacios", "espacios perfiles reglas memoria"),
            ("keys", "Atajos de teclado", "teclas atajos combinaciones"))

register_all([Action("shell.settings.open", SHELL, "Ajustes de PhootFlow", kind="navigate", effect="view", via="menu",
                     icon="sliders", keywords="ajustes preferencias configuracion opciones")]
             + [Action("shell.settings." + k, SHELL, "Ajustes: " + t, kind="navigate", effect="view", via="menu",
                       icon="sliders", keywords="ajustes preferencias " + w) for k, t, w in SECTIONS])

register_all([Action("shell.modules.open", SHELL, "¿Qué hace cada módulo?", kind="navigate", effect="view", via="menu",
                     icon="info", keywords="modulos ayuda para que sirve cual necesito diferencia studio edits vector "
                                           "graphics que es")])

register_all([Action("shell.links.open", SHELL, "Enlaces compartidos", kind="navigate", effect="view", via="menu",
                     icon="cloud", keywords="compartir enlaces drive galeria revision entrega caducidad marca")])

register_all([Action("shell.tablet.open", SHELL, "Tablet: pantalla y lápiz", kind="navigate", effect="view", via="menu",
                     icon="tablet", keywords="tablet tableta android lapiz pantalla clonar duplicar cable wifi codigo qr")])
