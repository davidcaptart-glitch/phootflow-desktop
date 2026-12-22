# 18 · Hoja de ruta (fases 1–8)

Estado: **propuesta**. Ninguna fase autoriza implementar: cada una necesita el sí de David (y las decisiones FI que
cita). Sigue en vigor la regla de terminar antes los 7 módulos y LIBRARY (FI-24). Dueños: LICENSING = sesión del
modelo comercial (`derechos.py`, migraciones); IDENTITY y COLLABORATION, las suyas; INSIGHTS, una sesión nueva.

## Dependencias

```
F1 Auditoría (hecha) ──► F2 Freemium (diseño de catálogo) ──► F3 Monetización de workspaces ─┐
                               │  BLOCKED por IDENTITY 004 + licencias web L2 (tienda, cuenta)  │
F4 Consentimiento ──► F5 Telemetría (local → envío; FI-23 B) ───► F6 Panel ──► F7 Informes   │
                                         │                          ▲ backoffice D-93 (L3)     │
                                         └──────────────► F8 Rollout ◄──────────────────────────┘
```

| Fase | Qué | Depende de | Dueño | Prioridad |
|---|---|---|---|---|
| F1 | Auditoría y estos 14 documentos | — | esta sesión | hecha |
| F2 | Freemium: migración `011_freemium`, `resolve` con modalidad y paridad, token `modalidades`, `license.py` (FREE: `watch` diario, «Empieza gratis»), acciones `gratis_*` de `tienda`, administración | FI-01…FI-06, FI-09, FI-10; **IDENTITY 004 + 005**, **L2** | LICENSING | alta (tras los módulos) |
| F3 | Workspaces: cinco estados en `gate`, `shell_spaces` y `view_kit`; enlaces a Ajustes y a «Ver planes»; Ajustes › Cuenta y licencia con familia y modalidad; «Me interesa» local | FI-07, FI-08, FI-11 | Shell/estilo + LICENSING | alta |
| F4 | Consentimiento: `insights/permisos`, diálogo, tarjeta en Ajustes › Privacidad (sustituye a la casilla «Próximamente» de errores, junto con esa sesión), evidencia local | FI-12…FI-15, FI-18 | INSIGHTS | media |
| F5a | SDK local: `insights/` (catálogo, filtro, resumen diario, cola), enganches en `Shell.switch`, `actions/bind.bind` (envolver), anfitriones de teclas, `export_visible`, `ai_core/jobs`, `gate`, ACADEMY; «Qué se envía exactamente». **Sin red** | F4, FI-16 | INSIGHTS | media |
| F5b | Envío: función `insights`, migración `0xx_insights`, `ingerir`/`consentir`/`olvidar`/`exportar`, `pg_cron` de purga | F5a, FI-17; texto de información, política y registro de actividades (FI-23 B: la revisión del asesor y la EIPD, después) | INSIGHTS | media |
| F6 | Panel: módulo `insights` de la función `admin` y sección en `apps/admin` (o pestaña provisional) | F5b, FI-19; backoffice (L3) | INSIGHTS + backoffice | baja |
| F7 | Informes: reglas R1–R9 y vista; la lectura con IA (FI-20 B, contrato en `18_AUTOMATED_PRODUCT_INSIGHTS.md` §3) cuando el PROMPT 19 la habilite | F6, FI-20 | INSIGHTS | baja |
| F8 | Rollout (`18_MIGRATION_AND_ROLLOUT_PLAN.md`) | F2, F3, (F5b si se quiere medir el lanzamiento) | coordinación | — |

## Criterios de aceptación

**F2 Freemium**
- `tests/test_derechos.py` con los casos nuevos (FREE, FREE + PAID, workspace latente sobre FREE, prueba de PAID que
  vence y deja FREE, legado como PAID, `modalidades`), en verde en Python y en Node con paridad.
- La migración es idempotente y tiene `_down`. Probada en `phootflow-pruebas` (D-82) y nunca en producción sin el sí
  de David. La 003 y `ajustes` sin tocar (lo comprueba el diff).
