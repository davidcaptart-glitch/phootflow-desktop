"""La lógica de la función «cuenta» (TypeScript) con Node: tests/cuenta_funcion.test.mjs. Se salta sin Node ≥ 23."""
from __future__ import annotations

import os
import shutil
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")


def _node_ok() -> bool:
    if not NODE:
        return False
    try:
        r = subprocess.run([NODE, "-e", "process.stdout.write(String(!!process.features.typescript))"],
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip() == "true"
    except (OSError, subprocess.TimeoutExpired):
        return False


def run_node(env_extra: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ, **(env_extra or {}))
    return subprocess.run([NODE, "--test", os.path.join(HERE, "cuenta_funcion.test.mjs")], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=600, env=env)


@unittest.skipUnless(_node_ok(), "sin Node con TypeScript")
class CuentaFuncion(unittest.TestCase):
    def test_logica(self):
        r = run_node()
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("pass 27", r.stdout)


# La base real de hoy (29-12-2026): 001-005, 008, 010-015, 017-019 y 021; sin 016, 020 ni 022-026. La función
# «cuenta» nueva tiene que valer contra ella (sin la 020 «entrar» se aparta; sin la 023, los dos pasos), y con la 020
# y la 023 encima, como queda tras el despliegue.
HOY = ["017_plazos_conservacion.sql", "018_licencia_personal_pcs.sql", "019_modulos_3d.sql",
       "021_founder_modulos_pcs.sql"]


@unittest.skipUnless(_node_ok(), "sin Node con TypeScript")
class CuentaContraLaBaseReal(unittest.TestCase):
    def _con(self, extra: list[str]):
        from tests.licencias_pg import Pg, available
        if available():
            self.skipTest(available())
        pg = Pg("pf-cuenta-hoy")
        try:
            pg.start()
        except RuntimeError as e:
            self.skipTest(str(e))
        try:
            pg.base(hasta="015")
            for m in HOY + extra:
                pg.apply(m)
            r = run_node({"PF_PG_CONTENEDOR": pg.name})
            self.assertEqual(r.returncode, 0, r.stdout[-4000:] + r.stderr[-2000:])
            self.assertIn("pass 28", r.stdout)
        finally:
            pg.stop()

    def test_la_base_de_hoy(self):
        self._con([])

    def test_con_la_020_y_la_023(self):
        self._con(["020_limite_ver.sql", "023_dos_pasos.sql"])


if __name__ == "__main__":
    unittest.main()
