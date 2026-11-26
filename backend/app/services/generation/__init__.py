"""Génération et validation des repas (membre 4) : logique pure, aucun accès à la base.

Toutes les erreurs ont la même forme que celles de POST /recipes (membre 2) :
    {"field": "ingredients.2.quantite", "code": "insufficient_stock", "message": "..."}
Elles sont renvoyées telles quelles au LLM lors d'une régénération.
"""
