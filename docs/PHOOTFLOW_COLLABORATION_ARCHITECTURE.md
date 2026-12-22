# PHOOTFLOW COLLABORATION · Auditoría (Fase 0) y arquitectura propuesta

Estado: **arquitectura aprobada por David el 17/12/2026**, con D-13, D-14, D-15, D-16 y D-20. Siguen pendientes
D-17, D-18, D-21, el momento de D-05 y el precio. Hechas: C1 (núcleo `collab/`, 89738d2) y P1 (marca de agua básica,
218a669). **Ajustado el 17/12/2026 a la regla 0** (PhootFlow Cloud no aloja archivos de clientes ni sus derivados) y
al estudio de escala aprobado (`docs/PHOOTFLOW_ESCALA.md`, ES-01…ES-22): lo que cambia está en §14 y manda sobre lo
que diga el resto del documento. Trabajo en equipo con cuenta (organizaciones, Workspaces, PDM):
`PhootFlow Capture Live/docs/16_*` (D-43…D-48).
Fecha: 17/12/2026, sobre el árbol de trabajo de `main` (con cambios sin commit de otras sesiones).

Este documento **amplía** (no sustituye) `docs/PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md` (arquitectura
común Storage + Collaboration + Protection, aprobada el 15/12/2026) y `docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`
(D-01…D-12). Lo que allí ya está decidido no se repite: aquí se baja al detalle de COLLABORATION y se corrige lo
que la auditoría nueva ha encontrado (sobre todo ENTITY HUB y LIBRARY, que no existían el 15/12).

Documentos hermanos:

| Documento | Qué contiene |
|---|---|
| `PHOOTFLOW_PERMISSION_MODEL.md` | Permisos, roles, alcance, herencia, evaluación y paridad Python/TS |
| `PHOOTFLOW_COLLABORATION_FLOWS.md` | Los tres flujos de validación (fotógrafo, club, agencia) paso a paso |
| `PHOOTFLOW_COLLABORATION_ROADMAP.md` | Fases, dependencias, tamaños y criterios de aceptación |
| `PHOOTFLOW_PLATFORM_STATUS.md` | Estado real de los servicios de plataforma (una tabla viva) |
| `PHOOTFLOW_ARCHITECTURE_DECISIONS.md` | D-13…D-21 propuestas por esta auditoría |

---

## 0. Resumen para David

1. **No hay colaboración real todavía; hay cuatro trozos que no se hablan.** Flow comparte galerías y revisiones
   por Drive (`flow_share`), Brand Studio comparte su paquete por Drive (`brand_core/package.py`), Events sube
   «Editadas» por su cuenta con enlace público para siempre (`app.py` `Worker.upload`) y ENTITY HUB tiene
   miembros, roles, comentarios, decisiones y un «plan de portal»… que no sale del equipo (`transport = None`).
2. **No existe ninguna persona más que tú.** No hay usuarios, organizaciones ni sesiones de invitado: la identidad
   es la licencia + el equipo. Los «miembros» de ENTITY HUB son fichas con nombre, no cuentas. Por eso hoy ningún
   permiso se puede **hacer cumplir** a otra persona: solo decide qué sale del equipo.
3. **La interfaz promete más de lo que hay.** El botón «Compartir portal» de Library solo enseña la configuración;
   no publica nada. Los miembros de ENTITY HUB no reciben nada.
4. **Lo bueno: el vocabulario ya es uno.** ENTITY HUB usa exactamente los permisos de la arquitectura de
   COLLABORATION (`view, select, comment, annotate, review, approve, download.*, upload, edit, manage`), su
   `portal_plan` ya tiene la forma de un Share (lista explícita + un grant por persona) y la privacidad de LIBRARY
   ya bloquea lo que no se puede publicar. **COLLABORATION no tiene que inventar casi nada: tiene que unir.**
5. **Hay tres formas distintas de decir «esta versión»**: la firma SHA-1 del JPG subido (`flow_share`), la fecha de
   modificación (`entity_hub.decide`) y el SHA-256 del registro de Storage (`storage.registry`, que nadie usa aún).
   Una aprobación tiene que atarse a una versión inmutable: propongo el SHA-256 del registro para todo.
6. **Hay siete sitios con estados de revisión/aprobación** (Flow, ENTITY HUB, LIBRARY, Brand aplicaciones, Brand
   manual, Signage, Tattoo…) y **cinco registros de actividad** distintos. COLLABORATION debe ser el único motor de
   revisión; los estados de cada módulo pasan a ser su reflejo.
7. **Drive llega hasta donde llega.** Sirve para compartir, comentar y entregar hoy, pero no permite elegir con un
   botón, aprobar con identidad, caducar un enlace abierto, poner contraseña, revocar a una sola persona de un
   enlace ni registrar quién vio qué. Para eso hace falta **PhootFlow Cloud** (D-03, ya aprobada para después de lo
   local). La arquitectura es la misma con los dos transportes; lo que cambia es qué se puede garantizar.
8. **Marca de agua: no existe ni una línea.** Antes de dejar compartir fotos de clientes desde más sitios, hay que
   tener las versiones reducidas con marca (P1). Propongo adelantar esa parte de Content Protection.
9. **Orden propuesto** (pensando en los 7 módulos + LIBRARY primero): núcleo local `collab/` → protección básica →
   transporte Drive único (Events, Flow, Brand por el mismo camino) → selección y lo que vuelve del cliente →
   revisión y aprobación por versión → «Compartir…» en los 7 módulos y la pantalla COLLABORATION HUB → PhootFlow
   Cloud (invitados, portal, aprobaciones con identidad) → portales de ENTITY HUB → equipos y tareas → protección
   avanzada. Los workspaces, después, por adaptadores.
10. **Decisiones que necesito de ti** (detalle en §13): D-13…D-21, sobre todo dónde vive la verdad de la
    colaboración, cómo identifica a un invitado, el proveedor de correo y dónde va el portal web.

---

## 1. Estado real de FLOW REVIEW, GALLERY y DELIVERY

| Pieza | Código | Lo que hace de verdad | Lo que **no** hace | Estado |
|---|---|---|---|---|
| GALLERY | `flow_share.gallery_items`, `publish` | Fotos de la biblioteca de Flow → JPG ≤ 2048 px (`render(item)`) → carpeta de Drive con enlace «cualquiera con el enlace puede comentar». Subida incremental por SHA-1 del JPG; lo quitado va a la papelera de Drive | Elegir con un botón (la «favorita» se **deduce del texto** del comentario, `verdict`); marca de agua; caducidad; invitados con nombre; descargar controlado | PARTIAL |
| REVIEW | `flow_share.review_items`, `item_status`, `set_status`, `reply`, `flow_review.export_pdf` | Páginas del documento → JPG → Drive; comentarios leídos con `sync`; estado por archivo pending/approved/changes/noted (último comentario con veredicto, o fijado a mano); responder y resolver en Drive; informe PDF | Atar la aprobación a una versión (al reenviar se **sustituye el contenido del mismo archivo**: la aprobación anterior queda sobre otra imagen); saber quién aprobó de forma verificable; anotaciones por región; varias personas aprobadoras | PARTIAL |
| Avisos | `flow_notify` | Cuenta comentarios nuevos por compartición (sondeo a demanda) | Notificar fuera del documento abierto; preferencias; correo | PARTIAL |
| DELIVERY | `flow_render.DELIVERY`, `delivery_size` | Tamaños de exportación para web y redes | No es una entrega: no hay paquete, destinatario, registro de descarga ni «entregado» | MISSING como entrega (IMPLEMENTED como exportación) |
| PRINT & FABRICATION | `production.py`, `production_core.py` | Perfiles de fabricante, preflight, PDF con cajas, DXF/SVG/EPS | Enviar al proveedor, que confirme recepción o apruebe la prueba | MISSING como colaboración |
| COLLECTIONS | `flow_assets.Library` (colecciones, carpetas inteligentes) | Agrupar recursos de Flow por referencia | Compartir una colección (hay que pasar sus fotos a mano a una galería) | PARTIAL |
| STORY / ALBUMS | `flow_story`, `flow_moments`, `flow_templates` | Maquetar con fotos, capítulos | Selección del cliente para el álbum | MISSING |
| BRAND (portal de marca) | `brand_core/package.py` | Paquete ZIP de marca → Drive solo lectura; actualizar en el mismo enlace; caducidad **manual** (aviso, nunca se cierra solo) | Permisos por persona, portal con navegación | PARTIAL |

