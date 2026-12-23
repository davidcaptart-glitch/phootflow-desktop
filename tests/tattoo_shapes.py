"""Formas de medidas conocidas y un antebrazo inventado para las pruebas de colocar tatuajes. Sin personas ni modelos de nadie."""
import numpy as np


def _grid(nu, nv, closed):
    """Triángulos de una rejilla (v a lo alto, u alrededor) que miran hacia fuera. La costura repite puntos, como en un modelo con textura."""
    a = np.arange((nu + 1) * (nv + 1)).reshape(nv + 1, nu + 1)
    p, q, r, s = a[:-1, :-1], a[:-1, 1:], a[1:, 1:], a[1:, :-1]
    return np.concatenate([np.stack([p, q, r], -1).reshape(-1, 3), np.stack([p, r, s], -1).reshape(-1, 3)])


def plane(side=200.0, n=40):
    u, v = np.meshgrid(np.linspace(-side / 2, side / 2, n + 1), np.linspace(-side / 2, side / 2, n + 1))
    return np.stack([u, v, np.zeros_like(u)], -1).reshape(-1, 3), _grid(n, n, False)


def tube(radius, height=200.0, nu=180, nv=100, shift=0.0):
    """Superficie de revolución o parecida: `radius(ángulo, y)` → radio. Con costura en la parte de atrás (+`shift` radianes)."""
    a, y = np.meshgrid(np.linspace(-np.pi, np.pi, nu + 1) + shift, np.linspace(-height / 2, height / 2, nv + 1))
    a[:, -1] = a[:, 0]                                    # exactamente el mismo sitio
    r = radius(a, y)
    return np.stack([r * np.sin(a), y, r * np.cos(a)], -1).reshape(-1, 3), _grid(nu, nv, True)


def cylinder(r=30.0, height=200.0, nu=180, nv=100, shift=0.0):
    return tube(lambda a, y: np.full_like(a, r), height, nu, nv, shift)


def cone(r0=45.0, r1=25.0, height=200.0, nu=180, nv=100):
    return tube(lambda a, y: r0 + (r1 - r0) * (y / height + 0.5), height, nu, nv)


def sphere(r=60.0, nu=160, nv=80):
    a, b = np.meshgrid(np.linspace(-np.pi, np.pi, nu + 1), np.linspace(-np.pi / 2, np.pi / 2, nv + 1))
    a[:, -1] = a[:, 0]
    p = np.stack([np.cos(b) * np.sin(a), np.sin(b), np.cos(b) * np.cos(a)], -1) * r
    p[0], p[-1] = [0, -r, 0], [0, r, 0]
    return p.reshape(-1, 3), _grid(nu, nv, True)


def dome():
    """Una cúpula suave y simétrica, como un hombro. El mapa desde (0, 8) se abría por dentro y dejaba un rasgón abajo a la derecha."""
    def r(a, y):
        t = np.where(y > 0, y / 46, np.minimum(-y / 78, 0.74))
        return (47 + 5 * np.sin(a) ** 2) * np.sqrt(np.maximum(1 - t ** 2, 0.0004))
    return tube(r, 92, 200, 170)


def forearm(muscle=0.0, bend=0.0, twist=0.0, nu=160, nv=170):
    """Un antebrazo inventado de 240 mm, con el codo abajo y la muñeca arriba. `muscle` lo engorda, `bend` (grados) dobla la muñeca
    y `twist` (grados) la gira: siempre los mismos triángulos."""
    k = np.array([0, .15, .3, .5, .7, .85, 1.0])
    a, y = np.meshgrid(np.linspace(-np.pi, np.pi, nu + 1), np.linspace(0, 1, nv + 1))
    a[:, -1] = a[:, 0]
    rx = np.interp(y, k, [43, 47, 46, 38, 30, 27, 28]) + muscle * 9 * np.exp(-((y - 0.25) / 0.2) ** 2)
    rz = np.interp(y, k, [38, 41, 39, 32, 24, 19, 19]) + muscle * 7 * np.exp(-((y - 0.25) / 0.2) ** 2)
    ks = np.exp(-0.5 * (np.arange(-20, 21) / 7.0) ** 2)
    smooth = lambda f: np.apply_along_axis(lambda c: np.convolve(np.pad(c, 20, "edge"), ks / ks.sum(), "valid"), 0, f)  # noqa: E731
    rx, rz = smooth(rx), smooth(rz)
    t = np.radians(twist) * np.clip((y - 0.2) / 0.7, 0, 1)
    p = np.stack([rx * np.sin(a) * np.cos(t) + rz * np.cos(a) * np.sin(t), y * 240 - 120,
                  rz * np.cos(a) * np.cos(t) - rx * np.sin(a) * np.sin(t)], -1).reshape(-1, 3)
    if bend:
        g = np.radians(bend) * np.clip((p[:, 1] - 40) / 60, 0, 1)
        h = np.maximum(p[:, 1] - 40, 0)
        s = np.where(g > 1e-9, np.minimum(h, 60) / np.maximum(g, 1e-9), 0)
        y0, z0 = np.where(g > 1e-9, s * np.sin(g), h), np.where(g > 1e-9, s * (1 - np.cos(g)), 0)
        rest = np.maximum(h - 60, 0)
        q = p.copy()
        on = p[:, 1] > 40
        q[on, 1] = 40 + (y0 + rest * np.cos(g) - p[:, 2] * np.sin(g))[on]
        q[on, 2] = (z0 + rest * np.sin(g) + p[:, 2] * np.cos(g))[on]
        p = q
    return p, _grid(nu, nv, True)
