// Pruebas de las funciones «pagos» y «tienda» (servidor_licencias/functions) con Node, que ya ejecuta TypeScript
// quitando los tipos. El proveedor es el Stripe simulado (tests/stripe_simulado.mjs) a través del adaptador de verdad
// (_shared/proveedor_stripe.ts). La base, si se da PF_PG_CONTENEDOR, es el Postgres de Docker con la 001…005 y la 008
// y la 010 , la 011 (tests/licencias_pg.py); sin él solo corren las pruebas que no la necesitan. Lo lanza tests/test_pagos_tienda.py.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { formulario, normalizarSuscripcion, stripe, verificarFirma } from
  "../servidor_licencias/functions/_shared/proveedor_stripe.ts";
import { manejar as pagos } from "../servidor_licencias/functions/pagos/logica.ts";
import { manejar as tienda } from "../servidor_licencias/functions/tienda/logica.ts";
import { manejar as admin, permisosDe } from "../servidor_licencias/functions/admin/logica.ts";
import { CLAVE, SECRETO, StripeSimulado } from "./stripe_simulado.mjs";
import { BREVO_URL, brevo, remitente } from "../servidor_licencias/functions/_shared/correo_brevo.ts";

const PG = process.env.PF_PG_CONTENEDOR;
const WEB = "https://cuenta.phootflow.com";

// ------------------------------------------------------------------------------- sin base
test("firma: buena, mala, vieja, cuerpo cambiado y secreto rotado", async () => {
  const sim = new StripeSimulado();
  const cuerpo = JSON.stringify({ id: "evt_1" });
  const ahora = sim.t;
  assert.equal(await verificarFirma(cuerpo, sim.firmar(cuerpo), [SECRETO], ahora), true);
  assert.equal(await verificarFirma(cuerpo, sim.firmar(cuerpo, ahora, "whsec_otro"), [SECRETO], ahora), false);
  assert.equal(await verificarFirma(cuerpo + " ", sim.firmar(cuerpo), [SECRETO], ahora), false);
  assert.equal(await verificarFirma(cuerpo, sim.firmar(cuerpo, ahora - 301), [SECRETO], ahora), false);
  assert.equal(await verificarFirma(cuerpo, sim.firmar(cuerpo, ahora - 299), [SECRETO], ahora), true);
  assert.equal(await verificarFirma(cuerpo, null, [SECRETO], ahora), false);
  assert.equal(await verificarFirma(cuerpo, "t=abc,v1=xyz", [SECRETO], ahora), false);
  assert.equal(await verificarFirma(cuerpo, sim.firmar(cuerpo), [], ahora), false);
  // al rotar: dos secretos en la función, la firma con cualquiera vale
  assert.equal(await verificarFirma(cuerpo, sim.firmar(cuerpo, ahora, "whsec_nuevo"), [SECRETO, "whsec_nuevo"], ahora),
    true);
});

test("pagos sin firma válida: 401 y no toca la base", async () => {
  const sim = new StripeSimulado();
  const llamadas = [];
  const deps = { rpc: async (fn) => { llamadas.push(fn); return { data: "nuevo", error: null }; },
    proveedor: stripe(CLAVE, sim.fetch, sim.reloj), secretos: [SECRETO], ahora: () => sim.t * 1000 };
  const cuerpo = JSON.stringify({ id: "evt_1", type: "invoice.paid", data: { object: { id: "in_1" } } });
  for (const firma of [sim.firmar(cuerpo, sim.t, "whsec_malo"), sim.firmar(cuerpo, sim.t - 3600), null]) {
    const h = firma ? { "Stripe-Signature": firma } : {};
    const r = await pagos(new Request("https://x/pagos", { method: "POST", headers: h, body: cuerpo }), deps);
    assert.equal(r.status, 401);
  }
  assert.deepEqual(llamadas, []);
  assert.deepEqual(sim.llamadas, []);
});

test("normalizar una suscripción de Stripe y codificar formularios", () => {
  const sim = new StripeSimulado();
  const { s } = sim.suscripcion({ licencia: "L", cuenta: "C" }, "price_x");
  const n = normalizarSuscripcion(s, new Date(0));
  assert.equal(n.estado, "active");
  assert.equal(n.items[0].price, "price_x");
  assert.equal(n.periodo_fin, new Date((sim.t + 30 * 86400) * 1000).toISOString());
  assert.equal(n.metadata.licencia, "L");
  assert.throws(() => normalizarSuscripcion({ object: "customer", id: "x" }, new Date()));
  assert.deepEqual(formulario({ a: { b: [{ c: 1 }] }, d: "é", e: null }), ["a%5Bb%5D%5B0%5D%5Bc%5D=1", "d=%C3%A9"]);
});

test("tienda: precios sin sesión; lo demás pide sesión", async () => {
  const deps = { rpc: async (fn) => ({ data: fn === "licencia.precios" ? [{ producto: "PF-DES", planes: [] }] : null,
    error: null }), proveedor: null, hmac: async (t) => t, verificar: async (t) => t.endsWith(".firma"), env: { origenes: [WEB], web: WEB, aviso: "" } };
  const r = await tienda(new Request("https://x/tienda", { method: "POST", headers: { Origin: WEB },
    body: JSON.stringify({ accion: "precios" }) }), deps);
  assert.equal(r.status, 200);
  assert.equal(r.headers.get("Access-Control-Allow-Origin"), WEB);
  assert.equal((await r.json()).productos[0].producto, "PF-DES");
  const r2 = await tienda(new Request("https://x/tienda", { method: "POST", body: JSON.stringify({ accion: "mis_licencias" }) }), deps);
  assert.equal(r2.status, 401);
  const r3 = await tienda(new Request("https://x/tienda", { method: "POST", headers: { Origin: "https://malo.test" },
    body: JSON.stringify({ accion: "precios" }) }), deps);
  assert.equal(r3.headers.get("Access-Control-Allow-Origin"), null);
});

test("tienda y admin: un token con la firma falsa no entra, aunque la plataforma lo haya dejado pasar", async () => {
  const b = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
  const cuerpo = (aal) => b({ alg: "ES256" }) + "." + b({ sub: "00000000-0000-4000-8000-000000000000",
    session_id: "00000000-0000-4000-8000-000000000001", role: "authenticated", aal });
  const llamadas = [];
  const rpc = async (fn) => { llamadas.push(fn); return { data: true, error: null }; };
  const verificar = async (t) => t.endsWith(".firma");
  const dt = { rpc, proveedor: null, hmac: async (t) => t, verificar, env: { origenes: [WEB], web: WEB, aviso: "" } };
  const da = { rpc, proveedor: null, hmac: async (t) => t, verificar, env: { origenes: [WEB] } };
  for (const accion of ["mis_licencias", "mis_equipos", "prueba", "vincular", "founder"]) {
    const r = await tienda(new Request("https://x/tienda", { method: "POST", headers: { Authorization: "Bearer " +
      cuerpo("aal1") + ".otra" }, body: JSON.stringify({ accion }) }), dt);
    assert.equal(r.status, 401, accion);
    assert.equal((await r.json()).error, "sin_sesion");
  }
  for (const accion of ["yo", "buscar", "claves", "conceder", "founder_lista", "founder_invitar"]) {
    const r = await admin(new Request("https://x/admin", { method: "POST", headers: { Authorization: "Bearer " +
      cuerpo("aal2") + ".otra" }, body: JSON.stringify({ accion }) }), da);
    assert.equal(r.status, 401, accion);
    assert.equal((await r.json()).error, "sin_sesion");
  }
  assert.deepEqual(llamadas, []);                       // ni la sesión se consulta
});

// ------------------------------------------------------------------------------- con la base
// Una sola conexión de psql para todas las llamadas (abrir una por llamada costaba ~0,4 s cada vez). Cada orden
// termina con una marca en la salida; las funciones se llaman por `prueba.llamar`, que devuelve el error como dato.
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
    // si psql se cae (el contenedor se paró), las llamadas que esperan fallan en vez de quedarse colgadas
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
// Como PostgREST: una lista de textos va a un parámetro text[]; un objeto, a jsonb.
const lit = (v) => Array.isArray(v) && v.every((x) => typeof x === "string")
  ? `array[${v.map((x) => `'${x.replace(/'/g, "''")}'`).join(", ")}]::text[]`
  : v === null || v === undefined ? "null" : typeof v === "object"
  ? `'${JSON.stringify(v).replace(/'/g, "''")}'::jsonb` : typeof v === "number" || typeof v === "boolean" ? String(v)
  : `'${String(v).replace(/'/g, "''")}'`;
