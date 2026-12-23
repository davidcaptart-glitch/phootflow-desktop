# Registro de Specialized Workspaces: auditoría y correspondencia (15/12/2026)

Encargo: dar de alta 18 workspaces en el registro central sin crear otro sistema de licencias, sin duplicar motores
y sin dar por hecho lo que solo está planificado. Este documento es la auditoría previa y la correspondencia. El
código está en `workspaces/registry.py` (registro), `workspaces/engines.py` (motores que se pueden declarar) y
`workspaces/catalog.py` (los 17 que faltaban).

## 1. Qué había antes del cambio

| Pieza | Estado | Dónde |
|---|---|---|
| Registro | `Workspace` (id, nombre, icono, frase, derecho, producto, entornos, vista, palabras clave, extensión) + `register`, `get`, `all_workspaces`, `access` | `workspaces/registry.py` |
| Workspaces dados de alta | **1: TATTOO STUDIO** (`tattoo`), con vista y en desarrollo | `tattoo/workspace.py` |
| Derecho de workspace en el catálogo comercial | **Solo** `workspace.tattoo.access`; producto `WS-TATTOO` (`vendible = false`), opcional con PF-DES e incluido en PF-ALL | `derechos.py`, migración 003 |
| Estados del workspace | **No había**: todo lo registrado era abrible | — |
| Dependencias de motores | **No se declaraban** | — |
| Consumidores del registro | Shell (menú «Espacios», Ctrl+K, puerta en `switch`), Academy (etiquetas de tutoriales) | `app.py`, `academy/` |
| WORKSPACE CONTEXT ENGINE | **No existe** en el código ni en los documentos | — |

Problemas del registro para este encargo:

1. Los ids no admitían guion (`real-estate`, `interior-design`).
2. `register` exigía que el derecho ya estuviera en el catálogo comercial (`derechos.GRANTS`). Dar de alta 17
   workspaces así habría obligado a **crear 17 derechos comerciales**, que es lo que la regla 6 prohíbe.
3. Volver a registrar un id lo sustituía sin avisar (regla 10).
4. No había forma de distinguir registrado, disponible y funcional.

### 1 bis. Lo que cambió mientras se hacía este alta (mismo día, otras sesiones)

- DTF, CELEBRATION y NIGHTLIFE ya tienen paquete propio (`dtf/`, `celebration/`, `nightlife/`) y su módulo en
  `_BUILTIN`; DTF y CELEBRATION, además, una fila **no vendible** en el catálogo comercial (`WS-DTF`,
  `WS-CELEBRATION`, opcionales con PF-DES/PF-FSH y PF-PHO, incluidos en PF-ALL). Lo hicieron sus sesiones, no este
  alta. Sus entradas de `workspaces/catalog.py` quedan como base: el paquete las sustituye al cargarse (estado
  `development`) y hereda descripción, motores, flujos y esquema si no los declara.
- `derechos.catalog()` (catálogo vigente con la migración 004) apareció y desapareció durante el trabajo; el
  registro usa `derechos.catalog` si existe y, si no, `catalog_v1`.

## 2. Estados: registrado, funcional y disponible

| Concepto | Significado | Cómo se calcula |
|---|---|---|
| **Registrado** | Está en el catálogo de workspaces | Está en el registro |
| `status` | Fase declarada: `planned`, `development`, `beta` o `active` | Campo del registro |
| **Funcional** | Se puede abrir: hay código con vista | `status != planned` y tiene `view` |
| **Disponible** | Funcional **y** su derecho existe en el catálogo comercial, así que la licencia puede abrirlo | `grant ∈ derechos.GRANTS` |
| **Vendible** | Disponible y su producto está a la venta | `vendible` de su fila en el catálogo |
| **Con derecho** | Esta licencia lo puede abrir ahora | `access(ws, entitlements)` |

- Un workspace `planned` tiene un derecho **reservado** (`workspace.<id>.access`) que no está en el catálogo
  comercial, no tiene vista y todos sus flujos están `planned`. `access()` lo rechaza siempre con «todavía no existe».
- `all_workspaces()` sigue devolviendo solo los **funcionales**. Por eso el menú «Espacios», Ctrl+K y Academy no
  cambian: no aparecen 17 entradas con candado que no llevan a nada.
