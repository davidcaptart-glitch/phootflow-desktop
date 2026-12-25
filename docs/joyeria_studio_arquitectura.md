# Joyería: plan del espacio de trabajo

Plan para aprobar, sin código (24/12/2026). Desarrolla D-194, D-201, D-349 y D-352. Marcas: **[C]** leído en el código de PhootFlow; **[M]** medido hoy en
el PC de David; **[F]** foro o blog del oficio, una pista y no una norma. Lo demás lleva su enlace. Las fuentes se leyeron hoy; lo que no se pudo abrir está en §10.

## Lo que tienes que saber (una página)

**Qué es.** Eliges un tipo de anillo, una piedra y un engaste; pones la talla y el metal; y sale el anillo entero en 3D, con su peso, sus avisos, el
archivo para la impresora de cera, la ficha para el taller y las fotos para el cliente.

**La idea que manda en todo: el anillo que diseñas no es el que se imprime.** Entre uno y otro, la fundición encoge y el pulido se come metal.
Por eso PhootFlow guarda siempre **tres versiones de la misma pieza**, y nunca las mezcla:

| | Qué es | Para qué |
|---|---|---|
| **1. La joya terminada** | Lo que diseñas: la talla y los grosores que tendrá en el dedo | Fotos, cliente, peso final |
| **2. La pieza fundida** | La terminada más el metal que se va al limar y pulir | Metal que hay que comprar, grosores para que salga bien |
| **3. El modelo para imprimir** | La fundida, agrandada lo que encoge | El archivo de la impresora |

Tú solo tocas la primera. Las otras dos salen solas con los datos de **tu taller**. Si el taller no ha dado un dato, PhootFlow lo dice y no se lo inventa.

**Por qué importa, con un ejemplo.** Un anillo de la talla 14 española que encoja un 2 % sale de la 13. Y un aro fino al que se le quitaran 0,1 mm por
todas partes perdería alrededor de una quinta parte del peso.

**Qué tenemos ya.** Más de lo que decían nuestros propios documentos. Hoy he hecho dos anillos de prueba con los motores de PhootFlow, sin tocar el programa: un
solitario de seis garras y otro con 36 piedras pequeñas. El motor de sólidos los hace en 0,4 y 1,4 segundos, y RENDER saca la foto en unos segundos, con
**el brillante refractando la luz y con destellos de color**. No hace falta otro programa para empezar.

**Qué falta.**
1. Los generadores: tipos de aro, engastes, tallas de piedra y tallas de anillo.
2. Un aro que se afine o se ensanche a lo largo de la vuelta: FORMS aún no sabe hacerlo.
3. Medir el grosor en toda la pieza y pintar dónde no llega.
4. En RENDER: que la piedra vea el metal que la rodea, y el metal a la piedra. Es la diferencia entre «muy bien» y «foto de catálogo».

**Lo que recomiendo.** Empezar por **un solitario completo de principio a fin**: talla, aro, garras, brillante, metal, peso, avisos, archivo, ficha y foto. Uno solo,
pero que se pueda llevar a fundir. Después, más engastes y piedras; después, las hileras de piedras pequeñas.

**Lo que no haremos.** No certificamos peso, quilates ni ley. No simulamos la fundición. No decidimos por el joyero: avisamos y explicamos el porqué.

**Lo que necesito de ti:** ocho decisiones (§9). La más importante: **¿con qué taller o fundidor podemos hacer una pieza de verdad?** Sin fundir una, la
primera fase se puede programar, pero no dar por buena.

---

## 1. Cómo se fabrica, y qué exige al diseño

### 1.1 El recorrido

