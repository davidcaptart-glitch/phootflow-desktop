# PHOOTFLOW · Escanear: rostro, objeto y tatuaje / cuerpo

**Estado: propuesto.** Auditoría y diseño del 22/12/2026 para PROMPT 22 (Body, Face, Scan) y PROMPT 22B (escáner móvil).
No hay nada programado, instalado ni descargado. Donde 22 y 22B no coinciden, manda 22B: tres modos y nada más.

Cómo leerlo: el **resumen** basta para decidir. Los diez entregables pedidos son los apartados **1 a 10**, en el orden
pedido. «Cómo encaja en PHOOTFLOW» es el apartado **11** y las decisiones, el **15**.

## Resumen para David

- **Se puede hacer, en tu PC y sin servidor nuestro.** El móvil hace las fotos, el PC construye el 3D y el resultado
  entra en LIBRARY como un modelo más.
- **Hoy no existe nada de reconstrucción.** Sí existen casi todas las piezas de alrededor: visor 3D, importar GLB y OBJ,
  medir, cola de trabajos, LIBRARY, detección de cara y la app móvil con sus carpetas de iPhone y Android.
- **La dificultad es tu tarjeta gráfica.** Los programas más cómodos piden NVIDIA y la tuya es AMD. Hay un camino con
  licencias libres que solo usa el procesador; será más lento y **no lo hemos medido**.
- **De los siete repositorios, ninguno se debe integrar entero.** Dos sirven para reutilizar partes (Forma y
  OpenLIFU) y uno como ejemplo pequeño (ScanDot). Los otros cuatro quedan fuera por licencia.
- **No hace falta un módulo nuevo.** «Escanear» sería una entrada de LIBRARY, con accesos en SCULPT, PRODUCT y TATTOO.
- **La app móvil ya empezada sirve.** No conviene rehacerla en React Native o Flutter: se le añade la cámara nativa.
- **Orden recomendado:** objeto, antebrazo y rostro. El objeto no tiene datos personales y enseña si el motor vale.
- **No habrá que hacer las fotos a mano** (propuesta, 23/12/2026). La app las hará sola mientras das la vuelta, y también se podrá cargar
  un vídeo. Ver 4.5.
- **Vale cualquier móvil** (requisito de David, 23/12/2026). El camino base son fotos o vídeo normales; LiDAR y otros sensores solo mejoran.
- **Primera prueba, sin app nueva:** entre 40 y 80 fotos de un objeto con textura y una regla al lado. Requiere tu
  permiso para bajar un programa (apartado 13).

### Lo que no se puede prometer

- **Una malla escaneada no es una pieza de CAD.** Sirve de referencia en FORMS; no trae operaciones ni cotas.
- **Lo que no sale en las fotos no existe.** Se marca como hueco; no se inventa en silencio.
- **Sin una medida conocida no hay tamaño real.** Con fotos normales, el modelo sale con una escala cualquiera.
- **Brillos, cristal, metal pulido, pelo y superficies lisas de un solo color** salen mal con fotos.
- **Una persona se mueve.** El antebrazo y la cara nunca tendrán la precisión de un objeto rígido.

---

## 0. Punto de partida

### 0.1 Lo que ya existe y se reutiliza

| Pieza | Dónde | Para qué sirve aquí |
|---|---|---|
| Leer GLB y OBJ, unidades y tamaño | `render3d/model_import.py` (`read`:215, `suggest_units`:228, `size_mm`:244, `add_model`:307) | Abrir el resultado |
| Escribir y leer GLB con texturas | `render3d/scene_glb.py` (`glb_bytes`:91, `export`:193, `load`:349) | Formato principal |
| Punto exacto sobre una malla | `render3d/pick.py` (`ray_hit`:11, `pick`:33) | Marcar una medida; colocar un tatuaje |
| UV por proyección simple | `render3d/uv.py` (`box`:32, `cylinder`:82) | Ayuda parcial: no despliega una malla escaneada |
| Cola con progreso y cancelar | `render3d/queue.py`:122, `ai_core/jobs.py`:101 | Trabajos largos |
| Motor pesado en otro proceso | `forms/engine.py` | Modelo a copiar: matarlo no cierra PhootFlow |
| Malla como referencia en FORMS | `forms/importer.py` (`bring`:95) | Llevar un escaneo a FORMS |
| Coser y reparar caras de CAD | `forms/occt_import.py` (`_sew`:115, `_mend`:171) | Solo STEP/IGES; **no** arregla escaneos |
| Cara: segmentar, puntos, ejes | `masks.py` (`segment`:162, `face_points`:199, `face_axes`:248), `eyes.py` | Guiar la toma y alinear el rostro |
| Alinear y juntar enfoques | `stack.py` (`align`:148, `focus_stack`:360) | Objetos pequeños |
| Nitidez y fotos repetidas | `engine.py` (análisis de Events) | Rechazar tomas movidas |
| Capas de arte sobre una pieza | `fashion_design.py` (`layer_matrix`:457) | Idea y ajustes. Trabaja en patrón plano, no sobre una malla cualquiera |
| Tipo «modelo 3D» en LIBRARY | `assets/library/tipos_activo.json`:80 | Guardar el resultado sin otra biblioteca |
| App móvil Lite y Pro | `../PhootFlow-Mobile` (Capacitor 8, carpetas `android/` e `ios/`) | Base de la captura |
| Intercambio móvil ↔ PC | `fashion_mobile.py` (`.pfgarment`) | Precedente de paquete propio |

### 0.2 Lo que falta de verdad

1. Reconstrucción: situar cámaras, profundidad, superficie y textura. No hay una línea de código.
2. Reducir una malla y desplegar sus UV automáticamente.
3. Pintar o proyectar sobre una malla cualquiera.
4. Separar la tinta de la piel. Ningún modelo revisado viene preparado para ello.
5. Captura guiada en el móvil y paso de las fotos al PC.
6. Guardado privado para cuerpos y rostros. TATTOO lo tiene **diseñado** (`docs/tattoo_studio_arquitectura.md`:271),
   no hecho.
7. Seguir un trabajo tras cerrar PhootFlow (previsto en §6.6 del documento 3D, sin hacer).

### 0.3 Choques con lo ya decidido