Pruebas: `tests/test_flow_share.py` (Drive en memoria: la costura del transporte existe y está probada),
`tests/test_brand_family.py`. **Nada se ha probado con una cuenta de Drive real.**

Conclusión: FLOW REVIEW/GALLERY es la mejor base que hay y debe convertirse en el **transporte Drive** de
COLLABORATION (D-10, ya aprobada), no en un sistema aparte. Su modelo (`doc["shares"]` dentro del `.pfflow`) se
migra a referencias de COLLABORATION; sus estados pasan a ser una vista del motor de revisión.

## 2. Funcionalidades colaborativas existentes (todas)

| Funcionalidad | Dónde | Qué sirve de verdad | Estado |
|---|---|---|---|
| Compartir por Drive (galería/revisión) | `flow_share`, pestaña «Compartir» de `flow.py` | Sí, con las limitaciones de §1 | PARTIAL |
| Compartir «Editadas» de Events | `app.py` `Worker.upload` (≈l. 420–460) | Sube y da enlace **público de lectura sin caducidad** | NEEDS REFACTOR (riesgo R2) |
| Paquete y «portal» de marca | `brand_core/package.py`, sección «Portal» de Brand Studio | Sí (Drive, solo lectura) | PARTIAL |
| Miembros, roles y alcance | `entity_hub.Hub.add_member`, `roles.json`, `visible_assets`, `can` | Cálculo correcto de «qué vería cada uno»; **nadie lo recibe** | PARTIAL (motor) / MISSING (efecto) |
| Comentarios y decisiones por activo | `entity_hub.comment`, `decide`, `review_state` | Solo los escribe el dueño en su equipo («Tú», `OWNER`); decisión atada a `mtime` | NEEDS REFACTOR |
| Plan de portal | `entity_hub.portal_plan` | Lista explícita + grants, fuera lo privado | PARTIAL (`transport = None`) |
| Botón «Compartir portal» | `library_ui.py` l. ≈1420, `portal()` | Enseña el área «Colaboración» o la configuración; **no publica** | Interfaz sin efecto |
| Revisión en Library | `library_ui.AssetPanel.decide` | Aprobar / pedir cambios como «Tú» | PARTIAL (es una anotación local) |
| Estado de activo «aprobado/entregado» | `library.catalog.STATUSES`, `update_asset` | Etiqueta del catálogo con rastro | PARTIAL (no ligado a versión) |
| Valoración del cliente | `ratings.py` campo `client` | Se lee en Studio, XMP, Flow, Library | IMPLEMENTED (nadie lo rellena desde fuera) |
| Favorita de Events | `engine.Photo.fav`, `revision.json`, XMP rating 5 | Sí, del fotógrafo | IMPLEMENTED (no del cliente) |
| Aprobación de variante | `signage.model` (aprobar bloquea la variante; `unlock_variant`) | Sí, local | IMPLEMENTED local |
| Estados de propuesta | `tattoo.model.STATUSES`, `brand_core.applications.STATUS` (aprobada → copia en borrador), `brand_core.guidelines.approved_version` | Sí, local | IMPLEMENTED local |
| Responsables y equipo | `celebration` (`team`, responsable por momento, `overlaps`) | Planificación, no tareas | PARTIAL |
| Pasos de proyecto | `entity_hub.new_project`, `set_step` (`STEP_STATES`) | Pasos con estado por proyecto/campaña | PARTIAL (sin responsable ni fecha) |
| Consentimientos | `celebration._consent` (reutilizado por `sports`), `portrait CONSENT_USES` + `ai_allowed`, `nightlife privacy.minors` | Sí | IMPLEMENTED (ver §6, D3) |
| Privacidad al publicar | `library.catalog.privacy` | Bloquea por `depicts` confirmado + consentimiento | PARTIAL (no ve Portrait ni Nightlife) |
| Avisos | `flow_notify`, avisos de caducidad de `brand_core.package.due` | A demanda | PARTIAL |
| Registro de actividad | `entity_hub` `log` (2000), `library` `trail`/`history`, `sports` `log`, `dtf`/`signage` `log`, `historial` (Supabase, solo administración) | Cada uno el suyo | PARTIAL, disperso |

## 3. Sistemas de permisos existentes

| Sistema | Qué controla | Dónde se evalúa | ¿Sirve para COLLABORATION? |
|---|---|---|---|
| Derechos comerciales | Qué entornos, workspaces y funciones abre **la licencia** | `derechos.py` / `derechos.ts` (paridad probada), `entitlements.py`, `workspaces/gate.py` | Sí, como **puerta comercial** (D-12: `collab.*`, `protection.*`, cuotas). **No** son permisos de personas |
| Permisos de ENTITY HUB | Qué puede cada miembro de una entidad | `entity_hub.Hub.can`, `visible_assets`, `member_permissions` (rol + `extra` − `denied`, alcance por áreas/proyectos/entidades) | **Sí: es el embrión del motor.** Se extrae a `collab/policy.py` |
| Visibilidad de LIBRARY | `perms.visibility` private/team/client/public por activo y entidad; `perms.portal = false` | `library.catalog` | Sí, como **techo** del activo (nunca más que lo que diga su visibilidad) |
| Privacidad de LIBRARY | Publicable o no (personas sensibles, documentos sensibles) | `library.catalog.privacy` | Sí, como **bloqueo** previo a publicar |
| Consentimientos | Imagen, publicar, caras, IA, por persona | `celebration`, `sports`, `portrait` | Sí, a través de `privacy` (hay que ampliar adaptadores) |
| Roles de Drive | `reader`/`commenter` para «anyone» | `drive.share_link` | Solo como **transporte** (no expresa `select`, `approve` ni descargas) |
| RLS de Supabase | Tablas de licencias: RLS sin políticas, solo rol de servicio | `001`–`003` | Patrón para Cloud (políticas nuevas en 005) |

No hay usuarios, grupos, organizaciones ni sesiones de invitado: **ningún permiso se puede imponer a otra persona
hoy**. «Permisos efectivos calculados en backend» (§4.4 del encargo) solo es posible con PhootFlow Cloud. Antes
de Cloud, el motor local decide **qué sale del equipo y con qué rol de Drive**; eso ya es una barrera real (lo
que no se publica no se puede ver), pero no distingue entre dos personas con el mismo enlace.

## 4. Arquitectura actual de LIBRARY y Asset Management

