# Modelo comercial modular: diagnóstico y propuesta (fase 1)

Estado: **fases 2, 3, 3 bis, 4 y 6 hechas** (catálogo, motor, workspaces, administración e integración, con pruebas en
`tests/test_derechos.py` y `tests/test_admin_comercial.py`);
la migración y la función **no están desplegadas**. Auditoría hecha el 12/12/2026 y ampliada el 15/12/2026 con los Specialized Workspaces sobre el repo y la base de datos real
(Supabase `phootflow`, `exlegzodfrydddgcvbrp`).

---

## 1. Qué existe de verdad

El encargo da por hecho un SaaS con `License`, `FeatureGrant`, `Plan`, API, organizaciones y Stripe. **No es lo
que hay.** PhootFlow es una app de escritorio (PySide6) con un servidor de licencias mínimo.

| Pieza pedida | Qué hay | Dónde |
|---|---|---|
| `License` | **Existe** como tabla `licencias`: clave, titular, email, estado (`activa`/`revocada`), `max_equipos`, `dias_offline`, `caduca`, `producto` (`escritorio`/`lite`/`pro`), `origen`, `compra_ref`. Una clave = un producto. | `servidor_licencias/migraciones/001_licencias.sql`, `002_productos.sql` |
| Equipos vinculados | Tabla `equipos` (huella SHA-256 del MachineGuid, nombre, versión, último uso). | ídem |
| `FeatureGrant` | **No existe.** No hay ningún derecho por entorno ni por funcionalidad. | — |
| `Plan` | **No existe.** Ni precios, ni periodos, ni catálogo. | — |
| Endpoints | **Uno**: Edge Function `licencias` (POST clave+huella → token Ed25519; `clave_publica`). | `servidor_licencias/functions/licencias/index.ts` |
| Autorización en la app | **Una sola comprobación, binaria**: `LIC.ensure()` al arrancar y `LIC.watch()` cada 6 h. Si vale, se abre **todo**; si no, nada. | `license.py`, `app.py:main` |
| Pagos | **Ninguno.** Ni Stripe, ni Lemon Squeezy, ni webhooks (`LICENCIAS.md`, «Cobro: desactivado»). | — |
| Administración | `admin_licencias.py` (consola) y `admin_licencias_gui.py` (ventana): crear, revocar, reactivar, caducidad, liberar equipos, producto. | solo en el PC de David |
| Usuarios / organizaciones / roles | **No existen.** Una licencia = una persona = N equipos. | — |
| Cuotas de consumo | **No existen** (todo se procesa en local). | — |

Datos reales: **5 licencias**, todas `activa`, `origen = manual`, sin caducidad: 3 `escritorio`, 1 `lite`, 1 `pro`.

### Entornos funcionales

| Entorno | Estado real | Constante |
|---|---|---|
| EVENTS | Funcional | `ENV_EVENTS` |
| STUDIO | Funcional (primera versión) | `ENV_STUDIO` |
| EDITS | Funcional | `ENV_EDITS` |
| GRAPHICS | Funcional | `ENV_GRAPHICS` |
| VECTOR | Funcional | `ENV_VECTOR` |
| FLOW | **Parcial**: COLLECTIONS (biblioteca), álbumes, PRINT & FABRICATION, GALLERY y REVIEW (por Google Drive, sin probar con cuenta real) y entrega para web y redes hechos; BRAND con modelo y diálogo, sin servicio común; STORY pendiente (`docs/flow.md` §5–6; corregido el 15/12/2026) | `ENV_FLOW` |
| FASHION | **No existe como entorno**: hay motores sueltos (`fashion_pattern/garments/mesh/materials/gl.py`) y el diseño (`docs/fashion_arquitectura.md`, fase 1 sin terminar). No está en el `Shell`. | — |

Ya hay **una sola instancia de cada entorno** (`Shell` crea un `StudioView`, un `GraphicsView`, etc.). El requisito
«no duplicar GRAPHICS ni VECTOR» se cumple hoy y hay que mantenerlo: los derechos solo deciden *si se puede entrar*.

### Dependencias entre entornos (importan para no bloquear de más)

- `graphics.py` importa `engine` (Events) para revelar RAW; `edits.py` importa `studio`/`studio_engine`;
  `flow`/`flow_assets`/`production` importan `graphics_engine`. Son **motores compartidos**, no entornos: no se
  pueden condicionar a un derecho sin romper productos. **La comprobación va en la puerta del entorno (UI), nunca en
  los `import` ni en los motores.**
