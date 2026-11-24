-- =============================================================================
-- FridgeWise — données de démonstration (DÉVELOPPEMENT UNIQUEMENT)
--
-- Crée le compte demo@fridgewise.dev / mot de passe : demo1234
-- et remplit son inventaire. Les dates sont relatives à aujourd'hui.
-- Chargé automatiquement par database/docker/init.sh au premier démarrage.
-- Relançable : l'inventaire du compte démo est réinitialisé à chaque exécution.
-- =============================================================================
do $$
declare
    v_user uuid;
begin
    insert into auth.users (email, password_hash, raw_user_meta_data)
    values (
        'demo@fridgewise.dev',
        -- argon2id de « demo1234 »
        '$argon2id$v=19$m=65536,t=3,p=4$M1oU/vOVYDKhfUZjZUXTcw$ahMk1N9Btad9es8yAaYheQrUP1wk8tfuJg5JS9KwdfE',
        '{"display_name": "Démo"}'::jsonb
    )
    on conflict (email) do nothing;

    select id into v_user from auth.users where email = 'demo@fridgewise.dev';

    delete from public.inventory_items where user_id = v_user;

    insert into public.inventory_items
        (user_id, name, category, quantity, unit, expiry_date, expiry_is_estimated, source)
    values
        (v_user, 'Lait 2 %',            'produits_laitiers', 1000, 'ml',   current_date + 2,   false, 'manual'),
        (v_user, 'Oeufs',               'oeufs',                6, 'unit', current_date + 10,  false, 'manual'),
        (v_user, 'Épinards',            'legumes',            200, 'g',    current_date + 1,   true,  'photo'),
        (v_user, 'Poivron rouge',       'legumes',              2, 'unit', current_date + 4,   true,  'photo'),
        (v_user, 'Poitrine de poulet',  'viandes',            450, 'g',    current_date + 3,   false, 'manual'),
        (v_user, 'Fromage cheddar',     'produits_laitiers',  250, 'g',    current_date + 20,  false, 'manual'),
        (v_user, 'Riz basmati',         'epicerie_seche',     900, 'g',    null,               false, 'manual'),
        (v_user, 'Pâtes penne',         'epicerie_seche',     500, 'g',    null,               false, 'manual'),
        (v_user, 'Tomates en conserve', 'conserves',          796, 'ml',   current_date + 365, false, 'manual'),
        (v_user, 'Yogourt nature',      'produits_laitiers',  750, 'g',    current_date - 1,   false, 'manual');

    update public.profiles
    set max_prep_minutes = 30, household_size = 2
    where id = v_user;
end;
$$;
