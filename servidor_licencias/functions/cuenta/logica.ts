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
  esperar?: (ms: number) => Promise<void>;      // para igualar el tiempo de los fallos; en pruebas, falso
  env: {
    origenes: string[];                         // orígenes permitidos (CORS); nunca «*»
    bajaDias: number | null;                    // plazo de la baja: lo decide David (ID-11); null = aún no
    cronSecreto: string | null;                 // para la acción programada «limpiar»
    sinConfirmarDias: number;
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
// «entrar»: [segundos, máximo] por correo y por IP. Con un atacante que prueba claves, la espera crece sola.
export const LIMITES_ENTRAR = {
  correo: [[900, 5], [3600, 10], [86400, 30]] as [number, number][],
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
  const fallos = Number(await llamar(deps, "limite_ver", { clave: kg, segundos: gseg }));
  if (!Number.isFinite(fallos)) throw new Fallo(503, "servidor");
  if (fallos >= gmax) {
    await igualar();
    throw new Fallo(429, "demasiadas");
  }
  const ip = ipFiable(req);
  const kc = "ent-c:" + await deps.hmac("correo|" + correo);
  if (ip) {
    const ki = "ent-i:" + await deps.hmac("ip|" + ip);
    for (const [seg, max] of LIMITES_ENTRAR.ip) {
      if (await llamar(deps, "limite", { clave: ki + ":" + seg, segundos: seg, maximo: max }) !== true) {
        throw new Fallo(429, "demasiadas");
      }
    }
  }
  for (const [seg, max] of LIMITES_ENTRAR.correo) {
    if (await llamar(deps, "limite", { clave: kc + ":" + seg, segundos: seg, maximo: max }) !== true) {
      throw new Fallo(429, "demasiadas");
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
    if (factores.some((f) => f && f.status === "verified")) {   // aal1 no basta: que entre por el navegador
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
    if (codigo !== "email_not_confirmed") {
      try { await llamar(deps, "limite", { clave: kg, segundos: gseg, maximo: gmax }); } catch { /* sigue */ }
    }
  }
  await igualar();
  if (codigo === "email_not_confirmed") throw new Fallo(403, "sin_confirmar");
  if (r.status === 429 || codigo === "over_request_rate_limit") throw new Fallo(429, "demasiadas");
  if (r.status === 400 || r.status === 401 || r.status === 422) throw new Fallo(401, "credenciales");
  throw new Fallo(503, "servidor");
}

function reautenticado(c: Claims, ahoraSeg: number): boolean {
  const ult = Math.max(0, ...(c.amr || []).map((a) => Number(a.timestamp) || 0));
  return ult > 0 && ahoraSeg - ult <= REAUTH_SEG;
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
      return json(200, { borrados, bajas, archivos, archivos_pendientes: rutas.length - archivos }, h);
    }

    if (accion === "entrar") return await entrar(req, cuerpo, deps, h);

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
      default:
        throw new Fallo(400, "peticion");
    }
  } catch (e) {
    if (e instanceof Fallo) return json(e.status, { error: e.codigo, ...e.extra }, h);
    return json(500, { error: "servidor" }, h);  // sin el detalle: puede llevar datos
  }
}
