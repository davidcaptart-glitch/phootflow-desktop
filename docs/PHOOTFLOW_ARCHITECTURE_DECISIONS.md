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
| D-04 | Cuentas de usuario con Supabase Auth ligadas a `licencias` | Aprobada con D-03; **modificada por ID-03 e ID-04** (D-24, D-25) |
| D-05 | Drive con alcance `drive.file` y cliente OAuth de PhootFlow | Aprobada |
| D-06 | Tokens de proveedores en el Administrador de credenciales (DPAPI) | Aprobada |
| D-07 | La marca de agua se quema en una rendition en el escritorio; nunca solo en el navegador | Aprobada |
| D-08 | Un Share es una lista explícita de versiones; sin herencia implícita de carpetas | Aprobada |
| D-09 | CLOUD PROCESSING aplazado | Aprobada |
| D-10 | `flow_share` pasa a ser el transporte Drive de `collab`; Events deja de subir por su cuenta | Aprobada |
| D-11 | Registro local en SQLite | Aprobada |
| D-12 | Derechos `storage.*`, `collab.*`, `protection.*` y cuotas en el catálogo existente | Aprobada |
| D-13 | Verdad de la colaboración: `colab.db` local + espejo en Cloud; lo de invitados manda en Cloud | Aprobada (17/12/2026); **sustituida en parte por D-43** (CO-04): lo compartido por Drive sigue en `colab.db` |
| D-14 | ENTITY HUB delega miembros, revisiones y portal en `collab` | Aprobada (17/12/2026) |
| D-15 | Ancla de versión única = SHA-256 del registro (`sig` y `mtime` solo para migrar) | Aprobada (17/12/2026) |
| D-16 | Drive: una carpeta por Share; por correo para caducar/revocar por persona; abierto solo para ver | Aprobada (17/12/2026) |
| D-17 | Correo transaccional desde la función de Cloud (proveedor a elegir) | Propuesta, decide David |
| D-18 | Portal web en `PhootFlow-Mobile/apps/portal` | Propuesta, decide David |
| D-19 | Invitado = enlace mágico al correo para elegir, aprobar y descargar | **Modificada por D-48** (CO-18, 17/12/2026): el enlace lo emite COLLABORATION, no Supabase Auth (ID-09) |
| D-20 | Veredicto deducido del texto = solo sugerencia | Aprobada (17/12/2026) |
| D-21 | Retención en Cloud: caducidad + 30 días (renditions), 2 años (actividad) | Propuesta, decide David |
| D-22 | ID-01 · Una sola tabla de usuarios: `auth.users` de Supabase (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-23 | ID-02 · IDENTITY es un dominio lógico, no un servicio (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-24 | ID-03 · Métodos de acceso: correo + contraseña y enlace mágico; lo demás por fases (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-25 | ID-04 · Cuenta ≠ licencia: la licencia apunta a la cuenta o a la organización (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-26 | ID-05 · IDENTITY no decide permisos ni capacidades (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-27 | ID-06 · Perfil en dos niveles: privado y público (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-28 | ID-07 · Escritorio: «Iniciar sesión con PHOOTFLOW» por el navegador con PKCE (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-29 | ID-08 · Dispositivos = sesiones de Auth con nombre (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-30 | ID-09 · Invitados sin cuenta: nunca filas en `auth.users` (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-31 | ID-10 · Estados de cuenta en el perfil, aplicados en el servidor (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-32 | ID-11 · Baja en dos tiempos y sin destruir lo compartido (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-33 | ID-12 · Correo transaccional propio desde el primer día (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-34 | ID-13 · Antiabuso: CAPTCHA en registro y recuperación, límites del servidor (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-35 | ID-14 · Reparto de las migraciones de Cloud (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-36 | ID-15 · Organizaciones = COLLABORATION (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-37 | ID-16 · Dispositivos y sesiones para las reservas (check-out) (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-38 | ID-17 · Registro desde una invitación (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-39 | ID-18 · El servidor de la empresa confía en IDENTITY sin llamar a Cloud en cada petición (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-40 | ID-19 · Un servidor se vincula a una organización como instalación propia, no como dispositivo de una persona (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-41 | ID-20 · Sin identidad totalmente local en la primera versión (`PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-42 | Servidor de PhootFlow Cloud = Supabase (Auth, Postgres con RLS, Storage, Edge Functions); no AWS Amplify | Aprobada por David el 17/12/2026 |
| D-43 | CO-04 · El trabajo en equipo (organizaciones, Workspaces, reservas) se guarda en el servidor (nube o empresa); lo compartido por Drive sigue en `colab.db` (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-44 | CO-10 · Servicio de colaboración en TypeScript/Deno (Edge Function en Cloud, `deno compile` en la empresa), reglas en SQL, pruebas de paridad Python↔TS como en `derechos` (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-45 | CO-11 · Servidor de la empresa después de que funcione la nube; primero Docker con el asistente, el instalador de Windows más adelante (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-46 | CO-05 · Plazos por defecto de las reservas: lease de 15 min (latido cada 60 s) y retención de 2 h antes de pasar a recuperación (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-47 | CO-20 · Workspace personal en el almacenamiento de un participante: siempre «con detección», nunca en una organización, avisando de que no es bloqueo seguro (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-48 | CO-18 · Miembro (con cuenta) e invitado (sin cuenta); el enlace del invitado lo emite COLLABORATION (modifica D-19) (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |

Las D-13…D-21 salen de la auditoría de COLLABORATION (`docs/PHOOTFLOW_COLLABORATION_ARCHITECTURE.md` §13), donde
está el contexto y las alternativas.

Las D-22…D-41 son las decisiones ID-01…ID-20 de IDENTITY, aprobadas por David el 17/12/2026; el contexto, las
alternativas y las consecuencias están en `PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md` (y la arquitectura
en `15_PHOOTFLOW_IDENTITY.md`). D-04 queda modificada por ID-03 (métodos de acceso) e ID-04 (la licencia apunta a
la cuenta o a la organización, no hay tabla `cuentas` propia).

Las D-43…D-48 son decisiones del documento 16 de COLLABORATION (Workspaces, organizaciones y PDM), aprobadas por
David el 17/12/2026; contexto en `PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`. Siguen abiertas D-17,
D-18, D-21, el momento de D-05, cuotas y precio; el resto de CO-xx sigue como propuesta.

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

### D-42 · Servidor de PhootFlow Cloud = Supabase (aprobada por David el 17/12/2026)
**Contexto.** David preguntó si hacía falta Supabase si todo se montara en AWS Amplify.
**Decisión.** Seguir con Supabase (Auth, Postgres con RLS, Storage, Edge Functions); no AWS Amplify.
**Motivos.** Ya en uso (licencias, PWA); modelo relacional; se puede instalar en el servidor de la empresa con
Docker (mismo código que la nube); las decisiones aprobadas ID-01 (D-22) y D-03 ya lo daban por hecho.
**Queda abierto.** Alojar la web (portal, PWA) en cualquier hosting, y S3 como proveedor de Storage si conviene por
coste.
