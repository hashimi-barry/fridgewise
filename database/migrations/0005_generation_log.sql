-- =============================================================================
-- FridgeWise — Migration 0005 : journal des générations (membre 2, livrable 7)
--
-- Chaque appel à POST /recipes/generate ou /recipes/target laisse une trace :
--   - generation_runs     : une ligne par demande (mode, demande, fournisseur,
--                           version du prompt, issue, recette enregistrée)
--   - generation_attempts : une ligne par appel au LLM (sortie brute, erreurs du
--                           validateur, acceptée ou non)
--
-- Journal en AJOUT SEUL : l'utilisateur lit et ajoute ses propres lignes, il ne
-- peut ni les modifier ni les supprimer (pas de droit update / delete).
-- Supprimer une recette ne supprime pas le journal (recipe_id passe à null).
-- =============================================================================

create type public.generation_mode as enum ('generate', 'suggestion', 'target');

-- accepted        : recette valide (enregistrée, ou classement /target sans recette)
-- rejected        : aucune tentative n'a passé le validateur
-- llm_unavailable : le LLM n'a pas répondu
-- save_failed     : recette valide, mais refusée à l'enregistrement (stock modifié entre-temps)
create type public.generation_outcome as enum ('accepted', 'rejected', 'llm_unavailable', 'save_failed');

create table public.generation_runs (
    id              uuid primary key default gen_random_uuid(),
    user_id         uuid not null default auth.uid()
                        references auth.users (id) on delete cascade,
    mode            public.generation_mode not null,
    -- Paramètres de la demande (meal_type, available_minutes, dish)
    request         jsonb not null default '{}'
                        check (jsonb_typeof(request) = 'object' and octet_length(request::text) <= 2000),
    provider        text not null check (char_length(provider) between 1 and 40),
    prompt_version  text not null check (char_length(prompt_version) between 1 and 20),
    outcome         public.generation_outcome not null,
    recipe_id       uuid references public.recipes (id) on delete set null,
    -- Erreurs qui ont arrêté la demande : dernière tentative rejetée, ou refus à l'enregistrement
    final_errors    jsonb not null default '[]' check (jsonb_typeof(final_errors) = 'array'),
    created_at      timestamptz not null default now(),
    constraint generation_recipe_only_if_accepted check (recipe_id is null or outcome = 'accepted')
);

create index generation_runs_user_created_idx on public.generation_runs (user_id, created_at desc);
create index generation_runs_recipe_idx on public.generation_runs (recipe_id) where recipe_id is not null;

create table public.generation_attempts (
    id          uuid primary key default gen_random_uuid(),
    run_id      uuid not null references public.generation_runs (id) on delete cascade,
    user_id     uuid not null default auth.uid()
                    references auth.users (id) on delete cascade,
    attempt     smallint not null check (attempt between 1 and 10),
    -- null : le LLM n'a pas répondu. 60 000 caractères = limite du parsing (output_too_long)
    raw_output  text check (char_length(raw_output) <= 60000),
    accepted    boolean not null,
    errors      jsonb not null default '[]' check (jsonb_typeof(errors) = 'array'),
    constraint generation_attempt_unique unique (run_id, attempt),
    constraint generation_accepted_has_no_errors check (not accepted or errors = '[]'::jsonb)
);

-- -----------------------------------------------------------------------------
-- Row Level Security
-- -----------------------------------------------------------------------------
alter table public.generation_runs     enable row level security;
alter table public.generation_attempts enable row level security;

grant select, insert on public.generation_runs     to authenticated;
grant select, insert on public.generation_attempts to authenticated;

create policy generation_runs_select_own on public.generation_runs
    for select to authenticated using (user_id = (select auth.uid()));
-- La recette liée doit être une recette de l'utilisateur (une clé étrangère ignore la RLS)
create policy generation_runs_insert_own on public.generation_runs
    for insert to authenticated with check (
        user_id = (select auth.uid())
        and (recipe_id is null or exists (select 1 from public.recipes rc
                                          where rc.id = recipe_id and rc.user_id = (select auth.uid())))
    );

create policy generation_attempts_select_own on public.generation_attempts
    for select to authenticated using (user_id = (select auth.uid()));
-- La tentative doit appartenir à une demande de l'utilisateur
create policy generation_attempts_insert_own on public.generation_attempts
    for insert to authenticated with check (
        user_id = (select auth.uid())
        and exists (select 1 from public.generation_runs r
                    where r.id = run_id and r.user_id = (select auth.uid()))
    );
