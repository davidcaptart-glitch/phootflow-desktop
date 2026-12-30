"""Una charla inventada: dibujos y ruido con forma de voz. Tres cámaras y dos micrófonos que empiezan cada uno a su hora. Ninguna persona ni grabación real."""
import os
import wave

import cv2
import numpy as np

RATE = 48000
TURNS = [(1, 8, 0), (9, 15, 1), (18.5, 26, 0), (26.6, 34, 1), (35, 39, 0)]            # de 15 a 18,5 no habla nadie
LOOKS = (((120, 96, 235), (52, 60, 150)), ((150, 190, 60), (70, 60, 40)))              # BGR: camiseta y pelo


def _voice(seed: int, who: int, n: int) -> np.ndarray:
    r, k = np.random.default_rng(seed), max(2, n // 7200)
    loud = np.interp(np.arange(n), np.linspace(0, n, k), .25 + .75 * r.random(k))
    on = np.zeros(n)
    for a, b, p in TURNS:
        if p == who:
            on[int(a * RATE):int(b * RATE)] = 1
    return np.convolve(r.normal(0, 1, n), np.hanning(25) / 12, "same") * loud * on * .15


def _person(a, x: int, y: int, k: float, who: int, talking: bool, f: int) -> None:
    shirt, hair = LOOKS[who]

    def at(dx, dy):
        return int(x + dx * k), int(y + dy * k)
    cv2.ellipse(a, at(0, 175), (int(105 * k), int(95 * k)), 0, 180, 360, shirt, -1, cv2.LINE_AA)
    cv2.ellipse(a, at(0, -8), (int(62 * k), int(74 * k)), 0, 0, 360, hair, -1, cv2.LINE_AA)
    cv2.ellipse(a, at(0, 10), (int(47 * k), int(60 * k)), 0, 0, 360, (150, 185, 232), -1, cv2.LINE_AA)
    for s in (-1, 1):
        cv2.circle(a, at(17 * s, 0), max(1, int(5 * k)), (40, 30, 30), -1, cv2.LINE_AA)
    cv2.ellipse(a, at(0, 38), (int(16 * k), max(1, int((3 + 9 * (f // 3 % 2)) * k if talking else 2 * k))), 0, 0, 360, (60, 40, 120), -1, cv2.LINE_AA)


def _camera(path: str, who, start: float, seconds: float, fps: int, size) -> None:
    w, h = size
    wr = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    back = np.empty((h, w, 3), np.uint8)
    back[:] = np.linspace((60, 40, 46), (34, 24, 30), h)[:, None]
    cv2.circle(back, (int(w * .84), int(h * .24)), int(h * .3), (62, 74, 92), -1, cv2.LINE_AA)
    cv2.circle(back, (int(w * .84), int(h * .24)), int(h * .08), (150, 205, 245), -1, cv2.LINE_AA)
    for i in range(int(seconds * fps)):
        t, a = i / fps + start, back.copy()
        for p in (0, 1) if who is None else (who,):
            talking = any(x <= t < y and q == p for x, y, q in TURNS)
            if who is None:
                _person(a, w * (3 + 4 * p) // 10, int(h * .5), h / 460, p, talking, i)
            else:
                _person(a, w // 2, int(h * .44), h / 300, p, talking, i)
        if who is None:
            cv2.rectangle(a, (0, int(h * .84)), (w, h), (40, 62, 104), -1)
        wr.write(a)
    wr.release()


def _wav(path: str, x: np.ndarray) -> str:
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(np.clip(np.rint(x * 32768), -32768, 32767).astype("<i2").tobytes())
    return path


def make(folder: str, seconds: float = 40, fps: int = 25, size=(640, 360)) -> dict:
    """{cams: [ana, leo, general], mics: [ana, leo], starts}. Las cámaras no llevan sonido (`cv2` no sabe ponerlo): `cached` lo deja donde lo dejaría el lector."""
    n = int((seconds + 10) * RATE)
    v = [_voice(5 + p, p, n) for p in (0, 1)]
    starts = {"Cam A 001.mp4": 2.0, "Cam B 014.mp4": .6, "General 003.mp4": 0.0, "Mic Ana 07.wav": 1.2, "Mic Leo 07.wav": .4}
    for (name, a), who in zip(list(starts.items())[:3], (0, 1, None)):
        _camera(os.path.join(folder, name), who, a, seconds - a, fps, size)
    near = {"Cam A 001.mp4": (.5, .25), "Cam B 014.mp4": (.25, .5), "General 003.mp4": (.4, .4), "Mic Ana 07.wav": (1, .07), "Mic Leo 07.wav": (.07, 1)}
    sound = {}
    for i, (name, (a, b)) in enumerate(near.items()):
        x = (v[0] * a + v[1] * b)[int(starts[name] * RATE):][:int((seconds - starts[name]) * RATE)]
        sound[name] = x + np.random.default_rng(40 + i).normal(0, .0015, len(x))
    paths = {k: os.path.join(folder, k) for k in starts}
    for k in list(starts)[3:]:
        _wav(paths[k], sound[k])
    return {"cams": [paths[k] for k in list(starts)[:3]], "mics": [paths[k] for k in list(starts)[3:]], "starts": starts, "sound": {paths[k]: s for k, s in sound.items()}}


def cached(cfg: str, got: dict) -> None:
    """El sonido de las cámaras, directo a la caché del lector: es lo que habría sacado de un vídeo con sonido."""
    import sound_core.files as SF
    for p, x in got["sound"].items():
        np.repeat(np.clip(np.rint(x * 32768), -32768, 32767).astype("<i2")[:, None], 2, 1).tofile(SF.cache_path(cfg, p))
