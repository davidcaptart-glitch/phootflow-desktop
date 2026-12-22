# 19 · AI CONVERSATION INTERFACE y asistente de HYBRID MODE

Estado: **PROPOSED**. Nada de esta interfaz existe. Se construye con piezas EXISTING del Shell y con el estilo común
(`docs/estilo_comun.md`, colores de `theme.py`, textos por `SL.tr()` para dejar preparado el inglés). Decisiones:
D-169 (personaje), D-170 (animación y origen de las imágenes), D-171 (proactivo), D-172 (modo por defecto).

## 1. Selector de modo (prompt §2)

- **Dónde:** a la derecha de la barra de menús (`MenuStrip.add_right`, `shell_bars.py:147-174`), junto a «Espacio»,
  como control segmentado **MANUAL · HYBRID · IA**. Precedente: `InputMode` (Ratón/Lápiz/Táctil, persistido en
  QSettings, clic derecho con «Cambiar en Ajustes ›»).
- También en Ctrl+K («Modo: HYBRID») y en Ajustes › «IA y modelos».
- Guardado: QSettings `ai/mode`. La primera vez se pregunta en la bienvenida, en el **paso 2 junto al asistente**, con
  **HYBRID marcado como recomendado** (D-172 C, aprobada: «La C, pero se recomiendo el híbrido»).
- Cambiar de modo nunca cierra nada ni pierde contexto (`19_AI_AGENT_RUNTIME.md` §6).

| Modo | Qué se ve |
|---|---|
| MANUAL | Nada de IA. Si hay tareas en marcha, un punto discreto en el carril con su número |
| HYBRID | El **asistente** abajo a la derecha (§3) y, si se abre, el **AI Panel** lateral (§4) |
| IA | El **AI Control Center** (§5); el asistente queda como indicador de actividad |

## 2. AI Home (prompt §3.1) = la bienvenida de siempre, más lista

Se **conserva** la bienvenida de tres estilos (A, B, C). Cambios:

- El campo de texto (C, y un campo pequeño en A y B) pasa por el intérprete del Orchestrator: sin clave, el de
  plantillas que ya existe (`shell_welcome.search`); con clave, el LLM, que devuelve los mismos `Hit` más un tipo
  nuevo **`plan`** («Te propongo: 1. … 2. … ¿Empezamos?»).
- Las ocho frases del prompt («Quiero editar unas fotografías», «crear una marca», «diseñar un tatuaje», «preparar una
  campaña», «vectorizar una imagen», «preparar un diseño para imprimir», «crear un evento fotográfico», «organizar mis
  archivos») tienen intención en `INTENTS` o se añaden ahí (lista cerrada, verificable).
- «Preparar para producción» (D-117) deja de ser «soon» cuando exista AI TO PRODUCTION.
- Soltar un archivo + escribir («prepara esto para DTF») = plan sobre ese archivo.
- Lo bloqueado por licencia sale con candado y oferta (`availability()`, EXISTING).

## 3. El asistente (ADDENDUM)

### 3.1 Concepto

Un **personaje original de PhootFlow** que vive abajo a la derecha en HYBRID. Pulsarlo abre una **nube de
conversación** flotante. No es un sistema de IA aparte: es la cara visible de la Conversation Interface y usa el mismo
Context Engine, conectores, Orchestrator, Tool Engine y Approval Engine (ADDENDUM §7).

Inspiración **solo conceptual** en el ayudante de Office: cercanía, siempre a mano. Nada de su diseño, forma, nombre,
animaciones ni frases. Ver §9 para el riesgo de parecido con personajes de terceros.

### 3.2 Comportamientos

| Modo del asistente | Qué hace | Por defecto |
|---|---|---|
| **OCULTO** | No se ve. Se llama con Ctrl+K «Asistente» o con una tecla (propuesta: F1 con Mayús) | — |
| **A DEMANDA** | Visible, quieto (IDLE); solo habla si se le pulsa o se le escribe | — |
| **PROACTIVO** | Visible y puede ofrecer sugerencias (§6) | **Sí** (D-171 B, aprobada), con los frenos del §6 y la opción de apagar del todo las sugerencias |

### 3.3 Partes

- **Personaje flotante**: ventana sin marco y transparente (`Qt.Tool | FramelessWindowHint`, como `FloatWindow` de
  `shell_detach`), 72–96 px, arrastrable; recuerda su posición por pantalla.
