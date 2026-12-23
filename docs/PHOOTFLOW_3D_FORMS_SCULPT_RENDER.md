# PhootFlow 3D: FORMS, SCULPT y RENDER

Auditoría y arquitectura recomendada. 22/12/2026. **Solo documento**: no se ha cambiado código, dependencias, catálogo,
licencias ni base de datos, y no se ha instalado nada. Las pruebas de concepto (§9) están diseñadas, no hechas.

Cómo leer las afirmaciones:

- **[C]** comprobado: visto en este repositorio, en este PC o en la API o el archivo oficial del proyecto.
- **[D]** documentado: lo dice el proyecto o su documentación; no lo hemos probado.
- **[I]** inferido: conclusión nuestra a partir de lo anterior.
- **⚖** necesita revisión jurídica. Nada de lo que sigue es asesoramiento legal ni una garantía.

**SCULPT** se llamaba MAYA en el encargo original; David lo cambió el 22/12/2026. Queda comprobar en registros de marcas
«SCULPT» y «PhootFlow 3D Design» antes de publicar (§10.3).

---

## 1. Resumen ejecutivo

**Se puede hacer, pero no son tres programas nuevos del mismo tamaño.** RENDER es una ampliación de algo que ya existe,
FORMS es viable si no escribimos el motor de sólidos, y un SCULPT completo (escultura, esqueletos y animación al nivel de
Blender o Autodesk Maya) no es realista. Sí lo es un SCULPT acotado que convierte dibujos de VECTOR en 3D.

| | Qué usar | Qué hacemos nosotros | Dificultad | Confianza |
|---|---|---|---|---|
| **FORMS** | Open CASCADE (OCCT) en un proceso aparte | Árbol de operaciones, bocetos, interfaz, enlace con VECTOR | Alta | Media-alta |
| **SCULPT** | Manifold, xatlas, un retopologizador permisivo; IA externa solo opcional | Documento de malla, volumen a partir de capas, relación 2D↔3D | Muy alta si es completo; media si es acotado | Media |
| **RENDER** | `render3d/` (propio) para la vista; Blender/Cycles **instalado por el usuario** para alta calidad | PBR, HDRI, escenas, materiales, cola | Media | Alta en la vista, media en alta calidad |

Lo más importante:

1. **No partimos de cero.** Ya hay visor OpenGL, lector y escritor GLB, simulación de tela, giro en vídeo y un paquete
   común `render3d/`, ya terminado como base y en git [C].
2. **El stack del encargo no es el nuestro.** PhootFlow no es un SaaS: es un programa de Windows en Python y Qt. No hay
   FastAPI, Next.js, Redis ni MinIO, y no hacen falta ahora (§2.3).
3. **La IA de imagen a 3D no va a correr en este PC.** Los modelos buenos piden NVIDIA y la tarjeta es una AMD RX 6800.
   Solo TripoSR admite CPU, y su calidad es de 2024 (§3.6).
4. **Hay licencias que descartan opciones enteras.** Hunyuan3D excluye la Unión Europea; TRELLIS.2 arrastra piezas de
   NVIDIA de uso no comercial; Blender y SolveSpace son GPL y no pueden ir dentro del programa (§5).
5. **El riesgo técnico número uno es Windows, no el 3D.** Smart App Control ya bloqueó una DLL sin firmar en este PC
   [C]; hoy consta como **Off** (9.0). OCCT son 47,5 MB de binarios sin firma comprobada. Es lo primero que hay que probar.
6. **FORMS y SCULPT pueden compartir objeto** sin convertirlo todo: pasar de sólido a malla es fiable; al revés, solo en
   casos concretos (§6.9).
7. **VECTOR puede ser el boceto de FORMS** con un motor 2D común de medidas exactas (§6.10).
8. **FORMS puede trabajarse como SketchUp** con cuatro vistas, guardando cada gesto como operación (§6.11 y §6.12).
9. **Orden recomendado:** cerrar los módulos actuales → terminar `render3d/` → RENDER → FORMS → SCULPT acotado → IA.

---

## 2. Estado actual de PhootFlow

### 2.1 Lo que ya existe en 3D

| Pieza | Qué hace | Estado |
|---|---|---|
| `fashion_gl.py` | Visor OpenGL 3.3 de prendas: sombras, luz de estudio, tono ACES, escenas y sombras proyectadas, imagen fuera de pantalla | En git [C] |
| `fashion_mesh.py`, `fashion_sim.py` | Malla desde el patrón 2D y caída de tela (PBD) | En uso [C] |
| `fashion_export3d.py` | Escritor GLB con normales, UV y textura; vídeo girando de 6 s | En git [C] |
| `render3d/` | Base común terminada el 22/12/2026: un solo lector y escritor GLB, escena con materiales PBR, luces y UV, pintor de superficies, pintor PBR y visor de una o cuatro vistas (sin engancharlo aún a ninguna ventana) | En git [C] |
| `signage/mesh3d.py` | Vehículo en 3D desde su ficha | En git [C] |
| `scene_compose.py`, `product/scene.py` | Composición 2D de un producto en una escena | **Sin guardar en git** [C] |
| `../PhootFlow-Mobile` (`viewer.ts`) | Visor WebGL2 propio de prendas | Sin Three.js ni Babylon.js [C] |

Límites de `render3d/` hoy [C]: sin HDRI (los entornos son procedurales), esqueletos ni animación; el cristal se ve
transparente, sin refracción; una sola luz proyecta sombra; la selección recorre todos los triángulos (unos 0,12 s con
500.000), sin estructura de aceleración. Es la vista de trabajo: la imagen final necesita otro motor.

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
es MIT. Sirve para ver capturas de la realidad. **No produce una malla editable**, así que no resuelve VECTOR → SCULPT.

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

### 4.2 SCULPT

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
   VECTOR ──enlace──► FORMS ◄──malla──► SCULPT ──modelo──► RENDER ──imagen──► GRAPHICS / FLOW / PRODUCT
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
| Material System | Biblioteca + datos JSON | `render3d/scene` y `pbr` (12 materiales PBR con texturas), 6 acabados en `surface`, telas de FASHION | Biblioteca para el usuario |
| Camera System | Biblioteca | `render3d/camera` | Focal real, profundidad de campo, recorridos |
| Asset Pipeline | Biblioteca + trabajador | GLB en los dos sentidos con UV y materiales; leer OBJ | STL/3MF/STEP |
| 3D Viewport | Interfaz, **un visor para los tres módulos** | `render3d/viewer`: una o cuatro vistas, aristas, selección de objeto y cara | Elegir aristas, manipuladores, HDRI (§6.12) |
| Boceto 2D exacto (añadido) | Biblioteca sin Qt | `snap_core`, lienzo de VECTOR | Entidades, restricciones y cotas (§6.10) |
| Export Engine | Biblioteca | `render3d/glb`, común | Otros formatos |
| Render Engine | Vista: biblioteca. Alta calidad: **proceso** | Imagen fuera de pantalla | Adaptador Blender/LuxCore |
| Versioning | **Servicio existente** | `history/`, `storage/registry` | Datos grandes por huella |
| Library Integration | **Servicio existente** | Tipos `model3d` y `material` | Adaptadores |

**3D CORE no es un entorno ni un servicio nuevo.** Es `render3d/` terminado y ampliado, con módulos al lado. No se crea
otro catálogo, historial, cola ni sistema de permisos. Los espacios de trabajo (JEWELRY y los que vengan) se montan sobre
estas piezas: **ninguno trae motor propio**.

### 6.3 Reparto de responsabilidades

| | Es dueño de | No hace |
|---|---|---|
| **VECTOR** | Dibujo 2D, medidas y contornos | Geometría 3D |
| **FORMS** | Sólidos exactos, árbol de operaciones, fabricación | Escultura, materiales de presentación |
| **SCULPT** | Mallas, escultura, UV, personajes, partes | Cotas exactas, STEP |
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
| Sólidos, entrar y salir | STEP; IGES por compatibilidad | Exacto; IGES suele llegar en superficies (§6.13) |
| Mallas, entrar | STL, OBJ, 3MF, GLB, PLY | Sin medidas de diseño ni árbol (§6.13) |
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

class Provider3D(Protocol):                     # SCULPT → IA, como VectorProvider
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

### 6.9 FORMS ⇄ SCULPT: el mismo objeto en los dos

**De sólido a malla es fiable y se controla. De malla a sólido no hay conversión general buena**: solo casos que salen
bien. Por eso lo normal no debe ser convertir, sino **mezclar**: un objeto con partes sólidas y partes de malla.

#### Sólido → malla

