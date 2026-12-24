# 19 · AI CONTEXT ENGINE

Estado: **PROPOSED**, sobre piezas **EXISTING**: `shell_open.current/current_ref` (lo que se ve), `workspace_context`
(destino, `contexto.json`, memoria por palabras), LIBRARY (`library/catalog`: activos, entidades, relaciones,
`privacy`), `entitlements`, `collab.policy`. Decisiones: D-165 (qué sale), D-166 (memoria).

## 1. Principio

El contexto **no da acceso**: es una lista de lo que la IA **puede leer** para esta tarea, construida por PhootFlow con
los mismos permisos que el usuario y recortada a lo necesario. El modelo nunca consulta la base de datos ni el disco:
pide contexto con herramientas de lectura (`shell.context.read`, `library.search`, `library.card`) que pasan por las
mismas puertas.

## 2. Ámbitos (prompt §9.1)

| Ámbito | Contenido | Fuente | Estado |
|---|---|---|---|
| **User** | idioma, modo, preferencias de IA, nivel de experiencia que el usuario dijo | QSettings + Ajustes | PARTIAL (preferencias de IA: MISSING) |
| **Organization** | nombre, rol del usuario | IDENTITY/COLLABORATION | **BLOCKED** (sin IDENTITY) |
| **Project** | lo abierto: sesión de Events (`analisis.json` resumido: nº de fotos, tipo de sesión, descartes), documento de Flow/Graphics/Vector/Fashion (páginas, mesas, capas: **estructura**, no contenido), proyecto de workspace (`.pftattoo`, `.pfdtf`…) y su perfil | `shell_open.current_ref`, `contexto.json`, cada módulo | PARTIAL |
| **Workspace** | workspace activo, sus perfiles (producción DTF, material de ENGRAVING, marca), lo que la licencia abre | `workspaces/registry`, `gate`, cada workspace | PARTIAL |
| **Asset** | archivo elegido: tipo, medidas, ppp, alfa, perfil de color, procedencia (`.pfprov.json`, D-112), entidades confirmadas en LIBRARY | LIBRARY `asset_card`, `production_core` | PARTIAL |
| **Session** | entorno actual, herramienta activa, operación en curso, selección, panel abierto, último error visible | Shell + vistas | MISSING (cada vista tiene que publicarlo) |
| **Task** | plan, pasos hechos, resultados, aprobaciones | Task Manager | PROPOSED |

Cada vista publica su **estado de sesión** con un método común `ai_context()` (propuesto) que devuelve un dict
pequeño sin datos de clientes: `{env, tool, selection: {kind, count}, doc: {kind, name}, busy}`. Sin él, la IA sabe el
entorno y el archivo, no lo que hay dentro.

## 3. Filtro de autorización

Antes de entrar al contexto, cada dato pasa por:

1. **Licencia**: nada de un workspace que el usuario no puede abrir (`gate.target_access`).
2. **COLLABORATION**: lo compartido conmigo solo si `collab.policy.decide(ctx, "view")` lo permite.
3. **Privacidad de LIBRARY**: `Catalog.privacy` (persona representada confirmada + consentimiento) → lo sensible se
   quita (nombres de personas, menores: SPORTS, CELEBRATION, PORTRAIT marcan menores y consentimientos).
4. **Caras**: ningún dato de caras ni de Personas, esté «Reconocer caras» encendido (de fábrica, D-348) o apagado.
5. **Qué sale del equipo** (D-165): con un proveedor externo, el **resumen** de cada ámbito; un archivo que la tarea
   necesita sale con aviso visible (D-165 B), reducido y sin metadatos, y nunca lo que filtra el punto 2.
6. **Tamaño**: tope de contexto por tarea; se prioriza Session > Asset > Project > Workspace > User.

## 4. Memoria (prompt §9.2)

Tres cosas distintas que no se mezclan:

| Memoria | Qué guarda | Dónde | Cuánto |
|---|---|---|---|
| **Conversación** | mensajes del usuario y del asistente de una sesión de IA | local, `%APPDATA%\PhootFlow\ia\conversaciones\<proyecto>\` | 30 días por defecto (como el detalle del historial, D-129); «Borrar conversaciones» en Ajustes |
| **Proyecto** | decisiones de la tarea («la camiseta es negra, talla M, 30 cm») como datos estructurados, no como texto | junto al proyecto, en `<carpeta>/.phootflow/ia.json` (como `contexto.json`) | lo que dure el proyecto; el usuario lo ve y lo edita |
| **Datos de PhootFlow** | lo que ya es de PhootFlow: LIBRARY, `contexto.json`, memoria de destinos, historial | donde están | sus reglas |

- **Preferencias** del usuario (modo, proveedor, nivel de autonomía, tono del asistente): QSettings/Ajustes, no
  «memoria» del modelo.
- Nada de esto se manda a la nube de PhootFlow (no hay; D-160) ni se usa para INSIGHTS (que nunca recibe texto).
- **No es un almacén de datos personales** (prompt §9.2): no se guarda el contenido de archivos, ni caras, ni
  nombres de terceros fuera de lo que ya esté en el proyecto; la memoria de proyecto solo guarda claves de una lista
  (talla, color, medidas, destino, perfil, decisión tomada) y texto corto.

## 5. Contexto entre modos

El contexto se reconstruye cada vez desde PhootFlow (no se arrastra la conversación completa). Al cambiar de modo, se
conservan la conversación de la sesión, la memoria de proyecto y las tareas: la IA sigue desde el estado actual
(prompt §3.4).

## 6. Criterios de aceptación

- Con caras apagadas, ningún ámbito contiene datos de caras (prueba).
- Un archivo compartido sin permiso de ver no aparece en LIBRARY para la IA.
- Con un proveedor externo, el contexto enviado no contiene rutas completas, nombres de clientes marcados como
  privados ni el contenido de ningún archivo sin autorización (prueba sobre el texto saliente).
