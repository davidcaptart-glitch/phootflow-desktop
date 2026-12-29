// Edge Function «cuenta» de IDENTITY: la lógica, sin Deno ni Supabase (se prueba con Node en
// tests/cuenta_funcion.test.mjs). El enganche con Supabase está en index.ts.
//
// Contrato: `PhootFlow Capture Live/docs/15_IDENTITY_API_CONTRACTS.md` §3. POST JSON {accion, …} con
// `Authorization: Bearer <access token>`. Se despliega con verify_jwt = true, pero ese control también deja pasar
// peticiones con solo la clave pública en `apikey`: la firma del JWT se comprueba aquí (`Deps.verificar`), y después
// que su sesión siga viva y la cuenta activa (`identidad.sesion_valida`).
// Errores: {error: "<código>"} con 400 peticion, 401 sin_sesion, 403 cuenta_inactiva, 404 no_existe,
// 409 alias_ocupado / alias_tope, 429 demasiadas, 500 servidor. Nunca se devuelven ni se registran tokens, correos ni IPs.
// Sin datos de licencias: eso es de `licencias` y `tienda` (LICENSING).
//
// «entrar» (D-466): correo y contraseña desde el propio PhootFlow, sin sesión (con la clave pública). La función
// pide la sesión a Auth con la clave de servicio, así que el CAPTCHA del proyecto no se aplica a esta llamada; lo
// sustituye lo de aquí: límites por correo y por IP (con HMAC, ventanas de 15 min, 1 h y 1 día: espera creciente),
// un tiempo mínimo de respuesta en los fallos (exista o no el correo) y un único «credenciales» para correo o
// contraseña mal. La contraseña nunca se guarda, ni se devuelve, ni va a registros ni a errores. Con un segundo
// factor verificado no da sesión: «segundo_factor» (se entra por el navegador).

//
// Verificación en dos pasos (D-491, migración 023): quien tiene un factor verificado necesita el código también aquí
// (`identidad.segundo_paso`, con lo que guarda Auth: no con lo que diga el token). Sin el código solo valen las
// acciones de EN_PASO (estado y recuperación). «Permitir» al programa pasa por aquí («consentir»). Los códigos de
// recuperación se crean aquí, se dan una vez y solo se guarda su HMAC; nunca van a un registro ni a un correo.
import type { Correo } from "../_shared/correo.ts";
import { motivoFallo } from "../_shared/correo_brevo.ts";
import { codigosNuevos, retiradaParada, retiradaPedida, retiradaRecordatorio, sinMovil }
  from "../_shared/correo_dos_pasos.ts";

export type RpcError = { code?: string; message?: string } | null;
export type Rpc = (fn: string, args: Record<string, unknown>) => Promise<{ data: unknown; error: RpcError }>;

export type Claims = {
  sub?: string;
  session_id?: string;
  role?: string;
  aal?: string;
  amr?: { method: string; timestamp: number }[];
};

export type Deps = {
  rpc: Rpc;                                     // funciones de `identidad` con la clave de servicio
  hmac: (texto: string) => Promise<string>;     // HMAC-SHA256 en hex con el secreto de la función
  verificar: (token: string) => Promise<boolean>; // firma, emisor y caducidad del token de acceso
  borrarUsuario: (id: string) => Promise<void>; // API de administración de Auth (limpiar sin confirmar y bajas)
  // Storage: quita las rutas «<bucket>/<ruta>» y devuelve las que ya no están (quitadas o que no existían). Lo que
  // no devuelva sigue en la cola (identidad.archivos_por_borrar) y se reintenta en la siguiente limpieza.
  borrarArchivos: (rutas: string[]) => Promise<string[]>;
  // «entrar»: POST /auth/v1/token?grant_type=password con la clave de servicio. {status, body} de Auth, tal cual.
  entrar?: (correo: string, contrasena: string) => Promise<{ status: number; body: Record<string, unknown> }>;
  cerrar?: (token: string) => Promise<void>;    // cierra en Auth una sesión que no se va a dar (segundo factor)
  // El código del móvil desde el programa (D-491 C): con el token de la sesión sin código, POST
  // /auth/v1/factors/<id>/challenge y /verify. {status, body} de Auth; con 200, la sesión con el código (aal2).
  verificarCodigo?: (token: string, factor: string, codigo: string) => Promise<{ status: number; body: Record<string, unknown> }>;
  esperar?: (ms: number) => Promise<void>;      // para igualar el tiempo de los fallos; en pruebas, falso
  // Dos pasos: «Permitir» en Auth con el token de la persona (POST /oauth/authorizations/<id>/consent), quitar sus
  // factores con la API de administración (al usar una recuperación) y correo (Brevo; sin él no hay retirada).
  consentir?: (token: string, id: string, aprobar: boolean) => Promise<{ status: number; body: Record<string, unknown> }>;
  // GET /oauth/authorizations/{id} de Auth: los datos de la petición o, si ya se permitió antes, la vuelta al programa
  // (Auth la aprueba sola en ese GET).
  autorizacion?: (token: string, id: string) => Promise<{ status: number; body: Record<string, unknown> }>;
  quitarFactores?: (uid: string) => Promise<void>;
  correo?: Correo | null;
  env: {
    origenes: string[];                         // orígenes permitidos (CORS); nunca «*»
    bajaDias: number | null;                    // plazo de la baja: lo decide David (ID-11); null = aún no
    cronSecreto: string | null;                 // para la acción programada «limpiar»
    sinConfirmarDias: number;
    web?: string;                               // la web de la cuenta, para el enlace de parar una retirada
  };
  ahora?: () => number;                         // ms; para pruebas
};

