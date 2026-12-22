# 19 · PHOOTFLOW AI SYSTEM — documento principal

Estado: **PROPUESTO** como diseño; las 21 decisiones (D-159…D-179) las aprobó David el 22/12/2026 (ver §1). Esta fase solo documenta: no se ha tocado código, bases de datos ni
infraestructura. Lo que ya existe se marca EXISTING con su archivo y línea; lo demás, PROPOSED, MISSING, BLOCKED o
UNVERIFIED (`19_AI_SYSTEM_AUDIT.md` §0). Las decisiones son AS-01…AS-21 = **D-159…D-179**
(`19_AI_TECHNICAL_DECISIONS.md`). Todas aprobadas por David el 22/12/2026.

## 1. Resumen para David

- **Hoy no hay ningún modelo de lenguaje en PhootFlow** (comprobado en todo el código). Sí hay 10 modelos locales
  (CLIP, YuNet, YOLOX, Real-ESRGAN, GFPGAN, IS-Net, LaMa, MediaPipe…), un registro de **483 acciones** con efecto,
  deshacer y derecho, y un **ejecutor de recetas** de Academy con «Hazlo por mí» y «Deshacer la receta» probado en
  los 7 módulos. Sobre eso se construye todo. No hacen falta siete sistemas de IA ni microservicios.
- **Los tres modos** (MANUAL, HYBRID, AUTONOMOUS) funcionan **sin clave y sin conexión** con las plantillas de D-116.
  Con la clave del propio usuario (BYOK) se añade un modelo externo que **solo propone**: lo que se ejecuta son
  herramientas de PhootFlow, con las puertas de siempre (licencia, permisos, privacidad, aprobación).
- **Llamadas directas del escritorio al proveedor** (AS-02): PhootFlow no ve ni guarda nada. Es coherente con la
  regla 0 (D-49) y con D-105.
- **La suscripción PHOOTFLOW AI** (PhootFlow paga a los proveedores) choca con D-105 y con las cláusulas de reventa
  de OpenAI y Anthropic (verificadas). Queda diseñada y **no se recomienda para la v1** (AS-03).
- **Gemini gratis no se puede usar en el EEE** (sus términos): solo con clave de pago. Sora y la vista previa de Veo
  cerraron en 2026. Generar imágenes con la clave del usuario, solo en GRAPHICS y EDITS (D-175 B, aprobada); AI TO
  PRODUCTION sigue sin generativa (D-106).
- **Asistente visual**: se recomienda **Pula** en la v1 (ya tiene hoja de personaje con los 8 estados del ADDENDUM).
  Aprobado (D-169): Pula por defecto, DIXI y **VALLY** (antes MALL-E) como alternativas; falta comprobar el registro
  del nombre VALLY. Las imágenes generadas con Gemini se usan tal cual (D-170 B), con el riesgo anotado de que no
  se pueden proteger como obra propia.
- **Aprobado por David (22/12/2026):** BYOK con plantillas de respaldo (D-159), llamadas directas (D-160), sin
  suscripción en la v1 (D-161), Anthropic y OpenAI primero (D-162), solo lo marcado (D-164), imágenes con aviso
  (D-165 B), sin proveedores que entrenen (D-178), limitar autonomía (D-167) comprobada en el programa (D-168), modo
  elegido en la bienvenida con HYBRID recomendado (D-172 C) y proactivo encendido con frenos (D-171 B).
- **Cuándo** (D-176 A, «Base técnica ya»): la fase 0 técnica empieza ya; el asistente con LLM y las cuotas, después
  del freemium. Sin texto en los eventos `ia.*` e informes con IA de FI-20 B con la clave de David (D-173 A).

## 2. Los tres modos

| | MANUAL | HYBRID | AUTONOMOUS (AI MODE) |
|---|---|---|---|
| Quién hace el trabajo | El usuario | El usuario, con sugerencias y pasos hechos por la IA a petición | La IA, con un plan que el usuario aprueba |
| Qué se ve | Nada de IA | Asistente (oculto / a demanda / proactivo) + panel IA | Panel IA + Control Center + tareas |
| Sin clave | Igual | Plantillas: bienvenida, Ctrl+K, recetas, `workspace_context` | Plantillas: planes de recetas |
| Con clave (BYOK) | Igual | + preguntas en lenguaje natural | + planes en lenguaje natural |
| FREE | Sí | Sí | Sí, con menos autonomía (AS-09) |
| PAID | Sí | Sí | Sí |

