"""Bordes y costuras de las 7 prendas ya caídas: el cuello es un aro liso (no hace dientes) y no quedan agujeros entre
piezas. La caída se acorta para que la prueba no tarde; las piezas y las medidas son las del catálogo."""
import os
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import _qt_env  # noqa: E402,F401
import fashion_garments as FG  # noqa: E402
import fashion_mesh as FM  # noqa: E402
import fashion_sim as FS  # noqa: E402

SECONDS = 0.7


def turning(line: np.ndarray) -> float:
    """Grados que gira en total una línea cerrada: 360 un aro, muchos más si hace dientes."""
    e = FM._unit(np.diff(np.concatenate([line, line[:2]]), axis=0))
    return float(np.degrees(np.arccos(np.clip(np.sum(e[1:] * e[:-1], axis=1), -1, 1))).sum())


def edge_line(m: dict, pid: str, name: str) -> np.ndarray:
    return m["pieces"][pid]["pos"][m["pieces"][pid]["edge_idx"][name]]


def gaps(m: dict) -> dict:
    """{costura: rendija máxima en mm}, mirando desde los dos lados."""
    out = {}
    for name, (pid, edge), target in m["seams"]:
        a, b = edge_line(m, pid, edge), np.asarray(target, float)
        g = float(FM._polyline_dist(a, b).max())
        if not name.startswith("Escote de capucha"):          # cada mitad solo cubre media línea del escote
            g = max(g, float(FM._polyline_dist(b, a).max()))
        out[name] = g
    return out


class SeamsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = FG.catalog(tempfile.gettempdir() + "/sin-prendas-propias")
        sim = FS.simulate
        with mock.patch.object(FS, "simulate", lambda *a, **k: sim(*a, **{**k, "seconds": SECONDS})), \
                mock.patch.object(FM, "ambient_occlusion", lambda m: [pc.update(ao=np.ones((len(pc["pos"]), 2))) for pc in m["pieces"].values()]):
            cls.m = {gid: FS.drape(d) for gid, d in cls.cat.items()}

    def test_son_las_siete(self):
        self.assertEqual(len(self.m), 7)

    def test_sin_agujeros_entre_piezas(self):
        for gid, m in self.m.items():
            for name, g in gaps(m).items():
                with self.subTest(prenda=gid, costura=name):
                    self.assertLess(g, 1.6)

    def test_el_cuello_no_hace_dientes(self):
        for gid, m in self.m.items():
            for pid, pc in m["pieces"].items():
                if pc["draft"] == "band" and pc.get("role") != "collar":
                    free = "top" if pc.get("role") == "neck" else "bottom"
                    with self.subTest(prenda=gid, pieza=pid):
                        self.assertLess(turning(edge_line(m, pid, free)[:-1]), 460)
            with self.subTest(prenda=gid, pieza="escote"):
                ring = np.concatenate([edge_line(m, "front", "neck")[:-1], edge_line(m, "back", "neck")[:-1]])
                self.assertLess(turning(ring), 460)

    def test_el_patron_no_cambia(self):
        for gid, m in self.m.items():
            for pid, pc in FM.build(self.cat[gid], folds=False, finish=False)["pieces"].items():
                self.assertTrue(np.array_equal(pc["uv"], m["pieces"][pid]["uv"]), (gid, pid))


if __name__ == "__main__":
    unittest.main()
