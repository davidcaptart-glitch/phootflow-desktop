"""Registro de errores, fase 2 (captura local, sin Qt y sin red): limpieza, huella, cola, ganchos y cierre en seco."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import errores  # noqa: E402
from errores import captura as C  # noqa: E402
from errores import cola as Q  # noqa: E402
from errores import huella as H  # noqa: E402
from errores import limpiar as L  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="pf_err_")     # = la carpeta de datos (también la de INSIGHTS)
        self.dir = os.path.join(self.root, "errores")
        os.makedirs(self.dir)
        self.old = os.environ.get("PHOOTFLOW_ERRORES_DIR")
        os.environ["PHOOTFLOW_ERRORES_DIR"] = self.dir
        os.environ.pop("PHOOTFLOW_ERRORES", None)
        self.hooks = (sys.excepthook, threading.excepthook)

    def tearDown(self):
        errores.uninstall()
        sys.excepthook, threading.excepthook = self.hooks
        if self.old is None:
            os.environ.pop("PHOOTFLOW_ERRORES_DIR", None)
        else:
            os.environ["PHOOTFLOW_ERRORES_DIR"] = self.old
        shutil.rmtree(self.root, ignore_errors=True)


class Limpiar(unittest.TestCase):
    def test_rutas_de_usuario(self):
        t = L.clean_text(r"[Errno 2] No such file: 'C:\\Users\\Ana\\Pictures\\Boda Ana y Luis\\DSC01234.ARW'")
        self.assertNotIn("Ana", t)
        self.assertNotIn("DSC01234", t)
        self.assertIn("<usuario>", t)
        self.assertIn("*.ARW", t)

    def test_unidad_conserva_carpetas_de_phootflow(self):
        t = L.clean_path(r"E:\2026\Boda\Editadas\Entrega\Color\DSC0001.jpg")
        self.assertEqual(t, "<unidad>\\…\\Editadas\\Entrega\\Color\\*.jpg")

    def test_red_y_file_url(self):
        self.assertTrue(L.clean_path(r"\\nas\clientes\Pepe\a.tif").startswith("<red>"))
        self.assertNotIn("Pepe", L.clean_text("file:///C:/Users/Pepe/a.png"))

    def test_codigo_y_bibliotecas(self):
        here = os.path.join(L.APP_DIR, "studio_engine.py")
        self.assertEqual(L.clean_path(here), "studio_engine.py")
        self.assertEqual(L.clean_path(r"D:\x\Lib\site-packages\cv2\__init__.py"), "<py>/cv2/__init__.py")
        self.assertEqual(L.clean_path(r"C:\Users\Ana\AppData\Local\Temp\_MEI8842\engine.py"), "engine.py")

    def test_datos_de_phootflow(self):
        p = os.path.join(os.environ.get("APPDATA", r"C:\x"), "PhootFlow", "estilos", "Boda Ana.json")
        self.assertEqual(L.clean_path(p), "<datos>\\estilos\\*.json")
        p = os.path.join(os.environ.get("APPDATA", r"C:\x"), "PhootFlow", "licencia.json")
        self.assertEqual(L.clean_path(p), "<datos>\\licencia.json")

    def test_correo_url_secretos_numeros(self):
        t = L.clean_text("ana@x.com https://abc.supabase.co/f?token=1 Bearer abc.def tel 612345678 "
                         "PF-ABCD-1234 eyJhbGciOi.eyJzdWIi.sig 3f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c")
        for bad in ("ana@", "token", "612345678", "ABCD-1234", "eyJ", "3f9a8b7c"):
            self.assertNotIn(bad, t)
        self.assertIn("<url:abc.supabase.co>", t)

    def test_literales(self):
        self.assertEqual(L.clean_text("KeyError('crop')"), "KeyError('crop')")
        self.assertEqual(L.clean_text("KeyError('Boda Ana')"), "KeyError(<texto:8>)")
        self.assertIn("shape (4000,6000,3)", L.clean_text("from shape (4000,6000,3) into"))

    def test_corte(self):
        self.assertLessEqual(len(L.clean_text("x " * 1000)), L.MAX_MSG)
        self.assertLessEqual(len(L.clean_comment("y" * 5000)), L.MAX_COMMENT)

    def test_nunca_lanza(self):
        self.assertIsInstance(L.clean_text(object()), str)
        self.assertEqual(L.clean_path(None), "<ruta>")

    def test_listas_cerradas_en_minusculas(self):
        self.assertIn("editadas", L.KEEP_DIRS)
        self.assertIn("analisis.json", L.KEEP_FILES)


def _fail(secret):
    private_local = secret  # noqa: F841 — no debe aparecer en el informe
    return {}["clave_" + "x"]


class Huella(unittest.TestCase):
    def _exc(self, fn, *a):
        try:
            fn(*a)
        except Exception as e:
            return e

    def test_sin_variables_locales(self):
        d = H.describe(self._exc(_fail, "DATO-SECRETO-DEL-CLIENTE"))
        self.assertNotIn("DATO-SECRETO", json.dumps(d))
        self.assertEqual(d["tipo"], "KeyError")
        self.assertEqual(d["pila"][-1]["fn"], "_fail")

    def test_misma_huella_sin_lineas(self):
        p1 = [{"f": "studio_engine.py", "l": 10, "fn": "render"}, {"f": "<py>/cv2/__init__.py", "l": 1, "fn": "x"}]
        p2 = [{"f": "studio_engine.py", "l": 99, "fn": "render"}, {"f": "<py>/cv2/__init__.py", "l": 7, "fn": "x"}]
        self.assertEqual(H.fingerprint("ValueError", p1), H.fingerprint("ValueError", p2))
        self.assertNotEqual(H.fingerprint("ValueError", p1), H.fingerprint("KeyError", p1))
        self.assertEqual(H.key_frames(p1), ["studio_engine:render", "cv2:x"])

    def test_recursion_y_envoltorios(self):
        p = [{"f": "actions/bind.py", "l": 1, "fn": "_run"}] + [{"f": "a.py", "l": i, "fn": "f"} for i in range(5)]
        self.assertEqual(H.key_frames(p), ["a:f"])

    def test_version_aparte(self):
        h = H.fingerprint("X", [{"f": "a.py", "l": 1, "fn": "f"}])
        self.assertNotEqual(H.with_version(h, "0.12"), H.with_version(h, "0.13"))

    def test_encadenadas_y_privado(self):
        def inner():
            try:
                raise ValueError("Ana")
            except ValueError as e:
                raise errores.privado(KeyError("Pepe Pérez")) from e
        d = H.describe(self._exc(inner))
        self.assertEqual(d["mensaje"], "<privado>")
        self.assertEqual(d["causas"][0]["mensaje"], "<privado>")

    def test_muchos_marcos(self):
        def rec(n):
            return rec(n - 1) if n else 1 / 0
        d = H.describe(self._exc(rec, 100))
        self.assertTrue(any("omitidos" in f for f in d["pila"]))
        self.assertLessEqual(len(d["pila"]), H.MAX_FRAMES + 1)

    def test_volcado_nativo(self):
        text = ('Windows fatal exception: access violation\n\nThread 0x00001 (most recent call first):\n'
                '  File "C:\\Users\\Ana\\x\\otro.py", line 3 in espera\n\n'
                'Current thread 0x00002 (most recent call first):\n'
                '  File "%s", line 50 in paint\n  File "%s", line 10 in main\n'
                % (os.path.join(L.APP_DIR, "edits.py"), os.path.join(L.APP_DIR, "app.py")))
        d = H.parse_native(text)
        self.assertEqual(d["tipo"], "NativeCrash:0xC0000005")
        self.assertEqual([f["fn"] for f in d["pila"]], ["main", "paint"])
        self.assertNotIn("Ana", json.dumps(d))
        self.assertIsNone(H.parse_native("nada"))


class Cola(Base):
    def _rep(self, h="h1", nivel="error"):
        return {"nivel": nivel, "huella": h, "pila": [{"f": "a.py", "l": 1, "fn": "f"}], "ocurrido": Q.now_iso()}

    def test_junta_la_misma_huella(self):
        a = Q.save(self._rep())
        b = Q.save(self._rep())
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(Q.pending()), 1)
        self.assertEqual(Q.pending()[0]["veces"], 2)
        Q.save(self._rep("h2"))
        self.assertEqual(len(Q.pending()), 2)

    def test_manual_no_se_junta(self):
        Q.save({"nivel": "manual", "huella": None})
        Q.save({"nivel": "manual", "huella": None})
        self.assertEqual(len(Q.pending()), 2)

    def test_topes(self):
        for i in range(Q.MAX_PENDING + 5):
            Q.save(self._rep("h%d" % i))
        self.assertLessEqual(len(Q.pending()), Q.MAX_PENDING)
        r = Q.pending()[0]
        path = os.path.join(self.dir, "pendientes", r["id"] + ".json")
        old = time.time() - (Q.MAX_DAYS + 1) * 86400
        os.utime(path, (old, old))
        Q.prune()
        self.assertIsNone(Q.get(r["id"]))

    def test_marcar_y_borrar(self):
        r = Q.save(self._rep())
        Q.mark_to_send(r["id"], "falló en C:\\Users\\Ana\\a.jpg, escribid a ana@x.com", True)
        r2 = Q.get(r["id"])
        self.assertTrue(r2["para_enviar"])
        self.assertNotIn("Ana", r2["comentario"])
        self.assertNotIn("ana@", r2["comentario"])
        self.assertEqual(Q.delete_all(), 1)
        self.assertEqual(Q.pending(), [])

    def test_id_y_ajustes(self):
        a = Q.report_id()
        self.assertEqual(a, Q.report_id())
        self.assertEqual(len(a), 32)
        self.assertNotEqual(Q.new_report_id(), a)
        self.assertFalse(Q.sending())                       # apagado por defecto
        Q.set_sending(True)
        self.assertTrue(Q.sending())
        import insights_consent as IC
        self.assertTrue(IC.perms(Q.cfg_dir())["diagnostics"])  # D-148: es el mismo permiso
        self.assertEqual(IC.history(Q.cfg_dir())[-1]["origen"], "ajustes")

    def _old(self, enviar, diag):
        import insights_consent as IC
        cfg = Q.cfg_dir()
        if diag is not None:
            IC.save(cfg, dict(IC.none(), diagnostics=diag), "ventana")
        Q._write(os.path.join(self.dir, "ajustes.json"), json.dumps({"enviar": enviar}))
        return cfg

    def test_migracion_gana_lo_mas_privado(self):
        import insights_consent as IC
        cfg = self._old("nunca", True)              # Diagnóstico sí, errores no → apagado
        self.assertFalse(Q.sending())
        self.assertEqual(IC.history(cfg)[-1]["origen"], "migracion")
        self.assertEqual(len(IC.history(cfg)), 2)   # el registro se conserva y crece
        self.assertNotIn("enviar", Q.settings())

    def test_migracion_errores_si_diagnostico_no(self):
        import insights_consent as IC
        cfg = self._old("siempre", False)
        self.assertFalse(Q.sending())
        self.assertEqual(len(IC.history(cfg)), 1)   # no hacía falta cambiar nada

    def test_migracion_los_dos_encendidos(self):
        self._old("siempre", True)
        self.assertTrue(Q.sending())

    def test_migracion_sin_contestar(self):
        self._old("siempre", None)
        self.assertFalse(Q.sending())


class Captura(Base):
    def test_ganchos_encadenados_y_hilo(self):
        seen = []
        sys.excepthook = lambda *a: seen.append("main")
        threading.excepthook = lambda a: seen.append("thread")
        self.assertTrue(errores.install())
        self.assertFalse(errores.install())
        got = []
        errores.add_listener(got.append)
        errores.set_context(entorno="studio", sesion_fotos=1200)

        def boom():
            raise RuntimeError("en C:\\Users\\Ana\\Boda\\x.ARW")
        t = threading.Thread(target=boom, name="hilo-prueba")
        t.start()
        t.join()
        try:
            raise ValueError("x")
        except ValueError:
            sys.excepthook(*sys.exc_info())
        self.assertEqual(seen, ["thread", "main"])
        reps = errores.pending()
        self.assertEqual(len(reps), 2)
        r = next(x for x in reps if x["tipo"] == "RuntimeError")
        self.assertEqual(r["hilo"], "hilo-prueba")
        self.assertEqual(r["contexto"]["entorno"], "studio")
        self.assertEqual(r["contexto"]["sesion_fotos"], "500-2000")
        self.assertEqual(r["rastro"][0]["k"], "entorno")
        self.assertNotIn("Ana", json.dumps(r))
        self.assertEqual(len(got), 2)
        errores.uninstall()
        self.assertIs(threading.excepthook, threading.excepthook)

    def test_report_aviso_no_avisa_y_frena(self):
        errores.install(fault=False)
        got = []
        errores.add_listener(got.append)
        for _ in range(3):
            try:
                {}["k"]
            except KeyError as e:
                errores.report(e, accion="events.export")
        self.assertEqual(got, [])
        self.assertEqual(errores.pending()[0]["veces"], 3)
        self.assertEqual(errores.pending()[0]["contexto"]["accion"], "events.export")
        for i in range(6):
            C.save_desc({"tipo": "T%d" % i, "mensaje": "", "pila": []}, "error")
        self.assertEqual(len(got), C.NOTIFY_PER_MIN)

    def test_rastro_solo_ids(self):
        errores.trace("accion", "studio.crop.apply")
        errores.trace("accion", "Boda de Ana")
        errores.trace("texto", "x")
        errores.qt_message("critical", "QPainter on C:\\Users\\Ana\\x.png")
        vals = [v for _, _, v in C.S.trace]
        self.assertEqual(vals[0], "studio.crop.apply")
        self.assertEqual(len(vals), 2)
        self.assertNotIn("Ana", vals[1])

    def test_fatal_de_qt_y_manual(self):
        r = errores.qt_message("fatal", "Failed to create OpenGL context 0x1234 for C:\\Users\\Ana\\a")
        self.assertEqual(r["tipo"], "QtFatal")
        self.assertNotIn("Ana", r["mensaje"])
        m = errores.manual("no exporta, carpeta D:\\Clientes\\Pepe")
        self.assertEqual(m["nivel"], "manual")
        self.assertNotIn("Pepe", m["comentario"])
        self.assertIsNone(m["huella"])

    def test_apagado(self):
        os.environ["PHOOTFLOW_ERRORES"] = "off"
        try:
            self.assertFalse(errores.install())
            self.assertIsNone(errores.manual("x"))
        finally:
            os.environ.pop("PHOOTFLOW_ERRORES", None)

    def test_cierre_en_seco_de_la_anterior(self):
        log = "nativo.999999.log"
        with open(os.path.join(self.dir, log), "w") as f:
            f.write('Windows fatal exception: access violation\n\nCurrent thread 0x1 (most recent call first):\n'
                    '  File "%s", line 5 in paint\n' % os.path.join(L.APP_DIR, "edits.py"))
        Q._write(os.path.join(self.dir, "sesion.999999.json"),
                 json.dumps({"pid": 999999, "inicio": "x", "version": "0.12.1", "log": log}))
        self.assertTrue(errores.install())
        r = errores.previous_crash()
        self.assertIsNotNone(r)
        self.assertEqual(r["nivel"], "nativo")
        self.assertEqual(r["contexto"]["version"], "0.12.1")
        self.assertFalse(os.path.exists(os.path.join(self.dir, log)))
        mine = os.path.join(self.dir, "sesion.%d.json" % os.getpid())
        self.assertTrue(os.path.exists(mine))
        errores.closed_well()
        self.assertFalse(os.path.exists(mine))

    def test_sin_volcado_no_hay_informe(self):
        Q._write(os.path.join(self.dir, "sesion.999998.json"), json.dumps({"pid": 999998, "log": "nativo.999998.log"}))
        errores.install(fault=False)
        self.assertIsNone(errores.previous_crash())
        self.assertEqual(errores.pending(), [])

    def test_selftest(self):
        self.assertEqual(errores.selftest(log=lambda *_: None), [])


if __name__ == "__main__":
    unittest.main()
