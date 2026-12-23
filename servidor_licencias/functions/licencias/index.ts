// Edge Function «licencias» de PhootFlow.
// POST {clave, huella, nombre, version, producto?} -> {token, estado}
//   producto: «escritorio» (por defecto: las versiones de PC anteriores no lo mandan), «lite» o «pro».
//   Una clave Pro sirve también en Lite; las de escritorio solo en escritorio.
// POST {accion: "clave_publica"}       -> {clave_publica}
// Token v2 (licencias de escritorio): lleva los derechos efectivos {código: vence en segundos | null} y los
// productos vigentes, calculados con derechos.ts a partir de las contrataciones (migración 003). Si el catálogo
// no está (migración sin aplicar) se emite el v1 de siempre, que la app trata como acceso completo.
// El token es base64url(JSON) + "." + base64url(firma Ed25519 del primer trozo). La app lo verifica con la
// clave pública incrustada y lo usa sin conexión hasta «hasta».
// Se despliega con verify_jwt = false: la app no lleva ninguna clave de Supabase.
import { createClient } from "jsr:@supabase/supabase-js@2";
import * as ed from "npm:@noble/ed25519@2.1.0";
import { type Catalogo, needsUpdate, resolve, uso, VERSION_DERECHOS } from "./derechos.ts";

const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
  auth: { persistSession: false },
});

const hex = (b: Uint8Array) => Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
const unhex = (s: string) => Uint8Array.from(s.match(/../g)!.map((h) => parseInt(h, 16)));
const b64u = (b: Uint8Array) =>
  btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
// Las apps móviles son PWA: llaman desde el navegador y necesitan CORS.
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};
const json = (code: number, obj: unknown) =>
  new Response(JSON.stringify(obj), { status: code, headers: { "Content-Type": "application/json", ...CORS } });

const PRODUCTOS = ["escritorio", "lite", "pro"];
// Qué licencias abren cada producto.
const ACEPTA: Record<string, string[]> = { escritorio: ["escritorio"], lite: ["lite", "pro"], pro: ["pro"] };

let seed: Uint8Array | null = null;

async function signingKey(): Promise<Uint8Array> {
  if (seed) return seed;
  const { data } = await db.from("ajustes").select("v").eq("k", "firma_privada").maybeSingle();
  if (data) return (seed = unhex(data.v));
  const nuevo = ed.utils.randomPrivateKey();
  const pub = await ed.getPublicKeyAsync(nuevo);
  const { error } = await db.from("ajustes").insert([
    { k: "firma_privada", v: hex(nuevo) },
    { k: "firma_publica", v: hex(pub) },
  ]);
  if (error) { // otra instancia la creó a la vez
    const r = await db.from("ajustes").select("v").eq("k", "firma_privada").single();
    return (seed = unhex(r.data!.v));
  }
  return (seed = nuevo);
}

// El catálogo cambia poco: se guarda un minuto por instancia.
let catalogo: { at: number; cat: Catalogo } | null = null;

async function loadCatalogo(): Promise<Catalogo> {
  if (catalogo && Date.now() - catalogo.at < 60_000) return catalogo.cat;
  const [p, c, w] = await Promise.all([
    db.from("productos").select("codigo,categoria"),
    db.from("composiciones").select("id,producto,version,derechos"),
    db.from("workspace_compatibles").select("workspace,producto"),
  ]);
  const err = p.error || c.error || w.error;
  // tabla inexistente (42P01 en Postgres, PGRST205 en PostgREST): la migración 003 no está aplicada
  if (err) throw new Error(["42P01", "PGRST205"].includes(err.code) ? "sin_catalogo" : "catalogo");
  const cat: Catalogo = { productos: {}, composiciones: {}, compatibles: {} };
  for (const r of p.data!) cat.productos[r.codigo] = r;
  for (const r of c.data!) cat.composiciones[r.id] = r;
  for (const r of w.data!) (cat.compatibles[r.workspace] ??= []).push(r.producto);
  catalogo = { at: Date.now(), cat };
  return cat;
}

const secs = (t: string | null | undefined) => (t ? Math.floor(Date.parse(t) / 1000) : null);

