"""Registro de FOOD STUDIO (Comida) como espacio en desarrollo (D-360), sin Qt.

Sin alta comercial: su derecho está reservado y no existe en `derechos.GRANTS` (D-360 dice que irá con PF-PHO y con
Completo; darlo de alta es otra decisión). Mientras siga así lo abre solo quien tiene los siete entornos
(`registry.reserved`)."""
from food.model import EXT
from workspaces.registry import DEVELOPMENT, Workspace, register

FOOD = register(Workspace(
    id="food",
    name="FOOD STUDIO",
    icon="sun",
    tip="Fotos de platos para la carta, las redes y la web: limpiar el plato, luz, color, textura, fondo y recortes",
    grant="workspace.food.access",
    product="WS-FOOD",
    requires=("studio", "edits"),
    optional_envs=("graphics", "flow"),
    view="food.view:FoodView",
    keywords="comida gastronomia plato restaurante carta menu receta",
    file_ext=EXT,
    description="De una foto normal de un plato, seis propuestas con antes y después, cuánto aplicar, el plato limpio sin "
                "tocar la comida, el fondo tuyo u otro, un recorte para cada sitio y la entrega lista.",
    category="photography",
    status=DEVELOPMENT,
    engines=("photo_develop", "layers_retouch", "bokeh", "graphics_layout"),
    workflows=(("styling", "Limpiar el plato", DEVELOPMENT), ("texture", "Luz, color y textura", DEVELOPMENT),
               ("focus_light", "Fondo", DEVELOPMENT), ("crops", "Un recorte para cada sitio", DEVELOPMENT),
               ("delivery", "Entrega", DEVELOPMENT), ("menu", "La carta completa en FLOW", DEVELOPMENT)),
    integrations=(("graphics", "Plantillas de carta e historia", DEVELOPMENT),
                  ("flow", "La carta completa", DEVELOPMENT)),
    spec="docs/food_studio.md",
))
