// Verificación en dos pasos (D-491, piezas A y B) en las funciones `cuenta`, `tienda` y `licencias`, con Node y un rpc
// falso que imita lo que responde la 023 (que se prueba aparte en tests/test_dos_pasos_sql.py). Lo lanza
// tests/test_dos_pasos_funcion.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { manejar as cuenta, normalizarCodigo } from "../servidor_licencias/functions/cuenta/logica.ts";
import { manejar as tienda } from "../servidor_licencias/functions/tienda/logica.ts";
import { manejar as licencias } from "../servidor_licencias/functions/licencias/logica.ts";

const U = "11111111-1111-4111-8111-111111111111";
const S = "22222222-2222-4222-8222-222222222222";
const ORIGEN = "https://cuenta.phootflow.com";
const b64u = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const tok = (c = {}) => b64u({ alg: "ES256" }) + "." + b64u({ sub: U, session_id: S, role: "authenticated", aal: "aal1",
  amr: [{ method: "password", timestamp: Math.floor(Date.now() / 1000) - 30 }], ...c }) + ".firma";

function base(st) {
  // Lo que hace la 023, en pequeño: un factor, un paso, códigos por huella, retirada.
  return async (fn, args) => {
    const f = fn.replace(/^identidad\./, "");
    st.llamadas.push(f);
    const ok = (d) => ({ data: d, error: null });
    const de023 = ["segundo_paso", "consentir", "consentimiento_usar", "dos_pasos_estado", "codigos_guardar", "codigo_usar", "retirada_pedir",
      "retirada_parar", "retirada_parar_mia", "retirada_completar", "retiradas_avisar", "correo_de"];
    if (st.sin023 && de023.includes(f)) return { data: null, error: { code: "PGRST202", message: "x" } };
    switch (f) {
      case "sesion_valida": case "sesion_existe": return ok(true);
      case "limite": st.lim[args.clave] = (st.lim[args.clave] || 0) + 1; return ok(st.lim[args.clave] <= args.maximo);
      case "tocar": return ok(null);
      case "perfil": return ok({ id: U });
      case "segundo_paso": return ok(st.paso);
      case "consentir": if (st.aal2 && args.huella) st.apuntes.push(args.huella); return ok(st.aal2 ? "ok" : "codigo");
      case "consentimiento_usar": {
        const i = st.apuntes.indexOf(args.huella);
        if (i < 0) return ok(false);
        st.apuntes.splice(i, 1); return ok(true);
      }
      case "dos_pasos_estado": return ok({ paso: st.paso, tiene: true, codigos: st.huellas.filter((h) => !st.usadas.has(h)).length });
      case "codigos_guardar": st.huellas = [...args.huellas]; st.usadas.clear(); return ok(10);
      case "codigo_usar":
        if (!st.huellas.includes(args.huella) || st.usadas.has(args.huella)) return ok(false);
        st.usadas.add(args.huella); st.paso = "poner_movil"; return ok(true);
      case "correo_de": return ok("ana@ejemplo.test");
      case "retirada_pedir": st.parar = args.huella_parar; return ok("2027-01-01T10:00:00Z");
      case "retirada_parar": { const u = args.huella_parar === st.parar ? U : null; st.parar = null; return ok(u); }
      case "retirada_parar_mia": return ok(true);
      case "retirada_completar": return ok(st.retirada ?? "pronto");
      case "retiradas_avisar": return ok([{ uid: U, correo: "ana@ejemplo.test", efectiva: "2027-01-01T10:00:00Z" }]);
      case "sin_confirmar": case "bajas_vencidas": case "archivos_pendientes": return ok([]);
      default: return ok(null);
    }
  };
}

function mundo(extra = {}) {
  const st = { paso: "ok", llamadas: [], lim: {}, huellas: [], usadas: new Set(), correos: [], quitados: 0,
    consentidos: [], vistas: [], apuntes: [], auto: false, aal2: false, ...extra };
  const deps = {
    rpc: base(st), verificar: async (t) => t.endsWith(".firma"),
    hmac: async (t) => createHmac("sha256", "secreto-de-prueba").update(t).digest("hex"),
    borrarUsuario: async () => {}, borrarArchivos: async () => [],
    consentir: async (_t, id, si) => { st.consentidos.push([id, si]); return { status: 200, body: { redirect_url: "http://127.0.0.1:5000/callback?code=x" } }; },
    autorizacion: async (_t, id) => {          // como Auth: si ya se permitió, aprueba sola en el GET
      st.vistas.push(id);
      return { status: 200, body: st.auto ? { redirect_url: "http://127.0.0.1:5000/callback?code=y&state=s" }
        : { authorization_id: id, client: { name: "PhootFlow para Windows", id: "c" }, user: { email: "ana@x.test" }, scope: "openid" } };
    },
    quitarFactores: async () => { st.quitados++; },
    correo: { enviar: async (m) => { st.correos.push(m); } },
    env: { origenes: [ORIGEN], bajaDias: null, cronSecreto: "cron", sinConfirmarDias: 7, web: "https://cuenta.phootflow.com" },
  };
  return { st, deps };
}