export const CLIENTES = ["phootflow-desktop", "capture-desktop", "cuenta-web", "creator", "phootflow-lite",
  "phootflow-pro"];
const TIPOS = ["escritorio", "movil", "navegador", "otro"];
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const CODIGOS_SQL = ["campo_no_valido", "no_existe", "sin_sesion", "pendiente_decision", "cuenta_inactiva",
  "fuera_de_plazo", "formato", "alias_no_valido", "alias_ocupado", "alias_tope"];
// «ocupado» no dice si es de otra persona, está reservado o retenido (D-262).
const ESTADO_SQL: Record<string, number> = { no_existe: 404, sin_sesion: 401, cuenta_inactiva: 403,
  alias_ocupado: 409, alias_tope: 409 };
const ARCHIVOS_POR_VUELTA = 200;
const MAX_CUERPO = 16 * 1024;
const REAUTH_SEG = 10 * 60;                     // «reautenticado» = entró hace menos de 10 min
// «entrar»: [segundos, máximo]. Por correo solo cuentan los FALLOS (se miran sin sumar con `limite_ver` y suman al
// fallar): saber el correo de alguien y probar claves malas no le deja fuera a esa persona (G5). El tope estricto es
// por correo y la IP de quien prueba; por correo desde cualquier sitio, uno alto, para quien reparte los intentos por
// muchas IP. Por IP cuentan todos los intentos (es la de quien prueba).
export const LIMITES_ENTRAR = {
  correo_ip: [[900, 5], [3600, 10], [86400, 30]] as [number, number][],
  correo: [[3600, 50], [86400, 200]] as [number, number][],
  ip: [[900, 20], [3600, 60], [86400, 300]] as [number, number][],
  // Tope de FALLOS para todo el proyecto: quien cambia de IP y de correo en cada intento acaba aquí; pasado, solo se
  // entra por el navegador (con CAPTCHA). Se mira sin sumar (`limite_ver`, migración 020) y solo los fallos suman.
  global: [600, 100] as [number, number],
};

// La IP de quien llama, solo si viene de una cabecera que el cliente no puede poner: `cf-connecting-ip` la escribe
// Cloudflare (pisa la que mande el cliente). `x-forwarded-for` no: su primera entrada la puede escribir el cliente.
// Sin ella no hay límite por IP; quedan el del correo y el tope global.
export function ipFiable(req: Request): string {
  return (req.headers.get("cf-connecting-ip") || "").trim().slice(0, 64);
}
export const FALLO_MIN_MS = 900;                // ningún fallo de «entrar» responde antes (más hasta 200 ms al azar)
const CORREO = /^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/;

// Límites por persona y acción (por hora), contados en Postgres (R-11).
const LIMITES: Record<string, number> = {
  perfil_guardar: 30, dispositivo_revocar: 30, registrar_dispositivo: 10, cerrar_otras: 10,
  exportar: 4, baja_pedir: 3, baja_cancelar: 10, dispositivo_renombrar: 60, alias_poner: 10,
};

// Dos pasos: lo que se puede hacer sin haber puesto el código (según lo que diga `segundo_paso`).
const EN_PASO: Record<string, string[]> = {
  programa_vincular: ["codigo"],
  dos_pasos_estado: ["codigo", "poner_movil", "activar", "recuperar"],
  recuperar_con_codigo: ["codigo", "poner_movil", "recuperar"],     // «recuperar»: retomar la de otra sesión (G4)
  retirada_pedir: ["codigo", "recuperar"],
  retirada_completar: ["codigo", "poner_movil", "recuperar"],
};
// Una función que la base aún no tiene (PostgREST: PGRST202; Postgres: 42883). Sin la 023, todo como antes (nadie
// tiene códigos ni retiradas); sin la 020, «entrar» no se ofrece (ver `entrar`).
const SIN_023 = ["PGRST202", "42883"];
export const LIMITES_CODIGO = [[900, 5], [86400, 10]] as [number, number][];
const ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";   // sin 0/O, 1/I/L
export const normalizarCodigo = (v: string) => v.toUpperCase().replace(/[^A-Z0-9]/g, "");
const COD = /^[A-HJ-NP-Z2-9]{10}$/;

function codigoAlAzar(): string {
  const b = crypto.getRandomValues(new Uint8Array(10));
  const t = Array.from(b, (x) => ALFABETO[x % ALFABETO.length]).join("");   // 31 letras: sesgo despreciable
  return t.slice(0, 5) + "-" + t.slice(5);
}
const hexAlAzar = (n: number) => Array.from(crypto.getRandomValues(new Uint8Array(n)), (x) =>
  x.toString(16).padStart(2, "0")).join("");

class Fallo extends Error {
  status: number;
  codigo: string;
  extra: Record<string, unknown>;
  constructor(status: number, codigo: string, extra: Record<string, unknown> = {}) {
    super(codigo);
    this.status = status;
    this.codigo = codigo;
    this.extra = extra;
  }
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
  return new Response(status === 204 ? null : JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...headers },
  });
}

export function leerClaims(auth: string | null): Claims | null {
  if (!auth || !auth.startsWith("Bearer ")) return null;
  const partes = auth.slice(7).split(".");
  if (partes.length !== 3) return null;
  try {
    const b64 = partes[1].replace(/-/g, "+").replace(/_/g, "/");
    const txt = new TextDecoder().decode(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)));
    const c = JSON.parse(txt);
    return c && typeof c === "object" ? c as Claims : null;
  } catch {
    return null;
  }
}

