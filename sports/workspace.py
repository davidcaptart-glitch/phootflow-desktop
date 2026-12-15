"""Registro de SPORTS STUDIO como Specialized Workspace (sin Qt: la vista se importa al abrirlo)."""
import derechos as D
from sports.model import EXT
from workspaces.registry import DEVELOPMENT, Workspace, register

SPORTS = register(Workspace(
    id="sports",
    name="SPORTS STUDIO",
    icon="sport",
    tip="Fotografía deportiva: clubes, temporadas, equipos, deportistas con su consentimiento y partidos con sus "
        "sesiones de Events",
    grant=D.WS_SPORTS_ACCESS,
    product="WS-SPORTS",
    requires=("events",),
    view="sports.view:SportsView",
    keywords="deporte deportes futbol baloncesto balonmano voleibol partido jugador jugadora dorsal equipo club "
             "atleta carrera temporada plantilla liga torneo",
    file_ext=EXT,
    description="Fotografía deportiva sobre las sesiones de Events: un archivo por club con temporadas, equipos, "
                "deportistas (plantillas desde CSV/XLSX) y consentimientos, y los partidos con sus fotos.",
    category="photography",
    status=DEVELOPMENT,
    optional_envs=("studio", "graphics"),
    engines=("photo_workflow", "document_store", "scene_ai", "share_review"),
    spec="docs/sports_studio_auditoria.md",
    workflows=(("club", "Club, temporadas y equipos", "development"),
               ("athletes", "Deportistas, plantillas y consentimientos", "development"),
               ("events", "Partidos y sesiones de Events", "development"),
               ("classify", "Clasificar fotos (disciplina, dorsal, equipación)", "planned"),
               ("finder", "Buscar las fotos de un deportista", "planned"),
               ("galleries", "Galerías por partido, equipo y deportista", "planned"),
               ("sales", "Venta de fotos", "planned")),
))
