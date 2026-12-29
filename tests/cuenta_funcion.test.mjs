// Pruebas de la lógica de la función «cuenta» (servidor_licencias/functions/cuenta/logica.ts) con Node, que ya
// ejecuta TypeScript quitando los tipos. Las funciones de `identidad` se simulan aquí (rpc falso) o, si se da
// PF_PG_CONTENEDOR, se llaman de verdad en el Postgres de Docker de tests/test_identidad_sql.py.
// Lo lanza tests/test_cuenta_funcion.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { LIMITES_ENTRAR, leerClaims, manejar } from "../servidor_licencias/functions/cuenta/logica.ts";

const U1 = "11111111-1111-4111-8111-111111111111";
const S1 = "22222222-2222-4222-8222-222222222222";
const U2 = "33333333-3333-4333-8333-333333333333";
const ORIGEN = "https://cuenta.phootflow.com";

const b64u = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const jwt = (c) => "Bearer " + b64u({ alg: "ES256" }) + "." + b64u(c) + ".firma";
const claims = (extra = {}) => ({ sub: U1, session_id: S1, role: "authenticated", aal: "aal1",
  amr: [{ method: "password", timestamp: Math.floor(Date.now() / 1000) - 60 }], ...extra });

function fakeDb() {
  const st = { activa: true, sesiones: new Set([S1]), llamadas: [], limites: {}, perfil: { id: U1, nombre: "" },
    dispositivos: {}, vencidas: [], cola: [], storageFalla: false };
  const rpc = async (fn, args) => {
    st.llamadas.push(fn);
    const err = (m) => ({ data: null, error: { code: "P0001", message: m } });
    switch (fn) {
      case "sesion_valida": return { data: st.sesiones.has(args.sesion) && args.uid === U1 && st.activa, error: null };
      case "sesion_existe": return { data: st.sesiones.has(args.sesion) && args.uid === U1, error: null };
      case "limite": st.limites[args.clave] = (st.limites[args.clave] || 0) + 1;
        return { data: st.limites[args.clave] <= args.maximo, error: null };
      case "limite_ver": return { data: st.limites[args.clave] || 0, error: null };
      case "tocar": return { data: null, error: null };
      case "segundo_paso": return st.sin023 ? { data: null, error: { code: "PGRST202", message: "x" } }
        : { data: st.paso ?? "ok", error: null };
      case "perfil": return { data: st.perfil, error: null };
      case "perfil_guardar":
        if ("estado" in args.datos) return err("campo_no_valido");
        Object.assign(st.perfil, args.datos); return { data: st.perfil, error: null };
      case "registrar_dispositivo": {
        const nuevo = !st.dispositivos[args.sesion];
        st.dispositivos[args.sesion] ??= "44444444-4444-4444-8444-444444444444";
        return { data: { dispositivo_id: st.dispositivos[args.sesion], nuevo }, error: null };
      }
      case "dispositivo_revocar": return args.dispositivo === U2 ? err("no_existe") : { data: null, error: null };
      case "perfil_publico": return { data: args.uid === U1 ? { id: U1 } : null, error: null };
      case "sin_confirmar": return { data: [U2], error: null };
      case "bajas_vencidas": return { data: st.vencidas, error: null };
      case "archivos_pendientes": return { data: st.cola.slice(0, args.n), error: null };
      case "archivos_borrados": st.cola = st.cola.filter((r) => !args.rutas.includes(r));
        return { data: args.rutas.length, error: null };
      case "alias_poner":
        if (args.alias === "admin" || args.alias === "de-otra") return err("alias_ocupado");
        if (args.alias === "tope") return err("alias_tope");
        if (args.alias && !/^[a-z0-9]+(-[a-z0-9]+)*$/.test(args.alias)) return err("alias_no_valido");
        return { data: args.alias || null, error: null };
      case "perfil_por_alias": return { data: args.alias === "ana" ? { id: U1, alias: "ana" } : null, error: null };
      case "baja_pedir": return { data: "2027-01-22T00:00:00Z", error: null };
      case "explota": return err("permission denied for table perfiles: a@b.c");
      default: return { data: [], error: null };
    }
  };
  const borrados = [];
  const deps = { rpc, verificar: async (t) => t.endsWith(".firma"), hmac: async (t) => "h" + Buffer.from(t).toString("hex").slice(0, 10), env: {
    origenes: [ORIGEN], bajaDias: null, cronSecreto: "cron-secreto", sinConfirmarDias: 7 },
  borrarUsuario: async (id) => { if (id === "falla") throw new Error("x"); borrados.push(id); },
  borrarArchivos: async (rutas) => { if (st.storageFalla) throw new Error("x"); return rutas.filter((r) => !r.includes("terca")); } };
  return { st, deps, borrados };
}

