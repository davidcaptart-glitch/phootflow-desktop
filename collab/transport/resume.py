"""Subidas que se pueden parar y retomar (sin Qt): un cuaderno en disco con lo que ya está en Drive.

`module_share.publish(…, journal=ruta, cancel=…)` lo escribe tras **cada** archivo: la carpeta, y de cada uno su id en Drive
y la huella del que se subió. Al volver a llamar, lo que ya está arriba y no ha cambiado no se repite; también vale para
poner al día una entrega de cientos de fotos subiendo solo las que cambian. Si se cortó entre subir un archivo y apuntarlo,
se busca por su nombre en la carpeta y se aprovecha: no queda repetido. El enlace se crea al final: mientras la primera
subida no termina, el cliente no ve nada."""
from __future__ import annotations

import json
import os


class Stopped(ValueError):
    """Parada a propósito. Lo subido se aprovecha al seguir."""

    def __init__(self, done: int, total: int):
        self.done, self.total = done, total
        super().__init__(f"Subida parada: {done} de {total}. Puedes seguir por donde iba.")


def sig(path: str) -> str:
    st = os.stat(path)
    return f"{st.st_size}-{st.st_mtime_ns}"


class Journal:
    def __init__(self, path: str):
        self.path, self.folder, self.done, self.next, self.name = path, "", {}, None, ""
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            self.folder = str(d["folder"])
            self.done = {str(k): (str(v[0]), str(v[1])) for k, v in d["done"].items()}
            self.next, self.name = d.get("next"), str(d.get("name") or "")
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
            pass                                                   # sin cuaderno o dañado: se empieza de cero

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"folder": self.folder, "done": self.done, "next": self.next, "name": self.name}, f, ensure_ascii=False)
        os.replace(self.path + ".tmp", self.path)

    def start(self, drive, folder: str) -> set | None:
        """Comprueba el cuaderno contra lo que hay de verdad en Drive. Los ids que hay, si se ha mirado."""
        there = None
        if folder != self.folder:
            self.folder, self.done, self.next = folder, {}, None
        elif self.done or self.next:
            there = {f["id"] for f in drive.children(folder)}
            self.done = {k: v for k, v in self.done.items() if v[0] in there}
            if self.next and self.name:                             # la que se estaba subiendo al cortarse
                fid = self.adopt(drive, self.next, self.name)
                if fid:
                    self.done[self.next], self.next = (fid, ""), None    # sin huella: se vuelve a poner entera
        self.save()
        return there

    def adopt(self, drive, key: str, name: str) -> str:
        """El archivo que se subió justo antes del corte y no llegó a apuntarse, si está."""
        if self.next != key:
            return ""
        mine = {v[0] for v in self.done.values()}
        return next((f["id"] for f in drive.children(self.folder, name) if f["id"] not in mine), "")

    def begin(self, key: str, name: str = "") -> None:
        self.next, self.name = key, name
        self.save()

    def add(self, key: str, fid: str, s: str) -> None:
        self.done[key], self.next = (fid, s), None
        self.save()

    def remove(self) -> None:
        try:
            os.remove(self.path)
        except OSError:
            pass

    def forget(self, keys) -> None:
        for k in keys:
            self.done.pop(k, None)
        self.save()


def state(path: str) -> dict:
    """{done, folder} de una subida a medias o terminada; para decir «214 de 611»."""
    j = Journal(path)
    return {"done": len(j.done), "folder": j.folder}
