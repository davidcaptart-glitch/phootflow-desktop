# Licencias en la web: venta sin intervención y backoffice (fase 1, diseño)

Estado: **solo diseño, pendiente de aprobación de David** (17/12/2026). No hay código, ni migraciones, ni cuentas
creadas. Cada fase siguiente (web y pago en modo de pruebas, backoffice, inicio de sesión en el programa) necesita su
«sí» explícito; cada migración, despliegue o cuenta nueva (proveedor de pagos, hosting) la crea o aprueba David.

Parte de: `LICENCIAS.md`, `license.py`, `derechos.py`/`derechos.ts`, `entitlements.py`, la función `licencias` y las
migraciones 001–003, `docs/modelo_comercial.md` (§4 Stripe, §7 organizaciones y asientos), las decisiones D-03,
D-04, D-17, D-18 y D-22…D-48 (`docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`), IDENTITY
(`../PhootFlow Capture Live/docs/15_*.md`: ID-04 cuenta ≠ licencia, ID-07 inicio de sesión del escritorio, ID-12
correo, ID-13 CAPTCHA, ID-14 migraciones) y `docs/PHOOTFLOW_ESCALA.md` (siete reglas; R-20…R-25 en §5.4; ES-06, ES-08 y ES-22 aprobadas).

---

## 0. Resumen para David

1. **El cliente lo hace todo solo:** precios → elige plan → crea su cuenta → paga → la licencia está activa en
   segundos → descarga PhootFlow → «Iniciar sesión con PhootFlow» (sin clave). En «Mi cuenta» cambia de plan, compra
   asientos, ve facturas, cambia la tarjeta, cancela y libera sus propios equipos.
2. **Proveedor de pagos:** recomiendo **Paddle**, un *merchant of record* sin cuota mensual (5 % + 0,50 $ por
   venta; Lemon Squeezy ya no admite altas y cierra en marzo de 2027) (§4): él es el vendedor ante el cliente, cobra y
   declara el IVA de todos los países y emite las facturas. Tú facturas una sola vez al mes al MoR. Cuesta más por
   venta que Stripe, pero te quita el alta en la ventanilla única (OSS), las facturas a particulares y las
   devoluciones bancarias. La comparación con cifras y enlaces está en §4.
3. **Por dentro no cambia la regla de oro:** el acceso lo sigue decidiendo `resolve` sobre `contrataciones`. El pago
   solo crea y modifica contrataciones, nunca da derechos por su cuenta. Las apps instaladas no notan nada.
4. **Webhook idempotente** en una Edge Function `pagos` nueva: firma verificada, cada evento una vez, y el estado se
   toma siempre del proveedor (no del orden de llegada) dentro de una función SQL con bloqueo (§5).
5. **Backoffice web único** con la sesión «Registro de errores»: `admin.phootflow.com`, cuenta de IDENTITY con
   doble factor obligatorio, roles, todo por una Edge Function `admin` y auditoría de solo añadir (§8). Sustituye a
   `admin_licencias_gui.py`, que queda solo como emergencia.
6. **Las licencias de hoy siguen valiendo para siempre** con su clave, y se pueden añadir a una cuenta (§9).
7. **Coste fijo ≈ 0 € en la etapa 0** (tu condición): el Supabase Free de hoy, las webs en Cloudflare gratis,
   Paddle solo cobra por venta y el backoffice es una web estática más. Los riesgos del plan gratis (pausa, sin
   copias) se cubren con el aviso que ya existe, una reconciliación diaria con Paddle y una copia diaria. Según
   **ES-22** (aprobada), se pasa a Supabase Pro (25 $/mes) **con el primer cliente que paga**, antes del primer
   invitado de fuera o al 80 % de una cuota gratuita; el salto no reescribe nada (§7.2).
8. Te quedan **las decisiones de §11** (proveedor, precios, gracia, prueba gratuita, licencias de amigos…).

---

## 1. Qué hay hoy y qué falta

| Pieza | Hoy | Falta |
|---|---|---|
| Licencia | `licencias` (clave, titular, email, estado, `max_equipos`, `dias_offline`, `caduca`, `producto`, `origen`, `compra_ref`) | `cuenta_id` (ID-04), `organizacion_id` (§7 del modelo) |
| Qué da una licencia | `contrataciones` + `concesiones` → `resolve` (Python y TS con paridad) | `cantidad` (asientos), `asignaciones` |
| Catálogo y precios | `productos` (con `stripe_product`), `composiciones`, `planes` (con `stripe_price`), sin ningún precio | Precios reales; id del precio en el proveedor elegido |
| Token | Función `licencias`: clave + huella → token Ed25519 v1/v2, 7 días sin conexión | Pedirlo con la cuenta (JWT de Supabase) |
| Pago | **Nada** | Checkout, webhook, facturas, portal del cliente |
| Cuentas | Supabase Auth sin usar | IDENTITY (004), web de cuenta |
| Administración | `admin_licencias(_gui|_comercial).py` en tu PC con la clave de servicio | Backoffice web con roles y auditoría |
| Web | `phootflow.com` = landing estática (React + Vite, GitHub Pages, repo `phootflow-web`) con botón de descarga | Precios, alta, «Mi cuenta» |

Puntos de partida que **no** se tocan: la migración 003, la tabla `ajustes` (clave de firma), el formato del token y
la verificación en Python puro de `license.py`.

---

## 2. Recorrido del cliente, pantalla a pantalla

### 2.1 Comprar (persona)

| # | Pantalla | Dónde | Qué pasa |
|---|---|---|---|
| 1 | **Precios** | `phootflow.com/precios` (estática) | Tarjetas PF-PHO, PF-DES, PF-CRV, PF-ALL (PF-FSH y los workspaces no vendibles no salen: `productos.vendible`). Interruptor mensual/anual. Por producto: qué módulos abre (de la composición vigente) y precio con IVA «aprox. en tu país» (el importe final lo da el checkout). Debajo, «Espacios» opcionales compatibles (solo los `vendible`). Botón «Para equipos» → 2.2 |
| 2 | **Elegir** | ídem | Al pulsar «Empezar» se guarda la elección en la URL (`?plan=<id de planes>`) y se va a la cuenta. Nada de pago todavía |
| 3 | **Crear cuenta / Entrar** | `cuenta.phootflow.com` (IDENTITY, D-18/§10 del doc 15) | Correo + contraseña o enlace mágico (ID-03), CAPTCHA (ID-13), verificar el correo. Si ya tiene cuenta, entra. Respuestas que no revelan si el correo existe |
| 4 | **Resumen** | `cuenta.phootflow.com/comprar?plan=…` | Producto, periodo, precio, qué incluye, condiciones (desistimiento, §6.4), casilla «Empiezo a usarlo ya y pierdo el desistimiento» si la ley lo exige. Si ya tiene un producto que este contiene (PF-DES → PF-CRV), se ofrece **como cambio** con prorrateo, no como añadido (`modelo_comercial.md` §4). Workspace sin producto compatible: no se deja comprar |
| 5 | **Pago** | Checkout del proveedor (ventana superpuesta o página suya) | La función `tienda` crea la sesión de pago en el servidor con el precio de `planes` y `custom_data = {cuenta, licencia, plan, peticion}`; el navegador nunca elige importes. El proveedor pide país, NIF si es empresa (factura sin IVA intracomunitario), tarjeta/PayPal/… |
| 6 | **Listo** | `cuenta.phootflow.com/listo` | Espera a que llegue el webhook (consulta cada 2 s su licencia por la función `tienda`, máx. 60 s). Al llegar: «Ya tienes PHOOTFLOW PHOTOGRAPHY», botón **Descargar para Windows**, y cómo entrar. Si tarda: «Estamos confirmando el pago; te avisamos por correo» (el correo sale igualmente) |
| 7 | **Correo de bienvenida** | proveedor de correo (D-17/ID-12) | Enlace de descarga, «entra con tu cuenta», la **clave** (para PCs sin navegador o la app móvil) y la factura (del proveedor) |
| 8 | **Instalar y entrar** | PhootFlow | Primera vez: diálogo de licencia con dos botones: **«Iniciar sesión con PhootFlow»** (recomendado) y «Tengo una clave». El primero abre el navegador (ID-07, §6) y vuelve con el token. La app arranca con sus módulos |

