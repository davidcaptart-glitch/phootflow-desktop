// Adaptador del proveedor de pagos (docs/licencias_web.md §4.6): `pagos` y `tienda` no llaman a Stripe
// directamente, sino a esta interfaz. Sin Deno ni Supabase: el `fetch` se inyecta (en las pruebas, el Stripe simulado
// de tests/stripe_simulado.mjs). NO DESPLEGADO.
//
// Versión de la API fijada (`Stripe-Version`): con ella `subscription.current_period_end`, `invoice.charge` e
// `invoice.subscription` están donde se leen aquí. Cambiarla = revisar `normalizar*` y sus pruebas.
// Nunca se guarda ni se devuelve nada de la tarjeta.

export const STRIPE_API = "https://api.stripe.com/v1";
export const STRIPE_VERSION = "2024-06-20";
export const TOLERANCIA_SEG = 300;                 // §5.1: 5 min sobre la marca de tiempo de la firma

export type Fetch = (url: string, init: RequestInit) => Promise<Response>;

// Estado normalizado de una suscripción (el que recibe licencia.pago_aplicar_suscripcion).
export type Suscripcion = {
  proveedor: "stripe";
  ref: string;
  cliente: string | null;
  estado: string;
  cancelar_al_final: boolean;
  periodo_fin: string | null;
  terminada: string | null;
  primer_fallo: string | null;
  leida: string;
  metadata: Record<string, string>;
  items: { ref: string; price: string; cantidad: number }[];
};

export type Factura = {
  proveedor: "stripe"; ref: string; numero: string | null; cargo: string | null; suscripcion: string | null;
  importe_cent: number; impuesto_cent: number; moneda: string; estado: string; url: string | null;
  pais: string | null; nif: string | null; emitida: string | null;
};

export type Cargo = { ref: string; factura: string | null; importe: number; reembolsado: number;
  reembolsos: { ref: string; importe: number }[] };

export type Sesion = { ref: string; suscripcion: string | null; cliente: string | null; peticion: string | null };

export type Disputa = { ref: string; cargo: string; estado: string };

export interface Proveedor {
  leerSuscripcion(ref: string): Promise<Suscripcion>;
  leerSesion(ref: string): Promise<Sesion>;
  leerFactura(ref: string): Promise<Factura>;
  leerCargo(ref: string): Promise<Cargo>;
  leerDisputa(ref: string): Promise<Disputa>;
  crearCliente(cuenta: string): Promise<string>;
  crearCheckout(p: {
    cliente: string; price: string; peticion: string; licencia: string; cuenta: string; plan: string;
    exito: string; cancelar: string; aviso: string;
  }): Promise<{ ref: string; url: string }>;
  // Cambiar de plan (008 · peticion_crear da `cambios`): item = si_… o null (añadir); price = price_… o null (quitar).
  // Ya y con prorrateo; si el cobro del prorrateo falla, Stripe no aplica nada (pending_if_incomplete).
  cambiarElementos(suscripcion: string, cambios: Cambio[], clave: string): Promise<void>;
  // Lo mismo al final del periodo, con un subscription schedule (fase actual + fase nueva, y se suelta).
  programarCambio(suscripcion: string, cambios: Cambio[], clave: string): Promise<void>;
  cancelarYa(suscripcion: string): Promise<void>;
  // Devuelve `importe` céntimos de un cargo. `clave` = idempotencia: la misma devolución pedida dos veces sale una.
  reembolsar(cargo: string, importe: number, clave: string): Promise<{ ref: string }>;
  enlacePortal(cliente: string, volver: string): Promise<string>;
  // Para enlazar un plan nuevo (backoffice): lo que dice Stripe de un price_….
  leerPrecio(price: string): Promise<Precio>;
  // Backoffice «Preparar los precios de la tarifa» (D-274): un producto y un precio recurrente con el IVA incluido.
  crearProducto(nombre: string, codigo: string, clave: string): Promise<string>;
  crearPrecio(p: { producto: string; importe_cent: number; moneda: string; periodo: "mensual" | "anual";
    codigo: string; clave: string }): Promise<string>;
}

export type Precio = { ref: string; producto: string | null; importe_cent: number | null; moneda: string;
  periodo: string | null; activo: boolean };

export type Cambio = { item: string | null; price: string | null };