const rpcPg = (esquema) => async (fn, args) => {
  const nombre = fn.includes(".") ? fn : `${esquema}.${fn}`;
  const a = Object.entries(args).map(([k, v]) => `${k} => ${lit(v)}`).join(", ");
  const q = `select coalesce(to_jsonb(r), 'null'::jsonb) from (select ${nombre}(${a}) as r) x`;
  const r = JSON.parse(await psql(`select prueba.llamar(${lit(q)})`));
  if ("error" in r) {
    if (process.env.PF_DEBUG) console.error(nombre, r.error);
    return { data: null, error: { code: /function .+ does not exist/.test(r.error) ? "42883" : "P0001", message: r.error } };
  }
  return { data: r.data, error: null };
};

const b64u = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const PLANES = {};
// Auth simulado: la firma de los tokens de las pruebas es «.firma»; cualquier otra no vale.
const FIRMA = async (t) => t.endsWith(".firma");

async function persona(aal = "aal1", hace = 0) {
  const uid = await psql(`insert into auth.users (email, encrypted_password, email_confirmed_at) values
    ('${Math.random().toString(36).slice(2)}@ejemplo.test', 'x', now()) returning id`);
  const sesion = await psql(`insert into auth.sessions (user_id) values ('${uid}') returning id`);
  return { uid, auth: "Bearer " + b64u({ alg: "ES256" }) + "." + b64u({ sub: uid, session_id: sesion,
    role: "authenticated", aal, amr: aal === "aal2" && hace !== null ? [{ method: "totp",
      timestamp: Math.floor(Date.now() / 1000) - hace }, { method: "password", timestamp: Math.floor(Date.now() / 1000) }]
      : [{ method: "password", timestamp: Math.floor(Date.now() / 1000) }] }) + ".firma" };
}

// Alguien del backoffice: con doble factor y un rol.
async function administrador(rol) {
  const yo = await persona("aal2");
  await psql(`insert into public.admin_roles (usuario_id, rol, dado_por) values ('${yo.uid}', '${rol}', 'prueba')`);
  return yo;
}

function entorno() {
  const sim = new StripeSimulado();
  const prov = stripe(CLAVE, sim.fetch, sim.reloj);
  const dp = { rpc: rpcPg("licencia"), proveedor: prov, secretos: [SECRETO], ahora: () => sim.t * 1000 };
  const dt = { rpc: rpcPg("licencia"), proveedor: prov, hmac: async (t) => "h" + t, verificar: FIRMA,
    env: { origenes: [WEB], web: WEB, aviso: "Empiezo ya y pierdo el desistimiento" } };
  const avisar = async (ev, secreto = SECRETO) => {
    const cuerpo = JSON.stringify(ev);
    const r = await pagos(new Request("https://x/pagos", { method: "POST",
      headers: { "Stripe-Signature": sim.firmar(cuerpo, sim.t, secreto) }, body: cuerpo }), dp);
    return { status: r.status, body: await r.json() };
  };
  const avisarTodos = async (evs) => {
    const out = [];
    for (const e of evs) out.push(await avisar(e));
    return out;
  };
  const pedir = async (yo, cuerpo) => {
    const r = await tienda(new Request("https://x/tienda", { method: "POST", headers: { Origin: WEB,
      ...(yo ? { Authorization: yo.auth } : {}) }, body: JSON.stringify(cuerpo) }), dt);
    return { status: r.status, body: await r.json() };
  };
  const buzon = [];                                       // correo simulado: lo que se habría mandado
  const da = { rpc: rpcPg("licencia"), proveedor: prov, hmac: async (t) => "h" + t, verificar: FIRMA,
    correo: { enviar: async (m) => { buzon.push(m); } }, env: { origenes: [WEB], web: WEB } };
  const mandar = async (yo, cuerpo, h = {}) => {
    const r = await admin(new Request("https://x/admin", { method: "POST", headers: { Origin: WEB,
      ...(yo ? { Authorization: yo.auth } : {}), ...h }, body: JSON.stringify(cuerpo) }), da);
    return { status: r.status, body: await r.json() };
  };
  return { sim, dp, dt, da, buzon, avisar, avisarTodos, pedir, mandar };
}

const contr = async (lid) => await psql(`select coalesce(string_agg(producto || ':' || estado, ',' order by producto, estado), '')
  from public.contrataciones where licencia_id = '${lid}'`);

// Compra completa por la tienda: devuelve la licencia y la suscripción.
async function comprar(E, yo, price = "price_des_m") {
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES[price], desistimiento: true });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  const ses = r.body.url.split("/").pop();
  const evs = E.sim.completarCheckout(ses);
  for (const x of await E.avisarTodos(evs)) assert.equal(x.status, 200, JSON.stringify(x.body));
  const sub = E.sim.sesiones[ses].subscription;
  const lid = await psql(`select licencia_id from public.suscripciones where ref = '${sub}'`);
  return { lid, sub, peticion: r.body.peticion };
}

after(() => db?.cerrar());

const conPg = { skip: !PG && "sin PF_PG_CONTENEDOR" };

before(async () => {
  if (!PG) return;
  db = new Conexion(PG);
  await psql(`create schema if not exists prueba`);
  await psql(`create or replace function prueba.llamar(q text) returns jsonb language plpgsql as $f$
    declare r jsonb; begin execute q into r; return jsonb_build_object('data', r);
    exception when others then return jsonb_build_object('error', sqlerrm); end $f$`);
  for (const [price, prod, per] of [["price_des_m", "PF-DES", "mensual"], ["price_pho_m", "PF-PHO", "mensual"],
                                    ["price_all_a", "PF-ALL", "anual"], ["price_des_a", "PF-DES", "anual"],
                                    ["price_crv_m", "PF-CRV", "mensual"], ["price_all_m", "PF-ALL", "mensual"],
                                    ["price_pho_a", "PF-PHO", "anual"]]) {
    PLANES[price] = await psql(`insert into public.planes (producto, periodo, precio_cent, stripe_price)
      values ('${prod}', '${per}', 0, '${price}') on conflict (stripe_price) do update set activo = true returning id`);
  }
});

test("comprar de punta a punta: Checkout, aviso y «Listo»", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const sin = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, desistimiento: false });
  assert.equal(sin.status, 400);
  assert.equal(sin.body.error, "falta_desistimiento");
  const { lid, peticion } = await comprar(E, yo);
  const f = E.sim.sesiones[Object.keys(E.sim.sesiones).pop()]._form;
  assert.equal(f["automatic_tax[enabled]"], "true");                  // impuestos y condiciones en la página de pago
  assert.equal(f["custom_text[submit][message]"], "Empiezo ya y pierdo el desistimiento");
  assert.equal(f.success_url, `${WEB}/listo?p=${peticion}`);
  assert.equal(await contr(lid), "PF-DES:activa");
  const e = await E.pedir(yo, { accion: "estado", peticion });
  assert.deepEqual(e.body, { estado: "pagada", producto: "PHOOTFLOW DESIGN" });
  const m = await E.pedir(yo, { accion: "mis_licencias" });
  assert.equal(m.body.licencias[0].contrataciones[0].producto, "PF-DES");
  assert.equal(await psql(`select count(*) from public.facturas where licencia_id = '${lid}'`), "1");
  // otra compra se añade a la misma suscripción (prorrateo), no abre otro Checkout
  const otra = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_pho_m, desistimiento: true });
  assert.equal(otra.body.cambio, true);
  for (const x of await E.avisarTodos(E.sim.sacar())) assert.equal(x.status, 200);
  assert.equal(await contr(lid), "PF-DES:activa,PF-PHO:activa");
  const portal = await E.pedir(yo, { accion: "portal" });
  assert.match(portal.body.url, /^https:\/\/billing\.stripe\.test\//);
});

test("aviso con firma mala: 401 y nada cambia", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, desistimiento: true });
  const evs = E.sim.completarCheckout(r.body.url.split("/").pop());
  const antes = await psql("select count(*) from public.pagos_eventos");
  for (const ev of evs) assert.equal((await E.avisar(ev, "whsec_de_otro")).status, 401);
  assert.equal(await psql("select count(*) from public.pagos_eventos"), antes);
  assert.equal(await psql(`select count(*) from public.contrataciones c join public.licencias l on l.id = c.licencia_id
    where l.cuenta_id = '${yo.uid}'`), "0");
});

