# PHOOTFLOW · Modelo de permisos de COLLABORATION

Estado: **propuesta** (Fase 0). Parte de `docs/PHOOTFLOW_COLLABORATION_ARCHITECTURE.md`. No sustituye a los
**derechos comerciales** (`derechos.py`, `entitlements.py`): aquellos dicen qué abre la licencia; estos, qué puede
hacer cada persona con cada cosa compartida. Nunca se mezclan.

## 1. Permisos

Vocabulario único (ya es el de `assets/entity_hub/roles.json`; pasa a `assets/collab/roles.json`):

| Permiso | Qué deja hacer | Implica |
|---|---|---|
| `view` | Ver la rendition permitida | — |
| `favorite` | Marcar favoritas personales (no cuentan como selección) | `view` |
| `select` | Añadir a una selección con propósito y enviarla | `view` |
| `comment` | Comentar sin ancla | `view` |
| `annotate` | Comentar con ancla espacial | `comment` |
| `review` | Participar en una revisión: pedir cambios | `comment` |
| `approve` | Aprobar o rechazar una versión | `review` |
| `download.preview` | Bajar la rendition con marca | `view` |
| `download.final` | Bajar la versión final de entrega | `view` |
| `download.original` | Bajar el original | `download.final` |
| `upload` | Subir archivos al espacio (p. ej. referencias, logos del cliente) | `view` |
| `edit` | Subir una versión nueva de un elemento | `upload` |
| `task` | Crear y asignarse tareas | `view` |
| `invite` | Invitar con un rol igual o menor que el suyo | `view` |
| `manage` | Configurar el espacio, roles, portal y revocar | todos |

`favorite`, `task` e `invite` son nuevos respecto a ENTITY HUB; los demás ya existen. Las implicaciones se
expanden al calcular (un rol con `approve` puede comentar), nunca se guardan expandidas.

## 2. Roles plantilla

| Rol | Permisos | Uso |
|---|---|---|
| OWNER | todos (implícito, no asignable) | La licencia dueña del espacio |
| ADMIN | `manage` | Miembro de la organización que gestiona |
| CLIENT | view, favorite, select, comment, annotate, review, approve, download.preview, download.final | Cliente final |
| REVIEWER | view, comment, annotate, review, download.preview | Revisa sin decidir |
| EDITOR | view, comment, annotate, review, upload, edit, download.final, task | Colaborador que entrega versiones |
| PRODUCTION_PROVIDER | view, comment, download.final, download.original | Imprenta, taller, proveedor de equipaciones |
| VIEWER | view | Solo ver |

Los roles de ENTITY HUB (Dirección, Comunicación, Entrenador/a, Deportista, Proveedor de equipaciones,
Fotógrafo/a, Cliente, Solo ver) se conservan como **roles propios incluidos** con su `scope_by` (equipo,
deportista). Roles personalizados: JSON en `%APPDATA%\PhootFlow\colaboracion\roles\*.json` (mandan por id) y, con
Cloud, por organización.

## 3. Dónde se aplican

Un permiso se concede siempre **dentro de un Share** (lista explícita) o de un **espacio** (alcance), y puede
referirse a: entidad, proyecto, carpeta/colección (resueltas a elementos), elemento, versión, área del portal o
acción. Granularidad:

```text
space ─┬─ participant (rol + alcance: áreas, proyectos, entidades, elementos; extra; denied)
       └─ share ─┬─ share_item (elemento + versión)
                 └─ grant (principal | '*', permisos, item_filter include/exclude)
```

## 4. Herencia (segura por construcción)

1. **No hay herencia de carpetas en el acceso.** Compartir una carpeta crea `share_item` con lo que hay dentro al
   publicar (D-08). Una subcarpeta o un archivo privado (`perms.visibility = private` o `perms.portal = false`)
   **no entra** salvo que el dueño lo añada a mano.
2. **La herencia solo baja permisos, nunca los sube**: un grant puede estrechar (`item_filter.exclude`, otro grant
   más corto), nunca ampliar el alcance del participante.
3. **Techos**: el permiso efectivo es la intersección de rol ∩ alcance ∩ techo del activo (visibilidad de
   LIBRARY) ∩ política de privacidad ∩ política de descarga del Share ∩ derechos comerciales del dueño.
4. **Excepciones explícitas**: `denied` por participante y `item_filter.exclude` por grant, siempre visibles en la
   pantalla del espacio con su motivo.
5. **Versiones**: un grant sobre un elemento vale para la versión fijada en `share_item`; ver versiones
   anteriores exige que el Share las incluya (las de revisión, sí, por defecto; las de entrega, no).

## 5. Evaluación

```text
effective(principal, action, target) -> (bool, motivo):
  0. revocado / caducado / invitación no aceptada            → no
  1. action no es un permiso conocido                         → no
  2. permisos = expand(rol.permissions ∪ extra) − denied
     action ∉ permisos                                        → no («su rol no permite …»)
  3. target ∉ alcance del participante (áreas/proyectos/entidades/elementos)   → no
  4. target ∉ share_item de algún share con grant al principal                  → no
  5. target excluido por item_filter                          → no
  6. privacy(target).blocked y el principal no aparece en él  → no («privacidad: …»)
  7. action es download.* y la política del share no lo deja  → no
  8. action ∈ {select, approve} y principal.verified = False  → no con efecto (queda como propuesta)
  9. derechos del dueño no incluyen lo necesario (p. ej. collab.cloud)          → no («tu plan no incluye …»)
  10. sí
```

- Implementación única: `collab/policy.py` (puro, sin Qt ni E/S salvo lo que se le pasa) y su copia en la función
  `compartir` (`servidor_licencias/functions/compartir/policy.ts`). Casos de prueba comunes en
  `tests/data/collab_policy_cases.json`, ejecutados por Python y por Node (como `tests/test_derechos.py`).
- Devuelve siempre el **motivo** (como `entity_hub.can`): la interfaz lo enseña; nada se oculta sin explicación.
- En escritorio el actor es siempre el dueño: el motor decide **qué se publica** y con qué rol de transporte. En
  Cloud decide **cada petición del invitado**.

## 6. Identidad de los principals

| Tipo | Cómo se identifica | Verificado | Puede con efecto |
|---|---|---|---|
| owner | Licencia + equipo (y cuenta de Cloud, D-04) | Sí | Todo |
| member | Cuenta de Supabase Auth en la organización | Sí | Según rol |
| guest | Invitación con enlace mágico al correo (D-19) | Sí, tras abrirlo | Según grant |
| link | Enlace abierto (Drive o Cloud) | No | Solo `view` y `comment` (sin efecto) |
| drive-commenter | `displayName`/`emailAddress` de Drive | No | Nada sin confirmación del dueño |

## 7. Ejemplo (club deportivo)

| Participante | Rol | Alcance | Ve | No ve |
|---|---|---|---|---|
| Dirección | Dirección (approve, manage) | `*` | Todo el portal | Fotos de menores sin firma (salvo que gestione: ve el aviso) |
| Comunicación | Comunicación | identidad, cartelería, campañas, redes | Cartelería y campañas, puede pedir cambios | Fotos de partidos fuera de esas áreas |
| Entrenador infantil | Entrenador/a (`scope_by = team`) | `sports:<club>/team:infantil` | Fotos confirmadas de su equipo | Otros equipos |
| Deportista | Deportista (`scope_by = athlete`) | él mismo | Sus fotos autorizadas | Las de otros |
| Proveedor | Proveedor de equipaciones | equipaciones, producción | Archivos de producción **aprobados** (`FINAL`) | Propuestas sin aprobar |