Detalle de interfaz en `19_AI_CONVERSATION_INTERFACE.md`; modelo comercial en `19_AI_COMMERCIAL_MODEL.md`.

## 3. Arquitectura: 12 componentes como módulos de un paquete

Un paquete `ai_system/` en el escritorio (sin Qt salvo `ai_system/ui/`), sobre piezas que ya existen.

| Componente | Documento | Se apoya en (EXISTING) |
|---|---|---|
| Tool & Action Engine | `19_AI_TOOL_ACTION_ENGINE.md` | `actions/registry.py`, `actions/bind.py`, `*_actions.py` + `RecipeHistory`, `workspaces/gate` |
| Approval Engine | `19_AI_APPROVAL_ENGINE.md` | `academy/runner` (CONFIRM, `needs_warning`), `collab.policy.decide` |
| Orchestrator (planes) | `19_AI_ORCHESTRATOR.md` | `academy/recipe` (pasos declarativos, `plan`, `effective_kind`) |
| Agent Runtime | `19_AI_AGENT_RUNTIME.md` | `academy/runner.Runner` (estados, puntos de control, deshacer) |
| Task Manager | `19_AI_TASK_MANAGER.md` | `ai_core/jobs` (cola en hilos) |
| Context Engine | `19_AI_CONTEXT_ENGINE.md` | `workspace_context`, `shell_open.current_ref`, LIBRARY, `entitlements` |
| Provider Connectors | `19_AI_PROVIDER_CONNECTORS.md` | `ai_core/vectorize/provider.py` (patrón), `net.py`, `storage/secrets` |
| Model Registry y Router | `19_AI_MODEL_REGISTRY.md` | `app_settings.MODELS` (modelos locales) |
| Usage Manager | `19_AI_USAGE_MANAGER.md` | — (MISSING); eventos para INSIGHTS del 18 |
| Security | `19_AI_SECURITY_SPECIFICATION.md` | `storage/secrets.SecretFile` (DPAPI), `ai_core/vectorize/sanitize` |
| Data Model | `19_AI_DATA_MODEL.md` | SQLite local como `colab.db` e `historial.db` |
| Conversation Interface | `19_AI_CONVERSATION_INTERFACE.md` | bienvenida, `MenuStrip`, `fold_panel`, `NoticeBar`, Ajustes «IA y modelos» |

Contratos de Python entre módulos: `19_AI_API_CONTRACTS.md`. Proveedores verificados: `19_AI_PROVIDER_COMPATIBILITY_MATRIX.md`.

**Sin backend nuevo en la v1.** Solo necesitarían servidor los créditos (AS-03) y las aprobaciones de terceros
(COLLABORATION, BLOCKED por IDENTITY y Cloud).

## 4. Cómo trabaja una petición (AUTONOMOUS, con clave)

1. El usuario escribe en el panel IA: «prepara este diseño para DTF en A3».
2. Context Engine junta lo autorizado: entorno, archivo elegido (resumen, no la imagen), licencia, herramientas
   permitidas.
3. El conector manda **texto** (petición + contexto + 20–60 herramientas) al proveedor elegido por el Router.
4. El modelo devuelve un plan (receta extendida, `origin="ai"`, sin revisar).
5. Approval Engine clasifica cada paso (CONSULT/EXECUTE/CONFIRM). El usuario ve el plan y lo aprueba.
6. Agent Runtime ejecuta paso a paso por el Tool Engine (derecho → permitida → parámetros → aprobación → punto de
   control → ejecutar → resultado → auditoría).
7. Task Manager guarda el estado; si se cierra PhootFlow, queda en pausa.
8. Usage Manager anota tokens y coste estimado; Control Center lo muestra.
9. «Deshacer la tarea» vuelve a los puntos de control; «Guardar como receta» la deja en Academy.

Sin clave, los pasos 3–4 los hace el intérprete de plantillas.

## 5. Relación con los prompts 17 y 18 (sin duplicar)

- **17 (AI TO PRODUCTION, D-103…D-123):** sus operaciones (`ai_core/production/`, `actions/production.py`) son
  **herramientas** del Tool Engine; no se duplican motores. D-106 (sin generativa en producción) y D-112
  (procedencia) se mantienen. D-116 queda resuelta: el 19 es la «decisión aparte» del LLM y las plantillas siguen
  como modo sin conexión.
