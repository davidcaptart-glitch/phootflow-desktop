# 19 · Auditoría del AI SYSTEM (fase 1 del prompt §19)

Fecha: 22/12/2026. Hecha **contra el código** del repositorio (`main`, árbol de trabajo compartido) y contra los
documentos de los prompts 15–18. No se ha modificado nada.

Clasificación usada en toda la serie 19:

| Etiqueta | Significado |
|---|---|
| **EXISTING** | Está en el código y funciona (con prueba o uso real) |
| **PARTIAL** | Hay una parte en el código; falta lo que el prompt pide |
| **PROPOSED** | Diseñado en un documento (este u otro prompt), sin código |
| **MISSING** | No existe ni en código ni en diseño previo |
| **BLOCKED** | No se puede hacer hasta que exista otra cosa o decida David |
| **UNVERIFIED** | Afirmación sobre un tercero (API, licencia, términos) que no se ha comprobado en su fuente oficial |

## 0. Resumen

1. **No hay ningún modelo de lenguaje ni proveedor de IA generativa en PhootFlow.** Búsqueda en todos los `*.py`
   (sin pruebas ni `.venv`) de `openai`, `anthropic`, `gemini`, `generativelanguage`, `api_key`, `chat/completions`,
   `claude`, `bearer`, `Authorization`: los únicos aciertos son la cadena del modelo CLIP en
   `tools/crear_embeddings_*.py`, la clave de servicio de Supabase de `admin_licencias.py:62-64`, el token de Drive
   (`drive.py:179,319`) y la clave de Pexels (`graphics_online.py:954`). **MISSING.**
2. **La base del Tool & Action Engine ya existe y es buena:** 483 acciones con id estable, efecto, deshacer y derecho;
   Academy ejecuta recetas con «Hazlo por mí», puntos de control y «Deshacer la receta» en los 7 módulos. Le faltan
   parámetros, resultado y una puerta de ejecución para máquinas. **PARTIAL.**
3. **La IA local es amplia y está en todos los módulos** (10 modelos: CLIP, YuNet, SFace, YOLOX, Real-ESRGAN, GFPGAN,
   IS-Net, LaMa, dos de MediaPipe), pero **cada uno con su propia descarga copiada**, sin registro común de modelos.
   **PARTIAL** como Model Registry.
4. **La bienvenida «Describe o suelta» no entiende lenguaje:** cuenta palabras contra listas fijas
   (`shell_welcome.search`). Es la puerta natural del AI Home. **PARTIAL.**
5. **Decisiones previas que mandan sobre este prompt:** D-116 (PHOOTFLOW AI sin LLM en fase 1; «LLM, decisión
   aparte»: **esta**), D-105 (nube solo opcional con la clave del usuario, nunca por PhootFlow Cloud), D-106 (sin IA
   generativa en AI TO PRODUCTION), D-49 (regla 0: no alojamos archivos de clientes), D-118 (los derechos de función
   no se comprueban en la app), FI-05 (FREE con toda la IA local), FI-06 (workspaces solo sobre PAID), FI-20 (IA de
   informes de INSIGHTS diseñada, «lo abierto» lo decide el 19). El prompt 19 pide cosas que chocan con D-105 y D-49
   (suscripción de PhootFlow que paga a los proveedores): se plantean como decisiones (D-160, D-161), no se resuelven
   aquí.
6. **Bloqueos de fondo:** sin IDENTITY (cuentas) no hay usuario ni organización para claves compartidas, créditos ni
   aprobaciones de terceros; sin COLLABORATION Cloud, las aprobaciones de cliente son solo las de Drive (`flow_share`).
   **BLOCKED** para las fases 7–8 del roadmap.

## 1. Interfaz de bienvenida (prompt §3)

