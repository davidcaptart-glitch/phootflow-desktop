# Pendientes para dar por terminados Events, Studio, Edits y Graphics

Auditoría de solo lectura del 16-12-2026 (rama `main`, árbol con cambios de otras sesiones sin confirmar). No cuenta
la distribución visual de cada ventana («Mezcla», `docs/estilo_comun.md`) ni nada de los workspaces.
Tamaño: S = menos de medio día, M = 1–3 días, L = más. Prioridad: **B** = bloquea el uso real, **M** = mejora,
**O** = opcional. Tipo: **Mot** = motor, **UI** = interfaz.

> Filas D9, G9, S12 y E9 son «por medir», no fallos conocidos.

## 0. Cómo se ha hecho y lo que hay que saber antes

- Fuentes: `CLAUDE.md` (párrafo y «Estado» de cada módulo), `docs/` (`estilo_comun.md`, `retoques_whitewall.md`,
  `enfocar_ia.md`, `hoja_de_ruta/*`), `TODO/FIXME` y textos como «aún no / próximamente» en el código, funciones
  públicas que nadie llama y las pruebas.
- **Hallazgo general: no hay deuda marcada en el código.** Ni un `TODO`/`FIXME` en los 4 módulos. Lo pendiente está
  en `CLAUDE.md` («Sin probar», «por afinar») y en huecos frente a las herramientas de referencia, no escritos en
  ningún sitio. Por eso la prioridad «bloquea» queda casi vacía: **los 4 módulos ya se usan de verdad**.
- **Pruebas** (`python -m unittest discover -s tests`, 1507 pruebas, 368 s): 1506 bien, 8 omitidas, **1 fallo**:
  `test_celebration.TestConsentimientos.test_flujo` (`tests/test_celebration.py:276`, espera `unavailable` y da
  `todo`); es de CELEBRATION, no de estos módulos. `test_all` (67), `test_edits_tools`, `test_graphics_*`,
  `test_masks`, `test_people`, `test_session_*`, `test_smartcrop`, `test_crop`, `test_events_layout`,
  `test_studio_*` pasan. Durante la auditoría `test_studio_layout.test_edits_keeps_its_sliders` falló
  (`edits_layout.EditsBar` no es `studio.SliderRow`, `tests/test_studio_layout.py:75`) mientras la sesión de diseño
  tenía `edits_layout.py` a medias; ya pasa en la suite completa.
- No se ha ejecutado `python app.py --selftest`: según otra sesión falla en el chequeo de ENGRAVING solo con ficheros
  sin confirmar (no es de estos módulos).
- **Los 4 módulos son monolitos de interfaz** (`app.py` 4249 líneas, `graphics.py` 5687, `edits.py` 3986,
  `studio.py` 2955). Dos sesiones no pueden tocar el mismo archivo a la vez; ver el reparto al final.

### Diagnóstico: `test_all.Graphics.test_templates_fit_long_texts_without_overlap` (arreglado con `tests/_qt_env.py`)

Falla según qué pruebas se importen antes. **Reproducido:**

```
python -m unittest tests.test_vector_raster tests.test_all.Graphics.test_templates_fit_long_texts_without_overlap   -> FAILED
QT_QPA_PLATFORM=offscreen python -m unittest <esa prueba>                                                              -> FAILED
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=C:/Windows/Fonts python -m unittest <esa prueba>                             -> OK
python -m unittest <esa prueba>   (plataforma por defecto, con las fuentes de Windows)                                -> OK
python -m unittest discover -s tests                                                                                   -> OK
```

Error: `257.6 not less than or equal to 140.9 : Cumpleaños infantil: …` (el texto mide casi el doble del hueco).

**Causa:** `G.fit_text` (`graphics_engine.py:543`) mide con `QFontMetricsF`/`QTextLayout` (`_text_layout`,
`graphics_engine.py:1842`) y la fuente de cada plantilla (Georgia, Segoe UI…; `text_font`, `graphics_engine.py:1701`).
Con la plataforma Qt `offscreen` o `minimal` **sin `QT_QPA_FONTDIR`** Qt no tiene fuentes del sistema y usa una de
respaldo mucho más ancha, así que el texto no cabe ni bajando al 15 % del tamaño. La prueba no fija la plataforma ni
las fuentes: usa la del primer módulo de pruebas que se importe. 19 archivos de prueba hacen
`setdefault("QT_QPA_PLATFORM", "offscreen")` sin poner `QT_QPA_FONTDIR` (`test_vector_raster`, `test_academy_*`,
`test_actions`, `test_brand_*` salvo uno, `test_celebration`, `test_engraving`, `test_night_*`, `test_portrait`,
`test_product`…), y otros 19 sí lo ponen. Con `discover` se importan todos antes de crear el `QApplication` y el
orden alfabético deja el `FONTDIR` puesto; si se lanzan solo algunos, depende. Es un fallo de la **prueba/entorno**,
no del motor (con fuentes reales cabe). Arreglo posible: un `tests/_qt_env.py` común (plataforma + `FONTDIR`) que
importen todos, o que la prueba lo ponga en su `setUpClass`. Tamaño S.

---

