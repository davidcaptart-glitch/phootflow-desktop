"""Registro de LIVE STUDIO (PhootFlow en directo) como espacio en desarrollo (D-346), sin Qt.

Sin alta comercial (D-212: aparte y en COMPLETE, precio y nombre por decidir): su derecho está reservado y no existe en
`derechos.GRANTS`. Mientras siga así lo abre solo quien tiene los siete entornos (`registry.reserved`)."""
from workspaces.registry import DEVELOPMENT, PLANNED, Workspace, register

LIVE_STUDIO = register(Workspace(
    id="live",
    name="LIVE STUDIO",
    icon="events",
    tip="En directo: las fotos se revelan solas según llegan, se enseñan en la sala y se entregan al cerrar",
    grant="workspace.live.access",
    product="WS-LIVE",
    requires=("events",),
    view="live.view:LiveView",
    keywords="en directo live evento boda camara tarjeta carpeta pantalla sala invitados qr",
    description="El evento en directo sobre Events: cada foto que llega a una carpeta o desde una tarjeta se revela sola; "
                "se revisa, se enseña en la pantalla del evento y, al cerrar, se entrega a tamaño completo.",
    category="photography",
    status=DEVELOPMENT,
    engines=("photo_workflow", "scene_ai", "photo_develop"),
    spec="docs/PHOOTFLOW_LIVE.md",
    workflows=(("folder", "Carpeta en directo", DEVELOPMENT), ("review", "Revisar", DEVELOPMENT),
               ("wall", "Pantalla del evento", DEVELOPMENT), ("close", "Cerrar y entregar", DEVELOPMENT),
               ("guests", "Galería de invitados con QR", DEVELOPMENT), ("receive", "Recibir de la cámara o del móvil", DEVELOPMENT),
               ("camera", "Cámara conectada", PLANNED)),
    config_schema={"which": {"type": "choice", "label": "Qué sale en la pantalla", "choices": ["kept", "fav", "all"],
                             "default": "kept"}},
))
