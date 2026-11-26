"""Client LLM réel — à brancher quand l'équipe aura choisi le fournisseur.

Pour le brancher :
1. ajouter le SDK du fournisseur dans requirements.txt (demander au membre 2) ;
2. lire la clé dans backend/.env (via settings.py, jamais en dur) ;
3. implémenter complete() : envoyer `messages`, renvoyer le texte brut, et
   traduire toute panne ou dépassement de délai en LLMUnavailableError.
Rien d'autre dans le module n'a besoin de changer.
"""

from __future__ import annotations

from app.services.llm.client import LLMUnavailableError, Message


class RealLLMClient:
    provider = "real"

    def complete(self, messages: list[Message]) -> str:
        raise LLMUnavailableError("Fournisseur LLM réel non configuré (LLM_PROVIDER=real)")
