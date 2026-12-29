# PhootFlow

Programa de escritorio para Windows (Python + PySide6) que edita por lotes sesiones de fotos de eventos de
forma desatendida (500–2000 fotos): exposición, grano, enderezado, recorte sugerido, descarte, estilos por tipo
de evento y aprendidos, B/N editorial, XMP para Lightroom, ZIP de originales, Drive y autoactualización.
Antes «EventEdits». Uso personal de David (fotógrafo de eventos, bodas, deporte; Sony ILCE-6700 `.ARW`,
también Nikon `.NEF`). Interfaz, comentarios y mensajes en español.

## Comandos

```
pip install -r requirements.txt
python app.py
python app.py --selftest               # prueba de humo (la usa el build); log en %TEMP%\phootflow_selftest.log
python -m unittest discover -s tests   # ≈1000 pruebas, sin fotos reales ni red
```

- `opencv-python-headless` < 5 (la 5.x no trae los Haar cascades).
- En el PC de David hay **Smart App Control** activo: bloqueó la DLL de `rawpy` 0.28 (0.27.0 sí carga) y
  bloqueará un `.exe` sin firmar. Por eso existe el modo de instalación «source» (`instalar.ps1`).

## Arquitectura

- `engine.py` — procesado sin interfaz. `analyze()` a media resolución (≈1 s/foto con 3 hilos): exposición
  (`estimate_ev` + `_face_ev`), giro, nitidez, dHash, caras (YuNet, `assets/face_detection_yunet_2023mar.onnx`;
  Haar de respaldo), avisos (ojos, cara blanda), rasgos de escena, recortes (`smartcrop.py`). `cull()` marca descartes.
  `export_many()` revela en paralelo (≈15 s/foto con 2 hilos) aplicando `Settings.style`.
  Caché de análisis y reanudación en `<salida>/.phootflow/` (`save_session`/`load_session`, `exportadas.txt`).
  Favoritas: `ph.fav` (★, tecla F en la ventana y en la revisión; filtro «★»), en `revision.json` y en el XMP
  con `xmp:Rating="5"` (conservada 1, descartada −1). No cambia qué se exporta.
  Formatos (`RAW_EXT`, `IMG_EXT`, `file_filter`): RAW de todas las marcas que lee LibRaw, JPEG, PNG, TIFF (16 bits
  sin pasar por 8, `_read_16bit`), WebP, BMP, AVIF y HEIC/HIF (`pillow-heif`, opcional: `HEIF`). Un RAW que LibRaw
  no revela (NEF «High Efficiency»/TicoRAW, cámaras nuevas) se convierte con el Adobe DNG Converter si está
  instalado (`dng_converter`, `converted_dng`: DNG 1.4 en `<carpeta>/.phootflow/dng`, `_DNG_OF`); si no, se usa su JPEG
  incrustado (`PREVIEW_ONLY`, aviso `PREVIEW_WARN`, y `Main._warn_dng` ofrece descargarlo).
  Salida: `Entrega/Color` y `Entrega/Blanco y negro` (`<foto>.jpg`, tamaño de entrega = max; `delivery_path`,
  `save_delivery`), `Otros tamaños/<n> px/…` y `Formatos/<proporción>/`. Edits sustituye la foto en Entrega/Color.
- `export_state.py` — **la entrega sigue a lo decidido** (sin Qt; `docs/events_cierre.md`): `<salida>/.phootflow/exportadas.json` guarda con
  qué se hizo cada foto. `photo_sig`/`session_sig` comparan solo lo **decidido** (`ph.hand`, recorte a mano, estilo, `Settings.style_sig`),
  nunca lo calculado. `plan` (photos/settings/missing), `redo`, `retire` (JPG de descartadas → `<salida>/Retiradas/`, nunca se borran;
  `gone_from_delivery` → también fuera de Drive o de la carpeta sincronizada), `adopt` (sesiones de antes), `question` (un ajuste de sesión
  pregunta: `Main.redo_changed`). Un ajuste nuevo que cambie el JPG va en `session_sig` o en `photo_sig`. `E.need_session` = no volver a crear la carpeta
  de una sesión movida; `E.unread` = lo que no se lee no es una descartada; `E.bring_back` = la recuperada vuelve de «Descartadas». Pruebas en
  `tests/test_export_state.py` y `tests/test_events_recorrido.py`.
- `smartcrop.py` — recorte inteligente de Events (sin Qt): personas y pelota con YOLOX-tiny (Apache-2.0, ONNX de la
  release oficial, 20 MB en `%APPDATA%\PhootFlow\modelos`, SHA-256; `E.setup_detector`/`E.DET`, ≈90 ms por foto en
  un hilo, sin cambio medible a 3 hilos), caras YuNet y saliencia clásica (residuo espectral + enfoque, `saliency`).
  `analyze` guarda `objects`, `face_boxes`, `sal` (mapa de 48 px en base64) y `aspect` en la caché; `SC.plan` da el
  recorte de cada formato de `RATIOS` (contiene lo destacado con aire, área mínima por tipo en `RULES`, sin partir
  a nadie) y elige formato y orientación (`ph.best`, `ph.crop_why`). Tras detectar el tipo de sesión,
  `E.smart_crops` lo rehace sin abrir las fotos: deporte = pelota + jugadores que la disputan; boda = la pareja;
  resto = persona, grupo o saliencia. Respeta «Personalizado» y lo revisado. Revisión: ★ = sugerido
  (`E.suggested_crop`), con qué encuadra. Análisis antiguos sin `aspect` conservan sus recortes.
  Composición (de dZoom, Format y Club de Fotografía): `_anchor` (la pelota, los ojos, el sujeto o lo que destaca) y
  `_placement` colocan cada recorte con tercios, punto áureo, simetría (retrato de frente), aire hacia donde mira la
  cara (`face_yaw` con los puntos de YuNet, 5.º valor de `face_boxes`) y horizonte en un tercio (`horizon`,
  `ph.horizon`). `explain` dice qué reglas cumple y por qué (además: rellenar el encuadre, espacio negativo,
  simplicidad, número impar, orientación, sin recortar): `ph.crop_rules` del sugerido, `E.crop_rules(ph, formato)`
  para otro; se ve en la revisión (bloque «Composición» y ayuda de cada formato), en la ficha y en `informe.csv`
  (columna `composicion`). Líneas guía, ángulo y color no se miden: los decide la toma, no el recorte.
- `dcp.py` — perfiles de cámara DCP (sin Qt): `_develop_raw` revela en el RGB de la cámara (`output_color=raw`,
  balance de la toma) y `dcp.apply` aplica ForwardMatrix (interpolada por temperatura entre los dos iluminantes),
  HueSatMap, BaselineExposureOffset y LookTable en ProPhoto lineal → sRGB lineal, por franjas. La ProfileToneCurve no
  se usa (la curva base es la filmic de `tone()`/`_tonemap_lut`). Perfiles en `%ProgramData%\Adobe\CameraRaw\
  CameraProfiles` (los instala el DNG Converter), `%APPDATA%\Adobe\…` y `%APPDATA%\PhootFlow\perfiles`; se buscan
  por `UniqueCameraModel`. Por defecto en todo PhootFlow, `E.CAMERA_PROFILE = dcp.AUTO`: el estilo con que se
  disparó (`E.camera_style`, de las MakerNotes: Sony CreativeStyle — «Off» en automático inteligente —, Nikon
  PictureControl, Fujifilm FilmMode) -> su perfil «Camera …» (`dcp.style_profile`; los de B/N, en color con el
  Estándar; sin estilo, el Estándar; sin perfiles de cámara, Adobe Standard; sin ninguno, LibRaw). Con un NEF
  convertido a DNG se lee el estilo del NEF original (`_develop_raw(src=…)`). Única opción en la ventana: chip
  «Color de la cámara» (⚙ › Revelado, `Main.c_prof`; apagado = `dcp.NONE`), guardado como `cam_prof` en la sesión
  (`Settings.camera_profile`). Graphics (`load_rgb`) revela los RAW igual que Events (`load_linear` + `tone`).
- `live/` — **carpeta en directo** (sin Qt ni ventana aún; paso 1 de `docs/PHOOTFLOW_LIVE.md`, sin registrar como espacio):
  cada foto que llega a una carpeta se analiza y se revela sola. `integrity.check` (completa, a medias o rota),
  `watch.FolderWatch` (sondeo; los avisos del sistema solo adelantan la mirada), `store.Store` (`directo.json` + diario
  con comprobación en `.phootflow`, una ventana por carpeta), `ingest.Source` (copia comprobada desde una tarjeta, nunca
  pisa: «-2»), `develop` (el revelado de Events a media resolución, 3000 px) y `session.LiveSession` (`open` en el hilo
  principal, `start`, `pause`, `decide`, `status`, `alert`, `listing`; `tick`/`work_one` a mano en pruebas). El JPG va a
  `<salida>/Directo/`, que no es entrega (ni ZIP, ni Drive, ni LIBRARY). Usa la caché de análisis y el `revision.json`
  de Events (`E.save_review(rows_of=)`): solo guarda lo decidido a mano. Aparta solo quemadas, negras e ilegibles; lo
  demás se propone (`proposals`). Curva y color fijos con las 12 primeras. `alert()` = un solo aviso con `kind`/`data`, sin frases.
  `closing.plan`/`accept` = cerrar: lo mismo que `Worker.analyze` (si cambias su orden, cambia `closing.events_pass`;
  `tests/test_live_closing.py` los compara), pero los descartes solo se proponen y se entregan. En Events llega por `Photo.live`
  (en `revision.json`): `keep` (se propuso descartarla y se entrega), `ev`/`look`/`crop` = «como se vio en directo» (estilo en
  `directo_aspecto.json` → `Photo.live_style`, manda sobre el de la sesión) y `out` (tardía: ni se entrega, ni se aparta, ni cuenta).
  Sin `live`, Events va como siempre. Caras (`live/faces.py`): interruptor por evento, apagado; se borran al apagar y al cerrar;
  `People.add` suma una foto sin rehacer los grupos.
  Ventana (`live/view.py` `LiveView(cfg_dir, host)`, sin registrar aún): Panel, Evento (`live/events.py` sin Qt: recientes, nombre,
  `settings_from` = perfiles de Events → `Settings`) y En directo (`now_view.NowPage`; avisos en `alerts.words`, piezas en `ui_kit`).
  Revisar (`review_view.ReviewPage`), Cerrar (`close_view.ClosePage`: resumen y foto a foto, `closing.plan` en un hilo) y entrega a
  tamaño completo (`live/deliver.py` sin Qt: `run`, `state`; se para y se sigue otro día; sin ZIP, nube ni mover descartadas: eso, en
  Events). `edits_engine` se importa en el hilo principal: cargado en el de la entrega, el proceso caía a veces.
  Pantalla del evento (`wall_view.WallPage` = mandos, `Stage` = lo que se ve, `WallWindow` = la ventana de la sala; `live/wall.py` sin
  Qt = orden y ajustes): solo lo que da `session.wall()` (conservadas y favoritas de fábrica; `wall_hide` quita una sin descartarla);
  en la sala, nunca texto de la app. Pruebas en `tests/test_live_wall.py`.
  Un widget no se hace visible antes de tener padre: sale suelto y se lleva el foco. Pruebas en `tests/test_live_view.py` y
  `tests/test_live_deliver.py`.
  Cámara simulada en `tests/live_camera.py`; medir: `python tools/medir_directo.py fotos|sesion|caras`.
  Nombres repetidos en Events (dos cámaras, DSC0001.ARW y .NEF): `list_photos` da dos fotos con `ph.name`
  `DSC0001_ARW`/`DSC0001_NEF`; las salidas se buscan por `ph.name`, nunca por el nombre del archivo sin extensión.
- `session_file.py` — «<sesión>.phootflow» en la carpeta de la sesión (JSON, salida relativa): con doble clic abre
  PhootFlow en esa sesión (`SF.register()` asocia la extensión en HKCU al arrancar; `main()` lee el argumento y
  `Shell.open_session_file`). Se escribe tras analizar y exportar y oculta las carpetas `.phootflow`.
  `Originales.zip` va junto a «Editadas» (`E.originals_zip`; el de dentro de Editadas de versiones anteriores se
  traslada), con RAW, JPG gemelo y XMP (RAW y JPG sin comprimir, XMP con deflate: `E.zip_compression`); solo de las aprobadas: de un ZIP anterior no pasan las que ahora están descartadas;
  `originales.json` guarda la fecha de cada uno para que `restore_originals`
  los devuelva tal cual y el análisis valga («Recuperar sesión desde el ZIP», o se ofrece al abrir).
- `session_presets.py` — «Ajustes guardados» de Events (sin Qt): perfiles con nombre de LUT, revelado, B/N,
  formatos, cómo exportar, nube y calidad (`KEYS`; las claves que faltan no se tocan). 5 predefinidos en `BUILTIN`;
  los tuyos en `%APPDATA%\PhootFlow\ajustes_sesion\*.json` (uno con el nombre de un predefinido lo sustituye).
  Cada sesión guarda los suyos en `<salida>/.phootflow/ajustes.json` (al aplicar un perfil y al analizar/exportar)
  y `open_session` los recupera. En la ventana: `Main.snapshot`/`apply_snapshot`, tarjeta en el panel ⚙ y
  selector en «Abrir carpeta» (`ModeDialog.preset_choice`: los de la sesión, los últimos usados o un perfil).
- `session_setup.py` (sin Qt) + `session_setup_ui.py` — panel «¿Cómo quieres editar esta sesión?» de Events: al
  elegir una carpeta nueva en «Abrir carpeta» (antes de analizar; con trabajo guardado se reanuda sin él) y luego
  con «¿Cómo editar esta sesión?» de la barra lateral, el menú ⚙, Ctrl+K o Ctrl+Mayús+E (`Main.open_setup`). A la
  izquierda las preconfiguraciones (las de la sesión, las últimas usadas y `SP.all_presets`; «Guardar como
  perfil…»); a la derecha, en tarjetas con icono y una frase y en chips: tipo de sesión (`SS.TYPES`: Automático con
  la IA, boda, comunión/bautizo, fiesta, discoteca, deporte, retrato, exterior y los estilos aprendidos;
  `SS.propose` propone el resto sin tocar nube, calidad, hilos, perfil de cámara ni LUT), recorte inteligente y
  formatos, retratos, «Mejorar con IA», desenfoque de fondo, color de la cámara, look, LUT, B/N, descartes, grano y
  qué exportar (ZIP solo de las aprobadas, quitar los originales tras el ZIP `trash_orig` —enlazado al
  ZIP—, apartar las descartadas `move` o borrarlas `del_disc`, con la
  confirmación de siempre al exportar). Trabaja sobre `Main.snapshot`/`apply_snapshot` (`Main.apply_setup`; con la sesión ya analizada
  rehace al momento el recorte y la IA de las no revisadas). Claves nuevas `crop` y `enhance` (`Settings.smart_crop`
  y `auto_enhance`, chips en ⚙ › Al exportar): tras el análisis, `SS.apply_rules` deja la entrega en «Original» si
  no hay recorte automático y marca `ph.enhance` en las conservadas con `ph.fix`. Carpetas, hilos y carpeta de la
  nube siguen en ⚙.
- `events_pick.py` (sin Qt) + `events_pick_ui.py` + `events_pick_pages.py` — **«Entrégame 120»** de Events (D-433): un
  número **exacto** de fotos con mínimos por persona y equipo, reparto por momento (`split_moments` por pausas, o los de
  CELEBRATION si la carpeta está enlazada) y una por ráfaga, sobre `celebration.curation` (importado, sin cambiarlo).
  Nada se marca, mueve ni borra; lo hecho a mano (`Pick.hand`) manda; una dudosa (`doubts`) nunca entra sola; las
  descartadas, solo si se recuperan en la revisión. `Pick.options` = qué ceder, resuelto de verdad; `swap`, `add`, `undo`;
  `why` = solo motivos medidos. `<salida>/.phootflow/entregas.json` = propuesta a medias y entregas con nombre (sin datos
  de caras). La vista ocupa el sitio de `m._ev_page` (`open_pick`; `events.session.pick_exact`); las caras se leen en
  `FaceReader` y viven en memoria; exportar = `Worker("people")` y copia a `Entregas/<nombre>/`. Sesión dibujada en
  `tests/pick_session.py`; capturas: `python tools/captura_entregame.py <carpeta>`. Pruebas en `tests/test_events_pick*.py`.
- `events_adelanto.py` (sin Qt) + `events_adelanto_ui.py` — **«Adelanto»** de Events (D-405, D-408): 24 fotos hoy mismo (20/30) sobre
  `events_pick`. No cuentan como entregadas: se revelan en `<salida>/.phootflow/adelanto` con su propio `exportadas.json` y quedan en
  `<salida>/Adelanto/`; enlace = galería propia (`module_share.publish("events", …)`, ref `#adelanto`). `check` (en un hilo) deja fuera a
  quien no se puede publicar. `EPK.open_pick(m, adelanto=True)`; en `m.pick_view` hay una vista u otra. Pruebas en
  `tests/test_events_adelanto.py`; capturas: `python tools/captura_adelanto.py <carpeta> [marco]`.
- `styles.py` — presets por tipo de evento, `detect_scene()` heurístico, `apply_color()` y aprendizaje:
  `learn_style()` (parejas original↔edición, curva L por CDF + color) y `learn_from_finals()` (solo acabadas:
  distribución objetivo). Estilos en `%APPDATA%\PhootFlow\estilos\*.json`.
- `app.py` — ventana `Main` (barra lateral + rejilla con `ThumbDelegate` + vista previa), `Worker`
  (`analyze`/`export`/`auto`/`people`/`faces`), `LearnDialog`, banner de actualización, `selftest()`.
  Estilo común nuevo (maquetas aprobadas en el lienzo «PhootFlow · Estilo común por módulos», al estilo Affinity;
  se implanta por fases). Fase 1 hecha: carril a la izquierda del `Shell` (`shell_rail.ModuleRail`: la P real
  `assets/mark.png`, los 7 módulos con su logo, Academy, línea y Exportar con el degradado; `env_btn` son sus
  botones, `locked` los pinta en gris) y logos de los módulos en `brand_icons.py` (familia C: degradado propio
  `GRADIENT` + pictograma blanco + muesca de la P; `ACCENT` = tonos de interfaz; `svg`/`pixmap`/`qicon`). Al abrir:
  la pantalla de ⚙ › «Pantalla al abrir PhootFlow» (`start_env` en QSettings), si no la última (`env`), si no la
  primera de la licencia (`Shell._start_env`; el selftest pone `Shell.remember_start = False`). Exportar del carril
  = el exportar de cada módulo (`Shell.export_current`). Pruebas en `tests/test_shell_rail.py`.
  Fase 2 hecha (`shell_wiring.py` engancha; app.py solo llama a `install`/`place_header`/`add_spaces_screen`/
  `on_switch`/`on_folder`/`fill_space_menu`): `shell_bars.MenuStrip` (Archivo, Ver, Espacios, Ayuda; Ratón/Lápiz/
  Táctil `InputMode` → `input_mode` en QSettings, `input_mode_qss` agranda lo que se pulsa) y `SessionTabs` (píldora
  de la sesión + una pestaña por módulo usado con el nombre de lo abierto y el recorrido Events › Studio…). Espacios
  (aprobado «B · Selector arriba» + «C · Pantalla»): selector arriba a la derecha (`ws_btn`, `shell_spaces.fill_menu`:
  sin espacio, fijados, por oficio, «Ver todos los espacios…») y `shell_spaces.SpacesScreen` (todo el catálogo:
  disponible / candado con el motivo / próximamente; fijar → `ws_pins`). Logos de los espacios en `brand_icons`
  (familia aprobada C: círculo con su degradado `SPACE_GRADIENT` + pictograma y el logo del módulo `SPACE_BASE` en la
  esquina; `svg("tattoo")`); un workspace nuevo necesita su entrada ahí (lo comprueba `tests/test_shell_bars.py`).
  Hecho también: Academy «A · Escaparate» (`academy/ui/library.py`), vistas Una/Dividida/Cuatro y «Exportar lo que
  ves» (`shell_panes.py`, con LIBRARY como panel) y la distribución aprobada de cada módulo (`*_layout.py`).
  Varias pantallas (aprobada «A · Ventanas sueltas» + paneles plegables, todo modular): ventanas sueltas y Ajustes ›
  «Pantallas» hechos (`shell_detach`) y paneles plegables comunes (`fold_panel`: `Fold` = la tira «› Título · Tab»
  al lado del panel, «Fijar ‹» en su cabecera, estado por módulo en `fold/<módulo>.<clave>`, `touch` = tocar el lienzo
  lo pliega si no está fijado, `install_tab` = Tab; `Many` para los acoplados): Events (la tira, fijada; en Rejilla
  no), Studio (Presets e historial), Edits (Fotos de la sesión) y Vector (Capas + Tab también los acoplados).
  Pruebas en `tests/test_fold_panel.py`.
- `people.py` (sin Qt) / `people_ui.py` — **Personas** de Events. **Biometría: apagada por defecto en todo
  PhootFlow** (`E.FACES["enabled"]`, `E.faces_enabled`/`enable_faces`; ajuste del equipo `privacy/faces` en
  QSettings, chip «Reconocer caras (Personas)» en ⚙ › Privacidad, `Main.set_faces` pide confirmación al
  encender). Apagado: no se carga SFace, `face_ids`/`face_pass_many` no calculan nada y el panel no se usa aunque
  la sesión guarde caras de antes. «Borrar datos de caras…» (`Main.forget_faces`): `E.forget_faces` (vectores de
  la sesión), `P.forget_session` (personas.json) y `P.forget_all` (conocidas.json). SFace de OpenCV Zoo (Apache-2.0, 39 MB,
  descargado con SHA-256 por `E.setup_faces`; `cv2.FaceRecognizerSF`, uno por hilo con el pool de
  `prepare_detectors`, alineado con los puntos de YuNet). `analyze` guarda en `Photo.people` las cajas, la calidad y
  los vectores (float16 en base64, en `analisis.json`; ≈15 ms por cara, hasta 12 por foto); las cachés antiguas se
  completan desde la vista previa (`E.face_pass_many`, sin revelar el RAW). `People.build` agrupa por enlace medio
  (`JOIN`/`MERGE`; el centro normalizado de caras con ruido se parece de más y unía a dos hermanos), sin caras
  diminutas, borrosas ni dudosas; lo hecho a mano (nombre, unir, sacar o pasar caras, «No es X») va en
  `<salida>/.phootflow/personas.json` y manda al reagrupar. Personas conocidas entre sesiones (`Known`,
  `%APPDATA%\PhootFlow\personas\conocidas.json`, solo este equipo): de cada sesión se recuerdan hasta 12 caras de
  cada persona con nombre confirmado; un grupo nuevo que se parece (`KNOWN` + margen) recibe el nombre como
  «reconocida» (`auto`, con «?») hasta aceptarlo. `PeopleBar` (bajo los filtros; se combina con ellos en `visible`,
  «Juntas» = todas a la vez) y `Worker("people")`: exporta solo sus fotos sin revelar las que ya tienen JPG de entrega
  y, con «una carpeta por persona», copia ese JPG (color y B/N) a `Personas/<nombre>/` (`copy_to_folders`).
- `progress_panel.py` — `ExportProgress`: ventana no modal al exportar o procesar todo (pasos con ○/◐/✓, barra
  general con «quedan ~», fotos en curso y terminadas con su miniatura, Cancelar, Abrir la carpeta, seguir en
  segundo plano; «Ver progreso» la vuelve a abrir). El `Worker` emite `plan`, `step` e `item`
  (`E.export_many(on_event=…)`, `EE.events_todo`).
- `shell_views.py` + `export_visible.py` — motores sin Qt de las vistas del Shell (la ventana, la sesión de diseño).
  `shell_views`: estado `{mode one|split|quad, panes [{env, doc, ws, readonly}], active, ratios}`; `open_in` (con la
  puerta `workspaces.gate` si se da `ent`), `set_mode` (al encoger queda el activo y los que le siguen; al crecer,
  vacíos del entorno del activo), `swap`, `set_active`, `set_ratios`, `make_editable`; un documento nunca está en dos
  paneles editables (el segundo, de solo lectura); `to_dict`/`from_dict` para QSettings (arregla lo que no valga).
  `export_visible`: «Exportar lo que ves» con un exportador por entorno o workspace (`describe(pane, opts)` → formato
  y nombre o el motivo; `export(task, progress, cancelled)`); `plan` (una tarea por panel, nombres que nunca pisan,
  el mismo documento una vez) y `run` (en orden, progreso total, cancelar, un fallo no para lo demás), `summary`.
  Pruebas en `tests/test_shell_views.py` y `tests/test_export_visible.py`.
  Ventana (`shell_panes.py`, maqueta «B + C · vista dividida»): «VISTA Una · Dividida · Cuatro» de `SessionTabs`;
  cada panel lleva la vista **real** de su módulo (son únicas: un módulo en un solo panel, el otro ofrece elegir),
  cabecera con logo, nombre, lo abierto y «enfocado», borde de acento en el activo; clic dentro = ese módulo pasa a
  ser el actual (`Shell.switch`, la puerta de siempre; `shell.stack.setCurrentWidget` lo sustituye `Panes.set_current`).
  Al volver a Una las vistas vuelven a `shell.stack`. Estado en QSettings `views/state`. Exportar del carril y
  Archivo › «Exportar lo que ves…» = `Panes.export`: con varios paneles, el panel flotante (`ExportPanel`, una fila por
  panel con `export_visible.plan`; sin exportador común abre el exportar de su módulo; «Todo lo que ves a una
  carpeta…» con `run` en un hilo). Exportadores: `shell_panes.exporters` (Events y el `visible_exporter()` que traiga
  una vista). Lo instala `shell_wiring._install_panes`. Pruebas en `tests/test_shell_panes.py`.
  LIBRARY en un panel (P4): destino especial `shell_views.SPECIAL` (sin puerta, sin documento, en un solo panel:
  pedirla en otro la mueve); una sola `shell.library_screen` (`shell_wiring.library_screen`); lo que se abre desde
  ella va al último panel enfocado que no es ella (`target_from`; en Una, pasa a Dividida) y soltar desde LIBRARY
  en un panel lo abre ahí (`PaneHost.open_here`, `library.link.MIME`). El exportar no la cuenta.
  Ventanas sueltas (aprobada «Varias pantallas · A»; David: tantas como hagan falta, dentro o por los monitores):
  `shell_windows` (sin Qt: `{windows: [{id, env, screen, rect local a su pantalla, max, home}], next}`, `open_window`
  va a otra pantalla en cascada, un módulo en una sola ventana, `reconcile` al desconectar —a la principal y `home`
  para volver—, `remember`/`recall` por `combo_key` de monitores) y `shell_detach` (`shell.detach`: `FloatWindow`
  con la vista real, su barra y los atajos del Shell copiados; activarla = `Shell.switch`; cerrarla = vuelve a un
  panel vacío o a la pantalla; «Pantallas ▾» junto a VISTA, Ventana › y el ▾ de cada panel; Ctrl+Mayús+→ suelta o
  pasa a la pantalla siguiente; QSettings `views/windows`; «Exportar lo que ves» las cuenta). La principal
  siempre conserva algo. Pruebas en `tests/test_shell_windows.py` y `tests/test_shell_detach.py`.
  Lo exportado se cuenta a LIBRARY (P6): `export_visible.note_exports(archivos, origen, módulo)` →
  `library.exports.record_export` (nunca falla); lo llaman `run`, Graphics, Vector, Studio, Edits, Fashion y Flow (`flow_extras.note_exports`).
- `shell_open.py` — la puerta única del Shell (sin Qt; `Shell.open_in(destino, ref, desde, volver, init=)` la llama):
  destino = entorno, «ws:<id>», «library» (`shell_wiring.show_library`) o None = su sitio (`library.link.open_target`
  / `entity_target`; sin catálogo, por la extensión con `place_of`); ref = ruta, id de LIBRARY, entidad o lista. Edits
  abre antes la carpeta de la foto; Fashion con `FashionView.open_path` si existe (`Shell.opens_fashion`). Ida y
  vuelta: `volver` True (regresa a `desde`) o función `volver(use)`; `trip(shell)` = el viaje pendiente para la
  banda, `go_back(shell, use)` lo cierra. `open_from_flow`, `edit_in_studio`/`edit_in_edits` (con `init` de Events y
  `back_to_review`) y `studio_to_edits` son alias. Pruebas en `tests/test_shell_open.py`.
  Acciones de enlace (P7, `actions/shell_links.py` + `shell_open_actions.attach` en `shell_wiring.install`):
  `shell.open_in.<entorno>` (lo que tienes a la vista, `current_ref`, en otro módulo), `shell.send.<destino>` (con
  ida y vuelta; también `library`) y `shell.back`; sin teclas, para Ctrl+K y las recetas de Academy.
  Ruta y «Seguir en ›» (P5, `shell_route.py`, sin Qt): `route(carpeta)` = módulos de `contexto.json["used"]` por
  la primera vez (claves de `SessionTabs`, `key_of`), para `SessionTabs.order`; `next_steps(actual, done, allowed)`
  = la tabla `NEXT` de siguientes pasos habituales, primero lo no usado. La cinta y su menú, la sesión de diseño.
- `input_auto.py` — modo de entrada automático (Shell, por defecto «A» en `shell_bars.InputMode`): `AutoInput` mira
  el dispositivo de cada evento (ratón, lápiz, táctil; sin el ratón que Windows sintetiza), cambia el modo al soltar,
  nunca a mitad de un trazo, y necesita movimiento real para volver a Ratón (histéresis). Ratón/Lápiz/Táctil siguen
  como fijos. Pruebas en `tests/test_input_auto.py`.
- `recent_works.py` (sin Qt) + `recent_works_ui.py` — **«Últimos trabajos ▴»** (D-451): `collect` = una sola lista de documentos de los
  módulos, proyectos de los espacios y sesiones de Events, con la fecha de haber trabajado (la de dentro del archivo, no la del disco);
  `find` (nombre), `span` (fechas), `groups`. `note_session` apunta en LIBRARY cada sesión con trabajo. Lo sensible de PORTRAIT no sale.
  `shell.recent_works` (`Ctl`): lectura y miniaturas en un hilo; la barra de abajo y el inicio (`shell_welcome_host.feed`) enseñan lo
  mismo; abrir = `shell_shortcuts.jump`. Pruebas en `tests/test_recent_works.py`.
- `shell_welcome*.py` — bienvenida al abrir PhootFlow (decisión de David: las tres pantallas aprobadas, A «¿Qué quieres
  hacer hoy?», B pestaña compacta y C «Describe o suelta»; cada usuario elige la suya la primera vez, `welcome_style` en
  QSettings, y la cambia después). `shell_welcome` (sin Qt: opciones, recientes, perfiles), `shell_welcome_ui` (las
  tres vistas) y `shell_welcome_host` (enganche); «Bienvenida» en ⚙ › Pantalla al abrir. Pruebas en
  `tests/test_shell_welcome.py`.
- `shell_frame.py` — **marco de la dirección C** (D-493, por trozos; estado y medidas en `docs/marco_c.md`), **apagado de fábrica**: QSettings
  `shell/marco_c` o `PHOOTFLOW_MARCO_C=1`; `shell.frame_c`, `set_on(shell, on)` en marcha. Apagado no crea nada. Encendido esconde carril,
  menús y pestañas (siguen vivos: cada botón nuevo **pulsa el de siempre**, sin estado propio) y pone grupos flotantes: la P (`ModuleBar` por
  entorno de `derechos.ENTORNOS_APP` + menú), el nombre con lo abierto, Vista, modo y Exportar; abajo, deshacer, rehacer e Historial, y Atajos y
  Colaboración (pulsan `history_host.bar`, escondida; `Host.frame` coloca la tira y el panel, que apartan el trabajo). Una vista con `marco_flota = True` ocupa
  toda la ventana; las demás dejan una franja arriba y abajo. El primero de la barra
  es el entorno (`EnvButton`, D-501: solo qué módulos se ven, nunca la licencia) y con un espacio elegido salen los de su ficha (`modules_of`).
  Siempre hay uno (D-504); abrir algo de otro cambia al suyo (`work_env`, `home_of`). 
  `shell_frame_tasks.Deck` = tareas y panel de cada módulo: **presta** sus widgets (`take`/`put`) y al apagar los devuelve; `studio_frame` = Studio (`v.mc`; pruebas en `tests/test_studio_frame.py`). `Deck.parts` = selector de arriba (D-505). `events_frame` = Events (`m.mc`, `tests/test_events_frame.py`). `edits_frame` = Edits (`tests/test_edits_frame.py`). `flow_frame` = Flow, con dos paneles (`tests/test_flow_frame.py`). `graphics_frame` = Graphics, sin tocar `graphics*.py` (`tests/test_graphics_frame.py`). `library_frame` = Library (`shell.library_screen.mc`, `tests/test_library_frame.py`). `fashion_frame` = Fashion, con la prenda en el hueco libre (`Hole`, `tests/test_fashion_frame.py`). `render_frame` = Render, Escena · Imagen; mirar desde planta no mueve la cámara y el encuadre se ve entero (`Viewer.clear`, `tests/test_render_frame.py`). `sculpt_frame` = Sculpt, Esculpir · Construir · Pintar; lo común de los visores 3D, en `render_frame.Stage` (`tests/test_sculpt_frame.py`). `vector_frame` = Vector, Dibujo · Técnico, con una fila de herramientas por tarea (`tests/test_vector_frame.py`). `video_shell` + `video_frame` = VIDEO (`video/`) como módulo en su entorno «Video», **apagado de fábrica** (`video/encendido` o `PHOOTFLOW_VIDEO=1`, al arrancar): único sitio que lo añade a las listas de módulos; la licencia aún no lo conoce (`tests/test_video_frame.py`). `shell_frame_views` viste los paneles y las ventanas sueltas; fuera del marco, los logos preguntan su entorno a `brand_icons.SCHEME`. Tab esconde los mandos en los módulos (nunca al escribir), F6 cambia de grupo. Nada de
  `QGraphicsDropShadowEffect` sobre los lienzos: `Shade`. Los botones, de `shell_buttons` con dos estilos (D-497):
  `FrameButton` = marco, pequeño, una línea y con dibujo propio (`sign`: `assets/interfaz/signos`); `WordButton` = tareas de los módulos, «la palabra y su valor» (dato real o nada,
  `samples` = ancho fijo; `decision` yes/no = verde/rojo con su signo). `skin` = la forma del marco en los paneles de siempre. El nombre abre
  `shell_name.NamePanel` (D-500: abiertos, últimos trabajos de `recent_works` con buscar y filtros, seguir y empezar; `Ctl.opener`): el delegado
  de un panel que se destruye va sin padre (con él, el programa caía al cerrarlo). Color de su módulo en su entorno (D-503: `brand_icons.BY_ENV`, `color_of(módulo, entorno)`, logos con `env=`; sin entorno, los de siempre) o de su espacio (el magenta, solo la P y Exportar). Letra: `theme.ui_font`/`ui_css` (Oxanium y Red Hat Text de `assets/interfaz/letra`, D-498), solo en lo que ya es
  de la dirección C; nunca en diseños ni documentos. Pruebas en `tests/test_shell_frame.py`, `tests/test_shell_frame_low.py` y
  `tests/test_shell_name.py`.
- `diary_ui.py` + `diary.py` (sin Qt) + `diary_preview.py` — **«Diario»**, la tercera pantalla de inicio (D-461): los trabajos de
  `recent_works` por días y el elegido en grande. `diary.facts` = por dónde ibas («312 de 480 fotos», último cambio del historial);
  `diary.tags` = un aviso por trabajo (`collab.seen`, enlaces, entrega a medias), que solo mira; resumen del día en `<cfg>/diario.json`
  (`listen` ← `engine.on_review_saved`), solo en este equipo y sin inventar días anteriores. `diary_preview.render` pinta la página desde el
  archivo en el hilo de `recent_works_ui`, al pararse en un trabajo, y nunca revela un RAW. «Describe o suelta» (`shell_welcome.ORDER`,
  «search») ya no se elige: es la del modo IA y la de «Otro encargo» (`show(order=True)`); guardada, se lee «diary». Botón «Inicio» (D-462):
  `shell_welcome_host.home`, acción `shell.home`, en la barra de abajo y fijo el primero en «Atajos ▴». Pruebas en `tests/test_diary.py`,
  `tests/test_recent_works.py` y `tests/test_shell_shortcuts_ui.py`.
