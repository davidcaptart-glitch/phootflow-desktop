// Edge Function «admin» de LICENSING: el backoffice (docs/licencias_web.md §8), sin pantallas todavía (esperan a las
// láminas). La lógica, sin Deno ni Supabase (se prueba con Node en tests/admin_funcion.test.mjs); el enganche, en
// index.ts.
//
// POST JSON {accion, …} con la sesión de una cuenta PHOOTFLOW **con doble factor** (`aal2` en el JWT; verify_jwt =
// true) y un rol en `admin_roles` (010). Cada acción pide un permiso de `_shared/admin_permisos.json`; las de dinero,
// conceder, roles y ver claves piden además un motivo, y todo lo que cambia algo (y ver una clave) queda en
// `admin_auditoria`. La web nunca lleva la clave de servicio.
// Errores: {error} con 400 peticion / falta_motivo / importe, 401 sin_sesion, 403 doble_factor / sin_permiso /
// cuenta_inactiva, 404 no_existe / no_encontrado, 409 ya_procesado / ya_reabierta / sin_cargo / ultimo_owner / ya_incluido /
// sin_producto_compatible / de_stripe (eso lo manda el proveedor) / precio_usado / precio_no_cuadra / es_admin /
// ya_bloqueada / no_bloqueada / a_ti_mismo, 429 demasiadas,
// 503 proveedor, 500 servidor.
import permisos from "../_shared/admin_permisos.json" with { type: "json" };
import { ErrorProveedor, type Proveedor } from "../_shared/proveedor_stripe.ts";
import { Huerfano, procesar } from "../pagos/logica.ts";
import { type Correo, invitacionFounder } from "../_shared/correo.ts";
import { retiradaAyudada } from "../_shared/correo_dos_pasos.ts";

export type RpcError = { code?: string; message?: string } | null;
export type Rpc = (fn: string, args: Record<string, unknown>) => Promise<{ data: unknown; error: RpcError }>;
export type Claims = { sub?: string; session_id?: string; role?: string; aal?: string;
  amr?: { method?: string; timestamp?: number }[] };

export type Deps = {
  rpc: Rpc;                        // «identidad.<f>» o «licencia.<f>», con la clave de servicio
  proveedor: Proveedor | null;
  hmac: (texto: string) => Promise<string>;
  verificar: (token: string) => Promise<boolean>;   // firma, emisor y caducidad del token de acceso
  correo?: Correo | null;          // null = sin proveedor de correo: la invitación founder devuelve el enlace
  env: { origenes: string[]; web?: string;     // web = https://cuenta.phootflow.com (enlace de la invitación)
    stripePanel?: string };                    // «Abrir en Stripe»: el panel de prueba si la clave no es de las de verdad
};

// Invitación founder (D-272): token de 32 bytes al azar en base64url; en la base, solo su SHA-256 en hex.
export const FOUNDER_DIAS = 14;
export async function tokenFounder(): Promise<{ token: string; huella: string }> {
  const b = crypto.getRandomValues(new Uint8Array(32));
  const token = btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  return { token, huella: await huellaToken(token) };
}
export async function huellaToken(token: string): Promise<string> {
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token)));
  return Array.from(d, (x) => x.toString(16).padStart(2, "0")).join("");
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const MAX_CUERPO = 16 * 1024;
const POR_HORA = 600;
const ROLES = permisos.roles as Record<string, string[]>;
const CON_MOTIVO = new Set(permisos.con_motivo as string[]);

// acción → permiso
const PERMISO: Record<string, string | null> = {
  yo: null, buscar: "clientes.ver", cliente: "clientes.ver", claves: "licencias.clave",
  pagos_pendientes: "pagos.ver", reprocesar: "pagos.reprocesar", devolver: "pagos.devolver",
  prueba_alargar: "licencias.conceder", pruebas: "clientes.ver", prueba_reabrir: "prueba.reabrir", liberar: "licencias.liberar", auditoria: "auditoria.ver", rol_poner: "roles.dar",
  licencia: "clientes.ver", contratar: "contratacion.editar", contratacion: "contratacion.editar",
  conceder: "contratacion.editar", quitar_concesion: "contratacion.editar", planes: "catalogo.ver",
  plan_crear: "catalogo.editar", plan_activo: "catalogo.editar", tarifa: "catalogo.ver",
  tarifa_preparar: "catalogo.editar",
  founder_lista: "founder.ver", founder_ver: "founder.ver", founder_invitar: "founder.invitar",
  founder_reenviar: "founder.invitar", founder_cambiar: "founder.invitar", founder_retirar: "founder.invitar",
  // Usuarios e Historial (D-492, migración 024)
  usuarios: "clientes.ver", usuario: "clientes.ver", historial: "auditoria.ver", sesiones_cerrar: "sesiones.cerrar",
  bloquear: "cuentas.bloquear", desbloquear: "cuentas.bloquear",
  // Pagos (D-492, migración 025)
  pagos: "pagos.ver", pago: "pagos.ver", mas_dias: "pagos.gracia",
  inicio: "inicio.ver",
  // Dos pasos, ayuda a quien se quedó fuera (D-491, migración 027): proponer y aprobar, dos personas distintas
  dos_pasos: "clientes.ver", ayudas: "clientes.ver", ayuda_proponer: "dos_pasos.ayudar",
  ayuda_aprobar: "dos_pasos.aprobar", ayuda_rechazar: "dos_pasos.ayudar",
};
const COMPROBADO = new Set(["factura", "correo", "videollamada", "documento", "otro"]);
// El token del enlace para parar: 32 bytes al azar en hex; en la base, su SHA-256 (la función `cuenta` lo reconoce).
export async function tokenParar(): Promise<{ token: string; huella: string }> {
  const token = Array.from(crypto.getRandomValues(new Uint8Array(32)), (x) => x.toString(16).padStart(2, "0")).join("");
  return { token, huella: await huellaToken("parar|" + token) };
}
const FILTROS_PAGO = new Set(["todos", "al_dia", "impago", "cancelado", "devuelto"]);
const FILTROS = new Set(["todos", "gratuitos", "de_pago", "impago", "founders", "bloqueados"]);
const ESTADO: Record<string, number> = { peticion: 400, falta_gracia: 400, ya_tiene_founder: 409, ya_reabierta: 409, retirada: 409, no_existe: 404, no_encontrado: 404,
  ultimo_owner: 409, cuenta_inactiva: 403, ya_incluido: 409, sin_producto_compatible: 409, de_stripe: 409,
  precio_usado: 409, es_admin: 409, ya_bloqueada: 409, no_bloqueada: 409, falta_motivo: 400,
  no_impagada: 409, sin_factor: 409, ayuda_pendiente: 409, ya_decidida: 409, caducada: 409, misma_persona: 409,
  a_ti_mismo: 409, formato: 400 };

