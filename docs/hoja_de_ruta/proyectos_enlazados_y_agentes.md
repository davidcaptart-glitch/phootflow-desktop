# Proyectos enlazados entre cuentas y agentes externos: dónde encajan

Estado: **orden, nombre y fases aprobados por David** (22/12/2026, D-224 y D-225); las tres preguntas del §2 están decididas (D-226, D-227 y D-228).
Nada de esto está hecho. Parte de dos documentos de David:
«Espacios enlazados entre cuentas» y «Integración de Muse». Contrastado con el código y las decisiones vigentes.
Referencias «15» y «16»: `PhootFlow Capture Live/docs`. «19»: `docs/ai_system`.

## 1. Lo que tienen en común
Los dos necesitan saber **quién es cada cuenta**: IDENTITY (15), diseñado y sin código. Ninguno cambia lo que está en
marcha, y ninguno pide un sistema nuevo: amplían COLLABORATION (16) y el AI SYSTEM (19).

## 2. Proyectos enlazados

**Nombre.** En PhootFlow «Espacios» ya son TATTOO, PRODUCT, SPORTS… Propuesta: «Proyectos enlazados».

**Idea.** Un proyecto enlazado es un Workspace de la agencia (16 §4) en el que la otra cuenta entra con el papel
`colaborador_externo`, sin ser miembro de la organización, y que su LIBRARY enseña aparte.

| Lo que pide el documento | Qué hay |
|---|---|
| Cuentas y organizaciones | Diseñado (15; 16, W1). Sin código. Hoy la licencia es por clave y equipo |
| Invitar por correo, aceptar, rechazar, caducar | Diseñado (`invitaciones`). En local, `collab.spaces` ya tiene invitaciones, sin transporte entre cuentas |
| Permisos por recurso, mínimo privilegio | Hecho en local (`collab.policy`, `roles`); en servidor, diseñado (`concesiones`, W2) |
| Mismo activo, versiones y autoría | Hecho en local: `storage.registry` (SHA-256) y `library.catalog` (`origin`, `owner`). Entre cuentas, W3 |
| Revisión y aprobación | Motor hecho (C4). Entre cuentas, W7 |
| Portal del cliente final | En corrección (C5b, Drive); web, K1/K2 |
| Desvincular | Solo está la salida de un miembro (CO-14). **Falta** la de una cuenta externa |
| Proyecto enlazado en la LIBRARY del freelance | **Falta** |
| Licencia de un externo | **Falta** la regla |

**Tres frases del documento que hay que matizar**
1. «Se ve al instante, sin copiar archivos.» PhootFlow no aloja archivos (regla 0, D-49): viven en el almacenamiento
   que elija la agencia. Al instante se ven el aviso, el autor y el estado; el archivo, cuando termina de subir. Para
   editar hace falta una copia de trabajo temporal en el PC. El activo sigue siendo uno solo, con sus versiones.
2. «Revocar surte efecto inmediato.» El acceso, sí. Lo que ya se descargó no se puede retirar; hay que decirlo.
3. Si los archivos están en el PC de la agencia, ese PC tiene que estar encendido (firmante A).

**Aislamiento: dónde se podría filtrar.** Búsquedas y contadores de LIBRARY; nombres de clientes en rutas y avisos; un
activo reutilizado en dos agencias (mismo SHA-256: nunca decir que ya existe en otra cuenta); memoria y contexto de la
IA; miniaturas en caché después de desvincular. Cada caso, con su prueba.

**Fases**
| Fase | Qué se puede usar | Depende de |
|---|---|---|
| E1 | Invitar, aceptar o rechazar, ver el proyecto enlazado en LIBRARY, revocar, registro | IDENTITY I1–I4, W1, W2 |
| E2 | Subir y ver archivos con autor y versiones | W3 |
| E3 | Editar con reserva, revisar y aprobar entre cuentas | W4, W7 |
| E4 | Desvincular con las reglas de propiedad | E2 |

**Preguntas para David, con propuesta**
1. **Aprobada (D-226).** ¿Qué conserva el freelance al desvincular? Sus originales, plantillas y ajustes, y una ficha de lo entregado sin
   archivos. Lo entregado se queda en la agencia. Enseñarlo en su portfolio, solo si la agencia lo permite.
