# 18 · Contratos de API (INSIGHTS y freemium)

Estado: **propuesta**. Ninguna función de las de abajo existe. Hoy solo existe la Edge Function `licencias`
(`servidor_licencias/functions/licencias/index.ts`). Se sigue el patrón aprobado: funciones Deno/TypeScript sin
estado, `POST {accion}`, la lógica que no puede fallar en funciones SQL con bloqueo, y respuestas JSON con `error` en
`snake_case` (D-23, D-44, regla 3 de ESCALA).

## 1. Función `insights` (nueva, `verify_jwt = false`)

URL: `https://<proyecto>.supabase.co/functions/v1/insights`. Cabeceras: `Content-Type: application/json` (o
`Content-Encoding: gzip`). Sin token: igual que la de errores (§5 de la arquitectura explica por qué).

### 1.1 `accion: "lote"`

Petición (≤ 64 KB sin comprimir):

```json
{"accion": "lote", "catalogo": 1, "lote_id": "9c1f…", "instalacion": "3f9a…", "dia": "2026-12-21",
 "version": "0.13.0", "canal": "exe", "so": "win11", "idioma": "es",
 "familia": "PF-DES", "modalidad": "free", "permisos": ["uso", "recorridos"],
 "contadores": [
   ["entorno.entrar", {"entorno": "graphics", "desde": "inicio", "via": "carril"}, 3, 3, 0, 0, {}],
   ["accion.ejecutada", {"accion": "graphics.file.to_garment", "via": "menu"}, 1, 1, 0, 0, {"<2s": 1}],
   ["exportar", {"entorno": "graphics", "formato": "png"}, 4, 3, 1, 0, {"<500": 3, "<2s": 1}]
 ],
 "ngramas": [[["entorno.entrar:edits", "edits.edit.remove_background", "entorno.entrar:graphics", "exportar:png"], 2]],
 "embudos": {"graphics.diseño": {"exportar": 2, "editar": 1}}}
```

Respuestas:

| Código | Cuerpo | El programa |
|---|---|---|
| 200 | `{"ok": true, "aceptados": 37, "descartados": 1}` | mueve el día a `enviados\` |
| 200 | `{"ok": true, "duplicado": true}` | igual (ya había llegado) |
| 400 | `{"error": "formato"}` / `"catalogo_antiguo"` / `"demasiado_grande"` | descarta el día (no se reintenta) y lo anota en `estado.json` |
| 403 | `{"error": "sin_permiso"}` (hay una retirada posterior para ese id) | borra la cola y apaga el envío |
| 429 | `{"error": "limite", "reintentar_en": 3600}` | reintenta después |
| 5xx / sin red | — | reintenta con espera (1 h, 6 h, al día siguiente); ≤ 14 días |

Validación en la función, antes de llamar a SQL:
- forma y tipos;
- `catalogo` aceptado;
- `dia` entre hoy − 14 y hoy + 1;
- cada evento existe en `insights.catalogo` con su versión y su categoría está en `permisos`;
- cada valor de `dims` pertenece a su lista cerrada;
- textos ≤ 40 caracteres que solo contienen `[a-z0-9._:-]`;
- nada con `/`, `\` o `@`;
- `ngramas` ≤ 50, de 2 a 4 pasos;
- `contadores` ≤ 2.000.

Lo que no pasa se cuenta en `rechazos` por motivo y **no se guarda**.

SQL: `insights.ingerir(lote jsonb) returns jsonb`, en una transacción:
1. inserta en `lotes`; si ya está, devuelve `duplicado`;
2. hace `upsert` en `instalaciones_mes` (bit del día);
3. hace `upsert … set veces = veces + excluded.veces` en `uso_dia`, `ngramas_dia` y `embudos_dia`
   (`instalaciones + 1`).

### 1.2 `accion: "consentimiento"`

```json
{"accion": "consentimiento", "instalacion": "3f9a…", "cuando": "2026-12-21T18:02:11Z",
 "texto_version": "1.0", "permisos": ["uso", "diagnostico"], "origen": "ventana", "version_app": "0.13.0"}
