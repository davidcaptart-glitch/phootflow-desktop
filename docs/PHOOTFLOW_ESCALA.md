# PHOOTFLOW · Arquitectura escalable (de pocos usuarios a miles a la vez)

**Estado:** ESTUDIO para decidir. Solo documento: no autoriza código, migraciones, despliegues ni cambios en
Supabase (ni en el panel, ni en la migración 003, ni en la tabla `ajustes`).
**Fecha:** 17/12/2026. **Encargo:** sesión coordinadora, a petición de David («pocos usuarios activos al principio,
pero con potencial para miles trabajando a la vez»).
**Parte de** los principios que David ya aprobó (idea base, cuatro capas, tres etapas y siete reglas) y de lo
decidido en D-01…D-48 (`docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`). Las decisiones nuevas van en §7 con el prefijo
**ES-** para que el coordinador las pase al registro.

## 0. Resumen para David

- **La nube de PhootFlow casi no trabaja; lo que crece son los bytes.** Con 5.000 personas a la vez, el plano de
  control (inicios de sesión, latidos de reservas, listados, avisos) se queda en unas **150–300 peticiones por
  segundo**: cabe en un solo Postgres mediano. Lo que crece de verdad es lo que se **descarga**: una galería de
  boda vista por 150 invitados son unos **9 GB**; un fotógrafo con cuatro eventos al mes, unos **45 GB al mes de
  salida**. En la etapa 3 eso es **más de un petabyte al mes**: ahí está el coste, no en el servidor. Con R2 la nube entera
  cuesta ≈ 35 $/mes al arrancar, ≈ 250 $ con 100 profesionales, ≈ 2.800 $ con 2.000 y ≈ 40.000 $ con 30.000 (§3.2).
- **Por eso la decisión que más dinero cambia es dónde viven las galerías y entregas** (ES-01): en un almacén sin
  coste de salida (Cloudflare R2) frente a pagar cada GB descargado (§3).
- **Los RAW no deben ir a PhootFlow Cloud por defecto** (ES-02): 250 GB por sesión grande. Siguen en el equipo, en
  el Drive del usuario o en un archivo de pago con cuota.
- **Lo que se rompe primero** no es Postgres: en la etapa 1, el coste de salida de las galerías si no se separa; en
  la 2, las conexiones de Realtime y las tablas que solo crecen (actividad, latidos); en la 3, un único proyecto
  para todos (vecinos ruidosos, una sola región, límites por IP de oficinas grandes). Ver §4.
- **Lo ya diseñado cumple casi todo**: URLs firmadas, reglas en SQL, idempotencia por `peticion_id`, avisos que solo
  avisan. Falta sobre todo **`organizacion_id` en todas las tablas** (y una organización personal para quien trabaja
  solo), **cuotas por organización**, **latido por dispositivo** en vez de por reserva y que el servidor **no mueva
  ni relea bytes** al confirmar una versión (§5).
- **Antes de abrir la nube**: prueba de carga con 1.000 usuarios sintéticos en un proyecto de ensayo con k6, y
  monitorización con alertas (§6).

## 1. Modelo de carga

### 1.1 Quién usa la nube y cómo

| Tipo | Qué hace en la nube | Cliente |
|---|---|---|
| **Profesional con licencia** | Inicia sesión, renueva el token, pide su licencia, reserva y confirma archivos de equipo, recibe avisos, sube vistas y entregas de lo que comparte | PhootFlow de escritorio (pesado en local, D-01) |
| **Colaborador con cuenta** sin licencia (community manager, cliente de empresa) | Ve, comenta y aprueba en el visor | Web o PWA |
| **Invitado sin cuenta** (los novios, sus familias, un club) | Abre una galería, elige, comenta, descarga | Portal web (D-18), enlace de COLLABORATION (D-48) |

Todo lo pesado (revelar RAW, IA, exportar, la marca de agua de D-07) ocurre en el PC del profesional. La nube solo
coordina y guarda lo compartido.

### 1.2 Tamaños reales de PhootFlow (de las mediciones y planes del proyecto)

| Dato | Cifra | Fuente |
|---|---|---|
| Análisis de Events | 0,84 s/foto; `analisis.json` 8,9 MB para 2.000 fotos (≈ 4,5 KB/foto → ≈ 45 MB con 10.000) | `tools/bench_sesion.py`, fila E1 de `docs/hoja_de_ruta/modulos_pendientes.md` |
| Reanudar una sesión de 2.000 | 7 s, pico de memoria 2 GB | Ídem |
| LIBRARY con 10.000 fotos | Lectura ≈ 6–9 s en el hilo, abrir la sesión ≈ 0,9 s; caché de módulos 0,04 s | `tools/bench_library.py`, CLAUDE.md §LIBRARY |
| Empezar a revisar una sesión ya analizada desde la nube | ≈ 200 MB (≈ 50 MB análisis y revisión + ≈ 150 MB de miniaturas de 320 px a ≈ 15 KB) | `plan_almacenamiento_S4.md` §11 |
| Vistas de 1600 px | ≈ 250 KB/foto → 2,5 GB por 10.000 | Ídem |
| RAW Sony | ≈ 25 MB/foto → **250 GB** por 10.000 | Ídem |
| Entregas JPG | ≈ 3 MB/foto | Ídem |
| Sesión máxima | 10.000 fotos | Encargo y E1 |

Las cifras de previas y del análisis por foto de S4 son estimadas por su sesión; las de E1 están medidas.

### 1.3 Supuestos de uso (para dimensionar; se corrigen con datos reales en la etapa 1)

| Supuesto | Valor | Por qué |
|---|---|---|
| Activos al día / cuentas | 40 % | Herramienta de trabajo diario |
| Simultáneos en la hora punta / cuentas | 15 % | Jornada laboral concentrada en una zona horaria |
| Eventos con galería por profesional y mes | 4 (sesión típica de 2.000 fotos, 600 entregadas) | Fotógrafo de eventos |
| Invitados por galería | 150 | Boda media |
| Visita de un invitado | 150 vistas (≈ 37 MB) + 400 miniaturas (≈ 6 MB) + descargas medias (10 % descarga 50 entregas de 3 MB → ≈ 15 MB) ≈ **60 MB** | §1.2 |
| Descarga completa de la entrega por el cliente | 600 × 3 MB ≈ 1,8 GB por evento | §1.2 |
| Salida por profesional y mes | 4 × (150 × 60 MB + 1,8 GB) ≈ **43 GB** (se usa 45 GB) | Cálculo |
| Almacenado por profesional (galerías vivas 6 meses, sin RAW) | 24 eventos × (2.000 vistas y miniaturas ≈ 0,53 GB + 600 entregas ≈ 1,8 GB) ≈ **56 GB** | Cálculo; D-21 propone caducidad + 30 días |
| Reservas de archivos de equipo | La mitad de los simultáneos con 2 reservas abiertas | Diseño, Flow, Vector; Events no reserva (trabaja en local) |
| Documentos de equipo (PDM) | ≈ 5 GB por organización, versiones incluidas | `.pfvector`, `.pfflow`, diseños: pocos MB cada uno |

### 1.4 Usuarios por etapa

| | Etapa 1 | Etapa 2 | Etapa 3 |
|---|---|---|---|
| Profesionales con cuenta | 0–100 | 100–2.000 | 2.000–30.000 |
| Simultáneos en hora punta (cuentas) | ≤ 25 | ≤ 400 | **≥ 5.000** («miles a la vez») |
| Visitas de invitados al mes | ≤ 60.000 | ≤ 1,2 M | ≤ 18 M |
| Invitados a la vez en un pico (galería publicada el lunes) | ≤ 100 | ≤ 1.500 | ≤ 20.000 |

### 1.5 Peticiones por segundo del plano de control

