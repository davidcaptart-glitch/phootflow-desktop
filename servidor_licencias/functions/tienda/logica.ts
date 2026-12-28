// Edge Function «tienda» de LICENSING: precios, comprar, «Listo», Mi cuenta › Licencias, equipos, prueba gratuita y
// vincular una clave (docs/licencias_web.md §3, §6). La lógica, sin Deno ni Supabase (se prueba con Node en
// tests/pagos_tienda.test.mjs); el enganche, en index.ts.
//
// POST JSON {accion, …}. «precios» va sin sesión; lo demás con `Authorization: Bearer <access token>` de la cuenta
// PHOOTFLOW (verify_jwt = true; aquí se comprueba con `identidad.sesion_valida` que la sesión siga viva, como
// `cuenta`). El navegador nunca elige importes ni ve el `price_…`: manda el id del plan y la función pone el resto.
// Errores: {error} con 400 peticion, 401 sin_sesion, 403 cuenta_inactiva / solo_administrador, 404 no_existe /
// no_encontrado / clave_no_valida, 409 ya_incluido / sin_producto_compatible / periodo_distinto / cambio_no_posible /
// de_otra_cuenta / prueba_usada /
// prueba_usada_equipo / ya_tiene_licencia / usada / otro_correo, 404 invitacion_no_valida, 410 caducada / retirada, 429 demasiadas / limite (+ proxima), 503 proveedor, 500 servidor.
import { type Cambio, ErrorProveedor, type Proveedor } from "../_shared/proveedor_stripe.ts";

export type RpcError = { code?: string; message?: string } | null;
// fn = «identidad.<f>» o «licencia.<f>»
export type Rpc = (fn: string, args: Record<string, unknown>) => Promise<{ data: unknown; error: RpcError }>;

export type Claims = { sub?: string; session_id?: string; role?: string };

export type Deps = {
  rpc: Rpc;
  proveedor: Proveedor | null;     // null = pagos sin encender: comprar y portal responden 503
  hmac: (texto: string) => Promise<string>;
  verificar: (token: string) => Promise<boolean>;   // firma, emisor y caducidad del token de acceso
  env: {
    origenes: string[];            // CORS; nunca «*»
    web: string;                   // https://cuenta.phootflow.com (vuelta de Checkout y del portal)
    aviso: string;                 // texto del desistimiento junto al botón de pagar (§6.4)
  };
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const MAX_CUERPO = 16 * 1024;
const ESTADO: Record<string, number> = {
  peticion: 400, plan_no_valido: 400, falta_desistimiento: 400, cuenta_inactiva: 403, solo_administrador: 403,
  no_existe: 404, no_encontrado: 404, clave_no_valida: 404, ya_incluido: 409, sin_producto_compatible: 409,
  periodo_distinto: 409, cambio_no_posible: 409,
  de_otra_cuenta: 409, de_una_en_una: 409, precio_no_listo: 503, proximamente: 409, sin_familia: 409, pasa_de_completo: 409, invitacion_no_valida: 404, caducada: 410, usada: 409, retirada: 410, otro_correo: 409,
  correo_sin_verificar: 403, prueba_usada: 409, prueba_usada_equipo: 409, ya_tiene_licencia: 409, limite: 429,
};
// Por persona y hora (identidad.limite, R-24). «estado» lo consulta «Listo» cada 2 s durante 60 s.
const LIMITES: Record<string, number> = {
  comprar: 20, estado: 120, mis_licencias: 120, mis_equipos: 120, liberar: 20, portal: 20, prueba: 5, vincular: 20,
  founder: 20,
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
  return new Response(JSON.stringify(obj), {
    status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...headers },
  });
}

export function leerClaims(auth: string | null): Claims | null {
  if (!auth || !auth.startsWith("Bearer ")) return null;
  const partes = auth.slice(7).split(".");
  if (partes.length !== 3) return null;
  try {
    const b64 = partes[1].replace(/-/g, "+").replace(/_/g, "/");
    const c = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(b64), (x) => x.charCodeAt(0))));
    return c && typeof c === "object" ? c as Claims : null;
  } catch {
    return null;
  }
}

