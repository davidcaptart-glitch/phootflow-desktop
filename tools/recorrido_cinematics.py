"""Pulsa de verdad todo lo que hay en CINEMATICS, en Cinema y en Mechanics: cada botón, casilla, lista, regulador y entrada de menú de cada panel.

    python tools/recorrido_cinematics.py [cinema|mech] [1366x768] [vacio|<panel>]

De cada cosa dice qué ha pasado: el rodaje cambia (y al deshacer queda igual), se abre algo, o se ve distinto. «NADA» = botón muerto; «FALLA» = error.
Los diálogos se cancelan y no se abre nada fuera del programa."""
import copy
import faulthandler
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ["PHOOTFLOW_CINEMATICS"] = os.environ["PHOOTFLOW_VIDEO"] = "1"

TOPE = 120                                               # nada tarda tanto: si se para, dice dónde


def main(part: str = "cinema", size: str = "1366x768", only: str = "") -> None:
    faulthandler.dump_traceback_later(TOPE, exit=True)
    os.environ["QT_QPA_PLATFORM"] = "windows" if sys.platform == "win32" else "cocoa"      # OpenGL de verdad
    import aislar
    aislar.activate(temp=True)
    import tests._qt_env  # noqa: F401
    from fractions import Fraction as F

    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QColor, QMouseEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractButton, QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QInputDialog, QMessageBox
    from PySide6 import QtWidgets
    opened, errors, bad, total, menus = [], [], [], [0], []

    class Menu(QtWidgets.QMenu):
        """`QMenu.exec` no se deja cambiar: los menús del programa se hacen con esta, que no se queda esperando."""
        def exec(self, *_a):
            menus.append(self)
            self.aboutToShow.emit()
            opened.append("menú")
        exec_ = popup = exec
    QtWidgets.QMenu = Menu

    import captura_cinematics as K
    import cinematics.bring as BR
    import engineering.mech as ME
    import cinematics.ops as O
    import shell_inside as IN
    from tests.shell_frame_case import FrameCase
    sys.excepthook = lambda t, e, _tb: errors.append(f"{t.__name__}: {e}")

    def wait(ms=60):
        end = time.time() + ms / 1000
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(.002)

    def until(ok, s=60):
        end = time.time() + s
        while not ok() and time.time() < end:
            wait(30)

    def told(name, back):
        return staticmethod(lambda *a, **k: (opened.append(name), back)[1])
    FrameCase.setUpClass()
    QDialog.exec = lambda d: (opened.append(d.windowTitle() or type(d).__name__), d.close(), 0)[2]
    QMessageBox.exec = QDialog.exec
    for n in ("question", "warning", "information", "critical"):
        setattr(QMessageBox, n, told("aviso", QMessageBox.Cancel))
    QFileDialog.getOpenFileNames = told("elegir archivos", ([], ""))
    QFileDialog.getOpenFileName = QFileDialog.getSaveFileName = told("elegir archivo", ("", ""))
    QFileDialog.getExistingDirectory = told("elegir carpeta", "")
    QInputDialog.getText = told("escribir un nombre", ("", False))
    QInputDialog.getItem = told("elegir de una lista", ("", False))
    QInputDialog.getInt = QInputDialog.getDouble = told("escribir un número", (0, False))
    QColorDialog.getColor = told("elegir color", QColor())

    sh, f = FrameCase.sh, FrameCase.f
    sh.move(6000, 40)                                      # fuera de la pantalla de quien trabaja
    f.set_on(True)
    f.set_environment("PF-3D")
    sh.resize(*map(int, size.split("x")))
    space = "ws:engineering" if part == "mech" else "ws:cinematics"
    sh.switch(space)
    sp = sh._ws_views()[space]
    v = sp.film
    sp.go_scene()
    v._where = lambda *_a: (opened.append("elegir archivo"), "")[1]
    v.to_video = lambda *_a, **_k: opened.append("llevar a Video")       # calcula minutos: se prueba aparte
    v.open_source = lambda *_a: opened.append("abrir el original")
    K.demo(v.cfg)
    K.gearbox(v.cfg)
    wait(500)

    def bring(kind, name):
        v.bring_row(next(r for r in BR.rows(v.cfg, kind) if r["name"] == name))
        until(lambda: v.work is None and not v.jobs)
        wait(400)
    pick = {}
    if part == "mech":
        bring("part", "Reductor")
        nid = next(n for n, d in ME.movable(v.doc) if "20" in d["name"])
        v.stage.select([nid])
        v.add_motor()
        until(lambda: v.clash is not None)
        lever, stop = (next(n["id"] for n in v.sc["nodes"] if n["name"] == k and n["mesh"]) for k in ("Palanca", "Tope"))
        pick.update(motor=[nid], lever=[lever], pair=[lever, stop])
    else:
        bring("scene", "Frasco Alba")
        first = v.doc["shots"][0]["id"]
        v.act("Cámara", O.set_move, first, "around", "", 1)
        cap = next(n["id"] for n in v.sc["nodes"] if n["name"] == "Tapón")
        v.stage.select([cap])
        v.player.seek(0)
        v.set_anim("lift")
        pick.update(cap=[cap], none=[])
    v.player.seek(F(1))
    wait(600)
    base = {"doc": copy.deepcopy(v.doc)}

    def state() -> str:
        return json.dumps({k: x for k, x in v.doc.items() if k not in ("modified", "saved")}, default=str, sort_keys=True)
    base["state"] = state()

    def look():
        im = sh.grab().toImage()
        gl = v.stage.grabFramebuffer() if v.stage.isVisible() else None
        return (bytes(im.constBits()), bytes(gl.constBits()) if gl is not None else b"", v.player.t, v.player.playing if hasattr(v.player, "playing") else None)

    def word(w) -> str:
        t = getattr(w, "text", None)
        t = t() if callable(t) else t if isinstance(t, str) else ""
        return (t or w.accessibleName() or w.toolTip() or type(w).__name__).replace("\n", " ")[:44]

    def judge(where, name, act) -> None:
        total[0] += 1
        faulthandler.dump_traceback_later(TOPE, exit=True)
        opened.clear()
        errors.clear()
        before, seen = state(), look()
        try:
            act()
        except Exception as e:  # noqa: BLE001 - se cuenta y se sigue
            errors.append(repr(e))
        wait(150)
        until(lambda: v.work is None and not v.jobs, 20)
        after = state()
        if errors:
            out = "FALLA " + " · ".join(errors)
        elif after != before:
            for _ in range(6):
                if state() == before or not v.ed.history.can_undo():
                    break
                v.undo()
                wait(20)
            out = "cambia" + (", y deshacer lo deja igual" if state() == before else " · FALLA: deshacer no lo deja igual")
        elif opened:
            out = "abre: " + ", ".join(dict.fromkeys(opened))
        elif look() != seen:
            out = "se ve"
        else:
            out = "NADA"
        if "FALLA" in out or out == "NADA":
            bad.append(f"{where} › {name}: {out}")
        print(f"  {where:26} {name:44} {out}", flush=True)

    def reset(page, who) -> None:
        if not v.isVisible():                             # se había ido a otro módulo
            sh.switch(space)
            sp.go_scene()
            wait(200)
        if getattr(v.player, "playing", False):
            v.player.toggle()
        if state() != base["state"]:
            v.open_doc(copy.deepcopy(base["doc"]))
            wait(200)
        v.set_through(False)
        v.player.seek(F(1))
        v.stage.select(pick[who])
        if page == "lights":
            v.pick_light(v.doc["scene"]["lights"][1]["id"])
        if v.open_page != page:
            v.show_page(page)
        wait(80)
        if page in ("motor", "clash"):                    # los choques se buscan aparte: sus botones salen al acabar
            until(lambda: v.clash is not None, 20)
            wait(80)

    def parts(box):
        out = []
        for kind in (QAbstractButton, QComboBox, IN.Slider):
            out += box().findChildren(kind)
        return [w for w in out if w.isVisible() and w.isEnabled() and not isinstance(w.parent(), QComboBox)]

    def slide(bar):
        lo, hi, now = bar.lo, bar.hi, bar.value()
        k = (now - lo) / ((hi - lo) or 1)
        to = .75 if k < .5 else .25

        def at(k):
            return QPointF(9 + (bar.width() - 18) * k, bar.height() - 10)
        for kind, x, b, bs in ((QMouseEvent.MouseButtonPress, k, Qt.LeftButton, Qt.LeftButton), (QMouseEvent.MouseMove, (k + to) / 2, Qt.NoButton, Qt.LeftButton),
                               (QMouseEvent.MouseMove, to, Qt.NoButton, Qt.LeftButton), (QMouseEvent.MouseButtonRelease, to, Qt.LeftButton, Qt.NoButton)):
            QApplication.sendEvent(bar, QMouseEvent(kind, at(x), bar.mapToGlobal(at(x)), b, bs, Qt.NoModifier))
            wait(15)

    def inside(box, where, page, who) -> None:
        reset(page, who)
        names = [word(w) for w in parts(box)]
        for i, name in enumerate(names):
            reset(page, who)
            now = parts(box)
            w = now[i] if i < len(now) and word(now[i]) == name else next((x for x in now if word(x) == name), None)
            if w is None:
                print(f"  {where:26} {name:44} ya no está")
            elif isinstance(w, QComboBox):
                if w.count() > 1:
                    judge(where, "lista " + name, lambda w=w: (w.setCurrentIndex((w.currentIndex() + 1) % w.count()), w.activated.emit(w.currentIndex())))
            elif isinstance(w, IN.Slider):
                judge(where, "regulador " + name, lambda w=w: slide(w))
            else:
                p = QPoint(10, w.height() // 2) if isinstance(w, QCheckBox) else w.rect().center()
                judge(where, name, lambda w=w, p=p: QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, p))

    def menu(where, open_it, who) -> None:
        reset("", who)
        menus.clear()
        open_it()
        if not menus:
            bad.append(f"{where}: no abre menú")
            return

        def leaves(m, path=()):
            m.aboutToShow.emit()
            for i, a in enumerate(m.actions()):
                if a.menu():
                    yield from leaves(a.menu(), (*path, i))
                elif not a.isSeparator() and a.isEnabled() and not (a.isCheckable() and a.isChecked()):
                    yield (*path, i), a.text()
        for path, name in list(leaves(menus[-1])):
            reset("", who)
            menus.clear()
            open_it()
            m = menus[-1]
            for i in path[:-1]:
                m = m.actions()[i].menu()
                m.aboutToShow.emit()
            judge(where, name[:44], m.actions()[path[-1]].trigger)

    def panel():
        return v.mc.panel
    here = QPoint(400, 400)
    if part == "mech":
        rows = [("Motor", "motor", "motor"), ("Motor sin elegir", "motor", "lever"), ("Uniones", "joints", "motor"), ("Límites", "limits", "motor"), ("Choques", "clash", "motor"),
                ("Recorrido", "trace", "lever"), ("Medir", "measure", "pair")]
        who = "motor"
    else:
        rows = [("Planos", "shots", "cap"), ("Cámara", "camera", "cap"), ("Movimiento", "anim", "cap"), ("Luces", "lights", "cap"), ("Entorno", "env", "cap"), ("La escena", "scene", "cap"),
                ("A Video", "video", "cap"), ("Exportar", "export", "cap")]
        who = "cap"
    if only:
        rows = [r for r in rows if r[1] == only]
    for where, page, w in rows:
        inside(panel, where, page, w)
    for key in ("format", "move", "more"):
        if key in v.mc.buttons if hasattr(v.mc, "buttons") else True:
            try:
                menu("Menú " + key, lambda key=key: v.mc.press(key), who)
            except KeyError:
                print(f"  no hay botón {key} en {part}")
    menu("Menú del plano", lambda: v.shot_menu(here), who)
    menu("Menú de la fila", lambda: v.track_menu(here), who)
    menu("Traer", v.bring_menu_at, who)
    inside(lambda: v.tl, "Línea de tiempo", "", who)
    inside(lambda: v.mc.bar, "Barra", "", who)
    if part == "cinema":                                   # vacío: sin nada traído
        v.new_doc()
        wait(300)
        base.update(doc=copy.deepcopy(v.doc), state=state())
        inside(lambda: v, "Vacío", "", "none")
        inside(lambda: v.mc.bar, "Barra vacía", "", "none")
    print(f"\n{part} {size}: {total[0]} cosas pulsadas, {len(bad)} por mirar")
    for b in bad:
        print("  ·", b)
    sys.stdout.flush()
    v.drop_job()
    aislar._finish()
    os._exit(1 if bad else 0)


if __name__ == "__main__":
    main(*sys.argv[1:])
