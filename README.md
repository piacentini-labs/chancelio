# Chancelio 2.0

Application pour **trouver, trier et suivre des jeux-concours gratuits** accessibles depuis la Belgique, préparer
tes participations et suivre tes gains. Créée par Jessy Piacentini.

Tes données restent sur ton ordinateur. Aucun abonnement, aucune statistique envoyée.

## Démarrage rapide

1. Choisis ta version : installable ou portable, pour Windows ou Linux.
2. Ouvre Chancelio. Depuis le code source : `py -m pip install -r requirements.txt`, puis `Lancer_Chancelio.bat`.
3. **Tableau de bord → Compléter mon profil** (il est chiffré).
4. **Chercher des concours**, puis ouvre **Concours disponibles**.
5. **Participer** : le formulaire s'ouvre et se préremplit. Tu vérifies et tu envoies toi-même.

Voir [Installation et utilisation](docs/INSTALLATION_ET_UTILISATION.md).

## Les rubriques

| Rubrique | Rôle |
|---|---|
| Tableau de bord | Chiffres clés, actions à faire, dates limites, graphiques |
| Recherche de concours | Lancer une recherche, ajouter une adresse, importer une liste, gérer les sources |
| Concours disponibles | Cartes, filtres (lot, valeur, date, organisateur, pays), preuve de chaque information |
| Mes participations | États, preuves, prochaine participation permise, résultats, e-mails des organisateurs |
| Mes gains | Valeur, délai de réclamation, livraison, démarches, vente |
| Automatisation | Concours à faire toi-même ; envoi automatique seulement si le règlement l'autorise |
| Mes comptes | Connexion Google facultative, en lecture seule |
| Notifications | Nouveaux concours, dates limites, confirmations, gains possibles |
| Paramètres | Profil, apparence, IA facultative, arrière-plan, coffre, sauvegardes, journal |

Thèmes clair et sombre, quatre tailles de texte, utilisation au clavier, animations désactivables.

## Règles de sécurité appliquées par le code

- Une seule identité : la tienne. Aucun compte créé, aucun contrôle anti-robot contourné, robots.txt respecté.
- Aucun envoi automatique si tu n'as pas vérifié le règlement **et** s'il ne l'autorise pas explicitement.
- Au moindre doute (contrôle anti-robot, champ inconnu, accord non donné), le concours revient dans « À faire toi-même ».
- Une participation n'est « confirmée » et un gain n'est enregistré qu'avec une preuve.
- La participation est enregistrée **avant** l'envoi : une panne ne provoque jamais de double envoi.
- Limites par concours, par jour et par site.
- **Arrêt d'urgence** : stoppe toutes les connexions et reste actif au redémarrage.
- Profil et accès chiffrés (AES-256-GCM), protégés par la session Windows, le trousseau Linux ou une phrase secrète.
- **Tout supprimer** efface définitivement tes données personnelles de l'ordinateur.
- Les concours payants sont écartés.

## Tests

Double-clique sur `Lancer_tests.bat`. Plus rapide : `py -3.13 -X utf8 outils/tester.py`.

205 tests, dans un dossier temporaire et contre un serveur local : tes données ne sont jamais touchées et aucun site réel n'est contacté.

## Documentation

- [Installation et utilisation](docs/INSTALLATION_ET_UTILISATION.md)
- [Ajouter une source de concours](docs/AJOUTER_UNE_SOURCE.md)
- [Connecter un compte Google](docs/CONNEXION_GOOGLE.md)
- [IA facultative](docs/IA_FACULTATIVE.md)
- [Compiler Chancelio](docs/COMPILER.md)
- [Limites connues](docs/LIMITES_CONNUES.md)

## Structure

```
Lancer_Chancelio.bat              lancement
Lancer_ConcoursAutomatises.bat    interface de la version 1.0, conservée
Lancer_tests.bat                  tests
main.pyw                          point d'entrée
requirements.txt                  bibliothèques (requirements-compilation.txt : outils de compilation)
config/sources_defaut.json        sources du premier lancement
concours/
  db.py, depot.py                 base SQLite, migrations, règles métier
  reseau.py, extraction.py, pdf.py, decouverte.py   recherche et lecture des pages
  analyse.py, fiabilite.py, classement.py           conditions, preuves, intérêt
  formulaires.py, assistant.py, participation_auto.py   préremplissage et participation
  comptes.py, courriels.py        Google en lecture seule, e-mails des organisateurs
  ia.py                           IA facultative : propositions contrôlées
  coffre.py, secrets_locaux.py    chiffrement
  libelles.py, outils.py, journal.py, chemins.py    éléments communs
  bureau/                         interface PySide6
    theme.py                      couleurs, icônes, feuille de style
    composants.py                 cartes, formulaires, tableaux, graphiques
    dialogues.py, pages.py        fenêtres de saisie, neuf rubriques
    application.py                fenêtre principale, tâches de fond
    fenetre_formulaire.py         participation assistée
  interface/                      interface de la version 1.0 (Tkinter)
outils/                           tests rapides, compilation
licences/                         licences des bibliothèques jointes
tests/                            tests
donnees/                          créé au premier lancement, jamais publié
```

Interface : Qt et PySide6, sous licence LGPL v3.
