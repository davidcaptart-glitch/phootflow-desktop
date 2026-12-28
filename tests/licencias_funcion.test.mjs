// Pruebas de la función «licencias» (servidor_licencias/functions/licencias/logica.ts) con Node, que ejecuta
// TypeScript quitando los tipos. Sin base: lo que se decide antes de tocarla. Con PF_PG_CONTENEDOR (el Postgres de
// Docker con la 001…014, tests/licencias_pg.py): los dos caminos, con la clave y con la cuenta (fase 5, D-290).
// Lo lanza tests/test_licencias_funcion.py.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { generateKeyPairSync, sign, verify } from "node:crypto";
import { manejar } from "../servidor_licencias/functions/licencias/logica.ts";
import { manejar as admin } from "../servidor_licencias/functions/admin/logica.ts";

const PG = process.env.PF_PG_CONTENEDOR;
const VERSION = "9.9.9";
const { privateKey, publicKey } = generateKeyPairSync("ed25519");
const b64u = (o) => Buffer.from(typeof o === "string" ? o : JSON.stringify(o)).toString("base64url");
const hex = () => Array.from({ length: 64 }, () => "0123456789abcdef"[Math.floor(Math.random() * 16)]).join("");

function leer(token) {
  const [p, f] = token.split(".");
  assert.ok(verify(null, Buffer.from(p), publicKey, Buffer.from(f, "base64url")), "firma");
  return JSON.parse(Buffer.from(p, "base64url").toString());
}

// Auth simulado: el «jwt» de las pruebas es cabecera.cuerpo.firma, y solo vale con firma «buena».
function jwtDe(uid, sesion, firma = "buena") {
  return b64u({ alg: "ES256" }) + "." + b64u({ sub: uid, session_id: sesion, role: "authenticated" }) + "." + firma;
}
async function usuario(jwt) {
  const [, c, f] = jwt.split(".");
  if (f !== "buena") return null;
  const x = JSON.parse(Buffer.from(c, "base64url").toString());
  return { uid: x.sub, sesion: x.session_id };
}

const pedir = async (deps, cuerpo, auth) => {
  const r = await manejar(new Request("https://x/licencias", { method: "POST", body: JSON.stringify(cuerpo),
    headers: { "Content-Type": "application/json", ...(auth ? { Authorization: auth } : {}) } }), deps);
  return { status: r.status, body: await r.json() };
};

// ------------------------------------------------------------------------------- sin base
const sinBase = {
  rpc: async () => { throw new Error("no debería llamar a la base"); },
  usuario, firmar: async () => "", clavePublica: async () => "abc",
};

test("peticiones que no valen y la cuenta sin sesión", async () => {
  assert.deepEqual(await pedir(sinBase, { accion: "clave_publica" }), { status: 200, body: { clave_publica: "abc" } });
  assert.equal((await pedir(sinBase, { clave: "PF-X", huella: "no" })).status, 400);
  assert.equal((await pedir(sinBase, { accion: "otra", huella: hex() })).status, 400);
  assert.equal((await pedir(sinBase, { accion: "cuenta", huella: hex() })).body.error, "sin_sesion");
  const mala = "Bearer " + jwtDe("00000000-0000-4000-8000-000000000000", "00000000-0000-4000-8000-000000000001", "mala");
  assert.equal((await pedir(sinBase, { accion: "cuenta", huella: hex() }, mala)).status, 401);
  assert.equal((await pedir(sinBase, { accion: "cuenta", huella: hex(), producto: "pro" }, mala)).status, 400);
});

// ------------------------------------------------------------------------------- con la base
class Conexion {
  constructor(contenedor) {
    this.p = spawn("wsl", ["-d", process.env.PF_WSL || "Ubuntu-24.04", "--", "docker", "exec", "-i", contenedor,
      "psql", "-U", "postgres", "-At", "-q"], { stdio: ["pipe", "pipe", "pipe"] });
    this.p.stdout.setEncoding("utf8");
    this.p.stderr.setEncoding("utf8");
    this.salida = "";
    this.errores = "";
    this.cola = [];
    this.p.stdout.on("data", (d) => { this.salida += d; this.repartir(); });
    this.p.stderr.on("data", (d) => { this.errores += d; });
    this.p.on("exit", () => { this.muerta = true; for (const r of this.cola.splice(0)) r(null); });
  }
  repartir() {
    let i;
    while ((i = this.salida.indexOf("__FIN__\n")) >= 0) {
      const out = this.salida.slice(0, i).replace(/\r/g, "").trim();
      this.salida = this.salida.slice(i + 8);
      this.cola.shift()(out);
    }
  }
  orden(sql) {
    if (this.muerta) return Promise.resolve(null);
    return new Promise((res) => {
      this.cola.push(res);
      this.p.stdin.write(sql.trim().replace(/;\s*$/, "") + ";\n\\echo __FIN__\n");
    });
  }
  cerrar() { this.p.stdin.end(); }
}
let db = null;
const psql = async (sql) => {
  const antes = db.errores.length;
  const out = await db.orden(sql);
  if (out === null) throw new Error("psql se ha cerrado: " + db.errores.slice(-300));
  const err = db.errores.slice(antes);
  if (/ERROR:/.test(err)) throw new Error(err);
  return out;
};
const lit = (v) => v === null || v === undefined ? "null" : typeof v === "object"
  ? `'${JSON.stringify(v).replace(/'/g, "''")}'::jsonb` : typeof v === "number" || typeof v === "boolean" ? String(v)
  : `'${String(v).replace(/'/g, "''")}'`;
