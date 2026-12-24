# Impresión 3D: plan del espacio de trabajo

Plan para aprobar, sin código (24/12/2026). Desarrolla D-202, D-349 y D-352. Las fuentes de internet se leyeron ese día; **[C]** = leído
en el código de PhootFlow; **⚖** = va a la lista del abogado (§3.4).

## Lo que tienes que saber (una página)

**Qué es.** El sitio donde una pieza de FORMS, de SCULPT o descargada pasa de «dibujo» a «lista para imprimir»: se revisa, se
ahorra material, se orienta, se coloca con otras en la bandeja o en la cuba y se ve cómo quedaría.

**Dos mundos distintos.** Una impresora de **filamento** dibuja la pieza con un hilo de plástico fundido. Una de **resina**
endurece con luz, capa a capa, un líquido que está en una cuba. Casi todo cambia: cómo se ahorra, cómo se apoya y qué puede fallar.

**¿Podemos sustituir al programa de la impresora?** Ese programa se llama *laminador*: corta la pieza en capas y escribe las órdenes.

- **Resina: sí, en parte y por marcas.** Cada capa es una foto en blanco y negro, y eso lo sabemos hacer. El obstáculo es el
  archivo final: hay marcas que lo publican y marcas que lo cierran.
- **Filamento: que no haga falta abrirlo, sí; igualarlo, no.** Los buenos son gratuitos, llevan años de trabajo y muchísimos
  ajustes por impresora. Podemos usar por detrás el que tengas instalado, y que trabajes siempre en PhootFlow.

**Por qué alguien preferiría PhootFlow.** No por laminar mejor, sino porque hoy tiene que diseñar en un programa, exportar,
arreglar en otro y laminar en un tercero. Aquí cambias la pieza y la bandeja se entera; los avisos dicen qué pasa y cómo se
arregla; y todo está en español llano.

**Lo que recomiendo, por este orden:**

1. **Preparar** la pieza y la bandeja, y pasarla al programa que ya tienes. Sirve desde el primer día, con cualquier impresora.
2. **Laminar sin salir de PhootFlow**, con tu programa de filamento trabajando por detrás.
3. **Resina con laminador propio**, empezando por una sola impresora de formato publicado, y probada de verdad.
4. **Filamento propio**: no ahora. Solo si lo anterior se queda corto.

**Cuánto se ahorra, sin exagerar.** Un cubo de 5 cm en PLA, calculado, no medido:

| Cómo se imprime | Material |
|---|---|
| Macizo (casi nadie lo hace así) | 155 g |
| Pared de 1,2 mm y 15 % de relleno (lo corriente) | 41 g |
| Pared de 1,2 mm y 10 % de relleno | 35 g |

En **filamento** el ahorro frente a lo corriente es de este orden (un 16 % aquí), más lo que se quite en soportes al girar bien la
pieza. En **resina** es mucho mayor: ese cubo macizo gasta 125 cm³ y, vaciado con pared de 2 mm, 28 cm³.

**Lo que no haremos al principio.** PhootFlow no se conecta a la impresora ni la arranca: prepara un archivo y tú lo llevas. No
promete resistencia. No dice que una impresora funciona hasta haber impreso con ella.

**Lo que necesito de ti:** nueve decisiones (§8). La más importante: **qué impresora tienes o puedes usar para las pruebas**. Sin una
máquina real se puede hacer la fase 1, pero no dar por buenas las siguientes.

---

## 1. Qué hace hoy un laminador

### 1.1 Filamento y resina

| | Filamento | Resina |
|---|---|---|
| Qué escribe el programa | G-code: recorridos, velocidades, temperaturas | Una imagen por capa y sus tiempos de luz |
| Cómo se ahorra | Paredes justas, relleno bajo, pocos soportes | Vaciar la pieza |
| Riesgo propio | Zonas en el aire, piezas que se despegan, uniones débiles entre capas | Resina atrapada, efecto ventosa, islas sin apoyo, piezas que se sueltan |
| De qué depende el tiempo | De todo el recorrido: cada pieza suma | Sobre todo de la **altura**: con pantalla que ilumina la capa entera, llenar la cuba casi no suma |
| Qué hay que acertar | Temperatura, caudal, velocidad, adherencia | Segundos de luz por capa, según resina e impresora |