Cada compra de una persona crea (o reutiliza) **su licencia personal**: una por cuenta y producto `escritorio`, con
clave generada como hoy (compatibilidad: la clave sigue sirviendo y la app móvil la usa). Comprar otro producto
añade una contratación a la misma licencia, como ya prevé el modelo (una suscripción con varios elementos).

### 2.2 Comprar para un equipo (organización, `modelo_comercial.md` §7)

1. «Para equipos» → tabla de asientos: productos × cantidad (mínimo §11, n.º 7).
2. Crear cuenta (como 2.1) y **crear la organización** (COLLABORATION, migración 006): nombre, NIF opcional.
   Quien la crea es su propietaria y puede gestionar licencias (`org.licencias.gestionar`).
3. Pago como 2.1 con `custom_data.organizacion`. La licencia de la organización tiene una contratación por producto
   con `cantidad` = asientos.
4. «Mi organización › Licencias»: asientos libres y ocupados por producto, **asignar** a un miembro (invitación de
   COLLABORATION si aún no lo es), quitar, comprar más o menos asientos (bajar por debajo de lo asignado se
   rechaza: antes hay que liberar).
5. Cada persona con asiento entra en PhootFlow con **su** cuenta y elige la organización activa (ID-15).

Esta parte depende de COLLABORATION (organizaciones) y va **después** de la venta a personas (§10).

### 2.3 «Mi cuenta»

| Sección | Qué hace | Cómo |
|---|---|---|
| **Mis licencias** | Productos y espacios vigentes, hasta cuándo, estado (activa, impago con gracia hasta…, cancelada al final del periodo), derechos que da (los mismos de `resolve`) | Función `tienda` (`mis_licencias`) |
| **Cambiar de plan** | Mensual ↔ anual, subir a CREATIVE o COMPLETE (cambio con prorrateo), añadir o quitar un espacio, bajar de plan al final del periodo | `tienda` → API del proveedor (nunca desde el navegador) |
| **Facturas y tarjeta** | Descargar facturas, cambiar método de pago, datos fiscales | **Portal del cliente del proveedor** (enlace firmado que genera `tienda`) |
| **Cancelar** | Al final del periodo (por defecto) | `tienda` → proveedor; el webhook pone `cancelar_al_final` |
| **Mis equipos** | PCs y móviles vinculados (nombre, versión, último uso) y **«Liberar»** | Sustituye a «Cambiar de PC» de David; límite de liberaciones (§11, n.º 9) |
| **Añadir una licencia que ya tengo** | Pega una clave antigua `PF-…` → se vincula a la cuenta | `licencias` (`vincular`, ID-04), con historial (§9) |
| **Clave de mi licencia** | Mostrar la clave (para la app móvil o un PC sin navegador) | Solo con sesión reciente |
| **Mi organización** | §2.2 | Si es administrador |

---

## 3. Arquitectura

```
phootflow.com (estática)          cuenta.phootflow.com (SPA)          admin.phootflow.com (SPA)
  precios, descargas                 registro, Mi cuenta, comprar       backoffice (licencias + errores)
        │                                   │ JWT de Supabase Auth              │ JWT + doble factor (aal2)
        │                                   ▼                                    ▼
        │                    Edge Function `tienda`  ─────► API del proveedor ◄── Edge Function `admin`
        │                                   │                     │                  │
        │                                   ▼                     │ webhooks         ▼
        │                        Postgres (RLS, sin políticas) ◄── Edge Function `pagos` (firma)
        │                                   ▲
PhootFlow (PC) ── clave + huella ──► Edge Function `licencias` ── (o JWT + huella) ─┘
PhootFlow (PC) ── «Iniciar sesión» ──► navegador ──► Supabase Auth (PKCE, ID-07)
```

- **Cuatro funciones, sin estado** (regla 3 de ESCALA): `licencias` (la de hoy + acción con cuenta), `tienda`
  (lo que pide el cliente con su JWT), `pagos` (solo webhooks del proveedor), `admin` (solo backoffice). Lo que no
  puede fallar (aplicar un pago, asignar un asiento, alta de equipo) va en **funciones SQL** con bloqueo de fila
  (R-20, R-23), llamadas por `rpc`.
- Las tablas siguen con RLS activo y **sin políticas**: solo las funciones (rol de servicio) leen y escriben. Las
  webs nunca hablan con PostgREST directamente para datos de licencias.
- LICENSING vive solo en el **proyecto central** (R-25, ES-06): la clave de firma no sale de `ajustes`.
- Las PWA de `PhootFlow-Mobile` siguen llamando a `licencias` como hoy; podrán comprarse en la misma web cuando
  David lo decida (§11, n.º 12).

---

## 4. Proveedor de pagos

Todo lo de esta sección se leyó en las páginas oficiales el **17/12/2026**. Lo que no aparecía en ellas va marcado
**«no verificado»**. Las cuentas fiscales que dependen de la situación de David van marcadas **«confirmar con el
asesor»**. Condición de David (17/12/2026): **sin cuota mensual**, que solo cobre por venta. Las cuatro opciones de
abajo la cumplen, salvo Stripe Tax Complete.

### 4.1 Vendedor o *merchant of record*

- **Stripe como pasarela**: el vendedor es David. Le toca:
  - darse de alta en la ventanilla única de la UE (OSS, régimen de la Unión) y presentar el modelo 369 cada
    trimestre;
  - emitir las facturas a nombre propio;
  - cumplir VERI\*FACTU antes del 06/10/2028 y la factura electrónica B2B desde el 06/10/2028;
  - ocuparse del desistimiento, de las disputas y del umbral del *sales tax* en cada estado de EE. UU.

  Stripe Tax calcula y cobra el IVA, pero en la UE no lo declara él: lo hace un socio de pago o David.
- **Merchant of record (MoR)**: el vendedor ante el cliente es el proveedor. Él cobra y declara el IVA de cada
  país, emite las facturas a su nombre, aplica el desistimiento y lleva los contracargos. David solo factura al
  MoR, que es una empresa de fuera de la UE: no necesita la OSS por estas ventas (**confirmar con el asesor** cómo
  va esa factura en su IVA).

### 4.2 Las opciones