OCCT triangula con dos límites: desviación lineal (distancia máxima a la curva) y angular; su guía propone de 12 a 20
grados para la angular y dice que la lineal la debe poner el programa según el tamaño
[[D](https://github.com/Open-Cascade-SAS/OCCT/blob/master/dox/user_guides/mesh/mesh.md)].

| Destino | Malla | Tolerancia de partida (propuesta) |
|---|---|---|
| Ver | Triángulos | 0,1 % del tamaño y 15° |
| Render final | Triángulos, con las normales de la superficie | 0,02 % y 8° |
| Fabricar | Triángulos, cerrada | La del taller, en mm; nunca un valor oculto |
| **Editar en SCULPT** | **Cuadriláteros** | Densidad elegida por el usuario |

La malla de OCCT es mala para esculpir: triángulos largos en los planos y muchos en los redondeos. Para editar hay que
pasar por Instant Meshes o AutoRemesher y volver a proyectar sobre el sólido. Se marcan las aristas vivas para no
redondearlas. Cada cara de la malla guarda **de qué cara del sólido viene**.

**Si después cambia un parámetro del sólido:**

| Lo hecho en SCULPT | Qué pasa |
|---|---|
| Nada, o solo materiales por cara | Se rehace la malla y se reasignan |
| Modificadores (suavizar, simetría, grosor) | Se rehace y se vuelven a aplicar |
| Escultura pequeña | Se guarda como desplazamiento respecto a la superficie y se reproyecta; donde la cara ya no existe, se marca |
| Escultura grande o topología cambiada a mano | **No se toca.** Se ofrece: seguir con la actual, copia nueva, o soltar el enlace |

#### Malla → sólido

| Camino | Fiabilidad | Resultado | Con qué | Licencia |
|---|---|---|---|---|
| **Coser caras planas** (B-Rep facetado) | Fiable si la malla está cerrada; pesado | Una cara por triángulo. Sirve para booleanas sencillas o STEP; no para redondear | `BRepBuilderAPI_Sewing` y, para unir caras coplanares, `ShapeUpgrade_UnifySameDomain`, los dos de OCCT [D] | LGPL |
| **Reconocer planos, cilindros, esferas y conos** | Buena en piezas mecánicas limpias; mala en orgánicas | Caras exactas, casi un sólido normal | Agrupar por normales y ajustar; [pyRANSAC-3D](https://github.com/leomariga/pyRANSAC-3D) o [Open3D](https://github.com/isl-org/Open3D) (planos); construir con OCCT | Apache-2.0, MIT, LGPL |
| **Ajustar superficies NURBS** | Aproximada, y a mano por zonas | Superficies suaves con un error medido; coserlas es lo difícil | Aproximación B-spline de OCCT; [NURBS-Python](https://github.com/orbingol/NURBS-Python) | LGPL, MIT |
| **SubD → NURBS** | Exacta en la zona regular; **aproximada en los vértices extraordinarios** | Superficie limpia desde una malla de cuadriláteros bien hecha | OpenSubdiv para los parches; convertirlos y coserlos es nuestro | TOST-1.0 |
| **Sección → boceto** | Fiable, con criterio humano | Sólido nuevo, limpio y paramétrico | Cortar con planos y ajustar líneas y arcos | Propio |

- CGAL tiene detección de formas, pero esa parte es GPL o comercial: fuera ⚖. [Gmsh](https://gmsh.info/) es GPL o
  AGPL según el paquete: fuera.
- Hasta FreeCAD hace solo lo básico: «Shape from mesh» da caras planas
  [[D](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Part_ShapeFromMesh.md)] y su módulo de
  ingeniería inversa se describe como zona de pruebas
  [[D](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Reverse_Engineering_Workbench.md)].
- Rhino, referencia del sector en esto, también dice que esos vértices solo se aproximan
  [[D](https://docs.mcneel.com/rhino/9/help/en-us/commands/tonurbs.htm)].

**Para la v1:** coser (con límite, propuesto en 20.000 caras) y sección → boceto. **Después:** reconocer planos y cilindros.
**Investigación:** NURBS y SubD.

#### Sin convertir: el objeto híbrido

1. Un objeto admite piezas de FORMS y de SCULPT, cada una con su dueño, en la misma escena y coordenadas.
2. En FORMS, la malla se ve, se mide y sirve de imán; en SCULPT, el sólido es una superficie bloqueada.
3. Unir o restar entre las dos: el sólido se triangula a la tolerancia de fabricación y **Manifold** hace la operación. El
   resultado es malla y se rehace si cambia cualquiera de las dos.
4. Cada pieza guarda enlace y versión. Si el origen cambió, aviso y «Actualizar»; nunca solo.

Ejemplo: un anillo con talla exacta en FORMS y una figura en SCULPT. La talla se sigue cambiando y para la impresora sale
una sola malla cerrada.

#### Qué se pierde y cómo se dice

| Sentido | Parámetros | Precisión | Historial | Mensaje al usuario |
|---|---|---|---|---|
| Sólido → malla | No van a la malla; siguen en FORMS | Error ≤ tolerancia | Enlazado | «Copia editable con un error máximo de 0,05 mm. El sólido no cambia.» |
| Malla → facetado | No hay | La de la malla | Se corta | «Será un sólido de 8.412 caras planas. No podrás cambiar sus medidas.» |
| Malla → formas reconocidas | Solo los reconocidos | Error medido | Operación nueva | «Reconocido el 87 %. En rojo, lo que no.» |
| Malla → NURBS | No hay | Aproximada | Operación nueva | «Desviación máxima: 0,12 mm, aquí.» |

La desviación se **mide después** de convertir y se pinta sobre la pieza. Los originales nunca se sustituyen.

### 6.10 VECTOR con precisión CAD y boceto de FORMS

#### Qué tiene VECTOR y qué falta

| Función | Hoy [C] | Falta |
|---|---|---|
| Unidades | Guarda px a 96 por pulgada en doble precisión; el grosor del trazo se ve en px, mm o pt; el SVG sale con mm | Unidad del documento y campos en mm |
| Entrada numérica | Campos genéricos con 1 decimal: 0,1 px son 0,026 mm | Escribir medida y ángulo **mientras se dibuja**, con expresiones |
| Reglas, guías, cuadrícula | Sí, con guías a posición exacta | Guías inclinadas y de construcción |
| Imán | Nodos, esquinas, centros, guías, mesas y cuadrícula | Punto medio, intersección, tangente, perpendicular, prolongación |
| Círculos y arcos | Círculo y elipse son paramétricos, pero se pintan con 4 Bézier. El arco del SVG se pasa a Bézier | **Arco como objeto propio** |
| Recortar, alargar, empalmar | Borrador hasta el cruce y esquinas de rectángulo | Las tres, exactas |
| Buscatrazos | Reajusta curvas con tolerancia ≈ 0,06 % del tamaño | Versión exacta, en OCCT |
| Desplazar trazado | Sí, con el mismo reajuste | Versión exacta |
| Símbolos | Sí, enlazados | Equivalen a bloques: usarlos en el DXF |
| Cotas y restricciones | No | Las dos |
| Escala de plano | No: 1:1 | Escala por mesa y cajetín |
| DXF | Escribe R12 en mm con polilíneas finas: un círculo sale como polilínea; no lee | Leer, y escribir círculos, arcos, capas y cotas |

**Por qué importa el círculo.** Las cuatro Bézier se separan del círculo un 0,027 % del radio [C, calculado]: 0,003 mm en
un anillo de 10 mm de radio, 0,014 mm en una pieza de 50 mm. Se ve perfecto. El problema es otro: FORMS no sabría que es
un círculo, y no habría cilindro, ni cota de radio, ni agujero estándar, ni concentricidad. Y un Buscatrazos con error de
0,06 % son 0,06 mm en una pieza de 100 mm: **no vale para fabricar**.

**Regla:** a FORMS llega la entidad original (círculo, arco, línea, elipse), nunca su dibujo. Un trazado libre llega
como B-spline exacta de su Bézier. Un dibujo importado que solo «parece» un círculo se **propone** como círculo, con su
error, y decide el usuario.

#### DXF y DWG

| Vía | Licencia | Veredicto |
|---|---|---|
| [ezdxf](https://ezdxf.readthedocs.io/en/stable/introduction.html) | MIT | **Usar** para leer y escribir DXF |
| ODA File Converter con ezdxf | Programa gratuito que [instala el usuario](https://ezdxf.readthedocs.io/en/stable/addons/odafc.html) [D] | **Opción para DWG**, como el DNG Converter; condiciones de uso comercial sin verificar ⚖ |
| SDK de la ODA | Cuota anual (§3.2) | Solo con demanda real |
| LibreDWG | GPL-3.0 | No dentro del programa |

#### Solucionadores de restricciones

| Solver | Licencia | Estado | Veredicto |
|---|---|---|---|
| **planegcs** (FreeCAD) | LGPL-2.1+ | Paquete de 0,6 MB, Windows, Python ≥ 3.12 [C] | **Primera opción** |
| SolveSpace: `py-slvs`, `python-solvespace` | GPL-3.0 | Sin versiones nuevas desde 2023 y 2022 | Fuera |
| `slvs` en PyPI, 3.3 | Su ficha marca MIT, pero el nombre y la versión son los de SolveSpace, que es GPL | Contradictorio | **No usar** sin aclararlo ⚖ |
| [ezpz](https://github.com/KittyCAD/ezpz) (Zoo) | MIT | Rust, activo, joven; sin paquete Python oficial (el `ezpz` de PyPI es otra cosa) [C] | **Segunda opción**: habría que compilarlo |
| [Kiwi](https://github.com/nucleic/kiwi) | BSD | Solo ecuaciones lineales: no resuelve tangencias ni distancias | No sirve para esto |
| [JSketcher](https://github.com/xibyte/jsketcher) | Propia: exige ceder el copyright de los cambios [C] | — | Fuera |
| Solver propio con NumPy | Nuestra | Newton o Levenberg–Marquardt para 8–10 restricciones | Respaldo. Resolver es lo fácil; decir **qué sobra o falta** es lo difícil |

#### Dónde vive el boceto

| Opción | A favor | En contra |
|---|---|---|
| A) Dentro de VECTOR | Un editor | FORMS dependería de su documento y su puerta |
| B) Propio de FORMS | Independiente | Segundo editor 2D: duplicado |
| **C) Motor 2D común, sin Qt, usado por los dos** | Un motor y un lienzo | Hay que separarlo con cuidado |

**Recomendación: C.** Una pieza `sketch2d` con entidades exactas (punto, línea, círculo, arco, elipse, B-spline),
restricciones, cotas y solver. **No sustituye a `vector_geom`:** VECTOR sigue pintando Bézier; la entidad exacta es el
dato y la Bézier, su dibujo.

- En VECTOR se activa por capa: «Capa técnica». Quien ilustra no nota nada.
- En FORMS se dibuja sobre una cara o un plano con **el mismo lienzo prestado** (`Shell.borrow_view`), como TATTOO y
  ENGRAVING.
- ENGRAVING, SIGNAGE y packaging ganan medidas exactas sin hacer nada propio.

```json
{"entities": [{"id": "e1", "type": "circle", "c": [0, 0], "r": 9.5}, {"id": "e2", "type": "line", "a": "p1", "b": "p2"}],
 "constraints": [{"id": "c1", "type": "tangent", "of": ["e1", "e2"]},
                 {"id": "c2", "type": "radius", "of": ["e1"], "value": {"expr": "talla / (2 * pi)"}, "driving": true}],
 "units": "mm"}
```

#### Enlace vivo VECTOR → FORMS

| Cambia en VECTOR | Sólido |
|---|---|
| Medida, posición o forma; mismos ids | Se rehace entero |
| Se parte una línea en dos | Las hijas guardan de quién vienen; se sigue si no hay duda |
| Se borra una línea de la que cuelga un redondeo | Esa operación queda en rojo; las que no dependen de ella siguen |
| El contorno queda abierto o se cruza | No se rehace: se conserva el último sólido bueno y se señala el punto |
| Se borra el dibujo entero | El sólido sigue con la **copia del boceto** guardada en `.pfform` |

El aviso es «El dibujo cambió» con **vista previa del antes y el después**. Se actualiza al pulsar, en un paso que se
deshace. Reparar es elegir el sustituto en pantalla. El automático, solo como opción y si nada se rompe.

### 6.11 FORMS como SketchUp, con núcleo de CAD

Directriz de David: trabajar como en SketchUp, con la potencia de FreeCAD y las vistas de Rhino. **Es viable.** La clave es
que el gesto directo **escriba una operación** en el árbol: quien no quiera verlo no lo verá, pero está.

| Gesto | Operación que se guarda | Cuidado |
|---|---|---|
| Dibujar sobre una cara | Boceto apoyado en esa cara | El plano se guarda con la cara y con una copia de respaldo |
| Empujar o tirar una cara recién extruida | **Cambia la distancia** de esa extrusión | No añade otra operación |
| Empujar o tirar otra cara plana | Extrusión que suma o resta | OCCT trae `BRepFeat_MakePrism` para esto [D] |
| Empujar una cara curva | Desplazamiento de cara | Puede fallar en redondeos: se avisa antes de soltar |
| Mover, girar, copiar | Transformación o repetición | Copias enlazadas, como los símbolos |
| Sígueme | Barrido por un camino | Falla con curvas muy cerradas |
| Redondear una arista | Redondeo | El fallo típico al cambiar medidas |
| Escribir un número a mitad del gesto | Valor exacto de la operación | Igual que en VECTOR |

**Inferencias** (ejes, punto medio, paralela, sobre la cara): `snap_core` ya decide el imán 2D [C]; hace falta la versión
3D, con candidatos en el espacio y prioridad en pantalla. Es trabajo de interfaz fino: es lo que hace que SketchUp se
sienta bien, y donde más se nota si queda a medias.

**Diferencia que hay que explicar:** en SketchUp la geometría suelta se pega y las caras sueltas valen. FORMS trabaja con
**cuerpos cerrados**; una cara suelta es un boceto. Es lo que permite medir, pesar y fabricar.

**Referencias a caras (naming topológico).** Con gestos directos el problema crece, porque el usuario señala caras sin
pensar en su origen:

1. OCCT informa en cada operación de qué formas se modifican, se generan y desaparecen
   [[D](https://github.com/Open-Cascade-SAS/OCCT/blob/master/dox/user_guides/modeling_algos/modeling_algos.md)]. Con eso
   damos ids estables a las caras.
2. Se apoya en esos ids, en el papel (tapa, lateral, redondeo) y en la geometría, por ese orden.
3. Si hay duda, se para y se pregunta. El árbol sigue bien hasta ahí.
4. OCCT tiene además su propio sistema de nombres (OCAF/TNaming) [D]. A comparar en la POC, no a dar por bueno.

**Fluidez.** Mientras se arrastra se dibuja una **vista previa barata** en el programa; OCCT calcula al soltar, en su
proceso. Si tarda, se ve la previa con un indicador. Empujar varias veces la misma cara se funde en una operación.

**Patente.** La de empujar/tirar de SketchUp ([US 6.628.279](https://patents.google.com/patent/US6628279B1/en)) figura en
Google Patents como caducada por fin de vida [D]. No se han buscado otras patentes ni diseños registrados ⚖. Los iconos deben
ser propios, no copias.

### 6.12 Visor común con una o cuatro vistas

Uno solo para FORMS, SCULPT y RENDER: planta, alzado, perfil y 3D a la vez, una sola vista o solo 3D.

| Opción | A favor | En contra | |
|---|---|---|---|
| **Un widget OpenGL partido en cuatro zonas** | Un contexto; la geometría se sube una vez | Hay que repartir el ratón y repintar solo la zona que cambia | **Recomendada** |
| Cuatro `QOpenGLWidget` | Cada vista es independiente | Qt comparte texturas y buffers entre los de la misma ventana [[D](https://doc.qt.io/qt-6/qopenglwidget.html#context-sharing)], pero los VAO se crean por contexto; más composición | Alternativa |

**¿Sirve la base de FASHION?** Sí, la parte ya sacada a `render3d/`. No su pintor de telas. Falta [C]:

| Pieza | Hoy | Hace falta |
|---|---|---|
| Cámara | Orbital en perspectiva; la ortográfica solo se usa para sombras | Vistas ortográficas de verdad y ajuste de encuadre común |
| Escala | Plano cercano mínimo de 5 mm | Adaptarlo: en joyería se trabaja a menos de 5 mm |
| Aristas | No dibuja líneas | Aristas del sólido, líneas ocultas, alambre y rayos X |
| Selección | Rayo contra todos los triángulos, devuelve la pieza | Cara, arista y punto; estructura de aceleración o identificadores pintados en GPU |
| Luz | Sombras y reflejos siempre | Modo técnico plano, sin sombras |
| Manipuladores y planos de trabajo | No | Sí |

- **Selección sincronizada:** un único estado de selección, cámara de cada vista aparte. Lo elegido en planta se ilumina en
  las cuatro. El visor solo pinta ese estado.
- **Rendimiento:** solo la vista 3D lleva sombras y reflejos; las otras tres, líneas y color plano. Al girar la 3D no se
  repintan las demás. Se espera menos del doble del coste de una vista [I]; se mide en la POC.
- **Ventanas sueltas:** `shell_detach` cambia la vista de ventana y Qt destruye entonces el contexto, salvo con
  `AA_ShareOpenGLContexts`, que el programa hoy no activa [C]. O se activa antes de crear la aplicación, y se vuelve a
  probar FASHION, o se vuelve a subir todo.
- **Modos:** FORMS abre en técnico, SCULPT en sombreado mate y RENDER en realista. Mismo visor, distinto ajuste.
- **Planta y perfil:** en España lo habitual es el sistema europeo (planta debajo del alzado); Rhino pone la planta arriba.
  Se sigue con el europeo (D-200); el motor admite los dos y el orden es un dato (`views.ORDERS`).

### 6.13 Importar modelos

Pedido por David el 22/12/2026 (D-205): traer modelos STEP, IGES o de malla y diseñar incluyéndolos.

| Formato | Entra en | Qué llega | Qué no llega | Unidades | Con qué |
|---|---|---|---|---|---|
| STEP | FORMS | Sólidos exactos; nombres, colores y ensamblaje si el archivo los trae | Árbol de operaciones, cotas y bocetos | En el archivo | OCCT, en el trabajador |
| IGES | FORMS | Superficies exactas, muchas veces sueltas; hay que coserlas | Árbol; a menudo, saber qué es dentro y fuera | En el archivo | OCCT, en el trabajador |
| STL | SCULPT; FORMS como referencia o cuerpo de malla | Triángulos | Unidades, colores, partes y curvas | **Se preguntan** | Lector propio |
| OBJ | Igual | Triángulos, grupos y UV; colores si viene su `.mtl` | Unidades | **Se preguntan** | `render3d/loaders`, por ampliar |
| PLY | Igual | Triángulos y, a veces, color por vértice | Unidades y partes | **Se preguntan** | Lector propio |
| 3MF | Igual | Triángulos cerrados, partes, colores | Curvas | En el archivo | Lector propio (ZIP + XML) |
| GLB | Igual, y RENDER | Partes, UV, materiales, texturas y luces | Curvas; esqueletos y animación se omiten y se dice | Metros, por norma | `render3d/scene_glb`, ya hecho |

**Comprobado el 22/12/2026 por la coordinadora con OCP 8.0.1.1, en una pieza simple:** un STEP se lee como sólido con su
volumen exacto (11803,65) y admite una operación encima; un IGES se lee y se cose hasta una cáscara sin bordes libres.

**Comprobado con dos IGES reales de SolidWorks 2016** (22/12/2026, medido por la coordinadora y repetido aquí con el mismo
resultado) [C]:

| Archivo | Qué llega | Qué sale | Tiempo |
|---|---|---|---|
| Poste | 50 caras sueltas | **Un sólido válido**, cerrado, 75 × 45 × 200 mm y 409.661 mm³ | 0,7 s |
| Conjunto con tablero | 320 caras sueltas | 11 sólidos cerrados. El tablero y su asa salen **unidos en uno**, y ese sólido no es válido ni después de repararlo | 6,6–11,3 s |

- **IGES no dice de qué pieza es cada cara.** Al coser, dos piezas que se tocan se vuelven una. Para un conjunto hay que pedir
  STEP; si solo hay IGES, mejor uno por pieza. FORMS lo avisa cuando salen varios sólidos.
- **La tolerancia manda:** cosiendo a 0,001 mm quedaban 84 bordes abiertos en el conjunto; a 0,01 mm, ninguno. Se prueba de
  menos a más, con un tope, y se enseña la usada.
- **Cerrado no es lo mismo que válido.** Se miran las dos cosas. Un sólido no válido entra como referencia, no como pieza.
- Las caras llegan como revolución o B-spline, aunque sean planos y cilindros: hay que reconvertirlas (§6.17).

**Ventana de FORMS v1** (22/12/2026, `forms_view`, `forms_panels`, `forms_canvas`) [C]: la lámina «FORMS A · Taller», suelta
(`python -m forms_view`) y sin registrar en el carril. Aún no se puede y sale «Próximamente»: equidistancia, sígueme, solevar,
unir/restar/intersecar, transportador, restricción, texto 3D, componente, pasar a SCULPT y llevar a RENDER. No estaban en la
lámina: agujero, ranura, patrones y simetría.

**Hecho en FORMS v1** (22/12/2026, `forms/importer.py`) [C]: se cose a 0,0001 · 0,001 · 0,01 · 0,05 mm y se para en la
primera que no deja lados abiertos. Después cada B-spline que ya es un plano, un cilindro, una recta o un círculo se cambia
por el de verdad y se juntan los trozos, y solo se acepta si el sólido sigue válido, cerrado y con el mismo volumen y
superficie. En el poste, de 636 aristas a 65, volumen con 1,7e-7 de diferencia y **de 7,2 a 0,11 s** al abrirlo; antes, reflejarlo
tumbaba OCCT. Del conjunto, 10 cuerpos entran como sólidos (dos, reparados al leerlos) y el tablero, solo como referencia; 24 s.

**Sin probar:** cualquier STEP real. Los nombres, colores y copias giradas de un conjunto STEP se leen bien en uno sintético.

**En FORMS**

1. Un STEP entra como **pieza importada**: una operación «Importado» sin nada dentro. Se coloca, se mide, sirve de
   referencia e imán, y encima se empuja, se corta, se une o se redondea. Sus medidas originales no se pueden cambiar.
2. Un IGES se cose con una tolerancia que se enseña. Si cierra, es una pieza; si no, queda como **referencia** con los
   bordes abiertos marcados: FORMS trabaja con piezas cerradas (D-198). Nunca se tapa un hueco sin decirlo.
3. Una malla es referencia, o cuerpo de malla para unir y restar con el resultado en malla (§6.9). Reconocer planos y
   cilindros propone; se acepta o se corrige (D-196). Es lo último en llegar: fase 13, no la primera entrega.
4. Los ensamblajes entran con sus piezas, copias y nombres cuando FORMS los admita (§6.16); una pieza repetida se guarda una
   vez. En la v1, un STEP con varias piezas se dice y se elige cuál entra.

**En SCULPT** las mallas se editan. Al entrar se revisan —cerrada, normales, triángulos nulos, duplicados— y se dice lo que
hay; reparar es un botón. Un STEP entra triangulado, con la tolerancia elegida, y enlazado a su original.

**Reglas comunes**

- **Unidades:** en STL, OBJ y PLY se pregunta con el resultado a la vista («¿mm? Mediría 120 × 80 × 40 mm»), con una
  propuesta que nunca se aplica sola. La respuesta se recuerda por archivo.
- **Ejes:** STEP, STL y 3MF suelen venir con Z arriba; PhootFlow usa Y arriba. Se propone el giro y se puede cambiar.
- **Enlazado o copiado:** se elige al importar. Enlazado: si el archivo cambia, aviso y «Actualizar»; nunca solo. Al
  actualizar un STEP, las operaciones hechas encima pueden perder su cara: se paran y se dice cuál (§6.4).
- **Archivos grandes:** siempre en el trabajador, con progreso y Cancelar. Primero una vista ligera y después el resto.
- **No confiable (§6.7):** tope de tamaño, triángulos y memoria; 3MF sin entidades XML ni rutas fuera del ZIP y con tope al
  descomprimir; un OBJ solo lee el `.mtl` y las texturas de su carpeta; nada se descarga.
- El original no se toca.

**Límites que habrá que decir en pantalla**

- STEP e IGES no traen el historial: «cambiar aquel radio» del programa de origen no es posible. Más adelante, FORMS podrá
  reconocer algunas operaciones por la forma (§6.17).
- Un STEP dañado o muy grande puede no abrirse. OCCT lee AP203, AP214 y parte de AP242: las anotaciones pueden perderse.
- Una malla no recupera su precisión: un cilindro reconocido es un ajuste, con su error medido.
- SLDPRT, CATPart, PRT, IPT, F3D, 3DM, SKP, DWG y FBX no se abren: hay que pedirlos en STEP o GLB (textos en §6.17).
- Hasta que exista el trabajador de OCCT no hay STEP ni IGES en ningún módulo, tampoco en RENDER.

### 6.14 RENDER v1: qué puede dar el motor

Láminas R-1…R-4 y C-1…C-4 de «RENDER A · Estudio», contra `render3d` (OpenGL). **No se enseña ningún botón sin función.**

| «Por confirmar» en la lámina | ¿v1? | Cómo, o por qué no |
|---|---|---|
| Escala y giro de la textura | **Sí** | Falta escribirlo: escala en mm, giro y posición por material |
| Enfoque (profundidad de campo) | **Sí** | En la imagen y en la vista parada, sumando muchas tomas de la cámara; mientras se mueve, no |
| Cola de render | **Sí** | Sobre `ai_core/jobs`; pinta por turnos sin parar la interfaz |
| Calidad Borrador y Normal | **Sí** | Normal suma muestras: bordes limpios, sombras suaves y enfoque |
| Calidad Final | **No, todavía** | Necesita otro motor (D-186). Se oculta hasta elegirlo |
| Vídeo | **En parte** | Recorrido entre cámaras guardadas. Animación de SCULPT, no: aún no existe |
| Región | **Sí** (22/12/2026) | «Zona» (R): un recuadro sobre el encuadre; la vista en vivo y la imagen salen solo de esa parte, con los mismos píxeles que en la entera. El giro y el vídeo salen enteros |

De los botones «seguros», estos llevan un matiz:

| Botón | Matiz |
|---|---|
| **Diamante y gemas** | Sin refracción: se ven como cristal claro con reflejos, **no como una joya real**. El ejemplo de la lámina no sale así en la v1; hace falta la calidad Final |
| Entorno | Fotos 360° en `.hdr`, traídas por el usuario; EXR, después |
| Luz de área | Sombra suave de verdad en Normal; aproximada mientras se trabaja |
| Vista en vivo | Es la vista normal del visor: el botón cambia entre trabajo y resultado |
| Medir, Imán | De punto a punto y a vértices y centros; aristas y cotas exactas llegan con FORMS |
| Rayos X (visor) | No está hecho; es pequeño y entra en la v1 |
| Perfil | La lámina dice «desde la derecha», pero a la derecha del alzado europeo va la vista **desde la izquierda**. Por confirmar con diseño |
| Modelos de FORMS y SCULPT | **Hecho** (23/12/2026): entran enlazados, como las prendas y los vehículos |

#### El ensayo de D-231 (23/12/2026)

`tests/test_render_d231.py`: una prenda de FASHION, un vehículo de SIGNAGE, una pieza de FORMS y una figura de SCULPT nacida de un dibujo de
VECTOR, en una escena. Se cambian las cuatro: RENDER avisa de las cuatro, nada entra solo, y al actualizar conservan su sitio y su tamaño.
Salen la imagen y el vídeo, y la escena se vuelve a abrir igual. Unos 45 s con la prenda simulada por primera vez, en borrador.

**D-231 no está cumplida.** Lo que falta, ninguno de RENDER:

| Paso de D-231 | Hoy |
|---|---|
| Personaje de VECTOR → SCULPT | Funciona. Si cambia el dibujo, SCULPT lo trae con «Poner al día», pero no avisa por su cuenta |
| Camiseta de FASHION **puesta** en el personaje | **No.** FASHION solo viste sus propios cuerpos por talla. Depende del cuerpo común (D-207) |
| Tatuaje de VECTOR **sobre** el personaje | **No.** Nada proyecta un dibujo sobre una malla ya hecha. Solo entra si va dibujado en la capa del personaje |
| Enlace SCULPT → RENDER | Con «Traer una figura de SCULPT…», completo. El botón «Enviar a RENDER» de SCULPT aún manda un GLB: avisa solo si se vuelve a enviar |
| Animación | No existe: el vídeo es el giro o el paso entre cámaras |

### 6.17 La calidad «Final»: qué haría falta para compararla (D-186)

Solo estudio, 23/12/2026. **No se ha descargado ni instalado nada.** [B] = leído en un buscador: las webs de Blender rechazan la lectura automática y hay
que confirmarlo allí a mano antes de decidir.

**Qué daría.** Luz que rebota, reflejos de unos objetos en otros, refracción (cristal y gemas) y cáusticas: lo que `render3d` no hace. Para
prendas, vehículos y producto mate, la diferencia será pequeña; para joyería, cristal e interiores, grande. Con eso se elige la escena de prueba.

| | Blender del usuario | LuxCore incluido |
|---|---|---|
| Licencia | GPL. No va dentro ni se descarga desde PhootFlow; las imágenes son del usuario (§3.5) ⚖ | Apache-2.0: puede ir dentro |
| Tamaño | Descarga ≈ 290–370 MB; instalado ≈ 770 MB (4.5 LTS) [B: [PortableApps](https://portableapps.com/apps/graphics_pictures/blender-portable-lts), [Softpedia](https://www.softpedia.com/get/Multimedia/Graphic/Graphic-Editors/Blender.shtml)] | 82,6 MB |
| En la RX 6800 | Por HIP, con ojo al controlador (abajo); si no, por procesador | **Cierra el proceso** (§9.0) |
| Quién lo mantiene | El usuario, con su versión | Nosotros |

**El riesgo es el controlador de AMD.** El 26.5.1 (mayo de 2026) rompió Cycles porque AMD pasó a ROCm 7, y Blender lo arregla en la 5.2
[B: [TechPowerUp](https://www.techpowerup.com/348925/amd-radeon-gpu-drivers-26-5-1-break-blender-cycles-path-tracing-engine),
[OC3D](https://overclock3d.net/news/software/amd-radeon-26-5-1-driver-breaks-blender-cycles-fix-incoming/)]. Este PC lleva uno de noviembre de 2024:
con él, lo prudente es probar una 4.5 LTS; con la 5.2 puede hacer falta actualizarlo, y eso también toca a LuxCore. No está comprobado. Consecuencia
para el producto: **PhootFlow tiene que probar la tarjeta con una imagen pequeña y, si falla, pasar al procesador y decirlo.**

**Cómo se conectaría**

1. **Buscarlo:** la ruta que elija el usuario en Ajustes, o la instalación de siempre. Se pregunta su versión y se comprueba que es una admitida.
2. **Llevarle la escena:** una carpeta del trabajo con `escena.glb` (ya lo escribe `scene_glb`) y `toma.json` (cámara, zona, luces de área, exposición,
   muestras). El GLB no sabe de luces de área, punto de tela, color de dentro ni foto 360°: van en el JSON.
3. **Lanzarlo** en proceso aparte: sin ventana (`--background`), sin ejecutar guiones de archivos (`--disable-autoexec`), con `--python guion.py`,
   `--python-exit-code` para saber si ha fallado y, tras `--`, `--cycles-device HIP` o `CPU`
   [B: [manual 5.2](https://docs.blender.org/manual/en/5.2/advanced/command_line/arguments.html)]. Límite de tiempo, progreso y cancelar con sus hijos (§6.6).
4. **Recoger la imagen sin tono** (EXR lineal) y pasarla por el nuestro: así la vista y la final tienen el mismo color. Hace falta leer EXR.
5. **En la cola de siempre**: un tercer valor de calidad, «Final». Sin Blender, el botón dice qué falta; nunca lo instala.

El guion de dentro de Blender usa su API de Python: **se publica aparte, con GPL**, y solo recibe el GLB y el JSON. Es lo que hay que preguntar en
la consulta legal ya decidida (3D-16) ⚖.

**La comparación.** Tres escenas ya hechas por nosotros: el ensayo de D-231, un anillo con piedra tallada y un frasco de cristal; 1600 × 2000 px; misma
cámara, luces y materiales. Se mira a ciegas (A, B, C) y se anota:

| Qué | Vale si |
|---|---|
| Encuadre | Contornos a ≤ 2 px de la vista |
| Color | Carta de grises con ΔE ≤ 2 |
| Tiempo | ≤ 2 min por imagen en la RX 6800; si va por procesador, ≤ 15 min y se dice antes |
| Ruido | No se ve a tamaño completo, con el limpiador de ruido puesto |
| Cancelar | < 2 s y sin procesos sueltos |
| **Lo que decide** | David ve la diferencia en el anillo o el cristal y le compensa pedir al usuario que instale otro programa |

**Hace falta de David:** permiso para instalar Blender en su PC solo para la prueba (≈ 350 MB) y, si la tarjeta no va, para actualizar el controlador. Trabajo
por delante: la prueba, un guion suelto sin tocar PhootFlow; integrarlo de verdad (luces, telas, EXR, cola, versiones) es bastante más y solo si gana.

**Recomendación:** hacer solo la prueba. Mientras tanto, que RENDER siga sin enseñar «Final».

---

### 6.15 Futuro: «Crear 3D desde fotos» (D-223)

Idea de David: con muchas fotos de una modelo quieta, obtener su figura en 3D. Vale también para productos y joyería. Se estudia
después de RENDER v1; aquí solo queda planteado.

- **Dos resultados distintos.** Malla con textura (fotogrametría): sirve para SCULPT, RENDER e imprimir, casi siempre tras limpiarla.
  Escena de puntos (*Gaussian splatting*): muy real para girar alrededor, pero no es una superficie; sigue descartada como vía a malla.
- **Mientras tanto:** se crea en otro programa y entra en RENDER como GLB u OBJ.
- **Lo primero que hay que comprobar:** qué motores tienen licencia para venderse dentro de PhootFlow y cuáles funcionan sin NVIDIA (el
  PC de David es AMD, RX 6800); tiempo, memoria y disco con 100 fotos; y calidad real con pelo, telas brillantes y pequeños movimientos.
- **Cómo encajaría:** elegir las fotos en EVENTS o LIBRARY, avisar antes de empezar si faltan ángulos o hay fotos movidas, calcular en
  segundo plano con cancelar, escalar con una medida conocida y dejar el modelo en LIBRARY unido a sus fotos.
- **Guía de toma** en ACADEMY: vuelta completa a varias alturas, mucho solape, misma focal, exposición y luz.
- **Personas:** copia digital de un cuerpo: permiso expreso para eso, todo en su equipo y fuera de lo que se comparte por defecto.

### 6.16 Ensamblajes en FORMS (D-240)

Después de la v1 de una pieza y antes de Mobiliario. Primero el motor, sin ventana: la ventana espera a sus dibujos aprobados.
**Estado (22/12/2026): motor de la primera versión hecho** en `forms/assembly.py`, `forms/joints.py` y `forms/occt_assembly.py`. Medido en el PC
de David: 200 uniones en 0,2 s; choques entre 300 copias sencillas en 0,3 s; 11 piezas de sus IGES, en 3 s. Averiguar qué unión sobra en
una cadena cerrada de cuatro barras tarda unos 3 s. Falta la ventana y todo lo que la tabla de abajo deja para después.

#### En llano: qué es un ensamblaje aquí

Un ensamblaje es **un montaje de piezas que ya existen**: una caja, su tapa y cuatro tornillos. No es una pieza con varios
cuerpos. Los cuerpos nacen y se cambian juntos, dentro de una receta; en un ensamblaje, cada pieza sigue siendo la suya y aquí
solo se dice **dónde va y a qué está unida**.

**Las piezas se enlazan.** Valen las de FORMS y las de un STEP o un IGES. El ensamblaje apunta a la pieza y guarda aparte
**cómo era la última vez que la aceptaste**. Con eso, si alguien la cambia, avisa y tú decides cuándo actualizar; y si se
borra o se mueve el archivo, avisa y el montaje se sigue viendo. Nunca cambia nada por su cuenta ni toca la pieza original.

**La misma pieza, varias veces.** Cuatro tornillos son una pieza y cuatro copias. Al actualizar la pieza cambian las cuatro.

**Las uniones.** Una pieza se deja quieta (la base) y las demás se unen a ella o entre sí:

| Unión | Qué hace | Ejemplo |
|---|---|---|
| Fija | Quedan pegadas tal como están ahora | Dos piezas soldadas |
| Cara con cara | Las dos caras quedan enfrentadas, tocándose o a una distancia | La tapa sobre la caja; una estantería a 300 mm |
| Eje con eje | Los dos ejes quedan en línea | Un tornillo en su agujero |
| Ángulo | Dos caras o ejes forman ese ángulo | Una puerta abierta a 90° |

Después de cada cambio, FORMS coloca las piezas y dice **lo que queda libre** («gira alrededor de su eje y se desliza por él»).
Eso no es un fallo: a veces es justo lo que se quiere. Si dos uniones piden cosas contrarias, dice **cuál choca con cuáles y por
cuánto**; esa se queda sin cumplir, a la vista, y lo demás sigue en su sitio. Si una cara elegida ya no existe, la unión se para
y se dice. Nunca se elige otra cara en silencio.

**Lo que se puede preguntar.** Qué piezas se meten una dentro de otra y cuánto (tocarse no es chocar), y la lista de
materiales: nombre, cantidad y medidas.

| Entra en la primera versión | No entra todavía |
|---|---|
| Piezas de FORMS, STEP e IGES enlazadas, con copias | Un ensamblaje dentro de otro |
| Aviso de pieza cambiada, dañada o que falta | Traer un STEP con todo su montaje de una vez, y exportarlo con estructura |
| Fija, cara con cara, eje con eje y ángulo | Engranajes, levas, topes y recorridos («de 0 a 110°») |
| Lo que queda libre y qué uniones chocan | Mover las piezas para ver cómo funcionan, y la vista explosionada |
| Choques entre piezas quietas, y aceptar los queridos | Choques mientras se mueve |
| Lista de materiales | Precios, plano de montaje y herrajes de la biblioteca |
| Guardar, versiones y deshacer | Medidas de una pieza ligadas a otra |

#### El diseño

**El formato, desde la v1.** La versión 2 mete la receta actual dentro de una lista de piezas. La v1 enseña una sola, pero el
archivo ya admite varias; uno de versión 1 se abre como un conjunto con una pieza y una copia.

```json
{"format": "phootflow-form", "version": 2, "units": "mm", "name": "Caja con tapa", "next": 8,
 "params": {"grosor": {"value": 3}},
 "parts": [
  {"id": "p1", "name": "Caja", "color": "#C8A46A", "material": "roble", "params": {}, "sources": [], "features": ["…"]},
  {"id": "p2", "name": "Tapa", "color": "#C8A46A", "material": "roble", "params": {}, "sources": [], "features": ["…"]},
  {"id": "p3", "name": "Tornillo M4 × 16", "link": {"asset": "…", "sha256": "…", "variant": "M4x16"}}],
 "copies": [
  {"id": "c1", "part": "p1", "fixed": true, "m": [1,0,0,0, 0,1,0,0, 0,0,1,0]},
  {"id": "c2", "part": "p2", "m": ["…"]},
  {"id": "c3", "part": "p3", "m": ["…"]}, {"id": "c4", "part": "p3", "m": ["…"]}],
 "joints": [
  {"id": "j1", "type": "faces", "a": {"copy": "c1", "face": {"…": "…"}}, "b": {"copy": "c2", "face": {"…": "…"}},
   "distance": 0, "flip": false},
  {"id": "j2", "type": "axes", "a": {"copy": "c1", "axis": {"…": "…"}}, "b": {"copy": "c3", "axis": {"…": "…"}}}]}
```

- **Pieza y copia.** La receta está una vez, en la pieza. Una copia es un sitio: editar la pieza cambia todas sus copias.
  «Hacer única» crea otra pieza. Color y material son de la pieza.
- **La matriz** (3 × 4, en mm) solo gira y desplaza. Escalar o reflejar cambia la pieza: una pata izquierda es **otra pieza**.
  La matriz es la última posición buena; con uniones, se recalcula.
- **Los ids no se reutilizan** y los nombres de cara («f2/side/e7») siguen siendo de cada pieza: con la copia delante no se
  confunden. Por eso no hay que cambiar el seguimiento de caras ya probado.
- **`link`** es una pieza enlazada, fijada por su huella: {"kind": "form", "id"} o {"kind": "step" | "iges", "path", "body"}, y
  `sig`. La receta que se aceptó está en `piezas/<sig>.json`, junto al ensamblaje: así deshacer y las versiones guardan solo la
  huella. Las de la biblioteca (`PHOOTFLOW_3D_ASSET_LIBRARY.md`, §5.2) usarán la misma clave.
- **`kind: "assembly"`** en la raíz dice que el `.pfform` es un ensamblaje. Se guardan en su propia carpeta, `forms/ensamblajes`:
  la ventana de una pieza no los ofrece.
- **Conjuntos dentro de conjuntos:** no en la primera versión. La clave `part` podrá apuntar a otro `.pfform`.

**Uniones.** Fija (`fixed`), cara con cara (`faces`, con `distance`), eje con eje (`axes`) y ángulo (`angle`). Se guardan por referencia, nunca por número
de cara, con **la misma regla que una operación**: si la cara o el eje se pierde, o podría ser otro, la unión se para, la copia
se queda en su última posición buena y se dice cuál es. Nunca se elige otra cara en silencio.

**Cómo se colocan.** Se parte de una copia fija y se coloca cada una respecto a las ya puestas, moviéndola lo mínimo. Lo resuelve
un solucionador propio pequeño, con NumPy, como el del croquis (`forms/solve.py`): sin dependencias nuevas. Si las uniones van en
círculo y así no sale, se mueven todas a la vez; si tampoco, se dice cuál choca, con cuáles y cuánto se separa. Lo que una unión deja libre (girar un tornillo) queda libre, y se enseña. El movimiento de bisagras y cajones, después.

**Choques.** Cajas primero y solo después la intersección exacta. Tocarse no es chocar: avisa si el volumen común pasa de una
tolerancia visible. Un tornillo roscado siempre se mete en su agujero, así que un choque se puede aceptar, y queda apuntado.

**Lista de piezas.** Copias por pieza, medidas, material y origen. Sale de los datos; no se escribe a mano.

**STEP con estructura (XCAF).** OCCT guarda la forma, el árbol, los nombres y los colores en un documento XCAF, y
`STEPCAFControl` lo escribe y lo lee [D]. Esos módulos están en el OCP 8.0.1.1 ya probado [C].

| Al escribir | Al leer |
|---|---|
| Cada pieza una vez; cada copia, un componente con su posición | Componentes que comparten forma → una pieza y sus copias |
| Nombre y color; material si se admite | Nombre y color; lo que falte queda «Pieza 1», «Pieza 2» |
| **No van:** receta, parámetros ni uniones. Se avisa antes de exportar | Piezas «Importado», con sus posiciones y **sin uniones** |

El documento XCAF vive solo dentro del trabajador mientras se lee o se escribe: el original sigue siendo el `.pfform`.
STL no lleva estructura. 3MF sí admite piezas y copias, y se amplía aparte.

**La ventana** (lámina «FormsEnsamblaje», D-264). La misma mesa de FORMS con lo suyo, en cuatro pestañas: Piezas, Unir, Choques y Materiales.
`forms_assembly_view.py` (lo que hace), `forms_assembly_panels.py` (lo que se ve) y `forms_assembly_canvas.py` (el lienzo) heredan de los de una pieza.

- Se pone delante de la pieza abierta, que queda guardada y como estaba. `FormsView.front` dice qué se está viendo.
- Lo que cambia el ensamblaje se calcula en otro hilo y llega ya medido: pintar nunca espera al motor.
- **Vista previa al unir:** se prueba en un ensamblaje aparte (`Assembly.trial`). Ni el documento, ni deshacer, ni el disco cambian hasta pulsar «Unir».
- Una pieza nueva entra al lado de las que hay: encima no se vería.
- Las miniaturas se calculan de una en una, solo si se ven, y se guardan en `forms/miniaturas`.
- **Empezar y abrir** (lámina «FormsEnsamblajeInicio», D-265; `forms_open.py`): al entrar en FORMS, «¿Qué quieres hacer?» encima de la pieza vacía, que
  se quita al dibujar y no vuelve. El menú del nombre crea un ensamblaje, vacío o con la pieza abierta ya puesta y quieta. «Abrir» enseña
  piezas y ensamblajes juntos. Un ensamblaje que nunca ha tenido piezas no se guarda.
- **Miniaturas** (`forms_pictures.py`): las mismas para piezas y ensamblajes, por la huella de lo que enseñan. Lo dañado enseña lo último bueno.
- Volver de un ensamblaje a la pieza vacía sin abrir otra cosa: «Nueva pieza», o Ctrl+K «Cerrar el ensamblaje y volver a la pieza».
- **Falta:** llevar un ensamblaje a RENDER, exportarlo a STEP con su estructura y verlo en LIBRARY.

**Qué medir antes de programarlo**

| Prueba | Se aprueba si (propuesta) |
|---|---|
| STEP de ida y vuelta: 5 piezas, 40 copias, dos niveles, nombres con tildes y colores | Mismas piezas, copias, nombres y colores; posición ± 1e-6 mm; volumen ± 1e-6 relativo |
| Ese STEP abierto en otro programa (FreeCAD, y uno comercial si se puede) | Árbol, nombres y colores a la vista |
| STEP ajenos con estructura | Se lee lo que traen; lo que no, se cuenta |
| 300 copias de 20 piezas en el visor, en cuatro vistas | ≤ 33 ms por imagen, sin repetir la malla en memoria |
| Editar una pieza con 100 copias | Se rehace **una** vez; ≤ 0,3 s más que la pieza suelta |
| Cambiar la caja de medida con 10 uniones | Todo en su sitio, o dicho; cero errores callados |
| Choques en 300 copias | ≤ 2 s en segundo plano, cancelable |
| Copia reflejada y copia escalada | Rechazadas con explicación |
| Abrir un `.pfform` de versión 1 | Mismo sólido, al bit en volumen |

### 6.17 FORMS y los programas de CAD (D-241)

Orden aprobado: STEP en los dos sentidos con la v1; con estructura al llegar los ensamblajes; después, reconocer operaciones; el
lector comercial, solo si hay clientes que lo pidan. D-242 añade otra vía, la conexión con el programa instalado
(§6.18).

#### Reconocer operaciones

Un STEP trae la forma, no cómo se hizo. **Reconocer es proponer una receta que da el mismo sólido**; no recuperar la original.

| Operación | Cómo se deduce con OCCT [I] | Confianza | ¿Existe en `.pfform`? |
|---|---|---|---|
| Agujero pasante o ciego | Cilindro completo hacia dentro, con su eje, diámetro y fondo | Alta | Sí |
| Agujero avellanado o con caja | Cilindros y conos con el mismo eje | Alta | No |
| Redondeo de radio constante | Cilindro, toro o esfera tangente a sus vecinas | Media: las cadenas y esquinas son lo difícil | Sí |
| Chaflán | Cara estrecha entre dos caras; ángulo y ancho constantes | Media: puede ser una cara de diseño | No |
| Extrusión | Dos caras planas paralelas y paredes en esa dirección → boceto y altura | Alta en placas y perfiles | Sí |
| Revolución | Todas las caras con el mismo eje | Alta | No |
| Ranura | Dos medios cilindros iguales y paralelos, unidos por dos planos | Alta | No |
| Vaciado | Caras interiores a distancia constante de las de fuera | Baja | No |
| Patrón lineal o circular | Operaciones iguales a pasos o ángulos iguales | Alta, una vez reconocidas | No |

OCCT da el tipo exacto de cada cara, sus vecinas y si el borde es entrante o saliente, y sabe **quitar** un agujero o un redondeo
y cerrar el hueco (`BRepAlgoAPI_Defeaturing`, presente en nuestro OCP [C]). No trae un reconocedor hecho para esto [I].
Las curvas y caras que llegan como B-spline o revolución aunque sean círculos, planos o cilindros se convierten antes
(`GeomConvert_SurfToAnaSurf`), con el error a la vista.

**Primer dato con archivos reales** (los dos IGES de §6.13; solo contar formas, sin rehacer nada) [C]:

| Pieza | Encontrado | Qué enseña |
|---|---|---|
| Poste | **Sus 11 agujeros:** 7 de Ø 5,11 y 4 de Ø 6; 4 redondeos de R 2; 7 fondos de broca. Las 50 caras, identificadas | Lo sencillo sale bien, también desde IGES |
| Tablero | 14 agujeros completos y 22 medias cañas de Ø 6,5, que son 11 **ranuras** | Falta «ranura» en la tabla: dos medios cilindros y dos planos. Es frecuente y no existe en `.pfform` |
| Tornillos | 6 caras de cada uno sin identificar | Lo que no se reconoce queda como cuerpo |

Contar agujeros no es reconocer operaciones: **falta quitarlos, rehacerlos y comparar**, que es la prueba que cuenta. Un agujero
suele llegar partido en dos medios cilindros; se juntan por eje y diámetro antes de contar.

**Seis de esas nueve operaciones aún no existen en FORMS.** Reconocer un chaflán no sirve si no hay chaflán que editar: primero
la operación, después su reconocedor.

**Cómo encaja en el árbol**

1. La pieza entra como «Importado», y ese sólido **se guarda siempre**.
2. Se pelan operaciones de fuera hacia dentro: redondeos, agujeros y, al final, el cuerpo. Cada una se quita del sólido y se apunta.
3. Lo que queda es una extrusión o una revolución; si no se sabe, sigue siendo «Importado», ahora más simple.
4. **Prueba obligatoria:** se rehace la receta y se compara con el original. Si no da el mismo sólido, se retira la última
   operación y se vuelve a probar. Si nada cuadra, queda como estaba, entero.
5. Se enseña antes de aceptar: «Reconocidos 12 agujeros y 4 redondeos. El cuerpo queda importado». Lo no reconocido, marcado.

**El mismo sólido** quiere decir, a la vez: válido, mismo volumen y área (± 1e-6 relativo), volumen de las dos diferencias
≤ 1e-6 del total y ninguna cara a más de 0,001 mm. Con un IGES se compara contra el sólido **ya cosido y convertido**, no contra las
caras sueltas, y se dice la tolerancia usada: coser a 0,01 mm ya mueve más que ese límite. El número de caras se informa, pero no manda: una cara partida en dos es la
misma forma.

Las medidas reconocidas entran como números normales. PhootFlow **no** adivina la intención: seis agujeros iguales pueden
proponerse como patrón, pero «el diámetro es la mitad del grosor» lo decide una persona.

**Cómo se mide**

| Medida | Se aprueba si (propuesta) |
|---|---|
| Sólidos distintos dados por buenos | **Cero** |
| Piezas propias con receta conocida (50): operaciones encontradas | ≥ 95 % de agujeros; ≥ 85 % de redondeos simples |
| Operaciones inventadas | ≤ 2 % |
| Piezas públicas de cada programa | Se publica el porcentaje de cada uno, **sin prometer antes** |
| Editar después: cambiar un diámetro y un radio | ≥ 90 % se rehace; el resto lo dice |
| Tiempo en una pieza de 500 caras, **sin contar abrirla** | ≤ 10 s, con progreso y Cancelar. Solo abrir y coser 320 caras de IGES ya costó 6,6–11,3 s |

#### Analysis Situs, leído en su repositorio

Leído el 22/12/2026 en [gitlab.com/ssv/AnalysisSitus](https://gitlab.com/ssv/AnalysisSitus), sin descargarlo ni compilarlo.

| Pregunta | Respuesta |
|---|---|
| Licencia de la parte abierta | **BSD de 3 cláusulas**, confirmada en su `LICENSE` y en la cabecera de los reconocedores mirados [C]. No se han revisado todos los archivos |
| ¿Está vivo? | Sí: cambios el 21/12/2026; última versión etiquetada, v2026.1.1 [C] |
| Reconocedores abiertos | Agujeros taladrados, redondeos y chaflanes en cadena, cavidades, ejes, zonas aisladas y superficies simples escondidas en B-splines [C]. **Patrones y vaciados: no los he encontrado** |
| De pago | Chapa y su desarrollo, mecanizado CNC y reconocer en DXF. Es un submódulo aparte (`ext`) que no viene en la copia pública; sin precio publicado [C]. Su web dice que la lógica de alto nivel de fresado y chapa está ahí, no en lo abierto [C] |
| Piezas con otra licencia | **Triangle**, incluido y activado de serie, prohíbe el uso comercial sin permiso de su autor; se apaga con `USE_TRIANGLE=OFF` [C]. Su variante de OCCT es LGPL-2.1 [C]. **Mobius**, obligatorio: no he encontrado su licencia. No he visto GPL, pero la revisión no es completa ⚖ |
| Versión de OCCT | Una **variante propia de la 7.6.0** [C]. Nosotros usamos la 8.0.1 |
| Uso desde Python | C++; no hay paquete «analysissitus» en PyPI [C] |
| ¿Se puede usar solo el algoritmo? | **Sí.** El reconocedor de agujeros solo incluye su grafo de caras vecinas y OCCT [C]. BSD-3 permite adaptarlo conservando su aviso |

| Opción | A favor | En contra |
|---|---|---|
| **A. Adaptar los algoritmos** a Python sobre nuestro OCCT 8 | Un solo motor, solo lo que haga falta, sin DLL nuevas | Hay que escribirlo y probarlo; Python es más lento |
| B. Compilarlo como otro proceso y pasarle el sólido en BREP | Lo ya hecho por ellos | Dos OCCT, compilar y firmar más binarios, Mobius sin aclarar |
| C. Pagar sus extensiones | CNC y chapa hechos | Precio desconocido; no cubre lo que pide D-241 |

**Recomendación: A**, empezando por agujeros y extrusiones, que son lo más seguro y lo que más se cambia. Redondeos, después.

#### Archivos de prueba, por aprobar

**No se ha bajado ninguno.** La mejor fuente es el [NIST](https://www.nist.gov/el/systems-integration-division-73400/mbe-pmi-validation-and-conformance-testing/download-free-cad):
su página permite usar los modelos sin restricciones, agradece que se cite y no deja usar su logotipo en promoción [C].

| Paquete | Programas y versión | Contenido | Tamaño |
|---|---|---|---|
| [STEP de FTC y CTC](https://www.nist.gov/document/nist-pmi-step-files) | STEP AP203 y AP242 | Piezas mecánicas con muchos agujeros | 14 MB |
| [FTC y CTC, originales](https://www.nist.gov/document/nist-ftc-ctc-pmi-cad-models) | CATIA V5-6R2019, NX 1980, Inventor 2021, Creo 10, SolidWorks MBD 2018 | Las mismas, en su formato | 60 MB |
| [STC](https://www.nist.gov/document/nist-stc-pmi-v4) | CATIA V5-6R2023, NX 2027, Inventor 2024, Creo 10. **Sin SolidWorks** | Simplificadas, de 2023 | 51 MB |
| [HTC](https://www.nist.gov/document/nist-htc-pmi-cad-models) | CATIA V5, Creo, NX | **Agujeros** de todo tipo: ideal para el reconocedor | 6 MB |
| [MTC](https://www.nist.gov/document/nist-cad-models-mtc-assembly) | NX, SolidWorks | **Ensamblaje:** caja, tapa, placa y tornillería | 16 MB |

- **Para empezar bastan tres:** STEP de FTC y CTC, HTC y MTC. Los originales solo sirven con el programa instalado (D-242).
- **Falta saber** qué programa escribió cada STEP: la página no lo dice. Hasta verlo dentro del archivo, no se puede dar un
  resultado «por programa».
- Los modelos de muestra de Analysis Situs son útiles, pero no consta de quién es cada uno: fuera.
- **Lo mejor para medir bien** es una pieza hecha a propósito en cada programa y guardada en STEP, con su receta apuntada. Pueden
  hacerla clientes o conocidos de David, con permiso por escrito. **Antes hay que resolver una duda legal** ⚖: el contrato de
  SolidWorks limita usar lo que produce para desarrollar programas de la competencia (§6.18); los demás están sin leer.
- **Ya hay archivos reales de SolidWorks**, aportados por David: 23 originales y 2 IGES. Vienen de GrabCAD y son de otro autor: solo
  para probar en local. No van al repositorio, a pruebas publicadas ni al programa. No traen STEP ni imagen del árbol, así que
  no sirven todavía para saber si lo reconocido coincide con cómo se hizo la pieza. Las condiciones de GrabCAD siguen sin leer ⚖.
- **Lo más útil ahora:** esas mismas piezas en **STEP**, con una captura de su árbol, cuando la duda legal de §6.18 esté aclarada.
- Nada de esto va al repositorio público.

#### Al soltar un archivo propio de otro programa

No se intenta abrir ni se lee por dentro. Los nombres de menú hay que comprobarlos en cada programa y en español antes de
publicarlos [I].

| Extensión | Programa | Texto propuesto |
|---|---|---|
| `.sldprt`, `.sldasm` | SolidWorks | «Es un archivo de SolidWorks y PhootFlow no puede abrirlo. En SolidWorks: Archivo › Guardar como, y elige **STEP AP214** o AP242. Suelta aquí el archivo .step.» |
| `.CATPart`, `.CATProduct` | CATIA | «Es un archivo de CATIA y PhootFlow no puede abrirlo. En CATIA: Archivo › Guardar como, y elige **stp**. Suelta aquí el archivo .stp.» |
| `.ipt`, `.iam` | Inventor | «Es un archivo de Inventor y PhootFlow no puede abrirlo. En Inventor: Archivo › Exportar › Formato CAD, y elige **STEP**. Suelta aquí el archivo .stp.» |
| `.prt` | **Creo o NX** | «Los archivos .prt pueden ser de Creo o de NX, y PhootFlow no abre ninguno de los dos. En Creo: Archivo › Guardar como › Guardar una copia, tipo **STEP**. En NX: Archivo › Exportar › **STEP**. Suelta aquí el archivo .stp.» |
| `.asm` | Creo; también lo usan otros programas | «Este .asm parece un conjunto de CAD, y PhootFlow no puede abrirlo. Si es de Creo: Archivo › Guardar como › Guardar una copia, tipo **STEP**. Si es de otro programa, guárdalo también en STEP.» |

- En todos se añade: «STEP conserva la forma y las medidas, no las operaciones con las que se hizo.» En conjuntos, además:
  «Guarda el conjunto entero en un solo STEP, para no perder las piezas.»
- Creo numera sus versiones: `pieza.prt.3` y `conjunto.asm.12` también tienen que reconocerse.
- `.prt` y `.asm` **no se adivinan**: se dan las dos respuestas. Mirar la cabecera para distinguirlos queda sin comprobar.

### 6.18 Conectar FORMS con el programa de CAD instalado (D-242)

Estudio del 22/12/2026 con documentación oficial. **No se ha instalado ni probado nada.** David dice que tiene SolidWorks, pero no en
este PC; falta saber la versión y el tipo de licencia. Todo lo que solo se ve con el programa delante va marcado «por probar». Sin ingeniería inversa de formatos ni de lectores.

> **Lo primero es legal, no técnico ⚖.** El [contrato de cliente de SolidWorks](https://www.solidworks.com/sw/eula.htm) prohíbe,
> salvo permiso o acuerdo escrito aparte, usar el programa **o lo que produce** para desarrollar aplicaciones que se repartan a
> terceros o que compitan, directa o indirectamente, con Dassault [C]. FORMS encaja en las dos cosas. La API existe para que otros
> la usen, así que puede haber una vía autorizada, pero hace falta **por escrito antes de programar o probar**. Afecta también a
> hacer nosotros piezas de prueba con SolidWorks (§6.17).

#### SolidWorks: qué da su API

Leído en la [ayuda oficial de la API, versión 2024](https://help.solidworks.com/2024/english/api/sldworksapiprogguide/Welcome.htm).

| Parte | Leer | Con qué |
|---|---|---|
| Árbol de operaciones | Sí: tipo de cada una y su objeto de datos; **no todos los tipos lo tienen** [C] | `IFeature.GetTypeName2`, `GetDefinition` |
| Croquis | Líneas, arcos, splines, elipses y parábolas; relaciones y posición en la pieza [C] | `ISketch`, `RelationManager`, `ModelToSketchTransform` |
| Cotas | Valor, por configuración [C]. La API trabaja en **metros y radianes** [C] | `IDimension.GetSystemValue3` |
| Extrusión y corte | Profundidad, condición final, desde dónde y contornos elegidos [C] | `IExtrudeFeatureData2` |
| Agujeros, redondeos, chaflanes, vaciados, revoluciones, simetrías y patrones | Hay un objeto de datos para cada uno [C]; qué trae exactamente, por probar | `IWizardHoleFeatureData2`, `ISimpleFilletFeatureData2`, `IChamferFeatureData2`, `IShellFeatureData`, `ILinearPatternFeatureData`… |
| Caras de cada operación | Sí; una cara puede ser de varias [C] | `IFeature.GetFaces` |
| Ensamblajes | Posición de cada componente; tipo de relación y sus elementos [C] | `IComponent2.Transform2`, `IMate2` |

| Pregunta | Respuesta |
|---|---|
| ¿Crea operaciones? | Sí. Por ejemplo `FeatureExtrusion3` crea una extrusión [C]; hay que preparar antes su croquis |
| ¿Guarda `.sldprt`? | Sí: `SaveAs3` guarda el documento y también lo convierte a STEP según la extensión [C]. Quien escribe el archivo es SolidWorks, no nosotros |
| ¿Desde Python? | La ayuda admite programas `.exe` en cualquier lenguaje compatible con COM; no nombra Python [C]. Con `pywin32` (PSF) o `comtypes` (MIT) debería funcionar [I], por probar |
| ¿En un proceso aparte? | Sí. Es más lento que un complemento interno; `CommandInProgress` reduce las actualizaciones [C]. Cuánto tarda, por probar |
| ¿Hace falta el programa? | Sí, instalado y con licencia [I]. Si lo arranca nuestro proceso, se cierra al terminar este [C] |
| ¿Toca el archivo? | Leer las selecciones de una operación **retrocede el modelo** mientras se lee, y luego hay que devolverlo [C]. Por eso, siempre sobre **una copia** |
| ¿Y sin el programa? | Existe Document Manager, que no lo necesita [C], pero está pensado para gestionar archivos. Su clave es solo para clientes con suscripción y **no se puede repartir con un programa** [C]. Descartado |
| Ediciones Maker y de estudiante | Un archivo Maker nativo solo se abre con licencia Maker; la de estudiante no admite uso comercial [D] |

#### Los demás programas

| Programa | API | ¿Licencia aparte? | Leer | Escribir |
|---|---|---|---|---|
| **Inventor** | COM; su web nombra Python [C] | No consta en lo leído; condiciones de Autodesk, **sin leer** | Croquis, extrusiones, agujeros, redondeos, chaflanes, patrones y uniones de conjunto [C] | Crea operaciones y guarda su documento [C]. Apprentice, gratis y aparte, solo consulta geometría y estructura [C] |
| **CATIA V5** | Automatización con VBA, incluida en V5 según la ficha de V5R20 [D]; Python por COM, según terceros [D]. CAA (C++), aparte | CAA RADE, **sí** [D]. Automatización: parece que no, sin confirmar | Por probar | Extrusiones, según terceros [D] |
| **NX** | NX Open, también en Python [D] | Cada función indica qué módulo exige; en C++ y .NET hay además firma y licencia de autor [D] | **Sin comprobar:** su documentación pide cuenta | Sin comprobar |
| **Creo** | VB API por COM, desde fuera y también sin ventana [C]. Una sola conexión y un solo hilo [C] | VB API: incluida, según el foro de PTC [D]. TOOLKIT: de pago para desarrollar y para usar [D] | Lista y tipo de operaciones, padres e hijos, cotas y patrones [C]. Croquis, sin comprobar | Suprimir, borrar y reordenar; crear, a partir de operaciones de usuario ya preparadas (UDF) [C]. Libremente, parece cosa de TOOLKIT [I] |

**Lectura:** Inventor es el más abierto en lo técnico. Con SolidWorks la documentación es la mejor, pero hay una cláusula en
contra. Creo se lee bien y se escribe mal. De NX no se puede decir nada todavía.

#### De su árbol al `.pfform`

1. Un proceso aparte (`cad_puente`, nombre provisional) abre **una copia**, recorre el árbol y devuelve datos neutros en JSON.
   FORMS no conoce ningún programa concreto; si el puente se cae, PhootFlow sigue.
2. En el mismo momento pide al programa un **STEP de esa copia**: es la referencia para comparar.
3. Cada operación se traduce y se rehace en orden con OCCT.
4. **Si una no tiene equivalente**, se pide el sólido tal como estaba justo después de ella; entra como «Importado hasta aquí» y las
   siguientes siguen encima. Se dice cuál fue: «Solevado 2 no existe en FORMS: queda como cuerpo».
5. Se compara el resultado con el STEP: la misma prueba de §6.17 (volumen, área, diferencias y distancia). Si no coincide, se retrocede
   hasta la última operación buena, y si nada cuadra entra solo el STEP.

| En el programa | En `.pfform` | Hoy |
|---|---|---|
| Croquis con líneas, círculos y arcos | `sketch` | Sí; relaciones y cotas, según el solucionador |
| Extrusión o corte, a medida o pasante | `extrude` | Sí |
| Agujero simple | `hole` | Sí. Con rosca o avellanado: no |
| Redondeo de radio constante | `fillet` | Sí. Radio variable: no |
| Chaflán, revolución, vaciado, patrón, simetría | Operación nueva | No: queda como cuerpo |
| Barrido, solevado, superficies, chapa | — | No: queda como cuerpo |
| Ecuaciones y configuraciones | `params` | Solo los valores de la configuración activa; se dice |
| Componentes y relaciones de conjunto | `copies`, `joints` (§6.16) | Con los ensamblajes. Relación sin equivalente: posición fija |

Lo delicado son las **aristas elegidas**: hay que encontrar en nuestro sólido la que tenía el redondeo en el suyo. Se busca por
posición y tipo; si hay más de una candidata, se para y se dice.

**De vuelta al programa:** después, y aparte. Solo operaciones que existan en los dos lados; lo demás viaja como sólido. Siempre a
un archivo **nuevo**: nunca se guarda encima del original.

#### Qué medir, cuando haya permiso y programa

| Prueba | Se aprueba si (propuesta) |
|---|---|
| Placa con agujeros y redondeos: ida | Mismo sólido y todas sus operaciones editables |
| 20 piezas reales con permiso | **Cero** sólidos distintos dados por buenos; se publica qué parte llega editable |
| Archivo de origen | Idéntico byte a byte después de leerlo |
| Pieza de 100 operaciones | ≤ 60 s, con progreso y Cancelar |
| Programa cerrado, ocupado con un aviso, sin licencia o de otra versión | Mensaje claro; nada colgado ni procesos olvidados |
| El usuario ya lo tenía abierto con trabajo | No se toca su sesión ni sus documentos |
| Ida, cambio de un diámetro y vuelta | El programa abre la pieza nueva sin errores de reconstrucción |

#### Para decidir

| Opción | Qué supone |
|---|---|
| **A. Preguntar antes a Dassault por escrito**, y leer mientras las condiciones de Autodesk | Sin riesgo ni gasto; puede tardar o ser que no |
| B. Empezar por Inventor | Técnicamente es bueno, pero sus condiciones están sin leer y nadie ha dicho que lo use |
| C. Dejar la conexión y quedarse con STEP y reconocer operaciones | Sirve para todos los programas a la vez; se pierden cotas y nombres originales |

**Recomendación: A**, dentro de la consulta legal ya prevista (3D-16), y **sin frenar C**, que no depende de nadie. De David falta saber
la versión y el tipo de licencia de su SolidWorks: comercial, de estudiante o Maker cambia lo que se puede hacer.

### 6.19 Chapa y desplegado (D-266)

**Se puede, y con lo que ya hay.** OCCT da las caras y las medidas; el resto es código propio (`forms/occt_sheet.py` lee,
`forms/sheet.py` abre, `forms/sheet_out.py` saca). No se ha mirado ni copiado FreeCAD SheetMetal (LGPL). Sin dependencias
nuevas. Motor y ventana hechos (lámina FormsChapa, D-275) y probados con piezas propias; **falta probar con una chapa de un taller**.

**Cómo.** 1) El espesor: desde cada cara se mide hasta la de enfrente; gana el que más superficie tiene. 2) La piel: desde la
cara plana más grande se sigue por las aristas suaves, planos y cilindros. 3) Cada pliegue pasa a ser una franja y las
caras se giran a su sitio. 4) Comprobaciones: el contorno cierra, nada se pisa y el volumen cuadra con esa chapa.

**Alargamiento.** Ancho del pliegue = giro × (radio interior + K × espesor), con K entre 0 y 0,5. También vale el
descuento que use el taller, o cambiar el radio: las alas se ajustan para que la pieza mida lo mismo por fuera. Regla general o
distinta en cada pliegue. PhootFlow propone K = 0,44 como punto de partida **orientativo**: depende del material y del útil.
Para cortar en serie, lo fiable es una prueba en el taller. Se guarda por taller, material y espesor (abajo).

| Caso | Resultado |
|---|---|
| Alas planas con pliegues de cualquier ángulo hasta 180° o más, arriba o abajo, en cadena o en cruz | Exacto, con la regla elegida |
| Agujeros y recortes en las zonas planas | Exacto: un círculo sigue siendo un círculo |
| Ventana recta que corta un pliegue | Exacto; la línea de pliegue se interrumpe |
| Agujero redondo cortado encima de un pliegue | **Aproximado** y avisado: al doblar se deforma |
| Borde biselado o avellanado | Se dibuja el de la cara que se ve, y se avisa |
| Pliegue sin radio (arista viva) | No sale así; «Arreglar» le da un radio |
| Cono, cazoleta, nervio, forma libre | No sale |
| Tubo o perfil cerrado | No sale: falta decir por dónde se corta |
| Rebaje o trozo de otro espesor | No sale: el volumen no cuadra |
| Partes que caen una encima de otra al abrirse | No sale de una sola chapa |

«No sale» quiere decir que se explica el motivo y no se deja guardar el DXF ni pasarlo a VECTOR.

**Salida.** Capas `CORTE`, `PLIEGUE_ARRIBA` y `PLIEGUE_ABAJO`, en mm. En VECTOR son capas técnicas, más una capa normal «Notas
de pliegue» con «1 · 90° arriba · R 2» junto a cada línea. El DXF lleva las líneas, no los textos: ángulo, sentido, radio,
factor K, ancho y descuento van en la lista de pliegues. «Arriba» es hacia quien mira; se puede elegir la cara que se ve.

**Chapa desde cero.** Cabe. La base es un contorno con «Dar volumen» y su espesor. Nueva operación `flange` («Pestaña»): arista,
largo por fuera, ángulo (menos de 180°), radio y separación a cada esquina; en varias aristas a la vez y sobre otra
pestaña. Sigue a sus parámetros y avisa si choca. Aún no: dobladillos, cortar por una arista para abrir un tubo,
conos ni plegar una chapa plana por una línea.

**Medidas de prueba** (contra la cuenta a mano, menos de 0,00001 mm de diferencia): escuadra, Z con 45° y 90°, pliegue de 180°, U,
bandeja, escuadra pasada por STEP y girada en el espacio. Comprobado que no sale en espejo. Leer una caja de cuatro alas tarda
menos de 1 s la primera vez; cambiar K después, 3 ms; con cortes curvos encima de un
pliegue, unos 0,3–0,5 s.

**La ventana** (`forms_sheet_view.py`, 23/12/2026). Pestaña «Chapa» con «Pestaña» y «Desplegar». Al desplegar, la pieza y el
desplegado van lado a lado con la lista de pliegues debajo; elegir un pliegue en un sitio lo marca en los tres. Lo elegido (factor
K, descuento, radio, cara) se guarda con la pieza y se deshace sin rehacer el sólido; si un pliegue cambia, su ajuste propio deja
de usarse y se dice. Todo se calcula en el proceso del motor, con Cancelar; desplegar se para solo a los 20 s. Mientras calcula, o
si se cancela, sigue a la vista el dibujo anterior, pero no se puede sacar. En VECTOR, los pliegues van a trazos (arriba) o a trazo
y punto (abajo), todos con la tinta azul de pantalla de las capas técnicas; una nota ofrece «Volver a FORMS» (`vector_return.py`).

**Revisar y arreglar** (D-276 y D-277; `forms/sheet_check.py` avisa y propone, `forms/sheet_fix.py` aplica, `forms_sheet_fix_view.py`
es la ventana). Cada arreglo es una operación `fix` de FORMS: cortes y añadidos exactos sobre el sólido, que se prueban antes de
proponerlos y se rechazan si el volumen no cambia lo que debe. Se deshacen uno a uno; el STEP traído no se toca.

| Grupo | Qué |
|---|---|
| Se arregla sin cambiar cómo encaja, de una vez | Cortes en las puntas de un pliegue, separar esquinas, pliegue sin radio o con poco radio (por fuera mide lo mismo) |
| Lo decide el usuario, de una en una | Mover, agrandar, juntar o quitar un agujero; alinear dos enfrentados; alargar o quitar una pestaña |
| Se dice y no se toca | Agujeros avellanados o no redondos, esquinas que no están a escuadra, un radio que pisaría un agujero, moldes, conos, tubos, zonas de otro espesor |

| Distancia mínima (T = espesor) | Propuesta | De dónde sale |
|---|---|---|
| Agujero a pliegue, desde donde empieza | 3,5 T | 2,5 T + radio, [Geomiq](https://geomiq.com/sheet-metal-design-guide/); [Hubs](https://www.hubs.com/guides/sheet-metal-fabrication/) pide 2 T y [Protolabs](https://www.protolabs.com/services/sheet-metal-fabrication/design-guidelines/) 4 T |
| Entre agujeros | 2 T | Hubs, para láser; para punzonado, Geomiq pide 6 T |
| Agujero a borde | 2 T | Geomiq; Hubs admite 1 T |
| Tamaño de un agujero | 1 T | Protolabs, Geomiq y Hubs |
| Pestaña, por fuera | 4 T | Protolabs y Geomiq; con una V de 8 T harían falta unos 6 T |
| Radio interior | 1 T | Hubs y Geomiq |
| Corte en un pliegue | 1 T de ancho (mínimo 1 mm), T + radio de fondo | Hubs y Geomiq; el mínimo de 1 mm es criterio nuestro |
| Hueco de esquina | 1 mm | Criterio nuestro: no hemos encontrado una cifra publicada |

Son orientativas y se cambian. «Guardar para este taller» las guarda con el factor K o el descuento, por material y espesor, dentro de los
perfiles de fabricante de `production.py` (`forms/shops.py`); un taller que solo pliega no sale en las listas de imprenta. Lo de otro
material o espesor nunca se usa por parecido. Al revisar no se cambia nada, y sacar una chapa con cosas pendientes avisa antes.

### 6.20 Instalar el motor de FORMS y usarlo desde el .exe

**No hay que publicar nada nuestro.** «Instalar el motor», en la pantalla de FORMS, baja dos archivos de su sitio oficial, solo
cuando se pulsa (`forms/installer.py`):

| Descarga | Origen | Tamaño | Licencia |
|---|---|---|---|
| Python 3.13.17 «embeddable» | [python.org](https://www.python.org/downloads/windows/) | 11,4 MB | PSF |
| `cadquery-ocp-novtk` 8.0.1.1.0 (OCCT y su enlace) | [pypi.org](https://pypi.org/project/cadquery-ocp-novtk/8.0.1.1.0/) | 47,8 MB | OCCT: LGPL-2.1 con excepción; enlace: Apache-2.0 |

**Cómo.** Tamaño y SHA-256 fijos en el código. Se abre en una carpeta aparte, se arranca y calcula una pieza de prueba, y solo
entonces pasa a `%APPDATA%\PhootFlow\motores\occt`, con sus licencias en `LICENCIAS.txt`. Cancelar, quedarse sin red o un apagón no
tocan lo que hubiera. El Python va dentro de esa carpeta: no se instala en Windows, y vale igual con el .exe y con la versión de código.

**El .exe.** `build.yml` deja `forms` y `sketch2d` como archivos (`motor_forms`), que es lo que lee ese Python; al lanzarlo se quita la
carpeta de DLL de PyInstaller, que si no heredaría. Si el motor está y no arranca (antivirus, archivo dañado), FORMS lo dice y ofrece
instalarlo de nuevo.

**Probado** (23/12/2026): un .exe pequeño hecho con PyInstaller y las mismas opciones, sin Python en la ruta, arranca el motor en 3,5 s
y despliega una chapa. En esa prueba, el motor y el Python eran los 3.11 de este PC. **Falta:** la descarga real de los dos
archivos de la tabla, PhootFlow.exe completo y un PC con Smart App Control, que puede bloquear las bibliotecas de OCCT, sin firma.

### 6.21 Archivos de FORMS y salida a otros programas (D-287, D-288)

**Tres extensiones** (`forms/kinds.py`): pieza `.pfpart` (la chapa es una pieza), pieza soldada `.pfweld`, ensamblaje `.pfasm`. Dentro va
`kind`; si no coinciden, manda lo de dentro y se dice. Un `.pfform` de antes se abre siempre; al guardarlo pasa a la suya con sus
versiones, y el de antes solo se quita cuando el nuevo se ha vuelto a leer igual (`forms/store.py`).

**Dos sitios.** La copia de trabajo sigue en AppData, en JSON suelto: el autoguardado y las versiones no tocan nunca el ZIP. «Guardar en
una carpeta…» (Ctrl+Mayús+S) escribe el archivo de la persona; después, Ctrl+S lo pone al día, y si alguien lo cambió fuera pregunta antes.

**El archivo es un ZIP** (`forms/package.py`, formato «phootflow-forms» 1). Con la extensión cambiada a `.zip` se abre en cualquier sitio:

| Dentro | Qué es |
|---|---|
| `LEEME.txt` | Qué es cada cosa y cómo recuperar la geometría sin PhootFlow |
| `manifiesto.json` | Formato, versión, tipo, nombre, huellas y avisos |
| `documento.json` | La receta. **Es la que manda** |
| `solido.step` | El sólido exacto en STEP AP242, con la huella de la receta con la que se hizo; si no cuadra, se sabe (`stale`) |
| `miniatura.png` | Para el Visor, Library y Windows |
| `cuerpos/<sha256>.brep`, `piezas/<sha256>.json` | Lo traído de fuera y la receta de cada pieza de un ensamblaje |

Al leer uno de fuera solo entran esos nombres, con su huella cumplida y con límites de número y tamaño; nada se extrae por su ruta.

**Un ensamblaje viaja con todo dentro**, no enlazado a archivos de al lado: así moverlo no puede dejarlo sin piezas. Al abrirlo en otro
ordenador sus piezas aparecen también en FORMS y se pueden cambiar. Al abrir un archivo que ya se tiene: si solo cambió uno de los dos
lados gana ese y lo otro queda en versiones; si cambiaron los dos, entra aparte.

**«Guardar para otros programas…»** (Ctrl+E, `forms/out.py`) saca pieza o ensamblaje y vuelve a leer lo escrito, sólido a sólido:

| Formato | Para qué | Qué se pierde |
|---|---|---|
| STEP AP242 | Otro CAD o el taller: árbol, nombres, copias, colores y material | Los pasos |
| IGES | Lo que no lee STEP | Pasos, material, árbol y acentos |
| STL, 3MF | Imprimir en 3D | Pasos y curvas exactas |
| OBJ, GLB | Dibujo, render, web | Pasos y curvas exactas |
| DXF | El desplegado de una chapa | La pieza doblada |

**Probado con archivos reales** (en local): el poste de 45 × 45 va y vuelve en los seis. La placa de amarres (diez cuerpos traídos de un
IGES de 1,6 MB) va y vuelve en STEP e IGES; su volumen baila un 0,02 % en STEP porque las caras de origen no casan del todo: hasta un
0,2 % se entrega diciéndolo. En triángulos (STL, 3MF, OBJ, GLB) esa placa no sale: una cara no se puede mallar, y se dice. Guardarla con su
STEP tarda 3,9 s; leer su receta, 1 ms.

**Sin probar:** abrirlos en SolidWorks u otro CAD. **Versión gratuita:** el archivo propio se guarda igual, sin el STEP, y se dice.

### 6.22 Biblioteca de perfiles (D-286, 23/12/2026)

`assets/forms/perfiles.json` (datos) + `forms/profiles.py` (sin Qt ni OCCT). 477 medidas en 12 familias: tubo cuadrado, rectangular y
redondo, ángulos iguales y desiguales, pletina, redondo macizo, T, UPN, IPE, HEA y HEB. Solo hay medidas de norma y kg/m; cada fila dice de
qué publicación sale su peso.

**Comprobación.** La sección se dibuja exacta (radios, alas inclinadas de UPN y T) y se compara área × 7850 con el peso publicado:

| Familias | Diferencia máxima | Peso publicado por |
|---|---|---|
| IPE, HEA, HEB, UPN, T, ángulos | 0,5 % | ArcelorMittal; tablas DIN de la TU Dortmund |
| Tubos de 40 mm o más | 1 % | SSAB, HIASA, Eurocode Applied |
| Tubos pequeños de 1,5 a 3 mm | 2,9 % | HIASA (redondea a la baja) |
| Pletina y redondo macizo | sin peso publicado: se calcula | — |

Por encima del 3 % se avisa. Quedaron fuera las medidas que no se pudieron comprobar (ángulos de 200 × 150, IPE 750, tubos de más de 6 mm).
Las normas EN no se han leído: las medidas salen de esas publicaciones, que las citan.

**Los del usuario** (`%APPDATA%/PhootFlow/forms/perfiles/`): dibujados, de un DXF (si no dice sus unidades, se preguntan) o de una tabla CSV
del proveedor con columna «Tipo». Mandan por id. Una sección abierta, que se cruza o con dos contornos se rechaza diciendo por qué.
**Los del taller**: qué perfiles tiene y el largo de su barra, en la ficha del taller (`forms/shops.py`).

### 6.23 Pieza soldada: motor (D-282, 23/12/2026)

`forms/weld.py` (sin Qt ni OCCT: colocar, cortar, lista, barras, cordones) y `forms/occt_weld.py` (los sólidos). Va en `part["weld"]`:
puntos, líneas, trozos con su perfil entero dentro, placas y cordones. `D.plan` lo convierte en pasos delante de `features`, así que
deshacer, historial, exportar, Library y ensamblajes valen sin más. Cada trozo y cada placa es un cuerpo con su nombre («Pata 2»).

- **Puntas**: a escuadra, inglete (por las esquinas de fuera y de dentro: vale entre anchos distintos), a tope, a tope siguiendo, y adaptada a
  la forma del otro. Lo que no se dice se decide solo. Separación en cualquiera.
- **Placas**: cartela plana o plegada (es una pieza de chapa normal, con su desplegado), tapa, pie y placa de costado, con taladros. Tapa y pie
  acortan el trozo: la medida total no cambia.
- **Cordones**: dato con símbolo ISO 2553, no sólido; no pesan. El motor dice por dónde van: los bordes de contacto a los que se llega, sin los de
  dentro del tubo ni los tapados. Donde el canto redondeado de un tubo no llega a tocar no se propone cordón.
- **Después de soldar**: un corte o un taladro quita lo suyo de todos los cuerpos que toca; el pasante atraviesa el trozo donde se pone y no
  el de enfrente. `skim` refrenta toda una cara de fuera.
- **Lista y barras**: iguales aunque estén girados o dados la vuelta; el peso, por el largo medio y los kg/m de la tabla. El reparto elige menos
  barras y, a igualdad, el sobrante más largo.

**Con el bastidor de la lámina**: 11 trozos, 1240 × 640 × 759,5 al final, 27,9 kg de tubo y 29,2 kg en total; dos barras. El reparto de la lámina deja
432 y 2915 mm; el que propone el programa, 24 y 3323 (el mismo material con un sobrante más largo). Los 19 cuerpos salen en 1–2 s y añadirle
taladros, en 0,6 s.

**No calcula** si aguanta la soldadura ni los perfiles.

### 6.24 Pieza soldada: ventana (D-285, 23/12/2026)

El inicio de FORMS ofrece cuatro caminos: una pieza, una chapa, una pieza soldada y un ensamblaje. En una soldada, la barra pasa a
**Líneas · Trozos · Esquinas · Soldar · Después · Lista** y las herramientas a sus grupos.

| Archivo | Qué lleva |
|---|---|
| `forms_weld_view.WeldDesk` | La mesa: pestañas, panel, tabla y lo que hace cada una (`ui.weld`) |
| `forms_weld_canvas.Layer` | El lienzo: dibujar líneas en 3D (por eje, punto, línea o suelo, con la medida escrita), tocar líneas, esquinas, sitios y cordones |
| `forms/weld_pick.py` (sin Qt) | Qué se puede tocar: esquinas, rincones, puntas, sitios de cordón, «iguales», alargar hasta tocar, tabla y CSV |
| `forms_weld_art.py` | Secciones, dibujos de las tarjetas, símbolo de soldadura y barras |
| `forms_weld_library.LibraryDialog` | «Más perfiles…» (D-286): buscar, los del taller con su largo de barra, los propios (dibujo, DXF, CSV) y su fuente |
| `forms_weld_pdf.write` | La lista para el taller en A4: pieza, trozos, chapas, barras, cordones y el aviso de que no se calcula si aguanta |

- Todo cambio pasa por `do`: prueba la receta antes, un paso de Ctrl+Z. Largo de barra y ancho de corte se recuerdan (`forms_prefs`).
- Dónde se tocan los trozos lo dice el motor (`touching`), solo en «Soldar», y vale hasta que cambie la forma. Verde: sin soldar; naranja: soldado.
- Si dos trozos no se tocan, dice cuánto hay entre ellos y ofrece alargar. Si uno no cabe en la barra, partirlo (con su cordón) o cambiarla.
- «Ver el desplegado» de una cartela plegada abre una copia como chapa: la soldada no cambia.

Pruebas: `tests/test_forms_weld_view.py` (con ventana y motor; ajustes en un archivo aparte, nunca los del equipo).

### 6.25 Croquis en 3D de la pieza soldada (D-292)

`forms/weld_sketch.py` (sin Qt ni OCCT): relaciones y cotas en `weld["rules"]`, con el mismo cálculo que el croquis 2D (`forms.solve.run`).
Relaciones: fijo, por un eje, paralela, perpendicular, igual, sobre una línea, en el medio y en un plano; juntar dos puntos es `merge`. Cotas:
largo, distancia y ángulo, con cuentas de parámetros. `add` mueve lo mínimo; si choca, no cambia nada y dice con cuáles (`Clash.rules`). `infer`
pone lo que ya se cumple. `solved` da los puntos y lo que queda sin fijar (`dof`, `free`); `moved`, qué líneas cambian de largo o de dirección.
`weld.xyz` ya las usa: perfiles, esquinas y lista se rehacen solos.

Pestaña «Líneas» (`forms_weld_view.WeldDesk`, `forms_weld_canvas.Layer`). Al dibujar quedan puestos el eje, la medida escrita como cota, el medio o la
línea a los que se ha pegado y el primer punto si está en el origen (`_drawn`). Tab cambia el plano (libre, XY, XZ, YZ) sin soltar la cadena. Lo que aún
se puede mover se ve en azul. Se eligen líneas y puntos (`wl_point`) y el panel ofrece lo que cabe: largo y eje, ángulo, paralelas, perpendiculares,
iguales, en un plano, distancia, juntar, sobre la línea, en su medio y fijar. Sin nada elegido: lo que falta, las cotas con su casilla y las relaciones.
`put_rule` dice con qué choca y pregunta antes de torcer líneas que no se han tocado; cambiar un largo arrastra lo que hay detrás (`WS.stretch`).
Pruebas: `tests/test_forms_weld_sketch.py` y `tests/test_forms_weld_view.py`.

**Tubo doblado** (`forms/weld_bend.py`): `weld["bends"]` = [{id, at: punto, r}], con `r` en el centro del tubo. Donde se juntan dos líneas, el trozo no
se corta: las líneas unidas por curvas llevan **un solo trozo** (`chain`; por dentro `_Bent`, con un `_Member` por tramo recto). Largo de barra por el
centro, sin contar lo que estira la dobladora. Vale para cualquier perfil y en el espacio; a sus tramos rectos llegan otros trozos y sus puntas se cortan
como las demás. Una vuelta cerrada necesita una esquina sin curva; las placas de lado no van en un tubo doblado. El sólido son prismas y giros exactos
(`occt_weld._bent`), con el volumen comprobado. Se pone en «Líneas»: dos líneas, o su punto, y «Radio». Pruebas: `tests/test_forms_weld_bend.py`.

### 6.26 Peso y centro de gravedad (D-295, D-296)

`forms/mass.py` (sin Qt ni OCCT) sobre lo que mide el motor en el sólido acabado: cada cuerpo de `rebuild` trae ahora `center`
(`occt_ops.center`: el cálculo rápido solo si da el mismo volumen que Gauss–Kronrod y no hay superficies libres; si no, el de Gauss–Kronrod). Taladros,
refrentados y cortes quedan descontados. `part` (con `pick` para lo elegido; material por cuerpo o por trozo), `assembly` (una fila por copia, en su
sitio), `beads` (cordones aparte: en ángulo a² × largo; a tope solo el largo), `in_cutlist` e `in_materials` (los pesos para las dos listas). Sin material o
con uno desconocido no hay peso: total parcial y `missing` con los nombres. `part["weight"]` = {kg, center | None} a mano, para lo comprado o importado.
Las densidades salen de la biblioteca de materiales (§6.27). Pruebas: `tests/test_forms_mass.py` (caja, L, dos
materiales, curva libre, arco de tubo, copias giradas, soldada taladrada y refrentada).

**Ventana** (`forms_mass_ui.py`, una para todo): herramienta «Peso y centro» del grupo «Taller» en la pieza, la chapa y la soldada, y de «Comprobar» en
el ensamblaje (`forms.check.mass`, `forms.asm.mass`). Todo o lo elegido, total «Parcial» con lo que falta y su botón (poner material, escribir la densidad o
el peso), centro desde el origen, volumen, superficie, notas y «Copiar». `of_piece` y `of_assembly` reúnen los datos, `fill` los pinta y `PieceAct` /
`AssemblyAct` hacen los cambios. La marca del 3D es `viewer.balance` (`mark`, `paint`): círculo a cuadros con su caída al suelo, ámbar si es provisional.
Lo que pesa pero no dice dónde tiene el centro (`loose`) suma y no cuenta en el centro. Los cordones se dicen aparte y **no** entran en el total. La lista
de corte pasa por `in_cutlist` (`forms_weld_view._weigh`: pesa lo ya taladrado) y la de materiales, por `in_materials`. En un ensamblaje,
`Assembly.dress` y `Assembly.weigh` ponen material o peso sin tocar la pieza de origen. Pruebas: `tests/test_forms_mass_view.py`.

### 6.27 Materiales (D-293, D-296)

**Una sola biblioteca**, la de RENDER (`render3d/materials.py`, `assets/render3d/materiales.json`): cada ficha lleva su aspecto y, si se sabe, densidad y
límite elástico (`FACTS`: valor, fuente y enlace). **Una cifra entra solo con una fuente leída**; si no, vacía y la ventana dice «No lo sabemos» (tableros,
hormigón, telas, cerámica; la dureza, en ninguna). Favoritos y «Los de mi taller» = `listas.json` (`mark`); «Los míos» = `make` a partir de otra, con
`set_density`. `search` (texto y grupo), `densities`, `number` (lo que se escribe: «7.850», «0,7 g/cm3»).

En la receta el material es **su nombre** (`part["material"]`, `part["materials"][cuerpo]` y el de cada trozo o placa), como antes: los archivos ya
guardados abren igual. `part["mats"]` (`forms/materials.py`) guarda aparte lo que hace falta en un equipo que no tenga esa ficha: densidad, fuente y a
cuál se parece; si la biblioteca de aquí la tiene, manda ella. `weld.density` da None a un material que no conoce y `cutlist` dice `partial`: nunca se
supone acero. En un ensamblaje, `own_material` = puesto allí; actualizar la pieza no lo pisa.

Ventana (`forms_materials_ui.py`): `MaterialsDialog` (buscador, grupos, ficha, toda la pieza o lo elegido), `OwnDialog` y `NowCard` (en las propiedades).
Herramienta «Material» y acción `forms.piece.material`; «Ver materiales» (abajo, junto a Imán) enseña los de cada cuerpo con las texturas de RENDER, en la
pieza, la soldada y el ensamblaje. La barra de abajo guarda lo que no le cabe (`fit_bar`). Pruebas: `tests/test_materials.py` y
`tests/test_forms_materials_view.py`.

### 6.28 Colores de trabajo y grupos de operaciones (D-294, D-296)
Aparte del material: no cambian de qué está hecha la pieza, ni el peso, ni la receta del sólido (pintar no recalcula). `forms/colors.py` (sin Qt):
`part["paint"]` = {ops, bodies, faces} y `part["groups"]` = [{id, name, ops, color, hide}]. Manda **cara › operación › grupo › cuerpo › pieza**.
Una cara pintada guarda su referencia, como en un redondeo; el motor dice cuál es ahora (`rebuild` con `paint` → `painted`) y, si ya no está, el color no se
pasa a otra: `lost`, y la ventana lo dice con «Ver dónde estaba». Un grupo son operaciones **seguidas** (`runs`; cada agujero con su croquis, `whole`): así
nunca cambia el orden. Ocultar es solo de la vista; desactivar apaga sus operaciones y avisa antes de las que se apoyan en ellas.
En el 3D es una sola malla (`gestures.Shown.scene(part=)`: cada cara mira a su cuadro de una paleta). Sale en STEP, IGES, GLB y OBJ, cara a cara, y se
comprueba al releerlo (`tints`, la superficie de cada color). Ventana en `forms_colors_ui.py` (herramienta «Color», B; `piece.group`). También se ven en
el ensamblaje y en las miniaturas. `doc.uses` ya no cuenta como apoyo lo que solo rodeaba a una cara (borrar un agujero se llevaba los de después en esa cara).
Pruebas: `tests/test_forms_colors.py` y `tests/test_forms_colors_view.py`.

### 6.29 El material, en RENDER y en SCULPT (D-293)
`forms/look.py` (sin Qt) prepara la escena de una pieza (un objeto por cuerpo) o de un ensamblaje (uno por copia) con sus materiales puestos. **Manda el
material**; donde no hay, los colores de trabajo. Un material que no está en la biblioteca y no dice a cuál se parece va con su color, y se dice.
- **RENDER** (`render3d/link.py`, `forms_send.to_render`): enlazado. Lo cambiado allí se respeta al actualizar y la pieza no cambia. Volver a llevarla
  pone al día la que ya está. La huella no cuenta nombres ni lo oculto; las piezas con material traídas antes de esto avisan una vez, para recibirlo.
- **SCULPT** (`forms_send.to_sculpt`): una copia sin enlace, en una figura nueva; cada cuerpo una parte, del color medio de su material. La malla se reparte
  antes (`even`, ≈60 000–120 000 triángulos, sin mover la superficie ni abrirla): con los triángulos justos de un sólido no se puede esculpir.
Pruebas: `tests/test_forms_look.py` y `tests/test_forms_shell.py`.

### 6.30 Piezas para láser: motor (D-300)

`forms/occt_laser.py` (proceso del motor), `forms/laser.py` (propuestas y listas, sin Qt ni OCCT) y `forms/laser_out.py` (VECTOR y DXF).
La pieza de FORMS no cambia: lo elegido va aparte, en `part["laser"][cuerpo]` (`laser.clean`), y no cuenta como cambio de la pieza.

- **Silueta exacta** en cuatro direcciones (`laser_outline`): líneas, arcos y círculos de verdad, también con cantos redondeados. Con superficies
  libres se da el rectángulo que la contiene y se dice (`exact`).
- **El bruto contiene la pieza**: `laser_blank` levanta el contorno con sus creces y resta el sólido; `out` = mm³ que asoman, no una cuenta de cajas.
  Si asoma, no se puede guardar. OCCT modifica lo que recibe en cada operación: todas van por `_bool`, no destructiva.
- **Propuesta** (`propose`): acabada si es recta de arriba abajo y el taller tiene ese grueso; si no, en bruto, con el grueso más las creces y subiendo
  a la siguiente plancha del taller. Creces de partida 3 mm por canto y 1 mm por cara: las decide el taller. Sin cifras no se descarta nada y se dice.
- **Agujeros**: cortar, dejar más pequeño, marcar o no hacerlo. FORMS no guarda tolerancias: se propone cortarlo tal cual y se deja elegir. El mínimo es el
  del taller (`shops`); si no lo ha escrito, el orientativo de la chapa, dicho como tal.
- **Listas** (`targets`, `one`, `twins`): soldada = placas (los tubos, a la lista de corte); ensamblaje = piezas por sus copias; chapa plegada = su
  desplegado de siempre. Las iguales se juntan.
- **Salidas**: VECTOR, una capa técnica por material y grueso, MARCAS aparte y rótulos en una capa normal; DXF, un archivo por pieza (con cuántas en el
  nombre) o por grueso, más `lista.csv`; nunca pisa. No reparte la chapa para ahorrar.
- Por taller (`Shops.laser`/`set_laser`): planchas y grueso máximo por material, y las creces.

Pruebas con resultado conocido: `tests/test_forms_laser.py`.

### 6.31 Piezas para láser: ventana y enlace con VECTOR (D-300)

`forms_laser_view.LaserDesk` es la misma mesa en la pieza («Taller»), la soldada («Lista») y el ensamblaje («Materiales»), herramienta `laser`.

- **Una pieza**: «Bruto» = el bruto transparente alrededor de la pieza en el 3D, por dónde se corta (tocar otra cara lo cambia), qué cantos llevan creces
  (tocar un canto lo quita), la plancha y los pesos; en rojo si la pieza asoma, y entonces no se puede sacar. «Agujeros» = el contorno al lado y cada agujero
  o rebaje con sus opciones.
- **Varias**: tabla por material y grueso con casilla, y «No van al láser» con su motivo. Una fila enseña su contorno; «Ver y cambiar» la abre de cerca.
- Todo lo que se elige se guarda con la pieza y se deshace, sin rehacer el sólido. Se calcula en el proceso del motor, solo lo que cambia, con Cancelar.
- **Cifras del taller** (`ShopDialog`): planchas, grueso máximo y creces; el agujero más pequeño, el mismo que usa la chapa. «Acero S235» usa lo escrito para
  «Acero» si no tiene lo suyo (`laser.figures`).
- **DXF** (`DxfDialog`): por pieza o por grueso; no está en la versión gratuita. Si la pieza cambia después, se dice de qué día es el DXF viejo.
- **VECTOR enlazado** (`forms/laser_link.py`, `vector_laser.ChangeNote`): el dibujo guarda la receta de cada pieza. Si cambia en FORMS, VECTOR lo dice con lo que
  cambia y espera: «Actualizar» la rehace en su sitio en un paso de Ctrl+Z (si se había retocado aquí, pregunta antes) o «Dejarla así» hasta el próximo cambio.

Límite: lo elegido para un agujero va por su medida; si cambia el diámetro, vuelve a la propuesta.

Pruebas: `tests/test_forms_laser_view.py` y el enlace en `tests/test_forms_laser.py`.

### 6.32 Editar una pieza dentro del ensamblaje (D-301)

`forms/inplace.py` (sin Qt) y `forms_inplace_view.py`. «Editar aquí» (botón, clic derecho, doble clic en la pieza o en la lista) presta la mesa de siempre a
esa pieza, con las demás atenuadas, normales u ocultas en su sitio.

- **Mientras se edita no cambia nada**: se trabaja en `<ensamblaje>/editando/` (`borrador.json` y `cuerpos/`), que se guarda sola. «Cancelar» la quita y todo
  queda igual, byte a byte. Si PhootFlow se cierra a medias, al volver a abrir el ensamblaje se ofrece seguir.
- **«Terminar»** es un paso del ensamblaje. Orden: ensamblaje en memoria, pieza de FORMS (con una versión «Antes de editarla en …»), ensamblaje en disco y
  fuera el borrador; un corte en medio se arregla terminando otra vez. Ctrl+Z devuelve el ensamblaje y entonces se avisa de que la pieza ha cambiado;
  «Deshacer el cambio» devuelve las dos, si nadie ha tocado la pieza después.
- **Está varias veces**: se pregunta al entrar. «Solo esta» crea otra pieza de FORMS y conserva sus uniones.
- **La original ha cambiado en otro sitio** (`Conflict`): no se pisa; como pieza nueva, encima (la otra queda en sus versiones) o seguir editando.
- **Al terminar** se revisan solo las uniones y los choques de esa pieza (`review`; `Assembly.clashes(only=)`), sin contar lo que ya fallaba. Lo que no cuadra
  sale en tarjetas; nada se arregla ni se quita solo.
- Lo que se hace dentro no entra en el historial por acciones hasta «Terminar», que es una acción del ensamblaje.
- La vista no salta al entrar, salvo con una pieza tumbada: esa se enseña en sus propios ejes, como se dibujó.

Pruebas: `tests/test_forms_inplace.py` y `tests/test_forms_inplace_view.py`.

**Apoyarse en las demás.** Al dibujar, el imán también va a los centros, esquinas y aristas rectas de las otras piezas, vistos de frente sobre la cara, y dice de
cuál («Centro · Taco»); se apaga con «Imán a las otras piezas». «Proyectar arista» copia en tu cara una recta, un círculo o un arco que se vea de frente
(`gestures.flat_edge`/`project_edge`): es un croquis de líneas de apoyo con `taken` = la pieza, no forma contorno ni sigue a la otra si se mueve, y se dice.

**Importadas (STEP, IGES).** Lo que haces va encima; el archivo no se toca y «Quitar mis cambios» deja la pieza como vino. Al actualizar con un archivo nuevo, tus
operaciones se vuelven a poner encima; la que no encuentra su cara se para y se dice en «Avisos» (`AssemblyView.got["stopped"]`, `session.hard`), nunca se
le busca otra. Se entra con «Editar aquí» y se ve lo que sí sale (`Session.shown`); con algo parado no se puede terminar. Un archivo de caras sueltas sigue sin
poder entrar en un ensamblaje, y se dice al añadirlo.

## 7. VECTOR → SCULPT → RENDER → GRAPHICS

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
| 3 | «Llevar a SCULPT» | Enlace: `file_ref`, versión SHA-256, mesa y nodos |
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

| Cambio en VECTOR | Qué hace SCULPT |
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
| SCULPT | Imagen o vistas a 3D | Proveedor externo | Aviso de envío y coste (**requiere ampliar D-175**) |
| SCULPT | Proponer partes y grosores del nivel 2 | LLM con visión | Se deshace |
| SCULPT | Retopología y UV | Algoritmo local | Copia nueva |
| SCULPT | Esqueleto automático | Proveedor o NVIDIA | Aviso y coste |
| RENDER | Proponer luz, cámara y materiales | LLM sobre catálogo cerrado | Se deshace |
| RENDER | Render, lote, variaciones | Local | Aprobar si es largo o cuesta |

La IA nunca puede ejecutar scripts, elegir rutas del disco, dar por bueno un archivo de fabricación ni subir precios o
piezas a terceros. Los resultados de IA se etiquetan con su procedencia y **no sustituyen al original**.

---

## 9. Pruebas de concepto propuestas

Hecha la puerta 9.0; las demás, no. Los umbrales son **propuestas de partida**, no resultados. Van fuera de la rama principal, con archivos
sintéticos y sin dejar dependencias en PhootFlow.

### 9.0 Puerta previa común

Antes de nada, en este PC y con permiso para descargar: ¿Windows deja cargar las DLL de `cadquery-ocp-novtk`,
`manifold3d` y `pyluxcore` con Smart App Control activo? **Si OCCT se bloquea, la POC de FORMS se para** hasta tener firma
de código u otra vía.

**Resultado (22/12/2026, este PC, prueba hecha por la sesión coordinadora):**

| Paquete | Carga | Funciona |
|---|---|---|
| `cadquery-ocp-novtk` 8.0.1.1.0 | Sí | Sí: corte exacto, redondeo y STEP. En esta versión la conversión es `TopoDS.Edge`, sin `_s` |
| `manifold3d` 4.0.0 | Sí | Sí |
| `pyluxcore` 2.11.2 | Sí | **No**: cierra el proceso (access violation) al crear `RenderSession` y en `GetOpenCLDeviceList`. RX 6800, controlador 32.0.12033 del 27/11/2024 |

- **La puerta se abre a medias.** Smart App Control consta como **Off** en este PC, así que **no queda probado**
  que las DLL carguen con él activo. Sigue pendiente para quien lo tenga encendido.
- FORMS puede seguir con OCCT y `manifold3d`.
- LuxCore no sirve hoy en este PC. Causa sin averiguar; el controlador es de hace dos años y actualizarlo es la primera
  prueba, con permiso de David. Un motor que puede cerrar el programa va siempre en proceso aparte.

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
| Importar | 5 STEP y 5 IGES reales y públicos con permiso de uso: volumen a ±0,01 % del original si es sólido, medidas a ±0,01 mm; lo que no cierra, dicho y marcado; un archivo dañado no cierra PhootFlow |
| Gestos | Dibujar en una cara, empujar, tirar y escribir la medida: cada gesto queda como operación editable |
| Fluidez | Vista previa a ≥ 60 fps al arrastrar; resultado de OCCT en < 0,5 s en piezas de 30 operaciones |
| Cuatro vistas | Planta, alzado, perfil y 3D con 500.000 triángulos a ≥ 60 fps; misma selección en las cuatro; soltar la ventana no pierde nada |

Se comparan también planegcs con un solver propio pequeño en 15 bocetos, y los ids propios de cara con OCAF. **Si más de
un 5 % de los cambios de cota eligen mal una cara, se replantea el modelado directo.**

### 9.2 SCULPT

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
| Vista | ≥ 60 fps a 1080p con 500.000 triángulos. Medido el 22/12/2026 con `render3d` (RX 6800, 504.000 triángulos, fuera de pantalla): 7 ms por imagen, 12 ms con cuatro vistas ✔ |
| Imagen final | 4K sin ruido visible; tiempo y memoria anotados por motor |
| Coherencia | Mismo encuadre: contornos a ≤ 2 px entre vista y final |
| Color | Carta de grises con ΔE ≤ 2 entre motores |
| Exportar | PNG con transparencia, vídeo de 6 s y GLB válido en el [validador oficial](https://github.com/KhronosGroup/glTF-Validator) |
| Cancelar | Se detiene en < 2 s y no deja procesos |

### 9.4 Ida y vuelta: sólido → malla → sólido

Un soporte con cilindros y redondeos, un anillo y una figura orgánica. Cada uno se pasa a malla a 0,1, 0,05 y 0,01 mm y se
devuelve por tres vías: caras cosidas, planos y cilindros reconocidos, y sección → boceto.

| Criterio | Umbral propuesto |
|---|---|
| Ida | Error medido ≤ la tolerancia pedida; malla cerrada |
| Vuelta, soporte | ≥ 90 % de planos y cilindros reconocidos; radios a ±0,02 mm; sólido válido |
| Vuelta, anillo | Talla a ±0,02 mm por sección → boceto |
| Vuelta, orgánica | Se espera que **falle** como sólido editable: comprobar que se dice con claridad |
| Peso | Tiempo y memoria al coser 1.000, 20.000 y 100.000 caras |
| Cambio de parámetro | Con escultura pequeña, media y grande: qué se conserva y si el aviso es correcto |
| Híbrido | Unir anillo y figura con Manifold: malla cerrada y rehecha al cambiar la talla |

### 9.5 Plano de VECTOR → boceto → sólido que se actualiza

Una placa con cotas, dos agujeros concéntricos con sus arcos y una ranura tangente; se extruye y se redondea.

| Criterio | Umbral propuesto |
|---|---|
| Exactitud | Círculos que llegan como círculos; cotas a ±0,001 mm |
| Solver | 200 restricciones en < 50 ms; señala la que sobra o la que falta |
| Actualizar | 15 cambios de cota, 5 líneas partidas y 5 borradas: 0 errores en silencio |
| Rotura | El último sólido bueno sigue ahí, con el fallo señalado y reparable |
| DXF | Ida y vuelta conserva círculos, capas y medidas |
| VECTOR | Los dibujos de siempre, idénticos al píxel |

---

## 10. Riesgos y limitaciones

### 10.1 Técnicos y de producto

| Riesgo | Prob. | Impacto | Qué hacer |
|---|---|---|---|
| Smart App Control bloquea los motores | Alta | Alto | Sin comprobar con él activo (9.0); firma de código (3D-10) |
| LuxCore cierra el proceso en AMD | Comprobado | Medio | Controlador nuevo; si no, Blender/Cycles (9.0) |
| Alcance de SCULPT sin límite | Alta | Muy alto | v1 cerrada a niveles 1–2 e ida y vuelta con Blender |
| Retrasa los módulos actuales | Alta | Alto | Empezar después de cerrarlos (3D-2) |
| Redondeos y naming topológico, agravados por el modelado directo | Alta | Alto | Ids desde OCCT, papel de la cara y fallo visible (§6.11) |
| Esperar que cualquier malla se vuelva sólido | Alta | Medio | Híbrido por defecto y error medido a la vista (§6.9) |
| El nombre SCULPT hace esperar escultura | Alta | Medio | Pinceles básicos en la v1 (3D-11) |
| Inferencias a medias: no se siente como SketchUp | Media | Alto | Probarlas pronto, con David, en la POC |
| Cuatro vistas y ventanas sueltas | Media | Medio | Un solo contexto y prueba con `shell_detach` |
| VECTOR se complica para quien ilustra | Media | Alto | Precisión solo en capas técnicas |
| Restricciones contradictorias | Alta | Bajo | Decir cuál sobra; nunca borrarla sola |
| IA con resultados pobres | Media | Medio | Que nada dependa de ella |
| Proveedor que cambia precio o condiciones | Media | Medio | Contrato `Provider3D`, resultados siempre locales |
| Diferencias entre Python 3.11 y 3.12 | Media | Medio | Unificar versión (3D-6) |
| Cambio de Blender rompe el puente | Media | Bajo | Versiones admitidas y comprobación al arrancar |
| Fallos nativos en C++ | Media | Medio | Proceso aparte |

### 10.2 Lo que no se ha podido comprobar

- La carga de estas DLL con Smart App Control activo, ni sus firmas.
- Por qué falla `pyluxcore` en esta AMD; tiempos reales de Cycles en la RX 6800.
- Licencias de ArmorPaint, LibreCAD y QCAD; las notas de libigl.
- Los FAQ de blender.org, los términos completos de Meshy y las páginas de marca de Autodesk: rechazan el acceso
  automático.
- Precios de Tripo y Meshy con fuente oficial.

### 10.3 Marcas ⚖

Tarea antes de publicar, **sin comprobar todavía**: «SCULPT» y «PhootFlow 3D Design» en EUIPO, OEPM y USPTO, clases 9 y 42.
Una búsqueda rápida, que no sustituye a esa comprobación, dio dos pistas a mirar: un registro
[SCULPTO](https://trademark.justia.com/792/80/sculpto-79280397.html) de impresión y software 3D, y una solicitud
británica «Sculpt 3D» para formación y diseño. Un antiguo SCULPT de EE. UU. en software figura cancelado. «Sculpt» es
además una palabra común del sector: menos riesgo que el nombre original, pero también menos protección.

El nombre original chocaba con Autodesk Maya, programa del mismo tipo. «SketchUp» y «Rhino» solo deben aparecer como
referencia interna, nunca en la publicidad ni en la interfaz.

---

## 11. Roadmap

Sin fechas. Cada fase acaba en algo comprobable.

| Fase | Contenido | Depende de | En paralelo |
|---|---|---|---|
| **0. Auditoría** | PhootFlow, investigación, licencias y propuesta (este documento) | — | — |
| **1. Decisiones** | Motores, nombre, alcance; revisión jurídica ⚖ | 0 | Sí, con los módulos actuales |
| **2. Base** ✔ 22/12/2026 | Guardar y terminar `render3d/`; un solo GLB; UV, materiales y PBR; motor del visor de una y cuatro vistas | Cerrar los módulos actuales | — |
| **3. 3D CORE** | Escena, materiales, **visor común de una o cuatro vistas**, procesos en la cola, tipos de LIBRARY | 2 | `sketch2d` puede ir a la vez |
| **4a. POC RENDER** | §9.3 | 2 | Con 4b y 4c |
| **4b. POC FORMS** | §9.0, §9.1 con gestos y cuatro vistas, y §9.5 | 1; las cuatro vistas, 2 | Con 4a y 4c |
| **4c. POC SCULPT** | §9.2, niveles 1 y 2 | 2 | Con 4a y 4b |
| **4d. POC ida y vuelta** | §9.4 | 4b | Con 4c |
| **5. Elegir** | Seguir, cambiar o parar cada módulo con los resultados | 4 | — |
| **6. RENDER v1** | Escenas, importar GLB y OBJ, HDRI, tomas, cola, giro (§6.14). La calidad Final, aparte | 3 | Con 7 |
| **7. FORMS v1** | Modelado directo con árbol, `sketch2d`, extrusión, revolución, booleanas, redondeo, STEP/3MF; **importar STEP, IGES y mallas** (§6.13) | 3, 4b | Con 6 |
| **7 bis. Ensamblajes** (D-240) | Varias piezas, copias, uniones, choques, lista de piezas y STEP con estructura (§6.16). El formato ya los admite desde la v1. **Antes de Mobiliario** | 7 | Con 8 y 9 |
| **7 ter. Reconocer operaciones** (D-241) | Agujeros y extrusiones primero; después redondeos y el resto, según exista cada operación (§6.17) | 7 bis | Con 9 |
| **7 quáter. Conexión con el CAD instalado** (D-242) | Solo estudiado (§6.18). No empieza sin permiso escrito del fabricante y un programa con licencia para probar | 7 ter, permiso ⚖ | — |
| **8. VECTOR** | Capa técnica con `sketch2d`, cotas, leer DXF, enlace vivo | 7 | Con 9 |
| **9. SCULPT v1** | Niveles 1 y 2, pinceles básicos, UV, retopología, Blender; **importar STL, OBJ, 3MF, GLB y PLY** (§6.13) | 3, 4c | Con 8 |
| **9 bis. FORMS ⇄ SCULPT** | Enlace, híbrido, coser y sección → boceto | 7, 9, 4d | — |
| **10. LIBRARY** | Adaptadores, dónde se usa, avisos de cambio; se va añadiendo desde 6 | 6, 7, 9 | — |
| **11. JEWELRY** | Primer espacio del paquete (anexo A) | 6, 7 | Con 9 |
| **12. IA** | Acciones `ai=True`, después proveedor 3D | AI SYSTEM, 9, 3D-8 | — |
| **13. Desarrollo progresivo** | Barrido, transición entre perfiles, movimiento de bisagras y cajones, reconocer formas en mallas, esqueletos, animación, USD | Uso real | — |

### 11.1 Fase 3 y RENDER v1, por commits

Cada uno con sus pruebas. Sin dependencias nuevas ni descargas hasta el 14.

| N.º | Commit | Qué se comprueba |
|---|---|---|
| **3D CORE** | | |
| 1 | `.pfscene`: guardar, autoguardado, versiones, recuperar un dañado, historial | Abrir y guardar da el mismo SHA-256 |
| 2 | Importar GLB y OBJ (con `.mtl`): unidades y ejes, enlazado o copiado, aviso si cambia | Archivos dañados y medidas |
| 3 | Biblioteca de materiales, con escala, giro y posición de la textura | Medida real de la textura en mm |
| 4 | Luces como en la lámina: potencia en EV, color en K, suavidad; recetas de FASHION; fondo infinito | Color y nivel medidos |
| 5 | Entorno con fotos 360° `.hdr` del usuario | Luz y reflejos del lado correcto |
| 6 | Asa de mover, girar y escalar, imán, medir, aislar, cubo de orientación, rayos X | Con medida tecleada, exacto |
| 7 | LIBRARY: escenas y modelos, dónde se usan | Catálogo de prueba |
| **RENDER v1** | | |
| 8 | Traer prendas de FASHION y vehículos de SIGNAGE por enlace | Avisa y actualiza |
| 9 | Cámaras: focal, diafragma, proporción, tercios; tomas guardadas | Encuadre igual en vista e imagen |
| 10 | Imagen por muestras: Borrador y Normal, sombra suave, enfoque, fondo transparente | 3000 × 3750; tiempo y memoria |
| 11 | Cola: varias tomas, progreso, cancelar y seguir tras un cierre | Cancela en < 2 s |
| 12 | Giro 360° y recorrido entre cámaras, en vídeo | Primer y último fotograma casan |
| 13 | Ventana «RENDER A · Estudio», acciones en el registro y ayuda; **después** entra en el carril | Ningún botón sin función |
| **Aparte** | | |
| 14 | Calidad Final: comparar con el Blender del usuario (D-186) | Elige David con las imágenes |
| 15 | Trabajador de OCCT: ejecutor de procesos y STEP/IGES, para FORMS y RENDER | Matarlo no cierra PhootFlow |

El camino corto a algo útil es **2 → 3 → 6**: mejora a la vez FASHION, SIGNAGE y PRODUCT sin depender de OCCT ni de IA.

---

## 12. Decisiones recomendadas

| # | Recomendación | Evidencia | Ventajas | Inconvenientes | Riesgos | Alternativas | Confianza |
|---|---|---|---|---|---|---|---|
| R1 | OCCT como motor de FORMS | Activo, V8, lo usa FreeCAD [C] | Exacto, STEP, maduro | Complejo; 48 MB | SAC, redondeos | Manifold, FreeCAD | Alta |
| R2 | OCCT en proceso aparte y descargable | Fallos nativos y un .exe de un archivo [C] | Aísla y facilita la LGPL | Más piezas | Arranque lento | Dentro del programa | Alta |
| R3 | Árbol paramétrico propio en JSON | `history/` ya guarda JSON con deltas [C] | Integrado y versionable | Hay que resolver referencias | Naming | Documento de FreeCAD | Media-alta |
| R4 | planegcs como solver, tras compararlo | Es el de FreeCAD; wheel solo desde 3.12 [C] | Años de uso | LGPL, versión de Python | Mantenimiento del paquete | Solver propio, py-slvs (GPL, no) | Media |
| R5 | SCULPT v1 acotado a niveles 1–2 y pinceles básicos | Tenemos capas, ids y simetría [C] | Diferencial, sin GPU | Escultura sencilla | Expectativas | Solo IA, solo Blender | Media-alta |
| R6 | Blender solo como programa externo | GPL; línea de órdenes documentada [D] | Potencia sin desarrollarla | El usuario lo instala | Versiones ⚖ | LuxCore | Alta en no incrustarlo |
| R7 | `render3d/` como vista única | FASHION ya usa partes [C] | Sin dependencias, un motor | Sin HDRI todavía | Base en git desde el 22/12/2026 | Three.js en QtWebEngine | Alta |
| R8 | Three.js solo si hay portal 3D | No hay web 3D [C] | Evita trabajo ahora | Otro sombreado que igualar | Diferencias de aspecto | Babylon, model-viewer | Alta |
| R9 | IA 3D detrás de `Provider3D`, externa y opcional | AMD sin soporte; Tripo no entrena con clientes de pago [D] | Sin infraestructura | Coste para el usuario | Condiciones ⚖ | NVIDIA, TripoSR | Media |
| R10 | GLB entre módulos; STEP y 3MF hacia fuera | Lector y escritor ya hechos [C] | Abierto | STEP pierde el árbol | Unidades | USD | Alta |
| R11 | El lienzo de VECTOR es el del boceto; sin segundo editor 2D | La vista ya se presta a TATTOO y ENGRAVING [C] | Menos código | VECTOR crece | Complicarlo a quien dibuja | Boceto nuevo en FORMS | Alta |
| R12 | Sin servidor ni FastAPI | D-01, D-49 [C] | Coste y riesgo menores | Limitado al PC | Equipos modestos | Servidor del cliente | Alta |
| R13 | Objeto híbrido antes que convertir malla a sólido | Hasta FreeCAD y Rhino lo limitan o aproximan [D] | Cada parte sigue editable | El resultado unido es malla | Que se espere STEP de todo | Coser, NURBS | Alta |
| R14 | Motor de boceto común `sketch2d` | VECTOR guarda Bézier y px [C] | Sin duplicar; exacto | Separarlo bien | Alargar VECTOR | Dentro de VECTOR o de FORMS | Media-alta |
| R15 | Modelado directo que escribe operaciones | OCCT informa de caras modificadas y generadas [D] | Fácil y potente | Mucha interfaz | Naming | Solo árbol, como FreeCAD | Media |
| R16 | Un widget con cuatro zonas como visor común | `render3d` ya separa cámara y pintor [C] | Una sola subida de datos | Repartir el ratón | Ventanas sueltas | Cuatro widgets | Media-alta |

### Respuestas directas

**FORMS**

1. *¿OCCT como motor?* Sí, si pasa la puerta 9.0.
2. *¿Qué de FreeCAD?* Referencia: documento, referencias topológicas y casos de prueba. Reutilizable sin la aplicación:
   planegcs.
3. *¿Qué desarrollamos?* Árbol, selección semántica, interfaz, enlaces y comprobaciones de fabricación.
4. *¿Cliente y servidor?* Programa ↔ proceso local con JSON. Sin FastAPI.
5. *¿Cómo se guarda?* La receta en `.pfform`; BREP y GLB como caché.
6. *¿Precisión y formatos?* Doble precisión y mm; STEP, IGES, STL, 3MF, OBJ y GLB. Un STEP no trae historial.

**SCULPT**

1. *¿Motor de mallas propio?* El documento y la edición, sí; booleanas, UV y retopología, con bibliotecas.
2. *¿Componentes de Blender?* Ninguno dentro. Blender entero, como programa del usuario.
3. *¿Alternativas?* Manifold, xatlas, Instant Meshes, AutoRemesher, SculptGL y Dust3D.
4. *¿Arquitectura?* Partes + receta + modificaciones; NumPy y visor común.
5. *¿Conectar VECTOR?* Por ids de capa y nodo, con versión. Con FORMS, por objeto híbrido (§6.9).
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

## 13. Decisiones de David

**Respondidas por David el 22/12/2026** y registradas como D-180…D-199 en `docs/PHOOTFLOW_ARCHITECTURE_DECISIONS.md`
(3D-n = D-(179 + n)). Lo aprobado manda sobre cualquier recomendación distinta de este documento:

| # | Lo decidido |
|---|---|
| **3D-1** | el módulo de mallas se llama **SCULPT** (antes MAYA, marca de Autodesk): «sculpt me gusta, lo damos por bueno» |
| **3D-2** | A («Al cerrar los módulos»): el 3D se programa cuando se cierren los módulos actuales; antes solo maquetas y decisiones |
| **3D-3** | A («RENDER primero»): orden RENDER → FORMS → SCULPT; JEWELRY después de FORMS, sin esperar a SCULPT |
| **3D-4** | «Sí, módulo propio»: tres entornos nuevos (10 módulos); RENDER tiene botón y proyectos propios y además se abre desde los demás con «Enviar a RENDER» |
| **3D-5** | A («Sí, Open CASCADE»): OCCT como motor de FORMS, en proceso aparte y descargable |
| **3D-6** | A («Sí, pasar a la 3.12»): Python 3.12 en desarrollo e instalación, al empezar el 3D, avisando a quien use 3.11 |
| **3D-7** | C («Sí, probar los dos»): alta calidad = comparar el Blender del usuario y LuxCore con la misma escena; elige David con las imágenes delante |
| **3D-8** | C («Sí, después»): la IA de 2D a 3D se decide después de SCULPT v1; se deja preparado |
| **3D-9** | **Aplazada** con 3D-8: con qué se probaría esa IA |
| **3D-10** | B («Sí, firmar antes de vender»): probar los motores sin firma de código; firmar antes de vender, o antes si Windows los bloquea |
| **3D-11** | B («Sí, con pinceles»): SCULPT v1 = volumen por capas + pinceles inflar, suavizar, arrastrar y pellizcar; esqueleto y animación, después |
| **3D-12** | B: modo técnico de VECTOR (croquis, cotas, restricciones, DXF) y también **DWG** con el conversor de la ODA instalado por el usuario; antes de programarlo se comprueban sus condiciones y, si no lo permiten, solo DXF |
| **3D-13** | A («Sí, sexta familia»): familia «PhootFlow 3D Design» (nombre provisional) = VECTOR + FORMS + SCULPT + RENDER. Modifica D-135 y D-136 |
| **3D-14** | A («Sí, gratis y completos»): los módulos 3D siguen la regla D-139; se cobran los espacios |
| **3D-15** | A («Sí, como añadido»): JEWELRY es añadido de 3D Design e incluido en COMPLETE |
| **3D-16** | A («Sí, antes de repartir»): consulta legal antes de distribuir el 3D a nadie, también gratis: LGPL de OCCT, Blender externo, conversor de DWG y marcas SCULPT (ojo SCULPTO), 3D Design y VALLY |
| **3D-17** | B («Reconocer formas también»): objeto híbrido, coser con límite, sección → croquis y reconocer planos y cilindros, que se enseñan para aceptarlos o corregirlos |
| **3D-18** | A («Sí, la misma»): un solo motor de croquis exacto para VECTOR y FORMS |
| **3D-19** | A («Sí, piezas cerradas»): FORMS trabaja con cuerpos cerrados; lo que no se cierra queda como croquis |
| **3D-20** | A: si cambia el dibujo de VECTOR, avisar, enseñar el cambio y actualizar con un botón; automático como opción por pieza, y si algo se rompe siempre avisa antes |

Las opciones que se le presentaron:

| # | Decisión | Opciones | Recomendada |
|---|---|---|---|
| **3D-2** | Cuándo empezar | A) Al cerrar los módulos actuales · B) Solo la puerta 9.0 y la POC FORMS antes · C) Ya | **A** |
| **3D-3** | Qué va primero | A) RENDER, luego FORMS y SCULPT · B) FORMS primero (joyería antes) · C) SCULPT primero | **A** |
| **3D-4** | Forma dentro de PhootFlow | A) Tres entornos nuevos · B) FORMS y SCULPT entornos, RENDER una pantalla común a todos · C) Un solo entorno 3D con tres modos | **B** para usarlo; se puede vender igual como tres |
| **3D-5** | Motor de FORMS | A) OCCT en proceso aparte · B) Solo mallas | **A** |
| **3D-6** | Versión de Python | A) Subir desarrollo e instalación a 3.12, como el .exe · B) Seguir admitiendo 3.11 | **A**, avisando a quien use 3.11 |
| **3D-7** | Alta calidad | A) Blender del usuario · B) LuxCore incluido · C) Decidir tras la POC, empezando por A | **C** |
| **3D-8** | IA de 2D a 3D | A) Ampliar D-175 a SCULPT, con clave del usuario y aviso · B) No, solo niveles 1 y 2 · C) Decidir tras la v1 | **C** |
| **3D-9** | Si hay IA, con qué se prueba | A) Tripo de pago · B) GPU NVIDIA alquilada · C) Comprar una NVIDIA | **A** ⚖ |
| **3D-10** | Smart App Control | A) Firmar el código antes de distribuir motores · B) Probar sin firma y decidir | **B** ahora, **A** antes de vender |
| **3D-11** | Alcance de SCULPT v1 | A) Volumen por capas, UV y Blender · B) Eso y pinceles básicos (inflar, suavizar, arrastrar, pellizcar) · C) Eso, esqueleto y animación | **B**: con ese nombre se espera poder esculpir |
| **3D-12** | VECTOR técnico | A) Boceto, cotas y leer DXF · B) También DWG con el conversor de la ODA instalado por el usuario · C) DWG con SDK de pago · D) No tocar VECTOR | **A**; B después, si se aclaran sus condiciones |
| **3D-13** | Familia comercial | A) Sexta familia «3D Design» · B) Ampliar PF-DES · C) Solo dentro de COMPLETE | **A**, cambia D-135 y D-136 |
| **3D-14** | Gratis y de pago | A) Entornos completos gratis; los espacios, de pago · B) Limitar funciones o exportación en la gratuita | **A**, es lo ya aprobado en D-139 |
| **3D-15** | JEWELRY | A) Añadido de 3D Design e incluido en COMPLETE · B) También añadido de PF-DES · C) Incluido en 3D Design | **A** |
| **3D-16** | Revisión jurídica | A) Antes de distribuir: LGPL, Blender, pesos, marcas · B) Después | **A** |
| **3D-17** | De malla a sólido en la v1 | A) Híbrido, coser con límite y sección → boceto · B) Añadir reconocer planos y cilindros · C) Nada | **A** |
| **3D-18** | Dónde vive el boceto | A) Motor común para VECTOR y FORMS · B) Dentro de VECTOR · C) Propio de FORMS | **A** |
| **3D-19** | Geometría en FORMS | A) Cuerpos cerrados; las caras sueltas son bocetos · B) Caras y líneas sueltas, como SketchUp | **A**: permite medir, pesar y fabricar |
| **3D-20** | Al cambiar el dibujo de VECTOR | A) Avisar, enseñar el cambio y actualizar al pulsar · B) Automático si nada se rompe | **A**, con B como opción |

