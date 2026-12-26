// Correo por Brevo (D-17/ID-12): la API de correos transaccionales, sin librerías. Lo enciende la función con dos
// secretos que pone David: BREVO_API_KEY y CORREO_REMITENTE («PhootFlow <hola@phootflow.com>», un remitente del
// dominio ya verificado en Brevo). Sin los dos, `correo` sigue en null y la invitación devuelve el enlace.
// Un fallo nunca deja ver la clave ni la respuesta de Brevo: solo «correo_fallo» y el código.
import type { Correo, Mensaje } from "./correo.ts";

export const BREVO_URL = "https://api.brevo.com/v3/smtp/email";

export function remitente(v: string): { name?: string; email: string } | null {
  const m = /^\s*(?:(.+?)\s*<\s*([^<>\s@]+@[^<>\s@]+\.[^<>\s@]+)\s*>|([^<>\s@]+@[^<>\s@]+\.[^<>\s@]+))\s*$/.exec(v);
  if (!m) return null;
  return m[3] ? { email: m[3] } : { name: m[1].replace(/^"|"$/g, ""), email: m[2] };
}

export function brevo(clave: string, de: string, f: typeof fetch = fetch, ms = 10_000): Correo | null {
  const sender = remitente(de);
  if (!clave || !sender) return null;
  return {
    async enviar(m: Mensaje) {
      const r = await f(BREVO_URL, {
        method: "POST",
        headers: { "api-key": clave, "content-type": "application/json", accept: "application/json" },
        body: JSON.stringify({ sender, to: [{ email: m.para }], subject: m.asunto, textContent: m.texto }),
        signal: AbortSignal.timeout(ms),
      });
      if (!r.ok) throw new Error("correo_fallo " + r.status);
    },
  };
}
