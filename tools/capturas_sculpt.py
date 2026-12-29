"""Todas las pantallas de SCULPT, de noche o de día, con la ventana entera y una figura inventada.

    python tools/capturas_sculpt.py "C:/Proyectos/PhootFlow Capturas/3D Design/Sculpt" 1920x1080|1366x768 noche|dia

Deja `NN_pantalla_<aspecto>.png` (a 1366, solo las principales, con `_1366`) y apunta cada una en `indice.csv`. Nada sale a internet; «Crear con IA» es simulado."""
import csv
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.recorrido_sculpt import H, SIZE, THEME, W, Menu, Stage  # noqa: E402
import theme as T  # noqa: E402
import PySide6.QtWidgets as QW  # noqa: E402
from PySide6.QtCore import QPoint, QRect, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap  # noqa: E402

SMALL = W < 1900
HEAD = ("archivo", "entorno", "modulo", "pantalla", "aspecto", "tamaño", "qué se hace aquí", "estado")


class Shots:
    def __init__(self, dest: str):
        os.makedirs(dest, exist_ok=True)
        self.dest, self.n, self.rows, self.st = dest, 0, [], Stage()
        self.v, self.want = self.st.v, None
        me = self

        def dlg(d, *_a):
            d.show()
            me.st.wait(me.slow)
            if d.width() > W or d.height() > H:
                print("NO CABE", d.windowTitle(), d.width(), d.height())
            me.save(*me.want, over=[(d, QPoint((W - d.width()) // 2, max(30, (H - d.height()) // 2)))])
            d.reject()
            d.hide()
            return 0

        def menu(m, at=None, *_a):
            m.aboutToShow.emit()
            m.ensurePolished()
            m.adjustSize()
            q = me.st.sh.mapFromGlobal(at) if isinstance(at, QPoint) else QPoint(W // 2, H // 3)
            q = QPoint(max(8, min(q.x(), W - m.width() - 8)), max(8, min(q.y(), H - m.height() - 8)))
            if me.want:
                me.save(*me.want, over=[(m, q)])
        QW.QDialog.exec, QW.QMessageBox.exec, Menu.on = dlg, dlg, menu
        self.slow = 700
        kinds = {"question": QW.QMessageBox.Question, "warning": QW.QMessageBox.Warning, "information": QW.QMessageBox.Information}
        for n, icon in kinds.items():
            def say(parent, title, text, *_a, icon=icon, n=n, **_k):
                b = QW.QMessageBox(icon, title, text, QW.QMessageBox.Yes | QW.QMessageBox.No if n == "question" else QW.QMessageBox.Ok, parent)
                dlg(b)
                return QW.QMessageBox.No
            setattr(QW.QMessageBox, n, staticmethod(say))

        def ask(parent, title, say, *a, put=None, no=None, **k):
            d = QW.QInputDialog(parent)
            d.setWindowTitle(title)
            d.setLabelText(say)
            put(d, a, k)
            dlg(d)
            return no, False
        QW.QInputDialog.getText = staticmethod(lambda *a, **k: ask(*a, put=lambda d, a, k: d.setTextValue(k.get("text", "")), no="", **k))
        QW.QInputDialog.getInt = staticmethod(lambda *a, **k: ask(*a, put=lambda d, a, k: (d.setIntRange(a[1], a[2]), d.setIntValue(a[0])), no=0, **k))

    def save(self, name: str, what: str, main: bool = False, over=()) -> None:
        self.n += 1
        self.want = None
        if SMALL and not main:
            return
        im = self.st.sh.grab().toImage()
        if over:
            p = QPainter(im)
            for w, at in over:
                box = not isinstance(w, QW.QMenu)
                if box:                                                  # la barra de título la pone Windows: aquí se dibuja para que se lea
                    p.fillRect(im.rect(), QColor(0, 0, 0, 70))
                    p.fillRect(QRect(at.x(), at.y() - 30, w.width(), 30), QColor(T.SURFACE_3))
                    p.setPen(QColor(T.TEXT))
                    p.drawText(QRect(at.x() + 12, at.y() - 30, w.width() - 60, 30), Qt.AlignVCenter, w.windowTitle())
                    p.drawText(QRect(at.x(), at.y() - 30, w.width() - 14, 30), Qt.AlignVCenter | Qt.AlignRight, "✕")
                pm = QPixmap(w.size())
                pm.fill(Qt.transparent)
                w.render(pm, renderFlags=QW.QWidget.RenderFlags(QW.QWidget.DrawWindowBackground | (QW.QWidget.DrawChildren if box else QW.QWidget.IgnoreMask)))
                p.drawPixmap(at, pm)
                if box:
                    p.setPen(QColor(128, 128, 140, 120))
                    p.drawRect(QRect(at, w.size()))
            p.end()
        f = f"{self.n:02d}_{name}_{THEME}{'_1366' if SMALL else ''}.png"
        im.save(os.path.join(self.dest, f))
        self.rows.append((f, "3D Design", "Sculpt", name.replace("_", " "), THEME, SIZE, what, "cerrada"))
        print(f, flush=True)

    def screen(self, name: str, what: str, do=None, main: bool = False, ms: int = 900) -> None:
        if do:
            do()
        self.st.wait(ms)
        self.save(name, what, main)

    def window(self, name: str, what: str, do, main: bool = False, ms: int = 700) -> None:
        self.want, self.slow = (name, what, main), ms
        do()
        if self.want is not None:
            print("NO HA SALIDO", name)
            self.n += 1
            self.want = None
        self.st.wait(150)

    def index(self) -> None:
        f = os.path.join(self.dest, "indice.csv")
        old = []
        if os.path.exists(f):
            with open(f, encoding="utf-8-sig", newline="") as fh:
                old = [r for r in csv.reader(fh, delimiter=";")][1:]
        new = {r[0] for r in self.rows}
        with open(f, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(HEAD)
            w.writerows(sorted([r for r in old if r[0] not in new and os.path.exists(os.path.join(self.dest, r[0]))] + [list(r) for r in self.rows]))


def deck(s: Shots):
    import shell_frame_tasks as FT
    return FT.here(s.st.f)


def run(s: Shots) -> None:
    st, v, ui = s.st, s.v, s.v.ui
    part = lambda i: v.select(v.model.doc["parts"][i]["id"])      # noqa: E731
    s.screen("inicio_vacio", "Empezar: un dibujo, una forma, una imagen o un modelo", main=True)
    st.figure()
    from sculpt import store as ST
    ST.save(v.cfg, v.model)
    st.character()
    v.set_step(False)
    d = deck(s)
    front = [p["id"] for p in v.model.doc["parts"]]
    s.screen("profundidad_paso_a_paso", "Dar volumen al dibujo, parte por parte, con la figura señalada", lambda: (part(0), v.set_step(True), deck(s).open("depth")), True)
    v.set_step(False)
    s.screen("profundidad", "Grosor, relieve y adelanto de una parte", lambda: (d.choose("build"), part(1), d.open("depth")))
    s.screen("esculpir", "Dar forma con los pinceles", lambda: (d.choose("sculpt"), v.set_brush("clay"), d.close()), True)
    s.screen("esculpir_partes", "Elegir, esconder, bloquear y ordenar las partes", lambda: (part(0), d.open("parts")), True)
    s.screen("esculpir_pincel", "Tamaño, fuerza y caída del pincel", lambda: d.open("size"))
    s.screen("esculpir_textura", "Poner escamas, poros o una foto tuya en relieve", lambda: v.press("texture"), True)

    def mask():
        d.close()
        d.press("mask")
        v.look_front()
        st.wait(500)
        c = v.viewer.rect().center()
        for y in (-30, 0, 30):
            st.drag((c.x() - 60, c.y() + y), (c.x() + 60, c.y() + y))
    s.screen("mascara", "Tapar lo que no se debe mover, y separarlo o sacarlo con grosor", mask)
    v.undo()
    s.screen("cuatro_vistas", "Ver la figura por delante, por arriba, de lado y en 3D", lambda: (ui.set_mode("quad"), d.open("parts")))
    ui.set_mode("single")
    st.wait(500)
    s.window("menu_mas", "Lo demás de Sculpt, agrupado", lambda: d.press("more"))
    s.window("menu_de_una_parte", "Lo que se puede hacer con una parte (botón derecho)", lambda: ui.part_menu(front[0]).exec(d.panel.mapToGlobal(QPoint(-200, 80))))
    st.figure()
    v.look_front()
    d = deck(s)
    s.screen("construir_crear", "De dónde sale la figura: dibujo, imagen, perfil, trazo, modelo o escáner", lambda: (d.choose("build"), d.close()), True)
    s.screen("construir_formas", "Añadir una forma básica", lambda: d.task == "shapes" or d.press("shapes"))
    s.screen("construir_lineas", "Dibujar un tubo, un mechón, una cuerda, una trenza o cuentas sobre la figura", lambda: (d.press("line"), d.open("parts")))
    s.screen("construir_colocar", "Mover, girar y escalar la parte elegida", lambda: (d.press("place"), part(0), v.set_tool("move")), True)
    s.screen("construir_doblar", "Doblar una parte por donde se toca", lambda: (part(1), v.press("bend"), d.open("parts")))
    s.screen("construir_retorcer", "Retorcer una parte", lambda: v.press("twist"))
    s.screen("construir_malla", "Cuántos triángulos tiene cada parte", lambda: (v.set_tool("select"), part(0), d.open("mesh")))
    s.screen("unir_o_restar", "Unir, restar o quedarse con lo común de dos partes", lambda: (d.open("parts"), v.join_start(), v.join_with(v.model.doc["parts"][1]["id"])), True, 2500)
    v.join_end()
    s.screen("pintar", "Pintar sobre la figura y elegir el color", lambda: (d.choose("paint"), d.open("color")), True)
    s.screen("pintar_pincel", "Tamaño, fuerza y borde del pincel de color", lambda: d.open("size"))
    jewel(s)
    st.figure()
    v.look_front()
    d = deck(s)
    d.choose("sculpt")
    import sculpt_actions as SA
    v._leave = lambda *_a: True
    s.window("abrir", "Elegir una figura por su dibujo", v.open_dialog, True, 7000)
    s.window("exportar", "Elegir el formato según para qué es", v.export_dialog, True)
    s.window("color_de_una_parte", "Elegir el color de una parte", lambda: v._color("#C04A32"))
    s.window("preguntar", "Confirmar antes de quitar algo", lambda: v._ask("¿Borrar la parte «Aro»?\n\nPodrás deshacerlo."))
    s.screen("cambiar_nombre", "Cambiar el nombre de una parte en su sitio, sin ninguna ventana", lambda: (d.choose("sculpt"), d.open("parts"), v.rename_part(v.sel)), ms=500)
    import sculpt_panels as PN
    for e in ui.findChildren(PN.PartName) if hasattr(ui, "findChildren") else s.st.sh.findChildren(PN.PartName):
        e.finish(False)
    s.window("escribir_un_numero", "Escribir cuántos triángulos quieres", lambda: v._number("Triángulos:", 20000, 100, 2000000))
    s.window("unidades_de_un_modelo", "Decir en qué medida viene un modelo", lambda: ui.ask_model({"size": (120.0, 80.0, 60.0), "suggest": "mm", "up": "Z"}))
    s.window("cerrar_un_modelo_abierto", "Elegir cómo cerrar una superficie abierta",
             lambda: ui.ask_shut([200000, 30000], [{"fits": True, "detail": 60000, "tris": 60000}, {"fits": False, "detail": 250000, "tris": 250000}]))
    s.window("un_error", "Decir qué ha fallado y qué hacer", lambda: v._warn("No se ha podido abrir la figura: el archivo está dañado. La última versión guardada sigue en «Volver a una versión»."))
    SA.show_help(v)
    st.wait(500)
    w = next((x for x in QW.QApplication.topLevelWidgets() if x.isVisible() and type(x).__name__ == "_Window"), None)
    if w:
        s.save("atajos", "Todas las teclas de Sculpt", over=[(w, QPoint((W - w.width()) // 2, (H - w.height()) // 2))])
        w.close()
    s.screen("aviso", "Un aviso corto junto a la barra", lambda: ui.say("Pinta antes con la máscara la zona que quieres sacar"), ms=300)
    ui.toast.hide()
    ui.working("Exportando…")
    s.screen("exportando", "Ver cuánto falta, y poder cancelar", lambda: (ui.prog.setValue(40), ui.busy_lbl.setText("Exportando… Sombrero")), ms=700)
    ui.working("")
    s.screen("exportado", "Saber que el archivo ha salido entero", lambda: ui.well("La figura se ha exportado: Seta del bosque.glb"), ms=300)
    ui.good.hide()
    ai(s)


def jewel(s: Shots) -> None:
    """Un anillo de FORMS traído para esculpirle un relieve: lo que se toca y lo que no."""
    from forms import engine as E
    from jewelry import make as MK
    from jewelry import relief as RL
    from tests import test_jewelry_relief as JR
    v, d, e = s.v, deck(s), E.Engine()
    try:
        v._put(RL.figure(JR.RING, MK.Job(e, JR.PJ.new(ring=JR.RING), JR.shop()).rough(), "Anillo"))
    finally:
        e.close()
    s.st.wait(1500)
    s.screen("una_joya", "Esculpir un relieve en un anillo, con las gemas y la talla bloqueadas", lambda: (d.choose("sculpt"), v.set_brush("draw"), d.open("parts")), ms=1500)


def made() -> dict:
    """Lo que devolvería la IA con esa imagen: una seta de una pieza, con sus dos colores."""
    import cv2
    from sculpt import shapes as SH
    a, b = SH.shape("capsule", 60), SH.shape("sphere", 62)
    p = np.vstack([a["pos"] - (0, 14, 0), b["pos"] * (1.2, .75, 1.2) + (0, 26, 0)])
    t = np.vstack([a["tri"], b["tri"] + len(a["pos"])]).astype(np.uint32)
    p = (p - (p.max(0) + p.min(0)) / 2) * (100 / np.ptp(p[:, 1]))
    k = np.repeat([.25, .75], [len(a["tri"]), len(b["tri"])])
    uvc = np.stack([np.repeat(k[:, None], 3, 1), np.full((len(t), 3), .5)], -1).astype(np.float32)
    im = np.zeros((64, 64, 3), np.uint8)
    im[:, :32], im[:, 32:] = (196, 220, 234), (50, 74, 192)
    png = cv2.imencode(".png", im)[1].tobytes()
    return {"name": "seta", "pos": {True: p, False: p}, "tri": t, "uvc": uvc, "tex": {True: png, False: png}, "seen": .46, "fit": .93, "many": 1, "notes": []}


def ai(s: Shots) -> None:
    v, st, c = s.v, s.st, s.v.create
    im = QImage(600, 800, QImage.Format_ARGB32)                    # la misma seta que sale: sin fondo, con su sombrero entero y su pie
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#EADCC4"))
    p.drawRoundedRect(235, 380, 130, 330, 60, 60)
    p.setBrush(QColor("#C04A32"))
    p.drawEllipse(QRectF(70, 130, 460, 285))
    p.end()
    f = os.path.join(st.cfg, "seta.png")
    im.save(f)

    def start():
        c.start(f)
        t = time.time()
        while c.pic is None and time.time() - t < 60:
            st.wait(300)
    s.screen("crear_con_ia", "Elegir la imagen de la que sale la figura", start, True, 800)
    if c.pic is None:
        c.pic = {"rgba": np.zeros((64, 64, 4), np.uint8)}
    c.job = "figure"
    c._show_job()
    c._t0, c._v = time.monotonic() - 20, .3
    s.screen("crear_con_ia_en_marcha", "Ver por dónde va, y poder parar", lambda: c._progress(.45, "Sacar la forma"))
    c.job = ""
    c.got = made()
    s.screen("crear_con_ia_resultado", "Mirarla por delante y por detrás antes de quedártela", c.open_look, True, 1500)
    c._leave_look()
    c._close()


if __name__ == "__main__":
    shots = Shots(sys.argv[1])
    try:
        run(shots)
    finally:
        shots.index()
    os._exit(0)
