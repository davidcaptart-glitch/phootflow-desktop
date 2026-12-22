# Bibliotecas 3D dentro de LIBRARY: FORMS 3D y SCULPT 3D

Auditoría y propuesta. 22/12/2026. **Solo documento:** no se ha cambiado código, ni instalado nada, ni descargado ningún
modelo. Se han leído el repositorio, páginas oficiales, textos de licencia y los listados públicos de archivos.

Donde el encargo decía MAYA se lee **SCULPT** (D-180). Marcas de las afirmaciones, como en
`PHOOTFLOW_3D_FORMS_SCULPT_RENDER.md` («el documento 3D»):

- **[C]** comprobado en el código, en un archivo o en la página oficial · **[D]** lo dice el proyecto, sin probarlo ·
  **[I]** conclusión nuestra · **⚖** necesita revisión jurídica. Nada de esto es asesoramiento legal.

---

## Resumen para David

**Se puede hacer, y buena parte ya existe.** LIBRARY ya guarda archivos por referencia, los relaciona, los busca y sabe
abrir un modelo en RENDER. Falta que entienda el 3D: miniatura, medidas, licencia y procedencia.

**Propongo un solo catálogo con dos vistas**, «FORMS 3D» (piezas exactas) y «SCULPT 3D» (mallas y personajes). Dos
almacenes separados duplicarían búsqueda, permisos y licencias, y una pieza que vive en los dos lados estaría repetida.

**Los modelos viven en tu equipo.** Los que ya tienes se quedan donde están. Los que elijas de una web los baja tu
PhootFlow, uno a uno, a una carpeta tuya. Nosotros no alojamos nada.

**La licencia se mira modelo a modelo.** Tres ejemplos reales de por qué:

- **Objaverse** (798.759 objetos): unos 77.000 no permiten uso comercial.
- **La biblioteca de FreeCAD** es CC BY en general, pero dentro hay carpetas con otra licencia.
- **Danyal's Rig Builder** es gratis, pero prohíbe redistribuirlo o usar su código en otro producto.

Si no sabemos la licencia, el modelo se puede ver y usar en privado, pero **PhootFlow no lo comparte**.

**Una buena noticia:** el esqueleto y los pesos de MakeHuman también son CC0. Era lo que faltaba por aclarar para el cuerpo
humano que aprobaste. El programa en sí no se copia: su código es AGPL.

**Primera versión, pequeña y útil:** «Mis modelos 3D». Tus GLB y OBJ con miniatura, visor, medidas, triángulos, licencia y
«Usar en RENDER». Después, un solo conector: **Poly Haven** (todo CC0: 522 modelos, 1.005 fotos 360° y 877 texturas).
Sirve ya para RENDER y no retrasa FORMS ni SCULPT.

**Lo que no haría:** descargar colecciones enteras, incluir FreeCAD u OpenSCAD, ejecutar scripts de otros, ni usar Three.js
en el programa (tu visor ya mueve medio millón de triángulos en cuatro vistas).

**Lo que necesito de ti:** diez decisiones (§8). Las tres que mandan: BL-01 (un catálogo), BL-04 (licencia desconocida) y
BL-09 (por dónde empezar).

---

## 1. LIBRARY hoy

### 1.1 Qué hay y qué falta

| Lo que pide el encargo | Hoy | Qué falta |
|---|---|---|
| Catálogo | `library/catalog.py`: SQLite, archivos **por referencia**, entidades, relaciones, rastro [C] | Nada estructural |
| Tipos | Datos en `assets/library/tipos_activo.json`: `model3d` (GLB, glTF, OBJ, FBX, STL, 3MF, USDZ, PLY), `model3d.scene`, `material`, `animation` [C] | STEP, IGES, BREP, FCStd y `.pfform` no tienen tipo; subtipos de personaje, esqueleto y movimiento |
| Metadatos | `meta` por activo, libre y con esquema por tipo; de 3D solo `triangles` y `units` [C] | Medidas, volumen, UV, esqueleto, licencia… |
| Versiones | `storage/registry.py`: versión = SHA-256, bloqueo, ubicaciones [C]; `history/` por acciones | Conectarlo a los modelos |
| Duplicados | `Catalog.duplicates`, por contenido [C] | Los parecidos no idénticos |
| Búsqueda | Palabras sin tildes + filtros de tipo, estado, fecha y relación; CLIP local con 38 etiquetas **fijas**, solo fotos e imágenes [C] | Medidas y rangos. **No es búsqueda semántica libre** |
| Etiquetas | Sí [C] | — |
| Colecciones | Las de la biblioteca de Flow son de Flow; en LIBRARY, la entidad «collection» [C] | Una colección de modelos, con esa misma entidad |
| Favoritos | No están en el catálogo de LIBRARY (sí en la biblioteca de Flow) [C] | Un dato más |
| Cuadrícula / lista | Solo cuadrícula [C] | Vista de lista |
| Miniaturas | Solo imágenes (`THUMB_EXT` en `library_ui.py`) [C] | Las de 3D, con el pintor de `render3d` |
| Visor 3D | `render3d/viewer.py`, ya en RENDER; no está en LIBRARY [C] | Ponerlo en la ficha |
| Permisos | `perms`, `privacy()`, `collab/shares.py` (lista cerrada, nunca sale lo de «Solo referencia») [C] | Que mire también la licencia |
| Abrir en su módulo | GLB, OBJ y escenas se abren en RENDER; el resto de 3D, con Windows [C] | Los demás formatos, con sus módulos |
| «Dónde se usa» | `used_in` y `derived_from`; las escenas ya declaran sus modelos [C] | — |

