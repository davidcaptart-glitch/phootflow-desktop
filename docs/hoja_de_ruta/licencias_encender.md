# LICENSING · lo que tiene que hacer David para vender licencias en la web

Estado (23-12-2026): L2 está escrito y probado en local, **nada está aplicado, desplegado ni contratado**. Migraciones
`005_licencia_cuenta.sql` y `008_pagos.sql` (cada una con su `_down`), funciones `servidor_licencias/functions/tienda/`
y `pagos/` con el adaptador `_shared/proveedor_stripe.ts`, y láminas en `docs/maquetas/licencias/index.html`. Diseño
completo en `docs/licencias_web.md`.

**Va después de `docs/hoja_de_ruta/identity_encender.md`**: allí están la copia de seguridad, las claves de firma
asimétricas, la 004, el correo, el CAPTCHA, la web de cuenta y el proyecto de pruebas. Aquí solo va lo que añade
LICENSING; no se repite nada de allí. Ningún paso toca la 003 ni la tabla `ajustes`.

## En corto: lo que solo puedes hacer tú, en orden

Antes, lo de la cuenta (`identity_encender.md`). Después:

1. **Mirar y aprobar las pantallas** de la tienda (Precios, Comprar, «Listo», Licencias). Gratis.
2. **Decidir los precios** de cada plan, al mes y al año, y cuántos PCs da cada licencia. Gratis.
3. **Revisar con tu asesor** el aviso de desistimiento, las condiciones, la privacidad y los reembolsos. Lo que cobre
   el asesor.
4. **Abrir tu cuenta de Stripe** con tus datos de vendedor y dejarla en modo de pruebas. Gratis: no hay alta ni cuota.
5. **Poner en Stripe los productos y sus precios**, activar los impuestos, el portal del cliente y los reintentos de
   14 días, y crear una clave limitada. Gratis.
6. **Darme el visto bueno para** aplicar las migraciones (008, 010 y, para los founders, 011), subir las dos funciones al proyecto de pruebas y meter
   allí las claves de Stripe (las metes tú, nunca por el chat). Gratis.
7. **Probar una compra** con las tarjetas de prueba de Stripe. Gratis: no se cobra nada.
8. **Abrir la venta de verdad**: lo mismo en el proyecto real y Stripe en modo real. Desde entonces, Supabase Pro
   cuesta **25 $/mes**, y Stripe se queda unos **0,52 € de cada cobro de 10 €** (≈ 5 %). Sin ventas, 0 €.

Cada paso, con detalle, más abajo.

## Lo que cuesta

Precios de Stripe leídos hoy, 23-12-2026, en stripe.com/es/pricing, /es/billing/pricing y /es/tax/pricing. Coinciden con
los de `licencias_web.md` §4.5, que son del 17-12.

| Pieza | Coste | Cuándo |
|---|---|---|
| Cuenta de Stripe | **0 €**: sin alta, cuota mensual ni permanencia | Al crearla |
| Modo de pruebas de Stripe | Sin coste (no se cobra nada de verdad). Las tres páginas no lo dicen; es lo que hace el modo de pruebas | L2–L4 |
| Cobro con tarjeta | Tarjeta estándar del EEE **1,5 % + 0,25 €**; del Reino Unido 2,5 % + 0,25 €. Premium e internacionales: §4.5 (hoy no salían en la página principal) | Por venta |
| Suscripciones (Billing) | **0,7 %** de lo cobrado, sin mínimo | Por venta |
| Impuestos (Tax Basic, con Checkout) | **0,5 %** por transacción. **No** se contrata Tax Complete (desde 80 €/mes, un año) | Por venta |
| Reembolso | Sin coste, pero **no se devuelve** la comisión del cobro original | Si se reembolsa |
| Disputa (contracargo) | No sale en la página de hoy; lo que diga Stripe al crear la cuenta | Si hay una |
| Supabase | Lo de `identity_encender.md`: 0 $ en Free; **25 $/mes** (Pro) con el primer cliente de pago | Con la primera venta real |

Ejemplo con un precio de 10 €/mes con IVA y tarjeta del EEE: 0,15 + 0,25 + 0,07 + 0,05 = **0,52 €** por cobro (≈ 5,2 %).
Los precios de verdad aún no existen (decisión n.º 4 de §11).

