"""Claves de los proveedores de IA (D-250 punto 2): las pone la persona en Ajustes y nadie más las toca.

- Se guardan cifradas con DPAPI de su cuenta de Windows (`storage.secrets.SecretFile`, `<cfg>/ia/claves.bin`, entropía
  propia): ni en el repositorio, ni en QSettings, ni en un JSON en claro.
- No se vuelven a enseñar: `masked` da solo «sk-…a1b2» para que la persona sepa cuál puso. La clave sale de aquí
  únicamente hacia el conector (`get`), que la pone en la cabecera de la petición y nada más.
- Nunca aparecen en registros ni en errores: `scrub(texto)` quita de cualquier texto las claves guardadas y lo que
  tenga forma de clave antes de que llegue a la auditoría o a la pantalla.
- Sin DPAPI (otro sistema), no se guarda: `available()` lo dice y Ajustes no ofrece guardarla.
"""
from __future__ import annotations

import os
import re

from storage import secrets as S

ENTROPY = b"PhootFlow-ia-claves-v1"
PROVIDERS = ("anthropic", "openai")
_SHAPE = re.compile(r"\b(sk-[A-Za-z0-9_\-]{8,}|sk-ant-[A-Za-z0-9_\-]{8,}|[A-Za-z0-9_\-]{40,})\b")


def available() -> bool:
    return bool(S.PROTECTED)


class Keys:
    def __init__(self, cfg_dir: str):
        self.file = S.SecretFile(os.path.join(cfg_dir, "ia", "claves.bin"), ENTROPY)

    def _all(self) -> dict:
        try:
            return self.file.read() or {}
        except S.SecretError:
            return {}

    def has(self, provider: str) -> bool:
        return bool(self._all().get(provider))

    def get(self, provider: str) -> str:
        """Solo para el conector. Nunca para mostrarla ni para escribirla en otro sitio."""
        return str(self._all().get(provider, ""))

    def set(self, provider: str, key: str) -> None:
        if provider not in PROVIDERS:
            raise ValueError(f"proveedor desconocido: {provider}")
        if not available():
            raise S.SecretError("Este equipo no puede guardar la clave cifrada.")
        key = (key or "").strip()
        if not key or any(c.isspace() for c in key) or len(key) > 400:
            raise ValueError("Eso no parece una clave: pégala entera, sin espacios.")
        d = self._all()
        d[provider] = key
        self.file.write(d)

    def remove(self, provider: str) -> None:
        d = self._all()
        if d.pop(provider, None) is not None:
            if d:
                self.file.write(d)
            else:
                self.file.delete()

    def masked(self, provider: str) -> str:
        k = self.get(provider)
        if not k:
            return ""
        head = k[:3] if not k.startswith("sk-ant-") else "sk-ant"
        return f"{head}…{k[-4:]}"

    def scrub(self, text: str) -> str:
        out = str(text or "")
        for k in self._all().values():
            if k:
                out = out.replace(k, "[clave]")
        return _SHAPE.sub("[clave]", out)
