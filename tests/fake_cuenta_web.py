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
        self.compras: dict = {}          # id de usuario -> {familias, periodo, quitar, desde} (tienda simulada, D-274)
        self.estado_licencias = "ejemplo"   # «ejemplo» = las dos de siempre + la compra; otro = solo la compra
        self.prueba_hasta = None         # resumen_cuenta (013): ya probó, hasta cuándo
        self.pago_terminado = False      # resumen_cuenta: ya pagó algo que se acabó
        self.founders: dict = {}         # token -> invitación founder (D-272, 011 de licencias-web; IDENTITY)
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
        if path == "/__falso/estado" and method == "POST":   # para ver a mano cada caso de «Licencias» (D-274)
            self.estado_licencias = form.get("licencias", self.estado_licencias)
            self.prueba_hasta = form.get("prueba_hasta", self.prueba_hasta)
            self.pago_terminado = bool(form.get("pago_terminado", self.pago_terminado))
            if form.get("sin_compras"):
                self.compras.clear()
            return 200, {"ok": True}
        if path == "/__falso/founder" and method == "POST":   # el backoffice simulado: invitar o retirar (IDENTITY)
            if form.get("retirar"):
                self.founders[form["retirar"]]["estado"] = "retirada"
                return 200, {"ok": True}
            token = secrets.token_urlsafe(32)                # 43 caracteres, como el de verdad
            dias = float(form.get("caduca_dias", 14))
            self.founders[token] = {"correo": str(form.get("correo", "")).lower(), "estado": "pendiente",
                                    "nombres": form.get("nombres") or ["Todo PhootFlow"], "hasta": form.get("hasta"),
                                    "caduca": time.time() + dias * 86400, "cuenta": None, "desde": None}
            return 200, {"token": token, "enlace": self.web + "/founder?t=" + token}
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
        if path == "/functions/v1/tienda" and method == "POST" and form.get("accion") in ("precios", "presupuesto"):
            return self._tienda(None, form)                  # sin sesión, como la tienda de verdad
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
        if a == "precios":                      # licencia.tarifa (012)
            return 200, {"productos": [], "tarifa": TARIFA}
        if a == "presupuesto":
            try:
                return 200, presupuesto(form.get("familias"), form.get("espacios") or [], form.get("periodo"),
                                        form.get("proximamente") is not True)
            except ValueError as e:
                return (400 if str(e) == "peticion" else 409), {"error": str(e)}
        if a == "comprar" and "familias" in form:   # 013: la cesta; aquí sin Stripe, se aplica al momento
            if form.get("desistimiento") is not True and form.get("bajar") is not True:
                return 400, {"error": "falta_desistimiento"}
            try:
                pre = presupuesto(form.get("familias"), [], form.get("periodo"), True)
            except ValueError as e:
                return (400 if str(e) == "peticion" else 409), {"error": str(e)}
            quiere, ya = set(pre["familias"]), self.compras.get(uid)
            if not ya:
                self.compras[uid] = {"familias": pre["familias"], "periodo": pre["periodo"], "quitar": [],
                                     "desde": _ahora()}
                return 200, {"peticion": str(uuid.uuid4()), "url": f"{self.web}/listo?p=simulada"}
            tiene = set(ya["familias"])
            if ya["periodo"] != pre["periodo"]:
                return 409, {"error": "periodo_distinto"}
            if quiere == tiene:
                return 409, {"error": "ya_incluido"}
            if quiere > tiene:
                ya["familias"] = pre["familias"]
                return 200, {"peticion": str(uuid.uuid4()), "cambio": True, "cuando": "ahora", "fin": None}
            if quiere < tiene:
                if form.get("bajar") is not True:
                    return 409, {"error": "ya_incluido"}
                ya["quitar"] = sorted(tiene - quiere)
                return 200, {"peticion": str(uuid.uuid4()), "cambio": True, "cuando": "fin", "fin": FIN_PERIODO}
            return 409, {"error": "de_una_en_una"}
        if a == "founder":                      # licencia.founder_aceptar (011): mismos códigos y el mismo orden
            t = str(form.get("token", ""))
            if not (40 <= len(t) <= 60):
                return 400, {"error": "peticion"}
            inv = self.founders.get(t)
            if not inv:
                return 404, {"error": "invitacion_no_valida"}
            if inv["estado"] == "retirada":
                return 410, {"error": "retirada"}
            if inv["estado"] == "aceptada":
                if inv["cuenta"] == uid:
                    if form.get("ver") is True:
                        return 200, {"estado": "aceptada", "ya": True, "nombres": inv["nombres"], "hasta": inv["hasta"],
                                     "caduca": None, "correo": "tuyo"}
                    return 200, {"licencia": FOUNDER_LIC, "ya": True, "hasta": inv["hasta"], "nombres": inv["nombres"]}
                return 409, {"error": "usada"}
            if inv["caduca"] <= time.time():
                return 410, {"error": "caducada"}
            u = self.users[uid]
            if form.get("ver") is True:          # licencia.founder_consultar (014): sin aceptar ni dar el correo invitado
                correo = ("sin_verificar" if not u["email_confirmed_at"]
                          else "tuyo" if u["email"].lower() == inv["correo"] else "otro")
                caduca = datetime.datetime.fromtimestamp(inv["caduca"], datetime.timezone.utc)
                return 200, {"estado": "pendiente", "ya": False, "nombres": inv["nombres"], "hasta": inv["hasta"],
                             "caduca": caduca.isoformat().replace("+00:00", "Z"), "correo": correo}
            if not u["email_confirmed_at"]:
                return 403, {"error": "correo_sin_verificar"}
            if u["email"].lower() != inv["correo"]:
                return 409, {"error": "otro_correo"}
            inv.update(estado="aceptada", cuenta=uid, desde=_now())
            return 200, {"licencia": FOUNDER_LIC, "ya": False, "hasta": inv["hasta"], "nombres": inv["nombres"]}
        if a == "mis_licencias" and self.estado_licencias != "ejemplo":
            return 200, {"licencias": self._mis_licencias(uid) + self._founder_lics(uid), "prueba_hasta": self.prueba_hasta,
                         "pago_terminado": self.pago_terminado}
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
                 "suscripcion": None}] + self._mis_licencias(uid) + self._founder_lics(uid),
                "prueba_hasta": self.prueba_hasta,
                "pago_terminado": self.pago_terminado}
        if a == "mis_equipos":
            return 200, {"equipos": [{k: v for k, v in e.items() if k != "sin_sesion"} for e in self.equipos.get(uid, [])]}
        if a == "vincular":
            clave = str(form.get("clave", ""))
            if not clave.startswith("PF-"):
                return 404, {"error": "clave_no_valida"}     # como la tienda de verdad (7c598ad)
            if clave.endswith("XXXX"):                       # simulada: de otra cuenta
                return 409, {"error": "de_otra_cuenta"}
            return 200, {"licencia": clave[:3] + "••••-" + clave[-4:]}
        if a == "portal":
            return 200, {"url": "https://billing.stripe.test/p/simulado"}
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


    def _founder_lics(self, uid: str) -> list:
        """El founder vivo de la cuenta (licencia.founder_mio, 011) en su licencia personal, sin precio (IDENTITY)."""
        out = []
        for inv in self.founders.values():
            if inv["cuenta"] == uid and inv["estado"] == "aceptada":
                out.append({"licencia": FOUNDER_LIC, "producto": "PHOOTFLOW", "origen": "web", "estado": "activa",
                            "clave_fin": "F0UND", "caduca": None, "equipos_max": 2, "equipos_usados": 0,
                            "contrataciones": [], "prueba_hasta": None, "suscripcion": None, "pago": None,
                            "founder": {"licencia": FOUNDER_LIC, "hasta": inv["hasta"], "nombres": inv["nombres"],
                                        "opciones": [], "desde": inv["desde"]}})
        return out

    def _mis_licencias(self, uid: str) -> list:
        """La licencia personal con su cesta: `familias` en la contratación (013) y `pago` (resumen_cuenta)."""
        c = self.compras.get(uid)
        if not c:
            return []
        fams = c["familias"]
        cod = "-".join(["PF"] + [f[3:] for f in fams]) if len(fams) > 1 else fams[0]
        queda = [f for f in fams if f not in c["quitar"]]
        prog = None if not c["quitar"] else {
            "familias": queda, "precio_cent": presupuesto(queda, [], c["periodo"], True)["total_cent"],
            "periodo": c["periodo"], "desde": FIN_PERIODO}
        return [{"licencia": "6f1c2b9e-0000-4000-8000-000000000003", "producto": "PHOOTFLOW", "origen": "web",
                 "estado": "activa", "clave_fin": "M4R9T", "caduca": None, "equipos_max": 2, "equipos_usados": 1,
                 "contrataciones": [{
                     "producto": cod, "nombre": "PHOOTFLOW " + " + ".join(NOMBRES[f].upper() for f in fams),
                     "estado": "activa", "fin_periodo": FIN_PERIODO, "gracia_hasta": None, "cancelar_al_final": False,
                     "origen": "stripe", "periodo": c["periodo"],
                     "familias": [{"producto": f, "nombre": NOMBRES[f], "modulos": MODULOS[f]} for f in fams]}],
                 "prueba_hasta": None, "suscripcion": "sub_simulada",
                 "cambio_programado": None if not prog else {"producto": " + ".join(NOMBRES[f] for f in queda),
                                                             "periodo": c["periodo"], "desde": FIN_PERIODO},
                 "founder": None,
                 "pago": {"precio_cent": presupuesto(fams, [], c["periodo"], True)["total_cent"], "moneda": "EUR",
                          "periodo": c["periodo"], "renueva": FIN_PERIODO, "familias": fams, "programado": prog}}]


