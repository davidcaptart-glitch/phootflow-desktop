"""Registro de DTF PRODUCTION como Specialized Workspace (sin Qt: la vista se importa al abrirlo)."""
import derechos as D
from dtf.model import EXT
from workspaces.registry import Workspace, register

DTF = register(Workspace(
    id="dtf",
    name="DTF PRODUCTION",
    icon="layers",
    tip="Preparar diseños y planchas para impresión DTF: trabajos, tamaños reales, tinta blanca y producción",
    grant=D.WS_DTF_ACCESS,
    product="WS-DTF",
    requires=("graphics", "vector"),
    view="dtf.view:DtfView",
    keywords="dtf direct to film transfer plancha gang sheet camiseta estampado impresion tinta blanca rip film",
    file_ext=EXT,
    # catálogo de workspaces: lo que no se declara aquí se hereda de su entrada en workspaces/catalog.py
    description="Preparación de diseños y planchas para impresión DTF: trabajos, tamaños reales, tinta blanca, "
                "montaje optimizado, preflight y exportación para el RIP.",
    category="design_production",
    status="development",
    optional_envs=("fashion",),
    workflows=(("jobs", "Trabajos y panel de producción", "development"),
               ("prepare_image", "Preparar imagen (tamaño real, ppp, fondo, transparencias)", "development"),
               ("white_ink", "Máscara de tinta blanca", "development"),
               ("gang_sheet", "Planchas", "development"),
               ("cut", "Corte y vector", "planned"),
               ("preflight", "Preflight DTF", "planned"),
               ("export", "Exportar para el RIP", "planned")),
    integrations=(("flow_assets", "Diseños por referencia en la biblioteca", "development"),
                  ("production", "Perfiles de producción", "development"),
                  ("fashion", "«Enviar a DTF» de las zonas de impresión", "planned")),
    spec="docs/dtf_production_auditoria.md",
))
