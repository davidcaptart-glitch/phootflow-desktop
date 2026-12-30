"""Pulsa de verdad todo lo que hay en VIDEO (con su sonido) y en MOTION: cada botón, casilla, lista, regulador y entrada de menú de cada panel.

    python tools/recorrido_video.py video|podcast|motion [1366x768] [solo lo que empiece así]

De cada cosa dice qué ha pasado: el trabajo cambia (y al deshacer queda igual), se abre algo, o se ve distinto. «NADA» = botón muerto; «FALLA» = error."""
import copy
from fractions import Fraction as F
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ["PHOOTFLOW_VIDEO"] = "1"


def main(which: str = "video", size: str = "1366x768", only: str = "") -> None:
    import tests._qt_env  # noqa: F401
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractButton, QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QInputDialog, QMenu, QMessageBox
    from PySide6.QtGui import QColor, QMouseEvent, QWheelEvent

    import sound_core.mic_qt as MIC
    from captura_video_conjunto import material
    from tests.shell_frame_case import FrameCase
    from video.room import Row
    import shell_inside as IN
    opened, errors, bad, total = [], [], [], [0]
    sys.excepthook = lambda t, e, _tb: errors.append(f"{t.__name__}: {e}")
    MIC.devices = lambda: []                              # aquí no se abre ningún micrófono

    def wait(ms=60):
        end = time.time() + ms / 1000
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(.002)

    def told(name, back):
        return staticmethod(lambda *a, **k: (opened.append(name), back)[1])
    module, talk, which = which, which == "podcast", "video" if which == "podcast" else which
    home = os.path.join(tempfile.mkdtemp(), "Paseo por la costa")
    os.makedirs(home)
    clips, song = material(home)
    FrameCase.setUpClass()
    sh, f = FrameCase.sh, FrameCase.f
    f.set_on(True)
    f.set_environment("PF-VID")
    sh.resize(*map(int, size.split("x")))
    sh.switch("ws:podcast" if talk else module)
    v = sh._ws_views()["ws:podcast"].film if talk else sh.made(module)
    wait(600)
    menus = []

    class Menu(QMenu):
        """`QMenu.exec` no se deja cambiar: los menús de estos módulos se hacen con esta."""
        def exec(self, *_a):
            menus.append(self)
            self.aboutToShow.emit()
            opened.append("menú")
    for name in ("video_frame", "video.view", "video.room", "video.sound_ui", "video.timeline", "video.stage", "motion.view", "motion.timeline", "motion.stage", "motion.brought", "motion.link_ui"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "QMenu"):
            mod.QMenu = Menu
    QDialog.exec = lambda d: (opened.append(d.windowTitle() or type(d).__name__), d.close(), 0)[2]
    QMessageBox.exec = QDialog.exec
    for n in ("question", "warning", "information", "critical"):
        setattr(QMessageBox, n, told("aviso", QMessageBox.Cancel))
    QFileDialog.getOpenFileNames = told("elegir archivos", ([], ""))
    QFileDialog.getOpenFileName = QFileDialog.getSaveFileName = told("elegir archivo", ("", ""))
    QFileDialog.getExistingDirectory = told("elegir carpeta", "")
    QInputDialog.getText = told("escribir un nombre", ("", False))
    QColorDialog.getColor = told("elegir color", QColor())

    def state() -> str:
        return json.dumps({k: x for k, x in v.doc.items() if k not in ("modified", "saved")}, default=str, sort_keys=True)

    def look():
        im = sh.grab().toImage()
        return im.bits().tobytes()

    def word(w) -> str:
        if isinstance(w, Row):
            return w.bar.accessibleName()
        t = getattr(w, "text", None)
        t = t() if callable(t) else t if isinstance(t, str) else ""
        return (t or w.accessibleName() or w.toolTip() or type(w).__name__).replace("\n", " ")[:44]

    def judge(where, name, act, undo=True) -> None:
        total[0] += 1
        opened.clear()
        errors.clear()
        before, seen, n = state(), look(), v.ed.history.can_undo()
        try:
            act()
        except Exception as e:  # noqa: BLE001 - se cuenta y se sigue
            errors.append(repr(e))
        wait(120)
        after = state()
        if errors:
            out = "FALLA " + " · ".join(errors)
        elif after != before:
            out = "cambia"
            if undo and not name.endswith("nueva") and not name.endswith("nuevo"):      # empezar otro no se deshace: el de antes se queda guardado
                for _ in range(6):
                    if state() == before or not v.ed.history.can_undo():
                        break
                    v.undo()
                    wait(20)
                out += ", y deshacer lo deja igual" if state() == before else " · FALLA: deshacer no lo deja igual"
        elif opened:
            out = "abre: " + ", ".join(dict.fromkeys(opened))
        elif look() != seen:
            out = "se ve"
        else:
            out = "NADA"
        if "FALLA" in out or out == "NADA":
            bad.append(f"{where} › {name}: {out}")
        print(f"  {where:26} {name:44} {out}", flush=True)

    def until(fn, s=240) -> bool:
        end = time.time() + s
        while time.time() < end and not fn():
            wait(50)
        return bool(fn())

    base, sel = {}, {}

    def reset(page, part="", choose=None) -> None:
        if not v.isVisible():                             # se había ido a otro módulo
            sh.switch(module)
            wait(200)
        if state() != base["state"]:
            v.open_doc(copy.deepcopy(base["doc"]))
            wait(150)
        if hasattr(v, "set_part") and part:
            v.set_part(part)
        if choose:
            v.tl.choose(choose)
        v.player.stop()
        v.player.seek(1)
        if v.open_page != page:
            v.show_page(page)
        wait(60)

    def inside(box, where, page, part="", choose=None) -> None:
        if not where.startswith(only):
            return
        reset(page, part, choose)
        for w in box().findChildren(QAbstractButton):    # lo que solo lleva dibujo dice qué es
            say = getattr(w, "text", "")
            say = say() if callable(say) else say
            if w.isVisible() and len(str(say or "").strip()) < 2 and not (w.toolTip() or w.accessibleName()):
                bad.append(f"{where} › {type(w).__name__} {w.objectName()} {w.width()}x{w.height()}: sin nombre")
        kinds = [w for w in box().findChildren(QAbstractButton) + box().findChildren(QComboBox) + box().findChildren(Row) + box().findChildren(IN.Slider)
                 if w.isVisible() and w.isEnabled() and not isinstance(w.parent(), QComboBox)]
        names = [(type(w).__name__, word(w), i) for i, w in enumerate(kinds)]
        for _k, name, i in names:
            reset(page, part, choose)
            now = [w for w in box().findChildren(QAbstractButton) + box().findChildren(QComboBox) + box().findChildren(Row) + box().findChildren(IN.Slider)
                   if w.isVisible() and w.isEnabled() and not isinstance(w.parent(), QComboBox)]
            if i >= len(now) or word(now[i]) != name:
                now = [w for w in now if word(w) == name] or [None]
                w = now[0]
            else:
                w = now[i]
            if w is None:
                print(f"  {where:26} {name:44} ya no está")
                continue
            if name in ("×", "Cerrar") or w.objectName() == "mcClose":
                judge(where, name, lambda w=w: QTest.mouseClick(w, Qt.LeftButton))
                continue
            if isinstance(w, QComboBox):
                if w.count() > 1:
                    judge(where, "lista " + name, lambda w=w: (w.setCurrentIndex((w.currentIndex() + 1) % w.count()), w.activated.emit(w.currentIndex())))
            elif isinstance(w, (Row, IN.Slider)):
                bar = getattr(w, "bar", w)

                def slide(bar=bar):
                    lo, hi, now = (bar.lo, bar.hi, bar.value()) if isinstance(bar, IN.Slider) else (bar.minimum(), bar.maximum(), bar.value())
                    k = (now - lo) / ((hi - lo) or 1)
                    at = lambda k: QPointF(9 + (bar.width() - 18) * k, bar.height() / 2 if not isinstance(bar, IN.Slider) else bar.height() - 10)
                    to = .75 if k < .5 else .25
                    for kind, x, b, bs in ((QMouseEvent.MouseButtonPress, k, Qt.LeftButton, Qt.LeftButton), (QMouseEvent.MouseMove, (k + to) / 2, Qt.NoButton, Qt.LeftButton),
                                           (QMouseEvent.MouseMove, to, Qt.NoButton, Qt.LeftButton), (QMouseEvent.MouseButtonRelease, to, Qt.LeftButton, Qt.NoButton)):
                        QApplication.sendEvent(bar, QMouseEvent(kind, at(x), bar.mapToGlobal(at(x)), b, bs, Qt.NoModifier))
                        wait(15)
                judge(where, "regulador " + name, slide)
            else:
                p = QPoint(10, w.height() // 2) if isinstance(w, QCheckBox) else w.rect().center()
                judge(where, name, lambda w=w, p=p: QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, p))

    def drag(w, a, b, keys=Qt.NoModifier, drop=True) -> None:
        for kind, k, bt, bs in ((QMouseEvent.MouseButtonPress, 0, Qt.LeftButton, Qt.LeftButton), *((QMouseEvent.MouseMove, i / 6, Qt.NoButton, Qt.LeftButton) for i in range(1, 7)),
                                (QMouseEvent.MouseButtonRelease, 1, Qt.LeftButton, Qt.NoButton)):
            if drop or kind != QMouseEvent.MouseButtonRelease:
                at = QPointF(a) + (QPointF(b) - QPointF(a)) * k
                QApplication.sendEvent(w, QMouseEvent(kind, at, QPointF(w.mapToGlobal(at)), bt, bs, keys))
                wait(12)

    def wheel(w, at, steps=1, keys=Qt.NoModifier) -> None:
        QApplication.sendEvent(w, QWheelEvent(QPointF(at), QPointF(w.mapToGlobal(at)), QPoint(), QPoint(0, 120 * steps), Qt.NoButton, keys, Qt.NoScrollPhase, False))

    def by_hand() -> None:
        """El lienzo, la línea de tiempo y la pantalla completa, con el ratón y las teclas."""
        import video.model as M
        s, tl = v.stage, v.tl

        def box(cid):
            return next(tl.box(c, y, h) for t, y, h in tl.rows() for c in t["clips"] if c["id"] == cid)

        def go(where, name, who, act, t=1, undo=True) -> None:
            if where.startswith(only):
                reset("", "cut", sel[who])
                v.player.seek(t)
                wait(150)
                judge(where, name, act, undo)
        title = lambda: s.title_box(M.find(v.doc, sel["text"])[2])
        moving = lambda: s.motion_box(M.find(v.doc, sel["motion"])[2])
        go("Lienzo", "llevar el texto a otro sitio", "text", lambda: drag(s, title().center(), title().center() - QPointF(60, 70)))
        go("Lienzo", "tirar de la esquina del texto", "text", lambda: drag(s, title().bottomRight(), title().bottomRight() + QPointF(40, 20)))
        go("Lienzo", "llevar la animación a otro sitio", "motion", lambda: drag(s, moving().center(), moving().center() + QPointF(70, 40)), 6)
        go("Lienzo", "tirar de la esquina de la animación", "motion", lambda: drag(s, moving().bottomRight(), moving().center() + QPointF(90, 50)), 6)
        go("Lienzo", "rueda: acercar", "video", lambda: wheel(s, s.picture().center(), 2))
        go("Lienzo", "doble clic: abre su panel", "video", lambda: QTest.mouseDClick(s, Qt.LeftButton, Qt.NoModifier, s.picture().center().toPoint()))

        def left():
            drag(s, title().center(), title().center() - QPointF(60, 70), drop=False)
            v._esc()
            opened.append("se deja" if state() == base["state"] else "FALLA: no se deja")
        go("Lienzo", "Esc a media: se queda como estaba", "text", left)
        a = lambda: box(sel["photo"])
        go("Línea de tiempo a mano", "arrastrar un trozo delante", "photo", lambda: drag(tl, a().center(), box(sel["video"]).topLeft() + QPointF(5, 15)))
        go("Línea de tiempo a mano", "tirar del borde de salida", "photo", lambda: drag(tl, QPointF(a().right() - 2, a().center().y()), QPointF(a().right() - 45, a().center().y())))
        go("Línea de tiempo a mano", "tirar del borde de entrada", "photo", lambda: drag(tl, QPointF(a().left() + 2, a().center().y()), QPointF(a().left() + 45, a().center().y())))
        go("Línea de tiempo a mano", "llevar un texto más tarde", "text", lambda: drag(tl, box(sel["text"]).center(), box(sel["text"]).center() + QPointF(60, 0)))
        go("Línea de tiempo a mano", "pinchar en la regla: va ahí", "photo", lambda: QTest.mouseClick(tl, Qt.LeftButton, Qt.NoModifier, QPoint(int(tl.x(F(9))), 8)))
        go("Línea de tiempo a mano", "Ctrl+rueda: acercar", "photo", lambda: wheel(tl, a().center(), 2, Qt.ControlModifier))
        go("Línea de tiempo a mano", "Supr: quitar lo elegido", "photo", lambda: (v.activateWindow(), v.setFocus(), QTest.keyClick(v, Qt.Key_Delete)))

        def dropped():
            drag(tl, a().center(), box(sel["video"]).topLeft() + QPointF(5, 15), drop=False)
            v._esc()
            opened.append("se deja" if state() == base["state"] else "FALLA: no se deja")
        go("Línea de tiempo a mano", "Esc a media: se queda como estaba", "photo", dropped)
        if "Pantalla completa".startswith(only):
            reset("", "cut", sel["photo"])

            def full(act, name, ok):
                if v.full is None:
                    v.b_full.click()
                    wait(300)
                judge("Pantalla completa", name, lambda: (act(), wait(150), opened.append("bien" if ok() else "FALLA")))
                if not ok():
                    bad.append(f"Pantalla completa › {name}")
            full(lambda: None, "abrir", lambda: v.full is not None and v.full.isVisible())
            full(lambda: QTest.keyClick(v.full, Qt.Key_Space), "Espacio: ver", lambda: v.player.playing)
            full(lambda: QTest.keyClick(v.full, Qt.Key_Space), "Espacio: parar", lambda: not v.player.playing)
            t = v.player.t
            full(lambda: QTest.keyClick(v.full, Qt.Key_Right), "flecha: imagen siguiente", lambda: v.player.t > t)
            full(lambda: QTest.keyClick(v.full, Qt.Key_Escape), "Esc: volver", lambda: v.full is None)
            full(lambda: QTest.mouseDClick(v.full, Qt.LeftButton, Qt.NoModifier, v.full.rect().center()), "doble clic: volver", lambda: v.full is None)

    def menu(where, open_it, page="", part="", choose=None) -> None:
        if not where.startswith(only):
            return
        reset(page, part, choose)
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
            reset(page, part, choose)
            menus.clear()
            open_it()
            m = menus[-1]
            for i in path[:-1]:
                m = m.actions()[i].menu()
                m.aboutToShow.emit()
            judge(where, name[:44], m.actions()[path[-1]].trigger)

    if talk:
        import video.media as MD
        import video.podcast_ui as PU
        from tests import podcast_media as PM
        got, probe = PM.make(home), MD.probe
        PM.cached(v.cfg, got)
        MD.probe = lambda p: (lambda r: dict(r, sound=True) if r["kind"] == "video" else r)(probe(p))      # las dibujadas no llevan sonido: está en la caché
        v.set_part("pod")
        v.pod.start([(k, who, p) for (k, who), p in zip((("cam", "Ana"), ("cam", "Leo"), ("cam", ""), ("mic", "Ana"), ("mic", "Leo")), got["cams"] + got["mics"])])
        end = time.time() + 90
        while v.pod.work is not None and time.time() < end:
            wait(50)
    elif which == "video":
        import motion.ops as MO
        import video.model as M
        v.add_files([*clips, song])
        wait(1500)
        import motion.model as MM
        import motion.store as MST
        art = MM.new_project("Rótulo")
        MO.add_text(art, "Cala Azul")
        MST.STORE.save(v.cfg, art)
        v.player.seek(5)
        v.add_motion(MST.STORE.path_of(v.cfg, art["id"]))
        wait(300)
        sel["motion"] = v.tl.sel
        v.player.seek(0)
        v.press("text")
        wait(300)
        row = M.main_track(v.doc)["clips"]
        sel.update(photo=row[1]["id"], video=row[0]["id"], text=next(c["id"] for t in M.tracks(v.doc, "title") for c in t["clips"] if "text" in c), song=M.tracks(v.doc, "audio")[0]["clips"][0]["id"])
    else:
        import motion.ops as MO
        v.bring([clips[1]])
        wait(1500)
        v.act("Texto", MO.add_text, "Un día en la costa")
        v.act("Forma", MO.add_shape, "rect", fill="#3090E0")
        ids = [c["id"] for c in v.doc["layers"]]
        v.act("Entrada", MO.set_move, [ids[1]], "in", "slide")
        for t in (0, 1, 2):
            v.act("Punto", lambda d, t=t: (MO.add_key(d, ids[2], "size", F(t)), True)[1])
        sel.update(photo=[ids[0]], text=[ids[1]], shape=[ids[2]])
    v.undo()                                              # ida y vuelta: las cuentas, escritas como las escribe el historial
    v.redo()
    base.update(doc=copy.deepcopy(v.doc), state=state())
    panel = lambda: v.mc.panel
    if talk:
        for page in PU.PAGES:
            inside(panel, v.PANELS[page], page, "pod")
        inside(lambda: v.pod.column, "Cámaras (columna)", "", "pod")
        inside(lambda: v.pod.offer, "Propuesta", "", "pod")
        inside(lambda: v.line, "Línea de tiempo", "", "pod")
        inside(lambda: v.mc.bar, "Barra Podcast", "", "pod")
        menu("Menú Más", lambda: v.mc.press("more"), "", "pod")
        d = PU.Setup(v, v.pod.rows())
        for b in d.findChildren(QAbstractButton):
            if b.isEnabled() and not isinstance(b.parent(), QComboBox) and b is not d.go:
                judge("Elegir archivos", word(b), lambda b=b: (b.click(), opened.append("la lista cambia") if word(b) == "×" and len(d.items) < 5 else None))
        judge("Elegir archivos", "Poner a la vez", lambda: (d.done(0), v.pod.start(d.rows()), until(lambda: v.pod.work is None)), undo=False)
    elif which == "video":
        for where, page, part, who in (("Trozo (foto)", "clip", "cut", "photo"), ("Trozo (vídeo)", "clip", "cut", "video"), ("Trozo (animación)", "clip", "cut", "motion"), ("Texto", "text", "cut", "text"), ("Paso", "step", "cut", "photo"),
                                       ("Color", "color", "cut", "photo"), ("Volumen", "sound", "sound", "song"), ("Grabar", "record", "sound", "song"), ("Pistas", "mix", "sound", "song"),
                                       ("Limpiar", "clean", "sound", "song"), ("Nivel", "level", "sound", "song")):
            inside(panel, where, page, part, sel[who])
        for key in ("add", "format", "more"):
            menu("Menú " + key, lambda key=key: v.mc.press(key), "", "cut", sel["photo"])
        inside(lambda: v, "Línea de tiempo (Montar)", "", "cut", sel["photo"])
        inside(lambda: v, "Línea de tiempo (Sonido)", "", "sound", sel["song"])
        by_hand()
        inside(lambda: v.mc.bar, "Barra Montar", "", "cut", sel["photo"])
        inside(lambda: v.mc.bar, "Barra Sonido", "", "sound", sel["song"])
    else:
        for where, page, who in (("Texto", "text", "text"), ("Forma", "shape", "shape"), ("Movimiento", "move", "text"), ("Puntos", "keys", "shape"), ("Curva", "ease", "shape"),
                                 ("Duración", "time", "text"), ("Al Editor", "editor", "text")):
            inside(panel, where, page, "", sel[who])
        for key in ("add", "bg", "more"):
            menu("Menú " + key, lambda key=key: v.mc.press(key), "", "", sel["shape"])
        menu("Menú de la capa", lambda: v.layer_menu(QPoint(400, 400)), "", "", sel["shape"])
        menu("Exportar", v.export, "", "", sel["shape"])
        inside(lambda: v, "Línea de tiempo", "", "", sel["shape"])
        inside(lambda: v.mc.bar, "Barra", "", "", sel["shape"])
    def check(name, ok, more="") -> None:
        total[0] += 1
        print(f"  {'Archivo':26} {name:44} {'bien' if ok else 'FALLA'} {more}", flush=True)
        if not ok:
            bad.append(f"Archivo › {name}: FALLA {more}")

    if "Archivo".startswith(only):
        reset("", "pod" if talk else "cut")
        v.act("Fondo" if which == "motion" else "Nombre", (lambda d: d.update(bg="#204060") or True) if which == "motion" else (lambda d: d.update(name="Un día en la costa") or True))
        now, ext = state(), os.path.splitext(v.path or "")[1]
        check("guardar", v.save(), v.path and os.path.basename(v.path))
        path, ext = v.path, os.path.splitext(v.path)[1]
        v.open_doc(sys.modules[v.STORE.__class__.__module__].M.new_project()) if hasattr(sys.modules[v.STORE.__class__.__module__], "M") else v.mc.view.fill_name
        wait(300)
        check("otro abierto, vacío", not v.has())
        check("volver a abrir el de antes", v.open_path(path) and state() == now)
        wait(600)
        if talk:
            check("la charla, a Montar", v.to_montar())
            w = sh.made("video")
            check("… y se ve allí", w is not None and w.isVisible() and w.has() and w.doc["id"] == "charla-" + v.doc["id"])
            check("… y vuelta a la charla", w.to_podcast() and v.isVisible() and v.path == path)
            wait(400)
        broken = os.path.join(home, "roto" + ext)
        with open(broken, "w") as q:
            q.write("{esto no es un trabajo")
        now = state()
        check("abrir uno dañado: lo dice y no pasa nada", not v.open_path(broken) and state() == now, v.l_notice.text())
        for how, end in ((("", ".mp4"),) if which == "video" else (("mp4", ".mp4"), ("mov", ".mov"), ("png", ""))):
            out = os.path.join(home, "salida" + how + end)
            had = set(os.listdir(home))
            v.export_to(out, *([how] if how else []))
            half = until(lambda: v.job is None or v.job.progress > .02, 60)
            v.b_notice.click() if v.job is not None else None
            until(lambda: v.job is None, 60)
            left = [n for n in os.listdir(home) if n not in had]
            check(f"exportar {how or 'mp4'} y cancelar", half and not left, str(left or ""))
            v.export_to(out, *([how] if how else []))
            done = until(lambda: v.job is None)
            size_of = sum(os.path.getsize(os.path.join(out, n)) for n in os.listdir(out)) if os.path.isdir(out) else os.path.getsize(out) if os.path.exists(out) else 0
            check(f"exportar {how or 'mp4'} entero", done and size_of > 10000, f"{size_of // 1024} kB · {v.l_notice.text()}")
        v.export_to(os.path.join(home, "no", "existe", "x.mp4"))
        until(lambda: v.job is None, 60)
        check("exportar a una carpeta que no existe: la hace", os.path.isfile(os.path.join(home, "no", "existe", "x.mp4")), v.l_notice.text())
    print(f"\n{which} {size}: {total[0]} cosas pulsadas, {len(bad)} por mirar")
    for b in bad:
        print("  ·", b)
    sys.stdout.flush()
    try:
        import aislar
        aislar._finish()
    except Exception:  # noqa: BLE001 - no estaba aislado
        pass
    os._exit(1 if bad else 0)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception:  # noqa: BLE001 - `main` se queda con los avisos de error: el suyo, aquí
        import traceback
        traceback.print_exc()
        os._exit(2)