**Total fijo para empezar: 0 €/mes**, más lo de IDENTITY. Solo hay comisiones cuando se cobra.

## Antes de tocar nada: lo que decide David

1. **Aprobar las láminas**: `docs/maquetas/licencias/index.html` (Precios, Comprar, «Listo», Mi cuenta › Licencias
   con sus avisos, y la prueba en el programa). Hasta entonces no se programan esas pantallas.
2. **Precios** de cada plan, mensual y anual (decisión n.º 4: «al final»). Sin ellos, la página de precios no enseña
   ninguno y no se puede comprar.
3. **Cuántos PCs** da cada licencia personal (`max_equipos`). Hoy cada licencia nueva se crea con 1.
4. Con el asesor (decisión n.º 3): el texto del desistimiento junto al botón de pagar (`TIENDA_AVISO`), condiciones,
   privacidad y reembolsos, y si valen las facturas de Stripe.

## Paso a paso

Primero en `phootflow-pruebas` con Stripe en **modo de pruebas**; en `phootflow` y en modo real, solo al abrir la venta
(L5).

1. **Crear la cuenta de Stripe** (David). Datos fiscales de David como vendedor (decisión n.º 1). Activar el modo
   de pruebas. Nombre y logo de PhootFlow en Settings › Branding (salen en la página de pago).
2. **Productos y precios en Stripe: no se crean a mano** (desde la 013). Con la tarifa definitiva activa, el
   backoffice «Preparar los precios de la tarifa» (`admin` `tarifa_preparar`) crea en Stripe un Product por cesta
   (familia sola, combinación «PF-PHO-CRV…» o Completo, `metadata.pf_producto`) y un Price mensual y otro anual con el
   importe de `presupuesto` (EUR, céntimos, `tax_behavior = inclusive`, `recurring` month/year), con clave de
   idempotencia: repetir no duplica. Guarda los `prod_…`/`price_…` en `productos.stripe_product` y `planes`. Los
   descuentos por 2 y 3 familias ya van dentro del importe de cada cesta: en Stripe no hay cupones.
3. **Stripe Tax**: activarlo y poner la dirección de origen. Registros de IVA, los que diga el asesor.
4. **Portal del cliente** (Settings › Billing › Customer portal): sí cambiar la tarjeta, las facturas, los datos
   fiscales y **cancelar al final del periodo**; **no** cambiar de plan ni de cantidad (se hace en «Mi cuenta»).
   Dirección de vuelta: `https://cuenta.phootflow.com/licencias`.
5. **Reintentos de cobro** (Settings › Billing › Revenue recovery): Smart Retries durante **14 días** y, al acabar sin
   cobrar, **cancelar la suscripción** (decisión n.º 5). Correos de pago fallido y de tarjeta caducada, activados.
6. **Clave restringida** (Developers › API keys › Create restricted key), con escritura solo en Customers, Checkout
   Sessions, Subscriptions, Customer portal, **Products**, **Prices** (los crea `tarifa_preparar`) y **Refunds** (para
   devolver desde el backoffice), y lectura en Invoices, Charges, Disputes y Events. Nunca la clave secreta entera.
7. **Aplicar la 005 y la 008**, en ese orden (SQL Editor; cada una es una transacción). Para deshacer: `008_pagos_down`
   y después `005_licencia_cuenta_down`. Exponer el esquema `licencia` a la API (Settings › API › Exposed schemas),
   junto a `identidad`. Solo la clave de servicio puede ejecutar sus funciones: lo fijan los `grant`.
8. **Desplegar `tienda`** con `verify_jwt = true`. Secretos (Edge Functions › Secrets; nunca en el repositorio ni en el
   chat):
   - `STRIPE_SECRET_KEY`: la clave restringida del paso 6.
   - `TIENDA_SECRETO`: 32 bytes al azar en hex (`python -c "import secrets; print(secrets.token_hex(32))"`).
   - `TIENDA_ORIGENES`: `https://cuenta.phootflow.com`.
   - `TIENDA_WEB`: `https://cuenta.phootflow.com`.
   - `TIENDA_AVISO`: el texto del desistimiento aprobado.
