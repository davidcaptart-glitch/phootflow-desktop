"""Mide el recorte de VFX con vídeos dibujados, de los que se sabe el recorte exacto: error, borde, pelo, reflejo en la piel, temblor y velocidad.

    python tools/medir_vfx.py [fondo|persona] [verde|azul] [1920x1080] [ver=<carpeta>]

`fondo` = con tela; `persona` = el prototipo sin tela (`masks.segment`, imagen a imagen). Todo inventado."""
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
N = 16


def scene(i: int, w: int, h: int, rng, screen=(60, 175, 45), room=None, move=1.0):
    """(lo grabado, recorte exacto, la persona sin tela multiplicada, dónde está el pelo, dónde la piel): BGR."""
    k, S = h / 1080, 2
    W, H = w * S, h * S
    k *= S
    x = W / 2 + np.sin(i / N * 2 * np.pi) * 60 * k * move
    y = H * .42
    pr, al, hair, skin = np.zeros((H, W, 3), np.float32), np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)
    P = lambda a, b: (int(x + a * k), int(y + b * k))

    def put(fn, color, *also):
        m = np.zeros((H, W), np.uint8)
        fn(m)
        q = (m / 255.0).astype(np.float32)[..., None]
        pr[:] = pr * (1 - q) + np.array(color, np.float32) * q
        for a in (al, *also):
            cv2.max(a, m, a)
    AA = cv2.LINE_AA
    g = np.random.default_rng(5)
    locks = np.zeros((H, W), np.uint8)
    for _ in range(170):                                         # pelo suelto, de medio punto a dos puntos
        an, ln = g.uniform(np.pi * .85, np.pi * 2.15), g.uniform(170, 285)
        b, b2 = g.uniform(-.25, .25), g.uniform(.5, 2.0)
        pts = np.array([P(np.cos(an + b * t * t) * ln * (.5 + .5 * t), np.sin(an + b * t * t) * ln * (.5 + .5 * t) - 20) for t in np.linspace(0, 1, 9)], np.int32)
        cv2.polylines(locks, [pts], False, 255, max(1, round(b2 * k)), AA)
    put(lambda m: cv2.max(m, locks, m), (38, 48, 70), hair)
    put(lambda m: cv2.ellipse(m, P(0, 520), (int(390 * k), int(330 * k)), 0, 180, 360, 255, -1, AA), (60, 150, 225))
    put(lambda m: cv2.rectangle(m, P(-390, 520), P(390, 1200), 255, -1), (60, 150, 225))
    put(lambda m: cv2.circle(m, P(0, -40), int(185 * k), 255, -1, AA), (38, 48, 70))
    put(lambda m: cv2.rectangle(m, P(-60, 100), P(60, 230), 255, -1), (120, 150, 205), skin)
    put(lambda m: cv2.ellipse(m, P(0, 20), (int(135 * k), int(170 * k)), 0, 0, 360, 255, -1, AA), (140, 172, 225), skin)
    put(lambda m: (cv2.circle(m, P(-50, 0), int(14 * k), 255, -1, AA), cv2.circle(m, P(50, 0), int(14 * k), 255, -1, AA)), (30, 30, 35))
    sm = lambda a: cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA)
    a = sm(al).astype(np.float32) / 255
    clean = sm(pr * (al / 255.0).astype(np.float32)[..., None])
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if room is None:                                             # la tela: más clara en el centro, con una arruga y la sombra de la persona
        light = 1.05 - .38 * np.hypot((xx / w - .45) * 1.1, yy / h - .4) - .05 * np.sin(xx / w * 22)
        light -= .16 * np.exp(-(((xx - w * .5 - 150 * k / S) / (260 * k / S)) ** 2 + ((yy - h * .62) / (330 * k / S)) ** 2))
        back = np.array(screen, np.float32) * light[..., None]
        near = cv2.GaussianBlur(1 - a, (0, 0), 26 * k / S) * a   # la tela tiñe el borde de la persona
        dirty = clean + near[..., None] * np.array(screen, np.float32) * .22
    else:
        back, dirty = room.astype(np.float32), clean
    img = dirty + back * (1 - a)[..., None]
    img += rng.normal(0, 2.2, img.shape).astype(np.float32)
    img = cv2.imdecode(cv2.imencode(".jpg", np.clip(img, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 88])[1], 1)      # color a la mitad y compresión, como un vídeo
    s = sm(skin) > 250
    return img, a, clean, sm(hair) > 40, s


def beach(w, h):
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    a = np.array([130, 80, 60], np.float32) * (1 - y) + np.array([90, 170, 245], np.float32) * y
    return np.repeat(np.clip(a, 0, 255).astype(np.uint8), w, 1)


