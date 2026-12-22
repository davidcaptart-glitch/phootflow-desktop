# 18 · Arquitectura de PHOOTFLOW INSIGHTS

Estado: **propuesta**. **No existe nada de INSIGHTS en el código**. Se ha buscado `telemetr`, `analytic`, `posthog`,
`sentry`, `plausible`, `umami`, `mixpanel`, `excepthook`, `faulthandler`, `logging` y `qInstallMessageHandler` en
PhootFlow, PhootFlow-Mobile y phootflow-web, sin ningún resultado de telemetría. La arquitectura copia la del
**registro de errores** (`docs/registro_errores.md`, D-85…D-94, aprobado y sin construir) para no crear un segundo
camino: función sin estado, esquema propio en el proyecto central, un envío al día, id aleatorio y backoffice único.

## 1. Las ocho piezas del prompt frente a lo que hay

| Pieza | Estado | Qué se reutiliza | Qué falta |
|---|---|---|---|
| 1. TELEMETRY SDK | MISSING | **Fuentes de eventos que ya existen**: `Shell.switch` (puerta única de entornos, `app.py:3291`); `actions/bind.py` (registro de 409 acciones con ids estables); `export_visible.note_exports` (lo exportado); `ai_core/jobs.py` (trabajos con estado, duración y error); ACADEMY `runner._log` (JSONL de recetas); `workspaces/gate` (accesos denegados) | Módulo `insights/` sin Qt (cola local, resumen diario) y los enganches |
| 2. CONSENT MANAGEMENT | MISSING | Ajustes › Privacidad (`app_settings_ui._build_privacy`, con la casilla provisional «Enviar informes de errores — Próximamente») y el diseño de consentimiento de errores (D-85) | Preferencias, textos versionados, evidencia |
| 3. EVENT COLLECTOR API | MISSING | Patrón de la función `errores` (`verify_jwt = false`, `registro_errores.md` §8.1) | Edge Function `insights` |
| 4. VALIDATION & FILTERING | MISSING | Lista blanca de ids = el propio registro de acciones (`actions/registry.py` valida el formato de los ids) | Catálogo de eventos versionado y filtro en el SDK y en la función |
| 5. EVENT PROCESSING | MISSING | Funciones SQL con bloqueo (regla 3 de ESCALA) | `insights.ingerir(jsonb)` |
| 6. ANALYTICS STORAGE | MISSING | Proyecto central de Supabase (Free, D-70), esquema propio como `errores` | Esquema `insights` |
| 7. AGGREGATION ENGINE | MISSING | `pg_cron` (lo propone `registro_errores.md` §8.4) | Vistas y resúmenes mensuales |
| 8. INSIGHTS DASHBOARD | MISSING | Backoffice único `apps/admin` + función `admin` (D-93), sin construir | Sección «Insights» |

**Punto débil de las fuentes.** `actions/bind.run()` solo ve Ctrl+K, las recetas y un botón de Graphics. Las teclas
(`install_shortcuts` conecta la función directamente al `QShortcut`), los menús (`menu_action` solo pone las teclas)
y las acciones `via="host"` (Vector, Fashion y Flow —22/12/2026: sus 68 acciones, 13 con teclas—) no pasan por ella, y Events sigue con sus tuplas. Para contar todas las
ejecuciones, el enganche debe envolver la función **dentro de `bind()`**, al guardar `_HANDLERS[aid]`, y en los
anfitriones que instalan sus teclas. Mientras no esté hecho, los recuentos de herramientas son **parciales** y el
panel lo dice (`18_INSIGHTS_DASHBOARD_SPECIFICATION.md` §2).

## 2. Flujo

