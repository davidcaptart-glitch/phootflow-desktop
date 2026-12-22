"""Ventanas sueltas del Shell: el modelo sin Qt (shell_windows)."""
import unittest

import shell_windows as SW

MAIN = SW.Screen(SW.screen_id("Portátil", 1920, 1080), 0, 0, 1920, 1080)
DELL = SW.Screen(SW.screen_id("DELL U2720Q", 2560, 1440), 1920, 0, 2560, 1440)
TV = SW.Screen(SW.screen_id("TV", 1280, 720), -1280, 0, 1280, 720)


class TestWindows(unittest.TestCase):
    def test_ids_y_combinacion(self):
        self.assertEqual(SW.screen_id("DELL", 2560, 1440), "DELL@2560x1440")
        self.assertEqual(SW.combo_key([DELL, MAIN]), SW.combo_key([MAIN, DELL]))
        self.assertNotEqual(SW.combo_key([MAIN]), SW.combo_key([MAIN, DELL]))

    def test_abrir_va_a_la_otra_pantalla_y_sin_limite(self):
        st = SW.new()
        for env in ("library", "studio", "edits", "vector", "flow"):
            st, w = SW.open_window(st, env, [MAIN, DELL], MAIN.id)
            self.assertEqual(w["screen"], DELL.id)
        self.assertEqual(len(st["windows"]), 5)
        self.assertEqual(len({w["id"] for w in st["windows"]}), 5)
        rects = [tuple(w["rect"]) for w in st["windows"]]
        self.assertEqual(len(set(rects)), 5)            # en cascada, no una encima de otra
        for w in st["windows"]:
            x, y, ww, hh = w["rect"]
            self.assertTrue(0 <= x and x + ww <= DELL.w and 0 <= y and y + hh <= DELL.h)

    def test_un_modulo_en_una_sola_ventana(self):
        st, a = SW.open_window(SW.new(), "studio", [MAIN, DELL], MAIN.id)
        st2, b = SW.open_window(st, "studio", [MAIN, DELL], MAIN.id)
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(st2["windows"]), 1)

    def test_con_un_solo_monitor_va_encima(self):
        st, w = SW.open_window(SW.new(), "library", [MAIN], MAIN.id)
        self.assertEqual(w["screen"], MAIN.id)

    def test_reparte_entre_las_otras(self):
        st = SW.new()
        st, a = SW.open_window(st, "library", [MAIN, DELL, TV], MAIN.id)
        st, b = SW.open_window(st, "studio", [MAIN, DELL, TV], MAIN.id)
        self.assertNotEqual(a["screen"], b["screen"])
        self.assertNotIn(MAIN.id, (a["screen"], b["screen"]))

    def test_desconectar_y_volver(self):
        st, w = SW.open_window(SW.new(), "library", [MAIN, DELL], MAIN.id)
        st = SW.set_geometry(st, w["id"], DELL.id, [100, 50, 1500, 1200], True)
        st2, moved, back = SW.reconcile(st, [MAIN], MAIN.id)
        self.assertEqual(moved, [w["id"]])
        win = SW.get(st2, w["id"])
        self.assertEqual(win["screen"], MAIN.id)
        x, y, ww, hh = win["rect"]
        self.assertTrue(ww <= MAIN.w and hh <= MAIN.h and x + ww <= MAIN.w and y + hh <= MAIN.h)
        self.assertEqual(win["home"]["screen"], DELL.id)
        st3, moved, back = SW.reconcile(st2, [MAIN, DELL], MAIN.id)
        self.assertEqual(back, [w["id"]])
        win = SW.get(st3, w["id"])
        self.assertEqual((win["screen"], win["rect"], win["max"], win["home"]),
                         (DELL.id, [100, 50, 1500, 1200], True, None))
        self.assertEqual(SW.get(st, w["id"])["screen"], DELL.id)     # no cambia el que recibe

    def test_moverla_a_mano_olvida_el_sitio_de_antes(self):
        st, w = SW.open_window(SW.new(), "library", [MAIN, DELL], MAIN.id)
        st, _m, _b = SW.reconcile(st, [MAIN], MAIN.id)
        st = SW.set_geometry(st, w["id"], MAIN.id, [10, 10, 800, 600])
        st, _m, back = SW.reconcile(st, [MAIN, DELL], MAIN.id)
        self.assertEqual(back, [])
        self.assertEqual(SW.get(st, w["id"])["screen"], MAIN.id)

    def test_global_y_locate(self):
        st, w = SW.open_window(SW.new(), "studio", [MAIN, DELL], MAIN.id)
        g = SW.global_rect(SW.get(st, w["id"]), [MAIN, DELL])
        self.assertGreaterEqual(g[0], DELL.x)
        sid, rect = SW.locate([MAIN, DELL], *g, fallback=MAIN.id)
        self.assertEqual((sid, rect), (DELL.id, SW.get(st, w["id"])["rect"]))
        self.assertIsNone(SW.global_rect(SW.get(st, w["id"]), [MAIN]))

    def test_siguiente_pantalla(self):
        self.assertEqual(SW.next_screen([MAIN, DELL, TV], MAIN.id), DELL.id)
        self.assertEqual(SW.next_screen([MAIN, DELL, TV], DELL.id), TV.id)
        self.assertEqual(SW.next_screen([MAIN, DELL, TV], TV.id), MAIN.id)
        self.assertIsNone(SW.next_screen([MAIN], MAIN.id))
        st, w = SW.open_window(SW.new(), "studio", [MAIN, DELL], MAIN.id)
        st = SW.move_to_screen(st, w["id"], [MAIN, DELL], MAIN.id)
        self.assertEqual(SW.get(st, w["id"])["screen"], MAIN.id)

    def test_recordar_por_combinacion(self):
        st, w = SW.open_window(SW.new(), "library", [MAIN, DELL], MAIN.id)
        st = SW.set_geometry(st, w["id"], DELL.id, [200, 100, 1600, 1000])
        lay = SW.remember({}, SW.combo_key([MAIN, DELL]), st)
        moved, _m, _b = SW.reconcile(st, [MAIN], MAIN.id)
        again = SW.apply_saved(moved, SW.recall(lay, SW.combo_key([MAIN, DELL])), [MAIN, DELL])
        self.assertEqual(SW.get(again, w["id"])["rect"], [200, 100, 1600, 1000])
        self.assertEqual(SW.recall(lay, "otra")["windows"], [])

    def test_cerrar(self):
        st, w = SW.open_window(SW.new(), "library", [MAIN, DELL], MAIN.id)
        self.assertEqual(SW.close_window(st, w["id"])["windows"], [])

    def test_from_dict_arregla(self):
        d = {"windows": [{"id": "w2", "env": "studio", "screen": DELL.id, "rect": [1, 2, 3, 4]},
                         {"id": "w2", "env": "edits", "screen": DELL.id, "rect": "mal"},
                         {"env": "studio"}, {"env": "inventado"}, "nada"], "next": "x"}
        st = SW.from_dict(d, allowed={"studio", "edits", "library"})
        self.assertEqual(SW.envs(st), ["studio", "edits"])
        self.assertEqual(len({w["id"] for w in st["windows"]}), 2)
        self.assertEqual(st["windows"][1]["rect"], [0, 0, 1280, 800])
        self.assertGreater(st["next"], 2)
        self.assertEqual(SW.from_dict(None), SW.new())

    def test_clamp(self):
        self.assertEqual(SW.clamp([-50, -50, 5000, 5000], MAIN), [0, 0, MAIN.w, MAIN.h])
        self.assertEqual(SW.clamp([1900, 1000, 100, 100], MAIN), [1920 - SW.MIN_W, 1080 - SW.MIN_H, SW.MIN_W, SW.MIN_H])


if __name__ == "__main__":
    unittest.main()
