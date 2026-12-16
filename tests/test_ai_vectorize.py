"""AI Vectorization Engine (ai_core.vectorize): perfiles con el proveedor clásico, saneado de SVG, trabajos,
caché, limpieza, biblioteca e importación. Solo imágenes sintéticas, sin red."""
import os
import sys
import tempfile
import time
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ai_core.jobs import Job, JobQueue  # noqa: E402
from ai_core.vectorize import PROFILES, SvgRejected, VectorizeEngine, VectorizeError, sanitize  # noqa: E402
from ai_core.vectorize import render as R  # noqa: E402


def logo(w=320, h=240):
    a = np.full((h, w, 3), 255, np.uint8)
    cv2.circle(a, (110, 120), 70, (220, 30, 60), -1)
    cv2.rectangle(a, (180, 60), (290, 180), (20, 60, 200), -1)
    return a


def illustration(w=320, h=240):
    y, x = np.mgrid[0:h, 0:w]
    a = np.dstack([(x * 255 // w), (y * 255 // h), np.full((h, w), 140)]).astype(np.uint8)
    cv2.circle(a, (160, 120), 60, (250, 220, 40), -1)
    cv2.line(a, (20, 20), (300, 220), (0, 0, 0), 4)
    return a


def subject_rgba(w=300, h=300):
    a = np.zeros((h, w, 4), np.uint8)
    a[..., :3] = 200
    cv2.ellipse(a, (150, 160), (70, 110), 0, 0, 360, (90, 60, 40, 255), -1)
    return a


class TestSanitize(unittest.TestCase):
    def test_strips_dangerous(self):
        bad = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
               'viewBox="0 0 100 100" onload="alert(1)">'
               '<script>alert(1)</script>'
               '<defs><linearGradient id="g"><stop offset="0" stop-color="#f00"/></linearGradient></defs>'
               '<image href="C:/Windows/win.ini" width="10" height="10"/>'
               '<image xlink:href="http://evil/x.png" width="10" height="10"/>'
               '<foreignObject><div>x</div></foreignObject>'
               '<path d="M0 0 L100 0 L100 100 Z" fill="url(#g)" onclick="x()"/>'
               '<path d="M0 0 L10 10 Z" fill="url(http://evil/#a)"/>'
               '<rect x="1" y="1" width="5" height="5" style="fill:#0f0;behavior:url(x.htc)"/>'
               '<use href="#g"/><a href="javascript:x"><circle r="3"/></a></svg>')
        r = sanitize(bad)
        low = r.svg.lower()
        for word in ("script", "onload", "onclick", "image", "foreignobject", "win.ini", "evil", "javascript",
                     "behavior", "<use", "<a "):
            self.assertNotIn(word, low, word)
        self.assertIn('fill="url(#g)"', r.svg)
        self.assertIn('fill="#00FF00"', r.svg)
        self.assertTrue(r.removed)

    def test_entities_anywhere(self):
        big = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">' + " " * 10000 + \
              '<!DOCTYPE x [<!ENTITY a "b">]><path d="M0 0 L1 1 Z"/></svg>'
        with self.assertRaises(SvgRejected):
            sanitize(big)

    def test_truncated_is_closed(self):
        txt = ('Aquí va: <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 50 50"><g fill="#123456">'
               '<path d="M0 0 L50 0 L50 50 Z"/><path d="M0 0 L5')
        r = sanitize(txt)
        self.assertTrue(r.truncated)
        self.assertEqual(r.stats["paths"], 1)
        self.assertTrue(any("cortada" in w for w in r.warnings))

    def test_viewbox_from_size_and_bad_paths(self):
        r = sanitize('<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0 L9 9 Z" fill="#abc"/>'
                     '<path d="L0 0 nan"/><path d="M0 0 L1e400 1 Z"/></svg>', size=(40, 30))
        self.assertEqual(r.viewbox, (0.0, 0.0, 40.0, 30.0))
        self.assertEqual(r.stats["paths"], 1)
        self.assertIn('fill="#AABBCC"', r.svg)

    def test_rejections(self):
        for txt in ("no hay svg", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><g/></svg>',
                    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">' + "<g>" * 80 +
                    '<path d="M0 0 L1 1 Z"/>' + "</g>" * 80 + "</svg>"):
            with self.assertRaises(SvgRejected):
                sanitize(txt)

    def test_rounds_numbers(self):
        r = sanitize('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                     '<path d="M0.123456 0 L9.99999 3.333333 Z"/></svg>')
        self.assertIn('d="M0.12 0 L10 3.33 Z"', r.svg)


class TestEngine(unittest.TestCase):
    def setUp(self):
        import masks  # resultados que no dependan de si otra prueba configuró el modelo de personas
        self._masks_dir = masks._CFG.get("model_dir")
        masks._CFG["model_dir"] = None
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.join(self.tmp.name, "ia", "vectorizar")
        self.eng = VectorizeEngine(self.base)

    def tearDown(self):
        import masks
        masks._CFG["model_dir"] = self._masks_dir
        self.eng.shutdown()
        self.tmp.cleanup()

    def run_job(self, src, profile, **kw):
        job = self.eng.submit(src, profile, **kw)
        rec = self.eng.wait(job.id, 120)
        self.assertEqual(rec["status"], "done", rec.get("error"))
        return rec

    def test_all_profiles(self):
        for pid in PROFILES:
            src = subject_rgba() if pid == "silhouette" else (logo() if pid == "logo_icon" else illustration())
            rec = self.run_job(src, pid, module="graphics")
            svg = self.eng.clean_svg(rec["id"])
            self.assertGreater(rec["metrics"]["paths"], 0, pid)
            self.assertNotIn("<script", svg)
            for f in ("raw.svg", "clean.svg", "preview.png", "input.png", "job.json"):
                self.assertTrue(os.path.exists(os.path.join(self.base, rec["id"], f)), (pid, f))
            self.assertEqual(rec["provider"], "classic")
            self.assertTrue(rec["local"])

    def test_logo_is_faithful_and_simple(self):
        rec = self.run_job(logo(), "logo_icon")
        self.assertLessEqual(rec["metrics"]["colors"], 4)
        vec = self.eng.import_as(rec["id"], "graphics_vector", module="graphics")
        self.assertEqual(vec["viewbox"], [320, 240])
        prev = R.render(self.eng.clean_svg(rec["id"]), 320, 240, background=(255, 255, 255))
        self.assertGreater(R.fidelity(logo(), prev), 90)
        self.assertEqual(self.eng.store.load_job(rec["id"])["imported_into"][0]["module"], "graphics")

    def test_ssim_metric_and_warning(self):
        rec = self.run_job(illustration(), "flat")
        self.assertGreater(rec["metrics"]["ssim"], 0.8)          # se mide en cada trabajo
        self.assertFalse(any("Poco fiel" in w for w in rec["warnings"]))
        again = self.run_job(illustration(), "flat")             # del caché: la medida viaja con él
        self.assertEqual(again["metrics"]["ssim"], rec["metrics"]["ssim"])
        import dataclasses
        from ai_core.vectorize import profiles as VP
        strict = dataclasses.replace(VP.PROFILES["simplified"], min_ssim=0.999)
        old = VP.PROFILES["simplified"]
        VP.PROFILES["simplified"] = strict
        try:
            rec = self.run_job(illustration(), "simplified")
        finally:
            VP.PROFILES["simplified"] = old
        self.assertTrue(any("forma" in w and "Poco fiel" in w for w in rec["warnings"]), rec["warnings"])
        self.assertEqual(R.ssim(logo(), logo()), 1.0)

    def test_silhouette_uses_alpha(self):
        rec = self.run_job(subject_rgba(), "silhouette")
        prev = R.render(self.eng.clean_svg(rec["id"]), 300, 300)
        self.assertGreater(prev[160, 150, 3], 200)   # dentro del sujeto: tinta
        self.assertLess(prev[10, 10, 3], 20)         # fuera: transparente
        self.assertFalse(any("GrabCut" in w for w in rec["warnings"]))

    def test_file_source_and_cache(self):
        p = os.path.join(self.tmp.name, "logo.png")
        cv2.imwrite(p, cv2.cvtColor(logo(), cv2.COLOR_RGB2BGR))
        a = self.run_job(p, "flat")
        b = self.run_job(p, "flat")
        self.assertIsNone(a["cached_from"])
        self.assertEqual(b["cached_from"], a["id"])
        self.assertEqual(self.eng.clean_svg(a["id"]), self.eng.clean_svg(b["id"]))
        self.assertEqual(b["source"]["path"], os.path.abspath(p))

    def test_bad_requests(self):
        with self.assertRaises(VectorizeError):
            self.eng.submit(os.path.join(self.tmp.name, "no.png"), "flat")
        with self.assertRaises(ValueError):
            self.eng.submit(logo(), "no_existe")
        with self.assertRaises(VectorizeError):
            self.eng.submit(logo(), "flat", module="otro")
        tiny = self.eng.submit(np.zeros((10, 10, 3), np.uint8), "flat")
        rec = self.eng.wait(tiny.id, 30)
        self.assertEqual(rec["status"], "failed")
        self.assertIn("pequeña", rec["error"])

    def test_cancel_queued(self):
        gate = __import__("threading").Event()
        q = JobQueue(1)
        q.submit(Job("x"), lambda j: gate.wait(10))
        j2 = q.submit(Job("y"), lambda j: 1)
        j2.cancel()
        gate.set()
        self.assertTrue(j2.wait(5))
        self.assertEqual(j2.status, "cancelled")
        q.shutdown()

    def test_library_and_cleanup(self):
        rec = self.run_job(logo(), "logo_icon")
        asset = self.eng.import_as(rec["id"], "library", name="Mi logo")
        self.assertTrue(os.path.exists(asset["path"]))
        self.assertEqual(asset["meta"]["job"], rec["id"])
        self.assertTrue(os.path.dirname(asset["path"]).endswith("vectores"))
        # uno viejo sin guardar se borra; el guardado en la biblioteca no
        old = self.run_job(illustration(), "flat")
        for r in (old, self.eng.store.load_job(rec["id"])):
            r["created"] -= 30 * 86400
            self.eng.store.save_job(r)
        self.assertEqual(self.eng.store.cleanup(), 1)
        self.assertIsNone(self.eng.store.load_job(old["id"]))
        self.assertIsNotNone(self.eng.store.load_job(rec["id"]))

    def test_cleanup_size_cap_lru(self):
        a = self.run_job(logo(), "flat")
        b = self.run_job(illustration(), "flat")
        kept = self.run_job(logo(), "logo_icon")
        self.eng.import_as(kept["id"], "graphics_vector", module="graphics")   # importado: no se borra nunca
        st = self.eng.store
        jj = lambda r: st.path(r["id"], "job.json")  # noqa: E731
        os.utime(jj(a), (time.time() - 500, time.time() - 500))
        os.utime(jj(b), (time.time() - 100, time.time() - 100))
        self.assertEqual(st.cleanup(), 0)                                # por debajo del tope
        key = "k"
        st.cache_put(key, a["id"])
        self.assertEqual(st.cache_get(key), a["id"])                     # acierto = uso: ahora a es el más nuevo
        size_a = st._size(os.path.join(st.base, a["id"]))
        self.assertEqual(st.cleanup(max_bytes=size_a + 10), 1)            # cabe a sola: se va b, la más antigua
        self.assertIsNone(st.load_job(b["id"]))
        self.assertIsNotNone(st.load_job(a["id"]))
        self.assertEqual(st.cleanup(max_bytes=0), 1)                     # a también; el importado queda
        self.assertIsNotNone(st.load_job(kept["id"]))
        self.assertIsNone(st.cache_get(key))

    def test_interrupted_jobs_marked_failed(self):
        self.eng.store.save_job({"id": "vz_20260101_000000_abcdef", "status": "running", "created": time.time()})
        self.assertEqual(self.eng.store.mark_interrupted(), 1)
        self.assertEqual(self.eng.store.load_job("vz_20260101_000000_abcdef")["status"], "failed")

    def test_vector_import(self):
        try:
            import vector_svg  # noqa: F401
        except ImportError:
            self.skipTest("VECTOR no está en esta copia")
        rec = self.run_job(logo(), "logo_icon")
        group, rep = self.eng.import_as(rec["id"], "vector_nodes", module="vector")
        self.assertGreater(rep.shapes, 0)
        self.assertFalse(rep.ignored)

    def test_export_files(self):
        rec = self.run_job(logo(), "simplified")
        s = self.eng.import_as(rec["id"], "file_svg", dest=os.path.join(self.tmp.name, "o.svg"))
        p = self.eng.import_as(rec["id"], "file_png", dest=os.path.join(self.tmp.name, "o.png"), size=640)
        self.assertTrue(os.path.getsize(s) > 100)
        self.assertEqual(cv2.imread(p).shape[1], 640)

    def test_profiles_listing(self):
        ps = self.eng.profiles()
        self.assertEqual(len(ps), 8)
        self.assertTrue(all(p["available"] and p["provider"] == "classic" for p in ps))


if __name__ == "__main__":
    unittest.main()