- Selftest: arranque con un token FREE de cada familia (entornos correctos, LIBRARY y ACADEMY abiertos, ningún
  workspace), con PAID y con v1 (todo, como hoy).
- Una app 0.12.2 con FREE de una familia recibe 426 `actualizar`.

**F3 Workspaces**
- Los cinco estados con su texto y su enlace. Ningún entorno principal con candado ni la palabra «pago».
- Cada aviso tiene «Cambiar en Ajustes ›» y lleva a la clave resaltada (`settings_link.open_settings`).
- Textos por `SL.tr()`; colores de `theme.py`.
- Pruebas en `tests/test_workspaces.py` y en las de `shell_spaces`.

**F4 + F5a Consentimiento y SDK local**
- Sin permiso no se crea nada en disco (salvo `permisos.json` si la persona respondió).
- Una prueba con rutas, correos, textos largos, nombres de clientes y búsquedas sintéticas comprueba que el filtro
  descarta todos esos eventos y que nada de eso llega al resumen.
- `emit` < 5 µs de media, sin bloqueos. El resumen se guarda en un hilo. El selftest no escribe INSIGHTS
  (`PHOOTFLOW_SELFTEST`).
- Todas las acciones del registro de cada entorno pasan por el enganche, por cualquier vía. Prueba: recorrer el
  registro y disparar cada vía.
- `insights/` no importa `license`, `collab` ni `errores` (prueba de importaciones).

**F5b Envío**
- Texto del diálogo y política de privacidad publicados y entrada en el registro de actividades (FI-23 B). La
  revisión del asesor y la EIPD, después y cuanto antes. ⚠ Riesgo RGPD aceptado por David.
- Función con pruebas de formato, duplicado, permiso, retirada, tamaño, catálogo antiguo y campos prohibidos.
- Tope de coste: el esquema no pasa de 100 MB con 10.000 instalaciones simuladas durante 25 meses (prueba de carga
  en `phootflow-pruebas`, con el gasto preguntado antes, D-61).
- «Borrar mis datos» deja sin filas de ese id las tablas con id.

**F6 Panel**
- Umbral de 10 en todas las consultas (prueba: ninguna función `admin_*` devuelve celdas < 10).
- Cobertura visible en cada vista.
- Solo `owner` y `producto` ven INSIGHTS. Auditoría de exportaciones y de `olvidar`.

**F7 Informes**
- Cada hallazgo tiene las cuatro partes, su n y su fuente. Ninguno sale con n < 10 o con cobertura < 20 %.
- Revisión manual de 4 semanas de informes antes de darlos por buenos.

## Riesgos

| Riesgo | Fase | Mitigación |
|---|---|---|
| IDENTITY o L2 se retrasan | F2 | F3–F5a no dependen de ellas; el freemium espera |
| El enganche de acciones no cubre todo (teclas de anfitrión, Events con tuplas) | F5a | Lista de cobertura en el panel (§2 del panel); prueba que recorre el registro |
| Un enganche envía datos privados por error | F5a/b | Lista blanca en `emit` y en la función; contadores de rechazos visibles en el panel; revisión de cada evento nuevo |
| Supabase Free se llena (licencias + errores + INSIGHTS) | F5b | FI-04, resumen en el cliente, topes en `config`; salto a Pro ya decidido (D-70) |
| Poca gente comparte y los datos no son representativos | F6/F7 | Cobertura visible; R9; no decidir con menos de un umbral |
| Se lee el interés como demanda | F6/F7 | Etiquetas obligatorias; ventas solo de LICENSING |
| Cambios legales o la revisión pide más | F5b | El envío es la última pieza; todo lo anterior funciona en local |
| Sesiones que tocan los mismos archivos (`app.py`, `app_settings_ui.py`, `derechos.py`) | todas | Un dueño por archivo; enganches de una línea; `tools/commit_sesion.sh` |