| Pieza | Identidad | Versiones | Notas para COLLABORATION |
|---|---|---|---|
| `library.catalog` (SQLite) | `asset_id` = SHA-1 de la ruta normalizada (= `flow_assets.asset_id` = `registry.legacy_asset_id`); columna `file_ref` vacía hasta S4 | No: solo `mtime`/`size` | Es **el catálogo** que COLLABORATION referencia (D-08 de la otra arquitectura + §12 del encargo). Entidades `lib:`, `brand:`, `sports:…`, `session:<huella>`; relaciones con estado; `assets_of`, `closure`, `find`, `privacy`, `trail` |
| `library.modules` | Lee los 7 módulos (solo lectura, caché por firma) | Deduce `derived_from` / `used_in` | Lo que vuelve del cliente debe escribirse en el módulo (ratings, revisión) y LIBRARY lo verá solo |
| `library.link` | `open_target`, `entity_target`, arrastre | — | «Abrir el comentario en su módulo» = `open_target` + `Shell.open_in` |
| `library.exports.record_export` | Alta de lo exportado fuera | `derived_from` confirmada | Las renditions de compartir **no** deben entrar en LIBRARY (son derivados técnicos) |
| `storage.registry` (SQLite) | `file_ref` UUID estable + `file_version` SHA-256 + ubicaciones + `legacy_id` | **Sí**, inmutables; `lock` | Es el **ancla de versión** que necesitan selección, anotación y aprobación. Aún no lo usa ningún módulo |
| `flow_assets.Library` (JSON) | SHA-1 de ruta | No | Colecciones de Flow; se comparten como contenedor por adaptador |
| `ratings.py` | Por foto, junto a sus ajustes de Studio | — | Destino natural de la selección del cliente (`client`) |
| Miniaturas | Dispersas por módulo (`flow_render.thumbnail`, `graphics_engine.thumbnail`, `product/thumbs`, `fashion_gl.OffscreenRenderer`…) | — | Base del servicio de renditions (P1) |

Problema central: **el id de LIBRARY cambia si se mueve el archivo** y no distingue versiones; el registro sí,
pero nadie lo alimenta todavía (va en S4). COLLABORATION necesita las dos cosas (§7.3).

## 5. Modelo de datos reutilizable

| Necesidad del encargo | Se reutiliza | Se crea |
|---|---|---|
| Activos, colecciones, carpetas, sesiones | LIBRARY (activos, entidades, `assets_of`), `flow_assets` colecciones, `session:<huella>` | Nada |
| Proyectos, campañas, entidades | Entidades de LIBRARY (`project`, `campaign`, `client`, `brand`, `sports_club`…), proyectos de cada workspace por adaptador | Nada (no hay otro sistema de proyectos) |
| Versiones | `storage.registry.file_version` (SHA-256, `lock`, `role` approved/final) | Rellenar desde COLLABORATION al compartir (alta perezosa de lo compartido) |
| Roles y permisos | `assets/entity_hub/roles.json` (vocabulario completo) | Mover a `assets/collab/roles.json` como **fuente única**; ENTITY HUB lo lee de ahí |
| Miembros | `entity_hub` `members` (nombre, rol, alcance, email) | `principal` común; los miembros de ENTITY HUB pasan a ser principals del espacio de la entidad |
| Comentarios y decisiones | `entity_hub` `reviews`, `flow_share` `comments` | `comment`, `annotation`, `approval` comunes, con versión |
| Plan de portal | `entity_hub.portal_plan` | Lo publica COLLABORATION (Share con `scope = entity`) |
| Apariencia del portal | `entity_hub.appearance` + `brand_core` (logo, paleta) | Nada |
| Privacidad | `library.catalog.privacy`, consentimientos | Ampliar a Portrait y Nightlife (adaptadores) |
| Selección | `ratings.client`, `Photo.fav`, `flow_share.favorites` | `selection` + `selection_item` con propósito |
| Transporte | `flow_share` + `drive.py` + `storage/providers/gdrive.py` | Interfaz `Transport` (Drive hoy, Cloud mañana) |
| Avisos | `flow_notify` | Bandeja común `collab.inbox` |
| Actividad | `entity_hub` log, `library` trail | `activity` común, solo añadir |
| Pasos y tareas | `entity_hub` `set_step` | `task` mínima ligada a objetivo |
| Comercial | `derechos.GRANTS`, cuotas de `modelo_comercial.md` §3.5 | Códigos `collab.*` (D-12) |
| Servidor | Supabase (proyecto, Edge Functions, patrón `licencias`) | Migraciones 004/005 y función `compartir` (solo con K1) |

## 6. Duplicidades y riesgos detectados

| # | Duplicidad / riesgo | Dónde | Propuesta |
|---|---|---|---|
| D1 | Tres caminos a Drive para compartir | `flow_share`, `brand_core.package._upload`/`share_package`, `app.Worker.upload` | Un solo transporte Drive en `collab/transport/drive.py` (sobre `flow_share`) — D-10 |
| D2 | Dos motores de revisión con anclas distintas | `flow_share` (SHA-1 del JPG + texto), `entity_hub.decide` (`mtime`) | Un motor (`collab/review.py`) con ancla `version_id` SHA-256 — D-15 |
| D3 | Consentimientos en tres formas | `celebration._consent` (también Sports), `portrait CONSENT_USES`, `nightlife privacy.minors`; `library.privacy` solo ve los dos primeros | Adaptadores de privacidad para Portrait y Nightlife en LIBRARY; `collab` solo pregunta a `privacy` |
| D4 | Siete juegos de estados «aprobado» | Library, Flow, ENTITY HUB, Brand aplicaciones, Brand manual, Signage, Tattoo (+ DTF, Portrait, Celebration como estado de proyecto) | Estados de **revisión** en COLLABORATION; los de **proyecto** se quedan en su módulo y se actualizan por `on_feedback` |
| D5 | Cinco registros de actividad | ENTITY HUB, LIBRARY, Sports, DTF, Signage | `collab.activity` para lo colaborativo; los de cada módulo siguen para su dominio y COLLABORATION los lee (no los copia) |
| D6 | Tres «favoritas» | `Photo.fav` (fotógrafo), `ratings.client`, `flow_share.favorites` (deducida) | Selección explícita; `ratings.client` como único destino de la del cliente |
| D7 | Dos portales | `brand_core.package` (Drive) y `entity_hub.portal_plan` | Ambos son Shares de COLLABORATION (`scope` brand-package / entity) |
| D8 | Roles definidos en un asset de ENTITY HUB | `assets/entity_hub/roles.json` | Fuente única en `assets/collab/roles.json` |
| D9 | `perms.visibility` de LIBRARY y grants | `library.catalog` | La visibilidad es techo; los grants dan acceso concreto. Nunca dos fuentes de «quién lo ve» |
| R1 | «Editadas» público para siempre | `app.py` | Primera cosa que se corrige (C2) |
| R2 | Aprobación sobre algo que luego cambia | `flow_share.publish` (`update_content`) y `entity_hub` (`mtime`) | Version pinning; al reenviar, versión nueva y aprobación anterior queda en la vieja |
| R3 | Veredicto deducido del texto | `flow_share.verdict` | Solo sugerencia; aprobar = acción explícita (Cloud) o confirmación del dueño (Drive) — D-20 |
| R4 | Interfaz sin efecto («Compartir portal») | `library_ui` | Hasta C2: rotular «Configurar portal (sin publicar)» — lo hace la sesión de Library |
| R5 | Identidad de quien comenta en Drive | Drive da `displayName`, a veces `emailAddress` | Principal «sin verificar»; nunca puede aprobar con efecto sin confirmación |
| R6 | El PC como servidor | caducidades de `brand_core` y de la propuesta S4 §12 | Decir en la interfaz: «caduca cuando PhootFlow esté abierto»; con Cloud, real |
| R7 | Fotos de menores y RGPD | Celebration, Sports, Nightlife, Portrait | Política de compartir (§10) + región UE + contrato de encargado con Cloud |
| R8 | Sesiones paralelas en los mismos archivos | `flow.py`, `app.py`, `library_ui.py`, `entity_hub/hub.py` | `collab/` sin Qt y nuevo; los enganches en cada módulo, por su sesión dueña |

---

## 7. Arquitectura objetivo