- Pasarelas directas entre entornos (sí se condicionan): «Editar en Edits» desde Studio
  (`attach_studio_button`), recortar en Studio desde Ctrl+K, «Diseñar con las fotos de la sesión» (Graphics lee el
  análisis de Events: es **lectura de archivos**, se permite), Flow → «una página a Graphics», `Shell.open_*` y el
  selector `ModeDialog`, Ctrl+Tab, Ctrl+K, archivos `.phootflow` con doble clic.

---

## 2. Qué se reutiliza, qué cambia, qué falta

**Se reutiliza sin tocar el concepto:** tabla `licencias` como *License* (el cliente), `equipos` (asientos),
tokens Ed25519 y modo sin conexión, huella, `watch()`, la Edge Function como único emisor, las dos herramientas de
administración, `origen`/`compra_ref` (ya pensados para compras).

**Se modifica:**
- La Edge Function calcula los **derechos efectivos** y los mete en el token (con su vencimiento cada uno).
- `license.py` expone los derechos; el `Shell` y las pasarelas los consultan a través de **un solo módulo**.
- `licencias.producto` se queda solo para las apps móviles (`lite`/`pro`); en escritorio deja de decidir nada.

**Falta (se crea):** catálogo de productos, derechos (FeatureGrant), composición versionada, planes con precio,
contrataciones (varias por licencia), historial auditable, y un proveedor de pagos.

---

## 3. Arquitectura propuesta

Cuatro niveles separados, como pide el encargo:

```
Producto comercial (PF-PHO…)  ──concede──▶  Derechos (FeatureGrant)  ──abren──▶  Entornos / funcionalidades
        ▲                                         ▲
   Plan (precio, periodo)                  Concesión manual (legado, cortesía)
        ▲
   Contratación (licencia × producto × plan, estado, fechas)  ◀── eventos del proveedor de pagos
```

### 3.1 Tablas nuevas (Supabase, RLS sin políticas como las actuales)

| Tabla | Papel | Columnas clave |
|---|---|---|
| `derechos` | Catálogo de FeatureGrants | `codigo` PK, `tipo` (`entorno`/`funcion`), `descripcion`, `activo` |
| `productos` | Los 5 productos | `codigo` PK (`PF-PHO`…), `nombre`, `descripcion`, `vendible`, `orden` |
| `composiciones` | **Versiones** de lo que concede un producto | `id`, `producto`, `version`, `derechos text[]`, `creada`, `nota` |
| `planes` | Plantilla de contratación | `id`, `producto`, `periodo` (`mensual`/`anual`/`perpetuo`), `precio_cent`, `moneda`, `activo`, `ref_proveedor` — **precio lo pone David**, la migración no inserta ninguno |
| `contrataciones` | Una por producto contratado | `licencia_id`, `producto`, `composicion_id` (fijada), `plan_id`, `estado`, `inicio`, `fin_periodo`, `gracia_hasta`, `cancelar_al_final`, `origen`, `ref_proveedor` |
| `concesiones` | Derecho suelto a una licencia | `licencia_id`, `derecho`, `desde`, `hasta`, `motivo` (legado, cortesía, prueba) |
| `historial` | Auditoría | `licencia_id`, `quien`, `accion`, `antes jsonb`, `despues jsonb`, `cuando` |
| `pagos` | Copia de lo que manda el proveedor | `contratacion_id`, `evento`, `importe_cent`, `factura_url`, `ref_proveedor` (única: idempotencia) |

**Versionado de la composición:** cada contratación apunta a la `composicion_id` con la que se vendió. Si David
cambia lo que incluye un producto, se crea una versión nueva para las ventas nuevas; los clientes existentes no
cambian hasta que él pulse «pasar a los clientes a la versión N» (queda en `historial`).

### 3.1 bis Specialized Workspaces en el mismo catálogo

Un workspace (WS-TATTOO y los futuros) **no es una tabla ni una entidad aparte**: es una fila de `productos` con
`categoria = 'workspace'` (los cinco principales llevan `categoria = 'principal'`). Así reutiliza composiciones
versionadas, planes, contrataciones, historial y pagos sin duplicar nada. Solo necesita dos datos más:

