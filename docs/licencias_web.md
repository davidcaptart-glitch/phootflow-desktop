# Licencias en la web: venta sin intervención y backoffice (fase 1, diseño)

Estado: **diseño con las 17 decisiones respondidas por David el 17/12/2026 (§11)**; pagos con Stripe. L2 empieza solo cuando avise la sesión coordinadora, después de IDENTITY. No hay código, ni migraciones, ni cuentas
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
2. **Proveedor de pagos: Stripe, con David como vendedor** (decidido el 17/12/2026). Se usan Checkout, Billing,
   Customer Portal y Stripe Tax. No hay cuota mensual: Stripe cobra ≈ 4 % por cada venta de 19 €. Tu asesor lleva
   la OSS y el modelo 369 y VERI\*FACTU. Paddle y Stripe Managed Payments quedan como alternativas detrás de un
   adaptador. La comparación con cifras y enlaces está en §4.
3. **Por dentro no cambia la regla de oro:** el acceso lo sigue decidiendo `resolve` sobre `contrataciones`. El pago
   solo crea y modifica contrataciones, nunca da derechos por su cuenta. Las apps instaladas no notan nada.
4. **Webhook idempotente** en una Edge Function `pagos` nueva: firma verificada, cada evento una vez, y el estado se
   toma siempre del proveedor (no del orden de llegada) dentro de una función SQL con bloqueo (§5).
5. **Backoffice web único** con la sesión «Registro de errores»: `admin.phootflow.com`, cuenta de IDENTITY con
   doble factor obligatorio, roles, todo por una Edge Function `admin` y auditoría de solo añadir (§8). Sustituye a
   `admin_licencias_gui.py`, que queda solo como emergencia.
6. **Las licencias de hoy siguen valiendo para siempre** con su clave, y se pueden añadir a una cuenta (§9).
7. **Coste fijo ≈ 0 € en la etapa 0** (tu condición): el Supabase Free de hoy, las webs en Cloudflare gratis,
   Stripe solo cobra por venta y el backoffice es una web estática más. Los riesgos del plan gratis (pausa, sin
   copias) se cubren con el aviso que ya existe, una reconciliación diaria con Stripe y una copia diaria cifrada. Según
   **ES-22** (aprobada), se pasa a Supabase Pro (25 $/mes) **con el primer cliente que paga**, antes del primer
   invitado de fuera o al 80 % de una cuota gratuita; el salto no reescribe nada (§7.2).
8. **Las 17 decisiones de §11 están respondidas** (17/12/2026). Quedan para el final los precios y la revisión
   con tu asesor, antes de la primera venta real.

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

### 1.1 Tipos de licencia: qué está decidido y qué hay en el código (23/12/2026)

La lámina de Precios y Compra (D-267) solo recoge los cuatro productos de pago del catálogo v1. Faltan los tipos
aprobados el 22/12, así que Precios y Compra esperan. «Listo» y Licencias no dependen de esto.

| Tipo | Qué da | Cómo se consigue | Decisión | En el código | Falta |
|---|---|---|---|---|---|
| **FREE** (por familia) | Todo lo local de los módulos principales (motores, IA local, exportar, LIBRARY, ACADEMY, `ai.*`, `production.preflight`). Sin espacios ni servicios con cuota. Un módulo principal nunca lleva candado ni «pago». PF-ALL FREE abre los 7 entornos | Cuenta de IDENTITY + elegir familia + «Iniciar sesión con PhootFlow». Token de 30 días sin conexión | D-135…D-139, D-145 | **Nada**: no hay modalidad `free` ni en `composiciones` ni en `planes`; `resolve` no la conoce | Migración nueva con `modalidad free\|paid` (D-135, sin tocar la 003), la acción con cuenta de `licencias` (L4), el token de 30 días y la paridad en `derechos.py`/`.ts` |
| **PAID** por familia: PHOTOGRAPHY, DESIGN, CREATIVE, COMPLETE | Lo de FREE + los espacios compatibles + los servicios futuros. Qué trae cada una: sin cambios hasta los precios | Comprar en la web (Stripe) | D-136, D-141, D-84 | Catálogo v1 (003), `tienda` comprar y cambiar de plan (008, 16022e9), `pagos` | Los precios y el nombre «PAID» frente a FREE en la interfaz. Con FREE, lo que hoy vende «Events, Studio y Edits» pasa a ser lo que añade PAID (D-139) |
| **3D Design** (sexta familia) | VECTOR + FORMS + SCULPT + RENDER, gratis y completos como los demás módulos (D-193). Se cobran sus espacios | Igual que las demás familias | D-192, D-193 | **Nada**: no existe en el catálogo ni en `derechos.py`. RENDER, FORMS y SCULPT no tienen derecho | Producto y composición en una migración nueva (no la 003) y paridad |
| **FASHION SUITE** | El entorno Fashion | Comprar, cuando se venda | D-84 | PF-FSH en el catálogo con `vendible = false` | Precio y decidir si FREE lo incluye como módulo principal (D-139) |
| **Espacios de pago** (En directo, Joyería, Tattoo, Sports…) | Un espacio sobre una familia PAID compatible; sobre FREE queda latente | Añadido a una suscripción (`subir` sin sustituir) | D-140, D-142; En directo D-211/D-212 (con PF-PHO, incluido en COMPLETE); Joyería D-194/D-201 (con 3D Design, incluido en COMPLETE) | `workspace_compatibles` y `sin_producto_compatible` en `peticion_crear`. Todos los WS con `vendible = false`; WS-LIVE y WS-JEWELRY sin alta | Alta de WS-LIVE y WS-JEWELRY, la regla «latente sobre FREE» en `resolve` (D-140) y quitar un espacio de la suscripción |
| **Prueba de 14 días** | PAID (PF-ALL) sobre el FREE; al acabar vuelve a FREE | Desde el programa, una por cuenta y por PC | D-74, D-143 | 005 `prueba_empezar` (concesiones «prueba») y `tienda prueba` | Que al acabar quede en FREE: hoy, sin FREE, se queda sin nada |
| **Legado** (las claves de hoy) | PF-ALL sin fin, que pasa a ser PAID | Ya la tienen; se vincula a la cuenta | D-77, D-144 | Contratación `legado` (003) y `vincular` (005) | Nada |
| **Equipos** (organización) | Asientos que se asignan a miembros; mínimo 2 | Compra de la organización | D-75; modelo_comercial §7 | **Nada**: la 009 (asientos) no está escrita y necesita la 006 de COLLABORATION | 009, `asiento_asignar` con bloqueo (R-20), compra con cantidad y la pantalla de la organización |
| **Préstamo de puestos** | Un asiento de la empresa prestado a cualquier cuenta, solo para los proyectos enlazados de esa empresa | Lo presta quien administra la organización | D-229, D-230 (modifica la regla «solo miembros») | **Nada** | Va sobre la 009; plazo y devolución, por decidir |
| **Founder** (D-272) | Lo que se le marque: familias, espacios o «todo». Gratis, sin precio, tarjeta ni Stripe, y sin los límites de la gratuita. Indefinido o hasta una fecha | Invitación por correo desde el backoffice; la acepta con su cuenta PhootFlow de ese correo verificado | D-272 | Migración 011 (sin aplicar), acciones `founder_*` de `admin`, `tienda founder`, `founder` en `mis_licencias`, pestaña «Founders» del panel | Correo real (Brevo), la página `/founder` y el bloque «Founder» en Mi cuenta (IDENTITY), y decidir cuántos |

### 1.2 Precios aprobados (D-274) y dónde están (migración 012, sin aplicar)

Un solo sitio para todo lo que cuesta algo: `tarifas` (los números, una versión activa) y `oferta` (qué enseña la
página, con su papel y si está a la venta o «Próximamente»). `licencia.presupuesto(familias, espacios, periodo)` hace
las cuentas en céntimos enteros, IVA incluido, y `tienda` lo expone sin sesión (`precios` trae la tarifa, `presupuesto`
el total). El navegador nunca suma.

- Familia 12,95 €; dos −10 %, tres −30 % (solo sobre las familias; se redondea el total de las familias al céntimo,
  la mitad hacia arriba: tres = 27,20 €, descuento 11,65 €); las cuatro = Completo.
- Espacio 4,95 € cada uno, sin descuento, sobre una familia elegida de `workspace_compatibles`.
- Si lo elegido pasa de 43 €, se cobra Completo (`supera_completo`). Con Completo en «Próximamente», `pasa_de_completo`
  (hoy no se puede llegar: los espacios también lo están).
- Anual = 10 meses. Prueba = `prueba_dias` de la tarifa (30, D-273); `prueba_empezar` ya la lee de ahí.
- A la venta: Photography, Creative y Fashion. «Próximamente»: 3D Design, Completo y todos los espacios.
- Catálogo nuevo (filas añadidas, sin tocar la 003): PF-3D, WS-LIVE, WS-JEWELRY con sus derechos, COMPLETE v2 con
  En directo y Joyería, y los espacios de Design pasan a Creative. DESIGN no sale en la página, pero sigue `vendible`
  para los planes de la 008 hasta la fase 2. Las licencias ya dadas no cambian.

