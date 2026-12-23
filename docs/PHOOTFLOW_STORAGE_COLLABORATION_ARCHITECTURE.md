# PHOOTFLOW · Storage Manager, Collaboration y Content Protection

Estado: **arquitectura aprobada por David el 15/12/2026, con PhootFlow Cloud después de las etapas locales.**
Decisiones en `docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`. Etapas S1, S2 y S3 hechas (S3 sin el cambio de permiso: ver §6); de la S4, el estado por archivo y el modo híbrido.
Fecha de la auditoría: 15/12/2026, sobre el árbol de trabajo (con cambios sin commit de otras sesiones).
COLLABORATION en detalle (auditoría del 17/12/2026, con LIBRARY y ENTITY HUB): `docs/PHOOTFLOW_COLLABORATION_ARCHITECTURE.md`,
`PHOOTFLOW_PERMISSION_MODEL.md`, `PHOOTFLOW_COLLABORATION_FLOWS.md`, `PHOOTFLOW_COLLABORATION_ROADMAP.md`; estado de
plataforma en `PHOOTFLOW_PLATFORM_STATUS.md`. Sus fases C1…C6/K1…K5 sustituyen a las C1…C4/K1…K2 de §4.

---

## 0. Resumen en diez líneas

1. PhootFlow es una **aplicación de escritorio** (Python + PySide6) que trabaja sobre **rutas locales**. No hay
   usuarios, organizaciones ni sesiones: la identidad es **una clave de licencia + la huella del equipo**.
2. El único «backend» es la Edge Function `licencias` de Supabase (firma tokens). Sus tablas tienen RLS sin
   políticas: solo el rol de servicio entra. **No hay API de datos, ni almacenamiento de archivos, ni portal web.**
3. Lo que existe de compartir es **FLOW GALLERY/REVIEW sobre Google Drive** (`flow_share.py` + `drive.py`): bien
   hecho (publicación incremental, comentarios, veredictos, responder/resolver, informe PDF) pero sin probar con
   cuenta real, limitado a documentos de Flow, con enlace «cualquiera con el enlace» y sin protección.
4. Events sube a Drive **por su cuenta** (`app.py` `Worker.upload`) y comparte la carpeta «Editadas» con enlace
   público de lectura, sin caducidad.
5. `drive.py` pide el alcance **completo** `auth/drive` y guarda el refresh token **en claro** en `%APPDATA%`;
   cada usuario tiene que crear su propio cliente OAuth en Google Cloud.
6. La identidad de un recurso (`flow_assets.asset_id`) es el **SHA-1 de la ruta absoluta**: mover la carpeta o
   cambiar de equipo/proveedor la rompe. Hay **varios almacenes de recursos** (biblioteca de Flow, Subidos de
   Graphics, recursos de Vector, copias de Product/Nightlife/Portrait, fichas dentro de la marca).
7. Hay versiones de **documentos de proyecto** (`flow_store`, `workspaces.project_store`), no de archivos binarios.
8. **Marca de agua, previsualizaciones protegidas, control de descargas, caducidad, contraseña, revocación por
   invitado y registro de actividad: no existen.** Tres auditorías anteriores (Sports, Celebration, Portrait) ya
   lo apuntaban como carencia.
9. Sí hay piezas valiosas que reutilizar: la valoración única (`ratings.py`, con `client`), los consentimientos
   por persona (`celebration`, `portrait`), la privacidad de caras (apagada por defecto), el catálogo de derechos
   con su sitio reservado para cuotas (`docs/modelo_comercial.md` §3.5), el registro de acciones (`actions/`), la
   cola de trabajos (`ai_core/jobs.py`) y la puerta de entornos (`workspaces/gate.py`).
10. Recomendación: **primero lo local y lo que no necesita servidor** (identidad estable de archivos, motor de
    almacenamiento con proveedores, marca de agua y versiones de visualización, modelo de colaboración común con
    Drive como transporte); **después, y solo si se aprueba, PhootFlow Cloud** (cuentas, portal de invitados,
    enlaces firmados, revocación real) sobre el Supabase que ya existe. CLOUD PROCESSING, aplazado.

---

## 1. FASE 0 · Auditoría

### 1.1 Arquitectura real (lo que condiciona todo)

| Capa | Lo que hay | Consecuencia para este proyecto |
|---|---|---|
| Cliente | Escritorio Windows, PySide6, motores sin Qt que leen **rutas** (`rawpy`, `cv2`, `PIL`) | Todo motor necesita un archivo local: «cloud first» = materializar antes de abrir |
| Persistencia | JSON en disco: `%APPDATA%\PhootFlow\…`, `<carpeta>\.phootflow\…`, documentos `.pf*` | No hay base de datos de la plataforma; la «fuente de verdad» es el disco del usuario |
| Identidad | `license.py`: clave + `MachineGuid` con SHA-256, token Ed25519 7 días sin conexión | No hay usuario ni organización; un token no identifica a una persona |
| Servidor | Supabase: `licencias`, `equipos`, `ajustes` (001), catálogo comercial (003, sin desplegar), Edge Function `licencias` | Existe proyecto, Postgres, RLS y funciones: **se puede crecer ahí** sin otra plataforma |
| Web | `../PhootFlow-Mobile` (PWA Lite/Pro, procesado en el navegador, sin backend de datos) | Hay monorepo con React/TS y licencia en el navegador: sitio natural para un **portal** |
| Tiempo real | Ninguno; Flow lee los comentarios de Drive a demanda (`flow_share.sync`) | Notificaciones = sondeo o, con Cloud, Supabase Realtime |
| Trabajos | `ai_core/jobs.py` (cola en hilos con progreso y cancelación), `Worker` de Events | Reutilizable para subir, sincronizar y generar versiones de visualización |