| Choque | Decisión que manda | Propuesta |
|---|---|---|
| El prompt pide procesar en la nube | Regla 0, D-238, D-239 | Procesar en el PC. La nube solo aparece como comparación de coste (apartado 8) |
| Guardar rostros y cuerpos | Caras apagadas por defecto, D-218…D-221 | Apagado, permiso expreso y **revisión legal antes de usarlo con clientes** |
| Menores | D-245 | Rostro y cuerpo, solo adultos. Los cuerpos infantiles de FASHION no salen de un escaneo |
| Entrenar con capturas | Restricción del propio prompt | No se entrena con ellas. La prueba de tinta usaría imágenes con permiso escrito |
| FBX, Alembic y animación facial | D-190, D-206 | Fuera de la v1. Esqueleto y animación, con Personajes |
| Cuerpo humano propio | D-207, D-208 | El cuerpo común es MakeHuman. El escaneo no crea otro |
| «IA que completa lo que falta» | D-239 | Es SCULPT, aparte y marcada como IA. Nunca se mezcla con un escaneo sin decirlo |
| De malla a sólido | D-196, D-242 | Referencia y, más adelante, planos y cilindros reconocidos. Copiar piezas ajenas no se anuncia |
| «MAYA / SCULPT» | D-180 | Se llama SCULPT |

---

## 1. Comparativa técnica de repositorios

Leídos en su página el 22/12/2026. No se ha ejecutado ninguno: la calidad se juzga por su documentación y estructura.

### 1.1 Los siete de la lista

