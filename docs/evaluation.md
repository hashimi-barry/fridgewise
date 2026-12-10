# Évaluation de l'extraction par photo (membre 3)

Rapport de l'évaluation du modèle de vision qui lit les photos d'emballages et de reçus (cours 8IAR201). Il raconte ce qui s'est réellement passé, y compris les échecs du début, les fichiers que nous avons modifiés et les prompts utilisés. Le texte exact des prompts et leur historique sont dans [`evaluation_prompts.md`](evaluation_prompts.md).

## 1. Résumé

- Modèle choisi par l'équipe : **Claude Haiku 5.5** (`claude-haiku-5-5`, 0,10 $ US / 0,50 $ US par million de jetons).
- Objectif fixé : **85 % de bonnes réponses par champ** (nom, quantité, unité, date).
- **Le test n'a pas réussi du premier coup.** Il a fallu trois étapes :
  1. Premier essai sur les reçus : 3 réponses sur 5 inutilisables (réponse coupée).
  2. Premier passage complet avec le prompt v1 : 3 champs sur 4 atteignent l'objectif, **la date non (84 %)**.
  3. Prompt v2 écrit à partir des erreurs : les 4 champs dépassent l'objectif (97 à 99 %).
- Le score de la v2 est **optimiste** : le prompt a été corrigé après avoir vu les erreurs sur les mêmes 20 photos. Ce n'est pas une mesure sur des photos jamais vues.
- Coût total de tous les essais réels : environ **0,05 $ US**.

## 2. Jeu d'évaluation

- **20 photos, 75 produits attendus** : 15 photos d'emballages réels prises en magasin (1 produit chacune) et 5 reçus (60 produits).
- Les reçus ont été fournis par des membres de l'équipe. Les informations personnelles (nom, numéro de carte, adresse, etc.) ont été masquées dans les copies utilisées.
- 4 photos prises en même temps n'ont pas été retenues (dossier `_a_trier`, jamais annotées) : elles ne font pas partie des 20.
- Les **photos ne sont pas sur GitHub** (`data/eval/photos/` est ignoré par git) : elles restent sur l'ordinateur de Mouctar. Les réponses attendues sont dans `data/eval/annotations.json`, avec les règles d'annotation dans le champ `_aide` (kg et L convertis en g et ml, pièces en `unit`, `null` si illisible ou non imprimé, date seulement si imprimée, une ligne de reçu = un produit).

## 3. Méthode de mesure

- Pour chaque produit attendu, on vérifie quatre champs : **nom, quantité, unité, date**. Un produit manqué compte comme une erreur sur les quatre champs.
- Quantité : tolérance de 5 %. Une valeur donnée là où `null` était attendu compte comme une erreur.
- Nom : comparaison normalisée (sans accents ni majuscules, œ → oe), similarité d'au moins 0,8.
- On mesure aussi : produits inventés, taux de JSON invalide, temps de réponse (moyenne et p95), coût (jetons × prix).
- Les mêmes photos et le même prompt sont envoyés à chaque modèle. Programme : `backend/eval/run_eval.py`, connecteurs : `backend/eval/providers.py`.
- Les photos sont envoyées avec la même consigne que celle de l'application. La date du jour de l'évaluation est fixée au **3 décembre 2026** pour que les résultats soient reproductibles.

## 4. Ce qui s'est passé, étape par étape

### Étape 1 : mise en route et premier essai (5 reçus)
- Création du compte Anthropic (organisation FridgeWise, crédit de 10 $ CAD, limite de dépense), de la clé de l'évaluation et d'une clé pour chacun des membres 2 et 4.
- Deux problèmes techniques réglés : certificats SSL absents du Python de l'environnement virtuel sur macOS (réglé avec `truststore`) et message d'erreur réseau trop vague (maintenant détaillé, sans jamais afficher la clé).
- **Résultat : 3 reçus sur 5 en échec (JSON invalide), 30 % de bonnes réponses par champ.** Les trois reçus en échec étaient les plus longs (11, 15 et 16 produits).
- La réponse brute du modèle n'était pas conservée. J'ai ajouté l'enregistrement de la raison d'arrêt et d'un extrait quand le JSON est invalide.
- **Cause : réponses coupées** (limite de 2000 jetons de sortie). Réglage : `max_tokens` 2000 → 4000.
- Nouvel essai sur les reçus : 0 % de JSON invalide, noms 98 %, quantités 90 %, unités 90 %, dates 98 % (coût 0,007 $ US).

