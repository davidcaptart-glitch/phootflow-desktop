"""Founders (D-272) desde el panel de David (solo para David; no va en el paquete de la app).

Personas invitadas por correo que usan PhootFlow gratis con las opciones que se les marquen. Todo lo hace la base
(migración 011, funciones `licencia.founder_*`): aquí solo se genera el token, se arma el correo y se deja constancia
en la auditoría del backoffice. Lo mismo hace la función `admin` para la web (servidor_licencias/functions/admin).

El token se genera aquí y solo se guarda su huella (SHA-256 en hex). Sin proveedor de correo (Brevo aún no está),
`invitar` y `reenviar` devuelven el mensaje para mandarlo a mano: el enlace no se puede volver a ver después.
"""
from __future__ import annotations

import datetime as dt
import getpass
import hashlib
import secrets

UTC = dt.timezone.utc
CADUCA_DIAS = 14          # la invitación (lo concedido dura lo que diga `hasta`)
WEB = "https://cuenta.phootflow.com"
TODO = "todo"


class ErrorFounder(Exception):
    pass


def huella(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def nuevo_token() -> tuple[str, str]:
    t = secrets.token_urlsafe(32)               # 43 caracteres, como el de la función admin
    return t, huella(t)


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def _fecha(iso: str) -> str:
    d = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(UTC)   # como correo.ts
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def mensaje(para: str, enlace: str, nombres: list[str], hasta: str | None, caduca: str) -> dict:
    """El correo de la invitación. Mismo texto que `invitacionFounder` de _shared/correo.ts (lo comprueba una prueba)."""
    lineas = [
        "Hola:",
        "",
        f"Te invitamos a usar PhootFlow como founder, gratis: {', '.join(nombres)}.",
        f"Lo tendrás hasta el {_fecha(hasta)}." if hasta else "Sin fecha de fin.",
        "No hay que pagar nada ni poner ninguna tarjeta.",
        "",
        f"Para aceptarla, entra con tu cuenta PhootFlow de {para} (o créala con ese correo):",
        enlace,
        "",
        f"La invitación es solo para ti y vale hasta el {_fecha(caduca)}. Si no la esperabas, no hagas nada.",
    ]
    return {"para": para, "asunto": "Te invitamos a PhootFlow como founder", "texto": "\n".join(lineas)}


class Founders:
    """`rpc(funcion, args)` llama a `licencia.<funcion>` (con la clave de servicio) y devuelve su JSON."""

    def __init__(self, rpc, web: str = WEB, quien: str | None = None, ahora=None):
        self.rpc = rpc
        self.web = web.rstrip("/")
        self.ahora = ahora or (lambda: dt.datetime.now(UTC))
        try:
            self.quien = quien or "admin:" + getpass.getuser()
        except Exception:
            self.quien = "admin"

    @classmethod
    def de_admin(cls, admin, **k) -> "Founders":
        """Sobre admin_licencias.Admin (PostgREST, esquema «licencia»)."""
        return cls(lambda fn, args: admin._req("POST", "rpc/" + fn, args, schema="licencia"), **k)

    def disponible(self) -> bool:
        try:
            self.rpc("founder_lista", {})
            return True
        except (SystemExit, Exception):
            return False

    def _auditar(self, accion: str, objeto: str, despues, motivo: str = ""):
        self.rpc("admin_auditar", {"usuario": None, "rol": "owner", "accion": accion, "objeto": objeto,
                                   "antes": None, "despues": despues, "motivo": motivo, "ip_hash": "panel"})

    def lista(self) -> list[dict]:
        return self.rpc("founder_lista", {}) or []

    def ver(self, id_: str) -> dict:
        return self.rpc("founder_ver", {"id": id_})

    @staticmethod
    def _opciones(opciones) -> list[str]:
        o = list(dict.fromkeys(opciones or []))
        if not o:
            raise ErrorFounder("Marca al menos una opción.")
        if TODO in o and len(o) > 1:
            raise ErrorFounder("«Todo PhootFlow» ya lo incluye todo: no marques nada más.")
        return o

    def _correo(self, inv: dict, token: str, caduca: str) -> dict:
        return mensaje(inv["correo"], f"{self.web}/founder?t={token}", inv.get("nombres") or [], inv.get("hasta"),
                       caduca)

    def invitar(self, correo: str, opciones, hasta: str | None = None, nota: str = "") -> tuple[dict, dict]:
        """Devuelve (invitación, mensaje para mandar)."""
        correo = (correo or "").strip().lower()
        if "@" not in correo or "." not in correo.split("@")[-1]:
            raise ErrorFounder("Escribe un correo válido.")
        token, h = nuevo_token()
        caduca = (self.ahora() + dt.timedelta(days=CADUCA_DIAS)).isoformat()
        inv = self.rpc("founder_invitar", {"correo": correo, "opciones": self._opciones(opciones), "hasta": hasta,
                                           "nota": nota or "", "huella": h, "caduca": caduca, "quien": self.quien})
        self._auditar("founder_invitar", "founder:" + inv["id"], {"correo": correo, "opciones": inv["opciones"],
                                                                  "hasta": hasta, "enviado": False}, nota)
        return inv, self._correo(inv, token, caduca)

    def reenviar(self, id_: str) -> tuple[dict, dict]:
        token, h = nuevo_token()
        caduca = (self.ahora() + dt.timedelta(days=CADUCA_DIAS)).isoformat()
        inv = self.rpc("founder_reenviar", {"id": id_, "huella": h, "caduca": caduca, "quien": self.quien})
        self._auditar("founder_reenviar", "founder:" + id_, {"envios": inv.get("envios"), "enviado": False})
        return inv, self._correo(inv, token, caduca)

    def cambiar(self, id_: str, opciones=None, hasta: str | None = None, sin_fin: bool = False,
                nota: str | None = None) -> dict:
        r = self.rpc("founder_cambiar", {"id": id_, "opciones": None if opciones is None else self._opciones(opciones),
                                         "hasta": None if sin_fin else hasta, "nota": nota, "sin_fin": sin_fin,
                                         "quien": self.quien})
        self._auditar("founder_cambiar", "founder:" + id_, {"opciones": r["opciones"], "hasta": r["hasta"]})
        return r

    def retirar(self, id_: str) -> dict:
        r = self.rpc("founder_retirar", {"id": id_, "quien": self.quien})
        self._auditar("founder_retirar", "founder:" + id_, {"estado": r["estado"]})
        return r