### 7.1 Principios (además de los de §2.1 de la arquitectura común)

1. **COLLABORATION no tiene catálogo, ni proyectos, ni usuarios propios.** Referencia activos y entidades de
   LIBRARY, versiones del registro de Storage, proyectos de ENTITY HUB/workspaces y cuentas de Cloud (D-04).
2. **Todo lo colaborativo vive en un espacio** (`space`) anclado a un contexto que ya existe: una entidad, un
   proyecto o campaña, una sesión de Events, un documento (Flow, Graphics, Vector, Fashion) o una selección suelta.
   El espacio no copia el contexto: lo apunta.
3. **Toda decisión se ata a una versión inmutable** (`version_id` = SHA-256 del registro). Una versión nueva nunca
   hereda aprobaciones, selecciones ni marcadores.
4. **Lo que sale del equipo es una lista explícita** (D-08). Compartir una carpeta, colección o entidad resuelve
   su contenido al publicar; «seguir» es una opción explícita que vuelve a resolver y avisa de lo nuevo.
5. **Un solo motor de permisos** (`collab/policy.py`, puro), con el mismo algoritmo en la función de Cloud
   (paridad probada como `derechos.py`/`derechos.ts`).
6. **Dos transportes, un modelo**: Drive (hoy, con límites declarados) y PhootFlow Cloud (después). La interfaz
   dice qué garantiza cada uno; nunca promete lo que el transporte no cumple.
7. **Lo que vuelve no pisa nada**: selecciones, comentarios y aprobaciones llegan como propuestas a la bandeja y
   se aplican al módulo dueño por su adaptador (`on_feedback`), con deshacer cuando el módulo lo tiene.
8. **Contextual, no invasivo**: una acción «Compartir…» y un panel de colaboración comunes, declarados en el
   registro de acciones (`actions/`); cada módulo solo aporta su `ShareSource`.

### 7.2 Componentes

```mermaid
flowchart TB
  subgraph MOD[7 módulos + workspaces]
    EV[Events] & ST[Studio] & ED[Edits] & GR[Graphics] & VE[Vector] & FA[Fashion] & FL[Flow] & WS[Workspaces]
  end
  MOD -->|ShareSource: items · render · context · on_feedback| CORE
  subgraph UI[Interfaz común Qt]
    HUB[COLLABORATION HUB<br/>pantalla del Shell]
    DLG[Diálogo «Compartir…»]
    PAN[Panel contextual<br/>comentarios · revisión · actividad]
  end
  UI --> CORE
  subgraph CORE[collab/ · sin Qt]
    SP[spaces] --> SH[shares]
    PO[policy · permisos efectivos]
    SE[selection] & AN[comments · annotations] & RV[review · approval] & TK[tasks]
    AC[activity] & IN[inbox · notificaciones]
    TR{{transport}}
  end
  CORE --> LIB[LIBRARY<br/>activos · entidades · privacy]
  CORE --> EH[ENTITY HUB<br/>áreas · plantillas · proyectos]
  CORE --> REG[storage.registry<br/>file_ref · version_id]
  CORE --> PRO[protection/<br/>renditions · watermark · perfiles]
  TR --> DRV[Drive · flow_share + gdrive]
  TR --> CLD[PhootFlow Cloud<br/>Auth · Postgres RLS · función compartir<br/>sin archivos de clientes: regla 0]
  CLD --> POR[Portal web de invitados]
  LIC[derechos / entitlements] -.puerta comercial.-> CORE
```

| Módulo | Responsabilidad | Reutiliza |
|---|---|---|
| `collab/model.py` | Esquema, validación, ids opacos, `clean_*` que conservan claves desconocidas | Patrón de `brand_core.model`, `academy.model` |
| `collab/store.py` | `%APPDATA%\PhootFlow\colaboracion\colab.db` (SQLite WAL, D-11) | Patrón de `library.catalog` y `storage.registry` |
| `collab/refs.py` | Resolver `CollabRef` ↔ LIBRARY ↔ registro; alta perezosa de versiones de lo compartido | `library.catalog`, `storage.registry` |
| `collab/policy.py` | Permisos efectivos, alcance, techo de visibilidad, privacidad, explicación del «porqué» | Lógica de `entity_hub.can`/`visible_assets` (se extrae) |
| `collab/spaces.py` · `shares.py` | Espacios, participantes, invitaciones, Shares y su resolución | `entity_hub.portal_plan`, `flow_share` modelo |
| `collab/selection.py` | Selecciones con propósito y su vuelta | `ratings`, `engine` revisión |
| `collab/annotations.py` | Comentarios, hilos, menciones, anclas (§7.5) | `flow_share` comentarios, `entity_hub.comment(region=)` |
| `collab/review.py` | Solicitudes de revisión, participantes, aprobaciones por versión, estados | `flow_share.item_status`, `entity_hub.decide`, `flow_review` PDF |
| `collab/tasks.py` | Tareas ligadas a objetivo | Pasos de `entity_hub` |
| `collab/activity.py` · `inbox.py` | Registro solo-añadir; bandeja y preferencias | `flow_notify` |
| `collab/sources/` | `ShareSource` por módulo (Events, Studio, Edits, Graphics, Vector, Flow, Fashion; después workspaces) | Lectores de `library.modules` |
| `collab/transport/{base,drive,cloud}.py` | Publicar, sincronizar, revocar | `flow_share`, `drive.py`, `storage/providers/gdrive.py` |
| `protection/` | Perfiles, marca de agua, renditions, política de descarga (arquitectura común §2.3) | `export_formats`, `brand_core` |
| `collab_ui/` (Qt) | HUB, diálogo, panel, visor de anotaciones | `workspaces/view_kit`, `library_ui` patrones, `docs/estilo_comun.md` |

### 7.3 Referencias: qué se guarda de cada cosa compartida

```text
CollabRef = {
  kind:       asset | entity | collection | folder | document | page | artboard | piece | step
  asset_id:   id de LIBRARY (SHA-1 de ruta; para encontrarlo y abrirlo hoy)
  file_ref:   UUID del registro (identidad estable; sobrevive a mover y a la nube)
  version_id: SHA-256 del contenido (lo que se vio, se eligió o se aprobó; inmutable)
  entity:     ref de LIBRARY (lib:…, brand:…, sports:…, session:…) cuando el objeto es una entidad
  sub:        {page_id | artboard_id | element_id | piece_id | frame} cuando el objeto es parte de un documento
  env:        módulo dueño (para abrirlo con Shell.open_in y para on_feedback)
}
```

- Al compartir, `collab/refs.py` registra en `storage.registry` **solo lo compartido** (no las 10.000 fotos):
  hashear lo que se va a publicar es inevitable igualmente para la rendition.
- Si el archivo se mueve, el `asset_id` cambia pero `file_ref` no: se resuelve por el registro (`legacy_ids`).
- Documentos compuestos (Flow, Graphics, Vector): la versión es la del **documento exportado para revisión**
  (la rendition de la página/mesa), con su `version_id`; el `sub` dice qué página o mesa.

### 7.4 Modelo de datos

Amplía el de la arquitectura común (§2.4, «Colaboración»). Mismo esquema en local (`colab.db`) y en Cloud (007,
ID-14). En Cloud, `owner_scope` es **`organizacion_id not null`** en **todas** las tablas (la organización personal
para quien trabaja solo, ES-04; R-14) y `activity.seq` es por organización (R-03). En local puede seguir igual.

