// Edge Function «admin» de LICENSING (backoffice): enganche con Supabase. La lógica está en logica.ts.
// Se despliega con verify_jwt = true. NO DESPLEGADA: la despliega David cuando él lo diga
// (docs/hoja_de_ruta/licencias_encender.md).
//
// Secretos (los pone David en el panel; nunca en el repositorio):
//   STRIPE_SECRET_KEY  la misma clave restringida que `pagos` (más el permiso de escribir Refunds)
//   ADMIN_SECRETO      HMAC para los límites y la IP de la auditoría (32 bytes al azar, en hex)
//   ADMIN_ORIGENES     https://cuenta.phootflow.com (la página está en cuenta.phootflow.com/admin/: el mismo origen)
//   CUENTA_WEB         https://cuenta.phootflow.com (enlace de las invitaciones founder)
// Correo: Brevo con los secretos BREVO_API_KEY y CORREO_REMITENTE; sin ellos, `correo` = null y la invitación founder
// devuelve el enlace para mandarlo a mano.
// Los esquemas `identidad` y `licencia` tienen que estar en «Exposed schemas» de la API.
import { createClient } from "jsr:@supabase/supabase-js@2";
import { brevo } from "../_shared/correo_brevo.ts";
import { stripe } from "../_shared/proveedor_stripe.ts";
import { type Deps, manejar } from "./logica.ts";

const url = Deno.env.get("SUPABASE_URL")!, clave = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const opts = { auth: { persistSession: false, autoRefreshToken: false } };
const esquemas = {
  identidad: createClient(url, clave, { ...opts, db: { schema: "identidad" } }),
  licencia: createClient(url, clave, { ...opts, db: { schema: "licencia" } }),
};

const secreto = Deno.env.get("ADMIN_SECRETO") ?? "";
let k: CryptoKey | null = null;
async function hmac(texto: string): Promise<string> {
  if (!secreto) throw new Error("falta ADMIN_SECRETO");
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
  correo: brevo(Deno.env.get("BREVO_API_KEY") ?? "", Deno.env.get("CORREO_REMITENTE") ?? ""),
  env: { stripePanel: sk?.startsWith("sk_live_") ? "https://dashboard.stripe.com" : "https://dashboard.stripe.com/test",
    web: Deno.env.get("CUENTA_WEB") ?? "https://cuenta.phootflow.com", origenes: (Deno.env.get("ADMIN_ORIGENES") ?? "").split(",").map((s) => s.trim()).filter(Boolean) },
};

Deno.serve((req) => manejar(req, deps));