### 1.3 Comprar varias familias, añadir y quitar (D-274 fase 2, migración 013, sin aplicar)

Lo elegido entre las familias es una **cesta**: un producto del catálogo (`PF-PHO-CRV`…) con la unión de los derechos
de sus familias, y un plan por periodo con el total de `presupuesto`. La suscripción lleva **un solo elemento** con el
importe exacto del servidor, así que el descuento nunca lo calcula Stripe. Lo de la 008 sirve tal cual:

- **Comprar**: `tienda comprar {familias, periodo, desistimiento}`. El servidor elige el plan (`cesta_plan`).
- **Añadir una familia**: es pasar a una cesta mayor, que contiene la de antes. Stripe cambia el precio del elemento y
  prorratea, así que se paga **ya** la parte que falta, sin una segunda suscripción.
- **Quitar una familia**: `bajar: true`, **al final del periodo**. Hasta entonces se sigue con todo (`cambio_programado`).
- **Cambiar una por otra**: no se puede de una vez (`de_una_en_una`), para que nunca se paguen dos cestas.
- Una familia sola es su propio producto. Las cuatro juntas son Completo.
- **Precios en Stripe**: los crea el backoffice con `tarifa_preparar` (owner, con motivo). Hace un producto por cesta
  y un precio por periodo con el IVA incluido (`tax_behavior=inclusive`), más su plan. Repetirlo no duplica nada.
  `tarifa` dice cuáles faltan. Sin preparar, comprar da `precio_no_listo`.
- `mis_licencias`: cada contratación lleva `familias`, para enseñar una fila por familia.

### 1.4 Pantallas y contrato de la versión gratuita (D-274 fases 3 y 4)

**Pantallas** (lámina WebPrecios aprobada; web de la cuenta, `../PhootFlow-Mobile/apps/cuenta`, de IDENTITY):
`/precios` (pública: familias, Completo y espacios con «Próximamente», Mensual/Anual, «Tu plan», prueba de 30 días,
«Gratis o de pago» y tres totales de ejemplo; en el móvil, el total y «Comprar» abajo), `/comprar?f=…&p=…` (con
sesión: pasos, «Revisa tu plan», la casilla del desistimiento, y según lo que ya paga «Si ya pagas… y añades…», «Si
quitas…», «Ya lo tienes», «Cambia las familias de una en una» o «Elige el mismo periodo que ya pagas») y
`/licencias` («Tu suscripción · importe · se renueva», una fila por familia con «Activa» o «Se acaba», las
licencias de antes, founder y prueba como siempre, y sin nada de eso **Versión gratuita** con «Gratis», «Prueba
terminada» o «Caducada la de pago»). **El navegador no suma nada**: cada total sale de `presupuesto`. Lo que
necesita la pantalla y no estaba: `licencia.resumen_cuenta` (013) → `mis_licencias` da en cada licencia `pago`
{precio_cent, periodo, renueva, familias, programado} y, arriba, `prueba_hasta` y `pago_terminado`. Lógica sin
pantalla en `src/tienda.ts` (pruebas en `PhootFlow-Mobile/tests/tienda.test.ts`); recorrido con la tienda simulada
en `tests/test_cuenta_e2e.py` `test_tienda` (`tests/fake_cuenta_web.py`: `presupuesto` = la misma cuenta que la 012,
`/__falso/estado` para ver cada caso).

**Contrato de la versión gratuita** (`derechos.uso` = `derechos.ts` `uso`, prueba de paridad en
`tests/test_derechos.py` `UsoGratuita`). El token v2 lleva, además de `derechos`, `uso`:

```
uso = {"v": 1,
       "gratuita": true | false,                 # ningún entorno pagado
       "familias": ["PF-PHO", "PF-CRV", …],      # familias con todos sus entornos pagados (PF-3D aún nunca)
       "entornos": {"events": "completo" | "gratuita", … los 7 de ENVIRONMENTS},
       "limites": {"export_max_px": 2048, "marca": false, "imprenta": false, "espacios": false}}
```

Regla para los módulos (la pondrá otra sesión; aquí **no** se aplica nada): un entorno «completo» va como hoy; uno
«gratuita» **se abre** y, al exportar, sale **sin marca de agua** (D-289: `limites.marca` pasa a false; lo cambia
Collaboration en `derechos.py`/`.ts`) y como mucho a `export_max_px` por el
lado largo, sin salidas de imprenta ni de taller (PDF de imprenta, paños, DXF, EPS, ficha técnica, DTF, láser) y sin
espacios. Sale de los derechos, no del producto: quien paga Creative tiene Graphics, Vector y Flow completos y
Fashion en gratuita. `entitlements.can_enter` ya abre en «gratuita» (Collaboration). Entrar sin clave: con la cuenta,
§1.5 (fase 5).

### 1.5 La gratuita con la cuenta y la prueba una vez por PC (fase 5, D-290; migración 014, sin aplicar)

**Qué cambia para el cliente.** En el programa, la ventana de activación tiene «Entrar con tu cuenta PhootFlow»
(solo si `cuenta.json` tiene servidor: sin él todo sigue como hoy). Sin clave: la primera vez en un PC pide la
prueba de 30 días de todo; si ese PC o esa cuenta ya la hicieron, entra en la **versión gratuita**, que no caduca.
Después, quien pague sigue con la misma cuenta. La clave de siempre sigue valiendo igual.

**Servidor** (`014_gratuita_cuenta.sql`; función `licencias` partida en `index.ts` + `logica.ts`, pruebas en
`tests/licencias_funcion.test.mjs` y `tests/test_licencias_sql.py` `Gratuita014`):
- Camino nuevo `{accion: "cuenta", huella, huella2, nombre, version, prueba}` con `Authorization: Bearer` de la
  cuenta (la función sigue con `verify_jwt = false`: comprueba la sesión con Auth `getUser` y
  `identidad.sesion_valida`; 60 por persona y hora). `licencia.cuenta_licencia` da la licencia de escritorio de la
  cuenta (la crea sin nada, con los PCs de la tarifa) y, con `prueba`, la empieza si se puede. El token lleva
  `via: "cuenta"` y `modo`; la respuesta, `modo`, `motivo` y `prueba` (`empezada`, `prueba_usada`,
  `prueba_usada_equipo`, `ya_tiene_licencia` o null).
- **La gratuita no choca con el límite de PCs ni ocupa un sitio de pago**: sus PCs van en `equipos_gratuitos`,
  aparte de `equipos`, así que nada de lo que cuenta equipos cambia («2 de 2» sigue siendo de pago). Con algo
  pagado, el PC ocupa un sitio como siempre (`licencia.equipo`, por persona); si la licencia ya está en todos sus
  PCs, ese PC entra en la gratuita con `motivo = limite_equipos` (nunca un error). Con la clave, el límite sigue
  siendo el error 409 de siempre.
- **La prueba, una vez por PC** (`prueba_del_equipo`): señal 1 = la huella de hoy (MachineGuid), señal 2 =
  sha256("phootflow-placa|" + UUID de la placa), que el programa no manda si el UUID es de relleno. Está usada si
  coincide la placa (y es fiable) o si coincide Windows y la placa coincide o falta en un lado; Windows igual con
  otra placa = otro PC (clones de empresa). Una placa vista en `placa_repetida` (3) Windows distintos **a la vez**
  (conectados después de que apareciera el más nuevo) y en más de una cuenta deja de ser fiable. Quien formatea
  para volver a probar deja de ver el Windows de antes, así que no la vuelve «no fiable».
- La prueba solo da sus derechos en el PC donde empezó (`prueba_aqui`): otro PC de la cuenta va con lo pagado o en
  gratuita. Así un PC sin prueba no la «gasta» sin que conste.
- Backoffice: `pruebas` (de una cuenta o de un PC) y `prueba_reabrir` («Dar otra prueba a este PC…», permiso nuevo
  `prueba.reabrir`, con motivo): no borra la fila, la marca con quién, cuándo y por qué, y lo apunta en `historial` y
  `admin_auditoria`. La pantalla, cuando se hagan las del backoffice (§8).
- Founder: `tienda {accion: "founder", token, ver: true}` = ver la invitación sin aceptarla (`licencia.founder_consultar`):
  `{estado: "pendiente" | "aceptada", ya, nombres, hasta, caduca, correo: "tuyo" | "otro" | "sin_verificar"}`, sin el
  correo invitado; mismos códigos que aceptar (404 `invitacion_no_valida`, 409 `usada`, 410 `caducada`/`retirada`,
  403 `cuenta_inactiva`) y el mismo límite de 20 por hora (cuenta junto con aceptar). Sin `ver`, acepta como siempre.
- `licencias_config`: `placa_repetida` = 3 y **`huellas_conservar_dias` = PENDIENTE** (null: lo decide David con su
  asesor; mientras sea null `huellas_purgar` no borra nada). Las pruebas de cuentas ya borradas se guardan sin
  ningún dato de la persona; `equipos_gratuitos` (nombre y versión del PC) se borra con la cuenta.
