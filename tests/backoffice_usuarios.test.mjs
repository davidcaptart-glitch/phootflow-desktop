// Backoffice ampliado, pieza 1 (D-492): Usuarios e Historial en la función «admin». Sin base: quién puede qué, motivos
// y peticiones que no valen. Con PF_PG_CONTENEDOR (Postgres con la 001…014 + 024, tests/licencias_pg.py): el
// recorrido de verdad. Lo lanza tests/test_backoffice_funcion.py.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { manejar } from "../servidor_licencias/functions/admin/logica.ts";

const PG = process.env.PF_PG_CONTENEDOR;
const b64u = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const U = (n) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const jwt = (uid, sesion) => "Bearer " + b64u({ alg: "ES256" }) + "." + b64u({ sub: uid, session_id: sesion,
  role: "authenticated", aal: "aal2", amr: [{ method: "totp", timestamp: Math.floor(Date.now() / 1000) }] }) + ".buena";

// ------------------------------------------------------------------------------- sin base
function falsa(rol) {
  const llamadas = [];
  const rpc = async (fn, a) => {
    llamadas.push([fn, a]);
    if (fn === "identidad.sesion_valida" || fn === "identidad.limite") return { data: true, error: null };
    if (fn === "licencia.admin_rol") return { data: rol, error: null };
    if (fn === "licencia.admin_usuario") return { data: { cuenta: a.cuenta, correo: "a@b.c", claves: [{ clave: "PF-X" }] },
      error: null };
    if (fn === "licencia.admin_historial") return { data: [{ accion: "bloquear" }], error: null };
    if (fn === "licencia.admin_usuarios") return { data: { filas: [], cuantas: {}, total: 0 }, error: null };
    if (fn === "licencia.admin_bloquear") return { data: { antes: "ACTIVE", despues: "SUSPENDED" }, error: null };
    if (fn === "licencia.admin_cerrar_sesiones") return { data: 3, error: null };
    return { data: null, error: null };
  };
  const deps = { rpc, proveedor: null, hmac: async (t) => "h" + t, verificar: async (t) => t.endsWith(".buena"),
    env: { origenes: [] } };
  const pedir = async (cuerpo, yo = U(1)) => {
    const r = await manejar(new Request("https://x/admin", { method: "POST", headers: { Authorization: jwt(yo, U(9)) },
      body: JSON.stringify(cuerpo) }), deps);
    return { status: r.status, body: await r.json() };
  };
  return { pedir, llamadas };
}

test("solo el dueño bloquea, y siempre con motivo", async () => {
  for (const rol of ["soporte", "finanzas"]) {
    const { pedir } = falsa(rol);
    assert.equal((await pedir({ accion: "bloquear", cuenta: U(2), motivo: "un motivo largo" })).body.error, "sin_permiso");
    assert.equal((await pedir({ accion: "desbloquear", cuenta: U(2), motivo: "un motivo largo" })).body.error,
      "sin_permiso");
  }
  const { pedir, llamadas } = falsa("owner");
  assert.equal((await pedir({ accion: "bloquear", cuenta: U(2) })).body.error, "falta_motivo");
  assert.equal((await pedir({ accion: "bloquear", cuenta: U(1), motivo: "a mí no me bloqueo" })).body.error, "a_ti_mismo");
  const r = await pedir({ accion: "bloquear", cuenta: U(2), motivo: "Fraude con tarjetas" });
  assert.equal(r.status, 200);
  const aud = llamadas.find(([f]) => f === "licencia.admin_auditar")[1];
  assert.equal(aud.objeto, "cuenta:" + U(2));
  assert.equal(aud.motivo, "Fraude con tarjetas");
  assert.deepEqual(aud.despues, { estado: "SUSPENDED" });
});

