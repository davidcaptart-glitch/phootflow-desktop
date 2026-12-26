"""D-447: los ajustes de QSettings son de la persona activa. Con una sola, lo de siempre; lo del equipo, para todas."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import aislar  # noqa: E402

aislar.activate()

from storage import home as H  # noqa: E402
import user_settings as US  # noqa: E402


class PerPerson(unittest.TestCase):
    def setUp(self):
        self.assertTrue(US.install())
        from PySide6.QtCore import QSettings
        self.QS = QSettings
        self.b = H.base()
        self.saved = H.users(self.b)
        H._write_users(self.b, {})
        q = QSettings("PhootFlow", "PhootFlow")
        for k in ("prueba/recientes", "input_mode", "views/windows"):
            q.remove(k)
        q.sync()

    def tearDown(self):
        H._write_users(self.b, self.saved)

    def put(self, key, value):
        q = self.QS("PhootFlow", "PhootFlow")
        q.setValue(key, value)
        q.sync()

    def get(self, key):
        return self.QS("PhootFlow", "PhootFlow").value(key)

    def be(self, uid, first="ana"):
        d = H.users(self.b)
        d.setdefault("users", {})[uid] = {"name": uid}
        d["first"], d["active"] = first, uid
        H._write_users(self.b, d)

    def test_one_person_as_always(self):
        self.put("prueba/recientes", "de siempre")
        self.assertIsNone(US.person_ini("PhootFlow", "PhootFlow"))
        self.be("ana")                                       # la primera: también lo de siempre
        self.assertEqual(self.get("prueba/recientes"), "de siempre")

    def test_each_person_her_own_and_the_machine_shared(self):
        self.be("ana")
        self.put("prueba/recientes", "de Ana")
        self.put("input_mode", "pen")
        self.be("luis")
        self.assertIsNone(self.get("prueba/recientes"))     # Luis no ve los recientes de Ana
        self.assertEqual(self.get("input_mode"), "pen")      # el modo de entrada es del equipo
        self.put("prueba/recientes", "de Luis")
        self.put("views/windows", "dos pantallas")
        ini = US.person_ini("PhootFlow", "PhootFlow")
        self.assertTrue(ini.startswith(H.user_root(self.b, "luis")))
        self.assertTrue(os.path.isfile(ini))
        self.be("ana")
        self.assertEqual(self.get("prueba/recientes"), "de Ana")   # Ana lo tiene todo al volver
        self.assertEqual(self.get("views/windows"), "dos pantallas")

    def test_no_arguments_and_files_untouched(self):
        self.be("luis")
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.setOrganizationName("PhootFlow")
        QCoreApplication.setApplicationName("PhootFlow")
        self.QS().setValue("prueba/recientes", "x")
        self.assertEqual(self.get("prueba/recientes"), "x")
        p = os.path.join(H.base(), "otro.ini")
        f = self.QS(p, self.QS.Format.IniFormat)             # un archivo concreto, tal cual
        self.assertEqual(os.path.normcase(os.path.normpath(f.fileName())), os.path.normcase(p))

    def test_tablets_belong_to_the_machine(self):
        from draw import input as DI
        luis = H.user_root(self.b, "luis")
        self.be("luis")
        self.assertEqual(os.path.normcase(H.machine_dir(luis)), os.path.normcase(self.b))
        self.assertTrue(DI.DeviceStore(luis).path.startswith(os.path.join(self.b, "dibujo")))


if __name__ == "__main__":
    unittest.main()
