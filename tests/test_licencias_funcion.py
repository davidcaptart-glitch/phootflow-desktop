"""Función «licencias» con Node (tests/licencias_funcion.test.mjs): los dos caminos, con la clave y con la cuenta
PHOOTFLOW (fase 5, D-290), contra la base de verdad con la 001…014 si hay Docker en WSL con `postgres:16`
(tests/licencias_pg.py). Sin Node ≥ 23 se salta; sin Docker corren solo las pruebas que no necesitan la base."""
from __future__ import annotations

import os
import subprocess
import unittest

from tests.licencias_pg import Pg, available
from tests.test_cuenta_funcion import NODE, _node_ok

HERE = os.path.dirname(os.path.abspath(__file__))


def run_node(env_extra: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ, **(env_extra or {}))
    return subprocess.run([NODE, "--test", os.path.join(HERE, "licencias_funcion.test.mjs")], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=600, env=env)


@unittest.skipUnless(_node_ok(), "sin Node con TypeScript")
class LicenciasFuncion(unittest.TestCase):
    def test_sin_base(self):
        r = run_node()
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("pass 2", r.stdout)

    @unittest.skipIf(available(), available())
    def test_con_base(self):
        pg = Pg("pf-licencias-lic")
        try:
            pg.start()
        except RuntimeError as e:
            self.skipTest(str(e))
        try:
            pg.base(hasta="015")
            r = run_node({"PF_PG_CONTENEDOR": pg.name})              # sin la 022
            self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])
            self.assertIn("fail 0", r.stdout)
            pg.apply("022_turnos_gratuitos.sql")                       # con la 022: apagada y encendida
            r = run_node({"PF_PG_CONTENEDOR": pg.name})
            self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])
            self.assertIn("fail 0", r.stdout)
            self.assertIn("skipped 0", r.stdout)
        finally:
            pg.stop()


if __name__ == "__main__":
    unittest.main()
