// Lógica de la Edge Function «licencias», sin Deno ni Supabase (se prueba con Node en tests/licencias_funcion.test.mjs);
// el enganche, en index.ts.
//
// POST {clave, huella, huella2?, nombre, version, producto?} -> {token, estado}            (con la clave, como siempre)
// POST {accion: "cuenta", huella, huella2?, nombre, version, prueba?}  -> {token, estado, modo, motivo, prueba}
//   con `Authorization: Bearer <access token>` de la cuenta PHOOTFLOW (fase 5): sin clave. La licencia es la de la
//   cuenta (se crea sin nada la primera vez); sin nada pagado, o con su licencia ya en todos sus PCs, sale el token de
//   la versión gratuita (`modo` «gratuita») y el PC va aparte, sin ocupar un sitio de pago (migración 014). Con
//   `prueba` empieza la prueba si este PC y la cuenta no la han hecho (D-290); `prueba` dice qué pasó.
// POST {accion: "entorno", huella, huella2?, nombre, version, entorno, quedarse?} -> como «cuenta»: elige o cambia el
//   entorno gratuito (D-484/D-485, 022) y da el token nuevo. 409 {error: pronto (+desde) / probado / fijo / mismo /
//   no_disponible (la regla aún apagada)}. La hora es la del servidor.
// POST {accion: "clave_publica"}       -> {clave_publica}
// `huella2` = sha256("phootflow-placa|" + UUID de la placa) o nada; solo sirve para la regla de la prueba.
// Errores: 400 peticion, 401 sin_sesion, 403 producto_distinto / cuenta_inactiva, 404 clave_no_valida, 409
// limite_equipos (solo con la clave), 426 actualizar, 429 demasiadas, 500 servidor.
import { type Catalogo, needsUpdate, type Regla, resolve, type Resultado, uso, VERSION_DERECHOS } from "./derechos.ts";

// La primera versión del programa que trae la entrada con el código y `programa_vincular` (la que se publique antes de
// encender los dos pasos). Se enseña en «Necesitas PhootFlow … o posterior».
export const MINIMA_DOS_PASOS = "1.02.0";

export type RpcError = { code?: string; message?: string } | null;
export type Rpc = (fn: string, args: Record<string, unknown>) => Promise<{ data: unknown; error: RpcError }>;
export type Fila = Record<string, unknown>;
export type Res<T> = Promise<{ data: T | null; error: RpcError }>;

export type Deps = {
  rpc: Rpc;                                                   // «licencia.<f>» o «identidad.<f>»
  licencia: (por: { clave?: string; id?: string }) => Res<Fila>;
  equipos: (licencia: string) => Res<Fila[]>;
  equipoActualizar: (id: string, campos: Fila) => Promise<unknown>;
  equipoInsertar: (fila: Fila) => Promise<unknown>;
  contrataciones: (licencia: string) => Res<Fila[]>;
  concesiones: (licencia: string) => Res<Fila[]>;           // con `motivo`
  catalogo: () => Promise<Catalogo>;                         // lanza Error("sin_catalogo") sin la 003
  firmar: (texto: string) => Promise<string>;               // firma Ed25519 en base64url
  clavePublica: () => Promise<string>;
  usuario: (jwt: string) => Promise<{ uid: string; sesion: string } | null>;   // la sesión, comprobada por Auth
  ahora?: () => number;                                      // milisegundos (pruebas)
};

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization",
};
const json = (code: number, obj: unknown) =>
  new Response(JSON.stringify(obj), { status: code, headers: { "Content-Type": "application/json", ...CORS } });

const PRODUCTOS = ["escritorio", "lite", "pro"];
// Qué licencias abren cada producto.
const ACEPTA: Record<string, string[]> = { escritorio: ["escritorio"], lite: ["lite", "pro"], pro: ["pro"] };
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const HUELLA = /^[0-9a-f]{16,64}$/;
const HUELLA2 = /^[0-9a-f]{32,64}$/;
const POR_HORA = 60;                                          // entradas con la cuenta por persona y hora (R-24)
// Errores de Postgres/PostgREST de «la 014 no está aplicada»: función o columna que no existe.
const SIN_014 = new Set(["42883", "PGRST202", "42703", "PGRST204"]);

const b64u = (b: Uint8Array) =>
  btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const secs = (t: unknown) => (t ? Math.floor(Date.parse(String(t)) / 1000) : null);

