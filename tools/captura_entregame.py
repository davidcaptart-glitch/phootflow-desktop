"""Capturas de «Entrégame 120» con la ventana real y una sesión dibujada: python tools/captura_entregame.py <carpeta>"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QCoreApplication  # noqa: E402


def pump(s=0.3):
    t = time.time()
    while time.time() - t < s:
        QCoreApplication.processEvents()
        time.sleep(0.005)


def main(dest: str, frame: bool = False, size=(1440, 900)) -> None:
    from unittest import mock

    import app as A
    import engine as E
    import entitlements as EN
    import events_pick as P
    import events_pick_ui as EPK
    import eyes
    import tests.pick_session as S
    os.makedirs(dest, exist_ok=True)
    tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    A.CFG_DIR = os.path.join(tmp.name, "cfg")
    A.Main.load_models = lambda self: None
    A.Main.check_update = lambda self, manual: None
    A.make_app()
    A.Shell.remember_start = False
    sh = A.Shell()
    sh._ent = EN.Entitlements(None)
    sh.apply_rights()
    sh.resize(*size)
    sh.show()
    sh.switch("events", quiet=True)
    m = sh.events
    old = P.teams_of
    P.teams_of = lambda *a: (old(*a)[0], {t: n for t, (n, _c) in S.TEAMS.items()})
    E.EYES["ready"] = True
    if frame:
        sh.frame_c.set_on(True)
    with mock.patch.object(E, "faces_raw_shared", S.fake_detector), \
            mock.patch.object(eyes, "face_expressions", S.fake_expressions), \
            mock.patch.object(E, "faces_enabled", lambda: True):
        S.open_in(m, os.path.join(tmp.name, "Torneo de Navidad"), 420)
        pump(1)

        def shot(name):
            pump(0.8)
            sh.grab().save(os.path.join(dest, ("marco_" if frame else "") + name + ".png"))
        shot("0_events")
        assert EPK.open_pick(m)
        v = m.pick_view
        shot("1_pedir")
        v._set_n(80)
        v._ask(person=2)
        v.propose()
        shot("2_propuesta")
        p = v.pick
        k = max((x for x in p.sel if p.by_key[x]["faces"] < 3), key=lambda x: len(p.burst(x)))
        v.show_faces(k)
        pump(2)
        shot("3_rafaga")
        v.show_faces(max(p.sel, key=lambda x: (p.by_key[x]["faces"], len(p.burst(x)))))
        pump(2)
        shot("4_grupo")
        v.go("people")
        v._person("p1")
        shot("5_personas")
        v.show_swap(p.sel[5])
        shot("6_cambiar")
        v.after_proposal(p.set_request(n=14, person=9))
        shot("7_no_cuadra")
        v.after_proposal(p.set_request(n=300, person=2, team=0))
        shot("8_no_hay")
        v.after_proposal(p.set_request(n=80, person=2, team=20))
        v.go("accept")
        shot("9_aceptar")
        v.c_export.setChecked(False)
        v.accept()
        shot("10_hecho")
        v.done_item["path"] = P.delivery_folder(v.out, v.done_item)     # como queda después de exportar, sin revelar aquí las 80
        os.makedirs(v.done_item["path"], exist_ok=True)
        v._note(f"80 fotos en «{P.DELIVERIES_DIR}\\{v.done_item['folder']}».")
        shot("11_exportado")
    m.dirty = False
    sh.close()
    pump()


if __name__ == "__main__":
    main(sys.argv[1], "marco" in sys.argv[2:], next((tuple(int(v) for v in a.split("x")) for a in sys.argv[2:] if a[0].isdigit()), (1440, 900)))
