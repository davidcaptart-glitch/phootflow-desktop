# NIGHTLIFE STUDIO — auditoría y arquitectura

Estado: **fase 0 aprobada (15/12/2026), N1, N2, N3 y N4 hechas**. N1: registro del workspace con su derecho y su fila del catálogo
(WS-NIGHTLIFE: complemento de PF-PHO, incluido en PF-ALL, en el catálogo v1 y la migración 003 sin desplegar),
eventos nocturnos (`.pfnight`) con sesiones de Events enlazadas e importación de fotos por copia, y la ventana del
workspace (Panel, Evento, Fotos). N2: `night_fx` (grano común y efectos de película y óptica en Studio, §5b). N3: flash simulado, recuperación
selectiva de luces, texturas y looks nocturnos (§5c). N4: atmósfera y movimiento como capas de Edits (§5d).

Specialized Workspace para discotecas, clubs, conciertos, festivales y eventos nocturnos. No es un entorno: es
una capa de flujo de trabajo sobre EVENTS, STUDIO y EDITS (y FLOW y GRAPHICS cuando la licencia los tiene).

Filosofía: **no limpiar la noche**. El flash directo, el sobreflash, el grano, el arrastre y las sombras profundas
son decisiones creativas; ni el descarte ni la IA los tratan como defectos salvo que se pida.

---

## 1. Auditoría: lo que hay de verdad

1. **PRODUCT STUDIO y FOOD STUDIO no existen.** «Product Studio» es la fase 4 de Fashion (render 3D de prendas,
   sin empezar); FOOD es una fila de la hoja de ruta. No hay motores suyos que duplicar.
2. **El riesgo real de duplicar está dentro de PhootFlow:** tres granos y dos viñeteados distintos —
   `engine.bw_editorial` (B/N de Events), `studio_engine.effects_stage` y el ajuste `grain` de `edits_adjust` —.
   NIGHTLIFE no añade un cuarto: los unifica (N2).
3. **No existen** «Automation Engine», «Background & Scene Engine» ni «Virtual Lighting Engine» con esos
   nombres. Sus equivalentes reales: `Worker("auto")` + ajustes guardados + `ExportProgress` (automatización),
   `bokeh.py` + `masks.py` + `scene_ai` (sujeto, fondo, escena) y `relight`/`rays` de Edits (luz 2D; la luz de
   `fashion_gl` es 3D y no aplica a fotos).
4. **Licencias:** PF-PHO = `events`, `studio`, `edits`, `ai.enhance`. **Sin Flow ni Graphics.** El workspace
   exige solo Events, Studio y Edits; galerías de Flow y carteles de Graphics se ofrecen solo con su derecho.
5. **El tipo de sesión «Discoteca / noche» actual va en contra de esta filosofía:** reducción de ruido «Fuerte»,
   exigencia «Alta» con las movidas y «Mejorar con IA»; `engine.cull` descarta por «Sobreexpuesta», «Desenfocada o
   movida» y «Subexpuesta sin arreglo». El sobreflash y el arrastre intencionados acaban en `Descartadas/`. Se
   corrige con perfiles de descarte nocturnos propios (N5) **sin tocar** el tipo actual.

