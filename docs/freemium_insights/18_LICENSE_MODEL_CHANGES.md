# 18 · Cambios en el modelo de licencias

Estado: **aprobado por David el 22/12/2026, sin implementar**. Nada de esto está escrito ni aplicado. Describe qué
cambia con FI-01, FI-02, FI-03, FI-04 (opción B), FI-06 y FI-09. Las alternativas están en `18_TECHNICAL_DECISIONS.md`. El dueño de
`derechos.py`, `derechos.ts` y `servidor_licencias/migraciones/` sigue siendo la sesión del modelo comercial
(`modelo_comercial.md` §6). Este documento le sirve de especificación.

## 1. Lo que no se toca

- `003_catalogo.sql` y `003_catalogo_down.sql` (aplicadas en producción), y la tabla `ajustes`.
- La forma de `resolve(licencia, contrataciones, concesiones, catalogo, ahora)` y lo que devuelve.
- El formato del token v2, su firma Ed25519 y la verificación en Python puro.
- La composición v1 de cada producto: pasa a ser la **PAID v1** sin cambiar sus derechos (las contrataciones `legado`
  siguen apuntando a ella).

## 2. Migración nueva (número a asignar; propuesta `011_freemium.sql` + `_down`)

La numeración de ID-14 llega a `010_admin`. El número exacto lo fija quien escriba primero; la migración es
idempotente y solo se aplica con el sí de David.

```sql
-- Modalidad de lo que concede un producto. Las filas de antes (v1) son 'paid': nada cambia para ellas.
alter table public.composiciones
    add column if not exists modalidad text not null default 'paid'
        check (modalidad in ('free', 'paid'));
-- La versión vigente se cuenta por (producto, modalidad). La restricción unique (producto, version) de la 003
-- obliga a numerar las versiones free a partir de la última paid (p. ej. PF-PHO free = versión 2). Ver §2.1.

alter table public.planes
    add column if not exists modalidad text not null default 'paid'
        check (modalidad in ('free', 'paid'));
-- Plan «Gratis» por familia: periodo 'perpetuo', precio_cent 0, modalidad 'free', sin stripe_price.

-- contrataciones.origen no se toca (check de la 003): la alta gratuita usa 'web' con motivo 'registro' (§2.2).
```

Siembra:
- una composición FREE por familia (los entornos de la tabla de `18_FREEMIUM_ARCHITECTURE.md` §2.2, más las
  funciones si se aprueba FI-05);
- un plan «Gratis» por familia.

### 2.1 Por qué numerar las versiones y no cambiar la restricción

`composiciones` tiene `unique (producto, version)` y una clave foránea `(composicion_id, producto)` desde
`contrataciones`. Quitar la `unique` y crear `unique (producto, modalidad, version)` obliga a hacer `alter` sobre
restricciones de la 003. Es posible, pero toca lo que está en producción. La opción mínima es que la FREE de PF-PHO
sea la versión 2 con `modalidad = 'free'`, y que `current_composition` pase a elegir la versión más alta **de su
modalidad**. Lo decide la sesión del modelo comercial al escribir la migración. Las dos formas dan lo mismo a
`resolve`.

### 2.2 `origen` de la contratación

La 003 limita `origen` a `manual, legado, stripe, google_play, app_store, web`. Para no tocar su `check`, la alta
gratuita puede usar `web` (lo mismo que hace `licencias_web.md` §5.3 con `licencias.origen`) y llevar
`motivo = 'registro'`. **Recomendación: usar `web` + motivo.** Así no se toca la restricción.

## 3. `derechos.py` y `derechos.ts` (con paridad)

1. `CATALOGO_V1` no se edita. Se añade `CATALOGO_FREEMIUM` (o se versiona el catálogo) con las composiciones FREE
   y la marca `modalidad` en cada una. `catalog_v1()` sigue igual para las pruebas existentes.
2. `current_composition(catalogo, producto, modalidad="paid")`: la versión más alta **de esa modalidad**.
3. `resolve`: **un solo cambio**, el apoyo de un workspace añadido. Hoy, cualquier contratación principal vigente de
   un producto compatible lo apoya. Con FI-06, solo apoyan las de modalidad `paid`:
   ```
   principales = [(c, v, g) for ... if cat != WORKSPACE]
   apoyo = [pv for pc, pv, _ , mod in principales if pc["producto"] in compat and mod == "paid"]
   ```
   Un workspace contratado sobre una familia que solo está en FREE queda `latente`, como hoy cuando falta el producto.
