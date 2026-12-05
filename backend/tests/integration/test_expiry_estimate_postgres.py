"""Date proposée pour un aliment sans date : l'indicateur « estimée » sur la vraie base."""

from __future__ import annotations

from datetime import date, timedelta


def _in(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def test_estimated_flag_round_trip(api, admin, new_user):
    _, alice, _ = new_user()
    cats = {c["value"]: c["shelf_life_days"] for c in api.get("/api/v1/categories").json()}

    # Confirmation d'une photo : la date proposée (aujourd'hui + durée de la catégorie) est envoyée « estimée »
    resp = api.post("/api/v1/inventory/batch", headers=alice, json={"items": [
        {"name": "Tomates", "quantity": 4, "unit": "unit", "category": "legumes",
         "expiry_date": _in(cats["legumes"]), "expiry_is_estimated": True, "source": "photo"},
        {"name": "Jus", "quantity": 1, "unit": "l", "category": "boissons", "source": "photo"},
    ]})
    assert resp.status_code == 201, resp.text
    tomates, jus = resp.json()
    assert (tomates["expiry_date"], tomates["expiry_is_estimated"]) == (_in(5), True)
    assert (jus["expiry_date"], jus["expiry_is_estimated"]) == (None, False)  # boissons : pas de proposition

    # L'utilisateur corrige la date : elle n'est plus estimée, en base aussi
    patched = api.patch(f"/api/v1/inventory/{tomates['id']}", headers=alice, json={"expiry_date": _in(3)})
    assert patched.status_code == 200 and patched.json()["expiry_is_estimated"] is False
    row = admin.execute("select expiry_date, expiry_is_estimated from public.inventory_items where id = %s",
                        (tomates["id"],)).fetchone()
    assert (row["expiry_date"].isoformat(), row["expiry_is_estimated"]) == (_in(3), False)
