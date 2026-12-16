"""Registro de SIGNAGE STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo).

Sustituye su entrada planificada de `workspaces/catalog.py` (mismo id y código); lo que aquí no se declara
(descripción, categoría, ajustes, productos propuestos) se toma de allí.
"""
import derechos as D
from signage.model import EXT
from workspaces.registry import DEVELOPMENT, PLANNED, Workspace, register

SIGNAGE = register(Workspace(
    id="signage",
    name="SIGNAGE STUDIO",
    icon="vehicle",
    tip="Rotulación de vehículos y señalética: proyectos, catálogo de vehículos, diseño sobre Graphics y Vector",
    grant=D.WS_SIGNAGE_ACCESS,
    product="WS-SIGNAGE",
    requires=("graphics", "vector"),
    view="signage.view:SignageView",
    keywords="rotulo rotulacion vinilo vehiculo wrap furgoneta coche camion flota lona valla escaparate corte "
             "gran formato signage",
    file_ext=EXT,
    status=DEVELOPMENT,
    optional_envs=("flow",),
    engines=("graphics_layout", "vector_geometry", "vectorize", "document_layout", "asset_management",
             "document_store", "production", "export", "viewer_3d", "material", "warp", "model_3d_import"),
    workflows=(("vehicle_wrap", "Rotulación de vehículos", DEVELOPMENT),
               ("storefront", "Escaparates y cristaleras", PLANNED),
               ("signage", "Rótulos y señalética", PLANNED),
               ("large_format", "Gran formato", PLANNED)),
    integrations=(("graphics", "Láminas por cara editadas con Graphics (fase 2b)", PLANNED),
                  ("vector", "Logotipos y vinilo de corte en Vector", PLANNED),
                  ("production", "Panelado, preflight y exportación (fase 7)", PLANNED),
                  ("academy", "Tutoriales del workspace", DEVELOPMENT)),
    spec="docs/signage_studio_arquitectura.md",
))