## 1. EVENTS (`engine.py`, `app.py` `Main`, `session_setup*.py`, `progress_panel.py`, `people*.py`, `review.py`, `smartcrop.py`)

Estado: producción, uso real de David. Todas las pruebas de Events pasan.

| # | Qué falta | Dónde | Tam. | Tipo | Prior. |
|---|---|---|---|---|---|
| E1 | ✅ **Hecho** (sesión A): `python tools/bench_sesion.py` (sintéticas; `--n 10000 --export 30 --zip`) y `tests/test_events_bench.py` (`PHOOTFLOW_SLOW=1` = 2000). Durante el análisis solo se añade lo nuevo a `analisis.parcial.jsonl` (`save_session(partial=True)`; el completo al acabar) y reanudar lista las carpetas una vez en lugar de un `exists` por miniatura. **10 000 fotos de 2400 px, 3 hilos, sin problemas** (pico 1,7 GB): analizar 0,55 s/foto (200 guardados intermedios = 15 s en total), analisis.json 44,7 MB en 2,4 s, tipo/recorte/selección 50 s, reanudar 32 s de caché + 51 s de selección y revisión, exportar 0,8 s/foto (≈1,8 h las 8324 conservadas; reanudar no rehace nada), ZIP de las conservadas 158 s **medido aún con deflate** (desde 67425ca, RAW y JPG sin comprimir: ≈10 veces más rápido), rejilla de 10 000 la peor pantalla 60 ms, vista previa 306 ms, revisión 56 ms. 2000 fotos: 0,84 s/foto, pico 2 GB. Mejorable: leer los 45 MB al reanudar y seleccionar | `CLAUDE.md` «Estado»; `engine.py` `analyze`/`export_many`, `app.py` rejilla | M | Mot + UI | **B** |
| E2 | 🟡 **Preparado** (sesión A): `python tools/probar_drive.py --carpeta <id o enlace de una carpeta de prueba>` hace lo de `Worker.upload` con fotos sintéticas (carpetas, ZIP, enlace, metadatos, descarga con SHA-256; `--mb` tamaño del ZIP, `--borrar` lo manda a la papelera de Drive al acabar). Falta que David lo pase con su cuenta. Antes: **Drive con cuenta real sin probar** (subida del ZIP, `Worker.upload`; el `SCOPE` es `drive` completo, el paso a `drive.file` lo decide David) | `app.py:419`, `drive.py:24`, `drive.py:211`; `CLAUDE.md` «Estado» | M | Mot | **B** (si se usa Drive) |
| E3 | ✅ **Hecho** (sesión A): `actions/events.py` (20 acciones, las teclas de antes) + `events_actions.py` (`attach(main)` en `Main.__init__`): teclas, Ctrl+K y recetas desde el registro; `tests/test_events_actions.py`. Antes: **Ctrl+K y el panel «¿Cómo editar?» no pasan por el registro común de acciones**: solo Graphics y Vector tienen `actions/<entorno>.py`; Events sigue con tuplas (`app.py:3166` y vecinas) | `actions/` (no existe `events.py`), `app.py` `command_palette` | M | UI | M |
| E4 | 🟡 **Motor hecho** (sesión A): el Exportar del carril en Events ya llama a `start_export`; para la ventana común, `events_export_visible.exporter(main)` es el exportador de «events» de `export_visible` (la foto del panel o la elegida; JPG = copia del JPG de Entrega si existe, si no revelado como `engine.export` y recortado al formato sugerido; PNG, TIFF 16 bits, WebP; nunca escribe en la sesión). Falta enchufarlo cuando el diseño haga la ventana «Exportar lo que ves» (`tests/test_events_export_visible.py`). Antes: **Exportar del carril no tiene ventana común**: Events llama a `start_export`; el aviso «Llegará con la ventana común “Exportar lo que ves”» queda para módulos sin exportar | `app.py:3391-3411`, `app.py:2530` | S | UI | M (la lleva el diseño, solo enchufar) |
| E5 | **Pelos sueltos y quitar elementos (grafiti, cubo): solo manuales/parciales**; en lote (`E.portrait_fx`) no hay retoque de pelo ni de objetos | `docs/retoques_whitewall.md` filas 8 y 17; `engine.py` `portrait_fx` | L | Mot | O |
| E6 | ✅ **Hecho** (sesión A): regla de sesión «Ojeras» No/Suave/Normal/Fuerte (`E.UNDEREYE_LEVELS`, `Settings.undereye`, clave `undereye`), chips en «¿Cómo editar?» con «Retocar retratos»; «Normal» = lo de antes (30). **Ojeras en lote** (fila 14, «Parcial»): la media luna `undereye` existe en Edits (`PORTRAIT_OLD`) pero Events no la expone como regla de sesión | `docs/retoques_whitewall.md` fila 14, `engine.py` `portrait_fx`, `session_setup.py` | S | Mot + UI | O |
| E7 | ✅ **Hecho** (sesión A): `camera_profile_for` usa `camera_of` + `camera_style` (lo que dice CLAUDE.md); fuera `plan_crops`/`SUBJECT_MIN_AREA` (su prueba pasa a `test_smartcrop` con `SC.plan`) y `ReviewDialog.current_index`. **Funciones de motor que nadie llama**: `engine.camera_style` (`engine.py:437`, CLAUDE.md dice que lo usa `dcp.AUTO`, pero `dcp` consulta `_camera_info` directo: comprobar y unir o quitar la línea del doc), `engine.plan_crops` (`engine.py:1063`, solo pruebas; lo sustituye `smartcrop`), `review.current_index` (`review.py:1257`) | los de la izquierda | S | Mot | O (limpieza) |
| E8 | **Carpeta `Main` monolítica** (4249 líneas, mezcla ventana, `Worker`, `Shell`): partir el `Shell` y los menús a otros archivos antes de que dos sesiones lo editen a la vez | `app.py` | L | UI | M |
| E9 | 🟡 **Preparado** (sesión A): `python tools/probar_nef.py <carpeta con NEF/ARW>` (copia a una carpeta temporal y dice si LibRaw lo lee, si hay JPEG incrustado, si el DNG Converter lo convierte, estilo y perfil de cámara, análisis y exportación; `--sin-dng` simula no tenerlo); el error ya no pide instalar el conversor si está y no pudo. Falta que David lo pase con un NEF «HE» de verdad. Antes: NEF «HE»/cámaras nuevas dependen de tener el Adobe DNG Converter; sin él solo JPEG incrustado y aviso (ya avisa). Probar con un NEF de verdad en el PC de David | `engine.py:356`, `app.py:2791` `_warn_dng` | S | Mot | M |
| E10 | Biometría apagada por defecto; falta probarla con consentimiento real y una sesión de familia (SFace, `Known`) | `people.py`, `people_ui.py`, `CLAUDE.md` Personas | M | Mot | O |