async function llamar(deps: Deps, fn: string, args: Record<string, unknown>): Promise<unknown> {
  const { data, error } = await deps.rpc(fn, args);
  if (error) {
    const m = (error.message || "").trim();
    if (CODIGOS_SQL.includes(m)) {
      throw new Fallo(ESTADO_SQL[m] ?? 400, m);
    }
    throw new Fallo(500, "servidor");
  }
  return data;
}

async function limitar(deps: Deps, clave: string, porHora: number): Promise<void> {
  const ok = await llamar(deps, "limite", { clave, segundos: 3600, maximo: porHora });
  if (ok !== true) throw new Fallo(429, "demasiadas");
}

const texto = (v: unknown, max: number) => typeof v === "string" && v.length <= max ? v : null;

// «entrar»: la sesión de Auth sin nada de más. Nunca la contraseña.
async function entrar(req: Request, cuerpo: Record<string, unknown>, deps: Deps, h: Record<string, string>): Promise<Response> {
  const reloj = () => deps.ahora ? deps.ahora() : Date.now();
  const t0 = reloj();
  const igualar = async () => {
    const falta = FALLO_MIN_MS + Math.floor(Math.random() * 200) - (reloj() - t0);
    if (falta > 0 && deps.esperar) await deps.esperar(falta);
  };
  if (!deps.entrar) throw new Fallo(503, "servidor");
  const correo = (texto(cuerpo.correo, 254) || "").trim().toLowerCase();
  const clave = texto(cuerpo.contrasena, 256);
  if (!CORREO.test(correo) || !clave) throw new Fallo(400, "peticion");
  const [gseg, gmax] = LIMITES_ENTRAR.global;
  const kg = "ent-g:" + await deps.hmac("entrar|global") + ":" + gseg;
  // Sin la 020 no hay tope global: no se prueba ninguna contraseña aquí (queda el navegador, con CAPTCHA). 409 y no
  // 5xx: el programa lee un 5xx como «sin conexión».
  const vista = await deps.rpc("limite_ver", { clave: kg, segundos: gseg });
  if (vista.error && SIN_023.includes(String(vista.error.code))) throw new Fallo(409, "entrar_no_disponible");
  if (vista.error) throw new Fallo(500, "servidor");
  const fallos = Number(vista.data);
  if (!Number.isFinite(fallos)) throw new Fallo(503, "servidor");
  if (fallos >= gmax) {
    await igualar();
    throw new Fallo(429, "demasiadas");
  }
  const ip = ipFiable(req);
  const kc = "ent-c:" + await deps.hmac("correo|" + correo);
  const kci = "ent-ci:" + await deps.hmac("correo-ip|" + correo + "|" + (ip || "-"));
  const fallosDe: [string, number, number][] = [
    ...LIMITES_ENTRAR.correo_ip.map(([seg, max]) => [kci + ":" + seg, seg, max] as [string, number, number]),
    ...LIMITES_ENTRAR.correo.map(([seg, max]) => [kc + ":" + seg, seg, max] as [string, number, number]),
  ];
  for (const [clave, seg, max] of fallosDe) {
    if (Number(await llamar(deps, "limite_ver", { clave, segundos: seg })) >= max) {
      await igualar();
      throw new Fallo(429, "demasiadas");
    }
  }
  if (ip) {
    const ki = "ent-i:" + await deps.hmac("ip|" + ip);
    for (const [seg, max] of LIMITES_ENTRAR.ip) {
      if (await llamar(deps, "limite", { clave: ki + ":" + seg, segundos: seg, maximo: max }) !== true) {
        throw new Fallo(429, "demasiadas");
      }
    }
  }
  let r: { status: number; body: Record<string, unknown> };
  try {
    r = await deps.entrar(correo, clave);
  } catch {
    await igualar();
    throw new Fallo(503, "servidor");
  }
  const b = r.body || {};
  const codigo = String(b.error_code || b.error || "");
  if (r.status === 200 && typeof b.access_token === "string" && typeof b.refresh_token === "string") {
    const u = (b.user || {}) as Record<string, unknown>;
    const factores = Array.isArray(u.factors) ? u.factors as Record<string, unknown>[] : [];
    const totp = factores.find((f) => f && f.status === "verified" && f.factor_type === "totp" && typeof f.id === "string");
    if (totp && deps.verificarCodigo) {          // aal1 no basta: un vale para poner el código en el programa
      const v = await sellarVale(deps, { a: b.access_token, u: String(u.id), f: String(totp.id),
        t: deps.ahora ? deps.ahora() : Date.now() });
      return json(200, { paso: "codigo", vale: v, expira_en: VALE_SEG }, h);
    }
    if (factores.some((f) => f && f.status === "verified")) {   // sin poder pedir el código aquí: por el navegador
      try { await deps.cerrar?.(b.access_token); } catch { /* caduca sola */ }
      throw new Fallo(403, "segundo_factor");
    }
    return json(200, {
      access_token: b.access_token, refresh_token: b.refresh_token, token_type: "bearer",
      expires_in: Number(b.expires_in) || 3600,
      user: { id: u.id, email: u.email, email_confirmed_at: u.email_confirmed_at ?? null,
        user_metadata: u.user_metadata ?? {} },
    }, h);
  }
  if (r.status === 400 || r.status === 401 || r.status === 422) {
    if (codigo !== "email_not_confirmed") {      // un fallo: suma al tope global y a los del correo
      for (const [clave, seg, max] of [[kg, gseg, gmax] as [string, number, number], ...fallosDe]) {
        try { await llamar(deps, "limite", { clave, segundos: seg, maximo: max }); } catch { /* sigue */ }
      }
    }
  }
  await igualar();
  if (codigo === "email_not_confirmed") throw new Fallo(403, "sin_confirmar");
  if (r.status === 429 || codigo === "over_request_rate_limit") throw new Fallo(429, "demasiadas");
  if (r.status === 400 || r.status === 401 || r.status === 422) throw new Fallo(401, "credenciales");
  throw new Fallo(503, "servidor");
}

