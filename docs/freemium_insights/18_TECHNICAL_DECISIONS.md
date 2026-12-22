# 18 · Decisiones técnicas (FI-01…FI-24 = D-135…D-158)

Estado: **todas aprobadas por David el 22/12/2026**, una a una, por la sesión coordinadora. En el registro
(`docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`) van como «Aprobada por David (22/12/2026)». FI-nn = D-(134 + nn).
Cada apartado conserva las opciones y la recomendación que se le presentaron y añade la decisión con sus palabras.

Eligió la recomendación salvo en tres: **FI-13** (B: la pregunta va en la bienvenida), **FI-20** (A como base y la B
también diseñada) y **FI-23** (B: lanzar el envío y revisar después, con riesgo RGPD). En FI-04, FI-05 y FI-14 cambió
de opinión antes de quedarse con la recomendada.

---

## Freemium y licencias

### FI-01 (D-135) · Cómo se representan FREE y PAID
**Decisión de David (22/12/2026):** A, modalidad `free|paid` en `composiciones` y `planes`. «A - modalidad»

**Contexto.** El prompt pide cinco familias con dos modalidades, sin productos nuevos ni sistema paralelo. La 003 ya
tiene productos, composiciones versionadas, planes (precio ≥ 0) y contrataciones.
**Opciones.**
- **A.** Modalidad `free|paid` en `composiciones` y `planes` (migración nueva). Una contratación FREE es una más. Fuera
  de eso, `resolve` no cambia.
- **B.** Cinco productos nuevos `PF-*-FREE`. No necesita columnas, pero duplica catálogo, compatibilidades y avisos, y
  va contra el prompt.
- **C.** FREE sin contratación: concesiones de entornos al registrarse. No guarda qué familia se eligió y mezcla
  cortesías con producto.

**Recomendación: A.** Consecuencias: migración `011_freemium` (o el número que toque),
`current_composition(…, modalidad)` y paridad en `derechos.ts`. Detalle en `18_LICENSE_MODEL_CHANGES.md`.

### FI-02 (D-136) · Qué abre cada familia FREE, y PF-ALL FREE
**Decisión de David (22/12/2026):** A. PF-ALL FREE da los 7 entornos; la familia es solo el punto de partida. «A»

**Contexto.** Si PF-ALL FREE da los 7 entornos, las otras familias FREE no limitan nada en la práctica.
**Opciones.**
- **A.** Las cinco FREE existen y PF-ALL FREE da los 7. La familia es el punto de partida y se cambia cuando se quiera.
- **B.** PF-ALL solo en PAID; hay cuatro FREE, cada una con sus entornos. Cambiar de familia FREE, libre.
- **C.** Como B, pero cambiar de familia FREE solo una vez cada 30 días.

**Recomendación: A.** Es lo que pide el prompt (los 7 entornos gratis, cobrar por especialización). B y C crean una
barrera en los entornos, que es justo lo que se quiere quitar. Consecuencia: la familia en FREE sirve para orientar
(qué se ve primero, guías, ofertas de PAID) y para INSIGHTS.

### FI-03 (D-137) · Cómo se consigue el FREE
**Decisión de David (22/12/2026):** A, con cuenta de IDENTITY. «A»

**Contexto.** Hoy PhootFlow no arranca sin una licencia válida. IDENTITY está aprobado pero no tiene código.
**Opciones.**
- **A.** Cuenta de IDENTITY obligatoria: alta en la web o desde el programa, elegir familia, «Iniciar sesión con
  PhootFlow».
- **B.** Clave gratuita por correo, sin cuenta: un formulario la envía con Brevo.
- **C.** Modo gratuito local sin servidor: arranca sin licencia, con los entornos de la familia elegida y sin token.

**Recomendación: A.** Es lo que pide el prompt («registrarse»), reutiliza la tienda y la prueba ya diseñadas y deja
un solo camino. **Consecuencia: el freemium queda bloqueado hasta IDENTITY (004) y L2.** C sería más barato, pero
cualquiera podría abrir todos los entornos editando el programa en modo «source», y no hay registros que medir.

### FI-04 (D-138) · Comprobación del token FREE
**Decisión de David (22/12/2026):** **B**, una comprobación al día y 30 días sin conexión (primero dijo A; después «FI-04 - cambiala a la B»).

