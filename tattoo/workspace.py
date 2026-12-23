"""Registro de TATTOO STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo)."""
import derechos as D
from tattoo.model import EXT
from workspaces.registry import Workspace, register

TATTOO = register(Workspace(
    id="tattoo",
    name="TATTOO STUDIO",
    icon="pen",
    tip="Espacio para tatuadores: proyectos, diseños sobre Vector y Graphics, estilos de trabajo",
    grant=D.WS_TATTOO_ACCESS,
    product="WS-TATTOO",
    requires=("graphics", "vector"),
    view="tattoo.view:TattooView",
    keywords="tatuaje tattoo tatuador stencil plantilla flash diseno estilo fine line blackwork",
    file_ext=EXT,
    # catálogo de workspaces (docs/hoja_de_ruta/workspaces_registro.md): fases en docs/tattoo_studio_arquitectura.md
    description="Diseño de tatuajes, stencils, body mapping 2D/3D y composición sobre el cuerpo.",
    category="body_art",
    status="development",
    engines=("vector_geometry", "vector_drawing", "graphics_layout", "vectorize", "asset_management",
             "document_store", "export", "production", "warp", "viewer_3d"),
    features=("workspace.tattoo.stencil", "workspace.tattoo.body_mapping", "workspace.tattoo.composer",
              "workspace.tattoo.export"),
    workflows=(("projects", "Proyectos de cliente", "development"),
               ("designer", "Diseñar en Vector con el grosor del estilo", "development"),
               ("styles", "Estilos de trabajo", "development"),
               ("stencil", "Stencil", "development"),
               ("body_mapping", "Probar en 3D", "development"),
               ("composer", "Composición sobre el cuerpo", "planned"),
               ("flash", "Hojas de flash", "planned"),
               ("export", "Exportar y preflight de tatuaje", "planned")),
    integrations=(("vector", "Abre los diseños en la VectorView prestada", "development"),
                  ("flow_assets", "Diseños por referencia en la biblioteca", "development"),
                  ("ai_core", "Vectorizar referencias", "planned")),
    spec="docs/tattoo_studio_arquitectura.md",
    config_schema={"unidad": {"type": "choice", "label": "Unidad", "choices": ["mm", "cm", "in"], "default": "mm"},
                   "estilo": {"type": "str", "label": "Estilo por defecto", "default": "fine_line"}},
))
