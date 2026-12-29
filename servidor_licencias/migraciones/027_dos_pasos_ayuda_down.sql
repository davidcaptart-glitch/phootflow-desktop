-- Vuelta atrás de la 027. Se niega con una retirada ayudada en marcha (párala antes, o espera a que termine): quitarla
-- a medias dejaría una retirada sin sesión que la 023 no sabe completar. Lo propuesto y aprobado se borra con la tabla;
-- lo auditado (admin_auditoria) y los eventos de la cuenta se quedan.
begin;
do $$
begin
    if exists (select 1 from identidad.retiradas where sesion is null and parada is null and completada is null) then
        raise exception 'hay retiradas ayudadas en marcha: párelas antes de volver atrás';
    end if;
end $$;
drop function if exists licencia.admin_dos_pasos(uuid);
drop function if exists licencia.admin_ayudas();
drop function if exists licencia.admin_ayuda_proponer(uuid, uuid, text, text, integer);
drop function if exists licencia.admin_ayuda_aprobar(bigint, uuid, text);
drop function if exists licencia.admin_ayuda_anular(bigint);
drop function if exists licencia.admin_ayuda_rechazar(bigint, uuid);
drop table if exists licencia.dos_pasos_ayudas;
-- La retirada vuelve a ir atada a su sesión (las ayudadas ya terminadas guardan la sesión que la completó en
-- `recuperaciones`; aquí se les pone un valor que no coincide con ninguna).
update identidad.retiradas set sesion = '00000000-0000-0000-0000-000000000000' where sesion is null;
alter table identidad.retiradas alter column sesion set not null;
alter table identidad.retiradas drop column if exists ayuda;
create or replace function identidad.retirada_completar(uid uuid, sesion uuid) returns text
language plpgsql volatile security definer set search_path = '' as $$
declare r record;
begin
    select * into r from identidad.retiradas x where x.uid = retirada_completar.uid and x.parada is null
       and x.completada is null;
    if not found then return 'no_existe'; end if;
    if r.sesion <> sesion then return 'otra_sesion'; end if;
    if r.efectiva > now() then return 'pronto'; end if;
    perform identidad._fijar_primer(uid);
    update identidad.retiradas set completada = now() where id = r.id;
    insert into identidad.recuperaciones (uid, sesion, por) values (uid, sesion, 'retirada')
        on conflict on constraint recuperaciones_pkey do update set sesion = excluded.sesion, desde = now(), por = 'retirada';
    perform identidad.cerrar_otras(uid, sesion);            -- G3: como la 023
    delete from identidad.codigos_recuperacion c where c.uid = retirada_completar.uid;
    perform identidad.evento(uid, 'retirada_hecha');
    return 'ok';
end $$;
commit;
