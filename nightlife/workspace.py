"""Registro de NIGHTLIFE STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo)."""
import derechos as D
from nightlife.model import EXT
from workspaces.registry import DEVELOPMENT, Workspace, register

NIGHTLIFE = register(Workspace(
    id="nightlife",
    name="NIGHTLIFE STUDIO",
    icon="party",
    tip="Fotografía nocturna: discotecas, conciertos y festivales, con sus sesiones de Events, artistas y horarios",
    grant=D.WS_NIGHTLIFE_ACCESS,
    product="WS-NIGHTLIFE",
    requires=("events", "studio", "edits"),
    view="nightlife.view:NightlifeView",
    keywords="noche nightlife discoteca club concierto festival rave dj fiesta afterparty flash grano neon escenario",
    file_ext=EXT,
    description="Producción de fotografía nocturna: el evento (sala, promotor, artistas y horario) como proyecto que "
                "reúne las sesiones de Events de cada fotógrafo/a y, en fases siguientes, looks nocturnos sobre Studio "
                "y galerías y entregas para salas, promotores y artistas.",
    category="photography",
    status=DEVELOPMENT,
    optional_envs=("flow", "graphics"),
    engines=("photo_workflow", "scene_ai", "photo_develop", "ai_enhance", "document_store"),
    spec="docs/nightlife_studio_arquitectura.md",
    # los de la fase N1 existen («development»); el resto, según docs/nightlife_studio_arquitectura.md
    workflows=(("event", "Ficha del evento, artistas y horario", "development"),
               ("sessions", "Sesiones de Events: enlazar e importar por copia", "development"),
               ("look", "Look nocturno", "planned"),
               ("cull", "Descarte nocturno: conserva flash, arrastre y oscuridad", "development"),
               ("gallery", "Galerías para sala, promotor y artistas", "development"),
               ("delivery", "Entregas por destinatario", "development"),
               ("privacy", "Retirar a una persona y registro", "development"),
               ("presets", "Presets", "planned")),
))
