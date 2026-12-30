"""Estado del asistente (assistant_state, tabla de prioridades del §7.1) y la mascota en pantalla (assistant_ui), con
mascotas de prueba sintéticas (nada de los vídeos reales)."""
import os
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class Prioridades(unittest.TestCase):
    def st(self, now=100.0, **k):
        import assistant_state as S
        k.setdefault("task_since", 99.0)
        return S.assistant_state(S.Context(**k), now).state

    def test_tabla(self):
        self.assertEqual(self.st(), "idle")
        self.assertEqual(self.st(task_state="queued"), "idle")
        self.assertEqual(self.st(task_state="failed"), "error")
        self.assertEqual(self.st(connector_error=True), "error")
        self.assertEqual(self.st(task_state="needs_input"), "waiting_approval")
        self.assertEqual(self.st(task_state="waiting_approval", typing=True), "waiting_approval")
        self.assertEqual(self.st(typing=True, task_state="planning"), "listening")
        self.assertEqual(self.st(task_state="planning"), "thinking")
        self.assertEqual(self.st(waiting_model=True), "thinking")
        self.assertEqual(self.st(task_state="running"), "working")
        self.assertEqual(self.st(task_state="waiting_external"), "working")
        self.assertEqual(self.st(task_state="waiting_external", step_running=False), "idle")
        self.assertEqual(self.st(task_state="completed"), "completed")
        self.assertEqual(self.st(task_state="rolled_back"), "completed")
        self.assertEqual(self.st(suggestion="x"), "suggesting")
        self.assertEqual(self.st(task_state="running", suggestion="x"), "working")

    def test_tiempos(self):
        self.assertEqual(self.st(now=102.0, task_state="completed", task_since=99.0), "idle")    # 2 s
        self.assertEqual(self.st(now=102.0, task_state="failed", error_seen=True), "error")    # mínimo 6 s
        self.assertEqual(self.st(now=106.0, task_state="failed", error_seen=True), "idle")
        self.assertEqual(self.st(now=500.0, task_state="failed"), "error")                      # hasta que lo vea

    def test_simulador(self):
        import assistant_state as S
        sim = S.Simulator(start=0.0)
        seen = []
        t = 0.0
        while t < sim.total():
            st = sim.state(t)
            if not seen or seen[-1] != st.state:
                seen.append(st.state)
            t += 0.25
        self.assertIsNone(sim.state(sim.total() + 1))
        for s in S.STATES:
            self.assertIn(s, seen)


def _png(path, color):
    from PySide6.QtGui import QColor, QImage
    img = QImage(30, 30, QImage.Format_ARGB32)
    img.fill(QColor(color))
    img.save(path)