9. **Desplegar `pagos`** con `verify_jwt = false` (la llama Stripe; la seguridad es la firma).
10. **Webhook en Stripe** (Developers › Webhooks › Add endpoint): `https://<proyecto>.supabase.co/functions/v1/pagos`
    con los eventos `checkout.session.completed`, `checkout.session.async_payment_succeeded`,
    `customer.subscription.created`, `.updated`, `.deleted`, `.paused` y `.resumed`, `invoice.paid`,
    `invoice.payment_failed`, `charge.refunded`, `charge.dispute.created`, `.updated` y `.closed`. Versión de la API:
    **2024-06-20** (la que fija el adaptador). Copiar el `whsec_…` al secreto `STRIPE_WEBHOOK_SECRET` de `pagos`, junto
    con `STRIPE_SECRET_KEY`. Al rotarlo, los dos separados por coma durante el cambio.
11. **Prueba de punta a punta** en `phootflow-pruebas`, con las tarjetas de prueba de Stripe: comprar, ver «Listo» y
    Mi cuenta › Licencias; un pago que falla (tarjeta `…0341`) y los 14 días con un *test clock*; cancelar en el portal;
    reembolso total desde el panel de Stripe; la prueba gratuita desde el programa; y comprobar que una licencia con
    clave de antes sigue entrando igual.
11 bis. **Backoffice** (cuando quieras gestionarlo desde la web; mientras, `admin_licencias_gui.py` sigue igual):
    activar el doble factor (TOTP) en tu cuenta PhootFlow; aplicar `010_admin.sql` (deshacer: `010_admin_down`);
    darte el rol `owner` con la línea del principio de esa migración (con tu id de Auth › Users); desplegar `admin` con
    `verify_jwt = true` y los secretos `STRIPE_SECRET_KEY` (la misma de `tienda`), `ADMIN_SECRETO` (32 bytes al azar)
    y `ADMIN_ORIGENES`. Gratis. Las pantallas del backoffice esperan a sus láminas.
12. **Abrir la venta** (L5): repetir 2–10 en `phootflow` con Stripe en modo real, después de lo del asesor, y Supabase
    en Pro.

## Qué se ha probado y qué no

- Probado en local, sobre Postgres 16 en Docker (WSL) con la 001–005 y la 008: 30 pruebas de SQL. Cubren aplicar dos
  veces y deshacer, que `ajustes` y la licencia de antes no cambian, equipos a la vez, liberar, la prueba una vez por
  cuenta y por PC, peticiones, avisos repetidos y desordenados, impago, cancelación, cambio de producto, huérfanos,
  reembolso, disputa y permisos.
- Probado en local: `tienda` y `pagos` con Node contra el Stripe simulado (`tests/stripe_simulado.mjs`) y esa base (17
  pruebas): firma mala o vieja, avisos repetidos y desordenados, impago de 14 días, reembolso parcial y total,
  cancelación, disputa, huérfano, Stripe caído y reintento, prueba gratuita, y sin Stripe encendido.
- Probado en local: el backoffice sin pantallas (migración 010 y función `admin`, 6 pruebas de SQL y 9 de Node):
  doble factor obligatorio, permisos por rol (`_shared/admin_permisos.json`), motivo en lo de dinero, conceder, roles
  y ver claves; auditoría de solo añadir; nunca sin un `owner`; buscar sin comodines; devolver parte y luego el resto
  (el aviso de Stripe quita el acceso al final); reprocesar un aviso que falló; alargar la prueba; liberar sin el
  límite del cliente; contratar a mano sin tocar lo de Stripe; conceder y quitar; un plan solo si su precio de
  Stripe cuadra.
- Probado en local: los founders (D-272, migración 011): 5 pruebas de SQL, 3 de Node con correo simulado y las del
  panel. Cubren invitar, aceptar solo con ese correo verificado, un solo uso, caducar, reenviar (el enlace anterior
  deja de valer), cambiar a «todo» y a sin fin, retirar, el historial, la auditoría y que Stripe no se entera.
- No probado así: Stripe de verdad (la forma real de sus objetos, Checkout, Tax, el portal y los reintentos), Deno,
  PostgREST y `verify_jwt`. Eso es el paso 11.
- **Falta, y no es de L2**:
  - `reconciliar` y la copia diaria (necesitan el repositorio privado `phootflow-copias`, que crea David);
  - el límite por IP de la acción con clave de `licencias` (R-24, L4);
  - la acción con cuenta de `licencias` y su ofrecimiento de la prueba en el programa (L4);
  - las pantallas de la web, que esperan a que David apruebe las láminas.