- Orden al encenderlo: aplicar la 014 (tras la 012 y la 013) **antes** de desplegar la `licencias` nueva; el camino de
  la clave funciona igual sin la 014 (la señal 2 y `prueba_aqui` se saltan), el de la cuenta no.

**Programa** (`license.py`, pruebas en `tests/test_licencia_cuenta.py`): `activate_account` (navegador de
`cuenta_phootflow` si no hay sesión; pide la prueba una vez por PC), `refresh` por la cuenta si se entró así,
`fingerprint2` (SMBIOS con `GetSystemFirmwareTable`, sin procesos ni dependencias), `Estado.codigo = "gratuita"`
(ok) y la gratuita sin conexión: un token de la cuenta vencido o con el reloj raro sigue en gratuita (sin nada de
pago); uno de clave vencido sigue siendo «vencida». `visto` crece con el reloj monótono mientras el programa está
abierto: congelar la hora no alarga un token (cae en «reloj» en horas). Las versiones antiguas reciben «actualizar».

**Texto de privacidad (para el asesor, PENDIENTE de su visto bueno y del plazo):**
> Para que la prueba gratuita de 30 días sea una por ordenador, PhootFlow guarda dos códigos del equipo, calculados
> a partir del identificador de Windows y del identificador de la placa base. Son códigos cifrados de un solo
> sentido: no permiten conocer los identificadores originales ni a la persona. Se guardan junto con las fechas de
> inicio y fin de la prueba. Si borras tu cuenta, estos códigos se separan de ella y se conservan sin ningún dato
> tuyo, solo para impedir que el mismo equipo vuelva a empezar la prueba, durante [PLAZO PENDIENTE] desde el fin de
> la prueba; después se borran. El nombre del equipo y su versión de PhootFlow, que se usan para gestionar tus
> equipos, se borran con la cuenta.

Base legal propuesta: interés legítimo en evitar abusos de la prueba. Plazo propuesto: 3 años (lo decide David con
su asesor; se pone en `licencias_config.huellas_conservar_dias` sin migración).

## 2. Recorrido del cliente, pantalla a pantalla

### 2.1 Comprar (persona)

| # | Pantalla | Dónde | Qué pasa |
|---|---|---|---|
| 1 | **Precios** | `phootflow.com/precios` (estática) | Tarjetas PF-PHO, PF-DES, PF-CRV, PF-ALL (PF-FSH y los workspaces no vendibles no salen: `productos.vendible`). Interruptor mensual/anual. Por producto: qué módulos abre (de la composición vigente) y precio con IVA «aprox. en tu país» (el importe final lo da el checkout). Debajo, «Espacios» opcionales compatibles (solo los `vendible`). Botón «Para equipos» → 2.2 |
| 2 | **Elegir** | ídem | Al pulsar «Empezar» se guarda la elección en la URL (`?plan=<id de planes>`) y se va a la cuenta. Nada de pago todavía |
| 3 | **Crear cuenta / Entrar** | `cuenta.phootflow.com` (IDENTITY, D-18/§10 del doc 15) | Correo + contraseña o enlace mágico (ID-03), CAPTCHA (ID-13), verificar el correo. Si ya tiene cuenta, entra. Respuestas que no revelan si el correo existe |
| 4 | **Resumen** | `cuenta.phootflow.com/comprar?plan=…` | Producto, periodo, precio, qué incluye, condiciones (desistimiento, §6.4), casilla «Empiezo a usarlo ya y pierdo el desistimiento» si la ley lo exige. Si ya tiene un producto que este contiene (PF-DES → PF-CRV), se ofrece **como cambio** con prorrateo, no como añadido (`modelo_comercial.md` §4). Workspace sin producto compatible: no se deja comprar |
| 5 | **Pago** | Stripe Checkout (página de Stripe con el nombre y el logo de PhootFlow) | La función `tienda` crea la sesión en el servidor con el `stripe_price` del plan, Stripe Tax y `metadata = {cuenta, licencia, plan, peticion}` (§4.5). El navegador nunca elige importes. Stripe pide la dirección de facturación, el NIF-IVA si es empresa (inversión del sujeto pasivo), la aceptación de las condiciones y la tarjeta (u otros métodos que active David) |
| 6 | **Listo** | `cuenta.phootflow.com/listo` | Espera a que llegue el webhook (consulta cada 2 s su licencia por la función `tienda`, máx. 60 s). Al llegar: «Ya tienes PHOOTFLOW PHOTOGRAPHY», botón **Descargar para Windows**, y cómo entrar. Si tarda: «Estamos confirmando el pago; te avisamos por correo» (el correo sale igualmente) |
| 7 | **Correo de bienvenida** | proveedor de correo (D-17/ID-12) | Enlace de descarga, «entra con tu cuenta», la **clave** (para PCs sin navegador o la app móvil) y la factura (del proveedor) |
| 8 | **Instalar y entrar** | PhootFlow | Primera vez: diálogo de licencia con dos botones: **«Iniciar sesión con PhootFlow»** (recomendado) y «Tengo una clave». El primero abre el navegador (ID-07, §6) y vuelve con el token. La app arranca con sus módulos |

Cada compra de una persona crea (o reutiliza) **su licencia personal**: una por cuenta y producto `escritorio`, con
clave generada como hoy (compatibilidad: la clave sigue sirviendo y la app móvil la usa). Comprar otro producto
añade una contratación a la misma licencia, como ya prevé el modelo (una suscripción con varios elementos).

### 2.1 bis Prueba gratuita (decidida: 14 días, sin tarjeta, una por cuenta y por equipo)

1. En «Precios», botón «Probar 14 días gratis» → crear cuenta (como 2.1) → descargar.
2. En PhootFlow, «Iniciar sesión con PhootFlow» (§6). Si la cuenta no tiene ninguna licencia, el programa ofrece la
   prueba: «Empieza tu prueba de 14 días de PHOOTFLOW COMPLETE». Hecho en L2: la acción `prueba {huella}` de `tienda`
   (con sesión), que devuelve la licencia, su clave y hasta cuándo; en L4, la acción con cuenta de `licencias` la
   ofrecerá sola.
3. Al aceptarla, la función SQL `prueba_empezar(cuenta, huella)`:
   - comprueba, con bloqueo, que **ni la cuenta ni ese equipo** (la huella de `license.py`, la misma que ya registra
     `equipos`) hayan tenido una prueba;
   - crea la licencia personal de la cuenta (con clave, `origen = 'web'`);
   - le da los derechos de la composición vigente de PF-ALL como **concesiones** `hasta = ahora + 14 días`, motivo
     «prueba».
   Sin Stripe ni tarjeta. Así sale una sola prueba aunque se creen cuentas nuevas en el mismo PC, o se use la misma
   cuenta en otro PC.
4. La tabla `pruebas (cuenta_id unique, huella unique, licencia_id, desde, hasta)` va en la 005. La huella se guarda
   igual que en `equipos` (SHA-256 del `MachineGuid`, nunca el dato en claro).
5. Durante la prueba, PhootFlow y «Mi cuenta» dicen cuántos días quedan y llevan a «Precios». Al comprar, la
   contratación se añade a **la misma licencia** y las concesiones de prueba siguen hasta su fecha: no se pierde
   ningún día. Al acabar sin comprar, `resolve` ya no da nada y la app pide comprar; los archivos del usuario no se
   tocan.
6. El backoffice puede alargar una prueba o dar otra (concesión con motivo, auditada).

### 2.2 Comprar para un equipo (organización, `modelo_comercial.md` §7)

1. «Para equipos» → tabla de asientos: productos × cantidad (mínimo §11, n.º 7).
2. Crear cuenta (como 2.1) y **crear la organización** (COLLABORATION, migración 006): nombre, NIF opcional.
   Quien la crea es su propietaria y puede gestionar licencias (`org.licencias.gestionar`).
3. Pago como 2.1 con `metadata.organizacion` y `quantity` = asientos. La licencia de la organización tiene una contratación por producto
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

**Cambiar de plan, hecho en local (23/12/2026, 008 + `tienda`):** con una suscripción viva, «comprar» nunca abre otra.
`peticion_crear` calcula los elementos que cambian:

| Caso | Cuándo | Cómo en Stripe |
|---|---|---|
| Subir de producto (DESIGN → CREATIVE; DESIGN + PHOTOGRAPHY → COMPLETE) | Ya, con prorrateo | El primer elemento que el nuevo contiene cambia de precio y los demás se quitan (`always_invoice` + `pending_if_incomplete`: si el cobro falla, no cambia nada) |
| Otro producto que no contiene a ninguno | Ya, con prorrateo | Se añade un elemento. Tiene que ser del mismo periodo (`periodo_distinto`) |
| Mensual → anual | Ya | Todos los elementos pasan a su plan anual (Stripe no mezcla periodos; si falta alguno, `cambio_no_posible`) |
| Bajar de producto o anual → mensual | Al final del periodo | *Subscription schedule*: fase actual hasta `current_period_end`, fase nueva y se suelta. Solo con `bajar: true` («Cambiar de plan»); desde Precios es `ya_incluido` |

