"""Capturas de «Adelanto» con la ventana real y una sesión dibujada: python tools/captura_adelanto.py <carpeta> [marco] [1366x768]

Con «marco», con el marco nuevo encendido. Edita de verdad las 24 dibujadas; el Drive es de mentira."""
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
    import events_adelanto as AD
    import events_pick_ui as EPK
    import eyes
    import module_share_ui as MSU
    import tests.pick_session as S
    from tests.fake_drive import FakeDrive
    DRIVE = FakeDrive()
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
    E.EYES["ready"] = True
    if frame:
        sh.frame_c.set_on(True)
    with mock.patch.object(E, "faces_raw_shared", S.fake_detector), mock.patch.object(eyes, "face_expressions", S.fake_expressions), \
            mock.patch.object(E, "faces_enabled", lambda: True), mock.patch.object(MSU, "_drive", lambda cfg: DRIVE):
        S.open_in(m, os.path.join(tmp.name, "Torneo de Navidad"), 420)
        pump(1)

        def shot(name):
            pump(0.8)
            sh.grab().save(os.path.join(dest, ("marco_" if frame else "") + name + ".png"))
        shot("0_events")
        assert EPK.open_pick(m, adelanto=True)
        v = m.pick_view
        while v.page == "wait":
            pump(0.1)
        ks = v.pick.sel
        v.ck = AD.Check(blocked={f"x{i}": "sale alguien que ha dicho que no" for i in range(6)},
                        asking={ks[2]: ["Nora", "Teo"], ks[9]: ["Teo"]}, sure={ks[2], ks[9]})
        v.choose(ks[4])
        shot("1_elegir")
        v.go("accept")
        shot("2_carpeta")
        v.seg_way.b["link"].click()
        v.c_mark.setChecked(True)
        v.e_mark.setText("Estudio Prueba")
        shot("3_enlace")
        v.accept()
        shot("4_editando")
        while v._exporting:
            pump(0.2)
        if m.prog_panel is not None:
            m.prog_panel.close()
        shot("5_hecho")
        print(v.export_note)
        print(sorted(os.listdir(os.path.join(v.out, AD.DIR)))[:3])
    m.dirty = False
    sh.close()
    pump()


if __name__ == "__main__":
    main(sys.argv[1], "marco" in sys.argv[2:], next((tuple(int(v) for v in a.split("x")) for a in sys.argv[2:] if a[0].isdigit()), (1440, 900)))
