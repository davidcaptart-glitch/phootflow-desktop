"""ENGINEERING como espacio de trabajo (D-542): su inicio, Mechanics y lo que vendrá (resistencia, calor, aire y fluidos). Comparte proyecto con CINEMATICS."""
from __future__ import annotations

from cinematics.space import SceneSpace


class EngineeringSpace(SceneSpace):
    ID, KEY, PAGE, ICON = "engineering", "mech", "Mechanics", "gear"
    HOME, NEW = "Tus proyectos", "Proyecto nuevo"
    ABOUT = "Prueba tus diseños 3D antes de fabricarlos: cómo se mueven, dónde chocan y cuánto hueco queda."
    EMPTY = "Aún no hay ninguno. Empieza uno y trae un ensamblaje de Forms con sus uniones."
    FOOT = "Todo es orientativo: ayuda a decidir, no certifica nada ni sustituye a quien firma el proyecto."
    SOON = (("strength", "Resistencia", "Dónde sufre una pieza con carga y cuánto se dobla."),
            ("heat", "Calor", "Por dónde pasa el calor y hasta dónde llega."),
            ("flow", "Aire y fluidos", "Cómo rodea el aire una pieza y cuánto la frena."))

    def scene_view(self, cfg: str):
        from engineering.view import MechanicsView
        return MechanicsView(cfg)