```text
space          (id, owner_scope, kind entity|project|session|document|adhoc, context CollabRef, title, created,
                status active|archived, settings{appearance, default_role, protection_profile})
principal      (id, kind owner|member|guest|link, display, email_hash?, account_id? (Cloud), verified bool,
                created, revoked_at?)
participant    (space_id, principal_id, role_id, scope{areas[], projects[], entities[], items[]}, extra[], denied[],
                invited_by, invited_at, expires?, revoked_at?)                     -- = miembro de ENTITY HUB
invitation     (id, space_id, principal_id, channel email|link|code, token_hash, expires, accepted_at?, revoked_at?)
role           (id, label, permissions[], builtin bool, scope_by?)                -- assets/collab/roles.json + propios
share          (id opaco, space_id, purpose view|selection|review|approval|delivery|production|portal,
                scope_kind asset|collection|folder|project|entity|workspace, source CollabRef, follow bool,
                transport drive|cloud, protection_profile, download_policy, expires?, password_hash?,
                published_at?, revoked_at?)
share_item     (share_id, item CollabRef (con version_id), rendition_id?, order, label, added_at, removed_at?)
grant          (share_id, principal_id | '*', permissions[], item_filter{include[], exclude[]}?)  -- nunca fuera de share_item
selection      (id, space_id, share_id?, name, purpose favorites|final|retouch|album|publish|print|variant,
                status open|submitted|accepted|closed, author_principal, created, limit?)
selection_item (selection_id, item CollabRef (version), value pick|reject|retouch|maybe, note, by, at)
comment        (id, space_id, target CollabRef (version), parent_id?, author, body, mentions[], anchor?,
                status open|resolved, created, edited?, resolved_by?, source local|drive|cloud, external_id?)
annotation     = comment con anchor (§7.5)
review_request (id, space_id, title, items[CollabRef con version], state (§7.6), due?, mode any|all|quorum,
                quorum?, created_by, created)
review_participant (review_id, principal_id, role reviewer|approver, state pending|done)
approval       (id, review_id, item CollabRef (version), principal_id, decision approved|changes|rejected,
                comment_id?, at, evidence{transport, external_id, verified})
task           (id, space_id, title, target CollabRef? | review_id? | selection_id? | step_ref?, assignee,
                due?, state todo|doing|done|dropped, created_by, created)
activity       (seq, space_id, principal_id, action, target?, detail, at, ip_hash?)   -- solo añadir
notification   (id, principal_id, space_id, kind, target, at, read_at?, channels[])
pref           (principal_id, space_id | '*', kind | '*', channel inapp|email, on bool, digest none|daily|weekly)
```

Notas:
- `participant` sustituye a `members` de ENTITY HUB (misma forma: rol, alcance, `extra`, `denied`). ENTITY HUB
  sigue guardando plantilla, áreas y proyectos; sus miembros, revisiones y portal pasan a `collab` (D-14).
- `share.scope_kind = workspace` solo con permiso `manage` del dueño y siempre resuelto a lista (D-08).
- `selection` y `review_request` pueden existir **sin** Share (equipo interno) o colgar de uno (cliente).

### 7.5 Anclas de anotación (lo espacial nunca se traslada a ciegas)

| Contenido | Ancla | Fuente del sistema de coordenadas | Si llega una versión nueva |
|---|---|---|---|
| Foto, imagen | `region {x,y,w,h}` o `pts` normalizados 0..1 sobre la imagen **orientada** de esa versión | La rendition de la versión (mismo encuadre) | Se quedan en la versión anterior; aviso «N comentarios en la versión 3»; comparar lado a lado |
| Foto con recorte distinto entre versiones | Igual | — | Solo se ofrece «copiar marcadores» si el registro dice que la geometría es la misma (mismo tamaño y mismo `geometry_sig` declarado por el ShareSource); si no, nunca |
| Documento multipágina (Flow) | `page_id` + región | Página exportada | Página con el mismo `page_id`: se muestran como «de la versión anterior» en su sitio aproximado, marcados como tal |
| Graphics | `page_id` + `element_id` + región opcional | `el["id"]` | Si el elemento sigue, el marcador sigue al elemento (no a la coordenada) |
| Vector | `artboard_id` + `node_id` + región | Ids de nodo | Igual que Graphics |
| Fashion (3D) | `piece_id` + punto del patrón en mm (`fashion_mesh.pick` ya devuelve pieza y punto) + vista de cámara guardada | Patrón 2D | La anotación vive en el patrón, no en la pantalla: sobrevive a girar la cámara y a cambiar talla si la pieza existe |
| Vídeo | `t` (s) + región | — | Igual que foto |
| Plano / PDF técnico | página + región | — | Igual que documento |
| Sin ancla | — | — | Comentario general del objeto |

Un comentario de Drive llega **sin ancla** (Drive no expone la región de los comentarios de imagen por API de
forma fiable): se importa como comentario general de esa versión.

### 7.6 Revisión y aprobación (amplía FLOW REVIEW; no hay sistema paralelo)

Estados de una `review_request`:

```text
DRAFT → READY_FOR_REVIEW → IN_REVIEW → CHANGES_REQUESTED → (nueva versión) → READY_FOR_REVIEW …
                                     ↘ APPROVED → FINAL → ARCHIVED
                                     ↘ REJECTED → ARCHIVED
```

- Se calcula por elemento y para la solicitud: `mode = any` (basta uno), `all` (todos los aprobadores) o
  `quorum` (N de M). `CHANGES_REQUESTED` de cualquiera gana a una aprobación parcial.
- Una aprobación vale para `(item, version_id)`. Una versión nueva del mismo `file_ref` abre una ronda nueva:
  el elemento vuelve a `READY_FOR_REVIEW` y la aprobación anterior se conserva en la versión vieja.
- `FINAL` bloquea la versión en el registro (`registry.lock`, `role = approved/final`): nunca se olvida.
- Correspondencias de lo que ya existe (sin perder datos al migrar):

| Origen | Valor | Pasa a |
|---|---|---|
| `flow_share.item_status` | pending / approved / changes / noted | IN_REVIEW / APPROVED (sin verificar si viene del texto) / CHANGES_REQUESTED / IN_REVIEW con comentarios |
| `flow_share` `manual` | fijado a mano | approval del dueño con `evidence.transport = manual` |
| `entity_hub` `decision` | approved / changes / rejected | approval con `version_id` = el del archivo **si su `mtime` coincide**; si no, se marca «versión desconocida» |
| LIBRARY `status = approved` | etiqueta | Reflejo: lo pone `review.on_final`, no al revés |
| Brand aplicaciones / manual, Signage, Tattoo | sus estados | Siguen en su módulo; su adaptador los actualiza con `on_feedback` y les da `review_request` cuando se comparten |

### 7.7 Transportes y lo que garantiza cada uno

| Capacidad | Drive (C2, sin servidor) | PhootFlow Cloud (K1+) |
|---|---|---|
| Ver con marca y resolución limitada | Sí (rendition subida a su Drive) | Sí: rendition en el almacenamiento del cliente, URL firmada por su firmante (§14) |
| Comentar | Sí, con cuenta de Google | Sí, con enlace mágico o código |
| Elegir con un botón | No (se deduce del comentario y lo confirma el fotógrafo) | Sí |
| Aprobar con identidad | No verificable | Sí (cuenta o invitación con correo verificado) |
| Anotar una región | No | Sí |
| Permisos distintos por persona | Solo con una carpeta por persona y correo (rol de Drive) | Sí (grants) |
| Caducidad | Solo para personas por correo; los enlaces abiertos los revoca PhootFlow **cuando está abierto** | Sí, en el servidor: `share.expires` en cada llamada y URLs firmadas más cortas que lo que queda (R-18); el enlace ya copiado vive hasta su caducidad en el proveedor |
| Contraseña | No | Sí |
| Revocar a una persona | Solo si se compartió por correo | Sí, inmediata |
| Registro de quién vio | No | Sí |
| Descarga | Bloquear la del visor (`copyRequiresWriterPermission`); no protege el archivo | Solo URL firmada si hay `download.*` |
| Sin cuenta de Google | No para comentar | Sí |

