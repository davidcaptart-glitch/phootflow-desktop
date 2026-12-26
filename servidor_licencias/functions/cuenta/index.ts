// Edge Function «cuenta» de IDENTITY: enganche con Supabase. La lógica está en logica.ts.
// Se despliega con verify_jwt = true; desplegada el 26/12/2026 con el permiso de David
// (docs/hoja_de_ruta/identity_encender.md).
//
// Secretos de la función (los pone David en el panel; nunca en el repositorio):
//   CUENTA_SECRETO      HMAC de IPs y usuarios para los límites (32 bytes al azar, en hex)
//   CUENTA_ORIGENES     orígenes permitidos, separados por comas (p. ej. https://cuenta.phootflow.com)
//   CUENTA_BAJA_DIAS    plazo de la baja (ID-11, lo decide David); sin él, «baja_pedir» responde 503
//   CUENTA_CRON         secreto de la acción programada «limpiar»
//   CUENTA_SIN_CONFIRMAR_DIAS  días antes de borrar un registro sin confirmar (por defecto 7)
// SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY los pone Supabase. El esquema `identidad` tiene que estar en
// «Exposed schemas» de la API (solo service_role puede ejecutar sus funciones; lo garantizan los grant de la 004).
import { createClient } from "jsr:@supabase/supabase-js@2";
import { type Deps, manejar } from "./logica.ts";

const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
  auth: { persistSession: false, autoRefreshToken: false },
  db: { schema: "identidad" },
});

const secreto = Deno.env.get("CUENTA_SECRETO") ?? "";
let clave: CryptoKey | null = null;

async function hmac(texto: string): Promise<string> {
  if (!secreto) throw new Error("falta CUENTA_SECRETO");
  clave ??= await crypto.subtle.importKey("raw", new TextEncoder().encode(secreto), { name: "HMAC", hash: "SHA-256" },
    false, ["sign"]);
  const firma = new Uint8Array(await crypto.subtle.sign("HMAC", clave, new TextEncoder().encode(texto)));
  return Array.from(firma, (b) => b.toString(16).padStart(2, "0")).join("");
}

const dias = Deno.env.get("CUENTA_BAJA_DIAS");
const deps: Deps = {
  rpc: async (fn, args) => {
    const { data, error } = await db.rpc(fn, args);
    return { data, error: error ? { code: error.code, message: error.message } : null };
  },
  hmac,
  verificar: async (token) => {
    try {
      const { data, error } = await db.auth.getClaims(token);   // claves públicas del proyecto (ES256), en caché
      return !error && data?.claims?.iss === Deno.env.get("SUPABASE_URL") + "/auth/v1";
    } catch {
      return false;
    }
  },
  borrarUsuario: async (id) => {
    const { error } = await db.auth.admin.deleteUser(id);
    if (error) throw new Error("borrar");
  },
  // «<bucket>/<ruta>»: se agrupan por bucket. Storage no da error por lo que ya no existe; si un bucket falla,
  // sus rutas siguen en la cola.
  borrarArchivos: async (rutas) => {
    const por: Record<string, string[]> = {};
    for (const r of rutas) {
      const i = r.indexOf("/");
      if (i > 0) (por[r.slice(0, i)] ??= []).push(r.slice(i + 1));
    }
    const hechas: string[] = [];
    for (const [bucket, paths] of Object.entries(por)) {
      const { error } = await db.storage.from(bucket).remove(paths);
      if (!error) hechas.push(...paths.map((p) => bucket + "/" + p));
    }
    return hechas;
  },
  env: {
    origenes: (Deno.env.get("CUENTA_ORIGENES") ?? "").split(",").map((s) => s.trim()).filter(Boolean),
    bajaDias: dias && /^\d+$/.test(dias) ? Number(dias) : null,
    cronSecreto: Deno.env.get("CUENTA_CRON") || null,
    sinConfirmarDias: Number(Deno.env.get("CUENTA_SIN_CONFIRMAR_DIAS") || "7") || 7,
  },
};

Deno.serve((req) => manejar(req, deps));
