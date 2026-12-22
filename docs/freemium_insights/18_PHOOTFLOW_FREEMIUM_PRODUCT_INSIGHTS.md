# 18 · PHOOTFLOW FREEMIUM & PRODUCT INSIGHTS — documento principal

Estado: **diseño aprobado, sin implementar** (PROMPT 18, 22/12/2026). Solo documentos: no se ha tocado código, base
de datos, migraciones, licencias reales ni producción. David aprobó las 24 decisiones FI-01…FI-24 el 22/12/2026
(D-135…D-158 del registro, `docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`; detalle en `18_TECHNICAL_DECISIONS.md`).
Cambios sobre lo recomendado: la pregunta de privacidad va en la bienvenida (FI-13 B), la IA de los informes queda
diseñada además de las reglas (FI-20 A + B) y el envío se lanza antes de la revisión jurídica (FI-23 B).

Los documentos 15 (IDENTITY), 16 (COLLABORATION) y 17 (AI TO PRODUCTION) están en `PhootFlow Capture Live/docs/`,
una carpeta fuera de git. Esta serie va en el repositorio (`docs/freemium_insights/`) para que quede versionada junto
a `docs/modelo_comercial.md`, `docs/licencias_web.md` y `docs/registro_errores.md`, de los que depende.

## 0. Resumen para David

1. **La base ya sirve.** El catálogo de 003 (productos, composiciones versionadas, planes, contrataciones,
   concesiones) y `derechos.resolve` pueden representar FREE y PAID **sin un segundo sistema**. Hace falta una
   columna de modalidad en composiciones y planes y un cambio pequeño en `resolve`: un workspace solo se apoya en un
   producto PAID. Las dos cosas van en una migración nueva, nunca en la 003 (FI-01, FI-06).
2. **Lo que impide hoy el gratis no es el catálogo, es la puerta de entrada.** Sin clave, PhootFlow no arranca
   (`license.ensure()`). Para que alguien empiece sin pagar hace falta una licencia gratuita, y para eso hace falta
   **IDENTITY** (cuentas), que está aprobado pero sin código (FI-03). El freemium va **detrás** de IDENTITY y de L2 de
   licencias web.
3. **Gratis de verdad es barato porque todo es local.** La IA (Real-ESRGAN, GFPGAN, CLIP, YOLOX…) corre en el equipo
   del usuario, los modelos se bajan de HuggingFace, GitHub o Google, Drive usa el proyecto de Google del propio
   usuario y la regla 0 dice que no alojamos archivos. Lo único que pagamos por cada usuario gratuito es su cuenta y
   las comprobaciones de licencia en Supabase: unos 150 avisos al mes por equipo hoy, que en FREE se pueden bajar a
   unos 30–60 (FI-04).
4. **Los Workspaces cobran.** 11 de los 18 tienen código («en desarrollo») y 7 están planificados. Ninguno se vende
   todavía. Se mantiene la regla actual: un workspace se contrata como añadido de una familia **PAID** compatible
   (`workspace_compatibles`) o viene incluido en su composición (PF-PHO incluye PORTRAIT y PF-ALL incluye todos salvo
   ENGRAVING).
5. **PHOOTFLOW INSIGHTS no existe.** No hay ni una línea de telemetría, analítica ni registro de errores en código
   (el registro de errores está aprobado y diseñado, pero sin construir). La propuesta:
   - el programa **resume en local** lo que pasó cada día y envía **un lote al día**, solo con permiso;
   - la función `insights` lo suma en contadores **sin guardar eventos crudos**;
   - todo va en un esquema `insights` del proyecto de Supabase actual, como el de errores;
   - el panel vive en el **backoffice único** `admin.phootflow.com`.

   Insights añade unas 30 peticiones al mes por equipo: con licencias y errores, el plan gratuito de Supabase da
   para unos 2.000 equipos activos. Las cifras están en `18_PRODUCT_INSIGHTS_ARCHITECTURE.md` §6.
6. **Privacidad.**
   - Hay cuatro permisos separados (uso, diagnóstico, recorridos e investigación), todos apagados por defecto. El
     programa funciona igual se diga sí o no.
   - Cada instalación tiene un id aleatorio que no se cruza con la licencia ni con la cuenta.
   - Nunca se envían nombres de archivo, rutas, texto escrito, imágenes, clientes ni prompts.
   - No está validado jurídicamente. David eligió lanzar el envío y revisar después (FI-23 B): la revisión del
     asesor, la EIPD y el registro van detrás. ⚠ Riesgo RGPD: la información al usuario y el registro de
     actividades deberían estar desde el primer envío, y conviene hacer pronto la revisión del asesor.
7. **Orden aprobado (FI-24).** Primero se terminan los 7 módulos y LIBRARY (regla vigente). Después, en este orden:
   - Insights solo en local: consentimiento y SDK que escribe en disco, sin red.
   - El freemium, con IDENTITY.
   - El envío de Insights (la revisión jurídica va después, FI-23 B).
   - El panel y los informes automáticos.

## 1. Conceptos (no se mezclan)