## 2. STUDIO (`studio.py`, `studio_engine.py`, `masks.py`, `cropview.py`)

Estado: «primera versión; fórmulas propias, por afinar con las de LightCraft» (`CLAUDE.md` «Estado»). Sin errores en pruebas.
**Nota:** la sesión de diseño ya rehízo la ventana (43b0927); los puntos de abajo son de comportamiento.

| # | Qué falta | Dónde | Tam. | Tipo | Prior. |
|---|---|---|---|---|---|
| S1 | ✅ **Hecho** (sesión B; resultado y cambios de aspecto en «S1 — resultado», abajo). **Afinar el revelado contra LightCraft** (exposición, contraste, sombras/luces, claridad, textura, dehaze, color): comparar con LightCraft (`crates/pipeline`, Apache-2.0) y ajustar fórmulas con fotos de David | `studio_engine.py` `tone_stage`, `detail_stage`; `tools/medir_studio.py`; `tests/test_studio_develop.py` | L | Mot | **B** (es lo que más se nota) |
| S2 | ✅ **Hecho** (sesión B): curva de puntos maestra (conserva el tono) y por canal, editor en «Curva tonal», `tests/test_studio_curves.py`. Antes: **Sin curva tonal de puntos ni curvas por canal**: solo 4 deslizadores paramétricos (`curve_*`) | `studio_engine.py:41-44`, `studio.py` panel «Curva tonal» | M | Mot + UI | M |
| S3 | ✅ **Hecho** (sesión B): Vertical, Horizontal, Distorsión, Aspecto, Escala, Desplazamiento X/Y y Upright con `perspective.py`; `tests/test_studio_geometry.py`. El zoom de la revisión de Events usa ya el revelado de Studio con su geometría (`SE.zone` en `review.py`, `tests/test_review_studio_zoom.py`). Antes: **Geometría solo con «Enderezar»**: faltan perspectiva vertical/horizontal, aspecto, escala y desplazamiento (en Edits existe `quad`/Ctrl+T, `perspective.py` ya es común) | `studio_engine.py:57-59`, `studio.py:1313-1405` (Nivel/Auto) | M | Mot + UI | M |
| S4 | ✅ **Hecho** (sesión B; sin bases de datos de terceros: lensfun lo decide David): corrección manual —viñeteo de la lente y aberración cromática con medida automática— en `lens.py` (`tests/test_studio_lens.py`); perfiles .lcp de Adobe instalados (`tests/test_studio_lcp.py`), y el perfil que trae el propio DNG (opcodes WarpRectilinear y FixVignetteRadial, `tests/test_studio_dng_lens.py`). Antes: **Sin corrección de lente** (distorsión, viñeteo, aberración cromática de lente) ni perfiles de lente | no existe; `night_fx.chroma_ab` es un efecto, no una corrección | L | Mot | M |
| S5 | ✅ **Hecho** (sesión B): sección «Calibración de cámara» (matiz de las sombras y tono/saturación de los primarios rojo, verde y azul, `SE.calibration_matrix`/`calibration_stage` tras el balance de blancos), importada de Lightroom y en el grupo de color de `propagate`; `tests/test_studio_calibration.py`. Antes: **Sin calibración de cámara** (primarios RGB) | no existe | S | Mot + UI | O |
| S6 | ✅ **Hecho** (sesión B): instantáneas con nombre y copias virtuales (`tests/test_studio_snapshots.py`) y encuesta: las elegidas a la vez, cada una con su revelado (N, `survey.py`, `tests/test_studio_survey.py`). Antes: **Sin instantáneas por foto, copias virtuales ni «comparar/encuesta» multi-foto** (hay historial, antes/después y `compare.py` solo para la revisión) | `studio.py:2572` `undo`; `compare.py` | M | UI | M |
| S7 | ✅ **Hecho** (sesión B): prueba de color con cualquier perfil ICC de salida (`softproof.py`: intención, punto negro, papel y tinta, aviso de fuera de gama; botón «Prueba» de la barra), solo en la vista; `tests/test_studio_softproof.py`. Espacio de trabajo amplio (decisión de David «B»): cada foto elige sRGB, P3, Adobe RGB, Rec.2020 o ProPhoto (`color_spaces.py`), carga sin recortar solo en Studio (`load_linear(clip=False)`; Events igual, bit a bit), exporta JPG o TIFF de 16 bits con el ICC del espacio de salida; Ajustes › Color; `tests/test_studio_wide.py`. Antes: **Sin prueba de color (soft-proof)** ni espacio de trabajo elegible | no existe | M | Mot | O |
| S8 | ✅ **Hecho** (sesión B): «Combinar en HDR…» y «Combinar en panorama…» con las fotos elegidas en la tira (clic derecho y Ctrl+K), `studio_merge.py` sobre `stack.hdr` y el motor común nuevo `panorama.py` (registro con el Stitcher de OpenCV, composición propia en lineal float con ganancias por solape y recorte sin bordes); TIFF de 16 bits nuevo junto a las originales (`tests/test_studio_merge.py`). Antes: **Sin HDR ni panorama** (existen en Real Estate como `stack.py`; Studio podría usarlos) | `stack.py`, `realestate/process.py` | M | Mot + UI | O |
| S9 | ✅ **Hecho** (sesión B): curvas de puntos (`ToneCurvePV2012*`), Detalle/Máscara de la nitidez, temperatura y matiz absolutos (`wb_abs.py`, desde la luz de la toma) y máscaras graduadas, radiales, de sujeto y de cielo (`lr_masks.py`; pinceladas y rangos se cuentan como ignorados); `tests/test_studio_lightroom.py`. El grupo de luz de `propagate.py` ya llevaba `SE.CURVE_KEYS`; el de color lleva ahora `wb_k`/`wb_tint`. Antes: **Importar presets de Lightroom: lo que no tiene equivalente se descarta** (temperatura absoluta, curvas de puntos, máscaras); si se hace S2, ampliar `lightroom_to_settings` | `studio_engine.py:797-823` | S | Mot | O |
| S10 | ✅ **Hecho** (sesión B): quitados. Antes: **Marco de recorte: `CropView.set_target` y `rotating` no los llama nadie** (restos de una primera versión del enderezado) | `cropview.py:157`, `cropview.py:165` | S | UI | O (limpieza) |
| S11 | ✅ **Hecho** (sesión B): `actions/studio.py` + `studio_actions.py`, teclas desde el registro, Ctrl+K y recetas; `tests/test_studio_actions.py`. Antes: **Los ajustes de Studio no pasan por el registro común de acciones** (teclas y menús con tuplas) | `studio.py` atajos (`QShortcut`), `actions/` | M | UI | M |
| S12 | ✅ **Medido** (sesión B, `python tools/medir_exportar_studio.py`: TIFF sintético de 16 bits por proceso, pico de memoria de Windows). Exportar ×1: 12 MP 3,3 GB, 26 MP 6,6 GB (≈ 250 B por píxel; 61 MP ≈ 15 GB). ×2 con IA: 3 MP 1,7 GB, 6 MP 2,9 GB; lo que más pesaba era `fx_engine._esrgan_x4`, que guardaba la salida ×4 entera en float32 (26 MP ≈ 5 GB, 61 MP ≈ 11,7 GB solo ahí). Arreglado: cada bloque se reduce al vuelo (`_tile_scale`, igual que antes a < 1e-5) y el pico ×2 con IA baja a 1,1 GB con 3 MP, 1,8 GB con 6 MP y 3,3 GB con 12 MP (lo mismo que ×1: ya no manda la ampliación). Studio solo exporta JPEG: «16 bits» = la entrada. Antes: **Exportar de Studio ×2 con IA y 16 bits sin medir en archivos grandes** (memoria con 26–61 MP) | `studio.py:2845` `export_dialog`, `fx_engine.upscale` | S | Mot | M |