| Tabla / columna | Para qué |
|---|---|
| `productos.categoria` | `principal` o `workspace` (catálogos separados en la página comercial) |
| `productos.requiere text[]` | Entornos que necesita (WS-TATTOO: `environment.graphics.access`, `environment.vector.access`). Informativo y para validar. |
| `workspace_compatibles (workspace, producto)` | Dónde se puede comprar como añadido (opcional). WS-TATTOO: PF-DES. Lo **incluido** no va aquí: sale de la composición del producto (PF-ALL lista `workspace.tattoo.access`). `derechos.workspace_offer` da la ficha: `{PF-DES: opcional, PF-ALL: incluido}`. |

Reglas que salen de ahí, sin `if` por workspace en el código:

- **Compatibilidad comercial, no técnica.** PF-FSH y PF-CRV tienen GRAPHICS y VECTOR, pero WS-TATTOO no es
  compatible con ellos porque así lo dice la regla. Por eso la compatibilidad es una tabla y no se deduce de
  `requiere`.
- **Inclusión = composición.** Que PF-ALL incluya WS-TATTOO es que la composición vigente de PF-ALL lista sus
  derechos. Una especialización premium o con costes externos simplemente no se añade a esa composición. Nada
  obliga a que una futura especialización sea gratis en COMPLETE.
- **Versionado de COMPLETE.** Añadir WS-TATTOO a PF-ALL = composición v2 de PF-ALL. Las contrataciones conservan
  la versión que firmaron; David decide si las pasa a la v2 (con un clic, queda en `historial`). Lo normal será
  pasarlas, porque es dar más; para quitar algo, nunca automático.
- **Contratación de un workspace.** Solo se puede añadir si hay una contratación vigente de un producto
  compatible `opcional`. Si ese producto se cancela, los derechos del workspace quedan **latentes** (no efectivos)
  y la administración avisa para cancelarlo o prorratearlo. Si el cliente ya tiene un producto que lo `incluye`,
  la página no lo ofrece y la administración avisa de que comprarlo sería pagar dos veces.

WS-TATTOO hoy: en el catálogo con `vendible = false`, porque la especialización no existe en el código. No se crea
ningún módulo vacío. Los futuros (JEWELRY, PACKAGING…) se dan de alta como filas cuando se aprueben y existan.

### 3.2 Derechos (nomenclatura)

Obligatorios, uno por entorno: `environment.events.access`, `environment.studio.access`,
`environment.edits.access`, `environment.graphics.access`, `environment.vector.access`,
`environment.fashion.access`, `environment.flow.access`.

Funcionalidades: **solo las que existen y se usan en más de un producto**, para no dejar derechos ficticios:

| Código | Qué abre hoy | Lo conceden |
|---|---|---|
| `ai.vectorization` | `ai_core` vectorizar (Graphics, Vector) | PF-DES, PF-FSH, PF-CRV, PF-ALL |
| `ai.enhance` | «Mejorar con IA» (Events, Studio, Edits) | PF-PHO, PF-ALL |
| `production.preflight` | `production.py` (Flow; Fashion en su fase 6) | PF-CRV, PF-FSH, PF-ALL |

Decisión de David (diciembre de 2026): estos derechos viajan en el token, pero **la app no los comprueba**. Las
funciones quedan abiertas en cualquier entorno al que se entra; por ejemplo, «Convertir en vector» sigue en Events,
Studio y Edits con PF-PHO. Solo cierran la puerta los derechos de entorno y de workspace.

Workspaces: `workspace.<nombre>.access` abre la especialización; sus funciones van debajo
(`workspace.tattoo.stencil`, `.body_mapping`, `.composer`, `.export`). Hoy solo se reserva
`workspace.tattoo.access`; las funciones se dan de alta cuando existan, igual que el resto.

Productos: el token lleva también `product.photography`, `product.design`, `product.fashion`,
`product.creative`, `product.complete` y `workspace.tattoo` **solo como información** (qué mostrar en «Tu
licencia», qué ofrecer). **Ninguna pantalla decide con ellos**: se decide con `environment.*`, `workspace.*` y las
funciones. Así nunca aparece un `if plan == COMPLETE`.

Reservados, **no se crean hasta que exista la función**: `fashion.product_studio`, `fashion.dtf.export`,
`flow.gallery`, `flow.review`, `flow.delivery`, `flow.story`, y las funciones de TATTOO.

Lo que **no** son derechos: cuotas (§3.5), asientos (`max_equipos`) y permisos internos de usuario (no hay
usuarios).

### 3.3 Resolución de derechos (fuente de verdad única)

