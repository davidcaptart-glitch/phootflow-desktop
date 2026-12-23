# PHOOTFLOW · Registro de decisiones de arquitectura

Cada decisión: contexto, decisión, alternativas, consecuencias y estado (**propuesta**, aprobada, rechazada,
sustituida). Las decisiones anteriores siguen en el documento de cada módulo (`docs/*_arquitectura.md`,
`docs/modelo_comercial.md`); aquí van las transversales a partir de Storage / Collaboration / Protection
(`docs/PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md`).

| Id | Decisión | Estado |
|---|---|---|
| D-01 | Local primero: los motores leen archivos locales; la nube es destino y transporte | Aprobada |
| D-02 | Identidad de archivo = UUID (`FileRef`) + versión por SHA-256; `asset_id` por ruta queda como alias | Aprobada |
| D-03 | PhootFlow Cloud (Supabase) para invitados y portal, después de lo local | Aprobada (15/12/2026), después de las etapas locales; **modificada por D-63** (ES-15): sin Storage de archivos de clientes |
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
| D-17 | Correo transaccional desde la función de Cloud (proveedor a elegir). **Nota 22/12/2026:** proveedor ya decidido, Brevo (ID-12 = D-33, 17/12/2026; `PhootFlow Capture Live/docs/15_IDENTITY_EMAIL_PROVIDERS.md`) | Aprobada 17/12/2026 (Brevo) |
| D-18 | Portal web en `PhootFlow-Mobile/apps/portal` | Propuesta, decide David |
| D-19 | Invitado = enlace mágico al correo para elegir, aprobar y descargar | **Modificada por D-48** (CO-18, 17/12/2026): el enlace lo emite COLLABORATION, no Supabase Auth (ID-09) |
| D-20 | Veredicto deducido del texto = solo sugerencia | Aprobada (17/12/2026) |
| D-21 | Retención en Cloud: caducidad + 30 días (renditions), 2 años (actividad) | **Aprobada 17/12/2026 modificada por D-65** (ES-17): solo actividad y metadatos, 2 años; las renditions no están en Cloud y las limpia el firmante (D-57) |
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
| D-43 | CO-04 · El trabajo en equipo (organizaciones, Workspaces, reservas) se guarda en el servidor (nube o empresa); lo compartido por Drive sigue en `colab.db` (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026; **modificada por D-66** (ES-18) en el nivel «seguro» de CO-07: solo con firmante B o C |
| D-44 | CO-10 · Servicio de colaboración en TypeScript/Deno (Edge Function en Cloud, `deno compile` en la empresa), reglas en SQL, pruebas de paridad Python↔TS como en `derechos` (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-45 | CO-11 · Servidor de la empresa después de que funcione la nube; primero Docker con el asistente, el instalador de Windows más adelante (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-46 | CO-05 · Plazos por defecto de las reservas: lease de 15 min (latido cada 60 s) y retención de 2 h antes de pasar a recuperación (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-47 | CO-20 · Workspace personal en el almacenamiento de un participante: siempre «con detección», nunca en una organización, avisando de que no es bloqueo seguro (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026; **precisada por D-52** (ES-04): «nunca en una organización» se mira por el tipo de organización (la personal implícita no cuenta) |
| D-48 | CO-18 · Miembro (con cuenta) e invitado (sin cuenta); el enlace del invitado lo emite COLLABORATION (modifica D-19) (`PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-49 | ES-01 · **Regla 0**: PhootFlow Cloud no aloja archivos de clientes ni sus derivados; lo compartido vive en el almacenamiento que elige el cliente, con enlaces firmados por el firmante A (programa del dueño), B (servidor de la empresa) o C (credencial delegada) (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-50 | ES-02 · RAW y originales nunca en PhootFlow Cloud (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-51 | ES-03 · Latido de reservas por dispositivo, no por reserva (no cambia D-46) (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-52 | ES-04 · Organización personal implícita por cuenta; `organizacion_id not null` en todas las tablas de la nube (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-53 | ES-05 · Cuotas de coordinación por organización desde el primer día (Workspaces, miembros, archivos, Shares, invitaciones, peticiones); las de bytes (`storage.*`) solo con D-69 (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-54 | ES-06 · Plano de control central (IDENTITY, LICENSING, directorio) + celdas de datos por organización cuando un proyecto no baste (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-55 | ES-07 · Región Fráncfort (eu-central-1) (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-56 | ES-08 · Tope de gasto de Supabase activado, con alertas al 80 % (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-57 | ES-09 · La retención de lo compartido la cumple el firmante en el almacenamiento del cliente (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-58 | ES-10 · Avisos en vivo con Broadcast desde la base en canales privados; invitados sin Realtime (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-59 | ES-11 · Segundo plano de la nube con `pgmq` + `pg_cron` + funciones; lo pesado, en el escritorio (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-60 | ES-12 · Pro en las etapas 1 y 2, PITR antes del trabajo en equipo, Team en la etapa 3 (el gasto se pregunta con su precio antes) (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-61 | ES-13 · Prueba de carga con 1.000 usuarios sintéticos antes de abrir la nube, en un proyecto de ensayo con k6 (el gasto se pregunta con su precio antes) (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-62 | ES-14 · Las correcciones R-01…R-28 las hace cada sesión dueña; las reparte el coordinador (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-63 | ES-15 · D-03 sin Storage de archivos de clientes; Supabase Storage solo para foto de perfil y logo (modifica D-03) (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-64 | ES-16 · K1 sin bucket de renditions; K2 carga desde el almacenamiento del cliente; K5 (marca por invitado) solo en el perfil «máximo» (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-65 | ES-17 · D-21 solo para actividad y metadatos (2 años); las renditions las limpia el firmante (modifica y aprueba D-21) (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-66 | ES-18 · Nivel «seguro» de la PDM (CO-07) solo con firmante B o C con escritura acotada a `espera/`; con A, «con detección» (modifica D-43 en el nivel seguro) (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-67 | ES-19 · Credencial delegada (firmante C) opcional, desactivada por defecto, con el sí explícito del cliente, mínima y revocable; nunca el OAuth de Drive/OneDrive/Dropbox (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-68 | ES-20 · Solo alojamos la foto de perfil y el logo de la organización (≤ 1 MB, saneados); nunca miniaturas (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-69 | ES-21 · Almacenamiento de PhootFlow opcional y de pago: ampliación futura, no ahora (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-70 | ES-22 · Etapa 0: plan gratuito de Supabase mientras seamos pocos; Pro con el primer cliente que paga, antes del primer invitado de fuera o al 80 % de una cuota gratuita (`docs/PHOOTFLOW_ESCALA.md` §7) | Aprobada 17/12/2026 |
| D-71 | Licencias web · Pagos con **Stripe normal** + Stripe Tax; David es el vendedor (OSS/369, IAE y VERI*FACTU con su asesor); sustituye a la recomendación Paddle, que queda detrás del adaptador (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-72 | Licencias web · Gracia por impago: 14 días (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-73 | Licencias web · Reembolso total = acceso fuera al momento; cortesía manual desde el backoffice (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-74 | Licencias web · Prueba gratuita de 14 días sin tarjeta, una por cuenta y por equipo (`docs/licencias_web.md` §11). **Modificada por D-143:** son 14 días de PAID sobre el FREE y al acabar vuelve a FREE | Aprobada 17/12/2026 |
| D-75 | Licencias web · Organizaciones con un mínimo de 2 asientos (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-76 | Licencias web · El cliente puede liberar 3 equipos cada 30 días (más, por soporte) (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-77 | Licencias web · Las licencias gratuitas actuales siguen sin cambios (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-78 | Licencias web · `phootflow.com` a Cloudflare, con `cuenta.` y `admin.` (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-79 | Licencias web · Lite y Pro (móvil) en la web, más adelante (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-80 | Licencias web · Correo transaccional con proveedor de nivel gratuito y dominio propio (proveedor: Brevo, decidido el 17/12/2026 con ID-12/D-33; nota del 22/12/2026) (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-81 | Licencias web · Copia diaria cifrada con GitHub Actions, fuera del repositorio público (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-82 | Licencias web · Segundo proyecto Free de pruebas (`phootflow-pruebas`) (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-83 | Licencias web · Token con cuenta: 7 días sin conexión (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-84 | Licencias web · Orden: primero IDENTITY, después L2. Precios pendientes, justo antes de abrir la venta (`docs/licencias_web.md` §11) | Aprobada 17/12/2026 |
| D-85 | ER-01 · Envío de errores apagado; se pregunta en el primer fallo (opción C); registro local siempre (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-86 | ER-02 · Se capturan las excepciones sin controlar, los fatales de Qt, los cierres nativos y los errores controlados marcados (`errores.report`) (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-87 | ER-03 · La versión no entra en la huella: es una dimensión del grupo (para detectar regresiones) (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-88 | ER-04 · Id aleatorio de informes de 128 bits, que no se deriva de la licencia (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-89 | ER-05 · Sin `organizacion_id` en las tablas de errores: tabla del fabricante en el proyecto central (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-90 | ER-06 · Revisión legal breve del texto de consentimiento antes de publicar la versión que envía (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-91 | ER-07 · Retención propuesta: ≤ 3 muestras por grupo y 180 días; con comentario, 30 días; equipos afectados, 90 días (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-92 | ER-08 · Pestaña provisional en `admin_licencias_gui.py` hasta que exista `apps/admin` (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-93 | ER-09 · Backoffice único: `apps/admin` + Edge Function `admin`, TOTP, roles y auditoría (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-94 | ER-10 · Issues de GitHub desde el backoffice: más adelante (apagado) (`docs/registro_errores.md` §11) | Aprobada 17/12/2026 |
| D-95 | CO-21 · Historial común de cada archivo: servicio `history/` sobre `storage/registry`, también en local y sin nube; las versiones de Flow, Fashion y workspaces lo usan (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`) | Aprobada 17/12/2026 |
| D-96 | CO-22 · Limpieza escalonada (todos la última hora, 1/hora del día, 1/día del mes, 1/semana hasta 6 meses; nunca hitos, cabezas, check-ins ni aprobadas); **250 MB por archivo y 5 GB o el 3 % del disco** en total; ajustable en ⚙ (cambiada por David: 1 GB era mucho) (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`) | Aprobada 17/12/2026 |
| D-97 | CO-23 · Copia completa comprimida por contenido para los documentos; recursos una sola vez por contenido; TIFF/PSD sin autoguardados; sin deltas (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`) | Aprobada 17/12/2026 |
| D-98 | CO-24 · Sin fusión de ramas en la primera versión (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`) | Aprobada 17/12/2026 |
| D-99 | CO-25 · La reserva del PDM es **del archivo entero**, no por rama: una persona edita a la vez, en la rama que sea (David, en contra de la recomendación) (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`) | Aprobada 17/12/2026 |
| D-100 | CO-26 · Autoguardados locales y privados; al Workspace solo check-ins y los hitos y ramas que se publiquen (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`) | Aprobada 17/12/2026 |
| D-101 | CO-27 · Copias virtuales e instantáneas de Studio = ramas e hitos de los ajustes de la foto (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`) | Aprobada 17/12/2026 |
| D-102 | CO-28 · Descartar una rama = archivarla; eliminar = explícito, con confirmación, sin tocar lo aprobado, lo compartido ni el tramo común (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`) | Aprobada 17/12/2026 |
| D-103 | AP-01 · AI TO PRODUCTION = capa transversal sin Qt en `ai_core/production/` + diálogo común + acciones del registro; sin entorno ni workspace nuevo (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-104 | AP-02 · Perfil de **proceso** común que referencia los perfiles existentes (fabricantes, DTF, láser), con `verified`; los incluidos solo «Genérico (sin verificar)»; dato ausente = `null`, nunca inventado (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-105 | AP-03 · Solo procesado local en la v1; la nube, más adelante, solo opcional con la cuenta y la clave del usuario, nunca por PhootFlow Cloud («Sí, solo local») (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-106 | AP-04 · Sin IA generativa en AI TO PRODUCTION («Sin IA generativa») (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-107 | AP-05 · Ampliación ×8 = ×4 con Real-ESRGAN + ×2 clásico, marcada; logos y gráficos se vectorizan; ningún modelo nuevo sin prueba (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-108 | AP-06 · Fachada única `segment(img, intent)` sobre los 4 quitar-fondo actuales, sin reescribirlos (técnica) (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-109 | AP-07 · Revisión de licencias de modelos antes de vender; GFPGAN fuera de lo automático (solo si se pide, con aviso; sustituirlo si no se aclara) («Sí, apruébalo») (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-110 | AP-08 · Vectorizado: perfiles nuevos Technical y Engraving sobre el proveedor Clásico (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-111 | AP-09 · Estados del resultado (generado, reconstruido, vectorizado, optimizado, validado, listo) y definición técnica de «listo para producción» (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-112 | AP-10 · Procedencia: sidecar `.pfprov.json` + LIBRARY + XMP IPTC `DigitalSourceType`; C2PA más adelante (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-113 | AP-11 · Un único camino CMYK por `color_cmyk` (técnica) (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-114 | AP-12 · Prueba en pantalla (soft proofing) y fuera de gama con LittleCMS (técnica) (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-115 | AP-13 · DTF: RIP/proveedor de prueba **pendiente**; se exporta PNG con transparencia, los perfiles DTF quedan «sin comprobar» y el canal de blanco con nombre sigue bloqueado («Dejarlo pendiente») (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aplazada 17/12/2026 |
| D-116 | AP-14 · PHOOTFLOW AI con plantillas sobre el registro de acciones, sin modelo de lenguaje («Sí, con plantillas») (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-117 | AP-15 · «Preparar para producción» como opción de la pantalla de bienvenida (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-118 | AP-16 · Derechos: reutilizar los existentes y no comprobarlos en la app (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-119 | AP-17 · Orden de destinos: DTF → imprenta y gran formato → vector, grabado y corte → resto («Sí, ese orden») (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-120 | AP-18 · Guardar en git `dtf/`, `production_core.py` y Engraving fase 3 antes de construir encima (lo coordina el coordinador con sus sesiones) (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-121 | AP-19 · Copia propia en las releases solo de los modelos de licencia permisiva; GFPGAN y LaMa no, hasta aclararlo («Sí, copia propia») (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-122 | AP-20 · El OCR se decide junto con SPORTS §7.7; v1 sin OCR («Sí, junto con SPORTS») (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-123 | AP-21 · Sin PDF/X hasta tener validador; «PDF de imprenta con cajas e ICC» (`PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`) | Aprobada 17/12/2026 |
| D-124 | C2 · Caducidad de los enlaces de Drive: entrega de Events 90 días, galería y revisión de Flow 30; aviso 7 días antes; prórroga o «sin caducidad» por enlace; valores por defecto en ⚙; al caducar solo se quita el acceso público; republicar un enlace vivo no alarga su caducidad (`collab/transport/drive.py`) | Aprobada 17/12/2026 |
| D-125 | C2 · Las revisiones de páginas de Flow llevan marca de agua (perfil `medium`, como las galerías); la entrega final aprobada, sin marca y a tamaño completo (`delivery`). Las comparticiones de antes no cambian hasta que se les ponga un perfil (`collab/transport/flow_compat.py`) | Aprobada 17/12/2026 |
| D-126 | C2 · Quien comparte puede quitar la marca de agua: «solo esta vez» (esa compartición sigue sin marca al republicarla) o «siempre» (el perfil por defecto de ese tipo pasa a «sin marca», `clean`: reducida a 2048 px y sin descarga final); en ⚙ › Compartir, el perfil por defecto de cada tipo. La entrega de Events, siempre sin marca y completa; «Máxima» (`{guest}`) no se quita con este atajo. Queda en la actividad quién y cuándo (`collab/transport/protection_prefs.py`) | Requisito de David 17/12/2026; la reducción en «sin marca» («Sí, reducida») y «Máxima» fuera del atajo («Sí, fuera»), confirmados por David el 17/12/2026 |
| D-127 | CO-29 · La línea de tiempo del historial enseña acciones con nombre (agrupadas por tipo, sesión y hora), no autoguardados; hitos, ramas, check-ins y aprobado como marcas (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11) | Aprobada 17/12/2026 |
| D-128 | CO-30 · Cada acción se guarda como punto completo cada 50 acciones / 10 min / al guardar + delta reversible entre medias (Vector: sus operaciones). **Matiza D-97**: copias completas solo en esos puntos, cadena ≤ 49 deltas (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11) | Aprobada 17/12/2026 |
| D-129 | CO-31 · Detalle por acción 30 días (pintura raster 7), ajustable en ⚙; después, los tramos de D-96 y solo el nombre de cada acción. **Cambia D-96** (antes: todos la última hora y 1 por hora); mismo presupuesto 250 MB / 5 GB / 3 % (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11) | Aprobada 17/12/2026 |
| D-130 | CO-32 · Deshacer que sobrevive a cerrar y reabrir el archivo (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11) | Aprobada 17/12/2026 |
| D-131 | CO-33 · Ctrl+S como marca pequeña en la línea; los autoguardados, ocultos (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11) | Aprobada 17/12/2026 |
| D-132 | CO-34 · La lista de acciones es privada; al Workspace solo versiones, hitos y ramas publicadas. **Extiende D-100** (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11) | Aprobada 17/12/2026 |
| D-133 | CO-35 · Rehacer siempre (también tras reabrir); deshacer y hacer algo nuevo guarda lo deshecho como rama automática local y privada, sin reserva extra (D-99); sin tocar, se archiva y limpia a los 30 días (raster 7) (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11) | Aprobada 17/12/2026 |
| D-134 | CO-36 · El equipo del Workspace ve las versiones (cada check-in), todas las ramas con nombre y sus versiones (solas, al hacer check-in, sin publicarlas una a una), los hitos, lo aprobado y la reserva; privado: cada acción, los autoguardados y las ramas automáticas sin nombre. **Modifica D-100 y D-132** (ya no hay «lo que se publique») (`PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11.9) | Aprobada 17/12/2026 |
| D-135 | FI-01 · FREE y PAID como modalidad (`free|paid`) en `composiciones` y `planes` de una migración nueva; sin productos nuevos ni concesiones como producto; `resolve` sin cambios de forma (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-136 | FI-02 · Cinco familias FREE; PF-ALL FREE da los 7 entornos; en FREE la familia es punto de partida y se cambia libremente (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-137 | FI-03 · El FREE se obtiene con cuenta de IDENTITY (registro + elegir familia + «Iniciar sesión con PhootFlow»); bloqueado hasta IDENTITY 004/005 y L2 (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-138 | FI-04 · Token FREE: 30 días sin conexión y comprobación al arrancar + 1 al día (PAID sigue en 7 días / 6 h); opción B («FI-04 - cambiala a la B») (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-139 | FI-05 · FREE incluye todo lo local (motores, IA local, exportar, LIBRARY, ACADEMY y funciones `ai.*`/`production.preflight`); fuera, los workspaces y los futuros servicios con cuota (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-140 | FI-06 · Un workspace añadido solo se apoya en una familia PAID compatible; sobre FREE queda latente (cambio de una línea en `resolve` con paridad) (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-141 | FI-07 · Qué incluye cada familia PAID (y ENGRAVING): sin cambios hasta decidir precios (D-84) (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-142 | FI-08 · Workspaces planificados sin derecho ni venta hasta existir; «Próximamente» + «Me interesa» (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-143 | FI-09 · La prueba de 14 días pasa a ser de PAID sobre el FREE; al acabar vuelve a FREE (**modifica D-74** en el contenido) (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-144 | FI-10 · Las licencias actuales siguen con PF-ALL `legado` sin fin, que pasa a ser PAID (D-77 sin cambios) (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-145 | FI-11 · Cinco estados en la interfaz con su enlace; un entorno principal nunca lleva candado ni «pago» (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-146 | FI-12 · INSIGHTS con consentimiento como base en las cuatro categorías (⚖ revisión jurídica) (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-147 | FI-13 · Opción B: la pregunta va en la bienvenida, la primera vez que se abre PhootFlow («B, en la bienvenida»); cuatro permisos apagados, tres botones de igual peso, se cambia en Ajustes › Privacidad; no se repite salvo cambio de finalidad (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-148 | FI-14 · «Diagnóstico» = el mismo interruptor que el envío de errores (D-85); INSIGHTS solo añade rendimiento sin pila; ids separados (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-149 | FI-15 · Id aleatorio de INSIGHTS por instalación, regenerable, no derivado de licencia, cuenta, equipo ni id de errores (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-150 | FI-16 · Resumen diario en el cliente; la ingesta suma contadores y no guarda eventos crudos (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-151 | FI-17 · Esquema `insights` en el proyecto central de Supabase; a un proyecto propio al superar el 50 % de una cuota (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-152 | FI-18 · Conservación: por instalación 13 meses; diarios 25 meses; mensuales sin id sin límite; lotes 7 días (⚖) (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-153 | FI-19 · Panel como sección «Insights» del backoffice único (D-93), permisos `insights.*`, umbral de 10 instalaciones (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-154 | FI-20 · Base A: informes semanales por reglas deterministas; además queda diseñada la B, la IA que interpreta solo los agregados, enlazada con el PROMPT 19 («A como base pero plantear la B también») (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-155 | FI-21 · Free/Paid solo como atributo del lote; registros y conversiones solo agregados de LICENSING; nunca se cruza INSIGHTS con personas (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-156 | FI-22 · Web de cuenta y PWA con el mismo SDK y permiso, sin terceros; landing sin medición hasta la revisión jurídica (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-157 | FI-23 · Opción B: se lanza el envío y la revisión del asesor, la EIPD y el registro de actividades van después («Lanzar y revisar»); ⚠ riesgo RGPD aceptado: la información al usuario y el registro de actividades deberían existir desde el primer envío; se recomienda la revisión del asesor cuanto antes (junto con D-84 y D-90) (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-158 | FI-24 · Orden: tras los 7 módulos y LIBRARY → INSIGHTS local → freemium (con IDENTITY y L2) → envío de INSIGHTS → panel → informes (`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-159 | AS-01 · Opción A («Externo con clave»): LLM externo con la clave del usuario (BYOK); las plantillas de D-116 siguen como modo sin conexión. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-160 | AS-02 · Opción A («A»): llamadas directas del escritorio al proveedor; PhootFlow no ve nada. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-161 | AS-03 · Opción A («Ahora no»): no hay suscripción PHOOTFLOW AI en la v1; queda diseñada y se decide con los precios (D-84) y el abogado. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-162 | AS-04 · Opción A («Anthropic y OpenAI»): primeros conectores Anthropic y OpenAI a la vez; Gemini después, solo de pago. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-163 | AS-05 · Opción A («Ampliar lo que hay»): se amplían `actions/` (parámetros, resultado, campos `ai`), el `Runner` de Academy y `ai_core/jobs`; ningún catálogo ni motor aparte. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-164 | AS-06 · Opción A («Solo lo marcado (A)»): la IA solo llama acciones marcadas `ai=True`; sin preguntar, solo cambios que se deshacen; reglas fijas de CONFIRM y de «nunca». (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-165 | AS-07 · Opción B («Imágenes con aviso»): imágenes y documentos pueden salir al proveedor por defecto **con un aviso visible** (qué sale y a quién), sin preguntar cada vez. Se conservan, como propuesta del coordinador: reducidos al tamaño necesario, sin metadatos, y nunca RAW, originales completos, menores, caras, Personas ni lo privado de LIBRARY. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-166 | AS-08 · Opción A («A»): memoria local por proyecto, 30 días, se puede borrar. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-167 | AS-09 · Opción A («Limitar autonomía»): se limita la autonomía (tareas a la vez, segundo plano, pasos), no las consultas; cifras con los precios. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-168 | AS-10 · Opción A («En el programa»): las cuotas de IA se comprueban en la app desde el token; los derechos de función siguen sin comprobarse (D-118). (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-169 | AS-11 · Opción A + C («A y haz la C, propon un nombre similar» y después «Vally»): Pula es la mascota de la v1 (por defecto); DIXI y la antigua MALL-E son alternativas, y **MALL-E pasa a llamarse VALLY**. Antes de la versión final hay que comprobar que el nombre VALLY no esté registrado como marca en la clase de software. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-170 | AS-12 · Opción B («Usar las generadas»): se usan las mascotas generadas tal cual. David confirma que las hizo con **Gemini** (Google). Según el coordinador, Google no reclama la propiedad de lo generado, pero las imágenes llevan SynthID y C2PA (no verificado aquí en los términos de Google). Los clips con la marca visible «Veo» **no se recortan: se vuelven a generar**. El LEEME de los recursos dice «Generado con Gemini (Google)». **Riesgo anotado:** lo generado con IA no se puede proteger como obra propia (otros pueden copiar el personaje). Siguen haciendo falta versiones con transparencia (WebP/APNG) para el programa. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-171 | AS-13 · Opción B («B»): sugerencias proactivas **encendidas** por defecto, con los frenos: como mucho una cada 10 minutos por entorno, nunca durante un trazo, arrastre o exportación, y «No sugerir esto». (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-172 | AS-14 · Opción C («La C, pero se recomiendo el híbrido»): el modo se pregunta en la bienvenida, en el paso 2 junto al asistente, con **HYBRID marcado como recomendado**. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-173 | AS-15 · Opción A («Eventos e informes IA»): eventos `ia.*` sin texto, con una versión nueva del catálogo y del texto del consentimiento, e informes de FI-20 B con IA, hechos con la clave de David sobre los datos ya agregados. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-174 | AS-16 · Opción A («Solo abierto»): las tareas siguen en segundo plano solo con PhootFlow abierto; al cerrar, pausa. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-175 | AS-17 · Opción B («Sí, con clave»): generar imágenes (y vídeo cuando haya un proveedor verificado) con la clave del usuario, **solo en GRAPHICS y EDITS**, con la procedencia de D-112; nunca sustituye un original. AI TO PRODUCTION sigue sin IA generativa (D-106 no cambia): esto se abre en el AI SYSTEM. Hoy no hay ningún proveedor de vídeo verificado (Sora y la vista previa de Veo cerraron en 2026). (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-176 | AS-18 · Opción A («Base técnica ya»): **la fase 0 técnica empieza ya** (contrato de proveedores, claves cifradas, marcar las acciones `ai`, plantillas sin conexión, además de los cimientos de `actions/`); el asistente con LLM y las cuotas van después del freemium. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-177 | AS-19 · Opción A («Más adelante»): claves de organización más adelante, con IDENTITY y Cloud. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-178 | AS-20 · Opción A («Sin entrenar con datos»): excluir proveedores que entrenan con archivos de clientes; Gemini solo de pago (el gratis no vale en el EEE); texto informativo antes de la primera clave; revisión jurídica de BYOK con D-90. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026) |
| D-179 | AS-21 · Opción A («Más adelante»): servidor MCP más adelante. (`docs/ai_system/19_AI_TECHNICAL_DECISIONS.md`) | Aprobada por David (22/12/2026); **modificada por D-225** |
| D-180 | 3D-1 · el módulo de mallas se llama **SCULPT** (antes MAYA, marca de Autodesk): «sculpt me gusta, lo damos por bueno». (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-181 | 3D-2 · A («Al cerrar los módulos»): el 3D se programa cuando se cierren los módulos actuales; antes solo maquetas y decisiones. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-182 | 3D-3 · A («RENDER primero»): orden RENDER → FORMS → SCULPT; JEWELRY después de FORMS, sin esperar a SCULPT. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-183 | 3D-4 · «Sí, módulo propio»: tres entornos nuevos (10 módulos); RENDER tiene botón y proyectos propios y además se abre desde los demás con «Enviar a RENDER». (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-184 | 3D-5 · A («Sí, Open CASCADE»): OCCT como motor de FORMS, en proceso aparte y descargable. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-185 | 3D-6 · A («Sí, pasar a la 3.12»): Python 3.12 en desarrollo e instalación, al empezar el 3D, avisando a quien use 3.11. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-186 | 3D-7 · C («Sí, probar los dos»): alta calidad = comparar el Blender del usuario y LuxCore con la misma escena; elige David con las imágenes delante. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-187 | 3D-8 · C («Sí, después»): la IA de 2D a 3D se decide después de SCULPT v1; se deja preparado. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-188 | 3D-9 · **Aplazada** con 3D-8: con qué se probaría esa IA. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aplazada por David (22/12/2026) |
| D-189 | 3D-10 · B («Sí, firmar antes de vender»): probar los motores sin firma de código; firmar antes de vender, o antes si Windows los bloquea. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-190 | 3D-11 · B («Sí, con pinceles»): SCULPT v1 = volumen por capas + pinceles inflar, suavizar, arrastrar y pellizcar; esqueleto y animación, después. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-191 | 3D-12 · B: modo técnico de VECTOR (croquis, cotas, restricciones, DXF) y también **DWG** con el conversor de la ODA instalado por el usuario; antes de programarlo se comprueban sus condiciones y, si no lo permiten, solo DXF. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-192 | 3D-13 · A («Sí, sexta familia»): familia «PhootFlow 3D Design» (nombre provisional) = VECTOR + FORMS + SCULPT + RENDER. Modifica D-135 y D-136. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-193 | 3D-14 · A («Sí, gratis y completos»): los módulos 3D siguen la regla D-139; se cobran los espacios. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-194 | 3D-15 · A («Sí, como añadido»): JEWELRY es añadido de 3D Design e incluido en COMPLETE. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-195 | 3D-16 · A («Sí, antes de repartir»): consulta legal antes de distribuir el 3D a nadie, también gratis: LGPL de OCCT, Blender externo, conversor de DWG y marcas SCULPT (ojo SCULPTO), 3D Design y VALLY. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-196 | 3D-17 · B («Reconocer formas también»): objeto híbrido, coser con límite, sección → croquis y reconocer planos y cilindros, que se enseñan para aceptarlos o corregirlos. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-197 | 3D-18 · A («Sí, la misma»): un solo motor de croquis exacto para VECTOR y FORMS. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-198 | 3D-19 · A («Sí, piezas cerradas»): FORMS trabaja con cuerpos cerrados; lo que no se cierra queda como croquis. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-199 | 3D-20 · A: si cambia el dibujo de VECTOR, avisar, enseñar el cambio y actualizar con un botón; automático como opción por pieza, y si algo se rompe siempre avisa antes. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §13) | Aprobada por David (22/12/2026) |
| D-200 | Maquetas 3D: FORMS A «Taller» (aire de SketchUp, cuatro vistas), SCULPT A «Estudio de escultura» y RENDER A «Estudio». Iconos «Dos tonos», colores de logo A y orden europeo de las vistas: son la recomendación de diseño con la que se sigue, sin respuesta expresa de David; se dejan en un solo sitio por si cambian. (Lienzo, página «Entornos 3D») | Distribuciones aprobadas por David (22/12/2026) |
| D-201 | JEWELRY incluye SCULPT además de FORMS y RENDER (precisa D-194). (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` anexo A) | Aprobada por David (22/12/2026) |
| D-202 | Espacio «Impresión 3D»: preparar piezas de FORMS o SCULPT y colocar varias en la cuba o bandeja, para la impresora que sea. Cómo se lamina queda por decidir. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` anexo A) | Aprobada por David (22/12/2026) |
| D-203 | Espacio «Mobiliario»: FORMS como motor y RENDER para formas, texturas e imágenes. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` anexo A) | Aprobada por David (22/12/2026) |
| D-204 | «Arquitectura e interiorismo» es un solo espacio, con dos comienzos; absorbe el `interior-design` planificado y se une a REAL ESTATE. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` anexo A) | Aprobada por David (22/12/2026) |
| D-205 | FORMS y SCULPT v1 importan modelos 3D para diseñar con ellos: STEP e IGES en FORMS (sin historial), mallas en SCULPT y como referencia o cuerpo de malla en FORMS. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §6.13) | Pedida por David (22/12/2026) |
| D-206 | Espacio «Personajes y animación», quinto del paquete 3D: empieza por personajes en 2D desde VECTOR y pasa al 3D cuando esté SCULPT. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` anexo A) | Aprobada por David (22/12/2026) |
| D-207 | Un cuerpo humano 3D con complexión regulable y articulaciones, común a Personajes, TATTOO y FASHION; en TATTOO se proyecta el tatuaje y se ven los pliegues al doblar. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` anexo A; `docs/tattoo_studio_arquitectura.md` §13) | Pedida por David (22/12/2026) |
| D-208 | El cuerpo 3D parte de MakeHuman, si la licencia de la versión lo permite, y distingue cuerpo masculino y femenino. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` anexo A) | Aprobada por David (22/12/2026) |
| D-209 | FASHION prueba las prendas en el cuerpo humano común, por complexión y postura, y las enseña en movimiento. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` anexo A) | Pedida por David (22/12/2026) |
| D-210 | PhootFlow en directo (cámara conectada, publicación y pantalla del evento) va dentro de PhootFlow; solo la web de invitados es aparte, en `PhootFlow Capture Live`. Después de cerrar los siete módulos. (`docs/PHOOTFLOW_LIVE.md`) | Aprobada por David (22/12/2026) |
| D-211 | PhootFlow en directo es un espacio de trabajo **de pago** sobre Events (`WS-LIVE` provisional), no una función incluida en Events. Nombre, precio y si entra en COMPLETE, por decidir. (`docs/PHOOTFLOW_LIVE.md`) | Decidida por David (22/12/2026) |
| D-212 | El espacio en directo (`WS-LIVE`) se vende aparte, como complemento del producto que trae Events (PF-PHO), y va incluido en COMPLETE (PF-ALL). Precio y nombre definitivo, por decidir; sin alta en el catálogo todavía. (`docs/PHOOTFLOW_LIVE.md`) | Aprobada por David (22/12/2026) |
| D-213 | Pantallas completas de RENDER aprobadas tal como están en el lienzo, página «Entornos 3D» (distribución A; piedra de cerámica, sin diamante; importa GLB y OBJ, STEP más adelante). Se puede construir su ventana. | Aprobada por David (22/12/2026) |
| D-214 | PhootFlow en directo se empieza ya, en paralelo (modifica el «después de cerrar los siete módulos» de D-210). Primero la carpeta en directo. (`docs/PHOOTFLOW_LIVE.md`) | Pedido por David (22/12/2026) |
| D-215 | Logos 3D: FORMS y SCULPT con la variante A. RENDER conserva el dibujo y cambia el amarillo por el cobre (#7A4A24 → #D9A679). Visor 3D común aprobado, con «Solo 3D» y «Cuatro vistas» (precisa D-200). | Aprobada por David (22/12/2026) |
| D-216 | Vector técnico: versión A, grupo «Técnico» propio en azul (#5FB4FF) que solo aparece con una capa técnica activa; al abrir un DXF sin unidades se pregunta sin ninguna marcada; «Empalmar» se llama «Redondear esquina». (Lienzo, página «Vector técnico») | Aprobada por David (22/12/2026) |
| D-217 | Pantallas del directo: durante el evento, A «Foco»; espacio en rojo anaranjado. Las flechas solo pasan de foto; las movidas o con ojos cerrados se proponen, nunca se apartan solas; mismas palabras que Events; falta dibujar «Cerrar el evento». Sin decidir: qué se publica solo, duración de la galería y descargas. (Lienzo, página «En directo») | Aprobada por David (22/12/2026) |
| D-218 | El directo tendrá caras: agrupar las de las fotos y que el invitado encuentre las suyas con un selfie. Se diseña y se prepara ya, apagado por defecto y por evento; no se abre a invitados reales sin revisión legal. (`docs/PHOOTFLOW_LIVE.md` §6) | Pedido por David (22/12/2026) |
| D-219 | El selfie del invitado se compara en el PC del fotógrafo, nunca en nuestro servidor. Sin PC encendido o sin Internet, la web ofrece las otras formas de buscar. (`docs/PHOOTFLOW_LIVE.md` §6) | Aprobada por David (22/12/2026) |
| D-220 | Opción: el fotógrafo puede guardar en **su** nube los datos de caras, cifrados y hasta cerrar la galería; se siguen comparando en un equipo suyo. Con el PC apagado, solo con un servidor propio, más adelante (D-45). El selfie no se guarda. (`docs/PHOOTFLOW_LIVE.md` §6) | Pedido por David (22/12/2026) |
| D-221 | Pantallas del directo aprobadas: «Cerrar el evento» y las tres de caras (fotógrafo, «Encuentra tus fotos» y cuando algo no sale bien). Aprueba el diseño, no abrir el selfie: sigue pendiente de la revisión legal, y la duración de la galería, sin decidir. (`docs/PHOOTFLOW_LIVE.md` §6) | Aprobada por David (22/12/2026) |
| D-222 | COLLABORATION, ENTITY HUB e IDENTITY se desarrollan al 100 %. Orden: lo que va sin servidor (C3 → C6 y el portal por Drive), luego IDENTITY y lo de servidor (I1–I7, K1–K5). Encender el servidor, desplegar y contratar sigue siendo decisión aparte de David. | Pedido por David (22/12/2026); el orden, del coordinador |
| D-223 | Función futura del 3D: «Crear 3D desde fotos» (una persona quieta, un producto o una pieza fotografiados alrededor). Se estudia después de RENDER v1; nada que programar aún. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §6.15) | Aprobada por David como futura (22/12/2026) |
| D-224 | «Proyectos enlazados» entre cuentas (no «Espacios enlazados»): un Workspace de quien invita, donde la otra cuenta entra como `colaborador_externo` con su cuenta y su licencia; fases E1–E4 sobre IDENTITY y COLLABORATION W1–W7, sin sistema aparte. Orden: IDENTITY, conexión local con agentes, proyectos enlazados, conexión remota. Propiedad, RAW y licencia del externo, por decidir (`docs/hoja_de_ruta/proyectos_enlazados_y_agentes.md`) | Aprobada por David (22/12/2026) |
| D-225 | Agentes externos por el estándar MCP, no solo para Muse. **Modifica D-179**: se adelanta el servidor MCP **local** (leer lo autorizado y crear archivos nuevos; nunca pisar, enviar ni borrar), tras el motor de herramientas; el remoto, después de IDENTITY y Cloud. Lo que diga el agente no cuenta como aprobación: las reglas fijas se confirman en PhootFlow (`docs/hoja_de_ruta/proyectos_enlazados_y_agentes.md`) | Aprobada por David (22/12/2026) |
| D-226 | Proyectos enlazados · Al desvincular, la cuenta externa conserva lo suyo (originales, plantillas, ajustes) y una ficha de lo entregado sin los archivos; lo entregado se queda en quien invitó. Enseñarlo en su portfolio, solo si quien invitó lo permite («Lo suyo y una ficha») (`docs/hoja_de_ruta/proyectos_enlazados_y_agentes.md`) | Aprobada por David (22/12/2026) |
| D-227 | Proyectos enlazados · Los RAW de la cuenta externa no van al proyecto por defecto: solo lo que entrega. Si quien invita los necesita, lo dice en la invitación y se ve antes de aceptar («A») (`docs/hoja_de_ruta/proyectos_enlazados_y_agentes.md`) | Aprobada por David (22/12/2026) |
| D-228 | Proyectos enlazados · La cuenta externa usa su propia licencia y no ocupa puesto de quien invita; sin el módulo necesario puede ver, comentar y aprobar, pero no editar («La suya»). Prestar un puesto: D-229 (`docs/hoja_de_ruta/proyectos_enlazados_y_agentes.md`) | Aprobada por David (22/12/2026) |
| D-229 | Préstamo de licencias: una empresa paga puestos y puede prestar uno a cualquier persona con cuenta de PhootFlow, aunque no sea de la empresa. Es un asiento de la licencia de organización (`docs/modelo_comercial.md` §7) y **cambia** la regla «un asiento solo vale si es miembro» (16, contratos). Alcance: D-230; plazo y devolución, por decidir. Solo diseño: depende de IDENTITY y de las organizaciones | Pedida por David (22/12/2026) |
| D-230 | La licencia prestada vale **solo para los proyectos enlazados de la empresa que la presta**; fuera de ellos, cuentan las licencias propias de la persona («solo para los proyectos de la empresa») (`docs/hoja_de_ruta/proyectos_enlazados_y_agentes.md`) | Aprobada por David (22/12/2026) |
| D-231 | Recorrido completo como prueba final del paquete 3D: personaje dibujado en VECTOR (Illustration) → 3D en SCULPT → camiseta de FASHION y tatuaje de VECTOR puestos en él → vídeo en RENDER. Cada pieza sigue enlazada a su original: si cambia, se avisa y se actualiza al pedirlo. No se da por cerrado el paquete hasta que este recorrido funcione entero. (Depende de D-206, D-207 y D-209) | Idea de David (22/12/2026); criterio de cierre propuesto por el coordinador |
| D-232 | Pantalla «Proponer al cliente» (lámina Colab6): preparar con 2 a 6 ramas, quién elige y quién opina, y seguimiento de la propuesta enviada; con la corrección de lo que falta por confirmar y el «no» señalado por rama. | Aprobada por David (22/12/2026) |
| D-233 | «Colaboración ▴» se abre desde la barra de abajo, a la derecha, igual que «Historial ▴» a la izquierda; un clic abre y otro cierra, y un número avisa de las novedades. Lámina Colab7: el número es lo nuevo; un punto, lo que espera tu decisión. Sustituye al botón del carril de Colab1–5. | Pedida y aprobada por David (22/12/2026) |
| D-234 | VZ-02 · Opción C («tres pasos, y la voz directa como opción más adelante»): voz a texto en el equipo, la IA y texto a voz; la voz nativa de un proveedor, después y a elección del usuario. En consecuencia, sin servidor de voz (VZ-01 A). (`docs/ai_system/20_AI_VOICE_INTERFACE.md` §15.2) | Aprobada por David (22/12/2026) |
| D-235 | VZ-06 · «Las dos»: pulsar para hablar por defecto y manos libres por sesión, que se enciende a mano y se apaga tras unos minutos de silencio; indicador siempre visible mientras escucha. Sin palabra de activación. (`docs/ai_system/20_AI_VOICE_INTERFACE.md` §15.2) | Aprobada por David (22/12/2026) |
| D-236 | VZ-07 · Opción B («solo lo de poco riesgo»): de viva voz solo se aprueban los pasos CONFIRM sin reglas fijas, con la tarjeta a la vista y 3 s para cancelar, nunca en manos libres; borrar, enviar, compartir, pagar, publicar y lo demás de las reglas fijas, siempre con un clic. (`docs/ai_system/20_AI_VOICE_INTERFACE.md` §15.2) | Aprobada por David (22/12/2026) |
| D-237 | Resto de la voz: VZ-04 A (voces de Windows para empezar), VZ-05 A (se interrumpe con una tecla; hablando, solo con cascos), VZ-08 A (audio nunca; transcripción 30 días, borrable o sin guardar), VZ-09 A (reconocimiento en el equipo), **VZ-10 B** (en Manual se puede preguntar y pedir instrucciones, sin ejecutar nada), VZ-12 A (voz nativa solo pulsando para hablar) y VZ-11 A (después del asistente por texto). VZ-03 A queda como criterio técnico: piezas sueltas, ni LiveKit ni Pipecat como marco. (`docs/ai_system/20_AI_VOICE_INTERFACE.md` §15.2) | Aprobada por David (22/12/2026) |
| D-238 | «Crear en 3D» desde un dibujo o una foto lo hace PhootFlow, sin servicios externos («podamos hacerlo nosotros, sin necesidad de pasar por meshy ni tripo ni nada»). Cierra 3D-9 (D-188): ni Meshy ni Tripo como proveedor. El cuándo (D-187, después de SCULPT v1) y el modelo local abierto, si lo hay, siguen por decidir. (`docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` §3.6) | Pedida por David (22/12/2026) |
| D-239 | «Crear en 3D con IA» entra en SCULPT como **segundo paso**, detrás del volumen por capas (D-190), con un modelo abierto en el equipo del usuario, que se descarga solo al pedirlo. Cierra D-187. Candidato: TripoSR (código y pesos MIT, 1,68 GB); probado el 22/12/2026 en el PC de David sin tarjeta gráfica: ≈ 40 s por personaje sencillo y 3,8 GB de memoria; pierde detalles pequeños y sale en una sola pieza. Sin probar: fotos, personas reales y poses difíciles. Antes de programarlo: ejecutarlo sin PyTorch (ONNX) si da lo mismo, suavizar la malla y conservar el dibujo original en el frente. | Aprobada por David (22/12/2026) |
| D-240 | FORMS admite **ensamblajes**, justo después de su v1 de una pieza y antes del espacio Mobiliario (antes, sin fecha en la fase 13 del documento 3D). Primera versión: varias piezas con nombre, color y material; colocarlas con uniones (cara con cara, eje en agujero, a una distancia); piezas repetidas que cambian juntas; editar una viendo las demás; avisar de choques; lista de piezas con cantidades y medidas; STEP con su estructura. Después: movimiento de bisagras y cajones, vista explosionada, herrajes de la biblioteca 3D y medidas ligadas entre piezas. El formato del proyecto se prepara para varias piezas **desde la v1**. | Pedida y aprobada por David (22/12/2026) |
| D-241 | Compatibilidad de FORMS con CATIA, SolidWorks, Creo, NX e Inventor. **1)** Con la v1: STEP en los dos sentidos, y con estructura, nombres y colores al llegar los ensamblajes (D-240); si se suelta un archivo propio de esos programas, se explica cómo guardarlo en STEP. **2)** Tras los ensamblajes: FORMS **reconoce las operaciones por la forma** (agujeros, redondeos, chaflanes, vaciados, extrusiones y patrones) y las hace editables; no son las originales, y lo que no reconoce lo dice. Candidato por auditar: Analysis Situs (BSD-3 según su ficha). Se mide con piezas reales de cada programa antes de prometerlo. **3)** Solo si hay clientes que lo pidan: lector comercial de los formatos propios, como complemento de pago; candidatos: HOOPS Exchange y CAD Exchanger (solo leen esos formatos; precio con presupuesto). HOOPS Exchange lee las operaciones de CATIA V5, Creo, NX y SolidWorks, pero no escribe esos formatos. Exportar a los formatos propios queda fuera. | Aprobada por David (22/12/2026) |
| D-242 | Amplía D-241: FORMS **se conecta con el programa de CAD instalado** en el PC del usuario por su vía oficial (API), para traer la pieza con sus operaciones, nombres y medidas originales y, si se puede, devolverla para que ese programa la guarde en su formato. Se empieza por estudiar SolidWorks; después, los demás. Antes de programar: qué permite cada API y sus condiciones de uso. **Sin ingeniería inversa** de lectores comerciales ni de los formatos propios. | Aprobada por David (22/12/2026) |
| D-243 | Logo del espacio «PhootFlow en directo»: A, punto de grabación con dos ondas a cada lado, degradado rojo #D81B2A → #FF6E5E y el logo de Events en la esquina (lámina «LiveLogo»). Sustituye al «LI» provisional. | Aprobada por David (22/12/2026) |
| D-244 | Bibliotecas 3D en LIBRARY, BL-01 a BL-09, todas la A: un catálogo con dos vistas (FORMS 3D y SCULPT 3D); los modelos en el equipo del usuario, en la carpeta que elija, bajados uno a uno de su web original; licencia por modelo, y con licencia desconocida solo uso privado, ni se comparte ni se entrega; los no comerciales no se ofrecen; primera fuente, Poly Haven; de serie pocos y tras revisión legal; búsqueda libre local en una fase posterior; se empieza por «Mis modelos 3D». **BL-10 (cuerpos de niños), pendiente.** (`docs/PHOOTFLOW_3D_ASSET_LIBRARY.md` §8) | Aprobada por David (22/12/2026) |
| D-245 | BL-10 · Opción A («Solo para ropa»): los cuerpos de niños de la biblioteca 3D solo se usan para diseñar y probar ropa en FASHION, siempre con una prenda base opaca que forma parte del cuerpo y no se puede quitar, ocultar ni hacer transparente, tampoco al exportar, en RENDER o en SCULPT; nunca en TATTOO. **Revisión legal antes de incluirlos**; hasta entonces, la ropa infantil se ve sobre un maniquí liso. (`docs/PHOOTFLOW_3D_ASSET_LIBRARY.md` §8) | Aprobada por David (22/12/2026) |
| D-246 | FORMS: **agujeros roscados** con el tipo de rosca y el paso a elegir («en el 3d también es interesante hacer agujeros roscados, poniendo los distintos tipos de roscas y pasos»). Detalle propuesto por el coordinador: una tabla como datos, con la norma de cada rosca y sus medidas comprobadas (métrica gruesa y fina, tubo, UNC/UNF, trapezoidal); se elige tipo, medida, paso, profundidad y mano, y PhootFlow pone la broca; dos formas de guardarla, «para el taller» (agujero con la broca y la rosca apuntada) y «modelada» (la hélice de verdad, para imprimir en 3D, con holgura); también avellanado, cajeado y rosca exterior. | Pedida por David (22/12/2026); el detalle, propuesta |
| D-247 | El cliente **puede comentar** en las entregas de Events compartidas por Drive («si, que puedan comentar»): el enlace se crea con permiso de comentar y lo que escriba llega a la bandeja como propuesta (D-20). Matiza D-16 (enlace abierto, solo para ver). Supuesto del coordinador: vale para las entregas nuevas; las ya compartidas no cambian solas. | Aprobada por David (22/12/2026) |
| D-248 | Conexión local con agentes (A2, D-225) · Opción A: servidor MCP **propio y mínimo**, solo por la entrada y salida estándar (sin puertos ni red) y sin dependencias nuevas, sobre el motor de herramientas de A1. El SDK oficial solo si algún día hace falta HTTP u OAuth. | Aprobada por David (22/12/2026) |
| D-249 | Qué tiene que ser la IA de PhootFlow, en palabras de David: «es como si trabajara un humano. Mediante escritura igual que hacemos aquí la IA ha de poder diseñar lo que el humano le encargue, adelantándose y siendo proactiva, proponiendo y que el humano valide», «o mediante voz como también hemos previsto». Es la meta de los modos Híbrido e IA: conversación escrita o hablada (D-234 a D-237) → entiende el encargo, propone, diseña con las herramientas de PhootFlow sobre un documento editable y la persona valida. Tiene que conocer el programa: «ha de saber utilizar a la perfección el programa», «ha de conocer como funciona phooflow para saber como trabajar de manera efectiva». No cambia D-164 ni D-236: lo que no se deshace y las reglas fijas se siguen confirmando. Cuándo se conecta un modelo (D-176 lo pone después del freemium), por decidir. | Pedida por David (22/12/2026) |
| D-250 | Se adelanta una prueba del asistente con IA de verdad («sí, adelantemos la prueba en Graphics»). **Modifica D-176**: antes del freemium, solo para David y solo en GRAPHICS, apagada para los demás; por escrito primero y con voz después; con su propia clave de Anthropic u OpenAI, que pone él en PhootFlow, y un tope de gasto. Lo demás de D-176 no cambia. | Aprobada por David (22/12/2026) |
| D-251 | La bienvenida C, «Describe o suelta», es el **puesto de mando de la IA**: «desde ahi ha de poder gestionarlo todo, abrir los modulos que necesite y dar en esa ventana principal el resultado de todo el trabajo». El trabajo va **en segundo plano**, sin llevar a la persona de un módulo a otro: «en segundo plano se irán abriendo y creando todo. Solo tiene que ir mostrandole lo que trabaja y el resultado, todo en esa misma ventana». Entrar en un módulo es elección suya. Una sola conversación para el encargo entero, aunque pase por varios módulos; el resultado se entrega ahí, con cada pieza editable en su módulo. No abre un motor aparte: se apoya en el elegir módulo, el motor de herramientas, las tareas y el Control Center ya aprobados. La prueba D-250 empieza con Graphics y se amplía módulo a módulo, solo cuando la IA pase sus encargos de prueba. | Pedida por David (22/12/2026) |
| D-252 | Quien trabaja con la IA no tiene que saber de módulos: «al usuario que trabaja con IA le tiene que dar igual los modulos, si es con vector, con graphics, con render, o con lo que sea. La IA es la que tiene que conocer el trabajo y hacerlo posible. Es importante que conozca lo que quiere el para qué y en qué formato debería ser el adecuado». La IA parte del **qué**, el **para qué** y **dónde se va a usar**; de ahí decide medidas, formato de entrega y módulos, y lo propone en llano para que la persona lo valide. En la ventana de la IA se habla de piezas y de uso, no de módulos; el módulo solo aparece al ir a retocar a mano. Lo que hoy no sepa hacer lo dice. Matiza D-251. | Pedida por David (22/12/2026) |
| D-253 | Ventana del encargo a la IA aprobada («sí, apruebo la ventana, empezad a programarla»): láminas IAChat1 a IAChat5 del lienzo, página «Asistente e IA»; IAChat6 (varias piezas) queda como dirección para más adelante. Divisor propio dentro de la bienvenida C; el aviso de «ha terminado» va en la fila de pestañas; sin decidir, espera como «Por validar» y no caduca; «Me lo quedo» guarda el diseño y prepara el PDF, sin enviar nada. Las fotos con caras no salen (D-165): PhootFlow le dice a la IA dónde están las caras, sin mandar la foto. | Aprobada por David (22/12/2026) |
| D-254 | En el chat de la IA se pueden añadir imágenes, documentos «cualquier cosa que pueda servir de referencia a la inteligencia artificial o al diseño», al encargar y en cualquier momento. Cada adjunto dice para qué es: **usarlo en el diseño** o **solo referencia** (estilo, información), y lo de referencia nunca acaba dentro de la pieza (misma regla que las Referencias, R-5). Se aplica D-165: aviso de qué sale y a quién, y lo que no puede salir se queda en el equipo. | Pedida por David (22/12/2026); la distinción de uso la propone el coordinador |
| D-255 | Cómo se ven las roscas en FORMS, elegible en Ajustes: **detallada** (la hélice real) o **simplificada**, con un halo alrededor del agujero, para que vaya más rápido («como hace solidworks»). Amplía D-246. Es solo la vista: no cambia la pieza ni lo que se exporta, que sigue decidiéndolo «Para el taller» o «Modelada». Propuesta del coordinador: simplificada de partida y, en ese modo, la hélice de una rosca modelada se calcula al exportar. | Pedida por David (22/12/2026); el detalle lo propone el coordinador |
| D-256 | Pantallas de COLLABORATION y ENTITY HUB aprobadas («Sí, las apruebo»): láminas Colab1 (bandeja «Te toca»), Colab2 (revisiones y visor), Colab3 opción **A** (resumen «Te toca / Esperas a otros», con los clientes a la izquierda) y Colab5 opción **A** con el botón «Ver como…» de la B (portal del cliente). Colab4 queda sustituida por Colab7 (D-233), ya hecha. | Aprobada por David (22/12/2026) |
| D-257 | IDENTITY se adelanta: «deberían poder registrarse desde la web y gestionar su usuario que vaya enlazado al programa y a su licencia». Una sola cuenta para la web, el programa y las licencias (ID-01 a ID-20, ya aprobadas). Se construye y se prueba todo sin encender nada: la migración, la función y la web se escriben y se prueban en local; aplicarlas, desplegar, contratar y tocar `phootflow.com` siguen siendo decisión de David. | Pedida por David (22/12/2026) |
| D-258 | Modelos económicos para la prueba de la IA: «plantealo con deepseek también». DeepSeek se añade **solo a la prueba de David**, con su clave y con encargos inventados: no salen fotos, logotipos, documentos ni datos de clientes. Para los clientes sigue fuera por D-178: su política dice que guarda los datos en China y que los usa para entrenar, y no se ha encontrado una exclusión para la API (leído el 22/12/2026). También se estudia un Qwen en el propio PC; cualquier descarga se pregunta antes. | Aprobada por David (22/12/2026), con el límite de datos |
| D-259 | IA local de PhootFlow: «la idea es que el cliente se la pueda descargar y ya esté phootflow optimizado para trabajar directamente con qwen». El cliente descarga desde PhootFlow un modelo abierto que trabaja en su PC, sin clave ni pago por uso y sin que salga nada. Es una opción más junto a los proveedores con clave. Modelo, equipo mínimo y calidad se deciden tras la prueba en el PC de David (Qwen 3.5 de 9B, Apache 2.0, con llama.cpp, MIT). Optimizar por este orden: instrucciones y herramientas, ejemplos resueltos y, solo si hace falta, afinar el modelo. Nunca se entrena con trabajos de clientes (D-178). | Dirección pedida por David (22/12/2026); la entrega a clientes espera a la prueba |
| D-260 | Antes de ofrecer la IA local, PhootFlow lee el equipo (tarjeta gráfica y su memoria, RAM, disco libre) y «si qwen no va a trabajar bien, que no le deje descargársela»: dice por qué y ofrece la IA con clave. Solo hay sí o no: si no va a ir bien, no se puede descargar («directamente si el trabajo no es bueno, que no le deje»). Los mínimos salen de medir, no de suponer. La comprobación se hace en el PC y no envía nada. | Pedida por David (22/12/2026) |
| D-261 | Pantallas de la cuenta de usuario aprobadas («Sí, las apruebo»): registro, confirmar el correo, entrar, recuperar, permitir el programa, «Mi cuenta» (perfil, licencias, dispositivos, seguridad, privacidad y baja) y Ajustes › Cuenta en el programa (`docs/maquetas/identity`). Se programan contra el servidor simulado. Encender, desplegar y el plazo de la baja siguen pendientes de David. | Aprobada por David (22/12/2026) |
| D-262 | Portfolio público del usuario con sus trabajos de PhootFlow («una página de usuario a modo de portfolio», «que pueda ser pública»). Privado de fábrica; se elige trabajo a trabajo; copias reducidas, nunca originales; respeta el consentimiento de quien sale (menores fuera sin permiso firmado) y los permisos de los proyectos de empresa (D-226). Usa el perfil público de ID-06. La meta es «algo así como behance de adobe»: perfiles que se descubren, se siguen y se contratan. Decidido («Sí, solo lo publicado»): PhootFlow guarda copias pequeñas para la web **solo de lo que el usuario publique**; los originales y todo lo privado siguen en su sitio. Es la única excepción a no alojar trabajos de clientes (D-63). Tres pasos: portfolio propio; descubrir (buscar, seguir, me gusta); contratar, sin pagos por medio al principio. Va después de cerrar los módulos y la cuenta. Antes de abrirlo: denuncias y retirada, normas de uso, derechos de autor, consulta legal y coste mensual. | Pedida por David (22/12/2026); alojamiento aprobado por David el mismo día |
| D-263 | Lámina IAChat7 aprobada («Sí, la apruebo»): elegir el nivel al encargar (Económico, Equilibrado, El mejor), repetir el encargo con otro nivel viendo lo que ha costado y compararlos lado a lado; se queda uno y los demás se apartan, recuperables. PhootFlow no puntúa cuál es mejor. Qwen en el equipo y DeepSeek (solo pruebas) se añaden con el mismo estilo. | Aprobada por David (22/12/2026) |
| D-264 | Lámina de ensamblajes de FORMS aprobada («sí, apruebo la lámina de ensamblajes», en la sesión de Diseño): pestañas Piezas · Unir · Choques · Materiales; unir señalando dos caras; lo que queda libre es información; choques en rojo con su volumen y «Es a propósito»; pieza cambiada, que falta o dañada sin tocar el montaje; lista de materiales sin peso ni precio. Fija, Eje con eje y Ángulo siguen el modelo de «Cara con cara». Crear y abrir un ensamblaje espera su dibujo. | Aprobada por David (23/12/2026) |
| D-265 | Lámina de crear y abrir un ensamblaje de FORMS aprobada («sí, apruebo la lámina de crear y abrir un ensamblaje»): panel de inicio que se quita al dibujar, «Nuevo ensamblaje» y «Nuevo ensamblaje con esta pieza», ensamblaje recién creado y ventana «Abrir» con piezas y ensamblajes juntos. | Aprobada por David (23/12/2026) |
| D-266 | Chapa en FORMS: «un módulo de chapa el cual pudieras tener el desplegado de la chapa completa». Traer un STEP de una chapa plegada, reconocerla (espesor, caras y pliegues), sacar el desplegado y llevarlo a VECTOR como vista 2D en mm (capa técnica: contorno, agujeros y líneas de pliegue; DXF). Es un grupo de FORMS, no un módulo nuevo del carril. El alargamiento de los pliegues (factor K) lo decide el usuario o su taller: PhootFlow propone un punto de partida y lo dice. Lo que no se pueda desplegar exacto se dice, nunca se inventa. Va después de la ventana de ensamblajes; antes de programar la ventana, su lámina. | Pedida por David (23/12/2026) |
| D-267 | Lámina de precios, compra, «Listo» y Licencias en la web aprobada («sí, apruebo la lámina de precios, compra y licencias»; página «Web y compra» del lienzo, `WebCompra`), con móvil y avisos. Permite programar las pantallas contra el Stripe simulado. No fija precios ni enciende cobros. Cambiar de plan nunca cobra dos planes. Por decidir antes de vender: precios y ahorro anual, equipos por licencia, en qué planes entran RENDER, FORMS, SCULPT y En directo, y el texto del desistimiento (con el asesor). | Aprobada por David (23/12/2026); **Precios y Compra se reabren** el mismo día: «hay más tipos de licencias» (faltan el FREE de D-135…D-145, 3D Design, FASHION, espacios de pago, equipos y préstamo) |
| D-268 | Precios de partida («a priori»): cada familia, 19 €; cada espacio que se elija, 2 €; dos familias, 10 % de descuento (34,20 €); tres familias, 30 % (39,90 €); COMPLETE, el precio de tres familias sin descuento (57 €) más los espacios aparte. Leído «entornos de trabajo» como espacios (workspaces). **Por aclarar con David:** si sigue el FREE con módulos completos (D-136, D-139, D-145), que choca con cobrar la familia; COMPLETE sale más caro que tres familias que juntas dan los 7 módulos (PHOTOGRAPHY + CREATIVE + FASHION); si el descuento cuenta sobre los espacios; cuatro familias o más; al mes y con IVA; pago anual. No se aplica nada al catálogo hasta aclararlo. | Pedida por David (23/12/2026), con puntos abiertos |

Las D-180…D-199 son 3D-1…3D-20 de la auditoría 3D (3D-n = D-(179 + n)), respondidas por David una a una el
22/12/2026 por la sesión coordinadora; contexto y opciones en `docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md`. Se apartó de la
recomendación del documento en 3D-4 (módulo propio), 3D-12 (B) y 3D-17 (B). D-192 modifica D-135 y D-136: habrá seis
familias. No autorizan empezar a programar antes de cerrar los módulos actuales (D-181).

Las D-13…D-21 salen de la auditoría de COLLABORATION (`docs/PHOOTFLOW_COLLABORATION_ARCHITECTURE.md` §13), donde
está el contexto y las alternativas.

Las D-22…D-41 son las decisiones ID-01…ID-20 de IDENTITY, aprobadas por David el 17/12/2026; el contexto, las
alternativas y las consecuencias están en `PhootFlow Capture Live/docs/15_IDENTITY_DECISIONS.md` (y la arquitectura
en `15_PHOOTFLOW_IDENTITY.md`). D-04 queda modificada por ID-03 (métodos de acceso) e ID-04 (la licencia apunta a
la cuenta o a la organización, no hay tabla `cuentas` propia).

Las D-43…D-48 son decisiones del documento 16 de COLLABORATION (Workspaces, organizaciones y PDM), aprobadas por
David el 17/12/2026; contexto en `PhootFlow Capture Live/docs/16_COLLABORATION_DECISIONS.md`. Siguen abiertas D-17,
D-18, el momento de D-05 y el precio; el resto de CO-xx sigue como propuesta.

Las D-49…D-70 son las decisiones ES-01…ES-22 del estudio de escala (`docs/PHOOTFLOW_ESCALA.md` §7; ES-nn =
D-(48 + nn)), aprobadas por David el 17/12/2026 una a una con la recomendación; contexto, cifras y alternativas en ese
documento. Parten de la **regla 0** (D-49). Modifican D-03 (D-63), D-21 (D-65, que queda aprobada así), D-43 en el
nivel seguro de CO-07 (D-66) y precisan D-47 (D-52); D-12 sigue, con las cuotas de bytes `storage.*` reservadas para
la ampliación D-69. El gasto de PITR (D-60) y de la prueba de carga (D-61) se pregunta con su precio antes de hacerlo.

Las D-95…D-102 son las decisiones CO-21…CO-28 de COLLABORATION (historial, hitos y ramas de cada archivo),
aprobadas por David el 17/12/2026 una a una; contexto en `PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md`
y `16_COLLABORATION_DECISIONS.md`. D-96 (CO-22) quedó en 250 MB por archivo; D-99 (CO-25), reserva del archivo entero.

Las D-71…D-84 son las decisiones de LICENCIAS WEB (`docs/licencias_web.md` §11) y las D-85…D-94, ER-01…ER-10 del
REGISTRO DE ERRORES (`docs/registro_errores.md` §11); todas aprobadas por David el 17/12/2026. ER-11 (plan gratuito
de Supabase y cuándo pagar) es la misma decisión que D-70.

Las D-135…D-158 son FI-01…FI-24 de FREEMIUM & PRODUCT INSIGHTS (PROMPT 18; FI-nn = D-(134 + nn)), aprobadas por
David una a una el 22/12/2026 por la sesión coordinadora; contexto y opciones en
`docs/freemium_insights/18_TECHNICAL_DECISIONS.md`. Eligió la recomendación salvo en FI-13 (B: en la bienvenida),
FI-20 (A como base y la B diseñada) y FI-23 (B: «Lanzar y revisar», con riesgo RGPD). En FI-04, FI-05 y FI-14
cambió de opinión antes de quedarse con la recomendada. D-143 modifica D-74.

La D-134 (CO-36) es la precisión de David del 17/12/2026: «pero el equipo debería poder ver las ramas y las
versiones» y «Sí, al hacer check-in».

Las D-127…D-133 son CO-29…CO-35 de COLLABORATION (historial por acciones), aprobadas por David el 17/12/2026:
CO-29…CO-32 «Sí, apruébalo», CO-33 «si, y además también aunque deshagas puedes volver hacia adelante también, por
si te has equivocado» (de ahí CO-35), CO-34 «Sí, privada». D-128 matiza D-97, D-129 cambia D-96 y D-132 extiende
D-100.

La D-126 es el requisito de David del 17/12/2026 sobre la marca de agua en lo compartido (C2).

Las D-124 y D-125 son las dos dudas de COLLABORATION C2 (caducidad de los enlaces y marca en las revisiones de
páginas de Flow), respondidas por David el 17/12/2026: «Sí, apruébalo» y «Sí, con marca».

Las D-103…D-123 son las decisiones AP-01…AP-21 de AI TO PRODUCTION (AP-nn = D-(102 + nn)), respondidas por David
el 17/12/2026 una a una; contexto, opciones y consecuencias en `PhootFlow Capture Live/docs/17_AI_TO_PRODUCTION_TECHNICAL_DECISIONS.md`
y la serie 17_*. Todas aprobadas salvo D-115 (AP-13, primer RIP de DTF), que queda pendiente. No autorizan empezar la
implementación: sigue la regla de terminar antes los 7 módulos y LIBRARY.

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
**Modificada por D-63 (17/12/2026).** Por la regla 0 (D-49), Cloud no tiene Storage de archivos de clientes: las
renditions van al almacenamiento del cliente y el portal las pide allí con enlaces firmados; Supabase Storage solo
para foto de perfil y logo (D-68). Sigue siendo encargado del tratamiento por metadatos, comentarios y correos, pero
sin fotos de personas. Coste recurrente: solo el plano de control (`docs/PHOOTFLOW_ESCALA.md` §3.5).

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

### D-49 · Regla 0: PhootFlow Cloud no aloja archivos de clientes (aprobada por David el 17/12/2026)
**Decisión.** «Nosotros no alojamos los diseños ni las imágenes de los clientes. Cada cliente escoge si hacerlo en su
servidor, PC, la nube que haya contratado, o lo que quiera» (David). Cloud guarda solo coordinación: cuentas,
organizaciones, permisos, versiones como metadatos y huellas, reservas, actividad y comentarios; ni originales ni
derivados (vistas, renditions con marca, miniaturas). Los enlaces los firma el programa del dueño, el servidor de la
empresa o una credencial delegada opcional (D-67).
**Consecuencias.** Modifica D-03 (D-63), D-21 (D-65) y el nivel seguro de CO-07 (D-66); un almacenamiento de
PhootFlow solo como ampliación opcional y de pago (D-69). Detalle y cifras en `docs/PHOOTFLOW_ESCALA.md`.
