# Correctifs du 10 décembre 2026 : chasse aux bugs de bout en bout

Rédigé par Mouctar (membre 3) avec l'aide de Claude, la veille de la présentation. Méthode : une
relecture du code du frontend et du backend, puis un parcours de l'application dans un vrai navigateur
(vrai backend et vraie base, générateur et lecteur d'images en mode simulé) : inscription, connexion,
profil, inventaire, liste d'épicerie, recette, plat ciblé, photo de 12 Mo. **Rien n'a changé dans le
backend de production** : les corrections sont dans le frontend, plus un correctif de test côté
backend. Les trois autres membres sont invités à relire (après `pip install -r frontend/requirements.txt`
pour HEIC ; voir « À relire par qui » en bas).

## Bugs corrigés

| # | Gravité | Ce qu'on voyait | Cause | Correction |
|---|---------|-----------------|-------|------------|
| 1 | Élevée | Un produit présent 2 ou 3 fois sur un reçu donnait 2 ou 3 lignes distinctes, impossibles à regrouper à l'écran de confirmation | Rien ne comparait les lignes entre elles ; la suppression native du tableau était peu visible | Un encadré signale les doublons avec un aperçu, et **Fusionner les doublons** additionne les quantités. Une case **Retirer** par ligne permet de ne pas enregistrer un produit |
| 2 | Élevée | Après avoir supprimé une ligne du tableau de confirmation, les dates **estimées** des lignes suivantes étaient enregistrées comme des dates **exactes** | `keep_user_dates` comparait chaque ligne éditée à la ligne d'origine de même rang : après une suppression, tout était décalé | La comparaison utilise l'index d'origine que `st.data_editor` conserve (`ids`) |
| 3 | Élevée | Une photo de plus de 5 Mo était refusée (« Image trop lourde ») alors que beaucoup de photos de téléphone dépassent cette taille | Limite de 5 Mo appliquée au téléversement, copiée de celle du backend | Le frontend accepte jusqu'à 25 Mo et réduit la photo en JPEG (côté long 2000 px puis moins) avant l'envoi. Le backend garde sa limite de 5 Mo |
| 4 | Moyenne | Le tableau de bord disait « C'est l'heure du collation » | Le même gabarit « du … » servait pour tous les repas ; « collation » est féminin | `MealMoment.phrase` : « du souper », « de la collation » |
| 5 | Moyenne | La suggestion écrivait « Rôti de palette, Rôti de palette, Baguette » et citait des aliments **périmés** comme « à utiliser en priorité », alors que le générateur les refuse | Aucun dédoublonnage des noms ; la liste prenait aussi les aliments expirés | `unique_names` : seulement « bientôt périmés », sans doublons. Même correction sur « Repas sur demande » |
| 6 | Faible | 1 260 g s'affichait « 1,3 kg » | Arrondi à une décimale | Deux décimales au plus : « 1,26 kg » |
| 7 | Moyenne (équipe) | Avec `backend/.env` en `real`, deux tests du backend échouaient, et d'autres auraient pu appeler la vraie API (coût) | Les tests lisaient `.env` et les variables de la machine | Fixture automatique dans `backend/tests/conftest.py` : les tests ignorent `.env` et ces variables |
| 8 | Moyenne | Les photos HEIC/HEIF des iPhone (réglage « haute efficacité ») étaient refusées | Format absent de la liste acceptée, et le backend ne le lit pas | `pillow-heif` les convertit en JPEG dans le frontend avant l'envoi. Sans la bibliothèque, un message clair demande un export en JPEG |
| 9 | Moyenne | « J'en ai utilisé » : la moitié de 17 œufs laissait « 8,5 u. » | Pourcentage appliqué tel quel, même aux produits comptés à l'unité | `remaining_after(..., unit)` : reste entier pour les produits à l'unité (9), toujours au moins une unité consommée ; un produit unique (un pain) peut rester entamé (0,5) |
| 10 | Moyenne | Sur une recette **déjà préparée**, l'aliment qu'elle venait d'épuiser s'affichait « Retiré de l'inventaire depuis la création de la recette » (icône rouge) | L'état des ingrédients comparait la recette au stock d'aujourd'hui | Une recette préparée affiche « Utilisé pour ce repas » pour chaque ingrédient |
| 11 | Moyenne | Après préparation (ou écartement) d'une recette suggérée, le tableau de bord continuait à la proposer | La suggestion reste en mémoire de session | `forget_suggestion` l'efface dès que la recette est préparée ou écartée |
| 12 | Faible | À la confirmation d'un reçu, « N produit(s) à vérifier » restait affiché après avoir retiré la ligne concernée ou rempli sa quantité | Le compte était fait sur les lignes d'origine | Le compte suit les corrections de l'utilisateur |
| 13 | Faible | Le tableau de confirmation dépassait de l'écran : « Estimée » et « Retirer » n'étaient visibles qu'en le faisant défiler | Colonnes trop larges pour la mise en page centrée | Largeurs fixes réduites : tout tient dans la largeur |
| 14 | Faible | Messages terminant par « 9 u.. » (deux points) | Le point de l'abréviation « u. » s'ajoutait à celui de la phrase | Point final retiré de ces deux messages |
| 15 | Moyenne | Plat ciblé : après avoir acheté un ingrédient manquant, il fallait retaper le plat pour que l'appli le voie en stock | Bouton « Revérifier mon inventaire » : même plat, inventaire d'aujourd'hui, sans retaper |

### Règle de fusion des doublons (point 1)

- Deux lignes sont des doublons si leur nom est le même sans tenir compte des accents, de la casse,
  de la ponctuation ni d'un « s » final (« Bananes », « banane »), **et** si leurs unités sont de
  la même famille (g et kg ; ml et l ; unités). Du riz en kg et du riz à l'unité ne sont pas fusionnés.
- Les quantités sont additionnées avec conversion (1 l + 500 ml = 1 500 ml). La date la plus proche
  est gardée (la plus prudente), avec son caractère « estimée ».
- Rien n'est fusionné sans clic. Une ligne cochée « Retirer » n'entre ni dans un doublon, ni dans
  l'enregistrement (la numérotation « Ligne N » des erreurs reste celle du tableau).

## Ce qui n'est pas un bug, ou n'est pas corrigé, et pourquoi

- **Pendant le développement, enregistrer un fichier du frontend déconnecte (n'arrive pas en
  usage normal).** Streamlit recharge les modules, la classe de la session change et l'ancienne
  session n'est plus reconnue. Conséquence pratique : **ne modifier aucun fichier pendant la
  démonstration**, et relancer `streamlit run` avant.
- **Textes en anglais venant de Streamlit lui-même** : « Select all » dans les listes à choix
  multiples, « Choose an option » dans les listes déroulantes, « 25MB per file • JPG, PNG… » sous
  le sélecteur de fichier, « yyyy · mm · dd » dans les champs de date, et l'infobulle du navigateur
  « Enter a valid email address ». Non traduisibles simplement.

- **Un rafraîchissement du navigateur (F5) déconnecte : non corrigé.** La session ne vit que dans
  `st.session_state`. La garder demanderait d'écrire le jeton de rafraîchissement dans un cookie
  lisible par JavaScript, et ce jeton est à usage unique (il change à chaque renouvellement) : un
  choix de sécurité et d'architecture à décider ensemble, pas un correctif à pousser la veille de la
  démonstration. En démo : ne pas rafraîchir la page. Proposé pour après la présentation.
- **Format des dates `AAAA-MM-JJ` : pas un bug.** C'est le format officiel au Québec (norme ISO).
- **Plusieurs lots du même produit en cartes séparées : voulu.** Deux lots ont souvent des dates de
  péremption différentes ; les fusionner à l'inventaire ferait perdre la date la plus proche. Seule
  la confirmation d'un reçu fusionne (point 1), parce que là c'est une même facture.
- **Délais** : le frontend attend 90 s ; le backend peut attendre plus longtemps dans le pire cas
  (reprises du SDK). Les appels normaux durent 4 à 20 s et l'écran affiche déjà un message dédié
  (« la recette a peut-être quand même été enregistrée »). Laissé tel quel : l'allonger bloquerait
  l'écran plus longtemps.
- **Icône ✦ et « Raccourcis » du tableau de bord** : choix de design du membre 1, acceptés par le groupe.

## Comment vérifier

```
cd frontend && python -m pytest -q          # 443 réussis, 12 ignorés (tests contre un vrai backend)
cd backend  && python -m pytest -q          # 443 réussis, 36 ignorés (PostgreSQL)
```

Les tests du backend passent aussi avec un `backend/.env` en `real` (point 7).

À la main (backend et frontend lancés) :

1. Ajouter par photo un reçu où un produit apparaît plusieurs fois (ou, en mode simulé, modifier
   deux noms pour qu'ils soient identiques) : l'encadré « produit(s) en double » apparaît ; cliquer
   **Fusionner les doublons** ; cocher **Retirer** sur une ligne : le bouton compte une ligne de moins.
2. Ajouter par photo une image de plus de 5 Mo ou une photo HEIC d'iPhone : elle est analysée (l'écran
   indique « Photo adaptée (réduite ou convertie en JPEG) avant l'envoi… »).
3. Le tableau de bord, le soir : « C'est l'heure de la collation. »
4. Inventaire, « Utilisé », « La moitié » sur 17 œufs : « Il restera 9 u. ».
5. Préparer une recette, puis rouvrir la recette : « Utilisé pour ce repas » sur chaque ingrédient.

## Ce qui n'a pas été vérifié

- Parcours fait dans un vrai navigateur avec le générateur et le lecteur d'images **simulés**
  (`fake`) : aucun appel réel à Claude pendant ces essais. Le comportement avec Claude Haiku n'a
  pas été retesté après ces correctifs.
- Non essayés dans le navigateur : la prise de photo par caméra, une photo HEIC réelle (testée
  seulement avec une image HEIC fabriquée dans les tests), la fusion des doublons (testée par les
  tests automatiques `AppTest`, le tableau de confirmation est un composant difficile à piloter à
  la souris), le comportement quand le backend s'arrête en cours d'usage, et l'affichage sur
  téléphone.
- La réduction de photo a été testée avec des images de bruit, pas avec de vraies photos de reçu :
  le texte reste-t-il lisible à 2000 px ? À vérifier sur un reçu photographié en haute résolution
  (ce n'est pas mesuré avec le banc d'essai de `docs/evaluation.md`).

## Fichiers modifiés

Frontend : `fridgewise_ui/extraction.py` (fusion, prepare_image, alignement des lignes),
`views/confirm_extraction.py`, `views/add_items.py`, `fridgewise_ui/dashboard.py`,
`views/dashboard.py`, `views/meal_on_demand.py`, `views/inventory.py`, `views/recipe.py`, `views/target_dish.py`,
`fridgewise_ui/inventory.py`, `fridgewise_ui/recipes.py`, `fridgewise_ui/design/tokens.py`,
`fridgewise_ui/state.py` (clés `CONFIRM_WORK`, `forget_suggestion`), `.streamlit/config.toml` (`maxUploadSize` 25),
`requirements.txt` (`pillow-heif` pour HEIC, `pillow` déjà requis par Streamlit) et les tests associés.
Backend : `tests/conftest.py` uniquement.

## À relire par qui

- **Membre 1 (frontend)** : `extraction.py`, `confirm_extraction.py`, `add_items.py`, `dashboard.py` ;
  regarder l'écran de confirmation dans un vrai navigateur.
- **Membre 2 (backend, relecteur)** : la fixture de `conftest.py`, la limite de 25 Mo dans
  `config.toml` (le backend reste à 5 Mo), et l'ajout de `pillow` dans `requirements.txt`.
- **Membre 4 (génération)** : le point 5 (le tableau de bord n'envoie plus d'aliments périmés comme
  « à utiliser en priorité »), à confronter à la règle 2 du prompt de génération.
