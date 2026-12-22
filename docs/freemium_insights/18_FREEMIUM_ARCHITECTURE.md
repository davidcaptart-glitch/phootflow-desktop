# 18 · Arquitectura freemium (auditoría y diseño)

Estado: **propuesta** (22/12/2026). La auditoría se ha hecho sobre el código de `C:\Proyectos\PhootFlow` (HEAD
`0af1bbf` más los cambios sin guardar de otras sesiones), `PhootFlow-Mobile`, `phootflow-web` y los documentos.
Cada fila dice dónde se ha comprobado. «Documentado» no cuenta como «existe».

Clasificación: **EXISTING** (en código y en uso) · **PARTIAL** (en código, incompleto o sin uso) · **PROPOSED**
(diseñado o aprobado, sin código) · **MISSING** (ni diseño ni código) · **BLOCKED** (depende de algo que no existe) ·
**UNVERIFIED** (no se ha podido comprobar desde aquí).

## 1. Auditoría (§13 del prompt)

### 1.1 Modelo comercial y licencias

| Elemento | Estado | Prueba |
|---|---|---|
| Catálogo: 5 familias + 11 workspaces como filas de `productos` | EXISTING | `derechos.CATALOGO_V1`; `003_catalogo.sql` siembra los 11 `WS-*`; desplegado el 15/12/2026 (`modelo_comercial.md` §6, fase 7) |
| FeatureGrants (`derechos`): 7 entornos, 3 funciones, 11 workspaces | EXISTING | `derechos.GRANTS`, tabla `derechos` (tipos `entorno`/`funcion`/`workspace`) |
| Composición versionada por producto | EXISTING | tabla `composiciones` (`unique (producto, version)`), `current_composition` |
| Modalidad FREE/PAID | MISSING | ni en tablas ni en código; `planes.precio_cent >= 0` ya admite 0 |
| Planes (precio, periodo) | PARTIAL | tabla `planes` sin ninguna fila (los precios los pone David, D-84) |
| Contrataciones, concesiones, historial | EXISTING | 003; `resolve` en `derechos.py` y `derechos.ts`, con paridad comprobada (`tests/test_derechos.py`) |
| Inclusión y compatibilidad de workspaces | EXISTING | `composiciones` + `workspace_compatibles`; `resolve` da `latentes` sin producto compatible |
| Token v2 con `derechos` y `productos` | EXISTING | `functions/licencias/index.ts`, `license.evaluate` |
| Comprobación en la app (puerta de entornos y workspaces) | EXISTING | `entitlements.py`, `workspaces/gate.py`, `Shell.apply_rights`/`refresh_rights` (`app.py` ≈3472) |
| Derechos de función (`ai.*`, `production.preflight`) | PARTIAL | van en el token, pero **la app no los comprueba** (decisión de David, `modelo_comercial.md` §3.2; D-118) |
| Arranque sin licencia | EXISTING (bloquea) | `license.ensure()` en `main()`: sin token válido no se abre nada; `sin_productos` si no hay ningún entorno |
| Licencia gratuita sin clave | MISSING | — |
| Cuentas (IDENTITY) | PROPOSED | ID-01…ID-20 aprobadas (D-22…D-41); ninguna migración 004+, ni `cuenta_id` en el código |
| Organizaciones y asientos | PROPOSED | `modelo_comercial.md` §7; migraciones 006/009 de ID-14 sin escribir |
| Pagos (Stripe) | PROPOSED | D-71; `licencias_web.md` §4–5; función `pagos` sin escribir |
| Prueba de 14 días | PROPOSED | D-74; `licencias_web.md` §2.1 bis (concesiones PF-ALL 14 días, tabla `pruebas`) |
| Web de cuenta y tienda | PROPOSED | D-78; `cuenta.phootflow.com` no existe; `phootflow-web` es la landing estática |
| Backoffice web | PROPOSED | D-93; `PhootFlow-Mobile/apps/admin` no existe; administración = `admin_licencias_gui.py` en el PC de David |
| Cuotas y créditos | MISSING (a propósito) | `modelo_comercial.md` §3.5: forma reservada (`recursos`, `cuotas`, `consumos`), sin tablas porque no hay consumo |
| Códigos comerciales de colaboración (`collab.cloud`…) | PROPOSED | `PHOOTFLOW_COLLABORATION_ARCHITECTURE.md`; solo `collab/policy.py` comprueba `collab.cloud` contra `owner_rights` |
| Datos reales | UNVERIFIED hoy | `modelo_comercial.md` (15/12): 5 licencias, 3 de escritorio con PF-ALL legado. No se ha vuelto a consultar Supabase (fase de solo documentos) |
| Coherencia del catálogo | EXISTING | el comentario de PF-FSH decía «FASHION todavía no existe como entorno», pero `ENV_FASHION` ya está en el `Shell`; corregido el 22/12/2026 (solo el comentario). PF-FSH sigue `vendible = false` |

