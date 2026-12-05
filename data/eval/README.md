# Jeu d'évaluation de l'extraction par photo

Sert à comparer les modèles de vision et à mesurer l'objectif de 85 % par champ
(nom, quantité, unité, date). Responsable : membre 3.

## Contenu

- `photos/` : les photos (JPEG, PNG ou WebP, 5 Mo max.). **Ignoré par git** : elles restent
  sur l'ordinateur, jamais dans le dépôt.
- `annotations.json` : la réponse attendue pour chaque photo, écrite à la main. Versionné.
- `results/` : résultats de chaque essai (`<label>.json`). Versionné, sans images.

## Constituer le jeu (cible : 40 photos, 15 à 20 pour commencer)

| Type (`kind`) | Cible | Exemples |
| --- | --- | --- |
| `recu` | 10 à 15 | reçus d'épicerie, anciens ou récents, y compris froissés ou de travers |
| `emballage` | 15 à 20 | produits à la maison, avec et sans date imprimée |
| `frigo` | 5 à 8 | frigo ou garde-manger ouvert |

Varier : éclairage, angle, netteté, langues (français, anglais), produits sans quantité lisible.

## Avant de garder une photo

Flouter ou rogner : nom, adresse, numéro de carte, numéro de membre, code-barres de fidélité.
Une photo qui montre une autre personne ou un document officiel ne doit pas être gardée.

## Annoter

Dans `annotations.json`, une entrée par photo (voir l'exemple) :

- `name` : le nom du produit tel qu'un humain le lirait (la comparaison tolère accents et casse).
- `quantity` et `unit` : ce qui est lisible. Écrire `null` si illisible ou absent : le bon
  comportement du modèle est alors de répondre `null`, pas de deviner.
- `expiry_date` : seulement si une date est imprimée sur la photo, sinon `null`.
- Ne pas annoter taxes, totaux, sacs ni rabais.

## Lancer une évaluation

```bash
cd backend
python eval/run_eval.py run --provider oracle --allow-missing-photos --label test-banc   # doit donner 100 %
python eval/run_eval.py run --provider module:fabrique --label modele-a \
    --price-in 3 --price-out 15        # prix en $ US par million de jetons
python eval/run_eval.py compare ../data/eval/results/modele-a.json ../data/eval/results/modele-b.json
```

## Indicateurs

- **Justesse par champ** : sur les produits attendus, un produit manqué est une erreur sur ses
  quatre champs ; une quantité est juste à 5 % près ; une date ou une quantité devinée à la place
  d'un `null` est une erreur.
- **Produits inventés** : extraits sans équivalent sur la photo.
- **JSON invalide** : part des photos où la réponse n'a pas pu être lue.
- **Temps** (moyenne et p95) et **coût** (jetons × prix).