test("avisos repetidos: se aplican una vez", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, desistimiento: true });
  const evs = E.sim.completarCheckout(r.body.url.split("/").pop());
  const res = await E.avisarTodos([evs[0], evs[0], evs[1], evs[0], evs[2], evs[2]]);
  assert.deepEqual(res.map((x) => x.status), [200, 200, 200, 200, 200, 200]);
  assert.deepEqual(res.map((x) => !!x.body.repetido), [false, true, false, true, false, true]);
  assert.equal(await psql(`select intentos from public.pagos_eventos where id = '${evs[0].id}'`), "1");
  const lid = await psql(`select id from public.licencias where cuenta_id = '${yo.uid}'`);
  assert.equal(await contr(lid), "PF-DES:activa");
  assert.equal(await psql(`select count(*) from public.contrataciones where licencia_id = '${lid}'`), "1");
});

test("avisos desordenados: manda lo que dice Stripe ahora", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, desistimiento: true });
  const alta = E.sim.completarCheckout(r.body.url.split("/").pop());
  const sub = alta[1].data.object.id;
  E.sim.avanzar(31);
  const fin = E.sim.terminar(sub);
  // llega primero la baja y después, con retraso, el alta y la factura
  for (const x of await E.avisarTodos([fin[0], alta[2], alta[1], alta[0]])) assert.equal(x.status, 200);
  const lid = await psql(`select licencia_id from public.suscripciones where ref = '${sub}'`);
  assert.ok(["", "PF-DES:terminada"].includes(await contr(lid)), await contr(lid));   // nunca «activa»
});

test("impago: 14 días de gracia y después termina", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const { lid, sub } = await comprar(E, yo);
  E.sim.avanzar(30);
  for (const x of await E.avisarTodos(E.sim.fallarPago(sub))) assert.equal(x.status, 200);
  assert.equal(await contr(lid), "PF-DES:impagada");
  const gracia = await psql(`select to_char(gracia_hasta at time zone 'UTC', 'YYYY-MM-DD') from public.contrataciones
    where licencia_id = '${lid}'`);
  assert.equal(gracia, new Date((E.sim.t + 14 * 86400) * 1000).toISOString().slice(0, 10));
  E.sim.avanzar(3);                                                   // Stripe reintenta y vuelve a fallar
  for (const x of await E.avisarTodos(E.sim.fallarPago(sub))) assert.equal(x.status, 200);
  assert.equal(await psql(`select to_char(gracia_hasta at time zone 'UTC', 'YYYY-MM-DD') from public.contrataciones
    where licencia_id = '${lid}'`), gracia);                          // la gracia no se alarga
  E.sim.avanzar(11);
  for (const x of await E.avisarTodos(E.sim.terminar(sub))) assert.equal(x.status, 200);
  assert.equal(await contr(lid), "PF-DES:terminada");
});

test("impago que se paga a tiempo: vuelve a activa", conPg, async () => {
  const E = entorno();
  const { lid, sub } = await comprar(E, await persona());
  E.sim.avanzar(30);
  await E.avisarTodos(E.sim.fallarPago(sub));
  E.sim.avanzar(2);
  for (const x of await E.avisarTodos(E.sim.cobrar(sub))) assert.equal(x.status, 200);
  assert.equal(await psql(`select estado || ',' || (gracia_hasta is null) from public.contrataciones
    where licencia_id = '${lid}'`), "activa,true");
});

test("reembolso: el parcial no quita nada; el total quita el acceso y cancela en Stripe", conPg, async () => {
  const E = entorno();
  const { lid, sub } = await comprar(E, await persona());
  const cargo = E.sim.cargoDe(sub);
  for (const x of await E.avisarTodos(E.sim.reembolsar(cargo, 300))) assert.equal(x.status, 200);
  assert.equal(await contr(lid), "PF-DES:activa");
  const total = await E.avisarTodos(E.sim.reembolsar(cargo));
  assert.equal(total[0].body.hecho, "reembolso_total");
  assert.equal(await contr(lid), "PF-DES:terminada");
  assert.equal(E.sim.subs[sub].status, "canceled");                  // sin más cobros
  assert.equal(await psql(`select count(*) from public.devoluciones d join public.facturas f on f.id = d.factura_id
    where f.cargo = '${cargo}'`), "2");
  // el aviso de la baja que manda Stripe después no cambia nada
  for (const x of await E.avisarTodos(E.sim.sacar())) assert.equal(x.status, 200);
  assert.equal(await contr(lid), "PF-DES:terminada");
});

test("cancelación: sigue hasta el fin del periodo y después termina", conPg, async () => {
  const E = entorno();
  const { lid, sub } = await comprar(E, await persona());
  for (const x of await E.avisarTodos(E.sim.cancelarAlFinal(sub))) assert.equal(x.status, 200);
  assert.equal(await psql(`select estado || ',' || cancelar_al_final from public.contrataciones where licencia_id = '${lid}'`),
    "activa,true");
  E.sim.avanzar(30);
  for (const x of await E.avisarTodos(E.sim.terminar(sub))) assert.equal(x.status, 200);
  assert.equal(await contr(lid), "PF-DES:terminada");
});

test("disputa: suspendida mientras dura; ganada, vuelve", conPg, async () => {
  const E = entorno();
  const { lid, sub } = await comprar(E, await persona());
  const { d, eventos } = E.sim.disputar(E.sim.cargoDe(sub));
  for (const x of await E.avisarTodos(eventos)) assert.equal(x.status, 200);
  assert.equal(await contr(lid), "PF-DES:suspendida");
  for (const x of await E.avisarTodos(E.sim.cerrarDisputa(d.id, true))) assert.equal(x.status, 200);
  assert.equal(await contr(lid), "PF-DES:activa");
});

test("aviso sin dueño: 200, apuntado como huérfano y no da nada", conPg, async () => {
  const E = entorno();
  const { eventos } = E.sim.suscripcion({ licencia: "00000000-0000-4000-8000-000000000000", cuenta: (await persona()).uid },
    "price_des_m");
  const r = await E.avisar(eventos[0]);
  assert.equal(r.status, 200);
  assert.equal(r.body.huerfano, true);
  assert.equal(await psql(`select error from public.pagos_eventos where id = '${eventos[0].id}'`), "huerfano");
});

test("Stripe caído: 500 para que reintente, y el reintento se aplica", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, desistimiento: true });
  const evs = E.sim.completarCheckout(r.body.url.split("/").pop());
  E.sim.caido = true;
  assert.equal((await E.avisar(evs[1])).status, 500);
  assert.match(await psql(`select error from public.pagos_eventos where id = '${evs[1].id}'`), /^proveedor:/);
  E.sim.caido = false;
  const otra = await E.avisar(evs[1]);
  assert.equal(otra.status, 200);
  assert.equal(await psql(`select intentos || ',' || (procesado is not null) from public.pagos_eventos
    where id = '${evs[1].id}'`), "2,true");
});

test("prueba gratuita: 30 días (D-273, de la tarifa), una por cuenta y una por PC; comprar no pierde días", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const h = [...Array(32)].map(() => "0123456789abcdef"[Math.floor(Math.random() * 16)]).join("");
  const r = await E.pedir(yo, { accion: "prueba", huella: h.toUpperCase() });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.match(r.body.clave, /^PF-/);
  const dias = (Date.parse(r.body.hasta) - Date.now()) / 86400000;
  assert.ok(dias > 29.9 && dias < 30.01, String(dias));
  assert.equal(r.body.dias, 30);
  assert.equal((await E.pedir(yo, { accion: "prueba", huella: "cd".repeat(16) })).body.error, "prueba_usada");
  const otro = await persona();
  const r2 = await E.pedir(otro, { accion: "prueba", huella: h });
  assert.equal(r2.status, 409);
  assert.equal(r2.body.error, "prueba_usada_equipo");
  assert.equal((await E.pedir(otro, { accion: "prueba", huella: "no-hex" })).status, 400);
  const { lid } = await comprar(E, yo, "price_all_a");
  assert.equal(lid, r.body.licencia_id);                              // la misma licencia
  const m = (await E.pedir(yo, { accion: "mis_licencias" })).body.licencias;
  assert.equal(m.length, 1);
  assert.ok(m[0].prueba_hasta);
});