async function pedir(deps, cuerpo, { auth = jwt(claims()), origen = ORIGEN, metodo = "POST", cabeceras = {} } = {}) {
  const h = { "Content-Type": "application/json", ...cabeceras };
  if (auth) h.Authorization = auth;
  if (origen) h.Origin = origen;
  const r = await manejar(new Request("https://x.supabase.co/functions/v1/cuenta", {
    method: metodo, headers: h, body: metodo === "POST" ? (typeof cuerpo === "string" ? cuerpo : JSON.stringify(cuerpo)) : undefined,
  }), deps);
  const txt = await r.text();
  return { status: r.status, body: txt ? JSON.parse(txt) : null, headers: r.headers, txt };
}

test("perfil con sesión válida", async () => {
  const { deps, st } = fakeDb();
  const r = await pedir(deps, { accion: "perfil" });
  assert.equal(r.status, 200);
  assert.equal(r.body.perfil.id, U1);
  assert.ok(st.llamadas.includes("tocar"));
  assert.equal(r.headers.get("Access-Control-Allow-Origin"), ORIGEN);
  assert.equal(r.headers.get("Cache-Control"), "no-store");
});

test("sin token, token raro o de anon: 401", async () => {
  const { deps } = fakeDb();
  for (const auth of [null, "Bearer abc", "Basic x", jwt({ ...claims(), role: "anon" }), jwt({ ...claims(), sub: "x" }),
    jwt({ ...claims(), session_id: undefined })]) {
    const r = await pedir(deps, { accion: "perfil" }, { auth });
    assert.equal(r.status, 401, String(auth));
    assert.deepEqual(r.body, { error: "sin_sesion" });
  }
});

test("sesión cerrada: 401; cuenta inactiva: 403", async () => {
  const { deps, st } = fakeDb();
  st.activa = false;
  assert.equal((await pedir(deps, { accion: "perfil" })).body.error, "cuenta_inactiva");
  st.sesiones.clear();
  assert.equal((await pedir(deps, { accion: "perfil" })).status, 401);
});

test("cancelar la baja vale con la cuenta en baja", async () => {
  const { deps, st } = fakeDb();
  st.activa = false;
  assert.equal((await pedir(deps, { accion: "baja_cancelar" })).status, 204);
});

test("CORS: solo los orígenes de PhootFlow, nunca *", async () => {
  const { deps } = fakeDb();
  const r = await pedir(deps, { accion: "perfil" }, { origen: "https://malo.test" });
  assert.equal(r.headers.get("Access-Control-Allow-Origin"), null);
  const o = await pedir(deps, null, { metodo: "OPTIONS" });
  assert.equal(o.status, 204);
  assert.equal(o.headers.get("Access-Control-Allow-Origin"), ORIGEN);
});

test("cuerpo malo, enorme o acción desconocida: 400/413", async () => {
  const { deps } = fakeDb();
  assert.equal((await pedir(deps, "{no json")).status, 400);
  assert.equal((await pedir(deps, "[1]")).status, 400);
  assert.equal((await pedir(deps, { accion: "borrar_todo" })).status, 400);
  assert.equal((await pedir(deps, { accion: "x".repeat(20000) })).status, 413);
  assert.equal((await pedir(deps, null, { metodo: "GET" })).status, 405);
});

test("guardar perfil: campos no editables se rechazan", async () => {
  const { deps } = fakeDb();
  assert.equal((await pedir(deps, { accion: "perfil_guardar", datos: { nombre: "Ana" } })).body.perfil.nombre, "Ana");
  const r = await pedir(deps, { accion: "perfil_guardar", datos: { estado: "ACTIVE" } });
  assert.deepEqual([r.status, r.body.error], [400, "campo_no_valido"]);
  assert.equal((await pedir(deps, { accion: "perfil_guardar", datos: [] })).status, 400);
});

