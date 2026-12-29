// Conductor del navegador para el recorrido de punta a punta de la cuenta (tests/test_cuenta_e2e.py).
// Habla con un Edge sin ventana por el protocolo de depuración (CDP) con el WebSocket que ya trae Node: sin
// dependencias. Cada llamada hace un paso y sale; Edge sigue abierto entre pasos (la sesión de la web se conserva).
//   node tests/e2e_cuenta.mjs <puerto_cdp> <paso> '<json con argumentos>'
// Escribe en la salida una línea JSON con el resultado. Capturas en args.capturas (si se da).
import { writeFileSync } from "node:fs";
import { join } from "node:path";

const [, , port, paso, raw] = process.argv;
const args = JSON.parse(raw || "{}");

async function page() {
  const list = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
  const t = list.find((x) => x.type === "page");
  const ws = new WebSocket(t.webSocketDebuggerUrl);
  await new Promise((ok, ko) => { ws.onopen = ok; ws.onerror = ko; });
  let id = 0;
  const wait = new Map();
  const oyentes = new Set();                     // eventos de CDP (p. ej. Page.loadEventFired)
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && wait.has(d.id)) { wait.get(d.id)(d); wait.delete(d.id); }
    else if (d.method) for (const f of oyentes) f(d);
  };
  const send = (method, params = {}) => new Promise((ok, ko) => {
    const n = ++id;
    wait.set(n, (d) => (d.error ? ko(new Error(method + ": " + d.error.message)) : ok(d.result)));
    ws.send(JSON.stringify({ id: n, method, params }));
  });
  const ev = async (expr) => {
    const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error("JS: " + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    return r.result.value;
  };
  return { ws, send, ev, oyentes };
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// Con el equipo cargado todo tarda más: las esperas son por condición, con margen (E2E_ESPERA_MS para cambiarlo).
const ESPERA = Number(process.env.E2E_ESPERA_MS || 20000);
let pasoActual = "";                              // para el mensaje si falla
let capturaFallo = null;

async function main() {
  const p = await page();
  await p.send("Page.enable");
  await p.send("Emulation.setDeviceMetricsOverride", args.movil
    ? { width: 390, height: 844, deviceScaleFactor: 1, mobile: true }
    : { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });

  const texto = () => p.ev("document.body.innerText");
  const url = () => p.ev("location.href");
  const hasta = async (fn, que, ms = ESPERA) => {
    const fin = Date.now() + ms;
    while (Date.now() < fin) {
      try { if (await fn()) return; } catch { /* la página está cambiando */ }
      await sleep(100);
    }
    throw new Error("No llegó: " + que + " · en " + (await url().catch(() => "?")) + " · " + (await texto().catch(() => "")).slice(0, 400));
  };
  const verTexto = (t, ms) => hasta(async () => (await texto()).includes(t), "«" + t + "»", ms);
  // Navegar y esperar a que cargue la página nueva: sin esto, una comprobación de texto podía cumplirse aún en la
  // anterior («Entrar» está en muchas). Una navegación dentro del mismo documento (solo cambia el #) no carga.
  const ir = async (u) => {
    pasoActual = "ir a " + u.replace(/[?#].*/, "");
    let reloj;
    const cargada = new Promise((ok) => {
      const f = (d) => { if (d.method === "Page.loadEventFired") { p.oyentes.delete(f); clearTimeout(reloj); ok(); } };
      p.oyentes.add(f);
      reloj = setTimeout(() => { p.oyentes.delete(f); ok(); }, ESPERA);   // si no llega, lo dice lo de después
    });
    const r = await p.send("Page.navigate", { url: u });
    if (r.errorText) throw new Error("no se pudo abrir " + u + ": " + r.errorText);
    if (r.loaderId) await cargada;
    else { clearTimeout(reloj); p.oyentes.clear(); }
    await hasta(async () => (await p.ev("document.readyState")) === "complete", "la página cargada");
  };
  // escribe en el campo de la etiqueta (como una persona: el evento input de Preact)
  const rellenar = (etiqueta, valor) => p.ev(`(() => {
    const l = [...document.querySelectorAll("label")].find((x) => x.textContent.trim().startsWith(${JSON.stringify(etiqueta)}));
    const el = l && (l.control || document.getElementById(l.htmlFor));
    if (!el) throw new Error("no hay campo " + ${JSON.stringify(etiqueta)});
    el.focus();
    const set = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set;
    set.call(el, ${JSON.stringify(valor)});
    el.dispatchEvent(new Event("input", { bubbles: true }));
    return true; })()`);
  const marcar = (texto) => p.ev(`(() => {
    const l = [...document.querySelectorAll("label")].find((x) => x.textContent.includes(${JSON.stringify(texto)}));
    const i = l.querySelector("input"); if (!i.checked) i.click(); return true; })()`);
  // pulsa un botón o enlace por su texto, si hace falta dentro de la fila que contiene `dentro`
  const pulsar = (t, dentro) => p.ev(`(() => {
    let raiz = document;
    if (${JSON.stringify(dentro || "")}) raiz = [...document.querySelectorAll("li")].find((li) => li.innerText.includes(${JSON.stringify(dentro || "")}));
    if (!raiz) throw new Error("no hay fila " + ${JSON.stringify(dentro || "")});
    const b = [...raiz.querySelectorAll("button, a")].find((x) => x.textContent.trim() === ${JSON.stringify(t)});
    if (!b) throw new Error("no hay botón " + ${JSON.stringify(t)});
    if (b.disabled) throw new Error("botón desactivado " + ${JSON.stringify(t)});
    window.confirm = () => true;                // los «¿seguro?» de la web dicen que sí
    b.click(); return true; })()`);
  const captura = async (nombre) => {
    if (!args.capturas) return;
    await sleep(250);
    const r = await p.send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(args.capturas, nombre + ".png"), Buffer.from(r.data, "base64"));
  };
  capturaFallo = async () => {
    const dir = args.capturas || args.fallos;
    if (!dir) return "";
    const r = await p.send("Page.captureScreenshot", { format: "png" });
    const f = join(dir, `FALLO_${paso}_${Date.now()}.png`);
    writeFileSync(f, Buffer.from(r.data, "base64"));
    return f;
  };
  const correos = async () => (await (await fetch(args.servidor + "/__falso/correos")).json()).correos;

  const out = {};
  switch (paso) {
    case "registro": {
      await ir(args.web + "/registro");
      await verTexto("Crea tu cuenta PhootFlow");
      await rellenar("Correo", args.correo.replace("ejemplo.test", "gmial.com"));
      await verTexto("¿Querías decir");                         // la pista de la errata, sin bloquear
      await rellenar("Correo", args.correo);
      await rellenar("Contraseña", args.clave);
      await marcar("Acepto las");
      await captura("w01_registro");
      await pulsar("Crear cuenta");
      await verTexto("Revisa tu correo");
      await captura("w02_revisa_tu_correo");
      const c = (await correos()).filter((x) => x.to === args.correo && x.type === "signup").pop();
      if (!c) throw new Error("no llegó el correo de confirmación");
      await ir(c.link);                                          // abrir el enlace del correo
      await verTexto("Tu cuenta está activa");
      await captura("w03_confirmado");
      await pulsar("Ir a Mi cuenta");
      await verTexto("Lo que pones aquí es privado");
      await rellenar("Nombre profesional", args.nombre);
      await pulsar("Guardar");
      await verTexto("Guardado.");
      await captura("w04_perfil");
      out.ok = true;
      break;
    }
    case "salir_y_entrar": {                                       // salir, contraseña mal, contraseña bien
      await ir(args.web + "/perfil");
      await verTexto("Perfil");
      await pulsar("Cerrar sesión");
      await verTexto("Entrar");
      await rellenar("Correo", args.correo);
      await rellenar("Contraseña", "otra cosa");
      await pulsar("Entrar");
      await verTexto("no son correctos");
      await captura("w05_entrar_error");
      await rellenar("Contraseña", args.clave);
      await pulsar("Entrar");
      await verTexto("Lo que pones aquí es privado");
      out.ok = true;
      break;
    }
    case "recuperar": {
      await ir(args.web + "/recuperar");
      await rellenar("Correo", args.correo);
      await pulsar("Enviar enlace");
      await verTexto("te llegará el enlace");
      await captura("w06_recuperar");
      const c = (await correos()).filter((x) => x.to === args.correo && x.type === "recovery").pop();
      await ir(c.link);
      await verTexto("Pon una contraseña nueva");
      await rellenar("Nueva contraseña", args.clave);
      await pulsar("Guardar");
      await verTexto("Contraseña cambiada.");
      out.ok = true;
      break;
    }
    case "permitir": {                                             // el programa abrió el navegador en args.url
      await ir(args.url);
      await verTexto("quiere entrar en tu cuenta", 15000);
      await captura("w07_permitir");
      await pulsar("Permitir");
      await hasta(async () => (await url()).startsWith("http://127.0.0.1:") && !(await url()).startsWith(args.web),
        "la vuelta al programa", 15000);
      await verTexto("Ya puedes volver a PhootFlow");                  // la página que sirve el propio programa
      await captura("w16_vuelta_al_programa");
      out.ok = true;
      break;
    }
    case "dispositivos": {
      await ir(args.web + "/dispositivos");
      await verTexto(args.equipo);
      await verTexto("Ocupa un equipo de tu licencia");
      await captura("w08_dispositivos");
      out.texto = await texto();
      break;
    }
    case "liberar": {                                              // contrato de licencias-web §6.2
      await ir(args.web + "/dispositivos");
      await verTexto(args.equipo);
      await pulsar("Liberar", args.equipo);
      await verTexto("Equipo liberado. Te quedan 2 liberaciones hasta el");
      out.texto = await texto();
      break;
    }
    case "cerrar_ahi": {
      await ir(args.web + "/dispositivos");
      await verTexto(args.equipo);
      await pulsar("Cerrar sesión ahí", args.equipo);
      await verTexto("Sesión cerrada en");
      await verTexto("Revocado");                                 // la lista ya al día
      await captura("w09_sesion_cerrada");
      out.texto = await texto();
      break;
    }
    case "capturas": {                                             // el resto de pantallas, para enseñarlas
      for (const [ruta, nombre, esperar] of args.rutas) {
        await ir(args.web + ruta);
        await verTexto(esperar);
        await captura(nombre);
      }
      out.ok = true;
      break;
    }
    case "guion": {                                                // pasos sueltos que manda Python (founder, D-272)
      out.urls = [];
      out.textos = [];
      for (const [i, [op, a1, a2]] of args.pasos.entries()) {
        pasoActual = `${i + 1}/${args.pasos.length} ${op} ${a1 ?? ""}`.trim();
        if (op === "ir") await ir(a1.startsWith("/") ? args.web + a1 : a1);
        else if (op === "ver") await verTexto(a1, a2);
        else if (op === "pulsar") await hasta(async () => { await pulsar(a1, a2); return true; }, "el botón «" + a1 + "»");
        else if (op === "rellenar") await rellenar(a1, a2);
        else if (op === "marcar") await marcar(a1);
        else if (op === "captura") await captura(a1);
        else if (op === "url") out.urls.push(await url());
        else if (op === "texto") out.textos.push(await texto());
        else if (op === "salir") {                                 // olvidar la sesión (en el origen de la web)
          if (!(await url()).startsWith(args.web)) await ir(args.web + "/entrar");
          await p.ev(`localStorage.removeItem("pf-cuenta-sesion"); true`);
        }
        else if (op === "totp") {                                  // el código de ahora del móvil (simulado) de a1
          await hasta(async () => {                                // el factor y su campo, cuando ya están
            const r = await (await fetch(args.servidor + "/__falso/totp?correo=" + encodeURIComponent(a1))).json();
            if (!/^\d{6}$/.test(r.codigo || "")) return false;
            await rellenar(a2 || "Código de 6 números", r.codigo);
            return true;
          }, "el campo del código");
        }
        else if (op === "correo") {                                // abre el último enlace de ese tipo mandado a a1
          const c = (await correos()).filter((x) => x.to === a1 && x.type === a2).pop();
          if (!c) throw new Error("no llegó el correo " + a2 + " a " + a1);
          await ir(c.link);
        } else throw new Error("paso desconocido " + op);
      }
      out.ok = true;
      break;
    }
    case "tienda": {                                               // D-274: precios, comprar, añadir, quitar
      const estado = (b) => fetch(args.servidor + "/__falso/estado", { method: "POST",
        headers: { "content-type": "application/json" }, body: JSON.stringify(b) });
      await estado({ licencias: "vacia", sin_compras: true });
      await ir(args.web + "/entrar");                              // entrar con la cuenta de siempre del servidor falso
      await verTexto("Entrar");
      await p.ev(`(async () => {
        const r = await fetch(${JSON.stringify(args.servidor)} + "/auth/v1/token?grant_type=password", { method: "POST",
          headers: { "content-type": "application/json" }, body: JSON.stringify(${JSON.stringify({ email: args.usuario, password: args.clave })}) });
        const s = await r.json();
        localStorage.setItem("pf-cuenta-sesion", JSON.stringify({ access_token: s.access_token, refresh_token: s.refresh_token,
          expires_at: Math.floor(Date.now() / 1000) + s.expires_in }));
        return r.status; })()`);
      const total = () => p.ev(`[...document.querySelectorAll(".col-der .total strong, .rej-compra .total strong")].map((x) => x.textContent)`);
      const cambia = async (antes) => { await hasta(async () => JSON.stringify(await total()) !== JSON.stringify(antes), "otro total"); return total(); };
      out.pasos = [];
      await ir(args.web + "/licencias");
      await verTexto("Versión gratuita");
      { const t = await texto();                                   // sin la prueba con todo abierto (D-486)
        out.pasos.push(["gratuita", !t.includes("Probar 30 días") && !t.includes("Pruébalo todo")]); }
      await captura("t01_licencias_gratuita");
      await ir(args.web + "/precios");                             // sin elegir: Photography marcada
      await verTexto("Elige lo que usas");
      await hasta(async () => (await total()).length === 1, "el total");
      let t = await total();
      await marcar("Carteles, logotipos");                         // + Creative
      t = await cambia(t);
      out.pasos.push(["dos", t]);
      await marcar("Diseño de prendas");                           // + Fashion
      t = await cambia(t);
      out.pasos.push(["tres", t]);
      await pulsar("Anual");
      t = await cambia(t);
      out.pasos.push(["tres_anual", t]);
      await captura("t02_precios");
      await ir(args.web + "/comprar?f=PF-PHO,PF-CRV&p=mensual");
      await verTexto("Revisa tu plan");
      await verTexto("23,31 €");
      await captura("t03_compra");
      out.pasos.push(["sin_casilla", await p.ev(`[...document.querySelectorAll("button")].find((b) => b.textContent === "Ir al pago seguro").disabled`)]);
      await marcar("pierdo el derecho a desistir");
      await pulsar("Ir al pago seguro");
      await hasta(async () => (await url()).includes("/listo"), "la vuelta del pago");
      await ir(args.web + "/licencias");
      await verTexto("Tu suscripción");
      await verTexto("23,31 € al mes");
      await captura("t04_licencias_dos");
      await ir(args.web + "/comprar?f=PF-PHO,PF-CRV,PF-FSH&p=mensual");
      await verTexto("Si ya pagas Photography y Creative y añades Fashion");
      out.pasos.push(["mas", (await texto()).includes("Son 3,89 € más al mes")]);
      await captura("t05_anadir");
      await marcar("pierdo el derecho a desistir");
      await pulsar("Añadir Fashion");
      await verTexto("Hecho. Ya tienes Fashion.");
      await ir(args.web + "/comprar?f=PF-PHO,PF-FSH&p=mensual");
      await verTexto("Si quitas Creative");
      await pulsar("Quitar Creative");
      await verTexto("Sigues con todo hasta");
      await ir(args.web + "/comprar?f=PF-PHO,PF-FSH&p=anual");     // otro periodo: no se puede
      await verTexto("Elige el mismo periodo que ya pagas");
      await ir(args.web + "/licencias");
      await verTexto("Se acaba");
      out.pasos.push(["se_acaba", (await texto()).includes("La has quitado.")]);
      await captura("t06_licencias_se_acaba");
      await p.send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
      await ir(args.web + "/precios?f=PF-PHO,PF-CRV");
      await verTexto("2 familias, 10 % menos");
      await captura("t07_precios_movil");
      await ir(args.web + "/licencias");
      await verTexto("Se acaba");
      await captura("t08_licencias_movil");
      await estado({ licencias: "vacia", sin_compras: true, prueba_hasta: "2026-01-01T00:00:00Z" });
      await ir(args.web + "/licencias");
      await verTexto("Prueba terminada");
      await captura("t09_prueba_terminada_movil");
      await estado({ licencias: "ejemplo", sin_compras: true, prueba_hasta: null });
      out.ok = true;
      break;
    }
    case "teclado": {                                              // Tab recorre lo que se pulsa y el foco se ve
      await ir(args.web + "/entrar");
      await verTexto("Entrar");
      const vistos = [];
      for (let i = 0; i < 8; i++) {
        await p.send("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
        await p.send("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
        vistos.push(await p.ev(`(() => { const a = document.activeElement; const s = getComputedStyle(a);
          return [a.tagName, (a.textContent || a.id || "").trim().slice(0, 40), s.outlineStyle !== "none" || s.boxShadow !== "none"]; })()`));
      }
      out.vistos = vistos;
      break;
    }
    default:
      throw new Error("paso desconocido " + paso);
  }
  p.ws.close();
  // salir en cuanto la línea está escrita: nada pendiente (relojes, el WebSocket) alarga el paso
  process.stdout.write(JSON.stringify(out) + "\n", () => process.exit(0));
}

main().catch(async (e) => {
  let foto = "";
  try { foto = capturaFallo ? await capturaFallo() : ""; } catch { /* sin captura */ }
  process.stdout.write(JSON.stringify({ error: `[${paso}${pasoActual ? " · " + pasoActual : ""}] ` +
    String(e.message || e), captura: foto }) + "\n", () => process.exit(1));
});
