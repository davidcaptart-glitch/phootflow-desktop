# ENGRAVING STUDIO — auditoría, arquitectura y fases

Specialized Workspace de grabado y marcaje láser. No es un entorno ni un producto nuevo: se apoya en VECTOR (y
GRAPHICS opcional), en la gestión de recursos (`flow_assets`), en AI Core (vectorizar), en los exportadores comunes
(`vector_svg`, `export_formats`), en `production.py`, en el historial (`flow_history`) y en el almacén común de
proyectos (`workspaces/project_store.py`). Nada de editores, pintores ni exportadores duplicados.

Máquina de referencia elegida por David: **láser de diodo con GRBL**. No se promete compatibilidad con todas las
máquinas, y en las primeras fases **no se envía nada a la máquina**: se exportan archivos.

## 1. Fase 0: qué había y qué faltaba

| Necesidad | Lo que ya existe | Lo que falta |
|---|---|---|
| Diseño vectorial | VECTOR completo (formas, pluma, texto, Buscatrazos, degradados, pincel, guías, imán, simetría) | Nada: se presta la misma VectorView (como Tattoo) |
| Tamaño real | Documento Vector a 96 u/pulgada; `stroke_unit` mm | SVG con medidas físicas (hecho en la fase 1: `units="mm"`) |
| Pieza / plantilla | Mesas de trabajo de Vector | Plantillas de pieza en mm, cilindros desarrollados, capa guía que no se graba (fase 1) |
| Foto → grabado | `fx_engine._halftone`, umbral y vectorizado de AI Core | Tramado no destructivo a la resolución de la máquina (hecho en la fase 2: `dither.py`) |
| Vectorizar | AI Core «Clásico» (`LINE_ART` y demás perfiles) | Perfil de línea central para marcaje de un solo trazo |
| Materiales | — | Biblioteca de materiales **sin valores inventados**: los pone el usuario tras su prueba |
| Operaciones | Capas por color en `export_formats` (DXF) | Motor de operaciones (corte, relleno, línea, imagen; orden, pasadas) |
| Máquina | — | Perfil GRBL: área, `$30` (S máx.), `$32=1`, M4 dinámico, F en mm/min, sobrebarrido |
| Simulación | Pintor de Vector | Vista aproximada de tiempo y quemado, separada de lo físico |
| 3D | Visor de Fashion (específico de prendas) | Vista sencilla de cilindro/placa con la textura; no es fuente de producción |
| Lotes / anidado | Planchas de DTF (por hacer) | Motor común de anidado con DTF |
| Preflight | `production.preflight` (ligado a Flow) | Reglas de grabado: fuera de la zona, trazos abiertos en corte, ppp bajos, texto sin contornos… |
| Exportar | SVG, DXF, PDF, PNG (con ppp), TIFF | G-code GRBL (fase de máquina) |
| Proyecto | `ProjectStore` (versiones, recuperación, papelera) | `.pfengrave` (fase 1) |

## 2. Decisiones

- Código de catálogo **WS-ENGRAVING** (el de `workspaces/catalog.py` y la hoja de ruta), derecho
  `workspace.engraving.access`, exige VECTOR. Alta en `derechos.py` y en `003_catalogo.sql` (la función de
  `derechos.ts` lee el catálogo de la base de datos), **no vendible**.
- **Pendiente de David**: PF-DES y PF-FSH como compatibles opcionales, inclusión en PF-ALL (¿versión 1 o una
  versión 2 del catálogo?) y si el preflight de grabado exige `production.preflight`. Hasta entonces, con un token
  v2 no se puede entrar; con el token v1 (acceso completo), sí.
- El diseño es un `.pfvector` normal, referenciado (no incrustado) en el trabajo. La pieza va en una capa guía
  bloqueada (`pf_role = engrave_guide`) que se quita siempre al exportar.
- La pieza manda sobre la mesa de trabajo: cambiar las medidas ajusta la mesa y la guía sin mover el dibujo.
- Un cilindro se trabaja desarrollado (π·d × alto); el margen no recorta el perímetro.
- Imágenes: se copian a `recursos/` del trabajo; el original nunca se toca. Con ppp fiables (50–5000, no 72) se
  colocan a su tamaño; si no, se encajan en la zona de grabado.
- Materiales y potencias: nunca valores de fábrica inventados. La app propone pruebas (rejilla de potencia ×
  velocidad) y guarda lo que el usuario apunta.
- La IA propone y deja el resultado editable; nunca sustituye el original en silencio.
- «Listo para producción» solo sin errores críticos del preflight.

## 3. Fases

1. **Hecha** — Registro del workspace, trabajo `.pfengrave` en el almacén común, plantillas de pieza en mm, Designer
   sobre la VectorView prestada, importar SVG/imagen a tamaño real, SVG en mm sin la guía.
2. **Hecha** — Foto → grabado: motor común `dither.py` y ajustes por foto guardados en el trabajo (§5).
3. **Hecha** — Materiales y operaciones: biblioteca propia, colores del diseño → operaciones, rejilla de prueba (§7).
4. Máquina GRBL: perfil, G-code (vector y ráster con sobrebarrido, M4, `$30`), estimación de tiempo. **Motor hecho (§8), sin pantalla
   ni conexión, y sin probar en ninguna máquina.**
