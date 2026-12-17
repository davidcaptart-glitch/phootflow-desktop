# PHOOTFLOW · Registro de decisiones de arquitectura

Cada decisión: contexto, decisión, alternativas, consecuencias y estado (**propuesta**, aprobada, rechazada,
sustituida). Las decisiones anteriores siguen en el documento de cada módulo (`docs/*_arquitectura.md`,
`docs/modelo_comercial.md`); aquí van las transversales a partir de Storage / Collaboration / Protection
(`docs/PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md`).

| Id | Decisión | Estado |
|---|---|---|
| D-01 | Local primero: los motores leen archivos locales; la nube es destino y transporte | Aprobada |
| D-02 | Identidad de archivo = UUID (`FileRef`) + versión por SHA-256; `asset_id` por ruta queda como alias | Aprobada |
| D-03 | PhootFlow Cloud (Supabase) para invitados y portal, después de lo local | Aprobada (15/12/2026), después de las etapas locales |
| D-04 | Cuentas de usuario con Supabase Auth ligadas a `licencias` | Aprobada con D-03 |
| D-05 | Drive con alcance `drive.file` y cliente OAuth de PhootFlow | Aprobada |
| D-06 | Tokens de proveedores en el Administrador de credenciales (DPAPI) | Aprobada |
| D-07 | La marca de agua se quema en una rendition en el escritorio; nunca solo en el navegador | Aprobada |
| D-08 | Un Share es una lista explícita de versiones; sin herencia implícita de carpetas | Aprobada |
| D-09 | CLOUD PROCESSING aplazado | Aprobada |
| D-10 | `flow_share` pasa a ser el transporte Drive de `collab`; Events deja de subir por su cuenta | Aprobada |
| D-11 | Registro local en SQLite | Aprobada |
| D-12 | Derechos `storage.*`, `collab.*`, `protection.*` y cuotas en el catálogo existente | Aprobada |
| D-13 | Verdad de la colaboración: `colab.db` local + espejo en Cloud; lo de invitados manda en Cloud | Aprobada (17/12/2026) |
| D-14 | ENTITY HUB delega miembros, revisiones y portal en `collab` | Aprobada (17/12/2026) |
| D-15 | Ancla de versión única = SHA-256 del registro (`sig` y `mtime` solo para migrar) | Aprobada (17/12/2026) |
| D-16 | Drive: una carpeta por Share; por correo para caducar/revocar por persona; abierto solo para ver | Aprobada (17/12/2026) |
| D-17 | Correo transaccional desde la función de Cloud (proveedor a elegir) | Propuesta, decide David |
| D-18 | Portal web en `PhootFlow-Mobile/apps/portal` | Propuesta, decide David |
| D-19 | Invitado = enlace mágico al correo para elegir, aprobar y descargar | Propuesta, decide David |
| D-20 | Veredicto deducido del texto = solo sugerencia | Aprobada (17/12/2026) |
| D-21 | Retención en Cloud: caducidad + 30 días (renditions), 2 años (actividad) | Propuesta, decide David |

Las D-13…D-21 salen de la auditoría de COLLABORATION (`docs/PHOOTFLOW_COLLABORATION_ARCHITECTURE.md` §13), donde
está el contexto y las alternativas.

---

### D-01 · Local primero
**Contexto.** Todos los motores (rawpy, OpenCV, PIL, Qt) abren rutas; sesiones de 500–2000 RAW de 25–60 MB.
**Decisión.** HYBRID por defecto; CLOUD FIRST = copia efímera que se materializa con `ensure_local(file_id)` en
las puertas de entrada (abrir carpeta, abrir foto, `load_source`) y se expulsa por LRU.
**Alternativas.** Lectura en streaming desde el proveedor (reescribir motores: descartado).
**Consecuencias.** Sin conexión se trabaja con lo materializado; el registro dice qué falta.

### D-02 · Identidad estable de archivos
**Contexto.** `flow_assets.asset_id` = SHA-1 de la ruta: se rompe al mover o al cambiar de proveedor.
**Decisión.** `file_ref.id` UUID; `file_version.id` = SHA-256 del contenido; `legacy_ids` con los ids antiguos.
**Consecuencias.** Migración idempotente de `biblioteca.json` y `doc["assets"]`; los documentos viejos siguen.

### D-03 · PhootFlow Cloud (aprobada por David el 15/12/2026)
**Contexto.** Portal con marca, invitados sin cuenta de Google, revocación por persona, caducidad, contraseña,
marca dinámica por invitado y registro de actividad **no se pueden hacer bien con Drive**. Ya hay proyecto
Supabase (licencias) y un monorepo web (PhootFlow-Mobile).
**Propuesta.** Sí, pero **después** de las etapas locales (S1–S3, P1, C1–C3), sobre el mismo Supabase:
Auth, Postgres con RLS con políticas, Storage privado solo con renditions, Edge Function `compartir`, portal en
`PhootFlow-Mobile/apps/portal`, región UE.
**Alternativas.** (a) Solo Drive, ampliando `flow_share` (barato; límites de arriba). (b) Servidor propio
(más control; más operación). (c) S3 + función propia (sin ventaja sobre Supabase Storage, que es S3).
**Consecuencias.** PhootFlow aloja fotos de clientes (encargado del tratamiento, RGPD), coste recurrente,
cuotas comerciales necesarias.

### D-04 · Cuentas
Cuentas de Supabase Auth (correo + enlace mágico) ligadas a una `licencia` (una licencia, varios miembros cuando
haya organizaciones). El token de licencia sigue siendo la puerta de la app; la cuenta solo identifica para Cloud.

### D-05 · Alcance de Drive
`drive.file` en lugar de `drive` (no restringido; PhootFlow ve solo lo que crea o lo que se elige con el
selector). Cliente OAuth de PhootFlow verificado. Mientras tanto se mantiene el cliente propio del usuario.

### D-06 · Secretos
Refresh tokens con `keyring` (Administrador de credenciales de Windows, DPAPI). Migración: leer
`drive_token.json`, guardarlo en el almacén y borrar el archivo.

### D-07 · Protección en la rendition
La marca se pinta en el escritorio sobre una copia derivada a resolución limitada; el original no sale salvo
`download.original`. Con Cloud, la marca dinámica por invitado se genera al publicar (o bajo demanda en el
escritorio); el servidor nunca recibe la versión sin marca. Nunca se promete impedir capturas.

### D-08 · Alcance de un Share
La lista de elementos se fija al publicar; «seguir la carpeta» es una opción explícita. Un grant nunca alcanza
nada fuera de `share_item`. Excepciones con `item_filter`.

### D-09 · Cloud processing aplazado
No hay cómputo remoto ni consumo medible (modelo_comercial §3.5). Se revisará cuando exista un caso concreto
(p. ej. «Mejorar con IA» en servidor para el portal).

### D-10 · Un solo camino a Drive
`flow_share` se convierte en el transporte Drive de `collab`; `Worker.upload` de Events lo usa para compartir
(y el adaptador `GoogleDriveProvider` para archivar). Fin del enlace público sin caducidad de «Editadas».

### D-11 · SQLite para el registro
Miles de archivos por sesión, consultas por estado de sincronización y escritura atómica: SQLite (en la
biblioteca estándar). Los documentos `.pf*` siguen en JSON.

### D-12 · Comercial
Sin sistema paralelo: códigos nuevos en `derechos.GRANTS` + paridad en `derechos.ts` + migración; cuotas con
`recursos/cuotas/consumos`. Local y carpeta sincronizada nunca se condicionan; los invitados no consumen licencia.