test("cerrar sesiones: dueño y soporte, con motivo; finanzas no", async () => {
  assert.equal((await falsa("finanzas").pedir({ accion: "sesiones_cerrar", cuenta: U(2), motivo: "lo pide ella" }))
    .body.error, "sin_permiso");
  const { pedir } = falsa("soporte");
  assert.equal((await pedir({ accion: "sesiones_cerrar", cuenta: U(2) })).body.error, "falta_motivo");
  assert.deepEqual((await pedir({ accion: "sesiones_cerrar", cuenta: U(2), motivo: "perdió el móvil" })).body,
    { cerradas: 3 });
});

test("la lista: filtros conocidos, texto corto y páginas", async () => {
  const { pedir, llamadas } = falsa("soporte");
  assert.equal((await pedir({ accion: "usuarios" })).status, 200);
  assert.deepEqual(llamadas.at(-1), ["licencia.admin_usuarios", { texto: null, filtro: "todos", pagina: 0, n: 50 }]);
  assert.equal((await pedir({ accion: "usuarios", filtro: "otro" })).status, 400);
  assert.equal((await pedir({ accion: "usuarios", texto: "a" })).status, 400);
  assert.equal((await pedir({ accion: "usuarios", pagina: -1 })).status, 400);
  await pedir({ accion: "usuarios", texto: " Le ", filtro: "founders", n: 999 });
  assert.deepEqual(llamadas.at(-1)[1], { texto: "Le", filtro: "founders", pagina: 0, n: 100 });
});

test("la ficha nunca trae las claves; el historial, solo con auditoria.ver", async () => {
  const sop = falsa("soporte");
  const f = (await sop.pedir({ accion: "usuario", cuenta: U(2) })).body.usuario;
  assert.equal(f.claves, undefined);
  assert.equal(f.historial, null);
  assert.equal((await sop.pedir({ accion: "historial" })).body.error, "sin_permiso");
  const fin = falsa("finanzas");
  assert.deepEqual((await fin.pedir({ accion: "usuario", cuenta: U(2) })).body.usuario.historial, [{ accion: "bloquear" }]);
  assert.equal((await fin.pedir({ accion: "historial", que: "no_existe" })).status, 400);
  assert.equal((await fin.pedir({ accion: "historial", cuenta: "x" })).status, 400);
  assert.equal((await fin.pedir({ accion: "historial", que: "bloquear", quien: U(3) })).status, 200);
});

// ------------------------------------------------------------------------------- con la base
class Conexion {
  constructor(c) {
    this.p = spawn("wsl", ["-d", process.env.PF_WSL || "Ubuntu-24.04", "--", "docker", "exec", "-i", c, "psql", "-U",
      "postgres", "-At", "-q"], { stdio: ["pipe", "pipe", "pipe"] });
    this.p.stdout.setEncoding("utf8");
    this.p.stderr.setEncoding("utf8");
    this.salida = "";
    this.errores = "";
    this.cola = [];
    this.p.stdout.on("data", (d) => { this.salida += d; this.repartir(); });
    this.p.stderr.on("data", (d) => { this.errores += d; });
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
    return new Promise((res) => { this.cola.push(res); this.p.stdin.write(sql.trim().replace(/;\s*$/, "") + ";\n\\echo __FIN__\n"); });
  }
}
let db = null;
const psql = async (sql) => {
  const antes = db.errores.length;
  const out = await db.orden(sql);
  if (/ERROR:/.test(db.errores.slice(antes))) throw new Error(db.errores.slice(antes));
  return out;
};
const lit = (v) => v === null || v === undefined ? "null" : typeof v === "object"
  ? `'${JSON.stringify(v).replace(/'/g, "''")}'::jsonb` : typeof v === "number" || typeof v === "boolean" ? String(v)
  : `'${String(v).replace(/'/g, "''")}'`;