async function derechosDe(lic: Record<string, unknown>, ahora: number) {
  const cat = await loadCatalogo();
  const [k, x] = await Promise.all([
    db.from("contrataciones").select("id,producto,composicion_id,estado,inicio,fin_periodo,gracia_hasta")
      .eq("licencia_id", lic.id),
    db.from("concesiones").select("id,derecho,desde,hasta").eq("licencia_id", lic.id),
  ]);
  if (k.error || x.error) throw new Error("contrataciones");
  const contrataciones = k.data!.map((r) => ({
    ...r, inicio: secs(r.inicio), fin_periodo: secs(r.fin_periodo), gracia_hasta: secs(r.gracia_hasta),
  }));
  const concesiones = x.data!.map((r) => ({ ...r, desde: secs(r.desde), hasta: secs(r.hasta) }));
  return resolve(lic as { estado?: string }, contrataciones, concesiones, cat, ahora);
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
  if (req.method !== "POST") return json(405, { error: "metodo" });
  let body: Record<string, unknown>;
  try {
    body = await req.json();
  } catch {
    return json(400, { error: "peticion" });
  }

  if (body.accion === "clave_publica") {
    await signingKey();
    const r = await db.from("ajustes").select("v").eq("k", "firma_publica").single();
    return json(200, { clave_publica: r.data?.v });
  }

  const clave = String(body.clave ?? "").trim().toUpperCase();
  const huella = String(body.huella ?? "").trim().toLowerCase();
  if (!clave || clave.length > 64 || !/^[0-9a-f]{16,64}$/.test(huella)) return json(400, { error: "peticion" });
  const nombre = String(body.nombre ?? "").slice(0, 80);
  const version = String(body.version ?? "").slice(0, 20);
  const producto = String(body.producto ?? "escritorio");
  if (!PRODUCTOS.includes(producto)) return json(400, { error: "peticion" });

  const { data: lic, error: e1 } = await db.from("licencias").select("*").eq("clave", clave).maybeSingle();
  if (e1) return json(500, { error: "servidor" });
  if (!lic) return json(404, { error: "clave_no_valida" });
  const deLic = lic.producto ?? "escritorio";
  if (!ACEPTA[producto].includes(deLic)) return json(403, { error: "producto_distinto", producto: deLic });

  const ahora = new Date();
  const caduca = lic.caduca ? new Date(lic.caduca) : null;
  const estado = lic.estado === "revocada" ? "revocada" : caduca && caduca <= ahora ? "caducada" : "activa";

  const { data: eqs } = await db.from("equipos").select("id,huella,nombre").eq("licencia_id", lic.id);
  const lista = eqs ?? [];
  const mio = lista.find((e) => e.huella === huella);
  if (mio) {
    await db.from("equipos").update({ ultima: ahora.toISOString(), nombre, version }).eq("id", mio.id);
  } else if (estado === "activa") {
    if (lista.length >= lic.max_equipos) {
      return json(409, { error: "limite_equipos", equipos: lista.map((e) => e.nombre) });
    }
    await db.from("equipos").insert({ licencia_id: lic.id, huella, nombre, version });
  }

  const emitido = Math.floor(ahora.getTime() / 1000);
  let hasta = emitido + lic.dias_offline * 86400;
  if (caduca) hasta = Math.min(hasta, Math.floor(caduca.getTime() / 1000));
  const datos: Record<string, unknown> = {
    v: 1, clave, huella, estado, titular: lic.titular, emitido, hasta, caduca: lic.caduca, producto, licencia: deLic,
  };
  if (deLic === "escritorio") {
    try {
      const r = await derechosDe(lic, emitido);
      // Una versión que no lee los derechos lo abriría todo: con una licencia parcial, que actualice antes
      if (needsUpdate(r.derechos, version)) return json(426, { error: "actualizar", minima: VERSION_DERECHOS });
      // `uso` (D-274): versión gratuita, familias pagadas y límites al exportar; las versiones que no lo leen, lo ignoran
      Object.assign(datos, { v: 2, derechos: r.derechos, productos: r.productos, uso: uso(r) });
    } catch (e) {
      console.error("derechos", e);
      // Sin migrar: token v1 (acceso completo, como antes). Cualquier otro fallo: 500, y la app sigue con su
      // último token (nunca se da acceso completo por un error pasajero).
      if ((e as Error).message !== "sin_catalogo") return json(500, { error: "servidor" });
    }
  }
  const p = b64u(new TextEncoder().encode(JSON.stringify(datos)));
  const firma = await ed.signAsync(new TextEncoder().encode(p), await signingKey());
  return json(200, { token: p + "." + b64u(firma), estado });
});
