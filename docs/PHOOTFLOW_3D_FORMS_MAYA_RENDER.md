# PhootFlow 3D: FORMS, MAYA y RENDER

Auditoría y arquitectura recomendada. 22/12/2026. **Solo documento**: no se ha cambiado código, dependencias, catálogo,
licencias ni base de datos, y no se ha instalado nada. Las pruebas de concepto (§9) están diseñadas, no hechas.

Cómo leer las afirmaciones:

- **[C]** comprobado: visto en este repositorio, en este PC o en la API o el archivo oficial del proyecto.
- **[D]** documentado: lo dice el proyecto o su documentación; no lo hemos probado.
- **[I]** inferido: conclusión nuestra a partir de lo anterior.
- **⚖** necesita revisión jurídica. Nada de lo que sigue es asesoramiento legal ni una garantía.

«MAYA» es un nombre de trabajo: tiene riesgo de marca alto (§10.3 y decisión 3D-1).

---

## 1. Resumen ejecutivo

**Se puede hacer, pero no son tres programas nuevos del mismo tamaño.** RENDER es una ampliación de algo que ya existe,
FORMS es viable si no escribimos el motor de sólidos, y MAYA completo (escultura, esqueletos y animación al nivel de
Blender o Autodesk Maya) no es realista. Sí lo es un MAYA acotado que convierte dibujos de VECTOR en 3D.

| | Qué usar | Qué hacemos nosotros | Dificultad | Confianza |
|---|---|---|---|---|
| **FORMS** | Open CASCADE (OCCT) en un proceso aparte | Árbol de operaciones, bocetos, interfaz, enlace con VECTOR | Alta | Media-alta |
| **MAYA** | Manifold, xatlas, un retopologizador permisivo; IA externa solo opcional | Documento de malla, volumen a partir de capas, relación 2D↔3D | Muy alta si es completo; media si es acotado | Media |
| **RENDER** | `render3d/` (propio) para la vista; Blender/Cycles **instalado por el usuario** para alta calidad | PBR, HDRI, escenas, materiales, cola | Media | Alta en la vista, media en alta calidad |

Lo más importante:

1. **No partimos de cero.** Ya hay visor OpenGL, lector y escritor GLB, simulación de tela, giro en vídeo y un paquete
   común `render3d/`, aunque ese paquete **está sin terminar y sin guardar en git** [C].
2. **El stack del encargo no es el nuestro.** PhootFlow no es un SaaS: es un programa de Windows en Python y Qt. No hay
   FastAPI, Next.js, Redis ni MinIO, y no hacen falta ahora (§2.3).
3. **La IA de imagen a 3D no va a correr en este PC.** Los modelos buenos piden NVIDIA y la tarjeta es una AMD RX 6800.
   Solo TripoSR admite CPU, y su calidad es de 2024 (§3.6).
4. **Hay licencias que descartan opciones enteras.** Hunyuan3D excluye la Unión Europea; TRELLIS.2 arrastra piezas de
   NVIDIA de uso no comercial; Blender y SolveSpace son GPL y no pueden ir dentro del programa (§5).
5. **El riesgo técnico número uno es Windows, no el 3D.** Smart App Control ya bloqueó una DLL sin firmar en este PC
   [C]. OCCT son 47,5 MB de binarios sin firma comprobada. Es lo primero que hay que probar.
6. **Orden recomendado:** cerrar los módulos actuales → terminar `render3d/` → RENDER → FORMS → MAYA acotado → IA.

---

## 2. Estado actual de PhootFlow

### 2.1 Lo que ya existe en 3D

| Pieza | Qué hace | Estado |
|---|---|---|
| `fashion_gl.py` | Visor OpenGL 3.3 de prendas: sombras, luz de estudio, tono ACES, escenas y sombras proyectadas, imagen fuera de pantalla | En git; con cambios de otra sesión sin guardar [C] |
| `fashion_mesh.py`, `fashion_sim.py` | Malla desde el patrón 2D y caída de tela (PBD) | En uso [C] |
| `fashion_export3d.py` | Escritor GLB con normales, UV y textura; vídeo girando de 6 s | En git [C] |
| `render3d/` | Cámara, OpenGL, selección con rayo, lectores GLB/OBJ, pintor de superficies (pintura, vinilo, cromo, cristal, goma, plástico) | **Sin terminar y sin guardar en git** [C] |
| `signage/mesh3d.py` | Vehículo en 3D desde su ficha | **Sin guardar en git** [C] |
| `scene_compose.py`, `product/scene.py` | Composición 2D de un producto en una escena | **Sin guardar en git** [C] |
| `../PhootFlow-Mobile` (`viewer.ts`) | Visor WebGL2 propio de prendas | Sin Three.js ni Babylon.js [C] |

Límites de `render3d/` hoy [C]: el lector GLB solo trae posiciones, normales e índices (sin UV, materiales, texturas,
esqueletos ni animación); no hay material PBR metal-rugosidad completo, ni HDRI; la selección recorre todos los
triángulos, sin estructura de aceleración. Es la base correcta, no un motor acabado.

### 2.2 Lo que se reutiliza sin escribirlo otra vez

| Necesidad | Servicio existente | Qué le falta |
|---|---|---|
| Trabajos en segundo plano | `ai_core/jobs.py` (progreso, avisos, cancelar) | Son hilos en memoria: no sobreviven a un cierre ni lanzan procesos aparte |
| Acciones, Ctrl+K, recetas, IA | `actions/registry.py`, `actions/bind.py` | 541 acciones registradas; falta el paso de parámetros (D-163) |
| Aprobaciones | `approval.py` | Nada: ya tiene coste, envío fuera y fabricación como reglas fijas |
| Historial y ramas | `history/` | Los datos grandes (mallas) deben ir por huella, no dentro del JSON |
| Identidad de archivos | `storage/registry.py` (id estable y versión por SHA-256) | Nada |
| Catálogo y relaciones | `library/`: ya existen los tipos `model3d` y `material` y la relación «es el modelo 3D de» | Tipos para sólido, escena y render; extensiones STEP e IGES |
| Enlace entre módulos | `graphics_vector_link.py` (huella y «Actualizar desde VECTOR»), `shell_open.open_in` con vuelta | Aplicarlo a 3D |
| SVG seguro | `vector_svg.parse_svg(untrusted=True)`, `sanitize` | Nada |
| Derechos y puerta | `derechos.py`, `workspaces/gate.py` | Altas cuando David apruebe |

### 2.3 El stack citado frente a la realidad

| Citado | Realidad [C] | Qué hacer |
|---|---|---|
| SaaS | Programa de escritorio; Supabase solo para licencias | Mantener local primero (D-01) |
| FastAPI | No está en el código de este repo | **No añadirlo.** Un proceso trabajador local hace su papel |
| Next.js / React | La app móvil es Preact + Capacitor | Solo importaría para un portal web futuro |
| PostgreSQL / pgvector, Neon | Supabase con esquema propio; el catálogo local es SQLite | No hace falta para 3D |
| Redis | No | La cola local basta mientras no haya servidor |
| MinIO | No | Choca con la regla 0: no alojamos archivos de clientes (D-49) |
| Docker, Vercel | No para el programa | Docker, solo si alguien monta su propio servidor de render |

El entorno de Capture Live sí documenta una arquitectura de servidor distinta; es otro proyecto y no se mezcla aquí.

### 2.4 Equipo y entorno

- AMD Radeon RX 6800 (RDNA2), Ryzen 5 5600X, 32 GB de RAM, Windows 11. **Sin CUDA.** Blender y FreeCAD no están
  instalados [C].
- Python: **3.11 en este PC, 3.12 en la compilación oficial** (`build.yml`); la instalación con código fuente acepta
  3.11 o superior [C]. Importa: varios paquetes CAD exigen 3.12 (§3.2).
- `requirements.txt` no tiene ninguna librería 3D [C].

---

## 3. Auditoría de repositorios

Datos consultados el 22/12/2026 en la API de GitHub, PyPI y Hugging Face y en los textos de licencia, salvo que se diga
otra cosa.

Categorías que usamos: **código** (se puede copiar o adaptar), **biblioteca** (motor que se integra), **proceso** (programa
aparte), **referencia** (solo estudiar), **fuera**.

### 3.1 Motor de sólidos y aplicaciones CAD

Un **motor** calcula geometría (OCCT). Una **aplicación** añade interfaz, árbol, bocetos y documentos (FreeCAD, que por
dentro usa OCCT). Integrar FreeCAD para tener un motor sería meter un programa entero dentro de otro.

