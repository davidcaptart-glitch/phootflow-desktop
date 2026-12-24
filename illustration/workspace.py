"""Registro de ILLUSTRATION STUDIO como espacio en desarrollo (D-357), sin Qt.

Sin alta comercial: su derecho está reservado y no existe en `derechos.GRANTS`. Mientras siga así lo abre solo quien tiene los
siete entornos (`registry.reserved`)."""
from illustration.model import EXT
from workspaces.registry import DEVELOPMENT, PLANNED, Workspace, register

ILLUSTRATION = register(Workspace(
    id="illustration",
    name="ILLUSTRATION STUDIO",
    icon="pencil",
    tip="Personajes por piezas y dibujo a mano: medidas, posturas, cara, manos, pinceles y la hoja del personaje",
    grant="workspace.illustration.access",
    product="WS-ILLUSTRATION",
    requires=("vector",),
    optional_envs=("graphics", "flow", "fashion"),
    view="illustration.view:IllustrationView",
    keywords="ilustracion dibujo pintura personaje concept art comic boceto muñeco postura",
    file_ext=EXT,
    description="Empieza con un personaje por piezas o con la hoja en blanco, cambia medidas, postura, cara y manos con una "
                "guía que nunca sale en la imagen, píntalo por capas y saca la hoja del personaje.",
    category="illustration",
    status=DEVELOPMENT,
    engines=("vector_geometry", "vector_drawing", "layers_retouch", "asset_management", "document_store", "export"),
    workflows=(("character", "Personajes por piezas", DEVELOPMENT), ("poses", "Medidas y posturas", DEVELOPMENT),
               ("painting", "Pintar por capas", DEVELOPMENT), ("sheet", "Hoja del personaje", DEVELOPMENT),
               ("comic", "Viñetas de cómic", PLANNED)),
    integrations=(("vector", "El mismo lienzo de Vector", DEVELOPMENT), ("graphics", "Colocarlo enlazado en un diseño", DEVELOPMENT),
                  ("flow", "Colocarlo en un documento", DEVELOPMENT), ("fashion", "Ponerlo en una prenda", DEVELOPMENT)),
    spec="docs/illustration_studio_arquitectura.md",
))