- `ai_order.py` (sin Qt) + `ai_order_ui.py` + `ai_order_host.py` — **encargo a la IA** desde la bienvenida C (D-251…D-253,
  láminas IAChat1–5). `ai_order` = el contrato con el motor (`ai_system`): `OrderState` inmutable (fases `PHASES`, preguntas,
  lo entendido, ideas, pasos, piezas, lo que sale, gasto, entrega, problema, sugerencia), órdenes `COMMANDS` y
  `set_service`. La ventana **solo enseña y manda órdenes**: privacidad, gasto y sus textos son del motor, y lo que
  escribe se pinta como texto llano. `service()` + modo distinto de Manual (`ai_order_host.offered`) o la bienvenida es
  exactamente la de siempre. `OrderView` = conversación | trabajo (solo mirar; modos both/max/fold/out), `Fetcher` = vistas
  previas en un hilo, `OrderBox` = el campo de la bienvenida. `Ctl` (`shell.ai_orders`): «Por validar» en Continuar,
  aviso en la fila de pestañas (`SessionTabs.set_notice`, nunca ensancha la ventana), vuelve solo al terminar únicamente si
  `idle` (si espera respuesta, solo avisa), retocar a mano (`editing` → `open_ready` → `open_in` → `edited`) y
  `WorkWindow`. `Simulator`/`SimService` = encargo simulado, solo pruebas y capturas (`python tools/captura_encargo.py
  <carpeta>`). Pruebas en `tests/test_ai_order.py` y `tests/test_ai_order_ui.py`.
  Adjuntos (D-254): al encargar y a mitad (`say {files}`, `file_use`, `detach`), con Añadir (archivo, pegar, Library,
  Referencias), soltar o Ctrl+V. `ai_order_files` (sin Qt) entre el lector `ai_attachments` y la ficha `ai_order.File`:
  `read` (lo que está en LIBRARY entra por ella: vale lo privado), `propose` («Usar en el diseño» solo si el texto lo
  dice), `with_use`. `ai_order_files_ui`: `FileCard`, `Tray` (lee en un hilo; encargar espera a que acabe) y
  `LibraryPicker`. Si sale o no lo dice el motor (`Draft.files`, `OrderState.files`); la ficha nunca enseña que sale lo que
  el lector no deja. Un servicio sin `attachments = True` recibe rutas y a mitad no se añade nada.
  Nivel y comparador (D-263), solo si el motor da `tiers`/`tier`/`compare`/`comparison`: `OrderBox.level_btn` + `LevelMenu`
  (vale para ese encargo; `ai_order.Level` trae textos, precio y si se puede), al acabar `Delivery.cost` y «Probar con otro
  nivel» (`Conversation._again` → `Ctl.repeat`), y `CompareView`/`Column` lado a lado en `OrderView.show_compare`. Al quedarse
  con uno, `Ctl._compare_act` para los demás y `_kept` llama a `discard_others` solo cuando el elegido ya está guardado;
  `restore` los recupera. Una repetición en ASKING o CHOOSING «pregunta algo distinto»: se contesta en su columna.
- `app_settings.py` (sin Qt) + `app_settings_ui.py` + `app_settings_events.py` — **Ajustes de PhootFlow** (propuesta B
  aprobada: pantalla en el Shell, como Library). Botón «Ajustes» del carril entre Academy y la línea (`ModuleRail.settings`,
  borde magenta con la pantalla a la vista), Ctrl+, y Editar › «Ajustes de PhootFlow…» (`shell_wiring.show_settings`,
  pestaña «Ajustes · <sección>»). Once secciones (`AS.SECTIONS`; «Pantallas» = ventanas sueltas, `shell_detach`) con buscador (cuenta por sección y atenúa el resto) y
  ayuda a la derecha con lo que sigue en el ⚙ de cada sesión. Cada control escribe donde vive el ajuste: QSettings del
  Shell (al abrir, bienvenida, nombre, autoguardado, modo de entrada), los controles de Events —caras, hilos, calidad y
  nube se quitan de su hoja ⚙ (`ASE.strip_sheet`) y se reflejan en los dos sentidos—, `draw.input.DeviceStore` (curva,
  umbral y borrador de los lápices conocidos), `storage.config` (regla global: cuenta y copia de trabajo; carpetas
  sincronizadas), `collab.transport.drive.Links` (caducidad), `protection_prefs` (marca), `license` y los diálogos de
  `workspace_context_ui`. En `ajustes.json`: límites del historial (los usa `history_shell`) y «Avisar antes» de
  Compartir (`SL.warn_days`: aviso de enlaces y «Enlaces compartidos»).
  Modelos de IA (`AS.MODELS`): estado, descargar con la función de su módulo, quitar = Papelera. Atajos = lista de solo
  lectura del registro. Ctrl+, era de «Ajustes de la sesión» de Events: ya no tiene tecla. Pruebas en
  `tests/test_app_settings.py`.
  «Llevar a Ajustes» (pieza común, `settings_link.py`): `open_settings(sección, clave)` abre la pantalla con ese ajuste
  resaltado (`SettingsScreen.highlight`, claves `Row.key`); sin Shell no hace nada. Acciones `shell.settings.open` y
  `shell.settings.<sección>` (`actions/settings.py`) para Ctrl+K y Academy. `link(texto, sección, clave)` = el enlace
  gris «Cambiar en Ajustes ›» (en la bienvenida y «ahora en Ajustes ›» en el ⚙ de Events). Avisos que piden actuar
  (`notices`: historial por encima del 90 %, enlaces que caducan en ≤ 7 días, licencia) en `NoticeBar` encima de la
  zona de trabajo, con «Ir a Ajustes ›» y «No volver a mostrar» (`dismissed/<id>`). Textos nuevos por `SL.tr()`
  y colores de `theme.py`. Idioma (Español) y Apariencia (Oscuro) quedan como lectura hasta inglés y temas.
- `ai_mode.py` (sin Qt) + `ai_mode_ui.py` — **modo de trabajo con la IA** (aprobado por David: selector en la barra de
  menús; maquetas en la página «Asistente e IA» del lienzo). Manual · Híbrido · IA (`manual`/`hybrid`/`autonomous`,
  QSettings `ai/mode`, por defecto Híbrido) a la izquierda de Espacio (`AMU.install` desde `shell_wiring.place_header`),
  clic derecho = qué hace cada modo y «Cambiar en Ajustes ›»; Ctrl+Alt+H pasa al siguiente; Ctrl+K `shell.ai.mode.<modo>`
  (`actions/ai.py`); fila «Modo de trabajo» en Ajustes › IA y modelos. `AMU.on_change(shell, fn)` / `set_mode`. Aún solo
  cambia lo que se ve: la mascota existe solo en Híbrido (`AM.shows_assistant`), en IA un indicador pequeño
  (`shows_indicator`). Iconos del asistente en `icons.py` (spark, waves, dots, bulb, paw, done, warn, send). Pruebas en
  `tests/test_ai_mode.py`.
- `module_cards.py` (sin Qt) — **fichas de módulo** y **elegir módulo**: una sola fuente para personas y para la IA.
  `assets/modulos/<id>.json` = una ficha por módulo (los 7 entornos, LIBRARY `kind: place` y FORMS, SCULPT y RENDER
  `state: soon`, nunca ofrecidos como disponibles): frase sin jerga, para qué, cuándo y cuándo no (con el que toca),
  ejemplos «quiero…», qué entra y sale, con qué sigue, «si vienes de…» y `signals` (palabras con peso; negativas
  restan). `elegir.json` = los que se confunden (regla + una pregunta corta), pregunta general, orden de trabajo de
  los planes y lo que PhootFlow no hace. La licencia va aparte (`access` → `workspaces.gate`). `route(petición, ctx,
  ent, model=)` → `Route` (module/plan/ask/soon/locked/out/none, pasos, confianza, motivo, alternativas, pregunta);
  sin IA por reglas (plural en un sentido, faltas de oído con `phon`, una falta en palabras largas; nombrar el
  módulo manda; «y luego/primero…» = plan; el contexto `module` resuelve lo vago); nunca ejecuta. Con un modelo, el
  mismo contrato: `model_request` (fichas sin señales, sin rutas) → `from_model` (lo vuelve a comprobar). La usan la
  bienvenida (`shell_welcome._routed`, opción `mod:edits` solo para buscar) y Ctrl+K (`ui.CommandPalette._routed`).
  Textos para aprobar en `docs/modulos/fichas_modulos.md` (`python tools/fichas_modulos.py`; la prueba exige que
  coincida). Batería de 228 peticiones en `tests/data/elegir_modulo.json` (`new` = tandas escritas después de
  afinar), `python tools/medir_elegir_modulo.py --fallos`. Pruebas en `tests/test_module_cards.py` y
  `tests/test_route_ui.py`.
- `first_run.py` (sin Qt) + `first_run_ui.py` — **bienvenida de la primera vez en tres pasos** (aprobada por David:
  «Tres pasos»): 1 estilo de la bienvenida (`welcome_style`), 2 modo de la IA (Híbrido recomendado y elegido, D-172 C) y
  mascota (`ai/mascot`), 3 permiso de INSIGHTS (FI-13). Cada paso se salta; saltar el 3 = todo apagado. Una vez
  (`first_run/done`); si cambia la finalidad de INSIGHTS vuelve solo el paso 3. La pone `shell_welcome_host.install`
  antes de la bienvenida (`show_first_run`). `insights_consent` (sin Qt): cuatro permisos apagados,
  `%APPDATA%\PhootFlow\insights\permisos.json` + `permisos.jsonl` (versión del texto `TEXT_VERSION`, fecha, origen);
  **no se envía nada**. Mascotas (`mascots` sin Qt + `mascots_ui`): paquetes `mascota.json` del contrato §7.1 de
  `19_AI_API_CONTRACTS.md`; incluidas en `assets/ai/mascotas/<id>/` (D-170 «Usar las generadas»: Gemini, recortadas
  con IS-Net a WebP animado de 288 px ≤ 1,6 MB por clip, procedencia en su `LEEME.md`; Pula completa, DIXI y VALLY
  solo idle); los paquetes de `%APPDATA%\PhootFlow\ia\mascotas\<id>\` mandan por id. Sin
  animaciones: «Animaciones en preparación» y una inicial con su color. `ai/assistant` por defecto proactivo (D-171 B).
  Mascotas: Pula, DIXI y VALLY (D-169: MALL-E pasa a VALLY; `ai/mascot = "malle"` guardado se lee `vally`, `MS.RENAMED`).
  Ajustes › **Asistente** (sección `assistant`): mascota, cuándo aparece (Oculto · A demanda · Proactivo), «Como mucho una
  cada» N min (≥ 10), sugerencias silenciadas, tono, animación (Como Windows · Completa · Reducida) y sonido (apagado);
  `assistant_prefs` (sin Qt, `ai/tone`, `ai/motion`, `ai/sound`, `ai/suggest_every`, `ai/muted`; `can_suggest` = los
  frenos: proactivo, no silenciada, nunca durante un trazo o arrastre, el intervalo). Ajustes › Privacidad: los cuatro
  permisos de INSIGHTS (`insights_<permiso>`, origen «ajustes»). Pruebas en `tests/test_first_run.py`.
- `assistant_state.py` (sin Qt) + `assistant_ui.py` — **la mascota en pantalla**, sin IA todavía. `assistant_state` =
  la tabla de prioridades del §7.1 (`Context` → `AssistantState`: error ≥ 6 s y hasta verlo, waiting_approval, listening,
  thinking, working, completed 2 s, suggesting, idle) y `Simulator` (recorrido `DEMO`). `assistant_ui.Assistant` abajo a
  la derecha del Shell (`AU.install` desde `ai_mode_ui.install`; solo en Híbrido y si no está «Oculto», `refresh`):
  pose por estado con la transición una vez (al revés con `#rev`, sin ella con movimiento reducido), distintivo común
  y nube (`Bubble`: sugerencia con «Ahora no», «No sugerir esto» y «Cambiar en Ajustes ›»; error con «Entendido»);
  clic en la mascota abre la nube (A demanda); `suggest(kind, texto, busy)` pasa por `AP.can_suggest`. Ctrl+K
  «Asistente: probar los estados» (`shell.ai.assistant.demo`, `AU.demo`). Pruebas en `tests/test_assistant.py`.
- `approval.py` (sin Qt) + `approval_card.py` — **tarjeta de aprobación común** (`ApprovalView` del §7.1; maqueta del
  lienzo). `from_dict` limpia lo del motor (sin decirlo, no se supone que se deshace; caduca a las 24 h), `response`
  (approve, reject = saltar el paso, change con texto o parámetros, cancel_task; caducada no se aprueba), `can_trust` =
  «Confía en esta tarea» solo sin reglas fijas (`FIXED_RULES`: compartir, enviar, fabricar, borrar, coste, sale del
  equipo). `ApprovalCard` (Aprobar · Cambiar… · Saltar este paso · Cancelar la tarea, «Por qué pregunto», etiquetas) y
  `ask(parent, view, allow_change)`. «Hazlo por mí» de Academy pregunta con ella los pasos asistidos y los que no se
  deshacen (`RunnerPanel._confirm` + `from_recipe_step`; sin «Cambiar…»; Saltar = `run.skip`, Cancelar = `run.cancel`;
  el aviso del documento y «Deshacer la receta» siguen con `_ask`). Pruebas en `tests/test_approval.py`.
- `share_core.py` (sin Qt) + `share_ui.py` — **Compartir** (aprobado: C para compartir + pantalla B para verlo).
  `ShareDialog` = ventana en dos pasos (qué y nombre; protección en tarjetas `SC.cards` y caducidad
  `expiry_choices`) con la vista del cliente a la derecha (`SC.preview`: reducida y con la marca quemada, sobre el
  recorte del marco); «Quitar la marca de agua…» (solo esta vez / siempre; «Máxima» no). La entrega de Events abre en
  el paso 2 con `delivery` fijo. Flow: `flow_new` al crear galería o revisión, `flow_edit` («Más › Protección y
  caducidad…»), `flow_published` pone tras publicar la caducidad elegida (`SC.apply_expiry`, desde ahora); «Sin marca
  desde…» en la información. Events: `events_before`/`events_published`. `LinksScreen` = «Enlaces compartidos» en el
  Shell (`shell_wiring.show_links`, pestaña «links», Ctrl+K `shell.links.open`, `SL.open_links`; el aviso de
  caducidad lleva aquí con «Ver los enlaces ›»): filtros por estado y origen, aviso de los que caducan en 7 días
  (prorrogar 30), ficha con copiar, abrir, +30/+90/sin caducidad y quitar el acceso público (`Links.revoke`). La ficha
  de sesión de Library dice si su entrega está compartida (`SC.delivery_of`). Mirar no crea `colab.db`. Pruebas en
  `tests/test_share.py`.
- `theme.py` — QSS: interfaz negro azulado del logo (`#05070F`), lienzo neutro, chips y degradado magenta→violeta.
- `icons.py` (iconos SVG propios, `icon(nombre)`) y `ui.py` (chips, `ComboChips` ligado a un QComboBox, `SideSheet` ⚙,
  `CommandPalette` Ctrl+K, `FlowLayout`). En Events los controles de siempre guardan el estado; los chips son su cara visible.
- `actions/` — registro común de acciones (diseño en `docs/academy_arquitectura.md` §4.1). `actions.registry`
  (sin Qt): `Action` (id estable «graphics.object.group», entorno o «shell», nombre, `kind`, teclas por defecto,
  `effect`, `undo`, `via` shortcut/menu/host, `repeat`, `palette`, `grant`), `register` (valida), `get`, `actions(env)`,
  `conflicts(keymap)` (misma tecla en un entorno o contra las del Shell). Cada entorno declara las suyas en
  `actions/<entorno>.py` (importes explícitos en `load_builtin`). `actions.bind` (Qt): `bind(env, {id: fn}, prepare)`,
  `install_shortcuts`, `menu_action` (teclas del registro en un QAction), `keys_for` (aquí entrarán los perfiles),
  `help_rows`, `palette_entries` (Ctrl+K del Shell las añade). Piloto: Graphics (`GraphicsView.action_handlers`;
  sus atajos, menús con teclas y la ayuda «?» salen del registro). Edits igual (`actions/edits.py`, 82 acciones;
  `edits_actions.attach(view)` en `EditsView.__init__` enlaza, instala las teclas con contexto de ventana y da la
  ayuda `help_text`; `RecipeHistory` = foto + documento de capas, el rollback es un paso más). Studio igual (S11,
  `actions/studio.py` + `studio_actions.attach`: las teclas de antes, `RecipeHistory` = foto o copia + ajustes; Intro y
  Esc del recorte siguen en la ventana). Fashion igual (`actions/fashion.py`, 35, todas las teclas `via="host"`: las
  ponen la ventana y el lienzo; `fashion_actions.attach` al final de `FashionView.__init__`; `RecipeHistory` = el
  proyecto en JSON, el rollback es un paso más; los menús son de `fashion_layout`). Events sigue con sus tuplas.
  Pruebas en `tests/test_actions.py` (incluida la lista de teclas que Graphics tenía antes).
  Todos los menús de Graphics salen del registro (22/12/2026; `GraphicsView.menu_bar`, cada entrada con `data` = id:
  Archivo, Buscatrazos `graphics.object.pathfinder.*`, Alinear `graphics.object.align.*`, Texto, Ver —Imán y Vista
  avanzada son casillas, `graphics.view.snap`/`advanced`—, Ventana y Bibliotecas `graphics.window.library.*`); las
  teclas `via="shortcut"` solo se leen en el menú (no se ponen dos veces). Pruebas en `tests/test_graphics_actions.py`.
  Graphics registra también Marca (`graphics.brand.*`: abrir el panel, aplicar fuentes y paleta, guardar
  paleta) y Efectos de texto (`graphics.textfx.<efecto>` de `graphics_textfx.FX`, a los textos elegidos en un
  paso, `GraphicsView.apply_text_fx`): salen en Ctrl+K y valen para recetas (`tests/test_graphics_actions.py`).