**Contexto.** Hoy son 7 días sin conexión y una comprobación cada 6 h (unas 150 invocaciones al mes por equipo). Es
lo que más cuesta del gratis cuando hay muchos usuarios.
**Opciones.**
- **A.** Igual que PAID: 7 días y cada 6 h.
- **B.** FREE: 30 días sin conexión, una comprobación al arrancar y otra al día (unas 30–60 al mes).
- **C.** FREE sin caducidad.

**Recomendación: B.** Divide por 3–5 el coste y no se pierde nada, porque FREE no abre nada que se pueda revocar por
impago. C impediría cambiar de familia o pasar a PAID sin conexión manual.

### FI-05 (D-139) · Qué entra en el FREE
**Decisión de David (22/12/2026):** A, todo lo local, también la IA local (primero dijo «mejor B»; después «FI-05 - cambia a la A»).

**Opciones.**
- **A.** Todo lo local (motores, IA local, exportar, LIBRARY, ACADEMY y las funciones `ai.*` y `production.preflight`).
  Fuera quedan los workspaces y, cuando existan, los servicios con coste por cuota.
- **B.** Lo mismo, pero sin IA pesada (Real-ESRGAN, GFPGAN) en FREE.
- **C.** Límites de uso local (número de exportaciones, fotos por sesión).

**Recomendación: A.** Lo local no nos cuesta nada y el prompt pide que no sea una demo. Las funciones no se comprueban
en la app (D-118), así que B obligaría a añadir comprobaciones nuevas. Los invitados de Cloud (`collab.guests`) se
deciden con su cuota cuando exista Cloud.

### FI-06 (D-140) · ¿Un workspace sobre una familia FREE?
**Decisión de David (22/12/2026):** A, un workspace solo sobre una familia PAID. «FI-06 - A»

**Opciones.**
- **A.** No. Un workspace añadido solo se apoya en una familia PAID compatible; sobre FREE queda latente.
- **B.** Sí. Un workspace se puede comprar sobre FREE; PAID solo añade lo incluido.

**Recomendación: A** («reservado a las modalidades de pago», prompt §4). Consecuencia: un cambio de una línea en
`resolve` (el apoyo exige `paid`), con paridad.

### FI-07 (D-141) · Qué incluye cada familia PAID
**Decisión de David (22/12/2026):** A, sin cambios hasta los precios. «A»

**Contexto.** Con las composiciones de hoy, PF-DES, PF-FSH y PF-CRV en PAID solo dan lo mismo que FREE más las
funciones. PF-PHO incluye PORTRAIT y PF-ALL incluye 10 workspaces.
**Opciones.**
- **A.** No cambiar ahora. Decidirlo con los precios (D-84), antes de abrir la venta.
- **B.** Cada PAID incluye un workspace de su oficio (p. ej. DES y CRV → BRAND; FSH → DTF).
- **C.** PAID es solo la llave para añadidos.

**Recomendación: A.** Sin precios es inventar paquetes. ENGRAVING (sin inclusión ni compatibilidad) entra en esta
misma decisión.

### FI-08 (D-142) · Workspaces planificados
**Decisión de David (22/12/2026):** A, «Próximamente» con «Me interesa». «A»

**Opciones.**
- **A.** Sin derecho ni venta hasta que exista su vista. Se ven como «Próximamente» con «Me interesa».
- **B.** Reservar ya sus derechos en una migración.

**Recomendación: A** (D-12: no crear entidades sin uso). «Me interesa» mide interés solo con el permiso de
Investigación.

### FI-09 (D-143) · La prueba de 14 días (D-74) con FREE
**Decisión de David (22/12/2026):** A, 14 días de PAID y después vuelve a FREE; modifica D-74. «14 días de PAID»

**Contexto.** Hoy, al acabar la prueba, «la app pide comprar».
**Opciones.**
- **A.** Prueba de PAID: 14 días con los workspaces de PF-ALL PAID encima de su FREE; al acabar, sigue en FREE.
- **B.** Se queda como está (PF-ALL 14 días y después nada).
- **C.** Quitar la prueba.

**Recomendación: A.** B deja sin nada a alguien que podría usar PhootFlow gratis. Sigue siendo una por cuenta y por
equipo. **Modifica D-74** (en el contenido, no en el límite).

### FI-10 (D-144) · Licencias actuales
**Decisión de David (22/12/2026):** A, PF-ALL `legado` cuenta como PAID. «A»

**Recomendación:** siguen con PF-ALL `legado` sin fin, que en el modelo nuevo es PAID (D-77 sin cambios). Alternativa:
pasarlas a PF-ALL FREE + PAID con fin (no recomendado: quita lo que se les dio).

