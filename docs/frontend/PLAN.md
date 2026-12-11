# Plan de progression du frontend (Membre 1)

Référence : *FridgeWise — Organisation du développement (v2)*. Ce plan découpe le travail du
Membre 1 en **10 pièces**. Chaque pièce est livrée par une Pull Request distincte vers `develop`,
testée, puis démontrée avant de passer à la suivante.

## Principes qui guident chaque pièce

1. **Fidèle au projet.** Chaque écran correspond à un élément présenté le 30 octobre. Le frontend
   affiche et fait confirmer : il ne décide jamais d'une quantité, d'une date ou d'une opération de
   stock (règle « le LLM propose, le logiciel vérifie, l'utilisateur confirme »).
2. **Intégrable dès le premier jour.** Le frontend ne parle qu'au backend, exclusivement via
   `fridgewise_ui/api/`. Un **backend simulé** respectant `docs/api-contracts.md` permet d'avancer
   sans attendre les autres modules. On bascule vers le vrai backend par une variable
   d'environnement, sans toucher aux vues.
3. **Contrats d'abord.** Les modèles Pydantic du frontend reprennent mot pour mot les modèles de
   données du document v2. Tout écart découvert est remonté à l'équipe (section « Points à faire
   trancher ») plutôt que contourné en silence.
4. **Testé avant d'avancer.** Une pièce n'est terminée que si ses critères de sortie sont verts :
   `ruff`, `pytest` (AppTest pour les écrans, `httpx.MockTransport` pour le client) et une
   vérification manuelle dans le navigateur.
5. **Sécurité par conception.** Aucun secret côté frontend ; jeton uniquement en session ; aucun
   rendu HTML de texte venant de l'utilisateur ou du LLM ; type et taille des images vérifiés avant
   envoi (et revérifiés par le backend).

## Vue d'ensemble

| # | Pièce | Écrans / couches | Dépend de | Cible |
|---|---|---|---|---|
| 1 | Socle | Navigation, état de session, registre d'écrans, CI | — | 20 nov. ✅ |
| 1b | Système de design | Thème clair/sombre, polices, composants, animations, mode démo | — | 24 nov. ✅ |
| 2 | Contrats et client API | Modèles Pydantic, client httpx, erreurs, backend simulé | Membre 2 | 25 nov. ✅ |
| 3 | Authentification | Connexion, inscription, déconnexion, expiration (401) | Membre 2 | 25 nov. ✅ |
| 4 | Inventaire | Vues par emplacement, tri, badges de péremption, CRUD, consommation partielle | Membre 2 | 25 nov. ✅ |
| 5 | Ajout par photo | Caméra / fichier, appel d'extraction, écran de confirmation éditable | Membres 2 et 3 | 26 nov. ✅ (extraction simulée) |
| 6 | Profil | Restrictions, préférences, temps maximal | Membre 2 | 26 nov. ✅ |
| 7 | Tableau de bord | Suggestion selon l'heure, « à consommer en priorité » | Membres 2 et 4 | 26 nov. ✅ (sans IA) |
| 8 | Repas et recette | Repas sur demande, recette justifiée, « J'ai préparé ce repas », note 1–5 | Membres 2 et 4 | ✅ 1er déc., justification et note le 8 déc. |
| 9 | Plat ciblé et épicerie | Classement des ingrédients, substituts, liste d'épicerie | Membre 4 | épicerie ✅ 26 nov. ; plat ciblé ✅ 1er déc. |
| 10 | Qualité et démo | Messages d'erreur, accessibilité, test utilisateurs, scénarios de démo | Tous | 6 déc. |

Les dates sont une proposition : l'examen du 4 décembre réduit la semaine 4. Les bonus
(notifications, code-barres, inventaire partagé) ne démarrent qu'après la pièce 9.

## Détail des pièces

### Pièce 1 — Socle ✅

- **Livré :** structure `frontend/`, `app.py` avec `st.navigation` dynamique, registre déclaratif
  des 11 écrans (`fridgewise_ui/navigation.py`) avec l'endpoint consommé par chacun, état de
  session centralisé (`fridgewise_ui/state.py`), écrans provisoires, configuration Streamlit, CI.
