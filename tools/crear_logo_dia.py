"""El logo para el aspecto de día (D-529), a partir del de siempre, que no se toca.

    python tools/crear_logo_dia.py

`assets/mark_dia.png`: la P con un contorno casi negro del 5,5 % de su alto, los huecos de dentro llenos y las dos puntas afiladas a mano.
`assets/wordmark_dia.png`: el nombre con «Phoot» en casi negro; «Flow» sigue en magenta."""
import os

import cv2
import numpy as np

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
INK = (0x0B, 0x0E, 0x18)
K = 8                                                    # se dibuja a este aumento y se reduce al final
OUT = 2                                                  # el archivo sale al doble que el de siempre
WIDE = .055
# las puntas: dónde acaban, un punto de cada lado (píxeles de mark.png; el lado de verdad se ajusta a la P) y cuánto sale el contorno, en gruesos
TIPS = (((32, 113), (62, 63), (84, 82), 1.4), ((8, 362), (35, 274), (50, 336), 1.4))


def read(name: str) -> np.ndarray:
    return cv2.cvtColor(cv2.imread(os.path.join(HERE, name), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGRA2RGBA).astype(np.float32) / 255


def write(name: str, im: np.ndarray) -> None:
    cv2.imwrite(os.path.join(HERE, name), cv2.cvtColor((np.clip(im, 0, 1) * 255).round().astype(np.uint8), cv2.COLOR_RGBA2BGRA), [cv2.IMWRITE_PNG_COMPRESSION, 9])


def disc(r: float) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(r) + 1,) * 2)


def grow(mask: np.ndarray, r: float) -> np.ndarray:
    return (cv2.distanceTransform(255 - mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE) <= r).astype(np.uint8) * 255


def side(shape: np.ndarray, at, to) -> tuple[np.ndarray, np.ndarray]:
    """La recta del borde de la P entre esos dos puntos, por mínimos cuadrados: (un punto, su dirección)."""
    at, to = np.array(at, float), np.array(to, float)
    d = (to - at) / np.linalg.norm(to - at)
    q = shape - at
    along, off = q @ d, np.abs(q @ np.array([-d[1], d[0]]))
    near = shape[(along > 8) & (along < np.linalg.norm(to - at)) & (off < 5)].astype(np.float32)
    vx, vy, x, y = cv2.fitLine(near, cv2.DIST_HUBER, 0, .01, .01).ravel()
    v = np.array([vx, vy], float)
    return np.array([x, y], float), v if v @ d > 0 else -v


def tip(shape, at, a, b, w: float, out: float) -> np.ndarray:
    """La punta del contorno: sus dos lados siguen rectos hasta un corte corto, en vez de acabar en bola."""
    (p1, u), (p2, v) = side(shape, at, a), side(shape, at, b)
    p = p1 + u * np.linalg.solve(np.array([u, -v]).T, p2 - p1)[0]          # donde se cruzan
    mid = (u + v) / np.linalg.norm(u + v)
    away = np.array([-mid[1], mid[0]])
    away = away if away @ u > 0 else -away
    s = np.sqrt(1 - float(mid @ u) ** 2)                 # seno de media punta
    c = float(mid @ u)

    def half(t):                                         # medio ancho del contorno a `t` de la punta, hacia dentro
        return (w + t * s) / c
    ends = (-out * w, 2.2 * w)
    return np.array([p + mid * t + away * k * half(t) for t, k in ((ends[0], 1), (ends[1], 1), (ends[1], -1), (ends[0], -1))])


def mark() -> np.ndarray:
    im = read("mark.png")
    h, w = im.shape[:2]
    a = im[..., 3]
    ys = np.where(a.max(1) > .5)[0]
    r = WIDE * (ys[-1] - ys[0] + 1)
    pad = int(np.ceil(r * 1.9))
    big = cv2.copyMakeBorder(im, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
    size = (big.shape[1] * K, big.shape[0] * K)
    soft = cv2.resize(cv2.GaussianBlur(big[..., 3], (0, 0), .7), size, interpolation=cv2.INTER_CUBIC)
    solid = (soft > .5).astype(np.uint8) * 255
    line = grow(solid, r * K)
    shape = np.concatenate(cv2.findContours(solid, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]).reshape(-1, 2) / K - pad
    for at, p, q, out in TIPS:
        cv2.fillPoly(line, [((tip(shape, at, p, q, r, out) + pad) * K).round().astype(np.int32)], 255)
    edges, _ = cv2.findContours(line, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)       # los huecos de dentro, llenos
    line = np.zeros_like(line)
    cv2.drawContours(line, edges, -1, 255, -1)
    line = grow(line, 6 * K)                                                          # los rincones de fuera, redondos
    line = 255 - grow(255 - line, 6 * K)
    line = 255 - grow(255 - line, 2.5 * K)                                            # y las esquinas, apenas matadas
    line = grow(line, 2.5 * K)
    to = (big.shape[1] * OUT, big.shape[0] * OUT)
    ink = cv2.resize(line.astype(np.float32) / 255, to, interpolation=cv2.INTER_AREA)
    # la P encima, con el color llevado hasta el borde para que no asome un filo gris
    lit = (big[..., 3] > .97).astype(np.float32)
    sums, n = np.zeros_like(big[..., :3]), np.zeros_like(lit)
    for s, k in ((.8, 1), (2.5, 1e-3), (12, 1e-6)):                                   # de cerca lo suyo; más lejos, lo que haya
        sums += k * cv2.GaussianBlur(big[..., :3] * lit[..., None], (0, 0), s)
        n += k * cv2.GaussianBlur(lit, (0, 0), s)
    rgb = cv2.resize(sums / np.maximum(n, 1e-12)[..., None], to, interpolation=cv2.INTER_CUBIC)
    # la junta entre el blanco y el magenta es un corte limpio, no una raya
    whole = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, disc(1.2 * K))
    top = cv2.resize(whole.astype(np.float32) / 255, to, interpolation=cv2.INTER_AREA)[..., None]
    out = np.dstack([rgb * top + np.array(INK, np.float32) / 255 * (1 - top), np.maximum(ink, top[..., 0])])
    ys, xs = np.where(out[..., 3] > 0)
    return out[max(0, ys.min() - 4):ys.max() + 5, max(0, xs.min() - 4):xs.max() + 5]


def wordmark() -> np.ndarray:
    im = read("wordmark.png")
    sat = im[..., :3].max(-1) - im[..., :3].min(-1)
    cols = np.where((sat > .5) & (im[..., 3] > .5))[1]
    im[:, :cols.min() - 1, :3] = np.array(INK, np.float32) / 255
    return im


if __name__ == "__main__":
    write("mark_dia.png", mark())
    write("wordmark_dia.png", wordmark())