- `academy/` — PHOOTFLOW ACADEMY, capa transversal de aprendizaje (no es un entorno; diseño y entregas en
  `docs/academy_arquitectura.md`). B1 hecha, sin Qt: `academy.model` (ficha de tutorial JSON `schema` 1: título,
  resumen, guía Markdown `body_md`, nivel, minutos, resultado, `categories`/`envs`/`workspaces`/`actions` (ids del
  registro)/`techniques`/`programs`/`recipes`, `premium`, `origin` incluida/propia/importada/comunidad, versión;
  `sources` = URL + plataforma por dominio, creador, título, `embed` allowed/link_only; nunca se guarda el vídeo;
  `clean_tutorial` conserva claves desconocidas; `validate` avisa de lo desconocido y exige atribución;
  `search`/`matches`/`related`). Categorías como datos (`assets/academy/categorias.json` + las del usuario, árbol
  por `parent`). `academy.store.Store(cfg_dir)`: `%APPDATA%\PhootFlow\academy\` (tutoriales/<id>.json del usuario,
  que sustituyen a las incluidas de `assets/academy/tutoriales/`; borrar la copia la restaura), duplicar,
  exportar/importar `.pftutorial` (importada, sin pisar ids), JSON dañado apartado, «Mi aprendizaje»
  (`mi_aprendizaje.json`: favoritos, para luego, progreso que solo sube, historial limitado a `HISTORY`) y
  `problems` contra categorías, workspaces y acciones reales. Pruebas en `tests/test_academy.py`.
  B2 hecha (Qt, `academy/ui/`): `library.AcademyWindow(cfg_dir, host)`, ventana aparte y no modal (el proyecto
  sigue detrás) con Descubrir (disciplinas con su número, sigue donde lo dejaste, novedades), Tutoriales (buscar y
  filtrar por entorno, espacio, disciplina con subcategorías, nivel y solo gratuitos) y Mi aprendizaje; ficha
  `TutorialCard` (fuente con autor y «Abrir el original» en el navegador, solo http(s); herramientas del registro
  que se lanzan con `AB.run`; «Ir a <entorno>» con `host.switch`; guía Markdown en `QTextBrowser` sin seguir enlaces
  solos; relacionados; favorito, para luego, hecho, editar, duplicar, exportar, borrar o restaurar la incluida).
  `editor.TutorialEditor`: no guarda sin título, con URL no http(s) o fuente sin autor ni título; conserva acciones,
  categorías y fuentes que no conoce. Shell: botón «Academy» junto a «Espacios», Ctrl+K y `Shell.open_academy`
  (una sola ventana). Pruebas en `tests/test_academy_ui.py`.
  Escaparate (aprobado «A · Escaparate»): ventana sin marco con su barra (`TitleBar`), a la izquierda Descubrir /
  Tutoriales / Mi aprendizaje y las disciplinas con su número; Descubrir = buscador, destacado «Sigue donde lo
  dejaste · paso k de n» (`resume_text`, pasos = líneas numeradas de la guía) con «Hacerlo en <módulo>», «Para lo
  que tienes abierto» (módulo y carpeta del Shell) y Novedades; tarjetas `Tile`/`TileGrid` (imagen pintada con el
  degradado del módulo, `paint_thumb`); la ficha se abre a la derecha (`side`).
  B3 hecha: `academy.sources` (sin Qt) — `canonical` (YouTube a `watch?v=`, sin parámetros de rastreo), `fetch_metadata`
  por oEmbed público de YouTube y Vimeo (`OEMBED`; solo título y autor —no pisa lo escrito salvo `overwrite`—,
  duración y miniatura de `THUMB_HOSTS`; el `html` nunca; 404/401/403/410 = `availability` missing; sin red = lo
  guardado), `refresh_tutorial` (una incluida sin copia no se guarda) y `fetch_thumbnail` (https, hosts conocidos,
  JPEG/PNG/WebP, solo en memoria). Instagram, TikTok y el resto: solo enlace. En la interfaz, en un hilo
  (`academy.ui.bg.Background`): «Rellenar desde el enlace» en el editor y miniatura + «Actualizar datos» en la ficha.
  Pruebas con un servidor local en `tests/test_academy_sources.py`.
  B4 hecha: guías incluidas en `assets/academy/tutoriales/` (Events, Studio, Edits, Graphics, Vector, vectorizar,
  Library, Fashion: `fashion-prenda-estampada`, de Graphics a la ficha técnica y DTF; Flow: `flow-primer-album`,
  `flow-catalogo-csv`, `flow-revision-cliente`; `referencias-tablero-calco`, `vector-texto-trazado-simbolos` e
  `historial-ramas`),
  generadas con `python tools/crear_guias_academy.py` (se editan ahí, no en los JSON; fecha fija). Solo citan lo que
  existe: `tests/test_academy_guides.py` comprueba que validan, que los JSON son los del generador, que los nombres de
  botón y menú están en el código y que las teclas de Graphics son las del registro. Al cambiar una función o una
  tecla que cite una guía, actualiza su guía.
  C1 hecha (sin interfaz): recetas = pasos **declarativos** (`academy.recipe`: `{kind manual|assisted|automated, env,
  action, params, text_md, confirm}`; nunca código). `validate` contra el registro (acción, su entorno, parámetros
  con el esquema `Action.params`: type number/int/bool/str/choice, min, max, choices, required). Lo pedido no es lo
  que se hace: `effective_kind`/`plan` rebajan (acción desconocida o gesto → manual; `disk`/`destructive` o documento
  sin `undo="history"` → asistido; receta ni incluida ni propia y sin revisar → asistido; `confirm` → asistido).
  `required_grants`, `envs_of`, `too_new`. Almacén: `academy\recetas\<id>\receta.json` (el id es la carpeta: se
  comprueba), versiones anteriores `v<n>.json` (últimas `VERSIONS`), `restore_recipe_version`, `set_reviewed`,
  `duplicate_recipe` (una sin revisar sigue sin revisar), `.pfrecipe` (al exportar no viaja `reviewed`; al importar,
  «importada» y sin revisar), incluidas en `assets/academy/recetas/<id>.json`. Pruebas en
  `tests/test_academy_recipes.py`.
  C2 hecha: editor de recetas `academy.ui.builder` (`RecipeEditor(store, receta, parent)`, `edit_recipe` → la guardada
  o None): pasos a la izquierda; a la derecha tipo pedido (segmentado `seg`), entorno, acción del registro con
  buscador, parámetros del esquema (`ParamsForm`, conserva los que no conoce) y texto; cada paso dice cómo se hará
  de verdad (`recipe.plan`). Solo estilo de `docs/estilo_comun.md`. Entrada provisional: Ctrl+K
  «Academy: crear una receta…» (`Shell.new_recipe`); la ventana de Academy (escaparate A) es de la sesión del estilo.
  Pruebas en `tests/test_academy_builder.py`.
  D1 hecha: ejecutor guiado `academy.runner.Runner` (sin Qt; estados ready/running/paused/finished/cancelled,
  hecho/saltar/atrás/ir a, `blocked` con el derecho del entorno o de la acción y `offered_by`; `take_me` = entorno +
  la acción solo si es de vista, si cambia el documento dice la herramienta y las teclas; registro JSONL de ids y
  hechos en `academy\ejecuciones\`, `Store.run_logger`/`runs`, últimos `RUNS`) y panel flotante
  `academy.ui.runner_panel.RunnerPanel` («Llévame» por `Shell.switch`, la puerta; cerrar a medias = cancelada).
  Entrada: Ctrl+K «Academy: seguir una receta…» (`Shell.run_recipe`). Pruebas en `tests/test_academy_runner.py`.
  D2 hecha para Graphics: «Hazlo por mí» (`Runner.mode` AUTO/CONFIRM, `apply`, siempre con un clic; asistido, disco
  y lo que no se deshace se preguntan; aviso del documento antes del primer cambio, `needs_warning`/`arm`; si no
  cambió nada no cuenta como hecho) y «Deshacer la receta» (`undo_recipe` a los `checkpoints` por entorno). Historial
  común en `actions.bind`: `bind(…, history=)` con `token()`/`rollback(token)`/`describe()`, `AB.history(env)`;
  Graphics: `_RecipeHistory` + `history_token`/`history_rollback` (el rollback es un paso más: Ctrl+Z lo rehace).
  En los 7 módulos (22/12/2026, `tests/test_academy_doitforme.py`: aplicar y deshacer la receta con la vista real):
  Studio, Edits, Vector, Fashion y Flow con su `RecipeHistory`; Events con `events_actions.RecipeHistory` (marcas
  de las fotos: conservar, motivo, favorita; sin Ctrl+Z, así que sus pasos se preguntan y el rollback no es un paso
  más).
  E1 hecha (gestor de atajos): `academy.shortcuts` (sin Qt) — perfiles `{id, name, inspired_by, bindings}` (solo lo
  que cambia; `[]` = sin tecla) incluidos en `assets/academy/atajos/` y propios en `academy\atajos\` (mandan por id),
  activo en `activo.json`, `.pfatajos`; `actions.keymap` guarda el perfil en vigor y `AB.keys_for` lo lee (al abrir
  cada módulo: un cambio vale del todo al volver a abrir). `editable`: las `via` shortcut/menu y las `via="host"` que
  la ventana ya lee con `keys_for` (`HOST_READS`: Flow y Fashion; `HOST_PREFIXES`: todas las de Vector —`VectorView.
  _shortcuts` desde el registro y las herramientas con `vector_canvas.tool_keys`/`apply_profile`—); Supr/Retroceso de
  los lienzos y las del Shell no se cambian (`FIXED_WHY`). `clashes` al editar, `save` rechaza conflictos nuevos, `help_rows` = la ayuda en
  vigor (la «?» de Graphics). Editor `shortcuts_ui.ShortcutsEditor(cfg_dir)` en Ajustes › Atajos (`keys_ed`: el
  buscador y el módulo son los de Ajustes, los suyos se ocultan; `changed` vuelve a filtrar) y `KeyDialog`. Pruebas en `tests/test_shortcuts.py`.
  F1 hecha (analizador asistido sin IA, §4.10): `academy.analyzer` (sin Qt) — texto pegado + URL (solo
  `sources.canonical`, sin red) → borrador: pasos por línea numerada o frase, acción del registro por su nombre
  (`identificado`, con la cita) o por palabras (`inferido`, con el motivo; prefiere el módulo nombrado, «Illustrator» →
  Vector), si no paso manual (`desconocido`); números con unidad en `analysis["values"]` (ninguna acción declara
  parámetros aún). Siempre `origin` importada, `reviewed` False, `needs_review`, pasos `assisted` con `confirm`;
  `_repair` vuelve manual lo que `recipe.validate` no pasa. Proveedores tras `AnalyzerProvider` (hoy solo
  `Assisted`). Entrada: «Desde un tutorial…» del editor de recetas (`academy/ui/analyze_ui.py`,
  `RecipeEditor.add_draft`). Pruebas en `tests/test_academy_analyzer.py`.
- `updater.py` — modos `exe` (sustituye el .exe con un .bat), `source` (descarga `PhootFlow-src.zip`,
  verifica SHA-256, copia encima, pip si cambió `requirements.txt`, reinicia) y `dev` (clon git: solo avisa).
- `studio.py` / `studio_engine.py` — entorno **Studio** (tipo Lightroom): `StudioView` (biblioteca, lienzo con
  antes/después, histograma, paneles de sliders, historial, presets, exportar) y el revelado no destructivo
  `render(lin, ajustes)`. Ajustes por foto en `<carpeta>/.phootflow/studio/<foto>.json`. Presets propios en
  `%APPDATA%\PhootFlow\presets_studio\*.json` (＋ guarda; clic derecho: renombrar, exportar, borrar; «⋯»: importar
  presets de Lightroom .xmp/.lrtemplate con `SE.lightroom_to_settings` — solo las claves que trae, sin equivalente
  se cuentan como ignoradas — y LUT .cube a `luts\_comunes`, que también ve Events; «Importar…» junto al LUT). Las retocadas para
  Events (`_events_override`) se exportan con `export_events`: recorte de Studio en Entrega, los
  demás formatos en Formatos, como el resto; `fit_ratio` mantiene la proporción aunque cambie el giro. Proxy de 2048 px y
  borrador de 1024 px mientras se arrastra. `Shell` (app.py) aloja Events (`Main`) y Studio con el interruptor.
  Revelado afinado con LightCraft (S1, cifras en `docs/hoja_de_ruta/modulos_pendientes.md`; se mide con
  `python tools/medir_studio.py`, pruebas en `tests/test_studio_develop.py`): como su proceso V8, BB → ruido de
  luminancia (filtro guiado de la luminancia log) → exposición → neblina (velo limitado al propio píxel) → tono local
  en luminancia log (base de luces/sombras sin detalle fino `tone_base`, claridad, textura con la negativa al 67 %,
  nitidez de Lightroom con Cantidad/Radio/Detalle/Máscara `sharpen_detail`/`sharpen_mask`) → curva base; ruido de
  color = bilateral propio (mejor que el simple de LightCraft). `render(…, ppl, native, display)`: nitidez y ruido en
  píxeles del original (`native_long`; la vista reducida se parece a la exportación reducida; una zona ampliada pasa
  `ppl` de la foto entera) y una foto ya revelada (`is_display`: JPEG/PNG/TIFF o RAW solo con su JPEG) usa la curva
  `_display_lut` (sin cambios en neutro) y el hombro de la exposición. `StudioView._dev(ruta)` da esos argumentos.
  Curvas de puntos (S2, `tests/test_studio_curves.py`): `curve_pts` (maestra, conserva el tono como el
  `hue_preserving` de LightCraft) y `curve_r`/`curve_g`/`curve_b` (`CURVE_KEYS`, [[x, y]…] en sRGB 0..1; `curve_lut` =
  cúbica monótona de Fritsch–Carlson, plana fuera de los puntos; `point_curves` al final de `color_stage`); editor
  `studio.CurveEditor` encima de los cuatro deslizadores de «Curva tonal» (clic añade, arrastrar mueve, sacarlo o
  doble clic lo quita). `lightroom_to_settings` trae `ToneCurvePV2012[Red|Green|Blue]` (.xmp y .lrtemplate), la nitidez
  con Detalle y Máscara.
  Geometría (S3, `tests/test_studio_geometry.py`): Vertical, Horizontal, Distorsión, Aspecto, Escala y Desplazamiento
  X/Y (`GEO_KEYS`) con la cámara virtual de `perspective.py` (`geo_params`: ±100 = ±40°, Vertical negativo abre lo de
  arriba como en Lightroom; `persp_focal` = focal de la toma, se guarda al tocarlos). Con alguno activo,
  `geometry_stage` (giro incluido) sustituye a `engine.rotate`; fuera de la foto, blanco. `geo_size` = tamaño para
  la proporción del marco, `geo_region` = zona ampliada a resolución completa (igual al píxel), `geo_auto` = Upright
  (botones Nivel, Verticales, Completo y Quitar; aviso de proporciones de `proportion_report`). En los presets solo
  entra la distorsión; de Lightroom, `Perspective*` y `LensManualDistortionAmount`; `propagate` los copia con la geometría.
  Copias virtuales e instantáneas (S6, `tests/test_studio_snapshots.py`): una copia virtual es otra edición de la misma
  foto (`Item.copy` ≥ 1, «nombre (copia n)», Ctrl+' o clic derecho en la tira; ajustes en `studio/copias/<foto>.<n>.json`,
  `SE.settings_file`/`list_copies`/`new_copy`/`delete_copy`; solo la foto, no las copias, va a Events y al XMP). Las
  instantáneas son estados con nombre por foto o copia en `studio/instantaneas/` (`add_snapshot`, `apply_snapshot`
  conserva la valoración; sección «Instantáneas» bajo el historial: ＋, clic = volver con deshacer, clic derecho =
  actualizar, renombrar, borrar). Las dos van en subcarpetas: quien recorre `studio/*.json` solo ve fotos.
  Acciones (S11, `tests/test_studio_actions.py`): `actions/studio.py` (33, con las teclas de antes) y `studio_actions`
  (`handlers`, `RecipeHistory`, `attach` en `StudioView.__init__`): Ctrl+K, recetas de Academy y «Hazlo por mí».
  Memoria al exportar (S12): `python tools/medir_exportar_studio.py --mp 12 26 --x2 3 6` (cada caso en su proceso,
  pico de Windows); ≈ 250 B por píxel de la foto al exportar ×1.
  Corrección de lente (S4, `lens.py` sin Qt, `tests/test_studio_lens.py`): sección «Corrección de lente» antes de
  Geometría; `LN.lens_stage` al principio de `render`, sobre el lineal de la foto entera (las zonas ampliadas se
  corrigen antes de recortar, `StudioView._lens_full`). Viñeteo de la lente (`lens_vig` en EV hacia la esquina,
  `lens_vig_mid`) y aberración cromática lateral (`ca_red`/`ca_blue`, rojo y azul reescalados desde el centro;
  «Quitar la aberración cromática» = `lens_ca`, la mide `estimate_ca` por mínimos cuadrados en los bordes de fuera).
  La distorsión sigue en Geometría. `propagate`: grupo «lens».
  Perfiles de lente de Adobe (`tests/test_studio_lcp.py`): solo los .lcp **instalados** (`LN.lcp_dirs`: los del
  DNG Converter en `%ProgramData%\Adobe\CameraRaw\LensProfiles`, los del usuario y `%AppData%\PhootFlow\
  perfiles_lente`; ninguna base de datos de terceros). `index` (cabeceras, caché `lentes_lcp.json`), `find` por el
  LensModel de los EXIF (mejor el de la cámara y el de RAW o JPEG según la foto), `parse` (las tres formas del RDF),
  `resolve` = modelos a la focal (lineal entre las dos medidas) y al diafragma más parecido (ApertureValue en APEX).
  «Usar el perfil del objetivo» guarda `lens_prof` + `lens_prof_data` (con `for` = la foto; `LN.ensure` lo rehace
  si los ajustes vienen de otra foto, también al exportar; fuera de los presets) y Distorsión/Viñeteo del perfil
  (`lens_prof_dist`/`lens_prof_vig`, 0..200). `profile_stage`: viñeteo, distorsión con el zoom que no deja bordes
  vacíos (`_fill_zoom`) y aberración del perfil, antes de lo manual. Un DNG que trae el perfil de su objetivo
  (`tests/test_studio_dng_lens.py`) lo usa antes que un .lcp: `dng_profile` lee OpcodeList3/2/1 del IFD0 y sus
  SubIFD (`_tiff_tags`, sin librerías): WarpRectilinear (un plano por canal = también aberración, `dng_warp`) y
  FixVignetteRadial (`dng_vignette`), con las cantidades del perfil. Los ARW/NEF no traen nada de esto legible.
  Combinar fotos (S8, `studio_merge.py`, `tests/test_studio_merge.py`): con varias elegidas en la tira, clic derecho o
  Ctrl+K «Combinar en HDR…» (`stack.hdr`, ordenadas por la exposición de los EXIF) o «Combinar en panorama…»
  (`panorama.py`, común y sin Qt: registro con el Stitcher de OpenCV a ≤ 1600 px, composición propia en lineal float
  con `cv2.PyRotationWarper` esférica/cilíndrica/plana, fundido hacia los bordes, ganancia por solape `_gains` y el
  mayor rectángulo sin huecos `inner_rect`). En un hilo; el resultado es un TIFF de 16 bits nuevo junto a las
  originales (`<primera>-HDR.tif`/`-Pano.tif`, nunca pisa) que entra en la tira detrás de la primera (`add_photo`).
  Presets de Lightroom (S9, `tests/test_studio_lightroom.py`): `crs:Temperature`/`Tint` absolutos → `wb_k`/`wb_tint`
  (`wb_abs.py`, sin Qt: von Kries en sRGB lineal entre los blancos del locus de Planck, desde la luz de la toma
  `wb_asshot` = {for, k} con el neutro de la cámara y su DCP, si no `DEFAULT_K`; `WB.ensure` como el perfil de lente,
  fuera de los presets; nota y «Quitar» bajo Temperatura). Máscaras (`lr_masks.py`): graduado → lineal, radial →
  radial (el giro se aproxima), sujeto/cielo → IA, varias zonas = `parts`; pinceladas y rangos se cuentan como
  ignorados. `LRM.strip` quita las correcciones locales antes de leer lo global y `SE.merge_preset` **añade** las
  máscaras del preset a las de la foto. `propagate`: el grupo de color lleva `wb_k`/`wb_tint`.
  Calibración de cámara (S5, `tests/test_studio_calibration.py`): sección «Calibración de cámara» en Color
  (`CAL_KEYS`: matiz de las sombras y tono/saturación de los primarios rojo, verde y azul). `calibration_matrix` gira
  cada primario alrededor del eje gris (±100 = ±`CAL_HUE_DEG`, + = hacia el siguiente R→G→B) y lo aleja o acerca al
  gris de su luminancia; columnas escaladas para que el blanco siga blanco. `calibration_stage` en `tone_stage`, tras
  el balance de blancos; el matiz de las sombras (+ = magenta) solo por debajo del gris medio. Lightroom: `ShadowTint`,
  `RedHue`… `BlueSaturation`; `propagate`: grupo de color.
  Prueba de color (S7, `softproof.py` sin Qt, `tests/test_studio_softproof.py`): botón «Prueba» de la barra (clic =
  encender/apagar, clic derecho = perfil, intención, compensar el punto negro, simular papel y tinta, avisar de lo
  que no se imprime en azul; en QSettings `studio/proof_*`). Perfiles de salida RGB/CMYK/gris de Windows y de
  `%APPDATA%\PhootFlow\perfiles_icc` («Añadir un perfil ICC…», `usable` descarta los solo de entrada); LittleCMS con
  `buildProofTransform`. Fuera de gama = el croma que se pierde al ir y volver (ΔC > `GAMUT_DE`), no la diferencia
  total (los perfiles antiguos desplazan también los grises). Solo la vista, el antes y el zoom (`_proofed`); nada se
  guarda ni se exporta así. Espacio de trabajo amplio (S7 B, `color_spaces.py` sin Qt, `tests/test_studio_wide.py`):
  cada foto guarda `ws` (sRGB · Display P3 · Adobe RGB · Rec.2020 · ProPhoto; fuera de los presets; las nuevas toman
  `color_prefs.work_space()`). Con uno amplio Studio carga sin recortar (`SE.load_for` → `engine.load_linear(clip=False)`
  → `dcp.apply(clip=False)`: recorta en ProPhoto, no en sRGB; **solo Studio lo pide**, Events y el resto cargan igual
  que siempre), balance, calibración y tono van en ese espacio (`_tone_wide`, luma del espacio) y `color_stage` pasa
  por OkLab sin recortar y lleva al espacio de salida con `CS.gamut_map`; lo de después (curvas, detalle, LUT,
  efectos) trabaja con los valores ya codificados. La vista siempre sale en sRGB. Exportar en el espacio de salida
  (`studio/out_space`: sRGB, P3, Adobe RGB, ProPhoto) en JPG o TIFF de 16 bits con el ICC incrustado (`CS.icc`,
  matriz + TRC v2; `CS.write_tiff16`). Sin `ws` (Edits, Graphics, Events) `SE.render` da lo mismo que antes. Ajustes ›
  «Color» (`app_settings_ui._build_color`): espacio de trabajo, de salida y prueba de color (`color_prefs`, QSettings
  `studio/*`); «Cambiar en Ajustes ›» en el menú de «Prueba» y al exportar. `python tools/medir_studio.py --memoria`:
  24 MP, ProPhoto ≈ +11 % de tiempo, misma memoria. `SE.zone` = la zona ampliada de
  una foto de Studio con su lente y geometría (el zoom de Studio y, desde S3, el de la revisión de Events:
  `ReviewDialog._tile` → `_studio_tile` con las fotos de Studio; las demás siguen con `tile_fn`,
  `tests/test_review_studio_zoom.py`).
  Enlaces: si se llega a Studio con ida y vuelta (`shell_open.trip` con destino «studio» y sin función de vuelta:
  desde Edits, Graphics, Library…), la banda de arriba dice de dónde y ofrece «Volver a EDITS…» (`_sync_trip` al
  mostrarse, `_finish_trip` = guardar + `SO.go_back`); la de Events sigue con `edit_for_events`. «Versión ilustrada»:
  clic derecho › «Abrir directamente en VECTOR» (`illustration_to_vector`: perfil Plano sin diálogo, progreso con
  Cancelar, `vectorize_ui.save_as_vector_doc` y `Shell.open_in("vector", …, "studio", True)`). `tests/test_studio_links.py`.
  Encuesta (S6, `survey.py`, `tests/test_studio_survey.py`): con 2 o más elegidas en la tira, N, Ctrl+K o clic
  derecho › «Encuesta: verlas a la vez» = rejilla en lugar del lienzo (`survey.grid`/`cells`: la celda más grande),
  cada una revelada con sus ajustes en un hilo (`SURVEY_PX`, con la prueba de color si está puesta; antes la
  miniatura). Clic = la activa (0–5, P, X y U la valoran: `_targets`), × = fuera de la encuesta, doble clic = abrirla
  sola, N o Esc = salir.
  Máscaras (`masks.py`): zonas en `m["parts"]` de cualquier tipo que suman, restan o intersecan (`build` combina,
  `build_one` una zona), `invert` por zona e `invert_all` para la máscara; color dentro de la máscara (HSL por
  colores, gradación por tonos, presencia y curva tonal); guías sobre el lienzo (`_paint_gizmo`: líneas de la lineal,
  elipse de la radial, círculo del punto) que se arrastran. Botón «B/N» (V) en la barra. En la revisión de Events,
  las fotos de Studio se recortan y pasan a B/N guardándolo en su edición de Studio.
  Color selectivo (botón «Color», C; `splash*` en los ajustes, `splash_stage`): los tonos elegidos con el cuentagotas
  o los botones de color (OkLCh, `splash_hues`) y/o una máscara (`splash_mode`/`splash_mask`) se quedan en color y
  el resto pasa al B/N del estilo elegido; «Proteger la piel», y el ojo muestra la selección (`_splash_view`).
- `edits.py` / `edits_engine.py` — entorno **Edits** (tipo Photoshop): `EditsView` (herramientas, lienzo con zoom,
  capas, propiedades, historial, exportar) y el motor de capas paramétricas (`compose`, `Compositor` con caché
  por prefijo): corrector/tampón/relleno, piel, ojos y luz, licuar, fondo (persona IA, objeto GrabCut o color),
  texto, logo e imagen (arrastrada desde el Explorador; copia en `edits/capas/`). Trabajo en
  `<carpeta>/.phootflow/edits/<foto>.json`. Fotomontaje: las capas de imagen van en su sitio de la pila (los
  ajustes de encima las afectan), con máscara de capa, máscara de recorte (`clip`), transformación libre
  (`quad`, Ctrl+T), lienzos en blanco (`new_canvas`, en `edits/lienzos/`, fuera de Events), capas de pintura
  (`paint`: pincel B y borrador E, presión de tableta, caché incremental) grupos (`group` + `parent`, Ctrl+G), efectos de capa (`fx`: sombra, resplandor, desenfoque y movimiento)
  y rayos de luz (`rays`). Retrato: capa `portrait` (automática en todas las caras: dientes, ojos, iris, labios,
  colorete, igualar tono, dodge and burn guiado `SCULPT` y ojeras `undereye`: media luna bajo el párpado
  inferior que toma la luz y el color del pómulo; las capas guardadas sin la clave valen 0, `PORTRAIT_OLD`), Filtro › «Retoque de retrato en un clic» y
  «Quitar imperfecciones» (`find_blemishes`: diferencia de gaussianas en L y a* dentro de `blemish_skin`, manchas
  redondas de 0,2–1,6 % del ancho de la cara → `blemish_ops`, trazos del corrector con `"auto": True` en la capa
  «Imperfecciones (automático)»), franja de sugerencias al abrir una foto (`retouch_hints`: granos, ojeras,
  dientes amarillentos; un solo hilo, `_hints_loop`). En Events, «Retocar retratos» (chip `Main.c_portrait`,
  `Settings.portrait`, clave `portrait`; `ph.retouch` en la revisión): `E.portrait_fx` → `EE.auto_portrait` (piel +
  retrato) sobre el revelado de Events, en todos los formatos y en el B/N; con caras de ≥ 5 % del ancho
  (`photo_retouch`). Informe: `docs/retoques_whitewall.md`. Selecciones
  y máscaras por partes con IA (`{"type": "part"}`, `EE.PARTS`; la barba es `masks.beard_alpha`), ajustes
  `sharpen`, `vignette` y `hair` (Pelo y barba) y corrector con `freq` color/textura y opacidad (`opa` en el trazo, regulador «Opacidad»; sin la clave, el de siempre); modo «Pelos sueltos» del corrector (op `hairs`: `stray_hair_mask` = líneas finas por
  `hair_lines`, sin el pelo de MediaPipe `_main_hair`, rellenas con `cv2.inpaint`; `tests/test_edits_hairs.py`). Las imágenes y pinturas se componen solo en su caja; la caché retoma el paso guardado
  más alto y guarda el de debajo de la capa elegida (`Compositor.focus`); al arrastrar, borrador a 1024 px. `attach_studio_button` añade «Editar en Edits» a Studio sin tocar
  studio.py.
  Interfaz al estilo de PhotoCraft (ArtCraft): `edits_ui.py` (panel de capas, Curvas/Niveles, pestañas) y
  `edits_adjust.py` (capas de ajuste y modos de fusión portados de PhotoCraft, MIT/Apache-2.0); selecciones
  y máscaras con `edits_engine.selection_mask`.
  Herramientas al estilo del Photoshop actual, sin IA en la nube: ajustes Claridad, Borrar neblina (canal oscuro
  + filtro guiado), Granulado, Volver a iluminar (foco movible con V), Reajuste (`A.LOOKS` con un regulador) y
  Relleno de color; varita (`wand_mask`, a 1024 px), bote de pintura (capa «solid» con máscara de varita), parche
  (op `heal` con `sel` y `src`), «Armonizar» en capas de imagen (`harmonize`, Lab), pinceles de medios naturales
  (`BRUSHES`, `st["b"]`; los trazos nuevos llevan el pincel de `draw/` en `st["draw"]` y los pinta `edits_draw`, ver abajo) y exportar «Ampliar ×2» (`upscale`, Lanczos + borde, por franjas). Pruebas en
  `tests/test_edits_tools.py`.
  Pincel con el motor común (`edits_draw.py`, `tests/test_edits_draw.py`): el modo del pincel = los seis de antes
  (`LEGACY` → su pincel de la biblioteca; Redondo = punta redonda con la dureza de la barra) y toda la biblioteca de
  `draw.library` (`lib:<id>`, también importados y de pintura húmeda; `EditsView.brush_lib`). El trazo guarda el pincel
  entero en `draw` y `paint_rgba` lo pinta con `make_stroke` sobre lo que ya hay en la capa (difuminar mezcla con los
  trazos de debajo), en 0..1 como siempre. Los trazos de antes, sin `draw`, se pintan con el código de antes: una
  prueba guarda su huella.
  Quitar con un clic (D2, `edits_remove.py`, `tests/test_edits_remove.py`): Edición › «Quitar con un clic…»
  (`edits.edit.remove_click`; con selección, la quita) y clic en la foto: `propose` = la persona bajo el clic o el
  objeto (GrabCut en el marco de la zona del mismo color; si no, esa zona), con margen, como lazos que se pueden
  retocar; Intro lo quita con LaMa en una capa de retoque **nueva** «Quitar (…)» (`remove_op`/`remove_layer`), que se
  deshace o se borra. Más del 45 % de la foto no se propone.
  Objetos inteligentes y ajustes de capa reutilizables (D3, `edits_smart.py` sin Qt + `edits_smart_ui.py`,
  `tests/test_edits_smart.py`): una capa de imagen traída de fuera recuerda su original (`lay["link"]` = orig, sha,
  tamaño y fecha; la capa sigue usando su copia de `edits/capas/`); `state` ok/modified/missing, aviso al abrir la
  foto, «Actualizar desde el original» (otra copia, la capa no se mueve), «Volver a enlazar…», «Quitar el enlace»
  (Propiedades de la imagen; Capa › «Actualizar objetos inteligentes»). Capa › «Guardar ajustes de capa…» guarda la
  capa elegida o todas las que valen en otra foto (`propagate.EDITS_COPYABLE` sin imágenes; máscaras solo de IA) en
  `%APPDATA%\PhootFlow\edits_capas\<id>.json`; «Aplicar ajustes guardados…» a esta foto o a las elegidas en la tira
  (`apply_to_photos`: una segunda vez sustituye, `_preset`). Acciones `edits.layer.smart_update`/`save_preset`/
  `apply_preset`/`apply_preset_photos`.
  Texto con formato y en arco (D4, `edits_text.py` + `edits_text_ui.py`, `tests/test_edits_text.py`): la capa `text`
  admite `runs` (los tramos de Graphics: negrita, cursiva, subrayado, tachado, color, tamaño; maquetado con
  `G._text_layout`, editor `graphics_richtext_ui.RichTextBox` + `selection_bar` en Propiedades) y `align`, y
  `on_path` = {bend −100..100, flip}: «Curvar» escribe el texto en un arco (±100 = círculo) con `vector_textpath`
  (`arc_sub`; en arco no hay formato por tramos, como en VECTOR). Las capas sin eso se pintan con Pillow como siempre.
  Soltar un `.pfvector` o un SVG en Edits (o Capa › Nueva › «Dibujo de VECTOR o SVG…», `edits.layer.place_vector`;
  `edits_vector.py`, `tests/test_edits_vector.py`): capa de imagen con el dibujo pintado por `vector_render` a PNG
  (`SIDE` px, sin fondo de mesa) en `edits/capas/`; el SVG siempre con `parse_svg(untrusted=True)`. Es un objeto
  inteligente (`lay["vector"]` = kind y mesa): «Actualizar desde el original» lo vuelve a pintar
  (`edits_smart._bring`); un .pfvector tiene «Editar en VECTOR» (`Shell.open_in`, con vuelta a Edits).
  Muchas capas de imagen (D9, `python tools/bench_edits.py`): la imagen de cada capa se guarda una vez como RGBA
  uint8 ≤ `SRC_MAX` (`_cutout_arr`; JPEG por OpenCV ya reducido, `_read_jpeg`) en una caché por memoria
  (`CUT_CACHE_MB`) y el trozo escalado en otra (`_PATCH_CACHE`); escalar y girar premultiplicado con OpenCV
  (`_resize_rgba`, `_rotate_rgba`); `prefetch` abre en hilos las que faltan; `Compositor(limit=0)` al exportar y tope
  `MAX_MB`. 30 capas de 26 MP: primera vista 21 → 2,1 s, cambiar la de abajo 20 → 0,6 s, exportar 7,8 s y 1,9 GB.
  Pruebas en `tests/test_edits_perf.py`.
- `graphics.py` / `graphics_engine.py` — entorno **Graphics** (Canva + Illustrator): diseños JSON en
  `%APPDATA%\PhootFlow\diseños`, varias páginas, kit de marca (`diseños\marca.json`), plantillas, capas,
  grupos, imán, texto curvo, pluma y nodos, Buscatrazos, QR, quitar fondo
  (PNG aparte en `diseños\recortes`), vectorizar (OpenCV) y PDF de imprenta (sangrado, marcas, CMYK simple).
  Un solo pintor (`paint_element`) para lienzo y exportación.
  Comunes con Vector (G3): el imán (`snap_core.py`, sin Qt: `G.snap`, Flow y `vector_snap`), el Buscatrazos
  (`vector_bool.boolean_qpaths`: `G.pathfinder` deja curvas editables en el elemento «vector» de siempre) y el
  importador SVG (`svg_to_vector` sobre `vector_svg.parse_svg(untrusted=True)`). Exportar SVG y el historial
  (`graphics_history.Snap`) siguen aparte: decisión de G3. Pruebas de no regresión en `tests/test_snap_core.py`,
  `test_pathfinder_core.py` y `test_svg_import_core.py` (contra `tests/data/svg_graphics_old.py`).
  Ventana repartida (G12): `graphics.py` = `GraphicsView` (construcción, menús, documento, historial, añadir y
  editar), que hereda de `PropsMixin` (`graphics_view_props`: Propiedades y Capas), `ToolsMixin`
  (`graphics_view_tools`: efectos, quitar fondo, vectorizar, exportar, páginas) y `BrandMixin`
  (`graphics_view_brand`: panel Marca); `graphics_style` (VC, QSS, iconos), `graphics_color` (ColorButton),
  `graphics_canvas` (ElementItem, Canvas), `graphics_widgets` (TaskBar, PhotoList) y `graphics_dialogs`
  (Vectorize/Background/ExportDialog). `graphics` los reexporta: `graphics.<nombre>` sigue valiendo.
  Páginas seguidas en el lienzo como en Canva: la activa en (0, 0) con sus elementos vivos, las demás encima y
  debajo como imágenes en caché (`Canvas.page_rect`/`_page_image`); clic o desplazarse a otra la activa sin saltar
  (`keep_view_switch`). Rueda = desplazar, Ctrl+rueda = zoom. Cuadrícula para ordenarlas (`graphics_pages.py`).
  El historial no guarda la página activa (`_snap`); deshacer va a la página que cambia.
  Cada paso es un `graphics_history.Snap` (cabecera + JSON por página): las páginas que no cambian comparten
  el texto con el paso anterior (30 páginas y 200 pasos: de 70 MB a 2,4 MB, igual de rápido;
  `tools/bench_graphics_history.py`); `changed_pages` sin volver a serializar, `trim` = 200 pasos / 120 MB.
  Texto enriquecido: `el["runs"]` (tramos con b/i/u/s/color/k; si no suman `el["text"]` se ignoran) y
  `el["list"]` (viñetas o números con sangría francesa), en `_text_layout` con FormatRange; contornos por color
  (`text_color_paths`). Editor en Propiedades: `graphics_richtext_ui.py`.
  `graphics_magic.py` (+ `_ui`): «Estilos» (paleta + fuentes por papel de cada color, y espejo) en el panel Diseño,
  y «Diseñar con las fotos de la sesión»: lee el análisis de Events (`Editadas/.phootflow`), ordena las fotos
  (nitidez, ojos, caras; descartadas al final; gemelas por dHash detrás; usa la editada de Entrega/Color si
  existe) y propone carrusel, álbumes y plantillas rellenas (vistas previas con las miniaturas de Events).
  Lienzo al estilo Canva: barra contextual fija encima (`TaskBar`: fuente, tamaño, color, N K S, lista, efectos,
  recortar, editar foto, voltear, transparencia, animar, posición), escribir en el lienzo con doble clic
  (`InlineTextEditor` en graphics_richtext_ui), recortar la foto con doble clic (`Canvas.cropping`, rueda = zoom)
  y ajustes rápidos (`el["adj"]`, `G.adjust_rgb`; `flip_x`/`flip_y`). `ImageCache` decodifica (o revela el RAW)
  una vez a ≥ 2048 px como base y saca de ahí tamaños y filtros; el lienzo pide sin esperar (`wait=False`, hilo y
  señal `_Loader`). Imán con varios y al escalar, distancias al mover, Alt+arrastrar duplica, Ctrl+C/V con el
  portapapeles de Windows (`CLIP_MIME`), selector de color con cuentagotas, Subidos (`diseños\subidos`, RAW
  enlazados en `enlaces.json`), paletas de marca (`brand["palettes"]`, `M.style_from_palette`), capas con
  miniatura/ojo/candado y grupos plegables, «Redimensionar» con reflujo (`G.reflow`) y atajos en todo el editor
  (`shortcut_table`). Animaciones de entrada (`el["anim"]`, `G.ANIMS`, `anim_state`), duración por página
  (`pages[i]["dur"]`), vista previa ▶ y vídeo MP4 (`export_video`, mp4v de OpenCV) o GIF/WebP animado.
  Foto + formas/textos: «Recortar con la forma» (intersect) o «Restar de la foto» (`G.cut_image`, `el["cuts"]`
  en coordenadas de la foto, siguen al escalarla; `cut_src` para «Quitar recortes»). «Intercambiar» (`swap_places`):
  dos fotos cambian de foto, el resto de sitio. Asas: `ElementItem.shape` une las piezas (con addEllipse sobre
  addRect la regla par-impar dejaba un agujero en cada asa y no se podía escalar).
  `graphics_templates.py`: 47 plantillas propias por grupos (bodas, comunión, fiestas, deporte, negocio, redes,
  impresión, copias) con fuentes de Windows; se registran en `G.TEMPLATES`/`TEMPLATE_SIZE`/`TEMPLATE_GROUP`.
  Pestaña **Elementos** (`graphics_elements.py` + `graphics_online.py`): gráficos y stickers de Iconify (solo
  colecciones de licencia comercial; GPL y animadas fuera), convertidos a vector editable con `svg_to_vector`
  (lo lee el importador de Vector; degradados lineales/radiales simples → `sp["grad"]`; máscaras, recortes,
  filtros, patrones, texto e imágenes → PNG), fotos de Openverse (CC comercial) y Pexels (clave del usuario, cifrada con DPAPI en `online\pexels.bin` —`Store.pexels_key`/`set_pexels_key`; la de antes en `ajustes.json` se migra al leerla—; también en Ajustes › Almacenamiento y nube), fuentes de Google
  Fonts (TTF); caché en `%APPDATA%\PhootFlow\online`, crédito de autor y licencia en `el["credit"]`.
  Fuentes: catálogo completo de Fontsource (~2 000, Google y otras libres) + Fontshare (ITF FFL), cada nombre
  pintado con una muestra TTF que se baja al verse; «Mías» (`online\fuentes\_mias`, licencia «libre/personal/?»
  sacada del léeme en `licencias.json`) por «Añadir fuentes…» o vigilando Descargas (`QFileSystemWatcher`: el
  zip que bajas de DaFont entra solo; DaFont prohíbe buscar/descargar por programa en su robots.txt, no se
  raspa). Opción de instalar en Windows por usuario (HKCU, sin admin). Exportar avisa si hay fuente «personal».
  Efectos de texto (`graphics_textfx.py`, `el["tfx"]`; panel en `graphics_textfx_ui.py`): sombra, elevar, eco,
  contorno, fondo, desalineado, hueco, neón, distorsión, resplandor y 3D, más 18 estilos (fuente + color + efecto).
  Los desenfocados no pasan a contornos en el PDF.
  Dibujos de VECTOR enlazados (`graphics_vector_link.py`, §4.2 de `docs/hoja_de_ruta/enlace_modulos.md`): un
  `.pfvector` se coloca **enlazado** (Archivo › «Colocar un dibujo de VECTOR…» o soltándolo) como vector editable
  si el SVG de la mesa se convierte, si no PNG en `diseños\vectores_enlazados`; `el["link"]` = {kind, orig, board,
  sha = `vector_sig`, lo que se ve de la mesa}. Al abrir el diseño avisa si cambió (`summary`); «Actualizar desde
  VECTOR» (`refresh`: mismo id, giro y caja, en un paso de Ctrl+Z) y doble clic / «Editar en VECTOR» =
  `Shell.open_in("vector", …, volver=True)`. Acciones `graphics.file.place_vector`, `graphics.object.update_vector`
  y `graphics.object.edit_in_vector`. Pruebas en `tests/test_graphics_vector_link.py`.
- `vector*.py` — entorno **Vector** (ilustración al estilo Illustrator/Affinity/Inkscape), aparte de Graphics.
  Motor sin Qt: `vector_model` (documento JSON `.pfvector` en `%APPDATA%\PhootFlow\vectores`, guardado automático:
  mesas de trabajo, capas = grupos hijos de la raíz, nodos rect/ellipse/polygon/line paramétricos, path con los
  nodos de Graphics p/i/o, image, group; matriz SVG por nodo), `vector_geom` (matrices, formas → Bézier, cajas
  exactas, partir/insertar nodos, ajuste de Schneider para el lápiz, alinear/distribuir, `baked`: la escala pasa a la
  geometría para que el trazo no se deforme; `selection_frame` gira el marco con un objeto girado),
  `vector_history` (transacciones con operaciones set/ins/del sobre los propios dicts; un arrastre = un paso; `merge`
  funde flechas y reguladores), `vector_ops` (todo cambio del documento: agrupar, ordenar, alinear, estilos…) y
  `vector_svg` (SVG propio en los dos sentidos: lo paramétrico en `data-pf-*`; importa estilos/CSS por clase,
  herencia, unidades, viewBox, use/symbol, arcos; filtros se cuentan como ignorados; rechaza `<!ENTITY>`). `vector_render` es el único pintor (lienzo y PNG) y el `hit_test`;
  `vector_canvas` la interacción (selección con asas y giro, imán a mesas y objetos, selección directa de nodos,
  pluma, lápiz, formas, cuentagotas, mesas, mano, zoom; portapapeles propio + SVG); `vector.py` la ventana
  (`VectorView`). Las imágenes colocadas se copian a `vectores\recursos`. Pruebas en `tests/test_vector.py`.
  Texto (`text`: x, y = línea base, fuente, tamaño, grosor, cursiva, alineación, interlineado, espaciado en ‰ de em):
  herramienta T con cuadro flotante sobre el lienzo (`_TextEditor`, se ve al teclear), panel «Texto»; contorno con
  las letras de Qt a 100 px (`VR.text_qpath`, `VG.TEXT_OUTLINE`); al escalar sin deformar cambia el tamaño de letra;
  «Convertir a contornos» = convertir a trazado (Ctrl+Mayús+O); SVG `<text>`/`<tspan>` en los dos sentidos o en
  contornos al exportar (imprenta). Buscatrazos (`vector_bool.py`): unir, menos frente, intersecar, excluir con
  QPainterPath a 4000 u y las curvas reajustadas (esquinas + `fit_curve`, rectas que siguen rectas); estilo del de
  arriba (del de abajo en menos frente). Trazado compuesto (Ctrl+8, par-impar) y liberar (`VO.make_compound`/
  `release_compound`). Las pruebas cargan las fuentes de `%WINDIR%\Fonts` en offscreen (`QT_QPA_FONTDIR`).
  Degradados (`vector_paint.py`, sin Qt): relleno y trazo = None, "#RRGGBB[AA]" o un dict lineal/radial con paradas
  `{"o", "c"}` y coordenadas en unidades de la caja de la geometría (como objectBoundingBox: siguen al objeto al
  escalar u hornear); radial con `ry` opcional (círculo en un objeto no cuadrado), `spread` pad/reflect/repeat.
  Nunca se modifican en su sitio (`with_*` devuelven otro dict). `VR.paint_brush` los pinta; SVG los escribe en
  `<defs>` y lee los de otros programas (href, userSpaceOnUse, gradientTransform aproximado, stop-opacity).
  Editor en Apariencia (`vector_gradient_ui.py`: relleno/trazo, plano/lineal/radial, barra de paradas, ángulo,
  invertir) y herramienta Degradado G en el lienzo (trazar arrastrando, mover inicio/fin, centro, radios y foco).
  Precisión: `doc["guides"]` (`{"id","axis","pos"}` en coordenadas del mundo, pasan por el historial),
  `doc["grid"]` (`size`, `every`) y `doc["view"]` (reglas, ver/bloquear guías, cuadrícula, imán, imán a nodos y
  objetos, imán a la cuadrícula; se guarda con el documento, fuera de deshacer). Reglas de 20 px con el cero en la
  mesa actual (`vector_snap.ruler_steps`); arrastrar desde una regla crea una guía, soltarla en la regla la quita,
  doble clic = posición exacta, «Guías en lo elegido». El imán (`vector_snap.py`, sin Qt: `targets`, `snap_point`,
  `snap_delta`, `snap_value`) pega a nodos, esquinas y centros de cajas, guías, mesas y cuadrícula al mover (el
  punto agarrado), dibujar formas, la pluma, mover nodos y escalar sin giro; Ctrl al arrastrar lo suspende. Menú
  Ver (icono de regla): Ctrl+R, Ctrl+Alt+R, Ctrl+', Ctrl+U, Ctrl+Mayús+'. Capas arrastrables (`LayerTree`,
  `VO.move_into`: encima/debajo, dentro de un grupo o capa soltando encima, capas entre sí; sin moverse en el dibujo).
  Simetría en vivo (`vector_symmetry.py`, sin Qt): `g["symmetry"]` en un grupo o capa (`v`, `h`, `vh`, `radial`,
  `kaleido`; n, centro y ángulo en coordenadas del grupo); las copias **no son nodos**: `VR.paint_node` repite los
  hijos con `VSY.transforms` (no se eligen ni cuentan en cajas), el SVG las exporta aparte (`data-pf-symcopy`, se
  saltan al reimportar) y guarda `data-pf-symmetry`; `VO.set_symmetry`/`expand_symmetry` (deshacer). Interfaz en
  `vector_symmetry_ui.py`: botón de la barra (grupo elegido o capa activa), ejes discontinuos en el lienzo
  (`paint_axes`) y la unidad del grosor (`doc["view"]["stroke_unit"]` px/mm/pt, Ver › Unidad; el estilo guarda px).
  Pruebas en `tests/test_vector_symmetry.py`.
  Interfaz al estilo de Affinity (`vector_studio.py`, código e iconos propios): `PALETTE` = los tokens de `theme.py`
  (alrededor de las mesas `T.BG`, reglas `T.CHROME`; `VC.CANVAS_BG`/`RULER_BG`), modos (`PERSONAS`: Vector, Pincel con menos herramientas, Exportar con el panel
  Exportación: mesas × PNG en varios tamaños + SVG a una carpeta, `export_names`, `VectorView.export_batch`), barra de
  contexto (`ContextBar`: relleno/trazo/grosor, forma, texto, suavizado del lápiz `pencil_smooth`, mesa, vista; la
  pista de la herramienta cuando no hay más), herramientas agrupadas (`ToolGroupButton`, `TOOL_GROUPS`: las formas;
  mantener pulsado o clic derecho) y paneles acoplables (`DockHost` = QMainWindow interno; Color con relleno/trazo
  en dos círculos, saturación/brillo, tono y opacidad; Muestras = `doc["swatches"]` + usados + paleta; Trazo;
  Degradado; Capas con opacidad; Transformar; Historial con salto a cualquier paso; Navegador). Distribución de
  cada modo en `%APPDATA%\PhootFlow\vector_interfaz.json`; Ver › Paneles los enseña o restablece. Ctrl+Alt+1/2/3.
  Pincel vectorial (`vector_brush.py`, sin Qt; herramienta B): nodo `brush` con la línea central `pts` =
  [[x, y, presión]…], `size` (grosor máximo) y `brush` (ajustes: `min`, `gamma`, `taper_s`/`taper_e`, plumilla
  `angle`/`ratio`, `velocity`); el contorno (`outline_subs`, Catmull-Rom + radio por punto, con caché) se rellena con
  `style["fill"]`, así que caja, imán, Buscatrazos, a trazado y SVG (contorno + `data-pf-type="brush"`/`data-pf-pts`
  para reabrirlo) funcionan sin más. Presión de la tableta en `VectorCanvas.tabletEvent` (con ratón, la velocidad
  adelgaza), estabilizador (`Stabilizer`, media móvil que termina en el último punto), `simplify` al soltar; 7
  pinceles (`PRESETS`); [ y ] cambian el tamaño. Panel «Pinceles» (`VST.BrushPanel`) y grupo «brush» de la barra de
  contexto; con trazos de pincel elegidos, pincel/tamaño/opacidad se les aplican (`VO.set_brush`, sin tocar la
  línea central). El pincel activo se guarda en `vector_interfaz.json`; `DockHost.state` lleva la lista de paneles
  y una distribución con otros paneles se descarta.
  Retoque de líneas (`vector_retouch.py`, sin Qt): «líneas» = trazos de pincel, líneas y trazados sin relleno (las
  formas rellenas no se tocan: Buscatrazos). Cada una se recorre como pistas (`Track`: polilínea en el mundo + `u` =
  índice de la línea central densa del pincel o segmento + t de la Bézier, con cortes afinados por Newton sobre la
  curva, `refine`), se quitan intervalos de `u` y `rebuild` hace los nodos que quedan en el mismo sitio de la pila
  (los trazados conservan sus curvas exactas; un cerrado se abre; sin restos más cortos que su grosor). Borrador E
  (`erase_mode`: zona `erase_capsule` sin huecos, línea entera `erase_lines`, hasta el cruce `erase_to_cross` con los
  cruces de todas las líneas y consigo misma; tamaño en px de pantalla, «Solo la capa activa»). Corregir grosor W
  (solo pincel; Alt adelgaza): al tocarlo, `flat_pressure` (grosor sin presión 0 y tamaño ×2 para poder engordar),
  `adjust_width` con caída en campana hacia 0/1 y al soltar `fit_size` + `simplify`. Simplificar (Ctrl+Alt+L, barra
  con tolerancia en px): pincel con `VB.simplify`, trazados reajustando entre esquinas (`simplify_subs`). Un arrastre
  = un paso del historial; sin cambios no se registra.
  Con simetría en la capa activa (`vector_symmetry`), lo que se está dibujando con pincel, lápiz o pluma se ve
  repetido al momento (`VectorCanvas.symmetry_screen`: copias como QTransform de pantalla, `_with_symmetry`).
  Relleno K (`vector_fill.py`, sin Qt, OpenCV): rasteriza las líneas (pincel + todo lo que tiene trazo; no los
  rellenos del bote, `node["bucket"]`) en la mesa del clic, cierra huecos con la transformada de distancia
  («Cerrar huecos» en px de pantalla), toma la zona del clic y la devuelve a curvas (con agujeros, evenodd) debajo
  de las líneas de la capa activa; clic en la misma zona de un relleno = cambiarle el color. Generador de formas
  Mayús+M (`vector_builder.py`): regiones de los solapes de lo elegido (como el Buscatrazos, a `WORK` unidades);
  arrastrar une, Alt borra, lo demás queda en formas sueltas con el estilo de la de arriba.
  Reglas de perspectiva (`vector_perspective.py`, sin Qt): `doc["perspective"]` = None o {`mode` 1/2/3, `vps`} en
  el mundo (pasa por el historial, como las guías; no va al SVG); «Ver las reglas» y «Los trazos siguen la
  perspectiva» en `doc["view"]` (`persp`, `persp_snap`). Direcciones: 1 punto = al punto, horizontal y vertical;
  2 = a cada punto y vertical; 3 = a los tres. Línea y pluma se pegan a la más parecida (`constrain`); lápiz y pincel
  eligen dirección tras `LOCK_PX` de recorrido y todo el trazo va por ella (`Lock`); Ctrl al dibujar = libre.
  Herramienta Mayús+P: arrastrar un punto de fuga (el horizonte sigue recto; Alt lo inclina) o el horizonte. Rayos
  de color por punto recortados a las mesas, botón de la barra superior y grupo «perspective» de la barra de contexto.
  Expandir trazo y desplazar trazado (`vector_offset.py`, QtGui sin ventanas): `expand_stroke` pasa el trazo (grosor,
  puntas, uniones, discontinuo) a forma rellena calculándolo en local y por la matriz del objeto, como se pinta (con
  relleno: grupo relleno + trazo; pincel: a trazado); `offset_path` añade encima un contorno a `d` del mundo (− =
  hacia dentro; esquinas en punta/redondas/biseladas; líneas y abiertos: el contorno de una línea de 2·|d|). Con
  `QPainterPathStroker` a `VBO.WORK` y el reajuste del Buscatrazos, más `_decimate`/`_split_smooth_chords` (las
  uniones redondas de Qt dejan dientes y cuerdas que se tomarían por esquinas). Acciones para la ventana en
  `vector_offset_ui.py` (`expand`, `offset_dialog` con vista previa en el lienzo); los menús los pone la sesión de
  diseño. Pruebas en `tests/test_vector_offset.py`.
  PDF (`vector_pdf.py`, QtGui sin ventanas): una página por mesa a su tamaño real (px a 96 por pulgada), con el
  mismo pintor (`VR.paint_document`): vectores, degradados y texto en contornos; fotos, pintura y lo que se compone
  aparte, como imagen a `res` ppp (`has_raster` lo dice). Sangrado con el fondo de la mesa extendido, marcas de
  corte, TrimBox/BleedBox con `production.add_page_boxes` (página en puntos enteros, el sobrante a la derecha y
  abajo) e informe `production.inspect_pdf`. RGB, sin PDF/X. `preview` = la página como imagen. Diálogo en
  `vector_pdf_ui.py` (`export_dialog`); el menú lo pone la sesión de diseño. Pruebas en `tests/test_vector_pdf.py`.
  EPS, PostScript y DXF (`vector_export.py`, QtGui sin ventanas; entrada `export(doc, ruta, boards, separate, cmyk,
  icc, res)` → (archivos, `Report`), formato por la extensión): recorre el documento con las reglas de `vector_render`
  (visibilidad, simetría, `clip`, máscaras de forma, texto en contornos). EPS = una mesa por archivo (`-<mesa>.eps`),
  .ps = una página por mesa; trazados, trazo completo, degradados nativos (LanguageLevel 3, `shfill`), imágenes con su
  transparencia como recorte, RGB o CMYK (`color_cmyk`); sin transparencias (el informe las cuenta). DXF R12 en mm:
  un contorno por objeto en una capa por color, recortes aplicados a los rellenos; un archivo por mesa o todas en uno
  (`separate=False`, capa MESAS). Reutiliza `export_formats` (`_aci`, `_write`). El menú, la sesión de diseño.
  Pruebas en `tests/test_vector_export.py` (un intérprete mínimo del PostScript escrito lo compara con `render_image`).
  Texto en trazado (`vector_textpath.py`, QtGui sin ventanas): un texto con `n["on_path"]` = {`subs` (copia de la
  curva en coordenadas del texto: la forma de partida puede borrarse), `start` 0..1, `flip`, `shift` px} se escribe
  letra a letra sobre la curva (centro de cada letra en la curva, girada con la tangente; `align` = el texto empieza,
  se centra o acaba en `start`; cerrada = da la vuelta, abierta = lo que no cabe no se pinta, `overflow`). Lo pinta
  `VR.text_qpath`, así que caja, clic, a trazado, PDF y Buscatrazos valen sin más; escalar lo horna también
  (`bake_scale`). `x`, `y` = punto de anclaje (ahí abre el editor del lienzo). `put_on_path` (en una cerrada,
  centrado arriba), `set_params`, `release` (vuelve a texto en línea y deja la curva). SVG: `<textPath>` con la curva
  en `<defs>` y `data-pf-onpath` para reabrirlo igual; se leen los `<textPath>` de otros programas (startOffset, side,
  text-anchor). Acciones en `vector_textpath_ui.py` (`place`, `options_dialog`, `release`); los menús, la sesión de
  diseño. Pruebas en `tests/test_vector_textpath.py`.
  Símbolos (`vector_symbols.py`, sin Qt): `doc["symbols"]` = {id: {id, name, children}}; una copia es un grupo
  normal con `g["symbol"]` (se elige, pinta, exporta y edita por dentro como cualquier grupo; su matriz, opacidad y
  nombre son solo suyos). `vector_history.History.before_commit` llama a `sync` al cerrar cada paso: si cambió algo
  dentro de una copia, el original y las demás copias pasan a ser iguales en el mismo paso (Ctrl+Z lo deshace todo);
  `adopt` crea el símbolo de las copias que llegan pegadas o de un SVG (`data-pf-symbol`). `create` (un grupo tal
  cual o agrupa), `place`, `detach`, `rename`, `delete_symbol` (las copias quedan sueltas). Duplicar o pegar una copia
  da otra enlazada. Enganche de la ventana: `VSYM.install(self.history, lambda: self.doc)` al crear el historial.
  Acciones y panel en `vector_symbols_ui.py` (`create`, `place`, `detach`, `selected_instance`, `SymbolsPanel`); los
  menús y el panel acoplado, la sesión de diseño. Pruebas en `tests/test_vector_symbols.py`.
  Acciones en el registro común (`actions/vector.py`, 86: archivo, edición, objeto, alinear, Buscatrazos, ver,
  modos y las 21 herramientas con las teclas de hoy, todas `via="host"` porque las instala aún la ventana) y su
  enlace en `vector_actions.py`: `handlers(view)`, `RecipeHistory` (token = el documento sin `view` en JSON;
  `rollback` = un paso más del historial; los píxeles raster no vuelven) y `attach(view)` = `AB.bind("vector", …)`.
  Enganche de la ventana: `VA.attach(self)` al final de `VectorView.__init__` (Ctrl+K, recetas, «Hazlo por mí»).
  Pruebas en `tests/test_vector_actions.py` (todas enlazadas, teclas = las de la ventana, rollback).
  Efectos de apariencia (`vector_effects.py`): `n["fx"]` = lista de efectos editables en cualquier nodo (sombra,
  sombra interior, resplandor exterior e interior, desenfoque; `on`, `dx`/`dy`, `blur` = radio, `spread`, `color`,
  `opacity`), sin tocar la geometría. En unidades del documento como el trazo; el desplazamiento de la sombra va en los
  ejes de la página. `VR.paint_node` los pinta con `VFX.paint`: el nodo en una `vector_compose.Layer` (en PDF, a sus
  ppp: `has_raster` lo cuenta), efectos con OpenCV desde su alfa, y el conjunto con la opacidad y fusión del nodo.
  Ops con historial (`set_fx`, `add`, `update`, `remove`, `move`; nunca en su sitio). SVG: `data-pf-fx` exacto y un
  `<filter>` para otros programas (sombra, resplandor exterior, desenfoque). Acciones `vector.fx.*` y panel
  `vector_effects_ui.EffectsPanel(view)`; menús y panel acoplado, la sesión de diseño. Pruebas en
  `tests/test_vector_effects.py`.
  Trazo de ancho variable (`vector_width.py`): `style["width"]` = perfil `[[t, w]…]` (t a lo largo de cada
  subtrazado, w = fracción de `stroke_w`, que es el grosor máximo; transición suave; sin perfil = el trazo de
  siempre) en trazados, líneas y formas. `outline` (en caché) = el contorno como relleno con unión en punta limitada
  y puntas planas o redondas; `VR._paint_content` lo rellena con la pintura del trazo (en PDF sigue en vector),
  «Expandir trazo» lo usa y el SVG escribe la forma sin trazo + el contorno relleno dentro de un `<g data-pf-type=
  "vwidth">` con `data-pf-width`/`data-pf-stroke` para reabrirlo igual. Sin discontinuo con perfil. 7 `PRESETS`,
  `set_profile` con deshacer. Acciones `vector.stroke.width_*` y editor `vector_width_ui.WidthProfileEditor(view)`
  (franja con puntos que se arrastran; doble clic añade, clic derecho quita; un arrastre = un paso); menús y panel,
  la sesión de diseño. Pruebas en `tests/test_vector_width.py`.
  Enganches de la ventana (`vector_hooks.py`; `VectorView` solo llama a `install`, `fill_object_menu`,
  `fill_file_extras`, `add_panels`): `install` = `VSYM.install` + `VA.attach` al final de `__init__`; botón «Objeto»
  (`object_menu`) con trazo, ancho, texto en trazado, símbolos, efectos, Buscatrazos y «Capa y máscara» (fusión,
  recortar a la de abajo, bloquear la transparencia, máscaras de `vector_layer_ops`, pintar en la máscara); Archivo
  con Exportar PDF… y Exportar EPS / PS / DXF… (`export_eps_dialog`, el informe con `summary()`). Cada entrada sale
  del registro (`entry`: nombre, teclas y la función enlazada; las sin teclas, `via="menu"`). Paneles del DockHost
  `symbols`, `effects`, `paint_brushes` (`PaintBrushPanel`: biblioteca de `draw.library` con buscar, categorías,
  favoritos, recientes, duplicar, borrar, exportar, importar y «Pintar en la máscara»; la barra de contexto ve todos
  los pinceles) y el perfil de anchura dentro de «Trazo» (`view.width_editor`); en `PERSONAS`. Diálogos por
  `_ask_path`/`_info` (sustituibles). Pruebas en `tests/test_vector_hooks.py`.
  «Colocar en GRAPHICS / FLOW» (Archivo, acciones `vector.file.place_graphics`/`place_flow`, `VHK.place_in`):
  guarda el dibujo y `shell_open.place_in(shell, destino, ruta)` lo coloca por la puerta del Shell en lo abierto
  allí (Graphics enlazado con `graphics_vector_link`; Flow: a su biblioteca y a la página).
  Soltar desde LIBRARY en el lienzo (`vector_canvas.dropped_paths`: las rutas de `library.link.MIME` + las del
  Explorador, sin repetir) entra por el mismo `_files_dropped` que soltar archivos.
  Un `.pfvector` soltado en un lienzo con dibujo pega su contenido como un grupo donde se suelta, en un paso de
  Ctrl+Z (`VHK.place_drawing`/`drawing_group`: capas visibles con su matriz, sin guías `pf_role`, ids nuevos); en
  uno vacío, o si es el mismo archivo, se abre como antes.
  Barra «Dibujo» (maqueta aprobada VectorMezcla «B + precisión de C»): `vector_dibujo.py` (sin ventanas) = el reparto
  aprobado (`GROUPS`: Dibujar pluma/lápiz/pincel/pintar/borrador, Formas rect/elipse/polígono/línea/generador/mesa/
  perspectiva, Nodos
  selección directa/simplificar/grosor, Texto texto/en trazado, Color cuentagotas/degradado/relleno, Combinar
  Buscatrazos/compuesto/símbolos como menús de acciones; Selección, Mano y Zoom siempre, `ALWAYS`; mesa y
  perspectiva en Formas por decisión de David «A»), `items`/`tools`/`group_of` y `qss()` con los tokens de theme.py; la distribución
  (`vector_layout`) lo pinta. Lo activo en Vector es verde (`theme.OK`, `vector_canvas.ACTIVE`: asas, nodos, mesa
  elegida, capa activa, selección de listas, navegador); el magenta queda en lo común del Shell y en las guías y
  líneas discontinuas del lienzo. Pruebas en `tests/test_vector_dibujo.py`.
  Capa técnica (D-216, `vector_technical.py`, sin Qt; pieza 1 de 6): una capa normal con `layer["technical"]` =
  {v, units mm} y `sketch_meta` (origen = abajo a la izquierda de la primera mesa, y hacia arriba; restricciones,
  cotas, puntos sueltos); cada nodo guarda su entidad exacta de `sketch2d` en `node["sketch"]` con la huella del
  dibujo, así que copiar, deshacer y guardar no necesitan nada aparte. `new_layer`, `make_technical` («Hacer
  técnica»: la geometría visible pasa a exacta; textos, imágenes, pinturas y lo oculto se quedan fuera del croquis;
  informe con `describe_technical`), `make_normal` (el dibujo no cambia; dice lo que se pierde), `sketch_of` (lee el
  croquis; si el dibujo cambió, manda lo que se ve y la entidad queda propuesta). Los nodos guardan trazo negro de
  0,25 mm (`INK`): la tinta azul es solo de pantalla. No sube `VERSION`: una versión anterior la ve como capa normal
  y guarda las claves tal cual. `VM.normalize` llama a `VT.normalize`. Pruebas en `tests/test_vector_technical.py`.
  En la ventana (pieza 2, `vector_technical_ui.py`): «＋ Capa técnica» en Capas y clic derecho «Hacer técnica» /
  «Volver a capa normal» (acciones `vector.tech.*`), distintivo «TÉCNICA · mm» con borde `theme.TECH`
  (`BadgeDelegate`); grupo «Técnico» de la barra = `vector_dibujo.TECH` (fuera de los seis aprobados; su botón
  `view.vx_tech_btn` entra en `vx_group_btn` solo con una capa técnica activa, `sync`). Lienzo: `tech_layer`/
  `tech_origin`, reglas en mm desde su cero con la y hacia arriba, cuadrícula de plano (1 mm, marcada cada 10) y
  «Capa técnica · mm · 1:1» arriba a la derecha. Tinta azul solo en pantalla: `VR.paint_document(…, screen=True)`
  (solo el lienzo; hilo propio) pinta en `theme.TECH` lo que tiene `sketch` en una capa técnica; exportar, imprimir
  y miniaturas, los nodos tal cual. Pruebas en `tests/test_vector_technical_ui.py`.
  Dibujar (pieza 3): motor sin Qt `vector_technical_draw` (`Draft` por herramienta en mm de la capa: puntos,
  medida escrita en `fields` que manda sobre el ratón, `evaluate` = cuentas con + − × ÷ y paréntesis por el árbol de
  `ast`, nunca se ejecuta nada; `preview`, `measure`; línea que encadena, círculo, arco con el sentido del ratón,
  elipse, curva libre = B-spline que pasa por los puntos `spline_through`, punto; `snap_at` con `SNAP_NAMES`;
  `add_entities` = nodos de la capa, puntos sueltos en `sketch_meta["points"]`) y lienzo `vector_technical_tools`
  (`TechTools` vía `canvas.tech_tools()`: imán de 10 px a la capa activa con la marca `snap_<tipo>` y su nombre en
  píldora `theme.SNAP`, Ctrl = sin imán; cuadro de medida junto al cursor, Tab/Intro/Esc ganan a los atajos de la
  ventana —`VectorCanvas.event` + `focusNextPrevChild`—; con el dedo, abajo con `Keypad`; Q = construcción,
  discontinua; cada entidad un paso; puntos sueltos en cruz azul `paint_points`). Herramientas `tec_*` en
  `VC.TOOLS` (Mayús+L/C/A/E/S/D) solo con una capa técnica (`set_tool` lo dice si no); en el grupo «Técnico» con
  sus iconos (`fix_icons`: `vector.TOOL_ICONS` no se toca). Pruebas en `tests/test_vector_technical_draw.py` y
  `tests/test_vector_technical_tools.py` (ratón y teclado con QTest).
  Retocar (pieza 4): motor sin Qt `vector_technical_edit` (`Model.read` = el croquis de la capa con el id de cada
  entidad = el id de su nodo; lo cambiado a mano fuera de la capa técnica no se retoca y se dice, `NOT_EXACT`; `pick`
  —a igual distancia gana la que no es de construcción—; `trim_preview`/`extend_preview`/`fillet_preview`/
  `split_preview` → `Preview(ok, text, sketch, report, show)` con las cuentas de `sketch2d.edit`; redondear «cabe» si
  las dos curvas se acortan, si no `max_radius` por bisección y «máximo R …»; `apply` = un paso: los nodos cambiados
  en su sitio con su id, los nuevos detrás del de origen con su estilo, los quitados fuera) y lienzo
  `vector_technical_retouch.RetouchTool` (por `TechTools.edit`): antes, durante y no se puede con los textos de VTec2
  (rojo lo que se va, azul discontinuo lo que llega, amarillo la primera línea y el punto de corte; la frase junto al
  cursor, en rojo si no se puede); recortar algo que no se cruza pregunta y el segundo clic la borra; el radio se
  escribe y se queda para la siguiente esquina. Herramientas `tec_trim`/`tec_extend`/`tec_fillet`/`tec_split`
  (Mayús+T/G/R/K, «empalmar» en la búsqueda) en el grupo «Técnico»; `VC.HINTS` explica cada herramienta técnica en
  la píldora. Pruebas en `tests/test_vector_technical_edit.py` y `tests/test_vector_technical_tools.py`.
  Contornos (pieza 5): motor sin Qt `vector_technical_contours.check(doc, capa)` → `Report` (items + closed) sobre
  `sketch2d.profile.profiles` sin lo de construcción: «Abierto aquí» una vez por hueco (las dos puntas más cercanas;
  las de una misma curva solo si están cerca para su largo, si no «va suelta») con dónde (`_where`: esquina o lado
  respecto de lo dibujado + mm) y «falta 0,4 mm para cerrar»; «Se cruza aquí» con lo que es cada curva («el círculo
  de Ø 10», una pareja = un aviso «en 2 sitios»); «Se juntan aquí»; «El arco no cuadra»; sin avisos, cada región
  «Contorno de 120 × 80 mm · 5 agujeros · 8 807 mm²». Panel `vector_technical_contours_ui.ContoursPanel` en el
  DockHost («contours», en `vector_studio.PERSONAS`; `vector_hooks.add_panels`): se rehace solo (150 ms tras cada
  cambio), «Ir al punto» (`go_to`: centra, acerca para que 12 mm ocupen un tercio y un anillo del color del aviso
  2,5 s, `paint_flash` desde `paint_points`), «✓ Cerrado · listo para FORMS» y «Llevar a FORMS · Próximamente»;
  se abre solo al crear o hacer técnica una capa; acción `vector.tech.contours` en el menú «Capa técnica». Pruebas
  en `tests/test_vector_technical_contours.py` y `tests/test_vector_technical_tools.py`.
  Marcas fijas de los avisos en el lienzo (`paint_markers` desde `paint_points`: punto rojo abierto, rombo ámbar
  en cada sitio de un cruce, `Item.points`; `MARK_PX` de pantalla a cualquier zoom; solo con la capa técnica activa
  o el panel a la vista, nunca al exportar); clic en una (sin herramienta técnica, `marker_click` desde
  `mousePressEvent`) abre el panel y resalta su aviso (`ContoursPanel.highlight`).
  DXF (pieza 6, maqueta VTec4): motor sin Qt `vector_technical_dxf` sobre `sketch2d.dxf` (`units_options` = lo que
  se pregunta con el tamaño que saldría con cada medida, `remembered`/`remember` por carpeta en
  `<vectores>/dxf_unidades.json`, `build_document` = documento nuevo con una capa técnica por capa del DXF y su
  `dxf_layer`, el cero del DXF como cero de la capa; `report_blocks` = traído exacto / aproximado —cortado sin
  «EOF» (`is_cut`), solo una parte— / no se ha podido traer; `drawing_sketch`, `save_preview`, `save` = R12 en mm de
  las capas técnicas visibles). Ventana `vector_technical_dxf_ui`: `open_dxf` (Archivo › Abrir… con .dxf, acción
  `vector.file.open_dxf`; lee en un hilo `_Reader` con progreso y Cancelar; unidades que faltan = `UnitsDialog`
  sin ninguna marcada y «Abrir» desactivado hasta elegir; pasar del tope de elementos pregunta si traer una parte;
  dañado, vacío o binario = un aviso y no se abre nada; DWG = Próximamente), panel `DxfPanel` («dxf» del DockHost:
  informe en tres bloques y «Guardar DXF» con lo que irá como polilínea, las cotas que no se escriben y las líneas
  de construcción; se rehace solo a la vista) y `save_dialog` (`vector.file.save_dxf`). `VB.from_vector` busca los
  puntos con `PointIndex` (20 000 líneas: 55 → 1,4 s). Pruebas en `tests/test_vector_technical_dxf.py`.
- `ai_core/` — PHOOTFLOW AI CORE (sin Qt): `jobs.py` (cola de trabajos en hilos, `Job` con progreso, avisos y
  cancelación) y `vectorize/` (AI Vectorization Engine, diseño en `docs/vectorizar_ia_arquitectura.md`). Los
  entornos solo usan `get_engine()`: `submit(origen, perfil, módulo)`, `record`, `cancel`, `profiles()` e
  `import_as(job, "svg"|"graphics_vector"|"vector_nodes"|"file_svg"|"file_png"|"library")`. Proveedores detrás de
  `VectorProvider`; hoy **solo «Clásico»** (`classic.py`, local, sobre `G.vectorize`; decisión de David: nada de
  Unlimited-SVG por ahora). 8 perfiles en `profiles.py` (estrategias explícitas, no del modelo). Todo SVG pasa por
  `sanitize.py` (lista blanca, sin DOCTYPE/entidades, enlaces externos ni imágenes, repara los cortados) antes de
  pintarse (`render.py`, QtSvg sin ventana) o importarse. Trabajos en `%APPDATA%\PhootFlow\ia\vectorizar\<id>\`
  (job.json, input.png, raw.svg intacto, clean.svg, preview.png; caché por hash, limpieza a 14 días y tope de 1 GB por
  último uso) y biblioteca en
  `ia\vectores\` (+ `flow_assets.Library` si se pasa). Pruebas en `tests/test_ai_vectorize.py`.
  Cada trabajo mide `fidelity` (ΔE) y `ssim` (`render.ssim`) y avisa «poco fiel» por `min_fidelity`/`min_ssim` del perfil.
  Optimizador (`optimize.py`, `sanitize(…, simplify=)` con `Profile.simplify` en ‰ del lado largo): menos nodos dentro
  de la tolerancia y `d` compacto en relativo; Graphics recibe `d` absoluto (`optimize.to_abs` en `svg_to_graphics_vector`).
  Pruebas en `tests/test_vectorize_optimize.py`.
  Degradados (`gradients.py`, parámetro `gradients` del Clásico en Fiel y Máximo detalle, casilla en el diálogo):
  degradado lineal por zona visible de cada capa y fusión de franjas del k-medias; VECTOR los recibe nativos,
  Graphics y Flow en `sp["grad"]` de cada trazado (coordenadas del viewbox; `fill` = color medio de respaldo), que
  pinta `G.path_brush`; `G.set_path_fill` vuelve a color plano. Pruebas en `tests/test_vectorize_gradients.py`.
  VECTOR importa el resultado con `vector_svg.parse_svg(…, untrusted=True)` (sin leer el disco, sin entidades, con
  límites; `tests/test_vector_svg_untrusted.py`): úsalo con todo SVG que venga de fuera.
  Batería (`ai_core/vectorize/battery.py`, sección 14): 10 imágenes sintéticas con su perfil (`SAMPLES`), `ssim`,
  `vector_check` (mover, recolorear y editar nodos en VECTOR), memoria de pico, `run` (también una carpeta de
  fotos del usuario, que no sale de su equipo) e informe `report_md`/`report_csv`; `python tools/bateria_vectorizar.py`
  lo guarda en `%APPDATA%\PhootFlow\ia\bateria\<fecha>`. Umbrales de SSIM en `tests/test_vectorize_battery.py`.
  Diálogo común `vectorize_ui.py` (`convert_to_vector(parent, origen, módulo, acciones)` → (acción, job_id); perfiles,
  ajustes, antes/después con línea, rueda y «Lado a lado», progreso, cancelar; biblioteca/SVG/PNG los resuelve él).
  Fuera de VECTOR y dentro del Shell añade «Abrir en VECTOR» (`OPEN_VECTOR`): `save_as_vector_doc` guarda el
  resultado como `.pfvector` nuevo en los dibujos de VECTOR (mesa del tamaño del SVG, nunca pisa) y lo abre con
  `Shell.open_in("vector", …, módulo, True)`, con vuelta al módulo.
  VECTOR: Archivo › «Convertir … en vector» (Ctrl+Mayús+T) con la imagen elegida o una del disco;
  `VectorView.insert_vectorized(job, over=, replace=)` → grupo nativo encima de la imagen (o en su lugar, con Ctrl+Z),
  con `g["vectorized"]` = trabajo y origen. Pruebas en `tests/test_vectorize_ui.py`. Fase 3: Graphics
  (Objeto › Vectorizar → diálogo común; «Insertar encima»/«Sustituir» como elemento `vector` con `el["vectorized"]`;
  el `VectorizeDialog` antiguo queda solo para exportar «Vectorizado para imprenta»), Edits (Capa › Nueva ›
  «Convertir en vector (ilustración)…»: la foto con sus capas → capa de imagen con el vector pintado a tamaño de
  foto en `edits/capas/vector_*.png`, `lay["vectorized"]`), Studio (botón «Versión ilustrada» junto a Exportar:
  el revelado a media resolución, sin tocar ajustes) y Events (Ctrl+K «Convertir la foto en vector…»: el JPG de
  Entrega si existe, si no la vista con la edición; silueta si hay caras). Flow: `flow_vectorize.py` (la foto elegida → elemento `vector` encima o en su lugar, Ctrl+Mayús+T con `attach`; desde la biblioteca, clic derecho › «Convertir en vector…»: el SVG a la biblioteca y colocado como recurso). Fashion: botón «Vector…» junto a «Imagen…» y «Texto» (`add_vectorized`, perfil Logo o icono): el SVG a `ia\vectores` y como capa de arte en la pieza.
- `export_formats.py` — formatos de salida comunes (sin Qt salvo `qimage_to_array`): imagen (JPG, PNG, WebP, AVIF,
  TIFF LZW 8/16 bits o CMYK, GIF, BMP, PDF de imagen), GIF/WebP animado (páginas = fotogramas) y el vectorizado
  (`graphics_engine.vectorize`) a SVG, PDF y EPS escritos a mano (CMYK real con `k`/`setcmykcolor`) y DXF R12 en mm
  (una capa por color). Graphics: `ExportDialog`/`EXPORT_FORMATS` (incluye «Vectorizado para imprenta»: la página
  entera a trazados con `VectorizeDialog(export_only=True)` al ancho real en mm). Edits: `EE.FORMATS` ampliado,
  `EE.render_final` y botón «Vectorizar para imprenta…».
  CMYK común (`color_cmyk.py`, sin Qt): todo RGB → CMYK pasa por ahí. Sin perfil, `simple` = la fórmula con
  negro de Qt (antes las imágenes usaban `PIL.convert("CMYK")`: negro de 300 % y grises sin K); con el perfil
  CMYK del fabricante, LittleCMS (`to_cmyk_image`, `color`, intención relativa + punto negro, en caché) y se
  incrusta. `EF.save_raster(cmyk_icc=)`, `save_vector(icc=)`; Graphics: `G.print_icc(d)` (`d["icc"]`, solo si
  es CMYK; se elige en Exportar, «Perfil de la imprenta (ICC)…», solo con CMYK) en `export_raster`, `export_image_pdf` y `export_vectorized`. Pruebas en `tests/test_graphics_cmyk.py` (RSWOP.icm
  de Windows si está). PDF vectorial con perfil (`pdf_cmyk.py`, sin Qt, común): Qt escribe en CMYK con la fórmula
  y `apply_profile(ruta, icc)` reescribe el PDF entero (una tabla xref, mismos objetos): colores planos de las
  páginas y Form XObject y extremos de los degradados (deshace la fórmula, exacta, y convierte con el perfil),
  **grises y negro del texto en solo K** (`keep_gray`), fotos RGB de 8 bits a DeviceCMYK sin pérdida y el perfil
  como `/OutputIntents` (no es PDF/X). Lo usan `G.export_pdf(icc=)`, `production.export_print_pdf` (`pdf_icc`: el
  del documento o del fabricante) y `vector_pdf.export_pdf(cmyk=, icc=)` (con CMYK y perfil en su diálogo). Sin
  perfil no se llama. El reescrito se comprueba antes de sustituir al de antes (`_validate`) y los exportadores
  usan `safe_apply`: si no se puede con seguridad, queda el PDF con la fórmula y un aviso (`notes` en Graphics,
  `cmyk_note` en Flow y Vector), nunca uno roto. Sin lector de PDF instalado (este PySide6-Addons no trae QtPdf):
  las pruebas leen el archivo entero (comprobado además pintándolo con `Windows.Data.Pdf`). Degradados con
  opacidad: Qt escribe su máscara como `/SMask /S /Alpha` y salen con una sola opacidad en cualquier lector, en RGB
  y en CMYK; `pdf_cmyk.fix_gradient_alpha` (actualización incremental, nunca lanza) la pasa a `/S /Luminosity` con
  el grupo en DeviceGray, y lo llaman los cuatro PDF: `G.export_pdf`, `PR.export_print_pdf`, `export_panels_pdf` y
  `vector_pdf.export_pdf`. Pruebas en `tests/test_pdf_cmyk.py`.
- `jpeg_out.py` — **todo JPEG de salida con `optimize` o progresivo se guarda con `jpeg_out.save`** (sin Qt): Pillow falla
  con fotos de mucho grano («broken data stream») y entonces se guarda sin optimizar, con los mismos píxeles. Pruebas en
  `tests/test_jpeg_out.py`.
- `fx_engine.py` / `fx_ui.py` — efectos «de plugin» (ideas de plugins de Photoshop, código propio): ampliar con IA
  (Real-ESRGAN General x4v3, BSD-3, ONNX de Qualcomm AI Hub, 5 MB en `modelos/`, bloques de 128 px con solape; cada
  bloque se reduce con área a su tamaño final al vuelo cuando los bordes se alinean —×1 a ×4, `_tile_scale`—: nunca
  se guarda el ×4 entero, `tests/test_fx_tiles.py`; sin modelo, Lanczos), partículas (nieve, lluvia, confeti, pétalos, bokeh, destellos, polvo, corazones), filtros
  artísticos (acuarela, óleo, cómic, tinta, lápiz, pop art), texturas, efectos tipo Eye Candy (cromo, oro, fuego,
  rayos, hielo, neón), bordes artísticos y doble exposición. Dónde: Studio (máscara «Punto de control», U Point, en
  `masks.py`; exportar ×2 con IA), Graphics (foto: `el["art"]`/`el["edge"]`; Objeto: Ampliar con IA, Texturas,
  partículas y efectos; Ver: Retícula y guías `d["grid"]`, como GuideGuide; ficha de capa, como Ink, en Capas y
  Ctrl+Mayús+I), Edits (capas `particles` y `artistic`, Doble exposición con capas normales, exportar ×2 con IA,
  ficha de capa al pasar el ratón).
  «Mejorar con IA» (`FX.enhance`, ver `docs/enfocar_ia.md`): aclarar (`brighten`, sin IA) → enfocar y limpiar
  (`enhance_detail`: Real-ESRGAN con el truco ×0,5→×4→×1, ≈70 s por foto de 26 MP) → caras (`restore_faces`: GFPGAN
  1.4 alineado con los 5 puntos de YuNet a la plantilla FFHQ, con el grano devuelto; 340 MB que se descargan solo
  si se piden, `ensure_face_model`; ≈1,3 s por cara), mezclado según `amount`. En Events: `E.suggest_fixes` (al
  final de `cull`) deja en `ph.fix` cara blanda / foto blanda o con ruido / oscura, relativo a la sesión; en la
  revisión, tarjeta «Mejorar con IA» (I), filtro «Para reparar con IA», «A las sugeridas…», vista mejorada en un
  hilo y antes/después; también la casilla «Mejorar con IA» de la ficha de la foto en la ventana principal, con la
  vista previa y el zoom mejorados en un hilo (`Main._enhanced_preview`, `enh_ready`); lo elegido va en `ph.enhance`
  (revision.json) y `E.export` lo aplica (`enhance_photo`) al revelado. La revisión muestra también la IA de las
  fotos retocadas en Studio. Studio: sección «Mejorar con IA» en Detalle (ajustes `ai`, `ai_detail`, `ai_faces`, `ai_light`,
  `ai_amount`, fuera de los presets); `SE.render(..., ai=True)` solo en la vista definitiva, el zoom y al exportar,
  con `ai_stage` en caché (lo de después —LUT, B/N, recorte, efectos— no la repite). Edits: capa «enhance» (Capa ›
  Nueva capa › Mejorar con IA), con máscara y opacidad. Descarga de modelos común: `fx_ui.ensure_enhance_models`;
  caras desde cualquier hilo con `E.face_points_shared`.
- `bokeh.py` — desenfocar fondo y efecto velocidad (sin Qt). Sujeto: persona con `masks.segment` (IA), si no
  GrabCut desde la saliencia de `smartcrop`, o una máscara dada; a ≤1024 px (`subject_lowres`, caché por foto) y borde
  ajustado al pelo con filtro guiado rápido (coeficientes a ≤2048 px aplicados por franjas a resolución completa).
  Huecos del sujeto rodeados por él (lo que lleva en las manos) rellenos (`fill_enclosed`, ≤8 % de su área); borde
  con guía suavizada (`GUIDE_SIGMA`, sin motas del ruido) y empujado hacia el sujeto (`EDGE_PUSH`: puntas del pelo
  nítidas). Fondo rellenado bajo el sujeto (pull-push, sin halos), profundidad aproximada (`depth_map`: lejos del
  sujeto y por encima de sus pies = más; `near_plane` la baja hasta un 75 % donde el fondo junto al sujeto estaba
  tan nítido como él en la foto —la pared en la que se apoya—, medido con `_focus_ratio`, solo con textura), 4 capas de disco en luz lineal con las luces realzadas (discos de bokeh) a ≤1600 px.
  `speed`: barrido direccional (`auto_angle` por la forma y la posición del sujeto, o a mano) y estela detrás.
  Cantidad 0..100 (radio máx. 3 % del lado largo); `LEVELS` Suave/Medio/Fuerte/Muy fuerte (≈f/4…f/1.2). 26 MP:
  ≈1,3 s la máscara + ≈2,2 s el efecto. Studio: sección «Desenfocar fondo y velocidad» en Detalle (`bokeh`,
  `bokeh_hl`, `speed`, `speed_auto`/`speed_angle`, `speed_trail`, `blur_subject`/`blur_mask`; `SE.blur_stage` tras
  las máscaras y antes del LUT). Edits: capa `speed`. Events: regla de sesión «Desenfocar fondo» (⚙ › Al exportar,
  `Settings.bokeh`, clave `bokeh` de los ajustes guardados, por defecto «No») solo en fotos con sujeto claro
  (`BK.events_eligible`: 1–2 personas o caras, no grupos ni paisajes); en la revisión, por foto `ph.bokeh` (de la
  sesión, `BOKEH_NONE` o un nivel) y `ph.speed` (manual), guardados en revision.json; `E.blur_fx` al exportar.
- `cropview.py` — marco de recorte interactivo común (Studio con R; revisión de Events con C: recorte «Personalizado»).
  Enderezar es parte del marco (`on_angle`): arrastrar fuera del marco gira, Ctrl+arrastrar o «Nivel» traza el
  horizonte (`level_angle`), vista previa instantánea girando la imagen mostrada (`paint_image`, `cover_scale`)
  hasta que el anfitrión revela y llama a `rendered(ángulo)`. Regulador, Auto (`E.detect_tilt`) y 0° junto al
  recorte en Studio (sincronizado con Geometría) y en la revisión (`ph.angle`, o el ángulo de Studio).
- `propagate.py` — propagar la edición de Studio/Edits de una foto a otras de Events (`Propagator`: grupos de ajustes y capas de Edits).
  La revisión de Events se guarda sola en `<salida>/.phootflow/revision.json` (`save_review`/`load_review`) y sigue por la primera sin revisar.
- `luts.py` — LUT .cube por tipo de sesión y biblioteca incluida (`assets/luts/biblioteca.npz`, 73 LUT de
  t3mujinpack MIT, Street Monochrome y slay CC BY, rodaje-filtros CC0; rutas simbólicas `@phootflow/…` que
  `load` entiende; salen como comunes en Studio y Events; se regenera con `tools/crear_biblioteca_luts.py`;
  licencias en `assets/luts/LICENCIAS.md`, fuentes en `docs/fuentes_luts.md`); `eyes.py` (MediaPipe) y `scene_ai.py` (CLIP, onnxruntime): IA local.
- `drive.py` — OAuth de escritorio con PKCE y Drive v3 por REST.
- `license.py` — licencias: `ensure()` en `main()` (pide clave, valida en la Edge Function `licencias` de
  Supabase, token Ed25519 verificado en Python puro, 7 días sin conexión, huella del equipo), `watch()` cada 6 h,
  `show_status()` (botón «Licencia» del pie de la barra lateral). Servidor en `servidor_licencias/`,
  administración con `admin_licencias_gui.py` (ventana) o `admin_licencias.py` (consola); ninguno va en el paquete. Ver `LICENCIAS.md`. El selftest no usa licencia.
  Licencias por producto (`producto`: `escritorio`, `lite`, `pro`; migración `002_productos.sql`): el PC manda
  «escritorio» y rechaza claves y tokens de móvil; Pro abre también Lite. Las apps móviles (PWA, Lite y Pro) están en
  `../PhootFlow-Mobile` y usan el mismo servidor (con CORS). `origen`/`compra_ref` quedan listos para las compras
  en Google Play / App Store de las futuras apps nativas.
- `cuenta_phootflow.py` — **cuenta PHOOTFLOW** en el escritorio (IDENTITY I3, sin Qt; diseño en
  `PhootFlow Capture Live/docs/15_*`, ID-07/ID-08). **Apagada** sin `server` en `%APPDATA%\PhootFlow\cuenta.json`:
  `enabled()` False, no aparece nada ni sale nada a la red (solo https, salvo 127.0.0.1 en pruebas). Entrar =
  navegador del sistema con PKCE S256 y vuelta a `127.0.0.1:<libre>/callback` (`_Callback`: `state` en tiempo
  constante, solo esa ruta y el Host local, una vuelta, caducidad, `cancel`); **nunca una contraseña**. Tokens en
  `SecretFile` (`cuenta_sesion.bin`, DPAPI). `access_token` renueva con rotación (candado + `cuenta_sesion.lock`
  entre procesos; relee el rotado de otro proceso); token rechazado o reutilizado = sesión borrada, `REVOKED`. Sin
  red la sesión sigue. `sign_out` (siempre borra lo local) y `sign_out_everywhere`. Sin redirecciones, respuestas
  ≤ 1 MB, errores sin cuerpo del servidor ni secretos (`log` solo nombres de eventos). Puntos del servidor en
  `Endpoints` (Supabase Auth OAuth + función `cuenta`). Dispositivo: `register_device` al entrar (idempotente,
  R-13; huella derivada de la de la licencia, no la misma), `device()` reintenta si quedó pendiente.
  Contrato para COLLABORATION: `active_person(cuenta)` → `ActivePerson` (`account_id`, `represents` =
  `("account:<id>",)`, `email_hash` igual que `collab.model.email_hash`, `may_link` solo con correo verificado,
  `device_id`/`can_reserve`) o None: sin sesión PhootFlow sigue igual con su licencia. `current(cfg_dir)`. En la ventana
  (D-261): `cuenta_ui.AccountBox` en Ajustes › Cuenta y licencia, grupo «Cuenta PhootFlow» (`install`; sin servidor no
  se crea): sin sesión, esperando al navegador (`WaitDialog`), con sesión y sesión que ya no vale; red en un hilo
  (`_Worker`) y `check` cada `CHECK_MS` y al mostrarse; `web` de cuenta.json = la web de la cuenta. Robustez (revisión del 22-12-2026): la vuelta del navegador = un hilo por conexión con
  tope y plazo (`_CallbackServer`: conexiones calladas o byte a byte no bloquean ni Cancelar); solo se da la sesión
  por muerta con 401 o `DEAD_GRANT` (403, 429 y proxies no); `inflight` distingue una renovación cuya respuesta se
  perdió (`REVOKED_TEXT`, nunca acusa de robo); caducidad con el reloj monótono (`mono`) y `MIN_REFRESH_GAP`: la
  hora del PC mal puesta no provoca bucles; salir sin red guarda cifrado lo mínimo (`cuenta_pendiente.bin`,
  `flush_pending`, `PENDING_TEXT`); entrar con otra persona cierra la anterior y avisa `account_changed`. Pruebas con
  un servidor falso (`tests/fake_cuenta_server.py`) en `tests/test_cuenta_phootflow.py`, `test_cuenta_persona.py` y
  `test_cuenta_robustez.py` (dos procesos de verdad); la ventana, en `tests/test_cuenta_ui.py`. Web de la cuenta en
  `../PhootFlow-Mobile/apps/cuenta` (Preact, registro, entrar, «Permitir» en `/oauth/consent`, Mi cuenta; Licencias =
  armazón de licencias-web). Recorrido de punta a punta en `tests/test_cuenta_e2e.py` (web compilada + Edge sin ventana
  por CDP con `tests/e2e_cuenta.mjs` + el programa) contra `tests/fake_cuenta_web.py` (Auth, `cuenta` y `tienda`
  simulados; `python tests/fake_cuenta_web.py` para usarlo a mano con `npm --prefix ../PhootFlow-Mobile/apps/cuenta run
  dev`). Encenderlo: `docs/hoja_de_ruta/identity_encender.md`.
- `derechos.py` / `entitlements.py` — modelo comercial (`docs/modelo_comercial.md`, sin Qt): catálogo de 5 productos
  principales (PF-PHO, PF-DES, PF-FSH, PF-CRV, PF-ALL) y Specialized Workspaces (WS-TATTOO: opcional en PF-DES,
  incluido en PF-ALL) como filas del mismo catálogo, cada uno con una composición **versionada** de derechos
  (`environment.<entorno>.access`, `workspace.<x>.access`, funciones `ai.enhance`, `ai.vectorization`,
  `production.preflight`; viajan en el token pero la app no los comprueba: decisión de David). Una licencia acumula contrataciones; `D.resolve` da los derechos efectivos (unión sin
  duplicados, vencimiento por derecho, gracia en impago, workspace sin producto compatible = latente, contratos
  redundantes, sugerir COMPLETE). `servidor_licencias/functions/licencias/derechos.ts` es la misma lógica para la
  función (token v2 con `derechos`); `tests/test_derechos.py` comprueba la paridad con Node y que la migración
  `003_catalogo.sql` siembra `CATALOGO_V1`. En la app se pregunta con `entitlements` (`can_enter`, `allowed`), nunca
  por el producto; token v1 = acceso completo. Nunca se condicionan los motores compartidos ni importar archivos.
  PF-FSH y WS-TATTOO, no vendibles hasta que existan. WS-SPORTS (fases 1 y 2 de
  `docs/sports_studio_auditoria.md`): solo exige Events, opcional con PF-PHO, incluido en PF-ALL; vista en
  `sports/` (abajo). Pagos: Stripe (por hacer). Migración 003 y función desplegadas (15/12/2026).
  Administración comercial (no va en el paquete): `admin_licencias_comercial.py` (`Comercial`: catálogo, versiones
  con `migrar_clientes`, planes sin cambiar precio, contratar con la regla de workspaces, retirar, pasar a COMPLETE,
  concesiones, historial) y `admin_licencias_comercial_gui.py` (panel «Contratación» y pestañas Catálogo y Planes
  en `admin_licencias_gui`; ocultas sin la migración 003). Pruebas con un PostgREST falso en `tests/test_admin_comercial.py`.
- `flow*.py` + `production.py` — entorno **Flow** (sexto, `ENV_FLOW`): composición y producción. Motor sin Qt:
  `flow_model` (documento `.pfflow` con los elementos de Graphics + `asset`; tipos multipágina, lienzo libre,
  presentación, diagrama y experiencia; maestras, dobles páginas, márgenes interior/exterior, columnas,
  numeración `{pagina}`), `flow_history` (deshacer por instantáneas), `flow_store` (`%APPDATA%\PhootFlow\flow\
  documentos`, autoguardado aparte `.autosave`, recuperación, versiones en `flow\versiones`), `flow_assets`
  (biblioteca `flow\biblioteca.json` de Events/Studio/Edits/Graphics/Vector por referencia, ids por ruta,
  colecciones, carpetas inteligentes, duplicados, vínculos ok/modified/missing). `flow_render` pinta VECTOR, SVG y
  diseños de Graphics como vectores. `production.py`: motor de imprenta compartido (perfiles de fabricante en
  `flow\fabricantes`, preflight que no toca el diseño, capas técnicas `tech`, lomo con el papel del fabricante,
  PDF con TrimBox/BleedBox, PDF técnico con tintas planas, DXF/SVG/EPS, TIFF/JPEG con ICC). No genera PDF/X: no hay
  validador. GALLERY y REVIEW por Google Drive (`flow_share.py`, pestaña «Compartir»; `drive.py`: `share_link(role=
  "commenter")`, `unshare`, `update_content`, `trash`, `comments`, `reply`): carpeta con enlace para comentar,
  subida incremental, veredicto de cada comentario, responder/resolver; en `doc["shares"]`, fuera de deshacer.
  Diagramas: elemento `connector` (from/to), convertido a vectores de Graphics en `FM.flat_elements` (lo pintan
  todos sin saber de conectores). Presentación a pantalla completa (`Presenter`, F5). Marcas de la biblioteca
  aplicables (`BrandDialog`, `FM.apply_brand`). Entrega para web y redes (`FR.DELIVERY`). Abrir un recurso en su
  módulo (`Shell.open_from_flow`).
  Maquetación de texto (`flow_text.py`): historias en `doc["stories"]` repartidas por marcos de texto enlazados
  (`reflow` con el maquetado de Graphics; desbordado = + rojo y error `overset` del preflight; `autoflow` añade
  páginas con un marco por columna), colocar .txt/.md/.docx, estilos de párrafo (`based_on`, modificaciones en
  `over`) y de carácter (`cs` en los tramos). Un marco = una fuente y un tamaño (límite del motor de Graphics).
  Texto alrededor de fotos y formas (`el["wrap"]` box/shape → `wrap_ex` en los textos, `G._wrap_slot`: hueco más
  ancho de cada línea) y combinar datos (`flow_merge.py`: CSV/XLSX, `{{Campo}}`, `el["field"]` en marcos de foto,
  varios registros por página; crea un documento nuevo).
  STORY (`flow_story.py`, «Maquetar con fotos…»: capítulos por pausa en la hora EXIF, plantilla de página que menos
  recorta, destacadas solas, rellena antes los marcos vacíos), plantillas de documento (`flow_templates.py`, «Desde
  plantilla…»: 8 propias, dos para combinar datos) e informe de revisión en PDF de una compartición
  (`flow_review.py`); ventanas en `flow_story_ui.py`.
  Índice de contenidos (`flow_toc.py`, textos `toc` que se rehacen), tablas como grupo de elementos de Graphics
  (`flow_table.py`, `doc["tables"]`) y sugerencias de composición por página (`flow_suggest.py`), sección 10 de
  `docs/flow.md`. Enganche en la ventana: `flow_extras.py` (secciones de Elementos con su `blockTitle`, `GROUPS` =
  grupo de FlowMezcla; `add_sections`, `after_change` en `commit`, `refresh` del aviso del índice).
  Cuadrícula base (`flow_baseline.py`), EPUB 3 de diseño fijo (`flow_epub.py`) y comentarios sin leer de las
  comparticiones (`flow_notify.py`), sección 11 de `docs/flow.md`; en la ventana con `flow_extras` (sección
  «Cuadrícula base», EPUB en Exportar, comentarios leídos al verlos y comprobados en segundo plano al abrir).
  Línea temporal (`flow_timeline.py`) e IA narrativa (`flow_moments.py`: momentos del evento con CLIP local y `assets/flow/momentos_embeddings.*`; capítulos con nombre, foto que abre cada uno; `info=` en STORY y en la línea temporal), secciones 12 y 13; en la ventana con `flow_extras` (sección «Línea temporal» con las fotos elegidas, `analyze_moments` en un hilo con Cancelar) y la casilla «Capítulos por momento (IA)» de STORY.
  Vídeo y tipografías (`flow_media.py`: vídeo = marco con su cartel PNG y `el["video"]`, `<video>` en el EPUB; fuentes de la biblioteca en `doc["fonts"]`, `load_fonts`, `missing`, `collect`), sección 14; en la ventana con `flow_extras` (secciones «Vídeo» y «Tipografías del documento», `on_open`, preflight con `fonts_available` + `extra_issues`, `package_fonts` al empaquetar; en la presentación, el vídeo se reproduce en su sitio con QtMultimedia de `PySide6-Addons` —«Empezar solo» al llegar a la página, clic = pausa/sigue; `_drop` borra el reproductor en el acto: con `deleteLater` FFmpeg abortaba—; sin Addons, el reproductor del sistema).
  Notas al pie (`flow_notes.py`): llamada = tramo `{"fn": id, "sup": True}` con su número (volado en `G._run_format`; `RUN_KEYS` con `sup` y `fn`), textos en `s["notes"]`; `flow_text.reflow` las pone al pie del marco donde cae la llamada (`FN.fit`/`place`: elementos `fn_of` bloqueados + raya; la llamada que no cabe con su nota pasa al marco siguiente) y sin notas no toca nada; `add_note`, `set_note`, `remove_note`, `renumber`, `orphans`, sección 15. En la ventana: el editor de artículos (`StoryEditor`) conserva las llamadas (`_UP_FN`, volado; lo escrito pegado a una llamada queda fuera de ella), «Nota al pie…» en el cursor y lista de notas (`flow_extras.insert_note`/`notes_panel`, `store_notes` al aceptar); sección «Notas al pie» de Elementos y aviso en el preflight.
  Cartelería y rotulación: en el inicio, «Cartelería» y «Rotulación y gran formato» (`PR.SIGN_GROUPS` = nombres del
  catálogo de siempre, sin duplicarlo; `sign_products`); `FlowView.new_print_document(grupo)` deja ajustar la medida
  de los productos `PR.ORIENTATIVE` (la de norma no) y el documento guarda la del catálogo en `nominal_mm`. Pruebas en
  `tests/test_flow_signage.py`.
  Paños de gran formato (motor común con SIGNAGE, sin Qt): `PR.panel_settings(perfil, doc)` = `profile["panels"]`
  del taller (`roll_mm` ancho útil —sin él no se parte—, `overlap_mm`, `overlap_print` both/one —con «one» el paño de
  debajo deja la franja sin tinta—, `excess_mm` material de más, `direction` auto/v/h) y encima `spec(doc)["panels"]`;
  `panel_plan(w, h, ajustes, sangrado)` = paños iguales en mm reales con sus uniones. `export_panels_pdf` = un paño
  por página, vector en vector, número («PAÑO 2/4 ← 1 3 →»), marcas de corte y de unión fuera del paño (TrimBox = lo
  impreso), CMYK con `safe_apply`. En Flow: formato «Paños de gran formato» al exportar y filas en el perfil del
  taller (`flow_panels_ui`).
  Acabados de rotulación: capas técnicas `die` (troquel), `hem` (dobladillo, `PR.add_hem` a N mm del corte por lado)
  y `eyelet` (ojales, `eyelet_positions`/`add_eyelets`: esquinas + reparto por igual sin pasar de la separación);
  valores de partida en `profile["signage"]` (`SIGNAGE_DEFAULTS`, los decide el taller). La tinta plana de cada capa
  la pone el perfil (`profile["spots"]`; el corte también en `cut.spot`, p. ej. «CutContour»; `spot_names`). Espejo
  para vinilo por dentro del cristal: `spec(doc)["mirror"]` refleja el arte (`_mirror`) y las capas técnicas en
  todos los PDF, SVG, EPS y DXF. Botones en Capas técnicas de Flow.
  Preflight de gran formato (`signage_issues`, al final de `preflight`): con la distancia de lectura
  (`spec(doc)["view_m"]`, «Se mira a» al crear o «Distancia de lectura…») avisa de fotos por debajo de
  `distance_ppi` (agudeza visual, 1 minuto de arco: 3438 / pulgadas) y de mayúsculas por debajo de
  `distance_letter_mm` (regla de rotulación: 1 pulgada por cada 10 pies); cada aviso dice de dónde sale la cifra y
  que manda el taller. También lo que cae en el doblez de un dobladillo.
  Campaña en varias medidas (`flow_campaign`, sin Qt): `make_size` copia el documento entero y recoloca cada página
  con `G.reflow` (sin capas técnicas) → un documento propio por medida con `spec["campaign"]` = origen y huella
  (`artwork_sig`: el contenido, no la medida ni el perfil); el origen apunta las suyas en `campaign_sizes`. `state`
  = current/outdated/missing: avisa en el bloque «Campaña en varias medidas» de Elementos, nunca rehace nada
  (`flow_panels_ui.make_sizes`, `refresh_campaign`).
  Plantillas «Cartelería y rotulación» en `flow_templates` (cartel de evento 50×70, lona 300×100, roll-up 85×200;
  documentos de imprenta con su distancia de lectura, que pasan su propio preflight) y guía de Academy
  `flow-carteleria`.
  Detalle y pendientes en `docs/flow.md`. Vista: `flow.py` (`FlowView`).
  Acciones en el registro común (`actions/flow.py`, 68: documento, edición, páginas, añadir, texto, objeto, diseño
  y vista; teclas de hoy con `via="host"`) y `flow_actions.py` (`handlers` —sin documento abierto no hacen nada—,
  `RecipeHistory` = el documento en JSON sin `shares`, el rollback es un paso más; `attach` al final de
  `FlowView.__init__`): Ctrl+K, recetas de Academy y «Hazlo por mí». Pruebas en `tests/test_flow_actions.py`.
- `fashion*.py` — entorno **Fashion** (séptimo, `ENV_FASHION`): diseño de prendas. Diseño y fases en
  `docs/fashion_arquitectura.md` (fase 1 hecha; el motor DTF es la fase 6). Sin Qt: `fashion_pattern` (patrones 2D
  en mm, piezas antihorarias vistas por fuera, bordes con nombre; la copa de la manga se resuelve para medir lo
  mismo que la sisa), `fashion_garments` (7 prendas: camiseta, oversize, manga larga, sudadera, capucha, polo,
  deportiva; tallas XS–XXL por escalado; JSON del usuario en `%APPDATA%\PhootFlow\fashion\prendas` mandan por id),
  `fashion_mesh` (la malla 3D sale **del patrón**: cada vértice guarda su pieza y su punto en mm; cuerpo con sección
  elíptica, mangas por barrido con eje curvo `_SleeveSweep`, bandas sobre los bucles de costura, capucha por parche
  de Coons; caída y arrugas por desplazamiento que se apaga a 30 mm de las costuras `_displaced`, rigidez por
  material `STIFFNESS`; `edge_d` = distancia a costura y a pespunte, `ao` = oclusión fuera/dentro por vóxeles;
  `seam_report` ≤ 0,1 mm, `distortion`, `orientation`, `pick`, `mannequin`; `build(folds=False, finish=False)` +
  `finalize` para simular), `fashion_sim` (la prenda **cae sobre un cuerpo**: `BodyShape` por talla —torso de
  secciones elípticas, hombros, cuello, cabeza para la capucha, brazos en cápsula con el `arm_angle`—; PBD con
  Gauss-Seidel por colores sobre la malla a 14 mm: estiramiento con el largo del patrón, flexión por material, costuras
  punto-segmento —también de una pieza consigo misma, como el bajo brazo—, el cuerpo crece dentro de la prenda antes
  de la gravedad; `transfer` lleva la caída a la malla fina por el punto del patrón y añade las arrugas finas de
  `fashion_mesh`; el cuello polo sigue al escote sin simularse; `drape` cierra las costuras (`sim_seam_gap` = la
  separación real) y guarda en caché `fashion\cache\caida\<prenda>-<talla>-<hash>.npz`, ≈5–9 s la primera vez;
  maniquí visible = el cuerpo, `mannequin`), `fashion_materials` (simulación
  visual separada de la ficha técnica orientativa) y `fashion_doc` (proyecto `.pffashion` en `fashion\proyectos`,
  versiones en `fashion\versiones`, borrar = mover a `fashion\eliminados`, dañado → última versión; `resolve_path` trae a `proyectos/` un .pffashion de fuera sin pisar ninguno: si
  ya hay otro con su id, como copia). Abrir un archivo: `FashionView.open_path(ruta)` (punto de entrada para la
  rama ENV_FASHION del Shell en P1, Library y el doble clic; un diseño de Graphics `.json` se añade como arte). Diseños
  de Graphics como arte **enlazado** (R3): `DZ.import_design` escribe la página en los recursos sin su fondo (salvo
  `keep_bg`): **SVG** si es todo vector (`design_is_vector`: formas, vectorizados y textos sin efecto ni degradado,
  en contornos; saneado y con el ancho y alto de la página; DTF y la ficha la escriben en vectores), si no PNG a
  `DESIGN_DPI` 300. La capa guarda `orig` = el .json, `sha` = `design_sig` (lo que se ve de esa página: guardar sin
  cambiarla no avisa) y `design` {page, dpi, w_mm, keep_bg, format}; `original_changed` avisa «El
  diseño de Graphics ha cambiado» y `update_from_original` lo vuelve a pintar. Entra por Archivo › «Llevar a una
  prenda…» de Graphics (`graphics.file.to_garment` → `Shell.open_in("fashion", …, volver=True)`), soltándolo en el
  patrón (`DROP_EXT`) o `FashionView.add_design`. Visor
  `fashion_gl` (OpenGL 3.3 core con QOpenGLWidget: sombras PCF, punto de malla procedural, surco de costura y
  pespunte doble en el shader, tono ACES; escenas de estudio `SCENES` —fondo curvo que gira con la cámara, degradado
  y textura— y sombras de ambiente `GOBOS` —ventana, persiana, hojas, palmera, ramas, foco— de la luz principal sobre
  prenda y fondo —con fondo liso y gobo, el fondo se pinta como escena; el foco deja un charco de luz detrás—, en
  `view["bg"]`/`view["gobo"]` del proyecto; `OffscreenRenderer` para miniaturas y pruebas). Ventana `fashion.py`
  (`FashionView`, deshacer con `flow_history.History`). Pruebas en `tests/test_fashion.py`.
  Fase 2, arte sobre las piezas: `fashion_design` (sin ventana; capas `g["layers"]` de imagen o texto en mm del
  patrón, `layer_matrix` = T·R·S de (u, v) ∈ [-0,5, 0,5] con v hacia abajo y giro en el sentido de las agujas;
  `import_asset` copia a `fashion\recursos\<sha16>.<ext>` (un SVG, saneado con `ai_core.vectorize.sanitize`; también al
  soltarlo en el patrón) y recuerda ruta y fecha del original para
  `original_changed`/`update_from_original`; `placements`/`place` = posiciones de impresión relativas al escote;
  `copy_to_back`, `mirror_to_twin` —no voltea: el texto se lee—, `trim` no destructivo con `crop`; `render_piece`/
  `art_textures` = una textura RGBA por pieza, fila 0 = arriba de la pieza, recortada al contorno). El visor la mezcla
  en las caras de fuera (`uArt`, `uArtRect`, `set_art`) y `artDragged` mueve la capa elegida arrastrando sobre la
  prenda (`FM.pick`). `fashion_canvas.PatternCanvas`: piezas en plano a escala con regla en cm, asas de mover/escalar/
  girar, imán al centro, flechas = 1 mm, soltar archivos; varias capas con Ctrl/Mayús (`selection`; el
  conjunto se mueve, escala y gira con `DZ.transform_many`) y deshacer agrupado al escribir (`GroupedHistory`). En la ventana: Patrón / Dividida / 3D y pestañas Arte /
  Prenda; texturas a `PPM_DRAG` mientras se arrastra y a `PPM_VIEW` al soltar.
  Fase 3 (caída): choque de la tela consigo misma (`_close_pairs`, rejilla sin scipy, `SELF_RADIUS`; no se repelen
  vecinos en el patrón ni lo que empieza junto), pasos finos al caer (`FALL_FACTOR`, estiramiento ≈2 %), brazos por
  el eje de cada manga (`BodyShape.fit_arms`). Arrugas por compresión (`strain` = FᵀF por vértice, `wrinkle_height`:
  crestas perpendiculares a la compresión con onda y altura por material) guardadas aparte de la caída (`wr`/`base`;
  `apply_wrinkles`/`rewrinkle` con `WRINKLE` none/soft/strong, sin volver a simular). Postura `POSES`
  worn/relaxed/hanging: «Brazos bajados» y «Colgada» construyen la prenda ya con los brazos de la postura
  (`POSE_ARM`, sin tocar la definición); `HangerShape` (percha visible, empuje con `prev` para no atravesarla,
  capucha hacia atrás); al final de la caída se frena fuerte (`SETTLE_FROM`) para que quede quieta. Vista `pose` y
  `wrinkles` por prenda (sección «Caída» en la pestaña Prenda; entran en `FashionView._key`). El cuello polo cae
  pegado y queda por fuera del cuerpo (`_collar_outside`) y se sombrea por las dos caras (`uTwoSided`).
  Fase 4 (equipaciones y acabados): capas vectoriales en `fashion_design` recortadas a la pieza —`shape` (`SHAPES`,
  liso o degradado), `stripes` (colores, franjas, hueco), `pattern` (`PATTERNS`; camuflaje por ruido en caché) con
  alto propio `h` (`VECTOR_KINDS`, `set_width` escala los dos, se pintan en mm locales con `local_matrix`) y `trim`
  (ribete o cenefa a lo largo de un borde: `edge`, `offset`, `width`, `TRIM_MOTIFS`; `trim_centerline` desplaza el
  borde hacia dentro; no se mueve: `movable`; `hit`/`corners` necesitan la pieza)—; texto en arco (`arc`) con dos
  contornos; `add_jersey` (nombre en arco + número en la espalda y pequeño delante); posición «Etiqueta del cuello».
  En `fashion_doc`: combinaciones de color (`colorways`: `capture_colors`/`apply_colorway`, también colores del arte
  que no es imagen), lavado (`WASHES`, `set_wash`), forro de la capucha (`lining`) y forma de la etiqueta (`label_shape`,
  `garment_pieces` recorta su contorno sin tocar la malla; `uCut` en el visor), que `looks` pasa al visor
  (`washed()` en el shader, cara de dentro con `uInside`). Paneles en `fashion_kit_ui.py` (`StylePanel`,
  `ColorwaysBox`, `WashBox`, `LiningBox`, `JerseyDialog`).
  Fase 5 («Enviar a DTF», `fashion_dtf.py` sin widgets + `fashion_dtf_ui.SendDialog`, botón junto a «Guardar imagen»):
  `zones` = capas visibles de cada pieza a menos de `ZONE_GAP` mm; `render_zone` las compone **desde las capas 2D**
  (nunca el visor) a los ppp pedidos (300; menos si pasa de `MAX_PX`), recortadas a la costura y al contenido, PNG
  RGBA con sus ppp en `fashion\dtf\<proyecto>\<prenda>\<zona>.png`; `position`/`describe_position` = medida y
  distancia al escote (va en las notas del diseño); `send` las añade por referencia a un trabajo de `dtf/` nuevo o
  abierto (origen «fashion» con proyecto, prenda, talla, pieza y zona) y reenviar actualiza tamaño, copias y vínculo
  sin duplicar. Sin espejo, lavado ni blanco: eso lo decide DTF. Abre el trabajo con `Shell.open_workspace_file`.
  Arte que cruza costuras: con `L["wrap"]` lo que sobresale por un costado, hombro o bajo de manga sigue en la pieza
  de al lado (`DZ.seam_pairs` rectas, `seam_transform`, `wraps_into`); `render_piece` y las zonas de DTF (`z["wrap"]`) lo pintan.
  Imágenes grandes (`fashion_shots.py`, «Guardar imagen…»): la vista en 4K (`view_shot`) y fotos de producto en 4K sobre
  blanco, frente/perfil/espalda a 4:5 (`product_shots`), con el arte a `art_ppm`.
  En 3D fuera de PhootFlow (`fashion_export3d.py`, acciones `fashion.file.export_glb` y `fashion.file.turntable`):
  GLB (glTF 2.0, escritor propio en numpy) de la prenda ya caída, una malla por pieza en metros con normales y UV,
  color en `baseColorFactor` o textura PNG (color + arte, sobre `DZ.piece_rect`) en las piezas con arte; `read_glb`/
  `accessor_array` = lector mínimo. Vídeo MP4 (mp4v) de una vuelta con `OffscreenRenderer` (`export_turntable`,
  6 s a 30 fps, 1080×1350, con cancelar). Pruebas en `tests/test_fashion_export3d.py` (el vídeo necesita OpenGL:
  con `offscreen` se salta).
  Colecciones (fase 5, motor sin ventanas, `fashion_collection.py`): en
  `doc["collections"]` (ya reservado en el formato) = {id, name, season, category, notes, items: [{garment,
  colorway|None}]}; `add_item`/`add_all_colorways` (sin repetir), `move_item`, `clean` (prendas o combinaciones
  borradas), `item_garment` = copia con la combinación aplicada, `compare_rows` + `differs` (columnas que cambian),
  `render_thumbs` con `OffscreenRenderer` y `contact_sheet`/`export_sheet` (hoja PNG). Pruebas en
  `tests/test_fashion_collection.py`. Vista (maqueta aprobada «A, tabla»): `fashion_collection_ui.CollectionsPage(view)`
  —lista con temporada · categoría · n prendas, «Nueva» y clic derecho (nombre, temporada, categoría, notas, duplicar,
  borrar); «Añadir prenda ▾», «Añadir todas sus combinaciones», «Exportar hoja»; miniaturas que se ordenan arrastrando
  y se quitan con ×; tabla «Solo lo que cambia» (columnas en negrita, «Igual en todas: …») o «Todo»; doble clic abre la
  prenda con esa combinación—; cada cambio por `view.commit` (Ctrl+Z). Miniaturas de la prenda ya caída con el
  `OffscreenRenderer` de la vista (sin OpenGL, una tarjeta con sus colores). Acción `fashion.window.collections`:
  `FCU.show(view)` usa `fashion_layout.show_collections(view, on)`: la página en la zona de trabajo en lugar de la
  prenda (`fa_work`, `collections_shown`) con su pestaña «Colecciones» en `SessionTabs` (`COLL_TAB`; clic en ella o en
  la del proyecto por `shell.tab_handlers`, × o salir de Fashion = la prenda) y Ventana › «Colecciones»; sin la
  distribución, en una ventana.
  Pruebas en `tests/test_fashion_collection_ui.py`.
  Un diseño en varios modelos (`fashion_transfer.py`, sin ventanas; acción `fashion.art.to_garments`): las capas de una
  prenda en otras del proyecto, en la pieza equivalente: delantero/espalda a la misma distancia del escote, mangas a la
  misma de la copa, el resto relativo a su caja; tamaño en mm conservado salvo que no quepa (`FIT_MARGIN`) o
  proporcional (`scale="fit"`); ribetes si existe el borde. Lo que no tiene sitio se dice. `L["from"]` = origen:
  aplicar otra vez sustituye la copia (`apply`, `apply_to_many`, `copies_of`). Pruebas en
  `tests/test_fashion_transfer.py`.
  Ficha técnica en PDF (`fashion_techpack.py`, «Ficha técnica…»): por técnica (`TECHNIQUES` DTF/serigrafía/bordado/
  sublimación), portada, medidas por talla, una página por zona acotada y avisos orientativos (`summary`, `preview`).
  La técnica elegida para cada arte en la barra de FashionMezcla (`L["tech"]`, `FX.zone_tech` = la más repetida de la
  zona) manda en su zona: la ficha mezcla técnicas (`s["techniques"]`, notas de cada una) y «Enviar a DTF» deja sin
  marcar las zonas que no son DTF. Zonas sin fotos (`DZ.is_vector`): también SVG y PDF en mm
  (`FX.write_zone_vector`, `paint_layers(vector=True)` con textos y SVG como trazados).
  Fase 6 (móvil, `fashion_mobile.py`; botón «Móvil» de la barra): `export_garment` escribe un `.pfgarment` (MAGIC +
  cabecera JSON + bloque binario alineado a 4) con la prenda **ya caída** (por pieza `pos`/`base`/`wr`, `uv`, `edge`
  y `ao` en uint8, triángulos, contorno, aspecto; bolsillos y etiquetas con `levels` por nivel de arrugas), cada capa
  como PNG en su propio marco (`box` en mm locales; ribetes `fixed` en su sitio), combinaciones y `state`. PhootFlow
  Pro (`../PhootFlow-Mobile`, `packages/core/src/fashion` + `apps/pro/src/Fashion.tsx`, sección «Moda») lo pinta
  con WebGL2 y el sombreado de `fashion_gl`, y cambia color (prenda/pieza), combinación, lavado, forro, arrugas y
  sitio/ancho/giro/visibilidad de las capas, o añade imágenes (`added`). `apply_changes` lo trae a la prenda del
  mismo proyecto (con Ctrl+Z); una combinación elegida allí se aplica entera aquí. Nada se simula ni repinta en el móvil.
- `workspaces/` + `tattoo/` — **Specialized Workspaces** sobre los entornos; el primero, **TATTOO STUDIO**
  (WS-TATTOO: complemento de PF-DES, incluido en PF-ALL; diseño en `docs/tattoo_studio_arquitectura.md`).
  `workspaces.registry` (sin Qt): `Workspace` y `access(ws, entitlements)` (derecho del workspace + entornos que
  necesita; mensaje con la oferta del catálogo). En el `Shell`: botón «Espacios», `switch("ws:<id>")` con la
  puerta (`_entitlements()`), vista creada al entrar. La puerta solo está ahí: nunca en Graphics/Vector.
  `tattoo/model.py` (proyecto `.pftattoo`, diseños por referencia con `flow_assets`, tamaño real en mm, estado,
  `new_vector_design`, `pipeline`), `store.py` (`%APPDATA%\PhootFlow\tattoo`: proyectos, versiones, recuperación,
  papelera), `styles.py` (14 estilos + propios), `thumbs.py` (SVG saneado con AI Core) y `view.py` (`TattooView`:
  Proyecto, Diseños, Estilos). Designer (`designer.py`): los diseños vectoriales se abren en la **misma**
  VectorView, que el Shell presta (`Shell.borrow_view`/`return_views`, `holder.release_view`) bajo una banda de Tattoo
  (volver, grosor en mm del estilo para lo que se dibuje, «Crear stencil» aún desactivado); vuelve a su sitio al
  cambiar de entorno o cerrar. Sin fotos corporales todavía. Pruebas en `tests/test_tattoo.py`.
  **Catálogo de workspaces** (auditoría en `docs/hoja_de_ruta/workspaces_registro.md`): 18 registrados. Estados
  `planned`/`development`/`beta`/`active`. «Funcional» quiere decir que no está planificado y que el módulo de su vista
  existe; «disponible» quiere decir funcional y con su derecho en `derechos.GRANTS`. `all_workspaces()` = solo los
  funcionales (menú, Ctrl+K, Academy); `catalog()`, `state`, `describe`, `snapshot` = todos, en JSON (para el WORKSPACE
  CONTEXT ENGINE). Los planificados están en `workspaces/catalog.py`, con el derecho reservado `workspace.<id>.access`
  (sin alta comercial), `proposed_products` solo como propuesta, motores de `workspaces/engines.py`
  (`exists`/`partial`/`missing`), flujos, integraciones, esquema de configuración y perfil. **Al dar código a uno**:
  registrarlo en su paquete con el mismo id y `product` y añadir el módulo a `_BUILTIN` **después** de
  `workspaces.catalog`; sustituye la entrada planificada y hereda lo que no declare. Ids con guion (`real-estate`).
  `load_builtin` no se cae si un módulo falla (`load_errors()`). Pruebas en `tests/test_workspaces_catalog.py`.
- `workspace_context/` — **WORKSPACE CONTEXT ENGINE** (sin Qt): qué destino encaja con una carpeta. Diseño, modelo
  de datos y fases en `docs/workspace_context_arquitectura.md`. Fase 1 hecha: `model` (`normalize`/`words`,
  `Signals` = palabras, escenas de la IA de Events, extensiones, objetos y peso; `Target` con id estable
  `env:<entorno>` / `ws:<id>` / `events:<tipo>` y `open` = lo que recibe `Shell.switch`; `Availability`) y
  `targets` (`all_targets` = los 7 entornos + los tipos de `session_setup.TYPES` sin «Automático» + `R.catalog()`;
  `discover(ent)` → `available` / `locked` (existe y la licencia no lo incluye, con el motivo de `registry.access`)
  / `planned` (no funcional: nunca disponible)). Cada destino declara sus señales donde vive: el workspace con
  `keywords`, `file_ext`, el `tipo_sesion` de su perfil y `extra["context"]`; el tipo de sesión con `keywords`,
  `objects` y su `style` como escena. Decisión de David: mientras un workspace no se pueda abrir, se recomienda su
  tipo de sesión de Events (`Discovery.stand_in`: NIGHTLIFE → `events:disco`). Fase 2 hecha: `signals.collect`
  (solo lectura: palabras de la carpeta, de sus dos de arriba y de descripción/etiquetas; primer nivel de archivos
  con RAW + JPG gemelo = una foto y documentos de PhootFlow; EXIF de ≤ 24 fotos repartidas con `E.read_meta`
  —cámaras, días, ISO y focal medianas, orientación por cabecera—; `analisis.json` de Events leído tal cual:
  reparto de escenas por voto, objetos ≥ `OBJ_MIN`, caras; `with_ai` = nivel 4 opcional, quien llama decide) y
  `recommend.recommend(sig, discovery, extra, saved)` → `Recommendation` (destino, confianza, fuente, motivos,
  alternativas, `auto`, `stands_in_for`, `missed`). Evidencias por destino con fuerza 0..1 × `SOURCE_WEIGHT`
  (proyecto > regla > archivos > memoria = nombre = análisis > IA > metadatos); lo de un workspace que no se abre
  pasa a su sustituto; un workspace y el tipo de sesión de su perfil son la misma familia y no se restan
  confianza. Sin destacar nada por debajo de `SUGGEST_MIN` o si solo hay metadatos; `auto` solo con proyecto o
  regla (nunca IA); lo que encajaría pero no se abre ni tiene sustituto va a `missed` con su motivo. `extra` =
  `Evidence` de reglas y memoria (fases 6-7), `saved` = destino del proyecto (fase 4). `recommend_folder` junta
  todo. < 300 ms con 2000 archivos sin EXIF. Pruebas en `tests/test_workspace_context.py`.
  Fase 3 hecha: «Abrir carpeta» (`ModeDialog(parent, carpeta, derechos)`, el mismo desde cualquier entorno) muestra
  `workspace_context_ui.ContextPicker` en lugar de los 4 botones fijos: tarjeta del recomendado (motivos, «Confianza
  N % · por …», doble clic = abrir), chips de lo demás que la licencia abre por familias, y en gris lo que encajaría
  sin poder abrirse (`missed`). Recomienda con lo instantáneo y lee el EXIF en un hilo (`_deep_done`: cambia la
  elección solo si el usuario no ha tocado nada). Sin pistas: Events marcado, como antes. `ModeDialog.choice` =
  `target.open`, `target`, `session_type()`. `Shell.open_folder_in(carpeta, choice, preset, session_type)`: en una
  sesión nueva de Events aplica el tipo elegido antes del panel «¿Cómo editar?» (`SSU.propose` si no hay perfil de
  ajustes; con perfil, solo `style`); con trabajo guardado no toca nada; workspaces por `switch`. Pruebas en
  `tests/test_workspace_context_ui.py`.
  Fase 4 hecha: `workspace_context.project` — la carpeta recuerda dónde se trabajó en `<carpeta>/.phootflow/
  contexto.json` (solo un índice: `current`, `used` con primera/última vez y veces, última `recommendation`; JSON
  dañado → `contexto.dañado.json`; claves desconocidas se conservan; escritura atómica; sin carpeta o de solo
  lectura no pasa nada). `note_use` al abrir con el selector (`Shell._note_use`) y al pasar a Events/Studio/Edits/
  Graphics con la carpeta (no en el arranque, `_started`); volver a Events no pierde el tipo de sesión. «Abrir
  carpeta» con contexto guardado abre directamente allí (`RC._project`, o su sustituto) y lo dice junto al chip de
  la carpeta; si la licencia ya no lo da, sale el selector con lo guardado. Ctrl+K «Abrir esta carpeta en…»
  (`open_folder_elsewhere`) vuelve a preguntar.
  Fase 5 hecha: perfiles de trabajo (`workspace_context.profiles`): destino (`target`, id de `targets`) + ajustes
  guardados de Events por nombre (`events.preset`) + claves sueltas de `SP.KEYS` encima (`events.values`); nada
  duplicado. 6 incluidos en `assets/workspaces/perfiles/`, los tuyos en `%APPDATA%\PhootFlow\workspaces\perfiles`
  (mandan por id; borrar restaura), `.pfperfil` al importar sin pisar ids y sin `DANGEROUS` (`del_disc`,
  `trash_orig`); claves desconocidas se conservan; dañado → `.dañado`. Un perfil no concede nada (`access`; el
  sustituto si el workspace aún no se abre). Selector: sección «Perfiles de trabajo» (`ContextPicker(store=)`,
  `selected_profile`; los que la licencia no abre, desactivados) y `ProfileManager`/`ProfileEditor` (nuevo, desde un
  tipo de sesión, editar, duplicar, borrar/restaurar, exportar, importar). Elegir uno pone sus ajustes en el combo
  de «Abrir carpeta»; `open_folder_in(…, profile)` aplica `events.values` en sesiones nuevas y `contexto.json`
  guarda el perfil.
  Fase 6 hecha: reglas del usuario (`workspace_context.rules`, `%APPDATA%\PhootFlow\workspaces\reglas.json`):
  `when` = `name_contains`/`path_contains`/`exts` (una de cada grupo, todos los grupos; sin tildes ni mayúsculas;
  sin condiciones no coincide), `then` = `target` + `profile`, `direct` = abrir sin el selector; el orden es la
  prioridad, interruptor general `enabled`. Solo eligen destino y perfil, nunca ejecutan nada. `evaluate` → la
  primera que coincide y se abre (o su sustituto); las de un destino sin licencia se ignoran y se dicen
  (`Recommendation.notes`). `RC.apply_rule` manda sobre lo adivinado (confianza 1, fuente «regla», lo adivinado
  queda en alternativas, `rec.profile` preselecciona el perfil) pero no sobre el contexto guardado. Selector:
  «Reglas…» (`RulesManager`, `RuleEditor`: nueva, desde esta carpeta con `suggest_from_folder`, editar, activar,
  subir/bajar, borrar); `Shell.open_folder` abre directamente con una regla `direct`.
  Fase 7 hecha: memoria de elecciones (`workspace_context.memory`, `%APPDATA%\PhootFlow\workspaces\memoria.json`):
  lo que eliges en el selector (`Shell.open_folder` → `MM.record`, nunca lo que se abrió solo) se cuenta por palabra
  del nombre de la carpeta (las de las dos de arriba valen la mitad; sin números, relleno ni `tmp`) → destino y
  perfil, con fecha (lo antiguo pesa menos, `HALF_LIFE_DAYS`; como mucho `MAX_WORDS`). `evidence` → `Evidence` de
  fuente «memoria» para `recommend(extra=)` desde `MIN_TIMES` veces; `preferred_profile` preselecciona el perfil.
  Nunca da `auto` ni toca perfiles o reglas; reglas y contexto guardado mandan. «Lo aprendido…» en el selector
  (`MemoryDialog`: apagar, olvidar una palabra o todo); apagada no escribe ni sugiere.
- `celebration/` — **CELEBRATION STUDIO** (WS-CELEBRATION: complemento de PF-PHO, incluido en PF-ALL, `vendible =
  false`; exige events; studio, edits y flow opcionales). Auditoría, decisiones y 8 fases en
  `docs/celebration_studio_arquitectura.md` (ojo: PF-PHO no trae FLOW; decidir antes de álbumes y galerías). Fase 1
  hecha: `celebration/model.py` (proyecto `.pfcelebration`: 14 tipos `TYPES`, perfil, fecha, estado, cliente;
  colecciones `places`, `contacts`, `team`, `services`, `moments`, `participants`, `groups`, `group_shots` con
  `add`/`update`/`remove`/`move` que mantienen las referencias; cronología por hora, `overlaps` del mismo responsable,
  `next_moments`; `shot_people` = nombrados + sus grupos + sus papeles; `find_people` sin tildes; consentimiento por
  persona —imagen, publicar, caras, entrenar IA siempre no por defecto, quién firma: un menor sin firma no cuenta,
  `consent_state`, `publish_blockers`—; **reconocimiento de caras apagado** y solo con el sí de todos
  (`can_enable_faces`); `sources`/`albums`/`galleries`/`deliverables` vacíos hasta sus fases; `pipeline`),
- `draw/` — **Drawing & Illustration Engine** compartido (sin Qt; diseño de ILLUSTRATION STUDIO en
  `docs/illustration_studio_arquitectura.md`: las ilustraciones serán `.pfvector` ampliados con nodos `raster`, y
  la opacidad de capa pasará a aplicarse al conjunto en todos los documentos). Fase 1a hecha, aún sin interfaz ni
  uso en Vector: `input` (`Sample`, `PressureCurve`, `DeviceProfile` por dispositivo y no por marca —Wacom, XP-Pen,
  Huion… por Windows Ink/WinTab vía Qt, sin SDK—: lo declarado que no cambia se descarta, umbral, borrador por
  punta o botón; `DeviceStore` en `dibujo\dispositivos.json`), `tips` (punta con dureza/elipse en caché),
  `dabs` (`DabPath`, `BASIC`), `raster` (`TileSurface`: teselas 256 px RGBA uint8 premultiplicado, dispersa) y
  `paint` (`Stroke`: búfer de trazo, opacidad tope + flujo, borrar, bloquear alfa, `flush` por fotograma con
  `cv2.blendLinear`, `Edit` = teselas antes/después). Medida: `python tools/bench_draw.py` (p95 del fotograma
  ≤ 8 ms hasta 500 px). Pruebas en `tests/test_draw.py`.
  Fase 1b hecha: nodo `raster` de Vector (`vector_raster.py`: teselas PNG con alfa normal en
  `vectores\recursos\raster\<id>`, solo las cambiadas al guardar; un duplicado escribe en su propia carpeta;
  deshacer con la operación «fn» de `vector_history`, `tx.custom`), herramienta Pintar Mayús+B
  (`vector_paint_tool.RasterTool`: lápiz, tinta, aerógrafo y borrador; caché en tres partes durante el trazo),
  tableta por `draw/qt_input.py`, `Stabilizer` en `draw/stabilize.py` y giro de la vista
  (`VectorCanvas.rotation`, Ctrl+Alt+←/→/0; mesas, cuadrícula y guías en el plano con `_flat_painter`; reglas con
  giros rectos —90°, 180°, −90°— midiendo el eje que toca, `rulers_fit`/`_ruler_axes`/`_ruler_ticks`, y la guía
  sacada de una regla paralela a ella en pantalla; con un giro libre no hay reglas, `tests/test_vector_rulers.py`). Detalle en §17 del documento. Pruebas en `tests/test_vector_raster.py`.
  Fase 2 (motor hecho, sin interfaz): `vector_compose.py` (grupos y capas aislados con opacidad < 1, fusión o
  máscara —también en los documentos de antes—; 16 modos `blend`, los no separables con `edits_adjust.blend`;
  `mask` = nodo forma o raster en coordenadas del nodo, `invert`; `clip` = recortar a la base, también entre capas;
  en PDF/impresora sin capas aparte: máscaras y recortes de forma como trazado de recorte) y
  `vector_layer_ops.py` (sin Qt, con deshacer: `set_blend`, `set_clip`, `set_lock_alpha`, `add_paint_mask`,
  `mask_from_shape`, …; `RasterTool.mask_mode` pinta en la máscara). Raster: duplicar/pegar sin guardar copia los
  píxeles (`pix_of`), el SVG con `data-pf-type="raster"` se reabre como raster (`VRA.from_rgba`). §18 del documento.
  Pruebas en `tests/test_vector_compose.py`.
  Fase 3a (pinceles, sin interfaz propia): `draw/brush.py` (`BrushDef` JSON: punta round/image/builtin, grano,
  dinámicas `{in, out, curve, min, max}` de presión, velocidad, inclinación, dirección, giro, aleatorio y
  desvanecer a tamaño/flujo/redondez/dispersión/ángulo, `jitter`, `scatter`, `count`, `blend` erase; `resolve` =
  `based_on` + `over`; los dicts de la fase 1 dan los mismos toques), `draw/tips.py` (puntas de imagen y
  `BUILTIN_TIPS`), `draw/grain.py` (grano del papel repetible) y `draw/library.py` (`Library`: incluidos en
  `assets/pinceles/*.json`, propios en `pinceles\<id>.json` que mandan por id, recursos con huella, favoritos y
  recientes, `.pfbrush`/`.pfbrushpack`). `RasterTool` los toma de la biblioteca (`ALIASES` para las claves de la
  fase 1, `brush_choices`). Que Edits use el motor, pendiente. §19 del documento.
  Fase 3b hecha (pintura húmeda, `draw/wet.py`, §20): `mix` {load, pull} = `MixStroke` (difuminar, óleo: lee lo de
  debajo y el pincel se ensucia) y `water` {edge, bleed, multiply} = `WaterStroke` (multiplica y se seca al soltar:
  sangrado y borde); `draw.paint.make_stroke` elige el trazo y `vector_raster.begin` lo usa. Incluidos `pf.smudge`,
  `pf.oil`, `pf.watercolor` (categoría «Mezcla»). Pruebas en `tests/test_draw_wet.py`.
  Fase 3c hecha (§21): `draw/foreign.py` lee pinceles de Photoshop `.abr` (v1/v2 y v6/7/10, puntas de muestra),
  Procreate `.brush`/`.brushset` (punta y grano) y GIMP `.gbr`/`.gih`/`.vbr`, sin dependencias nuevas; solo la forma
  y lo seguro. `Library.import_file` los reconoce por la extensión (`import_foreign`, nunca pisa). Pruebas en
  `tests/test_draw_foreign.py` (archivos sintéticos).
  Pruebas en `tests/test_draw_brushes.py`.
  `celebration/profiles.py` + `assets/celebration/perfiles/*.json` (boda, bautizo, comunión, cumpleaños,
  quinceañera y general como datos; los del usuario en `celebration\perfiles` mandan por id; «Guardar como perfil»
  desde un proyecto), `celebration/store.py` (`ProjectStore`; duplicar no copia consentimientos ni `privado/`) y
  `celebration/view.py` (`CelebrationView`: Panel, Evento, Cronología, Personas, Grupos y fotos, Privacidad, con
  `RecordDialog`/`RecordTable` comunes; avisos por `_info`/`_ask`). Pruebas en `tests/test_celebration.py`.
  Fase 2 hecha, fuentes de fotos: `doc["sources"]` = sesiones de Events por `workspaces.photo_sessions` (enlazar o
  importar de una tarjeta copiando) con persona del equipo y desfase por cámara (`offsets`); `celebration/photos.py`
  (sin Qt) lee solo la caché de Events, hora corregida, reparto por momentos (el más concreto; madrugada tras la
  noche con `CM.clock`), `doc["photo_moments"]` a mano, `sync_offset` con dos fotos del mismo instante, avisos de
  reloj y filtro por persona por sus momentos (sin caras); sección «Fotos» en `celebration/photos_view.py`.
- `brand_core/` + `brand_studio/` — **BRAND STUDIO** (WS-BRAND: complemento de PF-CRV y PF-DES, incluido en PF-ALL,
  `vendible = false`; exige graphics + vector, flow opcional). Auditoría, propuesta y fases en
  `docs/brand_studio_arquitectura.md`. Fase 1 hecha: **una sola marca para todo PhootFlow** (sin Qt): `brand_core.model`
  (`.pfbrand`: estado, revisión, submarcas `parent`/`relation`, identidad, voz, colores con nombre/papel/CMYK/
  referencias escritas a mano con `verified`/tintes, familias con licencia y jerarquía tipográfica, logotipos con
  variante/fondo/tamaño mínimo/área de protección, recursos con categoría/soporte/estado; fichas de `flow_assets`
  **dentro** de la marca, no en biblioteca.json; `ref`/`fingerprint`/`stale` = qué partes cambiaron desde que un
  documento la tomó: avisa, nunca reaplica), `color` (WCAG, Lab, tintes; CMYK con el ICC de la imprenta vía LittleCMS
  o aproximado y dicho), `store` (`ProjectStore` en `%APPDATA%\PhootFlow\marcas`), `migrate` (idempotente,
  `marcas\migracion.json`: las marcas de la biblioteca de Flow con su mismo id y el kit de Graphics → «Marca de
  Graphics»; lo antiguo no se borra), `kit` (el kit de Graphics = vista de la marca activa, `marca.json["active"]`),
  `apply` (la única aplicación: `FM.apply_brand` y `G.apply_brand` delegan; guardan `doc["brand"] = ref`) y `logos`
  (documento de Vector con la paleta en muestras en `vectores\marcas\<marca>`, variantes monocromo/negativo/positivo
  en archivo nuevo). Graphics: selector de marca en la pestaña Marca (`brand_reload` al entrar). Flow: `BrandDialog`
  sobre brand_core y «⚠ cambió» en la marca del documento. Vista `brand_studio/view.py` (`BrandStudioView`: Panel con
  avisos y documentos de Flow desfasados, Identidad y voz, Logotipos con la VectorView prestada, Color, Tipografía,
  Recursos, Manual, Aplicaciones, Coherencia y Portal; Mockups se ve bloqueado; kit común `view_kit`). Pruebas en
  `tests/test_brand_core.py`.
  Fase 2 hecha, manual de marca (`brand_core/guidelines.py`): la marca → documento **de Flow** (`.pfflow`, preset
  «Manual A4», en `flow\documentos`) con 15 secciones generadas (`SECTIONS`: portada, índice con páginas, marca,
  misión, voz, logotipo, variantes, área de protección y mínimo, usos incorrectos, paleta con CMYK y aviso pantalla/
  imprenta, tintes y contraste, tipografía, jerarquía, recursos aprobados, normas; sin datos = sin páginas). Páginas
  con `brand_section`, elementos con `bg_key` (dato) y `bg_sig` (huella al generarlo): `update` sustituye lo
  generado que nadie tocó y **conserva** lo editado a mano, lo añadido y las páginas propias (detrás de su
  sección); `changes`/`changes_text` = «qué cambiaría» sin tocar nada. En la marca, `b["guidelines"]` = [{id, doc,
  status, brand_revision, brand_hash, sections, approved_version}]; `state` = current/outdated/missing por
  `brand_hash` (contenido; guardar la lista no desfasa). `update_manual` guarda antes una versión con nombre
  (`flow_store.snapshot`) y deja el manual en borrador (el aprobado queda en `approved_version`). PDF con
  `production.export_print_pdf` + `preflight` (`export_pdf`). Logotipos por referencia (`FA.place`). Vista: sección
  «Manual de marca» (crear con secciones, estado, qué cambiaría, actualizar, abrir en Flow —`Shell.open_from_flow`
  admite `flow`—, PDF). Pruebas en `tests/test_brand_guidelines.py`.
  Fase 3 hecha, aplicaciones (`brand_core/applications.py`): papelería, redes e impresión = **diseños de Graphics**
  (`KINDS`: tarjeta con reverso, carta A4, sobre DL, firma de correo, publicación cuadrada/4:5/historia, banners de
  LinkedIn y Facebook, cartel A3; o cualquier plantilla de Graphics con la marca, `TEMPLATE`). Datos de contacto en
  `identity.contact` (`contact`/`set_contact`; vacíos no se ponen). Enlace: `d["brand"]` + `d["brand_applied"]`
  (paleta y fuentes usadas), textos `el["brand"]`/`brand_text`, logo `brand="logo"`/`brand_logo`/`brand_bg` (los
  .pfvector/SVG a PNG en `marcas\aplicaciones\<marca>`, `logo_png`). `state`/`outdated` (colores, fuentes, logos,
  textos), `changes` sin tocar nada, `update_application` solo al pedirlo: color n.º i de la paleta aplicada → n.º i
  de la nueva, fuente de título/texto → la nueva, textos y logos solo si nadie los cambió; copia de seguridad antes;
  **aprobada o publicada → copia nueva en borrador** (`replaces`). `notes` avisa del logo sin variante para fondo
  oscuro. `brand_core/refs.py`: qué diseños de Graphics y documentos de Flow usan la marca y cuáles se quedaron atrás
  (panel). Vista: sección «Aplicaciones». Pruebas en `tests/test_brand_applications.py`.
  Fase 5 hecha, coherencia (`brand_core/check.py`, sin Qt): 9 reglas `RULES` (colores fuera de la paleta por ΔE76
  con neutros admitidos, fuentes que no son de la marca, licencia de fuente sin comprobar/personal, logo para fondo
  claro sobre oscuro o al revés, tamaño mínimo en mm o px, área de protección invadida —unidad «x» ≈ ¼ del alto del
  logo, como el manual—, contraste WCAG, margen en mm, marca desfasada); en la marca solo lo que cambia
  (`b["rules"]`, `rules`/`set_rule`: activa, gravedad, umbral). `check(doc, b)` sobre diseños de Graphics y
  documentos de Flow (con maestras) → incidencias como las del preflight; lo de debajo = forma opaca que cubre el
  centro o el fondo; con una foto debajo no se juzga. Nunca corrige solo: `fix` solo colores (el más parecido de la
  paleta) y fuentes (título/texto), y `save` deja antes copia (Graphics en `marcas\aplicaciones\<marca>\copias`,
  Flow con versión con nombre). Vista: sección «Coherencia» (reglas, comprobar los que usan la marca o un archivo,
  corregir uno, abrir). En Graphics: `graphics.brand.check` (Ctrl+K, botón al pie del panel Marca y Archivo › «Comprobar marca…») abre `graphics_brandcheck_ui` (ir al elemento, corregir en un paso de Ctrl+Z). Flow y Vector con el mismo diálogo (`brandcheck_ui.py`: `BrandCheckDialog(parent, anfitrión, marca)` y `GraphicsHost`/`FlowHost`/`VectorHost`): Flow, botón «Comprobar» junto a «Marcas…» y `flow.design.brand_check` (la marca aplicada al documento o la activa); Vector, Archivo › «Comprobar marca…» (`vector.file.brand_check`) con `brand_core/check_vector.py` (colores, paradas de degradado, fuentes, licencia y marca desfasada; `changes` → un paso del historial de Vector; logo, contraste y márgenes no). Pruebas en `tests/test_brandcheck_modules.py` y
  `tests/test_brand_check.py`.
  Fase 6 hecha, familias y portal. Herencia (`brand_core/family.py`, sin Qt): una submarca hereda de su madre las
  partes de `b["inherit"]` (`BM.INHERIT`: colores y paletas, tipografía, logos, voz, contacto, reglas); lo heredado
  **no se copia**: `BS.load` da la marca efectiva (`_inherited`/`_from`/`_sig`, hasta `MAX_DEPTH` niveles, sin
  ciclos: `would_cycle`, `save` los rechaza) y `BS.save` guarda lo propio (`BF.own`): lo heredado sin tocar vuelve a
  lo del archivo, lo cambiado desde la submarca pasa a ser suyo; quitar una casilla deja copia; borrar la madre deja
  copia en las hijas. `load_raw` = el archivo tal cual. La huella es la de la efectiva: un cambio en la madre desfasa
  los documentos de las hijas. Paquete y portal (`brand_core/package.py`): `build` = carpeta + ZIP en
  `marcas\paquetes\<marca>` (logos con PNG/SVG, paleta JSON/CSS/ASE/PNG/TXT con lo comprobado y lo que no,
  tipografía solo nombres y licencias —nunca archivos de fuente—, manual en PDF, plantillas **aprobadas** en PNG y
  PDF, recursos aprobados, `LEEME.txt` con avisos); `share_package` lo sube a Drive con enlace de solo lectura,
  `update_share` en el mismo enlace (lo que sobra, a la papelera de Drive), `stop_share`; caducidad **manual**
  (`status`/`due`: pasada la fecha, aviso en el panel; nunca se cierra solo). En `b["portal"]`. Vista: casillas
  «Hereda» en Identidad, aviso en Color/Tipografía/Logotipos y sección «Portal» (Drive en un hilo). Pruebas en
  `tests/test_brand_family.py` (Drive falso).
- `portrait/` — **PORTRAIT STUDIO** (WS-PORTRAIT: **incluido** en PF-PHO y PF-ALL —composición v1 y 003—,
  `vendible = false`; exige studio + edits, events y flow opcionales). Auditoría, decisiones de David y 7 fases en
  `docs/portrait_studio_arquitectura.md` (valoración única = estrellas/marca de Studio; galerías con `flow_share` sin
  exigir FLOW, enlace abierto; sin IA generativa). Fase 1 hecha: `portrait/model.py` (`.pfportrait`: tipo, estado,
  cliente, shot list, vestuario, fondos, iluminación con luces y `LIGHT_RECIPES` por esquema, referencias por
  `flow_assets`, sesiones de Events con `workspaces.photo_sessions` —importar copia—, privacidad: sensible,
  consentimientos por uso, registro, `ai_allowed`), `portrait/profiles.py` + `assets/portrait/perfiles.json`
  (10 tipos como datos; los del usuario en `portrait\perfiles` mandan por id), `portrait/store.py`
  (`ProjectStore`; duplicar sin cliente, fotos ni consentimientos) y `portrait/view.py` (`PortraitView`: Panel,
  Planificación, Fotos —abrir en Events con `open_session_file`, en Studio/Edits con `open_from_flow`—,
  Privacidad, Tipos de retrato; Entrega bloqueada desde el catálogo con `add_planned`; hecha con
  `workspaces/view_kit`, sin QSS propio). Fase 2 (selección):
  `portrait/selection.py` (filas con el análisis y la revisión de Events, `recommend` con motivos y ráfagas por
  dHash —solo propone—, aceptar sugerencias y deshacer, expresión en `<carpeta>/.phootflow/portrait/
  expresion.json`) y sección «Selección» (rejilla, filtros, comparar 2–4, teclas 0–5 P X U C). Fase 3
  (retoque): `portrait/retouch.py`, niveles Natural/Editorial/Beauty como capas de Edits marcadas
  `portrait_studio` (piel con `texture` ≥ 40, retrato sin color de iris ni labios, imperfecciones y enfoque de la
  cara salvo en Natural; nunca licuar), `texture_kept` ≥ 0,65, lotes con deshacer (`apply_many`, `undo`) y
  sección «Retoque» (antes/después, quitar solo lo de Portrait, entregar desde Events con `_events_override`). Fase 4 (luz, color
  y fondo): `portrait/lighting.py` (lee patrón, relación, luz ancha/corta y reflejos de los ojos; relleno, recorte y
  fondo como capas de Edits marcadas `portrait_light`, «Ajuste fotográfico» o «Simulación»), `portrait/skin_color.py`
  (dominante de la piel solo fuera de la franja habitual, igualar la sesión; temperatura/matiz/exposición de Studio
  con deshacer) y `backdrops.py` común (fondos procedurales y sombra de contacto; modo `replace` del fondo de Edits). Fase 5
  (asistente, `portrait/assistant.py`): une selección, `retouch_hints`, luz y piel en sugerencias por foto (elegir,
  marcar descartada, retocar, rellenar, corregir piel) que solo se aplican al aceptarlas y se deshacen; medidas en
  `.phootflow/portrait/asistente.json`, sin IA generativa.
  Pruebas en `tests/test_portrait.py`.
- `ratings.py` — **valoración única** de las fotos (sin Qt): `rating`, `flag`, `label` (colores de Lightroom) y
  `client` en el archivo de Studio de la foto (`RT.write` solo cambia esas claves y devuelve lo anterior para
  `restore`). La leen Studio (fuera de presets y conservadas al restablecer o copiar), el XMP de Events
  (`xmp:Rating`/`xmp:Label` si la foto está valorada) y la biblioteca de Flow (`Library.rating_of`).
  Expresión: `eyes.expression` (blendshapes → ojos, sonrisa, boca a medias, mirada, ceño) y
  `engine.faces_raw_shared`.
- `signage/` — **SIGNAGE STUDIO** (WS-SIGNAGE: complemento de PF-DES, incluido en PF-ALL, `vendible = false`;
  exige graphics + vector, flow opcional). Auditoría del 3D de Fashion, arquitectura y 8 fases en
  `docs/signage_studio_arquitectura.md` (la lámina por cara a 1:1 es la única fuente; el 3D es una vista; producción
  nunca sale de una textura UV). Fase 1 hecha: `signage/catalog.py` (fichas `vehiculo.json` en
  `assets/signage/vehiculos/<id>/` y `signage\vehiculos\<id>\` del usuario, que mandan por id; categorías como
  datos, orígenes parametric/imported/oem —un genérico nunca lleva fabricante ni precisión `oem`—, precisión por
  vehículo y por cara `PRECISION` con `production_ready`, dimensiones desconocidas = None (nada inventado),
  `problems`, huella `sha256` de la geometría o de los parámetros, `ref_of`/`check_ref`, `check_catalog`,
  `printable_area`), `signage/model.py` (proyecto `.pfsignage`: cliente, estado `STATUSES` draft…archived con `log`, vehículo
  por referencia, variantes —al aprobar, la activa queda bloqueada hasta `unlock_variant`; duplicar crea una libre—,
  fotos de referencia por `flow_assets` (presentación, nunca medidas), panelado `roll_mm`/`overlap_mm`/`excess_mm`
  en None hasta que el taller los ponga, `pipeline`), `signage/store.py` (`ProjectStore` en
  `%APPDATA%\PhootFlow\signage`), `signage/workspace.py` y `signage/view.py` (`SignageView`: Proyecto, Vehículo,
  Diseño y Producción; aprobar guarda una versión con nombre; `ask=False` sin diálogos para pruebas). Icono
  `vehicle`. Fase 2 hecha: `signage/parametric.py` (sin Qt; `GENERATORS[plantilla] = (versión, función, parámetros)`:
  `van`, `car` —maletero o portón, 1 o 2 puertas por lado—, `box_truck` —cabina avanzada, bastidor no rotulable,
  caja; dos hojas o persiana como zona `restricted`— y `bus` —banda de ventanas, puertas a la derecha, indicador de
  destino—; los tres últimos con las piezas comunes `_Body`, la furgoneta conserva su código): la ficha de un paramétrico lleva solo `params` —**sin valores por defecto**: falta uno o son
  incoherentes = la ficha no carga— y al cargar (`C.apply_parametric`) se construyen medidas, caras (coordenadas
  `proj` en mm vistas desde fuera, `u` a la derecha de quien mira, `v` arriba, origen en el suelo y entre ejes;
  techo con `v` hacia el frente), paneles que cubren el contorno sin huecos (`clip_rect` Sutherland–Hodgman, nombre,
  caja, m², rotulable), zonas `glass`/`no_print`/`obstacle` (cristales, manillas, faros, rejilla, matrícula, pilotos,
  ruedas, retrovisores) y juntas entre paneles vecinos; siempre `illustrative`, y la versión del generador entra en la
  huella. 10 incluidos en `assets/signage/vehiculos/`, todos «genéricos»: 3 furgonetas, compacto, berlina, SUV,
  camión con caja, camión rígido grande, minibús y autobús urbano. `signage/drawing.py` (sin Qt): `face_image` (BGRA con OpenCV) y `face_svg` (plantilla a 1:1 en mm, capas
  contorno/paneles/juntas/zonas/aviso; «NO APTA PARA PRODUCCIÓN» si la cara no es de producción). En la vista,
  página Vehículo: cara dibujada, paneles y m² rotulables, «Exportar plantilla SVG…». Sin generador todavía: pick-up,
  articulado, motos, remolques. Fase 2b hecha, lámina (`signage/sheet.py`): un diseño **de Graphics** por cara en
  `laminas/<variante>/<cara>.json` (no Flow: Graphics no admite páginas de tamaños distintos), a **1 px = 1 mm**
  (`SHEET_DPI` 25,4, unidad mm), página = `rect_mm` de la cara; plantilla = elementos vector con `guide: True` encima
  del arte (Graphics los pinta solo al editar, no se eligen ni se imprimen), `sync` la rehace sin mover el arte en el
  vehículo, `zone_hits` avisa de arte sobre cristales/zonas, `duplicate` con la variante; pruebas `export_proof_pdf`
  (1:10, marcada) y `export_face_png`. Vista: página Diseño y Graphics prestado (`borrow_view("graphics")`) bajo una
  `BorrowBand`: guarda en la lámina (`ddir`) y al devolverlo recupera su carpeta, su diseño y su pantalla.
  Pruebas en `tests/test_signage.py`.
- `sports/` — **SPORTS STUDIO** (WS-SPORTS: complemento de PF-PHO, incluido en PF-ALL, `vendible = false`; exige
  events; studio y graphics opcionales). Auditoría, decisiones y fases en `docs/sports_studio_auditoria.md`. Fase 2
  hecha: **un archivo `.pfsports` por club** (decisión de David: los clubes no se mezclan; «Guardar una copia para
  otro PC» = `store.export_copy`, se abre con `import_file` sin pisar). `sports/model.py` (sin Qt: ficha, temporadas
  `seasons` + `current`, equipos con disciplina y categoría, deportistas con dorsal, licencia `external_id`, menor,
  tutor, `active` —una baja no borra— y el **consentimiento de `celebration.model`** (`CM._consent`,
  `consent_state`), eventos con equipos, rival, competición, resultado y sesiones de Events por
  `workspaces.photo_sessions` —una carpeta, un evento—; caras del club solo con el sí de todos y se apagan solas;
  `log` de solo añadir: consentimientos, plantillas, sesiones, caras; `pipeline`), `sports/catalog.py` +
  `assets/sports/disciplinas.json` (18 disciplinas y categorías por edad; las del usuario en `sports\disciplinas`
  mandan por id), `sports/roster.py` (CSV/XLSX con `flow_merge.read_table`: `guess_mapping`, `plan` sin tocar
  nada, `apply`; reconoce por licencia o nombre único; una celda vacía no borra; nunca importa consentimientos;
  solo el año = menor si puede no tener 18) y `sports/view.py` (`SportsView`: Panel, Club, Equipos, Deportistas,
  Eventos con sesiones, Clasificar, Privacidad; kit común `workspaces/view_kit.py`; reutiliza `RecordDialog`/
  `RecordTable` de CELEBRATION). Pruebas en `tests/test_sports.py`.
  Fase 3 hecha (clasificar, sin caras): `sports/assign.py` (asignaciones foto ↔ deportista/equipo en
  `<salida>/.phootflow/sports.json` junto a la sesión, de un club y un evento; origen manual/bib/kit/context/face,
  estado suggested/confirmed/rejected: **nada se confirma solo**, lo rechazado no vuelve, lo manual manda),
  `sports/classify.py` (sobre `analisis.json` de Events sin revelar ni tocar nada; salta las descartadas; disciplina
  por foto con CLIP y `assets/sports/disciplinas_embeddings.*` de `tools/crear_embeddings_disciplinas.py`;
  secuencias de ≥ 3 disparos a ≤ 2 s), `sports/kits.py` (color del torso de las personas de YOLOX contra los colores
  escritos del equipo y `rival_colors` del evento; nada si dos equipos visten parecido) y `sports/bibs.py` +
  `ai_core/ocr/` (proveedores locales de lectura de números; **aún ninguno**: el modelo espera la decisión §7.7).
  Sección «Clasificar» de la vista (hilo `ClassifyThread`, confirmar/rechazar/deshacer/a mano, cada acción al `log`).
  Pruebas en `tests/test_sports_classify.py`.
- `dtf/` — **DTF PRODUCTION** (WS-DTF: complemento de PF-DES y PF-FSH, incluido en PF-ALL, `vendible = false`).
  Auditoría, arquitectura y plan en 8 fases en `docs/dtf_production_auditoria.md` (decisión de David: va antes que
  SIGNAGE y TATTOO). Fase 1 hecha: `dtf/model.py` (trabajo `.pfdtf`: cliente, material, perfil de producción de
  `production.Profiles`, estado `STATUSES` draft…archived con registro `log`, diseños por referencia con
  `flow_assets` con tamaño de impresión en mm —una imagen toma el de sus ppp, 300 si no trae—, copias, espejo y
  giro; `effective_dpi` del lado más pobre; `sheets`/`preflight`/`exports` vacíos hasta sus fases; `dashboard`),
  `dtf/store.py` (`workspaces.project_store.ProjectStore` en `%APPDATA%\PhootFlow\dtf`), `dtf/workspace.py` y
  `dtf/view.py` (`DtfView`: Panel, Trabajo, Diseños; Planchas, Tinta blanca, Corte, Preflight y Exportar se ven
  pero no se pulsan). Nada de lo que hay aquí toca los originales. Pruebas en `tests/test_dtf.py`.
  Fase 2 hecha (preparación): `production_core.py` (sin Qt ni Flow: unidades, `effective_dpi`, `issue` con qué/dónde/
  por qué/cómo arreglarlo, `alpha_stats`, `alpha_outline`; `production.py` lo usa y reexporta lo que tenía).
  `dtf/prep.py` (sin Qt al importar): pila no destructiva `design["steps"]` = [{id, type, on, p}] (`STEPS`: quitar
  fondo con `G.remove_background`, recortar lo transparente, recortar, girar, reflejar, contraste y color, quitar
  ruido, mejorar resolución con `FX.upscale` —en la vista previa solo multiplica el factor—, transparencias con
  umbral y motas, limpiar bordes con descontaminación); parámetros en px del original a resolución completa,
  escalados en la vista previa; `load_source` rasteriza SVG (saneado), `.pfvector` y Graphics a tamaño × ppp del
  perfil; `natural_size_mm` también de vectores; `prepare` → `Result` (`full_px` a resolución completa);
  `PrepCache` por prefijo de los pasos lentos; `issues` (falta, cambiado, ppp contra `min_dpi`/`rec_dpi` del
  perfil, proporción, opaco, semitransparencias, margen, ampliado, vacío); recetas en `dtf\recetas\*.json`.
  `DM.set_steps`/`fit_size`, `prep_px` (lo usa `effective_dpi`). Página «Preparar» (`dtf/prep_ui.py`, `PrepPage`):
  fondo de cuadros o color de prenda, ver el original, marcar semitransparencias, pasos con casilla, recetas,
  copiar a todos, ajustar el alto, «Guardar PNG preparado…» (archivo nuevo con sus ppp, nunca encima del original);
  vista previa en un hilo con contador de generación (`sync_render` en pruebas). Diseños: «Añadir desde…» la
  Biblioteca, Graphics y Vector (`sources`, `add_from`). Avisos por `_warn`/`_info`/`_ask` (sustituibles).
  Fase 3 hecha (tinta blanca): `dtf/white.py` (sin Qt) — `build(rgba preparado, ajustes, px_por_mm)` → `White`
  (máscara uint8, color tras quitar lo del color de la prenda, `stats`); ajustes `DEFAULTS` = **punto de partida,
  no universales**: umbral de alfa, `semi` threshold/halftone (trama binaria propia con lineatura en lpp y ángulo,
  `halftone`)/keep, `choke_mm` (negativo = spread) sin estrechar trazos de menos de `min_line_mm`, densidad,
  `knockout` del color de la prenda (ΔE76), retoques `edits` (trazos add/sub en 0..1 con radio en mm). Todo en mm:
  vale igual en la vista previa que a resolución completa. `view` (combinada sobre la prenda, máscara, diseño),
  `issues` (sin blanco, proporcional, trama fina, trazos perdidos con el choke, spread, knockout, densidad),
  `save_mask` (PNG L, opción negro = tinta; canal plano con nombre no, hasta verificarlo con un RIP).
  `doc["white"]` = ajustes del trabajo; `design["white"]` = solo lo que el diseño cambia (`DM.white_settings`,
  `set_white`, `reset_white`). Página «Tinta blanca» (`dtf/white_ui.py`, `WhitePage`, pincel en `PaintPreview`).
  Fase 4 hecha (planchas): `dtf/sheet.py` (sin Qt) — `doc["sheets"]` = film de ancho fijo y largo fijo o que crece
  hasta `max_length_mm`, márgenes, separación, elementos {design, x, y en mm, rot 0/90/180/270, locked};
  `auto_layout` = **propuesta** MaxRects con giros y 4 ordenaciones (nunca «óptima»; lo bloqueado es obstáculo),
  `conflicts` (solapes con la separación, fuera, sin tamaño), `missing` por `qty`, edición (duplicar, girar, alinear,
  repartir, candado, `snap`) y `metrics` (film, aprovechamiento por cajas y por tinta, coste con `price_per_m`).
  `DM.add_sheet`/`remove_sheet`. Página «Planchas» (`dtf/sheet_ui.py`, `SheetPage`): QGraphicsScene en mm con
  miniaturas ≤ 512 px en un hilo, solapes en rojo, cifras y lo que falta.
  Vista sobre `workspaces/view_kit.py` (`VK.WorkspaceFrame("dtf")`, páginas `VK.Page`, pendientes con
  `add_planned()` desde los `workflows` del catálogo; sin QSS ni colores sueltos: `theme.py`).
- `product/` — **PRODUCT STUDIO** (WS-PRODUCT: complemento de PF-PHO, incluido en PF-ALL, `vendible = false`;
  exige studio + edits). Auditoría, arquitectura, decisiones y roadmap en 9 fases en
  `docs/product_studio_arquitectura.md` (la escena = documento de Edits con capas nuevas; luz de escena común;
  la capa del producto nunca la toca la IA). Fase 1 hecha: `product/model.py` (proyecto `.pfproduct`: marca,
  cliente, colección, categoría, **carpeta de fotos** `folder` elegida por el usuario; productos con SKU, atributos
  `[[clave, valor]]`, variantes, etiquetas e imágenes por referencia con papel `ROLES` —una sola principal—,
  origen `ORIGINS` —solo photo/edited son documentales—, variante y ángulo; `import_photos` **copia** a
  `<folder>/Originales/<producto>/` sin pisar ni repetir y sin tocar el de partida; `rel` + `rebase` si la carpeta se
  mueve; `edit_state` = ajustes de Studio / capas de Edits junto a la foto; `pipeline`; `products_table` para
  `flow_merge`), `product/store.py` (`ProjectStore` en `%APPDATA%\PhootFlow\product`; borrar no toca las fotos),
  `product/profiles.py` + `assets/product/categorias.json` (20 categorías como datos: proporciones, tomas,
  flujos de fotografía, escenas, luces, `preflight`; las del usuario en `product\categorias\<id>.json` mandan por id
  y conservan claves desconocidas), `product/thumbs.py` y `product/view.py` (`ProductView`: Panel, Productos —abrir
  una foto en Studio o Edits con `open_from_flow`—, Categorías; Fondos y escenas, Iluminación, Ecommerce,
  Variantes, 3D y Catálogos se ven pero no se pulsan). Pruebas en `tests/test_product.py`.
  Fase 2 hecha (§7 del documento): flujos de fotografía como ajustes parciales de Studio (`assets/product/flujos.json`,
  `product/workflows.py`: `apply` solo escribe sus claves y devuelve lo anterior, `restore`) y página «Recorte»
  (`product/cutout.py` sin Qt + `cutout_ui.py`): IS-Net general (Apache-2.0, 179 MB, SHA-256, se descarga al pedirlo)
  o el quitar fondo de Graphics, máscara en caché junto a la foto, `refine` (filtro guiado de `bokeh`, objeto
  principal, motas, suavizar, crecer/encoger, difuminar) y pincel; el recorte solo da la transparencia (color tal
  cual). `save` → `Recortes/<producto>/` como imágenes derivadas (`PM.add_derived`, `process="cutout"`); nunca en
  `Originales/`. Pruebas en `tests/test_product_cutout.py`.
- `realestate/` + `perspective.py` + `stack.py` — **REAL ESTATE STUDIO** (WS-REAL-ESTATE, `real-estate`:
  complemento de PF-PHO, incluido en PF-ALL, `vendible = false`; exige studio + edits; events, flow y graphics
  opcionales). Auditoría, decisiones (staging 2D con recursos reales, sin IA generativa en la v1), motores de FOOD
  compartidos y fases F1–F9 en `docs/real_estate_studio_arquitectura.md`. Fase 1 hecha: `realestate/model.py`
  (propiedad `.pfproperty`: tipo, estado comercial, dirección, **datos verificados** `FACTS` con su fuente —lo que
  falta no se inventa ni se deduce de las fotos—, cliente; fichas por referencia con `flow_assets`: foto/vídeo/
  plano/documento, estancia, tipo de cambio `EDITS` original/photo/composite/generative con aviso `disclosure`,
  `derived_from` + `process`; el tipo más fuerte se contagia, un resultado nunca vuelve a original; quitar no borra
  el archivo), `store.py` (`ProjectStore` en `%APPDATA%\PhootFlow\inmobiliaria`, `results_dir`, `unique_path`,
  `duplicate`), `process.py` (HDR y perspectiva sobre fichas → TIFF 16 bits nuevo en resultados; sesión de
  Events) y `view.py` (`RealEstateView`: Panel, Propiedad, Fotografías, HDR, Perspectiva). Motores compartidos (sin
  Qt): `perspective.py` (cámara virtual H = K·R·K⁻¹ con la focal de los EXIF, lente k1, aspecto, recorte sin
  bordes, `auto` level/vertical/full o guiado con líneas, `proportion_report` avisa con estiramiento ≥ 1,2) y
  `stack.py` (horquillados por EXIF `group_brackets`, alinear fase + ECC a 800 px con guarda, radiancia con
  antifantasmas, relación de exposición medida —el EXIF manda solo si discrepa > 1 EV—, tono natural o Mertens,
  apilado de enfoque, `save_tiff16` nunca pisa). Fase 2 (página «Selección»): `item["pick"]` yes/no/"" (descartar
  no mueve ni borra) y `realestate/qc.py` (sin Qt: medidas a 900 px en `item["qc"]` con la firma del archivo —nitidez
  como en Events, quemado, giro y verticales de `perspective.auto`, lado corto, dHash—; `issues`, gemelas sin los
  orígenes de un HDR, `suggest_picks` solo entre las sin decidir; lista de tomas por tipo en
  `assets/realestate/tomas.json` con «una por dormitorio/baño» del dato verificado; estancia con CLIP con los textos incluidos
  `assets/realestate/estancias_embeddings.*` —se rehacen con `tools/crear_embeddings_estancias.py`—, marcada `room_auto`). Fase 3 (página «Luz»):
  `scene_light.py` (sin Qt, común: ventanas quemadas `window_mask` + vista traída de una toma más oscura de la misma
  serie `window_pull` —sin ella solo suaviza—, tinte de la luz quitado por zonas medido en paredes `wall_neutral`,
  cielo `sky_mask`/`replace_sky`, `interior`) y `RP.dark_candidates`/`run_lighting`: «composite» solo si se cambió
  el cielo. Vista
  con `workspaces/view_kit.py`. Pruebas en `tests/test_realestate.py`.
- `nightlife/` + `workspaces/photo_sessions.py` — **NIGHTLIFE STUDIO** (WS-NIGHTLIFE: complemento de PF-PHO,
  incluido en PF-ALL, `vendible = false`, en `CATALOGO_V1` y la 003; exige events + studio + edits; flow y graphics
  opcionales). Auditoría, 5 decisiones y fases N1–N9 en `docs/nightlife_studio_arquitectura.md` (no limpiar la noche:
  flash directo, grano y sombras son decisiones creativas; menores = marca manual, sin estimar edades con IA; los
  looks serán ajustes de Studio por foto). Fase N1 hecha: `nightlife/model.py` (evento `.pfnight`: 14 tipos
  `EVENT_TYPES`, fecha y fin —`valid_date`, fin antes del inicio se vacía—, recinto, promotor, organizador,
  fotógrafos, etiquetas, artistas con papel `ROLES` y franja HH:MM, horario `sorted_schedule` —antes de las 12 va
  después de medianoche—, `privacy` private/minors, `galleries`/`deliveries` guardados para N7; `pipeline` con
  look/galería/entrega «no disponible»), `nightlife/store.py` (`ProjectStore` en `%APPDATA%\PhootFlow\nightlife`) y
  `nightlife/view.py` (`NightlifeView`: Panel, Evento, Fotos; Look, Galerías y Presets se ven pero no se pulsan;
  «Abrir en EVENTS» con `Shell.open_session_file`). Común y sin Qt, `workspaces/photo_sessions.py`: sesiones de
  Events **por referencia** (`link`, sin repetir carpeta; `stats` lee `analisis.json`, `revision.json` —`keep` no
  va en la caché— y `exportadas.txt`; carpeta perdida = aviso) e `import_photos` que **copia** desde la tarjeta
  (`.part` + `os.replace`, salta lo idéntico, renombra -2 con su `.xmp`, nunca mueve ni borra; carpetas ocultas y
  `.phootflow` fuera). Pruebas en `tests/test_nightlife.py`.
  Fase N2: `night_fx.py` (sin Qt) = **el único grano de PhootFlow** y los efectos de película y óptica. Los tres
  granos de antes (Studio `studio_classic`, B/N de Events `bw_classic`, «Granulado» de Edits `cell_grain`) dan lo
  mismo bit a bit (pruebas contra copias del código viejo). Grano «orgánico» (`grain_model`): racimos, color aparte,
  respuesta sombras/medios/luces, máscara de Studio (`grain_mask`). `film_stage` antes del LUT: aberración lateral
  (`chroma_ab`), halation y bloom (luces por el canal más alto, resplandor a ≤ 1024 px) y película caducada
  (`film_age`). En Studio: `DEFAULTS` + `NF.DEFAULTS` (sin tocarlos, el revelado de siempre), sección «Grano y
  película» en Detalle, `_AI_AFTER` y grupo «Efectos» de `propagate`. Pruebas en `tests/test_night_fx.py`.
  Fase N3: flash **simulado** (`NF.flash`, 7 `FLASH_MODES`) sobre el lineal antes del tono (`flash_stage` en
  `SE.render`): sujeto de `bokeh.subject_lowres` (vista con la exposición subida, `_detect_view`) y caída con
  `bokeh.depth_map`; aplanado solo en el sujeto, sombra arrojada que nunca cae sobre él, cono, color, focos encendidos.
  `recover_highlights` (`hl_recover`): solo el sujeto, nunca las fuentes de luz pequeñas. 8 `TEXTURES`
  (`film_texture`, con el ruido de `fx_engine`; campos suaves a ≤ 1024 px con `_field`). `night_looks.py` (sin Qt):
  12 `COLORS` y 15 `PRESETS` como ajustes parciales de Studio, combinables por `GROUPS` (cada grupo que trae va
  completo, `group_values`; nunca exposición, recorte, valoración ni máscaras); en Studio, grupos «Noche» y «Noche ·
  Color» de presets y controles en la sección «Flash, grano y película».
  Fase N4: atmósfera y movimiento como **capas de Edits** (`night_atmos.py` sin Qt + `night_atmos_ui.py`; tipos
  `atmosphere` y `motion` en `EE.KINDS`/`PIXEL_ORDER`, Capa › Nueva capa y ＋): láser, neón (solo desde luces
  saturadas), humo/niebla (más lejos del sujeto con `depth_map`) y focos, con 8 `PRESETS`; zoom, arrastre, estelas
  (conservan el color de la luz), fantasmas y ráfaga alineada (`stack.align`). En lineal con tablas sRGB; campos a
  ≤ 2048/1024 px; `protect` × sujeto y caras de YuNet (`faces`) protegidas aplicando la protección al campo de luz.
  Pruebas en `tests/test_night_atmos.py`.
- `engraving/` — **ENGRAVING STUDIO** (WS-ENGRAVING, `vendible = false`, sin compatibles ni inclusión en PF-ALL hasta
  que David lo apruebe: con un token v2 no se entra; con el v1, sí). Grabado y marcaje láser sobre Vector; máquina de
  referencia: **láser de diodo GRBL**. Auditoría, decisiones y fases en `docs/engraving_studio_arquitectura.md`.
  Fase 1 hecha: `products.py` (sin Qt; 20 plantillas de pieza en mm —rect/circle/cylinder; el cilindro se desarrolla
  a π·d × alto—, zona de grabado, agujeros; las propias en `engraving\plantillas\*.json`; `guide_layer` = capa
  bloqueada `pf_role` con la pieza que nunca se exporta, `apply_to_vector`/`strip_guides`), `model.py` (trabajo
  `.pfengrave`: pieza, diseño `.pfvector` por referencia con `flow_assets` —estado ok/modified/missing, aceptar,
  reenlazar—, importar SVG a su tamaño o imagen por sus ppp —sin ppp, encajada en la zona; se copia a `recursos/`—,
  `export_svg` en mm sin la guía y con el texto en contornos; `material`/`machine`/`operations`/… vacíos hasta sus
  fases; `pipeline`), `store.py` (`ProjectStore` en `%APPDATA%\PhootFlow\engraving`; `duplicate` reenlaza diseño
  e imágenes a la copia), `designer.py` + `view.py` (`EngravingView`: Trabajo, Pieza, Diseño, Exportar; el diseño se
  edita en la **misma** VectorView prestada, como Tattoo; vista hecha con `workspaces.view_kit`: Panel, Pieza, Diseño, Imagen, Exportar y las secciones `planned` del catálogo con «Próximamente»; el Designer es una `BorrowBand`). `vector_svg.to_svg(units="mm"|"cm"|"in"|"pt")` escribe
  width/height con unidad (por defecto, px como siempre). Nada de enviar a la máquina en esta fase.
  Fase 2 hecha, foto → grabado: motor común **`dither.py`** (sin Qt, para cualquier entorno; `process` → 0 = grabar,
  a tamaño real × ppp; Jarvis, Stucki, Floyd–Steinberg, Atkinson, Sierra por frentes diagonales en numpy, Bayer,
  semitono, umbral y grises; `PRESETS` solo de imagen, nunca potencia; `save_png` 1 bit con ppp),
  `engraving/imageprep.py` (ajustes por id de nodo en `doc["images"]`, tamaño por la matriz del mundo, el SVG lleva
  las fotos tramadas; la foto y el diseño no cambian) y página «Imagen» (`image_page.py`, vista previa en un hilo).
  Fase 3 hecha, materiales y operaciones (§7 del documento): `assets/engraving/materiales.json` (tipos con **solo
  seguridad** láser ok/caution/no, ninguna potencia ni velocidad), `materials.py` (biblioteca del usuario en
  `engraving\materiales`, recetas por línea/relleno/corte/imagen; lo que falta queda en None), `operations.py` (cada
  color del diseño = una operación; `sync` nunca borra; copia del material en el trabajo con aviso si cambió; CSV),
  `testgrid.py` (rejilla potencia × velocidad como trabajo normal; `choose` guarda la celda como receta) y páginas
  Material y Operaciones (`material_page.py`).
  Pruebas en `tests/test_engraving.py` y `tests/test_dither.py`.
- `storage/` — **STORAGE MANAGER** (sin Qt; con COLLABORATION y CONTENT PROTECTION, diseño, auditoría y etapas en
  `docs/PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md`, decisiones D-01…D-12 en `docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`:
  local primero, PhootFlow Cloud —Supabase— después; Drive pasará a `drive.file` con el token en DPAPI). Etapa S1 hecha:
  `storage/registry.py` (`%APPDATA%\PhootFlow\almacenamiento\registro.db`, SQLite WAL): `file_ref` con UUID que no cambia
  al mover, `file_version` = SHA-256 del contenido con papel `ROLES` y `lock` (nunca se pisa: un cambio es otra
  versión), `file_location` por proveedor/cuenta con `STATES`, `legacy_id` = los `flow_assets.asset_id` antiguos
  (misma fórmula, `legacy_asset_id`). `register` idempotente (reconoce movidos por contenido), `add_version` (la
  editada en otra ruta), `find_moved`, `duplicates`, `import_flow_library` (solo lee). Nunca toca los archivos. Aún
  sin uso en los entornos. Pruebas en `tests/test_storage_registry.py`.
  Etapa S2 hecha: `storage/providers/` (`StorageProvider` con `caps`; rutas relativas con «/» que nunca salen de la
  raíz, `clean_path`; `write_from` nunca pisa en silencio —mismo contenido no hace nada, otro lanza `Conflict`,
  pisar es `overwrite=True`—; borrar = Papelera) con `LocalProvider` y `SyncedFolderProvider` (Drive para escritorio,
  OneDrive, Dropbox: `detect()`, `Entry.cloud_only`). `storage/config.py`: `%APPDATA%\PhootFlow\almacenamiento.json`
  (cuentas sin secretos + reglas global/product/workspace/project × categoría; `resolve` campo a campo, `why`,
  `destination`, `problems`; sin reglas = como hoy). Events copia a la «carpeta sincronizada» con el proveedor
  (`Worker.upload`). Pruebas en `tests/test_storage_providers.py`.
  Etapa S3 hecha (sin el cambio de permiso): `storage/secrets.py` (`SecretFile`, JSON cifrado con DPAPI del usuario
  de Windows). El permiso de Drive va en `drive_token.bin` cifrado; el `drive_token.json` en claro de antes se migra
  al leerlo y se borra. `drive.py` añade `metadata`, `children`, `download`, `move`, `quota`.
  `storage/providers/gdrive.py` (`GoogleDriveProvider`, «gdrive»): rutas de nombres sobre ids (caché solo de
  carpetas), MD5 de Drive para no pisar (`overwrite=True` sustituye el contenido del mismo archivo: mismo enlace y
  comentarios), papelera de Drive, `duplicates_in`. Pruebas en `tests/test_storage_gdrive.py`.
  Permiso `drive.file` (D-05, D-334): PhootFlow solo ve lo que crea él. Quien conectó antes conserva el permiso
  completo hasta volver a conectar (`Drive.wide_permission`; aviso `drive.scope` de `settings_link.notices`, una vez).
  Events: la carpeta de entrega es opcional, vacía = «PhootFlow/Entregas/<sesión>» (`collab.transport.events.
  delivery_parent`); una carpeta pegada que ya no se ve da `PASTED_NOT_VISIBLE` antes de exportar
  (`check_destination`). Quitar un enlace que ya no se ve queda pendiente con `collab.transport.drive.NOT_VISIBLE`,
  nunca se da por quitado. `drive.not_visible(e)` = 403/404. Pruebas en `tests/test_drive_file_scope.py`.
  Etapa S4 (plan en `docs/hoja_de_ruta/plan_almacenamiento_S4.md`), hechos el estado y el modo híbrido. Modos de
  `config.MODES`: local · share · hybrid · cloud_cache (`cloud_first` se lee como cloud_cache). `storage/status.py`
  = el contrato con LIBRARY (§10, sin Qt, nunca escriben en el registro): `Storage.for_cfg(cfg).status/status_many/
  in_state/ref_for_path/path_for_ref/estimate/request/job/cancel/changes_since` (y funciones con la carpeta de
  siempre); estados local/both/cloud/upload/download/conflict/missing con `actions` = None o el motivo;
  `sync_folder(carpeta)` = lo que un módulo llama al acabar una etapa (solo en híbrido/caché; solo stat).
  `storage/sync.py` = la cola (`almacenamiento\cola.db`, hilo `start`/`stop`, `run_once` en pruebas): reanudable,
  prioridades (pantalla > entregas > documentos > ZIP > originales; «Descartadas» y lo oculto nunca), tope de banda
  (`Throttle`), alta en el registro y hash en su hilo. **Nunca pisa**: copia nuestra antigua → «Versiones
  anteriores/», cambiada por otro → «(conflicto, <equipo>, <fecha>)» al lado y estado conflict; al bajar, al lado.
  «Liberar espacio» solo con el MD5 de la nube igual en ese momento y el archivo sin cambiar, a la Papelera; nunca
  un original ni en modo local/share. Pruebas con el Drive falso en `tests/test_storage_status.py`.
  Por defecto el modo es «share»: conectar una cuenta no sube nada; solo sube lo que tiene una regla con modo híbrido
  o de caché elegida por el usuario. Ganchos (`storage/hooks.py`, nunca fallan ni frenan la ventana): el `Worker` de
  Events hace `hold`/`release` (la cola cede el paso mientras analiza o exporta) y `after_stage(salida)` al acabar de
  exportar; `export_visible.note_exports` llama a `after_files` (solo lo exportado, nunca la carpeta donde cayó).
  Al arrancar, `shell_wiring._start_storage` (desde `install`) importa y llama a `hooks.start_in_background` en un
  hilo (≈4 ms en el principal; sin modo híbrido no abre ni la cola) y `aboutToQuit` → `hooks.stop`.
  Conflictos (`storage/conflicts.py`): `info`, `resolve(queue, file_id, BOTH|LOCAL|CLOUD)` —la otra siempre en
  «Versiones anteriores», aquí y en la nube; comprueba antes que las dos siguen siendo las del conflicto
  (`ConflictChanged`); nunca por la fecha— y `cloud_copy` (la de la nube para mirarla). En LIBRARY (lámina
  LibraryNube, D-342): `library/cloud.py` (sin Qt: palabras, recuentos, `free_plan`, `bring_plan`) y
  `library_cloud_ui.install(screen)` (columna «Dónde está», filtros y estado en cada ficha, ficha de la derecha,
  páginas Liberar espacio y Conflicto; todo lo que lee el disco o la nube en su `Worker`; sin modo híbrido no se ve).
  Guía de Academy `library-nube`. Pruebas en `tests/test_storage_conflicts.py` y `tests/test_library_cloud.py`.
- `history/` — **HISTORIAL por acciones** de cada archivo (sin Qt; H1–H5 del roadmap de COLLABORATION, D-127…D-134 =
  CO-29…CO-36, diseño en `PhootFlow Capture Live/docs/16_PDM_HISTORY_AND_BRANCHES.md` §11). Motor hecho, **sin
  interfaz** (la tira «Historial ▴» es de la sesión de diseño; API resumida en `history/__init__.py`). `store.HistoryStore`
  (`%APPDATA%\PhootFlow\historial\historial.db` + `obj\<aa>\<sha256>` zlib): la unidad es la acción con nombre; cada
  una es punto (copia completa cada `CHECK_EVERY` 50 acciones, 10 min o al guardar) o delta reversible
  (`history.delta`, lo verifica antes de guardarlo); identidad = SHA-256 del JSON canónico (`canon`). Ramas = cabeza,
  base y cursor: deshacer/rehacer persistentes tras reabrir (`undo`/`redo`, `seek` sigue la pila del módulo);
  deshacer + algo nuevo = rama automática privada «Alternativa n» (`auto`). `new_branch`, `checkout`, `rename_branch`
  (una automática pasa a tener nombre), `archive_branch`, `set_main`, `delete_plan`/`delete_branch` (solo lo suyo;
  nunca tramo común, aprobado, compartido, hito ni check-in), `restore` («Volver aquí», mismo SHA-256), hitos,
  `mark_saved` (Ctrl+S), `approve`, `mark_shared`, `proposal` (H4). Equipo: `checkin` devuelve la versión + todas las
  ramas con nombre que cambiaron + sus hitos + lo aprobado; acciones, autoguardados y automáticas sin nombre no salen
  nunca (`team_view`, `recovery_branch` para H5). `timeline` = sesiones (pausa > 30 min) → horas → filas agrupadas
  («×12»), con marcas, nacimientos de rama y lo deshecho. Limpieza (`cleanup`, reloj inyectable): detalle 30 días
  (raster 7), luego un punto por hora/día/semana hasta 182 días y solo nombres; nunca lo protegido; 250 MB por archivo
  y 5 GB / 3 % del disco (`budget()["autosave"]`). `import_versions` + `versions_from_dir` traen las versiones de
  Flow, Fashion y workspaces. Con un `storage.registry` la clave es el `file_ref` (sigue al archivo movido).
  `history.live`: un `Tracker` por entorno sobre el `RecipeHistory` de `actions.bind` (token = identidad…, JSON);
  apunta en un hilo (`flush` antes de leer), vuelve con su `rollback`; `install(store)` escucha
  `actions.bind.add_listener` (antes/después de cada acción con nombre; las `.undo`/`.redo` mueven el cursor) y
  `note(env, nombre)` es para los commits de cada módulo (adaptadores de H2). En marcha con `history_shell` (sin Qt):
  `start(cfg)` desde `shell_wiring.install` (almacén + `HL.install`, limpieza en un hilo al arrancar y cada hora con
  el tope por archivo de Ajustes), `limits`, `usage` (este historial + carpetas `versiones`) y `budget` (tope total
  de Ajustes; aviso de `settings_link.notices` al 90 %, fila «Espacio total» de Ajustes). Pruebas en
  `tests/test_history_shell.py`.
  Tira «Historial ▴» (`history_ui`, maqueta APROBADA · C): barra fina abajo de la columna del Shell solo en los
  módulos con historial (`Host.on_switch`), botón «Historial ▴» (Ctrl+Alt+Z, `shell.history.toggle`) y «Principal · n
  acciones · última: …»; la tira encima del lienzo con ramas en chips (automáticas privadas, con nombre = las ve el
  equipo; clic derecho: nombre, principal, archivar, eliminar con `delete_plan`), Por sesión/Por hora/Todas, acciones
  con miniatura (lo deshecho atenuado), marcas de hito/rama/entregado y, por acción, Volver aquí, Rama desde aquí,
  Comparar con ahora (cortina con las vistas previas `thumb`, si el módulo las da) y hito; espacio del archivo con
  «Ajustes ›». Pruebas en `tests/test_history_ui.py`.
  Adaptadores H2 (Graphics, Flow, Fashion, Edits, Studio, Vector, Events): lo que no pasa por `bind.run` se apunta desde el commit de cada módulo
  (Graphics `commit`/`undo`/`redo` → `HL.note`/`module_undo`/`module_redo`; Flow y Fashion por los avisos de
  `flow_history.History`, `add_listener`; Edits `_commit` → `HL.note` y `_history_jump` = deshacer, rehacer y su
  lista, que mueven el cursor; su miniatura llega cuando la composición ya se ve, `HL.fill_thumb`; Studio al guardar los ajustes,
  `_save_cur`, con el nombre de su lista, y «Volver a…» desde ella; Vector por los avisos de
  `vector_history.History`, `add_listener`: «begin» abre el documento con su estado de antes, «commit» con el
  nombre del paso y su `merge`, deshacer y rehacer mueven el cursor y con la pila vacía siguen por el historial;
  Events, las marcas de las fotos —conservar, motivo, favorita— cada vez que se guarda la revisión,
  `engine.on_review_saved`: «before» abre la sesión con la revisión que aún está en el disco, el nombre sale de
  `events_actions.RecipeHistory.change_label`, «Descartar «a.jpg»», y se vuelve atrás solo con el historial). Dentro de una acción del registro solo apunta ella (`AB.running`). Sin
  nombre, `delta.describe` lo pone («Mover», «Añadir», «Cambiar el color»…); pasos seguidos con la misma clave
  (arrastrar, flechas) se funden (`record(merge=True)`, `MERGE_SECONDS`). El `RecipeHistory` de cada módulo da
  `thumbnail()` (PNG con `history.thumbs.png`; el `Tracker` la pide cuando la vista ya muestra el cambio y completa la
  de la acción actual en `flush`), `hist_restore(estado)` (volver por el historial vacía la pila en memoria),
  `hist_before()` (el estado antes del primer cambio visto) y, en Graphics, `hist_state` (su `Snap` no es JSON).
  Ctrl+Z / Ctrl+Y con la pila del módulo vacía (recién abierto o tras saltar por el historial) siguen con el
  historial (`HL.module_undo`, `undo_empty` de `flow_history`; CO-32/35). Pruebas en
  `tests/test_history_graphics.py`, `test_history_flow.py`, `test_history_fashion.py`, `test_history_edits.py`, `test_history_studio.py`, `test_history_vector.py` (vista real) y `test_history_events.py`.
  Copias virtuales de Studio = ramas del historial de su foto: `studio_actions.RecipeHistory.branch_tag` → («copy:n»,
  «Copia n»); `Tracker._branch_for` trabaja en esa rama (`store.tagged_branch`, recordada en `meta`, nace donde
  estaba la foto) y la clave del archivo es la de la foto (`#0`); solo cambia de rama al cambiar de foto o copia
  (lo elegido en la tira se respeta). Pruebas en `tests/test_history_studio.py`.
  Pruebas en `tests/test_history.py`.
  Hitos: varios por acción, cada uno con su `origin` («» = a mano; `studio-snapshot`, `client-choice`…); quitar o
  renombrar solo toca los de su origen. Las bases de antes migran al abrir (SCHEMA 2).
  Proponer alternativas al cliente (H4, `collab/proposals.py` sin Qt; sin pantalla hasta la lámina): de 2 a 6 ramas con
  nombre → una **imagen fija** de cada cabeza con su huella (`collab/proposal_render.py`: Studio revela la foto con los
  ajustes de la rama, Graphics y Vector pintan; los demás, `CannotRender`); el cliente ve «Propuesta n» o el nombre que
  pongas, nunca el de la rama ni el del archivo. Una revisión de `collab.review` (clave = rama, versión = huella).
  Por defecto elige una sola persona y las demás opinan; con varias, `chosen` solo da elegida si coinciden («Ana eligió
  la Propuesta 1 y Luis la Propuesta 3: decides tú»); lo que decides tú manda; solo cuenta lo confirmado (una elección sin verificar no elige ni hace «decides tú»).
  Quién sale, por rama (`sources` =
  {rama: [fotos]}; una lista sin rama = todas; `[]` = sin fotos; None o sin clave = no se sabe: se comprueba con
  todas y se avisa): un «no» confirmado bloquea el envío (`PrivacyBlocked`, qué
  rama y qué foto) hasta que el fotógrafo la quite (`remove_branch`, quedan ≥ 2); no saber quién sale avisa. Se
  comprueba otra vez al enviar o reenviar (`recheck`); ya enviada, avisa y ofrece quitar el acceso, sin hacerlo. Lo de Drive llega a la bandeja (D-20) y cuenta al confirmarlo. `apply_choice` solo si
  la rama sigue con la huella propuesta: aprobada + hito «Elegida por el cliente» (`CHOSEN_TAG`). Envío
  (`collab/transport/proposal_drive.py`, sobre `drive_people.py`, lo común con el portal): una carpeta por persona,
  acceso por correo «commenter», retirar primero, permisos reales comprobados, vistas protegidas; reenviar no duplica.
  Caducidad 30 días (D-124) en «Enlaces compartidos» como «Propuesta» (origen «history»): caducar o quitarla a mano =
  `proposal_drive.revoke_link` (el permiso de cada persona, comprobado; nunca el `unshare` del enlace, `PER_PERSON`);
  sin red queda «pendiente de quitar» y `enforce_expiry` lo reintenta. Caducar no retira la propuesta ni borra lo
  comentado. Pruebas en `tests/test_proposals.py`.
  Pantalla (`proposals_ui.py`, maqueta APROBADA Colab6): botón «Proponer al cliente» de la tira del historial en Studio,
  Graphics y Vector (`HistoryStrip.propose` → `Host.propose` → `open_sheet`). Preparar: ramas (las automáticas,
  «Ponerle nombre»), lo que verá el cliente con avisos de quién sale (`proposal_render.photos_in`: fotos de la rama;
  None si no se sabe), personas, caducidad y mensaje; enviar enseña antes a quién y qué sale (`confirm_text`) y
  sube en un hilo. Después de enviar: quién eligió (solo lo confirmado), confirmar lo de Drive aquí, «Marcar como
  elegida», «Hacerla principal», quitar el acceso (pendiente sin red), retirar y cambiar la caducidad.
  Pruebas en `tests/test_proposals_ui.py` (Drive simulado).
- `collab_ui.py` — **«Colaboración ▴»** (maqueta APROBADA Colab7, D-233): botón abajo a la derecha de la barra de
  `history_ui` (la barra sale en todos los módulos, Library y los espacios; «Historial ▴» solo donde hay historial:
  `Host._screen_changed` mira `shell.stack`). Número = lo nuevo de `collab.seen` (99+), punto = algo espera tu
  decisión, apagado sin `colab.db`; el resumen en un hilo cada 15 s y al cambiar de archivo (que da lo suyo por
  visto). Panel = columna a la derecha de la zona de trabajo, de arriba abajo (`Host.dock`: `shell.stack` pasa a una
  caja con el panel al lado y se acorta; nunca agranda la ventana, `Host.mode`: si el módulo no cabe al lado,
  `collab_fits` —la zona de trabajo no baja del mínimo del módulo más ancho, así que plegar paneles no da sitio—, el
  panel va con su ancho encima del lado derecho del módulo, «over»; solo con < 1100 px ocupa la zona de trabajo y
  la mascota se esconde, «full»). «Nuevo desde la última vez» y del
  archivo abierto Compartido en, Selección, Revisión y Comentarios (responder y resolver en local); abrirlo lo da
  por visto. Sin «Ver todo ›» hasta la pantalla entera. Ventana < 1100 px: botones en icono. La barra se instala
  antes que `shell.stack`: lo escucha desde el primer `on_switch` (`_watch_stack`). Pruebas en
  `tests/test_collab_ui.py`.
- `collab/` — **COLLABORATION** (sin Qt; auditoría, arquitectura y fases en `docs/PHOOTFLOW_COLLABORATION_ARCHITECTURE.md`,
  permisos en `PHOOTFLOW_PERMISSION_MODEL.md`, roadmap en `PHOOTFLOW_COLLABORATION_ROADMAP.md`; D-13…D-21). Fase C1
  hecha (núcleo local, aún sin transporte ni interfaz): `model` (vocabulario, ids opacos de 128 bits, `CollabRef` =
  activo de LIBRARY + `file_ref` y `version_id` del registro de Storage, D-15; `ref_key` estable por archivo lógico),
  `roles` (fuente única `assets/collab/roles.json`: permisos con `implies`, `expand`, `subtract` —denegar un permiso
  quita los que lo implican—, roles plantilla + los de ENTITY HUB; los del usuario en `colaboracion\roles`),
  `policy` (**puro**: `decide(ctx, acción)` → `Decision(ok, code, reason)` con ctx serializable; casos comunes en
  `tests/data/collab_policy_cases.json` para la paridad con la futura función de Cloud), `store`
  (`%APPDATA%\PhootFlow\colaboracion\colab.db`, SQLite WAL; actividad solo-añadir con disparadores), `refs` (alta
  perezosa en el registro de **solo lo compartido**; ruta actual aunque se mueva), `spaces` (espacios anclados a su
  contexto; personas; pertenecer no da nada; invitaciones con token devuelto una vez y guardado como huella; aceptar
  por correo verifica; `represents` = entidades que es la persona) y `shares` (`plan` sin tocar nada; `publish` fija
  la lista con la versión de cada archivo —una carpeta da lo que había dentro, `follow` re-resuelve—; fuera con
  motivo lo bloqueado por `privacy`, lo marcado `perms.share/portal = false` y lo que no está en LIBRARY; grants
  —a «*» solo ver/comentar/vista con marca—; `can`/`visible`; `status_many` para LIBRARY). `core.Collab.for_cfg`
  junta todo. Pruebas en `tests/test_collab.py`.
  C2 hecha (Drive, `collab/transport/`): `drive.Links` anota en `colab.db` (tabla `drive_link`) cada enlace de Drive
  que crea PhootFlow (origen events/flow, tipo delivery/gallery/review, perfil, caducidad). Caducidad (D-124):
  `EXPIRY_DAYS` entrega 90 días, galería y revisión 30; `defaults`/`set_defaults` = los de ⚙ (en `colab.db`);
  `extend` prorroga o deja sin caducidad; `expiring` (aviso `WARN_DAYS` = 7) y `status` para la interfaz; `revoke`
  quita el acceso a mano; `enforce_expiry` quita el enlace de los caducados (nada se borra; sin `colab.db` no crea
  nada) y `shell_wiring.install` lo lanza en un hilo al arrancar.
  `events.publish_session` = la subida a Drive de `Worker.upload` + el registro: la entrega final nunca lleva marca
  ni se reduce (perfil `delivery`). `flow_compat` = `flow_share` con el mismo API (flow.py lo importa como `SH`):
  galerías y revisiones de páginas nuevas con `protection.profiles.DEFAULT` (D-125; las de antes, sin la clave,
  igual que siempre hasta `set_protection`), `sync` refleja un enlace caducado. Marca (D-126,
  `protection_prefs`): perfil por defecto de galería y revisión en ⚙ (`choices`, `defaults`, `set_default`, en
  `colab.db`), «Quitar la marca» `turn_off_mark(s, "once"|"always")` → perfil `clean` (sin marca, 2048 px) y
  `restore_mark`; «Máxima» no se quita (`can_turn_off`); todo en la actividad (`protection.mark_off`…). Sin la carpeta de datos (Drive simulado) no anota nada.
  Pruebas en `tests/test_collab_transport.py`.
  C3 hecha (bandeja, `collab/inbox.py` + `collab/transport/drive_inbox.py`, sin Qt): lo que el cliente comenta en
  Drive llega como **propuesta** (D-20), una vez por comentario o respuesta; la sugerencia sale del texto
  (`flow_share.verdict`; si dice las dos cosas, ninguna). Confirmar «elegida» = solo `ratings.client` de la foto
  **original** (`original_of`: la de Entrega se casa por el nombre), más su selección; «pide cambios» = tarea con la
  versión comentada (`changed_since`); deshacer no pisa una marca cambiada después. Entregas de Events: `drive_file`
  (qué archivo de Drive es cada foto); las de solo ver («reader») no se consultan (`VIEW_ONLY_NOTE`). D-247: una
  entrega nueva se comparte para comentar («commenter»: ver, descargar y comentar; los comentarios los ve cualquiera
  con el enlace), salvo «Solo ver» en la ventana de compartir (`ShareDialog` `comments`, `CTE.set_next_role` →
  `publish_session`); al volver a subir una ya compartida conserva su permiso (`current_role`); «Originales», nunca. Flow:
  `flow_notify.check` llena la bandeja y `mark_seen(…, cfg_dir)` = leído en los dos. `collect_if_due` = el repaso
  de la pantalla (como mucho cada 10 min, nunca sin Drive). Se ve en Studio (♥), en el XMP nuevo (palabra clave
  `engine.CLIENT_KEYWORD`) y en LIBRARY (`find(client_selected=True)`). Pruebas en `tests/test_collab_inbox.py`.
  C4 hecha (`collab/review.py`): solicitudes con revisores y aprobadores, modos any/all/quorum, estados
  DRAFT…ARCHIVED; la aprobación vale para la huella SHA-256 (archivo cambiado = ronda nueva, lo decidido queda en la
  vieja); «pide cambios» gana, tu decisión a mano manda; lo de Drive sin verificar; `finalize` bloquea la versión en el
  registro y marca «Aprobado» en LIBRARY; hilos, menciones, anclas. `review_flow` (comparticiones de Flow),
  `review_modules` (Events, Brand, Signage, Tattoo: su estado sigue la revisión y no retrocede) y `review_pdf`
  (informe). Pruebas en `tests/test_collab_review.py`.
  C5 hecha (D-14): ENTITY HUB guarda sus miembros como participantes de `collab.spaces` y sus revisiones en
  `collab.review` (`Hub.config` da la forma de siempre; lo de antes se migra una vez); `collab/transport/portal.py`
  publica el portal en Drive como una carpeta por rol con vistas protegidas (`LIMITS` = lo que Drive no permite).
  Pruebas en `tests/test_entity_hub_collab.py`. Sin pantallas todavía (las aprueba David).
- `protection/` — **CONTENT PROTECTION** (sin Qt; fase P1 de `docs/PHOOTFLOW_COLLABORATION_ROADMAP.md`, D-07: la marca
  va **quemada** en una copia reducida; capturas de pantalla no se pueden impedir). `profiles` (perfiles como datos en
  `assets/protection/perfiles.json`: basic, medium —`DEFAULT`—, high, maximum y delivery sin marca; `max_px`, calidad,
  marcas `corner`/`center`/`tiled` con texto con plantilla `{studio}`/`{guest}`/`{code}`/`{project}`/`{date}`, logo,
  opacidad, tamaño, ángulo, y qué se puede descargar; los del usuario en `proteccion\perfiles\*.json` mandan por id;
  `{guest}` —una vista por invitado— solo en maximum, ES-16: los demás, una vista por versión y perfil para todos),
  `watermark` (`fill` quita separadores de lo que falta; `apply` devuelve otra imagen, nunca pinta en la de entrada) y
  `renditions` (`render(src, perfil, caché, version_id, fields)`: lee JPEG/PNG/TIFF 8-16 bits/WebP/BMP —los RAW y
  documentos los convierte antes su módulo—, orientación EXIF, transparencia sobre blanco, reduce sin ampliar, marca,
  JPEG **sin metadatos** en la caché `proteccion\vistas` con nombre = huella de versión + perfil + datos; `prune` borra
  lo menos usado). El original no se toca. Aún sin uso en los entornos (C2). Pruebas en `tests/test_protection.py`.
- `library/` — **PHOOTFLOW LIBRARY** (sin Qt; diseño y auditoría en `docs/library_arquitectura.md`): catálogo
  universal de activos, entidades y relaciones. Fase 1 hecha (motor): `schema` (tipos de activo con subtipos
  «padre.hijo» y metadatos por tipo, tipos de entidad con las secciones de su ficha y predicados con sujeto/objeto y
  `contains`, todo **como datos** en `assets/library/`; los del usuario en `biblioteca\{tipos_activo,tipos_entidad,
  relaciones}\*.json` mandan por id), `catalog` (`%APPDATA%\PhootFlow\biblioteca\catalogo.db`: activos **por
  referencia** con el mismo id que `flow_assets.asset_id`/`storage.registry.legacy_asset_id`, procedencia, permisos,
  estado, etiquetas y rastro `trail`; entidades propias `lib:<id>` solo donde no había casa —cliente, empresa,
  persona, campaña, proveedor—; relaciones suggested/confirmed/rejected: nada inferido se confirma solo, lo rechazado
  no vuelve; `closure`/`assets_of` bajan por `contains` y por la carpeta `data["folder"]`; `find` combina relaciones,
  tipos, texto, módulo, estado y fechas; `entity_view`, `asset_card` con las entidades como facetas; `privacy` por
  `depicts` confirmado y consentimiento, sin caras) y `adapters` (marcas de brand_core, clubes de SPORTS con sus
  fotos **confirmadas**, productos de PRODUCT: se leen, no se copian ni se editan aquí, `editable_in`). Nunca toca
  archivos ni `flow_assets.py`/`storage/registry.py`. Pantalla `library_ui.LibraryScreen(cfg_dir, shell)` (propuesta
  C aprobada, «Pantalla en el Shell»: la pone el Shell en su zona de trabajo; `titleChanged` = «Library · <entidad>»;
  sin ese enganche, `open_library(shell)` la abre en una ventana): izquierda 248 px (Entidades / Explorar / Por decidir
  en `segBar`, árbol por grupos con las áreas de entidades de la elegida y su número, aviso de lo pendiente), centro
  con la cabecera de la entidad (su color y logo, «Abrir en <espacio>», «Compartir portal»), chips de proyectos y de
  áreas con algo (las vacías en «Más áreas») y el tablero del proyecto (`ProjectBoard`: tarjetas `StepCard` de
  252×262, 3 por fila, con sus archivos, resumen, último comentario y «Abrir en <módulo>»; clic derecho = estado;
  «Y después»), o el área con la ficha de ENTITY HUB (`EntityView(chrome=False)`); derecha 286 px (`AssetPanel`:
  archivo elegido, entidades en chips, quién lo ve, revisión como «Tú» = `entity_hub.hub.OWNER`, y «Detalles»).
  «Añadir» (carpeta, archivos, Flow, espacios, duplicados) está en Explorar. Pruebas en `tests/test_library.py` y
  `tests/test_library_ui.py`.
  Los 7 módulos (`library/modules.py`, sin Qt, solo lectura; van antes que los de workspaces en `default_adapters`):
  Events = sesión `session:<huella>` con sus fotos del análisis (lo de la revisión en `meta["events"]`, fecha de
  captura) y las de Entrega derivadas de su original; sesiones de `biblioteca\sesiones_events.json` (`add_session`,
  `add_sessions_under` al añadir una carpeta) y carpetas de fotos indexadas con trabajo de Events. Studio y Edits =
  `meta["studio"]`/`meta["edits"]` en la foto (valoración de `ratings`; capas de imagen «se usa en» la foto).
  Graphics (`diseños\*.json`), Vector (`*.pfvector`), Flow (`flow\documentos`, también solo autoguardado) y Fashion
  (`*.pffashion`) = un archivo de su módulo; lo que colocan «se usa en» él; su marca. Nunca crea carpetas de los
  módulos. Caché por firma de cada fuente en `biblioteca\modulos_cache.json` (2000 fotos: 2,3 s la primera vez,
  0,04 s después). `flow_assets` (biblioteca.json) y `storage/registry` conviven: mismo id de archivo, LIBRARY los
  lee y no escribe. Pruebas en `tests/test_library_modules.py`.
  Enlace (`library/link.py`, sin Qt; contrato en §8 de `docs/library_arquitectura.md`): los módulos no escriben en
  LIBRARY. `open_target(cat, id)` = dónde se abre (foto → Studio, o Edits si tiene capas; diseño → Graphics; …;
  lo exportado, con Windows), `entity_target` (sesión → `Shell.open_session_file`), `drag_payload`/`read_payload`:
  la rejilla arrastra rutas + `application/x-phootflow-library` (JSON con id, ref, ruta, tipo). Fashion solo se abre
  allí si el Shell tiene `opens_fashion`. Pruebas en `tests/test_library_link.py`.
  `open_choices` = el menú «Abrir en ▾» del archivo elegido (lo de siempre primero, Studio/Edits para fotos, «En su
  sesión de Events», con Windows; `LibraryScreen.open_choice`).
  Lo exportado fuera de esas carpetas: `library.exports.record_export(ruta, derived_from, module)` (D3; cola con su
  hilo y su conexión, nunca bloquea ni lanza, `derived_from` confirmada; §8.5). Pruebas en `tests/test_library_exports.py`.
  Arrastrar y soltar entre módulos (`library_drag.py`, Qt; §4.2 de `docs/hoja_de_ruta/enlace_modulos.md`):
  `enable_drag(lista, rutas_de, módulo)` = la rejilla de Events y la tira de Studio arrastran rutas + `LK.MIME` con
  `LK.path_payload` (la ficha sin catálogo: id de LIBRARY por la ruta, tipo por la extensión); `accept_drops(studio)`
  = Studio abre lo soltado (de LIBRARY, otro módulo o el Explorador): de su carpeta la elige o la añade a la tira, de
  otra abre esa carpeta, una carpeta la abre; nunca copia ni mueve. Pruebas en `tests/test_library_drag.py`.
  «Dónde se usa» (R3, §8.9): `FashionAdapter.used` = el original de cada capa (diseño de Graphics, imagen, SVG) o la
  copia de `fashion/recursos` si se perdió; la copia `derived_from` el original. `Catalog.usage(ref)` → `used_in` y
  `uses` (también en `asset_card`), en el panel «DÓNDE SE USA» / «LO QUE USA» (clic = abrir en su módulo).
  Pruebas en `tests/test_library_usage.py`.
  Sugerencias por carpeta, fecha y escena (`library/suggest.py`, sin Qt, §8.10): lo confirmado a mano (`belongs_to`)
  en una carpeta o un día de captura propone a los demás de esa carpeta o día (mayoría, ≥ `MIN_SUPPORT`); la escena de
  la IA de Events (`meta["scene"]`, la escribe el adaptador) solo suma. Fuentes folder/date/scene, ≤ `MAX_SCORE`, con
  motivo; nunca sensibles ni la sesión; nada se confirma solo y lo rechazado no vuelve. «Proponer por carpeta y fecha»
  en Por decidir y `library.suggest` en Ctrl+K. Pruebas en `tests/test_library_suggest.py`.
  Sesiones de Events (`library.sessions` + `library_ui.SessionSheet`, §8.6): lo editado de Entrega delante (B/N y
  originales en chips, descartadas nunca), «Originales archivados (N, tamaño)» del índice de Originales.zip y «Recuperar
  originales» (`engine.restore_originals` en un hilo). Pruebas en `tests/test_library_sessions.py`.
  Ctrl+K y Academy (§8.7): acciones `library.*` del Shell en `actions/library.py`, enlazadas por
  `library_actions.attach(shell)` (la llama la pantalla; el Shell debería llamarla al instalarse); guía
  `library-todo-junto`. Pruebas en `tests/test_library_actions.py`.
  Rendimiento (§8.8, `python tools/bench_library.py`): 10 000 fotos, lectura 25 → ≈6–9 s en el hilo y abrir la
  sesión 12 → ≈0,9 s (escritura por lotes `BATCH`, `Catalog.briefs`, miniaturas de lo visible, `THUMB_CACHE`).
  Puesta al día en un hilo (`library_ui.RefreshThread`): la pantalla abre su catálogo con `defer_adapters` (sin
  leer los módulos) y lo pone al día al crearse, con «Volver a leer» y al volver a la pantalla tras `REFRESH_EVERY`
  s; `Catalog.refresh` lee y luego sustituye, así que mientras lee responde con lo de antes (`sync_refresh` en pruebas).
  Buscar por contenido (`library/content.py`, sin Qt, §8.11): tras ponerse al día, `library_ui.ContentThread` lee en un
  hilo el EXIF (`engine.read_meta`: cámara, objetivo, fecha, tamaño, exposición) y lo que sale en fotos e imágenes con
  CLIP local (el modelo de `scene_ai`, solo si ya está descargado: nunca descarga; 38 etiquetas `LABELS` con
  sinónimos contra `assets/library/contenido_embeddings.*`, de `tools/crear_embeddings_contenido.py`) → `meta`
  (`content`, `content_scores`, `content_sig` = tamaño y fecha del archivo + versión + con o sin IA); `search_words`
  entra en el texto de búsqueda (`Catalog._search_text(…, meta)`), `update_asset(touch=False)` no cambia la fecha.
  Nada sale del equipo. Pruebas en `tests/test_library_content.py`.
- `entity_hub/` — **ENTITY HUB** (sin Qt; `docs/entity_hub_arquitectura.md`): gestión creativa de una entidad sobre
  LIBRARY, sin entidades ni activos propios. Solo guarda su configuración por entidad
  (`entity_hub\entidades\<huella>.json`: plantilla, áreas, miembros, portal, revisiones, registro). Áreas = consultas
  a LIBRARY por plantilla (`assets/entity_hub/plantillas.json`: General, Club deportivo, Empresa, Restaurante, Marca
  de moda, Artista; las del usuario mandan): un activo sale en todas las que encajan. Proyectos/campañas = entidades
  de LIBRARY con pasos (`project_templates`). Roles con el vocabulario de permisos de COLLABORATION
  (`assets/entity_hub/roles.json`); pertenecer no da nada (alcance explícito por áreas, proyectos o entidades); lo
  privado solo lo ve quien gestiona o quien sale. Comentar y decidir con permiso (aprobar = «aprobado» en LIBRARY;
  vuelve a pendiente si el archivo cambia). `portal_plan` = Share de COLLABORATION (lista explícita + grants,
  apariencia de BRAND STUDIO); publicarlo es de COLLABORATION, aún sin hacer. Pruebas en `tests/test_entity_hub.py`.
- `references/` — **REFERENCIAS DE APOYO** (sin Qt; decisiones R-1…R-6 de David, maquetas en la página «Referencias»
  del lienzo). Pieza 1 hecha (motor): `model.Board` = tablero de un proyecto en `<proyecto>/.phootflow/referencias/
  referencias.json` (sin carpeta propia, `%APPDATA%\PhootFlow\referencias\`, «Mis referencias»): fichas imagen/nota/
  color; lo pegado (`add_bytes`) o descargado (`add_url`) se **copia** ahí con nombre = huella; lo que ya está en el
  disco se **enlaza** (`add_file`, nunca se copia, mueve ni borra; `status` ok/missing/modified); mismo contenido =
  misma ficha. Origen `source` {url, site, author}, marca `ref_only` «Solo referencia» (sí por defecto; solo
  `mark_own` la quita, y queda en `log`), etiquetas, notas, color de etiqueta `LABELS`, paleta, `content` (CLIP de
  `library.content`, `tag`), sitio en el Tablero `pos` y `view` list (por defecto)/board. `place(id, CALCO|OWN|NONE)` =
  «Ponerla como calco» / «Es mía: usarla» / «No ponerla». `remove` aparta lo copiado a `.quitadas`. Índice de
  tableros `referencias\tableros.json`: `search_all` («De otros proyectos…»: texto, etiqueta, color, proyecto),
  `adopt` (enlazada), `split_shareable`/`is_ref_only`/`omitted_text` para exportar y compartir. `fetch.download`: solo
  http(s) también al redirigir, `MAX_BYTES`, solo imágenes por la cabecera (`kind_of`), nada se ejecuta. `palette`
  (k-medias en Lab, sin casi iguales) y `similar` («Parecidas»: paleta + etiquetas). LIBRARY: tipo de activo
  «reference», entidad «references» y relación «reference_of» en `assets/library/`; `library_adapter.
  ReferencesAdapter` (en `library.adapters.default_adapters`): `refs:mine` «Mis referencias» tiene cada tablero y
  cada imagen es referencia de su tablero. Pruebas en `tests/test_references.py` (servidor local, sin red).
  Pieza 2 hecha (panel, `references_ui.py`): `ReferencesPanel(cfg, proyecto, module=)` = cabecera «Referencias ·
  N», buscar, «Añadir» (Archivo… Ctrl+Mayús+R, Pegar Ctrl+V, arrastrar archivos/imágenes/URL, Desde una URL… en un
  hilo, De otros proyectos…, Nota, Color), Lista ↔ Tablero (`BoardView`: libre, arrastrar = `pos`, Ctrl+rueda, doble
  clic = flotante), ficha (cuentagotas en la imagen `PickImage` y en la paleta → `colorPicked` y portapapeles,
  «Solo referencia» que pide confirmar al quitarla, origen, nota, etiquetas propias y de la IA, color de etiqueta,
  Parecidas, Flotante, Calco → `calcoRequested(ruta, id)`, Quitar) y estado vacío que dice qué hacer; `set_project`,
  `tag_later` (CLIP local en un hilo si el modelo ya está). `FloatWindow`: siempre encima, opacidad, ‹ ›, Alt =
  `WindowTransparentForInput`. `FromOthersDialog` (etiquetas, color, proyecto, buscar; lo elegido se enlaza),
  `ask_place` (`PlaceDialog`: calco / es mía / no) y `share_notice`. Diálogos por `_info`/`_confirm`/`_ask_text`/
  `_choose_files`/`_place_dialog`. Se engancha en cada distribución con `fold_panel.Fold(módulo, "refs", panel,
  "Referencias", side="right")` (la sesión de diseño). Pruebas en `tests/test_references_ui.py`.
  Pieza 3 hecha (calco y reglas, `references_calco.py`): el calco = la referencia semitransparente **debajo** del
  dibujo, fuera del documento: en Vector `doc["view"]["calco"]` (`VectorView.set_calco`/`fit_calco`/`remove_calco`,
  la pinta `VectorCanvas.paintEvent` antes de `paint_document`), en Graphics aparte en `<diseños>/calcos.json` por id
  (`GraphicsView.set_calco`…, `Canvas.drawBackground` en la página activa); ni historial, ni capas, ni PNG/SVG/PDF.
  `CalcoRow` = fila ámbar con candado al final de Capas (opacidad, «Ajustar a la página», «Quitar calco»). Soltar o
  colocar una referencia «Solo referencia» en Vector (`_files_dropped`) o Graphics (`place_photo`) pregunta con
  `guard_drop` → `ask_place` (calco / es mía / no). Compartir la omite: `collab.shares` (`is_reference`, también
  elegida a mano; nota «N referencias no se compartirán»), galerías de Flow (`flow_share.gallery_items(recs, cfg)`,
  `omitted` + `share_notice`) y el paquete de marca (`_write_assets`, con aviso). Pruebas en
  `tests/test_references_calco.py`.
  Pieza 4 hecha: acciones `references.*` del Shell (`actions/references.py`: ver el panel, añadir archivo, pegar,
  URL, otros proyectos, nota, color, lista/tablero, flotante, calco, parecidas) enlazadas por `references_actions`
  (el primer `ReferencesPanel` llama a `track`; `current()` = el panel de la vista a la vista, lo despliega con su
  `refs_fold`): Ctrl+K y recetas de Academy. Moodboard de PORTRAIT en el motor (`portrait/moodboard.py`): `sync`
  enlaza en el tablero del proyecto (`<proyecto>/.phootflow/referencias`, con su nombre) las imágenes de
  `doc["references"]`, con su nota; `doc["references"]` no cambia (lo que no es imagen o falta se queda solo ahí).
  La vista sincroniza al abrir y al añadir, y «Tablero…» abre el moodboard en el Tablero. Pruebas en
  `tests/test_references_actions.py`.
- `sketch2d/` — **motor de croquis exacto** común de la capa técnica de VECTOR y del boceto de FORMS (sin Qt ni
  dependencias; D-191, D-197, §6.10 de `docs/PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md`). VECTOR sigue pintando Bézier:
  la entidad exacta es el dato. `tol` = unidades (las de `render3d.model_import.UNITS`) y tolerancias con nombre
  (`LINEAR` 1e-6 mm, `ANGULAR`, `SOLVE`, `PX_PER_MM`), en un solo sitio. `model`: documento «phootflow-sketch» 1 en mm
  y doble precisión; entidades `point`, `line` {a, b}, `circle` {c, r}, `arc` {c, s, e, ccw}, `ellipse` {c, major,
  ratio, t0, t1}, `bspline` {degree, poles, knots, weights} (racional si tiene pesos), con `construction` y `layer`;
  línea, círculo, arco y elipse se apoyan en puntos por id (compartidos, como FreeCAD); ids que nunca se reutilizan
  (`next`); restricciones (`CONSTRAINT_TYPES`) y cotas (`DIM_TYPES`, `measure`) **como datos, sin resolver** (`value`
  número o {expr}, `driving`); una entidad partida guardará `from`; `problems`, `clean` (conserva claves desconocidas)
  y JSON sin perder bits; el arco está sobredeterminado: **mandan el centro y el inicio**, el fin da el
  ángulo; `move_point` e `issues` dicen el que no cuadra (`arc_radius`), que los contornos no cierran. **Quien importa, extruye o exporta
  llama antes a `model.problems`** (escrito en `sketch2d/__init__.py`; `dxf.write` lo copia en su informe). `geom.curve(sk, ent)` = curva exacta: `point`/`tangent`/`length`/`bbox`/`nearest`
  (forma cerrada en línea, círculo y arco; elipse y B-spline con Gauss–Legendre adaptativo y Newton).
  `intersect.intersect(c1, c2, bounded)` → `Hit(t1, t2, p)`: línea, arco y círculo en forma cerrada; con elipse o
  B-spline, tramos + Newton a `SOLVE`; `bounded=False` = recta infinita y círculo entero (alargar, prolongar);
  `self_intersect`, `roots`. `snap.snap(sk, p, radio, ref)` (radio en mm, lo convierte quien llama): extremo,
  intersección, punto medio (por longitud), centro, cuadrante, tangente y perpendicular desde `ref`, prolongación y
  más cercano; un punto concreto gana a prolongación y más cercano. `edit` (funciones puras → croquis nuevo +
  informe changed/added/removed/dropped; `EditError`): `trim` (el tramo entre los cruces que rodean el clic; sin
  cruces se borra la curva abierta; círculo y elipse entera necesitan dos), `extend` (línea o arco hasta la primera
  curva), `fillet` (arco tangente entre líneas, arcos y círculos, recorta o alarga cada uno al lado del clic y
  comparte los puntos) y `split` (B-spline exacta por inserción de nudos, `bspline_piece`). El primer trozo conserva
  el id; los demás guardan `from`; un punto compartido no se arrastra; puntos que quedan sin uso y restricciones o
  cotas de lo borrado se quitan. `profile.profiles(sk)` → lazos (aristas en orden con su sentido, área con signo
  exacta por Green —forma cerrada en líneas, arcos y elipses, Gauss por tramo en la B-spline—, profundidad),
  regiones para extruir (contorno de profundidad par + sus agujeros; `Loop.oriented`, `region_area`) e incidencias
  con su punto (`open`, `branch`, `cross`): una cadena con incidencias no da lazo; lo de construcción no cuenta.
  `vector_bridge` (no cambia nada de VECTOR): `to_vector(sk, origin, parent_matrix)` = grupo «Capa técnica» con
  nodos de siempre (línea, elipse, trazado con Bézier de Hermite: exacta en B-splines cúbicas) y la entidad exacta en
  `node["sketch"]` en px locales (+ `sig` del dibujo); restricciones, cotas y puntos sueltos en
  `group["sketch_meta"]`. `from_vector(grupo, parent_matrix)` aplica la matriz del mundo exacta a la entidad (un
  círculo en un grupo escalado distinto en x e y vuelve como elipse exacta, `_conic` por SVD; un espejo invierte los
  arcos); si cambia lo que se ve (nodos movidos, Buscatrazos, simplificar, otro tipo de nodo) manda el dibujo y la entidad
  exacta queda propuesta con su error (`stale`, `accept_stale`); lo dibujado a mano → líneas, arcos de
  esquinas, círculo o elipse, y B-spline cúbica exacta de cada tramo curvo; lo que parece un círculo solo se propone
  (`suggestions` con el error). mm ↔ px con 96/25,4 y la y invertida. Ida y vuelta medida: 3e-14 mm; girado 37°,
  ×2,5 y a 100 m, 5e-11 mm. `dxf` (sin librerías; `ezdxf` se decidirá con FORMS): `read`/`parse` = DXF ASCII R12 en
  adelante (LINE, CIRCLE, ARC, ELLIPSE, SPLINE con polos, LWPOLYLINE/POLYLINE con bulge = arcos exactos, POINT,
  INSERT de bloques con escala y giro, DIMENSION como cota-dato con sus puntos; capas; extrusión −z; manda `$INSUNITS` (los 24 códigos exactos, `DXF_UNITS`): si falta, es 0 o
  no se conoce, sin `units=` devuelve `(None, informe)` con `needs_units` y `hint` (ancho y alto en mm si fueran mm,
  cm, m, in o ft): se pregunta, nunca se supone; un bloque que se inserta a sí mismo o en círculo (por la cadena de
  nombres), `MAX_DEPTH`, `MAX_INSERTS`, `MAX_ENTITIES` (300 000, medido) y `MAX_BYTES` paran con un `DxfError` claro
  (solo `partial=True` trae una parte, `truncated`); `progress(hecho, total)` con cancelar (`DxfCancelled`). Nada
  cuadrático al importar (rejillas de extremos, barrido por cajas en los cruces de `profiles`): 10 000 líneas ≈ 1 s
  en leer y 0,5 s en contornos; `profile.FAST = False` = la referencia todo con todo de las pruebas; números no
  válidos (nan, inf, texto) se cuentan y nunca entran; lo demás contado en `skipped`; el binario se rechaza). `write` = la **única**
  función que escribe: R12 en mm, línea/círculo/arco/punto exactos (todos los dígitos), capas; elipses y B-splines
  como POLYLINE a menos de `chord_mm` (0,01) con aviso; construcción solo con `include_construction`
  (`PF_CONSTRUCCION`); cotas contadas, no escritas. Pruebas en `tests/test_sketch2d_*.py`.
- `.github/workflows/build.yml` — en etiquetas `v*`: pruebas, PyInstaller, selftest del .exe, zip de código,
  sumas y release.

## Reglas que no se rompen

- Nunca borrar originales: los descartes se **mueven** a `Descartadas/`; el ZIP no toca los RAW. Única excepción,
  opcional y desactivada por defecto («Quitar los RAW tras el ZIP», `trash_originals`): los conservados sin error
  que el ZIP guarda idénticos (tamaño + CRC, `trash_archived_originals`) van a la **Papelera**, nunca borrado directo.
  La otra, también opcional y con confirmación cada vez: «Borrar las descartadas» (`delete_discards`) borra para
  siempre los originales descartados y lo que haya en `Descartadas/` (nunca los de una foto conservada).
- Nada se mueve en el análisis. Los XMP nunca pisan uno existente.
- No subir fotos reales al repositorio (es público). Las pruebas usan imágenes sintéticas.
- No guardar credenciales en el repo (la clave secreta de Supabase va en `%APPDATA%\PhootFlow\admin.env`).
  No borrar la tabla `ajustes` de Supabase: guarda la clave de firma de las licencias.
- Los detectores de OpenCV se crean en el hilo principal (`prepare_detectors`) y se reparten por hilo:
  un `CascadeClassifier` creado en un hilo secundario tumba el proceso al salir (Windows).
  No usar `os._exit` con la ventana Qt viva: también da access violation; salir con `sys.exit`.

## Estado (v0.4.0, en curso)

Events: edición uniforme por sesión, LUT por tipo, IA de tipo de evento (15/15 sesiones reales) y ojos cerrados.
Studio: revelado alineado con LightCraft (proceso V8; MIT o Apache-2.0, github.com/storytold/lightcraft,
crates/pipeline + craft-libs/crates/develop). Sin probar: sesión de 2000 fotos, Drive con cuenta real.
  Puerta común de los 7 entornos y los workspaces (H4): `workspaces/gate.py` (sin Qt: `env_access`, `target_access`,
  `first_allowed`, `next_allowed`, `workspace_for_file`); `Shell.switch` devuelve bool y los saltos solo siguen si
  entró; botones en gris con candado (`apply_rights`), arranque en el primer entorno permitido, `refresh_rights`
  cada 10 min y `.pftattoo` por argumento (`open_workspace_file`). Pruebas en `tests/test_workspaces.py`.
  Kit común de vista de los workspaces (`workspaces/view_kit.py`, docs/estilo_comun.md §2; sin QSS propio, nombres
  `wsHeader`/`wsNav`/`wsCard`/`wsBand`/`wsTitle`/`warn`/`empty` en `theme.QSS`): `WorkspaceFrame(ws)` (cabecera con
  `shell_spaces.badge`/`nice_name`, navegación con «Panel» primero —`add_page`, `add_locked`, `add_planned` = las
  secciones `planned` del catálogo con candado y «Próximamente», `unlock`, `add_hidden`, `set_enabled`, `go`—),
  `Page` (h1 + muted, tarjetas `card`/`row`, una sola `primary`), `note(texto, warn|empty|muted|faint)` y
  `BorrowBand` (banda con «Volver» y franja del color del espacio sobre la vista prestada). Primer uso: Tattoo
  (`TattooView.frame`, `DesignerPage` es una `BorrowBand`). Pruebas en `tests/test_view_kit.py`.
