"""Turnos del entorno gratuito (turnos.py): los casos comunes con la migración 022 y lo que no está en ellos."""
import json
import os
import unittest

import turnos as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "tests", "data", "turnos_casos.json"), encoding="utf-8") as _f:
    CASOS = json.load(_f)
T0 = 1_800_000_000.0


def correr(caso):
    """Aplica los pasos y devuelve, por paso, «ok» o el código; comprueba `fijo` y `quedarse` donde se pide."""
    st = T.nuevo()
    out = []
    for p in caso["pasos"]:
        disp = p.get("disponibles", CASOS["disponibles"])
        ahora = T0 + p["dia"] * T.DIA
        if p.get("quedarse_toca"):
            assert T.status(st, disp, ahora)["quedarse"], caso["nombre"]
        try:
            st = T.elegir(st, p["e"], disp, ahora, quedarse=p.get("quedarse", False),
                          sin_esperar=p.get("sin_esperar", False))
            out.append(("ok", st["fijo"]))
        except T.TurnoError as e:
            out.append((e.code, None))
    return out


def esperado(caso):
    return [("ok", p.get("fijo", None)) if p.get("ok") else (p["err"], None) for p in caso["pasos"]]


class Casos(unittest.TestCase):
    def test_los_casos_comunes(self):
        for c in CASOS["casos"]:
            got = correr(c)
            want = esperado(c)
            # el fijo solo se comprueba donde el caso lo dice
            got = [(g[0], g[1] if "fijo" in p else None) for g, p in zip(got, c["pasos"])]
            self.assertEqual(got, want, c["nombre"])


class Status(unittest.TestCase):
    D = CASOS["disponibles"]

    def test_sin_elegir_no_hay_ninguno_y_se_puede_cualquiera(self):
        s = T.status(T.nuevo(), self.D, T0)
        self.assertIsNone(s["actual"])
        self.assertEqual(set(v for v in s["puede"].values()), {None})

    def test_dice_desde_cuando(self):
        st = T.elegir(T.nuevo(), "PF-PHO", self.D, T0)
        s = T.status(st, self.D, T0 + 10 * T.DIA)
        self.assertEqual(s["desde"], T0 + 30 * T.DIA)
        self.assertEqual(s["puede"]["PF-CRV"], T.PRONTO)
        with self.assertRaises(T.TurnoError) as e:
            T.elegir(st, "PF-CRV", self.D, T0 + 10 * T.DIA)
        self.assertEqual(e.exception.desde, T0 + 30 * T.DIA)

    def test_la_hora_del_pc_hacia_atras_no_da_nada(self):
        st = T.elegir(T.nuevo(), "PF-PHO", self.D, T0)
        with self.assertRaises(T.TurnoError):
            T.elegir(st, "PF-CRV", self.D, T0 - 400 * T.DIA)

    def test_no_cambia_el_estado_de_entrada(self):
        st = T.elegir(T.nuevo(), "PF-PHO", self.D, T0)
        antes = json.dumps(st)
        T.elegir(st, "PF-CRV", self.D, T0 + 31 * T.DIA)
        self.assertEqual(json.dumps(st), antes)

    def test_plazo_configurable(self):
        st = T.elegir(T.nuevo(), "PF-PHO", self.D, T0)
        T.elegir(st, "PF-CRV", self.D, T0 + 8 * T.DIA, dias=7)


if __name__ == "__main__":
    unittest.main()
