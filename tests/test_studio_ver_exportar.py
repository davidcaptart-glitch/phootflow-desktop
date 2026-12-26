"""Cierre de STUDIO: lo que se ve (la vista y el zoom) es lo que se exporta, y el grano de una foto no cambia de un día
para otro."""
import tests._qt_env  # noqa: F401
import subprocess
import sys
import unittest

import cv2
import numpy as np

import masks as M
import studio_engine as SE
from tests import studio_scenes as SC


def _mask(kind, **params):
    m = M.new_mask(kind)
    m["adj"]["exposure"] = 1.0
    m["params"].update(params)
    return m


class VerExportar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lin = SC.room(1500, 1000)

    def _pair(self, box=(0.45, 0.4, 0.65, 0.6), **kw):
        SE.drop_kept()
        s = SE.new_settings(**kw)
        full = SE.render(self.lin, s, seed=SE.seed_of("a.jpg"), key="a.jpg#full", native=1500, display=True)
        h, w = full.shape[:2]
        z = SE.zone(self.lin, s, box, "a.jpg")
        y, x = round(box[1] * h), round(box[0] * w)
        return z, full[y:y + z.shape[0], x:x + z.shape[1]]

    def test_el_zoom_es_lo_que_se_exporta(self):
        for name, kw in {
            "máscara radial": dict(masks=[_mask("radial")]),
            "degradado lineal": dict(masks=[_mask("linear")]),
            "por luminancia": dict(masks=[_mask("luma")]),
            "pincel": dict(masks=[_mask("brush", strokes=[[0.5, 0.5, 0.06, 1], [0.6, 0.55, 0.05, 1]])]),
            "viñeta": dict(vignette=-70),
            "grano clásico": dict(grain=70),
            "grano orgánico": dict(grain=70, grain_model="organic", grain_color=40),
            "blanco y negro": dict(bw=True),
            "película": dict(film_age=70, chroma_ab=60, halation=50),
            "giro y máscara": dict(angle=3.0, masks=[_mask("radial")]),
        }.items():
            with self.subTest(name):
                z, f = self._pair(**kw)
                self.assertEqual(z.shape, f.shape)
                self.assertLess(float(np.abs(z - f).max()) * 255, 3.0)

    def test_el_zoom_nota_la_mascara(self):
        """La máscara cae en su sitio de la foto, no en el centro del trozo ampliado."""
        fuera = (0.0, 0.0, 0.1, 0.1)
        z, _ = self._pair(box=fuera, masks=[_mask("radial", cx=0.8, cy=0.8, rx=0.1, ry=0.1)])
        y, _ = self._pair(box=fuera)
        self.assertLess(float(np.abs(z - y).max()), 0.01)

    def test_mover_un_control_no_acumula_revelados(self):
        """Ampliada una foto en B/N, mover un control muchas veces solo revela entera la primera y la última."""
        import threading
        import time
        from unittest import mock
        SE.drop_kept()
        real, whole, out = SE.render, [], []

        def slow(lin, s, *a, **k):
            if "#full" in k.get("key", ""):
                whole.append(s["contrast"])
                time.sleep(0.5)
            return real(lin, s, *a, **k)

        def job(c):
            try:
                out.append((c, SE.zone(self.lin, SE.new_settings(bw=True, contrast=c), (0, 0, 0.2, 0.2), "a.jpg")))
            except SE.Superseded:
                pass
        with mock.patch.object(SE, "render", slow):
            ts = [threading.Thread(target=job, args=(c,)) for c in range(1, 7)]
            for t in ts:
                t.start()
                time.sleep(0.03)
            for t in ts:
                t.join()
        self.assertEqual(whole, [1, 6])
        self.assertEqual(out[-1][0], 6)

    def test_la_semilla_no_cambia(self):
        out = subprocess.run([sys.executable, "-c", "import studio_engine as SE; print(SE.seed_of(r'C:/x/DSC1.ARW'))"],
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(int(out.stdout.strip().splitlines()[-1]), SE.seed_of("D:/otra/DSC1.ARW"))

    def test_el_sujeto_es_el_mismo(self):
        """Con desenfoque de fondo, la vista reducida y la exportación desenfocan lo mismo."""
        s = SE.new_settings(bokeh=60)
        small = cv2.resize(self.lin, (900, 600), interpolation=cv2.INTER_AREA)
        a = SE.render(small, s, key="b.jpg", native=1500, display=True)
        b = SE.render(self.lin, s, key="b.jpg#full", native=1500, display=True)
        b = cv2.resize(b, (900, 600), interpolation=cv2.INTER_AREA)
        d = np.abs(cv2.GaussianBlur(a, (0, 0), 6) - cv2.GaussianBlur(b, (0, 0), 6))
        self.assertLess(float(d.max()) * 255, 14)


if __name__ == "__main__":
    unittest.main()
