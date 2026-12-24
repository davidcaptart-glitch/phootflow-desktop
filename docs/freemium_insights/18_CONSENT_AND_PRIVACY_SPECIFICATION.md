# 18 · Consentimiento y privacidad de INSIGHTS

Estado: **propuesta técnica. No es asesoramiento jurídico ni está validada.** Todo lo que lleva ⚖ necesita la
revisión del asesor de David y del responsable de protección de datos. David decidió (FI-23 B, 22/12/2026) lanzar el
envío y hacer después la revisión, la EIPD y el registro. ⚠ **Riesgo RGPD aceptado por David (FI-23 B):** la información al usuario (art. 13: el texto del diálogo y la política de privacidad) y la entrada en el registro de actividades (art. 30) deberían existir desde el **primer** envío; se recomienda hacer la revisión del asesor cuanto antes. Esa revisión ya está acordada para el registro
de errores (D-90) y para los textos legales de la venta (D-84); se propone hacerlas a la vez.

## 1. Lo que ya hay

| Pieza | Estado | Dónde |
|---|---|---|
| Ajustes › Privacidad | EXISTING | `app_settings_ui._build_privacy`: «Reconocer caras (Personas y SPORTS)», encendido de fábrica y sin pregunta (D-348), y «Borrar datos de caras…» |
| Casilla «Enviar informes de errores — Próximamente» | PARTIAL (desactivada) | `app_settings_ui.py` ≈1000 |
| Consentimiento de errores (registrar en local siempre; enviar se pregunta en el primer fallo) | PROPOSED, aprobado | D-85, `registro_errores.md` §7 |
| Aceptación de condiciones con versión | PROPOSED | `perfiles.condiciones` (IDENTITY) |
| Consentimientos de personas fotografiadas | EXISTING (otro asunto) | `celebration.model._consent`, SPORTS, PORTRAIT: **no se mezclan** con INSIGHTS |
| Cualquier preferencia de analítica | MISSING | — |

## 2. Principios

1. **Voluntario y separado.** INSIGHTS no es condición de nada: ni del FREE, ni de la prueba, ni del soporte. No se
   pide al aceptar las condiciones, ni junto a comunicaciones comerciales o publicidad (no hay publicidad en
   PhootFlow).
2. **Apagado por defecto.** Sin respuesta = no. Cerrar el diálogo = no.
3. **Granular.** Cuatro permisos (uso, diagnóstico, recorridos, investigación), cada uno con su texto y su interruptor.
4. **Tan fácil retirar como dar** (art. 7.3 RGPD): un interruptor en Ajustes › Privacidad, sin confirmaciones de más.
5. **Por equipo y sin cuenta.** El permiso se guarda en el equipo y va con el id de INSIGHTS. No depende de tener
   cuenta (FREE con cuenta, licencias por clave, versiones antiguas).
6. **Minimización.** Solo lo del catálogo (`18_TELEMETRY_EVENT_CATALOG.md`), en tramos y resumido.

## 3. Cuándo y cómo se pregunta (FI-13)

- **Una vez**, en la **bienvenida**, la primera vez que se abre PhootFlow (decisión de David, FI-13 B: «B, en la
  bienvenida»). Es una tarjeta más de la bienvenida (`shell_welcome`, en las tres vistas A, B y C), no un muro: se
  puede seguir sin contestar, y no contestar = todo apagado.
- Tres botones **del mismo tamaño y peso**: «Compartir todo» · «Elegir…» · «No compartir». Ninguno está
  preseleccionado y los cuatro permisos empiezan apagados. Debajo, el enlace «Cambiar en Ajustes › Privacidad ›»
  (`settings_link`).
- Como se pregunta antes de conocer el programa, el texto explica con ejemplos qué se mide y qué no (§4) y el
  enlace «Qué se envía exactamente ›» enseña un lote de ejemplo.
- «Elegir…» enseña los cuatro interruptores con su texto (§4) y un enlace «Qué se envía exactamente ›» que abre el
  último lote real del equipo (o uno de ejemplo) en un visor de solo lectura.
- Si responde «No compartir» o cierra la ventana, **no se vuelve a preguntar**. Solo se pregunta otra vez si cambia
  la **finalidad** (versión mayor del texto, §4.3). Después siempre está en Ajustes.
- El diálogo del primer fallo del registro de errores (D-85) sigue como está. Si «Diagnóstico» ya está en sí, ese
  diálogo usa la respuesta que ya hay.