async function llamar(deps: Deps, fn: string, args: Record<string, unknown>): Promise<unknown> {
  const { data, error } = await deps.rpc(fn, args);
  if (error) {
    const [codigo, dato] = (error.message || "").trim().split("|");
    if (codigo === "limite") throw new Fallo(429, "limite", dato ? { proxima: dato } : {});
    if (ESTADO[codigo]) throw new Fallo(ESTADO[codigo], codigo);
    throw new Fallo(500, "servidor");
  }
  return data;
}

const texto = (v: unknown, max: number) => typeof v === "string" && v.length <= max ? v : null;

function proveedor(deps: Deps): Proveedor {
  if (!deps.proveedor) throw new Fallo(503, "proveedor");
  return deps.proveedor;
}

// Códigos del catálogo (PF-…, WS-…), sin repetir.
const codigos = (v: unknown, max: number, alguno: boolean): string[] => {
  if (!Array.isArray(v) || v.length > max || (alguno && !v.length)) throw new Fallo(400, "peticion");
  const o = v.map((x) => String(x));
  if (new Set(o).size !== o.length || !o.every((x) => /^(PF|WS)-[A-Z0-9]+(-[A-Z0-9]+)*$/.test(x))) {
    throw new Fallo(400, "peticion");
  }
  return o;
};

