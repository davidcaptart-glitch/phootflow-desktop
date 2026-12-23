"""Lector de números local con los modelos PP-OCRv5 mobile que publica RapidOCR v3.10.0 (D-333; sin Qt).

Solo se usan como **datos** los dos modelos ONNX (detector de texto y reconocedor en inglés, ≈ 12 MB en total), con
el onnxruntime que PhootFlow ya trae. No se instala ningún paquete ni se ejecuta código de RapidOCR: el pre y el
posprocesado son propios (normalizar, mapa de probabilidad → cajas giradas, CTC voraz).

- Se descargan **solo al pedirlo** (`install`), de las páginas oficiales del proyecto (ModelScope, la misma dirección
  y la misma huella SHA-256 que su `default_models.yaml` de la v3.10.0), a una carpeta propia
  `%APPDATA%\\PhootFlow\\modelos\\ocr\\rapidocr-3.10.0`: primero a `.part`, se comprueba la huella y solo entonces se
  renombra. Una huella que no cuadra se borra y no se usa.
- El diccionario de caracteres viene dentro del reconocedor (metadato `character`).
- Licencia de los pesos: pendiente de aclarar antes de vender (las fichas oficiales dicen apache-2.0, sin cláusula
  propia para los pesos; ver `sports_lector_dorsales.md` en las notas). Por eso es **opcional** y no va en el paquete.
"""
from __future__ import annotations

import hashlib
import math
import os
import threading
import urllib.request

import cv2
import numpy as np

ID = "ppocr5-mobile"
NAME = "PP-OCRv5 mobile (RapidOCR 3.10.0)"
VERSION = "rapidocr-3.10.0"
BASE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5"
FILES = {   # nombre local: (dirección oficial, SHA-256 publicado, bytes)
    "det.onnx": (f"{BASE}/det/ch_PP-OCRv5_det_mobile.onnx",
                 "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae", 4819576),
    "rec.onnx": (f"{BASE}/rec/en_PP-OCRv5_rec_mobile.onnx",
                 "c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8", 7872351),
}
SIZE_MB = round(sum(v[2] for v in FILES.values()) / 1e6)
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
DET_SIDE = 736          # lado largo máximo para el detector (múltiplo de 32)
DET_THRESH = 0.3        # píxel de texto
BOX_THRESH = 0.5        # media de la caja
UNCLIP = 1.6            # cuánto se agranda la caja (como PP-OCR)
CUT_DIFF = 0.16         # diferencia de color (0..1) entre los lados y arriba/abajo para dar el texto por cortado
SIDE_LOOK = 0.1        # para ver si algo tapa, la caja se alarga por cada lado esta parte de su alto
CUT_FACTOR = 0.35       # un texto que parece cortado vale esto de su confianza (queda por debajo de lo que se usa)
REC_H = 48
REC_MAX_W = 640


def default_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PhootFlow", "modelos", "ocr", VERSION)


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_OK: dict[str, tuple] = {}


def installed(folder: str | None = None) -> bool:
    """Los dos modelos están y su huella es la publicada (se recuerda por tamaño y fecha)."""
    folder = folder or default_dir()
    for name, (_url, sha, _n) in FILES.items():
        p = os.path.join(folder, name)
        try:
            st = os.stat(p)
        except OSError:
            return False
        key = (st.st_size, st.st_mtime_ns)
        if _OK.get(p) != key:
            if _sha(p) != sha:
                return False
            _OK[p] = key
    return True


def install(folder: str | None = None, progress=None, opener=None) -> str:
    """Descarga lo que falte (solo al pedirlo). `progress(hecho, total)`; `opener(url)` para pruebas.
    Devuelve la carpeta. Lanza si la huella no cuadra (y no deja nada a medias)."""
    folder = folder or default_dir()
    os.makedirs(folder, exist_ok=True)
    total = sum(n for _u, _s, n in FILES.values())
    done = 0
    for name, (url, sha, n) in FILES.items():
        dst = os.path.join(folder, name)
        if os.path.exists(dst) and _sha(dst) == sha:
            done += n
            continue
        part = dst + ".part"
        h = hashlib.sha256()
        resp = (opener or (lambda u: urllib.request.urlopen(u, timeout=60)))(url)
        try:
            with open(part, "wb") as f:
                while True:
                    chunk = resp.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    if progress:
                        progress(min(done, total), total)
        finally:
            close = getattr(resp, "close", None)
            if close:
                close()
        if h.hexdigest() != sha:
            os.remove(part)
            raise ValueError(f"La huella de {name} no es la publicada: no se usa.")
        os.replace(part, dst)
    return folder


