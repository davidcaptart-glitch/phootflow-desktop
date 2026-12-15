"""Administración comercial de PhootFlow (solo para David; no va en el paquete de la app).

Catálogo (productos principales y Specialized Workspaces), composiciones versionadas, compatibilidades, planes,
contrataciones de cada licencia, concesiones sueltas, derechos efectivos e historial. Usa el mismo acceso a
Supabase que admin_licencias.py y la misma lógica de derechos que la app y la Edge Function (derechos.py).
Ver docs/modelo_comercial.md.

Reglas que se aplican aquí:
- Cambiar lo que incluye un producto crea una **versión nueva**; los clientes conservan la suya hasta que se les
  pasa con `migrar_clientes`. Pasarles a una versión que quita derechos exige `forzar=True`.
- Un precio no se cambia: se crea otro plan y se desactiva el anterior (las contrataciones apuntan a su plan).
- Un workspace solo se contrata sobre un producto compatible vigente y nunca si ya lo incluye otro producto
  (salvo `forzar=True`, que queda en el historial).
- Todo cambio deja una fila en `historial`. No es transaccional (varias peticiones REST): con un solo
  administrador basta; si falla a medias, el historial dice qué se hizo.
"""
from __future__ import annotations

import datetime as dt
import getpass
import urllib.parse

import derechos as D

UTC = dt.timezone.utc
PERIODOS = ("mensual", "anual", "perpetuo")
CATEGORIAS = (D.PRINCIPAL, D.WORKSPACE, D.SERVICIO)


class ErrorComercial(Exception):
    pass


def ahora_iso() -> str:
    return dt.datetime.now(UTC).isoformat()


def iso_a_epoch(s) -> float | None:
    if not s:
        return None
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def epoch_a_iso(t) -> str | None:
    return None if t is None else dt.datetime.fromtimestamp(float(t), UTC).isoformat()


def _q(v: str) -> str:
    return urllib.parse.quote(str(v), safe="")


