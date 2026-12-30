"""Todas las pantallas de FORMS, de noche o de día, con la ventana entera y piezas inventadas.

    python tools/capturas_forms.py "C:/Proyectos/PhootFlow Capturas/3D Design/Forms" 1920x1080|1366x768 noche|dia

Va como `capturas_sculpt`: deja `NN_pantalla_<aspecto>.png` (a 1366, solo las principales, con `_1366`) y apunta cada una en `indice.csv`. Nada sale a internet."""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools import capturas_sculpt as CS  # noqa: E402
from tools.recorrido_forms import Forms, FormsWalk, situations  # noqa: E402
import forms_assembly_panels as FAP  # noqa: E402
import forms_panels as FPN  # noqa: E402
import forms_weld_view as FWV  # noqa: E402
import PySide6.QtWidgets as QW  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QPainter  # noqa: E402

KIND = {"piece": "Pieza", "sheet": "Chapa", "weld": "Soldada", "asm": "Ensamblaje", "croquis": "Croquis"}
MAIN = {"inicio", "piece: parada", "piece: volume push", "piece: combine hole", "piece: dims section", "sheet: parada", "sheet: unfold unfold", "weld: parada", "weld: w_members wl_member",
        "asm: parada", "asm: a_join faces", "asm: a_clash clash", "asm: a_list list", "croquis: parado"}
WORDS = {"parada": "La pieza abierta, sin herramienta", "parado": "Dibujar de frente, dentro de un croquis", "elegida": "Lo elegido, y lo que se puede hacer con ello", "árbol": "Las operaciones, en orden"}