Cera perdida con impresora: se imprime el modelo en una resina que arde sin dejar resto, se hace un molde de yeso a su alrededor, se quema el modelo y en
su hueco se echa el metal. Resumen de [Formlabs, fundición](https://formlabs.com/white-papers/introduction-to-casting-for-3d-printed-jewelry-patterns/) (en adelante **FL-f**) y
[Formlabs, diseño para joyería, 2017](https://formlabs-media.formlabs.com/rs/060-UIG-504/images/Jewelry-3D-Printing-Basic-Design-Parameters-Supports-Orientation.pdf) (**FL-d**).

| Paso | Qué pasa | Qué exige al diseño |
|---|---|---|
| **1. Imprimir** | Resina calcinable, capas finas (25 micras en joyería, FL-d) | Pieza cerrada y de un solo cuerpo; nada en el aire sin apoyo; cara buena lejos de los soportes |
| **2. Lavar y secar** | Alcohol. El curado extra encoge menos del 1 % y no siempre hace falta (FL-f) | Que el líquido entre y salga de los huecos |
| **3. Bebedero y árbol** | Cada pieza se une con un cuello, el *bebedero*, a un tronco común | Un sitio grueso donde pegarlo y que luego se pueda limar. **Va en la parte más gruesa**; grueso–fino–grueso da poros por dentro ([Ganoksin](https://www.ganoksin.com/article/sprue-system-design/)) |
| **4. Molde de yeso** | El yeso rellena hasta el último rincón | Los huecos estrechos son paredes finísimas de yeso: se rompen, se cierran y ensucian la pieza. Esquinas de dentro redondeadas |
| **5. Quemar** | Horno, varias horas, por encima de 730 °C (FL-f) | Evitar bultos macizos. Más de 3 mm, según la resina, conviene vaciar con salidas (FL-f) |
| **6. Fundir** | El metal entra a presión y **encoge al enfriarse** | Agrandar el modelo. Paredes no demasiado finas, o no se llenan |
| **7. Cortar y repasar** | Se quita el bebedero, se lima, se repasa el interior | Material de más donde se lima |
| **8. Engastar** | Se corta el asiento y se dobla la garra sobre la piedra | Garras con metal suficiente; sitio para la herramienta |
| **9. Pulir** | Se come metal y redondea cantos | Exagerar un poco los relieves finos (FL-d) |
| **10. Baño** | Rodio u oro, micras | Casi nada en medida; sí en el aspecto y en la ficha |

A veces se pule antes de engastar, o en parte. **Imprimir en resina para fundir oro o plata es corriente; el platino es más difícil**, y muchos fundidores prefieren
hacer un molde y pasar por cera (FL-d). Ese camino añade **otro** encogimiento, el del molde. Por eso el camino es un dato del taller, no una suposición.

### 1.2 Las medidas: de dónde salen y por qué no son una ley

El documento más útil es el de **Stuller**, un gran fabricante de Estados Unidos:
[Production Standards, CAD/CAM](https://cdn.hackaday.io/files/1657037089437152/CADCAMProductionStandards.pdf) (**ST**; copia alojada en otra web y sin fecha visible). Son **sus** normas. Se enseñan como
referencia, con su nombre al lado.

| Medida | Referencia | Quién lo dice |
|---|---|---|
| Aro, arriba / abajo | 1,2 mm / 1,7 mm | ST, p. 2 |
| Aro | ≥ 1 mm | [Materialise, oro](https://www.materialise.com/en/academy/industrial/design-am/gold) (**MA**) |
| Pared en general | 0,8 mm | MA; también ST para piezas vaciadas |
| Pared de 0,3 / 0,5 / 0,75 mm | No se llena y se deforma / se llena, deformada / bien | FL-d, p. 7, con el mismo anillo fundido tres veces |
| Adornos | ≥ 0,5 mm, y que se solapen 0,15 mm | ST, p. 2 |
| Huecos | ≥ 0,4 mm; no más hondos que el doble de su ancho | ST, p. 2 y 7 |
| Garra, piedra de 2,5 mm / de 8 mm | Ø 0,7 mm / Ø 1 mm | Ejemplo de FL-d, p. 10 |
| Garra de piedra pequeña en hilera | ≥ 0,45 mm / ≥ 0,5 mm | ST, p. 4 / FL-d |
| Pared del chatón (aro que rodea la piedra) | ≥ 0,45 mm | ST, p. 5 |
| Pared del carril, según la piedra | 0,50 mm (< 1,8) · 0,65 (1,8–2,5) · 0,80 (> 2,5) | ST, p. 6 |
| Entre piedras de una hilera | ≥ 0,15 mm de borde a borde | ST, p. 4 |
| Entre piedras enrasadas en el metal | 0,35 / 0,45 / 0,50 mm, según tamaño | ST, p. 7 |
| De la punta de la piedra al dedo | ≥ 0,5 mm | ST, p. 2 |
| Inclinación para que el yeso aguante | Unos 5° en garras y paredes | FL-d, p. 12 |
| Letras en relieve / hundidas | 0,3 mm de trazo y ≤ 0,6 de alto / 0,3 de trazo y hondas hasta el doble | ST, p. 9 |
| Metal que se va en el acabado | Hasta 0,2 mm (ST, p. 2) · 0,1–0,15 mm (MA) | — |

**Las fuentes no se ponen de acuerdo, y eso es justo la lección.** ¿Cuánto se puede cortar una garra para asentar la piedra? Stuller: no más del 25 %.
[GIA](https://www.gia.edu/articles/bench-tip-avoid-stone-loss-with-quality-assurance-benchmarks): del 40 al 50 %.
[JCK](https://www.jckonline.com/magazine-article/practical-stone-setting-part-v-beginning-prong-setting/): menos de la mitad. Un programa que trajera «el número» estaría eligiendo por el joyero sin decírselo.

GIA da además lo que debe cumplir una garra **terminada** en un brillante redondo: inclinada 70–80°, cubriendo del 33 al 50 % de la corona y con una altura del 75–85 % de
la que tiene la tabla. Sirve para dibujar cómo quedará. **Ojo:** en el modelo la garra va más larga y recta; doblarla y recortarla es trabajo del engastador.

### 1.3 El encogimiento

- Al fundir oro o plata, del orden del **1 al 2 %** en medida ([GetJewelDesigns](https://getjeweldesigns.com/blog/casting-shrinkage-from-cad-to-finished-piece) [F]); para oro de 22 k, del 1,8 al 2,2 %
  ([Finnies](https://www.finnies.com/pages/lost-wax-casting-and-fabrication-pathways-for-22k-gold-process-flows-tolerances-and-finishing-precision) [F]). El platino, más.
- Si hay molde de goma por medio, otro 1–3 % [F]. En los foros se leen cifras del 5 al 8 %: mezclan las dos cosas.
- La única cifra buena es la que mide el taller: fundir una pieza, medirla y apuntarla.

**Tres reglas para no liarla:**
1. Se agranda dividiendo, no sumando: para que un 2 % de encogimiento dé perímetro 54, el modelo mide 54 ÷ 0,98 = **55,1 mm**.
2. El pulido va **al revés por dentro que por fuera**: quitar metal del interior agranda la talla; quitarlo de fuera adelgaza.
3. El encogimiento de la **resina** es de la impresora y lo aplica Impresión 3D. El de la **fundición** es de aquí. Se ven por separado, cada uno con su dueño, y ninguno se
   aplica dos veces (igual que en `docs/impresion3d_studio_arquitectura.md` §5.8).

### 1.4 Tallas de anillo

La talla se guarda **siempre como perímetro interior en milímetros**, que es lo que usa la norma ISO 8653; las demás son maneras de leerla. Fórmulas de
[Wikipedia](https://en.wikipedia.org/wiki/Ring_size); la norma no se ha podido leer.

- España, Italia y Suiza: perímetro − 40. Muchas tiendas europeas: el perímetro tal cual.
- Estados Unidos: diámetro = 11,63 + 0,8128 × talla.
- Reino Unido: la C es 40 mm y cada letra suma 1,25 mm.

| Perímetro | España | Diámetro | EE. UU. | Reino Unido |
|---|---|---|---|---|
| 48 mm | 8 | 15,28 mm | 4½ | entre I e I½ |
| 52 mm | 12 | 16,55 mm | 6 | L½ |
| 54 mm | 14 | 17,19 mm | 6¾ – 7 | N |
| 56 mm | 16 | 17,83 mm | 7½ – 7¾ | entre O½ y P |
| 60 mm | 20 | 19,10 mm | 9¼ | S |

Calculado con esas fórmulas. Las tablas de las tiendas se mueven media talla: hay quien da N½ para la de 54. Se escribirá la medida en mm junto a la talla, **y en la ficha del taller manda
la de mm**. Un aro ancho aprieta más: el taller puede poner su corrección; de fábrica, ninguna.

### 1.5 El peso

Volumen × densidad. Densidades teóricas de la tabla de [Mettler Toledo](https://www.flume.de/media/4b/38/62/1671071625/pimFile_0000006262.pdf), que avisa de que la joya
acabada suele dar algo menos:

| Metal | g/cm³ | El solitario de prueba (226 mm³) [M] |
|---|---|---|
| Plata 925 | 10,40 | 2,3 g |
| Oro 14 k (585) | 12,9 – 14,4 | 2,9 – 3,3 g |
| Oro 18 k (750) | 14,8 – 16,1 | 3,4 – 3,6 g |
| Platino 950 | 19,8 – 20,9 | 4,5 – 4,7 g |

El mismo anillo pesa casi el doble en platino que en plata. Dentro del mismo «18 k» hay casi un 9 % entre aleaciones: **manda la ficha de la aleación del taller**. La talla también cuenta: el aro
de prueba pasa de 181 a 223 mm³ entre la 8 y la 20 [M], así que el precio se da **para una talla**.

### 1.6 Ley, contraste, níquel y baños

- En España, el oro se vende con ley 999, 916, 750, 585 o 375; la plata, 999, 925 u 800; el platino, 999, 950, 900 u 850
  ([Ley 17/1985](https://www.boe.es/buscar/pdf/1985/BOE-A-1985-12768-consolidado.pdf), art. 9). El punzón de garantía lo pone un laboratorio autorizado. PhootFlow reserva el sitio de los punzones y nada más.
- **Níquel:** en la Unión Europea hay un límite de lo que puede soltar la joya en contacto con la piel, más estricto en pendientes
  ([entrada 27 de REACH](https://webgate.ec.europa.eu/reqs2/public/v2/requirement/auxi/eu/32006R1907_cherest_annex_17_nickel_27.pdf)). Si la aleación del taller lleva níquel, se avisa y se remite a su proveedor.
- **Baños:** rodio en anillos, alrededor de 0,75–1 micra según guías de tiendas [F]. «Vermeil», en Estados Unidos, exige plata de ley con 2,5 micras de oro
  ([16 CFR 23.4](https://www.law.cornell.edu/cfr/text/16/23.4)). El baño es una línea de la ficha: no cambia la geometría.

---

## 2. Qué hay ya y qué falta en cada motor

### 2.1 Dos ensayos de hoy

Con el motor de FORMS llamado directamente y RENDER, en una carpeta temporal; **no ha pasado por la ventana ni por las recetas de FORMS**.

| [M] | Solitario: aro, 6 garras, piedra de 6,5 mm | Hilera: 36 piedras de 1,3 mm, 72 garras |
|---|---|---|
| Hacer el sólido, con sus asientos | 0,4 s, válido | 1,4 s, válido |
| Pasarlo a triángulos (a 0,01 mm) | 0,6 s; 33.000 triángulos; volumen a un 0,2 % | 2,4 s; 63.000 |
| Imagen de 1200 × 1500 | 4 s | 10 s |
| Imagen de 2400 × 3000 | 4 s | 6 s |

(La primera imagen de cada anillo incluye prepararlo.) Un brillante de 6,5 mm dibujado con 57 facetas y las proporciones clásicas da 1,02 quilates calculados, lo que se espera de esa medida.

### 2.2 Motor por motor

| Motor | Ya sirve [C] | Falta |
|---|---|---|
| **FORMS** | Croquis exacto, extrusión, revolución, redondeo, vaciado, repetir en círculo, unir y restar cuerpos, medidas con nombre y cuentas; deshacer y versiones. Un anillo sería una receta normal, que se abre y se retoca en FORMS | **Aro de sección variable** (no hay barrido ni unión de secciones). Texto en la curva interior. Cuerpos de referencia: la piedra corta su asiento, pero **no es metal ni pesa como metal** |
| **Precisión** | El croquis trabaja a 0,000001 mm; las recetas salen a STL a 0,02 mm. El plano cercano que cortaba por debajo de 5 mm **está resuelto** en la cámara de los visores 3D (`render3d/views.py`) | Probar en la ventana redondeos de 0,1 mm, imán y asas con piezas de 1 mm. Exportar a 0,01 mm, a elegir |
| **Peso** | `forms/mass.py`: volumen exacto × densidad con fuente; si falta la densidad, no se inventa. Hay ficha de oro de 24 k y de 18 k, plata y platino **puros** | Plata 925, platino 950, 14 k, blanco y rosa con ficha propia; peso de las piedras en quilates; precio; las tres versiones |
| **SCULPT** | Traer mallas, relieves y figuras, exportar comprobando | Unir figura y aro en un solo cuerpo de fundición (`sculpt/remesh.skin` o Manifold): fase 6 |
| **VECTOR** | Dibujo que se convierte en croquis enlazado: sello, logo, perfil de aro propio | Nada para empezar |
| **RENDER** | Oro amarillo, rosa y blanco, plata, platino, diamante, rubí, zafiro, esmeralda; luz «Joyería», arena y fondo; giro en vídeo; cola. **Las piedras talladas refractan**, con hasta 64 facetas | §2.3 |
| **ENGRAVING** | Pieza cilíndrica desarrollada, láser | Grabar el interior ya fundido, con láser: FL-d lo prefiere para letra pequeña |
| **PRODUCT, FLOW** | Ficha y tienda; catálogo combinando datos | Plantilla de ficha de joya |
| **Roscas** | `forms/threads.py` | Solo para cierres de pendiente; no es prioritario |

En `workspaces/catalog.py`, `jewelry` está **planificado** y pide Graphics, Vector y Studio: es de antes de existir el 3D. Hay que cambiarlo a FORMS, SCULPT y RENDER (D-201).
Nuestro documento 3D (§6.14 y §6.17, «Final») todavía dice que las gemas no refractan: se quedó atrás, el código ya lo hace.

### 2.3 Las piedras en RENDER: qué falta para que parezcan de verdad

| Falta | Qué se nota | Coste estimado |
|---|---|---|
| **La piedra no ve las garras ni el aro**; solo luces, fondo y entorno | Demasiado «limpia»; en la real se ve metal dentro | Medio. Pintar antes el entorno desde el centro de la piedra: dentro del motor que tenemos |
| **El metal no refleja la piedra ni a sí mismo** | Oro con zonas negras; en el ensayo se ve en las garras | Medio, con la misma idea; exacto solo con un motor de rayos |
| **Arcoíris igual para todas.** Hoy sale de una regla general | Al diamante le da más del que tiene: 0,062 frente al [0,044](https://www.gemsociety.org/article/gemstone-dispersion/) real | Pequeño: un dato por piedra |
| **Más de 64 facetas** | Algunas tallas no refractarían | Pequeño; hay que medir la velocidad |
| Cabujones y perlas | Lo curvo no usa el camino de las facetas | Perla: pequeño. Cabujón transparente: medio |
| Manchas de luz de la piedra sobre la mesa | Solo en foto de catálogo | Alto: motor de rayos (D-186) |

**Recomendación:** hacer los tres primeros en `render3d`, porque también los gana PRODUCT, y **dejar la decisión de Blender o LuxCore para después de ver el resultado**. Este espacio no
trae motor propio. `render3d` tiene su sesión: se le pide, no se toca desde aquí.

---

## 3. Biblioteca de partida

Todo es **una receta con medidas**, no un modelo cerrado: cambias la talla o la piedra y el anillo se rehace.

### 3.1 Aros

| Tipo | Medidas propias | Fase |
|---|---|---|
| Media caña, plano, plano con cantos suaves, media caña por dentro y por fuera (cómodo) | Ancho, grosor, radio de cantos | 1 |
| Que se afina hacia abajo o hacia arriba | Ancho y grosor arriba y abajo | 2 |
| Alianza con grabado; sello | Texto; forma y tamaño de la cara | 2 |
| Media alianza y alianza completa de piedras | Piedra, cuántas, separación | 3 |
| Abierto, cruzado, doble, trenzado | Las suyas | 4 |
| Perfil propio | Un dibujo de VECTOR | 2 |

### 3.2 Engastes

| Tipo | Medidas propias | Fase |
|---|---|---|
| **Garras** (4 o 6), con uno o dos aros de galería | Diámetro, inclinación, alto de más, corte del asiento | 1 |
| Chatón (la piedra rodeada de metal) | Pared, alto, inclinación | 2 |
| Halo alrededor de la central | Tamaño y número de piedras | 3 |
| Garras compartidas, hilera con granos | Separación, garra, pared | 3 |
| Carril | Pared según piedra, ancho del canal | 3 |
| Enrasado en el metal | Separación, fondo | 3 |
| Pavé en varias filas, sobre superficie curva | Reparto, zona | 5 |

Cada engaste trae tres cosas: **metal que suma**, **hueco que resta** (asiento y salida de luz por detrás) y **la piedra**. Con eso se cambia de engaste sin rehacer el aro.

### 3.3 Piedras

| Talla | Medidas | Fase |
|---|---|---|
| Brillante redondo (57 facetas) | Diámetro; tabla, ángulos de corona y culata, filetín | 1 |
| Princesa, esmeralda, oval, cojín | Largo, ancho, fondo | 2 |
| Pera, marquesa, corazón, baguette, trapecio | Largo, ancho, fondo | 3 |
| Cabujón y perla | Diámetro, alto | 3 |

- De partida, las proporciones [clásicas de Tolkowsky](https://en.wikipedia.org/wiki/Brilliant_(gemstone_cut)) (tabla 53 %, corona 16,2 % y culata 43,1 % del diámetro: unos 34,5° y 40,75°), todas editables. **Si la piedra ya está comprada, mandan sus medidas reales.**
- Materiales: diamante, zafiro, rubí, esmeralda, aguamarina, topacio, amatista, granate, espinela, tanzanita, turmalina, peridoto, circonita y moissanita. Índice y densidad, de las
  tablas de la International Gem Society ([índice](https://gemsociety.org/article/table-refractive-index-double-refraction-gems), [densidad](https://www.gemsociety.org/article/select-gems-ordered-density/)); lo que falte, vacío.
- Quilates = volumen × densidad ÷ 0,2 g ([un quilate son 200 mg](https://en.wikipedia.org/wiki/Carat_(mass))). Pone «calculado», nunca «certificado».
- «Natural», «de laboratorio» o «imitación» lo escribe el usuario. PhootFlow no lo deduce ni lo rellena.

### 3.4 De quién es cada cosa

| Qué | Quién | Licencia |
|---|---|---|
| Aros, engastes, piedras, plantillas de ficha | **Nosotros**, por cálculo | Nuestra. Las formas tradicionales y sus proporciones se dibujan desde cero |
| Tallas de piedra con marca registrada o diseño protegido | No se incluyen | — |
| Modelos que traiga el usuario | El usuario, por LIBRARY, con su licencia anotada | La suya. Sin licencia conocida, solo uso privado, como ya hace LIBRARY |
| [JewelCraft](https://github.com/mrachinskiy/jewelcraft) (Blender) | Solo se estudia | GPL-3.0: ni código ni sus piedras |
| Manifold, si hace falta para unir aro y figura | Biblioteca, 1,2 MB | Apache-2.0. Ya estudiada en el documento 3D; pide permiso antes |
| Fotos 360° de estudio | Las nuestras, calculadas | Alguna de fuera: solo de uso libre, comprobada y con permiso de David |

**Hoy no se ha descargado nada para el programa, y la fase 1 no necesita nada de fuera** más allá del motor de sólidos, que FORMS ya descarga.

---

## 4. Avisos antes de fabricar

Cada aviso dice qué pasa, dónde, por qué importa, **de quién es el límite** y qué se puede hacer; y lleva al sitio. Se miran en la versión que toca.

| Aviso | Sobre qué versión | Fase |
|---|---|---|
| Aro, pared o garra por debajo del mínimo | Terminada **y** fundida | 1 |
| El asiento corta demasiada garra | Terminada | 1 |
| La punta de la piedra asoma al dedo | Terminada | 1 |
| La garra no llega a la piedra, o no la cubre lo bastante | Terminada | 1 |
| Piedra que toca a otra, o piedra que se mete en el metal más que su asiento | Terminada | 1, y 3 para hileras |
| Hueco tan estrecho que el yeso no aguanta, o demasiado hondo | Modelo para imprimir | 1 |
| Trozo suelto, malla abierta | Modelo para imprimir | 1 |
| Bulto macizo: conviene vaciar o hablar con el fundidor | Fundida | 2 |
| Grueso–fino–grueso desde el bebedero | Fundida | 5 |
| Letra o relieve que se perderá al pulir | Terminada | 2 |
| Falta un dato del taller | — | 1 |

- **Dos colores:** rojo, «así no sale»; ámbar, «pregunta al taller». Se puede seguir con un ámbar, y queda escrito en la ficha.
- En la fase 1 se comprueba con las **medidas de la receta**, que son exactas. Para piezas libres hace falta medir el grosor punto a punto, en la fase 2. Esa medida también la necesita
  Impresión 3D: **se hace una vez**, junto a `sculpt/remesh.py`, donde aquel plan ya la sitúa.

### El perfil del taller

Una ficha por taller, con el método de ENGRAVING: **lo que no se sabe, vacío**. Camino (directo de resina, o con molde), aleaciones con densidad y precio, encogimiento por aleación, metal que se va por fuera y por
dentro, mínimos, corte del asiento, merma, tarifas. Cada dato lleva quién lo dio y cuándo. Se puede partir de las referencias de §1.2 con un botón que **las copia con el nombre
de su fuente** y las deja marcadas «sin confirmar por tu taller».

---

## 5. Lo que sale

**Para la impresora de cera.** La versión 3, cerrada y en un solo cuerpo, en STL o 3MF, escrita y vuelta a leer. Stuller, por ejemplo, prefiere 3DM de Rhino, pero acepta STL; pide que se
manden también **las piedras o sus medidas**. Por eso va aparte un archivo con las piedras y la lista. El 3DM no está previsto.

**Quién hace qué con Impresión 3D.** Joyería entrega la pieza enlazada, con su nota «para fundir: no vaciar por tu cuenta» y con la cara buena marcada. **Orientar, soportes, encogimiento de la
resina, cuba y laminado son de aquel espacio**, y no se repiten aquí. Sin él, se guarda el STL y se abre en el programa de siempre. El árbol tampoco es la cuba: la cuba reparte piezas para imprimir;
el árbol las junta para fundir, y normalmente lo monta el fundidor. Aquí solo se propone dónde va el bebedero, y se puede quitar.

**Peso y coste.** Una tabla con los metales del taller, uno al lado de otro:

| Línea | De dónde sale |
|---|---|
| Peso terminado y peso fundido | Versiones 1 y 2 |
| Metal que hay que fundir | Fundido + bebedero + merma del taller |
| Metal, a precio por gramo | Lo escribe el usuario, **con su fecha**. No se mira la cotización en internet |
| Piedras | Cantidad × medida × precio del usuario |
| Trabajo: fundir, repasar, engastar por piedra, pulir, baño, contraste | Tarifas del taller |

Lo que falte se nombra, y el total pone «parcial». El precio de venta no se sugiere.

**Dos fichas, y no son la misma.**

| Ficha del taller | Ficha del cliente |
|---|---|
| Talla en mm y en su sistema, vistas acotadas, sección del aro | Imágenes, vídeo de giro |
| Metal, ley, acabado, baño | Metal, ley y piedras, en llano |
| Lista de piedras con medida y engaste | Talla y peso **aproximado** |
| Las tres versiones, con lo aplicado: encogimiento y pulido | Precio, si el usuario lo escribe |
| Avisos en ámbar aceptados y por quién | Nada de costes ni avisos internos |
| Huella del archivo: qué versión se mandó a fundir | «Imagen de diseño: la pieza real puede variar» |

La del cliente sale por el camino común (Compartir, propuestas y aprobación). Si cambia el diseño después de aprobarlo, avisa.

---

## 6. Cómo se montaría

- **El proyecto** (`.pfjewel`, con el almacén común) guarda las elecciones: tipo, talla, piedra, engaste, metal y taller. De ahí sale una **receta normal de FORMS** con medidas con nombre.
  «Abrir en FORMS» permite hacer lo que el generador no hace. Lo retocado allí no lo pisa el generador: avisa y enseña el cambio.
- Paquete `jewelry/`, sin ventanas: tallas, piedras, engastes, aros, taller, las tres versiones, avisos, coste y ficha. Nada de motores propios.
- Las piezas nuevas van a **su** motor, para todos: aro de sección variable, a FORMS; grosor punto a punto, junto a SCULPT; gemas, a `render3d`; metales, a la biblioteca común.
- **Pulir no es «encoger» la pieza:** un desplazamiento exacto de todas las caras puede fallar en garras pequeñas. La versión 2 se calcula cambiando las medidas de la receta (grosores, garras, radio interior), que siempre
  se puede; lo libre, más adelante y con la medida punto a punto.
- Derechos: añadido de 3D Design e incluido en COMPLETE (D-194). El alta comercial, cuando exista.

---

## 7. Fases

| Fase | Al acabarla puedes… | Se da por buena si… |
|---|---|---|
| **1a. Un solitario, las cuentas** (sin ventana; se puede empezar ya, D-352) | Pedir un aro liso + 4 o 6 garras + brillante, en cualquier talla y metal, y sacar las tres versiones, peso, avisos, archivo, ficha y foto | Tallas de la 6 a la 30 y piedras de 3 a 10 mm sin un sólido roto; perímetro a ±0,01 mm; cada aviso salta con su fallo hecho a propósito y no sin él; ningún encogimiento sin dato |
| **1b. Su ventana** (espera a la lámina) | Hacerlo todo con reguladores, viéndolo | Alguien que no sabe 3D saca un anillo sin ayuda. **Y se funde uno de verdad**: se mide, se pesa y se compara |
| **2. Más anillos** | Chatón, aros que se afinan, sello, alianza, grabado; princesa, esmeralda, oval y cojín; mapa de grosor | Lo mismo, con cada pieza nueva |
| **3. Hileras** | Garras compartidas, granos, carril, enrasado, halo; el resto de piedras | 60 piedras: cambiar la talla en menos de 5 s |
| **4. Fotos** | La misma joya en todos sus metales y piedras de una vez, macro, giro, escenas; piedra y metal que se ven entre sí | David la compara con una foto real. **Aquí se decide si hace falta el motor de rayos** |
| **5. Taller** | Bebedero propuesto, pedidos de varias piezas, pavé libre, comparar presupuestos | Lo revisa un fundidor |
| **6. Más joyas** | Colgantes, pendientes, pulseras; figuras de SCULPT con aro exacto | Una pieza de cada |

**Hecho el 24/12, sin ventana** (paquete `jewelry/`): tallas en cinco sistemas; piedras (brillante, oval, esmeralda, baguette, cabujón) con quilates; metales y peso como
margen; anillo en receta de FORMS con tres perfiles de aro y garras (4, 6 u 8) o chatón para brillante redondo; avisos contra los límites que dé el taller. Comprobado con el motor real:
85 anillos entre las tallas 6 y 30 y piedras de 3 a 10 mm, todos válidos y de una pieza; el hueco mide su talla a ±0,01 mm; STL, 3MF y STEP se vuelven a leer igual. Rehacer uno
tarda de 1 a 12 segundos: para la ventana hay que acelerarlo.

**El solitario, de principio a fin** (D-355, también sin ventana): proyecto `.pfjewel`; taller con los huecos vacíos y, si se pide, referencias de una fuente «sin confirmar» (`shop`);
terminada → fundida → para imprimir (`versions`: pulido, garras rectas y largas, encogimiento del metal una sola vez); peso y coste con el precio que escriba el usuario (`cost`); STL y 3MF
que se vuelven a leer y medir (`make`); ficha del taller y del cliente en PDF, distintas (`sheet`). 57 anillos más, terminados y fundidos, entre 46 y 70 mm y piedras de 3 a 10 mm: todos
salen. Con piedras pequeñas el motor a veces no une el engaste a la primera; `make` lo hunde unas décimas más en el aro y lo repite. Las dos versiones juntas tardan 10 segundos de media y 42
en el peor caso. **En RENDER**, la piedra ya refracta el metal que la sujeta y ese metal la refleja (`look_around`, solo en la imagen acabada; en la vista de trabajo no): +0,1 a 0,4 s por
imagen de 900 × 1000, y sin piedra tallada la imagen es idéntica. **Falta:** la pieza de prueba fundida (JY-1), otras tallas en el anillo, las ventanas y que pasen por la versión gratuita al exportar.

**La ventana, primera parte** (D-358, 24/12; `jewelry/view.py`, espacio en desarrollo): galería de 10 anillos, Diseño, «Una joya, tres medidas», Revisar con «Ir al sitio», Mi taller y números
orientativos. Lo que se mueve con los mandos es un dibujo aparte (`quick`, 3 a 22 ms, a menos de 0,02 mm del sólido de verdad); el sólido, el peso y si la pieza sale entera los calcula el motor en
otro hilo (`worker`) y en su proceso, y la ventana no lo espera. Arreglar un aviso cambia solo su medida (`fixes`); dejarlo a sabiendas se guarda con su valor y vuelve si la medida cambia
(`doc["accepted"]`). El primer dato que se escribe crea el taller; ninguno viene puesto. `python tools/crear_fichas_joyeria.py` rehace los dibujos de las tarjetas.

**La ventana, segunda parte** (D-366 y D-368, 24/12). *Piedras* (`stones_page`): 14 piedras, vista de lado con cotas y «La tengo comprada» (sus medidas mandan, `doc["stone_own"]`); oval,
esmeralda, baguette y cabujón se ven pero no se eligen: aún no tienen engaste. *Peso y coste* (`cost_page`): hasta 6 metales lado a lado (`doc["compare"]`), lo que falta se escribe en su celda y
el total dice «Incompleto»; «En qué se va el dinero», con el precio del gramo y su día (a los 7 días, aviso). *Fotos* (`photos` sin ventana + `photos_page`): metales × piedras, de cerca y la vuelta
en MP4, todas con «Imagen de diseño»; un hilo aparte con un solo pintor (≈6 s por foto web, ≈15 s por segundo de vídeo en el PC de David). *Entregar* (`deliver_page`): 3MF o STL ya agrandado, ficha del
taller y ficha del cliente vistas antes de guardarlas (`sheet` sin ruta da las páginas en imágenes), los tres juntos, y «Enviar para que lo apruebe…» por `module_share_ui`. Lo entregado se
apunta con su huella y Ctrl+Z no lo borra. La ficha solo ofrece fotos del anillo tal como está (`photos.album`). **Sin hacer:** «Brillo de la piedra» (pide un mando nuevo en RENDER), los demás
engastes, varias piedras y la pieza de prueba fundida (JY-1).

**Mucho render, desde el primer día:** la fase 1 ya saca su foto con lo que hay. Los tres arreglos de las gemas (§2.3) no dependen de Joyería: si la sesión de RENDER está libre, pueden ir
**a la vez que la 1a** y adelantar la fase 4.

**Los tres riesgos de la fase 1.** Que los redondeos pequeños fallen donde la garra toca el aro (plan: cada engaste trae sus uniones ya dibujadas y no depende de redondear al final). Que
el generador y FORMS se pisen. Y que nadie funda la pieza de prueba: sin eso no sabremos si las cuentas valen.

---

## 8. Pantallas que hay que dibujar

Recorrido arriba: **Diseño · Piedras · Revisar · Peso y coste · Fotos · Entregar**.

1. **Elegir por dónde empezar:** galería de anillos con imagen, no una lista.
2. **Diseño**, la principal: el anillo grande; al lado, aro, engaste, piedra, talla y metal, con dibujo de cada opción. Interruptor **Terminada · Fundida · Para imprimir**, con lo que cambia pintado encima.
3. **Piedras:** talla, medidas, material, quilates calculados, lista.
4. **Revisar:** la pieza coloreada, los avisos con «Ir al sitio» y, en cada uno, el dibujo de por qué importa. Es donde se **enseña cómo se fabrica**.
5. **Mi taller:** los huecos por rellenar, quién dio cada dato, «sin confirmar».
6. **Peso y coste:** metales lado a lado.
7. **Fotos:** variantes en una tira.
8. **Las dos fichas**, taller y cliente.

Primero, la 2, la 4 y la 5: con ellas se ve si la idea funciona. Falta también una guía de Academy, «Del dibujo al dedo», con los diez pasos de §1.1.

---

## 9. Decisiones para David

De JY-2 a JY-8, aprobadas por David como se recomendaban (D-355, 24/12). JY-1, sin contestar.

| # | Pregunta | Recomiendo |
|---|---|---|
| **JY-1** | ¿Con qué taller o fundidor hacemos la pieza de prueba? | Uno cercano que acepte archivos. En **plata**: barata, y enseña lo mismo sobre encogimiento y pulido |
| **JY-2** | ¿Aceptas las tres versiones (terminada, fundida, para imprimir)? | **Sí.** Es lo que evita el error más caro: aplicar el encogimiento dos veces, o ninguna |
| **JY-3** | Los mínimos, ¿vacíos o con referencias? | **Vacíos, con un botón** que copia las de una fuente con su nombre y «sin confirmar por tu taller» |
| **JY-4** | ¿Primer anillo? | **Solitario de garras con brillante.** Toca todo el recorrido. Una alianza lisa sería más fácil, pero no prueba el engaste ni la piedra |
| **JY-5** | ¿Mejoramos las gemas en nuestro RENDER antes de probar Blender o LuxCore? | **Sí**: arreglos medidos, sin instalar nada. Luego se decide con las imágenes delante |
| **JY-6** | ¿Precio del metal desde internet? | **No.** Lo escribe el usuario con su fecha: cada taller compra a su precio |
| **JY-7** | ¿Dibuja Diseño ya las pantallas 2, 4 y 5? | **Sí**, mientras se hacen las cuentas de la 1a |
| **JY-8** | Nombre del espacio | **«Joyería»** en pantalla; el identificador interno sigue siendo `jewelry` |

---

## 10. Sin comprobar

- **Nada se ha fundido ni impreso.** Los ensayos de §2.1 son de geometría, tiempo e imagen; no dicen si la pieza se puede engastar.
- Ningún joyero ha revisado este plan. Convendría que lo hiciera uno antes de la fase 1b.
- No se ha podido leer la norma ISO 8653 ni las guías de Materialise para plata. La de Stuller es una copia sin fecha: puede haber otra más nueva.
- El encogimiento sale de blogs y foros, que se contradicen: por eso no va de fábrica.
- El arcoíris propio de cada piedra solo está confirmado en el diamante. Para las demás hay que buscar una fuente que se pueda abrir.
- Los límites de plomo y cadmio, y lo que debe decir una factura o etiqueta de joyería en España: a la lista del abogado.

---

## 11. Ida y vuelta con FORMS y SCULPT (D-370, D-373)

Escrito antes de programarlo: qué se conserva en cada viaje y qué no. La regla: **lo hecho a mano no se pierde nunca y, desde que lo hay, manda**.

| Viaje | Qué va | Qué se conserva | Qué se pierde, y se dice |
|---|---|---|---|
| **Joyería → FORMS** | La joya terminada como receta: cada medida con su nombre, y las gemas a la vista (no son metal ni pesan) | Todo. Es una pieza normal de FORMS, enlazada a esta joya | Nada. Antes se guarda la versión «Antes de FORMS» |
| **FORMS → Joyería** | La receta con lo añadido | Las medidas con nombre vuelven a los mandos de Joyería. Lo demás («encima») se guarda tal cual: gemas engastadas, agujeros, volúmenes | Nada. Si allí se cambió por dentro una operación nuestra, las garras ya no se pueden dejar rectas solas para fundir: se avisa |
| **→ SCULPT** | La joya hecha malla fina, con las gemas, sus engastes y el hueco del dedo bloqueados | La receta de FORMS no se toca | Al esculpir se trabaja con triángulos, no con medidas |
| **SCULPT → Joyería** | Solo **el relieve**: cuánto se ha movido cada punto respecto a la joya | Se guarda aparte y se pone encima de la receta cada vez. Lo movido en una zona bloqueada no vuelve, y se dice | El relieve no se puede cambiar con medidas |
| **SCULPT → FORMS** | **No existe como sólido exacto.** Una malla esculpida no vuelve a ser una pieza con caras y cotas | En FORMS se sigue con la receta de debajo; el relieve se vuelve a poner encima al regresar | Si el aro cambia debajo, el relieve puede dejar de encajar: se mide y se avisa |

**Cómo se guarda.** `ring["hand"]["form"]` = solo la diferencia con nuestra receta (operaciones añadidas, medidas y pasos cambiados), dentro del propio anillo. `ring["hand"]["relief"]` = la
huella del relieve, que va aparte en `joyeria\manos\<huella>.npz`: nunca se pisa ni se borra, y por eso vale a la vez para la joya de ahora, sus versiones y sus copias.
Una joya llevada a otro PC no lleva ese archivo: allí lo dice. `doc["away"]` = la pieza de FORMS y la figura de SCULPT de esta joya; si se cierra a medias, se ofrece traer lo hecho. `ring["extra"]` son las gemas engastadas en FORMS, en su sitio.

**Cambiar algo después.** Lo de encima se separa de la receta nuestra (las operaciones que no son del anillo generado) y se pone sobre otra base: otra talla, otro ancho, o la versión fundida.
Las referencias a caras se pasan de una a otra por el nombre de cada operación. Metal y color de las gemas no cambian la forma. La talla adapta solo el aro; las gemas y sus
engastes no se escalan y el relieve se estira con el aro. Ancho, grosor y engastes preguntan antes y hacen una versión nueva, sin el relieve.

**Las tres versiones con algo hecho a mano.** Lo que se añadió en FORMS se pone también sobre la fundida, y las gemas engastadas allí llevan su metal de más. El relieve va encima de las dos.
Peso, avisos y archivos salen de esa forma final. Lo que no se puede saber (si se llenará bien al fundir, si los granos aguantarán) se dice como «no se puede comprobar».

**Engastar en FORMS** es una operación más de su receta (`forms.gems`): una cara, un punto, cuántas, de qué tamaño a cuál, el hueco y cómo se sujetan. Se cambia y se deshace como las demás.

---

## 12. Colgantes, pendientes y pulseras (lámina Joyeria5, D-383)

**Una pieza principal y sus piezas sueltas.** `jewelry/pieces.py` describe 16 bases: seis de colgante, cinco de pendiente y cinco de pulsera. La principal lleva la piedra, se
sigue en FORMS y en SCULPT y se graba. Las sueltas (asa, gancho, eslabones) se funden aparte y las une el taller. Los cierres se compran: no se funden ni entran en los archivos para
imprimir; lo que pesan y cuestan lo escribe el usuario. Un proyecto sin `kind` sigue siendo un anillo y no cambia.

**Los mismos seis pasos.** Las recetas, la versión fundida, el peso, los avisos y la ficha son los del anillo. `quick_pieces` da el dibujo rápido y `checks_pieces` lo que solo pasa en
estas piezas: si el colgante cuelga recto, si la cadena pasa por el asa, si el gancho o el aro cabe en la oreja, si la mano entra en la pulsera.

**Base lisa.** Cada tipo tiene una («Lisa») para diseñar desde cero entre FORMS y SCULPT. Va y vuelve como el anillo (§11), también cambiando después la medida.

**Grabar.** Es el relieve común de FORMS (`forms/relief.py`), una operación más de la receta: «Seguir a mano › Grabar un nombre o un dibujo…». En la versión fundida se hunde de más lo
que se llevará el pulido. Se avisa si deja menos metal del mínimo del taller (o, sin ese dato, se dice «sin comprobar») y si se sale de la pieza.

**Verla puesta** (`jewelry/worn.py`, dentro de Fotos). El cuerpo común de PhootFlow (`body3d`, MakeHuman, CC0) en gris y con camiseta; si no está en el equipo se ofrece bajarlo, 45 MB,
y nunca se baja solo. La joya va a su tamaño, con lo hecho en FORMS y SCULPT. La cadena cae por su peso con el largo elegido (error por debajo del 3 %) y el colgante se apoya en el
pecho. El brazo se ajusta a la muñeca de la joya; en eslabones y placa sale hasta un 8 % más fino, porque la cadena dibujada no se amolda, y la pantalla lo dice. Se ve una joya cada
vez, no un conjunto, y los anillos aún no se ponen.

**Sin comprobar:** no se ha fundido, impreso ni llevado puesta ninguna, y nadie del oficio ha revisado las medidas de partida.
