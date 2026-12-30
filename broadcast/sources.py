"""Cámaras y micrófonos. `cams()` y `mics()` miran cuáles hay **sin abrir ninguno**; se abren en `open`, dentro del proceso de la mesa.

Con `PHOOTFLOW_BROADCAST_SIM` (un número de cámaras) todo es simulado y no se toca ningún aparato: así van las pruebas y las capturas.
    sim:cam:<n>[?lost=<s>][&jpeg=1][&file=<imagen>][&fps=<n>][&sync=1]      sim:mic:<n>:<cuántos>[?lost=<s>][&sync=1]
`sync`: un destello y un pitido en el mismo instante cada 5 s, para medir el desfase de lo grabado."""
from __future__ import annotations

import os
import threading
import time
from urllib.parse import parse_qs

import cv2
import numpy as np

import broadcast.mix as X
from sound_core import RATE
from sound_core.record import MicError

SIM = "PHOOTFLOW_BROADCAST_SIM"


SYNC = 5.0                               # cada cuántos segundos, con `sync`


def simulated() -> int:
    v = os.environ.get(SIM, "").strip()
    return min(4, int(v)) if v.isdigit() else 0


def cams() -> list[tuple[str, str]]:
    n = simulated()
    if n:
        files = [f for f in os.environ.get(SIM + "_FILES", "").split(os.pathsep) if f]
        return [(f"sim:cam:{i + 1}" + (f"?file={files[i]}" if i < len(files) else ""), f"Cámara simulada {i + 1}") for i in range(n)]
    from PySide6.QtMultimedia import QMediaDevices
    first = bytes(QMediaDevices.defaultVideoInput().id())             # la que el sistema da por principal, la primera
    return _apart([(bytes(d.id()).decode("utf-8", "replace"), d.description()) for d in sorted(QMediaDevices.videoInputs(), key=lambda d: bytes(d.id()) != first)])


def mics() -> list[tuple[str, str]]:
    n = simulated()
    if n:
        k = max(2, n - 1)
        return [(f"sim:mic:{i + 1}:{k}", f"Micrófono simulado {i + 1}") for i in range(k)]
    from sound_core import mic_qt
    from PySide6.QtMultimedia import QMediaDevices
    first = bytes(QMediaDevices.defaultAudioInput().id())
    return _apart(sorted(mic_qt.devices(), key=lambda d: (d[0].encode() if isinstance(d[0], str) else bytes(d[0])) != first))


def _apart(rows: list) -> list:
    """Dos aparatos iguales no pueden llamarse igual."""
    seen: dict = {}
    out = []
    for i, n in rows:
        seen[n] = seen.get(n, 0) + 1
        out.append((i, n if seen[n] == 1 else f"{n} ({seen[n]})"))
    return out


def ask(parent, then) -> None:
    """Permiso de cámara y micrófono (Mac): `then(sí o no)`. En Windows, al momento."""
    from sound_core import mic_qt
    if simulated():
        return then(True)
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    try:
        from PySide6.QtCore import QCameraPermission
    except ImportError:
        return mic_qt.ask(parent, then)
    app, p = QApplication.instance(), QCameraPermission()

    def go(st):
        mic_qt.ask(parent, then) if st == Qt.PermissionStatus.Granted else then(False)
    st = app.checkPermission(p)
    if st == Qt.PermissionStatus.Undetermined:
        app.requestPermission(p, parent, lambda got: go(got.status()))
    else:
        go(st)


# ------------------------------------------------------------------ de lo que dé la cámara a NV12 BT.709
def _to_ycc(kr: float, kb: float, full: bool) -> np.ndarray:
    kg = 1 - kr - kb
    m = np.array([[kr, kg, kb], [-kr / (2 - 2 * kb), -kg / (2 - 2 * kb), .5], [.5, -kg / (2 - 2 * kr), -kb / (2 - 2 * kr)]])
    return np.hstack([m * (np.array([[1.0]] * 3) if full else np.array([[219 / 255], [224 / 255], [224 / 255]])), [[0.0 if full else 16.0], [128.0], [128.0]]])


def _between(bt601: bool, full: bool) -> np.ndarray:
    a = _to_ycc(.299, .114, full) if bt601 else _to_ycc(.2126, .0722, full)
    b = _to_ycc(.2126, .0722, False)
    m = b[:, :3] @ np.linalg.inv(a[:, :3])
    return np.hstack([m, b[:, 3:] - m @ a[:, 3:]]).astype(np.float32)


_WAYS = {(m, f): _between(m, f) for m in (True, False) for f in (True, False)}