export async function manejar(req: Request, deps: Deps): Promise<Response> {
  const h = cors(req.headers.get("Origin"), deps);
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: h });
  try {
    if (req.method !== "POST") throw new Fallo(405, "peticion");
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

    if (accion === "precios") {                     // sin sesión: la página «Precios»
      // `tarifa` (D-274, 012) es lo que pinta la página; `productos` (planes de la 008) queda para comprar
      const t = await deps.rpc("licencia.tarifa", {});
      return json(200, { productos: await llamar(deps, "licencia.precios", {}), tarifa: t.error ? null : t.data }, h);
    }
    if (accion === "presupuesto") {                 // sin sesión: el total de lo elegido, calculado aquí
      const periodo = cuerpo.periodo === "anual" ? "anual" : cuerpo.periodo === "mensual" ? "mensual" : null;
      if (!periodo) throw new Fallo(400, "peticion");
      return json(200, await llamar(deps, "licencia.presupuesto", { familias: codigos(cuerpo.familias, 10, true),
        espacios: codigos(cuerpo.espacios ?? [], 30, false), periodo, venta: cuerpo.proximamente !== true }), h);
    }

    const c = leerClaims(req.headers.get("Authorization"));
    const uid = c?.sub, sesion = c?.session_id;
    if (!c || c.role !== "authenticated" || !uid || !UUID.test(uid) || !sesion || !UUID.test(sesion)) {
      throw new Fallo(401, "sin_sesion");
    }
    // verify_jwt también deja pasar la clave pública sola en `apikey`: la firma se comprueba aquí
    if (!await deps.verificar(req.headers.get("Authorization")!.slice(7))) throw new Fallo(401, "sin_sesion");
    if (!await llamar(deps, "identidad.sesion_valida", { uid, sesion })) {
      if (await llamar(deps, "identidad.sesion_existe", { uid, sesion })) throw new Fallo(403, "cuenta_inactiva");
      throw new Fallo(401, "sin_sesion");
    }
    // Dos pasos (D-491, 023): con un factor verificado hace falta el código también aquí.
    {
      const { data, error } = await deps.rpc("identidad.segundo_paso", { uid, sesion });
      if (error && !["PGRST202", "42883"].includes(String(error.code))) throw new Fallo(500, "servidor");
      if (!error && data !== "ok") throw new Fallo(403, "segundo_factor", { paso: String(data) });
    }
    if (!LIMITES[accion]) throw new Fallo(400, "peticion");
    const ok = await llamar(deps, "identidad.limite", { clave: "tienda:" + await deps.hmac(uid) + ":" + accion,
      segundos: 3600, maximo: LIMITES[accion] });
    if (ok !== true) throw new Fallo(429, "demasiadas");

    switch (accion) {
      case "comprar": {
        // Por la tarifa (D-274): `familias` + `periodo`, y el servidor elige el plan de esa cesta con el importe de
        // `presupuesto`. Añadir una familia = subir (se paga ya la parte que falta); quitarla = `bajar`, al final.
        // Con `plan`, como antes (la lista de la 008).
        let plan: string | null;
        if (cuerpo.familias !== undefined) {
          const periodo = cuerpo.periodo === "anual" ? "anual" : cuerpo.periodo === "mensual" ? "mensual" : null;
          if (!periodo) throw new Fallo(400, "peticion");
          const c = await llamar(deps, "licencia.cesta_plan", { cuenta: uid, familias: codigos(cuerpo.familias, 10, true),
            periodo }) as { plan: string };
          plan = c.plan;
        } else {
          plan = texto(cuerpo.plan, 36);
        }
        if (!plan || !UUID.test(plan)) throw new Fallo(400, "peticion");
        const prov = proveedor(deps);
        // `bajar: true` solo desde «Cambiar de plan»: sin él, lo que ya tiene es ya_incluido (nunca baja sin querer)
        const p = await llamar(deps, "licencia.peticion_crear", { cuenta: uid, plan,
          desistimiento: cuerpo.desistimiento === true, bajar: cuerpo.bajar === true }) as { peticion: string;
          licencia: string; price: string; cliente: string | null; modo: string; suscripcion: string | null;
          cambios: Cambio[] | null; fin: string | null };
        if (p.modo !== "checkout" && p.suscripcion && p.cambios) {
          // ya paga algo: se cambia su suscripción, nunca una segunda. La clave es la petición: un doble clic
          // devuelve la misma petición, así que Stripe lo hace una vez.
          try {
            if (p.modo === "subir") await prov.cambiarElementos(p.suscripcion, p.cambios, `cambio-${p.peticion}`);
            else {
              await prov.programarCambio(p.suscripcion, p.cambios, `bajar-${p.peticion}`);
              await llamar(deps, "licencia.peticion_programada", { peticion: p.peticion });
            }
          } catch (e) {
            await llamar(deps, "licencia.peticion_caducar", { peticion: p.peticion });
            throw e;
          }
          return json(200, { peticion: p.peticion, cambio: true, cuando: p.modo === "subir" ? "ahora" : "fin",
            fin: p.fin }, h);
        }
        let cliente = p.cliente;
        if (!cliente) {
          cliente = await prov.crearCliente(uid);
          await llamar(deps, "licencia.cliente_guardar", { cuenta: uid, proveedor: "stripe", ref: cliente });
        }
        const s = await prov.crearCheckout({ cliente, price: p.price, peticion: p.peticion, licencia: p.licencia,
          cuenta: uid, plan, exito: `${deps.env.web}/listo?p=${p.peticion}`, cancelar: `${deps.env.web}/precios`,
          aviso: deps.env.aviso });
        await llamar(deps, "licencia.peticion_ref", { peticion: p.peticion, ref: s.ref });
        return json(200, { peticion: p.peticion, url: s.url }, h);
      }
      case "estado": {
        const pet = texto(cuerpo.peticion, 36);
        if (!pet || !UUID.test(pet)) throw new Fallo(400, "peticion");
        return json(200, await llamar(deps, "licencia.peticion_estado", { cuenta: uid, peticion: pet }), h);
      }
      case "mis_licencias": {
        const ls = await llamar(deps, "licencia.mis_licencias", { cuenta: uid }) as Record<string, unknown>[];
        // cestas (D-274): qué familias trae cada producto de varias (la 013 puede no estar aplicada)
        const ce = await deps.rpc("licencia.cestas", {});
        const cestas = (ce.error ? {} : ce.data ?? {}) as Record<string, unknown>;
        const rc = await deps.rpc("licencia.resumen_cuenta", { cuenta: uid });
        const resumen = (rc.error ? null : rc.data) as { pagos: Record<string, unknown>; prueba_hasta: string | null;
          pago_terminado: boolean } | null;
        // founder (D-272): sin precio ni suscripción; la 011 puede no estar aplicada
        const fs = await deps.rpc("licencia.founder_mio", { cuenta: uid });
        const por = new Map(((fs.error ? [] : fs.data) as { licencia: string }[] ?? []).map((f) => [f.licencia, f]));
        for (const l of ls) {
          l.founder = por.get(l.licencia as string) ?? null;
          l.pago = resumen?.pagos?.[l.licencia as string] ?? null;
          for (const c of (l.contrataciones ?? []) as Record<string, unknown>[]) {
            c.familias = cestas[c.producto as string] ?? null;
          }
        }
        // para la versión gratuita: si ya probó (y hasta cuándo) o ya pagó algo que se acabó
        return json(200, { licencias: ls, prueba_hasta: resumen?.prueba_hasta ?? null,
          pago_terminado: resumen?.pago_terminado ?? false }, h);
      }
      case "founder": {                              // aceptar una invitación founder con la cuenta abierta
        // con `ver: true` solo la consulta (014): qué incluye, hasta cuándo y si sigue valiendo, sin aceptarla ni
        // dar el correo invitado; mismo límite por hora (la clave es la acción) y mismos códigos
        const token = texto(cuerpo.token, 100);
        if (!token || !/^[A-Za-z0-9_-]{40,60}$/.test(token)) throw new Fallo(400, "peticion");
        const d = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token)));
        const huella = Array.from(d, (x) => x.toString(16).padStart(2, "0")).join("");
        const fn = cuerpo.ver === true ? "licencia.founder_consultar" : "licencia.founder_aceptar";
        return json(200, await llamar(deps, fn, { cuenta: uid, huella }), h);
      }
      case "mis_equipos":
        return json(200, { equipos: await llamar(deps, "licencia.mis_equipos", { usuario: uid }) }, h);
      case "liberar": {
        const e = texto(cuerpo.equipo_id, 36);
        if (!e || !UUID.test(e)) throw new Fallo(400, "peticion");
        return json(200, await llamar(deps, "licencia.liberar", { usuario: uid, equipo: e }), h);
      }
      case "portal": {
        const prov = proveedor(deps);
        const cliente = await llamar(deps, "licencia.cliente_de", { cuenta: uid }) as string | null;
        if (!cliente) throw new Fallo(404, "no_existe");
        return json(200, { url: await prov.enlacePortal(cliente, `${deps.env.web}/licencias`) }, h);
      }
      case "prueba": {                               // desde el programa, con la huella de su PC
        const huella = texto(cuerpo.huella, 64)?.toLowerCase() ?? null;
        if (!huella || !/^[0-9a-f]{16,64}$/.test(huella)) throw new Fallo(400, "peticion");
        // la señal 2 (placa) solo si llega bien (014; sin ella la función de la 012 no la conoce)
        const h2 = texto(cuerpo.huella2, 64)?.toLowerCase() ?? null;
        const args: Record<string, unknown> = { cuenta: uid, huella };
        if (h2 && /^[0-9a-f]{32,64}$/.test(h2)) args.huella2 = h2;
        return json(200, await llamar(deps, "licencia.prueba_empezar", args), h);
      }
      case "vincular": {
        const clave = texto(cuerpo.clave, 64)?.trim().toUpperCase() ?? null;
        if (!clave) throw new Fallo(400, "peticion");
        return json(200, { licencia: await llamar(deps, "licencia.vincular", { clave, cuenta: uid }) }, h);
      }
      default:
        throw new Fallo(400, "peticion");
    }
  } catch (e) {
    if (e instanceof Fallo) return json(e.status, { error: e.codigo, ...e.extra }, h);
    if (e instanceof ErrorProveedor) return json(503, { error: "proveedor" }, h);
    return json(500, { error: "servidor" }, h);    // sin el detalle: puede llevar datos
  }
}