class Shots(CS.Shots):
    def save(self, name, what, main=False, over=()):
        n = len(self.rows)
        super().save(name, what, main, over)
        self.rows[n:] = [(r[0], r[1], "Forms", *r[3:]) for r in self.rows[n:]]

    def window(self, name, what, do, main=False, ms=700):
        """Las ventanas que no paran el programa se buscan después de abrirlas."""
        def go():
            try:
                do()
            except Exception as e:                                    # una ventana que no se abre no deja sin las demás
                print("FALLA", name, repr(e), flush=True)
            for d in QW.QApplication.topLevelWidgets():
                if self.want is not None and d is not self.st.sh and d.isVisible() and isinstance(d, QW.QDialog):
                    self.st.wait(ms)
                    if d.windowFlags() & Qt.FramelessWindowHint:                  # tapa la ventana y trae su velo: se pone donde está, sin barra de Windows
                        sh, real = self.st.sh, self.st.sh.grab

                        def both(sh=sh, real=real, d=d):
                            full = real()
                            p = QPainter(full)
                            p.drawPixmap(d.mapToGlobal(QPoint(0, 0)) - sh.mapToGlobal(QPoint(0, 0)), d.grab())
                            p.end()
                            return full
                        sh.grab = both
                        try:
                            self.save(*self.want)
                        finally:
                            sh.grab = real
                        d.close()
                        continue
                    self.save(*self.want, over=[(d, QPoint((self.st.sh.width() - d.width()) // 2, max(30, (self.st.sh.height() - d.height()) // 2)))])
                    d.close()
        super().window(name, what, go, main, ms)
        self.want = None


def about(name: str) -> tuple[str, str]:
    """(nombre del archivo, qué se hace aquí) de una situación de `recorrido_forms`."""
    kind, _, rest = name.partition(": ")
    if not rest:
        return name, "Empezar una pieza"
    if rest in WORDS:
        return f"{KIND[kind]}_{rest}", WORDS[rest]
    t = rest.split(" ")[-1]
    info = {**FPN.INFO, **FWV.INFO, **FAP.AssemblyUi.INFO}
    n = info.get(t, (t, ""))
    n = {"bends": ("Pliegues", "Sus pliegues, uno a uno: ángulo, radio y hacia dónde"), "review": ("Revisar", "Lo que el taller no podría doblar o cortar, y cómo arreglarlo")}.get(rest.split(" ")[0], n)
    if kind == "croquis":
        n = {"trim": ("Recortar", "Quitar el trozo de línea que sobra"), "round": ("Redondear", "Redondear una esquina del croquis"),
             "horizontal": ("Reglas", "Horizontal, paralela, tangente, igual… lo que el croquis cumple siempre")}.get(t, n)
    return f"{KIND[kind]}_{n[0]}".replace(" / ", " ").replace(" ", "_").replace(",", ""), n[1] or n[0]


def run(s: Shots, w: FormsWalk) -> None:
    st, v = s.st, s.v
    docs = st.docs()
    last = None
    only = next((a[5:] for a in sys.argv if a.startswith("solo=")), "")
    for name, kind, make in situations(w):
        if name == "marco":
            continue
        if only and only not in name:
            s.n += 1                                                  # las demás conservan su número
            continue
        if kind != "asm" or last != "asm" or v.asm is None:
            if kind == "asm":
                st.assembly()
            elif kind:
                st.put(copy.deepcopy(docs[kind]))
            else:
                v.new_doc()
        last = kind
        f, what = about(name)

        def go(make=make, cut=name.endswith(" section")):
            make()
            at = w.front()
            if not cut and (at.look_doc.get("section") or {}).get("on"):          # el corte se queda puesto: lo demás se enseña entero
                at.cut.switch(False)
        s.screen(f, what, go, name in MAIN)
    if only == "reconocer":
        s.n = 101
        recognize(s, docs["piece"])
    if only and only != "ventanas":
        return
    from forms import doc as D
    from forms import store as ST
    from forms_materials_ui import OwnDialog
    if only:                                                      # lo que habrían dejado guardado las de antes
        for k in ("weld", "sheet"):
            ST.STORE.save(v.cfg, copy.deepcopy(docs[k]))
        st.assembly()
        st.wait(900)
    plate = copy.deepcopy(docs["piece"])
    ST.STORE.save(v.cfg, plate)
    st.put(plate)
    s.window("Abrir", "Tus piezas y ensamblajes, con su dibujo", v.open_dialog, True, 9000)                # los dibujos se hacen al abrirla
    s.window("Exportar", "Guardar para otros programas: qué es cada formato y qué se pierde", v.export_dialog, True)
    s.window("Materiales", "De qué está hecha", v.pick_material, True)

    def own():
        d = v._materials_dialog("")
        OwnDialog(d, d.lib, d.lib.search("")[0], False).exec()
    s.window("Material_propio", "Un material tuyo, con su densidad y de dónde sale", own)
    v.change("Parámetro", lambda p: [D.set_param(p, k, x) for k, x in (("ancho", 90.0), ("fondo", 60.0))] and None)
    st.wait(400)
    s.window("Tamaños", "Una pieza, varios tamaños", v.sizes_dialog)
    s.window("Copias", "La pieza está puesta varias veces: cambiarlas todas o solo esta", lambda: v._copies("Soporte de eje", 2, ["Taco"]))
    s.window("Menú_Más", "Lo que no está en la barra", lambda: w.deck().press("more"))
    s.window("Aviso", "Algo no ha salido: qué pasa y qué se puede hacer", lambda: v._warn("No se ha podido guardar: no queda sitio en el disco. Haz sitio y vuelve a guardar; la pieza sigue abierta."))
    st.put(copy.deepcopy(docs["sheet"]))
    s.window("Taller_láser", "Lo que corta tu taller: potencias, gruesos y agujero más pequeño", v.ui.laser.figures)
    w.deck().press("review")
    st.wait(900)
    s.window("Distancias_mínimas", "Lo cerca que puede ir un agujero o un borde del doblez", lambda: v.ui.sheet.fix.distances())
    v.set_tool("laser")
    st.wait(900)
    s.window("Piezas_láser_DXF", "Un DXF por pieza, con la cantidad y el grueso", v.ui.laser.save_dxf)
    st.put(copy.deepcopy(docs["weld"]))
    s.window("Más_perfiles", "La biblioteca de tubos y perfiles", v.ui.weld.more)

    def bring():
        path = os.path.join(st.cfg, "Bastidor de mesa.step")
        v._info = lambda _t: None
        v.export(path)
        st.wait(800)
        v.new_doc()
        st.wait(400)
        v.import_file(path)
        st.wait(2500)
    s.window("Importar_cuerpos", "Un archivo con varios cuerpos: cuál se trae y cómo se une", bring)
    recognize(s, docs["piece"])


def recognize(s: Shots, doc) -> None:
    """Una pieza de otro programa: la pregunta, y sus operaciones ya en el árbol; y una torneada, con sus agujeros en círculo."""
    from forms import doc as D
    from forms import sketch_guess as SG
    from tests.test_forms_recognize_view import flange
    if _bring(s, doc, "hole", True):
        s.screen("Reconocer", "Un agujero reconocido: su medida se cambia, o se deja como venía", None, True)
    if _bring(s, D.new_form("Brida", flange()), "circular", False):
        s.screen("Reconocer_brida", "Una pieza torneada: una revolución y un agujero repetido en círculo", None, True)
    bent = D.new_part("Tubo")
    ps = [(0, 0), (80, 0), (80, 60), (140, 100)]
    way = D.add(bent, "sketch", plane="XY", sketch=SG.draw([[{"k": "line", "a": a, "b": b} for a, b in zip(ps, ps[1:])]]))
    D.add(bent, "tube", op="new", diameter=16, wall=2, bend=30, sketch=way)
    if _bring(s, D.new_form("Tubo", bent), "tube", False):
        s.screen("Reconocer_tubo", "Un tubo doblado: su grueso, su pared y el croquis de su recorrido", None, True)


def _bring(s: Shots, doc, pick: str, ask_too: bool) -> bool:
    st, v = s.st, s.v
    from forms import recognize as RZ
    st.put(copy.deepcopy(doc))
    path = os.path.join(st.cfg, "Soporte de otro programa.step")
    v._info = lambda _t: None
    v.export(path)
    st.wait(800)
    v.new_doc()
    st.wait(400)
    ask, choose, asked = v._ask, v._choose_body, []
    v._choose_body, v._ask = (lambda r: (0, "new", False)), (lambda t: asked.append(t))
    v.import_file(path)
    for _ in range(60):
        if asked and not v.busy:
            break
        st.wait(250)
    v._ask, v._choose_body = ask, choose
    if not asked:
        print("NO HA SALIDO Reconocer")
        return False
    if ask_too:
        s.window("Reconocer_pregunta", "Al traer una pieza con detalles: si se ponen como operaciones", lambda: v._ask(asked[0]))
    v.recognize()
    for _ in range(120):
        if RZ.found(v.part) and not v.busy:
            break
        st.wait(250)
    v.select(next(f["id"] for f in v.part["features"] if f["type"] == pick))
    return True


if __name__ == "__main__":
    CS.Stage = Forms
    st = None
    shots = Shots.__new__(Shots)
    CS.Shots.__init__(shots, sys.argv[1])
    walk = FormsWalk.__new__(FormsWalk)
    walk.st, walk.v = shots.st, shots.v
    try:
        run(shots, walk)
    finally:
        shots.index()
    os._exit(0)