class Comercial:
    """Operaciones sobre las tablas de la migración 003. `admin` es un admin_licencias.Admin."""

    def __init__(self, admin, quien: str | None = None):
        self.adm = admin
        try:
            self.quien = quien or getpass.getuser()
        except Exception:
            self.quien = "admin"

    def _req(self, method, path, body=None):
        return self.adm._req(method, path, body)

    def disponible(self) -> bool:
        """¿Está aplicada la migración 003? (sin ella, la administración comercial no se muestra)"""
        try:
            self._req("GET", "productos?select=codigo&limit=1")
            return True
        except SystemExit:
            return False

    def _log(self, licencia_id, accion: str, antes=None, despues=None):
        self._req("POST", "historial", {"licencia_id": licencia_id, "quien": self.quien, "accion": accion,
                                        "antes": antes, "despues": despues})

    # ------------------------------------------------------------------ catálogo
    def derechos(self) -> list[dict]:
        return self._req("GET", "derechos?select=*&order=tipo,codigo")

    def catalogo(self) -> dict:
        """Con la forma que usa derechos.resolve (composiciones por id real)."""
        prods = self._req("GET", "productos?select=*&order=orden,codigo")
        comps = self._req("GET", "composiciones?select=*&order=producto,version")
        compat = self._req("GET", "workspace_compatibles?select=*")
        cat = {"productos": {p["codigo"]: p for p in prods},
               "composiciones": {c["id"]: c for c in comps}, "compatibles": {}}
        for r in compat:
            cat["compatibles"].setdefault(r["workspace"], []).append(r["producto"])
        return cat

    def guardar_producto(self, codigo: str, **datos) -> dict:
        """Crea o cambia un producto o workspace. `categoria` no cambia una vez creado."""
        codigo = codigo.strip().upper()
        existe = self._req("GET", f"productos?select=*&codigo=eq.{_q(codigo)}")
        permitidos = {"nombre", "descripcion", "vendible", "activo", "orden", "requiere", "stripe_product"}
        if existe:
            cambios = {k: v for k, v in datos.items() if k in permitidos}
            if "categoria" in datos and datos["categoria"] != existe[0]["categoria"]:
                raise ErrorComercial("La categoría de un producto no se cambia: crea otro.")
            r = self._req("PATCH", f"productos?codigo=eq.{_q(codigo)}", cambios)[0]
            self._log(None, "producto", existe[0], r)
            return r
        if datos.get("categoria") not in CATEGORIAS:
            raise ErrorComercial("Elige la categoría: principal, workspace o servicio.")
        if not datos.get("nombre"):
            raise ErrorComercial("Falta el nombre.")
        fila = {"codigo": codigo, "categoria": datos["categoria"],
                **{k: v for k, v in datos.items() if k in permitidos}}
        r = self._req("POST", "productos", fila)[0]
        self._log(None, "producto", None, r)
        return r

    def nueva_composicion(self, producto: str, codigos: list[str], nota: str = "") -> dict:
        """Lo que incluye `producto` desde ahora para las ventas nuevas (versión siguiente)."""
        conocidos = {d["codigo"] for d in self.derechos()}
        codigos = list(dict.fromkeys(codigos))
        falta = [c for c in codigos if c not in conocidos]
        if falta:
            raise ErrorComercial("Derechos desconocidos: " + ", ".join(falta))
        if not codigos:
            raise ErrorComercial("Un producto tiene que conceder algo.")
        previas = self._req("GET", f"composiciones?select=*&producto=eq.{_q(producto)}&order=version.desc&limit=1")
        if previas and list(previas[0]["derechos"]) == codigos:
            raise ErrorComercial("No cambia nada respecto a la versión actual.")
        version = (previas[0]["version"] + 1) if previas else 1
        r = self._req("POST", "composiciones", {"producto": producto, "version": version, "derechos": codigos,
                                                "nota": nota})[0]
        self._log(None, "composicion", previas[0] if previas else None, r)
        return r

    def migrar_clientes(self, producto: str, forzar: bool = False) -> int:
        """Pasa las contrataciones no terminadas de `producto` a su versión actual. Devuelve cuántas."""
        cat = self.catalogo()
        nueva = D.current_composition(cat, producto)
        filas = self._req("GET", f"contrataciones?select=*&producto=eq.{_q(producto)}"
                                 f"&composicion_id=neq.{nueva['id']}&estado=neq.terminada")
        n = 0
        for c in filas:
            vieja = cat["composiciones"][c["composicion_id"]]
            quita = set(vieja["derechos"]) - set(nueva["derechos"])
            if quita and not forzar:
                raise ErrorComercial(f"La versión {nueva['version']} quita {', '.join(sorted(quita))}: "
                                     "pasar a los clientes les quitaría derechos. Hazlo con «forzar» si es lo "
                                     "acordado.")
            self._req("PATCH", f"contrataciones?id=eq.{c['id']}",
                      {"composicion_id": nueva["id"], "cambiada": ahora_iso()})
            self._log(c["licencia_id"], "migrar_version",
                      {"contratacion": c["id"], "version": vieja["version"]},
                      {"contratacion": c["id"], "version": nueva["version"]})
            n += 1
        return n

    def compatible(self, workspace: str, producto: str, si: bool = True):
        if si:
            self._req("POST", "workspace_compatibles", {"workspace": workspace, "producto": producto})
        else:
            self._req("DELETE", f"workspace_compatibles?workspace=eq.{_q(workspace)}&producto=eq.{_q(producto)}")
        self._log(None, "compatibilidad", None, {"workspace": workspace, "producto": producto, "si": si})

    # ------------------------------------------------------------------ planes
    def planes(self) -> list[dict]:
        return self._req("GET", "planes?select=*&order=producto,periodo,creado")

    def crear_plan(self, producto: str, periodo: str, precio_cent: int, moneda: str = "EUR", nombre: str = "",
                   stripe_price: str | None = None) -> dict:
        if periodo not in PERIODOS:
            raise ErrorComercial("Periodo: mensual, anual o perpetuo.")
        if int(precio_cent) < 0:
            raise ErrorComercial("El precio no puede ser negativo.")
        r = self._req("POST", "planes", {"producto": producto, "periodo": periodo, "precio_cent": int(precio_cent),
                                         "moneda": moneda.upper(), "nombre": nombre,
                                         "stripe_price": stripe_price or None})[0]
        self._log(None, "plan", None, r)
        return r

    def cambiar_plan(self, plan: dict, **cambios) -> dict:
        """Solo nombre, activo y stripe_price: el precio y el periodo de un plan ya vendido no cambian."""
        prohibido = set(cambios) & {"precio_cent", "periodo", "moneda", "producto"}
        if prohibido:
            raise ErrorComercial("El precio de un plan no se cambia: crea un plan nuevo y desactiva este.")
        r = self._req("PATCH", f"planes?id=eq.{plan['id']}", cambios)[0]
        self._log(None, "plan", plan, r)
        return r

    # ------------------------------------------------------------------ contrataciones
    def contrataciones(self, lic: dict) -> list[dict]:
        return self._req("GET", f"contrataciones?select=*&licencia_id=eq.{lic['id']}&order=creada")

    def concesiones(self, lic: dict) -> list[dict]:
        return self._req("GET", f"concesiones?select=*&licencia_id=eq.{lic['id']}&order=creada")

    def historial(self, lic: dict | None = None, limite: int = 200) -> list[dict]:
        f = f"&licencia_id=eq.{lic['id']}" if lic else "&licencia_id=is.null"
        return self._req("GET", f"historial?select=*{f}&order=cuando.desc&limit={int(limite)}")

    def efectivos(self, lic: dict, catalogo: dict | None = None, ahora: float | None = None,
                  contrataciones: list | None = None, concesiones: list | None = None) -> dict:
        """Lo mismo que calcula la Edge Function para el token."""
        cat = catalogo or self.catalogo()
        cs = self.contrataciones(lic) if contrataciones is None else contrataciones
        ks = self.concesiones(lic) if concesiones is None else concesiones
        conv = [{**c, "inicio": iso_a_epoch(c.get("inicio")), "fin_periodo": iso_a_epoch(c.get("fin_periodo")),
                 "gracia_hasta": iso_a_epoch(c.get("gracia_hasta"))} for c in cs]
        convk = [{**k, "desde": iso_a_epoch(k.get("desde")), "hasta": iso_a_epoch(k.get("hasta"))} for k in ks]
        t = dt.datetime.now(UTC).timestamp() if ahora is None else ahora
        return D.resolve(lic, conv, convk, cat, t)

    def contratar(self, lic: dict, producto: str, plan_id: str | None = None, fin_periodo: str | None = None,
                  inicio: str | None = None, origen: str = "manual", motivo: str = "", forzar: bool = False,
                  ref_proveedor: str | None = None) -> tuple[dict, list[str]]:
        """Añade un producto o workspace a la licencia con la composición actual. Devuelve (contratación, avisos)."""
        cat = self.catalogo()
        info = cat["productos"].get(producto)
        if not info or not info.get("activo", True):
            raise ErrorComercial(f"{producto} no está en el catálogo o está retirado.")
        comp = D.current_composition(cat, producto)
        antes = self.efectivos(lic, cat)
        avisos = []
        if info["categoria"] == D.WORKSPACE:
            compat = set(cat["compatibles"].get(producto, []))
            vigentes = set(antes["productos"])
            if set(comp["derechos"]) <= set(antes["derechos"]):
                msg = f"{info['nombre']} ya lo incluye otro producto de esta licencia: sería cobrarlo dos veces."
                if not forzar:
                    raise ErrorComercial(msg)
                avisos.append(msg)
            if not compat & vigentes:
                msg = (f"{info['nombre']} solo se puede añadir a " + (", ".join(sorted(compat)) or "ningún producto")
                       + ": sin uno vigente quedaría sin efecto.")
                if not forzar:
                    raise ErrorComercial(msg)
                avisos.append(msg)
        fila = {"licencia_id": lic["id"], "producto": producto, "composicion_id": comp["id"], "plan_id": plan_id,
                "estado": "activa", "fin_periodo": fin_periodo, "origen": origen, "motivo": motivo,
                "ref_proveedor": ref_proveedor}
        if inicio:
            fila["inicio"] = inicio
        c = self._req("POST", "contrataciones", fila)[0]
        self._log(lic["id"], "contratar", None, {**c, "forzar": forzar} if forzar else c)
        despues = self.efectivos(lic, cat)
        for rid in despues["redundantes"]:
            if rid not in antes["redundantes"]:
                prod = next((x["producto"] for x in self.contrataciones(lic) if x["id"] == rid), rid)
                avisos.append(f"{prod} ya no aporta nada que no den los demás: puedes retirarlo.")
        if despues["sugerir_complete"]:
            avisos.append("Con esto ya tiene todos los entornos: ofrécele PHOOTFLOW COMPLETE.")
        return c, avisos

    def cambiar_contratacion(self, c: dict, **cambios) -> dict:
        ok = {"estado", "fin_periodo", "gracia_hasta", "cancelar_al_final", "plan_id", "motivo", "inicio"}
        malos = set(cambios) - ok
        if malos:
            raise ErrorComercial("No se puede cambiar: " + ", ".join(sorted(malos)))
        if cambios.get("estado") == "impagada" and not (cambios.get("gracia_hasta") or c.get("gracia_hasta")):
            raise ErrorComercial("Una contratación impagada necesita la fecha de fin de la gracia.")
        cambios["cambiada"] = ahora_iso()
        r = self._req("PATCH", f"contrataciones?id=eq.{c['id']}", cambios)[0]
        self._log(c["licencia_id"], "cambiar", c, r)
        return r

    def retirar(self, c: dict, al_final: bool = True) -> dict:
        """Al final del periodo pagado (si lo tiene) o ya. Una sin fin se termina ya."""
        if al_final and c.get("fin_periodo"):
            return self.cambiar_contratacion(c, cancelar_al_final=True)
        return self.cambiar_contratacion(c, estado="terminada", fin_periodo=ahora_iso())

    def pasar_a_complete(self, lic: dict, plan_id: str | None = None, fin_periodo: str | None = None,
                         motivo: str = "cambio a COMPLETE") -> tuple[dict, list[dict]]:
        """Contrata PF-ALL y retira lo que COMPLETE ya cubre (los workspaces premium que no incluye, no)."""
        cat = self.catalogo()
        actuales = [c for c in self.contrataciones(lic) if c["estado"] != "terminada"]
        nueva, _ = self.contratar(lic, "PF-ALL", plan_id=plan_id, fin_periodo=fin_periodo, motivo=motivo)
        cubre = set(D.current_composition(cat, "PF-ALL")["derechos"])
        retiradas = []
        for c in actuales:
            if c["producto"] == "PF-ALL":
                continue
            if set(cat["composiciones"][c["composicion_id"]]["derechos"]) <= cubre:
                retiradas.append(self.retirar(c, al_final=True))
        return nueva, retiradas

    def conceder(self, lic: dict, derecho: str, motivo: str, hasta: str | None = None,
                 desde: str | None = None) -> dict:
        if not motivo.strip():
            raise ErrorComercial("Explica el motivo (heredado, cortesía, prueba…): queda en el historial.")
        fila = {"licencia_id": lic["id"], "derecho": derecho, "motivo": motivo.strip(), "hasta": hasta}
        if desde:
            fila["desde"] = desde
        k = self._req("POST", "concesiones", fila)[0]
        self._log(lic["id"], "conceder", None, k)
        return k

    def quitar_concesion(self, k: dict) -> dict:
        r = self._req("PATCH", f"concesiones?id=eq.{k['id']}", {"hasta": ahora_iso()})[0]
        self._log(k["licencia_id"], "quitar_concesion", k, r)
        return r


