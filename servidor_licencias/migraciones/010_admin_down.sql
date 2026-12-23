-- Deshace la 010 (backoffice). Antes: retirar la función `admin`. Borra los roles y la auditoría: exportar antes la
-- auditoría si se quiere conservar. No toca la 003, la 004, la 005, la 008 ni `ajustes`.
begin;

drop function if exists licencia.admin_rol(uuid);
drop function if exists licencia.admin_auditar(uuid, text, text, text, jsonb, jsonb, text, text);
drop function if exists licencia.admin_rol_poner(uuid, text, text);
drop function if exists licencia.admin_buscar(text);
drop function if exists licencia.admin_cliente(uuid);
drop function if exists licencia.admin_pagos_pendientes();
drop function if exists licencia.admin_evento(text);
drop function if exists licencia.admin_factura(uuid);
drop function if exists licencia.admin_prueba_alargar(uuid, integer, text);
drop function if exists licencia.admin_liberar(uuid, text);
drop function if exists licencia.admin_auditoria_ver(timestamptz, integer);
drop function if exists licencia.admin_contratar(uuid, text, uuid, timestamptz, text, text);
drop function if exists licencia.admin_contratacion(uuid, jsonb, text);
drop function if exists licencia.admin_conceder(uuid, text, timestamptz, text, text);
drop function if exists licencia.admin_quitar_concesion(uuid, text);
drop function if exists licencia.admin_licencia(uuid);
drop function if exists licencia.admin_plan_crear(text, text, text, integer, text, text, text);
drop function if exists licencia.admin_plan_activo(uuid, boolean, text);
drop function if exists licencia.admin_planes();

drop table if exists public.admin_auditoria;
drop function if exists public.admin_auditoria_fija();
drop table if exists public.admin_roles;

commit;