### FI-11 (D-145) · Estados en la interfaz
**Decisión de David (22/12/2026):** A, cinco estados. «A»

**Opciones.**
- **A.** Cinco estados (entorno disponible o «de otra familia, gratis»; workspace disponible, de pago, no a la venta;
  en desarrollo; próximamente), cada uno con su enlace («Ver planes ›», «Cuenta y licencia ›», «Me interesa»).
- **B.** Los tres de hoy, con mejores textos.

**Recomendación: A**, con la regla de que un entorno principal nunca lleva candado ni la palabra «pago». Detalle en
`18_WORKSPACE_MONETIZATION.md` §4.

## Consentimiento y privacidad

### FI-12 (D-146) · Base jurídica de INSIGHTS ⚖
**Decisión de David (22/12/2026):** A, consentimiento en las cuatro categorías. «A»

**Opciones.**
- **A.** Consentimiento en las cuatro categorías.
- **B.** Interés legítimo para la estadística agregada y consentimiento para recorridos e investigación.

**Recomendación: A.** Es lo que pide el prompt («voluntaria») y el acceso al equipo probablemente cae en el art. 22.2
LSSI. Lo confirma el asesor.

### FI-13 (D-147) · Cuándo y cómo se pregunta
**Decisión de David (22/12/2026):** **B**: se pregunta en la **bienvenida**, la primera vez que se abre PhootFlow. Se mantiene: todo apagado, botones del mismo peso y se cambia en Ajustes › Privacidad. «B, en la bienvenida»

**Recomendación:** cuatro permisos, todos apagados, una sola pregunta al acabar la primera sesión de trabajo, tres
botones de igual peso («Compartir todo / Elegir… / No compartir»). Si dice no, no se vuelve a preguntar salvo que
cambie la finalidad. Alternativas: preguntar en el primer arranque (antes de conocer el programa), o no preguntar y
dejarlo solo en Ajustes (casi nadie lo activaría).

### FI-14 (D-148) · INSIGHTS y el registro de errores
**Decisión de David (22/12/2026):** A, el mismo interruptor que los errores (primero dijo C; después «FI-14 (D-148) - mejor la A»).

**Opciones.**
- **A.** «Diagnóstico» usa el mismo interruptor que el envío de errores (D-85). INSIGHTS solo añade métricas de
  rendimiento sin pila, y los ids de los dos sistemas están separados.
- **B.** Dos permisos distintos (errores e INSIGHTS-diagnóstico).
- **C.** Unir los dos sistemas.

**Recomendación: A.** El usuario ve un solo «Diagnóstico». No se duplica ningún flujo. D-85 no cambia (en el primer
fallo se pregunta si aún no hay respuesta).

### FI-15 (D-149) · Identificador
**Decisión de David (22/12/2026):** A. «A»

**Opciones.**
- **A.** Id aleatorio propio por instalación, regenerable, no derivado de nada.
- **B.** Derivado de la cuenta (permite unir varios equipos de la misma persona).
- **C.** Sin id (no hay activos, retención ni borrado).

**Recomendación: A** (como D-88).

### FI-16 (D-150) · Procesado
**Decisión de David (22/12/2026):** A, lote diario. «A, lote diario»

**Opciones.**
- **A.** Resumen en el cliente y un lote al día. La ingesta suma contadores y no guarda eventos crudos.
- **B.** Eventos crudos y agregación nocturna.
- **C.** Proveedor externo (PostHog UE, Matomo alojado).

**Recomendación: A.** Es lo más barato y lo más privado. B multiplica por 100 el almacenamiento. C sería un tercero con
nuestros usuarios y va contra «sistema propio». Coste de A: no se puede reprocesar el pasado.

### FI-17 (D-151) · Dónde se guarda
**Decisión de David (22/12/2026):** A, en el mismo Supabase. «A, en el mismo Supabase»

**Opciones.**
- **A.** Esquema `insights` en el proyecto central actual. Se pasa a un proyecto propio cuando ocupe más del 50 % de
  una cuota.
- **B.** Proyecto de Supabase aparte desde el principio. En Free caben 2 proyectos y ya están `phootflow` y
  `phootflow-pruebas`, así que costaría 25 $/mes o más.
- **C.** Almacén analítico externo (ClickHouse, BigQuery).

**Recomendación: A**, como el registro de errores. El esquema se puede mover sin tocar licencias.

### FI-18 (D-152) · Conservación ⚖
**Decisión de David (22/12/2026):** A, 13 y 25 meses. «13 y 25 meses»

