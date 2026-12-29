-- Deshace la 023. Se niega si la 027 sigue puesta (antes, 027_down) y si alguien tiene códigos de recuperación o una retirada en marcha: los perdería.
do $$
begin
    if to_regclass('licencia.dos_pasos_ayudas') is not null then
        raise exception 'antes_027_down';          -- la 027 usa estas tablas: deshacerla primero
    end if;
    if exists (select 1 from identidad.codigos_recuperacion where usado is null)
       or exists (select 1 from identidad.retiradas where parada is null and completada is null)
       or exists (select 1 from identidad.recuperaciones) then
        raise exception 'hay_recuperaciones';
    end if;
end $$;

drop function if exists identidad.correo_de(uuid);
drop function if exists identidad.retiradas_avisar();
drop function if exists identidad.retirada_completar(uuid, uuid);
drop function if exists identidad.retirada_parar_mia(uuid);
drop function if exists identidad.retirada_parar(text);
drop function if exists identidad.retirada_pedir(uuid, uuid, text);
drop function if exists identidad._sesion_viva(uuid);
drop function if exists identidad.codigo_usar(uuid, uuid, text);
drop function if exists identidad.codigos_guardar(uuid, text[]);
drop function if exists identidad.dos_pasos_estado(uuid, uuid);
drop function if exists identidad.consentir(uuid, uuid);
drop function if exists identidad.consentir(uuid, uuid, text);
drop function if exists identidad.consentimiento_usar(uuid, uuid, text);
drop function if exists identidad.segundo_paso(uuid, uuid);
drop function if exists identidad._obligatorio();
drop function if exists identidad._fijar_primer(uuid);
drop function if exists identidad.factor_verificado(uuid);
drop function if exists identidad._dp(text);
drop table if exists identidad.retiradas;
drop table if exists identidad.recuperaciones;
drop table if exists identidad.codigos_recuperacion;
drop table if exists identidad.consentimientos;
drop table if exists identidad.primer_factor;
drop table if exists identidad.dos_pasos_config;