| Pide el encargo | Qué existe | Veredicto |
|---|---|---|
| Workspace, puerta | `workspaces/registry.py`, patrón de `tattoo/`, `Shell.borrow_view` | Reutilizar |
| Licencias | `derechos.py` (composiciones versionadas, `compatibles`), `entitlements`, migración 003, paridad con `derechos.ts` | Fila WS-NIGHTLIFE en el catálogo v1 y la 003 (hecho) |
| Importar y clasificar | `E.analyze`, `cull`, nitidez, ojos, dHash, `scene_ai` (CLIP), `styles.detect_scene`, Personas | Reutilizar; falta el descarte nocturno |
| Revelado RAW | `load_linear(rebuild_highlights)` (caras quemadas por flash), DCP, LUT | Reutilizar |
| Color nocturno | Studio: curvas, HSL, gradación sombras/luces, balance, LUT, presets | Solo presets y LUT |
| Máscaras | `masks.py`: persona/cara/piel/pelo/ropa/fondo (IA), radial, lineal, pincel, rango de luz | Reutilizar |
| Capas y composición | Motor de capas de Edits, modos de fusión, doble exposición | Reutilizar |
| Grano orgánico | 3 implementaciones de ruido gaussiano uniforme | **Nuevo**, común, sustituye a las tres |
| Flash nocturno | Solo la reconstrucción de luces quemadas | **Nuevo**, siempre presentado como simulación |
| Halation, bloom, aberración, película caducada | — | **Nuevo** |
| Luz y atmósfera | Edits: `relight`, `rays`, partículas (bokeh, destellos, polvo); `fx_engine.fbm` para humo | Reutilizar + láser, neón, niebla, focos |
| Movimiento | `bokeh.speed` (barrido protegiendo al sujeto), profundidad | Reutilizar + zoom, arrastre, estelas, ráfaga |
| Retrato nocturno | Retocar retratos, Mejorar con IA (GFPGAN), máscaras de piel | Reutilizar, intensidad baja por defecto |
| Galerías, revisión | `flow_share` (Drive: comentar, veredictos, favoritos), `flow_assets` | Reutilizar con derecho de Flow |
| Marcas de agua | — | **Nuevo** en `export_formats` (común con Events) |
| Vídeo, reels | `G.export_video`, animación GIF/WebP, presentación de Flow | Sin editor de vídeo nuevo |
| Carteles, flyers | Graphics, «Diseñar con las fotos de la sesión», plantillas | Reutilizar (PF-DES/PF-ALL) |
| Privacidad y derechos | — | **Nuevo**, local (no hay servidor de datos) |

## 2. Decisiones (aprobadas)

1. Entrada: `workspace.nightlife.access` + Events, Studio y Edits. Flow y Graphics se activan si la licencia los da.
2. Un solo grano para Studio, Edits y el B/N de Events; con las claves antiguas el resultado es idéntico.
3. Los looks son ajustes de Studio por foto (no destructivos; Events los exporta por `_events_override`).
4. Menores: marca manual por evento o foto. Sin estimar la edad con IA.
5. Interfaz: Panel, Eventos, Look, Galerías y entrega, Presets. Lo demás se abre en Studio y Edits.

## 3. Arquitectura

- `nightlife/` (como `tattoo/`): `workspace.py` (registro; sustituye la entrada planificada de
  `workspaces/catalog.py` y hereda su perfil y su esquema de configuración), `model.py` (evento, sin Qt),
  `store.py` (`workspaces.project_store.ProjectStore`) y `view.py` (`NightlifeView`).
- `workspaces/photo_sessions.py` (sin Qt, **común**: lo pueden usar Celebration, Sports o Real Estate): enlazar
  carpetas de sesión de Events, leer su recuento y copiar fotos desde una tarjeta sin tocar el origen.
- Un motor sin Qt `night_fx.py` (N2–N4) conectado como etapas de `studio_engine.render`, nunca un revelado aparte.
- Looks combinables: diccionarios parciales por grupos (flash, color, grano, atmósfera, movimiento) con la regla
  de `session_presets` (las claves que faltan no se tocan).
- Descarte nocturno: `reason` con tipo `tecnico`/`creativo`; solo lo técnico descarta.

## 4. Comercial (N1)

- Derecho `workspace.nightlife.access` y producto `WS-NIGHTLIFE` (workspace, `orden` 140, **no vendible** hasta
  que existan los looks), `requiere` Events, Studio y Edits. Compatible (opcional) con PF-PHO; incluido en PF-ALL.
- Se añade **en su sitio** a `derechos.CATALOGO_V1` y a la migración `003_catalogo.sql`, como hicieron Celebration,
  DTF y los demás workspaces: la 003 no está desplegada, así que no hace falta una 004 ni una PF-ALL v2 (lo que se
  propuso en la fase 0). Si la 003 se despliega antes que esto, habrá que pasarlo a una migración nueva con
  composición PF-ALL v2 y `Comercial.migrar_clientes`. `tests/test_derechos.py` comprueba que la 003 siembra lo
  mismo que `CATALOGO_V1` y la paridad con `derechos.ts`.