**Recomendación:**
- por instalación: 13 meses;
- contadores diarios: 25 meses, y después resúmenes mensuales sin id y sin límite;
- lotes: 7 días;
- consentimientos: mientras existan datos de ese id + 3 años.

Alternativa más corta: 6 meses por id, 13 meses los diarios.

## Panel e informes

### FI-19 (D-153) · Dónde va el panel
**Decisión de David (22/12/2026):** A, en el backoffice. «En el backoffice»

**Opciones.**
- **A.** Sección «Insights» del backoffice único (D-93), con los permisos `insights.*` y el umbral de 10.
- **B.** Una web propia.
- **C.** Herramienta de BI (Metabase) conectada a Postgres.

**Recomendación: A.** Mientras no exista el backoffice, una pestaña de solo lectura en `admin_licencias_gui.py`, como
D-92.

### FI-20 (D-154) · Informes automáticos e IA
**Decisión de David (22/12/2026):** **A como base y la B también planteada**: reglas deterministas primero y, diseñada desde ya, la IA que interpreta solo los agregados, enlazada con el PROMPT 19 (`18_AUTOMATED_PRODUCT_INSIGHTS.md` §3). «A como base pero plantear la B también»

**Opciones.**
- **A.** Reglas deterministas semanales ahora. IA después, solo sobre agregados y según el PROMPT 19.
- **B.** IA desde el principio.
- **C.** Sin informes, solo panel.

**Recomendación: A.**

### FI-21 (D-155) · Free/Paid en INSIGHTS sin vigilancia
**Decisión de David (22/12/2026):** A, sin cruzar personas. «A, sin cruzar personas»

**Recomendación:**
- familia y modalidad como atributos del lote;
- registros y conversiones solo como totales agregados de LICENSING;
- nunca se unen ids de INSIGHTS con licencias, cuentas o pagos;
- ningún dato de INSIGHTS decide nada sobre una persona.

Alternativa: unir por cuenta para medir conversión individual (no recomendada: es seguimiento de personas).

### FI-22 (D-156) · Web y landing
**Decisión de David (22/12/2026):** A, el mismo sistema. «A, mismo sistema»

**Recomendación:**
- web de cuenta y PWA con el mismo catálogo, permiso y resumen, sin herramientas de terceros;
- landing `phootflow.com` sin ninguna medición hasta la revisión jurídica.

Después, si el asesor lo aprueba, Cloudflare Web Analytics, que funciona sin cookies. Alternativa: Plausible o
similar (de pago y tercero).

### FI-23 (D-157) · Revisión jurídica y EIPD antes de enviar ⚖
**Decisión de David (22/12/2026):** **B**: se lanza el envío y la revisión del asesor, la EIPD y el registro de actividades van después. «Lanzar y revisar». ⚠ **Riesgo RGPD aceptado por David (FI-23 B):** la información al usuario (art. 13: el texto del diálogo y la política de privacidad) y la entrada en el registro de actividades (art. 30) deberían existir desde el **primer** envío; se recomienda hacer la revisión del asesor cuanto antes.

**Recomendación:**
- no enviar nada hasta que el asesor revise los textos, la base, los plazos y los encargados (la lista está en
  `18_CONSENT_AND_PRIVACY_SPECIFICATION.md` §9);
- hacer una EIPD breve y voluntaria;
- añadir la entrada al registro de actividades;
- juntarlo con D-84 y D-90 para hacer una sola revisión.

Alternativa: lanzar el envío solo con el texto propio (no recomendado).

## Orden

### FI-24 (D-158) · Cuándo entra en el plan
**Decisión de David (22/12/2026):** A, el freemium antes que el envío de INSIGHTS. «A, freemium antes»

**Opciones.**
- **A.** Después de terminar los 7 módulos y LIBRARY (regla vigente), en este orden:
  1. INSIGHTS solo en local (consentimiento, SDK y resumen en disco, sin red; ayuda ya a ver uso en los equipos de
     prueba).
  2. Freemium, cuando estén IDENTITY y L2.
  3. Envío de INSIGHTS, tras FI-23.
  4. Panel.
  5. Informes.
- **B.** Freemium antes que todo lo demás.
- **C.** INSIGHTS completo antes del freemium, para medir el lanzamiento desde el primer día.

**Recomendación: A.** Si David quiere medir el lanzamiento del freemium, el envío (paso 3) tiene que estar listo
**antes** que el paso 2. Es la variante A+C: el mismo orden, con la revisión jurídica adelantada.