- `catalog()`, `state()`, `describe()` y `snapshot()` devuelven **todos** los registrados, con su estado. Es la
  API para el futuro WORKSPACE CONTEXT ENGINE: datos JSON, sin Qt y sin importar las vistas.
- Cuando un workspace pase a tener código, su sesión lo registra en su paquete (como `tattoo/workspace.py`) y quita
  su entrada de `workspaces/catalog.py`. Si las dos coinciden, el registro **sustituye** la planificada por la real
  (mismo id, código y derecho). Cualquier otro registro con un id, código o derecho repetido es un error.

## 3. Productos comerciales: no se asigna nada

Las reglas 6 y 8 piden no asignar licencias sin auditar License, Plan y FeatureGrants. Lo auditado
(`docs/modelo_comercial.md`, `derechos.py`) dice que un workspace se vende solo cuando es una fila del catálogo con
composición, compatibilidades y migración, y que no es vendible hasta que existe.

Por eso:

- `proposed_products` es una **propuesta** sin efecto: `access()` no la lee y no crea filas ni derechos.
- La oferta real (`offer`) sale siempre de `derechos.workspace_offer`, y hoy solo TATTOO tiene una.
- Dar de alta un workspace en el catálogo comercial (fila `WS-…`, composición, compatibles, migración y
  `derechos.ts`) lo decide David, uno a uno, cuando el workspace exista.

## 4. Correspondencia (18 workspaces)

Entornos: «PHOTOGRAPHY» no es un entorno. Se traduce a los entornos reales: EVENTS (sesiones por lotes),
STUDIO (revelado) y EDITS (retoque). FASHION es un entorno **de prendas**: exigirlo para coches o joyas obligaría a
contratar FASHION para usar un visor 3D que vive dentro de él. Por eso esos workspaces declaran el **motor**
`viewer_3d`, no el entorno. Que el motor deje de vivir solo en Fashion es el hito H5(e).

