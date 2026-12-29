"""Backoffice ampliado, pieza 1 (D-492): Usuarios e Historial en la función «admin», con Node
(tests/backoffice_usuarios.test.mjs). Sin Docker corren solo las pruebas sin base."""
from __future__ import annotations

import os
import subprocess
import unittest

from tests.licencias_pg import Pg, available
from tests.test_cuenta_funcion import NODE, _node_ok

HERE = os.path.dirname(os.path.abspath(__file__))


def run_node(env_extra: dict | None = None, archivo: str = "backoffice_usuarios.test.mjs") -> subprocess.CompletedProcess:
    env = dict(os.environ, **(env_extra or {}))
    return subprocess.run([NODE, "--test", os.path.join(HERE, archivo)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=600, env=env)


@unittest.skipUnless(_node_ok(), "sin Node con TypeScript")
class BackofficeFuncion(unittest.TestCase):
    def test_sin_base(self):
        r = run_node()
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("pass 4", r.stdout)
        r = run_node(archivo="backoffice_ayuda.test.mjs")
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("pass 5", r.stdout)
        r = run_node(archivo="backoffice_pagos.test.mjs")
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("pass 4", r.stdout)

    @unittest.skipIf(available(), available())
    def test_con_base(self):
        pg = Pg("pf-backoffice-fn")
        try:
            pg.start()
        except RuntimeError as e:
            self.skipTest(str(e))
        try:
            pg.base(hasta="014")
            pg.apply("024_backoffice_usuarios.sql")
            pg.apply("025_backoffice_pagos.sql")
            pg.apply("026_backoffice_inicio.sql")
            r = run_node({"PF_PG_CONTENEDOR": pg.name})
            self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])
            self.assertIn("pass 5", r.stdout)
            r = run_node({"PF_PG_CONTENEDOR": pg.name}, "backoffice_pagos.test.mjs")
            self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])
            self.assertIn("pass 5", r.stdout)
        finally:
            pg.stop()

    @unittest.skipIf(available(), available())
    def test_ayuda_dos_pasos_con_base(self):
        """Trozo D (027): dos personas, la espera acortada y la dueña de verdad aún puede pararla."""
        pg = Pg("pf-ayuda-fn")
        try:
            pg.start()
        except RuntimeError as e:
            self.skipTest(str(e))
        try:
            pg.base(hasta="014")
            for m in ("023_dos_pasos.sql", "024_backoffice_usuarios.sql", "027_dos_pasos_ayuda.sql"):
                pg.apply(m)
            r = run_node({"PF_PG_CONTENEDOR": pg.name}, "backoffice_ayuda.test.mjs")
            self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])
            self.assertIn("pass 6", r.stdout)
            with self.assertRaises(Exception) as e:            # la 023 no se deshace con la 027 puesta
                pg.apply("023_dos_pasos_down.sql")
            self.assertIn("antes_027_down", str(e.exception))
            self.assertEqual(pg.sql("select to_regclass('identidad.retiradas') is not null"), "t")
            pg.apply("027_dos_pasos_ayuda_down.sql")          # sin ayudadas en marcha: vuelve atrás
            self.assertEqual(pg.sql("select to_regclass('licencia.dos_pasos_ayudas') is null"), "t")
            self.assertIn("cerrar_otras", pg.sql(        # 027_down no quita el arreglo de G3 (P3)
                "select pg_get_functiondef('identidad.retirada_completar(uuid,uuid)'::regprocedure)"))
        finally:
            pg.stop()


if __name__ == "__main__":
    unittest.main()