```
PhootFlow (PC)                                                      Supabase (proyecto central)
──────────────                                                      ─────────────────────────────
enganches (Shell.switch, bind, jobs, exportar, gate…)
   │  insights.emit(id, campos)  ← solo ids del catálogo y campos tipados
   ▼
COMPROBAR PERMISO (en memoria; sin permiso de esa categoría: se descarta en el acto, no se guarda)
   ▼
RESUMEN LOCAL DEL DÍA  %APPDATA%\PhootFlow\insights\dia\<fecha>.json
   (contadores por id, tramos de duración, éxitos/errores, n-gramas de recorridos ≤ 4, embudos)
   ▼  al día siguiente, en un hilo, con red
LOTE (≤ 64 KB, gzip) ──POST──► Edge Function `insights` (verify_jwt = false)
   ▲  reintentos con espera; ≤ 14 días                │ valida esquema, versión de catálogo, tamaños, lista blanca
   │                                                   ▼
   └── 200 {aceptado, lote_id} ◄────────── insights.ingerir(jsonb)  (una transacción)
                                               ├─ insights.lotes (idempotencia, 7 días)
                                               ├─ contadores diarios (upsert += )
                                               ├─ insights.instalaciones_mes (bits de días activos)
                                               └─ nunca el lote crudo
                                                   ▼
                                     pg_cron nocturno: resúmenes mensuales, purga
                                                   ▼
                                     función `admin` (insights.*) → apps/admin «Insights»
                                                   ▼
                                     informes automáticos semanales (reglas; IA opcional, FI-20)
```

## 3. Decisiones de diseño (con su FI)

1. **Se resume en el cliente y no se guardan eventos crudos en el servidor (FI-16).** El programa ya sabe agregar:
   envía «`studio.file.export` 14 veces, 2 fallidas, duración p50/p90 en tramos», no catorce eventos. Ventajas:
   - unas 30 peticiones al mes por equipo;
   - el servidor solo suma;
   - la base crece con el número de **ids** y de días, no con el de usuarios × clics;
   - menos datos personales: sin marcas de tiempo finas ni secuencias completas.

   Inconveniente: hay que decidir en el catálogo **qué** se mide antes de medirlo, y no se puede reprocesar el pasado
   con una pregunta nueva. Es aceptable: el catálogo se versiona y una pregunta nueva empieza a medirse con la
   versión siguiente.
2. **Recorridos sin secuencias completas.** El programa cuenta n-gramas (de 2 a 4 pasos) de una lista corta de
   «pasos significativos» (cambio de entorno, abrir, importar, exportar, publicar, acciones marcadas `journey` en el
   catálogo). Envía los 50 más frecuentes del día y los **embudos** definidos en el catálogo (paso alcanzado). Basta
   para responder «Importar → EDITS → quitar fondo → GRAPHICS → exportar» sin guardar la historia de nadie.
3. **Un id aleatorio por instalación, propio de INSIGHTS (FI-15).** No sale de la licencia, de la cuenta ni del id de
   errores (D-88): no se puede cruzar con personas ni entre sistemas. Sirve para la idempotencia, para los días
   activos (DAU/WAU/MAU y retención) y para borrar. Se puede regenerar.
4. **Familia y modalidad como atributos del lote (FI-21).** El lote dice `familia: "PF-DES"`, `modalidad: "free"`,
   no el id de licencia. Las comparaciones Free/Paid son entre grupos, nunca de una persona.
5. **Mismo proyecto de Supabase, esquema propio (FI-17).** No se crea un proyecto aparte porque Free admite 2 por
   organización y ya están `phootflow` y `phootflow-pruebas` (D-82). El esquema `insights` se puede llevar a otro
   proyecto sin tocar licencias, igual que `errores`.
6. **Nunca bloquea el programa.** `emit` es O(1) en memoria. El resumen se guarda cada 5 min y al cerrar, en un hilo.
   El envío va en un hilo con un tiempo de espera de 8 s. Si falla, no se avisa al usuario y se reintenta al día
   siguiente. Si la carpeta no se puede escribir, INSIGHTS se apaga sola esa sesión.
7. **Sin red.** Los días se acumulan hasta 14. Los más antiguos se borran sin enviar (no merece la pena el dato
   viejo y no se acumula disco). Tope local: 2 MB.
