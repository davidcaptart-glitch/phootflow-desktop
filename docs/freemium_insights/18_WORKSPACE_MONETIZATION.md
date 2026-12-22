# 18 · Monetización de los Workspaces

Estado: **propuesta**. Los workspaces son la vía principal de cobro, pero **ninguno se vende hoy** (`vendible =
false` en los 11 que tienen código). Las reglas de abajo reutilizan el catálogo de 003 sin cambiarlo. Lo nuevo es
que el apoyo de un añadido sea PAID (FI-06) y que la interfaz distinga cinco estados (FI-11).

## 1. Estado real de los 18 (comprobado con `workspaces.registry.catalog()` el 22/12/2026)

| Workspace | Estado del registro | Derecho en `GRANTS` | Entornos que exige | Incluido en (composición v1) | Añadido de (`workspace_compatibles`) |
|---|---|---|---|---|---|
| TATTOO STUDIO | development (fase 1+) | sí | graphics, vector | PF-ALL | PF-DES |
| SIGNAGE STUDIO | development (fase 2b) | sí | graphics, vector | PF-ALL | PF-DES |
| BRAND STUDIO | development (fases 1–3, 5, 6) | sí | graphics, vector | PF-ALL | PF-CRV, PF-DES |
| DTF PRODUCTION | development (fases 1–4) | sí | graphics, vector | PF-ALL | PF-DES, PF-FSH |
| ILLUSTRATION STUDIO | **planned** | no (reservado) | vector | — | — |
| ENGRAVING STUDIO | development (fases 1–3) | sí | vector | **ninguno** (pendiente de David) | **ninguno** |
| SPORTS STUDIO | development (fases 2–3) | sí | events | PF-ALL | PF-PHO |
| PRODUCT STUDIO | development (fases 1–2) | sí | studio, edits | PF-ALL | PF-PHO |
| REAL ESTATE STUDIO | development (fases 1–3) | sí | studio, edits | PF-ALL | PF-PHO |
| FOOD STUDIO | **planned** | no | studio, edits | — | — |
| CELEBRATION STUDIO | development (fases 1–2) | sí | events | PF-ALL | PF-PHO |
| NIGHTLIFE STUDIO | development (N1–N4) | sí | events, studio, edits | PF-ALL | PF-PHO |
| PORTRAIT STUDIO | development (fases 1–5) | sí | studio, edits | **PF-PHO** y PF-ALL | — |
| FOOTWEAR STUDIO | **planned** | no | graphics, vector | — | — |
| ACCESSORY STUDIO | **planned** | no | graphics, vector | — | — |
| AUTOMOTIVE STUDIO | **planned** | no | studio, edits, graphics, vector | — | — |
| INTERIOR DESIGN STUDIO | **planned** | no | graphics, vector, flow | — | — |
| JEWELRY STUDIO | **planned** | no | graphics, vector, studio | — | — |

«development» = funcional (la vista existe y se puede entrar con el derecho), sin terminar. Ninguno está en `beta` ni
en `active`. Las fases salen de `CLAUDE.md` y de sus documentos de arquitectura; no se han vuelto a medir.

## 2. Reglas (las de hoy, más la modalidad)

1. **Un workspace es un producto `WS-*` del mismo catálogo.** Su derecho `workspace.<id>.access` abre la vista; los
   entornos que exige (`requiere`) se comprueban aparte (`registry.access`).
2. **Se consigue de dos formas:**
   - *Incluido*: está en la composición PAID de una familia (PF-PHO PAID incluye PORTRAIT; PF-ALL PAID incluye 10).
   - *Añadido*: contratación `WS-*` sobre una familia **PAID** compatible vigente (FI-06). Sobre FREE queda
     `latente`, igual que hoy sin producto.
3. **FREE no incluye ningún workspace.** Es lo que dice el prompt («reservados a las modalidades de pago») y es lo
   que hace que PAID valga algo en las familias que hoy no incluyen nada (PF-DES, PF-FSH, PF-CRV).
4. **Un workspace planificado no tiene derecho ni se vende** hasta que exista su vista (regla de `catalog.py`: al
   darle código se registra con el mismo id y `product`). Se ve como «Próximamente» y puede recoger «Me interesa»
   (FI-08).
5. **Ponerlo a la venta** = `vendible = true` en una migración nueva, con el sí de David, cuando su fase lo permita.
   Este documento no propone fechas.
6. **Lo que se comparte nunca se cobra dos veces.** `resolve` ya marca `redundantes`. Si un cliente tiene PF-ALL
   PAID, la página no le ofrece un `WS-*` que ya está incluido.

### 2.1 ¿Qué gana una familia PAID que no incluye ningún workspace? (FI-07)

Con la composición de hoy, PF-DES PAID, PF-FSH PAID y PF-CRV PAID dan **lo mismo que su FREE** salvo las funciones,
que no se comprueban. Solo valen como «llave» para añadir workspaces. Tres opciones para David:

| Opción | Qué es | Efecto |
|---|---|---|
| A (recomendada **por ahora**) | Mantener las composiciones v1 como PAID y decidir lo que incluye cada PAID **con los precios** (D-84), antes de abrir la venta | No se cambia nada hasta que haya precios; no se inventan paquetes |
| B | Cada PAID incluye al menos un workspace de su oficio (p. ej. PF-DES → BRAND; PF-FSH → DTF; PF-CRV → BRAND; PF-PHO → PORTRAIT, como ya está) | PAID tiene valor propio; composición v2 de esas familias |
| C | PAID = solo la llave para añadidos; el valor está en los añadidos y en los servicios con cuota | Precio de PAID bajo o cero; parecido a vender solo workspaces |

### 2.2 ENGRAVING (bloqueado)

Está en el catálogo sin inclusión ni compatibilidad. La propuesta de su documento (PF-DES y PF-FSH opcional, PF-ALL
incluido) sigue pendiente. Con el freemium, la pregunta es la misma: queda dentro de FI-07.

## 3. Derechos que se reservan y no se crean

- `workspace.<id>.access` de los 7 planificados: solo cuando existan.
- Funciones de workspace (`workspace.tattoo.stencil`…): solo si un día se vende una parte de un workspace por
  separado. **No se propone**, porque partiría los workspaces en piezas de pago, que es justo lo que el prompt quiere
  evitar con los entornos.
- Ningún derecho por «flujo» o «workflow». Las secciones `workflows` del catálogo son navegación interna.

## 4. Estados en la interfaz (FI-11)

El prompt pide distinguir cinco estados. Hoy se ven tres (`shell_spaces.entries`: `ok`, `lock`, `soon`), y el
mensaje de bloqueo dice «no está en tu licencia» sin ningún enlace para contratar.

| Estado | Cuándo (sin Qt: `workspaces/gate.py` + `registry.state`) | Dónde se ve | Texto propuesto (por `SL.tr`) | Acción |
|---|---|---|---|---|
| **Entorno disponible** | derecho de entorno vigente | carril, Ctrl+Tab | — (normal) | — |
| **Entorno de otra familia** (solo FREE) | entorno que su familia FREE no incluye | carril en gris **sin candado de pago** | «GRAPHICS está en PHOOTFLOW DESIGN. Es gratis: puedes cambiar tu familia o usar COMPLETE gratis.» | «Cambiar de familia ›» (Ajustes › Cuenta y licencia) |
| **Workspace disponible** | funcional + derecho + entornos | Espacios, menú | «Disponible» | Entrar |
| **Workspace de pago** | funcional, sin derecho | Espacios (candado) | «TATTOO STUDIO es un espacio de pago. Viene incluido en COMPLETE y se añade a DESIGN.» | «Ver planes ›» (web) · «Cuenta y licencia ›» · «Me interesa» |
| **Aún no a la venta** | funcional, sin derecho, `vendible = false` | Espacios | «… todavía no está a la venta.» | «Me interesa» |
| **En desarrollo** | `development`/`beta` con derecho | cabecera del espacio (`view_kit`) | etiqueta «En desarrollo» junto al nombre | «Cómo va ›» (su guía de ACADEMY, si hay) |
| **No disponible todavía** | `planned` | Espacios («Próximamente»), nunca en el menú | «Próximamente» | «Me interesa» |

Reglas de texto:
- **Un entorno principal nunca lleva el candado ni la palabra «pago»** (prompt §11). En FREE, un entorno que falta
  se explica como «de otra familia, gratis».
- Todo aviso lleva su enlace a Ajustes (requisito de David): `settings_link.link(texto, "account", clave)`.
- «Me interesa» se guarda en local siempre y solo viaja a INSIGHTS con el permiso «Investigación» (FI-08,
  `18_TELEMETRY_EVENT_CATALOG.md`). No es una reserva ni una lista de espera con correo.

Piezas que cambiarían (cuando se implemente; aquí solo se especifica):
- `workspaces/gate.py`: `env_access` con la modalidad y `short_offer` con «incluido en / se añade a», más
  `state_for(target)` (los cinco estados).
- `shell_spaces`: la tarjeta con los cinco estados y sus acciones.
- `view_kit`: la etiqueta «En desarrollo».
- `app_settings_ui._build_account`: familia, modalidad y «Cambiar de familia».
- `app_settings_ui`, sección «Módulos y espacios»: el estado de cada uno.

## 5. Medir la demanda sin confundirla con interés

INSIGHTS cuenta, con permiso:
- vistas de la ficha de un workspace;
- intentos de entrar sin derecho;
- búsquedas en Ctrl+K que caen en un workspace (solo el id, nunca el texto);
- «Me interesa»;
- cuando existan las ventas, conversiones agregadas que salen de licencias y no de INSIGHTS (FI-21).

El panel las enseña **por separado** y con la etiqueta «interés» (`18_INSIGHTS_DASHBOARD_SPECIFICATION.md` §8). Nada
de esto se llama «demanda» hasta que haya ventas.