const filas = async (sql) => JSON.parse(await psql(`select coalesce(jsonb_agg(to_jsonb(x)), '[]') from (${sql}) x`));

const conBase = {
  rpc: async (fn, args) => {
    const a = Object.entries(args).map(([k, v]) => `${k} => ${lit(v)}`).join(", ");
    const q = `select coalesce(to_jsonb(r), 'null'::jsonb) from (select ${fn}(${a}) as r) x`;
    const r = JSON.parse(await psql(`select prueba.llamar(${lit(q)})`));
    if ("error" in r) return { data: null, error: { code: /function .+ does not exist/.test(r.error) ? "42883" : "P0001", message: r.error } };
    return { data: r.data, error: null };
  },
  licencia: async (por) => {
    const f = await filas(`select * from public.licencias where ${por.id ? `id = ${lit(por.id)}` : `clave = ${lit(por.clave)}`}`);
    return { data: f[0] ?? null, error: null };
  },
  equipos: async (l) => ({ data: await filas(`select id, huella, nombre from public.equipos where licencia_id = ${lit(l)}`),
    error: null }),
  equipoActualizar: async (id, c) => psql(`update public.equipos set ultima = ${lit(c.ultima)}, nombre = ${lit(c.nombre)},
    version = ${lit(c.version)} where id = ${lit(id)}`),
  equipoInsertar: async (f) => psql(`insert into public.equipos (licencia_id, huella, nombre, version) values
    (${lit(f.licencia_id)}, ${lit(f.huella)}, ${lit(f.nombre)}, ${lit(f.version)})`),
  contrataciones: async (l) => ({ data: await filas(`select id, producto, composicion_id, estado, inicio, fin_periodo,
    gracia_hasta from public.contrataciones where licencia_id = ${lit(l)}`), error: null }),
  concesiones: async (l) => ({ data: await filas(`select id, derecho, desde, hasta, motivo from public.concesiones
    where licencia_id = ${lit(l)}`), error: null }),
  catalogo: async () => {
    const cat = { productos: {}, composiciones: {}, compatibles: {} };
    for (const r of await filas("select codigo, categoria from public.productos")) cat.productos[r.codigo] = r;
    for (const r of await filas("select id, producto, version, derechos from public.composiciones")) {
      cat.composiciones[r.id] = r;
    }
    for (const r of await filas("select workspace, producto from public.workspace_compatibles")) {
      (cat.compatibles[r.workspace] ??= []).push(r.producto);
    }
    return cat;
  },
  firmar: async (t) => sign(null, Buffer.from(t), privateKey).toString("base64url"),
  clavePublica: async () => "",
  usuario,
};

after(() => db?.cerrar());
const conPg = { skip: !PG && "sin PF_PG_CONTENEDOR" };

before(async () => {
  if (!PG) return;
  db = new Conexion(PG);
  await psql(`create schema if not exists prueba`);
  await psql(`create or replace function prueba.llamar(q text) returns jsonb language plpgsql as $f$
    declare r jsonb; begin execute q into r; return jsonb_build_object('data', r);
    exception when others then return jsonb_build_object('error', sqlerrm); end $f$`);
});

async function persona(confirmada = true) {
  const uid = await psql(`insert into auth.users (email, encrypted_password, email_confirmed_at) values
    ('${Math.random().toString(36).slice(2)}@ejemplo.test', 'x', ${confirmada ? "now()" : "null"}) returning id`);
  const sesion = await psql(`insert into auth.sessions (user_id) values ('${uid}') returning id`);
  return { uid, auth: "Bearer " + jwtDe(uid, sesion) };
}
const entrar = (yo, huella, huella2, prueba = false, version = VERSION) =>
  pedir(conBase, { accion: "cuenta", huella, huella2, nombre: "PC de prueba", version, prueba }, yo.auth);