const rpc = async (fn, args) => {
  const a = Object.entries(args).map(([k, v]) => `${k} => ${lit(v)}`).join(", ");
  const q = `select coalesce(to_jsonb(r), 'null'::jsonb) from (select ${fn}(${a}) as r) x`;
  const r = JSON.parse(await psql(`select prueba.llamar(${lit(q)})`));
  if ("error" in r) return { data: null, error: { code: "P0001", message: r.error } };
  return { data: r.data, error: null };
};
const conPg = { skip: !PG && "sin PF_PG_CONTENEDOR" };
before(async () => {
  if (!PG) return;
  db = new Conexion(PG);
  await psql(`create schema if not exists prueba`);
  await psql(`create or replace function prueba.llamar(q text) returns jsonb language plpgsql as $f$
    declare r jsonb; begin execute q into r; return jsonb_build_object('data', r);
    exception when others then return jsonb_build_object('error', sqlerrm); end $f$`);
});
after(() => db?.p.stdin.end());

test("recorrido con la base: lista, ficha, cerrar sesiones, bloquear y quién lo hizo", conPg, async () => {
  const persona = async (correo) => {
    const uid = await psql(`insert into auth.users (email, encrypted_password, email_confirmed_at, last_sign_in_at)
      values ('${correo}', 'x', now(), now()) returning id`);
    const s = await psql(`insert into auth.sessions (user_id, aal) values ('${uid}', 'aal2') returning id`);
    return { uid, s };
  };
  const tag = Math.random().toString(36).slice(2, 8);
  const jefe = await persona(`jefe${tag}@ejemplo.test`);
  await psql(`insert into public.admin_roles (usuario_id, rol, dado_por) values ('${jefe.uid}', 'owner', 'prueba')`);
  const ana = await persona(`ana${tag}@ejemplo.test`);
  await psql(`insert into auth.sessions (user_id) values ('${ana.uid}')`);
  const deps = { rpc, proveedor: null, hmac: async (t) => "h" + t, verificar: async (t) => t.endsWith(".buena"),
    env: { origenes: [] } };
  const pedir = async (cuerpo) => {
    const r = await manejar(new Request("https://x/admin", { method: "POST",
      headers: { Authorization: jwt(jefe.uid, jefe.s) }, body: JSON.stringify(cuerpo) }), deps);
    return { status: r.status, body: await r.json() };
  };
  const l = await pedir({ accion: "usuarios", texto: tag });
  assert.equal(l.status, 200, JSON.stringify(l.body));
  assert.equal(l.body.cuantas.todos, 2);
  const c = await pedir({ accion: "sesiones_cerrar", cuenta: ana.uid, motivo: "Perdió el portátil" });
  assert.deepEqual(c.body, { cerradas: 2 });
  assert.equal((await pedir({ accion: "bloquear", cuenta: jefe.uid, motivo: "no me bloqueo" })).body.error, "a_ti_mismo");
  assert.equal((await pedir({ accion: "bloquear", cuenta: ana.uid, motivo: "Uso fraudulento" })).status, 200);
  assert.equal((await pedir({ accion: "bloquear", cuenta: ana.uid, motivo: "Uso fraudulento" })).body.error, "ya_bloqueada");
  assert.equal((await pedir({ accion: "usuarios", texto: tag, filtro: "bloqueados" })).body.filas[0].cuenta, ana.uid);
  const f = (await pedir({ accion: "usuario", cuenta: ana.uid })).body.usuario;
  assert.equal(f.estado, "SUSPENDED");
  assert.equal(f.estado_motivo, "Uso fraudulento");
  assert.equal(f.claves, undefined);
  assert.deepEqual(f.historial.map((x) => x.accion), ["bloquear", "sesiones_cerrar"]);
  assert.equal(f.historial[0].quien_correo, `jefe${tag}@ejemplo.test`);
  assert.equal(f.historial[0].motivo, "Uso fraudulento");
  const h = await pedir({ accion: "historial", quien: jefe.uid, que: "bloquear" });
  assert.equal(h.body.filas.length, 1);
  assert.equal((await pedir({ accion: "desbloquear", cuenta: ana.uid, motivo: "Aclarado con ella" })).body.despues, "ACTIVE");
});
