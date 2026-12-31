# Chancelio

<img src="concours/bureau/images/chancelio.png" alt="Logo de Chancelio" width="96">

**Trouve, trie et suis des jeux-concours gratuits accessibles depuis la Belgique.**

Chancelio est une application gratuite et open source pour Windows et Linux. Elle cherche des concours, lit leurs conditions, préremplit tes
participations et suit tes gains. Tu vérifies et tu envoies toi-même.

Créée et développée par **Jessy Piacentini** · Éditée par **Piacentini Labs** · Version **0.2.0**, en développement · **GPL-3.0-only**

**[Page de Chancelio](https://jessy-piacentini.com/chancelio)** · [Site de Jessy Piacentini](https://jessy-piacentini.com/) ·
[Tous les logiciels](https://jessy-piacentini.com/logiciels-gratuits)

![Tableau de bord de Chancelio, avec des concours d'exemple](images/tableau-de-bord.png)

> **Chancelio est en phase de développement.** Il peut contenir des erreurs et changer d'une version à l'autre. Sauvegarde tes données
> (**Paramètres → Données et sécurité**) avant une mise à jour.

## Télécharger

Quatre versions, sur la [page des versions](https://github.com/piacentini-labs/chancelio/releases) :

| Système | À installer | Portable |
|---|---|---|
| Windows 10 et 11, 64 bits | `Chancelio-0.2.0-Windows-installateur.exe` | `Chancelio-0.2.0-Windows-portable.zip` |
| Linux 64 bits, Ubuntu 24.04 ou aussi récent | `Chancelio-0.2.0-Linux-x86_64.AppImage` | `Chancelio-0.2.0-Linux-x86_64-portable.tar.gz` |

L'installateur Windows n'est pas signé. Si le Contrôle intelligent des applications de Windows 11 le bloque, garde cette protection et prends la
version portable. Compare l'empreinte du fichier avec `SHA256SUMS.txt`.

## Démarrage rapide

1. Ouvre Chancelio.
2. **Tableau de bord → Compléter mon profil** (il est chiffré).
3. **Chercher des concours**, puis ouvre **Concours disponibles**.
4. **Participer** : le formulaire s'ouvre et se préremplit. Tu vérifies et tu envoies.

## L'histoire du projet

Je voulais créer ce logiciel depuis longtemps, et je l'ai fait. J'ai d'abord construit une première application, ConcoursAutomatisés. Je l'ai
ensuite fait évoluer pas à pas : lecture des règlements, coffre chiffré, nouvelle interface, versions Windows et Linux. C'est devenu Chancelio.

L'historique de ce dépôt commence par cette première application. Son interface est toujours dans le code.

— Jessy Piacentini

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
| Paramètres | Profil, apparence, arrière-plan, coffre, sauvegardes, journal |

Thèmes clair et sombre, quatre tailles de texte, utilisation au clavier, animations désactivables.

![Concours disponibles, en thème sombre, avec des concours d'exemple](images/concours-disponibles.png)

## Tes données et les règles

- Tes données restent sur ton ordinateur. Aucun compte à créer, aucune statistique envoyée. Les connexions facultatives sont désactivées au départ.
- Profil et accès chiffrés (AES-256-GCM), protégés par la session Windows ou une phrase secrète. **Tout supprimer** les efface.
- Une seule identité : la tienne. Aucun contrôle anti-robot contourné, `robots.txt` respecté, concours payants écartés.
- Aucun envoi automatique si tu n'as pas vérifié le règlement **et** s'il ne l'autorise pas explicitement.
- Une participation n'est « confirmée » et un gain n'est enregistré qu'avec une preuve.
- **Arrêt d'urgence** : stoppe toutes les connexions et reste actif au redémarrage.

## Limites

- Interface en français. La recherche lit une liste de sources : elle ne trouve pas tous les concours.
- La lecture des conditions peut se tromper : vérifie toujours le règlement de l'organisateur.
- Beaucoup de concours sont sur Facebook ou Instagram, que Chancelio ne lit pas.
- La connexion Google est testée avec un serveur d'essai, pas encore avec un vrai compte.

Liste complète : [limites connues](docs/LIMITES_CONNUES.md). Chancelio n'est lié à aucun organisateur et ne garantit aucun gain.

## Documentation

- [Installation et utilisation](docs/INSTALLATION_ET_UTILISATION.md)
- [Ajouter une source de concours](docs/AJOUTER_UNE_SOURCE.md)
- [Connecter un compte Google](docs/CONNEXION_GOOGLE.md)
- [Compiler Chancelio](docs/COMPILER.md)

Depuis le code source : `py -m pip install -r requirements.txt`, puis `Lancer_Chancelio.bat`.
Tests : `py -3.13 -X utf8 outils/tester.py`. 206 tests, contre un serveur local : aucun site réel n'est contacté.

## Structure

| Emplacement | Contenu |
|---|---|
| `main.pyw` | Point d'entrée (`--ancienne` : interface de la première application) |
| `concours/` | Base de données, recherche, lecture des règlements, participations, coffre |
| `concours/bureau/` | Interface actuelle, avec Qt et PySide6 |
| `concours/interface/` | Interface de la première application |
| `config/` | Sources du premier lancement |
| `outils/`, `tests/` | Compilation et tests |

## Licence

Copyright © 2026 Jessy Piacentini. Logiciel libre sous licence [GPL-3.0-only](LICENSE), sans aucune garantie. Les bibliothèques jointes gardent
leur propre licence : [licences/MENTIONS.txt](licences/MENTIONS.txt).

## Liens

- [Chancelio sur le site de Jessy Piacentini](https://jessy-piacentini.com/chancelio)
- [Logiciels gratuits de Piacentini Labs](https://jessy-piacentini.com/logiciels-gratuits)
- [Projets informatiques](https://jessy-piacentini.com/projets-informatiques)
- [Biographie de Jessy Piacentini](https://jessy-piacentini.com/biographie-de-jessy-piacentini)
- [Piacentini Labs sur GitHub](https://github.com/piacentini-labs)
