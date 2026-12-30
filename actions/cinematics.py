"""Acciones de CINEMATICS y ENGINEERING. Las registra `actions.registry.optional`, solo con su interruptor. Las funciones las pone
`cinematics_actions.attach(view)`; las teclas, la ventana (`via="host"`)."""
from dataclasses import replace

from actions.registry import Action

E, NAME = "ws:cinematics", "cinematics"


def _a(aid, name, keys=(), **kw):
    return Action(f"{NAME}.{aid}", E, name, keys=tuple(keys), **{"via": "host", **kw})


def _doc(aid, name, keys=(), **kw):
    """Cambia el rodaje y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


SOURCES = (("scene", "Traer una escena de Render…", "render luz materiales"), ("part", "Traer una pieza de Forms…", "forms ensamblaje mecanismo"),
           ("figure", "Traer una figura de Sculpt…", "sculpt personaje"), ("garment", "Traer una prenda de Fashion…", "fashion ropa"))
MOVES = (("still", "quieta", "fija tripode"), ("in", "acercar", "travelling zoom"), ("side", "de lado", "travelling lateral"), ("around", "rodear", "orbita girar"),
         ("follow", "seguir a lo elegido", "mirar objeto"), ("hand", "a mano, por puntos", "recorrido libre"))
FORMATS = (("wide", "16:9", "Medida: horizontal 16:9", "youtube televisor"), ("tall", "9:16", "Medida: vertical 9:16", "reel story movil"), ("square", "1:1", "Medida: cuadrado 1:1", "instagram"))
ANIMS = (("turn", "que gire", "rotar vueltas"), ("slide", "que se desplace", "mover lado"), ("lift", "que suba", "bajar elevar"), ("show", "que aparezca", "crecer escala"))
PANELS = (("anim", "Movimiento de lo elegido", "animar objeto puntos curva"), ("shots", "Planos", "lista orden"), ("camera", "Cámara del plano: movimiento, objetivo, duración y curva", "lente focal desenfoque"),
          ("lights", "Luces", "iluminar encender"), ("env", "Entorno", "fondo ambiente"), ("scene", "Lo que hay en la escena", "objetos traido enlazado"))

ANIMATE = (("skeleton", "Esqueleto", "huesos rig"), ("pose", "Posar una figura", "postura brazo pierna"), ("moves", "Movimientos ya hechos", "andar saltar saludar respirar flotar"),
           ("keys", "Puntos de las posturas", "claves horas"), ("curve", "Curva de las posturas", "suave rebote"))
FIGURES = (("walk", "Andar"), ("jump", "Saltar"), ("wave", "Saludar"), ("breathe", "Respirar"))
LOOPS = (("float", "Flotar"), ("sway", "Balancear"), ("bounce", "Botar"), ("shake", "Vibrar"))

ACTIONS = [
    _a("file.new", "Rodaje nuevo", effect="disk", keywords="proyecto crear cinematics"),
    _a("file.rename", "Cambiar el nombre del rodaje…", kind="panel", effect="document", undo="history", keywords="renombrar"),
    _a("file.save", "Guardar el rodaje", ("Ctrl+S",), effect="disk"),
    _a("file.export", "Exportar en MP4…", ("Ctrl+E",), effect="disk", keywords="sacar video guardar"),
    _a("file.to_video", "Llevar los planos a Video…", kind="panel", keywords="montar enlazar editor montaje"),
    *[_doc("bring." + k, n, keywords="importar enlazar " + w) for k, n, w in SOURCES],
    _doc("bring.file", "Traer un archivo 3D…", ("Ctrl+I",), keywords="importar glb obj"),
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _doc("edit.remove", "Quitar lo elegido", ("Delete", "Backspace"), keywords="borrar eliminar"),
    _doc("shot.add", "Plano nuevo desde lo que se ve", ("N",), keywords="añadir camara toma"),
    _doc("shot.duplicate", "Duplicar el plano", ("Ctrl+D",), keywords="copiar"),
    *[_doc("camera." + k, f"Cámara: {n}", keywords="mover plano " + w) for k, n, w in MOVES],
    _doc("camera.key", "Poner un punto de cámara aquí", ("K",), keywords="fotograma clave keyframe recorrido"),
    *[_doc("anim." + k, f"Lo elegido: {n}", keywords="animar movimiento objeto " + w) for k, n, w in ANIMS],
    _doc("anim.point", "Poner un punto a lo elegido", keywords="fotograma clave keyframe animar"),
    _doc("anim.none", "Quitar el movimiento de lo elegido", keywords="quieto parar"),
    _doc("light.on", "Encender la luz a esta hora", keywords="animar lampara"),
    _doc("light.off", "Apagar la luz a esta hora", keywords="animar lampara"),
    *[_doc("format." + k, n, keywords="forma tamaño proporcion " + w) for k, _v, n, w in FORMATS],
    *[_a("panel." + k, n, kind="panel", keywords=w) for k, n, w in PANELS],
    _a("view.through", "Mirar por la cámara, o desde fuera", ("C",), keywords="encuadre visor"),
    _a("view.frame_all", "Ver toda la escena", ("Ctrl+0",), keywords="encajar encuadrar"),
    *[_a("part." + k, "Ir a " + n, kind="panel", keywords="cinematics parte selector") for k, n in (("cinema", "Cinema"), ("animate", "Animate"))],
    *[_a("panel." + k, n, kind="panel", keywords="animate figura personaje " + w) for k, n, w in ANIMATE],
    _a("rig.add", "Ponerle esqueleto a la figura", effect="document", undo="history", keywords="animate huesos rig personaje"),
    _a("rig.none", "Quitar el esqueleto", effect="document", undo="history", keywords="animate huesos"),
    *[_a("figure." + k, "Figura: " + n.lower(), effect="document", undo="history", keywords="animate personaje movimiento") for k, n in FIGURES],
    *[_a("loop." + k, "Objeto: " + n.lower(), effect="document", undo="history", keywords="animate repetir movimiento") for k, n in LOOPS],
    _a("pose.flip", "Dar la vuelta a la postura", effect="document", undo="history", keywords="animate espejo izquierda derecha"),
    _a("pose.key", "Poner un punto de postura aquí", effect="document", undo="history", keywords="animate clave"),
    _a("pose.copy", "Copiar la postura", keywords="animate"), _a("pose.paste", "Pegar la postura aquí", effect="document", undo="history", keywords="animate"),
    _a("pose.clear", "Quitar la postura de esta hora", effect="document", undo="history", keywords="animate"),
    _a("pose.previous", "Ir a la postura anterior", keywords="animate"), _a("pose.next", "Ir a la postura siguiente", keywords="animate"),
    _a("view.play", "Reproducir o parar", ("Space",), keywords="play pausa ver"),
    _a("view.previous", "Una imagen atrás", ("Left",), repeat=True, keywords="fotograma"),
    _a("view.next", "Una imagen adelante", ("Right",), repeat=True, keywords="fotograma"),
    _a("view.start", "Ir al principio", ("Home",)),
    _a("view.end", "Ir al final", ("End",)),
    _a("view.full", "Pantalla completa", ("F",), keywords="ver grande vista previa"),
]

# ------------------------------------------------------------------ ENGINEERING
MECH = (("joints", "Uniones del mecanismo", "forms juntas mechanics engrane bisagra"), ("limits", "Límites: hasta dónde llega una pieza", "tope mechanics grados"),
          ("trace", "Recorrido: por dónde pasa una pieza", "trayectoria camino mechanics"), ("measure", "Medir el hueco entre dos piezas", "distancia holgura mechanics"),
          ("clash", "Choques: qué piezas se tocan al moverse", "colision interferencia mechanics mecanismo"), ("motor", "Motor: qué mueve, velocidad y sentido", "mechanics mecanismo engranajes rpm"),
        ("scene", "Lo que has traído", "objetos traido enlazado forms"))
_SAME = ("file.save", "file.export", "bring.part", "edit.undo", "edit.redo", "edit.remove", "view.frame_all", "view.play", "view.previous", "view.next", "view.start", "view.end",
         "view.full")
_NAMES = {"file.save": "Guardar el proyecto", "file.export": "Exportar el vídeo del movimiento…", "bring.part": "Traer un ensamblaje de Forms…"}


def _eng(aid, name, **kw):
    return Action("engineering." + aid, "ws:engineering", name, **{"via": "host", **kw})


ENGINEERING = [
    _eng("file.new", "Proyecto nuevo", effect="disk", keywords="crear engineering"),
    _eng("file.rename", "Cambiar el nombre del proyecto…", kind="panel", effect="document", undo="history", keywords="renombrar"),
    *[replace(a, id=a.id.replace(NAME, "engineering", 1), env="ws:engineering", name=_NAMES.get(a.id[len(NAME) + 1:], a.name)) for a in ACTIONS if a.id[len(NAME) + 1:] in _SAME],
    _eng("motor.add", "Poner un motor a lo elegido", effect="document", undo="history", keywords="girar mecanismo engranajes ensamblaje mechanics"),
    _eng("motor.none", "Quitar el motor de lo elegido", effect="document", undo="history", keywords="parar mecanismo mechanics"),
    *[_eng("panel." + k, n, kind="panel", keywords=w) for k, n, w in MECH],
]