test("registrar dispositivo: idempotente, solo apps conocidas", async () => {
  const { deps } = fakeDb();
  const a = await pedir(deps, { accion: "registrar_dispositivo", tipo: "escritorio", app: "phootflow-desktop",
    version: "0.4", nombre: "PC", equipo_huella: "a".repeat(32) });
  const b = await pedir(deps, { accion: "registrar_dispositivo", tipo: "escritorio", app: "phootflow-desktop" });
  assert.equal(a.body.dispositivo_id, b.body.dispositivo_id);
  assert.deepEqual([a.body.nuevo, b.body.nuevo], [true, false]);
  assert.equal((await pedir(deps, { accion: "registrar_dispositivo", tipo: "escritorio", app: "otra" })).body.error,
    "app_desconocida");
  assert.equal((await pedir(deps, { accion: "registrar_dispositivo", tipo: "escritorio", app: "phootflow-desktop",
    equipo_huella: "NO" })).status, 400);
});

test("revocar lo de otro: 404", async () => {
  const { deps } = fakeDb();
  assert.equal((await pedir(deps, { accion: "dispositivo_revocar", dispositivo_id: U2 })).status, 404);
  assert.equal((await pedir(deps, { accion: "dispositivo_revocar", dispositivo_id: "x" })).status, 400);
});

test("límites contados en Postgres: 429", async () => {
  const { deps } = fakeDb();
  let ultimo;
  for (let i = 0; i < 12; i++) ultimo = await pedir(deps, { accion: "registrar_dispositivo", tipo: "escritorio",
    app: "phootflow-desktop" });
  assert.deepEqual([ultimo.status, ultimo.body.error], [429, "demasiadas"]);
});

test("baja y exportar: reautenticado y con el plazo de David", async () => {
  const { deps } = fakeDb();
  const viejo = jwt(claims({ amr: [{ method: "password", timestamp: Math.floor(Date.now() / 1000) - 3600 }] }));
  assert.equal((await pedir(deps, { accion: "baja_pedir" }, { auth: viejo })).body.error, "reautenticar");
  assert.equal((await pedir(deps, { accion: "exportar" }, { auth: viejo })).body.error, "reautenticar");
  const r = await pedir(deps, { accion: "baja_pedir" });
  assert.deepEqual([r.status, r.body.error], [503, "pendiente_decision"]);   // sin CUENTA_BAJA_DIAS
  deps.env.bajaDias = 30;
  assert.equal((await pedir(deps, { accion: "baja_pedir" })).status, 200);
});

test("perfil público sin sesión y limpiar con secreto", async () => {
  const { deps, borrados } = fakeDb();
  assert.equal((await pedir(deps, { accion: "perfil_publico", id: U1 }, { auth: null })).status, 200);
  assert.equal((await pedir(deps, { accion: "perfil_publico", id: U2 }, { auth: null })).status, 404);
  assert.equal((await pedir(deps, { accion: "limpiar" }, { auth: null })).status, 401);
  assert.equal((await pedir(deps, { accion: "limpiar" }, { cabeceras: { "X-Cron-Secreto": "no" } })).status, 401);
  const r = await pedir(deps, { accion: "limpiar" }, { cabeceras: { "X-Cron-Secreto": "cron-secreto" } });
  assert.deepEqual([r.status, r.body.borrados, borrados], [200, 1, [U2]]);
});

test("limpiar borra las bajas vencidas y vacía la cola de Storage", async () => {
  const { deps, st, borrados } = fakeDb();
  const cron = { cabeceras: { "X-Cron-Secreto": "cron-secreto" } };
  st.vencidas = [U1, "falla"];
  st.cola = ["fotos-perfil/u1/a.jpg", "fotos-perfil/u1/terca.jpg"];
  const r = await pedir(deps, { accion: "limpiar" }, cron);
  assert.deepEqual(r.body, { borrados: 1, bajas: 1, archivos: 1, archivos_pendientes: 1, avisos: 0 });
  assert.deepEqual(borrados, [U2, U1]);
  assert.deepEqual(st.cola, ["fotos-perfil/u1/terca.jpg"]);          // lo que Storage no quitó, se reintenta
  st.storageFalla = true;
  const r2 = await pedir(deps, { accion: "limpiar" }, cron);
  assert.deepEqual([r2.status, r2.body.archivos, st.cola.length], [200, 0, 1]);
});