### 1.2 Tabla de capacidades

Leyenda: IMPLEMENTED · PARTIAL · PLANNED (diseñado en algún doc, sin código) · MISSING · NEEDS REFACTOR.

#### Storage Manager

| Capacidad | Estado | Componentes existentes | Carencias | Acción |
|---|---|---|---|---|
| Adaptador de proveedor común | MISSING | `drive.py` (clase concreta), «carpeta sincronizada» de Events (`cloud.kind == 2`) | No hay interfaz; Events y Flow llaman a Drive directamente | Crear `storage/` con `StorageProvider` y mover Drive detrás |
| Google Drive | PARTIAL / NEEDS REFACTOR | `drive.py`: OAuth PKCE de escritorio, carpetas, subida reanudable, actualizar contenido, papelera, permisos, comentarios, respuestas | Alcance `auth/drive` completo; token en claro; cliente OAuth propio por usuario; sin listar/descargar/metadatos/cuota/versiones de Drive; sin probar con cuenta real | Adaptador `GoogleDriveProvider` sobre `drive.py`; alcance mínimo; token cifrado |
| OneDrive / Dropbox / S3 / MinIO | MISSING | — | — | Después del adaptador común; la carpeta sincronizada cubre ya OneDrive y Dropbox de escritorio |
| Carpeta sincronizada (cliente de Drive/OneDrive/Dropbox) | PARTIAL | Events «copiar a la carpeta sincronizada» | Solo Events, solo al exportar, sin estado | Proveedor de primera clase `SyncedFolderProvider` (sin OAuth) |
| Configuración por categoría y jerarquía | MISSING | Rutas fijas por módulo; `session_presets` guarda «nube» por perfil de Events | Nada por producto/workspace/proyecto/categoría | `storage.json` con reglas y resolución por nivel |
| Caché local | PARTIAL, dispersa | Cachés propias: Graphics `ImageCache`, `online/`, `fashion/cache`, `ia/vectorizar` (limpieza 14 días), proxies de Studio | Sin inventario, sin límite global, sin política | `CacheManager` común que las registra (no las reescribe) |
| Copia de trabajo / offline | MISSING | — | — | `SyncManager` con hidratación y cola |
| Backup local | PARTIAL | Versiones de documentos (`flow_store`, `project_store`, `fashion_doc`), papeleras, `Originales.zip` de Events | No hay backup de binarios con política | Política de backup por categoría (fase tardía) |
| Identificador estable de archivo | NEEDS REFACTOR | `flow_assets.asset_id` = SHA-1 de la ruta; `quick_hash`, `file_sig` (SHA-1), `image_dhash` | El id cambia al mover; no es independiente del proveedor | `File Reference Registry` con UUID + ubicaciones + hash de contenido |
| Versiones de binarios | MISSING | Versiones de JSON de proyecto; firma SHA-1 en `flow_share` | Sin `asset_version` | Versión = hash de contenido |
| Cola, reintentos, conflictos | MISSING | `net.py` (TLS), reintentos ad hoc | — | `SyncManager` con cola persistente y conflictos explícitos |
| CLOUD PROCESSING | MISSING | Todo el procesado es local (modelo_comercial §3.5) | Sin cómputo remoto | **Aplazar** (decisión D-09) |

#### Collaboration

| Capacidad | Estado | Componentes existentes | Carencias | Acción |
|---|---|---|---|---|
| Compartir (galería / revisión) | PARTIAL | `flow_share` (`doc["shares"]`, publicar incremental, `stop`), `flow.py` pestaña «Compartir» | Solo documentos de Flow; una carpeta de Drive con enlace abierto | Generalizar a **Share** de plataforma con contenedores de cualquier entorno |
| Compartir proyecto / carpeta / archivo / versión | MISSING | — | — | Share con alcance explícito (lista de elementos) |
| Invitados con identidad | MISSING | Drive pide cuenta de Google solo para comentar | No hay invitados ni revocación por persona | Guest Access (Cloud) o permisos de Drive por correo |
| Roles y permisos | MISSING | Drive: `reader`/`commenter` para «anyone» | — | Permission & Policy Engine (conjunto de permisos + roles) |
| Selección del cliente | PARTIAL | `GALLERY_STATUS`, `favorites`, `apply_favorites` → biblioteca; `ratings.py` campo `client` | Se deduce del texto del comentario (`verdict`, heurística) | Selección explícita por elemento que vuelve a `ratings.py` |
| Comentarios / hilos / resolver | PARTIAL | Comentarios de Drive, `reply(resolve=True)`, `flow_review` PDF | Viven en Drive; sin versión; sin menciones | Annotation Service propio; Drive como origen importado |
| Anotaciones por región | MISSING | — | — | Región normalizada (0..1) ligada a `asset_version` |
| Review & Approval | PARTIAL | `item_status`, `set_status`, `summary`, informe PDF | Aprobación no ligada a versión (sí a `sig`, implícitamente); sin quién/cuándo verificable; sin bloqueo | Approval = (elemento, versión, decisión, autor, fecha); al aprobar, versión inmutable |
| Comparar versiones | PARTIAL | Antes/después en Studio, Vector, AI Core | No en compartir | Reutilizar vistas existentes |
| Portal externo | MISSING | Visor de Drive | Sin marca del estudio, tareas, entregas | Portal web (Cloud) |
| Tareas / responsables / actividad | MISSING | `celebration` tiene responsables por momento; `log` de estados en DTF/Signage | — | Mínimo: tareas por share; no un gestor de proyectos |
| Notificaciones | MISSING | — | — | Sondeo en escritorio; Realtime/correo con Cloud |