### S1 — resultado (16-12-2026)

Comparado con LightCraft de hoy (`crates/pipeline` + `craft-libs/crates/develop`, MIT o Apache-2.0; el port de la
0.4.0 era de una versión anterior). El color (OkLCh, HSL, intensidad, saturación, gradación) y la curva base genérica
ya eran los suyos y siguen igual. Lo adoptado, citado en el código:

- **Orden del proceso V8**: BB → ruido de luminancia → exposición → neblina → tono local en luminancia log → curva.
- **Neblina**: velo limitado al propio píxel, aire del canal oscuro (percentil 99,5), 0,95; la negativa añade velo
  hacia el aire (antes, una mezcla lineal).
- **Base de altas luces/sombras** sin el detalle más fino que 0,15 % del lado largo (antes, mediana fija de 3 px).
- **Claridad** (±2,5 EV, peso de medios tonos gaussiano centrado en el gris) y **textura** (domada en bordes fuertes;
  la negativa al 67 %, medido por ellos contra Lightroom).
- **Nitidez de Lightroom** en log: Cantidad/150 × 7, Radio en píxeles del original, **Detalle** (`sharpen_detail`,
  25) y **Máscara** (`sharpen_mask`, 0), nuevos en el panel y en los presets de Lightroom (`SharpenDetail`,
  `SharpenEdgeMasking`).
