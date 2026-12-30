"""Acciones de VIDEO. Las registra `actions.registry.optional`, solo con su interruptor. Las funciones las pone `video_actions.attach(view)`;
las teclas, la ventana (`via="host"`)."""
from actions.registry import Action

E = "video"


def _a(aid, name, keys=(), **kw):
    return Action(f"{E}.{aid}", E, name, keys=tuple(keys), **{"via": "host", **kw})


def _doc(aid, name, keys=(), **kw):
    """Cambia el montaje y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


STEPS = (("cut", "", "Paso: corte", "sin transicion"), ("dissolve", "dissolve", "Paso: suave", "fundido encadenado transicion"),
         ("black", "black", "Paso: por negro", "fundido transicion"))
FORMATS = (("wide", "16:9", "Formato: horizontal 16:9", "youtube televisor pantalla"), ("tall", "9:16", "Formato: vertical 9:16", "reel story tiktok movil"),
           ("square", "1:1", "Formato: cuadrado 1:1", "instagram"))
PANELS = (("clip", "Trozo: duración, entrada y encuadre", "largo recortar bordes ampliar"), ("step", "Paso entre dos trozos", "transicion fundido"),
          ("color", "Color del trozo", "luz temperatura contraste estilo"), ("sound", "Volumen de lo elegido", "sonido fundido silencio voz musica puntos"),
          ("record", "Grabar voz…", "microfono locucion narracion voz en off toma"), ("mix", "Pistas y mezcla", "sonido audio panorama mudo solo medidor"),
          ("clean", "Limpiar la voz", "ruido graves viento zumbido arreglar audio"), ("level", "Nivel final del sonido", "lufs volumen redes sonoridad saturar"))
LEVELS = (("asis", "", "Nivel final: tal como está"), ("social", "social", "Nivel final: redes"), ("voice", "voice", "Nivel final: voz"), ("tv", "tv", "Nivel final: televisión"))

ACTIONS = [
    # Archivo
    _a("file.new", "Vídeo nuevo", effect="disk", keywords="montaje proyecto crear"),
    _a("file.rename", "Cambiar el nombre del vídeo…", kind="panel", effect="document", undo="history", keywords="renombrar"),
    _doc("file.add", "Añadir fotos y vídeos…", ("Ctrl+I",), keywords="importar traer clip"),
    _doc("file.music", "Añadir música…", keywords="cancion sonido audio mp3"),
    _doc("file.motion", "Poner una animación de Motion…", keywords="rotulo logo titulo animado transparente"),
    _a("clip.motion", "Editar en Motion la animación elegida", effect="disk", keywords="rotulo logo cambiar"),
    _a("file.session", "Hacer un vídeo de una sesión de Events…", effect="disk", keywords="montar fotos resumen reel"),
    _a("file.library", "Hacer un vídeo con lo de Library…", effect="disk", keywords="montar fotos resumen reel"),
    _a("file.save", "Guardar el vídeo", ("Ctrl+S",), effect="disk", keywords="guardar"),
    _a("file.export", "Exportar el vídeo…", ("Ctrl+E",), effect="disk", keywords="mp4 sacar guardar"),
    _a("file.export_edit", "Llevar el montaje a otro programa…", effect="disk", keywords="otio davinci resolve premiere final cut opentimelineio cortes"),
    # Edición
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _doc("edit.split", "Partir por el cursor", ("S",), keywords="cortar dividir tijera"),
    _doc("edit.join", "Unir con el siguiente", ("Ctrl+J",), keywords="juntar"),
    _doc("edit.remove", "Quitar lo elegido del vídeo", ("Delete", "Backspace"), keywords="borrar eliminar"),
    _doc("text.add", "Añadir un título", keywords="texto letras rotulo subtitulo"),
    *[_doc("step." + k, n, keywords=w) for k, _v, n, w in STEPS],
    *[_doc("format." + k, n, keywords="forma tamaño proporcion " + w) for k, _v, n, w in FORMATS],
    *[_a("panel." + k, n, kind="panel", keywords=w) for k, n, w in PANELS],
    # Sonido
    _a("sound.fix", "Arreglar la voz de un clic", effect="document", undo="history", keywords="limpiar ruido graves igualar"),
    _a("sound.even", "Igualar el volumen entre trozos", effect="document", undo="history", keywords="nivelar voces"),
    *[_doc("level." + k, n, keywords="lufs volumen sonoridad exportar") for k, _v, n in LEVELS],
    # Podcast
    _a("podcast.setup", "Podcast: elegir cámaras y micrófonos…", kind="panel", effect="document", undo="history", keywords="charla entrevista multicamara sincronizar varias camaras"),
    _doc("podcast.accept", "Podcast: aceptar el plano propuesto", ("Return",), keywords="camara charla"),
    _doc("podcast.accept_all", "Podcast: aceptar todos los planos", keywords="camara charla"),
    _doc("podcast.propose", "Podcast: volver a proponer los planos", keywords="camara charla quien habla"),
    _doc("podcast.quiet", "Podcast: quitar o recuperar los silencios largos", keywords="pausas cortar charla"),
    _doc("podcast.build", "Podcast: pasar la charla al Editor", keywords="montar linea de tiempo"),
    # Ver
    _a("view.play", "Reproducir o parar", ("Space",), keywords="play pausa ver"),
    _a("view.previous", "Una imagen atrás", ("Left",), repeat=True, keywords="fotograma"),
    _a("view.next", "Una imagen adelante", ("Right",), repeat=True, keywords="fotograma"),
    _a("view.start", "Ir al principio", ("Home",)),
    _a("view.end", "Ir al final", ("End",)),
    _a("view.full", "Pantalla completa", ("F",), keywords="ver grande"),
    _a("view.zoom_in", "Ampliar la línea de tiempo", ("Ctrl++",), repeat=True, keywords="acercar"),
    _a("view.zoom_out", "Reducir la línea de tiempo", ("Ctrl+-",), repeat=True, keywords="alejar"),
    _a("view.fit", "Ver toda la línea de tiempo", ("Ctrl+0",), keywords="encajar"),
]
