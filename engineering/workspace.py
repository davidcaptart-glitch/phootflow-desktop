"""La ficha de ENGINEERING como espacio en desarrollo (D-542), sin Qt. La da de alta el interruptor de CINEMATICS (`cinematics_shell`); sin alta comercial.

No lleva `file_ext`: sus proyectos son `.pfcinema`, como los de CINEMATICS, y `cinematics.home` dice de cuál de los dos es cada uno."""
from workspaces.registry import DEVELOPMENT, PLANNED, Workspace

ENGINEERING = Workspace(
    id="engineering",
    name="ENGINEERING",
    icon="gear",
    tip="Probar un diseño 3D antes de fabricarlo: cómo se mueve, dónde choca y cuánto hueco queda",
    grant="workspace.engineering.access",
    product="WS-ENGINEERING",
    requires=(),
    view="engineering.space:EngineeringSpace",
    keywords="engineering ingenieria mechanics mecanismo motor choques uniones resistencia calor aire fluidos aerodinamica calculo",
    extra={"shares": ".pfcinema", "store": "cinematics.store"},
    description="Lo que se calcula de un ensamblaje de FORMS: su movimiento, sus choques y sus distancias. Orientativo: no certifica nada.",
    category="design_production",
    status=DEVELOPMENT,
    engines=("document_store",),
    spec="docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md",
    workflows=(("mech", "Mechanics", DEVELOPMENT), ("strength", "Resistencia", DEVELOPMENT), ("heat", "Calor", PLANNED), ("flow", "Aire y fluidos", PLANNED),
               ("report", "Informe", DEVELOPMENT)),
)