test("sin Stripe encendido: comprar 503, lo demás funciona", conPg, async () => {
  const E = entorno();
  E.dt.proveedor = null;
  const yo = await persona();
  assert.equal((await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, desistimiento: true })).status, 503);
  assert.equal((await E.pedir(yo, { accion: "mis_licencias" })).status, 200);
  const p = await E.pedir(null, { accion: "precios" });
  assert.ok(p.body.productos.some((x) => x.producto === "PF-DES" && x.planes.length));
  assert.ok(!JSON.stringify(p.body).includes("price_"));
});

// ------------------------------------------------------------------------------- backoffice (función admin, 010)
test("permisos por rol: el JSON común", () => {
  assert.ok(permisosDe("owner").includes("roles.dar"));
  assert.ok(!permisosDe("soporte").includes("pagos.devolver"));
  assert.ok(permisosDe("finanzas").includes("pagos.devolver"));
  assert.deepEqual(permisosDe("dios"), []);
  assert.deepEqual(permisosDe(null), []);
});

test("admin: sin doble factor, sin rol o sin permiso no entra", conPg, async () => {
  const E = entorno();
  assert.equal((await E.mandar(null, { accion: "yo" })).status, 401);
  const sin2fa = await persona("aal1");
  await psql(`insert into public.admin_roles (usuario_id, rol) values ('${sin2fa.uid}', 'owner')`);
  assert.deepEqual(await E.mandar(sin2fa, { accion: "yo" }), { status: 403, body: { error: "doble_factor" } });
  // el código del móvil caduca aunque la sesión siga abierta; sin su hora, o con una del futuro, tampoco vale
  for (const hace of [3700, null, -7200]) {
    const vieja = await persona("aal2", hace);
    await psql(`insert into public.admin_roles (usuario_id, rol) values ('${vieja.uid}', 'owner')`);
    assert.deepEqual(await E.mandar(vieja, { accion: "founder_lista" }), { status: 403, body: { error: "doble_factor" } });
  }
  const cliente = await persona("aal2");
  assert.deepEqual(await E.mandar(cliente, { accion: "yo" }), { status: 403, body: { error: "sin_permiso" } });
  const soporte = await administrador("soporte");
  const yo = await E.mandar(soporte, { accion: "yo" });
  assert.equal(yo.body.rol, "soporte");
  assert.equal((await E.mandar(soporte, { accion: "devolver", factura: crypto.randomUUID(), motivo: "porque sí" }))
    .body.error, "sin_permiso");
  assert.equal((await E.mandar(soporte, { accion: "rol_poner", usuario: soporte.uid, rol: "owner",
    motivo: "subirme" })).body.error, "sin_permiso");
  assert.equal((await E.mandar(soporte, { accion: "nada" })).status, 400);
});

test("admin: buscar y ficha; la clave entera solo con motivo y queda auditada", conPg, async () => {
  const E = entorno();
  const cli = await persona();
  const { lid } = await comprar(E, cli);
  const correo = await psql(`select email from auth.users where id = '${cli.uid}'`);
  const sop = await administrador("soporte");
  const b = await E.mandar(sop, { accion: "buscar", texto: correo.slice(0, 8) });
  assert.deepEqual(b.body.clientes.map((c) => c.cuenta), [cli.uid]);
  const f = await E.mandar(sop, { accion: "cliente", cuenta: cli.uid });
  assert.equal(f.status, 200);
  assert.equal(f.body.cliente.claves, undefined);
  assert.equal(f.body.cliente.licencias[0].licencia, lid);
  assert.equal(f.body.cliente.suscripciones.length, 1);
  assert.equal((await E.mandar(sop, { accion: "claves", cuenta: cli.uid })).body.error, "sin_permiso");
  const own = await administrador("owner");
  assert.equal((await E.mandar(own, { accion: "claves", cuenta: cli.uid })).body.error, "falta_motivo");
  const c = await E.mandar(own, { accion: "claves", cuenta: cli.uid, motivo: "el cliente lo pide por correo" });
  assert.equal(c.body.claves[0].licencia, lid);
  assert.equal(await psql(`select count(*) from public.admin_auditoria where usuario_id = '${own.uid}'
    and accion = 'claves' and objeto = 'cuenta:${cli.uid}'`), "1");
  assert.equal((await E.mandar(sop, { accion: "cliente", cuenta: crypto.randomUUID() })).status, 404);
});

test("admin: devolver parte y luego el resto (el aviso quita el acceso al final)", conPg, async () => {
  const E = entorno();
  const cli = await persona();
  const { lid, sub } = await comprar(E, cli);
  const fin = await administrador("finanzas");
  const factura = await psql(`select id from public.facturas where suscripcion_ref = '${sub}'`);
  const total = Number(await psql(`select importe_cent from public.facturas where id = '${factura}'`));
  assert.ok(total > 1, "la compra simulada tiene importe");
  assert.equal((await E.mandar(fin, { accion: "devolver", factura, importe_cent: 1 })).body.error, "falta_motivo");
  assert.equal((await E.mandar(fin, { accion: "devolver", factura, importe_cent: total + 1, motivo: "demasiado" }))
    .body.error, "importe");
  const p = await E.mandar(fin, { accion: "devolver", factura, importe_cent: 1, motivo: "un céntimo de prueba" });
  assert.equal(p.status, 200, JSON.stringify(p.body));
  assert.equal(p.body.total, false);
  for (const x of await E.avisarTodos(E.sim.sacar())) assert.equal(x.status, 200);
  assert.match(await contr(lid), /activa/);                     // parcial: sigue teniéndolo
  const r = await E.mandar(fin, { accion: "devolver", factura, motivo: "el cliente desiste" });
  assert.equal(r.body.importe_cent, total - 1);
  assert.equal(r.body.total, true);
  for (const x of await E.avisarTodos(E.sim.sacar())) assert.equal(x.status, 200);
  assert.doesNotMatch(await contr(lid), /activa/);
  assert.equal((await E.mandar(fin, { accion: "devolver", factura, motivo: "otra vez" })).body.error, "importe");
  assert.equal(await psql(`select count(*) from public.admin_auditoria where usuario_id = '${fin.uid}'
    and accion = 'devolver'`), "2");
});

test("admin: reprocesar un aviso que falló", conPg, async () => {
  const E = entorno();
  const cli = await persona();
  const { lid, sub } = await comprar(E, cli);
  const fin = await administrador("finanzas");
  // un aviso apuntado con error (p. ej. la base cayó a mitad): se vuelve a procesar pidiendo el estado al proveedor
  E.sim.subs[sub].cancel_at_period_end = true;
  const id = "evt_reproc_" + Math.random().toString(36).slice(2, 8);
  await psql(`insert into public.pagos_eventos (id, tipo, ref_objeto, error, intentos)
    values ('${id}', 'customer.subscription.updated', '${sub}', 'sql:error', 1)`);
  const pend = await E.mandar(fin, { accion: "pagos_pendientes" });
  assert.ok(pend.body.eventos.some((e) => e.id === id));
  const r = await E.mandar(fin, { accion: "reprocesar", evento: id });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(await psql(`select procesado is not null and error is null from public.pagos_eventos where id = '${id}'`),
    "t");
  assert.equal(await psql(`select bool_and(cancelar_al_final) from public.contrataciones where licencia_id = '${lid}'
    and origen = 'stripe' and estado <> 'terminada'`), "t");
  assert.equal((await E.mandar(fin, { accion: "reprocesar", evento: id })).body.error, "ya_procesado");
  assert.equal((await E.mandar(fin, { accion: "reprocesar", evento: "evt_no_existe" })).status, 404);
  assert.equal((await E.mandar(fin, { accion: "reprocesar", evento: "no es un id" })).status, 400);
});