class Fallo extends Error {
  status: number;
  extra: Record<string, unknown>;
  constructor(status: number, codigo: string, extra: Record<string, unknown> = {}) {
    super(codigo);
    this.status = status;
    this.extra = extra;
  }
}

function claims(jwt: string): Record<string, unknown> | null {
  const p = jwt.split(".");
  if (p.length !== 3) return null;
  try {
    const t = atob(p[1].replace(/-/g, "+").replace(/_/g, "/"));
    const c = JSON.parse(new TextDecoder().decode(Uint8Array.from(t, (x) => x.charCodeAt(0))));
    return c && typeof c === "object" ? c : null;
  } catch {
    return null;
  }
}
export { claims as leerClaims };

async function sha256(texto: string): Promise<string> {
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(texto)));
  return Array.from(d, (x) => x.toString(16).padStart(2, "0")).join("");
}

// Derechos efectivos. `sinPrueba`: la prueba de esta licencia no es de este PC (014, `prueba_aqui`).
export const RELOJ_MARGEN = 120;                          // segundos

async function derechosDe(deps: Deps, lic: Fila, ahora: number, sinPrueba: boolean): Promise<Resultado> {
  const cat = await deps.catalogo();
  const [k, x] = await Promise.all([deps.contrataciones(String(lic.id)), deps.concesiones(String(lic.id))]);
  if (k.error || x.error) throw new Error("contrataciones");
  // `inicio`/`desde` los pone now() de Postgres, y aquí se mira con el reloj de la función: si el de la base va un
  // poco por delante, la prueba o la compra recién hechas saldrían «aún no empezadas» en la misma petición (y el PC,
  // en gratuita). Lo que empieza dentro de RELOJ_MARGEN se da por empezado; más allá, sigue siendo futuro.
  const ya = (t: number | null) => t != null && t > ahora && t - ahora <= RELOJ_MARGEN ? ahora : t;
  const contrataciones = k.data!.map((r) => ({
    ...r, inicio: ya(secs(r.inicio)), fin_periodo: secs(r.fin_periodo), gracia_hasta: secs(r.gracia_hasta),
  })) as Parameters<typeof resolve>[1];
  const concesiones = x.data!.filter((r) => !(sinPrueba && r.motivo === "prueba"))
    .map((r) => ({ ...r, desde: ya(secs(r.desde)), hasta: secs(r.hasta) })) as Parameters<typeof resolve>[2];
  return resolve(lic as { estado?: string }, contrataciones, concesiones, cat, ahora);
}

// ¿Da la prueba de esta licencia sus derechos en este PC? Sin la 014, sí (como antes).
async function pruebaAqui(deps: Deps, lic: string, huella: string, huella2: string | null): Promise<boolean> {
  const { data, error } = await deps.rpc("licencia.prueba_aqui", { licencia: lic, huella, huella2 });
  if (error) {
    if (SIN_014.has(error.code ?? "")) return true;
    throw new Error("prueba_aqui");
  }
  return data !== false;
}

async function llamar(deps: Deps, fn: string, args: Record<string, unknown>): Promise<unknown> {
  const { data, error } = await deps.rpc(fn, args);
  if (error) {
    const codigo = (error.message || "").trim().split("|")[0];
    if (codigo === "cuenta_inactiva") throw new Fallo(403, codigo);
    if (codigo === "peticion") throw new Fallo(400, codigo);
    if (codigo === "no_existe") throw new Fallo(404, "clave_no_valida");
    throw new Fallo(500, "servidor");
  }
  return data;
}

type Peticion = { huella: string; huella2: string | null; nombre: string; version: string; producto: string };

// Equipo y token de una licencia, para los dos caminos. `cuenta` = el camino de la cuenta (sin clave).
// La regla de un solo entorno (022, `turno_regla`): null sin la 022 o con `un_entorno` apagado (todo como siempre).
async function reglaDe(deps: Deps, cuenta: string, p: Peticion): Promise<Record<string, unknown> | null> {
  const { data, error } = await deps.rpc("licencia.turno_regla", { c: cuenta, h: p.huella, h2: p.huella2 });
  if (error) {
    if (["PGRST202", "42883"].includes(String(error.code))) return null;
    throw new Error("turno_regla");
  }
  return data && typeof data === "object" ? data as Record<string, unknown> : null;
}

