"""Registro de BRAND STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo).

Sustituye su entrada planificada de `workspaces/catalog.py` (mismo id y código); lo que aquí no se declara
(descripción, categoría, ajustes, productos propuestos) se toma de allí.
"""
import derechos as D
from brand_core.model import EXT
from workspaces.registry import DEVELOPMENT, PLANNED, Workspace, register

BRAND = register(Workspace(
    id="brand",
    name="BRAND STUDIO",
    icon="palette",
    tip="Identidad de marca: colores, tipografía, logotipos y sus variantes, recursos; la misma marca en todo",
    grant=D.WS_BRAND_ACCESS,
    product="WS-BRAND",
    requires=("graphics", "vector"),
    view="brand_studio.view:BrandStudioView",
    keywords="marca logo logotipo identidad manual guia branding paleta tipografia corporativa brand",
    file_ext=EXT,
    status=DEVELOPMENT,
    optional_envs=("flow",),
    engines=("brand", "graphics_layout", "vector_geometry", "document_layout", "asset_management",
             "document_store", "export"),
    workflows=(("identity", "Identidad y voz de la marca", DEVELOPMENT),
               ("logo_system", "Sistema de logotipos y variantes (diseño en Vector)", DEVELOPMENT),
               ("color_type", "Sistema de color y tipografía", DEVELOPMENT),
               ("brand_assets", "Recursos de marca", DEVELOPMENT),
               ("guidelines", "Manual de marca", DEVELOPMENT),
               ("applications", "Aplicaciones de marca", DEVELOPMENT),
               ("mockups", "Mockups", DEVELOPMENT),
               ("consistency", "Coherencia de marca", DEVELOPMENT),
               ("portal", "Portal de marca", DEVELOPMENT)),
    integrations=(("graphics", "Panel «Marca» común en Graphics (D-325)", DEVELOPMENT),
                  ("flow", "Panel «Marca» común en Flow y aviso de marca cambiada", DEVELOPMENT),
                  ("vector", "Logotipos editados en Vector", DEVELOPMENT),
                  ("production", "Comprobar la marca al revisar para imprenta", PLANNED),
                  ("academy", "Tutoriales de branding", PLANNED)),
    spec="docs/brand_studio_arquitectura.md",
))
