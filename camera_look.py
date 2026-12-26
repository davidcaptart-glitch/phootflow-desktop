"""«Como la cámara» (D-413; sin Qt): los RAW salen con la luz, el contraste y el color del JPG de la propia cámara.

Encendido en las sesiones nuevas de EVENTS (`Settings.camera_match`, chip «Como la cámara»); lo ya editado conserva el suyo. Con él, `engine.load_dev` entrega la escena sin la tabla del perfil y `render` hace lo que
pide el formato DNG: exposición → tabla del perfil → su curva (conservando el tono) → el resto, aprendido de las parejas RAW + JPG que
lleva cada archivo. La tabla depende de la luz: por eso va DESPUÉS de exponer (el revelado de siempre la pone antes, y la piel sale rosada).

- `learn(photos)`: un modelo por cámara y estilo de la cámara («Sony ILCE-6700|Standard»), nunca por foto: la exposición base de la
  cámara (`e0`), un resto de luz por tramos y un giro y una fuerza de color por tono y luz, muy suaves. Con menos de `MIN_PAIRS`
  parejas no hay modelo y esas fotos salen como siempre.
- `offsets(photos, modelo)`: cuánto se aparta cada foto de la cámara: iguala a medias con sus vecinas, baja las caras quemadas y
  aclara las muy oscuras. Las luces que la cámara corta se recogen (`shoulder`).
Todo va en `Settings.style["cam"]`, que `engine.calibrate_session` rellena y guarda con la sesión (`FILE`)."""
from __future__ import annotations

import json
import math
import os

import cv2
import numpy as np

import dcp
import gpu

FILE = "como_la_camara.json"
VERSION = 1
MIN_PAIRS, MAX_PAIRS = 5, 16
NH = 12                                     # tonos
LUM = np.array([15.0, 40.0, 65.0, 90.0])    # luces en que se mide el color
KNOTS = np.array([0, 8, 18, 30, 45, 60, 75, 88, 100.0])
KNEE = 0.72                                 # desde aquí las luces se recogen en vez de cortarse
FACE_LOW, FACE_HIGH = math.log2(0.05), math.log2(0.30)      # cara ya expuesta (lineal): más oscura se aclara, más clara se baja


# ------------------------------------------------------------------ cuándo

def wanted(st) -> bool:
    """¿La sesión pide el aspecto de la cámara? Con un estilo aprendido manda él; un LUT de sesión va encima."""
    return bool(getattr(st, "camera_match", False)) and (st.style or {}).get("target_q") is None


def key_of(path: str) -> str:
    import engine as E
    mk, mo = E.camera_of(path)
    return f"{mk} {mo}|{E.camera_style(path) or 'Standard'}"


def model_for(ph, st) -> dict | None:
    """El modelo de esta foto, o None si sale como siempre (apagado, no es un RAW, otra cámara, sin perfil…)."""
    import engine as E
    cam = (st.style or {}).get("cam")
    if not cam or not wanted(st) or ph.live_style or not E.is_raw(ph.path) or ph.path in E.PREVIEW_ONLY or ph.path in E._DNG_OF:
        return None
    m = cam["models"].get(key_of(ph.path))
    return m if m and profile_of(ph.path) is not None else None


def profile_of(path: str):
    """El perfil de la foto, solo si trae la curva: sin ella no se puede imitar a la cámara."""
    import engine as E
    try:
        pr = E.camera_profile_for(path)
    except Exception:  # noqa: BLE001
        return None
    return pr if pr is not None and pr.curve is not None else None


# ------------------------------------------------------------------ revelar

def _enc(y):
    return np.where(y <= 0.0031308, 12.92 * y, 1.055 * np.power(np.maximum(y, 1e-9), 1 / 2.4) - 0.055).astype(np.float32)


def shoulder(x: np.ndarray, recover: float = 0.0) -> np.ndarray:
    """Lo que pasa de `KNEE` se acerca a 1 sin llegar: el RAW guarda luces que el JPG corta. `recover` (0..1, las altas luces de
    STUDIO hacia abajo): el codo empieza antes y el techo baja, donde la curva aún separa los tonos."""
    k, top = KNEE - 0.42 * recover, 1 - 0.35 * recover
    return np.where(x <= k, x, top - (top - k) * np.exp(-(x - k) / (top - k))).astype(np.float32)