test("alias: poner, ocupado sin decir por qué, tope y perfil por alias", async () => {
  const { deps } = fakeDb();
  assert.deepEqual((await pedir(deps, { accion: "alias_poner", alias: "ana-garcia" })).body, { alias: "ana-garcia" });
  assert.deepEqual((await pedir(deps, { accion: "alias_poner", alias: null })).body, { alias: null });
  for (const a of ["admin", "de-otra"]) {
    const r = await pedir(deps, { accion: "alias_poner", alias: a });
    assert.deepEqual([r.status, r.body], [409, { error: "alias_ocupado" }]);
  }
  assert.deepEqual((await pedir(deps, { accion: "alias_poner", alias: "tope" })).body, { error: "alias_tope" });
  const nv = await pedir(deps, { accion: "alias_poner", alias: "ana--" });
  assert.deepEqual([nv.status, nv.body.error], [400, "alias_no_valido"]);
  assert.equal((await pedir(deps, { accion: "alias_poner", alias: 7 })).status, 400);
  assert.equal((await pedir(deps, { accion: "alias_poner", alias: "a" }, { auth: null })).status, 401);
  assert.deepEqual((await pedir(deps, { accion: "perfil_por_alias", alias: "Ana" }, { auth: null })).body,
    { id: U1, alias: "ana" });
  assert.equal((await pedir(deps, { accion: "perfil_por_alias", alias: "oculta" }, { auth: null })).status, 404);
  assert.equal((await pedir(deps, { accion: "perfil_por_alias", alias: "a/../b" }, { auth: null })).status, 400);
});

test("un error de la base no se filtra", async () => {
  const { deps } = fakeDb();
  const orig = deps.rpc;
  deps.rpc = (fn, a) => orig(fn === "perfil" ? "explota" : fn, a);
  const r = await pedir(deps, { accion: "perfil" });
  assert.deepEqual([r.status, r.body], [500, { error: "servidor" }]);
  assert.ok(!r.txt.includes("a@b.c"));
});

test("leerClaims no falla con basura", () => {
  for (const x of [null, "", "Bearer", "Bearer a.b", "Bearer a.%%%.c", "Bearer a." + b64u("x") + ".c"]) {
    assert.ok(leerClaims(x) === null || typeof leerClaims(x) === "object");
  }
});