5. Preflight de grabado y simulación aproximada.
6. Vista 3D de la pieza (placa, cilindro).
7. Lotes y anidado (motor común con DTF), datos variables con `flow_merge`.
8. Asistente con IA (propuestas editables).

## 4. Fase 1 en el código

- `vector_svg.to_svg/export_svg(units=…)`: `px` (por defecto, igual que antes), `mm`, `cm`, `in`, `pt`.
- `engraving/products.py`, `model.py`, `store.py`, `designer.py`, `view.py`, `workspace.py`.
- `workspaces/registry._BUILTIN` incluye `engraving.workspace`; estado `development`.
- Selftest de `app.py`: entra en el workspace, crea el diseño en la VectorView prestada, la devuelve, trama una
  foto y exporta el SVG a 50 × 30 mm con ella dentro.
- Pruebas: `tests/test_engraving.py` (registro y puerta, plantillas, modelo, importar, SVG en mm, almacén y
  duplicar, vista con una VectorView falsa).

## 5. Fase 2 en el código: foto → grabado

- `dither.py` (raíz, sin Qt, para cualquier entorno o workspace; DTF puede usarlo para el semitono del blanco):
  `process(imagen, ajustes, tamaño_mm, max_px=None)` → `Result` (uint8, **0 = grabar**, ppp, cobertura, `binary`,
  `scaled`). Orden fijo: gris (transparente = nada) → remuestreo a tamaño real × ppp → niveles, brillo, contraste,
  gamma → contraste local (CLAHE) → enfoque → invertir → reflejar → tramar. Métodos: Jarvis, Stucki,
  Floyd–Steinberg, Atkinson, Sierra, Bayer 8 × 8, semitono (lpp y ángulo), umbral y escala de grises (potencia
  variable). La difusión de error va por frentes diagonales en numpy (idéntica al recorrido clásico, probada;
  0,2–0,5 s por megapíxel). `save_png` escribe 1 bit con los ppp dentro. `PRESETS` son puntos de partida **de
  imagen** (madera/cuero, invertida para pizarra/vidrio/anodizado, retrato, logotipo, semitono, grises): nunca
  potencia ni velocidad.
- `engraving/imageprep.py` (sin Qt): `doc["images"] = [{"node", "name", "prep"}]` por id del nodo de Vector;
  `image_nodes` mide cada foto en mm con su matriz del mundo y avisa si está girada o reflejada; `render`,
  `export_png`, `processed_design`/`export_svg_processed` (copia del diseño con los PNG tramados, que el SVG
  incrusta). La foto de `recursos/` y el `.pfvector` no cambian. Una foto sin ajustes sale tal cual (la trama el
  programa del láser).
- `engraving/image_page.py`: página «Imagen» (foto, punto de partida, método, ppp con el paso en mm, reguladores,
  invertir, reflejar), vista previa en un hilo hasta 1,6 MP (si la salida es mayor, la vista lo dice), original /
  resultado / píxeles reales, cobertura y avisos, «Guardar PNG de grabado». Cada cambio con deshacer (los
  arrastres se funden en un paso).
- `EM.export_svg(processed=True)` y el paso «Imagen» del flujo: hecho cuando todas las fotos del diseño tienen
  ajustes (o no hay fotos).

Pendiente fuera de la fase: el doble clic en un `.pfengrave` llega por `Shell.open_workspace_file` →
`EngravingView.open_path`, pero la extensión aún no se asocia en Windows (Tattoo tampoco).

## 6. Estilo común

La vista sigue `docs/estilo_comun.md` §2 con el kit `workspaces.view_kit` (como Tattoo): cabecera con el logo del
espacio, navegación con Panel, Pieza, Diseño, Imagen y Exportar, y las secciones `planned` del catálogo
(`engraving/workspace.py`: materiales, máquina GRBL y G-code, preflight, lotes) con «Próximamente»; una acción
principal por página («Crear el diseño» / «Abrir en el Designer» comparten botón); el Designer es una
`BorrowBand`. Sin QSS ni colores propios (lo comprueba `tests/test_engraving.py`); el dibujo de la pieza y el
fondo blanco de la vista previa del grabado son contenido.

## 7. Fase 3 en el código: materiales, operaciones y rejilla de prueba

- `assets/engraving/materiales.json`: familias y tipos de material con **solo seguridad** (`laser` ok/caution/no y
  el motivo: PVC, ABS, policarbonato, PTFE, fibra, cuero sintético = «no»; acrílico transparente, vidrio, metal
  desnudo… = «caution»). **Ninguna potencia ni velocidad**: cada máquina y cada lote son distintos.
- `engraving/materials.py` (sin Qt): material del usuario (nombre, tipo, grosor, color, máquina, notas, una receta
  por tipo `KINDS` línea/relleno/corte/imagen con potencia %, velocidad mm/min, pasadas e intervalo —solo relleno—;
  lo que falta queda en None, nunca un valor por defecto). `Library` en `engraving\materiales\<id>.json` (dañado →
  `.dañado`; apartar = `eliminados/`).