Sin hueco de derechos: el aviso que trae el elemento nuevo termina la contratación vieja y empieza la nueva en la misma
transacción. Doble clic: la misma petición abierta y su id como clave de idempotencia en Stripe. Si Stripe falla, la
petición se cierra (`caducada`) y el siguiente clic pide otra. «Mi cuenta» recibe `cambio_programado`. Quitar un espacio
y cancelar una bajada programada, todavía no.
| **Facturas y tarjeta** | Descargar facturas, cambiar método de pago, datos fiscales | **Portal del cliente del proveedor** (enlace firmado que genera `tienda`) |
| **Cancelar** | Al final del periodo (por defecto) | `tienda` → proveedor; el webhook pone `cancelar_al_final` |
| **Equipos** (dentro de «Mis dispositivos» de IDENTITY) | No hay lista propia: en cada fila de «Mis dispositivos» se dice si ese PC ocupa un equipo y de qué licencia, con el botón **«Liberar el equipo de la licencia»**; un equipo sin dispositivo (PC antiguo, solo clave) sale en la misma lista como «Equipo sin cuenta» | Botón y texto = `tienda` (`liberar`, límite §11 n.º 9); la fila, «Cerrar sesión ahí» y el armazón de la web = IDENTITY (acordado con IDENTITY, `identity_recorrido.md` §4) |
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
abajo la cumplen, salvo Stripe Tax Complete. **Decisión: Stripe como vendedor (§4.4).** Las comparaciones de §4.1–4.3
se conservan como referencia.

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

### 4.4 Decisión de David: **Stripe como vendedor** (17/12/2026)

David eligió **Stripe normal**: «Mantener Stripe», y a la pregunta de si Stripe como vendedor o Stripe Managed
Payments contestó «Stripe normal».

- **David es el vendedor.**
- **Stripe Tax** calcula y cobra el IVA.
- **El asesor de David** lleva el alta en la OSS y el modelo 369, el IAE y VERI\*FACTU. Revisa también los textos
  legales y el contrato de encargado del tratamiento antes de la primera venta real (§11, n.º 3).
- **Paddle** y **Stripe Managed Payments** quedan como alternativas detrás del adaptador (§4.6).

Cada venta de 19 € deja unos 0,6 € más que con un MoR (§4.3). A cambio, el trabajo fiscal es de David y su asesor.

### 4.5 Cómo se usa Stripe

| Pieza de Stripe | Para qué | Detalle |
|---|---|---|
| **Products y Prices** | Catálogo | Un Product por fila vendible de `productos` (`stripe_product`, ya en la 003) y un Price recurrente por fila de `planes` (`stripe_price`, ya en la 003), mensual o anual, en EUR e **IVA incluido** (`tax_behavior = inclusive`, como se muestra en la web). El código fiscal de cada Product es el de software descargable de Stripe Tax: `txcd_10202000` o el que diga el asesor. Los Prices se crean en Stripe y la administración solo pega el id; la función lo comprueba antes de guardarlo (§8.1). Un precio nunca se edita: se crea otro (regla actual de Planes) |
| **Customer** | Titular | Uno por cuenta o por organización (`clientes_pago`). Lo crea `tienda` la primera vez, con `metadata = {cuenta | organizacion}` |
| **Checkout** (`mode = subscription`) | Primera compra | Lo crea `tienda` en el servidor con:<br>• `customer`<br>• `line_items` = el `stripe_price` del plan (× `quantity` asientos en las organizaciones)<br>• `automatic_tax[enabled] = true`<br>• `tax_id_collection[enabled] = true` (empresas de la UE con NIF-IVA: inversión del sujeto pasivo)<br>• `billing_address_collection = required`<br>• `consent_collection[terms_of_service] = required` y `custom_text` con el aviso de desistimiento (§6.4)<br>• `client_reference_id` = id de `peticiones_checkout`<br>• `subscription_data.metadata = {licencia, cuenta | organizacion, plan, peticion}`<br>• `success_url` = «Listo» y `cancel_url` = «Precios».<br>El navegador solo recibe la URL de la sesión |
| **Billing** (Subscriptions) | Suscripción | **Una suscripción por titular**, con un *subscription item* por producto o espacio (`ref_proveedor` = `si_…`, como ya prevé la 003). Asientos = `quantity` del item. Añadir un producto o un espacio, subir de PF-DES a PF-CRV o cambiar asientos lo hace `tienda` por la API (`subscriptions.update` con prorrateo `create_prorations`), **nunca el portal**, para aplicar las reglas (no cobrar dos veces lo contenido, workspaces con producto compatible, no bajar de los asientos asignados, mínimo 2) |
| **Customer Portal** | Autoservicio | Configuración propia:<br>• Sí: cambiar el método de pago, ver y descargar facturas, actualizar los datos fiscales y el NIF, y **cancelar al final del periodo**.<br>• No: cambiar de plan ni de cantidad. Eso se hace en «Mi cuenta», por `tienda`.<br>`tienda` crea la sesión del portal (`billing_portal.sessions`) con `return_url` a «Mi cuenta» |
| **Stripe Tax** | IVA | Registros en Stripe Tax: España y **OSS de la Unión** (los da de alta David con su asesor; Stripe solo calcula). Por debajo de 10.000 € al año en ventas a consumidores de otros países de la UE, el asesor decide si se aplica el IVA español o el del destino (AEAT). Fuera de la UE, Stripe Tax avisa al acercarse a un umbral (EE. UU., Reino Unido…) y el asesor decide |
| **Facturas** | Factura al cliente | Stripe emite la factura de cada cobro (Billing). **Si vale como factura española y para VERI\*FACTU no está verificado**: lo decide el asesor antes de la primera venta. Si no vale, el webhook `invoice.paid` alimenta el programa de facturación VERI\*FACTU que use el asesor (plazo de adaptación: 06/10/2028; factura electrónica B2B: 06/10/2028). El diseño guarda en `facturas` lo necesario (número de Stripe, importe, impuesto, país, NIF del cliente) para cualquiera de los dos caminos |
| **Smart Retries y correos de Stripe** | Impago | Reintentos de cobro durante **14 días** (la gracia decidida, §11 n.º 5). Al acabar sin cobrar, la suscripción pasa a `canceled` y el webhook la termina. Correos de Stripe de pago fallido y de tarjeta caducada activados |
| **Radar** | Fraude | El estándar incluido |
| **Webhooks** | §5 | Un endpoint (la función `pagos`) con el secreto `whsec_…` en los secretos de Supabase. Eventos suscritos en §4.7 |
| **Modo de pruebas** | L2–L4 | Claves `sk_test_…` y `whsec_…` de pruebas **solo** en el proyecto `phootflow-pruebas`. Tarjetas de prueba, *test clocks* para simular renovaciones, impagos de 14 días y fin de periodo sin esperar, y `stripe trigger` / `stripe listen` en local |

Claves y secretos: `STRIPE_SECRET_KEY` (*restricted key* con solo los permisos que usan `tienda`, `pagos` y `admin`)
y `STRIPE_WEBHOOK_SECRET`. Van en los secretos de las funciones de Supabase, nunca en el repo ni en las webs. Los
crea y los pega David.

Comisiones por venta (§4.2, 17/12/2026): tarjeta EEE 1,5 % + 0,25 € (premium 2,8 %), internacional 3,15 % + 0,25 €
(+2 % si hay conversión), Billing 0,7 %, Tax Basic 0,5 %. Sin cuota mensual. **No** se contrata Tax Complete
(80 €/mes): las declaraciones las hace el asesor.

### 4.6 El adaptador

`pagos`, `tienda` y `admin` no llaman a Stripe directamente, sino a `proveedor.ts`, una interfaz con estas
operaciones:

- `crearCheckout`
- `verificarFirma`
- `leerSuscripcion` (devuelve el estado **normalizado** de §5.2)
- `cambiarSuscripcion`
- `enlacePortal`
- `reembolsar`
- `eventosDesde`, para `reconciliar`

La primera implementación es `proveedor_stripe.ts`. Paddle o Managed Payments serían otro archivo, más una
migración que añada sus columnas y su valor de `origen`: no cambian las tablas de contrataciones ni `resolve`.

### 4.7 Eventos de Stripe que escucha `pagos`

| Evento | Qué hace |
|---|---|
| `checkout.session.completed` | Casa la sesión con `peticiones_checkout` (`client_reference_id`), guarda el Customer y la suscripción y aplica la suscripción (pidiéndola a la API) |
| `customer.subscription.created` / `updated` / `deleted` | Pide la suscripción y la aplica (§5.2): items, `quantity`, estado, `current_period_end`, `cancel_at_period_end` |
| `invoice.paid` | Registra la factura (`facturas`) y vuelve a aplicar la suscripción (renovación) |
| `invoice.payment_failed` | Registra el intento. La suscripción pasa a `past_due` y su `updated` la deja `impagada` con la gracia |
| `charge.refunded` | Registra la devolución. Si es total, termina las contrataciones de esa factura (§11 n.º 6) y cancela la suscripción si sigue viva |
| `charge.dispute.created` / `charge.dispute.closed` | Disputa: `suspendida` con motivo; al cerrarse ganada, vuelve. Aviso en el backoffice |
| `customer.updated`, `customer.tax_id.*` | Guarda los datos fiscales que necesita la factura (§4.5) |