// ---- contra el Postgres de verdad (la 004 aplicada), si se da el contenedor
const PG = process.env.PF_PG_CONTENEDOR;
test("de verdad contra la 004 en Postgres", { skip: !PG && "sin PF_PG_CONTENEDOR" }, async () => {
  const psql = (sql) => execFileSync("wsl", ["-d", process.env.PF_WSL || "Ubuntu-24.04", "--", "docker", "exec", "-i",
    PG, "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose", "-At", "-q"], { input: sql, encoding: "utf8",
    stdio: ["pipe", "pipe", "pipe"] }).trim();
  const lit = (v) => v === null || v === undefined ? "null" : typeof v === "object"
    ? `'${JSON.stringify(v).replace(/'/g, "''")}'::jsonb` : typeof v === "number" ? String(v)
    : `'${String(v).replace(/'/g, "''")}'`;
  const rpc = async (fn, args) => {
    const a = Object.entries(args).map(([k, v]) => `${k} => ${lit(v)}`).join(", ");
    try {
      const out = psql(`select coalesce(to_jsonb(r), 'null'::jsonb) from (select identidad.${fn}(${a}) as r) x;`);
      const v = JSON.parse(out || "null");
      return { data: v, error: null };
    } catch (e) {
      // Lo que devolvería PostgREST: la función que no existe = PGRST202; un raise = P0001 con su mensaje.
      const m = /ERROR:\s+([0-9A-Z]{5}):\s+(.*)/.exec(String(e.stderr || ""));
      if (m && m[1] === "42883") return { data: null, error: { code: "PGRST202", message: "función que no existe" } };
      return { data: null, error: { code: m ? m[1] : "XX000", message: m ? m[2].trim() : "error" } };
    }
  };
  const uid = psql("insert into auth.users (email, email_confirmed_at) values ('fn-' || gen_random_uuid() || '@x.test', now()) returning id");
  const ses = psql(`insert into auth.sessions (user_id) values ('${uid}') returning id`);
  const deps = { rpc, verificar: async (t) => t.endsWith(".firma"), hmac: async (t) => "h" + Buffer.from(t).toString("hex").slice(0, 40), borrarUsuario: async () => {},
    borrarArchivos: async (r) => r,
    env: { origenes: [ORIGEN], bajaDias: null, cronSecreto: null, sinConfirmarDias: 7 } };
  const auth = jwt(claims({ sub: uid, session_id: ses }));
  const p = await pedir(deps, { accion: "perfil" }, { auth });
  assert.equal(p.status, 200, p.txt);
  assert.equal(p.body.perfil.estado, "ACTIVE");
  const g = await pedir(deps, { accion: "perfil_guardar", datos: { nombre: "Ana", publico: ["nombre_publico"] } }, { auth });
  assert.equal(g.body.perfil.nombre, "Ana", g.txt);
  assert.equal((await pedir(deps, { accion: "perfil_guardar", datos: { estado: "ACTIVE" } }, { auth })).body.error,
    "campo_no_valido");
  const d1 = await pedir(deps, { accion: "registrar_dispositivo", tipo: "escritorio", app: "phootflow-desktop", nombre: "PC" }, { auth });
  const d2 = await pedir(deps, { accion: "registrar_dispositivo", tipo: "escritorio", app: "phootflow-desktop", nombre: "PC" }, { auth });
  assert.equal(d1.body.dispositivo_id, d2.body.dispositivo_id, d1.txt);
  const s = await pedir(deps, { accion: "sesiones" }, { auth });
  assert.equal(s.body.sesiones.length, 1);
  assert.equal(s.body.sesiones[0].actual, true);
  const al = "fn" + uid.slice(0, 8);
  assert.deepEqual((await pedir(deps, { accion: "alias_poner", alias: al }, { auth })).body, { alias: al });
  assert.equal((await pedir(deps, { accion: "alias_poner", alias: "admin" }, { auth })).status, 409);
  assert.equal((await pedir(deps, { accion: "perfil_por_alias", alias: al }, { auth: null })).body.id, uid);
  assert.equal((await pedir(deps, { accion: "dispositivo_revocar", dispositivo_id: d1.body.dispositivo_id }, { auth })).status, 204);
  assert.equal((await pedir(deps, { accion: "perfil" }, { auth })).status, 401);   // su sesión ya no existe
  // Lo que esta base tenga de la 020 y la 023: sin ellas, la función se aparta con un error claro, nunca un 500.
  const tiene = (f) => psql(`select to_regprocedure('identidad.${f}') is not null`) === "t";
  const ses2 = psql(`insert into auth.sessions (user_id) values ('${uid}') returning id`);
  const auth2 = jwt(claims({ sub: uid, session_id: ses2 }));
  const e = await pedir(deps, { accion: "dos_pasos_estado" }, { auth: auth2 });
  assert.equal(e.status, 200, e.txt);
  if (!tiene("dos_pasos_estado(uuid,uuid)")) assert.deepEqual(e.body, { paso: "ok", disponible: false });
  deps.entrar = async () => ({ status: 400, body: { error_code: "invalid_credentials" } });
  deps.esperar = async () => {};
  const mal = await pedir(deps, { accion: "entrar", correo: "x@y.test", contrasena: "no" },
    { auth: null, cabeceras: { "cf-connecting-ip": "1.2.3.4" } });
  if (tiene("limite_ver(text,integer)")) assert.equal(mal.status, 401, mal.txt);
  else assert.deepEqual([mal.status, mal.body], [409, { error: "entrar_no_disponible" }]);
});

test("un token con la firma falsa no entra, aunque la plataforma lo haya dejado pasar", async () => {
  const { deps, st } = fakeDb();
  const falso = jwt(claims()).replace(/\.firma$/, ".otra");
  for (const accion of ["perfil", "exportar", "baja_pedir", "baja_cancelar"]) {
    const r = await pedir(deps, { accion }, { auth: falso });
    assert.equal(r.status, 401);
    assert.equal(r.body.error, "sin_sesion");
  }
});

