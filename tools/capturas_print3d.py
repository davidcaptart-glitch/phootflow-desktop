"""Las capturas de IMPRESIÓN 3D: cada pantalla, ventana y menú con piezas e impresoras inventadas aquí.

    python tools/capturas_print3d.py "C:/Proyectos/PhootFlow Capturas/3D Design/Impresion3D" 1920x1080|1366x768 noche|dia

Como `capturas_sculpt.py`, de donde salen las ventanas y el índice. Ningún archivo se abre en otro programa ni se habla con ninguna impresora."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.capturas_sculpt as CS  # noqa: E402
import tools.recorrido_print3d as RP  # noqa: E402
from tools.recorrido_print3d import GREY, PLA, RESIN, WIRE  # noqa: E402

CS.Stage = RP.Stage


class Shots(CS.Shots):
    def save(self, *a, **k) -> None:
        n = len(self.rows)
        super().save(*a, **k)
        self.rows[n:] = [(r[0], r[1], "Impresión 3D", *r[3:]) for r in self.rows[n:]]


def run(s: Shots) -> None:
    st, v = s.st, s.v
    go = v.frame.go
    s.screen("inicio_vacio", "Empezar: tu impresora, tu material y tus piezas", lambda: go("panel"), True)
    s.screen("impresora_nueva", "Apuntar los datos de tu impresora, copiados de su manual", lambda: v.edit_card("printer"))
    s.screen("material_nuevo", "Apuntar el precio y la densidad del material", lambda: v.edit_card("material"))
    v.new_project("Sin piezas")
    s.screen("trabajo_sin_piezas", "Añadir la primera pieza", lambda: go("pieces"), True)
    st.job(WIRE, PLA, ("Engranaje", "Gancho de pared"), "Recambios del taller")
    st.job(RESIN, GREY, ("Peón",), "Fichas de ajedrez")
    for x in v.doc["pieces"]:
        v.pick(x["id"])
        v.set_qty(6)
    st.wait(500)
    go("tray")
    st.wait(900)
    v.commit("Colocar")
    st.job(RESIN, GREY, ("Jarrón de gajos",), "Jarrones")
    st.job(RESIN, GREY)
    go("tray")                                                          # colocadas, para que el inicio las dibuje en su bandeja
    st.wait(1200)
    v.save_now()
    ids = {x["name"]: x["id"] for x in v.doc["pieces"]}
    s.screen("inicio", "Abrir un trabajo por su dibujo", lambda: go("panel"), True, 2500)
    v.pick(ids["Jarrón de gajos"])
    s.screen("piezas", "Ver cada pieza, su medida y cuántas copias", lambda: go("pieces"), True)
    s.window("anadir_piezas", "Traer piezas de un archivo, de FORMS o de SCULPT", v.add_menu)
    s.window("menu_de_una_pieza", "Lo que se puede hacer con una pieza", lambda: v._strip_menu(v.cur, v.mapToGlobal(v.rect().center())))
    s.window("menu_exportar", "Todo lo que se puede sacar de la bandeja", lambda: under(st.f.b_export, v.export_current))
    s.window("menu_de_la_impresora", "Elegir impresora y material, y sus fichas", lambda: (v._machine_menu(), CS.Menu.on(v.m_machine, v.frame.mapToGlobal(CS.QPoint(560, 8)))))
    v.pick(ids["Gancho de pared"])
    s.screen("revisar", "Qué puede fallar en la pieza, y dónde", lambda: go("review"), True)
    s.screen("posturas", "Elegir entre las posturas propuestas", lambda: v.review.mode("pose"), True, 1500)
    s.screen("girar_a_mano", "Girarla o elegir la cara en la que se apoya", lambda: v.review.mode("hand"))
    s.screen("senalar_una_cara", "Decir qué cara no se puede marcar", lambda: v.review.mode("show"))
    v.review.mode("look")
    v.pick(ids["Peón"])
    s.screen("ahorrar", "Comparar maciza, hueca y hueca con refuerzo", lambda: go("save"), True, 1500)
    s.screen("un_agujero", "Poner a mano un agujero de salida", v.saving.ask_hole)
    v.pick(ids["Gancho de pared"])
    s.screen("bandeja", "Colocar las piezas en la bandeja, con sus cifras", lambda: go("tray"), True, 1500)
    for n, m, what in (("girar", "turn", "Girar una pieza dentro de la bandeja"), ("subir", "up", "Subir una pieza"), ("meter_en_un_hueco", "nest", "Meter una pieza en el hueco de otra"),
                       ("apilar", "stack", "Apilar copias"), ("colocar_solas", "place", "Comparar dos maneras de colocarlas")):
        s.screen("bandeja_" + n, what, lambda m=m: v.plate.set_mode(m), ms=2500)
    v.plate.set_mode("move")
    s.screen("resultado", "Ver capa a capa lo que ilumina la pantalla, y el coste", lambda: go("result"), True, 1500)
    s.screen("ficha_de_la_impresora", "Los datos de tu impresora y quién los dio", lambda: v.edit_card("printer", v.printer()), True)
    s.screen("ficha_del_material", "Los datos de tu material y lo que cuesta esta bandeja", lambda: v.edit_card("material", v.material()))
    s.window("buscar_la_mia", "Elegir una impresora con medidas de su fabricante", lambda: (v.edit_card("printer"), st.wait(500), v.cards.find()))
    s.window("antes_de_usar_resina", "Los avisos de la primera vez con resina", v.safety)
    go("panel")
    s.window("un_error", "Un archivo que no se puede leer, dicho claro", lambda: (bad(st), v.add_files([os.path.join(st.cfg, "Rota.stl")]), st.wait(900)))
    hilo = next(v.list.item(i).data(CS.Qt.UserRole) for i in range(v.list.count()) if "Recambios" in v.list.item(i).text())
    v.open_project(hilo)
    st.wait(900)
    s.screen("hilo_paredes_y_relleno", "Comparar paredes y relleno, con filamento", lambda: go("save"), ms=2500)
    s.screen("hilo_bandeja", "La bandeja de una impresora de filamento", lambda: go("tray"), ms=1500)
    s.screen("hilo_resultado", "Apuntar las horas y los gramos que dijo tu programa", lambda: go("result"), ms=1500)


def ask_item(parent, title, say, items, now):
    d = CS.QW.QInputDialog(parent)
    d.setWindowTitle(title)
    d.setLabelText(say)
    d.setComboBoxItems(items)
    d.setTextValue(items[now])
    d.exec()
    return items[now], False


def under(button, fn) -> None:
    """El menú, bajo el botón que lo abre, sin mover el ratón de nadie."""
    from print3d import view as V
    was, V.QCursor = V.QCursor, type("Q", (), {"pos": staticmethod(lambda: button.mapToGlobal(button.rect().bottomLeft()))})
    try:
        fn()
    finally:
        V.QCursor = was


def bad(st) -> None:
    with open(os.path.join(st.cfg, "Rota.stl"), "wb") as f:
        f.write(b"esto no es una pieza")


if __name__ == "__main__":
    shots = Shots(sys.argv[1])
    CS.QW.QInputDialog.getItem = staticmethod(lambda parent, title, say, items, now=0, *_a: ask_item(parent, title, say, items, now))
    try:
        run(shots)
    finally:
        shots.index()
    sys.stdout.flush()
    import aislar
    aislar._finish()
    os._exit(0)
