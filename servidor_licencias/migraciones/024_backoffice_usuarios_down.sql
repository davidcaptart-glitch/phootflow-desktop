-- Vuelta atrás de la 024: quita las funciones y los índices. No toca datos (lo auditado y los bloqueos se quedan: una
-- cuenta bloqueada sigue SUSPENDED, como con identidad.suspender).
begin;
drop function if exists licencia.admin_usuarios(text, text, integer, integer);
drop function if exists licencia.admin_usuario(uuid);
drop function if exists licencia.admin_turno(uuid);
drop function if exists licencia.admin_cerrar_sesiones(uuid);
drop function if exists licencia.admin_bloquear(uuid, text);
drop function if exists licencia.admin_desbloquear(uuid);
drop function if exists licencia.admin_historial(timestamptz, integer, uuid, uuid, text);
drop index if exists public.admin_auditoria_usuario_idx;
drop index if exists public.admin_auditoria_objeto_idx;
commit;