### 1.2 Los programas y por qué se eligen

| Programa | Para | Por qué se elige |
|---|---|---|
| [OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer) | Filamento | Pruebas de calibración guiadas, control fino, perfiles de muchas marcas, envío por red |
| [Bambu Studio](https://github.com/bambulab/BambuStudio) | Filamento | Impresoras Bambu; varias bandejas, colocar y orientar solo, soportes en árbol, varios colores, control a distancia |
| [PrusaSlicer](https://github.com/prusa3d/PrusaSlicer) | Filamento y resina SL1 | Impresoras Prusa; base de la que salieron Bambu Studio y, después, Orca |
| [Cura](https://github.com/Ultimaker/Cura) | Filamento | Las guías lo recomiendan para empezar |
| Chitubox | Resina | Escribe los `.ctb`, que son suyos |
| [Lychee](https://lychee.mango3d.io/pricing) | Resina y filamento | Soportes automáticos. Gratis con anuncios al exportar; de pago (9,99 €/mes), entre otras cosas, el vaciado en 3D y pintar soportes |
| [UVtools](https://github.com/sn4k3/UVtools) | Resina, después de laminar | No lamina: busca islas, resina atrapada y ventosas en el archivo ya hecho, y lo repara o convierte |

Las razones salen de lo que anuncia cada proyecto y de [guías de compra](https://makers101.com/best-slicer-for-3d-printing/), que son
opinión: no hay aquí una comparación medida por nosotros.

**Lo que pesa al elegir**, y qué hacemos con cada cosa:

1. *Que mi impresora esté en la lista y salga bien a la primera.* Es lo más caro de igualar: detrás hay años de pruebas con cada máquina. → Aprovechar los
   perfiles que el usuario ya tiene en su programa.
2. *Buenos soportes automáticos.* → En resina, propios (fase 3). En filamento, los de su programa.
3. *Colocar y orientar solo; varias bandejas.* → Fase 1.
4. *Ver las capas, el tiempo y el gasto antes de imprimir.* → Material en la fase 1; capas y tiempo en la 2.
5. *Calibrar.* → Piezas de prueba que se eligen con un clic, como la rejilla de ENGRAVING.
6. *Mandar a la impresora desde el sofá.* → No en estas fases (§6).

**Donde nadie manda:** la pieza sigue siendo editable. En un laminador, si algo está mal, se vuelve al otro programa y se empieza de
nuevo. Aquí «esta pared es fina» puede llevar a la pared en FORMS. Esa es nuestra ventaja, no el motor.

---

## 2. Lo que ya hay en PhootFlow

| Necesidad | Lo que existe [C] | Lo que falta |
|---|---|---|
| Traer piezas | FORMS y SCULPT; `sculpt/bring.py` lee STL, OBJ, GLB, 3MF y PLY, pregunta las unidades y cierra lo abierto; `forms/importer.py`, STEP e IGES (con el motor de FORMS instalado) | Un lector común para el espacio, con los topes de seguridad de `library/models3d.py` |
| Enlace con el original | `render3d/link.py`: piezas y figuras enlazadas que avisan si cambian y se actualizan al pedirlo | Lo mismo hacia una bandeja |
| Malla bien hecha | `forms/export.check`; `sculpt/mesh.py`: cerrada, trozos, asas, triángulos que se atraviesan | Pared fina, hueco cerrado, zona en el aire, isla |
| Vaciar | FORMS: operación «Vaciar» exacta. `sculpt/remesh.py`: dentro o fuera en una rejilla y sacar de ella una piel cerrada (`skin`, `level`) | La distancia a la superficie, para vaciar cualquier malla; relleno interior; agujeros de salida |
| Unir partes de una figura | `sculpt/remesh.skin` puede hacer una sola piel | Decidir cuándo se usa y qué detalle se pierde; Manifold (Apache-2.0) sigue como alternativa |
| Material y peso | `forms/mass.py`; `assets/render3d/materiales.json` trae densidad **con su fuente** de PLA, PETG, ABS, ASA, policarbonato, TPU y nailon | Resinas (las pone el usuario), precio por kilo o litro |
| Colocar | `dtf/sheet.py`: reparto por cajas con separación, giros, candados y obstáculos; ya dice «propuesta». `sculpt/mesh.silhouette`: la sombra de una pieza | Bandeja de medida fija, varias bandejas, encajar por la forma real |
| Piezas para láser | `forms/laser.py`: propuestas con motivo, datos del taller, piezas iguales juntas | No reparte piezas para ahorrar, ni en 2D: se copia la manera de trabajar, no el motor |
| Archivos | `forms/out.py` y `sculpt/export.py` escriben STL y 3MF en mm y **los vuelven a leer** antes de darlos por buenos | Una bandeja con varias piezas y copias en un solo 3MF |
| G-code | `engraving/gcode.py`: un lector independiente comprueba lo escrito; `machine.py`: lo que no se sabe queda vacío; `testgrid.py`: pruebas de material | Es de láser. El de filamento no se parece: se reutiliza el método |
| Programa externo | `engine.dng_converter` busca un programa ya instalado y lo llama | Lo mismo para laminadores |
| Ventana | `render3d/viewer.py`, `workspaces/view_kit.py`, `view_layout.py` (recorrido arriba, tira de piezas, propiedades) y `ProjectStore` | Cama de impresión, corte por capas, colores de aviso |

Dos límites que conviene saber. La rejilla de SCULPT admite 48 millones de cubos: en una cuba grande no da el detalle de una resina,
así que habrá que trabajar por zonas o por capas, **y medirlo antes de prometerlo**. Y SciPy está en el PC de David, pero no en
`requirements.txt`: el plan no cuenta con él.

El espacio aún no está en `workspaces/catalog.py`.

---

## 3. Licencias

### 3.1 Programas y bibliotecas

Leídas en el archivo de licencia de cada repositorio; las seis primeras, en la versión exacta que se indica.

| Proyecto y versión | Licencia | Copiar o traducir su código | Enlazarlo dentro | Llamar al que el usuario ya instaló |
|---|---|---|---|---|
| PrusaSlicer 2.9.8 | AGPL-3.0 | No | No | Sí, como programa aparte ⚖ |
| OrcaSlicer 2.5.4 | AGPL-3.0 | No | No | Igual ⚖ |
| Bambu Studio 02.09.02.65 | AGPL-3.0; su complemento de red usa piezas no libres | No | No | Igual ⚖; el complemento de red, no |
| CuraEngine 5.14.1 | AGPL-3.0 | No | No | Igual ⚖ |
| Cura 5.14.1 (la ventana) | LGPL-3.0 | No | No hace falta | Igual ⚖ |
| UVtools 7.2.3 | AGPL-3.0 | No | No | Ver §3.3 ⚖ |
| [mslicer](https://github.com/connorslade/mslicer), [Tweaker-3](https://github.com/ChristophSchranz/Tweaker-3) (orientar), [FullControl](https://github.com/FullControlXYZ/fullcontrol) | GPL-3.0 | No | No | No hace falta |
| [libbgcode](https://github.com/prusa3d/libbgcode) (G-code binario de Prusa) | AGPL-3.0 | No | No | Se evita pidiendo G-code de texto |
| [libnest2d](https://github.com/tamasmeszaros/libnest2d) (colocar) | LGPL-3.0; sin cambios desde 2024 | No | Con condiciones ⚖ | — |
| [Clipper2](https://github.com/AngusJohnson/Clipper2) (contornos) | BSL-1.0 | **Sí**, con su aviso | **Sí** | — |
| [Manifold](https://github.com/elalish/manifold) 4.0.0 | Apache-2.0 | **Sí** | **Sí** | — |
| [trimesh](https://github.com/mikedh/trimesh) 5.2.6 | MIT | **Sí** | **Sí** | — |
| [lib3mf](https://github.com/3MFConsortium/lib3mf) 2.5.0 | BSD-2-Clause | **Sí** | **Sí** | — |
| Chitubox, Lychee | Cerrados | No | No | Abrirles un archivo; no se ha comprobado si admiten órdenes |

**En llano.** AGPL y GPL no prohíben cobrar. Lo que piden es que, si metes su código en tu programa y lo repartes, tu programa
salga con la misma licencia y con su código. El propio
[Bambu Studio lo resume así](https://github.com/bambulab/BambuStudio#license). PhootFlow se va a vender con otra licencia: por eso
no se copia ni una función, tampoco traducida a Python.

**Llamar a un programa aparte.** La FSF, que escribe estas licencias, dice en sus
[preguntas frecuentes](https://www.gnu.org/licenses/gpl-faq.html) que comunicarse por línea de órdenes es lo normal entre dos programas
separados, y avisa de que intercambiar estructuras internas complejas puede cambiarlo. (Leído en extracto: la página no se dejó
abrir.) Es su opinión, no una sentencia ⚖. Reglas que nos ponemos:

- El usuario lo instala desde su página oficial. PhootFlow **no lo incluye, no lo descarga y no lo modifica**.
- Entra un archivo normal (3MF o STL más ajustes) y sale un archivo normal (G-code). Nada más.
- Se dice cuál se está usando, con su nombre y su versión.
- Todo lo de PhootFlow funciona sin él, salvo laminar.

[Clipper2 cambia de casa](https://github.com/AngusJohnson/Clipper2): su autor lo deja y sigue otro equipo. Si se usa, se fija una versión.
No hay que instalar nada para la fase 1.

### 3.2 Archivos de impresoras de resina

| Formato | Situación | Qué se hace |
|---|---|---|
| `.goo` (parte de las Elegoo) | Elegoo publica su [especificación V1.2](https://github.com/elegooofficial/GOO), en un repositorio con licencia GPL-3.0 y sin cambios desde 2023. Otros autores dicen que [faltan detalles](https://docs.rs/crate/goo/0.1.1) | **Primer candidato** ⚖: escribirlo desde el documento, sin copiar código de nadie. Confirmar que la GPL del repositorio no alcanza a quien solo lee la especificación |
| `.ctb`, `.cbddlp`, `.phz`, `.fdg`, `.photon` | CBD-Tech los declara [de su propiedad](https://docs.chitubox.com/en-US/chitubox-basic/v1.9.5/introduction), prohíbe la ingeniería inversa y pide autorización escrita para desarrollar con ellos. Hay versiones cifradas | **Solo por la vía oficial**: su [SDK para empresas](https://www.chitubox.com/en/article/law/ctb-sdk/agreement_for_profit_entity) es de pago (precio a negociar), dura un año y permite auditorías ⚖ |
| `.sl1` (Prusa) | Lo escribe PrusaSlicer, también [por línea de órdenes](https://manpages.debian.org/trixie/prusa-slicer/prusa-slicer.1.en.html) | Usar PrusaSlicer; no hace falta escribirlo |
| Anycubic, Creality, Phrozen y otros | No se ha encontrado especificación oficial en esta búsqueda | No se prometen. Se les pasa el 3MF o STL a su programa |
| Imágenes PNG por capa | Abierto | Se puede escribir siempre; solo sirve a impresoras que las acepten |

Que un formato aparezca en un programa libre **no quiere decir que sea libre**: varios se obtuvieron por ingeniería inversa.

### 3.3 UVtools

Puede convertir unos formatos en otros, incluidos los de CBD-Tech. Que PhootFlow lo llame solo para eso trasladaría el problema, no lo
quitaría. **No se automatiza** hasta que lo vea el abogado; el usuario puede usarlo por su cuenta.

### 3.4 Lista para el abogado (se suma a D-195)

1. Llamar a PrusaSlicer, OrcaSlicer o CuraEngine instalados por el usuario desde un programa de pago.
2. Leer los perfiles que el usuario tiene en su laminador. No repartirlos nosotros: sus archivos vienen en repositorios AGPL.
3. Escribir `.goo` a partir de una especificación publicada en un repositorio GPL.
4. El contrato del SDK de CTB: pago, un año, auditorías y uso limitado a equipos de esa marca.
5. Usar nombres de marcas e impresoras («compatible con…»).
6. Responsabilidad si una pieza falla, una impresora se daña o alguien se expone a la resina: textos de aviso y condiciones de venta.

---

## 4. Los tres caminos

| | A · Preparar y pasar | B · Laminar con uno libre, aparte | C · Laminador propio |
|---|---|---|---|
| Qué nota el usuario | Prepara aquí y abre su programa para el último paso | No sale de PhootFlow; tiene que instalar el otro una vez | No necesita nada más |
| Impresoras | Todas las que ya le funcionan | Las que tengan perfil en ese programa | Solo las que probemos, una a una |
| Trabajo | Mediano | Pequeño o mediano, si A está hecho | Resina: grande. Filamento sencillo: muy grande. Igualar a los grandes: no es realista |
| Riesgo técnico | Bajo | Medio: cada versión cambia órdenes y perfiles | Alto: un error gasta material o daña la máquina |
| Riesgo legal | Bajo | Medio ⚖ | Resina: depende del formato ⚖. Filamento: bajo si el código es nuestro |
| Si falla | El usuario lamina como siempre | Vuelve a A | No imprime |

**Qué parte de C es realista**

- **Resina por capas: sí.** Cortar, rellenar, suavizar el borde, corregir la luz que se cuela y escribir imágenes son problemas conocidos. Lo
  difícil son los soportes y la validación con máquina. Un ejemplo de tamaño: 11 520 × 5 120 puntos son 59 millones por capa, y 10 cm a
  0,05 mm son 2 000 capas. Habrá que medir tiempo y memoria.
- **Filamento sencillo: posible, poco útil.** Paredes, relleno y capas macizas se pueden escribir. Pero el usuario lo compararía con programas
  gratuitos que además resuelven costuras, puentes, soportes en árbol, varios colores y aceleraciones de cada máquina.

**Por qué B no usa Bambu Studio para mandar a imprimir.** Desde 2025 sus impresoras piden
[autorización](https://wiki.bambulab.com/en/software/third-party-integration) para que otro programa inicie una impresión. Nosotros solo
generamos el archivo, así que no nos afecta ahora; sí afectaría a un futuro «Enviar».

**Recomendación: A → B para filamento → C solo para resina**, empezando por `.goo`. Cada paso sirve aunque el siguiente no llegue.

Para B, se empezaría con **OrcaSlicer o PrusaSlicer**: los dos documentan cómo laminar sin abrir la ventana
([Orca](https://www.orcaslicer.com/wiki/cli/cli_actions), [Prusa](https://manpages.debian.org/trixie/prusa-slicer/prusa-slicer.1.en.html)).
En este PC no aparece ninguno en las dos carpetas habituales de programas. Para la prueba haría falta que David instalara uno desde su página
oficial; el tamaño se dirá entonces, con el instalador delante.

---

## 5. Las funciones

### 5.1 Avisos antes de imprimir

Cada aviso dice **qué pasa, dónde, por qué importa y qué se puede hacer**, y lleva al sitio. Tres niveles: *no se puede preparar*,
*puede fallar*, *para que lo sepas*.

| Para las dos | Filamento | Resina |
|---|---|---|
| Malla abierta o que se atraviesa; unidades dudosas; no cabe; pared por debajo del mínimo; trozos sueltos; piezas que se tocan | Zonas en el aire; poca base para su altura; detalle más fino que la boquilla | Islas; huecos cerrados con resina dentro; ventosas; falta de salida o de entrada de aire; mucha superficie de golpe |

Los límites (pared mínima, ángulo, separación) salen del perfil del usuario. Sin ellos, el aviso no se calcula y se dice.

### 5.2 Gastar menos material

**Filamento.** El relleno lo hace el laminador, no el modelo. Vaciar la pieza por dentro aquí **no suele ahorrar**: añade paredes y techos
interiores que hay que sostener. Lo que sí funciona:

- Proponer paredes y relleno según el uso. Prusa explica que
  [la resistencia depende sobre todo del número de paredes](https://help.prusa3d.com/article/infill_42), que a la mayoría de modelos les basta un
  10–15 % y que rara vez hace falta más del 30 %.
- Girar la pieza para que necesite menos soportes.
- Comparar opciones una al lado de otra, en gramos y euros.
- En la fase 1 esos valores salen en una ficha para copiarlos en su programa; en la 2 se le pasan solos.

**Resina.** Aquí sí se cambia la forma: vaciar dejando una pared, con refuerzos por dentro si se quiere (columnas, costillas o malla
curva) y **agujeros de salida obligatorios**: al menos dos, uno lo más cerca posible de la plataforma, como
[recomienda Formlabs](https://formlabs.com/blog/how-to-hollow-out-3d-models/). El diámetro mínimo depende de la máquina: la misma marca da
[0,75 mm para la Form 4](https://formlabs.com/global/white-papers/form-4-design-guide/) y 2,5 o 3,5 mm para modelos anteriores; lo confirma el usuario. Un refuerzo que deje una zona sin salida se rechaza.

La pieza original no cambia: lo vaciado es una receta que se puede quitar, y se vuelve a calcular si cambia la pieza.

**Resistencia.** Solo orientativa y en palabras («más adorno que uso», «uso ligero», «pide una prueba»), con el motivo al lado. Nunca
kilos. Para piezas de las que dependa la seguridad de alguien, PhootFlow dice que no sirve su estimación.

### 5.3 Orientar y soportes

- **Orientar:** se prueban muchas posturas y se enseñan tres, cada una con su razón: *menos soportes*, *más rápida*, *mejor cara a la vista*. El
  usuario puede marcar «esta cara, sin marcas». En filamento se dice además por dónde quedaría más débil entre capas.
- **Soportes de filamento:** los pone su laminador. PhootFlow colorea las zonas que los pedirán.
- **Soportes de resina:** en las fases 1 y 2, los de su programa. En la 3, propios: puntas, columnas y base, automáticos y retocables a mano.

### 5.4 Colocar varias piezas

- Copias, separación, margen y zonas prohibidas de la bandeja; candado para lo que no se deba mover; varias bandejas si no cabe.
- Primero por cajas (lo que ya hay) y luego por la sombra real de la pieza, que aprovecha los huecos. Sin meter unas dentro de otras ni
  apilarlas en la primera versión.
- En resina ayuda a llenar la cuba con piezas de **altura parecida**, porque el tiempo lo marca la más alta, y avisa si queda demasiada
  superficie en la misma capa.
- Siempre «**Propuesta**», nunca «óptima», con cuánto ocupa y qué se ha quedado fuera.

### 5.5 Ver cómo quedaría

1. **Sobre la cama**, a su tamaño, con la impresora elegida (fase 1).
2. **Con las capas marcadas**: el escalón que dejará la altura de capa. Aproximado, y lo pone en pantalla (fase 1).
3. **Capa a capa**, con un regulador: en filamento, leyendo el G-code que ha escrito el laminador (fase 2); en resina, la imagen exacta de cada
   capa (fase 3).
4. **Foto bonita**: se manda a RENDER. Es una imagen de presentación, no una comprobación.

### 5.6 Material, tiempo y coste

| Dato | De dónde sale | Cómo se presenta |
|---|---|---|
| Material, filamento | Fase 1: volumen, paredes, relleno y densidad, sin soportes. Fase 2: el laminador | «Calculado, sin soportes» / «Calculado por OrcaSlicer 2.5.4» |
| Material, resina | Volumen vaciado + soportes conocidos + merma que escribe el usuario | «Calculado» |
| Tiempo, filamento | Solo el laminador (fase 2). Antes, **no se da**: sería inventarlo | «Calculado por…» |
| Tiempo, resina | Capas × (luz + subir y bajar + esperas), con los datos del usuario | «Calculado» |
| Coste | Material × precio + horas × coste por hora + % de fallos, todo del usuario | Lo que falte se nombra; el total queda «parcial» |

Después de imprimir se puede apuntar lo real. Eso queda como **medido**, y sirve para corregir las siguientes cuentas de esa impresora.

### 5.7 Impresoras y materiales

Fichas que pone o confirma el usuario, con el método de ENGRAVING: **lo que no se sabe queda vacío**.

- *Impresora:* tipo, medidas útiles, zonas prohibidas; boquilla o puntos de la pantalla; altura de capa; con qué programa se lamina.
- *Material:* tipo, densidad con su fuente, precio, encogimiento; en resina, segundos de luz para **esa** impresora.
- Se pueden traer del laminador instalado, enseñándolos antes de aceptar ⚖. PhootFlow no incluye valores que no haya probado o que no
  tengan fuente.
- Cada dato lleva su origen: *del fabricante*, *tuyo* o *de una prueba*.

### 5.8 Relación con Joyería y los módulos

| Quién | Hace |
|---|---|
| FORMS y SCULPT | La pieza. Guardar una suelta en STL o 3MF sigue gratis (D-193) |
| **Joyería** (`docs/joyeria_studio_arquitectura.md`) | Lo del oficio: tallas, engastes, metal, bebederos y **la contracción de la fundición** |
| **Impresión 3D** | Revisar, orientar, soportes, cuba y archivo. Solo aplica el encogimiento **de la resina** |

Las dos contracciones se enseñan por separado y con su dueño, para que **ninguna se aplique dos veces**. Joyería manda la pieza
enlazada con su nota («cera para fundir, no vaciar»), y este espacio la respeta.

---

## 6. Seguridad

**Personas.** Al elegir una impresora de resina por primera vez, y siempre a mano en la ficha:

- Guantes con resina líquida o piezas sin lavar: puede provocar
  [alergia con el contacto repetido](https://formlabs.com/global/blog/resin-safety-resin-terms-faq/). Si toca la piel, agua y jabón.
- La ventilación que pida la **ficha de seguridad** de esa resina. No se da una regla única: cada una es distinta.
- El alcohol isopropílico de lavar es [altamente inflamable](https://chemicalsafety.ilo.org/dyn/icsc/showcard.display?p_lang=es&p_card_id=0554&p_version=2)
  (ficha de la OIT): sin llamas ni chispas cerca.
- En filamento también se emiten partículas y vapores: NIOSH, el instituto de salud laboral de EE. UU.,
  [propone extracción local o armarios ventilados](https://cdc.gov/niosh/bulletin/2018/3d-printing.html) y dice que no hay límites de exposición
  fijados para estas emisiones. Tiene también una [guía para talleres pequeños](https://www.cdc.gov/niosh/docs/2024-103/). (Leídos en extracto: su
  web no dejó abrirlos.)
- No se dice que una pieza valga para alimentos, para la piel o para uso médico.

**Máquinas.** En estas fases PhootFlow **no se conecta, no envía y no arranca nada**. Escribe un archivo. El G-code del laminador no se
modifica: se lee para enseñarlo. El archivo de resina propio se vuelve a leer con otro código antes de darlo por bueno, y lleva «no probado en
esta máquina» hasta que lo esté.

**Archivos.** Los modelos de fuera se tratan como desconocidos: topes de tamaño, sin rutas fuera del archivo y sin ejecutar nada. El laminador
se lanza sin consola, con tiempo máximo, Cancelar y en una carpeta temporal. Los originales no se tocan.

---

## 7. Fases y pantallas

| Fase | Qué se puede hacer al acabarla | Cómo se comprueba | Necesita |
|---|---|---|---|
| **1a. Bandeja** | Impresora con sus medidas; traer piezas de FORMS, SCULPT o archivo; copias; colocar; guardar la bandeja en 3MF o STL y abrirla en su programa | Medidas y volumen iguales al volver a leer; se abre bien en dos laminadores | Nada nuevo |
| **1b. Revisar y girar** | Avisos con «Ir al sitio»; tres posturas; material y coste calculados | Piezas de prueba con fallos conocidos: encuentra todos y no inventa otros | 1a |
| **1c. Vaciar para resina** | Pared, refuerzo y agujeros; cuánto se ahorra | Pared mínima medida; ningún hueco sin salida; una pieza impresa, lavada y pesada | 1b e impresora de resina |
| **2. Laminar por detrás** | «Laminar» con el programa instalado; capas, tiempo y gramos | El mismo archivo que haciéndolo a mano; una pieza real pesada y cronometrada | Visto bueno legal e impresora de filamento |
| **3a. Resina: capas** | Imagen de cada capa, islas y ventosas exactas, tiempo; PNG | Comparar capas con las de otro programa; medir memoria y tiempo | 1c |
| **3b. Resina: archivo** | Soportes propios y archivo para **una** impresora `.goo` | Piezas de calibración en esa máquina, repetidas | 3a, legal y esa impresora |
| **4. Decidir** | CTB con SDK, más marcas, enviar a la impresora o filamento propio | Con lo aprendido y lo que pidan los clientes | Decisión nueva |

La fase 1a es pequeña y ya es útil. **La 1c es la primera que cumple «que no gaste tanto plástico» en resina**; en filamento, lo cumplen la
1b (la propuesta) y la 2 (aplicarla sola).

**Dónde viviría.** Un paquete `print3d/` con las cuentas sin ventanas, su vista con el kit común de espacios y sus proyectos en `ProjectStore`. El
reparto de `dtf/sheet.py` se usa desde ahí; si hay que ampliarlo por formas, se hace **una vez** y DTF también lo gana. La distancia a la
superficie va junto a `sculpt/remesh.py`, no copiada.

**Pantallas que hay que dibujar** (recorrido arriba: Piezas · Revisar · Ahorrar · Bandeja · Resultado):

1. **Bandeja**, la principal: cama en 3D, tira de piezas, propiedades y cifras. Versión filamento y versión resina.
2. **Revisar**: pieza con colores, lista de avisos y las tres posturas.
3. **Ahorrar**: antes y después en corte, gramos y euros, agujeros de salida.
4. **Mi impresora y mis materiales**, con los huecos por rellenar.
5. **Resultado**: capa a capa, tiempo, material, coste y guardar (fases 2 y 3).
6. **Primera vez con resina**: los avisos de seguridad.

Primero, la 1 y la 2. Con ellas se ve si la idea funciona.

---

## 8. Decisiones para David

| # | Pregunta | Recomiendo |
|---|---|---|
| I3D-1 | ¿Qué camino? | **A, luego B en filamento y C solo en resina.** Filamento propio, no por ahora |
| I3D-2 | ¿Qué impresora hay para probar: marca, modelo, filamento o resina? | Una de cada antes de vender. Sin máquina, solo se cierran 1a y 1b |
| I3D-3 | ¿Por cuál empezamos? | **La fase 1a vale para las dos.** Después, resina: ahorra más, la necesita Joyería y es donde sí podemos sustituir |
| I3D-4 | ¿Usamos por detrás el laminador que el usuario tenga instalado? | Sí, sin incluirlo ni descargarlo, y con el visto bueno del abogado. Primero OrcaSlicer o PrusaSlicer |
| I3D-5 | ¿Pedimos precio del SDK de CTB? | Preguntar sin compromiso, sí. Firmar, solo si los clientes tienen esas impresoras. Escribe David o se aprueba antes el texto |
| I3D-6 | ¿Primer formato de resina propio? | `.goo`, tras consultar su licencia y **si hay una Elegoo que lo use** para probar |
| I3D-7 | ¿Enviar a la impresora desde PhootFlow? | No en estas fases. Guardar el archivo y llevarlo |
| I3D-8 | ¿Gratis o de pago? Los mejores laminadores de filamento son gratuitos | Espacio de 3D Design, como los demás (D-274). Que siga gratis guardar una pieza suelta y añadir «Abrir en mi laminador» en FORMS y SCULPT |
| I3D-9 | ¿Dibujo ya las láminas de Bandeja y Revisar? | Sí. Las ventanas esperan a la lámina aprobada; las cuentas de la 1a y la 1b, sin ventanas, pueden empezar antes (D-352) |

## 9. Sin comprobar

- Ninguna impresión, ni real ni simulada, y ningún laminador ejecutado: lo dicho de ellos es lo que documentan.
- Tiempo y memoria de vaciar y de cortar capas a resolución completa en el PC de David.
- Condiciones completas de Chitubox y Lychee, y si aceptan órdenes desde fuera. El acuerdo del SDK de CTB se leyó en extracto.
- Qué modelos de Elegoo admiten hoy `.goo` y con qué versión: la especificación publicada es la 1.2 y hay programas que hablan de una 3.0.
- Si Smart App Control deja ejecutar en este PC el laminador que se elija.
