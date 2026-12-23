"""Servidor de cuentas falso para la web de la cuenta (PhootFlow-Mobile/apps/cuenta) y el recorrido de punta a punta.

Amplía `FakeAuth` (lo del escritorio sigue igual) con lo que usa la web, imitando la forma de Supabase Auth y de las
funciones `cuenta` (IDENTITY) y `tienda` (LICENSING, simulada: el contenido de verdad es de licencias-web):
registro con correo por confirmar, entrar con contraseña o enlace, recuperar, cambiar la contraseña, renovar,
salir, el consentimiento del servidor OAuth (`/oauth/consent` de la web) y las acciones de la cuenta.

Los correos no se mandan: se guardan en `outbox` (y en GET /__falso/correos) con su enlace.
Solo 127.0.0.1. Arrancar a mano para probar la web:
    python tests/fake_cuenta_web.py --web http://localhost:5175
"""
from __future__ import annotations

import argparse
import datetime
import json
import secrets
import time
import urllib.parse
import uuid

from fake_cuenta_server import USER, FakeAuth

PASSWORD = "contraseña-de-prueba"
EDITABLE = {"nombre", "apellidos", "nombre_publico", "descripcion", "pais", "idioma", "zona_horaria", "contacto",
            "publico", "preferencias"}
PUBLICABLE = {"nombre_publico", "foto", "descripcion", "pais", "contacto"}
APPS = {"phootflow-desktop": "PhootFlow para Windows", "capture-desktop": "PhootFlow Capture",
        "cuenta-web": "Mi cuenta (web)", "phootflow-pro": "PhootFlow Pro", "phootflow-lite": "PhootFlow Lite"}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class FakeCuenta(FakeAuth):
    def __init__(self, web: str = "http://localhost:5175", expires_in: int = 3600, port: int = 0):
        super().__init__(expires_in, port)
        self.web = web.rstrip("/")
        self.cors = (self.web,)
        self.users: dict = {}            # id -> usuario (con password, perfil, eventos)
        self.by_email: dict = {}
        self.fam_user: dict = {}         # familia (sesión) -> id de usuario
        self.links: dict = {}            # token de correo -> (tipo, id de usuario)
        self.authz: dict = {}            # authorization_id -> petición OAuth pendiente
        self.outbox: list = []           # correos «enviados»
        self.equipos: dict = {}          # id de usuario -> equipos de licencia simulados (tienda)
        self.liberados = 0
        self._next_user = None
        ana = self._add_user(USER["email"], PASSWORD, confirmed=True, uid=USER["id"])
        ana["perfil"].update(nombre="Ana", apellidos="García López", nombre_publico="Ana",
                             publico=["nombre_publico"])
        self.equipos[ana["id"]] = [
            {"equipo_id": str(uuid.uuid4()), "licencia": "PF-••••-7Q2K", "producto": "PHOOTFLOW COMPLETE",
             "dispositivo_id": None, "nombre": "PC del estudio (antiguo)", "version": "0.3.2",
             "ultimo_uso": "2026-10-02T18:20:00Z"}]

    # ---- usuarios
    def _add_user(self, email: str, password: str, confirmed: bool = False, uid: str | None = None) -> dict:
        uid = uid or secrets.token_hex(4) + "-" + "-".join(secrets.token_hex(2) for _ in range(3)) + "-" + \
            secrets.token_hex(6)
        u = {"id": uid, "email": email, "password": password, "created_at": _now(),
             "email_confirmed_at": _now() if confirmed else None, "user_metadata": {},
             "perfil": {"id": uid, "estado": "ACTIVE" if confirmed else "PENDING_VERIFICATION", "nombre": "",
                        "apellidos": "", "nombre_publico": "", "foto": None, "descripcion": "", "pais": None,
                        "idioma": "es", "zona_horaria": "Europe/Madrid", "contacto": {}, "publico": [],
                        "preferencias": {}, "creado": _now()},
             "eventos": []}
        self.users[uid] = u
        self.by_email[email.lower()] = uid
        self._event(uid, "registro")
        if confirmed:
            self._event(uid, "correo_verificado")
        return u

    def _event(self, uid: str, tipo: str, **detalle) -> None:
        self.users[uid]["eventos"].insert(0, {"tipo": tipo, "cuando": _now(), "detalle": detalle})

    def _public_user(self, u: dict) -> dict:
        meta = dict(u["user_metadata"])
        if u["perfil"].get("nombre_publico"):
            meta["nombre_publico"] = u["perfil"]["nombre_publico"]
        return {"id": u["id"], "email": u["email"], "email_confirmed_at": u["email_confirmed_at"],
                "user_metadata": meta, "created_at": u["created_at"]}

    def _issue(self, family: str) -> dict:
        uid = self._next_user or self.fam_user.get(family)
        if uid:
            self.fam_user[family] = uid
            self.user = self._public_user(self.users[uid])
        out = super()._issue(family)
        self._next_user = None
        return out

    def _session_for(self, uid: str) -> dict:
        fam = secrets.token_hex(8)
        self.families[fam] = True
        self._next_user = uid
        return self._issue(fam)

    def _mail(self, to: str, kind: str, uid: str, redirect: str) -> None:
        tok = secrets.token_urlsafe(18)
        self.links[tok] = (kind, uid)
        link = f"{self.url}/auth/v1/verify?" + urllib.parse.urlencode(
            {"token": tok, "type": kind, "redirect_to": redirect or self.web})
        self.outbox.append({"to": to, "type": kind, "link": link, "cuando": _now()})

    # ---- peticiones
    def handle(self, method, path, q, form, bearer):
        if path == "/__falso/correos":
            return 200, {"correos": self.outbox}
        if path == "/auth/v1/signup" and method == "POST":
            email, pw = str(form.get("email", "")).strip().lower(), str(form.get("password", ""))
            if "@" not in email or len(pw) < 10:
                return 422, {"error_code": "weak_password" if "@" in email else "validation_failed"}
            if not (form.get("gotrue_meta_security") or {}).get("captcha_token"):
                return 400, {"error_code": "captcha_failed"}
            uid = self.by_email.get(email)
            if uid:                                         # sin pistas: la misma respuesta; el correo lo dice
                self.outbox.append({"to": email, "type": "ya_tienes_cuenta", "link": self.web + "/entrar",
                                    "cuando": _now()})
                return 200, {"id": "00000000-0000-0000-0000-000000000000", "email": email}
            u = self._add_user(email, pw)
            u["user_metadata"] = {"condiciones": (form.get("data") or {}).get("condiciones", {})}
            self._mail(email, "signup", u["id"], (form.get("options") or {}).get("email_redirect_to")
                       or q.get("redirect_to") or self.web + "/confirmado")
            return 200, {"id": u["id"], "email": email}
        if path == "/auth/v1/resend" and method == "POST":
            uid = self.by_email.get(str(form.get("email", "")).lower())
            if uid and not self.users[uid]["email_confirmed_at"]:
                self._mail(self.users[uid]["email"], "signup", uid, self.web + "/confirmado")
            return 200, {}
        if path in ("/auth/v1/recover", "/auth/v1/otp") and method == "POST":
            email = str(form.get("email", "")).lower()
            uid = self.by_email.get(email)
            kind = "recovery" if path.endswith("recover") else "magiclink"
            if uid:
                self._mail(email, kind, uid, form.get("redirect_to") or q.get("redirect_to") or
                           self.web + ("/nueva-contrasena" if kind == "recovery" else "/"))
                if kind == "recovery":
                    self._event(uid, "recuperacion_pedida")
            return 200, {}
        if path == "/auth/v1/verify" and method == "GET":
            got = self.links.pop(q.get("token", ""), None)
            target = q.get("redirect_to") or self.web
            if not got:
                return 303, {"__location__": target + "#error=access_denied&error_code=otp_expired"}
            kind, uid = got
            u = self.users[uid]
            if kind == "signup" and not u["email_confirmed_at"]:
                u["email_confirmed_at"] = _now()
                u["perfil"]["estado"] = "ACTIVE"
                self._event(uid, "correo_verificado")
            tok = self._session_for(uid)
            frag = urllib.parse.urlencode({"access_token": tok["access_token"], "refresh_token": tok["refresh_token"],
                                           "expires_in": tok["expires_in"], "token_type": "bearer", "type": kind})
            return 303, {"__location__": target + "#" + frag}
        if path == "/auth/v1/token" and method == "POST":
            gt = q.get("grant_type") or form.get("grant_type")
            if gt == "password":
                uid = self.by_email.get(str(form.get("email", "")).lower())
                u = self.users.get(uid) if uid else None
                if not u or u["password"] != form.get("password"):
                    return 400, {"error_code": "invalid_credentials"}
                if not u["email_confirmed_at"]:
                    return 400, {"error_code": "email_not_confirmed"}
                self._event(uid, "acceso")
                return 200, self._session_for(uid)
            if gt == "refresh_token":
                return super().handle("POST", "/auth/v1/oauth/token", {}, {**form, "grant_type": gt}, "")
            return 400, {"error_code": "unsupported_grant_type"}
        if path == "/auth/v1/oauth/token" and method == "POST" and form.get("grant_type") == "authorization_code":
            c = self.codes.get(form.get("code", ""))
            self._next_user = c.get("user") if c else None
            return super().handle(method, path, q, form, bearer)
        if path == "/auth/v1/oauth/authorize" and method == "GET":
            aid = secrets.token_urlsafe(12)
            self.authz[aid] = dict(q)
            return 302, {"__location__": f"{self.web}/oauth/consent?authorization_id={aid}"}
        if path == "/functions/v1/tienda" and method == "POST":
            fam = self.access.get(bearer)
            if not fam or not self.families.get(fam):
                return 401, {"error": "sin_sesion"}
            return self._tienda(self.fam_user.get(fam), form)
        if path.startswith("/auth/v1/oauth/authorizations/"):
            fam = self.access.get(bearer)
            if not fam or not self.families.get(fam):
                return 401, {"error_code": "no_authorization"}
            uid = self.fam_user.get(fam)
            parts = path.split("/")
            aid = parts[5] if len(parts) > 5 else ""
            req = self.authz.get(aid)
            if not req:
                return 404, {"error_code": "not_found"}
            if method == "GET":
                return 200, {"authorization_id": aid, "redirect_uri": req["redirect_uri"], "scope": req.get("scope"),
                             "client": {"id": req["client_id"], "name": APPS.get(req["client_id"], req["client_id"])},
                             "user": {"id": uid, "email": self.users[uid]["email"]}}
            if method == "POST" and path.endswith("/consent"):
                self.authz.pop(aid)
                ru = req["redirect_uri"]
                if form.get("action") != "approve":
                    return 200, {"redirect_url": ru + "?" + urllib.parse.urlencode(
                        {"error": "access_denied", "state": req["state"]})}
                code = secrets.token_urlsafe(24)
                self.codes[code] = {"challenge": req["code_challenge"], "redirect": ru, "client": req["client_id"],
                                    "user": uid}
                return 200, {"redirect_url": ru + "?" + urllib.parse.urlencode({"code": code, "state": req["state"]})}
        fam = self.access.get(bearer)
        if path == "/auth/v1/user" and method == "PUT" and fam and self.families.get(fam):
            u = self.users[self.fam_user[fam]]
            if "password" in form:
                if len(str(form["password"])) < 10:
                    return 422, {"error_code": "weak_password"}
                u["password"] = form["password"]
                self._event(u["id"], "contrasena_cambiada")
            return 200, self._public_user(u)
        if path == "/auth/v1/user" and fam and self.families.get(fam) and fam in self.fam_user:
            return 200, self._public_user(self.users[self.fam_user[fam]])
        if path == "/functions/v1/cuenta" and method == "POST" and fam and self.families.get(fam) \
                and fam in self.fam_user and form.get("accion") != "registrar_dispositivo":
            return self._cuenta(self.fam_user[fam], fam, form)
        if path == "/functions/v1/cuenta" and form.get("accion") == "registrar_dispositivo" and fam \
                and self.families.get(fam):
            st, body = super().handle(method, path, q, form, bearer)
            if st == 200:
                d = self.devices[fam]
                d.setdefault("vinculado", _now())
                d["ultimo_uso"] = _now()
                uid = self.fam_user.get(fam)
                if uid and body.get("nuevo"):
                    self._event(uid, "dispositivo_vinculado", nombre=d.get("nombre", ""))
                    if d.get("app") == "phootflow-desktop":   # la 005 de licencias-web lo enlazaría con su equipo
                        self.equipos.setdefault(uid, []).insert(0, {
                            "equipo_id": str(uuid.uuid4()), "licencia": "PF-••••-7Q2K",
                            "producto": "PHOOTFLOW COMPLETE", "dispositivo_id": d["dispositivo_id"],
                            "nombre": d.get("nombre", ""), "version": d.get("version", ""), "ultimo_uso": _now()})
            return st, body
        return super().handle(method, path, q, form, bearer)

    # ---- función cuenta (IDENTITY)
    def _cuenta(self, uid: str, fam: str, form: dict):
        u = self.users[uid]
        a = form.get("accion")
        if a == "perfil":
            return 200, {"perfil": {**u["perfil"], "email": u["email"]}}
        if a == "perfil_guardar":
            datos = form.get("datos") or {}
            if not isinstance(datos, dict) or set(datos) - EDITABLE:
                return 400, {"error": "campo_no_valido"}
            if "publico" in datos and set(datos["publico"]) - PUBLICABLE:
                return 400, {"error": "campo_no_valido"}
            u["perfil"].update(datos)
            return 200, {"perfil": {**u["perfil"], "email": u["email"]}}
        if a == "sesiones":
            out = []
            for f, d in self.devices.items():
                if self.fam_user.get(f) == uid and self.families.get(f):
                    out.append({"dispositivo_id": d["dispositivo_id"], "nombre": d.get("nombre", ""),
                                "tipo": d.get("tipo", "otro"), "app": d.get("app", ""),
                                "app_nombre": APPS.get(d.get("app", ""), d.get("app", "")),
                                "version": d.get("version", ""), "vinculado": d.get("vinculado"),
                                "ultimo_uso": d.get("ultimo_uso"), "actual": f == fam})
            return 200, {"sesiones": out}
        if a in ("dispositivo_revocar", "dispositivo_renombrar"):
            for f, d in self.devices.items():
                if d["dispositivo_id"] == form.get("dispositivo_id") and self.fam_user.get(f) == uid \
                        and self.families.get(f):
                    if a == "dispositivo_renombrar":
                        d["nombre"] = str(form.get("nombre", ""))[:80].strip()
                        return 200, {"dispositivo": d}
                    self.families[f] = False     # revocado: el equipo conserva su dispositivo_id (§6.2: el de un
                    # PC robado se libera desde «Mis dispositivos»); solo pasaría a null al borrar la fila (la baja)
                    self._event(uid, "dispositivo_revocado", nombre=d.get("nombre", ""))
                    return 204, b""
            return 404, {"error": "no_existe"}
        if a == "cerrar_otras":
            n = 0
            for f in list(self.families):
                if self.fam_user.get(f) == uid and f != fam and self.families[f]:
                    self.families[f] = False
                    n += 1
            self._event(uid, "cierre_todas", sesiones=n)
            return 200, {"cerradas": n}
        if a == "eventos":
            return 200, {"eventos": u["eventos"][:min(int(form.get("limite") or 50), 100)]}
        if a == "exportar":
            return 200, {"datos": {"perfil": u["perfil"], "eventos": u["eventos"][:100],
                                   "dispositivos": [{k: v for k, v in d.items() if k != "equipo_huella"}
                                                    for f, d in self.devices.items() if self.fam_user.get(f) == uid]}}
        if a == "baja_pedir":
            return 503, {"error": "pendiente_decision"}
        if a == "baja_cancelar":
            return 204, b""
        return 400, {"error": "peticion"}

    # ---- función tienda (LICENSING, simulada para el hueco de la web)
    def _tienda(self, uid: str, form: dict):
        a = form.get("accion")
        if a == "mis_licencias":                # la forma de licencia.mis_licencias (008, licencias-web)
            c = lambda prod, nombre, periodo, fin: {"producto": prod, "nombre": nombre, "estado": "activa",
                "fin_periodo": fin, "gracia_hasta": None, "cancelar_al_final": False, "origen": "legado" if not periodo
                else "stripe", "periodo": periodo}
            return 200, {"licencias": [
                {"licencia": "6f1c2b9e-0000-4000-8000-000000000001", "producto": "PHOOTFLOW COMPLETE",
                 "origen": "manual", "estado": "activa", "clave_fin": "Q7Q2K", "caduca": None, "equipos_max": 3,
                 "equipos_usados": len(self.equipos.get(uid, [])),
                 "contrataciones": [c("PF-ALL", "PHOOTFLOW COMPLETE", None, None)], "prueba_hasta": None,
                 "suscripcion": None},
                {"licencia": "6f1c2b9e-0000-4000-8000-000000000002", "producto": "Prueba de PHOOTFLOW COMPLETE",
                 "origen": "web", "estado": "activa", "clave_fin": "8H3KP", "caduca": None, "equipos_max": 1,
                 "equipos_usados": 0, "contrataciones": [], "prueba_hasta": "2027-01-05T10:00:00Z",
                 "suscripcion": None}]}
        if a == "mis_equipos":
            return 200, {"equipos": [{k: v for k, v in e.items() if k != "sin_sesion"} for e in self.equipos.get(uid, [])]}
        if a == "vincular":
            clave = str(form.get("clave", ""))
            if not clave.startswith("PF-"):
                return 404, {"error": "clave_no_valida"}     # como la tienda de verdad (7c598ad)
            if clave.endswith("XXXX"):                       # simulada: de otra cuenta
                return 409, {"error": "de_otra_cuenta"}
            return 200, {"licencia": clave[:3] + "••••-" + clave[-4:]}
        if a == "liberar":                     # contrato de licencias-web: docs/licencias_web.md §6.2
            try:
                uuid.UUID(str(form.get("equipo_id")))
            except ValueError:
                return 400, {"error": "peticion"}            # la tienda de verdad solo acepta UUID
            eqs = self.equipos.get(uid, [])
            for e in eqs:
                if e["equipo_id"] == form.get("equipo_id"):
                    if e.get("organizacion") and not e.get("administrador"):
                        return 403, {"error": "solo_administrador"}
                    proxima = (datetime.datetime.now(datetime.timezone.utc)
                               + datetime.timedelta(days=30)).isoformat().replace("+00:00", "Z")
                    if self.liberados >= 3:
                        return 429, {"error": "limite", "proxima": proxima}
                    eqs.remove(e)
                    self.liberados += 1
                    return 200, {"ok": True, "quedan": 3 - self.liberados, "proxima": proxima}
            return 404, {"error": "no_encontrado"}      # no es suyo o no existe: no se dice de quién es
        return 400, {"error": "peticion"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--web", default="http://127.0.0.1:5175")
    ap.add_argument("--port", type=int, default=54321)
    a = ap.parse_args()
    f = FakeCuenta(a.web, port=a.port)
    print(json.dumps({"url": f.url, "web": f.web, "usuario": USER["email"], "contrasena": PASSWORD}), flush=True)
    try:
        f.thread.join()
    except KeyboardInterrupt:
        f.close()


if __name__ == "__main__":
    main()