Frecuencia por cliente con cuenta abierto (escritorio o web):

| Tipo | Frecuencia | Nota |
|---|---|---|
| Inicio de sesión + `registrar_dispositivo` + token de licencia + listados iniciales | 1 vez al día (≈ 13 peticiones en total; el listado inicial de un Workspace de 10.000 archivos son 10 páginas de 1.000) | Pico de la mañana: el 30 % de los activos del día en 15 min |
| Renovar el access token | 1/h (caducidad por defecto de Supabase Auth: ver §2.4) | 0,00028/s por cliente |
| Token de licencia (`license.watch`) | 1 cada 6 h | Despreciable |
| Latido de reservas (D-46) | 1/min **por reserva** como está escrito; 1/min **por dispositivo** con ES-03 | Media: 1 por usuario y minuto (escrito) o 0,5 (ES-03) |
| Listado incremental (`archivos desde`, `actividad desde_seq`) | Al recibir un aviso + 1 cada 5 min de respaldo | ≈ 0,3/min |
| Acciones (pedir, confirmar, comentar, aprobar, compartir) | 1 cada 5 min | ≈ 0,2/min |
| Firmar subidas | 1 llamada por lote de 100 archivos | Los bytes no pasan por la función |
| Conexiones Realtime | 1,3 por cliente abierto (escritorio + alguna pestaña) | Un mensaje recibido por minuto de media |
| Invitado en una galería | ≈ 5 llamadas por visita (lista + URLs firmadas por páginas de 100) | Los bytes, del CDN |

Resultado (media en la hora punta / ráfaga de la mañana o de una galería publicada):

| | Etapa 1 (25) | Etapa 2 (400) | Etapa 3 (5.000) |
|---|---|---|---|
| Latidos (escrito / ES-03) | 0,4 / 0,2 rps | 7 / 3,5 rps | 83 / 42 rps |
| Renovación de tokens | 0,01 rps | 0,1 rps | 1,4 rps |
| Listados + acciones | 0,2 rps | 3,5 rps | 42 rps |
| Galerías (invitados) | 0,2 rps (ráfaga 2) | 3 rps (ráfaga 25) | 30 rps (ráfaga 330) |
| **Total funciones, media** | **≈ 1 rps** | **≈ 14 rps** | **≈ 160 rps** |
| **Ráfaga** (mañana + galería viral) | ≈ 5 rps | ≈ 60 rps | ≈ 600 rps |
| Consultas a Postgres (≈ 4 por llamada) | ≈ 4 qps | ≈ 60 qps | ≈ 650 qps (ráfaga 2.500) |
| Conexiones Realtime a la vez | ≈ 35 | ≈ 520 | ≈ 6.500 (los invitados **sin** Realtime) |
| Invocaciones de funciones al mes (22 días × 8 h de punta + resto a un 20 %) | ≈ 0,05 M | ≈ 0,7 M | ≈ 8–10 M |

Bytes (lo que crece de verdad):

| | Etapa 1 | Etapa 2 | Etapa 3 |
|---|---|---|---|
| Salida al mes (galerías y entregas, 45 GB/profesional) | ≤ 4,5 TB | ≤ 90 TB | ≤ 1,35 PB |
| Almacenado (56 GB/profesional, sin RAW) | ≤ 5,6 TB | ≤ 112 TB | ≤ 1,7 PB |
| Subidas (entrada, gratis en todos los proveedores revisados) | ≈ 1,5 TB/mes | ≈ 30 TB/mes | ≈ 450 TB/mes |
| Si se guardaran los RAW (50 GB por evento de 2.000 fotos) | +2,4 TB por profesional y año | — | — |

**Lectura:** el plano de control de la etapa 3 equivale a un servicio pequeño; la salida de bytes equivale a un
CDN mediano. Una sesión abierta en modo «nube con caché» (S4 §11) son 200 MB para empezar y 2,5 GB si se miran
todas las vistas: tráfico de la propia cuenta, que también cuenta como salida si el almacén la cobra.

## 2. Límites de Supabase comprobados

Leído el **17/12/2026** solo en `supabase.com/docs` y `supabase.com/pricing`. Lo que no aparece en una página
oficial va como **NO VERIFICADO**. Las cifras cambian: se vuelven a comprobar antes de abrir la nube.

### 2.1 Planes y compute

| Dato | Cifra | URL |
|---|---|---|
| Pro | Desde 25 $/mes, con 10 $/mes de créditos de compute (cubren un Micro) | https://supabase.com/pricing · https://supabase.com/docs/guides/platform/billing-on-supabase |
| Team | Desde 599 $/mes | https://supabase.com/pricing |
| Facturación | Por organización de Supabase; cada proyecto suma su compute | https://supabase.com/docs/guides/platform/billing-on-supabase |
| Tope de gasto | Activado por defecto en Pro; al pasar una cuota **se impide seguir usando** ese concepto hasta el siguiente ciclo (incluida la salida de Storage). No cubre compute, réplicas, IOPS extra, IPv4, *log drains* ni PITR | https://supabase.com/docs/guides/platform/cost-control |
| Disco | 8 GB incluidos, luego 0,125 $/GB (gp3); 3.000 IOPS y 125 MB/s incluidos | https://supabase.com/docs/guides/platform/compute-and-disk |
| Copias | Diarias: Pro 7 días, Team 14; PITR 100 $/mes por 7 días | https://supabase.com/pricing |
| SLA de disponibilidad | Solo Enterprise | https://supabase.com/pricing |