async function emitir(deps: Deps, lic: Fila, p: Peticion, cuenta: string | null): Promise<Response> {
  const ahora = new Date(deps.ahora ? deps.ahora() : Date.now());
  const deLic = String(lic.producto ?? "escritorio");
  const caduca = lic.caduca ? new Date(String(lic.caduca)) : null;
  const estado = lic.estado === "revocada" ? "revocada" : caduca && caduca <= ahora ? "caducada" : "activa";
  const emitido = Math.floor(ahora.getTime() / 1000);

  let r: Resultado | null = null;
  let sinCatalogo = false;
  if (deLic === "escritorio") {
    try {
      r = await derechosDe(deps, lic, emitido, !await pruebaAqui(deps, String(lic.id), p.huella, p.huella2));
    } catch (e) {
      console.error("derechos", e);
      // Sin migrar: token v1 (acceso completo, como antes). Cualquier otro fallo: 500, y la app sigue con su
      // último token (nunca se da acceso completo por un error pasajero).
      if ((e as Error).message !== "sin_catalogo") return json(500, { error: "servidor" });
      sinCatalogo = true;
    }
  }

  let modo: "completo" | "gratuita" = "completo", motivo: string | null = null;
  let regla: Record<string, unknown> | null = null;
  if (cuenta) {
    try { regla = await reglaDe(deps, cuenta, p); } catch { return json(500, { error: "servidor" }); }
    if (!r) return json(500, { error: "servidor" });         // la cuenta necesita el catálogo (003…014)
    const pagado = estado === "activa" && !uso(r).gratuita;
    const a = await llamar(deps, "licencia.cuenta_acceso", { cuenta, licencia: lic.id, huella: p.huella,
      huella2: p.huella2, nombre: p.nombre, version: p.version, pagado }) as { modo: string; motivo: string | null };
    modo = a.modo === "completo" ? "completo" : "gratuita";
    motivo = a.motivo ?? null;
    if (modo === "gratuita" && pagado) r = resolve({ estado: "activa" }, [], [], await deps.catalogo(), emitido);
  } else {
    const eqs = await deps.equipos(String(lic.id));
    const lista = eqs.data ?? [];
    const mio = lista.find((e) => e.huella === p.huella);
    if (mio) {
      await deps.equipoActualizar(String(mio.id), { ultima: ahora.toISOString(), nombre: p.nombre, version: p.version });
    } else if (estado === "activa") {
      if (lista.length >= Number(lic.max_equipos)) {
        return json(409, { error: "limite_equipos", equipos: lista.map((e) => e.nombre) });
      }
      await deps.equipoInsertar({ licencia_id: lic.id, huella: p.huella, nombre: p.nombre, version: p.version });
    }
    if (p.huella2) {        // la señal 2 se rellena sola (014); sin la 014 no pasa nada
      const { error } = await deps.rpc("licencia.equipo_placa", { licencia: lic.id, huella: p.huella,
        huella2: p.huella2 });
      if (error && !SIN_014.has(error.code ?? "")) console.error("equipo_placa", error);
    }
  }

  let hasta = emitido + Number(lic.dias_offline) * 86400;
  if (caduca) hasta = Math.min(hasta, Math.floor(caduca.getTime() / 1000));
  const datos: Record<string, unknown> = {
    v: 1, clave: lic.clave, huella: p.huella, estado, titular: lic.titular, emitido, hasta, caduca: lic.caduca,
    producto: p.producto, licencia: deLic,
  };
  if (r && !sinCatalogo) {
    // Una versión que no lee los derechos lo abriría todo: con una licencia parcial, que actualice antes
    if (needsUpdate(r.derechos, p.version)) return json(426, { error: "actualizar", minima: VERSION_DERECHOS });
    // `uso` (D-274): versión gratuita, familias pagadas y límites al exportar; las versiones que no lo leen, lo ignoran
    Object.assign(datos, { v: 2, derechos: r.derechos, productos: r.productos, uso: uso(r, regla as Regla | null) });
  }
  if (cuenta) Object.assign(datos, { via: "cuenta", modo });
  const t = b64u(new TextEncoder().encode(JSON.stringify(datos)));
  const token = t + "." + await deps.firmar(t);
  return json(200, cuenta ? { token, estado, modo, motivo } : { token, estado });
}

