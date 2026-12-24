# PORTRAIT STUDIO — FASE 0: auditoría y propuesta de arquitectura

Estado: **solo auditoría y propuesta**. No se ha tocado código, catálogo ni licencias. Fecha: 15/12/2026.
Referencias: `CLAUDE.md`, `docs/tattoo_studio_arquitectura.md` (el workspace que ya existe),
`docs/modelo_comercial.md`, `docs/retoques_whitewall.md`, `docs/enfocar_ia.md`, `docs/flow.md`.

---

## 1. Arquitectura actual detectada

### 1.1 Entornos (7, `derechos.ENVIRONMENTS` y `app.ENVS`)

| Entorno | Qué es | Pieza clave para retrato |
|---|---|---|
| EVENTS (`engine.py`, `app.py:Main`, `review.py`) | Sesiones por lotes, análisis, descarte, entrega | Análisis de caras, ojos, nitidez, dHash, recorte, personas, revisión |
| STUDIO (`studio.py`, `studio_engine.py`) | Revelado no destructivo tipo Lightroom | Tono, HSL, gradación, curva, máscaras, IA, bokeh, rating/flag |
| EDITS (`edits.py`, `edits_engine.py`, `edits_adjust.py`) | Capas paramétricas tipo Photoshop | Piel, retrato, imperfecciones, partes con IA, fondo, relight |
| GRAPHICS | Diseño Canva/Illustrator | Plantillas, «Diseñar con las fotos de la sesión» |
| VECTOR | Ilustración | — (no aplica a retrato) |
| FLOW (`flow*.py`, `production.py`) | Composición, producción, biblioteca y entrega | Biblioteca de recursos, GALLERY/REVIEW por Drive, álbumes, combinar datos |
| FASHION | Prendas 3D | — |

PHOTOGRAPHY **no es un entorno**: es el producto comercial PF-PHO (= EVENTS + STUDIO + EDITS + `ai.enhance`).
Que PORTRAIT STUDIO esté «integrado en PHOTOGRAPHY» significa, en este código: un Specialized Workspace que
necesita los entornos de PF-PHO, igual que TATTOO STUDIO necesita los de PF-DES.

### 1.2 Mecanismo de Specialized Workspaces (ya existe y funciona)

- `workspaces/registry.py` (sin Qt): `Workspace(id, name, icon, tip, grant, product, requires, view, keywords,
  file_ext)`, `register()` valida el derecho contra `derechos.GRANTS` y los entornos contra `ENVIRONMENTS`;
  `access(ws, entitlements)` pide el derecho del workspace **y** los de sus entornos y redacta el mensaje.
- `Shell.switch("ws:<id>")` es la única puerta; la vista se importa al entrar (`view="mod:Clase"`).
- `Shell.borrow_view`/`return_views`: un workspace **presta** la vista de un entorno (Tattoo Designer usa la
  misma `VectorView`). Es exactamente el patrón que necesita Portrait con Studio y Edits.
- Precedente completo en `tattoo/`: `workspace.py` (registro, 17 líneas), `model.py` (proyecto JSON con recursos
  **por referencia** vía `flow_assets`, `privacy` con `consent` y `ai_allowed`), `store.py` (proyectos, versiones,
  recuperación, papelera), `view.py`, `designer.py`.

### 1.3 Licencias (auditado, sin cambios)

- `derechos.py`: catálogo **versionado** (`CATALOGO_V1`), composiciones por producto, `resolve()` con
  vencimientos, gracia, latentes, redundantes y sugerencia de COMPLETE. Paridad obligatoria con
  `servidor_licencias/functions/licencias/derechos.ts` y con la migración `003_catalogo.sql` (lo comprueban las
  pruebas de `tests/test_derechos.py`).
- `entitlements.py`: la app pregunta siempre por derecho (`allowed`, `can_enter`), nunca por producto. Token v1 =
  todo permitido.
- Regla de `modelo_comercial.md §3.4`: **nunca se condicionan los motores compartidos** ni abrir/importar ni lo
  exportado. Solo la entrada a entornos y workspaces y algunas funciones (`ai.enhance`, …).
- Workspaces como filas del catálogo (`categoria = workspace`), `compatibles` para añadidos opcionales,
  inclusión = composición (PF-ALL lista `workspace.tattoo.access`). Migración y función **aún sin desplegar**;
  Stripe por hacer.

---

## 2. Funcionalidades que ya existen (y dónde)

### 2.1 Organización, sesión y selección

| Necesidad de Portrait | Existe en | Notas |
|---|---|---|
| Sesión sobre una carpeta de fotos | Events: `<salida>/.phootflow/` (análisis, revisión, ajustes), `session_file.py` (`.phootflow` con doble clic) | Gestión de sesiones **de fotos**, no de cliente |
| Proyecto con cliente, notas, privacidad | `tattoo/model.py` (`client.alias/notes`, `privacy`) | Modelo a imitar, no a reutilizar tal cual |
| Biblioteca de recursos por referencia, colecciones, etiquetas, favoritos, carpetas inteligentes, duplicados, vínculos | `flow_assets.Library` | Base para moodboard y referencias visuales |
| Agrupar tomas similares / ráfagas | `engine.cull` (dHash + mejor por nitidez, ojos, recortadas) | **Marca** descartes automáticamente (`keep=False`); solo se mueven al exportar |
| Ojos cerrados | `eyes.py` (MediaPipe), `ph.eyes_open`, `cull_eyes` | |
| Desenfoque, cara blanda, ruido, oscura | `engine.cull`, `suggest_fixes` (`ph.fix`) | Relativo a la sesión |
| Comparar fotos | `review.py` (antes/después, zoom), `compare.py` | |
| Estrellas y marca | Studio: `rating` 0–5 y `flag` ±1 por foto (teclas 1–5) | Events usa keep/descartada: **dos sistemas** |
| Personas | `people.py` (SFace, grupos, nombres, `Known` entre sesiones) | Datos biométricos: relevante para privacidad |
| Expresiones no deseadas | **No existe** | |