- **Ruido de luminancia**: filtro guiado de la luminancia log en lineal (antes NLM sobre sRGB).
- **Escala**: nitidez y ruido en píxeles del original (`render(…, native=)`), la vista reducida se parece a la
  exportación reducida. **Foto ya revelada** (JPEG, PNG, TIFF): curva que no la cambia en neutro y hombro de la
  exposición (proceso V22). **Viñeta** en lineal (aclarar va hacia blanco). **Fuera de gama**: hacia la luminancia.
- No adoptado: su ruido de color simple (desenfoque de la cromaticidad) deja más ruido que nuestro bilateral (PSNR
  31,5 frente a 38,4 dB); se queda el bilateral, con el radio en píxeles del original. Su ruido de color bueno
  (`nrc_joint`) queda para otra vez.

Medidas (`python tools/medir_studio.py`, sintéticas; antes → después):

| Medida | Antes | Después |
|---|---|---|
| Nitidez 40 a 24 MP: halo (anchura · altura) | 9 px · 0,041 | 3 px · 0,020 |
| Nitidez 40 a 24 MP: realce del detalle fino | ×1,44 | ×1,41 |
| Vista ÷ exportación reducida: nitidez · ruido de luminancia · ruido de color | 0,10 · 1,30 · 1,33 | 1,48 · 0,71 · 0,93 |
| Ruido de luminancia 80: detalle conservado (correlación) | 0,923 | 0,977 |
| Ruido l50 + c50: PSNR | 43,3 dB | 40,6 dB |
| Saturación +50: desvío de tono de la carta | 2,6° | 1,2° |
| Neblina +100: contraste recuperado | 0,374 | 0,389 |
| Claridad ±100: halo junto a un borde fuerte | 0,033 / 0,040 | 0,044 / 0,056 |
| JPEG en neutro: diferencia con el original | curva base (+0,35) | < 0,0001 |
| JPEG a +1 EV: quemado | 22 % | 1,4 % |

**Cambia el aspecto por defecto** de los ajustes que ya había (una foto ya editada en Studio se verá algo distinta):
la nitidez por defecto (40) ahora se ve igual en la vista que al exportar, con menos halo; los JPEG/PNG/TIFF ya no
llevan la curva base de los RAW (en neutro se ven como son); claridad y textura positivas realzan algo más (≈ +10 %)
y con un poco más de halo, la textura negativa suaviza menos; la neblina negativa añade velo en vez de bajar el
contraste; la viñeta positiva va hacia blanco sin quemar; el ruido de luminancia suaviza menos la textura con valores
altos. Edits y Events, al llamar a `SE.render` sin `display`/`native`, siguen revelando los JPEG con la curva de RAW.

## 3. EDITS (`edits.py`, `edits_engine.py`, `edits_ui.py`, `edits_adjust.py`)

Estado: funcional y el más ancho en herramientas; `test_edits_tools` y `test_all.Edits` pasan.
La sesión de diseño tiene Edits como la siguiente ventana a rehacer (`edits_layout.py`, sin confirmar).