async function pedir(fn, deps, cuerpo, token = tok(), cab = {}) {
  const h = { "Content-Type": "application/json", Origin: ORIGEN, ...cab };
  if (token) h.Authorization = "Bearer " + token;
  const r = await fn(new Request("https://x.supabase.co/functions/v1/f", { method: "POST", headers: h,
    body: JSON.stringify(cuerpo) }), deps);
  const t = await r.text();
  return { status: r.status, body: t ? JSON.parse(t) : null, txt: t };
}

// ---------------------------------------------------------------- A
test("A: sin factor (paso ok) todo como siempre", async () => {
  const { deps } = mundo();
  assert.equal((await pedir(cuenta, deps, { accion: "perfil" })).status, 200);
});

test("A: sin la 023 aplicada, como antes", async () => {
  const { deps } = mundo({ sin023: true });
  assert.equal((await pedir(cuenta, deps, { accion: "perfil" })).status, 200);
  const e = await pedir(cuenta, deps, { accion: "dos_pasos_estado" });
  assert.deepEqual(e.body, { paso: "ok", disponible: false });
});

test("A: con factor y sin código, cuenta solo deja ver el estado y recuperar", async () => {
  const { deps } = mundo({ paso: "codigo" });
  const r = await pedir(cuenta, deps, { accion: "perfil" });
  assert.equal(r.status, 403);
  assert.deepEqual(r.body, { error: "segundo_factor", paso: "codigo" });
  for (const a of ["sesiones", "cerrar_otras", "alias_poner", "codigos_nuevos", "retirada_parar"]) {
    assert.equal((await pedir(cuenta, deps, { accion: a, alias: "x" })).body.error, "segundo_factor", a);
  }
  assert.equal((await pedir(cuenta, deps, { accion: "dos_pasos_estado" })).status, 200);
});

test("A: «Permitir» al programa pide el código y lo apunta antes de llamar a Auth", async () => {
  const { st, deps } = mundo({ paso: "ok", aal2: false });
  let r = await pedir(cuenta, deps, { accion: "consentir", authorization_id: "abc", aprobar: true });
  assert.deepEqual(r.body, { error: "segundo_factor", paso: "codigo" });
  assert.deepEqual(st.consentidos, []);                       // Auth no llegó a saberlo
  st.aal2 = true;
  r = await pedir(cuenta, deps, { accion: "consentir", authorization_id: "abc", aprobar: true }, tok({ aal: "aal2" }));
  assert.equal(r.status, 200);
  assert.match(r.body.redirect_url, /^http:\/\/127\.0\.0\.1/);
  assert.deepEqual(st.consentidos, [["abc", true]]);
  // denegar no necesita el código
  st.aal2 = false;
  assert.equal((await pedir(cuenta, deps, { accion: "consentir", authorization_id: "abc", aprobar: false })).status, 200);
  assert.equal((await pedir(cuenta, deps, { accion: "consentir", authorization_id: "a b", aprobar: true })).status, 400);
});

test("G1: la segunda vez Auth aprueba sola en el GET: el «Permitir» se apunta antes, y sin código no hay vuelta", async () => {
  const { st, deps } = mundo({ paso: "ok", aal2: false, auto: true });
  let r = await pedir(cuenta, deps, { accion: "autorizacion", authorization_id: "abc" });
  assert.deepEqual(r.body, { error: "segundo_factor", paso: "codigo" });
  assert.deepEqual(st.vistas, []);                             // ni se llegó a preguntar a Auth
  st.aal2 = true;
  const antes = st.llamadas.length;
  r = await pedir(cuenta, deps, { accion: "autorizacion", authorization_id: "abc" }, tok({ aal: "aal2" }));
  assert.equal(r.status, 200);
  assert.match(r.body.redirect_url, /code=y/);
  const orden = st.llamadas.slice(antes);
  assert.ok(orden.includes("consentir"), orden.join());       // apuntado
  // la primera vez: los datos para enseñar, solo nombre y correo
  st.auto = false;
  r = await pedir(cuenta, deps, { accion: "autorizacion", authorization_id: "abc" }, tok({ aal: "aal2" }));
  assert.deepEqual(r.body, { client: { name: "PhootFlow para Windows" }, user: { email: "ana@x.test" } });
  assert.equal((await pedir(cuenta, deps, { accion: "autorizacion", authorization_id: "a b" })).status, 400);
  // sin la 023, como antes: sin pedir nada
  const sin = mundo({ sin023: true, auto: true });
  assert.equal((await pedir(cuenta, sin.deps, { accion: "autorizacion", authorization_id: "abc" })).status, 200);
});