| Elemento | Estado | Dónde |
|---|---|---|
| Tres estilos A «¿Qué quieres hacer hoy?», B pestaña compacta, C «Describe o suelta»; `welcome_style` en QSettings | EXISTING | `shell_welcome.py:22-26`; vistas `shell_welcome_ui.py:406,489,558` |
| Campo de texto (C) | EXISTING, **sin LLM** | `QLineEdit` → `_fill_hits` → `W.search` (`shell_welcome_ui.py:580-584,660`) |
| Intérprete: normaliza, quita palabras vacías, puntúa 1,0 palabra exacta / 0,7 prefijo contra `INTENTS` (evento, editar, tatuaje, diseño, redes, vector, álbum, prenda, producción), espacios, perfiles y tutoriales | EXISTING | `shell_welcome.py:43-67,183-237` |
| Resultado `Hit(kind, id, title, sub, icon, score, state ok/lock/soon)`; candado por `workspaces.gate.target_access` | EXISTING | `shell_welcome.py:93-104,172-180` |
| Soltar carpeta o archivo → `open_folder` / `open_in(None, ruta)` | EXISTING | `shell_welcome_ui.py:683-688`, `shell_welcome_host.py:231-235` |
| Despachador `act(kind, data)` (intent, space, recent, profile, tutorial, folder, file, drop, library…) | EXISTING | `shell_welcome_host.py:165-221` |
| «Preparar para producción» (AP-15 / D-117) | PARTIAL: intención con `action="soon"` y aviso | `shell_welcome_host.py:200-205` |
| Recientes (LIBRARY por fecha + sesión abierta), perfiles de trabajo, tutoriales de Academy, botón Library | EXISTING | `shell_welcome.py:76-152`, `shell_welcome_host.py:54-73,178-193` |
| Enlace a Ajustes («Cambiar en Ajustes ›») | EXISTING | `shell_welcome_ui.py:252` |

**Qué se reutiliza para el AI Home:** todo. El cambio es **sustituir o completar `W.search`** por el intérprete de
intenciones (plantillas hoy, LLM con BYOK cuando se active) que devuelve los mismos `Hit`, y añadir el tipo `plan`
(«Te propongo esto: 4 pasos») que abre el AI Panel o el Control Center. No se elimina nada (prompt §3).

## 2. Sistemas de IA existentes

### 2.1 Modelos locales (inventario)

Descargas en `cfg_dir\modelos` (`app_settings.py:306-307`); algunos módulos usan `%APPDATA%\PhootFlow\modelos` por su
cuenta (`fx_engine.py:106`, `edits_engine.py:544`, `flow_moments.py:68`, `sports/classify.py:51`, `realestate/qc.py:305`).

| Modelo | Uso | Descarga | SHA-256 | Licencia (según código/`assets/TERCEROS.md`) |
|---|---|---|---|---|
| CLIP ViT-B/32 visión (cuantizado, 89 MB) | escena de Events, momentos de Flow, disciplinas de SPORTS, estancias de REAL ESTATE | `scene_ai.ensure_model` L45-73 | sí (después solo tamaño) | MIT |
| YuNet 2023mar (232 KB) | caras | incluido en `assets/` | no | MIT |
| Haar | caras/ojos de respaldo | OpenCV | — | OpenCV |
| SFace (39 MB) | Personas y SPORTS (encendido de fábrica, D-348; se baja la primera vez que hace falta) | `people.ensure_model` L61-87 | sí | Apache-2.0 |
| YOLOX-tiny (20 MB) | personas y pelota (recorte) | `smartcrop.ensure_model` L41-67 | sí | Apache-2.0 |
| Real-ESRGAN x4v3 (≈5 MB) | ampliar, «Mejorar con IA» | `fx_engine.ensure_upscaler` L122+ | sí (zip) | BSD-3 |
| GFPGAN 1.4 (≈340 MB) | restaurar caras | `fx_engine.ensure_face_model` L286-317 | sí | código Apache-2.0, **entrenado con FFHQ CC BY-NC-SA** (D-109: fuera de lo automático) |
| IS-Net general (179 MB) | recorte de PRODUCT | `product/cutout.ensure_model` L71-97 | sí | Apache-2.0 (no figura en `TERCEROS.md`) |
| LaMa fp32 (208 MB) | rellenar (Edits) | `edits_engine.ensure_lama` L553-579 | sí | Apache-2.0 según código; **pesos/Places2 sin verificar** (17: AP-07) |
| MediaPipe selfie_multiclass (≈16 MB) | segmentar persona | `masks.ensure_model` L134-146 | sí | Apache-2.0 |
| MediaPipe face_landmarker (3,6 MB) | ojos, expresión | `eyes.ensure_model` L55-69 | sí | Apache-2.0 |
| OCR de dorsales | SPORTS | ninguno (`ai_core/ocr` sin proveedor; D-122) | — | — |

- Catálogo de Ajustes: `app_settings.Model` + `MODELS` (`app_settings.py:282-303`), con `ensure_model` como
  despachador `if/elif` a cada módulo (L351-385) y `remove_model` a la Papelera (L388-399). **PARTIAL** de un Model
  Registry: lista modelos **locales**, no proveedores ni capacidades.
- **10 bucles de descarga casi iguales** (urlopen 60 s, `.part`, hash, `os.replace`) y comprobaciones de «listo»
  distintas (tamaño exacto, > 200 MB, existe, hash completo). Deuda que el 17 ya señaló.