- Un token v1 (acceso completo) ya incluye el derecho nuevo (`entitlements._LEGACY` sale de `GRANTS`).
- La puerta es la común del Shell (`switch("ws:nightlife")`): sin el derecho, o sin Studio o Edits, no se entra y
  el mensaje dice dónde se contrata.

## 5. Evento nocturno (N1)

`%APPDATA%\PhootFlow\nightlife\proyectos\<id>\proyecto.pfnight` (JSON, `format` `phootflow-nightlife`, versión 1)
con el `ProjectStore` común: versiones, papelera, autoguardado y recuperación como Tattoo y DTF.

- Datos: nombre, tipo (14 de `EVENT_TYPES`), fecha y fecha de fin, recinto (nombre, sala, ubicación), promotor,
  organizador, artistas con papel (artista, DJ, grupo, presentador, actuación) y su franja, fotógrafos, horario
  (franjas con etiqueta y escenario), notas y etiquetas.
- Fotos **por referencia**: `sessions` enlaza carpetas de sesión de Events (carpeta + salida relativa, como el
  archivo `.phootflow`); nunca se copian ni se mueven al enlazarlas. Estadísticas leídas sin Qt de la caché de
  Events (`analisis.json`; conservadas y revisadas de `revision.json`, porque `keep` no va en la caché;
  `exportadas.txt`): fotos, analizadas, conservadas, revisadas, exportadas. Una carpeta que ya no existe se avisa
  y no se quita sola.
- «Importar fotos» (`model.import_photos`) **copia** desde una tarjeta o carpeta a una carpeta nueva del evento
  (nunca mueve ni borra; salta lo que ya está idéntico; RAW + JPG gemelo + XMP) y enlaza la sesión. Analizar es
  «Abrir en EVENTS» (`Shell.open_session_file`), el análisis de siempre.
- `galleries` y `deliveries` quedan en el formato (N7); `privacy` con `private` (evento privado) y `minors`
  (hay menores, marca manual) desde N1.
- `pipeline()`: Evento → Fotos → Análisis → Look → Galería → Entrega, con «no disponible» en lo que llega después.

## 5b. Grano, película y óptica (N2)

`night_fx.py` (sin Qt) es el **único grano de PhootFlow**: un generador (`pixel_noise` a resolución completa,
`cell_noise` con granos relativos a una foto de 3000 px), una respuesta por luminancia y una suma.
- Los tres granos que había se expresan con él y dan **lo mismo bit a bit** (decisión 2): `studio_classic` (Studio,
  `grain_model` «classic», el de siempre), `bw_classic` (`engine.bw_editorial`) y `cell_grain` («Granulado» de Edits,
  `edits_adjust.grain`). `tests/test_night_fx.py` los compara con copias del código anterior.
- Grano **orgánico** (`grain_model` «organic»): grano fino + racimos (`grain_clump`, misma fuerza con o sin ellos),
  tamaño y rugosidad, grano de color aparte (`grain_color`, sin tocar la luminancia), respuesta en sombras, medios y
  luces (`grain_shadows`/`grain_mids`/`grain_highlights` 0..150, parábola por los tres puntos) y por máscara de Studio
  (`grain_mask`, −1 = toda la foto). La cantidad sigue siendo `grain` (Efectos). Repetible por foto (`seed`).
- Película y óptica (`film_stage`, después del desenfoque y antes del LUT y el B/N): aberración cromática lateral
  (`chroma_ab`, rojo hacia fuera y azul hacia dentro, nada en el centro), halation (`halation`, `halation_radius`:
  halo rojo anaranjado alrededor de las luces, más fuera que encima), bloom (`bloom`, `bloom_radius`: resplandor del
  color de la propia luz, en trama) —ambos desde `glow_threshold`, medido con el canal más alto para que un neón o un
  láser cuenten como luz fuerte— y película caducada (`film_age`: negros velados, dominante, menos saturación, velo
  desigual). Los resplandores se calculan a ≤ 1024 px (`GLOW_SIDE`) y se amplían.
