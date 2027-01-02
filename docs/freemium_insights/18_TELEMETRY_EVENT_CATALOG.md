# 18 · Catálogo de eventos de INSIGHTS (versión 1, propuesta)

Estado: **propuesta**. El catálogo es **lista blanca**: lo que no está aquí no se mide. Vivirá en
`assets/insights/catalogo.json` (lo leen el SDK de Python, el de TypeScript y la función `insights`). Cambiar o añadir
un evento = versión nueva del catálogo, con revisión de privacidad (§6).

## 1. Forma de un evento (en el SDK, antes de resumir)

```
insights.emit("accion.ejecutada", accion="studio.file.export", resultado="ok", ms=8420, via="menu")
```

| Campo | Tipo | Regla |
|---|---|---|
| id del evento | texto del catálogo | si no está en el catálogo: se descarta |
| `entorno` | uno de `events, studio, edits, graphics, vector, fashion, flow, library, academy, shell` | lo pone el SDK desde `Shell.current_env` |
| `workspace` | id del registro de workspaces o vacío | lo pone el SDK |
| `accion` | id de `actions/registry.py` (`^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$`) **que exista en el registro** | cualquier otro texto: se descarta el evento |
| `resultado` | `ok`, `error`, `cancelado`, `vacio` | — |
| `ms` | entero, se guarda en tramos (`<100, <500, <2s, <10s, <60s, <5min, ≥5min`) | nunca el valor exacto en el servidor |
| `via` | `atajo`, `menu`, `paleta`, `receta`, `boton`, `otro` | — |
| `tramo` | tamaños en tramos (`fotos: 1-50/51-500/501-2000/>2000`; `paginas`, `capas`, `megapixeles` igual) | nunca el número exacto |
| `formato` | extensión de una lista cerrada (`jpg, png, tif, pdf, svg, eps, dxf, mp4, gif, webp, avif, epub, pfvector…`) | nunca el nombre del archivo |
| `paso` | id de paso de un embudo del catálogo | — |