Una función en la Edge Function, `derechosEfectivos(licencia, ahora)`, y su réplica en Python para pruebas y para
la administración (misma tabla de casos, mismas pruebas):

1. Licencia `revocada` → ∅.
2. Contrataciones **vigentes**: `activa` con `ahora ≤ fin_periodo`; `cancelada al final` hasta `fin_periodo`;
   `impagada` hasta `gracia_hasta`; `suspendida`/`terminada` → nada.
3. Unión de los `derechos` de su composición + concesiones vigentes. Una contratación de workspace solo aporta
   si en ese momento hay un producto vigente compatible (si no, sus derechos salen como `latentes`). Es un **conjunto**: GRAPHICS y VECTOR salen
   una vez aunque vengan de tres productos.
4. Cada derecho lleva su vencimiento = el **más lejano** de las fuentes que lo dan (cancelar PF-DES no quita
   GRAPHICS si PF-FSH sigue vivo).
5. Avisos de redundancia: PF-FSH ⊇ PF-DES, PF-CRV ⊇ PF-DES, PF-ALL ⊇ todos, y PF-PHO+PF-FSH+PF-CRV = PF-ALL.
   La función devuelve `redundantes` y `sugerir_complete` para la contratación y la administración.

El token pasa a `v: 2` con `derechos: {codigo: vence}` y `productos: [...]`. Su `hasta` (modo sin conexión) no
cambia; cada derecho caduca solo aunque no haya red.

### 3.4 En la app

- `entitlements.py` (sin Qt): `allowed(codigo)`, `environments()`, `why_not(codigo)` (qué producto lo incluye).
  Es lo único que consultan las vistas. Sin token v2 (app recién actualizada con token viejo) → acceso completo
  hasta la siguiente comprobación, que es al arrancar.
- `Shell`: los botones de entorno no contratados se ven en gris con «Incluido en PHOOTFLOW DESIGN…»; `switch()`
  rechaza el entorno (cubre Ctrl+Tab, Ctrl+K, `ModeDialog`, `.phootflow`, pasarelas). Arranca en el primer entorno
  permitido. `watch()` vuelve a aplicar los derechos al cambiar.
  **Hecho (H4, 15/12)** en `workspaces/gate.py` (sin Qt, la misma `Access` que los workspaces): `env_access`,
  `target_access` (entorno o `ws:<id>`), `short_offer`, `first_allowed`, `next_allowed` (Ctrl+Tab salta los
  cerrados) y `workspace_for_file` (doble clic en `.pftattoo`). En el `Shell`: `switch()` devuelve si entró y los
  saltos («ir a X y hacer Y») solo siguen si entró; `apply_rights()` pone candado y «Incluido en …» en los botones
  (se pueden pulsar: explican por qué no); `refresh_rights()` cada 10 min relee el token que renueva `watch()` y, si
  el entorno actual ya no está, pasa al primero permitido. Pruebas en `tests/test_workspaces.py` (sin depender de
  ningún workspace) y en el selftest con licencias PF-PHO, PF-DES y v1.
- **Nunca se condiciona:** abrir/importar archivos externos (imagen, SVG, PDF, RAW), los motores compartidos,
  leer el análisis o las exportaciones de otro entorno desde disco, ni lo ya exportado.

### 3.5 Consumo y servicios: separados de los derechos

Hoy **no hay ningún consumo que medir**: todo el procesado (IA incluida: Real-ESRGAN, GFPGAN, YOLOX, CLIP) va en
el equipo del cliente; Pexels usa la clave del propio usuario; Iconify, Openverse y Fontsource son gratis. Por eso
no se crean tablas de cuotas todavía (serían entidades sin uso). La forma queda fijada para cuando llegue el
primer servicio con coste (IA en la nube, render remoto, almacenamiento):

- `recursos` (p. ej. `ai.credits`, `storage.gb`), `cuotas (origen: plan | contratación | paquete, recurso,
  cantidad, periodo)` y `consumos` (apuntes, los anota el servidor que presta el servicio).
- El servicio pregunta dos cosas por separado: ¿tiene el derecho? (`derechosEfectivos`) y ¿le queda saldo?
  (`saldo(licencia, recurso)`). Tener el entorno **no** implica consumo ilimitado.
- Los paquetes de créditos o almacenamiento se venden como `planes` de una fila de `productos` con
  `categoria = 'servicio'`, reutilizando el mismo circuito de pago.

### 3.6 Seguridad: lo que se puede y no se puede prometer