export async function manejar(req: Request, deps: Deps): Promise<Response> {
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
  if (req.method !== "POST") return json(405, { error: "metodo" });
  let body: Record<string, unknown>;
  try {
    body = await req.json();
  } catch {
    return json(400, { error: "peticion" });
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) return json(400, { error: "peticion" });

  if (body.accion === "clave_publica") return json(200, { clave_publica: await deps.clavePublica() });

  const huella = String(body.huella ?? "").trim().toLowerCase();
  const h2 = String(body.huella2 ?? "").trim().toLowerCase();
  const p: Peticion = {
    huella, huella2: HUELLA2.test(h2) ? h2 : null, nombre: String(body.nombre ?? "").slice(0, 80),
    version: String(body.version ?? "").slice(0, 20), producto: String(body.producto ?? "escritorio"),
  };
  if (!HUELLA.test(huella)) return json(400, { error: "peticion" });

  try {
    if (body.accion === "cuenta" || body.accion === "entorno") {
      if (p.producto !== "escritorio") return json(400, { error: "peticion" });
      const auth = req.headers.get("Authorization") ?? "";
      const jwt = auth.startsWith("Bearer ") ? auth.slice(7).trim() : "";
      const u = jwt ? await deps.usuario(jwt) : null;
      if (!u || !UUID.test(u.uid) || !UUID.test(u.sesion)) return json(401, { error: "sin_sesion" });
      if (await llamar(deps, "identidad.sesion_valida", { uid: u.uid, sesion: u.sesion }) !== true) {
        return json(401, { error: "sin_sesion" });
      }
      // Dos pasos (D-491, 023): con un factor verificado, la sesión del programa tiene que venir de un «Permitir»
      // con el código (o haber pasado el código). Sin la 023, como antes.
      {
        const { data, error } = await deps.rpc("identidad.segundo_paso", { uid: u.uid, sesion: u.sesion });
        if (error && !["PGRST202", "42883"].includes(String(error.code))) return json(500, { error: "servidor" });
        if (!error && data !== "ok") {
          // Un programa que no sabe de los dos pasos (no manda `dos_pasos`) no saldría del 403 volviendo a entrar:
          // recibe «actualizar», que todos los programas publicados enseñan con su propio texto (P1).
          if (body.dos_pasos !== 1) return json(426, { error: "actualizar", minima: MINIMA_DOS_PASOS });
          return json(403, { error: "segundo_factor", paso: String(data) });
        }
      }
      const ok = await llamar(deps, "identidad.limite", { clave: "licencias:" + await sha256("cuenta|" + u.uid),
        segundos: 3600, maximo: POR_HORA });
      if (ok !== true) return json(429, { error: "demasiadas" });
      if (body.accion === "entorno") {         // elegir o cambiar el entorno gratuito, y el token con él
        const entorno = String(body.entorno ?? "");
        if (!/^PF-[A-Z0-9]{2,6}$/.test(entorno)) return json(400, { error: "peticion" });
        if (await reglaDe(deps, u.uid, p) === null) return json(409, { error: "no_disponible" });
        const e = await llamar(deps, "licencia.turno_elegir", { c: u.uid, h: huella, h2: p.huella2, entorno,
          quedarse: body.quedarse === true }) as { ok: boolean; code?: string; desde?: number };
        if (!e?.ok) return json(e?.code === "no_existe" || e?.code === "datos" ? 400 : 409,
          { error: e?.code ?? "servidor", ...(e?.desde ? { desde: e.desde } : {}) });
      }
      // D-486: ya no se da la prueba con todo abierto, aunque la pida un programa antiguo (`prueba: true`)
      const r = await llamar(deps, "licencia.cuenta_licencia", { cuenta: u.uid, huella, huella2: p.huella2,
        prueba: false }) as { licencia_id: string; prueba: string | null };
      const { data: lic, error } = await deps.licencia({ id: r.licencia_id });
      if (error || !lic) return json(500, { error: "servidor" });
      const res = await emitir(deps, lic, p, u.uid);
      if (res.status !== 200) return res;
      return json(200, { ...await res.json(), prueba: r.prueba ?? null });
    }

    if (body.accion !== undefined) return json(400, { error: "peticion" });
    const clave = String(body.clave ?? "").trim().toUpperCase();
    if (!clave || clave.length > 64 || !PRODUCTOS.includes(p.producto)) return json(400, { error: "peticion" });
    const { data: lic, error: e1 } = await deps.licencia({ clave });
    if (e1) return json(500, { error: "servidor" });
    if (!lic) return json(404, { error: "clave_no_valida" });
    const deLic = String(lic.producto ?? "escritorio");
    if (!ACEPTA[p.producto].includes(deLic)) return json(403, { error: "producto_distinto", producto: deLic });
    return await emitir(deps, lic, p, null);
  } catch (e) {
    if (e instanceof Fallo) return json(e.status, { error: e.message, ...e.extra });
    console.error("licencias", e);
    return json(500, { error: "servidor" });
  }
}