Firma: cabecera `Stripe-Signature` (`t=`, `v1=` = HMAC-SHA256 de `t.cuerpo` con `whsec_…`), comparación en tiempo
constante y tolerancia de 5 min. Stripe reintenta hasta 3 días (`docs.stripe.com/webhooks`).

`reconciliar` (diario, §7.1) pide a Stripe los eventos de las últimas 72 h (`events.list` con `created[gte]`; Stripe
los guarda 30 días) y las suscripciones con cambios. Cada una se aplica con la misma función SQL: lo que ya estaba
aplicado no cambia nada.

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
8. **A quién pertenece:** lo dicen el `metadata` de la suscripción y el `client_reference_id` que puso `tienda` al
   crear el Checkout (cuenta, licencia u organización, plan, petición). El webhook no confía en el correo del
   checkout para encontrar al cliente. Un pago sin esos datos válidos queda como «huérfano» en el backoffice (no se
   pierde ni da nada).

### 5.2 Mapeo de estados

| Estado de la suscripción en el proveedor (Stripe) | Contratación | Notas |
|---|---|---|
| `active` (o `trialing`, si un día se usan pruebas de Stripe) | `activa`, `fin_periodo` = `current_period_end` | Renovación = solo avanza `fin_periodo` |
| `cancel_at_period_end = true` | `activa`, `cancelar_al_final = true` | «Cancelar» en Mi cuenta o en el portal |
| `past_due` (cobro fallido; Smart Retries reintenta) | `impagada`, `gracia_hasta` = primer fallo + **14 días** (§11, n.º 5) | `resolve` ya la respeta |
| `unpaid` | `impagada` sin alargar la gracia | No debería darse: al acabar los reintentos se cancela |
| `paused` | `suspendida` | No se ofrece pausar |
| `incomplete` / `incomplete_expired` | nada / `terminada` | Primer cobro sin completar (3-D Secure abandonado): no da derechos |
| `canceled` | `terminada`, `fin_periodo` = `ended_at` | Al final del periodo, no antes |
| elemento quitado de la suscripción | `terminada` esa contratación | Las demás siguen |
| elemento añadido | contratación nueva, `origen` = proveedor, `ref_proveedor` = id del elemento | Con la composición vigente del producto |
| cambio de plan del mismo producto (mensual→anual) | misma contratación, nuevo `plan_id` | Sin cortar derechos |
| subida PF-DES → PF-CRV | PF-DES `terminada` y PF-CRV nueva en la misma transacción | Sin hueco de derechos |
| `quantity` cambia | `cantidad` = `quantity` | Si queda por debajo de las asignaciones vivas: no se quita a nadie automáticamente; aviso al administrador y al backoffice |
| reembolso total (`charge.refunded` por el total) | `terminada` ya, motivo «reembolso» (§11, n.º 6) | Lo inicia el backoffice; la cortesía, si se quiere, es una concesión manual con motivo |
| reembolso parcial | nada | Solo se registra la factura |
| contracargo (disputa) | `suspendida` con motivo «disputa»; si se gana, vuelve a `activa` | Aviso en el backoffice |

`resolve` no cambia: impago con gracia, suspendida, terminada y el vencimiento más lejano ya están (§3.3 del modelo).

### 5.3 Migraciones nuevas (numeración de ID-14)

Todas idempotentes, con su `_down.sql`, sin tocar la 003, aplicadas solo con el sí de David y en este orden:

| N.º | Dueño | Contenido |
|---|---|---|
| 004 | IDENTITY | `perfiles`, `dispositivos`, … (ya diseñada en `15_IDENTITY_DATA_MODEL.md`) |
| **005_licencia_cuenta** | LICENSING | `licencias.cuenta_id uuid null references auth.users on delete set null` + índice; función SQL `licencia_vincular(clave, cuenta)` (solo si `cuenta_id is null`, historial); `licencia_equipo(licencia, huella, nombre, version, usuario)` con bloqueo (R-23); `equipos.usuario_id uuid null` y `equipos.dispositivo_id uuid null references dispositivos on delete set null` (el enlace con «Mis dispositivos» vive en `equipos`, no en la 004); límites con `identidad.limite` de la 004 (R-24); `pruebas` y `prueba_empezar` (§2.1 bis); límite de liberaciones de equipo (3 cada 30 días, contadas en `historial`) |
| 006 | COLLABORATION | organizaciones, miembros, invitaciones |
| 007 | COLLABORATION | colaboración |
| **008_pagos** | LICENSING | ver abajo |
| **009_asientos** | LICENSING | `licencias.organizacion_id` + `check` de un solo titular, `contrataciones.cantidad`, `asignaciones`, función `asiento_asignar` con bloqueo (R-20). Necesita la 006 |
| **010_admin** | común (backoffice) | `admin_roles`, `admin_auditoria` (§8). La escribe quien llegue antes (esta sesión o «Registro de errores») |
| **014_gratuita_cuenta** | LICENSING | la gratuita con la cuenta, sin clave ni sitio de pago; prueba una vez por PC con dos señales; reabrir desde el backoffice (§1.5). Sin aplicar |
| **015_sin_precios** | LICENSING | encender sin cobrar (26/12/2026, «Sin precios aún»): la tarifa provisional de la 012 deja de estar publicada y toda la oferta pasa a «Próximamente»; la prueba sigue con 30 días y 2 PC. Para vender: tarifa nueva con los precios definitivos y `oferta` a «venta» |
| **016_publicar_tarifa** | LICENSING | abrir la venta con los precios confirmados (D-465: 12,95 € familia, 4,95 € espacio, 43 € la suite; lo demás de D-273/D-274): vuelve a publicar la tarifa 1 solo si tiene esos importes (si no, `tarifa_distinta` y no publica nada) y pone Photography, Creative y Fashion a «venta». 3D Design, Completo y los espacios siguen «Próximamente». **Preparada, no aplicada**: el día de abrir la venta o para la compra de prueba, con el sí de David, y después «Preparar los precios de la tarifa» |
| **017_plazos_conservacion** | LICENSING (borra también en `eventos_seguridad` de IDENTITY) | plazos de la política de privacidad aprobados por David (26/12/2026): huellas de la prueba 1095 días tras su fin, con la cuenta viva o no («separados de tu cuenta», sin excepciones; pasado ese plazo se podría volver a probar) y avisos de seguridad 12 meses, también los seudonimizados. `licencia.purgar_plazos()` cada día a las 03:41 UTC con pg_cron (`phootflow-purgar-plazos`, sin red ni secretos). **Preparada, no aplicada**: se enseña antes |
| **018_licencia_personal_pcs** | LICENSING | la licencia personal que crean comprar y aceptar founder (`licencia_personal`, 008) nace con los PC de la tarifa (2, D-274; sin tarifa publicada, 2), como la de la prueba y la de la cuenta (014). Las de antes no cambian. **Aplicada en el real el 26/12/2026** (sí de David) |
| **019_modulos_3d** | LICENSING | FORMS, SCULPT y RENDER en el catálogo (D-281): los tres derechos activos, «todo» los da, PF-3D (sin venderse) en una versión nueva con ellos, y las concesiones de los founders «todo» / PF-3D ya aceptados se rehacen. La prueba y PF-ALL no cambian. Con ella, `license.covers` deja pasar a la cuenta a quien tenía una clave v1. **Aplicada en el real (26/12/2026, con el sí de David)** |
| **021_founder_modulos_pcs** | LICENSING | Founders con módulos sueltos (opción `env:<módulo>`, se combina con productos) y nº de ordenadores (`founder_invitaciones.equipos` 1..10, `licencia.founder_equipos`; al aceptar o al cambiarlo, `max_equipos` de su licencia; bajar no echa a nadie). Firmas de invitar/cambiar iguales. La vuelta atrás se para si hay invitaciones vivas con módulos. **Preparada, no aplicada** |
| **022_turnos_gratuitos** | LICENSING | Turnos del entorno gratuito (D-484…D-488): `entornos_gratuitos` (los que se pueden elegir; uno nuevo = una fila), `turnos_gratuitos` por cuenta **y** huellas del PC, `licencias_config.turno_dias` = 30. `licencia.turno_estado`/`turno_elegir` (hora del servidor; misma regla que `turnos.py`, casos comunes en `tests/data/turnos_casos.json`) y `turno_devolver` con motivo para el backoffice. Solo `service_role`. La función `licencias` aún no la llama. La vuelta atrás se para si hay turnos. **Preparada, no aplicada** |
| **023_dos_pasos** | IDENTITY | Verificación en dos pasos para todos (D-491). `dos_pasos_config` con el interruptor `modo` (apagado · con_factor —por defecto: solo a quien ya tiene factor— · todos), `obligatorio_desde`, `aviso_dias` 30, `retirada_dias` 3 y `consentimiento_min` 10. `identidad.segundo_paso(uid, sesión)` = ok · codigo · poner_movil · activar: lo llaman `cuenta`, `tienda` y `licencias` tras `sesion_valida` (403 `segundo_factor`; sin la 023, todo como antes). Lo abierto antes del primer factor sigue valiendo (`primer_factor`); «Permitir» va por `cuenta` (`consentir`, exige aal2) y la sesión del programa que nace en los 10 min siguientes lo hereda (no depende de que Supabase pase el aal al token OAuth). 10 códigos de recuperación solo como huella HMAC, un uso, límite de intentos y registro; usar uno quita los factores y obliga a poner móvil en esa misma sesión. Retirada sin móvil ni códigos a los 3 días, desde el mismo navegador, con avisos por correo (Brevo) y enlace para pararla (guardado como huella); se para sola si entras con el código. Un código de recuperación nunca da aal2: el backoffice sigue pidiendo TOTP de menos de una hora. La vuelta atrás se para con códigos sin usar, retiradas o recuperaciones. Trozo C (el código dentro del programa, sin la 023 de por medio): con la contraseña bien y un móvil puesto, `entrar` de `cuenta` da un **vale** cifrado (AES-GCM, clave sacada de `CUENTA_SECRETO`, 5 min) con la sesión sin código dentro, nunca la sesión; `entrar_codigo` {vale, código} la sube con `/factors/<id>/challenge` + `/verify` (5 intentos por cuenta en 5 min; un vale caducado cierra la sesión sin código). En el programa: `cuenta_phootflow.CodeNeeded`/`sign_in_code`/`two_step_state`/`two_step_notice` y la pantalla `cuenta_codigo_ui` (`attach(LoginForm)`; aviso para activarlo en Ajustes › Cuenta). Sin desplegar `cuenta`, el programa sigue mandando al navegador. **Preparada, no aplicada** |
| **024_backoffice_usuarios** | LICENSING | Backoffice ampliado, pieza 1 (D-492): Usuarios e Historial. `admin_usuarios` = la lista entera (sin escribir) con filtros todos · gratuitos · de pago · impago · founders · bloqueados y cuántas hay en cada uno, búsqueda por nombre, correo o clave, por páginas; `admin_usuario` = la ficha de `admin_cliente` sin claves + nombre, estado y motivo, dónde ha entrado con versión, founder, si tiene dos pasos y el turno gratuito (solo si está la 022); `admin_cerrar_sesiones`; `admin_bloquear`/`admin_desbloquear` sobre `identidad.suspender` (no a quien tiene rol, motivo obligatorio); `admin_historial` = quién ha hecho qué, con su correo, por cuenta (también sus ordenadores, facturas y licencias), por quién o por acción. Permisos nuevos: `sesiones.cerrar` (dueño y soporte) y `cuentas.bloquear` (solo el dueño), los dos con motivo. Solo `service_role`. Bloquear corta la cuenta (web, móvil y programa con cuenta); una licencia por clave sin cuenta sigue. **Preparada, no aplicada** |
| **025_backoffice_pagos** | LICENSING | Backoffice ampliado, pieza 2 (D-492): Pagos. `admin_pagos` = una fila por suscripción con su estado en palabras (devuelto > impago > cancelado > al día), último cobro, lo devuelto y la gracia; filtros y recuentos, más «se van» (cancelan al final y aún funcionan); `admin_pago` = la ficha con facturas (sin el `ch_…`), devoluciones y contrataciones; `admin_mas_dias` = «Dar más días» a un impago (1…30, alarga `gracia_hasta` de sus contrataciones de Stripe impagadas, con `historial`; el siguiente aviso de Stripe la conserva). La función `admin`: `pagos`, `pago` (con «Abrir en Stripe»: el panel de prueba salvo con una clave `sk_live_`) y `mas_dias`, permiso nuevo `pagos.gracia` (dueño y finanzas, con motivo). Devolver ya estaba (`pagos.devolver`). La función `pagos` sigue **sin subir**: sin ella no llegan los avisos y la lista está vacía. **Preparada, no aplicada** |
| **026_backoffice_inicio** | LICENSING | Backoffice ampliado, pieza 3 (D-492): Inicio. `admin_inicio` (solo lee) = impagos y el primero que deja de funcionar, disputas abiertas, avisos de Stripe atascados (con error o más de una hora sin procesar), cuántos avisos han llegado (`avisos_stripe`: con 0, la función `pagos` aún no recibe nada y la pantalla lo dice en lugar de un cero), cuentas que se borran solas y cuándo, invitaciones founder que caducan en 7 días y «así va» (cuentas, de pago, nuevas en 7 días, al día, impago, se van). La función `admin`: `inicio` con el permiso nuevo `inicio.ver` (los tres papeles); cada parte sale según `pagos.ver`, `clientes.ver` y `founder.ver`, y dice si Stripe y el correo están puestos sin llamarlos. Necesita la 025. **Preparada, no aplicada** |
| **027_dos_pasos_ayuda** | IDENTITY / LICENSING | Dos pasos, trozo D (D-491): ayudar desde el backoffice a quien perdió el móvil y los códigos. La retirada por su cuenta ya existe (023, 3 días); aquí solo se puede **acortar la espera** (24–72 h), y hacen falta **dos personas distintas**: una propone (`dos_pasos.ayudar`: dueño y soporte) con el motivo y cómo comprobó quién es (`comprobado`: factura, correo, videollamada, documento, otro); otra aprueba (`dos_pasos.aprobar`: solo el dueño) en 48 h o caduca (`misma_persona` si es quien la propuso). Al aprobar se para la retirada que hubiera y empieza otra sin sesión fija (`identidad.retiradas.sesion` vacía, `ayuda`), y a la persona le llega un correo con el enlace para pararla (huella SHA-256 del token; `cuenta` la reconoce además de la HMAC) y los recordatorios de siempre: aprobado no quita nada en el acto. Sin correo, no hay retirada (`admin_ayuda_anular`). No vale con quien tiene un rol del backoffice. Acciones `dos_pasos`, `ayudas`, `ayuda_proponer`, `ayuda_aprobar`, `ayuda_rechazar`; todo a `admin_auditoria`. En la web: bloque «Verificación en dos pasos» de la ficha (`apps/admin/src/dos_pasos.tsx`). Necesita la 023 y la 024. Vuelta atrás con la `_down` (se niega con una retirada ayudada en marcha). **Preparada, no aplicada** |

`008_pagos.sql`:

- Con Stripe **no hace falta tocar el catálogo**: la 003 ya tiene `productos.stripe_product`, `planes.stripe_price`,
  `contrataciones.origen = 'stripe'` y `ref_proveedor` (si_…). Solo `licencias.origen` necesita admitir `'stripe'`
  (hoy: `manual`, `google_play`, `app_store`, `web`): se usa `'web'`, que ya existe, para las licencias creadas al
  comprar. Si un día se cambia de proveedor, su migración añade sus columnas y su `origen`, **sin editar la 003**.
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
- `facturas` lleva además `pais`, `nif_cliente` y `numero` (el de Stripe) para que el asesor pueda volcarlas a su
  programa VERI\*FACTU si las de Stripe no le valen (§4.5).
- Funciones SQL `pago_aplicar_suscripcion(jsonb)`, `pago_registrar_factura(jsonb)`, `pago_evento_marcar(id, error)`.

`derechos.py`/`derechos.ts`: `contrataciones_de_persona` (§7.3 del modelo) con pruebas de paridad, como hoy. Las
pruebas del webhook: un falso proveedor que firma eventos, repetidos y desordenados, sobre Postgres local (o el
falso PostgREST de `tests/test_admin_comercial.py`).

### 5.4 Correcciones del estudio de escala (R-20…R-25, `docs/PHOOTFLOW_ESCALA.md` §5)