**Prohibido en cualquier campo** (el filtro del SDK lo comprueba y la función lo vuelve a comprobar):
- rutas o nombres de archivo y carpeta (todo lo que contenga `\`, `/` o `:` y no sea un id);
- texto escrito por el usuario (títulos, textos de Graphics/Vector, notas, comentarios, búsquedas de Ctrl+K, prompts,
  nombres de capas, de clientes, de personas, de proyectos, de marcas);
- correos, claves, tokens, huellas, ids de licencia, de cuenta o de equipo;
- contenido de imágenes, vectores, colores de un diseño, EXIF, coordenadas;
- cualquier texto libre de más de 40 caracteres o que no encaje en su tipo.

## 2. Categorías de permiso

| Categoría | Clave | Qué cubre |
|---|---|---|
| Uso del producto | `uso` | arranque, entornos, workspaces, herramientas y acciones, exportar, ACADEMY y LIBRARY abiertos, resultados ok/error **contados** |
| Diagnóstico técnico | `diagnostico` | el registro de errores (D-85, su propio flujo) y las métricas de rendimiento de §3.5 |
| Recorridos | `recorridos` | n-gramas de pasos significativos y embudos (§3.4) |
| Investigación | `investigacion` | «Me interesa», búsquedas que llevan a un workspace (id), encuestas de un clic, intento de entrar en lo que no existe (§3.6) |

Cada evento pertenece a **una** categoría. Sin el permiso de su categoría, el SDK lo descarta en el acto: no lo
guarda ni siquiera en local.

## 3. Eventos (v1)

### 3.1 Sesión y adopción (`uso`)

| Id | Campos | Para qué |
|---|---|---|
| `app.arranque` | `canal` (exe/source/dev), `version`, `so` (familia: `win10`/`win11`), `idioma` (2 letras), `ms` (tramo) | activos, versiones, tiempo de arranque |
| `app.cierre` | `minutos` (tramo: `<5, <30, <120, ≥120`) | tiempo de uso aproximado |
| `licencia.estado` | `familia` (PF-*), `modalidad` (free/paid), `con_workspaces` (0/1/2+) — una vez al día | reparto por producto y modalidad |
| `onboarding.paso` | `paso` (`bienvenida`, `familia_elegida`, `primera_carpeta`, `primer_export`) | tiempo hasta la primera acción útil |

`version`, `canal`, `so` e `idioma` van en la cabecera del lote, no en cada evento.

### 3.2 Entornos y espacios (`uso`)

| Id | Campos | Para qué |
|---|---|---|
| `entorno.entrar` | `entorno`, `desde` (entorno o `inicio`), `via` | popularidad, transiciones |
| `entorno.tiempo` | `entorno`, `minutos` (tramo) — al salir | tiempo por entorno |
| `entorno.denegado` | `entorno`, `motivo` (`otra_familia`, `sin_licencia`) | fricción del FREE |
| `workspace.entrar` | `workspace` | uso real de cada espacio |
| `workspace.ficha` | `workspace`, `estado` (`disponible`, `pago`, `no_venta`, `proximamente`) | interés |
| `workspace.denegado` | `workspace`, `motivo` (`sin_derecho`, `falta_entorno`, `no_existe`) | interés vs. bloqueo |
| `library.abrir` / `academy.abrir` | — | uso de las capas gratuitas |
| `academy.tutorial` | `tutorial` (id incluido; los propios del usuario = `propio`), `resultado` (`visto`, `hecho`) | qué formación sirve |
| `academy.receta` | `receta` (id incluido o `propia`), `modo` (`guiado`, `auto`), `resultado` | recetas útiles |

### 3.3 Herramientas y acciones (`uso`)

| Id | Campos | Para qué |
|---|---|---|
| `accion.ejecutada` | `accion`, `via`, `resultado`, `ms` | ranking, éxito/fallo, tiempo |
| `accion.deshecha` | `accion` (la última deshecha, si se sabe) | herramientas que confunden |
| `accion.repetida` | `accion`, `veces` (tramo: `3-5, 6-10, >10` seguidas en < 60 s) | procesos que se pueden simplificar |
| `paleta.abrir` | — | uso de Ctrl+K |
| `paleta.elegir` | `accion` | qué se busca **y se encuentra** |
| `paleta.sin_resultado` | `largo` (tramo: `1-3, 4-10, >10` letras) | qué no se encuentra, **sin el texto** |
| `exportar` | `entorno`, `formato`, `resultado`, `ms`, `tramo` | problemas de exportación |
| `ia.trabajo` | `tipo` (`vectorizar`, `mejorar`, `ampliar`, `recorte`, `quitar_fondo`, `caras`…), `resultado`, `ms`, `perfil` (id del perfil) | IA local: uso y fallos |
| `modelo.descarga` | `modelo` (id de `AS.MODELS`), `resultado`, `ms` | fallos de descarga de modelos |

### 3.4 Recorridos (`recorridos`)

Pasos significativos: `entorno.entrar:<x>`, `importar`, `abrir:<tipo>`, `exportar:<formato>`, `publicar`,
`compartir` y las acciones marcadas `journey: true` en el catálogo (p. ej. `edits.edit.remove_background`,
`graphics.file.to_garment`, `studio.file.export`).

| Id | Campos | Para qué |
|---|---|---|
| `recorrido.ngrama` | `pasos` (lista de 2–4 pasos), `veces` | secuencias frecuentes, transiciones |
| `embudo.paso` | `embudo`, `paso` (el más lejano alcanzado en la sesión) | puntos de abandono |
| `sesion.forma` | `entornos` (número, tramo), `pasos` (tramo) | sesiones de un entorno vs. de varios |

Embudos v1 (definidos aquí, no inferidos):

| Embudo | Pasos |
|---|---|
| `events.sesion` | abrir carpeta → analizar → revisar → exportar |
| `graphics.diseño` | nuevo/plantilla → editar → exportar |
| `vector.dibujo` | nuevo → dibujar → exportar |
| `fashion.prenda` | nueva prenda → arte → vista 3D → ficha o DTF |
| `flow.documento` | nuevo → colocar → preflight → exportar o publicar |
| `onboarding` | bienvenida → familia → primera carpeta → primer export |
| `workspace.<id>` | ficha → entrar → primera acción → primer resultado (cuando el workspace declare sus pasos) |

El SDK cuenta los n-gramas **dentro de la sesión** y envía los 50 más frecuentes del día. Nunca envía la secuencia
completa ni el orden entre sesiones.

### 3.5 Rendimiento (`diagnostico`)

| Id | Campos |
|---|---|
| `rendimiento.arranque` | `ms` (tramo), `entorno_inicial` |
| `rendimiento.operacion` | `accion` o `tipo` de trabajo, `ms` (tramo), `tramo` de tamaño |
| `rendimiento.memoria` | `pico_gb` (tramo: `<2, <4, <8, <16, ≥16`), `entorno` |
| `rendimiento.fallo` | `accion`, `clase` (`excepcion`, `tiempo`, `memoria`), **sin pila ni mensaje** (eso es del registro de errores) |
| `rendimiento.equipo` (D-579) | `grafica` (modelo), `grafica_gb`, `memoria_gb` y `nucleos` (en tramos), `sistema` (Windows/Mac y versión mayor). Nunca número de serie, nombre del equipo, usuario ni dirección de red |
| `rendimiento.trabajo` (D-579) | `motor`, `accion`, `duracion` y `tamano` (en tramos), `trozos`, `a_la_vez`, `resultado` (`bien`, `memoria`, `cancelado`). Sin nombres ni contenido |

### 3.6 Investigación (`investigacion`)

| Id | Campos |
|---|---|
| `interes.workspace` | `workspace` (pulsó «Me interesa») |
| `interes.funcion` | `funcion` (id de una lista de «funciones que no existen todavía» del catálogo, p. ej. `fashion.footwear`, `flow.video_edit`) |
| `busqueda.workspace` | `workspace` (la búsqueda de Ctrl+K o de Espacios llevó a él: solo el id) |
| `encuesta.respuesta` | `encuesta` (id), `opcion` (id de una lista cerrada) |

## 4. Cabecera del lote

```json
{"catalogo": 1, "lote_id": "…", "instalacion": "…128 bits…", "dia": "2026-12-21",
 "version": "0.13.0", "canal": "exe", "so": "win11", "idioma": "es",
 "familia": "PF-DES", "modalidad": "free", "permisos": ["uso", "recorridos"]}
```

`dia` es la fecha local del equipo (sin hora). La zona horaria no se envía.

## 5. Lo que se resume y cómo viaja

- `contadores`: `[[evento, {campos discretos}, veces, ok, error, cancelado, tramos_ms{…}]]`.
- `ngramas`: `[[[paso…], veces]]` (≤ 50).
- `embudos`: `{embudo: paso_mas_lejano, …}` por sesión, resumido en `{embudo: {paso: sesiones}}`.

Ejemplo completo en `18_ANALYTICS_API_CONTRACTS.md` §2.

## 6. Reglas para cambiar el catálogo

1. Un evento nuevo dice su categoría, sus campos con tipo y **la pregunta de producto que responde**. Sin pregunta,
   no entra.
2. Ningún campo de texto libre. Un campo nuevo de tipo lista cerrada se revisa contra §1 («prohibido»).
3. Versión: añadir = menor (`1.1`); cambiar el significado o quitar = mayor (`2`). La función acepta las dos últimas
   mayores.
4. Prueba automática (cuando se implemente): `tests/test_insights_catalog.py` comprueba que cada `accion` citada
   existe en `actions/registry.py`, que no hay campos de texto libre y que el filtro rechaza rutas, correos y textos
   largos con casos sintéticos.
5. Un cambio que añada una categoría o una finalidad cambia el texto del consentimiento: versión nueva del texto y
   volver a preguntar (`18_CONSENT_AND_PRIVACY_SPECIFICATION.md` §4).
