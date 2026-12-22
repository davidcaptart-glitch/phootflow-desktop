# 19 · Modelo comercial de PHOOTFLOW AI

Estado: **PROPOSED**. Nada de esto existe en código ni en Supabase. Las cifras de límites y precios **no se fijan
aquí**: las decide David con los costes medidos (prompt §6, D-84). Decisiones abiertas: D-161, D-167, D-168, D-176
(`19_AI_TECHNICAL_DECISIONS.md`).

## 1. Tres cosas distintas que no se mezclan (prompt §5.3)

| Concepto | Qué es | Dónde vive hoy | Qué propone el 19 |
|---|---|---|---|
| **Licencia PHOOTFLOW** | Acceso a familias (PF-*), entornos y workspaces | `derechos.CATALOGO_V1`, migración 003, `entitlements`, `workspaces/gate.py` (EXISTING) | Nada nuevo. La IA **hereda** exactamente la puerta del usuario (§4) |
| **PHOOTFLOW AI** | Capacidades de orquestación: cuántas tareas en segundo plano, cuántos pasos por plan, cuántas tareas a la vez, aprobaciones avanzadas | No existe (MISSING) | **Cuotas** en la composición del producto que ya existe (`cuotas` de la 003 / D-12 / D-53), no un producto paralelo |
| **AI Consumption** | Lo que cuesta llamar a un modelo externo | No existe (MISSING) | BYOK: lo paga el usuario a su proveedor. Créditos de PhootFlow: **solo si David decide D-161** |

Regla: **ninguna licencia nueva**. Un plan de PhootFlow AI, si llega a existir, será una fila más de `planes` o una
contratación más sobre el catálogo de la 003 (como decidió FI-01 para FREE/PAID), y los créditos un saldo de la
organización (D-52: organización personal implícita), nunca una tabla de usuarios o de licencias aparte.

## 2. Los tres modos en FREE y en PAID (prompt §6, obligatorio)

Los tres modos existen siempre. Lo que cambia es **cuánto** y **con qué autonomía**, nunca si el modo existe.

| Capacidad | FREE | PAID | Cómo se mide / limita |
|---|---|---|---|
| MANUAL | Sí | Sí | — |
| HYBRID con plantillas (sin LLM, D-116) | Sí, sin límite | Sí | Corre en local: no nos cuesta nada |
| HYBRID con LLM (BYOK) | Sí | Sí | El coste es del usuario; PhootFlow solo pone su **tope de gasto** (§5) |
| AI MODE con plantillas/recetas | Sí | Sí | Local |
| AI MODE con LLM (BYOK) | Sí, con cuota de orquestación | Sí, cuota ampliada | Cuota `ai.plan_steps`, `ai.parallel_tasks`, `ai.background_tasks` (nombres propuestos) |
| Tareas en segundo plano | Limitadas (p. ej. 1 a la vez) | Varias | Cuota; **cifras pendientes** |
| Coordinación de tareas | Plan lineal | Dependencias, subtareas en paralelo | Capacidad del Orchestrator según cuota |
| Seguimiento de aprobaciones | Las del propio usuario | + aprobaciones de COLLABORATION (cliente, equipo) | Depende de que exista COLLABORATION Cloud |
| Conectores externos | Sí (BYOK) | Sí | — |
| Créditos incluidos de PhootFlow | No (sin D-161) | Según plan (sin D-161: no) | Saldo de la organización |
| Workspaces de pago | **No**, ni con la IA | Según su licencia | `workspaces/gate.py`, FI-06 (D-140) |

«No fijes límites numéricos sin analizar los costes» (prompt §6): con BYOK el coste de los modelos no es nuestro, así
que en FREE **no hay motivo económico para limitar las consultas**; lo único que nos cuesta algo es lo que pase por
nuestro servidor (nada en la v1, D-160). Por eso la propuesta limita **autonomía** (cuotas de orquestación), no
consultas. Si David quiere limitar consultas en FREE por posicionamiento, es una decisión comercial (D-167).

## 3. BYOK — trae tu clave (prompt §5.1)

- El usuario pega su clave de OpenAI, Anthropic o Google en **Ajustes › «IA y modelos»** (sección `ai` que ya
  existe en `app_settings.py:22-45`; hoy solo lista los modelos locales; ver `19_AI_CONVERSATION_INTERFACE.md` §7).
- Se guarda cifrada con **DPAPI** del usuario de Windows (`storage/secrets.py`, `SecretFile`: EXISTING, ya lo usa el
  permiso de Drive). Nunca en texto plano, nunca en `QSettings`, nunca en el repositorio, nunca en INSIGHTS ni en el
  registro de errores. Detalle en `19_AI_SECURITY_SPECIFICATION.md` §3.
