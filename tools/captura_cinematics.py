"""Capturas de CINEMATICS dentro del programa, con el marco nuevo y una escena de RENDER dibujada aquí (sin nada real).

    python tools/captura_cinematics.py <carpeta> [--video]        necesita OpenGL: la ventana se abre fuera de la pantalla, sin coger el foco"""
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]


def lathe(profile, n: int = 96):
    """Una pieza de torno: [(radio, alto)] en mm, con sus cantos vivos."""
    import numpy as np
    from render3d import scene as SC
    pos, nrm, uv, tri = [], [], [], []
    for (r0, y0), (r1, y1) in zip(profile, profile[1:]):
        d = math.hypot(r1 - r0, y1 - y0) or 1
        nr, ny, base = (y1 - y0) / d, (r0 - r1) / d, len(pos)
        for i in range(n + 1):
            a = 2 * math.pi * i / n
            c, s = math.cos(a), math.sin(a)
            for r, y in ((r0, y0), (r1, y1)):
                pos.append((r * s, y, r * c))
                nrm.append((nr * s, ny, nr * c))
                uv.append((i / n, y / 100))
        for i in range(n):
            k = base + 2 * i
            tri += [(k, k + 2, k + 3), (k, k + 3, k + 1)]
    return SC.prim(np.array(pos), np.array(tri), np.array(nrm), np.array(uv))


def demo(cfg: str) -> dict:
    """Un frasco y su caja en un pedestal, con luz de producto y dos cámaras: una escena de RENDER guardada."""
    import numpy as np
    from render3d import lights as LT
    from render3d import scene as SC
    from render3d import scene_doc as SD
    from render3d import shots as SH
    doc = SD.new_doc("Frasco Alba")
    blobs = SD.STORE.blobs(cfg, doc["id"])
    sc = SC.new_scene()

    def put(prim, name, at, **mat):
        prim["mat"] = SC.add_material(sc, SC.material(name=name, **mat))
        m = np.eye(4)
        m[:3, 3] = at
        SC.add_object(sc, prim, name, m)
    put(lathe([(0, 0), (120, 0), (120, 38), (118, 40), (0, 40)]), "Pedestal", (0, 0, 0), color="#C9B7A6", roughness=.8)
    put(lathe([(0, 0), (30, 0), (33, 3), (33, 78), (28, 88), (12, 92), (12, 100), (0, 100)]), "Frasco", (-28, 40, 10), color="#2F7F6B", roughness=.12, metallic=0.0)
    put(lathe([(0, 0), (15, 0), (15, 30), (13, 32), (0, 32)]), "Tapón", (-28, 138, 10), color="#D9B36A", roughness=.25, metallic=1.0)
    put(lathe([(0, 0), (22, 0), (22, 52), (20, 54), (0, 54)]), "Bálsamo", (52, 40, 38), color="#E8E2D6", roughness=.45)
    put(lathe([(0, 0), (22.6, 0), (22.6, 14), (21, 16), (0, 16)]), "Tapa del bálsamo", (52, 94, 38), color="#D9B36A", roughness=.25, metallic=1.0)
    SD.add_scene(doc, sc, blobs)
    now, _n = SD.resolve(doc, blobs)
    LT.apply(doc, now, blobs, "product")
    now, _n = SD.resolve(doc, blobs)
    a = SH.new(now, "General", [1920, 1080], 50)
    c = SH.camera(a)
    c.yaw, c.pitch = -32, 14
    a["view"] = c.state()
    b = SH.new(now, "Detalle", [1920, 1080], 85)
    c = SH.camera(b)
    c.yaw, c.pitch, c.dist, c.target = 28, 8, c.dist * .5, np.array([-24, 120, 10.0])
    b["view"], b["fstop"] = c.state(), 2.8
    SH.add(doc, a)
    SH.add(doc, b)
    SD.STORE.save(cfg, doc)
    return doc