# ---- tarifa simulada: los números de la 012 y la misma cuenta que licencia.presupuesto (pruebas en test_cuenta_web_tienda)
NOMBRES = {"PF-PHO": "Photography", "PF-CRV": "Creative", "PF-FSH": "Fashion", "PF-3D": "3D Design",
           "PF-ALL": "Completo"}
MODULOS = {"PF-PHO": ["Events", "Studio", "Edits"], "PF-CRV": ["Graphics", "Vector", "Flow"],
           "PF-FSH": ["Fashion", "Graphics", "Vector"], "PF-3D": ["Vector", "Forms", "Sculpt", "Render"]}
FIN_PERIODO = "2027-01-23T10:00:00Z"
FOUNDER_LIC = "6f1c2b9e-0000-4000-8000-0000000000f0"


def _oferta(producto, papel, nombre, resumen, modulos, incluye, estado, sobre):
    return {"producto": producto, "papel": papel, "nombre": nombre, "resumen": resumen, "modulos": modulos,
            "incluye": incluye, "estado": estado, "sobre": sobre}


TARIFA = {
    "version": 1, "moneda": "EUR", "iva_incluido": True, "familia_cent": 1295, "espacio_cent": 495,
    "descuentos": {"2": 10, "3": 30}, "completo_cent": 4300, "meses_anual": 10, "prueba_dias": 30, "pcs": 2,
    "equipo_min": 2,
    "oferta": [
        _oferta("PF-PHO", "familia", "Photography", "Sesiones, revelado y retoque. Incluye el espacio Retrato.",
                MODULOS["PF-PHO"], ["WS-PORTRAIT"], "venta", []),
        _oferta("PF-CRV", "familia", "Creative", "Carteles, logotipos, álbumes y catálogos.", MODULOS["PF-CRV"], [],
                "venta", []),
        _oferta("PF-FSH", "familia", "Fashion", "Diseño de prendas y su ficha técnica.", MODULOS["PF-FSH"], [],
                "venta", []),
        _oferta("PF-3D", "familia", "3D Design", "Piezas, figuras y escenas en 3D.", MODULOS["PF-3D"], [],
                "proximamente", []),
        _oferta("PF-ALL", "completo", "Completo", "Todas las familias y todos los espacios.", [], [], "proximamente",
                []),
        *[_oferta(p, "espacio", n, "", [], [], "proximamente", s) for p, n, s in (
            ("WS-LIVE", "En directo", ["PF-PHO"]), ("WS-CELEBRATION", "Celebraciones", ["PF-PHO"]),
            ("WS-NIGHTLIFE", "Noche", ["PF-PHO"]), ("WS-SPORTS", "Deporte", ["PF-PHO"]),
            ("WS-PRODUCT", "Producto", ["PF-PHO"]), ("WS-REAL-ESTATE", "Inmobiliaria", ["PF-PHO"]),
            ("WS-TATTOO", "Tatuaje", ["PF-CRV"]), ("WS-SIGNAGE", "Rotulación", ["PF-CRV"]),
            ("WS-DTF", "DTF", ["PF-CRV", "PF-FSH"]), ("WS-BRAND", "Marca", ["PF-CRV"]),
            ("WS-JEWELRY", "Joyería", ["PF-3D"]))],
    ]}