---

## Anexo A. PHOOTFLOW 3D DESIGN: producto y workspaces

Propuesta comercial a partir de la idea de David. **Sin precios** (los decide él, D-84) y sin tocar el catálogo. El nombre
es provisional y hay que comprobarlo en marcas.

### A.1 Qué es

Una familia más, junto a Photography, Design, Fashion y Creative, con **VECTOR + FORMS + SCULPT + RENDER**.

| Producto | Hoy | Con 3D Design |
|---|---|---|
| PF-DES | Graphics, Vector, vectorizar | Igual |
| PF-FSH | Fashion, Graphics, Vector, preflight | Igual; usa el motor de render común sin abrir RENDER |
| **3D Design** (código propuesto PF-3DD) | — | Vector, vectorizar, Forms, Sculpt, Render, preflight |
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
| VECTOR, FORMS, SCULPT, RENDER locales | Completos | Completos |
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

Ya está en el catálogo como planificado, sobre Graphics, Vector y Studio [C]. Pasaría a exigir **FORMS, SCULPT y RENDER**
(D-201): FORMS para aros, engastes y medidas; SCULPT para relieves, figuras y piezas orgánicas. Puede salir por partes: lo
de FORMS primero y lo de SCULPT cuando esté. Confirmado por David como primer espacio de este paquete.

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
| Grosores mínimos | FORMS | Mínimo por metal y proceso, **que escribe el taller**; se pinta dónde no llega |

