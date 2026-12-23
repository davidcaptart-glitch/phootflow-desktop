// Edge Function «pagos» de LICENSING: el webhook del proveedor (docs/licencias_web.md §4.7 y §5). La lógica, sin Deno
// ni Supabase (se prueba con Node en tests/pagos_tienda.test.mjs contra el Stripe simulado); el enganche, en index.ts.
//
// Reglas (§5.1): la firma antes que nada (401 sin más); cada evento una vez (`pago_evento_empezar`); el estado de una
// suscripción se vuelve a pedir al proveedor, nunca se toma del evento; una transacción por suscripción (la función
// SQL); 200 en cuanto se aplicó; un error inesperado = 500 para que el proveedor reintente, guardado en el evento.
// Un aviso sin dueño válido = «huérfano»: 200, apuntado en el evento, no da nada.
import { ErrorProveedor, type Proveedor, type Suscripcion, verificarFirma } from "../_shared/proveedor_stripe.ts";

export type RpcError = { code?: string; message?: string } | null;
export type Rpc = (fn: string, args: Record<string, unknown>) => Promise<{ data: unknown; error: RpcError }>;

export type Deps = {
  rpc: Rpc;                       // funciones del esquema `licencia` con la clave de servicio
  proveedor: Proveedor;
  secretos: string[];             // whsec_… (dos mientras se rota)
  ahora?: () => number;           // ms; para pruebas
};

const MAX_CUERPO = 512 * 1024;

export class Huerfano extends Error {}

function json(status: number, obj: unknown): Response {
  return new Response(JSON.stringify(obj), {
    status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

async function llamar(deps: Deps, fn: string, args: Record<string, unknown>): Promise<unknown> {
  const { data, error } = await deps.rpc(fn, args);
  if (error) {
    const m = (error.message || "").trim();
    if (m === "huerfano") throw new Huerfano("huerfano");
    throw new Error("sql:" + (/^[a-z_]+$/.test(m) ? m : "error"));
  }
  return data;
}

async function aplicar(deps: Deps, s: Suscripcion, evento: string): Promise<unknown> {
  return await llamar(deps, "pago_aplicar_suscripcion", { s, evento });
}

// También la usa `admin` para «Reprocesar» un aviso que falló.
export async function procesar(deps: Deps, tipo: string, objeto: string, evento: string): Promise<string> {
  const p = deps.proveedor;
  switch (tipo) {
    case "checkout.session.completed":
    case "checkout.session.async_payment_succeeded": {
      const ses = await p.leerSesion(objeto);
      if (!ses.suscripcion) return "sin_suscripcion";
      if (ses.peticion) await llamar(deps, "peticion_ref", { peticion: ses.peticion, ref: ses.ref });
      await aplicar(deps, await p.leerSuscripcion(ses.suscripcion), evento);
      return "suscripcion";
    }
    case "customer.subscription.created":
    case "customer.subscription.updated":
    case "customer.subscription.deleted":
    case "customer.subscription.paused":
    case "customer.subscription.resumed":
      await aplicar(deps, await p.leerSuscripcion(objeto), evento);
      return "suscripcion";
    case "invoice.paid":
    case "invoice.payment_succeeded":
    case "invoice.payment_failed":
    case "invoice.finalized": {
      const f = await p.leerFactura(objeto);
      if (!f.suscripcion) return "sin_suscripcion";
      await aplicar(deps, await p.leerSuscripcion(f.suscripcion), evento);   // antes: así la factura ya tiene licencia
      await llamar(deps, "pago_registrar_factura", { f });
      return "factura";
    }
    case "charge.refunded": {
      const c = await p.leerCargo(objeto);
      if (c.factura) {                                 // la factura puede no haber llegado aún
        const f = await p.leerFactura(c.factura);
        if (f.suscripcion) await aplicar(deps, await p.leerSuscripcion(f.suscripcion), evento).catch((e) => {
          if (!(e instanceof Huerfano)) throw e;
        });
        await llamar(deps, "pago_registrar_factura", { f: { ...f, cargo: f.cargo ?? c.ref } });
      }
      const total = c.importe > 0 && c.reembolsado >= c.importe;
      let cancelar: string | null = null;
      for (let i = 0; i < c.reembolsos.length; i++) {
        const r = c.reembolsos[i];
        const res = await llamar(deps, "pago_reembolso", { proveedor: "stripe", cargo: c.ref, ref: r.ref,
          importe_cent: r.importe, total: total && i === c.reembolsos.length - 1, evento }) as
          { total?: boolean; suscripcion?: string } | null;
        if (res?.total && res.suscripcion) cancelar = res.suscripcion;
      }
      if (cancelar) await p.cancelarYa(cancelar);      // §11 n.º 6: reembolso total = sin acceso y sin más cobros
      return total ? "reembolso_total" : "reembolso_parcial";
    }
    case "charge.dispute.created":
    case "charge.dispute.updated":
    case "charge.dispute.closed": {
      const d = await p.leerDisputa(objeto);
      const cerrada = ["won", "lost", "warning_closed"].includes(d.estado);
      const r = await llamar(deps, "pago_disputa", { proveedor: "stripe", cargo: d.cargo, abierta: !cerrada,
        ganada: d.estado === "won" || d.estado === "warning_closed", evento }) as { suscripcion?: string;
        releer?: boolean };
      if (r?.releer && r.suscripcion) await aplicar(deps, await p.leerSuscripcion(r.suscripcion), evento);
      return "disputa";
    }
    default:
      return "ignorado";
  }
}

export async function manejar(req: Request, deps: Deps): Promise<Response> {
  if (req.method !== "POST") return json(405, { error: "peticion" });
  const crudo = await req.text();
  if (crudo.length > MAX_CUERPO) return json(413, { error: "peticion" });
  const ahoraSeg = Math.floor((deps.ahora ? deps.ahora() : Date.now()) / 1000);
  if (!await verificarFirma(crudo, req.headers.get("Stripe-Signature"), deps.secretos, ahoraSeg)) {
    return json(401, { error: "firma" });
  }
  // deno-lint-ignore no-explicit-any
  let ev: any;
  try {
    ev = JSON.parse(crudo);
  } catch {
    return json(400, { error: "peticion" });
  }
  const id = ev?.id, tipo = ev?.type, objeto = ev?.data?.object?.id;
  if (typeof id !== "string" || !/^evt_[A-Za-z0-9_]{1,250}$/.test(id) || typeof tipo !== "string"
      || typeof objeto !== "string") {
    return json(400, { error: "peticion" });
  }
  let marca: string;
  try {
    marca = String(await llamar(deps, "pago_evento_empezar", { id, proveedor: "stripe", tipo, ref: objeto }));
  } catch {
    return json(500, { error: "servidor" });
  }
  if (marca === "hecho") return json(200, { ok: true, repetido: true });
  try {
    const hecho = await procesar(deps, tipo, objeto, id);
    await llamar(deps, "pago_evento_marcar", { id, error: null });
    return json(200, { ok: true, hecho });
  } catch (e) {
    if (e instanceof Huerfano) {
      await llamar(deps, "pago_evento_marcar", { id, error: "huerfano" }).catch(() => {});
      return json(200, { ok: true, huerfano: true });
    }
    const motivo = e instanceof ErrorProveedor ? "proveedor:" + e.message : e instanceof Error ? e.message : "error";
    await llamar(deps, "pago_evento_marcar", { id, error: motivo.slice(0, 120) }).catch(() => {});
    return json(500, { error: "servidor" });
  }
}
