# ConcoursAutomatisés 1.0

Application Windows (français) pour **trouver, trier et suivre des jeux-concours gratuits** accessibles aux
résidents belges, organiser vos participations et suivre vos gains jusqu'à leur revente.

Tout fonctionne en local : base SQLite, aucune API payante, aucun compte, aucun service cloud.

## Démarrage rapide

1. Double-cliquez sur **`Lancer_ConcoursAutomatises.bat`**.
2. Onglet **Tableau de bord** → **Lancer la découverte** (lit les sources publiques configurées).
3. Ouvrez l'onglet **À faire manuellement** : chaque concours y est listé avec le motif et les étapes à suivre.
4. Après avoir participé : bouton **« J'ai participé… »** (référence de confirmation si vous en avez une).
5. Quand vous recevez un avis de gain : onglet **Mes participations** → **Déclarer le résultat…** (preuve obligatoire).
6. Le lot apparaît dans **Lots et revente** ; enregistrez la vente quand elle est conclue.

Aucune installation n'est nécessaire si Python 3.10+ (avec Tkinter, inclus par défaut) est présent.
Voir [docs/INSTALLATION_ET_UTILISATION.md](docs/INSTALLATION_ET_UTILISATION.md).

## Ce que fait l'application

| Onglet | Rôle |
|---|---|
| Tableau de bord | Compteurs, actions prioritaires du jour, dates limites à 7 jours |
| Découverte des concours | Lancer la découverte, ajouter une URL, importer un fichier TXT/CSV, filtrer, trier, actualiser |
| Automatisation autorisée | Uniquement les concours dont **vous** avez vérifié que le règlement autorise explicitement l'automatisation |
| À faire manuellement | Tous les concours qui demandent une intervention humaine, avec motif, étapes, notes, priorité |
| Mes participations | Historique, confirmations, limites, résultats |
| Lots et revente | Valeur théorique **séparée** de l'argent réellement encaissé |
| Paramètres | Pays, sources, fréquence, limites, notifications, sauvegarde/restauration, exports, profil chiffré |
| Journal | Historique des opérations (sans secrets) |

## Règles de sécurité appliquées par le code

- Une seule identité (la vôtre) ; aucun compte créé ; aucun captcha contourné ; robots.txt respecté.
- Aucune participation automatique si le règlement n'est pas vérifié par vous **et** explicitement favorable.
- Au moindre doute (captcha, champ inconnu, consentement non donné, réponse sans confirmation) → onglet manuel.
- Une participation n'est « confirmée » qu'avec une preuve ; un gain n'est enregistré qu'avec une preuve.
- La participation est enregistrée **avant** l'envoi : un plantage ne provoque jamais de double soumission.
- Limites : par concours, par jour (global), par site (délai minimum + requêtes/heure), délai entre participations.
- **Arrêt d'urgence** (bouton rouge) : stoppe immédiatement toute requête, persiste au redémarrage.
- Profil personnel chiffré (AES-256-GCM), protégé par la session Windows, le trousseau Linux ou une phrase secrète ; journaux expurgés des e-mails, mots de passe et jetons.
- Aucune dépense : les concours payants (achat, SMS/appel surtaxé) sont classés « non éligibles ».

## Tests

Double-cliquez sur `Lancer_tests.bat` ou exécutez :

```bash
py -3.13 -m unittest discover -s tests -v
```

Plus rapide (plusieurs groupes à la fois) : `py -3.13 -X utf8 outils/tester.py`.

179 tests (IA facultative, compte Google, e-mails, coffre, formulaires, base, doublons, classement, passage en manuel, dates, participations, limites, doublons de soumission,
revente, persistance, sauvegarde, réseau, arrêt d'urgence, participation automatisée contre un serveur local).

## Documentation

- [Installation et utilisation](docs/INSTALLATION_ET_UTILISATION.md)
- [Ajouter une source de concours](docs/AJOUTER_UNE_SOURCE.md)
- [Connecter un compte Google](docs/CONNEXION_GOOGLE.md)
- [IA facultative](docs/IA_FACULTATIVE.md)
- [Limites connues de la version 1.0](docs/LIMITES_CONNUES.md)

## Structure

```
ConcoursAutomatises/
├── Lancer_ConcoursAutomatises.bat   lancement (double-clic)
├── Lancer_tests.bat                 tests automatisés
├── main.pyw                         point d'entrée
├── requirements.txt                 pypdf (lecture des règlements PDF)
├── config/sources_defaut.json       sources chargées au premier lancement
├── concours/                        code de l'application
│   ├── db.py                        schéma SQLite, migrations, sauvegarde/restauration
│   ├── depot.py                     règles métier (concours, tâches, participations, lots…)
│   ├── analyse.py                   lecture des règlements, catégorisation, étapes manuelles
│   ├── fiabilite.py                 Belgique, gratuité, valeur, organisateur : décision et preuve
│   ├── pdf.py                       lecture des règlements PDF
│   ├── classement.py                score d'intérêt (≠ probabilité de gain)
│   ├── extraction.py                HTML et RSS/Atom
│   ├── reseau.py                    client HTTP prudent (robots.txt, limites, erreurs)
│   ├── decouverte.py                découverte reprenable, import, actualisation
│   ├── participation_auto.py        participation automatisée encadrée + profil chiffré
│   ├── coffre.py                    coffre chiffré Windows, Linux et portable
│   ├── formulaires.py               reconnaissance et préremplissage des champs
│   ├── ia.py                        IA facultative : propositions contrôlées, jamais appliquées seules
│   ├── comptes.py                   connexion Google en lecture seule
│   ├── courriels.py                 confirmations et gains possibles reçus par e-mail
│   ├── assistant.py                 participation assistée : contrôles et enregistrement
│   ├── bureau/                      fenêtre de participation assistée (PySide6)
│   ├── secrets_locaux.py            protection par la session Windows (DPAPI)
│   ├── journal.py                   journaux sans secrets
│   └── interface/                   interface Tkinter
├── tests/                           tests unittest
└── donnees/                         créé au 1er lancement : base, sauvegardes, journaux, exports
```
