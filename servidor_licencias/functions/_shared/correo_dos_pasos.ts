// Correos de la verificación en dos pasos (D-491). Nunca llevan un código de recuperación: solo el enlace para parar
// una retirada, que es de un solo uso y del que el servidor guarda solo la huella.
import type { Mensaje } from "./correo.ts";

const fecha = (iso: string) => new Date(iso).toLocaleString("es-ES", { day: "numeric", month: "long",
  hour: "2-digit", minute: "2-digit", timeZone: "Europe/Madrid" });

const pie = ["", "Si no has sido tú, cambia tu contraseña en cuenta.phootflow.com.", "", "PhootFlow"];

export function retiradaPedida(para: string, efectiva: string, parar: string): Mensaje {
  return { para, asunto: "Alguien ha pedido quitar tu verificación en dos pasos", texto: [
    "Hola:",
    "",
    "Se ha pedido quitar la verificación en dos pasos de tu cuenta PhootFlow, sin el móvil ni un código guardado.",
    `Si nadie lo para, se quitará el ${fecha(efectiva)}.`,
    "",
    "Si no has sido tú, páralo ahora con este enlace (vale una vez):",
    parar,
    "",
    "También se para si entras con el código de tu móvil.",
    ...pie,
  ].join("\n") };
}

// La ayuda del backoffice (027): dos personas del equipo han aprobado acortar la espera. Mismo enlace para pararla.
export function retiradaAyudada(para: string, efectiva: string, parar: string): Mensaje {
  return { para, asunto: "Vamos a quitar tu verificación en dos pasos, como pediste al soporte", texto: [
    "Hola:",
    "",
    "Has pedido ayuda al soporte de PhootFlow porque no tienes el móvil ni un código guardado. Tras comprobarlo, vamos a",
    `quitar la verificación en dos pasos de tu cuenta el ${fecha(efectiva)}. Después entra con tu contraseña y pon un móvil nuevo.`,
    "",
    "Si no lo has pedido tú, páralo ahora con este enlace (vale una vez):",
    parar,
    "",
    "También se para si entras con el código de tu móvil.",
    ...pie,
  ].join("\n") };
}

export function retiradaRecordatorio(para: string, efectiva: string): Mensaje {
  return { para, asunto: "Recuerda: se va a quitar tu verificación en dos pasos", texto: [
    "Hola:",
    "",
    `Sigue en marcha la petición de quitar la verificación en dos pasos de tu cuenta. Se quitará el ${fecha(efectiva)}.`,
    "Si no has sido tú, usa el enlace del primer correo o entra con el código de tu móvil: cualquiera de los dos lo para.",
    ...pie,
  ].join("\n") };
}

export function retiradaParada(para: string): Mensaje {
  return { para, asunto: "Se ha parado la retirada de tu verificación en dos pasos", texto: [
    "Hola:", "", "La petición de quitar la verificación en dos pasos se ha parado. Tu cuenta sigue igual.", ...pie,
  ].join("\n") };
}

export function sinMovil(para: string, como: "codigo" | "retirada"): Mensaje {
  return { para, asunto: "Se ha quitado el móvil de tu verificación en dos pasos", texto: [
    "Hola:",
    "",
    como === "codigo" ? "Se ha usado uno de tus códigos de recuperación y se ha quitado el móvil que tenías."
      : "Han pasado los días de espera y se ha quitado el móvil que tenías.",
    "Solo desde ese mismo navegador se puede poner uno nuevo; hasta entonces, nadie entra sin código.",
    ...pie,
  ].join("\n") };
}

export function codigosNuevos(para: string): Mensaje {
  return { para, asunto: "Tienes códigos de recuperación nuevos", texto: [
    "Hola:", "", "Se han creado 10 códigos de recuperación nuevos. Los de antes ya no valen.", ...pie,
  ].join("\n") };
}