### 2.2 Proveedores e interfaces

| Pieza | Estado | Dónde |
|---|---|---|
| `VectorProvider` (id, name, model, version, `local`, `available()`, `supports(profile)`, `run(img, profile, params, progress, cancel)`) | EXISTING; un proveedor: Clásico | `ai_core/vectorize/provider.py:27-39`, `classic.py:169-182` |
| `VectorizeEngine` con proveedores inyectados, `_pick` automático, `get_engine()` | EXISTING | `ai_core/vectorize/engine.py:149-187,379-388` |
| Saneado obligatorio de todo SVG que venga de fuera | EXISTING | `ai_core/vectorize/sanitize.py` |
| Registro de lectores OCR que **exige `local=True`** | EXISTING | `ai_core/ocr/__init__.py:32-61` |
| Proveedores de almacenamiento con `CAPS` y `can(cap)` | EXISTING | `storage/providers/base.py:19,99-110` |

Lección: los dos registros de IA que existen asumen que **nada sale del equipo** (`local=True`). Un conector en la nube
necesita una capa de consentimiento y política explícita; no se puede colar en esos registros (D-165).

### 2.3 Cola de trabajos

`ai_core/jobs.py` (EXISTING, 150 líneas, sin Qt): `Job` (id, kind, status queued/running/done/failed/cancelled,
progress, message, warnings, error, result, data), `JobQueue` con un hilo por defecto, cancelación cooperativa
(`check()`), oyentes. **Sin persistencia ni reanudación**: solo el almacén de vectorizado guarda `job.json` y, al
arrancar, marca como fallidos los interrumpidos (`vectorize/store.py:144-153`). Usuarios: solo el vectorizado.
→ Base del AI Task Manager, **PARTIAL**.

## 3. Acciones, recetas e historial (base del Tool & Action Engine)

Detalle en `19_AI_TOOL_ACTION_ENGINE.md` §2. Puntos clave:

- **483 acciones**, sin conflictos (`actions.registry.conflicts() == []`); 0 con `params`; 0 de workspaces (`ws:*`);
  6 con `grant` (`*.vectorize`).
- `AB.run(id)` no admite parámetros ni devuelve resultado (`actions/bind.py:99-111`); los handlers no aceptan
  argumentos.
- El oyente before/after no ve las teclas `via="host"` ni los menús de Graphics (`vector.py:1228-1240`,
  `graphics.py:850-853`) — mismo hueco que señaló el 18 para INSIGHTS.
- Academy (EXISTING): recetas declarativas `manual/assisted/automated` con rebaja automática según `effect`/`undo`/
  confianza (`academy/recipe.py:144-177`); `Runner` con estados READY/RUNNING/PAUSED/FINISHED/CANCELLED, modos
  AUTO/CONFIRM, `blocked` por derechos, `take_me`, aviso antes del primer cambio, puntos de control y
  `undo_recipe` (`academy/runner.py:35-326`); registro JSONL en `%APPDATA%\PhootFlow\academy\ejecuciones` (100
  últimos). Panel flotante no modal `RunnerPanel(QDialog, Qt.Tool)` (`academy/ui/runner_panel.py:40-44`).
- `history/` (EXISTING, aprobado D-95…D-134) **no está instalado** en el Shell.
- Ctrl+K (`Shell.command_palette`, `app.py:3147-3176`; `ui.CommandPalette` `ui.py:198-260`): filtro por palabras, sin
  ranking ni parámetros.

## 4. Contexto, destinos y puerta

| Pieza | Estado | Dónde |
|---|---|---|
| `workspace_context`: `Recommendation` (target, confidence, source, reasons, alternatives, auto, stands_in_for, missed, profile, rule, notes) | EXISTING | `workspace_context/model.py:135-158` |
| Fuente «ia» con peso 0,4 y **nunca** `auto` por IA | EXISTING (política útil para el 19) | `model.py:131`, `recommend.py:13-15,239` |
| Texto libre → destino | **MISSING** como función; solo palabras junto a una carpeta (`signals.collect(description=)`) | `signals.py:191-198` |
| Puerta única `shell_open.open_in(shell, destino, ref, desde, volver, init)`, `place_in`, `trip`, `go_back`, `current_ref` | EXISTING | `shell_open.py:116-243` |
| Acciones de enlace `shell.open_in.*`, `shell.send.*`, `shell.back` | EXISTING | `actions/shell_links.py:17-23` |
| Contexto de proyecto: `contexto.json` (current, used, recommendation) | EXISTING | `workspace_context/project.py` |
| Memoria de elecciones por palabra (`memoria.json`) | EXISTING | `workspace_context/memory.py` |

