"""Todas las pantallas de RENDER, de noche o de día, con la ventana entera y una transmisión inventada.

    python tools/capturas_render.py "C:/Proyectos/PhootFlow Capturas/3D Design/Render" 1920x1080|1366x768 noche|dia

Va como `capturas_forms`. Nada sale a internet."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6 import QtWidgets as QW  # noqa: E402
from tools import capturas_forms as CF  # noqa: E402
from tools import capturas_sculpt as CS  # noqa: E402
from tools.recorrido_render import Render, RenderWalk, situations  # noqa: E402

ABOUT = {
    "inicio": ("inicio", "Empezar: traer un modelo o elegir una escena preparada"),
    "escena: parada": ("Escena", "Lo que ve la cámara, con su encuadre y sus tercios"),
    "escena: pieza elegida": ("Pieza_elegida", "El árbol de la escena y, debajo, la pieza elegida"),
    "escena: luz elegida": ("Luz_elegida", "Una luz: potencia, color, suavidad y distancia"),
    "escena: entorno elegido": ("Entorno_elegido", "Lo que hay alrededor y se refleja"),
    "escena: cámara elegida": ("Cámara_en_corte", "Otra cámara, que enseña la pieza abierta"),
    "colocar: move": ("Mover", "Llevar una pieza a su sitio con las flechas"), "colocar: rotate": ("Girar", "Girar una pieza con los aros"),
    "colocar: scale": ("Escalar", "Hacer una pieza mayor o menor"), "colocar: measure": ("Medir", "Medir entre dos puntos"),
    "luces: ninguna elegida": ("Luces", "Luces preparadas, o una a una"), "luces: una elegida": ("Luces_una", "Los mandos de una luz"),
    "materiales: de una pieza": ("Materiales", "La biblioteca, y el material de cada pieza"),
    "env": ("Entorno", "Estudio, foto de 360°, fondo infinito y tu foto detrás"), "camera": ("Cámara", "Objetivo, distancia, despiece y corte"),
    "size": ("Tamaño", "La proporción y los píxeles"), "focus": ("Enfoque", "El diafragma, y dónde sale nítido"),
    "expo": ("Exposición", "Más clara o más oscura, halo y reflejo en el suelo"), "output": ("Salida", "Imagen, giro de 360° o vídeo, y solo una zona"),
    "quality": ("Calidad", "Rápida para probar o limpia para entregar"), "results": ("Resultados", "Lo que ya has renderizado")}
MAIN = {"inicio", "escena: parada", "escena: pieza elegida", "materiales: de una pieza", "luces: una elegida", "env", "expo", "results"}


class Shots(CF.Shots):
    def save(self, name, what, main=False, over=()):
        n = len(self.rows)
        super().save(name, what, main, over)
        self.rows[n:] = [(r[0], r[1], "Render", *r[3:]) for r in self.rows[n:]]


def run(s: Shots, w: RenderWalk) -> None:
    st, v = s.st, s.v
    only = next((a[5:] for a in sys.argv if a.startswith("solo=")), "")
    for name, kind, make in situations(w):
        key = name if name in ABOUT else name.partition(":")[0]
        if key not in ABOUT:
            continue
        if only and only not in name:
            s.n += 1                                                  # las demás conservan su número
            continue
        w.make_doc = lambda kind=kind: st.put(st.doc if kind else None)
        w.base()
        if key == "expo":
            v.edit_shot(mirror=35, glow=20)
        f, what = ABOUT[key]
        s.screen(f, what, make, key in MAIN)
    if only and only != "ventanas":
        return
    w.make_doc = lambda: st.put(st.doc)
    w.base()
    s.window("Menú_Más", "Lo que no está en la barra", lambda: w.deck().press("more"))
    st.wait(500)                                                      # que el menú acabe de cerrarse
    s.screen("Nombre", "Cambiar el nombre de la escena, escribiéndolo encima", v.rename, ms=40)
    if (box := QW.QApplication.focusWidget()) is not None:
        box.clearFocus()
    s.window("Aviso", "Algo no ha salido: qué pasa y qué se puede hacer", lambda: v._warn("No se ha podido empezar: no queda sitio en el disco. Haz sitio y vuelve a renderizar; la escena sigue abierta."))
    import render_actions as RA
    s.window("Atajos", "Las teclas de RENDER", lambda: RA.show_help(v))


if __name__ == "__main__":
    CS.Stage = Render
    shots = Shots.__new__(Shots)
    CS.Shots.__init__(shots, sys.argv[1])
    walk = RenderWalk.__new__(RenderWalk)
    walk.st, walk.v = shots.st, shots.v
    try:
        run(shots, walk)
    finally:
        shots.index()
    os._exit(0)