### 1.2 Workspaces

| Elemento | Estado | Prueba |
|---|---|---|
| 18 workspaces registrados | EXISTING | `R.catalog()`: 11 `development` funcionales (brand, celebration, dtf, engraving, nightlife, portrait, product, real-estate, signage, sports, tattoo) y 7 `planned` (accessory, automotive, food, footwear, illustration, interior-design, jewelry) |
| Derecho por workspace funcional | EXISTING | 11 `workspace.*.access` en `GRANTS` |
| Derecho de los 7 planificados | PARTIAL | `catalog.py` reserva el texto `workspace.<id>.access` y `WS-<ID>`, pero no están en `GRANTS` ni en la tabla (correcto: no se crean hasta que existan) |
| Alguno a la venta | MISSING | los 11 tienen `vendible = false` |
| ENGRAVING en PF-ALL o con compatibles | BLOCKED | pendiente de David (comentario en `CATALOGO_V1`) |
| Estados en la interfaz | PARTIAL | solo tres: Disponible / «🔒 No está en tu licencia» / «Próximamente» (`shell_spaces`, `view_kit`). «En desarrollo» y «beta» no se ven; no hay botón ni enlace para contratar |

### 1.3 Identidad, colaboración y permisos

| Elemento | Estado | Prueba |
|---|---|---|
| Identidad de equipo (huella del MachineGuid) | EXISTING | `license.fingerprint()`; tabla `equipos` |
| Cuenta de persona (`auth.users`) | PROPOSED | D-22; ningún `supabase.auth` ni `user_id` en el código |
| Aceptación de condiciones con versión | PROPOSED | `perfiles.condiciones jsonb {version, aceptadas_en}` (`15_IDENTITY_DATA_MODEL.md`) |
| Roles y permisos de colaboración | EXISTING (local) | `collab/roles.py` + `assets/collab/roles.json`, `collab/policy.decide` |
| «Licencia ≠ permiso» | EXISTING (regla) | `PHOOTFLOW_PERMISSION_MODEL.md`; ver, comentar y aprobar no piden licencia |

### 1.4 Los siete entornos, LIBRARY y ACADEMY

| Elemento | Estado | Prueba |
|---|---|---|
| Una sola instancia de cada entorno con puerta en `Shell.switch` | EXISTING | `app.py:3291` |
| Motores compartidos sin condicionar | EXISTING | `modelo_comercial.md` §1 y §3.4; las puertas están solo en la interfaz |
| LIBRARY y ACADEMY sin derecho | EXISTING | no hay `environment.library` ni `academy`: siempre abiertos |
| FLOW completo | PARTIAL | GALLERY/REVIEW por Drive sin probar con cuenta real (`docs/flow.md`) |
| FASHION | PARTIAL | entorno en el Shell; fases 1–6 hechas, PF-FSH no vendible |

### 1.5 Servicios de terceros con coste

| Servicio | Quién paga | Estado | Riesgo con muchos usuarios gratuitos |
|---|---|---|---|
| Supabase (función `licencias`) | PhootFlow | EXISTING, plan Free (D-70) | Al arrancar y cada 6 h (`license.watch`): unas 150 invocaciones al mes por equipo (`PHOOTFLOW_ESCALA.md`). Free = 500.000/mes ≈ 3.000 equipos. **Es el coste principal del gratis** |
| Supabase Auth (IDENTITY) | PhootFlow | PROPOSED | Free 50.000 MAU; Pro incluye 100.000 y después ≈ 0,00325 $/MAU (ESCALA, a comprobar antes de desplegar) |
| Correo (Brevo, ID-12) | PhootFlow | PROPOSED | verificación de cuentas gratuitas: lo que más crece con el freemium. Nivel gratuito con «Sent with Brevo» |
| Google Drive | **el usuario** (su proyecto de Google y su `client_secret.json`) | EXISTING (`drive.py`) | ninguno para PhootFlow |
| Pexels | el usuario (su clave) | EXISTING | ninguno |
| Openverse, Iconify, Fontsource, Fontshare, Google Fonts, oEmbed | APIs públicas | EXISTING | límites por IP |
| Modelos de IA (YOLOX, Real-ESRGAN, GFPGAN, IS-Net, LaMa, MediaPipe, CLIP, SFace) | sus anfitriones (GitHub, HuggingFace, Google, S3 de Qualcomm) | EXISTING (`app_settings.ensure_model`) | que retiren el archivo o limiten; licencias de GFPGAN/LaMa sin resolver para vender (D-109, D-121) |
| Actualizador | GitHub (releases públicas) | EXISTING | 60 llamadas/h por IP a la API sin autenticar |
| Stripe | comisión por venta | PROPOSED | ninguno en FREE |