**Desajuste que conviene saber:** el catálogo reconoce FBX, USDZ, PLY, STL, 3MF y `.gltf`, pero hoy PhootFlow solo **abre**
GLB y OBJ (`render3d/model_import.EXTS`) [C]. La ficha tiene que decirlo, no ofrecer un botón que falla.

### 1.2 Lo que se reutiliza

| Pieza del encargo (§12) | Ya es | Trabajo |
|---|---|---|
| Asset Catalog | `library/catalog.py` | Tipos y filtros |
| Asset Storage | `storage/` (registro, reglas por categoría, proveedores) | Una categoría para 3D |
| Metadata Engine | `library/content.py` es el patrón: hilo, firma del archivo, solo lo pendiente | Un módulo hermano |
| 3D Preview Engine | `render3d/` (visor, imagen sin ventana, luces, medir) | Miniaturas y ficha |
| CAD Geometry Engine | `forms/` (OCCT en proceso aparte; exporta STEP, STL, 3MF; lee y mide STEP) | Importar |
| 3D Processing Engine | `ai_core/jobs` (cola con progreso y cancelar) y el trabajador de `forms/` | Trabajos nuevos |
| Repository Connectors | `graphics_online.py`: busca en Iconify, Openverse y Pexels, filtra por licencia y guarda autor | El patrón vale; el contrato común es nuevo |
| License Manager | **No existe.** Hay piezas sueltas: `el["credit"]`, licencia de fuentes, `source` y `ref_only` en `references/` | Lo único nuevo de verdad |
| AI Asset Integration | `actions/` con `ai=True`, Runner y `approval.py` (D-163, D-164) | Acciones |

### 1.3 Límites que mandan en el diseño

- **Regla 0** (D-49): no alojamos archivos de clientes ni sus derivados.
- **LIBRARY no copia ni mueve archivos.** Un modelo bajado de la red es la excepción: antes no estaba en el equipo.
  `references/` ya hace lo mismo con las imágenes de una URL.
- **PhootFlow es Qt, no web.** Lo de «no cargar el frontend» se traduce en: lo pesado, en el proceso aparte o en un hilo.
- **FORMS es todavía una prueba de concepto** [C]: un solo cuerpo por pieza, sin revolución ni barridos, sin
  entrada en el carril y sin funcionar en el `.exe`. **SCULPT no existe.** Cualquier plan que los necesite espera.

---

## 2. Repositorios externos

Leídos el 22/12/2026. «Conector» = el usuario busca y baja uno a uno. «A mano» = lo baja él en la web y lo importa.

### 2.1 Para FORMS 3D

