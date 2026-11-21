-- =============================================================================
-- FridgeWise — Migration 0000 : authentification locale (remplace Supabase)
--
-- Fournit ce dont 0001_init.sql a besoin et que Supabase fournissait :
--   - les rôles anon et authenticated (utilisés par les politiques RLS)
--   - le schéma auth avec la table auth.users et la fonction auth.uid()
-- Ajoute :
--   - le rôle fridgewise_api, utilisé par le backend pour se connecter
--   - la table auth.refresh_tokens (sessions révocables)
--
-- Fonctionnement de la RLS sans Supabase :
--   pour chaque requête d'un utilisateur, le backend ouvre une transaction et fait
--       SET LOCAL ROLE authenticated;
--       SELECT set_config('request.jwt.claim.sub', '<id utilisateur>', true);
--   auth.uid() lit cette valeur, donc les politiques de 0001 s'appliquent sans
--   modification. Les deux réglages disparaissent à la fin de la transaction.
--
-- Idempotent pour les rôles (ils sont globaux au serveur PostgreSQL).
-- =============================================================================

do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'anon') then
        create role anon nologin;
    end if;
    if not exists (select 1 from pg_roles where rolname = 'authenticated') then
        create role authenticated nologin;
    end if;
    -- NOINHERIT : connecté en fridgewise_api, le backend n'a AUCUN droit sur les
    -- tables de l'application. Il doit passer par SET ROLE authenticated, donc par la RLS.
    -- Le mot de passe (et LOGIN) est défini par database/docker/init.sh.
    if not exists (select 1 from pg_roles where rolname = 'fridgewise_api') then
        create role fridgewise_api nologin noinherit;
    end if;
end;
$$;

grant authenticated to fridgewise_api;

create schema if not exists auth;
revoke all on schema auth from public;

create table auth.users (
    id                  uuid primary key default gen_random_uuid(),
    email               text not null check (email = lower(email) and char_length(email) <= 254),
    password_hash       text not null,                 -- argon2id
    raw_user_meta_data  jsonb not null default '{}'::jsonb,
    created_at          timestamptz not null default now(),
    last_sign_in_at     timestamptz
);

create unique index users_email_key on auth.users (email);

-- Jetons de rafraîchissement opaques : seul leur SHA-256 est stocké.
-- Rotation à chaque utilisation ; réutilisation d'un jeton révoqué => toutes
-- les sessions de l'utilisateur sont révoquées (détection de vol).
create table auth.refresh_tokens (
    id          bigint generated always as identity primary key,
    user_id     uuid not null references auth.users (id) on delete cascade,
    token_hash  text not null unique,
    expires_at  timestamptz not null,
    revoked_at  timestamptz,
    created_at  timestamptz not null default now()
);

create index refresh_tokens_user_idx on auth.refresh_tokens (user_id);

-- Même définition que Supabase : 0001 fonctionne aussi tel quel sur Supabase.
create or replace function auth.uid()
returns uuid
language sql
stable
as $$
    select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
$$;

grant usage on schema auth to authenticated, fridgewise_api;
grant execute on function auth.uid() to authenticated;

-- Gestion des comptes et des sessions : uniquement le rôle de l'API
-- (authenticated n'a aucun accès à auth.users ni aux mots de passe).
grant select, insert, update on auth.users to fridgewise_api;
grant select, insert, update, delete on auth.refresh_tokens to fridgewise_api;
