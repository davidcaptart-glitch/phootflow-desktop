"""Registro de ENGRAVING STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo).

Sustituye su entrada planificada de `workspaces.catalog` (mismo id y código); lo que no declara aquí (motores,
integraciones, esquema de configuración, productos propuestos) lo conserva de allí.
"""
import derechos as D
from engraving.model import EXT
from workspaces.registry import DEVELOPMENT, PLANNED, Workspace, register

ENGRAVING = register(Workspace(
    id="engraving",
    name="ENGRAVING STUDIO",
    icon="zap",
    tip="Grabado y marcaje láser: piezas a tamaño real, diseño en Vector y salida para la máquina",
    grant=D.WS_ENGRAVING_ACCESS,
    product="WS-ENGRAVING",
    requires=("vector",),
    optional_envs=("graphics",),
    view="engraving.view:EngravingView",
    keywords="grabado grabar laser láser marcado marcaje diodo grbl lightburn placa llavero vaso termo madera "
             "metacrilato cuero",
    file_ext=EXT,
    status=DEVELOPMENT,
    workflows=(("designer", "Designer a tamaño real con plantillas de pieza", DEVELOPMENT),
               ("photo_engrave", "Grabado de foto (tramado)", DEVELOPMENT),
               ("material_profiles", "Materiales, operaciones y rejilla de prueba", DEVELOPMENT),
               ("laser", "Vista previa, recorrido y revisión", DEVELOPMENT),
               ("output", "Archivo para láser GRBL y SVG en mm", DEVELOPMENT),
               ("usb", "Enviarlo por USB", PLANNED),
               ("view3d", "Vista 3D", PLANNED),
               ("nesting", "Varias piezas a la vez", PLANNED)),
))