→ Base del AI Context Engine: **PARTIAL** (falta el ensamblado por ámbitos y el filtro de autorización).

## 5. Licencias y permisos

| Pieza | Estado | Dónde |
|---|---|---|
| `Entitlements.allowed(code)`, `can_enter(env)`; token v1 = todo; sin licencia = nada | EXISTING | `entitlements.py:10-47` |
| `derechos.GRANTS`, `CATALOGO_V1`, `ai.enhance`, `ai.vectorization`, `production.preflight` | EXISTING, **no se comprueban** (D-118) | `derechos.py:32-166` |
| `workspaces/gate.target_access(target, ent)` → `Access(ok, missing, message, offer)` | EXISTING | `workspaces/gate.py:43-84` |
| Derechos refrescados cada 10 min | EXISTING | `app.py:3144-3145,3492` |
| PhootFlow no arranca sin licencia (`LIC.ensure()`) | EXISTING | `app.py:4202-4203`, `license.py:528-535` |
| FREE/PAID, cuotas de orquestación de IA | PROPOSED (FI-01) / MISSING | `docs/freemium_insights/18_LICENSE_MODEL_CHANGES.md` |

## 6. COLLABORATION e IDENTITY

| Pieza | Estado | Dónde |
|---|---|---|
| `collab.policy.decide(ctx, acción)` puro, con orden de comprobaciones y `EFFECTFUL`; «unverified» = queda como propuesta | EXISTING | `collab/policy.py:7-138` |
| Permisos: view, favorite, select, comment, annotate, review, approve, download.*, upload, edit, task, invite, manage; 12 roles | EXISTING | `assets/collab/roles.json` |
| Shares (`plan` sin tocar nada, `publish`), invitaciones con token, aceptar verifica correo | EXISTING | `collab/shares.py:124-324`, `collab/spaces.py:163-200` |
| Enlaces de Drive con caducidad, prórroga, revocar | EXISTING | `collab/transport/drive.py:28-188` |
| Aprobación de **personas** (no genérica): ENTITY HUB `decide` aprobado/cambios/rechazado; veredicto de comentarios de Drive en Flow (palabras → sugerencia, D-20) | EXISTING | `entity_hub/hub.py:40,484-519`; `flow_share.py:29-45,229-240` |
| «Solicitud de aprobación» genérica (pedir, esperar, consultar estado, avisar) | **MISSING** | — |
| Cuentas, organizaciones, «Iniciar sesión con PhootFlow» | PROPOSED (15, D-22…D-41), **sin código** | `PhootFlow Capture Live/docs/15_*` |
| COLLABORATION Cloud (servicio, Workspaces de equipo) | PROPOSED (16), sin código | `PhootFlow Capture Live/docs/16_*` |

## 7. Secretos y red

| Pieza | Estado | Dónde |
|---|---|---|
| `SecretFile` cifrado con DPAPI del usuario (entropía fija, sin interfaz), escritura atómica | EXISTING | `storage/secrets.py:17-102` |
| Token de Drive en `drive_token.bin` cifrado; migración del `.json` en claro | EXISTING | `drive.py:49-50,153-163` |
| `client_secret.json` de Drive en claro | EXISTING (deuda) | `drive.py:48,57-62` |
| Clave de Pexels **en claro** en `online\ajustes.json` | EXISTING (deuda; no copiar este patrón) | `graphics_online.py:176-183` |
| `licencia.json` en claro (firmado Ed25519, no cifrado) | EXISTING | `license.py:31,201-215` |
| Ayudante común `net.urlopen` (certifi, timeout 30 s); otro duplicado en `graphics_online` | EXISTING | `net.py:10-25`, `graphics_online.py:125-147` |
| Reintentos, *backoff*, estado «sin conexión» común | **MISSING** | — |
| `requests`/`httpx` | no se usan (solo urllib) | — |

## 8. Ajustes, avisos e interfaz del Shell