- Studio: `DEFAULTS` incluye `night_fx.DEFAULTS` (todo a 0 / «classic»: un ajuste de antes de N2 se revela igual);
  sección «Grano y película» en la pestaña Detalle (`_build_film`/`_sync_film_ui`); estas claves no repiten
  «Mejorar con IA» (`_AI_AFTER`) y se propagan con el grupo «Efectos» (`propagate.py`).

## 5c. Flash, luces, texturas y looks (N3)

- **Flash simulado** (`night_fx.flash`, siempre presentado como simulación): 7 modos (`FLASH_MODES`: directo en
  cámara, frontal suave, lateral, rebotado, sobreflash, compacta, snapshot) con sus parámetros en `_FLASH`. Va sobre
  el RGB lineal **antes del tono** (`flash_stage` en `studio_engine.render`): lo que pasa de 1 lo quema la curva como
  en una foto real. El sujeto sale de `bokeh.subject_lowres` (persona con IA o lo que destaca; la misma caché que el
  desenfoque) sobre una vista con la exposición subida (`_detect_view`: la noche sin revelar engaña al detector), y la
  caída del fondo de `bokeh.depth_map` (`flash_light`: luz = (0,25/profundidad)^caída, 1 en el plano del sujeto). El
  flash aplana el sombreado ambiente **solo en el sujeto**, baja la luz ambiente, arroja una sombra (el sujeto
  desplazado y desenfocado, nunca sobre él; dura en directo y compacta, ninguna en rebotado), tiene cono (viñeta) y
  color (`flash_temp`, tinte propio del modo), y deja encendidos los focos. Ajustes: `flash_mode`, `flash`,
  `flash_falloff`, `flash_shadow`, `flash_angle`, `flash_temp`. Luz y sombra se calculan a ≤ 768 px.
- **Recuperar luces del sujeto** (`recover_highlights`, `hl_recover`): hombro suave en el canal más alto (conserva
  el color) solo dentro del sujeto y nunca en fuentes de luz pequeñas y brillantes fuera de él (focos, láseres).
- **8 texturas** (`TEXTURES`, `film_texture` + `film_texture_amount`, después del grano): polvo de escáner, arañazos,
  fuga de luz, película quemada (sobreexpuesta, no tostada), papel de copia, desgaste, vídeo VHS y fotocopia de
  flyer. Ruido de `fx_engine` (fbm, trama, borde quemado, papel); los campos suaves se calculan a ≤ 1024 px
  (`_field`). Repetibles por foto.
- **Looks** (`night_looks.py`, sin Qt): 12 colores (`COLORS`) y 15 presets (`PRESETS`) como ajustes parciales de
  Studio. Combinables por grupos (`GROUPS`: flash, color, tono, grano, película, textura): un look solo trae los
  grupos que usa, pero cada uno completo (`group_values`), así que un color después de otro no deja restos y no quita
  el flash; nunca tocan exposición, recorte, valoración ni máscaras.
- Studio: la sección «Flash, grano y película» (Detalle) añade el modo de flash, sus reguladores y la textura;
  presets «Noche» y «Noche · Color» en la lista y en el desplegable. La página «Look nocturno» del workspace sigue
  sin activar: se hará sobre el kit común de vistas (`workspaces/view_kit.py`) cuando esté.
- Coste a 26 MP (exportar): flash ≈ 3,8 s, recuperar ≈ 3,7 s, texturas 1,8–6 s; en la vista de 2048 px, una
  fracción.

## 5d. Atmósfera y movimiento (N4)

Lo que se **añade** a la foto (luz que no estaba, movimiento) va en **capas de Edits**, no en el revelado de
Studio: se ven, se ocultan, llevan máscara y opacidad de capa y se deshacen como cualquier otra. Motor sin Qt
`night_atmos.py`; páginas de propiedades y menús en `night_atmos_ui.py`; enganche puntual en `edits_engine`
(tipos `atmosphere` y `motion` en `KINDS` y `PIXEL_ORDER`, valores de `new_layer`, `apply_pixel_layer`) y en
`edits.py` (`NAU.build`, `NAU.load`, `NAU.fill_menu` en Capa › Nueva capa y en el botón ＋).