| # | Qué falta | Dónde | Tam. | Tipo | Prior. |
|---|---|---|---|---|---|
| D1 | ✅ **Hecho** (sesión C): modo «Pelos sueltos» del Corrector (J): solo las líneas finas dentro del trazo (black-hat/top-hat × alargadas, sin la melena de MediaPipe), relleno con `cv2.inpaint`; `tests/test_edits_hairs.py`. Antes: **Pincel «Pelos sueltos»** propuesto en el informe y no hecho (fila 8) | `docs/retoques_whitewall.md` fila 8; no hay código | M | Mot + UI | M |
| D2 | ✅ **Hecho** (`edits_remove.py`: Edición › «Quitar con un clic…», zona propuesta, LaMa en capa nueva). Antes: **Quitar elementos grandes con relleno generativo**: el relleno usa LaMa (`_apply_lama`), pero no hay «selección → quitar» de un clic con sugerencia de zona (fila 17 «Parcial») | `edits_engine.py` (`_apply_lama`, `heal`), `docs/retoques_whitewall.md` fila 17 | M | Mot + UI | O |
| D3 | ✅ **Hecho** (`edits_smart.py`: imagen enlazada a su original con «Actualizar»; ajustes de capa guardados y aplicados a otras fotos). Antes: **Sin objetos inteligentes** (capa que mantiene la foto original enlazada) ni ajustes de capa reutilizables entre fotos; `propagate.py` solo copia a Events | `edits_engine.py` `KINDS` (línea 66), `propagate.py` | L | Mot | O |
| D4 | ✅ **Hecho** (`edits_text.py`: tramos con formato de Graphics y texto curvado en arco con `vector_textpath`). Antes: **Sin texto en trazado ni texto enriquecido** (Graphics y Vector sí): la capa `text` es de una fuente y un tamaño | `edits_engine.py` KINDS `text`, `graphics_richtext_ui.py` (para reutilizar) | M | Mot + UI | O |
| D6 | ✅ **Hecho** (sesión C, 0f17f2e; también `_warp_rgba`). Antes: **Función sin uso**: `edits_engine.layer_rgba` (`edits_engine.py:1745`) y `EditsView.zoom_label` (`edits.py:369`) | los de la izquierda | S | Mot/UI | O (limpieza) |
| D7 | ✅ **Hecho** (sesión C, 4f2c64a): `actions/edits.py` (82) + `edits_actions.attach`; ayuda «?» del registro. Antes: **Edits no pasa por el registro común de acciones** (tuplas en `edits.py`, p. ej. `edits.py:1005`, `edits.py:1058` ayuda «?» escrita a mano): la ayuda y los atajos pueden desfasarse | `actions/` (falta `edits.py`), `edits.py:1005-1060` | M | UI | M |
| D8 | **Historial propio duplicado** (cuatro implementaciones en total según la matriz H0–H2: `undo_st`, `flow_history`, `vector_history`, y Studio/Edits). Unificar sobre `vector_history` es el único cambio estructural | `docs/hoja_de_ruta/H0-H2_auditoria_arquitectura_matriz.md` §A.3 | L | Mot | O |
| D9 | ✅ **Hecho** (sesión C, 3a281d8): 30 capas de 26 MP, primera vista 21 → 2,1 s, cambiar la de abajo 20 → 0,6 s; `tools/bench_edits.py`. Antes: **Rendimiento con muchas capas de imagen en fotos de 26 MP**: la caché por prefijo existe (`Compositor.focus`); falta medirla con 30+ capas (sin prueba de tiempo) | `edits_engine.py` `Compositor` | S | Mot | M |
| D10 | `edits_layout.py` (nuevo, sin confirmar) rompió una vez la prueba de `studio_layout` por la clase `EditsBar`: dejar un acuerdo con diseño sobre qué comparten Studio y Edits | `edits_layout.py`, `tests/test_studio_layout.py:75` | S | UI | M |

## 4. GRAPHICS (`graphics.py` y 10 `graphics_*.py`)

Estado: «el más completo»; todas las pruebas pasan salvo la dependencia de entorno del test de plantillas (§0).

| # | Qué falta | Dónde | Tam. | Tipo | Prior. |
|---|---|---|---|---|---|
| G1 | ✅ **Hecho** (`tests/_qt_env.py`, sesión A). **Prueba de plantillas frágil** (depende de las fuentes del entorno): fijar `QT_QPA_FONTDIR` en un módulo común de pruebas | `tests/test_all.py:1303`, ver §0 | S | Mot | **B** (la suite sale en rojo según el orden) |
| G2 | ✅ **Hecho** (`graphics.brand.check`, Archivo y panel Marca). **«Comprobar marca» dentro de Graphics** (la comprobación existe en `brand_core/check.py`, falta el botón en la ventana) | `CLAUDE.md` BRAND fase 5 «Pendiente»; `graphics.py` menú Ver/Diseño | M | UI | M |
| G3 | ✅ **Hecho** (David: «Ahora»; c8f4527 imán `snap_core`, 6479fa5 Buscatrazos `vector_bool.boolean_qpaths`, importar SVG sobre `vector_svg.parse_svg(untrusted=True)`). **Decisión:** exportar SVG y el historial **no** se unen: Graphics pinta el diseño entero con QSvgGenerator y guarda instantáneas por página (`graphics_history.Snap`), Vector escribe su árbol y registra operaciones (`vector_history`); unirlos obligaría a reescribir los cambios de Graphics sin ganar nada visible, y el historial por acciones de Collaboration funciona igual con los dos. **Dos Buscatrazos, dos importadores SVG, dos exportadores SVG, dos imanes y dos historiales entre Graphics y Vector** (la matriz lo marca como duplicidad). Solo conviene unir si Vector va a heredar mejoras de Graphics | matriz H0–H2 §A.4–A.5; `graphics_engine.py` (`pathfinder`, `export_svg`), `vector_bool.py`, `vector_svg.py` | L | Mot | O |
| G4 | ✅ **Hecho** (f1a2384 `color_cmyk`, ef97b4e perfil ICC en Exportar; PDF vectorial con el perfil: `pdf_cmyk`). **CMYK «simple» en el PDF de imprenta** (sin gestión de color común; tres caminos a CMYK) | `graphics_engine.py`, `production.py`, `export_formats.py`; matriz §A.3 «Color» | M | Mot | M |
| G5 | ⛔ **Fuera de alcance** (decidido). **Sin PDF/X ni validador** (decisión: fuera de alcance, no hay validador). Solo anotarlo | `production.py`; `CLAUDE.md` Flow | — | — | O |
| G6 | ✅ **Hecho** (22/12/2026: `graphics.view.snap`/`advanced`, casillas también desde Ctrl+K). **Menús con entradas de relleno**: «Imán (guías inteligentes)» y «Vista avanzada» se crean con `lambda: None` y se enganchan después como casillas (no es un fallo; revisar que ambas queden conectadas) | `graphics.py:3000-3008` | S | UI | O |
| G7 | ✅ **Hecho** (ya no estaba; repaso con `ast` sin otras funciones sin uso, 22/12/2026). **Función sin uso**: `GraphicsView.template_icon` (`graphics.py:2929`; se usa `_template_icon`) | `graphics.py:2929` | S | UI | O (limpieza) |
| G8 | ✅ **Hecho** (Marca, Efectos de texto y todos los menús en el registro, 22/12/2026). **Registro común de acciones: Graphics es el piloto y está hecho**, pero no hay sección «Marca» ni «Efectos de texto» registradas (siguen tuplas) | `actions/graphics.py`; `graphics.py` menús | M | UI | M |
| G9 | ✅ **Hecho** (a468b46 `graphics_history.Snap`: 30 páginas y 200 pasos de 70 MB a 2,4 MB). **Historial por instantáneas JSON completas** (`undo_st`): con diseños de muchas páginas y fotos pesa; falta medirlo con un diseño de 30 páginas | `graphics.py` `_snap`/`undo_st` | M | Mot | M |
| G12 | ✅ **Hecho** (2470fe3: `graphics_view_props`, `_tools`, `_brand`, `graphics_canvas`, `_widgets`, `_dialogs`…). **`graphics.py` de 5687 líneas**: separar paneles (Elementos, Marca, Capas) en módulos propios, igual que ya se hizo con `graphics_richtext_ui`/`graphics_textfx_ui` | `graphics.py` | L | UI | M |