4. `workspace_offer` → `{producto: "opcional" | "incluido"}` solo sobre PAID; la ficha del catálogo lo dice así.
5. `redundantes`: un FREE de una familia cuyo PAID ya está vigente sale como redundante (sin efecto: no se cobra).
   `sugerir_complete` solo mira PAID.
6. Nueva salida informativa `modalidades: {producto: "free" | "paid"}`, que va en el token junto a `productos`
   («Tu licencia» e INSIGHTS, FI-21). Nunca autoriza nada.
7. `needs_update(derechos, version)` sin cambios: un FREE de una familia no da los 7 entornos, así que las apps
   anteriores a 0.12.3 reciben 426 `actualizar`. PF-ALL FREE sí los da todos y valdría en una app antigua, que es lo
   correcto porque no abre workspaces (esas versiones no los tienen).

Pruebas nuevas (en `tests/test_derechos.py`, misma tabla de casos para Python y Node):
- FREE da solo sus entornos;
- FREE + PAID de otra familia une los dos;
- workspace añadido sobre FREE queda latente;
- workspace sobre PAID abre;
- la prueba de PAID sobre FREE vence y deja el FREE;
- `legado` sigue siendo PF-ALL PAID;
- `modalidades` en la salida.

## 4. Función `licencias` (TypeScript)

- Lee `composiciones.modalidad` al cargar el catálogo.
- Token v2: añade `modalidades` (información). Las apps actuales ignoran las claves que no conocen
  (`license.evaluate` solo lee `derechos` y `productos`).
- **`hasta` por modalidad (FI-04):** hoy `hasta = emitido + dias_offline × 86400`, con `dias_offline` de la
  licencia (7 por defecto, y 7 con cuenta, D-83). Para una licencia que solo tiene FREE: 30 días (FI-04 B, aprobada). Sale de
  `licencias.dias_offline` al crearla (no hace falta columna nueva). Una contratación PAID nueva lo baja a 7 por la
  función SQL de pago.
- Acción con cuenta (`licencias_web.md` §6): sin cambios de forma. Si la cuenta no tiene licencia, ofrece «Elegir
  tu familia gratuita» (además de la prueba de PAID).

## 5. `license.py` y `entitlements.py`

| Cambio | Dónde | Por qué |
|---|---|---|
| Frecuencia de `watch` según la modalidad (FREE: al arrancar + 1 vez al día; PAID: cada 6 h como hoy) | `license.watch(window, hours)` lo llama `main()`; la hora sale de `Estado.modalidades` | coste (FI-04) |
| `Estado.modalidades` (de `t.get("modalidades")`) | `license.Estado`, `evaluate` | «Tu licencia», INSIGHTS |
| Mensaje sin licencia: «Empieza gratis o escribe tu clave» con «Iniciar sesión con PhootFlow» (IDENTITY) | `_dialog_classes`, `ensure` | puerta de entrada al FREE |
| `sin_productos` ya no ocurre con FREE vigente; si la cuenta no tiene ninguna, ofrece elegir familia | `evaluate` | — |
| `Entitlements.modality(producto)` (información) | `entitlements.py` | Ajustes › Cuenta y licencia, Espacios |
| `offered_by(code)` distingue «incluido en X PAID» y «se añade a X PAID» | `entitlements.py`, `workspaces/gate.short_offer` | mensajes claros (§4 de monetización) |

Nada de esto cambia la puerta: se sigue preguntando por `environment.*` y `workspace.*` (nunca por la modalidad ni
por el producto).

## 6. Administración

- `admin_licencias_comercial.py` y su ventana: el panel «Contratación» muestra la modalidad; «Añadir producto» deja
  elegir FREE o PAID; «Pasar a COMPLETE» se ofrece sobre PAID.
- Backoffice web (D-93, cuando exista): las mismas acciones más «Cambiar de familia gratuita» con motivo.
- `historial` registra el cambio de familia y el paso de FREE a PAID como cualquier otra contratación.

## 7. Lo que se descarta

- **Cinco productos FREE nuevos (`PF-PHO-FREE`…):** duplican catálogo, compatibilidades y avisos de redundancia, y el
  prompt pide expresamente no crearlos. Es la opción B de FI-01.
- **Tabla o servicio aparte para el plan gratuito:** sería un segundo sistema de licencias.
- **Dar el FREE con concesiones:** las concesiones son para cortesías, legado y pruebas. Usarlas como producto
  esconde la familia elegida y no deja ofrecer PAID «de la misma familia». Es la opción C de FI-01.
- **Un derecho para LIBRARY o ACADEMY:** nunca se condicionan.