### 7.8 Interfaz (dos accesos, la misma experiencia)

- **COLLABORATION HUB**: pantalla del Shell (como Library: `Shell.open_in("collab")`), con Overview, Compartido
  conmigo, Compartido por mí, Mis clientes, Equipos, Revisiones pendientes, Aprobaciones pendientes, Actividad,
  Invitaciones. «Compartido conmigo» solo tiene sentido con Cloud (antes: oculto, no vacío).
- **Contextual**: acción `shell.share` («Compartir…», Ctrl+Mayús+S propuesta) y `shell.collab_panel` en el
  registro de acciones; panel lateral con Participantes, Comentarios/Anotaciones, Revisión, Selecciones, Tareas y
  Actividad del objeto. Aparece solo si el objeto tiene colaboración o el usuario la pide.
- En LIBRARY: estado «Compartido» por archivo (contrato `storage.status` §12 del plan S4: `FileStatus.shares`),
  filtro «Con comentarios sin leer», «Seleccionadas por el cliente», «Aprobadas».
- Estilo: `docs/estilo_comun.md` y la sesión de diseño «Photoflow UI design inspirado en Affinity» deciden la
  distribución; este documento solo fija qué hay en cada sitio.

## 8. Integraciones

| Con | Contrato |
|---|---|
| LIBRARY | Lee `asset`, `assets_of`, `closure`, `privacy`, `entity`, `perms`. **No escribe** salvo el estado `approved/delivered` (por `update_asset`, con rastro, como ya hace ENTITY HUB). Library pinta el estado compartido con funciones sin Qt de `collab` (`collab.status_many(asset_ids)`), igual que con `storage.status` |
| ENTITY HUB | Le da a COLLABORATION las áreas (`area_content`), plantillas y proyectos; COLLABORATION le quita miembros, revisiones y portal (D-14) y expone `collab.space_for(ref)`. `portal_plan` pasa a llamar a `collab.shares.plan(space)` |
| STORAGE | `registry.register/add_version/lock`, `providers` para subir renditions, `storage.status` para la vista; nunca credenciales ni rutas en lo compartido |
| PROTECTION | `protection.render(version_id, profile, principal?)` → rendition con marca; política de descarga |
| FLOW | `flow_share` → `collab/transport/drive.py`; pestaña «Compartir» de `flow.py` pasa a usar el diálogo común; colecciones → `ShareSource` de Flow; `flow_review.export_pdf` = informe de cualquier `review_request` |
| EVENTS | `ShareSource`: fotos de Entrega o vista con la edición; `on_feedback`: `ratings.client`, `revision.json` (favorita del cliente aparte de `fav`), «retocar» → tarea + `ph.enhance`/Studio. Sustituye `Worker.upload` |
| STUDIO / EDITS | Versión = exportación de revisión; anotaciones por región; «retocar» abre en Edits con `Shell.open_in` |
| GRAPHICS / VECTOR | Páginas / mesas; anclas por elemento/nodo |
| FASHION | Vistas 3D (`fashion_shots`) y patrón; anclas en el patrón |
| BRAND STUDIO | Paquete y portal → Share `purpose = delivery`/`portal`; apariencia del portal |
| Workspaces | Mismo `ShareSource`; después de los 7 módulos (pausa de David) |
| Comercial | `derechos` (D-12): puerta para Cloud, protección avanzada, cuotas |

## 9. Seguridad y privacidad

- **Barreras, en orden**: (1) derecho comercial (`collab.*`); (2) privacidad de LIBRARY y consentimientos;
  (3) techo de visibilidad del activo; (4) lista explícita del Share; (5) grant del principal; (6) política de
  protección y descarga; (7) en Cloud, RLS + función `compartir` en cada petición. La interfaz nunca es la única.
- **Aislamiento**: en Cloud, todo cuelga de `organizacion_id` (la personal o la de la empresa) y la RLS filtra por él; los
  invitados no tienen fila en `auth.users`: token corto firmado con `share_id` + `principal_id` + `exp`,
  comprobado contra `revoked_at` en cada llamada (arquitectura común §2.4).
- **Ids opacos** (128 bits) y **URLs firmadas ≤ 10 min**; nunca rutas, nombres de carpetas del equipo ni ids de
  Drive del dueño en lo que ve el invitado.
- **Menores y datos personales**: un Share con elementos bloqueados por `privacy` no se publica con ellos (se
  ofrece publicar sin ellos); con `privacy.minors` (Nightlife) o deportistas menores: perfil de protección ≥ HIGH,
  sin enlace abierto, caducidad obligatoria. El consentimiento se comprueba al publicar **y** al reenviar.
- **IA**: nada compartido ni nada que devuelva un invitado se usa para entrenar o para «estilos aprendidos» sin
  consentimiento explícito (`ai_allowed`, consentimiento «entrenar IA» de Celebration). Regla escrita en el código
  de `collab` y en su prueba.
- **Capturas**: nunca se promete impedirlas; se disuade (marca, resolución) y se traza (marca dinámica, registro).
- **Secretos**: tokens de Drive con DPAPI (S3, hecho); en Cloud, la clave de servicio solo en la función.
- **Retención** (ES-17, ES-09): en Cloud solo hay metadatos y actividad (2 años, particiones mensuales); las
  renditions están en el almacenamiento del cliente y las limpia su firmante al caducar el Share + 30 días (a la
  papelera del proveedor, con aviso).

## 10. Licencias y modelo comercial

Sin sistema paralelo (D-12). Propuesta de códigos y cuotas (la composición por producto la decides tú):

| Código | Tipo | Qué abre | Propuesta |
|---|---|---|---|
| `collab.share` | función | Compartir por Drive, revisión, selección local | En todos los productos |
| `collab.cloud` | función | Portal, invitados sin Google, aprobaciones verificadas | Servicio con coste |
| `collab.portal` | función | Portales de ENTITY HUB con marca | PF-ALL y planes de estudio |
| `collab.team` | función | Miembros con cuenta, tareas, equipos | Planes de equipo |
| `protection.advanced` | función | Marca dinámica por invitado, código de prueba, perfiles HIGH/MAXIMUM | PF-PHO superior y PF-ALL |
| `collab.guests` | recurso | Invitados activos | Cuota por plan |
| `collab.portals` | recurso | Portales activos | Cuota |
| `collab.seats` | recurso | Miembros con cuenta en la organización | Cuota (no es `max_equipos`) |
| `storage.gb` | recurso | **Reservado** para la ampliación de pago (ES-21, Escala §8): hoy Cloud no guarda archivos | — |
| Cuotas de coordinación | recurso | Workspaces, miembros, archivos registrados, Shares vivos, invitaciones al día, peticiones por minuto (ES-05) | Por organización desde el primer día |
| `collab.retention_days` | recurso | Días de vida de lo compartido en Cloud | Por plan |

Tipos de persona: **interno** (la licencia), **miembro** (cuenta en la organización, consume asiento),
**invitado** (sin licencia; permisos del grant), **cliente** (invitado con rol CLIENT), **colaborador profesional**
(invitado con rol EDITOR/PRODUCTION PROVIDER; si quiere editar en PhootFlow necesita su propia licencia: un grant
`edit` sobre un Share solo permite subir una versión nueva por el portal, nunca abrir el documento en su app).

## 11. Riesgos y complejidad

| Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|
| Esperar que Drive haga lo que no puede | Alta | Alto | Matriz §7.7 en la interfaz; Cloud para selección/aprobación verificadas |
| Migrar `doc["shares"]` de Flow y ENTITY HUB sin perder comentarios/decisiones | Media | Alto | Migración idempotente que lee y deja el original; pruebas con documentos de ejemplo |
| Hashear lo compartido (sesión de 10.000 → selección de 400) | Media | Medio | Solo lo compartido, en segundo plano, `quick_hash` de prefiltro |
| Paridad del motor de permisos Python/TS | Media | Alto | Casos de prueba en JSON compartidos y ejecutados por los dos (como `test_derechos`) |
| RGPD y coste de Cloud | Media | Medio | Regla 0: Cloud no guarda fotos (ni renditions); solo metadatos, comentarios y correos, en la UE; coste = plano de control (Escala §3.5) |
| Galería en pausa con el PC del dueño apagado (firmante A) | Media | Medio | Enlaces con la caducidad máxima del proveedor y renovación diaria; aviso «galería en pausa»; B o C (Escala §3.4) |
| Identidad de comentarios de Drive | Alta | Medio | Principal sin verificar; nada con efecto sin confirmación |
| Tocar `flow.py`, `app.py`, `library_ui.py`, `entity_hub/hub.py` con otras sesiones activas | Alta | Medio | Motor nuevo aislado; enganches pequeños por la sesión dueña |
| Alcance enorme (el encargo cubre un Frame.io + Pixieset + Basecamp) | Alta | Alto | Fases cortas con valor propio; tareas mínimas, no gestor de proyectos |
| Portal web: otra base de código (React) | Media | Medio | Reutilizar `PhootFlow-Mobile` (monorepo, licencia en navegador ya hecha) |

Complejidad total estimada: núcleo local + Drive (C1–C6) ≈ **L/XL**; Cloud y portal (K1–K4) ≈ **XL** más
operación continua.

## 12. Criterios de aceptación globales

1. Un solo camino para compartir desde los 7 módulos y LIBRARY; `Worker.upload`, `brand_core.package` y la
   pestaña de Flow usan el mismo núcleo (cero llamadas a `drive.share_link` fuera de `collab/transport`).
2. Ningún grant alcanza un elemento fuera de `share_item` (prueba con carpeta + subcarpeta privada + archivo
   privado + activo bloqueado por privacidad).
3. Toda aprobación tiene `version_id`; cambiar el archivo deja la aprobación en la versión vieja y el elemento en
   «Listo para revisión» (prueba).
4. Ninguna rendition de una foto compartida para selección/revisión sale sin marca ni por encima del tamaño del
   perfil; el original queda intacto (hash igual).
5. La selección del cliente aparece en Studio, el XMP, Flow y LIBRARY (vía `ratings.client`) solo tras
   confirmarla (Drive) o al enviarla el cliente (Cloud), y se deshace.
6. Un comentario espacial nunca aparece en otra posición en una versión nueva sin el aviso «de la versión N».
7. Revocar un Share en Cloud corta el acceso en la siguiente petición (prueba con el servidor de pruebas local).
8. Con menores o sin consentimiento, publicar se bloquea o excluye esos elementos, con el motivo.
9. LIBRARY distingue propios / compartidos por mí / recibidos / creados por colaboradores / versiones autorizadas.
10. Los tres flujos de `PHOOTFLOW_COLLABORATION_FLOWS.md` pasan como pruebas de extremo a extremo sin red
    (Drive falso y Cloud falso), más una prueba manual con Drive real.

## 13. Decisiones que necesito (propuestas, en `PHOOTFLOW_ARCHITECTURE_DECISIONS.md`)

| Id | Pregunta | Mi propuesta |
|---|---|---|
| D-13 | ¿Dónde vive la verdad de la colaboración? | `colab.db` local (dueño) + espejo en Cloud; las acciones de invitados son verdad en Cloud y bajan al sincronizar |
| D-14 | ¿ENTITY HUB guarda miembros, revisiones y portal? | No: pasan a `collab`; ENTITY HUB conserva áreas, plantillas y proyectos |
| D-15 | Ancla de versión | `version_id` SHA-256 del registro para todo; `sig` y `mtime` solo para migrar |
| D-16 | Drive como transporte | Una carpeta por Share; por persona y por correo cuando se pide caducidad o revocación individual; enlaces abiertos solo para ver. **Matizada por D-247**: la entrega de Events se comparte para comentar (ver, descargar y comentar; los comentarios los ve cualquiera con el enlace) salvo que se elija «Solo ver»; las ya compartidas conservan su permiso al volver a subirlas |
| D-17 | Correo de notificaciones | Proveedor transaccional desde la función de Cloud (p. ej. Resend o Postmark); sin Cloud, solo avisos dentro de PhootFlow |
| D-18 | Portal web | `PhootFlow-Mobile/apps/portal` (React, mismo monorepo y licencia) |
| D-19 | Identidad del invitado | Enlace mágico al correo (verificado) para seleccionar, aprobar y descargar; enlace abierto solo para ver |
| D-20 | Veredictos deducidos del texto | Solo sugerencia; nunca aprobación con efecto |
| D-21 | Retención por defecto en Cloud | Por ES-17: solo metadatos y actividad (2 años); las renditions, el firmante en el almacenamiento del cliente |

## 14. Regla 0 y escala (aprobadas por David el 17/12/2026)

**Regla 0:** PhootFlow Cloud no aloja los diseños ni las imágenes de los clientes, **tampoco sus derivados**
(vistas, renditions con marca, miniaturas). Solo guarda coordinación: cuentas, organizaciones, permisos, Shares como
listas, versiones como huellas, comentarios, anotaciones, selecciones, aprobaciones y actividad. Los bytes están
siempre donde elige el cliente. Detalle, cifras y evidencia de cada proveedor: `docs/PHOOTFLOW_ESCALA.md` §3.
Manda sobre lo que diga el resto de este documento.

**Quién firma los enlaces** (Escala §3.2; cada almacenamiento conectado declara el suyo):
- **A · el programa del dueño** (por defecto): credenciales con DPAPI en su PC; al publicar, firma por lotes y manda
  a Cloud **las cadenas** de solo lectura; las renueva mientras está encendido. Con el PC apagado, lo publicado vive
  hasta que caducan sus enlaces (7 días en S3/R2; sin caducidad en un enlace abierto de Drive o Dropbox); después,
  «galería en pausa».
- **B · el servidor de la empresa** (D-45): firma al momento.
- **C · credencial delegada** (ES-19): opcional, con el sí explícito del cliente, solo S3/R2, solo el prefijo
  `PhootFlow/<organización>/`, lectura (y escritura solo en la espera si quiere el nivel seguro del PDM), cifrada y
  revocable por él; preferir AssumeRole (AWS) o credenciales temporales de R2. **Nunca** el OAuth de Drive, OneDrive
  o Dropbox.

**Cambios en lo de este documento y en el roadmap** (cada fila de Escala §5.2 que me toca):

