// Correo que mandan las funciones de LICENSING (hoy, solo la invitación founder, D-272). El proveedor real (Brevo,
// D-17/ID-12) aún no está: sin él, `correo` es null y quien invita recibe el enlace para mandarlo a mano. En las
// pruebas, un buzón simulado. Ninguna función escribe aquí datos que no sean del correo.
export type Mensaje = { para: string; asunto: string; texto: string };
export interface Correo {
  enviar(m: Mensaje): Promise<void>;
}

const fecha = (iso: string) => new Date(iso).toLocaleDateString("es-ES", { day: "numeric", month: "long",
  year: "numeric", timeZone: "UTC" });   // como las fechas de fin (fin del día en UTC)

// La invitación founder. Sin precio ni tarjeta: no hay nada que pagar.
export function invitacionFounder(o: { para: string; enlace: string; nombres: string[]; hasta: string | null;
  caduca: string }): Mensaje {
  const que = o.nombres.join(", ");
  return {
    para: o.para,
    asunto: "Te invitamos a PhootFlow como founder",
    texto: [
      "Hola:",
      "",
      `Te invitamos a usar PhootFlow como founder, gratis: ${que}.`,
      o.hasta ? `Lo tendrás hasta el ${fecha(o.hasta)}.` : "Sin fecha de fin.",
      "No hay que pagar nada ni poner ninguna tarjeta.",
      "",
      `Para aceptarla, entra con tu cuenta PhootFlow de ${o.para} (o créala con ese correo):`,
      o.enlace,
      "",
      `La invitación es solo para ti y vale hasta el ${fecha(o.caduca)}. Si no la esperabas, no hagas nada.`,
    ].join("\n"),
  };
}