### 2.2 Edición, retoque, color, fondo, composición

| Necesidad | Existe en |
|---|---|
| Revelado RAW con perfil de cámara | `engine._develop_raw` + `dcp.py` (DCP, estilo de la cámara) |
| Curvas, HSL, gradación, presencia, LUT, B/N, color selectivo | `studio_engine` (`tone_stage`, `color_stage`, `HSL_BANDS`, `splash_*`), `luts.py` (73 LUT) |
| Presets por tipo de sesión y estilos aprendidos | `styles.py` (presets por evento, `learn_style`, `learn_from_finals`), `session_presets.py` |
| Sincronizar ajustes entre fotos | `propagate.py` (`Propagator`, grupos de ajustes de Studio y capas de Edits) |
| Máscaras editables con IA por partes (labios, dientes, ojos, iris, cejas, barba, pelo, piel, ropa, persona, fondo) | `masks.py` (MediaPipe selfie multiclass + face landmarker), `edits_engine.PARTS`/`part_mask` |
| Piel con textura (frecuencias) | `edits_engine` capa `skin` (amount/texture), corrector con `freq` color/textura |
| Imperfecciones automáticas | `find_blemishes`/`blemish_ops` (DoG en L y a*, capa «Imperfecciones (automático)») |
| Dodge & burn guiado, ojeras, dientes, ojos, iris, labios, colorete, igualar tono | capa `portrait` (`PORTRAIT_DEFAULTS`, `SCULPT`, `undereye`) |
| Pelo y barba | ajuste `hair`, `masks.beard_alpha` |
| Licuar | capa `liquify` (manual) |
| Sugerencias de retoque | `retouch_hints` (granos, ojeras, dientes) |
| Retoque por lotes en Events | `E.portrait_fx` → `EE.auto_portrait` (`Settings.portrait`, `ph.retouch`) |
| Mejorar con IA (detalle, caras) | `fx_engine.enhance` (Real-ESRGAN, GFPGAN 1.4), derecho `ai.enhance` |
| Iluminación: foco movible | `edits_adjust.relight` («Volver a iluminar»: posición, color, intensidad, alcance, relieve) |
| Fondo: desenfocar, B/N, color, transparente | capa `background` (`mode`), `bokeh.py` (profundidad aproximada, discos) |
| Sustituir fondo por imagen, sombra de capa, armonizar | capa `image` + máscara + `fx` sombra + `harmonize` (Lab) |
| Encuadre inteligente, formatos, reglas de composición explicadas, mirada (`face_yaw`), horizonte | `smartcrop.py`, `E.smart_crops`, `crop_rules`, `cropview.py` |
| Antes/después | Studio, Edits, revisión de Events |
| No destructivo | Studio (JSON por foto), Edits (JSON de capas), Events (revision.json); originales nunca se tocan |

### 2.3 Entrega

| Necesidad | Existe en |
|---|---|
| Galería para que el cliente elija favoritas | `flow_share` GALLERY (Drive, comentar, `verdict`, `favorites`, `apply_favorites`) |
| Aprobación de pruebas | `flow_share` REVIEW (aprobar / pide cambios, responder, resolver) |
| Dejar de compartir | `flow_share.stop` → `drive.unshare` |
| Entrega en tamaños y formatos | Events (`Entrega/Color`, `B/N`, `Otros tamaños`, `Formatos/<proporción>`), `export_formats.py`, `FR.DELIVERY` |
| ZIP de originales aprobados | `E.originals_zip` |
| Álbumes, productos impresos, preflight | Flow + `production.py` |
| Comp cards / combinar datos | `flow_merge.py` (CSV/XLSX → páginas), plantillas de Graphics |
| Carrusel, plantillas con las fotos | `graphics_magic` |

### 2.4 IA y trabajos

- `ai_core/jobs.py`: cola genérica de trabajos (progreso, avisos, cancelar). Reutilizable para análisis largos.
- `ai_core/vectorize`: **único** módulo del AI Core; un solo proveedor local («Clásico»). No hay proveedor
  generativo ni en la nube (decisión de David: nada de servicios externos por ahora).
- IA local existente: YuNet (caras), SFace (personas), YOLOX-tiny (personas/pelota), MediaPipe (segmentación,
  puntos de cara, ojos), CLIP (`scene_ai`), Real-ESRGAN, GFPGAN. Todo ONNX/TFLite descargado con SHA-256.

---

## 3. Funcionalidades que faltan

**Sesión y cliente**
1. Proyecto de retrato con ficha de cliente, tipo, fecha, localización, shot list, vestuario, fondos, esquema de
   luz, notas, estados (planificada → disparada → seleccionada → retocada → entregada).
2. Moodboard/referencias como colección de `flow_assets` ligada al proyecto.
3. Perfiles de los 10 tipos de retrato (proporciones, presets, retoque, exportación).

**Selección**
4. Expresión (sonrisa, boca a medias, mirada fuera) — no hay detector. Se puede derivar de los puntos de MediaPipe
   ya calculados (apertura de boca, asimetría, mirada aproximada) sin modelo nuevo.
5. Recomendación sin descarte: hoy `cull` marca `keep=False`; en Portrait debe ser **sugerencia** que el fotógrafo
   acepta.
6. Sistema único de valoración (estrellas, marca, etiquetas de color, «favorita del fotógrafo», «elegida por el
   cliente»), coherente con XMP para Lightroom.

