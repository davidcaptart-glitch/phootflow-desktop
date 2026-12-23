// Stripe simulado para probar `pagos` y `tienda` sin red ni cuenta (docs/licencias_web.md, L2). Responde como la API
// de Stripe (versión fijada en proveedor_stripe.ts) a las rutas que usa el adaptador, con objetos de la misma forma, y
// produce los avisos firmados igual que Stripe (`Stripe-Signature: t=…,v1=…`). No es Stripe: lo que no usa el
// adaptador no está, y lo que hace Stripe por su cuenta (cobrar, fallar, reintentar) lo mandan las pruebas.
import { createHmac } from "node:crypto";

export const CLAVE = "sk_test_simulado";
export const SECRETO = "whsec_simulado";
const DIA = 86400;

export class StripeSimulado {
  constructor() {
    this.t = 1798761600;                       // 2027-01-01 00:00 UTC (segundos, el reloj de Stripe)
    this.ms = this.t * 1000;
    this.n = 0;
    this.pref = Math.random().toString(36).slice(2, 8);   // ids únicos entre simuladores, como en Stripe
    this.clientes = {}; this.sesiones = {}; this.subs = {}; this.facturas = {}; this.cargos = {}; this.disputas = {};
    this.idem = {};
    this.llamadas = [];
    this.caido = false;
  }

  id(pre) { return `${pre}_${this.pref}${(++this.n).toString().padStart(6, "0")}`; }
  avanzar(dias) { this.t += Math.round(dias * DIA); this.ms = Math.max(this.ms, this.t * 1000); }
  reloj = () => (this.ms += 1);                // ms, siempre crece (lo usa el adaptador para `leida`)

  // ---------------------------------------------------------------- la API
  fetch = async (url, init) => {
    const u = new URL(url);
    const ruta = u.pathname.replace(/^\/v1/, "");
    const m = init.method || "GET";
    this.llamadas.push(`${m} ${ruta}`);
    const h = init.headers || {};
    const resp = (status, obj) => new Response(JSON.stringify(obj), { status,
      headers: { "Content-Type": "application/json" } });
    if (this.caido) return resp(500, { error: { type: "api_error" } });
    if (h.Authorization !== `Bearer ${CLAVE}`) return resp(401, { error: { type: "invalid_request_error" } });
    if (!h["Stripe-Version"]) return resp(400, { error: { code: "version" } });
    const f = Object.fromEntries(new URLSearchParams(init.body || u.search.slice(1)));
    const idem = h["Idempotency-Key"];
    if (idem && this.idem[idem]) return resp(200, this.idem[idem]);
    const guardar = (o) => { if (idem) this.idem[idem] = o; return resp(200, o); };
    const no = () => resp(404, { error: { code: "resource_missing" } });
    let p;
    if ((p = /^\/subscriptions\/([\w]+)$/.exec(ruta))) {
      const s = this.subs[p[1]];
      if (!s) return no();
      if (m === "GET") {
        const o = structuredClone(s);
        if (f["expand[0]"] === "latest_invoice" && o.latest_invoice) o.latest_invoice = this.facturas[o.latest_invoice];
        return resp(200, o);
      }
      if (m === "DELETE") { this.terminar(s.id); return guardar(s); }
      if (f["items[0][price]"]) {
        s.items.data.push({ id: this.id("si"), object: "subscription_item", price: { id: f["items[0][price]"] },
          quantity: Number(f["items[0][quantity]"] || 1) });
      }
      if (f["metadata[peticion]"]) s.metadata.peticion = f["metadata[peticion]"];
      this._cambio(s, "customer.subscription.updated");
      return guardar(s);
    }
    if (ruta === "/customers" && m === "POST") {
      const c = { id: this.id("cus"), object: "customer", metadata: { cuenta: f["metadata[cuenta]"] } };
      this.clientes[c.id] = c;
      return guardar(c);
    }
    if (ruta === "/checkout/sessions" && m === "POST") {
      const falta = ["mode", "customer", "client_reference_id", "line_items[0][price]", "success_url", "cancel_url",
        "automatic_tax[enabled]", "consent_collection[terms_of_service]", "subscription_data[metadata][licencia]",
        "subscription_data[metadata][cuenta]", "subscription_data[metadata][peticion]"].filter((k) => !f[k]);
      if (falta.length || f.mode !== "subscription") return resp(400, { error: { code: "parameter_missing", falta } });
      const id = this.id("cs");
      const s = { id, object: "checkout.session", mode: "subscription", customer: f.customer,
        client_reference_id: f.client_reference_id, metadata: { peticion: f["metadata[peticion]"] },
        subscription: null, url: `https://checkout.stripe.test/c/${id}`, status: "open", _form: f };
      this.sesiones[id] = s;
      return guardar(s);
    }
    if ((p = /^\/checkout\/sessions\/([\w]+)$/.exec(ruta))) return this.sesiones[p[1]] ? resp(200, this.sesiones[p[1]]) : no();
    if ((p = /^\/invoices\/([\w]+)$/.exec(ruta))) return this.facturas[p[1]] ? resp(200, this.facturas[p[1]]) : no();
    if ((p = /^\/charges\/([\w]+)$/.exec(ruta))) return this.cargos[p[1]] ? resp(200, this.cargos[p[1]]) : no();
    if ((p = /^\/disputes\/([\w]+)$/.exec(ruta))) return this.disputas[p[1]] ? resp(200, this.disputas[p[1]]) : no();
    if (ruta === "/refunds" && m === "POST") {
      const c = this.cargos[f.charge];
      if (!c) return no();
      const importe = Number(f.amount);
      if (!(importe > 0) || importe > c.amount - c.amount_refunded) return resp(400, { error: { code: "amount_too_large" } });
      const ev = this.reembolsar(c.id, importe);
      (this.pendientes ??= []).push(...ev);
      return guardar(c.refunds.data[c.refunds.data.length - 1]);
    }
    if (ruta === "/billing_portal/sessions" && m === "POST") {
      if (!this.clientes[f.customer]) return no();
      return resp(200, { id: this.id("bps"), url: `https://billing.stripe.test/p/${f.customer}`, return_url: f.return_url });
    }
    return no();
  };

