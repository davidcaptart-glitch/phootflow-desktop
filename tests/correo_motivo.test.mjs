// Por qué no salió un correo: un motivo de una lista cerrada, sin la clave ni el texto del proveedor.
import assert from "node:assert/strict";
import test from "node:test";
import { brevo } from "../servidor_licencias/functions/_shared/correo_brevo.ts";

const m = { para: "a@ejemplo.test", asunto: "x", texto: "y" };
for (const [estado, texto, motivo] of [
  [401, "We have detected you are using an unrecognised IP address 192.0.2.7.", "ip_no_autorizada"],
  [401, "Key not found", "clave"], [400, "sender is not valid", "remitente"], [402, "", "cupo"],
  [403, "Your SMTP account is not yet activated", "cuenta_sin_activar"], [500, "zipper", "otro"]]) {
  test(`correo: ${estado} -> ${motivo}`, async () => {
    const c = brevo("clave-inventada", "PhootFlow <hola@ejemplo.test>", async () =>
      new Response(JSON.stringify({ code: "x", message: texto }), { status: estado }));
    await assert.rejects(c.enviar(m), (e) => {
      assert.equal(e.message, "correo_fallo " + estado);
      assert.equal(e.motivo, motivo);
      assert.ok(!JSON.stringify([e.message, e.motivo]).includes("192.0.2"));
      return true;
    });
  });
}
