-- 019 · LICENSING: FORMS, SCULPT y RENDER entran en el catálogo (D-281: «completos para David y los founders»).
-- Necesita la 011. No toca la 003 ni `ajustes`. Idempotente. Reversible con 019_modulos_3d_down.sql.
-- NO APLICADA: la aplica la coordinación con el sí de David.
--   · Los tres derechos `environment.<forms|sculpt|render>.access` (activos): `founder_derechos('todo')` los da solo,
--     porque «todo» = todos los derechos activos.
--   · PF-3D (no se vende) pasa a una versión nueva de su composición con los tres, como promete la casilla «3D Design»
--     de Founders. Las contrataciones de versiones anteriores no cambian (no hay ninguna de PF-3D).
--   · Las concesiones de los founders aceptados con «todo» o con PF-3D se rehacen con `_founder_conceder`.
--   · La prueba gratuita y PF-ALL no cambian (sus composiciones no se tocan).

begin;

insert into public.derechos (codigo, tipo, descripcion) values
    ('environment.forms.access', 'entorno', 'Entrar en FORMS'),
    ('environment.sculpt.access', 'entorno', 'Entrar en SCULPT'),
    ('environment.render.access', 'entorno', 'Entrar en RENDER')
on conflict (codigo) do update set activo = true;

insert into public.composiciones (producto, version, derechos, nota)
select 'PF-3D', k.version + 1,
       array(select distinct x from unnest(k.derechos || array['environment.forms.access',
             'environment.sculpt.access', 'environment.render.access']) x order by x),
       '019: FORMS, SCULPT y RENDER (D-281)'
  from public.composiciones k
 where k.producto = 'PF-3D' and k.version = (select max(version) from public.composiciones where producto = 'PF-3D')
   and not k.derechos @> array['environment.forms.access', 'environment.sculpt.access', 'environment.render.access'];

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
