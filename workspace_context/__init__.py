"""WORKSPACE CONTEXT ENGINE: qué espacio de trabajo encaja con una carpeta o un proyecto (sin Qt).

Diseño y fases en docs/workspace_context_arquitectura.md. Fase 1 (hecha): `targets`, los destinos que se pueden
recomendar (entornos, Specialized Workspaces del registro y tipos de sesión de Events) con sus señales y lo que
la licencia deja abrir. No se importa nada aquí para que `workspaces.registry` pueda usar `model` sin ciclos.
"""
