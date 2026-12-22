"""Escenas dibujadas para las herramientas de EDITS: una cara y un busto inventados con elipses (no es nadie) y una
playa con cosas que sobran. En sRGB 0..1."""
import cv2
import numpy as np

W, H = 1200, 1500


def _ell(img, c, ax, col, blur=0.0, ang=0.0, a=1.0):
    m = np.zeros(img.shape[:2], np.float32)
    cv2.ellipse(m, (int(c[0]), int(c[1])), (int(ax[0]), int(ax[1])), ang, 0, 360, 1.0, -1, cv2.LINE_AA)
    if blur:
        m = cv2.GaussianBlur(m, (0, 0), blur)
    m = (m * a)[..., None]
    img[:] = img * (1 - m) + np.array(col, np.float32) * m
    return m[..., 0]


def portrait(spots: bool = True, seed: int = 3) -> tuple[np.ndarray, np.ndarray, list]:
    """(foto, dónde está la persona 0..1, granos [(x, y, r)]): cara de frente con poros, ojeras, dientes amarillos y
    granos, sobre una pared con estantes. La última marca es grande, como un lunar: el corrector la deja."""
    rng = np.random.default_rng(seed)
    img = np.empty((H, W, 3), np.float32)
    img[:] = (0.52, 0.50, 0.47)
    for i in range(5):                                                    # estantes con cosas: fondo que distrae
        y = 120 + i * 300
        cv2.rectangle(img, (0, y), (W, y + 24), (0.35, 0.24, 0.15), -1)
        x = 10
        while x < W:
            w, h = int(rng.integers(25, 80)), int(rng.integers(120, 230))
            cv2.rectangle(img, (x, y - h), (x + w, y), tuple(float(v) for v in rng.uniform(0.15, 0.8, 3)), -1)
            x += w + 8
    skin, dark = (0.80, 0.60, 0.50), (0.62, 0.42, 0.33)
    who = np.zeros((H, W), np.float32)
    cx, cy = 600, 640
    who = np.maximum(who, _ell(img, (cx, cy - 60), (300, 370), (0.20, 0.13, 0.09), 3))                    # pelo
    who = np.maximum(who, _ell(img, (cx, 1480), (520, 380), (0.20, 0.27, 0.42), 2))                       # ropa
    neck = np.zeros((H, W), np.float32)
    cv2.rectangle(neck, (cx - 105, cy + 200), (cx + 105, 1180), 1.0, -1)
    neck = cv2.GaussianBlur(neck, (0, 0), 6)
    img[:] = img * (1 - neck[..., None]) + np.array(dark, np.float32) * neck[..., None]
    who = np.maximum(who, neck)
    f = _ell(img, (cx, cy), (232, 320), skin, 3)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    shade = np.clip(((xx - cx) / 232) ** 2 + ((yy - cy) / 320) ** 2, 0, 1) * 0.30 + np.clip((xx - cx) / 232, 0, 1) * 0.16
    img *= 1 - (shade * f)[..., None]
    for s in (-1, 1):
        ex, ey = cx + s * 92, cy - 40
        _ell(img, (ex, ey + 44), (52, 20), (0.52, 0.38, 0.38), 8, a=0.65)                                 # ojeras
        _ell(img, (ex, ey - 8), (62, 34), dark, 9, a=0.55)
        _ell(img, (ex, ey), (46, 21), (0.86, 0.83, 0.80), 1.2)                                            # ojo
        _ell(img, (ex, ey), (20, 20), (0.30, 0.20, 0.12), 1.0)
        _ell(img, (ex, ey), (9, 9), (0.03, 0.03, 0.03), 0.8)
        _ell(img, (ex - 7, ey - 7), (4, 4), (1, 1, 1), 0.7)
        cv2.ellipse(img, (ex, ey), (48, 23), 0, 180, 360, (0.12, 0.08, 0.06), 5, cv2.LINE_AA)
        cv2.ellipse(img, (ex, ey - 24), (66, 30), 0, 205, 335, (0.22, 0.14, 0.09), 13, cv2.LINE_AA)       # ceja
    for s in (-1, 1):                                                                                     # nariz
        _ell(img, (cx + s * 30, cy + 40), (12, 75), dark, 10, a=0.45)
        _ell(img, (cx + s * 24, cy + 104), (12, 7), (0.30, 0.16, 0.12), 2.5)
    _ell(img, (cx, cy + 88), (30, 24), (0.86, 0.68, 0.58), 9, a=0.7)
    _ell(img, (cx, cy + 180), (84, 34), (0.70, 0.33, 0.32), 2)                                            # boca
    _ell(img, (cx, cy + 178), (66, 17), (0.80, 0.72, 0.50), 1.2)
    _ell(img, (cx, cy + 238), (50, 12), dark, 9, a=0.5)
    pores = cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 1.1)
    img *= 1 + 0.075 * (pores * np.maximum(f, neck))[..., None]
    pts = [(-120, 85, 5), (130, 70, 5), (-60, -170, 5), (70, -190, 4), (-150, 130, 4), (110, 150, 5), (15, -230, 5),
           (-40, 282, 4), (-105, -120, 12)] if spots else []
    marks = []
    for x, y, r in pts:
        _ell(img, (cx + x, cy + y), (r, r), (0.62, 0.22, 0.20) if r < 10 else (0.33, 0.19, 0.13), 1.6, a=0.9)
        marks.append((cx + x, cy + y, r))
    img += rng.normal(0, 0.006, img.shape).astype(np.float32)
    return np.clip(img, 0, 1), np.clip(who, 0, 1), marks


