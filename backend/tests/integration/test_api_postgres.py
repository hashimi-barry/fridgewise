import psycopg
import pytest

from tests.integration.conftest import API_PASSWORD, TEST_DB, _url


# --- Authentification ----------------------------------------------------------

def test_signup_login_and_profile(api, new_user):
    _, headers, session = new_user("Alice")
    assert api.get("/api/v1/auth/me", headers=headers).json()["email"] == session["email"]
    # profil créé automatiquement par trigger, avec le nom fourni à l'inscription
    assert api.get("/api/v1/profile", headers=headers).json()["display_name"] == "Alice"

    ok = api.post("/api/v1/auth/login", json={"email": session["email"].upper(), "password": "motdepasse123"})
    assert ok.status_code == 200 and ok.json()["access_token"]

    bad = api.post("/api/v1/auth/login", json={"email": session["email"], "password": "mauvais"})
    unknown = api.post("/api/v1/auth/login", json={"email": "personne@test.dev", "password": "mauvais"})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json() == unknown.json()  # on ne révèle pas si le compte existe

    dup = api.post("/api/v1/auth/signup", json={"email": session["email"], "password": "motdepasse123"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "email_taken"


def test_password_is_hashed(admin, new_user):
    _, _, session = new_user()
    row = admin.execute("select password_hash from auth.users where email = %s", (session["email"],)).fetchone()
    assert row["password_hash"].startswith("$argon2id$") and "motdepasse123" not in row["password_hash"]


def test_refresh_rotation_and_reuse_detection(api, new_user):
    _, _, session = new_user()
    first = session["refresh_token"]
    rotated = api.post("/api/v1/auth/refresh", json={"refresh_token": first})
    assert rotated.status_code == 200
    second = rotated.json()["refresh_token"]
    assert second != first
    # réutiliser l'ancien jeton => refusé ET toutes les sessions révoquées
    assert api.post("/api/v1/auth/refresh", json={"refresh_token": first}).status_code == 401
    assert api.post("/api/v1/auth/refresh", json={"refresh_token": second}).status_code == 401


def test_logout(api, new_user):
    _, _, session = new_user()
    assert api.post("/api/v1/auth/logout", json={"refresh_token": session["refresh_token"]}).status_code == 204
    assert api.post("/api/v1/auth/refresh", json={"refresh_token": session["refresh_token"]}).status_code == 401


# --- Inventaire et isolation entre utilisateurs --------------------------------

def test_inventory_crud_and_isolation(api, new_user):
    _, alice, _ = new_user()
    _, bob, _ = new_user()

    created = api.post("/api/v1/inventory", headers=alice, json={
        "name": "Farine", "quantity": 1.5, "unit": "kg", "expiry_date": None})
    assert created.status_code == 201
    item = created.json()
    assert (item["quantity"], item["unit"]) == (1500.0, "g")

    batch = api.post("/api/v1/inventory/batch", headers=alice, json={"items": [
        {"name": "Lait", "quantity": 1, "unit": "l", "expiry_date": "2030-01-01"},
        {"name": "Oeufs", "quantity": 12, "unit": "unit", "source": "photo", "expiry_is_estimated": True}]})
    assert batch.status_code == 201

    names = [i["name"] for i in api.get("/api/v1/inventory", headers=alice).json()]
    assert names == ["Lait", "Farine", "Oeufs"]  # dates d'abord, puis sans date (par nom)

    patched = api.patch(f"/api/v1/inventory/{item['id']}", headers=alice, json={"quantity": 2, "unit": "kg"})
    assert patched.json()["quantity"] == 2000.0

    # Bob ne voit rien et ne peut rien faire sur les aliments d'Alice
    url = f"/api/v1/inventory/{item['id']}"
    assert api.get("/api/v1/inventory", headers=bob).json() == []
    assert api.get(url, headers=bob).status_code == 404
    assert api.patch(url, headers=bob, json={"quantity": 1}).status_code == 404
    assert api.delete(url, headers=bob).status_code == 404
    assert api.get(url, headers=alice).json()["quantity"] == 2000.0

    assert api.delete(url, headers=alice).status_code == 204
    assert api.get(url, headers=alice).status_code == 404


def test_movements_logged(api, admin, new_user):
    user_id, headers, _ = new_user()
    item = api.post("/api/v1/inventory", headers=headers, json={"name": "Riz", "quantity": 500, "unit": "g"}).json()
    api.patch(f"/api/v1/inventory/{item['id']}", headers=headers, json={"quantity": 300})
    api.delete(f"/api/v1/inventory/{item['id']}", headers=headers)
    rows = admin.execute("select delta, reason from public.stock_movements where user_id = %s order by id",
                         (user_id,)).fetchall()
    assert [(float(r["delta"]), r["reason"]) for r in rows] == [(500, "add"), (-200, "adjust"), (-300, "discard")]


# --- Consommation d'une recette ------------------------------------------------

def _recipe(admin, user_id, lines):
    rid = admin.execute("insert into public.recipes (user_id, title) values (%s, 'Test') returning id",
                        (user_id,)).fetchone()["id"]
    for item_id, name, qty, unit in lines:
        admin.execute("insert into public.recipe_ingredients (recipe_id, user_id, inventory_item_id, name, quantity, unit) "
                      "values (%s, %s, %s, %s, %s, %s)", (rid, user_id, item_id, name, qty, unit))
    return rid


def test_consume_recipe(api, admin, new_user):
    alice_id, alice, _ = new_user()
    _, bob, _ = new_user()
    lait = api.post("/api/v1/inventory", headers=alice, json={"name": "Lait", "quantity": 1, "unit": "l"}).json()
    oeufs = api.post("/api/v1/inventory", headers=alice, json={"name": "Oeufs", "quantity": 2, "unit": "unit"}).json()

    rid = _recipe(admin, alice_id, [(lait["id"], "Lait", 300, "ml"), (oeufs["id"], "Oeufs", 2, "unit"),
                                    (None, "Tomate", 1, "unit")])
    assert api.post(f"/api/v1/recipes/{rid}/consume", headers=bob).status_code == 404  # RLS

    resp = api.post(f"/api/v1/recipes/{rid}/consume", headers=alice)
    assert resp.status_code == 200, resp.text
    stock = {i["name"]: i["quantity"] for i in api.get("/api/v1/inventory", headers=alice).json()}
    assert stock == {"Lait": 700.0}  # oeufs épuisés => lot supprimé ; tomate manquante ignorée

    again = api.post(f"/api/v1/recipes/{rid}/consume", headers=alice)
    assert again.status_code == 409

    too_much = _recipe(admin, alice_id, [(lait["id"], "Lait", 5000, "ml")])
    resp = api.post(f"/api/v1/recipes/{too_much}/consume", headers=alice)
    assert resp.status_code == 409 and "stock insuffisant" in resp.json()["error"]["message"]

    wrong_unit = _recipe(admin, alice_id, [(lait["id"], "Lait", 10, "g")])
    assert api.post(f"/api/v1/recipes/{wrong_unit}/consume", headers=alice).status_code == 422
    assert api.get(f"/api/v1/inventory/{lait['id']}", headers=alice).json()["quantity"] == 700.0


# --- Défense en profondeur -----------------------------------------------------

def test_api_role_has_no_direct_table_access(database):
    """Même avec ses identifiants, le rôle de l'API ne lit rien sans passer par la RLS.

    `database` : crée la base de test (le test ne dépend plus de l'ordre d'exécution)."""
    url = _url(dbname=TEST_DB, user="fridgewise_api", password=API_PASSWORD)
    with psycopg.connect(url) as conn:
        for table in ("public.inventory_items", "public.profiles", "public.recipes",
                      "public.generation_runs", "public.generation_attempts"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(f"select * from {table}")
            conn.rollback()
        # et en tant qu'utilisateur authentifié, pas d'accès aux mots de passe
        conn.execute("set role authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("select password_hash from auth.users")


def test_batch_estimates_missing_expiry_dates(api, admin, new_user):
    """Produits confirmés après une photo : date estimée par catégorie, enregistrée comme estimation."""
    _, alice, _ = new_user()
    resp = api.post("/api/v1/inventory/batch", headers=alice, json={"items": [
        {"name": "Poulet", "category": "viandes", "quantity": 1, "unit": "kg", "source": "photo"},
        {"name": "Riz", "category": "epicerie_seche", "quantity": 2, "unit": "kg", "source": "photo"},
        {"name": "Eau", "category": "boissons", "quantity": 6, "unit": "l", "source": "photo"}]})
    assert resp.status_code == 201, resp.text

    rows = {r["name"]: r for r in admin.execute(
        "select name, expiry_date, expiry_is_estimated, (expiry_date - current_date) as days "
        "from public.inventory_items where id = any(%s)", ([i["id"] for i in resp.json()],)).fetchall()}
    assert rows["Poulet"]["expiry_is_estimated"] is True and rows["Poulet"]["days"] in (1, 2, 3)
    assert rows["Riz"]["expiry_is_estimated"] is True and 170 <= rows["Riz"]["days"] <= 190
    assert rows["Eau"]["expiry_date"] is None and rows["Eau"]["expiry_is_estimated"] is False

    # GET /inventory trie par péremption : le poulet estimé passe en tête, l'eau sans date à la fin
    names = [i["name"] for i in api.get("/api/v1/inventory", headers=alice).json()]
    assert names == ["Poulet", "Riz", "Eau"]
