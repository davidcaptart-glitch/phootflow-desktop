"""D-439: un solo sitio dice dónde está cada cosa (`storage.home`) y llevar el trabajo a la carpeta PhootFlow copia,
comprueba, cambia y se puede volver, sin borrar nada (`storage.home_move`). Todo en carpetas de prueba."""
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from storage import home as H  # noqa: E402
from storage import home_move as HM  # noqa: E402


def write(p, data=b"x"):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)
    return p


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


class Paths(unittest.TestCase):
    def test_data_reads_appdata_each_time(self):
        with mock.patch.dict(os.environ, {"APPDATA": r"C:\A"}):
            self.assertEqual(H.data("licencia.json"), os.path.join(r"C:\A", "PhootFlow", "licencia.json"))
            self.assertEqual(H.models("x"), os.path.join(r"C:\A", "PhootFlow", "modelos", "x"))

    def test_rel_and_resolve(self):
        home = os.path.expanduser("~")
        self.assertEqual(H.rel(os.path.join(home, "PhootFlow")), "~/PhootFlow")
        self.assertEqual(H.resolve("~/PhootFlow"), os.path.join(home, "PhootFlow"))
        self.assertEqual(H.rel(os.path.join(r"C:\r", "a", "b.json"), r"C:\r"), "a/b.json")
        self.assertEqual(H.resolve("a/b.json", r"C:\r"), os.path.join(r"C:\r", "a", "b.json"))

    def test_nobody_else_computes_appdata_phootflow(self):
        """Fuera de `storage/home.py` nadie calcula `%APPDATA%\\PhootFlow` (salvo lo de otras sesiones, pendiente)."""
        pending = {"champions.py", "flow_media.py", "flow_moments.py", "flow_share.py"}
        pat = re.compile(r"""environ(\.get)?\(?\[?["']APPDATA["'].{0,80}PhootFlow""")
        bad = []
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith((".", "00")) and x not in ("tests", "tools", "build", "dist")]
            for n in fs:
                if n.endswith(".py") and n not in pending and n != "home.py":
                    p = os.path.join(d, n)
                    if pat.search(open(p, encoding="utf-8", errors="replace").read()):
                        bad.append(os.path.relpath(p, ROOT))
        self.assertEqual(bad, [])


class Move(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "Roaming", "PhootFlow")
        self.dest = os.path.join(self.tmp, "Usuario", "PhootFlow")
        self.a = write(os.path.join(self.cfg, "dtf", "proyectos", "j1", "proyecto.pfdtf"), b'{"a": 1}')
        self.b = write(os.path.join(self.cfg, "sports", "proyectos", "c1", "proyecto.pfsports"), b"{}")
        self.faces = write(os.path.join(self.cfg, "sports", "caras", "c1.bin"), b"vec")
        self.lic = write(os.path.join(self.cfg, "licencia.json"), b"{}")
        self.recipe = write(os.path.join(self.cfg, "dtf", "recetas", "r.json"), b"{}")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_untouched_install_reads_as_always(self):
        self.assertEqual(H.work_dir(self.cfg, "dtf/proyectos"), os.path.join(self.cfg, "dtf", "proyectos"))

    def test_copy_check_switch_and_nothing_deleted(self):
        p = HM.plan(self.cfg, self.dest)
        self.assertTrue(p.ok, p.problems)
        self.assertEqual(sorted(p.names), ["dtf/proyectos", "sports/proyectos"])
        r = HM.copy(self.cfg, self.dest)
        self.assertTrue(r.ok, r.failed)
        self.assertTrue(HM.switch(self.cfg, r))
        new = os.path.join(self.dest, "dtf", "proyectos", "j1", "proyecto.pfdtf")
        self.assertEqual(sha(new), sha(self.a))
        for p in (self.a, self.b, self.faces, self.lic, self.recipe):     # lo de antes sigue ahí
            self.assertTrue(os.path.isfile(p), p)
        for p in ("licencia.json", "sports/caras/c1.bin", "dtf/recetas/r.json"):   # lo protegido no se lleva
            self.assertFalse(os.path.exists(os.path.join(self.dest, p)), p)
        self.assertEqual(H.work_dir(self.cfg, "dtf/proyectos"), os.path.join(self.dest, "dtf", "proyectos"))
        self.assertEqual(HM.read_manifest(self.dest)["content"], ["dtf/proyectos", "sports/proyectos"])   # sin archivos
        from dtf.store import STORE
        self.assertEqual(STORE.projects_dir(self.cfg), os.path.join(self.dest, "dtf", "proyectos"))

    def test_never_overwrites_and_does_not_switch(self):
        write(os.path.join(self.dest, "dtf", "proyectos", "j1", "proyecto.pfdtf"), b"otro")
        r = HM.copy(self.cfg, self.dest)
        self.assertFalse(r.ok)
        self.assertFalse(HM.switch(self.cfg, r))
        self.assertEqual(open(os.path.join(self.dest, "dtf", "proyectos", "j1", "proyecto.pfdtf"), "rb").read(), b"otro")
        self.assertEqual(H.moved(self.cfg), ())

    def test_cancelled_halfway_does_not_switch_and_resumes(self):
        n = {"i": 0}

        def cancel():
            n["i"] += 1
            return n["i"] > 1
        r = HM.copy(self.cfg, self.dest, cancel=cancel)
        self.assertTrue(r.cancelled)
        self.assertFalse(HM.switch(self.cfg, r))
        r2 = HM.copy(self.cfg, self.dest)
        self.assertTrue(r2.ok and r2.same == 1 and r2.copied == 1, (r2.same, r2.copied))

    def test_go_back_brings_changes_and_keeps_both_on_conflict(self):
        r = HM.copy(self.cfg, self.dest)
        HM.switch(self.cfg, r)
        write(os.path.join(self.dest, "dtf", "proyectos", "j1", "proyecto.pfdtf"), b'{"a": 2}')   # cambió allí
        write(os.path.join(self.dest, "sports", "proyectos", "c1", "proyecto.pfsports"), b'{"b": 2}')
        write(self.b, b'{"aqui": 1}')                                          # y aquí también: conflicto
        out = HM.back(self.cfg)
        self.assertEqual(out.failed, [])
        self.assertEqual(open(self.a, "rb").read(), b'{"a": 2}')
        self.assertEqual(open(self.b, "rb").read(), b'{"aqui": 1}')
        both = os.path.join(os.path.dirname(self.b), "proyecto (desde la carpeta PhootFlow).pfsports")
        self.assertEqual(open(both, "rb").read(), b'{"b": 2}')
        kept = [os.path.join(d, f) for d, _x, fs in os.walk(os.path.join(self.cfg, ".antes_de_volver")) for f in fs]
        self.assertEqual([open(k, "rb").read() for k in kept], [b'{"a": 1}'])  # lo de antes, guardado aparte
        self.assertEqual(H.work_dir(self.cfg, "dtf/proyectos"), os.path.join(self.cfg, "dtf", "proyectos"))

    def test_pointer_is_relative_to_the_user(self):
        dest = os.path.join(os.path.expanduser("~"), "PhootFlow-prueba-" + os.path.basename(self.tmp))
        try:
            r = HM.copy(self.cfg, dest)
            HM.switch(self.cfg, r)
            self.assertTrue(json.load(open(os.path.join(self.cfg, H.POINTER)))["root"].startswith("~/"))
        finally:
            shutil.rmtree(dest, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