test("admin: alargar la prueba, liberar un equipo y dar roles, todo auditado", conPg, async () => {
  const E = entorno();
  const cli = await persona();
  const h = Array.from({ length: 64 }, () => "0123456789abcdef"[Math.floor(Math.random() * 16)]).join("");
  const lid = (await E.pedir(cli, { accion: "prueba", huella: h })).body.licencia_id;
  const sop = await administrador("soporte");
  assert.equal((await E.mandar(sop, { accion: "prueba_alargar", cuenta: cli.uid, dias: 7 })).body.error,
    "falta_motivo");
  const a = await E.mandar(sop, { accion: "prueba_alargar", cuenta: cli.uid, dias: 7, motivo: "no pudo probarlo" });
  assert.equal(a.status, 200, JSON.stringify(a.body));
  assert.ok(Date.parse(a.body.hasta) - Date.parse(a.body.antes) > 6.9 * 86400000);
  const lic = lid ?? await psql(`select licencia_id from public.pruebas where cuenta_id = '${cli.uid}'`);
  const eq = await psql(`insert into public.equipos (licencia_id, huella, nombre) values ('${lic}', 'hx${h.slice(2)}',
    'PC viejo') returning id`);
  assert.equal((await E.mandar(sop, { accion: "liberar", equipo: eq, motivo: "PC robado" })).status, 200);
  assert.equal(await psql(`select count(*) from public.equipos where id = '${eq}'`), "0");
  const own = await administrador("owner");
  const r = await E.mandar(own, { accion: "rol_poner", usuario: sop.uid, rol: "finanzas", motivo: "cambia de tarea" });
  assert.deepEqual(r.body, { antes: "soporte", despues: "finanzas" });
  const aud = await E.mandar(own, { accion: "auditoria", n: 20 });
  const mias = aud.body.filas.filter((f) => [sop.uid, own.uid].includes(f.usuario_id)).map((f) => f.accion);
  assert.deepEqual(mias.sort(), ["liberar", "prueba_alargar", "rol_poner"]);
  assert.ok(aud.body.filas.every((f) => !("clave" in (f.despues ?? {}))));
});

// ------------------------------------------------------------------------------- cambiar de plan (§2.3)
const precios = (E, sub) => E.sim.subs[sub].items.data.map((x) => x.price.id).sort().join(",");
const pasar = async (E, evs = E.sim.sacar()) => {
  for (const x of await E.avisarTodos(evs)) assert.equal(x.status, 200, JSON.stringify(x.body));
};

test("subir DESIGN → CREATIVE: se cambia el elemento, no se paga dos veces y no hay hueco", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const { lid, sub } = await comprar(E, yo);
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_crv_m, desistimiento: true });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.deepEqual([r.body.cambio, r.body.cuando], [true, "ahora"]);
  assert.equal(r.body.url, undefined);                                   // ni Checkout ni otra suscripción
  assert.equal(precios(E, sub), "price_crv_m");
  await pasar(E);
  assert.equal(await contr(lid), "PF-CRV:activa,PF-DES:terminada");
  assert.equal(await psql(`select count(*) from public.suscripciones where licencia_id = '${lid}'`), "1");
  assert.equal((await E.pedir(yo, { accion: "estado", peticion: r.body.peticion })).body.estado, "pagada");
  const m = (await E.pedir(yo, { accion: "mis_licencias" })).body.licencias[0];
  assert.deepEqual(m.contrataciones.map((c) => c.producto), ["PF-CRV"]);
});

test("doble clic y avisos repetidos o desordenados: el cambio se hace una vez", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const { lid, sub } = await comprar(E, yo);
  const [a, b] = await Promise.all([1, 2].map(() =>
    E.pedir(yo, { accion: "comprar", plan: PLANES.price_crv_m, desistimiento: true })));
  assert.equal(a.status, 200, JSON.stringify(a.body));
  assert.equal(b.status, 200, JSON.stringify(b.body));
  assert.equal(a.body.peticion, b.body.peticion);
  assert.equal(E.sim.cambiosAplicados, 1);
  assert.equal(precios(E, sub), "price_crv_m");
  const evs = E.sim.sacar();
  await pasar(E, [...evs].reverse());
  await pasar(E, evs);
  assert.equal(await contr(lid), "PF-CRV:activa,PF-DES:terminada");
  // y otro clic cuando ya llegó: ya lo tiene
  assert.equal((await E.pedir(yo, { accion: "comprar", plan: PLANES.price_crv_m, desistimiento: true })).body.error,
    "ya_incluido");
});

test("DESIGN + PHOTOGRAPHY → COMPLETE: los dos elementos pasan a uno", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const { lid, sub } = await comprar(E, yo);
  await E.pedir(yo, { accion: "comprar", plan: PLANES.price_pho_m, desistimiento: true });
  await pasar(E);
  assert.equal(precios(E, sub), "price_des_m,price_pho_m");
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_all_m, desistimiento: true });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(precios(E, sub), "price_all_m");
  await pasar(E);
  assert.equal(await contr(lid), "PF-ALL:activa,PF-DES:terminada,PF-PHO:terminada");
});

test("mensual → anual: ya, en el mismo elemento; un plan anual de otro producto no se mezcla", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const { lid, sub } = await comprar(E, yo);
  const si = E.sim.subs[sub].items.data[0].id;
  const otro = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_pho_a, desistimiento: true });
  assert.deepEqual([otro.status, otro.body.error], [409, "periodo_distinto"]);
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_a, desistimiento: true });
  assert.equal(r.body.cuando, "ahora");
  assert.equal(E.sim.subs[sub].items.data[0].id, si);
  await pasar(E);
  assert.equal(await contr(lid), "PF-DES:activa");
  assert.equal(await psql(`select pl.periodo from public.contrataciones c join public.planes pl on pl.id = c.plan_id
    where c.licencia_id = '${lid}'`), "anual");
});

test("bajar CREATIVE → DESIGN: al final del periodo, sin perder nada antes", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const { lid, sub } = await comprar(E, yo, "price_crv_m");
  const sin = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, desistimiento: true });
  assert.equal(sin.body.error, "ya_incluido");                          // comprar lo que ya tiene no baja de plan
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, bajar: true });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.cuando, "fin");
  assert.ok(r.body.fin);
  const otra = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, bajar: true });   // doble clic
  assert.equal(otra.body.peticion, r.body.peticion);
  assert.equal(Object.keys(E.sim.programas).length, 1);
  await pasar(E);
  assert.equal(await contr(lid), "PF-CRV:activa");                      // hasta el final, lo que pagó
  const m = (await E.pedir(yo, { accion: "mis_licencias" })).body.licencias[0];
  assert.equal(m.cambio_programado.producto, "PHOOTFLOW DESIGN");
  assert.equal((await E.pedir(yo, { accion: "estado", peticion: r.body.peticion })).body.estado, "programada");
  E.sim.avanzar(31);
  await pasar(E, E.sim.cobrar(sub));
  assert.equal(precios(E, sub), "price_des_m");
  assert.equal(await contr(lid), "PF-CRV:terminada,PF-DES:activa");
  assert.equal((await E.pedir(yo, { accion: "estado", peticion: r.body.peticion })).body.estado, "pagada");
  assert.equal((await E.pedir(yo, { accion: "mis_licencias" })).body.licencias[0].cambio_programado, null);
});

test("anual → mensual: también al final del periodo", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const { lid, sub } = await comprar(E, yo, "price_des_a");
  assert.equal((await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, desistimiento: true })).body.error,
    "ya_incluido");
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_des_m, bajar: true });
  assert.equal(r.body.cuando, "fin");
  E.sim.avanzar(30);
  await pasar(E, E.sim.cobrar(sub));                                     // a mitad del año: aún no
  assert.equal(precios(E, sub), "price_des_a");
  E.sim.avanzar(340);
  await pasar(E, E.sim.cobrar(sub));
  assert.equal(precios(E, sub), "price_des_m");
  // Stripe pone un elemento nuevo: la contratación anual termina y la mensual empieza en el mismo aviso
  assert.equal(await contr(lid), "PF-DES:activa,PF-DES:terminada");
});

test("si el cobro del cambio falla, no cambia nada y se puede volver a pedir", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const { lid, sub } = await comprar(E, yo);
  E.sim.fallarCambios = true;
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_crv_m, desistimiento: true });
  assert.equal(r.status, 200);
  await pasar(E);
  assert.equal(precios(E, sub), "price_des_m");
  assert.equal(await contr(lid), "PF-DES:activa");
  assert.equal((await E.pedir(yo, { accion: "estado", peticion: r.body.peticion })).body.estado, "creada");
});

