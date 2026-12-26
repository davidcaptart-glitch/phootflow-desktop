# Revelado más rápido: la limpieza previa (D-452) y la gráfica (D-453)

Medido el 26/12/2026 en el PC de David (12 hilos, Radeon RX 6800) **con el PC muy cargado**, salvo el punto 3: valen las comparaciones, no los segundos sueltos.
Fotos reales leídas solo para sacar números, y las mismas con ruido añadido en memoria para simular ISO altos.

## 1. La limpieza previa de LibRaw (FBDD)

Costaba ≈ 15–20 s por foto de 26 MP, delante de la limpieza de ruido de PhootFlow. Ahora solo se hace si la foto trae mucho ruido.

**Manda el ruido de la foto, no el ISO:** una toma muy oscura a ISO 3200 trae más ruido que una bien expuesta simulada a 12 800. Por eso
`engine.raw_noise` lo mide en el propio RAW (0,2 s), en niveles de 8 bits y ya con su exposición, y FBDD entra por encima de
`RAW_CLEAN_FROM` = 4. Si no se puede medir, se limpia como antes.

Diferencias sobre el revelado final, en niveles de 0 a 255 (ruido = lo que queda en zonas lisas; color = ΔE medio en bloques de 24 px):

| Foto | Ruido del RAW | Revelado | Dif. media | Ruido con → sin | Bordes con → sin | Color ΔE |
|---|---|---|---|---|---|---|
| ISO 640 | 1,3 | Events | 0,56 | 0,58 → 0,68 | 1,97 → 1,99 | 0,14 |
| ISO 640 | 1,3 | Como la cámara | 0,90 | 0,36 → 0,54 | 3,52 → 3,56 | 0,33 |
| ISO 1000 | 2,2 | Events | 1,23 | 1,12 → 1,31 | 3,36 → 3,38 | 0,45 |
| ISO 1000 | 2,2 | Como la cámara | 1,02 | 0,57 → 0,77 | 3,80 → 3,85 | 0,50 |
| ISO 1000 | 2,2 | Studio | 1,78 | 1,75 → 2,02 | 3,62 → 3,65 | 0,42 |
| ISO 2000 | 3,7 | Events | 2,38 | 2,26 → 2,84 | 2,70 → 3,00 | 0,46 |
| ISO 4000 simulado | 3,9 | Como la cámara | 1,98 | 0,87 → 1,14 | 3,88 → 3,99 | 1,39 |
| **Desde aquí se sigue limpiando** | **4** | | | | | |
| ISO 6400 simulado | 4,9 | Studio | 3,90 | 3,38 → 3,76 | 4,35 → 4,43 | 1,48 |
| ISO 3200, muy oscura | 11,7 | Studio | 8,54 | 6,64 → 7,15 | 6,23 → 6,51 | 3,10 |

- Por debajo del límite quedan, como mucho, 0,6 niveles más de grano fino, sin manchas de color y con los bordes igual o algo más vivos.
- Contra la misma foto sin el ruido añadido, Events y «Como la cámara» quedan igual de cerca o más cerca **sin** FBDD.
- Por encima se nota en Studio, que no limpia por su cuenta: en la más oscura las manchas de color pasan de 1,9 a 4,1. Por eso ahí se queda.
- Es una comparación con números: nadie ha mirado las fotos.
- La vista previa (media resolución) nunca llevó FBDD, así que ahora se parece más a lo exportado. Studio, Graphics y Events pasan por el
  mismo `_develop_raw`.
- Lo ya exportado no se rehace: `export_state` compara lo decidido, no el código.

## 2. La gráfica (`gpu.py`)

Con lo que ya hay instalado: OpenCL, que trae el controlador de AMD, NVIDIA e Intel. `gpu.run(cuenta, con_gráfica, con_procesador, píxeles)`:

- **Mide una vez por equipo** cada cuenta sobre una imagen inventada, con la ida y la vuelta, y lo recuerda en
  `%LOCALAPPDATA%\PhootFlow\grafica.json` (otra gráfica u otro controlador: se vuelve a medir). Solo va a la gráfica si tarda menos del
  80 % y da lo mismo: ≤ 1 nivel de 8 bits, salvo como mucho 1 de cada 10 000 valores, los que caen justo entre dos pasos de una tabla.
- **Si falla a mitad de una foto**, esa cuenta la hace el procesador y la siguiente vuelve a intentarlo con la gráfica desde cero. Una cuenta
  que falla 3 veces seguidas se deja hasta abrir PhootFlow otra vez (o apagar y encender el interruptor); las demás siguen. Si lo que
  falla es la medida, no se guarda: se repite más adelante.
- **Una cuenta a la vez**: con varias fotos en marcha, las demás esperan. Las imágenes van por franjas.
- Interruptor: Ajustes › Rendimiento › «Usar la gráfica para revelar». Sin gráfica, sale apagado y lo dice.

