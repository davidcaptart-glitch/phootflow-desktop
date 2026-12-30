"""El proceso que saca el vídeo (lo lanza `video.export`): pinta cada imagen con `paint.Painter`, mezcla el sonido con
`sound.Mixer` y lo graba con QtMultimedia, sin ventana. Va diciendo cómo va en `estado.jsonl`, junto a su encargo.

Lo aprendido probando el grabador (`PRUEBAS_MOTOR.md`, 28/12/2026), que no se cambia sin volver a medir:
- **una imagen y un bloque de sonido por cada aviso** `readyToSend…`: en bucle se perdían 240 de 250 sin un solo error;
- con `AverageBitRateEncoding` hay que dar **las dos** tasas: con una sola, el proceso se cierra de golpe;
- las imágenes se le dan ya en NV12 y en BT.709 (`nv12`): si las convierte él, escribe BT.601 sin decirlo, y un rojo 208,40,40 se
  ve 219,55,38 en cualquier reproductor, que para un vídeo HD supone 709;
- la tasa del sonido, alta (192 000): con la de fábrica sale HE-AAC, a 33 kbit/s y 20 ms tarde; con esta, AAC normal y a su hora."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

BLOCK = 1920
AHEAD = 4                               # imágenes que se van preparando mientras el grabador guarda la de antes


_NEWS = []                              # el archivo donde se va diciendo cómo va


def _say(**kw) -> None:
    _NEWS[0].write((json.dumps(kw, ensure_ascii=False) + "\n").encode("utf-8"))
    _NEWS[0].flush()


def _with_parent(pid: int) -> None:
    """Si PhootFlow se cierra, este proceso también. Se mira si sigue vivo: esperar a que se corte la entrada, en Windows,
    deja bloqueado al primero que cargue una DLL."""
    import temporales
    born = temporales._started(pid)

    def wait():
        while temporales._started(pid) == born and born is not None:
            time.sleep(1)
        os._exit(3)                     # sin ventana: aquí no hay nada de Qt que cerrar bien
    threading.Thread(target=wait, daemon=True).start()


_YUV = np.array([[0.0722, 0.7152, 0.2126], [0.5, -0.7152 / 1.8556, -0.2126 / 1.8556], [-0.0722 / 1.5748, -0.7152 / 1.5748, 0.5]])
_YUV = np.hstack([_YUV * np.array([[219], [224], [224]]) / 255, [[16.0], [128.0], [128.0]]]).astype(np.float32)      # BGR → Y, Cb, Cr


def nv12(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """BGR → (Y, CbCr a la mitad), BT.709 de vídeo."""
    h, w = a.shape[:2]                                  # el color, ya reducido: es una cuenta lineal, da lo mismo (±1) y cuesta la mitad
    return cv2.transform(a, _YUV[:1]).reshape(h, w), cv2.transform(cv2.resize(a, (w // 2, h // 2), interpolation=cv2.INTER_AREA), _YUV[1:])


def _app(job: dict):
    """La aplicación de Qt. Con animaciones de MOTION hacen falta las letras del equipo y las que ha añadido la persona."""
    from PySide6.QtCore import QCoreApplication
    motion = "motion" in job or any(m.get("kind") == "motion" for m in job["doc"]["media"].values())
    if not motion:
        return QCoreApplication.instance() or QCoreApplication(sys.argv[:1])
    os.environ.setdefault("QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM", "1")      # en Mac, sin icono en el Dock
    from PySide6.QtGui import QGuiApplication

    import motion.paint as MP
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    MP.load_fonts(job["cfg"])
    return app


def clear(job: dict) -> None:
    """Una animación con su transparencia: MOV o imágenes sueltas."""
    import motion.model as MM
    import motion.paint as MP
    from motion.mov import Writer
    _app(job)
    doc, (w, h) = MM.normalize(job["motion"]), job["size"]
    n, fps, painter = MM.frames(doc), MM.fps_of(doc), MP.Painter()
    mov = Writer(job["part"], w, h, fps) if job["how"] == "mov" else None
    if mov is None:
        os.makedirs(job["part"])

    def pack(a):
        return cv2.imencode(".png", cv2.cvtColor(a, cv2.COLOR_RGBA2BGRA), [cv2.IMWRITE_PNG_COMPRESSION, 3])
    told, hands, packing = 0.0, min(4, max(1, (os.cpu_count() or 2) // 2)), deque()      # pintar, aquí; apretar, entre varios
    pool = ThreadPoolExecutor(hands)
    for k in range(n):
        while len(packing) < hands * 2 and k + len(packing) < n:
            packing.append(pool.submit(pack, painter.rgba(doc, (k + len(packing)) / fps, w, h)))
        ok, png = packing.popleft().result()
        if not ok:
            raise MM.VideoError("No queda memoria para seguir.")
        if mov is None:
            with open(os.path.join(job["part"], f"{job['name']}_{k + 1:05d}.png"), "wb") as f:
                f.write(png.tobytes())
        else:
            mov.add(png.tobytes())
        now = time.monotonic()
        if now - told > 0.2:
            told = now
            _say(stage="Sacando la animación", progress=0.97 * (k + 1) / n)
    if mov is not None:
        mov.close()


def run(job: dict) -> None:
    if job.get("how") in ("mov", "png"):
        return clear(job)
    from PySide6.QtCore import QByteArray, QSize, QUrl
    from PySide6.QtMultimedia import (QAudioBuffer, QAudioBufferInput, QAudioFormat, QMediaCaptureSession, QMediaFormat,
                                      QMediaRecorder, QVideoFrame, QVideoFrameFormat, QVideoFrameInput)

    import video.model as M
    import video.paint as P
    import video.sound as S
    import video.sound_qt as SQ
    app = _app(job)
    alone = "motion" in job                             # una animación: imagen sin sonido
    w, h = job["size"]
    if alone:
        import motion.model as MM
        import motion.paint as MP
        mdoc, mp = MM.normalize(job["motion"]), MP.Painter()
        doc = M.normalize({"fps": mdoc["fps"]})
        fps, n = MM.fps_of(mdoc), MM.frames(mdoc)
    else:
        doc = M.normalize(job["doc"])
        fps, n = M.fps_of(doc), M.frames(doc)
    total = S.at(n / fps)
    need = S.needed(doc)
    for i, m in enumerate(need):
        _say(stage="Preparando el sonido", progress=0.0)
        SQ.decode(m["path"], job["cfg"], progress=lambda k, i=i: _say(stage="Preparando el sonido", progress=0.1 * (i + k) / len(need)))
    for m, how in S.to_clean(doc):
        S.make_clean(job["cfg"], m["path"], how, lambda k: _say(stage="Limpiando el sonido", progress=0.1))
    base = 0.1 if need else 0.0
    mix, painter = S.Mixer.cached(job["cfg"]), P.Painter(strict=True)
    lvl = S.settle(mix, doc, tell=lambda k: _say(stage="Ajustando el volumen", progress=base)) if need else None
    gain = lvl["gain"] if lvl else None

    af = QAudioFormat()
    af.setSampleRate(S.RATE)
    af.setChannelCount(2)
    af.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    vf = QVideoFrameFormat(QSize(w, h), QVideoFrameFormat.PixelFormat.Format_NV12)
    vf.setColorSpace(QVideoFrameFormat.ColorSpace.ColorSpace_BT709)
    vf.setColorTransfer(QVideoFrameFormat.ColorTransfer.ColorTransfer_BT709)
    vf.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Video)
    vf.setStreamFrameRate(float(fps))
    vi, ai, ses, rec = QVideoFrameInput(vf), QAudioBufferInput(af), QMediaCaptureSession(), QMediaRecorder()
    ses.setVideoFrameInput(vi)
    if not alone:
        ses.setAudioBufferInput(ai)
    ses.setRecorder(rec)
    mf = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
    mf.setVideoCodec(QMediaFormat.VideoCodec.H264)
    if not alone:
        mf.setAudioCodec(QMediaFormat.AudioCodec.AAC)
    if not mf.isSupported(QMediaFormat.ConversionMode.Encode):
        raise M.VideoError("Este equipo no puede guardar vídeo MP4.")
    rec.setMediaFormat(mf)
    rec.setEncodingMode(QMediaRecorder.EncodingMode.AverageBitRateEncoding)
    rec.setVideoBitRate(job["vbps"])
    rec.setAudioBitRate(job["abps"])
    rec.setVideoFrameRate(float(fps))
    rec.setOutputLocation(QUrl.fromLocalFile(job["part"]))
    rec.setAutoStop(True)
    st = {"v": 0, "a": 0, "frame": None, "buf": None, "err": None, "told": 0.0}

    def us(k):
        return int(k * 1_000_000 / fps)

    def fail(e):
        st["err"] = st["err"] or e
        app.exit(2)

    def image(k):
        if not alone:
            return painter.frame(doc, k / fps, w, h)
        im = mp.frame(mdoc, k / fps, w, h)              # lo transparente, sobre negro
        return np.frombuffer(im.constBits(), np.uint8).reshape(h, im.bytesPerLine())[:, :w * 4].reshape(h, w, 4)[..., :3].copy()

    brush, dye, ready = ThreadPoolExecutor(1), ThreadPoolExecutor(1), deque()     # pintar, siempre en el mismo hilo; pasar al color del vídeo, en otro

    def frame(k):
        while len(ready) < AHEAD and k + len(ready) < n:
            ready.append(dye.submit(lambda im: nv12(im.result()), brush.submit(image, k + len(ready))))
        planes = ready.popleft().result()
        f = QVideoFrame(vf)
        if not f.map(QVideoFrame.MapMode.WriteOnly):
            raise M.VideoError("No queda memoria para seguir con el vídeo.")
        for i, plane in enumerate(planes):
            row = f.bytesPerLine(i)
            to = np.frombuffer(f.bits(i), np.uint8)
            to[:row * plane.shape[0]].reshape(-1, row)[:, :w] = plane.reshape(plane.shape[0], w)
        f.unmap()
        f.setStartTime(us(k))
        f.setEndTime(us(k + 1))
        return f

    def send_video():
        try:
            if st["v"] > n or st["err"]:
                return
            if st["frame"] is None:
                st["frame"] = frame(st["v"]) if st["v"] < n else QVideoFrame()       # la vacía dice que no hay más
            if vi.sendVideoFrame(st["frame"]):
                st["frame"] = None
                st["v"] += 1
                now = time.monotonic()
                if now - st["told"] > 0.2 or st["v"] >= n:
                    st["told"] = now
                    _say(stage="Sacando la animación" if alone else "Sacando el vídeo", progress=base + (0.97 - base) * min(1.0, st["v"] / n))
        except Exception as e:  # noqa: BLE001 - dentro de una señal de Qt se perdería
            fail(e)

    def send_audio():
        try:
            if st["a"] > total or st["err"]:
                return
            if st["buf"] is None:
                k = min(BLOCK, total - st["a"])
                st["buf"] = (QAudioBuffer(QByteArray(mix.render(doc, st["a"], k, gain).tobytes()), af, st["a"] * 1_000_000 // S.RATE)
                             if k > 0 else QAudioBuffer())
            if ai.sendAudioBuffer(st["buf"]):
                st["buf"] = None
                st["a"] += min(BLOCK, total - st["a"]) or 1
        except Exception as e:  # noqa: BLE001
            fail(e)

    def state(s):
        if s == QMediaRecorder.RecorderState.StoppedState:
            app.quit()
    vi.readyToSendVideoFrame.connect(send_video)
    ai.readyToSendAudioBuffer.connect(send_audio)
    rec.errorOccurred.connect(lambda _e, text: fail(M.VideoError(f"No se ha podido guardar el vídeo: {text or 'el equipo no lo deja escribir'}.")))
    rec.recorderStateChanged.connect(state)
    rec.record()
    app.exec()
    ready.clear()
    brush.submit(painter.close).result()
    if st["err"]:
        rec.stop()
        raise st["err"]


def main(job_path: str) -> int:
    _NEWS.append(open(os.path.join(os.path.dirname(job_path), "estado.jsonl"), "ab"))
    try:
        with open(job_path, encoding="utf-8") as f:
            job = json.load(f)
        _with_parent(int(job["pid"]))
        run(job)
        _say(done=True)
        code = 0
    except Exception as e:  # noqa: BLE001 - el otro lado lo dice
        import traceback
        if sys.stderr:
            traceback.print_exc()
        from video.model import VideoError
        _say(error=str(e) if isinstance(e, VideoError) else f"No se ha podido sacar el vídeo ({type(e).__name__}).")
        code = 1
    for f in (sys.stdout, sys.stderr):
        if f:
            f.flush()
    os._exit(code)                      # el grabador deja hilos que a veces tardan en irse


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
