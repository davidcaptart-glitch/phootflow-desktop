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
))
