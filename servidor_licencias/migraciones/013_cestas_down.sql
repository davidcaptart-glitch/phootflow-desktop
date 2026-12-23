-- Deshace la 013 (cestas). Antes: quitar `comprar` con familias de `tienda` y «Preparar los precios» de `admin`.
-- Los productos, composiciones y planes de las cestas se quedan si alguien los ha contratado; los demás se quitan.
-- Devuelve `precios()` a la de la 008. No toca la 003 ni `ajustes`.
begin;

create or replace function licencia.precios() returns jsonb
language sql stable security definer set search_path = '' as $$
    select coalesce(jsonb_agg(jsonb_build_object('producto', p.codigo, 'nombre', p.nombre, 'categoria', p.categoria,
        'descripcion', p.descripcion, 'requiere', (select coalesce(array_agg(w.producto), '{}')
                                                  from public.workspace_compatibles w where w.workspace = p.codigo),
        'planes', (select coalesce(jsonb_agg(jsonb_build_object('plan', pl.id, 'periodo', pl.periodo,
                     'precio_cent', pl.precio_cent, 'moneda', pl.moneda) order by pl.periodo), '[]'::jsonb)
                     from public.planes pl where pl.producto = p.codigo and pl.activo and pl.stripe_price is not null
                       and pl.periodo in ('mensual', 'anual')))
        order by p.orden), '[]'::jsonb)
      from public.productos p where p.vendible and p.activo
$$;

do $$
declare k record;
begin
    if to_regclass('public.cestas') is null then return; end if;
    for k in select producto from public.cestas where cardinality(familias) > 1 and producto <> 'PF-ALL' loop
        if not exists (select 1 from public.contrataciones c where c.producto = k.producto) then
            delete from public.planes p where p.producto = k.producto
               and not exists (select 1 from public.peticiones_checkout x where x.plan_id = p.id);
            delete from public.composiciones c where c.producto = k.producto;
            delete from public.cestas c where c.producto = k.producto;
            delete from public.productos p where p.codigo = k.producto
               and not exists (select 1 from public.planes x where x.producto = p.codigo);
        else
            update public.productos set vendible = false where codigo = k.producto;
        end if;
    end loop;
end $$;

drop function if exists licencia.resumen_cuenta(uuid);
drop function if exists licencia.cestas();
drop function if exists licencia.cesta_plan(uuid, text[], text);
drop function if exists licencia.familias_de(uuid);
drop function if exists licencia.tarifa_necesarios();
drop function if exists licencia.producto_stripe(text, text);
drop function if exists licencia.cesta_asegurar(text[]);
drop function if exists licencia.cesta_codigo(text[]);
drop function if exists licencia._familias(text[]);
drop table if exists public.cestas;

commit;