#### Content Protection

| Capacidad | Estado | Componentes existentes | Carencias | Acción |
|---|---|---|---|---|
| Motor de marcas de agua | MISSING (PLANNED en `sports_studio_auditoria.md` como `export_formats.watermark`) | Texto y logos de Graphics/brand_core pintables con Qt o OpenCV | — | `protection/watermark.py` sin Qt (OpenCV/numpy) |
| Perfiles BASIC…MAXIMUM | MISSING | — | — | Datos (`assets/protection/perfiles.json`) + los del usuario |
| Versiones de visualización | PARTIAL, dispersa | `flow_share` sube JPG a 2048 px; miniaturas por módulo (`flow_render.thumbnail`, `graphics_engine.thumbnail`, `product/thumbs`…) | Sin servicio común ni tipo «rendition» | Preview Rendition Service con `render(item)` (la costura de `flow_share.publish`) |
| Control de descargas | MISSING | Drive ofrece `copyRequiresWriterPermission` (no usado) | — | Política + Drive flag; con Cloud, URL firmada solo si hay permiso |
| Caducidad / contraseña / revocación | PARTIAL | `flow_share.stop` / `drive.unshare` quitan el enlace | Sin caducidad ni contraseña; revocar = para todos | Guest Access (Cloud); en Drive, permisos por correo con caducidad |
| Registro de actividad | MISSING (salvo `historial` comercial) | Tabla `historial` (003) solo para administración | — | Audit & Activity (Cloud) |
| Enlaces firmados / anti-enumeración | MISSING | — | — | Cloud: ids opacos + URLs firmadas de vida corta |

#### Transversal

| Capacidad | Estado | Componentes existentes | Carencias | Acción |
|---|---|---|---|---|
| Usuarios y organizaciones | MISSING | Licencia por equipo | — | Cuentas de Supabase Auth ligadas a `licencias` (D-04) |
| Licencias y cuotas | IMPLEMENTED (derechos) / PLANNED (cuotas) | `derechos.py`, `derechos.ts`, `entitlements.py`, forma de `recursos/cuotas/consumos` en §3.5 | Sin derechos de colaboración ni almacenamiento | Nuevos códigos `collab.*`, `storage.*`, `protection.*` + cuotas |
| Privacidad / consentimiento | PARTIAL (bueno) | `celebration.publish_blockers`, `consent_ok`; `portrait` `CONSENT_USES`, `ai_allowed`; caras apagadas por defecto | No se consultan al compartir | La política de compartir los llama antes de publicar |
| Integración en entornos | PARTIAL | `actions/` (registro), `Shell.switch`, `open_from_flow`, `flow_assets.scan_*` | Compartir solo desde Flow | Una acción «Compartir…» del Shell + adaptadores `ShareSource` por entorno |

### 1.3 Componentes reutilizables (tal cual o casi)

- `drive.py`: OAuth PKCE con servidor de bucle local, subida reanudable por trozos, `update_content` (mismo id,
  conserva enlace y comentarios), papelera, comentarios y respuestas.
- `flow_share.py`: modelo de compartición, publicación incremental por firma, estados por elemento, resumen,
  favoritas → biblioteca. Pruebas con un Drive en memoria (`tests/test_flow_share.py`): **la costura del
  transporte ya existe**.
- `flow_review.py`: informe PDF de revisión.
- `ratings.py`: valoración única por foto (`rating`, `flag`, `label`, `client`) que ya leen Studio, XMP y Flow.
- `flow_assets.py`: biblioteca por referencia, colecciones, carpetas inteligentes, duplicados, estado de vínculos.
- `flow_store.py` / `workspaces/project_store.py`: escritura atómica, autoguardado, versiones, papelera.
- `celebration/model.py`, `portrait/model.py`: consentimientos por persona y uso; `ai_allowed`.
- `derechos.py` + `entitlements.py` + 003: catálogo, composiciones versionadas, paridad Python/TS.
- `ai_core/jobs.py`: cola de trabajos con progreso/cancelación; `ai_core/vectorize/sanitize.py` (SVG seguro).
- `brand_core`: logotipos y colores de la marca activa → fuente natural de la marca de agua y del portal.
- `actions/`: registro común de acciones (un «Compartir…» se declara una vez).

### 1.4 Duplicidades y riesgos detectados

| # | Hallazgo | Riesgo | Dónde |
|---|---|---|---|
| R1 | Dos caminos a Drive (Events directo; Flow por `flow_share`) | Comportamientos distintos, dos sitios que asegurar | `app.py` `Worker.upload`, `flow.py` |
| R2 | Events comparte «Editadas» como `anyone/reader` sin caducidad | Fotos de clientes (y de menores) accesibles para siempre a quien tenga el enlace | `app.py` línea ≈455 |
| R3 | Alcance OAuth `auth/drive` completo | Acceso a todo el Drive; para una app pública es alcance **restringido** (verificación de seguridad de Google) | `drive.py:23` |
| R4 | Refresh token en claro | Quien lea `%APPDATA%` tiene el Drive entero | `drive.py` `_store` |
| R5 | Cliente OAuth por usuario (`client_secret.json`) | Barrera de uso; no escala a producto | `app.py` asistente de Google Cloud |
| R6 | Id de recurso = ruta | Referencias rotas al mover o al pasar a la nube | `flow_assets.asset_id` |
| R7 | Varios almacenes de recursos | Una foto con varias identidades | `flow_assets`, Graphics `subidos`, Vector `recursos`, Product/Nightlife/Portrait (copias), `brand_core` |
| R8 | Veredicto deducido del texto | Una frase ambigua marca «aprobada» | `flow_share.verdict` |
| R9 | Aprobación sin versión explícita | Se aprueba algo que luego cambia (`publish` actualiza el contenido del mismo archivo) | `flow_share.publish` |
| R10 | No hay backend de datos ni identidad de usuario | Portal, invitados, revocación individual y auditoría **no se pueden hacer bien solo con Drive** | — |
| R11 | Fotos de menores y personas identificables | Subirlas a un servidor propio = PhootFlow pasa a ser encargado del tratamiento (RGPD) | celebration, nightlife, sports |
| R12 | «Cloud first» con RAW de 25–60 MB | Ancho de banda y latencia: abrir una sesión de 2000 RAW es inviable sin copia local | engine |