**Motores compartidos.** Con PRODUCT: escenas, recorte, sombras y ficha de producto. Con ENGRAVING: grabado, piezas
cilíndricas desarrolladas, materiales y trabajos. Con FASHION: visor y materiales. JEWELRY solo aporta tallas, piedras,
engastes, metales y plantillas.

**Límites.** No sustituye al criterio del joyero ni certifica peso, quilates o resistencia. Sin simulación de fundición ni
gemología en la v1. Un pavé de cientos de piedras exige copias ligeras: medirlo antes de prometerlo.

Dos avisos: las **piedras realistas** (refracción, dispersión) exigen render de alta calidad, la vista solo las aproximará;
y peso, contracción y grosores son orientativos hasta que el taller los confirme.

Referencia del sector: 3Design, MatrixGold y TiaraCAD cubren piedras, engastes, pavé y peso. El complemento
[JewelCraft](https://github.com/mrachinskiy/jewelcraft) para Blender es GPL-3.0: **solo se estudia**.

### A.5 Los otros espacios del paquete

Definidos por David el 22/12/2026 (D-202 a D-204 y D-206). Aún no están en el catálogo ni tienen alta comercial. Guardar una pieza
suelta en STL o 3MF sigue gratis en FORMS y SCULPT (D-193).

| Espacio | Se apoya en | Qué hace | Límites |
|---|---|---|---|
| **Impresión 3D** (D-202) | FORMS, SCULPT | Impresora de resina o filamento con medidas editables; revisar (malla cerrada, paredes, voladizos, si cabe); orientar, vaciar con drenajes, partir, compensar la contracción; varias piezas o copias en la cuba o bandeja; material y coste orientativos | Propuesta: el laminado y los soportes los hace el programa del fabricante instalado por el usuario, que recibe el 3MF o STL. Laminado propio, segunda fase por decidir |
| **Mobiliario** (D-203) | FORMS y RENDER; SCULPT opcional | Mueble por piezas reales y paramétrico, veta y texturas, variantes, planos en VECTOR, ficha en FLOW. Propuesta añadida: lista de piezas y herrajes, plano de corte de tableros y DXF | No calcula resistencia |
| **Arquitectura e interiorismo** (D-204) | VECTOR, FORMS, RENDER | Un solo espacio con dos comienzos, «Edificio o vivienda» e «Interior o reforma», sobre el mismo proyecto. Planta con muros, puertas, ventanas y bloques; cada bloque tiene su mueble en 3D; biblioteca con licencia comercial; imágenes; dossier en FLOW | No calcula estructuras ni comprueba normativa. En REAL ESTATE, las imágenes 3D van siempre marcadas como recreación |
| **Personajes y animación** (D-206) | Fase 1: VECTOR. Fase 2: SCULPT y RENDER | **Primero en 2D:** separar un dibujo en partes, articulaciones, posar, línea de tiempo y salida en vídeo o con fondo transparente; no espera a SCULPT. **Después en 3D:** cuerpo base o modelo importado, esqueleto marcando puntos, poses, gestos, animación y GLB | Personajes sencillos, sin competir con Maya. Copiar el movimiento de un vídeo es una idea por probar, en local. La IA que pone el esqueleto pide NVIDIA (§3.7). SCULPT v1 sigue sin esqueletos (D-190) |

**Motores comunes.** Colocar piezas en una cuba y en un tablero son problemas parecidos al de las planchas de DTF
(`dtf/sheet.py`), que hoy solo trabaja con cajas en 2D. Planta, bloques y biblioteca de muebles son uno solo: lo diseñado en
Mobiliario se coloca en Arquitectura e interiorismo. JEWELRY usa Impresión 3D para cera y resina.

**Cuerpo humano, un solo motor (D-207).** Personajes y animación, TATTOO y FASHION comparten el mismo cuerpo 3D: complexión
con reguladores (más grueso, más delgado, más o menos musculado, proporciones), tono de piel, esqueleto y poses. TATTOO
proyecta el diseño sobre la piel y lo ve en los pliegues de las articulaciones; su diseño ya está en
`docs/tattoo_studio_arquitectura.md` §13 y §14. Se apoya en `render3d` (escena, GLB, PBR, visor) y **no espera a SCULPT**: lo
que §13 y §14 llaman `gl_viewer.py` y `tattoo/gltf.py` es ahora `render3d`, y no se escribe otra vez. Falta en `render3d`
lo propio de un cuerpo: formas por reguladores, esqueleto con pesos y corrección de pliegues.

- **Dos cuerpos de partida, masculino y femenino** (D-208), cada uno con sus proporciones, sus reguladores y sus límites.
- **FASHION: probar la prenda en ese cuerpo y verla en movimiento** (D-209). Hoy `fashion_sim` la deja caer sobre un cuerpo
  simplificado (secciones elípticas, `BodyShape`) y quieto. Por pasos: 1) caída sobre el cuerpo nuevo, con su complexión y su
  talla, y dónde aprieta o sobra; 2) posturas: brazos arriba, sentado, brazos cruzados; 3) movimientos cortos: andar, girar,
  levantar los brazos, con la tela simulada fotograma a fotograma y guardada en caché; se reproduce y se exporta a vídeo. Falta
  el choque de la tela con una malla real y medir tiempos: la caída quieta tarda 5–9 s la primera vez, así que no se promete
  en tiempo real. Es orientativo: no sustituye a una prueba de talla.
  **Y de ahí a RENDER** (pedido por David el 22/12/2026): la prenda puesta, con su cuerpo, postura, estampado y color, pasa
  como un modelo enlazado para elegir escena, luz y cámara; lotes por color y talla. RENDER v1 ya prevé traer prendas sin
  cuerpo. Figura a elegir: persona, maniquí liso o «invisible» (solo la prenda). La piel creíble depende del motor de alta
  calidad (D-186) y del material de piel de TATTOO.