def save(path: str, img: np.ndarray) -> str:
    cv2.imencode(".jpg", (np.clip(img, 0, 1)[..., ::-1] * 255 + 0.5).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 96])[1].tofile(path)
    return path


def models(who: np.ndarray, face_box=(368, 320, 832, 960)):
    """Sustitutos de los dos modelos locales para la cara dibujada, para probar sin ellos: (segment, faces_scaled).
    La persona y su piel salen del dibujo; los puntos, de tests/data/cara_dibujada.json."""
    import json
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "cara_dibujada.json"), encoding="utf-8") as f:
        pts = np.array(json.load(f)["points"], np.float32)
    h, w = who.shape
    cls = np.zeros((h, w, 6), np.float32)
    x0, y0, x1, y1 = face_box
    face = np.zeros((h, w), np.float32)
    cv2.ellipse(face, ((x0 + x1) // 2, (y0 + y1) // 2), ((x1 - x0) // 2, (y1 - y0) // 2), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    neck = np.zeros((h, w), np.float32)
    neck[900:1180, 495:705] = 1
    neck *= 1 - face
    cls[..., 3], cls[..., 2] = face, neck
    rest = np.clip(who - face - neck, 0, 1)
    cls[:900, :, 1], cls[900:, :, 4] = rest[:900], rest[900:]
    cls[..., 0] = np.clip(1 - cls[..., 1:].sum(-1), 0, 1)

    def segment(rgb01, key=""):
        return np.stack([cv2.resize(cls[..., i], rgb01.shape[1::-1], interpolation=cv2.INTER_AREA) for i in range(6)], -1)

    def faces_scaled(base, key="", work_px=1024):
        return [pts * np.array([base.shape[1], base.shape[0]], np.float32)] if len(pts) else []
    return segment, faces_scaled


def beach() -> tuple[np.ndarray, dict]:
    """(foto, dónde está cada cosa 0..1): arena, mar y cielo, con una pelota roja que sobra."""
    rng = np.random.default_rng(5)
    h, w = 1000, 1500
    img = np.empty((h, w, 3), np.float32)
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    img[:] = np.stack([0.62 + 0.2 * y, 0.76 + 0.1 * y, 0.92 - 0.02 * y], -1)
    img[430:620] = np.stack([0.16 + 0.1 * y[430:620], 0.42 + 0.1 * y[430:620], 0.55 + 0 * y[430:620]], -1)
    img[620:] = (0.83, 0.74, 0.58)
    tex = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 1.6)
    img[430:] *= 1 + 0.06 * tex[430:, :, None]
    _ell(img, (1090, 850), (95, 22), (0.55, 0.48, 0.38), 6, a=0.8)
    _ell(img, (1080, 790), (68, 68), (0.80, 0.14, 0.12), 1.2)
    _ell(img, (1058, 766), (18, 14), (0.96, 0.60, 0.55), 6, a=0.8)
    return np.clip(img, 0, 1), {"ball": (1080 / w, 790 / h)}
