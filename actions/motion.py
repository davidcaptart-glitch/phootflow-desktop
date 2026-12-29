"""Acciones de MOTION. Las registra `actions.registry.optional`, solo con el interruptor de VIDEO. Las funciones las pone `motion_actions.attach(view)`;
las teclas, la ventana (`via="host"`)."""
from actions.registry import Action

E = "motion"


def _a(aid, name, keys=(), **kw):
    return Action(f"{E}.{aid}", E, name, keys=tuple(keys), **{"via": "host", **kw})


def _doc(aid, name, keys=(), **kw):
    """Cambia la animación y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


SHAPES = (("rect", "Añadir un rectángulo"), ("ellipse", "Añadir un círculo"), ("triangle", "Añadir un triángulo"), ("star", "Añadir una estrella"),
          ("line", "Añadir una línea"))
MOVES = (("slide", "deslizar", "correr lado"), ("fade", "aparecer", "fundido opacidad"), ("grow", "crecer", "zoom tamaño"), ("turn", "girar", "rotar"),
         ("letters", "letra a letra", "escribir maquina texto"), ("draw", "dibujarse", "trazo contorno"))
WHEN = (("in", "Entrada", "entrar empezar"), ("loop", "Mientras", "bucle repetir"), ("out", "Salida", "salir acabar"))
PANELS = (("move", "Movimiento", "animar entrada salida"), ("keys", "Puntos: posición, tamaño, giro y opacidad", "fotograma clave keyframe"),
          ("ease", "Curva", "suavizar rebote aceleracion"), ("time", "Duración de lo elegido", "cuando empieza largo"), ("editor", "Llevar al Editor…", "video montaje encima"))
FORMATS = (("wide", "16:9", "Medida: horizontal 16:9", "youtube televisor"), ("tall", "9:16", "Medida: vertical 9:16", "reel story movil"), ("square", "1:1", "Medida: cuadrado 1:1", "instagram"))
EXPORTS = (("mp4", "Exportar en MP4…", "video"), ("mov", "Exportar un MOV con transparencia…", "alfa canal video"), ("png", "Exportar imágenes PNG con transparencia…", "secuencia fotogramas alfa"))

ACTIONS = [
    _a("file.new", "Animación nueva", effect="disk", keywords="proyecto crear"),
    _a("file.rename", "Cambiar el nombre de la animación…", kind="panel", effect="document", undo="history", keywords="renombrar"),
    _doc("file.add", "Añadir fotos, dibujos o diseños…", ("Ctrl+I",), keywords="importar traer logo vector graphics svg"),
    _a("file.save", "Guardar la animación", ("Ctrl+S",), effect="disk"),
    _a("file.export", "Exportar la animación…", ("Ctrl+E",), effect="disk", keywords="sacar guardar"),
    *[_a("export." + k, n, effect="disk", keywords="sacar guardar " + w) for k, n, w in EXPORTS],
    _a("file.to_editor", "Llevar la animación al Editor", effect="disk", keywords="video encima montaje rotulo"),
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _doc("edit.duplicate", "Duplicar lo elegido", ("Ctrl+D",), keywords="copiar"),
    _doc("edit.group", "Juntar en un grupo", ("Ctrl+G",), keywords="agrupar"),
    _doc("edit.ungroup", "Soltar el grupo", ("Ctrl+Shift+G",), keywords="desagrupar"),
    _doc("edit.remove", "Quitar lo elegido", ("Delete", "Backspace"), keywords="borrar eliminar"),
    _doc("text.add", "Añadir un texto", ("T",), keywords="titulo letras rotulo"),
    *[_doc("shape." + k, n, keywords="forma") for k, n in SHAPES],
    *[_doc(f"{w}.{k}", f"{when}: {n}", keywords=f"movimiento animar {a} {b}") for w, when, b in WHEN for k, n, a in MOVES],
    *[_doc(f"{w}.none", f"{when}: sin movimiento", keywords="quitar " + b) for w, when, b in WHEN],
    _doc("bg.clear", "Fondo transparente", keywords="quitar color"),
    *[_doc("format." + k, n, keywords="forma tamaño proporcion " + w) for k, _v, n, w in FORMATS],
    *[_a("panel." + k, n, kind="panel", keywords=w) for k, n, w in PANELS],
    _a("view.play", "Reproducir o parar", ("Space",), keywords="play pausa ver"),
    _a("view.previous", "Una imagen atrás", ("Left",), repeat=True, keywords="fotograma"),
    _a("view.next", "Una imagen adelante", ("Right",), repeat=True, keywords="fotograma"),
    _a("view.start", "Ir al principio", ("Home",)),
    _a("view.end", "Ir al final", ("End",)),
    _a("view.full", "Pantalla completa", ("F",), keywords="ver grande"),
    _a("view.fit", "Ver toda la línea de tiempo", ("Ctrl+0",), keywords="encajar"),
]
