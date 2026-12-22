# 18 · Migración y despliegue

Estado: **propuesta**. Nada de esto se ha ejecutado. Cada paso que toca Supabase o una licencia real necesita el sí
de David en ese momento. Primero va siempre al proyecto `phootflow-pruebas` (D-82).

## 1. Situación de partida (de los documentos; no se ha vuelto a consultar la base)

- Licencias reales (15/12/2026): 5. Son 3 de escritorio con PF-ALL `legado` sin fin, 1 `lite` y 1 `pro`.
- Ninguna venta, plan con precio, cuenta ni organización.
- Apps instaladas: ≥ 0.12.3 entienden el token v2; las anteriores reciben 426 si la licencia no da todos los
  entornos.
- Supabase `phootflow` en Free, eu-central-1, con la función `licencias` v4.

## 2. Licencias y usuarios existentes

| Grupo | Qué pasa | Por qué |
|---|---|---|
| Licencias de escritorio actuales (PF-ALL `legado`) | **Nada.** Su composición v1 pasa a llamarse PAID (`modalidad = 'paid'` por defecto en la migración). Siguen sin fin | D-77, FI-10 |
| Lite y Pro (móvil) | Nada; fuera del freemium de escritorio | D-79 |
| Quien tenga una prueba de 14 días en curso cuando se active el freemium | Al acabar, se le ofrece FREE en vez de quedarse sin nada | FI-09 |
| Apps < 0.12.3 con licencia FREE de una familia | 426 `actualizar` (ya existe) | — |
| Apps ≥ 0.12.3 y < la versión con freemium, con licencia FREE | Abren sus entornos. No ven los estados nuevos ni «Empieza gratis», pero funcionan | el token tiene la misma forma |

Las licencias actuales no se tocan, no hace falta escribir a nadie ni se pierde ningún derecho.

## 3. Despliegue del freemium (F2–F3)

1. **En pruebas:**
   - migración `011_freemium` (composiciones y planes FREE, modalidad);
   - función `licencias` con `modalidades` y `hasta` por modalidad;
   - función `tienda` con `gratis_*`;
   - app con «Empieza gratis».

   Pruebas de §Criterios F2.
2. **Comprobar en pruebas** que una licencia `legado` copiada de producción da los mismos `derechos` antes y después
   (mismo `resolve`). Es la prueba de que no se rompe nada.
3. **Producción, con el sí de David:** migración, luego la función (responde igual a todo lo de antes) y luego la app
   publicada con el actualizador. El orden es el mismo que se usó en la fase 7 del modelo comercial.
4. **Abrir el alta gratuita en la web** cuando estén IDENTITY (004/005) y L2. Hasta entonces, las composiciones FREE
   existen pero nadie las puede contratar (sin plan activo).
5. **Comunicación:**
   - página de precios con «Gratis» por familia y lo que añade PAID;
   - Academy: guía «Tu familia y cómo cambiarla»;
   - en el programa, el texto de §4 de monetización.

### Vuelta atrás

- Migración: `011_freemium_down.sql` (quita columnas y filas FREE). Solo se puede si no hay contrataciones FREE. Si
  las hay, antes se pasan a `terminada` con motivo.
- Función: la versión anterior sigue sirviendo (ignora la modalidad, así que trataría FREE como PAID sin workspaces).
  Hay que desplegarla **solo** después de desactivar el plan gratuito.
- App: el actualizador puede volver a la versión anterior.

## 4. Despliegue de INSIGHTS

1. **F4 + F5a (local):** la app pregunta y resume en disco, sin red. Se puede publicar sin revisión jurídica **solo
   si** el texto dice que todavía no se envía nada. Recomendación: no mostrar el diálogo hasta que exista el envío,
   y usar F5a solo en los equipos de David y en el selftest.
2. **FI-23 B («Lanzar y revisar»):** antes del primer envío, texto del diálogo, política de privacidad publicada y
   entrada en el registro de actividades. La revisión del asesor y la EIPD breve van después, cuanto antes.
   ⚠ Riesgo RGPD aceptado por David.
3. **F5b en pruebas:** esquema, función, purga, carga simulada (el gasto se pregunta antes, D-61).
4. **Producción:**
   - migración `0xx_insights`;
   - función `insights`;
   - app que **pregunta** (texto 1.0).

   Primero, solo el canal `dev`/`source` de David durante 2 semanas; después, todos.
5. **F6 y F7** cuando exista el backoffice (o la pestaña provisional).

### Vuelta atrás

- Botón de emergencia: `insights.config.aceptar = false`. La función responde 503 y los programas guardan su cola
  hasta 14 días y luego la borran. No hace falta publicar una app.
- Borrar todo: `0xx_insights_down.sql` borra el esquema. La evidencia de consentimientos se exporta antes, porque
  hay que conservarla ⚖.

## 5. Coste por etapa (resumen, sin verificar precios)

| Etapa | Usuarios | Supabase | Correo | Total fijo |
|---|---|---|---|---|
| Hoy | pruebas | Free | — | 0 € |
| Freemium abierto, < 2.000 activos | gratuitos y algún PAID | Pro desde el primer pago (D-70) | Brevo gratuito | ≈ 25 $/mes |
| 20.000 activos | — | Pro, dentro de lo incluido con FI-04 | Brevo de pago (tramo bajo) | ≈ 25–60 $/mes |
| 100.000 activos | — | Pro + invocaciones de más (FI-04) + disco | Brevo según volumen | ≈ 60–150 $/mes **(a verificar)** |

Supuestos:
- Las cifras salen de `PHOOTFLOW_ESCALA.md` y `registro_errores.md` §8.5.
- Se vuelven a comprobar antes de cada salto.
- Los costes de IDENTITY (MAU por encima de 100.000) y los de COLLABORATION (invitados) están en sus documentos.

## 6. Coordinación con otras sesiones

| Sesión o dueño | Qué necesita de esta propuesta |
|---|---|
| Modelo comercial (LICENSING) | FI-01, FI-02, FI-04, FI-06, FI-09 y FI-10 → migración, `derechos.py`/`.ts`, función `licencias`, `tienda` |
| Licencias web | alta gratuita en `cuenta.phootflow.com`, página de precios Free/Paid, la prueba nueva |
| IDENTITY | nada nuevo; el freemium depende de 004 y 005 |
| Registro de errores | FI-14: un solo permiso «Diagnóstico» y la tarjeta común en Ajustes › Privacidad |
| Ajustes / estilo común | FI-11: estados, enlaces y la tarjeta de Privacidad |
| Backoffice | módulo `insights` de la función `admin`, permisos `insights.*`, rol `producto` |
| PROMPT 19 (IA) | FI-20 B: la lectura con IA de los informes, solo sobre agregados (contrato en `18_AUTOMATED_PRODUCT_INSIGHTS.md` §3) |
