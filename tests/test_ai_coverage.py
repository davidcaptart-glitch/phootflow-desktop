"""La regla de D-380/D-381: **un módulo o un espacio no está acabado hasta que la IA puede usarlo.**

Cumple un sitio (los 10 módulos, LIBRARY y cada espacio funcional del catálogo) cuando:
1. tiene al menos `MIN_AI` acciones en el registro con `ai=True` que pasan `agent_gate.allowed` (con parámetros,
   resultado y deshacer por historial si cambian el documento: eso lo vigila `test_ai_tools_views`);
2. cada acción suya que no está abierta a la IA tiene un motivo: uno de los automáticos (`reason`: gesto o herramienta
   del ratón, vista, disco o fuera del equipo —siempre con el clic de la persona—, regla fija, o sin parámetros: actúa
   sobre lo elegido en la ventana y la IA tiene la suya con datos) o uno escrito en `EXEMPT`;
3. tiene un anfitrión sin ventana para los encargos (`ai_system.entry.TRIAL_MODULES`);
4. tiene al menos `MIN_EXAM` encargos en el examen fijo (`ai_system.exam`).

Enviar, publicar, compartir, borrar, fabricar y pagar nunca se abren a la IA: piden siempre la tarjeta de aprobación
(`approval.py`). Las caras, Personas, menores y fotos «no publicar» nunca salen a un proveedor.

`PENDING` = los que aún no cumplen, con la etapa del plan en que entran (`ia_todo_phootflow_plan.md`). **Solo puede
encoger**: un sitio que pasa a cumplir hace fallar la prueba hasta que se quita de la lista, y un espacio nuevo que entra
en desarrollo ya tiene que cumplir (o subir `MAX_PENDING` a la vista de todos, en la revisión).
"""
import tests._qt_env  # noqa: F401

import unittest

from actions import registry as R
from ai_system import agent_gate as GT
from ai_system import entry as EN
from ai_system import exam as X
from workspaces import registry as W

MIN_AI = 5
MIN_EXAM = 5
MODULES = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "forms", "sculpt", "render")

# Acciones con parámetros que no se abren a la IA, con su motivo. Vacío hoy: ninguna lo necesita.
EXEMPT: dict[str, str] = {}

PENDING = {
    "events": "E4 fotos: anfitrión sin ventana que propone (descartes, recorte, estilo) y examen",
    "studio": "E4 fotos: anfitrión sin ventana sobre una copia de los ajustes y examen",
    "edits": "E4 fotos: anfitrión sin ventana, herramientas del ratón como operaciones con datos y examen",
    "fashion": "E3: acciones con parámetros (prenda, color, arte en su sitio), anfitrión y examen",
    "forms": "E5 3D: operaciones con medidas, anfitrión y examen",
    "sculpt": "E5 3D: operaciones (inflar, tornear, traer), anfitrión y examen",
    "render": "E5 3D: escena, luz, cámara y material como operaciones, anfitrión y examen",
    "library": "E2: buscar, abrir y relacionar como consulta; confirmar, solo propuesto",
    "ws:brand": "E6 (grupo GRAPHICS + VECTOR)", "ws:dtf": "E6 (grupo GRAPHICS + VECTOR)",
    "ws:signage": "E6 (grupo GRAPHICS + VECTOR)", "ws:engraving": "E6 (grupo VECTOR)",
    "ws:illustration": "E6 (grupo VECTOR, el primero)", "ws:tattoo": "E1 → E6: diseño en VECTOR; piel y stencil",
    "ws:celebration": "E6 (grupo EVENTS)", "ws:sports": "E6 (grupo EVENTS)", "ws:live": "E6 (grupo EVENTS)",
    "ws:nightlife": "E4 → E6 (fotos)", "ws:portrait": "E4 → E6 (fotos; nada con caras a un proveedor)",
    "ws:product": "E4 → E6 (fotos)", "ws:real-estate": "E4 → E6 (fotos; los datos de la vivienda nunca se inventan)",
    "ws:food": "E4 → E6 (fotos; nunca se añade comida)",
    "ws:jewelry": "E5 → E6 (3D; fabricar, siempre con tu clic)", "ws:print3d": "E5 → E6 (3D; imprimir, con tu clic)",
}
MAX_PENDING = 24            # cuántos había el 24-12-2026 al crear la regla: no sube sin decirlo


def places() -> list[str]:
    W.load_builtin()
    return list(MODULES) + ["library"] + ["ws:" + w.id for w in W.all_workspaces()]


def actions_of(place: str) -> list:
    if place == "library":
        return [a for a in R.actions("shell") if a.id.startswith("library.")]
    return R.actions(place)


def reason(a) -> str:
    """Por qué una acción no está abierta a la IA, si es uno de los motivos de siempre; '' si no lo es."""
    if a.kind in ("tool", "gesture", "toggle", "navigate", "panel", "nudge"):
        return "gesto o herramienta del ratón (la IA tiene la operación con datos)"
    if a.effect in ("view", "disk", "external") or a.fixed_rules or a.never:
        return "vista, disco o fuera del equipo: siempre con el clic de la persona"
    if not a.params:
        return "sin parámetros: actúa sobre lo elegido en la ventana"
    return EXEMPT.get(a.id, "")


def problems(place: str) -> list[str]:
    acts = actions_of(place)
    out = []
    ai = [a for a in acts if a.ai and GT.allowed(a)]
    if len(ai) < MIN_AI:
        out.append(f"{len(ai)} acciones para la IA (al menos {MIN_AI})")
    loose = [a.id for a in acts if not a.ai and not reason(a)]
    if loose:
        out.append("sin ai y sin motivo: " + ", ".join(loose[:8]))
    if place not in EN.TRIAL_MODULES:
        out.append("sin anfitrión para los encargos (ai_system.entry.TRIAL_MODULES)")
    n = len(X.cases(place)) if place in X.MODULES else 0
    if n < MIN_EXAM:
        out.append(f"{n} encargos en el examen (al menos {MIN_EXAM})")
    return out


class Coverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        R.load_builtin()

    def test_every_place_complies_or_is_pending(self):
        for p in places():
            if p in PENDING:
                continue
            with self.subTest(place=p):
                self.assertEqual(problems(p), [], f"«{p}» no cumple la regla de la IA: o lo completas o va en PENDING "
                                                  "con su etapa (y eso se ve en la revisión)")

    def test_pending_only_shrinks(self):
        self.assertLessEqual(len(PENDING), MAX_PENDING, "PENDING solo puede encoger")
        known = set(places())
        for p in PENDING:
            with self.subTest(place=p):
                if p not in known:
                    continue                    # un espacio que ya no es funcional: no cuenta (sale solo al limpiar)
                self.assertTrue(problems(p), f"«{p}» ya cumple: quítalo de PENDING (y baja MAX_PENDING)")

    def test_the_three_that_comply_today(self):
        for p in ("graphics", "flow", "vector"):
            self.assertEqual(problems(p), [], p)

    def test_exempt_reasons_are_written(self):
        for aid, why in EXEMPT.items():
            self.assertTrue(R.get(aid) is not None and len(why) > 10, aid)

    def test_never_open_to_the_ai(self):
        for a in R.actions():
            if not a.ai:
                continue
            words = set(a.id.replace("_", ".").split("."))
            self.assertFalse(words & {"delete", "export", "share", "publish", "send", "pay", "print"}, a.id)


if __name__ == "__main__":
    unittest.main()