test("Stripe caído al cambiar: 503, la petición se cierra y el siguiente clic pide otra", conPg, async () => {
  const E = entorno();
  const yo = await persona();
  const { lid, sub } = await comprar(E, yo);
  E.sim.caido = true;
  const r = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_crv_m, desistimiento: true });
  assert.equal(r.status, 503);
  E.sim.caido = false;
  const r2 = await E.pedir(yo, { accion: "comprar", plan: PLANES.price_crv_m, desistimiento: true });
  assert.equal(r2.status, 200, JSON.stringify(r2.body));
  await pasar(E);
  assert.equal(precios(E, sub), "price_crv_m");
  assert.equal(await contr(lid), "PF-CRV:activa,PF-DES:terminada");
});

// ------------------------------------------------------------------------------- backoffice: contratación y planes
test("admin: contratar a mano, cambiar y retirar; lo de Stripe no se toca", conPg, async () => {
  const E = entorno();
  const cli = await persona();
  const { lid } = await comprar(E, cli);                                // PF-DES de Stripe
  const own = await administrador("owner");
  const sop = await administrador("soporte");
  assert.equal((await E.mandar(sop, { accion: "contratar", licencia: lid, producto: "PF-PHO", motivo: "cortesía" }))
    .body.error, "sin_permiso");
  assert.equal((await E.mandar(own, { accion: "contratar", licencia: lid, producto: "PF-PHO" })).body.error,
    "falta_motivo");
  const c = await E.mandar(own, { accion: "contratar", licencia: lid, producto: "PF-PHO", motivo: "cortesía de feria" });
  assert.equal(c.status, 200, JSON.stringify(c.body));
  assert.equal(c.body.origen, "manual");
  assert.equal((await E.mandar(own, { accion: "contratar", licencia: lid, producto: "PF-DES", motivo: "otra vez" }))
    .body.error, "ya_incluido");
  const f = await E.mandar(sop, { accion: "licencia", licencia: lid });
  const stripeC = f.body.contrataciones.find((x) => x.origen === "stripe");
  assert.equal((await E.mandar(own, { accion: "contratacion", id: stripeC.id, cambios: { estado: "terminada" },
    motivo: "quitarla a mano" })).body.error, "de_stripe");
  assert.equal((await E.mandar(own, { accion: "contratacion", id: c.body.id, cambios: { estado: "impagada" },
    motivo: "probar" })).body.error, "falta_gracia");
  const t = await E.mandar(own, { accion: "contratacion", id: c.body.id, cambios: { estado: "terminada" },
    motivo: "se acabó la feria" });
  assert.equal(t.body.estado, "terminada");
  assert.equal(await contr(lid), "PF-DES:activa,PF-PHO:terminada");
  assert.equal(await psql(`select count(*) from public.historial where licencia_id = '${lid}'
    and accion in ('contratar', 'cambiar')`), "2");
});

test("admin: conceder un derecho y quitarlo", conPg, async () => {
  const E = entorno();
  const cli = await persona();
  const { lid } = await comprar(E, cli);
  const own = await administrador("owner");
  const k = await E.mandar(own, { accion: "conceder", licencia: lid, derecho: "environment.flow.access",
    hasta: "2027-06-01T00:00:00Z", motivo: "probar FLOW para un álbum" });
  assert.equal(k.status, 200, JSON.stringify(k.body));
  assert.equal((await E.mandar(own, { accion: "conceder", licencia: lid, derecho: "no.existe",
    motivo: "derecho inventado" })).body.error, "peticion");
  const q = await E.mandar(own, { accion: "quitar_concesion", id: k.body.id, motivo: "ya no hace falta" });
  assert.ok(Date.parse(q.body.hasta) <= Date.now() + 120_000);           // lo pone el reloj de la base, que puede ir por delante
  const l = await E.mandar(own, { accion: "licencia", licencia: lid });
  assert.equal(l.body.concesiones.length, 1);                           // no se borra: queda con su fin
});

test("admin: un plan nuevo solo si el precio de Stripe cuadra", conPg, async () => {
  const E = entorno();
  const own = await administrador("owner");
  const fin = await administrador("finanzas");
  const price = "price_nuevo_" + Math.random().toString(36).slice(2, 8) + "_m";
  E.sim.precio(price, { importe: 1299, moneda: "eur", intervalo: "month" });
  const base = { accion: "plan_crear", producto: "PF-DES", periodo: "mensual", moneda: "EUR", stripe_price: price,
    motivo: "precio de lanzamiento" };
  assert.equal((await E.mandar(fin, { ...base, precio_cent: 1299 })).body.error, "sin_permiso");
  const mal = await E.mandar(own, { ...base, precio_cent: 999 });
  assert.equal(mal.status, 409);
  assert.equal(mal.body.error, "precio_no_cuadra");
  assert.equal(mal.body.stripe.importe_cent, 1299);
  assert.equal((await E.mandar(own, { ...base, precio_cent: 1299, periodo: "anual" })).body.error, "precio_no_cuadra");
  assert.equal((await E.mandar(own, { ...base, precio_cent: 1299, stripe_price: "price_no_esta" })).status, 404);
  const ok = await E.mandar(own, { ...base, precio_cent: 1299 });
  assert.equal(ok.status, 200, JSON.stringify(ok.body));
  assert.equal((await E.mandar(own, { ...base, precio_cent: 1299 })).body.error, "precio_usado");
  const ls = await E.mandar(fin, { accion: "planes" });
  assert.ok(ls.body.planes.some((p) => p.stripe_price === price && p.activo));
  const off = await E.mandar(own, { accion: "plan_activo", plan: ok.body.id, activo: false, motivo: "fin de oferta" });
  assert.equal(off.body.activo, false);
});

// ------------------------------------------------------------------------------- founder (D-272, 011)
const correoDe = async (yo) => await psql(`select email from auth.users where id = '${yo.uid}'`);
const tokenDe = (m) => new URL(m.texto.match(/https?:\/\/\S+/)[0]).searchParams.get("t");

test("founder: invitar por correo, aceptar con la cuenta y verlo en Licencias, sin Stripe", conPg, async () => {
  const E = entorno();
  const own = await administrador("owner");
  const yo = await persona();
  const correo = await correoDe(yo);
  const r = await E.mandar(own, { accion: "founder_invitar", correo: correo.toUpperCase(), opciones: ["PF-DES", "PF-PHO"],
    nota: "fotógrafa amiga, beta" });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.enviado, true);
  assert.equal(r.body.enlace, undefined);                                // el token solo va en el correo
  assert.equal(E.buzon.length, 1);
  const m = E.buzon[0];
  assert.equal(m.para, correo);
  assert.match(m.texto, /PHOOTFLOW PHOTOGRAPHY/);
  assert.match(m.texto, /Sin fecha de fin/);
  assert.doesNotMatch(m.texto, /€|tarjeta de crédito|beta/);             // sin precio y sin la nota interna
  const token = tokenDe(m);
  assert.equal(await psql(`select count(*) from public.founder_invitaciones where huella like '%${token}%'`), "0");
  const ac = await E.pedir(yo, { accion: "founder", token });
  assert.equal(ac.status, 200, JSON.stringify(ac.body));
  const l = (await E.pedir(yo, { accion: "mis_licencias" })).body.licencias[0];
  assert.equal(l.founder.hasta, null);
  assert.deepEqual(l.founder.nombres, ["PHOOTFLOW PHOTOGRAPHY", "PHOOTFLOW DESIGN"]);
  assert.deepEqual(l.contrataciones, []);
  assert.equal(l.suscripcion, null);
  assert.equal(E.sim.llamadas.length, 0);                                // Stripe ni se entera
  // otra cuenta con el mismo enlace: ya no vale
  assert.equal((await E.pedir(await persona(), { accion: "founder", token })).body.error, "usada");
});