def gearbox(cfg: str) -> dict:
    """Un ensamblaje de FORMS de muestra: piñón de 20 dientes, rueda de 48 con una palanca fija a ella, y un tope en su camino."""
    from forms import assembly as A
    from forms import doc as D
    from forms import engine as E
    from forms import gear_asm as GA
    from forms import gear_pair as GP
    from forms import store as ST
    from tests.test_forms_combine import box
    eng = E.Engine(test=True)
    try:
        s = A.Assembly(eng, cfg)
        s.doc["name"] = "Reductor"

        def piece(name, color, *b, **k):
            d = D.new_form(name)
            box(D.first(d), *b, **k)
            D.first(d)["color"] = color
            ST.STORE.save(cfg, d)
            return s.add_form(d["id"])
        (small, big), _j = s.change("Engranajes", lambda d: GA.add_pair(cfg, d, s.folder, {**GP.fresh("spur"), "z2": 48}))
        x = next(c for c in s.doc["copies"] if c["id"] == big)["m"][3]
        names = {}
        for name, color, b, z in (("Palanca", "#d8a13a", (x - 9, -9, 109, 18, 8), 26.0), ("Tope", "#c8553d", (x + 45, -88, 14, 14, 52), -12.0), ("Base", "#3f4656", (-40, -100, 250, 200, 8), -20.0)):
            names[name] = piece(name, color, *b, z=z)
        s.join("fixed", {"copy": big}, {"copy": names["Palanca"]})
        s.join("fixed", {"copy": names["Base"]}, {"copy": names["Tope"]})
        s.change("Quieta", lambda d: A.item(d, "copies", names["Base"]).update(fixed=True))
        A.STORE.save(cfg, s.doc)
        return s.doc
    finally:
        eng.close()