// `inicio` una hora atrás: el reloj del contenedor puede ir unos segundos por delante del de Windows.
const contratar = (lic, producto) => psql(`insert into public.contrataciones (licencia_id, producto, composicion_id,
  origen, inicio) select '${lic}', '${producto}', id, 'manual', now() - interval '1 hour' from public.composiciones
  where producto = '${producto}' order by version desc limit 1`);

test("con la clave, como siempre, y la placa se rellena sola", conPg, async () => {
  const clave = await psql(`insert into public.licencias (clave, max_equipos) values (licencia.nueva_clave(), 1)
    returning clave`);
  const lid = await psql(`select id from public.licencias where clave = '${clave}'`);
  await contratar(lid, "PF-PHO");
  const h1 = hex(), h2 = hex();
  const r = await pedir(conBase, { clave: clave.toLowerCase(), huella: h1, huella2: h2, nombre: "PC", version: VERSION });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.deepEqual(Object.keys(r.body).sort(), ["estado", "token"]);
  const t = leer(r.body.token);
  assert.equal(t.v, 2);
  assert.equal(t.via, undefined);
  assert.ok("environment.events.access" in t.derechos);
  assert.equal(t.uso.gratuita, false);
  assert.equal(await psql(`select huella2 from public.equipos where huella = '${h1}'`), h2);
  const otro = await pedir(conBase, { clave, huella: hex(), nombre: "Otro", version: VERSION });
  assert.equal(otro.status, 409);                                    // con la clave, el límite sigue siendo un error
  assert.equal((await pedir(conBase, { clave: "PF-NO-EXISTE", huella: h1 })).status, 404);
});

test("con la cuenta: prueba una vez por PC, luego la gratuita, que no ocupa sitio", conPg, async () => {
  const yo = await persona();
  const h1 = hex(), h2 = hex();
  const a = await entrar(yo, h1, h2, true);
  assert.equal(a.status, 200, JSON.stringify(a.body));
  assert.deepEqual([a.body.modo, a.body.prueba, a.body.motivo], ["completo", "empezada", null]);
  const ta = leer(a.body.token);
  assert.deepEqual([ta.via, ta.modo, ta.uso.gratuita, ta.huella], ["cuenta", "completo", false, h1]);
  assert.ok("environment.fashion.access" in ta.derechos);

  const b = await entrar(yo, h1, h2);                                 // el mismo PC otro día
  assert.deepEqual([b.body.modo, b.body.prueba], ["completo", null]);

  const c = await entrar(yo, hex(), hex(), true);                     // otro PC de la cuenta: la prueba no se reparte
  assert.deepEqual([c.body.modo, c.body.prueba], ["gratuita", "prueba_usada"]);
  const tc = leer(c.body.token);
  assert.deepEqual([tc.uso.gratuita, Object.keys(tc.derechos).length], [true, 0]);

  const otra = await persona();                                       // otra cuenta en el primer PC (formateado)
  const d = await entrar(otra, hex(), h2, true);
  assert.deepEqual([d.body.modo, d.body.prueba], ["gratuita", "prueba_usada_equipo"]);
  assert.equal(await psql(`select count(*) from public.equipos e join public.licencias l on l.id = e.licencia_id
    where l.cuenta_id = '${otra.uid}'`), "0");
});

test("con la cuenta: la de pago llena deja el PC de más en la gratuita, sin error", conPg, async () => {
  const yo = await persona();
  const lid = await psql(`insert into public.licencias (clave, max_equipos, cuenta_id, origen) values
    (licencia.nueva_clave(), 2, '${yo.uid}', 'web') returning id`);
  await contratar(lid, "PF-ALL");
  const r = [];
  for (let i = 0; i < 3; i++) r.push((await entrar(yo, hex(), hex())).body);
  assert.deepEqual(r.map((x) => [x.modo, x.motivo]),
    [["completo", null], ["completo", null], ["gratuita", "limite_equipos"]]);
  assert.equal(leer(r[2].token).uso.gratuita, true);
  assert.equal(await psql(`select count(*) from public.equipos where licencia_id = '${lid}'`), "2");
});

test("con la cuenta: versión antigua, cuenta sin confirmar y sesión cerrada", conPg, async () => {
  const yo = await persona();
  assert.deepEqual((await entrar(yo, hex(), null, false, "0.1.0")).body.error, "actualizar");
  const baja = await persona();                    // cuenta suspendida: fuera (IDENTITY le cierra además las sesiones)
  await psql(`update public.perfiles set estado = 'SUSPENDED' where id = '${baja.uid}'`);
  assert.ok(["cuenta_inactiva", "sin_sesion"].includes((await entrar(baja, hex())).body.error));
  const cerrada = await persona();
  await psql(`delete from auth.sessions where user_id = '${cerrada.uid}'`);
  assert.equal((await entrar(cerrada, hex())).status, 401);
});

