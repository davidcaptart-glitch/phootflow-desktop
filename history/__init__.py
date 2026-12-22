"""HISTORIAL por acciones de cada archivo (H1–H5; D-127…D-134 = CO-29…CO-36). Sin interfaz: la tira «Historial ▴»
(opción C) es de la sesión de diseño y se monta sobre esta API.

    from history import store as HS, live as HL
    st = HS.HistoryStore.for_cfg(CFG_DIR)          # %APPDATA%\\PhootFlow\\historial
    HL.install(st)                                 # un Tracker por entorno, escucha actions.bind

API para la interfaz (todo en `HistoryStore`, ids: archivo = str, acción = int, rama = str)
- Documento abierto: `HL.tracker(env).current()` → (fid, token). Volver: `tracker.goto(aid)`, `tracker.undo()`,
  `tracker.redo()`, `tracker.checkout(bid)` (aplican el estado con el `rollback` del módulo).
- `timeline(fid, bid=None)` → {branch, cursor, can_undo, can_redo, sessions: [{session, start, end, count,
  hours: [{hour, start, end, count, items: [fila]}]}]}, lo más nuevo primero. Fila = {id (la última acción del
  grupo), ids, label, count («×12»), t0, t, module, action_id, kind (action|restore|external|recovery), recipe,
  restorable, saved (Ctrl+S: marca pequeña), milestone {name, note} | None, marks [{kind checkin|approved|shared,…}],
  branches [{id, name, auto, state}] (ramas que nacen aquí: carril corto), undone (después del cursor: se rehace),
  current, thumb}. Los autoguardados no salen; la acción de partida («open») tampoco.
- Vista previa al pasar por encima: `state(aid)` (el JSON del documento) y `thumb(aid)` (PNG si el módulo lo dio con
  `set_thumb`). `restorable(aid)` = False si de esa acción ya solo queda el nombre.
- Ramas: `branches(fid)` (con `team` = la ve el equipo, `private` = automática sin nombre), `new_branch(fid, aid,
  nombre)` («Recuperar como rama nueva»), `rename_branch` (una automática pasa a tener nombre), `archive_branch`,
  `set_main`, `delete_plan` (qué libera, o el motivo por el que no se puede) y `delete_branch`.
- Hitos y marcas: `add_milestone(fid, nombre, aid)`, `remove_milestone`, `milestones`, `mark_saved` (Ctrl+S),
  `approve`, `mark_shared`/`unmark_shared`, `proposal(fid, ramas)` (H4: cabezas para un Share).
- Equipo (CO-34, CO-36): `checkin(fid, version_id, by)` → lo que sube (la versión + todas las ramas con nombre que
  cambiaron + sus hitos + lo aprobado); `team_view(fid)`; `recovery_branch(fid, persona, estado)` (H5). Privado
  siempre: acciones, autoguardados y ramas automáticas sin nombre.
- Espacio: `file_bytes(fid)`, `budget()` {used, limit, share, warn, autosave}, `cleanup()` (en segundo plano al
  abrir y cada hora).
- Lo de antes: `import_versions(fid, HistoryStore.versions_from_dir(carpeta, ext))` (Flow, Fashion, workspaces).
"""
