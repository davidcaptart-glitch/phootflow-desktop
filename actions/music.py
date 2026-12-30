"""Acciones de COMPOSE. Las registra `actions.registry.optional`, solo con el interruptor de MUSIC. Las funciones las pone `music_actions.attach(view)`;
las teclas, la ventana (`via="host"`)."""
from actions.registry import Action

E = "music"


def _a(aid, name, keys=(), **kw):
    return Action(f"{E}.{aid}", E, name, keys=tuple(keys), **{"via": "host", **kw})


def _doc(aid, name, keys=(), **kw):
    """Cambia la canción y pasa por el historial (Ctrl+Z lo deshace)."""
    return _a(aid, name, keys, **{"effect": "document", "undo": "history", **kw})


INSTRUMENTS = (("piano", "Piano"), ("epiano", "Piano eléctrico"), ("organ", "Órgano"), ("guitar", "Guitarra"), ("bass", "Bajo"), ("synth", "Sinte"), ("strings", "Cuerdas"),
               ("flute", "Flauta"), ("marimba", "Marimba"), ("drums", "Batería"))
STYLES = (("pop", "pop"), ("ballad", "balada"), ("dance", "de baile"), ("urban", "urbana"), ("calm", "tranquila"))
PANELS = (("track", "La pista: instrumento, volumen y nombre", "piano bateria sonido"), ("loops", "Ritmos y acompañamientos ya hechos", "bucle loop bateria bajo arpegio"),
          ("notes", "Notas elegidas: fuerza, largo y altura", "velocidad cuantizar rejilla"), ("chords", "Acordes de la canción", "progresion armonia"),
          ("play", "Tocar con el teclado", "piano directo midi"), ("tempo", "Pulsos y compás", "bpm velocidad ritmo metronomo"), ("key", "Tono de la canción", "tonalidad escala mayor menor"),
          ("parts", "Partes: intro, verso, estribillo", "estructura secciones"))
GRIDS = (("8", "1/8"), ("16", "1/16"), ("free", "libre"))

ACTIONS = [
    _a("file.new", "Canción nueva", effect="disk", keywords="musica proyecto crear"),
    *[_doc("start." + k, f"Empezar una canción {n}", keywords="musica nueva estilo") for k, n in STYLES],
    _a("file.rename", "Cambiar el nombre de la canción…", kind="panel", effect="document", undo="history", keywords="renombrar"),
    _doc("file.add", "Añadir un sonido del equipo…", ("Ctrl+I",), keywords="importar audio grabacion voz mp3 wav"),
    _a("file.save", "Guardar la canción", ("Ctrl+S",), effect="disk"),
    _a("file.export", "Exportar la canción…", ("Ctrl+E",), effect="disk", keywords="sacar guardar wav audio"),
    _doc("edit.undo", "Deshacer", ("Ctrl+Z",), undo="none", keywords="atras"),
    _doc("edit.redo", "Rehacer", ("Ctrl+Y", "Ctrl+Shift+Z"), undo="none"),
    _doc("edit.duplicate", "Duplicar el trozo elegido", ("Ctrl+D",), keywords="copiar repetir"),
    _doc("edit.split", "Partir el trozo por la línea", ("Ctrl+B",), keywords="cortar"),
    _doc("edit.remove", "Quitar lo elegido", ("Delete", "Backspace"), keywords="borrar eliminar"),
    *[_doc("track." + k, f"Añadir una pista de {n.lower()}", keywords="instrumento") for k, n in INSTRUMENTS],
    _doc("part.before", "Poner la parte elegida antes", keywords="ordenar mover verso estribillo"),
    _doc("part.after", "Poner la parte elegida después", keywords="ordenar mover verso estribillo"),
    _doc("part.repeat", "Repetir la parte elegida", keywords="duplicar copiar verso estribillo"),
    _doc("part.cut", "Quitar la parte elegida con su música", keywords="borrar verso estribillo"),
    _doc("chords.follow", "Volver a poner los acompañamientos con los acordes de ahora", keywords="bajo arpegio actualizar"),
    _doc("song.up", "Toda la canción más aguda", keywords="transportar semitono subir tono"),
    _doc("song.down", "Toda la canción más grave", keywords="transportar semitono bajar tono"),
    _a("notes.all", "Elegir todas las notas de la pista", ("Ctrl+A",)),
    _doc("notes.up", "Subir las notas elegidas", ("Up",), repeat=True, keywords="semitono"),
    _doc("notes.down", "Bajar las notas elegidas", ("Down",), repeat=True, keywords="semitono"),
    _doc("notes.octave_up", "Subir las notas una octava", ("Ctrl+Up",)),
    _doc("notes.octave_down", "Bajar las notas una octava", ("Ctrl+Down",)),
    _doc("notes.square", "Cuadrar las notas con la rejilla", keywords="cuantizar ajustar ritmo"),
    *[_a("grid." + k, f"Rejilla de las notas: {n}", keywords="cuadricula") for k, n in GRIDS],
    _a("tool.pick", "Elegir y mover", keywords="flecha herramienta"),
    _a("tool.pencil", "Lápiz: escribir notas", keywords="herramienta dibujar"),
    *[_a("panel." + k, n, kind="panel", keywords=w) for k, n, w in PANELS],
    _a("part.song", "Ver la canción y sus notas", keywords="piano rollo"),
    _a("part.mix", "Ver la mesa de mezcla", keywords="volumen faders pistas"),
    _a("view.play", "Escuchar o parar", ("Space",), keywords="play pausa reproducir"),
    _a("view.loop", "Repetir lo elegido", ("Ctrl+L",), keywords="bucle"),
    _a("view.click", "Metrónomo", keywords="pulso claqueta"),
    _doc("play.take", "Grabar lo que toco", ("Ctrl+R",), keywords="teclado piano midi"),
    _a("view.previous", "Un compás atrás", ("Left",), repeat=True),
    _a("view.next", "Un compás adelante", ("Right",), repeat=True),
    _a("view.start", "Ir al principio", ("Home",)),
    _a("view.end", "Ir al final", ("End",)),
    _a("view.fit", "Ver la canción entera", ("Ctrl+0",), keywords="encajar zoom"),
]