**Iluminación (lo más nuevo)**
7. Análisis de la luz de una foto: dirección (normales aproximadas de la malla de MediaPipe + sombreado de la
   cara), relación de contraste luz/sombra, triángulo de Rembrandt, sombra de la nariz (loop/butterfly/split),
   catchlights en el iris (número, posición, forma → softbox/beauty dish/stripbox/ventana), luz de recorte en el
   contorno. Todo **medible con lo que ya hay**; nada generativo.
8. Esquemas de iluminación como datos (diagramas planta: sujeto, cámara, fuentes con modificador, ángulo, altura,
   potencia) y su dibujo (Vector/Graphics como pintor; no un editor nuevo).
9. Corrección de luz real: relight multi-foco (hoy uno) guiado por la geometría de la cara, rim light, rellenar
   sombras con la máscara de cara. Etiquetado claro **«Ajuste fotográfico»** frente a **«Simulación»**.

**Color**
10. Corrección de tono de piel con referencia (línea de tono de piel en vectorscopio, objetivo por tipo de piel
    sin normalizar rasgos), dominantes en piel separadas del resto.
11. Igualar color entre fotos por estadística de piel (hoy `propagate` copia ajustes, no iguala resultados).

**Fondo**
12. Sustituir fondo con biblioteca (estudio, degradado, editorial, exteriores) en un paso, con sombra de contacto y
    adaptación de luz/color del fondo al sujeto. Los bordes de pelo ya los resuelve `bokeh` (filtro guiado +
    `EDGE_PUSH`); falta generalizarlo a «matte» reutilizable.
13. Generación de fondos con IA: **no hay proveedor** y queda fuera por decisión de David (15/12/2026). Sin proveedor, fondos procedurales (degradados, papel de
    estudio con viñeta y textura) — honesto y local.

**Entrega y privacidad**
14. Caducidad de enlaces (enlace abierto **decidido**, también en sensibles): Drive **no** permite caducidad en permisos «cualquiera con el enlace» (solo en permisos
    a usuarios o grupos). Hay que hacerlo en la app (fecha en la compartición + `stop` al llegar) o con permisos
    por correo del cliente (estos sí caducan).
15. Control de descargas: Drive tiene `copyRequiresWriterPermission` (sin descargar/imprimir/copiar para lectores
    y comentaristas). No está usado.
