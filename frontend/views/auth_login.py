"""Écran : Connexion. Contenu livré par une pièce ultérieure du plan."""

from fridgewise_ui.components import page_header, placeholder

page_header("auth_login.py")
placeholder(
    "auth_login.py",
    (
        "Formulaire de connexion (courriel, mot de passe) relayé au backend, qui renvoie "
        "un jeton conservé dans la session."
    ),
)