### Étape 2 : premier passage complet, prompt v1 (20 photos)

| | Nom | Quantité | Unité | Date |
|---|---|---|---|---|
| Total | 91 % | 87 % | 87 % | **84 %** |
| Emballages (15) | 73 % | 67 % | 67 % | 40 % |
| Reçus (5) | 95 % | 92 % | 92 % | 95 % |

JSON invalide 0 %, 7 produits inventés, temps moyen 4,5 s (p95 9,6 s), coût 0,019 $ US. **L'objectif n'est pas atteint sur la date.**

Erreurs observées :
- **Noms trop longs ou avec marque** : « No Name Cheddar doux (mild cheddar cheese) », « Lait partiellement écrémé 2 % (Natrel, finement filtré) » ; recopie de l'abréviation du reçu (« FAN CAN PINPL »). Le comparateur les compte comme un produit manqué et un produit inventé.
- **Dates non lues alors qu'elles sont imprimées** (5 emballages) : format compact `M-20271103`, ou jour et mois abrégé sans année (`04DE` = 4 décembre).
- **Lot** : « 16 x 100 g » lu comme 16 unités au lieu de 1600 g.
- **Reçu 1** : le modèle répond « 1 unité » pour 5 lignes (3 pilons de poulet, un œuf, le pain) où aucune quantité n'est imprimée et où nous attendions `null`.

### Décision sur les annotations
Pour les 35 lignes de reçus sans quantité imprimée, nous avons gardé `null`. Le modèle a répondu `null` pour 30 d'entre elles, ce que demande le prompt (« ne devine jamais »). Passer à « 1 unité » les 5 seules lignes où il se trompe aurait fait monter le score artificiellement, et passer les 35 aurait transformé les 30 bonnes réponses en erreurs. **Les annotations n'ont pas été modifiées après les résultats.**

### Étape 3 : prompt v2 (20 photos)
Changements dans le prompt, tous motivés par les erreurs ci-dessus :
- Noms courts et génériques, sans marque ni anglais ; abréviations de reçu développées.
- Livres converties en grammes (1 lb = 454 g) ; lot « N x V » = total.
- Dates : formats compacts (AAAAMMJJ) et abréviations de mois bilingues (JA à DE) lus ; si l'année manque, prochaine occurrence à partir de la date du jour.
- Reçus : une ligne sans quantité imprimée reste `null` (« n'invente pas 1 »).
- La date du jour est ajoutée à la consigne utilisateur.

| | Nom | Quantité | Unité | Date |
|---|---|---|---|---|
| Total | **99 %** | **97 %** | **97 %** | **97 %** |
| Emballages (15) | 93 % | 93 % | 93 % | 87 % |
| Reçus (5) | 100 % | 98 % | 98 % | 100 % |

JSON invalide 0 %, 1 produit inventé, temps moyen 4,0 s (p95 9,9 s), coût 0,018 $ US. **Les 4 champs dépassent l'objectif de 85 %.**

Erreurs restantes (3 produits sur 75) :
- `emballage_04` : date du yogourt non lue (attendue 2026-12-29).
- `emballage_06` : « Jus de fruits 100 % » au lieu de « Jus 100 % » (nom jugé différent).
- `recu_04` : « Cheddar » lu 1 unité au lieu de `null`.

## 5. Fichiers modifiés (branche `feature/extraction-eval`)

| Fichier | Modification |
|---|---|
| `backend/app/services/extraction/prompts.py` | Prompt v2 ; nouvelle fonction `build_instruction(today)` (la date du jour est dans la consigne). `INSTRUCTION` est conservée. |
| `backend/app/routers/ai.py` | **Une ligne** (fichier partagé) : l'appel utilise `build_instruction()` au lieu de la constante `INSTRUCTION`. |
| `backend/app/services/extraction/evaluation.py` | La normalisation des noms gère maintenant « œ » (« Œufs » = « oeufs »). Corrigé après le premier jeu de photos. |
| `backend/eval/providers.py` | Connecteurs Anthropic et OpenAI. Certificats du système (`truststore`), erreur réseau détaillée sans la clé, `max_tokens` 4000, raison d'arrêt (`last_stop`). |
| `backend/eval/run_eval.py` | Message d'erreur enrichi quand le JSON est invalide (raison d'arrêt, longueur, extrait), date de référence fixe pour l'évaluation. |
| `backend/tests/test_extraction_evaluation.py` | Tests sur « œ ». |
| `backend/tests/test_extraction_prompts.py` | **Nouveau.** Date du jour dans la consigne, règles du prompt présentes. |
| `data/eval/annotations.json` | Les 20 photos annotées (75 produits). |
| `data/eval/results/haiku.json`, `haiku-v2.json` | Résultats détaillés des deux passages complets (avant / après). |
| `docs/evaluation.md`, `docs/evaluation_prompts.md` | Ce rapport et l'historique des prompts avec leur texte exact. |

