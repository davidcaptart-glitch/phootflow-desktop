// Dos pasos, trozo D (D-491, migración 027): la ayuda del backoffice a quien se quedó fuera. Sin base: quién puede
// proponer y aprobar, motivo, cómo se comprobó, y que sin correo no hay retirada. Con PF_PG_CONTENEDOR (Postgres con
// 001…014 + 023 + 024 + 027): el recorrido de verdad, con dos personas. Lo lanza tests/test_backoffice_funcion.py.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { manejar } from "../servidor_licencias/functions/admin/logica.ts";

const PG = process.env.PF_PG_CONTENEDOR;
const b64u = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const U = (n) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const jwt = (uid, sesion) => "Bearer " + b64u({ alg: "ES256" }) + "." + b64u({ sub: uid, session_id: sesion,
  role: "authenticated", aal: "aal2", amr: [{ method: "totp", timestamp: Math.floor(Date.now() / 1000) }] }) + ".buena";
const correoFalso = (falla = false) => {
  const enviados = [];
  return { enviados, enviar: async (m) => { if (falla) throw new Error("brevo caído"); enviados.push(m); } };
};

// ------------------------------------------------------------------------------- sin base
function falsa(rol, correo = correoFalso()) {
  const llamadas = [];
  const rpc = async (fn, a) => {
    llamadas.push([fn, a]);
    if (fn === "identidad.sesion_valida" || fn === "identidad.limite") return { data: true, error: null };
    if (fn === "licencia.admin_rol") return { data: rol, error: null };
    if (fn === "licencia.admin_ayuda_proponer") return { data: { id: 7, cuenta: a.cuenta, espera_horas: a.espera_horas }, error: null };
    if (fn === "licencia.admin_ayuda_aprobar") return { data: { id: 7, cuenta: U(2), efectiva: "2026-12-30T10:00:00Z",
      correo: "ana@ejemplo.test" }, error: null };
    if (fn === "licencia.admin_ayuda_rechazar") return { data: { id: 7, cuenta: U(2) }, error: null };
    return { data: null, error: null };
  };
  const deps = { rpc, proveedor: null, hmac: async (t) => "h" + t, verificar: async (t) => t.endsWith(".buena"),
    correo, env: { origenes: [], web: "https://cuenta.phootflow.com/" } };
  const pedir = async (cuerpo, yo = U(1)) => {
    const r = await manejar(new Request("https://x/admin", { method: "POST", headers: { Authorization: jwt(yo, U(9)) },
      body: JSON.stringify(cuerpo) }), deps);
    return { status: r.status, body: await r.json() };
  };
  return { pedir, llamadas, correo, deps };
}

test("proponer: soporte y dueño, con motivo y cómo se comprobó; finanzas no", async () => {
  assert.equal((await falsa("finanzas").pedir({ accion: "ayuda_proponer", cuenta: U(2), motivo: "perdió el móvil",
    comprobado: "factura" })).body.error, "sin_permiso");
  const { pedir, llamadas } = falsa("soporte");
  assert.equal((await pedir({ accion: "ayuda_proponer", cuenta: U(2), comprobado: "factura" })).body.error, "falta_motivo");
  for (const mal of [{ comprobado: "me lo dijo" }, { comprobado: "factura", espera_horas: 2 },
                     { comprobado: "factura", espera_horas: 100 }, { comprobado: "factura", espera_horas: "24" }]) {
    assert.equal((await pedir({ accion: "ayuda_proponer", cuenta: U(2), motivo: "perdió el móvil", ...mal })).status, 400);
  }
  const r = await pedir({ accion: "ayuda_proponer", cuenta: U(2), motivo: "Perdió el móvil y los códigos",
    comprobado: "factura" });
  assert.equal(r.status, 200);
  assert.deepEqual(llamadas.find(([f]) => f === "licencia.admin_ayuda_proponer")[1],
    { cuenta: U(2), quien: U(1), motivo: "Perdió el móvil y los códigos", comprobado: "factura", espera_horas: 24 });
  const aud = llamadas.find(([f]) => f === "licencia.admin_auditar")[1];
  assert.equal(aud.objeto, "cuenta:" + U(2));
  assert.deepEqual(aud.despues, { ayuda: 7, comprobado: "factura", espera_horas: 24 });
});