2. **Aprobada (D-227).** ¿Los RAW van al proyecto? No por defecto: solo lo que él entregue, o los RAW si se acuerda al invitar.
3. **Aprobada (D-228).** ¿El externo ocupa un puesto de la agencia? No: usa su licencia. Sin el módulo necesario puede ver, comentar y
   aprobar, pero no editar.

**Prestar una licencia (D-229, pedido por David).** Una empresa que paga puestos puede prestar uno a cualquier persona
con cuenta de PhootFlow. No es un sistema nuevo: es un asiento de la licencia de organización asignado a alguien de
fuera. Mientras dura, el puesto está ocupado y no lo usa nadie más; quien lo recibe no puede volver a prestarlo; su
trabajo es suyo y sus archivos no se tocan al devolverlo. Sin conexión, el programa puede tardar hasta 7 días en
enterarse de una retirada. Por decidir: el plazo y el aviso.

*Alcance (D-230, aprobado): solo los proyectos enlazados de esa empresa.* El derecho deja de ser solo «puede entrar en
el módulo» y pasa a depender del proyecto abierto (propuesta, por diseñar con LICENSING): la puerta común
(`workspaces.gate`) deja entrar en el módulo con un documento de ese proyecto o uno nuevo creado dentro de él; con
cualquier otro, contesta con el motivo. El módulo dice siempre «Licencia prestada por <empresa> · solo para <proyecto>».
Los motores compartidos y abrir para ver no se bloquean, como hoy. Al desvincular el proyecto, el préstamo termina
solo. Es un control de uso, no un candado perfecto: D-229 sale después de E1.

## 3. Agentes externos (Muse, Claude, ChatGPT)

**La idea es buena y ya estaba prevista:** el agente del cliente llama a PhootFlow, al revés que los conectores de
proveedor. Es D-179 (servidor MCP), que David dejó para «más adelante». El documento propone adelantarlo y hacerlo remoto.

**Lo que choca con lo que hay**
1. **PhootFlow es un programa de escritorio.** Un agente en la nube necesita una dirección pública: haría falta un
   intermediario nuestro y el programa abierto (D-174). Lo que pase por él no puede ser contenido (regla 0, D-160).
2. **Aprobar en el chat del agente no vale como prueba**: quien lo dice es el agente. Compartir, enviar, borrar,
   fabricar y todo lo que cueste dinero se confirma en PhootFlow (reglas fijas de D-164, `approval.py`).
3. **Aún no hay herramientas para la IA.** El registro de acciones admite `ai=True` y ninguna acción lo lleva.
4. **Muse sin confirmar.** Comprobado el 22/12/2026 en páginas oficiales: Claude admite servidores MCP propios (en
   todos los planes; en el gratuito, uno) y ChatGPT en Business y Enterprise/Edu; en los dos, el servidor tiene que
   ser accesible desde Internet. De Muse no se ha encontrado que admita conectores propios ni si está en España.

Se construye para el estándar MCP, no para Muse. Si Muse lo admite, entrará por la misma puerta.

**Fases**
| Fase | Qué | Depende de |
|---|---|---|
| A1 | Marcar las primeras acciones `ai=True` y el motor de herramientas | Ya previsto (19, fases 0 y 1) |
| A2 | Servidor MCP **local**, en el mismo PC: leer lo autorizado y crear archivos nuevos (nunca pisar ni enviar). Sin servidor nuestro | A1 y cambiar D-179 |
| A3 | Acceso remoto: OAuth con PKCE, permisos, revocar, enlaces firmados desde el almacenamiento del cliente | IDENTITY y Cloud |
| A4 | Tareas compartidas con el Control Center, aviso de fin, repetición sin duplicar | 19, fase 3 |

**Se incorpora ya al diseño del 19** si se aprueba: origen del agente en cada registro, clave para que un reintento no
repita la tarea, coste estimado antes de ejecutar, contexto externo como paquete explícito por tarea y defensa frente a
instrucciones escondidas en correos, comentarios o archivos.

## 4. Orden propuesto
1. IDENTITY, en cuanto quede una sesión libre: es la base de los dos.
2. A1 y A2, con la sesión de IA: no necesitan servidor.
3. COLLABORATION W1 y W2 con E1; después E2, E3 y E4.
4. A3 y A4.

Encender el servidor, desplegar y cualquier gasto los decide David.
