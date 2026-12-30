"""La ficha de CINEMATICS como espacio en desarrollo (D-542), sin Qt. No está en `workspaces.registry._BUILTIN`: la da de alta su interruptor
(`cinematics_shell`), y apagado nadie la ve. Sin alta comercial: su derecho está reservado.

`requires` va vacío porque el registro solo admite módulos con derecho propio y RENDER es gratuito; que lo necesita se ve en su barra (`shell_frame.SPACE_BAR`)."""
from workspaces.registry import DEVELOPMENT, PLANNED, Workspace

CINEMATICS = Workspace(
    id="cinematics",
    name="CINEMATICS",
    icon="play",
    tip="Rodar tus piezas, figuras y escenas 3D: cámara, planos, luces y movimiento",
    grant="workspace.cinematics.access",
    product="WS-CINEMATICS",
    requires=(),
    optional_envs=("fashion",),
    view="cinematics.space:SceneSpace",
    keywords="cinematics rodar camara plano pelicula animar animacion 3d video escena personaje simular",
    file_ext=".pfcinema",
    extra={"owner": "cinematics.home:space_of"},
    description="Las escenas, piezas, figuras y prendas 3D, en movimiento y grabadas: cámara, planos, luces y vídeo. Es lo que se ve; lo que se calcula está en ENGINEERING.",
    category="spatial",
    status=DEVELOPMENT,
    engines=("document_store",),
    spec="docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md",
    workflows=(("cinema", "Cinema", DEVELOPMENT), ("animate", "Animate", DEVELOPMENT), ("faces", "Caras", PLANNED), ("simulate", "Simulate", PLANNED)),
)