def room(w, h):
    """Un cuarto con muebles, para lo que no tiene tela."""
    g = np.random.default_rng(3)
    a = np.full((h, w, 3), (150, 165, 175), np.uint8)
    for _ in range(26):
        x, y, q, z = g.integers(0, w), g.integers(0, h), g.integers(w // 20, w // 5), g.integers(h // 20, h // 4)
        cv2.rectangle(a, (int(x), int(y)), (int(x + q), int(y + z)), [int(v) for v in g.integers(40, 220, 3)], -1)
    return a


def simple(img, _p):
    """El recorte de toda la vida, para comparar: un intervalo de color y listo."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (40, 70, 40), (85, 255, 255))
    a = 1 - m.astype(np.float32) / 255
    return img.astype(np.float32) * a[..., None], a


def person(img, _p):
    """Prototipo sin tela: el modelo de personas que ya usa PhootFlow en las fotos. Aquí no se descarga nada."""
    import masks
    d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/Library/Application Support"), "PhootFlow", "modelos")
    if not os.path.exists(os.path.join(d, masks.SEG_FILE)):
        sys.exit("Falta el modelo de personas: se descarga desde Studio.")
    masks._CFG["model_dir"] = d
    a = 1 - masks.segment(img[..., ::-1].astype(np.float32) / 255)[..., 0]
    return img.astype(np.float32) * a[..., None], a


def steady():
    """Lo mismo, con el borde llevado al de la imagen y apoyado en lo de las imágenes anteriores donde nada se ha movido."""
    from cutout_edit import guided
    was = {}

    def fn(img, p):
        y = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
        a = np.clip(guided(y, person(img, p)[1], max(2, img.shape[1] // 240), 1e-3), 0, 1)
        if was:
            still = np.exp(-(cv2.GaussianBlur(np.abs(y - was["y"]), (0, 0), 3) / .012) ** 2) * .8
            a = a * (1 - still) + was["a"] * still
        was.update(a=a, y=y)
        return img.astype(np.float32) * a[..., None], a
    return fn


def measure(name, fn, w, h, screen, back=None, move=1.0, show=""):
    rng = np.random.default_rng(1)
    bg, err, edge, hr, green, rest, secs, was, shake, over = beach(w, h), [], [], [], [], [], [], None, [], []
    c = 1 if screen[1] > screen[0] else 0
    for i in range(N):
        img, a, clean, hair, skin = scene(i, w, h, rng, screen, back, move)
        t = time.perf_counter()
        fg, m = fn(img, {})
        secs.append(time.perf_counter() - t)
        near = (cv2.dilate(a, np.ones((9, 9))) > .02) & (cv2.erode(a, np.ones((9, 9))) < .98)
        d = np.abs(m - a)
        err.append(d.mean() * 100)
        edge.append(d[near & ~hair].mean() * 100)
        hr.append(d[hair].mean() * 100)
        rest.append(m[~near & (a < .01)].mean() * 100)
        got = np.clip(fg + bg * (1 - m)[..., None], 0, 255)
        want = np.clip(clean + bg * (1 - a)[..., None], 0, 255)
        over.append(np.abs(got - want)[near].mean())
        sk = got[skin].mean(0) - want[skin].mean(0)
        green.append(sk[c] - (sk[1 - c] + sk[2]) / 2)
        e = m - a                                                # en su sitio: la persona se mueve, y el error se compara sobre ella
        e = cv2.warpAffine(e, np.float32([[1, 0, -np.sin(i / N * 2 * np.pi) * 60 * h / 1080 * move], [0, 1, 0]]), (w, h))
        if was is not None:                                      # lo que cambia el error de una imagen a otra, en el borde
            shake.append(np.abs(e - was)[near if not move else at0].mean() * 100)
        if i == 0:
            at0 = near
        was = e
        if show and i == 5:
            cv2.imwrite(os.path.join(show, f"{name}.png"), np.hstack([img, got.astype(np.uint8)])[:h * 7 // 10])
            x0, y0 = w // 2 - w // 8, h // 12
            crop = lambda q: cv2.resize(q[y0:y0 + h // 3, x0:x0 + w // 4 + w // 24], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            cv2.imwrite(os.path.join(show, f"{name}_pelo.png"), np.hstack([crop(img), crop(got.astype(np.uint8)), crop(want.astype(np.uint8))]))
    print(f"{name:22} error {np.mean(err):5.2f} %  borde {np.mean(edge):5.1f} %  pelo {np.mean(hr):5.1f} %  tela que queda {np.mean(rest):5.2f} %  imagen {np.mean(over):5.1f}/255  "
          f"reflejo {np.mean(green):+5.1f}  temblor {np.mean(shake):5.2f} %  {np.median(secs) * 1000:5.0f} ms", flush=True)


def main():
    args = sys.argv[1:]
    w, h = next((tuple(map(int, a.split("x"))) for a in args if "x" in a and a[0].isdigit()), (1920, 1080))
    show = next((a[4:] for a in args if a.startswith("ver=")), "")
    show and os.makedirs(show, exist_ok=True)
    screen = (175, 70, 40) if "azul" in args else (60, 175, 45)
    if "persona" in args:
        for move in (0.0, 1.0):
            measure(f"sin tela {'quieta' if not move else 'moviéndose'}", person, w, h, screen, room(w, h), move, show)
            measure(f"  y suavizado {'quieta' if not move else 'moviéndose'}", steady(), w, h, screen, room(w, h), move, show)
        return
    from vfx import key as K
    for move in (0.0, 1.0):
        measure(f"VFX {'quieta' if not move else 'moviéndose'}", K.cut, w, h, screen, None, move, show)
    if "azul" not in args:
        measure("recorte simple", simple, w, h, screen, None, 1.0, show)


if __name__ == "__main__":
    main()