test("G2: el «Permitir» queda atado al código de esa petición: solo la sesión que lo enseña lo hereda, una vez", async () => {
  const { st, deps } = mundo({ paso: "ok", aal2: true });
  const r = await pedir(cuenta, deps, { accion: "consentir", authorization_id: "abc", aprobar: true }, tok({ aal: "aal2" }));
  assert.equal(r.status, 200);
  assert.equal(st.apuntes.length, 1);                            // la huella del código de la vuelta, no el código
  assert.ok(!st.apuntes[0].includes("code=x") && /^[0-9a-f]{64}$/.test(st.apuntes[0]));
  st.paso = "codigo";                                            // la sesión nueva del programa (o de otro)
  let v = await pedir(cuenta, deps, { accion: "programa_vincular", codigo: "otro-codigo" });
  assert.deepEqual(v.body, { vinculado: false, disponible: true });
  v = await pedir(cuenta, deps, { accion: "programa_vincular", codigo: "x".repeat(8) });
  assert.equal(v.body.vinculado, false);
  // el código de la vuelta era «x»: corto, no pasa ni el formato; con uno de verdad
  const { st: st2, deps: d2 } = mundo({ paso: "ok", aal2: true });
  d2.consentir = async () => ({ status: 200, body: { redirect_url: "http://127.0.0.1:5000/callback?code=ABCdef123456&state=s" } });
  await pedir(cuenta, d2, { accion: "consentir", authorization_id: "abc", aprobar: true }, tok({ aal: "aal2" }));
  st2.paso = "codigo";
  assert.equal((await pedir(cuenta, d2, { accion: "programa_vincular", codigo: "ABCdef123456" })).body.vinculado, true);
  assert.equal((await pedir(cuenta, d2, { accion: "programa_vincular", codigo: "ABCdef123456" })).body.vinculado, false);
  // denegar no apunta nada
  const { st: st3, deps: d3 } = mundo({ paso: "ok", aal2: true });
  d3.consentir = async () => ({ status: 200, body: { redirect_url: "http://127.0.0.1:5000/callback?error=access_denied" } });
  await pedir(cuenta, d3, { accion: "consentir", authorization_id: "abc", aprobar: false }, tok({ aal: "aal2" }));
  assert.equal(st3.apuntes.length, 0);
  // sin la 023: el programa no tiene nada que vincular y entra igual
  const sin = mundo({ sin023: true });
  assert.deepEqual((await pedir(cuenta, sin.deps, { accion: "programa_vincular", codigo: "ABCdef123456" })).body,
    { vinculado: false, disponible: false });
});

test("A: tienda y licencias también lo exigen", async () => {
  const { deps } = mundo({ paso: "codigo" });
  const dt = { ...deps, proveedor: null, env: { origenes: [ORIGEN], web: ORIGEN, aviso: "" } };
  const t = await pedir(tienda, dt, { accion: "estado" });
  assert.deepEqual([t.status, t.body.error, t.body.paso], [403, "segundo_factor", "codigo"]);
  const dl = { rpc: deps.rpc, usuario: async () => ({ uid: U, sesion: S }) };
  const l = await pedir(licencias, dl, { accion: "cuenta", huella: "a".repeat(32), dos_pasos: 1 });
  assert.deepEqual([l.status, l.body.error], [403, "segundo_factor"]);
  const v = await pedir(licencias, dl, { accion: "cuenta", huella: "a".repeat(32) });    // un programa antiguo (P1)
  assert.deepEqual([v.status, v.body.error], [426, "actualizar"]);
});

// ---------------------------------------------------------------- B: códigos
test("B: códigos nuevos solo con el código recién puesto; se dan una vez y se guarda la huella", async () => {
  const { st, deps } = mundo();
  assert.equal((await pedir(cuenta, deps, { accion: "codigos_nuevos" })).body.error, "reautenticar");
  const r = await pedir(cuenta, deps, { accion: "codigos_nuevos" }, tok({ aal: "aal2" }));
  assert.equal(r.status, 200);
  assert.equal(r.body.codigos.length, 10);
  assert.equal(new Set(r.body.codigos).size, 10);
  for (const k of r.body.codigos) {
    assert.match(k, /^[A-HJ-NP-Z2-9]{5}-[A-HJ-NP-Z2-9]{5}$/);
    assert.ok(!st.huellas.includes(k) && st.huellas.every((h) => !h.includes(normalizarCodigo(k))));
  }
  assert.equal(st.correos.length, 1);
  assert.ok(!r.body.codigos.some((k) => st.correos[0].texto.includes(k)));   // nunca por correo
});