- **Base: MakeHuman** (D-208). Leído el 22/12/2026 en su
  [licencia](https://github.com/makehumancommunity/makehuman/blob/master/LICENSE.md): malla base, formas (*targets*) y
  texturas en CC0 1.0, y su FAQ admite programas cerrados. **Sin comprobar:** el esqueleto y los pesos no se nombran (si no
  queda claro, se hacen propios) y cada paquete de piel, pelo o ropa puede llevar otra licencia. Su código e iconos son AGPL:
  no se copian. Al incorporarlo se anota la versión exacta, la huella y la licencia de cada archivo, y entra en la revisión
  legal de D-195.

**Al registrarlos:** `interior-design`, planificado en el catálogo, pasa a ser Arquitectura e interiorismo; no se crean dos.

**Otras ideas, sin decidir:** packaging, letras corpóreas y rótulos (con SIGNAGE), calzado y accesorios
(FOOTWEAR y ACCESSORY, planificados).

---

## Respuesta final

**¿Qué reutilizar?** Lo nuestro: `render3d/`, el visor y el GLB de FASHION, VECTOR como boceto, `history/`, `storage/`,
LIBRARY, `actions/`, `approval.py` y `ai_core/jobs`. De fuera, como código o ideas: SculptGL y Dust3D (MIT) y la forma en
que FreeCAD organiza su documento.

**¿Qué integrar como motor?** OCCT en un proceso aparte; planegcs si gana la comparación; Manifold, xatlas, Instant Meshes
o AutoRemesher, y ezdxf. Para alta calidad, Blender/Cycles instalado por el usuario o LuxCore, según la POC.

**¿Qué desarrollar nosotros?** El modelado directo sobre un árbol paramétrico, el boceto 2D común, el visor de cuatro vistas, la relación 2D↔3D, el volumen por capas, las escenas y materiales, la
interfaz, el control de los procesos y los espacios de trabajo. Ahí está el valor de PhootFlow.

**¿Qué descartar?** Blender o `bpy` dentro del programa, FreeCAD incrustado, SolveSpace, PyMeshLab, LibreDWG, Hunyuan3D,
TRELLIS.2, Gaussian Splatting como vía a malla, Babylon.js y Three.js a la vez, FastAPI/Redis/MinIO, FBX, un motor CAD
propio, la conversión automática de cualquier malla a sólido y competir con Autodesk Maya en animación.