---

## 2. FASE 1 · Arquitectura objetivo (propuesta)

### 2.1 Principios

1. **Local primero, nube como destino.** Los motores siguen leyendo archivos locales; la nube es el almacén
   permanente y el transporte. Cloud first = copia local efímera gestionada.
2. **Una identidad por archivo** (`FileRef`, UUID) con muchas ubicaciones y muchas versiones; las
   representaciones (miniatura, vista, con marca, aprobada, final) son **renditions** de una versión.
3. **Compartir es lógico.** Un Share es una lista explícita de versiones/renditions, nunca «la carpeta del Drive».
4. **Lo protegido se fabrica antes de salir del equipo.** La marca de agua se quema en la rendition en el
   escritorio; el servidor y el invitado nunca reciben el original salvo permiso `download.original`.
5. **Transporte intercambiable.** El modelo de colaboración no sabe si va por Drive o por PhootFlow Cloud.
6. **Nada de sistemas paralelos**: se amplían `flow_share`, `flow_assets`, `ratings`, `derechos`.

### 2.2 Vista general

```mermaid
flowchart TB
  subgraph ENT[Entornos y Specialized Workspaces]
    EV[Events] & ST[Studio] & ED[Edits] & GR[Graphics] & VE[Vector] & FA[Fashion] & FL[Flow] & WS[Workspaces]
  end
  ENT -->|ShareSource: items, render, on_feedback| COL
  ENT -->|open / save por FileRef| SM

  subgraph PLAT[Servicios de plataforma, sin Qt]
    SM[storage/ · Storage Manager<br/>config, registry, sync, cache, backup]
    COL[collab/ · Collaboration<br/>shares, grants, policy, annotations, approvals]
    PRO[protection/ · Content Protection<br/>perfiles, watermark, renditions]
    COL --> PRO
    PRO --> SM
    COL --> SM
  end

  SM --> PROV{{Proveedores}}
  PROV --> LOC[Local] & SYN[Carpeta sincronizada] & GD[Google Drive] & FUT[OneDrive · Dropbox · S3/MinIO]
  COL --> TR{{Transporte de colaboración}}
  TR --> TDR[Drive: carpeta + permisos + comentarios]
  TR --> TPC[PhootFlow Cloud: Supabase Auth, Postgres RLS, Storage, Edge Functions]
  TPC --> PORTAL[Portal web de invitados<br/>PhootFlow-Mobile/apps/portal]
  LIC[derechos / entitlements] -.puerta.-> SM & COL & PRO
  PRIV[consentimientos celebration/portrait, privacidad de caras] -.bloqueos.-> COL
```

### 2.3 Dominios y dónde viven

| Dominio | Módulo propuesto | Reutiliza | Notas |
|---|---|---|---|
| Storage Provider Adapter | `storage/providers/{base,local,synced,gdrive}.py` | `drive.py` | Interfaz: `list, stat, read_to, write_from, mkdir, move, rename, trash, quota, versions, changes` |
| Storage Configuration | `storage/config.py` (`%APPDATA%\PhootFlow\almacenamiento.json`) | — | Reglas por nivel y categoría (§2.5) |
| File Reference Registry | `storage/registry.py` (SQLite en `%APPDATA%\PhootFlow\almacenamiento\registro.db`) | `flow_assets.quick_hash`, `asset_id` como alias | SQLite: miles de filas, consultas, atomicidad; JSON no escala |
| Sync Manager | `storage/sync.py` | `ai_core/jobs.py` | Cola persistente, reintentos exponenciales, conflictos |
| Cache Manager | `storage/cache.py` | cachés existentes (se registran) | Inventario, límite, expulsión LRU de lo «eliminable» |
| Backup Manager | `storage/backup.py` | `project_store` versiones | Fase tardía |
| Collaboration / Sharing | `collab/model.py`, `collab/sources.py` | `flow_share` (se convierte en su transporte Drive + compatibilidad) | `doc["shares"]` de Flow se migra a referencias |
| Permission & Policy Engine | `collab/policy.py` | `entitlements` (puerta comercial, aparte) | Permisos del invitado ≠ derechos de licencia |
| Annotation / Review & Approval | `collab/annotations.py`, `collab/approval.py` | `flow_share` estados, `flow_review` PDF | Ligadas a `version_id` |
| Guest Access | Cloud: Edge Function `compartir` | `licencias` (patrón de función con rol de servicio) | Solo con PhootFlow Cloud |
| Content Protection / Watermark | `protection/policy.py`, `protection/watermark.py` | `brand_core` (logos/colores) | Sin Qt, OpenCV |
| Preview Rendition | `protection/renditions.py` | `render(item)` de `flow_share.publish`, miniaturas de cada módulo | Caché por (versión, perfil, invitado) |
| Audit & Activity | Cloud: tabla `actividad`; local: `collab/activity.jsonl` | `historial` (003) como patrón | — |
| Interfaz | `storage_ui.py` (panel en ⚙ del Shell), `collab_ui.py` (diálogo «Compartir…» y panel de actividad) | `ui.SideSheet`, `actions/` | Un solo diálogo para todos los entornos |