test("founder: ver la invitación antes de aceptarla (014), sin el correo y sin aceptar nada", conPg, async () => {
  const E = entorno();
  const own = await administrador("owner");
  const yo = await persona();
  const correo = await correoDe(yo);
  await E.mandar(own, { accion: "founder_invitar", correo, opciones: ["PF-PHO"], hasta: "2030-01-01T00:00:00Z" });
  const token = tokenDe(E.buzon[0]);
  const v = await E.pedir(yo, { accion: "founder", token, ver: true });
  assert.equal(v.status, 200, JSON.stringify(v.body));
  assert.equal(v.body.estado, "pendiente");
  assert.equal(v.body.correo, "tuyo");
  assert.deepEqual(v.body.nombres, ["PHOOTFLOW PHOTOGRAPHY"]);
  assert.match(v.body.hasta, /^2030-01-01/);
  assert.ok(v.body.caduca);
  assert.doesNotMatch(JSON.stringify(v.body), new RegExp(correo.replace(/[.+]/g, "\\$&")));
  assert.deepEqual((await E.pedir(yo, { accion: "mis_licencias" })).body.licencias.map((l) => l.founder ?? null)
    .filter(Boolean), []);                                               // ver no concede nada
  const otra = await E.pedir(await persona(), { accion: "founder", token, ver: true });
  assert.equal(otra.body.correo, "otro");
  assert.equal((await E.pedir(yo, { accion: "founder", token: "x".repeat(43), ver: true })).status, 404);
  assert.equal((await E.pedir(yo, { accion: "founder", token })).status, 200);       // aceptar sigue igual
  const ya = await E.pedir(yo, { accion: "founder", token, ver: true });
  assert.equal(ya.body.estado, "aceptada");
  assert.equal(ya.body.ya, true);
  assert.equal((await E.pedir(await persona(), { accion: "founder", token, ver: true })).body.error, "usada");
});

test("founder: solo con ese correo; reenviar invalida el enlace anterior; sin correo, el enlace va a quien invita",
  conPg, async () => {
  const E = entorno();
  const own = await administrador("owner");
  const yo = await persona();
  const r = await E.mandar(own, { accion: "founder_invitar", correo: await correoDe(yo), opciones: ["todo"],
    hasta: "2028-01-01T00:00:00Z" });
  const viejo = tokenDe(E.buzon[0]);
  assert.match(E.buzon[0].texto, /Todo PhootFlow/);
  assert.match(E.buzon[0].texto, /hasta el 1 de enero de 2028/);
  assert.equal((await E.pedir(await persona(), { accion: "founder", token: viejo })).body.error, "otro_correo");
  const re = await E.mandar(own, { accion: "founder_reenviar", id: r.body.founder.id });
  assert.equal(re.status, 200, JSON.stringify(re.body));
  assert.equal((await E.pedir(yo, { accion: "founder", token: viejo })).status, 404);
  assert.equal((await E.pedir(yo, { accion: "founder", token: tokenDe(E.buzon[1]) })).status, 200);
  assert.equal((await E.mandar(own, { accion: "founder_invitar", correo: await correoDe(yo), opciones: ["PF-DES"] }))
    .body.error, "ya_tiene_founder");
  // sin proveedor de correo: el enlace, una vez, a quien invita
  E.da.correo = null;
  const otra = await persona();
  const s = await E.mandar(own, { accion: "founder_invitar", correo: await correoDe(otra), opciones: ["PF-DES"] });
  assert.equal(s.body.enviado, false);
  assert.match(s.body.enlace, new RegExp(`^${WEB}/founder\\?t=`));
  assert.equal((await E.pedir(otra, { accion: "founder", token: new URL(s.body.enlace).searchParams.get("t") })).status,
    200);
  // el correo falla: la invitación queda hecha y el enlace va a quien invita
  E.da.correo = { enviar: async () => { throw new Error("correo_fallo 502"); } };
  const otra2 = await persona();
  const f = await E.mandar(own, { accion: "founder_invitar", correo: await correoDe(otra2), opciones: ["PF-PHO"] });
  assert.equal(f.status, 200, JSON.stringify(f.body));
  assert.equal(f.body.enviado, false);
  assert.match(f.body.enlace, new RegExp(`^${WEB}/founder\\?t=`));
});

test("founder: cambiar, retirar e historial; solo el owner concede", conPg, async () => {
  const E = entorno();
  const own = await administrador("owner");
  const sop = await administrador("soporte");
  const yo = await persona();
  assert.equal((await E.mandar(sop, { accion: "founder_invitar", correo: await correoDe(yo), opciones: ["PF-DES"] }))
    .body.error, "sin_permiso");
  assert.equal((await E.mandar(own, { accion: "founder_invitar", correo: await correoDe(yo), opciones: ["PF-NADA"] }))
    .body.error, "peticion");
  const r = await E.mandar(own, { accion: "founder_invitar", correo: await correoDe(yo), opciones: ["PF-DES"] });
  const id = r.body.founder.id;
  await E.pedir(yo, { accion: "founder", token: tokenDe(E.buzon[0]) });
  const c = await E.mandar(own, { accion: "founder_cambiar", id, opciones: ["todo"], hasta: "2027-12-31T00:00:00Z" });
  assert.equal(c.status, 200, JSON.stringify(c.body));
  let l = (await E.pedir(yo, { accion: "mis_licencias" })).body.licencias[0];
  assert.deepEqual(l.founder.nombres, ["Todo PhootFlow"]);
  assert.ok(l.founder.hasta.startsWith("2027-12-31"));
  const sf = await E.mandar(own, { accion: "founder_cambiar", id, hasta: null });   // sin fin
  assert.equal(sf.body.hasta, null);
  assert.equal((await E.mandar(own, { accion: "founder_retirar", id })).body.estado, "retirada");
  l = (await E.pedir(yo, { accion: "mis_licencias" })).body.licencias[0];
  assert.equal(l.founder, null);
  const v = await E.mandar(sop, { accion: "founder_ver", id });            // soporte lo ve, no lo cambia
  assert.deepEqual(v.body.historial.map((e) => e.accion),
    ["founder_invitar", "founder_aceptar", "founder_cambiar", "founder_cambiar", "founder_retirar"]);
  assert.ok((await E.mandar(sop, { accion: "founder_lista" })).body.founders.some((f) => f.id === id));
  assert.equal(await psql(`select count(*) from public.admin_auditoria where objeto = 'founder:${id}'`), "4");   // aceptar lo hace la persona: va al historial
});

// ------------------------------------------------------------------------- precios (D-274, 012)
test("precios: la página recibe la tarifa y el total lo calcula el servidor, sin sesión", conPg, async () => {
  const E = entorno();
  const p = await E.pedir(null, { accion: "precios" });
  assert.equal(p.status, 200);
  assert.equal(p.body.tarifa.familia_cent, 1295);
  assert.equal(p.body.tarifa.prueba_dias, 30);
  const r = await E.pedir(null, { accion: "presupuesto", familias: ["PF-PHO", "PF-CRV", "PF-FSH"], periodo: "mensual" });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.total_cent, 2720);
  const a = await E.pedir(null, { accion: "presupuesto", familias: ["PF-PHO", "PF-CRV"], periodo: "anual" });
  assert.equal(a.body.total_cent, 23310);
  assert.equal((await E.pedir(null, { accion: "presupuesto", familias: ["PF-3D"], periodo: "mensual" })).body.error,
    "proximamente");
  const prox = await E.pedir(null, { accion: "presupuesto", familias: ["PF-PHO"], espacios: ["WS-LIVE"],
    periodo: "mensual", proximamente: true });
  assert.equal(prox.body.total_cent, 1790);
  for (const malo of [{ familias: [], periodo: "mensual" }, { familias: ["PF-PHO"], periodo: "x" },
    { familias: ["pf-pho"], periodo: "mensual" }, { familias: ["PF-PHO", "PF-PHO"], periodo: "mensual" },
    { familias: "PF-PHO", periodo: "mensual" }]) {
    assert.equal((await E.pedir(null, { accion: "presupuesto", ...malo })).status, 400, JSON.stringify(malo));
  }
});

// ------------------------------------------------------------------------- cestas (D-274 fase 2, 013)
const contrSet = async (lid) => (await contr(lid)).split(",").sort();

