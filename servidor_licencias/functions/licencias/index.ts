// Edge Function «licencias» de PhootFlow: enganche con Supabase. La lógica (los dos caminos, con la clave y con la
// cuenta PHOOTFLOW) está en logica.ts.
//   producto: «escritorio» (por defecto: las versiones de PC anteriores no lo mandan), «lite» o «pro».
//   Una clave Pro sirve también en Lite; las de escritorio solo en escritorio.
// Token v2 (licencias de escritorio): lleva los derechos efectivos {código: vence en segundos | null} y los
// productos vigentes, calculados con derechos.ts a partir de las contrataciones (migración 003). Si el catálogo
// no está (migración sin aplicar) se emite el v1 de siempre, que la app trata como acceso completo.
// El token es base64url(JSON) + "." + base64url(firma Ed25519 del primer trozo). La app lo verifica con la
// clave pública incrustada y lo usa sin conexión hasta «hasta».
// Se despliega con verify_jwt = false: la app no lleva ninguna clave de Supabase. El camino «cuenta» comprueba la
// sesión aquí (Auth `getUser` + `identidad.sesion_valida`). Necesita la 014 aplicada antes de desplegarla (el
// camino de la clave funciona igual sin ella) y los esquemas `identidad` y `licencia` en «Exposed schemas».
import { createClient } from "jsr:@supabase/supabase-js@2";
import * as ed from "npm:@noble/ed25519@2.1.0";
import { type Catalogo } from "./derechos.ts";
import { type Deps, leerClaims, manejar } from "./logica.ts";

const url = Deno.env.get("SUPABASE_URL")!, servicio = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const opts = { auth: { persistSession: false, autoRefreshToken: false } };
const db = createClient(url, servicio, opts);
const esquemas = {
  identidad: createClient(url, servicio, { ...opts, db: { schema: "identidad" } }),
  licencia: createClient(url, servicio, { ...opts, db: { schema: "licencia" } }),
};

const hex = (b: Uint8Array) => Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
const unhex = (s: string) => Uint8Array.from(s.match(/../g)!.map((h) => parseInt(h, 16)));
const b64u = (b: Uint8Array) =>
  btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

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

const deps: Deps = {
  rpc: async (fn, args) => {
    const [esq, f] = fn.split(".") as ["identidad" | "licencia", string];
    const cli = esquemas[esq];
    if (!cli || !f) return { data: null, error: { message: "servidor" } };
    const { data, error } = await cli.rpc(f, args);
    return { data, error: error ? { code: error.code, message: error.message } : null };
  },
  licencia: async (por) => {
    const q = db.from("licencias").select("*");
    const { data, error } = await (por.id ? q.eq("id", por.id) : q.eq("clave", por.clave!)).maybeSingle();
    return { data, error };
  },
  equipos: async (lic) => await db.from("equipos").select("id,huella,nombre").eq("licencia_id", lic),
  equipoActualizar: async (id, campos) => await db.from("equipos").update(campos).eq("id", id),
  equipoInsertar: async (fila) => await db.from("equipos").insert(fila),
  contrataciones: async (lic) =>
    await db.from("contrataciones").select("id,producto,composicion_id,estado,inicio,fin_periodo,gracia_hasta")
      .eq("licencia_id", lic),
  concesiones: async (lic) => await db.from("concesiones").select("id,derecho,desde,hasta,motivo").eq("licencia_id", lic),
  catalogo: loadCatalogo,
  firmar: async (texto) => b64u(await ed.signAsync(new TextEncoder().encode(texto), await signingKey())),
  clavePublica: async () => {
    await signingKey();
    const r = await db.from("ajustes").select("v").eq("k", "firma_publica").single();
    return r.data?.v;
  },
  usuario: async (jwt) => {
    const { data, error } = await db.auth.getUser(jwt);       // Auth comprueba la firma y la caducidad
    if (error || !data?.user) return null;
    const c = leerClaims(jwt);
    if (!c || c.role !== "authenticated" || c.sub !== data.user.id || typeof c.session_id !== "string") return null;
    return { uid: data.user.id, sesion: c.session_id };
  },
};

Deno.serve((req) => manejar(req, deps));