### 2.4 Modelo de datos

#### Local (escritorio) — `registro.db`

```text
file_ref      (id UUID, kind, category, owner_scope, created, legacy_ids JSON)        -- identidad lógica
file_version  (id = sha256 contenido, file_id, size, created, role, parent_version, label, locked)
                role ∈ original | working | edited | approved | final
file_location (file_id, version_id?, provider, account, remote_id, path, state, etag, synced_at)
                state ∈ local_only | synced | pending_up | pending_down | conflict | cloud_only | missing
rendition     (id, version_id, kind, profile_id, guest_id?, px, path, created)
                kind ∈ thumb | preview | watermarked | review | approved | download
sync_op       (id, op, file_id, version_id, provider, attempts, next_try, error, created)
cache_entry   (path, owner_module, bytes, last_used, evictable)
```

- `legacy_ids` guarda los `asset_id` antiguos de `flow_assets`: los documentos viejos siguen resolviendo (R6).
- La versión se identifica por **SHA-256 del contenido** (no SHA-1: este sí es una identidad, no una firma rápida).
  Para RAW de 50 MB se calcula en segundo plano; `quick_hash` sirve de prefiltro.

#### Configuración — `almacenamiento.json`

```json
{"schema": 1,
 "accounts": [{"id": "gd1", "provider": "gdrive", "label": "Estudio", "scopes": ["drive.file"]}],
 "rules": [
   {"level": "global",    "category": "*",          "target": {"account": "local", "root": "D:/PhootFlow"},
    "mode": "hybrid", "keep_local": "working", "versions": 10, "backup": false},
   {"level": "product",   "key": "PF-PHO", "category": "photos.original", "target": {"account": "gd1", "root": "Fotografía/Originales"}},
   {"level": "workspace", "key": "signage", "category": "*",             "target": {"account": "gd1", "root": "Rotulación"}},
   {"level": "project",   "key": "<id>",    "category": "deliveries",     "target": {"account": "gd1", "root": "Clientes/Ana"}}
 ]}
```

Categorías: `photos.original`, `photos.raw`, `photos.edited`, `projects`, `designs`, `vectors`, `resources`,
`presets`, `documents`, `videos`, `exports`, `deliveries`, `production`, `backups`.
Resolución: la regla más específica gana (proyecto > categoría dentro de workspace > workspace > producto >
global); a igualdad de nivel, la categoría exacta gana a `*`. Función pura `resolve(context) -> Rule` con pruebas.
Los secretos **no** van aquí: tokens en el Administrador de credenciales de Windows (DPAPI, `keyring`).

#### Colaboración (mismo esquema en local y en Cloud)

```text
share        (id opaco, owner, title, transport drive|cloud, scope_kind project|folder|collection|asset|version,
              source {env, ref}, policy_id, expires, password_hash?, revoked_at, branding_brand_id?)
share_item   (share_id, item_id, file_id, version_id, rendition_id, order, label)     -- lista EXPLÍCITA
principal    (id, share_id, kind guest|user, display, email_hash?, access_code_hash?, revoked_at)
grant        (share_id, principal_id | '*', permissions SET, item_filter?)             -- sin herencia implícita
annotation   (id, share_id, item_id, version_id, parent_id?, author, body, region?{x,y,w,h | pts} normalizada 0..1,
              element_ref?, page?, status open|resolved, created, mentions[])
selection    (share_id, item_id, principal_id, value pick|reject|retouch|album, note, at)
approval     (share_id, item_id, version_id, principal_id, decision approved|changes|rejected, at, comment_id?)
activity     (id, share_id, principal_id, action, item_id?, at, ip_hash?)               -- solo Cloud
protection_profile (id, name, base BASIC|MEDIUM|HIGH|MAXIMUM, watermark{…}, max_px, download{preview,final,original},
                    dynamic_mark bool, link_ttl, require_identity bool, log bool)
```

Permisos (conjunto, no jerarquía): `view, select, comment, annotate, review, approve, download.preview,
download.final, download.original, upload, edit, manage`. Roles = conjuntos con nombre (CLIENT, ART_DIRECTOR,
DESIGN_COLLABORATOR, PHOTOGRAPHER_PARTNER, PRODUCTION_PROVIDER) en datos, editables.

**Herencia:** un Share **fija su lista de elementos al publicarse**; compartir una carpeta crea `share_item`
de lo que hay dentro *en ese momento* (y, si el usuario lo pide, lo que entre después, mediante «seguir la
carpeta»). Un `grant` nunca alcanza nada que no esté en `share_item`; las excepciones se expresan con
`item_filter` (excluir) o con otro grant más estrecho. Así es imposible conceder por accidente lo de fuera (§3.3
del encargo).

#### PhootFlow Cloud (solo si se aprueba D-03)

Migración `004_cuentas.sql`: `cuentas` (auth.users ↔ `licencias.id`), `organizaciones`, `miembros`.
Migración `005_colaboracion.sql`: las tablas de arriba con RLS **con políticas** por `owner`/`miembros`; los
invitados no tienen fila en `auth.users`: entran con un token de acceso que emite la función `compartir`
(JWT corto, firmado, con `share_id` + `principal_id`) y todas sus lecturas pasan por esa función. Storage:
bucket privado `renditions/<owner>/<share>/<item>/<rendition>.jpg`; nunca originales salvo `download.original`.