// ---- «entrar» con correo y contraseña (D-466)
const CLAVE = "contraseña-de-prueba";
function conAuth(extra = {}) {
  const base = fakeDb();
  const esperas = [];
  let t = 1_000_000;
  const vistos = [];
  base.deps.ahora = () => t;
  base.deps.esperar = async (ms) => { esperas.push(ms); t += ms; };
  base.deps.cerrar = async (tok) => { vistos.push("cerrar:" + tok); };
  base.deps.entrar = async (correo, clave) => {
    vistos.push(correo);
    t += 40;                                                   // lo que tarda Auth
    if (extra.cae) throw new Error("red " + clave);
    if (correo === "sin@confirmar.test") return { status: 400, body: { error_code: "email_not_confirmed" } };
    if (correo !== "ana@ejemplo.test" || clave !== CLAVE) return { status: 400, body: { error_code: "invalid_credentials" } };
    const user = { id: U1, email: correo, email_confirmed_at: "2026-12-01T10:00:00Z", user_metadata: { nombre_publico: "Ana" },
      app_metadata: { secreto: 1 }, factors: extra.mfa ? [{ status: "verified" }] : [] };
    return { status: 200, body: { access_token: "acc", refresh_token: "ref", expires_in: 3600, token_type: "bearer", user } };
  };
  return { ...base, esperas, vistos };
}
const entrarCon = (deps, correo, clave, ip = "1.2.3.4", cabeceras = null) =>
  pedir(deps, { accion: "entrar", correo, contrasena: clave },
    { auth: null, cabeceras: cabeceras || { "cf-connecting-ip": ip, "x-forwarded-for": ip } });

test("entrar: cambiar de IP y de correo en cada intento acaba en «demasiadas» (tope global de fallos)", async () => {
  const { deps, st, vistos } = conAuth();
  const { createHash } = await import("node:crypto");
  deps.hmac = async (t) => createHash("sha256").update(t).digest("hex");       // el falso corto juntaba correos
  const [, max] = LIMITES_ENTRAR.global;
  for (let i = 0; i < 3; i++) assert.equal((await entrarCon(deps, "ana@ejemplo.test", CLAVE)).status, 200);  // no gastan
  let ultimo;
  for (let i = 0; i < max + 5; i++) {
    const falsa = `10.0.${i >> 8}.${i & 255}`;                                 // la cabecera que pone el cliente
    ultimo = await entrarCon(deps, `persona${i}@ejemplo.test`, "123456", null, { "x-forwarded-for": `${falsa}, 9.9.9.9` });
    if (ultimo.status === 429) break;
    assert.equal(ultimo.status, 401);
  }
  assert.equal(ultimo.status, 429);
  assert.equal(ultimo.body.error, "demasiadas");
  const probadas = vistos.filter((c) => c.startsWith("persona")).length;
  assert.equal(probadas, max);                                                 // pasado el tope, Auth ni se llama
  const ips = new Set(Object.keys(st.limites).filter((k) => k.startsWith("ent-i:")).map((k) => k.split(":")[1]));
  assert.equal(ips.size, 1);                                                   // solo la de Cloudflare; la falsa no se usa
  assert.equal((await entrarCon(deps, "ana@ejemplo.test", CLAVE)).status, 429);   // también para quien acierta
});

test("entrar: correo y contraseña bien da la sesión y nada más", async () => {
  const { deps } = conAuth();
  const r = await entrarCon(deps, " Ana@Ejemplo.test ", CLAVE);
  assert.equal(r.status, 200);
  assert.equal(r.body.access_token, "acc");
  assert.equal(r.body.user.id, U1);
  assert.equal(r.body.user.app_metadata, undefined);
  assert.ok(!r.txt.includes(CLAVE));
});

test("entrar: correo que no existe y contraseña mal responden igual y no antes del mínimo", async () => {
  const a = conAuth(), b = conAuth();
  const mal = await entrarCon(a.deps, "ana@ejemplo.test", "otra");
  const nadie = await entrarCon(b.deps, "nadie@ejemplo.test", CLAVE);
  assert.equal(mal.status, 401);
  assert.deepEqual(mal.body, { error: "credenciales" });
  assert.deepEqual(nadie.body, mal.body);
  for (const x of [a, b]) assert.ok(x.esperas[0] + 40 >= 900, String(x.esperas));
  assert.ok(!mal.txt.includes("otra") && !nadie.txt.includes(CLAVE));
});