### Repaso de cierre de GRAPHICS y VECTOR (22/12/2026, sesión D)

De punta a punta con las vistas reales (offscreen): crear, editar, deshacer/rehacer, guardar, reabrir; Graphics
exporta PDF (RGB y CMYK), PDF de imagen, SVG, PNG, JPG, WebP, AVIF, TIFF (y CMYK), GIF, BMP, MP4 y vectorizado
(SVG, PDF, EPS, DXF), también por el diálogo real; Vector exporta PNG, SVG (px y mm), PDF con sangrado y marcas, EPS,
PS, DXF y el lote del modo Exportar; texto en trazado y símbolos; calco (no cambia ninguna exportación, Vector lo
guarda en el documento); soltar .pfvector, SVG e imagen; en el Shell, Graphics → «Editar en VECTOR» → vuelta con
el aviso y «Actualizar desde VECTOR», y Vector → «Colocar en GRAPHICS / FLOW». Un fallo arreglado: 86e9b02 (nombre
del archivo exportado «4:5» → «45»).

Lo que de verdad falta:
- ~~Diseño: el panel de Referencias en Graphics y Vector y el calco~~: hecho en ef0081c (Graphics, Vector, Flow y
  Fashion; calco en Vector y Graphics); guía `referencias-tablero-calco` al día.
- ~~«Comprobar marca» en Vector y Flow~~: hecho con `brandcheck_ui` (mismo diálogo que Graphics) y `brand_core/check_vector`.
- ~~El PDF vectorial de Qt con la fórmula CMYK~~: hecho con `pdf_cmyk` (perfil de la imprenta en Graphics, Flow y
  Vector; grises y negro del texto en solo K).
- ~~Vector: reglas con la vista girada~~: hechas con giros rectos (90°, 180°, −90°). **Límite:** con un giro libre siguen ocultas (sus marcas no caerían en una línea de la pantalla).
- ~~Degradados con opacidad planos en el PDF~~: era Qt (máscara `/S /Alpha`, en RGB y CMYK); arreglado en 2693de5
  con `pdf_cmyk.fix_gradient_alpha` en los PDF de Graphics, Flow y Vector (comprobado con `Windows.Data.Pdf`).
- ~~Flow: cartelería y rotulación~~: hecho (0eb8fc8, 64f48da, f5b8757, 1fbbbbf, 08eeb05, b0509ce): grupos a la vista,
  paños, ojales, dobladillo, troquel, tinta de corte del taller, espejo, preflight por distancia, campaña en varias
  medidas, plantillas y guía. Límites: paños solo en PDF (no TIFF); el PDF de paños repite las fotos en cada página;
  SIGNAGE aún no usa el motor de paños (su vista es de otra sesión).
- G5 (PDF/X) fuera de alcance.

**FLOW, GRAPHICS y VECTOR: cerrados (22/12/2026).** Lo que queda son los límites de arriba y G5.

## 5. Transversal a los 4 módulos (lo lleva quien tenga cada módulo, pero conviene decidirlo una vez)