`haiku-recus.json` (essai sur les reçus) n'est pas conservé dans le dépôt.

## 6. Ce que chacun peut vérifier chez soi

Les photos sont seulement chez Mouctar, donc seuls les tests qui n'en ont pas besoin peuvent être rejoués par tous :

1. Récupérer la branche, puis dans `backend/` avec l'environnement virtuel : `pytest -q`. Résultat attendu : **406 réussis, 35 ignorés** (avant ces modifications : 403 réussis, 35 ignorés).
2. Vérifier que le banc d'essai lui-même est juste : `python eval/run_eval.py run --provider oracle --label test-banc --allow-missing-photos` doit donner 100 %.
3. Rien à changer dans le `.env` pour ces deux vérifications : garder `LLM_PROVIDER=fake`. Aucun appel payant n'est fait.
4. Relancer l'évaluation réelle demande les photos et la clé : à faire avec Mouctar.

## 7. Limites

- **Petit jeu** : 20 photos, et surtout 15 produits d'emballages. Un seul produit de plus ou de moins change les pourcentages d'environ 7 points sur les emballages.
- **Score optimiste** : le prompt v2 a été écrit en voyant les erreurs de la v1 sur les mêmes photos. Une mesure indépendante demande de nouvelles photos jamais vues.
- **Pas de comparaison avec d'autres modèles** : Haiku passe l'objectif, donc nous n'avons pas testé Sonnet 5.5 ni GPT-5.4 mini. Les connecteurs sont prêts (coût estimé inférieur à 0,50 $ US).
- **Les résultats varient un peu d'un passage à l'autre** (les reçus étaient à 98 % au premier essai, 95 % au passage complet avec le même prompt).
- Les 5 reçus viennent de peu de sources, et les emballages sont des produits courants vendus au Québec : les résultats ne couvrent pas tous les types de reçus ni d'emballages.

## 8. Suite

- Le client de production `RealVisionClient` (`vision.py`) est branché depuis le 9 décembre : avec `VISION_PROVIDER=real`, `/api/v1/ai/extract` envoie la photo à Claude (`LLM_MODEL`, Claude Haiku 5.5 par défaut) avec les réglages de ce banc d'essai (image puis consigne dans un seul message, `max_tokens` 4000, effort par défaut, délai de 90 s), par le SDK `anthropic` comme la génération. L'extraction a sa propre variable : `LLM_PROVIDER=real` (génération) la laisse en mode simulé.
- Ajouter de nouvelles photos pour une mesure indépendante, si le temps le permet.
- Répéter la démonstration avant le 11 décembre.
