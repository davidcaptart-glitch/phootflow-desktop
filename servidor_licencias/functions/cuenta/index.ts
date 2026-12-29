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
//   CUENTA_WEB          la web de la cuenta (https://cuenta.phootflow.com): enlace para parar una retirada (D-491)
//   BREVO_API_KEY, CORREO_REMITENTE  correo (los mismos que `admin`); sin ellos no se puede pedir una retirada
// SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY los pone Supabase. El esquema `identidad` tiene que estar en
// «Exposed schemas» de la API (solo service_role puede ejecutar sus funciones; lo garantizan los grant de la 004).
import { createClient } from "jsr:@supabase/supabase-js@2";
import { type Deps, manejar } from "./logica.ts";
import { brevo } from "../_shared/correo_brevo.ts";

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

// «entrar» (D-466): Auth, con la clave de servicio heredada (un JWT con role service_role). Con ella Auth no pide el
// CAPTCHA (`verifyCaptcha` lo salta con credenciales de administración en Authorization; las claves nuevas sb_secret_
// no son JWT y no valdrían). La contraseña va solo en el cuerpo de esta petición; nunca a un registro.
const AUTH = Deno.env.get("SUPABASE_URL")! + "/auth/v1";
const SERVICIO = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;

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
  entrar: async (correo, contrasena) => {
    const r = await fetch(AUTH + "/token?grant_type=password", {
      method: "POST",
      headers: { apikey: SERVICIO, Authorization: "Bearer " + SERVICIO, "Content-Type": "application/json" },
      body: JSON.stringify({ email: correo, password: contrasena }),
    });
    let body: Record<string, unknown> = {};
    try { body = await r.json(); } catch { /* sin cuerpo */ }
    return { status: r.status, body };
  },
  cerrar: async (token) => {
    await fetch(AUTH + "/logout?scope=local", { method: "POST", headers: { apikey: SERVICIO, Authorization: "Bearer " + token } });
  },
  verificarCodigo: async (token, factor, codigo) => {
    const pedir = async (ruta: string, cuerpo: Record<string, unknown>) => {
      const r = await fetch(AUTH + "/factors/" + encodeURIComponent(factor) + ruta, {
        method: "POST", redirect: "error",
        headers: { apikey: Deno.env.get("SUPABASE_ANON_KEY") ?? SERVICIO, Authorization: "Bearer " + token,
          "Content-Type": "application/json" },
        body: JSON.stringify(cuerpo),
      });
      let body: Record<string, unknown> = {};
      try { body = await r.json(); } catch { /* sin cuerpo */ }
      return { status: r.status, body };
    };
    const ch = await pedir("/challenge", {});
    if (ch.status !== 200 || typeof ch.body.id !== "string") return ch;
    return await pedir("/verify", { challenge_id: ch.body.id, code: codigo });
  },
  esperar: (ms) => new Promise((ok) => setTimeout(ok, ms)),
  // «Permitir» con el token de la persona: Auth comprueba que es suya la autorización.
  consentir: async (token, id, aprobar) => {
    const r = await fetch(AUTH + "/oauth/authorizations/" + encodeURIComponent(id) + "/consent", {
      method: "POST", redirect: "error",
      headers: { apikey: Deno.env.get("SUPABASE_ANON_KEY") ?? SERVICIO, Authorization: "Bearer " + token,
        "Content-Type": "application/json" },
      body: JSON.stringify({ action: aprobar ? "approve" : "deny" }),
    });
    let body: Record<string, unknown> = {};
    try { body = await r.json(); } catch { /* sin cuerpo */ }
    return { status: r.status, body };
  },
  autorizacion: async (token, id) => {
    const r = await fetch(AUTH + "/oauth/authorizations/" + encodeURIComponent(id), {
      method: "GET", redirect: "error",
      headers: { apikey: Deno.env.get("SUPABASE_ANON_KEY") ?? SERVICIO, Authorization: "Bearer " + token },
    });
    let body: Record<string, unknown> = {};
    try { body = await r.json(); } catch { /* sin cuerpo */ }
    return { status: r.status, body };
  },
  quitarFactores: async (uid) => {
    const { data, error } = await db.auth.admin.mfa.listFactors({ userId: uid });
    if (error) throw new Error("factores");
    for (const f of data?.factors ?? []) {
      const { error: e } = await db.auth.admin.mfa.deleteFactor({ id: f.id, userId: uid });
      if (e) throw new Error("factores");
    }
  },
  correo: brevo(Deno.env.get("BREVO_API_KEY") ?? "", Deno.env.get("CORREO_REMITENTE") ?? ""),
  env: {
    origenes: (Deno.env.get("CUENTA_ORIGENES") ?? "").split(",").map((s) => s.trim()).filter(Boolean),
    bajaDias: dias && /^\d+$/.test(dias) ? Number(dias) : null,
    cronSecreto: Deno.env.get("CUENTA_CRON") || null,
    sinConfirmarDias: Number(Deno.env.get("CUENTA_SIN_CONFIRMAR_DIAS") || "7") || 7,
    web: Deno.env.get("CUENTA_WEB") || undefined,
  },
};

Deno.serve((req) => manejar(req, deps));