- Todo en luz lineal (tablas de 65 536 valores para sRGB ↔ lineal, error < 2·10⁻⁵) y vuelta a sRGB; los campos
  de luz se calculan a ≤ 2048 px (`WORK_SIDE`) o ≤ 1024 px (`SOFT_SIDE`, humo y resplandores) y se amplían.
- **Protección**: `protect` (0..100) × el sujeto (`bokeh.subject_lowres`) y, con `faces` (por defecto sí), las caras de
  YuNet (`engine.faces_raw_shared`, elipses) siempre. La protección se aplica al campo de luz (un canal) antes de
  sumarlo: lo protegido queda como estaba.
- **Atmósfera** (`atmo`): `laser` (haces desde un emisor `x`, `y`, `angle`, `spread`, `count`, grosor `size`, color;
  cada haz es una línea dibujada por tramos que se apaga con la distancia y se desenfoca —mismo perfil gaussiano
  que la distancia a la recta—, con núcleo blanco y punteado por el humo), `neon` (solo desde luces saturadas y
  brillantes: resplandor a varias escalas + baño de color; una imagen gris no cambia), `haze` (humo o niebla con
  `fbm`, más denso lejos del sujeto con `bokeh.depth_map` y teñido por las luces de la escena; baja el contraste) y
  `spot` (conos de foco con su caída). 8 looks en `PRESETS` (verde de club, rojo cruzado, azul desde el escenario,
  neón que desborda, humo de pista, niebla cálida de concierto, focos blancos, focos de colores); cada tipo dice qué
  reguladores usa (`ATMOS_CTRLS`) y la página solo enseña esos.
- **Movimiento** (`motion`): `zoom` (explosión hacia `x`, `y`), `drag` (arrastre de cámara con el flash: fondo
  barrido y las luces largas también por encima del sujeto, que queda nítido), `trails` (estelas de las luces por
  encima de `threshold`, máscara por el canal más alto: conservan su color), `ghosts` (copias del sujeto detrás de
  la dirección del movimiento, la cara nunca) y `burst` (ráfaga: otras fotos alineadas con `stack.align` y
  combinadas en media o aclarar, `burst_blend`; caché de los fotogramas alineados; las que no se alinean se saltan).
- Coste a 26 MP (exportar): atmósfera 3–5 s, movimiento 4–8 s; en la vista de Edits, menos de 1 s.
- Pendiente de N6/N7: proponer la atmósfera desde la página «Look nocturno» del workspace; en Events, por ahora no.

## 5 bis. Descarte, entrega y privacidad (N5, N7 y N8; lámina aprobada, D-331)

Las páginas comparten las fotos (`nightlife/hub.py`): `nightlife/photos.py` lee la caché de Events sin tocarla, en un hilo.

- **Descarte** (`cull.py`, `cull_view.py`). Se parte de lo que Events quitaría y se mira otra vez: flash directo (quemada, no del
  todo, con gente o fondo negro), movimiento (rastro en una dirección, por tensor de estructura, o exposición larga, y alguien
  reconocible) y oscuridad (hay silueta o luz). En la duda se queda: «Dudosa». Se propone fuera lo que no tiene nada nítido, lo
  quemado del todo, lo negro, los ojos cerrados (en concierto y festival, dudosa) y las repetidas. En «Prensa» el movimiento no
  vale. Lo medido va en `<salida>/.phootflow/noche.json`. «Aceptar la propuesta…» escribe `revision.json` solo en las fotos que
  nadie revisó a mano y guarda cómo estaban (`noche_antes.json`) para deshacer; si Events tiene la sesión abierta, guarda antes
  lo suyo y la relee. Los umbrales están ajustados con imágenes sintéticas: **falta verlos con noches reales**.