Cada cuenta, en una imagen de 2 megapíxeles (ms, con el PC cargado):

| Cuenta | Procesador | Gráfica | ¿Va a la gráfica? |
|---|---|---|---|
| «Como la cámara»: perfil, curva y color aprendido | 880 | 8 | Sí |
| Exposición y curva | 378 | 11 | Sí |
| Limpieza de ruido (NLM) | 392 | 28 | Sí |
| Perfil de cámara (DCP) | 930 | 224 | Sí |
| Nitidez en los bordes | 36 | 16 | Sí |
| Mezclas finales: negros, contraste, saturación y piel | 119 | 16 | Sí |
| Color del estilo: calidez, tinte, croma y curva | 74 | 6 | Sí |
| Filtro guiado | 92 | 113 | No: OpenCV no lo acelera |

El estilo aprendido solo de fotos acabadas sigue en el procesador, porque necesita medir antes la foto entera.

En fotos reales completas de 26 MP (3 con «Como la cámara» y 2 con el revelado de siempre), gráfica y procesador se diferencian en
**1 nivel como mucho**, y solo en el 0,5–1 % de los valores.

**Fallos probados** (`tests/test_gpu.py`), revelando una foto inventada entera: sin memoria, error de OpenCV, error al reservar, al calcular y al
leer, y un proceso sin OpenCL. La foto sale igual, sin error y sin nada en la consola. Son fallos **simulados**: no se ha llenado la memoria de la
gráfica ni reiniciado el controlador de verdad.

## 3. Antes y después («Como la cámara», fotos de 26 MP)

Medido a las 4:45–5:13 del 26/12 con el PC casi libre (quedaba alguna prueba pequeña de otras sesiones). 12 fotos por fila con gráfica y 6 sin ella; las de 2
y 3 a la vez con gráfica, dos rondas. Todo ya sin la limpieza previa. Segundos por foto:

| Fotos a la vez | Solo revelar, procesador | Solo revelar, gráfica |
|---|---|---|
| 1 | 18,7 | 5,2 |
| 2 | 13,7 | 3,0 |
| **3** | 12,5 | **2,4–2,5** |
| 4 | — | 2,3 |

| Exportar entera (JPG incluidos) | Segundos por foto |
|---|---|
| Antes de todo (medida del encargo, PC cargado, de una en una) | 48,7 |
| Procesador, 2 a la vez | 14,4 |
| Gráfica, 1 a la vez | 5,2 |
| Gráfica, 2 a la vez | 4,8 |
| **Gráfica, 3 a la vez** | **3,7** |

La fila del procesador, y la de la gráfica de una en una, escribían todas las fotos sobre el mismo archivo de prueba (un descuido de la medida); las de
2 y 3 se repitieron con un archivo por foto. Los tiempos sirven, pero no afinan décimas.

**Pendiente de repetir con el PC libre:** exportar entera con 2 y 3 a la vez. Esas dos filas se midieron hacia las 5:11–5:13, cuando ya había
empezado una batería completa de pruebas (5 procesos), así que son provisionales. La tabla de «solo revelar» es de antes de las 5:08 y no coincidió con ella.

**Fotos a la vez: 3**, que es lo que ya trae la ventana en un PC como este. Con 4 se gana un 5 % y se gasta más memoria. Con el PC muy cargado salió mejor 2
(4,6 s por foto, frente a 5,2 con 3 y 5,0 con 4), antes de llevar las mezclas a la gráfica.

## 4. Qué más podría ir a la gráfica

Lo que queda en el procesador es sobre todo leer el RAW (LibRaw, ≈ 2 s), el filtro guiado, volver a mezclar la textura fina y guardar el JPG.

| Qué | Cómo | Qué habría que instalar |
|---|---|---|
| Filtro guiado y desenfoques grandes | Desenfoque propio en OpenCL | Nada |
| LUT, grano y efectos de película (`night_fx`), tono de Studio | Cuentas propias | Nada |
| Giro, lente y perspectiva (`remap`) | OpenCV por OpenCL; sin medir | Nada |
| IA local: caras, objetos, recorte, ampliar, mejorar | DirectML, cualquier marca | `onnxruntime-directml` (Microsoft, MIT) **en lugar de** `onnxruntime`. El instalado, 1.31.1, solo usa el procesador. Falta comprobar versión, tamaño, Smart App Control y que cada modelo dé lo mismo |
| Revelar el mosaico del RAW | Escribirlo entero: otro resultado que LibRaw | Nada, pero cambiaría las fotos: no se propone |

No se ha instalado nada.

## Sin comprobar

- Otras marcas (NVIDIA, Intel) y gráficas integradas: el reparto se mide solo, pero no se ha probado en ninguna.
- Quedarse sin memoria o un reinicio del controlador de verdad: se han probado simulados.
- Una exportación larga de cientos de fotos.
- Exportar entera con 1, 2 y 3 fotos a la vez, con el PC libre y un archivo por foto.
