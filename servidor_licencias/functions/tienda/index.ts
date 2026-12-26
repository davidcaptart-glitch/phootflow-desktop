// Edge Function «tienda» de LICENSING: enganche con Supabase. La lógica está en logica.ts.
// Se despliega con verify_jwt = true. NO DESPLEGADA: la despliega David cuando él lo diga
// (docs/hoja_de_ruta/identity_encender.md, «Pagos»).
//
// Secretos (los pone David en el panel; nunca en el repositorio):
//   STRIPE_SECRET_KEY  clave restringida de Stripe; sin ella, comprar y el portal responden 503 y lo demás funciona
//   TIENDA_SECRETO     HMAC de las personas para los límites (32 bytes al azar, en hex)
//   TIENDA_ORIGENES    orígenes permitidos, separados por comas (p. ej. https://cuenta.phootflow.com)
//   TIENDA_WEB         https://cuenta.phootflow.com
//   TIENDA_AVISO       texto del desistimiento junto al botón de pagar (lo aprueba David con el asesor, §6.4)
// Los esquemas `identidad` y `licencia` tienen que estar en «Exposed schemas» de la API.
import { createClient } from "jsr:@supabase/supabase-js@2";
import { stripe } from "../_shared/proveedor_stripe.ts";
import { type Deps, manejar } from "./logica.ts";

const url = Deno.env.get("SUPABASE_URL")!, clave = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const opts = { auth: { persistSession: false, autoRefreshToken: false } };
const esquemas = {
  identidad: createClient(url, clave, { ...opts, db: { schema: "identidad" } }),
  licencia: createClient(url, clave, { ...opts, db: { schema: "licencia" } }),
};

const secreto = Deno.env.get("TIENDA_SECRETO") ?? "";
let k: CryptoKey | null = null;
async function hmac(texto: string): Promise<string> {
  if (!secreto) throw new Error("falta TIENDA_SECRETO");
  k ??= await crypto.subtle.importKey("raw", new TextEncoder().encode(secreto), { name: "HMAC", hash: "SHA-256" },
    false, ["sign"]);
  const f = new Uint8Array(await crypto.subtle.sign("HMAC", k, new TextEncoder().encode(texto)));
  return Array.from(f, (b) => b.toString(16).padStart(2, "0")).join("");
}

const sk = Deno.env.get("STRIPE_SECRET_KEY");
const deps: Deps = {
  rpc: async (fn, args) => {
    const [esq, f] = fn.split(".") as ["identidad" | "licencia", string];
    const db = esquemas[esq];
    if (!db || !f) return { data: null, error: { message: "servidor" } };
    const { data, error } = await db.rpc(f, args);
    return { data, error: error ? { code: error.code, message: error.message } : null };
  },
  proveedor: sk ? stripe(sk, fetch) : null,
  hmac,
  verificar: async (token) => {
    try {
      const { data, error } = await esquemas.identidad.auth.getClaims(token);   // claves públicas del proyecto, en caché
      return !error && data?.claims?.iss === url + "/auth/v1";
    } catch {
      return false;
    }
  },
  env: {
    origenes: (Deno.env.get("TIENDA_ORIGENES") ?? "").split(",").map((s) => s.trim()).filter(Boolean),
    web: Deno.env.get("TIENDA_WEB") ?? "",
    aviso: Deno.env.get("TIENDA_AVISO") ?? "",
  },
};

Deno.serve((req) => manejar(req, deps));
