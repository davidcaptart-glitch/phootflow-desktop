"""Las ventanas y menús que se abren desde Video, Sonido y Motion con el marco nuevo, una por imagen, con material dibujado.

    python tools/captura_video_ventanas.py <carpeta> [mouse|touch|pen]
    python tools/captura_video_ventanas.py hoja <antes> <ahora> <salida.png>       # las dos carpetas, lado a lado"""
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ["PHOOTFLOW_VIDEO"] = "1"


def main(out: str, how: str = "mouse") -> None:
    import tests._qt_env  # noqa: F401
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMenu

    import motion.ops as MO
    import video.model as M
    from captura_video_conjunto import material
    from tests.shell_frame_case import FrameCase
    os.makedirs(out, exist_ok=True)

    def wait(ms):
        end = time.time() + ms / 1000
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(.003)

    def grab(name, fn):
        """Abre algo que espera respuesta, lo fotografía y lo cierra sin aceptar."""
        left = [40]

        def look():
            w = QApplication.activePopupWidget() or QApplication.activeModalWidget()
            if w is None:
                left[0] -= 1
                return left[0] and QTimer.singleShot(100, look)
            wait(500)
            w.grab().save(os.path.join(out, name + ".png"))
            print(f"{name:14} {type(w).__name__:18} {w.width()}×{w.height()} vestida: {bool(w.property('inTone')) or w.property('inWas') is not None}")
            left[0] = 0
            w.close() if isinstance(w, QMenu) else w.reject() if isinstance(w, QDialog) else w.close()
        QTimer.singleShot(150, look)
        try:
            fn()
        except Exception as e:
            print(name, "ERROR", repr(e))
        wait(100)

    def page(name, v, key):
        v.show_page(key)
        wait(350)
        sc = v.mc.scroll
        v.mc.panel.grab().save(os.path.join(out, name + ".png"))
        print(f"{name:14} panel              {v.mc.panel.width()}×{v.mc.panel.height()} falta: {sc.verticalScrollBar().maximum()} px")

    home = tempfile.mkdtemp()
    ses = os.path.join(home, "Paseo inventado")
    os.makedirs(ses)
    clips, song = material(ses)
    FrameCase.setUpClass()
    sh, f = FrameCase.sh, FrameCase.f
    f.set_on(True)
    f.set_environment("PF-VID")
    sh.menus.input.set_mode(how, emit=True)
    sh.resize(1366, 768)
    sh.switch("video")
    v = sh.made("video")
    wait(400)
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
    grab("sesiones", v.session_menu)
    grab("hacer", lambda: v.make_from_session(ses))
    from library.catalog import Catalog
    try:
        with Catalog(v.cfg) as cat:
            for p in clips:
                cat.add_file(p)
    except Exception as e:
        print("library sin fotos:", repr(e))
    grab("library", v.make_from_library)
    v.add_files([*clips, song])
    wait(900)
    row = M.main_track(v.doc)["clips"]
    v.tl.choose(row[1]["id"])
    grab("anadir", lambda: v.mc.press("add"))
    grab("formato", lambda: v.mc.press("format"))
    grab("mas", lambda: v.mc.press("more"))
    grab("nombre", v.rename)
    for key in ("clip", "step", "color"):
        page("p_" + key, v, key)
    grab("lista", lambda: (v.look.showPopup(), wait(700)))
    v.press("text")
    wait(300)
    page("p_text", v, "text")
    grab("letras", lambda: (v.font_box.showPopup(), wait(700)))
    grab("color", v._ink_color)
    v.set_part("sound")
    song_id = M.tracks(v.doc, "audio")[0]
    v.tl.choose(song_id["clips"][0]["id"])
    for key in ("sound", "record", "mix", "clean", "level"):
        page("s_" + key, v, key)
    grab("pista", lambda: v.sound.rename(song_id["id"]))

    class Job:
        stage, progress, state = "Sacando el vídeo", .4, "running"
    v.job = Job()
    grab("cerrar", v.may_drop_job)
    v.job = None
    import free_export_ui as FEU
    grab("gratuita", lambda: FEU._show(v, "Versión gratuita", "En la versión gratuita el vídeo sale a 1280 px y con la marca de PhootFlow.", ["Exportar"]))
    sh.switch("motion")
    m = sh.made("motion")
    wait(400)
    c = m.act("Texto", MO.add_text, "Costa Brava")
    m.tl.choose([c["id"]])
    for key in ("text", "move", "keys", "curve"):
        if key in m.page:
            page("m_" + key, m, key)
    for key in ("add", "shape", "bg", "more"):
        grab("m_menu_" + key, lambda key=key: m.mc.press(key))
    grab("m_exportar", m.export_menu if hasattr(m, "export_menu") else m.export)
    grab("m_capa", lambda: m.rename_layer(c["id"]))
    wait(300)
    m.to_editor()
    wait(900)
    page("p_animacion", v, "clip")
    from PySide6.QtGui import QPixmap
    QPixmap(sh.grab()).save(os.path.join(out, "entera.png"))
    print("páginas de Motion:", list(m.page), "· Video:", list(v.page))
    sys.stdout.flush()
    os._exit(0)


def sheet(before: str, now: str, dest: str) -> None:
    """Cada ventana, antes y ahora, en una hoja."""
    import tests._qt_env  # noqa: F401
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    import theme as T
    app = QApplication([])
    T.load_ui_fonts()
    names = {"hacer": "Hacer un vídeo con una sesión", "library": "Elegir de Library", "p_clip": "Panel «Trozo»", "p_text": "Texto", "p_step": "Paso entre trozos", "s_level": "Nivel final"}
    rows = [(k, t, *(QImage(os.path.join(d, k + ".png")) for d in (before, now))) for k, t in names.items()]
    rows = [r for r in rows if not r[2].isNull() and not r[3].isNull()]
    k = .62
    hs = [int(max(a.height(), b.height()) * k) + 56 for _k, _t, a, b in rows]
    out = QImage(1240, 70 + sum(hs), QImage.Format_RGB32)
    out.fill(QColor(T.BG))
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setPen(QColor(T.TEXT_STRONG))
    p.setFont(T.ui_font(T.UI_TITLE, 24, 600))
    p.drawText(30, 44, "Antes")
    p.drawText(640, 44, "Ahora")
    y = 70
    for (_k, t, a, b), h in zip(rows, hs):
        p.setPen(QColor(T.TEXT_SOFT))
        p.setFont(T.ui_font(T.UI_TEXT, 15, 500))
        p.drawText(30, y + 20, t)
        for x, im in ((30, a), (640, b)):
            s = im.size() * k
            p.drawImage(x, y + 32, im.scaled(s, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        y += h
    p.end()
    out.save(dest)
    del app


if __name__ == "__main__":
    sheet(*sys.argv[2:]) if sys.argv[1] == "hoja" else main(*sys.argv[1:])