| Concepto | Qué es en PhootFlow | Dónde vive |
|---|---|---|
| **Entorno** | Uno de los 7 módulos: EVENTS, STUDIO, EDITS, GRAPHICS, VECTOR, FASHION, FLOW | `derechos.ENVIRONMENTS`, `Shell` |
| **LIBRARY / ACADEMY** | Capas transversales; nunca se condicionan (no tienen derecho) | `library/`, `academy/` |
| **Workspace** | Especialización sobre los entornos (TATTOO, DTF…): 18 en el catálogo | `workspaces/registry.py`, `workspaces/catalog.py` |
| **Producto** | Fila del catálogo: 5 familias `PF-*` y los workspaces `WS-*` (y `SV-*` para servicios, reservado) | tabla `productos`, `derechos.CATALOGO_V1` |
| **Modalidad** (nuevo) | FREE o PAID de una familia; atributo de la composición y del plan, **no** un producto nuevo | propuesta FI-01 |
| **Licencia** | Fila de `licencias`: titular (clave hoy; cuenta u organización mañana), equipos, días sin conexión | 001/002, `license.py` |
| **Contratación** | Licencia × producto × composición (× plan): estado y fechas | tabla `contrataciones` |
| **FeatureGrant** | Un derecho: `environment.*.access`, `workspace.*.access`, funciones (`ai.enhance`…) | tabla `derechos`, `derechos.GRANTS`, `entitlements.py` |
| **Cuota / crédito** | Límite de consumo de un servicio con coste. **No existe** (no hay consumo que medir) | forma reservada en `modelo_comercial.md` §3.5 |
| **Permiso de colaboración** | Qué puede hacer una persona con algo compartido (no es un derecho comercial) | `collab/roles`, `collab/policy` |

Los **Workflows** no son un elemento comercial y no aparecen en esta propuesta. La palabra `workflows` del catálogo
de workspaces son las secciones de cada espacio y no se venden por separado.

## 2. Qué se propone (mapa de documentos)

| Documento | Contenido |
|---|---|
| `18_FREEMIUM_ARCHITECTURE.md` | Auditoría (§13 del prompt) y arquitectura freemium sobre el catálogo actual |
| `18_LICENSE_MODEL_CHANGES.md` | Cambios exactos en tablas, `resolve`, token, `license.py`, administración |
| `18_WORKSPACE_MONETIZATION.md` | Los 18 workspaces, su estado real, derechos, inclusión y compatibilidad; estados en la interfaz |
| `18_PRODUCT_INSIGHTS_ARCHITECTURE.md` | Las 8 piezas de INSIGHTS, qué existe, flujo, coste |
| `18_TELEMETRY_EVENT_CATALOG.md` | Catálogo de eventos versionado, campos permitidos, lo prohibido |
| `18_CONSENT_AND_PRIVACY_SPECIFICATION.md` | Consentimiento, textos, retirada, derechos, RGPD/LSSI, EIPD |
| `18_ANALYTICS_DATA_MODEL.md` | Archivos locales y esquema `insights` propuesto |
| `18_ANALYTICS_API_CONTRACTS.md` | Función `insights` (lote, consentimiento, olvidar) y funciones del backoffice |
| `18_INSIGHTS_DASHBOARD_SPECIFICATION.md` | Panel privado: 7 áreas, métricas y umbrales |
| `18_AUTOMATED_PRODUCT_INSIGHTS.md` | Informes automáticos: reglas, formato observado/tendencia/hipótesis/recomendación, IA |
| `18_TECHNICAL_DECISIONS.md` | FI-01…FI-24 (D-135…D-158), opciones y recomendación |
| `18_IMPLEMENTATION_ROADMAP.md` | Fases 1–8, dependencias, riesgos y criterios de aceptación |
| `18_MIGRATION_AND_ROLLOUT_PLAN.md` | Paso de licencias y usuarios actuales, despliegue y vuelta atrás |

## 3. Principios

1. **Una sola arquitectura de licencias.** Mismo catálogo, mismo `resolve`, mismo token v2 y mismo emisor (la
   función `licencias`). FREE es una contratación como las demás. No hay una segunda tabla de usuarios: las
   personas son `auth.users` de IDENTITY (D-22). Tampoco hay un segundo juego de derechos.
2. **No se recorta lo local.** Lo que corre en el equipo del usuario no cuesta nada y no se limita: abrir, importar,
   motores, exportar, IA local, LIBRARY y ACADEMY (`modelo_comercial.md` §3.4, D-12). Se cobra por
   **especialización** (workspaces) y, cuando existan, por **servicios con coste** mediante cuotas.
3. **Lo que no se mide no se infiere.** INSIGHTS cuenta lo que pasa. No deduce perfiles ni intenciones. «Me
   interesa» es una señal explícita y nunca se presenta como demanda real.
4. **Sin vigilancia.** Ningún dato de INSIGHTS decide qué puede hacer una persona, su precio ni su soporte. No se
   cruza con licencias ni con pagos individuales.
5. **Ajustes siempre a mano.** Cada aviso nuevo (familia, modalidad, workspace bloqueado, permisos de INSIGHTS)
   lleva su enlace «Cambiar en Ajustes ›» (`settings_link.link`). Los textos van por `SL.tr()` y los colores salen
   de `theme.py`, así que el inglés y el tema claro quedan preparados sin implementarlos.

## 4. Lo que **no** cambia

- La migración 003 y la tabla `ajustes` (clave de firma). No se tocan.
- El formato del token (v2) y su verificación en Python puro de `license.py`.
- Las licencias actuales: siguen con PF-ALL `legado` sin fin (D-77). En el modelo nuevo son PAID.
- Lo aprobado en licencias web (Stripe, gracia de 14 días, prueba de 14 días, mínimo 2 asientos, 7 días sin
  conexión con cuenta) y en el registro de errores (D-85…D-94). Donde FREE pide matizar algo, es una pregunta nueva
  (FI-04, FI-09, FI-14), nunca un cambio implícito.
- La regla 0 (D-49): ningún archivo de cliente en nuestros servidores. INSIGHTS no sube contenido.