- **Critères de sortie :**
  - un anonyme ne voit que Connexion et Inscription ; une URL directe vers un écran privé retombe
    sur la connexion ;
  - une session authentifiée voit les 5 sections et atterrit sur le tableau de bord ;
  - chaque écran s'affiche sans exception ; `ruff` et `pytest` passent.

### Pièce 1b — Système de design ✅

- **Livré :** thème natif clair/sombre (`.streamlit/config.toml`), polices Inter et Fraunces
  auto-hébergées (`static/fonts`, licence OFL), jetons (`fridgewise_ui/design/tokens.py`),
  feuille de style limitée aux classes stables `.st-key-fw-*` (apparition, survol, cascade,
  squelettes, respect de `prefers-reduced-motion`), composants (carte d'aliment, badge de
  péremption, tuile de statistique, état vide, chargement), logo, écran de connexion mis en
  page, mode démo (`FRIDGEWISE_DEMO=1`) avec galerie du système de design.
- **Alignement backend :** le badge affiche directement `expiry_status` (`expired`,
  `expiring_soon`, `ok`, `unknown`) calculé par le backend ; les noms de paramètres des
  composants suivent le contrat (`name`, `quantity`, `unit`, `expiry_is_estimated`…).
- **Critères de sortie :** contrastes WCAG calculés par les tests (texte ≥ 4,5:1, composants
  ≥ 3:1, texte blanc des boutons primaires ≥ 4,5:1) ; mode démo absent par défaut ; rendu
  vérifié en clair, sombre et mobile (390 px).

### Pièce 2 — Contrats et client API ✅

**Livré (25 nov.) :** `fridgewise_ui/contracts/` calqué sur les schémas du backend ;
`fridgewise_ui/api/` avec `HttpApi` (jeton par requête, rafraîchissement unique sur
`token_expired`, erreurs typées, réponses validées), `MockApi` fidèle au contrat, `get_api()`
selon `FRIDGEWISE_API_MODE` ; indicateur de liaison dans la barre latérale ; bouton démo
connecté au compte `demo@fridgewise.dev`. Garde-fou : `tests/test_contracts.py` compare nos
modèles à l'instantané OpenAPI du backend (`scripts/update_openapi_snapshot.py`). Vérifié
contre le vrai backend : `tests/integration` (10 tests, ignorés sans
`FRIDGEWISE_INTEGRATION_URL`).

**Plan initial :**


- **Livré :** `fridgewise_ui/contracts/` (article d'inventaire, profil, recette, ingrédient,
  enveloppe d'erreur, unités et emplacements canoniques) ; `fridgewise_ui/api/` avec une interface
  unique, une implémentation httpx (délai de lecture long pour les appels LLM, jeton passé par
  requête, jamais mis en cache) et un backend simulé en mémoire avec un jeu de données de
  démonstration ; correspondance code d'erreur → message en français.
- **Intégration :** les chemins et formats sont ceux du tableau « Contrats d'intégration » du
  document v2. Configuration : `FRIDGEWISE_API_MODE=mock|http`, `FRIDGEWISE_BACKEND_URL`.
- **Critères de sortie :** chaque code HTTP du contrat (400, 401, 403, 404, 422, 502) et chaque
  erreur réseau donnent une `ApiError` typée ; les réponses du backend simulé valident les
  modèles ; une réponse non conforme au contrat est rejetée.

### Pièce 3 — Authentification ✅

**Livré (25 nov.) :** connexion et inscription branchées sur `/auth/login` et `/auth/signup`
(traitement dans le rappel du bouton : le courriel reste rempli en cas d'erreur, le mot de
passe est effacé de l'état des widgets dans tous les cas), validation immédiate (courriel,
8 à 128 caractères, confirmation), message de bienvenue, compte affiché dans la barre
latérale, déconnexion en écran dédié (`views/logout.py`) avec révocation côté serveur,
`handle_api_error` qui renvoie à la connexion avec un message quand la session expire.
Sécurité : `fridgewise_ui/text.escape_md` neutralise le Markdown et les liens automatiques
dans tout texte venant de l'utilisateur, du backend ou du LLM (vérifié dans le navigateur :
aucune image externe chargée, aucun lien créé). Testé contre le vrai backend (connexion,
mauvais mot de passe, inscription).

**Plan initial :**


