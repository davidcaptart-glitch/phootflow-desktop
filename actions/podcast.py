"""Acciones de PODCAST. Las comunes son las de VIDEO con su nombre; las registra `actions.registry.optional`, solo con su interruptor (`podcast.turn`). Las funciones
las pone `podcast_actions.attach(view)`."""
from dataclasses import replace

from actions import video as V
from actions.registry import Action

E, SPACE = "podcast", "ws:podcast"
SAME = ("file.rename", "file.save", "file.export", "file.export_edit", "edit.undo", "edit.redo", "view.play", "view.previous", "view.next", "view.start", "view.end",
        "view.full", "view.zoom_in", "view.zoom_out", "view.fit")
NAMES = {"file.rename": "Cambiar el nombre del podcast…", "file.save": "Guardar el podcast", "file.export": "Exportar la charla en vídeo…"}


def _doc(aid, name, keys=(), **kw):
    return Action(f"{E}.{aid}", SPACE, name, keys=tuple(keys), **{"via": "host", "effect": "document", "undo": "history", **kw})


ACTIONS = [
    _doc("file.new", "Podcast nuevo", effect="disk", undo="none", keywords="charla entrevista proyecto crear"),
    *(replace(a, id=f"{E}.{k}", env=SPACE, name=NAMES.get(k, a.name)) for k in SAME for a in V.ACTIONS if a.id == f"{V.E}.{k}"),
    _doc("talk.setup", "Elegir cámaras y micrófonos…", kind="panel", keywords="charla entrevista multicamara"),
    _doc("talk.accept", "Aceptar el plano propuesto", ("Return",), keywords="camara charla"),
    _doc("talk.accept_all", "Aceptar todos los planos", keywords="camara charla"),
    _doc("talk.propose", "Volver a proponer los planos", keywords="camara charla quien habla"),
    _doc("talk.quiet", "Quitar o recuperar los silencios largos", keywords="pausas cortar charla"),
    _doc("talk.montar", "Llevar la charla a Montar, en Video", effect="disk", undo="none", keywords="montaje linea de tiempo titulos musica"),
]