| Proyecto | Versión y actividad | Licencia | Categoría | Valoración |
|---|---|---|---|---|
| [OCCT](https://github.com/Open-Cascade-SAS/OCCT) | V8_0_2, nov. 2026, activo | LGPL-2.1 con [excepción](https://github.com/Open-Cascade-SAS/OCCT/blob/master/OCCT_LGPL_EXCEPTION.txt) | **Biblioteca** | El único motor B-Rep abierto y completo que vemos viable |
| [FreeCAD](https://github.com/FreeCAD/FreeCAD) | 26.3, dic. 2026, muy activo | LGPL-2.1 | **Referencia** | Modelo de documento, naming topológico y casos difíciles |
| [OCP](https://github.com/CadQuery/OCP) / [`cadquery-ocp-novtk`](https://pypi.org/project/cadquery-ocp-novtk/) | 8.0.1.1.0 | Apache-2.0 (enlace) + OCCT LGPL dentro | **Biblioteca** | Enlace Python recomendado: 47,5 MB, Windows, Python 3.11–3.14 |
| [CadQuery](https://github.com/CadQuery/cadquery) | 2.8.0 | Apache-2.0 | Código/referencia | Exige OCP < 8 y arrastra dependencias; mejor usar OCP directo |
| [build123d](https://github.com/build123d/build123d) | 0.15.0 | Apache-2.0 | Código/referencia | Buena API; exige Python 3.12 |
| [pythonocc-core](https://github.com/tpaviot/pythonocc-core) | 8.0.1.2 | LGPL-3.0 | Fuera | OCP cubre lo mismo con enlace permisivo |
| [opencascade.js](https://github.com/donalffons/opencascade.js), [replicad](https://github.com/sgenoud/replicad) | El primero parado desde 2023 | LGPL-2.1 / MIT | Referencia | Solo interesaría en un CAD web |
| [SolveSpace](https://github.com/solvespace/solvespace) | v3.3 | GPL-3.0 | Fuera | Su solver contagiaría el programa |

### 3.2 Bocetos con restricciones y 2D técnico

| Proyecto | Datos | Licencia | Valoración |
|---|---|---|---|
| planegcs, [dentro de FreeCAD](https://github.com/FreeCAD/FreeCAD/tree/main/src/Mod/Sketcher/App/planegcs) | Resuelve punto, línea, círculo, arco, elipse, B-spline y sus restricciones [D] | LGPL-2.1 | **Biblioteca** candidata |
| [`planegcs` en PyPI](https://pypi.org/project/planegcs/) | 0.9.6; Windows **solo desde Python 3.12** [C] | LGPL-2.1+ | Vale en el .exe oficial, no en este PC tal cual |
| [ezdxf](https://github.com/mozman/ezdxf) | 1.4.5, muy activo | MIT | **Biblioteca** para leer y escribir DXF completo |
| [LibreDWG](https://github.com/LibreDWG/libredwg) | Activo | GPL-3.0 | Fuera del proceso |
| [Open Design Alliance](https://www.opendesign.com/pricing.md) | SDK comercial de DWG: 3.000 $ el primer año y 2.250 $ al año en el nivel Commercial, con límites; 7.500 $ y 4.500 $ en Sustaining | Propietaria | Aplazar. Si se deja de pagar se pierde el derecho a distribuir [D] |
| [LibreCAD](https://github.com/LibreCAD/LibreCAD), [QCAD](https://github.com/qcad/qcad) | Activos | La API no la clasifica; **no verificada** | Solo estudiar el uso |

### 3.3 Mallas

| Proyecto | Licencia | Categoría | Para qué |
|---|---|---|---|
| [Manifold](https://github.com/elalish/manifold) v4.0.0 (`manifold3d`, 1,2 MB) | Apache-2.0 | **Biblioteca** | Booleanas de malla fiables y mallas cerradas |
| [trimesh](https://github.com/mikedh/trimesh) 5.2.6 | MIT | **Biblioteca** o código | STL, 3MF, PLY y comprobaciones |
| [xatlas](https://github.com/jpcy/xatlas) (PyPI 0.0.11) | MIT | **Biblioteca** | UV automáticas. El original está parado desde 2024, pero es estable |
| [meshoptimizer](https://github.com/zeux/meshoptimizer) v1.3 | MIT | Biblioteca | Reducir y ordenar mallas |
| [OpenSubdiv](https://github.com/PixarAnimationStudios/OpenSubdiv) v3.8.0 | TOST-1.0 (Apache modificada) | Biblioteca, después | Superficies de subdivisión |
| [Assimp](https://github.com/assimp/assimp) v6.0.6 | BSD-3 (texto leído) | Biblioteca opcional | Importar formatos raros en el proceso trabajador |
| [libigl](https://github.com/libigl/libigl) | La API da GPL-3.0; parte es MPL. **Sin aclarar** | Fuera hasta aclararlo ⚖ | — |
| [CGAL](https://github.com/CGAL/cgal) | Mezcla de GPL, LGPL y comercial | Fuera | Demasiadas piezas GPL |
| [MeshLab / PyMeshLab](https://github.com/cnr-isti-vclab/PyMeshLab) | GPL-3.0 | Fuera | — |
| [mmg](https://github.com/MmgTools/mmg) | LGPL-3.0+ (texto leído) | Opcional | Remallado; no hace falta al principio |

### 3.4 Retopología, escultura y modelado

| Proyecto | Licencia | Valoración |
|---|---|---|
| [Instant Meshes](https://github.com/wjakob/instant-meshes) / [`pyinstantmeshes`](https://pypi.org/project/pyinstantmeshes/) | BSD-3 | **Primera opción**: 0,4 MB y Python 3.11. El original está parado desde 2022 |
| [AutoRemesher](https://github.com/huxingyi/autoremesher) 1.2.0 | MIT | Segunda opción, activa, a comparar en la POC |
| [QuadriFlow](https://github.com/hjwdzh/QuadriFlow) | MIT/BSD, con una parte LGPL evitable al compilar [D] | Alternativa |
| [quadwild-bimdf](https://github.com/cgg-bern/quadwild-bimdf), QRemeshify | GPL-3.0 | Fuera del proceso |
| [SculptGL](https://github.com/stephomi/sculptgl) | MIT, **archivado** | Código para estudiar o adaptar pinceles de escultura |
| [Dust3D](https://github.com/huxingyi/dust3d) | MIT | Referencia muy útil: modela personajes a partir de nodos y grosores |
| ArmorPaint ([armory](https://github.com/armory3d/armory)) | **No verificada** | Solo referencia |

### 3.5 Blender y Cycles

| | Blender | Cycles independiente |
|---|---|---|
| Repositorio | [blender/blender](https://github.com/blender/blender) | [blender/cycles](https://github.com/blender/cycles) |
| Licencia | GPL | Apache-2.0 |
| Usable hoy | Sí, muy maduro | **No como producto**: su documentación dice que no está listo para producción y no hay binarios [D] |
| AMD en Windows | HIP desde RX 6000, con driver reciente [[D](https://docs.blender.org/manual/en/latest/render/cycles/gpu_rendering.html)] | Igual, si se compila |
| En PhootFlow | **Proceso aparte, instalado por el usuario** | Observar |

- El manual de Blender dice que la GPL afecta al programa y no a las obras creadas con él, y que Blender no puede
  convertirse en un producto propietario [[D](https://docs.blender.org/manual/en/latest/getting_started/about/license.html)].
- La FSF considera que tuberías, sockets y línea de órdenes suelen separar dos programas, salvo que intercambien
  estructuras internas complejas [[D](https://www.gnu.org/licenses/gpl-faq.html#MereAggregation)].
- El FAQ de Blender apunta que un producto separado no debe usar su código **ni su API de Python**, sino producir datos
  para él (leído a través de un buscador; la página nos rechazó) ⚖. Consecuencia: el pequeño script que prepare la
  escena dentro de Blender debería publicarse aparte bajo GPL y recibir solo un GLB y un JSON.
- El paquete `bpy` 5.3.1 exige exactamente Python 3.13, pesa 356 MB y es GPL [C]. **Fuera.**

### 3.6 IA de 2D a 3D

| Modelo | Código / pesos | Equipo | Problema | Veredicto |
|---|---|---|---|---|
| [TripoSR](https://github.com/VAST-AI-Research/TripoSR) | MIT / MIT | ~6 GB; pasa a CPU si no hay CUDA [C, en `run.py`] | Calidad de 2024; exige PyTorch | Solo para la POC |
| [TripoSG](https://github.com/VAST-AI-Research/TripoSG) | MIT / MIT | CUDA ≥ 8 GB | Descarga RMBG-1.4, no comercial: habría que cambiarlo por BiRefNet (MIT) | Candidato con NVIDIA |
| [TRELLIS](https://github.com/microsoft/TRELLIS) | MIT / MIT | NVIDIA ≥ 16 GB | Submódulos con licencias propias; uno deriva de código no comercial | Candidato con NVIDIA ⚖ |
| [TRELLIS.2](https://github.com/microsoft/TRELLIS.2) | MIT / MIT | NVIDIA ≥ 24 GB, probado solo en Linux [D] | nvdiffrast y nvdiffrec: no comercial | Fuera del producto ⚖ |
| [Hunyuan3D-2.x](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1) | Licencia Tencent | 10–29 GB | **No se concede en la UE, Reino Unido ni Corea del Sur** | **Descartado** |
| [SF3D](https://github.com/Stability-AI/stable-fast-3d), [SPAR3D](https://github.com/Stability-AI/stable-point-aware-3d) | Stability Community | GPU | Gratis solo por debajo de 1 M$ de ingresos y con registro | Alternativa ⚖ |
| [SAM 3D Objects](https://github.com/facebookresearch/sam-3d-objects) | SAM License | GPU | Licencia propia y acceso con solicitud | Observar ⚖ |
| [PartCrafter](https://github.com/wgsxm/PartCrafter) | MIT | CUDA ≥ 8 GB | También usa RMBG-1.4 | Interesante: separa por partes |
| [Step1X-3D](https://github.com/stepfun-ai/Step1X-3D), [Direct3D-S2](https://github.com/DreamTechAI/Direct3D-S2), [Unique3D](https://github.com/AiuniAI/Unique3D), [Wonder3D](https://github.com/xxlong0/Wonder3D) | Apache-2.0 / MIT | CUDA | Mantenimiento desigual | Observar |

**Gaussian Splatting.** El [código original](https://github.com/graphdeco-inria/gaussian-splatting) no es comercial;
[gsplat](https://github.com/nerfstudio-project/gsplat) es Apache-2.0 pero pide CUDA; [SuperSplat](https://github.com/playcanvas/supersplat)
es MIT. Sirve para ver capturas de la realidad. **No produce una malla editable**, así que no resuelve VECTOR → MAYA.

**AMD en Windows.** La RX 6800 figura **sin soporte** en la tabla de compatibilidad de
[ROCm para Windows](https://rocm.docs.amd.com/projects/install-on-windows/en/latest/reference/system-requirements.html)
[D] y torch-directml no se actualiza desde 2024 [C]. Una RX 6800 sirve para dibujar y para Cycles, no para estos modelos.

**Servicios externos con clave.**

| Servicio | Funciones | Datos | Veredicto |
|---|---|---|---|
| Tripo | Imagen, varias vistas y texto a 3D; esqueleto automático | Términos del 13/11/2026: no entrena con entradas ni salidas de usuarios **de pago**; sí usa datos anonimizados | Candidato, compatible en principio con D-178 ⚖ |
| [Meshy](https://docs.meshy.ai) | Parecidas, con remallado y animación | Permite entrenar con clientes no Enterprise salvo exclusión por correo | No por defecto |
| Rodin | Sin verificar | Sin verificar | Sin evaluar |

### 3.7 Esqueletos y personajes

| Proyecto | Licencia | Valoración |
|---|---|---|
| [UniRig](https://github.com/VAST-AI-Research/UniRig) | MIT | CUDA ≥ 8 GB y depende de `bpy` (GPL): solo en un proceso aparte ⚖ |
| SkinTokens / TokenRig | MIT | Sucesor; NVIDIA ≥ 14 GB |
| [Puppeteer](https://github.com/Seed3D/Puppeteer) | Apache-2.0 | Observar |
| [RigNet](https://github.com/zhan-xu/RigNet) | GPL-3.0 | Fuera |
| [MPFB2 / MakeHuman](https://github.com/makehumancommunity/mpfb2) | Código GPL-3.0; recursos con licencia aparte (CC0 según el proyecto) | Los **recursos** podrían dar un cuerpo base ⚖; el código, no |

Varios de estos modelos se entrenaron con colecciones públicas de autoría variada. Una licencia MIT en los pesos no
aclara por sí sola el origen de los datos ⚖.

### 3.8 Visores y motores de render

| Proyecto | Licencia | Valoración |
|---|---|---|
| [Three.js](https://github.com/mrdoob/three.js) r188 | MIT | **Elegido si algún día hay portal web 3D** |
| [Babylon.js](https://github.com/BabylonJS/Babylon.js) 9.40.0 | Apache-2.0 | Excelente, pero no hace falta tener los dos |
| [model-viewer](https://github.com/google/model-viewer) v4.4.0 | Apache-2.0 | La forma más barata de enseñar un GLB en una web |
| [three-gpu-pathtracer](https://github.com/gkjohnson/three-gpu-pathtracer) | MIT | Alta calidad dentro del navegador; futuro |
| [LuxCore](https://github.com/LuxCoreRender/LuxCore) (`pyluxcore` 2.11.2, 82,6 MB) | Apache-2.0 | **Alternativa a Blender que sí se puede incluir**; falta probar AMD |
| [Mitsuba 3](https://github.com/mitsuba-renderer/mitsuba3) 3.9 | BSD | CPU o CUDA; orientado a investigación |
| [Filament](https://github.com/google/filament) v1.82 | Apache-2.0 | Muy buen PBR en tiempo real, pero en C++ y sin enlace Python oficial que hayamos visto. Referencia de sombreado |
| [Embree](https://github.com/RenderKit/embree), [Open Image Denoise](https://github.com/RenderKit/oidn) 2.5.1 | Apache-2.0 | OIDN quita ruido y admite AMD RDNA2 o posterior [D] |
| [OpenUSD](https://github.com/PixarAnimationStudios/OpenUSD) (`usd-core` 26.11, 13 MB) | TOST-1.0 | Intercambio de escenas, más adelante |
| [MaterialX](https://github.com/AcademySoftwareFoundation/MaterialX) 1.39.6 | Apache-2.0 | Referencia para no inventar nombres de materiales |
| [OpenColorIO](https://github.com/AcademySoftwareFoundation/OpenColorIO) 2.6.0 | BSD-3 | Solo si el color de cine lo pide; Studio ya tiene su gestión de color |

Materiales libres: [Poly Haven](https://polyhaven.com/license) y [ambientCG](https://docs.ambientcg.com/license/) publican
bajo CC0 [C].

---

## 4. Comparativa tecnológica

### 4.1 FORMS

| Opción | Precisión | Esfuerzo | Licencia | Tamaño | Resultado |
|---|---|---|---|---|---|
| **OCCT por OCP, en proceso aparte** | B-Rep exacto | Medio | LGPL, manejable | ~48 MB | **Recomendada** |
| FreeCAD sin ventana | B-Rep exacto | Bajo al inicio, alto después | LGPL | Muy grande | No: dependeríamos de su documento y sus versiones |
| Sólidos con mallas (Manifold) | Aproximada | Bajo | Apache | 1,2 MB | Solo respaldo: sin STEP ni redondeos exactos |
| Motor propio | — | Años | — | — | Descartada |

### 4.2 MAYA

| Opción | Ventaja | Inconveniente | Resultado |
|---|---|---|---|
| **Editor acotado propio + bibliotecas** | Integrado, relación 2D↔3D | No compite con Blender | **Recomendada** |
| Ida y vuelta con Blender del usuario | Escultura, UV, esqueletos y animación sin escribirlos | Depende de otro programa | **Recomendada como complemento** |
| Blender incrustado o su código | Potencia inmediata | GPL sobre el conjunto | Descartada |
| Modelador completo propio | Control total | Enorme; retrasaría todo PhootFlow | Descartada |

### 4.3 RENDER

| Necesidad | Opción recomendada | Alternativa | Por qué |
|---|---|---|---|
| Vista en escritorio | `render3d/` sobre QOpenGLWidget | QtWebEngine + Three.js | Ya existe; `docs/fashion_arquitectura.md` §6 descartó la segunda (unos 300 MB y puente JS) |
| Vista en móvil | `viewer.ts` propio | Three.js | Funciona; cambiar solo si crece |
| Portal web futuro | `model-viewer` o Three.js | Babylon.js | Uno solo, y cuando haga falta |
| Alta calidad | Blender/Cycles del usuario | `pyluxcore` incluido | Cycles independiente aún no está listo |

**Three.js o Babylon.js.** Los dos valen y sus licencias son permisivas. Three.js es más pequeño y tiene más comunidad
(122.000 estrellas frente a 26.700 [C]); Babylon trae más herramientas de serie. Como solo necesitaríamos ver un GLB,
Three.js basta. **Usar ambos no aporta nada.**

---

## 5. Matriz de licencias

### 5.1 Las seis situaciones

| Situación | Ejemplo | Qué obliga, en general |
|---|---|---|
| 1. Código reutilizable | SculptGL (MIT), three-gpu-pathtracer | Conservar el aviso de copyright |
| 2. Programa independiente | Blender lanzado por PhootFlow | Si no lo distribuimos ni compartimos estructuras internas, el riesgo es bajo ⚖ |
| 3. Motor como biblioteca | OCCT, Manifold | LGPL: permitir sustituir la biblioteca, dar su licencia y el acceso a su código. Permisivas: aviso |
| 4. Código modificado | Un OCCT o planegcs parcheado | LGPL: publicar esas modificaciones |
| 5. Dependencias | PyTorch, nvdiffrast, RMBG | Mandan aunque el proyecto principal sea MIT |
| 6. Modelos y pesos | Hunyuan3D, SF3D | Licencia propia, separada del código; mirar territorio, ingresos y datos |

### 5.2 Riesgo por componente

| Componente | Licencia | ¿Producto cerrado de pago? | Riesgo legal | Riesgo técnico |
|---|---|---|---|---|
| OCCT + OCP | LGPL-2.1 con excepción / Apache-2.0 | Sí, con condiciones ⚖ | Medio-bajo | **Alto** (Smart App Control, fallos nativos) |
| planegcs | LGPL-2.1 | Sí, con condiciones ⚖ | Medio-bajo | Medio (Python 3.12) |
| Manifold, trimesh, xatlas, Instant Meshes | Apache / MIT / BSD | Sí | Bajo | Bajo-medio |
| ezdxf | MIT | Sí | Bajo | Bajo |
| Blender externo | GPL | Sí, sin incluirlo ⚖ | Medio | Medio (versiones) |
| `bpy`, SolveSpace, PyMeshLab, LibreDWG, quadwild | GPL | No dentro del programa | **Alto** | — |
| LuxCore, OIDN | Apache-2.0 | Sí | Bajo | Medio |
| Three.js, model-viewer | MIT / Apache-2.0 | Sí | Bajo | Bajo |
| TripoSR | MIT + MIT | Sí ⚖ (datos) | Medio | Alto en AMD |
| TRELLIS.2, 3DGS original, RMBG | Partes no comerciales | No | **Alto** | Alto |
| Hunyuan3D | Excluye la UE | **No** | **Muy alto** | — |
| Tripo (servicio) | Términos comerciales | Con clave del usuario ⚖ | Medio | Medio (dependencia) |

### 5.3 Qué supone la LGPL en la práctica

1. Usar OCCT **sin modificar**; si se parchea, publicar el parche.
2. Que sus DLL se puedan sustituir. El .exe actual se compila como **un solo archivo** (`--onefile`) y también en carpeta
   (`--onedir`) [C]. Un archivo único dificulta la sustitución ⚖. **Mejor: componente descargable aparte**, en su carpeta
   y con huella SHA-256, como los modelos de IA.
3. Aviso visible de OCCT, texto de la licencia y enlace al código exacto de esa versión.
4. El proceso aparte ayuda a separar y a aguantar fallos, pero **no elimina** las obligaciones por distribuir la DLL.

**Gratis o de pago no cambia nada de esto:** las licencias se aplican al distribuir, se cobre o no. Cobrar con LGPL,
Apache, MIT o BSD está permitido; lo no comercial queda fuera también en la versión gratuita si forma parte de un
producto comercial ⚖.

### 5.4 Compatibilidad con PhootFlow

El repositorio es público [C] y GitHub clasifica su licencia como «Other» [C]. Antes de distribuir OCCT conviene que el
abogado confirme la licencia propia de PhootFlow y un archivo único de avisos de terceros. SaaS no aplica hoy; si algún
día hubiera servidor, GPL y AGPL se tratan de forma distinta y habría que repetir esta revisión.

---

## 6. Arquitectura recomendada

### 6.1 Diagrama

```
                    Shell · Ctrl+K · Academy · asistente
                                   │
                  actions/  +  approval.py  +  derechos (puerta)
                                   │
   VECTOR ──enlace──► FORMS ◄──malla──► MAYA ──modelo──► RENDER ──imagen──► GRAPHICS / FLOW / PRODUCT
      │  (.pfvector)    (.pfform)         (.pfmesh)        (.pfscene)            │
      └───────────────────────────── «Actualizar desde…» ◄──────────────────────┘
                                   │
 ┌──────────────────────────  3D CORE  (sin Qt salvo la vista)  ──────────────────────────┐
 │ geometría · escena · materiales · cámaras · importar/exportar · vista (render3d)       │
 └───────────────┬──────────────────────────────┬─────────────────────────┬───────────────┘
                 │                              │                         │
          ai_core/jobs                    history/ · storage/          library/
     (cola + procesos aparte)            (versiones por huella)   (tipos y relaciones)
        │          │         │
   trabajador   trabajador   proveedor externo
      CAD        render      de IA (con clave)
     (OCCT)    (Blender o
                LuxCore)
```

### 6.2 3D CORE: qué es cada pieza

| Pieza pedida | Forma | Ya existe | Falta |
|---|---|---|---|
| Geometry Engine | Biblioteca de mallas + **proceso** CAD | `fashion_mesh`, `signage/mesh3d`, `render3d/pick` | OCCT, booleanas, aceleración |
| Scene Manager | Biblioteca sin Qt | Escenas de FASHION | Documento `.pfscene` |
| Material System | Biblioteca + datos JSON | 6 acabados en `render3d/surface`, telas de FASHION | PBR y texturas |
| Camera System | Biblioteca | `render3d/camera` | Focal real, profundidad de campo, recorridos |
| Asset Pipeline | Biblioteca + trabajador | Lectores GLB/OBJ | UV, materiales, STL/3MF/STEP |
| 3D Viewport | Interfaz | `render3d/surface`, `fashion_gl` | Manipuladores, varias vistas, HDRI |
| Export Engine | Biblioteca | `fashion_export3d` | Unificar con `render3d` |
| Render Engine | Vista: biblioteca. Alta calidad: **proceso** | Imagen fuera de pantalla | Adaptador Blender/LuxCore |
| Versioning | **Servicio existente** | `history/`, `storage/registry` | Datos grandes por huella |
| Library Integration | **Servicio existente** | Tipos `model3d` y `material` | Adaptadores |

**3D CORE no es un entorno ni un servicio nuevo.** Es `render3d/` terminado y ampliado, con módulos al lado. No se crea
otro catálogo, historial, cola ni sistema de permisos.

### 6.3 Reparto de responsabilidades

| | Es dueño de | No hace |
|---|---|---|
| **VECTOR** | Dibujo 2D, medidas y contornos | Geometría 3D |
| **FORMS** | Sólidos exactos, árbol de operaciones, fabricación | Escultura, materiales de presentación |
| **MAYA** | Mallas, UV, personajes, partes | Cotas exactas, STEP |
| **RENDER** | Escenas, luces, cámaras, materiales aplicados, imágenes y vídeos | Editar geometría |
| **FASHION, SIGNAGE** | Su prenda o vehículo | Tener otro motor de render |

### 6.4 Documentos y formatos

| Uso | Formato | Contenido |
|---|---|---|
| Sólido editable | `.pfform` (JSON) | Parámetros, bocetos, operaciones, materiales por cuerpo, enlaces |
| Malla editable | `.pfmesh` (JSON + bloques binarios por SHA-256) | Partes, topología, UV, enlaces |
| Escena | `.pfscene` (JSON) | Modelos por referencia, cámaras, luces, materiales, tomas |
| Caché de sólido | BREP | Regenerable: se puede borrar |
| Caché de vista | GLB | Regenerable |
| **Entre módulos** | **GLB** | Ya lo leemos y escribimos en parte |
| Sólidos hacia fuera | STEP; IGES solo por compatibilidad | Exacto |
| Impresión 3D | 3MF preferido, STL | Malla cerrada, con unidades en 3MF |
| 2D técnico | DXF, SVG | Contornos y cotas |
| Escenas hacia fuera | USD, después | Cuando un cliente lo pida |
| FBX | Fuera | Cerrado; que lo convierta Blender |

Ejemplo de `.pfform`:

```json
{"format": "phootflow-form", "version": 1, "units": "mm",
 "params": {"alto": {"value": 4.0}, "radio": {"expr": "alto / 8"}},
 "sources": [{"id": "s1", "kind": "vector", "file_ref": "…", "version": "sha256…", "nodes": ["n4f…"]}],
 "features": [
   {"id": "f1", "type": "sketch", "from": "s1", "plane": "XY"},
   {"id": "f2", "type": "extrude", "sketch": "f1", "distance": "alto"},
   {"id": "f3", "type": "fillet", "radius": "radio",
    "edges": {"created_by": "f2", "role": "top", "fallback": {"near": [12.0, 3.5, 4.0]}}}],
 "engine": {"name": "occt", "version": "8.0.1"}}
```

**Historial paramétrico.** Se guarda la **receta**, no la forma. La forma se recalcula y se guarda en caché.

**Naming topológico.** Si la receta dijera «redondea la arista 17», un cambio anterior movería el 17 a otra arista. Por
eso cada selección guarda quién creó la arista, qué papel tiene y una pista de posición. FreeCAD integró en su 1.0 una
mitigación de este problema, que reduce los fallos pero no los elimina [D]. Si una referencia es dudosa, **se detiene y
se pregunta**; nunca se elige otra arista en silencio.

**Precisión.** OCCT trabaja con doble precisión y tolerancias. VECTOR guarda píxeles a 96 por pulgada: 1 mm = 3,7795 px,
suficiente en doble precisión [I]. El cuidado está en otra parte: un círculo de VECTOR debe llegar a FORMS como
**círculo**, no como curvas que lo aproximan, y las booleanas 2D de VECTOR trabajan reajustando curvas [C], así que para
fabricar se manda la forma original y la operación la hace OCCT.

**STEP.** La guía oficial de OCCT indica lectura de AP203, AP214 y parte de AP242 [D]. **STEP no conserva el árbol**: al
abrir uno ajeno se obtiene un sólido editable con operaciones nuevas, no su historial.

### 6.5 Contratos

Son funciones de Python y mensajes JSON locales, no una API web. Al ser datos serializables, el trabajador podría vivir
mañana en el servidor del cliente sin cambiar los módulos.

```python
class SolidEngine(Protocol):                    # FORMS → trabajador CAD
    def rebuild(self, form: dict, upto: str | None = None) -> RebuildResult: ...
    def tessellate(self, body: str, deflection_mm: float, angle_deg: float) -> MeshRef: ...
    def measure(self, refs: list[dict]) -> dict: ...
    def export(self, body: str, fmt: str, path: str) -> Report: ...

class Provider3D(Protocol):                     # MAYA → IA, como VectorProvider
    id: str; local: bool; caps: frozenset[str]  # image, multiview, text, rig, texture
    def estimate(self, req: Request3D) -> Estimate: ...
    def submit(self, req: Request3D, job: Job) -> Result3D: ...

class FinalRenderer(Protocol):                  # RENDER → Blender o LuxCore
    def status(self) -> Status: ...
    def render(self, scene_glb: str, setup: dict, out: str, job: Job) -> RenderResult: ...

@dataclass
class RebuildResult:
    ok: bool; bodies: list[dict]
    failed: list[dict]       # {feature, code, message, refs}: el fallo se ve en su operación
    ms: int; engine: str
```

Mensajes con el trabajador, una línea JSON por mensaje; los datos grandes van en archivos de una carpeta del trabajo:

```json
{"id": 41, "op": "rebuild", "doc": "job/41/form.json", "limits": {"seconds": 60, "mb": 4000}}
{"id": 41, "event": "progress", "value": 0.4, "text": "Redondeo superior"}
{"id": 41, "event": "done", "result": "job/41/result.json"}
```

### 6.6 Trabajos, procesos y GPU

- **Un ejecutor de procesos** dentro de `ai_core/jobs`: lanzar, leer progreso, límite de tiempo y memoria, cancelar el
  proceso y todos sus hijos, y guardar el estado para retomarlo tras un cierre.
- Los procesos no comparten memoria con PhootFlow. Un fallo de OCCT no se lleva por delante el trabajo del usuario.
- Un trabajo de GPU a la vez. La vista interactiva tiene prioridad: el render final baja o pausa si el usuario trabaja.
- Tareas largas solo con el programa abierto (D-174). Un lote interrumpido sigue por el fotograma que falta.

| Tarea | Dónde |
|---|---|
| Sólidos, booleanas, retopología, UV | CPU, proceso aparte |
| Vista y capturas | GPU por OpenGL, hilo principal |
| Render final | GPU por HIP o CPU, proceso aparte |
| IA imagen → 3D | Proveedor externo, o NVIDIA del usuario |
| Vídeo | Fotogramas en disco y después montar el MP4 |

**Infraestructura recomendada: ninguna propia.** PC del usuario; después, su propio servidor; en la nube, solo su cuenta.
Coherente con D-49.

### 6.7 Seguridad y permisos

- Todo archivo 3D es de fuera: límites de tamaño, triángulos, texturas y profundidad; rutas que no salen de su carpeta;
  sin descargar recursos enlazados. STEP, IGES y FBX se abren solo en el trabajador.
- Nunca se ejecuta código de un modelo: los `.blend` ajenos no se abren, y Blender se lanza con los scripts automáticos
  desactivados. Las expresiones de parámetros van con un evaluador propio de aritmética, nunca `eval`.
- Motores y modelos descargados: solo de una lista fija, por HTTPS y con SHA-256.
- Las claves van en `storage/secrets.py`. Enviar imágenes fuera pasa por `approval.py`, que ya contempla los casos «sale
  del equipo» y «coste». Nunca se mandan RAW, menores ni caras (D-165).
- La puerta de derechos va en la entrada del entorno, **nunca en los motores**, como hoy.

### 6.8 LIBRARY y procedencia

| Cambio previsto | Detalle |
|---|---|
| Tipos nuevos | `solid` (`.pfform .step .stp .iges .brep`), `mesh` (`.pfmesh`), `scene3d` (`.pfscene`), `render` (imagen o vídeo) |
| Relaciones | Bastan las actuales: «es el modelo 3D de», «sale de», «se usa en» |
| Procedencia | Modelo o motor, versión, parámetros, entradas y si hubo IA, con el formato de D-112 |

### 6.9 FORMS ⇄ MAYA

Ampliación pedida por David. **De sólido a malla es fácil y controlable. De malla a sólido no hay una conversión general
buena**, y quien la prometa está enseñando casos escogidos.

| Camino | Cómo | Qué se conserva | Qué se pierde |
|---|---|---|---|
| FORMS → MAYA | Triangular con una desviación máxima en mm | Cuerpos, caras con su id, material, enlace y versión | Curvas exactas y parámetros |
| FORMS cambia después | «Actualizar desde FORMS» | Lo editado en MAYA que siga apuntando a caras existentes | Lo que dependa de caras que ya no están: se avisa |
| MAYA → FORMS como referencia | La malla se ve, se mide y se imanta | Todo | No es un sólido |
| MAYA → FORMS por secciones | Cortar con planos y ajustar bocetos | Intención de diseño nueva y limpia | El detalle orgánico |
| MAYA → FORMS cosido | Una cara plana por triángulo | La forma | Casi todo: pesado y poco editable. Solo mallas pequeñas |
| Subdivisión → superficies | Parches de OpenSubdiv | Superficies suaves | Investigación; no para la v1 |

**Pieza mixta** (un anillo exacto con una figura esculpida): se quedan las dos fuentes y se combinan **al exportar**.
Manifold une las mallas y FORMS sigue siendo el dueño de las medidas. Cada parte se edita en su módulo; la unión es un
resultado que se regenera.

### 6.10 VECTOR como boceto y como 2D técnico

¿Puede VECTOR hacer de AutoCAD? **Puede ser el boceto de FORMS y dar planos sencillos. No debería intentar sustituir a
AutoCAD.**

| Función | Hoy en VECTOR | Propuesta |
|---|---|---|
| Líneas, curvas, formas paramétricas, capas, imán, guías | Sí [C] | Reutilizar tal cual |
| Medidas en mm | Regla y exportación en mm; el documento guarda px [C] | Campos en mm y escala de plano |
| DXF | **Escribe** R12 en mm; **no lee** [C] | Leer y escribir capas, bloques y cotas con ezdxf |
| Cotas | No encontradas en `vector*.py` [C] | Cotas asociadas al objeto, compartidas con FORMS |
| Restricciones (paralelo, tangente, igual) | No [C] | Solver común; el dibujo libre sigue igual si no se usan |
| Recortar, alargar, empalmar con medida exacta | Parcial: borrador hasta el cruce y Buscatrazos [C] | Herramientas de boceto |
| DWG | No | Aplazar: SDK de pago o GPL. Pedir DXF |

Diseño: **un solo lienzo.** FORMS toma prestada la vista de VECTOR, como ya hacen TATTOO y ENGRAVING, con un modo
«Boceto» que añade restricciones, cotas y grados de libertad. Las restricciones van en un campo propio del `.pfvector`
(`doc["constraints"]`) que las versiones que no lo conozcan deben conservar. No se crea un segundo editor 2D.

---

## 7. VECTOR → MAYA → RENDER → GRAPHICS

### 7.1 Los tres niveles

| Nivel | Cómo | Resultado | Límite |
|---|---|---|---|
| **1. Extrusión** | SVG o `.pfvector` → perfil → grosor y bisel, por FORMS o por malla | Logos, letras, llaveros, placas | No tiene volumen redondeado |
| **2. Volumen por capas** | Cada capa es una parte: grosor, inflado, simetría, profundidad y orden, elegidos por el usuario | Personajes de formas simples, **editables y con sus colores** | El usuario decide la profundidad; de un dibujo plano no se puede deducir |
| **3. Reconstrucción con IA** | Imagen o vistas frontal, lateral y trasera → proveedor → limpieza | Formas orgánicas complejas | Una sola pieza, topología mala, detalles inventados |

**Recomendación:** niveles 1 y 2 propios y locales; nivel 3 opcional. El 2 es el que nos distingue: conserva las capas,
los colores y el enlace, y no necesita GPU ni internet.

**Vistas múltiples.** En VECTOR, tres mesas marcadas como «frontal», «lateral» y «trasera», con las mismas capas. Antes de
nada se comprueba que las alturas coinciden y se avisa. En el nivel 2 las vistas dan ancho y fondo de cada parte; en el
nivel 3 se mandan como entrada del proveedor. Dibujos incoherentes dan un modelo incoherente.

### 7.2 Los diez pasos

| # | Paso | Qué se guarda |
|---|---|---|
| 1 | Personaje en VECTOR | `.pfvector` con ids de capa y nodo |
| 2 | Marcar vistas y partes | Papel de cada mesa y capa: cabeza, brazo, pelo |
| 3 | «Llevar a MAYA» | Enlace: `file_ref`, versión SHA-256, mesa y nodos |
| 4 | Crear volumen | Receta por parte: nivel, grosor, inflado, simetría |
| 5 | Editar la malla | Modificaciones encima, sin tocar la receta |
| 6 | UV y materiales | Colores de VECTOR como material inicial |
| 7 | «Preparar toma» en RENDER | La escena apunta al modelo y a su versión |
| 8 | Render | Imagen con escena, cámara, motor y versión |
| 9 | «Llevar a GRAPHICS» | Elemento enlazado, como los dibujos de VECTOR hoy |
| 10 | Cambia el dibujo | Aviso en cada módulo: «el origen cambió», y actualizar **solo si se pide** |

### 7.3 Relación y sincronización

```json
{"links": [{"from": {"file_ref": "…", "version": "sha256…", "node": "n_brazo"},
            "to": {"part": "p_brazo"}, "recipe": {"level": 2, "thickness": 14, "inflate": 0.6},
            "state": "ok"}]}
```

| Cambio en VECTOR | Qué hace MAYA |
|---|---|
| Color | Cambia el material si nadie lo tocó |
| Contorno de una capa | Rehace esa parte y vuelve a aplicar las modificaciones compatibles |
| Capa nueva | La ofrece como parte nueva |
| Capa borrada | Conserva la parte y la marca «sin origen» |
| Contorno, con la parte esculpida a mano | **No la pisa**: ofrece una copia nueva o conservar la actual |

Reglas: la dirección es siempre VECTOR → 3D; un cambio en 3D nunca reescribe el dibujo; toda actualización es un paso que
se deshace; el original no se modifica.

---

## 8. Integración con IA

No hay arquitectura nueva: acciones de `actions/`, marcadas `ai=True` (D-164), ejecutadas por el Runner de Academy,
trabajos en `ai_core/jobs` y permisos en `approval.py` (D-163).

| Entorno | Acción real | Dónde corre | Permiso |
|---|---|---|---|
| FORMS | Crear pieza desde una descripción: la IA propone **parámetros y operaciones validadas**, nunca código | LLM con clave | Se deshace; se ve antes de aceptar |
| FORMS | Cambiar una cota, proponer medidas | LLM | Se deshace; lo inventado se marca |
| FORMS | Detectar paredes finas, huecos, malla abierta | **Reglas locales, sin IA** | Libre |
| FORMS | Preparar fabricación | Reglas; la IA explica | Aprobar siempre |
| MAYA | Imagen o vistas a 3D | Proveedor externo | Aviso de envío y coste (**requiere ampliar D-175**) |
| MAYA | Proponer partes y grosores del nivel 2 | LLM con visión | Se deshace |
| MAYA | Retopología y UV | Algoritmo local | Copia nueva |
| MAYA | Esqueleto automático | Proveedor o NVIDIA | Aviso y coste |
| RENDER | Proponer luz, cámara y materiales | LLM sobre catálogo cerrado | Se deshace |
| RENDER | Render, lote, variaciones | Local | Aprobar si es largo o cuesta |

La IA nunca puede ejecutar scripts, elegir rutas del disco, dar por bueno un archivo de fabricación ni subir precios o
piezas a terceros. Los resultados de IA se etiquetan con su procedencia y **no sustituyen al original**.

---

## 9. Pruebas de concepto propuestas

No se han hecho. Los umbrales son **propuestas de partida**, no resultados. Van fuera de la rama principal, con archivos
sintéticos y sin dejar dependencias en PhootFlow.

### 9.0 Puerta previa común

Antes de nada, en este PC y con permiso para descargar: ¿Windows deja cargar las DLL de `cadquery-ocp-novtk`,
`manifold3d` y `pyluxcore` con Smart App Control activo? **Si OCCT se bloquea, la POC de FORMS se para** hasta tener firma
de código u otra vía.

### 9.1 FORMS

SVG de VECTOR (contorno, dos agujeros, un arco, un texto) → perfil → extrusión → agujero → redondeo → cambiar cota → STEP.

| Criterio | Umbral propuesto |
|---|---|
| Geometría | Sólido válido según OCCT; volumen a ±0,01 % del teórico |
| Precisión | Diámetros y distancias a ±0,001 mm; los círculos siguen siendo círculos |
| Editar | 20 cambios de cota: 0 redondeos en la arista equivocada; cada fallo, señalado |
| Exportar | STEP leído de nuevo con el mismo volumen; STL y 3MF cerrados; abre en FreeCAD |
| Rendimiento | Pieza de 30 operaciones: rehacer en < 1 s; arrancar el trabajador en < 3 s |
| Robustez | Matar el proceso a mitad: PhootFlow sigue y el documento no se daña |

Se compara también planegcs con un solver propio pequeño en 15 bocetos.

### 9.2 MAYA

El mismo personaje original, hecho para la prueba, por las tres vías: extrusión, volumen por capas e IA (TripoSR en CPU
y, si David lo aprueba, un proveedor externo).

| Criterio | Cómo se mide |
|---|---|
| Calidad | Silueta frente al dibujo: solape ≥ 0,95 en los niveles 1–2, ≥ 0,85 en el 3 |
| Topología | Malla cerrada, 0 autocortes en la entrega, % de cuadriláteros y polos |
| Editable | Cambiar el color y mover un brazo en < 1 min; partes separadas |
| Consistencia | Frontal, lateral y trasera comparadas con sus dibujos |
| Preparada para esqueleto | Hombros, codos y rodillas doblan 90° sin romperse, con un esqueleto de prueba |
| Coste | Tiempo, memoria y precio por modelo |

### 9.3 RENDER

Ese modelo con suelo curvo, tres luces o HDRI, dos materiales y cámara de 85 mm, en `render3d`, Blender/Cycles por HIP y
`pyluxcore`.

| Criterio | Umbral propuesto |
|---|---|
| Vista | ≥ 60 fps a 1080p con 500.000 triángulos |
| Imagen final | 4K sin ruido visible; tiempo y memoria anotados por motor |
| Coherencia | Mismo encuadre: contornos a ≤ 2 px entre vista y final |
| Color | Carta de grises con ΔE ≤ 2 entre motores |
| Exportar | PNG con transparencia, vídeo de 6 s y GLB válido en el [validador oficial](https://github.com/KhronosGroup/glTF-Validator) |
| Cancelar | Se detiene en < 2 s y no deja procesos |

---

## 10. Riesgos y limitaciones

### 10.1 Técnicos y de producto

| Riesgo | Prob. | Impacto | Qué hacer |
|---|---|---|---|
| Smart App Control bloquea los motores | Alta | Alto | Puerta 9.0; firma de código (3D-10) |
| Alcance de MAYA sin límite | Alta | Muy alto | v1 cerrada a niveles 1–2 e ida y vuelta con Blender |
| Retrasa los módulos actuales | Alta | Alto | Empezar después de cerrarlos (3D-2) |
| Redondeos y naming topológico | Alta | Medio | Selección semántica y fallo visible |
| `render3d/` sin guardar en git | Alta | Alto | Que su sesión lo guarde antes de construir encima |
| IA con resultados pobres | Media | Medio | Que nada dependa de ella |
| Proveedor que cambia precio o condiciones | Media | Medio | Contrato `Provider3D`, resultados siempre locales |
| Diferencias entre Python 3.11 y 3.12 | Media | Medio | Unificar versión (3D-6) |
| Cambio de Blender rompe el puente | Media | Bajo | Versiones admitidas y comprobación al arrancar |
| Fallos nativos en C++ | Media | Medio | Proceso aparte |

### 10.2 Lo que no se ha podido comprobar

- La carga de ninguna de estas DLL en este PC, ni sus firmas.
- `pyluxcore` en AMD; tiempos reales de Cycles en la RX 6800.
- Licencias de ArmorPaint, LibreCAD y QCAD; las notas de libigl.
- Los FAQ de blender.org, los términos completos de Meshy y las páginas de marca de Autodesk: rechazan el acceso
  automático.
- Precios de Tripo y Meshy con fuente oficial.

### 10.3 Marca «MAYA» ⚖

Autodesk usa Maya para un programa de 3D, animación y render: **la misma clase de producto**. Encontramos una solicitud
en EE. UU. (n.º 99612326, enero de 2026) y referencias a un registro anterior; no pudimos comprobar los detalles ni el
registro europeo. **Riesgo alto: no conviene publicarlo con ese nombre**, ni siquiera como «PhootFlow MAYA».

Nombres a estudiar, **sin comprobar en marcas**: MESH, SCULPT, FIGURE, CLAY, VOLUME. FORMS y RENDER son descriptivos: menos
riesgo, pero también más difíciles de proteger; «Forms» además coincide con productos de formularios muy conocidos.

---

## 11. Roadmap

Sin fechas. Cada fase acaba en algo comprobable.

| Fase | Contenido | Depende de | En paralelo |
|---|---|---|---|
| **0. Auditoría** | PhootFlow, investigación, licencias y propuesta (este documento) | — | — |
| **1. Decisiones** | Motores, nombre, alcance; revisión jurídica ⚖ | 0 | Sí, con los módulos actuales |
| **2. Base** | Guardar y terminar `render3d/`; un solo GLB; UV, materiales y PBR | Cerrar los módulos actuales | — |
| **3. 3D CORE** | Escena, materiales, procesos en la cola, tipos de LIBRARY | 2 | — |
| **4a. POC RENDER** | §9.3 | 2 | Con 4b y 4c |
| **4b. POC FORMS** | §9.0 y §9.1 | 1; no necesita 3 | Con 4a y 4c |
| **4c. POC MAYA** | §9.2, niveles 1 y 2 | 2 | Con 4a y 4b |
| **5. Elegir** | Seguir, cambiar o parar cada módulo con los resultados | 4 | — |
| **6. RENDER v1** | Escenas, HDRI, tomas, lotes, giro, alta calidad | 3, 4a | Con 7 |
| **7. FORMS v1** | Boceto, extrusión, revolución, booleanas, redondeo, STEP/3MF | 3, 4b | Con 6 |
| **8. VECTOR** | Restricciones, cotas, leer DXF, enlace | 7 | Con 9 |
| **9. MAYA v1** | Niveles 1 y 2, UV, retopología, ida y vuelta con Blender | 3, 4c | Con 8 |
| **10. LIBRARY** | Adaptadores, dónde se usa, avisos de cambio; se va añadiendo desde 6 | 6, 7, 9 | — |
| **11. JEWELRY** | Primer espacio del paquete (anexo A) | 6, 7 | Con 9 |
| **12. IA** | Acciones `ai=True`, después proveedor 3D | AI SYSTEM, 9, 3D-8 | — |
| **13. Desarrollo progresivo** | Barrido, transición entre perfiles, ensamblajes, esqueletos, animación, USD | Uso real | — |

El camino corto a algo útil es **2 → 3 → 6**: mejora a la vez FASHION, SIGNAGE y PRODUCT sin depender de OCCT ni de IA.

---

## 12. Decisiones recomendadas

| # | Recomendación | Evidencia | Ventajas | Inconvenientes | Riesgos | Alternativas | Confianza |
|---|---|---|---|---|---|---|---|
| R1 | OCCT como motor de FORMS | Activo, V8, lo usa FreeCAD [C] | Exacto, STEP, maduro | Complejo; 48 MB | SAC, redondeos | Manifold, FreeCAD | Alta |
| R2 | OCCT en proceso aparte y descargable | Fallos nativos y un .exe de un archivo [C] | Aísla y facilita la LGPL | Más piezas | Arranque lento | Dentro del programa | Alta |
| R3 | Árbol paramétrico propio en JSON | `history/` ya guarda JSON con deltas [C] | Integrado y versionable | Hay que resolver referencias | Naming | Documento de FreeCAD | Media-alta |
| R4 | planegcs como solver, tras compararlo | Es el de FreeCAD; wheel solo desde 3.12 [C] | Años de uso | LGPL, versión de Python | Mantenimiento del paquete | Solver propio, py-slvs (GPL, no) | Media |
| R5 | MAYA v1 acotado a niveles 1–2 | Tenemos capas, ids y simetría [C] | Diferencial, sin GPU | No esculpe | Expectativas | Solo IA, solo Blender | Media-alta |
| R6 | Blender solo como programa externo | GPL; línea de órdenes documentada [D] | Potencia sin desarrollarla | El usuario lo instala | Versiones ⚖ | LuxCore | Alta en no incrustarlo |
| R7 | `render3d/` como vista única | FASHION ya usa partes [C] | Sin dependencias, un motor | PBR por hacer | Está sin guardar | Three.js en QtWebEngine | Alta |
| R8 | Three.js solo si hay portal 3D | No hay web 3D [C] | Evita trabajo ahora | Otro sombreado que igualar | Diferencias de aspecto | Babylon, model-viewer | Alta |
| R9 | IA 3D detrás de `Provider3D`, externa y opcional | AMD sin soporte; Tripo no entrena con clientes de pago [D] | Sin infraestructura | Coste para el usuario | Condiciones ⚖ | NVIDIA, TripoSR | Media |
| R10 | GLB entre módulos; STEP y 3MF hacia fuera | Lector y escritor ya hechos [C] | Abierto | STEP pierde el árbol | Unidades | USD | Alta |
| R11 | VECTOR es el boceto; sin segundo editor 2D | La vista ya se presta a TATTOO y ENGRAVING [C] | Menos código | VECTOR crece | Complicarlo a quien dibuja | Boceto nuevo en FORMS | Alta |
| R12 | Sin servidor ni FastAPI | D-01, D-49 [C] | Coste y riesgo menores | Limitado al PC | Equipos modestos | Servidor del cliente | Alta |

### Respuestas directas

**FORMS**

1. *¿OCCT como motor?* Sí, si pasa la puerta 9.0.
2. *¿Qué de FreeCAD?* Referencia: documento, referencias topológicas y casos de prueba. Reutilizable sin la aplicación:
   planegcs.
3. *¿Qué desarrollamos?* Árbol, selección semántica, interfaz, enlaces y comprobaciones de fabricación.
4. *¿Cliente y servidor?* Programa ↔ proceso local con JSON. Sin FastAPI.
5. *¿Cómo se guarda?* La receta en `.pfform`; BREP y GLB como caché.
6. *¿Precisión y formatos?* Doble precisión y mm; STEP, IGES, STL, 3MF, OBJ y GLB. Un STEP no trae historial.

**MAYA**

1. *¿Motor de mallas propio?* El documento y la edición, sí; booleanas, UV y retopología, con bibliotecas.
2. *¿Componentes de Blender?* Ninguno dentro. Blender entero, como programa del usuario.
3. *¿Alternativas?* Manifold, xatlas, Instant Meshes, AutoRemesher, SculptGL y Dust3D.
4. *¿Arquitectura?* Partes + receta + modificaciones; NumPy y visor común.
5. *¿Conectar VECTOR?* Por ids de capa y nodo, con versión.
6. *¿Conservar la relación?* Enlaces y receta por parte (§7.3).
7. *¿Varias vistas?* Mesas con papel frontal, lateral y trasera (§7.1).
8. *¿IA?* `Provider3D` con permiso y coste.
9. *¿Esqueletos?* Partes separadas, articulaciones con nombre y malla limpia; el esqueleto, después.
10. *¿Formatos?* GLB; OBJ, STL y 3MF; USD después; FBX no.

**RENDER**

1. *¿Visor web?* Hoy ninguno; Three.js cuando haya portal.
2. *¿Alta calidad?* Cycles a través de Blender; LuxCore como alternativa a comparar.
3. *¿Visor web + servidor?* La misma escena GLB + JSON serviría a los dos. No se construye ahora.
4. *¿Escenas y versiones?* `.pfscene` con referencias, sobre `history/`.
5. *¿Materiales?* PBR metal-rugosidad de glTF, fichas en LIBRARY y texturas CC0.
6. *¿Imágenes y vídeos?* Tomas con cámara y salida; fotogramas y montaje.
7. *¿Colas?* `ai_core/jobs` con procesos y estado guardado.
8. *¿CPU y GPU?* Tabla de §6.6.
9. *¿Infraestructura?* El PC del usuario.
10. *¿Con los demás?* Reciben imágenes enlazadas; FASHION, SIGNAGE y PRODUCT comparten vista y materiales.

---

## 13. Decisiones pendientes

Para preguntar a David **de una en una**. Ninguna está registrada como aprobada.

| # | Decisión | Opciones | Recomendada |
|---|---|---|---|
| **3D-1** | Nombre de «MAYA» | A) Otro nombre, comprobado en marcas · B) Mantener MAYA, con riesgo alto | **A** |
| **3D-2** | Cuándo empezar | A) Al cerrar los módulos actuales · B) Solo la puerta 9.0 y la POC FORMS antes · C) Ya | **A** |
| **3D-3** | Qué va primero | A) RENDER, luego FORMS y MAYA · B) FORMS primero (joyería antes) · C) MAYA primero | **A** |
| **3D-4** | Forma dentro de PhootFlow | A) Tres entornos nuevos · B) FORMS y MAYA entornos, RENDER una pantalla común a todos · C) Un solo entorno 3D con tres modos | **B** para usarlo; se puede vender igual como tres |
| **3D-5** | Motor de FORMS | A) OCCT en proceso aparte · B) Solo mallas | **A** |
| **3D-6** | Versión de Python | A) Subir desarrollo e instalación a 3.12, como el .exe · B) Seguir admitiendo 3.11 | **A**, avisando a quien use 3.11 |
| **3D-7** | Alta calidad | A) Blender del usuario · B) LuxCore incluido · C) Decidir tras la POC, empezando por A | **C** |
| **3D-8** | IA de 2D a 3D | A) Ampliar D-175 a MAYA, con clave del usuario y aviso · B) No, solo niveles 1 y 2 · C) Decidir tras la v1 | **C** |
| **3D-9** | Si hay IA, con qué se prueba | A) Tripo de pago · B) GPU NVIDIA alquilada · C) Comprar una NVIDIA | **A** ⚖ |
| **3D-10** | Smart App Control | A) Firmar el código antes de distribuir motores · B) Probar sin firma y decidir | **B** ahora, **A** antes de vender |
| **3D-11** | Alcance de MAYA v1 | A) Niveles 1–2, UV y Blender · B) Añadir escultura · C) Añadir esqueleto y animación | **A** |
| **3D-12** | VECTOR técnico | A) Boceto, cotas y leer DXF · B) También DWG, con SDK de pago · C) No tocar VECTOR | **A** |
| **3D-13** | Familia comercial | A) Sexta familia «3D Design» · B) Ampliar PF-DES · C) Solo dentro de COMPLETE | **A**, cambia D-135 y D-136 |
| **3D-14** | Gratis y de pago | A) Entornos completos gratis; los espacios, de pago · B) Limitar funciones o exportación en la gratuita | **A**, es lo ya aprobado en D-139 |
| **3D-15** | JEWELRY | A) Añadido de 3D Design e incluido en COMPLETE · B) También añadido de PF-DES · C) Incluido en 3D Design | **A** |
| **3D-16** | Revisión jurídica | A) Antes de distribuir: LGPL, Blender, pesos, marca · B) Después | **A** |

---

## Anexo A. PhootFlow 3D Design

Propuesta comercial a partir de la idea de David. **Sin precios** (los decide él, D-84) y sin tocar el catálogo. El nombre
es provisional y hay que comprobarlo en marcas.

### A.1 Qué es

Una familia más, junto a Photography, Design, Fashion y Creative, con **VECTOR + FORMS + MAYA + RENDER**.

| Producto | Hoy | Con 3D Design |
|---|---|---|
| PF-DES | Graphics, Vector, vectorizar | Igual |
| PF-FSH | Fashion, Graphics, Vector, preflight | Igual; usa el motor de render común sin abrir RENDER |
| **3D Design** (código propuesto PF-3DD) | — | Vector, vectorizar, Forms, Maya, Render, preflight |
| PF-ALL | Todo | Versión nueva con los tres; David decide si pasa a los clientes actuales |

VECTOR en dos productos no es un problema: los derechos se suman sin duplicarse [C]. Lo que hay que explicar bien es que
quien tenga Design **no compra VECTOR dos veces**, sino los módulos 3D.

### A.2 Gratis y de pago

Las decisiones ya aprobadas marcan casi todo:

- D-139: la versión gratuita incluye **todo lo que corre en el equipo**, también exportar; quedan fuera los espacios de
  trabajo y los servicios futuros con cuota.
- D-145: un entorno principal nunca lleva candado ni «pago».
- D-135 y D-136: cinco familias gratuitas y ningún producto nuevo. **Una sexta familia obliga a modificarlas.**

| | Gratis | De pago |
|---|---|---|
| VECTOR, FORMS, MAYA, RENDER locales | Completos | Completos |
| Exportar STEP, 3MF, GLB, imágenes y vídeo | Sí | Sí |
| Render con el PC del usuario | Sí: no nos cuesta nada | Sí |
| IA 3D con clave del usuario | Sí: la paga a su proveedor | Sí |
| JEWELRY y futuros espacios | No | Incluidos o añadidos, según 3D-15 |
| Servicios nuestros con coste | No existen | Si algún día los hay, con cuota |

**Consecuencia que David debe ver:** con las reglas actuales, el valor de pago de 3D Design está **en los espacios**. Sin
JEWELRY u otro terminado, hay poco que vender. Refuerza hacer FORMS y RENDER primero, porque joyería los necesita.

### A.3 Licencias al vender

| Componente | ¿En la gratuita? | ¿En la de pago? | Condición |
|---|---|---|---|
| OCCT, planegcs | Sí | Sí | Obligaciones LGPL en las dos ⚖ |
| Manifold, xatlas, ezdxf, LuxCore | Sí | Sí | Avisos |
| Blender | No se incluye | No se incluye | Lo instala el usuario |
| Pesos no comerciales o que excluyen la UE | No | No | Descartados |
| SDK de DWG | No | Aplazado | Cuota anual; al dejar de pagar no se puede distribuir |

### A.4 JEWELRY STUDIO, primer espacio

Ya está en el catálogo como planificado, sobre Graphics, Vector y Studio [C]. Pasaría a exigir **FORMS y RENDER**, con MAYA
opcional para piezas orgánicas.

| Necesidad | Quién la da | Nuevo en el espacio |
|---|---|---|
| Talla de anillo | FORMS | Tabla de tallas. [ISO 8653:2016](https://www.iso.org/standard/65408.html) usa el perímetro interior en mm; España suele usar perímetro − 40. EN ISO 8653:2026 es la adopción europea [D] |
| Aro, media caña, bisel | FORMS | Plantillas paramétricas |
| Piedras | FORMS, por copias | Biblioteca de tallas y medidas propia |
| Engastes: garras, bisel, carril, pavé | FORMS | Generadores con holguras elegidas por el taller |
| Peso por metal | Volumen × densidad | Densidades editables: cambian con la aleación. Orientativas [D]: oro 18 k ≈ 14,7–16,9 g/cm³, plata 925 ≈ 10,2–10,4, platino 950 ≈ 20,0–20,2 |
| Contracción de la fundición | FORMS | Factor que da el fundidor; vacío hasta que lo escriba |
| Archivo para cera o resina | Exportar STL/3MF | Comprobar paredes, garras y malla cerrada |
| Grabado interior | VECTOR → FORMS; ENGRAVING | Texto sobre superficie curva |
| Imagen de producto | RENDER, PRODUCT | Metales, piedras con refracción, escenas |
| Catálogo y ficha | FLOW, GRAPHICS | Plantillas |

Dos avisos: las **piedras realistas** (refracción, dispersión) exigen render de alta calidad, la vista solo las aproximará;
y peso, contracción y grosores son orientativos hasta que el taller los confirme.

Referencia del sector: 3Design, MatrixGold y TiaraCAD cubren piedras, engastes, pavé y peso. El complemento
[JewelCraft](https://github.com/mrachinskiy/jewelcraft) para Blender es GPL-3.0: **solo se estudia**.

### A.5 Otros espacios candidatos

Solo ideas; los define David.

| Espacio | Módulos | Ya hay |
|---|---|---|
| Impresión 3D | FORMS, MAYA | Nada específico |
| Packaging | VECTOR, FORMS, RENDER | Troqueles y preflight en `production.py` |
| Mobiliario e interiorismo | FORMS, RENDER | INTERIOR, planificado |
| Letras corpóreas y rótulos | VECTOR, FORMS, RENDER | SIGNAGE |
| Personajes y figuras | VECTOR, MAYA, RENDER | Nada específico |
| Calzado y accesorios | FORMS, MAYA, RENDER | FOOTWEAR y ACCESSORY, planificados |

Letras corpóreas y packaging parecen los más cercanos a lo que ya hay [I].

---

## Respuesta final

**¿Qué reutilizar?** Lo nuestro: `render3d/`, el visor y el GLB de FASHION, VECTOR como boceto, `history/`, `storage/`,
LIBRARY, `actions/`, `approval.py` y `ai_core/jobs`. De fuera, como código o ideas: SculptGL y Dust3D (MIT) y la forma en
que FreeCAD organiza su documento.

**¿Qué integrar como motor?** OCCT en un proceso aparte; planegcs si gana la comparación; Manifold, xatlas, Instant Meshes
o AutoRemesher, y ezdxf. Para alta calidad, Blender/Cycles instalado por el usuario o LuxCore, según la POC.

**¿Qué desarrollar nosotros?** El árbol paramétrico, la relación 2D↔3D, el volumen por capas, las escenas y materiales, la
interfaz, el control de los procesos y los espacios de trabajo. Ahí está el valor de PhootFlow.

**¿Qué descartar?** Blender o `bpy` dentro del programa, FreeCAD incrustado, SolveSpace, PyMeshLab, LibreDWG, Hunyuan3D,
TRELLIS.2, Gaussian Splatting como vía a malla, Babylon.js y Three.js a la vez, FastAPI/Redis/MinIO, FBX, un motor CAD
propio y competir con Autodesk Maya en animación.