- **Livré :** formulaires de connexion et d'inscription (`st.form`, validation du courriel),
  déconnexion, purge de session et retour à la connexion sur tout 401.
- **Critères de sortie :** parcours connexion → tableau de bord → déconnexion testé ; mauvais
  identifiants → message clair sans divulguer si le compte existe ; mot de passe jamais conservé
  en session.

### Pièce 4 — Inventaire ✅

**Livré (25 nov.) :** liste triée par le backend, compteurs (en stock, bientôt périmés,
expirés), recherche insensible aux accents, filtres par statut et par catégorie (catégories
de `GET /categories`, mises en cache car identiques pour tous), cartes avec badge et date
« estimée », et quatre fenêtres : ajouter, modifier (seuls les champs changés partent dans le
`PATCH`, la quantité toujours avec son unité), « J'en ai utilisé » (un quart, la moitié,
tout ; « tout » supprime le lot), supprimer avec confirmation. Fenêtres mémorisées dans la
session et fermées explicitement (validation, annulation, croix) : robustes et testables.
Testé contre le vrai backend (affichage du seed, ajout puis suppression par l'interface).
**Reste ouvert :** filtre par emplacement, en attente du champ `location` côté backend.

**Plan initial :**


- **Livré :** onglets frigo / congélateur / garde-manger, tri par date de péremption, recherche,
  badges *Expiré / Urgent / Bientôt / OK* (icône + texte + couleur, jamais la couleur seule),
  mention « estimée » pour les dates FoodKeeper, formulaire d'ajout manuel, modification,
  suppression avec confirmation, consommation partielle (¼, ½, tout).
- **Critères de sortie :** seuils de péremption testés aux bornes ; les unités proposées sont
  uniquement `g`, `ml`, `unite` ; toute écriture passe par l'API.

### Pièce 5 — Ajout par photo et confirmation ✅ (extraction simulée)

**Livré (26 nov.) :** photo (caméra) ou import, contrôle de l'image par son contenu,
étapes affichées pendant l'analyse, écran de confirmation modifiable (`st.data_editor`) :
produits à vérifier en tête avec la raison (« quantité », « incertain »), ajout et
suppression de lignes, revalidation avant `POST /inventory/batch` (vraie route, testée
contre le backend). Sans la route `/ai/extract`, l'écran affiche un message clair et
renvoie vers la saisie manuelle. **À brancher :** la route du membre 3 (aucun changement
d'écran prévu si elle respecte la section 7 du contrat).

**Plan initial :**


- **Livré :** caméra ou import (JPEG, PNG, WebP, 8 Mo max), indicateur d'étapes pendant
  l'extraction, écran de confirmation `st.data_editor` (lignes incertaines en premier, compteur
  « N champs à vérifier », ajout et suppression de lignes), enregistrement via
  `POST /api/v1/inventory/confirm`, repli vers la saisie manuelle en cas d'échec.
- **Critères de sortie :** rien n'est enregistré sans clic explicite ; les corrections sont
  revalidées par Pydantic avant envoi ; une erreur 422 ou 502 conserve la photo et propose de
  réessayer.

### Pièce 6 — Profil ✅

**Livré (26 nov.) :** prénom, taille du foyer, régimes et ingrédients à éviter (suggestions
plus saisie libre), temps maximal ou « pas de limite » ; seuls les champs modifiés partent
dans `PATCH /profile`. Testé contre le vrai backend (modification puis restauration).

**Plan initial :**


- **Livré :** restrictions et préférences (listes), temps maximal de préparation, sauvegarde via
  `PUT /api/v1/profile`.
- **Critères de sortie :** chargement et sauvegarde testés ; valeurs invalides refusées avant envoi.

### Pièce 7 — Tableau de bord ✅ (partie sans IA)

**Livré (26 nov.) :** salutation et moment de repas selon l'heure du navigateur, carte
« Idée de … » (annonce la suggestion et cite les aliments qui expirent), compteurs dont
« à acheter », jusqu'à 5 aliments à consommer en priorité, raccourcis, accueil d'un
inventaire vide. **À brancher :** la suggestion du membre 4 dans la carte « Idée de … »
quand sa route de génération sera exposée.

**Plan initial :**


- **Livré :** suggestion du moment (type de repas déterminé par le backend) dans un fragment isolé
  avec repli « Suggestion indisponible, réessayer » ; 5 aliments à consommer en priorité ; accès
  rapides.
- **Critères de sortie :** une panne du service de génération n'empêche pas l'affichage du reste
  du tableau de bord.

### Thème « Nuit gourmande » (8 décembre)

Direction C retenue par l'équipe parmi trois maquettes. Thème sombre unique (il ne
dépend pas du réglage de la machine qui projette) : nuit #13111C, citron #B8F25B pour
l'action, violet #A99BFF, pêche et abricot pour l'urgence ; titres en Sora, texte en
Manrope (auto-hébergées, OFL). Animations en CSS seul (`design/styles.css`) : cartes en
verre dépoli qui apparaissent en cascade, compteurs qui défilent jusqu'à leur valeur,
anneaux de fraîcheur qui se remplissent selon l'urgence, bordure aurore autour de la
suggestion et du formulaire de génération, halo violet qui respire. Tout s'arrête si
l'utilisateur préfère moins de mouvement. Contrastes vérifiés par les tests (texte
>= 4,5:1 ; libellé sombre imposé sur les boutons citron, 14:1).

