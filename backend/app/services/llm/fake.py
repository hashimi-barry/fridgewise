"""Client LLM simulé : aucun appel réseau.

Deux usages :
- tests : une file de réponses prédéfinies, renvoyées dans l'ordre. Un élément
  qui est une exception est levé au lieu d'être renvoyé (simuler une panne).
- développement : une fonction `responder(messages) -> str` qui fabrique la
  réponse à partir de la conversation.

Chaque appel est enregistré dans `calls` pour que les tests vérifient ce qui a
été envoyé (ex. la liste des erreurs lors d'une régénération).
"""

from __future__ import annotations

import copy
from collections import deque
from collections.abc import Callable, Iterable

from app.services.llm.client import LLMUnavailableError, Message

Responder = Callable[[list[Message]], str]


class FakeLLMClient:
    provider = "fake"

    def __init__(
        self,
        responses: Iterable[str | Exception] | None = None,
        *,
        responder: Responder | None = None,
    ) -> None:
        if responses is not None and responder is not None:
            raise ValueError("donner soit responses, soit responder, pas les deux")
        self._responses: deque[str | Exception] | None = deque(responses) if responses is not None else None
        self._responder = responder
        self.calls: list[list[Message]] = []

    def complete(self, messages: list[Message]) -> str:
        # Copie : la boucle de régénération peut modifier sa liste ensuite
        self.calls.append(copy.deepcopy(messages))

        if self._responses is not None:
            if not self._responses:
                raise AssertionError("FakeLLMClient : plus de réponse prédéfinie (appel non prévu par le test)")
            item = self._responses.popleft()
            if isinstance(item, Exception):
                raise item
            return item

        if self._responder is not None:
            return self._responder(messages)

        raise LLMUnavailableError("FakeLLMClient sans réponse configurée")

    @property
    def remaining(self) -> int:
        """Réponses prédéfinies non encore utilisées (0 en mode responder)."""
        return len(self._responses) if self._responses is not None else 0