class Pantalla(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def make(self, mode="hybrid"):
        import assistant_ui as AU
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QWidget
        self.cfg = tempfile.mkdtemp()
        sh = QWidget()
        sh.s = QSettings(os.path.join(self.cfg, "s.ini"), QSettings.IniFormat)
        sh.s.setValue("ai/mode", mode)
        sh.resize(900, 600)
        AU.install(sh, self.cfg)
        return sh

    def test_solo_en_hibrido(self):
        import ai_mode_ui as AMU
        import assistant_ui as AU
        sh = self.make()
        self.assertFalse(sh.assistant.isHidden())
        AMU.set_mode(sh, "manual")
        self.assertTrue(sh.assistant.isHidden())
        AMU.set_mode(sh, "autonomous")
        self.assertTrue(sh.assistant.isHidden())
        AMU.set_mode(sh, "hybrid")
        self.assertFalse(sh.assistant.isHidden())
        sh.s.setValue("ai/assistant", "hidden")
        AU.refresh(sh)
        self.assertTrue(sh.assistant.isHidden())

    def test_no_tapa_lo_marcado(self):
        import assistant_ui as AU
        from PySide6.QtCore import QPoint, QRect
        from PySide6.QtWidgets import QPushButton
        sh = self.make()
        sh.show()
        a = sh.assistant
        a._place()
        free = a.geometry()
        b = QPushButton("Capas ▴", sh)                        # un botón de módulo en la misma esquina
        b.setGeometry(free.x() - 20, free.y() + 10, 140, 40)
        b.setProperty(AU.AVOID, True)
        b.show()
        a._place()
        self.assertFalse(a.geometry().intersects(QRect(b.mapTo(sh, QPoint(0, 0)), b.size())))
        self.assertLess(a.y(), free.y())
        b.hide()
        a._place()
        self.assertEqual(a.geometry(), free)                  # sin él, vuelve a su sitio
        sh.close()

    def test_se_aparta_de_un_panel_lateral(self):
        import assistant_ui as AU
        from PySide6.QtCore import QPoint, QRect
        from PySide6.QtWidgets import QFrame
        sh = self.make()
        sh.show()
        a = sh.assistant
        a._place()
        free = a.geometry()
        panel = QFrame(sh)                                     # Propiedades o Referencias: alto, a la derecha
        panel.setGeometry(sh.width() - 300, 0, 300, sh.height())
        panel.setProperty(AU.AVOID, True)
        panel.show()
        a._place()
        g = QRect(panel.mapTo(sh, QPoint(0, 0)), panel.size())
        self.assertFalse(a.geometry().intersects(g))
        self.assertEqual(a.y(), free.y())                      # a su izquierda, a la misma altura
        self.assertLessEqual(a.geometry().right(), g.left() - 16)
        panel.hide()
        a._place()
        self.assertEqual(a.geometry(), free)
        sh.close()

    def test_no_tapa_ningun_boton_aunque_nadie_lo_marque(self):
        from PySide6.QtCore import QPoint, QRect
        from PySide6.QtWidgets import QPushButton, QSlider
        sh = self.make()
        sh.show()
        a = sh.assistant
        a._place()
        free = a.geometry()
        b, s = QPushButton("Volver a esta escena", sh), QSlider(sh)
        b.setGeometry(free.x() - 60, free.bottom() - 30, 180, 26)
        s.setGeometry(free.x() + 30, free.y() - 40, 20, 60)
        for w in (b, s):
            w.show()
        a._place()
        for w in (b, s):
            self.assertFalse(a.geometry().intersects(QRect(w.mapTo(sh, QPoint(0, 0)), w.size())))
        self.assertTrue(sh.rect().contains(a.geometry()))
        for w in (b, s):
            w.hide()
        a._place()
        self.assertEqual(a.geometry(), free)
        sh.close()

    def test_sobre_un_lienzo_se_encoge_y_baja_a_la_barra(self):
        import assistant_state as S
        import assistant_ui as AU
        from PySide6.QtWidgets import QFrame, QPushButton, QWidget

        class Lienzo(QWidget):
            def paintEvent(self, _e):
                pass
        sh = self.make()
        sh.show()
        a = sh.assistant
        a._place()
        free = a.geometry()
        bar = QFrame(sh)
        bar.setObjectName(AU.DOCK)
        bar.setGeometry(0, 568, 900, 32)
        b = QPushButton("Colaboración", bar)
        b.setGeometry(770, 2, 120, 28)
        cv = Lienzo(sh)
        cv.setGeometry(0, 0, 900, 568)
        for w in (bar, cv):
            w.show()
        a._place()
        self.assertTrue(a.small)
        self.assertFalse(a.geometry().intersects(cv.geometry()))
        self.assertLess(a.geometry().right(), 770)
        a.show_state(S.AssistantState("error", 0.0, message="No se pudo guardar"))
        self.assertTrue(a.badge.isVisibleTo(a) and a.bubble.isVisibleTo(a))
        a._fold_bubble()                                      # la nube se recoge; el aviso no se pierde
        self.assertFalse(a.bubble.isVisibleTo(a))
        self.assertTrue(a.badge.isVisibleTo(a))
        self.assertFalse(a.geometry().intersects(cv.geometry()))
        a.toggle_bubble()
        a._fold_bubble()                                      # abierta a propósito, se queda
        self.assertTrue(a.bubble.isVisibleTo(a))
        a.toggle_bubble()
        a.show_state(S.AssistantState("idle", 0.0))
        cv.hide()
        bar.hide()
        a._place()
        self.assertFalse(a.small)
        self.assertEqual(a.geometry(), free)
        sh.close()

    def test_estados_y_nube(self):
        import assistant_state as S
        sh = self.make()
        a = sh.assistant
        a.show_state(S.AssistantState("thinking", time.time(), message="Pensando"))
        self.assertTrue(a.badge.isVisible() or not a.badge.isHidden())
        self.assertTrue(a.bubble.isHidden())                         # pensar no abre la nube sola
        a.show_state(S.AssistantState("working", time.time()))
        self.assertTrue(a.badge.isHidden())                          # working no lleva distintivo
        a.show_state(S.AssistantState("error", time.time(), message="Falló"))
        self.assertFalse(a.bubble.isHidden())
        self.assertFalse(a.bubble.b_seen.isHidden())
        got = []
        a.seen.connect(lambda: got.append(1))
        a.bubble.b_seen.click()
        self.assertEqual(got, [1])
        self.assertTrue(a.bubble.isHidden())

    def test_sugerencia_con_frenos(self):
        import assistant_prefs as AP
        sh = self.make()
        a = sh.assistant
        self.assertFalse(a.suggest("ojos", "¿Las marco?", busy=True))
        self.assertTrue(a.suggest("ojos", "¿Las marco?"))
        self.assertFalse(a.bubble.b_mute.isHidden())
        self.assertFalse(a.suggest("otra", "Otra"))                  # una cada 10 minutos
        a.bubble.b_mute.click()
        self.assertEqual(AP.muted(sh.s), ["ojos"])
        a.last_suggestion = 0
        self.assertFalse(a.suggest("ojos", "¿Las marco?"))

    def test_pose_y_transicion(self):
        import assistant_state as S
        import json
        import mascots as MS
        sh = self.make()
        d = os.path.join(MS.user_dir(self.cfg), "prueba")
        os.makedirs(d)
        for n, c in (("idle", "#ff0000"), ("working", "#00ff00"), ("speaking", "#0000ff")):
            _png(os.path.join(d, n + ".png"), c)
        json.dump({"id": "prueba", "name": "Prueba", "poses": {p: p + ".png" for p in MS.POSES},
                   "states": {"thinking": "working", "error": "speaking"}}, open(os.path.join(d, "mascota.json"), "w"))
        sh.s.setValue("ai/mascot", "prueba")
        import assistant_ui as AU
        AU.refresh(sh)
        a = sh.assistant
        self.assertEqual(a.mascot.id, "prueba")
        a.show_state(S.AssistantState("thinking", time.time()))
        self.assertEqual(a.pose, "working")
        self.assertEqual(a.view.pixmap().toImage().pixelColor(5, 5).name(), "#00ff00")
        a.show_state(S.AssistantState("error", time.time(), message="x"))
        self.assertEqual(a.pose, "speaking")

    def test_pula_no_salta(self):
        """D-538: sale de cada postura por su vídeo; lo que está a medias se ve entero, y guarda el ordenador antes de contarlo."""
        import assistant_state as S
        import mascots as MS
        from PySide6.QtCore import QCoreApplication
        m = MS.get("", "pula")
        self.assertEqual(m.route("idle", "working"), ["idle>speaking", "speaking>working"])
        self.assertEqual(m.route("working", "speaking"), ["working>idle", "idle>speaking"])
        self.assertEqual(m.route("speaking", "idle"), ["speaking>idle"])
        self.assertTrue(m.complete)
        self.assertEqual(MS.get("", "dixi").route("idle", "working"), [])
        sh = self.make()
        sh.s.setValue("ai/motion", "full")
        sh.show()
        a, steps = sh.assistant, []
        play = a._play_once

        def fast(step):                                  # cada vídeo, a su último fotograma
            steps.append(step)
            play(step)
            a._end_transition()
        a._play_once = fast

        def until(pose):
            t0 = time.time()
            while a.pose != pose and time.time() - t0 < 8:
                QCoreApplication.processEvents()
        a.show_state(S.AssistantState("working", time.time()))
        until("working")
        a.show_state(S.AssistantState("completed", time.time(), message="Hecho"))
        until("speaking")
        a.show_state(S.AssistantState("idle", time.time()))
        until("idle")
        self.assertEqual(steps, ["idle>speaking", "speaking>working", "working>idle", "idle>speaking", "speaking>idle"])
        steps.clear()
        sh.s.setValue("ai/motion", "reduced")
        a.show_state(S.AssistantState("working", time.time()))
        self.assertEqual((a.pose, steps), ("working", []))
        sh.close()

    def test_demo(self):
        import assistant_ui as AU
        sh = self.make("manual")
        self.assertTrue(AU.demo(sh))
        self.assertEqual(sh.s.value("ai/mode"), "hybrid")
        self.assertFalse(sh.assistant.isHidden())


if __name__ == "__main__":
    unittest.main()