- En la web de cuenta y las PWA: el mismo texto y los mismos interruptores en «Mi cuenta › Privacidad» y un aviso no
  bloqueante en la primera visita. Sin cookies de terceros.

## 4. Textos (borrador ⚖, por `SL.tr()`)

### 4.1 Ventana

> **Ayúdanos a mejorar PhootFlow**
> Si quieres, PhootFlow puede enviarnos cada día un resumen de **cómo** se usa el programa: qué herramientas, cuánto
> tardan y dónde fallan. **Nunca** tus fotos, diseños, documentos, nombres de archivos, clientes ni lo que escribes.
> Puedes cambiarlo cuando quieras en Ajustes › Privacidad. PhootFlow funciona igual digas lo que digas.

### 4.2 Los cuatro permisos

| Permiso | Texto |
|---|---|
| **Uso del producto** | Qué entornos y herramientas usas, cuántas veces y si funcionan. Nos dice qué mejorar primero. |
| **Diagnóstico técnico** | Informes de errores (te preguntaremos antes de enviar cada uno, o envíalos solos) y tiempos de arranque, exportación e IA. Nos ayuda a arreglar fallos. |
| **Recorridos** | En qué orden pasas de una herramienta a otra (por ejemplo, de EDITS a GRAPHICS), sin el contenido. Nos dice qué pasos se pueden simplificar. |
| **Investigación** | Qué espacios o funciones te interesan cuando pulsas «Me interesa» o respondes una pregunta de un clic. Nos ayuda a decidir qué hacer después. |

Debajo de los permisos:
- «Id de INSIGHTS: 3f9a…», con los botones «Copiar» y «Generar otro».
- «Ver lo que se ha enviado».
- «Borrar mis datos enviados».
- Enlace a la política de privacidad.

### 4.3 Versiones del texto

`texto_version` = `mayor.menor`. Menor: redacción, mismo alcance (no se vuelve a preguntar). Mayor: una finalidad,
una categoría o un dato nuevo (se vuelve a preguntar **solo** a quien había dicho sí a algo y solo por lo nuevo; lo
que no cambia sigue como estaba).

## 5. Evidencia y registro (FI-12, FI-15)

- **En el equipo:** `%APPDATA%\PhootFlow\insights\permisos.json` = estado actual, y `permisos.jsonl` = cada cambio
  (`cuando`, `texto_version`, `permisos`, `origen`: `ventana|ajustes|web`, `version_app`). Solo se añaden líneas.
- **En el servidor (solo de quien dio algún sí):** `insights.consentimientos` (`18_ANALYTICS_DATA_MODEL.md` §3.5), con
  una fila por cambio (sí, cambio de alcance o retirada), de solo añadir. Se envía **en el momento** del cambio, no
  con el lote. Una negativa sin ningún sí previo **no** se envía: no hay nada que demostrar y no hay base para
  enviarla.
- El lote lleva `permisos` (los activos ese día). La función descarta lo que llegue de una categoría que no esté
  en `permisos` y, si hay un registro de retirada posterior, descarta el lote entero.

## 6. Datos, base jurídica y conservación (⚖)

| Tratamiento | Datos | Base propuesta (⚖) | Conservación propuesta (FI-18) |
|---|---|---|---|
| Estadística de uso | contadores diarios agregados + días activos por id | consentimiento (art. 6.1.a RGPD) y, para acceder al equipo, art. 22.2 LSSI / art. 5.3 ePrivacy | por id: 13 meses; agregados sin id: 25 meses; resúmenes mensuales anónimos: sin límite |
| Diagnóstico | lo de `registro_errores.md` + métricas de rendimiento | consentimiento (D-85) | errores: D-91; rendimiento: como estadística |
| Recorridos | n-gramas y embudos agregados | consentimiento | como estadística |
| Investigación | «Me interesa», respuestas a encuestas | consentimiento | 25 meses agregados |
| Evidencia del consentimiento | id, versión del texto, permisos, fechas | obligación de demostrarlo (art. 7.1) | mientras haya datos con ese id + 3 años ⚖ |
| IP en los registros de Supabase | IP | interés legítimo (seguridad) ⚖ | lo que guarde Supabase (1 día en Free, 7 en Pro); no la guarda INSIGHTS |

Seudonimización y separación:
- **El id de INSIGHTS es aleatorio (128 bits)** y no se deriva de la licencia, la cuenta, el equipo ni el id de
  errores (mismo razonamiento que `registro_errores.md` §6.1).