def main(out: str, video: bool, mech: bool = False) -> None:
    import tests._qt_env  # noqa: F401
    from fractions import Fraction as F

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication, QLabel, QWidget

    import cinematics.bring as BR
    import cinematics.ops as O
    from tests.shell_frame_case import FrameCase
    os.makedirs(out, exist_ok=True)
    import video_shell
    os.environ[video_shell.ENV_VAR] = "1"

    def wait(ms):
        end = time.time() + ms / 1000
        while time.time() < end:
            QApplication.processEvents()
            time.sleep(.004)

    def shot(name):
        wait(500)
        fake = None
        if v is not None and v.stage.isVisible():      # `grab` no recoge lo que se pinta encima de OpenGL: su imagen, en su sitio
            fake = QLabel(v)
            fake.setPixmap(QPixmap.fromImage(v.stage.grabFramebuffer()))
            fake.setGeometry(v.stage.geometry())
            fake.stackUnder(v.stage)
            v.stage.setVisible(False)
            fake.show()
        sh.grab().save(os.path.join(out, name + ".png"))
        if fake is not None:
            v.stage.setVisible(True)
            fake.deleteLater()
        print(name, sh.width(), sh.height(), "gl", v.stage.r.ok, flush=True)
    show = QWidget.show

    def aside(w):
        if w.isWindow():
            w.setAttribute(Qt.WA_ShowWithoutActivating)
            w.move(-6000, 0)
        show(w)
    QWidget.show = aside
    FrameCase.setUpClass()
    sh, f = FrameCase.sh, FrameCase.f
    sh.switch("cinematics")
    v = sh.made("cinematics")
    f.set_on(True)
    f.set_environment("PF-3D")
    sh.switch("cinematics")
    sh.resize(1920, 1080)
    shot("0_inicio")
    demo(v.cfg)
    v.bring_row(BR.rows(v.cfg, "scene")[0])
    while v.work is not None or v.jobs:
        wait(20)
    first, second = (s["id"] for s in v.doc["shots"])
    v.act("Cámara", O.set_move, first, "around", "", 1)
    v.act("Duración", O.set_dur, first, F(5))
    v.act("Cámara", O.set_move, second, "in")
    third = v.act("Plano", lambda d: O.duplicate_shot(d, first))["id"]
    v.act("Plano", O.place_shot, third, 2)
    v.act("Plano", O.rename_shot, third, "Final")
    v.act("Cámara", O.set_move, third, "side")
    v.player.seek(F(2))
    c = v.stage.layout3d.cams[v.stage.layout3d.main]
    c.yaw, c.pitch = 62, 34
    v.stage.fit()
    wait(900)
    shot("1_planos")
    v.press("camera")
    v.tl.choose_key(first, v.doc["shots"][0]["keys"][1]["id"])
    v.player.seek(v.doc["shots"][0]["keys"][1]["t"])
    shot("2_camara")
    v.set_through(True)
    v.player.seek(F(7))
    shot("2_por_la_camara")
    v.set_through(False)
    v.press("lights")
    shot("2_luces")
    v.show_page("scene")
    shot("1_enlazado")
    cap = next(n["id"] for n in v.sc["nodes"] if n["name"] == "Tapón")
    v.stage.select([cap])
    v.show_page("anim")
    v.player.seek(0)
    v.set_anim("lift")
    v.pick_light(v.doc["scene"]["lights"][1]["id"])
    v.player.seek(F(6))
    v.light_at(True)
    v.player.seek(F(7, 2))
    v.stage.fit()
    shot("3_mover_objeto")
    if mech:
        gearbox(v.cfg)
        v.new_doc()
        v.bring_row(next(r for r in BR.rows(v.cfg, "part") if r["name"] == "Reductor"))
        while v.work is not None or v.jobs:
            wait(20)
        import cinematics.anim as AN
        import cinematics.mech as ME
        import cinematics.model as M
        shot("5_llega")
        nid = next(n for n, d in ME.movable(v.doc) if "20" in d["name"])
        v.stage.select([nid])
        v.show_page("motor")
        shot("5_poner_motor")
        v.add_motor()
        v.player.seek(F(3, 4))
        shot("5_motor")
        while v.clash is None:
            wait(50)
        v.see_clash(v.clash["hits"][0])
        shot("6_choque")
        v.show_page("clash")
        shot("6_choques")
        v.see_joint(__import__("cinematics.mech_tools").mech_tools.joints(v.doc)[-1])
        v.show_page("joints")
        shot("7_uniones")
        v.stage.select([nid])
        v.show_page("limits")
        shot("7_limites")
        pal = next(n["id"] for n in v.sc["nodes"] if n["name"] == "Palanca" and n["mesh"])
        top = next(n["id"] for n in v.sc["nodes"] if n["name"] == "Tope" and n["mesh"])
        v.stage.select([pal])
        v.show_page("trace")
        shot("7_recorrido")
        v.player.seek(F(1, 2))
        v.stage.select([pal, top])
        v.show_page("measure")
        for _ in range(200):
            wait(50)
            if v.gap:
                break
        shot("7_medir")
        print("hueco", v.gap, flush=True)
        v.show_page("clash")
        v.see_clash(v.clash["hits"][0])
        sh.resize(1366, 768)
        v.stage.fit()
        shot("5_portatil")
        if video:                                      # el mecanismo en marcha, y se para justo antes de chocar
            sh.resize(1920, 1080)
            sid = v.doc["shots"][0]["id"]
            k = v.doc["shots"][0]["keys"][0]
            print("cámara", {n: k[n] for n in M.LENS}, flush=True)
            v.act("Cámara", lambda d: d["shots"][0]["keys"][0]["view"].update(yaw=-14.0, pitch=33.0, dist=k["view"]["dist"] * 1.02))      # más alta: se ven las ruedas
            v.act("Duración", O.set_dur, sid, F(5))
            v.act("Motor", AN.remove, nid)
            v.act("Motor", AN.set_motor, nid, 0, 5, 30, -1)
            while v.clash is None:
                wait(50)
            print("choques", [(h["names"], float(h["t0"])) for h in v.clash["hits"]], flush=True)
            v.stop_at_clash(v.clash["hits"][0])
            v.player.seek(F(2))
            v.set_part("mech")
            shot("6_parado_antes")
            t = time.time()
            v.export_to(os.path.join(out, "mecanismo_se_para.mp4"), "normal")
            while v.job is not None:
                wait(100)
            print("video", round(time.time() - t, 1), "s", flush=True)
        sys.stdout.flush()
        import aislar; aislar._finish()
        os._exit(0)
    v.show_page("export")
    shot("2_exportar")
    v.v_quality.set("draft")
    v.show_page("video")
    shot("4_a_video")
    if video:                                          # los planos de verdad, y puestos en VIDEO
        for s in v.doc["shots"]:
            v.act("Duración", O.set_dur, s["id"], F(1))
        t0 = time.time()
        v.to_video()
        while v.job is not None:
            wait(50)
        print("planos a Video:", round(time.time() - t0), "s", len(v._said), flush=True)
        shot("4_listos")
        v._said[2]()
        w = sh.made("video")
        while w.bringing is not None:
            wait(20)
        wait(1500)
        w.tl.choose(w.doc["tracks"][0]["clips"][1]["id"])
        w.show_page("clip")
        wait(800)
        sh.grab().save(os.path.join(out, "4_en_video.png"))
        sh.switch("cinematics")
    v.show_page("camera")
    sh.resize(1366, 768)
    shot("2_portatil")
    if video:
        t = time.time()
        v.export_to(os.path.join(out, "rodaje.mp4"), "draft")
        while v.job is not None:
            wait(100)
        print("video", round(time.time() - t, 1), "s", os.listdir(out), flush=True)
        shot("2_guardado")
    sys.stdout.flush()
    import aislar; aislar._finish()
    os._exit(0)          # solo es una captura: sin cerrar el programa entero


if __name__ == "__main__":
    os.environ["PHOOTFLOW_CINEMATICS"] = "1"            # aquí y no al importarla: las pruebas usan sus muestras
    os.environ.setdefault("QT_QPA_PLATFORM", "windows")
    main(sys.argv[1], "--video" in sys.argv, "--mecanismo" in sys.argv)
