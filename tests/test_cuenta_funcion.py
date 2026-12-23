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
        self.assertIn("pass 16", r.stdout)


if __name__ == "__main__":
    unittest.main()