| # | Qué falta | Dónde | Tam. | Tipo | Prior. |
|---|---|---|---|---|---|
| T1 | **Registro común de acciones**: Events, Studio y Edits siguen con tuplas; solo Graphics y Vector usan `actions/` (docs `academy_arquitectura.md` §4.1, pendiente «C3») | `actions/` | M cada uno | UI | M |
| T2 | ✅ **Hecho**: `tests/_qt_env.py` (offscreen + `QT_QPA_FONTDIR`); lo importan `test_all` y las 31 pruebas que ponían offscreen sin fuentes. **Entorno de pruebas Qt común** (`tests/_qt_env.py`): plataforma, fuentes y `QApplication` en un solo sitio | `tests/` | S | Mot | **B** |
| T4 | **Hilos de los espacios en pausa sin parar al salir**: cerrar PhootFlow con uno de estos trabajando lo tumba («QThread: Destroyed while thread is still running», 0xC0000409) y deja a medias lo que escribía. Al retomar cada espacio: `qt_threads.finish_on_quit(hilo, parar)` al arrancarlo (como `shell_panes`, `studio_merge` y `fx_ui`, ededf6b) y, si el espacio tiene `shutdown`, parar y esperar ahí. PORTRAIT `portrait/view.py`: `_ImportThread`, `_ExprThread`, `_RetouchThread`, `_PreviewThread`, `_Job`; SPORTS `sports/view.py`: `ImportThread`, `ClassifyThread`; CELEBRATION `celebration/photos_view.py`: `_ImportThread`; NIGHTLIFE `nightlife/view.py`: `_ImportThread`; REAL ESTATE `realestate/view.py`: `_Job` | esos 5 `view.py` | S cada uno | Mot | M |
| T3 | **Los 4 módulos tienen que enchufar lo que haga la sesión de diseño** (vistas Una/Dividida/Cuatro, «Exportar lo que ves», paneles plegables, distribución por módulo): no se cuenta como pendiente, pero cada cambio toca `app.py`, `studio.py`, `edits.py` y `graphics.py` | `docs/estilo_comun.md:127-132` | — | UI | — |

---

## 6. Orden recomendado

1. **T2 + G1** (un día): módulo de pruebas Qt común. Deja la suite verde en cualquier orden; todo lo demás se verifica con ella.
2. **E1 y E2** (probar 2000 fotos y Drive real): son lo único marcado «sin probar» y es lo que David usa a diario.
3. **S1** (afinar el revelado de Studio con LightCraft): lo que más se nota en cada foto; sin tocar la ventana.
4. **T1/E3/S11/D7/G8** (registro de acciones en Events, Studio y Edits): quita las ayudas escritas a mano y deja las teclas
   de Academy y Ctrl+K coherentes. Esperar a que la sesión de diseño termine Edits.
5. **S2, S3, D9, G4, G9** (mejoras de motor medibles): curva de puntos, perspectiva, rendimiento de Edits, CMYK y el historial de Graphics.
6. **G2, E9, S6, S12, D10**: marca dentro de Graphics, NEF real, copias virtuales, memoria de exportación, acuerdo Studio/Edits.
7. **Opcionales** (S4, S5, S7, S8, D1–D4, D8, E5, E6, E10, G3): después de cerrar los 7 módulos.
8. **Limpieza** (E7, S10, D6, G7): media hora en una sola pasada.

## 7. Sesiones y reparto sin pisar archivos

La carga útil sin opcionales son unas **12–18 jornadas**. Propuesta de **4 sesiones** (una por módulo), más la de diseño que ya existe:

| Sesión | Archivos que posee | Trabajo (ver orden) |
|---|---|---|
| **A · Pruebas y Events** | `engine.py`, `session_setup*.py`, `progress_panel.py`, `people*.py`, `review.py`, `smartcrop.py`, `drive.py`, `tests/_qt_env.py` (nuevo) y las pruebas de Events | T2/G1, E1, E2, E7, E9, E6; E3 y E4 **cuando diseño suelte `app.py`** |
| **B · Studio** | `studio.py`, `studio_engine.py`, `masks.py`, `cropview.py`, `compare.py`, `actions/studio.py` (nuevo) | S1, S2, S3, S6, S9–S12 |
| **C · Edits** | `edits.py`, `edits_engine.py`, `edits_ui.py`, `edits_adjust.py`, `actions/edits.py` (nuevo) | D6, D7, D9, D10, D1; D2–D5 opcional. **Empezar después de que diseño haga `edits_layout`** |
| **D · Graphics** | `graphics*.py`, `actions/graphics.py`, `graphics_templates.py` | G2, G4, G8, G9, G7, G6, G12 |

Reglas para no pisarse:
- **`app.py` es el único archivo compartido** (`Main` de Events + `Shell` + `selftest`) y lo edita también la sesión de diseño. Quien
  necesite cambiarlo manda a esa sesión la petición de las 2–3 líneas, o espera a que ella lo suelte. Mientras tanto, Events
  trabaja solo en `engine.py` y los `session_*`.
- Los tests de cada módulo van en archivos propios (`test_events_*`, `test_studio_*`, `test_edits_*`, `test_graphics_*`);
  `tests/test_all.py` no se toca excepto G1/T2 (una sola sesión, la A).
- `CLAUDE.md` lo actualiza cada sesión **solo en su párrafo**; fusionar al final para evitar conflictos.
- Si David quiere menos sesiones: A + D (las dos independientes del diseño) ahora, y B + C juntos en una sola cuando
  la sesión de diseño termine Edits.
- C **no debe empezar antes** que la sesión de diseño termine Edits; D y B pueden ir ya (Studio está rehecho en 43b0927).