test("backoffice: ver las pruebas de un PC y darle otra (con motivo, auditado)", conPg, async () => {
  const yo = await persona();
  const h1 = hex(), h2 = hex();
  await entrar(yo, h1, h2, true);
  const quien = await persona();
  // el backoffice pide doble factor: un jwt con aal2 (y su firma, que admin comprueba con `verificar`)
  const sesion = await psql(`select id from auth.sessions where user_id = '${quien.uid}'`);
  const jefe = {};
  jefe.auth = "Bearer " + b64u({ alg: "ES256" }) + "." + b64u({ sub: quien.uid, session_id: sesion,
    role: "authenticated", aal: "aal2", amr: [{ method: "totp", timestamp: Math.floor(Date.now() / 1000) }] }) + ".buena";
  await psql(`insert into public.admin_roles (usuario_id, rol, dado_por) values ('${quien.uid}', 'soporte', 'prueba')`);
  const da = { rpc: conBase.rpc, proveedor: null, hmac: async (t) => "h" + t, verificar: async (t) => t.endsWith(".buena"),
    env: { origenes: [] } };
  const mandar = async (cuerpo) => {
    const r = await admin(new Request("https://x/admin", { method: "POST", headers: { Authorization: jefe.auth },
      body: JSON.stringify(cuerpo) }), da);
    return { status: r.status, body: await r.json() };
  };
  const eq = await psql(`select e.id from public.equipos e where e.huella = '${h1}'`);
  assert.match(eq, /^[0-9a-f-]{36}$/, "el PC de la prueba ocupa su sitio en equipos");
  const l = await mandar({ accion: "pruebas", equipo: eq });
  assert.equal(l.status, 200, JSON.stringify(l.body));
  assert.deepEqual(l.body.pruebas.map((x) => x.bloquea), [true]);
  const prueba = l.body.pruebas[0].prueba;
  assert.equal((await mandar({ accion: "prueba_reabrir", prueba })).body.error, "falta_motivo");
  const r = await mandar({ accion: "prueba_reabrir", prueba, motivo: "Le cambiaron la placa en garantía" });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal((await mandar({ accion: "prueba_reabrir", prueba, motivo: "otra vez lo mismo" })).body.error,
    "ya_reabierta");
  assert.equal(await psql(`select count(*) from public.admin_auditoria where objeto = 'prueba:${prueba}'`), "1");
  // ese PC, con otra cuenta, ya puede probar
  await psql(`update public.concesiones set hasta = now() - interval '1 day' where motivo = 'prueba'
    and licencia_id = (select licencia_id from public.pruebas where id = '${prueba}')`);
  const otra = await persona();
  assert.equal((await entrar(otra, h1, h2, true)).body.prueba, "empezada");
});

test("el reloj de la base va por delante del de la función: la prueba recién empezada vale ya", conPg, async () => {
  for (const atras of [60_000, 1_000]) {           // la función 60 s y 1 s por detrás de Postgres
    const deps = { ...conBase, ahora: () => Date.now() - atras };
    const yo = await persona();
    const h1 = hex();
    const r = await pedir(deps, { accion: "cuenta", huella: h1, huella2: hex(), nombre: "PC", version: VERSION,
      prueba: true }, yo.auth);
    assert.equal(r.status, 200, JSON.stringify(r.body));
    assert.equal(r.body.prueba, "empezada");
    assert.equal(r.body.modo, "completo", `con ${atras} ms de diferencia`);
    assert.equal(await psql(`select count(*) from public.equipos where huella = '${h1}'`), "1");
  }
  // lo que de verdad empieza más tarde sigue siendo futuro: una concesión dentro de una hora no da nada
  const yo = await persona();
  const h1 = hex();
  await pedir(conBase, { accion: "cuenta", huella: h1, nombre: "PC", version: VERSION }, yo.auth);
  const lic = await psql(`select id from public.licencias where cuenta_id = '${yo.uid}'`);
  await psql(`insert into public.concesiones (licencia_id, derecho, desde, motivo) values ('${lic}',
    'environment.events.access', now() + interval '1 hour', 'futura')`);
  const r = await pedir(conBase, { accion: "cuenta", huella: h1, nombre: "PC", version: VERSION }, yo.auth);
  assert.equal(r.body.modo, "gratuita");
});
