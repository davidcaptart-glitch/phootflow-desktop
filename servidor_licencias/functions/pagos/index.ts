// Edge Function «pagos» de LICENSING (webhook del proveedor): enganche con Supabase. La lógica está en logica.ts.
// Se despliega con verify_jwt = false (la llama Stripe: la seguridad es la firma). NO DESPLEGADA: la despliega David
// cuando él lo diga (docs/hoja_de_ruta/identity_encender.md, «Pagos»).
//
// Secretos (los pone David en el panel; nunca en el repositorio):
//   STRIPE_SECRET_KEY      clave restringida de Stripe (§4.5)
//   STRIPE_WEBHOOK_SECRET  whsec_… del punto de webhook; al rotarlo, los dos separados por comas
// SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY los pone Supabase. El esquema `licencia` tiene que estar en «Exposed
// schemas» de la API (solo service_role puede ejecutar sus funciones: lo garantizan los grant de la 005 y la 008).
import { createClient } from "jsr:@supabase/supabase-js@2";
import { stripe } from "../_shared/proveedor_stripe.ts";
import { manejar } from "./logica.ts";

const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
  auth: { persistSession: false, autoRefreshToken: false },
  db: { schema: "licencia" },
});

const deps = {
  rpc: async (fn: string, args: Record<string, unknown>) => {
    const { data, error } = await db.rpc(fn, args);
    return { data, error: error ? { code: error.code, message: error.message } : null };
  },
  proveedor: stripe(Deno.env.get("STRIPE_SECRET_KEY") ?? "", fetch),
  secretos: (Deno.env.get("STRIPE_WEBHOOK_SECRET") ?? "").split(",").map((s) => s.trim()).filter(Boolean),
};

Deno.serve((req) => manejar(req, deps));
