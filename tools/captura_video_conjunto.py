"""El entorno Video entero como en una sentada de diez minutos, tocando de verdad (ratón, dedo o lápiz) con el marco nuevo y material dibujado:
traer dos vídeos y una foto, cortar, música, nivel, un rótulo de Motion, volver a cambiarlo y exportar.

    python tools/captura_video_conjunto.py <carpeta> [mouse|touch|pen] [ancho=1366] [alto=768]"""
import os
import sys
import tempfile
import time
from fractions import Fraction as F
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ["PHOOTFLOW_VIDEO"] = "1"


def material(folder: str) -> tuple[list[str], str]:
    """Un barco que cruza, un faro que gira, una foto de dunas y una canción de cuatro acordes: todo dibujado aquí."""
    import wave

    import cv2
    import numpy as np
    w, h = 1280, 720
    AA = cv2.LINE_AA

    def sky(top, low, n):
        return np.linspace(top, low, n)[:, None].repeat(w, 1)

    def video(name, draw):
        v = cv2.VideoWriter(os.path.join(folder, name), cv2.VideoWriter_fourcc(*"mp4v"), 25, (w, h))
        for k in range(175):
            v.write(draw(k))
        v.release()
        return os.path.join(folder, name)

    def boat(k):
        a = np.vstack([sky((190, 130, 60), (190, 205, 245), 430), sky((150, 100, 30), (90, 60, 20), 290)]).astype(np.uint8)
        cv2.circle(a, (980, 330), 70, (140, 215, 255), -1, AA)
        x, y = 250 + 3 * k, int(440 + 6 * np.sin(k / 8))
        cv2.fillPoly(a, [np.int32([[x - 90, y], [x + 90, y], [x + 60, y + 42], [x - 60, y + 42]])], (60, 60, 190), AA)
        cv2.fillPoly(a, [np.int32([[x, y - 190], [x, y - 12], [x + 92, y - 12]])], (245, 245, 250), AA)
        cv2.fillPoly(a, [np.int32([[x - 8, y - 150], [x - 8, y - 12], [x - 72, y - 12]])], (225, 230, 240), AA)
        s = np.arange(0, w + 20, 20)
        for j in range(5):
            cv2.polylines(a, [np.stack([s, 500 + j * 48 + 7 * np.sin(s / 60 + k / 7 + j)], 1).astype(np.int32)], False, (200, 170, 110), 3, AA)
        return a

    def light(k):
        a = np.vstack([sky((90, 40, 25), (160, 100, 130), 520), sky((70, 45, 30), (40, 25, 18), 200)]).astype(np.uint8)
        beam, ang = a.copy(), k / 28
        for s in (0, np.pi):
            e = [[int(640 + 1100 * np.cos(ang + s + d)), int(205 + 260 * np.sin(ang + s + d))] for d in (-.09, .09)]
            cv2.fillPoly(beam, [np.int32([[640, 205], *e])], (170, 235, 255), AA)
        a = cv2.addWeighted(beam, .55, a, .45, 0)
        cv2.fillPoly(a, [np.int32([[600, 240], [680, 240], [706, 560], [574, 560]])], (235, 235, 240), AA)
        for y in (300, 400, 500):
            cv2.fillPoly(a, [np.int32([[598 - (y - 240) // 12, y], [682 + (y - 240) // 12, y], [686 + (y - 240) // 12, y + 44], [594 - (y - 240) // 12, y + 44]])], (70, 70, 200), AA)
        cv2.rectangle(a, (612, 180), (668, 240), (150, 230, 255), -1)
        cv2.fillPoly(a, [np.int32([[596, 180], [684, 180], [640, 138]])], (60, 60, 170), AA)
        cv2.ellipse(a, (640, 610), (330, 80), 0, 180, 360, (45, 40, 38), -1, AA)
        return a
    p = np.vstack([sky((225, 190, 130), (240, 225, 200), 620), sky((150, 195, 225), (110, 160, 205), 460)]).astype(np.uint8)
    p = cv2.resize(p, (1620, 1080))
    x = np.arange(0, 1640, 20)
    for j, c in enumerate(((160, 200, 228), (135, 182, 218), (112, 162, 205))):
        y = 620 + j * 130 + 60 * np.sin(x / (260 - 40 * j) + j * 2)
        cv2.fillPoly(p, [np.int32([*np.stack([x, y], 1), [1640, 1080], [0, 1080]])], c, AA)
    photo = os.path.join(folder, "Dunas.jpg")
    cv2.imencode(".jpg", p)[1].tofile(photo)
    t, s = np.arange(26 * 48000) / 48000, 0
    for i, chord in enumerate(((220, 277, 330), (185, 220, 277), (147, 185, 220), (165, 208, 247)) * 4):
        u = t - i * 1.7
        s = s + sum(np.sin(2 * np.pi * f * u) + .3 * np.sin(4 * np.pi * f * u) for f in chord) * np.where(u > 0, np.exp(-np.clip(u, 0, 9) * 1.8), 0) * .07
    song = os.path.join(folder, "Canción inventada.wav")
    with wave.open(song, "wb") as f:
        f.setparams((1, 2, 48000, 0, "NONE", ""))
        f.writeframes((np.clip(s, -1, 1) * 32767).astype("<i2").tobytes())
    return [video("Barco.mp4", boat), photo, video("Faro.mp4", light)], song


class Hand:
    """Pulsa y arrastra como el ratón, un dedo o un lápiz. El dedo no acierta al píxel: cae donde se le dice, con unos px de más."""

    def __init__(self, how: str, wait):
        from PySide6.QtTest import QTest
        self.how, self.wait, self.off = how, wait, 7 if how == "touch" else 0
        self.dev = QTest.createTouchDevice() if how == "touch" else None

    def _go(self, w, kind: str, p) -> None:
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent, QPointingDevice, QTabletEvent
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        win = w.window()
        q = w.mapTo(win, p.toPoint())
        if self.how == "touch":
            t = QTest.touchEvent(win.windowHandle(), self.dev, False)
            getattr(t, kind)(0, q, win.windowHandle())
            t.commit()
        else:
            tab = {"press": QEvent.TabletPress, "move": QEvent.TabletMove, "release": QEvent.TabletRelease}[kind]
            typ = {"press": QEvent.MouseButtonPress, "move": QEvent.MouseMove, "release": QEvent.MouseButtonRelease}[kind]
            b, bs = Qt.NoButton if kind == "move" else Qt.LeftButton, Qt.NoButton if kind == "release" else Qt.LeftButton
            g = QPointF(w.mapToGlobal(p.toPoint()))
            if self.how == "pen":                      # como Qt: si nadie quiere el lápiz, llega como ratón
                e = QTabletEvent(tab, QPointingDevice.primaryPointingDevice(), p, g, .6, 0, 0, 0, 0, 0, Qt.NoModifier, b, bs)
                e.ignore()
                QApplication.sendEvent(w, e)
                if e.isAccepted():
                    return
            QApplication.sendEvent(w, QMouseEvent(typ, p, g, b, bs, Qt.NoModifier))

    def tap(self, w, p=None, twice: bool = False) -> None:
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtTest import QTest
        p = QPointF(w.rect().center()) if p is None else p
        if twice and self.how != "touch":
            QTest.mouseDClick(w, Qt.LeftButton, Qt.NoModifier, p.toPoint())
        else:
            for _ in range(2 if twice else 1):
                self._go(w, "press", p)
                self._go(w, "release", p)
        self.wait(120)

    def drag(self, w, a, b) -> None:
        self._go(w, "press", a)
        for i in range(1, 9):
            self._go(w, "move", a + (b - a) * (i / 8))
            self.wait(12)
        self._go(w, "release", b)
        self.wait(120)


def small(view, deck, frame, need: int) -> list[str]:
    """Lo que se pulsa y no llega a la medida del modo."""
    from PySide6.QtWidgets import QAbstractButton
    out = []
    for b in {*deck.host.findChildren(QAbstractButton), *view.findChildren(QAbstractButton)}:
        if b.isVisible() and b.isEnabled() and min(b.width(), b.height()) < need and max(b.width(), b.height()) > 6:
            out.append(f"{b.accessibleName() or b.text() or type(b).__name__} {b.width()}×{b.height()}")
    return sorted(set(out))


def main(out: str, how: str = "mouse", w: str = "1366", h: str = "768") -> None:
    import tests._qt_env  # noqa: F401
    from PySide6.QtCore import QPointF, QTimer
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFileDialog, QMenu

    import video.media as MD
    import video.model as M
    from tests.shell_frame_case import FrameCase

    def wait(ms):
        end = time.time() + ms / 1000
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(.003)

    def until(fn, s=30):
        end = time.time() + s
        while not fn() and time.time() < end:
            wait(20)
        ok(fn(), "a tiempo")

    bad = []

    def ok(yes, what):
        if not yes:
            bad.append(what)
        print(("  bien  " if yes else "  MAL   ") + what)

    def shot(name, menu=None):
        wait(500 if menu is None else 0)
        pm = QPixmap(sh.grab())
        if menu is not None:
            p = QPainter(pm)
            p.drawPixmap(sh.mapFromGlobal(menu.pos()), menu.grab())
            p.end()
        pm.save(os.path.join(out, f"{name}.png"))

    def choose(*names, photo=""):
        """En el menú que se va a abrir, esas entradas (una dentro de otra)."""
        def go():
            m = QApplication.activePopupWidget()
            if not isinstance(m, QMenu):               # con el equipo cargado tarda: se sigue mirando
                return QTimer.singleShot(100, go)
            if photo:
                shot(photo, m)
            for n in names:
                a = next((a for a in m.actions() if n in a.text()), None)
                if a is None:
                    m.close()
                    return ok(False, f"«{n}» en el menú: {[x.text() for x in m.actions()]}")
                if a.menu():
                    m = a.menu()
            top = QApplication.activePopupWidget()
            top.close()
            QTimer.singleShot(0, a.trigger)
        QTimer.singleShot(250, go)

    home = tempfile.mkdtemp()
    clips, song = material(home)
    FrameCase.setUpClass()
    sh, f = FrameCase.sh, FrameCase.f
    f.set_on(True)
    f.set_environment("PF-VID")
    sh.menus.input.set_mode(how, emit=True)
    sh.resize(int(w), int(h))
    sh.switch("video")
    v = sh.made("video")
    wait(500)
    hand, need = Hand(how, wait), {"mouse": 24, "pen": 36, "touch": 44}[how]
    print(how, w, h, "· modo del marco:", f.mode)
    # 1 · traer
    with mock.patch.object(QFileDialog, "getOpenFileNames", return_value=(clips, "")):
        choose("Fotos y vídeos")
        hand.tap(v.mc.bt["add"])
        until(lambda: len(M.main_track(v.doc)["clips"]) == 3)
    row = lambda: M.main_track(v.doc)["clips"]  # noqa: E731
    box = lambda c: v.tl._row_box(c)  # noqa: E731
    wait(800)
    print("  pequeño:", small(v, v.mc, f, need))
    # 2 · cortar: el primero, por el borde; el segundo vídeo, partido, y fuera lo que sobra
    c = row()[0]
    hand.tap(v.tl, box(c).center())
    ok(v.tl.sel == c["id"], "tocar un trozo lo elige")
    r = box(row()[0])
    was = c["dur"]
    hand.drag(v.tl, QPointF(r.right() - 4 + hand.off, r.bottom() - 9), QPointF(r.right() - 4 - 2 * v.tl.scale, r.bottom() - 9))
    ok(abs(float(was - row()[0]["dur"]) - 2) < .4, f"tirar del borde lo acorta ({float(was):.2f} → {float(row()[0]['dur']):.2f} s)")
    c = row()[2]
    r = box(c)
    hand.tap(v.tl, QPointF(r.left() + r.width() * .6, r.center().y()))
    hand.tap(v.mc.bt["split"])
    ok(len(row()) == 4, "Partir")
    c = row()[-1]
    hand.tap(v.tl, box(c).center())
    hand.tap(v.mc.bt["remove"])
    ok(len(row()) == 3, "Quitar lo que sobra")
    # 3 · color de paso entre trozos y vuelta al principio
    hand.tap(v.tl, box(row()[1]).center())
    shot(f"1_editor_{how}")
    # 4 · música y nivel
    with mock.patch.object(QFileDialog, "getOpenFileNames", return_value=([song], "")):
        if v.mc.bt["music"].isVisible():
            hand.tap(v.mc.bt["music"])
        else:
            choose("Música")
            hand.tap(v.mc.bt["more"])
        until(lambda: M.tracks(v.doc, "audio") and M.tracks(v.doc, "audio")[0]["clips"])
    hand.tap(sound(v))
    ok(v.part == "sound", "Sonido")
    if v.mc.bt["level"].isVisible():
        hand.tap(v.mc.bt["level"])
    else:
        choose("Nivel")
        hand.tap(v.mc.bt["more"])
    wait(400)
    ok(v.open_page == "level", "se abre Nivel")
    b = by_text(v.mc.panel, "Redes")
    if b is not None:
        hand.tap(b)
    ok(bool(v.doc.get("level") or v.doc.get("target") or v.mc.value("level") not in ("", "–")), f"nivel: {v.mc.value('level')}")
    wait(2500)
    shot(f"2_sonido_{how}")
    print("  pequeño:", small(v, v.mc, f, need))
    # 5 · el rótulo
    sh.switch("motion")
    m = sh.made("motion")
    wait(600)
    choose("Rectángulo")
    hand.tap(m.mc.bt["shape"] if m.mc.bt["shape"].isVisible() else m.mc.bt["more"])
    wait(500)
    ok(len(m.doc["layers"]) == 1, "Forma")
    if m.doc["layers"]:
        import motion.ops as MO
        q = m.stage.spots()
        a = QPointF(q[2])
        s0 = m.doc["layers"][0]["base"]["size"]
        hand.drag(m.stage, a + QPointF(hand.off, hand.off), a + QPointF(40, 24))
        ok(m.doc["layers"][0]["base"]["size"] != s0, "la esquina cambia el tamaño")
        m.act("Medida", MO.set_content, m.doc["layers"][0]["id"], w=1080, h=210, fill="#0B1A30E0")
        m.act("Tamaño", MO.set_value, m.doc["layers"][0]["id"], "size", F(0), 1.0)
        m.act("Sitio", MO.set_value, m.doc["layers"][0]["id"], "pos", F(0), [680, 860])
    m.tl.choose([])
    hand.tap(m.mc.bt["text"]) if m.mc.bt["text"].isVisible() else (choose("Texto"), hand.tap(m.mc.bt["more"]))
    wait(300)
    ok(m.open_page == "text", "Texto abre su panel")
    m.text.selectAll()
    QTest.keyClicks(m.text, "Costa Brava")
    wait(300)
    t = m.doc["layers"][-1]
    ok(t["content"].get("text") == "Costa Brava", "se escribe")
    mid = m.stage.to_view(*t["base"]["pos"])
    hand.drag(m.stage, mid, m.stage.to_view(640, 860))
    ok(abs(m.doc["layers"][-1]["base"]["pos"][1] - 860) < 25, f"el texto se arrastra a la banda {m.doc['layers'][-1]['base']['pos']}")
    for lay, kind in ((m.doc["layers"][-1], "letters"), (m.doc["layers"][0], "slide")):
        m.tl.choose([lay["id"]])
        hand.tap(m.mc.bt["move"])
        from actions import bind as AB
        AB.run("motion.in." + kind)
    m.player.seek(F(1))
    shot(f"3_motion_{how}")
    print("  pequeño:", small(m, m.mc, f, need))
    v.player.seek(F(1))
    if m.mc.bt["editor"].isVisible():
        hand.tap(m.mc.bt["editor"])
    else:
        choose("Al Editor")
        hand.tap(m.mc.bt["more"])
    wait(300)
    hand.tap(m.b_editor)
    wait(700)
    ok(sh.env == "video" and v.picked()[0] == "motion", "Llevar al Editor")
    # 6 · volver a cambiarlo, con doble toque en su barra
    v.player.seek(F(5, 2))
    c = v.picked()[1]
    hand.tap(v.tl, box(c).center() + QPointF(0, 5), twice=True)
    wait(900)
    ok(sh.env == "motion" and m.back_im is not None, "doble toque: a Motion, con el vídeo detrás")
    if sh.env == "motion":
        m.act("Texto", MO.set_content, m.doc["layers"][-1]["id"], text="Costa de la Calma")
        ok(f.b_back.isVisible(), "«Volver a Video» a la vista")
        hand.tap(f.b_back)
        wait(700)
    ok(sh.env == "video" and "Calma" in str(OV().load(v.doc["media"][v.motion_clips(m.path)[0]["media"]])), "al volver, ya cambiado")
    v.player.seek(F(5, 2))
    shot(f"4_motion_encima_{how}")
    # 7 · exportar
    end = os.path.join(home, "Costa.mp4")
    with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(end, "")):
        hand.tap(f.b_export)
        wait(300)
    until(lambda: v.job is not None and v.job.progress > .3 or os.path.isfile(end), 60)
    shot(f"5_exportar_{how}")
    until(lambda: v.job is None, 120)
    shot(f"5_exportado_{how}")
    ok(os.path.isfile(end), "sale el vídeo")
    if os.path.isfile(end):
        print("  ", {k: str(x) for k, x in MD.probe(end).items() if k in ("w", "h", "duration", "fps")}, "·", v.l_notice.text())
    print("MAL:" if bad else "todo bien", *bad, sep="\n  ")
    sys.stdout.flush()
    os._exit(0)


def OV():
    import video.over
    return video.over


def by_text(root, text):
    from PySide6.QtWidgets import QAbstractButton
    return next((b for b in root.findChildren(QAbstractButton) if b.isVisible() and text.lower() in (b.text() or b.accessibleName()).lower()), None)


def sound(v):
    return by_text(v.mc.sel, "Sonido")


if __name__ == "__main__":
    main(*sys.argv[1:])
