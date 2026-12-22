"""Ruta de módulos de una sesión y «Seguir en ›» (P5 de docs/hoja_de_ruta/enlace_modulos.md). Sin Qt.

La ruta no se guarda aparte: sale de `<carpeta>/.phootflow/contexto.json` (`workspace_context.project`, que ya anota
cada destino con `note_use`), ordenada por la primera vez que se usó cada módulo. Las claves son las de
`shell_bars.SessionTabs` («events», «studio»…, «ws:<id>»). La interfaz (la cinta y su menú) es de la sesión de
diseño: aquí solo la lógica.
"""
from __future__ import annotations

from workspace_context import project as PC

# Siguientes pasos habituales desde cada módulo, del más habitual al menos.
NEXT: dict[str, tuple[str, ...]] = {
    "events": ("studio", "edits", "flow", "library"),
    "studio": ("edits", "flow", "vector", "events"),
    "edits": ("flow", "graphics", "vector", "studio"),
    "graphics": ("flow", "fashion", "vector", "library"),
    "vector": ("graphics", "fashion", "flow", "forms", "sculpt", "ws:dtf"),
    "flow": ("library", "graphics", "studio"),
    "fashion": ("ws:dtf", "render", "graphics", "flow"),
    "render": ("graphics", "edits", "flow", "library"),
    "forms": ("vector", "library"),
    "sculpt": ("render", "vector", "library"),
    "library": ("studio", "flow", "graphics"),
}
WORKSPACE_NEXT = ("flow", "library")       # desde un espacio sin entrada propia


def key_of(target: str) -> str:
    """Clave de pestaña de un destino de `contexto.json`: «env:studio» → «studio», «events:boda» → «events»,
    «ws:dtf» se queda igual. '' si no se reconoce."""
    if not isinstance(target, str) or ":" not in target:
        return ""
    kind, _, rest = target.partition(":")
    if kind == "env":
        return rest
    if kind == "events":
        return "events"
    if kind == "ws" and rest:
        return target
    return ""


def route(folder: str) -> list[str]:
    """Módulos en que se ha trabajado con la carpeta, en el orden en que se usaron por primera vez (sin repetir).
    Sirve para rellenar `SessionTabs.order` al abrir la sesión."""
    if not folder:
        return []
    try:
        used = PC.load(folder)["used"]
    except Exception:  # noqa: BLE001  (carpeta perdida o de solo lectura: sin ruta)
        return []
    out: list[str] = []
    for u in sorted((u for u in used if isinstance(u, dict)), key=lambda u: str(u.get("first") or "")):
        k = key_of(u.get("target", ""))
        if k and k not in out:
            out.append(k)
    return out


def next_steps(current: str, done=(), allowed=None, limit: int = 3) -> list[str]:
    """Lo que ofrecer en «Seguir en ›» desde `current`: la tabla `NEXT`, primero lo que aún no está en la ruta
    `done` y después lo ya usado, sin el propio módulo. `allowed(clave) -> bool` quita lo que la licencia no abre."""
    table = NEXT.get(current) or (WORKSPACE_NEXT if current.startswith("ws:") else ())
    cand = [k for k in table if k != current and (allowed is None or allowed(k))]
    done = set(done or ())
    return ([k for k in cand if k not in done] + [k for k in cand if k in done])[:max(0, limit)]