export class ErrorProveedor extends Error {
  status: number;
  constructor(status: number, codigo: string) {
    super(codigo);
    this.status = status;
  }
}

// ---------------------------------------------------------------------------------------------- firma
const hex = (b: ArrayBuffer) => Array.from(new Uint8Array(b), (x) => x.toString(16).padStart(2, "0")).join("");

function igual(a: string, b: string): boolean {     // tiempo constante para cadenas del mismo largo
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

export async function firmar(cuerpo: string, secreto: string, t: number): Promise<string> {
  const k = await crypto.subtle.importKey("raw", new TextEncoder().encode(secreto), { name: "HMAC", hash: "SHA-256" },
    false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", k, new TextEncoder().encode(`${t}.${cuerpo}`)));
}

// Cabecera `Stripe-Signature: t=…,v1=…[,v1=…]` (puede traer varias v1 al rotar el secreto).
export async function verificarFirma(cuerpo: string, cabecera: string | null, secretos: string[],
                                     ahoraSeg: number, tolerancia = TOLERANCIA_SEG): Promise<boolean> {
  if (!cabecera || !secretos.length) return false;
  let t = NaN;
  const v1: string[] = [];
  for (const parte of cabecera.split(",")) {
    const i = parte.indexOf("=");
    if (i < 0) continue;
    const k = parte.slice(0, i).trim(), v = parte.slice(i + 1).trim();
    if (k === "t" && /^\d{1,12}$/.test(v)) t = Number(v);
    else if (k === "v1" && /^[0-9a-f]{64}$/.test(v)) v1.push(v);
  }
  if (!Number.isFinite(t) || !v1.length || Math.abs(ahoraSeg - t) > tolerancia) return false;
  let ok = false;
  for (const s of secretos) {
    const esperada = await firmar(cuerpo, s, t);
    for (const f of v1) ok = igual(esperada, f) || ok;   // sin salir antes: mismo tiempo
  }
  return ok;
}

// ---------------------------------------------------------------------------------------------- normalizar
const iso = (seg: unknown) => typeof seg === "number" && seg > 0 ? new Date(seg * 1000).toISOString() : null;
const txt = (v: unknown) => typeof v === "string" && v ? v : null;
const ref = (v: unknown) => typeof v === "string" ? v : v && typeof v === "object" ? txt((v as { id?: unknown }).id)
  : null;

// deno-lint-ignore no-explicit-any
export function normalizarSuscripcion(s: any, leida: Date): Suscripcion {
  if (!s || s.object !== "subscription" || typeof s.id !== "string") throw new ErrorProveedor(502, "respuesta");
  const items = (s.items?.data ?? []).map((it: any) => ({
    ref: String(it.id), price: String(ref(it.price) ?? ""), cantidad: Number(it.quantity) || 1,
  }));
  const fin = s.current_period_end ?? Math.max(0, ...(s.items?.data ?? []).map((i: any) => i.current_period_end || 0));
  const inv = s.latest_invoice && typeof s.latest_invoice === "object" ? s.latest_invoice : null;
  const meta: Record<string, string> = {};
  for (const [k, v] of Object.entries(s.metadata ?? {})) if (typeof v === "string") meta[k] = v;
  return {
    proveedor: "stripe", ref: s.id, cliente: ref(s.customer), estado: String(s.status),
    cancelar_al_final: !!s.cancel_at_period_end, periodo_fin: iso(fin), terminada: iso(s.ended_at),
    primer_fallo: ["past_due", "unpaid"].includes(s.status) && inv ? iso(inv.created) : null,
    leida: leida.toISOString(), metadata: meta, items,
  };
}

// deno-lint-ignore no-explicit-any
export function normalizarFactura(f: any): Factura {
  if (!f || f.object !== "invoice" || typeof f.id !== "string") throw new ErrorProveedor(502, "respuesta");
  const nif = (f.customer_tax_ids ?? [])[0]?.value;
  return {
    proveedor: "stripe", ref: f.id, numero: txt(f.number), cargo: ref(f.charge), suscripcion: ref(f.subscription),
    importe_cent: Number(f.amount_paid ?? f.total) || 0, impuesto_cent: Number(f.tax) || 0,
    moneda: String(f.currency || "eur").toUpperCase(), estado: String(f.status || ""), url: txt(f.hosted_invoice_url),
    pais: txt(f.customer_address?.country), nif: txt(nif), emitida: iso(f.created),
  };
}

// ---------------------------------------------------------------------------------------------- llamadas
// Codifica un objeto como los formularios de Stripe: a[b][0][c]=…
export function formulario(o: Record<string, unknown>, pre = ""): string[] {
  const out: string[] = [];
  for (const [k, v] of Object.entries(o)) {
    if (v === undefined || v === null) continue;
    const key = pre ? `${pre}[${k}]` : k;
    if (Array.isArray(v)) {
      v.forEach((x, i) => {
        if (x && typeof x === "object") out.push(...formulario(x as Record<string, unknown>, `${key}[${i}]`));
        else out.push(`${encodeURIComponent(`${key}[${i}]`)}=${encodeURIComponent(String(x))}`);
      });
    } else if (typeof v === "object") out.push(...formulario(v as Record<string, unknown>, key));
    else out.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(v))}`);
  }
  return out;
}

const SEG = /^[A-Za-z0-9_]{3,255}$/;                  // ids de Stripe: nunca otra cosa en la ruta

export function stripe(clave: string, fetcher: Fetch, ahora: () => number = Date.now): Proveedor {
  async function api(metodo: "GET" | "POST" | "DELETE", ruta: string, datos?: Record<string, unknown>,
                     idem?: string) {
    const h: Record<string, string> = { "Authorization": `Bearer ${clave}`, "Stripe-Version": STRIPE_VERSION };
    let url = `${STRIPE_API}${ruta}`;
    let body: string | undefined;
    if (datos && metodo === "GET") url += "?" + formulario(datos).join("&");
    else if (datos) {
      body = formulario(datos).join("&");
      h["Content-Type"] = "application/x-www-form-urlencoded";
    }
    if (idem) h["Idempotency-Key"] = idem;
    let r: Response;
    try {
      r = await fetcher(url, { method: metodo, headers: h, body, redirect: "error" });
    } catch {
      throw new ErrorProveedor(503, "proveedor");
    }
    const j = await r.json().catch(() => null);
    if (!r.ok) throw new ErrorProveedor(r.status >= 500 ? 503 : r.status, j?.error?.code || "proveedor");
    return j;
  }
  const id = (v: string) => {
    if (!SEG.test(v)) throw new ErrorProveedor(400, "ref");
    return v;
  };
  return {
    async leerSuscripcion(r) {
      const s = await api("GET", `/subscriptions/${id(r)}`, { expand: ["latest_invoice"] });
      return normalizarSuscripcion(s, new Date(ahora()));
    },
    async leerSesion(r) {
      const s = await api("GET", `/checkout/sessions/${id(r)}`);
      return { ref: s.id, suscripcion: ref(s.subscription), cliente: ref(s.customer),
        peticion: txt(s.client_reference_id) ?? txt(s.metadata?.peticion) };
    },
    async leerFactura(r) {
      return normalizarFactura(await api("GET", `/invoices/${id(r)}`));
    },
    async leerCargo(r) {
      const c = await api("GET", `/charges/${id(r)}`, { expand: ["refunds"] });
      return { ref: c.id, factura: ref(c.invoice), importe: Number(c.amount) || 0,
        reembolsado: Number(c.amount_refunded) || 0,
        reembolsos: (c.refunds?.data ?? []).filter((x: any) => x.status !== "failed" && x.status !== "canceled")
          .map((x: any) => ({ ref: String(x.id), importe: Number(x.amount) || 0 })) };
    },
    async leerDisputa(r) {
      const d = await api("GET", `/disputes/${id(r)}`);
      return { ref: d.id, cargo: String(ref(d.charge) ?? ""), estado: String(d.status) };
    },
    async crearCliente(cuenta) {
      const c = await api("POST", "/customers", { metadata: { cuenta } }, `cliente-${cuenta}`);
      return c.id;
    },
    async crearCheckout(p) {
      const s = await api("POST", "/checkout/sessions", {
        mode: "subscription", customer: p.cliente, client_reference_id: p.peticion,
        line_items: [{ price: p.price, quantity: 1 }],
        automatic_tax: { enabled: true }, tax_id_collection: { enabled: true },
        billing_address_collection: "required", customer_update: { address: "auto", name: "auto" },
        consent_collection: { terms_of_service: "required" },
        custom_text: { submit: { message: p.aviso } },
        subscription_data: { metadata: { licencia: p.licencia, cuenta: p.cuenta, plan: p.plan, peticion: p.peticion } },
        metadata: { peticion: p.peticion },
        success_url: p.exito, cancel_url: p.cancelar,
      }, `checkout-${p.peticion}`);
      return { ref: s.id, url: s.url };
    },
    async cambiarElementos(sub, cambios, clave) {
      const items = cambios.map((c) => c.item === null ? { price: id(c.price!), quantity: 1 }
        : c.price === null ? { id: id(c.item), deleted: true } : { id: id(c.item), price: id(c.price) });
      if (!items.length) throw new ErrorProveedor(400, "cambios");
      await api("POST", `/subscriptions/${id(sub)}`, { items, proration_behavior: "always_invoice",
        payment_behavior: "pending_if_incomplete" }, clave);
    },
    async programarCambio(sub, cambios, clave) {
      const s = await api("GET", `/subscriptions/${id(sub)}`);
      const nuevo = new Map(cambios.filter((c) => c.item).map((c) => [c.item, c.price]));
      // deno-lint-ignore no-explicit-any
      const ahora = (s.items?.data ?? []).map((it: any) => ({ price: String(ref(it.price)), quantity: it.quantity || 1 }));
      // deno-lint-ignore no-explicit-any
      const luego = (s.items?.data ?? []).flatMap((it: any) => {
        if (!nuevo.has(it.id)) return [{ price: String(ref(it.price)), quantity: it.quantity || 1 }];
        const p = nuevo.get(it.id);
        return p ? [{ price: id(p), quantity: it.quantity || 1 }] : [];
      });
      for (const c of cambios) if (c.item === null && c.price) luego.push({ price: id(c.price), quantity: 1 });
      const sched = s.schedule ? await api("GET", `/subscription_schedules/${id(ref(s.schedule)!)}`)
        : await api("POST", "/subscription_schedules", { from_subscription: id(sub) }, `${clave}-a`);
      await api("POST", `/subscription_schedules/${id(sched.id)}`, {
        end_behavior: "release", proration_behavior: "none",
        phases: [{ items: ahora, start_date: sched.phases?.[0]?.start_date ?? s.current_period_start,
          end_date: s.current_period_end }, { items: luego, iterations: 1 }],
      }, `${clave}-b`);
    },
    async cancelarYa(sub) {
      const s = await api("GET", `/subscriptions/${id(sub)}`);
      if (s.status === "canceled" || s.status === "incomplete_expired") return;
      await api("DELETE", `/subscriptions/${id(sub)}`, undefined, `cancelar-${sub}`);
    },
    async reembolsar(cargo, importe, clave) {
      if (!Number.isInteger(importe) || importe < 1) throw new ErrorProveedor(400, "importe");
      const r = await api("POST", "/refunds", { charge: id(cargo), amount: importe, reason: "requested_by_customer" },
        clave);
      return { ref: r.id };
    },
    async leerPrecio(price) {
      const p = await api("GET", `/prices/${id(price)}`);
      const iv = p.recurring?.interval_count === 1 ? p.recurring?.interval : null;
      return { ref: p.id, producto: ref(p.product), importe_cent: Number.isInteger(p.unit_amount) ? p.unit_amount : null,
        moneda: String(p.currency || "").toUpperCase(), periodo: iv === "month" ? "mensual" : iv === "year" ? "anual" : null,
        activo: !!p.active };
    },
    async crearProducto(nombre, codigo, clave) {
      const p = await api("POST", "/products", { name: nombre, metadata: { pf_producto: codigo } }, clave);
      return p.id;
    },
    async crearPrecio(p) {
      if (!Number.isInteger(p.importe_cent) || p.importe_cent < 0) throw new ErrorProveedor(400, "importe");
      const r = await api("POST", "/prices", { product: id(p.producto), unit_amount: p.importe_cent,
        currency: p.moneda.toLowerCase(), recurring: { interval: p.periodo === "anual" ? "year" : "month" },
        tax_behavior: "inclusive", metadata: { pf_producto: p.codigo } }, p.clave);
      return r.id;
    },
    async enlacePortal(cliente, volver) {
      const s = await api("POST", "/billing_portal/sessions", { customer: id(cliente), return_url: volver });
      return s.url;
    },
  };
}
