"""La ficha de PODCAST como espacio de trabajo del entorno Video, sin Qt. No está en `workspaces.registry._BUILTIN`: la da de alta su interruptor
(`podcast.turn`), y apagado nadie la ve. Sin alta comercial: su derecho está reservado."""
from workspaces.registry import DEVELOPMENT, Workspace

PODCAST = Workspace(
    id="podcast",
    name="PODCAST",
    icon="play",
    tip="Montar una charla con varias cámaras y micrófonos",
    grant="workspace.podcast.access",
    product="WS-PODCAST",
    requires=(),
    view="podcast.space:PodcastSpace",
    keywords="podcast charla entrevista tertulia camaras microfonos voces silencios planos episodio",
    file_ext=".pfpodcast",
    description="Una charla con varias cámaras y micrófonos: las pone a la vez, propone a quién se ve, quita los silencios largos y la lleva a Montar.",
    category="photography",
    status=DEVELOPMENT,
    engines=("document_store",),
    spec="docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md",
    workflows=(("podcast", "Podcast", DEVELOPMENT),),
)