### Écarts du 5 décembre réglés le 8 décembre

Liste de `docs/generation-contrat-frontend.md`, section 8 :

| # | Réglé |
|---|---|
| F1, F5 | Carte « Que manger maintenant ? » branchée sur `POST /recipes/suggestion` (fragment isolé, au clic, titre d'après le `meal_type` reçu, « Autre suggestion » écarte la précédente) ; salutation alignée (dîner jusqu'à 14 h 59) |
| F6, F7 | `suggest_recipe`, `rate_recipe`, nouveaux champs de `Recipe` ; instantané OpenAPI régénéré |
| F9 | Plus d'invitation à réessayer après un délai dépassé ou une coupure |
| F12 | Justification, facultatifs avec substitut, lot disparu, note de 1 à 5 sur l'écran Recette |
| F13 | Plat ciblé : plus de présélection ni de bouton « facultatifs » ; après un échec, seules les lignes restantes sont renvoyées |
| B6 | `empty_inventory` : message et lien vers l'inventaire |
| PR #20 | Dates proposées (`shelf_life_days`) dans la confirmation photo |

F8 (lire `details` quand c'est un objet) n'est pas fait : il ne sert qu'à afficher `log_id`,
que le contrat demande de ne pas montrer.

### Pièce 8 — Repas sur demande et recette ✅

**Livré (1er déc.) :** type de repas (prérempli selon l'heure) et temps disponible, rappel
du profil appliqué, génération au clic seulement (`POST /recipes/generate`, aucun nouvel
essai automatique), erreurs `generation_failed`, `llm_unavailable`, `invalid_recipe` et
délai dépassé affichées comme message clair avec un conseil, jamais comme recette.
Recettes proposées à rouvrir. Vue Recette : ingrédients avec le stock disponible, étapes
à cocher, mention « générée par IA », fenêtre « J'ai préparé ce repas » qui récapitule
les retraits avant confirmation (bouton actif selon `can_consume`), « Pas cette fois »,
ajout des manquants à la liste (une seule fois), volet « Comment l'IA a produit cette
réponse » (tentatives et erreurs du validateur). Testé contre le vrai backend (LLM simulé).
**Ajouté le 8 décembre :** « Pourquoi cette recette ? », facultatifs avec substitut, lot
disparu, note de 1 à 5.

**Plan initial :**


- **Livré :** formulaire type de repas et temps disponible ; vue Recette : « Pourquoi cette
  recette ? », ingrédients groupés par statut, étapes à cocher, mention « recette générée par IA » ;
  modale « J'ai préparé ce repas » récapitulant les décréments avant confirmation ; note de 1 à 5.
- **Critères de sortie :** aucun décrément sans confirmation ; erreur 422 (sortie invalide après
  régénération) affichée comme message clair, jamais comme recette.

### Pièce 9a — Liste d'épicerie ✅

**Livré (26 nov.) :** ajout (le backend fusionne les doublons et convertit les unités),
case « dans le panier », « Acheté » qui range l'article dans l'inventaire (catégorie,
quantité, date facultative), retrait d'un article ou de tous les articles cochés, mention
« pour une recette ». Testé contre le vrai backend (ajout, achat, nettoyage).

### Pièce 9 — Plat ciblé et liste d'épicerie ✅

**Livré (1er déc.) :** saisie du plat (vide refusé avant l'appel), trois listes
(disponibles, manquants obligatoires, manquants facultatifs avec substitut), recette
verrouillée tant que `complete` vaut `false` (décision du backend, aucun calcul local),
articles à ajouter avec les obligatoires présélectionnés, ajout une seule fois par
résultat (un second ajout additionnerait les quantités), volet de trace de génération.
Testé contre le vrai backend (LLM simulé).

**Plan initial :**


- **Livré :** saisie du plat, trois listes (disponibles, manquants obligatoires, manquants
  facultatifs + substitut), recette verrouillée tant qu'un obligatoire manque, bouton
  « Ajouter les manquants à la liste », liste d'épicerie groupée par catégorie avec cases à cocher.
- **Critères de sortie :** le verrouillage dépend du classement renvoyé par le backend, pas d'un
  calcul local.

### Pièce 10 — Qualité, évaluation et démo

- **Livré :** revue de tous les messages d'erreur, passe d'accessibilité (clavier, contraste
  ≥ 4,5:1), test auprès de 5 à 10 étudiants (indicateur de satisfaction), scénarios de la
  démonstration du 11 décembre.
- **Critères de sortie :** parcours complet démontré contre le vrai backend.

## Mise à jour après le récap backend (Hassimiou, PR `feature/inventory`)

Réglés par le backend : authentification (`/auth/signup|login|refresh|logout|me`), taille du
foyer dans le profil, seuil « bientôt » (3 jours, `expiry_status` calculé côté serveur),
enregistrement après photo (`POST /inventory/batch`, 50 aliments max), `PATCH /profile`,
unités canoniques `g`, `ml`, `unit`, code 409 sur `/recipes/{id}/consume`, rafraîchissement
sur `token_expired`.

Encore ouverts pour le frontend (message envoyé à l'équipe) : note de 1 à 5 sans endpoint ;
justification et ingrédients facultatifs avec substitut absents du format de recette ;
champ d'emplacement (frigo, congélateur, garde-manger) non
mentionné dans le récap, à confirmer ; catégories en liste fermée (recommandé) ; champ
`confidence` retiré par le frontend avant `POST /inventory/batch` (recommandé).

## Points à faire trancher par l'équipe (version initiale)

Écarts relevés dans le document v2 qui touchent le frontend. À régler par PR sur
`docs/api-contracts.md` avant la pièce concernée.

| # | Point | Proposition du frontend | Concerne | Avant la pièce |
|---|---|---|---|---|
| 1 | Aucun endpoint d'authentification dans le contrat, alors que le frontend ne doit parler qu'au backend | `POST /api/v1/auth/signup`, `POST /api/v1/auth/login` (renvoie `access_token`, `user_id`, `email`) | Membre 2 | 3 |
| 2 | Format des champs incertains dans la réponse de `/ai/extract` non défini | `champs_incertains: list[str]` par produit (noms de champs) | Membre 3 | 5 |
| 3 | Seuils d'alerte de péremption non définis | *Urgent* ≤ 3 jours (aligné sur l'indicateur anti-gaspillage), *Bientôt* 4 à 7 jours ; calculés par le backend ou par une fonction partagée | Membres 2 et 4 | 4 |
| 4 | Consommation partielle hors repas non prévue | `PATCH /api/v1/inventory/{id}` avec la nouvelle quantité | Membre 2 | 4 |
| 5 | Le format de recette n'a pas d'`id`, alors que `/recipes/{id}/consume` et `/rating` en exigent un | Le backend attribue un `id` à chaque proposition journalisée et le renvoie | Membres 2 et 4 | 8 |
| 6 | Ajout des manquants à la liste d'épicerie : charge utile de `POST /shopping-list` non définie | Liste d'objets `{nom, quantite, unite}` | Membre 4 | 9 |
| 7 | Nombre de portions absent du profil | Champ `portions` (entier ≥ 1) | Membres 2 et 4 | 6 |
| 8 | Source unique des modèles Pydantic | Un paquet partagé importé par le backend et le frontend, ou génération depuis l'OpenAPI de FastAPI | Tous | 2 |