| | **Paddle** (MoR) | **Stripe Managed Payments** (MoR de Stripe) | **Stripe** (vendedor = David) | Lemon Squeezy (MoR) |
|---|---|---|---|---|
| Tarifa | **5 % + 0,50 $** por transacción, todo incluido; sin cuota mensual | **3,5 %** sobre el total con IVA, **más** tarjeta (EEE 1,5 % + 0,25 €; internacional aparte) y Billing 0,7 %; sin conversión de divisa (Adaptive Pricing siempre activo) | Tarjeta EEE 1,5 % + 0,25 € (premium 2,8 %), internacional 3,15 % + 0,25 € (+2 % si hay conversión), Billing 0,7 %, Tax Basic 0,5 %. Tax Complete (presenta impuestos) desde 80 €/mes | **No admite altas nuevas; cierra el 31/03/2027** |
| IVA de la UE y del resto del mundo | Lo declara Paddle | Lo declara Stripe (más de 80 países) | **David** (OSS 369 trimestral, umbral de 10.000 €) | — |
| Factura al cliente | Paddle (Paddle.com Market Ltd, R. Unido, como revendedor) | Stripe/Link; el cliente ve «Sold through Link» y `LINK.COM*` en el extracto | David, a su nombre, con un sistema VERI\*FACTU | — |
| Contracargos | Incluidos | Los lleva Stripe; la disputa recibida cuesta 15 USD (según su FAQ) | De David; en EUR para España, **no verificado** | — |
| Reembolsos | Por API o por el panel | Stripe puede reembolsar **por su cuenta** hasta 60 días después de la compra o si no respondes en 48 h | De David | — |
| Portal del cliente (facturas, tarjeta, cancelar) | Incluido | link.com o el Customer Portal de Stripe | Customer Portal de Stripe (precio aparte **no verificado**) | — |
| Integración | Paddle.js (ventana superpuesta), API completa para cambiar planes y `quantity` | **Solo Checkout o Payment Links**; no admite suscripciones creadas fuera de Checkout ni dominio propio en el checkout | Todo | — |
| Asientos (`quantity`) | Lo admiten sus suscripciones (**no verificado** en una página leída hoy) | Como Stripe Billing, dentro de Checkout | Sí | — |
| Webhooks | `Paddle-Signature: ts=…;h1=…` (HMAC-SHA256 de `ts:cuerpo`); responder en < 5 s; hasta 60 reintentos en unos 2 días; duplicados por `event_id`; orden por `occurred_at` | `Stripe-Signature` (`t=`, `v1=`); reintentos hasta 3 días; duplicados por `event.id` | Igual que Managed Payments | — |
| Pruebas sin dinero real | Sandbox y simulador de webhooks | Modo de pruebas de Stripe | Modo de pruebas, `stripe trigger` | — |
| Pago a David | **Mensual** (antes del día 15), mínimo 100 € con saldo en EUR; sin comisión de EUR a un banco de la zona euro | Pagos normales de Stripe | Pagos normales de Stripe | — |
| Admisión | Revisión del dominio (web con términos, reembolsos y privacidad, con el nombre legal) e identidad; **un autónomo no necesita verificación de empresa** | España admitida «based on an eligibility review»; software descargable admitido | Inmediata | — |
| Claves de licencia | No las genera: nuestro webhook | No las genera: nuestro webhook | No | — |

Fuentes:

- Paddle:
  - https://www.paddle.com/pricing
  - https://www.paddle.com/help/manage/get-paid/when-and-how-do-i-get-paid
  - https://www.paddle.com/legal/checkout-buyer-terms
  - https://developer.paddle.com/concepts/customer-portal
  - https://developer.paddle.com/webhooks/signature-verification
  - https://developer.paddle.com/webhooks/respond-to-webhooks
  - https://developer.paddle.com/webhooks/overview
  - https://www.paddle.com/help/start/account-verification/what-is-business-verification
- Stripe Managed Payments:
  - https://support.stripe.com/questions/managed-payments-pricing
  - https://docs.stripe.com/payments/managed-payments
  - https://docs.stripe.com/payments/managed-payments/how-it-works
  - https://docs.stripe.com/payments/managed-payments/eligibility
- Stripe:
  - https://stripe.com/es/pricing
  - https://stripe.com/es/pricing/local-payment-methods
  - https://stripe.com/es/tax/pricing
  - https://docs.stripe.com/tax/filing
  - https://docs.stripe.com/webhooks
  - https://support.stripe.com/questions/dispute-fees-faq
- Lemon Squeezy:
  - https://www.lemonsqueezy.com/pricing
  - https://docs.lemonsqueezy.com/migration/comparison