# ------------------------------------------------------------------ textos
ENT_TXT = {D.env_grant(e): e.upper() for e in D.ENVIRONMENTS}


def workspaces_al_alta(cat: dict, principales) -> dict:
    """Para el alta: cómo queda cada workspace activo con los productos principales marcados.

    {codigo: "incluido" (ya lo da uno marcado: no se contrata), "opcional" (se puede añadir) o
    "sin_producto" (ninguno marcado lo admite)}."""
    marcados = [p for p in principales if p in cat["productos"]]
    out = {}
    for c, info in sorted(cat["productos"].items(), key=lambda x: (x[1].get("orden", 0), x[0])):
        if info["categoria"] != D.WORKSPACE or not info.get("activo", True):
            continue
        if any(D.includes(cat, p, c) for p in marcados):
            out[c] = "incluido"
        elif set(cat["compatibles"].get(c, [])) & set(marcados):
            out[c] = "opcional"
        else:
            out[c] = "sin_producto"
    return out


def resumen_derechos(r: dict) -> str:
    """Una línea: entornos, workspaces y funciones efectivos."""
    if not r["derechos"]:
        return "Sin derechos: no puede usar PhootFlow."
    envs = [ENT_TXT[g] for g in D.ENV_GRANTS if g in r["derechos"]]
    otros = [g for g in r["derechos"] if g not in ENT_TXT]
    if not envs:
        return ", ".join(otros)
    return " · ".join(envs) + ("  +  " + ", ".join(otros) if otros else "")