# `_render_cpu` en la gráfica: la tabla, la curva y el resto aprendido de cada píxel.
_PROGRAM = gpu.Program(dcp.CL_TABLE + """
float line(__global const float *t, float x) {
    float p = clamp(x, 0.0f, 1.0f) * 4095.0f;
    int i = min((int)p, 4094);
    return mix(t[i], t[i + 1], p - i);
}
float curve_of(float v, __global const float *fine, __global const float *curve) { return v < 0.125f ? line(fine, v * 8) : line(curve, v / 8); }
float knots(__global const float *x, __global const float *y, int n, float v) {
    if (v <= x[0]) return y[0];
    for (int i = 1; i < n; i++) if (v < x[i]) return mix(y[i - 1], y[i], (v - x[i - 1]) / (x[i] - x[i - 1]));
    return y[n - 1];
}
float dec(float v) { return v <= 0.04045f ? v / 12.92f : pow((v + 0.055f) / 1.055f, 2.4f); }
// el angulo de cv2.phase, con su aproximacion
float phase_of(float y, float x) {
    float ax = fabs(x), ay = fabs(y), c = min(ax, ay) / (max(ax, ay) + 2.2204460492503131e-16f), c2 = c * c;
    float a = (((-0.04432655554792128f * c2 + 0.1555786518463281f) * c2 - 0.3258083974640975f) * c2 + 0.9997878412794807f) * c * 57.29577951308232f;
    if (ax < ay) a = 90 - a;
    if (x < 0) a = 180 - a;
    return y < 0 ? 360 - a : a;
}
// RGB -> Lab con la tabla de 33 x 33 x 33 y los 16 pasos entre puntos que usa OpenCV: exacto daria otro color en las sombras
float3 lab_of(float3 c, __global const float *t) {
    int3 v = convert_int3(rint(clamp(c, 0.0f, 1.0f) * 16384.0f)), a = v >> 9, b = min(a + 1, 32);
    float3 f = convert_float3((v >> 5) & 15) / 16.0f, r = 0;
    for (int k = 0; k < 8; k++) {
        int3 p = (int3)(k & 1 ? b.x : a.x, k & 2 ? b.y : a.y, k & 4 ? b.z : a.z);
        r += (k & 1 ? f.x : 1 - f.x) * (k & 2 ? f.y : 1 - f.y) * (k & 4 ? f.z : 1 - f.z) * vload3((p.x * 33 + p.y) * 33 + p.z, t);
    }
    return r;
}
float lab_i(float t) { return t > 0.206893f ? t * t * t : (t - 16.0f / 116.0f) / 7.787f; }
__kernel void f(__global const float *a, __global float *o, __global const float *m, __global const float *fine, __global const float *curve,
                __global const float *l, int lv, int lh, int ls, int le, float gain,
                __global const float *col, int nh, int nl, __global const float *lum, __global const float *kx, __global const float *ky, int nk, __global const float *labs) {
    size_t i = get_global_id(0);
    float3 c = vload3(i, a) * gain;
    if (lv) c = table(c, l, lv, lh, ls, le);
    float hi = max(c.x, max(c.y, c.z)), lo = min(c.x, min(c.y, c.z)), tl = curve_of(lo, fine, curve);
    c = tl + (c - lo) * ((curve_of(hi, fine, curve) - tl) / max(hi - lo, 1e-9f));
    c = clamp((float3)(dot(vload3(0, m), c), dot(vload3(1, m), c), dot(vload3(2, m), c)), 0.0f, 1.0f);
    c = clamp((float3)(enc(c.x), enc(c.y), enc(c.z)), 0.0f, 1.0f);
    if (nh) {
        float3 q = lab_of(c, labs);
        float L = q.x, A = q.y, B = q.z, h = phase_of(B, A);
        float idx = 0;
        if (L >= lum[nl - 1]) idx = nl - 1;
        else for (int k = 1; k < nl; k++) if (L < lum[k]) { idx = k - 1 + max((L - lum[k - 1]) / (lum[k] - lum[k - 1]), 0.0f); break; }
        float3 d = look_at(col, nh + 1, nl, idx, h * (nh / 360.0f));
        float re = 1 + d.x, im = d.y, a2 = A * re - B * im;
        B = A * im + B * re;
        L = clamp(L + knots(kx, ky, nk, L), 0.0f, 100.0f);
        float fy = (L + 16) / 116;
        c = (float3)(lab_i(fy + a2 / 500) * 0.950456f, lab_i(fy), lab_i(fy - B / 200) * 1.088754f);
        c = clamp((float3)(dot(c, (float3)(3.240479f, -1.53715f, -0.498535f)), dot(c, (float3)(-0.969256f, 1.875991f, 0.041556f)),
                           dot(c, (float3)(0.055648f, -0.204043f, 1.057311f))), 0.0f, 1.0f);
        c = clamp((float3)(enc(c.x), enc(c.y), enc(c.z)), 0.0f, 1.0f);
    }
    vstore3(c, i, o);
}""")