- **Galería y Entrega** (`delivery.py`, `share_view.py`). Una por persona: promotora y añadidos = las elegidas (★/⚑); sala = sin
  primeros planos; artista = las de su franja (la noche va de mediodía a mediodía; sin hora de fin, hasta el siguiente de su
  escenario), **sin caras**. Dos o más primeros planos en la franja de un artista = por revisar, y no se envía hasta decidir.
  Envío con `module_share` o `person_share`; medidas y acabado, `workspaces/photo_delivery.py` (común con PORTRAIT y
  CELEBRATION). «Las que eligió» = lo confirmado de la galería de esa persona. Prensa: 3000 px y crédito EXIF + XMP dentro del
  JPG. Evento privado: solo por correo y con marca, y la entrega final se queda en una carpeta.
- **Privacidad** (`privacy.py`, `privacy_view.py`). `retire` marca antes de nada, saca las fotos de los enlaces del evento
  (`remove_sources`), manda a la Papelera solo copias propias sin cambiar y deja en `pending` lo que Drive no permitió (se
  reintenta al entrar). Lo compartido desde otro sitio se dice, no se toca. Ctrl+Z y volver a una versión no cambian lo ya
  ocurrido (`NM.HAPPENED`). Registro solo de añadir en `registro.jsonl`, con PDF.
- **Repaso de cierre** (`docs/nightlife_cierre.md`, `tests/test_nightlife_recorrido.py`). Carpeta movida: `NM.moved_session` +
  `photo_delivery.moved`; quitar y volver a enlazar recupera el id (`doc["unlinked"]`), así que lo retirado no vuelve. `NP.lost` =
  falta una carpeta: no se envía, prepara ni quita nada. `ND.exposed` = compartido que ya no debería estar; `ND.edited` = editadas
  tras enviarlas; repetir una entrega conserva los números y lleva a la Papelera las copias propias que ya no van.
- **2.000 fotos** (`python tools/medir_noche.py 2000`): descarte 2,3 s la primera vez y 1 s después; el resto, menos de 0,5 s.

## 6. Roadmap

| Fase | Contenido | Estado |
|---|---|---|
| N1 | Registro, derecho, catálogo v1 + 003; eventos, sesiones (`photo_sessions`), importación; Panel, Evento y Fotos; 18 pruebas en `tests/test_nightlife.py` y bloque del selftest | **Hecha** |
| N2 | `night_fx`: grano orgánico (tamaño, racimos, luminancia/color, respuesta en sombras/medios/luces, por máscara), halation, bloom, aberración cromática, película caducada; los tres granos unificados e idénticos; sección «Grano y película» de Studio; 20 pruebas en `tests/test_night_fx.py` | **Hecha** |
| N3 | Flash simulado (directo, frontal, lateral, rebotado, sobreflash, compacta, snapshot; caída con la máscara de persona y `depth_map`), recuperación selectiva de luces; 8 texturas, 12 colores, 15 presets (`night_looks`); en Studio; 33 pruebas en `tests/test_night_fx.py` | **Hecha** |
| N4 | Atmósfera (capas de Edits: láser, neón, niebla/humo, focos; 8 looks) y movimiento (zoom, arrastre, estelas, fantasmas, ráfaga alineada) protegiendo sujeto y caras (`night_atmos`, `night_atmos_ui`); 21 pruebas en `tests/test_night_atmos.py` | **Hecha** |
| N5 | Descarte nocturno técnico/creativo, control de calidad, presets de concierto por género | **Hecha** (§5 bis) salvo los presets por género |
| N6 | Asistente: CLIP (escenario, DJ, público, club), similares, propuestas de look con intensidad, variantes. Nada generativo | Motor de looks e intensidad **hecho** (`nightlife/looks.py`, `tests/test_nightlife_looks.py`); falta la pantalla (espera lámina) y proponer |
| N7 | Galerías y entrega: marcas de agua, perfiles de entrega (promotor, sala, artista), por artista con Personas, Drive directo con PF-PHO y Flow si está | **Hecha** (§5 bis); el artista, por su hora y no con Personas |
| N8 | Privacidad: galería privada/pública, retiradas (excluye a una persona en todas las entregas), menores, consentimientos, registro local | **Hecha** (§5 bis) |
| N9 | Flyers, recaps y reels con plantillas de Graphics y su vídeo; recetas de automatización | — |

Los criterios de aceptación de la primera versión se cumplen con N1 + N2 + N3 + N4 + N7 mínima.