def presupuesto(familias, espacios, periodo, venta=True) -> dict:
    """Lo mismo que licencia.presupuesto (012), para el servidor simulado. Errores como ValueError(código)."""
    t, of = TARIFA, {o["producto"]: o for o in TARIFA["oferta"]}
    if periodo not in ("mensual", "anual") or not isinstance(familias, list) or not familias \
            or not isinstance(espacios, list) or len(set(familias)) != len(familias) or len(set(espacios)) != len(espacios):
        raise ValueError("peticion")
    if any(of.get(f, {}).get("papel") not in ("familia", "completo") for f in familias) \
            or any(of.get(e, {}).get("papel") != "espacio" for e in espacios):
        raise ValueError("no_existe")
    if venta and any(of[x]["estado"] != "venta" for x in familias + espacios):
        raise ValueError("proximamente")
    orden = [o["producto"] for o in t["oferta"]]
    completo = "PF-ALL" in familias
    fams = sorted((f for f in familias if of[f]["papel"] == "familia"), key=orden.index)
    n_total = sum(1 for o in t["oferta"] if o["papel"] == "familia")
    supera = False
    if not completo:
        if any(not set(of[e]["sobre"]) & set(fams) for e in espacios):
            raise ValueError("sin_familia")
        completo = len(fams) >= n_total
    suma = pct = fam = mensual = 0
    if not completo:
        pct = t["descuentos"].get(str(max(int(k) for k in t["descuentos"] if int(k) <= len(fams))), 0) \
            if any(int(k) <= len(fams) for k in t["descuentos"]) else 0
        suma = len(fams) * t["familia_cent"]
        fam = (suma * (100 - pct) + 50) // 100
        mensual = fam + len(espacios) * t["espacio_cent"]
        if mensual > t["completo_cent"]:
            supera = completo = True
    if completo:
        if venta and of["PF-ALL"]["estado"] != "venta":
            raise ValueError("pasa_de_completo")
        mensual = suma = fam = t["completo_cent"]
        pct, fams, espacios = 0, ["PF-ALL"], []
        lineas = [{"producto": "PF-ALL", "nombre": "Completo", "cent": t["completo_cent"]}]
    else:
        lineas = [{"producto": f, "nombre": of[f]["nombre"], "cent": t["familia_cent"]} for f in fams] + \
                 [{"producto": e, "nombre": of[e]["nombre"], "cent": t["espacio_cent"]}
                  for e in sorted(espacios, key=orden.index)]
    meses = t["meses_anual"] if periodo == "anual" else 1
    return {"tarifa": t["version"], "moneda": t["moneda"], "iva_incluido": True, "periodo": periodo,
            "familias": fams, "espacios": sorted(espacios, key=orden.index), "lineas": lineas,
            "familias_cent": suma, "descuento_pct": pct, "descuento_cent": suma - fam,
            "espacios_cent": mensual - fam, "mensual_cent": mensual, "meses": meses, "total_cent": mensual * meses,
            "completo": completo, "supera_completo": supera}


def _ahora() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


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