| # | Qué decía el estudio | Cómo queda aquí |
|---|---|---|
| R-20 | Asignar un asiento comprobando y luego insertando deja pasar dos a la vez | Función SQL `asiento_asignar(contratacion, usuario, por, motivo)` en la 009: `select … for update` de la contratación, cuenta las asignaciones vivas e inserta **en la misma transacción**; si no queda, `sin_asientos`. Igual para bajar `quantity` (§5.2): la misma función bloquea antes de comprobar. Ni `tienda` ni `admin` insertan asignaciones directamente |
| R-21 | Cuotas de almacenamiento | **No aplica**: regla 0 (PhootFlow no aloja archivos de clientes); LICENSING no tiene cuotas de bytes |
| R-22 | El webhook puede llegar repetido y desordenado | `pagos_eventos (id primary key)` con el id del evento del proveedor (`evt_…` de Stripe; tabla genérica, no `stripe_eventos`, por el adaptador); el estado se **pide al proveedor** y se aplica solo si su `updated_at`/`occurred_at` es posterior a `suscripciones.actualizada_proveedor`, nunca por orden de llegada (§5.1, puntos 2–3). Más `reconciliar` diario (punto 7) |
| R-23 | Alta de equipo en llamadas separadas: dos PCs a la vez pasan `max_equipos` | Función SQL `licencia_equipo(licencia, huella, nombre, version, usuario)` en la 005: bloquea la licencia (o, con cuenta, la persona), cuenta e inserta o actualiza en una transacción; `licencias` la llama por `rpc` en los dos caminos (clave y cuenta). «Liberar» (web, backoffice) usa el mismo bloqueo |
| R-24 | Sin límite de peticiones: se pueden probar claves sin freno | **Hecho distinto (L2):** sin tabla propia, con `identidad.limite(clave, segundos, máximo)` y `public.limites` de la 004; `tienda` limita por persona y acción (HMAC de la cuenta con `TIENDA_SECRETO`), y el límite por IP de la acción con clave de `licencias` llega con L4. Lo pensado antes: tabla `limites_peticion (clave_hmac, ventana, n)` en la 005: HMAC-SHA256 de la IP con un secreto de la función (nunca la IP en claro), ventana de 1 h; más de 20 claves que no existen desde la misma IP → 429 `demasiadas` durante la ventana. Se aplica a la acción con clave, a `vincular` y a la consulta de la pantalla «Listo» de `tienda`. Respuesta igual para «no existe» y «limitado» tras el corte. Las filas viejas las borra la misma función (sin tareas aparte) |
| R-25 | La clave de firma vive en `ajustes` y se crea en la primera petición | Escrito en §3 y §7.2: LICENSING e IDENTITY **solo en el proyecto central**; ninguna celda tiene `ajustes` ni firma. **La tabla `ajustes` no se toca**: ninguna migración de este documento la lee, la cambia ni la copia; la copia de seguridad de la clave la guarda David a mano (ES-22, §7.1) |

Y una más del mismo estudio: el 409 `limite_equipos` de hoy devuelve los **nombres de los otros PCs** a quien
presenta la clave. Con la web, ese detalle va a «Mis dispositivos» (con sesión) y el 409 solo dice cuántos hay.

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
por `licencia_equipo` con bloqueo (R-23). Liberar el equipo («Mis dispositivos» en la web) y «Cerrar sesión en este
equipo» en la app lo liberan.

Enlace con los dispositivos de IDENTITY (acordado con IDENTITY, `identity_recorrido.md` §4): **una sola lista** en la
web. El enlace es `equipos.dispositivo_id` (en la 005), no `dispositivos.equipo_id`: un mismo PC puede ocupar equipo
en dos licencias (la suya y la de su organización, o una antigua sin cuenta), y así la 004 no cambia. Lo rellena
`licencia_equipo` cuando el token se pide con cuenta: el programa manda su `dispositivo_id` (el de `register_device`,
ID-08) y la función comprueba que ese dispositivo es de la persona del JWT y no está revocado antes de escribirlo; si
no lo es, el equipo se da igual pero sin enlace. Revocar el dispositivo (la 004 solo cambia su `estado` y su `sesion_id`)
**no** toca `dispositivo_id`: la fila del PC revocado sigue en «Mis dispositivos» con su equipo, para poder liberarlo
(PC robado). Solo borrar la fila (baja del usuario) lo deja en nulo. Ninguna de las dos cosas libera el equipo
(liberar cuenta para el límite y lo decide la persona). Dos huellas distintas del mismo PC (la de la
licencia y la del dispositivo, ID-08) no se comparan nunca: el enlace es solo este campo.

Contrato con la web de IDENTITY (la usa ya con datos simulados en `PhootFlow-Mobile/apps/cuenta`; un cambio aquí se le
avisa a IDENTITY):
- `tienda` `mis_equipos` (con sesión) → `[{equipo_id, licencia, producto, dispositivo_id | null, nombre, version,
  ultimo_uso}]`: los equipos de las licencias vigentes de la persona (las suyas y, con asiento, las de su
  organización). `dispositivo_id` nulo = «Equipo sin cuenta».
- `tienda` `liberar` `{equipo_id}` → `{ok, quedan, proxima}` (liberaciones que quedan en 30 días y cuándo vuelve la
  siguiente) o error `limite` con `proxima` (sin `proxima` = soporte). Solo los equipos de la persona (si no, 404
  `no_encontrado`, sin decir de quién es); el de una licencia de organización, solo su administrador (si no, 403
  `solo_administrador`).
- «Revocado» en la 004 = `estado = 'revocado'` y `sesion_id` nulo (la fila no se borra): `licencia_equipo` no enlaza
  un dispositivo en ese estado; uno ya enlazado conserva el enlace.

### 6.3 Clave y cuenta a la vez

- Una persona que entró con cuenta no necesita la clave; la clave de su licencia **sigue valiendo** (para la PWA o un
  PC sin navegador) y cuenta en los mismos equipos.
- Pasar de clave a cuenta en un PC: «Iniciar sesión» sustituye el token; si la clave no está en la cuenta, la app
  ofrece «Añadir esta licencia a tu cuenta» (`vincular`).

### 6.4 Legal del cliente (desistimiento de contenido digital)

Un consumidor de la UE tiene 14 días de desistimiento, que se pierde si empieza a usar un contenido digital con su
consentimiento expreso y reconocimiento. Con Stripe como vendedor **esto es de David**:
- en la pantalla 4 de §2.1, casilla obligatoria «Quiero empezar a usar PhootFlow ya y sé que pierdo el derecho de
  desistimiento», guardada en `peticiones_checkout` con fecha;
- en Checkout, `consent_collection[terms_of_service] = required` y `custom_text` con el mismo aviso;
- el texto, las condiciones, la política de privacidad y la de reembolsos los revisa el asesor antes de la primera
  venta real (§11, n.º 3), y se publican en `phootflow.com`.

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
- **Pagos**: Stripe, que cobra por venta y no tiene cuota mensual (§4.5; sin Tax Complete).
- **Backoffice**: la web estática `admin.phootflow.com` (§8), también gratis: Supabase Auth con TOTP y la función
  `admin`. **Mientras no exista** (hasta L3), sigue la ventana local `admin_licencias_gui.py` tal como está. No
  hace falta adelantar la web: con pocos clientes, la ventana basta para dar cortesías y liberar equipos, y los
  reembolsos se pueden hacer en el panel de Stripe (el webhook los aplica igual).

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
   - Stripe reintenta durante un máximo de 3 días.
   - Para lo que se pierda, `pagos` tiene la acción **`reconciliar`**, que pide a Stripe los eventos y las suscripciones cambiadas
     en los últimos N días y aplica su estado con la misma función SQL (§5.1, punto 3). La lanza el mismo flujo
     programado de GitHub una vez al día, con un secreto propio. Así nunca se pierde un pago, aunque falle un
     webhook.
2. **Sin copias de seguridad en Free.**
   - Las suscripciones se pueden rehacer desde Stripe con `reconciliar`.
   - Las licencias, los equipos y las cortesías no: **copia diaria cifrada** (aprobada, §11 n.º 14). Es la
     «exportación periódica de las tablas de licencias» de ES-22. Cómo:
     - **Dónde corre:** un repositorio **privado aparte**, `phootflow-copias`, que crea David. Nunca en
       `phootflow-desktop` ni en otro repo público: ni el flujo con sus secretos ni las copias tocan un repo público.
       En él va también el flujo diario de `reconciliar`.
     - **Qué hace:** cada día, `pg_dump` del esquema `public` de las tablas de LICENSING (licencias, equipos,
       contrataciones, concesiones, historial, planes, catálogo, pagos), y de `errores` si esa sesión lo pide.
       **Excluye siempre la tabla `ajustes`** (`--exclude-table=public.ajustes`): la clave de firma tiene su propia
       copia, guardada a mano por David (abajo).
     - **Cifrado:** con `age` a la clave pública de David. La clave privada solo está en su gestor de contraseñas,
       nunca en GitHub. Sin ella, la copia no se puede leer.
     - **A dónde va:** el archivo cifrado sube a una carpeta privada del Drive de David con `rclone` (token en un
       secreto del repo privado). Se guardan los últimos 30 días y uno por mes durante un año. Como segunda copia,
       artefacto del flujo con retención de 7 días.
     - **Secretos** (los pone David en el repo privado): `SUPABASE_DB_URL` (cadena de conexión con la contraseña
       de la base), `RCLONE_CONF` (Drive), `AGE_RECIPIENT` (clave pública, no secreta) y
       `RECONCILIAR_TOKEN` (para llamar a `pagos`).
     - **Prueba de restauración:** una vez al mes, a mano, sobre `phootflow-pruebas`, con el procedimiento escrito
       en `LICENCIAS.md`.
     - **Coste:** 0 €. Unos 2 min al día de GitHub Actions en un repo privado, dentro del cupo gratuito.
     - **Al pasar a Supabase Pro** (ES-22) se puede dejar como segunda copia, porque Pro hace sus propias copias de
       7 días.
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
| Pagos | Si un día el trabajo fiscal pesa más que los ≈ 3 puntos de un MoR (OSS en muchos países, sales tax de EE. UU.), se puede pasar a Paddle o Managed Payments | Otro adaptador (§4.6) y su migración, sin tocar contrataciones ni `resolve` |
| Stripe Tax Complete | Solo si el asesor no quiere presentar las declaraciones de fuera de España | Desde 80 €/mes |
| Escalas mayores | Las de `docs/PHOOTFLOW_ESCALA.md` §3–4 (compute Small, réplicas, celdas). LICENSING es menos del 10 % del plano de control | Allí |