### 2.5 Modos de trabajo

| Modo | Qué hace en la práctica | Viabilidad hoy |
|---|---|---|
| HYBRID (por defecto) | Copia de trabajo local completa de lo que se está usando; sube al guardar/exportar; trabaja sin conexión | Alta: es casi lo que ya hace la «carpeta sincronizada» |
| CLOUD FIRST | El registro sabe que el archivo está en la nube; al abrirlo se materializa en la caché (`pending_down`), se edita y se sube; se expulsa por LRU | Media: necesita hidratación antes de cada motor (un `ensure_local(file_id)` en las entradas: abrir carpeta de Events, Studio, Edits, `load_source`…) |
| CLOUD PROCESSING | Revelar/IA en servidor | Baja: no hay cómputo remoto; GPU y RAW en servidor = coste alto. **Aplazado** (D-09) |

### 2.6 Flujos principales

```mermaid
sequenceDiagram
  autonumber
  actor F as Fotógrafo (escritorio)
  participant W as Entorno (ShareSource)
  participant C as collab
  participant P as protection
  participant S as storage
  participant T as Transporte (Drive | Cloud)
  actor I as Invitado
  F->>W: Compartir… (selección o proyecto)
  W->>C: items + contexto (entorno, proyecto, personas)
  C->>C: bloqueos de privacidad (publish_blockers, consentimientos)
  C->>P: perfil de protección (CLIENT PHOTO SELECTION…)
  P->>S: versión de cada elemento
  P->>P: rendition con marca (por invitado si es dinámica)
  C->>T: publicar renditions + grants + caducidad
  T-->>I: enlace (Drive) o portal (Cloud)
  I->>T: ver, seleccionar, comentar, aprobar
  F->>C: sincronizar
  C->>T: leer selecciones, anotaciones, aprobaciones
  C->>W: on_feedback → ratings.client, estados, tareas
```

### 2.7 Seguridad y privacidad

- OAuth Drive: pasar a **`drive.file`** (solo lo que PhootFlow crea o el usuario elige con el selector). Leer
  carpetas existentes del usuario exigiría `drive.readonly`/`drive` (restringidos: verificación anual de Google).
  Propuesta: PhootFlow crea su carpeta raíz y trabaja dentro; para importar algo existente, la carpeta
  sincronizada o el selector de Google (Picker) en el navegador.
- Un cliente OAuth **de PhootFlow** verificado, no uno por usuario (R5). Coste: verificación de Google.
- Tokens con DPAPI (`keyring` → Administrador de credenciales). Nunca en JSON, nunca en el repo.
- Drive como transporte no permite: caducidad en enlaces «anyone» (solo en permisos de persona/grupo), contraseña,
  registro de accesos, marca por invitado salvo una carpeta por invitado. `copyRequiresWriterPermission` quita la
  descarga en el visor **pero no protege el archivo** (la URL de la imagen sigue siendo obtenible): por eso la
  protección real es la rendition con marca y resolución limitada.
- Cloud: ids opacos (UUIDv4/128 bits), URLs firmadas de ≤ 10 min, límite de peticiones por token, registro de
  actividad, revocación inmediata (el token del invitado se comprueba contra `revoked_at` en cada llamada).
- Menores y personas identificables: un Share de un proyecto con `publish_blockers` no vacíos no se publica
  (o se publica sin esas fotos, a elección del usuario); `minors` de Nightlife obliga a perfil HIGH o superior
  y prohíbe «anyone with the link».
- IA: nada compartido entra en entrenamiento; `ai_allowed` de Portrait y el consentimiento «entrenar IA» de
  Celebration siguen siendo la única puerta.
- Nunca se promete impedir capturas de pantalla (texto de la interfaz incluido).

### 2.8 Licencias y comercial

Sin sistema paralelo: nuevos códigos en `derechos.GRANTS` (tipo `funcion`) y cuotas con la forma ya fijada en
`modelo_comercial.md` §3.5.

| Derecho / recurso | Qué abre | Notas |
|---|---|---|
| `storage.providers` | Conectar proveedores de nube | Local y carpeta sincronizada: **nunca** condicionados |
| `collab.share` | Compartir por Drive | En todos los productos (ya existe en Flow) |
| `collab.cloud` | Compartir por PhootFlow Cloud (portal) | Servicio con coste |
| `protection.advanced` | Perfiles HIGH/MAXIMUM, marca dinámica | BASIC/MEDIUM en todos |
| recurso `storage.gb` | Almacenamiento en Cloud | cuota por plan |
| recurso `collab.guests` | Invitados activos | cuota por plan |

Los invitados no consumen licencia. Un token v1 sigue dando todo lo que no es servicio con coste.

---

## 3. Dependencias con entornos y workspaces

Cada entorno aporta un **`ShareSource`** (sin Qt): `items(selection) -> [Item]`, `render(item, max_px) -> ruta`,
`context() -> {env, project, people, consent}`, `on_feedback(item, selection|approval|annotation)`.

