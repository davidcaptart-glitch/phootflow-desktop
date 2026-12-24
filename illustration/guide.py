"""El maniquí (sin ventanas): volúmenes, huesos y las rayas de las cabezas. Es una ayuda: su capa lleva candado y `ROLE`, y
ningún exportador de VECTOR la escribe (`vector_model.SCREEN_ONLY`)."""
from __future__ import annotations

from illustration import anatomy as AN
from illustration import face as F
from illustration import hands as M
from illustration.ink import alpha, at, group, line, shape
import vector_model as VM

ROLE = "ilu_guide"
COLOR = "#4D8DFF"


def body(char: dict, J: dict, w: float = 1.6, fill: float = .20) -> list[dict]:
    u, c = J["u"], alpha(COLOR, fill)
    bones = [(J[a][i], J[b][i], t) for i in (0, 1) for a, b, t in (("H", "K", .42), ("K", "A", .32), ("S", "E", .28), ("E", "W", .23))]
    n, h = J["neck"], J["hip"]
    mx, my = (n[0] + h[0]) / 2, (n[1] + h[1]) / 2 + .1 * u
    s = [line([p, q], t * u, c, "Volumen") for p, q, t in bones]
    torso = shape("M" + "L".join(f"{x} {y}" for x, y in (J["S"][0], J["S"][1], (mx + .5 * u, my), (J["H"][1][0] + .18 * u, J["H"][1][1]),
                                                          (J["H"][0][0] - .18 * u, J["H"][0][1]), (mx - .5 * u, my))) + "Z", c, 0, "Tronco")
    s.append(torso)
    s += [line([p, q], w, COLOR, "Hueso") for p, q, _t in bones] + [line(x, w, COLOR, "Eje") for x in (J["S"], J["H"], [n, h])]
    s.append(group(F.guide(char["face"], COLOR, w / u, fill * .8), "Cabeza", at(*J["C"], J["tilt"], u)))
    import math
    for i, x in enumerate(char["hands"]):
        if x["shape"]:
            a = math.atan2(J["W"][i][1] - J["E"][i][1], J["W"][i][0] - J["E"][i][0])
            k = .62 * u * x["size"]
            flip = ((i == 1) != (math.sin(a) < -.25)) != x["flip"]
            s.append(group(M.guide(x["shape"], COLOR, w / k), "Mano", at(*J["W"][i], math.degrees(a) + 90 + x["turn"], k, flip)))
    return s


def heads(J: dict, x0: float, x1: float, w: float = 1.2) -> list[dict]:
    """Una raya por cabeza, de arriba abajo, y el suelo."""
    top, n = J["base"] - J["h"], int(J["N"] + 1e-6)
    out = [line([(x0, top + i * J["u"]), (x1, top + i * J["u"])], w, alpha(COLOR, .8), f"Cabeza {i}", (w * 6, w * 5)) for i in range(1, n + 1)]
    return out + [line([(x0, J["base"]), (x1, J["base"])], w * 1.4, COLOR, "Suelo", (w * 8, w * 5))]


def layer(char: dict, h: float, cx: float, base: float, x0: float, x1: float, opacity: float = .35, visible: bool = True) -> dict:
    """La capa «Guía» del documento: con candado y sin salir nunca en la imagen."""
    J = AN.skeleton(char["body"], char["pose"], h, cx, base)
    w = max(1.2, h / 420)
    g = VM.group([group(heads(J, x0, x1, w * .7), "Cabezas"), group(body(char, J, w), "Maniquí")], "Guía", layer=True)
    g.update(locked=True, pf_role=ROLE, opacity=float(opacity), visible=bool(visible))
    return g
