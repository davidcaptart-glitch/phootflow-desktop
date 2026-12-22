# 18 · Panel privado de INSIGHTS

Estado: **propuesta**. El panel es una sección del **backoffice único** (`PhootFlow-Mobile/apps/admin`,
`admin.phootflow.com`, D-93), que todavía no existe. No se crea otra web ni otro acceso. Mientras no exista el
backoffice (FI-19), la alternativa es una pestaña de solo lectura en `admin_licencias_gui.py`, como la provisional de
errores (D-92).

## 1. Acceso y reglas comunes

- Entrar con cuenta de IDENTITY + TOTP (`aal2`); permiso `insights.ver` (`18_ANALYTICS_API_CONTRACTS.md` §2).
- **Umbral de 10 instalaciones** en toda celda, punto de gráfica o fila. Por debajo se ve «< 10» y no se puede seguir
  filtrando hasta llegar a uno.
- No hay vista por instalación: ni lista de ids, ni «usuario X hizo…». La única búsqueda por id es `olvidar`, con
  `insights.borrar`, en la pantalla de privacidad.
- Filtros globales: periodo (7/30/90 días, 12 meses, personalizado), comparar con el periodo anterior, versión,
  familia, modalidad, canal (`exe`/`source`), entorno, workspace.
- Cada gráfica dice **de qué fuente sale** y **qué cubre** («solo equipos que comparten Uso: 38 % de los activos
  estimados»; «herramientas: medidas en Ctrl+K, menús y teclas de GRAPHICS, VECTOR…; EVENTS parcial»).
- Todo número es **instalaciones**, no personas.
- Exportar CSV con `insights.exportar`, con el mismo umbral.
- Interfaz en español por `tr()`, con los colores de los tokens comunes (`docs/estilo_comun.md`), preparada para
  inglés y tema claro.

## 2. Cobertura (cabecera fija)

Antes que cualquier cifra, el panel enseña:
- equipos que comparten cada categoría;
- versión del catálogo y desde cuándo se mide cada evento;
- sitios aún sin instrumentar (de `insights.config`, lista mantenida a mano).

Sin esto, un uso bajo se confundiría con «no medido».

## 3. OVERVIEW

| Tarjeta / gráfica | Fuente |
|---|---|
| Altas (cuentas nuevas) por día, familia y modalidad | LICENSING agregado (`insights.altas`) |
| Activos (DAU/WAU/MAU) y DAU/MAU | `instalaciones_mes` |
| Crecimiento (activos y altas frente al periodo anterior) | las dos anteriores |
| Retención D1/D7/D30 por cohorte mensual | `instalaciones_mes` |
| Reparto por familia y Free/Paid (instalaciones activas) | `instalaciones_mes.familia/modalidad` |
| Licencias de pago y conversiones (cuando exista la venta) | LICENSING agregado |

## 4. ENVIRONMENT ANALYTICS

- Ranking de los 7 entornos + LIBRARY + ACADEMY: instalaciones que entran, entradas, tiempo (tramos).
- Evolución por semana (líneas), comparativa por familia y modalidad.
- Matriz de transiciones entre entornos (`entorno.entrar.desde`).
- Denegaciones de entorno en FREE (`otra_familia`): cuánta gente choca con la frontera de su familia.

## 5. FEATURE ANALYTICS

- Ranking de acciones por entorno (instalaciones y veces), con éxito, fallo y cancelación.
- Menos usadas: acciones del registro que **existen** y tienen menos de N instalaciones en 90 días. Se cruza con
  `actions/registry.py` para listar también las de cero (las ids del registro que no aparecen).
- Vía (atajo, menú, paleta, receta): qué se descubre por Ctrl+K.
- Deshacer tras una acción y repeticiones seguidas (candidatas a simplificar).
- Ctrl+K sin resultado: veces y largo de la búsqueda (nunca el texto).
- Trabajos de IA: tipo, éxito, tiempo y fallos de descarga de modelos.

## 6. USER JOURNEYS

- N-gramas más frecuentes (de 2 a 4 pasos) con filtros, y «desde aquí, qué sigue» (árbol de Sankey sobre n-gramas,
  con el aviso de que no son recorridos completos).
- Embudos del catálogo con la caída por paso (`embudos_dia`).
- Sesiones de un entorno frente a las de varios.

## 7. PERFORMANCE

- Arranque p50/p90 por versión y canal.
- Exportar e IA: tiempo por formato y por tramo de tamaño.
- Fallos por acción (de `rendimiento.fallo`) junto a los grupos del registro de errores (enlace a la sección
  «Errores», que es de otra sesión; no se mezclan las tablas).
- Comparar dos versiones: «0.13.1 frente a 0.13.0».

## 8. PRODUCT OPPORTUNITIES y WORKSPACE DEMAND

Dos pestañas que separan siempre **dato** y **lectura**:

| Bloque | Qué se ve | Etiqueta obligatoria |
|---|---|---|
| Funciones con mucho uso | top por instalaciones y crecimiento | dato |
| Funciones poco usadas | §5 | dato |
| Procesos con muchos pasos repetidos | n-gramas largos y frecuentes, repeticiones, deshacer | dato |
| Puntos de abandono | caídas de los embudos | dato |
| Necesidades recurrentes | Ctrl+K sin resultado (volumen), «Me interesa» en funciones de la lista | **interés** |
| Workspaces | por cada uno: fichas vistas, intentos de entrar sin derecho, búsquedas que llevan a él, «Me interesa»; y, cuando haya venta, contrataciones (LICENSING) | **interés** hasta que haya ventas; **conversión** solo con datos de LICENSING |
| Hipótesis de nuevos workspaces | lo que proponga el informe automático (§ informes) | **hipótesis** |

El panel nunca suma interés y ventas en una sola cifra de «demanda».

## 9. Informes

Pestaña «Informes»: los semanales generados (`18_AUTOMATED_PRODUCT_INSIGHTS.md`), con el estado «sin revisar /
revisado», notas y enlace a cada gráfica de la que sale cada hallazgo.

## 10. Privacidad (pestaña)

- Consentimientos por versión de texto y categoría (totales por semana: sí, cambios, retiradas).
- Rechazos del filtro por motivo (para detectar un enganche que intenta enviar lo que no debe).
- `olvidar` por id (petición por correo), auditada en `admin_auditoria`.
- Tamaño del esquema y cuotas del plan (de `insights.config` y las métricas de Supabase).