test("B: usar un código quita el móvil, una vez; un código mal cuenta para el límite", async () => {
  const { st, deps } = mundo();
  const { body } = await pedir(cuenta, deps, { accion: "codigos_nuevos" }, tok({ aal: "aal2" }));
  st.paso = "codigo";
  const mal = await pedir(cuenta, deps, { accion: "recuperar_con_codigo", codigo: "AAAAA-AAAAA" });
  assert.deepEqual([mal.status, mal.body.error], [401, "codigo_no_valido"], mal.txt);
  const bien = await pedir(cuenta, deps, { accion: "recuperar_con_codigo", codigo: body.codigos[3].toLowerCase() });
  assert.deepEqual([bien.status, bien.body.paso], [200, "poner_movil"]);
  assert.equal(st.quitados, 1);
  assert.ok(!bien.txt.includes(body.codigos[3]));
  // ya en «poner_movil»: solo reintenta quitar el viejo, sin gastar otro código
  st.paso = "poner_movil";
  assert.equal((await pedir(cuenta, deps, { accion: "recuperar_con_codigo" })).status, 200);
  assert.equal(st.quitados, 2);
  // en «poner_movil» nada más vale
  assert.equal((await pedir(cuenta, deps, { accion: "perfil" })).body.error, "segundo_factor");
});

test("B: límite de intentos de códigos", async () => {
  const { deps } = mundo({ paso: "codigo" });
  let ultimo;
  for (let i = 0; i < 6; i++) ultimo = await pedir(cuenta, deps, { accion: "recuperar_con_codigo", codigo: "AAAAA-AAAAB" });
  assert.equal(ultimo.status, 429);
});

test("B: un código de recuperación nunca da el TOTP del backoffice", async () => {
  // admin pide amr totp de menos de una hora; recuperar no da ningún token: lo comprueba que no devuelve sesiones
  const { st, deps } = mundo();
  const { body } = await pedir(cuenta, deps, { accion: "codigos_nuevos" }, tok({ aal: "aal2" }));
  st.paso = "codigo";
  const r = await pedir(cuenta, deps, { accion: "recuperar_con_codigo", codigo: body.codigos[0] });
  assert.equal(r.status, 200);
  assert.ok(!("access_token" in r.body) && !("refresh_token" in r.body));
});

// ---------------------------------------------------------------- B: retirada sin nada
test("B: retirada en 3 días, correo con el enlace y se para con él", async () => {
  const { st, deps } = mundo({ paso: "codigo" });
  const r = await pedir(cuenta, deps, { accion: "retirada_pedir" });
  assert.deepEqual([r.status, r.body.efectiva], [200, "2027-01-01T10:00:00Z"]);
  assert.equal(st.correos.length, 1);
  const enlace = /\/parar-retirada#t=([0-9a-f]{64})/.exec(st.correos[0].texto);
  assert.ok(enlace);
  assert.notEqual(st.parar, enlace[1]);                         // se guarda la huella, no el enlace
  const p = await pedir(cuenta, deps, { accion: "retirada_parar_enlace", token: enlace[1] }, null);
  assert.deepEqual(p.body, { parada: true });
  assert.equal(st.correos.length, 2);
  const otra = await pedir(cuenta, deps, { accion: "retirada_parar_enlace", token: enlace[1] }, null);
  assert.deepEqual(otra.body, { parada: false });
});

test("B: sin correo no se puede pedir la retirada (nadie podría pararla)", async () => {
  const { st, deps } = mundo({ paso: "codigo" });
  deps.correo = { enviar: async () => { throw new Error("caído"); } };
  const r = await pedir(cuenta, deps, { accion: "retirada_pedir" });
  assert.deepEqual([r.status, r.body.error], [503, "sin_correo"]);
  assert.equal(st.parar, null);                                   // se paró sola
  deps.correo = null;
  assert.equal((await pedir(cuenta, deps, { accion: "retirada_pedir" })).status, 503);
});

test("B: completar la retirada solo pasado el plazo y quita el móvil", async () => {
  const { st, deps } = mundo({ paso: "codigo" });
  assert.equal((await pedir(cuenta, deps, { accion: "retirada_completar" })).body.error, "pronto");
  st.retirada = "otra_sesion";
  assert.equal((await pedir(cuenta, deps, { accion: "retirada_completar" })).status, 403);
  st.retirada = "ok";
  const r = await pedir(cuenta, deps, { accion: "retirada_completar" });
  assert.deepEqual([r.status, r.body.paso, st.quitados], [200, "poner_movil", 1]);
});

test("B: la vuelta programada manda los recordatorios", async () => {
  const { st, deps } = mundo();
  const r = await pedir(cuenta, deps, { accion: "limpiar" }, null, { "X-Cron-Secreto": "cron" });
  assert.equal(r.body.avisos, 1);
  assert.match(st.correos[0].asunto, /Recuerda/);
});
