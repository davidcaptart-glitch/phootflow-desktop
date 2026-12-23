# Encargo a Diseño · láminas de la venta por la web (licencias-web, L2)

Dibuja Diseño; licencias-web pone pasos, estados, textos y errores. Estilo: el aprobado para la cuenta (D-261,
`docs/maquetas/identity/index.html`): colores y letra de phootflow.com en la web, tokens de `theme.py` en el programa.
Hay un borrador mío en `docs/maquetas/licencias/index.html`: úsalo o descártalo, no está aprobado.

**Importes: «por decidir».** Ningún precio, ahorro anual, número de PCs ni fecha inventada. Donde vaya uno, un hueco
visible (`— €`, «por decidir»).

Todo lo que no es de Stripe lo da la función `tienda`. Entre paréntesis, el código de error que devuelve.

## 1 · Precios (`phootflow.com/precios`)

- Cuatro productos vendibles, en este orden: **PHOOTFLOW PHOTOGRAPHY** (Events, Studio, Edits), **PHOOTFLOW DESIGN**
  (Graphics, Vector), **PHOOTFLOW CREATIVE** (DESIGN + Flow), **PHOOTFLOW COMPLETE** (todo). FASHION no sale (no se
  vende).
- Interruptor **Mensual / Anual**. Precio con **IVA incluido** (obligatorio con consumidores), «aprox. en tu país»:
  el importe final lo da la página de pago.
- Botón por producto: «Comprar» (sin sesión, antes lleva a crear cuenta o entrar).
- En COMPLETE, además: **«Probar 14 días gratis»** con la línea «Sin tarjeta. Una prueba por persona y por PC.»
- Debajo, «Espacios para tu oficio»: hoy **todos «Próximamente»** (ningún espacio se vende aún). Cada uno dice con qué
  producto va (p. ej. Deporte con PHOTOGRAPHY).
- Estado vacío: si aún no hay precios, la página no enseña importes ni deja comprar: «Muy pronto».

## 2 · Comprar (`cuenta.phootflow.com/comprar?plan=…`, con sesión)

Paso 1 de 2; el 2 es la página de pago de Stripe (no la dibujamos: lleva el nombre y el logo de PhootFlow).

- Resumen: producto, Mensual/Anual (se puede cambiar aquí), precio, «para <correo> · tu licencia personal»,
  renovación «cada mes / cada año, hasta que canceles».
- **Casilla obligatoria** (texto provisional; el definitivo lo aprueba David con el asesor):
  «Quiero empezar a usar PhootFlow ya y sé que, al empezar, pierdo el derecho a desistir en 14 días.»
  Sin marcarla, «Ir al pago seguro» está desactivado (`falta_desistimiento`).
- Línea bajo el botón: «Los impuestos se calculan con tu dirección en el siguiente paso. Si eres empresa, pon allí
  tu NIF-IVA.»
- Variante **ya pagas algo**: no hay segundo pago; el botón es «Añadir a tu suscripción» y una línea: «Se cobra la
  parte proporcional hasta tu próxima renovación.» Lo que ya incluye su plan sale «Ya lo tienes», sin botón.
- Errores (aviso rojo en la tarjeta, sin salir de la pantalla):
  - `ya_incluido`: «Ya tienes esto con tu plan actual.»
  - `sin_producto_compatible`: «Este espacio necesita <producto>. Añádelo primero.»
  - `plan_no_valido`: «Este plan ya no está a la venta. Vuelve a precios.»
  - `proveedor` (503): «El pago no está disponible ahora mismo. Inténtalo en unos minutos.»
  - `cuenta_inactiva`: «Tu cuenta no está activa. Revisa tu correo o escríbenos.»
  - `demasiadas` (429): «Demasiados intentos. Espera un poco.»
- Si vuelve de Stripe con «Atrás» o cancelando: vuelve a Precios, sin aviso de error.

## 3 · «Listo» (`cuenta.phootflow.com/listo?p=…`)

Tres estados de la misma pantalla:

1. **Esperando** (hasta 60 s, pregunta cada 2 s): «Confirmando tu pago…» + «Stripe nos avisa en unos segundos. No
   cierres esta página.»
2. **Al llegar**: «Ya tienes <PRODUCTO>», «Te hemos mandado la factura a <correo>.», botón principal **«Descargar
   PhootFlow para Windows»**, «Cómo entrar: abre PhootFlow y pulsa «Iniciar sesión con PhootFlow». No hace falta
   clave.» y enlace «Ver mis licencias».
3. **Tarda más de 60 s**: «Estamos confirmando el pago; te avisamos por correo. Puedes cerrar esta página.» y «El pago
   no se repite por volver a entrar.»

Error: `no_existe` (enlace de otra cuenta o roto) → «No encontramos esta compra en tu cuenta» + «Ver mis licencias».

## 4 · Mi cuenta › Licencias (amplía la de D-261)

Mismo armazón de IDENTITY (barra lateral). Contenido:

- **Tu suscripción** (si la hay): «renueva el <fecha>», botones **«Facturas y tarjeta»** (abre el portal de Stripe:
  tarjeta, facturas, NIF, cancelar al final del periodo) y **«Cambiar de plan»** (se hace aquí, nunca en el portal).
- Una fila por licencia: producto, «Licencia PF-••••-XXXXX», un detalle, «n de m equipos» y una píldora de estado:

  | Estado | Píldora | Detalle |
  |---|---|---|
  | Activa | verde «Activa» | «sin caducidad» o «hasta el <fecha>» |
  | Impago | ámbar «Pago pendiente» | «la tienes hasta el <fecha>» (14 días) + aviso arriba: «No hemos podido cobrar la renovación. Sigues teniendo todo hasta el <fecha>; Stripe lo volverá a intentar.» con «Cambiar la tarjeta» |
  | Cancelada al final | gris «Se acaba» | «cancelada · la tienes hasta el <fecha>» (opcional «Reanudar», por el portal) |
  | En revisión (disputa con el banco) | ámbar «En revisión» | «en pausa mientras se revisa un pago» + «Ayuda» |
  | Prueba | ámbar «Prueba» | «te quedan N días · hasta el <fecha>» + «Ver precios» y «al comprar no pierdes estos días» |
  | Terminada / reembolsada / prueba acabada | gris «Caducada» | atenuada |
  | Revocada | gris «Revocada» | — |

- **Ver la clave**: solo con sesión reciente; enmascarada hasta pulsar.
- **Añadir una licencia que ya tengo** (ya aprobado): errores `clave_no_valida` «Esa clave no existe.»,
  `de_otra_cuenta` «Esta licencia ya pertenece a otra cuenta PhootFlow. Si es tuya, escríbenos.»
- Texto fijo al pie: «Al terminar una licencia, tus archivos no se tocan: PhootFlow los abre igual y te pide renovar
  para editar con ese módulo.»
- Los equipos **no** van aquí: están en Dispositivos (ya aprobado), con «Liberar el equipo» (3 cada 30 días; error
  `limite` → «Ya has liberado 3 equipos en 30 días. Podrás otra vez el <fecha>.» o, sin fecha, «escríbenos»).

## 5 · Programa: la prueba (opcional, si cabe)

Al entrar con cuenta y sin licencia: «Empieza tu prueba de 14 días», «Prueba PHOOTFLOW COMPLETE entero, gratis y sin
tarjeta.», botones «Empezar la prueba» (principal), «Ver precios», «Tengo una clave». Errores: `prueba_usada` «Tu
cuenta ya usó su prueba.», `prueba_usada_equipo` «Este PC ya usó su prueba.», `ya_tiene_licencia` (no se ofrece).

## Para todas

- Errores genéricos: `sin_sesion` → volver a entrar; `servidor` → «Algo ha fallado. Inténtalo otra vez.»
- Móvil: Precios y Comprar en una columna (las de IDENTITY ya tienen la versión móvil como referencia).
- Accesibilidad: casilla y botones con teclado; la píldora nunca solo por color (lleva texto).