- **Nube de conversación**: hacia arriba-izquierda del personaje; ancho 360 px (se adapta), alto hasta el 60 % de la
  ventana. Contiene: historial de la conversación, **respuestas rápidas** (chips), **acciones sugeridas** (botones que
  ejecutan una herramienta: «Vectorizar esta imagen», «Llévame»), campo de texto, indicador de actividad, enlace a
  Ajustes, minimizar y ocultar.
- **No tapa controles importantes**: antes de colocarse, la nube pregunta a la vista activa por las zonas que no debe
  tapar (método `ai_avoid_rects()` propuesto; por defecto, la barra de contexto y los paneles fijados) y se mueve al
  hueco libre. Con ventanas pequeñas (< 1280 px de ancho) se abre como el **AI Panel** lateral en lugar de flotar; en
  modo Táctil (`input_mode_qss`) agranda los botones.
- **Mismo historial** que el AI Panel: son dos vistas de la misma conversación.

### 3.4 Estados del personaje (ADDENDUM §6)

| Estado | Cuándo | Animación (corta, en bucle o una vez) |
|---|---|---|
| IDLE | esperando | respira, parpadea de vez en cuando |
| LISTENING | el usuario escribe o habla | orejas/antena atentas, mira la nube |
| THINKING | esperando al modelo o planificando | mira arriba, «…» |
| WORKING | una herramienta o tarea en marcha | teclea en un portátil / se mueve |
| SUGGESTING | tiene una sugerencia (solo PROACTIVO) | bombilla, gesto suave; **sin sonido** |
| WAITING_APPROVAL | hay algo que aprobar | mira al usuario, icono de mano/pregunta |
| COMPLETED | tarea terminada | gesto de «listo», 2 s y vuelve a IDLE |
| ERROR | algo falló | gesto preocupado + aviso; nunca dramático |

Estos 8 estados son **del motor**, no de una mascota: cómo se calculan a partir de la tarea y cómo los pinta cada mascota está en `19_AI_API_CONTRACTS.md` §7.1 (acordado con la sesión de diseño). La mascota es un **paquete intercambiable** (`assets/ai/mascotas/<id>/`): Pula es la elegida por ahora (3 poses —idle, working, speaking— y 4 transiciones, más un distintivo junto a la nube para lo que la pose no dice), y DIXI y VALLY (antes MALL-E) son alternativas con el mismo formato. Las referencias de David ya traen casi todos estos estados para Pula (§8). Las animaciones respetan «reducir
movimiento» de Windows: si está activo, se muestran imágenes fijas.

### 3.5 Personalidad

Profesional, amable y discreta (ADDENDUM §6). Configurable en tres tonos: **Cercano**, **Neutro**, **Breve**. El tono
cambia el texto, nunca lo que la IA puede hacer. Habla en español (inglés preparado). Nunca bromea con errores del
usuario ni sobre los clientes.

## 4. AI Panel (HYBRID, prompt §3.2)

Panel lateral plegable con el mismo mecanismo de todos los paneles (`fold_panel.Fold`, «Fijar ‹», Tab), a la derecha
de la zona de trabajo. Pestañas: **Conversación** · **Contexto** (lo que la IA ve ahora, con interruptores por
ámbito) · **Sugerencias** · **Herramientas** (las que puede usar aquí) · **Historial** (tareas y acciones de la IA) ·
**Resultados**. Cada acción ejecutable lleva su nivel (se deshace / pide confirmación) antes de pulsarla.

## 5. AI Control Center (AI MODE, prompt §3.3)

Una **pantalla del Shell** como LIBRARY y Ajustes (propuesta aprobada para esas dos: pantalla en la zona de trabajo,
pestaña en `SessionTabs`), con:

- conversación principal a la izquierda;
- en el centro, el **plan** con tareas, subtareas y su estado (`19_AI_TASK_MANAGER.md` §3), operaciones en curso con
  progreso, entornos usados;
- a la derecha, **vista previa** del resultado parcial y **aprobaciones pendientes**;
- abajo, historial de acciones y errores.

La IA puede abrir entornos en **paneles** (vistas Dividida/Cuatro de `shell_panes`) o **ventanas sueltas**
(`shell_detach`) para que el usuario vea, por ejemplo, GRAPHICS y VECTOR a la vez; el Control Center sigue en su
pestaña y el usuario vuelve con un clic. «Exportar lo que ves» sigue funcionando igual.

## 6. Sistema proactivo (ADDENDUM §5)

