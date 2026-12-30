"""La ficha de BROADCAST como espacio de trabajo del entorno Video, sin Qt. No está en `workspaces.registry._BUILTIN`: la da de alta su interruptor
(`broadcast.turn`), y apagado nadie la ve. Sin alta comercial: su derecho está reservado."""
from workspaces.registry import DEVELOPMENT, PLANNED, Workspace

BROADCAST = Workspace(
    id="broadcast",
    name="BROADCAST",
    icon="play",
    tip="Grabar en directo con tu webcam o con varias cámaras",
    grant="workspace.broadcast.access",
    product="WS-BROADCAST",
    requires=(),
    view="broadcast.space:BroadcastSpace",
    keywords="broadcast directo grabar webcam camara camaras plato multipantalla emitir streaming entrevista",
    description="Tu webcam sin más, o varias cámaras y micrófonos a la vez: cambia sola a quien habla, graba cada cámara aparte y lo lleva a Montar.",
    category="photography",
    status=DEVELOPMENT,
    spec="docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md",
    workflows=(("cast", "Broadcast", DEVELOPMENT), ("stream", "Emitir", PLANNED), ("devices", "Aparatos", PLANNED)),
)
