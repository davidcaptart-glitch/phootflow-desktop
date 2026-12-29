"""El Visor en «Abrir con» de Windows (sin Qt). Solo HKCU, se quita entero y nunca se pone solo de predeterminado.

- `register()`: aparece en «Abrir con» para todos sus formatos y en Ajustes de Windows › Aplicaciones predeterminadas.
- `choose(grupos)`: los formatos por los que se ofrece allí. Quien elige es la persona, en Windows: `UserChoice` solo se lee.
- `unregister()`: quita lo que puso y nada más.

Nada de esto pasa al arrancar: lo llaman el instalador (`--registrar`, `--quitar`) o la persona (`--formatos`).
"""
from __future__ import annotations

import os
import sys

from visor import files as F

NAME = "PhootFlow Visor"
PROG = "PhootFlow.Visor."
CLASSES = r"Software\Classes"
CAPS = r"Software\PhootFlow\Visor\Capabilities"
APPS = r"Software\RegisteredApplications"
CHOICE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"
SETTINGS = "ms-settings:defaultapps?registeredAppUser=PhootFlow%20Visor"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# (id, nombre, ejemplos, formatos, marcado de partida)
GROUPS = (
    ("raw", "Fotos RAW", "ARW, NEF, CR3, RAF, DNG…", F.RAW, True),
    ("phone", "Fotos de móvil", "HEIC y AVIF", F.PHONE, True),
    ("image", "Imágenes corrientes", "JPG, PNG, WebP, TIFF…", F.IMAGE, False),
    ("svg", "Dibujos", "SVG", F.DRAWING, True),
    ("space", "Modelos 3D", "GLB, GLTF, OBJ, STL, PLY, 3MF, STEP, IGES, BREP, FORMS y SCULPT", F.MESH | F.SOLID, True),
)
# en Windows, cada archivo de FORMS con su nombre (D-287). En la pregunta van con los modelos 3D
OWN = {".pfpart": "Pieza", ".pfweld": "Pieza soldada", ".pfasm": "Ensamblaje", ".pfsculpt": "Figura"}


def progs() -> list[tuple[str, str]]:
    """(id, nombre del tipo) de todo lo que se registra."""
    return [(g[0], g[1]) for g in GROUPS] + [(e[1:], f"{n} de PhootFlow") for e, n in OWN.items()]


def prog(group: str, ext: str) -> str:
    return PROG + (ext[1:] if ext in OWN else group)


class Registry:
    """HKEY_CURRENT_USER. `base` = una clave aparte donde colgarlo todo (pruebas)."""

    def __init__(self, base: str = ""):
        import winreg
        self.w, self.base = winreg, base + "\\" if base else ""

    def get(self, key, name=""):
        try:
            with self.w.OpenKey(self.w.HKEY_CURRENT_USER, self.base + key) as k:
                return self.w.QueryValueEx(k, name)[0]
        except OSError:
            return None

    def set(self, key, name, value):
        with self.w.CreateKey(self.w.HKEY_CURRENT_USER, self.base + key) as k:
            self.w.SetValueEx(k, name, 0, self.w.REG_SZ, value)

    def drop(self, key, name):
        try:
            with self.w.OpenKey(self.w.HKEY_CURRENT_USER, self.base + key, 0, self.w.KEY_SET_VALUE) as k:
                self.w.DeleteValue(k, name)
        except OSError:
            pass

    def kids(self, key) -> list[str]:
        out = []
        try:
            with self.w.OpenKey(self.w.HKEY_CURRENT_USER, self.base + key) as k:
                while True:
                    out.append(self.w.EnumKey(k, len(out)))
        except OSError:
            return out

    def empty(self, key) -> bool:
        try:
            with self.w.OpenKey(self.w.HKEY_CURRENT_USER, self.base + key) as k:
                return self.w.QueryInfoKey(k)[:2] == (0, 0)
        except OSError:
            return False

    def remove(self, key):
        """La clave y lo que cuelga de ella."""
        for kid in self.kids(key):
            self.remove(f"{key}\\{kid}")
        try:
            self.w.DeleteKey(self.w.HKEY_CURRENT_USER, self.base + key)
        except OSError:
            pass

    def changed(self):
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)      # SHCNE_ASSOCCHANGED


def _reg(reg):
    return reg if reg is not None else Registry()