- El «backend» es solo el emisor del token: firma con Ed25519 lo que se puede usar. Editar el token o
  `licencia.json` no sirve; copiarlo a otro PC tampoco.
- La comprobación final es **en el equipo del cliente**. En la instalación «source» el código es legible y se
  puede saltar; esto ya pasa hoy con la licencia entera. Endurecerlo es firmar/compilar el `.exe` (Nuitka +
  certificado), no más comprobaciones.
- Las versiones instaladas anteriores ignoran los derechos y abrirían todo con cualquier producto. Solución: el
  servidor exige versión mínima a las licencias **sin** PF-ALL (`error: actualizar`), y el actualizador ya existe.
- Organizaciones y roles: no hay cuentas de usuario en la app. Se propone **aplazarlo**; los asientos siguen en
  `max_equipos`. Diseñar organizaciones ahora sería una entidad sin uso.

---

## 4. Pagos: Stripe (decidido por David, 15/12/2026)

No hay integración que reutilizar. Con Stripe Billing:

- Cada fila de `productos` vendible lleva su `stripe_product` (prod_…) y cada fila de `planes` su `stripe_price`
  (price_…, mensual o anual). Los precios se crean en Stripe y se copian aquí desde la administración; la
  migración no inventa ninguno.
- Un cliente = un Customer de Stripe con **una** suscripción. Cada producto o workspace contratado es un
  *subscription item*; su id (si_…) es `contrataciones.ref_proveedor` con `origen = 'stripe'` (índice único: el
  mismo pago no crea dos contrataciones). Añadir un producto = añadir un item (Stripe prorratea); retirarlo =
  quitarlo al final del periodo (`cancelar_al_final`).
- Una segunda Edge Function `pagos` recibe los webhooks con la firma verificada (`Stripe-Signature`, secreto en los
  secretos de Supabase, nunca en el repo), idempotentes por id de evento: `customer.subscription.*` actualiza
  estado y `fin_periodo`; `invoice.payment_failed` pasa a `impagada` con `gracia_hasta`; `invoice.paid` la
  reactiva. Guarda cada factura (enlace de Stripe) para el historial de pagos.
- El acceso se sigue decidiendo solo con `resolve` sobre `contrataciones`: el pago la modifica, no la sustituye.
- **IVA:** con Stripe la obligación fiscal es de David (alta en OSS para ventas a particulares de la UE). Stripe
  Tax calcula y cobra el impuesto, pero la declaración sigue siendo suya. Conviene confirmarlo con su asesor antes
  de abrir la venta.

Evitar cobrar dos veces el mismo derecho: como PF-FSH y PF-CRV contienen PF-DES, contratar uno de ellos teniendo
PF-DES se ofrece como **cambio** (sustituye con prorrateo), no como añadido. Pasar a PF-ALL sustituye a todos.

---

## 4 bis. Administración (fase 4)

En la ventana «Licencias PhootFlow» (`admin_licencias_gui.py`), solo si la migración 003 está aplicada:

- **Pestaña Licencias → panel «Contratación»** de la licencia elegida (las de PC): productos y workspaces
  contratados (estado, fechas, versión, origen), **derechos efectivos** calculados con el mismo `resolve` que la
  función, y avisos (contratación redundante, workspace sin producto compatible, ofrecer COMPLETE). Acciones:
  añadir producto (con plan opcional y fecha de fin), cambiar estado y fechas (impagada con gracia, suspendida,
  cancelar al final del periodo), retirar (al final del periodo o ya), pasar a COMPLETE (retira lo que COMPLETE
  cubre; los workspaces que no incluye se quedan), conceder un derecho suelto con motivo e historial.
- **Nueva licencia de PC**: casillas de productos que contrata (por defecto PF-ALL, como las de antes) y de
  **Espacios** (workspaces): se pueden marcar los que admite un producto marcado; los que ya incluye uno marcado se
  ven «(incluido)» y no se contratan aparte (`AC.workspaces_al_alta`). Se contratan primero los productos.
- **Pestaña Catálogo**: productos y workspaces con versión, dónde se ofrece cada workspace (opcional / incluido) y
  lo que incluye. Nuevo/editar (código, categoría fija una vez creado, vendible, activo, Stripe product; en los
  workspaces, entornos que necesita y a qué productos se añade). «Cambiar lo que incluye…» crea la versión
  siguiente; «Pasar clientes a la versión actual…» avisa y pide confirmación si la versión quita derechos.