test("entrar: sin confirmar, segundo factor y Auth caído se dicen aparte, sin la contraseña", async () => {
  let r = await entrarCon(conAuth().deps, "sin@confirmar.test", CLAVE);
  assert.deepEqual([r.status, r.body.error], [403, "sin_confirmar"]);
  const m = conAuth({ mfa: true });
  r = await entrarCon(m.deps, "ana@ejemplo.test", CLAVE);
  assert.deepEqual([r.status, r.body.error], [403, "segundo_factor"]);
  assert.ok(m.vistos.includes("cerrar:acc"));                  // la sesión a medias se cierra
  r = await entrarCon(conAuth({ cae: true }).deps, "ana@ejemplo.test", CLAVE);
  assert.deepEqual([r.status, r.body.error], [503, "servidor"]);
  assert.ok(!r.txt.includes(CLAVE));
});

// ---- el código del móvil en el programa (D-491, trozo C)
function conCodigo() {
  const m = conAuth({ mfa: true });
  m.deps.entrar = async (correo, clave) => {
    if (correo !== "ana@ejemplo.test" || clave !== CLAVE) return { status: 400, body: { error_code: "invalid_credentials" } };
    const user = { id: U1, email: correo, email_confirmed_at: "2026-12-01T10:00:00Z", user_metadata: {},
      factors: [{ id: "fac-1", factor_type: "totp", status: "verified" }] };
    return { status: 200, body: { access_token: "acc-sin-codigo", refresh_token: "ref-sin-codigo", expires_in: 3600, user } };
  };
  const intentos = [];
  m.deps.verificarCodigo = async (token, factor, codigo) => {
    intentos.push([token, factor, codigo]);
    if (codigo !== "123456") return { status: 422, body: { error_code: "mfa_verification_failed" } };
    return { status: 200, body: { access_token: "acc-con-codigo", refresh_token: "ref-con-codigo", expires_in: 3600,
      user: { id: U1, email: "ana@ejemplo.test", email_confirmed_at: "2026-12-01T10:00:00Z", user_metadata: {} } } };
  };
  return { ...m, intentos };
}
const codigoCon = (deps, vale, codigo) => pedir(deps, { accion: "entrar_codigo", vale, codigo }, { auth: null });

test("entrar con móvil puesto: un vale cifrado, nunca una sesión", async () => {
  const m = conCodigo();
  const r = await entrarCon(m.deps, "ana@ejemplo.test", CLAVE);
  assert.equal(r.status, 200);
  assert.equal(r.body.paso, "codigo");
  assert.equal(r.body.access_token, undefined);
  assert.ok(!r.txt.includes("acc-sin-codigo") && !r.txt.includes("ref-sin-codigo") && !r.txt.includes("fac-1"));
  assert.match(r.body.vale, /^v1\./);
  assert.ok(!m.vistos.includes("cerrar:acc-sin-codigo"));          // sigue viva para subirla con el código
});

test("entrar_codigo: bien da la sesión con el código; mal, ni sesión ni pista", async () => {
  const m = conCodigo();
  const vale = (await entrarCon(m.deps, "ana@ejemplo.test", CLAVE)).body.vale;
  let r = await codigoCon(m.deps, vale, "000000");
  assert.deepEqual([r.status, r.body.error], [401, "codigo_mal"]);
  r = await codigoCon(m.deps, vale, " 123 456 ");
  assert.equal(r.status, 200);
  assert.equal(r.body.access_token, "acc-con-codigo");
  assert.deepEqual(m.intentos.at(-1), ["acc-sin-codigo", "fac-1", "123456"]);
  for (const c of ["12345", "abcdef", "", null]) assert.equal((await codigoCon(m.deps, vale, c)).status, 400);
});

test("G7: un vale da una sola sesión: el mismo vale y el mismo código no dan otra", async () => {
  const m = conCodigo();
  const { createHash } = await import("node:crypto");
  m.deps.hmac = async (t) => createHash("sha256").update(t).digest("hex");
  const vale = (await entrarCon(m.deps, "ana@ejemplo.test", CLAVE)).body.vale;
  assert.equal((await codigoCon(m.deps, vale, "123456")).status, 200);
  const otra = await codigoCon(m.deps, vale, "123456");
  assert.deepEqual([otra.status, otra.body.error], [401, "vale_caducado"]);
  assert.equal(m.intentos.length, 1);                              // ni se pregunta a Auth
  // un vale nuevo (con la contraseña otra vez) sí
  const v2 = (await entrarCon(m.deps, "ana@ejemplo.test", CLAVE)).body.vale;
  assert.equal((await codigoCon(m.deps, v2, "123456")).status, 200);
});

