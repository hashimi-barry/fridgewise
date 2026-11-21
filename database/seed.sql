-- =============================================================================
-- FridgeWise — données de démonstration (développement uniquement)
--
-- Prérequis : créer d'abord un compte demo@fridgewise.dev
--   (via POST /api/v1/auth/signup ou le tableau de bord Supabase > Authentication).
-- Exécution : SQL Editor de Supabase, ou `supabase db reset` en local.
-- Les dates sont relatives à aujourd'hui pour que la démo reste réaliste.
-- =============================================================================
do $$
declare
    v_user uuid;
begin
    select id into v_user from auth.users where email = 'demo@fridgewise.dev';
    if v_user is null then
        raise notice 'Compte demo@fridgewise.dev introuvable : seed ignoré.';
        return;
    end if;

    delete from public.inventory_items where user_id = v_user;

    insert into public.inventory_items
        (user_id, name, category, quantity, unit, expiry_date, expiry_is_estimated, source)
    values
        (v_user, 'Lait 2 %',            'Produits laitiers', 1000, 'ml',   current_date + 2,  false, 'manual'),
        (v_user, 'Oeufs',               'Produits laitiers',    6, 'unit', current_date + 10, false, 'manual'),
        (v_user, 'Épinards',            'Légumes',            200, 'g',    current_date + 1,  true,  'photo'),
        (v_user, 'Poivron rouge',       'Légumes',              2, 'unit', current_date + 4,  true,  'photo'),
        (v_user, 'Poitrine de poulet',  'Viandes',            450, 'g',    current_date + 3,  false, 'manual'),
        (v_user, 'Fromage cheddar',     'Produits laitiers',  250, 'g',    current_date + 20, false, 'manual'),
        (v_user, 'Riz basmati',         'Épicerie sèche',     900, 'g',    null,              false, 'manual'),
        (v_user, 'Pâtes penne',         'Épicerie sèche',     500, 'g',    null,              false, 'manual'),
        (v_user, 'Tomates en conserve', 'Épicerie sèche',     796, 'ml',   current_date + 365, false, 'manual'),
        (v_user, 'Yogourt nature',      'Produits laitiers',  750, 'g',    current_date - 1,  false, 'manual');

    update public.profiles
    set display_name = 'Démo', max_prep_minutes = 30, household_size = 2
    where id = v_user;
end;
$$;