Coste fijo mensual de la etapa 0 (hoy, pruebas): **0 €**, más el correo si su nivel gratuito no basta. Desde el
primer cliente de pago: **≈ 25 $/mes** de Supabase Pro + las comisiones de Stripe por venta (≈ 4 % en una de 19 €).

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

**Estado (23/12/2026):** la parte de servidor está hecha en local y sin aplicar ni desplegar: `010_admin.sql` (roles,
auditoría, `admin_buscar`, `admin_cliente`, `admin_pagos_pendientes`, `admin_evento`, `admin_factura`,
`admin_prueba_alargar`, `admin_liberar`, `admin_auditoria_ver`, `admin_rol_poner`) y la función `admin` (acciones
`yo`, `buscar`, `cliente`, `claves`, `pagos_pendientes`, `reprocesar`, `devolver`, `prueba_alargar`, `liberar`,
`auditoria`, `rol_poner`) y, desde el 23/12, contratación y planes: `licencia` (ficha con contrataciones de todo
origen, concesiones e historial), `contratar` (a mano, origen `manual`; `ya_incluido` y `sin_producto_compatible`
como en la tienda), `contratacion` (estado, fin, gracia, cancelar al final; **nunca** una de origen `stripe`:
`de_stripe`), `conceder`, `quitar_concesion` (acaba ahora, no se borra), `planes`, `plan_crear` (solo si el precio
de Stripe cuadra en importe, moneda, periodo y activo: `precio_no_cuadra` con lo que dice Stripe; un precio, un plan)
y `plan_activo`. Falta de §8.1: editar productos y composiciones con `migrar_clientes` (siguen en
`admin_licencias_gui.py`) y la app `apps/admin`, que espera a sus láminas. «Registro de errores» añade su módulo y sus `errores.*` al JSON.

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

### 8.3 bis Founders (D-272)

Personas que usan PhootFlow gratis con lo que se les marque. **No hay sistema aparte**: lo que tienen son concesiones
(003) de su licencia personal con motivo `founder:<invitación>`, y cada paso queda en `historial` y en la auditoría.

- **Invitar** (solo `owner`, permiso `founder.invitar`; `soporte` lo ve con `founder.ver`): correo, opciones, hasta
  cuándo (indefinido o una fecha) y una nota interna, que no va en el correo. Un founder vivo por correo: se cambia el
  que hay.
- **Opciones**: una lista de códigos del catálogo (familias PF-… y espacios WS-…) o `["todo"]`. Se traducen con la
  composición vigente de cada producto al aceptar y al cambiarlas. «Todo» = todos los derechos activos del catálogo
  en ese momento: un derecho nuevo no se añade solo, y cambiar las opciones lo recalcula.
  Así lo entiendo: «cualquier opción» = marcas qué le das y «todo» es una opción más. **Otra lectura posible**: que el
  founder elija lo que quiera al aceptar. No la he hecho porque deja la concesión en manos de quien la recibe y
  D-272 dice «todo desde el backoffice».
- **Invitación**: token de 32 bytes, guardado solo como huella SHA-256. Vale 14 días y se usa una sola vez. Solo la
  acepta una cuenta activa con **ese correo verificado**. **Reenviar** crea un token nuevo y anula el anterior.
  **Retirar** acaba ahora lo concedido; la cuenta y los archivos no se tocan. **Cambiar** termina las concesiones de
  antes y pone las nuevas, así que el historial se conserva.
- **Correo**: `_shared/correo.ts` (`invitacionFounder`), sin precio ni tarjeta. Aún no hay proveedor (Brevo, D-17):
  hasta entonces, `admin` devuelve el enlace a quien invita, una sola vez, y en las pruebas hay un buzón simulado.
- **Aceptar**: `tienda` acción `founder` con la sesión de la cuenta. `mis_licencias` trae `founder` (`nombres`,
  `hasta`, `desde`) en la licencia: «Founder», sin precio ni suscripción.
- **Panel de David** (`admin_licencias_founder*.py`): pestaña «Founders» con la lista, invitar, cambiar, reenviar,
  retirar e historial. Sin correo automático, enseña el correo para copiarlo. Las fechas van en UTC, como el fin de
  día de las concesiones.
- **Por decidir** (D-272): cuántos founders. La página `/founder` de la web de cuenta y el bloque «Founder» de
  Licencias son de IDENTITY y de Diseño.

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
| L2 | Cuenta de **Stripe en modo de pruebas** (la crea David), proyecto `phootflow-pruebas` (lo crea David), migraciones 005 y 008 solo allí, repo privado `phootflow-copias` con la copia y `reconciliar`, prueba gratuita, funciones `tienda` y `pagos`, páginas de precios, comprar, «Listo» y «Mi cuenta» básica; pruebas automáticas del webhook (repetidos, desordenados, firma mala) | IDENTITY I1–I2 (004 y web de cuenta) | Sí: tarjetas de prueba del proveedor |
| L3 | Backoffice (con «Registro de errores»): 010, función `admin`, secciones de licencias, contratación, pagos y auditoría | L2 | Sí |
| L4 | Inicio de sesión con cuenta en PhootFlow (`license.py` + acción `token` de `licencias`), equipos en «Mis dispositivos» | IDENTITY I3 (ID-07) | Sí |
| L5 | Abrir la venta: **Supabase Pro con tope de gasto y alertas** (ES-22, ES-08), `reconciliar` funcionando, cuenta de Stripe en modo real con Stripe Tax y los registros que diga el asesor, precios y Prices reales, revisión del asesor (§11 n.º 3–4), prueba de carga (regla 7 de ESCALA) | L2–L4 y las decisiones de §11 | **No** |
| L6 | Organizaciones y asientos (009, «Mi organización») | COLLABORATION 006 | Sí, luego real |

---

## 11. Decisiones de David (respondidas el 17/12/2026)

Presentadas una a una por la sesión coordinadora; sus palabras, entre comillas.

| # | Pregunta | Respuesta de David | Dónde queda |
|---|---|---|---|
| 1 | Proveedor de pagos | **Stripe normal, David como vendedor**: «Mantener Stripe», y «Stripe normal» frente a Managed Payments | §4.4–4.7. Paddle y Managed Payments, detrás del adaptador |
| 2 | Etapa 0 sin coste fijo, con reconciliación y copia diarias | «Sí, apruébalo» | §7.1; salto a Pro según ES-22 (§7.2) |
| 3 | Revisión con el asesor antes de la primera venta real: IAE, IVA (OSS/369), VERI\*FACTU y si valen las facturas de Stripe, textos legales (condiciones, privacidad, reembolsos, desistimiento) y contrato de encargado del tratamiento | «Sí, tarea mía» | Requisito de L5 |
| 4 | Precios y las nueve preguntas de `modelo_comercial.md` §7.8 | «Sí, al final» (justo antes de abrir la venta) | Requisito de L5; los Prices de Stripe se crean entonces |
| 5 | Gracia por impago | «Sí, 14 días» | Smart Retries 14 días y `gracia_hasta` (§4.5, §5.2) |
| 6 | Reembolso total | «Sí, quitarlo» (el acceso se quita ya; cortesía manual desde el backoffice) | §5.2, §4.7 |
| 7 | Prueba gratuita | «Sí, 14 días», sin tarjeta, **una por cuenta y por equipo** | §2.1 bis |
| 8 | Mínimo de asientos de una organización | «Sí, mínimo 2» | §2.2, `tienda` lo comprueba |
| 9 | Liberaciones de equipo por el cliente | «Sí, 3 cada 30 días» (más, por soporte) | §2.3, 005 |
| 10 | Licencias gratuitas actuales | «Siguen como están» | §9 |
| 11 | `phootflow.com` a Cloudflare + `cuenta.` y `admin.` | «Sí, apruébalo»; al empezar L2, las cuentas y el DNS los crea David | §7 |
| 12 | Lite y Pro (móvil) en la web | «Sí, más adelante» | Fuera de L2–L5 |
| 13 | Correo transaccional | «Sí, apruébalo»: proveedor con nivel gratuito y dominio propio, tras la comparación de IDENTITY | D-17/ID-12 |
| 14 | Copia diaria con GitHub Actions | «Sí, apruébala»: la contraseña la pone David como secreto; las copias **nunca** en un repo público, cifradas a un sitio privado | §7.1, punto 2 (repo privado `phootflow-copias`, `age`, Drive) |
| 15 | Entorno de pruebas | «Sí, apruébalo»: segundo proyecto Free `phootflow-pruebas`, que crea David | §7.1, punto 4 |
| 16 | Días sin conexión del token con cuenta | «Sí, 7 días» | §6.1 |
| 17 | Orden | «Sí, ese orden»: primero IDENTITY (la 004 en pruebas y la web de cuenta), después L2 | §10. **L2 no empieza hasta el aviso de la sesión coordinadora** |
