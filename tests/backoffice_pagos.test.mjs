// Backoffice ampliado, pieza 2 (D-492): Pagos en la función «admin», con un Stripe falso (nunca el de verdad). Sin base:
// quién puede qué, motivos, días y el enlace al panel. Con PF_PG_CONTENEDOR (Postgres con la 001…014 + 025): la lista,
// la ficha, dar más días y devolver. Lo lanza tests/test_backoffice_funcion.py.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { manejar } from "../servidor_licencias/functions/admin/logica.ts";

const PG = process.env.PF_PG_CONTENEDOR;
const b64u = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const U = (n) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const jwt = (uid, sesion) => "Bearer " + b64u({ alg: "ES256" }) + "." + b64u({ sub: uid, session_id: sesion,
  role: "authenticated", aal: "aal2", amr: [{ method: "totp", timestamp: Math.floor(Date.now() / 1000) }] }) + ".buena";

/** Stripe falso: apunta cada devolución; nunca habla con nadie. */
function stripeFalso() {
  const hechas = [];
  return { hechas, reembolsar: async (cargo, importe, clave) => { hechas.push({ cargo, importe, clave });
    return { ref: "re_falso" + hechas.length }; } };
}

// ------------------------------------------------------------------------------- sin base
function falsa(rol, extra = {}) {
  const llamadas = [];
  const rpc = async (fn, a) => {
    llamadas.push([fn, a]);
    if (fn === "identidad.sesion_valida" || fn === "identidad.limite") return { data: true, error: null };
    if (fn === "licencia.admin_rol") return { data: rol, error: null };
    if (fn === "licencia.admin_pago") return { data: { suscripcion: a.suscripcion, ref: extra.ref ?? "sub_ABC123" }, error: null };
    if (fn === "licencia.admin_pagos") return { data: { filas: [], cuantas: {}, total: 0 }, error: null };
    if (fn === "licencia.admin_mas_dias") return { data: { antes: null, hasta: "2027-01-10T00:00:00Z", licencia: U(5) },
      error: null };
    return { data: null, error: null };
  };
  const deps = { rpc, proveedor: extra.proveedor ?? null, hmac: async (t) => "h" + t,
    verificar: async (t) => t.endsWith(".buena"), env: { origenes: [], stripePanel: extra.panel } };
  const pedir = async (cuerpo) => {
    const r = await manejar(new Request("https://x/admin", { method: "POST", headers: { Authorization: jwt(U(1), U(9)) },
      body: JSON.stringify(cuerpo) }), deps);
    return { status: r.status, body: await r.json() };
  };
  return { pedir, llamadas };
}

test("dar más días: dueño y finanzas, con motivo y de 1 a 30; soporte solo mira", async () => {
  const sop = falsa("soporte");
  assert.equal((await sop.pedir({ accion: "pagos" })).status, 200);
  assert.equal((await sop.pedir({ accion: "mas_dias", suscripcion: U(2), dias: 5, motivo: "lo pide el cliente" }))
    .body.error, "sin_permiso");
  const fin = falsa("finanzas");
  assert.equal((await fin.pedir({ accion: "mas_dias", suscripcion: U(2), dias: 5 })).body.error, "falta_motivo");
  for (const dias of [0, 31, 2.5, "7"]) {
    assert.equal((await fin.pedir({ accion: "mas_dias", suscripcion: U(2), dias, motivo: "espera la nómina" })).status, 400);
  }
  const r = await fin.pedir({ accion: "mas_dias", suscripcion: U(2), dias: 7, motivo: "espera la nómina" });
  assert.deepEqual(r.body, { hasta: "2027-01-10T00:00:00Z" });
  const aud = fin.llamadas.find(([f]) => f === "licencia.admin_auditar")[1];
  assert.equal(aud.objeto, "licencia:" + U(5));
  assert.deepEqual(aud.despues, { gracia_hasta: "2027-01-10T00:00:00Z", dias: 7 });
});

test("la lista: filtros de pagos", async () => {
  const { pedir, llamadas } = falsa("finanzas");
  await pedir({ accion: "pagos", filtro: "impago", texto: " ana " });
  assert.deepEqual(llamadas.at(-1), ["licencia.admin_pagos", { texto: "ana", filtro: "impago", pagina: 0, n: 50 }]);
  assert.equal((await pedir({ accion: "pagos", filtro: "gratuitos" })).status, 400);
});