16. Consentimiento de IA por cliente, protección Boudoir (carpeta privada, sin miniaturas en cachés comunes, sin
    `Known` de personas, sin galería con enlace abierto), registro de operaciones sensibles, borrado completo de
    originales y derivados (incluidas cachés: `.phootflow`, studio/edits JSON, miniaturas, `ia\`, Drive).
17. Comp cards y packs corporativos/LinkedIn: plantillas y perfiles de exportación (motores ya existen).

---

## 4. Motores compartidos que necesitarían ampliación

Ampliar **en su sitio**, sin copias en `portrait/`:

| Motor | Ampliación | Quién más se beneficia |
|---|---|---|
| `workspaces/registry.py` | Nada estructural; quizá `requires_any` si Flow no puede exigirse (ver §7) | Futuros workspaces |
| `derechos.py` + `.ts` + migración 004 | `workspace.portrait.access`, fila WS-PORTRAIT, nuevas versiones de composición | — |
| `masks.py` | Exponer geometría de cara (normales aproximadas, ojos/iris para catchlights, boca) como función pura | Edits, Studio, Events |
| `edits_adjust.relight` | Varios focos, forma de fuente (blanda/dura), rim light, modo guiado por la cara | Edits, Studio |
| `edits_engine` capa `background` | Modo `replace` (imagen o fondo procedural) con sombra de contacto y armonizar | Edits, Graphics |
| `bokeh.py` | Sacar el matte del sujeto (`subject_lowres` + guiado) como API pública | Edits, Graphics (quitar fondo), Fashion |
| `engine.cull` | Modo «solo recomendar» (no tocar `keep`), puntuación de expresión | Events también lo agradece |
| `styles.py` / `propagate.py` | «Igualar a esta foto» por estadística de piel y tono | Events, Studio |
| `flow_share.py` + `drive.py` | Caducidad gestionada, `copyRequiresWriterPermission`, compartir por correo, registro | Flow |
| `flow_assets.Library` | Marcar recursos como privados (no salen en búsquedas globales ni en «Subidos») | Tattoo (fotos corporales) |
| `ai_core/jobs.py` | Usarlo tal cual para análisis de luz/expresión de una sesión | — |
| Registro de acciones (`actions/`) | `actions/portrait.py` con sus atajos | Ctrl+K, Academy |
| ACADEMY | Categoría «Retrato» y tutoriales con `workspaces: ["portrait"]` | — |

**Nuevo y propio de Portrait** (sin equivalente): modelo de proyecto, perfiles de tipo de retrato, analizador de
luz, esquemas de luz como datos, shot list, ficha de cliente, consentimientos y registro.
El analizador de luz y las métricas de expresión deberían vivir como motores sin Qt reutilizables
(`portrait/lighting.py`, `portrait/expression.py`), no dentro de la vista.

---

## 5. Dependencias técnicas

- Entornos: EVENTS (análisis, selección, entrega), STUDIO (revelado, color), EDITS (retoque, fondo). FLOW para
  galerías y álbumes (⚠ no está en PF-PHO, ver §7).
- Modelos ya descargables: YuNet, SFace, MediaPipe selfie multiclass y face landmarker, Real-ESRGAN, GFPGAN.
  **Ninguno nuevo** para fases 1–4.
- `Shell.borrow_view`: hoy solo lo usa Tattoo con Vector; hay que comprobar que Studio y Edits se pueden prestar
  y devolver con su estado (carpeta, foto, historial) — riesgo de interfaz, no de motor.
- Drive (OAuth propio de `drive.py`) — sin probar con cuenta real según `CLAUDE.md`.
- Licencias: migración 003 y función sin desplegar; cualquier fila nueva va detrás.
- Deuda vista en sesiones anteriores (a verificar en fase 1): el selftest registraba un `ZeroDivisionError` en
  `portrait_fx` aunque terminaba con código 0. Afecta justo al retoque por lotes que Portrait reutiliza.

---

## 6. Riesgos de duplicidad

| Riesgo | Cómo evitarlo |
|---|---|
| Un segundo «gestor de sesiones» además de Events y Flow | El proyecto de retrato **referencia** la carpeta de Events (origen + salida) y una colección de `flow_assets`; no copia fotos ni repite análisis |
| Otro sistema de estrellas | Uno solo (**decidido**): estrellas/marca de Studio (ya por foto, en la carpeta de origen) como canónico, Events como recomendación, cliente como etiqueta; todo exportable a XMP |
| Retoque de piel propio | Usar capas `skin`/`portrait`/`retouch` de Edits; Portrait solo aporta **preajustes por intensidad y tipo** y la interfaz guiada |
| Pipeline de color paralelo | Todo pasa por `studio_engine.render`; los «presets de retrato» son ajustes de Studio + LUT de `luts.py` |
| Otra segmentación/recorte de fondo | `masks.segment` + matte de `bokeh`; quitar fondo de Graphics debería acabar usando lo mismo |
| Galerías propias | `flow_share` ampliado; Portrait solo elige qué compartir y con qué reglas |
| Exportadores propios | `export_formats` + perfiles de entrega de Events/Flow |
| Lógica comercial en la vista | Solo `workspaces.access` + `entitlements`; ningún `if producto` |
| Copiar `tattoo/store.py` | Extraer lo común (versiones, recuperación, papelera de proyectos JSON) a un `workspaces/store.py` compartido antes de escribir el segundo |

---

## 7. Propuesta de arquitectura

```
portrait/                      (workspace; sin motores de imagen propios)
  workspace.py     register(Workspace(id="portrait", grant=workspace.portrait.access,
                   product="WS-PORTRAIT", requires=("events","studio","edits"), view="portrait.view:PortraitView",
                   file_ext=".pfportrait"))
  model.py         proyecto (sin Qt): cliente, tipo, fecha, lugar, shot list, vestuario, fondos, esquema de luz,
                   referencias (ids de flow_assets), sesión = {src_dir, out_dir} de Events, estados, privacy
                   {consent{ia, portfolio, redes, fecha}, ai_allowed, sensitive (Boudoir), log}
  profiles.py      10 tipos de retrato como datos (JSON incluidos + del usuario): proporciones, preset de Studio,
                   intensidad de retoque, fondos, formatos de exportación, reglas de privacidad por defecto
  lighting.py      analizador de luz (sin Qt): dirección, ratio, patrón (Rembrandt/loop/…), catchlights,
                   recorte → {patrón, confianza, explicación}; esquemas como datos
  expression.py    métricas desde los puntos de MediaPipe (ojos, boca, mirada) → sugerencias
  selection.py     fachada sobre rating/flag de Studio + recomendaciones de Events + elección del cliente
  privacy.py       consentimientos, registro de operaciones sensibles, borrado completo (lista de derivados)
  view.py          PortraitView: Sesión · Selección · Revelado (Studio prestada) · Retoque (Edits prestada)
                   · Luz · Entrega
workspaces/store.py  almacén común de proyectos JSON (extraído de tattoo/store.py)
```

Flujo:

1. **Sesión**: crear proyecto → elegir carpeta (o importar) → Events analiza con su caché de siempre.
2. **Selección**: vista de Portrait sobre `analisis.json` + `revision.json`; la IA recomienda, el fotógrafo marca.
3. **Revelado y color**: Studio prestada, con el preset del perfil; «Igualar a esta» vía `propagate`/`styles`.
4. **Retoque**: Edits prestada con capas `skin`/`portrait`/`retouch` preajustadas por intensidad
   (Natural · Editorial · Beauty) y máscaras editables. Lotes con `portrait_fx`.
5. **Luz y fondo**: analizador → informe y propuesta; corrección con `relight` ampliado (etiqueta «Ajuste») y
   fondos con `background: replace`. Lo generativo, si llega, como capa aparte marcada «Simulación».
6. **Entrega**: perfiles de exportación (LinkedIn, portfolio, impresión, comp card) con los exportadores de
   siempre; galería con `flow_share` ampliado.

Identidad: Portrait **no** ofrece licuar automático, cambiar forma de cara, edad o rasgos. Licuar sigue manual en
Edits. Los preajustes de piel conservan textura (capa `skin` con `texture` > 0 siempre) y se miden (prueba:
energía de alta frecuencia en piel ≥ X % del original).

### Licencias: compatibilidad y decisiones pendientes (no implementar aún)

Encaja sin cambiar el modelo:
- `workspace.portrait.access` en `GRANTS`/`WORKSPACE_GRANTS`; producto `WS-PORTRAIT` (`categoria=workspace`,
  `vendible=false` hasta que exista, `requiere=[EVENTS, STUDIO, EDITS]`).
- PF-ALL: composición **v2** con el derecho (inclusión = composición; las contrataciones antiguas siguen en v1
  hasta `migrar_clientes`).
- PF-PHO: **decidido por David (15/12/2026): incluido.** PF-PHO **v2** lista `workspace.portrait.access`
  (inclusión = composición; `workspace_offer` dará `{PF-PHO: incluido, PF-ALL: incluido}`). Sin entrada en
  `compatibles`: no se vende como añadido. Los clientes con PF-PHO v1 no lo tienen hasta `migrar_clientes` a v2.
- Cambios en los tres sitios a la vez: `derechos.py`, `derechos.ts`, migración `004_*.sql`, y las pruebas de
  paridad.

**Conflicto a decidir**: la entrega por galería usa FLOW, que PF-PHO **no** incluye. Opciones:
1. La galería de Portrait usa `flow_share` como **motor compartido** (no condicionado, regla §3.4), sin entrar en
   el entorno Flow. **Decidido por David (15/12/2026).** Consecuencia: `flow_share` (y lo que use de
   `flow_assets`) no puede importar Qt ni nada de `flow.py`; la vista de entrega es de Portrait. Abrir el
   documento en el entorno Flow (álbumes, maquetación) sí sigue pidiendo `environment.flow.access`.
2. Exigir FLOW → un cliente PF-PHO no podría entregar desde Portrait.
3. Añadir FLOW a PF-PHO v2 (cambio comercial mayor).

---

## 8. Roadmap estimado

Estimación en sesiones de trabajo como las de Tattoo (una sesión ≈ una entrega con pruebas).

| Fase | Contenido | Sesiones | Criterio de salida |
|---|---|---|---|
| 0 | Esta auditoría | — | Decisiones de §9 tomadas |
| 1 ✓ | Hecha (15/12/2026), ver §10 | 3 | Criterios 1, 2 y 4 |
| 2 ✓ | Hecha (15/12/2026), ver §11 | 2 | Criterio 3 |
| 3 ✓ | Hecha (15/12/2026), ver §12 | 2 | Criterio 5 |
| 4 ✓ | Luz (analizador + esquemas + relight ampliado), color (tono de piel, igualar sesión), fondos (`replace`, matte común, sombra de contacto, fondos procedurales) | 4 | Criterios 6, 7 y 8 |
| 5 ✓ | Asistente: une analizadores existentes en recomendaciones reversibles; proveedor generativo solo si David lo aprueba (por AI Core, con consentimiento por cliente) | 2 | Toda sugerencia se deshace |
| 6 ✓ | Hecha (23/12/2026), ver §15. Entrega: `flow_share` con caducidad, sin descarga, por correo; perfiles LinkedIn/portfolio/corporativo; comp cards con `flow_merge`; álbum con Flow | 3 | Criterios 9 y 10 |
| 7 ✓ | Hecha (23/12/2026), ver §16. Privacidad completa (registro, borrado de derivados, modo Boudoir), sesión de 2000 fotos, rendimiento, Academy | 2 | Pruebas de borrado y de aislamiento |

Licencias (catálogo v2 + migración 004 + función) se hacen cuando David decida §9.1, en cualquier momento antes
de vender; no bloquean las fases técnicas porque el token v1 da acceso completo.

---

## 9. Decisiones que necesita David

1. ~~**PF-PHO**~~ — decidido: **incluido** en PF-PHO y PF-ALL. Como la migración 003 aún no está desplegada, va
   directamente en el catálogo v1 (ver §10), sin v2 ni migración 004.
2. ~~**Entrega sin FLOW**~~ — decidido: galería con `flow_share` como **motor compartido**, sin exigir FLOW.
3. ~~**Valoración canónica**~~ — decidido: **estrellas y marca de Studio** (`rating`, `flag` en
   `<carpeta>/.phootflow/studio/<foto>.json`) son la única valoración; Events solo recomienda y la elección del
   cliente es una etiqueta. Al revisarlo aparecieron dos sitios más que valoran por su cuenta y la fase 2 debe
   alinear: el XMP de Events escribe `xmp:Rating` desde `keep`/`fav` (5, 1 o -1; `engine.py`, ~l. 2072), no desde
   Studio, y la biblioteca de Flow guarda su propio `rating` por recurso (`lib.set_meta(ids, rating=n)`,
   `flow.py`). Propuesta: el XMP toma las estrellas de Studio si existen, y la biblioteca de Flow las lee de
   Studio para las fotos en lugar de guardar otras.
4. ~~**IA generativa**~~ — decidido: **fuera por ahora**. Fondos procedurales (estudio, degradado, textura) o
   imágenes de la biblioteca; luz con ajustes fotográficos reales. Si llega un proveedor, será por el AI Core,
   como capa aparte marcada «Simulación» y con consentimiento por cliente. La fase 5 queda en unir los
   analizadores locales (luz, expresión, defectos, retoque sugerido) en recomendaciones reversibles.
5. ~~**Galerías sensibles**~~ — decidido: **enlace abierto** también en proyectos sensibles (el cliente no
   necesita cuenta de Google para ver). Lo que se puede poner encima sin cambiar eso:
   - Caducidad gestionada por PhootFlow (fecha en la compartición; `stop` al abrir la app pasada la fecha). Ojo:
     solo se aplica cuando PhootFlow se abre; hasta entonces el enlace sigue vivo.
   - `copyRequiresWriterPermission` en los archivos: el visor de Drive no ofrece descargar, imprimir ni copiar a
     quien no edita. No impide una captura de pantalla.
   - Subir a tamaño de visionado (no la entrega a resolución completa) y marca de agua opcional.
   - Aviso al compartir un proyecto sensible y registro de cada publicación, sincronización y retirada.
6. ~~**Personas conocidas**~~ — decidido: **se mantiene** `Known` también en proyectos sensibles. Consecuencia
   para la fase 7: el borrado completo de un proyecto debe quitar de `personas\conocidas.json` las caras que
   aportó esa sesión (`People.session_key`), y el registro de privacidad lo anota.

**Todas las decisiones de la FASE 0 están tomadas (15/12/2026).**

---

## 10. FASE 1 hecha (15/12/2026)

Cambios respecto a lo propuesto en §7–8, por lo que ya existía al empezar (otras sesiones lo habían creado):

- **Almacén**: no hizo falta extraer `workspaces/store.py`; ya existía `workspaces/project_store.ProjectStore`
  (versiones, recuperación, papelera, importar, duplicar). `portrait/store.py` solo lo configura (`private`
  = `privado/`) y define la copia limpia de «Duplicar» (sin cliente, fotos, galerías, entregas ni
  consentimientos; la planificación se queda y las tomas vuelven a «pendiente»).
- **Studio y Edits**: no se prestan. Las fotos se abren con `Shell.open_from_flow(entorno, foto)`, como en
  PRODUCT STUDIO, y las sesiones de Events con `Shell.open_session_file`. `borrow_view` solo admite Vector y
  Graphics; prestar Studio y Edits sigue pendiente para las fases 3 y 4, si hace falta.
- **Licencias**: `derechos.WS_PORTRAIT_ACCESS` en `GRANTS`/`WORKSPACE_GRANTS`; producto `WS-PORTRAIT`
  (`vendible = false`, requiere studio + edits, sin compatibles) y el derecho en la composición v1 de PF-PHO y
  PF-ALL, igual en `003_catalogo.sql`. `workspace_offer` da «incluido» en los dos. Prueba
  `test_derechos.test_regla_portrait`.
- **Registro**: `portrait/workspace.py` sustituye la entrada planificada del catálogo (estado `development`,
  `optional_envs` events y flow, perfil `tipo_retrato`/`retoque`/`tipo_sesion`). Está en `registry._BUILTIN`.
- **Modelo** (`portrait/model.py`, sin Qt, `.pfportrait`): tipo, estado, fecha/horas/lugar, cliente, fotógrafo,
  shot list, vestuario, fondos, iluminación (esquema + luces con papel/modificador/ángulo/altura/potencia y una
  receta de partida por esquema, `LIGHT_RECIPES`), referencias por referencia con `flow_assets` (avisa si
  cambian o faltan), sesiones de Events enlazadas con `workspaces.photo_sessions` (importar = copiar, nunca
  mover), privacidad (sensible, consentimientos por uso —IA, portfolio, redes, impresión—, registro de
  operaciones sensibles; `ai_allowed` = no sensible o con consentimiento de IA). Las claves desconocidas se
  conservan.
- **Perfiles** (`portrait/profiles.py` + `assets/portrait/perfiles.json`): estudio, moda, corporativo, exterior,
  fine art, boudoir (sensible), familia, actor/modelo, embarazo y belleza, como datos: formatos, retoque,
  preset de Studio, B/N, luces, fondos, shot list de partida, salidas (`EXPORTS`) y tipo de sesión de Events.
  Los del usuario están en `portrait\perfiles\<id>.json` y mandan por id.
- **Vista** (`portrait/view.py`, `PortraitView`): Panel (pasos, datos, cliente, notas, lista de sesiones),
  Planificación (shot list, vestuario, fondos, iluminación, referencias), Fotos (importar, enlazar, abrir en
  EVENTS/STUDIO/EDITS), Privacidad y Tipos de retrato. Selección, Retoque, Luz/color/fondo, Asistente y Entrega
  se ven bloqueados con su fase. Tiene deshacer y guardado automático.
- **Pruebas**: `tests/test_portrait.py` (16) y un bloque en `selftest()` (`ws:portrait`).
- Nota: desde D-348 «Reconocer caras» viene encendido (`E.FACES["enabled"]`), así que Events también recuerda a quien se
  nombra en una sesión de un proyecto sensible. Para esos: «Olvidar sus caras…» en Privacidad.

---

## 11. FASE 2 hecha (15/12/2026): selección

- **Valoración única** (`ratings.py`, sin Qt): estrellas `rating`, marca `flag` (1 elegida, −1 rechazada),
  etiqueta de color `label` (las cinco de Lightroom) y `client` (elegida por el cliente), en el archivo de Studio
  de cada foto. Se cambian solo esas claves, sin tocar el revelado (un archivo con solo estas claves es un ajuste de
  Studio válido y no activa `_events_override`). `write` devuelve lo anterior y `restore` lo deja como estaba (y
  quita el archivo si lo creó la valoración).
  - Studio: las cuatro claves no van en presets (`PRESET_KEYS_EXCLUDED`), no repiten la IA (`_AI_AFTER`) y se
    conservan al restablecer, en «Auto», al copiar ajustes y al saltar en el historial (`RT.MARK_KEYS`).
  - XMP de Events (`xmp_sidecar`): `xmp:Rating` y `xmp:Label` salen de Studio si la foto tiene valoración; si
    no, como antes (`keep`/`fav`).
  - Biblioteca de Flow: en las fotos, `set_meta(rating=)` escribe en Studio y `rating_of` lee de Studio
    (búsqueda por valoración mínima y orden por valoración).
- **Expresión** (`eyes.expression`, de los blendshapes del FaceLandmarker que ya se usaba para los ojos, sin
  modelo nuevo): ojos, sonrisa, boca a medias, mirada fuera y ceño, como avisos que solo describen.
  `engine.faces_raw_shared` da las caras de YuNet desde cualquier hilo. Se guarda en
  `<carpeta>/.phootflow/portrait/expresion.json` (firma tamaño + fecha). Usa la vista previa de Events o la foto
  reducida si no es RAW.
- **Recomendaciones** (`portrait/selection.py`): relativas a la sesión. Cuentan la nitidez (la de la cara si hay),
  los ojos, la expresión, el descarte de Events, los avisos y las reparaciones sugeridas, y las ráfagas por dHash
  («la mejor de N parecidas»). Dan «para elegir», «revisar» o «floja», con los motivos a favor y en contra, y
  **no cambian nada**. «Aceptar sugerencias» marca ⚑ las sugeridas que aún no se han valorado, con
  confirmación, y se deshace.
- **Vista**: sección «Selección» con una sesión, filtros (sugeridas, elegidas, rechazadas, 3★+, cliente, sin
  valorar, con avisos), rejilla con las miniaturas de Events y el color de la etiqueta, una ficha con la vista
  previa, la valoración y la recomendación, y teclas 0–5, P, X, U y C. Tiene «Comparar» (2–4 lado a lado, elegir o
  rechazar), «Leer expresiones» en un hilo (pide el consentimiento de IA en sesiones sensibles y queda en el
  registro), y abrir en Studio o Edits. Ctrl+Z en la selección deshace la valoración.
- El paso «Selección» del panel cuenta las elegidas (`picked_count`).
- **Pruebas**: `tests/test_portrait.py`, que ahora suma 25 (`TestRatings`, `TestExpression`, `TestSelection` y
  `TestSelectionView`), y la selección en el bloque `ws:portrait` del selftest.
- **Pendiente**: la galería del cliente (fase 6) pondrá `client` desde los favoritos de `flow_share`.

---

## 12. FASE 3 hecha (15/12/2026): retoque

- **Sin motor propio** (`portrait/retouch.py`, sin Qt): tres niveles (Natural, Editorial, Beauty) en capas de
  EDITS. Cada nivel pone piel por frecuencias (`skin`), retrato automático (`portrait`), imperfecciones
  (`retouch`, de `blemish_ops`, no en Natural) y enfoque de la cara (`adjust` sharpen con máscara `face`, no en
  Natural). Las capas llevan la marca `portrait_studio` = nivel. Cambiar de nivel o quitarlo solo toca esas
  capas: lo hecho a mano en Edits se queda. Después se ajustan en EDITS como cualquier capa.
- **Identidad**: ningún nivel licúa, cambia la forma, la edad ni el color de iris o labios (`iris_color` y
  `lip_color` vacíos, colorete 0). Natural no quita granos. El corrector automático solo busca manchas pequeñas y
  redondas, y queda en su propia capa para repasarlo.
- **Textura conservada, medida**: `texture` ≥ `TEXTURE_MIN` (40 %) y `texture_kept` (energía de alta frecuencia
  antes/después) ≥ `TEXTURE_KEEP` (0,65). Con piel sintética da Natural 0,96, Editorial 0,90 y Beauty 0,85
  (prueba `test_levels_preserve_identity_and_texture`). La vista previa muestra el valor de cada foto.
- **Por lotes y reversible**: `apply_many` (una foto que falla no para el lote), `apply_photo`/`remove_photo`
  guardan el documento de Edits anterior y `undo` lo deja como estaba (lo quita si no existía). «Entregar desde
  EVENTS» pone `_events_override`, para que Events exporte las aprobadas con el retoque de Edits.
- **Vista**: sección «Retoque»:
  - Sesión y alcance (elegidas, 3★+, del cliente o todas).
  - Nivel; el de partida es el del tipo de retrato.
  - «Quitar granos y rojeces» y «Entregar desde EVENTS».
  - Aplicar en un hilo con progreso, antes/después sin guardar, quitar solo lo de Portrait y «Ajustar en EDITS».
  - Ctrl+Z en la sección deshace el último lote.
  - En sesiones sensibles exige el consentimiento de IA (localiza la cara con IA local), y cada lote queda en el
    registro.
- **`portrait_fx`**: el `ZeroDivisionError` de §5 no se reproduce (probado con imágenes de 1×1, 2×800, 10×10 y
  600×400). Las capas de Portrait pasan por `EE.auto_portrait`/`apply_skin`/`apply_portrait`, las mismas que usa
  Events.
- **Pruebas**: `TestRetouch` y `TestRetouchView` en `tests/test_portrait.py` (29 en total), y el retoque en el
  bloque `ws:portrait` del selftest.
- **Pendiente**: aplicar el revelado de partida del perfil (`studio_preset`) llega con la fase 4 (color).
- **Estilo común** (después de la fase 3): la vista usa `workspaces/view_kit` como Tattoo. La cabecera lleva el
  nombre editable (`wsTitle`) y el aviso de sensible; las páginas son `VK.Page` con tarjetas y una acción
  principal; los pasos del Panel son botones `step`/`stepNext`/`stepDone` que llevan a su sección. Luz, Asistente
  y Entrega salen bloqueados del catálogo (`add_planned`; Selección y Retoque pasan a `development`). La vista no
  trae QSS ni colores propios (`TestView.test_no_own_styles`); los colores de las etiquetas de `ratings` son
  contenido. El retoque es ya un paso del flujo (`pipeline(..., retouched=)`).

## 13. FASE 4 hecha (16/12/2026): luz, color de piel y fondos

- `portrait/lighting.py` (sin Qt): lectura de la luz de una cara con la malla de MediaPipe — lado y altura de la
  principal, relación de luz y pasos, luz ancha/corta, patrón (plana, mariposa, bucle, Rembrandt, partida, de
  lado, contraluz, clamshell), reflejos en los iris (hora, forma → modificador, cuántos) y confianza; con frases
  que lo explican y `compare` contra el esquema planificado. Solo lee: no cambia nada. Cara pequeña = lo dice y no
  adivina.
- Correcciones como capas de EDITS marcadas (`portrait_light`): relleno de sombras («Ajuste fotográfico»: solo
  suma luz, desde el lado en sombra), luz de recorte y fondo de estudio («Simulación»). Cambiar una sustituye a la
  anterior; quitarlas no toca el retoque ni lo demás de EDITS; todo con deshacer (`RTC.undo`). Varias luces = varias
  capas `relight` (el motor de Edits no se ha ampliado).
- `backdrops.py` (común, sin Qt): fondos procedurales (papel, degradado, foco, pintado, liso; 6 preajustes), sombra de
  contacto que nunca cae sobre el sujeto y ajuste del fondo a la luz de la foto. Edits: modo `replace` de la capa de
  fondo (`BG_MODES` «Fondo de estudio»).
- `portrait/skin_color.py` (sin Qt): medir la piel, corregir la dominante **solo** si el tono se sale de la franja
  habitual (y solo hasta su borde: no se iguala a nadie a un tono «ideal») e igualar la sesión a una foto de
  referencia (con o sin la exposición), con temperatura/matiz/exposición de STUDIO. Escribe solo esas claves y guarda
  el texto anterior para deshacer.
- Vista: sección «Luz, color y fondo» (lectura, planta del esquema planificado, antes/después sin guardar, aplicar en
  lote con barra y cancelar, Ctrl+Z, abrir en EDITS/STUDIO). Exige el permiso de IA del cliente en sesiones
  sensibles y deja constancia en el registro.
- Pendiente: controles del fondo de estudio en la interfaz de EDITS (hoy solo el modo), fondos de imagen de la
  biblioteca, luz dura/suave en el motor `relight`.

## 14. FASE 5 hecha (16/12/2026): asistente

- `portrait/assistant.py` (sin Qt) junta los analizadores que ya existen, sin IA generativa: recomendación de la
  selección (`SEL.recommend`, ojos cerrados), `EE.retouch_hints` (granos, ojeras, dientes), `LT.analyze_photo`
  (relación de luz frente al máximo del esquema planificado, `MAX_STOPS`; un esquema de sombra —split, de lado— no
  pide relleno) y `SC.sample_photo` (dominante fuera de la franja de la piel). Lee la imagen una vez por foto
  (`measure`) y guarda lo medido en `<carpeta>/.phootflow/portrait/asistente.json` por firma de la foto.
- `advise`/`suggestions` solo proponen: Elegir (⚑), Marcar como descartada (marca −1: nunca mueve ni borra),
  Retocar (nivel del tipo de retrato), Rellenar sombras («Ajuste fotográfico») y Corregir la piel. Lo valorado por
  el fotógrafo manda: una foto con estrellas o marca no recibe sugerencias de selección, una descartada ninguna, y lo
  ya hecho (nivel de retoque, relleno) no se vuelve a proponer.
- `apply`/`apply_many` devuelven entradas de deshacer de los tres almacenes (valoración de Studio, documento de
  Edits, ajustes de Studio) y `undo` las devuelve como estaban; «No volver a sugerir» (`dismiss`) también se deshace.
- Vista: sección «Asistente» (revisar con barra y cancelar, filtrar por tipo, marcar y aceptar, no volver a sugerir,
  Ctrl+Z). En sesiones sensibles exige el permiso de IA del cliente y lo deja en el registro.

---

## 15. FASE 6 hecha (23/12/2026): entrega

- **Motor** (`portrait/delivery.py`, sin Qt): toma lo mejor acabado de cada foto (`finished`: Edits > Studio > la entrega de
  Events > el revelado de partida) y lo saca por destinos (`profiles.EXPORTS`) en `<salida>/Entrega de retrato/`, sin pisar
  nada. Un destino que necesita permiso no sale sin él. `finished` y `render(row, dest, long_side, quality)` los usa
  también CELEBRATION: `row` = {path, name, stem, session}.
- **Compartir**: el sistema común de COLLABORATION (`module_share`, `person_share`, `drive.Links`), la ventana de Compartir
  y la bandeja de respuestas. No hay galería ni enlace propios. Caduca (entrega 90 días, galería 30) y nada del cliente
  se aplica hasta que el fotógrafo lo confirma.
- **Cambio respecto a §9.5**: por el encargo del coordinador, una sesión **sensible** no usa enlace abierto. Su
  galería va solo a los correos indicados y siempre con marca; la entrega final sensible, solo a una carpeta.
- **Comp card** (`portrait/compcard.py`): A5 de dos caras como diseño editable de Graphics (sin FLOW ni `flow_merge`), PDF
  de imprenta, con el permiso «Casting y comp card». Nunca en sensibles.
- **Fuera**: el álbum. Se hace en FLOW, que PF-PHO no incluye; Portrait no lo abre por su cuenta.

## 16. FASE 7 hecha (23/12/2026): privacidad, rendimiento y Academy

- `portrait/privacy.py` + `privacy_view.py`: lo compartido (también desde otros módulos), retirar un permiso enseña lo que
  salió con él y ofrece cerrarlo, y borrar las copias con la lista exacta, a la Papelera. Nunca un original, un ZIP ni un
  archivo cambiado después. «Olvidar sus caras» y borrar el proyecto quitan de `conocidas.json` lo aprendido (§9.6).
- `library/private.py`: las carpetas de sesiones sensibles (también las de proyectos en la papelera) no salen en listas ni
  búsquedas de LIBRARY, «Recientes» ni Referencias de otros proyectos.
- **2.000 fotos** (`python tools/medir_portrait.py`): «Selección» 14 → 0,8 s, «Entrega» 2,8 → 0,9 s, filtrar < 0,1 s; las
  miniaturas se cargan al verse (`portrait/thumbs.py`).
- Guía de Academy `portrait-sesion-completa`.
- Límites: quien descargó una foto la conserva; la caducidad se aplica al abrir PhootFlow; abrir una carpeta sensible en
  Events, Studio o Edits la enseña allí (es abrirla a propósito).