| Destino | Qué comparte | Qué vuelve | Particularidad |
|---|---|---|---|
| EVENTS | Fotos de la sesión (Entrega/Color o vista con la edición) | `ratings.client`, `ph.fav`, retocar → `ph.enhance`/Studio | Sustituye `Worker.upload` (R1/R2); 500–2000 elementos |
| STUDIO / EDITS | Foto revelada / documento compuesto | Aprobación, anotaciones por región | Versión = archivo exportado |
| GRAPHICS | Páginas del diseño | Anotaciones por elemento (`el["id"]`) | `graphics_engine.thumbnail` |
| VECTOR | Mesas de trabajo | Anotaciones por nodo | Nunca el `.pfvector` salvo `download.final` |
| FASHION | Vistas 3D / patrones | Aprobación | Miniaturas `OffscreenRenderer` |
| FLOW | Documentos, galerías, revisión (lo que ya hay) | Igual que hoy | `doc["shares"]` migra a referencias |
| TATTOO | Diseños (propuestas) | Aprobación del cliente | Marca con identidad del estudio |
| SIGNAGE | Mockup de caras | Aprobación de variante → ya bloquea la variante | Archivos de producción solo rol PRODUCTION_PROVIDER |
| BRAND | Manual, logotipos | Validación | Fuente de la marca de agua y del portal |
| DTF / ENGRAVING | Archivos finales | — | Rol PRODUCTION_PROVIDER, sin vistas |
| CELEBRATION / PORTRAIT / NIGHTLIFE / SPORTS | Galerías de fotos | Selección, álbum | `publish_blockers`, `privacy.minors`, consentimiento por deportista |
| PRODUCT / REAL ESTATE | Campañas, fotos de la propiedad | Aprobación | Real Estate: la etiqueta `disclosure` de edición va visible en la vista |
| Planificados (FOOD, FOOTWEAR, ACCESSORY, AUTOMOTIVE, INTERIOR, JEWELRY, ILLUSTRATION) | — | — | Sin trabajo hasta que existan; usarán el mismo `ShareSource` |

---

## 4. FASE 2 · Plan de implementación (orden recomendado)

| Etapa | Contenido | Depende de | Complejidad | Criterio de aceptación |
|---|---|---|---|---|
| S1 | `storage/registry.py` (SQLite), `FileRef`, versiones por SHA-256, alias de `flow_assets.asset_id` | — | M | Mover una carpeta de sesión no rompe ningún documento de Flow; pruebas sin red |
| S2 | `storage/providers` base + Local + Carpeta sincronizada; `config.py` con `resolve()` por niveles | S1 | M | Las 5 capas de §2.4 se resuelven con pruebas; Events exporta a la carpeta sincronizada por el adaptador |
| S3 | Drive detrás del adaptador; `drive.file`; token con DPAPI; migración del token existente | S2 | M | Mismo comportamiento de `flow_share` con el adaptador; token ya no en JSON |
| P1 | `protection/watermark.py` + perfiles + `renditions.py` | S1 | M | Marca repetida/central/logo/dinámica sobre sintéticas; el original intacto (hash igual) |
| C1 | `collab/model.py` + `policy.py` (permisos, roles, lista explícita) | S1 | M | Prueba: un grant nunca alcanza un elemento fuera del share |
| C2 | `flow_share` como transporte Drive de `collab`; Events usa el mismo camino (fin de R1/R2) | C1, P1, S3 | M | Galería de Events con marca, sin descarga, enlace revocable |
| C3 | Selección explícita y aprobación por versión; vuelta a `ratings.py` | C2 | S | La favorita del cliente aparece en Studio/Flow/XMP |
| C4 | `ShareSource` de Studio, Edits, Graphics, Vector, Fashion y workspaces existentes; acción «Compartir…» del registro | C2 | M | Compartir desde los 7 entornos con un solo diálogo |
| S4 | `SyncManager` + `CacheManager` (hybrid y cloud first con `ensure_local`) | S3 | L | Abrir una sesión cloud-only en Events la hidrata; conflicto = aviso, nunca se pisa |
| K1 | **PhootFlow Cloud** (si D-03): 004/005, función `compartir`, Storage, portal mínimo | C2, D-04 | XL | Invitado sin cuenta de Google selecciona y comenta; revocar corta al momento |
| K2 | Anotaciones por región, actividad, tareas, portal con marca | K1 | L | — |
| S5 | OneDrive, Dropbox, S3/MinIO; backup | S3 | M c/u | — |
| X | CLOUD PROCESSING | — | XL | Aplazado |

Pruebas: todas sin red real (Drive en memoria como hoy, servidor local para HTTP como en `academy.sources`),
imágenes sintéticas, paridad Python/TS si los permisos se evalúan también en la función.

## 5. Riesgos principales

| Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|
| Verificación de Google para el cliente OAuth | Alta | Alto | `drive.file` (no restringido) + carpeta sincronizada como alternativa sin OAuth |
| RGPD al alojar fotos de clientes (Cloud) | Alta | Alto | Solo renditions con marca, caducidad por defecto, región UE, contrato de encargado; decisión explícita D-03 |
| Coste de almacenamiento/egreso en Cloud | Media | Medio | Renditions ≤ 2048 px, cuotas `storage.gb`, borrado al caducar |
| Romper documentos existentes al cambiar ids | Media | Alto | `legacy_ids` + migración idempotente con prueba sobre documentos reales de ejemplo |
| Rendimiento del hash de 2000 RAW | Media | Medio | Hilo de fondo, `quick_hash` primero, caché por (ruta, tamaño, mtime) |
| Hidratación en motores que abren rutas por todas partes | Alta | Medio | Empezar por HYBRID; `ensure_local` solo en las puertas de entrada |
| Sesiones en paralelo tocando `flow_share`, `app.py`, `drive.py` | Alta | Medio | Implementar por etapas pequeñas con commits aislados |