test("«Abrir en Stripe»: el panel de prueba salvo que se diga otro, y solo con un id de Stripe", async () => {
  assert.equal((await falsa("soporte").pedir({ accion: "pago", suscripcion: U(2) })).body.pago.panel,
    "https://dashboard.stripe.com/test/subscriptions/sub_ABC123");
  assert.equal((await falsa("soporte", { panel: "https://dashboard.stripe.com" }).pedir({ accion: "pago", suscripcion: U(2) }))
    .body.pago.panel, "https://dashboard.stripe.com/subscriptions/sub_ABC123");
  assert.equal((await falsa("soporte", { ref: "sub_x/../../otra" }).pedir({ accion: "pago", suscripcion: U(2) }))
    .body.pago.panel, null);
  assert.equal((await falsa("soporte").pedir({ accion: "pago", suscripcion: U(2) })).body.pago.puede_devolver, false);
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

test("recorrido con la base y Stripe falso: lista, ficha, más días y devolver", conPg, async () => {
  const tag = Math.random().toString(36).slice(2, 8);
  const jefe = await psql(`insert into auth.users (email, encrypted_password, email_confirmed_at) values
    ('jefe${tag}@ejemplo.test', 'x', now()) returning id`);
  const sesion = await psql(`insert into auth.sessions (user_id, aal) values ('${jefe}', 'aal2') returning id`);
  await psql(`insert into public.admin_roles (usuario_id, rol, dado_por) values ('${jefe}', 'finanzas', 'prueba')`);
  const ana = await psql(`insert into auth.users (email, encrypted_password, email_confirmed_at) values
    ('ana${tag}@ejemplo.test', 'x', now()) returning id`);
  const lic = await psql(`insert into public.licencias (clave, cuenta_id) values ('PF-${tag.toUpperCase()}X', '${ana}') returning id`);
  const sus = await psql(`insert into public.suscripciones (ref, licencia_id, estado, periodo_fin) values
    ('sub_${tag}', '${lic}', 'past_due', now() + interval '10 days') returning id`);
  const fac = await psql(`insert into public.facturas (ref, cargo, suscripcion_ref, licencia_id, importe_cent, moneda, estado,
    emitida) values ('in_${tag}', 'ch_${tag}', 'sub_${tag}', '${lic}', 1295, 'eur', 'paid', now() - interval '30 days')
    returning id`);
  const comp = await psql(`select id from public.composiciones where producto = 'PF-PHO' order by version desc limit 1`);
  await psql(`insert into public.contrataciones (licencia_id, producto, composicion_id, estado, gracia_hasta, origen,
    ref_proveedor) values ('${lic}', 'PF-PHO', '${comp}', 'impagada', now() + interval '3 days', 'stripe', 'si_${tag}')`);
  const stripe = stripeFalso();
  const deps = { rpc, proveedor: stripe, hmac: async (t) => "h" + t, verificar: async (t) => t.endsWith(".buena"),
    env: { origenes: [] } };
  const pedir = async (cuerpo) => {
    const r = await manejar(new Request("https://x/admin", { method: "POST", headers: { Authorization: jwt(jefe, sesion) },
      body: JSON.stringify(cuerpo) }), deps);
    return { status: r.status, body: await r.json() };
  };
  const l = await pedir({ accion: "pagos", texto: tag });
  assert.equal(l.status, 200, JSON.stringify(l.body));
  assert.equal(l.body.filas[0].vista, "impago");
  assert.equal(l.body.filas[0].correo, `ana${tag}@ejemplo.test`);
  const p = (await pedir({ accion: "pago", suscripcion: sus })).body.pago;
  assert.equal(p.panel, `https://dashboard.stripe.com/test/subscriptions/sub_${tag}`);
  assert.equal(p.facturas[0].id, fac);
  assert.equal(p.puede_devolver, true);
  const d = await pedir({ accion: "mas_dias", suscripcion: sus, dias: 7, motivo: "Le cambian la tarjeta" });
  assert.equal(d.status, 200, JSON.stringify(d.body));
  assert.ok(Date.parse(d.body.hasta) > Date.now() + 9 * 86400000);
  const dv = await pedir({ accion: "devolver", factura: fac, importe_cent: 500, motivo: "Cobro duplicado" });
  assert.equal(dv.status, 200, JSON.stringify(dv.body));
  assert.deepEqual(stripe.hechas, [{ cargo: `ch_${tag}`, importe: 500, clave: `devolver-${fac}-0-500` }]);
  assert.equal((await pedir({ accion: "devolver", factura: fac, importe_cent: 5000, motivo: "Cobro duplicado" })).body.error,
    "importe");
  const h = JSON.parse(await psql(`select licencia.admin_historial(null, 10, '${ana}', null, null)`));
  assert.deepEqual(h.map((x) => x.accion), ["devolver", "mas_dias"]);
});

test("Inicio: cada parte según el papel, y si Stripe y el correo están puestos", async () => {
  const datos = { impagos: { n: 2, primero: "2027-01-04" }, disputas: { n: 0 }, avisos_atascados: { n: 1 },
    avisos_stripe: { n: 0, ultimo: null }, borrados: { n: 1, primero: "2027-01-18" }, invitaciones: { n: 2 },
    asi_va: { cuentas: 214, de_pago: 52, nuevas_7: 11, al_dia: 47, impago: 3, se_van: 2 } };
  const pide = async (rol, extra = {}) => {
    const rpc = async (fn) => {
      if (fn === "identidad.sesion_valida" || fn === "identidad.limite") return { data: true, error: null };
      if (fn === "licencia.admin_rol") return { data: rol, error: null };
      if (fn === "licencia.admin_inicio") return { data: datos, error: null };
      return { data: null, error: null };
    };
    const r = await manejar(new Request("https://x/admin", { method: "POST", headers: { Authorization: jwt(U(1), U(9)) },
      body: JSON.stringify({ accion: "inicio" }) }), { rpc, hmac: async (t) => "h" + t,
      verificar: async (t) => t.endsWith(".buena"), env: { origenes: [] }, ...extra });
    return await r.json();
  };
  const dueno = await pide("owner", { proveedor: stripeFalso(), correo: { enviar: async () => {} } });
  assert.equal(dueno.pagos.impagos.n, 2);
  assert.equal(dueno.pagos.avisos_stripe.n, 0);
  assert.equal(dueno.cuentas.cuentas, 214);
  assert.equal(dueno.founders.invitaciones.n, 2);
  assert.deepEqual(dueno.servicios, { stripe: true, correo: true });
  const fin = await pide("finanzas");
  assert.ok(fin.pagos);
  assert.equal(fin.founders, null);
  assert.deepEqual(fin.servicios, { stripe: false, correo: false });
  const sop = await pide("soporte");
  assert.ok(sop.cuentas && sop.founders && sop.pagos);
});