**Conclusión:** casi todo el valor de los 7 entornos es local y no cuesta nada por usuario. Lo que crece con el
gratis es identidad (cuentas, correo) y la comprobación de licencia. Ninguna función de un entorno necesita cuota
hoy.

## 2. Diseño

### 2.1 Una familia, dos modalidades, una composición cada una

```
productos      PF-PHO ───────────────┐  (la misma fila)
composiciones  PF-PHO · free · v1    │  PF-PHO · paid · v1 (= la v1 de hoy)
planes         «Gratis» precio 0     │  «Mensual» / «Anual» (precios de David)
contrataciones licencia × PF-PHO × composición free|paid × plan
                     │
              derechos.resolve  ── (sin cambios, salvo «apoyo» de workspaces: solo PAID)
                     │
              token v2 { derechos, productos, modalidades }
```

- **FREE de una familia** = los derechos de entorno de esa familia (y las funciones locales, que no se comprueban).
  Sin workspaces.
- **PAID de una familia** = su composición de hoy (PF-PHO con PORTRAIT, PF-ALL con todos salvo ENGRAVING). Además, es
  la familia sobre la que se pueden contratar workspaces como añadido.
- Como la modalidad está en la composición, `resolve` no cambia su forma: une derechos y vencimientos como siempre.
  Detalle y alternativas en `18_LICENSE_MODEL_CHANGES.md` (FI-01).

### 2.2 Qué abre cada FREE

| Familia | FREE (entornos) | PAID (hoy, sin cambios de composición) |
|---|---|---|
| PF-PHO | EVENTS, STUDIO, EDITS | lo mismo + `ai.enhance` + WS-PORTRAIT incluido |
| PF-DES | GRAPHICS, VECTOR | lo mismo + `ai.vectorization` |
| PF-FSH | FASHION, GRAPHICS, VECTOR | lo mismo + `ai.vectorization` + `production.preflight` |
| PF-CRV | GRAPHICS, VECTOR, FLOW | lo mismo + funciones |
| PF-ALL | los 7 | los 7 + funciones + 10 workspaces incluidos |

LIBRARY y ACADEMY: abiertos en todas, sin derecho. Las funciones (`ai.*`, `production.preflight`) no se comprueban
en la app (D-118). Ponerlas o no en FREE solo cambia lo que dice «Tu licencia». La recomendación es incluirlas en FREE
(FI-05): son locales y no cuestan nada.

**Contradicción que tiene que resolver David (FI-02):** si existe PF-ALL FREE con los siete entornos, ninguna otra
familia FREE limita nada en la práctica. Quien quiera más elige PF-ALL FREE. Recomendación: aceptarlo. En FREE, la
familia es **el punto de partida** (qué entornos se ven primero, qué guías de ACADEMY se proponen, qué se ofrece en
PAID) y se cambia cuando se quiera. El dinero está en los workspaces, no en los entornos, así que el resultado es
coherente con la estrategia del prompt (§1, «eliminar la barrera económica»).

### 2.3 Recorrido del usuario gratuito

1. **Web** `cuenta.phootflow.com` (PROPOSED) o primer arranque de PhootFlow: «Empieza gratis».
2. **Cuenta de IDENTITY** (correo verificado o enlace mágico; Turnstile contra abusos, ID-13).
3. **Elegir familia** (cinco tarjetas con sus entornos; PF-ALL marcada como «todo»). La función `tienda` (PROPOSED,
   `licencias_web.md` §3) crea, con una función SQL con bloqueo, una licencia personal `origen = 'web'` y su
   contratación FREE (plan «Gratis», sin fin). Una licencia gratuita por cuenta.
4. **PhootFlow** «Iniciar sesión con PhootFlow» (ID-07, PKCE con el navegador). La función `licencias` (acción con
   cuenta) devuelve el token v2. El Shell abre los entornos de la familia y LIBRARY/ACADEMY.