## 6. Estado de implementación

| Etapa | Estado |
|---|---|
| Fase 0 auditoría | Hecha (este documento) |
| Fase 1 arquitectura | Aprobada (15/12/2026), con Cloud (D-03) |
| S1 File Reference Registry | **Hecha**: `storage/registry.py` (SQLite WAL, UUID + versiones SHA-256 + ubicaciones + alias de `flow_assets.asset_id`; alta idempotente, cambio = versión nueva, movido = misma identidad, `find_moved`, `add_version`, `lock`, `duplicates`, `import_flow_library` sin tocar la biblioteca). Pruebas: `tests/test_storage_registry.py`. Aún no lo usa ningún entorno: la conexión con `flow_assets` y Events va con S2 |
| S2 Proveedores + configuración | **Hecha**: `storage/providers/` (`StorageProvider` con `caps`, `Entry` —`cloud_only` = marcador de posición de Archivos a petición—, `Quota`, `Account` sin secretos; `clean_path` nunca sale de la raíz; `write_from` no pisa en silencio: mismo contenido = nada, otro = `Conflict`, pisar solo con `overwrite=True`, escritura en «.part» + `os.replace`; borrar = papelera con `engine.send_to_trash`). `LocalProvider`, `SyncedFolderProvider` (Drive para escritorio, OneDrive, Dropbox; `detect()` lee variables de OneDrive, `info.json` de Dropbox y «Mi unidad»/«My Drive» en las unidades). `storage/config.py` (`almacenamiento.json`: cuentas y reglas global/product/workspace/project × «*»/grupo/categoría, `resolve` campo a campo con `why`, `expand` de `{year}/{client}/{project}…`, `destination`, `problems`, archivo dañado apartado, claves desconocidas conservadas; sin reglas = como hoy). Events: la «carpeta sincronizada» copia con el proveedor (lo que no cambió no se vuelve a escribir). Pruebas: `tests/test_storage_providers.py`. **Cambio de plan:** conectar el registro a `flow_assets` y a Events pasa a la S4: dar de alta 2000 fotos lee cada archivo y tiene que ir en segundo plano con el `SyncManager` |
| S3 Drive + token seguro | **Hecha salvo el permiso**: `storage/secrets.py` (`SecretFile`: dict JSON cifrado con DPAPI `CryptProtectData`, ámbito del usuario de Windows y entropía propia; escritura atómica; dañado o de otro usuario = `SecretError`). No se usa el Administrador de credenciales: es global al usuario y limita a 2560 bytes. `drive.Drive` guarda el permiso en `drive_token.bin` cifrado; el `drive_token.json` en claro de antes se migra al leerlo y se borra; desconectar borra los dos. `drive.py` gana `metadata`, `children` (todas las páginas, nombre escapado), `download` («.part» + renombrar), `move` y `quota`. `storage/providers/gdrive.py` (`GoogleDriveProvider`, `"gdrive"` en `PROVIDERS`): rutas de nombres sobre ids con caché solo de carpetas; `write_from` compara el MD5 de Drive (igual = nada, distinto = `Conflict`; `overwrite=True` sustituye el contenido **del mismo archivo**: conserva id, enlace, comentarios y versiones de Drive); archivo donde se esperaba carpeta = `Conflict`; `duplicates_in` (Drive admite nombres repetidos; se usa el primero); borrar = papelera de Drive; `share_link`. Pruebas: `tests/test_storage_gdrive.py` (Drive falso en memoria + servidor local) y `tests/test_all.Drive`. **Pendiente de decisión de David:** pasar `SCOPE` a `drive.file` (D-05). Con ese permiso la app solo ve lo que ella creó o lo que el usuario elige con el selector de Google, así que dejarían de funcionar «subir a una carpeta de Drive pegada» de Events y las carpetas de Flow elegidas por enlace; necesita el Google Picker (web) o crear siempre la carpeta desde la app, y volver a conectar. `flow_share` y Events siguen llamando a `drive.Drive` directamente hasta la C2 |
| S4 Estado y modo híbrido | **Hecha la parte a) y b) del plan** (`docs/hoja_de_ruta/plan_almacenamiento_S4.md`): cuatro modos en `storage/config.py` (local, share, hybrid, cloud_cache; `cloud_first` es alias); `storage/status.py` = contrato con LIBRARY del §10 (estados por archivo con sus acciones y el motivo cuando no se puede, `estimate`, `request`, `job`, `cancel`, `changes_since`, `in_state`, `sync_folder`); `storage/sync.py` = cola en `almacenamiento\cola.db` (reanudable, prioridades, tope de banda, alta y hash en su hilo, reintentos). Nunca pisa: una copia nuestra más antigua en la nube pasa a «Versiones anteriores/»; una cambiada por otra persona deja lo nuestro al lado como «(conflicto, equipo, fecha)»; al bajar, si hay otro contenido, al lado. «Liberar espacio»: MD5 de la nube comprobado justo antes, archivo sin cambios desde que se pidió, a la Papelera; nunca originales ni en local/share. Registro: `set_location`, `set_location_state`, `remove_location`, `bulk`, `under`; un archivo liberado que vuelve se reconoce. Arreglado en el proveedor de Drive: un archivo subido con otro nombre se quedaba con el del archivo local. 10.000 archivos: pedir ≈2 s y el estado ≈1 s (stat). Pruebas: `tests/test_storage_status.py`. **Falta**: caché (paso 4, con aviso previo), pantalla de LIBRARY (sesión de Library) y ganchos en los módulos (`sync_folder` al acabar etapas) |
| S5…X | Sin empezar |