| Qué | Cómo queda |
|---|---|
| D-03 (ES-15) | Cloud = Auth, Postgres, funciones, portal, región UE, **sin Storage de archivos de clientes**; Supabase Storage solo para foto de perfil y logo de la organización (ES-20) |
| K1 (ES-16) | **Sin bucket de renditions**. La función `compartir` entrega la lista del Share y los enlaces del firmante (A, B o C), y el estado «galería en pausa» si caducaron |
| K2 (ES-16) | El portal carga imágenes y descargas **desde el almacenamiento del cliente** (`<img>` con la URL firmada; las anotaciones son coordenadas, no hace falta leer píxeles); selección, comentarios y aprobaciones siguen en Cloud |
| K5 (ES-16, R-16) | Marca por invitado (`rendition.guest_id`, `dynamic_mark`) **solo en el perfil «máximo»** y avisando del coste para el cliente: por defecto, **una vista por versión y perfil**, compartida por todos los invitados del Share (caché del CDN y un enlace por objeto, no por invitado) |
| R-14 | En Cloud, `organizacion_id not null` en `space`, `share`, `share_item`, `comment`, `review_request`, `approval`, `notification`…; clave de la rendition en el almacenamiento del cliente `PhootFlow/<organizacion_id>/rend/<version_id>/<perfil>.jpg`: estable, deduplicada y buena clave de caché |
| R-15 | La función `compartir` **solo** devuelve metadatos y URLs firmadas por lotes (páginas de 100); nunca pide, recibe ni sirve bytes |
| R-18 | En Cloud, la caducidad la cumple el servidor: `share.expires` en cada llamada, y las URLs firmadas nunca duran más que lo que le queda al Share. Lo que la cumple el programa del dueño (S4 §12) queda para Drive y para quitar permisos en el proveedor |
| R-03 | `activity.seq` por organización (`(organizacion_id, seq)`), actividad particionada por mes |
| R-01, R-02, R-04…R-10, R-27, R-28 | En los documentos del trabajo en equipo (`PhootFlow Capture Live/docs/16_COLLABORATION_DATA_MODEL.md`, `…_API_CONTRACTS.md`, `16_PDM_FILE_CONTROL_SPECIFICATION.md`, `16_STORAGE_PROVIDER_COMPATIBILITY.md`): `organizacion_id` en todo, organización personal (ES-04), objetos por contenido con la espera como estado, hash validado fuera de la confirmación, latido por dispositivo (ES-03), índice de vencimiento, listas paginadas, cuotas (ES-05), Broadcast en canales privados (ES-10), interfaz de objetos que firma y no recibe, credenciales solo en el firmante |
| D-21 (ES-17) | Solo metadatos y actividad (2 años); las renditions las limpia el firmante (ES-09) |
| D-12 | `storage.*` reservado para la ampliación de pago (ES-21, Escala §8); las cuotas de hoy son de coordinación (ES-05) |
| Regla 7 (ES-13) | Antes de abrir Cloud a gente de fuera: prueba de carga con 1.000 usuarios sintéticos (k6) en un proyecto de ensayo y monitorización con alertas. Criterio de salida de K1 |

**Lo que no cambia:** D-07 (la marca se quema en el escritorio; ahora la rendition se sube al almacenamiento del
cliente), D-08, D-16 y C2–C6 (Drive del usuario: es el firmante A), y P1 (`protection/` ya renderiza en local).

## 15. Historial, hitos y ramas de un archivo (requisito de David; aprobado el 17/12/2026, D-95…D-102)

Especificación completa: `PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`; decisiones CO-21…CO-28 en
`16_COLLABORATION_DECISIONS.md` (aprobadas el 17/12/2026; CO-22 cambiada y CO-25 en contra de la recomendación).
Resumen:

- **Para todos los módulos y también en local, sin nube.** Cada archivo (por su `file_ref`, así que moverlo no pierde
  nada) tiene una línea de tiempo con miniaturas: puntos por autoguardado (≤ 1 por minuto y solo si cambió), al
  guardar, antes de algo automático (recetas «Hazlo por mí», presets a todo, vectorizar, restaurar) y en cada
  check-in. **Hitos** con nombre que nunca se borran.
- **Limpieza escalonada** (CO-22): todos la última hora, 1 por hora del día, 1 por día del mes, 1 por semana hasta 6
  meses; nunca hitos, cabezas de rama, check-ins ni versiones aprobadas. **250 MB por archivo y 5 GB o el 3 % del
  disco** en total (decisión de David), ajustable en ⚙.
- **Ramas** (alternativas de un mismo diseño): «Recuperar como rama nueva» desde cualquier punto, mantener varias,
  comparar, proponer varias al cliente en un Share y aprobar una por su `version_id` (C4); descartar = archivar;
  eliminar = explícito y nunca lo aprobado, lo compartido ni el tramo común. Sin fusión en la v1 (CO-24).
- **Sin duplicar** (CO-21): un servicio `history/` sobre `storage/registry` (cada punto es una `file_version`; nuevas
  tablas de ramas e hitos). Los deshacer de cada módulo (`vector_history`, `graphics_history`, `flow_history`,
  `RecipeHistory`) no cambian; las versiones de Flow, Fashion y workspaces pasan a llamarlo; las copias virtuales e
  instantáneas de Studio se ven como ramas e hitos (CO-27).
- **Espacio** (CO-23): documentos JSON como copia completa comprimida por contenido; recursos (teselas raster,
  imágenes colocadas, capas) una sola vez por contenido; TIFF/PSD sin autoguardados (solo guardados, hitos y
  check-ins); los RAW nunca se copian.
- **Con el PDM**: la reserva es **del archivo entero** (CO-25, decisión de David): una persona edita a la vez, en la
  rama que quiera, y el check-in crea la versión en esa rama; autoguardados y acciones locales y privados; cada check-in sube su versión y,
  solas, todas las ramas con nombre con sus versiones e hitos (CO-36); regla 0: versiones en el equipo o en el almacenamiento del cliente, metadatos en la nube.
- **Interfaz común**: panel «Historial y versiones» del Shell (acciones `shell.history.*`); la maqueta, de la sesión
  de diseño.

**Cambio de enfoque (David, 17/12/2026; aprobado, CO-29…CO-36 = D-127…D-134):** «en el historial creo que es más
importante no los momentos de guardado si no las acciones que has ido realizando». Detalle en §11 de la
especificación.
- **Lo que se ve es la acción**: la línea de tiempo enseña acciones con nombre («Mover capa», «Aplicar preset Boda»),
  de `vector_history`, `flow_history`, `RecipeHistory` de Edits y Studio, Fashion y el registro de `actions`. Graphics
  necesita pasar el nombre a `commit`. Las acciones van agrupadas por tipo (un arrastre = una), sesión y hora. Hitos,
  ramas, check-ins y lo aprobado son marcas en esa línea. Los autoguardados no se ven.
- **Volver a cualquier acción** y crear una rama desde ella, también tras cerrar y reabrir; Ctrl+Z sobrevive al cierre
  (CO-32).
- **Por dentro** (CO-30, recomendada): copia completa cada 50 acciones, cada 10 min o al guardar, más el delta
  reversible de cada acción (Vector: sus propias operaciones). Una acción = el punto anterior + ≤ 49 deltas. Cuesta
  ≈ 3–8 MB por día intenso en documentos de diseño; la pintura raster, 100–300 MB.
- **Limpieza** (CO-31, cambia D-96): detalle por acción 30 días (raster 7); después, los puntos de CO-22 y solo el
  nombre de cada acción. Mismos 250 MB por archivo y 5 GB / 3 %. La lista de acciones es privada (CO-34).
- **Rehacer que no se pierde** (CO-35, a petición de David: «aunque deshagas puedes volver hacia adelante también,
  por si te has equivocado»): rehacer siempre, también tras reabrir; deshacer y hacer algo nuevo guarda lo deshecho
  como rama automática («Alternativa n»), privada mientras no tenga nombre, sin reserva extra. Solo sus deltas cuentan en los 250 MB.
  Sin tocar, se archiva y se limpia a los 30 días (raster 7); con nombre, hito o compartida, queda protegida.
- **Qué ve el equipo** (CO-36; David: «pero el equipo debería poder ver las ramas y las versiones», «Sí, al hacer
  check-in»): versiones de cada check-in, todas las ramas con nombre y sus versiones (aparecen solas al hacer check-in,
  sin publicarlas una a una), hitos, lo aprobado y la reserva. Privado: cada acción, los autoguardados y las ramas
  automáticas sin nombre. Sustituye el «lo que se publique» de D-100 y D-132.