5. **Trabajar con sus archivos.** Nada de lo local cambia ni se limita.
6. **Ver los workspaces** en «Espacios» con su estado (`18_WORKSPACE_MONETIZATION.md` §4) y el enlace «Ver planes ›»
   (web) o «Cuenta y licencia ›» (Ajustes).
7. **Contratar PAID** o un workspace en la web (Stripe Checkout, PROPOSED). La contratación PAID se añade a **la misma
   licencia**. El token siguiente lleva los derechos nuevos; `refresh_rights` los aplica en ≤ 10 min, o al pulsar
   «Comprobar ahora».
8. **Cambiar de familia FREE** en «Mi cuenta» o en Ajustes › Cuenta y licencia: termina la contratación FREE anterior
   y crea otra (función SQL, `historial`).

### 2.4 Prueba de 14 días con el freemium

Hoy (D-74) la prueba da PF-ALL 14 días y al acabar «la app pide comprar». Con FREE, eso dejaría sin nada a alguien
que puede usar PhootFlow gratis. Propuesta FI-09: la prueba pasa a ser **de PAID**. Da 14 días de concesiones con los
workspaces de PF-ALL PAID **encima** de su FREE, y al acabar vuelve a su FREE sin perder nada. Sigue siendo una por
cuenta y por equipo (tabla `pruebas`).

### 2.5 Servicios con coste y cuotas

Hoy no hay ninguno (§1.5). Cuando llegue el primero (cómputo en la nube, que D-105 limita a BYOK; almacenamiento de
PhootFlow opcional, D-69; invitados de Cloud, `collab.guests`), se aplica la forma ya reservada: `recursos`, `cuotas`
y `consumos`, con el saldo preguntado aparte del derecho. FREE y PAID se diferencian ahí por su **plan**: una cuota
gratuita pequeña y otra mayor en PAID. Ninguna cuota se crea ahora (D-12: no crear entidades sin uso).

### 2.6 Qué cuesta un usuario gratuito (estimación, a comprobar antes de abrir)

| Concepto | Por equipo y mes | Con 10.000 gratuitos | Con 100.000 gratuitos |
|---|---|---|---|
| Comprobación de licencia (6 h, hoy) | ≈ 150 invocaciones | 1,5 M (Pro: 2 M incluidas) | 15 M (≈ 13 M de más; ≈ 2 $/M, **sin verificar**) |
| Con FI-04 (FREE: al arrancar y 1 al día) | ≈ 30–60 | 0,3–0,6 M | 3–6 M |
| Cuenta (Auth MAU) | 1 MAU | dentro de Free/Pro | ≈ 0 $ hasta 100.000 en Pro |
| Filas (licencia, contratación, equipos, historial) | pocos KB | ≈ 50 MB | ≈ 500 MB (Pro: 8 GB) |
| Correo de verificación | 1–3 al alta | dentro de Brevo gratuito (300/día, **sin verificar**) | plan de pago de Brevo |

Con FI-04, 100.000 usuarios gratuitos caben en Supabase Pro (25 $/mes) más unos pocos dólares de invocaciones. El
salto a Pro ya está decidido con el primer cliente de pago (D-70). Las cifras salen de `PHOOTFLOW_ESCALA.md` y
`registro_errores.md` §8.5 y hay que volver a comprobarlas en supabase.com/pricing antes de desplegar.

## 3. Riesgos

| Riesgo | Mitigación |
|---|---|
| Abuso: cuentas falsas para muchas licencias FREE | No da nada que no tenga ya FREE; Turnstile (ID-13); una licencia gratuita por cuenta; prueba de PAID una por equipo |
| Instalación «source»: el código se puede leer y saltar | Igual que hoy con la licencia entera (`modelo_comercial.md` §3.6). FREE lo vuelve casi irrelevante para los entornos; los workspaces se protegen igual que hoy |
| Que FREE se perciba como demo | Los 7 entornos completos; ningún límite local; los mensajes no dicen nunca que un entorno sea de pago (`18_WORKSPACE_MONETIZATION.md` §4) |
| Comprobaciones de licencia de millones de equipos | FI-04 (menos comprobaciones en FREE) y el salto a Pro ya decidido |
| Versiones < 0.12.3 con un token FREE abrirían todo | La regla 426 `actualizar` ya cubre licencias sin todos los entornos; las cuentas solo existen en versiones nuevas |
