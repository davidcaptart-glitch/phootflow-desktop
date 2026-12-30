"""Los avisos y las ventanas de VIDEO y MOTION, uno por uno: hacerlo, cancelarlo y que falle. Completa `recorrido_video.py`, que solo los abre.

    python tools/recorrido_avisos.py video|motion [1366x768]

Cada línea dice «bien» o «FALLA». Todo dibujado aquí."""
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ["PHOOTFLOW_VIDEO"] = "1"


def main(which: str = "video", size: str = "1366x768") -> None:
    import tests._qt_env  # noqa: F401
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QColor, QMouseEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractButton, QApplication, QColorDialog, QDialog, QFileDialog, QInputDialog, QMessageBox

    import sound_core.mic_qt as MIC
    from captura_video_conjunto import material
    from tests.shell_frame_case import FrameCase
    from tests.test_motion_link import logo, poster
    import free_export_ui as FEU
    import graphics_engine as G
    import video.model as M
    import vector_model as VM
    MIC.devices = lambda: []
    errors, bad, total, asked = [], [], [0], []
    sys.excepthook = lambda t, e, _tb: errors.append(f"{t.__name__}: {e}")
    say = {"box": QMessageBox.Cancel, "open": "", "save": "", "text": ("", False), "color": QColor()}

    def wait(ms=60):
        end = time.time() + ms / 1000
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(.002)

    def until(fn, s=90):
        end = time.time() + s
        while time.time() < end and not fn():
            wait(30)
        return bool(fn())

    def answer(key, wrap=lambda x: x):
        return staticmethod(lambda *a, **k: (asked.append(key), wrap(say[key]() if callable(say[key]) else say[key]))[1])
    for n in ("question", "warning", "information", "critical"):
        setattr(QMessageBox, n, answer("box"))
    QFileDialog.getOpenFileName = answer("open", lambda p: (p, ""))
    QFileDialog.getOpenFileNames = answer("open", lambda p: ([p] if p else [], ""))
    QFileDialog.getSaveFileName = answer("save", lambda p: (p, ""))
    QInputDialog.getText, QColorDialog.getColor = answer("text"), answer("color")
    picked = [False]
    QInputDialog.getItem = staticmethod(lambda _p, _t, _l, items, *a: (asked.append("item"), (items[0], picked[0]))[1])
    QDialog.exec = lambda d: (asked.append("ventana"), d.show(), wait(300), QTest.keyClick(d, Qt.Key_Escape), wait(60), d.isVisible() and errors.append("Esc no cierra"), d.close(), 0)[-1]

    def check(name, ok, more="") -> None:
        total[0] += 1
        ok = bool(ok) and not errors
        text = " · ".join(filter(None, [str(more), *errors]))
        errors.clear()
        print(f"  {name:62} {'bien' if ok else 'FALLA'} {text}", flush=True)
        if not ok:
            bad.append(f"{name}: {text}")

    home = os.path.join(tempfile.mkdtemp(), "Paseo por la costa")
    os.makedirs(home)
    clips, song = material(home)
    FrameCase.setUpClass()
    sh, f = FrameCase.sh, FrameCase.f
    f.set_on(True)
    f.set_environment("PF-VID")
    sh.resize(*map(int, size.split("x")))
    at = lambda n: os.path.join(home, n)

    # ------------------------------------------------------------- MOTION
    sh.switch("motion")
    m = sh.made("motion")
    wait(500)
    state = lambda v: json.dumps({k: x for k, x in v.doc.items() if k not in ("modified", "saved")}, default=str, sort_keys=True)

    def same(name, v, fn):
        """Se cancela y no cambia nada."""
        before = state(v)
        asked.clear()
        fn()
        wait(120)
        check(name, asked and state(v) == before)

    def undoes(name, v, fn, ok=lambda: True):
        before = state(v)
        fn()
        wait(150)
        changed = state(v) != before and ok()
        v.undo()
        wait(80)
        check(name, changed and state(v) == before, "" if changed else "no ha cambiado")
        v.redo()
    def exporting(v, out, start, word):
        had = set(os.listdir(home))
        start()
        told = until(lambda: v.job is not None and v.job.progress > .02, 60)
        text = v.l_notice.text()
        say["box"] = QMessageBox.No
        stay = not v.may_close()
        say["box"] = QMessageBox.Cancel
        QTest.mouseClick(v.b_notice, Qt.LeftButton)
        until(lambda: v.job is None, 40)
        wait(200)
        check(f"{word} · Exportar en marcha: cuenta, y al cerrar pregunta", told and "%" in text and stay, text)
        check(f"{word} · … Cancelar no deja restos", set(os.listdir(home)) == had, set(os.listdir(home)) - had or "")
        start()
        until(lambda: v.job is not None and v.job.progress > .02, 60)
        say["box"] = QMessageBox.Yes
        go = v.may_close()
        v.drop_job()
        say["box"] = QMessageBox.Cancel
        wait(300)
        check(f"{word} · … cerrar diciendo que sí lo para", go and v.job is None and set(os.listdir(home)) == had)
        v._sync()
        blocked = os.path.join(home, "un archivo")
        open(blocked, "w").close()
        v.export_to(os.path.join(blocked, "x.mp4"), *(["mp4"] if word == "Motion" else []))
        until(lambda: v.job is None, 60)
        check(f"{word} · Exportar donde no se puede: lo dice", v.notice.isVisible() and "⚠" in v.l_notice.text(), v.l_notice.text())
        os.remove(blocked)
        v._said = None
        v._sync()
    if which == "motion":
        m.new_text("Hola")
        m.new_shape("rect")
        wait(200)
        lid = m.doc["layers"][-1]["id"]
        m.tl.choose([lid])
        name_layer = lambda: m.rename_layer(lid)
        same("Motion · Nombre de la capa, cancelar", m, name_layer)
        say["text"] = ("Cartela", True)
        undoes("Motion · Nombre de la capa, poner", m, name_layer)
        say["text"] = ("", False)
        m.show_page("shape")
        ink = [b for b in m.page["shape"].findChildren(QAbstractButton) if b.isVisible() and b.isEnabled()]

        def colour():
            for b in ink:
                asked.clear()
                QTest.mouseClick(b, Qt.LeftButton)
                wait(60)
                if "color" in asked:
                    return
        same("Motion · Color, cancelar", m, colour)
        say["color"] = QColor("#22AA66")
        undoes("Motion · Color, poner", m, colour)
        say["color"] = QColor()
        d = logo()
        d["artboards"].append(dict(d["artboards"][0], id="otra", name="Reverso", x=600))
        vec = VM.save(d, at("Logo.pfvector"))
        G.save(poster(), home)
        design = at("cartel.json")
        svg = at("sol.svg")
        draw = lambda r: open(svg, "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200"><circle cx="100" cy="100" r="{r}" fill="#FFC36B"/></svg>')
        draw(80)
        same("Motion · Elegir mesa al traer un dibujo, cancelar", m, lambda: m.bring([vec]))
        picked[0] = True
        for word, path in (("un dibujo de Vector, la mesa elegida", vec), ("un SVG", svg), ("un diseño de Graphics", design)):
            n = len(m.doc["layers"])
            m.bring([path])
            check(f"Motion · Traer {word}", until(lambda: len(m.doc["layers"]) > n, 30), m.l_notice.text() if m.notice.isVisible() else "")
            m.undo()
            gone = len(m.doc["layers"]) == n
            m.redo()
            check("Motion · … y se deshace", gone and len(m.doc["layers"]) > n)
        broken = at("roto.svg")
        open(broken, "w").write("<svg")
        before = state(m)
        m.bring([broken])
        until(lambda: m.work is None, 20)
        wait(200)
        check("Motion · Traer uno dañado: lo dice y no pasa nada", state(m) == before and m.notice.isVisible(), m.l_notice.text())
        QTest.mouseClick(m.b_notice, Qt.LeftButton)
        wait(100)
        draw(40)
        os.utime(svg, (time.time() + 5,) * 2)
        m.look()
        check("Motion · Original cambiado: lo dice", until(lambda: m.notice.isVisible() and "ha cambiado" in m.l_notice.text(), 20), m.l_notice.text())
        before = state(m)
        QTest.mouseClick(m.b_later, Qt.LeftButton)
        wait(150)
        check("Motion · … «Ahora no» lo deja como estaba", not m.notice.isVisible() and state(m) == before)
        draw(60)
        os.utime(svg, (time.time() + 9,) * 2)
        m.look()
        until(lambda: m.notice.isVisible(), 20)
        QTest.mouseClick(m.b_notice, Qt.LeftButton)
        check("Motion · … «Actualizar» lo cambia", until(lambda: state(m) != before, 20))
        wait(400)
        m.undo()
        check("Motion · … y se deshace de una vez", state(m) == before)
        m.later.clear() if hasattr(m, "later") else None
        draw(40)
        m.look()
        wait(400)
        if m.notice.isVisible() and m.b_later.isVisible():
            QTest.mouseClick(m.b_later, Qt.LeftButton)
        photo = at("suelta.jpg")
        shutil.copy(clips[1], photo)
        m.bring([photo])
        until(lambda: photo in m._photos().values() and m.ready.get(photo), 20)
        os.rename(photo, photo + ".fuera")
        m.look()
        wait(300)
        check("Motion · Foto perdida: lo dice", "No se encuentra" in m.l_notice.text(), m.l_notice.text())
        same("Motion · … Buscar y cancelar", m, lambda: QTest.mouseClick(m.b_notice, Qt.LeftButton))
        say["open"] = photo + ".jpg"
        os.rename(photo + ".fuera", photo + ".jpg")
        QTest.mouseClick(m.b_notice, Qt.LeftButton)
        check("Motion · … Buscar y encontrarla", until(lambda: "No se encuentra" not in m.l_notice.text() and m.ready.get(photo + ".jpg"), 20))
        say["open"] = ""
        m.set_name("Rótulo")
        m.save()
        orig = m.path

        exporting(m, at("m.mp4"), lambda: m.export_to(at("m.mp4"), "mp4"), "Motion")

    else:
        m.new_text("Hola")
        m.set_name("Rótulo")
        m.save()
        orig = m.path
        # ------------------------------------------------------------- VIDEO
        sh.switch("video")
        v = sh.made("video")
        wait(500)
        v.set_part("cut")
        same("Video · Hacer un vídeo con una sesión, cancelar", v, lambda: v.make_from_session(home))
        same("Video · Elegir de Library, cancelar", v, v.make_from_library)
        same("Video · Añadir archivos, cancelar", v, v.from_disk)
        v.add_files([*clips, song])
        wait(1500)
        before = state(v)
        v.rename()
        wait(100)
        QTest.keyClicks(f.renaming, "Otro")
        QTest.keyClick(f.renaming, Qt.Key_Escape)
        wait(100)
        check("Video · Nombre, cancelar con Esc", state(v) == before)
        v.rename()
        wait(100)
        f.renaming.setText("Un día")
        QTest.keyClick(f.renaming, Qt.Key_Return)
        wait(100)
        check("Video · Nombre, poner", v.doc["name"] == "Un día")
        v.press("text")
        wait(200)
        v.undo()                                          # ida y vuelta: los tiempos, escritos como los escribe el historial
        v.redo()
        v.tl.choose(M.tracks(v.doc, "title")[0]["clips"][0]["id"])
        same("Video · Color de la letra, cancelar", v, v._ink_color)
        say["color"] = QColor("#22AA66")
        undoes("Video · Color de la letra, poner", v, v._ink_color)
        # pantalla completa
        v.show_page("")
        b = v.b_full
        QTest.mouseClick(b, Qt.LeftButton)
        wait(300)
        full = v.full
        check("Video · Pantalla completa, con el botón", full is not None and full.isVisible() and full.size() == v.screen().size() and not full.grab().toImage().isNull())
        t = v.player.t
        QTest.keyClick(full, Qt.Key_Right)
        wait(100)
        check("Video · … la flecha mueve una imagen", v.player.t > t)
        QTest.keyClick(full, Qt.Key_Space)
        go = until(lambda: v.player.playing, 5)
        wait(500)
        QTest.keyClick(full, Qt.Key_Space)
        wait(150)
        check("Video · … Espacio ve y para", go and not v.player.playing)
        full.busy = True
        full._rest()
        QApplication.sendEvent(full, QMouseEvent(QMouseEvent.MouseMove, QPointF(300, 300), full.mapToGlobal(QPointF(300, 300)), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
        wait(80)
        check("Video · … los mandos vuelven al mover el ratón", full.busy)
        QTest.keyClick(full, Qt.Key_Escape)
        wait(200)
        check("Video · … Esc vuelve", v.full is None)
        v.full_screen()
        wait(200)
        QTest.mouseDClick(v.full, Qt.LeftButton, Qt.NoModifier, QPoint(400, 300))
        wait(200)
        check("Video · … doble clic vuelve", v.full is None)
        # animación de Motion
        v.player.seek(1)
        clip = v.add_motion(orig)
        wait(400)
        check("Video · Poner una animación abre su panel", clip and v.open_page == "clip" and v.picked()[0] == "motion")
        before = state(v)
        m.new_text("Más")
        m.save()
        v.look_motions()
        wait(200)
        check("Video · Animación cambiada: lo dice", "ha cambiado en Motion" in v.l_notice.text(), v.l_notice.text())
        QTest.mouseClick(v.b_later, Qt.LeftButton)
        wait(100)
        check("Video · … «Ahora no» la deja", not v.notice.isVisible() and state(v) == before)
        v.later.clear()
        v._sync()
        wait(50)
        undoes("Video · … «Actualizar» la cambia y se deshace", v, lambda: QTest.mouseClick(v.b_notice, Qt.LeftButton))
        wait(200)
        os.rename(orig, orig + ".x")
        v.look_motions()
        wait(200)
        check("Video · Animación borrada en Motion: sigue con su copia", not M.missing(v.doc), v.l_notice.text() if v.notice.isVisible() else "")
        os.rename(orig + ".x", orig)
        # archivo perdido
        v.save()
        lost, back = clips[1], clips[1] + ".jpg"
        os.rename(lost, back)
        v.open_doc(M.clone(v.doc))
        wait(500)
        check("Video · Archivo perdido: lo dice", "No se encuentra" in v.l_notice.text(), v.l_notice.text())
        same("Video · … Buscar y cancelar", v, lambda: QTest.mouseClick(v.b_notice, Qt.LeftButton))
        before = state(v)
        say["open"] = song
        QTest.mouseClick(v.b_notice, Qt.LeftButton)
        wait(300)
        check("Video · … elegir uno que no vale: lo dice y no cambia", state(v) == before and v.notice.isVisible(), v.l_notice.text())
        v._said = None
        v._sync()
        asked.clear()
        v.export()
        wait(100)
        check("Video · … exportar sin él: lo dice", "save" not in asked and "No se encuentra" in v.l_notice.text(), v.l_notice.text())
        v._said = None
        v._sync()
        say["open"] = back
        undoes("Video · … Buscar y encontrarlo", v, lambda: QTest.mouseClick(v.b_notice, Qt.LeftButton), lambda: not v.lost)
        say["open"] = ""
        wait(200)
        check("Video · … ya no avisa", not v.lost, v.l_notice.text() if v.notice.isVisible() else "")
        # versión gratuita
        was = FEU.FE.notice
        FEU.FE.notice = lambda env: "Versión gratuita de Video: el vídeo sale como mucho a 1280 px."
        FEU._told.clear()
        seen = []
        FEU.ask_fn = lambda title, text, buttons: (seen.append(text), -1)[1]
        asked.clear()
        v.export()
        check("Video · Versión gratuita, cancelar: no sigue", seen and "save" not in asked)
        FEU.ask_fn = lambda title, text, buttons: (seen.append(text), 0)[1]
        v.export()
        v.export()
        check("Video · … seguir: pide dónde, y no lo repite", len(seen) == 2 and asked.count("save") == 2, len(seen))
        FEU.FE.notice, FEU.ask_fn = was, None
        same("Video · Llevar el montaje a otro programa, cancelar", v, v.export_edit)
        same("Video · Exportar, cancelar al elegir dónde", v, v.export)
        exporting(v, at("v.mp4"), lambda: v.export_to(at("v.mp4")), "Video")
        # lienzo y línea de tiempo
        v.set_part("cut")
        v.show_page("")
        row = M.main_track(v.doc)["clips"]
        v.tl.fit()
        v.tl.choose(row[1]["id"])
        wait(200)
        v.new_doc()
        wait(300)
        check("Video · Vacío: dice por dónde empezar y no deja botones que no valen", v.start.isVisible() and not v.b_play.isEnabled() and not v.b_full.isEnabled())
        v.full_screen()
        check("Video · … sin vídeo no hay pantalla completa", v.full is None)
    print(f"\n{which} {size}: {total[0]} comprobaciones, {len(bad)} por mirar")
    for b in bad:
        print("  ·", b)
    sys.stdout.flush()
    import aislar
    aislar._finish()
    os._exit(1 if bad else 0)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception:  # noqa: BLE001 - `main` se queda con los avisos de error: el suyo, aquí
        import traceback
        traceback.print_exc()
        os._exit(2)