| Fuente | Qué es | Licencia leída | Propuesta |
|---|---|---|---|
| [FreeCAD-library](https://github.com/FreeCAD/FreeCAD-library) | 5,7 GB; 3.237 FCStd, 2.911 STEP/STP, 2.564 STL [C] | Contenido CC BY 3.0, código aparte. **Con excepciones por carpeta:** una placa deriva de OpenBuilds (CC BY-SA 4.0) y los cilindros Guss & Roch solo permiten «diseño de maquinaria» [C] | **Conector, después de FORMS v1.** Solo STEP, archivo a archivo, mirando la licencia de su carpeta |
| [bd_warehouse](https://github.com/build123d/bd_warehouse) | Tornillos, rodamientos, roscas… en build123d | Apache-2.0 [C] | **Referencia.** Sus tablas y fórmulas pueden adaptarse a recetas propias, con su aviso |
| [cq_warehouse](https://github.com/gumyr/cq_warehouse), [cadquery-contrib](https://github.com/CadQuery/cadquery-contrib) | Lo mismo en CadQuery; ejemplos | Apache-2.0 / MIT [C] | Referencia |
| [OpenMechanical](https://github.com/pu2smj/OpenMechanical) | Rodamientos para FreeCAD, un proyecto pequeño (3 estrellas) | **Ningún archivo de licencia** [C] | **Fuera.** Sin licencia no hay permiso |
| [BOLTS](https://github.com/boltsparts/BOLTS_archive) | Piezas normalizadas; hoy se llama «archive», último cambio en 2023 | Mezcla GPL-3.0 y LGPL [C] | Fuera |
| OpenSCAD: [MCAD](https://github.com/openscad/MCAD), [BOSL2](https://github.com/BelfrySCAD/BOSL2), [NopSCADlib](https://github.com/nophead/NopSCADlib) | Scripts, no geometría | LGPL-2.1 / BSD-2 / GPL-3.0 [C] | Fuera como activos: obligan a ejecutar código ajeno |
| [KiCad packages3D](https://github.com/KiCad/kicad-packages3D) | Componentes electrónicos. Este repositorio está archivado | CC BY-SA 4.0 con excepción para los diseños que los usan [C] | Más adelante, y mirando su sucesor |
| [NASA 3D Resources](https://github.com/nasa/NASA-3D-Resources) | 342 STL y 257 GLB [C] | «Libres y sin copyright», con guía de uso aparte [C]; logotipos y personas, no ⚖ | A mano |
| Catálogos de fabricantes (TraceParts, McMaster, GrabCAD…) | CAD real de productos | **No verificada**: sus páginas no se dejaron leer | A mano, como licencia desconocida |

### 2.2 Para SCULPT 3D

| Fuente | Qué es | Licencia leída | Propuesta |
|---|---|---|---|
| [Poly Haven](https://polyhaven.com/license) | 522 modelos, 1.005 fotos 360°, 877 texturas [C] | **CC0**, también para redistribuir [C]. Su [API](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md) es gratis también para uso comercial; pide identificarse con el nombre del programa y un crédito visible [C] | **Primer conector** |
| [ambientCG](https://docs.ambientcg.com/license/) | Materiales y algún modelo | CC0 [C]; tiene API | Segundo conector, para materiales |
| [MakeHuman](https://github.com/makehumancommunity/makehuman/blob/master/LICENSE.md) | Cuerpo base y 1.280 formas [C] | Código **AGPL**; malla, formas, texturas, ropa y poses **CC0**. **El esqueleto (163 huesos) y sus pesos llevan escrito «CC0» dentro del archivo** [C] | Ya aprobado (D-207, D-208). Es la base del cuerpo común, no un conector |
| [Paquetes de MakeHuman](https://static.makehumancommunity.org/assets/assetpacks.html) | Pieles, ropa, pelo, poses | **Por paquete:** unos CC0 y otros CC BY [C] | Los CC0 primero; los CC BY, con crédito |
| [Microsoft Rocketbox](https://github.com/microsoft/Microsoft-Rocketbox) | 115 personas con esqueleto, 417 animaciones; archivado | MIT desde nov. de 2020 [C]. Solo FBX y Max (repositorio de unos 4 GB) [C] | **Buen candidato** cuando haya esqueletos. Hay una [conversión a GLB](https://github.com/ch-bas/rocketbox-threejs), también MIT [D] |
| [Kenney](https://kenney.nl/support) | Objetos sencillos, estilo juego | CC0 [C] | A mano |
| [Quaternius](https://quaternius.com/license.html) | Personajes y objetos sencillos | **Por paquete:** CC0 o su licencia QAL, que permite uso comercial pero **prohíbe redistribuir los modelos sueltos** [C] | A mano |
| [Sketchfab](https://sketchfab.com/developers/download-api/guidelines) | Más de 700.000 modelos CC [D] | Por modelo. Obliga a que el usuario **entre con su cuenta** y a que licencia, autor y enlace acompañen siempre al modelo [C] | Conector futuro: el más amplio, el que más trabajo pide |
| [Objaverse 1.0](https://huggingface.co/datasets/allenai/objaverse) | 798.759 GLB [C] | Según su ficha: 721.000 CC BY, 25.000 CC BY-NC, 52.000 CC BY-NC-SA, 16.000 CC BY-SA y 3.500 CC0 [C] | **No por ahora.** Es un conjunto para investigar: licencias declaradas por quien subió cada modelo, sin revisar |
| [Objaverse-XL](https://huggingface.co/datasets/allenai/objaverse-xl) | 10,9 millones de **enlaces**, muchos a GitHub [C] | En la muestra pública hay muchas filas con la licencia vacía, y otras heredan la del **código** del repositorio [C] | **Fuera** |
| [Z-Anatomy](https://github.com/Z-Anatomy/Models-of-human-anatomy) | Anatomía humana completa | Remite a un documento externo y trata aparte el uso comercial; **no verificada** | Preguntar a los autores antes |
| [BodyParts3D](https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html) | Órganos y huesos | CC BY 4.0, con la frase de crédito dada [C] | Candidato para anatomía educativa |
| [Smithsonian 3D](https://3d.si.edu/) | Piezas de museo escaneadas, en GLB y OBJ | CC0 **solo** lo marcado así [D] | Candidato |
| [NIH 3D](https://3d.nih.gov/terms) | Modelos médicos | Por modelo; el NIH dice que no comprueba lo que declara cada autor [C] | A mano |

### 2.3 Esqueletos y movimiento

| Fuente | Licencia leída | Propuesta |
|---|---|---|
| [Freeform Tools](https://github.com/V1Interactive/FreeformTools) | GPL-3.0; **son herramientas para Autodesk Maya**, no una biblioteca [C] | Fuera |
| [Danyal's Rig Builder](https://github.com/coco8897/danyals-rig-builder) | Propia: gratis, pero sin redistribuir ni usar el código en otro producto. Lo creado con él es del usuario. También es para Maya [C] | Fuera. Un modelo hecho con él sí se puede importar |
| Mixamo (Adobe) | Uso comercial libre según su [FAQ](https://helpx.adobe.com/creative-cloud/faq/mixamo-faq.html); en su [foro](https://community.adobe.com/t5/mixamo-discussions/mixamo-faq-licensing-royalties-ownership-eula-and-tos/td-p/13234775), Adobe dice que no se pueden repartir los archivos sueltos [D] | A mano, marcado «no redistribuir» |
| Captura de movimiento de CMU | **No verificada**: su web no respondió y las fuentes ajenas se contradicen | Leer sus términos antes de nada |
| [Bandai Namco](https://github.com/BandaiNamcoResearchInc/Bandai-Namco-Research-Motiondataset) / [Ubisoft LaFAN1](https://github.com/ubisoft/ubisoft-laforge-animation-dataset) | CC BY-NC 4.0 / CC BY-NC-ND 4.0 [C] | **Fuera:** no comerciales |

---

## 3. Licencias

### 3.1 Por activo y por parte

La licencia de un repositorio suele hablar de su **código**. Por eso cada modelo guarda sus derechos **por partes**:

| Parte | Ejemplo de por qué va aparte |
|---|---|
| Malla | CC0 en MakeHuman, cuyo código es AGPL |
| Texturas | Pueden venir de otra web, con otra licencia |
| Esqueleto y pesos | En MakeHuman llevan su propia línea de licencia |
| Animación | Un personaje libre con un movimiento de Mixamo |
| Receta o script | La receta es código o datos; la pieza que sale, otra cosa |
| Imagen de muestra | La foto de la web no siempre es libre |

Manda **la más estricta** de las partes que se usan. De cada parte se guarda: licencia, autor, enlace, fecha, versión y
**cómo lo sabemos**:

- `comprobada`: el texto está en el archivo o en su página, y guardamos una copia con su huella.
- `declarada`: lo dice quien lo subió; nadie lo ha revisado.
- `tuya`: lo has hecho tú.
- `desconocida`.

### 3.2 Qué permite cada una

Resumen para la interfaz, no un dictamen ⚖.

| Licencia | Uso comercial | Modificar | Repartir el modelo | Crédito | Lo derivado |
|---|---|---|---|---|---|
| CC0 | Sí | Sí | Sí | No obliga | Libre |
| MIT, Apache-2.0, BSD | Sí | Sí | Sí | Conservar el aviso | Libre |
| CC BY | Sí | Sí | Sí | **Sí**, e indicar los cambios | Libre, con crédito |
| CC BY-SA | Sí | Sí | Sí | **Sí** | Misma licencia; si alcanza a un render ⚖ |
| CC BY-NC, NC-SA, NC-ND | **No** | Según el caso | Sin fin comercial | Sí | ND: no |
| LGPL, GPL | Sí | Sí | Con sus condiciones | Aviso | Pensadas para código; en un modelo, ⚖ |
| Comercial o propia (QAL, Mixamo…) | Lo que diga | Lo que diga | **Casi nunca suelto** | Lo que diga | Lo que diga |
| Desconocida | **Sin permiso conocido** | — | **No** | — | — |

Usar un modelo en una imagen no es lo mismo que entregar el modelo. PhootFlow distingue **tres salidas**:

| Salida | Licencia desconocida | NC | Con crédito obligatorio |
|---|---|---|---|
| Imagen o vídeo para un cliente | Avisa | Avisa | Prepara la línea de créditos |
| Entregar el modelo (GLB, STEP, STL, proyecto) | **Bloquea** | Avisa y pide confirmar | Va con sus créditos en un archivo |
| Compartir por PhootFlow (portal, enlace, paquete) | **Bloquea** | Bloquea | Va con sus créditos |

El usuario puede corregir una licencia, porque puede tener un contrato que nosotros no vemos: escribe de dónde sale y queda
en el rastro. **PhootFlow nunca la cambia solo ni dice que algo «es legal».**

### 3.3 Lo que una licencia libre no cubre ⚖

- **Marcas y diseños:** un coche o una silla famosa con licencia CC BY sigue teniendo marca, y a veces diseño registrado.
- **Personas:** un cuerpo o una cara escaneados piden su permiso (misma regla que D-223).
- **Autoría falsa:** quien subió el modelo pudo no ser su autor. Por eso existe «declarada».
- **Normas ISO y DIN:** usar medidas de un tornillo es habitual; copiar las tablas de la norma, no.

---

## 4. Formatos

**Exacto** = conserva caras, cilindros y medidas. **Malla** = triángulos. Un STL dentro de un STEP no lo vuelve exacto.

| Formato | Contiene | Parámetros | Unidades | Leer hoy | Escribir hoy | Con qué, después |
|---|---|---|---|---|---|---|
| `.pfform` | Receta exacta | **Sí** | mm | FORMS, prueba de concepto | Sí | El nuestro |
| STEP / STP | Exacto | No | Sí | Solo leer y medir | **Sí** | OCCT |
| IGES / IGS | Superficies exactas, a menudo sueltas | No | Sí | Solo leer y medir, sin probar con archivos reales | No | OCCT, cosiendo |
| BREP | Exacto, propio de OCCT | No | No | No | No | OCCT. Caché, no intercambio |
| FCStd | ZIP con XML y piezas BREP [D] | Sí, los de FreeCAD | mm | No | No | Ver abajo |
| STL | Malla | No | **No: se pregunta** | No | **Sí** | Lector propio |
| 3MF | Malla, partes y colores | No | Sí | Solo el nuestro | **Sí** | Lector propio |
| OBJ | Malla, UV, materiales | No | **No: se pregunta** | **Sí** | No | — |
| GLB | Malla, materiales, esqueleto, animación | No | Metros | **Sí**, sin esqueleto ni animación | **Sí** | Esqueletos: con Personajes |
| glTF (`.gltf` + archivos) | Igual que GLB, repartido | No | Metros | **No** | No | Ampliar el lector: Poly Haven lo usa |
| PLY | Malla, color por punto | No | No | No | No | Lector propio |
| FBX, USDZ, `.blend`, `.max` | Mallas y escenas | No | — | No | No | Fuera: se convierten en el programa de origen |

Todo lo que dice «hoy» es [C]. En OCP 8.0.1.1 están los módulos de STEP, IGES, BREP, STL y GLB; **no** los de OBJ ni PLY [C].

**FCStd sin FreeCAD.** Es un ZIP: se puede leer con código propio su miniatura y sus piezas BREP, y abrirlas con OCCT como
sólidos fijos [I, sin probar]. **No** se recuperan sus parámetros ni se ejecuta nada de dentro. Leer un formato no obliga a
incluir el programa; copiar su código, sí tendría condiciones (LGPL) ⚖. Si el modelo trae STEP al lado, como suele pasar en
FreeCAD-library, es mejor camino.

**OpenSCAD.** El programa es GPL-2 [C] y un `.scad` es un programa: para ver la pieza hay que ejecutarlo. Se cataloga como
archivo de texto, con su autor y licencia, y no se abre. Quien lo quiera, que lo exporte a STL o 3MF.

**CadQuery y build123d.** Lo mismo: un modelo descargado es un `.py`. **No se ejecuta nunca.** No hacen falta como motores:
FORMS ya usa OCCT directamente (D-184) y ellos son otra capa sobre el mismo OCCT.

**De exacto a malla y al revés.** Ver una pieza exacta exige triangularla: se guarda una vista GLB aparte, que se puede borrar
y rehacer, y el original no se toca. De malla a exacto no hay vuelta automática (D-196).

---

## 5. Arquitectura propuesta

```
LIBRARY › Modelos 3D        [ FORMS 3D | SCULPT 3D | Todos ]     buscar · filtros · cuadrícula/lista · ficha con visor
        │
  library/catalog.py ── tipos, meta, relaciones, permisos                     (existe)
        ├── library/rights.py ....... derechos por parte, regla más estricta, créditos          NUEVO
        ├── library/models3d.py ..... lee medidas, triángulos, UV…; en un hilo, como content.py NUEVO
        ├── library/sources/ ........ un conector por web, con el mismo contrato                NUEVO
        ├── render3d/ ............... visor, miniaturas, GLB/OBJ                                 (existe)
        ├── forms/ .................. OCCT en proceso aparte: STEP, IGES, medir, triangular      (existe, en prueba)
        ├── storage/ ................ huella, versiones, dónde se guarda                         (existe)
        ├── ai_core/jobs ............ cola con progreso y cancelar                               (existe)
        └── collab/shares.py ........ pregunta a rights antes de compartir                       (se amplía)
```

Tres módulos nuevos sin interfaz. Lo demás es ampliar.

### 5.1 Un catálogo, dos vistas

FORMS 3D y SCULPT 3D son **dos filtros** de los mismos datos, con sus categorías y columnas propias. Un modelo puede salir en
los dos: una silla exacta que además tiene su malla para RENDER es una pieza con dos archivos, unidos por `derived_from`.

| Tipo | Vista | Archivos |
|---|---|---|
| `model3d.solid` | FORMS 3D | `.pfform .step .stp .iges .igs .brep .fcstd` |
| `model3d.mesh` | SCULPT 3D | `.glb .gltf .obj .stl .3mf .ply .pfmesh` |
| `model3d.character` | SCULPT 3D | Malla con esqueleto |
| `model3d.rig`, `model3d.motion` | SCULPT 3D | Esqueleto o movimiento suelto |
| `model3d.scene` | RENDER | `.pfscene` (existe) |
| `material` | Los dos | Existe |

Una malla de una pieza mecánica aparece también en FORMS 3D, **con la etiqueta «malla»**: no es un sólido y se dice.

Las categorías del encargo (§3.2 y §4.2) pasan a un archivo de datos, `assets/library/categorias_3d.json`, como el resto de
LIBRARY. **Solo se enseñan las que tienen algo**: unas 17 categorías vacías parecerían un programa sin terminar.

### 5.2 Ficha

Comunes, sin repetir lo que ya hay en el catálogo (id, nombre, etiquetas, tamaño, fechas, estado, relaciones):

| Clave en `meta["m3d"]` | Contenido |
|---|---|
| `category` | De los datos |
| `size_mm`, `units`, `up` | Medidas, unidad del original y eje vertical. Si la unidad no se sabe, vacío y «sin confirmar» |
| `source` | Web, id allí, enlace, autor, versión, fecha |
| `rights` | Derechos por parte (§3.1) |
| `sig` | Huella de lo leído, para no repetirlo |
| `solid` | Solo sólidos: nº de sólidos y caras, volumen, área, válido, si hay parámetros |
| `mesh` | Solo mallas: triángulos, vértices, partes, cerrada, UV, materiales, texturas y su tamaño |
| `rig` | Solo si trae: nº de huesos, tipo, formas de cara, animaciones, fps, duración |

Todo se mide; nada se inventa. Lo que no se puede leer queda vacío y no aparece como cero.

**Nivel de preparación** (§5 del encargo). Se propone con comprobaciones y lo confirma una persona:

| Nivel | Comprobación automática | Lo que decide una persona |
|---|---|---|
| Original (RAW) | Ninguna: es el punto de partida | — |
| Limpio | Sin triángulos nulos ni puntos sueltos, normales coherentes, unidades confirmadas | Que las partes tengan sentido |
| Producción | UV sin solapes, materiales y texturas presentes | Que la topología sirva para su uso |
| Listo para animar | Esqueleto, pesos que suman 1, ningún punto sin hueso | Que doble bien |
| Paramétrico | Receta propia que se rehace en todo su margen | — |

La «calidad de topología» no se convierte en una nota: se dan datos (porcentaje de cuadriláteros, puntos con más de cinco
aristas) y se dejan a juicio de quien mira.

#### Piezas para ensamblajes (D-240)

Un tornillo, una bisagra o una pata entra en un ensamblaje como **pieza repetida**: se guarda una vez y se coloca muchas.
Para eso la ficha lleva `meta["m3d"]["part"]`:

| Dato | Ejemplo | Para qué |
|---|---|---|
| `joints`: puntos de unión con nombre, cada uno con origen, eje y giro de referencia, en mm | «asiento de la cabeza», «eje de la rosca» | Colocar la pieza con un gesto |
| Clase de cada punto: `axis`, `plane`, `axis_plane` o `point`; diámetro y sentido si es un eje | Eje de 4 mm, macho | Proponer solo agujeros que encajan |
| Referencia a la cara o al eje del sólido, con la regla de FORMS | Cara «f2/end» | Si la pieza cambia y la referencia se pierde, **se dice** |
| `variant` | M4 × 16 | Qué fila de la tabla de medidas es |
| `size_mm`, volumen | 7 × 7 × 20 mm | Lista de piezas y choques |
| `material`: nombre y, si se conoce, densidad | Acero inoxidable | Lista, peso y aspecto en RENDER |
| `bom`: referencia, fabricante, unidad y si se compra o se fabrica | «Se compra», por unidades | Lista de piezas |
| `source`, `rights`, versión y huella | Los de siempre | Origen y licencia del conjunto |

- **Quién pone los puntos:** en recetas nuestras vienen de serie. En un STEP ajeno, PhootFlow propone los ejes de cilindros
  y las caras planas, y una persona los nombra una vez. Sin puntos, la pieza también se puede colocar eligiendo caras.
- **La pieza se fija por su huella.** Si cambia en la biblioteca, el ensamblaje avisa y se actualiza con un botón; nunca solo.
- **La licencia del conjunto es la suma:** una pieza de licencia desconocida impide entregar o compartir el ensamblaje, y se
  dice cuál es. La lista de créditos sale sola.
- **Una malla** sirve de pieza de referencia. No tiene caras exactas: sus puntos se ponen a mano y no sale como sólido en STEP.

### 5.3 Dónde vive un modelo y quién lo baja

| Caso | Dónde queda | Quién lo mueve |
|---|---|---|
| Modelo que ya tienes | Donde está; LIBRARY solo lo apunta | Nadie |
| Modelo de una web | **Tu equipo**, en tu carpeta «Biblioteca 3D» (se elige; `storage/config` decide si se copia a tu nube) | **Tu PhootFlow, directamente desde la web original** |
| Modelo creado con IA en SCULPT (D-239) | Tu equipo, como **activo tuyo** | Nadie: se crea en tu PC. Guarda el dibujo de origen, el modelo usado con su versión y su huella |
| Modelos incluidos con PhootFlow | En la instalación, muy pocos y ligeros: hechos por nosotros o CC0 | Nosotros |
| Modelo de tu equipo de trabajo | El almacenamiento de la empresa, con COLLABORATION | Su almacenamiento |

Nunca pasa por un servidor nuestro: ni archivo, ni miniatura, ni lo que buscas. Cada descarga guarda el original intacto, una
copia del texto de la licencia y la huella. Si la web desaparece, tu modelo y su procedencia siguen contigo.

### 5.4 Contrato de un conector

`buscar(texto, filtros)` → fichas con miniatura, licencia y tamaño · `detalle(id)` · `bajar(id, calidad)` → archivos a una
carpeta de paso · `derechos(id)` → partes con su prueba. Reglas:

- Lista fija de webs, HTTPS y tope de tamaño. **Una URL pegada** solo admite formatos conocidos, por su contenido y no por su
  nombre, y queda como licencia desconocida hasta que alguien la rellene.
- La licencia y el tamaño se ven **antes** de bajar. Sin licencia, no se ofrece «Bajar».
- Respeta sus límites de uso y se identifica como PhootFlow. Las claves de cuentas, en `storage/secrets.py`.
- **Importación en bloque:** solo de carpetas propias. De una web, los elegidos uno a uno, con un tope por tanda.

### 5.5 Seguridad

Valen las reglas de §6.7 y §6.13 del documento 3D: todo archivo es ajeno, con topes de memoria y triángulos; los ZIP, sin
rutas fuera y con límite al descomprimir; STEP, IGES y BREP, solo en el proceso aparte; nada dentro de un modelo se ejecuta.
Un `.py`, `.scad`, `.FCMacro`, `.blend` o `.mel` **no se abre jamás**.

### 5.6 Visor

El de `render3d` ya hace casi todo lo que pide el §7 del encargo:

| Función | Hoy |
|---|---|
| Girar, acercar, desplazar; frente, lado, planta e isométrica; una o cuatro vistas | Sí [C] |
| Alambre y aristas, sólido, material, rayos X, cuadrícula | Sí [C] |
| Medir, seleccionar objetos y caras, aislar una pieza | Sí [C] |
| Caja con medidas y ficha geométrica en pantalla | Falta |
| Esqueleto y animación | Falta: llega con Personajes |

**Three.js: no en el escritorio.** Medido aquí: 500.000 triángulos en cuatro vistas, 13,4 ms por imagen (la peor, 23) [C].
Three.js exigiría incrustar un navegador entero (Qt WebEngine), con otro pintor y materiales que no coinciden con RENDER, y a
cambio de ninguna función que falte. Sí es la elección correcta para enseñar modelos en un **portal web** (documento 3D §3.8).
Para la app móvil ya hay un visor WebGL2 propio.

**A mejorar antes de catálogos grandes:** elegir con el ratón en una malla de 500.000 triángulos tarda 0,10–0,16 s [C].

### 5.7 Parámetros

Un modelo paramétrico es **nuestra receta** (`.pfform`), nunca un script. `forms/params.py` ya guarda números con nombre y
cuentas seguras [C]. Se añade la descripción para la interfaz:

```json
{"alto_asiento": {"value": 450, "type": "dimension", "unit": "mm", "min": 380, "max": 520, "step": 5,
                  "label": "Altura del asiento", "group": "Asiento"},
 "patas": {"value": "rectas", "type": "enum", "choices": ["rectas", "conicas"], "label": "Patas"}}
```

| Tipo pedido | Cómo | Cuándo |
|---|---|---|
| Entero, decimal, medida, ángulo | Número con unidad, límites y paso | Con FORMS v1 |
| Sí/no y opciones | Encienden o apagan operaciones | Con FORMS v1 |
| Material, color | No cambian la forma: pasan a RENDER | Con FORMS v1 |
| Texto, vector | Grabados y direcciones | Después |

Las medidas escritas siempre mandan sobre los límites **avisando**, no en silencio. Las variantes («mesa 120, 160 y 180») son
una tabla de valores sobre la misma receta, no copias.

**La silla del encargo no se puede hacer aún:** hoy una pieza tiene un solo cuerpo [C]. Llega con los ensamblajes (D-240,
después de FORMS v1). Las primeras recetas realistas son
soportes, placas, cajas, perfiles y arandelas.

---

## 6. Módulos, espacios e IA

### 6.1 Quién usa qué

| Destino | De FORMS 3D | De SCULPT 3D | Nota |
|---|---|---|---|
| **RENDER** | Cuando haya STEP | GLB y OBJ, **ya** | Primer beneficiado: decorados, objetos y luz |
| **FORMS** | Piezas y recetas | Malla como referencia | Después de FORMS v1 |
| **SCULPT v1** (D-190) | Triangulado | Bases para esculpir | Sin esqueletos en su v1: la biblioteca tampoco los promete |
| **Personajes** (D-206) | — | Cuerpos, esqueletos, movimiento | Su fase 1 es 2D: no espera a esto |
| **FASHION** | Botones, hebillas | Cuerpo común, calzado | La ropa 3D ajena no se convierte en patrón: es solo una malla |
| **TATTOO** | — | Cuerpo común | Mismo cuerpo que FASHION |
| **PRODUCT, SIGNAGE** | Envases, soportes | Objetos, vehículos | Un coche ajeno nunca sirve como plantilla de producción |
| **Mobiliario** (D-203) | Herrajes, perfiles, muebles | Decoración | Fabrica con lo exacto |
| **Arquitectura** (D-204) | Puertas, ventanas | Plantas, mobiliario | **La misma biblioteca de muebles**, no otra |
| **Impresión 3D** (D-202) | 3MF y STL | STL cerrados | Avisa si la malla está abierta |

**Cuerpo humano común (D-207, D-208).** Es un motor con reguladores, no un modelo más: un solo cuerpo que usan FASHION, TATTOO
y Personajes. La biblioteca guarda sus **ajustes** (complexión, talla, pose) y su origen. Los niños del §4.2 piden decisión
expresa (BL-10).

**La prueba final D-231** encaja sin cambios: cada paso ya queda unido a su original con `derived_from`, y los créditos de
todas las piezas se suman en el vídeo.

### 6.2 PHOOTFLOW AI

Acciones de `actions/` marcadas `ai=True`, sin sistema nuevo (D-163, D-164):

| Acción | Permiso |
|---|---|
| Buscar por texto, medida o licencia; comparar | Libre: solo mira |
| Poner un modelo de la biblioteca en el proyecto abierto | Se deshace |
| Cambiar parámetros o crear variantes, **siempre en una copia** | Se deshace |
| Bajar un modelo de una web | **Pregunta**: licencia, autor y tamaño a la vista |
| Compartir, entregar o cambiar una licencia | **Pregunta siempre**; la licencia solo la cambia una persona |
| Borrar un original o ejecutar un script | **Nunca** |

«Busca un engranaje de 40 mm» es un filtro por medida, y no necesita IA de pago. «Un sillón antiguo» sí: hoy LIBRARY solo
reconoce 38 etiquetas fijas; buscar con texto libre exige añadir la mitad de texto de CLIP, en local (BL-07).
«Crear una criatura» no es de la biblioteca: es D-238 y D-239, segundo paso de SCULPT. Lo creado sí entra en ella, marcado como
hecho con IA (D-112).

Los modelos bajados **no se usan para entrenar nada**.

---

## 7. Plan, riesgos y dependencias

### 7.1 Fases

| Fase | Contenido | Se puede empezar |
|---|---|---|
| **B0** | Este documento y tus decisiones | Ahora |
| **B1. Mis modelos 3D** | Tipos, ficha, miniaturas, visor en LIBRARY, licencia por partes, filtros por medida y licencia, favoritos, lista, bloqueo al compartir. Solo GLB y OBJ | Con B0 aprobado. RENDER ya está en el carril |
| **B2. Poly Haven** | Contrato de conector, leer `.gltf`, bajar modelos, fotos 360° y texturas; créditos | Tras B1 |
| **B3. FORMS 3D** | STEP, IGES y `.pfform`; parámetros con ficha; una docena de recetas propias; STL y 3MF | **Tras FORMS v1** |
| **B3 bis. Piezas de ensamblaje** | Puntos de unión, tabla de medidas, tornillería y herrajes propios | **Tras los ensamblajes de FORMS** (D-240) y antes de Mobiliario |
| **B4. SCULPT 3D** | Mallas para esculpir, PLY, niveles de preparación | **Tras SCULPT v1** |
| **B5. Cuerpos y movimiento** | Cuerpo común en la biblioteca, esqueletos, animación, Rocketbox | Con el cuerpo común y Personajes |
| **B6. IA** | Búsqueda por texto libre y acciones | Con el motor de herramientas de PHOOTFLOW AI |
| **B7. Más fuentes** | FreeCAD-library, ambientCG, Sketchfab, según se use | Una a una |

**No retrasa a nadie:** B1 y B2 usan solo lo que RENDER ya tiene. FORMS v1 y SCULPT v1 no esperan a la biblioteca, y la
biblioteca no promete nada suyo antes de que existan.

**B1 está terminado cuando:**

- 1.000 modelos sintéticos se leen en segundo plano sin parar la ventana, y al volver a abrir no se releen.
- Cada ficha coincide con lo que mide RENDER.
- Un modelo sin licencia no sale por ninguna vía de compartir: portal, enlace, paquete de marca ni ZIP.
- Un archivo dañado queda marcado y no cierra nada.
- Quitar una ficha no borra el archivo.

### 7.2 Riesgos

| Riesgo | Gravedad | Respuesta |
|---|---|---|
| Repartir un modelo sin permiso | **Alta** ⚖ | Derechos por parte, bloqueo por defecto, copia de la licencia, revisión legal de D-195 |
| Licencia mal declarada por quien lo subió | Alta | «Declarada» no es «comprobada»; retirar un modelo es un paso y avisa dónde se usa |
| Una web cambia sus reglas o cierra | Media | Conectores sueltos; lo bajado sigue funcionando |
| Disco lleno | Media | Tamaño antes de bajar, calidad 1K por defecto, tope y aviso |
| Archivo malicioso o enorme | Alta | §5.5 |
| Demasiado alcance: unas 17 categorías y 100 subtemas | **Alta** | Categorías como datos y solo las que tengan contenido |
| Catálogo con modelos flojos | Media | Pocas fuentes y buenas; sin colecciones automáticas |
| Unidades equivocadas | Media | Se preguntan; nunca se suponen |
| OCCT en el `.exe` y Smart App Control | Media | Solo afecta a B3; pendiente en FORMS |
| Un modelo sin licencia sale por el paquete de marca o una galería de Flow | Media (hoy, ninguno) | Esos dos caminos no consultan `Catalog.privacy`: el bloqueo de B1 vale para COLLABORATION. Hoy ni el paquete (`brand_core.package`) ni las galerías (`flow_share`) admiten modelos 3D; **el día que los admitan**, que pregunten a `Catalog.privacy` o a `library.models3d.share_block` antes de incluirlos |

### 7.3 Dependencias

- **B1 y B2, ninguna biblioteca nueva.** La IA de texto de B6 sí añade un modelo descargable.
- B3 necesita el paquete de OCCT (D-184), que aún no tiene distribución decidida.
- La revisión legal (D-195) va **antes de repartir** B2 o cualquier modelo incluido.
- Interfaz nueva: necesita maqueta aprobada por David antes de programarse.

### 7.4 Lo que no se ha comprobado

- Los términos de CMU, Mixamo, Smithsonian, Z-Anatomy, TraceParts, McMaster y GrabCAD no se han leído enteros en su página.
- Leer FCStd sin FreeCAD es una deducción, sin prueba.
- No se ha abierto ningún modelo de estas fuentes: su calidad está sin valorar.
- El tamaño que ocupará una biblioteca real. Como único dato, una butaca de Poly Haven en 1K ronda 0,8 MB [C].

---

## 8. Decisiones para David

| Nº | Pregunta | Opciones | Recomendación |
|---|---|---|---|
| **BL-01** | ¿Una biblioteca o dos? | A. Un catálogo con dos vistas · B. Dos bibliotecas separadas | **A.** Evita repetir búsqueda, licencias y modelos |
| **BL-02** | ¿Dónde se guardan los modelos bajados? | A. Carpeta «Biblioteca 3D» tuya, que eliges · B. Dentro de cada proyecto · C. En nuestra nube | **A.** C va contra la regla 0; B repite archivos |
| **BL-03** | ¿Quién los baja? | A. Tu PhootFlow, uno a uno, desde la web original · B. Nosotros los reunimos y repartimos | **A.** B nos convierte en distribuidores de cada licencia |
| **BL-04** | Modelo con licencia desconocida | A. Se usa en privado con aviso; no se comparte ni se entrega · B. No se puede importar · C. Solo avisar | **A** |
| **BL-05** | Modelos no comerciales (NC) | A. No ofrecerlos en las búsquedas; si traes uno tuyo, avisar · B. Ofrecerlos con aviso | **A.** Casi todo lo que haces es para clientes |
| **BL-06** | Primera fuente | A. Poly Haven · B. FreeCAD-library · C. Sketchfab · D. Objaverse | **A.** Todo CC0, con API que admite uso comercial, y RENDER lo aprovecha ya |
| **BL-07** | Búsqueda por texto libre | A. Local, añadiendo la parte de texto de CLIP, en B6 · B. Con IA de pago · C. Solo palabras y filtros | **A**, y hasta entonces C |
| **BL-08** | Modelos incluidos de serie | A. Pocos: recetas nuestras y algún CC0 ligero · B. Ninguno · C. Una colección grande | **A**, tras la revisión legal |
| **BL-09** | ¿Por dónde empezar? | A. B1 «Mis modelos 3D» y luego Poly Haven · B. Esperar a FORMS v1 y SCULPT v1 · C. Todo a la vez | **A.** Útil ya y sin quitar tiempo a FORMS ni SCULPT |
| **BL-10** | Cuerpos de niños | A. Solo para ropa y siempre con ropa base; nunca en TATTOO · B. No incluirlos · C. Como los adultos | **A**, y revisarlo con el abogado ⚖ |

Criterios técnicos que se aplican salvo que digas lo contrario: OCCT como único motor exacto; ni FreeCAD, ni OpenSCAD, ni
CadQuery dentro del programa; Three.js solo para una web futura; nunca se ejecuta código de un modelo.