def _labs() -> np.ndarray:
    """La tabla de OpenCV, preguntándosela a él en sus propios puntos."""
    if "labs" not in _CACHE:
        n = np.arange(33, dtype=np.float32) / 32
        _CACHE["labs"] = cv2.cvtColor(np.stack(np.meshgrid(n, n, n, indexing="ij"), -1).reshape(-1, 33, 3), cv2.COLOR_RGB2Lab)
    return _CACHE["labs"]


_CACHE: dict = {}


def _color(model: dict | None):
    """El giro y la fuerza de color por tono y luz: (tonos + 1, luces, 2), o None."""
    if not model or not model.get("color"):
        return None
    g = np.array(model["color"], np.float32).reshape(NH, len(LUM), 2)
    return np.concatenate([g, g[:1]])                    # el tono da la vuelta


def _curves(pr, recover: float) -> tuple:
    grid = np.linspace(0, 1, 4096)
    curve = np.interp(shoulder(np.minimum(grid * 8, 8), recover), pr.curve[:, 0], pr.curve[:, 1]).astype(np.float32)   # entrada 0..8
    return grid, np.interp(grid / 8, pr.curve[:, 0], pr.curve[:, 1]).astype(np.float32), curve                 # 0..1/8, para las sombras


def render(scene: np.ndarray, pr, model: dict | None, ev: float, recover: float = 0.0) -> np.ndarray:
    """Escena (ProPhoto lineal, `dcp.scene`) → sRGB codificado 0..1, por franjas."""
    return gpu.run("camara", lambda: _render_gpu(scene, pr, model, ev, recover), lambda: _render_cpu(scene, pr, model, ev, recover), scene.size // 3)


def _render_gpu(scene, pr, model, ev, recover) -> np.ndarray:
    _g, fine, curve = _curves(pr, recover)
    g = _color(model)
    learned = [np.zeros(3, np.float32), 0, 1, LUM, KNOTS, KNOTS, 1] if g is None else \
        [np.dstack([g, np.zeros(g.shape[:2], np.float32)]), NH, len(LUM), LUM, KNOTS, np.array(model["light"], np.float32), len(KNOTS)]
    return _PROGRAM.rows(scene, [dcp.PROPHOTO_TO_SRGB, fine, curve, *dcp.cl_table(pr.look, pr.look_srgb), float(2.0 ** ev), *learned, _labs()])


def _render_cpu(scene, pr, model, ev, recover) -> np.ndarray:
    out = np.empty_like(scene, dtype=np.float32)
    grid, fine, curve = _curves(pr, recover)
    m = dcp.PROPHOTO_TO_SRGB.astype(np.float32)

    def tone(v):
        return np.where(v < 0.125, np.interp(v, grid / 8, fine), np.interp(v, grid * 8, curve)).astype(np.float32)

    for y0 in range(0, scene.shape[0], 512):
        pp = np.ascontiguousarray(scene[y0:y0 + 512], np.float32) * np.float32(2.0 ** ev)
        if pr.look is not None:
            pp = dcp._apply_table(pp, pr.look, pr.look_srgb)
        hi, lo = pp.max(-1), pp.min(-1)
        a, b = tone(hi), tone(lo)                        # como Adobe: los extremos por la curva, y el tono se conserva
        pp = b[..., None] + (pp - lo[..., None]) * ((a - b) / np.maximum(hi - lo, 1e-9))[..., None]
        out[y0:y0 + 512] = finish(_enc(np.clip(cv2.transform(pp, m), 0, 1)), model)
    return out


def finish(y: np.ndarray, model: dict | None) -> np.ndarray:
    """El resto aprendido sobre la imagen codificada."""
    g = _color(model)
    if g is None:
        return y
    lab = cv2.cvtColor(np.ascontiguousarray(y, np.float32), cv2.COLOR_RGB2Lab)
    L, a, b = cv2.split(lab)
    my = cv2.phase(a, b, angleInDegrees=True) * np.float32(NH / 360.0)
    mx = np.interp(L, LUM, np.arange(len(LUM))).astype(np.float32)
    d = cv2.remap(g, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    re, im = 1 + d[..., 0], d[..., 1]
    L2 = L + np.interp(L, KNOTS, np.array(model["light"])).astype(np.float32)
    return np.clip(cv2.cvtColor(cv2.merge([np.clip(L2, 0, 100), a * re - b * im, a * im + b * re]), cv2.COLOR_Lab2RGB), 0, 1)


def _gpu_test():
    from types import SimpleNamespace
    r = np.random.default_rng(4)
    x = np.linspace(0, 1, 64)
    look = np.stack([r.uniform(-6, 6, (4, 36, 8)), r.uniform(0.85, 1.15, (4, 36, 8)), r.uniform(0.9, 1.1, (4, 36, 8))], -1).astype(np.float32)
    pr = SimpleNamespace(curve=np.stack([x, x ** 0.8 * (1 - x) + x * x * (3 - 2 * x) * x], -1), look=look, look_srgb=True)
    model = {"color": r.uniform(-0.1, 0.1, NH * len(LUM) * 2).tolist(), "light": r.uniform(-3, 3, len(KNOTS)).tolist()}
    img = gpu.sample()
    return lambda: _render_gpu(img, pr, model, 0.8, 0.0), lambda: _render_cpu(img, pr, model, 0.8, 0.0)


gpu.register("camara", _gpu_test)


def by_hand(ph, cam: dict | None) -> float:
    """Los pasos de luz que se le han puesto a mano a esta foto (sobre los que calculó EVENTS)."""
    base = ((cam or {}).get("base") or {}).get(ph.name)
    d = ph.ev - base if base is not None else 0.0
    return d if abs(d) > 0.011 else 0.0


def exposure(ph, st, model: dict) -> float:
    """Los pasos de luz de la foto: los de la cámara, los de igualar, los de la sesión y los puestos a mano."""
    return float(model["e0"]) + float(st.style["cam"].get("ev", {}).get(ph.name, 0.0)) + float(st.style.get("ev_bias", 0.0)) \
        + float(st.ev_comp) + by_hand(ph, st.style["cam"])


def noise(ph, st, ev: float) -> tuple[float, float, float]:
    """Ruido de luz, de color y de luz en las sombras de la foto ya revelada así: el medido al hacer su vista previa o, si no la hay, a partir del análisis
    (esta curva abre las sombras, así que no vale la cuenta del revelado de siempre)."""
    got = (st.style["cam"].get("noise") or {}).get(ph.name)
    if not got:
        return ph.noise_y * 1.15, ph.noise_c * 1.15, ph.noise_y * 1.15
    k = 2 ** (0.72 * (ev - got[2]))
    return got[0] * k, got[1] * k, max(got[0], got[-1] if len(got) > 3 else 0.0) * k


def measure(y: np.ndarray, ev: float) -> list:
    """[ruido de luz, de color, `ev`, de luz en las sombras] de una foto revelada sin reducir. En las sombras aparte: esta curva las
    abre, y un centro claro y liso engaña."""
    import engine as E
    h, w = y.shape[:2]
    c = cv2.cvtColor(y[h // 6:h - h // 6, w // 6:w - w // 6], cv2.COLOR_RGB2YCrCb)
    n = E.noise_sigma(c[..., 0])
    g = cv2.blur(c[..., 0], (15, 15))[1:-1, 1:-1]
    r = np.abs(cv2.filter2D(c[..., 0], -1, np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)))[1:-1, 1:-1]
    r = r[(g > 0.06) & (g < 0.30)]
    dark = n
    if r.size > 0.02 * g.size:
        r = r[r <= np.percentile(r, 50)]                    # sin bordes ni texturas, como `engine.noise_sigma`
        dark = float(np.sqrt(np.pi / 2) * r.mean() / 6.0 * 1.6)
    return [round(n, 5), round(max(E.noise_sigma(c[..., 1]), E.noise_sigma(c[..., 2])), 5), ev, round(dark, 5)]


# ------------------------------------------------------------------ aprender

def pair(path: str, seed: int = 0, n: int = 1500, ph=None):
    """(píxeles de la escena, los mismos en el JPG de la cámara) en zonas lisas, o None. Con `ph`, además los mismos con el revelado
    de siempre: para comprobar lo aprendido."""
    import engine as E
    import rawpy
    pr = profile_of(path)
    if pr is None:
        return None
    with rawpy.imread(path) as r:
        t = r.extract_thumb()
    if t.format != rawpy.ThumbFormat.JPEG:
        return None
    jpg = cv2.imdecode(np.frombuffer(t.data, np.uint8), cv2.IMREAD_REDUCED_COLOR_2)      # ya viene orientado
    scene = E.load_linear(path, half=True, scene=True)
    if jpg is None or min(jpg.shape[:2]) < 700:
        return None
    (h, w), (ch, cw) = scene.shape[:2], jpg.shape[:2]
    if (h > w) != (ch > cw) or abs(w / h - cw / ch) > 0.02:
        return None
    if cw > w or ch > h or cw < 0.97 * w:                # JPG de otro tamaño: a la misma escala
        jpg = cv2.resize(jpg, (w, h), interpolation=cv2.INTER_AREA)
        ch, cw = h, w
    oy, ox = (h - ch) // 2, (w - cw) // 2
    size = (cw // 8, ch // 8)
    small = lambda v: cv2.resize(v, size, interpolation=cv2.INTER_AREA)  # noqa: E731
    p = small(scene[oy:oy + ch, ox:ox + cw])
    burnt = small((scene[oy:oy + ch, ox:ox + cw].max(-1) > 0.95).astype(np.float32))
    j = jpg[..., ::-1].astype(np.float32) / 255
    j = small(np.where(j <= 0.04045, j / 12.92, ((j + 0.055) / 1.055) ** 2.4).astype(np.float32))
    lum = np.log2(cv2.cvtColor(np.ascontiguousarray(j), cv2.COLOR_RGB2GRAY) + 0.01)
    flat = np.hypot(cv2.Sobel(lum, cv2.CV_32F, 1, 0), cv2.Sobel(lum, cv2.CV_32F, 0, 1)) / 8 < 0.35
    ok = np.argwhere(flat & (burnt < 0.02))
    if len(ok) < 200:
        return None
    ok = ok[np.random.default_rng(seed).permutation(len(ok))[:n]]
    got = p[ok[:, 0], ok[:, 1]][None], _enc(j[ok[:, 0], ok[:, 1]])[None]
    if ph is None:
        return got
    lin = small(E.load_linear(path, half=True)[oy:oy + ch, ox:ox + cw])
    return *got, E.develop_lin(lin, ph, E.Settings())[ok[:, 0], ok[:, 1]][None].astype(np.float32)


def _lab(y):
    return cv2.cvtColor(np.ascontiguousarray(y, np.float32), cv2.COLOR_RGB2Lab)[0]


def weights(L, h) -> np.ndarray:
    u = np.mod(h, 360) / 360 * NH
    i = np.floor(u).astype(int) % NH
    f = u - np.floor(u)
    n = len(LUM)
    j = np.clip(np.searchsorted(LUM, L) - 1, 0, n - 2)
    t = np.clip((L - LUM[j]) / (LUM[j + 1] - LUM[j]), 0, 1)
    W, r = np.zeros((len(L), NH * n), np.float32), np.arange(len(L))
    for hi, wh in ((i, 1 - f), ((i + 1) % NH, f)):
        W[r, hi * n + j] += wh * (1 - t)
        W[r, hi * n + j + 1] += wh * t
    return W


def fit(pairs: list, pr) -> dict:
    """El modelo de una cámara y un estilo a partir de sus parejas."""
    evs = np.arange(0.0, 3.01, 0.05)
    best = []
    for p, j in pairs:
        want = _lab(j)[:, 0]
        best.append(evs[int(np.argmin([np.median(np.abs(_lab(render(p[:, ::3], pr, None, e))[:, 0] - want[::3])) for e in evs]))])
    e0 = float(np.median(best))
    B = np.concatenate([_lab(render(p, pr, None, e0)) for p, _ in pairs])
    A = np.concatenate([_lab(j) for _, j in pairs])
    ok = (np.abs(A - B) < [8, 22, 22]).all(1) & (A[:, 0] < 97)
    A, B = A[ok], B[ok]
    light = [float(np.median((A - B)[m, 0])) if (m := np.abs(B[:, 0] - k) < 6).sum() > 200 else 0.0 for k in KNOTS]
    light[0] = light[-1] = 0.0
    C, h = np.hypot(B[:, 1], B[:, 2]), np.degrees(np.arctan2(B[:, 2], B[:, 1]))
    q = C > 4
    z = (A[q, 1] + 1j * A[q, 2]) / (B[q, 1] + 1j * B[q, 2])
    W, T = weights(B[q, 0], h[q]), np.stack([z.real - 1, z.imag], 1)
    w = np.minimum(C[q], 40) / 40 * (np.abs(z - 1) < 0.8)
    n, k = len(LUM), NH * len(LUM)
    K = np.zeros((k, k))
    for a in range(k):                                   # los vecinos se parecen; donde no hay datos, sin cambio
        for b in (((a // n + 1) % NH) * n + a % n, a + 1 if a % n < n - 1 else a):
            if a != b:
                K[a, a] += 1
                K[b, b] += 1
                K[a, b] -= 1
                K[b, a] -= 1
    reg = 0.05 * len(W) * (K * 0.02 + np.eye(k) * 0.004)
    G = np.linalg.solve((W * w[:, None]).T @ W + reg, (W * w[:, None]).T @ T)
    return {"e0": round(e0, 2), "light": [round(v, 2) for v in light], "color": [round(float(v), 4) for v in np.clip(G, -0.4, 0.4).ravel()],
            "pairs": len(pairs)}


BETTER = 0.7        # cuánto más cerca tiene que quedar: el revelado de siempre se mide sin los ajustes de la sesión, que lo acercan algo


def check(model: dict, held: list, pr) -> tuple[float, float]:
    """Lo que separa del JPG (diferencia de color, menos es mejor) a unas fotos que no se usaron para aprender: (con lo aprendido, con el
    revelado de siempre)."""
    far = lambda a, b: float(np.median(np.linalg.norm(_lab(a) - _lab(b), axis=1)))  # noqa: E731
    return (float(np.median([far(render(p, pr, model, model["e0"]), j) for p, j, _ in held])),
            float(np.median([far(old, j) for _, j, old in held])))


def learn(photos: list, known: dict | None = None, cancel=None) -> dict:
    """{cámara|estilo: modelo}. `known`: los que ya se sabían (no se rehacen). Una de cada tres fotos se aparta para comprobar: si con lo
    aprendido no se acercan al JPG más que con el revelado de siempre, no se usa y queda anotado por qué (`rejected`)."""
    import engine as E
    models, groups = dict(known or {}), {}
    for ph in photos:
        if not ph.error and E.is_raw(ph.path) and ph.path not in E.PREVIEW_ONLY:
            groups.setdefault(key_of(ph.path), []).append(ph)
    for k, group in groups.items():
        if k in models or len(group) < MIN_PAIRS:
            continue
        if rejected().get(k, {}).get("fotos", 0) >= min(MAX_PAIRS, len(group)):
            continue                    # ya se probó con tantas fotos y no servía
        got, held = [], []
        for i in np.unique(np.linspace(0, len(group) - 1, min(MAX_PAIRS, len(group))).astype(int)):
            if cancel and cancel():
                return models
            try:
                hold = (len(got) + len(held)) % 3 == 1
                x = pair(group[i].path, int(i), ph=group[i]) if hold else pair(group[i].path, int(i))
            except Exception:  # noqa: BLE001 — una foto dañada no quita el modelo a las demás
                x = None
            if x:
                (held if hold else got).append(x)
        if len(got) + len(held) >= MIN_PAIRS:
            pr = profile_of(group[0].path)
            m = fit(got, pr)
            new, old = check(m, held, pr)
            if new < BETTER * old:
                models[k] = dict(m, check=[round(new, 2), round(old, 2)])
            else:
                _reject(k, new, old, len(got) + len(held))
    return models


def offsets(photos: list, models: dict, even: bool = True) -> dict:
    """{nombre: pasos de luz sobre la cámara}. Las que ya están bien, 0. `even`: igualar con las vecinas."""
    import engine as E
    out = {}
    ok = sorted([p for p in photos if not p.error and not p.live.get("out") and E.is_raw(p.path) and key_of(p.path) in models],
                key=lambda p: (str(p.when or ""), p.name))
    for key, gain, free, lim in (("face_lin", 0.5, 0.25, 0.7), ("lum_med", 0.3, 0.5, 0.4)):
        group = [p for p in ok if (p.face_lin > 0) == (key == "face_lin") and getattr(p, key) > 0]
        val = [math.log2(getattr(p, key)) + models[key_of(p.path)]["e0"] for p in group]
        mid = E._rolling_median(val, 31) if even and len(group) >= 3 else val
        for p, v, m in zip(group, val, mid):
            d = m - v
            d = max(-lim, min(lim, gain * math.copysign(max(abs(d) - free, 0), d)))
            if key == "face_lin":
                over, under = v + d - FACE_HIGH, FACE_LOW - (v + d)
                d += -min(0.8 * over, 1.5) if over > 0 else min(0.6 * under, 1.0) if under > 0 else 0.0
            if abs(d) >= 0.03:
                out[p.name] = round(d, 2)
    return out


def session(photos: list, st) -> dict | None:
    """Lo que `calibrate_session` guarda en el estilo; los modelos de una sesión no cambian una vez aprendidos."""
    import engine as E
    path = os.path.join(os.path.dirname(st.cache_dir), FILE) if st.cache_dir else ""
    known = {}
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        known = d["models"] if d.get("v") == VERSION else {}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    mine = {key_of(p.path) for p in photos if E.is_raw(p.path)}
    models = learn(photos, {**{k: m for k, m in known_models().items() if k in mine}, **known})
    if not models:
        return None
    keep_models(models)
    if path and models != known:
        try:
            with open(path + ".part", "w", encoding="utf-8") as f:
                json.dump({"v": VERSION, "models": models}, f, ensure_ascii=False)
            os.replace(path + ".part", path)
        except OSError:
            pass
    return {"v": VERSION, "models": models, "ev": offsets(photos, models, st.uniform),
            "base": {p.name: round(p.ev if st.uniform else p.ev_auto, 4) for p in photos}}


# ------------------------------------------------------------------ lo que se ve en la ventana

SUFFIX, MINI, SHOWN = ".camara.jpg", ".camara.mini.jpg", "camara.json"


def shown(ph, style: dict | None, mini: bool = False) -> str:
    """La vista previa de la foto con el aspecto de la cámara, o "" si esa foto se ve como siempre."""
    cam = (style or {}).get("cam")
    if not cam or not cam.get("dir") or ph.live_style or ph.name not in cam.get("shown", ()):
        return ""
    p = os.path.join(cam["dir"], os.path.basename(ph.path) + (MINI if mini else SUFFIX))
    return p if os.path.exists(p) else ""


def previews(photos: list, st, workers: int = 2, progress=None, cancel=lambda: False) -> int:
    """Hace las vistas previas que falten o hayan cambiado y apunta en `st.style["cam"]` las que hay. Cuántas se han hecho."""
    from concurrent.futures import ThreadPoolExecutor
    import engine as E
    cam, folder = (st.style or {}).get("cam"), st.cache_dir
    if not cam or not folder:
        return 0
    os.makedirs(folder, exist_ok=True)
    index = os.path.join(folder, SHOWN)
    try:
        with open(index, encoding="utf-8") as f:
            have = json.load(f)
    except (OSError, ValueError):
        have = {}
    cam.update(dir=folder, shown=[], noise={})
    todo = []
    for ph in photos:
        if ph.error or not ph.thumb:
            continue
        m = model_for(ph, st)
        if not m:
            continue
        # sin la luz puesta a mano ni la del ajuste de la sesión: esas las suma la ventana al enseñarla
        ev = exposure(ph, st, m) - by_hand(ph, cam) - float((st.style.get("_adj") or {}).get("ev") or 0.0)
        sig = [round(ev, 2), round(ph.preview_angle, 2), round(sum(m["color"]) + sum(m["light"]) + m["e0"], 3)]
        base = os.path.join(folder, os.path.basename(ph.path))
        old = have.get(ph.name) or {}
        if isinstance(old, dict) and old.get("sig") == sig and os.path.exists(base + SUFFIX) and os.path.exists(base + MINI) \
                and len(old.get("noise") or ()) == 4:
            cam["shown"].append(ph.name)
            cam["noise"][ph.name] = old["noise"]
        else:
            todo.append((ph, m, sig, base))

    def one(x):
        ph, m, sig, base = x
        if cancel():
            return None
        try:
            a = E.load_linear(ph.path, half=True, scene=True)
            grain = measure(render(a, profile_of(ph.path), m, sig[0]), sig[0])      # el ruido, sin reducir
            k = 1600 / max(a.shape[:2])
            if k < 1:
                a = cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
            y = E.rotate(render(a, profile_of(ph.path), m, sig[0]), ph.preview_angle)
            y = cv2.cvtColor((np.clip(y, 0, 1) * 255 + 0.5).astype(np.uint8), cv2.COLOR_RGB2BGR)
            k = 360 / max(y.shape[:2])
            for img, end, q in ((y, SUFFIX, 88), (cv2.resize(y, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), MINI, 85)):
                with open(base + end, "wb") as f:
                    f.write(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes())
            return ph.name, {"sig": sig, "noise": grain}
        except Exception:  # noqa: BLE001 — esa foto se ve como antes; al exportar se vuelve a intentar
            return None

    n = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for i, r in enumerate(ex.map(one, todo), 1):
            if r:
                have[r[0]] = r[1]
                cam["shown"].append(r[0])
                cam["noise"][r[0]] = r[1]["noise"]
                n += 1
            if progress:
                progress(i, len(todo))
    if n:
        with open(index + ".part", "w", encoding="utf-8") as f:
            json.dump(have, f, ensure_ascii=False)
        os.replace(index + ".part", index)
    return n


# ------------------------------------------------------------------ STUDIO, EDITS y GRAPHICS: el mismo punto de partida

STORE = "camaras.json"
_STORE: dict = {"sig": None, "models": {}}
_TRIED: set = set()


def rejected() -> dict:
    """{cámara|estilo: {motivo, aprendido, siempre, fotos}} de lo que se aprendió y no servía."""
    d = _read(_store_file())
    return d.get("rejected") or {} if d.get("v") == VERSION else {}


def _reject(key: str, new: float, old: float, n: int) -> None:
    c = lambda v: f"{v:.1f}".replace(".", ",")  # noqa: E731
    _save_store(known_models(), {**rejected(), key: {
        "motivo": f"Lo aprendido se aleja del JPG de la cámara ({c(new)}) casi tanto o más que el revelado de siempre ({c(old)}): no se usa.",
        "aprendido": round(new, 2) if np.isfinite(new) else None, "siempre": round(old, 2) if np.isfinite(old) else None, "fotos": n}})


def _save_store(models: dict, bad: dict) -> None:
    p = _store_file()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".part", "w", encoding="utf-8") as f:
            json.dump({"v": VERSION, "models": models, "rejected": bad}, f, ensure_ascii=False)
        os.replace(p + ".part", p)
    except OSError:
        pass


def _store_file() -> str:
    from storage import home
    return home.data(STORE)


def known_models() -> dict:
    """Los modelos ya aprendidos en este equipo ({cámara|estilo: modelo}): cada cámara se ve siempre igual."""
    p = _store_file()
    try:
        s = os.stat(p)
        sig = (p, s.st_mtime_ns, s.st_size)
        if _STORE["sig"] != sig:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            _STORE.update(sig=sig, models=dict(d["models"]) if d.get("v") == VERSION else {})
        return _STORE["models"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def keep_models(models: dict) -> None:
    """Guarda los nuevos; los que ya había no cambian."""
    old = known_models()
    if all(k in old for k in models):
        return
    _save_store({**models, **old}, {k: v for k, v in rejected().items() if k not in models})


def _read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def look_for(path: str, work: str = "") -> dict | None:
    """El punto de partida «como la cámara» de un RAW que se abre por primera vez en STUDIO, EDITS o GRAPHICS, o None. Va con los
    ajustes de la foto (`cam_look`), entero: no cambia aunque luego se aprenda otra cosa. Si la carpeta es una sesión de EVENTS, lo
    que diga la sesión (la luz igualada también). `work`: la carpeta `.phootflow` de esa sesión."""
    import engine as E
    if not E.is_raw(path) or path in E.PREVIEW_ONLY or path in E._DNG_OF:
        return None
    work = work or os.path.join(os.path.dirname(path), "Editadas", ".phootflow")
    row = {}
    if os.path.exists(os.path.join(work, "analisis.json")):
        if not _read(os.path.join(work, "ajustes.json")).get("cam_match"):
            return None                                 # sesión editada con el revelado de antes
        shown_ = _read(os.path.join(work, "previas", SHOWN))
        row = shown_.get(os.path.splitext(os.path.basename(path))[0]) or {}
    if profile_of(path) is None:
        return None
    key = key_of(path)
    d = _read(os.path.join(work, FILE))
    m = (d.get("models") or {}).get(key) if d.get("v") == VERSION else None
    m = m or known_models().get(key)
    if not m:
        return None
    ev = float(row["sig"][0]) - float(m["e0"]) if isinstance(row, dict) and row.get("sig") else 0.0
    mk, mo = E.camera_of(path)
    return {"v": VERSION, "camera": [mk, mo, E.camera_style(path)], "model": m, "ev": round(ev, 2)}


def learn_folder(folder: str) -> bool:
    """Aprende las cámaras de una carpeta que aún no se conocen (en segundo plano: unos 15 s). True si ha aprendido alguna."""
    import engine as E
    old = known_models()
    try:
        ps = [E.Photo(os.path.join(folder, n)) for n in sorted(os.listdir(folder)) if E.is_raw(n)]
    except OSError:
        return False
    if len(ps) < MIN_PAIRS or key_of(ps[0].path) in old or folder in _TRIED:
        return False
    _TRIED.add(folder)
    got = learn(ps[::max(1, len(ps) // 60)], old)
    keep_models(got)
    return len(got) > len(old)


def _look_profile(look: dict | None):
    if not look or look.get("v") != VERSION:
        return None
    try:
        pr = dcp.style_profile(*look["camera"])
    except Exception:  # noqa: BLE001
        return None
    return pr if pr is not None and pr.curve is not None else None


def usable(look: dict | None) -> bool:
    """¿Se puede revelar así en este equipo? (en otro sin el perfil de la cámara sale como siempre)."""
    return _look_profile(look) is not None


def base(scene: np.ndarray, look: dict, ev: float = 0.0, recover: float = 0.0) -> np.ndarray:
    """Escena → sRGB lineal como la cámara, con `ev` pasos más o menos dados ANTES de la curva: así bajar la luz recupera del RAW lo
    que el JPG perdió."""
    m = look["model"]
    y = render(scene, _look_profile(look), m, float(m["e0"]) + float(look.get("ev") or 0.0) + float(ev), recover)
    return np.where(y <= 0.04045, y / 12.92, np.power((y + 0.055) / 1.055, 2.4)).astype(np.float32)