def command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --visor "%1"'
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{exe if os.path.exists(exe) else sys.executable}" "{os.path.join(ROOT, "phootflow_visor.py")}" "%1"'


def icon() -> str:
    return f'"{sys.executable}",0' if getattr(sys, "frozen", False) else f'"{os.path.join(ROOT, "assets", "icon.ico")}",0'


def registered(reg=None) -> bool:
    if reg is None and os.name != "nt":
        return False
    return _reg(reg).get(APPS, NAME) == CAPS


def chosen(reg=None) -> list[str]:
    reg = _reg(reg)
    return [g for g, _n, _e, exts, _on in GROUPS if any(reg.get(CAPS + r"\FileAssociations", e) for e in exts)]


def register(reg=None) -> bool:
    if reg is None and os.name != "nt":
        return False
    reg = _reg(reg)
    before = chosen(reg) if registered(reg) else [g[0] for g in GROUPS if g[4]]
    try:
        for g, name in progs():
            key = rf"{CLASSES}\{PROG}{g}"
            reg.set(key, "", name)
            reg.set(key + r"\DefaultIcon", "", icon())
            reg.set(key + r"\shell\open\command", "", command())
            reg.set(key + r"\Application", "ApplicationName", NAME)          # si no, «Abrir con» diría «Python»
            reg.set(key + r"\Application", "ApplicationIcon", icon())
            reg.set(key + r"\Application", "AppUserModelID", "PhootFlow.Visor")
        for g, _n, _e, exts, _on in GROUPS:
            for e in exts:                     # un valor más en la lista de Windows: lo que hubiera sigue igual
                reg.set(rf"{CLASSES}\{e}\OpenWithProgids", prog(g, e), "")
        reg.set(CAPS, "ApplicationName", NAME)
        reg.set(CAPS, "ApplicationIcon", icon())
        reg.set(CAPS, "ApplicationDescription", "Ver fotos, RAW, dibujos y modelos 3D. Solo mira: nunca cambia el archivo.")
        choose(before, reg)
        reg.set(APPS, NAME, CAPS)
        reg.changed()
    except OSError:
        return False
    return True


def choose(groups, reg=None) -> None:
    """Los formatos por los que el Visor se ofrece como predeterminado. En «Abrir con» sigue en todos."""
    reg = _reg(reg)
    for g, _n, _e, exts, _on in GROUPS:
        for e in exts:
            if g in groups:
                reg.set(CAPS + r"\FileAssociations", e, prog(g, e))
            else:
                reg.drop(CAPS + r"\FileAssociations", e)
    reg.changed()


def unregister(reg=None) -> bool:
    if reg is None and os.name != "nt":
        return False
    reg = _reg(reg)
    try:
        reg.drop(APPS, NAME)
        reg.remove(CAPS.rsplit("\\", 1)[0])
        for g, _n in progs():
            reg.remove(rf"{CLASSES}\{PROG}{g}")
        for g, _n, _e, exts, _on in GROUPS:
            for e in exts:
                reg.drop(rf"{CLASSES}\{e}\OpenWithProgids", prog(g, e))
                for key in (rf"{CLASSES}\{e}\OpenWithProgids", rf"{CLASSES}\{e}"):
                    if reg.empty(key):         # solo si no le queda nada de nadie
                        reg.remove(key)
        reg.changed()
    except OSError:
        return False
    return True


def ours(ext: str, reg=None) -> bool:
    """¿La persona ha elegido el Visor para ese formato? Solo se lee: escribirlo está protegido y no es cosa nuestra."""
    reg = _reg(reg)
    got = [reg.get(rf"{CHOICE}\{ext}\{k}", "ProgId") for k in (r"UserChoiceLatest\ProgId", "UserChoice")]
    return next((v for v in got if v), "").startswith(PROG)


def outcome(groups, reg=None) -> dict[str, bool]:
    """{grupo: ha quedado}. Basta un formato del grupo: nadie tiene archivos de las 25 cámaras."""
    return {g: any(ours(e, reg) for e in exts) for g, _n, _e, exts, _on in GROUPS if g in groups}


def open_settings() -> None:
    if hasattr(os, "startfile"):
        os.startfile(SETTINGS)                 # noqa: S606 — la página de Windows, no un archivo