- `engraving/operations.py` (sin Qt): cada color del diseño es una operación (`fill:#…`, `line:#…`, `image`; la
  guía y lo oculto no cuentan); `sync` añade y marca `missing`, nunca borra; tipo permitido por origen (`ALLOWED`),
  orden habitual imagen → relleno → línea → corte; el trabajo guarda una **copia** del material (`snapshot`) y
  `material_stale` avisa si la de la biblioteca cambió; `issues` (material «no» = error), CSV con `;`.
- `engraving/testgrid.py` (sin Qt): rejilla potencia × velocidad (≤ 12 × 12, ≤ 100 celdas) como un trabajo normal,
  una celda = un color y una operación con origen «test», etiquetas en negro; `choose` guarda la celda elegida como
  receta del material (con la prueba de la que sale).
- Vista: páginas Material (`material_page.MaterialPage`) y Operaciones (`OperationsPage`), y «Guardar la tabla de
  operaciones (CSV)» al exportar. Nada se manda a una máquina (fase 4).

## 8. Fase 4 en el código: del diseño al archivo para el láser

**No se ha probado en ninguna máquina.** No hay conexión, USB, puerto serie ni librerías nuevas: solo se escribe un
archivo. Pantallas 1 a 4 de la lámina `EngravingLaser`, aprobadas por David (D-341); el USB (5 y 6), «Próximamente».

- `engraving/machine.py`: perfil del láser (mesa, `$30`, modo láser `$32`, velocidad máxima, aceleración, `cut_m3`). Lo que
  no se sabe queda en None y `missing` lo dice. `from_settings` lo lee del texto de `$$`. `Library` en
  `engraving\maquinas`. `overscan` = lo que necesita para frenar, de su velocidad y su aceleración.
- `engraving/toolpath.py`: `build(doc, vd, máquina, sitio)` → `Plan` (`legs`, `issues`, `ok`, `seconds`). Lee el diseño con el
  recorrido de los exportadores (`vector_export._Walker`: simetría, recortes, texto en contornos). Relleno por líneas de ida
  y vuelta (lo que se pisa, una vez), foto punto a punto de su tramado, contornos por cercanía, **corte siempre al final** y
  los agujeros antes que lo de fuera. `facts` = tiempo, líneas y mm por operación; `at` y `draw` = vista previa hasta un
  instante. El tiempo es calculado; sin aceleración sale corto (`exact_time`).
- `engraving/gcode.py`: `write` (G21 G90 G94; M5 al empezar, entre operaciones y al acabar; M4, o M3 solo en cortes si el
  perfil lo pide; **S0 en cada desplazamiento**), `save` y `save_each` (uno por operación). `read` = lector propio que
  interpreta el archivo y no da por bueno nada que no entienda; `compare` lo mide contra el plan y `against_design` contra
  el dibujo pintado por Vector. `save` lee del disco lo escrito, lo comprueba y solo entonces le da su nombre.
- No se escribe nada si: falta potencia, velocidad, separación o datos de la máquina; el modo láser está apagado o no se
  sabe; el material es «no»; algo sale de la mesa, contando la frenada; o la pieza es redonda (rotativo, sin hacer).
- Prueba principal: `tests/test_engraving_gcode.py` (`test_archivo_igual_que_el_diseno`): foto, relleno con hueco, texto, curvas,
  objeto girado y corte; el dibujo y lo quemado según el archivo difieren 0,2 mm como mucho, con líneas cada 0,2 mm.
- Medido: foto de 144 × 48 mm a 254 ppp = 439 000 movimientos, archivo de 5,9 MB, 0,4 s el recorrido y 2,7 s escribir y
  comprobar.
- `near_cut`: lo grabado a menos de `NEAR_MM` (5 mm) del corte se avisa, con la distancia y el sitio (`at`). No impide.
- `engraving/preview.py` (sin ventanas): `burn` = superficie que pasa el láser encendido, de los mismos movimientos del
  plan; `paint` la pone sobre el material (`look` en `materiales.json`, orientativo); `Track` = el recorrido en el tiempo.
- `engraving/laser_page.py`: `Bench` calcula el plan una vez, en un hilo, para las dos páginas (solo vale lo último
  pedido). «Vista previa»: Resultado, Recorrido y Solo el diseño. «Láser»: Revisión (`review` = tarjetas con su botón) y
  Archivo. `doc["machine"]` = copia de los datos del láser, que también se guardan en `Library`; vacíos hasta que los
  escribe el usuario. `doc["place"]` = esquina de la pieza en la mesa, o None = centrada.
- «Guardar…» solo se enciende cuando el archivo, escrito en memoria, pasa la misma comprobación que al guardar. En la
  versión gratuita sale en gris con el motivo.
- Pruebas de las pantallas en `tests/test_engraving_laser_page.py`; `test_nada_se_conecta` vigila que no haya conexión.
