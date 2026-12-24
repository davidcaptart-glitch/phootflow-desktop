"""Registro de CELEBRATION STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo)."""
import derechos as D
from celebration.model import EXT
from workspaces.registry import DEVELOPMENT, Workspace, register

CELEBRATION = register(Workspace(
    id="celebration",
    name="CELEBRATION STUDIO",
    icon="wedding",
    tip="Bodas, bautizos, comuniones y celebraciones: ficha del evento, cronología, personas y consentimientos",
    grant=D.WS_CELEBRATION_ACCESS,
    product="WS-CELEBRATION",
    requires=("events",),
    view="celebration.view:CelebrationView",
    keywords="boda bodas bautizo comunion cumpleanos quinceanera celebracion evento cronologia invitados "
             "familia novios fotos de grupo consentimiento",
    file_ext=EXT,
    description="Producción fotográfica de celebraciones: el evento como proyecto (ficha, cronología, personas, "
                "grupos y consentimientos) sobre las sesiones de Events, con su selección, su galería, su álbum y su entrega.",
    category="photography",
    status=DEVELOPMENT,
    optional_envs=("studio", "edits", "flow"),
    engines=("photo_workflow", "document_store", "share_review", "document_layout"),
    spec="docs/celebration_studio_arquitectura.md",
    # estado de cada flujo con el vocabulario del registro: los de la fase 1 existen («development»), el resto no
    workflows=(("event", "Ficha del evento", "development"), ("timeline", "Cronología y plan de fotos", "development"),
               ("people", "Personas, grupos y fotos de grupo", "development"),
               ("consent", "Consentimientos y privacidad", "development"),
               ("photos", "Fuentes de fotos (cámaras y fotógrafos)", "development"),
               ("curation", "Selección asistida e historia", "development"),
               ("album", "Álbum", "development"), ("gallery", "Galería para elegir", "development"),
               ("delivery", "Entrega", "development")),
))