8. **Duplicados.** `lote_id` = hash(id de instalación, fecha, versión del catálogo). `insights.lotes` lo rechaza si ya
   llegó (respuesta 200 `duplicado`, el programa lo da por enviado).
9. **Versiones.** Cada lote lleva `catalogo` (entero) y cada evento su `v`. La función acepta las dos últimas
   versiones mayores del catálogo; lo desconocido se descarta y se cuenta en `insights.rechazos`.
10. **Diagnóstico = registro de errores (FI-14).** Los errores no se duplican en INSIGHTS. La categoría
    «Diagnóstico» usa el mismo interruptor que el envío de errores (D-85). INSIGHTS solo añade, bajo esa categoría,
    las **métricas de rendimiento** agregadas (tiempos de arranque, de exportar y de trabajos de IA; memoria en
    tramos; fallos contados por id de acción, sin pila).

## 4. Escritorio y web

- **Escritorio (PySide6):** módulo `insights/` sin Qt (catálogo, filtro, resumen, cola, envío con `urllib`, como
  `license.py`) y un fichero `insights_ui.py` para el diálogo de permisos y la tarjeta de Ajustes. Los enganches son
  de una línea en los sitios de §1.
- **Web (`cuenta.phootflow.com`, PWA Lite/Pro, `apps/admin`):** el mismo catálogo en JSON compartido
  (`assets/insights/catalogo.json`, que también lee el TypeScript de `PhootFlow-Mobile/packages/core`), el mismo
  resumen diario en `localStorage`/IndexedDB y el mismo permiso. **Sin herramientas de terceros** (Google Analytics,
  PostHog, Vercel Analytics) (FI-22).
- **Landing `phootflow.com`:** sin medición hasta la revisión jurídica (FI-22).

## 5. Seguridad

- La función solo acepta POST con `Content-Type: application/json` o `gzip`, ≤ 64 KB, ≤ 1 lote por instalación y día
  (los demás, `duplicado`) y un tope de lotes por IP/hora en memoria del borde (sin guardar la IP).
- No hay token ni JWT: los lotes se pueden falsificar, igual que los informes de errores. Se acepta porque son
  estadística agregada y no deciden nada. El panel usa medianas y filtros de valores extremos.
- Supabase guarda la IP en sus registros (1 día en Free, 7 en Pro): se declara en la información de privacidad
  (`18_CONSENT_AND_PRIVACY_SPECIFICATION.md` §6).
- Escritura solo con el rol de servicio dentro de la función; RLS activo y sin políticas, como el resto.

## 6. Coste (estimación; comprobar en supabase.com/pricing antes de desplegar)

| Equipos que comparten datos | Invocaciones/mes (≈ 30 + 2) | Esquema `insights` | Con licencias (≈150; ≈30–60 con FI-04) y errores (≈35) |
|---|---|---|---|
| 500 | ≈ 16.000 | < 20 MB | dentro del gratuito |
| 2.000 | ≈ 64.000 | ≈ 40 MB | cerca del 80 % del gratuito si las licencias siguen a 6 h |
| 20.000 | ≈ 640.000 | ≈ 150 MB | Pro (2 M incluidas) |
| 100.000 | ≈ 3,2 M | ≈ 400 MB (con purga) | Pro + ≈ 1,2 M de más |

Supuestos:
- Solo envía quien da permiso. Se toma un 30–50 % de las instalaciones, sin verificar.
- Contadores diarios: unas 1.000 combinaciones de id × versión × familia × modalidad al día, a unos 120 B, más los
  índices.
- `instalaciones_mes`: 1 fila por instalación y mes, unos 60 B.

**Qué evita que se dispare:**
- no hay eventos crudos;
- topes por lote;
- purga nocturna (`18_ANALYTICS_DATA_MODEL.md` §4);
- topes en `insights.config` que se suben sin desplegar;
- el aviso de cuota al 80 % que ya decidió D-56.