- **Pestaña Planes**: periodo, precio y moneda los pone David; un precio no se cambia (plan nuevo y desactivar el
  anterior); Stripe price opcional.
- Todo cambio deja fila en `historial` (quién = usuario de Windows). Sin la migración, la ventana es la de siempre.

## 5. Migración y compatibilidad

`003_catalogo.sql` (reversible con `003_catalogo_down.sql`):
1. Crea las tablas, los derechos (7 entornos, 3 funciones, `workspace.tattoo.access`), los 5 productos con su
   composición v1 (matriz del encargo) y WS-TATTOO (`vendible = false`) con sus compatibilidades (PF-DES
   opcional, PF-ALL incluido). Sin precios.
2. Cada licencia `escritorio` existente recibe una contratación **PF-ALL, `origen = manual`, sin fin, motivo
   «legado»**: nadie pierde nada.
3. `lite`/`pro` no cambian (otra línea de productos).

Orden de despliegue: migración → función (emite v2 y sigue respondiendo igual a las apps viejas) → app nueva.

Riesgos: tokens viejos en apps viejas (resuelto con versión mínima); la tabla `ajustes` no se toca; Supabase
gratis se pausa (ya hay keep-alive); vender PF-FSH sin que exista FASHION.

---

## 6. Plan por fases (adaptado a lo que hay)

| Fase | Qué | Depende de |
|---|---|---|
| 1 | Este documento | — |
| 2 ✓ | Catálogo: migración 003 (+ `_down`), matriz como datos en `derechos.CATALOGO_V1`, PF-FSH y WS-TATTOO **no vendibles** | — |
| 3 ✓ | Motor: `derechos.resolve` (referencia) y `derechos.ts` (función), paridad comprobada con Node; token v2; `license.py` (`sin_productos`) y `entitlements.py`; los 19 escenarios | 2 |
| 3 bis ✓ | Workspaces: compatibilidades, inclusión por composición, versionado de COMPLETE, derechos latentes y redundantes | 3 |
| 4 ✓ | Administración: `admin_licencias_comercial.py` (operaciones) y `admin_licencias_comercial_gui.py`; pestañas Catálogo y Planes y panel «Contratación» por licencia en la ventana de licencias; pruebas en `tests/test_admin_comercial.py` | 3 bis |
| — | TATTOO STUDIO como especialización real (diseño aparte, como `docs/fashion_arquitectura.md`); hasta entonces, no vendible | decisión de David |
| 6 ✓ | Integración con el `Shell` y las pasarelas (`workspaces/gate.py`, §3.4); versión mínima en el servidor: `derechos.VERSION_DERECHOS` / `needs_update` (y `needsUpdate` en `derechos.ts`, paridad con Node): si la licencia no da todos los entornos y la app es anterior, la función responde 426 `actualizar` y `license.py` pide actualizar | 3 |
| 7 ✓ | Migración en producción (15/12/2026): las 3 licencias de escritorio pasan a PF-ALL `legado` sin fin; función `licencias` v4 desplegada | 6 |
| 5 | Pagos con Stripe (§4) y página comercial (catálogo con precios desde `planes`) | 4 |
| 8 | Documentación final (`LICENCIAS.md`, `CLAUDE.md`) | todas |

Pagos va después de la administración: todo funciona antes con contrataciones manuales, y Stripe solo las crea
y modifica.

**Desplegar (fase 7, hecho el 15/12/2026):** migración 003 → función `licencias` (con `derechos.ts`) → app 0.12.3. Mientras la
migración no esté, la función nueva emite el token v1 de siempre; con ella, cualquier error leyendo el catálogo
responde 500 (la app sigue con su último token) y nunca da acceso completo por un fallo pasajero.

**Cambios del catálogo desde el despliegue.** La 003 ya está aplicada en producción: no se vuelve a editar. Un
workspace nuevo, una composición nueva o un cambio de compatibilidades se pide a la sesión del modelo comercial, que
es la dueña de `derechos.py` y de `servidor_licencias/migraciones/`. Esa sesión cambia `derechos.CATALOGO_V1` y
escribe una migración nueva (`004_…`, idempotente y con su `_down`), y las pruebas comprueban que el catálogo
sembrado sigue coincidiendo. Aplicarla en Supabase necesita el sí de David cada vez. Cambiar lo que concede un
producto ya vendido = **versión nueva** de su composición (los clientes se pasan con `migrar_clientes`), nunca
editar la v1.