```

→ `insights.consentir(jsonb)` (fila nueva en `consentimientos`). 200 `{"ok": true}`. Se envía en el momento del
cambio. Si falla, se reintenta antes del próximo lote: un lote **nunca** sale antes que su consentimiento.

### 1.3 `accion: "olvidar"`

```json
{"accion": "olvidar", "instalacion": "3f9a…"}
```

→ `insights.olvidar(uuid)` borra `instalaciones_mes`, `lotes` y `respuestas` de ese id y deja una fila de retirada
en `consentimientos`. 200 `{"ok": true, "borrados": {…}}`. Los contadores agregados no se pueden restar (lo dice el
texto, ⚖). El id solo lo conoce su equipo; quien lo copie de Ajustes también podrá pedirlo por correo.

### 1.4 `accion: "exportar"`

```json
{"accion": "exportar", "instalacion": "3f9a…"}
```

→ lo guardado con ese id: los meses con sus días, sus consentimientos y sus respuestas. Tope de 1 petición por hora
y por id.

### 1.5 `accion: "respuesta"` (investigación)

```json
{"accion": "respuesta", "instalacion": "3f9a…", "encuesta": "ws_siguiente_2027q1", "opcion": "jewelry"}
```

Solo si el lote del día tiene `investigacion`. Una respuesta por instalación y encuesta (la última manda).

## 2. Función `admin` (backoffice, D-93): módulo `insights`

La función `admin` es de LICENSING (`licencias_web.md` §8.4). Como hizo errores, este módulo llama con el rol de
servicio a funciones SQL del esquema `insights`. Requisitos: JWT con `aal2` y un rol con el permiso de la tabla.

| Acción | SQL | Permiso |
|---|---|---|
| `insights.resumen(desde, hasta, filtros)` | `insights.admin_resumen` | `insights.ver` |
| `insights.entornos(…)` | `insights.admin_entornos` | `insights.ver` |
| `insights.herramientas(entorno, …)` | `insights.admin_herramientas` | `insights.ver` |
| `insights.recorridos(…)` / `embudos(…)` | `insights.admin_recorridos`, `admin_embudos` | `insights.ver` |
| `insights.rendimiento(version, …)` | `insights.admin_rendimiento` | `insights.ver` |
| `insights.workspaces(…)` | `insights.admin_workspaces` | `insights.ver` |
| `insights.altas(…)` (registros y conversiones, agregados de LICENSING) | `licencias.admin_altas_agregadas` (función nueva de LICENSING; solo totales) | `insights.ver` |
| `insights.informes(…)` / `informe_revisar(id, notas)` | `insights.admin_informes`, `admin_informe_revisar` | `insights.ver` / `insights.gestionar` |
| `insights.exportar_csv(consulta)` | igual que la consulta, con umbral | `insights.exportar` |
| `insights.olvidar(instalacion)` (petición por correo) | `insights.olvidar` | `insights.borrar` |
| `insights.config(k, v)` | `insights.admin_config` | `insights.gestionar` |

Filtros comunes: `desde`, `hasta`, `version`, `familia`, `modalidad`, `entorno`, `workspace`.

**Umbral:** toda función `admin_*` devuelve `null` (o «< 10») en las celdas con `instalaciones < umbral_panel`, y no
deja filtrar hasta aislar a menos de 10.

Permisos nuevos (en el JSON común de roles del backoffice):

| Permiso | Roles |
|---|---|
| `insights.ver` | `owner`, `producto` (rol nuevo, opcional) |
| `insights.exportar` | `owner` |
| `insights.gestionar` | `owner` |
| `insights.borrar` | `owner` |

`soporte` y `finanzas` no ven INSIGHTS: así se separan el soporte a una persona y la estadística.

## 3. Freemium: acciones nuevas en funciones previstas

| Función | Acción | Qué hace | SQL |
|---|---|---|---|
| `tienda` (PROPOSED, `licencias_web.md`) | `gratis_empezar {familia}` | crea la licencia personal de la cuenta (si no tiene) y su contratación FREE | `licencia_gratis(cuenta, familia)` con bloqueo; una licencia gratuita por cuenta |
| `tienda` | `gratis_familia {familia}` | cambia la familia FREE (termina la contratación anterior, crea otra, `historial`) | `licencia_gratis_familia(cuenta, familia)` |
| `licencias` (EXISTING) | `token` con cuenta | sin cambios de forma; token v2 con `modalidades`; `hasta` según la modalidad (FI-04) | — |
| `licencias` | `token` sin licencia | responde `{"error": "sin_licencia", "ofertas": ["gratis", "prueba"]}` para que el programa ofrezca elegir familia o la prueba | — |
| `admin` | `licencias.gratis_familia(licencia, familia, motivo)` | lo mismo desde el backoffice, con auditoría | — |

## 4. Contrato del SDK (Python, para los enganches)

```python
import insights as INS

INS.emit("entorno.entrar", entorno="graphics", desde="events", via="carril")    # nunca lanza
with INS.timed("exportar", entorno="studio", formato="jpg") as t:               # mide ms y el resultado
    ...                                                                          # excepción → resultado=error
INS.interest("workspace", "jewelry")                                             # «Me interesa»
INS.permissions() -> dict / INS.set_permissions(dict, origen) / INS.forget()     # Ajustes
INS.pending_preview() -> dict                                                    # «Qué se envía exactamente»
```

Reglas:
- `emit` nunca lanza y nunca bloquea. Sin permiso, devuelve en O(1).
- El filtro corre **en `emit`**: un campo prohibido descarta el evento, no solo el campo.
- `insights/` no importa Qt, `license`, `collab` ni `errores`. La familia y la modalidad se las pasa el Shell al
  arrancar (`INS.set_context(familia, modalidad)`).