// ---------------------------------------------------------------- el código en el programa (D-491, trozo C)
// Con la contraseña bien y un móvil puesto, «entrar» no da sesión: da un vale cifrado (AES-GCM con una clave sacada
// de CUENTA_SECRETO) con la sesión sin código dentro. El programa nunca la ve ni la puede usar; solo la devuelve con
// el código en «entrar_codigo», que la sube a la del código. Vale VALE_SEG; un vale que caduca se cierra.
export const VALE_SEG = 5 * 60;
const LIMITE_CODIGO: [number, number] = [5 * 60, 5];    // intentos por cuenta en 5 min
type Vale = { a: string; u: string; f: string; t: number };   // sin el token de renovar: no hace falta
const b64u = (b: Uint8Array) => btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const deB64u = (s: string) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));

async function claveVale(deps: Deps): Promise<CryptoKey> {
  // 32 bytes sacados del secreto de la función (el HMAC solo lo puede calcular ella)
  const raw = new Uint8Array(await crypto.subtle.digest("SHA-256",
    new TextEncoder().encode(await deps.hmac("vale-entrar|clave"))));
  return await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]);
}
export async function sellarVale(deps: Deps, v: Vale): Promise<string> {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const c = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await claveVale(deps),
    new TextEncoder().encode(JSON.stringify(v))));
  return "v1." + b64u(iv) + "." + b64u(c);
}
export async function abrirVale(deps: Deps, s: string): Promise<Vale | null> {
  const m = /^v1\.([A-Za-z0-9_-]{16})\.([A-Za-z0-9_-]{20,6000})$/.exec(s);
  if (!m) return null;
  try {
    const p = await crypto.subtle.decrypt({ name: "AES-GCM", iv: deB64u(m[1]) }, await claveVale(deps), deB64u(m[2]));
    const v = JSON.parse(new TextDecoder().decode(p));
    return v && typeof v.a === "string" && typeof v.f === "string" &&
      typeof v.u === "string" && typeof v.t === "number" ? v : null;
  } catch {
    return null;                                 // cambiado, de otro secreto o roto
  }
}

const sesionDe = (b: Record<string, unknown>, h: Record<string, string>) => {
  const u = (b.user || {}) as Record<string, unknown>;
  return json(200, {
    access_token: b.access_token, refresh_token: b.refresh_token, token_type: "bearer",
    expires_in: Number(b.expires_in) || 3600,
    user: { id: u.id, email: u.email, email_confirmed_at: u.email_confirmed_at ?? null, user_metadata: u.user_metadata ?? {} },
  }, h);
};

async function entrarCodigo(cuerpo: Record<string, unknown>, deps: Deps, h: Record<string, string>): Promise<Response> {
  const ahora = deps.ahora ? deps.ahora() : Date.now();
  const vale = texto(cuerpo.vale, 8000);
  const codigo = String(cuerpo.codigo ?? "").replace(/\s/g, "");
  if (!vale || !/^\d{6}$/.test(codigo)) throw new Fallo(400, "peticion");
  if (!deps.verificarCodigo) throw new Fallo(503, "servidor");
  const v = await abrirVale(deps, vale);
  if (!v) throw new Fallo(400, "vale");
  if (ahora - v.t > VALE_SEG * 1000) {
    try { await deps.cerrar?.(v.a); } catch { /* caduca sola */ }
    throw new Fallo(401, "vale_caducado");
  }
  // Un vale vale para una sola sesión (G7): el mismo vale y el mismo código (Auth acepta el de antes y el de después)
  // no dan una segunda.
  const kv = "vale-usado:" + await deps.hmac("vale|" + vale);
  if (Number(await llamar(deps, "limite_ver", { clave: kv, segundos: VALE_SEG * 2 })) >= 1) {
    throw new Fallo(401, "vale_caducado");
  }
  const [seg, max] = LIMITE_CODIGO;
  if (await llamar(deps, "limite", { clave: "ent-cod:" + await deps.hmac("u|" + v.u) + ":" + seg, segundos: seg,
    maximo: max }) !== true) throw new Fallo(429, "demasiadas");
  let r: { status: number; body: Record<string, unknown> };
  try {
    r = await deps.verificarCodigo(v.a, v.f, codigo);
  } catch {
    throw new Fallo(503, "servidor");
  }
  if (r.status === 200 && typeof r.body?.access_token === "string" && typeof r.body?.refresh_token === "string") {
    if (await llamar(deps, "limite", { clave: kv, segundos: VALE_SEG * 2, maximo: 1 }) !== true) {
      try { await deps.cerrar?.(r.body.access_token as string); } catch { /* caduca sola */ }
      throw new Fallo(401, "vale_caducado");                  // otra petición con el mismo vale llegó antes
    }
    return sesionDe(r.body, h);
  }
  if (r.status === 400 || r.status === 422) throw new Fallo(401, "codigo_mal");
  if (r.status === 429) throw new Fallo(429, "demasiadas");
  if (r.status === 401 || r.status === 403) throw new Fallo(401, "vale_caducado");   // la sesión sin código ya no vale
  throw new Fallo(503, "servidor");
}

