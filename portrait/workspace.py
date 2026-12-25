"""Registro de PORTRAIT STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo).

Sustituye su entrada planificada de `workspaces/catalog.py` (mismo id y código); lo que no se declara aquí
(esquema de configuración, propuesta de productos…) se toma de allí.
"""
import derechos as D
from portrait.model import EXT
from workspaces.registry import DEVELOPMENT, Workspace, register

PORTRAIT = register(Workspace(
    id="portrait",
    name="PORTRAIT STUDIO",
    icon="studio_photo",
    tip="Fotografía de retrato: sesiones con su cliente, lista de tomas, luz, referencias y fotos; selección, retoque, "
        "galería para el cliente y entrega",
    grant=D.WS_PORTRAIT_ACCESS,
    product="WS-PORTRAIT",
    requires=("studio", "edits"),
    view="portrait.view:PortraitView",
    keywords="retrato estudio corporativo headshot linkedin belleza beauty book modelo actor familia embarazo "
             "boudoir moda fine art exterior iluminacion rembrandt",
    file_ext=EXT,
    description="Sesiones de retrato completas sobre Studio y Edits: cliente, tipo de retrato, lista de tomas, "
                "vestuario, fondos, esquema de luz y referencias; las fotos son sesiones de Events enlazadas. "
                "Selección, retoque, luz, color y fondos, galería para que el cliente elija y entrega final.",
    category="photography",
    status=DEVELOPMENT,
    optional_envs=("events", "flow"),
    engines=("photo_workflow", "photo_develop", "layers_retouch", "ai_enhance", "bokeh", "asset_management",
             "document_store", "share_review", "export"),
    spec="docs/portrait_studio_arquitectura.md",
    # perfil de trabajo: tipo de retrato (portrait.profiles), nivel de retoque y tipo de sesión de Events
    config_schema={
        "tipo_retrato": {"type": "choice", "label": "Tipo de retrato", "default": "studio",
                         "choices": ["studio", "fashion", "corporate", "outdoor", "fine_art", "boudoir", "family",
                                     "actor_model", "maternity", "beauty"]},
        "retoque": {"type": "choice", "label": "Retoque", "choices": ["natural", "editorial", "beauty"],
                    "default": "natural"},
        "tipo_sesion": {"type": "choice", "label": "Tipo de sesión de Events", "choices": ["retrato", "exterior"],
                        "default": "retrato"},
    },
    default_profile={"tipo_retrato": "studio", "retoque": "natural", "tipo_sesion": "retrato"},
    workflows=(("sessions", "Sesiones y clientes", DEVELOPMENT), ("plan", "Lista de tomas, luz y referencias", DEVELOPMENT),
               ("photos", "Fotos (sesiones de Events)", DEVELOPMENT), ("selection", "Selección", DEVELOPMENT),
               ("retouch", "Retoque de retrato", DEVELOPMENT), ("light", "Luz, color y fondos", DEVELOPMENT),
               ("assistant", "Asistente", DEVELOPMENT), ("delivery", "Galerías y entrega", DEVELOPMENT)),
))
