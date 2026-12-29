"""Editor, Sonido y Motion juntos, con un vídeo «de móvil» dibujado (vertical, con voz de mentira y zumbido): se monta, se arregla la voz, se le pone
un rótulo de Motion, se cambia desde allí, se exporta y se mira lo que ha salido.

    python tools/captura_video_entero.py <carpeta>"""
import os
import sys
import tempfile
import time
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
os.environ["PHOOTFLOW_VIDEO"] = "1"


def phone(folder: str) -> str:
    """12 s a 1080 × 1920: una playa dibujada que se mueve, con «voz» a golpes y un zumbido de fondo."""
    import wave

    import cv2
    import numpy as np

    import video.export as X
    import video.media as MD
    import video.model as M
    import video.ops as O
    w, h, silent, snd = 1080, 1920, os.path.join(folder, "mudo.mp4"), os.path.join(folder, "voz.wav")
    v = cv2.VideoWriter(silent, cv2.VideoWriter_fourcc(*"mp4v"), 30, (w, h))
    sky = np.linspace((214, 160, 96), (190, 214, 250), 1150)[:, None].repeat(w, 1).astype(np.uint8)
    for k in range(360):
        a = np.zeros((h, w, 3), np.uint8)
        a[:1150], a[1150:1500], a[1500:] = sky, (150, 110, 40), (150, 200, 226)
        cv2.circle(a, (760, 420 + k // 3), 110, (150, 225, 255), -1, cv2.LINE_AA)
        x = np.arange(0, w + 40, 20)
        for j in range(5):
            y = 1190 + j * 70 + 14 * np.sin(x / 90 + k / 9 + j)
            cv2.polylines(a, [np.stack([x, y], 1).astype(np.int32)], False, (225, 205, 170), 6, cv2.LINE_AA)
        v.write(a)
    v.release()
    t = np.arange(12 * 48000) / 48000
    word = np.clip(np.sin(2 * np.pi * 1.7 * t), 0, 1) ** .5 * (np.sin(2 * np.pi * .21 * t) > -.6)
    voice = sum(np.sin(2 * np.pi * 150 * n * (1 + .01 * np.sin(5 * t)) * t) / n for n in range(1, 14)) * word * .07
    s = voice + .012 * np.sin(2 * np.pi * 50 * t) + np.random.default_rng(2).normal(0, .006, len(t))
    with wave.open(snd, "wb") as f:
        f.setparams((1, 2, 48000, 0, "NONE", ""))
        f.writeframes((np.clip(s, -1, 1) * 32767).astype("<i2").tobytes())
    d = M.new_project("movil", "9:16")
    O.add_clip(d, O.add_media(d, MD.probe(silent)))
    O.add_sound(d, O.add_media(d, dict(MD.probe(snd), duration=F(12))), F(0), "ambient")
    e = X.Export(d, os.path.join(folder, "VID_20261229.mp4"), folder)
    assert e.start().wait(180) == "done", e.error
    return e.path


def main(out: str) -> None:
    import tests._qt_env  # noqa: F401
    from PySide6.QtWidgets import QApplication

    import motion.ops as MO
    import video.media as MD
    import video.model as M
    from tests.shell_frame_case import FrameCase

    def wait(ms):
        end = time.time() + ms / 1000
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(.004)

    def shot(name):
        wait(700)
        sh.grab().save(os.path.join(out, name + ".png"))
    home = tempfile.mkdtemp()
    a = time.time()
    clip = phone(home)
    print(f"vídeo de prueba {time.time() - a:.0f} s")
    FrameCase.setUpClass()
    sh, f = FrameCase.sh, FrameCase.f
    f.set_on(True)
    f.set_environment("PF-VID")
    sh.switch("video")
    v = sh.made("video")
    sh.resize(1920, 1080)
    v.new_doc()
    v.bring([clip])
    wait(1500)
    print("formato al traerlo:", v.doc["format"], "·", v.l_notice.text() if v.notice.isVisible() else "sin aviso")
    v.player.seek(F(2))
    shot("4_a_editor")
    from actions import bind as AB
    v.tl.choose(M.tracks(v.doc, "video")[0]["clips"][0]["id"])
    AB.run("video.sound.fix")
    wait(6000)
    shot("4_a2_voz_arreglada")
    sh.switch("motion")
    m = sh.made("motion")
    m.new_doc()
    wait(400)
    print("medida de la animación nueva:", m.doc["w"], m.doc["h"])
    c = m.act("Forma", MO.add_shape, "rect", F(0), F(4), fill="#0B1A30E0")
    m.act("Medida", MO.set_content, c["id"], w=820, h=190)
    m.new_text("Marea Alta")
    m.tl.choose([m.doc["layers"][-1]["id"]])
    AB.run("motion.in.letters")
    m.tl.choose([c["id"]])
    AB.run("motion.in.slide")
    m.player.seek(F(1))
    m.mc.press("editor")
    shot("4_b_al_editor")
    m.b_editor.click()
    wait(500)
    v.player.seek(F(7, 2))
    shot("4_c_puesta")
    v.b_motion.click()
    wait(1200)
    m.player.seek(F(2))
    shot("4_d_con_el_video_detras")
    m.act("Texto", MO.set_content, m.doc["layers"][-1]["id"], text="Playa de Levante")
    m.show_page("editor")
    m.b_editor.click()
    wait(500)
    v.player.seek(F(7, 2))
    shot("4_e_cambiada")
    sh.resize(1366, 768)
    shot("4_f_portatil")
    end = os.path.join(home, "sale.mp4")
    a = time.time()
    v.export_to(end)
    while v.job is not None:
        wait(100)
    print(f"exportar {float(M.duration(v.doc)):.0f} s de vídeo: {time.time() - a:.0f} s ·", v.l_notice.text())
    print({k: x for k, x in MD.probe(end).items() if k in ("w", "h", "duration", "fps", "audio")})
    import cv2
    cap = cv2.VideoCapture(end)
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(3.5 * cap.get(cv2.CAP_PROP_FPS)))
    cv2.imwrite(os.path.join(out, "4_g_lo_que_sale.png"), cap.read()[1])
    f.set_on(False)
    sh.s.remove("shell")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main(sys.argv[1])