  // ---------------------------------------------------------------- lo que hace Stripe por su cuenta
  // Cada acción devuelve los avisos que mandaría Stripe, en su orden (las pruebas los repiten o desordenan).
  _evento(tipo, objeto) {
    return { id: this.id("evt"), object: "event", type: tipo, created: this.t, data: { object: structuredClone(objeto) } };
  }
  _cambio(s, tipo) { (this.pendientes ??= []).push(this._evento(tipo, s)); }
  _factura(s, pagada) {
    const importe = 1000 * s.items.data.length;
    const c = pagada ? { id: this.id("ch"), object: "charge", amount: importe, amount_refunded: 0, refunded: false,
      invoice: null, refunds: { object: "list", data: [] } } : null;
    const f = { id: this.id("in"), object: "invoice", number: `PF-${this.n}`, subscription: s.id, customer: s.customer,
      charge: c?.id ?? null, amount_paid: pagada ? importe : 0, total: importe, tax: 0, currency: "eur",
      status: pagada ? "paid" : "open", hosted_invoice_url: `https://invoice.stripe.test/${this.n}`,
      customer_address: { country: "ES" }, customer_tax_ids: [], created: this.t };
    if (c) { c.invoice = f.id; this.cargos[c.id] = c; }
    this.facturas[f.id] = f;
    s.latest_invoice = f.id;
    return f;
  }
  sacar() { const e = this.pendientes ?? []; this.pendientes = []; return e; }

  completarCheckout(sesion) {
    const ses = this.sesiones[sesion];
    const f = ses._form;
    const s = { id: this.id("sub"), object: "subscription", customer: ses.customer, status: "active",
      cancel_at_period_end: false, ended_at: null, created: this.t, current_period_end: this.t + 30 * DIA,
      metadata: { licencia: f["subscription_data[metadata][licencia]"], cuenta: f["subscription_data[metadata][cuenta]"],
        plan: f["subscription_data[metadata][plan]"], peticion: f["subscription_data[metadata][peticion]"] },
      items: { object: "list", data: [{ id: this.id("si"), object: "subscription_item",
        price: { id: f["line_items[0][price]"] }, quantity: 1 }] }, latest_invoice: null };
    this.subs[s.id] = s;
    const inv = this._factura(s, true);
    ses.subscription = s.id;
    ses.status = "complete";
    return [this._evento("checkout.session.completed", ses), this._evento("customer.subscription.created", s),
      this._evento("invoice.paid", inv)];
  }
  // Una suscripción ya creada (para las pruebas que no pasan por Checkout).
  suscripcion(metadata, price, cliente = "cus_x") {
    const s = { id: this.id("sub"), object: "subscription", customer: cliente, status: "active",
      cancel_at_period_end: false, ended_at: null, created: this.t, current_period_end: this.t + 30 * DIA, metadata,
      items: { object: "list", data: [{ id: this.id("si"), object: "subscription_item", price: { id: price },
        quantity: 1 }] }, latest_invoice: null };
    this.subs[s.id] = s;
    const inv = this._factura(s, true);
    return { s, eventos: [this._evento("customer.subscription.created", s), this._evento("invoice.paid", inv)] };
  }
  fallarPago(sub) {
    const s = this.subs[sub];
    const inv = this._factura(s, false);
    s.status = "past_due";
    return [this._evento("invoice.payment_failed", inv), this._evento("customer.subscription.updated", s)];
  }
  cobrar(sub) {
    const s = this.subs[sub];
    const inv = this._factura(s, true);
    s.status = "active";
    s.current_period_end = this.t + 30 * DIA;
    return [this._evento("invoice.paid", inv), this._evento("customer.subscription.updated", s)];
  }
  cancelarAlFinal(sub) {
    const s = this.subs[sub];
    s.cancel_at_period_end = true;
    return [this._evento("customer.subscription.updated", s)];
  }
  terminar(sub) {
    const s = this.subs[sub];
    if (s.status === "canceled") return [];
    s.status = "canceled";
    s.ended_at = this.t;
    return [this._evento("customer.subscription.deleted", s)];
  }
  reembolsar(cargo, importe) {
    const c = this.cargos[cargo];
    const r = { id: this.id("re"), object: "refund", amount: importe ?? c.amount - c.amount_refunded, status: "succeeded" };
    c.refunds.data.push(r);
    c.amount_refunded += r.amount;
    c.refunded = c.amount_refunded >= c.amount;
    return [this._evento("charge.refunded", c)];
  }
  disputar(cargo) {
    const d = { id: this.id("dp"), object: "dispute", charge: cargo, status: "needs_response" };
    this.disputas[d.id] = d;
    return { d, eventos: [this._evento("charge.dispute.created", d)] };
  }
  cerrarDisputa(id, ganada) {
    const d = this.disputas[id];
    d.status = ganada ? "won" : "lost";
    return [this._evento("charge.dispute.closed", d)];
  }
  cargoDe(sub) { return this.facturas[this.subs[sub].latest_invoice].charge; }

  // ---------------------------------------------------------------- firma
  firmar(cuerpo, t = this.t, secreto = SECRETO) {
    const v1 = createHmac("sha256", secreto).update(`${t}.${cuerpo}`).digest("hex");
    return `t=${t},v1=${v1}`;
  }
}