| # | id (código estable) | Código interno | Estado | Entornos exigidos (auditados) | Propuesta del encargo → ajuste | Motores que existen | Motores que faltan | Propuesta de productos (sin asignar) |
|---|---|---|---|---|---|---|---|---|
| 1 | `tattoo` | WS-TATTOO | **development** (ya registrado; se conserva) | graphics, vector | = | vector, dibujo, vectorizar, maquetación, biblioteca, documentos, exportar, producción | warp, visor 3D común | **Real:** PF-DES opcional, PF-ALL incluido |
| 2 | `signage` | WS-SIGNAGE | planned | graphics, vector | + flow opcional (maquetas, presentaciones) | maquetación, vector, vectorizar, producción (gran formato, CutContour), exportar, marca | warp, importar modelos 3D (plantillas de vehículo) | PF-DES, PF-CRV, PF-ALL |
| 3 | `brand` | WS-BRAND | planned | graphics, vector | + flow opcional | marca (repartida en 3 sitios), maquetación, vector, documentos, biblioteca, compartir | marca única (H5c) | PF-DES, PF-CRV, PF-ALL |
| 4 | `dtf` | WS-DTF | **development** (registrado; de la preparación a la exportación, sin comprobar con un RIP) | graphics, vector | fashion opcional («Enviar a DTF») | producción, exportar, ampliar con IA, máscaras, vectorizar, máscara de blanco, semitono, hoja DTF | — | PF-DES, PF-FSH, PF-ALL |
| 5 | `illustration` | WS-ILLUSTRATION | planned | vector | graphics y edits opcionales | vector, pincel vectorial, simetría, relleno, capas de pintura, vectorizar | — (motor completo; falta el flujo) | PF-DES, PF-ALL |
| 6 | `engraving` | WS-ENGRAVING | planned | vector | graphics opcional | vector, vectorizar, exportar (SVG/DXF), producción | perfiles de material láser | PF-DES, PF-ALL |
| 7 | `sports` | WS-SPORTS | planned | events | studio y graphics opcionales | flujo de fotos (pelota y recorte deportivo), IA de escena, personas, compartir | lectura de dorsales, venta de fotos | PF-PHO, PF-ALL |
| 8 | `product` | WS-PRODUCT | planned | studio, edits | graphics opcional | revelado, capas, bokeh, IA, maquetación | escena de producto e iluminación virtual | PF-PHO, PF-ALL |
| 9 | `real-estate` | WS-REAL-ESTATE | planned | studio, edits | events y flow opcionales | revelado, capas, enderezar, documentos, compartir | fusión HDR, amueblado virtual (escena de producto) | PF-PHO, PF-ALL |
| 10 | `food` | WS-FOOD | planned | studio, edits | graphics opcional | revelado, capas, IA, bokeh, maquetación | — | PF-PHO, PF-ALL |
| 11 | `celebration` | WS-CELEBRATION | planned | events, studio | edits y flow opcionales | flujo de fotos (tipos boda/comunión/cumple), personas, retrato, IA, álbumes, compartir | — | PF-PHO, PF-ALL |
| 12 | `nightlife` | WS-NIGHTLIFE | planned | events, studio | — | flujo de fotos (tipo «disco»), LUT, grano, IA | — | PF-PHO, PF-ALL |
| 13 | `portrait` | WS-PORTRAIT | development (fases 1–5, `portrait/`) | studio, edits | events y flow opcionales | revelado, retrato automático, IA, bokeh | — | PF-PHO, PF-ALL |
| 14 | `footwear` | WS-FOOTWEAR | planned | graphics, vector | FASHION → solo motores `viewer_3d` y `material`; fashion opcional | visor 3D (de prendas), materiales visuales, biblioteca, exportar | importar modelos 3D; el 3D actual sale de patrones de prenda | PF-FSH, PF-ALL |
| 15 | `accessory` | WS-ACCESSORY | planned | graphics, vector | igual que footwear | igual que footwear | importar modelos 3D | PF-FSH, PF-ALL |
| 16 | `automotive` | WS-AUTOMOTIVE | planned | studio, edits, graphics, vector | PHOTOGRAPHY → studio + edits; FASHION → motor `viewer_3d`; usa SIGNAGE (vinilos) | revelado, capas, maquetación, vector, exportar | importar modelos 3D, escena de producto, warp | PF-ALL (pide PF-PHO y PF-DES a la vez) |
| 17 | `interior-design` | WS-INTERIOR-DESIGN | planned | graphics, vector, flow | usa REAL ESTATE | maquetación, vector, documentos, biblioteca, AI Core (trabajos) | escena de producto, importar modelos 3D | PF-CRV, PF-ALL |
| 18 | `jewelry` | WS-JEWELRY | planned | graphics, vector, studio | FASHION → motores `viewer_3d` y `material`; PHOTOGRAPHY → studio | visor 3D, materiales visuales, revelado, maquetación, vector | importar modelos 3D, escena de producto (macro e iluminación) | PF-ALL (pide PF-PHO y PF-DES a la vez) |

Categorías (`registry.CATEGORIES`): tatuaje, diseño y producción, marca, ilustración, fotografía, moda y producto,
automoción, interiorismo y joyería.

## 5. Avisos

- **El encargo dice «junto con los 15 ya definidos»**, pero solo había 1 registrado (TATTOO) y la primera lista
  tenía 13. El total que se pide es 18, y eso es lo que queda.
- **CELEBRATION, NIGHTLIFE y PORTRAIT se solapan con lo que Events ya hace**: los tipos de sesión `boda`,
  `comunion`, `cumple`, `disco` y `retrato` (`session_setup.TYPES`, `styles.py`, reglas de `smartcrop`). Su perfil
  por defecto apunta a esos tipos (`tipo_sesion`). Construirlos como motores nuevos duplicaría Events.
- **SPORTS**, igual: se apoya en el recorte deportivo y la pelota de Events.
- Motores que el encargo da por existentes y **no existen**: Product Scene (& Lighting) Engine, Document Engine
  (como servicio; hoy es `flow_store`/`flow_model` dentro de Flow), Material Engine general (hoy
  `fashion_materials`, solo de prendas y visual), FASHION 3D Engine para objetos que no son prendas, y WORKSPACE
  CONTEXT ENGINE. Se declaran con su estado real (`exists`, `partial` o `missing`) en `workspaces/engines.py`.
- Hay sesiones escribiendo ahora las especificaciones de SIGNAGE, BRAND, DTF, ILLUSTRATION, SPORTS, PRODUCT y
  PORTRAIT. Sus entradas aquí son la base para que no se registren dos veces. Cada sesión actualiza la suya
  (estado, flujos, motores, `spec`) en `workspaces/catalog.py` o la pasa a su paquete al tener código.