async function pasoDe(deps: Deps, uid: string, sesion: string): Promise<string> {
  const { data, error } = await deps.rpc("segundo_paso", { uid, sesion });
  if (error) {
    if (SIN_023.includes(String(error.code))) return "ok";
    throw new Fallo(500, "servidor");
  }
  if (typeof data !== "string") throw new Fallo(500, "servidor");
  return data;
}

async function avisar(deps: Deps, uid: string, hacer: (para: string) => import("../_shared/correo.ts").Mensaje) {
  if (!deps.correo) return;
  try {
    const para = await llamar(deps, "correo_de", { uid });
    if (typeof para === "string" && para) await deps.correo.enviar(hacer(para));
  } catch (e) { console.error("dos_pasos " + motivoFallo(e)); }    // el aviso no para lo demás; solo el motivo
}

async function limitarCodigo(deps: Deps, req: Request, uid: string): Promise<void> {
  const ku = "rec-u:" + await deps.hmac(uid);
  for (const [seg, max] of LIMITES_CODIGO) {
    if (await llamar(deps, "limite", { clave: ku + ":" + seg, segundos: seg, maximo: max }) !== true) {
      throw new Fallo(429, "demasiadas");
    }
  }
  const ip = ipFiable(req);
  if (ip && await llamar(deps, "limite", { clave: "rec-i:" + await deps.hmac("ip|" + ip), segundos: 3600,
    maximo: 30 }) !== true) throw new Fallo(429, "demasiadas");
}

async function quitarFactores(deps: Deps): Promise<(uid: string) => Promise<void>> {
  if (!deps.quitarFactores) throw new Fallo(503, "servidor");
  return deps.quitarFactores;
}

function reautenticado(c: Claims, ahoraSeg: number): boolean {
  const ult = Math.max(0, ...(c.amr || []).map((a) => Number(a.timestamp) || 0));
  return ult > 0 && ahoraSeg - ult <= REAUTH_SEG;
}

// ¿Puede dar «Permitir»? (con la 023: el código si lo tiene). true = hay que apuntarlo; false = la base no tiene la 023.
async function puedeConsentir(deps: Deps, uid: string, sesion: string): Promise<boolean> {
  const { data, error } = await deps.rpc("consentir", { uid, sesion });
  if (error && SIN_023.includes(String(error.code))) return false;
  if (error) throw new Fallo(500, "servidor");
  if (data !== "ok") throw new Fallo(403, "segundo_factor", { paso: String(data) });
  return true;
}

// Deja el «Permitir» atado a la petición: la huella del código que Auth da al programa en la vuelta. Sin el apunte, la
// vuelta no se enseña (la sesión del programa no valdría).
async function apuntarConsentimiento(deps: Deps, uid: string, sesion: string, url: string): Promise<void> {
  let code: string | null = null;
  try { code = new URL(url).searchParams.get("code"); } catch { /* no es una URL */ }
  if (!code) return;                                          // «No, gracias» o error: no hay nada que heredar
  const { data, error } = await deps.rpc("consentir", { uid, sesion, huella: await deps.hmac("oauth|" + code) });
  if (error) throw new Fallo(503, "servidor");
  if (data !== "ok") throw new Fallo(403, "segundo_factor", { paso: String(data) });
}

