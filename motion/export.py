"""Sacar una animación (sin Qt en este lado): MP4, MOV con transparencia o PNG sueltos con transparencia.

Es el mismo trabajo de `video.export`: otro proceso, nombre provisional, comprobar que están todas las imágenes y no pisar nunca otro archivo."""
from __future__ import annotations

import os

import motion.model as M
import motion.mov as MOV
import video.export as X
from video.model import VideoError

HOW = {"mp4": ".mp4", "mov": ".mov", "png": ""}        # los PNG van en una carpeta


def check(doc: dict, how: str = "mp4") -> list[str]:
    if not M.frames(doc):
        return ["Aún no hay nada que exportar: añade un texto, una forma o una foto."]
    gone = list(dict.fromkeys(os.path.basename(c["content"]["path"]) for c in doc["layers"] if c["kind"] == "el" and c["content"]["type"] == "image"
                              and not os.path.isfile(c["content"].get("path") or "")))
    return ["No se encuentra " + ", ".join(f"«{n}»" for n in gone[:5]) + (f" y {len(gone) - 5} más" if len(gone) > 5 else "") + "."] if gone else []


class Export(X.Export):
    def __init__(self, doc: dict, out: str, cfg: str, how: str = "mp4", on_change=None):
        self.how = how
        super().__init__(doc, out, cfg, on_change=on_change)

    def _plan(self, doc: dict, _short: int) -> None:
        self.ext = HOW[self.how]
        w, h = X.allowed((doc["w"], doc["h"]))
        if self.how == "mp4":
            w, h = max(2, w // 2 * 2), max(2, h // 2 * 2)
            if max(w, h) > 4096:                         # más allá, el codificador del equipo no llega
                k = 4096 / max(w, h)
                w, h = int(w * k) // 2 * 2, int(h * k) // 2 * 2
        self.size, self.n, self.fps = (w, h), M.frames(doc), M.fps_of(doc)

    def _check(self) -> list[str]:
        return check(self.doc, self.how)

    def _need(self) -> float:
        return super()._need() if self.how == "mp4" else self.size[0] * self.size[1] * .6 * self.n + 50e6

    def _order(self) -> dict:
        return {"motion": M.to_json(self.doc), "how": self.how, "name": os.path.basename(self.out)}

    def _verify(self, part: str) -> str:
        if self.how == "mp4":
            return super()._verify(part)
        if self.how == "mov":
            return MOV.verify(part, self.n, *self.size)
        got = len(os.listdir(part)) if os.path.isdir(part) else 0
        return "" if got == self.n else f"hay {got} imágenes de {self.n}"

    def _outputs(self, part: str) -> list[str]:
        if self.how == "png":
            return [os.path.join(part, n) for n in sorted(os.listdir(part))]
        if self.how == "mov":                               # la puerta común lo abre con OpenCV, que no sabe: su medida ya la ha comprobado `MOV.verify`
            if X.allowed(self.size) != self.size:
                raise VideoError("Tu versión de PhootFlow ha cambiado mientras se guardaba. Vuelve a exportar.")
            return []
        return [part]

    def _finish(self, part: str) -> str:
        if self.how != "png":
            return super()._finish(part)
        k = 1
        while True:
            p = self.out if k == 1 else f"{self.out} ({k})"
            if not os.path.lexists(p):
                try:
                    os.rename(part, p)
                    return p
                except FileExistsError:
                    pass
                except OSError as e:
                    raise VideoError("No se ha podido poner la carpeta en su sitio.") from e
            k += 1