| Pieza | Estado | Dónde |
|---|---|---|
| Sección **«IA y modelos»** (`ai`) en Ajustes, hoy solo tabla de modelos locales | EXISTING | `app_settings.py:22-45,284-303`; `app_settings_ui.py:1140` |
| `open_settings(sección, clave)`, `link()`, `Notice`, `need_model()`, `NoticeBar` con «No volver a mostrar» | EXISTING | `settings_link.py:31-228` |
| Casilla provisional desactivada de «Errores» (patrón para lo que aún no existe) | EXISTING | `app_settings_ui.py:1118-1122` |
| `MenuStrip.add_right` (sitio para el selector de modo), `InputMode` como precedente de control segmentado persistido | EXISTING | `shell_bars.py:56-174`, `shell_wiring.py:67-75,620-622` |
| Carril con Library, Academy, Ajustes | EXISTING | `shell_rail.py:82-107` |
| Paneles plegables comunes `fold_panel.Fold` | EXISTING (sin commit aún) | `fold_panel.py:119` |
| Ventanas sueltas `shell_detach.FloatWindow` | EXISTING | `shell_detach.py:212-328` |
| Selector MANUAL/HYBRID/AI, AI Panel, AI Control Center, asistente flotante | **MISSING** | — |
| Inglés y tema claro: textos por `SL.tr()` y colores de `theme.py`, aún sin implementar | PARTIAL | `settings_link.py`, `theme.py` |

## 9. Backend e infraestructura

- Supabase: solo licencias (Edge Function `licencias`, migraciones 001–003), proyecto en Fráncfort (D-55). **No hay
  backend de aplicación** para la IA. Toda la IA corre en el escritorio.
- Segundo plano en la nube aprobado como `pgmq` + `pg_cron` + funciones (D-59), sin uso todavía.
- INSIGHTS: **sin una línea de telemetría** (auditoría del 18). Catálogo de eventos propuesto con `ia.trabajo` (IA
  local) y `accion.ejecutada` (`18_TELEMETRY_EVENT_CATALOG.md`).
- Sin servidor propio. Regla 0 (D-49) y D-63: Cloud no aloja archivos de clientes.

Consecuencia para el §18 del prompt: **ningún microservicio**. Los 12 componentes son módulos lógicos de Python en el
escritorio (`ai_system/`), y solo dos cosas necesitarían servidor, ambas pendientes de decisión: créditos de
PhootFlow (D-161) y aprobaciones de terceros vía COLLABORATION Cloud (fase 7).

## 10. Los siete entornos y los workspaces

| Entorno | Acciones | `RecipeHistory` | Motor «de IA» local que ya usa | Puede ofrecer herramientas |
|---|---|---|---|---|
| EVENTS | 20 | marcas de fotos (sin Ctrl+Z) | análisis, CLIP, YuNet, YOLOX, MediaPipe, Real-ESRGAN/GFPGAN, SFace (apagado) | Sí (con parámetros pendientes) |
| STUDIO | 35 | sí | Real-ESRGAN/GFPGAN, bokeh, máscaras | Sí |
| EDITS | 82 | sí (PNG de capas no vuelven) | LaMa, MediaPipe, retrato | Sí |
| GRAPHICS | 77 | sí | quitar fondo, vectorizar | Sí |
| VECTOR | 126 | sí (raster no vuelve) | vectorizar | Sí |
| FLOW | 68 | sí | CLIP (momentos) | Sí |
| FASHION | 35 | sí | — | Sí |
| Workspaces (18 en catálogo, 11 con código) | **0** | — | motores propios (DTF prep/blanco/planchas, BRAND check, SPORTS classify…) | **MISSING**: ninguno registra acciones |

## 11. Prompts 17 y 18: qué se reutiliza y qué no se duplica

- **17 AI TO PRODUCTION (D-103…D-123):** capa `ai_core/production/` sin Qt + `actions/production.py` (PROPOSED). El 19
  **no** crea motores de upscale, vectorizado, segmentación, color, preflight ni DTF: los **llama** como herramientas.
  D-116 dejó «PHOOTFLOW AI» con plantillas sobre el registro de acciones y el LLM «decisión aparte»: el 19 es esa
  decisión aparte y conserva las plantillas como modo sin conexión. D-112 (procedencia `.pfprov.json` + XMP
  `DigitalSourceType`) se aplica a todo lo que genere un proveedor.
- **18 FREEMIUM & INSIGHTS (D-135…D-158):** FREE con 7 entornos e IA local (FI-02, FI-05); workspaces solo sobre
  PAID (FI-06); INSIGHTS con consentimiento, lote diario y sin cruzar personas (FI-12…FI-21); FI-20 deja «modelo,
  local o BYOK, coste y cuándo» de la IA de informes al 19 → D-173.

## 12. Lo que no se ha podido verificar

- APIs y términos de los proveedores: ver `19_AI_PROVIDER_COMPATIBILITY_MATRIX.md` (cada fila con su fuente o
  UNVERIFIED).
- Rendimiento y coste reales de un LLM sobre las herramientas de PhootFlow: **sin medir** (no hay código).
- Licencias de las imágenes de los asistentes (generadas con IA, ver `19_AI_CONVERSATION_INTERFACE.md` §9):
  UNVERIFIED.