- **Ninguna tabla lo une a una persona**: INSIGHTS no recibe ni guarda el id de licencia, de cuenta, el correo ni la
  huella. Aun así, el id es un **dato seudonimizado** (con él, el usuario puede pedir sus datos), así que se trata
  como dato personal ⚖.
- **Los contadores agregados por día × versión × familia × modalidad no llevan id.** Se proponen como información
  anónima si cada celda que se **muestra** tiene al menos 10 instalaciones (umbral del panel). ⚖ El asesor debe
  confirmar si los contadores sin id y sin umbral en la base se consideran anónimos.
- Familia y modalidad vienen del token que ya tiene el equipo y van como atributos del lote, nunca la licencia.

Encargados y transferencias ⚖:
- Supabase (proyecto en eu-central-1).
- Cloudflare para las webs.
- Hace falta el contrato de encargado de cada uno (D-84 ya lo pide para la venta) y revisar si hay transferencias
  fuera del EEE en su soporte.

## 7. Retirada y derechos

| Petición | Qué hace el programa | Qué hace el servidor |
|---|---|---|
| Quitar un permiso | deja de emitir esa categoría al momento; borra de la cola local lo de esa categoría | fila de retirada en `consentimientos`; los lotes siguientes no traen esa categoría |
| Quitar todos | apaga el SDK; borra la cola local; conserva el id solo para «Borrar mis datos» | fila de retirada; no acepta más lotes de ese id hasta un sí nuevo |
| «Borrar mis datos enviados» (supresión, art. 17) | envía `olvidar` con el id; después genera otro | borra `instalaciones_mes`, `lotes` y `respuestas` de ese id; **no** puede restar de los contadores agregados ⚖ (se explica en el texto) |
| «Ver lo que se ha enviado» (acceso, art. 15) | enseña los lotes de `enviados\` (últimos 30 días) y el estado de los permisos | `exportar(id)` devuelve lo que hay con ese id |
| «Generar otro id» | id nuevo; el anterior queda sin relación | — |
| Oposición, limitación, portabilidad | por correo con el id (política de privacidad) | el backoffice tiene `olvidar` y `exportar` por id |

## 8. EIPD y otros requisitos (FI-23) ⚖

David eligió **lanzar y revisar** (FI-23 B). Lo de abajo va **después** del primer envío. Aun así, se recomienda tener
desde el primer envío el texto del diálogo y la política de privacidad (información, art. 13) y la entrada en el
registro de actividades (art. 30). La EIPD y la revisión del asesor, cuanto antes. ⚠ Riesgo RGPD aceptado.

- **EIPD (art. 35):** la propuesta es hacer una evaluación **voluntaria y breve** aunque el riesgo parezca bajo (datos
  seudonimizados, agregados y sin categorías especiales). Hay dos motivos. El análisis de «comportamiento y
  recorridos» puede rozar los criterios de la lista de la AEPD (observación sistemática y gran escala si crece). Y
  documentarla cuesta poco y demuestra la responsabilidad proactiva (art. 5.2).
- **Registro de actividades de tratamiento (art. 30):** una entrada «Analítica de producto (INSIGHTS)».
- **Política de privacidad:** sección propia; el diálogo enlaza a ella.
- **Menores:** PhootFlow es para profesionales. INSIGHTS no pregunta edades. La política dice que el programa no se
  dirige a menores ⚖.
- **Lo que nunca se hace con INSIGHTS:**
  - decidir sobre una persona (precio, acceso, soporte);
  - venderlo o cederlo;
  - publicidad;
  - entrenar modelos con datos por id;
  - cruzarlo con licencias, pagos, errores o colaboración.

  Se escribe en la política y en la regla del código (`insights/` no importa `license`, `collab` ni `errores`).

## 9. Puntos para la revisión jurídica (lista para el asesor)

1. Si el art. 22.2 LSSI (art. 5.3 ePrivacy) se aplica a un programa de escritorio que lee su propio uso, y si basta el
   consentimiento de §3.
2. Si los contadores sin id y con umbral de 10 se pueden tratar como anónimos (y conservarse sin límite).
3. Si la evidencia del consentimiento se puede guardar con el id seudónimo (sin identidad real).
4. Si hace falta EIPD obligatoria o vale la voluntaria.
5. Plazos de conservación de §6.
6. Texto de §4 (claridad, «tan fácil retirar como dar», no condicionado).
7. Medición de la landing sin cookies (Cloudflare Web Analytics o ninguna) y la exención de medición de audiencia.
8. Encargados (Supabase, Cloudflare, Brevo) y transferencias.