Compute (https://supabase.com/docs/guides/platform/compute-and-disk):

| Tamaño | CPU | RAM | ≈ $/mes | Conexiones directas | Clientes del *pooler* |
|---|---|---|---|---|---|
| Micro | compartida | 1 GB | 10 | 60 | 200 |
| Small | compartida | 2 GB | 15 | 90 | 400 |
| Medium | compartida | 4 GB | 60 | 120 | 600 |
| Large | 2 vCPU | 8 GB | 110 | 160 | 800 |
| XL | 4 vCPU | 16 GB | 210 | 240 | 1.000 |
| 2XL | 8 vCPU | 32 GB | 410 | 380 | 1.500 |
| 4XL | 16 vCPU | 64 GB | 960 | 480 | 3.000 |
| 8XL | 32 vCPU | 128 GB | 1.870 | 490 | 6.000 |
| 16XL | 64 vCPU | 256 GB | 3.730 | 500 | 12.000 |

24XL y 48XL aparecen solo en la tabla de disco: CPU, RAM y precio **NO VERIFICADO**.

### 2.2 Conexiones y *pooler* (Supavisor y PgBouncer dedicado)

| Dato | Cifra | URL |
|---|---|---|
| Puertos | 5432 = directa o *pooler* compartido en modo sesión; 6543 = modo transacción (para *serverless*) | https://supabase.com/docs/guides/database/connecting-to-postgres |
| *Pooler* compartido | Solo IPv4; sin sentencias preparadas en modo transacción | Ídem |
| *Pooler* dedicado | Desde Pro, PgBouncer, solo modo transacción, con sentencias preparadas (≥ 1.21) | Ídem |
| Tamaño del *pool* | Ajustable; directas + los dos *poolers* por debajo de `max_connections` | https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits |
| Valor por defecto del *pool* | **NO VERIFICADO** | — |

Consecuencia: las funciones hablan con Postgres por PostgREST (`rpc`) o por el puerto 6543, nunca abren una conexión
directa por petición. Con eso, el límite de conexiones no es el que se rompe (§4).

### 2.3 Realtime

| Dato | Free | Pro / Team | URL |
|---|---|---|---|
| Conexiones a la vez (límite duro) | 200 | **10.000** | https://supabase.com/docs/guides/realtime/limits |
| Mensajes por segundo | 100 | 2.500 | Ídem |
| Uniones a canal por segundo | 100 | 2.500 | Ídem |
| Canales por conexión | 100 | 100 | Ídem |
| Carga de Broadcast / Postgres Changes | 256 KB / 1.024 KB | 3.000 KB / 1.024 KB | Ídem |
| Cómo se cuentan | Postgres Changes: un mensaje por cambio **y por cliente que escucha**; Broadcast: uno enviado + uno por suscriptor | | https://supabase.com/docs/guides/platform/manage-your-usage/realtime-messages |
| Incluido y precio | 5 M mensajes, luego 2,50 $/millón | | Ídem |
| Conexiones pico incluidas | 500, luego 10 $ por cada 1.000 | | https://supabase.com/docs/guides/platform/manage-your-usage/realtime-peak-connections |
| Rendimiento máximo de Postgres Changes | **NO VERIFICADO** (no se publica) | | — |

### 2.4 Auth

| Dato | Cifra | URL |
|---|---|---|
| MAU incluidos | Pro y Team 100.000; luego 0,00325 $/MAU (cuenta quien inicia sesión o renueva) | https://supabase.com/docs/guides/platform/manage-your-usage/monthly-active-users |
| Correo integrado | 2 correos por hora (de ahí ID-12: SMTP propio) | https://supabase.com/docs/guides/auth/rate-limits |
| `/token` (renovar incluido) | 150 cada 5 min **por IP**, ráfagas de 30 | Ídem |
| Registro, enlace mágico, OTP, recuperar | 30 cada 5 min por IP | Ídem |
| Caducidad por defecto del access token | **NO VERIFICADO** en esta lectura (se usa 1 h para el modelo de carga; comprobar en I1) | — |

### 2.5 Storage

| Dato | Cifra | URL |
|---|---|---|
| Tamaño máximo de archivo | Free 50 MB; Pro y Team hasta 500 GB (ajuste global, por defecto **NO VERIFICADO**) | https://supabase.com/docs/guides/storage/uploads/file-limits |
| Subida reanudable (TUS) | Bloques de 6 MB; recomendada por encima de 6 MB; la URL vale 24 h; host directo `<proyecto>.storage.supabase.co` | https://supabase.com/docs/guides/storage/uploads/resumable-uploads |
| Protocolo S3 | Multipart y URLs prefirmadas (SigV4); sin versionado, sin Object Lock; fase (alfa/beta/GA) **NO VERIFICADO** | https://supabase.com/docs/guides/storage/s3/compatibility |
| Suma SHA-256 al subir (para R-05) | **NO VERIFICADO** | — |
| Smart CDN | Desde Pro; invalida en ≤ 60 s; **cada token firmado es una entrada de caché distinta**; caducar un token no vacía la caché | https://supabase.com/docs/guides/storage/cdn/smart-cdn |
| Almacenado | 100 GB incluidos en Pro, luego 0,0213 $/GB-mes | https://supabase.com/docs/guides/platform/manage-your-usage/storage-size |
| Salida | Pro: 250 GB sin caché + 250 GB desde caché; luego **0,09 $/GB** sin caché y **0,03 $/GB** desde caché (cuenta base de datos, Auth, Storage, funciones y Realtime) | https://supabase.com/docs/guides/platform/manage-your-usage/egress |
| Transformaciones de imagen | 100 imágenes de origen, luego 5 $ por 1.000 (no hacen falta: las vistas las hace el escritorio, D-07) | https://supabase.com/docs/guides/platform/manage-your-usage/storage-image-transformations |

### 2.6 Edge Functions

| Dato | Cifra | URL |
|---|---|---|
| Memoria | 256 MB | https://supabase.com/docs/guides/functions/limits |
| CPU por petición | 2 s (sin contar la espera de E/S) | Ídem |
| Duración máxima | Free 150 s, Pro 400 s; sin respuesta en 150 s → 504 | Ídem |
| Tamaño | 20 MB empaquetada con la CLI | Ídem |
| Invocaciones | Pro 2 M incluidas, luego 2 $/millón (OPTIONS no cuenta) | https://supabase.com/docs/guides/platform/manage-your-usage/edge-function-invocations |

Consecuencia: nada que lea un archivo grande, comprima o haga hash de un original cabe en una función (R-04, R-05).

### 2.7 Réplicas de lectura y colas

| Dato | Cifra | URL |
|---|---|---|
| Réplicas | Pro, Team y Enterprise; AWS; compute ≥ Small; Postgres 15+ | https://supabase.com/docs/guides/platform/read-replicas/getting-started |
| Cuántas | Hasta 2 por debajo de XL, hasta 5 desde XL | Ídem |
| Coste | Mismo compute que el primario, por horas; disco × 1,25; **fuera del tope de gasto** y sin créditos | https://supabase.com/docs/guides/platform/manage-your-usage/read-replicas |
| Qué usa la réplica | Solo los GET de la Data API (PostgREST); Auth, Storage y Realtime no | Ídem |
| Regiones de réplica | **NO VERIFICADO** | — |
| Queues (pgmq) | Sobre `pgmq`; entrega garantizada y «exactamente una vez» dentro de la ventana de visibilidad | https://supabase.com/docs/guides/queues |
| Queues: fase, límites, precio | **NO VERIFICADO** | — |

### 2.8 Observabilidad y regiones

| Dato | Cifra | URL |
|---|---|---|
| Retención de registros | Pro 7 días, Team 28, Enterprise 90 | https://supabase.com/pricing |
| Métricas (Prometheus) | `https://<ref>.supabase.co/customer/v1/privileged/metrics`, en **beta**; raspado cada minuto | https://supabase.com/docs/guides/telemetry/metrics |
| Regiones en la UE | eu-central-1 Frankfurt (la general de Europa), eu-west-1 Irlanda, eu-west-3 París, eu-north-1 Estocolmo («la región no prueba cumplimiento normativo») | https://supabase.com/docs/guides/platform/regions |

## 3. Coste por etapa

Precios leídos el **17/12/2026**, en dólares, sin impuestos. Los de AWS salen de su *Price List API* oficial
(`pricing.us-east-1.amazonaws.com`; la página de precios carga las tablas por JavaScript) con la fecha de publicación
de cada archivo; los demás, de las páginas indicadas.

### 3.1 Precios de los almacenes y CDN

| Proveedor | Almacenado | Salida a Internet | Operaciones | URL (fecha del dato) |
|---|---|---|---|---|
| **Supabase Storage** (Pro) | 100 GB incluidos, luego 0,0213 $/GB-mes | 250 + 250 GB incluidos; luego 0,09 $/GB sin caché, 0,03 $/GB desde caché | Incluidas | §2.5 |
| **Cloudflare R2** Standard | **0,0185 $/GB-mes desde el 1/1/2027** (hoy 0,015); 10 GB gratis | **Gratis** | Clase A 4,50 $/M; clase B 0,36 $/M | https://developers.cloudflare.com/r2/pricing/ (modificada 15/12/2026) · cambio: https://developers.cloudflare.com/changelog/post/2026-12-08-r2-pricing-update/ |
| R2 Infrequent Access | 0,01 $/GB-mes, 30 días mínimo | Gratis + 0,01 $/GB al recuperar | A 9 $/M; B 0,90 $/M | Ídem |
| **Amazon S3** Frankfurt | 0,0245 $/GB-mes (primeros 50 TB), 0,0235 (450 TB), 0,0225 (> 500 TB) | 0,09 $/GB (10 TB), 0,085 (40 TB), 0,07 (100 TB), 0,05 (> 150 TB); 100 GB/mes gratis; **a CloudFront, 0** | PUT 0,0054 $/1.000; GET 0,00043 $/1.000 | API `AmazonS3/current/eu-central-1` (14/12/2026), `AWSDataTransfer` (16/12/2026); https://aws.amazon.com/s3/pricing/ |
| S3 Glacier Deep Archive | 0,0018 $/GB-mes (180 días mínimo); recuperar 0,005–0,024 $/GB y horas de espera | — | PUT 0,06 $/1.000 | API `AmazonS3GlacierDeepArchive` (10/12/2026) |
| **CloudFront** pago por uso, Europa | — | 1 TB/mes gratis; 0,085 $/GB (9 TB), 0,080 (40 TB), 0,060 (100 TB), 0,040 (350 TB), 0,030 (524 TB), 0,025 (4 PB) | HTTPS 0,012 $/10.000 (10 M gratis) | https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/ · API `AmazonCloudFront` (19/10/2026) |
| CloudFront tarifa plana (por distribución, sin cargos por exceso) | Créditos S3: 50 GB (Pro), 1 TB (Business), 5 TB (Premium) | Pro 15 $/mes y Business 200 $/mes: 50 TB; Premium 1.000 $/mes: 50 TB (ampliable: 2.250 $ = 125 TB) | 10 M / 125 M / 500 M peticiones | https://aws.amazon.com/cloudfront/pricing/ · API `CloudFrontPlans` (11/09/2026) |
| Cloudflare CDN (planes) | — | Free 0 $, Pro 20–25 $/mes, Business 200–250 $/mes; **la página no publica cargo por GB** (gratis por GB: **NO VERIFICADO**). Las condiciones piden servicios de pago (R2, Images, Stream) para servir «archivos grandes» fuera de Enterprise | — | https://www.cloudflare.com/plans/network-cdn/ · https://www.cloudflare.com/service-specific-terms-application-services/ |
| Backblaze B2 (comparación) | 6,95 $/TB-mes | Gratis hasta 3 × lo almacenado, luego 0,01 $/GB; región UE **NO VERIFICADO** | Gratis salvo clase D | https://www.backblaze.com/cloud-storage/pricing |
| Bunny (comparación) | Storage 0,01 $/GB (una región) | CDN Europa 0,01 $/GB; red Volume 0,005 $/GB (≤ 500 TB) | — | https://bunny.net/pricing/ · https://bunny.net/pricing/storage/ |

Datos técnicos que cambian el diseño:
- **R2**: URLs prefirmadas para GET/PUT, de 1 s a 7 días, **solo** en el dominio `<cuenta>.r2.cloudflarestorage.com`
  (no con dominio propio); jurisdicción `eu` garantizada (`<cuenta>.eu.r2.cloudflarestorage.com`); objetos hasta
  5 TiB, multipart de hasta 10.000 partes de 5 MiB–5 GiB; 1 escritura por segundo a la misma clave
  (https://developers.cloudflare.com/r2/api/s3/presigned-urls/, https://developers.cloudflare.com/r2/reference/data-location/,
  https://developers.cloudflare.com/r2/platform/limits/). Suma SHA-256 en la subida: **NO VERIFICADO**.
- **Smart CDN de Supabase**: cada token firmado es otra entrada de caché (§2.5). Si cada invitado recibe su propia
  URL firmada, la caché no ayuda: la salida se cobra como «sin caché» (0,09 $/GB). Para aprovecharla hay que
  repartir **la misma** URL firmada a todos los invitados de un Share (válida hasta que caduque el Share).
- Precio de Cloudflare Workers (para validar un token propio delante de R2 con dominio propio): **NO VERIFICADO**,
  no se consultó. No hace falta para empezar: con salida gratis, las URLs prefirmadas directas a R2 bastan.

### 3.2 Coste por etapa

Supuestos de §1.3 (45 GB de salida y 56 GB almacenados por profesional al mes, galerías vivas 6 meses, sin RAW).
«Arranque» = 10 profesionales. Las lecturas de R2 se cuentan como clase B sin CDN delante (≈ 550 objetos por
visita); las escrituras, ≈ 2.600 objetos por evento.

| Concepto | Arranque (10) | Etapa 1 (100) | Etapa 2 (2.000) | Etapa 3 (30.000) |
|---|---|---|---|---|
| Salida | 0,45 TB | 4,5 TB | 90 TB | 1,35 PB |
| Almacenado | 0,56 TB | 5,6 TB | 112 TB | 1,7 PB |
| **A · Todo en Supabase Storage** (salida: 80 % desde caché ↔ 0 % desde caché) | ≈ 10 $ almacén + 0–20 $ salida | ≈ 117 $ + 160–380 $ | ≈ 2.390 $ + 3.780–8.080 $ | ≈ 36.200 $ + 56.700–121.500 $ |
| **B · Cloudflare R2** (prefirmadas directas, salida 0) | ≈ 10 $ almacén + < 1 $ operaciones | ≈ 104 $ + ≈ 17 $ | ≈ 2.070 $ + ≈ 330 $ | ≈ 31.450 $ + ≈ 5.000 $ |
| **C · S3 Frankfurt + CloudFront** pago por uso | ≈ 14 $ + 0 $ (1 TB gratis) | ≈ 137 $ + ≈ 340 $ | ≈ 2.680 $ + ≈ 7.160 $ | ≈ 38.800 $ + ≈ 59.700 $ |
| C′ · S3 + CloudFront tarifa plana | ≈ 14 $ + 15 $ | ≈ 137 $ + 15 $ | ≈ 2.680 $ + 2.250 $ (Premium 125 TB) | Fuera de las tarifas publicadas (≤ 600 TB) |
| **Plano de control (Supabase)** | 25 $ (Micro con créditos) | ≈ 30 $ (Pro + Small − créditos) + 100 $ PITR | ≈ 25 + 110 (Large) + 110 (réplica) + 100 (PITR) + ≈ 20 (Realtime) ≈ 365 $ | ≈ 599 (Team) + 960 (4XL) + 2 × 960 (réplicas) + 100 + ≈ 200 (Realtime y funciones) ≈ 3.800 $ |
| **Total con B (recomendado)** | **≈ 35 $/mes** | **≈ 250 $/mes** | **≈ 2.800 $/mes** | **≈ 40.000 $/mes** |
| Total con A | ≈ 35–55 $/mes | ≈ 410–630 $/mes | ≈ 6.500–10.800 $/mes | ≈ 97.000–161.000 $/mes |
| Por profesional y mes (B / A) | 3,5 $ / 3,5–5,5 $ | 2,5 $ / 4,1–6,3 $ | 1,4 $ / 3,3–5,4 $ | 1,3 $ / 3,2–5,4 $ |

Cuentas, para revisarlas: almacén A = (GB − 100) × 0,0213; salida A = (sin caché − 250) × 0,09 + (caché − 250) × 0,03;
almacén B = GB × 0,0185; operaciones B = lecturas × 0,36 $/M + escrituras × 4,50 $/M (etapa 2: 660 M lecturas y
21 M escrituras); C pago por uso con los tramos de §3.1 y las peticiones HTTPS a 0,012 $/10.000. Etapa 3 de control:
MAU ≈ 60.000 (profesionales + colaboradores; los invitados no cuentan, ID-09) dentro de los 100.000 incluidos.

Lecturas:
1. **Con R2, el coste es casi todo almacenamiento**; con Supabase Storage o S3, la salida es mayor que el
   almacenamiento. B cuesta entre la mitad y un tercio de A en cuanto hay más de ~10 profesionales.
2. **La retención es la segunda palanca**: con galerías vivas 2 meses en vez de 6, el almacenado baja a un tercio
   (≈ 19 GB por profesional). Llevar a R2 Infrequent Access lo que lleva 60 días sin visitas lo baja otro 45 %.
3. **RAW**: archivar 250 GB por sesión en R2 cuesta ≈ 4,60 $/mes y en Glacier Deep Archive ≈ 0,45 $/mes (con 180
   días mínimos y horas para recuperar). Un fotógrafo con 4 eventos de 2.000 fotos al mes acumula 2,4 TB al año:
   ≈ 44 $/mes más cada año en R2. Por eso ES-02.
4. El plano de control (Supabase) es **< 10 %** del total en todas las etapas.
5. Cifras de uso estimadas (§1.3): la etapa 1 sirve para medirlas y rehacer esta tabla.

## 4. Dónde se rompe primero cada etapa y qué se cambia entonces

### 4.1 Etapa 1 (0–100): se rompe el bolsillo antes que el servidor

| Qué se rompe primero | Cuándo | Qué se cambia |
|---|---|---|
| **Salida de las galerías** si están en Supabase Storage: 500 GB incluidos ≈ 10 profesionales. Peor: con el tope de gasto activado, al pasar la cuota **se bloquea la salida hasta el siguiente ciclo** (§2.1): galerías caídas a mitad de mes | Con ~10 profesionales | Galerías y entregas en R2 desde el primer día (ES-01); el tope de gasto se queda activado para lo de Supabase (ES-08) |
| **Correo de Auth** integrado: 2 por hora | Con la primera invitación | SMTP propio (ya aprobado: ID-12 / D-33) |
| **Límite de Auth por IP**: registro y enlace mágico 30/5 min, `/token` 150/5 min | Una oficina de 30+ personas detrás de una IP entrando a la vez | El escritorio inicia sesión una vez y renueva (no repite el acceso cada día); comprobar en I1 si esos límites se suben en el panel (**NO VERIFICADO**); L1 lo prueba |
| **Ver qué pasó**: registros de 7 días en Pro | Primera incidencia de un cliente | Métricas al Grafana propio desde el día 1; registros estructurados por `organizacion_id` |
| **Perder trabajo de equipo**: copias diarias sin PITR | En cuanto la PDM guarde versiones de clientes | PITR (100 $/mes) antes de abrir el trabajo en equipo (ES-12) |
| Plano de control | No se rompe: ≈ 1 rps de media | Micro o Small; nada que hacer |

### 4.2 Etapa 2 (100–2.000): crecen las tablas y las conexiones

| Qué se rompe primero | Cuándo | Qué se cambia |
|---|---|---|
| **Conexiones Realtime pico** > 500 incluidas | ≈ 400 a la vez | Se paga (10 $/1.000, barato); comprobar que cada cliente abre **una** conexión con varios canales, no una por Workspace |
| **Tablas que solo crecen** (`actividad`, `versiones`, `ubicaciones`) y **hinchazón de `reservas`** por los latidos | Millones de filas; 7 escrituras/s sobre la misma tabla | Latido por dispositivo (R-06), particionar `actividad` por mes (R-03), índices parciales (R-07), revisar *autovacuum* de `reservas` |
| **Memoria de Postgres** (índices que no caben, consultas de RLS más lentas) | Acierto de caché < 99 % en las métricas | Subir de compute (Medium → Large). No hace falta antes |
| **Lecturas** (listados de Library y Workspaces, galerías) | CPU > 60 % por lecturas | Réplica de lectura: sirve los GET de PostgREST (listados por RLS, 16 modelo §7); las escrituras siguen por las funciones. Las reglas en SQL lo permiten sin cambiar código |
| **Coste de salida** si se eligió A | Cada mes | Mover a R2 (con la regla 2 es cambiar dónde se firma, no el cliente) |
| **Trabajos en segundo plano** (copias a Drive de la organización, limpieza de objetos sin confirmar, caducidades, verificaciones de hash) | Cuando dejan de caber en el minuto del cron | Colas (`pgmq`) consumidas por funciones con `pg_cron`; cada trabajo, idempotente y < 400 s (§2.6) |

### 4.3 Etapa 3 (miles a la vez): un solo proyecto deja de bastar

| Qué se rompe primero | Cuándo | Qué se cambia |
|---|---|---|
| **Realtime: 10.000 conexiones** por proyecto (límite duro en Pro y Team) y 2.500 mensajes/s | ≈ 7.000–8.000 clientes abiertos a la vez | Enterprise, o repartir organizaciones en **celdas** (proyectos de datos), cada una con su Realtime. Como Realtime solo avisa (regla 5), un cliente sin aviso sigue funcionando con el respaldo de 5 min |
| **Vecinos ruidosos**: una empresa grande con muchas escrituras afecta a las demás | Cuando una organización supera, p. ej., el 20 % de la carga | Esa organización a su **celda** propia (proyecto de Supabase dedicado o su servidor, D-45): mismas migraciones; el directorio central (`organizaciones.config.servidor_datos`) dice dónde vive. Posible gracias a la regla 1 (ES-06) |
| **Una sola región** | Clientes fuera de Europa (Hispanoamérica) | Celda en otra región para esas organizaciones; la identidad y las licencias siguen centrales (ID-18 ya lo contempla para el servidor de la empresa) |
| **El proyecto central** (IDENTITY, LICENSING, directorio) | Muy tarde: 60.000 MAU caben en los 100.000 incluidos; ≈ 5 rps de renovaciones | Más compute; nada estructural |
| **Almacenamiento** (1,7 PB) | Coste mensual | Retención y R2 Infrequent Access para lo frío (ES-09); cuotas por organización (R-09) |
| **Soporte**: SLA solo en Enterprise | Cuando las empresas lo pidan por contrato | Enterprise para las celdas de esas empresas, o su servidor propio |

Lo que **no** se rompe en ninguna etapa: el *pooler* (las funciones hablan por PostgREST o el puerto 6543), el
tamaño de archivo (500 GB en Supabase, 5 TiB en R2) y el cálculo pesado (está en el escritorio, D-09).

## 5. Revisión de lo ya diseñado contra las siete reglas

Reglas: (1) `organizacion_id` e ids estables en todo; (2) el servidor nunca mueve los bytes, solo firma enlaces;
(3) funciones sin estado y reglas en SQL; (4) operaciones idempotentes y cola de sincronización; (5) los avisos en
vivo solo avisan; (6) cuotas y límites por organización desde el primer día; (7) prueba de carga y monitorización
antes de abrir la nube. No edito esos documentos: son de sus sesiones. Cada fila dice a quién le toca.

### 5.1 Lo que ya cumple (no hay que tocarlo)

- **Regla 2:** las subidas de la PDM van a una URL firmada de la zona de espera y la lectura es `archivo_leer` → URL
  firmada de 5 min (16 API §5); las vistas de invitados, URL firmada corta (STORAGE §2.4); la foto de perfil,
  `foto_subir` → URL firmada (15 API §3).
- **Regla 3:** reglas que no pueden fallar en funciones SQL (`colaboracion.*`, `identidad.activa`,
  `dispositivo_valido`), índice único `reservas_una_viva`, fencing con `generacion` (16 modelo §5–6); servicio en
  TypeScript/Deno sin estado (D-44).
- **Regla 4:** `peticion_id` en todo lo que cambia (16 API §1), check-in en dos pasos y reintento idempotente (16
  PDM §3.3), `operaciones_checkin.id` = `peticion_id`, cola local en `colab.db` (16 PDM §7), `SyncManager` con
  reintentos (S4), `contrataciones_ref_idx` único por `(origen, ref_proveedor)` (003).
- **Regla 5:** «Realtime/SSE como aviso para refrescar; nunca autorizan ni sustituyen al estado real» (16 decisiones,
  CO-16) y canal `ws:<id>` «solo hay novedades» (16 API §6).
- **Regla 1, en parte:** UUID para todo (`gen_random_uuid()`), `file_ref` que no cambia al mover (D-02), versión =
  SHA-256 (D-15), ids opacos en `collab`.

### 5.2 Lo que incumple alguna regla y cómo arreglarlo

| # | Documento · sitio | Regla | Qué pasa | Arreglo propuesto | A quién |
|---|---|---|---|---|---|
| R-01 | `16_COLLABORATION_DATA_MODEL.md` §4: `archivos`, `versiones`, `ubicaciones`, `reservas`, `operaciones_checkin`, `concesiones`, `workspace_ambitos`, `almacenamientos`, `workspace_miembros`, `avisos_leidos` | 1 | No llevan `organizacion_id`: para saber de quién es una fila hay que unir con `workspaces`. Repartir una organización a su propio proyecto o servidor (D-45) o particionar exige esa columna en cada tabla | `organizacion_id uuid not null` en todas, primera columna de las claves e índices principales, comprobada por las funciones SQL (que ya conocen el Workspace) | COLLABORATION |
| R-02 | Ídem, `workspaces.organizacion_id` nulo para el Workspace personal (`check ((organizacion_id is null) <> (dueno_id is null))`) | 1 | Una persona que trabaja sola no tiene clave de reparto; sus filas no se pueden mover con un `where organizacion_id = …` | **Organización personal** implícita (una por cuenta, creada al primer Workspace, `tipo = 'personal'`, la persona como única propietaria); el Workspace personal pasa a ser uno de esa organización y la regla CO-20/D-47 se mira por `tipo` (ES-04) | COLLABORATION (con IDENTITY: se crea al activar la cuenta o en el primer uso) |
| R-03 | Ídem, `actividad.seq bigserial` global y `avisos_leidos.hasta_seq`; `PHOOTFLOW_COLLABORATION_ARCHITECTURE.md` §7.4 `activity (seq, …)` | 1 | Un contador global no se puede llevar a otro proyecto sin chocar con el de allí; los cursores de los clientes dejarían de valer al mover una organización | Cursor por organización: `(organizacion_id, seq)` con una secuencia por organización (fila en `org_contadores` con `update … returning`), o cursor = `(cuando, id uuid)`. Particionar `actividad` por mes (crece sin parar: 2 años de retención, D-21) | COLLABORATION |
| R-04 | `16_PDM_FILE_CONTROL_SPECIFICATION.md` §3.3 paso 2: «mueve el objeto de espera a su sitio» | 2 | Mover en un almacén de objetos es copiar y borrar (el servicio de Storage lee y vuelve a escribir los bytes): con originales de 50–500 MB, cada confirmación duplica tráfico y tiempo dentro del proveedor | Clave **definitiva desde la subida**, direccionada por contenido: `org/<organizacion_id>/obj/<sha256>`. La «zona de espera» es un **estado** de `ubicaciones` (`espera` → `ok`), no otra carpeta. Los objetos sin confirmar los borra una tarea programada (cola, regla 4). Bonus: dos versiones iguales no ocupan dos veces | COLLABORATION |
| R-05 | Ídem §3.3: «objeto en espera con ese hash y tamaño (`integridad`)» | 2 | Comprobar el SHA-256 en el servidor obliga a **leer** el objeto entero dentro de la función (límites de memoria y tiempo de §2.6) | Que lo compruebe el almacén al recibirlo (suma SHA-256 en la subida si el proveedor la admite: §2.5) o, si no, una tarea en segundo plano por la cola que marca `validacion = ok/fallo`; la confirmación comprueba tamaño y existencia (metadatos) y deja `validacion = pendiente`. El cliente que descarga también verifica el hash (ya lo hace el registro) | COLLABORATION + STORAGE |
| R-06 | Ídem §3.2 y §4: latido **por reserva** cada 60 s | 6 (y coste) | Una persona con 5 archivos reservados hace 5 llamadas por minuto y 5 escrituras en `reservas`; con 5.000 a la vez, 80–250 escrituras/s sobre la tabla más caliente (hinchazón y vacuum) | **Latido por dispositivo**: una llamada renueva todas las reservas activas de ese dispositivo (`update … where dispositivo_id = $1 and estado = 'activa'`), con un retraso aleatorio de ±10 s. Mismo lease y retención (no cambia D-46) (ES-03) | COLLABORATION |
| R-07 | `16_COLLABORATION_DATA_MODEL.md` §5 `vencer_reservas()` cada minuto | 3 | Bien como regla en SQL, pero sin índice recorre la tabla entera cada minuto | Índice parcial `(caduca) where estado in ('activa','retenida')`; procesar por lotes con `for update skip locked` | COLLABORATION |
| R-08 | `16_COLLABORATION_API_CONTRACTS.md` §5 `archivos {workspace_id, ambito_id?, desde?}`, `archivo_versiones`, `mis_reservas`, `en_uso`, `invitaciones` | 6 | Sin tamaño máximo de página (solo `actividad` tiene `limite≤200`): un Workspace de 10.000 archivos devuelve todo de una vez | `limite ≤ 1.000` y cursor en **todas** las listas; `desde` = cursor del §R-03 | COLLABORATION |
| R-09 | Ídem §1 (429 `demasiadas`), §5 (`demasiado_grande`) y 16 decisiones («pendiente: cuotas y precio») | 6 | Hay códigos de error pero ninguna tabla de cuotas ni contadores de uso por organización | Tabla `org_cuotas` (límites por organización: bytes almacenados, objetos, tamaño máximo por archivo, salida al mes, miembros, Workspaces, invitaciones al día, peticiones por minuto) y `org_uso` (contadores que mueven las mismas funciones SQL en la misma transacción, y la salida diaria por los informes del almacén). Rechazo `cuota` (HTTP 429/413) con qué límite y cuánto queda. Los valores vienen de los derechos del catálogo (D-12, `storage.*`) (ES-05) | COLLABORATION + LICENSING |
| R-10 | `16_COLLABORATION_API_CONTRACTS.md` §6 «Tiempo real: canal Realtime `ws:<id>`» | 5 (cumple) y escala | Cumple la regla, pero no dice cómo se emite. Con *Postgres Changes*, cada cambio se comprueba contra la RLS de cada suscriptor (límite de §2.3) | Emitir con **Broadcast desde la base** (función que publica «hay novedades en ws:X, seq N» tras el commit) en **canales privados** con autorización por RLS; sin datos en el mensaje (solo el cursor). Los invitados no usan Realtime (consultan al abrir) (ES-10) | COLLABORATION |
| R-11 | `15_IDENTITY_API_CONTRACTS.md` §1 «Límites… en una tabla de contadores o **en memoria por instancia** (a decidir en I2)» | 3 | En memoria por instancia no limita nada con varias instancias (cada una cuenta lo suyo) y se pierde al reiniciar | Contadores en Postgres (ventana fija por minuto, `insert … on conflict do update` dentro de la misma llamada SQL) o los límites propios de Supabase Auth donde existan; nunca en memoria | IDENTITY |
| R-12 | `15_IDENTITY_DATA_MODEL.md` §2 `dispositivos.ultimo_uso` | 3 (coste) | Si se actualiza en cada petición (latido incluido), es otra escritura por llamada | Actualizar como mucho cada 5 min (`where ultimo_uso < now() - interval '5 min'`) | IDENTITY |
| R-13 | `15_IDENTITY_API_CONTRACTS.md` §3 `registrar_dispositivo` | 4 | Un reintento tras un corte podría crear dos dispositivos | `peticion_id` o *upsert* por `sesion_id` (ya único: `dispositivos_sesion_idx`) devolviendo el existente | IDENTITY |
| R-14 | `PHOOTFLOW_COLLABORATION_ARCHITECTURE.md` §7.4 (`space.owner_scope`, `share`, `share_item`, `comment`, `review_request`, `approval`, `notification`…) y `PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md` §2.4 | 1 | En Cloud estas tablas no llevan `organizacion_id`; el bucket propuesto es `renditions/<owner>/<share>/<item>/<rendition>.jpg` | En Cloud, `organizacion_id` en todas (la organización personal de R-02 para quien trabaja solo). Local (`colab.db`) puede seguir igual. Clave de objeto `org/<organizacion_id>/rend/<version_id>/<perfil>.jpg`: estable, deduplicada y buena clave de caché del CDN | COLLABORATION + STORAGE |
| R-15 | `PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md` §2.4 «todas sus lecturas pasan por esa función» (invitados) | 2 | Correcto si la función solo da la lista y firma; no lo dice, y un portal que pidiera los bytes a la función los movería | Escribirlo: la función `compartir` devuelve metadatos y URLs firmadas por lotes (páginas de 100); los bytes, del CDN | COLLABORATION |
| R-16 | Ídem, `rendition.guest_id`, `protection_profile.dynamic_mark` (marca con el nombre del invitado) | 6 (coste) | Una vista por invitado multiplica el almacenamiento por 150 y anula la caché del CDN (cada invitado, otra URL) | Marca por invitado solo en el perfil «máximo» y con aviso de coste; por defecto, una vista por versión y perfil compartida por todos los invitados del Share | CONTENT PROTECTION |
| R-17 | `plan_almacenamiento_S4.md` §1: la sesión de Events = «project» con id = **huella de la carpeta** | 1 | La huella de una ruta cambia al mover o renombrar la carpeta: no es un id estable para una regla, una cuota ni un objeto de la nube | UUID guardado en la propia sesión (`.phootflow/` o el `.phootflow` de `session_file`) y la huella solo como alias, como `legacy_ids` en el registro | STORAGE (con Events) |
| R-18 | Ídem §12: la caducidad de los enlaces la cumple PhootFlow «al arrancar y cada hora» | 3 | Con Drive no hay otra (está declarado y vale); en Cloud no puede depender de que un PC esté encendido | En Cloud, caducidad en el servidor: `share.expires` comprobado en cada llamada de `compartir` y URLs firmadas más cortas que lo que queda | COLLABORATION (Cloud) |
| R-19 | Ídem §6 (b): coste de Supabase «de memoria y por confirmar» (≈ 0,02 $/GB-mes, salida ≈ 0,09 $/GB, Pro 25 $ con 100 GB) | — | Cifras sin comprobar | Sustituir por las de §3 de este documento | STORAGE |
| R-20 | `docs/modelo_comercial.md` §7.2: «el servidor rechaza asignar si `vivas ≥ cantidad`» | 3 | Comprobar y luego insertar desde la función deja pasar dos asignaciones a la vez por encima de `cantidad` | Función SQL `asiento_asignar` que bloquea la contratación (`select … for update`) y cuenta e inserta en la misma transacción | LICENSING |
| R-21 | Ídem §7.6: «el almacenamiento de la empresa es su propia nube, no una cuota de PhootFlow» | 6 | Choca con «Almacenamiento de PhootFlow» opcional de 16 §4.4 y con las galerías en Cloud: si PhootFlow guarda bytes, hace falta cuota | Cuotas de almacenamiento y salida por organización (R-09) con derechos `storage.*` (D-12); el almacenamiento propio de la empresa (su Drive, su S3, su servidor) sin cuota | LICENSING + COLLABORATION |
| R-22 | Ídem §4 (Stripe): el webhook «cambia `cantidad` y estado» | 4 | Stripe reenvía eventos y puede entregarlos desordenados | Tabla `stripe_eventos (id primary key)` (el `evt_…` de Stripe) para no aplicar dos veces, y aplicar por `created`/versión de la suscripción, no por orden de llegada | LICENSING |
| R-23 | `servidor_licencias/functions/licencias/index.ts`: alta de equipo | 3 | Lee los equipos, compara con `max_equipos` e inserta, en llamadas separadas: dos PCs nuevos a la vez pueden pasar el límite (el `unique (licencia_id, huella)` solo evita repetir el mismo) | Función SQL `licencia_equipo(licencia, huella, nombre, version)` que bloquea la licencia y cuenta e inserta en una transacción; la función de Deno la llama por `rpc` | LICENSING |
| R-24 | Ídem, sin límite de peticiones | 6 | Cualquiera puede probar claves sin freno (404 `clave_no_valida` dice si existe) | Límite por IP (HMAC, como ID-13) en una tabla de contadores (R-11) | LICENSING |
| R-25 | Ídem, la clave de firma se crea en la primera petición y vive en `ajustes` | 1 (al repartir) | Si un día una organización grande va a su propio proyecto, no debe llevarse ni regenerar la clave | Dejar escrito: **LICENSING e IDENTITY viven solo en el proyecto central** (plano de control); los proyectos o servidores de datos nunca tienen `ajustes` ni firman licencias (ES-06). No tocar `ajustes` | LICENSING |
| R-26 | `servidor_licencias/migraciones/001` y `003` | 1 | `licencias`, `equipos`, `contrataciones`, `historial` sin organización | Ya previsto en `modelo_comercial.md` §7.2 (`licencias.organizacion_id`); como LICENSING queda en el proyecto central (R-25), no necesita repartirse. Sin cambios | — |

Ninguno de los documentos revisados tiene todavía la regla 7 (prueba de carga y monitorización antes de abrir):
la cubre §6 de este documento y debería entrar como criterio de salida en `16_COLLABORATION_IMPLEMENTATION_PLAN.md`
y en el plan de IDENTITY (I8).

## 6. Plan de la prueba de carga y qué monitorizar

### 6.1 Herramienta y entorno

- **k6** (Grafana, código abierto, guiones en JavaScript/TypeScript como el servicio de D-44): HTTP, WebSocket para
  Realtime, rampas, umbrales que hacen fallar la prueba y salida a Prometheus/Grafana. Se ejecuta desde una o dos
  máquinas propias o un servidor alquilado por horas; k6 Cloud no hace falta.
- Un **cliente sintético en Python** (reutiliza `collab/` y `storage/`) para lo que k6 no imita bien: la cola local,
  cortes de red a mitad de un check-in y la reconciliación tras perder avisos. Decenas de instancias, no miles.
- **Proyecto de Supabase de ensayo aparte**, con el mismo tamaño de compute que tendrá producción y las mismas
  migraciones. Nunca contra producción ni contra el proyecto de licencias de hoy (tabla `ajustes`). Usuarios
  sintéticos creados con la API de administración en el ensayo y borrados al acabar. Datos sembrados: 200
  organizaciones, 1.000 cuentas, 50.000 archivos, 2 M filas de actividad, 100 galerías de 2.000 vistas sintéticas
  (imágenes generadas, nunca fotos reales).

### 6.2 Escenarios

| # | Escenario | Carga | Qué demuestra |
|---|---|---|---|
| L1 | **Mañana** | 1.000 usuarios inician sesión en 10 min (rampa), registran dispositivo, piden licencia, listan 2 Workspaces | Auth, límites por IP (todos desde 1–2 IP: simula una oficina con NAT), arranque en frío de funciones |
| L2 | **Jornada** | 1.000 a la vez durante 60 min: latido, listados incrementales, una reserva y un check-in cada 10 min por usuario, Realtime conectado; access token de 5 min para estresar la renovación | Plano de control estable, hinchazón de `reservas`, Realtime |
| L3 | **Contención PDM** | 50 usuarios piden el mismo archivo a la vez, ×100 archivos; cortes de red a mitad del check-in | Exactamente una reserva viva, fencing, idempotencia (pruebas 1–4 de 16 PDM §10 bajo carga) |
| L4 | **Galería viral** | 2.000 invitados abren la misma galería en 5 min y miran 150 vistas cada uno | Función `compartir` con URLs firmadas por lotes, acierto de caché del CDN, salida medida |
| L5 | **Subida masiva** | 50 usuarios suben 2.000 vistas cada uno a la vez, con cortes | Subida reanudable directa, firmas por lotes, cuotas |
| L6 | **Fallos** | Reinicio de Postgres, Realtime caído 5 min, una función que devuelve 500 el 5 % de las veces | Los clientes siguen trabajando en local; al volver, reconcilian por la base (regla 5) sin perder nada |
| L7 | **Abuso** | Una organización supera sus cuotas y su límite por minuto | 429 para ella; las demás no notan nada (regla 6) |

### 6.3 Criterios de aceptación (para abrir la nube)

| Medida | Umbral |
|---|---|
| Latencia de las funciones (p95 / p99), sin contar ida y vuelta de red | Latido ≤ 200 / 500 ms; resto ≤ 300 ms / 1 s |
| Errores 5xx | < 0,1 % (409 y 429 esperados aparte) |
| Reservas dobles, check-ins perdidos o versiones a medias | **0** |
| CPU de Postgres en L2 | < 60 % sostenido; conexiones < 70 % del máximo del tamaño elegido |
| Avisos Realtime | p95 de entrega ≤ 2 s; con avisos perdidos, el cliente se pone al día por la base en ≤ 1 ciclo de respaldo (5 min) |
| CDN en L4 | Acierto de caché ≥ 90 % y salida del origen ≤ 10 % de la entregada |
| Coste | El de la prueba medido en la factura y extrapolado a la etapa 2 dentro de ±30 % de §3 |

### 6.4 Qué monitorizar (desde el primer día de la nube)

- **Postgres**: el *endpoint* de métricas de Supabase (formato Prometheus) en Grafana (Grafana Cloud gratuito o
  uno propio); `pg_stat_statements` (las 20 consultas más caras cada semana); conexiones directas y del *pooler*;
  hinchazón y *autovacuum* de `reservas` y `actividad`; tamaño de disco y de WAL; réplicas: retraso.
- **Funciones**: invocaciones, duración p95, errores por acción y por organización (registros estructurados con
  `organizacion_id` y `accion`, nunca tokens ni datos personales).
- **Realtime**: conexiones a la vez y mensajes por segundo frente al límite del plan (§2.3).
- **Almacén y CDN**: salida diaria por organización (contadores propios de R-09 + informes del proveedor), acierto
  de caché, objetos en espera sin confirmar, almacenado por organización.
- **Negocio**: reservas vivas y retenidas, check-ins por hora, conflictos, colas (profundidad y edad del mensaje
  más viejo), cola de sincronización de los clientes (lo informan en el latido).
- **Alertas** (correo y, si se quiere, al móvil): errores > 1 % 5 min, p95 > 1 s, CPU > 80 % 10 min, una
  organización al 80 % de su cuota, gasto del mes > presupuesto, copia de seguridad o PITR fallidos, cola con
  mensajes de más de 15 min.

## 7. Decisiones para David

Ninguna toca Supabase hoy: son para cuando se construya la nube. Prefijo **ES-** para el registro.

| # | Pregunta | Opciones | Recomendación |
|---|---|---|---|
| **ES-01** | ¿Dónde viven las vistas, galerías y entregas de la nube? | (a) Supabase Storage; (b) Cloudflare R2 con jurisdicción `eu` y URLs prefirmadas directas; (c) S3 + CloudFront | **(b)**: salida gratis; de la etapa 1 en adelante cuesta un tercio o la mitad (§3.2). Supabase Storage solo para lo pequeño de las cuentas (fotos de perfil). El almacén va detrás de la interfaz de CO-10, así que la empresa puede usar su disco o MinIO (D-45) |
| **ES-02** | ¿Se guardan RAW y originales en PhootFlow Cloud? | (a) Sí, siempre; (b) no por defecto: en el equipo, en el Drive del usuario o, más adelante, en un «Archivo» de pago con cuota (R2 IA o Glacier Deep Archive); (c) nunca | **(b)**: 250 GB por sesión grande no caben en ningún precio por asiento; el archivo frío es un producto aparte |
| **ES-03** | Latido de las reservas | (a) Por reserva (como está escrito); (b) **por dispositivo**, renovando todas sus reservas | **(b)**. No cambia D-46 (15 min de lease, 60 s, 2 h): solo cuántas llamadas |
| **ES-04** | ¿Cómo se reparte el trabajo de quien trabaja solo? | (a) `organizacion_id` nulo; (b) **organización personal** implícita por cuenta y `organizacion_id not null` en todas las tablas de la nube | **(b)**: toda fila tiene dueño repartible (regla 1); D-47 se mira por el tipo de organización |
| **ES-05** | Cuotas por organización | Tabla de límites + contadores en las funciones SQL; valores desde los derechos `storage.*` del catálogo (D-12) | **Sí desde el primer día.** Punto de partida para medir (no precio): 100 GB almacenados y 150 GB de salida al mes por asiento con fotografía (≈ 1,85 $/mes de R2 por 100 GB), tamaño máximo de archivo 5 GB, 50 invitaciones al día, 600 peticiones/min por organización |
| **ES-06** | ¿Cómo se crece cuando un proyecto no basta? | (a) Un proyecto cada vez más grande; (b) **plano de control central** (IDENTITY, LICENSING, directorio de organizaciones) + **celdas de datos** (COLLABORATION y archivos) por organización | **(b)**, sin hacer nada hasta la etapa 3: hoy una sola celda = el mismo proyecto. Es el mismo diseño que el servidor de la empresa (D-45, ID-18) |
| **ES-07** | Región | eu-central-1 Frankfurt, eu-west-3 París, eu-west-1 Irlanda | **Frankfurt** para Supabase (la región general de Europa) y R2 con jurisdicción `eu`. Comprobar antes en qué región está el proyecto de licencias de hoy (sin tocarlo) |
| **ES-08** | Tope de gasto de Supabase | Activado / desactivado | **Activado** si se hace ES-01 (lo caro ya no es de Supabase y el tope protege lo demás), con alertas al 80 %. Si las galerías se quedaran en Supabase, **desactivado** y con alertas: el tope las cortaría a mitad de mes |
| **ES-09** | Retención de galerías (amplía D-21) | (a) Caducidad + 30 días; (b) además, lo que lleve 60 días sin visitas pasa a R2 Infrequent Access | **(b)**: baja el almacenado ≈ 45 % sin borrar nada antes de tiempo |
| **ES-10** | Avisos en vivo | (a) Postgres Changes; (b) **Broadcast desde la base en canales privados**, solo «hay novedades + cursor»; invitados sin Realtime | **(b)**: menos mensajes, sin datos en el aviso, cumple la regla 5 |
| **ES-11** | Trabajo en segundo plano de la nube | `pgmq` + `pg_cron` + funciones; lo que pase de 400 s o 2 s de CPU, nunca en la nube | **Sí.** Lo pesado sigue en el escritorio (D-09); si un día hace falta, un trabajador propio en contenedor con el mismo código |
| **ES-12** | Plan y protecciones de Supabase | Pro, Team, Enterprise; PITR | **Pro** en las etapas 1 y 2; **PITR** antes de abrir el trabajo en equipo; **Team** cuando haga falta más retención de registros o lo pidan empresas; **Enterprise** solo por más de 10.000 conexiones Realtime o por SLA |
| **ES-13** | Prueba de carga | Cuándo y dónde | **Antes de abrir la nube a nadie de fuera**, en un proyecto de ensayo aparte con k6 y los criterios de §6.3; el gasto de la prueba (compute de unas horas y datos sintéticos) se mide y se aprueba antes de lanzarla |
| **ES-14** | ¿Quién corrige R-01…R-26? | Cada sesión dueña en su documento | El coordinador reparte: COLLABORATION (R-01…R-10, R-14, R-15, R-18), IDENTITY (R-11…R-13), STORAGE (R-05, R-17, R-19), CONTENT PROTECTION (R-16), LICENSING (R-20…R-25) |