test("cestas: preparar precios, comprar dos familias, añadir una (se paga ya) y quitar otra (al final)", conPg,
  async () => {
  const E = entorno();
  const own = await administrador("owner");
  const yo = await persona();
  assert.equal((await E.pedir(yo, { accion: "comprar", familias: ["PF-PHO", "PF-CRV"], periodo: "mensual",
    desistimiento: true })).body.error, "precio_no_listo");               // sin preparar la tarifa, no se vende
  const t = await E.mandar(own, { accion: "tarifa" });
  assert.equal(t.status, 200, JSON.stringify(t.body));
  assert.equal(t.body.necesarios.length, 14);                            // 3 familias: 7 cestas × 2 periodos
  assert.equal((await E.mandar(own, { accion: "tarifa_preparar" })).body.error, "falta_motivo");
  const prep = await E.mandar(own, { accion: "tarifa_preparar", motivo: "abrir la venta D-274" });
  assert.equal(prep.status, 200, JSON.stringify(prep.body));
  assert.equal(prep.body.creados.length, 14);
  assert.equal((await E.mandar(own, { accion: "tarifa_preparar", motivo: "otra vez" })).body.creados.length, 0);
  const importes = Object.values(E.sim.precios).map((p) => p.unit_amount);
  for (const c of [1295, 2331, 2720, 12950, 23310, 27200]) assert.ok(importes.includes(c), String(c));

  // dos familias: un solo elemento con el importe del servidor
  const r = await E.pedir(yo, { accion: "comprar", familias: ["PF-CRV", "PF-PHO"], periodo: "mensual",
    desistimiento: true });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  const ses = r.body.url.split("/").pop();
  await pasar(E, E.sim.completarCheckout(ses));
  const sub = E.sim.sesiones[ses].subscription;
  const lid = await psql(`select licencia_id from public.suscripciones where ref = '${sub}'`);
  assert.equal(await contr(lid), "PF-PHO-CRV:activa");
  assert.equal(E.sim.precios[E.sim.subs[sub].items.data[0].price.id].unit_amount, 2331);
  let ml = (await E.pedir(yo, { accion: "mis_licencias" })).body;
  let m = ml.licencias[0];
  assert.deepEqual(m.contrataciones[0].familias.map((f) => f.nombre), ["Photography", "Creative"]);
  // «Licencias» (fase 3): lo que paga y cuándo se renueva; aún sin probar ni pagos acabados
  assert.deepEqual([m.pago.precio_cent, m.pago.periodo, m.pago.familias, m.pago.programado],
    [2331, "mensual", ["PF-PHO", "PF-CRV"], null]);
  assert.ok(m.pago.renueva);
  assert.deepEqual([ml.prueba_hasta, ml.pago_terminado], [null, false]);

  // añadir Fashion: ahora, en el mismo elemento (Stripe prorratea la diferencia: la parte que falta)
  const a = await E.pedir(yo, { accion: "comprar", familias: ["PF-PHO", "PF-CRV", "PF-FSH"], periodo: "mensual",
    desistimiento: true });
  assert.deepEqual([a.status, a.body.cuando], [200, "ahora"], JSON.stringify(a.body));
  await pasar(E);
  assert.equal(E.sim.subs[sub].items.data.length, 1);
  assert.equal(E.sim.precios[E.sim.subs[sub].items.data[0].price.id].unit_amount, 2720);
  assert.deepEqual(await contrSet(lid), ["PF-PHO-CRV-FSH:activa", "PF-PHO-CRV:terminada"]);
  const dchos = await psql(`select array_to_string(licencia.derechos_vivos('${lid}'), ',')`);
  for (const d of ["environment.events.access", "environment.flow.access", "environment.fashion.access"]) {
    assert.ok(dchos.includes(d), d);
  }

  // cambiar una por otra no: de una en una
  // quitar Creative: al final del periodo; hasta entonces sigue con todo
  assert.equal((await E.pedir(yo, { accion: "comprar", familias: ["PF-PHO", "PF-FSH"], periodo: "mensual",
    desistimiento: true })).body.error, "ya_incluido");
  const q = await E.pedir(yo, { accion: "comprar", familias: ["PF-PHO", "PF-FSH"], periodo: "mensual", bajar: true });
  assert.deepEqual([q.status, q.body.cuando], [200, "fin"], JSON.stringify(q.body));
  await pasar(E);
  m = (await E.pedir(yo, { accion: "mis_licencias" })).body.licencias[0];   // «Se acaba»: lo que quedará y su precio
  assert.deepEqual([m.pago.precio_cent, m.pago.programado.familias, m.pago.programado.precio_cent],
    [2720, ["PF-PHO", "PF-FSH"], 2331]);
  assert.deepEqual(await contrSet(lid), ["PF-PHO-CRV-FSH:activa", "PF-PHO-CRV:terminada"]);
  E.sim.avanzar(31);
  await pasar(E, E.sim.cobrar(sub));
  assert.equal(E.sim.precios[E.sim.subs[sub].items.data[0].price.id].unit_amount, 2331);   // dos familias, −10 %
  assert.deepEqual(await contrSet(lid), ["PF-PHO-CRV-FSH:terminada", "PF-PHO-CRV:terminada", "PF-PHO-FSH:activa"]);
  m = (await E.pedir(yo, { accion: "mis_licencias" })).body.licencias[0];
  assert.deepEqual(m.contrataciones.map((c) => c.familias.map((f) => f.producto)), [["PF-PHO", "PF-FSH"]]);

  assert.equal((await E.pedir(yo, { accion: "comprar", familias: ["PF-CRV", "PF-PHO"], periodo: "mensual",
    desistimiento: true })).body.error, "de_una_en_una");                 // Fashion por Creative: en dos pasos
  assert.equal((await E.pedir(yo, { accion: "comprar", familias: ["PF-3D"], periodo: "mensual",
    desistimiento: true })).body.error, "proximamente");
  assert.equal((await E.pedir(yo, { accion: "comprar", familias: ["PF-PHO"], periodo: "semanal",
    desistimiento: true })).status, 400);
});

test("founder: módulos sueltos y nº de ordenadores (021)", conPg, async () => {
  const E = entorno();
  const own = await administrador("owner");
  const yo = await persona();
  assert.equal((await E.mandar(own, { accion: "founder_invitar", correo: await correoDe(yo), opciones: ["env:sculpt"],
    equipos: 11 })).body.error, "peticion");
  assert.equal((await E.mandar(own, { accion: "founder_invitar", correo: await correoDe(yo), opciones: ["env:Nada!"] }))
    .body.error, "peticion");
  const r = await E.mandar(own, { accion: "founder_invitar", correo: await correoDe(yo),
    opciones: ["env:sculpt", "WS-TATTOO"], equipos: 4 });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal((await E.pedir(yo, { accion: "founder", token: tokenDe(E.buzon[0]) })).status, 200);
  const lid = await psql(`select licencia_id from public.founder_invitaciones where id = '${r.body.founder.id}'`);
  assert.equal(await psql(`select max_equipos from public.licencias where id = '${lid}'`), "4");
  assert.equal(await psql(`select count(*) from public.concesiones where licencia_id = '${lid}'
    and derecho = 'environment.sculpt.access' and hasta is null`), "1");
  const c = await E.mandar(own, { accion: "founder_cambiar", id: r.body.founder.id, equipos: 2 });
  assert.equal(c.status, 200, JSON.stringify(c.body));
  assert.equal(await psql(`select max_equipos from public.licencias where id = '${lid}'`), "2");
});


test("correo por Brevo: cuerpo, remitente, y un fallo no deja ver la clave", async () => {
  assert.deepEqual(remitente("PhootFlow <hola@phootflow.com>"), { name: "PhootFlow", email: "hola@phootflow.com" });
  assert.deepEqual(remitente("hola@phootflow.com"), { email: "hola@phootflow.com" });
  assert.equal(remitente("no es un correo"), null);
  assert.equal(brevo("", "hola@phootflow.com"), null);
  assert.equal(brevo("k", ""), null);
  const vistos = [];
  const ok = brevo("clave-secreta", "PhootFlow <hola@phootflow.com>", async (url, init) => {
    vistos.push({ url, init });
    return new Response('{"messageId":"x"}', { status: 201 });
  });
  await ok.enviar({ para: "ana@ejemplo.com", asunto: "Hola", texto: "Texto" });
  assert.equal(vistos[0].url, BREVO_URL);
  assert.equal(vistos[0].init.headers["api-key"], "clave-secreta");
  assert.deepEqual(JSON.parse(vistos[0].init.body), { sender: { name: "PhootFlow", email: "hola@phootflow.com" },
    to: [{ email: "ana@ejemplo.com" }], subject: "Hola", textContent: "Texto" });
  const mal = brevo("clave-secreta", "hola@phootflow.com", async () =>
    new Response('{"message":"Key not found: clave-secreta"}', { status: 401 }));
  await assert.rejects(mal.enviar({ para: "a@b.co", asunto: "x", texto: "y" }), (e) => {
    assert.equal(e.message, "correo_fallo 401");
    assert.ok(!e.message.includes("clave-secreta"));
    return true;
  });
});