- AEAT:
  - [modelo 369](https://sede.agenciatributaria.gob.es/Sede/iva/iva-comercio-electronico/presentacion-autoliquidaciones-periodicas-modelo-369.html)
  - [IVA y comercio electrónico](https://sede.agenciatributaria.gob.es/Sede/iva/iva-comercio-electronico.html)
  - [plazo de VERI\*FACTU (RDL 43/2026)](https://sede.agenciatributaria.gob.es/Sede/iva/sistemas-informaticos-facturacion-verifactu/nota-informativa-ampliacion-plazo-adaptacion-facturacion.html)
  - [calendario de la factura electrónica (RD 238/2026)](https://sede.agenciatributaria.gob.es/Sede/iva/factura-electronica/calendario-implantacion.html)
- Otros MoR (Polar.sh: 5 % + 0,50 $ y +1,5 % con tarjetas de fuera de EE. UU.; FastSpring: sin tarifa publicada):
  - https://polar.sh/resources/pricing
  - https://fastspring.com/pricing/

### 4.3 Cuánto te queda (precio con IVA incluido, tarjeta estándar del EEE)

Supuestos: 0,50 $ ≈ 0,45 € y la comisión se calcula sobre el importe cobrado (con IVA).

| | 19 €/mes, Alemania (19 %) | 19 €/mes, España (21 %) | 190 €/año, Alemania | 190 €/año, España |
|---|---|---|---|---|
| Base sin IVA | 15,97 € | 15,70 € | 159,66 € | 157,02 € |
| Stripe como vendedor (comisión 0,76 € / 5,38 €) | 15,20 € | 14,94 € | 154,28 € | 151,64 € |
| Paddle (comisión 1,40 € / 9,95 €) | 14,57 € | 14,30 € | 149,71 € | 147,07 € |
| Managed Payments (comisión 1,33 € / 11,08 €) | 14,63 € | 14,37 € | 148,58 € | 145,94 € |

Las cuentas:

- **Stripe** mensual: 0,285 + 0,25 + 0,133 + 0,095. Anual: 2,85 + 0,25 + 1,33 + 0,95.
- **Paddle** mensual: 0,95 + 0,45. Anual: 9,50 + 0,45.
- **Managed Payments** mensual: 0,665 + 0,535 + 0,133. Anual: 6,65 + 3,10 + 1,33.

Un MoR cuesta unos **0,6 € más al mes** y **4,5–5,7 € más al año** por cliente que Stripe como vendedor. Esa cuenta
no incluye lo que Stripe como vendedor añade aparte: el gestor que lleva la OSS, el programa VERI\*FACTU, las
disputas y, si no quieres presentar tú el IVA, Tax Complete desde 80 €/mes.

### 4.4 Recomendación: **Paddle**, y el código preparado para cambiar de proveedor

1. **Un MoR**, con pocos clientes y una sola persona. Los 3 puntos de más te ahorran el IVA de cada país, la OSS,
   VERI\*FACTU para estas ventas, el desistimiento y las disputas. Con 100 clientes al mes de 19 €, son unos 60 € al
   mes: menos de lo que cuesta un gestor que lleve la OSS.
2. **Paddle antes que Stripe Managed Payments**, aunque la diferencia de precio sea de céntimos:
   - **Integración.** Managed Payments solo admite Checkout y Payment Links, y las suscripciones creadas desde
     Checkout. Cambiar de plan, ajustar los asientos de una organización (`quantity`) o vender un espacio aparte
     puede chocar con esa limitación. Paddle lo hace todo por API.
   - **Reembolsos.** En Managed Payments, Stripe puede reembolsar por su cuenta hasta 60 días o si no contestas en
     48 h. Para una persona sola, eso es un riesgo.
   - **Cómo lo ve el cliente.** Con Managed Payments ve «Link» como vendedor. Con Paddle, la página es de PhootFlow
     y Paddle sale como revendedor.
   - **Madurez.** Paddle es un MoR veterano, con portal del cliente propio y webhooks bien documentados. Managed
     Payments es nuevo y depende de una revisión de elegibilidad.
   - **Lo que juega en contra de Paddle:** cobras una vez al mes (antes del día 15, con un mínimo de 100 €). Y la
     elección ya hecha (Stripe, 15/12/2026, `modelo_comercial.md` §4) dejó columnas `stripe_*` en la 003. No se
     tocan: la 008 añade las genéricas (§5.3).
3. **El código no queda atado a Paddle.** `pagos` y `tienda` hablan con un **adaptador** (`proveedor.ts`:
   `crearCheckout`, `verificarFirma`, `leerSuscripcion`, `cambiarPlan`, `enlacePortal`, `reembolsar`) y aplican
   siempre el mismo estado normalizado (§5.2). Pasar a Stripe, a Stripe como vendedor cuando haya volumen, o a
   otro MoR, es escribir otro adaptador. No cambian ni las tablas ni `resolve`.
4. **Esto reabre una decisión tuya**: el 15/12 elegiste Stripe (§11, n.º 1). Si prefieres seguir con Stripe, la
   opción equivalente sin papeleo fiscal es **Managed Payments**, con las limitaciones de arriba.
5. **Antes de abrir la venta**, con el asesor (§11, n.º 3): cómo se factura al MoR y que tu alta de autónomo cubre
   la venta de software.

---

## 5. Webhook y contrataciones

### 5.1 Principios

1. **Firma antes que nada.** Se lee el cuerpo en bruto, se verifica la firma HMAC-SHA256 del proveedor con el
   secreto (en los secretos de Supabase, nunca en el repo) en tiempo constante y con tolerancia de 5 min sobre la
   marca de tiempo (contra repeticiones). Sin firma válida: 401 y nada más.
2. **Cada evento una vez.** `insert into pagos_eventos (id, …) on conflict do nothing`: si ya estaba procesado,
   200 sin hacer nada (R-22). Si estaba con error, se reintenta.
3. **El estado viene del proveedor, no del evento.** Los eventos llegan repetidos y desordenados. Para cualquier
   evento de una suscripción, la función **vuelve a pedir la suscripción entera a la API del proveedor** y aplica
   ese estado. Además se guarda `actualizada_proveedor` (marca de tiempo del objeto) y no se aplica nada más viejo
   que lo ya aplicado.
4. **Una transacción por suscripción.** `pago_aplicar_suscripcion(jsonb)` (SQL, `security definer`, solo el rol de
   servicio) bloquea la licencia (`select … for update`), sincroniza sus contrataciones de ese proveedor, escribe
   `historial` (`quien = 'pagos:<id del evento>'`) y marca el evento procesado. O todo o nada.
5. **Responder rápido.** El proveedor reintenta si no recibe un 2xx; la función contesta 200 en cuanto lo ha
   aplicado (< 1 s habitualmente). Un error inesperado = 500 para que reintente, con el error guardado en el evento
   y visible en el backoffice («Reprocesar»).
6. **El pago nunca da derechos directamente:** solo modifica `contrataciones`. Una contratación `origen = manual` o
   `legado` **nunca** la toca el webhook.
7. **Red de seguridad:** acción `reconciliar` (diaria, §7.1): pide al proveedor lo cambiado en los últimos días y
   lo aplica igual. Un webhook perdido (proyecto pausado, fallo largo) se corrige solo al día siguiente.
8. **A quién pertenece:** lo dice el `custom_data` que puso `tienda` al crear el checkout (cuenta, licencia u
   organización, plan). El webhook no confía en el correo del checkout para encontrar al cliente. Un pago sin
   `custom_data` válido queda como «huérfano» en el backoffice (no se pierde ni da nada).

### 5.2 Mapeo de estados

| Estado de la suscripción en el proveedor | Contratación | Notas |
|---|---|---|
| activa / en prueba | `activa`, `fin_periodo` = fin del periodo pagado | Renovación = solo avanza `fin_periodo` |
| cancelación programada al final del periodo | `activa`, `cancelar_al_final = true` | «Cancelar» en Mi cuenta |
| impagada (cobro fallido, el proveedor reintenta) | `impagada`, `gracia_hasta` = primer fallo + gracia (§11, n.º 5) | `resolve` ya la respeta |
| pausada | `suspendida` | Si se permite pausar (§11) |
| cancelada / terminada | `terminada`, `fin_periodo` = fecha efectiva | Al final del periodo, no antes |
| elemento quitado de la suscripción | `terminada` esa contratación | Las demás siguen |
| elemento añadido | contratación nueva, `origen` = proveedor, `ref_proveedor` = id del elemento | Con la composición vigente del producto |
| cambio de plan del mismo producto (mensual→anual) | misma contratación, nuevo `plan_id` | Sin cortar derechos |
| subida PF-DES → PF-CRV | PF-DES `terminada` y PF-CRV nueva en la misma transacción | Sin hueco de derechos |
| `quantity` cambia | `cantidad` = `quantity` | Si queda por debajo de las asignaciones vivas: no se quita a nadie automáticamente; aviso al administrador y al backoffice |
| reembolso total | según §11, n.º 6 (recomendado: `terminada` ya, motivo «reembolso») | Lo inicia el backoffice o el cliente vía el proveedor |
| reembolso parcial | nada | Solo se registra la factura |
| contracargo (disputa) | `suspendida` con motivo «disputa»; si se gana, vuelve a `activa` | Aviso en el backoffice |

`resolve` no cambia: impago con gracia, suspendida, terminada y el vencimiento más lejano ya están (§3.3 del modelo).

### 5.3 Migraciones nuevas (numeración de ID-14)

Todas idempotentes, con su `_down.sql`, sin tocar la 003, aplicadas solo con el sí de David y en este orden:

| N.º | Dueño | Contenido |
|---|---|---|
| 004 | IDENTITY | `perfiles`, `dispositivos`, … (ya diseñada en `15_IDENTITY_DATA_MODEL.md`) |
| **005_licencia_cuenta** | LICENSING | `licencias.cuenta_id uuid null references auth.users on delete set null` + índice; función SQL `licencia_vincular(clave, cuenta)` (solo si `cuenta_id is null`, historial); `licencia_equipo(licencia, huella, nombre, version, usuario)` con bloqueo (R-23); `equipos.usuario_id uuid null`; contador de intentos por IP para claves (R-24) |
| 006 | COLLABORATION | organizaciones, miembros, invitaciones |
| 007 | COLLABORATION | colaboración |
| **008_pagos** | LICENSING | ver abajo |
| **009_asientos** | LICENSING | `licencias.organizacion_id` + `check` de un solo titular, `contrataciones.cantidad`, `asignaciones`, función `asiento_asignar` con bloqueo (R-20). Necesita la 006 |
| **010_admin** | común (backoffice) | `admin_roles`, `admin_auditoria` (§8). La escribe quien llegue antes (esta sesión o «Registro de errores») |

`008_pagos.sql`:

- `proveedores_pago`-independiente: columnas genéricas en vez de `stripe_*` (que siguen en la 003 y se ignoran si el
  proveedor no es Stripe): `productos.ref_pago text`, `planes.ref_pago text unique` (id del precio en el proveedor)
  y `planes.proveedor text`.
- Amplía los `check` de `contrataciones.origen` y `licencias.origen` con el proveedor elegido (p. ej. `paddle`)
  — `alter table … drop constraint … add constraint …` en la 008, **sin editar la 003**.
- `clientes_pago (id, proveedor, ref_cliente unique, cuenta_id, organizacion_id, creado)`: el cliente del
  proveedor de cada titular (uno por cuenta u organización).
- `suscripciones (id, proveedor, ref unique, licencia_id, cliente_id, estado, periodo_fin, cancelar_al_final,
  actualizada_proveedor, datos jsonb)`: espejo mínimo de lo que dijo el proveedor (para el backoffice y para no
  aplicar estados viejos).
- `pagos_eventos (id text primary key, proveedor, tipo, recibido, procesado, error, intentos, ref_objeto)`: sin el
  cuerpo entero (datos personales); solo lo necesario para reprocesar pidiendo el objeto al proveedor.
- `facturas (id, proveedor, ref unique, licencia_id, cliente_id, importe_cent, impuesto_cent, moneda, estado,
  url, emitida)`: enlaces a la factura del proveedor (no se guardan PDFs).
- `devoluciones (id, factura_id, importe_cent, motivo, pedida_por, estado, ref_proveedor, creada)`.
- `peticiones_checkout (id, cuenta_id, organizacion_id, plan_id, creada, ref_proveedor, estado)`: lo que `tienda`
  preparó, para casar el webhook y para la pantalla «Listo».
- Funciones SQL `pago_aplicar_suscripcion(jsonb)`, `pago_registrar_factura(jsonb)`, `pago_evento_marcar(id, error)`.

`derechos.py`/`derechos.ts`: `contrataciones_de_persona` (§7.3 del modelo) con pruebas de paridad, como hoy. Las
pruebas del webhook: un falso proveedor que firma eventos, repetidos y desordenados, sobre Postgres local (o el
falso PostgREST de `tests/test_admin_comercial.py`).

### 5.4 Correcciones del estudio de escala (R-20…R-25, `docs/PHOOTFLOW_ESCALA.md` §5)

| # | Qué decía el estudio | Cómo queda aquí |
|---|---|---|
| R-20 | Asignar un asiento comprobando y luego insertando deja pasar dos a la vez | Función SQL `asiento_asignar(contratacion, usuario, por, motivo)` en la 009: `select … for update` de la contratación, cuenta las asignaciones vivas e inserta **en la misma transacción**; si no queda, `sin_asientos`. Igual para bajar `quantity` (§5.2): la misma función bloquea antes de comprobar. Ni `tienda` ni `admin` insertan asignaciones directamente |
| R-21 | Cuotas de almacenamiento | **No aplica**: regla 0 (PhootFlow no aloja archivos de clientes); LICENSING no tiene cuotas de bytes |
| R-22 | El webhook puede llegar repetido y desordenado | `pagos_eventos (id primary key)` con el id del evento del proveedor (`event_id` de Paddle o `evt_…` de Stripe: tabla genérica, no `stripe_eventos`); el estado se **pide al proveedor** y se aplica solo si su `updated_at`/`occurred_at` es posterior a `suscripciones.actualizada_proveedor`, nunca por orden de llegada (§5.1, puntos 2–3). Más `reconciliar` diario (punto 7) |
| R-23 | Alta de equipo en llamadas separadas: dos PCs a la vez pasan `max_equipos` | Función SQL `licencia_equipo(licencia, huella, nombre, version, usuario)` en la 005: bloquea la licencia (o, con cuenta, la persona), cuenta e inserta o actualiza en una transacción; `licencias` la llama por `rpc` en los dos caminos (clave y cuenta). «Liberar» (web, backoffice) usa el mismo bloqueo |
| R-24 | Sin límite de peticiones: se pueden probar claves sin freno | Tabla `limites_peticion (clave_hmac, ventana, n)` en la 005: HMAC-SHA256 de la IP con un secreto de la función (nunca la IP en claro), ventana de 1 h; más de 20 claves que no existen desde la misma IP → 429 `demasiadas` durante la ventana. Se aplica a la acción con clave, a `vincular` y a la consulta de la pantalla «Listo» de `tienda`. Respuesta igual para «no existe» y «limitado» tras el corte. Las filas viejas las borra la misma función (sin tareas aparte) |
| R-25 | La clave de firma vive en `ajustes` y se crea en la primera petición | Escrito en §3 y §7.2: LICENSING e IDENTITY **solo en el proyecto central**; ninguna celda tiene `ajustes` ni firma. **La tabla `ajustes` no se toca**: ninguna migración de este documento la lee, la cambia ni la copia; la copia de seguridad de la clave la guarda David a mano (ES-22, §7.1) |

Y una más del mismo estudio: el 409 `limite_equipos` de hoy devuelve los **nombres de los otros PCs** a quien
presenta la clave. Con la web, ese detalle va a «Mis equipos» (con sesión) y el 409 solo dice cuántos hay.

---

## 6. Inicio de sesión con cuenta en el escritorio

Lo decide IDENTITY (ID-07, ID-08); LICENSING solo añade cómo se pide el token. Nada cambia para quien usa clave.

### 6.1 Flujo

1. Diálogo de licencia → «Iniciar sesión con PhootFlow». La app abre el navegador del sistema en
   `cuenta.phootflow.com/escritorio?…` con PKCE S256, `state` y redirección a `http://127.0.0.1:<puerto efímero>`
   (RFC 8252, el patrón de `drive.py.connect`). Forma A, B o C de ID-07 según el prototipo de la fase I3.
2. La app canjea el código, guarda el **refresh token** con DPAPI (`storage.secrets.SecretFile`, nunca en
   `licencia.json`) y registra el dispositivo (ID-08).
3. Pide el token de licencia: `POST licencias {accion: "token", huella, nombre, version, org?}` con
   `Authorization: Bearer <access token>`. La función verifica el JWT (sin `verify_jwt` global: la función sigue
   aceptando claves sin JWT), comprueba `identidad.activa()` y calcula los derechos de **la persona**: sus licencias
   propias (`cuenta_id`) + su asiento en la organización activa (§7.3 del modelo).
4. Responde el mismo **token v2** (`derechos`, `productos`, `hasta`) con `usuario` y `org`; `clave` = null.
   `license.py` lo verifica igual que hoy. Sin conexión: igual que hoy (7 días, o lo que se decida para
   organizaciones).
5. `watch()` cada 6 h renueva el access token con el refresh token y pide otro token de licencia. Si la cuenta se
   desactiva o el dispositivo se revoca, la renovación falla y el token vence en su `hasta`.

### 6.2 Equipos con cuenta

`equipos.usuario_id`: los PCs de una persona se cuentan **por persona**, no por licencia (una persona con PF-PHO y
un workspace en dos licencias no gasta dos equipos). Límite = el mayor `max_equipos` de sus licencias vigentes. Alta
por `licencia_equipo` con bloqueo (R-23). «Mis equipos» en la web y «Cerrar sesión en este equipo» en la app lo
liberan.

### 6.3 Clave y cuenta a la vez

- Una persona que entró con cuenta no necesita la clave; la clave de su licencia **sigue valiendo** (para la PWA o un
  PC sin navegador) y cuenta en los mismos equipos.
- Pasar de clave a cuenta en un PC: «Iniciar sesión» sustituye el token; si la clave no está en la cuenta, la app
  ofrece «Añadir esta licencia a tu cuenta» (`vincular`).

### 6.4 Legal del cliente (desistimiento de contenido digital)

Un consumidor de la UE tiene 14 días de desistimiento, que se pierde si empieza a usar un contenido digital con su
consentimiento expreso y reconocimiento. Si el proveedor es MoR, el vendedor es él y sus condiciones cubren esto;
con Stripe, el texto y la casilla son de David (y conviene revisarlo con su asesor). En ambos casos la pantalla 4
de §2.1 lo muestra.

---

## 7. Dónde se alojan las webs y cuánto cuestan

Las tres webs son SPA estáticas (Vite + TypeScript): no tienen servidor propio, porque todo lo que necesita uno va
en las Edge Functions de Supabase. Datos comprobados el **17/12/2026** en las páginas oficiales:

| Opción | Qué dice | Fuente |
|---|---|---|
| **GitHub Pages** (donde está hoy `phootflow.com`) | No está permitido usarlo como alojamiento gratuito «to run your online business, e-commerce site», y no debe usarse para enviar contraseñas. 1 GB por sitio y 100 GB/mes (límite blando). Un dominio propio por repositorio | https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits |
| **Cloudflare** (Workers con recursos estáticos, o Pages) | Gratis: 100 proyectos, 100 dominios por proyecto, 500 compilaciones/mes en Pages; «Requests to static assets are free and unlimited» en Workers. En las páginas leídas no hay ninguna cláusula de «no comercial», pero no se leyeron los términos generales: **confirmar** antes de L5 | https://developers.cloudflare.com/pages/platform/limits/ · https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/ |
| Cloudflare Access (Zero Trust) | Gratis hasta 50 usuarios; después, 7 $ por usuario y mes | https://www.cloudflare.com/plans/zero-trust-services/ |
| Vercel | El plan Hobby es solo «for your personal or non-commercial use». Pro cuesta 20 $ por plaza y mes | https://vercel.com/legal/terms (§4) · https://vercel.com/pricing |
| Netlify | Free: 300 créditos al mes (el ancho de banda gasta 20 por GB). Personal: 9 $/mes. El uso comercial en Free **no se pudo comprobar**: el acuerdo es un PDF | https://www.netlify.com/pricing/ |
| **Supabase** | Pro desde 25 $/mes. Los proyectos Free se pausan tras una semana sin actividad. El MFA TOTP es gratis y viene activado en todos los proyectos. El SMTP por defecto es solo para pruebas (2 correos/hora y solo a miembros de la organización), así que en producción el SMTP propio es obligatorio | https://supabase.com/pricing · https://supabase.com/docs/guides/auth/auth-mfa/totp · https://supabase.com/docs/guides/auth/auth-smtp |

**Propuesta (resuelve D-18 en lo que toca a estas webs):**

- **Cloudflare, plan gratuito**, para las tres:
  - `phootflow.com`: el repo `phootflow-web` actual, con la página de precios. Se saca de GitHub Pages, que excluye
    los sitios de negocio.
  - `cuenta.phootflow.com`: `PhootFlow-Mobile/apps/cuenta`, como propone IDENTITY §10.
  - `admin.phootflow.com`: `PhootFlow-Mobile/apps/admin`.

  Coste: 0 €. El DNS de `phootflow.com` pasaría a Cloudflare, o como mínimo se apuntarían ahí los registros de los
  tres sitios.
- `admin.phootflow.com` detrás de **Cloudflare Access** (gratis, lista de correos permitidos). Es una capa más
  sobre el doble factor de §8.2, no la sustituye.
- **Correo transaccional**: D-17/ID-12. Hace falta un SMTP propio, porque el de Supabase envía 2 correos por hora y
  solo a los miembros de la organización. Hay proveedores con un nivel gratuito que basta para empezar. Elegirlo es
  decisión de David (§11).

### 7.1 Etapa 0: sin servidor y con coste fijo ≈ 0 (condición de David, 17/12/2026)

«Por el momento vamos a ser pocos usuarios… de momento vamos sin servidor, como está funcionando ahora. Pero hay
que prever escalarlo.»

- **Supabase**: el proyecto `phootflow` está hoy en el **plan Free**, activo y en eu-central-1. Lo he comprobado en
  modo solo lectura el 17/12/2026, sin tocar nada. Se sigue con él: Edge Functions, Auth y Postgres. No hay VPS, ni
  contenedores, ni servidores propios.
- **Webs**: en Cloudflare, gratis (arriba).
- **Pagos**: Paddle, que cobra por venta y no tiene cuota mensual (§4).
- **Backoffice**: la web estática `admin.phootflow.com` (§8), también gratis: Supabase Auth con TOTP y la función
  `admin`. **Mientras no exista** (hasta L3), sigue la ventana local `admin_licencias_gui.py` tal como está. No
  hace falta adelantar la web: con pocos clientes, la ventana basta para dar cortesías y liberar equipos, y Paddle
  lleva sus propios pagos y reembolsos en su panel.

Cuotas del plan **Free** y cuánto se acercaría PhootFlow a ellas (https://supabase.com/pricing, 17/12/2026):

| Cuota (Free) | Límite | Uso previsto | Se llena con… |
|---|---|---|---|
| Base de datos | 500 MB | Licencias, equipos, contrataciones, historial, eventos de pago: unos pocos KB por cliente | Decenas de miles de clientes. **Ojo**: la comparte con el registro de errores (`errores.*`), que tiene su propio tope (`admin_tamano`) |
| Invocaciones de Edge Functions | 500 000 al mes | Cada PC renueva el token cada 6 h (≈ 120 al mes) + compras y webhooks (pocos) + errores | ≈ 3 500–4 000 PCs activos a la vez (menos si el registro de errores envía mucho) |
| Usuarios de Auth (MAU) | 50 000 | Una cuenta por cliente | Muy lejos |
| Salida (egress) | 5 GB | Respuestas JSON de pocos KB | Muy lejos (las descargas de PhootFlow van por GitHub Releases) |
| Copias de seguridad | **Ninguna** | — | **Es el riesgo real** (abajo) |
| Registros | 1 día | — | Depurar un webhook fallido de hace dos días no es posible |
| Proyectos activos | 2 por cuenta | `phootflow` (y `linked-and-in`, pausado) | Un proyecto de pruebas aparte ocuparía el segundo |

Si una cuota se pasa en Free, hay un aviso y un plazo de gracia. Después, Supabase puede pausar el proyecto, pasar
la base de datos a solo lectura o contestar 402
(https://supabase.com/docs/guides/platform/billing-faq).

La etapa 0 en Free cubre **lo de hoy** (licencias por clave, amigos y legado) y **todas las pruebas sin dinero
real** (L2–L4). Con el primer cobro real se pasa a Pro (ES-22, §7.2): los riesgos de abajo dejan de ser de la venta.

Riesgos de la etapa 0 y cómo se cubren sin pagar:

1. **Pausa por inactividad** (una semana sin actividad,
   https://supabase.com/docs/guides/platform/free-project-pausing). Lo evitan dos cosas: el aviso que ya existe
   (`.github/workflows/licencias_despierto.yml`, cada 3 días) y las renovaciones de los propios clientes. Con
   clientes de pago, el proyecto nunca está una semana parado. Supabase no documenta qué responde un proyecto
   pausado, así que **no se debe suponer que los webhooks esperan**:
   - Paddle reintenta hasta 60 veces durante unos 2 días.
   - Para lo que se pierda, `pagos` tiene la acción **`reconciliar`**, que pide a Paddle las suscripciones cambiadas
     en los últimos N días y aplica su estado con la misma función SQL (§5.1, punto 3). La lanza el mismo flujo
     programado de GitHub una vez al día, con un secreto propio. Así nunca se pierde un pago, aunque falle un
     webhook.
2. **Sin copias de seguridad en Free.**
   - Las suscripciones se pueden rehacer desde Paddle con `reconciliar`.
   - Las licencias, los equipos y las cortesías no, así que se propone una **copia diaria** con `pg_dump`, cifrada,
     desde un flujo de GitHub Actions a un repositorio privado o a la nube de David. Necesita la contraseña de la
     base de datos como secreto de GitHub. Esa credencial la pone David, si lo aprueba (§11). Es la «exportación
     periódica de las tablas de licencias» de ES-22.
   - **Clave de firma:** ES-22 pide además una copia de la clave de firma **fuera de Supabase, guardada por David**
     (en su gestor de contraseñas o un medio sin conexión). Se lee una vez, por David, desde el panel; **la tabla
     `ajustes` no se toca ni se reescribe**. Si se perdiera el proyecto, con esa copia todas las apps instaladas
     seguirían aceptando los tokens.
3. **Registros de 1 día.** La tabla `pagos_eventos` (§5.3) guarda tipo, estado, error e intentos de cada evento,
   así que el backoffice ve lo que pasó sin depender de los registros de Supabase.
4. **Pruebas sin dinero real** (L2–L4). La rama de base de datos de Supabase es de pago, así que se proponen:
   - un **segundo proyecto Free** `phootflow-pruebas` con las mismas migraciones (ocupa el segundo hueco: no se
     podría reanudar `linked-and-in` a la vez);
   - o, si David no quiere, Postgres local en Docker (`supabase start`) **solo en su PC** para las pruebas
     automáticas.

   El proyecto real no recibe nada de pruebas.

### 7.2 Cuándo dar el salto y cuánto cuesta

**Nada se reescribe al subir de plan**: es el mismo proyecto, con las mismas funciones, tablas y URLs. Supabase
Pro se activa en el panel. Lo único que se cambia es el flujo de copia de seguridad, que se quita porque Pro las
hace solo.

| Salto | Cuándo (lo primero que ocurra) | Coste |
|---|---|---|
| **Supabase Free → Pro** (ES-22, aprobada) | Lo primero que ocurra: **el primer cliente que paga** (es decir, al abrir la venta real, L5); **antes del primer invitado de fuera** (colaboración); o el **80 % de cualquier cuota** gratuita: 400 MB de base de datos, 400 000 invocaciones al mes, 40 000 MAU o 4 GB de salida. Con el primer cobro, los 25 $ salen de los ingresos y a cambio hay copias y registros de 7 días: la cifra de «≈ 50 € netos al mes» de la primera versión de este documento queda sustituida por esta regla, más prudente | **25 $/mes**. Incluye 8 GB de base de datos, 2 M de invocaciones, 100 000 MAU, 250 GB de salida, copias de 7 días, registros de 7 días. **Tope de gasto activado con alertas al 80 %** (ES-08): pasada una cuota se corta ese recurso en vez de cobrar; en LICENSING lo que podría cortarse es poco (respuestas JSON). Por encima, si un día se quita el tope: 2 $ por millón de invocaciones y 0,00325 $ por MAU | **25 $/mes**. Incluye 8 GB de base de datos, 2 M de invocaciones, 100 000 MAU, 250 GB de salida, copias de 7 días, registros de 7 días y tope de gasto activado por defecto. Por encima: 2 $ por millón de invocaciones y 0,00325 $ por MAU |
| Hosting de las webs | Solo si Cloudflare limitara el uso comercial en su plan gratuito (pendiente de comprobar en sus términos) | Workers Paid desde 5 $/mes (**no verificado hoy**) o Netlify Personal 9 $/mes |
| Correo | Al superar el nivel gratuito del proveedor que se elija | Según el proveedor (D-17) |
| Cloudflare Access | Más de 50 personas en el backoffice | 7 $ por usuario y mes |
| Pagos | Con volumen (p. ej. > 5 000 €/mes), Stripe como vendedor ahorra ≈ 3 puntos: unos 150 €/mes a esa cifra, frente al coste de llevar la OSS y VERI\*FACTU | Cambiar el adaptador (§4.4), sin tocar las tablas |
| Escalas mayores | Las de `docs/PHOOTFLOW_ESCALA.md` §3–4 (compute Small, réplicas, celdas). LICENSING es menos del 10 % del plano de control | Allí |

Coste fijo mensual de la etapa 0 (hoy, pruebas): **0 €**, más el correo si su nivel gratuito no basta. Desde el
primer cliente de pago: **≈ 25 $/mes** de Supabase Pro + las comisiones de Paddle por venta.

**Dónde vive LICENSING al crecer (ES-06, aprobada; R-25):** LICENSING e IDENTITY viven **solo en el proyecto
central** (plano de control). Si un día una organización grande pasa a su propia celda (proyecto o servidor de
datos), esa celda **nunca** tiene `ajustes`, ni firma licencias, ni recibe webhooks de pago: las funciones
`licencias`, `tienda`, `pagos` y `admin` siguen en el central. La clave de firma no se mueve ni se regenera.

---

## 8. Backoffice web (único, con «Registro de errores»)

### 8.1 Qué es

Una SPA `PhootFlow-Mobile/apps/admin` (misma pila Vite + TypeScript que las PWA) en `admin.phootflow.com`, sin
enlaces desde la web pública. Dos dominios en la misma app, cada uno con sus permisos:

| Sección | Dueño | Sustituye a |
|---|---|---|
| Clientes | LICENSING | — (cuentas, organizaciones, sus licencias y pagos en una ficha) |
| Licencias | LICENSING | `admin_licencias(_gui).py`: crear manual (cortesía, amigos), revocar, reactivar, liberar equipos, cambiar límites, ver equipos |
| Contratación | LICENSING | panel «Contratación» de `admin_licencias_comercial_gui.py`: contratar a mano, cambiar estado y fechas, retirar, pasar a COMPLETE, concesiones con motivo, derechos efectivos y avisos de `resolve` |
| Catálogo y planes | LICENSING | pestañas Catálogo y Planes: un plan nuevo se enlaza a un precio del proveedor pegando su id; la función lo comprueba con la API (importe, moneda, periodo) antes de guardarlo |
| Pagos | LICENSING | — suscripciones, facturas (enlace al proveedor), **devoluciones** (por la API del proveedor, con motivo), disputas, pagos huérfanos, eventos del webhook con «Reprocesar» |
| Errores | Registro de errores | — (su diseño) |
| Auditoría | común | todo lo hecho en el backoffice, filtrable |
| Administradores | común | solo `owner`: dar y quitar roles |

### 8.2 Acceso

- Entrar con una **cuenta de IDENTITY** (la misma Supabase Auth) **con doble factor TOTP obligatorio**: la función
  `admin` exige `aal2` en el JWT.
- Rol en una tabla `admin_roles (usuario_id, rol, dado_por, desde)` — nunca en `user_metadata` (lo puede cambiar el
  propio usuario). Roles: `owner` (todo, incluido dar roles), `soporte` (ver clientes y licencias, liberar equipos,
  ver errores; sin dinero ni catálogo), `finanzas` (pagos y devoluciones).
  Cada acción comprueba un permiso concreto (`licencias.conceder`, `pagos.devolver`, `catalogo.editar`,
  `errores.ver`…), con la tabla de permisos por rol en un JSON común, como `assets/collab/roles.json`.
- La web **nunca** lleva la clave de servicio. Todo pasa por la Edge Function `admin` (con `verify_jwt = true`), que
  comprueba rol y `aal2` y usa la clave de servicio dentro.
- Capa extra opcional: Cloudflare Access delante de `admin.phootflow.com` (§7), que impide incluso cargar la SPA a
  quien no esté en la lista.
- Emergencia (*break-glass*): la clave de servicio en `%APPDATA%\PhootFlow\admin.env` y `admin_licencias.py` siguen
  existiendo solo en el PC de David, para cuando Auth o la web fallen.

### 8.3 Auditoría

`admin_auditoria (id, cuando, usuario_id, rol, accion, objeto, antes jsonb, despues jsonb, motivo, ip_hash)`, de
**solo añadir**: un disparador rechaza `update` y `delete` (como la actividad de COLLABORATION). Las acciones con
dinero (devolución, conceder un producto sin pago, cambiar un plan) exigen motivo. Además, todo cambio de licencias
sigue dejando su fila en `historial` (`quien` = `admin:<correo>`), así el panel de la licencia lo enseña como hoy.

### 8.4 Coordinación con «Registro de errores»

Acordado con esa sesión el 17/12/2026 (también en `docs/registro_errores.md` §9.1):

- Una sola app (`apps/admin`) con el mismo acceso (`admin_roles`, `aal2`) y la misma auditoría.
  `admin_roles` y `admin_auditoria` van en la migración común, que escribe quien llegue antes.
- La función `admin` es de LICENSING. Tiene un módulo «errores» que, con el rol de servicio, llama a las funciones
  SQL del esquema `errores`:
  - `admin_grupos(filtros)`
  - `admin_grupo(id)`
  - `admin_muestras(grupo, desde, n)`
  - `admin_cambiar(id, cambios, quien)`
  - `admin_resumen(version)`
  - `admin_equipo(equipo)`
  - `admin_tamano()`
  - `olvidar(equipo)`

  Esas funciones las escribe esa sesión en su migración `0xx_errores.sql`, con tablas solo en el esquema
  `errores`. En ellas, `quien` es el `usuario_id` del administrador.
- La ingesta de errores es otra función, `errores`, con `verify_jwt = false`.
- Permisos y roles propuestos:

  | Permiso | Qué permite | Roles |
  |---|---|---|
  | `errores.ver` | Ver los errores | `owner`, `soporte` |
  | `errores.gestionar` | Cambiar el estado, «corregido en» y las notas | `owner`, `soporte` |
  | `errores.contacto` | Ver titular y correo, solo en las muestras con «contactarme»; cada consulta queda auditada | `owner`, `soporte` |
  | `errores.borrar` | Olvidar un equipo y borrar grupos | `owner` |

  Con esto ya no hace falta un rol aparte `errores`.
- Si esta sesión toca `admin_licencias_gui.py`, avisa a la de errores: la pestaña provisional de errores depende
  de ER-08.

---

## 9. Transición de las licencias actuales

1. **Nada cambia sin hacer nada:** las claves siguen valiendo con las apps instaladas, con sus contrataciones
   `legado` (PF-ALL sin fin) que el webhook nunca toca.
2. **Vincular a una cuenta:** en «Mi cuenta › Añadir una licencia que ya tengo» la persona pega su clave; si la
   licencia no tiene cuenta, pasa a ser suya (`licencia_vincular`, historial). **No** se vinculan solas por correo:
   los correos de las licencias antiguas los escribió David a mano y no están verificados.
3. **Desde el backoffice:** David puede vincular una licencia a una cuenta existente (con motivo, auditado), por si
   alguien perdió su clave.
4. **Si un usuario antiguo empieza a pagar:** la compra añade contrataciones nuevas a **su misma licencia** (no otra
   licencia). Si tenía PF-ALL legado y compra, se le avisa de que ya lo tiene. Qué pasa con las licencias legado
   gratuitas a largo plazo lo decide David (§11, n.º 10).
5. **Apps antiguas (< 0.12.3):** la regla 426 «actualizar» sigue para las claves. Las apps que inician sesión con
   cuenta son siempre nuevas.
6. **Retirar las herramientas locales:** cuando el backoffice haga todo lo de `admin_licencias_gui.py`, la ventana
   queda como emergencia y se **rota la clave secreta** de Supabase que hay en `admin.env` (la nueva solo en ese PC).

---

## 10. Fases (cada una con el sí de David)

| Fase | Qué | Depende de | Sin dinero real |
|---|---|---|---|
| L1 | Este documento | — | — |
| L2 | Cuenta del proveedor **en modo pruebas** (la crea David), migraciones 005 y 008 en una **rama de Supabase** o proyecto de pruebas, funciones `tienda` y `pagos`, páginas de precios, comprar, «Listo» y «Mi cuenta» básica; pruebas automáticas del webhook (repetidos, desordenados, firma mala) | IDENTITY I1–I2 (004 y web de cuenta) | Sí: tarjetas de prueba del proveedor |
| L3 | Backoffice (con «Registro de errores»): 010, función `admin`, secciones de licencias, contratación, pagos y auditoría | L2 | Sí |
| L4 | Inicio de sesión con cuenta en PhootFlow (`license.py` + acción `token` de `licencias`), «Mis equipos» | IDENTITY I3 (ID-07) | Sí |
| L5 | Abrir la venta: **Supabase Pro con tope de gasto y alertas** (ES-22, ES-08), `reconciliar` funcionando, cuenta real del proveedor, precios reales, textos legales revisados por el asesor, prueba de carga (regla 7 de ESCALA) | L2–L4 y las decisiones de §11 | **No** |
| L6 | Organizaciones y asientos (009, «Mi organización») | COLLABORATION 006 | Sí, luego real |

---

## 11. Decisiones para David

| # | Pregunta | Recomendación |
|---|---|---|
| 1 | Proveedor de pagos (reabre el «Stripe» del 15/12/2026) | **Paddle** (MoR, sin cuota, 5 % + 0,50 $), con el adaptador para poder cambiar. Alternativa: Stripe Managed Payments (§4.4) |
| 2 | ~~Etapa 0 y salto~~ | **Decidido por ES-22** (17/12/2026): Free mientras sean pruebas y licencias de hoy; Pro con el primer cliente de pago |
| 3 | Revisar con tu asesor: cómo facturas al MoR, si tu alta de autónomo cubre la venta de software y los textos legales (términos, privacidad, reembolsos: Paddle los exige publicados en la web) | Antes de L5 |
| 4 | Precios: los de cada producto (mensual y anual) y las nueve preguntas de `modelo_comercial.md` §7.8 | Pendiente tuyo; el diseño no depende de las cifras |
| 5 | Gracia en caso de impago (`gracia_hasta`) | 14 días desde el primer fallo (Paddle sigue reintentando el cobro) |
| 6 | Reembolso total: ¿se quita el acceso ya o al final del periodo pagado? | Ya (motivo «reembolso»), salvo que lo concedas tú como cortesía desde el backoffice |
| 7 | Prueba gratuita | 14 días sin tarjeta, con una concesión temporal (`concesiones`, hasta la fecha), sin pasar por Paddle; una por cuenta |
| 8 | Mínimo de asientos para una organización | 2 (ya propuesto en §7.8) |
| 9 | Cuántas veces puede un cliente liberar un equipo él mismo | 3 cada 30 días; más, por soporte |
| 10 | Licencias antiguas gratuitas (amigos, PF-ALL «legado»): ¿para siempre o con fecha? | Siguen como están; las revisas una a una en el backoffice cuando quieras |
| 11 | Mover `phootflow.com` de GitHub Pages a Cloudflare y crear `cuenta.` y `admin.` (y el DNS) | Sí, en L2; lo creas tú |
| 12 | ¿Vender también Lite y Pro (móvil) en la web? | Más adelante; primero el escritorio |
| 13 | Correo transaccional (D-17/ID-12) | Un proveedor con nivel gratuito y dominio propio; decídelo con IDENTITY |
| 14 | Copia diaria de la base con `pg_dump` desde GitHub Actions (necesita la contraseña de la base como secreto, que pones tú) y copia de la clave de firma guardada por ti (ES-22) | Sí, mientras sea Free |
| 15 | Entorno de pruebas: segundo proyecto Free `phootflow-pruebas` o Supabase local en tu PC | Segundo proyecto Free |
| 16 | Días sin conexión para el token pedido con cuenta | 7, igual que con clave |
| 17 | ¿Apruebas empezar L2 (web y pago en modo de pruebas)? | Cuando IDENTITY tenga la 004 y la web de cuenta (I1–I2) |
