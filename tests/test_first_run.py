"""Bienvenida de la primera vez (first_run, first_run_ui), permiso de INSIGHTS (insights_consent) y paquetes de
mascotas (mascots, mascots_ui): las incluidas (D-170) y una de prueba sintética."""
import json
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class _Dict:
    def __init__(self):
        self.d = {}

    def value(self, k, default=None):
        return self.d.get(k, default)

    def setValue(self, k, v):
        self.d[k] = v


class Permiso(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()

    def test_sin_contestar(self):
        import insights_consent as IC
        self.assertIsNone(IC.load(self.cfg))
        self.assertTrue(IC.needs_asking(self.cfg))
        self.assertEqual(IC.perms(self.cfg), {k: False for k in IC.KEYS})
        self.assertEqual(len(IC.KEYS), 4)

    def test_guardar_y_registro(self):
        import insights_consent as IC
        IC.save(self.cfg, {"usage": True, "otra": True})
        st = IC.load(self.cfg)
        self.assertEqual(st["texto_version"], IC.TEXT_VERSION)
        self.assertEqual(st["permisos"], {"usage": True, "diagnostics": False, "journeys": False, "research": False})
        self.assertTrue(st["cuando"])
        self.assertFalse(IC.needs_asking(self.cfg))
        IC.save(self.cfg, IC.none(), "ajustes")
        h = IC.history(self.cfg)
        self.assertEqual([x["origen"] for x in h], ["ventana", "ajustes"])
        self.assertTrue(os.path.isfile(os.path.join(self.cfg, "insights", "permisos.jsonl")))

    def test_nueva_finalidad_solo_a_quien_dijo_si(self):
        import insights_consent as IC
        p = os.path.join(self.cfg, "insights")
        os.makedirs(p)
        with open(os.path.join(p, "permisos.json"), "w", encoding="utf-8") as f:
            json.dump({"texto_version": "0.9", "permisos": IC.none()}, f)
        self.assertFalse(IC.needs_asking(self.cfg))
        with open(os.path.join(p, "permisos.json"), "w", encoding="utf-8") as f:
            json.dump({"texto_version": "0.9", "permisos": {"usage": True}}, f)
        self.assertTrue(IC.needs_asking(self.cfg))

    def test_danado(self):
        import insights_consent as IC
        p = os.path.join(self.cfg, "insights")
        os.makedirs(p)
        with open(os.path.join(p, "permisos.json"), "w", encoding="utf-8") as f:
            f.write("{roto")
        self.assertIsNone(IC.load(self.cfg))


class Pasos(unittest.TestCase):
    def test_pasos(self):
        import first_run as FR
        import insights_consent as IC
        cfg, s = tempfile.mkdtemp(), _Dict()
        self.assertEqual(FR.steps(s, cfg), ["style", "assistant", "insights"])
        FR.finish(s, cfg, answered=False)
        self.assertEqual(FR.steps(s, cfg), [])
        self.assertEqual(IC.perms(cfg), IC.none())       # sin contestar = todo apagado y no se vuelve a preguntar
        self.assertFalse(IC.needs_asking(cfg))


def _write_png(path, color=(200, 30, 120)):
    from PySide6.QtGui import QColor, QImage
    img = QImage(24, 32, QImage.Format_ARGB32)
    img.fill(QColor(*color))
    img.save(path)


class Mascotas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_incluidas(self):
        import mascots as MS
        ms = {m.id: m for m in MS.all_mascots(tempfile.mkdtemp())}
        self.assertEqual(list(ms)[:3], ["pula", "dixi", "vally"])
        self.assertTrue(ms["pula"].complete)                        # D-169: Pula completa en la v1
        self.assertFalse(ms["dixi"].complete)
        self.assertFalse(ms["vally"].complete)
        base = MS.builtin_dir()
        self.assertTrue(os.path.isfile(os.path.join(base, "LEEME.md")))
        self.assertIn("Gemini", open(os.path.join(base, "LEEME.md"), encoding="utf-8").read())
        for m in ms.values():
            self.assertEqual(set(m.states), set(MS.STATES))
            self.assertTrue(m.media("idle").endswith("idle.webp"))
            self.assertTrue(m.media("speaking").endswith("idle.webp") or m.complete)
            for f in os.listdir(os.path.join(base, m.id)):
                self.assertIn(os.path.splitext(f)[1], (".json", ".webp", ".png"))
                self.assertLessEqual(os.path.getsize(os.path.join(base, m.id, f)), 1_650_000, f)

    def test_paquete_instalado_completo(self):
        import mascots as MS
        cfg = tempfile.mkdtemp()
        d = os.path.join(MS.user_dir(cfg), "pula")
        os.makedirs(d)
        for n in ("idle", "working", "speaking", "to_working", "from_working", "to_speaking", "still"):
            _write_png(os.path.join(d, n + ".png"))
        man = json.load(open(os.path.join(MS.builtin_dir(), "pula", "mascota.json"), encoding="utf-8"))
        man["poses"] = {p: p + ".png" for p in MS.POSES}
        man["transitions"] = {"idle>working": "to_working.png", "working>idle": "from_working.png",
                              "idle>speaking": "to_speaking.png", "speaking>idle": "to_speaking.png#rev",
                              "x>y": "../../fuera.png"}
        man["still"] = "still.png"
        json.dump(man, open(os.path.join(d, "mascota.json"), "w", encoding="utf-8"))
        m = MS.get(cfg, "pula")
        self.assertEqual(m.origin, "instalada")
        self.assertTrue(m.complete)
        self.assertEqual(m.pose_of("thinking"), "working")
        self.assertEqual(m.pose_of("error"), "speaking")
        self.assertTrue(m.transition("speaking", "idle")[1])
        self.assertIsNone(m.transition("x", "y"))
        self.assertEqual(m.badge("working"), "")
        self.assertEqual(m.badge("listening"), "waves")

    def test_pose_que_falta_cae_en_idle(self):
        import mascots as MS
        d = tempfile.mkdtemp()
        _write_png(os.path.join(d, "a.png"))
        m = MS.build({"id": "prueba", "poses": {"idle": "a.png"}, "states": {"error": "speaking"}}, d, "propia")
        self.assertEqual(m.pose_of("error"), "idle")
        self.assertTrue(m.media("speaking").endswith("a.png"))

    def test_eleccion(self):
        import mascots as MS
        s = _Dict()
        self.assertEqual(MS.chosen(s), "pula")
        MS.choose(s, "DIXI")
        self.assertEqual(MS.chosen(s), "dixi")
        self.assertEqual(MS.behavior(s), MS.PROACTIVE)          # D-171 B
        self.assertEqual(MS.set_behavior(s, "x"), MS.DEFAULT_BEHAVIOR)
        self.assertEqual(MS.get(tempfile.mkdtemp(), "no-existe").id, "pula")

    def test_vista_sin_archivos(self):
        import mascots as MS
        import mascots_ui as MU
        m = MS.build({"id": "vacia", "name": "Vacía"}, tempfile.mkdtemp(), "propia")
        v = MU.MascotView(m, 80)
        self.assertFalse(v.pixmap().isNull())
        c = MU.MascotCard(m, True)
        self.assertEqual(c.state.text(), "Animaciones en preparación")
        dixi = MU.MascotView(MS.get(tempfile.mkdtemp(), "dixi"), 80)      # con su idle animado
        self.assertIsNotNone(dixi.movie)


class Pantalla(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _screen(self):
        import first_run_ui as FU
        from PySide6.QtCore import QSettings
        self.cfg = tempfile.mkdtemp()
        self.s = QSettings(os.path.join(self.cfg, "s.ini"), QSettings.IniFormat)
        return FU.FirstRunScreen(self.s, self.cfg)

    def test_recorrido_completo(self):
        import insights_consent as IC
        scr = self._screen()
        done = []
        scr.finished.connect(lambda: done.append(1))
        self.assertEqual(scr.current(), "style")
        scr.style_cards["search"].picked.emit("search")
        scr.go.click()
        self.assertEqual(self.s.value("welcome_style"), "search")
        self.assertEqual(scr.current(), "assistant")
        self.assertTrue(scr.mode_cards["hybrid"].property("on"))       # D-172 C: Híbrido elegido
        scr.mode_cards["manual"].picked.emit("manual")
        scr.mascot_cards["dixi"].chosen.emit("dixi")
        scr.go.click()
        self.assertEqual(self.s.value("ai/mode"), "manual")
        self.assertEqual(self.s.value("ai/mascot"), "dixi")
        self.assertEqual(scr.current(), "insights")
        self.assertFalse(any(t.isChecked() for t in scr.perm_toggles.values()))
        self.assertFalse(any(b.isChecked() for b in scr.answer_btns.values()))   # nada preseleccionado
        scr.perm_toggles["diagnostics"].click()
        self.assertTrue(scr.answer_btns["choose"].isChecked())
        scr.go.click()
        self.assertEqual(done, [1])
        self.assertEqual(IC.perms(self.cfg)["diagnostics"], True)
        self.assertEqual(IC.perms(self.cfg)["usage"], False)
        self.assertEqual(self.s.value("first_run/done"), "1")

    def test_botones_iguales(self):
        scr = self._screen()
        sizes = {b.sizeHint().width() for b in scr.answer_btns.values()}
        self.assertEqual(len({b.minimumWidth() for b in scr.answer_btns.values()}), 1)
        self.assertTrue(sizes)
        scr.answer_btns["all"].click()
        self.assertTrue(all(scr.perms.values()))
        scr.answer_btns["none"].click()
        self.assertFalse(any(scr.perms.values()))

    def test_saltar_todo(self):
        import insights_consent as IC
        scr = self._screen()
        for _ in range(3):
            scr.skip.click()
        self.assertIsNone(self.s.value("ai/mode"))       # saltar no guarda
        self.assertEqual(IC.perms(self.cfg), IC.none())
        self.assertFalse(IC.needs_asking(self.cfg))


if __name__ == "__main__":
    unittest.main()


class Asistente(unittest.TestCase):
    """Preferencias del asistente (assistant_prefs) y Ajustes › Asistente."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_preferencias(self):
        import assistant_prefs as AP
        s = _Dict()
        self.assertEqual((AP.tone(s), AP.motion(s), AP.sound(s), AP.every(s)), ("friendly", "system", False, 10))
        AP.set_every(s, 3)
        self.assertEqual(AP.every(s), 10)                  # nunca más de una cada 10 minutos
        self.assertTrue(AP.reduced(s, system_reduced=True))
        AP.set_motion(s, "full")
        self.assertFalse(AP.reduced(s, system_reduced=True))

    def test_frenos(self):
        import assistant_prefs as AP
        s = _Dict()
        self.assertTrue(AP.can_suggest(s, "x", 0, busy=False))
        self.assertFalse(AP.can_suggest(s, "x", 0, busy=True))          # nunca durante un trazo o arrastre
        self.assertFalse(AP.can_suggest(s, "x", 1000, False, now=1000 + 9 * 60))
        self.assertTrue(AP.can_suggest(s, "x", 1000, False, now=1000 + 10 * 60))
        AP.mute(s, "x")
        self.assertFalse(AP.can_suggest(s, "x", 0, False))
        self.assertTrue(AP.can_suggest(s, "y", 0, False))
        AP.unmute_all(s)
        self.assertEqual(AP.muted(s), [])
        s.setValue("ai/assistant", "on_demand")
        self.assertFalse(AP.can_suggest(s, "y", 0, False))

    def test_malle_se_lee_como_vally(self):
        import mascots as MS
        s = _Dict()
        s.setValue("ai/mascot", "malle")
        self.assertEqual(MS.chosen(s), "vally")
        self.assertEqual(MS.get(tempfile.mkdtemp(), "malle").name, "VALLY")

    def test_pantalla(self):
        import app_settings_ui as ASU
        import insights_consent as IC
        from PySide6.QtCore import QSettings
        cfg = tempfile.mkdtemp()

        class Sh:
            s = QSettings(os.path.join(cfg, "s.ini"), QSettings.IniFormat)
        scr = ASU.SettingsScreen(cfg, Sh())
        self.assertIn("ai_mascot", scr.rows_by_key)
        scr.w_mascots["dixi"].chosen.emit("dixi")
        self.assertEqual(Sh.s.value("ai/mascot"), "dixi")
        self.assertTrue(scr.w_behavior.buttons["proactive"].isChecked())
        scr.w_behavior.buttons["hidden"].click()
        self.assertEqual(Sh.s.value("ai/assistant"), "hidden")
        Sh.s.setValue("ai/muted", '["a", "b"]')
        scr._refresh_assistant()
        self.assertTrue(scr.b_unmute.isEnabled())
        scr.b_unmute.click()
        self.assertFalse(scr.b_unmute.isEnabled())
        scr.w_insights["usage"].click()
        self.assertTrue(IC.perms(cfg)["usage"])
        self.assertEqual(IC.history(cfg)[-1]["origen"], "ajustes")
