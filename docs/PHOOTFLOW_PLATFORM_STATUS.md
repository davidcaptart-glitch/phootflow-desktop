# PHOOTFLOW · Estado de los servicios de plataforma

Tabla viva: cada sesión que cambie un servicio transversal actualiza su fila. Leyenda: IMPLEMENTED · PARTIAL ·
PLANNED (diseñado, sin código) · MISSING · NEEDS REFACTOR. Última revisión: 17/12/2026 (COLLABORATION C1 y P1, regla 0).
**Regla 0 (aprobada el 17/12/2026):** PhootFlow Cloud nunca aloja archivos de clientes ni sus derivados (`docs/PHOOTFLOW_ESCALA.md`).

| Servicio | Estado | Código | Documento | Siguiente paso |
|---|---|---|---|---|
| Licencias y derechos comerciales | IMPLEMENTED | `license.py`, `derechos.py`, `derechos.ts`, `entitlements.py`, `workspaces/gate.py` | `LICENCIAS.md`, `modelo_comercial.md` | Códigos `collab.*`, `protection.*`, cuotas (D-12) |
| Usuarios, organizaciones, sesiones | PLANNED | — (identidad = licencia + equipo) | IDENTITY `15_*` (D-22…D-41), organizaciones `16_*` (D-43…D-48) | 004/005 (IDENTITY), 006 (COLLABORATION) |
| Servidor | PARTIAL | Supabase: Edge Function `licencias`, migraciones 001–003 | `servidor_licencias/`, `PHOOTFLOW_ESCALA.md` | 006/007 + funciones `compartir` y `colaboracion` (K1, W1); sin Storage de clientes |
| LIBRARY (catálogo) | IMPLEMENTED (motor y pantalla) | `library/`, `library_ui.py` | `library_arquitectura.md` | `file_ref` en S4; estado compartido en C2 |
| ENTITY HUB | PARTIAL | `entity_hub/hub.py` | `entity_hub_arquitectura.md` | Miembros, revisiones y portal sobre `collab` (C5) |
| Storage: registro de archivos y versiones | IMPLEMENTED, sin uso en módulos | `storage/registry.py` | `PHOOTFLOW_STORAGE_COLLABORATION_ARCHITECTURE.md` | Alta perezosa desde `collab` (C1) y S4 |
| Storage: proveedores (local, sincronizada, Drive) | IMPLEMENTED | `storage/providers/` | ídem | D-05 `drive.file` |
| Storage: sincronización, caché, modos | PLANNED | — | `plan_almacenamiento_S4.md` | Aprobación de S4 |
| Collaboration: compartir | PARTIAL / duplicado | `flow_share.py`, `brand_core/package.py`, `app.Worker.upload` | `PHOOTFLOW_COLLABORATION_ARCHITECTURE.md` | C1–C2 |
| Collaboration: núcleo local | IMPLEMENTED, sin uso en módulos | `collab/` (C1, 89738d2) | `PHOOTFLOW_COLLABORATION_ARCHITECTURE.md` | C2 (Drive) |
| Collaboration: permisos de personas | IMPLEMENTED (local) | `collab/policy.py`, `assets/collab/roles.json`; `entity_hub.can` | `PHOOTFLOW_PERMISSION_MODEL.md` | ENTITY HUB sobre `collab` (C5); paridad en TS (K1) |
| Collaboration: selección | PARTIAL | `ratings.client`, `flow_share.favorites` | Flujos A | C3 |
| Collaboration: comentarios y anotaciones | PARTIAL (sin ancla, sin versión) | `flow_share` (Drive), `entity_hub.comment` | Arquitectura §7.5 | C4 / K2 |
| Collaboration: revisión y aprobación | PARTIAL / NEEDS REFACTOR | `flow_share`, `flow_review`, `entity_hub.decide` | Arquitectura §7.6 | C4 |
| Collaboration: portales | PARTIAL (configuración sin publicar) | `entity_hub.portal_plan`, `brand_core.package` | Arquitectura §7.7 | C5 / K2 |
| Tareas | MISSING (pasos de proyecto sí) | `entity_hub.set_step` | Roadmap K4 | K4 |
| Notificaciones | PARTIAL | `flow_notify` | Roadmap C3/K3 | C3 (bandeja), K3 (correo) |
| Actividad / auditoría | PARTIAL, disperso | `collab` (solo añadir) + logs de ENTITY HUB, LIBRARY, Sports, DTF, Signage | Arquitectura D5 | Unificar en `collab` al compartir (C2) |
| Content Protection | IMPLEMENTED, sin uso en módulos | `protection/` (P1, 218a669) | Arquitectura común §2.3, arquitectura de COLLABORATION §14 | Enganche al compartir (C2); marca por invitado solo «máximo» (K5) |
| Renditions (vistas para compartir) | IMPLEMENTED (local) | `protection/renditions.py`; además miniaturas por módulo y JPG de `flow_share` | ídem | Subirlas al almacenamiento del cliente (C2), nunca a Cloud |
| Export Engine | IMPLEMENTED | `export_formats.py`, `color_cmyk.py`, `production.py`, `export_visible.py` | CLAUDE.md | — |
| Privacidad y consentimiento | PARTIAL | `library.catalog.privacy`, `celebration`, `sports`, `portrait`, `nightlife` | Arquitectura D3 | Adaptadores Portrait/Nightlife en LIBRARY |
| Registro de acciones | IMPLEMENTED | `actions/` | `academy_arquitectura.md` §4.1 | `shell.share`, `shell.collab_panel` (C6) |
| Puerta de módulos | IMPLEMENTED | `shell_open.py` (`Shell.open_in`) | CLAUDE.md | Abrir desde la bandeja (C6) |
| Cola de trabajos | IMPLEMENTED | `ai_core/jobs.py` | — | Publicar y sincronizar en segundo plano (C2) |
| Portal web | MISSING | (`PhootFlow-Mobile` tiene Lite/Pro) | D-18 | K2 |