class Fallo extends Error {
  status: number;
  codigo: string;
  constructor(status: number, codigo: string) {
    super(codigo);
    this.status = status;
    this.codigo = codigo;
  }
}

export function permisosDe(rol: string | null): string[] {
  return rol && ROLES[rol] ? [...ROLES[rol]] : [];
}

function cors(origen: string | null, deps: Deps): Record<string, string> {
  const h: Record<string, string> = { "Vary": "Origin" };
  if (origen && deps.env.origenes.includes(origen)) {
    h["Access-Control-Allow-Origin"] = origen;
    h["Access-Control-Allow-Methods"] = "POST, OPTIONS";
    h["Access-Control-Allow-Headers"] = "authorization, content-type, apikey, x-client-info";
    h["Access-Control-Max-Age"] = "600";
  }
  return h;
}

function json(status: number, obj: unknown, headers: Record<string, string>): Response {
  return new Response(JSON.stringify(obj), {
    status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...headers },
  });
}

// El código del móvil vale un rato, no lo que dure la sesión: una sesión abierta (o robada) no basta para entrar.
export const CODIGO_VALE_S = 3600;
function codigoReciente(c: Claims, ahora = Date.now()): boolean {
  if (c.aal !== "aal2" || !Array.isArray(c.amr)) return false;
  const t = Math.max(0, ...c.amr.filter((x) => x?.method === "totp").map((x) => Number(x.timestamp) || 0));
  const hace = ahora / 1000 - t;
  return hace <= CODIGO_VALE_S && hace >= -120;       // -120: relojes de dos servidores
}

function leerClaims(auth: string | null): Claims | null {
  if (!auth || !auth.startsWith("Bearer ")) return null;
  const partes = auth.slice(7).split(".");
  if (partes.length !== 3) return null;
  try {
    const b64 = partes[1].replace(/-/g, "+").replace(/_/g, "/");
    const c = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(b64), (x) => x.charCodeAt(0))));
    return c && typeof c === "object" ? c as Claims : null;
  } catch {
    return null;
  }
}

// ¿Está la 027 (y con ella la 023)? Sin ella, la ficha no pide nada y dice que aún no está activado, en vez de un 500.
const SIN_FUNCION = ["PGRST202", "42883", "PGRST205", "42P01"];
async function hay027(deps: Deps): Promise<boolean> {
  const { error } = await deps.rpc("licencia.admin_ayudas", {});
  if (!error) return true;
  if (SIN_FUNCION.includes(String(error.code))) return false;
  throw new Fallo(500, "servidor");
}

async function llamar(deps: Deps, fn: string, args: Record<string, unknown>): Promise<unknown> {
  const { data, error } = await deps.rpc(fn, args);
  if (error) {
    const codigo = (error.message || "").trim().split("|")[0];
    if (ESTADO[codigo]) throw new Fallo(ESTADO[codigo], codigo);
    if (codigo === "huerfano") throw new Huerfano("huerfano");
    throw new Fallo(500, "servidor");
  }
  return data;
}