Las sugerencias salen de **señales que PhootFlow ya calcula**, no de mirar el contenido:

| Señal (EXISTING) | Sugerencia |
|---|---|
| `production_core.effective_dpi` bajo / `dtf/prep.issues` | «La resolución es baja para 30 cm. ¿La amplío?» |
| preflight con errores | «Hay 3 problemas antes de exportar. ¿Los vemos?» |
| `fix` de Events (cara blanda, oscura) | «12 fotos podrían mejorar con IA» |
| `retouch_hints` de Edits | lo que ya sugiere la franja |
| la misma secuencia de acciones repetida 3 veces (oyente de `actions.bind`) | «¿Lo convierto en receta?» |
| búsqueda en Ctrl+K sin resultado | «¿Buscabas …?» |

Reglas de relevancia: como mucho **una** sugerencia cada 10 minutos por entorno; nunca durante un arrastre, un trazo o
una exportación; nunca la misma dos veces si se descartó («No sugerir esto», como `NoticeBar`); ninguna en
MANUAL; nada que requiera leer archivos que el usuario no autorizó. Las sugerencias son locales (plantillas) y gratis:
no llaman al LLM salvo que el usuario la acepte.

## 7. Ajustes › «IA y modelos»

La sección ya existe (`app_settings.py:22-45`, hoy solo la tabla de modelos locales). Se amplía con grupos:

1. **Modo y asistente**: modo por defecto, comportamiento (oculto / a demanda / proactivo), personaje, tono.
2. **Proveedores**: una fila por conector con estado, «Pegar clave», «Comprobar», «Quitar», enlace al panel del
   proveedor y a sus términos de datos; aviso de Gemini (solo de pago en el EEE).
3. **Qué puede hacer la IA**: políticas del Approval Engine (§4 de ese documento).
4. **Datos**: enviar imágenes (nunca / preguntar / por proyecto), memoria de conversación (días), «Borrar
   conversaciones».
5. **Gasto**: topes por tarea/día/mes y consumo del mes (Usage Manager).
6. **Modelos locales**: la tabla de hoy.

Cada aviso de IA lleva su enlace «Cambiar en Ajustes ›» (`settings_link.link`, EXISTING). Antes de que exista, la fila
se ve con la casilla desactivada y «Próximamente» (patrón de `app_settings_ui.py:1118-1122`).

## 8. Referencias que dejó David (18/12/2026) y qué se toma

| Referencia | Qué es | Qué se toma | Qué no |
|---|---|---|---|
| **Pula** (`00 - GESTION/Pula/`) | Cachorro de husky blanco y negro con gafas y arnés negros con la P de PhootFlow en magenta; hoja de personaje «PHOOTFLOW AI Assistant» con vistas, paleta (rosa `#FF2EA6`, negro `#0B0B0F`, blanco), 8 expresiones y **los 8 estados de interacción del ADDENDUM** (Idle, Escuchando, Pensando, Trabajando con portátil, Sugerencia con bombilla, Necesita aprobación, Tarea completada, Aviso/Error) y tres maquetas de uso (modo Hybrid, mensaje de ayuda, sugerencia proactiva); 6 clips de 4 s (sentado, jadeo, ladrar, pasar a trabajar, teclear, de hablar a reposo) y una presentación vertical de 27 s | **La hoja de estados completa** como especificación visual del §3.4; las maquetas de burbuja (borde magenta, fondo oscuro) como estilo de la nube; los clips como guía de movimiento; el tono «Cercano · Colaborativo · Inspirador» | Los vídeos tal cual (pesan y son 1280×720 sin transparencia: hacen falta versiones con alfa) |
| **DIXI** (`00 - GESTION/DIXI/`) | Dinosaurio verde con crestas magenta, chaqueta negra con neón y la P, zapatillas; un clip «esperando una orden» de 4 s | Alternativa «Creativo · Curioso · Experimental»; la chaqueta con la P como forma de llevar la marca | — |
| **VALLY**, antes MALL-E (`00 - GESTION/MALL-E/`) | Robot negro mate con orugas, ojos-lente con anillo magenta, antena y mochila de herramientas; clip de 4 s | Alternativa «Organizado · Técnico · Eficiente»: encaja con el AI Control Center (operaciones) | El nombre MALL-E recordaba a WALL·E (Pixar/Disney) y a DALL·E (OpenAI): ahora es **VALLY** (D-169). Queda el parecido del diseño (robot con orugas y ojos de prismático, como WALL·E): a revisar en la versión final, junto con el registro del nombre |
| **Gemini_Generated_Image…jpeg** | Cartel vertical «¡Elige a tu asistente favorito!» con los tres sobre un escenario y «¡VOTA AHORA!» | La idea de que el usuario **elija** su compañero (personaje configurable, ADDENDUM §6) y los lemas de cada uno | La votación pública no es parte del producto (decisión de marketing de David) |
| **PHOOTFLOW_Asistentes_Reel_presentacion.mp4** | Reel vertical de 19 s, fondo claro: «PULA · Tu compañero creativo · Siempre a tu lado», «DIXI · Tu explorador creativo · Ideas sin límites», «MALL-E (hoy VALLY) · Tu asistente de operaciones · Todo bajo control» | Los lemas y la asignación de papel: Pula = HYBRID (compañero), VALLY = AI MODE (operaciones), DIXI = exploración creativa | — |