def _box(W: int, H: int, w: int, h: int) -> tuple[int, int, int, int]:
    """Lo que se ve de una imagen W×H para llenar w×h: (x, y, ancho, alto), pares."""
    k = max(w / W, h / H)
    cw, ch = min(W, round(w / k)) // 2 * 2, min(H, round(h / k)) // 2 * 2
    return (W - cw) // 4 * 2, (H - ch) // 4 * 2, cw, ch


def pack(y: np.ndarray, cc: np.ndarray, w: int, h: int, bt601: bool, full: bool) -> np.ndarray:
    """`y` (H, W) y `cc` (alto, W/2, 2), a NV12 BT.709 de vídeo de w×h."""
    H, W = y.shape
    x0, y0, cw, ch = _box(W, H, w, h)
    y = y[y0:y0 + ch, x0:x0 + cw]
    v = cc.shape[0] / H
    cc = cc[int(y0 * v):int((y0 + ch) * v), x0 // 2:(x0 + cw) // 2]
    if (cw, ch) != (w, h):
        y = cv2.resize(y, (w, h), interpolation=cv2.INTER_AREA if cw > w else cv2.INTER_LINEAR)
    if cc.shape[:2] != (h // 2, w // 2):
        cc = cv2.resize(cc, (w // 2, h // 2), interpolation=cv2.INTER_AREA if cc.shape[1] >= w // 2 else cv2.INTER_LINEAR)
    out = np.empty((h * 3 // 2, w), np.uint8)
    if bt601 or full:
        m = _WAYS[bt601, full]
        low = cv2.merge([cv2.resize(y, (w // 2, h // 2), interpolation=cv2.INTER_AREA), *cv2.split(cc)])
        out[h:] = cv2.transform(low, m[1:]).reshape(h // 2, w)
        add = cv2.transform(cc, np.array([[m[0, 1], m[0, 2], m[0, 3] + 64]], np.float32))      # lo que aporta el color a la luz (+64 para no bajar de cero)
        cv2.addWeighted(y, float(m[0, 0]), cv2.resize(add, (w, h), interpolation=cv2.INTER_LINEAR), 1.0, -64.0, dst=out[:h])
    else:
        out[:h], out[h:] = y, cc.reshape(h // 2, w)
    return out


def convert(f, w: int, h: int) -> np.ndarray | None:
    """Un QVideoFrame."""
    from PySide6.QtGui import QImage
    from PySide6.QtMultimedia import QVideoFrame, QVideoFrameFormat
    PF, sf = QVideoFrameFormat.PixelFormat, f.surfaceFormat()
    kind, W, H = f.pixelFormat(), f.width(), f.height()
    cs, full = sf.colorSpace().name, sf.colorRange().name == "ColorRange_Full"
    bt601 = cs in ("ColorSpace_BT601", "ColorSpace_AdobeRgb") or (cs == "ColorSpace_Undefined" and H < 720)
    if kind in (PF.Format_NV12, PF.Format_NV21, PF.Format_YUV420P, PF.Format_YUV422P, PF.Format_YUYV, PF.Format_UYVY, PF.Format_Jpeg):
        if not f.map(QVideoFrame.MapMode.ReadOnly):
            return None
        try:
            def plane(i, rows, cols):
                r = f.bytesPerLine(i)
                return np.frombuffer(f.bits(i), np.uint8)[:r * rows].reshape(rows, r)[:, :cols]
            if kind == PF.Format_Jpeg:
                a = cv2.imdecode(np.frombuffer(f.bits(0), np.uint8)[:f.mappedBytes(0)], cv2.IMREAD_COLOR)
                return None if a is None else X.nv12(X.fit(a, w, h))
            if kind in (PF.Format_YUYV, PF.Format_UYVY):
                a, k = plane(0, H, W * 2), int(kind == PF.Format_UYVY)
                return pack(a[:, k::2].copy(), a[:, 1 - k::2].reshape(H, W // 2, 2), w, h, bt601, full)
            if kind in (PF.Format_NV12, PF.Format_NV21):
                cc = plane(1, H // 2, W).reshape(H // 2, W // 2, 2)
                return pack(plane(0, H, W), cc if kind == PF.Format_NV12 else cc[..., ::-1].copy(), w, h, bt601, full)
            r = H // 2 if kind == PF.Format_YUV420P else H
            return pack(plane(0, H, W), cv2.merge([plane(1, r, W // 2).copy(), plane(2, r, W // 2).copy()]), w, h, bt601, full)
        finally:
            f.unmap()
    im = f.toImage()                                             # lo raro, por el camino largo
    if im.isNull():
        return None
    im = im.convertToFormat(QImage.Format.Format_BGR888)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3].reshape(im.height(), im.width(), 3)
    return X.nv12(X.fit(a, w, h))


# ------------------------------------------------------------------ cámaras
class _Cam:
    """`last` = la última imagen (NV12, nunca se cambia), `count` = cuántas han llegado, `came` = cuándo."""

    def __init__(self, dev: str, w: int, h: int, fps: int):
        self.dev, self.w, self.h, self.fps = dev, w, h, fps
        self.last, self.count, self.came, self.why = None, 0, 0.0, ""

    def put(self, a: np.ndarray) -> None:
        self.last, self.came = a, time.monotonic()
        self.count += 1

    def ok(self) -> bool:
        return self.last is not None and time.monotonic() - self.came < 1.5


class QtCam(_Cam):
    """La de verdad. Convierte en su hilo, y solo la última: si no da abasto se salta imágenes, no se retrasa."""

    def open(self) -> None:
        from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoSink
        self.cam = None
        self._new, self._go, self._over = None, threading.Event(), False
        threading.Thread(target=self._work, name="camara", daemon=True).start()
        d = next((x for x in QMediaDevices.videoInputs() if bytes(x.id()).decode("utf-8", "replace") == self.dev), None)
        if d is None:
            self.why = "no está conectada"
            return
        self.cam, self.ses, self.sink = QCamera(d), QMediaCaptureSession(), QVideoSink()
        fs = d.videoFormats()
        if fs:
            self.cam.setCameraFormat(min(fs, key=self._worse))
        self.ses.setCamera(self.cam)
        self.ses.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._frame)
        self.cam.errorOccurred.connect(self._failed)
        self.cam.start()

    def _worse(self, f) -> tuple:
        """Primero que llegue a la velocidad, luego a la medida, luego la más parecida y la menos comprimida."""
        s, top = f.resolution(), f.maxFrameRate()
        return (top < self.fps - .5, s.width() * 9 != s.height() * 16, max(0, self.h - s.height()), max(0, s.height() - self.h), abs(top - self.fps),
                f.pixelFormat().name == "Format_Jpeg")

    def _failed(self, *_a) -> None:
        self.why = "no se puede abrir: puede que la use otro programa"

    def _frame(self, f) -> None:
        self._new = f
        self._go.set()

    def _work(self) -> None:
        while not self._over:
            self._go.wait()
            self._go.clear()
            f, self._new = self._new, None
            if f is not None and f.isValid():
                try:
                    a = convert(f, self.w, self.h)
                except (ValueError, cv2.error, RuntimeError):
                    a = None
                if a is not None:
                    self.put(a)

    def close(self) -> None:
        self._over = True
        self._go.set()
        c, self.cam = self.cam, None
        if c is not None:
            c.stop()
            self.ses.setVideoSink(None)
            self.ses.setCamera(None)


def _query(dev: str) -> tuple[list[str], dict]:
    a, _x, b = dev.partition("?")
    return a.split(":"), {k: v[0] for k, v in parse_qs(b).items()}


class SimCam(_Cam):
    """Una cámara dibujada: el fondo de su color, algo que se mueve y su número."""
    BACK = ((92, 66, 40), (56, 82, 48), (52, 44, 98), (88, 48, 82))

    def open(self) -> None:
        a, q = _query(self.dev)
        self.n, self.lost, self.jpeg = int(a[2]), float(q.get("lost") or 0), bool(q.get("jpeg"))
        self.fps, self.sync = float(q.get("fps") or self.fps), bool(q.get("sync"))
        self._over = threading.Event()
        base = cv2.imdecode(np.fromfile(q["file"], np.uint8), cv2.IMREAD_COLOR) if q.get("file") else None
        self.base = X.fit(base, self.w, self.h) if base is not None else None
        threading.Thread(target=self._run, name="simulada", daemon=True).start()

    def _draw(self, k: int) -> np.ndarray:
        w, h, u = self.w, self.h, self.h / 1080
        if self.base is not None:
            return self.base
        a = np.full((h, w, 3), self.BACK[(self.n - 1) % 4], np.uint8)
        cv2.circle(a, (int(w * .5), int(h * .42)), int(150 * u), (150, 176, 214), -1, cv2.LINE_AA)
        cv2.ellipse(a, (int(w * .5), int(h * 1.02)), (int(330 * u), int(470 * u)), 0, 180, 360, (120, 104, 96), -1, cv2.LINE_AA)
        cv2.circle(a, (int(w * (.1 + .8 * (k % 25) / 25)), int(h * .1)), int(26 * u), (235, 235, 235), -1, cv2.LINE_AA)
        cv2.putText(a, str(self.n), (int(60 * u), int(170 * u)), cv2.FONT_HERSHEY_DUPLEX, 5 * u, (235, 235, 235), int(10 * u), cv2.LINE_AA)
        if self.jpeg:                                             # con detalle de foto, para que cueste lo que una de verdad
            r = np.random.default_rng(k)
            a = cv2.add(a, cv2.resize(r.integers(0, 9, (h // 2, w // 2, 3), np.uint8), (w, h)))
        return a

    def _run(self) -> None:
        loop = [self._draw(k) for k in range(1 if self.base is not None else 25)]
        loop = [cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, 85])[1] if self.jpeg else X.nv12(a) for a in loop]
        flash = np.full((self.h * 3 // 2, self.w), 128, np.uint8)
        flash[:self.h] = 235
        t0, k = time.monotonic(), 0
        while not self._over.wait(max(0.0, t0 + k / self.fps - time.monotonic())):
            if self.lost and time.monotonic() - t0 > self.lost:
                self.why = "se ha desconectado"
                return
            a = loop[k % len(loop)]
            if self.sync and time.monotonic() % SYNC < .2:
                self.put(flash)
            else:
                self.put(X.nv12(cv2.imdecode(a, cv2.IMREAD_COLOR)) if self.jpeg else a)
            k = max(k + 1, int((time.monotonic() - t0) * self.fps))

    def close(self) -> None:
        self._over.set()


def camera(dev: str, w: int, h: int, fps: int) -> _Cam:
    return (SimCam if dev.startswith("sim:") else QtCam)(dev, w, h, fps)


# ------------------------------------------------------------------ micrófonos
class RealMic:
    def __init__(self, dev: str, lane):
        from sound_core.mic_qt import Mic
        self.mic, self.lane, self.why, self.came = Mic(dev), lane, "", 0.0

    def open(self) -> None:
        try:
            self.mic.open(self._give, self._failed)
            self.lane.rate, self.came = self.mic.rate, time.monotonic()
        except MicError as e:
            self.why = str(e)

    def _give(self, x: np.ndarray) -> None:
        self.came = time.monotonic()
        self.lane.give(x)

    def _failed(self, _text: str) -> None:
        self.why = "Se ha cortado."

    def tick(self) -> None:
        pass

    def ok(self) -> bool:
        return not self.why and time.monotonic() - self.came < 2

    def close(self) -> None:
        self.mic.close()


_VOICE: dict = {}


def voice(n: int) -> np.ndarray:
    """Dos segundos de algo parecido a una voz, inventada."""
    if n not in _VOICE:
        t, r = np.arange(2 * RATE) / RATE, np.random.default_rng(n)
        s = sum(np.sin(2 * np.pi * (110 + 45 * n) * h * t) / h for h in range(1, 9)) * (.55 + .45 * np.sin(2 * np.pi * 4 * t))
        _VOICE[n] = (s * 2600 + r.normal(size=len(t)) * 200).clip(-32000, 32000).astype(np.int16)
    return _VOICE[n]


class SimMic:
    """Habla por turnos de 6 segundos con los demás simulados; el resto del tiempo, lo que se cuela de los otros."""
    TURN = 6

    def __init__(self, dev: str, lane):
        a, q = _query(dev)
        self.n, self.of, self.lost = int(a[2]), int(a[3]), float(q.get("lost") or 0)
        self.sync = bool(q.get("sync"))
        self.lane, self.t0, self.at, self.why = lane, 0.0, 0, ""

    def open(self) -> None:
        self.t0, self.lane.rate = time.monotonic(), RATE

    def tick(self) -> None:
        go = time.monotonic() - self.t0
        if self.lost and go > self.lost:
            self.why = "Se ha cortado."
            return
        n = min(RATE, int(go * RATE) - self.at)
        if n > 0:
            k = np.arange(self.at, self.at + n)
            mine = (k // (self.TURN * RATE)) % self.of == self.n - 1
            x = voice(self.n)[k % (2 * RATE)] * np.where(mine, 1.0, .06)
            if self.sync:
                x = np.where((self.t0 + k / RATE) % SYNC < .2, 12000 * np.sin(2 * np.pi * 1000 * k / RATE), 0)
            self.lane.give(x.astype(np.int16)[:, None])
            self.at += n

    def ok(self) -> bool:
        return not self.why

    def close(self) -> None:
        pass


def microphone(dev: str, lane):
    return (SimMic if dev.startswith("sim:") else RealMic)(dev, lane)