| Repositorio | Qué hace de verdad | Requisitos | Último cambio · ★ | Veredicto |
|---|---|---|---|---|
| [truedepth-3d-scanner](https://github.com/emlavankhoahienma-hue/truedepth-3d-scanner) | Malla de cara de ARKit en varias direcciones; OBJ y USDZ | iPhone con Face ID, iOS 18 | 08/2026 · 0 | **Fuera**: sin archivo de licencia. No describe textura fotográfica |
| [STFR](https://github.com/yxuhan/STFR) | Vídeo de móvil → cara con malla ordenada y textura UV | Linux y NVIDIA; ≈ 21 min en una RTX 3090 según sus autores | 11/2026 · 15 | **Fuera**: GPL-3.0 y piezas no comerciales. Es la mejor referencia del proceso |
| [Forma](https://github.com/RobiiAragon/Forma) | Objetos con Object Capture, espacios con LiDAR y envío a un Mac por red local | iOS 18; Mac para lo pesado | 11/2026 · 3 | **Reutilizar partes**: captura y envío local |
| [Strata-3D](https://github.com/damzenquis/Strata-3D) | Android: disparo automático, ángulos que faltan y modelo con textura en el móvil | Android 8, ARM de 64 bits | 12/2026 · 5 | **Fuera el código** (AGPL). Demuestra que es posible sin NVIDIA |
| [InfiniTAM_ios](https://github.com/neycyanshi/InfiniTAM_ios) | Fusión de profundidad TrueDepth; malla STL | iOS 11 | 06/2022 · 78 | **Fuera**: solo uso no comercial, y parado |
| [OpenLIFU-3DScanner](https://github.com/OpenwaterHealth/OpenLIFU-3DScanner) | Android: toma guiada, QR, subida y espera | Android 7; reconstruye en un servicio aparte | 12/2026 · 7 | **Reutilizar partes**: toma guiada y QR. Quitar Firebase |
| [ScanDot](https://github.com/faizwashere/ScanDot) | Nube de puntos con ARCore; COLMAP en el PC | Android con ARCore Depth | 11/2026 · 479 | **Ejemplo**: se declara prototipo, sin malla con textura |

### 1.2 Motores de reconstrucción

| Motor | Qué aporta | ¿En el PC de David (Windows, AMD RX 6800)? |
|---|---|---|
| [COLMAP](https://github.com/colmap/colmap) 4.2.1 | Sitúa las cámaras; profundidad y textura | Cámaras: **sí**, versión Windows sin CUDA. Profundidad densa: su [guía](https://github.com/colmap/colmap/blob/main/doc/faq.rst) la excluye sin CUDA. Desde la 4.2.0 admite AMD con HIP al compilar, sin comprobar en Windows |
| [MVE](https://github.com/simonfuhrmann/mve) | Profundidad y superficie con el procesador | **Candidato**. Avisa de que compila en Windows «a veces»; está en mantenimiento |
| [mvs-texturing](https://github.com/nmoehrle/mvs-texturing) | Textura desde las fotos | **Candidato**. Sin versión compilada publicada |
| [OpenMVS](https://github.com/cdcseacave/openMVS) | Profundidad, malla y textura completas | Técnicamente el más completo sin NVIDIA; AGPL |
| [AliceVision / Meshroom](https://github.com/alicevision/Meshroom) | Proceso completo con ventana | Sus mapas de profundidad piden CUDA |
| [Open3D](https://github.com/isl-org/Open3D) 0.20 | Limpiar, unir profundidades, crear superficie | **Sí**, paquete de Windows de 77 MB |
| [Brush](https://github.com/ArthurBrussee/brush) 0.3 | Splats en AMD, Intel y NVIDIA | **Sí** según su página. Da una vista bonita, no una malla editable |
| [gsplat](https://github.com/nerfstudio-project/gsplat) | Splats | No: CUDA |
| [Object Capture](https://developer.apple.com/documentation/realitykit/scanning-objects-using-object-capture) (Apple) | Objeto con textura en el propio iPhone | No en Windows. iPhone con LiDAR, A14 e iOS 18; en iOS solo detalle reducido |
| [MapAnything](https://github.com/facebookresearch/map-anything), [Depth Anything 3](https://github.com/ByteDance-Seed/Depth-Anything-3) | Geometría estimada por IA con pocas fotos | Sin comprobar sin CUDA. Estima: no sustituye a medir |

AMD: la tabla actual del [HIP SDK para Windows](https://rocm.docs.amd.com/projects/install-on-windows/en/latest/reference/system-requirements.html)
marca la RX 6800 como no compatible, aunque versiones anteriores sí la admitían. No conviene depender de ello.

### 1.3 IA que genera 3D desde una foto

Inventa lo que no se ve. Pertenece a «Crear en 3D» de SCULPT (D-239), no al escáner.

| Modelo | Situación |
|---|---|
| TripoSR | Candidato ya elegido y probado para SCULPT |
| [Stable Fast 3D](https://github.com/Stability-AI/stable-fast-3d) | Uso comercial con registro y hasta 1 M$ de ingresos anuales |
| [InstantMesh](https://github.com/TencentARC/InstantMesh) | Apache-2.0 en código y pesos; dependencias sin revisar |
| [OpenLRM](https://github.com/3DTopia/OpenLRM) | Pesos no comerciales |
| [Hunyuan3D 2.1](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1) | Su licencia no se aplica en la UE: **descartado** |
| [TRELLIS](https://github.com/microsoft/TRELLIS) | NVIDIA de 16 GB y Linux: no en este PC |

### 1.4 Rostro, cuerpo y malla

| Pieza | Para qué | Nota |
|---|---|---|
| [ICT-FaceKit](https://github.com/USC-ICT/ICT-FaceKit) | Cara base ordenada, con puntos y formas | MIT. Buena candidata para pasar un rostro a SCULPT |
| MediaPipe Face Landmarker | Puntos y gestos | Ya en PhootFlow. Su profundidad es estimada, no una medida |
| [SAM 2.1](https://github.com/facebookresearch/sam2) | Separar objeto, brazo o tinta con un clic | Apache-2.0. No está preparado para tatuajes; hay que probarlo |
| [SAM 3D Body](https://github.com/facebookresearch/sam-3d-body) | Cuerpo desde una foto | Licencia propia; no hace falta con MakeHuman |
| xatlas, Instant Meshes, QuadriFlow | UV y malla más limpia | Elección ya hecha en §3.4 del documento 3D |

---

## 2. Tabla de licencias

«Leída» = texto de licencia abierto el 22/12/2026. «Indicada» = lo que declara la página, GitHub o Hugging Face. Esto es una
lectura técnica, no un dictamen jurídico.

| Proyecto | Código | Pesos / dependencias que cambian el resultado | Comprobación | ¿En PhootFlow? |
|---|---|---|---|---|
| truedepth-3d-scanner | **Ninguna** | — | Sin archivo en el repositorio | No |
| STFR | GPL-3.0 | 2DGS no comercial (leída); Wrap, programa aparte; tiny-cuda-nn | Indicada; dependencias en su README | No |
| Forma | MIT | Msplat Apache-2.0 | Leída | Sí, por partes |
| Strata-3D | AGPL-3.0 | Incluye OpenMVS (AGPL) | Leída en NOTICE | No |
| InfiniTAM_ios | Oxford, **no comercial** | — | Leída | No |
| OpenLIFU-3DScanner | Apache-2.0 | Firebase y ML Kit, con sus condiciones | Leída | Sí, por partes |
| ScanDot | MIT | ARCore, condiciones de Google | Leída | Sí, como ejemplo |
| COLMAP | BSD-3 | **LSD es AGPL, SiftGPU no comercial**; CGAL opcional | Leída | Sí, **compilado sin ellas** |
| MVE | BSD-3 | Avisa de posibles patentes en SIFT y SURF; se usaría solo tras COLMAP | Leída | Sí, tras revisar |
| mvs-texturing | BSD-3 | Dependencias por revisar | Leída | Sí, tras revisar |
| Meshroom, AliceVision | MPL-2.0 | Lista larga de terceros | Leída | Posible, pero pide CUDA |
| OpenMVS | AGPL-3.0 | — | Leída | No por defecto (SC-03) |
| Open3D | MIT | Terceros por revisar | Leída | Sí |
| Brush, gsplat | Apache-2.0 | — | Indicada | Brush, más adelante |
| gaussian-splatting, 2DGS | **No comercial** | — | Leída | No |
| SAM 2.1 | Apache-2.0 | Pesos Apache-2.0 | Leída / indicada | Sí |
| ICT-FaceKit | MIT | Modelo incluido bajo MIT según su página | Leída | Sí |
| MediaPipe | Apache-2.0 | Modelos ya usados en PhootFlow | Indicada | Sí |
| VGGT | Licencia propia de Meta | Pesos generales no comerciales; versión comercial con solicitud | Leída en parte | No |
| MapAnything | Apache-2.0 | **Usar solo** los pesos `map-anything-apache`; los otros, no comerciales | Indicada | Posible |
| Depth Anything 3 | Apache-2.0 | Small y Base, Apache; **Large, no comercial** | Indicada | Posible |
| Stable Fast 3D | Stability Community | Registro y límite de ingresos | Leída | Solo si lo decide David |
| InstantMesh | Apache-2.0 | Pesos Apache-2.0; dependencias sin revisar | Indicada | No hace falta |
| OpenLRM | Apache-2.0 | Pesos **CC BY-NC** | Indicada | No |
| Hunyuan3D 2.1 | Propia | **Excluye la UE** | Leída | No |
| TRELLIS | MIT | Submódulos con otras condiciones | Indicada | No |
| Instant Meshes, QuadriFlow | BSD-3 | QuadriFlow: parte LGPL evitable | Leída | Sí |
| xatlas | MIT | — | Indicada | Sí |

**Sin comprobar:** con qué datos se entrenaron SAM 2, MapAnything, Depth Anything e InstantMesh, y qué opciones llevan los
binarios oficiales de COLMAP. LSD y CGAL vienen activados por defecto en su compilación, así que sus binarios **no se
redistribuyen** con PhootFlow sin aclararlo.

---

## 3. Recomendación de reutilización

**Motor en el PC (candidato, por probar):**

1. COLMAP compilado por nosotros sin LSD, CGAL ni SiftGPU → dónde estaba cada cámara.
2. MVE → profundidad y superficie con el procesador.
3. mvs-texturing o el texturizador de COLMAP → color desde las fotos.
4. Open3D y xatlas → limpiar, reducir y desplegar UV.

Strata-3D usa una combinación parecida en un teléfono, con OpenMVS para la profundidad. Es una buena señal, no una prueba
de que funcione aquí.

**Si MVE no da calidad o no compila:** OpenMVS como programa que el usuario instala por su cuenta, o una compilación HIP
de COLMAP. La primera necesita revisión legal; la segunda, una tarjeta compatible.

**Móvil:** estudiar de Forma la captura y el envío local, de OpenLIFU la toma guiada y el QR. Copiar solo archivos concretos, con su
aviso de licencia, después de leerlos enteros.

**No integrar:** truedepth-3d-scanner, STFR, Strata-3D ni InfiniTAM_ios. Se pueden leer sus ideas generales; su código no se
copia ni se traduce.

---

## 4. Arquitectura móvil

### 4.1 Qué tecnología

| Opción | A favor | En contra | Valoración |
|---|---|---|---|
| PWA actual | Ya existe, sin tienda | Poco control de enfoque y exposición; sin TrueDepth ni LiDAR | Solo para enviar fotos |
| **App actual (Capacitor) + cámara nativa** | Conserva licencia, biblioteca e interfaz; calidad nativa | Dos piezas nativas que mantener | **Recomendada** |
| Dos apps nativas completas | Máximo control | Rehacer Lite y Pro dos veces | No compensa |
| React Native | Interfaz compartida | Rehacer la app; la profundidad sigue siendo nativa | No |
| Flutter | Igual | Igual, y otro lenguaje | No |

Esto cumple «no sacrificar calidad de captura»: la pantalla de cámara es nativa en cada sistema. Solo se comparte lo demás.

### 4.2 Reparto

- **iPhone (Swift):** AVFoundation para fotos y profundidad, ARKit para la cara y Object Capture donde exista.
- **Android (Kotlin):** CameraX para las fotos y ARCore para posición y profundidad. Google indica que
  [no hace falta un sensor especial](https://developers.google.com/ar/develop/java/depth/developer-guide): la calcula por movimiento.
- **Común (TypeScript, `packages/core`):** cuenta o licencia, sesiones, guía, comprobaciones, cola de envío y progreso.
- La captura es una **sección «Escanear» de la app PhootFlow**, no otra app. Un modo solo se ofrece si el teléfono puede.

La profundidad es siempre una ayuda. Los tres modos funcionan con fotos RGB y se dice qué se ha usado.

### 4.3 Compilar y publicar

| | iPhone | Android |
|---|---|---|
| Para compilar | Xcode, y por tanto un **Mac** propio o alquilado | Android Studio en este PC |
| Cuenta | [99 USD al año](https://developer.apple.com/programs/enroll/) para publicar | [25 USD, una vez](https://support.google.com/googleplay/android-developer/answer/6112435?hl=en) |
| Probar en tu teléfono | Con Mac y cuenta de Apple; límites de la gratuita sin comprobar | Instalación directa, sin cuenta |
| En este PC hoy | No es posible | JDK 17 sí; no he encontrado Android Studio ni `adb` |

David tiene un **Pixel 7** (23/12/2026), así que la captura con app se prueba primero en Android.

### 4.4 Normas de Apple

Los datos de profundidad o de la cara [no se pueden usar para publicidad ni minería de datos](https://developer.apple.com/app-store/review/guidelines/), y el
seguimiento facial exige [política de privacidad](https://developer.apple.com/documentation/arkit/arfacetrackingconfiguration). Encaja con la regla 0.

### 4.5 Fotos solas o un vídeo (propuesta, sin aprobar)

Nadie debería pulsar 65 veces. Dos maneras, con las **mismas reglas** para elegir:

| | Qué hace la persona | Para qué móvil | Cuándo |
|---|---|---|---|
| **Desde un vídeo** | Graba con la cámara de su móvil dando la vuelta y lo carga | Cualquiera, sin instalar nada | **Fase 1, en el MVP** |
| **La app dispara sola** | Da la vuelta siguiendo la guía; al completar las tres, acaba | Android y iPhone con la app | Fase 5 |

**Cuándo dispara la app.** Las tres cosas a la vez:

1. **Quieta:** la imagen casi no cambia de un fotograma al siguiente.
2. **Nítida:** comparada con lo mejor de los últimos segundos, no con un número fijo; el valor depende de lo que se ve.
3. **Ángulo nuevo:** la vista ha avanzado un paso desde la última foto (de partida, un 5 % del ancho; unas 25 fotos por vuelta).

Si pasa el paso y sigue movida, no dispara: vibra y dice «más despacio». Siempre queda el botón para hacerla a mano.

**Marcar lo que falta.** Un anillo alrededor del objeto con tres alturas y sus huecos, que se va llenando. La posición sale, por orden:

- de ARCore o ARKit, si el móvil lo tiene;
- si no, del giroscopio y de lo que se mueve la imagen. Es aproximado: se dice «parece que falta este lado», y no se da por cubierto.

Girar el móvil sin moverse del sitio no vale como vuelta. Con ARCore o ARKit se detecta; sin ellos hay que probar cuánto se nota. La cobertura de verdad la da
el PC al situar las cámaras.

**Desde un vídeo.** `scan/frames.py`, **ya hecho y sin ventana**: mide la nitidez de todos los fotogramas, sigue puntos para saber cuánto avanza la vista, y de cada
paso se queda el más nítido. Quedarse quieto no repite fotos, el temblor de la mano no cuenta, y avisa de los trozos movidos, demasiado rápidos o con cortes,
con su minuto. Probado solo con vídeos inventados.

- **A favor:** un minuto y ningún botón. **En contra:** cada imagen tiene menos detalle (8 megapíxeles en 4K y 2 en Full HD) y más compresión que
  una foto. Cuánto pierde el modelo **no se ha medido**: se compara con el mismo objeto y las mismas medidas.
- Tiempo medido aquí: 6 segundos para 3 segundos de vídeo 4K, así que unos dos minutos por minuto grabado.

**Qué puede una web y qué exige una app:**

| | Web, Android (Chrome) | Web, iPhone (Safari) | App nativa |
|---|---|---|---|
| Elegir un vídeo ya grabado | Sí | Sí | Sí |
| Ver la cámara y medir cada fotograma | Sí, [con HTTPS](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia) | Sí, con HTTPS | Sí |
| Foto a calidad de foto desde la página | [Sí](https://caniuse.com/imagecapture) | [**No**](https://caniuse.com/imagecapture): solo fotogramas de vídeo | Sí ([CameraX](https://developer.android.com/media/camera/camerax/take-photo) en Android) |
| Fijar enfoque y exposición | Sin confirmar; depende del móvil | Sin confirmar | Previsto; se prueba en cada sistema |
| Saber dónde está el móvil | Giroscopio, con permiso | Giroscopio, con permiso; [sin realidad aumentada](https://developer.apple.com/forums/thread/756850) | ARCore ([el Pixel 7 está en la lista](https://developers.google.com/ar/devices)) y ARKit |
| Que no se apague la pantalla | [Sí](https://developer.mozilla.org/en-US/docs/Web/API/Screen_Wake_Lock_API) | Sí | Sí |

De ahí la propuesta:

- **Web para cargar el vídeo; app nativa para disparar sola.** En iPhone la web no llega a la calidad de foto. Además, la página que sirva el PC por QR no tendrá
  HTTPS y el navegador no le deja usar la cámara, pero sí recibir un archivo.
- El complemento oficial de cámara de Capacitor [abre la cámara del sistema](https://capacitorjs.com/docs/apis/camera): no sirve para disparar solo. Hacen falta las
  dos piezas nativas ya previstas en 4.2.
- Object Capture de Apple pide [LiDAR, chip A14 e iOS 17](https://wwdcnotes.com/notes/wwdc23/10191), así que sigue siendo una mejora de la fase 6, nunca el camino base.

---

## 5. Arquitectura backend

**El «backend» es el PC del usuario.** No hay servidor de PhootFlow por el que pasen fotos o modelos.

```
Móvil: fotos + guía ──(cable, red local o nube del usuario)──► PC: paquete .pfscan
                                                                  │
                                              proceso aparte: cámaras → superficie → textura
                                                                  │
                                      LIBRARY (objeto) · proyecto\privado\ (rostro y cuerpo)
                                                                  │
                                         SCULPT · FORMS · RENDER · PRODUCT · TATTOO
```

### 5.1 Del móvil al PC

| Vía | Cuándo | Condición |
|---|---|---|
| Cable o carpeta | **Desde la primera prueba** | Nada que programar |
| Red local con QR | Fase 2 | El PC muestra un código de un solo uso; caduca y solo recibe |
| Carpeta en la nube del usuario | Alternativa | La elige y paga él; se avisa antes con rostro o cuerpo |
| Servidor de PhootFlow | No se propone | Choca con la regla 0 |

Una página abierta por QR sin cifrar basta para un objeto. **Rostro y cuerpo no viajan sin cifrar**: cable, o la app con cifrado de
extremo a extremo y la clave dentro del QR. El envío se reanuda y cada archivo se comprueba con SHA-256.

**La importación comprueba cada archivo** (visto en la primera prueba, 23/12/2026: una copia por cable dejó todas las fotos con 0 bytes y la
siguiente trajo solo una parte):

- Un archivo vacío, cortado o que no se abre no entra. Se nombra y se ofrece copiarlo otra vez.
- Se dice siempre cuántas fotos hay en el móvil, cuántas han llegado bien y cuáles faltan: «Han llegado 29 de 52».
- No se empieza a reconstruir con fotos a medias sin decirlo. Volver a importar solo trae lo que falta.
- Copiar desde el móvil no borra nada en él.
- Las fotos del móvil suelen llevar la posición (GPS). La copia de trabajo no la guarda y nada que se exporte la lleva.

### 5.2 El motor `scan/`

Paquete nuevo, sin ventanas, con un proceso separado por trabajo (como `forms/engine.py`).

| Pieza | Contrato |
|---|---|
| `package` | Lee y comprueba un `.pfscan`: fotos, modo, dispositivo, medida conocida y permisos |
| `quality` | Por foto: nítida, expuesta, útil. Por conjunto: solape y ángulos que faltan |
| `providers` | `capabilities()`, `run(paquete, opciones, progreso, cancelar)` → malla + informe. Cambiar de motor no toca lo demás |
| `scale` | Aplica una medida conocida y guarda con qué se hizo |
| `clean` | Recortar, reducir y desplegar UV; siempre en una copia |
| `modes` | Reglas de objeto, rostro y cuerpo sobre el mismo motor |
| `report` | Cobertura, huecos, escala, avisos, motor, versión y tiempos |

La cola es la de `ai_core/jobs`. Se guarda cada etapa para **reanudar** sin empezar de cero. Antes de empezar se comprueba disco y memoria.
Las herramientas de IA (`ai_system/tools.py`) podrán lanzar un escaneo de objeto y leer su informe; con rostro o cuerpo,
nunca por su cuenta.

### 5.3 Datos y privacidad

- **Objeto:** ficha `model3d` normal, con sus fotos como origen. No hay segunda biblioteca.
- **Rostro y cuerpo:** en `privado\` del proyecto. LIBRARY no los indexa, busca, sugiere ni comparte.
- **Permiso** por persona, finalidad y caducidad, con el vocabulario de `celebration.model`. Sin permiso no se procesa.
- **Borrar** quita fotos, malla, texturas, etapas y copias temporales, y dice qué queda en una nube o en un archivo exportado.
- **Nunca** a proveedores de IA, INSIGHTS, registros ni pruebas. Las fotos reales no entran en el repositorio.
- Reconocer personas y reconstruir una cara son cosas distintas. Aquí no se identifica a nadie, pero la malla de un rostro
  es un dato delicado: **la revisión legal va antes de usarlo con clientes**.

---

## 6. Pipeline de cada modalidad

### 6.1 Objeto

1. **Preparar:** elegir tamaño, colocar una regla o tarjeta de medida impresa. Aviso si es brillante, liso o transparente.
2. **Capturar:** dos o tres vueltas a distinta altura, entre 40 y 80 fotos con mucho solape: hechas por la app sola, sacadas de un vídeo o, si
   se prefiere, a mano (4.5). Dar la vuelta al objeto es una
   segunda serie.
3. **Comprobar:** fuera las movidas; mapa de lados sin cubrir antes de recoger.
4. **Reconstruir:** cámaras → superficie → textura.
5. **Escala:** marcar dos puntos y escribir los milímetros. Una segunda medida sirve para comprobar el error.
6. **Limpiar:** quitar la mesa, reducir, UV. Los huecos se enseñan; taparlos es una elección.
7. **Guardar:** GLB en LIBRARY, con informe y fotos de origen.

### 6.2 Rostro

1. **Permiso** y confirmación de que es una persona adulta.
2. **Capturar:** cara quieta y neutra, luz uniforme, pelo recogido, arco de oreja a oreja y dos alturas.
3. **TrueDepth**, si existe, aporta tamaño y forma general. El detalle y el color salen de las fotos.
4. **Reconstruir** con el motor común; `masks.face_points` ayuda a recortar y orientar.
5. **Ordenar la malla:** ajustar una cara base (candidata: ICT-FaceKit) para tener UV y puntos estables.
6. **Entregar** dos versiones: el escaneo fiel y la malla ordenada, con su diferencia medida.

Ojos, pestañas, interior de la boca y pelo **no salen bien**: se sustituyen por piezas de SCULPT y se dice. El seguimiento de gestos y la
animación van con Personajes (D-206).

### 6.3 Tatuaje / cuerpo

1. **Permiso**, persona adulta y zona elegida. Solo se fotografía esa zona.
2. **Capturar:** antebrazo apoyado y quieto, luz suave sin reflejos, vuelta completa si es posible y primeros planos de la tinta.
3. **Reconstruir** con el motor común. LiDAR nunca como única fuente.
4. **Marcar huecos** con color sobre el modelo; la zona sin fotos no se puede usar para colocar.
5. **Tinta:** textura a máxima resolución, sin retocar. La separación automática **propone** una máscara que el tatuador corrige;
   el original se conserva.
6. **Colocar:** punto y giro sobre la malla, tamaño en mm, diseño adaptado a la curva y vista plana.
7. **Entregar a TATTOO:** zona, malla, UV, máscara, escala y huecos.

La plantilla final se comprueba **sobre la piel**. El escaneo ayuda a decidir; no sustituye la prueba en el cuerpo. Para ver cómo se deforma
al doblar el brazo se usa el cuerpo de D-207, no el escaneo.

### 6.4 Qué precisión se puede decir

No hay mediciones. Estos son **objetivos para comprobar**, no promesas comerciales:

| Modo | Qué se mide | Objetivo inicial | Texto en pantalla |
|---|---|---|---|
| Objeto | Segunda medida con calibre | Error ≤ 1 % en un objeto con textura | «Escala puesta con una medida de 100 mm» |
| Antebrazo | Contorno con cinta en tres alturas | ≤ 3 % | «Aproximado. Comprueba el tamaño sobre la piel» |
| Rostro | Distancias entre puntos visibles | ≤ 3 % | «Aproximado. No es una medida médica» |

Si una prueba no llega, se cambia el texto, no la medida.

---

## 7. Formatos de intercambio

| Formato | Uso | Estado |
|---|---|---|
| `.pfscan` | Móvil → PC: fotos, `scan.json`, huellas, medida y permiso | Nuevo, versionado |
| **GLB** | Resultado principal, con textura | Ya se lee y escribe |
| OBJ + MTL + PNG | Programas externos | Ya se lee; escribirlo **falta** |
| USDZ | Ver en iPhone; salida de Object Capture | **Falta**; en iOS puede hacerlo la pieza nativa |
| STL, 3MF | Imprimir en 3D, sin color en STL | FORMS ya los exporta (`forms/export.py`:18) desde sólidos; desde un escaneo, **falta** |
| PLY | Interno: puntos y etapas | No se ofrece al usuario |
| STEP | **No** desde un escaneo | Un STEP hecho de triángulos engaña |
| FBX, Alembic | Personajes y animación | Fuera de la v1 |

Todo en milímetros en el informe y en metros en GLB, como pide el formato. Al exportar rostro o cuerpo se pide confirmación, porque el
archivo sale de la zona protegida.

---

## 8. Estimación de costes de procesamiento

| Dónde | Coste por escaneo | Observaciones |
|---|---|---|
| **PC del usuario** | 0 € para PhootFlow | Tiempo y memoria **sin medir**; primera prueba |
| iPhone con Object Capture | 0 € | Detalle reducido; teléfonos concretos |
| Nube del usuario | Solo su espacio | 60 fotos de 3–6 MB ≈ 180–360 MB |
| Servidor con GPU (no propuesto) | ≈ 0,25–0,50 USD de cálculo | Ver supuesto |

**Supuesto del servidor:** 30 minutos a 0,50–1,00 USD por hora. Es el orden de precios que dan
[comparadores de 2026](https://getdeploying.com/gpus) para tarjetas de gama media; no he podido confirmarlo en la tarifa oficial de los proveedores. Mil
escaneos al mes serían ≈ 250–500 USD **solo de cálculo**. Faltan almacenamiento, descargas, arranques, fallos, soporte y custodia de
datos sensibles. Este último es el motivo principal para no hacerlo.

Otros costes: 99 USD al año (Apple), 25 USD una vez (Google), un Mac o su alquiler y la revisión legal, sin presupuestar.

---

## 9. Plan de pruebas en dispositivos reales

### 9.1 Equipos

| Tipo | Qué comprueba |
|---|---|
| Cualquier móvil actual | Fotos normales → PC; el caso que debe funcionar siempre |
| Android de gama media con ARCore | Guía, posición y calor |
| iPhone con Face ID, sin LiDAR | Rostro con TrueDepth |
| iPhone Pro con LiDAR | Object Capture y ayuda de profundidad |
| Cámara de fotos (la Sony de David) | Mejor calidad posible y referencia |

### 9.2 Casos

| Caso | Se acepta si… |
|---|---|
| Objeto con textura y dos medidas | Sale completo y la segunda medida cumple el objetivo |
| Objeto liso, brillante y fino | **Avisa** o falla con motivo; nunca da un modelo roto por bueno |
| 20 % de fotos movidas | Las aparta y dice cuántas quedan |
| Falta un lado | Lo marca como hueco |
| El mismo objeto con fotos y con vídeo | Se comparan error de medida, huecos y tiempo; decide cuál se recomienda |
| La app dispara sola | Ninguna foto movida y ningún hueco mayor que dos pasos, sin tocar la pantalla |
| Antebrazo, tres veces seguidas | Las tres medidas se parecen; se publica la diferencia |
| Tinta fina y negra sobre distintos tonos de piel | Se mide por separado en cada caso |
| Rostro con y sin TrueDepth | Se compara el mismo rostro |
| Corte de red, batería o cierre | Continúa sin perder ni duplicar fotos |
| Disco lleno, cancelar, matar el proceso | PhootFlow sigue abierto y no queda basura |
| Borrar un escaneo personal | No queda copia ni miniatura en el equipo |

Pruebas automáticas: escenas sintéticas de medidas conocidas, sin personas reales. Las fotos reales quedan en el equipo de quien prueba.

---

## 10. Roadmap de implementación

Cada fase se cierra con algo que David puede ver. Ninguna empieza sin aprobar este documento.

| Fase | Qué se hace | Qué verías |
|---|---|---|
| **0. Prueba** | Fotos de móvil, motor externo en el PC. Sin tocar PhootFlow | Tu objeto en 3D y el tiempo que ha tardado |
| **1. Objeto en el PC** | `scan/`, escala, informe, GLB, **y elegir las fotos de un vídeo** | «Escanear» en LIBRARY con una carpeta de fotos **o un vídeo** |
| **2. Del móvil al PC** | QR y red local, reanudar | Las fotos o el vídeo llegan al PC desde cualquier móvil |
| **3. Antebrazo** | Permisos, zona privada, huecos, colocar un diseño | Tu diseño de VECTOR sobre tu brazo |
| **4. Rostro** | Malla ordenada, textura | Tu cara en SCULPT |
| **5. Captura en la app** | Cámara guiada en Android e iPhone que **dispara sola** y marca lo que falta | Das la vuelta y la app hace las fotos |
| **6. Mejoras** | TrueDepth, LiDAR, Object Capture, separación de tinta | Menos fotos y mejor resultado |

**MVP propuesto: fases 0 a 4 en su versión mínima.** Prueba los tres modos con fotos normales **y con vídeo**, antes de pagar cuentas o un Mac. La fase 5 lo
convierte en producto.

**Orden con lo demás:**

- Roscas (D-246) y ensamblajes de FORMS siguen igual; no dependen de esto.
- La fase 0 puede hacerse en cualquier momento.
- La fase 1 solo necesita RENDER v1, ya hecho.
- La fase 3 necesita el visor de TATTOO previsto con el cuerpo de MakeHuman (D-207). Ese cuerpo va **antes**.
- La fase 4 necesita SCULPT v1.
- Habitaciones, arquitectura y materiales quedan **más adelante**, sin fecha.

---

## 11. Cómo encaja en PHOOTFLOW

### 11.1 Dónde se encuentra

| Opción | Valoración |
|---|---|
| **LIBRARY › Añadir › «Escanear…», con accesos en SCULPT, PRODUCT y TATTOO** | **Recomendada.** El resultado es un activo; cada módulo abre su modo |
| Solo dentro de cada módulo | Se repite la pantalla y cuesta encontrarla |
| Botón propio en el carril | No: es una acción, no un lugar donde se trabaja. Ya hay diez |

Una sola pantalla «Escanear», la misma desde todos los accesos. En TATTOO se abre ya en «Tatuaje / cuerpo» y guarda en privado.

### 11.2 Módulo a módulo

| Dónde | Recibe del escáner | Le da | Pieza que se tocaría | Qué falta |
|---|---|---|---|---|
| **EVENTS** | — | Sesión de fotos como origen | Menú «Escanear con estas fotos» | Pasar la selección |
| **STUDIO** | — | Fotos reveladas todas igual | `studio.py`, tira | Avisar si los ajustes no son iguales |
| **EDITS** | Textura para retocar | Textura corregida | `edits_smart.py` | Ida y vuelta de la textura |
| **GRAPHICS** | Imagen del modelo, vía RENDER | Diseño para colocar | Nada en la v1 | — |
| **VECTOR** | Contorno o vista plana de la zona | Diseño del tatuaje | `vector_hooks.py` | «Probar sobre un escaneo» |
| **FASHION** | Medidas orientativas, más adelante | — | `fashion_sim.py` (`BodyShape`:54) | No en la v1: el cuerpo es MakeHuman |
| **FLOW** | Imágenes y ficha del objeto | — | Enlace de LIBRARY | — |
| **RENDER** | GLB con textura | Imágenes y giro 360° | `render3d/model_import.py` | Avisos de huecos y escala |
| **FORMS** | Malla de referencia a escala | Pieza nueva dibujada encima | `forms/importer.py`:95 | Reconocer planos y cilindros (D-196) |
| **SCULPT** | Objeto o rostro para esculpir | Malla arreglada | Motor de SCULPT v1 | SCULPT v1 |
| **LIBRARY** | Modelo, fotos e informe | Entrada y búsqueda | `tipos_activo.json`:80, `library_ui.py` | Subtipo «escaneado»; excluir lo privado |
| **Academy** | — | Guías de captura | `tools/crear_guias_academy.py` | Tres guías, cuando exista |
| **COLLABORATION** | Objeto para revisar | Comentarios | `collab/shares.py` | Excluir rostro y cuerpo |
| **IDENTITY** | — | Persona y dispositivo | `cuenta_phootflow.py` | Emparejar funciona también sin cuenta |
| **IA** | Informe del objeto | Consejos de captura | `ai_system/tools.py`:99 | Herramientas con reglas |
| **En directo** | — | — | Ninguna | No encaja en la v1 |

| Espacio | Uso |
|---|---|
| **TATTOO** | Cliente propio en 3D, colocación y tinta existente. Uso principal del modo cuerpo |
| **PRODUCT** | Objeto escaneado para su sección 3D. Uso principal del modo objeto |
| PORTRAIT | Origen de fotos de un rostro, con sus permisos |
| JEWELRY, ACCESSORY, FOOTWEAR (planificados) | Pieza de referencia; metal pulido y piedras salen mal |
| Personajes, Mobiliario, Impresión 3D (previstos) | Rostro base; objeto de referencia; reparar para imprimir |
| ENGRAVING, SIGNAGE | Referencia de forma; **no** medidas de producción |
| BRAND, FOOD, DTF, ILLUSTRATION, AUTOMOTIVE | Sin función propia; usan el modelo desde LIBRARY o RENDER |
| CELEBRATION, SPORTS, NIGHTLIFE, REAL ESTATE | No aplica en la v1 |

### 11.3 Tres recorridos completos

**Objeto — una taza artesanal para una tienda**

1. LIBRARY › «Escanear» › Objeto. El PC muestra el QR.
2. Móvil: dos vueltas a la taza, con una regla al lado.
3. LIBRARY: el PC procesa en segundo plano y enseña los huecos.
4. LIBRARY: se marcan dos puntos de la regla y se escribe 100 mm.
5. SCULPT: se limpia la base.
6. RENDER: imágenes con luz de estudio y giro 360°.
7. PRODUCT: las imágenes entran en su ficha, marcadas como render. FLOW las lleva al catálogo.

**Tatuaje — un diseño nuevo en un antebrazo**

1. TATTOO: proyecto del cliente, permiso firmado y «Escanear zona».
2. Móvil: vuelta al antebrazo y primeros planos.
3. TATTOO: modelo privado; en color, lo que no salió.
4. VECTOR prestado: se dibuja el diseño, como hoy.
5. TATTOO: se coloca sobre el brazo, en milímetros. Si hay tinta antigua, se corrige su máscara.
6. TATTOO: vista plana y stencil. El cliente ve **imágenes**, nunca la malla.
7. TATTOO: al terminar, se conserva o se borra según el permiso.

**Rostro — tu cara para un personaje**

1. SCULPT › «Escanear rostro»: permiso y persona adulta.
2. Móvil: cara quieta, de oreja a oreja.
3. SCULPT: escaneo fiel y malla ordenada, una junto a otra.
4. SCULPT: se corrige y se añaden ojos y pelo.
5. RENDER: material de piel, luz y toma.
6. Personajes, cuando exista: cuerpo de MakeHuman y movimiento.

### 11.4 Plan comercial (propuesta)

| Pieza | Dónde iría | Por qué |
|---|---|---|
| Escanear objeto y abrirlo | Incluido con el paquete 3D gratuito | D-139 y D-193: es local y de un módulo 3D |
| Escanear rostro hacia SCULPT | Igual | No se cobra un módulo por piezas |
| Escanear zona, colocar y tinta | **WS-TATTOO** | Es trabajo de ese espacio; ya es complemento de PF-DES |
| Ficha y catálogo de producto | **WS-PRODUCT** | Ya es su función |
| Captura en la app móvil | Dentro de PhootFlow móvil, sin producto nuevo | Otra licencia complicaría la venta |
| Proceso en nuestro servidor | No existe | Solo podría ser una opción de pago futura (D-69, D-70) |

No cambia precios ni composiciones. El paso de objeto y rostro a los productos móviles Lite o Pro es la decisión SC-06.

### 11.5 Qué se adelanta, qué espera y qué no se duplica

- **Se adelanta:** «Crear 3D desde fotos» (D-223), que esperaba a RENDER v1; el visor de zonas de TATTOO.
- **Se retrasa:** nada, si las fases 3 y 4 respetan su orden.
- **Riesgo de duplicar y cómo evitarlo:**
  - Otro visor 3D → el de RENDER.
  - Otra biblioteca → LIBRARY y «Mis modelos 3D» (D-244).
  - Otro cuerpo → MakeHuman (D-207).
  - Otro sistema de permisos → el de `celebration.model`.
  - Otra cola → `ai_core/jobs`.
  - Otra app → la que ya existe.
  - Dos «crear en 3D» → **Escanear** mide desde muchas fotos; **Crear con IA** imagina desde una.

---

## 12. Riesgos

| Riesgo | Qué se hace |
|---|---|
| El camino libre en procesador es lento o da mala calidad | Fase 0 antes de programar; el motor es intercambiable |
| MVE no compila en Windows | Se comprueba en la fase 0; alternativas en el apartado 3 |
| Una licencia escondida en una dependencia | Compilación propia y lista de componentes antes de distribuir |
| Smart App Control bloquea programas sin firmar | Ya ocurrió con `rawpy`. Probarlo en este PC; firma antes de distribuir |
| La tinta no se separa bien | Primero a mano; la automática solo propone |
| Fuga de un rostro o un cuerpo | Zona privada, sin compartir, borrado y revisión legal |
| Coste de mantener dos cámaras nativas | Se dejan para la fase 5, cuando el motor ya valga |

---

## 13. Primera prueba recomendada

**Objetivo:** saber si las fotos de un móvil normal dan un objeto útil en este PC, y cuánto tarda.

**De David:**

- Una taza decorada, un juguete o un zapato: mate, con dibujo y de 10 a 30 cm.
- 40–80 fotos alrededor, a dos alturas, sin zoom ni flash, con luz uniforme. El objeto no se mueve.
- Una regla visible y dos medidas anotadas.
- Qué móvil es.

**Descarga que habría que autorizar:** `colmap-x64-windows-nocuda.zip`, versión 4.2.1, **≈ 128 MB**, de la
[página oficial de versiones de COLMAP](https://github.com/colmap/colmap/releases). Solo para probar en este PC: no se distribuiría, y se usaría el procesador, sin
SiftGPU.

**Lo que contesta:** si sitúa bien las cámaras, tiempo y memoria. Con esa descarga no se obtiene una superficie densa sin NVIDIA. Para verla haría falta
un segundo paso: compilar MVE y mvs-texturing, que no publican versión lista. Se pediría permiso aparte.

**Después**, con el mismo método: el antebrazo de David, sin salir de su PC. No hace falta app.

**Se sigue adelante si** se sitúan al menos el 90 % de las fotos, el objeto se reconoce sin explicaciones y la segunda medida falla ≤ 2 %. Si no, se
prueba otro motor antes de escribir código.

---

## 14. Lo que no se ha comprobado

- Tiempo, memoria y calidad de cualquier motor en este PC.
- Que MVE y mvs-texturing compilen aquí, y las licencias de todas sus dependencias.
- Que COLMAP con HIP funcione en Windows o con una RX 6800.
- Qué lleva dentro el binario oficial de COLMAP.
- Los límites actuales de WebXR en iPhone, y el número de puntos de la malla facial de ARKit en su documentación oficial.
- Las condiciones completas de ARCore, Firebase y ML Kit.
- El precio oficial de los servidores con GPU.
- Los modelos con tatuajes reales y distintos tonos de piel.
- Los requisitos legales concretos en España y la UE. Necesitan un profesional.

---

## 15. Decisiones para David

En orden. Con las tres primeras basta para empezar la prueba.

| N.º | Pregunta | Opciones | Recomendación |
|---|---|---|---|
| **SC-01** | ¿Hacemos la prueba con un objeto y bajamos COLMAP (≈ 128 MB) solo para probar? | A) Sí · B) Todavía no | **A**, y dime qué móvil tienes |
| **SC-02** | ¿En qué orden van los tres modos? | A) Objeto, antebrazo, rostro · B) Antebrazo primero · C) Rostro primero | **A**: sin datos personales y sin esperar a SCULPT |
| **SC-03** | Si el motor libre no llega, ¿aceptamos OpenMVS, cuya licencia obliga a mucho? | A) No, se busca otro · B) Solo si el usuario lo instala aparte y un abogado lo ve bien | **A** por ahora |
| **SC-04** | ¿Dónde está «Escanear»? | A) En LIBRARY, con accesos en SCULPT, PRODUCT y TATTOO · B) Botón propio en el carril | **A** |
| **SC-05** | ¿Cómo se hace la app móvil? | A) La actual con cámara nativa · B) Dos apps nativas · C) React Native o Flutter | **A** |
| **SC-06** | ¿Dónde se vende la captura móvil? | A) En Lite y Pro · B) Solo en Pro · C) Gratis con el PC | **C** para objeto y rostro; la zona del cuerpo, con TATTOO |
| **SC-07** | ¿Cuándo se usan rostro y cuerpo con clientes? | A) Tras la revisión legal; antes, solo contigo · B) Desde el primer día con permiso firmado | **A** |
| **SC-08** | ¿Cuándo se paga lo de iPhone (Mac y 99 USD al año)? | A) Cuando el motor funcione · B) Ya | **A**. Android puede ir antes |
