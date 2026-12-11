"""Interface commune à tous les fournisseurs de LLM.

Le reste du module ne dépend que de LLMClient : aucun fournisseur précis n'est
importé ailleurs. Le choix se fait par LLM_PROVIDER (voir settings.py).

Le client ne fait qu'une chose : envoyer des messages et renvoyer le texte brut.
Il ne parse pas le JSON et ne valide rien : c'est le rôle du validateur.
"""

from __future__ import annotations

from typing import Literal, Protocol, TypedDict


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMUnavailableError(Exception):
    """Le fournisseur n'a pas répondu (panne, délai, configuration absente).

    Traduite en HTTP 502 `llm_unavailable` par le routeur. À distinguer d'une
    réponse reçue mais invalide, qui déclenche une régénération.
    """


class LLMClient(Protocol):
    #: Nom court du fournisseur, conservé dans le journal des tentatives
    provider: str

    def complete(self, messages: list[Message]) -> str:
        """Envoie la conversation et renvoie la réponse brute (normalement du JSON).

        Lève LLMUnavailableError si le fournisseur ne répond pas.
        """
        ...
