-- Lo mínimo de Supabase que usa la 004, para probarla en un Postgres vacío (tests/test_identidad_sql.py).
-- NO es Supabase: solo las columnas y los roles que tocan las migraciones de PhootFlow.
do $$ begin
    if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon nologin; end if;
    if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
    if not exists (select 1 from pg_roles where rolname = 'service_role') then create role service_role nologin bypassrls; end if;
end $$;
create schema if not exists auth;
grant usage on schema auth to anon, authenticated, service_role;
create table if not exists auth.users (
    id uuid primary key default gen_random_uuid(),
    email text unique,
    encrypted_password text,
    email_confirmed_at timestamptz,
    raw_user_meta_data jsonb not null default '{}',
    created_at timestamptz not null default now()
);
create table if not exists auth.sessions (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    created_at timestamptz not null default now(),
    not_after timestamptz
);
-- Verificación en dos pasos (023): el nivel de la sesión y los factores, como los guarda GoTrue (allí son enums).
alter table auth.sessions add column if not exists aal text not null default 'aal1';
alter table auth.sessions add column if not exists updated_at timestamptz default now();   -- la renueva Auth
alter table auth.users add column if not exists last_sign_in_at timestamptz;   -- 024: «visto»
create table if not exists auth.mfa_factors (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    friendly_name text,
    factor_type text not null default 'totp',
    status text not null default 'unverified',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create table if not exists auth.refresh_tokens (
    id bigserial primary key,
    session_id uuid references auth.sessions(id) on delete cascade,
    token text
);
create or replace function auth.uid() returns uuid language sql stable as $$
    select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
$$;
grant execute on function auth.uid() to anon, authenticated, service_role;
-- Tablas de otros dominios que la 004 nunca debe tocar (las pruebas comprueban que siguen igual).
create table if not exists public.ajustes (k text primary key, v text);
insert into public.ajustes values ('firma_privada', 'no-tocar') on conflict do nothing;
create table if not exists public.licencias (id uuid primary key default gen_random_uuid(), clave text);
insert into public.licencias (clave) select 'PF-PRUEBA' where not exists (select 1 from public.licencias);