test("aprobar: solo el dueño, con motivo; manda el enlace y en la base solo su SHA-256", async () => {
  assert.equal((await falsa("soporte").pedir({ accion: "ayuda_aprobar", ayuda: 7, motivo: "lo he comprobado" }))
    .body.error, "sin_permiso");
  const { pedir, llamadas, correo } = falsa("owner");
  assert.equal((await pedir({ accion: "ayuda_aprobar", ayuda: 7 })).body.error, "falta_motivo");
  assert.equal((await pedir({ accion: "ayuda_aprobar", ayuda: "7", motivo: "lo he comprobado" })).status, 400);
  const r = await pedir({ accion: "ayuda_aprobar", ayuda: 7, motivo: "Factura de noviembre coincide" });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.correo, undefined);                           // el correo de la persona no vuelve al panel
  const huella = llamadas.find(([f]) => f === "licencia.admin_ayuda_aprobar")[1].huella_parar;
  const [m] = correo.enviados;
  assert.equal(m.para, "ana@ejemplo.test");
  const t = /parar-retirada#t=([0-9a-f]{64})/.exec(m.texto)[1];
  assert.ok(!m.texto.includes("cuenta.phootflow.com//"));
  assert.equal(huella, createHash("sha256").update("parar|" + t).digest("hex"));
  assert.ok(!JSON.stringify(llamadas).includes(t));               // el token nunca va a la base ni a lo auditado
});

test("aprobar sin correo: no hay retirada (se anula y queda apuntado)", async () => {
  const sin = falsa("owner", null);
  assert.equal((await sin.pedir({ accion: "ayuda_aprobar", ayuda: 7, motivo: "lo he comprobado" })).body.error,
    "sin_correo");
  assert.ok(!sin.llamadas.some(([f]) => f === "licencia.admin_ayuda_aprobar"));
  const cae = falsa("owner", correoFalso(true));
  assert.equal((await cae.pedir({ accion: "ayuda_aprobar", ayuda: 7, motivo: "lo he comprobado" })).status, 503);
  assert.deepEqual(cae.llamadas.find(([f]) => f === "licencia.admin_ayuda_anular")[1], { ayuda: 7 });
  assert.deepEqual(cae.llamadas.filter(([f]) => f === "licencia.admin_auditar").at(-1)[1].despues, { anulada: "sin_correo" });
});

test("ver los dos pasos de una cuenta y las que esperan: con clientes.ver", async () => {
  const { pedir } = falsa("finanzas");
  assert.equal((await pedir({ accion: "dos_pasos", cuenta: U(2) })).status, 404);    // la falsa no la conoce
  assert.equal((await pedir({ accion: "ayudas" })).status, 200);
  assert.equal((await pedir({ accion: "ayuda_rechazar", ayuda: 7, motivo: "no cuadra" })).body.error, "sin_permiso");
  assert.equal((await falsa("soporte").pedir({ accion: "ayuda_rechazar", ayuda: 7, motivo: "no cuadra la factura" }))
    .status, 200);
});