test("entrar_codigo: un vale tocado, de otro secreto o caducado no vale", async () => {
  const m = conCodigo();
  const vale = (await entrarCon(m.deps, "ana@ejemplo.test", CLAVE)).body.vale;
  const tocado = vale.slice(0, -2) + (vale.endsWith("A") ? "BB" : "AA");
  assert.deepEqual([(await codigoCon(m.deps, tocado, "123456")).body.error], ["vale"]);
  const otro = conCodigo();
  otro.deps.hmac = async (t) => "f".repeat(64) + t.length;
  assert.equal((await codigoCon(otro.deps, vale, "123456")).body.error, "vale");
  const ahora = m.deps.ahora();
  m.deps.ahora = () => ahora + 6 * 60_000;
  const r = await codigoCon(m.deps, vale, "123456");
  assert.deepEqual([r.status, r.body.error], [401, "vale_caducado"]);
  assert.ok(m.vistos.includes("cerrar:acc-sin-codigo"));           // la sesión sin código se cierra
  assert.equal(m.intentos.length, 0);                               // ni se llegó a Auth
});

test("entrar_codigo: como mucho 5 intentos por cuenta en 5 minutos", async () => {
  const m = conCodigo();
  const vale = (await entrarCon(m.deps, "ana@ejemplo.test", CLAVE)).body.vale;
  for (let i = 0; i < 5; i++) assert.equal((await codigoCon(m.deps, vale, "00000" + i)).status, 401);
  assert.equal((await codigoCon(m.deps, vale, "123456")).status, 429);
});

test("entrar: límites por correo y por IP, contados con HMAC", async () => {
  const { deps, st } = conAuth();
  const { createHash } = await import("node:crypto");
  deps.hmac = async (t) => createHash("sha256").update(t).digest("hex");
  for (let i = 0; i < 5; i++) assert.equal((await entrarCon(deps, "ana@ejemplo.test", "mal" + i, "9.9.9.9")).status, 401);
  assert.equal((await entrarCon(deps, "ana@ejemplo.test", CLAVE, "9.9.9.9")).status, 429);     // desde esa IP, no
  assert.ok(Object.keys(st.limites).every((k) => !k.includes("ana@") && !k.includes("9.9.9")));
  // G5: saber el correo de alguien no le deja fuera: la dueña, desde su IP y con su clave, entra
  assert.equal((await entrarCon(deps, "ana@ejemplo.test", CLAVE, "1.1.1.1")).status, 200);
  for (let i = 0; i < 5; i++) await entrarCon(deps, "ana@ejemplo.test", "mal" + i, "2.2.2." + i);   // desde muchas IP
  assert.equal((await entrarCon(deps, "ana@ejemplo.test", CLAVE, "1.1.1.1")).status, 200);
  assert.equal((await entrarCon(deps, "ana@ejemplo.test", CLAVE, "1.1.1.1")).status, 200);   // y acertar no gasta
  // quien reparte muchos fallos por muchas IP sí acaba en el tope alto del correo
  const [[, alto]] = LIMITES_ENTRAR.correo;
  for (let i = 0; i < alto; i++) await entrarCon(deps, "ana@ejemplo.test", "mal", "3.3." + Math.floor(i / 250) + "." + (i % 250));
  assert.equal((await entrarCon(deps, "ana@ejemplo.test", CLAVE, "1.1.1.1")).status, 429);
  const o = conAuth();
  for (let i = 0; i < 20; i++) await entrarCon(o.deps, `p${i}@ejemplo.test`, "x", "5.5.5.5");
  assert.equal((await entrarCon(o.deps, "ana@ejemplo.test", CLAVE, "5.5.5.5")).status, 429);
});

test("entrar: petición mal formada", async () => {
  const { deps, vistos } = conAuth();
  assert.equal((await entrarCon(deps, "no-es-correo", CLAVE)).status, 400);
  assert.equal((await entrarCon(deps, "ana@ejemplo.test", "")).status, 400);
  assert.equal((await entrarCon(deps, "ana@ejemplo.test", "x".repeat(300))).status, 400);
  assert.deepEqual(vistos, []);
});