- Las llamadas salen **del programa del usuario directamente al proveedor** (D-160). PhootFlow no ve la clave ni el
  contenido. Coherente con la regla 0 (D-49) y con D-105 («la nube, más adelante, solo opcional con la cuenta y la
  clave del usuario, nunca por PhootFlow Cloud»).
- Claves de organización (una clave compartida por el equipo) requieren Cloud: **más adelante** (D-177).
- Factura: el proveedor al usuario. PhootFlow enseña el consumo **estimado** con los datos de uso que devuelve cada
  API (`19_AI_USAGE_MANAGER.md`) y un tope local de gasto configurable.

## 4. La IA respeta las mismas reglas comerciales que el usuario (prompt §6, §17)

- Toda herramienta que la IA llama pasa por la **misma puerta** que el usuario: `Shell.switch` →
  `workspaces/gate.target_access(target, ent)` (EXISTING). Si el usuario no puede entrar en DTF PRODUCTION, la IA
  tampoco; el Orchestrator ni siquiera ofrece ese destino en el plan (lo marca como «bloqueado» con el motivo y la
  oferta del catálogo, como ya hace `workspace_context` con `missed`).
- FREE usa la IA en los 7 entornos (FI-02 / FI-05) y nunca en un workspace de pago (FI-06).
- Los derechos de función (`ai.enhance`, `ai.vectorization`, `production.preflight`) viajan en el token y **no se
  comprueban en la app** (D-118 / AP-16). El 19 no cambia eso: las cuotas de orquestación serían lo primero que la
  app sí comprueba en local (D-168).

## 5. Control de gasto con BYOK

Aunque pague el proveedor, el usuario no debe llevarse sustos:

- **Tope por tarea** (por defecto: preguntar antes de seguir si una tarea supera el coste estimado mostrado al
  aprobar el plan).
- **Tope diario y mensual** propio de PhootFlow, en euros estimados, con aviso al 80 % y parada al 100 %
  (`19_AI_USAGE_MANAGER.md` §4). Son estimaciones: el proveedor manda (su panel de uso y sus límites de proyecto).
- Las operaciones con coste se marcan «con coste» en el plan y pasan por CONFIRM si superan el umbral
  (`19_AI_APPROVAL_ENGINE.md`).

## 6. PHOOTFLOW AI SUBSCRIPTION (prompt §5.2) — solo diseño

**No recomendada para la v1** (D-161). Motivos:

1. Requiere que PhootFlow pague a los proveedores y revenda acceso: un **proxy** propio (Edge Function) por el que
   pasarían las peticiones. Con imágenes, ese proxy tocaría archivos de clientes, en contra de la regla 0 (D-49) y de
   D-105, salvo que solo pase texto.
2. Sin costes medidos no se pueden poner precios (D-84) ni créditos.
3. Los términos de reventa de cada proveedor están **UNVERIFIED** (`19_AI_PROVIDER_COMPATIBILITY_MATRIX.md` §6).

Si David la quiere más adelante, el diseño ya cabe:

- `ai_credit_ledger` (libro de movimientos por organización, solo añadir) y `ai_quota` en la composición, ambos en el
  proyecto de Supabase del plano de control (D-54), región Fráncfort (D-55), con el tope de gasto de Supabase (D-56).
- Unidades: **créditos de PhootFlow**, no tokens (cada proveedor factura distinto: tokens, imágenes, segundos de
  vídeo). Tabla de conversión versionada por modelo (`19_AI_MODEL_REGISTRY.md` §5).
- Política de uso razonable y límites diarios/mensuales por organización.
- Nunca «ilimitado» sin costes calculados (prompt §5.2).

## 7. Integración con FREEMIUM (prompt 18)

- FREE/PAID = `modalidad` en `composiciones` y `planes` (FI-01). Las cuotas de PhootFlow AI se declaran ahí por
  modalidad; `derechos.resolve` las devuelve como cualquier otra cuota (paridad Python ↔ `derechos.ts`).
- La prueba de 14 días de PAID (D-143) incluye las cuotas PAID de PhootFlow AI.
- INSIGHTS mide uso de IA solo con consentimiento y en lote diario (FI-12…FI-16); ver
  `19_AI_USAGE_MANAGER.md` §6.

## 8. Lo que no se promete

- Ningún precio, ni créditos, ni límites numéricos.
- Ningún modelo «incluido» hasta D-161.
- Ninguna compatibilidad con un proveedor que no esté marcada VERIFIED en la matriz.