test("sin la 027: la ficha no da error, dice que aún no está activado", async () => {
  const f = falsa("owner");
  const rpc0 = f.deps.rpc;
  f.deps.rpc = async (fn, a) => fn.startsWith("licencia.admin_ayuda") || fn === "licencia.admin_dos_pasos"
    ? (f.llamadas.push([fn, a]), { data: null, error: { code: "PGRST202", message: "x" } }) : rpc0(fn, a);
  const r = await f.pedir({ accion: "dos_pasos", cuenta: U(2) });
  assert.deepEqual([r.status, r.body.disponible], [200, false]);
  const a2 = await f.pedir({ accion: "ayudas" });
  assert.deepEqual([a2.status, a2.body.disponible, a2.body.filas], [200, false, []]);
  assert.ok(!f.llamadas.some(([fn]) => fn === "licencia.admin_dos_pasos"));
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

test("recorrido con la base: hacen falta dos personas, y la dueña de verdad aún puede pararla", conPg, async () => {
  const persona = async (correo, aal = "aal2") => {
    const uid = await psql(`insert into auth.users (email, encrypted_password, email_confirmed_at, last_sign_in_at)
      values ('${correo}', 'x', now(), now()) returning id`);
    const s = await psql(`insert into auth.sessions (user_id, aal) values ('${uid}', '${aal}') returning id`);
    return { uid, s };
  };
  const tag = Math.random().toString(36).slice(2, 8);
  const jefe = await persona(`jefe${tag}@ejemplo.test`), sop = await persona(`sop${tag}@ejemplo.test`);
  await psql(`insert into public.admin_roles (usuario_id, rol, dado_por) values ('${jefe.uid}', 'owner', 'prueba'),
    ('${sop.uid}', 'soporte', 'prueba')`);
  const ana = await persona(`ana${tag}@ejemplo.test`, "aal1");
  const sinMovil = await persona(`luis${tag}@ejemplo.test`, "aal1");
  await psql(`insert into auth.mfa_factors (user_id, status) values ('${ana.uid}', 'verified')`);
  const correo = correoFalso();
  const deps = { rpc, proveedor: null, hmac: async (t) => "h" + t, verificar: async (t) => t.endsWith(".buena"),
    correo, env: { origenes: [], web: "https://cuenta.phootflow.com" } };
  const como = (yo) => async (cuerpo) => {
    const r = await manejar(new Request("https://x/admin", { method: "POST",
      headers: { Authorization: jwt(yo.uid, yo.s) }, body: JSON.stringify(cuerpo) }), deps);
    return { status: r.status, body: await r.json() };
  };
  const deJefe = como(jefe), deSop = como(sop);
  const ayudar = (de, cuenta) => de({ accion: "ayuda_proponer", cuenta, motivo: "Perdió el móvil y los códigos",
    comprobado: "factura", espera_horas: 24 });
  assert.equal((await ayudar(deSop, sinMovil.uid)).body.error, "sin_factor");
  assert.equal((await ayudar(deSop, jefe.uid)).body.error, "es_admin");
  const p = await ayudar(deSop, ana.uid);
  assert.equal(p.status, 200, JSON.stringify(p.body));
  assert.equal((await ayudar(deJefe, ana.uid)).body.error, "ayuda_pendiente");
  const pend = (await deJefe({ accion: "ayudas" })).body.filas;
  assert.equal(pend.find((x) => x.id === p.body.id).propuesta_correo, `sop${tag}@ejemplo.test`);
  // quien la propuso no la aprueba, aunque sea el dueño quien propone
  const p2id = p.body.id;
  await deJefe({ accion: "ayuda_rechazar", ayuda: p2id, motivo: "La vuelve a pedir el dueño" });
  const pj = await ayudar(deJefe, ana.uid);
  assert.equal((await deJefe({ accion: "ayuda_aprobar", ayuda: pj.body.id, motivo: "lo apruebo yo" })).body.error,
    "misma_persona");
  await deJefe({ accion: "ayuda_rechazar", ayuda: pj.body.id, motivo: "Mejor que lo proponga soporte" });
  const ps = await ayudar(deSop, ana.uid);
  assert.equal((await deSop({ accion: "ayuda_aprobar", ayuda: ps.body.id, motivo: "x".repeat(6) })).body.error,
    "sin_permiso");
  const a = await deJefe({ accion: "ayuda_aprobar", ayuda: ps.body.id, motivo: "Factura de noviembre coincide" });
  assert.equal(a.status, 200, JSON.stringify(a.body));
  assert.equal((await deJefe({ accion: "ayuda_aprobar", ayuda: ps.body.id, motivo: "otra vez lo mismo" })).body.error,
    "ya_decidida");
  const horas = Number(await psql(`select round(extract(epoch from efectiva - now()) / 3600) from identidad.retiradas
    where uid = '${ana.uid}' and parada is null and completada is null and sesion is null`));
  assert.equal(horas, 24);
  const est = (await deJefe({ accion: "dos_pasos", cuenta: ana.uid })).body;
  assert.equal(est.tiene, true);
  assert.equal(est.retirada.ayudada, true);
  assert.deepEqual(est.ayudas.map((x) => x.estado), ["aprobada", "rechazada", "rechazada"]);
  // antes de tiempo no se completa; la dueña de verdad la para con el enlace del correo (huella SHA-256)
  assert.equal(await psql(`select identidad.retirada_completar('${ana.uid}', '${ana.s}')`), "pronto");
  const t = /parar-retirada#t=([0-9a-f]{64})/.exec(correo.enviados.at(-1).texto)[1];
  const h = createHash("sha256").update("parar|" + t).digest("hex");
  assert.equal(await psql(`select identidad.retirada_parar('${h}')`), ana.uid);
  // otra vez, y esta vez nadie la para: pasado el plazo, desde CUALQUIER sesión que entre con la contraseña
  const p3 = await ayudar(deSop, ana.uid);
  await deJefe({ accion: "ayuda_aprobar", ayuda: p3.body.id, motivo: "Ella confirma que fue sin querer" });
  await psql(`update identidad.retiradas set efectiva = now() - interval '1 minute' where uid = '${ana.uid}'
    and parada is null and completada is null`);
  const otra = await psql(`insert into auth.sessions (user_id) values ('${ana.uid}') returning id`);
  assert.equal(await psql(`select identidad.retirada_completar('${ana.uid}', '${otra}')`), "ok");
  const quien = await psql(`select string_agg(accion, ',' order by id) from public.admin_auditoria
    where objeto = 'cuenta:${ana.uid}'`);
  assert.equal(quien, "ayuda_proponer,ayuda_rechazar,ayuda_proponer,ayuda_rechazar,ayuda_proponer,ayuda_aprobar," +
    "ayuda_proponer,ayuda_aprobar");
});
