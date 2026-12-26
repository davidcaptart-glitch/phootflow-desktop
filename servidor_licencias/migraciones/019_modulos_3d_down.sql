-- Deshace la 019: los tres derechos quedan inactivos (no se borran: las concesiones antiguas los nombran), la versión
-- de PF-3D de la 019 se quita si nadie la contrató, y las concesiones de los founders «todo» / PF-3D se rehacen sin ellos.

begin;

update public.derechos set activo = false
 where codigo in ('environment.forms.access', 'environment.sculpt.access', 'environment.render.access');

delete from public.composiciones k
 where k.producto = 'PF-3D' and k.nota = '019: FORMS, SCULPT y RENDER (D-281)'
   and not exists (select 1 from public.contrataciones c where c.composicion_id = k.id);

do $$
declare inv public.founder_invitaciones;
begin
    for inv in select * from public.founder_invitaciones x
                where x.estado = 'aceptada' and x.licencia_id is not null
                  and (x.opciones && array['todo', 'PF-3D']) loop
        perform 1 from public.licencias l where l.id = inv.licencia_id for update;
        perform licencia._founder_conceder(inv);
    end loop;
end $$;

commit;