export async function manejar(req: Request, deps: Deps): Promise<Response> {
  const h = cors(req.headers.get("Origin"), deps);
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: h });
  try {
    if (req.method !== "POST") throw new Fallo(405, "peticion");
    const largo = Number(req.headers.get("Content-Length") || "0");
    if (largo > MAX_CUERPO) throw new Fallo(413, "peticion");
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
    if (!accion) throw new Fallo(400, "peticion");
    const ahoraSeg = Math.floor((deps.ahora ? deps.ahora() : Date.now()) / 1000);

    // Programada (cron de Supabase con su secreto): borra los registros sin confirmar tras N días y las cuentas
    // cuya baja ya venció; después vacía la cola de archivos de Storage, que llenan los disparadores de la base
    // antes de borrar las filas (así no depende de filas que ya no existen). Un fallo de una persona o de Storage
    // no para lo demás: se reintenta en la siguiente vuelta.
    if (accion === "limpiar") {
      const s = req.headers.get("X-Cron-Secreto");
      if (!deps.env.cronSecreto || !s || s !== deps.env.cronSecreto) throw new Fallo(401, "sin_sesion");
      const borrar = async (ids: string[]) => {
        let n = 0;
        for (const id of ids) {
          try { await deps.borrarUsuario(id); n++; } catch { /* queda para la próxima vuelta */ }
        }
        return n;
      };
      const sin = (await llamar(deps, "sin_confirmar", { dias: deps.env.sinConfirmarDias })) as string[] || [];
      const vencidas = (await llamar(deps, "bajas_vencidas", {})) as string[] || [];
      const borrados = await borrar(sin);
      const bajas = await borrar(vencidas);
      let archivos = 0;
      const rutas = (await llamar(deps, "archivos_pendientes", { n: ARCHIVOS_POR_VUELTA })) as string[] || [];
      if (rutas.length) {
        let hechas: string[] = [];
        try { hechas = (await deps.borrarArchivos(rutas)).filter((r) => rutas.includes(r)); } catch { hechas = []; }
        if (hechas.length) archivos = Number(await llamar(deps, "archivos_borrados", { rutas: hechas })) || 0;
      }
      let avisos = 0;
      if (deps.correo) {
        const { data, error } = await deps.rpc("retiradas_avisar", {});
        for (const f of (!error && Array.isArray(data) ? data : []) as { correo?: string; efectiva?: string }[]) {
          if (!f.correo || !f.efectiva) continue;
          try { await deps.correo.enviar(retiradaRecordatorio(f.correo, f.efectiva)); avisos++; }
          catch (e) { console.error("recordatorio " + motivoFallo(e)); }   // mañana otra vez
        }
      }
      return json(200, { borrados, bajas, archivos, archivos_pendientes: rutas.length - archivos, avisos }, h);
    }

    if (accion === "entrar") return await entrar(req, cuerpo, deps, h);
    if (accion === "entrar_codigo") return await entrarCodigo(cuerpo, deps, h);

    // El enlace del correo para parar una retirada: sin sesión (puede que no se pueda entrar). Limitado por IP.
    if (accion === "retirada_parar_enlace") {
      const t = texto(cuerpo.token, 80);
      if (!t || !/^[0-9a-f]{64}$/.test(t)) throw new Fallo(400, "peticion");
      const ip = ipFiable(req);
      await limitar(deps, "parar:" + await deps.hmac("ip|" + (ip || "-")), 60);
      let u = await llamar(deps, "retirada_parar", { huella_parar: await deps.hmac("parar|" + t) });
      if (!u) {                                  // los de la ayuda del backoffice (027) guardan el SHA-256
        const d = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode("parar|" + t)));
        u = await llamar(deps, "retirada_parar", { huella_parar: Array.from(d, (x) => x.toString(16).padStart(2, "0")).join("") });
      }
      if (typeof u === "string" && UUID.test(u)) await avisar(deps, u, retiradaParada);
      return json(200, { parada: typeof u === "string" && UUID.test(u) }, h);
    }

    // Perfil público: también con la clave anónima (sin persona); limitado por IP (con HMAC).
    if (accion === "perfil_publico") {
      const id = texto(cuerpo.id, 36);
      if (!id || !UUID.test(id)) throw new Fallo(400, "peticion");
      const ip = (req.headers.get("x-forwarded-for") || "").split(",")[0].trim();
      await limitar(deps, "ip:" + await deps.hmac("ip|" + ip), 600);
      const p = await llamar(deps, "perfil_publico", { uid: id });
      if (!p) throw new Fallo(404, "no_existe");
      return json(200, p, h);
    }

    // Perfil por su alias (el portfolio público, D-262): igual que el anterior. Oculto, en baja, inactivo o que
    // no existe dan el mismo 404.
    if (accion === "perfil_por_alias") {
      const a = texto(cuerpo.alias, 30);
      if (!a || !/^[a-z0-9]+(-[a-z0-9]+)*$/.test(a.toLowerCase())) throw new Fallo(400, "peticion");
      const ip = (req.headers.get("x-forwarded-for") || "").split(",")[0].trim();
      await limitar(deps, "ip:" + await deps.hmac("ip|" + ip), 600);
      const p = await llamar(deps, "perfil_por_alias", { alias: a.toLowerCase() });
      if (!p) throw new Fallo(404, "no_existe");
      return json(200, p, h);
    }

    const c = leerClaims(req.headers.get("Authorization"));
    const uid = c?.sub, sesion = c?.session_id;
    if (!c || c.role !== "authenticated" || !uid || !UUID.test(uid) || !sesion || !UUID.test(sesion)) {
      throw new Fallo(401, "sin_sesion");
    }
    if (!await deps.verificar(req.headers.get("Authorization")!.slice(7))) throw new Fallo(401, "sin_sesion");
    if (accion === "baja_cancelar") {                // con la cuenta en baja, su sesión aún vale para cancelarla
      if (!await llamar(deps, "sesion_existe", { uid, sesion })) throw new Fallo(401, "sin_sesion");
    } else if (!await llamar(deps, "sesion_valida", { uid, sesion })) {
      // ¿Sesión muerta o cuenta inactiva? Se distingue sin decir más.
      if (await llamar(deps, "sesion_existe", { uid, sesion })) throw new Fallo(403, "cuenta_inactiva");
      throw new Fallo(401, "sin_sesion");
    }
    const paso = await pasoDe(deps, uid, sesion);
    if (paso !== "ok" && !(EN_PASO[accion] || []).includes(paso)) throw new Fallo(403, "segundo_factor", { paso });
    if (LIMITES[accion]) await limitar(deps, "u:" + await deps.hmac(uid) + ":" + accion, LIMITES[accion]);
    await llamar(deps, "tocar", { sesion });

    switch (accion) {
      case "perfil":
        return json(200, { perfil: await llamar(deps, "perfil", { uid }) }, h);
      case "perfil_guardar": {
        const datos = cuerpo.datos;
        if (!datos || typeof datos !== "object" || Array.isArray(datos)) throw new Fallo(400, "peticion");
        return json(200, { perfil: await llamar(deps, "perfil_guardar", { uid, datos }) }, h);
      }
      case "alias_poner": {                     // null o "" quita el alias
        const a = cuerpo.alias == null ? "" : texto(cuerpo.alias, 60);
        if (a === null) throw new Fallo(400, "peticion");
        return json(200, { alias: await llamar(deps, "alias_poner", { uid, alias: a }) }, h);
      }
      case "sesiones":
        return json(200, { sesiones: await llamar(deps, "sesiones", { uid, actual: sesion }) }, h);
      case "registrar_dispositivo": {
        const app = texto(cuerpo.app, 40), tipo = texto(cuerpo.tipo, 20);
        if (!app || !CLIENTES.includes(app)) throw new Fallo(400, "app_desconocida");
        if (!tipo || !TIPOS.includes(tipo)) throw new Fallo(400, "peticion");
        const huella = cuerpo.equipo_huella == null ? null : texto(cuerpo.equipo_huella, 32);
        if (huella !== null && !/^[0-9a-f]{32}$/.test(huella)) throw new Fallo(400, "peticion");
        const r = await llamar(deps, "registrar_dispositivo", {
          uid, sesion, tipo, app, version: texto(cuerpo.version, 40) ?? "", nombre: texto(cuerpo.nombre, 80) ?? "",
          huella,
        });
        return json(200, r, h);
      }
      case "dispositivo_renombrar": {
        const d = texto(cuerpo.dispositivo_id, 36), nombre = texto(cuerpo.nombre, 80);
        if (!d || !UUID.test(d) || nombre === null || !nombre.trim()) throw new Fallo(400, "peticion");
        return json(200, { dispositivo: await llamar(deps, "dispositivo_renombrar", { uid, dispositivo: d, nombre }) }, h);
      }
      case "dispositivo_revocar": {
        const d = texto(cuerpo.dispositivo_id, 36);
        if (!d || !UUID.test(d)) throw new Fallo(400, "peticion");
        if (c.aal !== "aal2" && cuerpo.requiere_mfa === true) throw new Fallo(403, "reautenticar");
        await llamar(deps, "dispositivo_revocar", { uid, dispositivo: d, por: "usuario" });
        return json(204, null, h);
      }
      case "cerrar_otras":                      // «salir en todos menos aquí» y tras recuperar la contraseña
        return json(200, { cerradas: await llamar(deps, "cerrar_otras", { uid, actual: sesion }) }, h);
      case "eventos": {
        const desde = cuerpo.desde == null ? null : texto(cuerpo.desde, 40);
        if (desde !== null && isNaN(Date.parse(desde))) throw new Fallo(400, "peticion");
        const limite = Math.min(Math.max(Number(cuerpo.limite) || 50, 1), 100);
        return json(200, { eventos: await llamar(deps, "eventos", { uid, desde, limite }) }, h);
      }
      case "exportar":
        if (!reautenticado(c, ahoraSeg)) throw new Fallo(403, "reautenticar");
        return json(200, { datos: await llamar(deps, "exportar", { uid }) }, h);
      case "baja_pedir": {
        if (!reautenticado(c, ahoraSeg)) throw new Fallo(403, "reautenticar");
        if (deps.env.bajaDias == null) throw new Fallo(503, "pendiente_decision");
        const fin = await llamar(deps, "baja_pedir", { uid, dias: deps.env.bajaDias });
        return json(200, { baja_efectiva: fin }, h);
      }
      case "baja_cancelar":
        await llamar(deps, "baja_cancelar", { uid });
        return json(204, null, h);

      // ---- dos pasos (D-491)
      case "dos_pasos_estado": {
        const { data, error } = await deps.rpc("dos_pasos_estado", { uid, sesion });
        if (error && SIN_023.includes(String(error.code))) return json(200, { paso: "ok", disponible: false }, h);
        if (error || !data) throw new Fallo(500, "servidor");
        return json(200, { ...(data as Record<string, unknown>), disponible: true }, h);
      }
      case "consentir": {                       // «Permitir» al programa: con el código si la persona lo tiene
        const id = texto(cuerpo.authorization_id, 128);
        if (!id || !/^[A-Za-z0-9._~-]+$/.test(id) || typeof cuerpo.aprobar !== "boolean") throw new Fallo(400, "peticion");
        if (!deps.consentir) throw new Fallo(503, "servidor");
        const con023 = cuerpo.aprobar ? await puedeConsentir(deps, uid, sesion) : false;
        let r: { status: number; body: Record<string, unknown> };
        try {
          r = await deps.consentir(req.headers.get("Authorization")!.slice(7), id, cuerpo.aprobar);
        } catch {
          throw new Fallo(503, "servidor");
        }
        const url = r.body?.redirect_url ?? r.body?.redirect_to;
        if (r.status !== 200 || typeof url !== "string") throw new Fallo(r.status === 404 ? 404 : 400, "consentimiento");
        if (con023) await apuntarConsentimiento(deps, uid, sesion, url);
        return json(200, { redirect_url: url }, h);
      }
      case "autorizacion": {                    // la página «Permitir» pide aquí los datos de la petición del programa
        // Si ya lo permitió otra vez, Auth aprueba en este mismo GET y devuelve la vuelta al programa sin preguntar: el
        // «Permitir» tiene que quedar apuntado (con el código, si lo tiene) antes de enseñar esa vuelta (G1).
        const id = texto(cuerpo.authorization_id, 128);
        if (!id || !/^[A-Za-z0-9._~-]+$/.test(id)) throw new Fallo(400, "peticion");
        if (!deps.autorizacion) throw new Fallo(503, "servidor");
        const con023 = await puedeConsentir(deps, uid, sesion);
        let r: { status: number; body: Record<string, unknown> };
        try {
          r = await deps.autorizacion(req.headers.get("Authorization")!.slice(7), id);
        } catch {
          throw new Fallo(503, "servidor");
        }
        if (r.status !== 200) throw new Fallo(r.status === 404 ? 404 : 400, "consentimiento");
        const url = r.body?.redirect_url ?? r.body?.redirect_to;
        if (typeof url === "string") {
          if (con023) await apuntarConsentimiento(deps, uid, sesion, url);
          return json(200, { redirect_url: url }, h);
        }
        const cli = r.body?.client as Record<string, unknown> | undefined, us = r.body?.user as Record<string, unknown> | undefined;
        return json(200, { client: { name: typeof cli?.name === "string" ? cli.name : "" },
                           user: { email: typeof us?.email === "string" ? us.email : "" } }, h);
      }
      case "programa_vincular": {               // el programa, recién entrado por el navegador: enseña su código (G2)
        const k = texto(cuerpo.codigo, 512);
        if (!k || !/^[A-Za-z0-9._~-]{8,512}$/.test(k)) throw new Fallo(400, "peticion");
        await limitar(deps, "u:" + await deps.hmac(uid) + ":vincular", 20);
        const { data, error } = await deps.rpc("consentimiento_usar", { uid, sesion, huella: await deps.hmac("oauth|" + k) });
        if (error && SIN_023.includes(String(error.code))) return json(200, { vinculado: false, disponible: false }, h);
        if (error) throw new Fallo(500, "servidor");
        return json(200, { vinculado: data === true, disponible: true }, h);
      }
      case "codigos_nuevos": {                  // con el código recién puesto: se enseñan una vez
        if (c.aal !== "aal2") throw new Fallo(403, "reautenticar");
        await limitar(deps, "u:" + await deps.hmac(uid) + ":codigos", 10);
        const codigos = Array.from({ length: 10 }, codigoAlAzar);
        const huellas = await Promise.all(codigos.map((k) => deps.hmac("rec|" + uid + "|" + normalizarCodigo(k))));
        await llamar(deps, "codigos_guardar", { uid, huellas });
        await avisar(deps, uid, codigosNuevos);
        return json(200, { codigos }, h);
      }
      case "recuperar_con_codigo": {            // sin móvil: un código guardado; queda «poner_movil» en esta sesión
        const quitar = await quitarFactores(deps);
        if (paso === "poner_movil") {           // ya se usó: solo falta quitar el móvil viejo (reintento)
          try { await quitar(uid); } catch { throw new Fallo(503, "servidor"); }
          return json(200, { paso: "poner_movil" }, h);
        }
        await limitarCodigo(deps, req, uid);
        const k = normalizarCodigo(texto(cuerpo.codigo, 40) || "");
        if (!COD.test(k)) throw new Fallo(400, "peticion");
        const ok = await llamar(deps, "codigo_usar", { uid, sesion, huella: await deps.hmac("rec|" + uid + "|" + k) });
        if (ok !== true) throw new Fallo(401, "codigo_no_valido");
        try { await quitar(uid); } catch { throw new Fallo(503, "servidor"); }
        await avisar(deps, uid, (para) => sinMovil(para, "codigo"));
        return json(200, { paso: "poner_movil" }, h);
      }
      case "retirada_pedir": {                  // sin móvil ni códigos: en N días, con avisos para pararla
        if (!deps.correo || !deps.env.web) throw new Fallo(503, "sin_correo");
        await limitar(deps, "u:" + await deps.hmac(uid) + ":retirada", 3);
        const t = hexAlAzar(32);
        const fin = await llamar(deps, "retirada_pedir", { uid, sesion, huella_parar: await deps.hmac("parar|" + t) });
        const para = await llamar(deps, "correo_de", { uid });
        try {
          if (typeof para !== "string" || !para) throw new Error("sin correo");
          await deps.correo.enviar(retiradaPedida(para, String(fin), deps.env.web.replace(/\/+$/, "") +
            "/parar-retirada#t=" + t));
        } catch (e) {                           // sin el aviso no hay retirada (se apunta solo el motivo)
          console.error("retirada " + motivoFallo(e));
          await llamar(deps, "retirada_parar", { huella_parar: await deps.hmac("parar|" + t) });
          throw new Fallo(503, "sin_correo");
        }
        return json(200, { efectiva: fin }, h);
      }
      case "retirada_completar": {
        const quitar = await quitarFactores(deps);
        if (paso === "codigo" || paso === "recuperar") {
          const r = await llamar(deps, "retirada_completar", { uid, sesion });
          if (r === "pronto") throw new Fallo(409, "pronto");
          if (r === "otra_sesion") throw new Fallo(403, "otra_sesion");
          if (r !== "ok") throw new Fallo(404, "no_existe");
        }
        try { await quitar(uid); } catch { throw new Fallo(503, "servidor"); }
        await avisar(deps, uid, (para) => sinMovil(para, "retirada"));
        return json(200, { paso: "poner_movil" }, h);
      }
      case "retirada_parar": {                  // con el código puesto
        const r = await llamar(deps, "retirada_parar_mia", { uid });
        if (r === true) await avisar(deps, uid, retiradaParada);
        return json(200, { parada: r === true }, h);
      }
      default:
        throw new Fallo(400, "peticion");
    }
  } catch (e) {
    if (e instanceof Fallo) return json(e.status, { error: e.codigo, ...e.extra }, h);
    return json(500, { error: "servidor" }, h);  // sin el detalle: puede llevar datos
  }
}