### Decisiones de David (22/12/2026): D-169 A + C, D-171 B y D-172 C

- **Elección en la bienvenida:** «la idea es que el usuario en la bienvenida, pueda seleccionar uno de los dos y quede
  predeterminado su asistente, pudiendolo cambiar en cualquier momento». La primera vez, la bienvenida pregunta qué
  mascota se quiere (QSettings `ai/mascot`, por defecto `pula`); después se cambia en Ajustes › Asistente.
- **MALL-E pasa a llamarse VALLY** (D-169: «A y haz la C, propon un nombre similar», después «Vally»). Antes de la
  versión final hay que comprobar que VALLY no esté registrado como marca en la clase de software.
- **DIXI y VALLY preparadas:** «Dejemos preparados también esas dos mascotas pero aún hay que generar los vídeos».
  Quedan como paquetes de datos con el mismo formato que Pula (`19_AI_API_CONTRACTS.md` §7.1), sin vídeos. Mientras
  no tengan poses, no se ofrecen en la bienvenida (o salen como «Próximamente»).
- **Solo en HYBRID:** «siempre en el modelo hybrid evidentemente». En MANUAL no aparece y en AUTONOMOUS manda el
  Control Center.
- **Modo en la bienvenida** (D-172 C): paso 2, junto al asistente, con HYBRID recomendado.
- **Proactivo encendido** (D-171 B) con los frenos del §6.
- Pula tiene ya 6 vídeos y la guía visual con bocadillos; las maquetas las hace la sesión de diseño.

## 9. Origen de las imágenes y riesgos (D-170)

- **Decisión de David (D-170 B, 22/12/2026, «Usar las generadas»):** las mascotas se usan tal cual se generaron.
  David las hizo con **Gemini** (Google). Según el coordinador, Google no reclama la propiedad de lo generado, pero
  llevan SynthID y C2PA (no verificado aquí). Los clips con la marca visible «Veo» **no se recortan: se vuelven a
  generar**. El LEEME de `assets/ai/mascotas/` dirá «Generado con Gemini (Google)».
- **Riesgo anotado:** lo generado con IA no se puede proteger como obra propia; otros podrían copiar el personaje.
- VALLY (antes MALL-E): comprobar el registro del nombre y el parecido del diseño con WALL·E antes de la versión final (§8).
- Pula y DIXI: personajes genéricos (husky, dinosaurio) con ropa propia de PhootFlow; riesgo bajo, pero se comprueba
  que el nombre no esté registrado en la clase de software (UNVERIFIED).
- Técnica de animación (sigue haciendo falta con D-170 B): secuencias cortas con **transparencia** (WebP/APNG animado o hojas de sprites PNG)
  exportadas desde el 3D, < 1 MB por estado, reproducidas por Qt (`QMovie`) sin dependencias nuevas. Vídeo MP4 no
  tiene alfa y necesita QtMultimedia (Addons opcional en PhootFlow: Flow ya lo trata como opcional).

## 10. Criterios de aceptación

- En MANUAL no aparece nada de IA salvo el indicador de tareas.
- La nube nunca tapa la barra de contexto ni el panel fijado de la vista activa (prueba por entorno).
- PROACTIVO viene encendido (D-171 B); apagado no sale ninguna sugerencia; encendido, nunca más de una cada 10 minutos por entorno.
- Todos los estados del personaje se ven en una tarea completa (prueba visual con capturas, como
  `tools/` hace para los paneles plegables).
- Ningún texto fijo fuera de `SL.tr()`; ningún color fuera de `theme.py`.
