"""Funciones «pagos» y «tienda» de LICENSING con Node (tests/pagos_tienda.test.mjs) contra el Stripe simulado y, si hay
Docker en WSL con `postgres:16`, contra la base de verdad con la 005 y la 008 (tests/licencias_pg.py). Sin Node ≥ 23
se salta; sin Docker corren solo las pruebas que no necesitan la base."""
from __future__ import annotations

import os
import subprocess
import unittest

from tests.licencias_pg import Pg, available
from tests.test_cuenta_funcion import NODE, _node_ok

HERE = os.path.dirname(os.path.abspath(__file__))


def run_node(env_extra: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ, **(env_extra or {}))
    return subprocess.run([NODE, "--test", os.path.join(HERE, "pagos_tienda.test.mjs")], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=900, env=env)


@unittest.skipUnless(_node_ok(), "sin Node con TypeScript")
class PagosTienda(unittest.TestCase):
    def test_sin_base(self):
        r = run_node()
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("pass 7", r.stdout)

    @unittest.skipIf(available(), available())
    def test_con_base(self):
        pg = Pg("pf-licencias-fn")
        try:
            pg.start()
        except RuntimeError as e:
            self.skipTest(str(e))
        try:
            pg.base(hasta="014")
            for m in ("018_licencia_personal_pcs.sql", "019_modulos_3d.sql", "021_founder_modulos_pcs.sql"):
                pg.apply(m)
            r = run_node({"PF_PG_CONTENEDOR": pg.name})
            self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])
            self.assertIn("pass 43", r.stdout)
            self.assertIn("fail 0", r.stdout)
        finally:
            pg.stop()


if __name__ == "__main__":
    unittest.main()