const texto = (v: unknown, max: number) => typeof v === "string" && v.length <= max ? v : null;
// Opciones de un founder: ["todo"] o códigos del catálogo (PF-…, WS-…) y módulos sueltos (env:<módulo>, 021), sin repetir.
const opciones = (v: unknown): string[] => {
  if (!Array.isArray(v) || !v.length || v.length > 40) throw new Fallo(400, "peticion");
  const o = [...new Set(v.map((x) => String(x)))];
  if (!o.every((x) => x === "todo" || /^(PF|WS)-[A-Z0-9]+(-[A-Z0-9]+)*$/.test(x) || /^env:[a-z]+$/.test(x))) throw new Fallo(400, "peticion");
  return o;
};
// Ordenadores de un founder (021): undefined = no se toca, null = los de siempre, 1..10.
const equipos = (v: unknown): number | null | undefined => {
  if (v === undefined || v === null) return v;
  if (!Number.isInteger(v) || (v as number) < 1 || (v as number) > 10) throw new Fallo(400, "peticion");
  return v as number;
};
// Fecha ISO o null; cualquier otra cosa es una petición mala.
const fecha = (v: unknown): string | null => {
  if (v == null || v === "") return null;
  const t = texto(v, 40);
  if (!t || isNaN(Date.parse(t))) throw new Fallo(400, "peticion");
  return new Date(t).toISOString();
};
const uuid = (v: unknown) => {
  const t = texto(v, 36);
  if (!t || !UUID.test(t)) throw new Fallo(400, "peticion");
  return t;
};