# ------------------------------------------------------------------ lector
class Reader:
    """Proveedor de `ai_core.ocr`: lee texto con dígitos en un recorte RGB float 0..1."""
    id = ID
    name = NAME
    local = True

    def __init__(self, folder: str | None = None, threads: int = 1):
        self.folder = folder or default_dir()
        self.threads = threads
        self._det = self._rec = None
        self._chars: list[str] = []
        self._lock = threading.Lock()

    def available(self) -> tuple[bool, str]:
        if installed(self.folder):
            return True, ""
        return False, f"Falta descargar el lector de dorsales ({SIZE_MB} MB)."

    def _load(self):
        with self._lock:
            if self._det is None:
                import onnxruntime as ort
                so = ort.SessionOptions()
                so.intra_op_num_threads = self.threads
                so.log_severity_level = 3
                prov = ["CPUExecutionProvider"]
                self._det = ort.InferenceSession(os.path.join(self.folder, "det.onnx"), so, providers=prov)
                self._rec = ort.InferenceSession(os.path.join(self.folder, "rec.onnx"), so, providers=prov)
                meta = self._rec.get_modelmeta().custom_metadata_map.get("character", "")
                self._chars = meta.split("\n")
                if self._chars and self._chars[-1] == "":
                    self._chars.pop()
                self._chars.append(" ")         # el último índice es el espacio (como PP-OCR)

    # -- detector
    def boxes(self, rgb01: np.ndarray) -> list[tuple[np.ndarray, float]]:
        """Cajas giradas de texto [(4 esquinas en píxeles del recorte, confianza)]."""
        self._load()
        h, w = rgb01.shape[:2]
        s = min(1.0, DET_SIDE / max(h, w))
        nh, nw = max(32, int(round(h * s / 32)) * 32), max(32, int(round(w * s / 32)) * 32)
        img = cv2.resize(rgb01, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        x = ((img[..., ::-1] - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)   # BGR, como PP-OCR
        prob = self._det.run(None, {"x": x})[0][0, 0]
        mask = (prob > DET_THRESH).astype(np.uint8)
        out = []
        cs, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for c in cs[:200]:
            if len(c) < 4:
                continue
            m = np.zeros_like(mask)
            cv2.drawContours(m, [c], -1, 1, -1)
            score = float(prob[m > 0].mean())
            if score < BOX_THRESH:
                continue
            (cx, cy), (bw, bh), ang = cv2.minAreaRect(c)
            if min(bw, bh) < 3:
                continue
            area, per = bw * bh, 2 * (bw + bh)
            d = area * UNCLIP / per
            pts = cv2.boxPoints(((cx, cy), (bw + 2 * d, bh + 2 * d), ang))
            pts[:, 0] *= w / nw
            pts[:, 1] *= h / nh
            out.append((pts, score))
        return out

    # -- reconocedor
    def _crop(self, rgb01: np.ndarray, pts: np.ndarray) -> np.ndarray:
        p = _order(pts)
        wd = int(max(np.linalg.norm(p[0] - p[1]), np.linalg.norm(p[2] - p[3])))
        ht = int(max(np.linalg.norm(p[0] - p[3]), np.linalg.norm(p[1] - p[2])))
        wd, ht = max(wd, 2), max(ht, 2)
        M = cv2.getPerspectiveTransform(p.astype(np.float32),
                                        np.float32([[0, 0], [wd, 0], [wd, ht], [0, ht]]))
        c = cv2.warpPerspective(rgb01, M, (wd, ht), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        if ht / wd >= 1.5:
            c = np.rot90(c)
        return c

    def recognize(self, crop: np.ndarray) -> tuple[str, float]:
        self._load()
        h, w = crop.shape[:2]
        nw = int(min(REC_MAX_W, max(16, math.ceil(REC_H * w / max(h, 1)))))
        img = cv2.resize(np.ascontiguousarray(crop), (nw, REC_H), interpolation=cv2.INTER_CUBIC)
        x = ((img[..., ::-1] - 0.5) / 0.5).transpose(2, 0, 1)[None].astype(np.float32)
        y = self._rec.run(None, {"x": x})[0][0]
        idx, pr = y.argmax(1), y.max(1)
        text, confs, last = [], [], -1
        for i, p in zip(idx, pr):
            if i != last and i != 0 and i - 1 < len(self._chars):
                text.append(self._chars[i - 1])
                confs.append(float(p))
            last = i
        return "".join(text), (float(np.mean(confs)) if confs else 0.0)

    @staticmethod
    def cut(crop: np.ndarray, pts: np.ndarray | None = None, size=None) -> bool:
        """¿Algo tapa el texto por un lado? `crop` = la caja agrandada ya enderezada: deja un margen de fondo
        alrededor de las letras; si el margen de un lado no se parece al de arriba y abajo, ahí hay otra cosa (un
        brazo, otra persona) y el número puede estar a medias: se leería como otro. También si la caja se sale del
        recorte por un lado (`pts`, `size` = alto y ancho del recorte)."""
        if pts is not None and size is not None:
            xs = np.asarray(pts)[:, 0]
            if xs.min() < -2 or xs.max() > size[1] + 2:
                return True
        bh, bw = crop.shape[:2]
        if bh < 6 or bw < 6:
            return False
        m = max(2, bh // 6)
        band = np.concatenate([crop[:m].reshape(-1, 3), crop[-m:].reshape(-1, 3)])
        ref = np.median(band, 0)
        mid = slice(m, bh - m)
        return any(float(np.abs(np.median(side[mid].reshape(-1, 3), 0) - ref).max()) > CUT_DIFF
                   for side in (crop[:, :m], crop[:, -m:]))

    def read(self, rgb01: np.ndarray) -> list:
        """[(texto, confianza, caja normalizada)] de lo que lleva algún dígito, el más fiable primero. Un texto
        que parece tapado por un lado baja de confianza (`cut`): mejor no leer nada que leer otro número."""
        rgb01 = np.clip(np.asarray(rgb01, np.float32), 0, 1)
        h, w = rgb01.shape[:2]
        out = []
        for pts, sc in self.boxes(rgb01):
            crop = self._crop(rgb01, pts)
            text, conf = self.recognize(crop)
            if not any(ch.isdigit() for ch in text):
                continue
            wide = _widen(pts, SIDE_LOOK)
            if self.cut(self._crop(rgb01, wide), wide, (h, w)):
                conf *= CUT_FACTOR
            x0, y0 = pts.min(0)
            x1, y1 = pts.max(0)
            out.append((text, conf * sc, (max(0.0, float(x0) / w), max(0.0, float(y0) / h),
                                          min(1.0, float(x1) / w), min(1.0, float(y1) / h))))
        return sorted(out, key=lambda r: -r[1])


def _widen(pts: np.ndarray, k: float) -> np.ndarray:
    """La caja girada alargada a lo largo del texto `k` veces su alto por cada lado."""
    p = _order(pts)
    u = p[1] - p[0]
    u /= max(1e-6, float(np.linalg.norm(u)))
    ext = k * float(np.linalg.norm(p[3] - p[0]))
    return np.array([p[0] - u * ext, p[1] + u * ext, p[2] + u * ext, p[3] - u * ext], np.float32)


def _order(pts: np.ndarray) -> np.ndarray:
    """Esquinas en orden arriba-izquierda, arriba-derecha, abajo-derecha, abajo-izquierda."""
    p = np.asarray(pts, np.float32)
    s, d = p.sum(1), np.diff(p, axis=1).ravel()
    return np.array([p[s.argmin()], p[d.argmin()], p[s.argmax()], p[d.argmax()]], np.float32)
