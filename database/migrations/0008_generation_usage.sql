-- =============================================================================
-- FridgeWise — Migration 0008 : jetons et coût de chaque appel au LLM (journal)
--
-- Pour le rapport : combien coûte une génération, et combien de jetons consomme
-- chaque tentative (y compris les régénérations). Null en mode simulé (fake),
-- ou quand l'appel n'a pas abouti (erreur réseau).
-- Le coût est une estimation calculée par le backend à partir du tarif public du
-- modèle (app/services/llm/real.py) : ce n'est pas la facture d'Anthropic.
-- =============================================================================

alter table public.generation_attempts
    add column input_tokens  integer check (input_tokens >= 0),
    add column output_tokens integer check (output_tokens >= 0),   -- raisonnement compris
    add column cost_usd      numeric(12, 6) check (cost_usd >= 0);