export async function manejar(req: Request, deps: Deps): Promise<Response> {
  const h = cors(req.headers.get("Origin"), deps);
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: h });
  try {
    if (req.method !== "POST") throw new Fallo(405, "peticion");
    const crudo = await req.text();
    if (crudo.length > MAX_CUERPO) throw new Fallo(413, "peticion");
    let cuerpo: Record<string, unknown>;
    try {
      cuerpo = JSON.parse(crudo || "{}");
    } catch {
      throw new Fallo(400, "peticion");
    }
    if (!cuerpo || typeof cuerpo !== "object" || Array.isArray(cuerpo)) throw new Fallo(400, "peticion");
    const accion = texto(cuerpo.accion, 40);
    if (!accion || !(accion in PERMISO)) throw new Fallo(400, "peticion");

    const c = leerClaims(req.headers.get("Authorization"));
    const uid = c?.sub, sesion = c?.session_id;
    if (!c || c.role !== "authenticated" || !uid || !UUID.test(uid) || !sesion || !UUID.test(sesion)) {
      throw new Fallo(401, "sin_sesion");
    }
    // verify_jwt también deja pasar la clave pública sola en `apikey`: la firma se comprueba aquí
    if (!await deps.verificar(req.headers.get("Authorization")!.slice(7))) throw new Fallo(401, "sin_sesion");
    if (!codigoReciente(c)) throw new Fallo(403, "doble_factor");
    if (!await llamar(deps, "identidad.sesion_valida", { uid, sesion })) throw new Fallo(401, "sin_sesion");
    const rol = await llamar(deps, "licencia.admin_rol", { usuario: uid }) as string | null;
    const mios = permisosDe(rol);
    if (!rol) throw new Fallo(403, "sin_permiso");
    const permiso = PERMISO[accion];
    if (permiso && !mios.includes(permiso)) throw new Fallo(403, "sin_permiso");
    const ok = await llamar(deps, "identidad.limite", { clave: "admin:" + await deps.hmac(uid), segundos: 3600,
      maximo: POR_HORA });
    if (ok !== true) throw new Fallo(429, "demasiadas");
    const motivo = (texto(cuerpo.motivo, 500) ?? "").trim();
    if (permiso && CON_MOTIVO.has(permiso) && motivo.length < 5) throw new Fallo(400, "falta_motivo");
    const quien = "admin:" + uid;
    const ip = (req.headers.get("x-forwarded-for") || "").split(",")[0].trim();
    const auditar = async (objeto: string, antes: unknown, despues: unknown) =>
      await llamar(deps, "licencia.admin_auditar", { usuario: uid, rol, accion, objeto, antes: antes ?? null,
        despues: despues ?? null, motivo, ip_hash: ip ? await deps.hmac("ip|" + ip) : "" });

    switch (accion) {
      case "yo":
        return json(200, { rol, permisos: mios }, h);
      case "buscar": {
        const t = texto(cuerpo.texto, 100)?.trim() ?? "";
        if (t.length < 3) throw new Fallo(400, "peticion");
        return json(200, { clientes: await llamar(deps, "licencia.admin_buscar", { texto: t }) }, h);
      }
      case "cliente": {
        const ficha = await llamar(deps, "licencia.admin_cliente", { cuenta: uuid(cuerpo.cuenta) }) as
          Record<string, unknown> | null;
        if (!ficha) throw new Fallo(404, "no_existe");
        delete ficha.claves;                       // la clave entera, solo con «claves» (permiso y motivo)
        return json(200, { cliente: ficha }, h);
      }
      case "claves": {
        const cuenta = uuid(cuerpo.cuenta);
        const ficha = await llamar(deps, "licencia.admin_cliente", { cuenta }) as { claves?: unknown } | null;
        if (!ficha) throw new Fallo(404, "no_existe");
        await auditar("cuenta:" + cuenta, null, null);
        return json(200, { claves: ficha.claves }, h);
      }
      case "pagos_pendientes":
        return json(200, await llamar(deps, "licencia.admin_pagos_pendientes", {}), h);
      case "reprocesar": {
        const id = texto(cuerpo.evento, 255);
        if (!id || !/^evt_[A-Za-z0-9_]+$/.test(id)) throw new Fallo(400, "peticion");
        const ev = await llamar(deps, "licencia.admin_evento", { id }) as
          { tipo: string; ref_objeto: string; procesado: string | null; error: string | null } | null;
        if (!ev) throw new Fallo(404, "no_existe");
        if (ev.procesado) throw new Fallo(409, "ya_procesado");
        if (!deps.proveedor) throw new Fallo(503, "proveedor");
        const dp = { rpc: (fn: string, a: Record<string, unknown>) => deps.rpc("licencia." + fn, a),
          proveedor: deps.proveedor, secretos: [] };
        let hecho: string, error: string | null = null;
        try {
          hecho = await procesar(dp, ev.tipo, ev.ref_objeto, id);
        } catch (e) {
          if (!(e instanceof Huerfano)) throw e;
          hecho = "huerfano";
          error = "huerfano";
        }
        await llamar(deps, "licencia.pago_evento_marcar", { id, error });
        await auditar("evento:" + id, { error: ev.error }, { hecho });
        return json(200, { hecho }, h);
      }
      case "devolver": {
        const factura = uuid(cuerpo.factura);
        const f = await llamar(deps, "licencia.admin_factura", { factura }) as
          { cargo: string | null; importe_cent: number; devuelto_cent: number } | null;
        if (!f) throw new Fallo(404, "no_existe");
        if (!f.cargo) throw new Fallo(409, "sin_cargo");
        const queda = f.importe_cent - f.devuelto_cent;
        const importe = cuerpo.importe_cent == null ? queda : Number(cuerpo.importe_cent);
        if (!Number.isInteger(importe) || importe < 1 || importe > queda) throw new Fallo(400, "importe");
        if (!deps.proveedor) throw new Fallo(503, "proveedor");
        // La devolución la apunta el aviso `charge.refunded` de `pagos`; si es total, quita el acceso (§11 n.º 6).
        const r = await deps.proveedor.reembolsar(f.cargo, importe, `devolver-${factura}-${f.devuelto_cent}-${importe}`);
        await auditar("factura:" + factura, { devuelto_cent: f.devuelto_cent }, { importe_cent: importe, ref: r.ref,
          total: importe === queda });
        return json(200, { ref: r.ref, importe_cent: importe, total: importe === queda }, h);
      }
      case "prueba_alargar": {
        const cuenta = uuid(cuerpo.cuenta);
        const dias = Number(cuerpo.dias);
        if (!Number.isInteger(dias)) throw new Fallo(400, "peticion");
        const r = await llamar(deps, "licencia.admin_prueba_alargar", { cuenta, dias, quien }) as
          { antes: string; hasta: string };
        await auditar("cuenta:" + cuenta, { hasta: r.antes }, { hasta: r.hasta });
        return json(200, r, h);
      }
      case "pruebas": {                            // las pruebas de una cuenta o de un PC (014)
        const cuenta = cuerpo.cuenta == null ? null : uuid(cuerpo.cuenta);
        const equipo = cuerpo.equipo == null ? null : uuid(cuerpo.equipo);
        if (!cuenta && !equipo) throw new Fallo(400, "peticion");
        return json(200, { pruebas: await llamar(deps, "licencia.admin_pruebas", { cuenta, equipo }) }, h);
      }
      case "prueba_reabrir": {                     // «Dar otra prueba a este PC…»: la fila se queda, marcada
        const prueba = uuid(cuerpo.prueba);
        const r = await llamar(deps, "licencia.admin_prueba_reabrir", { prueba, motivo, quien });
        await auditar("prueba:" + prueba, null, r);
        return json(200, r, h);
      }
      case "liberar": {
        const equipo = uuid(cuerpo.equipo);
        const cuenta = cuerpo.cuenta == null ? null : uuid(cuerpo.cuenta);   // para la historia de la persona (024)
        const r = await llamar(deps, "licencia.admin_liberar", { equipo, quien }) as Record<string, unknown>;
        await auditar("equipo:" + equipo, cuenta ? { ...r, cuenta } : r, null);
        return json(200, { ok: true }, h);
      }
      case "auditoria": {
        const desde = cuerpo.desde == null ? null : texto(cuerpo.desde, 40);
        if (desde !== null && isNaN(Date.parse(desde))) throw new Fallo(400, "peticion");
        return json(200, { filas: await llamar(deps, "licencia.admin_auditoria_ver", { desde,
          n: Math.min(Math.max(Number(cuerpo.n) || 50, 1), 200) }) }, h);
      }
      case "rol_poner": {
        const usuario = uuid(cuerpo.usuario);
        const nuevo = cuerpo.rol == null ? null : texto(cuerpo.rol, 20);
        if (nuevo !== null && !ROLES[nuevo]) throw new Fallo(400, "peticion");
        const r = await llamar(deps, "licencia.admin_rol_poner", { usuario, rol: nuevo, por: quien }) as
          { antes: string | null; despues: string | null };
        await auditar("usuario:" + usuario, { rol: r.antes }, { rol: r.despues });
        return json(200, r, h);
      }
      case "licencia": {
        const r = await llamar(deps, "licencia.admin_licencia", { licencia: uuid(cuerpo.licencia) });
        if (!r) throw new Fallo(404, "no_existe");
        return json(200, r, h);
      }
      case "contratar": {
        const licencia = uuid(cuerpo.licencia);
        const producto = texto(cuerpo.producto, 40);
        if (!producto || !/^(PF|WS|SV)-[A-Z0-9-]+$/.test(producto)) throw new Fallo(400, "peticion");
        const plan = cuerpo.plan == null ? null : uuid(cuerpo.plan);
        const fin = fecha(cuerpo.fin);
        const r = await llamar(deps, "licencia.admin_contratar", { licencia, producto, plan, fin, motivo, quien });
        await auditar("licencia:" + licencia, null, r);
        return json(200, r, h);
      }
      case "contratacion": {
        const id = uuid(cuerpo.id);
        const c = cuerpo.cambios as Record<string, unknown>;
        if (!c || typeof c !== "object" || Array.isArray(c)) throw new Fallo(400, "peticion");
        const cambios: Record<string, unknown> = {};
        if ("estado" in c) {
          if (!["activa", "impagada", "suspendida", "terminada"].includes(String(c.estado))) throw new Fallo(400, "peticion");
          cambios.estado = c.estado;
        }
        for (const k of ["fin_periodo", "gracia_hasta"]) if (k in c) cambios[k] = fecha(c[k]);
        if ("cancelar_al_final" in c) cambios.cancelar_al_final = c.cancelar_al_final === true;
        if (!Object.keys(cambios).length) throw new Fallo(400, "peticion");
        const r = await llamar(deps, "licencia.admin_contratacion", { id, cambios, quien });
        await auditar("contratacion:" + id, null, r);
        return json(200, r, h);
      }
      case "conceder": {
        const licencia = uuid(cuerpo.licencia);
        const derecho = texto(cuerpo.derecho, 80);
        if (!derecho || !/^[a-z_]+(\.[a-z_]+(-[a-z_]+)*)+$/.test(derecho)) throw new Fallo(400, "peticion");
        const r = await llamar(deps, "licencia.admin_conceder", { licencia, derecho, hasta: fecha(cuerpo.hasta), motivo,
          quien });
        await auditar("licencia:" + licencia, null, r);
        return json(200, r, h);
      }
      case "quitar_concesion": {
        const id = uuid(cuerpo.id);
        const r = await llamar(deps, "licencia.admin_quitar_concesion", { id, quien });
        await auditar("concesion:" + id, null, r);
        return json(200, r, h);
      }
      case "planes":
        return json(200, { planes: await llamar(deps, "licencia.admin_planes", {}) }, h);
      case "plan_crear": {
        const producto = texto(cuerpo.producto, 40);
        const periodo = texto(cuerpo.periodo, 10);
        const precio = Number(cuerpo.precio_cent);
        const moneda = (texto(cuerpo.moneda, 3) ?? "EUR").toUpperCase();
        const price = texto(cuerpo.stripe_price, 255);
        if (!producto || !periodo || !["mensual", "anual"].includes(periodo) || !Number.isInteger(precio) || precio < 0 ||
            !/^[A-Z]{3}$/.test(moneda) || !price || !/^price_[A-Za-z0-9_]+$/.test(price)) {
          throw new Fallo(400, "peticion");
        }
        if (!deps.proveedor) throw new Fallo(503, "proveedor");
        // el importe lo dice Stripe, no quien escribe: si no cuadra, no se guarda
        let p;
        try {
          p = await deps.proveedor.leerPrecio(price);
        } catch (e) {
          if (e instanceof ErrorProveedor && e.status === 404) throw new Fallo(404, "no_existe");
          throw e;
        }
        if (!p.activo || p.importe_cent !== precio || p.moneda !== moneda || p.periodo !== periodo) {
          return json(409, { error: "precio_no_cuadra", stripe: { importe_cent: p.importe_cent, moneda: p.moneda,
            periodo: p.periodo, activo: p.activo } }, h);
        }
        const r = await llamar(deps, "licencia.admin_plan_crear", { producto, nombre: texto(cuerpo.nombre, 80) ?? "",
          periodo, precio_cent: precio, moneda, stripe_price: price, quien });
        await auditar("plan:" + (r as { id: string }).id, null, r);
        return json(200, r, h);
      }
      // ---------------------------------------------------------------- founder (D-272)
      case "founder_lista":
        return json(200, { founders: await llamar(deps, "licencia.founder_lista", {}) }, h);
      case "founder_ver": {
        const r = await llamar(deps, "licencia.founder_ver", { id: uuid(cuerpo.id) });
        if (!r) throw new Fallo(404, "no_existe");
        return json(200, r, h);
      }
      case "founder_invitar":
      case "founder_reenviar": {
        const t = await tokenFounder();
        const caduca = new Date(Date.now() + FOUNDER_DIAS * 86400000).toISOString();
        let inv: { id: string; correo: string; nombres: string[]; hasta: string | null };
        if (accion === "founder_invitar") {
          const correo = texto(cuerpo.correo, 254)?.trim().toLowerCase() ?? "";
          if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(correo)) throw new Fallo(400, "peticion");
          const pcs = equipos(cuerpo.equipos);
          inv = await llamar(deps, "licencia.founder_invitar", { correo, opciones: opciones(cuerpo.opciones),
            hasta: fecha(cuerpo.hasta), nota: texto(cuerpo.nota, 500) ?? "", huella: t.huella, caduca, quien }) as
            typeof inv;
          if (pcs != null) await llamar(deps, "licencia.founder_equipos", { id: inv.id, equipos: pcs, quien });
        } else {
          inv = await llamar(deps, "licencia.founder_reenviar", { id: uuid(cuerpo.id), huella: t.huella, caduca,
            quien }) as typeof inv;
        }
        const enlace = `${deps.env.web ?? ""}/founder?t=${t.token}`;
        let enviado = false;
        let fallo = deps.correo ? "" : "correo_sin_configurar";
        if (deps.correo) {
          try {        // si el correo falla, la invitación ya está hecha: el enlace va a quien invita
            await deps.correo.enviar(invitacionFounder({ para: inv.correo, enlace, nombres: inv.nombres,
              hasta: inv.hasta, caduca }));
            enviado = true;
          } catch (e) {        // solo «correo_fallo 401 clave» y parecidos; de un fallo de red, nada más que eso
            const m = `${e instanceof Error ? e.message : ""} ${(e as { motivo?: string })?.motivo ?? "otro"}`;
            fallo = /^correo_fallo \d{3} [a-z_]+$/.test(m) ? m : "correo_fallo red";
          }
        }
        if (fallo) console.error(fallo);
        await auditar("founder:" + inv.id, null, { correo: inv.correo, opciones: cuerpo.opciones ?? null,
          hasta: inv.hasta, equipos: cuerpo.equipos ?? null, enviado,
          ...(fallo ? { fallo } : {}) });
        // sin correo, el enlace va a quien invita (una vez: en la base solo queda la huella)
        return json(200, { founder: inv, enviado, ...(enviado ? {} : { enlace }) }, h);
      }
      case "founder_cambiar": {
        const id = uuid(cuerpo.id);
        const pcs = equipos(cuerpo.equipos);
        const sinFin = cuerpo.hasta === null;
        const r = await llamar(deps, "licencia.founder_cambiar", { id,
          opciones: cuerpo.opciones === undefined ? null : opciones(cuerpo.opciones),
          hasta: sinFin ? null : fecha(cuerpo.hasta), nota: cuerpo.nota === undefined ? null : texto(cuerpo.nota, 500),
          sin_fin: sinFin, quien });
        if (pcs !== undefined) await llamar(deps, "licencia.founder_equipos", { id, equipos: pcs, quien });
        await auditar("founder:" + id, null, pcs === undefined ? r : { ...(r as object), equipos: pcs });
        return json(200, r, h);
      }
      case "founder_retirar": {
        const id = uuid(cuerpo.id);
        const r = await llamar(deps, "licencia.founder_retirar", { id, quien });
        await auditar("founder:" + id, null, r);
        return json(200, r, h);
      }
      // ---------------------------------------------------------------- tarifa (D-274, 012 y 013)
      case "tarifa":
        return json(200, { tarifa: await llamar(deps, "licencia.tarifa", {}),
          necesarios: await llamar(deps, "licencia.tarifa_necesarios", {}) }, h);
      case "tarifa_preparar": {
        // Crea en Stripe lo que falta para vender la tarifa activa: un producto por cesta y un precio por periodo con
        // el importe del servidor (IVA incluido), y su plan. Lo que ya está no se toca; repetir no duplica (claves).
        if (!deps.proveedor) throw new Fallo(503, "proveedor");
        const falta = (await llamar(deps, "licencia.tarifa_necesarios", {}) as { producto: string; familias: string[];
          periodo: "mensual" | "anual"; precio_cent: number; moneda: string; nombre: string; plan: string | null }[])
          .filter((x) => !x.plan);
        const hechos = [];
        for (const x of falta) {
          const c = await llamar(deps, "licencia.cesta_asegurar", { familias: x.familias }) as { producto: string;
            nombre: string; stripe_product: string | null };
          let prod = c.stripe_product;
          if (!prod) {
            prod = await deps.proveedor.crearProducto(c.nombre, c.producto, `producto-${c.producto}`);
            await llamar(deps, "licencia.producto_stripe", { producto: c.producto, ref: prod });
          }
          const price = await deps.proveedor.crearPrecio({ producto: prod, importe_cent: x.precio_cent,
            moneda: x.moneda, periodo: x.periodo, codigo: c.producto,
            clave: `precio-${c.producto}-${x.periodo}-${x.precio_cent}` });
          const r = await llamar(deps, "licencia.admin_plan_crear", { producto: c.producto, nombre: x.nombre,
            periodo: x.periodo, precio_cent: x.precio_cent, moneda: x.moneda, stripe_price: price, quien });
          await auditar("plan:" + (r as { id: string }).id, null, r);
          hechos.push(r);
        }
        return json(200, { creados: hechos }, h);
      }
      case "plan_activo": {
        const plan = uuid(cuerpo.plan);
        const r = await llamar(deps, "licencia.admin_plan_activo", { plan, activo: cuerpo.activo === true, quien });
        await auditar("plan:" + plan, null, r);
        return json(200, r, h);
      }
      case "usuarios": {                         // la lista entera, con filtros (sin escribir nada)
        const t = cuerpo.texto == null ? null : (texto(cuerpo.texto, 100)?.trim() ?? null);
        if (cuerpo.texto != null && t === null) throw new Fallo(400, "peticion");
        if (t && t.length < 2) throw new Fallo(400, "peticion");
        const filtro = cuerpo.filtro == null ? "todos" : String(cuerpo.filtro);
        if (!FILTROS.has(filtro)) throw new Fallo(400, "peticion");
        const pagina = cuerpo.pagina == null ? 0 : Number(cuerpo.pagina);
        if (!Number.isInteger(pagina) || pagina < 0 || pagina > 10000) throw new Fallo(400, "peticion");
        return json(200, await llamar(deps, "licencia.admin_usuarios", { texto: t || null, filtro, pagina,
          n: Math.min(Math.max(Number(cuerpo.n) || 50, 1), 100) }), h);
      }
      case "usuario": {
        const ficha = await llamar(deps, "licencia.admin_usuario", { cuenta: uuid(cuerpo.cuenta) }) as
          Record<string, unknown> | null;
        if (!ficha) throw new Fallo(404, "no_existe");
        delete ficha.claves;
        // quién ha hecho qué con esta persona, si se puede ver lo auditado
        ficha.historial = mios.includes("auditoria.ver")
          ? await llamar(deps, "licencia.admin_historial", { desde: null, n: 20, cuenta: ficha.cuenta, quien: null,
            accion: null })
          : null;
        return json(200, { usuario: ficha }, h);
      }
      case "historial": {
        const desde = cuerpo.desde == null ? null : fecha(cuerpo.desde);
        const cuenta = cuerpo.cuenta == null ? null : uuid(cuerpo.cuenta);
        const de = cuerpo.quien == null ? null : uuid(cuerpo.quien);
        const acc = cuerpo.que == null ? null : texto(cuerpo.que, 40);
        if (cuerpo.que != null && (!acc || !(acc in PERMISO))) throw new Fallo(400, "peticion");
        return json(200, { filas: await llamar(deps, "licencia.admin_historial", { desde, cuenta, quien: de,
          accion: acc, n: Math.min(Math.max(Number(cuerpo.n) || 50, 1), 200) }) }, h);
      }
      case "sesiones_cerrar": {
        const cuenta = uuid(cuerpo.cuenta);
        const n = await llamar(deps, "licencia.admin_cerrar_sesiones", { cuenta });
        await auditar("cuenta:" + cuenta, null, { sesiones: n });
        return json(200, { cerradas: n }, h);
      }
      case "bloquear":
      case "desbloquear": {
        const cuenta = uuid(cuerpo.cuenta);
        if (cuenta === uid) throw new Fallo(409, "a_ti_mismo");
        const r = accion === "bloquear"
          ? await llamar(deps, "licencia.admin_bloquear", { cuenta, motivo })
          : await llamar(deps, "licencia.admin_desbloquear", { cuenta }) as { antes: string; despues: string };
        const rr = r as { antes: string; despues: string };
        await auditar("cuenta:" + cuenta, { estado: rr.antes }, { estado: rr.despues });
        return json(200, rr, h);
      }
      case "dos_pasos": {
        const cuenta = uuid(cuerpo.cuenta);
        if (!await hay027(deps)) return json(200, { disponible: false }, h);   // sin la 027: «todavía no está activado»
        const r = await llamar(deps, "licencia.admin_dos_pasos", { cuenta });
        if (!r) throw new Fallo(404, "no_existe");
        return json(200, r, h);
      }
      case "ayudas":
        if (!await hay027(deps)) return json(200, { filas: [], disponible: false }, h);
        return json(200, { filas: await llamar(deps, "licencia.admin_ayudas", {}) }, h);
      case "ayuda_proponer": {
        const cuenta = uuid(cuerpo.cuenta);
        const comprobado = texto(cuerpo.comprobado, 20) ?? "";
        const horas = cuerpo.espera_horas === undefined ? 24 : cuerpo.espera_horas as number;   // un número, no "24"
        if (!COMPROBADO.has(comprobado) || typeof horas !== "number" || !Number.isInteger(horas) || horas < 24 || horas > 72) {
          throw new Fallo(400, "peticion");
        }
        const r = await llamar(deps, "licencia.admin_ayuda_proponer", { cuenta, quien: uid, motivo, comprobado,
          espera_horas: horas });
        await auditar("cuenta:" + cuenta, null, { ayuda: (r as { id: number }).id, comprobado, espera_horas: horas });
        return json(200, r, h);
      }
      case "ayuda_aprobar": {
        const ayuda = cuerpo.ayuda as number;
        if (typeof ayuda !== "number" || !Number.isSafeInteger(ayuda) || ayuda <= 0) throw new Fallo(400, "peticion");
        if (!deps.correo || !deps.env.web) throw new Fallo(503, "sin_correo");   // sin el aviso, no hay retirada
        const { token, huella } = await tokenParar();
        const r = await llamar(deps, "licencia.admin_ayuda_aprobar", { ayuda, quien: uid, huella_parar: huella }) as
          { id: number; cuenta: string; efectiva: string; correo: string | null };
        try {
          if (!r.correo) throw new Error("sin correo");
          await deps.correo.enviar(retiradaAyudada(r.correo, String(r.efectiva), deps.env.web.replace(/\/+$/, "") +
            "/parar-retirada#t=" + token));
        } catch (e) {
          await llamar(deps, "licencia.admin_ayuda_anular", { ayuda });
          await auditar("cuenta:" + r.cuenta, { ayuda }, { anulada: "sin_correo" });
          console.error("ayuda " + (e instanceof Error ? e.message.slice(0, 80) : "correo"));
          throw new Fallo(503, "sin_correo");
        }
        await auditar("cuenta:" + r.cuenta, { ayuda }, { efectiva: r.efectiva });
        return json(200, { id: r.id, cuenta: r.cuenta, efectiva: r.efectiva }, h);
      }
      case "ayuda_rechazar": {
        const ayuda = cuerpo.ayuda as number;
        if (typeof ayuda !== "number" || !Number.isSafeInteger(ayuda) || ayuda <= 0) throw new Fallo(400, "peticion");
        const r = await llamar(deps, "licencia.admin_ayuda_rechazar", { ayuda, quien: uid }) as { cuenta: string };
        await auditar("cuenta:" + r.cuenta, { ayuda }, { rechazada: true });
        return json(200, r, h);
      }
      case "inicio": {
        // una sola consulta; cada parte sale solo si el papel la puede ver
        const t = await llamar(deps, "licencia.admin_inicio", {}) as Record<string, any>;
        const ve = (x: string) => mios.includes(x);
        const asi = t.asi_va ?? {};
        return json(200, {
          pagos: ve("pagos.ver") ? { impagos: t.impagos, disputas: t.disputas, avisos_atascados: t.avisos_atascados,
            avisos_stripe: t.avisos_stripe, al_dia: asi.al_dia, impago: asi.impago, se_van: asi.se_van } : null,
          cuentas: ve("clientes.ver") ? { cuentas: asi.cuentas, de_pago: asi.de_pago, nuevas_7: asi.nuevas_7,
            borrados: t.borrados } : null,
          founders: ve("founder.ver") ? { invitaciones: t.invitaciones } : null,
          // si cada servicio está puesto en la función (no se llama a ninguno: eso lo dice su propia web)
          servicios: { stripe: !!deps.proveedor, correo: !!deps.correo },
        }, h);
      }
      case "pagos": {
        const t = cuerpo.texto == null ? null : (texto(cuerpo.texto, 100)?.trim() ?? null);
        if (cuerpo.texto != null && t === null) throw new Fallo(400, "peticion");
        if (t && t.length < 2) throw new Fallo(400, "peticion");
        const filtro = cuerpo.filtro == null ? "todos" : String(cuerpo.filtro);
        if (!FILTROS_PAGO.has(filtro)) throw new Fallo(400, "peticion");
        const pagina = cuerpo.pagina == null ? 0 : Number(cuerpo.pagina);
        if (!Number.isInteger(pagina) || pagina < 0 || pagina > 10000) throw new Fallo(400, "peticion");
        return json(200, await llamar(deps, "licencia.admin_pagos", { texto: t || null, filtro, pagina,
          n: Math.min(Math.max(Number(cuerpo.n) || 50, 1), 100) }), h);
      }
      case "pago": {
        const f = await llamar(deps, "licencia.admin_pago", { suscripcion: uuid(cuerpo.suscripcion) }) as
          Record<string, unknown> | null;
        if (!f) throw new Fallo(404, "no_existe");
        // el enlace al panel de Stripe, solo con un id con la forma de Stripe
        const ref = typeof f.ref === "string" && /^sub_[A-Za-z0-9]{1,64}$/.test(f.ref) ? f.ref : null;
        f.panel = ref ? `${deps.env.stripePanel ?? "https://dashboard.stripe.com/test"}/subscriptions/${ref}` : null;
        f.puede_devolver = !!deps.proveedor;
        return json(200, { pago: f }, h);
      }
      case "mas_dias": {
        const suscripcion = uuid(cuerpo.suscripcion);
        const dias = cuerpo.dias;
        if (typeof dias !== "number" || !Number.isInteger(dias) || dias < 1 || dias > 30) throw new Fallo(400, "peticion");
        const r = await llamar(deps, "licencia.admin_mas_dias", { suscripcion, dias, quien }) as
          { antes: string | null; hasta: string; licencia: string };
        await auditar("licencia:" + r.licencia, { gracia_hasta: r.antes }, { gracia_hasta: r.hasta, dias });
        return json(200, { hasta: r.hasta }, h);
      }
      default:
        throw new Fallo(400, "peticion");
    }
  } catch (e) {
    if (e instanceof Fallo) return json(e.status, { error: e.codigo }, h);
    if (e instanceof ErrorProveedor) return json(503, { error: "proveedor" }, h);
    return json(500, { error: "servidor" }, h);
  }
}
