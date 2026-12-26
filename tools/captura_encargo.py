"""Capturas de la ventana del encargo a la IA en el PhootFlow de verdad, con el encargo simulado (sin IA ni red).

    python tools/captura_encargo.py <carpeta> [ancho …]        # 1440 y 1600 por defecto

Usa un perfil temporal (APPDATA y ajustes aparte): no toca los datos ni los ajustes de nadie."""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import temporales  # noqa: E402
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa
os.chdir(HERE)
import tests._qt_env  # noqa: E402,F401

os.environ["APPDATA"] = temporales.carpeta("pf_medir_")
from PySide6.QtCore import QEvent, QPoint, QSettings, QStandardPaths  # noqa: E402

QStandardPaths.setTestModeEnabled(True)
QSettings.setDefaultFormat(QSettings.IniFormat)
from PySide6.QtGui import QPainter  # noqa: E402
import app as A  # noqa: E402
import ai_order as O  # noqa: E402
import theme as T  # noqa: E402
from tests.ai_order_demo import paint  # noqa: E402

ORDER = "Hazme el cartel de la fiesta de Nochevieja en la Sala Aurora, con esta foto de fondo. Elegante, nada de confeti."


def main(out: str, widths) -> None:
    import time
    real = A.QSettings
    ini = os.path.join(os.environ["APPDATA"], "ajustes.ini")
    A.QSettings = lambda *a: real(ini, real.IniFormat)
    qa = A.QApplication.instance() or A.QApplication([])
    qa.setStyleSheet(T.QSS)
    A.Shell.remember_start = False
    sh = A.Shell()
    import entitlements as EN
    sh._ent = EN.Entitlements(None)
    sh.apply_rights()
    import ai_mode_ui as AMU
    import ai_order_host as AOH
    import shell_welcome_host as SWH
    os.makedirs(out, exist_ok=True)
    s = O.SimService(painter=paint)
    O.set_service(s)
    AMU.set_mode(sh, "autonomous")          # la pantalla de pedírselo todo es la del modo IA (D-461)

    def settle(t=0.5):
        end = time.time() + t
        while time.time() < end:
            qa.processEvents()
            qa.sendPostedEvents(None, QEvent.DeferredDelete)
            time.sleep(0.01)

    def shot(name, w=None):
        settle()
        (w or sh).grab().save(os.path.join(out, name + ".png"))

    from PIL import Image, ImageOps
    import ai_attachments as AT
    def fake(name, w, h, a, b):                 # fotos sintéticas: un degradado
        p = os.path.join(os.environ["APPDATA"], name)
        ImageOps.colorize(Image.linear_gradient("L").resize((w, h)), a, b).save(p)
        return p
    foto = fake("sala-aurora.jpg", 1500, 1000, (30, 24, 70), (214, 150, 60))
    grupo = fake("grupo-2024.jpg", 1200, 800, (90, 40, 60), (240, 200, 170))
    logo = fake("logo-aurora.png", 400, 400, (236, 200, 110), (120, 80, 20))
    textos = os.path.join(os.environ["APPDATA"], "textos-fiesta.txt")
    with open(textos, "w", encoding="utf-8") as f:
        f.write("Nochevieja en la Sala Aurora. 31 de diciembre, 23:00. Entrada 25 € con copa.")
    AT.FACES = lambda rgb: [[100, 80, 90, 90], [300, 90, 90, 90]] if rgb.shape[1] == 1200 else []

    def read(tray):
        while tray.reading:
            settle(0.05)
    for width in widths:
        sh.resize(width, 900)
        sh.show()
        SWH.show(sh)
        k = f"{width}-"
        scr = sh.welcome
        scr.search.setText(ORDER)
        shot(k + "0a-bienvenida-sin-adjuntos")
        scr.search.add([foto, textos, grupo])
        read(scr.search.tray)
        shot(k + "0-bienvenida")
        for extra in (False, True):
            s.extra = extra
            scr._fill_hits(scr.search.text())
            scr.search.choose_level()
            settle()
            pop = scr.search._levels
            im = sh.grab()
            p = QPainter(im)
            b = scr.search.level_btn       # donde se abre en una pantalla normal
            p.drawPixmap(b.mapTo(sh, b.rect().bottomLeft()) + QPoint(0, 6), pop.grab())
            p.end()
            im.save(os.path.join(out, k + ("0c-nivel-todos" if extra else "0b-nivel") + ".png"))
            pop.close()
        s.extra = False
        scr._fill_hits(scr.search.text())
        scr.order()
        c = AOH.ctl(sh)
        o = c.orders[c.current]
        shot(k + "1-preguntas")
        o.send("answer")
        shot(k + "2-ideas")
        o.send("choose", idea="a")
        o.tick()
        shot(k + "3-foto")
        o.tick(), o.tick()
        shot(k + "4-trabajando")
        conv = c.view.conv
        conv.say.setText("Pon este logo abajo")
        conv.add_files([logo])
        read(conv.tray)
        shot(k + "4f-adjunto-a-mitad")
        conv._say()
        shot(k + "4g-adjunto-enviado")
        o.send("detach", id=o.state.files[-1].id)
        shot(k + "4h-adjunto-quitado")
        c.view.set_mode("max")
        shot(k + "4b-ampliado")
        c.view.set_mode("fold")
        shot(k + "4c-plegado")
        c.view.set_mode("both")
        c.detach()
        settle()
        shot(k + "4d-suelta", c.win)
        shot(k + "4e-principal")
        c.dock()
        sh.switch("graphics", quiet=True)
        settle()
        o.tick()
        o.fail("offline")
        shot(k + "5-aviso-parada")
        c.open(o.state.id)
        shot(k + "5b-sin-conexion")
        o.send("resume")
        sh.switch("graphics", quiet=True)
        while o.tick():
            pass
        shot(k + "6-aviso")
        SWH.show(sh)
        shot(k + "7-cierre")
        s.extra = True
        c.view.conv.parts["delivery"][2] = None
        c.view.set_state(o.state)
        c.view.conv._again(c.view.conv.levels())
        shot(k + "7b-otro-nivel")
        s.extra = False
        c.another()
        shot(k + "8-por-validar")
        c.open(o.state.id)
        o.send("keep")
        shot(k + "9-guardado")
        SWH.show(sh)
        c.another()                             # la comparación, con un encargo nuevo
        s.other = {"best"}
        c.start(ORDER, [], True)
        o = c.orders[c.current]
        o.send("answer")
        o.send("choose", idea="a")
        while o.tick():
            pass
        c.repeat("balanced")
        b = s.list[-1]
        b.tick(), b.tick(), b.tick()
        shot(k + "A-comparar-dos")
        while b.tick():
            pass
        c.open(o.state.id)
        c.repeat("best")
        shot(k + "B-pregunta-distinto")
        m = s.list[-1]
        m.send("answer", values={"tone": "all"})
        m.tick(), m.tick()
        shot(k + "C-comparar-tres")
        c._compare_act(b.state.id, "keep", {})
        shot(k + "D-guardado")
        c.view.show_compare(True)
        shot(k + "E-apartados")
        s.other = set()
        SWH.show(sh)
    sh.hide()
    import ctypes
    ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), 0)     # con Qt vivo, `os._exit` da error al salir


if __name__ == "__main__":
    main(sys.argv[1], [int(x) for x in sys.argv[2:]] or [1440, 1600])