- **18 (FREEMIUM/INSIGHTS, D-135…D-158):** FREE incluye los tres modos (FI-02, FI-05); los workspaces solo sobre
  PAID (FI-06) también para la IA; eventos `ia.*` y la IA de informes (FI-20) en AS-15; el envío de INSIGHTS va
  después del freemium (FI-24).

## 6. Criterios de aceptación del §21

| Criterio | Dónde se demuestra |
|---|---|
| Los tres modos son posibles | §2; `19_AI_CONVERSATION_INTERFACE.md` §1–3; funcionan sin clave |
| Disponibles en FREE y PAID | §2; `19_AI_COMMERCIAL_MODEL.md` (se limita autonomía, no modos) |
| Se pueden integrar varios proveedores | `19_AI_PROVIDER_CONNECTORS.md` (protocolo `Connector`); matriz verificada |
| Los proveedores no dependen de cada entorno | Un solo Tool Engine sobre el registro común; los entornos no conocen proveedores |
| La IA usa herramientas reales | `19_AI_TOOL_ACTION_ENGINE.md`: acciones del registro con sus funciones |
| Se respetan permisos | Puertas del Tool Engine: `gate`, `entitlements`, `collab.policy`, privacidad de LIBRARY |
| La IA planifica | `19_AI_ORCHESTRATOR.md` (planes = recetas extendidas) |
| Ejecuta tareas asíncronas | `19_AI_TASK_MANAGER.md`, `19_AI_AGENT_RUNTIME.md` (con PhootFlow abierto, AS-16) |
| El usuario supervisa | Control Center, panel IA, estados de tarea |
| Hay aprobaciones | `19_AI_APPROVAL_ENGINE.md` |
| Las acciones quedan registradas | `ai_audit` con cadena de huellas (`19_AI_DATA_MODEL.md`) |
| El consumo se controla | `19_AI_USAGE_MANAGER.md` (medida, avisos, límites del usuario) |
| Proveedores sustituibles | Tipos neutros `ChatRequest`/`ChatResult`; Router; plantillas de respaldo |
| Respeta IDENTITY y COLLABORATION | Sin usuarios ni permisos propios; compartir/aprobar = COLLABORATION (BLOCKED por IDENTITY) |
| No duplica AI TO PRODUCTION | §5 |
| Se integra con INSIGHTS | `19_AI_USAGE_MANAGER.md` §6, AS-15 |
| Sin arquitectura paralela de usuarios, permisos o licencias | Se usan `entitlements`, `derechos`, `collab.roles`; las cuotas van en la composición existente (AS-10) |

## 7. Lo que no se puede afirmar todavía

- Cifras de coste y de cuotas: sin medir (AS-09).
- Interpretación jurídica de BYOK y del uso de datos de clientes con proveedores: UNVERIFIED, revisión con D-90.
- Derechos sobre las imágenes de los personajes generadas con IA: UNVERIFIED (AS-12).
- MCP de Gemini y cláusulas explícitas de BYOK: UNVERIFIED (matriz).
- Las APIs cambian: la matriz se vuelve a verificar al empezar la fase 4.

## 8. Índice de documentos

1. `19_PHOOTFLOW_AI_SYSTEM.md` — este documento
2. `19_AI_SYSTEM_AUDIT.md` — auditoría contra el código
3. `19_AI_COMMERCIAL_MODEL.md` — licencia, BYOK, FREE/PAID, suscripción
4. `19_AI_TOOL_ACTION_ENGINE.md`
5. `19_AI_APPROVAL_ENGINE.md`
6. `19_AI_ORCHESTRATOR.md`
7. `19_AI_AGENT_RUNTIME.md`
8. `19_AI_TASK_MANAGER.md`
9. `19_AI_CONTEXT_ENGINE.md`
10. `19_AI_PROVIDER_CONNECTORS.md`
11. `19_AI_PROVIDER_COMPATIBILITY_MATRIX.md`
12. `19_AI_MODEL_REGISTRY.md`
13. `19_AI_USAGE_MANAGER.md`
14. `19_AI_SECURITY_SPECIFICATION.md`
15. `19_AI_DATA_MODEL.md`
16. `19_AI_API_CONTRACTS.md`
17. `19_AI_CONVERSATION_INTERFACE.md` — modos, panel, Control Center y asistente visual (ADDENDUM)
18. `19_AI_TECHNICAL_DECISIONS.md` — AS-01…AS-21 = D-159…D-179
19. `19_AI_IMPLEMENTATION_ROADMAP.md`
